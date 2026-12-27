"""Optional R2 deferred receiver in an isolated CP interpreter only."""
import os
from pathlib import Path
import struct
import subprocess
import sys
from unittest.mock import patch

import pytest
from elftools.elf.elffile import ELFFile
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

from sd260_session import R2Session, sha
from sd260_proof_support import (HERE, ROOT, IMAGE, STATE as PAGE, PORT, ASK, END,
                                 READ, TARGETS, SNAPSHOT_VA, cpu)
from sd260_receipt_provider import Provider

DEFERRED = 4
STATE = PAGE + 1024
SAMPLE_SIZE = 1652
POLICY = ROOT / 'tools/native_recipe/continuity_isp.c'


def linked(folder, adapter=None):
    """Bind the two original CP lab call sites without changing the base tree."""
    zig = [sys.executable, '-m', 'ziglang']
    assert subprocess.check_output(zig + ['version'], text=True).strip() == '0.13.0'
    ld, elf = folder / 'deferred.ld', folder / 'deferred.elf'
    ld.write_text(f'SECTIONS {{ . = {IMAGE}; .code : {{ KEEP(*(.text*)) *(.rodata*) }} '
                  '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
    defs = dict(R2_RECEIVER_LAB=1, LAB_PORT=PORT, LAB_STATE=STATE, LAB_ACK=cpu.STATE,
                TEST_FIRST=SNAPSHOT_VA)
    if adapter is not None:
        from tools.native_recipe.cp_publication import STATE_VA
        defs['LAB_PUBLICATION'] = STATE_VA
    defs.update({'TEST_TARGET' + str(i): v for i, v in enumerate(TARGETS)})
    subprocess.run(zig + ['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
        '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
        '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
        '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
        '-Wall', '-Wextra', '-Werror', '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none',
        '-Wl,--entry=lab_choose', f'-Wl,--script={ld}', *[f'-D{k}={v}u' for k,v in defs.items()],
        str(HERE / 'sd260_continuity_isp_client.c'), str(POLICY),
        *([] if adapter is None else [str(adapter)]), '-o', str(elf)], check=True)
    with elf.open('rb') as file:
        app = ELFFile(file)
        section = app.get_section_by_name('.code')
        code = section.data()
        assert app.header['e_machine'] == 'EM_ARM'
        assert section['sh_addr'] == IMAGE and 0 < len(code) <= 4096
        assert all(s.name == '.code' or not (s['sh_flags'] & 2 and s['sh_size'])
                   for s in app.iter_sections())
        names = {'lab_choose', 'lab_end', 'cisp_begin', 'cisp_finish', 'cisp_stop'}
        if adapter is not None:
            names.update(('lab_reuse', 'lab_finish'))
        entries = {s.name: s['st_value'] for s in app.get_section_by_name('.symtab').iter_symbols()
                   if s.name in names}
        assert entries.keys() == names
        assert all(v & 1 and IMAGE <= v < IMAGE + len(code) for v in entries.values())
    wrapper = (HERE / 'sd260_proof_link.c').read_text()
    assert wrapper.count('#include "cp_publication_ack.c"') == 1
    source = Path(cpu.__file__).with_suffix('.c').read_text()
    local = folder / 'deferred_ack.c'
    local.write_text('#define R2_RECEIVER_LAB 1\n#define LAB_CHOOSE %du\n#define LAB_END %du\n' %
                     (entries['lab_choose'], entries['lab_end']) +
                     wrapper.replace('#include "cp_publication_ack.c"', source))
    return code, local, entries


@pytest.fixture(scope='module')
def continuity_isp(tmp_path_factory):
    path = os.getenv('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned local CP fixture required')
    folder = tmp_path_factory.mktemp('colour-deferred')
    code, source, entries = linked(folder)
    with patch.object(cpu, '__file__', str(source.with_suffix('.py'))):
        session = R2Session(Path(path).read_bytes())
    session.client = code
    session.client_entries = entries
    image = session.bundle.images['ack']
    assert image.source_sha256 == sha(source.read_bytes())
    assert session.bundle.report['upload_policy']['hardware_ack_source'] is None
    session.lab = dict(ack_bytes=len(image.code), ack_sha256=sha(image.code),
        thumb_bytes=len(code), thumb_sha256=sha(code), policy_sha256=sha(POLICY.read_bytes()),
        hardware=False, device_enabled=False)
    return session


class DeferredSink(Provider):
    """Software oracle. Completion, hold and reset are test events."""
    def __init__(self, u, session, enabled=True):
        super().__init__(u, session, DEFERRED)
        if enabled:
            u.mem_write(PORT + 28, struct.pack('<I', 8))
        else:
            u.mem_write(PORT, bytes(32))
        self.after_service = None
        self.copy_bytes = SAMPLE_SIZE

    def retired(self):
        return struct.unpack('<I', self.u.mem_read(STATE + 16, 4))[0]

    def service(self, u, pc, size, user):
        if pc == ASK:
            super().service(u, pc, size, user)
        elif pc == END:
            out, capacity = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1)
            assert capacity == 32
            super().service(u, pc, size, user)
            done = u.reg_read(UC_ARM_REG_R0)
            if done:
                u.mem_write(out, bytes(u.mem_read(done, 32)))
                u.reg_write(UC_ARM_REG_R0, 32)
        else:
            self.out = u.reg_read(UC_ARM_REG_R0)
            assert pc == READ and u.reg_read(UC_ARM_REG_R1) == SAMPLE_SIZE
            assert STATE <= self.out <= PAGE + 4096 - SAMPLE_SIZE
            if self.on_service:
                self.on_service(pc)
            # The old receiver reads an armed upload. The deferred policy
            # can only sample an active bank held for this particular use.
            assert self.armed is None and self.hold and self.hold[0] == self.last
            q, sample = self.hold
            assert q[6] and q[6] == self.banks[q[4]][0]
            assert sample == self.banks[q[4]][1] and len(sample) == 1620
            self.samples.append(sample)
            response = struct.pack('<8I', *q, 405) + sample
            assert len(response) == SAMPLE_SIZE and 0 <= self.copy_bytes <= SAMPLE_SIZE
            self.cost += len(response)
            u.mem_write(self.out, response[:self.copy_bytes])
            u.reg_write(UC_ARM_REG_R0, len(response))
        if self.after_service:
            self.after_service(pc)

    def counters(self):
        return dict(uploads=self.loads, queries=len(self.queries),
                    completions=len(self.completions), readbacks=len(self.samples),
                    holds=self.holds, write_bytes=self.written,
                    service_bytes=self.cost, total_bytes=self.cost + self.written)
