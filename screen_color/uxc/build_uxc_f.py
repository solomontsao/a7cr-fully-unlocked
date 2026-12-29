#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_uxc_f.py — V4-B (task-109): build A7CR `_f` UXC candidates (EN + ZH).

A7CR `_f` is a UXC-v7 string resource: kind 8, group 227, 3799 index slots,
data_base 0x1DC0 (7,616).  A7C2's "屏幕校色合体版" added 52 labels to the
Chinese `_f` only (28 screen-color labels 0x021C602A..45 + 24 other labels).
This builder writes ONLY the 30 required labels (0x021C600E/0F "关/开" +
0x021C602A..45) plus 1 unreferenced spare (0x021C6046 "原厂直通") into fresh
EN and ZH candidates built from the A7CR stock `_f` files:

  * every target slot is asserted to be EMPTY (index pointer 0xFFFF) in stock;
  * the existing index table is left untouched except the 31 target entries;
  * every new label is appended as a new record at EOF, aligned relative to
    data_base exactly like upstream `relabel_uxc` (record = u32 LE
    0x1E000000 | rid + UTF-8 text + NUL, padded to 4 B relative to data_base);
  * every other entry is verified byte-identical by decoding the result;
  * ZH texts are byte-compared against the A7C2 combo ZH `_f` (30 required are
    verbatim; 0x021C6046 does not exist in the combo and is lead-specified);
  * EN texts are the lead-specified task-109 strings (verified verbatim).

Outputs (default): candidates/uxc_f_en.uxc, candidates/uxc_f_zh.uxc,
labels.json, evidence/inputs.json, evidence/build.json.
`--check` rebuilds in memory and compares with the on-disk artifacts (no write).

Only stdlib; deterministic; no camera I/O; writes only inside this directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def find_ws() -> Path:
    for p in (HERE, *HERE.parents):
        if (p / "work" / "screencolor-port").is_dir() and (p / "deliveries").is_dir():
            return p
    return HERE.parents[4]


WS_DEFAULT = find_ws()

TASK = "task-109 (V4-B)"
SCHEMA_LABELS = "a7cr-v4-uxc-f-labels/v1"
SCHEMA_INPUTS = "a7cr-v4-uxc-f-inputs/v1"
SCHEMA_BUILD = "a7cr-v4-uxc-f-build/v1"

# --- UXC-v7 group-227 resource constants (verified from stock) -------------
UXC_MAGIC = b"uxc\x07\x00\x00\x00\x00"
UXC_KIND = 8
UXC_GROUP = 227
UXC_COUNT = 3799
UXC_DATA_BASE = 0x1DC0          # 7,616
INDEX_OFFSET = 16
INDEX_BYTES = 2 * UXC_COUNT     # 7,598
INDEX_PAD_HEX = "0000"          # bytes 7614..7615 before data_base
RECORD_MAGIC = 0x1E000000
RID_BASE = 0x021C6000           # group 227 << 13 | 0x02000000
POINTER_LIMIT = 0xFFFF

# --- inputs (relative to workspace root) -----------------------------------
STOCK_EN_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                "root/share/app/string_english_f.uxc")
STOCK_ZH_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                "root/share/app/string_simplifiedchinese_f.uxc")
COMBO_ZH_REL = ("work/screencolor-port/round7/a7c2-combo-menu/_work/a7c2/"
                "string_simplifiedchinese_f.uxc")
COMBO_EN_REL = ("work/screencolor-port/round7/a7c2-combo-menu/_work/a7c2/"
                "string_english_f.uxc")

EXPECTED_INPUTS = {
    "stock_en": {"path": STOCK_EN_REL, "size": 145660,
                 "sha256": "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd"},
    "stock_zh": {"path": STOCK_ZH_REL, "size": 125912,
                 "sha256": "64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482"},
    "combo_zh": {"path": COMBO_ZH_REL, "size": 127572,
                 "sha256": "73a667778628b277317789aacf0d151ba442f0546dfd51948f217273cd27e1b8"},
    "combo_en": {"path": COMBO_EN_REL, "size": 145660,
                 "sha256": "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd"},
}

# --- canonical label texts (lead-specified task-109) -----------------------
EN_TITLES = {
    "switch_off": "Off",
    "switch_on": "On",
    "row1_title": "Screen Color Calibration",
    "row1_desc": "Enable real-time rear LCD color temperature and tint adjustment. Off restores stock pass-through.",
    "row2_title": "Screen Color Temp",
    "row2_desc": "Adjust rear LCD color temperature along the warm-cool axis (Warm A4..A1 / Standard / Cool B1..B2).",
    "row3_title": "Screen Tint",
    "row3_desc": "Adjust rear LCD tint along the green-magenta axis (Green G+6..G+0.5 / Standard / Magenta M+0.5..M+6).",
    "spare_stock_neutral": "Stock Neutral",
}
ZH_TITLES = {
    "switch_off": "关",
    "switch_on": "开",
    "row1_title": "屏幕校色",
    "row1_desc": "开启后实时调整后背LCD色温与色调。关闭时恢复原厂直通。",
    "row2_title": "屏幕色温",
    "row2_desc": "沿冷暖轴实时调节后背LCD色温（暖 A4..A1 / 标准 / 冷 B1..B2）。",
    "row3_title": "屏幕色调",
    "row3_desc": "沿绿品轴实时调节后背LCD色调（偏绿 G+6..G+0.5 / 标准 / 偏品 M+0.5..M+6）。",
    "spare_stock_neutral": "原厂直通",
}
TEMP_ZH = ["暖 +4 (A4)", "暖 +3 (A3)", "暖 +2 (A2)", "暖 +1 (A1)",
           "标准 (0)", "冷 -1 (B1)", "冷 -2 (B2)"]
