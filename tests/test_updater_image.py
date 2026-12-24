"""Exact-image identity with bounded DAT2/DAT3 metadata compatibility; no USB."""
from pathlib import Path
import hashlib
import json
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from engine import device as D
from engine import updater_image as U
from fixture_updater import legacy_image
from test_device import FakeCamera, SizedBootFileCamera

ASSETS = ROOT / "assets"
# Independent directory-field positions, not copied from the policy constant.
TIME_OFFSETS = (0x82ae, 0x82b6, 0x82ee, 0x82f6)
CANONICAL_SHAS = {"factory": D.FACTORY_SHA, "pin": D.PIN_SHA, "legacy-stub": D.LEGACY_SHA}


@pytest.fixture(scope="session")
def images():
    factory = (ASSETS / "nflasha1.factory.bin").read_bytes()
    pin = (ASSETS / "nflasha1.pin.bin").read_bytes()
    return {"factory": factory, "pin": pin, "legacy-stub": legacy_image(pin)}


def times(raw, offsets=TIME_OFFSETS, word=0x20e5):
    changed = bytearray(raw)
    for offset in offsets:
        struct.pack_into("<H", changed, offset, word)
    return bytes(changed)


def research():
    return dict(ok=True, kind="research", model="ILCE-7CR", version="2.30",
                sha256="c" * 64, signature_valid=True, checksums_valid=True)


def official():
    return dict(ok=True, kind="official", model="ILCE-7CR", version="2.01",
                sha256=D.OFFICIAL_DAT_SHA, signature_valid=True, checksums_valid=True)


@pytest.mark.parametrize("kind", CANONICAL_SHAS)
def test_reviewed_images_remain_exact_matches(images, kind):
    result = U.identify(images[kind])
    assert result["kind"] == kind and result["match"] == "exact_sha256"
    assert result["raw_sha256"] == result["canonical_sha256"] == CANONICAL_SHAS[kind]
    assert result["timestamp_changes"] == []


@pytest.mark.parametrize("kind", CANONICAL_SHAS)
@pytest.mark.parametrize("offsets,word,changed_bytes", [
    (TIME_OFFSETS, 0x0046, 4),  # Four low bytes differ, one in each time word.
    ((0x82b6, 0x82f6), 0x1234, 4),  # Two complete write-time words differ.
    (TIME_OFFSETS, 0x20e5, 8),
])
def test_only_four_time_fields_can_normalize_to_a_reviewed_hash(images, kind, offsets, word, changed_bytes):
    raw = times(images[kind], offsets, word)
    result = U.identify(raw)
    assert result["kind"] == kind and result["match"] == "dat2_dat3_fat_times"
    assert result["canonical_sha256"] == CANONICAL_SHAS[kind]
    assert result["raw_sha256"] == hashlib.sha256(raw).hexdigest() != result["canonical_sha256"]
    expected = {offset + index for offset in offsets for index in (0, 1)
                if raw[offset + index] != images[kind][offset + index]}
    assert len(expected) == changed_bytes
    assert {row["offset"] for row in result["timestamp_changes"]} == expected
    for row in result["timestamp_changes"]:
        assert row["reference"] == f"{images[kind][row['offset']]:02x}"
        assert row["observed"] == f"{raw[row['offset']]:02x}"


@pytest.mark.parametrize("offset", TIME_OFFSETS)
@pytest.mark.parametrize("word", [0, 0xbf7d])  # 00:00:00 and 23:59:58.
def test_valid_fat_time_boundaries_are_supported(images, offset, word):
    assert U.classify(times(images["factory"], (offset,), word)) == "factory"


@pytest.mark.parametrize("offset", TIME_OFFSETS)
@pytest.mark.parametrize("word", [24 << 11, 60 << 5, 30])
def test_invalid_hour_minute_and_second_words_remain_unknown(images, offset, word):
    result = U.identify(times(images["factory"], (offset,), word))
    assert result["kind"] == "unknown"
    assert result["rejection_reason"] == "invalid_fat_time"


@pytest.mark.parametrize("offset", [
    11, 0x200, 0x8200, 0x82a0, 0x82ab, 0x82ad, 0x82b0, 0x82b2,
    0x82b4, 0x82b8, 0x82ba, 0x82bc, 0x82ed, 0x82f0, 0x82f2, 0x82f8,
    0x9000, 0x100000, D.SIZE - 1,
])
def test_no_other_header_allocation_date_fractional_time_or_payload_byte_is_ignored(images, offset):
    raw = bytearray(times(images["factory"]))
    raw[offset] ^= 1
    assert U.classify(bytes(raw)) == "unknown"


