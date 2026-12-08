"""Reconstruct the supplied rc1 report, then exercise the shared transaction code.

The input is reconstructed from the four reported byte changes and checked
against the reported complete-image digest. It is not an original device dump.
Camera transfers, firmware-validator output and fresh sessions are simulated;
no test here proves a physical restart, update or complete firmware recovery.
"""
from pathlib import Path
import hashlib
import json
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
from engine import device as D
from engine import updater_image as U
from test_device import SizedBootFileCamera

ASSETS = ROOT / "assets"
REPORT = json.loads((Path(__file__).parent / "fixtures/windows-rc1-field-report.json").read_text(encoding="utf-8"))
# Keep these independently stated positions: the report does not authorize
# date, creation-fraction or arbitrary directory-entry bytes to be ignored.
LOW_TIME_BYTES = (0x82ae, 0x82b6, 0x82ee, 0x82f6)


@pytest.fixture(scope="module")
def field_images():
    factory = (ASSETS / "nflasha1.factory.bin").read_bytes()
    pin = (ASSETS / "nflasha1.pin.bin").read_bytes()
    assert len(factory) == len(pin) == REPORT["partition_bytes"]
    assert hashlib.sha256(factory).hexdigest() == REPORT["factory_reference_sha256"]
    assert hashlib.sha256(pin).hexdigest() == REPORT["pin_reference_sha256"]
    changes = REPORT["changes"]
    assert tuple(int(row["offset"], 16) for row in changes) == LOW_TIME_BYTES
    observed_factory = bytearray(factory)
    observed_pin = bytearray(pin)
    for row in changes:
        at = int(row["offset"], 16)
        assert row["before"] == "45" and row["after"] == "52"
        assert observed_factory[at:at + 2] == observed_pin[at:at + 2] == b"\x45\x00"
        observed_factory[at] = observed_pin[at] = 0x52
    observed_factory, observed_pin = bytes(observed_factory), bytes(observed_pin)
    assert hashlib.sha256(observed_factory).hexdigest() == REPORT["reported_factory_sha256"]
    assert hashlib.sha256(observed_pin).hexdigest() == REPORT["preserved_time_pin_sha256"]
    return {"factory_reference": factory, "pin_reference": pin,
            "reported_factory": observed_factory, "preserved_pin": observed_pin}


def firmware_metadata():
    # Test input at the transaction API boundary; DAT validation is separate.
    return dict(ok=True, kind="research", model="ILCE-7CR", version="2.30",
                sha256="c" * 64, signature_valid=True, checksums_valid=True)


def assert_backups(job, raw):
    assert len(raw) == 25_100_288
    for filename in ("updater-before.bin", "updater-before-copy.bin"):
        assert (job / filename).read_bytes() == raw
    state = json.loads((job / "transaction.json").read_text(encoding="utf-8"))
    assert state["backup_verified"] and state["backup_copies"] == 2
    assert state["updater_before_sha256"] == hashlib.sha256(raw).hexdigest()
    assert state["updater_before_identity"]["raw_sha256"] == state["updater_before_sha256"]
    assert not state["camera_io"] and not state["hardware_acceptance"]
    assert not state["updater_boot_verified"] and not state["factory_restored"]
    return state


def test_reported_four_byte_changes_reconstruct_the_exact_report_digest(field_images):
    reference, observed = field_images["factory_reference"], field_images["reported_factory"]
    assert tuple(i for i, (left, right) in enumerate(zip(reference, observed)) if left != right) == LOW_TIME_BYTES
    result = U.identify(observed)
    assert result["kind"] == "factory" and result["match"] == "dat2_dat3_fat_times"
    assert result["raw_sha256"] == REPORT["reported_factory_sha256"]
    assert result["canonical_sha256"] == REPORT["factory_reference_sha256"]
    assert [row["offset"] for row in result["timestamp_changes"]] == list(LOW_TIME_BYTES)
    assert all(row["reference"] == "45" and row["observed"] == "52"
               for row in result["timestamp_changes"])


