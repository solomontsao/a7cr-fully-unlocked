#!/usr/bin/env python3
"""run_mock_offline.py — explicit OFFLINE / MOCK end-to-end run of the V4 driver.

Runs the REAL stage2_driver.py CLI as a subprocess against the in-process mock
camera (`--test-mock-root`, x86_64 host-shim worker + cloned nflasha15 ext2
image).  NO camera, NO USB, NO root, NO real device I/O.

Outputs (both clearly marked MOCK / OFFLINE; never a substitute for a real run):
  out/v4-ap-mock-1/            install -> verify(candidate) -> rollback -> rollback-verify
  out/v4-ap-mock-zero-1/       zero-change -> verify(stock)
  evidence/mock_offline.txt    command + verdict summary (in SHA256SUMS)
  build/mock_v4/               cloned ext2 + mock root (excluded from sums)

The real-machine out dir is `out/v4-ap-install-1` (see RUNBOOK-STAGE2.md);
this script never creates or writes it.  `out/` is excluded from SHA256SUMS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
WS = STAGE2.parents[4]
sys.path.insert(0, str(STAGE2))
sys.path.insert(0, str(STAGE2 / "tests"))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402
import mock_camera as MC  # noqa: E402

DRIVER = STAGE2 / "stage2_driver.py"
NFLASHA15 = WS / "work" / "live" / "out" / "parts" / "nflasha15.bin"
RO_MOUNTS_LINE = "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0"
FILES = {
    "appfw": "usr/lib/appFw.so",
    "uxc_en": "usr/share/app/string_english_f.uxc",
    "uxc_zh": "usr/share/app/string_simplifiedchinese_f.uxc",
}
STOCK = {
    "appfw": STAGE2 / "build" / "stock_cache" / "appfw.bin",
    "uxc_en": STAGE2 / "stock" / "uxc_en.bin",
    "uxc_zh": STAGE2 / "stock" / "uxc_zh.bin",
}


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(4 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def ensure_host_runner() -> None:
    runner = STAGE2 / "build" / "host_runner"
    if runner.is_file():
        return
    cmd = ["clang", "-O2", "-Wall", "-Wextra", "-DA7AP_HOST_SHIM",
           "-I", str(STAGE2), "-I", str(STAGE2 / "tests"),
           "-o", str(runner),
           str(STAGE2 / "tests" / "host_runner.c"),
           str(STAGE2 / "tests" / "a7ap_host_shim.c"),
           str(STAGE2 / "a7apwrite.c")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("host_runner build failed:\n" + proc.stdout + proc.stderr)


def make_mock_root(root: Path) -> None:
    if root.exists():
        shutil.rmtree(root)
    (root / "usr/lib").mkdir(parents=True, exist_ok=True)
    (root / "usr/share/app").mkdir(parents=True, exist_ok=True)
    (root / "tmp/jiritsu").mkdir(parents=True, exist_ok=True)
    (root / "proc").mkdir(parents=True, exist_ok=True)
    (root / "proc/mounts").write_text(RO_MOUNTS_LINE + "\n", encoding="utf-8")
    for t, rel in FILES.items():
        shutil.copyfile(STOCK[t], root / rel)
    MC.rebuild_mock_image(NFLASHA15, root / "dev/cnflasha15")


def run_driver(args: list[str], log: Path) -> int:
    env = dict(os.environ)
    env.pop("S2_MOCK_OPTS", None)
    proc = subprocess.run([sys.executable, str(DRIVER), *args],
                          capture_output=True, text=True, env=env, timeout=900)
    log.write_text("# " + " ".join([sys.executable, str(DRIVER), *args]) + "\n\n"
                   + proc.stdout
                   + ("\n--- stderr ---\n" + proc.stderr if proc.stderr.strip() else "")
                   + f"\n[exit={proc.returncode}]\n", encoding="utf-8")
    return proc.returncode


def marker_text(flow: str, out: Path, verdicts: list[str], root: Path) -> str:
    return "\n".join([
        "# OFFLINE / MOCK RUN — NOT A CAMERA RUN",
        "",
        f"* flow: {flow}",
        f"* out dir: {out}",
        f"* mock root: {root} (host-shim a7apwrite.c + cloned nflasha15 ext2 image)",
        f"* driver: {DRIVER}",
        "* camera: **NONE** (no USB, no root, no real device I/O)",
        "* `--test-mock-root` mock mode; every step JSON has `mock`/`mock_mode` markers",
        "* `out/` is excluded from SHA256SUMS; do NOT cite this as a real-machine result",
        "",
        "## verdicts",
        *[f"* {v}" for v in verdicts],
        "",
        "Real-machine out dir (not created by this script): "
        "`out/v4-ap-install-1` — see RUNBOOK-STAGE2.md.",
        "",
    ])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--clean", action="store_true",
                    help="remove the two mock out dirs first if they already exist")
    ap.add_argument("--skip-zero", action="store_true",
                    help="only run the install/verify/rollback/rollback-verify flow")
    args = ap.parse_args(argv)

    ensure_host_runner()
    out_install = STAGE2 / "out" / "v4-ap-mock-1"
    out_zero = STAGE2 / "out" / "v4-ap-mock-zero-1"
    for d in (out_install, out_zero):
        if d.exists():
            if not args.clean:
                raise SystemExit(f"mock out dir exists (use --clean): {d}")
            shutil.rmtree(d)

    lines: list[str] = [
        "== round7/v4/stage2 OFFLINE/MOCK end-to-end run ==",
        f"driver: {DRIVER}",
        f"driver_sha256: {sha_file(DRIVER)}",
        f"manifest: {STAGE2 / 'stage2_manifest.json'}",
        f"manifest_sha256: {sha_file(STAGE2 / 'stage2_manifest.json')}",
        f"worker_sha256: {sha_file(STAGE2 / 'a7apwrite.so')}",
        "camera: NONE (mock only; --test-mock-root; host_runner shim + cloned ext2)",
        "",
    ]
    verdicts: list[str] = []
    ok = True

    # ---- flow 1: install -> verify(candidate) -> rollback -> rollback-verify
    root1 = STAGE2 / "build" / "mock_v4" / "install"
    make_mock_root(root1)
    out_install.mkdir(parents=True, exist_ok=False)
    steps1 = [
        ("write", ["write", "--plan", "install", "--wbi-drop",
                   "--out", str(out_install), "--test-mock-root", str(root1)]),
        ("verify", ["verify", "--expect", "candidate",
                    "--out", str(out_install), "--test-mock-root", str(root1)]),
        ("rollback", ["rollback", "--wbi-drop",
                      "--out", str(out_install), "--test-mock-root", str(root1)]),
        ("rollback-verify", ["rollback-verify",
                             "--out", str(out_install), "--test-mock-root", str(root1)]),
    ]
    for name, cmd in steps1:
        rc = run_driver(cmd, out_install / f"mock-{name}.log")
        verdicts.append(f"install-flow {name}: exit={rc}")
        lines.append(f"[install-flow] {name}: exit={rc}")
        ok = ok and rc == 0
    res1 = json.loads((out_install / "s2-result.json").read_text(encoding="utf-8"))
    lines.append(f"[install-flow] verdict={res1['verdict']} final_state={res1['final_state']} "
                 f"exit_code={res1['exit_code']} step_status={res1['step_status']}")
    verdicts.append(f"install-flow aggregate: verdict={res1['verdict']} "
                    f"final_state={res1['final_state']}")
    ok = ok and res1["verdict"] == "ROLLED_BACK" and res1["final_state"] == "stock"
    # root files must be stock again
    root_shas = {t: sha_file(root1 / rel) for t, rel in FILES.items()}
    stock_ok = all(root_shas[t] == A.TARGETS[t]["stock_sha256"] for t in FILES)
    lines.append(f"[install-flow] mock root after flow == stock: {stock_ok} "
                 f"({ {t: s[:12] for t, s in root_shas.items()} })")
    ok = ok and stock_ok
    (out_install / "MOCK-OFFLINE.md").write_text(
        marker_text("install -> verify(candidate) -> rollback -> rollback-verify",
                    out_install, verdicts, root1), encoding="utf-8")

    # ---- flow 2: zero-change -> verify(stock) (G1-AP style same-bytes drill)
    if not args.skip_zero:
        root2 = STAGE2 / "build" / "mock_v4" / "zero"
        make_mock_root(root2)
        out_zero.mkdir(parents=True, exist_ok=False)
        steps2 = [
            ("write", ["write", "--plan", "zero-change", "--wbi-drop",
                       "--out", str(out_zero), "--test-mock-root", str(root2)]),
            ("verify", ["verify", "--expect", "stock",
                        "--out", str(out_zero), "--test-mock-root", str(root2)]),
        ]
        for name, cmd in steps2:
            rc = run_driver(cmd, out_zero / f"mock-{name}.log")
            verdicts.append(f"zero-flow {name}: exit={rc}")
            lines.append(f"[zero-flow] {name}: exit={rc}")
            ok = ok and rc == 0
        res2 = json.loads((out_zero / "s2-result.json").read_text(encoding="utf-8"))
        lines.append(f"[zero-flow] verdict={res2['verdict']} final_state={res2['final_state']} "
                     f"exit_code={res2['exit_code']} step_status={res2['step_status']}")
        verdicts.append(f"zero-flow aggregate: verdict={res2['verdict']} "
                        f"final_state={res2['final_state']}")
        ok = ok and res2["verdict"] == "PASS" \
            and res2["final_state"] == "stock_after_zero_change"
        (out_zero / "MOCK-OFFLINE.md").write_text(
            marker_text("zero-change -> verify(stock)", out_zero, verdicts, root2),
            encoding="utf-8")

    lines += ["", f"mock offline run: {'PASS' if ok else 'FAIL'}"]
    text = "\n".join(lines) + "\n"
    ev = STAGE2 / "evidence" / "mock_offline.txt"
    ev.parent.mkdir(parents=True, exist_ok=True)
    ev.write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
