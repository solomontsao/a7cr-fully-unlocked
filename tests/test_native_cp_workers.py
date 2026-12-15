"""Real queued 23CF10 bodies; no worker return or bank flip is fabricated."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_lifecycle import build_lifecycle
from tools.native_recipe.cp_workers_probe import ColourWorkerMachine, SNAPSHOT, probe


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return Path(path).read_bytes(), build_lifecycle()


@pytest.fixture(scope='module')
def colour_report(source):
    return probe(source[0])


@pytest.mark.parametrize('slot', range(6))
def test_real_queued_colour_generates_matrix_cc1_but_cannot_publish_without_gamma(colour_report, slot):
    row = colour_report['cases'][slot]
    assert row['initialization']['counts'].get('matrix_callsite', 0) == 0
    assert row['native_generation']['counts']['matrix_callsite'] == 16
    assert row['native_generation']['selector'] == 0
    assert row['candidate']['selector'] == 0
    assert row['state']['colour'] == 4 and row['state']['gamma'] == 2
    assert row['statuses'][:2] == [1, 1]
    assert row['matrix_parameters'] == [0]*16
    assert row['stages']['absolute_acquire'] == 17
    assert row['stages']['colour_worker_return'] == row['stages']['native_completion'] == 1
    assert row['native_full_worker_oracle']['exact_equal']
    assert row['native_full_worker_oracle']['output_bytes'] == 0x19FC
    assert not row['native_full_worker_oracle']['custom_consumers_installed']
    assert row['gamma_pending_blocks_collection']
    assert not colour_report['complete_four_stage_generation_proven']
    assert not colour_report['manual_worker_terminal_writes']
    assert not colour_report['manual_bank_flip_writes_between_generations']


def test_full_worker_exposes_original_residual_domain_gate(colour_report):
    for row in colour_report['cases']:
        assert row['residual_source']['root_first_two'] == [1, 0]
        assert row['residual_source']['native_priority'] == 0
        assert row['stages'].get('residual_acquire', 0) == 0
        assert row['stages']['residual_completed'] == 1
    assert not colour_report['production_patch_enabled']
    assert not colour_report['capability_release_allowed']


@pytest.mark.parametrize('action', ('cancel', 'changed_request', 'duplicate_enqueue'))
def test_delayed_actual_body_keeps_ownership_until_original_return(source, action):
    cp, image = source
    m = ColourWorkerMachine(cp, image)
    m.warmup()
    epoch = m.admit()
    m.enqueue(0)
    m.enqueue(1)
    m.call('nl_dispatch_end', epoch)
    record = m.records[-1]
    assert m.receive(record, pause_at=0x23CF20)
    assert m.state()['colour'] == 3
    assert m.read32(0x1A695D8) == 1
    original_count = m.counts['native_completion']
    if action == 'cancel':
        assert m.call('nl_cancel', epoch) == 1
    elif action == 'changed_request':
        m.write32(0x30001000, 0x1358)
    else:
        before = bytes(m.u.mem_read(0x128A338, 0xE0))
        records = len(m.records)
        m.enqueue(1)
        assert bytes(m.u.mem_read(0x128A338, 0xE0)) == before
        assert len(m.records) == records
    assert m.call('nl_retire', epoch) == m.call('nl_pair_returned', epoch) == 0
    assert m.counts['native_completion'] == original_count
    m.resume()
    assert m.state()['colour'] == 4 and m.state()['gamma'] == 2
    assert m.counts['native_completion'] == original_count+1
    assert m.read32(0x1A695D8) == 0 and m.selector() == 0
    assert m.call('nl_pair_returned', epoch) == 0
    assert m.call('nl_retire', epoch) == 0


def test_real_rejection_and_real_colour_return_retire_to_pending_recovery(source):
    cp, image = source
    m = ColourWorkerMachine(cp, image)
    m.warmup()
    epoch = m.admit()
    m.reject = {1}
    m.enqueue(0)
    m.run_colour()
    m.call('nl_dispatch_end', epoch)
    assert m.state()['gamma'] == 5 and m.state()['colour'] == 4
    assert m.call('nl_pair_returned', epoch) == 0
    assert m.call('nl_retire', epoch) == 1
    assert m.state()['recovery_pending'] == 1
    new = m.admit()
    assert new == epoch+1 and m.state()['native_only'] == 1
    m.reject = set()
    m.enqueue(0)
    m.enqueue(1)
    m.call('nl_dispatch_end', new)
    record = m.records[-1]
    stale = bytearray(record[1])
    struct.pack_into('<I', stale, 20, epoch)
    before = m.counts['colour_worker']
    assert not m.receive((2, bytes(stale)))
    assert m.counts['colour_worker'] == before
    assert m.state()['colour'] == 2 and m.read32(0x1A695D8) == 1
    assert not m.receive(record)
    assert m.state()['colour'] == 4 and m.state()['gamma'] == 2
    assert m.call('nl_pair_returned', new) == 0
    # Admission is explicit here. This is NOT a proved native timer rearm.
    assert m.selector() == 0


def test_invalid_interpolation_input_is_native_diagnostic_not_success(source):
    cp, image = source
    m = ColourWorkerMachine(cp, image)
    m.run_colour()
    m.u.mem_write(0x1794E60+0x100, bytes(32))
    before = m.counts['colour_worker_return']
    m.enqueue(1)
    with pytest.raises(AssertionError, match='Native diagnostic'):
        m.receive(m.records[-1])
    assert m.counts['colour_worker_return'] == before
    assert m.read32(0x1A695D8) == 1


def test_native_profile_and_special_route_choose_real_parameters(source):
    cp, image = source
    native = ColourWorkerMachine(cp, image, profile=0)
    _, result = native.warmup()
    assert result['native_parameter'] == 21
    assert native.parameters == [21]*16
    special = ColourWorkerMachine(cp, image, profile=0, override=0)
    special.run_colour()
    result = special.run_colour()
    assert result['native_parameter'] in (36, 37)
    assert result['counts'].get('matrix_callsite', 0) == 0


def test_source_marker_is_read_by_real_worker_after_delivery_not_frozen_by_queue(source):
    cp, image = source
    m = ColourWorkerMachine(cp, image)
    m.warmup()
    epoch = m.admit()
    m.enqueue(0)
    m.enqueue(1)
    m.call('nl_dispatch_end', epoch)
    assert m.receive(m.records[-1], pause_at=0x23CF20)
    # Execute the actual parent memcpy slice while the old body is delayed.
    # The new master is an explicit input; no test host write changes snapshot.
    master = 0x172EC00
    m.u.mem_write(master, bytes(m.u.mem_read(SNAPSHOT, 0xE18)))
    m.write32(master+0x964, 254)
    m.u.reg_write(m.a.UC_ARM_REG_R5, master)
    m.u.reg_write(m.a.UC_ARM_REG_SP, 0x300FD000)
    m.u.emu_start(0x4D9B7F, 0x4D9B92, count=10000)
    assert m.u.reg_read(m.a.UC_ARM_REG_PC) == 0x4D9B92
    assert m.read32(SNAPSHOT+0x964) == 254
    m.resume()
    assert m.residual_inputs[-1]['marker'] == 254
    assert m.state()['colour'] == 4 and m.selector() == 0
    assert m.call('nl_pair_returned', epoch) == 0
    # This negative control documents the remaining source-ownership boundary.
