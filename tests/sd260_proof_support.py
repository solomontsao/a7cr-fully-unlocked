"""CPU replay with a separate receiver. No inferred register protocol."""
from dataclasses import dataclass
from pathlib import Path
import os
import struct
import subprocess
import sys
from unittest.mock import patch

import pytest
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

from sd260_session import R2Session, sha
from test_sd260_isp_observation import WINDOW
from tools.native_recipe import cp_publication_ack as cpu
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack_probe import TARGETS

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
IMAGE=0x66000000
STATE=IMAGE+4096
PORT=STATE+256
DONE=STATE+512
DATA=STATE+1024
ASK,END,READ=[IMAGE+8192+x for x in (0,4,8)]
QUERY=struct.Struct('<7I')
REPLY=struct.Struct('<8I')
SAMPLE=struct.Struct('<405I')


def compile_proof(folder):
    cc=[sys.executable,'-m','ziglang']
    assert subprocess.check_output(cc+['version'],text=True).strip()=='0.13.0'
    ld=folder/'proof.ld'
    elf=folder/'proof.elf'
    ld.write_text(f'SECTIONS {{ . = {IMAGE}; .code : {{ *(.text*) *(.rodata*) }} '
                  '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
    defs=dict(R2_RECEIVER_LAB=1,LAB_PORT=PORT,LAB_STATE=STATE,LAB_ACK=cpu.STATE,TEST_FIRST=SNAPSHOT_VA)
    defs.update({'TEST_TARGET'+str(i):v for i,v in enumerate(TARGETS)})
    subprocess.run(cc+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
        '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
        '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
        '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=lab_choose',
        f'-Wl,--script={ld}',*[f'-D{k}={v}u' for k,v in defs.items()],
        str(HERE/'sd260_proof_client.c'),str(ROOT/'tools/native_recipe/colour_receipt.c'),
        '-o',str(elf)],check=True)
    with elf.open('rb') as f:
        app=ELFFile(f)
        code=app.get_section_by_name('.code')
        assert app.header['e_machine']=='EM_ARM'
        assert code['sh_addr']==IMAGE and 0<len(code.data())<=4096
        assert all(s.name=='.code' or not (s['sh_flags']&2 and s['sh_size']) for s in app.iter_sections())
        entries={s.name:s['st_value'] for s in app.get_section_by_name('.symtab').iter_symbols()
                 if s.name in ('lab_choose','lab_end','cr_begin','cr_finish')}
        assert len(entries)==4 and all(v&1 and IMAGE<=v<IMAGE+len(code.data()) for v in entries.values())
        return code.data(),entries


def linked(folder):
    code,entries=compile_proof(folder)
    source=Path(cpu.__file__).with_suffix('.c').read_text()
    wrapper=(HERE/'sd260_proof_link.c').read_text()
    assert wrapper.count('#include "cp_publication_ack.c"')==1
    local=folder/'proof.c'
    local.write_text('#define R2_RECEIVER_LAB 1\n#define LAB_CHOOSE %du\n#define LAB_END %du\n'%(
        entries['lab_choose'],entries['lab_end'])+wrapper.replace('#include "cp_publication_ack.c"',source))
    return code,local,entries


@pytest.fixture(scope='module')
def proven(tmp_path_factory):
    path=os.getenv('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Local CP source fixture required')
    folder=tmp_path_factory.mktemp('colour-proof')
    code,source,entries=linked(folder)
    # Only select a different C source for the scoped application build.
    with patch.object(cpu,'__file__',str(source.with_suffix('.py'))):
        session=R2Session(Path(path).read_bytes())
    session.client=code
    session.client_entries=entries
    image=session.bundle.images['ack']
    assert image.source_sha256==sha(source.read_bytes())
    assert session.bundle.report['upload_policy']['hardware_ack_source'] is None
    session.lab=dict(ack_bytes=len(image.code),ack_sha256=sha(image.code),
                     thumb_bytes=len(code),thumb_sha256=sha(code),control_bytes=144,
                     independent_hardware=False,device_enabled=False)
    return session