def test_reported_146_window_plan_and_preserved_145_window_plan_have_exactly_one_fat_difference(field_images):
    source, pin = field_images["reported_factory"], field_images["pin_reference"]
    preserved = U.target_preserving_times(source, pin)
    assert preserved == field_images["preserved_pin"]
    reported_plan, current_plan = D.write_plan(source, pin), D.write_plan(source, preserved)
    for rows, key, target in ((reported_plan, "reported_canonical_target_plan", pin),
                              (current_plan, "preserved_time_target_plan", preserved)):
        assert {"windows": len(rows), "bytes": sum(len(old) for _, old, _ in rows)} == REPORT[key]
        assert (rows[-1][0], len(rows[-1][1])) == (0xf80000, 4096)
        assert D._checksum_blocks(source) | D._checksum_blocks(target) == {0xf80000}
        rebuilt = bytearray(source)
        for at, before, after in rows:
            assert bytes(rebuilt[at:at + len(before)]) == before
            rebuilt[at:at + len(before)] = after
        assert bytes(rebuilt) == target
    assert [(at, len(old)) for at, old, _ in reported_plan
            if (at, len(old)) not in {(pos, len(before)) for pos, before, _ in current_plan}] == [(0x8000, 4096)]
    assert [row for row in reported_plan if row[0] != 0x8000] == current_plan
    assert field_images["factory_reference"][:0x14200] == pin[:0x14200]


def test_reported_empty_procfs_and_factory_variant_complete_readonly_backup(field_images, tmp_path):
    source = field_images["reported_factory"]
    camera = SizedBootFileCamera(source)
    job = tmp_path / "report-backup"
    result = D.operate("backup", job, ASSETS, backend_factory=camera)
    assert result["ok"] and result["phase"] == "READBACK_COMPLETE"
    assert result["updater_kind"] == "factory" and result["updater_known"]
    assert result["source_boot_id"] is None and result["source_boot_id_reason"] == "empty"
    assert result["source_boot_id_status"] == "unavailable"
    assert camera.boot_calls == [15, 17] and camera.packet_type == 0x40
    assert (D.BOOT, True) in camera.file_reads
    assert camera.writes == camera.version_writes == [] and not result["write_attempted"]
    assert_backups(job, source)


class CapturedWriteCamera(SizedBootFileCamera):
    def __init__(self, original):
        super().__init__(original)
        self.worker_requests = []

    def write_window(self, offset, before, after, original_sha, first):
        self.worker_requests.append({"offset": offset, "bytes": len(before),
                                     "original_sha256": original_sha.hex(), "first": first})
        return super().write_window(offset, before, after, original_sha, first)


def test_reported_factory_installs_pin_using_raw_source_and_preserved_target(field_images, tmp_path):
    source, expected = field_images["reported_factory"], field_images["preserved_pin"]
    camera = CapturedWriteCamera(source)
    job = tmp_path / "report-pin"
    result = D.operate("pin", job, ASSETS, authorize="pin", firmware=firmware_metadata(), backend_factory=camera)
    assert result["ok"] and result["phase"] == "AWAITING_COLD_RESTART"
    assert result["changed_windows"] == 145 and result["updater_write_bytes"] == 9_351_168
    assert result["target_sha256"] == result["updater_after_sha256"] == REPORT["preserved_time_pin_sha256"]
    assert result["target_identity"]["canonical_sha256"] == result["updater_after_identity"]["canonical_sha256"] == REPORT["pin_reference_sha256"]
    assert result["updater_after_identity"]["match"] == "dat2_dat3_fat_times"
    assert camera.data == (job / "updater-after.bin").read_bytes() == expected
    assert camera.writes[-1] == (0xf80000, 4096) and not any(at == 0x8000 for at, _ in camera.writes)
    assert len(camera.worker_requests) == 145
    assert all(row["original_sha256"] == REPORT["reported_factory_sha256"] for row in camera.worker_requests)
    assert [row["first"] for row in camera.worker_requests] == [True] + [False] * 144
    assert camera.version_writes == [] and result["reload_required"]
    assert_backups(job, source)


@pytest.mark.parametrize("image_key,match", [("preserved_pin", "dat2_dat3_fat_times"),
                                              ("pin_reference", "exact_sha256")])
def test_fresh_readback_accepts_preserved_and_reported_canonical_pin_without_claiming_restart(field_images, tmp_path, image_key, match):
    # Fresh backend/session simulates a later invocation; no actual power cycle.
    source = field_images[image_key]
    camera = SizedBootFileCamera(source)
    camera.dat4 = b"\x01\x02"
    job = tmp_path / "new-session"
    result = D.operate("verify-device", job, ASSETS, backend_factory=camera)
    assert result["ok"] and result["phase"] == "READBACK_COMPLETE"
    assert result["version"] == "2.01" and result["updater_kind"] == "pin"
    assert result["updater_before_identity"]["match"] == match
    assert result["updater_before_identity"]["canonical_sha256"] == REPORT["pin_reference_sha256"]
    assert camera.writes == camera.version_writes == []
    assert_backups(job, source)


