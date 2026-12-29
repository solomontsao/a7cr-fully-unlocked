#!/usr/bin/env python3
"""test_remount_probe_host.py — x86_64 host-shim tests of a7remountprobe.c.

Builds build/host_runner_probe from the SAME a7remountprobe.c that becomes
a7remountprobe.so, runs it against a temp root with a mock /proc/mounts, and
checks the A7S2M001 report for the success path + every failure branch:

  P1  success: ro -> rw (verified) -> O_RDWR appFw open OK -> ro (verified)
      -> O_RDWR appFw open EROFS again; report kind=probe status=OK; flags
      0xc10 / 0xc11; /proc/mounts restored exactly; target untouched
  P2  mount rw fails EPERM -> RW_FAILED, rw_errno=1, no open probe, ro retry
  P3  mount rw "succeeds" but state unchanged -> RW_VERIFY_FAILED
  P4  ro restore fails EPERM -> RO_FAILED (mounts left rw), open probe skipped
  P5  ro restore noop -> RO_VERIFY_FAILED
  P6  bad probe request (magic / length / version) -> BAD_REQUEST, no mount
  P7  euid != 0 -> EUID, no mount
  P8  /proc/mounts missing -> MOUNTS_UNREADABLE errno 2
  P9  no /usr line -> USR_NOT_FOUND, no mount
  P10 appFw missing -> OPEN_RW_FAILED errno 2, ro still restored
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
sys.path.insert(0, str(STAGE2))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402

BUILD = STAGE2 / "build"
RUNNER = BUILD / "host_runner_probe"
MOUNTS_LINE_RO = "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0"
MOUNTS_LINE_RW = "/dev/nflasha15 /usr ext2 rw,nodiratime,noatime,sync 0 0"
TARGET = "usr/lib/appFw.so"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_runner() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    cmd = ["clang", "-O2", "-Wall", "-Wextra", "-DA7AP_HOST_SHIM",
           "-I", str(STAGE2), "-I", str(HERE),
           "-o", str(RUNNER),
           str(HERE / "host_runner.c"), str(HERE / "a7ap_host_shim.c"),
           str(STAGE2 / "a7remountprobe.c")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise SystemExit("host_runner_probe build failed")
    if proc.stderr.strip():
        print(proc.stderr.strip())


def make_root(base: Path) -> Path:
    root = base / "root"
    (root / "usr/lib").mkdir(parents=True, exist_ok=True)
    (root / "tmp/jiritsu").mkdir(parents=True, exist_ok=True)
    (root / "proc").mkdir(parents=True, exist_ok=True)
    (root / TARGET).write_bytes(bytes((i * 37 + 11) & 0xFF for i in range(4096)))
    (root / "proc/mounts").write_text(MOUNTS_LINE_RO + "\n")
    (root / "tmp/jiritsu/a7cr.s2.request").write_bytes(A.build_probe_request())
    (root / "tmp/jiritsu/libJit.so").write_bytes(b"dummy")
    return root


def run_probe(root: Path, *fault_args: str):
    proc = subprocess.run([str(RUNNER), str(root), *fault_args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"host_runner_probe rc={proc.returncode}: {proc.stderr}")
    p = root / "tmp/jiritsu/a7cr.s2.remount"
    raw = p.read_bytes() if p.exists() else b""
    return A.parse_remount_report(raw), raw


def mounts_text(root: Path) -> str:
    return (root / "proc/mounts").read_text().strip()


def main() -> int:
    checks: list[dict] = []

    def ck(name, ok, detail=""):
        checks.append({"id": name, "ok": bool(ok), "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + name
              + (("  :: " + str(detail)) if detail else ""))
        return bool(ok)

    t0 = time.time()
    print("== A7CR rprime/stage2 (stage2-remount) probe host-shim tests (x86_64; temp copies only) ==",
          flush=True)
    build_runner()
    ck("host_runner_probe built", RUNNER.is_file(), str(RUNNER))

    with tempfile.TemporaryDirectory(prefix="a7cr_rm_probe_") as td:
        base = Path(td)

        # ---- P1 success --------------------------------------------------
        print("\n--- P1 success: ro -> rw -> open OK -> ro -> open EROFS ---",
              flush=True)
        root = make_root(base / "p1")
        before_sha = sha((root / TARGET).read_bytes())
        rep, raw = run_probe(root)
        ck("P1 report A7S2M001 896 B", rep is not None and len(raw) == A.RM_SIZE,
           len(raw))
        ck("P1 kind=probe / status=OK",
           rep is not None and rep["kind"] == A.RM_KIND_PROBE
           and rep["status"] == A.RM_ST_OK and rep["status_name"] == "OK",
           rep and (rep["kind"], rep["status_name"]))
        ck("P1 initial_ro=1, usr_found=1, rw/ro attempted+verified+errno 0",
           rep is not None and rep["usr_found"] == 1 and rep["initial_ro"] == 1
           and rep["rw_attempted"] == 1 and rep["rw_errno"] == 0
           and rep["rw_verified"] == 1 and rep["ro_attempted"] == 1
           and rep["ro_errno"] == 0 and rep["ro_verified"] == 1,
           rep and (rep["initial_ro"], rep["rw_errno"], rep["ro_errno"]))
        ck("P1 O_RDWR open probe: ok while rw (0), EROFS(30) after ro",
           rep is not None and rep["open_rw_attempted"] == 1
           and rep["open_rw_errno"] == 0
           and rep["open_ro_attempted"] == 1 and rep["open_ro_errno"] == 30,
           rep and (rep["open_rw_errno"], rep["open_ro_errno"]))
        ck("P1 report lines: before ro / after-rw rw / after-ro ro",
           rep is not None and rep["before_line"] == MOUNTS_LINE_RO
           and rep["after_rw_line"] == MOUNTS_LINE_RW
           and rep["after_ro_line"] == MOUNTS_LINE_RO,
           rep and (rep["before_line"], rep["after_rw_line"], rep["after_ro_line"]))
        ck("P1 flags preserve nodiratime/noatime/sync: rw 0xc10 / ro 0xc11",
           rep is not None and rep["rw_flags"] == 0xC10
           and rep["ro_flags"] == 0xC11,
           rep and (hex(rep["rw_flags"]), hex(rep["ro_flags"])))
        ck("P1 probe contract checks pass",
           rep is not None and all(ok for _i, ok, _d in A.check_remount_report(
               rep, kind=A.RM_KIND_PROBE)))
        ck("P1 /proc/mounts restored to ro exactly",
           mounts_text(root) == MOUNTS_LINE_RO, mounts_text(root))
        ck("P1 appFw content untouched",
           sha((root / TARGET).read_bytes()) == before_sha)
        ck("P1 self-unlink libJit.so", not (root / "tmp/jiritsu/libJit.so").exists())

        # ---- P2 mount rw EPERM -> RW_FAILED -----------------------------
        print("\n--- P2 mount rw EPERM -> RW_FAILED ---", flush=True)
        root = make_root(base / "p2")
        rep, _ = run_probe(root, "--fail-mount-at", "1")
        ck("P2 status RW_FAILED, rw_errno=1, rw_verified=0",
           rep is not None and rep["status"] == A.RM_ST_RW_FAILED
           and rep["rw_errno"] == 1 and rep["rw_verified"] == 0,
           rep and (rep["status_name"], rep["rw_errno"], rep["rw_verified"]))
        ck("P2 no O_RDWR open probe attempted after rw fail",
           rep is not None and rep["open_rw_attempted"] == 0
           and rep["open_ro_attempted"] == 0,
           rep and (rep["open_rw_attempted"], rep["open_ro_attempted"]))
        ck("P2 ro restore still attempted (call #2 ok now)",
           rep is not None and rep["ro_attempted"] == 1
           and rep["ro_errno"] == 0 and rep["ro_verified"] == 1,
           rep and (rep["ro_errno"], rep["ro_verified"]))
        ck("P2 contract checks reject it",
           rep is not None and not all(ok for _i, ok, _d in A.check_remount_report(
               rep, kind=A.RM_KIND_PROBE)))

        # ---- P3 mount noop -> RW_VERIFY_FAILED ---------------------------
        print("\n--- P3 mount rw noop -> RW_VERIFY_FAILED ---", flush=True)
        root = make_root(base / "p3")
        rep, _ = run_probe(root, "--mount-noop-at", "1")
        ck("P3 status RW_VERIFY_FAILED, rw_errno=0, rw_verified=0",
           rep is not None and rep["status"] == A.RM_ST_RW_VERIFY_FAILED
           and rep["rw_errno"] == 0 and rep["rw_verified"] == 0,
           rep and (rep["status_name"], rep["rw_errno"], rep["rw_verified"]))
        ck("P3 no open probe after unverified rw",
           rep is not None and rep["open_rw_attempted"] == 0)
        ck("P3 ro restored by the retry call",
           rep is not None and rep["ro_attempted"] == 1
           and rep["ro_verified"] == 1)

        # ---- P4 ro restore EPERM -> RO_FAILED ----------------------------
        print("\n--- P4 ro restore EPERM -> RO_FAILED ---", flush=True)
        root = make_root(base / "p4")
        rep, _ = run_probe(root, "--fail-mount-at", "2")
        ck("P4 status RO_FAILED, ro_errno=1, ro_verified=0; rw+open ok",
           rep is not None and rep["status"] == A.RM_ST_RO_FAILED
           and rep["ro_errno"] == 1 and rep["ro_verified"] == 0
           and rep["rw_verified"] == 1 and rep["open_rw_errno"] == 0,
           rep and (rep["status_name"], rep["ro_errno"]))
        ck("P4 after-ro open probe skipped (ro not restored)",
           rep is not None and rep["open_ro_attempted"] == 0)
        ck("P4 mock /proc/mounts left rw",
           mounts_text(root) == MOUNTS_LINE_RW, mounts_text(root))

        # ---- P5 ro noop -> RO_VERIFY_FAILED -----------------------------
        print("\n--- P5 ro restore noop -> RO_VERIFY_FAILED ---", flush=True)
        root = make_root(base / "p5")
        rep, _ = run_probe(root, "--mount-noop-at", "2")
        ck("P5 status RO_VERIFY_FAILED, ro_errno=0, ro_verified=0",
           rep is not None and rep["status"] == A.RM_ST_RO_VERIFY_FAILED
           and rep["ro_errno"] == 0 and rep["ro_verified"] == 0,
           rep and (rep["status_name"], rep["ro_errno"], rep["ro_verified"]))

        # ---- P6 bad probe request -> BAD_REQUEST ------------------------
        print("\n--- P6 bad probe request -> BAD_REQUEST ---", flush=True)
        for label, payload in (("bad-magic", b"XXXXW001" + (1).to_bytes(4, "little")
                               + (0).to_bytes(4, "little")),
                               ("short", b"A7RPW001"),
                               ("bad-version", b"A7RPW001" + (2).to_bytes(4, "little")
                                + (0).to_bytes(4, "little")),
                               ("bad-flags", b"A7RPW001" + (1).to_bytes(4, "little")
                                + (1).to_bytes(4, "little"))):
            root = make_root(base / f"p6_{label}")
            (root / "tmp/jiritsu/a7cr.s2.request").write_bytes(payload)
            rep, _ = run_probe(root)
            ck(f"P6 {label} -> BAD_REQUEST, no mount call",
               rep is not None and rep["status"] == A.RM_ST_BAD_REQUEST
               and rep["rw_attempted"] == 0 and rep["ro_attempted"] == 0
               and mounts_text(root) == MOUNTS_LINE_RO,
               rep and (rep["status_name"], rep["rw_attempted"]))

        # ---- P7 euid != 0 -> EUID ---------------------------------------
        print("\n--- P7 euid != 0 -> EUID ---", flush=True)
        root = make_root(base / "p7")
        rep, _ = run_probe(root, "--euid", "1000")
        ck("P7 status EUID, euid recorded 1000, no mount call",
           rep is not None and rep["status"] == A.RM_ST_EUID
           and rep["euid"] == 1000 and rep["rw_attempted"] == 0,
           rep and (rep["status_name"], rep["euid"]))
        ck("P7 mounts untouched ro", mounts_text(root) == MOUNTS_LINE_RO)

        # ---- P8 /proc/mounts missing -> MOUNTS_UNREADABLE ---------------
        print("\n--- P8 /proc/mounts missing -> MOUNTS_UNREADABLE ---", flush=True)
        root = make_root(base / "p8")
        (root / "proc/mounts").unlink()
        rep, _ = run_probe(root)
        ck("P8 status MOUNTS_UNREADABLE, mounts_read_errno=2",
           rep is not None and rep["status"] == A.RM_ST_MOUNTS_UNREADABLE
           and rep["mounts_read_errno"] == 2 and rep["usr_found"] == 0,
           rep and (rep["status_name"], rep["mounts_read_errno"]))
        ck("P8 no mount call", rep is not None and rep["rw_attempted"] == 0)

        # ---- P9 no /usr line -> USR_NOT_FOUND ---------------------------
        print("\n--- P9 no /usr line -> USR_NOT_FOUND ---", flush=True)
        root = make_root(base / "p9")
        (root / "proc/mounts").write_text("/dev/nflasha10 /tmp vfat rw 0 0\n")
        rep, _ = run_probe(root)
        ck("P9 status USR_NOT_FOUND, usr_found=0, no mount call",
           rep is not None and rep["status"] == A.RM_ST_USR_NOT_FOUND
           and rep["usr_found"] == 0 and rep["rw_attempted"] == 0,
           rep and (rep["status_name"], rep["usr_found"]))

        # ---- P10 appFw missing -> OPEN_RW_FAILED ------------------------
        print("\n--- P10 appFw missing -> OPEN_RW_FAILED ---", flush=True)
        root = make_root(base / "p10")
        (root / TARGET).unlink()
        rep, _ = run_probe(root)
        ck("P10 status OPEN_RW_FAILED, open_rw_errno=2 (ENOENT)",
           rep is not None and rep["status"] == A.RM_ST_OPEN_RW_FAILED
           and rep["open_rw_attempted"] == 1 and rep["open_rw_errno"] == 2,
           rep and (rep["status_name"], rep["open_rw_errno"]))
        ck("P10 ro restore still happens + verified",
           rep is not None and rep["ro_attempted"] == 1
           and rep["ro_verified"] == 1 and rep["ro_errno"] == 0)
        ck("P10 mounts back to ro",
           mounts_text(root) == MOUNTS_LINE_RO, mounts_text(root))

    passed = sum(1 for c in checks if c["ok"])
    print(f"\ntest_remount_probe_host: {passed}/{len(checks)} PASS; "
          f"{time.time() - t0:.1f}s")
    print("RESULT:", "PASS" if passed == len(checks) else "FAIL")
    outp = STAGE2 / "evidence" / "test_remount_probe_host.txt"
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text("\n".join(
        f"{'PASS' if c['ok'] else 'FAIL'}  {c['id']}"
        + (f"  :: {c['detail']}" if c["detail"] else "") for c in checks)
        + f"\n\ntest_remount_probe_host: {passed}/{len(checks)} PASS\n",
        encoding="utf-8")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
