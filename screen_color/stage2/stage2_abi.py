#!/usr/bin/env python3
"""stage2_abi.py — round7 V2-B stage2 AP writer: ABI constants + pure helpers.

Shared by stage2_driver.py, derive_stage2.py and the offline tests.  No camera
I/O, no root, no imports of work/live/orch here: this is the independent
protocol definition that mirrors a7apwrite_logic.h byte for byte.

round7/v2b/stage2 rebuild: the two UXC candidate shas/sizes are the V2-B UXC
(EN c810ec67… 158,964 B / ZH 611a4b73… 139,180 B) from
round7/v2b/live/out/studio211/uxc/; appFw candidate is unchanged (262977cd…).

Worker request  "A7S2W001": 128 B header + N*16 B window table + before blob +
                            after blob (see a7apwrite_logic.h).
Worker result   "A7S2R001": 256 B.

Target whitelist (target_id -> runtime path -> nflasha15 ext2 in-partition path):
    0 appfw   /usr/lib/appFw.so                              /lib/appFw.so
    1 uxc_en  /usr/share/app/string_english_func_j.uxc       /share/app/string_english_func_j.uxc
    2 uxc_zh  /usr/share/app/string_simplifiedchinese_func_j.uxc
                                                             /share/app/string_simplifiedchinese_func_j.uxc
"""
from __future__ import annotations

import hashlib
import struct
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# protocol constants (must match a7apwrite_logic.h)
# ---------------------------------------------------------------------------
REQ_MAGIC = b"A7S2W001"
RES_MAGIC = b"A7S2R001"
HDR_SIZE = 128
ENTRY_SIZE = 16
RES_SIZE = 256
MAX_WINDOWS = 64
MAX_WINDOW_LEN = 65536
MAX_TOTAL_BYTES = 65536
REQ_BUF_CAP = 65536
MAX_FILE_SIZE = 268435456
MAX_REQUEST_HOST = 65517  # cmd16 data cap (65520 - 3 prefix bytes)

MODE_VERIFY_ONLY = 0
MODE_WRITE = 1

FLAG_ZERO_CHANGE = 1
FLAG_KNOWN_MASK = 1

TARGET_APPFW = 0
TARGET_UXC_EN = 1
TARGET_UXC_ZH = 2

# header offsets
REQ_OFF_MAGIC = 0
REQ_OFF_VERSION = 8
REQ_OFF_MODE = 12
REQ_OFF_TARGET = 16
REQ_OFF_FLAGS = 20
REQ_OFF_WINDOW_COUNT = 24
REQ_OFF_TOTAL_BEFORE = 28
REQ_OFF_TOTAL_AFTER = 32
REQ_OFF_FILE_SIZE_BEFORE = 40
REQ_OFF_FILE_SIZE_AFTER = 48
REQ_OFF_BODY_FNV = 56
REQ_OFF_EXPECT_BEFORE = 64
REQ_OFF_EXPECT_AFTER = 96

# result offsets
RES_OFF = {
    "version": 8,
    "phase": 12,
    "status": 16,
    "mode": 20,
    "target_id": 24,
    "flags": 28,
    "window_count": 32,
    "window_before_bytes": 36,
    "window_after_bytes": 40,
    "writes": 44,
    "readback_windows_ok": 48,
    "readback_bytes": 52,
    "rollback_status": 56,
    "rollback_windows_ok": 60,
    "errno_value": 64,
    "request_bytes": 68,
    "file_size_before": 72,
    "file_size_after": 80,
    "inode": 88,
    "euid": 96,
    "pid": 104,
    "zero_change": 112,
    "cleanup_status": 116,
    "st_blocks_after": 120,
    "before_sha256": 128,
    "after_sha256": 160,
    "expected_before_sha256": 192,
    "expected_after_sha256": 224,
}
RES_STRUCT = struct.Struct(
    "<8s" + "I" * 16 + "Q" * 5 + "IIQ" + "32s" * 4
)
assert RES_STRUCT.size == RES_SIZE, RES_STRUCT.size

# worker phases
PHASE_START = 0
PHASE_REQ_READ = 1
PHASE_FILE_OPEN = 2
PHASE_BEFORE_SHA = 3
PHASE_BEFORE_WINDOWS = 4
PHASE_WRITE = 5
PHASE_FSYNC = 6
PHASE_READBACK = 7
PHASE_AFTER_SHA = 8
PHASE_ROLLBACK = 9
PHASE_DONE = 10
PHASE_REMOUNT_RW = 11
PHASE_REMOUNT_RO = 12

