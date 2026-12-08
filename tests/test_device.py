"""Offline transaction faults and native-worker wire-contract tests; no USB."""
from pathlib import Path
import json
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import device as D

ASSETS = Path(__file__).resolve().parents[1] / "assets"


class FakeCamera:
    camera_io = False

    def __init__(self, original, dat4=b"\x01\x02", failure=None, boot_raw=b""):
        self.data = original
        self.dat4 = dat4
        self.failure = failure
        # Successful ordinary file reads can return no bytes for procfs.
        # Use that real-world edge case throughout the transaction tests,
        # instead of always inventing an available kernel UUID.
        self.boot_raw = boot_raw
        self.file_reads = []
        self.identity = dict(model="ILCE-7CR", usb_serial_sha256="a" * 64,
                             physical_port=[1, [2, 3]], service_serial_sha256="b" * 64)
        self.reads = 0
        self.writes = []
        self.version_writes = []
        self.healthy = True
        self.exited_healthy = None
        self.files = {}

    def __call__(self, record, workers, evidence):
        self.record = record
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.exited_healthy = self.healthy

    def unknown(self):
        self.healthy = False

    def read(self, path, optional=False):
        self.file_reads.append((path, optional))
        if path == D.DAT4:
            return self.dat4
        if path == D.BOOT:
            return self.boot_raw
        if path in self.files:
            return self.files[path]
        if optional:
            return None
        raise AssertionError(path)

    def write(self, path, data):
        if path != D.DAT4:
            raise AssertionError(path)
        self.version_writes.append(data)
        if self.failure == "version-timeout":
            raise TimeoutError("unknown write")
        self.dat4 = data if self.failure != "version-readback" else b"\x03\x02"

    def read_partition(self):
        self.reads += 1
        if self.failure == "changed-after-backup" and self.reads == 2:
            return self.data[:-1] + bytes([self.data[-1] ^ 1])
        if self.failure == "final-readback" and self.writes:
            return self.data[:-1] + bytes([self.data[-1] ^ 1])
        return self.data

    def write_window(self, offset, before, after, original_sha, first):
        self.writes.append((offset, len(before)))
        if self.failure == "write-timeout":
            raise TimeoutError("unknown write")
        if self.data[offset:offset + len(before)] != before:
            raise ValueError("old bytes changed")
        if first and bytes.fromhex(D.sha(self.data)) != original_sha:
            raise ValueError("full image changed")
        self.data = self.data[:offset] + after + self.data[offset + len(after):]
        return dict(offset=offset, length=len(after), readback_verified=True)


class SizedBootFileCamera(FakeCamera):
    """Exercise the production file adapter with simulated Senser replies.

    The underlying pseudo-file has content but its reported file size can be
    zero. Only the wire/device side is simulated: select/read/missing/error
    handling still runs through _Hardware.read and _Hardware.command.
    """
    def __init__(self, original, *, contents=b"12345678-abcd-4321-abcd-123456789abc\n",
                 reported_size=0, missing_code=None, read_response=None):
        super().__init__(original)
        self.boot_calls = []
        self.boot_hardware = D._Hardware.__new__(D._Hardware)

        def send(label, function, packet, payload):
            self.packet_type = packet
            code = struct.unpack_from("<H", payload, 2)[0]
            self.boot_calls.append(code)
            if code == missing_code:
                return 0, struct.pack("<I", D.MISSING)
            if code == 15:
                return 0, bytes(4)
            if code == 17:
                if isinstance(read_response, BaseException):
                    # Reader.call marks failed transfers unhealthy before
                    # propagating their exception; preserve that contract.
                    self.boot_hardware.reader.healthy = False
                    raise read_response
                if read_response is not None:
                    return read_response
                return 0, bytes(4) + contents[:reported_size]
            raise AssertionError(code)

        self.boot_hardware.reader = SimpleNamespace(
            healthy=True, channel=SimpleNamespace(sendSenserPacket=None), call=send)

    def read(self, path, optional=False):
        if path != D.BOOT:
            return super().read(path, optional)
        self.file_reads.append((path, optional))
        try:
            return self.boot_hardware.read(path, optional=optional)
        finally:
            self.healthy = self.boot_hardware.reader.healthy


class DeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.factory = (ASSETS / "nflasha1.factory.bin").read_bytes()
        cls.pin = (ASSETS / "nflasha1.pin.bin").read_bytes()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def run_action(self, action, camera, **kwargs):
        if action == "pin" and "firmware" not in kwargs:
            kwargs["firmware"] = self.research()
        return D.operate(action, self.root / "operation", ASSETS,
                         authorize=action, backend_factory=camera, **kwargs)

    def official(self):
        return dict(ok=True, kind="official", model="ILCE-7CR", version="2.01",
                    sha256=D.OFFICIAL_DAT_SHA, signature_valid=True, checksums_valid=True)

    def research(self):
        return dict(ok=True, kind="research", model="ILCE-7CR", version="2.02",
                    sha256="c" * 64, signature_valid=True, checksums_valid=True)

    def test_native_dump_layout_and_every_field(self):
        fields = [b"A7UPD001", 1, 0, 0, 0, D.SIZE, 8192, 4096, 4096, 0, 0]
        raw = D.DUMP_REP.pack(*fields)
        self.assertEqual(len(raw), 64)
        self.assertEqual(struct.unpack_from("<Q", raw, 32)[0], D.SIZE)
        self.assertEqual(D.validate_dump_result(raw, 8192, 4096)["device_size"], D.SIZE)
        for index in range(len(fields)):
            with self.subTest(field=index):
                damaged = list(fields)
                damaged[index] = b"INCORREC" if index == 0 else damaged[index] + 1
                with self.assertRaises(ValueError):
                    D.validate_dump_result(D.DUMP_REP.pack(*damaged), 8192, 4096)
        for bad in (raw[:60], raw + b"\0", raw[:1]):
            with self.assertRaises(ValueError):
                D.validate_dump_result(bad, 8192, 4096)

    def test_write_reply_binds_all_fields_and_exact_length(self):
        before, after = bytes(4096), b"a" * 4096
        digest = bytes.fromhex(D.sha(before))
        for first in (True, False):
            fields = [b"A7UPW001", 1, 10, 0, 4096, 4096, 1, 0, 0,
                      digest if first else bytes(32), bytes.fromhex(D.sha(after)), int(first), 1]
            D.validate_write_result(D.WRITE_REP.pack(*fields), 4096, before, after, digest, first)
            for index in range(len(fields)):
                with self.subTest(first=first, field=index):
                    broken = list(fields)
                    value = broken[index]
                    broken[index] = bytes([value[0] ^ 1]) + value[1:] if isinstance(value, bytes) else value + 1
                    with self.assertRaises(ValueError):
                        D.validate_write_result(D.WRITE_REP.pack(*broken), 4096, before, after, digest, first)
            with self.assertRaises(ValueError):
                D.validate_write_result(D.WRITE_REP.pack(*fields) + b"\0", 4096, before, after, digest, first)

    def test_bcd_version_acceptance_and_rejection(self):
        for raw, expected in [(b"\x01\x02", "2.01"), (b"\x10\x03", "3.10"),
                              (b"\x99\x09", "9.99"), (b"\x00\x02", "2.00")]:
            self.assertEqual(D.version(raw), expected)
        for raw in (b"", b"\x01", b"\x01\x02\0", b"\x1a\x02", b"\x01\x10"):
            with self.assertRaises(ValueError):
                D.version(raw)

    def test_real_image_plan_preserves_all_other_bytes_and_checksum_last(self):
        for before, after in [(self.factory, self.pin), (self.pin, self.factory)]:
            rows = D.write_plan(before, after)
            rebuilt = bytearray(before)
            checksum = D._checksum_blocks(before) | D._checksum_blocks(after)
            checksum_seen = False
            for offset, old, new in rows:
                self.assertEqual(offset % D.SECTOR, 0)
                self.assertEqual(len(old) % D.SECTOR, 0)
                self.assertLessEqual(len(old), D.WRITE_CHUNK)
                self.assertEqual(bytes(rebuilt[offset:offset + len(old)]), old)
                is_checksum = offset in checksum
                if is_checksum:
                    checksum_seen = True
                elif checksum_seen:
                    self.fail("non-checksum block after checksum publication")
                rebuilt[offset:offset + len(old)] = new
            self.assertEqual(bytes(rebuilt), after)
            self.assertTrue(checksum_seen)
        self.assertEqual(D.write_plan(self.pin, self.pin), [])

    def test_authorization_and_existing_directory_stop_before_camera(self):
        camera = FakeCamera(self.factory)
        with self.assertRaises(ValueError):
            D.operate("pin", self.root / "fresh", ASSETS, authorize="repair-pin", backend_factory=camera)
        self.assertEqual(camera.reads, 0)
        with self.assertRaises(FileExistsError):
            D.operate("backup", self.root, ASSETS, backend_factory=camera)
        self.assertEqual(camera.reads, 0)

    def test_tampered_asset_refused_before_camera(self):
        camera = FakeCamera(self.factory)
        broken = self.root / "assets"
        (broken / "workers").mkdir(parents=True)
        (broken / "workers/updater_dump.so").write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            D.operate("backup", self.root / "operation", broken, backend_factory=camera)
        self.assertEqual(camera.reads, 0)

    def test_backup_has_two_exact_copies_and_no_write(self):
        camera = FakeCamera(self.pin)
        result = self.run_action("backup", camera)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["updater_kind"], "pin")
        self.assertFalse(result["write_attempted"])
        self.assertFalse(result["factory_restored"])
        self.assertTrue(result["backups_on_same_storage_device"])
        for name in ("updater-before.bin", "updater-before-copy.bin"):
            self.assertEqual((self.root / "operation" / name).read_bytes(), self.pin)
        self.assertFalse(camera.writes)

    def test_valid_boot_diagnostic_is_preserved_without_claiming_restart(self):
        identifier = "12345678-abcd-4321-abcd-123456789abc"
        camera = FakeCamera(self.factory, boot_raw=(identifier + "\n").encode("ascii"))
        result = self.run_action("verify-device", camera)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["source_boot_id"], identifier)
        self.assertEqual(result["source_boot_id_status"], "available")
        self.assertIsNone(result["source_boot_id_reason"])
        self.assertFalse(result["updater_boot_verified"])
        self.assertFalse(result["hardware_acceptance"])
        self.assertFalse(camera.writes)
        self.assertFalse(camera.version_writes)

    def test_unavailable_boot_diagnostics_allow_exact_readonly_backup(self):
        cases = [(None, "missing"), (b"", "empty"), (b" \r\n", "empty"),
                 (b"\xff\xfe", "non_ascii"), (b"not-a-uuid", "invalid_uuid"),
                 (b"12345678-abcd-4321-abcd-123456789abc\0", "invalid_uuid")]
        for index, (raw, reason) in enumerate(cases):
            with self.subTest(reason=reason, raw=raw):
                camera = FakeCamera(self.factory, boot_raw=raw)
                root = self.root / str(index)
                result = D.operate("backup", root, ASSETS, backend_factory=camera)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["phase"], "READBACK_COMPLETE")
                self.assertIsNone(result["source_boot_id"])
                self.assertEqual(result["source_boot_id_status"], "unavailable")
                self.assertEqual(result["source_boot_id_reason"], reason)
                self.assertEqual(result["updater_before_sha256"], D.FACTORY_SHA)
                for name in ("updater-before.bin", "updater-before-copy.bin"):
                    self.assertEqual((root / name).read_bytes(), self.factory)
                persisted = json.loads((root / "transaction.json").read_text(encoding="utf-8"))
                self.assertIsNone(persisted["source_boot_id"])
                self.assertEqual(persisted["source_boot_id_reason"], reason)
                self.assertFalse(result["write_attempted"])
                self.assertFalse(result["updater_boot_verified"])
                self.assertFalse(result["hardware_acceptance"])
                self.assertFalse(camera.writes)
                self.assertFalse(camera.version_writes)

    def test_zero_size_procfs_reply_through_real_file_adapter_does_not_block_backup(self):
        camera = SizedBootFileCamera(self.factory)
        result = self.run_action("backup", camera)
        self.assertTrue(result["ok"], result)
        self.assertEqual(camera.boot_calls, [15, 17])
        self.assertEqual(camera.packet_type, 0x40)
        self.assertIn((D.BOOT, True), camera.file_reads)
        self.assertEqual(result["source_boot_id_reason"], "empty")
        self.assertIsNone(result["source_boot_id"])
        self.assertTrue(result["backup_verified"])
        self.assertEqual(result["updater_before_sha256"], D.FACTORY_SHA)
        for name in ("updater-before.bin", "updater-before-copy.bin"):
            self.assertEqual((self.root / "operation" / name).read_bytes(), self.factory)
        self.assertFalse(camera.writes)
        self.assertFalse(camera.version_writes)

    def test_missing_boot_file_response_is_optional_at_select_and_read(self):
        for code in (15, 17):
            with self.subTest(missing_at=code):
                camera = SizedBootFileCamera(self.factory, missing_code=code)
                result = D.operate("backup", self.root / str(code), ASSETS, backend_factory=camera)
                self.assertTrue(result["ok"], result)
                self.assertEqual(result["source_boot_id_reason"], "missing")
                self.assertTrue(camera.exited_healthy)
                self.assertEqual(camera.boot_calls, [15] if code == 15 else [15, 17])
                self.assertFalse(camera.writes)
                self.assertFalse(camera.version_writes)

    def test_boot_file_transport_failures_stop_before_backup_or_write(self):
        faults = [(1, bytes(4)), (0, b"\0"), (0, struct.pack("<I", 0x10000001)),
                  TimeoutError("simulated USB timeout"), OSError("simulated USB disconnect")]
        for action in ("backup", "pin"):
            for index, fault in enumerate(faults):
                with self.subTest(action=action, fault=fault):
                    camera = SizedBootFileCamera(self.factory, read_response=fault)
                    root = self.root / (action + str(index))
                    result = D.operate(action, root, ASSETS, authorize=action,
                        firmware=self.research() if action == "pin" else None, backend_factory=camera)
                    self.assertFalse(result["ok"], result)
                    self.assertEqual(result["phase"], "NEEDS_REVIEW_NO_REPLAY")
                    self.assertEqual(camera.boot_calls, [15, 17])
                    self.assertEqual(camera.reads, 0)
                    self.assertFalse(camera.exited_healthy)
                    self.assertFalse(result["write_attempted"])
                    self.assertNotIn("source_boot_id_status", result)
                    self.assertFalse((root / "updater-before.bin").exists())
                    self.assertFalse(camera.writes)
                    self.assertFalse(camera.version_writes)

    def test_invalid_required_version_still_fails_before_boot_diagnostic(self):
        for index, raw in enumerate((b"", b"\x01", b"\x1a\x02", b"\x01\x02\0")):
            with self.subTest(dat4=raw):
                camera = FakeCamera(self.factory, dat4=raw)
                result = D.operate("backup", self.root / str(index), ASSETS, backend_factory=camera)
                self.assertFalse(result["ok"], result)
                self.assertEqual(camera.file_reads, [(D.DAT4, False)])
                self.assertEqual(camera.reads, 0)
                self.assertFalse(camera.writes)
                self.assertFalse(camera.version_writes)

    def test_pin_happy_full_readback_and_not_hardware_acceptance(self):
        camera = FakeCamera(self.factory)
        result = self.run_action("pin", camera)
        self.assertTrue(result["ok"], result)
        self.assertEqual(camera.data, self.pin)
        self.assertEqual(result["updater_after_sha256"], D.PIN_SHA)
        self.assertEqual(result["phase"], "AWAITING_COLD_RESTART")
        self.assertFalse(result["hardware_acceptance"])
        self.assertFalse(result["updater_boot_verified"])
        self.assertEqual(camera.reads, 3)

    def test_pin_idempotence_never_rewrites(self):
        camera = FakeCamera(self.pin)
        result = self.run_action("repair-pin", camera)
        self.assertTrue(result["ok"])
        self.assertTrue(result["no_changes"])
        self.assertFalse(result["write_attempted"])
        self.assertFalse(camera.writes)

    def test_unknown_updater_is_backed_up_then_refused(self):
        camera = FakeCamera(self.factory[:-1] + bytes([self.factory[-1] ^ 1]))
        result = self.run_action("repair-pin", camera)
        self.assertFalse(result["ok"])
        self.assertEqual(result["updater_kind"], "unknown")
        self.assertTrue(result["backup_verified"])
        self.assertFalse(camera.writes)

    def test_wrong_model_or_missing_binding_never_dumps(self):
        for key, value in [("model", "ILCE-7CM2"), ("physical_port", None), ("usb_serial_sha256", ""),
                           ("service_serial_sha256", "")]:
            with self.subTest(key=key):
                camera = FakeCamera(self.factory)
                camera.identity[key] = value
                result = D.operate("backup", self.root / key, ASSETS, backend_factory=camera)
                self.assertFalse(result["ok"])
                self.assertEqual(camera.reads, 0)

    def test_expected_body_binding_and_digest_format(self):
        camera = FakeCamera(self.factory)
        with self.assertRaises(ValueError):
            D.operate("backup", self.root / "bad", ASSETS, expected_usb_serial_sha256="bad", backend_factory=camera)
        result = D.operate("backup", self.root / "different", ASSETS,
                           expected_usb_serial_sha256="c" * 64, backend_factory=camera)
        self.assertFalse(result["ok"])
        self.assertEqual(camera.reads, 0)

    def test_non_201_marker_refuses_pin(self):
        camera = FakeCamera(self.factory, b"\x02\x02")
        result = self.run_action("pin", camera)
        self.assertFalse(result["ok"])
        self.assertFalse(camera.writes)

    def test_pin_requires_matching_research_and_newer_version(self):
        for changes in ({"kind": "official"}, {"model": "ILCE-7CM2"},
                        {"checksums_valid": False}, {"signature_valid": False},
                        {"version": "invalid"}, {"sha256": ""}):
            with self.subTest(changes=changes):
                camera = FakeCamera(self.factory)
                firmware = self.research() | changes
                with self.assertRaises(ValueError):
                    self.run_action("pin", camera, firmware=firmware)
                self.assertEqual(camera.reads, 0)
        for index, selected in enumerate(("2.01", "2.00", "1.99")):
            camera = FakeCamera(self.factory)
            result = D.operate("pin", self.root / str(index), ASSETS, authorize="pin",
                firmware=self.research() | {"version": selected}, backend_factory=camera)
            self.assertFalse(result["ok"])
            self.assertFalse(camera.writes)
            self.assertTrue(result["backup_verified"])

    def test_changed_after_backup_is_not_written(self):
        camera = FakeCamera(self.factory, failure="changed-after-backup")
        result = self.run_action("pin", camera)
        self.assertFalse(result["ok"])
        self.assertFalse(result["write_attempted"])
        self.assertFalse(camera.writes)

    def test_unknown_write_stops_before_context_cleanup_and_no_replay(self):
        camera = FakeCamera(self.factory, failure="write-timeout")
        result = self.run_action("pin", camera)
        self.assertFalse(result["ok"])
        self.assertTrue(result["write_attempted"])
        self.assertEqual(len(camera.writes), 1)
        self.assertFalse(camera.exited_healthy)
        self.assertEqual(result["phase"], "NEEDS_REVIEW_NO_REPLAY")
        with self.assertRaises(FileExistsError):
            self.run_action("pin", camera)
        self.assertEqual(len(camera.writes), 1)

    def test_full_readback_mismatch_stops(self):
        camera = FakeCamera(self.factory, failure="final-readback")
        result = self.run_action("pin", camera)
        self.assertFalse(result["ok"])
        self.assertFalse(camera.exited_healthy)
        self.assertEqual(result["write_outcome"], "unknown")

    def test_restore_updater_does_not_claim_body_restore(self):
        camera = FakeCamera(self.pin, b"\x10\x03")
        result = self.run_action("restore-updater", camera)
        self.assertTrue(result["ok"], result)
        self.assertEqual(camera.data, self.factory)
        self.assertTrue(result["original_updater_restored"])
        self.assertFalse(result["factory_restored"])
        self.assertEqual(camera.dat4, b"\x10\x03")

    def test_restore_preparation_checks_firmware_and_live_updater(self):
        for field, value in [("kind", "research"), ("version", "2.02"), ("model", "ILCE-7CM2"),
                             ("signature_valid", False), ("checksums_valid", False), ("sha256", "a" * 64)]:
            with self.subTest(field=field):
                firmware = self.official()
                firmware[field] = value
                camera = FakeCamera(self.factory)
                with self.assertRaises(ValueError):
                    self.run_action("prepare-restore", camera, firmware=firmware)
                self.assertEqual(camera.reads, 0)
        camera = FakeCamera(self.pin)
        result = self.run_action("prepare-restore", camera, firmware=self.official())
        self.assertFalse(result["ok"])
        self.assertFalse(camera.version_writes)

    def test_restore_preparation_only_two_bytes_once(self):
        camera = FakeCamera(self.factory, b"\x10\x03")
        result = self.run_action("prepare-restore", camera, firmware=self.official())
        self.assertTrue(result["ok"], result)
        self.assertEqual(camera.version_writes, [b"\x00\x02"])
        self.assertFalse(camera.writes)
        self.assertEqual(result["phase"], "AWAITING_OFFICIAL_CARD_UPDATE")
        self.assertFalse(result["factory_restored"])
        self.assertEqual(result["version_write_bytes"], 2)

    def test_restore_preparation_timeout_and_bad_readback_no_retry(self):
        for fault in ("version-timeout", "version-readback"):
            with self.subTest(fault=fault):
                camera = FakeCamera(self.factory, failure=fault)
                result = D.operate("prepare-restore", self.root / fault, ASSETS,
                                   authorize="prepare-restore", firmware=self.official(), backend_factory=camera)
                self.assertFalse(result["ok"])
                self.assertEqual(len(camera.version_writes), 1)
                self.assertFalse(camera.exited_healthy)

    def test_hardware_transport_rejects_senser_status_and_short_header(self):
        from types import SimpleNamespace
        for response in [(1, bytes(4)), (0, b"\0"), (0, struct.pack("<I", 1234))]:
            hardware = D._Hardware.__new__(D._Hardware)
            hardware.reader = SimpleNamespace(healthy=True, channel=SimpleNamespace(sendSenserPacket=None),
                                              call=lambda *args: response)
            with self.assertRaises(ValueError):
                hardware.command(17, b"", "test")
            self.assertFalse(hardware.reader.healthy)

    def test_known_absent_temporary_file_can_be_created(self):
        from types import SimpleNamespace
        calls = []
        def send(label, function, packet, payload):
            code = struct.unpack_from("<H", payload, 2)[0]
            calls.append(code)
            return 0, struct.pack("<I", D.MISSING if code == 15 else 0)
        hardware = D._Hardware.__new__(D._Hardware)
        hardware.reader = SimpleNamespace(healthy=True, channel=SimpleNamespace(sendSenserPacket=None), call=send)
        hardware.write(D.PREFIX + "a7cr.updater.request", b"request")
        self.assertEqual(calls, [15, 16])
        with self.assertRaises(ValueError):
            hardware.write(D.DAT4, b"\x00\x02")
        self.assertEqual(calls, [15, 16, 15])

    @unittest.skipIf(sys.platform == "win32", "POSIX sudo ownership is not a Windows ACL check")
    def test_backup_file_permissions_and_sudo_owner(self):
        path = self.root / "private.bin"
        from types import SimpleNamespace
        with patch.dict("os.environ", {"SUDO_UID": "501"}), patch.object(D.os, "geteuid", return_value=0), \
                patch("pwd.getpwuid", return_value=SimpleNamespace(pw_gid=20)), patch.object(D.os, "chown") as chown:
            D._durable(path, b"private")
        chown.assert_called_once_with(path, 501, 20, follow_symlinks=False)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_pinned_factory_manifest_has_complete_bounded_inventory(self):
        reference = D._load_reference(ASSETS)
        self.assertEqual(len(reference["files"]), 1050)
        self.assertEqual(sum(row["size"] for row in reference["files"]), 700937488)
        self.assertFalse(reference["coverage_complete"])

    def reference(self):
        return dict(files=[dict(device_path=path, size=len(data), sha256=D.sha(data))
                           for path, data in (("/usr/test.bin", b"original"), ("/cp/test.bin", b"cp"))],
                    limitations=["Fixture does not cover the whole camera."])

    def test_factory_all_matching_retains_hardware_and_coverage_limits(self):
        camera = FakeCamera(self.factory)
        camera.files = {D.PREFIX + "../../usr/test.bin": b"original", D.PREFIX + "../../cp/test.bin": b"cp"}
        with patch.object(D, "_load_reference", return_value=self.reference()):
            result = self.run_action("verify-factory", camera)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["factory_file_reference_verified"])
        self.assertFalse(result["factory_restored"])
        self.assertFalse(result["hardware_acceptance"])
        self.assertFalse(result["factory_reference_coverage_complete"])
        self.assertEqual(result["factory_files_matching"], 2)
        self.assertTrue((self.root / "operation/factory-file-results.json").is_file())
        self.assertFalse(camera.writes)

    def test_factory_missing_or_mismatched_file_is_never_a_subset_success(self):
        for name, data in (("missing", None), ("changed", b"modified")):
            with self.subTest(name=name):
                camera = FakeCamera(self.factory)
                if data is not None:
                    camera.files[D.PREFIX + "../../usr/test.bin"] = data
                camera.files[D.PREFIX + "../../cp/test.bin"] = b"cp"
                with patch.object(D, "_load_reference", return_value=self.reference()):
                    result = D.operate("verify-factory", self.root / name, ASSETS, backend_factory=camera)
                self.assertFalse(result["ok"])
                self.assertFalse(result["factory_file_reference_verified"])
                self.assertEqual(result["factory_files_checked"], 1)
                self.assertEqual(result["factory_files_matching"], 0)
                self.assertFalse(camera.writes)

    def test_factory_verification_requires_stock_updater_and_201(self):
        for name, raw, dat4 in (("pin", self.pin, b"\x01\x02"), ("version", self.factory, b"\x00\x02")):
            camera = FakeCamera(raw, dat4)
            with patch.object(D, "_load_reference", return_value=self.reference()):
                result = D.operate("verify-factory", self.root / name, ASSETS, backend_factory=camera)
            self.assertFalse(result["ok"])
            self.assertFalse(result["factory_file_reference_verified"])


if __name__ == "__main__":
    unittest.main()
