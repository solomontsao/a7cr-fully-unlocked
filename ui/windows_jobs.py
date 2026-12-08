"""Windows desktop jobs: fixed commands, one attempt, explicit UAC, saved receipts.

This helper has no device implementation. The engine independently checks live
identity, permissions, assets and the device transaction lock before USB work.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from platform_ops import seal_directory_acl, device_lock
import windows_permissions as permissions

DEVICE_ACTIONS = frozenset(("backup", "pin", "repair-pin", "restore-updater", "prepare-restore",
                            "verify-device", "verify-factory", "prepare-driver"))
WRITE_ACTIONS = frozenset(("pin", "repair-pin", "restore-updater", "prepare-restore", "prepare-driver"))
HOST_ACTIONS = frozenset({"repair-jobs-acl"})
ACTIONS = DEVICE_ACTIONS | HOST_ACTIONS | {"selfcheck", "identify", "driver-status", "inspect-dat", "stage-card"}
AUTHORIZATION = "A7CR_INTERNAL_SERVICE"
SCHEMA = "a7cr-studio/windows-job/1"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def app_directory() -> Path:
    return Path(sys.executable).absolute().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


def default_jobs_directory() -> Path:
    if os.name == "nt":
        return permissions.local_appdata() / permissions.APP_FOLDER / "jobs"
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        if os.name == "nt":
            raise RuntimeError("无法定位当前用户的 LOCALAPPDATA。")
        local = str(Path.home() / ".local" / "share")
    return Path(local) / "A7CR Firmware Studio" / "jobs"


def assert_plain_path(path: Path, *, regular: bool = False) -> Path:
    path = Path(path).absolute()
    if sys.platform == "win32" and str(path).startswith("\\\\"):
        raise ValueError("任务须保存在本机磁盘，不能使用网络路径。")
    for entry in (path, *path.parents):
        if not entry.exists() and not entry.is_symlink():
            continue
        info = entry.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError("任务路径不能包含符号链接、目录联接或其他重解析点。")
    if regular:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("任务文件必须是单链接普通文件。")
    return path


def write_once(path: Path, data: dict | str) -> None:
    assert_plain_path(path.parent)
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def validate_request(value: dict) -> dict:
    allowed = {"schema", "id", "created", "command", "file", "volume", "serial_sha256", "authorized", "initiator"}
    if not isinstance(value, dict) or set(value) - allowed or value.get("schema") != SCHEMA:
        raise ValueError("任务请求格式不正确。")
    action = value.get("command")
    if not isinstance(action, str) or action not in ACTIONS or not isinstance(value.get("id"), str) or not re.fullmatch(r"[0-9a-f]{32}", value["id"]):
        raise ValueError("未知任务或任务编号。")
    if type(value.get("authorized")) is not bool:
        raise ValueError("任务授权字段无效。")
    if action in WRITE_ACTIONS | HOST_ACTIONS and not value["authorized"]:
        raise ValueError("缺少本次明确操作授权。")
    if action in HOST_ACTIONS:
        binding = value.get("initiator")
        if (not isinstance(binding, dict) or set(binding) != {"pid", "created"}
                or type(binding["pid"]) is not int or not 0 < binding["pid"] <= 0xffffffff
                or type(binding["created"]) is not int or binding["created"] <= 0
                or any(value.get(key) is not None for key in ("file", "volume", "serial_sha256"))):
            raise ValueError("本机权限修复请求格式不正确；不能指定路径或用户 SID。")
    elif "initiator" in value:
        raise ValueError("设备或软件任务不能携带权限修复参数。")
    serial = value.get("serial_sha256")
    if action in DEVICE_ACTIONS and (not isinstance(serial, str) or not re.fullmatch(r"[0-9a-f]{64}", serial)):
        raise ValueError("请先识别当前 A7CR，再创建设备任务。")
    for key in ("file", "volume"):
        field = value.get(key)
        if field is not None and (not isinstance(field, str) or not field.strip() or "\x00" in field or not Path(field).is_absolute()):
            raise ValueError("请选择有效的本机绝对路径。")
    if action in {"inspect-dat", "stage-card", "pin", "prepare-restore"} and not value.get("file"):
        raise ValueError("缺少固件文件。")
    if action == "stage-card" and not value.get("volume"):
        raise ValueError("缺少存储卡根目录。")
    return value


def create_job(root: Path, command: str, *, file: str | None = None, volume: str | None = None,
               serial_sha256: str | None = None, authorized: bool = False) -> tuple[Path, str]:
    if command in HOST_ACTIONS:
        raise ValueError("权限修复必须使用独立的本机修复入口。")
    request = validate_request({"schema": SCHEMA, "id": uuid.uuid4().hex, "created": now(), "command": command,
                                "file": file, "volume": volume, "serial_sha256": serial_sha256, "authorized": authorized})
    return _create_request(root, request)


def _create_request(root: Path, request: dict) -> tuple[Path, str]:
    root = assert_plain_path(root)
    root.mkdir(parents=True, exist_ok=True)
    assert_plain_path(root)
    seal_directory_acl(root, creator=True)
    job = root / request["id"]
    job.mkdir()
    seal_directory_acl(job, creator=True)
    path = job / "request.json"
    write_once(path, request)
    if os.name == "nt":
        permissions.seal_created_request(path)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def create_acl_repair_job() -> tuple[Path, str]:
    """Create a local-only request outside the possibly inaccessible jobs tree."""
    if os.name != "nt":
        raise OSError("Windows 权限修复只能在 Windows 上执行。")
    request = validate_request({"schema": SCHEMA, "id": uuid.uuid4().hex, "created": now(),
        "command": "repair-jobs-acl", "authorized": True, "file": None, "volume": None,
        "serial_sha256": None, "initiator": permissions.current_process_binding()})
    return _create_request(default_jobs_directory().parent / permissions.REPAIR_FOLDER, request)


def repair_local_jobs(request_path: Path, request: dict) -> dict:
    """Resolve identity from the request owner and live process, never JSON SID/path."""
    validate_request(request)
    if request["command"] != "repair-jobs-acl":
        raise ValueError("不是本机任务权限修复请求。")
    owner = permissions.path_owner_sid(request_path)
    if permissions.path_owner_sid(request_path.parent) != owner:
        raise ValueError("权限修复请求与目录所有者不一致。")
    with permissions.initiating_user(request["initiator"], owner) as (sid, appdata):
        expected = appdata / permissions.APP_FOLDER / permissions.REPAIR_FOLDER / request["id"] / "request.json"
        if request_path != expected:
            raise ValueError("权限修复请求不在发起用户的独立修复目录。")
        if permissions.path_owner_sid(request_path) != sid or permissions.path_owner_sid(request_path.parent) != sid:
            raise ValueError("权限修复请求所有者与发起进程用户不一致。")
        target = appdata / permissions.APP_FOLDER / "jobs"
        with device_lock():
            details = permissions.repair_jobs_tree(target, sid)
    return {"ok": True, "command": "repair-jobs-acl",
            "message": "本机任务目录权限已修复，原日志与备份内容保持不变；没有重放任何设备任务。", "details": details}


def engine_command(request: dict, workdir: Path) -> list[str]:
    validate_request(request)
    if request["command"] in HOST_ACTIONS:
        raise ValueError("本机权限修复不会启动固件引擎。")
    if getattr(sys, "frozen", False):
        engine = app_directory() / "A7CR Engine.exe"
        assert_plain_path(engine, regular=True)
        result = [str(engine)]
    else:
        result = [sys.executable, str(app_directory() / "engine" / "main.py")]
    result += [request["command"], "--json", "--workdir", str(workdir)]
    if request.get("file"):
        result += ["--file", request["file"]]
    if request.get("volume"):
        result += ["--volume", request["volume"]]
    if request.get("serial_sha256"):
        result += ["--expected-serial-sha", request["serial_sha256"]]
    if request["command"] in WRITE_ACTIONS and request["authorized"]:
        result += ["--authorize", AUTHORIZATION]
    return result


def failure_result(message: str, *, command: str = "unknown", not_started: bool = False) -> dict:
    return {"ok": False, "command": command, "message": message, "details": {
        "automatic_retry": False, "hardware_acceptance": "pending",
        "device_result": "not_started" if not_started else "inspect_log_before_continuing"}}


def read_result(job: Path) -> tuple[dict, int]:
    try:
        raw = assert_plain_path(job / "result.json", regular=True).read_text(encoding="utf-8")
        result = json.loads(raw)
        code = int(assert_plain_path(job / "exit-code.txt", regular=True).read_text().strip())
        if not isinstance(result, dict) or type(result.get("ok")) is not bool:
            raise ValueError("结果格式不完整")
        if result["ok"] and code != 0:
            raise ValueError("退出码与成功结果不一致")
        return result, code
    except Exception as error:
        return failure_result("未取得完整、有效的任务结果：" + str(error)), 1


def record_launch_failure(job: Path, message: str, command: str) -> None:
    # Only the launcher uses this before successful ShellExecuteEx. Once a
    # helper starts, that helper exclusively owns the result files.
    write_once(job / "launch-failed.json", {"utc": now(), "message": message, "automatic_retry": False})
    write_once(job / "result.json", failure_result(message, command=command, not_started=True))
    write_once(job / "exit-code.txt", "1\n")


def run_job(request_path: Path, expected_sha256: str, *, runner=subprocess.run) -> int:
    request_path = assert_plain_path(request_path, regular=True)
    job = request_path.parent
    raw = request_path.read_bytes()
    if len(raw) > 64 * 1024 or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256) or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("任务请求校验失败；未启动引擎。")
    request = validate_request(json.loads(raw.decode("utf-8")))
    if request_path.name != "request.json" or job.name != request["id"]:
        raise ValueError("任务目录与请求编号不一致。")
    if request["command"] in DEVICE_ACTIONS | HOST_ACTIONS:
        if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
            raise PermissionError("此任务必须通过本次 UAC 管理员授权启动。")
    # Exclusive create is intentionally outside the execution exception handler:
    # replay must never replace the original result, log or exit code.
    write_once(job / "runner-attempt.json", {"utc": now(), "pid": os.getpid(), "replay_allowed": False})
    code = 1
    try:
        if request["command"] in HOST_ACTIONS:
            print("正在修复本机任务目录权限；不会访问 USB 或重放设备任务。", flush=True)
            result = repair_local_jobs(request_path, request)
            write_once(job / "result.json", result)
            write_once(job / "exit-code.txt", "0\n")
            print(result["message"], flush=True)
            return 0
        print("A7CR 一次性任务：", request["command"], flush=True)
        print("工作记录：", job, flush=True)
        print("任务期间请保持相机连接；此窗口不会自动重试。", flush=True)
        environment = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        with (job / "engine-stdout.json").open("xb") as stdout, (job / "engine.log").open("xb") as stderr:
            process = runner(engine_command(request, job), stdout=stdout, stderr=stderr, env=environment,
                             stdin=subprocess.DEVNULL, shell=False)
        write_once(job / "engine-exit-code.txt", str(process.returncode) + "\n")
        output = (job / "engine-stdout.json").read_bytes()
        if not output or len(output) > 8 * 1024 * 1024:
            raise ValueError("引擎没有返回有效 JSON 结果。")
        result = json.loads(output.decode("utf-8"))
        if not isinstance(result, dict) or type(result.get("ok")) is not bool or result.get("command") != request["command"]:
            raise ValueError("引擎结果与本次任务不匹配。")
        if result["ok"] and process.returncode != 0:
            raise ValueError("引擎退出异常，不能记作成功。")
        code = 0 if result["ok"] and process.returncode == 0 else 1
    except Exception as error:
        result = failure_result(str(error), command=request["command"])
        if request["command"] in HOST_ACTIONS:
            result["details"].update(camera_io=False, device_commands_executed=0, replayed_jobs=0,
                                     device_result="not_requested")
    write_once(job / "result.json", result)
    write_once(job / "exit-code.txt", str(code) + "\n")
    print(result["message"] if "message" in result else "任务已结束。", flush=True)
    return code


class ElevationCancelled(PermissionError):
    pass


class ElevationFailed(OSError):
    pass


def launch_elevated(request_path: Path, expected_sha256: str) -> int:
    """Run the visible fixed helper via UAC and wait; call only off the UI thread."""
    if os.name != "nt":
        raise OSError("UAC 任务只能在 Windows 上启动。")
    if getattr(sys, "frozen", False):
        executable = assert_plain_path(app_directory() / "A7CR Task Runner.exe", regular=True)
        arguments = ["--request", str(request_path), "--request-sha256", expected_sha256]
    else:
        executable = Path(sys.executable)
        arguments = [str(Path(__file__).resolve()), "--request", str(request_path), "--request-sha256", expected_sha256]

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell.ShellExecuteExW.restype = wintypes.BOOL
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    request = SHELLEXECUTEINFOW()
    request.cbSize = ctypes.sizeof(request)
    request.fMask = 0x00000040 | 0x00000100  # NOCLOSEPROCESS | NOASYNC
    request.lpVerb = "runas"
    request.lpFile = str(executable)
    request.lpParameters = subprocess.list2cmdline(arguments)
    request.lpDirectory = str(app_directory())
    request.nShow = 1  # visible console helper; never hide the privileged task
    if not shell.ShellExecuteExW(ctypes.byref(request)):
        code = ctypes.get_last_error()
        if code == 1223:
            raise ElevationCancelled("已取消 Windows 管理员授权；设备任务未启动。")
        raise ElevationFailed("Windows 无法启动管理员任务：" + str(ctypes.WinError(code)))
    if not request.hProcess:
        raise RuntimeError("Windows 未返回任务进程句柄；请检查任务日志后再继续。")
    try:
        if kernel.WaitForSingleObject(request.hProcess, 0xFFFFFFFF) != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(request.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return code.value
    finally:
        kernel.CloseHandle(request.hProcess)


def execute_job(request_path: Path, expected_sha256: str, privileged: bool, *, elevator=launch_elevated,
                runner=run_job) -> tuple[dict, int]:
    """Desktop wrapper. A launched helper owns its receipts even after UI errors."""
    job = request_path.parent
    try:
        code = elevator(request_path, expected_sha256) if privileged else runner(request_path, expected_sha256)
    except (ElevationCancelled, ElevationFailed) as error:
        try:
            request = json.loads(request_path.read_text(encoding="utf-8"))
            record_launch_failure(job, str(error), request["command"])
            return read_result(job)
        except Exception as receipt_error:
            result = failure_result(str(error), not_started=True)
            result["details"]["receipt_error"] = str(receipt_error)
            return result, 1
    except Exception as error:
        # An error after ShellExecuteEx may mean a task is still running. Never
        # fabricate a completion receipt or launch a replacement automatically.
        result = failure_result("任务状态需要检查：" + str(error))
        result["details"]["task_state_unknown"] = privileged
        return result, 1
    result, recorded_code = read_result(job)
    if result["ok"] and code != 0:
        return failure_result("任务进程异常退出；请检查日志和回读结果。", command=result.get("command", "unknown")), 1
    return result, recorded_code


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="A7CR one-shot Windows task runner")
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--request-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        return run_job(args.request, args.request_sha256)
    except Exception as error:
        print("任务拒绝或未能启动：" + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
