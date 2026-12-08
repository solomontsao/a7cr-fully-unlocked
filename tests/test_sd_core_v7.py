"""Host-executed pure core v6/v7 regressions. No worker, camera or device I/O."""
from __future__ import annotations

import ctypes
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6, build, f0_encode_literal
from tools.sd_lut.runtime.oracle import Core, bank, names, resized
from test_sd_runtime import image_fixture, string_fixture

V6 = (ROOT / 'research/sd-lut/2.47/sd/A7CR6.BIN').read_bytes()
V7 = (ROOT / 'research/sd-lut/2.49/sd/A7CR6.BIN').read_bytes()


@pytest.fixture(scope='module')
def core(tmp_path_factory):
    out = tmp_path_factory.mktemp('pure-core-v7')
    suffix = '.dll' if sys.platform == 'win32' else '.dylib' if sys.platform == 'darwin' else '.so'
    library = out / ('sync-core' + suffix)
    subprocess.run([sys.executable, '-m', 'ziglang', 'cc', '-O2', '-shared', '-fPIC',
                    '-ffreestanding', '-fno-builtin', '-o', str(library),
                    str(ROOT / 'tools/sd_lut/runtime/sync_core.c')], check=True)
    return Core(library)


def icon_expectations(data, group):
    """Independent expected resource IDs, payload slicing and v6 small-image oracle."""
    doc = A7CR6.parse(data)
    result = {}
    for k in range(6):
        if doc.format_version == 7:
            at = 8438 + k * 21264
            payloads = [data[at:at + 6308], data[at + 6308:at + 12616],
                        data[at + 12616:at + 16940], data[at + 16940:at + 21264]]
        else:
            payloads = [doc.icons[2 * k]['payload'], doc.icons[2 * k + 1]['payload'],
                        f0_encode_literal(resized(doc.icons[2 * k + 1]['raw'])),
                        f0_encode_literal(resized(doc.icons[2 * k]['raw']))]
        if group == 0:
            result.update({0x6c5 + k: payloads[0], 0x8ef + 13 * k: payloads[1],
                           0x181a + 13 * k: payloads[2]})
        else:
            result[0x13a3 + k] = payloads[3]
    return result


def custom_v7():
    slots = A7CR6.parse(V7).to_slots()
    for k, slot in enumerate(slots):
        slot['name'], slot['code'], slot['table'] = 'Authored slot %d' % k, 'Z%d' % k, bytes([k + 1]) * 1215
        # Deliberately unrelated four views; a wrong selection/derived fallback is visible.
        for j, key in enumerate(('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')):
            width, height, stride = (70, 35, 80) if j < 2 else (58, 30, 64)
            raw = bytearray(height * stride * 2)
            for y in range(height):
                for x in range(width):
                    struct.pack_into('<H', raw, (y * stride + x) * 2,
                                     ((k + 1) << 12) | ((j + 1) << 8) | ((x + y) % 16 << 4) | 15)
            slot[key] = bytes(raw)
    return build(slots, format_version=7)


def test_validate_both_fixed_formats_and_strict_eof(core):
    for good in (V6, V7, custom_v7()):
        assert core.lib.sync_validate(good, len(good)) == 0
    for bad in (b'', V6[:-1], V6 + b'\0', V7[:-1], V7 + b'\0', V7[:83802]):
        assert core.lib.sync_validate(bad, len(bad)) < 0


@pytest.mark.parametrize('group', [0, 1])
def test_v7_exact_all24_images_and_tail_reuse_across_format_switches(core, group):
    path = '/usr/share/app/image_0%d_32_IPSX.uxc' % group
    source = image_fixture(group)
    unrelated = bank(source)[0]
    original_size = len(source)
    allocated_size = None
    for data in (V6, V7, custom_v7(), V6, V7):
        assert core.lib.sync_validate(data, len(data)) == 0
        target = core.transform(path, source, data)
        actual = bank(target)
        assert actual[0] == unrelated
        expected = icon_expectations(data, group)
        assert set(actual) == {0, *expected.keys()}
        for i, payload in expected.items():
            assert actual[i]['payload'] == payload
        assert target[-16:-8] == b'A7CBANK2'
        assert struct.unpack_from('<II', target, len(target) - 8) == (original_size, group)
        if allocated_size is None:
            allocated_size = len(target)
        assert len(target) == allocated_size
        assert core.transform(path, target, data) == target
        source = target


