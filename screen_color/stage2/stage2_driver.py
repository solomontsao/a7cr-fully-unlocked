#!/usr/bin/env python3
"""stage2_driver.py — round7 R′ stage2 AP writer driver (appFw + 2 UXC).

WHAT THIS IS
------------
Host-side driver for the round7 Design R′ Stage2 AP install (R8-C re-pin of
the V3 stage2 driver).  The stage2-remount `a7apwrite.so` +
`a7remountprobe.so` are carried over unchanged; the appFw candidate is
re-pinned from V3 (`262977cd…`, 14 windows / 255 B) to Design R′
(`f7a1f651…`, 31 windows / 293 B = 14 V3 helper windows + 17 R′ windows);
the two UXC candidates stay the V3 UXC (fdee59ba… / 39b84476…).  ONLY
Studio 2.11 / variant `studio211` is supported; golden201 is intentionally
absent (no R′ appFw candidate).  The worker also works around the EROFS
failure of G1-AP attempt #1: /usr is mounted ro at runtime.  It writes THREE files
inside the ext2 partition nflasha15
(mounted at /usr on the camera) through the JIRITSU service session + the
a7apwrite.so worker, which now remounts /usr rw before opening the target and
remounts it back to ro afterwards (report A7S2M001 -> /tmp/jiritsu/a7cr.s2.remount):

    target 0  /usr/lib/appFw.so                               (99,960,744 B; 31 windows / 293 B)
    target 1  /usr/share/app/string_english_f.uxc        (158,100 -> 158,972 B)
    target 2  /usr/share/app/string_simplifiedchinese_f.uxc
                                                              (138,300 -> 139,172 B)

The R′ appFw edit is size-unchanged (31 diff runs / 293 B = 14 V3 helper
windows 255 B in .text + 17 R′ windows 38 B: 4 data windows in
.data.rel.ro (27 B) + 5 .rela.dyn r_offset edits (11 B)); rollback is the
exact inverse.  The two UXC resources CHANGE LENGTH: the worker rewrites the
46 changed pointer/index bytes, appends the new string records (872 / 872 B)
at EOF and ftruncate()s to the new size (EN grows 155 -> 156 data blocks =>
1 new block, i_blocks 312 -> 314; ZH stays at 136 data blocks, i_blocks 274
unchanged).  R′ makes no UXC text edit (V3 UXC reused byte-identically).

SUBCOMMANDS (mirrors round3/g1/g1_driver.py + round4/fix/fix_driver.py)
-----------------------------------------------------------------------
  write            one LiveSession: 3x (stage request -> upload worker ->
                   result checks) -> in-session readback (ext2 extract of the
                   three files from /dev/cnflasha15) + optional --wbi-drop.
                   --plan install (default) | zero-change (G1-AP drill).
  rollback         reverse direction (candidate -> stock) + in-session
                   readback; --wbi-drop chains the Studio 2.11 wbi.so session.
  verify           post-cold-boot fresh session: enumerate + ext2 extract all
                   3 files, compare shas/sizes/windows with expected state.
  rollback-verify  post-cold-boot verify expecting STOCK (writes
                   s2-rollback-verify.json).
  wbi-drop         standalone WBI drop session (drop1 -> mode0).
  status           offline: re-aggregate s2-result.json from the step JSONs.
  check            offline: validate manifest + windows + request sizes
                   (no camera, no root).
  selftest         offline: derive/plan/ABI/whitelist/aggregate checks.
  remount-probe    ONE cheap session that only runs a7remountprobe.so: read
                   /proc/mounts /usr line -> mount(MS_REMOUNT, rw) -> verify ->
                   O_RDWR open appFw -> mount(MS_REMOUNT, ro) -> verify ->
                   O_RDWR open appFw must be EROFS again.  Writes NO data byte;
                   report = s2-remount-probe.json + s2-remount-probe.bin.

USAGE (canonical full absolute commands in RUNBOOK-STAGE2.md / REPORT.md)
------------------------------------------------------------------------
  # 0) offline preflight (non-root, no camera):
  /usr/local/bin/python3 <HERE>/stage2_driver.py check
  # 1) R′ AP install (appFw f7a1f651… + V3 UXC EN fdee59ba… / ZH 39b84476…):
  sudo -E /usr/local/bin/python3 <HERE>/stage2_driver.py write --plan install --wbi-drop \
      --out <HERE>/out/rprime-ap-install-1
  # 2) owner: power off, battery out >= 60 s, boot (back to 054C:0E86)
  # 3) verify --expect candidate (REQUIRED; never skip it):
  sudo -E /usr/local/bin/python3 <HERE>/stage2_driver.py verify --expect candidate \
      --out <HERE>/out/rprime-ap-install-1
  # 4) rollback AP after the menu test (or on any abort):
  sudo -E /usr/local/bin/python3 <HERE>/stage2_driver.py rollback --wbi-drop \
      --out <HERE>/out/rprime-ap-install-1
  # 5) owner: cold boot, then rollback-verify:
  sudo -E /usr/local/bin/python3 <HERE>/stage2_driver.py rollback-verify \
      --out <HERE>/out/rprime-ap-install-1

  # The stage2-remount probe / zero-change drill are kept as subcommands:
  # remount-probe (writes no data) and write --plan zero-change.

EXIT CODES
----------
  0   step/command PASS (for verify/status: final verdict PASS or ROLLED_BACK)
  2   preflight refused (euid, identity, worker sha, leftovers, bad plan)
  3   protocol / transport / host I/O abort (unknown outcome; no retry)
  4   verification mismatch / step FAIL / verdict not PASS
  130 interrupted

NO AUTOMATIC RETRY: any JIRITSU non-zero status or transport error aborts,
matching the audited orch behaviour.  A bounded wait for the result file to
*appear* after the worker upload is a read poll, not a retry of a write.

SAFETY
------
The ONLY camera-side data files opened for writing by the worker are the 3
whitelisted targets above; the only /tmp/jiritsu paths written are
a7cr.s2.request, a7cr.s2.result, a7cr.s2.remount, a7cr.wbi.request and
libJit.so (the existing updater request/result/chunk + g1 paths are used
read-only by the readback enumerate via the dump worker).  No NOR, no
nflasha1, no /setting, no /cp write, no /dev open on the host.

stage2-remount adds exactly ONE privileged operation: mount(2) MS_REMOUNT of
the ALREADY-EXISTING /usr mount (rw before the target open, ro after the
write / on every failure path), verified through /proc/mounts; the standalone
remount-probe does the same without writing any data file.  It does NOT raw-
write /dev/cnflasha15 and does not add any new data target.
"""
from __future__ import annotations

import sys as _sys

_sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
import platform
import struct
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
# stage2 lives 4 levels below the workspace root (work/screencolor-port/round7/rprime/stage2)
WS = HERE.parents[4]
ORCH_DIR = WS / "work" / "live" / "orch"
G0_DIR = WS / "work" / "screencolor-port" / "round2" / "g0"
VENDOR_DIRS = (
    WS / "repo-a7c2" / "src" / "fl23" / "vendor",
    WS / "repo-a7c2" / "src" / "desktopapp" / "vendor",
)
for _p in (str(HERE), str(ORCH_DIR), str(G0_DIR),
           *[str(p) for p in VENDOR_DIRS]):
    if _p not in _sys.path:
        _sys.path.insert(0, _p)

import stage2_abi as A  # noqa: E402
import protocol  # noqa: E402
import backend as backend_mod  # noqa: E402
import run_dump  # noqa: E402
import g0_read  # noqa: E402

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------
DEFAULT_MANIFEST = HERE / "stage2_manifest.json"
DEFAULT_WORKER = HERE / "a7apwrite.so"
DEFAULT_PROBE_WORKER = HERE / "a7remountprobe.so"
DEFAULT_DUMP_WORKER = WS / "work" / "live" / "worker" / "a7cr-partdump.so"
DEFAULT_WBI_WORKER = WS / "work" / "screencolor-port" / "round3" / "g1" / "wbi.so"
OUT_ROOT = HERE / "out"

#: audited a7apwrite.so sha256 (must match stage2_manifest.json worker.sha256)
#: stage2-remount build (a7apwrite.c + a7apwrite_remount.h); the OLD stage2 sha
#: was a0253719849e48548578cc6ff4294e89f9db6c48d1c7416d7e8a60ce77cb8da0.
WORKER_SHA = "bc9a6ccb96bfc50724e3f7844c569b3b002bf5e480138ec13a9daa0b013910c8"
#: a7remountprobe.so (standalone /usr remount capability probe)
PROBE_WORKER_SHA = "92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d"
DUMP_WORKER_SHA = A.DUMP_WORKER_SHA
WBI_WORKER_SHA = A.WBI_WORKER_SHA

STAGE2_TOOL = "work/screencolor-port/round7/v4/stage2/stage2_driver.py"
STEP_SCHEMA = "a7cr-s2-step/v1"
RESULT_SCHEMA = "a7cr-s2-result/v2"

# --- /tmp/jiritsu paths (exact-match whitelist; no prefix matching) ---------
S2_REQUEST = "/tmp/jiritsu/a7cr.s2.request"
S2_RESULT = "/tmp/jiritsu/a7cr.s2.result"
S2_REMOUNT = "/tmp/jiritsu/a7cr.s2.remount"   # A7S2M001 remount report (stage2-remount)
WBI_REQUEST = "/tmp/jiritsu/a7cr.wbi.request"
WBI_RESULT = "/tmp/jiritsu/a7cr.wbi.result"
G1_REQUEST = "/tmp/jiritsu/a7cr.g1.request"
G1_RESULT = "/tmp/jiritsu/a7cr.g1.result"
UPD_REQUEST = "/tmp/jiritsu/a7cr.updater.request"
UPD_RESULT = "/tmp/jiritsu/a7cr.updater.result"
UPD_CHUNK = "/tmp/jiritsu/a7cr.updater.chunk"
WORKER_PATH = "/tmp/jiritsu/libJit.so"

S2_ALLOWED_PATHS = frozenset({
    S2_REQUEST, S2_RESULT, S2_REMOUNT, WBI_REQUEST, WBI_RESULT,
    G1_REQUEST, G1_RESULT,
    UPD_REQUEST, UPD_RESULT, UPD_CHUNK, WORKER_PATH,
})
#: read-only-for-the-driver paths (never cmd16-written by the host; the worker
#: itself writes the result/report files)
S2_READONLY_PATHS = frozenset({S2_RESULT, S2_REMOUNT, WBI_RESULT, G1_RESULT,
                                UPD_RESULT, UPD_CHUNK})
#: cmd16 targets (the ONLY camera files this driver asks JIRITSU to write)
S2_WRITABLE_PATHS = frozenset({
    S2_REQUEST, WBI_REQUEST, UPD_REQUEST, WORKER_PATH,
})
S2_TEMP_CLEANUP_PATHS = (
    S2_REQUEST, S2_RESULT, S2_REMOUNT, WBI_REQUEST, WBI_RESULT,
    G1_REQUEST, G1_RESULT, UPD_REQUEST, UPD_RESULT, UPD_CHUNK, WORKER_PATH,
)
PROBE_OUT_NAME = "s2-remount-probe.json"

# --- WBI result ABI (Studio 2.11 wbi.so; same as round3/g1) -----------------
WBI_RESULT_SIZE = A.WBI_RESULT_SIZE
WBI_RESULT_STRUCT = struct.Struct("<8sII9q16s16s32s32sII")
assert WBI_RESULT_STRUCT.size == WBI_RESULT_SIZE

EXIT_OK = 0
EXIT_PREFLIGHT = 2
EXIT_ORCH = 3
EXIT_VERIFY = 4
EXIT_INTERRUPT = 130

STEP_FILES = (
    ("write", "s2-write.json"),
    ("wbi_drop", "s2-wbi-drop.json"),
    ("verify", "s2-verify.json"),
    ("rollback", "s2-rollback.json"),
    ("rollback_wbi_drop", "s2-rollback-wbi-drop.json"),
    ("rollback_verify", "s2-rollback-verify.json"),
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utcstamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def errno_name(n) -> str:
    """'EROFS' etc. for a Linux errno number (30 -> EROFS)."""
    import errno as _errno
    return _errno.errorcode.get(int(n), "?")


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _jsonable(value):
    if isinstance(value, bytes):
        return {"hex": value.hex()}
    if isinstance(value, (set, tuple)):
        return list(value)
    if isinstance(value, Path):
        return str(value)
    return value


def chown_out(out_dir: Path) -> None:
    """When run under sudo -E, give the --out tree back to the invoking user."""
    if os.geteuid() != 0:
        return
    try:
        uid = int(os.environ.get("SUDO_UID", ""))
        gid = int(os.environ.get("SUDO_GID", ""))
    except ValueError:
        return
    try:
        for p in sorted(out_dir.rglob("*"), reverse=True):
            try:
                os.chown(p, uid, gid)
            except OSError:
                pass
        os.chown(out_dir, uid, gid)
    except OSError:
        pass


class EventLog:
    def __init__(self, out_dir: Path):
        self.path = out_dir / "events.jsonl"
        self.t0 = time.monotonic()
        self.out_dir = out_dir

    def record(self, phase, **detail):
        rec = {"ts": utcnow(), "elapsed_s": round(time.monotonic() - self.t0, 3),
               "phase": str(phase)}
        for key, value in detail.items():
            rec[key] = _jsonable(value)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
        return rec


class S2Stop(Exception):
    def __init__(self, reason: str, message: str = "", exit_code: int = EXIT_VERIFY):
        super().__init__(message or reason)
        self.reason = reason
        self.message = message or reason
        self.exit_code = exit_code


def add_check(state: dict, check_id: str, ok, detail: str, hard: bool = True, **extra) -> bool:
    item = {"id": check_id, "ok": bool(ok), "hard": bool(hard), "detail": str(detail)}
    item.update(extra)
    state.setdefault("checks", []).append(item)
    mark = "PASS" if ok else ("FAIL" if hard else "WARN")
    print(f"[s2] {mark:4s} {check_id}: {detail}", flush=True)
    return bool(ok)


def hard_failures(state: dict) -> list[dict]:
    return [c for c in state.get("checks", []) if c.get("hard") and not c["ok"]]


# ---------------------------------------------------------------------------
# S2CameraFiles — cmd 15/16/17/18 bridge with exact-path whitelist
# ---------------------------------------------------------------------------
class S2CameraFiles:
    """cmd 15/16/17/18 bridge for Stage2.

    Extends protocol's 4 updater paths with the wbi/g1/s2 temp paths so the
    existing dump worker (readback) and wbi.so (WBI drop) can be reused.
    Exact-match only.  Only S2_WRITABLE_PATHS can be written via cmd16.
    """

    def __init__(self, session, *, record=None):
        self._session = session
        self.record = record or (lambda *a, **k: None)

    @staticmethod
    def _check(path: str) -> str:
        if path not in S2_ALLOWED_PATHS:
            raise S2Stop("path_not_allowed",
                         f"JIRITSU path not in Stage2 allow-list: {path!r}", EXIT_ORCH)
        return path

    def _send(self, cmd: int, payload: bytes, *, allow_command_failure: bool = False):
        if allow_command_failure and hasattr(self._session, "jiritsu_allow_command_failure"):
            return self._session.jiritsu_allow_command_failure(cmd, payload)
        return self._session.jiritsu(cmd, payload)

    def mount(self) -> None:
        self.record("s2_mount_intent")
        self._send(protocol.CMD_MOUNT, protocol.MOUNT_PAYLOAD)
        self.record("s2_mount_returned")

    def umount(self) -> None:
        self.record("s2_umount_intent")
        self._send(protocol.CMD_MOUNT, protocol.UMOUNT_PAYLOAD)
        self.record("s2_umount_returned")

    @staticmethod
    def _select_payload(path: str) -> bytes:
        encoded = path.encode("ascii")
        if len(encoded) > 510:
            raise S2Stop("path_too_long", f"select path >510 B: {path!r}", EXIT_ORCH)
        return b"\x00" + encoded + b"\x00"

    def write_file(self, path: str, data: bytes) -> None:
        """cmd15 select + cmd16 write. Only S2_WRITABLE_PATHS are accepted."""
        self._check(path)
        if path not in S2_WRITABLE_PATHS:
            raise S2Stop("path_not_writable",
                         f"cmd16 target not in Stage2 writable set: {path!r}", EXIT_ORCH)
        if len(data) > protocol.MAX_CMD16_DATA:
            raise S2Stop("cmd16_payload_too_large",
                         f"{len(data)} B > {protocol.MAX_CMD16_DATA} B", EXIT_ORCH)
        self._send(protocol.CMD_SELECT, self._select_payload(path))
        self._send(protocol.CMD_WRITE, protocol.WRITE_PAYLOAD_PREFIX + data)
        self.record("s2_file_written", path=path, bytes=len(data))

    def read_file(self, path: str) -> bytes:
        self._check(path)
        self._send(protocol.CMD_SELECT, self._select_payload(path))
        return self._send(protocol.CMD_READ, protocol.READ_PAYLOAD)

    def delete_file(self, path: str, *, allow_command_failure: bool = False) -> None:
        self._check(path)
        allow = allow_command_failure and hasattr(self._session, "jiritsu_allow_command_failure")
        selected = self._send(protocol.CMD_SELECT, self._select_payload(path),
                              allow_command_failure=allow)
        if selected is None:
            return
        self._send(protocol.CMD_DELETE, protocol.DELETE_PAYLOAD,
                   allow_command_failure=allow)

    def peek_nonempty(self, path: str) -> bytes | None:
        self._check(path)
        allow = hasattr(self._session, "jiritsu_allow_command_failure")
        selected = self._send(protocol.CMD_SELECT, self._select_payload(path),
                              allow_command_failure=allow)
        if selected is None:
            return None
        raw = self._send(protocol.CMD_READ, protocol.READ_PAYLOAD,
                         allow_command_failure=allow)
        if raw is None:
            return None
        return raw or None

    def clear_outputs(self) -> None:
        """Delete stale updater result/chunk before a dump-worker request
        (readback enumerate uses run_dump.read_enumerate)."""
        for path in (UPD_RESULT, UPD_CHUNK):
            try:
                self.delete_file(path, allow_command_failure=True)
                self.record("stale_output_cleared", path=path)
            except Exception as error:  # noqa: BLE001
                self.record("stale_output_absent", path=path,
                            error=f"{type(error).__name__}: {error}")

    def cleanup_best_effort(self) -> dict:
        results = {}
        for path in S2_TEMP_CLEANUP_PATHS:
            try:
                self.delete_file(path, allow_command_failure=True)
                results[path] = True
            except Exception as error:  # noqa: BLE001
                results[path] = f"{type(error).__name__}: {error}"
        self.record("s2_cleanup", **{Path(k).name: v for k, v in results.items()})
        return results


def probe_leftovers(files: S2CameraFiles) -> list[str]:
    leftover = []
    for path in sorted(S2_ALLOWED_PATHS):
        try:
            data = files.peek_nonempty(path)
        except S2Stop:
            raise
        if data:
            leftover.append(path)
    return leftover


def read_result_with_wait(files: S2CameraFiles, path: str, *, timeout: float = 15.0) -> bytes | None:
    """Bounded read poll for the result file to appear after the worker upload."""
    deadline = time.monotonic() + timeout
    while True:
        data = files.peek_nonempty(path)
        if data:
            return data
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.25)


