"""Build isolated AArch64 and Thumb application functions for CPU replay.

The link base is private test memory in Unicorn. The returned code has no
device placement, system service bindings, or AP-to-CP transport.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile


TEST_BASE = 0x61000000


@dataclass(frozen=True)
class Image:
    target: str
    code: bytes
    entries: dict[str, int]

    def report(self):
        return dict(target=self.target, bytes=len(self.code),
                    code_sha256=hashlib.sha256(self.code).hexdigest(),
                    functions=sorted(self.entries), compiler='zig 0.13.0',
                    emulated_placement=True, deployable=False)


def build(side):
    if side == 'AP':
        target, arch = 'aarch64-linux-gnu', 'EM_AARCH64'
        flags = ['-DHANDOFF_AP', '-mno-outline-atomics', '-static']
        names = ('ho_run', 'ho_publish')
    elif side in ('CP', 'PRELOAD'):
        target, arch = 'thumb-freestanding-eabi', 'EM_ARM'
        flags = ['-mcpu=cortex_a9', '-mthumb', '-mfloat-abi=soft', '-mfpu=none']
        names = ('ho_choose', 'ho_enter')
        if side == 'PRELOAD':
            names = ('ho_preload', *names)
    else:
        raise ValueError('Expected AP, CP or PRELOAD')
    source = Path(__file__).with_suffix('.c')
    sources = [str(source)]
    if side == 'PRELOAD':
        sources.append(str(source.with_name('colour_preload.c')))
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output([*zig, 'version'], text=True).strip() != '0.13.0':
        raise ValueError('Handoff replay requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as folder:
        elf = Path(folder)/'colour.elf'
        script = Path(folder)/'app.ld'
        script.write_text(f'SECTIONS {{ . = {TEST_BASE}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run([*zig, 'cc', '-target', target, *flags, '-Oz', '-g', '-ffreestanding',
                        '-std=c11', '-Wall', '-Wextra', '-Werror', '-fno-lto', '-fno-builtin',
                        '-fno-pic', '-fno-pie', '-fno-stack-protector', '-fno-vectorize',
                        '-fno-slp-vectorize', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                        '-nostdlib', '-Wl,--script='+str(script), '-Wl,--entry='+names[0],
                        '-Wl,--no-undefined', '-Wl,--build-id=none', '-o', str(elf), *sources],
                       check=True)
        with elf.open('rb') as stream:
            obj = ELFFile(stream)
            text = obj.get_section_by_name('.code')
            code = text.data()
            if (obj.header['e_machine'] != arch or not obj.little_endian or
                    text['sh_addr'] != TEST_BASE or not 0 < len(code) <= 4096):
                raise ValueError('Unexpected application layout')
            for section in obj.iter_sections():
                if section['sh_size'] and (section['sh_type'] in ('SHT_REL', 'SHT_RELA') or
                                          (section['sh_flags'] & 2 and section.name != '.code')):
                    raise ValueError('Unexpected relocation or implicit storage')
            entries = {s.name: s['st_value'] for s in obj.get_section_by_name('.symtab').iter_symbols()
                       if s.name.startswith('ho_') and s['st_info']['type'] == 'STT_FUNC'}
            if (set(entries) != set(names) or
                    any(not TEST_BASE <= addr < TEST_BASE+len(code) or addr & 1 != int(side != 'AP')
                        for addr in entries.values())):
                raise ValueError('Unexpected entry set')
            return Image(target, code, entries)
