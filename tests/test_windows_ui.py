from pathlib import Path
import hashlib
import json
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "engine")]
import windows_jobs as jobs
from windows_app import eligible, OFFICIAL_201


def fake_engine(request, *, ok=True, returncode=0, output=None):
    def invoke(argv, **kwargs):
        assert kwargs["shell"] is False
        assert kwargs["stdin"] == subprocess.DEVNULL
        payload = output if output is not None else json.dumps({"ok": ok, "command": request["command"], "message": "离线测试输出"}, ensure_ascii=False).encode()
        kwargs["stdout"].write(payload)
        kwargs["stderr"].write(b"test diagnostic\n")
        return subprocess.CompletedProcess(argv, returncode)
    return invoke


def test_job_request_and_output_roundtrip(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "selfcheck")
    request = json.loads(path.read_text())
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    assert jobs.run_job(path, digest, runner=fake_engine(request)) == 0
    result, code = jobs.read_result(path.parent)
    assert result["ok"] and code == 0
    assert (path.parent / "engine.log").read_text() == "test diagnostic\n"
    assert (path.parent / "engine-exit-code.txt").read_text() == "0\n"
    assert json.loads((path.parent / "runner-attempt.json").read_text())["replay_allowed"] is False


def test_request_tamper_never_starts_engine(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "selfcheck")
    path.write_text(path.read_text() + " ")
    with pytest.raises(ValueError, match="校验失败"):
        jobs.run_job(path, digest, runner=lambda *a, **k: pytest.fail("must not run"))
    assert not (path.parent / "runner-attempt.json").exists()


def test_replay_preserves_original_receipts(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "selfcheck")
    request = json.loads(path.read_text())
    jobs.run_job(path, digest, runner=fake_engine(request))
    before = {p.name: p.read_bytes() for p in path.parent.iterdir() if p.is_file()}
    with pytest.raises(FileExistsError):
        jobs.run_job(path, digest, runner=lambda *a, **k: pytest.fail("must not run twice"))
    assert before == {p.name: p.read_bytes() for p in path.parent.iterdir() if p.is_file()}


@pytest.mark.parametrize("output,code", [(b"", 0), (b"garbage", 0), (b"{}", 0),
    (b'{"ok":true,"command":"selfcheck"}', 7), (b'{"ok":true,"command":"identify"}', 0)])
def test_empty_invalid_mismatched_or_failed_output_is_failure(tmp_path, output, code):
    path, digest = jobs.create_job(tmp_path / "jobs", "selfcheck")
    request = json.loads(path.read_text())
    assert jobs.run_job(path, digest, runner=fake_engine(request, output=output, returncode=code)) == 1
    result, recorded_code = jobs.read_result(path.parent)
    assert not result["ok"] and recorded_code == 1
    assert result["details"]["automatic_retry"] is False
    assert int((path.parent / "engine-exit-code.txt").read_text()) == code


def test_uac_cancel_is_not_started_and_not_retried(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "prepare-driver", serial_sha256="a" * 64, authorized=True)
    calls = []
    def cancel(*args):
        calls.append(args)
        raise jobs.ElevationCancelled("cancelled by user")
    result, code = jobs.execute_job(path, digest, True, elevator=cancel)
    assert len(calls) == 1 and code == 1 and not result["ok"]
    assert result["details"]["device_result"] == "not_started"
    assert not (path.parent / "runner-attempt.json").exists()
    assert (path.parent / "launch-failed.json").is_file()


def test_uac_cancel_receipt_failure_still_returns_to_ui(tmp_path, monkeypatch):
    path, digest = jobs.create_job(tmp_path / "jobs", "prepare-driver", serial_sha256="a" * 64, authorized=True)
    def cancel(*args):
        raise jobs.ElevationCancelled("cancelled")
    def disk_error(*args):
        raise OSError("disk full")
    monkeypatch.setattr(jobs, "record_launch_failure", disk_error)
    result, code = jobs.execute_job(path, digest, True, elevator=cancel)
    assert code == 1 and result["details"]["device_result"] == "not_started"
    assert result["details"]["receipt_error"] == "disk full"


def test_uncertain_elevation_does_not_fabricate_finished_receipt(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "backup", serial_sha256="a" * 64)
    def uncertain(*args):
        raise RuntimeError("lost handle after launch")
    result, code = jobs.execute_job(path, digest, True, elevator=uncertain)
    assert code == 1 and result["details"]["task_state_unknown"]
    assert not (path.parent / "result.json").exists()
    assert not (path.parent / "exit-code.txt").exists()


def test_process_exit_without_receipt_is_not_success(tmp_path):
    path, digest = jobs.create_job(tmp_path / "jobs", "backup", serial_sha256="a" * 64)
    result, code = jobs.execute_job(path, digest, True, elevator=lambda *args: 0)
    assert not result["ok"] and code == 1


@pytest.mark.parametrize("kwargs", [dict(command="inspect-dat"), dict(command="inspect-dat", file=""),
    dict(command="stage-card", file="relative.DAT", volume="relative"),
    dict(command="backup"), dict(command="pin", serial_sha256="a" * 64, authorized=False),
    dict(command="unknown")])
