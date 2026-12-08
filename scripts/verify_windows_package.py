"""Exercise the frozen Windows Task Runner and GUI without UAC or camera IO.

All engine requests are offline selfcheck. Negative requests must be rejected
before engine startup. Evidence includes actual process output and job receipts.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "engine")]
from windows_jobs import DEVICE_ACTIONS, assert_plain_path, create_job, read_result


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path: Path, value) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def snapshot(folder: Path) -> dict:
    result = {}
    for path in sorted(folder.rglob("*")):
        assert_plain_path(path)
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = {"bytes": path.stat().st_size, "sha256": digest(path)}
    return result


def verify(app: Path, output: Path) -> dict:
    app = assert_plain_path(app)
    output = assert_plain_path(output)
    if output.exists():
        raise FileExistsError("Choose a new evidence directory: " + str(output))
    output.mkdir(parents=True)
    report = {
        "schema": "a7cr-studio/windows-package-integration/1",
        "utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(), "python": sys.version,
        "app_directory": str(app), "ok": False,
        "camera_io": False, "usb_device_enumeration": False, "uac_requested": False,
        "hardware_acceptance": "pending", "checks": [], "processes": [],
    }
    runner = app / "A7CR Task Runner.exe"
    gui = app / "A7CR Firmware Studio.exe"
    engine = app / "A7CR Engine.exe"
    temporary = None

    def process(name: str, args: list[str], expected: int, timeout: int = 180):
        row = {"name": name, "command": args, "expected_returncode": expected}
        try:
            result = subprocess.run(args, cwd=app, stdin=subprocess.DEVNULL, capture_output=True,
                                    env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"),
                                    shell=False, timeout=timeout)
            stdout, stderr = result.stdout, result.stderr
            row.update(returncode=result.returncode, expected_returncode_matched=result.returncode == expected)
        except subprocess.TimeoutExpired as error:
            stdout, stderr = error.stdout or b"", error.stderr or b""
            row.update(returncode=None, expected_returncode_matched=False, timeout_seconds=timeout)
        except Exception as error:
            stdout, stderr = b"", str(error).encode("utf-8", "replace")
            row.update(returncode=None, expected_returncode_matched=False, launch_error=str(error))
        (output / (name + ".stdout.txt")).write_bytes(stdout)
        (output / (name + ".stderr.txt")).write_bytes(stderr)
        row["stdout_file"] = name + ".stdout.txt"
        row["stderr_file"] = name + ".stderr.txt"
        try:
            row["stdout"] = stdout.decode("utf-8", "strict")
            row["stderr"] = stderr.decode("utf-8", "strict")
            row["utf8_valid"] = "\ufffd" not in row["stdout"] and "\ufffd" not in row["stderr"]
        except UnicodeDecodeError as error:
            row["stdout"] = stdout.decode("utf-8", "replace")
            row["stderr"] = stderr.decode("utf-8", "replace")
            row["utf8_valid"] = False
            row["encoding_error"] = str(error)
        report["processes"].append(row)
        save(output / (name + ".process.json"), row)
        require(row["expected_returncode_matched"], name + " returned an unexpected exit code; inspect saved process output")
        require(row["utf8_valid"], name + " output is not valid UTF-8 or contains replacement characters")
        return row

    def check(name: str, function):
        try:
            details = function()
            report["checks"].append({"name": name, "passed": True, "details": details})
        except Exception as error:
            report["checks"].append({"name": name, "passed": False, "error": str(error),
                                     "traceback": traceback.format_exc()})

    def runner_args(request: Path, request_digest: str) -> list[str]:
        return [str(runner), "--request", str(request), "--request-sha256", request_digest]

    try:
        for executable in (runner, gui, engine):
            assert_plain_path(executable, regular=True)
        report["executables"] = {path.name: {"bytes": path.stat().st_size, "sha256": digest(path)}
                                 for path in (runner, gui, engine)}
        temporary = tempfile.TemporaryDirectory(prefix="a7cr-frozen-package-")
        temporary_root = assert_plain_path(Path(temporary.name))
        jobs_root = temporary_root / "jobs with spaces 中文"
        request, request_digest = create_job(jobs_root, "selfcheck")
        from windows_permissions import expanded_path
        report["task_root_paths"] = {"requested": str(jobs_root), "expanded": str(expanded_path(jobs_root)),
                                     "same_file": jobs_root.samefile(expanded_path(jobs_root))}
        require(report["task_root_paths"]["same_file"], "Expanded task path does not identify the same directory")
        success_job = request.parent

        def roundtrip():
            require(digest(request) == request_digest, "Created request digest differs")
            process("runner-selfcheck", runner_args(request, request_digest), 0)
            required = {"request.json", "runner-attempt.json", "engine.log", "engine-stdout.json",
                        "engine-exit-code.txt", "result.json", "exit-code.txt"}
            require(required.issubset({p.name for p in success_job.iterdir()}), "Required job receipts are missing")
            result, code = read_result(success_job)
            engine_result = json.loads((success_job / "engine-stdout.json").read_text(encoding="utf-8-sig"))
            engine_code = int((success_job / "engine-exit-code.txt").read_text(encoding="utf-8").strip())
            require(code == 0 and engine_code == 0, "Runner or engine receipt exit code differs from zero")
            require(result.get("ok") is True and result.get("command") == "selfcheck", "Runner did not complete offline selfcheck")
            require(result == engine_result, "Runner result differs from the actual frozen engine JSON")
            require(result.get("details", {}).get("camera_io") is False, "Engine selfcheck did not explicitly report camera_io=false")
            require(all(row.get("device_enumeration") is False for row in result["details"].get("checks", []) if "runtime" in row),
                    "Runtime selfcheck unexpectedly enumerated devices")
            require(digest(request) == request_digest, "Execution modified its pinned request")
            return {"runner_exit_code": code, "engine_exit_code": engine_code, "result_matches_engine": True,
                    "request_sha256": request_digest, "receipt_manifest": snapshot(success_job)}

        check("runner_selfcheck_roundtrip", roundtrip)

        def replay():
            require((success_job / "runner-attempt.json").is_file(), "Initial run never claimed the task; replay check is unavailable")
            before = snapshot(success_job)
            process("runner-replay", runner_args(request, request_digest), 1)
            after = snapshot(success_job)
            require(before == after, "Replay modified the original task files")
            return {"exit_code": 1, "all_original_files_unchanged": True, "before": before, "after": after}

        check("runner_replay_rejected_without_mutation", replay)

        def bad_digest():
            bad_request, _ = create_job(jobs_root, "selfcheck")
            before = snapshot(bad_request.parent)
            process("runner-bad-sha256", runner_args(bad_request, "0" * 64), 1)
            require(before == snapshot(bad_request.parent), "Bad-digest request created an attempt or engine output")
            require(set(before) == {"request.json"}, "Bad-digest test directory was not fresh")
            return {"exit_code": 1, "attempt_created": False, "engine_output_created": False}

        check("runner_bad_sha256_rejected_before_engine", bad_digest)

        def unknown_command():
            unknown_request, _ = create_job(jobs_root, "selfcheck")
            value = json.loads(unknown_request.read_text(encoding="utf-8"))
            value["command"] = "not-an-allowed-command"
            unknown_request.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            altered_digest = digest(unknown_request)
            before = snapshot(unknown_request.parent)
            process("runner-unknown-command", runner_args(unknown_request, altered_digest), 1)
            require(before == snapshot(unknown_request.parent), "Unknown command created an attempt or engine output")
            require(set(before) == {"request.json"}, "Unknown-command test directory was not fresh")
            return {"exit_code": 1, "digest_valid_but_command_rejected": True,
                    "attempt_created": False, "engine_output_created": False}

        check("runner_unknown_command_rejected_before_engine", unknown_command)

        def gui_smoke():
            smoke_path = output / "gui-smoke.json"
            process("gui-smoke", [str(gui), "--smoke-test", "--report", str(smoke_path)], 0)
            result = json.loads(smoke_path.read_text(encoding="utf-8-sig"))
            require(result.get("ok") is True, "GUI smoke reported failure")
            require(result.get("device_buttons_disabled_without_camera") is True, "GUI enabled device operations without a camera")
            for name in ("camera_io", "privilege_requested", "automatic_device_identification"):
                require(result.get(name) is False, "GUI startup unexpectedly enabled " + name)
            actions = result.get("actions", {})
            require(all(actions.get(name, {}).get("enabled") is False for name in DEVICE_ACTIONS),
                    "GUI device-action map is incomplete or enables a device action")
            require(actions.get("selfcheck", {}).get("enabled") is True, "Offline software check is unavailable")
            require(len(result.get("tabs", [])) == 4, "GUI did not construct the expected four pages")
            require(result.get("scrollable_page_count") == 4 and result.get("log_accessible") is True,
                    "Scrollable pages or the log window are unavailable")
            layout = result.get("layout", [])
            require({row.get("size") for row in layout} == {"default", "minimum"}, "GUI did not exercise default and minimum sizes")
            require(all(all(row.get(key) is True for key in ("all_controls_reachable", "power_confirmation_reachable",
                        "status_visible", "progress_visible", "log_button_visible")) for row in layout),
                    "GUI controls, confirmation or status are clipped at an exercised size")
            return result

        check("gui_starts_offline_with_device_actions_disabled", gui_smoke)
        report["ok"] = len(report["checks"]) == 5 and all(row["passed"] for row in report["checks"])
        shutil.copytree(jobs_root, output / "job-receipts")
        save(output / "job-receipts-manifest.json", snapshot(output / "job-receipts"))
    except Exception as error:
        report["fatal_error"] = str(error)
        report["traceback"] = traceback.format_exc()
        report["ok"] = False
        if temporary is not None and (Path(temporary.name) / "jobs with spaces 中文").is_dir() and not (output / "job-receipts").exists():
            shutil.copytree(Path(temporary.name) / "jobs with spaces 中文", output / "job-receipts")
    finally:
        if temporary is not None:
            try:
                temporary.cleanup()
            except OSError as error:
                report["temporary_cleanup_error"] = str(error)
        save(output / "result.json", report)
    return report


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        parser.error("This verifier must run on Windows against actual Windows executables.")
    result = verify(args.app_dir.absolute(), args.output.absolute())
    print(json.dumps({"ok": result["ok"], "checks": [{"name": row["name"], "passed": row["passed"]} for row in result["checks"]],
                      "evidence": str(args.output.absolute()), "camera_io": False, "uac_requested": False}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
