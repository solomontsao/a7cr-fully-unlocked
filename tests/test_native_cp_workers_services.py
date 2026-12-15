"""Strict authored OS responses; original allocator/validation and full body."""
import os
from pathlib import Path
import pytest

from tools.native_recipe.cp_lifecycle import build_lifecycle
from tools.native_recipe.cp_workers_probe import ColourWorkerMachine, probe_buffer_colour
from tools.native_recipe.cp_workers_services import ColourBufferService, WORK


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return Path(path).read_bytes(), build_lifecycle()


@pytest.fixture(scope='module')
def report(source):
    return probe_buffer_colour(source[0])


@pytest.mark.parametrize('slot', range(6))
def test_three_stages_execute_inside_one_real_queued_worker(report, slot):
    row = report['cases'][slot]
    assert row['statuses'] == [1, 1, 0, 0, 1] and row['failure'] == 0
    assert row['candidate']['counts']['absolute_acquire'] == 17
    assert row['candidate']['counts']['residual_acquire'] == 1
    assert row['candidate']['counts']['residual_completed'] == 1
    assert row['residual_source']['root_first_two'] == [1, 0]
    assert row['residual_source']['native_priority'] == 0
    assert row['service']['manual_work_pointer_write'] is False
    assert row['native_full_worker_oracle']['exact_equal']
    assert row['native_full_worker_oracle']['compared_bytes'] == 0x19FC-4
    assert row['native_full_worker_oracle']['both_grid_payloads_exact']
    assert row['state']['colour'] == 4 and row['state']['gamma'] == 2
    assert row['candidate']['selector'] == 0
    assert not report['complete_four_stage_generation_proven']
    assert not report['native_recovery_rearm_proven']


@pytest.mark.parametrize('fault', ('transport_reject', 'short_reply', 'wrong_command',
    'remote_reject', 'zero_segments', 'zero_length', 'invalid_physical',
    'unmapped_page', 'unmapped_buffer'))
def test_rejected_service_never_creates_a_native_buffer_pointer(source, fault):
    cp, image = source
    m = ColourWorkerMachine(cp, image, kernel=True)
    m.warmup()
    service = ColourBufferService(m, fault=fault)
    if fault in ('invalid_physical', 'unmapped_page'):
        assert service.initialize_native() == 0
        assert service.stores[0]['pc'] == '0x23d29a'
    else:
        with pytest.raises(AssertionError, match='Native diagnostic'):
            service.initialize_native()
    assert m.read32(WORK+0x6B0) == 0
    assert len(service.requests) == 1
    assert not service.report()['manual_work_pointer_write']


@pytest.fixture(scope='module')
def expanded(source):
    from tools.native_recipe.cp_expanded_probe import original_cache_probe
    return original_cache_probe(source[0])


def test_original_expansion_matches_signed_grid_oracle_and_native_cache(expanded):
    rows = expanded['cases']
    assert len(rows) == 10
    assert all(row['numerical_oracle_equal'] and row['compared_bytes'] == 0x654 for row in rows)
    assert [row['store_count'] for row in rows] == [405, 0, 0, 405, 0, 405, 405, 405, 405, 405]
    assert [row['dirty_decisions'] for row in rows] == [[1], [0], [0], [1], [0], [1], [1], [1], [1], [1]]
    assert rows[0]['expanded_sha256'] == rows[1]['expanded_sha256'] == rows[2]['expanded_sha256']
    assert rows[0]['expanded_sha256'] != rows[3]['expanded_sha256']
    assert rows[0]['expanded_sha256'] == rows[5]['expanded_sha256']
    assert all(row['expanded_pointer'] == '0x80100000' and row['expanded_flag'] == 0x81 for row in rows)


def test_service_owns_declared_full_three_slot_extent_without_claiming_device_size(expanded):
    from tools.native_recipe.cp_workers_services import BUFFER_BYTES, EXPANDED_SLOT_BYTES, EXPANDED_SLOT_COUNT
    assert BUFFER_BYTES == 8192 and EXPANDED_SLOT_BYTES*EXPANDED_SLOT_COUNT == 4860
    assert expanded['service']['requests'][0]['buffer_bytes'] == BUFFER_BYTES
    assert expanded['service']['device_buffer_size_known'] is False
    assert expanded['service']['expanded_stores']['end_offset'] == EXPANDED_SLOT_BYTES
    assert expanded['native_expansion_slot_indices_executed'] == [0]
    assert expanded['other_two_expansion_slots_executed'] is False
    assert all(row['untouched_tail_bytes'] == BUFFER_BYTES-EXPANDED_SLOT_BYTES for row in expanded['cases'])


def test_held_candidate_still_overwrites_old_shared_expanded_payload(source):
    from tools.native_recipe.cp_expanded_probe import held_candidate_alias_probe
    row = held_candidate_alias_probe(source[0])
    assert row['pack_unchanged'] and row['old_bank_bytes_unchanged'] and row['selector_unchanged']
    assert row['old_pointer_payload_changed']
    assert row['old_expanded_sha256'] != row['new_expanded_sha256']
    assert row['actual_reader_lease_retained'] and row['actual_writer_lease'] == 0
    assert row['actual_collector_mask'] == 12 and row['lifecycle']['gamma'] == 2
    assert row['explicit_probe_admission'] and not row['production_source_irq_executed']
