"""Independent diagnostic byte vectors and local-only command-line checks."""
import hashlib
import json
from pathlib import Path
import stat
import struct
import subprocess
import sys
from types import SimpleNamespace
import zlib

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut import diagnostics as d
from scripts.inspect_sd_sync_result import inspect as inspect_legacy

BIN = ROOT / "research/sd-lut/2.50/sd/A7CR6.BIN"
OLD_BIN = ROOT / "research/sd-lut/2.47/sd/A7CR6.BIN"
CLI = ROOT / "scripts/inspect_sd_diagnostics.py"


def record(raw_bin=None):
    """Build a vector from documented offsets, without a production encoder."""
    raw_bin = BIN.read_bytes() if raw_bin is None else raw_bin
    out = bytearray(256)
    out[:8] = b"A7CSDG01"
    struct.pack_into("<4I", out, 8, 1, 256, 0x251, 7)
    struct.pack_into("<5i", out, 24, 0, 0, 0, 0x7fffffff, 0x7fffffff)
    struct.pack_into("<3I", out, 44, 0xffffffff, 0xffffffff, 0)
    struct.pack_into("<4I", out, 56, struct.unpack_from("<I", raw_bin, 8)[0],
                     len(raw_bin), zlib.crc32(raw_bin), ord("A"))
    struct.pack_into("<2Q", out, 112, 0xc11, 0xc11)
    stages = [0] * 5 + [0x7fffffff] * 12 + [0]
    struct.pack_into("<18i", out, 128, *stages)
    struct.pack_into("<I3i", out, 200, 0, 0, 0x7fffffff, 0x7fffffff)
    return patched(out)


def patched(original, *changes):
    out = bytearray(original)
    for offset, fmt, value in changes:
        struct.pack_into("<" + fmt, out, offset, value)
    struct.pack_into("<I", out, 252, zlib.crc32(out[:252]))
    return bytes(out)


def failed_record():
    return patched(record(), (24, "i", -148), (28, "i", -148),
                   (36, "i", 0), (40, "i", 0), (44, "I", 11), (48, "I", 70),
                   (52, "I", 71), (128 + 11 * 4, "i", -148),
                   (128 + 15 * 4, "i", 0), (128 + 16 * 4, "i", 0))


def cli(path, *extra):
    return subprocess.run([sys.executable, "-I", str(CLI), str(path), *map(str, extra)],
                          capture_output=True, text=True, timeout=30)


def test_exact_success_vector_stage_mapping_and_evidence_limits():
    data = record()
    result = d.parse(data)
    assert result["ok"] and result["record_valid"] and result["transaction_ok"]
    assert result["record_sha256"] == hashlib.sha256(data).hexdigest()
    assert result["firmware_version"] == "2.51"
    assert result["first_failure"] is None and result["failure_target"] == 0xffffffff
    assert result["changed_targets"] == 0 and result["targets"] == 71
    assert result["bin"]["format_version"] == 7 and result["bin"]["size"] == 136026
    assert result["stages"][0] == {"id": 0, "name": "allocation", "result": 0, "state": "passed"}
    assert result["stages"][5]["state"] == "not_reached"
    assert result["stages"][17]["name"] == "finished"
    assert len(result["stages"]) == 18
    assert result["sink"] == "sd" and not result["sd_io"]["write_result_recorded"]
    assert result["camera_io"] is False
    assert "earlier boot" in result["evidence_limits"]["freshness"]
    assert "journal" in result["evidence_limits"]["recovery"]
    assert "CRC32" in result["evidence_limits"]["identity"]
    assert "capture" in result["evidence_limits"]["hardware"]


def test_primary_failure_survives_successful_rollback_and_mount_restore():
    result = d.parse(failed_record())
    assert result["record_valid"] and not result["transaction_ok"]
    assert result["final_status"] == result["primary_status"] == -148
    assert result["rollback_status"] == result["restore_mount_status"] == 0
    assert result["first_failure"] == {
        "stage_id": 11, "stage": "commit_files", "result": -148,
        "target": {"index": 70, "kind": "cp", "path": "/cp/cpapp-b.bin"},
    }


def test_three_distinct_failure_causes_are_preserved():
    data = patched(failed_record(), (24, "i", -184), (36, "i", -170), (40, "i", -182),
                   (128 + 15 * 4, "i", -170), (128 + 16 * 4, "i", -182),
                   (120, "Q", 0xffffffffffffffff))
    result = d.parse(data)
    assert [result[key] for key in ("final_status", "primary_status", "rollback_status", "restore_mount_status")] == [-184, -148, -170, -182]
    assert result["first_failure"]["stage"] == "commit_files"
    assert result["mount"]["final_flags"] is None


@pytest.mark.parametrize("index,kind", [(0, "language"), (67, "language"), (68, "image_bank"), (69, "image_bank"), (70, "cp")])
def test_target_mapping_boundaries(index, kind):
    result = d.parse(patched(failed_record(), (48, "I", index)))
    assert result["first_failure"]["target"]["index"] == index
    assert result["first_failure"]["target"]["kind"] == kind
    if index in (68, 69):
        assert result["first_failure"]["target"]["path"].endswith(f"image_0{index-68}_32_IPSX.uxc")


