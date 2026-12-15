"""Actual native construction/wait slices, without making waits succeed."""
import os
from pathlib import Path
import pytest

from tools.native_recipe.cp_workers_schedule_probe import probe_schedule, probe_events, probe_source_admission


def test_original_parent_timer_companion_and_collector_queue_records():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    report = probe_schedule(Path(path).read_bytes())
    assert report['passed']
    assert report['companion_and_parent_different_queues']
    assert report['companion_has_prior_wait_dependencies']
    assert report['full_initial_dispatch_contains_snapshot_producer']
    assert not report['tested_timer_slice_contains_snapshot_producer']
    assert not report['native_wait_return_modeled']
    assert not report['full_parent_or_timer_executed']
    assert not report['forced_regeneration_rearm_proven']
    assert not report['production_parent_patch_enabled']


def test_original_event_query_is_nonconsuming_but_parent_can_clear_after_it():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    report = probe_events(Path(path).read_bytes())
    assert report['passed'] and report['original_attribute'] == 2
    assert report['mode2_is_and'] and report['mode1_is_or']
    assert not report['event3a_default_wait_consumes']
    assert report['zero_timeout_miss_is_minus_50']
    assert report['parent_can_clear_100_after_successful_preflight']
    assert not report['collector_preflight_alone_proves_no_wait']
    assert not report['modeled_wait_return']


def test_source_admission_uses_original_recurring_irq_and_rejection_epilogue():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    report=probe_source_admission(Path(path).read_bytes())
    assert report['passed'] and report['retained_registration']
    assert report['after_rejection_next_real_irq_reaches_original_body']
    assert report['busy_callbacks']==[101,102]
    assert not report['blocking_or_success_return_stub']
    assert not report['full_parent_executed']
    assert not report['cold_collector_handshake_integrated']
    assert not report['production_parent_patch_enabled']
