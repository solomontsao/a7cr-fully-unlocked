#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_uxc_f.py — independent audit of the V4-B `_f` UXC candidates.

Deliberately does NOT import build_uxc_f.py or ext2_hints.py: it re-implements
the UXC-v7 group-227 decoder, an independent rebuild from stock, and its own
expected-text tables (EN from the lead's task-109 specification; ZH required
labels from the A7C2 combo ZH `_f`; spare 0x021C6046 from the lead spec).

Verifies:
  * input hashes/sizes; stock `_f` structure; 31 target slots empty;
  * A7C2 combo ZH: +52 labels (28 screen-color + 24 other), old texts unchanged,
    30 required present, spare absent, 22 "other" labels not copied;
  * candidates: pinned sha/size, byte-identical to an independent rebuild,
    only the 2 index runs + append differ from stock, all 3768 other entries
    decode identically, nonempty 2701 -> 2732, 1067 slots still empty;
  * ZH: 30/30 records byte-identical to combo; 28-record screen-color block
    (692 B, sha256 248ac86b…) byte-identical to the combo tail block; E/F
    records identical to combo's E/F records;
  * EN: 31/31 exactly the lead wording (0 differences), ASCII, no whitespace
    anomalies;
  * labels.json / stage2_hints.json consistency with the actual candidates;
  * negative tests: mutations (flip byte / alter old entry / add excluded
    combo label / alter ZH char / clear non-target index / truncate) are all
    detected by the independent verifier.

Writes evidence/audit.json, evidence/audit-output.txt, evidence/zh_combo_compare.json,
evidence/en_spec_compare.json.  `--no-write` prints and writes nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = "task-109 (V4-B)"

MAGIC = b"uxc\x07\x00\x00\x00\x00"
KIND = 8
GROUP = 227
COUNT = 3799
DATA_BASE = 0x1DC0
INDEX_OFF = 16
RECORD_MAGIC = 0x1E000000
RID_BASE = 0x021C6000
EMPTY = 0xFFFF

STOCK_EN_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                "root/share/app/string_english_f.uxc")
STOCK_ZH_REL = ("deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/"
                "root/share/app/string_simplifiedchinese_f.uxc")
COMBO_ZH_REL = ("work/screencolor-port/round7/a7c2-combo-menu/_work/a7c2/"
                "string_simplifiedchinese_f.uxc")
COMBO_EN_REL = ("work/screencolor-port/round7/a7c2-combo-menu/_work/a7c2/"
                "string_english_f.uxc")

STOCK_EN_SHA = "1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd"
STOCK_EN_SIZE = 145660
STOCK_ZH_SHA = "64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482"
STOCK_ZH_SIZE = 125912
COMBO_ZH_SHA = "73a667778628b277317789aacf0d151ba442f0546dfd51948f217273cd27e1b8"
COMBO_ZH_SIZE = 127572
COMBO_EN_SHA = STOCK_EN_SHA
COMBO_EN_SIZE = STOCK_EN_SIZE

EN_CAND_SHA = "818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7"
EN_CAND_SIZE = 146472
ZH_CAND_SHA = "37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4"
ZH_CAND_SIZE = 126640

SC_BLOCK_SHA = "248ac86b936f1ef4a90145a2ad076b443e37255d60001de93d65a7fbbfd99a56"

SWITCH_IDS = [0x021C600E, 0x021C600F]
ROW_IDS = list(range(0x021C602A, 0x021C6030))
TEMP_IDS = list(range(0x021C6030, 0x021C6037))
TINT_IDS = list(range(0x021C6037, 0x021C6046))
SPARE_IDS = [0x021C6046]
ALL_IDS = SWITCH_IDS + ROW_IDS + TEMP_IDS + TINT_IDS + SPARE_IDS
REQUIRED_IDS = [i for i in ALL_IDS if i not in SPARE_IDS]
SC_IDS = list(range(0x021C602A, 0x021C6046))
COMBO_OTHER_IDS = list(range(0x021C6001, 0x021C6019))
COMBO_OTHER_REUSED = [0x021C600E, 0x021C600F]
COMBO_OTHER_EXCLUDED = [i for i in COMBO_OTHER_IDS if i not in COMBO_OTHER_REUSED]

# Lead-specified EN wording (task-109), independently transcribed for audit.
EN_SPEC = {
    0x021C600E: "Off",
    0x021C600F: "On",
    0x021C602A: "Screen Color Calibration",
    0x021C602B: "Enable real-time rear LCD color temperature and tint adjustment. Off restores stock pass-through.",
    0x021C602C: "Screen Color Temp",
    0x021C602D: "Adjust rear LCD color temperature along the warm-cool axis (Warm A4..A1 / Standard / Cool B1..B2).",
    0x021C602E: "Screen Tint",
    0x021C602F: "Adjust rear LCD tint along the green-magenta axis (Green G+6..G+0.5 / Standard / Magenta M+0.5..M+6).",
    0x021C6030: "Warm +4 (A4)",
    0x021C6031: "Warm +3 (A3)",
    0x021C6032: "Warm +2 (A2)",
    0x021C6033: "Warm +1 (A1)",
    0x021C6034: "Standard (0)",
    0x021C6035: "Cool -1 (B1)",
    0x021C6036: "Cool -2 (B2)",
    0x021C6037: "Green G+6",
    0x021C6038: "Green G+5",
    0x021C6039: "Green G+4",
    0x021C603A: "Green G+3",
    0x021C603B: "Green G+2",
    0x021C603C: "Green G+1",
    0x021C603D: "Green G+0.5",
    0x021C603E: "Standard (0)",
    0x021C603F: "Magenta M+0.5",
    0x021C6040: "Magenta M+1",
    0x021C6041: "Magenta M+2",
    0x021C6042: "Magenta M+3",
    0x021C6043: "Magenta M+4",
    0x021C6044: "Magenta M+5",
    0x021C6045: "Magenta M+6",
    0x021C6046: "Stock Neutral",
}
SPARE_ZH = "原厂直通"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rid_hex(rid: int) -> str:
    return f"0x{rid:08X}"


class AuditError(RuntimeError):
    pass


