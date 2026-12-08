"""Offline format regressions; mutations do not access camera or SD media."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut import a7cr6 as f
from scripts.inspect_sd_lut import inspect, RELEASE_SHA256

BIN = ROOT / 'research/sd-lut/2.47/sd/A7CR6.BIN'


def crc(data, start, end):
    struct.pack_into('<I', data, end, zlib.crc32(data[start:end]) & 0xffffffff)


def test_companion_roundtrip_and_slot_order():
    report = inspect(BIN, require_release=True)
    assert report['sha256'] == RELEASE_SHA256
    assert report['literal_reencoding_identical'] is True
    assert [s['code'] for s in report['slots']] == ['X1D', '5207', 'TEL', 'M9', 'NC', 'RN']


@pytest.mark.parametrize('offset', [0, 8, 12, 16, 20, 24, 28, f.A7NM_OFF, f.A7NM_CRC_OFF,
                                   f.A7IC_OFF, f.A7IC_DIR_OFF, f.DATA_OFF, f.A7IC_CRC_OFF])
def test_corrupted_regions_rejected(offset):
    data = bytearray(BIN.read_bytes()); data[offset] ^= 1
    with pytest.raises(f.FormatError):
        f.A7CR6.parse(data)


@pytest.mark.parametrize('size', [0, 64, 83801, 83803])
def test_truncated_or_extended_files_rejected(size):
    data = BIN.read_bytes()
    with pytest.raises(f.FormatError):
        f.A7CR6.parse((data + b'\0')[:size])


def test_invalid_coefficient_rejected_without_lut_crc():
    data = bytearray(BIN.read_bytes()); data[64] = 0x40
    with pytest.raises(f.FormatError, match='signed 7-bit'):
        f.A7CR6.parse(data)


def test_valid_table_change_needs_whole_file_digest(tmp_path):
    data = bytearray(BIN.read_bytes()); data[64] ^= 1
    f.A7CR6.parse(data)  # CRC fields do not cover this payload.
    target = tmp_path / 'changed.bin'; target.write_bytes(data)
    assert inspect(target)['matches_published_247_companion'] is False
    with pytest.raises(f.FormatError, match='differs'):
        inspect(target, require_release=True)


@pytest.mark.parametrize('bad', [b'X\0', b'abc\0', b'ABCDE\0', b'X1D\0x', b'\xff\0'])
def test_bad_codes_rejected_even_with_correct_crc(bad):
    data = bytearray(BIN.read_bytes()); at = f.A7NM_OFF + 8 + 6*32
    data[at:at+32] = bad + bytes(32-len(bad)); crc(data, f.A7NM_OFF, f.A7NM_CRC_OFF)
    with pytest.raises(f.FormatError):
        f.A7CR6.parse(data)


def test_icon_code_mismatch_with_valid_crc_rejected():
    data = bytearray(BIN.read_bytes()); at = f.A7IC_DIR_OFF + 20
    data[at:at+8] = b'M9\0\0\0\0\0\0'; crc(data, f.A7IC_OFF, f.A7IC_CRC_OFF)
    with pytest.raises(f.FormatError, match='does not match'):
        f.A7CR6.parse(data)


def test_malformed_codec_rejected_after_crc_repair():
    data = bytearray(BIN.read_bytes()); data[f.DATA_OFF] = 0
    struct.pack_into('<I', data, f.A7IC_DIR_OFF+8,
                     zlib.crc32(data[f.DATA_OFF:f.DATA_OFF+f.PAYLOAD_BYTES]) & 0xffffffff)
    crc(data, f.A7IC_OFF, f.A7IC_CRC_OFF)
    with pytest.raises(f.FormatError, match='page header'):
        f.A7CR6.parse(data)


def test_cli_json_and_failure_status(tmp_path):
    import json
    result = subprocess.run([sys.executable, str(ROOT/'scripts/inspect_sd_lut.py'), str(BIN), '--release'],
                            capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)['ok'] is True
    bad = tmp_path/'bad.bin'; bad.write_bytes(b'bad')
    result = subprocess.run([sys.executable, str(ROOT/'scripts/inspect_sd_lut.py'), str(bad)],
                            capture_output=True, text=True)
    assert result.returncode == 1 and json.loads(result.stdout)['ok'] is False


def test_reconstruction_rejects_wrong_base_and_existing_output(tmp_path):
    from scripts.reconstruct_firmware_247 import reconstruct
    base = tmp_path/'wrong.dat'; base.write_bytes(b'wrong')
    out = tmp_path/'new.dat'
    with pytest.raises(ValueError, match='Wrong 2.30'):
        reconstruct(base, out)
    assert not out.exists()
    out.write_bytes(b'keep')
    with pytest.raises(ValueError, match='new file'):
        reconstruct(base, out)
    assert out.read_bytes() == b'keep'

BIN_V7 = ROOT / 'research/sd-lut/2.49/sd/A7CR6.BIN'


def test_v7_roundtrip_all_four_views_and_release_identity():
    doc = f.A7CR6.load(BIN_V7)
    report = inspect(BIN_V7, require_release=True)
    assert doc.format_version == report['format_version'] == 7
    assert len(doc.icons) == report['physical_icon_count'] == 24
    assert report['sha256'] == '56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3'
    assert report['matches_published_249_companion']
    assert f.build(doc.to_slots(), format_version=7) == BIN_V7.read_bytes()
    old = f.A7CR6.load(BIN)
    assert doc.long_names == old.long_names and doc.short_codes == old.short_codes
    assert [t[0] for t in doc.tables] == [t[0] for t in old.tables]
    for slot in range(1, 7):
        for view in f.VIEWS:
            icon = doc.icon_for(slot, view)
            assert icon['slot'] == slot and icon['view'] == view
            assert icon['image_bank'] == int(view == 'portrait')
            assert icon['selected'] == (view == 'selected')
            assert icon['derived'] is False
            if view in ('normal', 'selected'):
                assert icon['payload'] == old.icon_for(slot, view)['payload']
            else:
                assert icon['payload'] != old.icon_for(slot, view)['payload']
                assert len(icon['raw']) == 3840


def test_v6_api_and_explicit_promotion_preserve_old_default():
    doc = f.A7CR6.load(BIN)
    assert doc.format_version == 6 and len(doc.icons) == 12
    assert f.build(doc.to_slots()) == doc.raw
    for slot in range(1, 7):
        old = doc.slot_view(slot)
        assert old['icon_unselected'] is doc.icons[2 * (slot - 1)]
        assert old['icon_selected'] is doc.icons[2 * (slot - 1) + 1]
        assert doc.icon_for(slot, 'compact')['derived']
    promoted = f.A7CR6.parse(f.build(doc.to_slots(), format_version=7))
    for slot in range(1, 7):
        for view in f.VIEWS:
            assert promoted.icon_for(slot, view)['raw'] == doc.icon_for(slot, view)['raw']
    blank = [{'name': 'Example', 'code': 'EX', 'table': bytes(1215)} for _ in range(6)]
    assert all(not any(i['raw']) for i in f.A7CR6.parse(f.build(blank)).icons)
    with pytest.raises(f.FormatError, match='requires explicit'):
        f.build(blank, format_version=7)


@pytest.mark.parametrize('delta', [-1, 1, 24, 1000])
def test_v7_strict_eof(delta):
    data = BIN_V7.read_bytes()
    bad = data[:len(data) + delta] if delta < 0 else data + bytes(delta)
    with pytest.raises(f.FormatError):
        f.A7CR6.parse(bad)


@pytest.mark.parametrize('field,value', [(8, 6), (12, 7), (16, 1216), (20, 83802), (28, 1),
                                       (f.A7IC_OFF + 4, 2), (f.A7IC_OFF + 8, 12),
                                       (f.A7IC_OFF + 12, 4324)])
def test_v7_header_layout_rejected_with_repaired_checksums(field, value):
    data = bytearray(BIN_V7.read_bytes())
    struct.pack_into('<I', data, field, value)
    crc(data, 0, 24)
    crc(data, f.A7IC_OFF, len(data) - 4)
    with pytest.raises(f.FormatError):
        f.A7CR6.parse(data)


@pytest.mark.parametrize('record,field,value', [(0, 0, 0x020006c6), (1, 4, 4324),
    (2, 12, 1), (3, 12, 0), (0, 16, 3), (1, 16, 0), (2, 16, 3), (3, 16, 2)])
def test_v7_directory_rejected_even_with_valid_crc(record, field, value):
    data = bytearray(BIN_V7.read_bytes())
    struct.pack_into('<I', data, f.A7IC_DIR_OFF + record * 28 + field, value)
    crc(data, f.A7IC_OFF, len(data) - 4)
    with pytest.raises(f.FormatError):
        f.A7CR6.parse(data)


@pytest.mark.parametrize('record', range(24))
def test_every_v7_view_rejects_code_mismatch(record):
    data = bytearray(BIN_V7.read_bytes())
    at = f.A7IC_DIR_OFF + record * 28 + 20
    data[at:at + 8] = b'BAD\0\0\0\0\0'
    crc(data, f.A7IC_OFF, len(data) - 4)
    with pytest.raises(f.FormatError, match='does not match'):
        f.A7CR6.parse(data)


@pytest.mark.parametrize('record', range(4))
def test_v7_malformed_codec_each_view_rejected_with_repaired_crc(record):
    doc = f.A7CR6.load(BIN_V7)
    icon = doc.icons[record]
    data = bytearray(doc.raw)
    at = icon['payload_offset']
    # Back-reference before any page output, with correct outer checksums.
    data[at + 1:at + 4] = b'\x01\x10\x01'
    struct.pack_into('<I', data, f.A7IC_DIR_OFF + record * 28 + 8,
                     zlib.crc32(data[at:at + len(icon['payload'])]) & 0xffffffff)
    crc(data, f.A7IC_OFF, len(data) - 4)
    with pytest.raises(f.FormatError, match='back-reference'):
        f.A7CR6.parse(data)


@pytest.mark.parametrize('version', [6, 7])
def test_asset_export_build_and_cli_render(tmp_path, version):
    import json
    from tools.sd_lut.cli import export_assets, build_manifest, render_contact
    source = BIN if version == 6 else BIN_V7
    assets = tmp_path / 'assets'
    result = export_assets(source, assets, png=True)
    assert result['raw_asset_count'] == 24
    manifest = json.loads((assets / 'manifest.json').read_text())
    assert manifest['format_version'] == version
    output = tmp_path / 'roundtrip.bin'
    assert build_manifest(assets / 'manifest.json', output)['format_version'] == version
    assert output.read_bytes() == source.read_bytes()
    contact = tmp_path / 'contact.png'
    assert render_contact(source, contact)['rendered_logical_views'] == 24
    assert contact.read_bytes().startswith(b'\x89PNG')
    with pytest.raises((f.FormatError, FileExistsError)):
        build_manifest(assets / 'manifest.json', output)
    assert output.read_bytes() == source.read_bytes()
    # PNG input at exact 4-bit values reconstructs the supplied zero-padded raster.
    for entry in manifest['slots']:
        entry['icons'] = {v: 'slot%d-%s.png' % (entry['slot'], v) for v in f.VIEWS}
    (assets / 'manifest.json').write_text(json.dumps(manifest))
    png_output = tmp_path / 'from-png.bin'
    build_manifest(assets / 'manifest.json', png_output)
    assert png_output.read_bytes() == source.read_bytes()


def test_png_quantization_is_explicit_and_custom_small_view_is_preserved(tmp_path):
    import json
    from PIL import Image
    from tools.sd_lut.cli import export_assets, build_manifest
    assets = tmp_path / 'assets'
    export_assets(BIN_V7, assets, png=True)
    manifest_path = assets / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    manifest['slots'][0]['icons']['compact'] = 'custom.png'
    manifest_path.write_text(json.dumps(manifest))
    image = Image.new('RGBA', (58, 30), (3, 121, 231, 255))
    image.putpixel((11, 9), (255, 0, 0, 255))
    image.save(assets / 'custom.png')
    with pytest.raises(f.FormatError, match='--quantize'):
        build_manifest(manifest_path, tmp_path / 'bad.bin')
    assert not (tmp_path / 'bad.bin').exists()
    output = tmp_path / 'good.bin'
    build_manifest(manifest_path, output, quantize=True)
    icon = f.A7CR6.load(output).icon_for(1, 'compact')
    assert struct.unpack_from('<H', icon['raw'], (9 * 64 + 11) * 2)[0] == 0xf00f
    assert icon['raw'] != f.A7CR6.load(BIN_V7).icon_for(1, 'compact')['raw']
    assert f.A7CR6.load(output).icon_for(1, 'selected')['payload'] == f.A7CR6.load(BIN_V7).icon_for(1, 'selected')['payload']


def test_cli_v7_validation_and_bad_asset_path(tmp_path):
    import json
    from tools.sd_lut.cli import export_assets, build_manifest
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/inspect_sd_lut.py'),
                             'validate', str(BIN_V7), '--release'], capture_output=True, text=True)
    assert result.returncode == 0 and json.loads(result.stdout)['format_version'] == 7
    assets = tmp_path / 'assets'
    export_assets(BIN_V7, assets)
    path = assets / 'manifest.json'
    manifest = json.loads(path.read_text())
    manifest['slots'][0]['table'] = '../outside.bin'
    path.write_text(json.dumps(manifest))
    with pytest.raises(f.FormatError, match='manifest directory'):
        build_manifest(path, tmp_path / 'bad.bin')
    assert not (tmp_path / 'bad.bin').exists()