# ---------------------------------------------------------------------------
# WBI result parse/check (identical to round3/g1)
# ---------------------------------------------------------------------------
def parse_wbi_result(raw: bytes) -> dict | None:
    if len(raw) != WBI_RESULT_SIZE:
        return None
    v = WBI_RESULT_STRUCT.unpack(raw)
    names = ("magic", "version", "mode", "status", "cleanup", "euid", "pid",
             "drop_write", "drop_close", "mode_write", "mode_close", "log_status",
             "before_mode", "after_mode", "before_dev", "after_dev",
             "fresh_drop_log", "reserved")
    return dict(zip(names, v))


def check_wbi_result(res: dict) -> list[tuple[str, bool, str]]:
    def strip0(x: bytes) -> bytes:
        return x.rstrip(b"\0")

    return [
        ("wbi_magic_abi", res["magic"] == b"A7WBR001" and res["version"] == 1
         and res["mode"] == 1,
         f"magic={res['magic']!r} version={res['version']} mode={res['mode']}"),
        ("wbi_status", res["status"] == 0,
         f"status={res['status']} log_status={res['log_status']}"),
        ("wbi_cleanup_euid_pid", res["cleanup"] == 0 and res["euid"] == 0 and res["pid"] > 0,
         f"cleanup={res['cleanup']} euid={res['euid']} pid={res['pid']}"),
        ("wbi_drop_write", res["drop_write"] == 1 and res["drop_close"] == 0,
         f"drop_write={res['drop_write']} drop_close={res['drop_close']}"),
        ("wbi_mode_write", res["mode_write"] == 1 and res["mode_close"] == 0,
         f"mode_write={res['mode_write']} mode_close={res['mode_close']}"),
        ("wbi_before_mode", strip0(res["before_mode"]) == b"2\n", repr(res["before_mode"])),
        ("wbi_after_mode", strip0(res["after_mode"]) == b"0\n", repr(res["after_mode"])),
        ("wbi_dev_unchanged", strip0(res["before_dev"]) == b"*wbi4\n"
         and strip0(res["after_dev"]) == b"*wbi4\n",
         f"before_dev={strip0(res['before_dev'])!r} after_dev={strip0(res['after_dev'])!r}"),
        ("wbi_fresh_drop_log", res["fresh_drop_log"] == 1 and res["log_status"] == 0,
         f"fresh_drop_log={res['fresh_drop_log']} log_status={res['log_status']}"),
        ("wbi_reserved_zero", res["reserved"] == 0, f"reserved={res['reserved']}"),
    ]


def wbi_result_digest(res: dict) -> dict:
    out = {}
    for k, v in res.items():
        if isinstance(v, bytes):
            out[k] = (v.decode("ascii", "replace") if k == "magic"
                      else v.rstrip(b"\0").decode("ascii", "replace"))
        else:
            out[k] = v
    out["ok"] = all(ok for _i, ok, _d in check_wbi_result(res))
    return out


# ---------------------------------------------------------------------------
# manifest / plan loading
# ---------------------------------------------------------------------------
def load_manifest(path: Path, *, expect_worker_sha: str | None = None) -> dict:
    m = load_json(path)
    if not isinstance(m, dict):
        raise S2Stop("manifest_unreadable", f"cannot read manifest: {path}", EXIT_PREFLIGHT)
    if m.get("schema") != "a7cr-s2-manifest/v1":
        raise S2Stop("manifest_schema", f"unexpected manifest schema {m.get('schema')!r}",
                     EXIT_PREFLIGHT)
    if not isinstance(m.get("variants"), dict) or not m["variants"]:
        raise S2Stop("manifest_variants", "manifest has no variants", EXIT_PREFLIGHT)
    w = m.get("worker") or {}
    if expect_worker_sha and w.get("sha256") and w["sha256"] != expect_worker_sha:
        raise S2Stop("manifest_worker_sha",
                     f"manifest worker sha {w['sha256']} != --expect-worker-sha256 "
                     f"{expect_worker_sha}", EXIT_PREFLIGHT)
    return m


def resolve_win_path(manifest_path: Path, rel: str) -> Path:
    p = Path(rel)
    if p.is_absolute():
        return p
    return (manifest_path.parent / p).resolve()


def targets_from_arg(spec: str | None, variant_entry: dict) -> list[str]:
    have = list(variant_entry["targets"].keys())
    order = [t for t in A.TARGET_ORDER if t in have] + [t for t in have if t not in A.TARGET_ORDER]
    if not spec or spec == "all":
        return order
    wanted = [x.strip() for x in spec.split(",") if x.strip()]
    bad = [x for x in wanted if x not in have]
    if bad:
        raise S2Stop("unknown_target", f"unknown target(s) {bad}; have {have}", EXIT_PREFLIGHT)
    if not wanted:
        raise S2Stop("no_targets", "--targets is empty", EXIT_PREFLIGHT)
    return [t for t in order if t in wanted]


def load_doc(path: Path, *, direction: str, target: str) -> dict:
    doc = load_json(path)
    if doc is None:
        raise S2Stop("windows_unreadable", f"cannot read windows JSON: {path}", EXIT_PREFLIGHT)
    errs = A.validate_windows_doc(doc)
    if errs:
        raise S2Stop("windows_invalid", f"{path.name}: {'; '.join(errs[:8])}", EXIT_PREFLIGHT)
    if doc.get("target") != target:
        raise S2Stop("windows_target", f"{path.name}: target {doc.get('target')!r} != {target!r}",
                     EXIT_PREFLIGHT)
    if doc.get("direction") != direction:
        raise S2Stop("windows_direction",
                     f"{path.name}: direction {doc.get('direction')!r} != {direction!r}",
                     EXIT_PREFLIGHT)
    return doc


class Plan:
    def __init__(self, *, manifest_path: Path, manifest: dict, variant: str,
                 direction: str, targets: list[str], docs: dict, requests: dict):
        self.manifest_path = manifest_path
        self.manifest = manifest
        self.variant = variant
        self.direction = direction
        self.targets = targets
        self.docs = docs
        self.requests = requests

    def summary(self) -> dict:
        out = {}
        for t in self.targets:
            d = self.docs[t]
            r = self.requests[t]
            out[t] = {
                "target_id": d["target_id"],
                "runtime_path": d["runtime_path"],
                "direction": self.direction,
                "before_sha256": d["before_sha256"],
                "after_sha256": d["after_sha256"],
                "before_size": d["before_size"],
                "after_size": d["after_size"],
                "window_count": d["window_count"],
                "before_bytes": d["before_bytes"],
                "after_bytes": d["after_bytes"],
                "changed_bytes": d.get("changed_bytes"),
                "appended_bytes": d.get("appended_bytes", 0),
                "request_bytes": len(r),
                "request_sha256": sha256_hex(r),
                "flags": d.get("flags", 0),
            }
        return out


def build_plan(args, *, direction: str, manifest_path: Path | None = None) -> Plan:
    mpath = Path(manifest_path or getattr(args, "manifest", None)
                 or DEFAULT_MANIFEST).expanduser().resolve()
    manifest = load_manifest(mpath, expect_worker_sha=getattr(args, "expect_worker_sha256", None))
    variant = getattr(args, "variant", None) or manifest.get("default_variant")
    if variant not in manifest["variants"]:
        raise S2Stop("unknown_variant",
                     f"variant {variant!r} not in {sorted(manifest['variants'])}", EXIT_PREFLIGHT)
    ventry = manifest["variants"][variant]
    targets = targets_from_arg(getattr(args, "targets", None), ventry)
    docs: dict[str, dict] = {}
    requests: dict[str, bytes] = {}
    for t in targets:
        tinfo = ventry["targets"].get(t)
        if not tinfo:
            raise S2Stop("target_missing", f"variant {variant} has no target {t}", EXIT_PREFLIGHT)
        wrel = (tinfo.get("windows") or {}).get(direction)
        if not wrel:
            raise S2Stop("windows_missing", f"{variant}/{t}: no windows entry for {direction}",
                         EXIT_PREFLIGHT)
        doc = load_doc(resolve_win_path(mpath, wrel), direction=direction, target=t)
        # cross-check the manifest target summary agrees with the document
        if tinfo.get("stock_sha256") and direction in ("install", "zero-change"):
            if doc["before_sha256"] != tinfo["stock_sha256"]:
                raise S2Stop("windows_stock_sha",
                             f"{variant}/{t}: doc before sha != manifest stock sha",
                             EXIT_PREFLIGHT)
        if tinfo.get("candidate_sha256") and direction == "install":
            if doc["after_sha256"] != tinfo["candidate_sha256"]:
                raise S2Stop("windows_candidate_sha",
                             f"{variant}/{t}: doc after sha != manifest candidate sha",
                             EXIT_PREFLIGHT)
        wins = A.windows_from_json(doc)
        req = A.build_request(target_id=doc["target_id"], windows=wins,
                              file_size_before=doc["before_size"],
                              file_size_after=doc["after_size"],
                              expect_before_sha=doc["before_sha256"],
                              expect_after_sha=doc["after_sha256"],
                              mode=A.MODE_WRITE, flags=int(doc.get("flags", 0)))
        if len(req) > A.MAX_REQUEST_HOST:
            raise S2Stop("request_too_large",
                         f"{t}: request {len(req)} B > cmd16 data cap {A.MAX_REQUEST_HOST}",
                         EXIT_PREFLIGHT)
        try:
            parsed = A.parse_request(req)
            if parsed["window_count"] != doc["window_count"]:
                raise ValueError("window_count mismatch")
        except ValueError as exc:
            raise S2Stop("request_invalid", f"{t}: built request invalid: {exc}", EXIT_PREFLIGHT)
        docs[t] = doc
        requests[t] = req
    return Plan(manifest_path=mpath, manifest=manifest, variant=variant,
                direction=direction, targets=targets, docs=docs, requests=requests)


def expectation_for(plan: Plan, state: str) -> dict:
    """Expected readback spec for state in {'stock','candidate'} from the plan docs.

    Uses the *install* document (stock/candidate canonical) when available;
    plan.docs may be a zero-change or rollback doc, so re-load install docs
    via the manifest for robustness.
    """
    out = {}
    ventry = plan.manifest["variants"][plan.variant]
    for t in plan.targets:
        tinfo = ventry["targets"][t]
        wrel = (tinfo.get("windows") or {}).get("install")
        doc = load_doc(resolve_win_path(plan.manifest_path, wrel), direction="install", target=t)
        if state == "stock":
            sha, size = doc["before_sha256"], doc["before_size"]
            checks = [(int(w["offset"]), bytes.fromhex(w["before_hex"]))
                      for w in doc["windows"] if int(w["before_len"]) > 0]
        elif state == "candidate":
            sha, size = doc["after_sha256"], doc["after_size"]
            checks = [(int(w["offset"]), bytes.fromhex(w["after_hex"]))
                      for w in doc["windows"]]
        else:
            raise ValueError(f"unknown state {state!r}")
        out[t] = {"sha256": sha, "size": size, "windows": checks,
                  "inode": tinfo.get("inode")}
    return out


# ---------------------------------------------------------------------------
# readback: enumerate -> /dev/cnflasha15 -> ext2 extract via dump worker
# ---------------------------------------------------------------------------
def _ext2_inode_extra(reader, path: str) -> dict:
    """Read i_blocks (512 B sectors) + raw i_size from the ext2 inode."""
    ext = g0_read.open_ext2_on_reader(reader)
    ino = ext.resolve(path)
    group = (ino - 1) // ext.inodes_per_group
    index = (ino - 1) % ext.inodes_per_group
    gd = ext.pread(ext.gd_block * ext.bs + group * 32, 32)
    table = struct.unpack("<I", gd[8:12])[0]
    raw = ext.pread(table * ext.bs + index * ext.inode_size, ext.inode_size)
    i_size = struct.unpack("<I", raw[4:8])[0]
    i_blocks = struct.unpack("<I", raw[28:32])[0]
    return {"inode": ino, "i_blocks_sectors": i_blocks, "i_size": i_size,
            "block_size": ext.bs, "inode_size": ext.inode_size}