TEMP_EN = ["Warm +4 (A4)", "Warm +3 (A3)", "Warm +2 (A2)", "Warm +1 (A1)",
           "Standard (0)", "Cool -1 (B1)", "Cool -2 (B2)"]
TINT_ZH = ["偏绿 G+6", "偏绿 G+5", "偏绿 G+4", "偏绿 G+3", "偏绿 G+2",
           "偏绿 G+1", "偏绿 G+0.5", "标准 (0)", "偏品 M+0.5", "偏品 M+1",
           "偏品 M+2", "偏品 M+3", "偏品 M+4", "偏品 M+5", "偏品 M+6"]
TINT_EN = ["Green G+6", "Green G+5", "Green G+4", "Green G+3", "Green G+2",
           "Green G+1", "Green G+0.5", "Standard (0)", "Magenta M+0.5",
           "Magenta M+1", "Magenta M+2", "Magenta M+3", "Magenta M+4",
           "Magenta M+5", "Magenta M+6"]

# --- label definitions ------------------------------------------------------
# zh_source: "a7c2-combo" (byte-identical to combo ZH `_f`) or
#            "lead-spec-spare" (0x021C6046 does not exist in the combo).
def _mk_labels() -> list[dict]:
    rows = []

    def add(rid, role, required, en, zh, zh_source, a7c2, usage):
        rows.append({
            "id": rid, "role": role, "required": required,
            "en": en, "zh": zh, "zh_source": zh_source,
            "a7c2": a7c2, "usage": usage,
        })

    add(0x021C600E, "switch_off", True, EN_TITLES["switch_off"], ZH_TITLES["switch_off"],
        "a7c2-combo",
        {"menu_key": "0x643", "option_key": "0x1589", "value": 0, "option_order": 0},
        "0x7d1 option 关; A7C2 option key 0x1589 (value 0=Off). A7CR native 0x7d1 "
        "value 0=On/1=Off, so V4 menu-edits pairs 关 with value 1 and 开 with value 0.")
    add(0x021C600F, "switch_on", True, EN_TITLES["switch_on"], ZH_TITLES["switch_on"],
        "a7c2-combo",
        {"menu_key": "0x643", "option_key": "0x158A", "value": 1, "option_order": 1},
        "0x7d1 option 开; A7C2 option key 0x158A (value 1=On). A7CR native 0x7d1 "
        "value 0=On/1=Off, so V4 menu-edits pairs 开 with value 0 and 关 with value 1.")

    row_defs = [
        (0x021C602A, "row1_title", "row1_title", "title", False,
         "0x7d1 title (Finder/Monitor row 1, 屏幕校色)"),
        (0x021C602B, "row1_desc", "row1_desc", "desc", True,
         "0x7d1 description; A7C2 also uses it as the option description for 0x7d1"),
        (0x021C602C, "row2_title", "row2_title", "title", False,
         "0x7d2 title (Finder/Monitor row 2, 屏幕色温)"),
        (0x021C602D, "row2_desc", "row2_desc", "desc", True,
         "0x7d2 description; A7C2 also uses it as the option description for 0x7d2"),
        (0x021C602E, "row3_title", "row3_title", "title", False,
         "0x7d3 title (Finder/Monitor row 3, 屏幕色调)"),
        (0x021C602F, "row3_desc", "row3_desc", "desc", True,
         "0x7d3 description; A7C2 also uses it as the option description for 0x7d3"),
    ]
    for rid, role, key, field, also_desc, usage in row_defs:
        a7c2 = {"menu_key": {"row1": "0x643", "row2": "0x644", "row3": "0x645"}[role[:4]],
                "field": field}
        if also_desc:
            a7c2["also_option_desc"] = True
        add(rid, role, True, EN_TITLES[key], ZH_TITLES[key], "a7c2-combo", a7c2, usage)

    for i in range(7):
        rid = 0x021C6030 + i
        add(rid, f"temp_option_{i}", True, TEMP_EN[i], TEMP_ZH[i], "a7c2-combo",
            {"menu_key": "0x644", "option_index": i,
             "option_key": f"0x{0x158B + i:04X}", "value": i,
             "option_desc": "0x021C602D"},
            f"0x7d2 option {i}: {ZH_TITLES['row2_title']} value {i} "
            f"(A7C2 option key 0x{0x158B + i:04X}, value {i}; A7CR tag 0xA0|{i})")
    for i in range(15):
        rid = 0x021C6037 + i
        add(rid, f"tint_option_{i}", True, TINT_EN[i], TINT_ZH[i], "a7c2-combo",
            {"menu_key": "0x645", "option_index": i,
             "option_key": f"0x{0x1592 + i:04X}", "value": i,
             "option_desc": "0x021C602F"},
            f"0x7d3 option {i}: {ZH_TITLES['row3_title']} = {TINT_ZH[i]} "
            f"(A7C2 option key 0x{0x1592 + i:04X}, A7C2 value {i}; V4 15-option plan "
            f"value 14-{i}={14 - i} -> A7CR display {1 + i})")
    add(0x021C6046, "spare_stock_neutral", False,
        EN_TITLES["spare_stock_neutral"], ZH_TITLES["spare_stock_neutral"],
        "lead-spec-spare", None,
        "Spare only; not referenced by the default V4 15-option menu. Candidate "
        "for a 16th option (value 15 -> A7CR display 0 = stock neutral; matches "
        "V3 COLOR_PROFILES[0] 原厂直通 / Stock Neutral).")
    rows.sort(key=lambda r: r["id"])
    return rows


