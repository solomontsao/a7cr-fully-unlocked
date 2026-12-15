"""Pinned original-instruction absolute consumer and live-bank race checks."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_absolute import build_absolute, caller_patches, CALL_SITES, CODE_START, CODE_END
from tools.native_recipe.cp_absolute_probe import probe_absolute
from tools.native_recipe.cp_absolute_commit_probe import probe_absolute_commit
from tools.native_recipe.cp_pack import CP_BASE


@pytest.fixture(scope='module')
def cp():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return Path(path).read_bytes()


def test_absolute_consumers_native_oracles_and_bank_changes(cp):
    report = probe_absolute(cp)
    assert report['passed'] and report['case_count'] == 596
    assert report['counts']['race'] == 54 and report['counts']['caller_patch'] == 12
    assert report['zero_native_pack_fallback_cases'] == 6
    assert report['native_consumer_or_adjustment_callees_stubbed'] is False
    assert report['live_banks_read_during_absolute_reconstruction'] is False
    assert report['BSS_bytes'] == 0
    assert report['full_worker_or_joint_commit_accepted'] is False
    assert report['capability_descriptor_release_allowed'] is report['camera_io'] is False


def test_profile21_actual_matrix_row_sums_and_cc1_user_controls(cp):
    report = probe_absolute(cp, profile21=True)
    assert report['passed'] and report['case_count'] == 402
    counts = report['counts']
    assert (counts['matrix'], counts['primary_cc1'], counts['secondary_cc1']) == (324, 36, 36)
    assert counts['fallback'] == 6 and report['parameter'] == 21 and report['contract'] == 3
    assert report['full_worker_or_joint_commit_accepted'] is report['camera_io'] is False


def test_pinned_callsite_rewrites_preserve_original_native_entries(cp):
    image = build_absolute(cp, 0x127F00)
    patches = caller_patches(cp, image)
    assert image.base == CODE_START and image.base+len(image.code) <= CODE_END
    assert set(patches) == {address-CP_BASE for address, _, _ in CALL_SITES}
    assert all(len(raw) == 4 for raw in patches.values())
    assert not {0x7512AA-CP_BASE, 0x7514FC-CP_BASE, 0x751854-CP_BASE} & set(patches)
    damaged = bytearray(cp)
    damaged[CALL_SITES[0][0]-CP_BASE] ^= 1
    with pytest.raises(ValueError, match='Exact A7CR'):
        caller_patches(bytes(damaged), image)


def test_actual_admission_and_commit_binding_at_every_native_callsite(cp):
    report = probe_absolute_commit(cp)
    assert report['passed'] and report['distinct_scenarios'] == 44
    assert len(report['actual_callsite_cases']) == 12
    assert len(report['native_fallback_cases']) == 24
    assert len(report['admission_rejection_cases']) == 7
    assert report['component_callback_calls'] == 50
    assert report['incomplete_collector_held'] is True
    assert report['admission_or_acquire_stubs'] is False
    assert report['original_consumer_or_adjustment_stubs'] is False
    assert report['asynchronous_worker_executed'] is False
    assert report['final_colour_derivation_executed'] is False
    assert report['joint_publication_accepted'] is False
    assert report['capability_descriptor_release_allowed'] is report['camera_io'] is False
