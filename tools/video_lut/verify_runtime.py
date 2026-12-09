"""Offline actual-instruction acceptance for the bounded A7CR video repair."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from unicorn.arm_const import *

from . import patch_cp
from .emulate import (Machine, CutExecution, BASE, OWNER, FRAME, STRIDE, STATE_OFFSET,
                      MMIOS, ACKS, CHUNKS, ROOT, ENV, OUTPUT, WORK, BANK, BANK2,
                      CONTEXT, DEV, CONTROL, PARAM_COPY, STACK, STOP)


def packed(cp: bytes, marker: int) -> bytes:
    """Independent signed-seven-bit packing using the A7CR native permutation."""
    order = struct.unpack_from('<405H', cp, 0xec6a2c - BASE)
    if sorted(order) != list(range(405)):
        raise ValueError('A7CR native LUT permutation differs')
    raw = cp[0x8020 + (marker - 249) * 1215:0x8020 + (marker - 248) * 1215]
    if len(raw) != 1215:
        raise ValueError('Six-slot LUT size differs')
    out = bytearray(1620)
    for i, destination in enumerate(order):
        value = ((raw[i] & 127) << 22) | ((raw[405 + i] & 127) << 12) | ((raw[810 + i] & 127) << 2)
        struct.pack_into('<I', out, destination * 4, value)
    return bytes(out)


def run_cases(source: bytes, target: bytes) -> list[dict]:
    expected, audit = patch_cp.apply(source)
    assert expected == target
    rows = []

    def record(name, **details):
        rows.append({'name': name, 'ok': True, **details})

    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    for at, mn, operand in ((0x13555a, 'movw', 'r0, #0x1760'),
                            (0x3250e0, 'blx', '#0x6075dc'),
                            (0x682ce0, 'bl', '#0x42d0aa'),
                            (0x324f8e, 'bl', '#0x42d0f8'),
                            (0x1354e8, 'lsls', 'r1, r1, #6')):
        ins = next(md.disasm(target[at:at + 4], at + BASE))
        assert (ins.mnemonic, ins.op_str) == (mn, operand), (hex(at), ins.mnemonic, ins.op_str)
    record('exact_branch_targets_and_preserved_shift')
    assert patch_cp.restore(target) == source
    record('exact_inverse_and_unchanged_payload', target_sha256=audit['target_sha256'], changed_bytes=audit['changed_byte_count'])

    # Negative controls reproduce both inherited repeated upload and the
    # incomplete four-byte gate-only fix, using real native controllers.
    old = Machine(source);old.configure()
    for _ in range(3):
        old.controller(253);old.consume()
    assert old.counts['builds'] == 1 and old.counts['uploads'] == 3
    record('legacy_252_reuploads_same_nc_three_times', counts=dict(old.counts))
    gate_only = bytearray(source);gate_only[0x13555a:0x13555e] = bytes.fromhex('41f26070')
    bad = Machine(bytes(gate_only));bad.configure();bad.controller(253)
    bad.controller(253);bad.consume()
    assert bad.counts['builds'] == 1 and bad.counts['uploads'] == 0
    assert bad.hardware_bytes() != packed(target, 253)
    record('gate_only_loses_dropped_submission', counts=dict(bad.counts))

    repeated = []
    for cp in (source, target):
        m = Machine(cp);m.configure();m.set_byte(0x1791760 + 0x14, 0x40)
        states = []
        for _ in range(3):
            states.append(m.controller(253));m.consume()
        repeated.append((states, dict(m.counts), m.hardware_bytes()))
    assert repeated[0] == repeated[1]
    assert repeated[1][1]['uploads'] == 3
    assert all(s['dirty'] == 1 for s in repeated[1][0])
    record('native_repeat_bit_bypasses_custom_ack_tag', uploads=3)

    for marker in range(249, 255):
        for destination in range(4):
            m = Machine(target);m.configure()
            first = m.controller(marker)
            assert first['dirty'] == 0x81 and first['enabled'] == 1
            m.controller(marker)  # First submission was missed.
            m.consume(destination)
            for _ in range(3):
                m.controller(marker);m.consume(destination)
            assert m.counts['builds'] == m.counts['uploads'] == 1, (marker, destination, m.counts)
            assert m.hardware_bytes(destination) == packed(target, marker)
            assert m.byte(m.state() + 0x24) == 0x81 | ACKS[destination]
            # No ACK occurs until all eight real uploader copy calls finish.
            events = m.events
            ack_at = next(i for i, e in enumerate(events) if e['op'] == 'dirty' and e['pc'] == 0x42d0d4)
            assert sum(e['op'] == 'memcpy' for e in events[:ack_at]) == 8
            assert next(i for i, e in enumerate(events) if e['op'] == 'unlock') > ack_at
            record(f'slot_{marker}_destination_{destination}_delayed_once', counts=dict(m.counts), hardware_bytes_match=True)

    m = Machine(target);m.configure();m.controller(253)
    for d in (3, 0, 2, 1, 3, 0, 2, 1):
        m.controller(253);m.consume(d)
        assert m.hardware_bytes(d) == packed(target, 253)
    assert m.counts['uploads'] == 4 and m.byte(m.state() + 0x24) == 0xaf
    record('four_destinations_ack_independently', uploads=4, dirty=0xaf)

    for seed in range(4):
        rng = random.Random(seed);m = Machine(target);m.configure()
        for _ in range(25):
            marker, d = rng.randrange(249, 255), rng.randrange(4)
            m.controller(marker)
            m.controller(marker)  # Deliberately skip one scheduled submission.
            m.consume(d)
            assert m.hardware_bytes(d) == packed(target, marker)
        record(f'rapid_slot_and_destination_switch_{seed}', transitions=25, hardware_bytes_match=True)

    m = Machine(target);m.configure();m.controller(249)
    m.consume(copied=True)
    assert m.counts['uploads'] == 0 and m.byte(m.state() + 0x24) == 0x81
    assert bytes(m.u.mem_read(BANK2, 1620)) == packed(target, 249)
    m.consume();assert m.counts['uploads'] == 1
    record('host_buffer_copy_does_not_ack_hardware')

    for owner in (0, 1):
        m = Machine(target);m.configure(owner=owner);m.controller(250)
        m.mirror_frame(owner)
        private = bytes(m.u.mem_read(m.parameter(owner), 28))
        m.u.mem_write(PARAM_COPY, private)
        m.consume(parameter=PARAM_COPY)
        assert all(m.byte(m.state(i) + 0x24) == 0x83 for i in (0, 1))
        m.set_byte(OWNER, owner ^ 1)
        m.consume(parameter=PARAM_COPY)
        assert m.counts['uploads'] == 1
        assert bytes(m.u.mem_read(PARAM_COPY, 28)) == private
        record(f'published_owner_{owner}_flip_ignores_stale_private_ack', native_frame_copy_executed=True, owner_flip_modeled=True)

    for owner in (2, 3, 127, 255):
        m = Machine(target);m.configure();m.controller(253);m.mirror_frame()
        m.set_byte(OWNER, owner)
        m.consume(parameter=m.parameter(0))
        assert m.counts['uploads'] == 1
        assert all(m.byte(m.state(i) + 0x24) == 0x81 for i in (0, 1))
        record(f'unsupported_owner_{owner}_native_fallback_no_ack')

    for destination in (0xf3b30000, 0xf3d30000):
        m = Machine(target);m.configure();m.controller(253);m.mirror_frame()
        m.consume(destination_address=destination)
        assert m.counts['uploads'] == 1
        assert all(m.byte(m.state(i) + 0x24) == 0x81 for i in (0, 1))
        record(f'unsupported_destination_{destination:x}_native_fallback_no_ack')

    for frame, cut_at in ((0, 1), (0, 8), (1, 1), (1, 8)):
        m = Machine(target);m.configure();m.controller(253);m.mirror_frame()
        seen = []
        def replace_bank(vm, dst, src, n):
            seen.append(dst)
            if len(seen) == cut_at:
                vm.write32(vm.state(frame) + 0x20, BANK2)
        m.on_copy = replace_bank;m.consume()
        assert m.byte(m.state(frame) + 0x24) == 0x81
        assert m.byte(m.state(frame ^ 1) + 0x24) == 0x83
        record(f'bank_changed_frame_{frame}_after_copy_{cut_at}_not_acknowledged')

    for cut_at in (1, 8):
        m = Machine(target);m.configure();m.controller(253)
        count = []
        def cut(vm, dst, src, n):
            count.append(dst)
            if len(count) == cut_at:
                raise CutExecution()
        m.on_copy = cut
        try:
            m.consume()
        except CutExecution:
            pass
        else:
            raise AssertionError('The execution cut did not happen')
        assert m.byte(m.state() + 0x24) == 0x81
        assert not any(e['op'] == 'unlock' for e in m.events)
        record(f'cut_after_copy_{cut_at}_before_callback_keeps_pending')

    for marker in range(249, 255):
        m = Machine(target);m.configure();m.controller(marker)
        assert int.from_bytes(m.u.mem_read(m.state() + 0x188, 2), 'little') == 0x201
        # Corrupt only the selected table, after a successful old descriptor.
        at = 0x110020 + (marker - 249) * 1215
        m.set_byte(at, m.byte(at) ^ 1)
        m.set_byte(m.state() + 0x28, 1);m.set_byte(WORK + 0x27, 2)
        status = m.controller(marker)
        assert status['descriptor'] != 0x201
        assert status['updating'] == 1 and status['counter'] == 3
        assert status['enabled'] == 0
        record(f'failed_fnv_slot_{marker}_old_success_descriptor_not_settled')

    # Enter at the real helper and then actual guard, with a native update
    # in flight. Successful custom paths must clear both fields.
    for mode, bank in ((0, True), (1, True), (1, False)):
        m = Machine(target);m.configure(mode=mode, bank=bank)
        m.set_byte(m.state() + 0x28, 1);m.set_byte(WORK + 0x27, 2)
        status = m.controller(253)
        assert status['descriptor'] == 0x201
        assert status['updating'] == status['counter'] == 0
        record(f'successful_takeover_mode_{mode}_bank_{int(bank)}_settles_native')

    for kwargs, label in (({'bank': False}, 'empty_cache'), ({'invalid_table': True}, 'invalid_table'),
                          ({'mode': 2}, 'unsupported_mode')):
        m = Machine(target);m.configure(**kwargs)
        statuses = [m.controller(253) for _ in range(3)]
        assert all(s['enabled'] == 0 for s in statuses)
        m.consume();assert m.counts['uploads'] == 0
        record(label + '_does_not_enable_custom_upload')

    for cp in (source, target):
        m = Machine(cp);m.configure(effect_off=True)
        for _ in range(3):
            assert m.controller(253)['enabled'] == 0
            m.consume()
    record('effect_disabled_stays_disabled', note='Native consumer may upload a bank while effect enable stays zero; no claim of zero writes.')

    for flag, mode, domain in ((1, 0, 8), (1, 0, 11), (1, 1, 8), (1, 1, 11), (0, 1, 0)):
        outcomes = []
        for cp in (source, target):
            m = Machine(cp);m.configure(flag=flag, mode=mode, domain=domain)
            states = []
            for marker in (249, 249, 250, 253, 254):
                states.append(m.controller(marker));m.consume()
            outcomes.append((states, dict(m.counts), m.hardware_bytes()))
        assert outcomes[0] == outcomes[1]
        record(f'native_snapshot_flag_{flag}_mode_{mode}_domain_{domain}_unchanged')

    for dirty in (0, 1, 0x40, 0x7f):
        m = Machine(target);m.configure();m.controller(253)
        m.set_byte(m.state() + 0x24, dirty)
        m.consume();m.consume()
        assert m.counts['uploads'] == (2 if dirty else 0)
        assert m.byte(m.state() + 0x24) == dirty
        record(f'untagged_native_dirty_{dirty}_unchanged')

    for marker in (0, 20, 248, 255):
        outcomes=[]
        for cp in (source,target):
            m=Machine(cp);m.configure();states=[m.controller(marker) for _ in range(3)]
            outcomes.append(states)
        assert outcomes[0]==outcomes[1]
        record(f'non_custom_marker_{marker}_native_fallback_unchanged')
    return rows


def verify(source: bytes, target: bytes, *, assemble=False) -> dict:
    rows = run_cases(source, target)
    if assemble:
        from .assembler import build
        blocks = build()
        for row in patch_cp.manifest()['windows']:
            assert blocks[row['name']] == bytes.fromhex(row['after'])
        rows.append({'name': 'clang_assembly_matches_all_fixed_opcode_windows', 'ok': True})
    files = ('patch_cp.py', 'assembler.py', 'clang_thumb.py', 'emulate.py', 'verify_runtime.py', 'a7cr_253.json')
    return {
        'schema': 'a7cr-video-lut-runtime-validation-v1', 'ok': True,
        'source_cp_sha256': patch_cp.sha(source), 'target_cp_sha256': patch_cp.sha(target),
        'case_count': len(rows), 'cases': rows,
        'code_sha256': {name: patch_cp.sha(Path(__file__).with_name(name).read_bytes()) for name in files},
        'actual_controller': True, 'actual_fnv_checker': True, 'actual_native_table_builder': True,
        'actual_consumer': True, 'actual_uploader': True, 'actual_owner_getter': True,
        'actual_native_frame_copy': True, 'camera_io': False, 'hardware_acceptance': 'pending',
        'assembly_backend': os.environ.get('A7CR_THUMB_ASSEMBLER', 'clang') if assemble else 'not_run',
        'limits': ['Synthetic RAM/MMIO. memcpy, locks/unlock and log calls are modeled.',
                   'Owner flips at defined publication boundaries are modeled; native getter and frame copies execute.',
                   'No physical DMA timing, cache coherence, display completion or absence of video lines is established.'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--target', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--assemble', action='store_true')
    args = parser.parse_args()
    report = verify(args.source.read_bytes(), args.target.read_bytes(), assemble=args.assemble)
    args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('ok', 'case_count', 'target_cp_sha256', 'camera_io', 'hardware_acceptance')}))


if __name__ == '__main__':
    main()