# worker status codes (0 = OK)
ST_OK = 0
ST_ERR_REQ_READ = 1
ST_ERR_MAGIC = 2
ST_ERR_VERSION = 3
ST_ERR_PARAM = 4
ST_ERR_ZERO_CHANGE = 5
ST_ERR_OPEN = 6
ST_ERR_STAT = 7
ST_ERR_FILE_SIZE = 8
ST_ERR_BEFORE_SHA = 9
ST_ERR_WINDOW_BEFORE = 10
ST_ERR_PREAD = 11
ST_ERR_PWRITE = 12
ST_ERR_FSYNC = 13
ST_ERR_WINDOW_READBACK = 14
ST_ERR_AFTER_SHA = 15
ST_ERR_INODE = 16
ST_ERR_ROLLBACK = 17
ST_ERR_EUID = 18
ST_ERR_TARGET = 19
ST_ERR_TRUNCATE = 20
ST_ERR_SIZE_AFTER = 21
# stage2-remount (a7apwrite_remount.h)
ST_ERR_REMOUNT_RW = 22
ST_ERR_REMOUNT_RO = 23

STATUS_NAMES = {
    0: "OK", 1: "REQ_READ", 2: "MAGIC", 3: "VERSION", 4: "PARAM",
    5: "ZERO_CHANGE", 6: "OPEN", 7: "STAT", 8: "FILE_SIZE",
    9: "BEFORE_SHA", 10: "WINDOW_BEFORE", 11: "PREAD", 12: "PWRITE",
    13: "FSYNC", 14: "WINDOW_READBACK", 15: "AFTER_SHA", 16: "INODE",
    17: "ROLLBACK", 18: "EUID", 19: "TARGET", 20: "TRUNCATE",
    21: "SIZE_AFTER", 22: "REMOUNT_RW", 23: "REMOUNT_RO",
}

# ---------------------------------------------------------------------------
# the three target files (whitelist)
# ---------------------------------------------------------------------------
TARGETS = {
    "appfw": {
        "name": "appfw", "target_id": TARGET_APPFW,
        "runtime_path": "/usr/lib/appFw.so",
        "partition_path": "/lib/appFw.so",
        "inode": 171602,
        # ext2: 97,618 data blocks (+385 indirect metadata); 196,006 i_blocks
        # sectors. Size does not change -> no allocation.
        "ext2_data_blocks": 97618,
        "ext2_data_blocks_after": 97618,
        "ext2_needs_new_block": False,
        "i_blocks_sectors": 196006,
        "i_blocks_sectors_expected_after": 196006,
        "stock_size": 99960744,
        "stock_sha256": "10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a",
        "studio211_candidate_sha256": "262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c",
        "golden201_candidate_sha256": "205b129735a3c983482a83fbfa78a60ea2661e3593fa614f772fc0e745cd2288",
    },
    "uxc_en": {
        "name": "uxc_en", "target_id": TARGET_UXC_EN,
        "runtime_path": "/usr/share/app/string_english_func_j.uxc",
        "partition_path": "/share/app/string_english_func_j.uxc",
        "inode": 83866,
        "stock_size": 158100,
        "stock_sha256": "9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec",
        # round7 V2-B output (work/screencolor-port/round7/v2b/live/out/studio211/uxc/...)
        "candidate_sha256": "c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd",
        "candidate_size": 158964,
        # ext2 (dump inode 83866; 1024 B blocks): 12 direct + 143 indirect data blocks.
        # 158,100 B -> 155 blocks; 158,964 B -> 156 blocks => ftruncate() must
        # ALLOCATE 1 new data block (free blocks in nflasha15: 59,908; inode
        # group 41 has 6,144 free).  i_blocks 312 sectors = 155 data + 1 indirect.
        "ext2_data_blocks": 155,
        "ext2_data_blocks_after": 156,
        "ext2_needs_new_block": True,
        "i_blocks_sectors": 312,
        "i_blocks_sectors_expected_after": 314,
    },
    "uxc_zh": {
        "name": "uxc_zh", "target_id": TARGET_UXC_ZH,
        "runtime_path": "/usr/share/app/string_simplifiedchinese_func_j.uxc",
        "partition_path": "/share/app/string_simplifiedchinese_func_j.uxc",
        "inode": 83647,
        "stock_size": 138300,
        "stock_sha256": "35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2",
        # round7 V2-B output (work/screencolor-port/round7/v2b/live/out/studio211/uxc/...)
        "candidate_sha256": "611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925",
        "candidate_size": 139180,
        # ext2 (dump inode 83647; 1024 B blocks): 12 direct + 124 indirect data blocks.
        # 138,300 B -> 136 blocks; 139,180 B -> 136 blocks => NO new allocation needed.
        # i_blocks 274 sectors = 136 data + 1 indirect.
        "ext2_data_blocks": 136,
        "ext2_data_blocks_after": 136,
        "ext2_needs_new_block": False,
        "i_blocks_sectors": 274,
        "i_blocks_sectors_expected_after": 274,
    },
}

TARGET_ORDER = ("appfw", "uxc_en", "uxc_zh")

# partition-level facts (Studio 2.11 dump, 2026-12-17)
NFLASHA15_SIZE = 807403520
NFLASHA15_DEV = "/dev/cnflasha15"
NFLASHA15_PART = "nflasha15"

