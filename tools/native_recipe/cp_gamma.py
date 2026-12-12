"""Native Gamma route consumer prototype; no production activation hook.

The wrapper preserves the original five-argument selector ABI and its return,
then obtains a complete-update route from an external context-binding callback.
Its offline patch fragments extend the copied table, not the original records.
They neither write a CP file nor issue the native capability descriptor.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct

from .cp_audit import audit_source, GAMMA_REFERENCE_SITES
from .cp_pack import (CP_BASE, PROPOSED_VA, source_records, RECORDS_OFFSET,
                      RECORD_BYTES, GAMMA_OFFSET)

NATIVE_GAMMA_SELECTOR = 0x42B340
NATIVE_GAMMA_BUILDER = 0x42BE40
SELECTOR_CALL = 0x42B5D0
SHADOW_TABLE_FILE = 0x1B400
SHADOW_TABLE_VA = CP_BASE + SHADOW_TABLE_FILE
SHADOW_TABLE_BYTES = 64*28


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
    if any(cp[SHADOW_TABLE_FILE:SHADOW_TABLE_FILE+SHADOW_TABLE_BYTES]):
        raise ValueError('Independent Gamma table allocation is occupied')
    if image.base < CODE_VA or image.base + len(image.code) > CODE_VA + CODE_BYTES:
        raise ValueError('Gamma prototype must fit in the audited code window')
    _, original_table, _ = source_records(cp)
    shadow = bytearray(original_table + bytes(12*28))
    for slot in range(6):
        for column in range(14):
            struct.pack_into('<I', shadow, 52*28+slot*56+column*4,
                PROPOSED_VA+RECORDS_OFFSET+slot*RECORD_BYTES+GAMMA_OFFSET+column*576)
    patches = {image.base-CP_BASE: image.code,
               SHADOW_TABLE_FILE: bytes(shadow),
               SELECTOR_CALL-CP_BASE: asm(f'bl {image.base}', SELECTOR_CALL)}
    # The AP deliberately zeros the whole native pack on v8 -> v6/v7.
    # Keep the original 52 rows outside that update window so fallback does
    # not dereference a zero table. Only an accepted callback selects 52..63.
    table = SHADOW_TABLE_VA
    for low, high, register in GAMMA_REFERENCE_SITES:
        patches[low] = asm(f'movw r{register}, #{table & 0xffff}', CP_BASE+low)
        patches[high] = asm(f'movt r{register}, #{table >> 16}', CP_BASE+high)
    # Original selectors keep their 52-row limits. The callback changes
    # validated indices only after that selector returns.
    if any(len(data) != (len(image.code) if at == image.base-CP_BASE else
                        SHADOW_TABLE_BYTES if at == SHADOW_TABLE_FILE else 4)
           for at, data in patches.items()):
        raise AssertionError('Gamma prototype patch length differs')
    return patches
