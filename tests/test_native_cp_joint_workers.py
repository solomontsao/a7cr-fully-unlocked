"""Real four-stage worker outputs, checked against independent native data."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_workers_probe import probe_slot


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    cp = Path(path).read_bytes()
    return cp, build_bundle(cp, publication=True)


@pytest.mark.parametrize('slot', range(6))
def test_real_gamma_cc1_matrix_residual_outputs_match_original_algorithm_oracle(source, slot):
    row = probe_slot(*source, slot)
    assert row['statuses'] == [1, 1, 0, 1, 1] and row['failure'] == 0
    assert row['lifecycle']['gamma'] == row['lifecycle']['colour'] == 4
    assert row['gamma_oracle']['exact_after_row_relocation']
    assert row['colour_oracle']['exact_after_pointer_relocation']
    assert row['colour_oracle']['both_grid_payloads_exact']
    assert row['gamma_environment']['inner_gamma_builder_calls'] == 1
    assert not row['installable'] and not row['complete_collector_executed']
