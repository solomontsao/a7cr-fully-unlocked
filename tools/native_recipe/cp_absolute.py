"""Native-instruction CC1 captures and absolute matrix/CC1 consumers.

No production activation callback or firmware patch is supplied. The existing
compiled-record ABI is unchanged. This component reads only its immutable
record when reconstructing authored coefficients, after native execution.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .cp_pack import CP_BASE, CP_SHA256, BASIS_MATRIX_OFFSET, BASIS_CC1_OFFSET, CC1_DELTA_OFFSET
from .cp_consumers import NATIVE_MATRIX, NATIVE_PRIMARY_CC1, NATIVE_SECONDARY_CC1

BINDING_BYTES = 16
CAPTURE_BYTES = 20
RESULT_PENDING, RESULT_APPLIED, RESULT_PARAMETER, RESULT_DOMAIN, RESULT_OVERRIDE, RESULT_BINDING = range(6)
RESULT_NATIVE_ONLY, RESULT_MODE_CONFLICT = 6, 7
OUTPUT_BYTES = {1: 54, 2: 48, 3: 32}
CODE_START, CODE_END = 0x125000, 0x126000
CALL_SITES = (
    (0x251C88, 'matrix', 'fff00ff3'), (0x251DCE, 'matrix', 'fff06cf2'),
    (0x750584, 'matrix', '00f091fe'),
    (0x23E5D2, 'primary_cc1', '12f193f7'), (0x23E9D4, 'primary_cc1', '12f192f5'),
    (0x23EFD0, 'primary_cc1', '12f194f2'), (0x251392, 'primary_cc1', '00f1b3f0'),
    (0x2514A6, 'primary_cc1', '00f129f0'), (0x74E748, 'primary_cc1', '02f0d8fe'),
    (0x75FD02, 'primary_cc1', 'f1f7fbfb'),
    (0x23E760, 'secondary_cc1', '13f178f0'), (0x23F0CE, 'secondary_cc1', '12f1c1f3'),
)


@dataclass(frozen=True)
class AbsoluteImage:
    base: int
    code: bytes
    entries: dict[str, int]
    assembly: dict[str, str]
    source_sha256: str


def _compile(base, *, sd260_profile21=False):
    from elftools.elf.elffile import ELFFile
    source = Path(__file__).with_suffix('.c')
    zig = [sys.executable, '-m', 'ziglang']
    if subprocess.check_output(zig+['version'], text=True).strip() != '0.13.0':
        raise ValueError('Absolute consumers require pinned Zig 0.13.0')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        linker, target = root/'absolute.ld', root/'absolute.elf'
        linker.write_text(f'SECTIONS {{ . = {base}; .code : {{ KEEP(*(.profile)) *(.text*) *(.rodata*) }} '
                          '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
        defines = [f'-DNR_MATRIX_BASIS={BASIS_MATRIX_OFFSET}', f'-DNR_CC1_BASIS={BASIS_CC1_OFFSET}',
                   f'-DNR_CC1_DELTA={CC1_DELTA_OFFSET}']
        if sd260_profile21:
            defines.append('-DNR_SD260_PROFILE21=1')
        subprocess.run(zig+['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
            '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
            '-Oz', '-g', '-fno-lto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
            '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
            '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none', '-Wl,--entry=nr_absolute_finish',
            '-Wl,--script='+str(linker), *defines, str(source), '-o', str(target)], check=True)
        with target.open('rb') as stream:
            elf = ELFFile(stream)
            section = elf.get_section_by_name('.code')
            code = section.data()
            entry, = [s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                      if s.name == 'nr_absolute_finish']
            check, = [s['st_value'] & ~1 for s in elf.get_section_by_name('.symtab').iter_symbols()
                      if s.name == 'nr_profile21']
            if check != base:
                raise ValueError('Absolute colour profile entry differs from the linked location')
            if elf.header['e_machine'] != 'EM_ARM' or section['sh_addr'] != base:
                raise ValueError('Absolute compiler architecture/address differs')
            if any(s['sh_flags'] & 2 and s['sh_size'] and s.name != '.code' for s in elf.iter_sections()):
                raise ValueError('Absolute consumer requires an unowned runtime section')
            if any(s['sh_type'] in ('SHT_REL', 'SHT_RELA') and s['sh_size'] for s in elf.iter_sections()):
                raise ValueError('Absolute consumer has unresolved relocations')
    return code, entry, hashlib.sha256(source.read_bytes()).hexdigest()


def _clone(cp, start, end, destination, capture_after, adjustment_register, override_at=None):
    """Relocate the pinned native body, adding captures in reserved wrapper RAM.

    r10 is not written by either original body or 7515DA/771EC2. The wrapper
    owns it and saves the caller's r10. The inserted loads/stores do not change
    flags; their scratch r0-r3 values are replaced before native use resumes.
    """
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    from tools.video_lut.clang_thumb import asm
    instructions = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(cp[start-CP_BASE:end-CP_BASE], start))
    if not instructions or instructions[-1].address+instructions[-1].size != end:
        raise ValueError('Native CC1 body was not completely decoded')
    lines = []
    for item in instructions:
        if re.search(r'\b(?:sl|r10)\b', item.op_str):
            raise ValueError('Native CC1 body unexpectedly uses capture register r10')
        if '[pc' in item.op_str or item.mnemonic.startswith(('adr', 'tbb', 'tbh')):
            raise ValueError('Native CC1 body has an unsupported PC-relative data reference')
        lines.append(f'L_{item.address:x}:')
        if item.address == override_at:
            lines += ['mov.w r12, #1', 'str.w r12, [r10, #16]']
        operands = item.op_str
        if item.mnemonic.startswith('b') or item.mnemonic in ('cbz', 'cbnz'):
            prefix, separator, last = operands.rpartition('#')
            if separator:
                target = int(last, 0)
                operands = prefix + (f'L_{target:x}' if start <= target < end else str(target))
        lines.append(f'{item.mnemonic} {operands}')
        if item.address == capture_after:
            lines += [f'ldm.w {adjustment_register}, {{r0-r3}}', 'stm.w r10, {r0-r3}']
    source = '\n'.join(lines)
    return asm(source, destination), source


def build_absolute(cp: bytes, activation_callback: int, *, base=CODE_START,
                   frame_commit=None) -> AbsoluteImage:
    """Build components at 125000..126000 with unchanged four-register ABIs.

    The initial parameter-21 reference guard is called by the complete frame
    runtime at acquisition and at the joint barrier. It has no data output.
    The scheduled variant reserves the second half for other components.

    acquire(context, parameter, stage, domain) returns a 16-byte binding or 0.
    Stages: 1 matrix, 2 primary CC1, 3 secondary CC1. Only stage 3 has an
    explicit domain; other stages pass FFFFFFFF. Binding words are immutable
    compiled_record, immutable_secondary_tail32, result_word, native_backup.
    Each invocation owns its result and optional 54/48/32-byte native backup.
    The owner must initialize/revoke its own admission state if acquire returns
    0. This module cannot establish admission, immutability or joint commit.
    """
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact A7CR 2.53 CP is required')
    if base & 3 or not CODE_START <= base < CODE_END or activation_callback <= 0 or activation_callback & 1:
        raise ValueError('Expected aligned code-window and Thumb callback addresses')
    sd260_profile21 = False
    if frame_commit is not None:
        # The consuming end must follow the same explicitly selected policy
        # as its actual per-generation callback. A bare callback remains
        # subject to the original revision-3-only profile selection.
        from .cp_commit import CommitImage
        if (not isinstance(frame_commit, CommitImage) or frame_commit.expanded_stage is None
                or activation_callback != frame_commit.entries['nc_absolute_acquire']
                or base != CODE_START):
            raise ValueError('Absolute consumer requires the matching frame commit callback')
        sd260_profile21 = frame_commit.sd260_profile21
    code, finish, source_sha = _compile(base, sd260_profile21=sd260_profile21)
    chunks = bytearray(code)
    entries, sources = {'finish': finish, 'profile21': base}, {}

    def append(name, make):
        while len(chunks) & 3:
            chunks.extend(b'\x00\xbf')
        at = base+len(chunks)
        raw, source = make(at)
        entries[name], sources[name] = at, source
        chunks.extend(raw)

    append('primary_clone', lambda at: _clone(cp, 0x7514FC, 0x7515DA, at, 0x751524, 'sb', 0x7515A2))
    append('secondary_clone', lambda at: _clone(cp, 0x751854, 0x75192E, at, 0x75189C, 'r6'))
    definitions = (
        ('matrix', 1, NATIVE_MATRIX, ('mov r0, r2', 'mov r1, r3', 'movs r2, #1', 'mov.w r3, #-1')),
        ('primary_cc1', 2, entries['primary_clone'], ('mov r0, r2', 'movs r2, #2', 'mov.w r3, #-1')),
        ('secondary_cc1', 3, entries['secondary_clone'], ('mov r0, r3', 'mov r3, r2', 'movs r2, #3')),
    )
    def call(target):
        if abs(target-base) < (1 << 24) - (CODE_END-CODE_START):
            return (f'bl {target}',)
        return (f'movw r12, #{(target | 1) & 65535}', f'movt r12, #{target >> 16}', 'blx r12')

    for name, stage, native, arguments in definitions:
        def wrapper(at, stage=stage, native=native, arguments=arguments):
            source = '\n'.join((
                # 52 saved bytes + 36 locals = 88, maintaining 8-byte alignment.
                'push.w {r0-r11, lr}', 'sub sp, #36', *arguments,
                *call(activation_callback), 'str r0, [sp]',
                'add.w r10, sp, #8', 'movs r0, #0', 'str r0, [sp, #24]',
                'add r6, sp, #36', 'ldmia r6, {r0-r3}',
                *call(native),
                'str r0, [sp, #4]', f'movs r0, #{stage}', 'add r1, sp, #36',
                'ldr r2, [sp]', 'mov r3, r10',
                *call(finish),
                'ldr r0, [sp, #4]', 'str r0, [sp, #36]', 'add sp, #36', 'pop.w {r0-r11, pc}',
            ))
            return asm(source, at), source
        append(name, wrapper)
    if base+len(chunks) > CODE_END:
        raise ValueError('Absolute consumers exceed the reserved 4 KiB code interval')
    return AbsoluteImage(base, bytes(chunks), entries, sources, source_sha)


def caller_patches(cp: bytes, image: AbsoluteImage) -> dict[int, bytes]:
    """Return twelve pinned direct-call fragments, without changing entries.

    Every listed site is an actual BL in its surrounding native function.
    Other invocation contexts must be rejected by the producer's acquire.
    This neither emits a capability nor proves an entire indirect call graph.
    """
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact A7CR 2.53 CP is required')
    patches = {}
    for address, name, before in CALL_SITES:
        offset = address-CP_BASE
        if cp[offset:offset+4].hex() != before:
            raise ValueError('Pinned native consumer call instruction differs')
        target = image.entries[name]
        if not image.base <= target < image.base+len(image.code):
            raise ValueError('Absolute call target is outside its built image')
        patches[offset] = asm(f'bl {target}', address)
        if len(patches[offset]) != 4:
            raise ValueError('Absolute call rewrite length differs')
    return patches
