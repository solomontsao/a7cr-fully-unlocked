"""Optional pinned private-image bootstrap and actual native page-table replay."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_memory import (replay_main_mmu, mapping_patch, CODE_VA,
    CODE_BYTES, CAPABILITY_FILE, MAP_HOOK_VA, MAP_STUB_VA)


@pytest.fixture(scope='module')
def cp():
    source = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not source:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned 2.53 CP for offline instructions; no device is read')
    return Path(source).read_bytes()


@pytest.mark.parametrize('executable', [False, True])
def test_native_init_and_exact_page_permissions(cp, executable):
    result = replay_main_mmu(cp, executable_code=executable)
    assert result['passed'] and result['returned']
    assert result['entire_reserved_window_preserved'] and not result['memory_writes_to_reserved_window']
    assert result['auxiliary_text_preserved'] and not result['memory_writes_to_auxiliary_text']
    assert result['auxiliary_text_page']['va'] == result['auxiliary_text_page']['physical'] == 0xC2F000
    assert result['auxiliary_text_page']['ap'] == 7 and result['auxiliary_text_page']['xn'] is False
    assert sum(not page['xn'] for page in result['pages']) == (4 if executable else 0)
    if executable:
        assert result['trampoline_registers_and_flags_preserved']
        assert result['map_calls'][-1]['args'][1:] == [CODE_VA, CODE_BYTES, CODE_VA]
        assert result['map_calls'][-1]['options'] == [14, 0, 0xFFFFFFFF]
    assert result['actual_hardware_mmu'] is result['post_init_lifetime_accepted'] is False


def test_mapping_patch_cannot_emit_capability_or_change_pack(cp):
    patches = mapping_patch(cp)
    assert set(patches) == {MAP_HOOK_VA-0x108000, MAP_STUB_VA-0x108000}
    assert len(patches[MAP_HOOK_VA-0x108000]) == 4
    assert all(at >= 0x20000 and len(data) < 256 for at, data in patches.items())
    assert CAPABILITY_FILE not in patches