def test_invalid_request_rejected_before_directory_creation(tmp_path, kwargs):
    with pytest.raises(ValueError):
        jobs.create_job(tmp_path / "jobs", **kwargs)
    assert not (tmp_path / "jobs").exists()


def test_engine_arguments_are_literal_not_shell(tmp_path):
    firmware = tmp_path / 'name with spaces & dollars $().DAT'
    path, _ = jobs.create_job(tmp_path / "jobs", "inspect-dat", file=str(firmware))
    request = json.loads(path.read_text())
    command = jobs.engine_command(request, path.parent)
    assert command[command.index("--file") + 1] == str(firmware)
    assert command[command.index("--workdir") + 1] == str(path.parent)


def test_ready_state_never_enables_device_without_identity():
    state = dict(busy=False, checked=True, identity=None, firmware=None, firmware_path="", volume="")
    assert eligible("selfcheck", **state)
    assert eligible("driver-status", **state)
    assert all(not eligible(command, **state) for command in jobs.DEVICE_ACTIONS)


def test_firmware_gates_and_busy_gate():
    state = dict(busy=False, checked=True, identity={"usb_serial_sha256": "a" * 64}, firmware=None, firmware_path="D:/firmware.DAT", volume="E:/")
    assert not eligible("pin", **state)
    assert not eligible("stage-card", **state)
    state["firmware"] = {"ok": True, "signature_valid": True, "checksums_valid": True, "kind": "research"}
    assert eligible("pin", **state) and eligible("stage-card", **state)
    assert not eligible("prepare-restore", **state)
    state["firmware"] = dict(state["firmware"], kind="official", sha256=OFFICIAL_201)
    assert eligible("prepare-restore", **state)
    assert not eligible("pin", **state)
    state["busy"] = True
    assert all(not eligible(command, **state) for command in jobs.ACTIONS)


def test_job_root_symlink_rejected(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "linked"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError as error:
        if sys.platform == "win32" and getattr(error, "winerror", None) == 1314:
            pytest.skip("Current Windows token lacks symbolic-link creation privilege (WinError 1314)")
        raise
    with pytest.raises(ValueError, match="路径"):
        jobs.create_job(link / "jobs", "selfcheck")


def test_missing_exit_code_cannot_be_recovered_as_success(tmp_path):
    jobs.write_once(tmp_path / "result.json", {"ok": True, "command": "selfcheck"})
    result, code = jobs.read_result(tmp_path)
    assert code == 1 and not result["ok"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ctypes ShellExecuteEx protocol")
def test_windows_shell_execute_visible_runas_waits_and_closes_handle(tmp_path, monkeypatch):
    from types import SimpleNamespace
    calls = []
    request, digest = jobs.create_job(tmp_path / "任务 with spaces" / "jobs", "backup", serial_sha256="a" * 64)
    def shell_execute(pointer):
        info = pointer._obj
        assert info.lpVerb == "runas" and info.nShow == 1
        assert "--request-sha256 " + digest in info.lpParameters
        assert '"' in info.lpParameters and str(request) in info.lpParameters
        assert info.fMask & 0x40
        info.hProcess = 123
        calls.append("launched")
        return 1
    def wait(handle, milliseconds):
        assert handle == 123 and milliseconds == 0xFFFFFFFF
        calls.append("waited")
        return 0
    def exit_code(handle, pointer):
        pointer._obj.value = 0
        return 1
    def close(handle):
        assert handle == 123
        calls.append("closed")
        return 1
    shell = SimpleNamespace(ShellExecuteExW=shell_execute)
    kernel = SimpleNamespace(WaitForSingleObject=wait, GetExitCodeProcess=exit_code, CloseHandle=close)
    monkeypatch.setattr(jobs.ctypes, "WinDLL", lambda name, **kwargs: shell if name == "shell32" else kernel)
    assert jobs.launch_elevated(request, digest) == 0
    assert calls == ["launched", "waited", "closed"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ctypes ShellExecuteEx cancellation protocol")
def test_windows_shell_execute_cancel_never_waits(tmp_path, monkeypatch):
    from types import SimpleNamespace
    request, digest = jobs.create_job(tmp_path / "jobs", "backup", serial_sha256="a" * 64)
    def rejected(pointer):
        return 0
    def forbidden(*args):
        pytest.fail("cancelled UAC must not wait, query exit status or close a nonexistent handle")
    shell = SimpleNamespace(ShellExecuteExW=rejected)
    kernel = SimpleNamespace(WaitForSingleObject=forbidden, GetExitCodeProcess=forbidden, CloseHandle=forbidden)
    monkeypatch.setattr(jobs.ctypes, "WinDLL", lambda name, **kwargs: shell if name == "shell32" else kernel)
    monkeypatch.setattr(jobs.ctypes, "get_last_error", lambda: 1223)
    with pytest.raises(jobs.ElevationCancelled):
        jobs.launch_elevated(request, digest)
