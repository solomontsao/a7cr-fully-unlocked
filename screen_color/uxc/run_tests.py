#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — run the offline V4-B `_f` UXC checks (no camera, no root).

Runs (all read-only / no writes to candidates):
  1. build_uxc_f.py --check          (fresh rebuild == on-disk candidates/labels/evidence)
  2. audit_uxc_f.py --no-write       (independent UXC audit: 67 checks)
  3. ext2_hints.py --check           (fresh ext2 hint derivation == on-disk hints/evidence)
  4. audit_stage2_hints.py --no-write (independent ext2 audit: 30 checks)

Writes evidence/run_tests.txt (deterministic); exits non-zero on any failure.
SHA256SUMS is checked separately with `shasum -a 256 -c SHA256SUMS` (its output
is recorded in evidence/sha256sums_check.txt, which is not itself listed in
SHA256SUMS to avoid a circular dependency).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = [
    ("build_uxc_f.py --check",
     [sys.executable, "-B", "build_uxc_f.py", "--check"], "CHECK OK"),
    ("audit_uxc_f.py --no-write",
     [sys.executable, "-B", "audit_uxc_f.py", "--no-write"], "SUMMARY: 67 PASS, 0 FAIL"),
    ("ext2_hints.py --check",
     [sys.executable, "-B", "ext2_hints.py", "--check"], "CHECK OK"),
    ("audit_stage2_hints.py --no-write",
     [sys.executable, "-B", "audit_stage2_hints.py", "--no-write"], "SUMMARY: 30 PASS, 0 FAIL"),
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run V4-B `_f` UXC offline tests")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)
    lines = ["V4-B `_f` UXC offline tests (task-109)", ""]
    # ensure we run from this directory and resolve the workspace as parent chain
    ws = str(HERE.parents[4])
    ok_all = True
    for name, cmd, expect in TESTS:
        full = cmd + ["--ws", ws] if "--ws" not in cmd else cmd
        proc = subprocess.run(full, cwd=str(HERE), capture_output=True, text=True)
        out = (proc.stdout or "") + (proc.stderr or "")
        ok = proc.returncode == 0 and expect in out
        ok_all = ok_all and ok
        lines.append(f"[{'PASS' if ok else 'FAIL'}] {name} :: exit {proc.returncode}, expected {expect!r}")
        if not ok:
            lines.append("--- output tail ---")
            lines.extend(out.splitlines()[-15:])
    lines.append("")
    lines.append(f"ALL TESTS {'PASS' if ok_all else 'FAIL'} ({sum(1 for _ in TESTS)}/{len(TESTS)})")
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if not args.no_write:
        (HERE / "evidence").mkdir(exist_ok=True)
        (HERE / "evidence/run_tests.txt").write_text(text, encoding="utf-8")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
