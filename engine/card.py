"""Verified file staging on a user-selected removable card; never formats disks."""
from __future__ import annotations

import ctypes
import errno
import hashlib
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import uuid

from common import assert_regular, digest_file, save_json, utc_now


def disk_info(volume: Path) -> dict:
    if sys.platform == "win32":
        from windows_host import disk_info as windows_disk_info
        return windows_disk_info(volume)
    return plistlib.loads(subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", str(volume)], timeout=30))


def validate_volume(volume: Path, info: dict) -> dict:
    volume = Path(volume).absolute()
    from platform_ops import assert_no_links
    assert_no_links(volume)
    if sys.platform == "win32":
        import re
        if not re.fullmatch(r"[A-Za-z]:\\", str(volume)) or not volume.is_dir():
            raise ValueError("请选择独立读卡器的盘符根目录。")
    elif volume.parent != Path("/Volumes") or not volume.is_dir():
        raise ValueError("请选择 /Volumes 中独立读卡器的存储卡根目录。")
    same_mount = info.get("MountPoint") == str(volume)
    if sys.platform == "win32":
        import ntpath
        same_mount = ntpath.normcase(ntpath.normpath(str(info.get("MountPoint", "")))) == ntpath.normcase(ntpath.normpath(str(volume)))
    if not same_mount or info.get("Internal") is not False:
        raise ValueError("目标不是已确认的外部存储卡挂载点。")
    if info.get("Writable") is not True or info.get("ReadOnlyVolume") is True or info.get("ReadOnlyMedia") is True:
        raise ValueError("目标存储卡不可写。")
    fs = str(info.get("FilesystemType", "")).lower()
    if fs not in ("exfat", "msdos", "msdos_fat32", "fat32"):
        raise ValueError("存储卡必须由相机格式化为 FAT32 或 exFAT。")
    if not (info.get("RemovableMedia") is True or info.get("Ejectable") is True):
        raise ValueError("不能确认目标为可移除介质。")
    if info.get("BusProtocol") not in ("USB", "Secure Digital"):
        raise ValueError("只接受 USB 读卡器或 SD 卡槽。")
    if not info.get("DeviceIdentifier") or not info.get("ParentWholeDisk"):
        raise ValueError("存储卡设备身份不完整。")
    tree = str(info.get("DeviceTreePath", "")).upper()
    if "ILCE" in tree or "VID_054C" in tree or "VEN_SONY" in tree:
        raise ValueError("请从相机取出存储卡，使用独立读卡器。")
    return {k: info.get(k) for k in ("DeviceIdentifier", "ParentWholeDisk", "VolumeUUID", "DiskUUID", "MountPoint", "FilesystemType")}


def exclusive_rename(source: Path, target: Path) -> None:
    """Native atomic rename without replacement; fail if a file appeared."""
    if sys.platform == "win32":
        # Windows os.rename maps to MoveFileExW without REPLACE_EXISTING.
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(source), os.fsencode(target), 0x00000004):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def copy_verified(source: Path, volume: Path, report: dict, *, info_for=disk_info, rename=exclusive_rename) -> dict:
    source = assert_regular(source)
    volume = Path(volume).absolute()
    expected = report.get("sha256")
    if not report.get("ok") or not report.get("signature_valid") or not report.get("checksums_valid") or not expected:
        raise ValueError("固件未通过完整校验。")
    identity = validate_volume(volume, info_for(volume))
    target = volume / "BODYDATA.DAT"
    from platform_ops import is_reparse
    if is_reparse(target):
        raise ValueError("目标 BODYDATA.DAT 是符号链接。")
    if source.resolve() == target.resolve():
        raise ValueError("固件源必须位于本机，不能直接使用目标卡中的 BODYDATA.DAT。")
    if target.exists():
        if not target.is_file() or digest_file(target) != expected:
            raise FileExistsError("存储卡已有不同的 BODYDATA.DAT，请先自行移走后再试。")
        if validate_volume(volume, info_for(volume)) != identity:
            raise ValueError("校验过程中存储卡身份改变。")
        return {"target": str(target), "sha256": expected, "bytes": target.stat().st_size,
                "card_identity": identity, "already_present": True, "readback_verified": True,
                "camera_installation": "not_performed"}
    if shutil.disk_usage(volume).free < source.stat().st_size + 16 * 1024 * 1024:
        raise ValueError("存储卡剩余空间不足。")
    temporary = volume / (".A7CR-" + uuid.uuid4().hex + ".partial")
    copied = hashlib.sha256()
    size = 0
    try:
        with source.open("rb") as src, temporary.open("xb") as dest:
            for data in iter(lambda: src.read(4 * 1024 * 1024), b""):
                dest.write(data)
                copied.update(data)
                size += len(data)
            dest.flush()
            os.fsync(dest.fileno())
        if copied.hexdigest() != expected or size != report.get("bytes"):
            raise ValueError("复制时固件源文件发生变化；未生成可安装文件。")
        if digest_file(temporary) != expected:
            raise ValueError("存储卡回读校验失败；未生成可安装文件。")
        if validate_volume(volume, info_for(volume)) != identity:
            raise ValueError("复制过程中存储卡身份改变。")
        rename(temporary, target)
        if digest_file(target) != expected:
            raise ValueError("最终 BODYDATA.DAT 回读不一致；请保留日志。")
        if validate_volume(volume, info_for(volume)) != identity:
            raise ValueError("最终回读时存储卡身份改变；不能生成成功回执。")
        return {"target": str(target), "sha256": expected, "bytes": size,
                "card_identity": identity, "already_present": False, "readback_verified": True,
                "camera_installation": "not_performed"}
    finally:
        if temporary.exists():
            temporary.unlink()


def stage_card(source: Path, volume: Path, workdir: Path, report: dict) -> dict:
    workdir.mkdir(parents=True, exist_ok=True)
    receipt = copy_verified(source, volume, report)
    receipt.update({"schema": "a7cr-card-receipt/1", "utc": utc_now(), "firmware": report})
    receipt_path = workdir / ("card-receipt-" + uuid.uuid4().hex + ".json")
    save_json(receipt_path, receipt)
    return {"ok": True, "message": "存储卡复制及回读校验完成。请安全推出，装回相机，在机身菜单执行更新。", "details": {**receipt, "receipt": str(receipt_path)}}