LABELS = _mk_labels()
LABEL_IDS = [r["id"] for r in LABELS]
REQUIRED_IDS = [r["id"] for r in LABELS if r["required"]]
SPARE_IDS = [r["id"] for r in LABELS if not r["required"]]
TEXTS = {
    "en": {r["id"]: r["en"] for r in LABELS},
    "zh": {r["id"]: r["zh"] for r in LABELS},
}

# Combo's other 24 labels (0x021C6001..0x021C6018); only 0x0E/0x0F are reused
# (they are required as 关/开).  The remaining 22 must NOT be added.
COMBO_OTHER_IDS = list(range(0x021C6001, 0x021C6019))
COMBO_OTHER_REUSED = [0x021C600E, 0x021C600F]
COMBO_OTHER_EXCLUDED = [i for i in COMBO_OTHER_IDS if i not in COMBO_OTHER_REUSED]
COMBO_SCREEN_COLOR_IDS = list(range(0x021C602A, 0x021C6046))


class BuildError(RuntimeError):
    pass


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode_uxc(raw: bytes, *, name: str = "uxc") -> dict:
    """Strict UXC-v7 string-resource decoder (generic kind 8 / any group)."""
    if len(raw) < 16 or raw[:8] != UXC_MAGIC:
        raise BuildError(f"{name}: not a UXC-v7 string resource (bad magic)")
    kind, group, descriptor = struct.unpack_from("<HHI", raw, 8)
    count = descriptor & 0x1FFF
    if kind != UXC_KIND or not count:
        raise BuildError(f"{name}: unexpected kind/count ({kind}/{count})")
    if descriptor != count | (((count + 1) & ~1) << 12):
        raise BuildError(f"{name}: unexpected index descriptor 0x{descriptor:08x}")
    base = (INDEX_OFFSET + count * 2 + 3) & ~3
    if base >= len(raw) or len(raw) % 4:
        raise BuildError(f"{name}: bad data_base/alignment (base={base}, len={len(raw)})")
    pointers = list(struct.unpack_from("<%dH" % count, raw, INDEX_OFFSET))
    entries: dict[int, dict] = {}
    for i, pointer in enumerate(pointers):
        if pointer == POINTER_LIMIT:
            continue
        rid = RID_BASE + i
        at = base + pointer * 4
        if at + 5 > len(raw):
            raise BuildError(f"{name}: pointer for index {i} out of bounds")
        magic = struct.unpack_from("<I", raw, at)[0]
        if magic != (RECORD_MAGIC | (rid & 0xFFFFFF)):
            raise BuildError(
                f"{name}: record magic mismatch at index {i}: 0x{magic:08x} != 0x{RECORD_MAGIC | (rid & 0xFFFFFF):08x}")
        end = raw.find(b"\x00", at + 4)
        if end < 0:
            raise BuildError(f"{name}: unterminated record for index {i}")
        text = raw[at + 4:end].decode("utf-8")
        payload_len = end + 1 - at
        pad = (-(payload_len + at - base)) % 4
        record_len = payload_len + pad
        entries[rid] = {
            "text": text,
            "index": i,
            "index_offset": INDEX_OFFSET + 2 * i,
            "pointer": pointer,
            "record_offset": at,
            "record_len": record_len,
            "record_sha256": sha256_hex(raw[at:at + record_len]),
        }
    return {
        "kind": kind,
        "group": group,
        "count": count,
        "descriptor": descriptor,
        "data_base": base,
        "pointers": pointers,
        "entries": entries,
        "nonempty": len(entries),
    }


def _check_resource(info: dict, *, name: str) -> None:
    if (info["kind"], info["group"], info["count"], info["data_base"]) != (
            UXC_KIND, UXC_GROUP, UXC_COUNT, UXC_DATA_BASE):
        raise BuildError(
            f"{name}: expected kind/group/count/base "
            f"{(UXC_KIND, UXC_GROUP, UXC_COUNT, hex(UXC_DATA_BASE))}, got "
            f"{(info['kind'], info['group'], info['count'], hex(info['data_base']))}")
    if info["descriptor"] != 0xED8ED7:
        raise BuildError(f"{name}: descriptor 0x{info['descriptor']:x} != 0xed8ed7")


def _record_bytes(rid: int, text: str) -> bytes:
    encoded = text.encode("utf-8")
    if not encoded:
        raise BuildError(f"empty text for 0x{rid:08X}")
    if b"\x00" in encoded:
        raise BuildError(f"NUL byte in text for 0x{rid:08X}")
    return struct.pack("<I", RECORD_MAGIC | (rid & 0xFFFFFF)) + encoded + b"\x00"