# worker + auxiliary payload hashes
DUMP_WORKER_SHA = "593c89e56215c1f5ddeea2a8082d98d607f5745ea812d60f77b7f90fa158042f"
WBI_WORKER_SHA = "e8b98ff570c92e4e06ce8b70d4fdc2ecfc7af6dbba3228be35df92eb210044c4"
WBI_REQUEST = struct.pack("<8sII", b"A7WBI001", 1, 0)
WBI_RESULT_MAGIC = b"A7WBR001"
WBI_RESULT_SIZE = 192

# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fnv1a32(data: bytes) -> int:
    h = 2166136261
    for b in data:
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return h


# ---------------------------------------------------------------------------
# window derivation: sparse before/after windows, incl. grow / shrink edges
# ---------------------------------------------------------------------------
def _find_spans(a: bytes, b: bytes) -> list[tuple[int, int]]:
    """Maximal runs [off, len) where a and b differ, over their common length."""
    n = min(len(a), len(b))
    spans: list[tuple[int, int]] = []
    BLOCK = 1 << 20
    i = 0
    while i < n:
        j = min(n, i + BLOCK)
        if a[i:j] == b[i:j]:
            i = j
            continue
        # find first/last difference inside this block
        # (python-level loop only over the differing block)
        k = i
        # locate first mismatch
        while k < j and a[k] == b[k]:
            k += 1
        m = j
        while m > k and a[m - 1] == b[m - 1]:
            m -= 1
        # now scan k..m for runs
        p = k
        while p < m:
            if a[p] != b[p]:
                q = p + 1
                while q < m and a[q] != b[q]:
                    q += 1
                # merge with previous span if adjacent
                if spans and spans[-1][0] + spans[-1][1] == p:
                    spans[-1] = (spans[-1][0], q - spans[-1][0])
                else:
                    spans.append((p, q - p))
                p = q
            else:
                p += 1
        i = j
    return spans


def derive_windows(before: bytes, after: bytes, *,
                   gap: int = 0) -> list[dict]:
    """Derive sparse windows transforming `before` into `after` (any sizes).

    Each window dict: {"offset", "before": bytes, "after": bytes}.
    - equal-size edits: before_len == after_len (sizes at same offset)
    - grow: an extra append window at old EOF (before_len == 0, after_len == tail)
    - shrink: an extra truncate window at new EOF (before_len == tail, after_len == 0)
    `gap` merges diff runs separated by <= gap identical bytes (0 = exact runs).
    """
    n = min(len(before), len(after))
    spans = _find_spans(before, after)
    if gap and len(spans) > 1:
        merged = [list(spans[0])]
        for off, ln in spans[1:]:
            if off - (merged[-1][0] + merged[-1][1]) <= gap:
                merged[-1][1] = off + ln - merged[-1][0]
            else:
                merged.append([off, ln])
        spans = [(o, l) for o, l in merged]
    wins: list[dict] = []
    for off, ln in spans:
        wins.append({"offset": off, "before": before[off:off + ln],
                     "after": after[off:off + ln]})
    if len(after) > len(before):
        tail = after[len(before):]
        if wins and wins[-1]["offset"] + len(wins[-1]["before"]) == len(before):
            last = wins[-1]
            last["after"] = last["after"] + tail
        else:
            wins.append({"offset": len(before), "before": b"", "after": tail})
    elif len(before) > len(after):
        tail = before[len(after):]
        if wins and wins[-1]["offset"] + len(wins[-1]["before"]) == len(after):
            last = wins[-1]
            last["before"] = last["before"] + tail
        else:
            wins.append({"offset": len(after), "before": tail, "after": b""})
    return wins


def apply_windows(base: bytes, wins: list[dict], target_size: int | None = None) -> bytes:
    """Replay a window list on `base` (test/derivation helper).

    Writes every window's after bytes at its offset, then resizes to
    target_size (default: the implied length: base length adjusted by the
    append/truncate windows)."""
    b = bytearray(base)
    for w in wins:
        off = w["offset"]
        a = w["after"]
        b[off:off + len(a)] = a
    if target_size is None:
        target_size = len(base)
        for w in wins:
            if len(w["before"]) == 0:
                target_size = max(target_size, w["offset"] + len(w["after"]))
            elif len(w["after"]) == 0:
                target_size = min(target_size, w["offset"])
    if len(b) > target_size:
        del b[target_size:]
    elif len(b) < target_size:
        b.extend(b"\x00" * (target_size - len(b)))
    return bytes(b)


def reverse_windows(windows: list[dict]) -> list[dict]:
    """Swap before<->after (install -> rollback), same offsets."""
    return [{"offset": w["offset"], "before": w["after"], "after": w["before"]}
            for w in windows]


def zero_change_windows(windows: list[dict], stock: bytes) -> list[dict]:
    """Same-bytes write back: only windows fully inside the stock file; after=before."""
    out = []
    for w in windows:
        off = w["offset"]
        ln = len(w["before"])
        if ln == 0:
            continue  # append window: cannot be written in a zero-change drill
        if off + ln > len(stock):
            continue
        b = stock[off:off + ln]
        out.append({"offset": off, "before": b, "after": b})
    return out


