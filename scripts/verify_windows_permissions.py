"""Exercise legacy ACL recovery on Windows, including the frozen Task Runner.

Uses only synthetic local files and a real restricted token; no UAC dialog,
camera enumeration, service authentication or firmware command is requested.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "engine")]
import platform_ops as ops
import windows_jobs as jobs
import windows_permissions as permissions
import windows_host


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@contextmanager
def filtered_user():
    """Real impersonation token with Administrators disabled/deny-only."""
    kernel, adv = permissions._libraries()
    pointer = ctypes.c_void_p
    class SidAttributes(ctypes.Structure):
        _fields_ = [("Sid", pointer), ("Attributes", wintypes.DWORD)]
    adv.ConvertStringSidToSidW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(pointer))
    adv.ConvertStringSidToSidW.restype = wintypes.BOOL
    adv.CreateRestrictedToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(SidAttributes), wintypes.DWORD, pointer, wintypes.DWORD, pointer, ctypes.POINTER(wintypes.HANDLE))
    adv.CreateRestrictedToken.restype = wintypes.BOOL
    adv.ImpersonateLoggedOnUser.argtypes = (wintypes.HANDLE,)
    adv.ImpersonateLoggedOnUser.restype = wintypes.BOOL
    adv.RevertToSelf.argtypes = ()
    adv.RevertToSelf.restype = wintypes.BOOL
    original, restricted, sid = wintypes.HANDLE(), wintypes.HANDLE(), pointer()
    impersonated = False
    try:
        if not adv.OpenProcessToken(kernel.GetCurrentProcess(), 0x8 | 0x2, ctypes.byref(original)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not adv.ConvertStringSidToSidW(permissions.ADMINISTRATORS_SID, ctypes.byref(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        disabled = SidAttributes(sid, 0)
        if not adv.CreateRestrictedToken(original, 1, 1, ctypes.byref(disabled), 0, None, 0, None, ctypes.byref(restricted)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not adv.ImpersonateLoggedOnUser(restricted):
            raise ctypes.WinError(ctypes.get_last_error())
        impersonated = True
        if ops.is_admin():
            raise RuntimeError("Restricted token still has an enabled Administrators group")
        yield
    finally:
        if impersonated and not adv.RevertToSelf():
            raise ctypes.WinError(ctypes.get_last_error())
        if sid:
            kernel.LocalFree(sid)
        if restricted:
            kernel.CloseHandle(restricted)
        if original:
            kernel.CloseHandle(original)


def legacy_permissions(path):
    """Reproduce the released bug: default BA owner and BA/SYSTEM-only DACL."""
    with permissions._file_handle(path, write=True, owner=True) as opened:
        handle, kernel, adv = opened
        descriptor, dacl, owner = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        present, defaulted = wintypes.BOOL(), wintypes.BOOL()
        if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)", 1, ctypes.byref(descriptor), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not adv.GetSecurityDescriptorOwner(descriptor, ctypes.byref(owner), ctypes.byref(defaulted)):
                raise ctypes.WinError(ctypes.get_last_error())
            if not adv.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)):
                raise ctypes.WinError(ctypes.get_last_error())
            status = adv.SetSecurityInfo(handle, 1, 0x80000005, owner, None, dacl, None)
            if status:
                raise ctypes.WinError(status)
        finally:
            kernel.LocalFree(descriptor)


def manifest(root):
    return {p.relative_to(root).as_posix(): {"bytes": p.stat().st_size,
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in sorted(root.rglob("*")) if p.is_file()}


def security_sddl(path):
    """Independent descriptor snapshot, including owner and protected DACL."""
    with permissions._file_handle(path) as (handle, kernel, adv):
        descriptor, text = ctypes.c_void_p(), wintypes.LPWSTR()
        adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(wintypes.DWORD))
        adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
        status = adv.GetSecurityInfo(handle, 1, 5, None, None, None, None, ctypes.byref(descriptor))
        if status:
            raise ctypes.WinError(status)
        try:
            if not adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, 5, ctypes.byref(text), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return text.value
        finally:
            if text:
                kernel.LocalFree(ctypes.cast(text, ctypes.c_void_p))
            kernel.LocalFree(descriptor)


def fake_engine(command, **kwargs):
    kwargs["stdout"].write(json.dumps({"ok": True, "command": "selfcheck", "message": "synthetic offline receipt"}).encode())
    kwargs["stderr"].write(b"synthetic log; no USB\n")
    return subprocess.CompletedProcess(command, 0)


def require(value, message):
    if not value:
        raise AssertionError(message)


def scenario(label, helper, default_root, output):
    target = default_root
    require(not any(target.iterdir()), "Default jobs directory must be empty before the synthetic scenario")
    first, first_sha = jobs.create_job(target, "selfcheck")
    require(jobs.run_job(first, first_sha, runner=fake_engine) == 0, "Could not prepare synthetic finished job")
    evidence = first.parent / "device/evidence"
    evidence.mkdir(parents=True)
    (first.parent / "device-attempt.json").write_text('{"replay_allowed":false,"synthetic":true}\n')
    payload = (b"SYNTHETIC TEST DATA - NOT A CAMERA BACKUP\n" * 2048)
    (evidence / "updater-primary.bin").write_bytes(payload)
    (evidence / "updater-secondary.bin").write_bytes(payload)
    before = manifest(target)
    for path in sorted(target.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        legacy_permissions(path)
    legacy_permissions(target)
    require(permissions.path_owner_sid(target) == permissions.ADMINISTRATORS_SID, "Legacy owner did not reproduce BA")

    with filtered_user():
        try:
            list(target.iterdir())
        except PermissionError:
            denied = True
        else:
            denied = False
        require(denied, "Old BA-only ACL did not deny the real restricted user")
        try:
            jobs.create_job(target, "selfcheck")
        except PermissionError:
            pass
        else:
            raise AssertionError("Old locked directory unexpectedly allowed another job")
        repair_request, repair_sha = jobs.create_acl_repair_job()
        require(repair_request.parent.parent != target, "Repair request depends on the locked jobs tree")

    rejected_cases = []
    def reject_case(name, reason, mutate=None):
        invalid, digest = jobs.create_acl_repair_job()
        if mutate:
            value = json.loads(invalid.read_text(encoding="utf-8"))
            mutate(value)
            invalid.write_text(json.dumps(value) + "\n", encoding="utf-8")
            digest = hashlib.sha256(invalid.read_bytes()).hexdigest()
        before_acl = security_sddl(target)
        command = [*helper, "--request", str(invalid), "--request-sha256", digest]
        failed = subprocess.run(command, capture_output=True, timeout=60,
            env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
        receipt, code = jobs.read_result(invalid.parent)
        require(failed.returncode == 1 and code == 1 and receipt.get("ok") is False
                and reason in receipt.get("message", ""), name + " was not rejected for the expected reason: " + str(receipt))
        require(security_sddl(target) == before_acl, name + " changed the root ACL before rejection")
        require(receipt["details"]["camera_io"] is False, name + " is not local-only")
        rejected_cases.append({"name": name, "passed": True, "exit_code": failed.returncode,
            "root_acl_unchanged": True, "receipt": receipt})
        save(output / (label + "-" + name + ".json"), rejected_cases[-1])
        shutil.rmtree(invalid.parent)

    reject_case("wrong-initiator-creation-time", "进程", lambda value: value["initiator"].update(created=value["initiator"]["created"] + 1))
    require(manifest(target) == before, "Rejected process identity changed old bytes")
    # Evidence may live on another drive (GitHub Windows runners use C: for
    # LocalAppData and D: for RUNNER_TEMP). A hardlink requires the same volume.
    # Use a unique, newly created sibling of jobs; never borrow a user's file.
    outside = Path(tempfile.mkdtemp(prefix="a7cr-acl-verifier-" + label + "-", dir=target.parent))
    ops.assert_no_links(outside)
    require(outside.stat().st_dev == target.stat().st_dev, "Hardlink fixture must share the jobs volume")
    sentinel = outside / "sentinel.txt"
    sentinel.write_bytes(b"SYNTHETIC OUTSIDE SENTINEL - MUST NOT BE CHANGED\n")
    external_acl, external_bytes = security_sddl(sentinel), sentinel.read_bytes()
    hardlink = target / "outside-hardlink"
    os.link(sentinel, hardlink)
    try:
        reject_case("outside-hardlink", "硬链接")
    finally:
        hardlink.unlink()
    require(security_sddl(sentinel) == external_acl and sentinel.read_bytes() == external_bytes,
            "Hardlink rejection changed an external object's ACL or bytes")
    junction = target / "outside-junction"
    windows_host.powershell_json("New-Item -ItemType Junction -Path '" + str(junction).replace("'", "''")
        + "' -Target '" + str(outside).replace("'", "''") + "' | Out-Null; @{ok=$true} | ConvertTo-Json -Compress")
    try:
        reject_case("outside-junction", "重解析")
    finally:
        junction.rmdir()
    require(security_sddl(sentinel) == external_acl and sentinel.read_bytes() == external_bytes,
            "Junction rejection changed an external object's ACL or bytes")
    require(manifest(target) == before, "Rejected link changed original task bytes")
    require(set(outside.iterdir()) == {sentinel}, "Unexpected outside fixture content; retaining evidence")
    sentinel.unlink()
    outside.rmdir()

    command = [*helper, "--request", str(repair_request), "--request-sha256", repair_sha]
    process = subprocess.run(command, capture_output=True, timeout=180,
        env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
    (output / (label + ".stdout.txt")).write_bytes(process.stdout)
    (output / (label + ".stderr.txt")).write_bytes(process.stderr)
    result, code = jobs.read_result(repair_request.parent)
    require(process.returncode == 0 and code == 0 and result.get("ok") is True,
            label + " repair failed: " + json.dumps(result, ensure_ascii=False))
    details = result["details"]
    require(details["camera_io"] is False and details["replayed_jobs"] == 0
            and details["device_commands_executed"] == 0, "Repair is not local-only")
    require(manifest(target) == before, "Repair changed original log, marker or backup bytes")
    with filtered_user():
        require(manifest(target) == before, "Restricted caller cannot read restored records")
        fresh, fresh_sha = jobs.create_job(target, "selfcheck")
        require(jobs.run_job(fresh, fresh_sha, runner=fake_engine) == 0, "Next ordinary-user job could not complete")
        try:
            jobs.run_job(first, first_sha, runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("Replay reached engine")))
        except FileExistsError:
            pass
        else:
            raise AssertionError("Recovery allowed replay of the old task")
        require(all(manifest(target).get(name) == value for name, value in before.items()), "Old records changed after next task")
    replay = subprocess.run(command, capture_output=True, timeout=30,
        env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
    require(replay.returncode == 1 and jobs.read_result(repair_request.parent)[0] == result,
            "Repair request replay did not preserve its original receipt")
    receipt = {"name": label, "passed": True, "old_BA_only_acl_denied_restricted_user": True,
        "repair_exit_code": process.returncode, "actual_helper": str(helper[-1]),
        "repair_outside_locked_tree": True, "old_files_unchanged": before,
        "outside_link_fixture_same_volume": True, "outside_link_targets_unchanged": True,
        "next_restricted_user_job_created_and_completed": True, "old_task_replay_rejected": True,
        "repair_request_replay_rejected": True, "repair_receipt": result}
    receipt["rejected_cases"] = rejected_cases
    save(output / (label + ".json"), receipt)
    # Only these two jobs and this repair request were created by this verifier.
    require(set(target.iterdir()) == {first.parent, fresh.parent}, "Unexpected concurrent jobs appeared; retaining evidence")
    shutil.rmtree(first.parent)
    shutil.rmtree(fresh.parent)
    shutil.rmtree(repair_request.parent)
    return receipt


def verify(app, output):
    if sys.platform != "win32" or not ops.is_admin():
        raise RuntimeError("This Windows verifier needs an elevated native Windows CI token")
    app, output = Path(app).absolute(), Path(output).absolute()
    if output.exists():
        raise FileExistsError("Choose a new permissions evidence directory")
    helper = app / "A7CR Task Runner.exe"
    require(helper.is_file(), "Actual frozen Task Runner is missing")
    target = jobs.default_jobs_directory()
    repair_root = target.parent / permissions.REPAIR_FOLDER
    created = []
    for path in (target, repair_root):
        ops.assert_no_links(path)
        if path.exists():
            require(path.is_dir() and not any(path.iterdir()), "Refusing to use existing user tasks or recovery records")
        else:
            path.mkdir(parents=True)
            created.append(path)
        ops.seal_directory_acl(path, creator=True)
    output.mkdir(parents=True)
    report = {"schema": "a7cr-studio/windows-permissions/1", "ok": False,
        "camera_io": False, "usb_device_enumeration": False, "uac_requested": False,
        "actual_uac_dialog_tested": False, "cross_account_uac_tested": False,
        "hardware_acceptance": "pending", "checks": [],
        "frozen_runner_sha256": hashlib.sha256(helper.read_bytes()).hexdigest()}
    try:
        for name, command in (("source-helper", [sys.executable, str(ROOT / "ui/windows_jobs.py")]),
                              ("frozen-helper", [str(helper)])):
            report["checks"].append(scenario(name, command, target, output))
        report["ok"] = all(item["passed"] for item in report["checks"]) and len(report["checks"]) == 2
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        save(output / "result.json", report)
        # Failure leaves synthetic receipts available; never delete unknown data.
        for path in created:
            try:
                path.rmdir()
            except OSError:
                pass
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    report = verify(args.app_dir, args.output)
    print(json.dumps({"ok": report["ok"], "checks": [item["name"] for item in report["checks"]],
                      "camera_io": False, "uac_requested": False}, ensure_ascii=False))
