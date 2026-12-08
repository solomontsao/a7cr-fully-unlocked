"""Identity/scope contracts; the release verifier exercises real Windows tokens."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
import json
import os
import subprocess
import sys
import tempfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "engine")]
import windows_jobs as jobs
import windows_permissions as permissions
from windows_app import Studio, eligible


def request():
    return {"schema": jobs.SCHEMA, "id": "a" * 32, "created": "test", "command": "repair-jobs-acl",
            "authorized": True, "file": None, "volume": None, "serial_sha256": None,
            "initiator": {"pid": 123, "created": 456}}


@pytest.mark.parametrize("change", [
    {"sid": "S-1-5-21-1-2-3-4"}, {"jobs_root": "C:/other"}, {"authorized": False},
    {"initiator": {"pid": True, "created": 1}}, {"initiator": {"pid": 1, "created": 0}},
    {"initiator": {"pid": 1, "created": 1, "sid": "ignored"}}, {"file": "C:/other"},
    {"serial_sha256": "f" * 64},
])
def test_repair_request_rejects_untrusted_identity_path_or_authorization(change):
    with pytest.raises(ValueError):
        jobs.validate_request(request() | change)


def test_device_request_cannot_carry_permission_binding():
    with pytest.raises(ValueError):
        jobs.validate_request(request() | {"command": "selfcheck"})


def test_repair_cannot_use_normal_job_creator(tmp_path):
    with pytest.raises(ValueError, match="独立"):
        jobs.create_job(tmp_path, "repair-jobs-acl", authorized=True)
    assert not list(tmp_path.iterdir())
    with pytest.raises(ValueError, match="不会启动固件引擎"):
        jobs.engine_command(request(), tmp_path)


def test_new_job_pins_creator_and_never_reseals_as_ambient_owner(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(jobs, "seal_directory_acl", lambda path, **kwargs: calls.append((path, kwargs)))
    path, _ = jobs.create_job(tmp_path / "jobs", "selfcheck")
    assert calls == [(tmp_path / "jobs", {"creator": True}), (path.parent, {"creator": True})]


def bound_repair(tmp_path, monkeypatch):
    value = request()
    sid = "S-1-5-21-1-2-3-1001"
    path = tmp_path / permissions.APP_FOLDER / permissions.REPAIR_FOLDER / value["id"] / "request.json"
    @contextmanager
    def identity(binding, expected_sid):
        assert binding == value["initiator"]
        if expected_sid != sid:
            raise ValueError("Bound process user differs from request owner")
        yield sid, tmp_path
    monkeypatch.setattr(permissions, "initiating_user", identity)
    monkeypatch.setattr(permissions, "path_owner_sid", lambda path: sid)
    monkeypatch.setattr(jobs, "device_lock", nullcontext)
    return path, value, sid


def test_repair_target_comes_only_from_bound_known_folder(tmp_path, monkeypatch):
    path, value, sid = bound_repair(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(permissions, "repair_jobs_tree", lambda root, owner: seen.append((root, owner)) or {"camera_io": False})
    result = jobs.repair_local_jobs(path, value)
    assert result["ok"] and result["command"] == "repair-jobs-acl"
    assert seen == [(tmp_path / permissions.APP_FOLDER / "jobs", sid)]


@pytest.mark.parametrize("bad", ["request_owner", "directory_owner", "outside_request", "different_user_folder"])
def test_repair_identity_mismatch_never_changes_permissions(tmp_path, monkeypatch, bad):
    path, value, sid = bound_repair(tmp_path, monkeypatch)
    if bad == "request_owner":
        monkeypatch.setattr(permissions, "path_owner_sid", lambda p: "S-1-5-21-9-9-9-1002" if p == path else sid)
    elif bad == "directory_owner":
        monkeypatch.setattr(permissions, "path_owner_sid", lambda p: "S-1-5-21-9-9-9-1002" if p == path.parent else sid)
    elif bad == "outside_request":
        path = tmp_path / "outside" / value["id"] / "request.json"
    else:
        path = tmp_path.parent / "different-user" / permissions.APP_FOLDER / permissions.REPAIR_FOLDER / value["id"] / "request.json"
    monkeypatch.setattr(permissions, "repair_jobs_tree", lambda *args: pytest.fail("must not mutate ACL"))
    with pytest.raises(ValueError):
        jobs.repair_local_jobs(path, value)


@pytest.mark.parametrize("sid", ["S-1-5-32-544", "S-1-5-18", "S-1-1-0", "S-1-5-32-545", "S-1-5-21-1-2-3-4)(A;;FA;;;WD)", ""])
def test_system_group_or_sddl_injection_is_not_a_user(sid):
    with pytest.raises(ValueError):
        permissions._user_sid(sid)


def test_permission_repair_available_before_software_selfcheck_and_without_camera():
    state = dict(busy=False, checked=False, identity=None, firmware=None, firmware_path="", volume="")
    assert eligible("repair-jobs-acl", **state)
    assert not eligible("repair-jobs-acl", **(state | {"busy": True}))
    assert all(not eligible(action, **state) for action in jobs.DEVICE_ACTIONS)


def test_locked_old_jobs_does_not_crash_startup_or_delete_data(tmp_path):
    class Locked:
        def is_dir(self):
            return True
        def iterdir(self):
            raise PermissionError("Access denied")
    notices, statuses = [], []
    dummy = SimpleNamespace(jobs=Locked(), append=notices.append, status=SimpleNamespace(set=statuses.append))
    Studio.recover_notice(dummy)
    assert notices and "Access denied" in notices[0]
    assert statuses and "修复旧任务目录权限" in statuses[0]


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows token/known-folder binding")
def test_native_process_binding_rejects_changed_creation_time_and_owner():
    bound = permissions.current_process_binding()
    sid = permissions.current_user_sid()
    with permissions.initiating_user(bound, sid) as (actual, appdata):
        assert actual == sid and appdata == permissions.local_appdata()
    with pytest.raises(ValueError, match="进程"):
        with permissions.initiating_user(bound | {"created": bound["created"] + 1}, sid):
            pytest.fail("PID reuse must not be accepted")
    with pytest.raises(ValueError, match="用户不一致"):
        with permissions.initiating_user(bound, "S-1-5-21-1-2-3-9999"):
            pytest.fail("Arbitrary requester SID must not be accepted")


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows file-handle security")
def test_native_repair_rejects_hardlinks_before_acl_changes(tmp_path):
    import windows_host
    root = tmp_path / "jobs"
    root.mkdir()
    original = tmp_path / "outside.txt"
    original.write_bytes(b"outside file must remain unchanged")
    os.link(original, root / "linked.txt")
    query = "$a=Get-Acl -LiteralPath '" + str(root).replace("'", "''") + "'; @{sddl=$a.Sddl} | ConvertTo-Json -Compress"
    before = windows_host.powershell_json(query)
    with pytest.raises(ValueError, match="硬链接"):
        permissions.repair_jobs_tree(root, permissions.current_user_sid())
    assert windows_host.powershell_json(query) == before
    assert original.read_bytes() == b"outside file must remain unchanged"


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows junction preflight")
def test_native_repair_rejects_nested_junction_before_acl_changes(tmp_path):
    import windows_host
    root, other = tmp_path / "jobs", tmp_path / "outside"
    root.mkdir()
    other.mkdir()
    external = other / "external.txt"
    external.write_bytes(b"must remain outside recovery")
    link = root / "junction"
    windows_host.powershell_json("New-Item -ItemType Junction -Path '" + str(link).replace("'", "''")
        + "' -Target '" + str(other).replace("'", "''") + "' | Out-Null; @{ok=$true} | ConvertTo-Json -Compress")
    try:
        query = "$a=Get-Acl -LiteralPath '" + str(root).replace("'", "''") + "'; @{sddl=$a.Sddl} | ConvertTo-Json -Compress"
        before = windows_host.powershell_json(query)
        with pytest.raises(ValueError, match="重解析"):
            permissions.repair_jobs_tree(root, permissions.current_user_sid())
        assert windows_host.powershell_json(query) == before
        assert external.read_bytes() == b"must remain outside recovery"
    finally:
        link.rmdir()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows ACL propagation check")
def test_native_sealing_root_does_not_propagate_into_existing_children_or_junction(tmp_path):
    import platform_ops
    import windows_host
    sys.path.insert(0, str(ROOT))
    from scripts.verify_windows_permissions import legacy_permissions, security_sddl
    if not platform_ops.is_admin():
        pytest.skip("Legacy Administrators owner fixture requires an elevated token")
    root, outside = tmp_path / "jobs", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    legacy_permissions(root)
    child, external = root / "old.txt", outside / "sentinel.txt"
    child.write_bytes(b"old private record")
    external.write_bytes(b"unrelated external record")
    link = root / "junction"
    windows_host.powershell_json("New-Item -ItemType Junction -Path '" + str(link).replace("'", "''")
        + "' -Target '" + str(outside).replace("'", "''") + "' | Out-Null; @{ok=$true} | ConvertTo-Json -Compress")
    try:
        original = {p: security_sddl(p) for p in (child, outside, external)}
        permissions.seal_directory(root, creator=True)
        assert permissions.path_owner_sid(root) == permissions.current_user_sid()
        assert {p: security_sddl(p) for p in original} == original
        assert child.read_bytes() == b"old private record"
        assert external.read_bytes() == b"unrelated external record"
    finally:
        link.rmdir()


@pytest.mark.skipif(sys.platform != "win32", reason="Native Windows short-name path identity")
def test_native_short_name_job_path_expands_names_but_still_rejects_junctions():
    import ctypes
    from ctypes import wintypes
    import windows_host
    kernel, _ = permissions._libraries()
    kernel.GetShortPathNameW.argtypes = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD)
    kernel.GetShortPathNameW.restype = wintypes.DWORD
    with tempfile.TemporaryDirectory(prefix="a7cr-short-name-regression-") as temporary:
        base = Path(temporary)
        buffer = ctypes.create_unicode_buffer(32768)
        length = kernel.GetShortPathNameW(str(base), buffer, len(buffer))
        if not length:
            raise ctypes.WinError(ctypes.get_last_error())
        short = Path(buffer.value)
        long = permissions.expanded_path(short)
        if os.path.normcase(str(short)) == os.path.normcase(str(long)):
            pytest.skip("This Windows volume/user profile has no alternate 8.3 spelling")
        assert short.samefile(long)
        request_path, digest = jobs.create_job(short / "jobs with spaces 中文", "selfcheck")
        assert request_path.samefile(permissions.expanded_path(request_path))
        def offline(command, **kwargs):
            kwargs["stdout"].write(b'{"ok":true,"command":"selfcheck"}')
            return subprocess.CompletedProcess(command, 0)
        assert jobs.run_job(request_path, digest, runner=offline) == 0
        assert permissions._fingerprint(request_path)["bytes"] == request_path.stat().st_size
        outside = base / "outside"
        outside.mkdir()
        sentinel = outside / "sentinel.txt"
        sentinel.write_bytes(b"outside the short-name job path")
        junction = short / "jobs with spaces 中文" / "junction"
        windows_host.powershell_json("New-Item -ItemType Junction -Path '" + str(junction).replace("'", "''")
            + "' -Target '" + str(outside).replace("'", "''") + "' | Out-Null; @{ok=$true} | ConvertTo-Json -Compress")
        try:
            with pytest.raises(ValueError, match="其他位置"):
                with permissions._file_handle(junction / "sentinel.txt"):
                    pytest.fail("Long-name expansion must not authorize a junction target")
            assert sentinel.read_bytes() == b"outside the short-name job path"
        finally:
            junction.rmdir()
