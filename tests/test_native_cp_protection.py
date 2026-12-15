"""Actual native mapper instructions; software descriptors are not hardware acceptance."""
import os
from pathlib import Path
import struct
from unittest.mock import patch

import pytest

from tools.native_recipe.cp_memory import (
    replay_main_mmu, mapping_patch, CODE_VA, CODE_BYTES, IMMUTABLE_DATA_VA,
    IMMUTABLE_DATA_BYTES, STATE_VA, STATE_BYTES, STATE_FILE, CAPABILITY_FILE,
)


@pytest.fixture(scope='module')
def cp():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned 2.53 CP; no camera is accessed')
    return Path(path).read_bytes()


@pytest.mark.parametrize('frames', [False, True])
def test_full_native_page_tables_only_protect_the_owned_pack_and_code(cp, frames):
    from unicorn import Uc
    instances = []
    def observe(*args, **kwargs):
        machine = Uc(*args, **kwargs)
        instances.append(machine)
        return machine
    with patch('unicorn.Uc', observe):
        before = replay_main_mmu(cp)
        after = replay_main_mmu(cp, executable_code=True, immutable=True, frames=frames)
    old, new = instances
    assert before['passed'] and after['passed']
    assert after['trampoline_registers_and_flags_preserved']
    assert before['page_table_bases'] == after['page_table_bases']
    root = before['page_table_bases'][0]
    l1 = bytes(old.mem_read(root, 16384))
    assert l1 == bytes(new.mem_read(root, 16384))
    changes, tables = [], set()
    for index in range(4096):
        pointer = struct.unpack_from('<I', l1, index * 4)[0]
        if pointer & 3 != 1:
            continue
        table = pointer & ~1023
        tables.add(table)
        a, b = bytes(old.mem_read(table, 1024)), bytes(new.mem_read(table, 1024))
        for page in range(256):
            x, y = struct.unpack_from('<I', a, page * 4)[0], struct.unpack_from('<I', b, page * 4)[0]
            address = (index << 20) | (page << 12)
            if x != y:
                changes.append(address)
                # AP[2:0] changes 1 -> 7, and only code pages clear XN.
                assert x ^ y == (0x220 | int(address >= CODE_VA or address in (0x10D000,0x10E000)))
            if address == STATE_VA & ~4095:
                assert x == y and ((y >> 4) & 3) | ((y >> 7) & 4) == 1
                assert y & 1
                # S=1 and TEX:C:B=000:1:1 preserve the native shared Normal
                # memory attributes needed by cross-core state CAS operations.
                assert y & 0x400 and (y >> 6) & 7 == 0 and y & 0xC == 0xC
                assert not y & 0x800
    assert len(tables) == 7
    assert changes == ([0x10D000,0x10E000] if frames else []) + list(range(IMMUTABLE_DATA_VA, CODE_VA + CODE_BYTES, 4096))
    assert len(changes) == 22 + 2*int(frames)
    assert after['timer_code_page']['ap'] == (7 if frames else 1)
    assert after['timer_code_page']['xn'] != frames
    assert before['snapshot_page'] == after['snapshot_page']
    assert after['snapshot_page']['va'] == 0x10F000 and after['snapshot_page']['xn']
    assert after['frame_code_page']['ap'] == (7 if frames else 1)
    assert after['frame_code_page']['xn'] != frames
    assert after['snapshots_preserved'] and after['frame_code_preserved']
    assert all(row['ap'] == 7 for row in after['pages'])
    assert sum(not row['xn'] for row in after['pages']) == 4
    assert after['ticket_preserved'] and not after['memory_writes_to_ticket']
    assert before['state_page'] == after['state_page']
    assert after['state_page']['shareable'] and after['state_page']['ap'] == 1
    assert after['actual_hardware_mmu'] is after['post_init_lifetime_accepted'] is False
    assert [call['options'][0] for call in after['map_calls'][-2:]] == [13, 15]
    assert after['map_calls'][-2]['args'][1:] == [IMMUTABLE_DATA_VA, IMMUTABLE_DATA_BYTES, IMMUTABLE_DATA_VA]


def test_protection_emits_no_data_state_or_capability_write(cp):
    fragments = mapping_patch(cp, immutable=True)
    for offset, raw in fragments.items():
        assert offset >= 0x20000 and len(raw) < 256
        for low, high in ((STATE_FILE, STATE_FILE + STATE_BYTES), (0xA000, 0x1C000),
                          (CAPABILITY_FILE, CAPABILITY_FILE + 64)):
            assert offset + len(raw) <= low or offset >= high


def test_protection_requires_the_code_mapping(cp):
    with pytest.raises(ValueError, match='dedicated executable'):
        replay_main_mmu(cp, immutable=True)
