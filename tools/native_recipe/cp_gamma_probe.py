"""Run the complete native Gamma builder with a bounded context-bound adapter.

The adapter uses synthetic caller-owned input/request/token addresses. It is
not a production binding to the camera scheduler. Every Gamma callee executes
original instructions; a native logging path stops a case as a failure.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import struct

from .cp_gamma import (build_gamma, prototype_patches, NATIVE_GAMMA_BUILDER, SELECTOR_CALL,
                       SHADOW_TABLE_VA, SHADOW_TABLE_FILE)
from .cp_pack import (CP_BASE, CP_SHA256, PROPOSED_VA, compile_pack, source_records,
                      NATIVE_ROUTES_VA, RECORDS_OFFSET, RECORD_BYTES, GAMMA_OFFSET)
from .cp_runtime import build_runtime, TOKEN_BYTES
from .cp_runtime_probe import RuntimeMachine
from .schema import neutral_recipe


def probe_gamma(cp):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
        UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact A7CR 2.53 CP is required')
    runtime = build_runtime()
    wrapper, gate_at = build_gamma(0x125000, 0x125100), 0x125100
    patches = prototype_patches(cp, wrapper)
    templates, table, routes = source_records(cp)
    input_at, output, aux = 0x30007000, 0x30008000, 0x3000A000
    request, token = RuntimeMachine.request, RuntimeMachine.token
    # This binding is explicit harness state, never inferred from a marker.
    gate = asm('\n'.join((
        'push {r4-r7, lr}', 'sub sp, #4', 'mov r6, r0', 'mov r7, r1',
        f'movw r4, #{request & 65535}', f'movt r4, #{request >> 16}',
        f'movw r5, #{token & 65535}', f'movt r5, #{token >> 16}',
        f'movw r12, #{input_at & 65535}', f'movt r12, #{input_at >> 16}',
        'cmp r0, r12', 'bne reject', 'cmp r3, #4', 'bne reject',
        'ldr r0, [r4, #20]', 'cmp r7, r0', 'bne reject', 'cmp r7, #1', 'bhi reject',
        'ldr r0, [r4, #12]', 'add.w r0, r0, #249', 'ldr r1, [r6, #12]',
        'cmp r0, r1', 'bne reject',
        'movw r0, #0x4dd8', 'movt r0, #0xe0', 'ldr r0, [r0]', 'cmp r0, #2', 'beq reject',
        'ldrb r0, [r6, #6]', 'cmp r0, #1', 'bne reject',
        'ldrb r0, [r6, #5]', 'cbnz r0, reject',
        'ldrb r0, [r6, #17]', 'cbnz r0, reject',
        'ldr r0, [r6, #24]', 'cbnz r0, reject',
        'ldr r0, [r6, #28]', 'cbnz r0, reject',
        'ldr r0, [r6, #32]', 'cmp r0, #2', 'beq reject',
        'ldrb r0, [r6, #4]', 'cbz r0, after_domain',
        'ldr r0, [r6, #40]', 'cmp r0, #2', 'bls reject',
        'after_domain:', 'ldrb r0, [r6, #45]', 'cmp r0, #1', 'beq reject',
        'ldrb r0, [r6, #52]', 'cbnz r0, reject',
        'mov r0, r5', 'mov r1, r4', 'movs r2, #2',
        f'movw r12, #{(runtime.entries["nr_component"] | 1) & 65535}',
        f'movt r12, #{runtime.entries["nr_component"] >> 16}', 'blx r12', 'b done',
        'reject:', 'mov r0, r5',
        f'movw r12, #{(runtime.entries["nr_end"] | 1) & 65535}',
        f'movt r12, #{runtime.entries["nr_end"] >> 16}', 'blx r12', 'movs r0, #0',
        'done:', 'add sp, #4', 'pop {r4-r7, pc}',
    )), gate_at)
    recipes = []
    for slot in range(6):
        recipe = copy.deepcopy(neutral_recipe())
        for index, curve in enumerate(recipe['gamma']):
            end = curve['y'][-1]
            exponent = 1.08 + slot*0.12 + index*0.003
            curve['y'] = [round(end*(i/128)**exponent) for i in range(129)]
        recipes.append(recipe)
    pack, _ = compile_pack(cp, recipes, [bytes(1215)]*6)

    def machine(slot, domain, mode='custom', failure=None):
        m = RuntimeMachine.__new__(RuntimeMachine)
        m.image, m.templates, m.table_routes = runtime, templates, table+routes
        m.u = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(0x100000, 0x3000000)
        u.mem_map(m.context, 0x20000)
        u.mem_write(CP_BASE, cp)
        u.mem_write(PROPOSED_VA, pack)
        u.mem_write(runtime.base, runtime.code)
        u.mem_write(m.context, struct.pack('<2I', m.root, m.environment))
        m.configure_basis(recipes[slot])
        m.set_request(slot=slot, domain=domain)
        assert m.prepare() == 1
        u.mem_write(input_at+12, struct.pack('<I', 249+slot))
        u.mem_write(input_at+6, b'\x01')
        u.mem_write(input_at+4, bytes([domain]))
        u.mem_write(input_at+40, struct.pack('<I', 3 if domain else 0))
        if mode != 'baseline':
            for at, raw in patches.items():
                if mode == 'reference' and at == SELECTOR_CALL-CP_BASE:
                    continue
                u.mem_write(CP_BASE+at, raw)
            u.mem_write(gate_at, gate)
        if mode == 'reference':
            # Original selector and builder, with only the native ST rows'
            # table data replaced. Native 52-row bounds remain untouched.
            first, second = struct.unpack_from('<2I', routes)
            authored = patches[SHADOW_TABLE_FILE][52*28+slot*56:52*28+(slot+1)*56]
            u.mem_write(SHADOW_TABLE_VA+first*28, authored[:28])
            u.mem_write(SHADOW_TABLE_VA+second*28, authored[28:])
        if failure == 'no_token':
            m.call('nr_end', token)
        elif failure == 'wrong_owner':
            m.set_request(slot=slot, domain=domain, owner=0x2222)
        elif failure == 'wrong_slot':
            u.mem_write(input_at+12, struct.pack('<I', 249+(slot+1) % 6))
        elif failure == 'raw_disabled':
            u.mem_write(input_at+6, b'\x00')
        elif failure == 'priority':
            u.mem_write(input_at+5, b'\x01')
        elif failure == 'global_priority':
            u.mem_write(0xE04DD8, struct.pack('<I', 2))
        elif failure == 'mode_11':
            u.mem_write(input_at+0x11, b'\x01')
            u.mem_write(input_at+0x14, struct.pack('<I', 1))
        elif failure == 'mode_18':
            u.mem_write(input_at+0x18, struct.pack('<I', 1))
        elif failure == 'mode_1c':
            u.mem_write(input_at+0x1c, struct.pack('<I', 1))
        elif failure == 'mode_20':
            u.mem_write(input_at+0x20, struct.pack('<I', 2))
        elif failure == 'mode_28':
            u.mem_write(input_at+0x28, struct.pack('<I', 2))
        elif failure == 'mode_2d':
            u.mem_write(input_at+0x2d, b'\x01')
        elif failure == 'mode_34':
            u.mem_write(input_at+0x34, b'\x01')
            u.mem_write(input_at+0x3c, b'\x01')
        elif failure == 'basis_changed':
            u.mem_write(0x1794E60+0x196, b'\x01')
        elif failure == 'cc1_override':
            m.configure_basis(recipes[slot], override=True)
        elif failure in ('zero_pack', 'bad_pack', 'inactive_pack'):
            if failure == 'zero_pack':
                u.mem_write(PROPOSED_VA, bytes(len(pack)))
            elif failure == 'bad_pack':
                u.mem_write(PROPOSED_VA, b'BADMAGIC')
            else:
                reset_pack, _ = compile_pack(cp, [None]*6, [bytes([3])*1215]*6)
                u.mem_write(PROPOSED_VA, reset_pack)
            assert m.prepare() == 0
        return m

    def run(m):
        u = m.u
        reads, writes, callbacks, selector_returns, caller_returns = set(), set(), [], [], []
        regs = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
        saved = [0x71610000+i*0x123 for i in range(8)]
        for reg, val in zip(regs, saved):
            u.reg_write(reg, val)
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3),
                            (0, input_at, output, aux)):
            u.reg_write(reg, val)
        u.reg_write(UC_ARM_REG_SP, m.stack)
        u.reg_write(UC_ARM_REG_LR, m.stop | 1)
        def trace(cpu, at, size, unused):
            if at == 0xB443D8:
                raise AssertionError(f'Native Gamma log/assert path at caller {cpu.reg_read(UC_ARM_REG_LR):x}')
            if at == gate_at:
                callbacks.append([cpu.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)])
            if at == 0x42B4AA:
                selector_returns.append(cpu.reg_read(UC_ARM_REG_R0))
            if at == SELECTOR_CALL+4:
                caller_returns.append(cpu.reg_read(UC_ARM_REG_R0))
        def read(cpu, access, at, size, value, unused):
            if PROPOSED_VA+RECORDS_OFFSET <= at < PROPOSED_VA+RECORDS_OFFSET+6*RECORD_BYTES:
                reads.add((at, size))
        def write(cpu, access, at, size, value, unused):
            if not m.context <= at < m.context+0x20000:
                writes.add((at, size))
        u.hook_add(UC_HOOK_CODE, trace)
        u.hook_add(UC_HOOK_MEM_READ, read)
        u.hook_add(UC_HOOK_MEM_WRITE, write)
        u.emu_start(NATIVE_GAMMA_BUILDER | 1, m.stop, count=2000000)
        assert u.reg_read(UC_ARM_REG_PC) == m.stop
        assert u.reg_read(UC_ARM_REG_SP) == m.stack
        assert [u.reg_read(x) for x in regs] == saved
        assert selector_returns == caller_returns and len(selector_returns) == 1
        return dict(output=bytes(u.mem_read(output, 0x1000)), aux=bytes(u.mem_read(aux, 0x1000)),
                    reads=reads, writes=writes, callbacks=callbacks,
                    token=bytes(u.mem_read(token, TOKEN_BYTES)))

    cases, external_writes = [], set()
    for slot in range(6):
        for domain in (0, 1):
            actual = run(machine(slot, domain))
            external_writes.update(actual['writes'])
            reference = run(machine(slot, domain, 'reference'))
            baseline = run(machine(slot, domain, 'baseline'))
            # The original builder includes its selected table row in four
            # output words. This reference substitutes ST table *data*, so its
            # row remains 0/10 while the adapter selects 52..63. Check all four
            # identities explicitly, relocate only those words, then compare
            # every byte of both 4 KiB output buffers (no masked intervals).
            original_row = struct.unpack_from('<I', routes, domain*4)[0]
            custom_row = 52+slot*2+domain
            row_fields = {'output': (0x10, 0x14), 'aux': (0x18, 0x20)}
            for name, offsets in row_fields.items():
                expected = bytearray(reference[name])
                for offset in offsets:
                    assert struct.unpack_from('<I', expected, offset)[0] == original_row
                    assert struct.unpack_from('<I', actual[name], offset)[0] == custom_row
                    struct.pack_into('<I', expected, offset, custom_row)
                assert actual[name] == expected
            assert (actual['output'], actual['aux']) != (baseline['output'], baseline['aux'])
            assert actual['callbacks'] == [[input_at, domain, 0, 4]]
            start = PROPOSED_VA+RECORDS_OFFSET+slot*RECORD_BYTES+GAMMA_OFFSET
            # nr_component also reads literal bases. Require actual curve reads.
            assert any(start <= at < start+14*576 for at, size in actual['reads'])
            cases.append(dict(slot=slot+1, domain=domain,
                native_payload_exact_after_row_relocation=True,
                row_metadata={'native': original_row, 'custom': custom_row,
                              'output_offsets': [0x10, 0x14], 'aux_offsets': [0x18, 0x20]},
                differs_from_native_default=True, output_sha256=hashlib.sha256(actual['output']).hexdigest(),
                aux_sha256=hashlib.sha256(actual['aux']).hexdigest()))
    failures = []
    for failure in ('no_token', 'wrong_owner', 'wrong_slot', 'raw_disabled', 'priority',
                    'global_priority', 'mode_11', 'mode_18', 'mode_1c', 'mode_20',
                    'mode_28', 'mode_2d', 'mode_34', 'basis_changed', 'cc1_override'):
        for domain in ((1,) if failure == 'mode_28' else (0, 1)):
            actual = run(machine(0, domain, failure=failure))
            external_writes.update(actual['writes'])
            baseline = run(machine(0, domain, 'baseline', failure=failure))
            assert actual['output'] == baseline['output'] and actual['aux'] == baseline['aux']
            assert actual['token'] == bytes(TOKEN_BYTES)
            failures.append(dict(reason=failure, domain=domain, native_fallback_exact=True,
                                 token_revoked=True))
    package_fallbacks = []
    for failure in ('zero_pack', 'bad_pack', 'inactive_pack'):
        for slot in range(6):
            for domain in (0, 1):
                actual = run(machine(slot, domain, failure=failure))
                baseline = run(machine(slot, domain, 'baseline', failure=failure))
                assert actual['output'] == baseline['output'] and actual['aux'] == baseline['aux']
                assert actual['token'] == bytes(TOKEN_BYTES)
                package_fallbacks.append(dict(reason=failure, slot=slot+1, domain=domain,
                    native_fallback_exact=True, token_revoked=True))
    transitions = []
    for slot in range(6):
        for domain in (0, 1):
            m = machine(slot, domain)
            first = run(m)
            # Exercise the AP's old-BIN pack clear and the next native install
            # in the same simulated memory. Do not reset output/aux buffers;
            # stale custom output would fail the full fallback comparison.
            table_before = bytes(m.u.mem_read(SHADOW_TABLE_VA, 64*28))
            m.call('nr_end', token)
            m.u.mem_write(PROPOSED_VA, bytes(len(pack)))
            assert m.prepare() == 0
            old = run(m)
            baseline = run(machine(slot, domain, 'baseline', failure='zero_pack'))
            assert (old['output'], old['aux']) == (baseline['output'], baseline['aux'])
            assert old['token'] == bytes(TOKEN_BYTES)
            m.u.mem_write(PROPOSED_VA, pack)
            assert m.prepare() == 1
            again = run(m)
            assert (again['output'], again['aux']) == (first['output'], first['aux'])
            assert bytes(m.u.mem_read(SHADOW_TABLE_VA, 64*28)) == table_before
            transitions.append(dict(slot=slot+1, domain=domain,
                sequence=['native_pack', 'zero_pack', 'native_pack'],
                native_fallback_exact=True, custom_reentry_exact=True,
                shadow_table_preserved=True, output_buffers_reset_between_generations=False))
    return dict(schema='a7cr-native-gamma-consumer-probe/2', source_sha256=CP_SHA256,
        controller_source_sha256=runtime.source_sha256, wrapper_bytes=len(wrapper.code),
        wrapper_sha256=hashlib.sha256(wrapper.code).hexdigest(),
        callback_bytes=len(gate), callback_sha256=hashlib.sha256(gate).hexdigest(),
        native_builder='0x42be40', native_selector='0x42b340',
        slot_domain_cases=cases, fallback_cases=failures, package_fallback_cases=package_fallbacks, passed=True,
        pack_transition_cases=transitions,
        gamma_table_outside_ap_mutable_window=True, native_selector_bounds_preserved=True,
        shadow_table_va=hex(SHADOW_TABLE_VA),
        register_and_stack_preservation=True, native_gamma_callees_stubbed=False,
        native_selector_return_preserved=True,
        observed_writes_outside_synthetic_context=[dict(address=hex(at), bytes=size)
            for at, size in sorted(external_writes)],
        adapter='fixed synthetic input/request/token addresses with compiled joint controller',
        joint_producer_activation_accepted=False, camera_io=False)


def main():
    if not __debug__:
        raise SystemExit('Run without -O so instruction assertions remain enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cp', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    report = probe_gamma(args.cp.read_bytes())
    raw = json.dumps(report, indent=2)+'\n'
    if args.json:
        args.json.write_text(raw)
    print(raw, end='')


if __name__ == '__main__':
    main()
