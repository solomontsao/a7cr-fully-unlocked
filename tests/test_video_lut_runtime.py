"""Published code bounds plus optional full private-CP instruction replay."""
from pathlib import Path
import os
import json

import pytest
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

from tools.video_lut import patch_cp

EXPECTED_WINDOWS = {
    'producer_islands': (0x1354dc, 12), 'initial_branch': (0x13552c, 2),
    'native_gate': (0x13555a, 4), 'cache_branch': (0x13556c, 2),
    'settle_exits': (0xb274f4, 10), 'pending_dispatch': (0xb2750e, 18),
    'preview_guard': (0xb27520, 56), 'pending_tail': (0xb27578, 22),
    'consumer_copy': (0x324f52, 108), 'consume': (0x324ffc, 58),
    'consumer_override_copy': (0x32507a, 144), 'unlock_hook': (0x682ce0, 4),
}


def test_manifest_is_bounded_to_reviewed_cp_instructions():
    spec = patch_cp.manifest()
    assert {r['name']: (r['offset'], r['bytes']) for r in spec['windows']} == EXPECTED_WINDOWS
    assert sum(r['bytes'] for r in spec['windows']) == 440
    assert spec['source_sha256'] == '09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0'
    assert spec['file_bytes'] == 18085024
    assert spec['camera_io'] is False and spec['hardware_acceptance'] == 'pending'


def test_unlinked_blx_is_not_a_self_branch():
    block = next(r for r in patch_cp.manifest()['windows'] if r['name'] == 'consumer_override_copy')
    raw = bytes.fromhex(block['after'])
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    ins = next(md.disasm(raw[0x66:0x6a], 0x42d0e0))
    assert (ins.mnemonic, ins.op_str) == ('blx', '#0x6075dc')


def test_unknown_full_image_and_truncation_fail_closed():
    for source in (b'', bytes(18085024), bytes(18085023)):
        with pytest.raises(ValueError, match='Exact'):
            patch_cp.apply(source)


@pytest.mark.parametrize('change', ['target', 'range'])
def test_manifest_cannot_change_target_identity_or_owned_ranges(tmp_path, monkeypatch, change):
    spec = patch_cp.manifest()
    if change == 'target':
        spec['target_sha256'] = '0' * 64
    else:
        spec['windows'][0]['offset'] += 2
    path = tmp_path / 'changed.json'
    path.write_text(json.dumps(spec))
    monkeypatch.setattr(patch_cp, 'MANIFEST_PATH', path)
    with pytest.raises(ValueError, match='identity|ranges'):
        patch_cp.manifest()


def test_clang_rebuild_matches_every_fixed_opcode_window():
    from tools.video_lut.assembler import build
    blocks = build()
    for row in patch_cp.manifest()['windows']:
        assert blocks[row['name']] == bytes.fromhex(row['after'])


def test_clang_rejects_unresolved_relocations():
    from tools.video_lut.clang_thumb import _compile
    with pytest.raises(ValueError, match='Unresolved'):
        _compile('.syntax unified\n.thumb\n.text\n.global __asm_start\n__asm_start:\nbl unresolved_symbol\n__asm_end:', 'thumb')


@pytest.fixture(scope='module')
def actual_images():
    path = os.environ.get('A7CR_VIDEO_CP_SOURCE')
    if not path:
        pytest.skip('A7CR_VIDEO_CP_SOURCE is required for actual private CP replay; no device is read')
    source = Path(path).read_bytes()
    target, report = patch_cp.apply(source)
    supplied = os.environ.get('A7CR_VIDEO_CP_TARGET')
    if supplied:
        assert Path(supplied).read_bytes() == target
    return source, target, report


def test_exact_actual_cp_inverse_and_payload(actual_images):
    source, target, report = actual_images
    assert patch_cp.restore(target) == source
    assert len(source) == len(target)
    assert report['changed_byte_count'] == 394
    assert report['six_table_payload_unchanged']
    assert report['loader_descriptor_unchanged']
    assert report['outside_windows_unchanged']


@pytest.mark.parametrize('window', list(EXPECTED_WINDOWS))
def test_actual_partial_or_corrupt_patch_is_rejected(actual_images, window):
    source, target, _ = actual_images
    at, size = EXPECTED_WINDOWS[window]
    changed = bytearray(target)
    changed[at + size // 2] ^= 1
    with pytest.raises(ValueError, match='Exact'):
        patch_cp.restore(bytes(changed))
    partial = bytearray(source)
    partial[at:at + size] = target[at:at + size]
    with pytest.raises(ValueError, match='Exact'):
        patch_cp.apply(bytes(partial))


def test_actual_instructions_all_runtime_regressions(actual_images):
    from tools.video_lut.verify_runtime import run_cases
    source, target, _ = actual_images
    rows = run_cases(source, target)
    assert len(rows) == 75
    assert len({r['name'] for r in rows}) == 75
    assert all(r['ok'] for r in rows)
