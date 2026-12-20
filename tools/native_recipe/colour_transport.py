"""Cross-compile the R2 transport for two private CPU interpreters only."""
from pathlib import Path
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile
from .colour_handoff import Image

# This allocation exists solely in the two independent test machines.
LAB = 0x62000000


def build(side):
    if side == 'AP':
        target, arch = 'aarch64-linux-gnu', 'EM_AARCH64'
        opts = ['-DCT_AP', '-static']
    elif side == 'CP':
        target, arch = 'thumb-freestanding-eabi', 'EM_ARM'
        opts = ['-mcpu=cortex_a9', '-mthumb', '-mfloat-abi=soft', '-mfpu=none']
    else:
        raise ValueError('Expected AP or CP')
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig+['version'], text=True).strip() != '0.13.0':
        raise ValueError('Pinned replay requires Zig 0.13.0')
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        elf, script = path/'transport.elf', path/'private.ld'
        script.write_text(f'SECTIONS {{ . = {LAB}; .code : {{ *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        subprocess.run(zig+['cc', '-target', target, *opts, '-Oz', '-g', '-ffreestanding',
            '-std=c11', '-Wall', '-Wextra', '-Werror', '-fno-lto', '-fno-builtin',
            '-fno-pic', '-fno-pie', '-fno-stack-protector', '-fno-vectorize',
            '-fno-slp-vectorize', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--script='+str(script), '-Wl,--entry=ct_init',
            '-Wl,--no-undefined', '-Wl,--build-id=none', '-o', str(elf),
            str(Path(__file__).with_suffix('.c'))], check=True)
        with elf.open('rb') as stream:
            obj = ELFFile(stream)
            code = obj.get_section_by_name('.code')
            if (obj.header['e_machine'] != arch or not obj.little_endian or
                    code['sh_addr'] != LAB or not 0 < len(code.data()) <= 4096):
                raise ValueError('Unexpected transport layout')
            for s in obj.iter_sections():
                if s['sh_size'] and (s['sh_type'] in ('SHT_REL', 'SHT_RELA') or
                                    (s['sh_flags'] & 2 and s.name != '.code')):
                    raise ValueError('Unexpected storage or relocation')
            names = {'ct_init','ct_tick','ct_stop','ct_in','ct_out',
                     'ct_bind' if side=='AP' else 'ct_take'}
            entries = {s.name:s['st_value'] for s in obj.get_section_by_name('.symtab').iter_symbols()
                       if s.name.startswith('ct_') and s['st_info']['type']=='STT_FUNC'}
            if (set(entries) != names or any(not LAB <= pc < LAB+len(code.data()) or
                                            pc & 1 != int(side=='CP') for pc in entries.values())):
                raise ValueError('Unexpected transport entries')
            return Image(target, code.data(), entries)
