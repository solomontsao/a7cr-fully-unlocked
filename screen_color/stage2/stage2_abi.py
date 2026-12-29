#!/usr/bin/env python3
"""stage2_abi.py — round7 R′ stage2 AP writer: ABI constants + pure helpers.

Shared by stage2_driver.py, derive_stage2.py and the offline tests.  No camera
I/O, no root, no imports of work/live/orch here: this is the independent
protocol definition that mirrors a7apwrite_logic.h byte for byte.

round7/rprime/stage2 rebuild (R8-C, R′): ONLY Studio 2.11 / variant
``studio211`` is supported (golden201 is intentionally absent — there is no
R′ appFw candidate for it).  Pins:
  * appFw candidate = V3 appFw (262977cd…) + Design R′ (38 B) =
    f7a1f651… (31 windows / 293 B vs stock 10eee311…; size unchanged).
  * UXC candidates = V3 UXC, byte-identical (EN fdee59ba… 158,972 B /
    ZH 39b84476… 139,172 B); R′ makes no UXC text change.
The R′ appFw candidate lives in round7/rprime/appfw/candidates/studio211/;
the UXC candidates live in round7/rprime/uxc/candidates/; stage2 carries its
own copies under candidates/ (sha-pinned below).

Worker request  "A7S2W001": 128 B header + N*16 B window table + before blob +
                            after blob (see a7apwrite_logic.h).
Worker result   "A7S2R001": 256 B.

Target whitelist (target_id -> runtime path -> nflasha15 ext2 in-partition path):
    0 appfw   /usr/lib/appFw.so                              /lib/appFw.so
    1 uxc_en  /usr/share/app/string_english_f.uxc       /share/app/string_english_f.uxc
    2 uxc_zh  /usr/share/app/string_simplifiedchinese_f.uxc
                                                             /share/app/string_simplifiedchinese_f.uxc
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
        # round7 V4 candidate = R' (f7a1f651…) + S-A true switch + _f menu labels/values:
        # 105 raw diff runs / 527 B vs stock -> coalesced to 64 windows / 697 B.
        # Only Studio 2.11; no golden201 V4.
        "candidate_sha256": "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2",
        "candidate_size": 99960744,
        "changed_bytes": 697,
        "window_count_install": 64,
        "window_count_rollback": 64,
        "window_count_zero_change": 64,
    },
    "uxc_en": {
        "name": "uxc_en", "target_id": TARGET_UXC_EN,
        "runtime_path": "/usr/share/app/string_english_f.uxc",
        "partition_path": "/share/app/string_english_f.uxc",
        "inode": 83666,
        "stock_size": 145660,
        "stock_sha256": "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd",
        # V4 `_f` UXC candidate: +31 labels (30 required + 1 spare), no other edits
        # (work/screencolor-port/round7/v4/uxc/candidates/uxc_f_en.uxc)
        "candidate_sha256": "818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7",
        "candidate_size": 146472,
        # ext2 (dump inode 83666; 1024 B blocks): 12 direct + 131 indirect data blocks.
        # 145,660 B -> 143 data blocks; 146,472 B -> 144 data blocks => ftruncate() must
        # ALLOCATE 1 new data block. i_blocks 288 sectors = 143 data + 1 indirect.
        "ext2_data_blocks": 143,
        "ext2_data_blocks_after": 144,
        "ext2_needs_new_block": True,
        "i_blocks_sectors": 288,
        "i_blocks_sectors_expected_after": 290,
    },
    "uxc_zh": {
        "name": "uxc_zh", "target_id": TARGET_UXC_ZH,
        "runtime_path": "/usr/share/app/string_simplifiedchinese_f.uxc",
        "partition_path": "/share/app/string_simplifiedchinese_f.uxc",
        "inode": 83657,
        "stock_size": 125912,
        "stock_sha256": "64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482",
        # V4 `_f` UXC candidate: +31 labels, no other edits
        # (work/screencolor-port/round7/v4/uxc/candidates/uxc_f_zh.uxc)
        "candidate_sha256": "37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4",
        "candidate_size": 126640,
        # ext2 (dump inode 83657; 1024 B blocks): 12 direct + 111 indirect data blocks.
        # 125,912 B -> 123 data blocks; 126,640 B -> 124 data blocks => ftruncate() must
        # ALLOCATE 1 new data block. i_blocks 248 sectors = 123 data + 1 indirect.
        "ext2_data_blocks": 123,
        "ext2_data_blocks_after": 124,
        "ext2_needs_new_block": True,
        "i_blocks_sectors": 248,
        "i_blocks_sectors_expected_after": 250,
    },
}

TARGET_ORDER = ("appfw", "uxc_en", "uxc_zh")

# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# V4 appFw window geometry (stock -> candidate), pinned for the re-pin.
# V4 has 105 maximal diff runs (527 B) vs stock. Stage2 allows at most 64
# windows, so runs are coalesced deterministically by repeatedly merging the
# smallest gap (tie: lower index) until 64 windows remain; window bytes 697 B
# (697 changed B; size unchanged).  The same 64 offsets are used for
# install / rollback / zero-change.
# ---------------------------------------------------------------------------
APPFW_RPRIME_SHA256 = "f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26"
APPFW_RPRIME_SIZE = 99960744
APPFW_V4_RAW_RUNS = 105
APPFW_V4_RAW_BYTES = 527
APPFW_V4_MAX_WINDOWS = 64
APPFW_V4_EXPECTED_WINDOWS = (
    (0xE34B80, 3), (0xE34B98, 3), (0xE34BB0, 3), (0xE34BC8, 1),
    (0xE34BE0, 1), (0x17B07CC, 8), (0x17B07FC, 272), (0x1C11EE0, 8),
    (0x1C11FD4, 8), (0x1C120C8, 8), (0x34C6628, 4), (0x51E3878, 1),
    (0x51E3958, 12), (0x51E3970, 12), (0x51E3988, 12), (0x59D9490, 11),
    (0x59D9548, 11), (0x59D9600, 11), (0x59D96B8, 11), (0x59D9770, 11),
    (0x59D9828, 11), (0x59D98E0, 11), (0x59E0C68, 12), (0x59E0CC0, 1),
    (0x59E0D20, 12), (0x59E0D78, 1), (0x59E0DD8, 12), (0x59E0E30, 1),
    (0x59E0E90, 12), (0x59E0EE8, 1), (0x59E0F48, 12), (0x59E0FA0, 1),
    (0x59E1000, 12), (0x59E1058, 1), (0x59E10B8, 12), (0x59E1110, 1),
    (0x59E1170, 12), (0x59E1228, 12), (0x59E1280, 1), (0x59E12E0, 12),
    (0x59E1338, 1), (0x59E1398, 12), (0x59E13F0, 1), (0x59E1450, 12),
    (0x59E14A8, 1), (0x59E1508, 12), (0x59E1560, 1), (0x59E15C0, 12),
    (0x59E1618, 1), (0x59E1678, 12), (0x59E16D0, 1), (0x5A1E260, 11),
    (0x5A1E2B8, 1), (0x5A1E319, 10), (0x5A1E370, 1), (0x5A213A0, 3),
    (0x5A213AC, 3), (0x5A2C3F8, 3), (0x5A2C404, 3), (0x5A2C44C, 1),
    (0x5A35248, 3), (0x5A35254, 3), (0x5A4A128, 1), (0x5A4A138, 27),
)
APPFW_EXPECTED_WINDOWS = APPFW_V4_EXPECTED_WINDOWS  # legacy alias
APPFW_V4_WINDOW_BYTES = 697
APPFW_V4_CHANGED_BYTES = 697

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


# ---------------------------------------------------------------------------
# V4 helper: coalesce sparse windows down to <= maxn windows (smallest gap first)
# ---------------------------------------------------------------------------
def coalesce_windows(windows: list[dict], stock: bytes, candidate: bytes,
                     maxn: int = APPFW_V4_MAX_WINDOWS) -> list[dict]:
    """Merge the smallest gaps of `windows` until at most `maxn` remain.

    `windows` are dicts with offset/before/after (bytes) as returned by
    derive_windows() on equal-size files.  Each merge extends the earlier window
    through the next one, pulling the gap bytes from stock/candidate.  Tie-break:
    lower window index.  Deterministic; requires stock/candidate same length.
    """
    wins = [dict(w) for w in windows]
    if len(stock) != len(candidate):
        raise ValueError("coalesce_windows requires equal-length stock/candidate")
    while len(wins) > maxn:
        gaps = []
        for i in range(len(wins) - 1):
            end = wins[i]["offset"] + len(wins[i]["before"])
            gaps.append(wins[i + 1]["offset"] - end)
        k = min(range(len(gaps)), key=lambda i: (gaps[i], i))
        a, b = wins[k], wins[k + 1]
        start = a["offset"]; end = b["offset"] + len(b["before"])
        wins[k] = {"offset": start, "before": stock[start:end], "after": candidate[start:end]}
        del wins[k + 1]
    return wins
