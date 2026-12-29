#!/usr/bin/env python3
"""V4-C: build independent evidence for the menu edit plan.

Reads the R-prime appFw candidate and the workspace-only reference files, writes
evidence/{probe.json,ui_type_analysis.json,raw15_analysis.json,disasm_key_sites.txt}.
Offline only.  Does not modify the candidate or any other directory.
"""
from __future__ import annotations

import hashlib
import json
import struct
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
BASE = WS / "work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so"
V4 = HERE.parent
EV = HERE / "evidence"

ROW_VA = {"0x7d1": 0x5A45248, "0x7d2": 0x5A313A0, "0x7d3": 0x5A3C3F8}
LIST_VA = {"0x7d1": 0x5A2E258, "0x7d2": 0x59E9488, "0x7d3": 0x59F0C60}
LISTS = {"0x7d1": 2, "0x7d2": 7, "0x7d3": 16}
TARGET_LABELS = [0x021C600E, 0x021C600F] + list(range(0x021C602A, 0x021C6047))
RELA_OFF, RELA_SZ = 0xF958, 0x1648560
A_REG = (0x51B1868, 0x51B7158, "menu item registry A")   # file offsets
B_REG = (0x51CC478, 0x51CF8C8, "menu item registry B")
OPT_REG = (0x51B7178, 0x51CC458, "option registry")
PAGE_REGION = (0x51D2000, 0x51E6000, "page tables (file)")


def foff(va: int) -> int:
    return va - 0x10000 if va >= 0x51B7718 else va


def u32(b: bytes, o: int) -> int:
    return struct.unpack_from("<I", b, o)[0]


