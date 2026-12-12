"""Execute consumer prototypes and the original A7CR instructions offline.

This is a contract probe with synthetic RAM. The default callback tests the
parameter-0 consumer ABI; --joint-controller invokes the compiled controller
through a fixed-address harness adapter. Neither mode installs or verifies the
native producer integration. No camera discovery, I/O, card, or firmware output
occurs.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import struct

from .cp_consumers import build_consumers, NATIVE_MATRIX, NATIVE_PRIMARY_CC1, NATIVE_SECONDARY_CC1
from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, RECORDS_OFFSET, compile_pack
from .schema import neutral_recipe


def probe_consumers(cp, *, joint_controller=False):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                  UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                                  UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
                                  UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR)
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact source CP required')
    neutral = neutral_recipe()
    changed = copy.deepcopy(neutral)
    for p in range(3):
        for selector in range(16):
            for j in range(6):
                changed['matrix'][p][selector][j] += (p + 1) * (selector + 1) * (j - 2)
        for j in range(8):
            changed['cc1'][p][j] += (p + 1) * (j - 3)
    runtime = None
    if joint_controller:
        from .cp_runtime import build_runtime
        runtime = build_runtime()
    callback = 0x125200 if joint_controller else 0xC2F800
    image = build_consumers(0x125000 if joint_controller else 0xC2F590, callback)
    record = PROPOSED_VA + RECORDS_OFFSET
    # A deliberately explicit test callback. It is not a production gate.
    gate = asm('\n'.join(('cmp r1, #0', 'bne disabled',
                          f'movw r0, #{record & 0xffff}', f'movt r0, #{record >> 16}',
                          'bx lr', 'disabled:', 'movs r0, #0', 'bx lr')), callback)
    regs = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    saved_regs = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                  UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
    ctx, root, env, out = 0x30000000, 0x30001000, 0x30002000, 0x30003000
    stack, stop = 0x3001F000, 0x3001E000
    token, request = ctx + 0x5000, ctx + 0x6000
    if joint_controller:
        # Fixed RAM addresses are a harness adapter, not a camera hook. It
        # checks the actual consumer context/parameter/domain against the
        # same caller-owned request used by all four controller components.
        target = runtime.entries['nr_component'] | 1
        gate = asm('\n'.join(('push {r4, lr}',
            f'movw r4, #{request & 0xffff}', f'movt r4, #{request >> 16}',
            'ldr r12, [r4, #8]', 'cmp r0, r12', 'bne rejected',
            'ldr r12, [r4, #16]', 'cmp r1, r12', 'bne rejected',
            'cmp r2, #1', 'beq matrix', 'cmp r2, #2', 'beq chroma',
            'cmp r2, #3', 'bne rejected', 'ldr r12, [r4, #20]',
            'cmp r3, r12', 'bne rejected', 'chroma:', 'movs r2, #1',
            'b invoke', 'matrix:', 'movs r2, #0', 'invoke:', 'mov r1, r4',
            f'movw r0, #{token & 0xffff}', f'movt r0, #{token >> 16}',
            f'movw r12, #{target & 0xffff}', f'movt r12, #{target >> 16}',
            'blx r12', 'pop {r4, pc}', 'rejected:', 'movs r0, #0', 'pop {r4, pc}')), callback)
    counts = dict(matrix=0, primary_cc1=0, secondary_cc1=0)
    stage_calls = []

    def prepare(u, domain=0):
        u.mem_write(request, struct.pack('<6I', 0x51515151, domain+1, ctx, 0, 0, domain))
        u.reg_write(UC_ARM_REG_R0, token)
        u.reg_write(UC_ARM_REG_R1, request)
        u.reg_write(UC_ARM_REG_SP, stack)
        u.reg_write(UC_ARM_REG_LR, stop | 1)
        u.emu_start(runtime.entries['nr_prepare'] | 1, stop, count=12000000)
        if u.reg_read(UC_ARM_REG_PC) != stop or u.reg_read(UC_ARM_REG_R0) != 1:
            raise AssertionError('Complete joint controller rejected the explicit native basis')

    def machine(recipe, sums, adjustments):
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(CP_BASE, (len(cp) + 4095) & ~4095)
        u.mem_write(CP_BASE, cp)
        for start, size in ((0x1790000, 0x10000), (0x1A90000, 0x10000), (ctx, 0x20000)):
            u.mem_map(start, size)
        u.mem_write(ctx, struct.pack('<2I', root, env))
        u.mem_write(env + 0x1A0, struct.pack('<3H', *sums))
        # These synthetic unit cells exactly supply the authored raw basis.
        # This is not a claim that a current camera has these selectors/banks.
        u.mem_write(0x1794E60 + 0x1E0, bytes.fromhex(recipe['basis']['matrix_hex']))
        u.mem_write(0x1792960 + 0x1250, bytes.fromhex(recipe['basis']['cc1_hex']))
        u.mem_write(0x1A9D964 + 0x34, struct.pack('<4b', *adjustments[:4]))
        u.mem_write(0x1A9D964 + 0x30, bytes(adjustments[4:]))
        # Distinct native global data follows the eight secondary CC1 values.
        u.mem_write(0x1792960 + 0xF00, struct.pack('<16h', *range(-16, 0)))
        raw, _ = compile_pack(cp, [recipe] + [None] * 5, [bytes(1215)] * 6)
        u.mem_write(PROPOSED_VA, raw)
        u.mem_write(image.base, image.code)
        u.mem_write(callback, gate)
        if joint_controller:
            u.mem_write(runtime.base, runtime.code)
            prepare(u)
        return u

    def call(u, at, args, expected_stage=None):
        observed = []
        def trace(cpu, pc, size, unused):
            if pc == callback:
                observed.append([cpu.reg_read(r) for r in regs])
        hook = u.hook_add(UC_HOOK_CODE, trace)
        for r, value in zip(regs, args):
            u.reg_write(r, value)
        original = [0x12340000 + i * 0x111 for i in range(len(saved_regs))]
        for r, value in zip(saved_regs, original):
            u.reg_write(r, value)
        u.reg_write(UC_ARM_REG_SP, stack)
        u.reg_write(UC_ARM_REG_LR, stop | 1)
        u.mem_write(out, b'\xA5' * 64)
        u.emu_start(at | 1, stop, count=50000)
        u.hook_del(hook)
        if u.reg_read(UC_ARM_REG_PC) != stop or u.reg_read(UC_ARM_REG_SP) != stack:
            raise AssertionError('Consumer did not return with its exact stack')
        if [u.reg_read(r) for r in saved_regs] != original:
            raise AssertionError('Consumer clobbered a callee-saved register')
        if expected_stage is not None:
            if observed != [expected_stage]:
                raise AssertionError('Native context/parameter/domain callback ABI differs')
            stage_calls.extend(observed)
        elif observed:
            raise AssertionError('Unmodified native consumer unexpectedly entered callback')
        return bytes(u.mem_read(out, 64)), u.reg_read(UC_ARM_REG_R0)

    def add_values(raw, values):
        raw = bytearray(raw)
        for i, value in enumerate(values):
            old = struct.unpack_from('<H', raw, 2 * i)[0]
            struct.pack_into('<H', raw, 2 * i, (old + value) & 65535)
        return bytes(raw)

    for recipe in (neutral, changed):
        for parameter in (0, 21, 36):
            for selector in (*range(16), 16, 255):
                for sums in ((1024, 1024, 1024), (997, 1003, 1109)):
                    u = machine(recipe, sums, (0,) * 8)
                    args = (out, selector, ctx, parameter)
                    baseline, ret = call(u, NATIVE_MATRIX, args)
                    actual, got_ret = call(u, image.entries['matrix'], args,
                                           [ctx, parameter, 1, 0xffffffff])
                    delta = []
                    chosen = selector if selector < 16 else 0
                    for p in range(3):
                        a, b, c, d, e, f = [recipe['matrix'][p][chosen][j] - neutral['matrix'][p][chosen][j] for j in range(6)]
                        delta += [a+b, -a, -b, -c, c+d, -d, -e, -f, e+f]
                    expected = add_values(baseline, delta) if parameter == 0 else baseline
                    if actual != expected or got_ret != ret:
                        raise AssertionError(('matrix', parameter, selector, sums))
                    counts['matrix'] += 1
            for adjustments in ((0,) * 8, (1, -2, 3, -4, 5, 6, 7, 8)):
                u = machine(recipe, (1024,) * 3, adjustments)
                args = (out, parameter, ctx, 0)
                baseline, ret = call(u, NATIVE_PRIMARY_CC1, args)
                actual, got_ret = call(u, image.entries['primary_cc1'], args,
                                       [ctx, parameter, 2, 0xffffffff])
                delta = [recipe['cc1'][p][j] - neutral['cc1'][p][j] for p in range(3) for j in range(8)]
                if actual != (add_values(baseline, delta) if parameter == 0 else baseline) or got_ret != ret:
                    raise AssertionError(('primary', parameter, adjustments))
                counts['primary_cc1'] += 1
                for domain in (0, 1):
                    if joint_controller:
                        prepare(u, domain)
                    args = (out, parameter, domain, ctx)
                    baseline, ret = call(u, NATIVE_SECONDARY_CC1, args)
                    actual, got_ret = call(u, image.entries['secondary_cc1'], args,
                                           [ctx, parameter, 3, domain])
                    delta = [recipe['cc1'][0][j] - neutral['cc1'][0][j] for j in range(8)]
                    if actual != (add_values(baseline, delta) if parameter == 0 else baseline) or got_ret != ret:
                        raise AssertionError(('secondary', parameter, adjustments, domain))
                    counts['secondary_cc1'] += 1
    return dict(schema='a7cr-native-consumer-instruction-probe/1', passed=True,
                cases=counts, case_count=sum(counts.values()), source_sha256=CP_SHA256,
                wrapper_sha256=hashlib.sha256(image.code).hexdigest(), wrapper_bytes=len(image.code),
                entries=image.entries, gate_callback_calls=len(stage_calls),
                dynamic_row_sums_preserved=True, user_adjustments_preserved=True,
                secondary_global_tail_preserved=True, callee_saved_registers_preserved=True,
                joint_activation_proven=False, synthetic_parameter0_gate=not joint_controller,
                compiled_joint_controller_used=joint_controller,
                controller_bytes=len(runtime.code) if runtime else 0,
                installed_firmware_generated=False, camera_io=False,
                limitations=['Synthetic RAM and authored raw basis, not a current body readback',
                             'The harness callback is not a camera producer hook or scheduling proof',
                             'No actual ISP or recording-mode validation'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--joint-controller', action='store_true')
    args = p.parse_args()
    result = probe_consumers(args.cp.read_bytes(), joint_controller=args.joint_controller)
    args.out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('passed', 'case_count', 'cases', 'camera_io')}))


if __name__ == '__main__':
    main()