# ---------------------------------------------------------------------------
# windows <-> JSON
# ---------------------------------------------------------------------------
def windows_to_json(wins: list[dict], *, target: str, variant: str,
                    direction: str, before_sha: str, after_sha: str,
                    before_size: int, after_size: int,
                    flags: int, stock_sha: str | None = None,
                    candidate_sha: str | None = None,
                    sources: dict | None = None) -> dict:
    meta = TARGETS[target]
    rows = []
    for i, w in enumerate(wins):
        b, a = w["before"], w["after"]
        rows.append({
            "index": i,
            "offset": w["offset"],
            "offset_hex": hex(w["offset"]),
            "before_len": len(b),
            "after_len": len(a),
            "before_hex": b.hex(),
            "after_hex": a.hex(),
            "before_sha256": sha256_hex(b),
            "after_sha256": sha256_hex(a),
        })
    out = {
        "schema": "a7cr-s2-windows/v1",
        "target": target,
        "target_id": meta["target_id"],
        "runtime_path": meta["runtime_path"],
        "partition_path": meta["partition_path"],
        "variant": variant,
        "direction": direction,
        "flags": flags,
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "before_size": before_size,
        "after_size": after_size,
        "stock_sha256": stock_sha,
        "candidate_sha256": candidate_sha,
        "window_count": len(rows),
        "before_bytes": sum(r["before_len"] for r in rows),
        "after_bytes": sum(r["after_len"] for r in rows),
        "changed_bytes": sum(r["before_len"] for r in rows
                             if r["before_hex"] != r["after_hex"]),
        "appended_bytes": max(0, after_size - before_size),
        "truncated_bytes": max(0, before_size - after_size),
        "sources": sources or {},
        "windows": rows,
    }
    return out


def windows_from_json(doc: dict) -> list[tuple[int, bytes, bytes]]:
    """Return [(offset, before_bytes, after_bytes)] from a windows JSON."""
    return [(int(w["offset"]), bytes.fromhex(w["before_hex"]),
             bytes.fromhex(w["after_hex"])) for w in doc["windows"]]


def validate_windows_doc(doc: dict) -> list[str]:
    """Pure structural validation of a windows JSON; returns error strings."""
    errs: list[str] = []
    if doc.get("schema") != "a7cr-s2-windows/v1":
        errs.append("schema")
    tgt = doc.get("target")
    if tgt not in TARGETS:
        errs.append(f"target {tgt!r}")
        return errs
    meta = TARGETS[tgt]
    if doc.get("target_id") != meta["target_id"]:
        errs.append("target_id")
    if doc.get("before_sha256") is None or doc.get("after_sha256") is None:
        errs.append("sha missing")
    ws = doc.get("windows") or []
    if not (1 <= len(ws) <= MAX_WINDOWS):
        errs.append(f"window_count {len(ws)}")
    fb, fa = int(doc.get("before_size", 0)), int(doc.get("after_size", 0))
    sb = sa = 0
    spans_b: list[tuple[int, int]] = []
    spans_a: list[tuple[int, int]] = []
    for i, w in enumerate(ws):
        off = int(w["offset"])
        b = bytes.fromhex(w["before_hex"])
        a = bytes.fromhex(w["after_hex"])
        if len(b) > MAX_WINDOW_LEN or len(a) > MAX_WINDOW_LEN:
            errs.append(f"w{i} too long")
        if len(b) == 0 and len(a) == 0:
            errs.append(f"w{i} empty")
        if off + len(b) > fb or off + len(a) > fa:
            errs.append(f"w{i} out of range")
        if sha256_hex(b) != w.get("before_sha256"):
            errs.append(f"w{i} before sha")
        if sha256_hex(a) != w.get("after_sha256"):
            errs.append(f"w{i} after sha")
        for spans, o, l in ((spans_b, off, len(b)), (spans_a, off, len(a))):
            if l:
                for o2, l2 in spans:
                    if o < o2 + l2 and o2 < o + l:
                        errs.append(f"w{i} overlap")
                spans.append((o, l))
        sb += len(b)
        sa += len(a)
    if sb != doc.get("before_bytes"):
        errs.append("before_bytes total")
    if sa != doc.get("after_bytes"):
        errs.append("after_bytes total")
    if sb > MAX_TOTAL_BYTES or sa > MAX_TOTAL_BYTES:
        errs.append("blob too big")

    def covered(spans, lo, hi):
        cur = lo
        while cur < hi:
            best = cur
            for o, l in spans:
                if o <= cur and o + l > best:
                    best = o + l
            if best <= cur:
                return False
            cur = best
        return True

    if fa > fb and not covered(spans_a, fb, fa):
        errs.append("growth area not covered")
    if fb > fa and not covered(spans_b, fa, fb):
        errs.append("shrink area not covered")
    if doc.get("flags", 0) & FLAG_ZERO_CHANGE:
        if fb != fa or doc.get("before_sha256") != doc.get("after_sha256"):
            errs.append("zero-change sha/size")
        for i, w in enumerate(ws):
            if w["before_hex"] != w["after_hex"]:
                errs.append(f"w{i} zero-change bytes")
    return errs