def test_duplicate_or_relocated_directory_entries_are_not_candidates(images):
    for at in (0x8340, 0x8360):
        raw = bytearray(times(images["factory"]))
        raw[at:at + 32] = raw[0x82a0:0x82c0]
        assert U.identify(bytes(raw))["rejection_reason"] == "unsupported_fat_layout"
    raw[0x82a0] = 0xe5
    assert U.classify(bytes(raw)) == "unknown"


@pytest.mark.parametrize("kind", CANONICAL_SHAS)
@pytest.mark.parametrize("target_kind", ["factory", "pin"])
def test_targets_keep_observed_metadata_without_adding_write_windows(images, kind, target_kind):
    current = times(images[kind])
    target = U.target_preserving_times(current, images[target_kind])
    assert target == times(images[target_kind])
    assert U.identify(target)["canonical_sha256"] == CANONICAL_SHAS[target_kind]
    original_plan = [(at, len(old)) for at, old, _ in D.write_plan(images[kind], images[target_kind])]
    plan = D.write_plan(current, target)
    assert [(at, len(old)) for at, old, _ in plan] == original_plan
    reconstructed = bytearray(current)
    for at, old, new in plan:
        assert reconstructed[at:at + len(old)] == old
        reconstructed[at:at + len(old)] = new
    assert bytes(reconstructed) == target
    for at in TIME_OFFSETS:
        assert target[at:at + 2] == current[at:at + 2]


def test_unknown_source_and_noncanonical_target_cannot_make_a_write_target(images):
    unknown = images["factory"][:-1] + bytes([images["factory"][-1] ^ 1])
    for current, target in ((unknown, images["pin"]), (images["factory"], times(images["pin"])),
                            (images["factory"], images["legacy-stub"]),
                            (images["factory"], images["pin"][:-1])):
        with pytest.raises(ValueError):
            U.target_preserving_times(current, target)
    with pytest.raises(ValueError):
        U.identify(images["factory"][:-1])


@pytest.mark.parametrize("kind", CANONICAL_SHAS)
@pytest.mark.parametrize("action", ["pin", "repair-pin", "restore-updater"])
def test_device_action_matrix_preserves_original_backups_and_exact_targets(images, kind, action, tmp_path):
    original = times(images[kind])
    camera = FakeCamera(original)
    job = tmp_path / "job"
    result = D.operate(action, job, ASSETS, authorize=action,
                       firmware=research() if action == "pin" else None, backend_factory=camera)
    allowed = not (kind == "legacy-stub" and action == "pin")
    assert result["ok"] is allowed
    assert result["backup_verified"] and result["backup_copies"] == 2
    for name in ("updater-before.bin", "updater-before-copy.bin"):
        assert (job / name).read_bytes() == original
    before = result["updater_before_identity"]
    assert before["kind"] == kind and before["match"] == "dat2_dat3_fat_times"
    assert before["raw_sha256"] == result["updater_before_sha256"] == D.sha(original)
    assert before["canonical_sha256"] == CANONICAL_SHAS[kind]
    assert not result["hardware_acceptance"] and not result["updater_boot_verified"]
    assert result["source_boot_id_reason"] == "empty"
    assert camera.version_writes == []
    if allowed:
        target_kind = "factory" if action == "restore-updater" else "pin"
        expected = times(images[target_kind])
        assert camera.data == (job / "updater-after.bin").read_bytes() == expected
        assert result["target_sha256"] == result["updater_after_sha256"] == D.sha(expected)
        assert result["updater_after_identity"]["canonical_sha256"] == CANONICAL_SHAS[target_kind]
        assert result["phase"] == "AWAITING_COLD_RESTART"
        assert result["no_changes"] is (kind == target_kind)
        assert camera.writes == [(at, len(old)) for at, old, _ in D.write_plan(images[kind], images[target_kind])]
    else:
        assert camera.writes == [] and camera.data == original
        assert result["phase"] == "NEEDS_REVIEW_NO_REPLAY"


