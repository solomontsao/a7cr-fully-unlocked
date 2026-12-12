"""Optional pinned full Gamma builder replay; no camera input is read."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_gamma import (build_gamma, prototype_patches, SHADOW_TABLE_FILE,
                                         SHADOW_TABLE_BYTES)
from tools.native_recipe.cp_audit import GAMMA_BOUND_SITES
from tools.native_recipe.cp_gamma_probe import probe_gamma
from tools.native_recipe.cp_memory import CAPABILITY_FILE, CODE_VA
from tools.native_recipe.cp_pack import CP_BASE, PROPOSED_FILE_OFFSET, PACK_BYTES


@pytest.fixture(scope='module')
def cp():
    source = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned 2.53 CP for offline instructions; no device is read')
    return Path(source).read_bytes()


def test_complete_original_gamma_builder_and_exact_fallback(cp):
    result = probe_gamma(cp)
    assert result['passed'] and result['native_selector_return_preserved']
    assert len(result['slot_domain_cases']) == 12
    assert len(result['fallback_cases']) == 29
    assert len(result['package_fallback_cases']) == 36
    assert len(result['pack_transition_cases']) == 12
    assert result['native_selector_bounds_preserved']
    assert result['register_and_stack_preservation']
    assert result['native_gamma_callees_stubbed'] is False
    assert result['joint_producer_activation_accepted'] is result['camera_io'] is False


def test_gamma_fragments_keep_data_and_capability_outside_code(cp):
    fragments = prototype_patches(cp, build_gamma(CODE_VA+0x1000, CODE_VA+0x1100))
    for offset, data in fragments.items():
        assert not (offset < PROPOSED_FILE_OFFSET+PACK_BYTES and offset+len(data) > PROPOSED_FILE_OFFSET)
        assert not (offset < CAPABILITY_FILE+64 and offset+len(data) > CAPABILITY_FILE)
    assert SHADOW_TABLE_FILE > PROPOSED_FILE_OFFSET+PACK_BYTES
    assert len(fragments[SHADOW_TABLE_FILE]) == SHADOW_TABLE_BYTES
    assert all(at not in fragments for at in GAMMA_BOUND_SITES)
    with pytest.raises(ValueError, match='audited code window'):
        prototype_patches(cp, build_gamma(CP_BASE+CAPABILITY_FILE, CODE_VA+0x1100))