def test_v7_name_and_cp_updates_preserve_other_data_and_names_tail(core):
    source = string_fixture()
    expected_size = len(source) + 232
    original_zero = names(source)[0]
    for data in (V6, custom_v7(), V7, V6):
        result = core.transform('/usr/share/app/string_test_horizontal.uxc', source, data)
        parsed = names(result)
        assert parsed[0] == original_zero
        assert [parsed[2860 + k].decode() for k in range(6)] == A7CR6.parse(data).long_names
        assert len(result) == expected_size and result[-16:-8] == b'A7CNAME2'
        assert core.transform('/usr/share/app/string_test_horizontal.uxc', result, data) == result
        source = result
    cp = bytearray(b'\xa5' * (0x8020 + 7290 + 100))
    cp[0x8000:0x8008] = b'A7L6' + struct.pack('<I', 0x10006)
    for data in (V7, custom_v7()):
        result = core.transform('/cp/cpapp-b.bin', bytes(cp), data)
        assert result[:0x8008] == cp[:0x8008] and result[0x8020 + 7290:] == cp[0x8020 + 7290:]
        assert result[0x8020:0x8020 + 7290] == data[64:7354]


def repair_icons(data):
    struct.pack_into('<I', data, len(data) - 4, zlib.crc32(data[7750:-4]) & 0xffffffff)


@pytest.mark.parametrize('record', range(24))
@pytest.mark.parametrize('field', [0, 4, 12, 16, 20])
def test_v7_all_directory_fields_rejected_with_valid_section_crc(core, record, field):
    data = bytearray(V7)
    at = 7766 + record * 28 + field
    data[at] ^= 1
    repair_icons(data)
    assert core.lib.sync_validate(bytes(data), len(data)) == -19


@pytest.mark.parametrize('record', range(24))
def test_v7_every_payload_checks_crc_and_decoder(core, record):
    icon = A7CR6.parse(V7).icons[record]
    data = bytearray(V7)
    at = icon['payload_offset']
    data[at] = 0
    # First prove the payload CRC is checked, with section checksum repaired.
    repair_icons(data)
    assert core.lib.sync_validate(bytes(data), len(data)) == -20
    # Then repair both checksums: malformed F0 still must fail.
    struct.pack_into('<I', data, 7766 + 28 * record + 8,
                     zlib.crc32(data[at:at + len(icon['payload'])]) & 0xffffffff)
    repair_icons(data)
    assert core.lib.sync_validate(bytes(data), len(data)) == -20


@pytest.mark.parametrize('field,value', [(8, 6), (12, 7), (16, 1216), (20, 83802),
    (28, 1), (7754, 2), (7758, 12), (7762, 4324)])
def test_v7_header_rules_even_after_crc_repair(core, field, value):
    data = bytearray(V7)
    struct.pack_into('<I', data, field, value)
    struct.pack_into('<I', data, 24, zlib.crc32(data[:24]) & 0xffffffff)
    repair_icons(data)
    assert core.lib.sync_validate(bytes(data), len(data)) < 0


@pytest.mark.parametrize('group', [0, 1])
def test_v7_insufficient_capacity_and_corrupt_reusable_tail_do_not_write(core, group):
    source = image_fixture(group)
    buffer = ctypes.create_string_buffer(source)
    assert core.lib.sync_bank(buffer, len(source), len(source), V7, group) < 0
    assert buffer.raw[:len(source)] == source
    transformed = core.transform('/usr/share/app/image_%d.uxc' % group, source, V7)
    corrupt = bytearray(transformed)
    struct.pack_into('<I', corrupt, len(corrupt) - 8, len(source) + 4)
    buffer = ctypes.create_string_buffer(bytes(corrupt))
    assert core.lib.sync_bank(buffer, len(corrupt), len(corrupt), V7, group) < 0
    assert buffer.raw[:len(corrupt)] == corrupt