def test_zero_size_boot_response_and_timestamp_compatibility_work_together(images, tmp_path):
    original = times(images["factory"], (0x82b6, 0x82f6), 0x1234)
    camera = SizedBootFileCamera(original)
    job = tmp_path / "job"
    result = D.operate("backup", job, ASSETS, backend_factory=camera)
    assert result["ok"] and result["phase"] == "READBACK_COMPLETE"
    assert result["source_boot_id"] is None and result["source_boot_id_reason"] == "empty"
    assert result["updater_kind"] == "factory" and result["updater_known"]
    assert len(result["updater_before_identity"]["timestamp_changes"]) == 4
    persisted = json.loads((job / "transaction.json").read_text())
    assert persisted["updater_before_identity"] == result["updater_before_identity"]
    assert (job / "updater-before.bin").read_bytes() == original
    assert (job / "updater-before-copy.bin").read_bytes() == original
    assert camera.writes == camera.version_writes == []


def test_timestamp_compatible_factory_supports_existing_restore_preparation(images, tmp_path):
    original = times(images["factory"])
    camera = FakeCamera(original, dat4=b"\x30\x02")
    result = D.operate("prepare-restore", tmp_path / "job", ASSETS,
                       authorize="prepare-restore", firmware=official(), backend_factory=camera)
    assert result["ok"] and result["phase"] == "AWAITING_OFFICIAL_CARD_UPDATE"
    assert camera.data == original and camera.writes == [] and camera.version_writes == [b"\x00\x02"]
    assert not result["factory_restored"] and not result["hardware_acceptance"]


def test_timestamp_compatible_factory_can_reach_independent_factory_file_checks(images, tmp_path, monkeypatch):
    camera = FakeCamera(times(images["factory"]))
    payload = b"separate ordinary-file verification fixture"
    camera.files = {D.PREFIX + "../../system/example": payload}
    reference = {"files": [dict(path="/system/example", device_path="/system/example",
                                size=len(payload), sha256=D.sha(payload))]}
    monkeypatch.setattr(D, "_load_reference", lambda _: reference)
    result = D.operate("verify-factory", tmp_path / "job", ASSETS, backend_factory=camera)
    assert result["ok"] and result["factory_file_reference_verified"]
    assert result["phase"] == "FACTORY_FILE_REFERENCE_VERIFIED"
    assert not result["factory_restored"] and not result["hardware_acceptance"]
    assert camera.writes == camera.version_writes == []


@pytest.mark.parametrize("action", ["pin", "repair-pin", "verify-factory"])
def test_timestamp_compatibility_does_not_bypass_live_version_requirements(images, tmp_path, action):
    camera = FakeCamera(times(images["factory"]), dat4=b"\x20\x02")
    result = D.operate(action, tmp_path / "job", ASSETS, authorize=action,
                       firmware=research() if action == "pin" else None, backend_factory=camera)
    assert not result["ok"] and result["phase"] == "NEEDS_REVIEW_NO_REPLAY"
    assert result["updater_kind"] == "factory" and result["backup_verified"]
    assert camera.writes == camera.version_writes == [] and not result["write_attempted"]


@pytest.mark.parametrize("offset,mask", [(0x82b0, 1), (D.SIZE - 1, 1), (0x82af, 0xff)])
def test_unsupported_date_payload_and_time_are_backed_up_then_refused(images, tmp_path, offset, mask):
    raw = bytearray(times(images["factory"]))
    raw[offset] ^= mask
    camera = FakeCamera(bytes(raw))
    job = tmp_path / "job"
    result = D.operate("repair-pin", job, ASSETS, authorize="repair-pin", backend_factory=camera)
    assert result["updater_kind"] == "unknown" and not result["ok"]
    assert result["backup_verified"] and (job / "updater-before.bin").read_bytes() == raw
    assert camera.writes == camera.version_writes == [] and not result["write_attempted"]


class TimeChangedCamera(FakeCamera):
    def read_partition(self):
        raw = super().read_partition()
        if ((self.failure == "time-before-write" and self.reads == 2)
                or (self.failure == "time-after-write" and self.writes)):
            return times(raw, (0x82b6,), 0x2345)
        return raw


@pytest.mark.parametrize("failure", ["time-before-write", "time-after-write"])
def test_compatible_metadata_changes_still_fail_exact_prewrite_or_final_readback(images, tmp_path, failure):
    camera = TimeChangedCamera(times(images["factory"]), failure=failure)
    result = D.operate("repair-pin", tmp_path / "job", ASSETS,
                       authorize="repair-pin", backend_factory=camera)
    assert not result["ok"] and result["phase"] == "NEEDS_REVIEW_NO_REPLAY"
    assert camera.version_writes == []
    if failure == "time-before-write":
        assert camera.writes == [] and not result["write_attempted"]
    else:
        assert camera.writes and result["write_outcome"] == "unknown" and not camera.healthy


