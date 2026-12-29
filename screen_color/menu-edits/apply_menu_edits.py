#!/usr/bin/env python3
"""V4-C: apply A7C2-combo-style labels/values/order to the R-prime appFw.

Pure transform on the 100 MB candidate (no camera I/O, no files written unless
--apply-in/--out are given).  Edits are 4-byte little-endian fields; none of
them is a relocation slot (verified by verify_menu_edits.py).

Rows (VA -> file offset = VA - 0x10000):
  0x7d1 row 0x5a45248 -> 0x5a35248   (option list 0x5a2e258 -> 0x5a1e258, 2)
  0x7d2 row 0x5a313a0 -> 0x5a213a0   (option list 0x59e9488 -> 0x59d9488, 7)
  0x7d3 row 0x5a3c3f8 -> 0x5a2c3f8   (option list 0x59f0c60 -> 0x59e0c60, 16)

Target semantics (A7C2 combo parity):
  row 1 屏幕校色: options 关(value 1) / 开(value 0)  [A7CR 0x7d1 stock: 0=On, 1=Off]
  row 2 屏幕色温: values 0..6 -> 暖+4(A4) .. 标准 .. 冷-2(B2)
  row 3 屏幕色调: count 15; option i=0..14 label 偏绿 G+6..偏品 M+6, value 14-i
                 -> display = 15 - raw = 1..15 = G+6 .. 标准 .. M+6
  option descriptions (+0x10) = the row description (_f 2B/2D/2F), as A7C2.
  option keys, row attr/getter/setter/option-list pointers untouched.
Default variant = 15 options (A7C2 parity).  Optional --variant 16 adds the
16th option label _f 0x21C6046 ("原厂直通"/Stock Neutral) at value 15 and keeps
count 16 (safety for legacy stored raw 15; not used by V4 primary).
Optional --ui-type-b81 changes row +0x14 from 0x3f4 to 0xb81 (Finder/Monitor
row type; default OFF because R-prime keeps 0x3f4 and the 0xb81 renderer path
may expect the +0x98 callback relocation that these rows do not have).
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
RPRIME = WS / 'work/screencolor-port/round7/rprime/appfw/candidates/studio211/appFw-menu.so'
RPRIME_SHA = 'f7a1f6517535d053c14452bac414de0ad7758543fd888329d6e083c45784af26'
STAGE = 'v4-menu-edits'

def foff(va: int) -> int:
    return va - 0x10000 if va >= 0x51B7718 else va

ROWS = {
    '0x7d1': {'row_va': 0x5A45248, 'list_va': 0x5A2E258, 'count': 2,
              'title': 0x021C602A, 'desc': 0x021C602B},
    '0x7d2': {'row_va': 0x5A313A0, 'list_va': 0x59E9488, 'count': 7,
              'title': 0x021C602C, 'desc': 0x021C602D},
    '0x7d3': {'row_va': 0x5A3C3F8, 'list_va': 0x59F0C60, 'count': 16,
              'title': 0x021C602E, 'desc': 0x021C602F},
}

# labels (see v4/uxc/labels.json)
L_OFF = 0x021C600E
L_ON = 0x021C600F
L_TINT_FIRST = 0x021C6037   # 偏绿 G+6
L_TINT_LAST = 0x021C6045    # 偏品 M+6
L_TEMP_FIRST = 0x021C6030   # 暖 +4 (A4)
L_TEMP_LAST = 0x021C6036    # 冷 -2 (B2)
L_STOCK = 0x021C6046        # 原厂直通 (spare, only --variant 16)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def u32(b: bytes, off: int) -> int:
    return struct.unpack_from('<I', b, off)[0]


def _fields(candidate: bytes, *, variant: int = 15, ui_type_b81: bool = False):
    """Return the ordered list of 4-byte edits (offset, old, new, name, group)."""
    b = bytes(candidate)
    edits = []

    def add(off, old, new, name, group):
        if old == new:
            return  # already at target (e.g. 0x7d3 opt7 value is already 7)
        edits.append({'offset': off, 'offset_hex': hex(off), 'old': old,
                      'new': new, 'name': name, 'group': group})

    for rk, r in ROWS.items():
        row = r['row_va']
        rr = foff(row)
        add(rr + 0x00, u32(b, rr + 0x00), r['title'], f'{rk}.title', rk)
        add(rr + 0x0C, u32(b, rr + 0x0C), r['desc'], f'{rk}.desc', rk)
        if ui_type_b81:
            add(rr + 0x14, u32(b, rr + 0x14), 0x00000B81, f'{rk}.ui_type_0xb81', rk)

    # row 1: options 关(value 1) / 开(value 0), desc = row desc
    o = foff(ROWS['0x7d1']['list_va'])
    add(o + 0x08, u32(b, o + 0x08), L_OFF, '0x7d1.opt0.title(关)', '0x7d1')
    add(o + 0x10, u32(b, o + 0x10), 0x021C602B, '0x7d1.opt0.desc', '0x7d1')
    add(o + 0x60, u32(b, o + 0x60), 1, '0x7d1.opt0.value=1(关)', '0x7d1')
    o1 = o + 0xB8
    add(o1 + 0x08, u32(b, o1 + 0x08), L_ON, '0x7d1.opt1.title(开)', '0x7d1')
    add(o1 + 0x10, u32(b, o1 + 0x10), 0x021C602B, '0x7d1.opt1.desc', '0x7d1')
    add(o1 + 0x60, u32(b, o1 + 0x60), 0, '0x7d1.opt1.value=0(开)', '0x7d1')

    # row 2: 7 temperature options, labels 0x30..36, values unchanged
    o = foff(ROWS['0x7d2']['list_va'])
    for i in range(7):
        oi = o + i * 0xB8
        add(oi + 0x08, u32(b, oi + 0x08), L_TEMP_FIRST + i, f'0x7d2.opt{i}.title', '0x7d2')
        add(oi + 0x10, u32(b, oi + 0x10), 0x021C602D, f'0x7d2.opt{i}.desc', '0x7d2')

    # row 3: 15 tint options, labels 0x37..45, values 14-i, desc row desc
    o = foff(ROWS['0x7d3']['list_va'])
    count = 16 if variant == 16 else 15
    add(foff(ROWS['0x7d3']['row_va']) + 0x54, u32(b, foff(ROWS['0x7d3']['row_va']) + 0x54),
        count, '0x7d3.count', '0x7d3')
    for i in range(15):
        oi = o + i * 0xB8
        add(oi + 0x08, u32(b, oi + 0x08), L_TINT_FIRST + i, f'0x7d3.opt{i}.title', '0x7d3')
        add(oi + 0x10, u32(b, oi + 0x10), 0x021C602F, f'0x7d3.opt{i}.desc', '0x7d3')
        add(oi + 0x60, u32(b, oi + 0x60), 14 - i, f'0x7d3.opt{i}.value=14-i', '0x7d3')
    if variant == 16:
        o15 = o + 15 * 0xB8
        add(o15 + 0x08, u32(b, o15 + 0x08), L_STOCK, '0x7d3.opt15.title(原厂直通)', '0x7d3')
        add(o15 + 0x10, u32(b, o15 + 0x10), 0x021C602F, '0x7d3.opt15.desc', '0x7d3')
        add(o15 + 0x60, u32(b, o15 + 0x60), 15, '0x7d3.opt15.value=15', '0x7d3')
    return edits


def apply_menu_edits(candidate: bytes, *, variant: int = 15, ui_type_b81: bool = False,
                     strict: bool = True) -> bytes:
    b = bytes(candidate)
    if strict and len(b) != 99_960_744:
        raise ValueError('unexpected appFw size')
    out = bytearray(b)
    edits = _fields(b, variant=variant, ui_type_b81=ui_type_b81)
    for e in edits:
        off = e['offset']
        cur = u32(out, off)
        if cur != e['old']:
            raise ValueError(f"old value mismatch at {e['offset_hex']} ({e['name']}): {cur:#x} != {e['old']:#x}")
        struct.pack_into('<I', out, off, e['new'])
    return bytes(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply-in', default=None)
    ap.add_argument('--out', default=None)
    ap.add_argument('--variant', type=int, choices=(15, 16), default=15)
    ap.add_argument('--ui-type-b81', action='store_true')
    ap.add_argument('--plan', action='store_true')
    args = ap.parse_args(argv)
    src = Path(args.apply_in) if args.apply_in else RPRIME
    data = src.read_bytes()
    if args.plan or not args.out:
        out = apply_menu_edits(data, variant=args.variant, ui_type_b81=args.ui_type_b81)
        plan = {'schema': 'a7cr-v4-menu-edits-plan/v1', 'input': str(src),
                'input_sha256': sha256(data), 'result_sha256': sha256(out),
                'variant': args.variant, 'ui_type_b81': args.ui_type_b81,
                'edits': _fields(data, variant=args.variant, ui_type_b81=args.ui_type_b81)}
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return 0
    out_bytes = apply_menu_edits(data, variant=args.variant, ui_type_b81=args.ui_type_b81)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_bytes(out_bytes)
    print(f'wrote {args.out} sha256={sha256(out_bytes)} size={len(out_bytes)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
