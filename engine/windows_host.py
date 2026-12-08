"""Windows OS inventory and removable-media identity. No driver installation."""
from __future__ import annotations
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def powershell_json(script, timeout=30):
    if sys.platform != "win32":
        raise OSError("Windows host API requested on another platform")
    import base64
    command = "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false); $ProgressPreference='SilentlyContinue'; $ErrorActionPreference='Stop'; " + script
    # A Python process launched by pwsh 7 inherits its Core-only modules before
    # Windows PowerShell's Desktop modules. Let powershell.exe build its own
    # compatible search path, without changing the user's environment.
    environment = {key: value for key, value in os.environ.items() if key.casefold() != "psmodulepath"}
    executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    completed = subprocess.run([str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand",
        base64.b64encode(command.encode("utf-16-le")).decode("ascii")], stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=timeout, env=environment, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if completed.returncode:
        raise OSError("Windows 设备查询失败：" + completed.stderr.decode("utf-8", "replace").strip()[:2000])
    text = completed.stdout.decode("utf-8-sig").strip()
    return json.loads(text) if text else None


def pnp_devices():
    script = r'''
$rows = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_054C&PID_' } | ForEach-Object {
  $dev = $_
  function P([string]$key) {
    $value = Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName $key -ErrorAction SilentlyContinue
    if ($null -ne $value) { $value.Data }
  }
  [PSCustomObject]@{
    instance_id=$dev.InstanceId; name=$dev.FriendlyName; status=$dev.Status;
    service=(P 'DEVPKEY_Device_Service'); problem_code=(P 'DEVPKEY_Device_ProblemCode');
    hardware_ids=@(P 'DEVPKEY_Device_HardwareIds'); location_paths=@(P 'DEVPKEY_Device_LocationPaths');
    parent=(P 'DEVPKEY_Device_Parent')
  }
})
ConvertTo-Json -InputObject $rows -Depth 6 -Compress
'''
    values = powershell_json(script)
    if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
        raise ValueError("Windows PnP 返回格式不符。")
    return values


def physical_paths(item):
    values = item.get("location_paths") or []
    if isinstance(values, str):
        values = [values]
    # Composite interface suffixes do not change the physical USB socket.
    return {re.sub(r"#USBMI\([0-9A-F]+\)$", "", str(value).upper()) for value in values if value}


def pid_of(item):
    match = re.search(r"VID_054C&PID_([0-9A-F]{4})(?:&|\\)", str(item.get("instance_id", "")).upper())
    return int(match.group(1), 16) if match else None


def public_device(item):
    result = {key: item.get(key) for key in ("name", "status", "service", "problem_code", "hardware_ids", "location_paths")}
    instance = str(item.get("instance_id", ""))
    prefix, _, serial = instance.rpartition("\\")
    result["instance_id"] = prefix + "\\<sha256:" + hashlib.sha256(serial.encode()).hexdigest()[:12] + ">"
    result["usb"] = "054c:%04x" % pid_of(item) if pid_of(item) is not None else None
    return result


def driver_status():
    if sys.platform != "win32":
        return {"ok": False, "message": "驱动诊断仅用于 Windows。", "details": {"camera_io": False}}
    rows = pnp_devices()
    return {"ok": True, "message": "Windows 驱动状态已读取；普通相机和服务身份需分别使用 WinUSB。",
        "details": {"platform": "win32", "devices": [public_device(row) for row in rows],
        "expected_driver": "WinUSB", "service_usb": "054c:0336", "driver_installation": "manual",
        "camera_io": False, "passive_inventory": True}}


def identify():
    from read_backup import normal_identity, descriptor_inventory, SERVICE
    rows = pnp_devices()
    service = any(pid_of(row) == SERVICE for row in rows)
    try:
        identity = normal_identity() if not service else None
        descriptor_error = None
    except Exception as error:
        identity = None
        descriptor_error = str(error)
    if identity:
        identity = dict(identity, msc=True, version="待服务读取")
    if service:
        message = "发现 Sony 服务身份 054c:0336；请先完成驱动准备或检查上次任务，再断电返回普通连接。"
    elif identity:
        message = "已读取 A7CR 大容量存储 USB 描述符；设备操作前将重新核对机身与版本。"
    elif rows:
        message = "发现 Sony USB 设备，但未能确认唯一 A7CR MSC；请检查普通身份的 WinUSB 驱动和连接模式。"
    else:
        message = "未检测到 A7CR。离线固件校验仍可使用。"
    return {"ok": True, "message": message, "details": {"camera_present": bool(identity),
        "camera_count": 1 if identity else 0, "identity": identity, "service_present": service,
        "passive_inventory": False, "descriptor_only": True, "camera_io": True,
        "device_command_io": False, "descriptor_error": descriptor_error,
        "devices": [public_device(row) for row in rows]}}


def disk_info(volume):
    volume = Path(volume).absolute()
    from platform_ops import assert_no_links
    assert_no_links(volume)
    text = str(volume)
    if not re.fullmatch(r"[A-Za-z]:\\", text):
        raise ValueError("请选择独立读卡器的盘符根目录，例如 E:\\。")
    letter = text[0].upper()
    script = r'''
$v = Get-Volume -DriveLetter '__LETTER__'
$p = @(Get-Partition -DriveLetter '__LETTER__')
if ($p.Count -ne 1) { throw 'Volume must have exactly one physical partition' }
$d = Get-Disk -Number $p[0].DiskNumber
$wd = Get-CimInstance Win32_DiskDrive -Filter ('Index=' + $d.Number)
[PSCustomObject]@{
 MountPoint='__LETTER__:\'; Internal=([string]$d.BusType -notin @('USB','SD','MMC'));
 Writable=(!$d.IsReadOnly -and !$d.IsOffline); ReadOnlyMedia=[bool]$d.IsReadOnly;
 FilesystemType=[string]$v.FileSystemType; RemovableMedia=([string]$d.BusType -in @('USB','SD','MMC'));
 BusProtocol= $(if ([string]$d.BusType -in @('SD','MMC')) {'Secure Digital'} else {[string]$d.BusType});
 DeviceIdentifier=[string]$p[0].UniqueId; ParentWholeDisk=[string]$d.UniqueId;
 VolumeUUID=[string]$v.UniqueId; DiskUUID=[string]$d.SerialNumber;
 DeviceTreePath=([string]$wd.PNPDeviceID + ' ' + [string]$wd.Model + ' ' + [string]$d.FriendlyName);
 DiskNumber=[int]$d.Number; PartitionNumber=[int]$p[0].PartitionNumber;
 IsBoot=[bool]$d.IsBoot; IsSystem=[bool]$d.IsSystem;
} | ConvertTo-Json -Compress
'''.replace("__LETTER__", letter)
    info = powershell_json(script)
    if not isinstance(info, dict):
        raise ValueError("Windows 存储卡身份查询未返回对象。")
    if info.get("IsBoot") or info.get("IsSystem"):
        raise ValueError("系统盘或启动盘不能作为升级卡。")
    # A USB fixed disk is not a card: require DRIVE_REMOVABLE, or physical SD bus.
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    api.GetDriveTypeW.restype = ctypes.c_uint
    drive_type = api.GetDriveTypeW(text)
    info["DriveType"] = drive_type
    if drive_type != 2 and info.get("BusProtocol") != "Secure Digital":
        raise ValueError("目标不是已确认的可移动读卡器介质；不接受普通 USB 固定磁盘。")
    if not info.get("DeviceIdentifier") or not info.get("ParentWholeDisk") or not info.get("VolumeUUID"):
        raise ValueError("Windows 存储卡身份不完整。")
    return info
