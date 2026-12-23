#!/usr/bin/env python3
"""test_cponly_driver_mock_session.py — offline end-to-end dry run of the
cp_only_driver state machine (write -> verify -> rollback -> rollback-verify)
against a *fake* JIRITSU session.

This is a dry run of the *host driver*, NOT camera evidence.  The fake session
answers the same cmd 2/15/16/17/18 path payloads as the real service and routes
the uploaded worker bytes to the same x86_64-shimmed g1write.c
(build/host_runner) patching a temp copy of the 18 MB cpapp-b.bin.  Only the
transport and the /dev/cnflasha8 readback are faked; all driver orchestration,
request/result validation, WBI result checks, aggregation and state-machine
guards are the real cp_only_driver code.

The candidate is the real round7 V2-B live candidate (live_cp_v2b):
  sha256 5822a911…  /  18,085,024 B  /  157 diff runs / 792 B
  -> coalesced into 10 request windows / 1241 B (7 hooks + 176 B cave +
     1044 B live code, split 1020 + 17 because G1_MAX_WINDOW_LEN == 1024)
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CP = HERE.parent
WS = CP.parents[4]
sys.path.insert(0, str(CP))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import cp_only_driver as D  # noqa: E402

STOCK = D.DEFAULT_STOCK
CAND = D.DEFAULT_CANDIDATE
WINDOWS = D.DEFAULT_WINDOWS
RUNNER = CP / "build" / "host_runner"
STOCK_SHA = "7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306"
CAND_SHA = "5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b"
WIN_COUNT = 10
WIN_BYTES = 1241
DIFF_RUNS = 157
DIFF_BYTES = 792

P = D.protocol
G1_REQUEST, G1_RESULT = D.G1.G1_REQUEST, D.G1.G1_RESULT
WBI_REQUEST, WBI_RESULT = D.G1.WBI_REQUEST, D.G1.WBI_RESULT
WORKER_PATH = D.G1.WORKER_PATH

WBI_OK_RESULT = D.G1.WBI_RESULT_STRUCT.pack(
    b"A7WBR001", 1, 1, 0, 0, 0, 4242, 1, 0, 1, 0, 0,
    b"2\n" + b"\0" * 14, b"0\n" + b"\0" * 14,
    b"*wbi4\n" + b"\0" * 26, b"*wbi4\n" + b"\0" * 26, 1, 0)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_runner() -> None:
    RUNNER.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["clang", "-O2", "-Wall", "-Wextra", "-DG1_HOST_SHIM",
           "-I", str(D.G1_DIR), "-I", str(D.G1_DIR / "tests"),
           "-o", str(RUNNER),
           str(D.G1_DIR / "tests" / "host_runner.c"),
           str(D.G1_DIR / "tests" / "g1_host_shim.c"),
           str(D.G1_DIR / "g1write.c")]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit("host_runner build failed:\n" + proc.stderr[-800:])


def run_request(root: Path, request: bytes) -> tuple[dict, bytes]:
    """Run the shimmed g1write worker once on a temp root (no camera)."""
    jd = root / "tmp" / "jiritsu"
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "libJit.so").write_bytes(b"dummy")
    (jd / "a7cr.g1.request").write_bytes(request)
    rp = jd / "a7cr.g1.result"
    if rp.exists():
        rp.unlink()
    proc = subprocess.run([str(RUNNER), str(root)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"host_runner failed: {proc.stderr[:300]}")
    raw = rp.read_bytes()
    res = D.G1.parse_g1_result(raw)
    if res is None:
        raise RuntimeError("host_runner result did not parse")
    return res, raw


class FakeSession:
    """In-memory JIRITSU file bridge + host-shimmed worker dispatch."""

    def __init__(self, root: Path, g1write_bytes: bytes, wbi_bytes: bytes):
        self.root = root
        self.g1write = g1write_bytes
        self.wbi = wbi_bytes
        self.files: dict[str, bytes] = {}
        self.selected: str | None = None
        self.entered = True
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _select_path(self, payload: bytes) -> str:
        return payload.strip(b"\x00").decode("ascii")

    def jiritsu(self, cmd: int, payload: bytes):
        self.calls += 1
        if cmd == P.CMD_MOUNT:
            return b""
        if cmd == P.CMD_SELECT:
            self.selected = self._select_path(payload)
            return b""
        if cmd == P.CMD_WRITE:
            assert self.selected is not None
            assert payload[:len(P.WRITE_PAYLOAD_PREFIX)] == P.WRITE_PAYLOAD_PREFIX
            data = payload[len(P.WRITE_PAYLOAD_PREFIX):]
            self.files[self.selected] = data
            if self.selected == WORKER_PATH:
                self._run_worker(data)
            return b""
        if cmd == P.CMD_READ:
            assert self.selected is not None
            if self.selected not in self.files:
                raise RuntimeError(f"fake session: read missing {self.selected}")
            return self.files[self.selected]
        if cmd == P.CMD_DELETE:
            assert self.selected is not None
            if self.selected not in self.files:
                raise RuntimeError(f"fake session: delete missing {self.selected}")
            del self.files[self.selected]
            return b""
        raise RuntimeError(f"fake session: unexpected cmd {cmd}")

    def jiritsu_allow_command_failure(self, cmd: int, payload: bytes):
        try:
            return self.jiritsu(cmd, payload)
        except Exception:  # noqa: BLE001
            return None

    def _run_worker(self, worker_bytes: bytes) -> None:
        jd = self.root / "tmp" / "jiritsu"
        jd.mkdir(parents=True, exist_ok=True)
        (jd / "libJit.so").write_bytes(b"dummy")
        if worker_bytes == self.g1write:
            (jd / "a7cr.g1.request").write_bytes(self.files[G1_REQUEST])
            rp = jd / "a7cr.g1.result"
            if rp.exists():
                rp.unlink()
            proc = subprocess.run([str(RUNNER), str(self.root)], capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"host_runner failed: {proc.stderr[:300]}")
            self.files[G1_RESULT] = rp.read_bytes()
            self.files.pop(WORKER_PATH, None)      # worker self-unlink
        elif worker_bytes == self.wbi:
            assert WBI_REQUEST in self.files
            self.files[WBI_RESULT] = WBI_OK_RESULT
            self.files.pop(WORKER_PATH, None)
        else:
            raise RuntimeError("fake session: unexpected worker bytes")


class FakeBackend:
    def __init__(self, session: FakeSession):
        self.session = session

    def open(self, record=None):
        return self.session


class Camera:
    """Mutable camera-side state (temp root) shared with the fake session."""

    def __init__(self, root: Path):
        self.root = root

    def reset(self, data: bytes) -> None:
        (self.root / "cp").mkdir(parents=True, exist_ok=True)
        (self.root / "tmp" / "jiritsu").mkdir(parents=True, exist_ok=True)
        (self.root / "cp" / "cpapp-b.bin").write_bytes(data)

    def read(self) -> bytes:
        return (self.root / "cp" / "cpapp-b.bin").read_bytes()

    def sha(self) -> str:
        return hashlib.sha256(self.read()).hexdigest()


def main() -> int:
    t_checks = []

    def ck(name, ok, detail=""):
        t_checks.append((name, bool(ok)))
        print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + str(detail)) if detail else ""))
        return bool(ok)

    print("== Round7 R7-W V2-B CP-only cp_only_driver mock-session dry run "
          "(no camera; NOT device evidence) ==", flush=True)
    if not RUNNER.is_file():
        build_runner()
    ck("host_runner exists (built from audited g1write.c)", RUNNER.is_file())

    stock = STOCK.read_bytes()
    cand = CAND.read_bytes()
    ck("stock sha == 7ae3e710…", sha256_file(STOCK) == STOCK_SHA)
    ck("candidate sha == 5822a911…", sha256_file(CAND) == CAND_SHA)
    ck("candidate diff == 157 runs / 792 B", len(D.diff_runs(stock, cand)) == DIFF_RUNS
       and sum(l for _o, l in D.diff_runs(stock, cand)) == DIFF_BYTES)
    g1write = (D.G1_DIR / "g1write.so").read_bytes()
    wbi = (D.G1_DIR / "wbi.so").read_bytes()

    with tempfile.TemporaryDirectory(prefix="a7cr_cponly_mock_") as td:
        base = Path(td)
        root = base / "camera" / "root"
        cam = Camera(root)
        cam.reset(stock)
        session = FakeSession(root, g1write, wbi)
        backend = FakeBackend(session)

        READBACK_CORRUPT = {"on": False}

        def fake_identity(state, args):
            D.add_check(state, "mock_camera_identity", True,
                        "fake session: ILCE-7CR 054c:0e86 (no USB in this test)")
            return {"model": "ILCE-7CR", "normal_usb": "054c:0e86"}

        def fake_post_snapshot(state):
            D.add_check(state, "mock_post_session_snapshot", True,
                        "fake session (no USB snapshot)", hard=False)

        def fake_readback(files, dump_worker, wn_, *, expected_state, events, state,
                          chunk_timeout=300.0):
            expected_sha, expected_windows, field = D.readback_expectation(wn_, expected_state)
            data = cam.read()
            if READBACK_CORRUPT["on"]:
                # simulate a readback fault (one byte of the first hook)
                off = int(wn_["windows"][0]["offset"])
                data = data[:off] + bytes([data[off] ^ 0xFF]) + data[off + 1:]
            sha = hashlib.sha256(data).hexdigest()
            mismatches = []
            for w, (off, expected) in zip(wn_["windows"], expected_windows):
                got = data[off:off + len(expected)]
                if got != expected:
                    mismatches.append({"index": w["index"], "expected_hex": expected.hex(),
                                       "got_hex": got.hex()})
            rb = {
                "mock": True, "sha256": sha, "size": len(data),
                "expected_state": expected_state, "expected_sha256": expected_sha,
                "expected_size": D.EXPECTED_CPAPP_SIZE,
                "equal_expected": sha == expected_sha and len(data) == D.EXPECTED_CPAPP_SIZE,
                "equal_stock": sha == STOCK_SHA,
                "equals_candidate": sha == wn_["candidate"]["sha256"],
                "window_count": len(wn_["windows"]),
                "window_bytes": sum(int(w["length"]) for w in wn_["windows"]),
                "window_expect_field": field, "window_mismatches": mismatches,
                "windows_all_equal_expected": not mismatches,
                "windows_fetched": 0, "bytes_fetched": 0, "source_calls": 0,
                "source_bytes": 0, "seconds": 0.0, "fat_meta": {"mock": True},
            }
            D.add_check(state, "readback_cpapp_sha256", rb["equal_expected"],
                        f"sha256={sha} expected_{expected_state}={expected_sha}")
            D.add_check(state, "readback_windows_equal_expected", not mismatches,
                        f"mismatches={len(mismatches)}")
            if not rb["equal_expected"] or mismatches:
                state["readback"] = rb
                raise D.G1.G1Stop("readback_sha_mismatch", "mock readback mismatch",
                                  D.EXIT_VERIFY)
            events.record("cponly_readback_ok", sha256=sha, size=len(data),
                          expected_state=expected_state, mock=True)
            return rb

        patches = [
            mock.patch.object(D.os, "geteuid", return_value=0),
            mock.patch.object(D.backend_mod, "get_backend", lambda *a, **k: backend),
            mock.patch.object(D, "identity_preflight", fake_identity),
            mock.patch.object(D, "post_session_snapshot", fake_post_snapshot),
            mock.patch.object(D, "do_fix_readback", fake_readback),
        ]
        for p in patches:
            p.start()
        try:
            parser = D.build_parser()

            # ================= full lifecycle =============================
            out1 = base / "out-cponly"
            rc = D.run_write(parser.parse_args(
                ["write", "--candidate", str(CAND), "--out", str(out1), "--wbi-drop"]))
            wj = json.loads((out1 / "cponly-write.json").read_text(encoding="utf-8"))
            rj = json.loads((out1 / "cponly-result.json").read_text(encoding="utf-8"))
            wbi_j = json.loads((out1 / "cponly-wbi-drop.json").read_text(encoding="utf-8"))
            ck("mock write: exit 0, cponly-write.json PASS", rc == 0 and wj["status"] == "PASS",
               f"rc={rc} stop={wj['stop_reason']}")
            ck("mock write: result before=stock after=candidate flags=0 mode=1 zero_change=0",
               wj["result"]["before_sha256"] == STOCK_SHA
               and wj["result"]["after_sha256"] == CAND_SHA
               and wj["result"]["flags"] == 0 and wj["result"]["mode"] == 1
               and wj["result"]["zero_change"] == 0)
            ck("mock write: in-session readback sha == candidate",
               wj["readback"]["sha256"] == CAND_SHA, wj["readback"]["sha256"])
            ck("mock write: real worker changed the temp cpapp copy to candidate 5822a911…",
               cam.sha() == CAND_SHA)
            ck("mock write: candidate policy recorded (live_cp_v2b / revert==stock / state zero)",
               wj["candidate"]["name"] == "live_cp_v2b"
               and wj["candidate"]["sha256"] == CAND_SHA
               and wj["candidate"]["decoded"]["policy_ok"] is True
               and wj["candidate"]["decoded"]["revert_equals_stock"] is True
               and wj["candidate"]["decoded"]["state_file_zero"] is True)
            ck("mock write: dynamic diff 157 runs / 792 B, windows 10 / 1241 B",
               wj["windows"]["window_count"] == 10
               and wj["windows"]["window_bytes"] == 1241
               and wj["windows"]["diff_run_count"] == 157
               and wj["windows"]["diff_bytes"] == 792
               and wj["request"]["window_count"] == 10
               and wj["request"]["window_bytes"] == 1241)
            ck("mock write: request 2770 B flags=0 saved; windows saved in out dir",
               (out1 / "cponly-request.bin").stat().st_size == 2770
               and wj["request"]["flags"] == 0
               and (out1 / "cponly-windows.json").is_file()
               and json.loads((out1 / "cponly-windows.json").read_text())["window_count"] == 10)
            ck("mock write: WBI drop PASS (before 2 -> after 0, *wbi4, fresh_drop_log=1)",
               wbi_j["status"] == "PASS" and wbi_j["wbi"]["ok"] is True
               and wbi_j["wbi"]["after_mode"] == "0\n"
               and wbi_j["wbi"]["before_mode"] == "2\n")
            ck("mock write: aggregate INCOMPLETE awaiting_cold_boot_verify",
               rj["verdict"] == "INCOMPLETE"
               and rj["stop_reason"] == "awaiting_cold_boot_verify")
            ck("mock write: worker result 256 B saved",
               (out1 / "cponly-worker-result.bin").stat().st_size == 256)
            saved_wn = json.loads((out1 / "cponly-windows.json").read_text(encoding="utf-8"))
            ck("mock write: saved cponly-windows.json covers only allowed regions",
               saved_wn["window_count"] == 10 and saved_wn["window_bytes"] == 1241
               and all(D.region_for(int(w["offset"]), int(w["length"])) is not None
                       for w in saved_wn["windows"]))
            ck("mock write: request result writes=10 readback=10 bytes=1241 rollback=0",
               wj["result"]["writes"] == 10
               and wj["result"]["readback_windows_ok"] == 10
               and wj["result"]["readback_bytes"] == 1241
               and wj["result"]["rollback_status"] == 0)

            # ---- verify (candidate) ------------------------------------
            rc = D.run_verify(parser.parse_args(["verify", "--out", str(out1)]))
            vj = json.loads((out1 / "cponly-verify.json").read_text(encoding="utf-8"))
            rj = json.loads((out1 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock verify(candidate): exit 0, cponly-verify.json PASS", rc == 0
               and vj["status"] == "PASS", f"rc={rc} stop={vj['stop_reason']}")
            ck("mock verify(candidate): verdict PASS, final_state=candidate",
               rj["verdict"] == "PASS" and rj["final_state"] == "candidate"
               and rj["verified_state"] == "candidate"
               and rj["candidate_sha256"] == CAND_SHA, rj["verdict"])
            ck("mock verify(candidate): readback expected_state candidate sha == candidate",
               vj["readback"]["sha256"] == CAND_SHA
               and vj["readback"]["expected_state"] == "candidate")

            # ---- rollback --wbi-drop ------------------------------------
            rc = D.run_rollback(parser.parse_args(
                ["rollback", "--out", str(out1), "--wbi-drop"]))
            rb_j = json.loads((out1 / "cponly-rollback.json").read_text(encoding="utf-8"))
            rj = json.loads((out1 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock rollback: exit 0, cponly-rollback.json PASS", rc == 0
               and rb_j["status"] == "PASS", f"rc={rc} stop={rb_j['stop_reason']}")
            ck("mock rollback: result before=candidate after=stock flags=0",
               rb_j["result"]["before_sha256"] == CAND_SHA
               and rb_j["result"]["after_sha256"] == STOCK_SHA
               and rb_j["result"]["flags"] == 0)
            ck("mock rollback: temp cpapp copy back to stock 7ae3e710…",
               cam.sha() == STOCK_SHA)
            ck("mock rollback: aggregate INCOMPLETE awaiting_rollback_cold_boot_verify",
               rj["verdict"] == "INCOMPLETE"
               and rj["stop_reason"] == "awaiting_rollback_cold_boot_verify", rj["verdict"])

            # ---- rollback-verify (= verify --expect stock) --------------
            rc = D.run_rollback_verify(parser.parse_args(
                ["rollback-verify", "--out", str(out1)]))
            rv_j = json.loads((out1 / "cponly-rollback-verify.json").read_text(encoding="utf-8"))
            rj = json.loads((out1 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock rollback-verify: exit 0, PASS, readback == stock",
               rc == 0 and rv_j["status"] == "PASS"
               and rv_j["readback"]["sha256"] == STOCK_SHA
               and rv_j["expected_state"] == "stock")
            ck("mock rollback-verify: verdict ROLLED_BACK, final_state=stock, exit 0",
               rj["verdict"] == "ROLLED_BACK" and rj["final_state"] == "stock"
               and rj["exit_code"] == 0, rj["verdict"])
            ck("mock: rollback bytes equal the original stock (exact inverse)",
               cam.read() == stock)

            # ---- guards after rollback ---------------------------------
            rc = D.run_verify(parser.parse_args(["verify", "--out", str(out1)]))
            ck("mock: verify --expect candidate after rollback -> exit 2, evidence intact",
               rc == 2 and json.loads((out1 / "cponly-result.json").read_text())["verdict"]
               == "ROLLED_BACK")
            rc = D.run_rollback(parser.parse_args(["rollback", "--out", str(out1)]))
            ck("mock: second rollback -> exit 2, ROLLED_BACK evidence intact",
               rc == 2 and json.loads((out1 / "cponly-result.json").read_text())["verdict"]
               == "ROLLED_BACK")
            rc = D.run_status(parser.parse_args(["status", "--out", str(out1)]))
            ck("mock status --out: ROLLED_BACK -> exit 0", rc == 0)

            # ---- negative: write on candidate (before mismatch) --------
            out2 = base / "out-before-mismatch"
            cam.reset(cand)  # camera is already at candidate
            session.files = {}
            rc = D.run_write(parser.parse_args(
                ["write", "--candidate", str(CAND), "--out", str(out2)]))
            w2 = json.loads((out2 / "cponly-write.json").read_text(encoding="utf-8"))
            ck("mock: write on candidate -> exit 4, FAIL result_validation_failed "
               "(status 9 BEFORE_SHA), file untouched",
               rc == 4 and w2["status"] == "FAIL"
               and w2["stop_reason"] == "result_validation_failed"
               and w2["result"]["status"] == 9
               and w2["result"]["writes"] == 0
               and w2["result"]["rollback_status"] == 0
               and cam.sha() == CAND_SHA,
               f"rc={rc} stop={w2['stop_reason']} st={w2.get('result', {}).get('status')}")

            # ---- negative: silent revert -> verify mismatch ------------
            out3 = base / "out-silent-revert"
            cam.reset(stock)
            session.files = {}
            rc = D.run_write(parser.parse_args(
                ["write", "--candidate", str(CAND), "--out", str(out3)]))
            cam.reset(stock)  # simulate the write not persisting across a cold boot
            rc2 = D.run_verify(parser.parse_args(["verify", "--out", str(out3)]))
            v3 = json.loads((out3 / "cponly-verify.json").read_text(encoding="utf-8"))
            r3 = json.loads((out3 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock: write PASS then silent revert -> verify exit 4, FAIL readback_sha_mismatch",
               rc == 0 and rc2 == 4 and v3["status"] == "FAIL"
               and v3["stop_reason"] == "readback_sha_mismatch"
               and r3["verdict"] == "FAIL",
               f"rc={rc},{rc2} verify_stop={v3['stop_reason']}")

            # ================= --windows path ============================
            out4 = base / "out-windows"
            cam.reset(stock)
            session.files = {}
            rc = D.run_write(parser.parse_args(
                ["write", "--windows", str(WINDOWS), "--out", str(out4), "--wbi-drop"]))
            w4 = json.loads((out4 / "cponly-write.json").read_text(encoding="utf-8"))
            ck("mock --windows write: exit 0, candidate=live_cp_v2b, 10 windows, sha == candidate",
               rc == 0 and w4["status"] == "PASS"
               and w4["candidate"]["name"] == "live_cp_v2b"
               and w4["candidate"]["sha256"] == CAND_SHA
               and w4["windows"]["window_count"] == 10
               and w4["windows"]["window_bytes"] == 1241
               and cam.sha() == CAND_SHA,
               f"rc={rc} stop={w4['stop_reason']}")
            rc = D.run_verify(parser.parse_args(["verify", "--out", str(out4)]))
            r4 = json.loads((out4 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock --windows verify: exit 0, verdict PASS, state=candidate",
               rc == 0 and r4["verdict"] == "PASS"
               and r4["candidate_sha256"] == CAND_SHA)

            # ================= --candidate-name path =====================
            out5 = base / "out-name"
            cam.reset(stock)
            session.files = {}
            rc = D.run_write(parser.parse_args(
                ["write", "--candidate-name", "live_cp_v2b", "--out", str(out5)]))
            w5 = json.loads((out5 / "cponly-write.json").read_text(encoding="utf-8"))
            ck("mock --candidate-name write: exit 0, candidate=live_cp_v2b, sha == index sha",
               rc == 0 and w5["status"] == "PASS"
               and w5["candidate"]["name"] == "live_cp_v2b"
               and w5["candidate"]["sha256"] == CAND_SHA
               and cam.sha() == CAND_SHA,
               f"rc={rc} stop={w5['stop_reason']}")

            # ================= readback error -> rollback ================
            # in-session readback returns corrupted bytes although the worker
            # DID write the candidate: the driver must FAIL (never declare PASS)
            # and a subsequent rollback must still bring the camera back to stock.
            out6 = base / "out-readback-error"
            cam.reset(stock)
            session.files = {}
            READBACK_CORRUPT["on"] = True
            rc = D.run_write(parser.parse_args(
                ["write", "--candidate", str(CAND), "--out", str(out6)]))
            READBACK_CORRUPT["on"] = False
            w6 = json.loads((out6 / "cponly-write.json").read_text(encoding="utf-8"))
            ck("mock readback-error: write -> exit 4, FAIL readback_sha_mismatch "
               "(worker bytes really are candidate)",
               rc == 4 and w6["status"] == "FAIL"
               and w6["stop_reason"] == "readback_sha_mismatch"
               and w6["result"]["status"] == 0
               and w6["result"]["after_sha256"] == CAND_SHA
               and cam.sha() == CAND_SHA,
               f"rc={rc} stop={w6['stop_reason']} cam={cam.sha()[:8]}")
            rc = D.run_rollback(parser.parse_args(
                ["rollback", "--out", str(out6), "--wbi-drop"]))
            rb6 = json.loads((out6 / "cponly-rollback.json").read_text(encoding="utf-8"))
            ck("mock readback-error: rollback after the failed write -> exit 0 PASS, "
               "camera back to stock 7ae3e710…",
               rc == 0 and rb6["status"] == "PASS"
               and rb6["result"]["before_sha256"] == CAND_SHA
               and rb6["result"]["after_sha256"] == STOCK_SHA
               and cam.sha() == STOCK_SHA,
               f"rc={rc} stop={rb6['stop_reason']}")
            rc = D.run_rollback_verify(parser.parse_args(["rollback-verify", "--out", str(out6)]))
            rv6 = json.loads((out6 / "cponly-rollback-verify.json").read_text(encoding="utf-8"))
            r6 = json.loads((out6 / "cponly-result.json").read_text(encoding="utf-8"))
            ck("mock readback-error: rollback-verify step PASS readback==stock "
               "(aggregate stays FAIL from the readback-error write)",
               rv6["status"] == "PASS" and rv6["readback"]["sha256"] == STOCK_SHA
               and rc == 4 and r6["verdict"] == "FAIL"
               and r6["stop_reason"] == "write:readback_sha_mismatch",
               f"rc={rc} step={rv6['status']} verdict={r6['verdict']}")

            # ================= out-of-bounds candidate rejected ==========
            oob = base / "oob-candidate.bin"
            b = bytearray(cand)
            b[0x100] ^= 1
            oob.write_bytes(bytes(b))
            cam.reset(stock)
            session.files = {}
            try:
                D.resolve_candidate(parser.parse_args(
                    ["write", "--candidate", str(oob), "--out", str(base / "out-oob")]))
                oob_rejected = False
                oob_msg = "NO EXCEPTION"
            except D.G1.G1Stop as exc:
                oob_rejected = exc.reason == "candidate_config_invalid"
                oob_msg = f"{exc.reason}: {exc.message}"
            ck("mock: out-of-bounds candidate (stray 0x100) rejected before any camera I/O",
               oob_rejected and "outside ALLOWED_CHANGE_REGIONS: 0x100+1" in oob_msg
               and cam.sha() == STOCK_SHA, oob_msg[:260])

            # ================= worker auto-rollback (AFTER_SHA) ==========
            # wrong expected_after -> g1write writes 10 windows, sees AFTER_SHA (15)
            # and rolls all 10 windows back to before; file == stock again.
            cam.reset(stock)
            root_rb = base / "camera-auto-rollback"
            (root_rb / "cp").mkdir(parents=True, exist_ok=True)
            (root_rb / "cp" / "cpapp-b.bin").write_bytes(stock)
            wn0 = json.loads(WINDOWS.read_text(encoding="utf-8"))
            bad_req = bytearray(D.build_fix_request(wn0, "apply"))
            bad_req[64:96] = bytes.fromhex(STOCK_SHA)  # wrong expected after
            res_bad, _raw = run_request(root_rb, bytes(bad_req))
            after_rb = (root_rb / "cp" / "cpapp-b.bin").read_bytes()
            ck("worker auto-rollback: wrong expected_after -> AFTER_SHA (15), writes=10, "
               "rollback_status=0, rollback_windows_ok=10",
               res_bad["status"] == 15 and res_bad["writes"] == 10
               and res_bad["rollback_status"] == 0
               and res_bad["rollback_windows_ok"] == 10
               and res_bad["after_sha256"] == bytes.fromhex(STOCK_SHA),
               f"status={res_bad['status']} writes={res_bad['writes']} "
               f"rb={res_bad['rollback_windows_ok']} rb_st={res_bad['rollback_status']}")
            ck("worker auto-rollback: file is byte-identical to stock again",
               after_rb == stock and hash_bytes(after_rb) == STOCK_SHA)

            # ---- events.jsonl written --------------------------------
            ev = (out1 / "events.jsonl").read_text(encoding="utf-8")
            ck("mock: events.jsonl has write/verify/rollback phases",
               "cponly_write_start" in ev and "cponly_verify_start" in ev
               and "cponly_rollback_start" in ev and "cponly_readback_ok" in ev
               and "cponly_windows_resolved" in ev)
        finally:
            for p in reversed(patches):
                p.stop()

    passed = sum(1 for _n, ok in t_checks if ok)
    print(f"\ntest_cponly_driver_mock_session: {passed}/{len(t_checks)} PASS")
    print("RESULT:", "PASS" if passed == len(t_checks) else "FAIL")
    print("NOTE: mock-session dry run — NOT real-camera evidence")
    return 0 if passed == len(t_checks) else 1


if __name__ == "__main__":
    sys.exit(main())