def u64(b: bytes, o: int) -> int:
    return struct.unpack_from("<Q", b, o)[0]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_rels(b: bytes):
    rels = []
    for i in range(RELA_SZ // 24):
        o = RELA_OFF + i * 24
        ro, ri, ra = struct.unpack_from("<QQq", b, o)
        rels.append((i, ro, ri & 0xFFFFFFFF, ri >> 32, ra & 0xFFFFFFFFFFFFFFFF))
    return rels


def row_rec(b: bytes, row_va: int) -> dict:
    f = foff(row_va)
    return {
        "row_va": hex(row_va), "file_offset": hex(f),
        "magic": hex(u32(b, f - 8)), "kind": hex(u32(b, f - 4)),
        "title": hex(u32(b, f)), "desc": hex(u32(b, f + 0xC)),
        "ui_type_0x14": hex(u32(b, f + 0x14)),
        "count": u32(b, f + 0x54), "optlist": hex(u64(b, f + 0x58)),
        "attr": hex(u32(b, f + 0x64)),
        "visibility": hex(u64(b, f + 0x70)), "getter": hex(u64(b, f + 0x78)),
        "setter": hex(u64(b, f + 0x80)), "refresh": hex(u64(b, f + 0x88)),
        "f0x90": hex(u64(b, f + 0x90)), "f0x98": hex(u64(b, f + 0x98)),
        "f0xa0": hex(u64(b, f + 0xA0)), "getter2": hex(u64(b, f + 0xA8)),
    }


def opt_rec(b: bytes, row_va: int) -> dict:
    f = foff(row_va)
    return {
        "row_va": hex(row_va), "file_offset": hex(f),
        "key": hex(u32(b, f)), "key_dup": hex(u32(b, f + 4)),
        "title": hex(u32(b, f + 8)), "desc": hex(u32(b, f + 0x10)),
        "value": u32(b, f + 0x60), "attr": hex(u32(b, f + 0x64)),
        "visibility": hex(u64(b, f + 0x58)), "fn0x90": hex(u64(b, f + 0x90)),
        "fn0x98": hex(u64(b, f + 0x98)),
    }


def classify_qword_occ(b: bytes, rels, val: int, rels_by_add: dict):
    """Classify every raw u64 little-endian occurrence of val in the base file."""
    pat = struct.pack("<Q", val)
    out = []
    s = 0
    while True:
        i = b.find(pat, s)
        if i < 0:
            break
        s = i + 1
        if RELA_OFF <= i < RELA_OFF + RELA_SZ:
            idx = (i - RELA_OFF) // 24
            ro = rels[idx][1]
            out.append({"file": hex(i), "kind": "rela_addend", "rela_index": idx,
                        "r_offset": hex(ro), "r_offset_va": hex(ro)})
        elif A_REG[0] <= i < A_REG[1] and (i - A_REG[0]) % 16 == 8:
            idx = (i - A_REG[0]) // 16
            out.append({"file": hex(i), "kind": "A_registry_ptr",
                        "key": hex(u64(b, A_REG[0] + idx * 16))})
        elif B_REG[0] <= i < B_REG[1] and (i - B_REG[0]) % 16 == 8:
            idx = (i - B_REG[0]) // 16
            out.append({"file": hex(i), "kind": "B_registry_ptr",
                        "key": hex(u64(b, B_REG[0] + idx * 16))})
        elif OPT_REG[0] <= i < OPT_REG[1] and (i - OPT_REG[0]) % 16 == 8:
            idx = (i - OPT_REG[0]) // 16
            out.append({"file": hex(i), "kind": "OPT_registry_ptr",
                        "key": hex(u64(b, OPT_REG[0] + idx * 16))})
        else:
            # try row/option field / page entry / SR group
            hit = None
            for rk, rv in ROW_VA.items():
                if foff(rv) + 0x58 == i:
                    hit = {"kind": "row_optlist_field", "row": rk}
                elif foff(rv) - 16 <= i < foff(rv) + 0xC0:
                    hit = {"kind": "row_field", "row": rk, "row_off": hex(i - foff(rv))}
            for lk, lv in LIST_VA.items():
                if foff(lv) <= i < foff(lv) + LISTS[lk] * 0xB8:
                    hit = {"kind": "option_record", "list": lk,
                           "index": (i - foff(lv)) // 0xB8,
                           "record_off": hex((i - foff(lv)) % 0xB8)}
            for pgfile in PAGE_FILES:
                if pgfile <= i < pgfile + 0x2E0:
                    hit = {"kind": "page_table_slot", "page_id": hex(u32(b, pgfile)),
                           "slot_index": (i - pgfile - 0x10) // 0x18 if i >= pgfile + 0x10 else -1,
                           "entry_off": hex((i - pgfile - 0x10) % 0x18) if i >= pgfile + 0x10 else None}
                    break
            # SR group children (VA 0x5a5a0c8 -> file 0x5a4a0c8)
            if foff(0x5A5A0C8) + 0x70 <= i < foff(0x5A5A0C8) + 0x70 + 5 * 16:
                hit = {"kind": "sr_group_children",
                       "child_index": (i - foff(0x5A5A0C8) - 0x70) // 16}
            out.append({"file": hex(i), **(hit or {"kind": "unclassified"})})
    return out


def scan_pages(b: bytes):
    """Find the 64 real page-table objects (strict validation)."""
    pages = []
    i = 0x51A7718
    end = 0x5BB1000

    def valid_ptr(ptr):
        if ptr == 0 or ptr > 0x6000000:
            return False
        f = foff(ptr)
        if f < 8 or f + 8 > len(b):
            return False
        return u32(b, f - 8) == 0x4946 or 0x02000000 <= u32(b, f) < 0x02200000

    while i + 16 < end:
        pid, title, cnt, pad = u32(b, i), u32(b, i + 4), u32(b, i + 8), u32(b, i + 12)
        if pid <= 0x45 and 0x02000000 <= title < 0x02200000 and 0 <= cnt <= 30 and pad == 0:
            ok, rows, groups = True, 0, 0
            for j in range(cnt):
                o = i + 16 + j * 24
                key, a, bb = u64(b, o), u64(b, o + 8), u64(b, o + 16)
                if key > 0x1000:
                    ok = False
                    break
                if a:
                    if not valid_ptr(a):
                        ok = False
                        break
                    rows += 1
                if bb:
                    if not valid_ptr(bb):
                        ok = False
                        break
                    groups += 1
            if ok and rows + groups > 0:
                pages.append((i + 0x10000, pid, title, cnt))
                i += 0x2E0
                continue
        i += 4
    return pages


PAGE_FILES: list[int] = []


def main():
    b = BASE.read_bytes()
    assert sha(b) == "f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26"
    assert len(b) == 99_960_744
    rels = parse_rels(b)
    rels_by_add = defaultdict(list)
    rels_by_off = defaultdict(list)
    for (i, ro, typ, sym, ra) in rels:
        rels_by_add[ra].append((i, ro, typ))
        rels_by_off[ro].append((i, typ, ra))

    pages = scan_pages(b)
    PAGE_FILES[:] = [foff(p[0]) for p in pages]

    probe = {
        "schema": "a7cr-v4-menu-edits-probe/v1",
        "base": {"path": str(BASE), "sha256": sha(b), "size": len(b)},
        "relocations": {"count": len(rels), "by_type": dict(Counter(t for _, _, t, _, _ in rels)),
                        "rela_file_range": [hex(RELA_OFF), hex(RELA_OFF + RELA_SZ)]},
        "rows": {k: row_rec(b, v) for k, v in ROW_VA.items()},
        "option_lists": {
            k: {"list_va": hex(LIST_VA[k]), "list_file": hex(foff(LIST_VA[k])),
                "count": LISTS[k],
                "options": [opt_rec(b, LIST_VA[k] + i * 0xB8) for i in range(LISTS[k])]}
            for k in LIST_VA
        },
        "references": {},
        "edited_fields_relocations": {},
        "labels": {},
        "page_0x36": {},
        "sr_group": {},
        "registries": {},
    }

    # references for row VAs and option-list VAs
    for name, val in [("row 0x7d1", ROW_VA["0x7d1"]), ("row 0x7d2", ROW_VA["0x7d2"]),
                      ("row 0x7d3", ROW_VA["0x7d3"]), ("optlist 0x7d1", LIST_VA["0x7d1"]),
                      ("optlist 0x7d2", LIST_VA["0x7d2"]), ("optlist 0x7d3", LIST_VA["0x7d3"])]:
        probe["references"][name] = {
            "value": hex(val),
            "raw_u64_occurrences": classify_qword_occ(b, rels, val, rels_by_add),
            "rela_addends": [{"rela_index": i, "r_offset": hex(ro)}
                             for i, ro, typ in rels_by_add.get(val, [])],
        }

    # every field in the edit plan: relocate?  (targets: row title/desc/ui/count; opt title/desc/value)
    edit_fields = []
    for rk, rv in ROW_VA.items():
        rf = foff(rv)
        for fld, off in [("title", 0), ("desc", 0xC), ("ui_type", 0x14), ("count", 0x54)]:
            edit_fields.append({"name": f"{rk}.{fld}", "va": hex(rv + off), "file": hex(rf + off)})
    for lk, lv in LIST_VA.items():
        lf = foff(lv)
        for i in range(LISTS[lk]):
            for fld, off in [("title", 8), ("desc", 0x10), ("value", 0x60)]:
                edit_fields.append({"name": f"{lk}.opt{i}.{fld}",
                                    "va": hex(lv + i * 0xB8 + off),
                                    "file": hex(lf + i * 0xB8 + off)})
    for e in edit_fields:
        ro = int(e["va"], 16)
        e["relocs_at_field"] = [{"rela_index": i, "type": t, "addend": hex(a)}
                                for i, t, a in rels_by_off.get(ro, [])]
    probe["edited_fields_relocations"] = {
        "count_fields": len(edit_fields),
        "fields_with_reloc": [e for e in edit_fields if e["relocs_at_field"]],
        "all": edit_fields,
    }

    # labels: occurrences in base
    probe["labels"] = {
        hex(L): b.count(struct.pack("<I", L)) for L in TARGET_LABELS
    }

    # page 0x36 and SR group
    base36 = foff(0x51F3870)
    entries = []
    for i in range(u32(b, base36 + 8)):
        o = base36 + 0x10 + i * 0x18
        key, a, bb = u64(b, o), u64(b, o + 8), u64(b, o + 16)
        ent = {"index": i, "key": hex(key), "fieldA": hex(a), "fieldB": hex(bb)}
        if a:
            ent.update({k: v for k, v in row_rec(b, a).items() if k in
                        ("ui_type_0x14", "attr", "count", "title", "desc", "optlist")})
        entries.append(ent)
    probe["page_0x36"] = {"page_id": hex(u32(b, base36)), "title": hex(u32(b, base36 + 4)),
                          "count": u32(b, base36 + 8), "entries": entries}
    g = foff(0x5A5A0C8)
    probe["sr_group"] = {
        "va": "0x5a5a0c8", "title": hex(u32(b, g)), "desc": hex(u32(b, g + 4)),
        "count": u32(b, g + 0x60),
        "children": [{"key": hex(u64(b, g + 0x70 + i * 16)),
                      "row": hex(u64(b, g + 0x78 + i * 16))} for i in range(u32(b, g + 0x60))],
    }

    # registries (counts/keys; file offsets)
    A = [(u64(b, A_REG[0] + i * 16), u64(b, A_REG[0] + i * 16 + 8)) for i in range(1424)]
    B = [(u64(b, B_REG[0] + i * 16), u64(b, B_REG[0] + i * 16 + 8)) for i in range(837)]
    OPT = [(u64(b, OPT_REG[0] + i * 16), u64(b, OPT_REG[0] + i * 16 + 8)) for i in range(5423)]
    probe["registries"] = {
        "A": {"entries": len(A), "unique_keys": len(set(k for k, _ in A)),
              "key_range": [hex(min(k for k, _ in A)), hex(max(k for k, _ in A))],
              "rows_0x402_0x403_0x404": {hex(k): hex(r) for k, r in A if k in (0x402, 0x403, 0x404)}},
        "B": {"entries": len(B), "unique_keys": len(set(k for k, _ in B)),
              "key_range": [hex(min(k for k, _ in B)), hex(max(k for k, _ in B))]},
        "OPT": {"entries": len(OPT), "unique_keys": len(set(k for k, _ in OPT)),
                "key_range": [hex(min(k for k, _ in OPT)), hex(max(k for k, _ in OPT))],
                "optkeys_0xbfe_0xc16": {hex(k): hex(r) for k, r in OPT if 0xBFE <= k <= 0xC16}},
    }

    # ---------- ui_type analysis ----------
    def ui_of(r):
        return u32(b, foff(r) + 0x14)

    def kind_of(r):
        return u32(b, foff(r) - 4)

    def rel_exists(row, off):
        return row + off in rels_by_off

    page_rows = {}
    group_info = {}
    for pva, pid, title, cnt in pages:
        pf = foff(pva)
        for j in range(cnt):
            o = pf + 16 + j * 24
            key, a, bb = u64(b, o), u64(b, o + 8), u64(b, o + 16)
            if a:
                page_rows[a] = (pid, key)
            if bb:
                gf = foff(bb)
                gc = u32(b, gf + 0x60)
                if 0 < gc <= 30 and all(
                        (lambda f: f >= 8 and u32(b, f - 8) == 0x4946)(foff(u64(b, gf + 0x78 + k * 16)))
                        for k in range(gc)):
                    group_info[bb] = (pid, key, [u64(b, gf + 0x78 + k * 16) for k in range(gc)])
    ui_page = Counter(hex(ui_of(r)) for r in page_rows)
    page_bad = [{"page": hex(page_rows[r][0]), "key": hex(page_rows[r][1]), "row": hex(r),
                 "ui_type": hex(ui_of(r)), "attr": hex(u32(b, foff(r) + 0x64))}
                for r in sorted(page_rows) if ui_of(r) != 0xB81]
    group_mixed = []
    ui_group = Counter()
    for bb, (pid, key, children) in group_info.items():
        vals = {ui_of(r) for r in children}
        for r in children:
            ui_group[hex(ui_of(r))] += 1
        if len(vals) > 1:
            group_mixed.append({"group": hex(bb), "page": hex(pid), "key": hex(key),
                                "ui_types": sorted(hex(v) for v in vals)})
    rows_3f4 = []
    for r in set(r for _, r in A + B) | set(page_rows) | {r for _, _, ch in group_info.values() for r in ch}:
        f = foff(r)
        if f >= 8 and f + 0xC0 <= len(b) and u32(b, f - 8) == 0x4946 and ui_of(r) == 0x3F4:
            rows_3f4.append({"row": hex(r), "attr": hex(u32(b, f + 0x64)), "title": hex(u32(b, f)),
                             "count": u32(b, f + 0x54),
                             "in_page": (hex(page_rows[r][0]) if r in page_rows else None),
                             "in_group": [hex(bb) for bb, (_, _, ch) in group_info.items() if r in ch]})

    def field_stats(rowlist):
        out = {}
        for off in (0x88, 0x90, 0x98, 0xA0, 0xA8):
            out[hex(off)] = {
                "nonzero": sum(1 for r in rowlist if u64(b, foff(r) + off) != 0),
                "reloc": sum(1 for r in rowlist if rel_exists(r, off)),
                "total": len(rowlist),
            }
        return out

    page_stock_rows = [r for r in page_rows if r not in ROW_VA.values()]  # exclude the 3 moved rows
    ui_analysis = {
        "schema": "a7cr-v4-menu-edits-ui-type/v1",
        "summary": {
            "pages_found": len(pages),
            "page_rows_total": len(page_rows),
            "page_rows_ui_0xb81": ui_page.get("0xb81", 0),
            "page_rows_not_0xb81": page_bad,
            "groups_valid": len(group_info),
            "group_children_total": sum(len(ch) for _, _, ch in group_info.values()),
            "groups_with_mixed_ui": group_mixed,
            "rows_with_ui_0x3f4_all": rows_3f4,
            "rows_with_ui_0x3f4_count": len(rows_3f4),
        },
        "row_fields_by_type": {
            "page_rows_excluding_Rprime_rows": {
                "n": len(page_stock_rows),
                "ui_types": dict(Counter(hex(ui_of(r)) for r in page_stock_rows)),
                "callbacks": field_stats(page_stock_rows),
            },
            "0x7d1_0x7d2_0x7d3": {
                "n": 3, "ui_types": {hex(ui_of(r)): 1 for r in ROW_VA.values()},
                "callbacks": field_stats([ROW_VA[k] for k in ROW_VA]),
            },
            "all_rows_ui_0x3f4": {
                "n": len(rows_3f4),
                "callbacks": field_stats([int(x["row"], 16) for x in rows_3f4]),
            },
        },
        "page_0x36_stock_rows": {
            "keys": ["0x40e", "0x40f", "0x411", "0x413", "0x414", "0x415", "0x416", "0x417", "0x418"],
            "ui_types": ["0xb81"] * 9,
            "callbacks": field_stats([u64(b, base36 + 0x10 + i * 0x18 + 8)
                                      for i in range(9) if u64(b, base36 + 0x10 + i * 0x18 + 8)]),
        },
        "engine_findings": {
            "registry_map_consumers": {
                "0x1b75074": "B-option registry map lookup (GOT 0x5b92e90 +0xe90): calls node fields +0x48/+0x50",
                "0x1b75188": "OPT option registry map lookup (GOT 0x5b4d4b8 +0x4b8): x22=option row; calls [x22+0x58] (visibility), 0x1b76a20(x22), [x22+0x98], [x22+0x70]",
                "0x1b75334": "T4 map (GOT 0x5b7e068) then A registry map (GOT 0x5b97080 +0x80) at 0x1b75470: x21=row; calls [x21+0x70] (visibility), 0x1b76600(x21), [x21+0xa8] (getter2), [x21+0x78] (getter)",
                "0x1b754e8": "walks A registry: row fields read +0x80/+0xa8/+0xb0/+0x78/+0x98/+0x70 (null-checked callbacks)",
                "0x1b6eb6c": "iterate row optlist (+0x54 count, +0x58 ptr, +0xb8 stride); match option+0x04 key; return option+0x60 value",
                "0x1b6ec3c": "iterate row optlist; match option+0x04 key; load row+0x80 setter; w0 = option+0x60 value; br x1 -> setter receives option VALUE",
                "0x1b76820": "iterate row optlist: +0x54 count, +0x58 ptr; option+0x04 key; calls 0x1b6b364",
                "0x1b76a0c": "ldr w0,[x0,#0xbc]; cmp w0,#0xb81; ccmp; cset eq -> 0xb81 is compared on row+0xbc (record kind), not +0x14",
            },
            "row_0x14_reads_in_engine_region_0x1b6c000_0x1b77000": [
                {"site": "0x1b6d950", "insn": "ldrb w19,[x0,#0x14]", "object": "global state object from 0x2869d6c (not a static row)"},
                {"site": "0x1b6f6d4", "insn": "ldrb w0,[x22,#0x14]", "object": "menu screen/list object (count +0x60, items +0x78 stride 0x10), not a static row"},
                {"site": "0x1b74a2c", "insn": "ldr w19,[x2,#0x14]", "object": "key/event descriptor (other object)"},
                {"site": "0x1b74dcc", "insn": "ldr w0,[x0,#0x14]", "object": "tiny getter on a 0x20-ish descriptor (not row)"},
                {"site": "0x1b76560", "insn": "ldrb w0,[x0,#0x14]", "object": "UI node/object wrapper (function ptr at +0x20, base ptrs at +8/+0x10), not the static row"},
            ],
            "conclusion": "No static row handler in the identified menu-engine region reads row+0x14. Stock page rows all share 0xb81 and SR-group rows share 0x3f4, so +0x14 is a template/group UI-type identifier. Nothing in the appFw menu-engine code proves that 0xb81 is required for a row to be rendered on page 0x36, nor that 0x3f4 is harmless outside the SR group (UI drawing code beyond appFw was not exhaustively analysed). Default: keep 0x3f4 (R-prime behaviour); --ui-type-b81 is an optional edit and the first thing to try if the 3 rows fail to render.",
        },
    }
    (EV / "probe.json").write_text(json.dumps(probe, ensure_ascii=False, indent=1) + "\n")
    (EV / "ui_type_analysis.json").write_text(json.dumps(ui_analysis, ensure_ascii=False, indent=1) + "\n")

    # ---------- raw 15 analysis (pure mapping + workspace facts) ----------
    COLOR = [
        (0, "原厂直通 (V3 display 0, absolute stock)"),
        (1, "偏绿 G+6"), (2, "偏绿 G+5"), (3, "偏绿 G+4"), (4, "偏绿 G+3"),
        (5, "偏绿 G+2"), (6, "偏绿 G+1"), (7, "偏绿 G+0.5"),
        (8, "固件默认 / V4 标准 (0)"), (9, "偏品 M+0.5"), (10, "偏品 M+1"),
        (11, "偏品 M+2"), (12, "偏品 M+3"), (13, "偏品 M+4"), (14, "偏品 M+5"),
        (15, "偏品 M+6"),
    ]
    raw15 = {
        "schema": "a7cr-v4-menu-edits-raw15/v1",
        "v3_mapping": {
            "source": "work/screencolor-port/round7/v3/live/a7cr_live_cp.py",
            "BOOT_PROFILE_RAW": 7,
            "formula": "display = 15 - (raw & 0xf); CP state[6] = raw ^ 7; AP helper On sends tag 0xB0|(getter 0x277963c & 0xf); Off sends (temp=4, profile=15)",
            "raw_to_display": {str(r): {"display": 15 - r, "std_name": (COLOR[15 - r][1] if 15 - r <= 15 else None),
                                        "v4_label_15opt": None} for r in range(16)},
            "v4_15_option": [
                {"menu_index": i, "option_key": hex(0xC07 + i), "value": 14 - i,
                 "display": 15 - (14 - i), "label_id": hex(0x021C6037 + i)}
                for i in range(15)
            ],
            "raw15_in_v4_15opt": {"matches_any_option_value": False,
                                   "helper_on_tag": "0xB0|15 -> CP display 0 = 原厂直通 (neutral/stock)",
                                   "helper_off_tag": "0xB0|15 -> CP display 0 = 原厂直通"},
            "raw15_in_v4_16opt": {"matches_any_option_value": True,
                                   "option_index": 15, "option_key": "0xc16", "value": 15,
                                   "label_id": "0x021c6046 (原厂直通)", "display": 0},
            "stored_value_clues": [
                "V3 BOOT_PROFILE_RAW=7 (display 8 / firmware default) and V3 zero-state boots to raw 7.",
                "V2-B runbook required resetting Color Profile to 8 (= raw 7) before tests; V3 menu/photo tests were skipped, so a stored 15 from a manual V3 test cannot be ruled out but is unlikely.",
                "The stored value lives in BK4 0x02cf0477 via the stock setter (persisted by original firmware); we cannot read the camera offline.",
            ],
            "recommendation": "Primary 15-option plan: runbook must first set 0x7d3 to 标准 (raw 7) and verify the menu highlights it; if a legacy raw 15 is suspected, either (a) pick the 16-option variant (adds 原厂直通 at value 15, count stays 16, _f 0x21c6046), or (b) have the V4 helper map raw 15 -> 7 only when On (not done in this task; changes helper semantics). Do NOT silently leave raw 15 on the 15-option menu: the colour remains safe (display 0 stock) but the menu has no matching option.",
        },
    }
    (EV / "raw15_analysis.json").write_text(json.dumps(raw15, ensure_ascii=False, indent=1) + "\n")

    # ---------- disassembly evidence ----------
    try:
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)

        def dis(s, e):
            return [f"{i.address:08x}: {i.bytes.hex():8s} {i.mnemonic:8s} {i.op_str}"
                    for i in md.disasm(b[s:e], s)]

        out = []
        for title, s, e in [
            ("0x7d1 getter 0x1ba64d8 (returns stored 0x7d1 value)", 0x1BA64D8, 0x1BA6510),
            ("0x7d1 setter 0x1c11eec (R-prime/V3: mov w19,#1 clamp at 0x1c11f00; V4-A restores stock mov w19,w0)", 0x1C11EEC, 0x1C11F00),
            ("0x7d2 getter 0x1ba63f8", 0x1BA63F8, 0x1BA6430),
            ("0x7d2 setter 0x1c11fe0 (w19 = w0; stores incoming value)", 0x1C11FE0, 0x1C12070),
            ("0x7d3 getter 0x1ba6200", 0x1BA6200, 0x1BA6238),
            ("0x7d3 setter 0x1c120d4 (w19 = w0)", 0x1C120D4, 0x1C12164),
            ("row optlist -> option value: 0x1b6eb6c", 0x1B6EB6C, 0x1B6EC08),
            ("row optlist -> setter(value): 0x1b6ec3c", 0x1B6EC3C, 0x1B6ED08),
            ("option row handler: 0x1b75188", 0x1B75188, 0x1B752D4),
            ("A-row handler: 0x1b754e8", 0x1B754E8, 0x1B754F0),
            ("A-row handler (lookup+getter): 0x1b75470", 0x1B75470, 0x1B754E8),
            ("0x1b76a0c: kind +0xbc vs 0xb81", 0x1B76A0C, 0x1B76A20),
            ("row count/optlist helper: 0x1b76820", 0x1B76820, 0x1B76884),
        ]:
            out.append(f"=== {title} ===")
            out.extend(dis(s, e))
            out.append("")
        (EV / "disasm_key_sites.txt").write_text("\n".join(out) + "\n")
    except Exception as exc:  # capstone optional
        (EV / "disasm_key_sites.txt").write_text(f"capstone unavailable: {exc}\n")

    print("wrote evidence/probe.json, ui_type_analysis.json, raw15_analysis.json, disasm_key_sites.txt")
    print("ui_type: pages", len(pages), "page rows", len(page_rows), "ui dist", dict(ui_page),
          "groups", len(group_info), "mixed", len(group_mixed), "ui_0x3f4 rows", len(rows_3f4))
    print("edited fields:", len(edit_fields), "with reloc:", len([e for e in edit_fields if e["relocs_at_field"]]))
    print("label refs in base:", probe["labels"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
