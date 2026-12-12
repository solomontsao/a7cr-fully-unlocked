"""Native Gamma route consumer prototype; no production activation hook.

The wrapper preserves the original five-argument selector ABI and its return,
then obtains a complete-update route from an external context-binding callback.
Its offline patch fragments extend the copied table, not the original records.
They neither write a CP file nor issue the native capability descriptor.
"""
from __future__ import annotations

from dataclasses import dataclass

from .cp_audit import audit_source, GAMMA_REFERENCE_SITES, GAMMA_BOUND_SITES
from .cp_pack import CP_BASE, PROPOSED_VA, TABLE_OFFSET

NATIVE_GAMMA_SELECTOR = 0x42B340
NATIVE_GAMMA_BUILDER = 0x42BE40
SELECTOR_CALL = 0x42B5D0


@dataclass(frozen=True)
class GammaImage:
    base: int
    code: bytes
    assembly: str


def build_gamma(base: int, activation_callback: int) -> GammaImage:
    """Callback receives (Gamma input, domain, auxiliary, stage=4).

    A nonzero callback result points to two validated table row indices. The
    caller must bind this input to the same owner/epoch as matrix, CC1 and the
    residual and reject native priority overrides before returning that route.
    No marker-only implementation of the callback is supplied here.
    """
    from tools.video_lut.clang_thumb import asm
    if base & 1 or activation_callback & 1 or min(base, activation_callback) <= 0:
        raise ValueError('Expected nonzero aligned Thumb instruction addresses')
    source = '\n'.join((
        'push {r0-r8, lr}', 'sub sp, #8',
        # The native selector's fifth argument is a second output pointer.
        'ldr r4, [sp, #48]', 'str r4, [sp]',
        f'movw r12, #{(NATIVE_GAMMA_SELECTOR | 1) & 0xffff}',
        f'movt r12, #{NATIVE_GAMMA_SELECTOR >> 16}', 'blx r12',
        'str r0, [sp, #4]',
        'ldr r0, [sp, #8]', 'ldr r1, [sp, #12]', 'ldr r2, [sp, #16]', 'movs r3, #4',
        f'movw r12, #{(activation_callback | 1) & 0xffff}',
        f'movt r12, #{activation_callback >> 16}', 'blx r12',
        'cbz r0, done', 'ldr r1, [sp, #12]', 'ldr r2, [r0, r1, lsl #2]',
        'ldr r3, [sp, #20]', 'str r2, [r3]', 'ldr r3, [sp, #48]', 'str r2, [r3]',
        'done:', 'ldr r0, [sp, #4]', 'str r0, [sp, #8]',
        'add sp, #8', 'pop {r0-r8, pc}',
    ))
    return GammaImage(base, asm(source, base), source)


def prototype_patches(cp: bytes, image: GammaImage) -> dict[int, bytes]:
    """Return source-pinned fragments for instruction probes, without I/O."""
    from tools.video_lut.clang_thumb import asm
    from .cp_memory import CODE_VA, CODE_BYTES
    audit_source(cp)
    if image.base < CODE_VA or image.base + len(image.code) > CODE_VA + CODE_BYTES:
        raise ValueError('Gamma prototype must fit in the audited code window')
    patches = {image.base-CP_BASE: image.code,
               SELECTOR_CALL-CP_BASE: asm(f'bl {image.base}', SELECTOR_CALL)}
    table = PROPOSED_VA + TABLE_OFFSET
    for low, high, register in GAMMA_REFERENCE_SITES:
        patches[low] = asm(f'movw r{register}, #{table & 0xffff}', CP_BASE+low)
        patches[high] = asm(f'movt r{register}, #{table >> 16}', CP_BASE+high)
    for at in GAMMA_BOUND_SITES:
        patches[at] = asm('cmp r0, #64', CP_BASE+at)
    if any(len(data) != (len(image.code) if at == image.base-CP_BASE else 2 if at in GAMMA_BOUND_SITES else 4)
           for at, data in patches.items()):
        raise AssertionError('Gamma prototype patch length differs')
    return patches
