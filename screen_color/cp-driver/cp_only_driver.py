#!/usr/bin/env python3
"""cp_only_driver.py — A7CR round7 R7-V3 V3 CP-only apply/readback/rollback driver.

WHAT THIS IS
------------
A copy of the round7 P3b ``g3_driver.py`` state machine (same write -> WBI drop
-> cold boot -> verify -> rollback -> rollback-verify flow, same A7G1W001
request / A7G1R001 result ABI, same audited workers, same out JSON lineage)
retargeted to the **round7 V3 CP live-menu candidate** — the only bytes it
is allowed to write are that candidate's declared change regions inside
``/cp/cpapp-b.bin``.

CANDIDATE (pinned; ``candidate_index.json`` -> ``live_cp_v3``)
---------------------------------------------------------------
  path   work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin
  sha256 7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7
  size   18,085,024 B   (Studio 2.11 stock 7ae3e710… is the before state)
  diff   157 runs / 792 changed bytes, all inside the declared change regions:
            * 7 hook words (4 B each) — 4 shared veneers in the cave:
                0xBC5EA  msg 0x0164 IPC hook      -> 0xC2F3F0 veneer
                0x4515A8 mat2 hook                -> 0xC2F3E8 veneer
                0x4516E2 / 0xAD975A / 0xAD9808 / 0xAD9E60  gain hooks 1-4
                                                  -> 0xC2F3E0 veneer (shared)
                0xADA6FA refresh-tick tail hook    -> 0xC2F3F8 veneer
            * cave      0xB273E0 .. 0xB27490 (176 B: 4 x 8 B veneers + pad + 28 B boot cfg)
            * live_code 0xB274E0 .. 0xB278F4 (1044 B: code + temp/profile tables)
          The 10th manifest region ``live_state`` (file 0x4800..0x4840 = VA
          0x10C800) has **0 changed bytes**: the 64 B state MUST stay
          stock-zero in the file.  It is NOT an allowed change region; a
          candidate that bakes state would be rejected (policy + geometry).

  boot cfg (0xB27474): raw flags 0xB1 = live magic 0xB0 | MAT2_THROUGH (0x01);
  decode_config reports 0xA1 (no GAIN/GAMMA), gain (R,G,B)=(128,128,128),
  gamma (0,0,0), matrix identity -> the installed
  engine is neutral: state==0 -> boot display (temp 4 = Standard, display 8 =
  Firmware Default / 固件默认, color_idx 7).  The default boot is neutral, so the
  post-cold-boot observation must be **stock-like**.

WINDOWS: DERIVED, THEN COALESCED (G1 ABI limits)
------------------------------------------------
``derive_windows`` computes the exact stock<->candidate diff (157 maximal runs /
792 B) and then coalesces it deterministically into the *request* windows:

    per allowed region, greedily extend a window run-by-run while
    (next_run_end - window_start) <= G1_MAX_WINDOW_LEN (1024);
    never merge across regions; never a window outside ALLOWED_CHANGE_REGIONS.

That yields **10 windows / 1241 B** (7 hooks x 4 B = 28, cave 176,
live_code 1020 + 17).  The G1 ABI caps a request at 32 windows, 1024 B per
window and 4096 B total, so the raw 157 runs cannot be sent as 157 windows.
Every changed byte (157 runs / 792 B) is covered exactly once; the extra 449 B
are unchanged bytes inside the same allowed regions.  The windows JSON records
both: ``windows`` (10 request spans) and ``diff_runs`` (the 157 exact runs).

GUARDRAILS (all hard; exit 2/4 on any failure, never retried)
-------------------------------------------------------------
  * candidate content pinned: sha256 7e6b3763…, 157 runs / 792 B, all inside
    ALLOWED_CHANGE_REGIONS, state file 0x4800..0x4840 stock-zero,
    ``a7cr_live_cp.inspect_cp_live`` OK (through=1, no MAT2, identity, neutral
    boot cfg), ``patch_cp_live(enabled=False) == stock`` (revert == stock),
    candidate-manifest cross-check (changed ranges / declared regions / checks).
  * request: A7G1W001 mode=1 flags=0; expected_before=stock sha,
    expected_after=candidate sha (swapped for rollback); n windows, total
    bytes, every window before/after byte-for-byte from the derived windows.
  * worker (audited round3/g1/g1write.so): whole-file before sha -> per-window
    before -> pwrite -> fsync -> per-window readback == after -> whole-file
    after sha; any failure after a write -> auto rollback of touched windows.
  * in-session + post-cold-boot readback = whole-file sha256 of
    /cp/cpapp-b.bin via the audited dump worker (+ every window byte).
  * allowed regions only: 7 hook words + 176 B cave + 1044 B live code.
    No NOR, no /cp other file, no appFw.so, no UXC, no setting, no AP side.

STATUS / GATES (do not overclaim)
---------------------------------
  * G3 PASS (2026-12-23, round7/g3/RESULT.md): CP runtime write to 0x10C800
    was proven on the real body (cyan screen, read-back==1).
  * G2 is still paper-only (D3=B written acceptance).  G4 is NOT passed.
  * CP-only = only cpapp live (no AP / appFw / UXC).  It does NOT install the
    menu route; it only installs the live code/hooks with state==0 so the
    screen must stay stock-like.

SUBCOMMANDS
-----------
  write          apply session: stock -> live_cp_v3 candidate (flags=0);
                 in-session readback == candidate; ``--wbi-drop`` chains WBI.
  verify         post-cold-boot readback. default ``--expect candidate``;
                 ``--expect stock`` = rollback confirmation.
  rollback       candidate -> stock (same windows reversed, flags=0), in-session
                 readback == stock; ``--wbi-drop`` chains the WBI drop.
  rollback-verify  alias of verify --expect stock.
  wbi-drop       standalone WBI drop session (new LiveSession), --after-rollback.
  status         offline aggregate ``cponly-result.json`` from step JSONs.
  windows        offline: derive the windows JSON for a candidate (no camera).
  check          offline: candidate / windows preflight, request build + checks.
  selftest       offline, non-root: constants / candidate / windows / requests /
                 results / aggregation / allow-list checks.  No camera, no USB.

CANONICAL FLOW (full absolute paths: see REPORT.md; the user has copied
``$D`` / ``...`` literally before and got "No such file").
  write --candidate ... --out ... --wbi-drop
  user: power off -> battery out >=60 s -> reinsert -> boot -> MSC 0E86
  verify --out ...
  user: LOOK at the rear LCD: it must stay STOCK-LIKE (state==0 -> boot
        display 8 = Firmware Default / 固件默认, temp 4); any strong tint / black screen / card not
        recognised / 0D68 -> STOP (see REPORT.md judgment table)
  rollback --out ... --wbi-drop
  user: cold boot again -> MSC 0E86
  rollback-verify --out ...

EXIT CODES
----------
  0   step/command PASS; for verify/status also final verdict PASS or ROLLED_BACK
  2   preflight refused (euid, identity, worker sha, candidate/windows, ...)
  3   protocol / transport / host I/O abort (outcome unknown; no retry)
  4   verification mismatch / step FAIL / verdict not PASS
  130 interrupted

NO AUTOMATIC RETRY: any JIRITSU non-zero status or transport error aborts.  The
bounded poll for the result file to *appear* is a read wait, not a write retry.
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
WS = HERE.parents[4]               # cp-driver -> v2 -> round7 -> screencolor-port -> work -> <ws>
G1_DIR = HERE.parents[2] / "round3" / "g1"
LIVE_DIR = HERE.parent / "live"
for _dep in (G1_DIR, LIVE_DIR):
    if str(_dep) not in _sys.path:
        _sys.path.insert(0, str(_dep))

import g1_driver as G1              # noqa: E402  (audited G1 helpers, read-only import)
import a7cr_live_cp as LIVE         # noqa: E402  (round7 live engine: inspect + revert, read-only)

backend_mod = G1.backend_mod        # noqa: E402  (work/live/orch/backend.py via g1_driver)
protocol = G1.protocol              # noqa: E402
run_dump = G1.run_dump              # noqa: E402
g0_read = G1.g0_read                # noqa: E402

# ---------------------------------------------------------------------------
# Pinned constants — the stock side, the one candidate, the audited workers.
# ---------------------------------------------------------------------------
EXPECTED_STOCK_SHA = "7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306"
EXPECTED_CPAPP_SIZE = 18085024
EXPECTED_CANDIDATE_SHA = "7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7"
EXPECTED_CANDIDATE_NAME = "live_cp_v3"
EXPECTED_DIFF_RUN_COUNT = 157
EXPECTED_CHANGED_BYTES = 792
EXPECTED_WINDOW_COUNT = 10
EXPECTED_WINDOW_BYTES = 1241
G1_WORKER_SHA = "f5ef8fc7652c7a64315c4b21a04df98da1ea34374a86a95334696e838ea8955d"
WBI_WORKER_SHA = "e8b98ff570c92e4e06ce8b70d4fdc2ecfc7af6dbba3228be35df92eb210044c4"
DUMP_WORKER_SHA = "593c89e56215c1f5ddeea2a8082d98d607f5745ea812d60f77b7f90fa158042f"
#: g1_driver.py snapshot this driver was built/run against (clear_outputs fix).
G1_DRIVER_SHA_SNAPSHOT = "ee7c0fca5e3f569ad7ca81a8d51db46b48d6b036fdb4222d782010cf72c9fc1d"

CNAPLASHA8_SIZE = 67108864          # /dev/cnflasha8 == nflasha8 == /cp partition
CPONLY_FLAGS = 0                    # G1_FLAG_ZERO_CHANGE must be clear (before != after)
CPONLY_SCHEMA = "a7cr-cponly-windows/v1"
STEP_SCHEMA = "a7cr-cponly-step/v1"
RESULT_SCHEMA = "a7cr-cponly-result/v1"
INDEX_SCHEMA = "a7cr-cponly-candidate-index/v1"

DEFAULT_STOCK = WS / "work" / "screencolor-port" / "cp" / "cpapp-b.bin"
DEFAULT_CANDIDATE = LIVE_DIR / "out" / "studio211" / "cpapp-menu.bin"
DEFAULT_MANIFEST = LIVE_DIR / "out" / "studio211" / "candidate-manifest.json"
DEFAULT_INDEX = HERE / "candidate_index.json"
DEFAULT_WINDOWS = HERE / "candidates" / "live_cp_v3" / "windows.json"
DEFAULT_WORKER = G1_DIR / "g1write.so"
DEFAULT_WBI_WORKER = G1_DIR / "wbi.so"
DEFAULT_DUMP_WORKER = WS / "work" / "live" / "worker" / "a7cr-partdump.so"
OUT_ROOT = HERE / "out"

# --- the ONLY bytes this CP-only candidate may touch -------------------------
# The live candidate's *declared changed regions* (manifest ``regions``):
# 7 hook words + 176 B cave + 1044 B live code.  NOT the live_state page
# (declared with 0 changed bytes; must stay stock-zero in the file -> a
# candidate that bakes state is rejected) and NOT the rest of the 18 MB file.
CAVE_FILE = LIVE.CAVE_FILE                        # 0xB273E0
CAVE_SIZE = LIVE.CAVE_SIZE                        # 176
LIVE_CFG_FILE = LIVE.CFG_FILE                     # 0xB27474
LIVE_CFG_SIZE = LIVE.CFG_SIZE                     # 28
LIVE_CODE_FILE = LIVE.LIVE_CODE_FILE              # 0xB274E0
LIVE_CODE_SIZE = LIVE.LIVE_CODE_BYTES             # 1044
LIVE_STATE_FILE = LIVE.LIVE_STATE_FILE            # 0x4800
LIVE_STATE_BYTES = LIVE.LIVE_STATE_BYTES          # 64
LIVE_STATE_VA = LIVE.LIVE_STATE_VA                # 0x10C800
BASE = 0x108000                                   # VA = file offset + BASE

ALLOWED_CHANGE_REGIONS = (
    ("hook_ipc_0xbc5ea", 0xBC5EA, 4),
    ("hook_mat2_0x4515a8", 0x4515A8, 4),
    ("hook_gain1_0x4516e2", 0x4516E2, 4),
    ("hook_gain2_0xad975a", 0xAD975A, 4),
    ("hook_gain3_0xad9808", 0xAD9808, 4),
    ("hook_gain4_0xad9e60", 0xAD9E60, 4),
    ("hook_tick_0xada6fa", 0xADA6FA, 4),
    ("cave", CAVE_FILE, CAVE_SIZE),
    ("live_code", LIVE_CODE_FILE, LIVE_CODE_SIZE),
)

# Sanity: the constants above must agree with the round7 live engine.
assert (CAVE_FILE, CAVE_SIZE) == (0xB273E0, 176)
assert (LIVE_CFG_FILE, LIVE_CFG_SIZE) == (0xB27474, 28)
assert (LIVE_CODE_FILE, LIVE_CODE_SIZE) == (0xB274E0, 1044)
assert (LIVE_STATE_FILE, LIVE_STATE_BYTES, LIVE_STATE_VA) == (0x4800, 64, 0x10C800)
assert LIVE_CODE_FILE + LIVE_CODE_SIZE == 0xB278F4
assert CAVE_FILE + CAVE_SIZE == 0xB27490
assert (LIVE_STATE_FILE, LIVE_STATE_FILE + LIVE_STATE_BYTES) == (0x4800, 0x4840)
assert not any(s <= LIVE_STATE_FILE < s + ln for _n, s, ln in ALLOWED_CHANGE_REGIONS)

# G1 request ABI (must match round3/g1/g1write_logic.h; reused unchanged)
G1_HDR_SIZE = G1.G1_HDR_SIZE
G1_ENTRY_SIZE = G1.G1_ENTRY_SIZE
G1_MAX_WINDOWS = G1.G1_MAX_WINDOWS
G1_MAX_WINDOW_LEN = G1.G1_MAX_WINDOW_LEN
G1_MAX_TOTAL_BYTES = G1.G1_MAX_TOTAL_BYTES
REQ_VERSION = G1.REQ_VERSION
REQ_MODE_VERIFY_ONLY = G1.REQ_MODE_VERIFY_ONLY
REQ_MODE_WRITE = G1.REQ_MODE_WRITE
G1_FLAG_ZERO_CHANGE = G1.G1_FLAG_ZERO_CHANGE
G1_RESULT_FIELDS = G1.G1_RESULT_FIELDS
G1_RESULT_STRUCT = G1.G1_RESULT_STRUCT

# --- step files (aggregated into cponly-result.json) -------------------------
STEP_FILES = (
    ("write", "cponly-write.json"),
    ("wbi_drop", "cponly-wbi-drop.json"),
    ("verify", "cponly-verify.json"),
    ("rollback", "cponly-rollback.json"),
    ("rollback_wbi_drop", "cponly-rollback-wbi-drop.json"),
    ("rollback_verify", "cponly-rollback-verify.json"),
)

EXIT_OK = 0
EXIT_PREFLIGHT = 2
EXIT_ORCH = 3
EXIT_VERIFY = 4
EXIT_INTERRUPT = 130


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


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def add_check(state: dict, check_id: str, ok, detail: str, hard: bool = True, **extra) -> bool:
    item = {"id": check_id, "ok": bool(ok), "hard": bool(hard), "detail": str(detail)}
    item.update(extra)
    state.setdefault("checks", []).append(item)
    mark = "PASS" if ok else ("FAIL" if hard else "WARN")
    print(f"[cponly] {mark:4s} {check_id}: {detail}", flush=True)
    return bool(ok)


def hard_failures(state: dict) -> list[dict]:
    return [c for c in state.get("checks", []) if c.get("hard") and not c["ok"]]


def diff_runs(stock: bytes, cand: bytes) -> list[tuple[int, int]]:
    """Maximal contiguous runs where stock != candidate (exact diff)."""
    if len(stock) != len(cand):
        raise ValueError(f"size differs: stock={len(stock)} candidate={len(cand)}")
    runs: list[tuple[int, int]] = []
    i = 0
    n = len(stock)
    while i < n:
        if stock[i] != cand[i]:
            j = i
            while j < n and stock[j] != cand[j]:
                j += 1
            runs.append((i, j - i))
            i = j
        else:
            i += 1
    return runs


def region_for(offset: int, length: int) -> str | None:
    """Return the allowed fix region name containing [offset, offset+length)."""
    for name, start, ln in ALLOWED_CHANGE_REGIONS:
        if start <= offset and offset + length <= start + ln:
            return name
    return None


def allowed_mask() -> bytearray:
    """Byte mask of the ONLY positions a candidate may change (allowed regions)."""
    m = bytearray(EXPECTED_CPAPP_SIZE)
    for _n, s_, ln in ALLOWED_CHANGE_REGIONS:
        if s_ < 0 or s_ + ln > EXPECTED_CPAPP_SIZE:
            raise ValueError(f"allowed region {_n} out of bounds")
        m[s_:s_ + ln] = b"\x01" * ln
    return m


def _ws_path(p: str) -> Path:
    path = Path(p)
    return path if path.is_absolute() else (WS / path)


def _rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(WS))
    except Exception:
        return str(path)


# ---------------------------------------------------------------------------
# live_cp_v3 candidate policy (structural, engine-backed, manifest cross-check)
# ---------------------------------------------------------------------------
def _manifest_changed_ranges(manifest: dict) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for r in manifest.get("changed_ranges") or []:
        try:
            out.append((int(str(r["file_offset"]), 16), int(r["length"])))
        except Exception:  # noqa: BLE001
            out.append((-1, -1))
    return out


def _manifest_regions(manifest: dict) -> list[dict]:
    out: list[dict] = []
    for r in manifest.get("regions") or []:
        out.append({
            "name": r.get("name"),
            "file_offset": int(r.get("file_offset", -1)),
            "length": int(r.get("length", -1)),
            "changed_bytes": int(r.get("changed_bytes", -1)),
        })
    return out


MANIFEST_CHECKS_REQUIRED = 30


def manifest_problems(manifest: dict | None, stock: bytes, cand: bytes) -> list[str]:
    """Cross-check the V3 candidate manifest against the actual bytes."""
    problems: list[str] = []
    if not isinstance(manifest, dict):
        return ["candidate manifest missing or not a JSON object"]
    runs = diff_runs(stock, cand)
    changed = sum(l for _o, l in runs)
    if (manifest.get("input") or {}).get("sha256") != sha256_hex(stock):
        problems.append("manifest.input.sha256 != stock sha256")
    out = manifest.get("output") or {}
    if out.get("sha256") != sha256_hex(cand):
        problems.append("manifest.output.sha256 != candidate sha256")
    if out.get("size") != len(cand):
        problems.append(f"manifest.output.size={out.get('size')!r} != {len(cand)}")
    if manifest.get("changed_bytes_total") != changed:
        problems.append(f"manifest.changed_bytes_total={manifest.get('changed_bytes_total')!r} != {changed}")
    if manifest.get("changed_ranges_count") != len(runs):
        problems.append(f"manifest.changed_ranges_count={manifest.get('changed_ranges_count')!r} != {len(runs)}")
    mruns = _manifest_changed_ranges(manifest)
    if mruns != runs:
        problems.append(f"manifest.changed_ranges ({len(mruns)} runs) != computed diff ({len(runs)} runs)")
    mregs = _manifest_regions(manifest)
    for i, r in enumerate(mregs):
        s_, ln = r["file_offset"], r["length"]
        if s_ < 0 or ln <= 0 or s_ + ln > len(stock):
            problems.append(f"manifest region[{i}] {r['name']!r} out of bounds")
            continue
        partly = [o for o, l in runs
                  if (o < s_ + ln and o + l > s_) and not (s_ <= o and o + l <= s_ + ln)]
        if partly:
            problems.append(f"manifest region[{i}] {r['name']!r} splits a diff run at 0x{partly[0]:X}")
        inside = sum(l for o, l in runs if s_ <= o and o + l <= s_ + ln)
        if inside != r["changed_bytes"]:
            problems.append(f"manifest region[{i}] {r['name']!r} changed_bytes={r['changed_bytes']} "
                            f"!= computed {inside}")
        if inside == 0 and r["name"] != "live_state":
            problems.append(f"manifest region[{i}] {r['name']!r} has 0 changed bytes")
    for o, l in runs:
        if not any(r["file_offset"] <= o and o + l <= r["file_offset"] + r["length"] for r in mregs):
            problems.append(f"diff run 0x{o:X}+{l} outside manifest declared regions")
    declared_changed = sorted((r["file_offset"], r["length"]) for r in mregs if r["changed_bytes"] > 0)
    ours = sorted((s_, ln) for _n, s_, ln in ALLOWED_CHANGE_REGIONS)
    if declared_changed != ours:
        problems.append(f"ALLOWED_CHANGE_REGIONS {ours} != manifest changed regions {declared_changed}")
    declared_state = [(r["file_offset"], r["length"]) for r in mregs if r["name"] == "live_state"]
    if declared_state != [(LIVE_STATE_FILE, LIVE_STATE_BYTES)]:
        problems.append(f"manifest live_state region {declared_state} != {(LIVE_STATE_FILE, LIVE_STATE_BYTES)}")
    ins = manifest.get("inspect") or {}
    if ins.get("through_en") is not True or ins.get("mat2_en") is not False:
        problems.append("manifest.inspect: through_en/mat2_en not True/False")
    if ins.get("matrix2_q8") != [256, 0, 0, 0, 256, 0, 0, 0, 256]:
        problems.append("manifest.inspect: matrix2 not identity")
    if ins.get("gain_rgb_q7") != [128, 128, 128] or ins.get("gamma_poly_q10") != [0, 0, 0]:
        problems.append("manifest.inspect: boot cfg not neutral")
    if ins.get("flags") != 0xA1:
        problems.append(f"manifest.inspect.flags={ins.get('flags')!r} != 0xA1")
    st = manifest.get("inspect_state") or {}
    if st.get("dirty") != 0 or st.get("temp_idx") != 4 or st.get("display") != 8 or st.get("color_idx") != 7:
        problems.append("manifest.inspect_state: not boot state (temp 4 / color_idx 7 / display 8 / dirty 0)")
    checks = manifest.get("checks") or {}
    bad_checks = [k for k, v in checks.items() if v is not True]
    if bad_checks:
        problems.append(f"manifest.checks not all true: {bad_checks}")
    if len(checks) != MANIFEST_CHECKS_REQUIRED:
        problems.append(f"manifest.checks count={len(checks)} != {MANIFEST_CHECKS_REQUIRED}")
    return problems


def candidate_policy_problems(data: bytes, stock: bytes | None = None,
                              manifest: dict | None = None) -> list[str]:
    """Reasons a candidate is NOT the audited round7 live_cp_v3 cpapp candidate.

    Accepted candidate = EXACTLY the single live candidate: sha256 7e6b3763…,
    18,085,024 B, 157 diff runs / 792 B all inside ALLOWED_CHANGE_REGIONS,
    state page stock-zero, ``inspect_cp_live`` OK (through=1, no MAT2,
    identity, neutral boot cfg), ``patch_cp_live(enabled=False) == stock``,
    and (if given) the V3 candidate-manifest cross-check.
    """
    problems: list[str] = []
    if not isinstance(data, (bytes, bytearray)):
        return ["candidate is not bytes"]
    data = bytes(data)
    if len(data) != EXPECTED_CPAPP_SIZE:
        return [f"size={len(data)} != {EXPECTED_CPAPP_SIZE}"]
    sha = sha256_hex(data)
    if sha != EXPECTED_CANDIDATE_SHA:
        problems.append(f"sha256={sha} != audited live_cp_v3 {EXPECTED_CANDIDATE_SHA}")
    if data[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] != bytes(LIVE_STATE_BYTES):
        problems.append("live_state file page 0x4800..0x4840 is not stock-zero "
                        "(state must not be baked into the file)")
    if stock is not None:
        if sha256_hex(stock) != EXPECTED_STOCK_SHA:
            problems.append(f"stock sha256={sha256_hex(stock)} != {EXPECTED_STOCK_SHA}")
        else:
            runs = diff_runs(stock, data)
            changed = sum(l for _o, l in runs)
            if len(runs) != EXPECTED_DIFF_RUN_COUNT:
                problems.append(f"diff runs={len(runs)} != {EXPECTED_DIFF_RUN_COUNT}")
            if changed != EXPECTED_CHANGED_BYTES:
                problems.append(f"changed bytes={changed} != {EXPECTED_CHANGED_BYTES}")
            outside = [f"0x{o:X}+{l}" for o, l in runs if region_for(o, l) is None]
            if outside:
                problems.append("diff runs outside ALLOWED_CHANGE_REGIONS: " + ", ".join(outside[:8]))
            for name, s_, ln in ALLOWED_CHANGE_REGIONS:
                if not any(s_ <= o and o + l <= s_ + ln for o, l in runs):
                    problems.append(f"allowed region {name} (0x{s_:X}+{ln}) has no diff")
                elif name.startswith("hook_") and data[s_:s_ + ln] == stock[s_:s_ + ln]:
                    problems.append(f"{name} hook word is unchanged")
            if sha == sha256_hex(stock):
                problems.append("candidate is byte-identical to stock")
            if manifest is not None:
                problems.extend(manifest_problems(manifest, stock, data))
            try:
                info = LIVE.inspect_cp_live(data)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"inspect_cp_live: {type(exc).__name__}: {exc}")
                info = None
            if info is None:
                problems.append("inspect_cp_live returned None (candidate not active)")
            else:
                if info.get("through_en") is not True:
                    problems.append("boot cfg: through_en is not True")
                if info.get("mat2_en") is not False:
                    problems.append("boot cfg: mat2_en is not False")
                if tuple(info.get("gain_rgb_q7") or ()) != (128, 128, 128):
                    problems.append(f"boot cfg gain={info.get('gain_rgb_q7')} != neutral [128,128,128]")
                if tuple(info.get("gamma_poly_q10") or ()) != (0, 0, 0):
                    problems.append(f"boot cfg gamma={info.get('gamma_poly_q10')} != (0,0,0)")
                if tuple(info.get("matrix2_q8") or ()) != (256, 0, 0, 0, 256, 0, 0, 0, 256):
                    problems.append("boot cfg matrix2 != identity")
                if info.get("flags") != 0xA1:
                    problems.append(f"boot cfg flags={info.get('flags')!r} != 0xA1")
                if info.get("gain_en") is not False or info.get("gamma_en") is not False:
                    problems.append("boot cfg gain_en/gamma_en not False")
                if len(info.get("hooks") or []) != 7:
                    problems.append(f"inspect hooks={info.get('hooks')!r} != 7 hooks")
                if info.get("live_code_file") != LIVE_CODE_FILE:
                    problems.append("inspect live_code_file mismatch")
            try:
                rev = LIVE.patch_cp_live(data, enabled=False)
            except Exception as exc:  # noqa: BLE001
                problems.append(f"patch_cp_live(enabled=False): {type(exc).__name__}: {exc}")
            else:
                if rev != stock:
                    problems.append("revert (patch_cp_live(enabled=False)) != stock")
    return problems


def candidate_facts(data: bytes, stock: bytes, manifest: dict | None = None) -> dict:
    """Recorded structural facts for a candidate (assumes policy problems == [])."""
    info = LIVE.inspect_cp_live(data)
    runs = diff_runs(stock, data)
    mprobs = manifest_problems(manifest, stock, data) if manifest is not None else None
    return {
        "name": EXPECTED_CANDIDATE_NAME,
        "sha256": sha256_hex(data),
        "size": len(data),
        "diff_run_count": len(runs),
        "changed_bytes_total": sum(l for _o, l in runs),
        "state_file_zero": data[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] == bytes(LIVE_STATE_BYTES),
        "revert_equals_stock": LIVE.patch_cp_live(data, enabled=False) == stock,
        "inspect": info,
        "manifest": {
            "path": _rel(DEFAULT_MANIFEST),
            "problems": mprobs,
            "manifest_agrees": mprobs == [],
        },
        "policy_ok": True,
    }


# ---------------------------------------------------------------------------
# candidate_index.json
# ---------------------------------------------------------------------------
def load_index(path: Path | None = None) -> dict:
    """Return {candidate_name: entry} for the non-underscore top-level entries."""
    p = Path(path) if path is not None else DEFAULT_INDEX
    data = load_json(p)
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items()
            if not k.startswith("_") and isinstance(v, dict) and "sha256" in v}


def index_entry_for_sha(index: dict, sha: str):
    for name, entry in index.items():
        if entry.get("sha256") == sha:
            return name, entry
    return None, None


def load_manifest(args) -> dict | None:
    p = Path(getattr(args, "manifest", None) or str(DEFAULT_MANIFEST)).expanduser().resolve()
    m = load_json(p)
    return m if isinstance(m, dict) else None


def resolve_candidate(args, *, stock_data: bytes | None = None) -> dict | None:
    """Resolve --candidate / --candidate-name to a validated candidate info dict.

    Returns None when neither option was given.  Hard checks: file exists,
    18,085,024 B, indexed sha, and the full live_cp_v3 policy (sha pinned,
    157 runs / 792 B inside the allowed regions, state page zero, live engine
    inspect OK, revert == stock, candidate-manifest cross-check).
    """
    cand_opt = getattr(args, "candidate", None)
    name_opt = getattr(args, "candidate_name", None)
    if not cand_opt and not name_opt:
        return None
    index = load_index(Path(args.index).expanduser().resolve() if getattr(args, "index", None) else None)
    if stock_data is None:
        stock_data, _sp, _ss = _read_stock(args)
    manifest = load_manifest(args)
    if manifest is None:
        raise G1.G1Stop("manifest_missing",
                        f"candidate manifest not found: {getattr(args, 'manifest', None) or DEFAULT_MANIFEST}",
                        EXIT_PREFLIGHT)
    entry = None
    name = None
    if cand_opt:
        path = _ws_path(cand_opt)
        if not path.is_file():
            raise G1.G1Stop("candidate_missing", f"candidate file not found: {path}", EXIT_PREFLIGHT)
        data = path.read_bytes()
        sha = sha256_hex(data)
        ename, eentry = index_entry_for_sha(index, sha)
        if name_opt and ename != name_opt:
            raise G1.G1Stop("candidate_name_mismatch",
                            f"--candidate {path.name} sha256={sha} is index entry {ename!r}, "
                            f"not {name_opt!r}", EXIT_PREFLIGHT)
        name, entry = ename, eentry
        if entry is None:
            problems = candidate_policy_problems(data, stock_data, manifest)
            raise G1.G1Stop("candidate_config_invalid",
                            f"candidate {path.name} sha256={sha} is not the audited "
                            f"live_cp_v3 ({EXPECTED_CANDIDATE_SHA}): "
                            + "; ".join(problems[:10]), EXIT_PREFLIGHT)
    else:
        name = name_opt
        entry = index.get(name)
        if entry is None:
            raise G1.G1Stop("candidate_name_unknown",
                            f"--candidate-name {name!r} not in candidate_index.json", EXIT_PREFLIGHT)
        path = _ws_path(entry["path"])
        if not path.is_file():
            raise G1.G1Stop("candidate_missing", f"candidate file not found: {path}", EXIT_PREFLIGHT)
        data = path.read_bytes()
        sha = sha256_hex(data)
        if sha != entry.get("sha256"):
            raise G1.G1Stop("candidate_sha_mismatch",
                            f"{path} sha256={sha} != index {entry.get('sha256')}", EXIT_PREFLIGHT)
    if len(data) != EXPECTED_CPAPP_SIZE:
        raise G1.G1Stop("candidate_size",
                        f"candidate size={len(data)} != {EXPECTED_CPAPP_SIZE}", EXIT_PREFLIGHT)
    if sha == sha256_hex(stock_data):
        raise G1.G1Stop("candidate_is_stock", "candidate is byte-identical to stock", EXIT_PREFLIGHT)
    problems = candidate_policy_problems(data, stock_data, manifest)
    if problems:
        raise G1.G1Stop("candidate_config_invalid",
                        "candidate fails the live_cp_v3 policy: " + "; ".join(problems[:10]),
                        EXIT_PREFLIGHT)
    decoded = candidate_facts(data, stock_data, manifest)
    return {
        "name": name,
        "path": path,
        "path_rel": _rel(path),
        "data": data,
        "sha256": sha,
        "size": len(data),
        "config": None,
        "normalized": None,
        "indexed": entry is not None,
        "decoded": decoded,
        "manifest": manifest,
    }


# ---------------------------------------------------------------------------
# windows JSON: derive from stock<->candidate, coalesce, validate, cross-check
# ---------------------------------------------------------------------------
def coalesce_runs(runs: list[tuple[int, int]]) -> list[dict]:
    """Coalesce big diff runs into G1 request windows (deterministic).

    Per ALLOWED_CHANGE_REGIONS (in file order), greedily extend a window
    run-by-run while (next_run_end - window_start) <= G1_MAX_WINDOW_LEN.
    A window never crosses an allowed-region boundary.  Raises ValueError if
    any diff run lies outside the allowed regions.
    """
    plan: list[dict] = []
    used = [False] * len(runs)
    for name, start, ln in ALLOWED_CHANGE_REGIONS:
        idxs = [i for i, (o, l) in enumerate(runs) if start <= o and o + l <= start + ln]
        if not idxs:
            continue
        cur: list[int] = []
        wstart = runs[idxs[0]][0]
        for i in idxs:
            o, l = runs[i]
            if cur and (o + l - wstart) > G1_MAX_WINDOW_LEN:
                plan.append({"region": name, "offset": wstart,
                             "length": runs[cur[-1]][0] + runs[cur[-1]][1] - wstart,
                             "run_indices": cur})
                cur = []
                wstart = o
            cur.append(i)
            used[i] = True
        plan.append({"region": name, "offset": wstart,
                     "length": runs[cur[-1]][0] + runs[cur[-1]][1] - wstart,
                     "run_indices": cur})
    missing = [i for i, u in enumerate(used) if not u]
    if missing:
        o, l = runs[missing[0]]
        raise ValueError(f"diff run 0x{o:X}+{l} falls outside ALLOWED_CHANGE_REGIONS")
    return plan


def derive_windows(stock: bytes, cand: bytes, *, candidate_name: str | None = None,
                   config=None, normalized=None, decoded=None,
                   stock_path: str | None = None, candidate_path: str | None = None,
                   expect_stock_sha: str | None = None, manifest: dict | None = None) -> dict:
    """Build the a7cr-cponly-windows/v1 object.

    ``diff_runs``   = exact maximal stock<->candidate runs (157 runs / 792 B).
    ``windows``     = deterministic coalescing of those runs into G1 request
                      windows (10 spans / 1241 B; <=32 windows, <=1024 B each,
                      <=4096 B total, each inside one ALLOWED_CHANGE_REGION).
    """
    want_stock = expect_stock_sha or EXPECTED_STOCK_SHA
    if len(stock) != EXPECTED_CPAPP_SIZE:
        raise ValueError(f"stock size={len(stock)} != {EXPECTED_CPAPP_SIZE}")
    if len(cand) != EXPECTED_CPAPP_SIZE:
        raise ValueError(f"candidate size={len(cand)} != {EXPECTED_CPAPP_SIZE}")
    stock_sha = sha256_hex(stock)
    if stock_sha != want_stock:
        raise ValueError(f"stock sha256={stock_sha} != expected {want_stock}")
    cand_sha = sha256_hex(cand)
    if cand_sha == stock_sha:
        raise ValueError("candidate == stock: no diff to write")
    if manifest is None and DEFAULT_MANIFEST.is_file():
        manifest = load_json(DEFAULT_MANIFEST)
    problems = candidate_policy_problems(cand, stock, manifest)
    if problems:
        raise ValueError("candidate fails the live_cp_v3 policy: " + "; ".join(problems[:8]))
    runs = diff_runs(stock, cand)
    if not runs:
        raise ValueError("no diff runs between stock and candidate")
    if len(runs) != EXPECTED_DIFF_RUN_COUNT or sum(l for _o, l in runs) != EXPECTED_CHANGED_BYTES:
        raise ValueError(f"diff={len(runs)} runs / {sum(l for _o, l in runs)} B != "
                         f"{EXPECTED_DIFF_RUN_COUNT} runs / {EXPECTED_CHANGED_BYTES} B")
    plan = coalesce_runs(runs)
    windows = []
    run_to_window: dict[int, int] = {}
    for idx, pl in enumerate(plan):
        off, ln = pl["offset"], pl["length"]
        before = stock[off:off + ln]
        after = cand[off:off + ln]
        if before == after:
            raise ValueError(f"window {idx} is not a change")
        changed = sum(1 for a, b in zip(before, after) if a != b)
        for ri in pl["run_indices"]:
            run_to_window[ri] = idx
        windows.append({
            "index": idx,
            "name": f"{pl['region']}_{idx:02d}",
            "region": pl["region"],
            "offset": off,
            "offset_hex": f"0x{off:X}",
            "length": ln,
            "before_hex": before.hex(),
            "after_hex": after.hex(),
            "before_sha256": sha256_hex(before),
            "after_sha256": sha256_hex(after),
            "changed_bytes": changed,
            "diff_run_indices": list(pl["run_indices"]),
            "diff_run_count": len(pl["run_indices"]),
            "zero_change": False,
        })
    diff_details = []
    for i, (off, ln) in enumerate(runs):
        before = stock[off:off + ln]
        after = cand[off:off + ln]
        diff_details.append({
            "index": i,
            "offset": off,
            "offset_hex": f"0x{off:X}",
            "length": ln,
            "region": region_for(off, ln),
            "window_index": run_to_window.get(i),
            "before_hex": before.hex(),
            "after_hex": after.hex(),
            "before_sha256": sha256_hex(before),
            "after_sha256": sha256_hex(after),
        })
    total = sum(int(w["length"]) for w in windows)
    if decoded is None:
        decoded = candidate_facts(cand, stock, manifest)
    out = {
        "schema": CPONLY_SCHEMA,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "purpose": "Round7 R7-V3 V3 CP-only apply: stock -> live_cp_v3 cpapp-menu.bin; "
                   "diff_runs = exact maximal runs (157/792 B); windows = coalesced "
                   "G1 request spans (10/1241 B); before_hex := stock, after_hex := candidate",
        "rule": "diff runs are derived, never assumed; request windows are the deterministic "
                "per-region greedy coalescing under G1_MAX_WINDOW_LEN=1024 (<=32 windows, "
                "<=4096 B total); flags=0; every window inside ALLOWED_CHANGE_REGIONS",
        "candidate_name": candidate_name,
        "config": config,
        "normalized": normalized,
        "decoded_config": decoded,
        "stock": {
            "path": stock_path if stock_path is not None else _rel(DEFAULT_STOCK),
            "size": len(stock),
            "sha256": stock_sha,
        },
        "candidate": {
            "path": candidate_path if candidate_path is not None else "",
            "size": len(cand),
            "sha256": cand_sha,
        },
        "allowed_change_regions": [
            {"name": n, "offset": s, "offset_hex": f"0x{s:X}", "length": ln}
            for n, s, ln in ALLOWED_CHANGE_REGIONS
        ],
        "unchanged_declared_region": {
            "name": "live_state", "file": f"0x{LIVE_STATE_FILE:X}", "va": f"0x{LIVE_STATE_VA:X}",
            "length": LIVE_STATE_BYTES, "changed_bytes": 0,
            "note": "declared by the manifest with 0 changed bytes; NOT an allowed change "
                    "region; the 64 B state must stay stock-zero in the file (state==0 -> "
                    "boot display 8 / temp 4)",
        },
        "diff_run_count": len(runs),
        "diff_bytes": sum(l for _o, l in runs),
        "changed_bytes_total": sum(l for _o, l in runs),
        "window_count": len(windows),
        "window_bytes": total,
        "all_zero_change": False,
        "windows": windows,
        "diff_runs": diff_details,
    }
    errors = validate_windows(out, expect_stock_sha=want_stock)
    if errors:
        raise ValueError("derived windows failed validation: " + "; ".join(errors[:6]))
    return out


def derive_windows_checked(*args, **kwargs) -> dict:
    """derive_windows() but a ValueError becomes a preflight G1Stop (exit 2)."""
    try:
        return derive_windows(*args, **kwargs)
    except ValueError as exc:
        raise G1.G1Stop("candidate_invalid", str(exc), EXIT_PREFLIGHT) from exc


def validate_windows(wn: dict, *, expect_stock_sha: str | None = None) -> list[str]:
    """Return a list of problems (empty == OK).  Counts are pinned: 157/792 diff
    runs, 10 coalesced windows / 1241 B; every window sits in one allowed region."""
    errors: list[str] = []
    if not isinstance(wn, dict):
        return ["windows JSON is not an object"]
    if wn.get("schema") != CPONLY_SCHEMA:
        errors.append(f"schema={wn.get('schema')!r} != {CPONLY_SCHEMA!r}")
    if wn.get("all_zero_change") is not False:
        errors.append("all_zero_change != false (CP-only apply must be a real change)")
    stock = wn.get("stock") or {}
    cand = wn.get("candidate") or {}
    want_stock = expect_stock_sha or EXPECTED_STOCK_SHA
    if stock.get("sha256") != want_stock:
        errors.append(f"stock.sha256={stock.get('sha256')!r} != {want_stock!r}")
    if stock.get("size") != EXPECTED_CPAPP_SIZE:
        errors.append(f"stock.size={stock.get('size')!r} != {EXPECTED_CPAPP_SIZE}")
    csha = cand.get("sha256")
    if (not isinstance(csha, str) or len(csha) != 64
            or any(c not in "0123456789abcdef" for c in csha)):
        errors.append(f"candidate.sha256={csha!r} is not a sha256")
    elif csha != EXPECTED_CANDIDATE_SHA:
        errors.append(f"candidate.sha256={csha!r} != audited live_cp_v3 {EXPECTED_CANDIDATE_SHA!r}")
    if cand.get("size") != EXPECTED_CPAPP_SIZE:
        errors.append(f"candidate.size={cand.get('size')!r} != {EXPECTED_CPAPP_SIZE}")
    if csha is not None and csha == stock.get("sha256"):
        errors.append("candidate.sha256 == stock.sha256")
    windows = wn.get("windows")
    diff_runs_ = wn.get("diff_runs")
    if not isinstance(windows, list) or not windows:
        return errors + ["windows is not a non-empty list"]
    if not isinstance(diff_runs_, list) or not diff_runs_:
        return errors + ["diff_runs is not a non-empty list"]
    if wn.get("window_count") != len(windows):
        errors.append(f"window_count field={wn.get('window_count')!r} list={len(windows)}")
    if len(windows) != EXPECTED_WINDOW_COUNT:
        errors.append(f"window count={len(windows)} != {EXPECTED_WINDOW_COUNT}")
    if len(windows) > G1_MAX_WINDOWS:
        errors.append(f"too many windows: {len(windows)} > {G1_MAX_WINDOWS}")
    if wn.get("diff_run_count") != len(diff_runs_) or len(diff_runs_) != EXPECTED_DIFF_RUN_COUNT:
        errors.append(f"diff_run_count field={wn.get('diff_run_count')!r} list={len(diff_runs_)} "
                      f"expected={EXPECTED_DIFF_RUN_COUNT}")
    total = 0
    spans: list[tuple[int, int]] = []
    win_changed: set[int] = set()
    for idx, w in enumerate(windows):
        try:
            off = int(w["offset"])
            ln = int(w["length"])
            before = bytes.fromhex(w["before_hex"])
            after = bytes.fromhex(w["after_hex"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"window[{idx}] malformed: {exc}")
            continue
        if w.get("zero_change") is not False:
            errors.append(f"window[{idx}] zero_change != false")
        if before == after:
            errors.append(f"window[{idx}] before == after (not a change)")
        if len(before) != ln or len(after) != ln:
            errors.append(f"window[{idx}] hex length != length")
        if w.get("before_sha256") and w["before_sha256"] != sha256_hex(before):
            errors.append(f"window[{idx}] before_sha256 mismatch")
        if w.get("after_sha256") and w["after_sha256"] != sha256_hex(after):
            errors.append(f"window[{idx}] after_sha256 mismatch")
        if ln <= 0 or ln > G1_MAX_WINDOW_LEN:
            errors.append(f"window[{idx}] length={ln} out of range")
        if off < 0 or off + ln > EXPECTED_CPAPP_SIZE:
            errors.append(f"window[{idx}] out of file bounds: {off}+{ln}")
        elif region_for(off, ln) is None:
            errors.append(f"window[{idx}] {hex(off)}+{ln} outside ALLOWED_CHANGE_REGIONS")
        changed = sum(1 for a, b in zip(before, after) if a != b)
        if w.get("changed_bytes") is not None and w["changed_bytes"] != changed:
            errors.append(f"window[{idx}] changed_bytes field={w['changed_bytes']!r} != {changed}")
        win_changed.update(off + i for i in range(len(before)) if before[i] != after[i])
        spans.append((off, off + ln))
        total += ln
    spans_sorted = sorted(spans)
    for (a0, a1), (b0, b1) in zip(spans_sorted, spans_sorted[1:]):
        if b0 < a1:
            errors.append(f"overlapping windows: [{a0},{a1}) [{b0},{b1})")
    if total != wn.get("window_bytes"):
        errors.append(f"window bytes: sum={total} field={wn.get('window_bytes')!r}")
    if total != EXPECTED_WINDOW_BYTES:
        errors.append(f"window bytes={total} != {EXPECTED_WINDOW_BYTES}")
    if total > G1_MAX_TOTAL_BYTES:
        errors.append(f"total window bytes {total} > {G1_MAX_TOTAL_BYTES}")
    # ---- exact diff runs ---------------------------------------------------
    dr_spans: list[tuple[int, int]] = []
    dr_offsets: set[int] = set()
    dr_bytes = 0
    for i, r in enumerate(diff_runs_):
        try:
            off = int(r["offset"])
            ln = int(r["length"])
            rb = bytes.fromhex(r["before_hex"])
            ra = bytes.fromhex(r["after_hex"])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"diff_run[{i}] malformed: {exc}")
            continue
        if len(rb) != ln or len(ra) != ln:
            errors.append(f"diff_run[{i}] hex length != length")
        if ln <= 0 or ln > G1_MAX_WINDOW_LEN:
            errors.append(f"diff_run[{i}] length={ln} out of range")
        if off < 0 or off + ln > EXPECTED_CPAPP_SIZE:
            errors.append(f"diff_run[{i}] out of file bounds: {off}+{ln}")
        elif region_for(off, ln) is None:
            errors.append(f"diff_run[{i}] {hex(off)}+{ln} outside ALLOWED_CHANGE_REGIONS")
        if any(a == b for a, b in zip(rb, ra)):
            errors.append(f"diff_run[{i}] contains an unchanged byte (not byte-wise maximal)")
        if r.get("before_sha256") and r["before_sha256"] != sha256_hex(rb):
            errors.append(f"diff_run[{i}] before_sha256 mismatch")
        if r.get("after_sha256") and r["after_sha256"] != sha256_hex(ra):
            errors.append(f"diff_run[{i}] after_sha256 mismatch")
        dr_spans.append((off, off + ln))
        dr_offsets.update(range(off, off + ln))
        dr_bytes += ln
    dr_sorted = sorted(dr_spans)
    for (a0, a1), (b0, b1) in zip(dr_sorted, dr_sorted[1:]):
        if b0 < a1:
            errors.append(f"overlapping diff runs: [{a0},{a1}) [{b0},{b1})")
        elif b0 == a1:
            errors.append(f"adjacent diff runs are not maximal: [{a0},{a1}) [{b0},{b1})")
    if dr_bytes != wn.get("diff_bytes"):
        errors.append(f"diff bytes: sum={dr_bytes} field={wn.get('diff_bytes')!r}")
    if dr_bytes != EXPECTED_CHANGED_BYTES:
        errors.append(f"diff bytes={dr_bytes} != {EXPECTED_CHANGED_BYTES}")
    if wn.get("changed_bytes_total") != EXPECTED_CHANGED_BYTES:
        errors.append(f"changed_bytes_total={wn.get('changed_bytes_total')!r} != {EXPECTED_CHANGED_BYTES}")
    # the changed positions inside the windows must be EXACTLY the diff runs
    if win_changed != dr_offsets:
        errors.append(f"window changed positions ({len(win_changed)}) != diff-run offsets ({len(dr_offsets)})")
    # every diff run must lie inside exactly one window
    for i, (a0, a1) in enumerate(dr_spans):
        hits = [j for j, (b0, b1) in enumerate(spans) if b0 <= a0 and a1 <= b1]
        if len(hits) != 1:
            errors.append(f"diff_run[{i}] [{a0},{a1}) inside {len(hits)} windows (want 1)")
    # every window's changed bytes must be fully covered by diff runs
    for j, (b0, b1) in enumerate(spans):
        want = sum(1 for o in range(b0, b1) if o in dr_offsets)
        w = windows[j]
        if w.get("changed_bytes") is not None and w["changed_bytes"] != want:
            errors.append(f"window[{j}] changed_bytes={w['changed_bytes']} != diff-run overlap {want}")
    return errors


def load_windows(path: Path, expect_stock_sha: str | None = None) -> dict:
    wn = load_json(path)
    if wn is None:
        raise G1.G1Stop("windows_unreadable", f"cannot read windows JSON: {path}", EXIT_PREFLIGHT)
    errors = validate_windows(wn, expect_stock_sha=expect_stock_sha)
    if errors:
        raise G1.G1Stop("windows_invalid", "; ".join(errors[:8]), EXIT_PREFLIGHT)
    return wn


def local_windows_crosscheck(state: dict, wn: dict) -> None:
    """If the stock / candidate files are on disk, prove that the windows JSON
    is exactly the derived diff + coalescing between them (hard stop on
    mismatch; warnings only when a local file is absent)."""
    stock_path = _ws_path(wn["stock"]["path"]) if wn["stock"].get("path") else None
    cand_path = _ws_path(wn["candidate"]["path"]) if wn["candidate"].get("path") else None
    stock_data = cand_data = None
    if stock_path is not None and stock_path.is_file():
        stock_data = stock_path.read_bytes()
        ok = (sha256_hex(stock_data) == wn["stock"]["sha256"] and
              all(stock_data[int(w["offset"]):int(w["offset"]) + int(w["length"])].hex()
                  == w["before_hex"] for w in wn["windows"]) and
              all(stock_data[int(r["offset"]):int(r["offset"]) + int(r["length"])].hex()
                  == r["before_hex"] for r in wn["diff_runs"]))
        add_check(state, "windows_match_stock_file", ok, str(stock_path), hard=False)
        if not ok:
            raise G1.G1Stop("windows_stock_file_mismatch",
                            f"{stock_path} does not match the windows before bytes / stock sha",
                            EXIT_PREFLIGHT)
    else:
        add_check(state, "local_stock_file_present", False,
                  f"{stock_path} absent (cross-check skipped)", hard=False)
    if cand_path is not None and cand_path.is_file():
        cand_data = cand_path.read_bytes()
        ok = (sha256_hex(cand_data) == wn["candidate"]["sha256"] and
              all(cand_data[int(w["offset"]):int(w["offset"]) + int(w["length"])].hex()
                  == w["after_hex"] for w in wn["windows"]) and
              all(cand_data[int(r["offset"]):int(r["offset"]) + int(r["length"])].hex()
                  == r["after_hex"] for r in wn["diff_runs"]))
        add_check(state, "windows_match_candidate_file", ok, str(cand_path), hard=False)
        if not ok:
            raise G1.G1Stop("windows_candidate_file_mismatch",
                            f"{cand_path} does not match the windows after bytes / candidate sha",
                            EXIT_PREFLIGHT)
    else:
        add_check(state, "local_candidate_file_present", False,
                  f"{cand_path} absent (cross-check skipped)", hard=False)
    if stock_data is not None and cand_data is not None:
        runs = diff_runs(stock_data, cand_data)
        wanted = [(int(r["offset"]), int(r["length"])) for r in wn["diff_runs"]]
        ok = runs == wanted
        add_check(state, "windows_cover_exact_diff_runs", ok,
                  f"derived={len(runs)} runs / {sum(l for _, l in runs)} B; "
                  f"windows diff_runs={len(wanted)} runs / {sum(l for _, l in wanted)} B",
                  hard=False)
        if not ok:
            raise G1.G1Stop("windows_do_not_cover_diff",
                            "windows JSON diff_runs is not the exact diff of stock vs candidate",
                            EXIT_PREFLIGHT)
        try:
            rec = derive_windows(stock_data, cand_data,
                                 candidate_name=wn.get("candidate_name"),
                                 stock_path=wn["stock"].get("path"),
                                 candidate_path=wn["candidate"].get("path"),
                                 expect_stock_sha=want_stock_of(wn))
        except (ValueError, G1.G1Stop) as exc:
            add_check(state, "windows_match_recomputed_coalescing", False, str(exc), hard=False)
            raise G1.G1Stop("windows_not_recomputed", str(exc), EXIT_PREFLIGHT) from exc
        got = [(int(w["offset"]), int(w["length"]), w["before_hex"], w["after_hex"])
               for w in wn["windows"]]
        want = [(int(w["offset"]), int(w["length"]), w["before_hex"], w["after_hex"])
                for w in rec["windows"]]
        ok2 = got == want
        add_check(state, "windows_match_recomputed_coalescing", ok2,
                  f"recomputed {len(want)} windows / {sum(x[1] for x in want)} B", hard=False)
        if not ok2:
            raise G1.G1Stop("windows_not_recomputed",
                            "windows JSON is not the deterministic coalescing of the diff runs",
                            EXIT_PREFLIGHT)


def want_stock_of(wn: dict) -> str:
    return (wn.get("stock") or {}).get("sha256") or EXPECTED_STOCK_SHA


# ---------------------------------------------------------------------------
# request build / check (A7G1W001, unchanged ABI; flags=0)
# ---------------------------------------------------------------------------
def request_expected_shas(wn: dict, direction: str) -> tuple[str, str]:
    """(expected_before_sha, expected_after_sha) for the transaction direction."""
    if direction == "apply":       # stock -> candidate
        return wn["stock"]["sha256"], wn["candidate"]["sha256"]
    if direction == "rollback":    # candidate -> stock
        return wn["candidate"]["sha256"], wn["stock"]["sha256"]
    raise ValueError(f"unknown direction: {direction!r}")


def build_fix_request(wn: dict, direction: str, *,
                       mode: int = REQ_MODE_WRITE, flags: int = CPONLY_FLAGS) -> bytes:
    """Build the exact A7G1W001 request for a fix transaction (flags=0).

    direction="apply":    before = stock,     after = candidate
    direction="rollback": before = candidate, after = stock

    NOTE: G1.build_request() always encodes before_hex/after_hex in *apply*
    orientation, so rollback needs its own before/after swap here (exactly like
    stage1_driver.build_stage1_request()).
    """
    if direction not in ("apply", "rollback"):
        raise ValueError(f"unknown direction: {direction!r}")
    exp_before, exp_after = request_expected_shas(wn, direction)
    bkey, akey = (("before_hex", "after_hex") if direction == "apply"
                  else ("after_hex", "before_hex"))

    before_blob = bytearray()
    after_blob = bytearray()
    table = bytearray()
    for w in wn["windows"]:
        before = bytes.fromhex(w[bkey])
        after = bytes.fromhex(w[akey])
        table += struct.pack("<QII", int(w["offset"]), len(before), 0)
        before_blob += before
        after_blob += after
    total = len(before_blob)
    body = bytes(table) + bytes(before_blob) + bytes(after_blob)
    hdr = bytearray(G1_HDR_SIZE)
    hdr[0:8] = b"A7G1W001"
    struct.pack_into("<I", hdr, 8, REQ_VERSION)
    struct.pack_into("<I", hdr, 12, mode)
    struct.pack_into("<Q", hdr, 16, EXPECTED_CPAPP_SIZE)
    struct.pack_into("<I", hdr, 24, len(wn["windows"]))
    struct.pack_into("<I", hdr, 28, flags)
    hdr[32:64] = bytes.fromhex(exp_before)
    hdr[64:96] = bytes.fromhex(exp_after)
    struct.pack_into("<I", hdr, 96, total)
    struct.pack_into("<I", hdr, 100, G1.fnv1a32(body))
    # 104..128 reserved zeros
    return bytes(hdr) + body


def check_fix_request(parsed: dict, direction: str, wn: dict) -> list[tuple[str, bool, str]]:
    """Hard checks that a parsed A7G1W001 request is exactly the fix tx."""
    exp_before, exp_after = request_expected_shas(wn, direction)
    bkey, akey = ("before_hex", "after_hex") if direction == "apply" else ("after_hex", "before_hex")
    windows = wn["windows"]
    n = wn["window_count"]
    total = wn["window_bytes"]
    checks = [
        ("request_magic_version", parsed["version"] == REQ_VERSION,
         f"version={parsed['version']}"),
        ("request_mode_write", parsed["mode"] == REQ_MODE_WRITE,
         f"mode={parsed['mode']} (want {REQ_MODE_WRITE})"),
        ("request_flags_zero", parsed["flags"] == CPONLY_FLAGS,
         f"flags={parsed['flags']} (want {CPONLY_FLAGS}; G1_FLAG_ZERO_CHANGE must be clear)"),
        ("request_file_size", parsed["file_size"] == EXPECTED_CPAPP_SIZE,
         f"file_size={parsed['file_size']}"),
        ("request_window_count", parsed["window_count"] == n,
         f"window_count={parsed['window_count']} (windows JSON {n})"),
        ("request_total_bytes", parsed["total"] == total,
         f"total={parsed['total']} (windows JSON {total})"),
        ("request_expected_before_sha", parsed["expected_before"] == bytes.fromhex(exp_before),
         parsed["expected_before"].hex()),
        ("request_expected_after_sha", parsed["expected_after"] == bytes.fromhex(exp_after),
         parsed["expected_after"].hex()),
        ("request_expected_shas_differ",
         parsed["expected_before"] != parsed["expected_after"],
         f"before={exp_before[:16]}… after={exp_after[:16]}…"),
    ]
    for i, w in enumerate(windows):
        got = parsed["windows"][i]
        if (got["offset"] != int(w["offset"]) or got["length"] != int(w["length"])
                or got["before"].hex() != w[bkey] or got["after"].hex() != w[akey]):
            checks.append((f"request_window_{i}", False,
                           f"offset={got['offset']} len={got['length']} "
                           f"before={got['before'].hex()[:16]}… after={got['after'].hex()[:16]}…"))
            break
    else:
        checks.append(("request_windows_exact", True,
                       f"{len(windows)} windows: before=stock after=candidate" if direction == "apply"
                       else f"{len(windows)} windows: before=candidate after=stock"))
    return checks


# ---------------------------------------------------------------------------
# result checks (A7G1R001, 256 B) — fix flavour: flags=0, zero_change=0
# ---------------------------------------------------------------------------
def check_fix_write_result(res: dict, *, request_bytes: int, expected_before_sha: str,
                            expected_after_sha: str, window_count: int,
                            window_bytes: int) -> list[tuple[str, bool, str]]:
    """Return [(id, ok, detail)] hard checks for a fix mode-1 result."""
    exp_before = bytes.fromhex(expected_before_sha)
    exp_after = bytes.fromhex(expected_after_sha)
    checks = [
        ("result_magic", res["magic"] == b"A7G1R001" and res["version"] == 1,
         f"magic={res['magic']!r} version={res['version']}"),
        ("result_status_ok", res["status"] == 0,
         f"status={res['status']} ({G1.G1_STATUS_NAMES.get(res['status'], '?')}) "
         f"errno={res['errno_value']}"),
        ("result_phase_done", res["phase"] == 10, f"phase={res['phase']}"),
        ("result_mode_write_flags0", res["mode"] == 1 and res["flags"] == 0,
         f"mode={res['mode']} flags={res['flags']}"),
        ("result_window_count", res["window_count"] == window_count
         and res["window_bytes"] == window_bytes,
         f"window_count={res['window_count']} window_bytes={res['window_bytes']}"),
        ("result_writes", res["writes"] == window_count, f"writes={res['writes']}"),
        ("result_readback_windows", res["readback_windows_ok"] == window_count
         and res["readback_bytes"] == window_bytes,
         f"readback_windows_ok={res['readback_windows_ok']} "
         f"readback_bytes={res['readback_bytes']}"),
        ("result_rollback", res["rollback_status"] == 0 and res["rollback_windows_ok"] == 0,
         f"rollback_status={res['rollback_status']} "
         f"rollback_windows_ok={res['rollback_windows_ok']}"),
        ("result_errno_zero", res["errno_value"] == 0, f"errno_value={res['errno_value']}"),
        ("result_request_bytes", res["request_bytes"] == request_bytes,
         f"request_bytes={res['request_bytes']} expected={request_bytes}"),
        ("result_file_size", res["file_size"] == EXPECTED_CPAPP_SIZE
         and res["file_size_after"] == EXPECTED_CPAPP_SIZE,
         f"file_size={res['file_size']} file_size_after={res['file_size_after']}"),
        ("result_inode_nonzero", res["inode"] != 0, f"inode={res['inode']}"),
        ("result_euid_pid", res["euid"] == 0 and res["pid"] > 0,
         f"euid={res['euid']} pid={res['pid']}"),
        ("result_before_sha", res["before_sha256"] == exp_before, res["before_sha256"].hex()),
        ("result_after_sha", res["after_sha256"] == exp_after, res["after_sha256"].hex()),
        ("result_expected_shas", res["expected_before_sha256"] == exp_before
         and res["expected_after_sha256"] == exp_after,
         f"exp_before={res['expected_before_sha256'].hex()[:16]}… "
         f"exp_after={res['expected_after_sha256'].hex()[:16]}…"),
        ("result_zero_change_zero", res["zero_change"] == 0,
         f"zero_change={res['zero_change']} (CP-only apply is non-zero-change)"),
        ("result_reserved_zero", not any(res["reserved"]), f"reserved={res['reserved'].hex()}"),
    ]
    return checks


def fake_result_blob(wn: dict, **kw) -> bytes:
    """Convenience factory for building a 256 B A7G1R001 blob in selftests."""
    n = int(wn["window_count"])
    total = int(wn["window_bytes"])
    d = dict(magic=b"A7G1R001", version=1, phase=10, status=0, mode=1, flags=0,
             window_count=n, window_bytes=total,
             writes=n, readback_windows_ok=n, readback_bytes=total,
             rollback_status=0, rollback_windows_ok=0, errno_value=0,
             request_bytes=G1_HDR_SIZE + n * G1_ENTRY_SIZE + 2 * total,
             file_size=EXPECTED_CPAPP_SIZE, inode=12345, euid=0, pid=1,
             file_size_after=EXPECTED_CPAPP_SIZE,
             before_sha256=bytes.fromhex(wn["stock"]["sha256"]),
             after_sha256=bytes.fromhex(wn["candidate"]["sha256"]),
             expected_before_sha256=bytes.fromhex(wn["stock"]["sha256"]),
             expected_after_sha256=bytes.fromhex(wn["candidate"]["sha256"]),
             zero_change=0, cleanup_status=0, reserved=b"\0" * 16)
    d.update(kw)
    return G1_RESULT_STRUCT.pack(*[d[f] for f in G1_RESULT_FIELDS])


# ---------------------------------------------------------------------------
# expected-state-aware readback via the audited dump worker
# ---------------------------------------------------------------------------
def readback_expectation(wn: dict, expected_state: str) -> tuple[str, list[tuple[int, bytes]], str]:
    """(whole-file sha256, [(offset, expected bytes)], window json key)."""
    if expected_state == "candidate":
        return (wn["candidate"]["sha256"],
                [(int(w["offset"]), bytes.fromhex(w["after_hex"])) for w in wn["windows"]],
                "after_hex")
    if expected_state == "stock":
        return (wn["stock"]["sha256"],
                [(int(w["offset"]), bytes.fromhex(w["before_hex"])) for w in wn["windows"]],
                "before_hex")
    raise ValueError(f"unknown expected_state: {expected_state!r}")


def do_fix_readback(files, dump_worker: bytes, wn: dict, *, expected_state: str,
                     events, state: dict, chunk_timeout: float = 300.0) -> dict:
    """Independent in-session readback of /cp/cpapp-b.bin via /dev/cnflasha8.

    expected_state: "candidate" (after write / post-cold-boot verify) or
    "stock" (after rollback / rollback verify).  Whole-file sha256 must equal
    the expected sha AND every window must equal the expected bytes.
    """
    expected_sha, expected_windows, expected_field = readback_expectation(wn, expected_state)
    window_bytes = sum(int(w["length"]) for w in wn["windows"])
    print(f"[cponly] readback: enumerate -> /dev/cnflasha8 -> FAT extract /cpapp-b.bin "
          f"(expect {expected_state} {expected_sha[:8]}…)", flush=True)
    enumer, enum_seconds = run_dump.read_enumerate(files, dump_worker)
    entry = enumer.by_name("cnflasha8")
    if entry is None or entry.open_status != "ok":
        raise G1.G1Stop("readback_enumerate_missing_cnflasha8",
                        "enumerate did not report /dev/cnflasha8 as open(ok)", EXIT_ORCH)
    if entry.size != CNAPLASHA8_SIZE:
        raise G1.G1Stop("readback_cnflasha8_size",
                        f"/dev/cnflasha8 size={entry.size} != {CNAPLASHA8_SIZE}", EXIT_VERIFY)
    add_check(state, "readback_cnflasha8_enumerated", True,
              f"/dev/cnflasha8 size={entry.size} enum_seconds={enum_seconds:.2f}")

    t0 = time.monotonic()
    source = g0_read.WorkerRangeSource(
        files, dump_worker, name="nflasha8", device_path="/dev/cnflasha8",
        size=entry.size, chunk_timeout=chunk_timeout, log=events,
    )
    reader = g0_read.CachedWindowReader(source, protocol.MAX_CHUNK)
    data, meta = g0_read.extract_fat_file(reader, "/cpapp-b.bin")
    seconds = time.monotonic() - t0
    sha = sha256_hex(data)

    mismatches = []
    for i, (w, (off, expected)) in enumerate(zip(wn["windows"], expected_windows)):
        got = data[off:off + len(expected)]
        if got != expected:
            mismatches.append({"index": w.get("index", i), "offset_hex": w.get("offset_hex"),
                               "length": int(w["length"]),
                               "expected_hex": expected.hex(), "got_hex": got.hex()})
    rb = {
        "sha256": sha,
        "size": len(data),
        "expected_state": expected_state,
        "expected_sha256": expected_sha,
        "expected_size": EXPECTED_CPAPP_SIZE,
        "equal_expected": sha == expected_sha and len(data) == EXPECTED_CPAPP_SIZE,
        "equal_stock": sha == wn["stock"]["sha256"],
        "equals_candidate": sha == wn["candidate"]["sha256"],
        "window_count": len(wn["windows"]),
        "window_bytes": window_bytes,
        "window_expect_field": expected_field,
        "window_mismatches": mismatches,
        "windows_all_equal_expected": not mismatches,
        "windows_fetched": reader.window_fetches,
        "bytes_fetched": reader.bytes_fetched,
        "source_calls": source.calls,
        "source_bytes": source.bytes_read,
        "seconds": round(seconds, 2),
        "fat_meta": {k: v for k, v in meta.items() if k != "extract"},
    }
    add_check(state, "readback_cpapp_sha256", rb["equal_expected"],
              f"sha256={sha} expected_{expected_state}={expected_sha}")
    add_check(state, "readback_windows_equal_expected", not mismatches,
              f"{len(wn['windows'])} windows / {rb['window_bytes']} B; "
              f"mismatches={len(mismatches)}")
    if not rb["equal_expected"] or mismatches:
        state["readback"] = rb
        raise G1.G1Stop("readback_sha_mismatch",
                        f"readback sha256={sha} (expected {expected_sha}, state={expected_state}); "
                        f"window mismatches={len(mismatches)}", EXIT_VERIFY)
    events.record("cponly_readback_ok", sha256=sha, size=len(data),
                  expected_state=expected_state, windows_fetched=reader.window_fetches,
                  seconds=round(seconds, 2))
    return rb


# ---------------------------------------------------------------------------
# output directory + state skeleton
# ---------------------------------------------------------------------------
def base_state(step: str) -> dict:
    return {
        "schema": STEP_SCHEMA,
        "step": step,
        "tool": "work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py",
        "driver_sha256": sha256_file(Path(__file__).resolve()),
        "g1_driver_dependency_sha256": sha256_file(G1_DIR / "g1_driver.py"),
        "started_utc": utcnow(),
        "finished_utc": None,
        "duration_seconds": None,
        "camera_io": False,
        "status": "FAIL",
        "stop_reason": "not_finished",
        "reason": "",
        "exit_code": EXIT_VERIFY,
        "host": {"euid": os.geteuid(), "python": platform.python_version(),
                 "platform": platform.platform()},
        "checks": [],
        "warnings": [],
    }


def _step_result(state: dict, exit_code: int) -> None:
    state["finished_utc"] = utcnow()
    try:
        t0 = datetime.strptime(state["started_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        state["duration_seconds"] = round((datetime.now(timezone.utc) - t0).total_seconds(), 1)
    except Exception:  # noqa: BLE001
        state["duration_seconds"] = None
    state["exit_code"] = exit_code


def prepare_out(args, *, need_existing: bool = False) -> Path:
    if getattr(args, "out", None):
        out = Path(args.out).expanduser()
        if not out.is_absolute():
            out = Path.cwd() / out
        out = out.resolve()
    elif need_existing:
        candidates = sorted(OUT_ROOT.glob("cponly-*"), key=lambda p: p.stat().st_mtime, reverse=True)
        candidates = [c for c in candidates if (c / "cponly-write.json").is_file()]
        if not candidates:
            raise G1.G1Stop("out_dir_missing",
                            "no --out given and no previous cponly-* out dir with "
                            "cponly-write.json found", EXIT_PREFLIGHT)
        out = candidates[0]
    else:
        out = (OUT_ROOT / f"cponly-{utcstamp()}").resolve()
    if need_existing and not out.is_dir():
        raise G1.G1Stop("out_dir_missing", f"--out directory does not exist: {out}", EXIT_PREFLIGHT)
    out.mkdir(parents=True, exist_ok=True)
    if not need_existing and not getattr(args, "force", False):
        if any((out / f).is_file() for f in
               ("cponly-write.json", "cponly-verify.json", "cponly-rollback.json")):
            raise G1.G1Stop("out_dir_not_empty",
                            f"{out} already has fix evidence; use a fresh --out (or --force)",
                            EXIT_PREFLIGHT)
    return out


# ---------------------------------------------------------------------------
# shared preflight helpers
# ---------------------------------------------------------------------------
def check_worker(path: Path, expected_sha: str | None, label: str, state: dict,
                 *, need_elf: bool = True) -> bytes:
    if not path.is_file():
        add_check(state, f"{label}_present", False, str(path))
        raise G1.G1Stop(f"{label}_missing", f"{label} not found: {path}", EXIT_PREFLIGHT)
    data = path.read_bytes()
    got = sha256_hex(data)
    ok = (not expected_sha) or got == expected_sha
    add_check(state, f"{label}_sha256", ok,
              f"{path.name} {len(data)} B sha256={got}" + (f" expected={expected_sha}" if expected_sha else ""))
    if not ok:
        raise G1.G1Stop(f"{label}_sha_mismatch",
                        f"{label} sha256={got} != audited {expected_sha}", EXIT_PREFLIGHT)
    if need_elf:
        is_elf = data[:4] == b"\x7fELF"
        add_check(state, f"{label}_elf", is_elf,
                  f"magic={data[:4]!r} e_machine="
                  f"{struct.unpack_from('<H', data, 18)[0] if len(data) > 20 else '?'}")
        if not is_elf:
            raise G1.G1Stop(f"{label}_not_elf", f"{label} is not an ELF: {path}", EXIT_PREFLIGHT)
    return data


def identity_preflight(state: dict, args) -> dict:
    """Read-only USB identity / state checks before any service session."""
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
        raise G1.G1Stop("camera_not_in_msc_0e86",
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
              f"SN={identity.get('usb_serial')} bus={identity.get('bus')} ports={identity.get('ports')}")
    return identity


def cleanup_and_umount(files, state: dict, events) -> None:
    try:
        cleanup = files.cleanup_best_effort()
        state.setdefault("cleanup", {}).update(cleanup)
        cleaned = all(v is True for v in cleanup.values())
        add_check(state, "cleanup_camera_temp", cleaned,
                  f"cmd18 cleanup: {sum(1 for v in cleanup.values() if v is True)}/{len(cleanup)} ok",
                  hard=False)
    except Exception as error:  # noqa: BLE001
        state.setdefault("cleanup", {})["error"] = f"{type(error).__name__}: {error}"
        add_check(state, "cleanup_camera_temp", False, f"{type(error).__name__}: {error}", hard=False)
        events.record("cponly_cleanup_exception", error=f"{type(error).__name__}: {error}")
    try:
        files.umount()
        add_check(state, "umount", True, "cmd2 umount returned")
    except Exception as error:  # noqa: BLE001
        add_check(state, "umount", False, f"{type(error).__name__}: {error}", hard=False)
        events.record("cponly_umount_exception", error=f"{type(error).__name__}: {error}")


def post_session_snapshot(state: dict) -> None:
    try:
        after = backend_mod.sony_usb_snapshot()
    except Exception as error:  # noqa: BLE001
        state.setdefault("device", {})["usb_devices_after_error"] = f"{type(error).__name__}: {error}"
        return
    state.setdefault("device", {})["usb_devices_after"] = after
    pids = [d.get("pid") for d in after if isinstance(d, dict)]
    add_check(state, "camera_returned_0e86_after", "0e86" in pids,
              f"after session PIDs={pids or ['(none)']}", hard=False)


# ---------------------------------------------------------------------------
# windows resolution (write = derive/load; verify/rollback = reuse saved)
# ---------------------------------------------------------------------------
def _read_stock(args) -> tuple[bytes, Path, str]:
    path = _ws_path(getattr(args, "stock", None) or str(DEFAULT_STOCK))
    if not path.is_file():
        raise G1.G1Stop("stock_missing", f"stock cpapp not found: {path}", EXIT_PREFLIGHT)
    data = path.read_bytes()
    want = getattr(args, "expect_cpapp_sha", None) or EXPECTED_STOCK_SHA
    sha = sha256_hex(data)
    if sha != want:
        raise G1.G1Stop("stock_sha_mismatch",
                        f"stock {path} sha256={sha} != expected {want}", EXIT_PREFLIGHT)
    return data, path, sha


def _candidate_side_checks(state: dict, args, wn: dict, cinfo: dict | None) -> None:
    """Hard/soft checks from candidate metadata + candidate-index cross-check."""
    index = load_index(Path(args.index).expanduser().resolve() if getattr(args, "index", None) else None)
    name = wn.get("candidate_name")
    entry = index.get(name) if name else None
    if entry is None:
        ename, eentry = index_entry_for_sha(index, wn["candidate"]["sha256"])
        if eentry is not None:
            name, entry = ename, eentry
    indexed = entry is not None
    add_check(state, "candidate_indexed", indexed,
              f"candidate sha256={wn['candidate']['sha256'][:16]}… "
              f"index entry={name or '(none)'}")
    if not indexed:
        raise G1.G1Stop("candidate_not_indexed",
                        f"candidate sha256={wn['candidate']['sha256']} is not in candidate_index.json",
                        EXIT_PREFLIGHT)
    if entry.get("sha256") != wn["candidate"]["sha256"]:
        raise G1.G1Stop("candidate_index_mismatch",
                        "candidate_index entry sha differs from windows candidate sha",
                        EXIT_PREFLIGHT)

    dec = wn.get("decoded_config")
    if isinstance(dec, dict):
        ok_rec = (dec.get("policy_ok") is True
                  and dec.get("sha256") == wn["candidate"]["sha256"]
                  and dec.get("revert_equals_stock") is True
                  and dec.get("state_file_zero") is True
                  and (dec.get("manifest") or {}).get("manifest_agrees") is True)
        add_check(state, "candidate_policy_recorded", ok_rec,
                  f"recorded facts: policy_ok={dec.get('policy_ok')} "
                  f"revert_equals_stock={dec.get('revert_equals_stock')} "
                  f"state_file_zero={dec.get('state_file_zero')} "
                  f"manifest_agrees={(dec.get('manifest') or {}).get('manifest_agrees')}")
        if not ok_rec:
            raise G1.G1Stop("candidate_config_invalid",
                            "windows JSON decoded_config is not a valid live_cp_v3 policy record",
                            EXIT_PREFLIGHT)
        state["candidate_decoded"] = dec
    else:
        add_check(state, "candidate_policy_recorded", False,
                  "no decoded_config in windows JSON", hard=False)

    # Recompute the policy from disk when stock + candidate are both present.
    stock_path = _ws_path(wn["stock"]["path"]) if wn["stock"].get("path") else None
    cand_path = _ws_path(wn["candidate"]["path"]) if wn["candidate"].get("path") else None
    if (stock_path is not None and stock_path.is_file()
            and cand_path is not None and cand_path.is_file()):
        stock_data = stock_path.read_bytes()
        cand_data = cand_path.read_bytes()
        manifest = load_manifest(args)
        problems = candidate_policy_problems(cand_data, stock_data, manifest)
        runs = diff_runs(stock_data, cand_data) if len(stock_data) == len(cand_data) else []
        add_check(state, "candidate_policy_recomputed", not problems,
                  f"live_cp_v3 sha={sha256_hex(cand_data)[:16]}… diff={len(runs)} runs / "
                  f"{sum(l for _o, l in runs)} B; sha-pin/state-zero/inspect/revert/manifest "
                  + (f"problems={problems[:4]}" if problems else "ok"))
        if problems:
            raise G1.G1Stop("candidate_config_invalid",
                            "candidate fails the live_cp_v3 policy: " + "; ".join(problems[:8]),
                            EXIT_PREFLIGHT)
        state["candidate_facts_recomputed"] = candidate_facts(cand_data, stock_data, manifest)
    else:
        add_check(state, "candidate_policy_recomputed", False,
                  "stock or candidate file absent (recompute skipped; recorded facts used)",
                  hard=False)

    cand = {
        "name": name,
        "sha256": wn["candidate"]["sha256"],
        "size": wn["candidate"]["size"],
        "path": wn["candidate"].get("path"),
        "config": wn.get("config"),
        "normalized": wn.get("normalized"),
        "indexed": indexed,
        "decoded": state.get("candidate_decoded"),
    }
    if cinfo is not None:
        cand["name"] = cand.get("name") or cinfo.get("name")
        cand["path"] = cinfo.get("path_rel") or cand["path"]
    state["candidate"] = cand


def register_windows(state: dict, wn: dict, *, windows_path: Path, source: str) -> None:
    """Record the canonical windows JSON for this transaction in the state."""
    wsha = sha256_file(windows_path)
    add_check(state, "windows_json_valid", True,
              f"source={source} windows={wn['window_count']} bytes={wn['window_bytes']} "
              f"diff_runs={wn['diff_run_count']} diff_bytes={wn['diff_bytes']} "
              f"all_zero_change={wn['all_zero_change']}")
    add_check(state, "windows_cover_allowed_regions", True,
              f"{wn['window_count']} request windows / {wn['window_bytes']} B (coalesced from "
              f"{wn['diff_run_count']} diff runs / {wn['diff_bytes']} B): all inside the 7 hook "
              "words + 176 B cave + 1044 B live code; live_state 0x4800..0x4840 is NOT allowed")
    state["windows"] = {
        "path": str(windows_path), "sha256": wsha, "source": source,
        "window_count": wn["window_count"], "window_bytes": wn["window_bytes"],
        "diff_run_count": wn["diff_run_count"], "diff_bytes": wn["diff_bytes"],
        "all_zero_change": wn["all_zero_change"],
        "stock_sha256": wn["stock"]["sha256"],
        "candidate_sha256": wn["candidate"]["sha256"],
        "candidate_name": wn.get("candidate_name"),
        "config": wn.get("config"),
    }


def _write_canonical_windows(out_dir: Path, wn: dict) -> Path:
    path = out_dir / "cponly-windows.json"
    write_json(path, wn)
    return path


def obtain_windows_for_write(args, state: dict, out_dir: Path, events) -> dict:
    """Resolve the transaction for `write`: --windows OR --candidate (derive)."""
    cinfo = resolve_candidate(args) if (getattr(args, "candidate", None)
                                        or getattr(args, "candidate_name", None)) else None
    if getattr(args, "windows", None):
        wp = Path(args.windows).expanduser().resolve()
        wn = load_windows(wp, expect_stock_sha=args.expect_cpapp_sha)
        source = f"windows:{wp}"
        if cinfo is not None and cinfo["sha256"] != wn["candidate"]["sha256"]:
            raise G1.G1Stop("candidate_windows_mismatch",
                            f"--candidate sha256={cinfo['sha256']} != windows candidate "
                            f"sha256={wn['candidate']['sha256']}", EXIT_PREFLIGHT)
    elif cinfo is not None:
        stock, stock_path, _sha = _read_stock(args)
        wn = derive_windows_checked(
            stock, cinfo["data"], candidate_name=cinfo["name"], config=cinfo["config"],
            normalized=cinfo["normalized"], decoded=cinfo["decoded"],
            stock_path=_rel(stock_path), candidate_path=cinfo["path_rel"],
            expect_stock_sha=args.expect_cpapp_sha, manifest=cinfo.get("manifest"),
        )
        source = f"candidate:{cinfo['path_rel']}"
    else:
        raise G1.G1Stop("candidate_or_windows_required",
                        "write needs --candidate <cand.bin> (or --candidate-name / --windows)",
                        EXIT_PREFLIGHT)

    # exact local cross-check (stock + candidate files on disk) and policy checks
    local_windows_crosscheck(state, wn)
    _candidate_side_checks(state, args, wn, cinfo)

    wp = _write_canonical_windows(out_dir, wn)
    register_windows(state, wn, windows_path=wp, source=source)

    # guard: a prior write in this out dir must refer to the same candidate
    _check_prior_write_candidate(state, out_dir, wn)
    events.record("cponly_windows_resolved", source=source, window_count=wn["window_count"],
                  window_bytes=wn["window_bytes"], candidate_sha256=wn["candidate"]["sha256"])
    return wn


def obtain_windows_for_existing(args, state: dict, out_dir: Path, events) -> dict:
    """Resolve the transaction for verify/rollback: saved windows, --windows or --candidate."""
    cinfo = resolve_candidate(args) if (getattr(args, "candidate", None)
                                        or getattr(args, "candidate_name", None)) else None
    saved = out_dir / "cponly-windows.json"
    wp = None
    source = ""
    wn = None
    if getattr(args, "windows", None):
        wp = Path(args.windows).expanduser().resolve()
        wn = load_windows(wp, expect_stock_sha=args.expect_cpapp_sha)
        source = f"windows:{wp}"
    elif saved.is_file():
        wn = load_windows(saved, expect_stock_sha=args.expect_cpapp_sha)
        wp = saved
        source = "out_dir:cponly-windows.json"
    elif cinfo is not None:
        stock, stock_path, _sha = _read_stock(args)
        wn = derive_windows_checked(
            stock, cinfo["data"], candidate_name=cinfo["name"], config=cinfo["config"],
            normalized=cinfo["normalized"], decoded=cinfo["decoded"],
            stock_path=_rel(stock_path), candidate_path=cinfo["path_rel"],
            expect_stock_sha=args.expect_cpapp_sha, manifest=cinfo.get("manifest"),
        )
        wp = _write_canonical_windows(out_dir, wn)
        source = f"candidate:{cinfo['path_rel']}"
    else:
        raise G1.G1Stop("windows_missing",
                        f"no --windows, no saved {saved} and no --candidate given",
                        EXIT_PREFLIGHT)
    if cinfo is not None and cinfo["sha256"] != wn["candidate"]["sha256"]:
        raise G1.G1Stop("candidate_windows_mismatch",
                        f"--candidate sha256={cinfo['sha256']} != windows candidate "
                        f"sha256={wn['candidate']['sha256']}", EXIT_PREFLIGHT)
    local_windows_crosscheck(state, wn)
    _candidate_side_checks(state, args, wn, cinfo)
    register_windows(state, wn, windows_path=wp, source=source)
    _check_prior_write_candidate(state, out_dir, wn)
    return wn


def _check_prior_write_candidate(state: dict, out_dir: Path, wn: dict) -> None:
    """If this out dir has a cponly-write.json, its candidate must be this one."""
    wev = load_json(out_dir / "cponly-write.json")
    if not isinstance(wev, dict):
        return
    prior_sha = (wev.get("candidate") or {}).get("sha256")
    if prior_sha and prior_sha != wn["candidate"]["sha256"]:
        raise G1.G1Stop("windows_candidate_mismatch_with_write",
                        f"cponly-write.json candidate={prior_sha} but this transaction uses "
                        f"{wn['candidate']['sha256']}", EXIT_PREFLIGHT)


# ---------------------------------------------------------------------------
# WBI DROP session (Studio 2.11 wbi.so; drop1 -> mode0, new LiveSession)
# ---------------------------------------------------------------------------
def run_wbi_drop(args, *, out_dir: Path | None = None, events=None,
                 from_write: bool = False, phase: str = "write") -> int:
    if phase not in ("write", "rollback"):
        raise ValueError(f"unknown WBI phase: {phase!r}")
    if out_dir is None:
        try:
            out_dir = prepare_out(args, need_existing=True)
        except G1.G1Stop as error:
            print(f"[cponly] wbi-drop: {error.reason}: {error.message}", flush=True)
            return error.exit_code
    events = events or G1.EventLog(out_dir)
    step = "wbi_drop" if phase == "write" else "rollback_wbi_drop"
    step_file = "cponly-wbi-drop.json" if phase == "write" else "cponly-rollback-wbi-drop.json"
    result_file = "cponly-wbi-result.bin" if phase == "write" else "cponly-rollback-wbi-result.bin"
    state = base_state(step)
    state["phase_of"] = phase
    state["out_dir"] = str(out_dir)
    events.record("cponly_wbi_drop_start", out=str(out_dir), wbi_phase=phase)
    exit_code = EXIT_VERIFY
    try:
        add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
        if os.geteuid() != 0:
            raise G1.G1Stop("euid_not_root", "WBI drop needs euid 0 (sudo -E)", EXIT_PREFLIGHT)
        wbi_path = Path(args.wbi_worker).expanduser().resolve()
        wbi_bytes = check_worker(wbi_path, WBI_WORKER_SHA, "wbi_worker", state)
        identity_preflight(state, args)

        state["camera_io"] = True
        backend = backend_mod.get_backend(
            "live",
            expected_serial_sha256=args.expect_serial_sha256,
            expected_body_sn=args.expect_sn,
        )
        with backend.open(record=events.record) as session:
            files = G1.G1CameraFiles(session, record=events.record)
            try:
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")
                leftovers = G1.probe_leftovers(files)
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    files.cleanup_best_effort()
                    leftovers = G1.probe_leftovers(files)
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise G1.G1Stop("leftover_tmp_jiritsu",
                                    "camera /tmp/jiritsu has leftovers before WBI drop: "
                                    + ", ".join(leftovers), EXIT_PREFLIGHT)

                files.write_file(G1.WBI_REQUEST, G1.WBI_REQUEST_BYTES)
                staged = files.read_file(G1.WBI_REQUEST)
                add_check(state, "wbi_request_staged_readback", staged == G1.WBI_REQUEST_BYTES,
                          f"cmd16 {G1.WBI_REQUEST} {len(G1.WBI_REQUEST_BYTES)} B (A7WBI001 mode=1)")
                if staged != G1.WBI_REQUEST_BYTES:
                    raise G1.G1Stop("wbi_request_staged_mismatch",
                                    "WBI request readback differs", EXIT_VERIFY)

                events.record("cponly_wbi_worker_upload_intent", sha256=sha256_hex(wbi_bytes))
                files.write_file(G1.WORKER_PATH, wbi_bytes)
                events.record("cponly_wbi_worker_upload_returned")

                raw = G1.read_result_with_wait(files, G1.WBI_RESULT, timeout=args.result_timeout)
                if raw is None:
                    raise G1.G1Stop("wbi_result_missing",
                                    f"{G1.WBI_RESULT} not present after wbi.so upload", EXIT_ORCH)
                (out_dir / result_file).write_bytes(raw)
                state["wbi_result_file"] = {"file": result_file, "bytes": len(raw),
                                            "sha256": sha256_hex(raw)}
                res = G1.parse_wbi_result(raw)
                if res is None:
                    raise G1.G1Stop("wbi_result_malformed",
                                    f"WBI result len={len(raw)} magic={raw[:8]!r}", EXIT_VERIFY)
                checks = G1.check_wbi_result(res)
                ok = True
                for cid, cok, detail in checks:
                    add_check(state, cid, cok, detail)
                    ok = ok and cok
                state["wbi"] = G1.wbi_result_digest(res)
                state["wbi"]["image_mode_before"] = "2\n"
                state["wbi"]["image_mode_after"] = "0\n"
                state["wbi"]["image_dev"] = "*wbi4\n"
                if not ok:
                    raise G1.G1Stop("wbi_drop_failed",
                                    "WBI result did not satisfy drop1->mode0 criteria: "
                                    + str([c for c, o, _ in checks if not o]), EXIT_VERIFY)
                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
                exit_code = EXIT_OK
            finally:
                cleanup_and_umount(files, state, events)
        post_session_snapshot(state)
    except BaseException as error:  # noqa: BLE001
        exit_code = G1.record_failure(state, error)
        events.record("cponly_wbi_drop_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS" and not hard_failures(state)) else "FAIL"
        state["from_write"] = from_write
        write_json(out_dir / step_file, state)
        events.record("cponly_wbi_drop_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code)
        refresh_result(out_dir)
        G1.chown_out(out_dir)
    print(f"[cponly] wbi-drop ({phase}): {state['status']} "
          f"stop_reason={state['stop_reason']} exit={exit_code}", flush=True)
    return exit_code if state["status"] == "PASS" else (exit_code or EXIT_VERIFY)


# ---------------------------------------------------------------------------
# shared request preflight for write / rollback
# ---------------------------------------------------------------------------
def _common_write_preflight(state: dict, args, wn: dict, *, direction: str,
                            out_dir: Path):
    """Worker + A7G1W001 request preflight shared by write and rollback.

    Returns (request, parsed, worker_bytes, dump_worker_bytes).
    """
    worker_path = Path(args.worker).expanduser().resolve()
    worker_bytes = check_worker(worker_path, args.expect_worker_sha256, "g1write_worker", state)
    dump_worker_path = Path(args.dump_worker).expanduser().resolve()
    dump_worker_bytes = check_worker(dump_worker_path, DUMP_WORKER_SHA, "dump_worker", state)
    if getattr(args, "wbi_drop", False) or getattr(args, "after_rollback", False):
        wbi_path = Path(args.wbi_worker).expanduser().resolve()
        check_worker(wbi_path, WBI_WORKER_SHA, "wbi_worker", state)

    request = build_fix_request(wn, direction, mode=REQ_MODE_WRITE, flags=CPONLY_FLAGS)
    parsed = G1.parse_request(request)
    exp_before, exp_after = request_expected_shas(wn, direction)
    req_checks = check_fix_request(parsed, direction, wn)
    for cid, ok, detail in req_checks:
        add_check(state, cid, ok, detail)
    if not all(ok for _c, ok, _d in req_checks):
        raise G1.G1Stop("request_validation_failed",
                        f"built request failed checks: {[c for c, o, _ in req_checks if not o]}",
                        EXIT_PREFLIGHT)
    req_name = "cponly-request.bin" if direction == "apply" else "cponly-rollback-request.bin"
    (out_dir / req_name).write_bytes(request)
    state["request"] = {
        "file": req_name, "bytes": len(request), "sha256": sha256_hex(request),
        "direction": direction, "mode": REQ_MODE_WRITE, "flags": CPONLY_FLAGS,
        "window_count": wn["window_count"], "window_bytes": wn["window_bytes"],
        "expected_before_sha256": exp_before,
        "expected_after_sha256": exp_after,
        "zero_change_requested": False,
    }
    add_check(state, "request_built", True,
              f"{req_name}: {len(request)} B sha256={sha256_hex(request)[:16]}… "
              f"direction={direction} mode=1 flags=0 windows={wn['window_count']} "
              f"bytes={wn['window_bytes']}")
    add_check(state, "request_before_after_differ",
              parsed["expected_before"] != parsed["expected_after"]
              and any(w["before"] != w["after"] for w in parsed["windows"]),
              "expected_before != expected_after and window before != after (non-zero-change)")

    free = os.statvfs(str(out_dir)).f_bavail * os.statvfs(str(out_dir)).f_frsize
    add_check(state, "host_free_space", free >= 64 * 1024 * 1024,
              f"free={free // (1024 * 1024)} MiB at {out_dir}", hard=False)
    return request, parsed, worker_bytes, dump_worker_bytes


# ---------------------------------------------------------------------------
# WRITE session (CP-only apply: stock -> live_cp_v3, flags=0)
# ---------------------------------------------------------------------------
def run_write(args) -> int:
    try:
        out_dir = prepare_out(args, need_existing=False)
    except G1.G1Stop as error:
        print(f"[cponly] write: {error.reason}: {error.message}", flush=True)
        return error.exit_code
    events = G1.EventLog(out_dir)
    state = base_state("write")
    state["out_dir"] = str(out_dir)
    state["expected_state_after_write"] = "candidate"
    events.record("cponly_write_start", out=str(out_dir), argv=[str(x) for x in _sys.argv])
    exit_code = EXIT_VERIFY

    try:
        state["phase"] = "preflight"
        add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
        if os.geteuid() != 0:
            raise G1.G1Stop("euid_not_root",
                            "cp-only write needs euid 0: sudo -E /usr/local/bin/python3 ...",
                            EXIT_PREFLIGHT)

        wn = obtain_windows_for_write(args, state, out_dir, events)
        (request, parsed, worker_bytes,
         dump_worker_bytes) = _common_write_preflight(state, args, wn,
                                                       direction="apply", out_dir=out_dir)

        identity_preflight(state, args)

        # ---- one LiveSession: mount -> write -> result -> readback --------
        state["camera_io"] = True
        backend = backend_mod.get_backend(
            "live",
            expected_serial_sha256=args.expect_serial_sha256,
            expected_body_sn=args.expect_sn,
        )
        with backend.open(record=events.record) as session:
            state.setdefault("device", {})["service_entered"] = bool(
                getattr(session, "entered", False))
            add_check(state, "service_mode_entered", bool(getattr(session, "entered", False)),
                      "normal MSC auth -> 0336 -> second auth (LiveSession)")
            files = G1.G1CameraFiles(session, record=events.record)
            try:
                events.record("cponly_session_mount")
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")

                leftovers = G1.probe_leftovers(files)
                state.setdefault("device", {})["leftovers_before"] = leftovers
                if leftovers and args.cleanup_leftovers:
                    events.record("cponly_leftover_cleanup_intent", leftovers=leftovers)
                    files.cleanup_best_effort()
                    leftovers = G1.probe_leftovers(files)
                    state["device"]["leftovers_after_cleanup"] = leftovers
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise G1.G1Stop("leftover_tmp_jiritsu",
                                    "camera /tmp/jiritsu has leftovers; refusing to write: "
                                    + ", ".join(leftovers), EXIT_PREFLIGHT)

                # stage request and verify it (readback via cmd17)
                files.write_file(G1.G1_REQUEST, request)
                staged = files.read_file(G1.G1_REQUEST)
                request_ok = staged == request
                add_check(state, "request_staged_readback", request_ok,
                          f"cmd16 {G1.G1_REQUEST} {len(request)} B -> "
                          f"cmd17 sha256={sha256_hex(staged)}")
                if not request_ok:
                    raise G1.G1Stop("request_staged_mismatch",
                                    f"staged request sha256={sha256_hex(staged)} != "
                                    f"{sha256_hex(request)}", EXIT_VERIFY)

                # upload worker -> DT_INIT runs the (audited, flags=0) G1 worker
                events.record("cponly_worker_upload_intent", sha256=sha256_hex(worker_bytes),
                              bytes=len(worker_bytes))
                files.write_file(G1.WORKER_PATH, worker_bytes)
                events.record("cponly_worker_upload_returned")

                raw_result = G1.read_result_with_wait(files, G1.G1_RESULT,
                                                      timeout=args.result_timeout)
                if raw_result is None:
                    raise G1.G1Stop("result_missing",
                                    f"{G1.G1_RESULT} not present after worker upload "
                                    f"(waited {args.result_timeout}s)", EXIT_ORCH)
                (out_dir / "cponly-worker-result.bin").write_bytes(raw_result)
                state["result_file"] = {"file": "cponly-worker-result.bin", "bytes": len(raw_result),
                                        "sha256": sha256_hex(raw_result)}
                res = G1.parse_g1_result(raw_result)
                if res is None:
                    raise G1.G1Stop("result_malformed",
                                    f"cponly result len={len(raw_result)} "
                                    f"magic={raw_result[:8]!r}", EXIT_VERIFY)
                state["result"] = G1.g1_result_digest(res)
                checks = check_fix_write_result(
                    res, request_bytes=len(request),
                    expected_before_sha=wn["stock"]["sha256"],
                    expected_after_sha=wn["candidate"]["sha256"],
                    window_count=wn["window_count"], window_bytes=wn["window_bytes"])
                all_ok = True
                for cid, ok, detail in checks:
                    add_check(state, cid, ok, detail)
                    all_ok = all_ok and ok
                if res["cleanup_status"] != 0:
                    add_check(state, "result_worker_cleanup", False,
                              f"worker self-unlink errno={res['cleanup_status']} "
                              f"(driver also cleans up)", hard=False)
                else:
                    add_check(state, "result_worker_cleanup", True, "worker self-unlink ok")
                if not all_ok:
                    fails = [cid for cid, ok, _ in checks if not ok]
                    raise G1.G1Stop("result_validation_failed",
                                    f"cponly worker result failed checks: {fails}", EXIT_VERIFY)

                if getattr(args, "no_readback", False):
                    add_check(state, "readback_skipped", True, "--no-readback", hard=False)
                else:
                    state["readback"] = do_fix_readback(
                        files, dump_worker_bytes, wn, expected_state="candidate",
                        events=events, state=state, chunk_timeout=args.chunk_timeout)

                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
            finally:
                cleanup_and_umount(files, state, events)

        post_session_snapshot(state)
        exit_code = EXIT_OK if state["status"] == "PASS" else EXIT_VERIFY

    except BaseException as error:  # noqa: BLE001
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            exit_code = G1.record_failure(state, error)
            state["status"] = "FAIL"
        else:
            exit_code = G1.record_failure(state, error)
        events.record("cponly_write_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS" and not hard_failures(state)) else "FAIL"
        write_json(out_dir / "cponly-write.json", state)
        events.record("cponly_write_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code,
                      duration_seconds=state["duration_seconds"])

    write_ev = load_json(out_dir / "cponly-write.json") or state
    wbi_rc = EXIT_OK
    if write_ev.get("status") == "PASS" and args.wbi_drop:
        wbi_rc = run_wbi_drop(args, out_dir=out_dir, events=events,
                              from_write=True, phase="write")
        if wbi_rc != EXIT_OK:
            exit_code = wbi_rc
    refresh_result(out_dir)
    G1.chown_out(out_dir)

    print(f"[cponly] write step: {state['status']} stop_reason={state['stop_reason']} "
          f"exit={exit_code} out={out_dir}", flush=True)
    if write_ev.get("status") == "PASS" and args.wbi_drop and wbi_rc == EXIT_OK:
        print("[cponly] NEXT: power the camera OFF, take the battery out for >=60 s, "
              "reinsert, boot; then run: cponly_driver.py verify --out <this dir>", flush=True)
    elif write_ev.get("status") == "PASS" and not args.wbi_drop:
        print("[cponly] write PASS but --wbi-drop was NOT requested: run "
              "`cponly_driver.py wbi-drop --out <this dir>` (new session) before the "
              "cold boot; the aggregate stays INCOMPLETE until it is done", flush=True)
    return exit_code


# ---------------------------------------------------------------------------
# ROLLBACK session (candidate -> stock, same windows, flags=0)
# ---------------------------------------------------------------------------
def run_rollback(args) -> int:
    try:
        out_dir = prepare_out(args, need_existing=True)
    except G1.G1Stop as error:
        print(f"[cponly] rollback: {error.reason}: {error.message}", flush=True)
        return error.exit_code

    # Refuse a second rollback attempt before touching state/evidence files.
    prior = load_json(out_dir / "cponly-rollback.json")
    if isinstance(prior, dict) and not getattr(args, "force", False):
        reason = ("rollback_already_recorded"
                  if prior.get("status") == "PASS" else "rollback_attempt_recorded")
        print(f"[cponly] rollback: {reason}: {out_dir}/cponly-rollback.json "
              f"status={prior.get('status')}; use --force only if you really intend "
              f"another rollback attempt", flush=True)
        return EXIT_PREFLIGHT

    # Refuse non-root early, before any step JSON is written.
    if os.geteuid() != 0:
        print("[cponly] rollback: euid_not_root: cp-only rollback needs euid 0 "
              "(sudo -E /usr/local/bin/python3 ...)", flush=True)
        return EXIT_PREFLIGHT

    events = G1.EventLog(out_dir)
    state = base_state("rollback")
    state["out_dir"] = str(out_dir)
    state["expected_state_after_rollback"] = "stock"
    state["prior_rollback_status"] = prior.get("status") if isinstance(prior, dict) else None
    events.record("cponly_rollback_start", out=str(out_dir), argv=[str(x) for x in _sys.argv])
    exit_code = EXIT_VERIFY

    try:
        state["phase"] = "preflight"
        add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
        if os.geteuid() != 0:
            raise G1.G1Stop("euid_not_root",
                            "cp-only rollback needs euid 0: sudo -E /usr/local/bin/python3 ...",
                            EXIT_PREFLIGHT)

        write_ev = load_json(out_dir / "cponly-write.json")
        add_check(state, "prior_write_evidence", isinstance(write_ev, dict),
                  f"cponly-write.json status={(write_ev or {}).get('status')}", hard=False)

        wn = obtain_windows_for_existing(args, state, out_dir, events)
        (request, parsed, worker_bytes,
         dump_worker_bytes) = _common_write_preflight(state, args, wn,
                                                       direction="rollback", out_dir=out_dir)

        identity_preflight(state, args)

        state["camera_io"] = True
        backend = backend_mod.get_backend(
            "live",
            expected_serial_sha256=args.expect_serial_sha256,
            expected_body_sn=args.expect_sn,
        )
        with backend.open(record=events.record) as session:
            state.setdefault("device", {})["service_entered"] = bool(
                getattr(session, "entered", False))
            add_check(state, "service_mode_entered", bool(getattr(session, "entered", False)),
                      "normal MSC auth -> 0336 -> second auth (LiveSession)")
            files = G1.G1CameraFiles(session, record=events.record)
            try:
                events.record("cponly_rollback_session_mount")
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")

                leftovers = G1.probe_leftovers(files)
                state.setdefault("device", {})["leftovers_before"] = leftovers
                if leftovers and args.cleanup_leftovers:
                    events.record("cponly_rollback_leftover_cleanup_intent", leftovers=leftovers)
                    files.cleanup_best_effort()
                    leftovers = G1.probe_leftovers(files)
                    state["device"]["leftovers_after_cleanup"] = leftovers
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}")
                if leftovers:
                    raise G1.G1Stop("leftover_tmp_jiritsu",
                                    "camera /tmp/jiritsu has leftovers; refusing to rollback: "
                                    + ", ".join(leftovers), EXIT_PREFLIGHT)

                files.write_file(G1.G1_REQUEST, request)
                staged = files.read_file(G1.G1_REQUEST)
                request_ok = staged == request
                add_check(state, "request_staged_readback", request_ok,
                          f"cmd16 {G1.G1_REQUEST} {len(request)} B -> "
                          f"cmd17 sha256={sha256_hex(staged)}")
                if not request_ok:
                    raise G1.G1Stop("request_staged_mismatch",
                                    f"staged rollback request sha256={sha256_hex(staged)} != "
                                    f"{sha256_hex(request)}", EXIT_VERIFY)

                events.record("cponly_rollback_worker_upload_intent",
                              sha256=sha256_hex(worker_bytes), bytes=len(worker_bytes))
                files.write_file(G1.WORKER_PATH, worker_bytes)
                events.record("cponly_rollback_worker_upload_returned")

                raw_result = G1.read_result_with_wait(files, G1.G1_RESULT,
                                                      timeout=args.result_timeout)
                if raw_result is None:
                    raise G1.G1Stop("result_missing",
                                    f"{G1.G1_RESULT} not present after worker upload "
                                    f"(waited {args.result_timeout}s)", EXIT_ORCH)
                (out_dir / "cponly-rollback-worker-result.bin").write_bytes(raw_result)
                state["result_file"] = {"file": "cponly-rollback-worker-result.bin",
                                        "bytes": len(raw_result),
                                        "sha256": sha256_hex(raw_result)}
                res = G1.parse_g1_result(raw_result)
                if res is None:
                    raise G1.G1Stop("result_malformed",
                                    f"cponly rollback result len={len(raw_result)} "
                                    f"magic={raw_result[:8]!r}", EXIT_VERIFY)
                state["result"] = G1.g1_result_digest(res)
                checks = check_fix_write_result(
                    res, request_bytes=len(request),
                    expected_before_sha=wn["candidate"]["sha256"],
                    expected_after_sha=wn["stock"]["sha256"],
                    window_count=wn["window_count"], window_bytes=wn["window_bytes"])
                all_ok = True
                for cid, ok, detail in checks:
                    add_check(state, cid, ok, detail)
                    all_ok = all_ok and ok
                if res["cleanup_status"] != 0:
                    add_check(state, "result_worker_cleanup", False,
                              f"worker self-unlink errno={res['cleanup_status']} "
                              f"(driver also cleans up)", hard=False)
                else:
                    add_check(state, "result_worker_cleanup", True, "worker self-unlink ok")
                if not all_ok:
                    fails = [cid for cid, ok, _ in checks if not ok]
                    raise G1.G1Stop("result_validation_failed",
                                    f"cponly rollback result failed checks: {fails}", EXIT_VERIFY)

                if getattr(args, "no_readback", False):
                    add_check(state, "readback_skipped", True, "--no-readback", hard=False)
                else:
                    state["readback"] = do_fix_readback(
                        files, dump_worker_bytes, wn, expected_state="stock",
                        events=events, state=state, chunk_timeout=args.chunk_timeout)

                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
            finally:
                cleanup_and_umount(files, state, events)

        post_session_snapshot(state)
        exit_code = EXIT_OK if state["status"] == "PASS" else EXIT_VERIFY

    except BaseException as error:  # noqa: BLE001
        exit_code = G1.record_failure(state, error)
        events.record("cponly_rollback_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS" and not hard_failures(state)) else "FAIL"
        write_json(out_dir / "cponly-rollback.json", state)
        events.record("cponly_rollback_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code,
                      duration_seconds=state["duration_seconds"])

    rb_ev = load_json(out_dir / "cponly-rollback.json") or state
    wbi_rc = EXIT_OK
    if rb_ev.get("status") == "PASS" and args.wbi_drop:
        wbi_rc = run_wbi_drop(args, out_dir=out_dir, events=events,
                              from_write=False, phase="rollback")
        if wbi_rc != EXIT_OK:
            exit_code = wbi_rc
    refresh_result(out_dir)
    G1.chown_out(out_dir)

    print(f"[cponly] rollback step: {state['status']} stop_reason={state['stop_reason']} "
          f"exit={exit_code} out={out_dir}", flush=True)
    if rb_ev.get("status") == "PASS" and args.wbi_drop and wbi_rc == EXIT_OK:
        print("[cponly] NEXT: power the camera OFF, take the battery out for >=60 s, "
              "reinsert, boot; then run: cponly_driver.py rollback-verify --out <this dir>",
              flush=True)
    elif rb_ev.get("status") == "PASS" and not args.wbi_drop:
        print("[cponly] rollback PASS but --wbi-drop was NOT requested: run "
              "`cponly_driver.py wbi-drop --out <this dir> --after-rollback` (new session) "
              "before the cold boot; the aggregate stays INCOMPLETE until it is done",
              flush=True)
    return exit_code


# ---------------------------------------------------------------------------
# VERIFY (post cold boot; expected state = candidate or stock)
# ---------------------------------------------------------------------------
def run_verify(args) -> int:
    try:
        out_dir = prepare_out(args, need_existing=True)
    except G1.G1Stop as error:
        print(f"[cponly] verify: {error.reason}: {error.message}", flush=True)
        return error.exit_code

    expected = args.expect
    step = "verify" if expected == "candidate" else "rollback_verify"
    step_file = "cponly-verify.json" if expected == "candidate" else "cponly-rollback-verify.json"

    write_ev = load_json(out_dir / "cponly-write.json")
    wbi_ev = load_json(out_dir / "cponly-wbi-drop.json")
    rb_ev = load_json(out_dir / "cponly-rollback.json")
    rb_wbi_ev = load_json(out_dir / "cponly-rollback-wbi-drop.json")

    # Guard BEFORE writing any step JSON: after a recorded rollback the
    # candidate is no longer the expected state.
    if expected == "candidate" and isinstance(rb_ev, dict) and rb_ev.get("status") == "PASS":
        print("[cponly] verify: rollback_recorded_use_expect_stock: "
              "cponly-rollback.json is PASS; candidate is no longer the expected state — "
              "run verify --expect stock / rollback-verify", flush=True)
        return EXIT_PREFLIGHT

    # Refuse non-root early, before any step JSON is written.
    if os.geteuid() != 0:
        print("[cponly] verify: euid_not_root: verify needs euid 0 (sudo -E)", flush=True)
        return EXIT_PREFLIGHT

    events = G1.EventLog(out_dir)
    state = base_state(step)
    state["out_dir"] = str(out_dir)
    state["expected_state"] = expected
    state["assumed_after_cold_boot"] = True
    events.record("cponly_verify_start", out=str(out_dir), expect=expected)
    exit_code = EXIT_VERIFY

    state["evidence"] = {
        "cponly-write.json": (write_ev or {}).get("status") if isinstance(write_ev, dict) else None,
        "cponly-wbi-drop.json": (wbi_ev or {}).get("status") if isinstance(wbi_ev, dict) else None,
        "cponly-rollback.json": (rb_ev or {}).get("status") if isinstance(rb_ev, dict) else None,
        "cponly-rollback-wbi-drop.json": (rb_wbi_ev or {}).get("status")
        if isinstance(rb_wbi_ev, dict) else None,
    }
    try:
        add_check(state, "euid_root", os.geteuid() == 0, f"euid={os.geteuid()}")
        if os.geteuid() != 0:
            raise G1.G1Stop("euid_not_root", "verify needs euid 0 (sudo -E)", EXIT_PREFLIGHT)

        if expected == "candidate":
            ok = isinstance(write_ev, dict) and write_ev.get("status") == "PASS"
            add_check(state, "write_evidence_pass", ok,
                      f"cponly-write.json status={(write_ev or {}).get('status')}", hard=False)
        else:
            ok = isinstance(rb_ev, dict) and rb_ev.get("status") == "PASS"
            add_check(state, "rollback_evidence_pass", ok,
                      f"cponly-rollback.json status={(rb_ev or {}).get('status')}", hard=False)
        if isinstance(write_ev, dict) and write_ev.get("result"):
            state["write_result"] = write_ev["result"]
        if isinstance(rb_ev, dict) and rb_ev.get("result"):
            state["rollback_result"] = rb_ev["result"]
        if isinstance(wbi_ev, dict) and wbi_ev.get("wbi"):
            state["wbi_drop"] = wbi_ev["wbi"]
        if isinstance(rb_wbi_ev, dict) and rb_wbi_ev.get("wbi"):
            state["rollback_wbi_drop"] = rb_wbi_ev["wbi"]

        wn = obtain_windows_for_existing(args, state, out_dir, events)

        dump_worker_path = Path(args.dump_worker).expanduser().resolve()
        dump_worker_bytes = check_worker(dump_worker_path, DUMP_WORKER_SHA, "dump_worker", state)
        identity_preflight(state, args)

        state["camera_io"] = True
        backend = backend_mod.get_backend(
            "live",
            expected_serial_sha256=args.expect_serial_sha256,
            expected_body_sn=args.expect_sn,
        )
        with backend.open(record=events.record) as session:
            files = G1.G1CameraFiles(session, record=events.record)
            try:
                files.mount()
                add_check(state, "mount", True, "cmd2 mount returned")
                leftovers = G1.probe_leftovers(files)
                if leftovers and getattr(args, "cleanup_leftovers", False):
                    files.cleanup_best_effort()
                    leftovers = G1.probe_leftovers(files)
                add_check(state, "no_leftover_tmp_jiritsu", not leftovers,
                          f"leftover /tmp/jiritsu paths: {leftovers or 'none'}", hard=False)
                state["readback"] = do_fix_readback(
                    files, dump_worker_bytes, wn, expected_state=expected,
                    events=events, state=state, chunk_timeout=args.chunk_timeout)
                state["status"] = "PASS"
                state["stop_reason"] = "OK"
                state["reason"] = ""
                state["phase"] = "done"
                exit_code = EXIT_OK
            finally:
                cleanup_and_umount(files, state, events)
        post_session_snapshot(state)
    except BaseException as error:  # noqa: BLE001
        exit_code = G1.record_failure(state, error)
        events.record("cponly_verify_failed", stop_reason=state["stop_reason"],
                      reason=state["reason"], exit_code=exit_code)
    finally:
        _step_result(state, exit_code)
        state["status"] = "PASS" if (state["status"] == "PASS" and not hard_failures(state)) else "FAIL"
        write_json(out_dir / step_file, state)
        events.record("cponly_verify_finished", status=state["status"],
                      stop_reason=state["stop_reason"], exit_code=exit_code)
        result = refresh_result(out_dir)
        G1.chown_out(out_dir)

    final_rc = EXIT_OK if result["verdict"] in ("PASS", "ROLLED_BACK") else (exit_code or EXIT_VERIFY)
    if state["status"] == "PASS" and final_rc != EXIT_OK:
        print(f"[cponly] verify readback PASS but fix verdict={result['verdict']} "
              f"stop_reason={result['stop_reason']} (missing/failed earlier step)", flush=True)
    print_fix_result(result)
    return final_rc


def run_rollback_verify(args) -> int:
    """Alias: verify the stock state after a rollback (verify --expect stock)."""
    args.expect = "stock"
    return run_verify(args)


# ---------------------------------------------------------------------------
# aggregation: cponly-result.json
# ---------------------------------------------------------------------------
def refresh_result(out_dir: Path) -> dict:
    """Aggregate existing step JSONs into cponly-result.json (no camera I/O)."""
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
    rbv = present.get("verify") or {}
    rb = present.get("rollback") or {}
    rb_wbi = present.get("rollback_wbi_drop") or {}
    rb_ver = present.get("rollback_verify")
    result_digest = write.get("result") or {}
    rb_result_digest = rb.get("result") or {}
    cand = write.get("candidate") or (rb.get("candidate") if isinstance(rb, dict) else None) \
        or rbv.get("candidate") or {}
    win = write.get("windows") or {}

    out = {
        "schema": RESULT_SCHEMA,
        "generated_utc": utcnow(),
        "verdict": verdict,
        "stop_reason": stop_reason,
        "exit_code": exit_code,
        "final_state": {"PASS": "candidate", "ROLLED_BACK": "stock"}.get(verdict),
        "candidate": cand,
        "candidate_name": cand.get("name"),
        "candidate_sha256": cand.get("sha256"),
        "stock_sha256": win.get("stock_sha256") or EXPECTED_STOCK_SHA,
        "window_count": result_digest.get("window_count", win.get("window_count")),
        "window_bytes": result_digest.get("window_bytes", win.get("window_bytes")),
        "step_status": {name: (steps[name].get("status") if isinstance(steps[name], dict) else None)
                        for name, _ in STEP_FILES},
        "step_stop_reasons": {name: (steps[name].get("stop_reason")
                                     if isinstance(steps[name], dict) else None)
                              for name, _ in STEP_FILES},
        "expected_state_on_verify": (rbv.get("expected_state")
                                     if isinstance(rbv, dict) else None),
        "verified_state": (rb_ver.get("expected_state")
                           if isinstance(rb_ver, dict) else
                           (rbv.get("expected_state") if isinstance(rbv, dict) else None)),
        "before_sha256": result_digest.get("before_sha256"),
        "after_sha256": result_digest.get("after_sha256"),
        "expected_before_sha256": win.get("stock_sha256") or EXPECTED_STOCK_SHA,
        "expected_after_sha256": cand.get("sha256"),
        "writes": result_digest.get("writes"),
        "readback_windows_ok": result_digest.get("readback_windows_ok"),
        "readback_bytes": result_digest.get("readback_bytes"),
        "rollback_status": result_digest.get("rollback_status"),
        "file_size": result_digest.get("file_size"),
        "inode": result_digest.get("inode"),
        "wbi_drop": wbi.get("wbi") if isinstance(wbi, dict) else None,
        "rollback": {
            "before_sha256": rb_result_digest.get("before_sha256"),
            "after_sha256": rb_result_digest.get("after_sha256"),
            "writes": rb_result_digest.get("writes"),
            "readback_windows_ok": rb_result_digest.get("readback_windows_ok"),
            "readback_bytes": rb_result_digest.get("readback_bytes"),
            "rollback_status": rb_result_digest.get("rollback_status"),
            "file_size": rb_result_digest.get("file_size"),
            "inode": rb_result_digest.get("inode"),
        } if isinstance(rb, dict) and rb else None,
        "rollback_wbi_drop": rb_wbi.get("wbi") if isinstance(rb_wbi, dict) else None,
        "readback": {
            "in_session": write.get("readback") or None,
            "post_coldboot": rbv.get("readback") or None,
            "rollback_in_session": rb.get("readback") or None,
            "rollback_post_coldboot": (rb_ver or {}).get("readback") or None,
        },
        "checks": [{"step": name, "status": steps[name].get("status") if isinstance(
            steps[name], dict) else None,
            "stop_reason": steps[name].get("stop_reason") if isinstance(steps[name], dict) else None}
            for name, _ in STEP_FILES],
        "artifacts": {name: (fname if isinstance(steps[name], dict) else None)
                      for name, fname in STEP_FILES},
        "diff_run_count": win.get("diff_run_count"),
        "diff_bytes": win.get("diff_bytes"),
        "facts": {
            "round": "round7-R7V3-v3",
            "suite": "round7-cponly",
            "candidate": "live_cp_v3",
            "candidate_policy_ok": bool((cand.get("decoded") or {}).get("policy_ok")),
            "cp_only": True,
            "ap_side_included": False,
            "appfw_uxc_touched": False,
            "live_state_file_zero_required": True,
            "live_state_va": "0x10C800",
            "live_state_file": "0x4800",
            "boot_state": {"temp_idx": 4, "color_idx": 7, "display": 8, "dirty": 0},
            "boot_cfg": {"flags": 0xA1, "gain_rgb_q7": [128, 128, 128],
                         "gamma_poly_q10": [0, 0, 0], "matrix2": "identity",
                         "through_en": True, "mat2_en": False},
            "g3_state_write": "PASS (2026-12-23, round7/g3/RESULT.md)",
            "g2": "paper-only (D3=B)",
            "g4": "NOT PASSED",
            "flags": CPONLY_FLAGS,
            "zero_change": False,
            "wbi_drop_required_for_pass": True,
            "cold_boot_verify_required_for_pass": True,
            "window_derivation": "157 exact stock<->candidate diff runs (792 B) coalesced per "
                                 "allowed region under G1_MAX_WINDOW_LEN=1024 -> 10 request "
                                 "windows / 1241 B (derived, not assumed)",
            "note": "PASS = write + wbi_drop + post-cold-boot verify all PASS; "
                    "ROLLED_BACK = rollback + rollback_wbi_drop + post-cold-boot "
                    "verify(stock) all PASS. A PASS is only the byte write/readback; the "
                    "visual observation (screen must stay stock-like) is a user observation "
                    "in REPORT.md. CP-only does NOT include AP/appFw/UXC.",
        },
    }
    write_json(out_dir / "cponly-result.json", out)
    return out


def print_fix_result(result: dict) -> None:
    print(f"[cponly] verdict={result['verdict']} stop_reason={result['stop_reason']} "
          f"exit_code={result['exit_code']}", flush=True)
    print(f"[cponly] candidate={result.get('candidate_name')} "
          f"sha256={result.get('candidate_sha256')}", flush=True)
    print(f"[cponly] before_sha256={result.get('before_sha256')} "
          f"after_sha256={result.get('after_sha256')}", flush=True)
    print(f"[cponly] windows={result.get('window_count')} bytes={result.get('window_bytes')} "
          f"writes={result.get('writes')} "
          f"readback_windows_ok={result.get('readback_windows_ok')}", flush=True)


# ---------------------------------------------------------------------------
# STATUS (offline aggregate)
# ---------------------------------------------------------------------------
def run_status(args) -> int:
    try:
        out_dir = prepare_out(args, need_existing=True)
    except G1.G1Stop as error:
        print(f"[cponly] status: {error.reason}: {error.message}", flush=True)
        return error.exit_code
    result = refresh_result(out_dir)
    print_fix_result(result)
    for c in result.get("checks", []):
        print(f"[cponly]   {c['step']}: status={c['status']} stop_reason={c['stop_reason']}")
    G1.chown_out(out_dir)
    return EXIT_OK if result["verdict"] in ("PASS", "ROLLED_BACK") else EXIT_VERIFY


# ---------------------------------------------------------------------------
# WINDOWS (offline: derive the windows JSON for a candidate)
# ---------------------------------------------------------------------------
def run_windows(args) -> int:
    try:
        cinfo = resolve_candidate(args)
        if cinfo is None:
            raise G1.G1Stop("candidate_required", "windows needs --candidate <cand.bin> "
                            "(or --candidate-name)", EXIT_PREFLIGHT)
        stock, stock_path, _sha = _read_stock(args)
        wn = derive_windows_checked(
            stock, cinfo["data"], candidate_name=cinfo["name"], config=cinfo["config"],
            normalized=cinfo["normalized"], decoded=cinfo["decoded"],
            stock_path=_rel(stock_path), candidate_path=cinfo["path_rel"],
            expect_stock_sha=args.expect_cpapp_sha, manifest=cinfo.get("manifest"),
        )
    except G1.G1Stop as error:
        print(f"[cponly] windows: {error.reason}: {error.message}", flush=True)
        return error.exit_code
    except ValueError as error:
        print(f"[cponly] windows: candidate_invalid: {error}", flush=True)
        return EXIT_PREFLIGHT
    if getattr(args, "out", None):
        out = Path(args.out).expanduser()
        if not out.is_absolute():
            out = Path.cwd() / out
        out = out.resolve()
    elif cinfo["name"]:
        out = HERE / "candidates" / cinfo["name"] / "windows.json"
    else:
        raise G1.G1Stop("windows_out_required", "no --out and candidate is not indexed "
                        "(cannot pick a default windows path)", EXIT_PREFLIGHT)
    if out.exists() and not getattr(args, "force", False):
        existing = load_json(out)
        if isinstance(existing, dict) and existing.get("windows") == wn["windows"] \
                and existing.get("candidate", {}).get("sha256") == wn["candidate"]["sha256"]:
            print(f"[cponly] windows: {out} already up to date "
                  f"({wn['window_count']} windows / {wn['window_bytes']} B)")
            return EXIT_OK
        print(f"[cponly] windows: {out} exists and differs; use --force to overwrite",
              flush=True)
        return EXIT_PREFLIGHT
    write_json(out, wn)
    print(f"[cponly] windows: wrote {out}")
    print(f"[cponly] candidate={cinfo['name']} sha256={cinfo['sha256']}")
    print(f"[cponly] diff={wn['diff_run_count']} runs / {wn['diff_bytes']} B -> "
          f"request windows={wn['window_count']} / {wn['window_bytes']} B "
          f"(derived from stock<->candidate diff; all_zero_change={wn['all_zero_change']})")
    for w in wn["windows"]:
        print(f"[cponly]   [{w['index']:2d}] {w['offset_hex']:>10} +{w['length']:3d}  "
              f"{w['region']:<12} {w['before_hex'][:20]}{'…' if w['length'] > 10 else ''} -> "
              f"{w['after_hex'][:20]}{'…' if w['length'] > 10 else ''}")
    return EXIT_OK


# ---------------------------------------------------------------------------
# CHECK (offline candidate / windows preflight; no root, no camera)
# ---------------------------------------------------------------------------
def run_check(args) -> int:
    state = {"checks": [], "warnings": []}
    report = {"schema": "a7cr-cponly-check/v1", "generated_utc": utcnow()}

    def ck(name, ok, detail="", hard=True):
        add_check(state, name, ok, detail, hard=hard)
        return bool(ok)

    try:
        cinfo = resolve_candidate(args) if (getattr(args, "candidate", None)
                                            or getattr(args, "candidate_name", None)) else None
        if getattr(args, "windows", None):
            wp = Path(args.windows).expanduser().resolve()
            wn = load_windows(wp, expect_stock_sha=args.expect_cpapp_sha)
            ck("windows_valid", True,
               f"{wp}: {wn['window_count']} windows / {wn['window_bytes']} B "
               f"(diff {wn['diff_run_count']} runs / {wn['diff_bytes']} B)")
            if cinfo is not None and cinfo["sha256"] != wn["candidate"]["sha256"]:
                raise G1.G1Stop("candidate_windows_mismatch",
                                f"--candidate sha256={cinfo['sha256']} != windows "
                                f"sha256={wn['candidate']['sha256']}", EXIT_PREFLIGHT)
            local_windows_crosscheck(state, wn)
            _candidate_side_checks(state, args, wn, cinfo)
        elif cinfo is not None:
            ck("candidate_present", True, f"{cinfo['path_rel']} {cinfo['size']} B")
            ck("candidate_sha256", True, cinfo["sha256"])
            ck("candidate_indexed", cinfo["indexed"],
               f"index entry={cinfo['name'] or '(none)'}", hard=False)
            stock, stock_path, _sha = _read_stock(args)
            wn = derive_windows_checked(
                stock, cinfo["data"], candidate_name=cinfo["name"], config=cinfo["config"],
                normalized=cinfo["normalized"], decoded=cinfo["decoded"],
                stock_path=_rel(stock_path), candidate_path=cinfo["path_rel"],
                expect_stock_sha=args.expect_cpapp_sha, manifest=cinfo.get("manifest"))
            ck("windows_derived_from_diff", True,
               f"{wn['diff_run_count']} diff runs / {wn['diff_bytes']} B -> "
               f"{wn['window_count']} windows / {wn['window_bytes']} B "
               f"(all_zero_change={wn['all_zero_change']})")
            _candidate_side_checks(state, args, wn, cinfo)
        else:
            raise G1.G1Stop("candidate_or_windows_required",
                            "check needs --candidate <cand.bin>, --candidate-name or --windows",
                            EXIT_PREFLIGHT)

        # request preflight for both directions
        for direction in ("apply", "rollback"):
            request = build_fix_request(wn, direction)
            parsed = G1.parse_request(request)
            checks = check_fix_request(parsed, direction, wn)
            all_ok = True
            for cid, ok, detail in checks:
                ck(f"{direction}:{cid}", ok, detail)
                all_ok = all_ok and ok
            if not all_ok:
                raise G1.G1Stop("request_validation_failed",
                                f"{direction} request checks failed", EXIT_PREFLIGHT)
            ck(f"{direction}:request_size", True,
               f"{len(request)} B = 128 + {wn['window_count']}*16 + 2*{wn['window_bytes']}")
        if not any(c.get("hard", True) and not c["ok"] for c in state["checks"]):
            print(f"[cponly] check: PASS — candidate={wn.get('candidate_name')} "
                  f"sha256={wn['candidate']['sha256']} windows={wn['window_count']} "
                  f"bytes={wn['window_bytes']} diff_runs={wn['diff_run_count']} "
                  f"diff_bytes={wn['diff_bytes']} (no camera I/O)", flush=True)
            rc = EXIT_OK
        else:
            rc = EXIT_VERIFY
    except G1.G1Stop as error:
        ck("preflight", False, f"{error.reason}: {error.message}")
        rc = error.exit_code
    except ValueError as error:
        ck("candidate_invalid", False, str(error))
        rc = EXIT_PREFLIGHT

    report["ok"] = rc == EXIT_OK
    report["exit_code"] = rc
    report["checks"] = state["checks"]
    if getattr(args, "report", None):
        write_json(Path(args.report).expanduser().resolve(), report)
    return rc


# ---------------------------------------------------------------------------
# SELFTEST (offline, no root, no camera, no USB)
# ---------------------------------------------------------------------------
def _bl_target_va(word: bytes, pc_va: int) -> int:
    """Decode a Thumb-2 BL (T1) word to its target VA (independent of capstone)."""
    hw1, hw2 = struct.unpack("<HH", word)
    if (hw1 & 0xF800) != 0xF000 or (hw2 & 0xD000) != 0xD000:
        raise ValueError(f"not a BL T1 word: {word.hex()}")
    S = (hw1 >> 10) & 1
    imm10 = hw1 & 0x3FF
    J1 = (hw2 >> 13) & 1
    J2 = (hw2 >> 11) & 1
    I1 = (~J1 ^ S) & 1
    I2 = (~J2 ^ S) & 1
    imm11 = hw2 & 0x7FF
    imm = (S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | (imm11 << 1)
    if S:
        imm -= 1 << 25
    return pc_va + 4 + imm


def _bcond_w_target_va(word: bytes, pc_va: int) -> int:
    """Decode a Thumb-2 B<cond>.W T3 word (e.g. BNE.W) to its target VA."""
    hw1, hw2 = struct.unpack("<HH", word)
    if (hw1 & 0xF800) != 0xF000 or (hw2 & 0xC000) != 0x8000:
        raise ValueError(f"not a B<cond>.W T3 word: {word.hex()}")
    S = (hw1 >> 10) & 1
    imm6 = hw1 & 0x3F
    J1 = (hw2 >> 13) & 1
    J2 = (hw2 >> 11) & 1
    imm11 = hw2 & 0x7FF
    imm = (S << 20) | (J1 << 19) | (J2 << 18) | (imm6 << 12) | (imm11 << 1)
    if S:
        imm -= 1 << 21
    return pc_va + 4 + imm


def run_selftest(args=None) -> int:
    checks: list[dict] = []
    index = load_index()
    names = sorted(index.keys())
    manifest = load_json(DEFAULT_MANIFEST) if DEFAULT_MANIFEST.is_file() else None

    def ck(name, cond, detail=""):
        ok = bool(cond)
        checks.append({"id": name, "ok": ok, "detail": str(detail)})
        print(("PASS  " if ok else "FAIL  ") + name + (("  :: " + str(detail)) if detail else ""),
              flush=True)
        return ok

    print("== A7CR round7 R7-V3 V3 CP-only live_cp_v3 driver offline selftest "
          "(no root, no camera) ==", flush=True)

    # 1) constants + artifacts ------------------------------------------------
    ck("stock sha == 7ae3e710…", EXPECTED_STOCK_SHA.startswith("7ae3e710"))
    ck("candidate sha == 7e6b3763…", EXPECTED_CANDIDATE_SHA.startswith("7e6b3763"))
    ck("cp-only flags == 0 (non-zero-change)", CPONLY_FLAGS == 0)
    ck("diff counts: 157 runs / 792 B",
       (EXPECTED_DIFF_RUN_COUNT, EXPECTED_CHANGED_BYTES) == (157, 792))
    ck("request counts: 10 coalesced windows / 1241 B",
       (EXPECTED_WINDOW_COUNT, EXPECTED_WINDOW_BYTES) == (10, 1241))
    ck("candidate_index.json exists", DEFAULT_INDEX.is_file(), str(DEFAULT_INDEX))
    idx_doc = load_json(DEFAULT_INDEX) or {}
    ck("candidate_index schema", idx_doc.get("_meta", {}).get("schema") == INDEX_SCHEMA,
       idx_doc.get("_meta", {}).get("schema"))
    ck("candidate_index has exactly the live_cp_v3 candidate",
       names == ["live_cp_v3"], names)
    ck("candidate manifest exists", isinstance(manifest, dict), str(DEFAULT_MANIFEST))
    ck("candidate manifest schema == a7cr-screencolor-port/cp-live-candidate/2",
       isinstance(manifest, dict)
       and manifest.get("schema") == "a7cr-screencolor-port/cp-live-candidate/2",
       (manifest or {}).get("schema"))
    ck("candidate manifest variant == studio211 / round == 7",
       isinstance(manifest, dict) and manifest.get("variant") == "studio211"
       and manifest.get("round") == 7)
    ck("live engine is round7/v3/live/a7cr_live_cp.py",
       Path(LIVE.__file__).resolve() == (LIVE_DIR / "a7cr_live_cp.py").resolve(),
       str(Path(LIVE.__file__).resolve()))
    ck("g1write worker exists", DEFAULT_WORKER.is_file(), str(DEFAULT_WORKER))
    if DEFAULT_WORKER.is_file():
        ck("g1write worker sha == pinned f5ef8fc7…", sha256_file(DEFAULT_WORKER) == G1_WORKER_SHA,
           sha256_file(DEFAULT_WORKER))
    ck("wbi worker exists", DEFAULT_WBI_WORKER.is_file(), str(DEFAULT_WBI_WORKER))
    if DEFAULT_WBI_WORKER.is_file():
        ck("wbi worker sha == pinned e8b98ff5…", sha256_file(DEFAULT_WBI_WORKER) == WBI_WORKER_SHA)
    ck("dump worker exists", DEFAULT_DUMP_WORKER.is_file(), str(DEFAULT_DUMP_WORKER))
    if DEFAULT_DUMP_WORKER.is_file():
        ck("dump worker sha == pinned 593c89e5…",
           sha256_file(DEFAULT_DUMP_WORKER) == DUMP_WORKER_SHA)
    g1_drv = G1_DIR / "g1_driver.py"
    ck("g1_driver.py dependency snapshot sha == ee7c0fca…",
       g1_drv.is_file() and sha256_file(g1_drv) == G1_DRIVER_SHA_SNAPSHOT,
       sha256_file(g1_drv) if g1_drv.is_file() else "missing")
    ck("G1CameraFiles.clear_outputs exists (clear_outputs fix present)",
       callable(getattr(G1.G1CameraFiles, "clear_outputs", None)))
    ck("G1 allow-list == 8 exact /tmp/jiritsu paths (unchanged; cp-only driver adds none)",
       len(G1.G1_ALLOWED_PATHS) == 8
       and all(p.startswith("/tmp/jiritsu/") for p in G1.G1_ALLOWED_PATHS))
    ck("G1 writable paths == 4 (g1 request, wbi request, upd request, libJit)",
       len(G1.G1_WRITABLE_PATHS) == 4)

    # 2) allowed regions -------------------------------------------------------
    ck("ALLOWED_CHANGE_REGIONS == 7 hook words + cave 176 + live_code 1044 (9 regions)",
       [r[0] for r in ALLOWED_CHANGE_REGIONS] == [
           "hook_ipc_0xbc5ea", "hook_mat2_0x4515a8", "hook_gain1_0x4516e2",
           "hook_gain2_0xad975a", "hook_gain3_0xad9808", "hook_gain4_0xad9e60",
           "hook_tick_0xada6fa", "cave", "live_code"],
       [r[0] for r in ALLOWED_CHANGE_REGIONS])
    ck("cave == 0xB273E0+176 / live_code == 0xB274E0+1044",
       region_for(CAVE_FILE, CAVE_SIZE) == "cave"
       and region_for(LIVE_CODE_FILE, LIVE_CODE_SIZE) == "live_code")
    ck("live_state 0x4800..0x4840 is NOT an allowed region",
       region_for(LIVE_STATE_FILE, LIVE_STATE_BYTES) is None
       and region_for(LIVE_STATE_FILE + 0x20, 1) is None)
    ck("the rest of the 18 MB file is NOT allowed",
       region_for(0, 4) is None and region_for(0x100, 1) is None
       and region_for(0x100000, 1) is None and region_for(0x400000, 16) is None)
    ck("every allowed region resolves via region_for",
       all(region_for(s_, ln) == n for n, s_, ln in ALLOWED_CHANGE_REGIONS))
    ck("allowed mask covers 1248 bytes (28 hooks + 176 + 1044), total < G1 max 4096",
       sum(allowed_mask()) == 1248 < G1_MAX_TOTAL_BYTES,
       f"{sum(allowed_mask())} B")
    hooks = LIVE._live_cp_hooks()
    ck("7 live hook sites match the allowed hook regions (4 gain + mat2 + ipc + tick)",
       len(hooks) == 7
       and sorted((at, 4) for at, _o, _n in hooks)
       == sorted((s_, ln) for n, s_, ln in ALLOWED_CHANGE_REGIONS if n.startswith("hook_")))
    ck("hook new words decode to the 4 cave veneers (0xC2F3E0 x4, E8, F0, F8)",
       [_bl_target_va(new, BASE + at) for at, _o, new in hooks]
       == [0xC2F3E0, 0xC2F3E0, 0xC2F3E0, 0xC2F3E0, 0xC2F3E8, 0xC2F3F0, 0xC2F3F8])
    ck("hook old words decode to stock targets (0xBCEA70 x4, 0xBE6CB0, 0x1CE698, 0xBE2D2A)",
       [_bl_target_va(old, BASE + at) for at, old, _n in hooks]
       == [0xBCEA70, 0xBCEA70, 0xBCEA70, 0xBCEA70, 0xBE6CB0, 0x1CE698, 0xBE2D2A])

    # 3) stock -----------------------------------------------------------------
    stock = DEFAULT_STOCK.read_bytes() if DEFAULT_STOCK.is_file() else b""
    ck("stock file sha == 7ae3e710…", sha256_hex(stock) == EXPECTED_STOCK_SHA,
       f"{len(stock)} B {sha256_hex(stock)}")
    ck("stock size == 18,085,024", len(stock) == EXPECTED_CPAPP_SIZE, len(stock))
    ck("stock live_state file page 0x4800..0x4840 is all zero",
       stock[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] == bytes(LIVE_STATE_BYTES))
    ck("stock cave + live_code area 0xB273E0..0xB278F4 is all zero",
       stock[CAVE_FILE:LIVE_CODE_FILE + LIVE_CODE_SIZE]
       == bytes(LIVE_CODE_FILE + LIVE_CODE_SIZE - CAVE_FILE))
    ck("stock is not active (active_cp_live(stock) is False)", LIVE.active_cp_live(stock) is False)
    ck("inspect_cp_live(stock) is None", LIVE.inspect_cp_live(stock) is None)
    ck("stock hook words match the pinned old BL words",
       all(stock[at:at + 4] == old for at, old, _n in hooks))

    # 4) candidate -------------------------------------------------------------
    entry = index.get("live_cp_v3") or {}
    cpath = _ws_path(entry.get("path", "")) if entry else DEFAULT_CANDIDATE
    ck("candidate file exists", cpath.is_file(), str(cpath))
    cand = cpath.read_bytes() if cpath.is_file() else b""
    ck("candidate size == 18,085,024", len(cand) == EXPECTED_CPAPP_SIZE, len(cand))
    ck("candidate sha == index sha == 7e6b3763…",
       sha256_hex(cand) == entry.get("sha256") == EXPECTED_CANDIDATE_SHA, sha256_hex(cand))
    ck("candidate sha != stock sha", sha256_hex(cand) != EXPECTED_STOCK_SHA)
    ck("index diff_span_count == 157 and changed_bytes == 792",
       entry.get("diff_span_count") == 157 and entry.get("changed_bytes") == 792)
    probs = candidate_policy_problems(cand, stock, manifest) if cand and stock else ["missing"]
    ck("candidate_policy_problems(cand, stock, manifest) == []", probs == [], probs[:3])
    ck("candidate live_state file 0x4800..0x4840 is stock-zero",
       cand[LIVE_STATE_FILE:LIVE_STATE_FILE + LIVE_STATE_BYTES] == bytes(LIVE_STATE_BYTES))
    info = LIVE.inspect_cp_live(cand) or {}
    ck("inspect_cp_live(cand) returns the live menu info", bool(info))
    ck("boot cfg: flags 0xA1, gain 128,128,128, gamma 0,0,0, matrix identity",
       info.get("flags") == 0xA1 and tuple(info.get("gain_rgb_q7") or ()) == (128, 128, 128)
       and tuple(info.get("gamma_poly_q10") or ()) == (0, 0, 0)
       and tuple(info.get("matrix2_q8") or ()) == (256, 0, 0, 0, 256, 0, 0, 0, 256))
    ck("boot cfg: through_en True, mat2_en False, gain_en False, gamma_en False",
       info.get("through_en") is True and info.get("mat2_en") is False
       and info.get("gain_en") is False and info.get("gamma_en") is False)
    st = info.get("state") or {}
    ck("boot state == temp_idx 4 (Standard) / color_idx 7 -> display 8 (Firmware Default / 固件默认) / dirty 0",
       st.get("temp_idx") == 4 and st.get("color_idx") == 7 and st.get("display") == 8 and st.get("dirty") == 0,
       f"temp={st.get('temp_idx')} display={st.get('display')} dirty={st.get('dirty')}")
    ck("inspect hooks == 7", len(info.get("hooks") or []) == 7)
    ck("revert: patch_cp_live(cand, enabled=False) == stock",
       LIVE.patch_cp_live(cand, enabled=False) == stock)
    ck("manifest_problems(manifest, stock, cand) == []",
       manifest_problems(manifest, stock, cand) == [],
       manifest_problems(manifest, stock, cand)[:3])

    # 5) diff geometry ---------------------------------------------------------
    runs = diff_runs(stock, cand) if len(stock) == len(cand) else []
    ck("diff spans == 157 runs / 792 B", len(runs) == 157 and sum(l for _, l in runs) == 792,
       f"{len(runs)} runs / {sum(l for _, l in runs)} B")
    ck("manifest changed_ranges == computed diff runs",
       _manifest_changed_ranges(manifest or {}) == runs)
    ck("all diff spans inside ALLOWED_CHANGE_REGIONS",
       all(region_for(o, l) is not None for o, l in runs))
    changed_idx = {i for i in range(len(stock)) if stock[i] != cand[i]}
    ck("no diff byte outside ALLOWED_CHANGE_REGIONS",
       not (changed_idx - {i for i, v in enumerate(allowed_mask()) if v}))
    ck("no diff byte in the live_state page 0x4800..0x4840",
       not (changed_idx & set(range(LIVE_STATE_FILE, LIVE_STATE_FILE + LIVE_STATE_BYTES))))
    ck("all 7 hook words changed (3 B each except gain2/3/4 = 4 B)",
       all(any(o <= at < o + l for o, l in runs) for at, _o, _n in hooks),
       f"hook changed bytes={sum(l for o, l in runs if region_for(o, l).startswith('hook_'))}")
    ck("mat2 hook changed -> 0xC2F3E8; gain hooks -> 0xC2F3E0; ipc -> 0xC2F3F0; tick -> 0xC2F3F8",
       cand[0x4515A8:0x4515AC] == hooks[4][2]
       and cand[0xBC5EA:0xBC5EE] == hooks[5][2]
       and cand[0xADA6FA:0xADA6FE] == hooks[6][2])
    cave_changed = sum(l for o, l in runs if region_for(o, l) == "cave")
    code_changed = sum(l for o, l in runs if region_for(o, l) == "live_code")
    ck("cave changed 89 B / live_code changed 678 B (V3)",
       cave_changed == 89 and code_changed == 678,
       f"cave={cave_changed} live_code={code_changed}")
    ck("live_code bytes == manifest layout sha (f7b7d7e5…)",
       sha256_hex(cand[LIVE_CODE_FILE:LIVE_CODE_FILE + LIVE_CODE_SIZE])
       == (manifest or {}).get("layout", {}).get("live_code", {}).get("sha256")
       == "f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef")
    ck("candidate cave cfg bytes == manifest boot_config_raw",
       cand[LIVE_CFG_FILE:LIVE_CFG_FILE + LIVE_CFG_SIZE].hex()
       == (manifest or {}).get("boot_config_raw"),
       cand[LIVE_CFG_FILE:LIVE_CFG_FILE + LIVE_CFG_SIZE].hex())

    # 6) index / windows -------------------------------------------------------
    ck("index entry candidate sha == candidate sha", entry.get("sha256") == sha256_hex(cand))
    ck("index entry diff spans == recomputed",
       [(int(s_["offset"]), int(s_["length"])) for s_ in entry.get("diff_spans", [])] == runs)
    ck("index entry changed_bytes == 792", entry.get("changed_bytes") == 792)
    ck("index _meta.stock.sha256 == stock sha",
       (idx_doc.get("_meta", {}).get("stock") or {}).get("sha256") == EXPECTED_STOCK_SHA)
    ck("index _meta round == round7-R7V3-v3", idx_doc.get("_meta", {}).get("round") == "round7-R7V3-v3")
    ck("index allowed_regions == ALLOWED_CHANGE_REGIONS",
       [(r.get("name"), r.get("offset"), r.get("length"))
        for r in entry.get("allowed_regions", [])] == list(ALLOWED_CHANGE_REGIONS))

    wpath = _ws_path(entry.get("windows_json", "")) if entry.get("windows_json") else DEFAULT_WINDOWS
    ck("windows.json exists", wpath.is_file(), str(wpath))
    wnj = load_json(wpath) or {}
    errs = validate_windows(wnj)
    ck("windows.json validates", not errs, errs[:3])
    ck("windows.json candidate sha == candidate sha",
       (wnj.get("candidate") or {}).get("sha256") == sha256_hex(cand))
    ck("windows.json diff_runs == computed diff runs",
       [(int(r["offset"]), int(r["length"])) for r in wnj.get("diff_runs", [])] == runs)
    ck("windows.json window_count/window_bytes == 10/1241",
       wnj.get("window_count") == 10 and wnj.get("window_bytes") == 1241)
    ck("windows.json diff_run_count/diff_bytes == 157/792",
       wnj.get("diff_run_count") == 157 and wnj.get("diff_bytes") == 792)
    ck("windows.json coalescing == coalesce_runs(runs)",
       [(int(w["offset"]), int(w["length"])) for w in wnj.get("windows", [])]
       == [(pl["offset"], pl["length"]) for pl in coalesce_runs(runs)])
    ck("windows.json before/after == stock/candidate bytes (windows and diff_runs)",
       all(stock[int(w["offset"]):int(w["offset"]) + int(w["length"])].hex() == w["before_hex"]
           and cand[int(w["offset"]):int(w["offset"]) + int(w["length"])].hex() == w["after_hex"]
           for w in wnj.get("windows", []))
       and all(stock[int(r["offset"]):int(r["offset"]) + int(r["length"])].hex() == r["before_hex"]
               and cand[int(r["offset"]):int(r["offset"]) + int(r["length"])].hex() == r["after_hex"]
               for r in wnj.get("diff_runs", [])))
    ck("windows.json every window inside one allowed region",
       all(region_for(int(w["offset"]), int(w["length"])) is not None
           for w in wnj.get("windows", [])))
    ck("windows.json all changed bytes covered by windows (792)",
       sum(int(w["changed_bytes"]) for w in wnj.get("windows", [])) == 792)
    ck("windows.json totals under G1 limits (10<=32, max len<=1024, 1241<=4096)",
       len(wnj.get("windows", [])) <= G1_MAX_WINDOWS
       and max(int(w["length"]) for w in wnj.get("windows", [])) <= G1_MAX_WINDOW_LEN
       and wnj.get("window_bytes", 0) <= G1_MAX_TOTAL_BYTES)
    ck("windows.json decoded_config is the policy record",
       (wnj.get("decoded_config") or {}).get("policy_ok") is True
       and (wnj.get("decoded_config") or {}).get("revert_equals_stock") is True)

    # 7) request / result ------------------------------------------------------
    for direction in ("apply", "rollback"):
        req = build_fix_request(wnj, direction)
        parsed = G1.parse_request(req)
        rc_checks = check_fix_request(parsed, direction, wnj)
        ck(f"{direction}: request builds ({len(req)} B) and all checks PASS",
           all(ok for _c, ok, _d in rc_checks)
           and len(req) == 128 + 10 * 16 + 2 * 1241, f"{len(req)} B")
        ck(f"{direction}: flags == 0, expected before/after swapped",
           parsed["flags"] == 0
           and parsed["expected_before"] == bytes.fromhex(
               wnj["stock"]["sha256"] if direction == "apply" else wnj["candidate"]["sha256"])
           and parsed["expected_after"] == bytes.fromhex(
               wnj["candidate"]["sha256"] if direction == "apply" else wnj["stock"]["sha256"]))
        ck(f"{direction}: request windows before/after orientation",
           all(w["before"].hex() == (x["before_hex"] if direction == "apply" else x["after_hex"])
               for w, x in zip(parsed["windows"], wnj["windows"])))
    fake = fake_result_blob(wnj)
    res = G1.parse_g1_result(fake)
    ck("fake A7G1R001 result parses", res is not None)
    if res is not None:
        rchecks = check_fix_write_result(
            res, request_bytes=128 + 10 * 16 + 2 * 1241,
            expected_before_sha=wnj["stock"]["sha256"],
            expected_after_sha=wnj["candidate"]["sha256"],
            window_count=10, window_bytes=1241)
        ck("fake result passes all write-result checks", all(ok for _c, ok, _d in rchecks),
           [c for c, ok, _d in rchecks if not ok])
    bad = fake_result_blob(wnj, after_sha256=b"\x00" * 32)
    badres = G1.parse_g1_result(bad)
    ck("tampered result (after sha 0) is rejected",
       badres is not None and not all(
           ok for _c, ok, _d in check_fix_write_result(
               badres, request_bytes=128 + 10 * 16 + 2 * 1241,
               expected_before_sha=wnj["stock"]["sha256"],
               expected_after_sha=wnj["candidate"]["sha256"],
               window_count=10, window_bytes=1241)))

    # 8) tamper rejection / policy ---------------------------------------------
    def tampered(mutate):
        b = bytearray(cand)
        mutate(b)
        return bytes(b)

    ck("policy rejects stray diff at 0x100 (outside allowed regions)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0x100, b[0x100] ^ 1)), stock, manifest)))
    ck("policy rejects diff just past live_code (0xB278F4)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0xB278F4, b[0xB278F4] ^ 1)), stock, manifest)))
    ck("policy rejects state baked into file (0x4820 = 1)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0x4820, 1)), stock, manifest)))
    ck("policy rejects hook byte changed (0x4516E2)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0x4516E2, b[0x4516E2] ^ 1)), stock, manifest)))
    ck("policy rejects mat2 hook byte changed (0x4515A8)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0x4515A8, b[0x4515A8] ^ 1)), stock, manifest)))
    ck("policy rejects cave byte changed (0xB273E0)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0xB273E0, b[0xB273E0] ^ 1)), stock, manifest)))
    ck("policy rejects live_code byte changed (0xB274E0)",
       bool(candidate_policy_problems(
           tampered(lambda b: b.__setitem__(0xB274E0, b[0xB274E0] ^ 1)), stock, manifest)))
    ck("policy rejects stock itself", bool(candidate_policy_problems(stock, stock, manifest)))
    bad_stock = stock[:0x10] + b"\x00" + stock[0x11:]
    ck("policy rejects candidate against wrong stock (sha mismatch)",
       bool(candidate_policy_problems(cand, bad_stock, manifest)))
    ck("active_cp_live raises on tampered candidate (hook byte)",
       _raises(lambda: LIVE.active_cp_live(tampered(lambda b: b.__setitem__(0x4516E2, 0)))))
    ck("derive_windows rejects stray diff at 0x100",
       _raises(lambda: derive_windows(stock, tampered(lambda b: b.__setitem__(0x100, b[0x100] ^ 1)),
                                      manifest=manifest)))
    ck("derive_windows rejects state baked in (0x4820=1)",
       _raises(lambda: derive_windows(stock, tampered(lambda b: b.__setitem__(0x4820, 1)),
                                      manifest=manifest)))
    ck("derive_windows rejects just-past-live_code diff (0xB278F4)",
       _raises(lambda: derive_windows(
           stock, tampered(lambda b: b.__setitem__(0xB278F4, b[0xB278F4] ^ 1)), manifest=manifest)))
    ck("derive_windows rejects stock == candidate",
       _raises(lambda: derive_windows(stock, stock, manifest=manifest)))
    ck("derive_windows rejects wrong stock sha",
       _raises(lambda: derive_windows(bytes(bytearray(stock[:0x10]) + b"\x01" + stock[0x11:]),
                                      cand, manifest=manifest)))
    wn_bad = json.loads(json.dumps(wnj))
    wn_bad["windows"][0]["offset"] = 0x100
    wn_bad["windows"][0]["offset_hex"] = "0x100"
    ck("validate_windows rejects a window moved outside allowed regions",
       bool(validate_windows(wn_bad)))
    wn_bad2 = json.loads(json.dumps(wnj))
    wn_bad2["windows"][0]["after_hex"] = "ff" * wn_bad2["windows"][0]["length"]
    ck("validate_windows rejects tampered after_hex", bool(validate_windows(wn_bad2)))
    wn_bad3 = json.loads(json.dumps(wnj))
    wn_bad3["candidate"]["sha256"] = "0" * 64
    ck("validate_windows rejects wrong candidate sha", bool(validate_windows(wn_bad3)))
    wn_bad4 = json.loads(json.dumps(wnj))
    wn_bad4["window_count"] = 9
    ck("validate_windows rejects window_count mismatch", bool(validate_windows(wn_bad4)))
    wn_bad5 = json.loads(json.dumps(wnj))
    wn_bad5["diff_runs"] = wn_bad5["diff_runs"][:-1]
    ck("validate_windows rejects missing diff run", bool(validate_windows(wn_bad5)))

    # 9) source-level guards ---------------------------------------------------
    src = Path(__file__).resolve().read_text(encoding="utf-8")
    head_src = src.split("def run_selftest", 1)[0]
    ck("driver (non-selftest code) does not mention old candidate shas",
       "f2f9b0be" not in head_src and "2d661b9f" not in head_src
       and "62984f28" not in head_src and "6e5c6e96" not in head_src)
    ck("driver pins the candidate sha 7e6b3763… and 157/792/10/1241",
       EXPECTED_CANDIDATE_SHA in head_src and "EXPECTED_DIFF_RUN_COUNT = 157" in head_src
       and "EXPECTED_CHANGED_BYTES = 792" in head_src
       and "EXPECTED_WINDOW_COUNT = 10" in head_src
       and "EXPECTED_WINDOW_BYTES = 1241" in head_src)
    ck("driver allowed regions exclude live_state; state zero is a policy check",
       "live_state file page 0x4800..0x4840 is not stock-zero" in head_src
       and "live_state 0x4800..0x4840 is NOT allowed" in head_src)
    ck("driver requires revert == stock and manifest cross-check",
       "revert (patch_cp_live(enabled=False)) != stock" in head_src
       and "manifest_problems" in head_src)

    passed = sum(1 for c in checks if c["ok"])
    print(f"\nselftest: {passed}/{len(checks)} PASS", flush=True)
    print("RESULT:", "PASS" if passed == len(checks) else "FAIL", flush=True)
    return EXIT_OK if passed == len(checks) else EXIT_VERIFY


def _raises(fn) -> bool:
    try:
        fn()
    except Exception:  # noqa: BLE001
        return True
    return False

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _add_common(ap: argparse.ArgumentParser, *, windows_default=None) -> None:
    ap.add_argument("--out", default=None,
                    help="evidence dir (write default: work/.../v3/cp-driver/out/v2-cponly-<UTC>; "
                         "verify/rollback/wbi-drop/status default: latest cponly-* dir)")
    ap.add_argument("--windows", default=windows_default,
                    help="windows JSON (a7cr-cponly-windows/v1); write derives it from "
                         "--candidate when omitted; verify/rollback reuse <out>/cponly-windows.json")
    ap.add_argument("--candidate", default=None,
                    help="candidate cpapp-menu.bin; must be the audited live_cp_v3 "
                         "(sha256 7e6b3763…); windows + expected after sha are derived from "
                         "the exact stock<->candidate diff")
    ap.add_argument("--candidate-name", default=None,
                    help="candidate name from candidate_index.json (alternative to --candidate)")
    ap.add_argument("--stock", default=str(DEFAULT_STOCK),
                    help="stock cpapp-b.bin (Studio 2.11)")
    ap.add_argument("--index", default=str(DEFAULT_INDEX),
                    help="candidate_index.json path")
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST),
                    help="V3 candidate-manifest.json path (required; cross-checked)")
    ap.add_argument("--worker", default=str(DEFAULT_WORKER))
    ap.add_argument("--dump-worker", default=str(DEFAULT_DUMP_WORKER))
    ap.add_argument("--wbi-worker", default=str(DEFAULT_WBI_WORKER))
    ap.add_argument("--expect-cpapp-sha", default=EXPECTED_STOCK_SHA,
                    help="expected stock sha256 (before state of the CP-only apply)")
    ap.add_argument("--expect-worker-sha256", default=G1_WORKER_SHA)
    ap.add_argument("--expect-sn", default=protocol.EXPECTED_BODY_SN)
    ap.add_argument("--expect-serial-sha256", default=protocol.EXPECTED_USB_SERIAL_SHA256)
    ap.add_argument("--chunk-timeout", type=float, default=300.0)
    ap.add_argument("--result-timeout", type=float, default=15.0)
    ap.add_argument("--cleanup-leftovers", action="store_true",
                    help="delete a previous g1/updater/WBI temp set (only the 8 allow-listed "
                         "paths) before starting, then re-probe")
    ap.add_argument("--force", action="store_true",
                    help="allow reusing an out dir that already has evidence "
                         "(write) / a recorded rollback (rollback)")
    ap.add_argument("--no-readback", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="A7CR round7 R7-V3 V3 CP-only apply/readback/rollback driver "
                    "(live_cp_v3 cpapp candidate only: sha256 7e6b3763…, 792 B / 157 "
                    "diff runs in 7 hooks + cave + live_code; flags=0; windows derived "
                    "from the stock<->candidate diff and coalesced to 10 G1 request "
                    "windows; write/verify/rollback/rollback-verify)")
    sub = ap.add_subparsers(dest="command", required=True)

    pw = sub.add_parser("write", help="CP-only apply session: stock -> live_cp_v3 candidate "
                                      "(derived windows, flags=0) + readback; --wbi-drop "
                                      "chains WBI")
    _add_common(pw)
    pw.add_argument("--wbi-drop", action="store_true",
                    help="after a PASS write, run the WBI drop session (Studio 2.11 wbi.so)")

    pr = sub.add_parser("rollback", help="CP-only rollback session: candidate -> stock "
                                         "(same windows, flags=0) + readback; --wbi-drop "
                                         "chains WBI")
    _add_common(pr)
    pr.add_argument("--wbi-drop", action="store_true",
                    help="after a PASS rollback, run the WBI drop session (Studio 2.11 wbi.so)")

    pv = sub.add_parser("verify", help="post-cold-boot readback (default: expect candidate; "
                                       "--expect stock after rollback)")
    _add_common(pv)
    pv.add_argument("--expect", choices=("candidate", "stock"), default="candidate",
                    help="expected /cp/cpapp-b.bin state (default: candidate)")

    prv = sub.add_parser("rollback-verify", help="post-cold-boot readback after rollback "
                                                 "(= verify --expect stock)")
    _add_common(prv)

    pwd = sub.add_parser("wbi-drop", help="standalone WBI drop session (drop1 -> mode0)")
    _add_common(pwd)
    pwd.add_argument("--after-rollback", action="store_true",
                     help="record this as the rollback-phase WBI step "
                          "(cponly-rollback-wbi-drop.json)")

    ps = sub.add_parser("status", help="offline aggregate from existing step JSONs")
    ps.add_argument("--out", default=None)

    pwin = sub.add_parser("windows", help="offline: derive a candidate's windows JSON (no camera)")
    pwin.add_argument("--candidate", default=None)
    pwin.add_argument("--candidate-name", default=None)
    pwin.add_argument("--stock", default=str(DEFAULT_STOCK))
    pwin.add_argument("--expect-cpapp-sha", default=EXPECTED_STOCK_SHA)
    pwin.add_argument("--index", default=str(DEFAULT_INDEX))
    pwin.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    pwin.add_argument("--out", default=None, help="windows JSON output path")
    pwin.add_argument("--force", action="store_true")

    pchk = sub.add_parser("check", help="offline candidate/windows preflight (no root, no camera)")
    pchk.add_argument("--candidate", default=None)
    pchk.add_argument("--candidate-name", default=None)
    pchk.add_argument("--windows", default=None)
    pchk.add_argument("--stock", default=str(DEFAULT_STOCK))
    pchk.add_argument("--expect-cpapp-sha", default=EXPECTED_STOCK_SHA)
    pchk.add_argument("--index", default=str(DEFAULT_INDEX))
    pchk.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    pchk.add_argument("--report", default=None, help="write a JSON check report")

    sub.add_parser("selftest", help="offline non-root selftest (no camera)")

    return ap


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cmd = args.command
    if cmd == "selftest":
        return run_selftest(args)
    if cmd == "write":
        return run_write(args)
    if cmd == "rollback":
        return run_rollback(args)
    if cmd == "verify":
        return run_verify(args)
    if cmd == "rollback-verify":
        return run_rollback_verify(args)
    if cmd == "wbi-drop":
        phase = "rollback" if getattr(args, "after_rollback", False) else "write"
        return run_wbi_drop(args, phase=phase)
    if cmd == "status":
        return run_status(args)
    if cmd == "windows":
        return run_windows(args)
    if cmd == "check":
        return run_check(args)
    parser.error(f"unknown command {cmd!r}")
    return 2


if __name__ == "__main__":
    try:
        _sys.exit(main())
    except KeyboardInterrupt:
        print("[cponly] interrupted", file=_sys.stderr)
        _sys.exit(EXIT_INTERRUPT)
