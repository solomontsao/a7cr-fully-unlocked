"""CLI for the native macOS and Windows applications. JSON stdout; progress only on stderr."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, redirect_stdout
import json
import os
from pathlib import Path
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "transport"), str(HERE / "transport/vendor"), str(HERE / "vendor")]
from common import AUTHORIZATION, SCHEMA, VERSION, digest_file, save_json, utc_now

ASSETS = Path(getattr(sys, "_MEIPASS", HERE.parent)) / "assets"
PINNED = {
    "nflasha1.factory.bin": "273817df8362f94add8606b1cbc84afa8dcd46ad4ad7eb5b82ca027b54548b01",
    "nflasha1.pin.bin": "266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3",
    "updater-research-pub.pem": "3f573ce926c8d79b243f0b2359716b2fb3a1240d17442216f7ed54378f255313",
    "sony-original-public.pem": "8281413b5607446939613e07d020b2c7d8ee2371349099de56bc8288f7be0a43",
    "workers/updater_dump.so": "42c3436d084f0f29b7b992030156e613a2cf227924a6a1076e1b7e35ee553af1",
    "workers/updater_write.so": "e5458ce2101dd0438502921c9e5c6e341647e1568ebfd14effbb5263086f87ea",
    "official-files.json": "a360357e05e65c6b46f7e7ddd84c797111ba6d3f8879104b2fbcd5b1b5fcba7e",
}
DEVICE_ACTIONS = ("backup", "pin", "repair-pin", "restore-updater", "prepare-restore", "verify-device", "verify-factory", "prepare-driver")
OFFICIAL_201 = "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128"


def selfcheck() -> dict:
    rows = []
    for name, expected in PINNED.items():
        path = ASSETS / name
        actual = digest_file(path) if path.is_file() and not path.is_symlink() else None
        rows.append({"file": name, "sha256": actual, "expected": expected, "pass": actual == expected})
    try:
        # Load the bundled USB runtime, but never enumerate or open devices.
        import read_backup
        _, backend = read_backup.usb_modules()
        rows.append({"runtime": "libusb_and_A7CR_transport", "pass": backend is not None,
                     "device_enumeration": False})
    except Exception as error:
        rows.append({"runtime": "libusb_and_A7CR_transport", "pass": False, "error": str(error)})
    ok = all(row["pass"] for row in rows)
    return {"ok": ok, "message": "包内关键资产校验通过。" if ok else "包内资产缺失或被修改，设备操作已禁用。",
            "details": {"checks": rows, "camera_io": False, "hardware_acceptance": "pending"}}


@contextmanager
def device_job(workdir: Path):
    from platform_ops import assert_no_links, device_lock, is_admin, seal_directory_acl
    if not is_admin():
        raise PermissionError("设备操作需要前台 Terminal 或 Windows UAC 管理员授权。")
    workdir = assert_no_links(workdir)
    if not workdir.is_dir():
        raise ValueError("任务目录必须已经创建。")
    if sys.platform == "darwin":
        sudo_uid = int(os.environ.get("SUDO_UID", "0"))
        if workdir.stat().st_uid not in (0, sudo_uid):
            raise ValueError("任务目录所有者与管理员请求不符。")
    seal_directory_acl(workdir)
    with device_lock():
        # Exclusive creation intentionally survives errors and process death.
        save_json(workdir / "device-attempt.json", {"started": utc_now(), "pid": os.getpid(), "replay_allowed": False})
        yield


def dispatch(args) -> dict:
    if args.command == "driver-status":
        from windows_host import driver_status
        return driver_status()
    if args.command == "identify":
        from host import identify
        return identify()
    checked = selfcheck()
    if args.command == "selfcheck" or not checked["ok"]:
        return checked
    if args.command in ("inspect-dat", "stage-card"):
        from firmware import inspect_dat
        report = inspect_dat(Path(args.file), ASSETS)
        if args.command == "inspect-dat":
            return {"ok": report.get("ok", False), "message": report.get("message", "固件校验完成。"), "details": report}
        from card import stage_card
        return stage_card(Path(args.file), Path(args.volume), Path(args.workdir), report)
    if args.command in DEVICE_ACTIONS:
        if args.authorize != AUTHORIZATION and args.command not in ("backup", "verify-device", "verify-factory"):
            raise ValueError("缺少本次设备变更授权。")
        report = None
        if args.command in ("pin", "prepare-restore"):
            if not args.file:
                raise ValueError("请先选择并校验本次要使用的固件 DAT。")
            from firmware import inspect_dat
            report = inspect_dat(Path(args.file), ASSETS)
            if not report.get("ok"):
                raise ValueError("固件未通过校验。")
            if args.command == "pin" and report.get("kind") != "research":
                raise ValueError("安装研究 updater 需要选择研究公钥签名的自定义 DAT。")
            if args.command == "prepare-restore" and report.get("sha256") != OFFICIAL_201:
                raise ValueError("恢复只接受已核验的 Sony 原厂 A7CR 2.01 DAT。")
        if args.command == "prepare-driver":
            if sys.platform != "win32":
                raise ValueError("服务驱动准备仅用于 Windows。")
            from windows_usb import prepare_service_driver
            with device_job(Path(args.workdir)):
                return prepare_service_driver(Path(args.workdir), args.expected_serial_sha)
        from device import operate
        with device_job(Path(args.workdir)):
            return operate(args.command, Path(args.workdir) / "device", ASSETS,
                           args.command if args.authorize == AUTHORIZATION else None, report,
                           expected_usb_serial_sha256=args.expected_serial_sha)
    raise ValueError("未知动作。")


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="A7CR Firmware Studio internal service helper")
    parser.add_argument("command", choices=("selfcheck", "identify", "driver-status", "inspect-dat", "stage-card", *DEVICE_ACTIONS))
    parser.add_argument("--file")
    parser.add_argument("--volume")
    parser.add_argument("--workdir")
    parser.add_argument("--authorize")
    parser.add_argument("--expected-serial-sha")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command in ("inspect-dat", "stage-card") and not args.file:
            raise ValueError("请选择 DAT 文件。")
        if args.command == "stage-card" and (not args.volume or not args.workdir):
            raise ValueError("请选择存储卡和工作目录。")
        if args.command in DEVICE_ACTIONS and not args.workdir:
            raise ValueError("请指定本次任务目录。")
        with redirect_stdout(sys.stderr):
            result = dispatch(args)
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        result = {"ok": False, "message": str(exc), "details": {"error_type": type(exc).__name__,
                  "automatic_retry": False, "device_result": "inspect_log_before_continuing" if args.command in DEVICE_ACTIONS else "not_requested"}}
    result.update({"schema": SCHEMA, "app_version": VERSION, "command": args.command, "utc": utc_now()})
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