# ---------------------------------------------------------------------------
# request build / parse
# ---------------------------------------------------------------------------
def build_request(*, target_id: int, windows: list[tuple[int, bytes, bytes]],
                  file_size_before: int, file_size_after: int,
                  expect_before_sha: str, expect_after_sha: str,
                  mode: int = MODE_WRITE, flags: int = 0) -> bytes:
    """Build a full "A7S2W001" request blob.

    windows: list of (offset, before_bytes, after_bytes).
    Raises ValueError if the request would violate the worker's own limits
    (so the driver never builds something the worker rejects on camera except
    when a test deliberately does so with allow_invalid).
    """
    n = len(windows)
    if not (1 <= n <= MAX_WINDOWS):
        raise ValueError(f"window_count {n} out of range")
    total_before = sum(len(b) for _, b, _ in windows)
    total_after = sum(len(a) for _, _, a in windows)
    if not (0 < total_before <= MAX_TOTAL_BYTES):
        raise ValueError(f"total_before {total_before}")
    if not (0 < total_after <= MAX_TOTAL_BYTES):
        raise ValueError(f"total_after {total_after}")
    body = bytearray()
    for off, b, a in windows:
        body += struct.pack("<QII", off, len(b), len(a))
    for _, b, _ in windows:
        body += b
    for _, _, a in windows:
        body += a

    hdr = bytearray(HDR_SIZE)
    hdr[0:8] = REQ_MAGIC
    struct.pack_into("<I", hdr, REQ_OFF_VERSION, 1)
    struct.pack_into("<I", hdr, REQ_OFF_MODE, mode)
    struct.pack_into("<I", hdr, REQ_OFF_TARGET, target_id)
    struct.pack_into("<I", hdr, REQ_OFF_FLAGS, flags)
    struct.pack_into("<I", hdr, REQ_OFF_WINDOW_COUNT, n)
    struct.pack_into("<I", hdr, REQ_OFF_TOTAL_BEFORE, total_before)
    struct.pack_into("<I", hdr, REQ_OFF_TOTAL_AFTER, total_after)
    struct.pack_into("<Q", hdr, REQ_OFF_FILE_SIZE_BEFORE, file_size_before)
    struct.pack_into("<Q", hdr, REQ_OFF_FILE_SIZE_AFTER, file_size_after)
    struct.pack_into("<I", hdr, REQ_OFF_BODY_FNV, fnv1a32(bytes(body)))
    hdr[REQ_OFF_EXPECT_BEFORE:REQ_OFF_EXPECT_BEFORE + 32] = bytes.fromhex(expect_before_sha)
    hdr[REQ_OFF_EXPECT_AFTER:REQ_OFF_EXPECT_AFTER + 32] = bytes.fromhex(expect_after_sha)
    return bytes(hdr) + bytes(body)


def parse_request(raw: bytes) -> dict:
    """Strict parser mirroring a7ap_req_parse (raises ValueError on any invalidity)."""
    if len(raw) < HDR_SIZE:
        raise ValueError("short header")
    if raw[:8] != REQ_MAGIC:
        raise ValueError("magic")
    ver, mode, target, flags, n, tb, ta = struct.unpack_from("<IIIIIII", raw, 8)
    if ver != 1:
        raise ValueError("version")
    if mode not in (MODE_VERIFY_ONLY, MODE_WRITE):
        raise ValueError("mode")
    if target >= len(TARGETS):
        raise ValueError("target")
    if flags & ~FLAG_KNOWN_MASK:
        raise ValueError("flags")
    if not (1 <= n <= MAX_WINDOWS):
        raise ValueError("window_count")
    if not (0 < tb <= MAX_TOTAL_BYTES) or not (0 < ta <= MAX_TOTAL_BYTES):
        raise ValueError("totals")
    fb, fa = struct.unpack_from("<QQ", raw, REQ_OFF_FILE_SIZE_BEFORE)
    if not (0 < fb <= MAX_FILE_SIZE) or not (0 < fa <= MAX_FILE_SIZE):
        raise ValueError("file sizes")
    if raw[36:40] != b"\0\0\0\0" or raw[60:64] != b"\0\0\0\0":
        raise ValueError("reserved")
    if len(raw) != HDR_SIZE + n * ENTRY_SIZE + tb + ta:
        raise ValueError("length")
    if struct.unpack_from("<I", raw, REQ_OFF_BODY_FNV)[0] != fnv1a32(raw[HDR_SIZE:]):
        raise ValueError("body fnv")
    table = HDR_SIZE
    before_off = HDR_SIZE + n * ENTRY_SIZE
    after_off = before_off + tb
    eb = ea = 0
    wins = []
    for i in range(n):
        off, bl, al = struct.unpack_from("<QII", raw, table + i * ENTRY_SIZE)
        if bl == 0 and al == 0:
            raise ValueError(f"w{i} empty")
        if bl > MAX_WINDOW_LEN or al > MAX_WINDOW_LEN:
            raise ValueError(f"w{i} too long")
        if off + bl > fb or off + al > fa:
            raise ValueError(f"w{i} range")
        b = raw[before_off + eb:before_off + eb + bl]
        a = raw[after_off + ea:after_off + ea + al]
        wins.append({"index": i, "offset": off, "before": b, "after": a})
        eb += bl
        ea += al
    if eb != tb or ea != ta:
        raise ValueError("blob totals")
    if flags & FLAG_ZERO_CHANGE:
        if fa != fb or raw[64:96] != raw[96:128]:
            raise ValueError("zero-change sha/size")
        for i, w in enumerate(wins):
            if w["before"] != w["after"]:
                raise ValueError(f"w{i} zero-change bytes")
    return {
        "mode": mode, "target_id": target, "flags": flags,
        "window_count": n, "total_before": tb, "total_after": ta,
        "file_size_before": fb, "file_size_after": fa,
        "expect_before_sha256": raw[64:96].hex(),
        "expect_after_sha256": raw[96:128].hex(),
        "windows": wins,
        "bytes": len(raw),
    }