def test_non_target_failure_and_unknown_early_fields():
    data = patched(record(), (20, "I", 4), (24, "i", -160), (28, "i", -160),
                   (32, "i", 0x7fffffff), (44, "I", 0), (56, "I", 0),
                   (60, "I", 0), (64, "I", 0), (112, "Q", 0xffffffffffffffff),
                   (120, "Q", 0xffffffffffffffff), (128, "i", -160))
    result = d.parse(data)
    assert result["first_failure"]["stage"] == "allocation"
    assert result["first_failure"]["target"] is None
    assert not result["bin"]["validated"] and not result["mount"]["known"]
    assert not result["capacity"]["available"]


def test_unfinished_state_does_not_claim_transaction_success():
    data = patched(record(), (20, "I", 3), (128 + 17 * 4, "i", 0x7fffffff),
                   (128 + 10 * 4, "i", 0x7ffffffe), (36, "i", 0x7ffffffe))
    result = d.parse(data)
    assert result["record_valid"] and not result["transaction_ok"]
    assert result["stages"][10]["state"] == "in_progress"


def test_capacity_counters_keep_full_unsigned_64_bit_precision():
    counts = [1024, (1 << 63) + 21, (1 << 32) + 19, (1 << 63) + 11, (1 << 32) + 7]
    result = d.parse(patched(record(), *[(72 + 8*i, "Q", value) for i, value in enumerate(counts)]))
    assert result["capacity"] == dict(zip(
        ("available", "block_size", "free_blocks", "required_blocks", "free_inodes", "required_inodes"), [True, *counts]))


@pytest.mark.parametrize("value", [512, 1024, 4096, 65536])
def test_supported_capacity_block_sizes(value):
    assert d.parse(patched(record(), (72, "Q", value)))["capacity"]["block_size"] == value


@pytest.mark.parametrize("size", [0, 8, 32, 128, 255, 257, 512])
def test_exact_record_length_required(size):
    with pytest.raises(d.DiagnosticError, match="exactly 256"):
        d.parse((record() + bytes(256))[:size])


@pytest.mark.parametrize("offset", [0, 24, 56, 72, 128, 204, 252, 255])
def test_byte_corruption_detected(offset):
    data = bytearray(record()); data[offset] ^= 1
    with pytest.raises(d.DiagnosticError):
        d.parse(data)


@pytest.mark.parametrize("offset,fmt,value", [
    (8, "I", 2), (12, "I", 255), (16, "I", 0x250), (20, "I", 8),
    (24, "i", 1), (24, "i", 0x7fffffff), (28, "i", 1),
    (32, "i", 1), (36, "i", 1), (40, "i", 1),
    (44, "I", 18), (48, "I", 71), (48, "I", 0), (52, "I", 72),
    (56, "I", 8), (60, "I", 83802), (68, "I", 64), (68, "I", 91), (68, "I", 0x141),
    (72, "Q", 511), (72, "Q", 513), (72, "Q", 131072), (80, "Q", 1),
    (112, "Q", 0xffffffffffffffff), (128, "i", 1), (128, "i", 0x7ffffffd),
    (128 + 17*4, "i", 0x7fffffff), (200, "I", 2),
    (204, "i", -1), (208, "i", 0), (212, "i", 0),
    (216, "B", 1), (251, "B", 1),
])
def test_schema_violations_rejected_even_with_repaired_crc(offset, fmt, value):
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(record(), (offset, fmt, value)))


def test_cross_field_consistency_checks():
    for changes in (
        [(20, "I", 6)],                       # BIN flag cleared but nonzero BIN metadata
        [(20, "I", 5)],                       # mount unknown but real mount flags supplied
        [(20, "I", 3)],                       # no finished flag, but finished stage passed
        [(44, "I", 4)],                       # points to a passed stage
    ):
        with pytest.raises(d.DiagnosticError):
            d.parse(patched(record(), *changes))


@pytest.mark.parametrize("sdk_result", [0, 1, 1234, -1, -201, -2147483648])
def test_tmp_snapshot_preserves_sdk_status_sign_without_changing_transaction(sdk_result):
    result = d.parse(patched(record(), (200, "I", 1), (204, "i", 0),
                             (208, "i", sdk_result), (212, "i", 0)))
    assert result["sink"] == "tmp" and result["transaction_ok"]
    assert result["sd_io"]["write_result"] == sdk_result
    assert result["sd_io"]["write_result_recorded"]
    assert result["sd_io"]["close_result_recorded"]


def test_tmp_snapshot_preserves_failed_open_and_unattempted_write():
    result = d.parse(patched(record(), (200, "I", 1), (204, "i", -201)))
    assert result["sd_io"]["open_result"] == -201
    assert result["sd_io"]["write_result"] == 0x7fffffff
    assert not result["sd_io"]["write_result_recorded"]


