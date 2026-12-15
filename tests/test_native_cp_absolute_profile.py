"""Real joint worker and recovery tests for the explicit revision-3 profile."""

import pytest

from tools.native_recipe.cp_absolute import CODE_START
from tools.native_recipe.cp_absolute_profile_probe import (
    REJECTION_CASES, compare_profile21, profile21_recovery, profile21_reference,
)
from tools.native_recipe.cp_gamma_dirty import CODE_VA as DIRTY_BASE
from tools.native_recipe.schema import neutral_recipe


@pytest.fixture(scope='module')
def linked(frame_linked):
    cp, bundle = frame_linked
    image = bundle.images['absolute']
    assert image.base == image.entries['profile21'] == CODE_START
    assert image.base + len(image.code) <= DIRTY_BASE
    return cp, bundle


def test_reference_is_distinct_from_parameter_zero():
    matrix, cc1 = profile21_reference()
    basis = neutral_recipe(contract=3)['basis']
    for data, key, changed in ((matrix, 'matrix_hex', 367), (cc1, 'cc1_hex', 24)):
        original = bytes.fromhex(basis[key])
        assert sum(x != y for x, y in zip(data, original, strict=True)) == changed


@pytest.mark.parametrize('slot', range(6))
def test_all_slots_match_unmodified_parameter21_algorithm(linked, slot):
    result = compare_profile21(*linked, slot, colour_first=bool(slot % 2))
    assert result['consumer_output_matches_native_reference']
    assert result['gamma_bytes'] == 2708 and result['colour_bytes'] == 6652
    assert result['expanded_bytes'] == 1620 and result['published_epoch'] == 1
    assert result['apply_mask'] == 3 and not result['hardware_acceptance']


@pytest.mark.parametrize('fault', REJECTION_CASES)
def test_wrong_profile_recovers_whole_native_generation(linked, fault):
    result = profile21_recovery(*linked, fault)
    assert not result['first_eligible'] and result['recovery_status'] == [6, 6, 0, 6, 6]
    assert result['published_epoch'] == 2 and result['native_bytes'] == 1620
    assert result['apply_mask'] == 3 and not result['hardware_acceptance']
