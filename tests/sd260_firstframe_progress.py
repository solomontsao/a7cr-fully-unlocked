"""An additional, isolated mailbox for software publication observations.

No payload field authorizes subsequent reuse or storage. The caller must
pause all CPUs before taking the snapshot. This harness programs only its
own interpreter workspace. The kernel and delivery are desktop fixtures.
"""
import functools
from pathlib import Path
from struct import pack, unpack
import subprocess
import sys
from tempfile import TemporaryDirectory

from elftools.elf.elffile import ELFFile
from unicorn import arm_const as A
from sd260_firstframe_osal import DIAG_RX, DIAG_TX, RAM, sha
from sd260_firstframe_post import Image, MAIL, NATIVE, TEST_BASE, STACK, STOP, SELECTED, SENT

OBS = TEST_BASE + 0x7000
CAP = TEST_BASE + 0x8000
STATUS = TEST_BASE + 0xa000
APP_CODE = 0x61900000
OUT_AP = RAM + 0x2800
API = RAM + 0x2880
LOGGED, UNCERTAIN = 9,10


@functools.lru_cache(maxsize=2)
def program(side):
    assert side in ('ap','cp')
    target, machine, base, entry, flags = (
        ('aarch64-linux-gnu','EM_AARCH64',APP_CODE,'ff_read_progress',
         ['-DHANDOFF_AP','-mno-outline-atomics','-static']) if side=='ap' else
        ('thumb-freestanding-eabi','EM_ARM',OBS,'ff_observe_bank',
         ['-mcpu=cortex_a9','-mthumb','-mfloat-abi=soft','-mfpu=none']))
    zig=[sys.executable,'-m','ziglang']
    assert subprocess.check_output([*zig,'version'],text=True).strip()=='0.13.0'
    with TemporaryDirectory() as work:
        link=Path(work)/'observe.ld'
        elf=Path(work)/'observe.elf'
        link.write_text(f'SECTIONS {{ . = {base}; .code : {{ *(.text*) *(.rodata*) }} '
                        '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run([*zig,'cc','-target',target,*flags,'-Oz','-g','-ffreestanding',
                        '-std=c11','-Wall','-Werror','-Wextra','-fno-builtin','-fno-lto',
                        '-fno-pic','-fno-pie','-fno-stack-protector','-fno-vectorize',
                        '-fno-slp-vectorize','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
                        '-nostdlib','-Wl,--script='+str(link),'-Wl,--entry='+entry,
                        '-Wl,--no-undefined','-Wl,--build-id=none','-o',str(elf),
                        str(NATIVE/'firstframe_progress.c')], check=True)
        with elf.open('rb') as f:
            binary=ELFFile(f)
            section=binary.get_section_by_name('.code')
            assert binary.header['e_machine']==machine and binary.little_endian
            assert section['sh_addr']==base and 0 < section['sh_size'] <= 4096
            assert all(s.name=='.code' or not s['sh_size'] or not (
                s['sh_type'] in ('SHT_REL','SHT_RELA') or s['sh_flags'] & 2)
                for s in binary.iter_sections())
            address=binary.header['e_entry']
            assert base<=address<base+section['sh_size'] and address & 1 == int(side=='cp')
            return Image(target,section.data(),{entry:address})


def capture(before, after, *, owners, epoch, has, source, video, sealed_source,
            action, sealed=b'', owned=b'', reference=b''):
    assert len(before)==len(after)==768
    assert all(len(b)==(1620 if has else 0) for b in (sealed,owned,reference))
    body=before+after+pack('<7I',owners,epoch,has,source,video,sealed_source,action)
    data=body+sealed+owned+reference if has else body+bytes(4860)
    assert len(data)==6424
    return data


