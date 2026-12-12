"""Actual queue/parent-prefix/tail evidence, with no successful worker stub."""
from dataclasses import replace
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_lifecycle import (
    build_lifecycle, prototype_patches, initial_state, CODE_VA, CODE_BYTES,
    STATE_VA, STATE_BYTES, ENTRY_SITES, QUEUE_SITES, BANK_SITES,
)
from tools.native_recipe.cp_lifecycle_probe import probe
from tools.native_recipe.cp_pack import CP_BASE


@pytest.fixture(scope='module')
def cp():
    source=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return Path(source).read_bytes()


def test_lifecycle_has_bounded_code_and_explicit_external_state():
    image=build_lifecycle()
    assert image.base==CODE_VA and 0<len(image.code)<=CODE_BYTES
    assert image.state==STATE_VA and len(initial_state())==STATE_BYTES==128
    assert {'nl_dispatch','nl_admit','nl_pair_returned','nl_retire',
            'nl_commit_retire','nl_publish_banks','nl_current_epoch'}<=image.entries.keys()
    with pytest.raises(ValueError,match='reserved'):
        build_lifecycle(state=STATE_VA+128)


def test_original_queue_parent_and_bank_tail_instructions(cp):
    report=probe(cp)
    assert report['passed'] and report['case_count']==35
    assert report['native_queues']['same_queue'] is False
    assert report['parent_observer_tested'] is True
    assert report['full_worker_returns_proven'] is False
    assert report['recipe_stage_success_claimed'] is False
    assert report['parent_direct_return_guard_enabled'] is False
    assert report['production_parent_patch_enabled'] is False
    assert report['forced_native_recovery_proven'] is False
    assert report['collector_reader_exclusion_proven'] is False
    assert report['producer_integration_accepted'] is False
    assert report['capability_descriptor_release_allowed'] is report['camera_io'] is False
    assert sum(row['case']=='native_bank_tail' for row in report['cases'])==16


def test_fragments_are_pinned_and_exclude_parent_by_default(cp):
    image=build_lifecycle()
    patches=prototype_patches(cp,image)
    assert set(patches)=={CODE_VA-CP_BASE,STATE_VA-CP_BASE,
        *(x-CP_BASE for x in ENTRY_SITES if x!=0x4D76A0),
        *(x-CP_BASE for x in QUEUE_SITES),*(x-CP_BASE for x in BANK_SITES)}
    assert 0x4D76A0-CP_BASE not in patches
    assert not any(at<=0x1B300<at+len(raw) for at,raw in patches.items())
    damaged=bytearray(cp);damaged[0x4D76A0-CP_BASE]^=1
    with pytest.raises(ValueError,match='Exact pinned'):
        prototype_patches(bytes(damaged),image)
    with pytest.raises(ValueError,match='allocation'):
        prototype_patches(cp,replace(image,base=0x127000))