@pytest.mark.parametrize("bin_path", [BIN, OLD_BIN])
def test_local_bin_comparison_is_strict_and_reports_independent_sha(tmp_path, bin_path):
    raw = bin_path.read_bytes(); path = tmp_path / "A7CRSYN.LOG"
    path.write_bytes(record(raw))
    report = d.inspect(path, bin_path=bin_path)
    comparison = report["bin_comparison"]
    assert comparison["matches"] and all(comparison["checks"].values())
    assert comparison["local_sha256"] == hashlib.sha256(raw).hexdigest()
    assert "no BIN SHA256" in comparison["identity_note"]
    assert report["camera_io"] is False


def test_valid_lut_change_detected_by_whole_bin_crc(tmp_path):
    original = BIN.read_bytes(); changed = bytearray(original); changed[64] ^= 1
    log = tmp_path / "A7CRSYN.LOG"; log.write_bytes(record(original))
    target = tmp_path / "changed.bin"; target.write_bytes(changed)
    result = d.inspect(log, bin_path=target)
    assert result["record_valid"] and result["transaction_ok"]
    assert result["bin_comparison"]["checks"] == {"format_version": True, "size": True, "whole_crc32": False}
    assert not result["bin_comparison"]["matches"]
    command = cli(log, "--bin", target)
    assert command.returncode == 1
    assert json.loads(command.stdout)["record_valid"]


def test_unvalidated_record_cannot_match_a_local_bin(tmp_path):
    log = tmp_path / "log"
    log.write_bytes(patched(record(), (20, "I", 6), (56, "I", 0), (60, "I", 0), (64, "I", 0)))
    comparison = d.inspect(log, bin_path=BIN)["bin_comparison"]
    assert not comparison["comparable"] and not comparison["matches"]
    assert not any(comparison["checks"].values())


def test_malformed_local_bin_is_not_accepted_by_size_and_crc_only(tmp_path):
    invalid = bytearray(BIN.read_bytes()); invalid[64] = 0x40
    target = tmp_path / "bad.bin"; target.write_bytes(invalid)
    log = tmp_path / "log"; log.write_bytes(record(invalid))
    with pytest.raises(ValueError, match="signed 7-bit"):
        d.inspect(log, bin_path=target)


def test_reader_rejects_oversized_input_before_reading_or_bin_parsing(tmp_path, monkeypatch):
    path = tmp_path / "oversized"; path.write_bytes(bytes(257))
    monkeypatch.setattr(d.os, "fdopen", lambda *args, **kwargs: pytest.fail("payload must not be read"))
    with pytest.raises(d.DiagnosticError, match="limit"):
        d.inspect(path)


def test_reader_rejects_opened_nonregular_object_before_reading(tmp_path, monkeypatch):
    path = tmp_path / "ordinary-file"; path.write_bytes(record())
    monkeypatch.setattr(d.os, "fstat", lambda fd: SimpleNamespace(st_mode=stat.S_IFCHR, st_size=0))
    monkeypatch.setattr(d.os, "fdopen", lambda *args, **kwargs: pytest.fail("device payload must not be read"))
    with pytest.raises(d.DiagnosticError, match="regular file"):
        d.inspect(path)


def test_local_bin_is_bounded_before_parsing(tmp_path):
    log = tmp_path / "log"; log.write_bytes(record())
    oversized = tmp_path / "large.bin"; oversized.write_bytes(bytes(136027))
    with pytest.raises(d.DiagnosticError, match="136026-byte limit"):
        d.inspect(log, bin_path=oversized)


def test_cli_success_and_failure_records_are_both_readable(tmp_path):
    path = tmp_path / "diagnostic with spaces.log"
    for data, transaction_ok in ((record(), True), (failed_record(), False)):
        path.write_bytes(data)
        command = cli(path, "--bin", BIN)
        result = json.loads(command.stdout)
        assert command.returncode == 0 and command.stderr == ""
        assert result["record_valid"] and result["transaction_ok"] is transaction_ok
        assert result["bin_comparison"]["matches"]
        assert path.read_bytes() == data


def test_cli_bad_record_and_missing_file_fail_without_traceback(tmp_path):
    path = tmp_path / "bad.log"; path.write_bytes(b"bad")
    for candidate in (path, tmp_path / "missing.log"):
        command = cli(candidate)
        assert command.returncode == 1 and command.stderr == ""
        assert json.loads(command.stdout)["ok"] is False


def test_legacy_32_byte_reader_and_contract_remain_unchanged(tmp_path):
    data = bytearray(32); data[:8] = b"A7CSYN02"
    struct.pack_into("<IiIII", data, 8, 2, -148, 70, 71, 0)
    struct.pack_into("<I", data, 28, zlib.crc32(data[:28]))
    path = tmp_path / "a7cr.sync2.result"; path.write_bytes(data)
    assert inspect_legacy(path) == {
        "ok": False, "status": -148, "changed": 70, "targets": 71,
        "meaning": "Synchronization stopped; preserve files and journal for diagnosis",
        "camera_io": False, "ui_and_capture_acceptance": "not established by this record",
    }
    command = cli(path)
    assert command.returncode == 1
    assert "inspect_sd_sync_result.py" in json.loads(command.stdout)["message"]
