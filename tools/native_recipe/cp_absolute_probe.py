"""Actual native-instruction oracle for absolute matrix/CC1 components.

No native consumer or adjustment callee is stubbed. A constructed per-call
lease checks all four acquire arguments and returns a caller-owned binding;
this is not an asynchronous producer or a successful joint-stage callback.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import struct

from .cp_absolute import build_absolute, caller_patches, CALL_SITES, OUTPUT_BYTES
from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, RECORDS_OFFSET, RECORD_BYTES, compile_pack
from .schema import neutral_recipe

NATIVE = {1: 0x7512AA, 2: 0x7514FC, 3: 0x751854}
NAMES = {1: 'matrix', 2: 'primary_cc1', 3: 'secondary_cc1'}
MATRIX, CHROMA = 0x1794E60, 0x1792960
CONTEXT, ROOT, ENV, USER = 0x30000000, 0x30001000, 0x30002000, 0x30002800
OUTPUT, BACKUP, BINDING, RESULT, TAIL, LEASE = (0x30003000, 0x30004000, 0x30005000,
    0x30006000, 0x30007000, 0x30008000)
STACK, STOP, GATE = 0x3001F000, 0x3001E000, 0x127F00


def probe_absolute(cp, *, profile21=False, sd260_bundle=None):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_PROT_READ
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
        UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC)
    from tools.video_lut.clang_thumb import asm
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact A7CR 2.53 CP is required')
    contract = 3 if profile21 else 2
    gate_address = GATE
    if sd260_bundle is None:
        image = build_absolute(cp, GATE)
    else:
        # Isolated arithmetic only. Execute the actual selected absolute
        # image against a per-call test binding. No generation is present
        # or credited. Parent replay separately exercises real admissions.
        commit = sd260_bundle.images['commit']
        if not profile21 or not commit.sd260_profile21:
            raise ValueError('Choose the explicit SD 2.60 profile for this arithmetic check')
        contract = 2
        image = sd260_bundle.images['absolute']
        gate_address = commit.entries['nc_absolute_acquire']
    fragments = caller_patches(cp, image)
    recipes = []
    for slot in range(6):
        r = copy.deepcopy(neutral_recipe(contract=contract))
        for p in range(3):
            for s in range(16):
                for j in range(6):
                    r['matrix'][p][s][j] += (slot+1)*(p+1)*(j-2)+s
            for j in range(8):
                r['cc1'][p][j] += (slot+1)*(j-3)
        if slot == 5:
            for p in range(3):
                r['cc1'][p][0] = -32700
                r['cc1'][p][4:8] = [0, 1023, 1, 1022]
        recipes.append(r)
    pack, _ = compile_pack(cp, recipes, [bytes(1215)]*6)
    gate = asm('\n'.join((
        f'movw r12, #{LEASE & 65535}', f'movt r12, #{LEASE >> 16}',
        'push {r4, lr}',
        'ldr r4, [r12]', 'cmp r0, r4', 'bne reject',
        'ldr r4, [r12, #4]', 'cmp r1, r4', 'bne reject',
        'ldr r4, [r12, #8]', 'cmp r2, r4', 'bne reject',
        'ldr r4, [r12, #12]', 'cmp r3, r4', 'bne reject',
        'ldr r0, [r12, #16]', 'pop {r4, pc}',
        'reject:', 'movs r0, #0', 'pop {r4, pc}',
    )), gate_address)
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x100000, 0x3000000)
    u.mem_map(CONTEXT, 0x20000)
    u.mem_write(CP_BASE, cp)
    u.mem_write(PROPOSED_VA, pack)
    u.mem_write(image.base, image.code)
    u.mem_write(gate_address, gate)
    # Actual emulated writes to these admitted inputs fault. Host fixture setup
    # writes intentionally bypass page permissions between invocations.
    u.mem_protect(PROPOSED_VA, 0x12000, UC_PROT_READ)
    u.mem_protect(BINDING, 0x1000, UC_PROT_READ)
    u.mem_protect(TAIL, 0x1000, UC_PROT_READ)
    registers = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    saved_regs = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                  UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
    original_regs = [0x71610000+i*0x123 for i in range(8)]
    tail_bytes = struct.pack('<16H', *[0x7000+i*71 for i in range(16)])
    max_stack_bytes = 0

    def run(stage, slot=0, selector=0, parameter=0, domain=0, sums=(1024, 1024, 1024),
            adjustments=(0,)*8, adjustment_source='global', matrix_bank=0, cc1_bank=0,
            override=(0, 0, 0, 0), oracle=False, native=False, event=None,
            lease_mismatch=None, binding_mode='candidate', previous_result=0, through_call=None):
        nonlocal max_stack_bytes
        recipe = recipes[slot]
        u.mem_write(ROOT, bytes(0x1000))
        u.mem_write(ENV, bytes(0x1000))
        u.mem_write(CONTEXT, struct.pack('<3I', ROOT, ENV, USER))
        u.mem_write(ENV+0x1A0, struct.pack('<3H', *sums))
        u.mem_write(MATRIX, bytes(0x7000))
        u.mem_write(CHROMA, bytes(0x2000))
        u.mem_write(0x179176C, bytes([8 if adjustment_source == 'disabled' else 0]))
        u.mem_write(ROOT+0x1E8, bytes([adjustment_source == 'context']))
        u.mem_write(0x1A9D964+0x34, struct.pack('<4b', *adjustments[:4]))
        u.mem_write(0x1A9D964+0x30, bytes(adjustments[4:]))
        u.mem_write(USER+0x1A, struct.pack('<4b', *adjustments[:4]))
        u.mem_write(USER+0x1E, bytes(adjustments[4:]))
        if adjustment_source == 'context':
            u.mem_write(0x1A9D964+0x30, bytes([99]*8))
        u.mem_write(ROOT+3, bytes([override[0]]))
        u.mem_write(0x1794961, bytes([override[1]]))
        u.mem_write(ROOT+0x1E0, struct.pack('<I', override[2]))
        u.mem_write(ROOT+0x6B, bytes([override[3]]))
        if parameter <= 56:
            u.mem_write(MATRIX+0x196+parameter, bytes([matrix_bank]))
            u.mem_write(CHROMA+0x1200+parameter, bytes([cc1_bank]))
        m_bank = matrix_bank if matrix_bank <= 55 else 0
        c_bank = cc1_bank if cc1_bank <= 39 else 0
        selected = selector if selector <= 15 else 0
        if oracle:
            m = recipe['matrix']
            cc = recipe['cc1'][0]+[(recipe['cc1'][p][i]-recipe['cc1'][0][i]) & 65535
                                 for p in (1, 2) for i in range(8)]
            chroma = struct.pack('<24H', *[x & 65535 for x in cc])+bytes(16)
        elif profile21 and parameter == 21:
            from .cp_absolute_profile_probe import profile21_reference
            matrix, chroma = profile21_reference()
            values = struct.unpack('<288h', matrix)
            m = [[list(values[p*96+s*6:p*96+s*6+6]) for s in range(16)] for p in range(3)]
        else:
            values = struct.unpack('<288h', bytes.fromhex(recipe['basis']['matrix_hex']))
            m = [[list(values[p*96+s*6:p*96+s*6+6]) for s in range(16)] for p in range(3)]
            chroma = bytes.fromhex(recipe['basis']['cc1_hex'])
        if m_bank < 32:
            matrix_at = MATRIX+0x1E0+m_bank*768
            matrix_bytes = struct.pack('<288h', *[x for p in m for row in p for x in row])
        else:
            matrix_at = MATRIX+0x61E0+((m_bank+0xE0) & 255)*48
            matrix_bytes = struct.pack('<18h', *[x for p in m for x in p[selected if oracle else 0]])
        u.mem_write(matrix_at, matrix_bytes)
        u.mem_write(CHROMA+0x1250+c_bank*64, chroma)
        u.mem_write(CHROMA+0xF00, tail_bytes)
        u.mem_write(CHROMA+0xF20, struct.pack('<24H', *[0x1000+i*31 for i in range(24)]))
        u.mem_write(CHROMA+0xF50, struct.pack('<24H', *[0x2000+i*47 for i in range(24)]))
        u.mem_write(TAIL, tail_bytes)
        u.mem_write(OUTPUT, b'\xA5'*64)
        u.mem_write(BACKUP, b'\x5A'*64)
        u.mem_write(RESULT, struct.pack('<I', previous_result))
        record = PROPOSED_VA+RECORDS_OFFSET+slot*RECORD_BYTES
        record = 0 if binding_mode == 'native_only' else record+int(binding_mode == 'unaligned')
        u.mem_write(BINDING, struct.pack('<4I', record, 0 if binding_mode == 'missing_tail' else TAIL,
                                        RESULT, BACKUP))
        expected = [CONTEXT, parameter, stage, domain if stage == 3 else 0xFFFFFFFF, BINDING]
        if lease_mismatch is not None:
            expected[lease_mismatch] ^= 1
        u.mem_write(LEASE, struct.pack('<5I', *expected))
        args = (OUTPUT, selector, CONTEXT, parameter) if stage == 1 else (
            (OUTPUT, parameter, CONTEXT, 0) if stage == 2 else (OUTPUT, parameter, domain, CONTEXT))
        for reg, value in zip(registers, args): u.reg_write(reg, value)
        for reg, value in zip(saved_regs, original_regs): u.reg_write(reg, value)
        u.reg_write(UC_ARM_REG_SP, STACK)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        stats = dict(helper=0, callback=0, live_reads=0, injected=False, finish=False, minimum_sp=STACK)
        def inject():
            address, length = (MATRIX, 0x7000) if stage == 1 else (CHROMA, 0x2000)
            u.mem_write(address, bytes((i*37+13) & 255 for i in range(length)))
            stats['injected'] = True
        def trace(cpu, at, size, unused):
            stats['minimum_sp'] = min(stats['minimum_sp'], cpu.reg_read(UC_ARM_REG_SP))
            if at == gate_address:
                stats['callback'] += 1
                assert cpu.reg_read(UC_ARM_REG_SP) % 8 == 0
                assert [cpu.reg_read(r) for r in registers] == [CONTEXT, parameter, stage,
                    domain if stage == 3 else 0xFFFFFFFF]
            if at == 0x7515DA:
                stats['helper'] += 1
            if at == image.entries['finish']:
                stats['finish'] = True
                if event == 'after_native' and not stats['injected']: inject()
            if native and event == 'after_native' and at == STOP and not stats['injected']:
                inject()
        def read(cpu, access, at, size, value, unused):
            in_global = MATRIX <= at < MATRIX+0x7000 or CHROMA <= at < CHROMA+0x2000
            if stats['finish'] and in_global:
                raise AssertionError('Absolute reconstruction read a live native bank')
            data_read = size == 2 and (MATRIX+0x1E0 <= at < MATRIX+0x7000 if stage == 1
                                      else CHROMA+0xF00 <= at < CHROMA+0x2000)
            if data_read:
                stats['live_reads'] += 1
                trigger = 1 if event == 'first_read' else 4 if event == 'mid_read' else -1
                if stats['live_reads'] == trigger and not stats['injected']: inject()
        h1 = u.hook_add(UC_HOOK_CODE, trace)
        h2 = u.hook_add(UC_HOOK_MEM_READ, read)
        entry = NATIVE[stage] if native else image.entries[NAMES[stage]]
        stop = STOP
        if through_call is not None:
            u.mem_write(through_call, fragments[through_call-CP_BASE])
            entry, stop = through_call, through_call+4
        u.emu_start(entry | 1, stop, count=100000)
        u.hook_del(h1); u.hook_del(h2)
        assert u.reg_read(UC_ARM_REG_PC) == stop and u.reg_read(UC_ARM_REG_SP) == STACK
        assert [u.reg_read(r) for r in saved_regs] == original_regs
        assert stats['callback'] == (0 if native else 1)
        max_stack_bytes = max(max_stack_bytes, STACK-stats['minimum_sp'])
        return dict(output=bytes(u.mem_read(OUTPUT, 64)), backup=bytes(u.mem_read(BACKUP, 64)),
            result=struct.unpack('<I', u.mem_read(RESULT, 4))[0], ret=u.reg_read(UC_ARM_REG_R0), **stats)

    counts = dict(matrix=0, primary_cc1=0, secondary_cc1=0, fallback=0, native_only=0,
                  race=0, sticky_result=0, caller_patch=0)
    def accepted(stage, **kwargs):
        actual = run(stage, **kwargs)
        oracle = run(stage, oracle=True, native=True, **kwargs)
        baseline = run(stage, native=True, **kwargs)
        extent = OUTPUT_BYTES[stage]
        assert actual['output'] == oracle['output'] and actual['ret'] == oracle['ret']
        assert actual['backup'][:extent] == baseline['output'][:extent]
        assert actual['backup'][extent:] == b'\x5A'*(64-extent)
        assert actual['helper'] == baseline['helper'] == (0 if stage == 1 else 1)
        assert actual['result'] == 1
        counts[NAMES[stage]] += 1
    if profile21:
        # Exercise the actual matrix and single-call CC1 arithmetic *after*
        # an explicit synthetic acquisition. This control is independent of
        # the linked worker tests which exercise admission and restoration.
        for slot in range(6):
            opts = dict(slot=slot, parameter=21, domain=1, matrix_bank=1, cc1_bank=1)
            for selector in (*range(16), 16, 255):
                for sums in ((1024,)*3, (997, 1003, 1109), (65535, 0, 32768)):
                    accepted(1, selector=selector, sums=sums, **opts)
            for source in ('global', 'context', 'disabled'):
                for adjustments in ((0,)*8, (-128, 127, -1, 1, 0, 255, 1, 254)):
                    for stage in (2, 3):
                        accepted(stage, adjustment_source=source,
                                 adjustments=adjustments, **opts)
            denied = run(2, override=(1, 1, 1, 2), **opts)
            original = run(2, override=(1, 1, 1, 2), native=True, **opts)
            assert denied['output'] == original['output'] and denied['result'] == 4
            assert denied['ret'] == original['ret'] and denied['helper'] == original['helper'] == 1
            counts['fallback'] += 1
        return dict(passed=True, contract=contract, parameter=21, counts=counts,
                    case_count=sum(counts.values()), maximum_observed_stack_bytes=max_stack_bytes,
                    acquire='synthetic per-call lease', camera_io=False,
                    full_worker_or_joint_commit_accepted=False)
    for slot in range(6):
        for selector in (*range(16), 16, 255):
            for sums in ((1024,)*3, (997, 1003, 1109), (65535, 0, 32768)):
                accepted(1, slot=slot, selector=selector, sums=sums, matrix_bank=(0, 1, 31, 32, 55, 56)[slot])
        for source in ('global', 'context', 'disabled'):
            for adjustments in ((0,)*8, (-128, 127, -1, 1, 0, 255, 1, 254)):
                accepted(2, slot=slot, adjustment_source=source, adjustments=adjustments, cc1_bank=(0, 1, 39, 40, 255, 0)[slot])
                for domain in (0, 1):
                    accepted(3, slot=slot, domain=domain, adjustment_source=source,
                             adjustments=adjustments, cc1_bank=(0, 1, 39, 40, 255, 0)[slot])

    def fallback(stage, status, **kwargs):
        actual, expected = run(stage, **kwargs), run(stage, native=True, **kwargs)
        assert actual['output'] == expected['output'] and actual['ret'] == expected['ret']
        assert actual['helper'] == expected['helper']
        assert actual['result'] == status
        counts['fallback'] += 1
    for stage in (1, 2, 3):
        for parameter in (1, 21, 36, 53, 54, 55, 56, 57, 0xFFFFFFFF):
            fallback(stage, 2, parameter=parameter)
        for mismatch in range(4):
            fallback(stage, 0, lease_mismatch=mismatch)
        fallback(stage, 5, binding_mode='unaligned')
    for domain in (2, 255): fallback(3, 3, domain=domain)
    fallback(3, 5, binding_mode='missing_tail')
    for root_flag in (0, 1):
        for global_flag in (0, 1):
            for mode in (0, 1, 2):
                for selector in (0, 2):
                    override = (root_flag, global_flag, mode, selector)
                    if root_flag and global_flag and mode and selector == 2:
                        fallback(2, 4, override=override)
                    else:
                        accepted(2, override=override)
    for stage in (1, 2, 3):
        for parameter in (0, 21, 53, 54, 57):
            expected = 2 if stage != 1 and (parameter == 53 or parameter > 56) else 6
            fallback(stage, expected, parameter=parameter, binding_mode='native_only')
            counts['native_only'] += 1
    fallback(3, 3, domain=2, binding_mode='native_only')
    counts['native_only'] += 1
    for prior in (2, 3, 4, 5, 7):
        value = run(1, previous_result=prior)
        assert value['result'] == prior
        counts['sticky_result'] += 1
    assert run(1, previous_result=6)['result'] == 7
    assert run(1, binding_mode='native_only', previous_result=1)['result'] == 7
    counts['sticky_result'] += 2

    race_cases = []
    for stage in (1, 2, 3):
        for slot in range(6):
            for event in ('first_read', 'mid_read', 'after_native'):
                params = dict(slot=slot, selector=7, domain=slot % 2, sums=(997, 1003, 1109),
                              adjustments=(-128, 127, -1, 1, 0, 255, 1, 254))
                oracle = run(stage, native=True, oracle=True, **params)
                baseline = run(stage, native=True, **params)
                actual = run(stage, event=event, **params)
                native_changed = run(stage, native=True, event=event, **params)
                assert actual['injected'] and actual['result'] == 1
                assert actual['output'] == oracle['output'] and actual['ret'] == oracle['ret']
                extent = OUTPUT_BYTES[stage]
                assert actual['backup'][:extent] == native_changed['output'][:extent]
                if event != 'after_native':
                    assert native_changed['output'] != baseline['output']
                race_cases.append(dict(stage=stage, slot=slot+1, timing=event,
                    authored_output_matches_frozen_native_oracle=True, backup_matches_actual_native_call=True,
                    native_output_changed=event != 'after_native'))
                counts['race'] += 1
    for address, name, before in CALL_SITES:
        stage = next(k for k, value in NAMES.items() if value == name)
        actual = run(stage, through_call=address)
        oracle = run(stage, native=True, oracle=True)
        assert actual['result'] == 1 and actual['output'] == oracle['output'] and actual['ret'] == oracle['ret']
        counts['caller_patch'] += 1
    # AP legacy/reset adoption can clear every native pack byte. No native-only
    # or rejected acquisition may depend on the former recipe allocation.
    u.mem_write(PROPOSED_VA, bytes(len(pack)))
    for stage in (1, 2, 3):
        fallback(stage, 6, binding_mode='native_only')
        fallback(stage, 0, lease_mismatch=0)
    counts['native_only'] += 3
    return dict(schema='a7cr-absolute-consumer-instruction-probe/1', passed=True,
        source_sha256=CP_SHA256, component_source_sha256=image.source_sha256,
        code_sha256=hashlib.sha256(image.code).hexdigest(), code_bytes=len(image.code),
        entries={name: hex(at) for name, at in image.entries.items()}, counts=counts,
        case_count=sum(value for name, value in counts.items() if name != 'native_only'),
        native_only_count_is_fallback_subset=True, zero_native_pack_fallback_cases=6,
        race_cases=race_cases, caller_patches=[dict(address=hex(at), component=name, before=before,
            after=fragments[at-CP_BASE].hex()) for at, name, before in CALL_SITES],
        binding_bytes=16, wrapper_stack_bytes=88, maximum_observed_stack_bytes=max_stack_bytes, BSS_bytes=0,
        native_consumer_or_adjustment_callees_stubbed=False, all_native_returns_and_callee_registers_preserved=True,
        immutable_record_binding_and_tail_pages_enforced=True, live_banks_read_during_absolute_reconstruction=False,
        acquire='Explicit per-invocation context/parameter/stage/domain lease in synthetic RAM',
        full_worker_or_joint_commit_accepted=False, capability_descriptor_release_allowed=False,
        camera_io=False)


def main():
    if not __debug__: raise SystemExit('Run without -O so instruction assertions remain enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path, required=True)
    args = parser.parse_args()
    report = probe_absolute(args.cp.read_bytes())
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({key: report[key] for key in ('passed', 'code_bytes', 'counts', 'camera_io')}))


if __name__ == '__main__': main()
