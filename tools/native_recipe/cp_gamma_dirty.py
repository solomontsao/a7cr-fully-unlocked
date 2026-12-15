"""Build a bounded native-Gamma cache invalidation predicate.

The code uses an existing audited RX gap. It owns no storage and cannot
manufacture a native output, availability flag or completed stage.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

CODE_VA = 0x125800
CODE_LIMIT = 0x1258D8


@dataclass(frozen=True)
class GammaDirtyImage:
    base: int
    code: bytes
    entry: int
    inner_entry: int
    source_sha256: str


def build_gamma_dirty():
    from elftools.elf.elffile import ELFFile
    source = Path(__file__).with_suffix('.c')
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig+['version'], text=True).strip() != '0.13.0':
        raise ValueError('Gamma dirty adapter requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as temporary:
        output, linker = Path(temporary)/'dirty.elf', Path(temporary)/'dirty.ld'
        linker.write_text(f'SECTIONS {{ . = {CODE_VA}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
            '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none', '-Wl,--entry=ng_force_dirty',
            '-Wl,--script='+str(linker), str(source), '-o', str(output)], check=True)
        with output.open('rb') as stream:
            elf = ELFFile(stream)
            section = elf.get_section_by_name('.code')
            code = section.data()
            entries = {s.name:s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                       if s.name in ('ng_force_dirty', 'ng_inner_dirty')}
            if (elf.header['e_machine'] != 'EM_ARM' or section['sh_addr'] != CODE_VA
                    or len(entries) != 2 or not code or CODE_VA+len(code) > CODE_LIMIT):
                raise ValueError('Gamma dirty adapter has an invalid allocation or entry')
            if any(not CODE_VA <= entry < CODE_VA+len(code) for entry in entries.values()):
                raise ValueError('Gamma dirty entry is outside its image')
            if any(s['sh_flags'] & 2 and s['sh_size'] and s.name != '.code' for s in elf.iter_sections()):
                raise ValueError('Gamma dirty adapter has unowned runtime storage')
            if any(s['sh_type'] in ('SHT_REL', 'SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Gamma dirty adapter has unresolved relocations')
    return GammaDirtyImage(CODE_VA, code, entries['ng_force_dirty'], entries['ng_inner_dirty'],
                           hashlib.sha256(source.read_bytes()).hexdigest())
