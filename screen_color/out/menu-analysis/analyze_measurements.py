#!/usr/bin/env python3
"""analyze_measurements.py — V4 菜单测试实测值的 ΔR/G/B 计算与简单判读（离线；只读实测数据，不造假）。

输入两种（都只读，不写输入文件）：
  1) `v3/measure_plate.py --json out.json` 的输出（含 base / rows / errors 三字段）。
  2) 简单 CSV，表头至少含 `file`，以及 (R,G,B) 或 (rg,bg)；可选 `label`/`value`/`display`/`c`/`raw`/`temp`/`kind`。
     例：  file,label,R,G,B
           t0_A4.jpg,暖 +4 (A4),214,214,190
           c07_std.jpg,标准 (0),205,205,205

做什么：
  - 选定基线（--base 指定的文件行；否则 label 含「标准/standard」的行；否则第一行）。
  - 对每行算 ΔR/G = R/G ÷ base_R/G − 1、ΔB/G = B/G ÷ base_B/G − 1、ΔY = Y ÷ base_Y − 1（如有 Y）。
  - 按「色温 temp（value 0..6）」或「色调 tint（display 1..15）」给出方向/幅度简单判定：
      tint: display<8 偏绿 → 期望 ΔR/G<0 且 ΔB/G<0；display=8 中性 → |Δ|<3%；display>8 偏品 → 期望 Δ>0。
           端点幅度：display 1 期望 ΔR/G ≤ −7%；display 15 期望 ΔR/G ≥ +6%。
      temp: value<4 暖 → 期望 ΔR/G>0 且 ΔB/G<0；value=4 标准 → |Δ|<3%；value>4 冷 → 期望 ΔR/G<0 且 ΔB/G>0。
           端点幅度：value 0 期望 ΔR/G ≥ +6% 且 ΔB/G ≤ −8%；value 6 期望 ΔR/G ≤ −3% 且 ΔB/G ≥ +4%。
  - 输出每行表、每行判定、单调性软检查、关键档位缺失清单、以及 JSON（可选 --json）。

判定只依据**实际读到的数据**；缺行只报「MISSING（期望该档但未测）」，绝不补数。unclassified 只表示
「无法确定该行属于哪一档」，不是通过。所有「期望」来自 V4 离线预测（EXPECTED.md），是参考阈值，不是真机结论。

用法示例（真机出片后）：
  # 从 measure_plate.py 的 JSON 读，自动按 label 分档：
  /usr/local/bin/python3 analyze_measurements.py \
      --json ".../v4/out/v4-menu-test-1/plate-measurements.json" \
      --kind tint --out ".../tint-verdict.json"

  # 从 CSV 读，显式指定 index 列：
  /usr/local/bin/python3 analyze_measurements.py \
      --csv ".../temp.csv" --kind temp --index-col value

  # 覆盖基线（默认取「标准」行或第一行）：
  ... --base c07_std.jpg
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

# ---- V4 离线预测表（来自 EXPECTED.md / v3 live 表；是参考阈值，非实测） ----
# 色温 value 0..6
TEMP_PRED = {
    0: {"label_zh": "暖 +4 (A4)", "label_en": "Warm +4 (A4)", "rg": 1.085, "bg": 0.881},
    1: {"label_zh": "暖 +3 (A3)", "label_en": "Warm +3 (A3)", "rg": 1.058, "bg": 0.909},
    2: {"label_zh": "暖 +2 (A2)", "label_en": "Warm +2 (A2)", "rg": 1.041, "bg": 0.943},
    3: {"label_zh": "暖 +1 (A1)", "label_en": "Warm +1 (A1)", "rg": 1.016, "bg": 0.968},
    4: {"label_zh": "标准 (0)", "label_en": "Standard (0)", "rg": 1.000, "bg": 1.000},
    5: {"label_zh": "冷 -1 (B1)", "label_en": "Cool -1 (B1)", "rg": 0.984, "bg": 1.032},
    6: {"label_zh": "冷 -2 (B2)", "label_en": "Cool -2 (B2)", "rg": 0.959, "bg": 1.058},
}

# 色调 menu 序 c=0..14 -> display=c+1（=15-raw）
TINT_PRED = {
    0: {"display": 1, "label_zh": "偏绿 G+6", "label_en": "Green G+6", "rg": 0.914, "bg": 0.930},
    1: {"display": 2, "label_zh": "偏绿 G+5", "label_en": "Green G+5", "rg": 0.930, "bg": 0.938},
    2: {"display": 3, "label_zh": "偏绿 G+4", "label_en": "Green G+4", "rg": 0.945, "bg": 0.953},
    3: {"display": 4, "label_zh": "偏绿 G+3", "label_en": "Green G+3", "rg": 0.961, "bg": 0.961},
    4: {"display": 5, "label_zh": "偏绿 G+2", "label_en": "Green G+2", "rg": 0.969, "bg": 0.977},
    5: {"display": 6, "label_zh": "偏绿 G+1", "label_en": "Green G+1", "rg": 0.984, "bg": 0.984},
    6: {"display": 7, "label_zh": "偏绿 G+0.5", "label_en": "Green G+0.5", "rg": 0.992, "bg": 0.992},
    7: {"display": 8, "label_zh": "标准 (0)", "label_en": "Standard (0)", "rg": 1.000, "bg": 1.000},
    8: {"display": 9, "label_zh": "偏品 M+0.5", "label_en": "Magenta M+0.5", "rg": 1.008, "bg": 1.008},
    9: {"display": 10, "label_zh": "偏品 M+1", "label_en": "Magenta M+1", "rg": 1.016, "bg": 1.016},
    10: {"display": 11, "label_zh": "偏品 M+2", "label_en": "Magenta M+2", "rg": 1.032, "bg": 1.032},
    11: {"display": 12, "label_zh": "偏品 M+3", "label_en": "Magenta M+3", "rg": 1.041, "bg": 1.033},
    12: {"display": 13, "label_zh": "偏品 M+4", "label_en": "Magenta M+4", "rg": 1.058, "bg": 1.050},
    13: {"display": 14, "label_zh": "偏品 M+5", "label_en": "Magenta M+5", "rg": 1.076, "bg": 1.067},
    14: {"display": 15, "label_zh": "偏品 M+6", "label_en": "Magenta M+6", "rg": 1.085, "bg": 1.076},
}

# 关键必测档（缺失即报 MISSING，不视为通过）
KEY_TEMP = [0, 4, 6]
KEY_TINT = [1, 8, 15]  # display

NEUTRAL_TOL = 0.03  # 中性档 |Δ| 容差 3%
SOFT_INV_TOL = 0.02  # 单调性相邻反向容差（噪声）


def _norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _leading_int(s: str):
    m = re.match(r"(\d+)", s)
    return int(m.group(1)) if m else None


def classify(file_name: str, label: str | None, kind: str, explicit_index: int | None):
    """返回 (index, display, label_zh)。index 语义随 kind：temp=value0..6，tint=menu序c0..14。
    无法确定返回 (None, None, None)。"""
    if explicit_index is not None:
        if kind == "tint":
            d = TINT_PRED.get(explicit_index)
            if d:
                return explicit_index, d["display"], d["label_zh"]
            return None, None, None
        t = TEMP_PRED.get(explicit_index)
        return (explicit_index, None, t["label_zh"]) if t else (None, None, None)

    raw = Path(file_name).stem.lower()
    lab = _norm(label or "")

    if kind == "tint":
        # 文件名 c<menu序> 或 d<display> 前缀（用 raw stem 解析）
        if raw.startswith("c"):
            c = _leading_int(raw[1:])
            d = TINT_PRED.get(c)
            if d:
                return c, d["display"], d["label_zh"]
        if raw.startswith("d"):
            disp = _leading_int(raw[1:])
            for c, d in TINT_PRED.items():
                if disp is not None and d["display"] == disp:
                    return c, disp, d["label_zh"]
        for c, d in TINT_PRED.items():
            if lab and (_norm(d["label_zh"]) in lab or _norm(d["label_en"]) in lab):
                return c, d["display"], d["label_zh"]
        return None, None, None

    # temp
    if raw.startswith("t"):
        v = _leading_int(raw[1:])
        t = TEMP_PRED.get(v)
        if t is not None:
            return v, None, t["label_zh"]
    for v, t in TEMP_PRED.items():
        if lab and (_norm(t["label_zh"]) in lab or _norm(t["label_en"]) in lab):
            return v, None, t["label_zh"]
    return None, None, None


def _float(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def load_rows(json_path: str | None, csv_path: str | None):
    rows = []
    if json_path:
        data = json.loads(Path(json_path).read_text(encoding="utf-8"))
        for r in data.get("rows", []):
            row = {
                "file": r.get("file", ""),
                "label": r.get("label"),
                "R": _float(r.get("R")),
                "G": _float(r.get("G")),
                "B": _float(r.get("B")),
                "Y": _float(r.get("Y")),
                "rg": _float(r.get("rg")),
                "bg": _float(r.get("bg")),
            }
            rows.append(row)
    elif csv_path:
        with open(csv_path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                rows.append({
                    "file": r.get("file", ""),
                    "label": r.get("label"),
                    "R": _float(r.get("R")),
                    "G": _float(r.get("G")),
                    "B": _float(r.get("B")),
                    "Y": _float(r.get("Y")),
                    "rg": _float(r.get("rg")),
                    "bg": _float(r.get("bg")),
                    "value": _float(r.get("value")),
                    "display": _float(r.get("display")),
                    "c": _float(r.get("c")),
                })
    return rows


def pick_base(rows, base_arg: str | None, kind: str, index_col: str | None):
    if base_arg:
        for r in rows:
            if r["file"] == base_arg or Path(r["file"]).name == base_arg:
                return r
    # 中性档优先（label 含标准/standard 或 file 含 std/d8）
    for r in rows:
        label_raw = r.get("label") or ""
        lab = _norm(label_raw)
        f = _norm(r["file"])
        if "standard" in lab or "标准" in label_raw or "std" in f or "d8" in f:
            return r
    # 若有 --index-col，按标准档位选（tint display8 / c7 / raw7 / value7；temp value4）
    if index_col:
        for r in rows:
            rawv = r.get(index_col)
            v = _float(rawv) if rawv is not None else None
            if v is None:
                continue
            v = int(v)
            if kind == "tint":
                if (index_col == "display" and v == 8) or (index_col in ("c", "raw", "value") and v == 7):
                    return r
            elif kind == "temp" and v == 4:
                return r
    return rows[0] if rows else None


def ratios(r):
    rg = r["rg"] if r["rg"] is not None else (r["R"] / r["G"] if (r["R"] is not None and r["G"]) else None)
    bg = r["bg"] if r["bg"] is not None else (r["B"] / r["G"] if (r["B"] is not None and r["G"]) else None)
    return rg, bg


def judge(kind: str, index, display, drg, dbg):
    """返回 (verdict, reason)。drg/dbg 是相对基线的比值偏移（如 0.05 = +5%）。"""
    if index is None:
        return "UNCLASSIFIED", "无法确定档位"
    if drg is None or dbg is None:
        return "UNCLASSIFIED", "缺通道比值"
    drg_pct, dbg_pct = drg * 100, dbg * 100

    if kind == "tint":
        if display < 8:
            ok = drg < 0 and dbg < 0
            extra = ""
            if display == 1 and not (drg_pct <= -7):
                ok = False
                extra = f" 端点幅度不符(display1 ΔR/G={drg_pct:+.1f}%, 期望≤−7%)"
            return ("PASS", f"偏绿(display{display}) 方向正确") if ok else ("ABNORMAL", f"偏绿档但 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}% 非负{extra}")
        if display == 8:
            ok = abs(drg) <= NEUTRAL_TOL and abs(dbg) <= NEUTRAL_TOL
            return ("PASS", f"标准档 |ΔR/G|={abs(drg_pct):.1f}% |ΔB/G|={abs(dbg_pct):.1f}% ≤3%") if ok else \
                   ("ABNORMAL", f"标准档偏色 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}% (>3%)")
        ok = drg > 0 and dbg > 0
        extra = ""
        if display == 15 and not (drg_pct >= 6):
            ok = False
            extra = f" 端点幅度不符(display15 ΔR/G={drg_pct:+.1f}%, 期望≥+6%)"
        return ("PASS", f"偏品(display{display}) 方向正确") if ok else ("ABNORMAL", f"偏品档但 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}% 非正{extra}")

    # temp
    if index < 4:
        ok = drg > 0 and dbg < 0
        extra = ""
        if index == 0 and not (drg_pct >= 6 and dbg_pct <= -8):
            ok = False
            extra = f" 端点幅度不符(value0 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}%, 期望≥+6%/≤−8%)"
        return ("PASS", f"暖档(value{index}) 方向正确") if ok else ("ABNORMAL", f"暖档但 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}%{extra}")
    if index == 4:
        ok = abs(drg) <= NEUTRAL_TOL and abs(dbg) <= NEUTRAL_TOL
        return ("PASS", f"标准档 |Δ|≤3%") if ok else ("ABNORMAL", f"标准档偏色 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}%")
    ok = drg < 0 and dbg > 0
    extra = ""
    if index == 6 and not (drg_pct <= -3 and dbg_pct >= 4):
        ok = False
        extra = f" 端点幅度不符(value6 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}%, 期望≤−3%/≥+4%)"
    return ("PASS", f"冷档(value{index}) 方向正确") if ok else ("ABNORMAL", f"冷档但 ΔR/G={drg_pct:+.1f}% ΔB/G={dbg_pct:+.1f}%{extra}")


def monotonicity(kind, classified):
    """classified: list of (index, display, rg_rel) 已排序。软检查单调性。"""
    notes = []
    if kind == "tint":
        ordered = sorted(classified, key=lambda x: x[1])  # by display
        for (_, d1, a), (_, d2, b) in zip(ordered, ordered[1:]):
            if a is None or b is None:
                continue
            if b < a - SOFT_INV_TOL:
                notes.append(f"单调性反转 display{d1}→{d2}: R/G÷base {a:.3f}→{b:.3f}（期望上升）")
    else:
        ordered = sorted(classified, key=lambda x: x[0])  # by value
        for (v1, _, a), (v2, _, b) in zip(ordered, ordered[1:]):
            if a is None or b is None:
                continue
            if b > a + SOFT_INV_TOL:
                notes.append(f"单调性反转 value{v1}→{v2}: R/G÷base {a:.3f}→{b:.3f}（期望下降）")
    return notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", dest="json_path", help="measure_plate.py --json 的输出文件")
    ap.add_argument("--csv", dest="csv_path", help="CSV 实测文件（表头含 file + R,G,B 或 rg,bg）")
    ap.add_argument("--kind", choices=["tint", "temp"], help="分档类型（tint=色调15档 / temp=色温7档）")
    ap.add_argument("--index-col", choices=["value", "display", "c", "raw", "temp"],
                    help="显式指定 CSV 中代表档位的列（避免靠 label 猜）；raw/temp 会自动换算")
    ap.add_argument("--base", help="基线文件名（默认取 label 含标准/standard 或第一行）")
    ap.add_argument("--out", dest="out_json", help="把完整结果写为 JSON")
    args = ap.parse_args(argv)

    if not args.json_path and not args.csv_path:
        ap.error("需要 --json 或 --csv 之一")
    rows = load_rows(args.json_path, args.csv_path)
    if not rows:
        print("ERROR: 没有读到任何实测行", file=sys.stderr)
        return 1

    kind = args.kind
    base = pick_base(rows, args.base, kind, args.index_col)
    if base is None:
        print("ERROR: 无法确定基线", file=sys.stderr)
        return 1
    b_rg, b_bg = ratios(base)
    if not b_rg or not b_bg:
        print("ERROR: 基线缺 R/G/B 或 rg/bg", file=sys.stderr)
        return 1

    print(f"基线: {base['file']}  (R/G={b_rg:.4f}, B/G={b_bg:.4f})")
    print(f"{'file':34s} {'档位':14s} {'ΔR/G':>8s} {'ΔB/G':>8s} {'ΔY':>8s}  判定")
    print("-" * 92)

    out_rows = []
    classified = []
    for r in rows:
        rg, bg = ratios(r)
        if rg is None or bg is None:
            print(f"{Path(r['file']).name:34s} {'-':14s} {'-':>8s} {'-':>8s} {'-':>8s}  UNCLASSIFIED(缺通道比值)")
            out_rows.append({**r, "verdict": "UNCLASSIFIED", "reason": "缺通道比值"})
            continue
        drg = rg / b_rg - 1
        dbg = bg / b_bg - 1
        dy = None
        if r.get("Y") is not None and base.get("Y"):
            dy = r["Y"] / base["Y"] - 1

        # 显式 index：统一换算成 canonical index（tint=c0..14 / temp=value0..6）
        explicit = None
        if args.index_col:
            rawval = r.get(args.index_col)
            v = _float(rawval) if rawval is not None else None
            if v is not None:
                v = int(v)
                if kind == "tint":
                    col = args.index_col
                    if col == "display":
                        explicit = v - 1          # display1..15 -> c0..14
                    elif col in ("raw", "value"):
                        explicit = 14 - v         # raw/value(0..14) -> c=14−raw
                    else:  # "c"
                        explicit = v
                else:  # temp
                    explicit = v                  # value/temp 0..6 即 value
        index, display, lbl = classify(r["file"], r.get("label"), kind, explicit)
        if kind:
            verdict, reason = judge(kind, index, display, drg, dbg)
            if index is not None:
                classified.append((index, display, rg / b_rg))
        else:
            verdict, reason = "UNCLASSIFIED", "未给 --kind，仅报 Δ"
        label_short = lbl or (r.get("label") or "") or Path(r["file"]).name
        dy_s = f"{dy*100:+7.1f}%" if dy is not None else "-"
        print(f"{Path(r['file']).name:34s} {label_short[:14]:14s} {drg*100:+7.1f}% {dbg*100:+7.1f}% {dy_s:>8s}  {verdict}: {reason}")
        out_rows.append({
            "file": r["file"], "label": r.get("label"), "index": index, "display": display,
            "R": r.get("R"), "G": r.get("G"), "B": r.get("B"), "Y": r.get("Y"),
            "rg": rg, "bg": bg, "rg_vs_base": round(rg / b_rg, 4), "bg_vs_base": round(bg / b_bg, 4),
            "delta_rg_pct": round(drg * 100, 2), "delta_bg_pct": round(dbg * 100, 2),
            "delta_Y_pct": round(dy * 100, 2) if dy is not None else None,
            "verdict": verdict, "reason": reason,
        })

    # 关键档缺失检查（不补数，只报缺）
    if kind:
        have_idx = {i for i, _, _ in classified}
        if kind == "tint":
            have = {d for _, d, _ in classified}
            missing = [d for d in KEY_TINT if d not in have]
            keyname = f"display {missing}"
        else:
            missing = [v for v in KEY_TEMP if v not in have_idx]
            keyname = f"value {missing}"
        if missing:
            print(f"\nMISSING（关键档未测，不视为通过）: {keyname}")

    # 单调性
    if kind:
        notes = monotonicity(kind, classified)
        if notes:
            print("\n单调性软检查：")
            for n in notes:
                print("  ! " + n)
        else:
            print("\n单调性软检查：方向一致（未发现反转）")

    abnormal = [r for r in out_rows if r.get("verdict") == "ABNORMAL"]
    unclassified = [r for r in out_rows if r.get("verdict") == "UNCLASSIFIED"]
    n_pass = sum(1 for r in out_rows if r.get("verdict") == "PASS")
    print(f"\n汇总: PASS={n_pass}  ABNORMAL={len(abnormal)}  UNCLASSIFIED={len(unclassified)}  总行={len(out_rows)}")
    if abnormal:
        print("ABNORMAL 行（方向/幅度不符，需人工复核，勿据此判 PASS）:")
        for r in abnormal:
            print(f"  - {r['file']}: {r['reason']}")

    if args.out_json:
        payload = {
            "base": {"file": base["file"], "rg": b_rg, "bg": b_bg},
            "kind": kind,
            "rows": out_rows,
            "monotonicity_notes": notes if kind else [],
            "summary": {"pass": n_pass, "abnormal": len(abnormal), "unclassified": len(unclassified), "total": len(out_rows)},
        }
        Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out_json}")
    return 0 if not abnormal else 2


if __name__ == "__main__":
    raise SystemExit(main())