def decode(raw: bytes, name: str) -> dict:
    if len(raw) < 16 or raw[:8] != MAGIC:
        raise AuditError(f"{name}: bad magic")
    kind, group, desc = struct.unpack_from("<HHI", raw, 8)
    count = desc & 0x1FFF
    if (kind, group) != (KIND, GROUP):
        raise AuditError(f"{name}: kind/group {kind}/{group} != {KIND}/{GROUP}")
    if count != COUNT or desc != count | (((count + 1) & ~1) << 12):
        raise AuditError(f"{name}: bad descriptor 0x{desc:08x} count {count}")
    base = (INDEX_OFF + count * 2 + 3) & ~3
    if base != DATA_BASE or len(raw) % 4:
        raise AuditError(f"{name}: base {base} / len {len(raw)}")
    ptrs = list(struct.unpack_from("<%dH" % count, raw, INDEX_OFF))
    entries = {}
    for i, p in enumerate(ptrs):
        if p == EMPTY:
            continue
        rid = RID_BASE + i
        at = base + p * 4
        if at + 5 > len(raw):
            raise AuditError(f"{name}: pointer out of range at index {i}")
        if struct.unpack_from("<I", raw, at)[0] != (RECORD_MAGIC | (rid & 0xFFFFFF)):
            raise AuditError(f"{name}: record magic mismatch at index {i}")
        end = raw.find(b"\x00", at + 4)
        if end < 0:
            raise AuditError(f"{name}: unterminated record at index {i}")
        text = raw[at + 4:end].decode("utf-8")
        payload = end + 1 - at
        pad = (-(payload + at - base)) % 4
        rlen = payload + pad
        entries[rid] = {"text": text, "pointer": p, "offset": at, "len": rlen,
                        "record": raw[at:at + rlen]}
    return {"kind": kind, "group": group, "count": count, "desc": desc, "base": base,
            "pointers": ptrs, "entries": entries, "nonempty": len(entries), "raw": raw}


def record_bytes(rid: int, text: str) -> bytes:
    return struct.pack("<I", RECORD_MAGIC | (rid & 0xFFFFFF)) + text.encode("utf-8") + b"\x00"


def rebuild(stock: dict, texts: dict[int, str]) -> bytes:
    """Independent append-only rebuild (empty slots only; data_base alignment)."""
    base = stock["base"]
    target = bytearray(stock["raw"])
    for rid in sorted(texts):
        idx = rid - RID_BASE
        off = INDEX_OFF + 2 * idx
        if struct.unpack_from("<H", target, off)[0] != EMPTY:
            raise AuditError(f"slot {rid_hex(rid)} not empty in stock")
        pad = (-(len(target) - base)) % 4
        target.extend(b"\x00" * pad)
        ptr = (len(target) - base) // 4
        struct.pack_into("<H", target, off, ptr)
        target.extend(record_bytes(rid, texts[rid]))
        target.extend(b"\x00" * ((-(len(target) - base)) % 4))
    return bytes(target)


def diff_runs(before: bytes, after: bytes) -> list[tuple[str, int, int, int]]:
    runs = []
    n = len(before)
    i = 0
    while i < n:
        if before[i] != after[i]:
            j = i + 1
            while j < n and before[j] != after[j]:
                j += 1
            runs.append(("edit", i, j - i, j - i))
            i = j
        else:
            i += 1
    if len(after) > n:
        runs.append(("append", n, 0, len(after) - n))
    elif len(after) < n:
        runs.append(("truncate", len(after), n - len(after), 0))
    return runs


def verify_candidate(stock: dict, cand_raw: bytes, expected_new: dict[int, str], lang: str,
                     *, excluded_ids: list[int] | None = None) -> list[str]:
    """Return a list of violations for a candidate; empty list means clean."""
    v: list[str] = []
    try:
        cand = decode(cand_raw, f"{lang}-candidate")
    except Exception as exc:  # noqa: BLE001
        return [f"decode: {exc}"]
    if (cand["kind"], cand["group"], cand["count"], cand["desc"], cand["base"]) != (
            stock["kind"], stock["group"], stock["count"], stock["desc"], stock["base"]):
        v.append("header/resource fields changed")
    new_ids = set(cand["entries"]) - set(stock["entries"])
    if new_ids != set(expected_new):
        extra = sorted(new_ids - set(expected_new))
        missing = sorted(set(expected_new) - new_ids)
        v.append(f"new label set differs: extra={[rid_hex(r) for r in extra]} missing={[rid_hex(r) for r in missing]}")
    for rid, ent in stock["entries"].items():
        got = cand["entries"].get(rid)
        if got is None or got["text"] != ent["text"]:
            v.append(f"old entry 0x{rid:08X} changed")
            break
    for rid, ent in stock["entries"].items():
        got = cand["entries"].get(rid)
        if got is not None and (got["pointer"], got["offset"], got["len"]) != (
                ent["pointer"], ent["offset"], ent["len"]):
            v.append(f"old entry 0x{rid:08X} metadata changed")
            break
    for rid, text in expected_new.items():
        got = cand["entries"].get(rid)
        if got is None:
            v.append(f"expected new label 0x{rid:08X} missing")
        elif got["text"] != text:
            v.append(f"label 0x{rid:08X} text mismatch: {got['text']!r} != {text!r}")
    for rid in (excluded_ids or []):
        if cand["pointers"][rid - RID_BASE] != EMPTY:
            v.append(f"excluded combo label 0x{rid:08X} was added")
    # pre-EOF byte-identity outside the target index entries
    allowed = set()
    for rid in expected_new:
        off = INDEX_OFF + 2 * (rid - RID_BASE)
        allowed.update((off, off + 1))
    n_common = min(len(stock["raw"]), len(cand_raw))
    if len(cand_raw) <= len(stock["raw"]):
        v.append("candidate does not grow")
    for pos in range(len(stock["raw"])):
        if pos not in allowed and cand_raw[pos] != stock["raw"][pos]:
            v.append(f"pre-EOF byte changed outside target index at 0x{pos:x}")
            break
    if cand["nonempty"] != stock["nonempty"] + len(expected_new):
        v.append(f"nonempty {cand['nonempty']} != {stock['nonempty']} + {len(expected_new)}")
    runs = diff_runs(stock["raw"], cand_raw)
    exp_append = len(cand_raw) - len(stock["raw"])
    exp_runs = [("edit", 44, 4, 4), ("edit", 100, 58, 58), ("append", len(stock["raw"]), 0, exp_append)]
    if runs != exp_runs:
        v.append(f"diff geometry {runs} != {exp_runs}")
    # appended records must be exactly the new labels, in ascending ID order
    new_sorted = sorted(expected_new)
    tail = cand_raw[len(stock["raw"]):]
    expect_tail = b""
    for rid in new_sorted:
        rec = record_bytes(rid, expected_new[rid])
        expect_tail += rec
        expect_tail += b"\x00" * ((-(len(expect_tail) + len(stock["raw"]) - DATA_BASE)) % 4)
    if tail != expect_tail:
        v.append("appended tail bytes differ from expected record sequence")
    return v