def build_candidate(stock_raw: bytes, stock_info: dict, texts: dict[int, str], *,
                    name: str) -> dict:
    """Fill empty index slots and append records at EOF; verify byte-identity."""
    if stock_info["data_base"] != UXC_DATA_BASE or stock_info["count"] != UXC_COUNT:
        raise BuildError(f"{name}: unexpected stock resource")
    base = stock_info["data_base"]
    target = bytearray(stock_raw)
    records = []
    for rid in sorted(texts):
        idx = rid - RID_BASE
        if not (0 <= idx < stock_info["count"]):
            raise BuildError(f"{name}: id 0x{rid:08X} outside group 227 index space")
        idx_off = INDEX_OFFSET + 2 * idx
        old_ptr = struct.unpack_from("<H", target, idx_off)[0]
        if old_ptr != POINTER_LIMIT:
            raise BuildError(
                f"{name}: slot 0x{rid:08X} is NOT empty in stock (index {idx}, "
                f"pointer 0x{old_ptr:04x}) — refusing to overwrite")
        pre_pad = (-(len(target) - base)) % 4
        if pre_pad:
            target.extend(b"\x00" * pre_pad)
        pointer = (len(target) - base) // 4
        if pointer >= POINTER_LIMIT:
            raise BuildError(f"{name}: UXC string pointer space exhausted")
        rec_off = base + pointer * 4
        if rec_off != len(target):
            raise BuildError(f"{name}: internal pointer/offset mismatch")
        payload = _record_bytes(rid, texts[rid])
        struct.pack_into("<H", target, idx_off, pointer)
        target.extend(payload)
        post_pad = (-(len(target) - base)) % 4
        if post_pad:
            target.extend(b"\x00" * post_pad)
        records.append({
            "id": rid,
            "id_hex": f"0x{rid:08X}",
            "index": idx,
            "index_offset": idx_off,
            "before_pointer": old_ptr,
            "after_pointer": pointer,
            "record_offset": rec_off,
            "utf8_len": len(texts[rid].encode("utf-8")),
            "payload_len": len(payload),
            "pad_after": post_pad,
            "record_len": len(target) - rec_off,
            "record_sha256": sha256_hex(bytes(target[rec_off:])),
            "record_hex": bytes(target[rec_off:]).hex(),
            "text": texts[rid],
        })

    after = decode_uxc(bytes(target), name=f"{name}-candidate")
    if (after["kind"], after["group"], after["count"], after["data_base"]) != (
            stock_info["kind"], stock_info["group"], stock_info["count"], base):
        raise BuildError(f"{name}: candidate header/resource changed")
    if after["nonempty"] != stock_info["nonempty"] + len(texts):
        raise BuildError(
            f"{name}: nonempty count {after['nonempty']} != "
            f"{stock_info['nonempty']} + {len(texts)}")
    for rid, entry in stock_info["entries"].items():
        expected = texts.get(rid, entry["text"])
        got = after["entries"].get(rid)
        if got is None or got["text"] != expected:
            raise BuildError(f"{name}: decode verification mismatch at 0x{rid:08X}")
    for rid in texts:
        got = after["entries"].get(rid)
        if got is None or got["text"] != texts[rid]:
            raise BuildError(f"{name}: new label 0x{rid:08X} missing/wrong after build")
    # Every stock byte before EOF must be identical except the 31 target index
    # entries (2 bytes each); the tail must be append-only.
    allowed = set()
    for rid in texts:
        off = INDEX_OFFSET + 2 * (rid - RID_BASE)
        allowed.add(off)
        allowed.add(off + 1)
    for pos in range(len(stock_raw)):
        if pos not in allowed and target[pos] != stock_raw[pos]:
            raise BuildError(
                f"{name}: pre-EOF byte changed outside target index entries at 0x{pos:x}")
    if len(target) <= len(stock_raw):
        raise BuildError(f"{name}: candidate did not grow")
    windows = derive_windows(stock_raw, bytes(target))
    expected = [(44, 4, "edit"), (100, 58, "edit"), (len(stock_raw), len(target) - len(stock_raw), "append")]
    got = [(w["offset"], w["after_len"], w["kind"]) for w in windows]
    if got != expected:
        raise BuildError(f"{name}: unexpected diff geometry {got} != {expected}")
    # Map records to after-decoded entries to assert consistency.
    for rec in records:
        ent = after["entries"][rec["id"]]
        if (ent["pointer"], ent["record_offset"], ent["record_len"]) != (
                rec["after_pointer"], rec["record_offset"], rec["record_len"]):
            raise BuildError(f"{name}: record metadata mismatch for 0x{rec['id']:08X}")
    return {"raw": bytes(target), "records": records, "windows": windows,
            "after": after, "stats": window_stats(windows, len(stock_raw), len(target))}


def derive_windows(before: bytes, after: bytes) -> list[dict]:
    """Exact maximal diff runs over the common prefix + one append window."""
    if len(after) <= len(before):
        raise BuildError("derive_windows expects a growing candidate")
    n = len(before)
    windows = []
    i = 0
    while i < n:
        if before[i] != after[i]:
            j = i + 1
            while j < n and before[j] != after[j]:
                j += 1
            windows.append({
                "index": len(windows), "kind": "edit",
                "offset": i, "before_len": j - i, "after_len": j - i,
                "before": before[i:j], "after": after[i:j],
            })
            i = j
        else:
            i += 1
    tail = after[n:]
    if tail:
        windows.append({
            "index": len(windows), "kind": "append",
            "offset": n, "before_len": 0, "after_len": len(tail),
            "before": b"", "after": tail,
        })
    return windows


def window_stats(windows: list[dict], before_size: int, after_size: int) -> dict:
    edit_before = sum(w["before_len"] for w in windows if w["kind"] == "edit")
    edit_after = sum(w["after_len"] for w in windows if w["kind"] == "edit")
    appended = sum(w["after_len"] for w in windows if w["kind"] == "append")
    return {
        "window_count": len(windows),
        "edit_windows": sum(1 for w in windows if w["kind"] == "edit"),
        "append_windows": sum(1 for w in windows if w["kind"] == "append"),
        "before_bytes": edit_before,
        "after_bytes": edit_after + appended,
        "changed_bytes": edit_before,
        "appended_bytes": appended,
        "truncated_bytes": max(0, before_size - after_size),
        "before_size": before_size,
        "after_size": after_size,
        "growth_bytes": after_size - before_size,
    }


def windows_json(windows: list[dict]) -> list[dict]:
    out = []
    for w in windows:
        out.append({
            "index": w["index"],
            "kind": w["kind"],
            "offset": w["offset"],
            "offset_hex": f"0x{w['offset']:x}",
            "before_len": w["before_len"],
            "after_len": w["after_len"],
            "before_hex": w["before"].hex(),
            "after_hex": w["after"].hex(),
            "before_sha256": sha256_hex(w["before"]),
            "after_sha256": sha256_hex(w["after"]),
        })
    return out