# ---------------------------------------------------------------------------
# stage2-remount: /usr remount report  "A7S2M001" (896 B)
#
# Written by a7apwrite.so (kind=1, write mode) and a7remountprobe.so (kind=0)
# to /tmp/jiritsu/a7cr.s2.remount BEFORE the A7S2R001 result, so the driver
# sees it as soon as the result exists.  The 256 B write result is unchanged.
# Offsets mirror a7apwrite_remount.h byte for byte.
# ---------------------------------------------------------------------------
RM_MAGIC = b"A7S2M001"
RM_SIZE = 896
RM_VERSION = 1
RM_KIND_PROBE = 0
RM_KIND_WRITE = 1

RM_ST_OK = 0
RM_ST_NOT_ATTEMPTED = 1
RM_ST_MOUNTS_UNREADABLE = 2
RM_ST_USR_NOT_FOUND = 3
RM_ST_RW_FAILED = 4
RM_ST_RW_VERIFY_FAILED = 5
RM_ST_RO_FAILED = 6
RM_ST_RO_VERIFY_FAILED = 7
RM_ST_BAD_REQUEST = 8
RM_ST_EUID = 9
RM_ST_OPEN_RW_FAILED = 10
RM_ST_OPEN_RO_UNEXPECTED = 11

RM_STATUS_NAMES = {
    0: "OK", 1: "NOT_ATTEMPTED", 2: "MOUNTS_UNREADABLE", 3: "USR_NOT_FOUND",
    4: "RW_FAILED", 5: "RW_VERIFY_FAILED", 6: "RO_FAILED",
    7: "RO_VERIFY_FAILED", 8: "BAD_REQUEST", 9: "EUID",
    10: "OPEN_RW_FAILED", 11: "OPEN_RO_UNEXPECTED",
}

RM_OFF = {
    "version": 8, "kind": 12, "status": 16, "target_id": 20, "mode": 24,
    "phase": 28,
    "usr_found": 32, "initial_ro": 36,
    "rw_attempted": 40, "rw_errno": 44, "rw_verified": 48,
    "ro_attempted": 52, "ro_errno": 56, "ro_verified": 60,
    "rw_flags": 64, "ro_flags": 68,
    "mounts_read_errno": 72, "mounts_bytes": 76,
    "euid": 80, "pid": 84,
    "before_len": 88, "after_rw_len": 92, "after_ro_len": 96,
    "open_rw_attempted": 100, "open_rw_errno": 104,
    "open_ro_attempted": 108, "open_ro_errno": 112,
}
RM_LINE_OFF = {"before_line": 128, "after_rw_line": 384, "after_ro_line": 640}
RM_LINE_CAP = 256

RM_STRUCT = struct.Struct(
    "<8s" + "I" * 30 + "256s" + "256s" + "256s"
)
assert RM_STRUCT.size == RM_SIZE, RM_STRUCT.size

#: probe request written to /tmp/jiritsu/a7cr.s2.request by `remount-probe`
PROBE_REQ_MAGIC = b"A7RPW001"
PROBE_REQ_SIZE = 16
PROBE_REQ_VERSION = 1


def build_probe_request() -> bytes:
    return PROBE_REQ_MAGIC + struct.pack("<II", PROBE_REQ_VERSION, 0)


def mount_line_is_ro(line: str) -> bool:
    """True if the /proc/mounts line's option field (4th field) has token 'ro'."""
    parts = line.split()
    if len(parts) < 4:
        return False
    return "ro" in parts[3].split(",")