@pytest.mark.parametrize("image_key,target_key", [("preserved_pin", "reported_factory"),
                                                  ("pin_reference", "factory_reference")])
def test_updater_only_restore_at_230_preserves_source_time_and_does_not_claim_full_recovery(field_images, tmp_path, image_key, target_key):
    source, expected = field_images[image_key], field_images[target_key]
    camera = CapturedWriteCamera(source)
    camera.dat4 = b"\x30\x02"
    job = tmp_path / "report-restore"
    result = D.operate("restore-updater", job, ASSETS, authorize="restore-updater", backend_factory=camera)
    assert result["ok"] and result["phase"] == "AWAITING_COLD_RESTART"
    assert result["updater_kind"] == "factory" and result["original_updater_restored"]
    assert result["version"] == "2.30" and camera.dat4 == b"\x30\x02"
    assert camera.data == (job / "updater-after.bin").read_bytes() == expected
    assert result["target_sha256"] == result["updater_after_sha256"] == hashlib.sha256(expected).hexdigest()
    assert result["updater_after_identity"]["canonical_sha256"] == REPORT["factory_reference_sha256"]
    assert camera.writes[-1] == (0xf80000, 4096) and len(camera.writes) == 145
    assert all(row["original_sha256"] == hashlib.sha256(source).hexdigest() for row in camera.worker_requests)
    assert camera.version_writes == []
    assert_backups(job, source)


@pytest.mark.parametrize("action", ["pin", "repair-pin"])
def test_reported_upgrade_to_230_does_not_allow_reinstalling_a_201_only_updater(field_images, tmp_path, action):
    source = field_images["pin_reference"]
    camera = SizedBootFileCamera(source)
    camera.dat4 = b"\x30\x02"
    job = tmp_path / "unsupported-reinstall"
    result = D.operate(action, job, ASSETS, authorize=action,
                       firmware=firmware_metadata() if action == "pin" else None, backend_factory=camera)
    assert not result["ok"] and result["phase"] == "NEEDS_REVIEW_NO_REPLAY"
    assert result["updater_kind"] == "pin" and not result["write_attempted"]
    assert camera.writes == camera.version_writes == []
    assert_backups(job, source)


@pytest.mark.parametrize("offset", [base + relative for base in (0x82a0, 0x82e0)
                                    for relative in (13, 16, 17, 18, 19, 24, 25)])
def test_report_does_not_authorize_broader_creation_fraction_and_date_masking(field_images, offset):
    altered = bytearray(field_images["reported_factory"])
    altered[offset] ^= 1
    assert U.identify(bytes(altered))["kind"] == "unknown"


class ReportTimeDriftCamera(SizedBootFileCamera):
    def __init__(self, original, when):
        super().__init__(original)
        self.when = when

    def read_partition(self):
        raw = super().read_partition()
        if ((self.when == "before_write" and self.reads == 2)
                or (self.when == "after_write" and self.writes)):
            changed = bytearray(raw)
            changed[0x82ae] = 0x53  # Another valid FAT time is still a raw change.
            return bytes(changed)
        return raw


@pytest.mark.parametrize("when", ["before_write", "after_write"])
def test_reported_variant_still_requires_exact_prewrite_and_final_readback(field_images, tmp_path, when):
    source = field_images["reported_factory"]
    camera = ReportTimeDriftCamera(source, when)
    job = tmp_path / "raw-time-drift"
    result = D.operate("pin", job, ASSETS, authorize="pin", firmware=firmware_metadata(), backend_factory=camera)
    assert not result["ok"] and result["phase"] == "NEEDS_REVIEW_NO_REPLAY"
    assert camera.version_writes == []
    if when == "before_write":
        assert camera.writes == [] and not result["write_attempted"]
    else:
        assert len(camera.writes) == 145 and result["write_outcome"] == "unknown" and not camera.healthy
        assert not (job / "updater-after.bin").exists()
    assert_backups(job, source)