class Audit:
    def __init__(self):
        self.checks = []
        self.lines = []
        self.details = {}

    def check(self, cid: str, group: str, name: str, ok: bool, detail: str = "") -> None:
        status = "PASS" if ok else "FAIL"
        self.checks.append({"id": cid, "group": group, "name": name,
                            "status": status, "detail": detail})
        line = f"[{status}] {cid:6s} {name}" + (f" :: {detail}" if detail else "")
        self.lines.append(line)
        print(line)

    def emit(self, text: str) -> None:
        self.lines.append(text)
        print(text)

    def summary(self) -> dict:
        p = sum(1 for c in self.checks if c["status"] == "PASS")
        f = sum(1 for c in self.checks if c["status"] == "FAIL")
        return {"total": len(self.checks), "pass": p, "fail": f, "skip": 0}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Independent audit of V4 _f UXC candidates")
    ap.add_argument("--ws", default=str(HERE.parents[4]))
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)
    ws = Path(args.ws).resolve()
    A = Audit()

    # ---------------- inputs ----------------
    def read(rel: str) -> bytes:
        return (ws / rel).read_bytes()

    stock_en_raw = read(STOCK_EN_REL)
    stock_zh_raw = read(STOCK_ZH_REL)
    combo_zh_raw = read(COMBO_ZH_REL)
    combo_en_raw = read(COMBO_EN_REL)
    en_raw = (HERE / "candidates/uxc_f_en.uxc").read_bytes()
    zh_raw = (HERE / "candidates/uxc_f_zh.uxc").read_bytes()
    labels_doc = json.loads((HERE / "labels.json").read_text(encoding="utf-8"))
    hints_doc = json.loads((HERE / "stage2_hints.json").read_text(encoding="utf-8"))

    A.check("I1", "inputs", "stock EN _f sha/size = 1474d39e… / 145,660",
            sha(stock_en_raw) == STOCK_EN_SHA and len(stock_en_raw) == STOCK_EN_SIZE,
            f"{sha(stock_en_raw)[:16]}… {len(stock_en_raw)}")
    A.check("I2", "inputs", "stock ZH _f sha/size = 64530df8… / 125,912",
            sha(stock_zh_raw) == STOCK_ZH_SHA and len(stock_zh_raw) == STOCK_ZH_SIZE,
            f"{sha(stock_zh_raw)[:16]}… {len(stock_zh_raw)}")
    A.check("I3", "inputs", "A7C2 combo ZH _f sha/size = 73a66777… / 127,572",
            sha(combo_zh_raw) == COMBO_ZH_SHA and len(combo_zh_raw) == COMBO_ZH_SIZE,
            f"{sha(combo_zh_raw)[:16]}… {len(combo_zh_raw)}")
    A.check("I4", "inputs", "A7C2 combo EN _f == stock EN _f (byte-identical)",
            combo_en_raw == stock_en_raw and sha(combo_en_raw) == COMBO_EN_SHA,
            "1474d39e… 145,660 B")

    stock_en = decode(stock_en_raw, "stock_en")
    stock_zh = decode(stock_zh_raw, "stock_zh")
    combo_zh = decode(combo_zh_raw, "combo_zh")
    cand_en = decode(en_raw, "cand_en")
    cand_zh = decode(zh_raw, "cand_zh")

    A.check("I5", "stock", "EN resource: kind 8 / group 227 / count 3799 / base 0x1DC0",
            (stock_en["kind"], stock_en["group"], stock_en["count"], stock_en["base"]) ==
            (KIND, GROUP, COUNT, DATA_BASE),
            f"desc=0x{stock_en['desc']:x}")
    A.check("I6", "stock", "ZH resource: kind 8 / group 227 / count 3799 / base 0x1DC0",
            (stock_zh["kind"], stock_zh["group"], stock_zh["count"], stock_zh["base"]) ==
            (KIND, GROUP, COUNT, DATA_BASE),
            f"desc=0x{stock_zh['desc']:x}")
    for lang, st, raw in (("EN", stock_en, stock_en_raw), ("ZH", stock_zh, stock_zh_raw)):
        last_rid = max(st["entries"])
        last_end = st["entries"][last_rid]["offset"] + st["entries"][last_rid]["len"]
        A.check(f"I7-{lang}", "stock", f"{lang}: 2701 nonempty entries, final record ends at EOF, pad 0000",
                st["nonempty"] == 2701 and last_end == len(raw) and
                raw[INDEX_OFF + 2 * COUNT:DATA_BASE] == b"\x00\x00",
                f"nonempty={st['nonempty']} last_end={last_end} size={len(raw)}")
    for lang, st in (("EN", stock_en), ("ZH", stock_zh)):
        occupied = [rid for rid in ALL_IDS if st["pointers"][rid - RID_BASE] != EMPTY]
        A.check(f"I8-{lang}", "stock", f"{lang}: all 31 target slots empty (0xFFFF)",
                not occupied, f"occupied={[rid_hex(r) for r in occupied]}")
    A.check("I9", "combo", "combo ZH: 52 new labels = 28 screen-color + 24 other; old 2701 texts unchanged",
            combo_zh["nonempty"] == 2753 and
            all(combo_zh["entries"][rid]["text"] == stock_zh["entries"][rid]["text"]
                for rid in stock_zh["entries"]),
            f"nonempty={combo_zh['nonempty']} new={combo_zh['nonempty'] - stock_zh['nonempty']}")
    combo_new = sorted(set(combo_zh["entries"]) - set(stock_zh["entries"]))
    A.check("I10", "combo", "combo ZH new-ID set == 0x021C6001..18 ∪ 0x021C602A..45",
            combo_new == sorted(COMBO_OTHER_IDS + SC_IDS),
            f"{len(combo_new)} ids")
    combo_missing = [rid for rid in REQUIRED_IDS if rid not in combo_zh["entries"]]
    A.check("I11", "combo", "combo ZH contains all 30 required labels; spare 0x021C6046 absent",
            not combo_missing and 0x021C6046 not in combo_zh["entries"] and
            combo_zh["pointers"][0x021C6046 - RID_BASE] == EMPTY,
            f"missing={[rid_hex(r) for r in combo_missing]} spare_ptr=0x{combo_zh['pointers'][0x021C6046 - RID_BASE]:04x}")
    excluded_ok = all(rid in combo_zh["entries"] for rid in COMBO_OTHER_EXCLUDED)
    A.check("I12", "combo", "combo ZH has the 22 excluded 'other' labels (not to be copied)",
            excluded_ok and len(COMBO_OTHER_EXCLUDED) == 22,
            f"excluded={len(COMBO_OTHER_EXCLUDED)}")

    # ---------------- candidates: pinned sha/size + independent rebuild ----------------
    A.check("C1", "candidate", "EN candidate sha/size = 81887923… / 146,472 B",
            sha(en_raw) == EN_CAND_SHA and len(en_raw) == EN_CAND_SIZE,
            f"{sha(en_raw)} {len(en_raw)}")
    A.check("C2", "candidate", "ZH candidate sha/size = 37e982c8… / 126,640 B",
            sha(zh_raw) == ZH_CAND_SHA and len(zh_raw) == ZH_CAND_SIZE,
            f"{sha(zh_raw)} {len(zh_raw)}")
    zh_expect = {rid: (combo_zh["entries"][rid]["text"] if rid in combo_zh["entries"] else SPARE_ZH)
                 for rid in ALL_IDS}
    en_expect = {rid: EN_SPEC[rid] for rid in ALL_IDS}
    try:
        en_rebuild = rebuild(stock_en, en_expect)
        en_rebuild_ok = en_rebuild == en_raw
        en_rebuild_err = ""
    except Exception as exc:  # noqa: BLE001
        en_rebuild_ok, en_rebuild_err = False, str(exc)
    try:
        zh_rebuild = rebuild(stock_zh, zh_expect)
        zh_rebuild_ok = zh_rebuild == zh_raw
        zh_rebuild_err = ""
    except Exception as exc:  # noqa: BLE001
        zh_rebuild_ok, zh_rebuild_err = False, str(exc)
    A.check("C3", "candidate", "EN candidate == independent rebuild from stock + lead EN texts",
            en_rebuild_ok, en_rebuild_err or f"sha {sha(en_rebuild)[:16]}…")
    A.check("C4", "candidate", "ZH candidate == independent rebuild from stock + combo ZH texts (+spare)",
            zh_rebuild_ok, zh_rebuild_err or f"sha {sha(zh_rebuild)[:16]}…")

    for lang, cand, stock in (("EN", cand_en, stock_en), ("ZH", cand_zh, stock_zh)):
        A.check(f"C5-{lang}", "candidate", f"{lang}: header/resource fields unchanged",
                (cand["kind"], cand["group"], cand["count"], cand["desc"], cand["base"]) ==
                (stock["kind"], stock["group"], stock["count"], stock["desc"], stock["base"]),
                f"desc=0x{cand['desc']:x} base=0x{cand['base']:x}")
        A.check(f"C6-{lang}", "candidate", f"{lang}: nonempty 2701 -> 2732 (+31); 1067 slots still 0xFFFF",
                cand["nonempty"] == 2732 and cand["pointers"].count(EMPTY) == COUNT - 2732,
                f"nonempty={cand['nonempty']} empty={cand['pointers'].count(EMPTY)}")
        new_ids = sorted(set(cand["entries"]) - set(stock["entries"]))
        A.check(f"C7-{lang}", "candidate", f"{lang}: new label set == the 31 expected IDs only",
                new_ids == sorted(ALL_IDS), f"new={len(new_ids)} ids")
        old_bad = [rid for rid, e in stock["entries"].items()
                   if cand["entries"].get(rid, {}).get("text") != e["text"]]
        A.check(f"C8-{lang}", "candidate", f"{lang}: all 2701 stock entries decode to identical text",
                not old_bad, f"unchanged=2701 mismatches={[rid_hex(r) for r in old_bad[:5]]}")
        old_meta_bad = [rid for rid, e in stock["entries"].items()
                        if (cand["entries"][rid]["pointer"], cand["entries"][rid]["offset"],
                            cand["entries"][rid]["len"]) != (e["pointer"], e["offset"], e["len"])]
        A.check(f"C9-{lang}", "candidate", f"{lang}: stock entries keep identical pointer/offset/len",
                not old_meta_bad, f"mismatches={[rid_hex(r) for r in old_meta_bad[:5]]}")
        excluded_bad = [rid for rid in COMBO_OTHER_EXCLUDED
                        if cand["pointers"][rid - RID_BASE] != EMPTY]
        A.check(f"C10-{lang}", "candidate", f"{lang}: combo's 22 excluded 'other' labels remain empty",
                not excluded_bad, f"non-empty={[rid_hex(r) for r in excluded_bad]}")
        # index table: only the target 31 entries changed
        target_offsets = set()
        for rid in ALL_IDS:
            o = INDEX_OFF + 2 * (rid - RID_BASE)
            target_offsets.update((o, o + 1))
        idx_bad = [p for p in range(INDEX_OFF, INDEX_OFF + 2 * COUNT)
                   if p not in target_offsets and cand["raw"][p] != stock["raw"][p]]
        A.check(f"C11-{lang}", "candidate", f"{lang}: index table unchanged outside the 31 target entries",
                not idx_bad, f"first_bad={hex(idx_bad[0]) if idx_bad else '-'}")
        # pre-EOF byte identity
        pre_bad = [p for p in range(len(stock["raw"]))
                   if p not in target_offsets and cand["raw"][p] != stock["raw"][p]]
        A.check(f"C12-{lang}", "candidate", f"{lang}: all pre-EOF bytes identical outside target index entries",
                not pre_bad, f"first_bad={hex(pre_bad[0]) if pre_bad else '-'}")
        # appended tail: starts at stock EOF, records exactly the 31 labels
        runs = diff_runs(stock["raw"], cand["raw"])
        exp_append = len(cand["raw"]) - len(stock["raw"])
        A.check(f"C13-{lang}", "candidate", f"{lang}: exactly 3 diff windows: edit@44(4) + edit@100(58) + append@{len(stock['raw'])}",
                runs == [("edit", 44, 4, 4), ("edit", 100, 58, 58),
                         ("append", len(stock["raw"]), 0, exp_append)],
                f"runs={runs}")
        # all 31 target records sequential in ascending ID order from EOF
        seq_ok = True
        pos = len(stock["raw"])
        for rid in sorted(ALL_IDS):
            ent = cand["entries"][rid]
            expected_text = en_expect[rid] if lang == "EN" else zh_expect[rid]
            rec = record_bytes(rid, expected_text)
            pad = (-(len(rec) + pos - DATA_BASE)) % 4
            expect = rec + b"\x00" * pad
            if ent["offset"] != pos or ent["len"] != len(expect) or \
                    cand["raw"][pos:pos + len(expect)] != expect:
                seq_ok = False
                break
            pos += len(expect)
        A.check(f"C14-{lang}", "candidate", f"{lang}: 31 appended records are sequential from stock EOF (ascending ID, base-aligned)",
                seq_ok and pos == len(cand["raw"]), f"tail_start={len(stock['raw'])} tail_end={pos}")

    # ---------------- ZH combo byte-level comparison ----------------
    zh_compare = {"required": {}, "screen_color_block": {}, "summary": {}}
    rec_eq = 0
    for rid in REQUIRED_IDS:
        cent = combo_zh["entries"][rid]
        zent = cand_zh["entries"][rid]
        cbytes = combo_zh_raw[cent["offset"]:cent["offset"] + cent["len"]]
        zbytes = zh_raw[zent["offset"]:zent["offset"] + zent["len"]]
        eq = cbytes == zbytes
        rec_eq += int(eq)
        zh_compare["required"][rid_hex(rid)] = {
            "combo_text": cent["text"], "candidate_text": zent["text"],
            "utf8_equal": cent["text"].encode("utf-8") == zent["text"].encode("utf-8"),
            "combo_record_offset": cent["offset"], "combo_record_len": cent["len"],
            "candidate_record_offset": zent["offset"], "candidate_record_len": zent["len"],
            "combo_record_hex": cbytes.hex(), "candidate_record_hex": zbytes.hex(),
            "record_bytes_equal": eq,
        }
    A.check("Z1", "zh-combo", "ZH: 30/30 required labels: UTF-8 text + full record bytes == combo",
            rec_eq == 30 and all(m["utf8_equal"] for m in zh_compare["required"].values()),
            f"record bytes equal {rec_eq}/30")
    sc_combo_start = combo_zh["entries"][0x021C602A]["offset"]
    sc_combo_block = combo_zh_raw[sc_combo_start:]
    sc_cand_start = cand_zh["entries"][0x021C602A]["offset"]
    sc_cand_end = cand_zh["entries"][0x021C6045]["offset"] + cand_zh["entries"][0x021C6045]["len"]
    sc_cand_block = zh_raw[sc_cand_start:sc_cand_end]
    zh_compare["screen_color_block"] = {
        "combo_offset": sc_combo_start, "combo_len": len(sc_combo_block),
        "combo_sha256": sha(sc_combo_block),
        "candidate_offset": sc_cand_start, "candidate_len": len(sc_cand_block),
        "candidate_sha256": sha(sc_cand_block),
        "bytes_equal": sc_combo_block == sc_cand_block,
        "ids": [rid_hex(r) for r in SC_IDS],
    }
    A.check("Z2", "zh-combo", "ZH: contiguous 28-record screen-color block (692 B) == combo SC block",
            sc_combo_block == sc_cand_block and len(sc_cand_block) == 692 and
            sha(sc_cand_block) == SC_BLOCK_SHA and sc_combo_start == 126880 and sc_cand_start == 125928,
            f"cand@{sc_cand_start} len {len(sc_cand_block)} sha {sha(sc_cand_block)[:16]}… == combo@{sc_combo_start}")
    ef_ok = True
    for rid in [0x021C600E, 0x021C600F]:
        c = combo_zh["entries"][rid]
        z = cand_zh["entries"][rid]
        cb = combo_zh_raw[c["offset"]:c["offset"] + c["len"]]
        zb = zh_raw[z["offset"]:z["offset"] + z["len"]]
        if cb != zb:
            ef_ok = False
        zh_compare["required"][rid_hex(rid)]["combo_record_hex"] = cb.hex()
    A.check("Z3", "zh-combo", "ZH: 0x021C600E/0F records equal combo's 关/开 records",
            ef_ok, "Off/On record bytes identical")
    A.check("Z4", "zh-combo", "ZH: spare 0x021C6046 not from combo; text = lead-spec 原厂直通",
            cand_zh["entries"][0x021C6046]["text"] == SPARE_ZH and
            0x021C6046 not in combo_zh["entries"],
            f"{cand_zh['entries'][0x021C6046]['text']!r}")
    zh_compare["summary"] = {"required_record_bytes_equal": rec_eq, "required_total": 30,
                             "screen_color_block_equal": sc_combo_block == sc_cand_block,
                             "spare_from_lead": True, "excluded_other_count": len(COMBO_OTHER_EXCLUDED)}

    # ---------------- EN wording comparison ----------------
    en_compare = {"labels": {}, "summary": {}}
    diffs = []
    for rid in ALL_IDS:
        actual = cand_en["entries"][rid]["text"]
        spec = EN_SPEC[rid]
        eq = actual == spec
        if not eq:
            diffs.append(rid_hex(rid))
        en_compare["labels"][rid_hex(rid)] = {"spec_en": spec, "candidate_en": actual,
                                              "equal": eq, "utf8_len": len(actual.encode("utf-8"))}
    en_compare["summary"] = {"matched": len(ALL_IDS) - len(diffs), "total": len(ALL_IDS),
                             "differences": diffs, "wording_source": "lead-spec task-109 (verbatim)"}
    A.check("E1", "en-spec", "EN: 31/31 labels exactly equal lead-specified wording (0 differences)",
            not diffs, f"diffs={diffs}")
    ws_bad = [rid_hex(rid) for rid in ALL_IDS
              if cand_en["entries"][rid]["text"] != cand_en["entries"][rid]["text"].strip()
              or "  " in cand_en["entries"][rid]["text"]]
    A.check("E2", "en-spec", "EN: no leading/trailing/double spaces; all nonempty",
            not ws_bad and all(cand_en["entries"][rid]["text"] for rid in ALL_IDS),
            f"bad={ws_bad}")
    ascii_bad = [rid_hex(rid) for rid in ALL_IDS
                 if not cand_en["entries"][rid]["text"].isascii()]
    A.check("E3", "en-spec", "EN: all 31 strings are pure ASCII (UTF-8 length == char length)",
            not ascii_bad, f"non-ascii={ascii_bad}")
    # no occurrence of CJK in EN candidate's 31 new labels; ZH candidate has no ASCII-only title
    cjk_bad = [rid_hex(rid) for rid in ALL_IDS
               if not cand_en["entries"][rid]["text"].isascii()]
    A.check("E4", "en-spec", "EN: new labels contain no CJK characters",
            not cjk_bad, f"bad={cjk_bad}")

    # ---------------- full verifier (also used for negatives) ----------------
    en_viol = verify_candidate(stock_en, en_raw, en_expect, "EN", excluded_ids=COMBO_OTHER_EXCLUDED)
    zh_viol = verify_candidate(stock_zh, zh_raw, zh_expect, "ZH", excluded_ids=COMBO_OTHER_EXCLUDED)
    A.check("V1", "verifier", "Independent verifier: EN candidate clean (0 violations)",
            not en_viol, f"violations={en_viol[:5]}")
    A.check("V2", "verifier", "Independent verifier: ZH candidate clean (0 violations)",
            not zh_viol, f"violations={zh_viol[:5]}")

    # negative tests: mutations must be detected by verify_candidate
    negs = {}
    # N1: flip one bit in the appended tail (inside first new record text 'Off')
    mut = bytearray(en_raw)
    mut[len(stock_en_raw) + 5] ^= 0x01
    negs["N1_flip_tail_byte"] = bool(verify_candidate(stock_en, bytes(mut), en_expect, "EN",
                                                     excluded_ids=COMBO_OTHER_EXCLUDED))
    # N2: alter a non-target old entry's first text byte to 'X'
    mut = bytearray(en_raw)
    victim = None
    for rid in sorted(stock_en["entries"]):
        ent = stock_en["entries"][rid]
        if rid in ALL_IDS or not ent["text"]:
            continue
        b0 = en_raw[ent["offset"] + 4:ent["offset"] + 5]
        if b0 != b"X":
            victim = rid
            mut[ent["offset"] + 4] = ord("X")
            break
    negs["N2_alter_old_entry"] = bool(verify_candidate(stock_en, bytes(mut), en_expect, "EN",
                                                      excluded_ids=COMBO_OTHER_EXCLUDED)) and victim is not None
    # N3: add one excluded combo "other" label (0x021C6001) to the EN candidate
    extra_texts = dict(en_expect)
    extra_texts[0x021C6001] = combo_zh["entries"][0x021C6001]["text"]
    mut = rebuild(stock_en, extra_texts)
    negs["N3_extra_excluded_combo_label"] = bool(verify_candidate(stock_en, mut, en_expect, "EN",
                                                                 excluded_ids=COMBO_OTHER_EXCLUDED))
    # N4: alter one ZH character (same byte length): 色 -> 包 in 0x021C602A 屏幕校色
    ent = cand_zh["entries"][0x021C602A]
    mut = bytearray(zh_raw)
    rec_start = ent["offset"] + 4
    old = "屏幕校色".encode("utf-8")
    new = "屏幕校包".encode("utf-8")
    if zh_raw[rec_start:rec_start + len(old)] != old:
        negs["N4_alter_zh_char"] = False
    else:
        mut[rec_start:rec_start + len(old)] = new
        negs["N4_alter_zh_char"] = bool(verify_candidate(stock_zh, bytes(mut), zh_expect, "ZH",
                                                         excluded_ids=COMBO_OTHER_EXCLUDED))
    # N5: clear a non-target old index pointer
    mut = bytearray(en_raw)
    n5_ok = False
    for rid, ent in stock_en["entries"].items():
        if rid not in ALL_IDS:
            off = INDEX_OFF + 2 * (rid - RID_BASE)
            mut[off:off + 2] = b"\xff\xff"
            n5_ok = True
            break
    negs["N5_clear_non_target_index"] = bool(verify_candidate(stock_en, bytes(mut), en_expect, "EN",
                                                              excluded_ids=COMBO_OTHER_EXCLUDED)) and n5_ok
    # N6: truncate candidate by 4 bytes
    negs["N6_truncate_candidate"] = bool(verify_candidate(stock_en, en_raw[:-4], en_expect, "EN",
                                                          excluded_ids=COMBO_OTHER_EXCLUDED))
    for nid, ok in negs.items():
        A.check(nid.split("_")[0], "negative", f"Mutation detected: {nid.split('_', 1)[1]}", ok,
                "verify_candidate reported violations")
    A.check("N7", "negative", "Negative controls: 6/6 mutations detected",
            all(negs.values()) and len(negs) == 6, f"{sum(negs.values())}/{len(negs)}")

    # ---------------- labels.json consistency ----------------
    L = labels_doc
    A.check("L1", "labels", "labels.json schema/task/counts: 31 = 30 required + 1 spare",
            L.get("schema") == "a7cr-v4-uxc-f-labels/v1" and
            L.get("counts") == {"total": 31, "required": 30, "spare": 1, "switch": 2,
                                "row_titles_and_descs": 6, "temp_options": 7, "tint_options": 15} and
            len(L.get("labels", [])) == 31,
            f"labels={len(L.get('labels', []))}")
    ids_json = [x["id"] for x in L["labels"]]
    exp_ids_json = [f"0x{rid:08X}" for rid in sorted(ALL_IDS)]
    A.check("L2", "labels", "labels.json IDs: 31 unique, sorted, == expected set; by_id maps correctly",
            ids_json == exp_ids_json and len(set(ids_json)) == 31 and
            all(L["by_id"][x["id"]] == i for i, x in enumerate(L["labels"])),
            f"{ids_json[0]} .. {ids_json[-1]}")
    req_ok = all(bool(x["required"]) == (int(x["id"], 16) not in SPARE_IDS) for x in L["labels"])
    A.check("L3", "labels", "labels.json required flags: 30 required + spare 0x021C6046 only",
            req_ok and sum(1 for x in L["labels"] if x["required"]) == 30,
            "spare=0x021C6046")
    text_bad = []
    src_bad = []
    for x in L["labels"]:
        rid = int(x["id"], 16)
        if x["en"] != cand_en["entries"][rid]["text"] or x["zh"] != cand_zh["entries"][rid]["text"]:
            text_bad.append(x["id"])
        if x["en"] != EN_SPEC[rid]:
            text_bad.append(x["id"] + ":en")
        if rid in REQUIRED_IDS and x["zh"] != combo_zh["entries"][rid]["text"]:
            text_bad.append(x["id"] + ":zh-combo")
        if rid == 0x021C6046 and x["zh"] != SPARE_ZH:
            text_bad.append(x["id"] + ":zh-spare")
        if rid in REQUIRED_IDS:
            if x["zh_source"] != "a7c2-combo-menu/_work/a7c2/string_simplifiedchinese_f.uxc" or \
                    not x["zh_matches_combo"] or not x.get("combo_record_bytes_equal"):
                src_bad.append(x["id"])
        else:
            if "lead-spec" not in x["zh_source"] or x["zh_matches_combo"]:
                src_bad.append(x["id"])
        if "lead-spec" not in x["en_source"] or not x["en_matches_spec"]:
            src_bad.append(x["id"] + ":en")
    A.check("L4", "labels", "labels.json EN/ZH fields equal decoded candidates + spec/combo (31/31)",
            not text_bad, f"bad={text_bad[:5]}")
    A.check("L5", "labels", "labels.json sources: 30 zh=a7c2-combo, 1 spare zh=lead; all en=lead-spec",
            not src_bad, f"bad={src_bad[:5]}")
    rec_bad = []
    for x in L["labels"]:
        rid = int(x["id"], 16)
        for lang, cand in (("en", cand_en), ("zh", cand_zh)):
            ent = cand["entries"][rid]
            r = x["records"][lang]
            if (r["pointer"], r["offset"], r["record_len"], r["record_sha256"]) != (
                    ent["pointer"], ent["offset"], ent["len"], sha(ent["record"])):
                rec_bad.append(f"{x['id']}:{lang}")
    A.check("L6", "labels", "labels.json per-label record metadata (pointer/offset/len/sha) == candidates (31×2)",
            not rec_bad, f"bad={rec_bad[:5]}")
    cand_meta_ok = True
    cand_meta_detail = []
    for lang, cand_raw, cand, st_size, st_sha in (
            ("en", en_raw, cand_en, STOCK_EN_SIZE, STOCK_EN_SHA),
            ("zh", zh_raw, cand_zh, STOCK_ZH_SIZE, STOCK_ZH_SHA)):
        s = L["candidates"][lang]
        exp_runs = [("edit", 44, 4, 4), ("edit", 100, 58, 58),
                    ("append", st_size, 0, len(cand_raw) - st_size)]
        got_runs = [(w["kind"], w["offset"], w["before_len"], w["after_len"]) for w in s["windows"]]
        exp_stats = {"window_count": 3, "edit_windows": 2, "append_windows": 1,
                     "before_bytes": 62, "after_bytes": 62 + len(cand_raw) - st_size,
                     "changed_bytes": 62, "appended_bytes": len(cand_raw) - st_size,
                     "truncated_bytes": 0, "before_size": st_size, "after_size": len(cand_raw),
                     "growth_bytes": len(cand_raw) - st_size}
        if not (s["sha256"] == sha(cand_raw) and s["size"] == len(cand_raw) and
                s["stock_sha256"] == st_sha and s["stock_size"] == st_size and
                s["growth_bytes"] == len(cand_raw) - st_size and s["stats"] == exp_stats and
                got_runs == exp_runs and len(s["records"]) == 31 and
                s["nonempty_before"] == 2701 and s["nonempty_after"] == 2732):
            cand_meta_ok = False
            cand_meta_detail.append(lang)
        # verify per-record summary entries
        for rec in s["records"]:
            rid = int(rec["id_hex"], 16)
            ent = cand["entries"][rid]
            if (rec["after_pointer"], rec["record_offset"], rec["record_len"], rec["record_sha256"]) != (
                    ent["pointer"], ent["offset"], ent["len"], sha(ent["record"])):
                cand_meta_ok = False
                cand_meta_detail.append(f"{lang}:{rec['id_hex']}")
    A.check("L7", "labels", "labels.json candidate summaries (sha/size/stats/windows/records) match recomputation",
            cand_meta_ok, f"bad={cand_meta_detail[:5]}")
    combo_meta = L["combo"]
    combo_meta_ok = (combo_meta["new_labels_total"] == 52 and combo_meta["screen_color_labels"] == 28 and
                     combo_meta["other_labels"] == 24 and
                     combo_meta["other_reused_as_required"] == ["0x021C600E", "0x021C600F"] and
                     combo_meta["other_excluded_count"] == 22 and
                     combo_meta["other_excluded_ids"] == [f"0x{r:08X}" for r in COMBO_OTHER_EXCLUDED] and
                     combo_meta["zh_source_sha256"] == COMBO_ZH_SHA)
    A.check("L8", "labels", "labels.json combo section: 52 new (28 SC + 24 other), 22 excluded, 2 reused",
            combo_meta_ok, "excluded 22 = 0x021C6001..0D + 0x021C6010..18")
    V = L["verification"]
    verify_ok = (V["stock_targets_empty"] == {"en": True, "zh": True, "count": 31} and
                 V["nonempty"] == {"stock": 2701, "en_candidate": 2732, "zh_candidate": 2732, "added": 31} and
                 V["unchanged_stock_entries"] == 2701 and
                 V["en"] == {"matched_to_lead_spec": 31, "total": 31, "differences": []} and
                 V["zh"]["required_matched_to_combo"] == 30 and V["zh"]["required_total"] == 30 and
                 V["zh"]["record_bytes_equal"] == 30 and V["zh"]["spare_not_in_combo"] is True and
                 V["zh"]["screen_color_28_block"]["candidate_offset"] == 125928 and
                 V["zh"]["screen_color_28_block"]["combo_offset"] == 126880 and
                 V["zh"]["screen_color_28_block"]["candidate_len"] == 692 and
                 V["zh"]["screen_color_28_block"]["candidate_sha256"] == SC_BLOCK_SHA and
                 V["zh"]["screen_color_28_block"]["equal"] is True and
                 V["combo_other_excluded_remain_empty"] is True)
    A.check("L9", "labels", "labels.json verification block matches independent recomputation",
            verify_ok, "all claims reproduced")

    # ---------------- stage2_hints cross-check (deep ext2 audit is separate) ----------------
    H = hints_doc
    cross = []
    for key, lang, inode, d_before, d_after, ib_before, ib_after, size, csha in (
            ("uxc_en", "en", 83666, 143, 144, 288, 290, 146472, EN_CAND_SHA),
            ("uxc_zh", "zh", 83657, 123, 124, 248, 250, 126640, ZH_CAND_SHA)):
        t = H["targets"][key]
        if not (t["inode"] == inode and t["ext2_data_blocks"] == d_before and
                t["ext2_data_blocks_after"] == d_after and t["ext2_needs_new_block"] is True and
                t["i_blocks_sectors"] == ib_before and t["i_blocks_sectors_expected_after"] == ib_after and
                t["candidate_size"] == size and t["candidate_sha256"] == csha and
                t["windows"] == 3 and t["window_counts"] == {"install": 3, "rollback": 3, "zero_change": 2} and
                t["changed_bytes"] == 62 and t["appended_bytes"] == (812 if lang == "en" else 728) and
                t["install_request_bytes"] == (1112 if lang == "en" else 1028) and
                t["runtime_path"].endswith(("string_english_f.uxc" if lang == "en" else "string_simplifiedchinese_f.uxc"))):
            cross.append(key)
    A.check("S1", "hints", "stage2_hints.json targets: inodes/block counts/i_blocks/candidate sha+size",
            not cross, f"bad={cross}")
    A.check("S2", "hints", "stage2_hints.json: window counts/bytes/request size match candidates",
            all(H["targets"][k]["install_request_bytes"] == (1112 if k == "uxc_en" else 1028)
                for k in ("uxc_en", "uxc_zh")) and H["block_size"] == 1024 and
            H["partition_image_sha256"] == "f421588de46a26ee212a745ce94a86fd418aea63c871fbb23a8b7ed423a9701f",
            "EN 1112 B, ZH 1028 B; dump f421588d…")
    A.check("S3", "hints", "stage2_hints.json: func_j do_not_write references present and stock",
            H["do_not_write"]["func_j_en"]["sha256"] == "9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec" and
            H["do_not_write"]["func_j_zh"]["sha256"] == "35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2" and
            H["do_not_write"]["func_j_en"]["inode"] == 83866 and H["do_not_write"]["func_j_zh"]["inode"] == 83647,
            "func_j EN 83866 / ZH 83647 stay stock")

    # ---------------- write evidence ----------------
    summary = A.summary()
    A.emit(f"SUMMARY: {summary['pass']} PASS, {summary['fail']} FAIL, 0 SKIP "
           f"(EN {sha(en_raw)[:16]}… / ZH {sha(zh_raw)[:16]}…; negatives {sum(negs.values())}/{len(negs)})")
    audit_doc = {
        "schema": "a7cr-v4-uxc-f-audit/v1",
        "task": TASK,
        "auditor": "audit_uxc_f.py (independent; no imports of build/ext2 scripts)",
        "inputs": {
            "stock_en": {"sha256": sha(stock_en_raw), "size": len(stock_en_raw)},
            "stock_zh": {"sha256": sha(stock_zh_raw), "size": len(stock_zh_raw)},
            "combo_zh": {"sha256": sha(combo_zh_raw), "size": len(combo_zh_raw)},
            "combo_en": {"sha256": sha(combo_en_raw), "size": len(combo_en_raw),
                         "equals_stock_en": combo_en_raw == stock_en_raw},
        },
        "candidates": {
            "en": {"sha256": sha(en_raw), "size": len(en_raw),
                   "matches_independent_rebuild": en_rebuild_ok,
                   "diff_runs": [list(r) for r in diff_runs(stock_en_raw, en_raw)],
                   "nonempty": cand_en["nonempty"], "empty_slots": cand_en["pointers"].count(EMPTY)},
            "zh": {"sha256": sha(zh_raw), "size": len(zh_raw),
                   "matches_independent_rebuild": zh_rebuild_ok,
                   "diff_runs": [list(r) for r in diff_runs(stock_zh_raw, zh_raw)],
                   "nonempty": cand_zh["nonempty"], "empty_slots": cand_zh["pointers"].count(EMPTY)},
        },
        "zh_combo_compare": zh_compare,
        "en_spec_compare": en_compare,
        "negatives": negs,
        "labels_json_checked": {"labels": 31, "ids_sorted": ids_json == exp_ids_json,
                                "records_checked": 62},
        "stage2_hints_crosscheck": {"targets": ["uxc_en", "uxc_zh"], "bad": cross},
        "checks": A.checks,
        "summary": summary,
    }
    if not args.no_write:
        ev = HERE / "evidence"
        ev.mkdir(exist_ok=True)
        (ev / "audit.json").write_text(json.dumps(audit_doc, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8")
        (ev / "audit-output.txt").write_text("\n".join(A.lines) + "\n", encoding="utf-8")
        (ev / "zh_combo_compare.json").write_text(
            json.dumps(zh_compare, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (ev / "en_spec_compare.json").write_text(
            json.dumps(en_compare, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if summary["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
