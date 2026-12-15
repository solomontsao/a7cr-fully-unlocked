"""Build the bounded Thumb controller; does not install hooks or capabilities."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

from .cp_memory import CODE_VA, CODE_BYTES
from .cp_pack import CP_SHA256
from .schema import ABI_SHA256, ABSOLUTE_ABI_SHA256, PROFILE_ABI_SHA256

REQUEST_BYTES = 24
TOKEN_BYTES = 48


@dataclass(frozen=True)
class RuntimeImage:
    base: int
    code: bytes
    entries: dict[str, int]
    source_sha256: str


def build_runtime(*, immutable=False, sd260=False, sd270=False) -> RuntimeImage:
    if (type(sd260) is not bool or type(sd270) is not bool or (sd260 and sd270)
            or ((sd260 or sd270) and immutable is not True)):
        raise ValueError('Strict SD targets require one immutable frame-linked controller')
    from elftools.elf.elffile import ELFFile
    source = Path(__file__).with_suffix('.c')
    raw = source.read_bytes()
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig + ['version'], text=True).strip() != '0.13.0':
        raise ValueError('Native controller requires pinned Zig 0.13.0')
    with tempfile.TemporaryDirectory() as td:
        output, linker = Path(td) / 'controller.elf', Path(td) / 'controller.ld'
        linker.write_text(f'''SECTIONS {{
            . = {CODE_VA};
            .code : {{ *(.text*) *(.rodata*) }}
            /DISCARD/ : {{ *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) }}
        }}''')
        defines = ['-D' + name + '={' + ','.join(str(x) for x in bytes.fromhex(value)) + '}'
                   for name, value in (('NR_ABI_BYTES', ABI_SHA256),
                                       ('NR_ABSOLUTE_ABI_BYTES', ABSOLUTE_ABI_SHA256),
                                       ('NR_PROFILE_ABI_BYTES', PROFILE_ABI_SHA256),
                                       ('NR_CP_BYTES', CP_SHA256))]
        if immutable:
            defines.append('-DNR_IMMUTABLE=1')
        if sd260:
            defines.append('-DNR_SD260=1')
        if sd270:
            from .schema import SD270_ABI_SHA256
            defines += ['-DNR_SD270=1', '-DNR_SD270_ABI_BYTES={' +
                        ','.join(str(x) for x in bytes.fromhex(SD270_ABI_SHA256)) + '}']
        required = ({'nr_validate_pack', 'nr_validate_full'} if immutable else
                    {'nr_prepare', 'nr_component', 'nr_end', 'nr_validate_pack'})
        entry = 'nr_validate_pack' if immutable else 'nr_prepare'
        subprocess.run(zig + ['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding',
            '-fno-builtin', '-fno-stack-protector', '-fno-unwind-tables',
            '-fno-asynchronous-unwind-tables', '-nostdlib', '-Wl,--no-undefined',
            '-Wl,--build-id=none', '-Wl,--entry='+entry, '-Wl,--script=' + str(linker),
            *defines, str(source), '-o', str(output)], check=True)
        with output.open('rb') as f:
            elf = ELFFile(f)
            section = elf.get_section_by_name('.code')
            code = section.data()
            entries = {s.name: s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                       if s.name in required}
            if elf.header['e_machine'] != 'EM_ARM' or section['sh_addr'] != CODE_VA or entries.keys() != required:
                raise ValueError('Native compiler output architecture/address contract differs')
            if not 0 < len(code) <= CODE_BYTES:
                raise ValueError('Native controller exceeds dedicated code mapping')
            if any(s['sh_flags'] & 2 and s['sh_size'] and s.name != '.code' for s in elf.iter_sections()):
                raise ValueError('Native controller has an unowned runtime section')
            if any(s['sh_type'] in ('SHT_REL', 'SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Native controller has unresolved relocations')
    return RuntimeImage(CODE_VA, code, entries, hashlib.sha256(raw).hexdigest())
