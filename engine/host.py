"""Passive macOS inventory. No USB handle, authentication or device writes."""
from __future__ import annotations

import hashlib
import plistlib
import re
import subprocess
import sys


def nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from nodes(item)
    elif isinstance(value, dict):
        yield value
        yield from nodes(value.get("IORegistryEntryChildren", []))


def parse_registry(raw: bytes) -> dict:
    cleaned = re.sub(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", raw.decode("utf-8", "replace"))
    # ioreg -r -c returns a successful, empty stdout when that class has no instances.
    tree = plistlib.loads(cleaned.encode()) if cleaned.strip() else []
    sony = [n for n in nodes(tree) if n.get("idVendor") == 0x054c and n.get("IOObjectClass") in ("IOUSBHostDevice", "IOUSBDevice")]
    cameras = [n for n in sony if n.get("USB Product Name", "").strip().upper() == "ILCE-7CR"]
    service = any(n.get("idProduct") == 0x0336 for n in sony)
    identity = None
    eligible = False
    if len(cameras) == 1:
        n = cameras[0]
        serial = n.get("USB Serial Number", "")
        identity = {"model": "ILCE-7CR", "serial": serial,
                    "usb_serial_sha256": hashlib.sha256(serial.encode()).hexdigest() if serial else None,
                    "usb": f"054c:{n.get('idProduct', 0):04x}",
                    "version": "待服务读取", "registry_id": n.get("IORegistryEntryID")}
        interfaces = [x.get("bInterfaceClass") for x in nodes(n) if "bInterfaceClass" in x]
        identity["msc"] = 8 in interfaces
        eligible = identity["msc"] and len(serial) >= 8 and len(set(serial)) >= 2 and not service
    if len(cameras) > 1:
        message = "发现多台 A7CR；请仅连接一台。"
    elif service:
        message = "发现 Sony 服务模式设备；请保留现有日志并确认上次任务状态。"
    elif identity and eligible:
        message = "已发现 A7CR 大容量存储连接。固件版本将在设备操作前读取。"
    elif identity:
        message = "已发现 A7CR；请设为大容量存储并检查 USB 连接。"
    else:
        message = "未检测到 A7CR。离线固件校验与存储卡准备仍可使用。"
    return {"ok": True, "message": message, "details": {"camera_present": bool(eligible),
            "camera_count": len(cameras), "identity": identity, "service_present": service,
            "passive_inventory": True, "camera_io": False}}


def identify() -> dict:
    if sys.platform == "win32":
        from windows_host import identify as windows_identify
        return windows_identify()
    raw = subprocess.check_output(["/usr/sbin/ioreg", "-p", "IOService", "-l", "-a", "-r", "-c", "IOUSBHostDevice"], timeout=30)
    return parse_registry(raw)
