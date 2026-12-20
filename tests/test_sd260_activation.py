"""2.60's explicit R2 / verified native 21 consumer. Never installs components."""
import os
from pathlib import Path

import pytest

from test_native_cp_irq_schedule import ComparatorMachine, replay_irq
from test_native_cp_joint_frames import replay_ap_inputs
from tools.native_recipe.cp_absolute_probe import probe_absolute
from tools.native_recipe.cp_absolute_profile_probe import (
    SD260_REJECTIONS, compare_profile21, profile21_recovery,
)
from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_sd260_activation_probe import EXAMPLE, EXAMPLE_SHA, scheduled_slot, sha
from tools.native_recipe.cp_workers_schedule import build_schedule_images
from tools.sd_lut.native_bin import NativeBIN, build as build_bin
from tools.sd_lut.runtime.build import build as build_ap


@pytest.fixture(scope='module')
def strict(tmp_path_factory):
    source = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:
        pytest.skip('Pinned 2.53 CP fixture required')
    cp = Path(source).read_bytes()
    bundle = build_bundle(cp, frames=True, sd260=True, sd260_profile21=True)
    elf, _, ap = build_ap(tmp_path_factory.mktemp('sd260-activation'), sd260=True)
    assert ap['native_transaction']['accepted_bin_versions'] == [8]
    assert ap['native_transaction']['native_contracts'] == [2]
    assert ap['diagnostics']['firmware_version'] == '2.60'
    assert bundle.report['sd_input'] == dict(target='2.60', format=8, native_contract=2,
                                              accepts_legacy=False, parameter21=False)
    assert bundle.report['runtime_policy']['eligible_parameters'] == [0, 21]
    assert not bundle.report['runtime_policy']['file_migration']
    assert not bundle.report['installable'] and not bundle.report['capability_descriptor_issued']
    return (cp, bundle), elf


@pytest.fixture(scope='module')
def studio(strict):
    linked, elf = strict
    raw = EXAMPLE.read_bytes()
    assert sha(raw) == EXAMPLE_SHA
    doc = NativeBIN.parse(raw)
    assert doc.active_mask == 63 and doc.native_contract == 2
    assert all(r['parameter'] == 0 for r in doc.native_recipes)
    # Existing test-only AP capability read. It is never installed in the CP.
    window = replay_ap_inputs(linked, elf, 2, [raw])
    return linked, dict(sd_bin=raw, ap_window=window)


@pytest.mark.parametrize('options', [
    {}, {'frames': True}, {'sd260': True}, {'frames': True, 'sd260': True, 'sd260_profile21': 1}])
def test_explicit_profile_requires_strict_immutable_pair(options):
    with pytest.raises(ValueError):
        build_bundle(b'', **{'sd260_profile21': True, **options})
    with pytest.raises(ValueError):
        build_schedule_images(sd260=options.get('sd260', False), sd260_profile21=True)


@pytest.mark.parametrize('slot', range(6))
def test_r2_absolute_output_is_native_target_oracle(studio, slot):
    linked, inputs = studio
    report = compare_profile21(*linked, slot, colour_first=bool(slot % 2), **inputs)
    assert report['consumer_output_matches_native_reference']
    assert report['gamma_bytes'] == 2708 and report['colour_bytes'] == 6652
    assert report['expanded_bytes'] == 1620 and report['published_epoch'] == 1
    assert report['apply_mask'] == 3 and not report['hardware_acceptance']


@pytest.mark.parametrize('parameter', [0, 21])
@pytest.mark.parametrize('slot', range(6))
def test_r2_source_parent_publishes_all_four_stages(studio, parameter, slot):
    linked, inputs = studio
    result = scheduled_slot(*linked, slot, parameter=parameter, colour_first=bool(slot % 2), **inputs)
    assert result['published_epoch'] == 1 and result['stages'] == [1, 1, 0, 1, 1]
    assert result['input_revision'] == 2 and result['authored_parameter'] == 0


@pytest.mark.parametrize('fault', SD260_REJECTIONS)
def test_r2_unverified_routes_recover_entire_native_generation(studio, fault):
    linked, inputs = studio
    result = profile21_recovery(*linked, fault, **inputs)
    assert result['revision'] == 2 and not result['first_eligible']
    assert result['published_epoch'] == 2 and result['recovery_status'] == [6, 6, 0, 6, 6]


def test_r2_no_implicit_activation_of_unconfigured_slot(strict):
    linked, elf = strict
    raw = EXAMPLE.read_bytes()
    doc = NativeBIN.parse(raw)
    recipes = list(doc.native_recipes)
    recipes[4] = None
    mixed = build_bin(doc.legacy.raw, recipes, native_contract=2)
    reset = EXAMPLE.with_name('six-reset-r2.BIN').read_bytes()
    for data, expected in [(mixed, [6, 6, 0, 6, 1]), (reset, [6, 6, 0, 6, 6])]:
        window = replay_ap_inputs(linked, elf, 2, [raw, data])
        result = scheduled_slot(*linked, 4, sd_bin=data, ap_window=window)
        assert result['stages'] == expected and not result['active']


def test_r2_native_21_irq_interleaving(studio):
    linked, inputs = studio
    joint = JointFrames(*linked, **inputs, machine_factory=ComparatorMachine)
    replay_irq(*linked, joint, profile21=True)


def test_r2_matrix_and_both_cc1_arithmetic(strict):
    (cp, bundle), _ = strict
    report = probe_absolute(cp, profile21=True, sd260_bundle=bundle)
    assert report['case_count'] == 402 and report['contract'] == 2
    assert report['counts']['matrix'] == 324
    assert report['counts']['primary_cc1'] == report['counts']['secondary_cc1'] == 36
    assert report['counts']['fallback'] == 6