def test_legacy_fixture_rejects_corrupted_or_truncated_inputs(images):
    with pytest.raises(ValueError, match="pin image"):
        legacy_image(images["pin"][:-1])
    with pytest.raises(ValueError, match="pin image"):
        legacy_image(images["factory"])
    delta = (Path(__file__).parent / "fixtures/legacy-updater-xor.zlib").read_bytes()
    for invalid in (delta[:-1], delta + b"\0", bytes([delta[0] ^ 1]) + delta[1:]):
        with pytest.raises(ValueError, match="delta"):
            legacy_image(images["pin"], invalid)


def test_2023_factory_batch_digest_is_registered():
    assert U.FACTORY_2023_SHA == "6a2463ff10e8dc1fec999ff32b70be659ea3a423adc408b79098abd1a97a47d5"
    assert U.KNOWN_IMAGES[U.FACTORY_2023_SHA] == "factory"


def test_alternate_factory_batch_supports_pin_and_keeps_restore_noop(images, tmp_path, monkeypatch):
    # Simulate an alternate reviewed factory batch (e.g. 2023-06-07 / 700.100.047)
    # whose volume serial and kernel/initrd differ from nflasha1.factory.bin while
    # preserving the exact reviewed FAT12 DAT2/DAT3 layout.
    alt_canonical = bytearray(images["factory"])
    alt_canonical[0x27:0x2b] = bytes.fromhex("203b055d")
    alt_canonical[0x14208:0x1420c] = bytes.fromhex("c9158064")
    alt_canonical_bytes = bytes(alt_canonical)
    alt_sha = D.sha(alt_canonical_bytes)
    monkeypatch.setitem(U.KNOWN_IMAGES, alt_sha, "factory")

    observed = times(alt_canonical_bytes, TIME_OFFSETS, 0x0050)
    ident = U.identify(observed)
    assert ident["kind"] == "factory"
    assert ident["match"] == "dat2_dat3_fat_times"
    assert ident["canonical_sha256"] == alt_sha

    # restore-updater on an already-factory alternate batch must be a zero-write no-op.
    restore_cam = FakeCamera(observed)
    restore_res = D.operate("restore-updater", tmp_path / "restore", ASSETS,
                            authorize="restore-updater", backend_factory=restore_cam)
    assert restore_res["ok"] and restore_res["no_changes"] is True
    assert restore_cam.writes == [] and restore_cam.data == observed
    assert restore_res["updater_after_sha256"] == D.sha(observed)

    # pin on the alternate factory batch targets the reviewed pin image preserving DAT2/DAT3 times,
    # with P1CHKSUM written last, and still enforces the live 2.01 version requirement.
    wrong_ver_cam = FakeCamera(observed, dat4=b"\x20\x02")
    wrong_ver_res = D.operate("pin", tmp_path / "pin-wrong-ver", ASSETS, authorize="pin",
                              firmware=research(), backend_factory=wrong_ver_cam)
    assert not wrong_ver_res["ok"] and wrong_ver_res["phase"] == "NEEDS_REVIEW_NO_REPLAY"
    assert wrong_ver_cam.writes == [] and wrong_ver_cam.version_writes == []

    pin_cam = FakeCamera(observed)
    pin_res = D.operate("pin", tmp_path / "pin", ASSETS, authorize="pin",
                        firmware=research(), backend_factory=pin_cam)
    expected_pin = times(images["pin"], TIME_OFFSETS, 0x0050)
    assert pin_res["ok"] and pin_res["phase"] == "AWAITING_COLD_RESTART"
    assert pin_cam.data == (tmp_path / "pin" / "updater-after.bin").read_bytes() == expected_pin
    assert pin_cam.writes[-1] == (0xf80000, 4096)
    assert pin_res["updater_after_identity"]["canonical_sha256"] == D.PIN_SHA

    # prepare-restore accepts the alternate factory batch without rewriting the updater partition.
    prep_cam = FakeCamera(observed, dat4=b"\x30\x02")
    prep_res = D.operate("prepare-restore", tmp_path / "prep", ASSETS, authorize="prepare-restore",
                         firmware=official(), backend_factory=prep_cam)
    assert prep_res["ok"] and prep_res["phase"] == "AWAITING_OFFICIAL_CARD_UPDATE"
    assert prep_cam.writes == [] and prep_cam.version_writes == [b"\x00\x02"]

    # Any single-byte mutation outside the 4 DAT2/DAT3 time words still fails closed.
    mutated = bytearray(observed)
    mutated[0x27] ^= 1
    assert U.identify(bytes(mutated))["kind"] == "unknown"
