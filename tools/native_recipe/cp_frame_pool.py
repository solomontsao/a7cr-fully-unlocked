"""Build the noninstallable bounded frame-tail storage experiment.

The candidate code and two bank snapshots use separate BOOT pages.
Bundle ownership/mapping acceptance is separate. This
module cannot emit a capability or a firmware file; its callsite patches
remain an instruction-probe input until the complete admission chain closes.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256

CODE_VA=0x10E000
CODE_LIMIT=0x10F000
SNAPSHOT_VA=0x10F000
STATE_VA=0x111F40
STATE_BYTES=64
STATE_RESERVED_BYTES=64
CAPTURE_VA=0x111F88
CAPTURE_BYTES=8
OLD_STRIDE=0x67B8
NEW_STRIDE=OLD_STRIDE
PAYLOAD_BYTES=0x654
FRAME_COUNT=490
SLOT_COUNT=56
SLOT_BYTES=12+PAYLOAD_BYTES
TAIL_BYTES=4*(FRAME_COUNT+2)+SLOT_COUNT*SLOT_BYTES
MIN_POOL_BYTES=FRAME_COUNT*OLD_STRIDE+TAIL_BYTES
MAIN_POOL_BYTES=0xC80000
SECOND_POOL_BYTES=0xF000
SHARED_BYTES=0x1950
POOL=0x110D7BC


@dataclass(frozen=True)
class FramePoolImage:
    base: int
    code: bytes
    entries: dict
    source_sha256: str


def build_frame_pool(*, sd260=False, sd270=False):
    if type(sd260) is not bool or type(sd270) is not bool or (sd260 and sd270):
        raise TypeError('select at most one boolean strict SD target')
    defines = ['-DNR_STRICT_PACK=1'] if sd260 or sd270 else []
    from elftools.elf.elffile import ELFFile
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Frame pool experiment requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as directory:
        out=Path(directory)/'frame.elf';linker=Path(directory)/'frame.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=nf_pool_open',
            '-Wl,--script='+str(linker),*defines,str(source),'-o',str(out)],check=True)
        with out.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code');code=section.data()
            names={'nf_pool_open','nf_pool_close','nf_pool_ready','nf_frame_copy','nf_frame_alloc',
                   'nf_expanded_bind','nf_expanded_ready','nf_expanded_stage','nf_frame_epoch',
                   'nf_expanded_bound','nf_expanded_close','nf_admission_ready',
                   'nf_native_refresh','nf_custom_refresh','nf_frame_free','nf_snapshot_available',
                   'nf_worker_capture'}
            if sd260 or sd270:
                names.add('nf_frame_alternate')
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name in names}
            if (elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=CODE_VA
                    or set(entries)!=names or not code or CODE_VA+len(code)>CODE_LIMIT):
                raise ValueError(f'Frame pool experiment has invalid layout ({len(code)} bytes)')
            if any(not CODE_VA<=entry<CODE_VA+len(code) for entry in entries.values()):
                raise ValueError('Frame pool entry outside image')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Frame pool image owns no implicit BSS or data')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Unresolved frame pool relocation')
    return FramePoolImage(CODE_VA,code,entries,hashlib.sha256(source.read_bytes()).hexdigest())


def probe_patches(cp,image):
    """In-memory experiment only; callers retain the original native entries."""
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned CP required')
    if any(cp[CODE_VA-CP_BASE:CODE_LIMIT-CP_BASE]):
        raise ValueError('Pinned original frame code allocation is not empty')
    if any(cp[SNAPSHOT_VA-CP_BASE:SNAPSHOT_VA-CP_BASE+2*PAYLOAD_BYTES]):
        raise ValueError('Pinned original bank snapshot allocation is not empty')
    if any(cp[STATE_VA-CP_BASE:STATE_VA+STATE_RESERVED_BYTES-CP_BASE]):
        raise ValueError('Pinned original frame state allocation is not empty')
    if any(cp[CAPTURE_VA-CP_BASE:CAPTURE_VA+CAPTURE_BYTES-CP_BASE]):
        raise ValueError('Pinned capture record is not empty')
    patches={image.base-CP_BASE:image.code,STATE_VA-CP_BASE:initial_state(),
             CAPTURE_VA-CP_BASE:bytes(CAPTURE_BYTES)}
    for site,target,name in ((0x4796B2,0x479798,'nf_pool_open'),
                             (0xB0F708,0x4798C0,'nf_pool_close'),
                             (0xB0F6DE,0xB0F71C,'nf_frame_free'),
                             (0x473C4C,0xB0F16A,'nf_frame_alloc'),
                             (0x473E38,0xB0F16A,'nf_frame_alloc')):
        old=asm(f'bl {target:#x}',site)
        if cp[site-CP_BASE:site-CP_BASE+4]!=old:
            raise ValueError('Frame pool native callsite mismatch')
        patches[site-CP_BASE]=asm(f'bl {image.entries[name]:#x}',site)
    for site,original,name in ((0x23D2A0,'ldr r8, [sp], #4','nf_expanded_bound'),
                               (0x23D314,'push {r4,r6,r7,lr}\nadd r7,sp,#8','nf_expanded_close')):
        old=asm(original,site)
        if len(old)!=4 or cp[site-CP_BASE:site-CP_BASE+4]!=old:
            raise ValueError('Frame service native boundary mismatch')
        patches[site-CP_BASE]=asm(f'b.w {image.entries[name]:#x}',site)
    for site,expected,name in ((0x23D504,'f2f10c98','nf_native_refresh'),  # b.w C2F520
                               (0x23D50E,'012823d1','nf_custom_refresh')):  # cmp r0,1 / bne 23D55A
        if cp[site-CP_BASE:site-CP_BASE+4]!=bytes.fromhex(expected):
            raise ValueError('Frame worker refresh boundary mismatch')
        patches[site-CP_BASE]=asm(f'b.w {image.entries[name]:#x}',site)
    return patches


def initial_state():
    """Cold disabled state; this never enables a native recipe or capability."""
    return bytes(STATE_RESERVED_BYTES)