class Diagnostic:
    def __init__(self, receiver, publisher, *, linked_entry=None, linked_sha=None):
        self.rx,self.tx=receiver,publisher
        self.cp,self.ap=receiver.u,publisher.u
        self.apcode,self.cpcode=program('ap'),program('cp')
        self.cp.mem_write(OBS,self.cpcode.code)
        self.cp.mem_write(STATUS,bytes(48)+b'STOP')
        self.entry=linked_entry
        self.linked_sha=linked_sha
        if linked_entry is None:
            assert linked_sha is None
            self.ap.mem_map(APP_CODE,4096)
            self.ap.mem_write(APP_CODE,self.apcode.code)
            self.entry=self.apcode.entries['ff_read_progress']
        else:
            assert linked_entry and linked_sha and len(linked_sha)==64
        self.ap.mem_write(OUT_AP,bytes(48)+b'STOP')
        box=bytes(self.ap.mem_read(self.tx.box,72))
        self.ap.mem_write(API,pack('<II',DIAG_TX,DIAG_RX)+box[8:])

    def observe(self,data,now):
        assert len(data)==6424
        u=self.cp
        local=u.context_save()
        args=(MAIL,CAP,now,STATUS)
        snapshot=bytes(u.mem_read(MAIL,2744))
        try:
            u.mem_write(CAP,data+b'STOP')
            for i,v in enumerate(args):
                u.reg_write(A.UC_ARM_REG_R0+i,v)
            u.reg_write(A.UC_ARM_REG_SP,STACK)
            u.reg_write(A.UC_ARM_REG_LR,STOP|1)
            u.emu_start(self.cpcode.entries['ff_observe_bank'],STOP,count=160000)
            assert u.reg_read(A.UC_ARM_REG_PC)==STOP and u.reg_read(A.UC_ARM_REG_SP)==STACK
            assert u.mem_read(STATUS+48,4)==b'STOP' and u.mem_read(MAIL,2744)==snapshot
            assert u.mem_read(CAP,len(data)+4)==data+b'STOP'
            seen=u.reg_read(A.UC_ARM_REG_R0)
            assert seen in (0,LOGGED)
            return bytes(u.mem_read(STATUS,48)) if seen else None
        finally:
            u.context_restore(local)

    def read(self,body,action,when,source=DIAG_TX):
        api,u=self.tx.api,self.ap
        self.tx.times=[when] if isinstance(when,int) else list(when)
        assert not api.owned and not api.inbound
        if body:
            api.inbound.append((source,body))
        prior=bytes(u.mem_read(self.tx.area,44))
        ctx=u.context_save()
        try:
            result=api.run(self.entry,self.tx.area,API,action,OUT_AP)
            assert u.mem_read(self.tx.area,44)==prior and u.mem_read(OUT_AP+48,4)==b'STOP'
            assert result in (0,LOGGED,UNCERTAIN)
            if result==LOGGED:
                assert not api.owned and not api.inbound and bytes(u.mem_read(OUT_AP,48))==body
            return result
        finally:
            u.context_restore(ctx)

    def send_once(self,data,action):
        assert self.rx.phase()==SELECTED
        message=self.observe(data,5)
        assert message and self.read(message,action,6)==LOGGED
        assert self.rx.phase()==SELECTED
        assert unpack('<I',self.ap.mem_read(self.tx.area+24,4))[0]==SENT
        assert not self.observe(data,6) and self.read(None,action,7)==0
        return dict(observation_bytes=len(data), message_bytes=len(message), digest=sha(message),
                    action=action, epoch=1, ap_observed=True, duplicate_ignored=True,
                    final_completion=False, camera_io=False, isp_confirmed=False, real_queue=False,
                    cp=self.cpcode.report(),ap_linked_sha256=self.linked_sha,
                    ap_standalone=None if self.linked_sha else self.apcode.report())


def observe_paused(exchange, session, *, action):
    """Called once where every CPU is stopped on the host's serial scheduler.

    The replay owner supplies known independently selected active/reset inputs.
    Empty payload is correct only for the observed zero-source reset. A camera
    supplying a nonempty native LUT on reset would need a separate reference.
    """
    from tools.native_recipe.cp_expanded_probe import compact_expansion_oracle
    from tools.native_recipe.cp_pack import CP_BASE
    from tools.sd_lut.native_bin import NativeBIN

    m,u=exchange.machine,exchange.rx.u
    read=lambda p,n: bytes(u.mem_read(p,n))
    word=lambda p: unpack('<I',read(p,4))[0]
    state=lambda: read(0x111D00,768)
    before=state()
    v=unpack('<192I',before)
    bank=v[9]
    assert bank in (0,1) and v[188]==6 and v[109]==1
    assert v[146]+490*0x67B8==v[150] and v[147]>=490*0x67B8+93360
    ref=word(v[150]+4*(490+bank))
    assert 1<=ref<=56
    address=v[150]+4*492+(ref-1)*(1620+12)
    owners,bound,has=unpack('<III',read(address,12))
    assert has in (0,1) and (action,has) in ((2,0),(4,1))
    out=0x2003518+0x19FC*bank
    base=0x10F000+1620*bank if has else 0
    image=read(base,1620) if has else b''
    owned=read(address+12,1620) if has else b''
    doc=NativeBIN.parse(m.frozen.raw)
    assert doc.format_version==8 and doc.native_contract==2
    grid=doc.legacy.tables[exchange.slot][0]
    if has:
        # Use the original expansion permutation. Prove that this exact
        # input has not changed in the current interpreter before comparison.
        start=0xEC6A2C-CP_BASE
        assert read(0xEC6A2C,810)==session.cp[start:start+810]
        expected=compact_expansion_oracle(session.cp,grid)
    else:
        assert not any(grid)
        expected=b''
    orig=word(out+0x684)
    video=word(out+0x62C)
    observation=capture(before,state(),owners=owners,epoch=bound,has=has,source=orig,video=video,
                        sealed_source=base,action=action,sealed=image,owned=owned,reference=expected)
    assert exchange.current()==exchange.measured
    channel=Diagnostic(exchange.rx,exchange.tx,linked_entry=m.symbols['ff_read_progress'],
                       linked_sha=m.code['sha256'])
    result=channel.send_once(observation,action)
    assert before==state() and exchange.current()==exchange.measured and exchange.receipt is None
    assert owned==image==expected and orig==video==base
    result.update(slot=exchange.slot+1,bank=bank,payload_bytes=len(image),
                  external_custody=True,serialized_observation=True,source_sha256=sha(grid),
                  actual_sha256=sha(owned) if owned else None,
                  reference_sha256=sha(expected) if expected else None, state_sha256=sha(before))
    return result