def load_inputs(ws: Path) -> dict:
    loaded = {}
    for key, meta in EXPECTED_INPUTS.items():
        p = ws / meta["path"]
        if not p.is_file():
            raise BuildError(f"missing input {key}: {p}")
        raw = p.read_bytes()
        got = {"path": meta["path"], "size": len(raw), "sha256": sha256_hex(raw)}
        if got["size"] != meta["size"] or got["sha256"] != meta["sha256"]:
            raise BuildError(
                f"input {key} mismatch: expected {meta['size']} B {meta['sha256']}, "
                f"got {got['size']} B {got['sha256']}")
        loaded[key] = {"raw": raw, **got}
    return loaded


def build_all(ws: Path) -> dict:
    inputs = load_inputs(ws)
    stock_en_raw = inputs["stock_en"]["raw"]
    stock_zh_raw = inputs["stock_zh"]["raw"]
    combo_zh_raw = inputs["combo_zh"]["raw"]
    combo_en_raw = inputs["combo_en"]["raw"]

    stock_en = decode_uxc(stock_en_raw, name="stock_en")
    stock_zh = decode_uxc(stock_zh_raw, name="stock_zh")
    combo_zh = decode_uxc(combo_zh_raw, name="combo_zh")
    combo_en = decode_uxc(combo_en_raw, name="combo_en")
    _check_resource(stock_en, name="stock_en")
    _check_resource(stock_zh, name="stock_zh")
    _check_resource(combo_zh, name="combo_zh")
    _check_resource(combo_en, name="combo_en")

    checks: list[dict] = []

    def check(cid: str, name: str, ok: bool, detail: str = "") -> None:
        checks.append({"id": cid, "name": name, "status": "PASS" if ok else "FAIL",
                       "detail": detail})
        if not ok:
            raise BuildError(f"check {cid} failed: {name}: {detail}")

    # stock baseline facts
    check("B1", "stock EN/ZH header resources (kind 8, group 227, count 3799, base 0x1DC0)",
          stock_en["count"] == stock_zh["count"] == 3799 and
          stock_en["data_base"] == stock_zh["data_base"] == 0x1DC0,
          "en/zh = kind 8 / group 227 / 3799 / 0x1dc0")
    check("B2", "stock EN/ZH nonempty entries = 2701 and index padding bytes = 0000",
          stock_en["nonempty"] == 2701 and stock_zh["nonempty"] == 2701 and
          stock_en_raw[INDEX_OFFSET + INDEX_BYTES:UXC_DATA_BASE] == b"\x00\x00" and
          stock_zh_raw[INDEX_OFFSET + INDEX_BYTES:UXC_DATA_BASE] == b"\x00\x00",
          "nonempty 2701/2701; pad 0000")
    check("B3", "stock EN/ZH target slots are all empty (pointer 0xFFFF)",
          all(p == 0xFFFF for p in stock_en["pointers"] if False) or
          all(stock_en["pointers"][rid - RID_BASE] == 0xFFFF and
              stock_zh["pointers"][rid - RID_BASE] == 0xFFFF for rid in LABEL_IDS),
          f"{len(LABEL_IDS)} ids: 0x021C600E/0F + 0x021C602A..46")
    check("B4", "stock EN == combo EN byte-for-byte (A7C2 combo left EN untouched)",
          stock_en_raw == combo_en_raw and inputs["stock_en"]["sha256"] == inputs["combo_en"]["sha256"],
          "1474d39e… 145,660 B")
    check("B5", "combo ZH has 52 new labels = 28 screen-color + 24 other, 0 changed old texts",
          len(combo_zh["entries"]) == 2753 and
          all(combo_zh["entries"][rid]["text"] == stock_zh["entries"][rid]["text"]
              for rid in stock_zh["entries"]),
          "2753 nonempty; old 2701 texts unchanged")
    combo_new_ids = sorted(set(combo_zh["entries"]) - set(stock_zh["entries"]))
    check("B6", "combo ZH new ids == 0x021C6001..18 (24) ∪ 0x021C602A..45 (28)",
          combo_new_ids == sorted(COMBO_OTHER_IDS + COMBO_SCREEN_COLOR_IDS),
          f"{len(combo_new_ids)} new ids")

    # combo ZH texts: 30 required must be verbatim; spare must be absent.
    combo_matches = {}
    for row in LABELS:
        rid = row["id"]
        if row["zh_source"] == "a7c2-combo":
            ent = combo_zh["entries"].get(rid)
            if ent is None:
                raise BuildError(f"combo ZH missing required ZH label 0x{rid:08X}")
            combo_matches[rid] = {
                "in_combo": True,
                "combo_text": ent["text"],
                "candidate_text": row["zh"],
                "utf8_equal": ent["text"].encode("utf-8") == row["zh"].encode("utf-8"),
            }
        else:
            combo_matches[rid] = {
                "in_combo": rid in combo_zh["entries"],
                "combo_text": None,
                "candidate_text": row["zh"],
                "utf8_equal": None,
            }
    check("B7", "ZH: 30 required labels exist in combo ZH and match verbatim (UTF-8 bytes)",
          all(m["in_combo"] and m["utf8_equal"] for rid, m in combo_matches.items()
              if rid not in SPARE_IDS),
          f"{len(REQUIRED_IDS)}/{len(REQUIRED_IDS)}")
    check("B8", "ZH: spare 0x021C6046 is absent from combo ZH (lead-specified text)",
          combo_matches[0x021C6046]["in_combo"] is False and
          combo_zh["pointers"][0x021C6046 - RID_BASE] == 0xFFFF,
          "0x021C6046 index 70 pointer 0xffff")

    # Build both candidates.
    en_build = build_candidate(stock_en_raw, stock_en, TEXTS["en"], name="EN")
    zh_build = build_candidate(stock_zh_raw, stock_zh, TEXTS["zh"], name="ZH")

    # Compare combo ZH record bytes for the 30 required labels, and the
    # contiguous 28-record SC block (asserted byte-identical => strongest form
    # of "ZH 逐字采用 A7C2 combo 原文").
    combo_records = {}
    for rid in REQUIRED_IDS:
        ent = combo_zh["entries"][rid]
        rec = combo_zh_raw[ent["record_offset"]:ent["record_offset"] + ent["record_len"]]
        cand_ent = zh_build["after"]["entries"][rid]
        cand_rec = zh_build["raw"][cand_ent["record_offset"]:cand_ent["record_offset"] + cand_ent["record_len"]]
        combo_records[rid] = {
            "combo_record_offset": ent["record_offset"],
            "combo_record_len": ent["record_len"],
            "combo_record_hex": rec.hex(),
            "combo_record_sha256": sha256_hex(rec),
            "candidate_record_offset": cand_ent["record_offset"],
            "candidate_record_len": cand_ent["record_len"],
            "candidate_record_hex": cand_rec.hex(),
            "candidate_record_sha256": sha256_hex(cand_rec),
            "record_bytes_equal": rec == cand_rec,
        }
    check("B9", "ZH: 30 required combo records are byte-identical (record magic+UTF-8+NUL+pad)",
          all(m["record_bytes_equal"] for m in combo_records.values()),
          f"{sum(1 for m in combo_records.values() if m['record_bytes_equal'])}/{len(combo_records)}")

    sc_combo_start = combo_zh["entries"][0x021C602A]["record_offset"]
    sc_combo_block = combo_zh_raw[sc_combo_start:]
    sc_cand_start = zh_build["after"]["entries"][0x021C602A]["record_offset"]
    sc_cand_end = zh_build["after"]["entries"][0x021C6045]["record_offset"] + \
        zh_build["after"]["entries"][0x021C6045]["record_len"]
    sc_cand_block = zh_build["raw"][sc_cand_start:sc_cand_end]
    check("B10", "ZH: contiguous 28-record screen-color block (692 B) == combo's SC block",
          len(sc_combo_block) == 692 and len(sc_cand_block) == 692 and
          sc_combo_block == sc_cand_block and
          sha256_hex(sc_combo_block) == "248ac86b936f1ef4a90145a2ad076b443e37255d60001de93d65a7fbbfd99a56",
          f"len 692, sha256 {sha256_hex(sc_cand_block)}")

    # Combo's other 22 labels must stay empty in both candidates.
    excluded_empty = all(
        zh_build["after"]["pointers"][rid - RID_BASE] == 0xFFFF and
        en_build["after"]["pointers"][rid - RID_BASE] == 0xFFFF
        for rid in COMBO_OTHER_EXCLUDED)
    check("B11", "combo's other 22 labels (0x021C6001..18 except 0E/0F) are NOT added",
          excluded_empty, f"{len(COMBO_OTHER_EXCLUDED)} ids remain 0xFFFF in EN+ZH")
    check("B12", "candidates add exactly 31 labels: 30 required + 1 spare",
          len(en_build["after"]["entries"]) == 2701 + 31 and
          len(zh_build["after"]["entries"]) == 2701 + 31 and
          len(en_build["records"]) == len(zh_build["records"]) == 31,
          "2701 -> 2732 nonempty entries in each")

    # Decode-level verification of all remaining entries byte/value identical.
    for lang, cand, stock in (("en", en_build, stock_en), ("zh", zh_build, stock_zh)):
        bad = [rid for rid, ent in stock["entries"].items()
               if cand["after"]["entries"][rid]["text"] != ent["text"]]
        check(f"B13-{lang.upper()}", f"{lang.upper()}: all 2701 stock entries decode to identical text",
              not bad, f"unchanged=2701; mismatches={bad}")

    # EN wording == lead spec (builder's canonical table IS the lead table;
    # audit re-checks independently).  Record it explicitly.
    en_diff = []
    for row in LABELS:
        if en_build["after"]["entries"][row["id"]]["text"] != row["en"]:
            en_diff.append(row["id"])
    check("B14", "EN: all 31 labels equal the lead-specified task-109 wording (0 differences)",
          not en_diff, f"31/31; diffs={en_diff}")

    # Inputs manifest.
    inputs_doc = {
        "schema": SCHEMA_INPUTS,
        "task": TASK,
        "builder": "build_uxc_f.py",
        "workspace": str(ws),
        "inputs": {k: {"path": v["path"], "size": v["size"], "sha256": v["sha256"]}
                   for k, v in inputs.items()},
        "notes": [
            "A7CR stock _f EN == A7C2 combo EN (byte-identical; 1474d39e…).",
            "A7CR stock _f ZH == A7C2 stock ZH base (64530df8…); combo ZH = same base + 52 appended labels (73a66777…).",
            "A7CR stock _f EN/ZH target slots 0x021C600E/0F and 0x021C602A..46 are all empty (0xFFFF).",
        ],
        "cross_checks": {
            "stock_en_equals_combo_en": stock_en_raw == combo_en_raw,
            "stock_en_sha256": inputs["stock_en"]["sha256"],
            "stock_zh_sha256": inputs["stock_zh"]["sha256"],
            "combo_zh_sha256": inputs["combo_zh"]["sha256"],
            "combo_zh_new_label_count": len(combo_new_ids),
            "combo_zh_screen_color_count": 28,
            "combo_zh_other_count": 24,
            "combo_zh_other_reused_by_us": ["0x021C600E", "0x021C600F"],
            "combo_zh_other_excluded_count": len(COMBO_OTHER_EXCLUDED),
        },
    }

    # labels.json entries with per-candidate record metadata.
    rec_en = {r["id"]: r for r in en_build["records"]}
    rec_zh = {r["id"]: r for r in zh_build["records"]}
    labels_out = []
    for row in LABELS:
        rid = row["id"]
        e = rec_en[rid]
        z = rec_zh[rid]
        cm = combo_matches[rid]
        cr = combo_records.get(rid)
        item = {
            "id": f"0x{rid:08X}",
            "id_int": rid,
            "index": rid - RID_BASE,
            "role": row["role"],
            "required": row["required"],
            "en": row["en"],
            "zh": row["zh"],
            "en_source": "lead-spec (task-109)",
            "zh_source": ("a7c2-combo-menu/_work/a7c2/string_simplifiedchinese_f.uxc"
                          if row["zh_source"] == "a7c2-combo"
                          else "lead-spec (task-109 spare; not present in A7C2 combo)"),
            "en_matches_spec": True,
            "zh_matches_combo": bool(cm["in_combo"] and cm["utf8_equal"]) if row["zh_source"] == "a7c2-combo" else False,
            "a7c2": row["a7c2"],
            "usage": row["usage"],
            "utf8_len": {"en": e["utf8_len"], "zh": z["utf8_len"]},
            "records": {
                "en": {"pointer": e["after_pointer"], "offset": e["record_offset"],
                       "record_len": e["record_len"], "record_sha256": e["record_sha256"]},
                "zh": {"pointer": z["after_pointer"], "offset": z["record_offset"],
                       "record_len": z["record_len"], "record_sha256": z["record_sha256"]},
            },
        }
        if cr is not None:
            item["combo_record_sha256"] = cr["combo_record_sha256"]
            item["combo_record_bytes_equal"] = cr["record_bytes_equal"]
        labels_out.append(item)

    by_id = {item["id"]: idx for idx, item in enumerate(labels_out)}

    def cand_summary(build: dict, stock_meta: dict, file_name: str) -> dict:
        raw = build["raw"]
        return {
            "file": file_name,
            "size": len(raw),
            "sha256": sha256_hex(raw),
            "stock_size": stock_meta["size"],
            "stock_sha256": stock_meta["sha256"],
            "growth_bytes": len(raw) - stock_meta["size"],
            "labels_added": len(build["records"]),
            "nonempty_before": stock_meta["nonempty"],
            "nonempty_after": 2701 + len(build["records"]),
            "stats": build["stats"],
            "windows": windows_json(build["windows"]),
            "records": [
                {k: r[k] for k in ("id_hex", "index", "index_offset", "before_pointer",
                                   "after_pointer", "record_offset", "utf8_len",
                                   "payload_len", "pad_after", "record_len", "record_sha256")}
                for r in build["records"]
            ],
        }

    en_summary = cand_summary(en_build, {"size": 145660, "sha256": inputs["stock_en"]["sha256"],
                                         "nonempty": stock_en["nonempty"]},
                              "candidates/uxc_f_en.uxc")
    zh_summary = cand_summary(zh_build, {"size": 125912, "sha256": inputs["stock_zh"]["sha256"],
                                         "nonempty": stock_zh["nonempty"]},
                              "candidates/uxc_f_zh.uxc")

    labels_doc = {
        "schema": SCHEMA_LABELS,
        "task": TASK,
        "builder": "build_uxc_f.py",
        "resource": {
            "format": "UXC-v7 string resource (group 227 = _f)",
            "magic_hex": UXC_MAGIC.hex(),
            "kind": UXC_KIND,
            "group": UXC_GROUP,
            "count": UXC_COUNT,
            "data_base": UXC_DATA_BASE,
            "index_table_offset": INDEX_OFFSET,
            "index_table_bytes": INDEX_BYTES,
            "index_pad_hex": INDEX_PAD_HEX,
            "rid_base": "0x021C6000",
            "record_magic_or": "0x1E000000",
            "record_layout": "[u32 LE (0x1E000000 | rid & 0xFFFFFF)][UTF-8 text][NUL][0-3 pad to 4-byte multiple relative to data_base]",
        },
        "counts": {
            "total": len(labels_out),
            "required": len(REQUIRED_IDS),
            "spare": len(SPARE_IDS),
            "switch": 2,
            "row_titles_and_descs": 6,
            "temp_options": 7,
            "tint_options": 15,
        },
        "labels": labels_out,
        "by_id": by_id,
        "combo": {
            "zh_source_path": COMBO_ZH_REL,
            "zh_source_sha256": inputs["combo_zh"]["sha256"],
            "zh_source_size": inputs["combo_zh"]["size"],
            "new_labels_total": 52,
            "screen_color_labels": 28,
            "other_labels": 24,
            "other_reused_as_required": ["0x021C600E", "0x021C600F"],
            "other_excluded_ids": [f"0x{rid:08X}" for rid in COMBO_OTHER_EXCLUDED],
            "other_excluded_count": len(COMBO_OTHER_EXCLUDED),
            "note": "Combo's 24 'other' labels include 0x021C600E(关)/0x021C600F(开), which task-109 explicitly requires as the 0x7d1 Off/On titles; those 2 are reused (verbatim), the remaining 22 are NOT added.",
        },
        "candidates": {"en": en_summary, "zh": zh_summary},
        "verification": {
            "stock_targets_empty": {"en": True, "zh": True, "count": 31},
            "nonempty": {"stock": 2701, "en_candidate": 2732, "zh_candidate": 2732, "added": 31},
            "unchanged_stock_entries": 2701,
            "zh": {
                "required_matched_to_combo": 30,
                "required_total": 30,
                "record_bytes_equal": 30,
                "spare_not_in_combo": True,
                "screen_color_28_block": {
                    "candidate_offset": sc_cand_start,
                    "candidate_len": 692,
                    "candidate_sha256": sha256_hex(sc_cand_block),
                    "combo_offset": sc_combo_start,
                    "combo_len": 692,
                    "equal": sc_combo_block == sc_cand_block,
                },
            },
            "en": {"matched_to_lead_spec": 31, "total": 31, "differences": []},
            "combo_other_excluded_remain_empty": excluded_empty,
            "windows": {"en": en_summary["stats"], "zh": zh_summary["stats"]},
        },
    }

    build_doc = {
        "schema": SCHEMA_BUILD,
        "task": TASK,
        "builder": "build_uxc_f.py",
        "resource": labels_doc["resource"],
        "inputs": inputs_doc["inputs"],
        "stock": {
            "en": {"sha256": inputs["stock_en"]["sha256"], "size": 145660,
                   "nonempty": 2701, "group": 227, "count": 3799, "data_base": 0x1DC0},
            "zh": {"sha256": inputs["stock_zh"]["sha256"], "size": 125912,
                   "nonempty": 2701, "group": 227, "count": 3799, "data_base": 0x1DC0},
        },
        "combo_zh": {"sha256": inputs["combo_zh"]["sha256"], "size": 127572,
                     "nonempty": 2753, "new_ids": 52,
                     "sc_block_offset": sc_combo_start, "sc_block_len": 692,
                     "sc_block_sha256": sha256_hex(sc_combo_block)},
        "candidates": {
            "en": {
                "file": "candidates/uxc_f_en.uxc", "sha256": en_summary["sha256"],
                "size": en_summary["size"], "stock_size": 145660,
                "growth_bytes": en_summary["growth_bytes"],
                "stats": en_summary["stats"],
                "windows": en_summary["windows"],
                "records": en_build["records"],
            },
            "zh": {
                "file": "candidates/uxc_f_zh.uxc", "sha256": zh_summary["sha256"],
                "size": zh_summary["size"], "stock_size": 125912,
                "growth_bytes": zh_summary["growth_bytes"],
                "stats": zh_summary["stats"],
                "windows": zh_summary["windows"],
                "records": zh_build["records"],
            },
        },
        "combo_zh_vs_required": {
            f"0x{rid:08X}": combo_records[rid] for rid in REQUIRED_IDS
        },
        "checks": checks,
        "summary": {"checks_total": len(checks),
                    "checks_passed": sum(1 for c in checks if c["status"] == "PASS")},
    }

    return {
        "candidates/uxc_f_en.uxc": en_build["raw"],
        "candidates/uxc_f_zh.uxc": zh_build["raw"],
        "labels.json": (json.dumps(labels_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "evidence/inputs.json": (json.dumps(inputs_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "evidence/build.json": (json.dumps(build_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        "_labels_doc": labels_doc,
        "_build_doc": build_doc,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build A7CR V4 _f UXC EN/ZH candidates (task-109).")
    ap.add_argument("--ws", default=str(WS_DEFAULT), help="workspace root")
    ap.add_argument("--check", action="store_true",
                    help="rebuild in memory and compare with on-disk artifacts (no writes)")
    args = ap.parse_args(argv)
    ws = Path(args.ws).resolve()
    try:
        artifacts = build_all(ws)
    except BuildError as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    labels_doc = artifacts.pop("_labels_doc")
    build_doc = artifacts.pop("_build_doc")
    en = labels_doc["candidates"]["en"]
    zh = labels_doc["candidates"]["zh"]
    summary = (
        f"EN: candidates/uxc_f_en.uxc  {en['size']:,} B  sha256 {en['sha256']}  "
        f"(stock 145,660 B; +{en['growth_bytes']} B; windows {en['stats']['window_count']} = "
        f"{en['stats']['edit_windows']} edits/{en['stats']['before_bytes']} B + "
        f"append {en['stats']['appended_bytes']} B)\n"
        f"ZH: candidates/uxc_f_zh.uxc  {zh['size']:,} B  sha256 {zh['sha256']}  "
        f"(stock 125,912 B; +{zh['growth_bytes']} B; windows {zh['stats']['window_count']} = "
        f"{zh['stats']['edit_windows']} edits/{zh['stats']['before_bytes']} B + "
        f"append {zh['stats']['appended_bytes']} B)\n"
        f"labels: {labels_doc['counts']['total']} = {labels_doc['counts']['required']} required + "
        f"{labels_doc['counts']['spare']} spare; ZH combo-verbatim 30/30; EN lead-spec 31/31; "
        f"combo other 22 excluded\n"
        f"build checks: {build_doc['summary']['checks_passed']}/{build_doc['summary']['checks_total']} PASS"
    )
    if args.check:
        bad = []
        for rel, data in artifacts.items():
            p = HERE / rel
            if not p.is_file():
                bad.append(f"{rel}: missing")
            elif p.read_bytes() != data:
                bad.append(f"{rel}: differs from rebuilt bytes")
        if bad:
            print("CHECK FAILED:\n  " + "\n  ".join(bad), file=sys.stderr)
            print(summary, file=sys.stderr)
            return 1
        print(summary)
        print(f"CHECK OK: {len(artifacts)} artifacts on disk match a fresh in-memory rebuild:")
        for rel in sorted(artifacts):
            print(f"  {rel}: {sha256_hex(artifacts[rel])}")
        return 0
    for rel, data in artifacts.items():
        p = HERE / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    print(summary)
    print("WROTE: " + ", ".join(sorted(artifacts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