def parse_remount_report(raw: bytes) -> dict | None:
    """Parse an 896 B A7S2M001 remount report; None if structurally invalid."""
    if len(raw) != RM_SIZE or raw[:8] != RM_MAGIC:
        return None
    f = RM_STRUCT.unpack(raw)
    names = [
        "magic", "version", "kind", "status", "target_id", "mode", "phase",
        "usr_found", "initial_ro",
        "rw_attempted", "rw_errno", "rw_verified",
        "ro_attempted", "ro_errno", "ro_verified",
        "rw_flags", "ro_flags", "mounts_read_errno", "mounts_bytes",
        "euid", "pid",
        "before_len", "after_rw_len", "after_ro_len",
        "open_rw_attempted", "open_rw_errno",
        "open_ro_attempted", "open_ro_errno",
        "reserved0", "reserved1", "reserved2",
        "before_line", "after_rw_line", "after_ro_line",
    ]
    d = dict(zip(names, f))
    if d["version"] != RM_VERSION:
        return None
    for key in ("before_line", "after_rw_line", "after_ro_line"):
        l = d[key][:d[key.replace("_line", "_len")]]
        d[key] = l.split(b"\0", 1)[0].decode("ascii", "replace")
    d["status_name"] = RM_STATUS_NAMES.get(d["status"], "UNKNOWN")
    d["schema"] = "a7cr-s2-remount/v1"
    return d


def remount_digest(rep: dict) -> dict:
    """JSON-safe copy of a parsed remount report (magic bytes -> ascii)."""
    out = dict(rep)
    m = out.get("magic")
    if isinstance(m, (bytes, bytearray)):
        out["magic"] = m.decode("ascii", "replace")
    return out


def check_remount_report(rep: dict, *, kind: int, target_id: int | None = None,
                         mode: int | None = None, probe: bool | None = None
                         ) -> list[tuple[str, bool, str]]:
    """Contract checks for a remount report that claims a clean rw->ro cycle.

    `probe` defaults to (kind == RM_KIND_PROBE); for probe reports the extra
    O_RDWR-open capability fields are checked too.
    """
    if probe is None:
        probe = (kind == RM_KIND_PROBE)
    checks: list[tuple[str, bool, str]] = []

    def ck(cid, ok, detail=""):
        checks.append((cid, bool(ok), str(detail)))

    ck("remount_kind_matches", rep["kind"] == kind,
       f"kind={rep['kind']} expected={kind}")
    if target_id is not None:
        ck("remount_target_matches", rep["target_id"] == target_id,
           f"target_id={rep['target_id']} expected={target_id}")
    if mode is not None:
        ck("remount_mode_matches", rep["mode"] == mode,
           f"mode={rep['mode']} expected={mode}")
    ck("remount_status_ok", rep["status"] == RM_ST_OK,
       f"status={rep['status']} ({rep['status_name']}) "
       f"rw_errno={rep['rw_errno']} ro_errno={rep['ro_errno']}")
    ck("remount_usr_found", rep["usr_found"] == 1,
       f"usr_found={rep['usr_found']} mounts_bytes={rep['mounts_bytes']} "
       f"read_errno={rep['mounts_read_errno']}")
    ck("remount_rw_attempted", rep["rw_attempted"] == 1, rep["rw_attempted"])
    ck("remount_rw_errno_zero", rep["rw_errno"] == 0, rep["rw_errno"])
    ck("remount_rw_verified", rep["rw_verified"] == 1, rep["rw_verified"])
    ck("remount_ro_attempted", rep["ro_attempted"] == 1, rep["ro_attempted"])
    ck("remount_ro_errno_zero", rep["ro_errno"] == 0, rep["ro_errno"])
    ck("remount_ro_verified", rep["ro_verified"] == 1, rep["ro_verified"])
    ck("remount_before_line_ro", mount_line_is_ro(rep["before_line"]),
       rep["before_line"])
    ck("remount_after_rw_line_rw",
       bool(rep["after_rw_line"]) and not mount_line_is_ro(rep["after_rw_line"]),
       rep["after_rw_line"])
    ck("remount_after_ro_line_ro", mount_line_is_ro(rep["after_ro_line"]),
       rep["after_ro_line"])
    ck("remount_euid_root", rep["euid"] == 0 and rep["pid"] > 0,
       f"euid={rep['euid']} pid={rep['pid']}")
    if probe:
        ck("remount_probe_open_rw_ok",
           rep["open_rw_attempted"] == 1 and rep["open_rw_errno"] == 0,
           f"attempted={rep['open_rw_attempted']} errno={rep['open_rw_errno']}")
        ck("remount_probe_open_ro_erofs",
           rep["open_ro_attempted"] == 1 and rep["open_ro_errno"] == 30,
           f"attempted={rep['open_ro_attempted']} errno={rep['open_ro_errno']} "
           f"(expect 30 EROFS)")
    else:
        ck("remount_write_no_open_probe",
           rep["open_rw_attempted"] == 0 and rep["open_ro_attempted"] == 0,
           f"{rep['open_rw_attempted']}/{rep['open_ro_attempted']}")
    return checks


