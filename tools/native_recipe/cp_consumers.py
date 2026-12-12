"""A7CR native-output consumer prototypes, not an installation patch.

Each wrapper first requests a record from a joint-activation callback, executes
the original A7CR consumer, then adds a bounded compiled delta. A callback must
return zero unless all native stages, Gamma and the residual grid belong to the
same eligible update. This module deliberately supplies no permissive callback.
It cannot make an image installable on its own.
"""
from __future__ import annotations

from dataclasses import dataclass

NATIVE_MATRIX = 0x7512AA
NATIVE_PRIMARY_CC1 = 0x7514FC
NATIVE_SECONDARY_CC1 = 0x751854


@dataclass(frozen=True)
class ConsumerImage:
    base: int
    code: bytes
    entries: dict[str, int]
    assembly: dict[str, str]


def build_consumers(base: int, activation_callback: int) -> ConsumerImage:
    """Assemble three wrappers with the actual A7CR call conventions.

    Callback arguments are ``(context, parameter, stage, domain)``. Stage 1 is
    matrix, 2 primary CC1, 3 secondary CC1; only stage 3 carries an explicit
    domain, the others pass 0xffffffff. Its return is a compiled record pointer
    or zero. The callback must preserve r4-r11 and the stack as required by the
    native ABI. Returned record storage must remain immutable for the update.

    The repository's pinned Thumb assembler is a research/build dependency.
    The returned data has no capability descriptor and does not patch a CP.
    """
    from tools.video_lut.clang_thumb import asm
    if base & 1 or activation_callback & 1 or min(base, activation_callback) <= 0:
        raise ValueError('Expected nonzero aligned Thumb instruction addresses')
    chunks = bytearray()
    entries, sources = {}, {}
    definitions = (
        ('matrix', NATIVE_MATRIX, ('mov r0, r2', 'mov r1, r3', 'movs r2, #1', 'mov.w r3, #-1'),
         ('ldr r1, [sp, #8]', 'cmp r1, #15', 'it hi', 'movhi r1, #0',
          'movs r2, #54', 'mul r1, r1, r2', 'add r1, r4', 'movs r2, #27')),
        ('primary_cc1', NATIVE_PRIMARY_CC1, ('mov r0, r2', 'movs r2, #2', 'mov.w r3, #-1'),
         ('add.w r1, r4, #864', 'movs r2, #24')),
        ('secondary_cc1', NATIVE_SECONDARY_CC1, ('mov r0, r3', 'mov r3, r2', 'movs r2, #3'),
         ('add.w r1, r4, #864', 'movs r2, #8')),
    )
    for name, native, args, delta in definitions:
        while len(chunks) & 3:
            chunks += b'\x00\xbf'
        address = base + len(chunks)
        source = '\n'.join((
            'push {r0-r7, lr}', 'sub sp, #4', *args,
            f'movw r12, #{activation_callback & 0xffff}',
            f'movt r12, #{activation_callback >> 16}', 'orr r12, r12, #1', 'blx r12',
            'str r0, [sp]', 'add r6, sp, #4', 'ldmia r6, {r0-r3}',
            f'movw r12, #{(native | 1) & 0xffff}', f'movt r12, #{native >> 16}', 'blx r12',
            'mov r7, r0', 'ldr r4, [sp]', 'cbz r4, done',
            'ldr r0, [sp, #4]', *delta,
            'loop:', 'ldrh r3, [r0]', 'ldrh r5, [r1]', 'adds r3, r3, r5',
            'strh r3, [r0]', 'adds r0, #2', 'adds r1, #2', 'subs r2, #1', 'bne loop',
            'done:', 'str r7, [sp, #4]', 'add sp, #4', 'pop {r0-r7, pc}',
        ))
        raw = asm(source, address)
        entries[name], sources[name] = address, source
        chunks += bytes(raw)
    return ConsumerImage(base=base, code=bytes(chunks), entries=entries, assembly=sources)