def do_readback(files: S2CameraFiles, dump_worker_bytes: bytes, plan: Plan,
                expected_state: str, *, events: EventLog, state: dict,
                chunk_timeout: float = 300.0) -> dict:
    """Fresh readback of all 3 Stage2 targets from /dev/cnflasha15 (ext2).

    Enumerate -> WorkerRangeSource -> CachedWindowReader -> tools/ext2.py inode
    block map (via g0_read.extract_ext2_file).  Compares sha256, size, inode,
    i_blocks and every window's expected bytes.
    """
    print(f"[s2] readback: enumerate -> /dev/cnflasha15 -> ext2 extract "
          f"{plan.targets} (expect {expected_state})", flush=True)
    enumer, enum_seconds = run_dump.read_enumerate(files, dump_worker_bytes)
    entry = enumer.by_name("cnflasha15")
    if entry is None or entry.open_status != "ok":
        raise S2Stop("readback_enumerate_missing_cnflasha15",
                     "enumerate did not report /dev/cnflasha15 as open(ok)", EXIT_ORCH)
    if entry.size != A.NFLASHA15_SIZE:
        raise S2Stop("readback_cnflasha15_size",
                     f"/dev/cnflasha15 size={entry.size} != {A.NFLASHA15_SIZE}", EXIT_VERIFY)
    add_check(state, "readback_cnflasha15_enumerated", True,
              f"/dev/cnflasha15 size={entry.size} enum_seconds={enum_seconds:.2f}")

    t0 = time.monotonic()
    source = g0_read.WorkerRangeSource(
        files, dump_worker_bytes, name="nflasha15", device_path="/dev/cnflasha15",
        size=entry.size, chunk_timeout=chunk_timeout, log=events,
    )
    reader = g0_read.CachedWindowReader(source, protocol.MAX_CHUNK)
    exp = expectation_for(plan, expected_state)
    per_target = {}
    all_ok = True
    for t in plan.targets:
        meta = A.TARGETS[t]
        in_part = meta["partition_path"]
        data, emeta = g0_read.extract_ext2_file(reader, in_part)
        sha = sha256_hex(data)
        extra = _ext2_inode_extra(reader, in_part)
        spec = exp[t]
        mism = []
        for off, want in spec["windows"]:
            got = data[off:off + len(want)]
            if got != want:
                mism.append({"offset": off, "offset_hex": hex(off),
                             "expected_len": len(want), "got_len": len(got),
                             "expected_sha256": sha256_hex(want),
                             "got_sha256": sha256_hex(got)})
        sha_ok = sha == spec["sha256"]
        size_ok = len(data) == spec["size"]
        win_ok = not mism
        inode_ok = extra["inode"] == spec.get("inode") if spec.get("inode") else None
        per_target[t] = {
            "sha256": sha, "size": len(data),
            "expected_sha256": spec["sha256"], "expected_size": spec["size"],
            "equal_expected": sha_ok and size_ok,
            "inode": extra["inode"], "expected_inode": spec.get("inode"),
            "inode_matches": inode_ok,
            "i_blocks_sectors": extra["i_blocks_sectors"],
            "i_size": extra["i_size"],
            "window_count": len(spec["windows"]),
            "window_bytes": sum(len(b) for _o, b in spec["windows"]),
            "window_mismatches": mism,
            "windows_all_match": win_ok,
            "extract_meta": {k: v for k, v in emeta.items() if k != "extract"},
        }
        all_ok = all_ok and sha_ok and size_ok and win_ok
        add_check(state, f"readback_{t}_sha256", sha_ok,
                  f"sha256={sha} expected={spec['sha256']}")
        add_check(state, f"readback_{t}_size", size_ok,
                  f"size={len(data)} expected={spec['size']}")
        add_check(state, f"readback_{t}_windows", win_ok,
                  f"{len(spec['windows'])} windows / {per_target[t]['window_bytes']} B; "
                  f"mismatches={len(mism)}")
        if inode_ok is not None:
            add_check(state, f"readback_{t}_inode", inode_ok,
                      f"inode={extra['inode']} expected={spec.get('inode')}", hard=False)
    seconds = time.monotonic() - t0
    rb = {
        "device_path": "/dev/cnflasha15",
        "partition": "nflasha15",
        "fs": "ext2",
        "expected_state": expected_state,
        "targets": per_target,
        "all_ok": all_ok,
        "enum_seconds": round(enum_seconds, 2),
        "seconds": round(seconds, 2),
        "window_fetches": reader.window_fetches,
        "bytes_fetched": reader.bytes_fetched,
        "source_calls": source.calls,
        "source_bytes": source.bytes_read,
    }
    events.record("s2_readback_done", expected_state=expected_state, all_ok=all_ok,
                  seconds=round(seconds, 2), window_fetches=reader.window_fetches)
    state["readback"] = rb
    if not all_ok:
        failed = [t for t in plan.targets if not per_target[t]["equal_expected"]
                  or not per_target[t]["windows_all_match"]]
        raise S2Stop("readback_mismatch",
                     f"readback mismatch for {failed} (expected_state={expected_state})",
                     EXIT_VERIFY)
    return rb


# ---------------------------------------------------------------------------
# output dir + state skeleton
# ---------------------------------------------------------------------------
def base_state(step: str) -> dict:
    return {
        "schema": STEP_SCHEMA,
        "step": step,
        "tool": STAGE2_TOOL,
        "driver_sha256": sha256_file(Path(__file__).resolve()),
        "started_utc": utcnow(),
        "finished_utc": None,
        "duration_seconds": None,
        "camera_io": False,
        "mock": False,
        "status": "FAIL",
        "stop_reason": "not_finished",
        "reason": "",
        "exit_code": EXIT_VERIFY,
        "host": {"euid": os.geteuid(), "python": platform.python_version(),
                 "platform": platform.platform()},
        "checks": [],
        "warnings": [],
    }


def prepare_out(args, *, need_existing: bool = False) -> Path:
    if getattr(args, "out", None):
        out = Path(args.out).expanduser()
        if not out.is_absolute():
            out = Path.cwd() / out
        out = out.resolve()
    elif need_existing:
        candidates = sorted(OUT_ROOT.glob("s2-*"), key=lambda p: p.stat().st_mtime, reverse=True)
        candidates = [c for c in candidates if (c / "s2-write.json").is_file()]
        if not candidates:
            raise S2Stop("out_dir_missing",
                         "no --out given and no previous s2-* out dir with s2-write.json found",
                         EXIT_PREFLIGHT)
        out = candidates[0]
    else:
        out = (OUT_ROOT / f"s2-{utcstamp()}").resolve()
    if need_existing and not out.is_dir():
        raise S2Stop("out_dir_missing", f"--out directory does not exist: {out}", EXIT_PREFLIGHT)
    out.mkdir(parents=True, exist_ok=True)
    if not need_existing and not getattr(args, "force", False):
        if any((out / f).is_file() for _n, f in STEP_FILES) or \
                (out / PROBE_OUT_NAME).is_file():
            raise S2Stop("out_dir_not_empty",
                         f"{out} already has Stage2 evidence; use a fresh --out (or --force)",
                         EXIT_PREFLIGHT)
    return out


