#!/usr/bin/env python3
"""Independent verification of the V4-C menu edits (R-prime -> V4 menu layer).

Does NOT import apply_menu_edits.py / build_plan.py.  Recomputes everything from
the raw binaries and the expected spec below.  Supports --variant 15|16 and
--ui-type-b81 so all four combinations can be checked against temporary outputs.

Usage:
  python3 verify_menu_edits.py                       # verify intermediate (main15)
  python3 verify_menu_edits.py --output <file> --variant 16 --ui-type-b81
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
RPRIME = WS / "work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so"
INTER = HERE / "intermediate" / "appFw-menu.so"
LABELS = HERE.parent / "uxc" / "labels.json"
BASE_SHA = "f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26"

# ---- independent constants (from the R-prime binary; see evidence/probe.json) ----
ROWS = {
    "0x7d1": dict(row_va=0x5A45248, list_va=0x5A2E258, n=2, attr=0x7D1,
                  title=0x021C602A, desc=0x021C602B, getter=0x1BA64D8, setter=0x1C11EEC,
                  refresh=0x1C2E970, g2=0x1BA6430),
    "0x7d2": dict(row_va=0x5A313A0, list_va=0x59E9488, n=7, attr=0x7D2,
                  title=0x021C602C, desc=0x021C602D, getter=0x1BA63F8, setter=0x1C11FE0,
                  refresh=0, g2=0x1BA6238),
    "0x7d3": dict(row_va=0x5A3C3F8, list_va=0x59F0C60, n=16, attr=0x7D3,
                  title=0x021C602E, desc=0x021C602F, getter=0x1BA6200, setter=0x1C120D4,
                  refresh=0, g2=0x1BA5E48),
}
TEXT = (0x1660760, 0x20A3F28)          # .text file range
RELA = (0x0F958, 0x1648560)            # .rela.dyn file range
RELRO = (0x51A7718, 0x5BB1000)
PAGE36_VA = 0x51F3870
SR_VA = 0x5A5A0C8
A_REG = (0x51B1868, 0x51B7158)
B_REG = (0x51CC478, 0x51CF8C8)
OPT_REG = (0x51B7178, 0x51CC458)

EXPECT_LABEL_ZH = {
    0x021C600E: "关", 0x021C600F: "开",
    0x021C602A: "屏幕校色", 0x021C602B: "开启后实时调整后背LCD色温与色调。关闭时恢复原厂直通。",
    0x021C602C: "屏幕色温", 0x021C602D: "沿冷暖轴实时调节后背LCD色温（暖 A4..A1 / 标准 / 冷 B1..B2）。",
    0x021C602E: "屏幕色调", 0x021C602F: "沿绿品轴实时调节后背LCD色调（偏绿 G+6..G+0.5 / 标准 / 偏品 M+0.5..M+6）。",
    0x021C6030: "暖 +4 (A4)", 0x021C6031: "暖 +3 (A3)", 0x021C6032: "暖 +2 (A2)",
    0x021C6033: "暖 +1 (A1)", 0x021C6034: "标准 (0)", 0x021C6035: "冷 -1 (B1)", 0x021C6036: "冷 -2 (B2)",
    0x021C6037: "偏绿 G+6", 0x021C6038: "偏绿 G+5", 0x021C6039: "偏绿 G+4", 0x021C603A: "偏绿 G+3",
    0x021C603B: "偏绿 G+2", 0x021C603C: "偏绿 G+1", 0x021C603D: "偏绿 G+0.5", 0x021C603E: "标准 (0)",
    0x021C603F: "偏品 M+0.5", 0x021C6040: "偏品 M+1", 0x021C6041: "偏品 M+2", 0x021C6042: "偏品 M+3",
    0x021C6043: "偏品 M+4", 0x021C6044: "偏品 M+5", 0x021C6045: "偏品 M+6", 0x021C6046: "原厂直通",
}
ALL_LABELS = [0x021C600E, 0x021C600F] + list(range(0x021C602A, 0x021C6047))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def foff(va):
    return va - 0x10000 if va >= 0x51B7718 else va


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def u64(b, o):
    return struct.unpack_from("<Q", b, o)[0]


def q32(b, va):
    return u32(b, foff(va))


def q64(b, va):
    return u64(b, foff(va))


def parse_rela(b):
    """Return list of (index, r_offset, r_info, r_addend) for .rela.dyn."""
    out = []
    o0, sz = RELA
    for i in range(sz // 24):
        ro, ri, ra = struct.unpack_from("<QQQ", b, o0 + i * 24)
        out.append((i, ro, ri, ra))
    return out


def expected_spec(variant: int, ui_b81: bool):
    """Independent expected values: dict name -> (va, old, new, required, field, group)."""
    spec = {}

    def add(name, va, old, new, group, field, required=True):
        spec[name] = dict(name=name, va=va, old=old, new=new, group=group, field=field,
                          required=required)

    for rk, r in ROWS.items():
        rv = r["row_va"]
        add(f"{rk}.title", rv + 0x00, 0x02008776 if rk == "0x7d1" else (0x02008789 if rk == "0x7d2" else 0x0200878F),
            r["title"], rk, "title")
        add(f"{rk}.desc", rv + 0x0C, 0x02008778 if rk == "0x7d1" else (0x0200878A if rk == "0x7d2" else 0x02008790),
            r["desc"], rk, "desc")
        if ui_b81:
            add(f"{rk}.ui_type_0xb81", rv + 0x14, 0x3F4, 0xB81, rk, "ui_type", required=False)
    # 0x7d1 option 0/1 (关 / 开)
    lv = ROWS["0x7d1"]["list_va"]
    add("0x7d1.opt0.title(关)", lv + 0x08, 0x0200A024, 0x021C600E, "0x7d1", "title")
    add("0x7d1.opt0.desc", lv + 0x10, 0x0200877F, 0x021C602B, "0x7d1", "desc")
    add("0x7d1.opt0.value=1(关)", lv + 0x60, 0, 1, "0x7d1", "value")
    lv1 = lv + 0xB8
    add("0x7d1.opt1.title(开)", lv1 + 0x08, 0x0200A00F, 0x021C600F, "0x7d1", "title")
    add("0x7d1.opt1.desc", lv1 + 0x10, 0x0200877E, 0x021C602B, "0x7d1", "desc")
    add("0x7d1.opt1.value=0(开)", lv1 + 0x60, 1, 0, "0x7d1", "value")
    # 0x7d2 7 options
    lv = ROWS["0x7d2"]["list_va"]
    old_titles = [0x02008785, 0x02008784, 0x02008783, 0x02008782, 0x02008786, 0x02008787, 0x02008788]
    old_descs = [0x0200877C, 0x0200877B, 0x0200877A, 0x02008779, 0x0200877D, 0x02008780, 0x02008781]
    for i in range(7):
        oi = lv + i * 0xB8
        add(f"0x7d2.opt{i}.title", oi + 0x08, old_titles[i], 0x021C6030 + i, "0x7d2", "title")
        add(f"0x7d2.opt{i}.desc", oi + 0x10, old_descs[i], 0x021C602D, "0x7d2", "desc")
    # 0x7d3 count + 15 options (+ optional 16th)
    lv = ROWS["0x7d3"]["list_va"]
    row3 = ROWS["0x7d3"]["row_va"]
    add("0x7d3.count", row3 + 0x54, 16, 16 if variant == 16 else 15, "0x7d3", "count")
    old_tint = [0x0200A567, 0x0200A566, 0x0200A565, 0x0200A564, 0x0200A563, 0x0200A562, 0x0200A569,
                0x0200A568, 0x0200A072, 0x0200A073, 0x0200A074, 0x0200A075, 0x0200A076, 0x0200A077,
                0x0200A078]
    for i in range(15):
        oi = lv + i * 0xB8
        add(f"0x7d3.opt{i}.title", oi + 0x08, old_tint[i], 0x021C6037 + i, "0x7d3", "title")
        add(f"0x7d3.opt{i}.desc", oi + 0x10, 0xFFFFFFFF, 0x021C602F, "0x7d3", "desc")
        add(f"0x7d3.opt{i}.value=14-i", oi + 0x60, i, 14 - i, "0x7d3", "value")
    o15 = lv + 15 * 0xB8
    if variant == 16:
        add("0x7d3.opt15.title(原厂直通)", o15 + 0x08, 0x0200A079, 0x021C6046, "0x7d3", "title")
        add("0x7d3.opt15.desc", o15 + 0x10, 0xFFFFFFFF, 0x021C602F, "0x7d3", "desc")
    return spec


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(RPRIME))
    ap.add_argument("--output", default=str(INTER))
    ap.add_argument("--variant", type=int, choices=(15, 16), default=15)
    ap.add_argument("--ui-type-b81", action="store_true")
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-txt", default=None)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)

    a = Path(args.input).read_bytes()
    b = Path(args.output).read_bytes()
    labels = json.load(open(LABELS))
    by_id = {int(x["id"], 16): x for x in labels["labels"]}
    checks, fails = [], []

    def ck(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            fails.append(name)

    spec = expected_spec(args.variant, args.ui_type_b81)
    # ---- basic ----
    ck("input is R-prime", sha(a) == BASE_SHA, sha(a))
    ck("size unchanged", len(a) == len(b) == 99_960_744, (len(a), len(b)))
    ck("ELF header + phdr area unchanged", a[:0x1000] == b[:0x1000])
    ck(".text unchanged (menu edits are data-only; V3/S-A text untouched)",
       a[TEXT[0]:TEXT[0] + TEXT[1]] == b[TEXT[0]:TEXT[0] + TEXT[1]])
    ck(".rela.dyn bytes identical (973540 entries)",
       a[RELA[0]:RELA[0] + RELA[1]] == b[RELA[0]:RELA[0] + RELA[1]])
    for nm, (lo, hi) in [("A registry", A_REG), ("B registry", B_REG), ("option registry", OPT_REG)]:
        ck(f"{nm} bytes unchanged", a[lo:hi] == b[lo:hi])
    # ---- diff runs: every changed byte must be inside an expected changed field ----
    changed_fields = {s["va"]: s for s in spec.values() if s["old"] != s["new"]}
    allowed = set()
    for va in changed_fields:
        f = foff(va)
        allowed.update(range(f, f + 4))
    runs = []
    i = 0
    while i < len(a):
        if a[i] != b[i]:
            j = i
            while j < len(a) and a[j] != b[j]:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    diff_bytes = sum(y - x for x, y in runs)
    outside = [o for x, y in runs for o in range(x, y) if o not in allowed]
    ck("all diff bytes are inside expected edit fields", not outside, outside[:10])
    ck("diff runs == number of changed 4-byte fields",
       len(runs) == len(changed_fields), (len(runs), len(changed_fields)))
    ck("diff bytes == sum of changed bytes in expected fields",
       diff_bytes == sum(sum(1 for k in range(4) if (struct.pack("<I", s["old"])[k] != struct.pack("<I", s["new"])[k]))
                         for s in changed_fields.values()), diff_bytes)
    # ---- field-level old/new ----
    for s in spec.values():
        f = foff(s["va"])
        old = u32(a, f)
        new = u32(b, f)
        ck(f"{s['name']}: old {s['old']:#x} verified", old == s["old"], hex(old))
        ck(f"{s['name']}: new {s['new']:#x}", new == s["new"], hex(new))
    # option fields not in spec must keep old values (unchanged record fields)
    for rk, r in ROWS.items():
        lv = foff(r["list_va"])
        for j in range(r["n"]):
            o = lv + j * 0xB8
            for fld, off, width in [("key", 0, 4), ("key_dup", 4, 4), ("attr", 0x64, 4),
                                    ("visibility", 0x58, 8), ("fn0x90", 0x90, 8), ("fn0x98", 0x98, 8)]:
                rd = u32 if width == 4 else u64
                ck(f"{rk}.opt{j}.{fld} unchanged", rd(a, o + off) == rd(b, o + off))
            if rk == "0x7d3" and j == 15 and args.variant == 15:
                ck("0x7d3.opt15 full record untouched in main15",
                   a[o:o + 0xB8] == b[o:o + 0xB8])
    # ---- row invariants ----
    for rk, r in ROWS.items():
        rv = r["row_va"]
        ck(f"{rk} optlist ptr unchanged", q64(b, rv + 0x58) == r["list_va"], hex(q64(b, rv + 0x58)))
        ck(f"{rk} attr unchanged", q32(b, rv + 0x64) == r["attr"], hex(q32(b, rv + 0x64)))
        ck(f"{rk} getter unchanged", q64(b, rv + 0x78) == r["getter"], hex(q64(b, rv + 0x78)))
        ck(f"{rk} setter unchanged", q64(b, rv + 0x80) == r["setter"], hex(q64(b, rv + 0x80)))
        ck(f"{rk} refresh unchanged", q64(b, rv + 0x88) == r["refresh"], hex(q64(b, rv + 0x88)))
        ck(f"{rk} getter2 unchanged", q64(b, rv + 0xA8) == r["g2"], hex(q64(b, rv + 0xA8)))
        ck(f"{rk} visibility unchanged", q64(b, rv + 0x70) == 0x1BF21C0, hex(q64(b, rv + 0x70)))
        exp_ui = 0xB81 if args.ui_type_b81 else 0x3F4
        ck(f"{rk} ui_type == {exp_ui:#x}", q32(b, rv + 0x14) == exp_ui, hex(q32(b, rv + 0x14)))
        ck(f"{rk} record magic/kind unchanged", a[foff(rv) - 8:foff(rv)] == b[foff(rv) - 8:foff(rv)])
    # ---- values / order / mapping ----
    o = foff(ROWS["0x7d1"]["list_va"])
    ck("0x7d1 order 关(1) -> 开(0)",
       (u32(b, o + 8), u32(b, o + 0x60), u32(b, o + 0xB8 + 8), u32(b, o + 0xB8 + 0x60)) ==
       (0x021C600E, 1, 0x021C600F, 0))
    ck("0x7d1 default stored 1 shows 关", u32(b, o + 0x60) == 1)
    for i in range(7):
        oi = foff(ROWS["0x7d2"]["list_va"]) + i * 0xB8
        ck(f"0x7d2 value {i} -> title 0x{0x021C6030+i:x}", (u32(b, oi + 0x60), u32(b, oi + 8)) == (i, 0x021C6030 + i))
    mapping = []
    o3 = foff(ROWS["0x7d3"]["list_va"])
    for i in range(15):
        oi = o3 + i * 0xB8
        raw = u32(b, oi + 0x60)
        mapping.append({"index": i, "label_id": hex(u32(b, oi + 8)), "zh": by_id[u32(b, oi + 8)]["zh"],
                        "raw_profile": raw, "display": 15 - raw, "cp_tag": f"0xB0|{raw}"})
    ck("0x7d3 raw order 14..0", [m["raw_profile"] for m in mapping] == list(range(14, -1, -1)))
    ck("0x7d3 display order 1..15", [m["display"] for m in mapping] == list(range(1, 16)))
    ck("0x7d3 index7 = 标准 (0), raw 7, display 8",
       mapping[7]["raw_profile"] == 7 and mapping[7]["display"] == 8 and mapping[7]["zh"] == "标准 (0)")
    ck("0x7d3 index0 = 偏绿 G+6, raw 14, display 1",
       mapping[0]["raw_profile"] == 14 and mapping[0]["display"] == 1 and mapping[0]["zh"] == "偏绿 G+6")
    ck("0x7d3 index14 = 偏品 M+6, raw 0, display 15",
       mapping[14]["raw_profile"] == 0 and mapping[14]["display"] == 15 and mapping[14]["zh"] == "偏品 M+6")
    vals = [m["raw_profile"] for m in mapping]
    if args.variant == 15:
        ck("main15: no option value 15 (old stored raw 15 has no match)", 15 not in vals, vals)
        ck("main15: count == 15", q32(b, ROWS["0x7d3"]["row_va"] + 0x54) == 15)
    else:
        o15 = o3 + 15 * 0xB8
        ck("alt16: count == 16", q32(b, ROWS["0x7d3"]["row_va"] + 0x54) == 16)
        ck("alt16: opt15 = 原厂直通 label 0x21c6046, value 15, display 0",
           (u32(b, o15 + 8), u32(b, o15 + 0x60), 15 - u32(b, o15 + 0x60)) == (0x021C6046, 15, 0))
        ck("alt16: opt15 desc = 2f", u32(b, o15 + 0x10) == 0x021C602F)
    # ---- labels: uxc candidate has expected zh + reference counts ----
    for lid, zh in EXPECT_LABEL_ZH.items():
        ck(f"_f {lid:#x} in v4 uxc labels = {zh!r}", lid in by_id and by_id[lid]["zh"] == zh,
           by_id.get(lid, {}).get("zh"))
    ck("all 31 target _f IDs have 0 refs in R-prime", all(a.count(struct.pack("<I", L)) == 0 for L in ALL_LABELS))
    exp = {0x021C600E: 1, 0x021C600F: 1, 0x021C602A: 1, 0x021C602B: 3,
           0x021C602C: 1, 0x021C602D: 8, 0x021C602E: 1, 0x021C602F: 16 if args.variant == 15 else 17}
    for i in range(7):
        exp[0x021C6030 + i] = 1
    for i in range(15):
        exp[0x021C6037 + i] = 1
    exp[0x021C6046] = 0 if args.variant == 15 else 1
    for lid, n in exp.items():
        got = b.count(struct.pack("<I", lid))
        ck(f"_f {lid:#x} refs == {n}", got == n, got)
    ck("unused spare label 0x21c6046 in main15 has 0 refs", args.variant != 15 or b.count(struct.pack("<I", 0x021C6046)) == 0)
    # ---- R-prime invariants: page 0x36 / SR group / 5 relocs / registries ----
    p36 = foff(PAGE36_VA)
    ck("page 0x36 count 12", u32(b, p36 + 8) == 12, u32(b, p36 + 8))
    ents = [(u64(b, p36 + 0x10 + i * 0x18), u64(b, p36 + 0x18 + i * 0x18), u64(b, p36 + 0x20 + i * 0x18)) for i in range(12)]
    ck("page 0x36 entries[9..11] = 0x402/0x403/0x404 -> rows",
       ents[9:] == [(0x402, 0x5A45248, 0), (0x403, 0x5A313A0, 0), (0x404, 0x5A3C3F8, 0)], ents[9:])
    ck("page 0x36 entries[0..8] unchanged", a[p36 + 0x10:p36 + 0x10 + 9 * 0x18] == b[p36 + 0x10:p36 + 0x10 + 9 * 0x18])
    ck("page 0x36 page_id/title unchanged", a[p36:p36 + 8] == b[p36:p36 + 8])
    sr = foff(SR_VA)
    ck("SR group count 2", u32(b, sr + 0x60) == 2, u32(b, sr + 0x60))
    ck("SR children 0x405/0x406",
       [(u64(b, sr + 0x70 + i * 16), u64(b, sr + 0x78 + i * 16)) for i in range(2)] ==
       [(0x405, 0x5A45308), (0x406, 0x5A53970)])
    rels_a = parse_rela(a)
    rels_b = parse_rela(b)
    ck("reloc count 973540", len(rels_a) == len(rels_b) == 973540)
    ck("reloc table (r_offset/r_info/addend) identical", rels_a == rels_b)
    offs = {r[1] for r in rels_b}
    ck("R-prime 5 reloc r_offsets present",
       all(x in offs for x in (0x51F3960, 0x51F3978, 0x51F3990, 0x5A5A140, 0x5A5A150)))
    # no reloc targets any edited/expected field (all 4 bytes)
    for s in list(spec.values()):
        ck(f"{s['name']} field is not a reloc target", not any((s["va"] + k) in offs for k in range(4)))
    # option list references: each optlist VA appears in exactly 2 reloc addends -> OPT registry ptr + parent row+0x58
    add_by = {}
    for i, ro, ri, ra in rels_b:
        add_by.setdefault(ra, []).append((i, ro))
    first_keys = {"0x7d1": 0xBFE, "0x7d2": 0xC00, "0x7d3": 0xC07}
    for rk, r in ROWS.items():
        lv = r["list_va"]
        addends = add_by.get(lv, [])
        ck(f"{rk} optlist first-row referenced by exactly 2 relocs (row+0x58 + OPT registry)",
           sorted(ro for _, ro in addends) == sorted([r["row_va"] + 0x58, 0x51D3150 if rk == "0x7d1" else (0x51D3170 if rk == "0x7d2" else 0x51D31E0)]),
           [(hex(ro), i) for i, ro in addends])
        # full OPT registry check for keys
        found = {}
        for j in range(5423):
            o = OPT_REG[0] + j * 16
            k = u64(b, o)
            if (rk == "0x7d1" and k in (0xBFE, 0xBFF)) or (rk == "0x7d2" and 0xC00 <= k <= 0xC06) or (rk == "0x7d3" and 0xC07 <= k <= 0xC16):
                found[k] = u64(b, o + 8)
        exp_found = {first_keys[rk] + j: r["list_va"] + j * 0xB8 for j in range(r["n"])}
        if rk == "0x7d1":
            exp_found = {0xBFE: 0x5A2E258, 0xBFF: 0x5A2E310}
        ck(f"{rk} option keys -> option rows unchanged in OPT registry", found == exp_found, {hex(k): hex(v) for k, v in found.items()})
    # A registry 0x402/403/404 -> rows
    areg = {}
    for i in range(1424):
        k = u64(b, A_REG[0] + i * 16)
        if k in (0x402, 0x403, 0x404):
            areg[k] = u64(b, A_REG[0] + i * 16 + 8)
    ck("A registry 0x402/403/404 -> 3 rows", areg == {0x402: 0x5A45248, 0x403: 0x5A313A0, 0x404: 0x5A3C3F8},
       {hex(k): hex(v) for k, v in areg.items()})
    # 0x7d1 getter/setter semantics (text untouched; pointers unchanged; R-prime clamp noted)
    ck("0x7d1 getter 0x1ba64d8 / setter 0x1c11eec unchanged",
       q64(b, ROWS["0x7d1"]["row_va"] + 0x78) == 0x1BA64D8 and
       q64(b, ROWS["0x7d1"]["row_va"] + 0x80) == 0x1C11EEC)
    ck("R-prime V3 clamp bytes at 0x1c11f00 still present in menu-only intermediate (V4-A restores stock separately)",
       b[0x1C11F00:0x1C11F04] == bytes.fromhex("33008052"))
    res = {
        "ok": not fails, "variant": args.variant, "ui_type_b81": args.ui_type_b81,
        "input_sha256": sha(a), "result_sha256": sha(b),
        "summary": {"checks": len(checks), "failed": len(fails)},
        "diff": {"runs": len(runs), "bytes": diff_bytes,
                 "expected_changed_fields": len(changed_fields)},
        "mapping": mapping, "checks": checks, "failed": fails,
    }
    print(f"checks {len(checks)} total, {len(fails)} failed")
    for f in fails:
        print("FAIL", f)
    print(f"variant {args.variant} ui_type_b81={args.ui_type_b81} sha {sha(b)} diff runs {len(runs)} bytes {diff_bytes}")
    if not args.no_write and args.variant == 15 and not args.ui_type_b81:
        (HERE / "evidence" / "verify.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
        (HERE / "evidence" / "verify.txt").write_text(
            f"checks {len(checks)} total, {len(fails)} failed\n"
            f"result sha {sha(b)} diff runs {len(runs)} bytes {diff_bytes}\n"
            f"row1 order 关 1 / 开 0\n"
            f"mapping: " + ", ".join(f"{m['display']}={m['zh']}(raw {m['raw_profile']})" for m in mapping) + "\n")
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    if args.out_txt:
        Path(args.out_txt).write_text(
            f"checks {len(checks)} total, {len(fails)} failed\n"
            f"variant {args.variant} ui_type_b81={args.ui_type_b81} sha {sha(b)} diff runs {len(runs)} bytes {diff_bytes}\n")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
