#!/usr/bin/env python3
"""run_tests.py — one-shot offline test runner for round7/v4/stage2 (V4 full combo port).

No root, no camera, no /dev, no USB.  Runs:
  1. syntax check of driver / abi / mock / probe tests
  2. stage2_driver.py selftest             -> evidence/selftest.txt (+json)
  3. stage2_driver.py check                -> evidence/check.txt (+json)
  4. clang x86_64 host_test (C logic)      -> evidence/host_test.txt
  5. tests/test_worker_host.py             -> evidence/test_worker_host.txt
     (a7apwrite.c host-shim incl. remount rw->ro, V4 appFw 64/697, failure
     branches, reports)
  6. tests/test_remount_probe_host.py      -> evidence/test_remount_probe_host.txt
     (a7remountprobe.c host-shim: all probe outcomes)
  7. tests/test_driver_mock.py             -> evidence/test_driver_mock.txt
     (driver end-to-end mock camera incl. V4 install/rollback, remount-probe,
     remount failures)
  8. tools/verify_stage2_elf.py            -> evidence/verify_stage2_elf.json
     (independent ELF/syscall/path audit of BOTH workers)
  9. SHA256SUMS -c (if present)

Exit 0 only if every step passes.  Captured output -> evidence/run_tests.txt.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
EVID = STAGE2 / "evidence"
BUILD = STAGE2 / "build"
PY = sys.executable

STEPS: list[tuple[str, list[str], str]] = []


def run_step(name: str, cmd: list[str], out_name: str, *, cwd: Path = STAGE2) -> bool:
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    text = proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr.strip() else "")
    (EVID / out_name).write_text(text + f"\n[exit={proc.returncode}]\n", encoding="utf-8")
    tail = "\n".join(text.strip().splitlines()[-4:])
    print(f"\n=== [{name}] {tail}", flush=True)
    ok = proc.returncode == 0
    print(f"=== [{name}] {'PASS' if ok else 'FAIL'} ({time.time() - t0:.1f}s, {out_name})",
          flush=True)
    return ok


def main() -> int:
    BUILD.mkdir(exist_ok=True)
    EVID.mkdir(exist_ok=True)
    results: list[tuple[str, bool]] = []

    def step(name, cmd, out_name, cwd=STAGE2):
        ok = run_step(name, cmd, out_name, cwd=cwd)
        results.append((name, ok))
        return ok

    # 1) syntax
    step("syntax", [PY, "-c",
                    "import ast; [ast.parse(open(f, encoding='utf-8').read()) for f in "
                    "('stage2_driver.py','stage2_abi.py',"
                    "'tests/mock_camera.py','tests/test_remount_probe_host.py',"
                    "'tests/test_driver_mock.py','tests/test_worker_host.py',"
                    "'tests/run_tests.py')]; print('syntax OK')"],
         "syntax.txt")

    # 2) driver selftest (+ JSON report)
    step("selftest", [PY, "stage2_driver.py", "selftest",
                      "--report", str(EVID / "selftest.json")], "selftest.txt")

    # 3) offline check
    step("check", [PY, "stage2_driver.py", "check",
                   "--report", str(EVID / "check.json")], "check.txt")

    # 4) C logic host_test
    cmd = ["clang", "-O2", "-Wall", "-Wextra", "-DA7AP_HOST_SHIM",
           "-I", str(STAGE2), "-I", str(HERE),
           "-o", str(BUILD / "host_test"),
           str(HERE / "host_test.c"), str(HERE / "a7ap_host_shim.c"),
           str(STAGE2 / "a7apwrite.c")]
    if step("build_host_test", cmd, "build_host_test.txt"):
        step("host_test", [str(BUILD / "host_test")], "host_test.txt")

    # 5) worker host-shim end-to-end (real UXC + real 100 MB appFw)
    step("test_worker_host", [PY, str(HERE / "test_worker_host.py")],
         "test_worker_host.log")

    # 6) remount probe host-shim (a7remountprobe.c)
    step("test_remount_probe_host", [PY, str(HERE / "test_remount_probe_host.py")],
         "test_remount_probe_host.log")

    # 7) driver mock-camera end-to-end
    step("test_driver_mock", [PY, str(HERE / "test_driver_mock.py")],
         "test_driver_mock.log")

    # 8) ELF/syscall audit (both workers)
    step("verify_stage2_elf", [PY, "tools/verify_stage2_elf.py",
                               "--json", str(EVID / "verify_stage2_elf.json")],
         "verify_stage2_elf.txt")

    # 9) SHA256SUMS self-check (only when the file exists)
    sums = STAGE2 / "SHA256SUMS"
    if sums.is_file():
        proc = subprocess.run(["shasum", "-a", "256", "-c", "SHA256SUMS"],
                              cwd=str(STAGE2), capture_output=True, text=True)
        text = proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr.strip() else "")
        (EVID / "sha256sums_check.txt").write_text(text + f"\n[exit={proc.returncode}]\n",
                                                   encoding="utf-8")
        ok = proc.returncode == 0
        results.append(("SHA256SUMS -c", ok))
        print(f"\n=== [SHA256SUMS -c] {'PASS' if ok else 'FAIL'} ({len(text.splitlines())} lines)")
    else:
        print("\n=== [SHA256SUMS -c] SKIP (not present yet)")

    passed = sum(1 for _n, ok in results if ok)
    summary = "\n".join([
        "== round7/v4/stage2 run_tests (V4, studio211 only) ==",
        *[f"{'PASS' if ok else 'FAIL'}  {name}" for name, ok in results],
        "",
        f"steps: {passed}/{len(results)} PASS",
        "RESULT: " + ("PASS" if passed == len(results) else "FAIL"),
    ]) + "\n"
    (EVID / "run_tests.txt").write_text(summary, encoding="utf-8")
    print("\n" + summary)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
