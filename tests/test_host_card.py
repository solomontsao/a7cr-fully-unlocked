from pathlib import Path
import hashlib
import plistlib
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
import host
import card


def camera(serial="D1326034AC11", interface=8):
    return {"IOObjectClass": "IOUSBHostDevice", "idVendor": 0x054c, "idProduct": 0x0e86,
            "USB Product Name": "ILCE-7CR", "USB Serial Number": serial,
            "IORegistryEntryID": 42, "IORegistryEntryChildren": [{"bInterfaceClass": interface}]}


def test_passive_identification():
    result = host.parse_registry(plistlib.dumps([camera()]))
    assert result["details"]["camera_present"]
    assert result["details"]["camera_io"] is False
    assert result["details"]["identity"]["version"] == "待服务读取"


def test_no_ioreg_instances_is_normal_absence():
    assert host.parse_registry(b"")["ok"] is True
    assert host.parse_registry(b"")["details"]["camera_present"] is False


@pytest.mark.parametrize("devices", [[], [camera(), camera("OTHER123456")], [camera(interface=6)], [camera(serial="00000000")], [camera(), {"IOObjectClass": "IOUSBHostDevice", "idVendor": 0x054c, "idProduct": 0x0336}]])
def test_ambiguous_or_unready_identity_never_enables_device(devices):
    assert host.parse_registry(plistlib.dumps(devices))["details"]["camera_present"] is False


def test_unrelated_display_control_byte_does_not_poison_identification():
    raw = plistlib.dumps([camera(), {"label": "external-display"}])
    result = host.parse_registry(raw.replace(b"external-display", b"external\x01-display"))
    assert result["details"]["camera_present"]


def valid_info():
    return {"MountPoint": "/Volumes/A7CR_TEST", "Internal": False, "Writable": True,
            "FilesystemType": "exfat", "Ejectable": True, "BusProtocol": "USB",
            "DeviceIdentifier": "disk9s1", "ParentWholeDisk": "disk9", "VolumeUUID": "test"}


@pytest.mark.parametrize("change", [{"Internal": True}, {"Writable": False}, {"FilesystemType": "apfs"},
                                      {"Ejectable": False}, {"BusProtocol": "PCI-Express"}, {"ParentWholeDisk": None},
                                      {"DeviceTreePath": "IOService:/ILCE-7CR"}, {"MountPoint": "/"}])
def test_invalid_volume_rejected(monkeypatch, change):
    monkeypatch.setattr(Path, "is_dir", lambda self: True)
    info = valid_info() | change
    with pytest.raises(ValueError):
        card.validate_volume(Path("/Volumes/A7CR_TEST"), info)


def test_internal_destination_never_allowed(tmp_path):
    with pytest.raises(ValueError):
        card.validate_volume(tmp_path, valid_info())


@pytest.fixture
def transfer(tmp_path, monkeypatch):
    source = tmp_path / "source.DAT"
    source.write_bytes(b"verified firmware\0" * 1024)
    volume = tmp_path / "card"
    volume.mkdir()
    data = source.read_bytes()
    report = {"ok": True, "signature_valid": True, "checksums_valid": True,
              "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    monkeypatch.setattr(card, "validate_volume", lambda path, info: info)
    def run(report_override=None, info_for=lambda _: {"id": "card1"}, rename=None):
        if rename is None:
            def rename(a, b):
                # The test substitutes a no-replace rename; Darwin primitive is
                # separately exercised on this host by the packaged smoke test.
                import os
                os.link(a, b)
                a.unlink()
        return card.copy_verified(source, volume, report_override or report, info_for=info_for, rename=rename)
    return source, volume, report, run


def test_staging_receipt_does_not_claim_camera_installation(transfer):
    source, volume, report, run = transfer
    receipt = run()
    assert receipt["readback_verified"]
    assert receipt["camera_installation"] == "not_performed"
    assert (volume / "BODYDATA.DAT").read_bytes() == source.read_bytes()
    assert not list(volume.glob("*.partial"))


def test_existing_other_firmware_preserved(transfer):
    _, volume, _, run = transfer
    target = volume / "BODYDATA.DAT"
    target.write_bytes(b"preserve this")
    with pytest.raises(FileExistsError):
        run()
    assert target.read_bytes() == b"preserve this"


def test_source_modified_after_validation_leaves_no_installable_dat(transfer):
    source, volume, _, run = transfer
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="发生变化"):
        run()
    assert not (volume / "BODYDATA.DAT").exists()


def test_card_swap_during_copy_fails(transfer):
    _, volume, _, run = transfer
    values = iter([{"id": "card1"}, {"id": "card2"}])
    with pytest.raises(ValueError, match="身份改变"):
        run(info_for=lambda _: next(values))
    assert not (volume / "BODYDATA.DAT").exists()


def test_concurrent_destination_not_overwritten(transfer):
    _, volume, _, run = transfer
    def collision(a, b):
        b.write_bytes(b"new arrival")
        raise FileExistsError("atomic destination conflict")
    with pytest.raises(FileExistsError):
        run(rename=collision)
    assert (volume / "BODYDATA.DAT").read_bytes() == b"new arrival"


def test_target_symlink_rejected(transfer, tmp_path):
    source, volume, _, run = transfer
    try:
        (volume / "BODYDATA.DAT").symlink_to(source)
    except OSError as error:
        if sys.platform == "win32" and getattr(error, "winerror", None) == 1314:
            pytest.skip("Windows 当前非提升用户没有符号链接特权；原生 junction 拒绝另行验证")
        raise
    with pytest.raises(ValueError, match="符号链接"):
        run()


def test_native_exclusive_rename_is_atomic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"source")
    b.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        card.exclusive_rename(a, b)
    assert b.read_bytes() == b"existing"
    b.unlink()
    card.exclusive_rename(a, b)
    assert b.read_bytes() == b"source"
