#!/usr/bin/env python3
"""test_worker_host.py — x86_64 host-shim end-to-end tests of a7apwrite.c (R′).

The SAME a7apwrite.c that builds a7apwrite.so is compiled with -DA7AP_HOST_SHIM
(POSIX syscall shim, paths redirected under a temp root) and driven through
build/host_runner.  No camera, no root, no /dev.

Four parts:
  A. synthetic 4 KiB file: sparse edit, rollback, zero-change, verify-only,
     before-sha / window-before / after-sha / readback / pwrite / fsync faults,
     euid, bad target/magic/fnv, overlap, uncovered growth, zero-change violation
  B. real UXC EN + ZH (V3 UXC reused by R′: 158,100 -> 158,972 /
     138,300 -> 139,172): variable-length
     install -> rollback, zero-change, grow rollback on pwrite/fsync/ftruncate/
     readback faults
  C. real Studio 2.11 appFw V4 candidate (99,960,744 B, 64 windows / 697 B):
     zero-change -> install -> rollback
  D. full three-target Stage2 sequence on one root: install all -> candidates,
     rollback all -> stock
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
WS = STAGE2.parents[4]
sys.path.insert(0, str(STAGE2))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402

BUILD = STAGE2 / "build"
RUNNER = BUILD / "host_runner"
WINDOWS = STAGE2 / "windows"
def _appfw_stock_path() -> Path:
    want = "10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a"
    for cand in (Path("/tmp/appFw.211.so"), STAGE2 / "build" / "stock_cache" / "appfw.bin"):
        if cand.is_file() and hashlib.sha256(cand.read_bytes()).hexdigest() == want:
            return cand
    return Path("/tmp/appFw.211.so")  # reported missing by the test


APPFW_STOCK = _appfw_stock_path()
APPFW_CAND = STAGE2 / "candidates" / "appFw-menu.so"
STOCK_UXC_EN = STAGE2 / "stock" / "uxc_en.bin"
STOCK_UXC_ZH = STAGE2 / "stock" / "uxc_zh.bin"
CAND_UXC_EN = STAGE2 / "candidates" / "uxc_en.uxc"
CAND_UXC_ZH = STAGE2 / "candidates" / "uxc_zh.uxc"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(4 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def build_runner() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    cmd = ["clang", "-O2", "-Wall", "-Wextra", "-DA7AP_HOST_SHIM",
           "-I", str(STAGE2), "-I", str(HERE),
           "-o", str(RUNNER),
           str(HERE / "host_runner.c"), str(HERE / "a7ap_host_shim.c"),
           str(STAGE2 / "a7apwrite.c")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise SystemExit("host_runner build failed")
    if proc.stderr.strip():
        print(proc.stderr.strip())


REL = {
    0: "usr/lib/appFw.so",
    1: "usr/share/app/string_english_f.uxc",
    2: "usr/share/app/string_simplifiedchinese_f.uxc",
}


def make_root(base: Path, files: dict[int, bytes]) -> Path:
    root = base / "root"
    for tid, rel in REL.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if tid in files:
            p.write_bytes(files[tid])
        elif not p.exists():
            p.write_bytes(b"")
    (root / "tmp" / "jiritsu").mkdir(parents=True, exist_ok=True)
    (root / "tmp" / "jiritsu" / "libJit.so").write_bytes(b"dummy")
    # stage2-remount: the mock /usr mount state the host shim reads (and
    # rewrites on mount(2) MS_REMOUNT); same flags as the real camera
    # (research/partitions/ap/02-ap-system-usr-rootfs.md §10.1).
    (root / "proc").mkdir(parents=True, exist_ok=True)
    (root / "proc" / "mounts").write_text(MOUNTS_LINE_RO + "\n")
    return root


MOUNTS_LINE_RO = "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0"
MOUNTS_LINE_RW = "/dev/nflasha15 /usr ext2 rw,nodiratime,noatime,sync 0 0"


def read_report(root: Path):
    p = root / "tmp" / "jiritsu" / "a7cr.s2.remount"
    raw = p.read_bytes() if p.exists() else b""
    return A.parse_remount_report(raw), raw


def mounts_text(root: Path) -> str:
    return (root / "proc" / "mounts").read_text().strip()


def run_request(root: Path, request: bytes, *fault_args: str) -> tuple[dict, bytes]:
    reqp = root / "tmp" / "jiritsu" / "a7cr.s2.request"
    resp = root / "tmp" / "jiritsu" / "a7cr.s2.result"
    reqp.write_bytes(request)
    if resp.exists():
        resp.unlink()
    proc = subprocess.run([str(RUNNER), str(root), *fault_args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"host_runner rc={proc.returncode}: {proc.stderr}")
    raw = resp.read_bytes() if resp.exists() else b""
    res = A.parse_result(raw)
    if res is None:
        raise SystemExit(f"bad result len={len(raw)} magic={raw[:8]!r}")
    return res, raw


def request_from_doc(doc: dict, *, mode: int = A.MODE_WRITE) -> bytes:
    wins = [(int(w["offset"]), bytes.fromhex(w["before_hex"]),
             bytes.fromhex(w["after_hex"])) for w in doc["windows"]]
    return A.build_request(
        target_id=doc["target_id"], windows=wins,
        file_size_before=doc["before_size"], file_size_after=doc["after_size"],
        expect_before_sha=doc["before_sha256"], expect_after_sha=doc["after_sha256"],
        mode=mode, flags=doc["flags"])


def load_win(variant: str, target: str, direction: str) -> dict:
    return json.loads((WINDOWS / f"{variant}-{target}-{direction}.json").read_text())


def main() -> int:
    checks: list[dict] = []

    def ck(name, ok, detail=""):
        checks.append({"id": name, "ok": bool(ok), "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + str(detail)) if detail else ""))
        return bool(ok)

    t0 = time.time()
    print("== A7CR Stage2 a7apwrite host-shim worker tests (x86_64; temp copies only) ==",
          flush=True)
    build_runner()
    ck("host_runner built", RUNNER.is_file(), str(RUNNER))

    with tempfile.TemporaryDirectory(prefix="a7cr_s2_host_") as td:
        base = Path(td)

        # ==================================================================
        # A. synthetic 4 KiB file (target 0)
        # ==================================================================
        print("\n--- A. synthetic 4096 B appFw-like file ---", flush=True)
        stock = bytes((i * 37 + 11) & 0xFF for i in range(4096))
        cand = bytearray(stock)
        cand[100:104] = b"\xde\xad\xbe\xef"
        cand[2000:2010] = b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a"
        cand = bytes(cand)
        wins = A.derive_windows(stock, cand, gap=0)
        ck("A derive: 2 windows, 14 changed bytes", len(wins) == 2 and
           sum(len(w["before"]) for w in wins) == 14, [len(w["before"]) for w in wins])
        wlist = [(w["offset"], w["before"], w["after"]) for w in wins]

        def syn_req(before, after, **kw):
            """build a single-target request from bytes."""
            wl = [(w["offset"], w["before"], w["after"])
                  for w in A.derive_windows(before, after, gap=0)]
            args = dict(target_id=0, windows=wl, file_size_before=len(before),
                        file_size_after=len(after), expect_before_sha=sha(before),
                        expect_after_sha=sha(after), mode=A.MODE_WRITE, flags=0)
            args.update(kw)
            return A.build_request(**args)

        # A1 install
        root = make_root(base / "a1", {0: stock})
        r0 = syn_req(stock, cand)
        res, _raw = run_request(root, r0)
        ck("A1 install status 0 / DONE", res["status"] == 0 and res["phase"] == 10,
           f"{res['status']} {res['status_name']} phase={res['phase']}")
        ck("A1 install file == candidate", sha((root / REL[0]).read_bytes()) == sha(cand))
        ck("A1 writes=2 readback=2/14",
           res["writes"] == 2 and res["readback_windows_ok"] == 2
           and res["readback_bytes"] == 14, (res["writes"], res["readback_windows_ok"]))
        ck("A1 before/after sha", res["before_sha256"] == sha(stock)
           and res["after_sha256"] == sha(cand))
        for cid, ok, det in A.check_write_result(
                res, request_bytes=len(r0), target="appfw", window_count=2,
                window_before_bytes=14, window_after_bytes=14,
                expected_before_sha=sha(stock), expected_after_sha=sha(cand),
                expected_after_size=len(cand)):
            ck("A1 " + cid, ok, det)

        # A2 rollback (candidate -> stock)
        r1 = syn_req(cand, stock)
        res, _ = run_request(root, r1)
        ck("A2 rollback status 0", res["status"] == 0, res["status_name"])
        ck("A2 file == stock", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A3 zero-change: same windows as the install, after := before (stock)
        zw = [(w["offset"], w["before"], w["before"]) for w in wins]
        zreq = A.build_request(target_id=0, windows=zw, file_size_before=len(stock),
                               file_size_after=len(stock), expect_before_sha=sha(stock),
                               expect_after_sha=sha(stock), flags=A.FLAG_ZERO_CHANGE)
        res, _ = run_request(root, zreq)
        ck("A3 zero-change status 0 / flag=1",
           res["status"] == 0 and res["zero_change"] == 1, res["status_name"])
        ck("A3 file sha unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A4 verify-only must not write
        vreq = syn_req(stock, cand, mode=A.MODE_VERIFY_ONLY)
        res, _ = run_request(root, vreq)
        ck("A4 verify-only status 0, writes=0",
           res["status"] == 0 and res["writes"] == 0 and res["phase"] == 10,
           (res["status"], res["writes"]))
        ck("A4 verify-only file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A5 before sha mismatch -> refuse, no write
        rbad = syn_req(stock, cand, expect_before_sha="00" * 32)
        res, _ = run_request(root, rbad)
        ck("A5 before-sha mismatch -> BEFORE_SHA(9), no write",
           res["status"] == 9 and res["writes"] == 0, res["status_name"])
        ck("A5 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A6 window-before mismatch (stock changed inside a window)
        bad_stock = bytearray(stock)
        bad_stock[101] ^= 0xFF
        roota6 = make_root(base / "a6", {0: bytes(bad_stock)})
        # request built for pristine stock: before sha fails first; force a
        # "window-before" by updating the expected before sha to the mutated file
        r6 = syn_req(stock, cand)
        r6 = A.build_request(target_id=0, windows=wlist, file_size_before=len(stock),
                             file_size_after=len(cand),
                             expect_before_sha=sha(bytes(bad_stock)),
                             expect_after_sha=sha(cand))
        res, _ = run_request(roota6, r6)
        ck("A6 window-before mismatch -> WINDOW_BEFORE(10), no write",
           res["status"] == 10 and res["writes"] == 0, res["status_name"])
        ck("A6 file unchanged (mutated)", sha((roota6 / REL[0]).read_bytes()) == sha(bytes(bad_stock)))

        # A7 wrong expected_after -> writes, then after-sha fails, rollback OK
        root = make_root(base / "a7", {0: stock})
        r7 = syn_req(stock, cand, expect_after_sha="ff" * 32)
        res, _ = run_request(root, r7)
        ck("A7 after-sha mismatch -> AFTER_SHA(15) + rollback_status 0",
           res["status"] == 15 and res["rollback_status"] == 0,
           (res["status_name"], res["rollback_status"]))
        ck("A7 rolled back to stock sha",
           sha((root / REL[0]).read_bytes()) == sha(stock)
           and res["after_sha256"] == sha(stock))
        ck("A7 writes happened before rollback", res["writes"] == 2 and
           res["rollback_windows_ok"] == 2, (res["writes"], res["rollback_windows_ok"]))
        ck("A7 file size restored", res["file_size_after"] == len(stock))

        # A8 pwrite failure at 2nd window -> PWRITE + rollback
        root = make_root(base / "a8", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--fail-pwrite-at", "2")
        ck("A8 pwrite fail@2 -> PWRITE(12) + rollback 0",
           res["status"] == 12 and res["rollback_status"] == 0,
           (res["status_name"], res["rollback_status"]))
        ck("A8 rolled back to stock", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A9 fsync failure -> FSYNC + rollback
        root = make_root(base / "a9", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--fail-fsync-at", "1")
        ck("A9 fsync fail -> FSYNC(13) + rollback 0",
           res["status"] == 13 and res["rollback_status"] == 0,
           (res["status_name"], res["rollback_status"]))
        ck("A9 rolled back to stock", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A10 readback corruption -> WINDOW_READBACK + rollback
        # pread order: #1 before hash; #2,#3 window-before; #4,#5 readback; #6 after hash
        root = make_root(base / "a10", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--corrupt-pread-at", "4")
        ck("A10 readback corrupt@4 -> WINDOW_READBACK(14) + rollback 0",
           res["status"] == 14 and res["rollback_status"] == 0,
           (res["status_name"], res["rollback_status"]))
        ck("A10 rolled back to stock", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A11 after-hash corruption -> AFTER_SHA + rollback
        root = make_root(base / "a11", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--corrupt-pread-at", "6")
        ck("A11 after-hash corrupt@6 -> AFTER_SHA(15) + rollback 0",
           res["status"] == 15 and res["rollback_status"] == 0,
           (res["status_name"], res["rollback_status"]))
        ck("A11 rolled back to stock", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A12 euid != 0 -> EUID
        root = make_root(base / "a12", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--euid", "1000")
        ck("A12 euid 1000 -> EUID(18)", res["status"] == 18, res["status_name"])
        ck("A12 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # A13 bad target id -> TARGET
        root = make_root(base / "a13", {0: stock})
        bad = bytearray(syn_req(stock, cand))
        bad[A.REQ_OFF_TARGET:A.REQ_OFF_TARGET + 4] = (3).to_bytes(4, "little")
        res, _ = run_request(root, bytes(bad))
        ck("A13 target_id 3 -> TARGET(19)", res["status"] == 19, res["status_name"])

        # A14 bad magic / fnv -> MAGIC / PARAM
        root = make_root(base / "a14", {0: stock})
        bad = bytearray(syn_req(stock, cand)); bad[0:8] = b"A7S2W999"
        res, _ = run_request(root, bytes(bad))
        ck("A14 bad magic -> MAGIC(2)", res["status"] == 2, res["status_name"])
        bad = bytearray(syn_req(stock, cand)); bad[-1] ^= 0xFF
        res, _ = run_request(root, bytes(bad))
        ck("A14 bad body fnv -> PARAM(4)", res["status"] == 4, res["status_name"])

        # A15 overlapping windows -> PARAM
        root = make_root(base / "a15", {0: stock})
        badw = [(100, b"AAAA", b"BBBB"), (102, b"AAAA", b"BBBB")]
        r15 = A.build_request(target_id=0, windows=badw, file_size_before=len(stock),
                              file_size_after=len(stock), expect_before_sha=sha(stock),
                              expect_after_sha=sha(stock))
        res, _ = run_request(root, r15)
        ck("A15 overlapping windows -> PARAM(4)", res["status"] == 4, res["status_name"])

        # A16 zero-change violation -> ZERO_CHANGE
        root = make_root(base / "a16", {0: stock})
        r16 = A.build_request(target_id=0, windows=wlist, file_size_before=len(stock),
                              file_size_after=len(cand), expect_before_sha=sha(stock),
                              expect_after_sha=sha(cand), flags=A.FLAG_ZERO_CHANGE)
        res, _ = run_request(root, r16)
        ck("A16 zero-change flag with differing bytes -> ZERO_CHANGE(5)",
           res["status"] == 5, res["status_name"])

        # A17 grow request not covering the tail -> PARAM
        root = make_root(base / "a17", {0: stock})
        groww = [(10, stock[10:14], b"ABCD")]  # no tail coverage, fa > fb
        r17 = A.build_request(target_id=0, windows=groww, file_size_before=len(stock),
                              file_size_after=len(stock) + 8,
                              expect_before_sha=sha(stock), expect_after_sha="11" * 32)
        res, _ = run_request(root, r17)
        ck("A17 growth area uncovered -> PARAM(4)", res["status"] == 4, res["status_name"])
        ck("A17 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # ==================================================================
        # R. stage2-remount: /usr ro -> rw -> ro around the target open/write
        # ==================================================================
        print("\n--- R. stage2-remount /usr remount (host shim) ---", flush=True)

        # R1 normal install: remount rw -> O_RDWR open -> write -> ro restored
        root = make_root(base / "r1", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand))
        rep, rawrep = read_report(root)
        ck("R1 install status 0 DONE + A7S2M001 report 896 B",
           res["status"] == 0 and res["phase"] == 10 and rep is not None
           and len(rawrep) == A.RM_SIZE, (res["status_name"], len(rawrep)))
        ck("R1 report kind=write/target=0/mode=1/status OK",
           rep is not None and rep["kind"] == A.RM_KIND_WRITE
           and rep["target_id"] == 0 and rep["mode"] == 1
           and rep["status"] == A.RM_ST_OK,
           rep and (rep["kind"], rep["target_id"], rep["status"]))
        ck("R1 report: initial ro; rw & ro attempted, errno 0, verified",
           rep is not None and rep["usr_found"] == 1 and rep["initial_ro"] == 1
           and rep["rw_attempted"] == 1 and rep["rw_errno"] == 0
           and rep["rw_verified"] == 1 and rep["ro_attempted"] == 1
           and rep["ro_errno"] == 0 and rep["ro_verified"] == 1,
           rep and (rep["initial_ro"], rep["rw_errno"], rep["ro_errno"]))
        ck("R1 report lines: before ro / after-rw rw / after-ro ro",
           rep is not None and rep["before_line"] == MOUNTS_LINE_RO
           and rep["after_rw_line"] == MOUNTS_LINE_RW
           and rep["after_ro_line"] == MOUNTS_LINE_RO,
           rep and (rep["before_line"], rep["after_rw_line"], rep["after_ro_line"]))
        ck("R1 flags preserve nodiratime/noatime/sync: rw 0xc10 / ro 0xc11",
           rep is not None and rep["rw_flags"] == 0xC10
           and rep["ro_flags"] == 0xC11,
           rep and (hex(rep["rw_flags"]), hex(rep["ro_flags"])))
        ck("R1 remount contract checks pass",
           rep is not None and all(ok for _i, ok, _d in A.check_remount_report(
               rep, kind=A.RM_KIND_WRITE, target_id=0, mode=1)))
        ck("R1 /proc/mounts restored to ro exactly",
           mounts_text(root) == MOUNTS_LINE_RO, mounts_text(root))
        ck("R1 target written == candidate",
           sha((root / REL[0]).read_bytes()) == sha(cand))

        # R2 rw remount fails EPERM -> status 22 REMOUNT_RW, no open/no write
        root = make_root(base / "r2", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--fail-mount-at", "1")
        rep, _ = read_report(root)
        ck("R2 mount rw EPERM -> status 22 REMOUNT_RW errno 1, writes 0, phase 11",
           res["status"] == 22 and res["status_name"] == "REMOUNT_RW"
           and res["errno_value"] == 1 and res["writes"] == 0
           and res["phase"] == 11,
           (res["status_name"], res["errno_value"], res["phase"]))
        ck("R2 file unchanged (open never reached)",
           sha((root / REL[0]).read_bytes()) == sha(stock))
        ck("R2 report RW_FAILED rw_errno=1; ro restore attempted and ok",
           rep is not None and rep["status"] == A.RM_ST_RW_FAILED
           and rep["rw_errno"] == 1 and rep["rw_verified"] == 0
           and rep["ro_attempted"] == 1 and rep["ro_errno"] == 0
           and rep["ro_verified"] == 1,
           rep and (rep["status_name"], rep["rw_errno"], rep["ro_errno"]))
        ck("R2 mounts still ro", mounts_text(root) == MOUNTS_LINE_RO, mounts_text(root))

        # R3 mount rw returns 0 but state unchanged -> RW_VERIFY_FAILED
        root = make_root(base / "r3", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--mount-noop-at", "1")
        rep, _ = read_report(root)
        ck("R3 mount noop@1 -> status 22, report RW_VERIFY_FAILED (rw_errno 0)",
           res["status"] == 22 and rep is not None
           and rep["status"] == A.RM_ST_RW_VERIFY_FAILED
           and rep["rw_errno"] == 0 and rep["rw_verified"] == 0,
           rep and (rep["status_name"], rep["rw_errno"], rep["rw_verified"]))
        ck("R3 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # R4 ro restore fails after a successful write -> status 23, data candidate
        root = make_root(base / "r4", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--fail-mount-at", "2")
        rep, _ = read_report(root)
        ck("R4 ro restore EPERM -> status 23 REMOUNT_RO, writes=2, phase 12",
           res["status"] == 23 and res["status_name"] == "REMOUNT_RO"
           and res["errno_value"] == 1 and res["writes"] == 2
           and res["phase"] == 12,
           (res["status_name"], res["errno_value"], res["writes"], res["phase"]))
        ck("R4 file is candidate (write + readback succeeded)",
           sha((root / REL[0]).read_bytes()) == sha(cand))
        ck("R4 report RO_FAILED ro_errno=1 ro_verified=0 (rw verified)",
           rep is not None and rep["status"] == A.RM_ST_RO_FAILED
           and rep["ro_errno"] == 1 and rep["ro_verified"] == 0
           and rep["rw_verified"] == 1,
           rep and (rep["status_name"], rep["ro_errno"], rep["ro_verified"]))
        ck("R4 mock /proc/mounts left rw (the ro mount call failed)",
           mounts_text(root) == MOUNTS_LINE_RW, mounts_text(root))

        # R5 ro restore returns 0 but state stays rw -> RO_VERIFY_FAILED
        root = make_root(base / "r5", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--mount-noop-at", "2")
        rep, _ = read_report(root)
        ck("R5 ro restore noop@2 -> status 23, report RO_VERIFY_FAILED",
           res["status"] == 23 and rep is not None
           and rep["status"] == A.RM_ST_RO_VERIFY_FAILED
           and rep["ro_errno"] == 0 and rep["ro_verified"] == 0,
           rep and (rep["status_name"], rep["ro_errno"], rep["ro_verified"]))
        ck("R5 file is candidate", sha((root / REL[0]).read_bytes()) == sha(cand))

        # R6 /proc/mounts missing -> status 22 MOUNTS_UNREADABLE
        root = make_root(base / "r6", {0: stock})
        (root / "proc" / "mounts").unlink()
        res, _ = run_request(root, syn_req(stock, cand))
        rep, _ = read_report(root)
        ck("R6 no /proc/mounts -> status 22, report MOUNTS_UNREADABLE errno 2",
           res["status"] == 22 and res["errno_value"] == 2
           and rep is not None and rep["status"] == A.RM_ST_MOUNTS_UNREADABLE
           and rep["mounts_read_errno"] == 2 and rep["usr_found"] == 0,
           rep and (rep["status_name"], rep["mounts_read_errno"]))
        ck("R6 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # R7 /proc/mounts without a /usr line -> USR_NOT_FOUND
        root = make_root(base / "r7", {0: stock})
        (root / "proc" / "mounts").write_text("/dev/nflasha10 /tmp vfat rw 0 0\n")
        res, _ = run_request(root, syn_req(stock, cand))
        rep, _ = read_report(root)
        ck("R7 no /usr line -> status 22, report USR_NOT_FOUND, no mount call",
           res["status"] == 22 and rep is not None
           and rep["status"] == A.RM_ST_USR_NOT_FOUND and rep["usr_found"] == 0
           and rep["rw_attempted"] == 0 and rep["ro_attempted"] == 0,
           rep and (rep["status_name"], rep["rw_attempted"], rep["ro_attempted"]))
        ck("R7 file unchanged", sha((root / REL[0]).read_bytes()) == sha(stock))

        # R8 verify-only never remounts (report NOT_ATTEMPTED)
        root = make_root(base / "r8", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand, mode=A.MODE_VERIFY_ONLY))
        rep, _ = read_report(root)
        ck("R8 verify-only: status 0, report NOT_ATTEMPTED, no mount, file unchanged",
           res["status"] == 0 and rep is not None
           and rep["status"] == A.RM_ST_NOT_ATTEMPTED
           and rep["rw_attempted"] == 0 and rep["ro_attempted"] == 0
           and sha((root / REL[0]).read_bytes()) == sha(stock),
           rep and (rep["status_name"], rep["rw_attempted"]))
        ck("R8 /proc/mounts untouched ro", mounts_text(root) == MOUNTS_LINE_RO)

        # R9 failure after rw (pwrite fail) still remounts back to ro
        root = make_root(base / "r9", {0: stock})
        res, _ = run_request(root, syn_req(stock, cand), "--fail-pwrite-at", "1")
        rep, _ = read_report(root)
        ck("R9 pwrite fail@1 -> status 12 + rollback 0, remount report OK",
           res["status"] == 12 and res["rollback_status"] == 0
           and rep is not None and rep["status"] == A.RM_ST_OK
           and rep["ro_verified"] == 1,
           rep and (res["status_name"], rep["status_name"]))
        ck("R9 mounts back to ro after failure",
           mounts_text(root) == MOUNTS_LINE_RO, mounts_text(root))
        ck("R9 file rolled back to stock",
           sha((root / REL[0]).read_bytes()) == sha(stock))

        # ==================================================================
        # B. real UXC EN / ZH (variable length)
        # ==================================================================
        print("\n--- B. real UXC EN/ZH variable-length ---", flush=True)
        for target, stock_p, cand_p, direction_files in (
            ("uxc_en", STOCK_UXC_EN, CAND_UXC_EN, "studio211"),
            ("uxc_zh", STOCK_UXC_ZH, CAND_UXC_ZH, "studio211"),
        ):
            s = stock_p.read_bytes()
            c = cand_p.read_bytes()
            ck(f"B {target} stock sha", sha(s) == A.TARGETS[target]["stock_sha256"])
            ck(f"B {target} candidate sha", sha(c) == A.TARGETS[target]["candidate_sha256"])
            ck(f"B {target} sizes", len(s) == A.TARGETS[target]["stock_size"] and
               len(c) == A.TARGETS[target]["candidate_size"] and len(c) > len(s),
               f"{len(s)} -> {len(c)}")
            doc_i = load_win(direction_files, target, "install")
            doc_r = load_win(direction_files, target, "rollback")
            doc_z = load_win(direction_files, target, "zero-change")
            ck(f"B {target} install windows 3 (2 edit + 1 append)",
               doc_i["window_count"] == 3 and
               doc_i["windows"][-1]["before_len"] == 0 and
               doc_i["windows"][-1]["after_len"] == len(c) - len(s),
               [w["after_len"] for w in doc_i["windows"]])
            ck(f"B {target} zero-change windows 2 (no append)",
               doc_z["window_count"] == 2 and doc_z["flags"] == 1)

            # B1 zero-change on stock
            root = make_root(base / f"b_z_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_z))
            ck(f"B1 {target} zero-change status 0 + sha unchanged",
               res["status"] == 0 and sha((root / REL[A.TARGETS[target]["target_id"]]).read_bytes()) == sha(s),
               res["status_name"])

            # B2 install (grow)
            root = make_root(base / f"b_i_{target}", {A.TARGETS[target]["target_id"]: s})
            req = request_from_doc(doc_i)
            ck(f"B2 {target} install request <= cmd16 cap", len(req) <= A.MAX_REQUEST_HOST, len(req))
            res, _ = run_request(root, req)
            ck(f"B2 {target} install status 0 / DONE",
               res["status"] == 0 and res["phase"] == 10, res["status_name"])
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B2 {target} file == candidate (sha + size)",
               sha(got) == sha(c) and len(got) == len(c), f"{len(got)} {sha(got)[:12]}")
            ck(f"B2 {target} writes=3 readback=3/{doc_i['after_bytes']}",
               res["writes"] == 3 and res["readback_windows_ok"] == 3 and
               res["readback_bytes"] == doc_i["after_bytes"],
               (res["writes"], res["readback_windows_ok"], res["readback_bytes"]))
            for cid, ok, det in A.check_write_result(
                    res, request_bytes=len(req), target=target, window_count=3,
                    window_before_bytes=doc_i["before_bytes"],
                    window_after_bytes=doc_i["after_bytes"],
                    expected_before_sha=sha(s), expected_after_sha=sha(c),
                    expected_after_size=len(c)):
                ck(f"B2 {target} " + cid, ok, det)

            # B3 rollback -> stock (shrink)
            res, _ = run_request(root, request_from_doc(doc_r))
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B3 {target} rollback status 0, file == stock",
               res["status"] == 0 and sha(got) == sha(s) and len(got) == len(s),
               f"{res['status_name']} {len(got)} {sha(got)[:12]}")
            ck(f"B3 {target} rollback writes=2 (truncate window has after_len 0)",
               res["writes"] == 2, res["writes"])
            # after rollback the truncated tail is gone: full hash covers only stock
            ck(f"B3 {target} after_sha == stock", res["after_sha256"] == sha(s))

            # B4 grow with pwrite failure at 2nd window -> rollback restores size/sha
            root = make_root(base / f"b_pw_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_i), "--fail-pwrite-at", "2")
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B4 {target} grow pwrite fail@2 -> PWRITE + rollback 0",
               res["status"] == 12 and res["rollback_status"] == 0,
               (res["status_name"], res["rollback_status"]))
            ck(f"B4 {target} rolled back to stock size+sha",
               len(got) == len(s) and sha(got) == sha(s),
               f"len={len(got)} sha={sha(got)[:12]}")
            ck(f"B4 {target} rollback readback 2 windows ok, after_sha==stock",
               res["rollback_windows_ok"] == 2 and res["after_sha256"] == sha(s),
               (res["rollback_windows_ok"], res["after_sha256"][:12]))

            # B5 grow with fsync failure -> rollback
            root = make_root(base / f"b_fs_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_i), "--fail-fsync-at", "1")
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B5 {target} fsync fail -> FSYNC + rollback 0, stock restored",
               res["status"] == 13 and res["rollback_status"] == 0 and
               sha(got) == sha(s) and len(got) == len(s),
               (res["status_name"], len(got)))

            # B6 ftruncate failure (grow) -> TRUNCATE + rollback
            root = make_root(base / f"b_ft_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_i), "--fail-ftruncate-at", "1")
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B6 {target} ftruncate fail -> TRUNCATE(20) + rollback 0",
               res["status"] == 20 and res["rollback_status"] == 0,
               (res["status_name"], res["rollback_status"]))
            ck(f"B6 {target} stock restored", sha(got) == sha(s) and len(got) == len(s))

            # B7 readback corruption on a grow.
            # pread order for 158,100 B: #1-3 before hash (64 KiB chunks),
            # #4-5 window-before (w0,w1; append w2 has before_len 0), #6 first
            # readback window -> corrupt #6 => WINDOW_READBACK -> rollback.
            root = make_root(base / f"b_rb_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_i), "--corrupt-pread-at", "6")
            got = (root / REL[A.TARGETS[target]["target_id"]]).read_bytes()
            ck(f"B7 {target} readback corrupt -> WINDOW_READBACK + rollback 0",
               res["status"] == 14 and res["rollback_status"] == 0,
               (res["status_name"], res["rollback_status"]))
            ck(f"B7 {target} stock restored after grow rollback",
               sha(got) == sha(s) and len(got) == len(s), f"len={len(got)}")

            # B8 verify-only on stock
            root = make_root(base / f"b_v_{target}", {A.TARGETS[target]["target_id"]: s})
            res, _ = run_request(root, request_from_doc(doc_i, mode=A.MODE_VERIFY_ONLY))
            ck(f"B8 {target} verify-only status 0, no writes, file unchanged",
               res["status"] == 0 and res["writes"] == 0 and
               sha((root / REL[A.TARGETS[target]["target_id"]]).read_bytes()) == sha(s),
               (res["status_name"], res["writes"]))

        # ==================================================================
        # C. real Studio 2.11 appFw (99,960,744 B)
        # ==================================================================
        print("\n--- C. real Studio 2.11 appFw (100 MB) ---", flush=True)
        ck("C appFw stock present (/tmp/appFw.211.so)", APPFW_STOCK.is_file(), str(APPFW_STOCK))
        ck("C appFw candidate present", APPFW_CAND.is_file(), str(APPFW_CAND))
        if APPFW_STOCK.is_file() and APPFW_CAND.is_file():
            ck("C appFw stock sha 10eee311…", sha_file(APPFW_STOCK) ==
               A.TARGETS["appfw"]["stock_sha256"])
            ck("C appFw candidate sha 26ca5183… (V4 = R′ + S-A + menu)",
               sha_file(APPFW_CAND) ==
               A.TARGETS["appfw"]["candidate_sha256"] ==
               "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2")
            base_c = base / "c_appfw"
            base_c.mkdir()
            root = make_root(base_c, {})
            shutil.copyfile(APPFW_STOCK, root / REL[0])
            doc_i = load_win("studio211", "appfw", "install")
            doc_r = load_win("studio211", "appfw", "rollback")
            doc_z = load_win("studio211", "appfw", "zero-change")

            # C1 zero-change on stock
            res, _ = run_request(root, request_from_doc(doc_z))
            ck("C1 appFw zero-change status 0, sha unchanged",
               res["status"] == 0 and res["zero_change"] == 1 and
               sha_file(root / REL[0]) == A.TARGETS["appfw"]["stock_sha256"],
               res["status_name"])
            ck("C1 appFw zero-change 64 windows / 697 B, writes=64 readback=64/697",
               res["window_count"] == 64 and res["writes"] == 64 and
               res["readback_windows_ok"] == 64 and res["readback_bytes"] == 697,
               (res["writes"], res["readback_windows_ok"], res["readback_bytes"]))

            # C2 install -> candidate sha
            req = request_from_doc(doc_i)
            res, _ = run_request(root, req)
            ck("C2 appFw install status 0", res["status"] == 0, res["status_name"])
            ck("C2 appFw file sha == 26ca5183…",
               sha_file(root / REL[0]) == A.TARGETS["appfw"]["candidate_sha256"])
            ck("C2 appFw writes=64 readback=64/697",
               res["writes"] == 64 and res["readback_windows_ok"] == 64 and
               res["readback_bytes"] == 697)
            ck("C2 appFw inode/size unchanged",
               res["inode"] != 0 and res["file_size_after"] == 99960744)

            # C3 rollback -> stock sha
            res, _ = run_request(root, request_from_doc(doc_r))
            ck("C3 appFw rollback status 0, sha == stock",
               res["status"] == 0 and
               sha_file(root / REL[0]) == A.TARGETS["appfw"]["stock_sha256"],
               res["status_name"])

        # ==================================================================
        # D. full three-target sequence on one root (install all -> rollback all)
        # ==================================================================
        print("\n--- D. full 3-target Stage2 AP sequence (one root) ---", flush=True)
        if APPFW_STOCK.is_file():
            rootd = make_root(base / "d_full", {
                0: APPFW_STOCK.read_bytes(),
                1: STOCK_UXC_EN.read_bytes(),
                2: STOCK_UXC_ZH.read_bytes(),
            })
            stock_shas = {
                0: A.TARGETS["appfw"]["stock_sha256"],
                1: A.TARGETS["uxc_en"]["stock_sha256"],
                2: A.TARGETS["uxc_zh"]["stock_sha256"],
            }
            cand_shas = {
                0: A.TARGETS["appfw"]["candidate_sha256"],
                1: A.TARGETS["uxc_en"]["candidate_sha256"],
                2: A.TARGETS["uxc_zh"]["candidate_sha256"],
            }
            names = {0: "appfw", 1: "uxc_en", 2: "uxc_zh"}
            for tid in (0, 1, 2):
                doc = load_win("studio211", names[tid], "install")
                res, _ = run_request(rootd, request_from_doc(doc))
                got_sha = sha_file(rootd / REL[tid])
                ck(f"D install {names[tid]} status 0 sha == candidate",
                   res["status"] == 0 and got_sha == cand_shas[tid],
                   f"{res['status_name']} {got_sha[:12]}")
            for tid in (0, 1, 2):
                doc = load_win("studio211", names[tid], "rollback")
                res, _ = run_request(rootd, request_from_doc(doc))
                got_sha = sha_file(rootd / REL[tid])
                ck(f"D rollback {names[tid]} status 0 sha == stock",
                   res["status"] == 0 and got_sha == stock_shas[tid],
                   f"{res['status_name']} {got_sha[:12]}")
                if tid > 0:
                    ck(f"D rollback {names[tid]} size back to stock",
                       (rootd / REL[tid]).stat().st_size == A.TARGETS[names[tid]]["stock_size"])

    passed = sum(1 for c in checks if c["ok"])
    print(f"\ntest_worker_host: {passed}/{len(checks)} PASS; {time.time() - t0:.1f}s")
    print("RESULT:", "PASS" if passed == len(checks) else "FAIL")
    outp = STAGE2 / "evidence" / "test_worker_host.txt"
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text("\n".join(
        f"{'PASS' if c['ok'] else 'FAIL'}  {c['id']}" + (f"  :: {c['detail']}" if c["detail"] else "")
        for c in checks) + f"\n\ntest_worker_host: {passed}/{len(checks)} PASS\n",
        encoding="utf-8")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
