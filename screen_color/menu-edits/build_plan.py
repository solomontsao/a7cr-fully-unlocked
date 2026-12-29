#!/usr/bin/env python3
"""V4-C: build edit_plan.json (required main-15 plan + optional ui_type + alt16 + variant matrix)."""
from __future__ import annotations
import hashlib, json, struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
BASE = WS / "work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so"
REL_BASE = "work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so"
BASE_SHA = "f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26"

import sys
sys.path.insert(0, str(HERE))
import apply_menu_edits as A  # noqa: E402


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def le32(v):
    return struct.pack("<I", v & 0xFFFFFFFF).hex()


def foff2va(off):
    return off + 0x10000 if off >= 0x51A7718 else off


def annotate(edits, b, *, required=True, optional=False, note=""):
    out = []
    for e in edits:
        off = e["offset"]
        old = u32(b, off)
        new = e["new"]
        assert old == e["old"], (e["name"], hex(old), hex(e["old"]))
        name = e["name"]
        field = name.rsplit(".", 1)[-1]
        group = e["group"]
        out.append({
            "name": name, "group": group, "field": field,
            "file": REL_BASE, "offset": off, "file_offset": off, "offset_hex": hex(off),
            "va": hex(foff2va(off)), "va_int": foff2va(off),
            "size": 4,
            "old": old, "new": new,
            "old_hex": le32(old), "new_hex": le32(new),
            "old_u32": hex(old), "new_u32": hex(new),
            "required": required, "optional": optional,
            "reloc_expected": False,
            "note": note,
        })
    return out


