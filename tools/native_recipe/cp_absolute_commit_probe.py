"""Real admission/acquire plus twelve native consumer callsites, offline only.

The worker RUNNING boundary is explicitly constructed, not obtained by faking
a worker return. Admission, package validation, acquire, native consumers and
result stores all execute their actual compiled/original instructions. This
does not exercise asynchronous workers, final colour derivation or publishing.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import struct

from .cp_absolute import build_absolute, caller_patches, CALL_SITES
from .cp_absolute_probe import (NATIVE, NAMES, MATRIX, CHROMA, CONTEXT, ROOT, ENV,
                                USER, OUTPUT, STACK, STOP)
from .cp_commit import build_commit, STATE_VA as COMMIT_STATE, STATE_BYTES as COMMIT_BYTES
from .cp_lifecycle import build_lifecycle, initial_state, STATE_VA as LIFE_STATE
from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, compile_pack
from .cp_policy import build_policy, INVALID, LEGACY, RESET, RESIDUAL_ONLY, NATIVE as MODE_NATIVE
from .cp_runtime import build_runtime
from .schema import neutral_recipe

OWNER, SOURCE, SNAPSHOT, REQUEST = 0x173DD98, 0x30009000, 0x3000A000, 0x3000B000
REQUEST_ID = 0x71615253


def probe_absolute_commit(cp):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_PROT_READ
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8,
        UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_SP, UC_ARM_REG_LR,
        UC_ARM_REG_PC, UC_ARM_REG_CPSR)

    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Exact pinned A7CR 2.53 CP is required')
    controller = build_runtime()
    policy = build_policy(controller.entries['nr_validate_pack'])
    lifecycle = build_lifecycle()
    commit = build_commit(lifecycle, policy)
    absolute = build_absolute(cp, commit.entries['nc_absolute_acquire'])
    patches = caller_patches(cp, absolute)
    recipes = []
    for slot in range(6):
        recipe = copy.deepcopy(neutral_recipe(contract=2))
        for plane in range(3):
            for selector in range(16):
                for index in range(6):
                    recipe['matrix'][plane][selector][index] += (slot+1)*(plane+1)*(index-2)
            for index in range(8):
                recipe['cc1'][plane][index] += (slot+1)*(index-3)
        recipes.append(recipe)
    packs = {
        'candidate': compile_pack(cp, recipes, [bytes(1215)]*6)[0],
        'reset': compile_pack(cp, [None]*6, [bytes(1215)]*6, contract=2)[0],
        'residual': compile_pack(cp, [None]*6, [bytes([255])*1215]*6, contract=2)[0],
    }
    packs['legacy'] = bytes(len(packs['candidate']))
    packs['invalid'] = b'BADMAGIC'+packs['candidate'][8:]
    expected_modes = dict(candidate=MODE_NATIVE, legacy=LEGACY, invalid=INVALID,
                          reset=RESET, residual=RESIDUAL_ONLY)

    def fnv(raw):
        value = 2166136261
        for byte in raw:
            value = ((value ^ byte)*16777619) & 0xffffffff
        return value

    grids = [bytes([i])*1215 for i in range(6)]
    old = b'A7L6'+struct.pack('<7I', 0x10006, *(fnv(g) for g in grids))+b''.join(grids)
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    u.mem_map(0x100000, 0x3000000)
    u.mem_map(CONTEXT, 0x20000)
    u.mem_write(CP_BASE, cp)
    u.mem_write(0x110000, old)
    for image in (controller, policy, lifecycle, commit, absolute):
        u.mem_write(image.base, image.code)
    for offset, data in patches.items():
        u.mem_write(CP_BASE+offset, data)
    u.mem_protect(PROPOSED_VA, 0x12000, UC_PROT_READ)
    u.reg_write(UC_ARM_REG_CPSR, 0xD3)
    arguments = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)
    preserved = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
                 UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11)
    saved = [0x71610000+i*0x123 for i in range(8)]
    tail = struct.pack('<16H', *[0x7000+i*71 for i in range(16)])
    adjustments = (-128, 127, -1, 1, 0, 255, 1, 254)
    callback_calls = 0
    maximum_consumer_stack = 0

    def word(address):
        return struct.unpack('<I', u.mem_read(address, 4))[0]

    def put(address, value):
        u.mem_write(address, struct.pack('<I', value))

    def call(address, args=(), stop=STOP, consumer=False):
        nonlocal callback_calls, maximum_consumer_stack
        for register, value in zip(arguments, args):
            u.reg_write(register, value)
        for register, value in zip(preserved, saved):
            u.reg_write(register, value)
        u.reg_write(UC_ARM_REG_SP, STACK)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        minimum = STACK
        def trace(cpu, at, size, unused):
            nonlocal callback_calls, minimum
            minimum = min(minimum, cpu.reg_read(UC_ARM_REG_SP))
            if at == commit.entries['nc_absolute_acquire']:
                callback_calls += 1
                assert cpu.reg_read(UC_ARM_REG_SP) % 8 == 0
            if at in (0x351780, 0x23CF10):
                raise AssertionError('This fixture must not claim a full worker execution')
        hook = u.hook_add(UC_HOOK_CODE, trace) if consumer else None
        u.emu_start(address | 1, stop, count=12000000)
        if hook is not None:
            u.hook_del(hook)
        assert u.reg_read(UC_ARM_REG_PC) == stop and u.reg_read(UC_ARM_REG_SP) == STACK
        assert [u.reg_read(r) for r in preserved] == saved
        if consumer:
            maximum_consumer_stack = max(maximum_consumer_stack, STACK-minimum)
        return u.reg_read(UC_ARM_REG_R0)

    def banks(recipe, authored=False):
        u.mem_write(MATRIX, bytes(0x7000))
        u.mem_write(CHROMA, bytes(0x2000))
        if authored:
            matrix = struct.pack('<288h', *[v for p in recipe['matrix'] for row in p for v in row])
            cc = recipe['cc1'][0]+[(recipe['cc1'][p][i]-recipe['cc1'][0][i]) & 65535
                                  for p in (1, 2) for i in range(8)]
            chroma = struct.pack('<24H', *[v & 65535 for v in cc])+bytes(16)
        else:
            matrix, chroma = (bytes.fromhex(recipe['basis'][key]) for key in ('matrix_hex', 'cc1_hex'))
        u.mem_write(MATRIX+0x1E0, matrix)
        u.mem_write(CHROMA+0x1250, chroma)
        u.mem_write(CHROMA+0xF00, tail)

    def prepare(slot=0, package='candidate', recovery=False):
        # Each case starts with a fresh constructed generation and native RAM.
        # RUNNING is the only fabricated execution boundary, never a completion.
        u.mem_write(CONTEXT, bytes(0x10000))
        u.mem_write(LIFE_STATE, initial_state())
        u.mem_write(COMMIT_STATE, bytes(COMMIT_BYTES))
        u.mem_write(PROPOSED_VA, packs[package])
        u.mem_write(CONTEXT, struct.pack('<3I', ROOT, ENV, USER))
        u.mem_write(ENV+0x1A0, struct.pack('<3H', 997, 1003, 1109))
        put(ROOT+4, SOURCE); put(SOURCE, SNAPSHOT)
        u.mem_write(ROOT+0x2E, bytes([249+slot]))
        put(OWNER+4, REQUEST); put(REQUEST, REQUEST_ID)
        u.mem_write(0x1A695CC+8, bytes(8))
        u.mem_write(0x206E198+0x3F88, b'\x00')
        u.mem_write(0x179176C, b'\x00')
        u.mem_write(0x1A9D964+0x34, struct.pack('<4b', *adjustments[:4]))
        u.mem_write(0x1A9D964+0x30, bytes(adjustments[4:]))
        banks(recipes[slot])
        if recovery:
            put(LIFE_STATE+56, 1)
        epoch = call(lifecycle.entries['nl_admit'], (REQUEST_ID,))
        assert epoch == 1
        assert call(commit.entries['nc_begin'], (OWNER, epoch, slot, SNAPSHOT)) == expected_modes[package]
        assert word(COMMIT_STATE+16) == 1
        assert bytes(u.mem_read(COMMIT_STATE+160, 32)) == tail
        put(LIFE_STATE+28, 3)
        return epoch

    def invoke(stage, address, *, parameter=0, domain=1, oracle=False, slot=0):
        if oracle:
            banks(recipes[slot], authored=True)
        u.mem_write(OUTPUT, b'\xa5'*64)
        args = (OUTPUT, 7, CONTEXT, parameter) if stage == 1 else (
            (OUTPUT, parameter, CONTEXT, 0) if stage == 2 else (OUTPUT, parameter, domain, CONTEXT))
        ret = call(address, args, address+4 if address in call_addresses else STOP, consumer=True)
        return bytes(u.mem_read(OUTPUT, 64)), ret

    call_addresses = {at for at, _, _ in CALL_SITES}
    stages = {name: stage for stage, name in NAMES.items()}
    positive, fallback = [], []
    for index, (address, name, before) in enumerate(CALL_SITES):
        slot, stage = index % 6, stages[name]
        prepare(slot)
        actual = invoke(stage, address, slot=slot)
        assert word(COMMIT_STATE+92+(stage-1)*4) == 1
        assert word(COMMIT_STATE+20) == 0
        assert actual == invoke(stage, NATIVE[stage], oracle=True, slot=slot)
        positive.append(dict(callsite=hex(address), stage=stage, slot=slot+1,
                             exact_native_oracle=True, actual_status=1))
        prepare(slot, 'legacy')
        actual = invoke(stage, address, slot=slot)
        assert actual == invoke(stage, NATIVE[stage], slot=slot)
        assert word(COMMIT_STATE+92+(stage-1)*4) == 6
        fallback.append(dict(reason='whole_pack_zero_legacy', callsite=hex(address),
                             stage=stage, actual_status=6, native_exact=True))

    first = {stage: next(at for at, name, _ in CALL_SITES if stages[name] == stage) for stage in NATIVE}
    for package in ('invalid', 'reset', 'residual'):
        for stage in NATIVE:
            prepare(package=package)
            actual = invoke(stage, first[stage])
            assert actual == invoke(stage, NATIVE[stage])
            assert word(COMMIT_STATE+92+(stage-1)*4) == 6
            assert word(COMMIT_STATE+32) == expected_modes[package]
            fallback.append(dict(reason=package, stage=stage, actual_status=6,
                                 native_exact=True, classified_mode=expected_modes[package]))
    for stage in NATIVE:
        prepare(recovery=True)
        assert word(COMMIT_STATE+24) == 1
        actual = invoke(stage, first[stage])
        assert actual == invoke(stage, NATIVE[stage])
        assert word(COMMIT_STATE+92+(stage-1)*4) == 6
        fallback.append(dict(reason='actual_lifecycle_recovery', stage=stage,
                             actual_status=6, native_exact=True))

    rejection = []
    for reason, expected_failure in (('wrong_snapshot', 11), ('wrong_marker', 13),
                                     ('wrong_context', 12), ('parameter', 14),
                                     ('cancelled', 0), ('not_running', 0)):
        epoch = prepare()
        parameter = int(reason == 'parameter')
        if reason == 'wrong_snapshot': put(SOURCE, SNAPSHOT+4)
        if reason == 'wrong_marker': u.mem_write(ROOT+0x2E, b'\x00')
        if reason == 'wrong_context': put(COMMIT_STATE+56, CONTEXT+4)
        if reason == 'cancelled': assert call(lifecycle.entries['nl_cancel'], (epoch,)) == 1
        if reason == 'not_running': put(LIFE_STATE+28, 2)
        actual = invoke(1, first[1], parameter=parameter)
        assert actual == invoke(1, NATIVE[1], parameter=parameter)
        assert word(COMMIT_STATE+92) == 0 and word(COMMIT_STATE+20) == expected_failure
        # Repairing source/marker/context cannot resurrect a poisoned generation.
        if expected_failure:
            put(SOURCE, SNAPSHOT); put(COMMIT_STATE+56, CONTEXT)
            u.mem_write(ROOT+0x2E, b'\xf9')
            assert invoke(1, first[1]) == invoke(1, NATIVE[1])
            assert word(COMMIT_STATE+92) == 0 and word(COMMIT_STATE+20) == expected_failure
        rejection.append(dict(reason=reason, failure=expected_failure,
                              actual_status=0, native_exact=True))
    prepare()
    assert invoke(3, first[3], domain=2) == invoke(3, NATIVE[3], domain=2)
    assert word(COMMIT_STATE+20) == 14 and word(COMMIT_STATE+100) == 0
    rejection.append(dict(reason='secondary_domain', failure=14, actual_status=0, native_exact=True))
    # Completion is never invented: these three real components do not satisfy
    # Gamma, residual, lifecycle returns or the combined collector gate.
    prepare()
    for stage in NATIVE:
        invoke(stage, first[stage])
    assert [word(COMMIT_STATE+92+i*4) for i in range(5)] == [1, 1, 1, 0, 0]
    assert call(commit.entries['nc_collector_mask'], (0,)) == 12
    assert word(COMMIT_STATE+16) == 1
    source_names = ('cp_absolute.c', 'cp_absolute.py', 'cp_absolute_commit_probe.py',
                    'cp_runtime.c', 'cp_runtime.py', 'cp_policy.c', 'cp_policy.py',
                    'cp_lifecycle.c', 'cp_lifecycle.py', 'cp_commit.c', 'cp_commit.py')
    return dict(schema='a7cr-absolute-commit-callsite-probe/1', source_sha256=CP_SHA256,
        passed=True, actual_callsite_cases=positive, native_fallback_cases=fallback,
        admission_rejection_cases=rejection, incomplete_collector_held=True,
        distinct_scenarios=len(positive)+len(fallback)+len(rejection)+1,
        component_callback_calls=callback_calls, maximum_observed_consumer_stack=maximum_consumer_stack,
        implementation_source_sha256={name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                      for name in source_names},
        code={name: dict(base=hex(image.base), bytes=len(image.code),
                        sha256=hashlib.sha256(image.code).hexdigest(), source_sha256=image.source_sha256)
              for name, image in (('controller', controller), ('policy', policy),
                    ('lifecycle', lifecycle), ('commit', commit), ('absolute', absolute))},
        actual_acquire=hex(commit.entries['nc_absolute_acquire']),
        constructed_boundaries=['source graph and native RAM', 'colour RUNNING before consumer'],
        original_consumer_or_adjustment_stubs=False, admission_or_acquire_stubs=False,
        asynchronous_worker_executed=False, final_colour_derivation_executed=False,
        joint_publication_accepted=False, capability_descriptor_release_allowed=False, camera_io=False)


def main():
    if not __debug__:
        raise SystemExit('Run without -O so instruction assertions remain enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    raw = json.dumps(probe_absolute_commit(args.cp.read_bytes()), indent=2)+'\n'
    if args.json:
        args.json.write_text(raw)
    print(raw, end='')


if __name__ == '__main__':
    main()
