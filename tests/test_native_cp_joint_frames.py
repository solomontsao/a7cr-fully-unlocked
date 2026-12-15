"""Real producers, original collector, retained-frame ABA and whole recovery."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import replay


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned 2.53 CP fixture is required')
    cp = Path(path).read_bytes()
    bundle = build_bundle(cp, frames=True)
    assert {'timer','workspace','frame_pool','source','recovery'} <= bundle.images.keys()
    assert bundle.images['frame_pool'].base == 0x10E000
    assert bundle.images['timer'].base == 0x10D000
    assert bundle.images['workspace'].base == 0xC2F680
    assert bundle.images['residual'].base == 0x124800
    assert bundle.images['commit'].expanded_stage == bundle.images['frame_pool'].entries['nf_expanded_stage']
    assert bundle.report['passed'] and not bundle.report['capability_descriptor_issued']
    return cp, bundle


def test_retained_frames_survive_bank_reuse_repeated_slot_and_reset(source):
    report = replay(*source, 'reuse')
    rows = report['generations']
    assert report['retained_frames'] == 7
    assert [r['published_epoch'] for r in rows] == list(range(1, 8))
    assert [r['mode'] for r in rows] == [4, 4, 4, 4, 3, 2, 4]
    assert rows[2]['expected_sha256'] == rows[3]['expected_sha256']
    assert rows[0]['expected_sha256'] == rows[-1]['expected_sha256']
    assert rows[0]['scratch_overwritten_after_unlock']
    assert all(row['expanded_stores']==405 for row in rows)
    assert not report['installable']


def test_bad_expansion_refuses_ticket_then_rebuilds_native_and_same_custom_slot(source):
    report = replay(*source, 'recovery')
    rows = report['generations']
    assert report['retained_frames'] == 3
    assert [r['original_apply_bits'] for r in rows] == [3, 0, 3, 3]
    assert [r['published_epoch'] for r in rows] == [1, 1, 3, 4]
    assert rows[1]['expected_sha256'] == rows[-1]['expected_sha256']
    assert rows[2]['expected_sha256'] not in {rows[0]['expected_sha256'], rows[1]['expected_sha256']}
    assert rows[2]['stages'] == [6, 6, 0, 6, 6]
    assert rows[-1]['stages'] == [1, 1, 0, 1, 1]
    assert not report['full_parent_executed'] and not report['stage_success_stub']