def main():
    b = BASE.read_bytes()
    assert hashlib.sha256(b).hexdigest() == BASE_SHA
    # default main15 required edits
    main_edits = annotate(A._fields(b, variant=15, ui_type_b81=False), b)
    # optional ui_type edits = delta between (15+ui) and 15
    ui_edits = annotate(A._fields(b, variant=15, ui_type_b81=True), b)
    main_keys = {(e["offset"], e["new"]) for e in main_edits}
    opt_ui = [e for e in ui_edits if (e["offset"], e["new"]) not in main_keys]
    for e in opt_ui:
        e["required"] = False
        e["optional"] = True
        e["note"] = ("optional: row +0x14 ui_type 0x3f4 -> 0xb81 (page-row template value). "
                     "Default OFF; enable only if the 3 rows fail to render/behave. "
                     "No static evidence that 0xb81 is required; see evidence/ui_type_analysis.json.")
    # alt16 full required edit list
    alt_edits = annotate(A._fields(b, variant=16, ui_type_b81=False), b)
    alt16_keys = {(e["offset"], e["new"]) for e in alt_edits}
    added = [e for e in alt_edits if (e["offset"], e["new"]) not in main_keys]
    removed = [e for e in main_edits if (e["offset"], e["new"]) not in alt16_keys]
    for e in added:
        e["note"] = "alt16: 16th tint option = 原厂直通 (_f 0x21c6046); value stays 15 (legacy raw 15)."

    variants = {}
    for var in (15, 16):
        for ui in (False, True):
            out = A.apply_menu_edits(b, variant=var, ui_type_b81=ui)
            key = f"variant{var}" + ("_ui_type_b81" if ui else "")
            variants[key] = {
                "variant": var, "ui_type_b81": ui,
                "result_sha256": hashlib.sha256(out).hexdigest(),
                "edits": len(A._fields(b, variant=var, ui_type_b81=ui)),
            }

    plan = {
        "schema": "a7cr-v4-menu-edits-plan/v2",
        "task": "task-110 (V4-C)",
        "date": "2026-12-29",
        "base": {"path": REL_BASE, "sha256": BASE_SHA, "size": len(b)},
        "target": "V4 appFw menu layer: R-prime candidate -> combo 3-row labels/values (rows 0x7d1/0x7d2/0x7d3 on page 0x36). S-A switch edits are separate (v4/ap-switch); UXC _f labels are separate (v4/uxc).",
        "semantics": {
            "rows": {
                "0x7d1": {"title": "0x021c602a (屏幕校色)", "desc": "0x021c602b",
                          "options": "关(key 0xbfe, value 1) then 开(key 0xbff, value 0); internal 0=On/1=Off preserved; default stored 1 -> 关"},
                "0x7d2": {"title": "0x021c602c (屏幕色温)", "desc": "0x021c602d",
                          "options": "value 0..6 -> 0x021c6030..36 (暖+4..冷-2); values unchanged"},
                "0x7d3": {"title": "0x021c602e (屏幕色调)", "desc": "0x021c602f",
                          "options": "count 16->15; option i=0..14: title 0x021c6037+i (G+6..M+6), value 14-i, desc 0x021c602f; opt15 (key 0xc16, value 15) left untouched and unreferenced"},
            },
            "option_desc": "+0x10 = row desc (_f 2B/2D/2F), as A7C2 combo",
            "row3_mapping": "menu index i=0..14 -> raw/value=14-i -> display=15-raw=1..15; value 7 -> display 8 -> 标准 (0) at index 7; default stored 7 -> index 7",
            "ui_type": "default keep 0x3f4; optional 3 edits to 0xb81",
            "raw15": "main15: no option value 15; raw 15 still maps to CP display 0 (stock) but menu has no matching option; use runbook precondition (set 标准 / raw 7) or alt16",
        },
        "counts": {
            "required_edits": len(main_edits),
            "required_logical_fields": 72,
            "noop_logical_fields": ["0x7d3.opt7.value (old=7, new=7; already 7)"],
            "optional_ui_type_edits": len(opt_ui),
            "alt16_edits": len(alt_edits),
            "alt16_delta": {"added": [e["name"] for e in added], "removed": [e["name"] for e in removed]},
        },
        "edits": main_edits,
        "optional_edits": {
            "ui_type_0xb81": {
                "enabled_by_default": False,
                "flag": "--ui-type-b81",
                "edits": opt_ui,
            }
        },
        "alt16": {
            "enabled_by_default": False,
            "flag": "--variant 16",
            "description": "16 options: 0..14 same as main15 (G+6..M+6, raw 14..0) + index 15 = 原厂直通 (label _f 0x021c6046, raw/value 15). count stays 16. Replaces the main15 count edit with 2 opt15 edits.",
            "added_edits": added,
            "removed_edits": removed,
            "edits": alt_edits,
            "result_sha256": variants["variant16"]["result_sha256"],
        },
        "variants": variants,
        "notes": [
            "All edits are 4-byte LE data fields in .data.rel.ro (file offset = VA - 0x10000 for VA >= 0x51b7718).",
            "No edited field is a relocation target; .rela.dyn bytes are unchanged (973,540 entries).",
            "option keys, row attr/getter/setter/refresh/optlist pointers, page 0x36 count/entries 9..11, SR group count 2/children 0x405/0x406, R-prime 5 relocs are untouched.",
            "Option-list parent rows: 0x7d1/0x7d2/0x7d3 only; each option list's first option row is also referenced by the OPT registry (key 0xbfe / 0xc00 / 0xc07).",
            "31 _f labels (0x21c600e/0f, 0x21c602a..45, spare 0x21c6046) have 0 references in R-prime; after main15 the 30 used labels have exactly the expected reference counts and 0x21c6046 stays 0.",
        ],
    }
    (HERE / "edit_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n")
    (HERE / "evidence" / "plan_default.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n")
    print("wrote edit_plan.json")
    print("required edits:", len(main_edits), "optional ui_type:", len(opt_ui), "alt16 edits:", len(alt_edits))
    print("alt16 delta added:", [e["name"] for e in added], "removed:", [e["name"] for e in removed])
    print("variants:", json.dumps(variants, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
