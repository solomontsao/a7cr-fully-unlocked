"""WinUSB ownership and a separate, single-authentication driver preparation.

Driver preparation deliberately leaves the service identity for manual Zadig
installation. It never opens the service channel or uploads a camera worker.
"""
from __future__ import annotations
import re
import time
from pathlib import Path
from common import save_json, utc_now
from windows_host import pnp_devices, pid_of, physical_paths, public_device


def _normal_record(rows, pid):
    matches = [row for row in rows if pid_of(row) == pid and str(row.get("service", "")).casefold() == "winusb"]
    if not matches:
        raise ValueError("普通 A7CR USB 身份尚未绑定 WinUSB；请按驱动说明安装后重新识别。")
    paths = set().union(*(physical_paths(row) for row in matches))
    # There may be two location-path representations for one physical device;
    # require a common path if composite PnP nodes both match.
    if not paths or (len(matches) > 1 and not set.intersection(*(physical_paths(row) for row in matches))):
        raise ValueError("不能唯一核实 WinUSB 相机的物理 USB 位置。")
    return matches[0]


def capture(usb, device, identity, record):
    rows = pnp_devices()
    if any(pid_of(row) == 0x0336 for row in rows):
        raise ValueError("已存在 Sony 服务身份；请检查上次任务并返回普通连接后再执行新任务。")
    normal = _normal_record(rows, identity["normal_pid"])
    interface = device.get_active_configuration()[(0, 0)]
    if (interface.bInterfaceClass, interface.bInterfaceSubClass, interface.bInterfaceProtocol) != (8, 6, 0x50):
        raise ValueError("A7CR MSC 接口描述不符；停止服务接管。")
    location = device.bus, tuple(device.port_numbers or ())
    if location[0] is None or not location[1]:
        raise ValueError("libusb 未提供可靠物理端口，停止服务接管。")
    try:
        usb.util.claim_interface(device, 0)
    except Exception as error:
        raise ValueError("无法独占打开普通相机 WinUSB 接口；请检查驱动及占用程序。") from error
    record("windows_normal_interface_claimed", physical_port=[location[0], list(location[1])],
           location_paths=sorted(physical_paths(normal)), driver="WinUSB")
    return location, normal


def check_service_driver(normal_record):
    rows = [row for row in pnp_devices() if pid_of(row) == 0x0336]
    if not rows:
        return
    if len(rows) != 1 or not (physical_paths(rows[0]) & physical_paths(normal_record)):
        raise ValueError("服务 USB 位置不符或存在多台服务设备；停止，不重复认证。")
    if str(rows[0].get("service", "")).casefold() != "winusb":
        raise ValueError("服务身份 054c:0336 尚未安装 WinUSB；请结束本次任务后使用独立‘准备服务驱动’流程，不重复当前设备操作。")


def claim_service(usb, device, normal_record):
    expected = physical_paths(normal_record)
    matches = [row for row in pnp_devices() if pid_of(row) == 0x0336 and physical_paths(row) & expected]
    if len(matches) != 1 or str(matches[0].get("service", "")).casefold() != "winusb":
        raise ValueError("服务身份 054c:0336 缺少 WinUSB 或物理端口不能唯一核实；请使用独立的‘准备服务驱动’流程。不会重复认证。")
    try:
        usb.util.claim_interface(device, 0)
    except Exception as error:
        raise ValueError("服务 WinUSB 接口无法打开；任务停止，不重试认证或写入。") from error


def observe_service(expected_paths, *, inventory=pnp_devices, timeout=30, clock=time.monotonic, pause=time.sleep):
    deadline = clock() + timeout
    while True:
        service = [row for row in inventory() if pid_of(row) == 0x0336]
        if service:
            if len(service) != 1 or not (physical_paths(service[0]) & set(expected_paths)):
                raise ValueError("服务身份出现于不同或不明确的 USB 位置；停止，不重复认证。")
            return service[0]
        if clock() >= deadline:
            raise TimeoutError("未观察到服务身份 054c:0336；任务结束，不重复认证，请保留日志。")
        pause(0.5)


def prepare_service_driver(workdir: Path, expected_serial_sha: str):
    if not re.fullmatch(r"[0-9a-f]{64}", expected_serial_sha or ""):
        raise ValueError("缺少本次准备驱动任务绑定的 USB 序列号。")
    import read_backup as rb
    from pmca.usb.driver.generic import GenericUsbDriver
    from pmca.usb.driver.generic.libusb import UsbBackend
    from pmca.usb.sony import SonySenserAuthDevice
    events = []
    def record(event, **details):
        events.append(dict(utc=utc_now(), event=event, **details))
        print(event, flush=True)
    def outcome(ok, message, **extra):
        return dict(ok=ok, message=message, details=dict(
            driver_preparation=True, normal_authentication_count=sum(x["event"] == "normal_authentication_intent" for x in events),
            service_authentication=False, worker_uploaded=False, device_flash="not_performed",
            version_modified=False, automatic_retry=False, manual_power_cycle_required=True, **extra))
    result = None
    try:
        identity = rb.normal_identity()
        if identity["usb_serial_sha256"] != expected_serial_sha:
            raise ValueError("相机身份已改变；尚未执行认证。")
        usb, backend = rb.usb_modules()
        normal = usb.core.find(idVendor=rb.VID, idProduct=identity["normal_pid"], backend=backend)
        if normal is None:
            raise ValueError("普通 USB 相机已断开。")
        try:
            serial = usb.util.get_string(normal, normal.iSerialNumber) if normal.iSerialNumber else None
            if not serial or rb.sha(serial.encode()) != expected_serial_sha:
                raise ValueError("准备驱动前相机身份发生变化。")
            location, normal_record = capture(usb, normal, identity, record)
            # Every libusb call is bounded; authentication is performed once.
            class Bounded(UsbBackend):
                def __del__(self):
                    pass
                def read(self, endpoint, length, timeout=None):
                    return super().read(endpoint, length, min(timeout or 30000, 30000))
                def write(self, endpoint, raw):
                    self.dev.default_timeout = 30000
                    return super().write(endpoint, raw)
            auth = SonySenserAuthDevice(GenericUsbDriver(Bounded(normal)))
            record("normal_authentication_intent", usb_serial_sha256=expected_serial_sha)
            auth.start()
            auth.authenticate()
            record("normal_authentication_returned")
        finally:
            usb.util.dispose_resources(normal)
        service = observe_service(physical_paths(normal_record))
        record("service_identity_observed", device=public_device(service))
        result = outcome(True, "服务身份 054c:0336 已出现。本任务已结束；现在按说明安装该身份的 WinUSB，随后手动断电重启相机，再创建新任务。",
            service_device=public_device(service), expected_driver="WinUSB", service_opened=False)
        return result
    except BaseException as error:
        result = outcome(False, str(error), error_type=type(error).__name__)
        raise
    finally:
        save_json(Path(workdir) / "driver-preparation.json", dict(result=result, events=events))
