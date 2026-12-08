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
