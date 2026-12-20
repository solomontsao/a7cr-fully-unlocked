"""Parameter 21 reference inputs and native colour controls for offline replay.

Only the two common coefficient ranges in the A7CR reference data are used.
The source fields below are synthetic and do not identify a recording mode.
No device data is read and no worker status or result is supplied.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct

from .cp_absolute_probe import CHROMA, MATRIX
from .cp_workers_probe import SNAPSHOT

MATRIX_SELECTOR = MATRIX + 0x196 + 21
CC1_SELECTOR = CHROMA + 0x1200 + 21
MATRIX_COEFFICIENTS = MATRIX + 0x1E0 + 768
CC1_COEFFICIENTS = CHROMA + 0x1250 + 64
REFERENCE = Path(__file__).with_name('assets') / 'parameter21.json'


def profile21_reference():
    """Return the independent bank-1 matrix and chroma, both checked in full."""
    from tools.sd_lut.a7cr6 import fnv1a32
    data = json.loads(REFERENCE.read_text(encoding='utf-8'))
    if (data['schema'], data['parameter'], data['gamma_domain']) != (
            'a7cr-parameter21-reference/1', 21, 1):
        raise ValueError('Unexpected A7CR colour profile')
    result = []
    for name, extent, expected, digest in (
            ('matrix', 576, 0x21B5B9C0, '62b4bdea4618a251f2ded91170fb76bb4a72adcdfdc1559e7bd8cf438b248d79'),
            ('cc1', 64, 0x0C6A4792, '8da9d1ae6f06c8263ca64701adbaaed8b5f065974527c74e278544e3a11bb4ef')):
        entry = data[name]
        raw = bytes.fromhex(entry['hex'])
        if not (entry['bank'] == 1 and len(raw) == entry['bytes'] == extent
                and hashlib.sha256(raw).hexdigest() == entry['sha256'] == digest
                and fnv1a32(raw) == int(entry['fnv1a32'], 16) == expected):
            raise ValueError('A7CR parameter 21 reference mismatch in ' + name)
        result.append(raw)
    return tuple(result)


def install_profile21(machine):
    """Install fixture inputs only. Neither the algorithm route nor CP pack is edited."""
    matrix, chroma = profile21_reference()
    machine.u.mem_write(MATRIX_SELECTOR, b'\x01')
    machine.u.mem_write(CC1_SELECTOR, b'\x01')
    machine.u.mem_write(MATRIX_COEFFICIENTS, matrix)
    machine.u.mem_write(CC1_COEFFICIENTS, chroma)


def profile_inputs(machine, *origins):
    """The original workers independently derive the parameter and Gamma domain."""
    for base in origins or (SNAPSHOT,):
        for offset, value in ((0x3C, 0), (0xA8, 2), (0xB4, 0)):
            machine.write32(base + 0xE18 + offset, value)


def authored_bank21_oracle(machine, recipe):
    """Native algorithm on target data, independent of compiled deltas.

    The first CC1 plane is stored as absolute values and the following two
    as signed differences. Retain the final 16 native bytes unchanged.
    """
    matrix = [v for plane in recipe['matrix'] for row in plane for v in row]
    first, second, third = recipe['cc1']
    cc1 = first + [(v-base) & 65535 for plane in (second, third)
                   for v, base in zip(plane, first, strict=True)]
    machine.u.mem_write(MATRIX_COEFFICIENTS, struct.pack('<288h', *matrix))
    machine.u.mem_write(CC1_COEFFICIENTS, struct.pack('<24H', *[v & 65535 for v in cc1]))


def compare_profile21(cp, bundle, slot, *, colour_first=False, sd_bin=None, ap_window=None):
    """Compare both worker outputs with native consumers of independent target data."""
    from .cp_commit_collector_probe import run_collector
    from .cp_joint_frames_probe import (
        DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
    )
    from .cp_joint_workers_probe import (
        COMMIT_STATE, INNER_BANK, INNER_BYTES, authored_recipe,
        fixture, install_native_table_oracle,
    )
    from .cp_pack import PROPOSED_VA
    from .schema import migrate_to_profile

    if sd_bin is None:
        if ap_window is not None or bundle.report.get('sd_input'):
            raise ValueError('A strict 2.60 comparison requires the supplied R2 BIN and AP window')
        j = JointFrames(cp, bundle, contract=3, all_authored=True)
        recipe = migrate_to_profile(authored_recipe(slot))
    else:
        from tools.sd_lut.native_bin import NativeBIN
        doc = NativeBIN.parse(sd_bin)
        if (doc.native_contract != 2 or doc.native_recipes[slot] is None or
                not bundle.images['commit'].sd260_profile21):
            raise ValueError('An active R2 slot and the explicit 2.60 profile are required')
        # Neither the file nor its authored parameter-zero targets are migrated.
        recipe = doc.native_recipes[slot]
        j = JointFrames(cp, bundle, contract=2, sd_bin=sd_bin, ap_window=ap_window)
    m = j.machine
    install_profile21(m)
    profile_inputs(m, SNAPSHOT, MASTER)
    for base in (SNAPSHOT, MASTER):
        m.write32(base + 0x964, 249 + slot)
    epoch = m.admit()
    assert epoch == 1
    assert m.call(j.commit['nc_begin'], OWNER, epoch, slot, SNAPSHOT, count=12000000) == 4
    if colour_first:
        colour = m.run_colour()
        gamma = m.run_gamma()
    else:
        gamma = m.run_gamma()
        colour = m.run_colour()
    m.call('nl_dispatch_end', epoch)
    stages = list(struct.unpack('<5I', m.u.mem_read(COMMIT_STATE+92, 20)))
    assert stages == [1, 1, 0, 1, 1] and m.read32(COMMIT_STATE+20) == 0
    assert m.read32(COMMIT_STATE+60) == 22 and m.read32(COMMIT_STATE+68) == 1
    assert m.selector() == m.gamma_selector() == 0
    assert colour['native_parameter'] == 21 and m.parameters[-16:] == [21]*16
    assert colour['counts']['primary_cc1_callsite'] == 1
    assert gamma['counts']['0x42be40'] == 1

    oracle, service = fixture(cp, bundle.images['lifecycle'], slot=slot)
    install_profile21(oracle)
    profile_inputs(oracle)
    rows = install_native_table_oracle(oracle, cp, recipe, j.pack, j.grids, slot)
    # The shared fixture helper initializes bank zero. Restore its original
    # contents so neither system can succeed by selecting that bank instead.
    for address, key in ((MATRIX + 0x1E0, 'matrix_hex'), (CHROMA + 0x1250, 'cc1_hex')):
        oracle.u.mem_write(address, bytes.fromhex(recipe['basis'][key]))
    authored_bank21_oracle(oracle, recipe)
    assert oracle.run_gamma()['counts']['0x42be40'] == 1
    plain = oracle.run_colour()
    assert plain['native_parameter'] == 21 and oracle.parameters[-16:] == [21]*16
    assert plain['counts']['primary_cc1_callsite'] == 1
    actual_gamma = bytes(m.u.mem_read(INNER_BANK, INNER_BYTES))
    expected_gamma = bytearray(oracle.u.mem_read(INNER_BANK, INNER_BYTES))
    # Four actual row identity words and one grid pointer refer to different
    # storage in the two programs. Verify their semantics before relocation.
    custom_row = 53 + slot * 2
    for offset in (0x18, 0x20, 0x1C0, 0x1C4):
        assert struct.unpack_from('<I', expected_gamma, offset)[0] == rows[1]
        assert struct.unpack_from('<I', actual_gamma, offset)[0] == custom_row
        struct.pack_into('<I', expected_gamma, offset, custom_row)
    assert actual_gamma == expected_gamma
    actual_colour = m.bank(1)
    expected_colour = bytearray(oracle.bank(1))
    candidate_grid = struct.unpack_from('<I', actual_colour, 0x7E8)[0]
    oracle_grid = struct.unpack_from('<I', expected_colour, 0x7E8)[0]
    assert candidate_grid == PROPOSED_VA + 0xF400 + slot*1215
    assert oracle_grid == 0x110020 + slot*1215
    for machine, grid in ((m, candidate_grid), (oracle, oracle_grid)):
        assert machine.u.mem_read(grid, 1215) == j.grids[slot]
    struct.pack_into('<I', expected_colour, 0x7E8, candidate_grid)
    assert actual_colour == expected_colour
    expanded = compact_expansion_oracle(cp, j.grids[slot])
    for machine, colour_bytes in ((m, actual_colour), (oracle, expected_colour)):
        pointer = struct.unpack_from('<I', colour_bytes, 0x684)[0]
        assert machine.u.mem_read(pointer, len(expanded)) == expanded
    assert len(service.expanded_writes) == len(j.service.expanded_writes) == 405

    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    result = run_collector(m)
    assert result['original_collector_returned'] and result['error'] is None
    assert result['actual_apply_return_bits'] == 3 and result['publication_words'][13] == epoch
    assert m.selector() == m.gamma_selector() == 1
    m.kernel.call(0x749C94, j.first_frame+DST, OWNER, MODE, 0)
    assert j.pool.call('nf_frame_epoch', j.first_frame+DST) == epoch
    assert j.pool.payload(j.first_frame) == expanded
    return dict(slot=slot+1, colour_first=colour_first, parameter=21, domain=1, stages=stages,
                matrix_calls=16, primary_cc1_calls=1, native_row=rows[1], custom_row=custom_row,
                gamma_bytes=len(actual_gamma), gamma_sha256=hashlib.sha256(actual_gamma).hexdigest(),
                colour_bytes=len(actual_colour), colour_sha256=hashlib.sha256(actual_colour).hexdigest(),
                expanded_bytes=len(expanded), expanded_sha256=hashlib.sha256(expanded).hexdigest(),
                published_epoch=epoch, apply_mask=3, consumer_output_matches_native_reference=True,
                controlled_admission=True, event_input='0x1000100', hardware_acceptance=False)


REJECTION_CASES = ('revision2', 'matrix_selector', 'cc1_selector', 'matrix_data',
                   'cc1_data', 'late_cc1', 'mixed_parameter', 'mixed_domain')


SD260_REJECTIONS = (*REJECTION_CASES[1:], 'late_matrix', 'late_matrix_selector',
                    'late_cc1_selector', 'other_parameter', 'secondary_domain')


def profile21_recovery(cp, bundle, fault, *, sd_bin=None, ap_window=None):
    """Run the actual parent, jobs, requeue and both native recovery workers.

    Use slot 6 and an explicit isolation boundary for the six unrelated
    transports. No selector, receipt or generation output is manufactured.
    """
    from types import SimpleNamespace
    from .cp_commit import STATE_VA as COMMIT
    from .cp_joint_frames_probe import (
        DST, MASTER, MODE, OWNER, JointFrames, compact_expansion_oracle,
    )
    from .cp_publication import STATE_VA as PUB
    from .cp_workers_parent_probe import ParentMachine, run_parent
    from .cp_workers_recovery_probe import receive_scheduler

    strict_profile = bundle.images['commit'].sd260_profile21
    if fault not in (SD260_REJECTIONS if strict_profile else REJECTION_CASES):
        raise ValueError('Unknown profile 21 negative control')
    if strict_profile and (sd_bin is None or ap_window is None):
        raise ValueError('Use the R2 input and AP output for strict profile controls')
    revision = 2 if strict_profile or fault == 'revision2' else 3
    j = JointFrames(cp, bundle, contract=revision, machine_factory=ParentMachine,
                    sd_bin=sd_bin, ap_window=ap_window)
    m = j.machine
    images = SimpleNamespace(**j.images)
    install_profile21(m)
    if fault != 'mixed_domain':
        profile_inputs(m, SNAPSHOT, MASTER)
    m.fixture['slot'] = 5
    for offset in (0x14, 0x18):
        m.write32(0x1A694F8+offset, 12)
    report = run_parent(m, images, {}, isolate_recipe=True, domain_match=True)
    assert report['complete_parent_returned'] and not report['error']
    jobs = [row for row in m.records[-report['queue_records']:] if row[0] in (1, 2)]
    assert [row[0] for row in jobs] == [1, 2]
    assert not m.receive(jobs[0])

    def invert_byte(address):
        m.u.mem_write(address, bytes([m.u.mem_read(address, 1)[0] ^ 1]))

    early = {'matrix_selector': MATRIX_SELECTOR, 'cc1_selector': CC1_SELECTOR,
             'matrix_data': MATRIX_COEFFICIENTS+575, 'cc1_data': CC1_COEFFICIENTS+63}
    if fault in early:
        invert_byte(early[fault])
    if fault == 'mixed_domain':
        # A negative control changes the source between jobs. Both domains
        # and all parameter numbers are still computed by native routines.
        assert m.read32(COMMIT+68) == 0
        profile_inputs(m, SNAPSHOT, MASTER)
    if fault in ('mixed_parameter', 'other_parameter', 'secondary_domain'):
        # Exercise the original callback between real CC1 and matrix calls.
        assert m.receive(jobs[1], pause_at=0x750584)
        assert m.read32(COMMIT+60) == 22 and m.read32(COMMIT+96) == 1
        args = {'mixed_parameter': (0, 1, 0xFFFFFFFF),
                'other_parameter': (22, 1, 0xFFFFFFFF),
                'secondary_domain': (21, 3, 0)}[fault]
        assert not m.call(j.commit['nc_absolute_acquire'], m.read32(COMMIT+56), *args)
        assert m.read32(COMMIT+20) == 14
        m.resume()
    else:
        assert not m.receive(jobs[1])
    assert m.parameters[-16:] == [21]*16
    late = {'late_matrix': MATRIX_COEFFICIENTS+575, 'late_cc1': CC1_COEFFICIENTS+63,
            'late_matrix_selector': MATRIX_SELECTOR, 'late_cc1_selector': CC1_SELECTOR}
    if fault in late:
        assert m.call(j.commit['nc_generation_ready'], 1, 0) == 1
        invert_byte(late[fault])
    first = list(struct.unpack('<5I', m.u.mem_read(COMMIT+92, 20)))
    failure, domain = m.read32(COMMIT+20), m.read32(COMMIT+68)
    assert domain == (0 if fault == 'mixed_domain' else 1)
    if fault in late or fault == 'mixed_domain':
        assert not failure and first == [1, 1, 0, 1, 1]
    else:
        assert failure == 14
    assert m.call(j.commit['nc_generation_ready'], 1, 0) == 0
    assert m.read32(PUB+52) == m.selector() == m.gamma_selector() == 0
    m.call(0x4D6CB4, 0x1358, count=400000)
    assert m.records[-1][0] == 10
    receive_scheduler(m, m.records[-1], 0x1A69478)
    assert [row[0] for row in m.records[-2:]] == [1, 2]
    assert m.state()['native_only'] == 1 and m.state()['epoch'] == 2
    for job in m.records[-2:]:
        assert not m.receive(job)
    second = list(struct.unpack('<5I', m.u.mem_read(COMMIT+92, 20)))
    assert second == [6, 6, 0, 6, 6] and not m.read32(COMMIT+20)
    assert m.read32(COMMIT+60) == 0 and m.parameters[-16:] == [21]*16
    assert m.read32(PUB+52) == m.selector() == m.gamma_selector() == 0
    assert m.kernel.call(0x5E9A4C, 0x3A, 0x1000100, thumb=False) == 0
    m.call(0x4D6CB4, 0x1359, count=400000)
    assert m.records[-1][0] == 12
    receive_scheduler(m, m.records[-1], 0x1A694F8)
    assert not m.state()['epoch'] and not m.state()['source_lease']
    assert m.read32(COMMIT+228) == 3 and m.selector() == m.gamma_selector() == 1
    m.kernel.call(0x749C94, j.first_frame+DST, OWNER, MODE, 0)
    assert m.read32(PUB+52) == j.pool.call('nf_frame_epoch', j.first_frame+DST) == 2
    expected = compact_expansion_oracle(cp, j.native)
    assert j.pool.payload(j.first_frame) == expected != compact_expansion_oracle(cp, j.grids[5])
    return dict(fault=fault, slot=6, revision=revision, parameter=21, first_domain=domain,
                first_status=first, first_failure=failure, first_eligible=False, recovery_status=second,
                published_epoch=2, apply_mask=3, native_bytes=len(expected),
                native_sha256=hashlib.sha256(expected).hexdigest(), isolated_other_queues=6,
                event_input='0x1000100', hardware_acceptance=False)


def main():
    import argparse
    import gc
    from .cp_absolute_probe import probe_absolute
    from .cp_bundle import build_bundle
    from .cp_pack import CP_SHA256
    from .schema import PROFILE_ABI_SHA256

    if not __debug__:
        raise SystemExit('Run with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    cp = args.cp.read_bytes()
    if hashlib.sha256(cp).hexdigest() != CP_SHA256:
        raise ValueError('Expected the pinned 2.53 component')
    bundle = build_bundle(cp, frames=True)
    rows = []
    for slot in range(6):
        rows.append(compare_profile21(cp, bundle, slot, colour_first=bool(slot % 2)))
        gc.collect()
    rejected = []
    for fault in REJECTION_CASES:
        rejected.append(profile21_recovery(cp, bundle, fault))
        gc.collect()
    report = dict(schema='a7cr-profile21-controls/1', cp_sha256=CP_SHA256,
                  profile_abi_sha256=PROFILE_ABI_SHA256,
                  component_code_sha256={r['name']: r['sha256'] for r in bundle.report['code']},
                  reference_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(),
                  source_fields=dict(offset_3c=0, offset_a8=2, offset_b4=0),
                  arithmetic=probe_absolute(cp, profile21=True), comparisons=rows,
                  negative_controls=rejected, native_dynamic_adjustments_preserved=True,
                  camera_mode_mapping_verified=False, pixel_error_measured=False,
                  hardware_acceptance=False, camera_io=False, installable=False)
    with args.output.open('x', encoding='utf-8') as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write('\n')


if __name__ == '__main__':
    main()
