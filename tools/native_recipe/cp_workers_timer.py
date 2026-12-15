"""Build source-owned timer callbacks for the frame-backed instruction replay."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256

CODE_VA=0x10D000
CODE_LIMIT=0x10E000
STATE_VA=0x111ED0
STATE_BYTES=0x70


@dataclass(frozen=True)
class TimerImage:
    base:int
    code:bytes
    entries:dict[str,int]
    source_sha256:str
    bindings:dict[str,int]


def build_timer(lifecycle):
    from elftools.elf.elffile import ELFFile
    definitions={k.upper():lifecycle.entries[k] for k in ('nl_timer_enter','nl_timer_leave')}
    if not lifecycle.source_guard or lifecycle.base!=0x126100 or any(
            v&1 or not lifecycle.base<=v<lifecycle.base+len(lifecycle.code)<=0x127000
            for v in definitions.values()):
        raise ValueError('Timer requires valid source lifecycle lock entries')
    source=Path(__file__).with_suffix('.c')
    zig=[sys.executable,'-m','ziglang']
    if subprocess.check_output(zig+['version'],text=True).strip()!='0.13.0':
        raise ValueError('Timer adapter requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as directory:
        out=Path(directory)/'timer.elf';linker=Path(directory)/'timer.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
            '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
            '-Oz','-g','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
            '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
            '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=nt_arm',
            '-Wl,--script='+str(linker),*[f'-D{k}={v}u' for k,v in definitions.items()],
            str(source),'-o',str(out)],check=True)
        with out.open('rb') as stream:
            elf=ELFFile(stream);section=elf.get_section_by_name('.code');code=section.data()
            entries={s.name:s['st_value']&~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                     if s.name.startswith('nt_') and s['st_info']['type']=='STT_FUNC'}
            if (elf.header['e_machine']!='EM_ARM' or section['sh_addr']!=CODE_VA or
                set(entries)!={'nt_arm','nt_expire','nt_job','nt_send'} or not code or
                CODE_VA+len(code)>CODE_LIMIT or any(not CODE_VA<=v<CODE_VA+len(code)
                                                    for v in entries.values())):
                raise ValueError(f'Timer adapter allocation differs ({len(code)} bytes)')
            if any(s['sh_flags']&2 and s['sh_size'] and s.name!='.code' for s in elf.iter_sections()):
                raise ValueError('Timer adapter owns no implicit BSS or data')
            if any(s['sh_type'] in ('SHT_REL','SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Unresolved timer relocation')
    return TimerImage(CODE_VA,code,entries,hashlib.sha256(source.read_bytes()).hexdigest(),definitions)


def timer_patches(cp,image):
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
        raise ValueError('Exact pinned CP required')
    if (image.base!=CODE_VA or image.base+len(image.code)>CODE_LIMIT
        or any(cp[CODE_VA-CP_BASE:CODE_LIMIT-CP_BASE])
        or any(cp[STATE_VA-CP_BASE:STATE_VA+STATE_BYTES-CP_BASE])):
        raise ValueError('Timer allocation is not reserved or nonempty')
    result={CODE_VA-CP_BASE:image.code}
    for sites,original,name in (((0x4D72E6,0x4DC6EC),0x7A7664,'nt_arm'),
        ((0x4DC7F2,0x4DC820,0x4DC870,0x4DC8E0),0x51013C,'nt_send')):
        for site in sites:
            if cp[site-CP_BASE:site+4-CP_BASE]!=asm(f'bl {original:#x}',site):
                raise ValueError('Unexpected original timer callsite')
            result[site-CP_BASE]=asm(f'bl {image.entries[name]:#x}',site)
    return result
