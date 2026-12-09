"""Independent execution of the real A7CR candidate consumer/ACK/settle.

This verifier does not import the production patcher or candidate assembler.
Its addresses and invariants were independently established from the actual
native CP. RAM, lock calls, memcpy and MMIO are modeled; no camera I/O occurs.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *
from verify_a7cr_consumer_contract import (
    Native, BASE, CURRENT_SHA, OWNER, FRAME, STRIDE, STACK, STOP, MMIOS,
    CHUNKS, R0, R1, R2, R3, R4, R5, R6, R7, R8,
)

WINDOWS = [
    (0x1354dc, 12), (0x13552c, 2), (0x13555a, 4), (0x13556c, 2),
    (0xb274f4, 10), (0xb2750e, 18), (0xb27520, 56), (0xb27578, 22),
    (0x324f52, 108), (0x324ffc, 58), (0x32507a, 144), (0x682ce0, 4),
]
CANDIDATE_SHA = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
PARAMETERS = [FRAME + 0x670, FRAME + STRIDE + 0x670]
DEVICE, PARAM, CONTROL, BANK, OTHER_BANK = (
    0x30010000, 0x30012000, 0x30013000, 0x30020000, 0x30022000,
)
PRESERVED = {reg: 0x55000000 + reg for reg in (
    R4, R5, R6, R7, R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
)}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Candidate(Native):
    def __init__(self, cp, owner=0, dirty=0x81, bank=BANK):
        super().__init__(cp)
        self.u.mem_map(0x1790000, 0x10000)
        self.u.mem_map(0xf3b30000, 0x10000)
        self.u.mem_write(OWNER, bytes([owner]))
        self.u.mem_write(BANK, bytes((i * 17 + 31) & 255 for i in range(1620)))
        self.u.mem_write(OTHER_BANK, bytes((i * 31 + 17) & 255 for i in range(1620)))
        for param in PARAMETERS + [PARAM]:
            self.write32(param + 0x14, bank)
            self.u.mem_write(param + 0x18, bytes([dirty]))
        self.write32(DEVICE + 0x184, MMIOS[0])
        self.intercepts[0x78aba4] = lambda u, at: self.ret()
        self.intercepts[0x60747c] = self.lock
        self.intercepts[0x6075dc] = self.unlock
        self.intercepts[0x61e824] = self.copy
        self.during_copy = None

    def lock(self, u, at):
        self.events.append({'op': 'lock', 'state': self.dirties()})
        self.ret()

    def unlock(self, u, at):
        self.events.append({'op': 'unlock', 'state': self.dirties(),
                            'copies_completed': sum(e['op'] == 'memcpy' for e in self.events)})
        self.ret()

    def copy(self, u, at):
        self.memcpy(u, at)
        if self.during_copy:
            self.during_copy(self, len([x for x in self.events if x['op'] == 'memcpy']))

    def dirties(self):
        return [self.u.mem_read(p + 0x18, 1)[0] for p in PARAMETERS]

    def consume(self, destination=MMIOS[0], copy=False, copy_buffer=True, present=True):
        self.write32(DEVICE + 0x184, destination if present else 0)
        self.write32(STACK, int(copy))
        self.write32(STACK + 4, 0x30030000 if copy_buffer else 0)
        before = bytes(self.u.mem_read(PARAM, 28))
        self.call(0x42cf40, {R0: DEVICE, R1: DEVICE, R2: CONTROL, R3: PARAM, **PRESERVED})
        assert self.u.reg_read(UC_ARM_REG_SP) == STACK
        assert all(self.u.reg_read(r) == v for r, v in PRESERVED.items())
        assert bytes(self.u.mem_read(PARAM, 28)) == before


def audit(source, candidate):
    assert digest(source) == CURRENT_SHA
    assert digest(candidate) == CANDIDATE_SHA
    assert len(candidate) == len(source) == 18085024
    allowed = {i for offset, size in WINDOWS for i in range(offset, offset + size)}
    changes = [i for i, (old, new) in enumerate(zip(source, candidate)) if old != new]
    assert changes and set(changes) <= allowed
    assert candidate[0x13555a:0x13555e] == bytes.fromhex('41f26070')
    assert candidate[0x1354e8:0x1354ea] == bytes.fromhex('8901')
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    unlock = list(md.disasm(candidate[0x3250e0:0x3250e4], 0x42d0e0))
    assert len(unlock) == 1 and unlock[0].mnemonic == 'blx' and unlock[0].op_str == '#0x6075dc'
    rows = [{'name': 'exact_source_only_declared_ranges', 'ok': True,
             'changed_bytes': len(changes), 'allowed_bytes': len(allowed),
             'native_gate_and_following_live_shift_preserved': True,
             'original_unlock_target': '0x6075dc'}]

    # Run original unroll and final candidate loop, checking read/write order.
    for name, start, end in [
        ('config_copy', 0x42cf52, 0x42cfbe),
        ('override_copy', 0x42d07a, 0x42d10a),
    ]:
        for seed in range(16):
            result = []
            for cp in (source, candidate):
                m = Native(cp)
                rng = random.Random(seed)
                raw = bytes(rng.randrange(256) for _ in range(256))
                m.u.mem_write(0x30010000, raw)
                m.u.mem_write(STACK - 16, bytes([0xa5]) * 64)
                reads, writes = [], []
                def on_read(u, access, at, n, value, _):
                    if 0x30010000 <= at < 0x30010100:
                        reads.append((at - 0x30010000, n))
                def on_write(u, access, at, n, value, _):
                    if STACK - 16 <= at < STACK + 48:
                        writes.append((at - STACK, n))
                m.u.hook_add(UC_HOOK_MEM_READ, on_read)
                m.u.hook_add(UC_HOOK_MEM_WRITE, on_write)
                m.call(start, {R0: 0x30010000, R6: 0x30010000}, stop=end)
                result.append((bytes(m.u.mem_read(STACK - 16, 64)), reads, writes))
            assert result[0] == result[1], (name, seed)
            rows.append({'name': f'{name}_exact_order_{seed}', 'ok': True})

    # Full native consumer, real uploader, real ACK. The original unlock call
    # is intercepted only after all eight real callsites and the ACK execute.
    for owner in (0, 1):
        m = Candidate(candidate, owner)
        for destination in MMIOS:
            before = m.dirties()
            m.events.clear()
            m.consume(destination)
            bit = 2 << ((destination >> 20) & 7)
            assert m.dirties() == [n | bit for n in before]
            assert [x['op'] for x in m.events] == ['lock'] + ['memcpy'] * 8 + ['unlock']
            assert m.events[-1]['state'] == m.dirties()
            assert m.events[-1]['copies_completed'] == 8
            assert b''.join(bytes(m.u.mem_read(destination + at, n)) for at, n in CHUNKS) == bytes(m.u.mem_read(BANK, 1620))
            assert m.read32(destination + 0xad40) == 0
            m.events.clear()
            for _ in range(3):
                m.consume(destination)
            assert m.events == []
            rows.append({'name': f'consumer_full_upload_owner{owner}_{destination:x}', 'ok': True,
                         'ack': bit, 'state_after': m.dirties(),
                         'ack_after_eight_copies_before_unlock': True,
                         'three_identical_repeats_skip_upload': True})

    for copy_buffer in (False, True):
        m = Candidate(candidate)
        m.consume(copy=True, copy_buffer=copy_buffer)
        assert m.dirties() == [0x81, 0x81]
        assert [x['op'] for x in m.events] == (['memcpy'] if copy_buffer else [])
        if copy_buffer:
            assert bytes(m.u.mem_read(0x30030000, 1620)) == bytes(m.u.mem_read(BANK, 1620))
        m.events.clear()
        m.consume()
        assert m.dirties() == [0x83, 0x83]
        rows.append({'name': f'host_copy_is_not_hardware_ack_buffer{copy_buffer}', 'ok': True})

    m = Candidate(candidate)
    m.consume(present=False)
    assert not m.events and m.dirties() == [0x81, 0x81]
    m.consume()
    assert m.dirties() == [0x83, 0x83]
    rows.append({'name': 'absent_device_retains_pending_for_later_consumer', 'ok': True})

    # Mutable owner publication/copy timing. A matching bank is acknowledged
    # in either or both frames. A newly selected bank never inherits old ACK.
    for owner in (0, 1):
        for changed_frame in (0, 1):
            for copy_number in (1, 8):
                m = Candidate(candidate, owner)
                def change(instance, n):
                    if n == copy_number:
                        instance.write32(PARAMETERS[changed_frame] + 0x14, OTHER_BANK)
                        instance.u.mem_write(PARAMETERS[changed_frame] + 0x18, b'\x81')
                        instance.u.mem_write(OWNER, bytes([owner ^ 1]))
                m.during_copy = change
                m.consume()
                expected = [0x83, 0x83]
                expected[changed_frame] = 0x81
                assert m.dirties() == expected
                rows.append({'name': f'bank_change_during_upload_o{owner}_f{changed_frame}_copy{copy_number}',
                             'ok': True, 'state_after': expected})

    # Direct native uploader calls and stale/native consumer parameters must
    # not acknowledge a custom owner frame by accident.
    m = Candidate(candidate)
    m.write32(0x30014004, BANK)
    m.call(0x78ac38, {R0: DEVICE + 0x180, R1: 0x30014000, **PRESERVED})
    assert m.dirties() == [0x81, 0x81]
    assert m.events[-1]['op'] == 'unlock'
    rows.append({'name': 'direct_uploader_return_address_guard', 'ok': True})
    for variation in ('native_dirty', 'owner_native', 'stale_bank', 'reserved_destination'):
        m = Candidate(candidate)
        if variation == 'native_dirty':
            m.u.mem_write(PARAM + 0x18, b'\x01')
        elif variation == 'owner_native':
            m.u.mem_write(PARAMETERS[0] + 0x18, b'\x01')
        elif variation == 'stale_bank':
            m.write32(PARAM + 0x14, OTHER_BANK)
        before = m.dirties()
        m.consume(0xf3b30000 if variation == 'reserved_destination' else MMIOS[0])
        assert m.dirties() == before
        assert [x['op'] for x in m.events] == ['lock'] + ['memcpy'] * 8 + ['unlock']
        rows.append({'name': f'native_fallback_no_ack_{variation}', 'ok': True})

    for owner in (2, 3, 127, 255):
        m = Candidate(candidate, owner)
        frame_reads = []
        def read_frame(u, access, at, n, value, _):
            if 0x2000000 <= at < 0x2200000:
                frame_reads.append((at, n))
        m.u.hook_add(UC_HOOK_MEM_READ, read_frame)
        for _ in range(2):
            m.events.clear()
            m.consume()
            assert m.dirties() == [0x81, 0x81]
            assert [x['op'] for x in m.events] == ['lock'] + ['memcpy'] * 8 + ['unlock']
        assert frame_reads == []
        rows.append({'name': f'unsupported_owner_{owner}_native_fallback', 'ok': True,
                     'no_outside_frame_read_or_ack': True})

    # Execute the actual controller and FNV checker with the real A7L6 header
    # intact. A stale successful descriptor cannot authorize a corrupt LUT.
    for marker in range(249, 255):
        for initial_descriptor in (0, 0x201):
            m = Candidate(candidate)
            m.u.mem_write(FRAME, bytes(STRIDE * 2))
            state = FRAME + 0x664
            context, root, env, out = 0x30040000, 0x30041000, 0x30042000, 0x30043000
            debug, work, metadata, cache = 0x30043800, 0x30045000, 0x30047000, 0x3004b000
            m.write32(context, root)
            m.write32(context + 4, env)
            m.u.mem_write(root + 0x2e, bytes([marker, 8]))
            m.write32(root + 0x1f4, DEVICE)
            m.write32(root + 0x1fc, DEVICE)
            m.u.mem_write(env + 3, b'\x01')
            for i, value in enumerate((debug, state, work, metadata, cache)):
                m.write32(out + 4 + i * 4, value)
            m.u.mem_write(state + 4, b'\xff')
            m.write32(work + 0x6b0, BANK)
            m.u.mem_write(state + 0x188, struct.pack('<H', initial_descriptor))
            m.u.mem_write(state + 0x28, b'\x01')
            m.u.mem_write(work + 0x27, b'\x02')
            payload = 0x110020 + (marker - 249) * 1215
            m.u.mem_write(payload, bytes([m.u.mem_read(payload, 1)[0] ^ 1]))
            checker, builds = [], []
            m.intercepts[0xc2ff10] = lambda u, at: checker.append(at)
            m.intercepts[0x23dc4c] = lambda u, at: builds.append(at)
            m.call(0x23d3a0, {R0: context, R1: out})
            assert checker == [0xc2ff10] and not builds
            assert bytes(m.u.mem_read(state + 0x188, 2)) == b'\x00\x00'
            assert m.u.mem_read(state + 0x28, 1)[0] == 1
            assert m.u.mem_read(work + 0x27, 1)[0] == 3
            rows.append({'name': f'real_fnv_failure_slot{marker - 248}_old_descriptor{initial_descriptor:x}',
                         'ok': True, 'a7l6_header_preserved': True,
                         'selected_payload_byte_xor': 1, 'checker_calls': 1,
                         'final_descriptor': 0, 'custom_builds': 0,
                         'native_updating_retained': 1, 'native_counter_advances_from_2_to_3': True})

    # Cross product directly executes the success guard AND both actual
    # settling writes, checking failure exits never touch native state.
    vectors = 0
    for marker in (0, 1, 248, 249, 250, 251, 252, 253, 254, 255):
        for descriptor in (0, 0x201, 0x202):
            for mode in (0, 1, 2, 255):
                for cache in (0, BANK):
                    for original_mode in (0, 1):
                        m = Candidate(candidate)
                        root, desc, args, mode_struct, native_ctx = (
                            0x30050000, 0x30051000, 0x30052000, 0x30053000, 0x30054000,
                        )
                        m.u.mem_write(root + 0x2e, bytes([marker]))
                        m.u.mem_write(desc + 0x188, struct.pack('<H', descriptor))
                        m.write32(args + 4, mode_struct)
                        m.u.mem_write(mode_struct + 6, bytes([mode]))
                        m.write32(CONTROL + 8, desc)
                        m.write32(CONTROL + 12, native_ctx)
                        m.write32(native_ctx + 0x6b0, cache)
                        m.u.mem_write(desc + 0x28, b'\x5a')
                        m.u.mem_write(native_ctx + 0x27, b'\xa7')
                        exits, writes = [], []
                        def finish(u, at):
                            exits.append(at)
                            u.reg_write(UC_ARM_REG_PC, STOP | 1)
                        def record(u, access, at, n, value, _):
                            writes.append((at, n, value))
                        m.intercepts[0x23d508] = finish
                        m.intercepts[0x23d536] = finish
                        m.u.hook_add(UC_HOOK_MEM_WRITE, record)
                        m.call(0xc2f520, {R4: original_mode, R5: desc, R8: CONTROL,
                                         UC_ARM_REG_R9: args, UC_ARM_REG_R10: root})
                        valid = (original_mode == 0 and 249 <= marker <= 254 and descriptor == 0x201
                                 and (mode == 1 or mode == 0 and cache != 0))
                        expected = [(desc + 0x28, 1, 0), (native_ctx + 0x27, 1, 0)] if valid else []
                        assert writes == expected, (marker, descriptor, mode, cache, original_mode, writes)
                        assert exits == [0x23d508 if valid or original_mode else 0x23d536]
                        assert m.u.mem_read(desc + 0x28, 1)[0] == (0 if valid else 0x5a)
                        assert m.u.mem_read(native_ctx + 0x27, 1)[0] == (0 if valid else 0xa7)
                        vectors += 1
    rows.append({'name': 'successful_custom_only_settle_cross_product', 'ok': True,
                 'vectors': vectors, 'custom_marker_alone_is_not_sufficient': True,
                 'native_fallback_state_unchanged': True})
    return {
        'schema': 'a7cr-video-candidate-independent-contract-v1', 'ok': True,
        'source_cp_sha256': digest(source), 'candidate_cp_sha256': digest(candidate),
        'case_count': len(rows), 'cases': rows, 'camera_io': False,
        'hardware_acceptance': 'pending',
        'limits': [
            'Executes actual candidate Thumb instructions with modeled RAM/MMIO, lock and memcpy calls.',
            'Does not prove physical DMA/cache timing, image quality, video artifact removal or recorded-frame behavior.',
            'The 480 settle condition vectors start at the real guard; 12 separate vectors execute the real controller and FNV checker on corrupted selected payloads.',
        ],
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    assert not args.output.exists()
    report = audit(args.source.read_bytes(), args.candidate.read_bytes())
    report['verifier_sha256'] = digest(Path(__file__).read_bytes())
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'ok': report['ok'], 'case_count': report['case_count'],
                      'candidate_cp_sha256': report['candidate_cp_sha256']}))