def _step_result(state: dict, exit_code: int) -> None:
    state["finished_utc"] = utcnow()
    try:
        t0 = datetime.strptime(state["started_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
        state["duration_seconds"] = round((datetime.now(timezone.utc) - t0).total_seconds(), 1)
    except Exception:  # noqa: BLE001
        state["duration_seconds"] = None
    state["exit_code"] = exit_code


def record_failure(state: dict, error: BaseException, *, default_exit: int = EXIT_ORCH) -> int:
    if isinstance(error, S2Stop):
        state["status"] = "FAIL"
        state["stop_reason"] = error.reason
        state["reason"] = error.message
        return error.exit_code
    if isinstance(error, protocol.PreflightRefused):
        state["status"] = "FAIL"
        state["stop_reason"] = "preflight_refused"
        state["reason"] = str(error)
        return EXIT_PREFLIGHT
    if isinstance(error, protocol.VerificationError):
        state["status"] = "FAIL"
        state["stop_reason"] = "verification_failed"
        state["reason"] = str(error)
        return EXIT_VERIFY
    if isinstance(error, protocol.OrchError):
        state["status"] = "FAIL"
        state["stop_reason"] = "orch_error"
        state["reason"] = str(error)
        return default_exit
    if isinstance(error, KeyboardInterrupt):
        state["status"] = "FAIL"
        state["stop_reason"] = "interrupted"
        state["reason"] = "KeyboardInterrupt"
        return EXIT_INTERRUPT
    state["status"] = "FAIL"
    state["stop_reason"] = "unexpected_exception"
    state["reason"] = f"{type(error).__name__}: {error}"
    return default_exit


# ---------------------------------------------------------------------------
# shared preflight helpers
# ---------------------------------------------------------------------------
def _check_worker(path: Path, expected_sha: str | None, label: str, state: dict,
                  *, need_elf: bool = True) -> bytes:
    if not path.is_file():
        add_check(state, f"{label}_present", False, str(path))
        raise S2Stop(f"{label}_missing", f"{label} not found: {path}", EXIT_PREFLIGHT)
    data = path.read_bytes()
    got = sha256_hex(data)
    ok = (not expected_sha) or got == expected_sha
    add_check(state, f"{label}_sha256", ok,
              f"{path.name} {len(data)} B sha256={got}"
              + (f" expected={expected_sha}" if expected_sha else ""))
    if not ok:
        raise S2Stop(f"{label}_sha_mismatch",
                     f"{label} sha256={got} != audited {expected_sha}", EXIT_PREFLIGHT)
    if need_elf:
        is_elf = data[:4] == b"\x7fELF"
        add_check(state, f"{label}_elf", is_elf,
                  f"magic={data[:4]!r} e_machine="
                  f"{struct.unpack_from('<H', data, 18)[0] if len(data) > 20 else '?'}")
        if not is_elf:
            raise S2Stop(f"{label}_not_elf", f"{label} is not an ELF: {path}", EXIT_PREFLIGHT)
    return data


def _identity_preflight(state: dict, args) -> dict:
    """Read-only USB identity / state checks before any service session."""
    if getattr(args, "test_mock_root", None):
        add_check(state, "mock_mode", True,
                  f"--test-mock-root {args.test_mock_root} (no USB, no root)")
        state["mock"] = True
        state["device"] = {"mock_root": str(args.test_mock_root)}
        return {}
    try:
        snapshot = backend_mod.sony_usb_snapshot()
    except Exception as error:  # noqa: BLE001
        add_check(state, "usb_enumeration", False, f"{type(error).__name__}: {error}")
        raise
    state.setdefault("device", {})["usb_devices_before"] = snapshot
    pids = [d.get("pid") for d in snapshot if isinstance(d, dict)]
    add_check(state, "usb_mode_0e86_before", "0e86" in pids,
              f"PIDs={pids or ['(none)']} (expect 0e86)")
    if "0e86" not in pids:
        raise S2Stop("camera_not_in_msc_0e86",
                     f"camera is not in normal MSC 0e86: PIDs={pids}", EXIT_PREFLIGHT)
    backend_mod.assert_no_service_or_brick_state()
    add_check(state, "no_0336_or_brick_state", True, "no 0336/0D68/096F before auth")
    identity = backend_mod.require_single_a7cr(
        expected_serial_sha256=args.expect_serial_sha256,
        expected_body_sn=args.expect_sn,
    )
    state["device"].update({
        "model": identity.get("model"), "normal_usb": identity.get("normal_usb"),
        "usb_serial": identity.get("usb_serial"),
        "usb_serial_sha256": identity.get("usb_serial_sha256"),
        "bus": identity.get("bus"), "ports": identity.get("ports"),
    })
    add_check(state, "camera_identity", True,
              f"exactly one {identity.get('model')} {identity.get('normal_usb')} "
              f"SN={identity.get('usb_serial')} bus={identity.get('bus')} "
              f"ports={identity.get('ports')}")
    return identity


def _open_backend(args):
    mock_root = getattr(args, "test_mock_root", None)
    if mock_root:
        from tests.mock_camera import MockBackend  # local, test-only
        return MockBackend(Path(mock_root))
    return backend_mod.get_backend(
        "live",
        expected_serial_sha256=args.expect_serial_sha256,
        expected_body_sn=args.expect_sn,
    )


def _cleanup_and_umount(files: S2CameraFiles, state: dict, events: EventLog) -> None:
    try:
        cleanup = files.cleanup_best_effort()
        state.setdefault("cleanup", {}).update(cleanup)
        cleaned = all(v is True for v in cleanup.values())
        add_check(state, "cleanup_camera_temp", cleaned,
                  f"cmd18 cleanup: {sum(1 for v in cleanup.values() if v is True)}"
                  f"/{len(cleanup)} ok", hard=False)
    except Exception as error:  # noqa: BLE001
        state.setdefault("cleanup", {})["error"] = f"{type(error).__name__}: {error}"
        add_check(state, "cleanup_camera_temp", False,
                  f"{type(error).__name__}: {error}", hard=False)
        events.record("s2_cleanup_exception", error=f"{type(error).__name__}: {error}")
    try:
        files.umount()
        add_check(state, "umount", True, "cmd2 umount returned")
    except Exception as error:  # noqa: BLE001
        add_check(state, "umount", False, f"{type(error).__name__}: {error}", hard=False)
        events.record("s2_umount_exception", error=f"{type(error).__name__}: {error}")


def _post_session_snapshot(state: dict) -> None:
    if state.get("mock"):
        return
    try:
        after = backend_mod.sony_usb_snapshot()
    except Exception as error:  # noqa: BLE001
        state.setdefault("device", {})["usb_devices_after_error"] = \
            f"{type(error).__name__}: {error}"
        return
    state.setdefault("device", {})["usb_devices_after"] = after
    pids = [d.get("pid") for d in after if isinstance(d, dict)]
    add_check(state, "camera_returned_0e86_after", "0e86" in pids,
              f"after session PIDs={pids or ['(none)']}", hard=False)


# ---------------------------------------------------------------------------
# write / rollback session (shared implementation)
# ---------------------------------------------------------------------------
def _run_apply(args, *, step: str, direction: str) -> int:
    """step is 'write' or 'rollback'; direction is 'install'|'zero-change'|'rollback'."""
    # rollback re-uses the write evidence dir (its prior-write gate is checked below)
    out_dir = prepare_out(args, need_existing=(step == "rollback"))
    events = EventLog(out_dir)
    state = base_state(step)
    state["out_dir"] = str(out_dir)
    state["plan"] = direction
    events.record(f"s2_{step}_start", out=str(out_dir), direction=direction,
                  argv=[str(x) for x in _sys.argv])
    t0 = time.monotonic()
    exit_code = EXIT_VERIFY
    wbi_rc = EXIT_OK
    try:
        # ---- 0) host preflight -------------------------------------------
        state["phase"] = "preflight"
        if not getattr(args, "test_mock_root", None):
            add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
            if os.geteuid() != 0:
                raise S2Stop("euid_not_root",
                             "Stage2 write needs euid 0: sudo -E /usr/local/bin/python3 ...",
                             EXIT_PREFLIGHT)
        else:
            add_check(state, "euid_root", True, "skipped in --test-mock-root mode")

        # ---- prior evidence gates for rollback (+ partial-recovery target selection)
        rollback_evidence = None
        if step == "rollback":
            w = load_json(out_dir / "s2-write.json")
            if not isinstance(w, dict) or w.get("plan") != "install":
                add_check(state, "prior_write_evidence_pass", False,
                          f"s2-write.json plan={(w or {}).get('plan')} "
                          f"status={(w or {}).get('status')}")
                raise S2Stop("prior_write_evidence_missing",
                             "rollback requires s2-write.json with plan=install "
                             f"in {out_dir}", EXIT_PREFLIGHT)
            write_pass = w.get("status") == "PASS"
            succeeded = [t for t, r in (w.get("results") or {}).items()
                         if isinstance(r, dict) and r.get("status") == 0]
            explicit_targets = getattr(args, "targets", "all") not in (None, "", "all")
            if not write_pass:
                # partial recovery: roll back only the targets the failed write
                # actually changed (result status 0); refuse to guess if none.
                if not explicit_targets:
                    if not succeeded:
                        add_check(state, "partial_rollback_targets", False,
                                  "s2-write.json FAIL and no target result status=0")
                        raise S2Stop("no_partial_rollback_targets",
                                     "s2-write.json FAIL and no target was modified "
                                     "(no result status=0); nothing to roll back",
                                     EXIT_PREFLIGHT)
                    order = [t for t in A.TARGET_ORDER if t in succeeded]
                    args.targets = ",".join(order)
                    state["partial_rollback_auto_targets"] = order
            rollback_evidence = {
                "write_status": w.get("status"), "write_pass": write_pass,
                "succeeded_targets": succeeded, "explicit_targets": explicit_targets,
                "auto_targets": list(state.get("partial_rollback_auto_targets", [])),
            }
            state["rollback_evidence"] = rollback_evidence

        plan = build_plan(args, direction=direction)
        state["manifest"] = {"path": str(plan.manifest_path),
                             "sha256": sha256_file(plan.manifest_path)}
        state["variant"] = plan.variant
        state["targets"] = plan.targets
        state["plan_summary"] = plan.summary()
        add_check(state, "plan_valid", True,
                  f"variant={plan.variant} direction={direction} targets={plan.targets} "
                  f"requests={sum(len(r) for r in plan.requests.values())} B")
        for t, s in state["plan_summary"].items():
            print(f"[s2]   plan {t}: before={s['before_sha256'][:12]}… "
                  f"after={s['after_sha256'][:12]}… windows={s['window_count']} "
                  f"({s['before_bytes']}->{s['after_bytes']} B) request={s['request_bytes']} B",
                  flush=True)
        (out_dir / "s2-plan.json").write_text(
            json.dumps({"schema": "a7cr-s2-plan/v1", "step": step,
                        "direction": direction, "variant": plan.variant,
                        "targets": plan.targets, "plan": plan.summary(),
                        "manifest": str(plan.manifest_path),
                        "manifest_sha256": sha256_file(plan.manifest_path)},
                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        # prior evidence gate: PASS write, or an explicit/auto partial recovery
        if step == "rollback" and rollback_evidence is not None:
            write_pass = rollback_evidence["write_pass"]
            add_check(state, "prior_write_evidence_pass", write_pass,
                      f"s2-write.json status={rollback_evidence['write_status']} "
                      f"(write_pass={write_pass}; rollback targets={plan.targets})",
                      hard=False)
            targets_ok = (write_pass or rollback_evidence["explicit_targets"]
                          or set(plan.targets) <= set(rollback_evidence["succeeded_targets"]))
            add_check(state, "rollback_authorized", targets_ok,
                      f"write_pass={write_pass} "
                      f"explicit={rollback_evidence['explicit_targets']} "
                      f"targets={plan.targets} "
                      f"succeeded={rollback_evidence['succeeded_targets']}")
            if not targets_ok:
                raise S2Stop("prior_write_evidence_missing",
                             "rollback requires a PASS s2-write.json with plan=install, "
                             "or --targets limited to targets the failed write changed; "
                             f"in {out_dir}", EXIT_PREFLIGHT)

        worker_path = Path(args.worker).expanduser().resolve()
        worker_bytes = _check_worker(worker_path, args.expect_worker_sha256,
                                     "a7apwrite_worker", state)
        dump_worker_bytes = _check_worker(Path(args.dump_worker).expanduser().resolve(),
                                          DUMP_WORKER_SHA, "dump_worker", state)
        wbi_bytes = None
        if getattr(args, "wbi_drop", False):
            wbi_bytes = _check_worker(Path(args.wbi_worker).expanduser().resolve(),
                                      WBI_WORKER_SHA, "wbi_worker", state)

        # stage the 3 request blobs on disk (evidence) before touching camera
        for t in plan.targets:
            req = plan.requests[t]
            (out_dir / f"s2-request-{t}.bin").write_bytes(req)
            add_check(state, f"request_{t}_built", True,
                      f"{len(req)} B sha256={sha256_hex(req)[:16]}… "
                      f"windows={plan.docs[t]['window_count']}")
        free = os.statvfs(str(out_dir)).f_bavail * os.statvfs(str(out_dir)).f_frsize
        add_check(state, "host_free_space", free >= 64 * 1024 * 1024,
                  f"free={free // (1024 * 1024)} MiB at {out_dir}", hard=False)

        _identity_preflight(state, args)

        # ---- 1) one session: mount -> (3x request/worker/result) -> readback
        state["camera_io"] = True
        backend = _open_backend(args)
        status_ok = False
        results: dict[str, dict] = {}
        raw_results: dict[str, bytes] = {}
        with backend.open(record=events.record) as session:
            state.setdefault("device", {})["service_entered"] = bool(
                getattr(session, "entered", False))
            add_check(state, "service_mode_entered",
                      bool(getattr(session, "entered", False))
                      or bool(getattr(args, "test_mock_root", None)),
                      "normal MSC auth -> 0336 -> second auth (LiveSession)" if not
                      getattr(args, "test_mock_root", None) else "mock session")
            files = S2CameraFiles(session, record=events.record)
            try:
                events.record("s2_session_mount")
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")

                leftovers = probe_leftovers(files)
                state.setdefault("device", {})["leftovers_before"] = leftovers
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    events.record("s2_leftover_cleanup_intent", leftovers=leftovers)
                    files.cleanup_best_effort()
                    leftovers = probe_leftovers(files)
                    state["device"]["leftovers_after_cleanup"] = leftovers
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise S2Stop("leftover_tmp_jiritsu",
                                 "camera /tmp/jiritsu has leftovers; refusing to write: "
                                 + ", ".join(leftovers), EXIT_PREFLIGHT)

                for t in plan.targets:
                    req = plan.requests[t]
                    doc = plan.docs[t]
                    events.record("s2_target_start", target=t, direction=direction,
                                  request_bytes=len(req))
                    print(f"[s2] {step}: target {t} — stage request "
                          f"({len(req)} B) + upload worker", flush=True)
                    files.write_file(S2_REQUEST, req)
                    staged = files.read_file(S2_REQUEST)
                    req_ok = staged == req
                    add_check(state, f"{t}_request_staged_readback", req_ok,
                              f"cmd16 {S2_REQUEST} {len(req)} B -> cmd17 "
                              f"sha256={sha256_hex(staged)}")
                    if not req_ok:
                        raise S2Stop("request_staged_mismatch",
                                     f"{t}: staged request sha256={sha256_hex(staged)} "
                                     f"!= {sha256_hex(req)}", EXIT_VERIFY)

                    # stage2-remount: clear a stale A7S2M001 report from the
                    # previous target before uploading the worker (a fresh one
                    # is expected after every worker run)
                    files.delete_file(S2_REMOUNT, allow_command_failure=True)
                    if files.peek_nonempty(S2_REMOUNT) is not None:
                        raise S2Stop("remount_report_stale",
                                     f"{t}: stale {S2_REMOUNT} still present before "
                                     f"worker upload", EXIT_VERIFY)

                    events.record("s2_worker_upload_intent", target=t,
                                  sha256=sha256_hex(worker_bytes), bytes=len(worker_bytes))
                    files.write_file(WORKER_PATH, worker_bytes)
                    events.record("s2_worker_upload_returned", target=t)

                    raw_result = read_result_with_wait(files, S2_RESULT,
                                                       timeout=args.result_timeout)
                    if raw_result is None:
                        raise S2Stop("result_missing",
                                     f"{t}: {S2_RESULT} not present after worker upload "
                                     f"(waited {args.result_timeout}s)", EXIT_ORCH)
                    (out_dir / f"s2-result-{t}.bin").write_bytes(raw_result)
                    res = A.parse_result(raw_result)
                    if res is None:
                        raise S2Stop("result_malformed",
                                     f"{t}: result len={len(raw_result)} "
                                     f"magic={raw_result[:8]!r}", EXIT_VERIFY)
                    results[t] = res
                    raw_results[t] = raw_result
                    state["results"] = {k: A.result_digest(v) for k, v in results.items()}
                    state.setdefault("result_files", {})[t] = f"s2-result-{t}.bin"

                    # --- stage2-remount: read + check the A7S2M001 report ---
                    raw_report = read_result_with_wait(
                        files, S2_REMOUNT, timeout=min(args.result_timeout, 5.0))
                    if raw_report is None:
                        add_check(state, f"{t}_remount_report_present", False,
                                  f"{S2_REMOUNT} missing after worker upload")
                        raise S2Stop("remount_report_missing",
                                     f"{t}: {S2_REMOUNT} not present after worker "
                                     f"upload", EXIT_VERIFY)
                    (out_dir / f"s2-remount-{t}.bin").write_bytes(raw_report)
                    rep = A.parse_remount_report(raw_report)
                    if rep is None:
                        add_check(state, f"{t}_remount_report_parses", False,
                                  f"len={len(raw_report)} magic={raw_report[:8]!r}")
                        raise S2Stop("remount_report_malformed",
                                     f"{t}: remount report len={len(raw_report)} "
                                     f"magic={raw_report[:8]!r}", EXIT_VERIFY)
                    add_check(state, f"{t}_remount_report_parses", True,
                              f"len={len(raw_report)} status={rep['status']} "
                              f"({rep['status_name']})")
                    state.setdefault("remount", {})[t] = A.remount_digest(rep)
                    state.setdefault("remount_files", {})[t] = f"s2-remount-{t}.bin"
                    rchecks = A.check_remount_report(
                        rep, kind=A.RM_KIND_WRITE, target_id=doc["target_id"],
                        mode=A.MODE_WRITE)
                    for cid, ok, det in rchecks:
                        add_check(state, f"{t}_{cid}", ok, det)
                    add_check(state, f"{t}_remount_initial_ro_was_ro",
                              rep["initial_ro"] == 1,
                              f"initial_ro={rep['initial_ro']} "
                              f"(1 = /usr was ro before; 0 = already rw)",
                              hard=False)

                    # --- worker result checks ---
                    add_check(state, f"{t}_result_status_ok", res["status"] == 0,
                              f"status={res['status']} ({res['status_name']}) "
                              f"errno={res['errno_value']} phase={res['phase_name']} "
                              f"rollback_status={res['rollback_status']}")
                    if res["status"] == A.ST_ERR_REMOUNT_RW:
                        add_check(state, f"{t}_remount_rw_failed", False,
                                  f"remount /usr rw failed errno={res['errno_value']} "
                                  f"({errno_name(res['errno_value'])}) "
                                  f"report_status={rep['status_name']}; target not opened")
                        raise S2Stop("remount_rw_failed",
                                     f"{t}: remote /usr remount rw failed "
                                     f"errno={res['errno_value']} "
                                     f"({errno_name(res['errno_value'])}) "
                                     f"report_status={rep['status_name']}", EXIT_VERIFY)
                    if res["status"] == A.ST_ERR_REMOUNT_RO:
                        add_check(state, f"{t}_remount_ro_failed", False,
                                  f"write finished but /usr could not be remounted ro: "
                                  f"errno={res['errno_value']} "
                                  f"({errno_name(res['errno_value'])}) "
                                  f"report_status={rep['status_name']}; /usr may be left rw")
                        raise S2Stop("remount_ro_failed",
                                     f"{t}: write verified but /usr could not be "
                                     f"remounted ro (errno={res['errno_value']} "
                                     f"{errno_name(res['errno_value'])}, "
                                     f"report_status={rep['status_name']}); "
                                     f"/usr may be left rw - do NOT continue", EXIT_VERIFY)
                    if res["status"] != 0:
                        if res["status"] in (12, 13, 14, 15, 16, 20, 21) or \
                                res["rollback_status"] != 0:
                            add_check(state, f"{t}_auto_rollback_ok",
                                      res["rollback_status"] == 0,
                                      f"worker auto-rollback_status="
                                      f"{res['rollback_status']} "
                                      f"({A.STATUS_NAMES.get(res['rollback_status'])})")
                        raise S2Stop("worker_result_not_ok",
                                     f"{t}: worker status={res['status']} "
                                     f"({res['status_name']}) "
                                     f"rollback_status={res['rollback_status']}",
                                     EXIT_VERIFY)
                    if not all(ok for _i, ok, _d in rchecks):
                        raise S2Stop("remount_report_check_failed",
                                     f"{t}: worker status=0 but the A7S2M001 remount "
                                     f"report failed contract checks", EXIT_VERIFY)
                    zc = bool(doc.get("flags", 0) & A.FLAG_ZERO_CHANGE)
                    checks = A.check_write_result(
                        res, request_bytes=len(req), target=t,
                        window_count=doc["window_count"],
                        window_before_bytes=doc["before_bytes"],
                        window_after_bytes=doc["after_bytes"],
                        expected_before_sha=doc["before_sha256"],
                        expected_after_sha=doc["after_sha256"],
                        expected_after_size=doc["after_size"],
                        # a truncate-only window (after_len == 0) is not pwritten
                        expected_writes=sum(1 for w in doc["windows"]
                                            if int(w["after_len"]) > 0),
                        zero_change=zc)
                    all_ok = True
                    for cid, ok, detail in checks:
                        add_check(state, f"{t}_{cid}", ok, detail)
                        all_ok = all_ok and ok
                    if res["cleanup_status"] != 0:
                        add_check(state, f"{t}_result_worker_cleanup", False,
                                  f"worker self-unlink errno={res['cleanup_status']} "
                                  f"(driver also cleans up)", hard=False)
                    else:
                        add_check(state, f"{t}_result_worker_cleanup", True,
                                  "worker self-unlink ok")
                    if not all_ok:
                        raise S2Stop("result_validation_failed",
                                     f"{t}: worker result failed checks", EXIT_VERIFY)
                    events.record("s2_target_result_ok", target=t,
                                  before=res["before_sha256"], after=res["after_sha256"],
                                  writes=res["writes"],
                                  readback_windows_ok=res["readback_windows_ok"])
                    print(f"[s2] {step}: {t} result OK — writes={res['writes']} "
                          f"readback={res['readback_windows_ok']} "
                          f"after={res['after_sha256'][:12]}…", flush=True)

                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "worker_results_ok"
                status_ok = True

                # ---- 2) in-session readback (fresh enumerate + ext2 extract) --
                if getattr(args, "no_readback", False):
                    add_check(state, "readback_skipped", True, "--no-readback", hard=False)
                else:
                    if direction == "install":
                        expect_state = "candidate"
                    elif direction == "zero-change":
                        expect_state = "stock"
                    else:
                        expect_state = "stock"
                    do_readback(files, dump_worker_bytes, plan, expect_state,
                                events=events, state=state,
                                chunk_timeout=args.chunk_timeout)
                state["phase"] = "done"
            finally:
                _cleanup_and_umount(files, state, events)

        _post_session_snapshot(state)
        exit_code = EXIT_OK if state["status"] == "PASS" else EXIT_VERIFY

    except BaseException as error:  # noqa: BLE001
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            exit_code = record_failure(state, error)
            state["status"] = "FAIL"
        else:
            exit_code = record_failure(state, error)
        events.record(f"s2_{step}_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS"
                                     and not hard_failures(state)) else "FAIL"
        write_json(out_dir / f"s2-{step}.json", state)
        events.record(f"s2_{step}_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code,
                      duration_seconds=state["duration_seconds"])

    ev = load_json(out_dir / f"s2-{step}.json") or state
    if ev.get("status") == "PASS" and getattr(args, "wbi_drop", False):
        wbi_rc = run_wbi_drop(args, out_dir=out_dir, events=events,
                              after_step="rollback" if step == "rollback" else "write")
        if wbi_rc != EXIT_OK:
            exit_code = wbi_rc
    refresh_result(out_dir)
    chown_out(out_dir)

    print(f"[s2] {step} step: {state['status']} stop_reason={state['stop_reason']} "
          f"exit={exit_code} out={out_dir}", flush=True)
    if ev.get("status") == "PASS" and getattr(args, "wbi_drop", False) and wbi_rc == EXIT_OK:
        if step == "write" and direction == "install":
            print("[s2] NEXT: cold boot (power off, battery out >=60 s, boot) then: "
                  "stage2_driver.py verify --expect candidate --out <this dir>", flush=True)
        elif step == "write" and direction == "zero-change":
            print("[s2] NEXT: cold boot (power off, battery out >=60 s, boot) then: "
                  "stage2_driver.py verify --expect stock --out <this dir>", flush=True)
        elif step == "rollback":
            print("[s2] NEXT: cold boot then: stage2_driver.py rollback-verify "
                  "--out <this dir>", flush=True)
    return exit_code


def run_write(args) -> int:
    return _run_apply(args, step="write", direction=args.plan)


def run_rollback(args) -> int:
    return _run_apply(args, step="rollback", direction="rollback")


# ---------------------------------------------------------------------------
# WBI DROP session (Studio 2.11 wbi.so; drop1 -> mode0)
# ---------------------------------------------------------------------------
def run_wbi_drop(args, *, out_dir: Path | None = None, events: EventLog | None = None,
                 after_step: str = "write") -> int:
    if out_dir is None:
        try:
            out_dir = prepare_out(args, need_existing=True)
        except S2Stop as error:
            print(f"[s2] wbi-drop: {error.message}", flush=True)
            return error.exit_code
    events = events or EventLog(out_dir)
    state = base_state("wbi_drop")
    state["out_dir"] = str(out_dir)
    state["after_step"] = after_step
    events.record("s2_wbi_drop_start", out=str(out_dir), after_step=after_step)
    exit_code = EXIT_VERIFY
    try:
        if not getattr(args, "test_mock_root", None):
            add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
            if os.geteuid() != 0:
                raise S2Stop("euid_not_root", "WBI drop needs euid 0 (sudo -E)",
                             EXIT_PREFLIGHT)
        else:
            add_check(state, "euid_root", True, "skipped in --test-mock-root mode")
        wbi_bytes = _check_worker(Path(args.wbi_worker).expanduser().resolve(),
                                  WBI_WORKER_SHA, "wbi_worker", state)
        _identity_preflight(state, args)

        state["camera_io"] = True
        backend = _open_backend(args)
        with backend.open(record=events.record) as session:
            files = S2CameraFiles(session, record=events.record)
            try:
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")
                leftovers = probe_leftovers(files)
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    files.cleanup_best_effort()
                    leftovers = probe_leftovers(files)
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise S2Stop("leftover_tmp_jiritsu",
                                 "camera /tmp/jiritsu has leftovers before WBI drop: "
                                 + ", ".join(leftovers), EXIT_PREFLIGHT)

                files.write_file(WBI_REQUEST, A.WBI_REQUEST)
                staged = files.read_file(WBI_REQUEST)
                add_check(state, "wbi_request_staged_readback", staged == A.WBI_REQUEST,
                          f"cmd16 {WBI_REQUEST} {len(A.WBI_REQUEST)} B (A7WBI001 mode=1)")
                if staged != A.WBI_REQUEST:
                    raise S2Stop("wbi_request_staged_mismatch",
                                 "WBI request readback differs", EXIT_VERIFY)

                events.record("s2_wbi_worker_upload_intent", sha256=sha256_hex(wbi_bytes))
                files.write_file(WORKER_PATH, wbi_bytes)
                events.record("s2_wbi_worker_upload_returned")

                raw = read_result_with_wait(files, WBI_RESULT, timeout=args.result_timeout)
                if raw is None:
                    raise S2Stop("wbi_result_missing",
                                 f"{WBI_RESULT} not present after wbi.so upload", EXIT_ORCH)
                (out_dir / "s2-wbi-result.bin").write_bytes(raw)
                state["wbi_result_file"] = {"file": "s2-wbi-result.bin", "bytes": len(raw),
                                            "sha256": sha256_hex(raw)}
                res = parse_wbi_result(raw)
                if res is None:
                    raise S2Stop("wbi_result_malformed",
                                 f"WBI result len={len(raw)} magic={raw[:8]!r}", EXIT_VERIFY)
                checks = check_wbi_result(res)
                ok = True
                for cid, cok, detail in checks:
                    add_check(state, cid, cok, detail)
                    ok = ok and cok
                state["wbi"] = wbi_result_digest(res)
                state["wbi"]["image_mode_before"] = "2\n"
                state["wbi"]["image_mode_after"] = "0\n"
                state["wbi"]["image_dev"] = "*wbi4\n"
                if not ok:
                    raise S2Stop("wbi_drop_failed",
                                 "WBI result did not satisfy drop1->mode0 criteria: "
                                 + str([c for c, o, _ in checks if not o]), EXIT_VERIFY)
                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
                exit_code = EXIT_OK
            finally:
                _cleanup_and_umount(files, state, events)
        _post_session_snapshot(state)
    except BaseException as error:  # noqa: BLE001
        exit_code = record_failure(state, error)
        events.record("s2_wbi_drop_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS"
                                     and not hard_failures(state)) else "FAIL"
        fname = ("s2-rollback-wbi-drop.json" if after_step == "rollback"
                 else "s2-wbi-drop.json")
        write_json(out_dir / fname, state)
        events.record("s2_wbi_drop_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code)
        refresh_result(out_dir)
        chown_out(out_dir)
    print(f"[s2] wbi-drop: {state['status']} stop_reason={state['stop_reason']} "
          f"exit={exit_code}", flush=True)
    return exit_code if state["status"] == "PASS" else (exit_code or EXIT_VERIFY)


# ---------------------------------------------------------------------------
# verify (post cold boot) / rollback-verify
# ---------------------------------------------------------------------------
def _run_verify(args, *, rollback_verify: bool) -> int:
    step = "rollback_verify" if rollback_verify else "verify"
    fname = "s2-rollback-verify.json" if rollback_verify else "s2-verify.json"
    try:
        out_dir = prepare_out(args, need_existing=True)
    except S2Stop as error:
        print(f"[s2] {step}: {error.message}", flush=True)
        return error.exit_code
    events = EventLog(out_dir)
    state = base_state(step)
    state["out_dir"] = str(out_dir)
    state["assumed_after_cold_boot"] = True
    events.record(f"s2_{step}_start", out=str(out_dir))
    exit_code = EXIT_VERIFY
    write_ev = load_json(out_dir / "s2-write.json")
    rb_ev = load_json(out_dir / "s2-rollback.json")
    state["evidence"] = {
        "s2-write.json": (write_ev or {}).get("status"),
        "s2-rollback.json": (rb_ev or {}).get("status"),
    }
    try:
        if not getattr(args, "test_mock_root", None):
            add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
            if os.geteuid() != 0:
                raise S2Stop("euid_not_root", "verify needs euid 0 (sudo -E)", EXIT_PREFLIGHT)
        else:
            add_check(state, "euid_root", True, "skipped in --test-mock-root mode")
        state["mock"] = bool(getattr(args, "test_mock_root", None))

        plan_direction = (write_ev or {}).get("plan") or "install"
        plan = build_plan(args, direction="install")
        state["variant"] = plan.variant
        state["targets"] = plan.targets
        state["plan"] = plan_direction

        expect = getattr(args, "expect", None)
        if not expect:
            if rollback_verify:
                expect = "stock"
            elif plan_direction == "zero-change":
                expect = "stock"
            else:
                expect = "candidate"
        state["expected_state"] = expect
        add_check(state, "expectation_valid", expect in ("stock", "candidate"), expect)

        write_ok = bool(write_ev and write_ev.get("status") == "PASS")
        add_check(state, "write_evidence_pass", write_ok,
                  f"s2-write.json status={(write_ev or {}).get('status')}", hard=False)
        if rollback_verify:
            rb_ok = bool(rb_ev and rb_ev.get("status") == "PASS")
            add_check(state, "rollback_evidence_pass", rb_ok,
                      f"s2-rollback.json status={(rb_ev or {}).get('status')}", hard=False)
        if write_ev and write_ev.get("results"):
            state["write_results"] = write_ev["results"]

        dump_worker_bytes = _check_worker(Path(args.dump_worker).expanduser().resolve(),
                                          DUMP_WORKER_SHA, "dump_worker", state)
        _identity_preflight(state, args)

        state["camera_io"] = True
        backend = _open_backend(args)
        with backend.open(record=events.record) as session:
            files = S2CameraFiles(session, record=events.record)
            try:
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")
                leftovers = probe_leftovers(files)
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    files.cleanup_best_effort()
                    leftovers = probe_leftovers(files)
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}", hard=False)
                do_readback(files, dump_worker_bytes, plan, expect,
                            events=events, state=state, chunk_timeout=args.chunk_timeout)
                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
                exit_code = EXIT_OK
            finally:
                _cleanup_and_umount(files, state, events)
        _post_session_snapshot(state)
    except BaseException as error:  # noqa: BLE001
        exit_code = record_failure(state, error)
        events.record(f"s2_{step}_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS"
                                     and not hard_failures(state)) else "FAIL"
        write_json(out_dir / fname, state)
        events.record(f"s2_{step}_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code)
        result = refresh_result(out_dir)
        chown_out(out_dir)

    final_rc = EXIT_OK if result["verdict"] in ("PASS", "ROLLED_BACK") else (
        exit_code or EXIT_VERIFY)
    if state["status"] == "PASS" and final_rc != EXIT_OK:
        print(f"[s2] {step} readback PASS but verdict={result['verdict']} "
              f"stop_reason={result['stop_reason']} (missing/failed earlier step)",
              flush=True)
    print_verdict(result)
    return final_rc


def run_verify(args) -> int:
    return _run_verify(args, rollback_verify=False)


def run_rollback_verify(args) -> int:
    return _run_verify(args, rollback_verify=True)


# ---------------------------------------------------------------------------
# aggregation: s2-result.json
# ---------------------------------------------------------------------------
def refresh_result(out_dir: Path) -> dict:
    """Aggregate existing step JSONs into s2-result.json (no camera I/O)."""
    steps = {name: load_json(out_dir / fname) for name, fname in STEP_FILES}
    present = {name: d for name, d in steps.items() if isinstance(d, dict)}
    failing = [(name, d) for name, d in present.items() if d.get("status") != "PASS"]

    verdict = "INCOMPLETE"
    stop_reason = "write_not_run"
    exit_code = EXIT_VERIFY
    if failing:
        name, data = failing[0]
        verdict = "FAIL"
        stop_reason = f"{name}:{data.get('stop_reason', 'failed')}"
        exit_code = int(data.get("exit_code") or EXIT_VERIFY)
    elif "rollback_verify" in present:
        if "rollback" not in present:
            verdict, stop_reason = "INCOMPLETE", "rollback_evidence_missing"
        elif "rollback_wbi_drop" not in present:
            verdict, stop_reason = "INCOMPLETE", "rollback_wbi_drop_missing"
        else:
            verdict, stop_reason, exit_code = "ROLLED_BACK", "OK", EXIT_OK
    elif "rollback" in present:
        if "rollback_wbi_drop" not in present:
            verdict, stop_reason = "INCOMPLETE", "rollback_wbi_drop_missing"
        else:
            verdict, stop_reason = "INCOMPLETE", "awaiting_rollback_cold_boot_verify"
    elif "write" not in present:
        verdict, stop_reason = "INCOMPLETE", "write_not_run"
    elif "wbi_drop" not in present:
        verdict, stop_reason = "INCOMPLETE", "wbi_drop_missing"
    elif "verify" not in present:
        verdict, stop_reason = "INCOMPLETE", "awaiting_cold_boot_verify"
    else:
        verdict, stop_reason, exit_code = "PASS", "OK", EXIT_OK

    write = present.get("write") or {}
    wbi = present.get("wbi_drop") or {}
    ver = present.get("verify") or {}
    rb = present.get("rollback") or {}
    rbw = present.get("rollback_wbi_drop") or {}
    rbv = present.get("rollback_verify") or {}

    plan = write.get("plan")
    variant = write.get("variant") or (rb.get("variant") if rb else None)
    final_state = None
    if verdict == "PASS":
        if plan == "zero-change":
            final_state = "stock_after_zero_change"
        else:
            final_state = "candidate"
    elif verdict == "ROLLED_BACK":
        final_state = "stock"

    def _targets_digest(step: dict | None, key: str):
        if not isinstance(step, dict):
            return {}
        return {t: (step.get("results") or {}).get(t, {}).get(key)
                for t in step.get("targets") or []}

    # canonical per-target expected shas from the write step's plan summary
    ps = write.get("plan_summary") or {}
    out = {
        "schema": RESULT_SCHEMA,
        "generated_utc": utcnow(),
        "round": "round7-v4-stage2 (V4 appFw 64/697 + `_f` UXC EN/ZH; func_j stock)",
        "verdict": verdict,
        "stop_reason": stop_reason,
        "exit_code": exit_code,
        "plan": plan,
        "variant": variant,
        "targets": write.get("targets") or rb.get("targets") or [],
        "final_state": final_state,
        "step_status": {name: (steps[name].get("status") if isinstance(steps[name], dict) else None)
                        for name, _f in STEP_FILES},
        "step_stop_reasons": {name: (steps[name].get("stop_reason")
                                     if isinstance(steps[name], dict) else None)
                              for name, _f in STEP_FILES},
        "expected_before_sha256": {t: (ps.get(t) or {}).get("before_sha256") for t in ps},
        "expected_after_sha256": {t: (ps.get(t) or {}).get("after_sha256") for t in ps},
        "write_after_sha256": _targets_digest(write, "after_sha256"),
        "rollback_after_sha256": _targets_digest(rb, "after_sha256"),
        "readback": {
            "in_session": write.get("readback") or None,
            "post_coldboot": ver.get("readback") or None,
            "rollback_in_session": rb.get("readback") or None,
            "rollback_post_coldboot": rbv.get("readback") or None,
        },
        "wbi_drop": wbi.get("wbi") if isinstance(wbi, dict) else None,
        "rollback_wbi_drop": rbw.get("wbi") if isinstance(rbw, dict) else None,
        # stage2-remount: A7S2M001 /usr ro<->rw reports per target (write/rollback)
        "remount": {
            "write": write.get("remount") or {},
            "rollback": rb.get("remount") or {},
        },
        "checks": [{"step": name,
                    "status": steps[name].get("status") if isinstance(steps[name], dict) else None,
                    "stop_reason": steps[name].get("stop_reason")
                    if isinstance(steps[name], dict) else None}
                   for name, _f in STEP_FILES],
        "artifacts": {name: (fname if isinstance(steps[name], dict) else None)
                      for name, fname in STEP_FILES},
        "recovery": {
            "write_failed": bool(write and write.get("status") not in (None, "PASS")),
            "rollback_step_pass": bool(rb and rb.get("status") == "PASS"),
            "rollback_verify_pass": bool(rbv and rbv.get("status") == "PASS"),
            "recovered_to_stock": bool(write and write.get("status") not in (None, "PASS")
                                       and rb and rb.get("status") == "PASS"
                                       and rbv and rbv.get("status") == "PASS"),
            "note": "a failed write is always verdict=FAIL; if the partial rollback and "
                    "rollback-verify both PASS, recovery.recovered_to_stock=true shows "
                    "the camera is back on stock shas",
        },
        "facts": {
            "targets": ["appfw", "uxc_en", "uxc_zh"],
            "supported_variants": ["studio211"],
            "appfw_windows": {
                "install": 31, "rollback": 31, "zero_change": 31,
                "changed_bytes": 293, "before_bytes": 293, "after_bytes": 293,
                "layout": "14 V3 helper windows (.text, 255 B) + 17 R′ windows "
                          "(5 .rela.dyn r_offset 11 B + 4 .data.rel.ro 27 B, 38 B)",
                "candidate_sha256": A.TARGETS["appfw"]["candidate_sha256"],
                "request_bytes": 1210,
            },
            "uxc_variable_length": {"uxc_en": "158100->158972",
                                    "uxc_zh": "138300->139172"},
            "wbi_drop_required_for_pass": True,
            "cold_boot_verify_required_for_pass": True,
            "note": "PASS = write(install|zero-change) + wbi_drop + post-cold-boot verify "
                    "all PASS; ROLLED_BACK = rollback + rollback_wbi_drop + "
                    "post-cold-boot rollback_verify(stock) all PASS",
        },
    }
    write_json(out_dir / "s2-result.json", out)
    return out


def print_verdict(result: dict) -> None:
    print(f"[s2] verdict={result['verdict']} stop_reason={result['stop_reason']} "
          f"exit_code={result['exit_code']}", flush=True)
    print(f"[s2] plan={result.get('plan')} variant={result.get('variant')} "
          f"targets={result.get('targets')} final_state={result.get('final_state')}",
          flush=True)
    for t, sha in (result.get("expected_after_sha256") or {}).items():
        print(f"[s2]   {t}: expected_after={sha} write_after="
              f"{(result.get('write_after_sha256') or {}).get(t)}", flush=True)
    for phase in ("write", "rollback"):
        rms = (result.get("remount") or {}).get(phase) or {}
        for t, rep in rms.items():
            print(f"[s2]   remount[{phase}/{t}]: status={rep.get('status')} "
                  f"({rep.get('status_name')}) rw_errno={rep.get('rw_errno')} "
                  f"ro_errno={rep.get('ro_errno')} "
                  f"rw_verified={rep.get('rw_verified')} "
                  f"ro_verified={rep.get('ro_verified')}", flush=True)


# ---------------------------------------------------------------------------
# STATUS (offline aggregate)
# ---------------------------------------------------------------------------
def run_status(args) -> int:
    try:
        out_dir = prepare_out(args, need_existing=True)
    except S2Stop as error:
        print(f"[s2] status: {error.message}", flush=True)
        return error.exit_code
    result = refresh_result(out_dir)
    print_verdict(result)
    for c in result.get("checks", []):
        print(f"[s2]   {c['step']}: status={c['status']} stop_reason={c['stop_reason']}")
    chown_out(out_dir)
    return EXIT_OK if result["verdict"] in ("PASS", "ROLLED_BACK") else EXIT_VERIFY


# ---------------------------------------------------------------------------
# REMOUNT PROBE (stage2-remount): cheap /usr ro -> rw -> ro capability probe
# ---------------------------------------------------------------------------
def _prepare_probe_out(args) -> Path:
    if getattr(args, "out", None):
        out = Path(args.out).expanduser()
        if not out.is_absolute():
            out = Path.cwd() / out
        out = out.resolve()
    else:
        out = (OUT_ROOT / f"remount-probe-{utcstamp()}").resolve()
    out.mkdir(parents=True, exist_ok=True)
    if not getattr(args, "force", False):
        if (out / PROBE_OUT_NAME).is_file() or any(
                (out / f).is_file() for _n, f in STEP_FILES):
            raise S2Stop("out_dir_not_empty",
                         f"{out} already has probe/stage2 evidence; use a fresh "
                         f"--out (or --force)", EXIT_PREFLIGHT)
    return out


def run_remount_probe(args) -> int:
    """One JIRITSU session: upload a7remountprobe.so, read the A7S2M001 report.

    The probe only reads /proc/mounts and tries mount(MS_REMOUNT) on /usr plus
    an O_RDWR open of appFw while rw (no write).  It restores ro and verifies.
    Writes s2-remount-probe.json + s2-remount-probe.bin into --out.
    """
    out_dir = _prepare_probe_out(args)
    events = EventLog(out_dir)
    state = base_state("remount-probe")
    state["schema"] = "a7cr-s2-remount-probe/v1"
    state["out_dir"] = str(out_dir)
    events.record("s2_remount_probe_start", out=str(out_dir),
                  argv=[str(x) for x in _sys.argv])
    t0 = time.monotonic()
    exit_code = EXIT_VERIFY
    rep = None
    try:
        state["phase"] = "preflight"
        if not getattr(args, "test_mock_root", None):
            add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
            if os.geteuid() != 0:
                raise S2Stop("euid_not_root",
                             "remount-probe needs euid 0: sudo -E /usr/local/bin/python3 ...",
                             EXIT_PREFLIGHT)
        else:
            add_check(state, "euid_root", True, "skipped in --test-mock-root mode")

        probe_path = Path(args.probe_worker).expanduser().resolve()
        probe_bytes = _check_worker(probe_path, args.expect_probe_sha256,
                                    "a7remountprobe_worker", state)
        state["probe_worker"] = {"path": str(probe_path),
                                 "sha256": sha256_hex(probe_bytes),
                                 "bytes": len(probe_bytes)}

        _identity_preflight(state, args)

        state["camera_io"] = True
        backend = _open_backend(args)
        with backend.open(record=events.record) as session:
            state.setdefault("device", {})["service_entered"] = bool(
                getattr(session, "entered", False))
            add_check(state, "service_mode_entered",
                      bool(getattr(session, "entered", False))
                      or bool(getattr(args, "test_mock_root", None)),
                      "normal MSC auth -> 0336 -> second auth (LiveSession)" if not
                      getattr(args, "test_mock_root", None) else "mock session")
            files = S2CameraFiles(session, record=events.record)
            try:
                events.record("s2_session_mount")
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")

                leftovers = probe_leftovers(files)
                state.setdefault("device", {})["leftovers_before"] = leftovers
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    events.record("s2_leftover_cleanup_intent", leftovers=leftovers)
                    files.cleanup_best_effort()
                    leftovers = probe_leftovers(files)
                    state["device"]["leftovers_after_cleanup"] = leftovers
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise S2Stop("leftover_tmp_jiritsu",
                                 "camera /tmp/jiritsu has leftovers; refusing to probe: "
                                 + ", ".join(leftovers), EXIT_PREFLIGHT)

                preq = A.build_probe_request()
                files.write_file(S2_REQUEST, preq)
                staged = files.read_file(S2_REQUEST)
                add_check(state, "probe_request_staged_readback", staged == preq,
                          f"cmd16 {S2_REQUEST} {len(preq)} B -> cmd17 "
                          f"sha256={sha256_hex(staged)}")
                if staged != preq:
                    raise S2Stop("request_staged_mismatch",
                                 f"probe request sha256={sha256_hex(staged)} != "
                                 f"{sha256_hex(preq)}", EXIT_VERIFY)

                events.record("s2_probe_upload_intent", sha256=sha256_hex(probe_bytes),
                              bytes=len(probe_bytes))
                files.write_file(WORKER_PATH, probe_bytes)
                events.record("s2_probe_upload_returned")

                raw = read_result_with_wait(files, S2_REMOUNT,
                                            timeout=args.result_timeout)
                if raw is None:
                    raise S2Stop("remount_probe_report_missing",
                                 f"{S2_REMOUNT} not present after probe worker upload "
                                 f"(waited {args.result_timeout}s)", EXIT_VERIFY)
                (out_dir / "s2-remount-probe.bin").write_bytes(raw)
                state["report_file"] = "s2-remount-probe.bin"
                state["report_sha256"] = sha256_hex(raw)
                rep = A.parse_remount_report(raw)
                if rep is None:
                    raise S2Stop("remount_probe_report_malformed",
                                 f"remount report len={len(raw)} magic={raw[:8]!r}",
                                 EXIT_VERIFY)
                state["report"] = A.remount_digest(rep)
                checks = A.check_remount_report(rep, kind=A.RM_KIND_PROBE)
                for cid, ok, det in checks:
                    add_check(state, cid, ok, det)
                add_check(state, "remount_initial_ro_was_ro", rep["initial_ro"] == 1,
                          f"initial_ro={rep['initial_ro']} "
                          f"(1 = /usr was ro before the probe; 0 = already rw)",
                          hard=False)
                print(f"[s2] remount-probe report: status={rep['status']} "
                      f"({rep['status_name']}) rw_errno={rep['rw_errno']} "
                      f"rw_verified={rep['rw_verified']} ro_errno={rep['ro_errno']} "
                      f"ro_verified={rep['ro_verified']} "
                      f"open_rw_errno={rep['open_rw_errno']} "
                      f"open_ro_errno={rep['open_ro_errno']}", flush=True)
                print(f"[s2]   before : {rep['before_line'] or '(no /usr line)'}",
                      flush=True)
                print(f"[s2]   afterrw: {rep['after_rw_line'] or '(none)'}", flush=True)
                print(f"[s2]   afterro: {rep['after_ro_line'] or '(none)'}", flush=True)
                if not all(ok for _i, ok, _d in checks):
                    raise S2Stop("remount_probe_failed",
                                 f"remount probe status={rep['status']} "
                                 f"({rep['status_name']}) rw_errno={rep['rw_errno']} "
                                 f"ro_errno={rep['ro_errno']} "
                                 f"open_rw_errno={rep['open_rw_errno']} "
                                 f"open_ro_errno={rep['open_ro_errno']}", EXIT_VERIFY)
                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
                exit_code = EXIT_OK
            finally:
                _cleanup_and_umount(files, state, events)

        _post_session_snapshot(state)
        exit_code = EXIT_OK if state["status"] == "PASS" else EXIT_VERIFY
    except BaseException as error:  # noqa: BLE001
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            exit_code = record_failure(state, error)
            state["status"] = "FAIL"
        else:
            exit_code = record_failure(state, error)
        events.record("s2_remount_probe_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS"
                                     and not hard_failures(state)) else "FAIL"
        state["verdict"] = state["status"]
        write_json(out_dir / PROBE_OUT_NAME, state)
        events.record("s2_remount_probe_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code,
                      duration_seconds=state["duration_seconds"])

    print(f"[s2] remount-probe: {state['status']} stop_reason={state['stop_reason']} "
          f"exit={exit_code} out={out_dir}", flush=True)
    if state["status"] == "PASS":
        print("[s2] NEXT: G1-AP retry: stage2_driver.py write --plan zero-change "
              "--wbi-drop --out <...>/out/s2-g1ap-zerochange-2", flush=True)
    elif rep is not None:
        print(f"[s2] PROBE FAILED: status={rep['status']} ({rep['status_name']}) "
              f"rw_errno={rep['rw_errno']} ro_errno={rep['ro_errno']} - see "
              f"{out_dir / PROBE_OUT_NAME}; do NOT retry the write until resolved",
              flush=True)
    chown_out(out_dir)
    return exit_code


# ---------------------------------------------------------------------------
# offline check
# ---------------------------------------------------------------------------
def run_check(args) -> int:
    """Offline preflight: manifest + windows + requests + worker file (no camera)."""
    checks: list[dict] = []

    def ck(cid, ok, detail=""):
        checks.append({"id": cid, "ok": bool(ok), "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + cid + (("  :: " + str(detail)) if detail else ""))
        return bool(ok)

    try:
        mpath = Path(args.manifest).expanduser().resolve()
        m = load_manifest(mpath)
        ck("manifest readable + schema", True, str(mpath))
        ck("manifest variants == ['studio211'] only (golden201 unsupported)",
           list(m["variants"].keys()) == ["studio211"], list(m["variants"].keys()))
        golden_files = sorted(p.name for p in (HERE / "windows").glob("golden201-*"))
        ck("no golden201 window JSONs staged", not golden_files,
           golden_files or "none")
        if "studio211" in m["variants"]:
            for t in A.TARGET_ORDER:
                ti = m["variants"]["studio211"]["targets"].get(t) or {}
                ck(f"manifest {t} stock/candidate pins == ABI pins",
                   ti.get("stock_sha256") == A.TARGETS[t]["stock_sha256"]
                   and ti.get("candidate_sha256") == A.TARGETS[t]["candidate_sha256"]
                   and ti.get("stock_size") == A.TARGETS[t]["stock_size"]
                   and ti.get("candidate_size") == A.TARGETS[t]["candidate_size"]
                   and ti.get("inode") == A.TARGETS[t]["inode"],
                   f"{str(ti.get('candidate_sha256'))[:12]}…")
        w = m.get("worker") or {}
        wpath = Path(args.worker).expanduser().resolve()
        if wpath.is_file():
            got = sha256_file(wpath)
            ck("worker file sha == manifest worker.sha256", got == w.get("sha256"),
               f"{got[:16]}… vs {str(w.get('sha256'))[:16]}…")
            ck("worker file == audited WORKER_SHA",
               got == (args.expect_worker_sha256 or WORKER_SHA),
               f"{got[:16]}…")
            ck("worker size < cmd16 payload cap", wpath.stat().st_size <= 65520,
               wpath.stat().st_size)
        else:
            ck("worker file present", False, str(wpath))
        ppath = DEFAULT_PROBE_WORKER
        if ppath.is_file():
            pgot = sha256_file(ppath)
            ck("probe worker file sha == PROBE_WORKER_SHA", pgot == PROBE_WORKER_SHA,
               f"{pgot[:16]}…")
            ck("probe worker size < cmd16 payload cap",
               ppath.stat().st_size <= 65520, ppath.stat().st_size)
        else:
            ck("probe worker present", False, str(ppath))

        for direction in ("install", "rollback", "zero-change"):
            try:
                plan = build_plan(args, direction=direction)
            except S2Stop as exc:
                ck(f"plan {direction}", False, f"{exc.reason}: {exc.message}")
                continue
            total_req = sum(len(r) for r in plan.requests.values())
            ck(f"plan {direction} valid ({plan.variant}, {plan.targets})", True,
               f"requests total {total_req} B")
            expected_req = {
                "install": {"appfw": 2546, "uxc_en": 1112, "uxc_zh": 1028},
                "rollback": {"appfw": 2546, "uxc_en": 1112, "uxc_zh": 1028},
                "zero-change": {"appfw": 2546, "uxc_en": 284, "uxc_zh": 284},
            }[direction]
            ck(f"{direction} request sizes == V4 pin {expected_req}",
               {t: len(r) for t, r in plan.requests.items()} == expected_req,
               {t: len(r) for t, r in plan.requests.items()})
            for t in plan.targets:
                d = plan.docs[t]
                r = plan.requests[t]
                ck(f"{direction}/{t} request {len(r)} B <= cmd16 data cap",
                   len(r) <= A.MAX_REQUEST_HOST, f"{len(r)} B")
                if direction == "install":
                    ck(f"{direction}/{t} flags == 0", d.get("flags") == 0, d.get("flags"))
                    ck(f"{direction}/{t} after > before only for UXC",
                       (d["after_size"] > d["before_size"]) == (t != "appfw"),
                       f"{d['before_size']}->{d['after_size']}")
                    ck(f"install/{t} after_sha == ABI candidate pin",
                       d["after_sha256"] == A.TARGETS[t]["candidate_sha256"],
                       d["after_sha256"])
                    if t == "appfw":
                        ck("install/appfw 64 windows / 697 B / size unchanged 99,960,744",
                           d["window_count"] == 64 and d["changed_bytes"] == 697
                           and d["before_bytes"] == d["after_bytes"] == 697
                           and d["before_size"] == d["after_size"] == 99960744,
                           (d["window_count"], d["changed_bytes"],
                            d["before_size"], d["after_size"]))
                        geo = tuple((int(w["offset"]), int(w["before_len"]))
                                    for w in d["windows"])
                        ck("install/appfw window geometry == V4 coalesced pin "
                           "(105 raw runs/527 B -> 64 windows/697 B)",
                           geo == A.APPFW_EXPECTED_WINDOWS == A.APPFW_V4_EXPECTED_WINDOWS
                           and len(geo) == 64,
                           f"{len(geo)} windows, {sum(l for _o, l in geo)} B")
                    else:
                        tail = 812 if t == "uxc_en" else 728
                        stock_sz = 145660 if t == "uxc_en" else 125912
                        ck(f"install/{t} 3 windows: 2 edits 62 B + append {tail} B @ stock EOF",
                           d["window_count"] == 3 and d["changed_bytes"] == 62
                           and d["appended_bytes"] == tail
                           and d["windows"][-1]["before_len"] == 0
                           and d["windows"][-1]["offset"] == stock_sz
                           and d["windows"][-1]["after_len"] == tail,
                           (d["window_count"], d["changed_bytes"],
                            d["appended_bytes"]))
                elif direction == "rollback":
                    ck(f"{direction}/{t} size shrink mirrors install",
                       d["after_size"] == plan.manifest["variants"][plan.variant][
                           "targets"][t]["stock_size"], f"{d['after_size']}")
                    if t == "appfw":
                        ck("rollback/appfw 64 windows / 697 B (reverse of install)",
                           d["window_count"] == 64 and d["changed_bytes"] == 697,
                           (d["window_count"], d["changed_bytes"]))
                else:
                    ck(f"{direction}/{t} flags == ZERO_CHANGE",
                       d.get("flags") == A.FLAG_ZERO_CHANGE, d.get("flags"))
                    ck(f"{direction}/{t} sha before == after",
                       d["before_sha256"] == d["after_sha256"], d["before_sha256"][:12])
                    if t == "appfw":
                        ck("zero-change/appfw 64 windows / 697 B identity / changed 0 / flags 1",
                           d["window_count"] == 64
                           and d["before_bytes"] == d["after_bytes"] == 697
                           and d["changed_bytes"] == 0 and d["flags"] == 1
                           and all(w["before_hex"] == w["after_hex"]
                                   for w in d["windows"]),
                           (d["window_count"], d["before_bytes"],
                            d["changed_bytes"]))
                    else:
                        ck(f"zero-change/{t} 2 windows / 62 B identity",
                           d["window_count"] == 2
                           and d["before_bytes"] == d["after_bytes"] == 62
                           and d["changed_bytes"] == 0,
                           (d["window_count"], d["before_bytes"]))
            # cross-direction consistency (install <-> rollback, stock <-> zero)
            if direction == "install":
                inst = plan
            elif direction == "rollback":
                for t in plan.targets:
                    ck(f"rollback/{t} before == install after",
                       plan.docs[t]["before_sha256"] == inst.docs[t]["after_sha256"])
                    ck(f"rollback/{t} after == install before",
                       plan.docs[t]["after_sha256"] == inst.docs[t]["before_sha256"])
            elif direction == "zero-change":
                for t in plan.targets:
                    ck(f"zero-change/{t} sha == stock",
                       plan.docs[t]["before_sha256"] == inst.docs[t]["before_sha256"])
        # boundary: no other write target in the whitelist
        ck("S2 writable set is exactly 4 /tmp/jiritsu paths",
           S2_WRITABLE_PATHS == {S2_REQUEST, WBI_REQUEST, UPD_REQUEST, WORKER_PATH},
           sorted(S2_WRITABLE_PATHS))
        ck("no /usr or /cp path in JIRITSU whitelist",
           not any(p.startswith(("/usr", "/cp", "/dev")) for p in S2_ALLOWED_PATHS))
        ck("S2_ALLOWED_PATHS has 11 exact paths (10 stage2 + a7cr.s2.remount)",
           len(S2_ALLOWED_PATHS) == 11, len(S2_ALLOWED_PATHS))
        ck("S2_REMOUNT allow-listed read-only (never a host cmd16 target)",
           S2_REMOUNT in S2_ALLOWED_PATHS and S2_REMOUNT not in S2_WRITABLE_PATHS
           and S2_REMOUNT in S2_TEMP_CLEANUP_PATHS, S2_REMOUNT)
        ck("remount report ABI magic/size",
           A.RM_MAGIC == b"A7S2M001" and A.RM_SIZE == 896 and A.RM_STRUCT.size == 896,
           (A.RM_MAGIC, A.RM_SIZE))
        ck("probe request ABI", A.PROBE_REQ_MAGIC == b"A7RPW001"
           and len(A.build_probe_request()) == 16, len(A.build_probe_request()))
    except Exception as exc:  # noqa: BLE001
        ck("check exception", False, f"{type(exc).__name__}: {exc}")
    passed = sum(1 for c in checks if c["ok"])
    print(f"\n[s2] check: {passed}/{len(checks)} PASS")
    if getattr(args, "report", None):
        write_json(Path(args.report), {"checks": checks, "passed": passed,
                                       "total": len(checks),
                                       "result": "PASS" if passed == len(checks) else "FAIL"})
    return 0 if passed == len(checks) else 1


# ---------------------------------------------------------------------------
# SELFTEST (offline, no root, no camera)
# ---------------------------------------------------------------------------
def run_selftest(args=None) -> int:
    checks: list[dict] = []

    def ck(name, cond, detail=""):
        ok = bool(cond)
        checks.append({"id": name, "ok": ok, "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + str(detail)) if detail else ""))
        return ok

    # --- ABI constants ---
    ck("req magic A7S2W001", A.REQ_MAGIC == b"A7S2W001")
    ck("res magic A7S2R001", A.RES_MAGIC == b"A7S2R001")
    ck("header 128 / entry 16 / result 256 / max windows 64",
       A.HDR_SIZE == 128 and A.ENTRY_SIZE == 16 and A.RES_SIZE == 256
       and A.MAX_WINDOWS == 64)
    ck("result struct is 256 B", A.RES_STRUCT.size == 256)
    ck("cmd16 cap 65517", A.MAX_REQUEST_HOST == 65517)
    ck("3 target ids 0/1/2",
       [A.TARGETS[t]["target_id"] for t in A.TARGET_ORDER] == [0, 1, 2])
    ck("V4 appFw candidate pin 26ca5183… (R′ f7a1f651… + S-A + menu)",
       A.TARGETS["appfw"]["candidate_sha256"] ==
       "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2"
       and A.TARGETS["appfw"]["candidate_size"] == 99960744)
    ck("V4 appFw window pin: 64 coalesced windows / 697 B (105 raw runs / 527 B)",
       len(A.APPFW_EXPECTED_WINDOWS) == 64
       and A.APPFW_V4_RAW_RUNS == 105 and A.APPFW_V4_RAW_BYTES == 527
       and sum(l for _o, l in A.APPFW_EXPECTED_WINDOWS) == 697
       and A.APPFW_V4_CHANGED_BYTES == 697)
    ck("studio211-only ABI: no golden201/studio211 appFw candidate keys",
       "golden201_candidate_sha256" not in A.TARGETS["appfw"]
       and "studio211_candidate_sha256" not in A.TARGETS["appfw"])
    ck("V4 _f UXC pins (EN 81887923… 146,472 / ZH 37e982c8… 126,640)",
       A.TARGETS["uxc_en"]["candidate_sha256"] ==
       "818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7"
       and A.TARGETS["uxc_en"]["candidate_size"] == 146472
       and A.TARGETS["uxc_zh"]["candidate_sha256"] ==
       "37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4"
       and A.TARGETS["uxc_zh"]["candidate_size"] == 126640)

    # --- manifest + windows ---
    mpath = Path(getattr(args, "manifest", None) or DEFAULT_MANIFEST).expanduser().resolve()
    try:
        m = load_manifest(mpath)
        ck("manifest schema", m["schema"] == "a7cr-s2-manifest/v1", str(mpath))
        ck("manifest worker sha == WORKER_SHA",
           (m.get("worker") or {}).get("sha256") == WORKER_SHA,
           (m.get("worker") or {}).get("sha256"))
        ck("manifest variants == ['studio211'] only (golden201 unsupported)",
           list(m["variants"].keys()) == ["studio211"], list(m["variants"].keys()))
        ck("manifest default_variant == studio211",
           m.get("default_variant") == "studio211", m.get("default_variant"))
        for variant in m["variants"]:
            for direction in ("install", "rollback", "zero-change"):
                p = build_plan(argparse.Namespace(
                    manifest=str(mpath), variant=variant, targets="all",
                    expect_worker_sha256=None), direction=direction)
                ck(f"manifest plan {variant}/{direction} builds",
                   p.variant == "studio211" and len(p.targets) == 3
                   and all(len(r) <= A.MAX_REQUEST_HOST
                           for r in p.requests.values()),
                   {t: len(r) for t, r in p.requests.items()})
        try:
            build_plan(argparse.Namespace(
                manifest=str(mpath), variant="golden201", targets="all",
                expect_worker_sha256=None), direction="install")
            ck("golden201 variant rejected (unsupported)", False,
               "build_plan accepted golden201")
        except S2Stop as exc:
            ck("golden201 variant rejected (unsupported)",
               exc.reason == "unknown_variant", exc.reason)
    except Exception as exc:  # noqa: BLE001
        ck("manifest plan build exception", False, f"{type(exc).__name__}: {exc}")

    # --- windows exactness against embedded hex (no big files needed) ---
    try:
        for variant in ("studio211",):
            for t in A.TARGET_ORDER:
                inst = json.loads((HERE / f"windows/{variant}-{t}-install.json").read_text())
                rob = json.loads((HERE / f"windows/{variant}-{t}-rollback.json").read_text())
                zero = json.loads((HERE / f"windows/{variant}-{t}-zero-change.json").read_text())
                ck(f"{variant}/{t} install windows valid", not A.validate_windows_doc(inst))
                ck(f"{variant}/{t} rollback windows valid", not A.validate_windows_doc(rob))
                ck(f"{variant}/{t} zero-change windows valid", not A.validate_windows_doc(zero))
                # rollback = reverse of install (same offsets, swapped blobs)
                same = len(inst["windows"]) == len(rob["windows"]) and all(
                    a["offset"] == b["offset"] and a["before_hex"] == b["after_hex"]
                    and a["after_hex"] == b["before_hex"]
                    for a, b in zip(inst["windows"], rob["windows"]))
                ck(f"{variant}/{t} rollback == reverse(install)", same)
                ck(f"{variant}/{t} zero-change after == before (stock bytes)",
                   all(w["before_hex"] == w["after_hex"] for w in zero["windows"])
                   and zero["flags"] == A.FLAG_ZERO_CHANGE)
                if t == "appfw":
                    ck(f"{variant}/appfw install 64 windows / 697 B",
                       inst["window_count"] == 64 and inst["changed_bytes"] == 697
                       and inst["before_bytes"] == inst["after_bytes"] == 697
                       and inst["before_size"] == inst["after_size"] == 99960744,
                       (inst["window_count"], inst["changed_bytes"]))
                    geo = tuple((int(w["offset"]), int(w["before_len"]))
                                for w in inst["windows"])
                    ck(f"{variant}/appfw window geometry == pinned V4 64 coalesced windows",
                       geo == A.APPFW_EXPECTED_WINDOWS,
                       f"{len(geo)} windows")
                    ck(f"{variant}/appfw install after_sha == 26ca5183…",
                       inst["after_sha256"] ==
                       "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2"
                       and inst["after_sha256"] ==
                       A.TARGETS["appfw"]["candidate_sha256"])
                    ck(f"{variant}/appfw zero-change 64 windows / 697 B identity "
                       f"/ changed 0 / flags 1",
                       zero["window_count"] == 64
                       and zero["before_bytes"] == zero["after_bytes"] == 697
                       and zero["changed_bytes"] == 0 and zero["flags"] == 1)
                else:
                    tail = 812 if t == "uxc_en" else 728
                    ck(f"{variant}/{t} append window present",
                       inst["appended_bytes"] == inst["after_size"] - inst["before_size"]
                       == tail and inst["windows"][-1]["before_len"] == 0)
                    ck(f"{variant}/{t} 3 windows: 2 edits 62 B + append {tail} B",
                       inst["window_count"] == 3 and inst["changed_bytes"] == 62
                       and inst["appended_bytes"] == tail
                       and inst["windows"][-1]["offset"] == inst["before_size"]
                       and inst["windows"][-1]["after_len"] == tail,
                       (inst["window_count"], inst["changed_bytes"],
                        inst["appended_bytes"]))
                    ck(f"{variant}/{t} zero-change 2 windows / 62 B",
                       zero["window_count"] == 2
                       and zero["before_bytes"] == zero["after_bytes"] == 62,
                       (zero["window_count"], zero["before_bytes"]))
    except Exception as exc:  # noqa: BLE001
        ck("windows inspection exception", False, f"{type(exc).__name__}: {exc}")

    # --- request build/parse round-trip + invalid mutations ---
    try:
        # R′ appFw: install (31 windows / 293 B) -> 1,210 B request
        afp = HERE / "windows/studio211-appfw-install.json"
        adoc = json.loads(afp.read_text())
        awins = A.windows_from_json(adoc)
        areq = A.build_request(target_id=adoc["target_id"], windows=awins,
                               file_size_before=adoc["before_size"],
                               file_size_after=adoc["after_size"],
                               expect_before_sha=adoc["before_sha256"],
                               expect_after_sha=adoc["after_sha256"],
                               mode=A.MODE_WRITE, flags=adoc["flags"])
        ap = A.parse_request(areq)
        ck("appFw V4 build_request -> parse_request (64 windows / 697 B / 2,546 B)",
           len(areq) == 2546 and ap["window_count"] == 64
           and ap["total_before"] == 697 and ap["total_after"] == 697
           and ap["file_size_before"] == ap["file_size_after"] == 99960744
           and ap["expect_before_sha256"] == A.TARGETS["appfw"]["stock_sha256"]
           and ap["expect_after_sha256"] == A.TARGETS["appfw"]["candidate_sha256"],
           (len(areq), ap["window_count"], ap["total_before"], ap["total_after"]))
        # R′ appFw zero-change: 31 identity windows, flags 1, also 1,210 B
        azp = HERE / "windows/studio211-appfw-zero-change.json"
        zdoc = json.loads(azp.read_text())
        zreq = A.build_request(target_id=zdoc["target_id"],
                               windows=A.windows_from_json(zdoc),
                               file_size_before=zdoc["before_size"],
                               file_size_after=zdoc["after_size"],
                               expect_before_sha=zdoc["before_sha256"],
                               expect_after_sha=zdoc["after_sha256"],
                               mode=A.MODE_WRITE, flags=zdoc["flags"])
        zp = A.parse_request(zreq)
        ck("appFw V4 zero-change request (64 identity windows / flags 1 / 2,546 B)",
           zdoc["flags"] == 1 and zp["window_count"] == 64 and zp["flags"] == 1
           and zp["total_before"] == 697 and zp["total_after"] == 697
           and len(zreq) == 2546,
           (len(zreq), zp["window_count"], zp["flags"]))

        wp = HERE / "windows/studio211-uxc_en-install.json"
        doc = json.loads(wp.read_text())
        wins = A.windows_from_json(doc)
        req = A.build_request(target_id=doc["target_id"], windows=wins,
                              file_size_before=doc["before_size"],
                              file_size_after=doc["after_size"],
                              expect_before_sha=doc["before_sha256"],
                              expect_after_sha=doc["after_sha256"],
                              mode=A.MODE_WRITE, flags=doc["flags"])
        p = A.parse_request(req)
        ck("V4 _f UXC EN build_request -> parse_request round-trip (3/62/874/146472)",
           p["window_count"] == 3 and p["total_before"] == 62
           and p["total_after"] == 874 and p["file_size_after"] == 146472,
           (p["window_count"], p["total_before"], p["total_after"]))
        for label, mut in (
            ("magic", lambda b: b[:8] + b"A7S2W999"[8:]),
            ("target", lambda b: b[:16] + (3).to_bytes(4, "little") + b[20:]),
            ("mode", lambda b: b[:12] + (2).to_bytes(4, "little") + b[16:]),
            ("flags", lambda b: b[:20] + (2).to_bytes(4, "little") + b[24:]),
            ("fnv", lambda b: b[:-1] + bytes([b[-1] ^ 0xFF])),
        ):
            bad = bytearray(req)
            bad = bytearray(mut(bytes(bad)))
            try:
                A.parse_request(bytes(bad))
                ck(f"parse_request rejects bad {label}", False)
            except ValueError:
                ck(f"parse_request rejects bad {label}", True)
        try:
            A.parse_request(req[:-1])
            ck("parse_request rejects truncated request", False)
        except ValueError:
            ck("parse_request rejects truncated request", True)
    except Exception as exc:  # noqa: BLE001
        ck("request round-trip exception", False, f"{type(exc).__name__}: {exc}")

    # --- derive_windows unit tests (pure) ---
    try:
        a = bytes(range(64))
        b2 = bytearray(a); b2[10:13] = b"XYZ"
        w = A.derive_windows(a, bytes(b2))
        ck("derive_windows equal-length edit", len(w) == 1 and w[0]["offset"] == 10
           and A.apply_windows(a, w, 64) == bytes(b2))
        c2 = a + b"TAIL"
        w2 = A.derive_windows(a, c2)
        ck("derive_windows grow: append window",
           w2[-1]["before"] == b"" and w2[-1]["after"] == b"TAIL"
           and A.apply_windows(a, w2, len(c2)) == c2)
        w3 = A.derive_windows(c2, a)
        ck("derive_windows shrink: truncate window",
           w3[-1]["after"] == b"" and w3[-1]["before"] == b"TAIL"
           and A.apply_windows(c2, w3, len(a)) == a)
        w4 = A.reverse_windows(w2)
        ck("reverse_windows install->rollback exact",
           A.apply_windows(c2, w4, len(a)) == a)
    except Exception as exc:  # noqa: BLE001
        ck("derive_windows exception", False, f"{type(exc).__name__}: {exc}")

    # --- stage2-remount: A7S2M001 report + probe request (pure ABI) ---
    try:
        lb = b"/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0"
        lrw = b"/dev/nflasha15 /usr ext2 rw,nodiratime,noatime,sync 0 0"
        vals = [A.RM_MAGIC, 1, A.RM_KIND_WRITE, A.RM_ST_OK, 0, 1, 10,
                1, 1, 1, 0, 1, 1, 0, 1,
                0xC10, 0xC11, 0, 80, 0, 4242,
                len(lb), len(lrw), len(lb),
                0, 0, 0, 0, 0, 0, 0,
                lb.ljust(256, b"\0"), lrw.ljust(256, b"\0"), lb.ljust(256, b"\0")]
        rawrm = A.RM_STRUCT.pack(*vals)
        rep = A.parse_remount_report(rawrm)
        ck("A7S2M001 report parses (896 B)", rep is not None and rep["status"] == 0
           and rep["before_line"] == lb.decode(), (rep or {}).get("status"))
        ck("A7S2M001 report contract checks pass",
           rep is not None and all(ok for _i, ok, _d in A.check_remount_report(
               rep, kind=A.RM_KIND_WRITE, target_id=0, mode=1)))
        ck("mount_line_is_ro()", A.mount_line_is_ro(lb.decode())
           and not A.mount_line_is_ro(lrw.decode()))
        bad = bytearray(rawrm); bad[16:20] = (4).to_bytes(4, "little")
        rbad = A.parse_remount_report(bytes(bad))
        ck("A7S2M001 RW_FAILED caught",
           rbad is not None and not all(ok for _i, ok, _d in A.check_remount_report(
               rbad, kind=A.RM_KIND_WRITE, target_id=0, mode=1)))
        ck("A7S2M001 bad magic / truncated rejected",
           A.parse_remount_report(b"XXXX0001" + rawrm[8:]) is None
           and A.parse_remount_report(rawrm[:-1]) is None)
        v2 = list(vals); v2[2] = A.RM_KIND_PROBE; v2[5] = 0
        v2[24], v2[25], v2[26], v2[27] = 1, 0, 1, 30
        rep2 = A.parse_remount_report(A.RM_STRUCT.pack(*v2))
        ck("A7S2M001 probe report (O_RDWR rw ok / ro EROFS) checks pass",
           rep2 is not None and all(ok for _i, ok, _d in A.check_remount_report(
               rep2, kind=A.RM_KIND_PROBE)))
        ck("probe request ABI", A.build_probe_request()
           == b"A7RPW001" + (1).to_bytes(4, "little") + (0).to_bytes(4, "little"))
    except Exception as exc:  # noqa: BLE001
        ck("remount ABI exception", False, f"{type(exc).__name__}: {exc}")

    # --- whitelist ---
    ck("S2_ALLOWED_PATHS has 11 exact paths", len(S2_ALLOWED_PATHS) == 11,
       len(S2_ALLOWED_PATHS))
    ck("S2_WRITABLE_PATHS is request/worker only + wbi",
       S2_WRITABLE_PATHS == {S2_REQUEST, WBI_REQUEST, UPD_REQUEST, WORKER_PATH})
    ck("no target data path is JIRITSU-writable",
       not any(p.startswith(("/usr", "/cp", "/dev")) for p in S2_ALLOWED_PATHS))
    try:
        class _FakeSession:
            def jiritsu(self, cmd, payload):
                raise AssertionError("should not reach jiritsu")
        f = S2CameraFiles(_FakeSession())
        for bad_path in ("/usr/lib/appFw.so", "/cp/cpapp-b.bin",
                         "/tmp/jiritsu/../cp/cpapp-b.bin",
                         "/tmp/jiritsu/a7cr.s2.request/../x", ""):
            try:
                f.write_file(bad_path, b"x")
                ck(f"path not allowed: {bad_path!r}", False)
            except S2Stop:
                ck(f"path not allowed: {bad_path!r}", True)
        # allowed but not writable (read paths): write refused
        for ro in (S2_RESULT, S2_REMOUNT, UPD_RESULT, UPD_CHUNK):
            try:
                f.write_file(ro, b"x")
                ck(f"read-only path not writable: {ro}", False)
            except S2Stop:
                ck(f"read-only path not writable: {ro}", True)
    except Exception as exc:  # noqa: BLE001
        ck("whitelist exception", False, f"{type(exc).__name__}: {exc}")

    # --- WBI parser ---
    try:
        import struct as _st
        raw = _st.pack("<8sII9q16s16s32s32sII", b"A7WBR001", 1, 1, 0, 0, 0, 4242,
                       1, 0, 1, 0, 0,
                       b"2\n" + b"\0" * 14, b"0\n" + b"\0" * 14,
                       b"*wbi4\n" + b"\0" * 26, b"*wbi4\n" + b"\0" * 26, 1, 0)
        res = parse_wbi_result(raw)
        ck("wbi result parses", res is not None and res["magic"] == b"A7WBR001")
        ck("wbi checks all pass", all(ok for _i, ok, _d in check_wbi_result(res)))
        bad = bytearray(raw); bad[0] = 0
        rb2 = parse_wbi_result(bytes(bad))
        ck("wbi bad magic caught by check_wbi_result",
           rb2 is not None and not all(ok for _i, ok, _d in check_wbi_result(rb2)))
    except Exception as exc:  # noqa: BLE001
        ck("wbi exception", False, f"{type(exc).__name__}: {exc}")

    # --- aggregate logic on synthetic step JSONs ---
    try:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="s2_self_") as td:
            d = Path(td)
            base_step = {"status": "PASS", "stop_reason": "OK", "exit_code": 0,
                         "plan": "install", "variant": "studio211",
                         "targets": ["appfw", "uxc_en", "uxc_zh"],
                         "plan_summary": {"appfw": {"before_sha256": "a" * 64,
                                                     "after_sha256": "b" * 64}},
                         "results": {}}
            write_json(d / "s2-write.json", base_step)
            write_json(d / "s2-wbi-drop.json", {"status": "PASS", "wbi": {}, "after_step": "write"})
            r = refresh_result(d)
            ck("aggregate: write+wbi without verify -> INCOMPLETE",
               r["verdict"] == "INCOMPLETE" and r["stop_reason"] == "awaiting_cold_boot_verify",
               r["verdict"])
            write_json(d / "s2-verify.json", {"status": "PASS"})
            r = refresh_result(d)
            ck("aggregate: install+verify -> PASS (candidate)", r["verdict"] == "PASS"
               and r["final_state"] == "candidate", r["verdict"])
            write_json(d / "s2-rollback.json", {"status": "PASS", "plan": "rollback",
                                                "targets": ["appfw", "uxc_en", "uxc_zh"],
                                                "results": {}})
            r = refresh_result(d)
            ck("aggregate: rollback w/o wbi -> INCOMPLETE",
               r["verdict"] == "INCOMPLETE" and r["stop_reason"] == "rollback_wbi_drop_missing")
            write_json(d / "s2-rollback-wbi-drop.json", {"status": "PASS", "wbi": {}})
            write_json(d / "s2-rollback-verify.json", {"status": "PASS"})
            r = refresh_result(d)
            ck("aggregate: all rollback steps -> ROLLED_BACK (stock)",
               r["verdict"] == "ROLLED_BACK" and r["final_state"] == "stock", r["verdict"])
            write_json(d / "s2-verify.json", {"status": "FAIL", "stop_reason": "x",
                                              "exit_code": 4})
            r = refresh_result(d)
            ck("aggregate: any FAIL -> FAIL", r["verdict"] == "FAIL", r["verdict"])
            d2 = Path(td) / "empty"; d2.mkdir()
            r = refresh_result(d2)
            ck("aggregate: empty -> INCOMPLETE write_not_run",
               r["verdict"] == "INCOMPLETE" and r["stop_reason"] == "write_not_run")
            # zero-change plan flows to PASS with stock final_state
            d3 = Path(td) / "zc"; d3.mkdir()
            zs = dict(base_step); zs["plan"] = "zero-change"
            write_json(d3 / "s2-write.json", zs)
            write_json(d3 / "s2-wbi-drop.json", {"status": "PASS", "wbi": {}})
            write_json(d3 / "s2-verify.json", {"status": "PASS"})
            r = refresh_result(d3)
            ck("aggregate: zero-change + verify -> PASS (stock_after_zero_change)",
               r["verdict"] == "PASS" and r["final_state"] == "stock_after_zero_change",
               r["final_state"])
    except Exception as exc:  # noqa: BLE001
        ck("aggregate exception", False, f"{type(exc).__name__}: {exc}")

    # --- plan/verify direction mapping sanity ---
    try:
        ck("step files list complete", len(STEP_FILES) == 6)
        ck("out root under stage2", OUT_ROOT == HERE / "out")
        ck("default worker path", DEFAULT_WORKER == HERE / "a7apwrite.so")
        ck("default probe worker path",
           DEFAULT_PROBE_WORKER == HERE / "a7remountprobe.so")
        ck("wbi worker path exists", DEFAULT_WBI_WORKER.is_file(), str(DEFAULT_WBI_WORKER))
        ck("dump worker path exists", DEFAULT_DUMP_WORKER.is_file(),
           str(DEFAULT_DUMP_WORKER))
    except Exception as exc:  # noqa: BLE001
        ck("paths exception", False, f"{type(exc).__name__}: {exc}")

    passed = sum(1 for c in checks if c["ok"])
    print(f"\nselftest: {passed}/{len(checks)} PASS")
    print("RESULT:", "PASS" if passed == len(checks) else "FAIL")
    if getattr(args, "report", None):
        write_json(Path(args.report), {"checks": checks, "passed": passed,
                                       "total": len(checks),
                                       "result": "PASS" if passed == len(checks) else "FAIL"})
    return 0 if passed == len(checks) else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _add_common(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--out", default=None,
                    help="evidence dir (default: work/.../stage2/out/s2-<UTC> for write; "
                         "latest s2-* dir for verify/status)")
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--variant", default=None,
                    help="candidate variant (default: manifest default_variant = studio211)")
    ap.add_argument("--targets", default="all",
                    help="comma list of appfw,uxc_en,uxc_zh (default: all)")
    ap.add_argument("--worker", default=str(DEFAULT_WORKER))
    ap.add_argument("--dump-worker", default=str(DEFAULT_DUMP_WORKER))
    ap.add_argument("--wbi-worker", default=str(DEFAULT_WBI_WORKER))
    ap.add_argument("--expect-worker-sha256", default=WORKER_SHA)
    ap.add_argument("--expect-sn", default=protocol.EXPECTED_BODY_SN)
    ap.add_argument("--expect-serial-sha256", default=protocol.EXPECTED_USB_SERIAL_SHA256)
    ap.add_argument("--chunk-timeout", type=float, default=300.0)
    ap.add_argument("--result-timeout", type=float, default=15.0)
    ap.add_argument("--cleanup-leftovers", action="store_true",
                    help="delete a previous Stage2/WBI/G1/updater temp set "
                         "(only the 11 allow-listed paths) before starting, then re-probe")
    ap.add_argument("--force", action="store_true",
                    help="allow reusing an out dir that already has Stage2 evidence")
    ap.add_argument("--no-readback", action="store_true")
    ap.add_argument("--test-mock-root", default=None, help=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="A7CR round7 Stage2 AP writer driver "
                                              "(appFw + 2 UXC)")
    sub = ap.add_subparsers(dest="command", required=True)

    pw = sub.add_parser("write", help="Stage2 AP write session (+ in-session readback); "
                                      "--wbi-drop chains WBI")
    _add_common(pw)
    pw.add_argument("--plan", choices=("install", "zero-change"), default="install",
                    help="install = stock->candidate (appFw+2 UXC); "
                         "zero-change = G1-AP same-bytes write-back drill")
    pw.add_argument("--wbi-drop", action="store_true",
                    help="after a PASS write, run the WBI drop session (Studio 2.11 wbi.so)")

    pwd = sub.add_parser("wbi-drop", help="standalone WBI drop session (drop1 -> mode0)")
    _add_common(pwd)
    pwd.add_argument("--after-step", choices=("write", "rollback"), default="write")

    pv = sub.add_parser("verify", help="post-cold-boot readback + final verdict")
    _add_common(pv)
    pv.add_argument("--expect", choices=("candidate", "stock"), default=None,
                    help="expected state (default: candidate for install, stock for "
                         "zero-change / rollback-verify)")

    prv = sub.add_parser("rollback-verify", help="post-cold-boot readback expecting stock")
    _add_common(prv)

    pr = sub.add_parser("rollback", help="Stage2 AP rollback session (candidate -> stock)")
    _add_common(pr)
    pr.add_argument("--wbi-drop", action="store_true",
                    help="after a PASS rollback, run the WBI drop session")

    prp = sub.add_parser("remount-probe",
                         help="cheap /usr ro->rw->ro remount capability probe "
                              "(a7remountprobe.so; writes no data byte)")
    prp.add_argument("--out", default=None,
                     help="probe evidence dir (default: <HERE>/out/remount-probe-<UTC>)")
    prp.add_argument("--probe-worker", default=str(DEFAULT_PROBE_WORKER))
    prp.add_argument("--expect-probe-sha256", default=PROBE_WORKER_SHA)
    prp.add_argument("--expect-sn", default=protocol.EXPECTED_BODY_SN)
    prp.add_argument("--expect-serial-sha256", default=protocol.EXPECTED_USB_SERIAL_SHA256)
    prp.add_argument("--result-timeout", type=float, default=15.0)
    prp.add_argument("--cleanup-leftovers", action="store_true",
                     help="delete the 11 allow-listed /tmp/jiritsu paths first")
    prp.add_argument("--force", action="store_true",
                     help="allow reusing a probe out dir that already has evidence")
    prp.add_argument("--test-mock-root", default=None, help=argparse.SUPPRESS)

    ps = sub.add_parser("status", help="offline aggregate from existing step JSONs")
    ps.add_argument("--out", default=None)

    pc = sub.add_parser("check", help="offline manifest/windows/request preflight")
    pc.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    pc.add_argument("--variant", default=None)
    pc.add_argument("--targets", default="all")
    pc.add_argument("--worker", default=str(DEFAULT_WORKER))
    pc.add_argument("--expect-worker-sha256", default=WORKER_SHA)
    pc.add_argument("--report", default=None)

    pst = sub.add_parser("selftest", help="offline non-root selftest (no camera)")
    pst.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    pst.add_argument("--report", default=None)

    return ap


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = args.command
    if cmd == "selftest":
        return run_selftest(args)
    if cmd == "check":
        return run_check(args)
    if cmd == "write":
        return run_write(args)
    if cmd == "rollback":
        return run_rollback(args)
    if cmd == "wbi-drop":
        return run_wbi_drop(args, after_step=getattr(args, "after_step", "write"))
    if cmd == "verify":
        return run_verify(args)
    if cmd == "rollback-verify":
        return run_rollback_verify(args)
    if cmd == "remount-probe":
        return run_remount_probe(args)
    if cmd == "status":
        return run_status(args)
    parser.error(f"unknown command {cmd!r}")
    return 2


if __name__ == "__main__":
    try:
        _sys.exit(main())
    except KeyboardInterrupt:
        print("[s2] interrupted", file=_sys.stderr)
        _sys.exit(EXIT_INTERRUPT)
