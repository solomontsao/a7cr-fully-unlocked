"""Generation-bound adapters for the existing A7L6 producer.

The original priority, pending, upload and acknowledgement paths are retained.
An owning generation supplies an immutable grid binding; these adapters do not
grant generation admission, complete a worker or publish a selector.
"""
from __future__ import annotations

from dataclasses import dataclass

from .cp_audit import audit_source
from .cp_pack import CP_BASE

VERIFY_CALL = 0xC2F4C8
DESCRIPTOR_STORE = 0xC2F4E6
LEGACY_VERIFY = 0xC2FF10
LEGACY_BINDING = 0xFFFFFFFF
GRID_BYTES = 1215


@dataclass(frozen=True)
class ResidualImage:
    base: int
    code: bytes
    entries: dict[str, int]
    assembly: dict[str, str]


def build_residual(base: int, acquire: int, completed: int) -> ResidualImage:
    """Build two Thumb adapters, without installing them.

    ``acquire(context, root, native_state, slot)`` returns zero for the original
    native fallback, FFFFFFFF for the *explicitly admitted* legacy verifier, or
    a pointer to immutable ``{grid_pointer, expected_fnv1a}`` (two u32 words).
    The adapter independently validates the actual 1215 bytes and canonical
    signed-seven-bit range before the original descriptor can accept the grid.

    ``completed(context, native_state, actual_pointer, actual_u16_tag)`` runs
    only after all three original descriptor stores. It must bind that concrete
    state to the owning epoch; its return is ignored. It must not publish the
    generation. Both callbacks follow AAPCS and preserve r4-r11.
    """
    from tools.video_lut.clang_thumb import asm

    if any(value <= 0 or value & 1 for value in (base, acquire, completed)):
        raise ValueError('Expected nonzero aligned Thumb code addresses')
    chunks, entries, sources = bytearray(), {}, {}

    def append(name: str, source: str):
        while len(chunks) & 3:
            chunks.extend(b'\x00\xbf')
        at = base + len(chunks)
        entries[name], sources[name] = at, source
        chunks.extend(asm(source, at))

    # C2F490 owns the incoming native r0/r1/r2 on its stack. Rejection here
    # deliberately uses its existing pop/fallback, not a fabricated zero LUT.
    append('verify', '\n'.join((
        'push {r0-r8, r12, lr}', 'sub sp, #4',
        'mov r0, r9', 'mov r1, r10', 'mov r2, r5',
        f'movw r12, #{(acquire | 1) & 65535}',
        f'movt r12, #{acquire >> 16}', 'blx r12',
        'cmp r0, #0', 'beq reject', 'cmn r0, #1', 'beq legacy',
        'ldr r4, [r0]', 'ldr r5, [r0, #4]', 'cbz r4, reject',
        'mov r8, r4', 'movw r6, #0x9dc5', 'movt r6, #0x811c',
        'movw r7, #0x0193', 'movt r7, #0x0100', 'movw r1, #1215',
        'check:', 'ldrb r0, [r4], #1',
        'sub.w r2, r0, #64', 'cmp r2, #128', 'blo reject',
        'eors r6, r0', 'muls r6, r7, r6',
        'subs r1, #1', 'bne check', 'cmp r6, r5', 'bne reject',
        'str r8, [sp, #12]', 'movs r3, #1', 'b result',
        'reject:', 'movs r3, #0',
        'result:', 'str r3, [sp, #16]', 'add sp, #4',
        'pop {r0-r8, r12, pc}',
        'legacy:', 'add sp, #4', 'pop {r0-r8, r12, lr}',
        f'b.w {LEGACY_VERIFY}',
    )))
    # Retain the exact descriptor-store sequence before recording completion.
    # This tail replaces the native BX LR too, so no marker-only completion
    # can run before the pointer and both tag bytes have actually been stored.
    append('descriptor', '\n'.join((
        'str.w r2, [r5, #0x184]', 'strb.w r1, [r5, #0x188]',
        'strb.w r0, [r5, #0x189]', 'push {r0-r12, lr}',
        'mrs r4, apsr', 'push {r4, r5}',
        'uxtb r3, r1', 'uxtb r12, r0', 'orr.w r3, r3, r12, lsl #8',
        'mov r0, r9', 'mov r1, r5',
        f'movw r12, #{(completed | 1) & 65535}',
        f'movt r12, #{completed >> 16}', 'blx r12',
        'pop {r4, r5}', 'msr APSR_nzcvq, r4',
        'pop {r0-r12, pc}',
    )))
    return ResidualImage(base, bytes(chunks), entries, sources)


def residual_patches(cp: bytes, image: ResidualImage) -> dict[int, bytes]:
    """Return exact-source fragments; retain the original legacy verifier."""
    from tools.video_lut.clang_thumb import asm

    audit_source(cp)
    if not (0x127000 <= image.base < image.base + len(image.code) <= 0x128000
            or image.base==0x124800 and 0<len(image.code)<=0xD0):
        raise ValueError('Residual adapters must fit the assigned commit code page')
    if cp[VERIFY_CALL-CP_BASE:VERIFY_CALL-CP_BASE+4] != asm(f'bl {LEGACY_VERIFY}', VERIFY_CALL):
        raise ValueError('Original A7L6 verifier call differs')
    if cp[DESCRIPTOR_STORE-CP_BASE:DESCRIPTOR_STORE-CP_BASE+4] != asm('str.w r2, [r5, #0x184]', DESCRIPTOR_STORE):
        raise ValueError('Original A7L6 descriptor store differs')
    return {
        image.base-CP_BASE: image.code,
        VERIFY_CALL-CP_BASE: asm(f'bl {image.entries["verify"]}', VERIFY_CALL),
        DESCRIPTOR_STORE-CP_BASE: asm(f'b.w {image.entries["descriptor"]}', DESCRIPTOR_STORE),
    }
