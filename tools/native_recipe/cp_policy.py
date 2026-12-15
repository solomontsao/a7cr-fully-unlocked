"""Build the strict legacy/reset/native admission classifier, without installation."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

INVALID, LEGACY, RESET, RESIDUAL_ONLY, NATIVE = range(5)
ADMISSION_BYTES = 24
POLICY_VA = 0x124C00
POLICY_BYTES = 0x400


@dataclass(frozen=True)
class PolicyImage:
    base: int
    code: bytes
    entry: int
    validator: int
    source_sha256: str


def build_policy(validator: int, *, sd260=False, sd270=False) -> PolicyImage:
    if type(sd260) is not bool or type(sd270) is not bool or (sd260 and sd270):
        raise TypeError('select at most one boolean strict SD target')
    defines = ['-DNR_SD260=1'] if sd260 else []
    if sd270:
        defines.append('-DNR_SD270=1')
    from elftools.elf.elffile import ELFFile
    if type(validator) is not int or validator & 1 or not 0x124000 <= validator < POLICY_VA:
        raise ValueError('Validator must belong to the separate pinned controller allocation')
    source = Path(__file__).with_suffix('.c')
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig + ['version'], text=True).strip() != '0.13.0':
        raise ValueError('Policy requires pinned Zig 0.13.0')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        linker, output = root/'policy.ld', root/'policy.elf'
        linker.write_text(f'''SECTIONS {{
            . = {POLICY_VA};
            .code : {{ *(.text*) *(.rodata*) }}
            /DISCARD/ : {{ *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }}
        }}''')
        subprocess.run(zig + ['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
            '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none', '-Wl,--entry=nr_classify',
            '-Wl,--script='+str(linker), f'-DNR_VALIDATOR={validator}u', *defines, str(source), '-o', str(output)],
            check=True)
        with output.open('rb') as handle:
            elf = ELFFile(handle)
            section = elf.get_section_by_name('.code')
            code = section.data()
            symbols = [s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                       if s.name == 'nr_classify']
            if elf.header['e_machine'] != 'EM_ARM' or section['sh_addr'] != POLICY_VA or len(symbols) != 1:
                raise ValueError('Policy architecture or entry differs')
            if not 0 < len(code) <= POLICY_BYTES or not POLICY_VA <= symbols[0] < POLICY_VA + len(code):
                raise ValueError('Policy exceeds its dedicated allocation')
            if any(s['sh_flags'] & 2 and s['sh_size'] and s.name != '.code' for s in elf.iter_sections()):
                raise ValueError('Policy has an unowned allocated section')
            if any(s['sh_type'] in ('SHT_REL', 'SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Policy has unresolved relocations')
    return PolicyImage(POLICY_VA, code, symbols[0], validator,
                       hashlib.sha256(source.read_bytes()).hexdigest())