# ---------------------------------------------------------------------------
# result parse / checks
# ---------------------------------------------------------------------------
def parse_result(raw: bytes) -> dict | None:
    if len(raw) != RES_SIZE or raw[:8] != RES_MAGIC:
        return None
    f = RES_STRUCT.unpack(raw)
    (magic, version, phase, status, mode, target_id, flags, wc, wbb, wab,
     writes, rbw, rbb, rb_status, rb_win, errno_v, req_bytes, fsb, fsa,
     inode, euid, pid, zero_change, cleanup, st_blocks,
     before_sha, after_sha, exp_b, exp_a) = f
    if version != 1:
        return None
    return {
        "schema": "a7cr-s2-result/v1",
        "phase": phase,
        "phase_name": {
            0: "START", 1: "REQ_READ", 2: "FILE_OPEN", 3: "BEFORE_SHA",
            4: "BEFORE_WINDOWS", 5: "WRITE", 6: "FSYNC", 7: "READBACK",
            8: "AFTER_SHA", 9: "ROLLBACK", 10: "DONE",
            11: "REMOUNT_RW", 12: "REMOUNT_RO",
        }.get(phase, "?"),
        "status": status,
        "status_name": STATUS_NAMES.get(status, "UNKNOWN"),
        "mode": mode,
        "target_id": target_id,
        "flags": flags,
        "window_count": wc,
        "window_before_bytes": wbb,
        "window_after_bytes": wab,
        "writes": writes,
        "readback_windows_ok": rbw,
        "readback_bytes": rbb,
        "rollback_status": rb_status,
        "rollback_windows_ok": rb_win,
        "errno_value": errno_v,
        "request_bytes": req_bytes,
        "file_size_before": fsb,
        "file_size_after": fsa,
        "inode": inode,
        "euid": euid,
        "pid": pid,
        "zero_change": zero_change,
        "cleanup_status": cleanup,
        "st_blocks_after": st_blocks,
        "before_sha256": before_sha.hex(),
        "after_sha256": after_sha.hex(),
        "expected_before_sha256": exp_b.hex(),
        "expected_after_sha256": exp_a.hex(),
    }


def result_digest(res: dict) -> dict:
    return dict(res)


def check_write_result(res: dict, *, request_bytes: int, target: str,
                       window_count: int, window_before_bytes: int,
                       window_after_bytes: int,
                       expected_before_sha: str, expected_after_sha: str,
                       expected_after_size: int | None = None,
                       expected_writes: int | None = None,
                       zero_change: bool = False) -> list[tuple[str, bool, str]]:
    """Checks that a successful (status 0) write result satisfies the contract."""
    meta = TARGETS[target]
    checks: list[tuple[str, bool, str]] = []

    def ck(cid, ok, detail=""):
        checks.append((cid, bool(ok), str(detail)))

    ck("result_status_ok", res["status"] == 0,
       f"status={res['status']} ({res['status_name']}) errno={res['errno_value']}")
    ck("result_phase_done", res["phase"] == PHASE_DONE,
       f"phase={res['phase']} ({res['phase_name']})")
    ck("result_mode_write", res["mode"] == MODE_WRITE, res["mode"])
    ck("result_target_matches", res["target_id"] == meta["target_id"],
       f"target_id={res['target_id']} expected={meta['target_id']}")
    ck("result_window_count", res["window_count"] == window_count,
       f"{res['window_count']} vs {window_count}")
    ck("result_window_before_bytes",
       res["window_before_bytes"] == window_before_bytes,
       f"{res['window_before_bytes']} vs {window_before_bytes}")
    ck("result_window_after_bytes",
       res["window_after_bytes"] == window_after_bytes,
       f"{res['window_after_bytes']} vs {window_after_bytes}")
    if expected_writes is None:
        expected_writes = window_count
    ck("result_writes", res["writes"] == expected_writes,
       f"{res['writes']} vs {expected_writes}")
    ck("result_readback_windows_ok", res["readback_windows_ok"] == expected_writes,
       f"{res['readback_windows_ok']} vs {expected_writes}")
    ck("result_readback_bytes", res["readback_bytes"] == window_after_bytes,
       f"{res['readback_bytes']} vs {window_after_bytes}")
    ck("result_rollback_status_zero", res["rollback_status"] == 0,
       res["rollback_status"])
    ck("result_before_sha", res["before_sha256"] == expected_before_sha,
       res["before_sha256"])
    ck("result_after_sha", res["after_sha256"] == expected_after_sha,
       res["after_sha256"])
    ck("result_expected_shas",
       res["expected_before_sha256"] == expected_before_sha
       and res["expected_after_sha256"] == expected_after_sha, "")
    ck("result_zero_change_flag", res["zero_change"] == (1 if zero_change else 0),
       f"{res['zero_change']} vs {int(zero_change)}")
    ck("result_euid_root", res["euid"] == 0, res["euid"])
    if expected_after_size is not None:
        ck("result_file_size_after_matches", res["file_size_after"] == expected_after_size,
           f"{res['file_size_after']} vs {expected_after_size}")
    ck("result_request_bytes", res["request_bytes"] == request_bytes,
       f"{res['request_bytes']} vs {request_bytes}")
    return checks


__all__ = [n for n in dir() if not n.startswith("_")]
