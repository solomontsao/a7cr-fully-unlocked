#!/usr/bin/env python3
"""measure_plate.py — V3 菜单测试照片的「主菜单大灰板」亮度/色度测量（离线，非真机）。

用法（照片先转 JPG，如 iPhone HEIC → JPG；缩放/构图与 G4-redo 相同）：
    /usr/local/bin/python3 measure_plate.py PHOTO1.jpg [PHOTO2.jpg ...] [--base PHOTO0.jpg] [--json out.json]
    /usr/local/bin/python3 measure_plate.py --dir DIR --base DIR/d8.jpg

对每张照片：缩到 1008×756 → 找「主菜单大灰板」连通域（与
`round7/g4-diag2/photo-analysis/analyze.py::detect_plate` 同一算法/同一 ROI 判据：
lum∈(40,150)、R−G<25 的最大 8-连通域，bbox 落于 300<x<800、280<y<560）→
输出灰板的 mean R/G/B、Y=Rec.709 luma、R/G、B/G；若给 --base 再输出相对 base 的
Y 比 / R/G 比 / B/G 比。

判读（V3；相对 d8 = 固件默认，neutral boot，见 ../RUNBOOK.md §4）：
  d1  R/G ×0.914, B/G ×0.930    d4  R/G ×0.961, B/G ×0.961    d7  ×0.992
  d9  R/G ×1.008, B/G ×1.008    d12 R/G ×1.041, B/G ×1.033    d15 R/G ×1.085, B/G ×1.076
  d0 = 原厂直通（本构建 neutral boot 时与 d8 等价）；d8b 回中性应与 d8 差 ±3% 内
  V3 是 tint-only 阶梯：d1 相对 d8 的 R/G −8.6%，d15 +8.5%，按相对比值判读（照片量化），肉眼两端可辨
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

W, H = 1008, 756
LUMA = np.array([0.2126, 0.7152, 0.0722])


def _components(mask, min_area=20000):
    h, w = mask.shape
    vis = np.zeros_like(mask, dtype=bool)
    out = []
    ys, xs = np.where(mask)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if vis[sy, sx]:
            continue
        q = deque([(sy, sx)])
        vis[sy, sx] = True
        pts = []
        while q:
            cy, cx = q.popleft()
            pts.append((cy, cx))
            for dy in (-1, 0, 1):
                ny = cy + dy
                if ny < 0 or ny >= h:
                    continue
                for dx in (-1, 0, 1):
                    nx = cx + dx
                    if 0 <= nx < w and mask[ny, nx] and not vis[ny, nx]:
                        vis[ny, nx] = True
                        q.append((ny, nx))
        if len(pts) >= min_area:
            out.append(pts)
    return out


def load_photo(path: str) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    im = im.resize((W, H), Image.LANCZOS)
    return np.asarray(im).astype(np.float64)


def detect_plate(a: np.ndarray):
    """Same ROI as g4-diag2/photo-analysis/analyze.py::detect_plate."""
    lum = a.mean(2)
    R, G = a[..., 0], a[..., 1]
    m = (lum > 40) & (lum < 150) & (R - G < 25)
    best = None
    for pts in _components(m):
        ys = [p[0] for p in pts]
        xs = [p[1] for p in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x0 > 300 and x1 < 800 and y0 > 280 and y1 < 560:
            if best is None or len(pts) > len(best):
                best = pts
    if best is None:
        raise RuntimeError("menu plate not found (is this the main 'Screen Color' page with the big grey plate?)")
    mask = np.zeros(lum.shape, dtype=bool)
    yy = np.array([p[0] for p in best])
    xx = np.array([p[1] for p in best])
    mask[yy, xx] = True
    return mask, (int(xx.min()), int(yy.min()), int(xx.max()), int(yy.max()))


def measure(path: str, box: str | None = None) -> dict:
    a = load_photo(path)
    if box:
        x0, y0, x1, y1 = (int(v) for v in box.split(","))
        mask = np.zeros(a.shape[:2], dtype=bool)
        mask[y0:y1 + 1, x0:x1 + 1] = True
        bbox = (x0, y0, x1, y1)
    else:
        mask, bbox = detect_plate(a)
    p = a[mask].mean(0)
    return {
        "file": path,
        "n": int(mask.sum()),
        "R": round(float(p[0]), 2),
        "G": round(float(p[1]), 2),
        "B": round(float(p[2]), 2),
        "Y": round(float(p @ LUMA), 2),
        "rg": round(float(p[0] / p[1]), 4),
        "bg": round(float(p[2] / p[1]), 4),
        "bbox": list(bbox),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("photos", nargs="*", help="JPG/PNG photos of the main Screen Colour page (grey plate)")
    ap.add_argument("--dir", help="measure all *.jpg/*.png in this directory (sorted)")
    ap.add_argument("--base", help="baseline photo (d8, stock pass-through) for relative ratios; default = first photo")
    ap.add_argument("--box", help="fixed ROI x0,y0,x1,y1 (1008x756 scale) — use when the plate detector fails (e.g. a strongly tinted frame breaks the grey mask)")
    ap.add_argument("--json", help="write full results as JSON")
    args = ap.parse_args(argv)
    files = list(args.photos)
    if args.dir:
        d = Path(args.dir)
        files += [str(p) for p in sorted(list(d.glob("*.jpg")) + list(d.glob("*.jpeg")) + list(d.glob("*.png")))]
    if not files:
        ap.error("no photos given (pass files or --dir DIR)")
    rows, errs = [], []
    base = measure(args.base, box=None) if args.base else None
    box = args.box or ((",".join(map(str, base["bbox"]))) if base else None)
    for f in files:
        try:
            rows.append(measure(f, box=args.box))
        except Exception as e:  # noqa: BLE001
            if box and not args.box:
                # strongly tinted frame: grey mask fails -> reuse the d8 baseline plate bbox
                try:
                    rows.append(measure(f, box=box))
                    continue
                except Exception:  # noqa: BLE001
                    pass
            errs.append({"file": f, "error": f"{type(e).__name__}: {e}"})
    if base is None:
        base = rows[0] if rows else None
    print(f"{'file':44s} {'n':>6s} {'R':>7s} {'G':>7s} {'B':>7s} {'Y':>7s} {'R/G':>7s} {'B/G':>7s}"
          + ("  Y/base  R/G/base  B/G/base" if base else ""))
    for r in rows:
        line = (f"{Path(r['file']).name:44s} {r['n']:6d} {r['R']:7.2f} {r['G']:7.2f} {r['B']:7.2f} "
                f"{r['Y']:7.2f} {r['rg']:7.4f} {r['bg']:7.4f}")
        if base:
            r["Y_vs_base"] = round(r["Y"] / base["Y"], 4)
            r["rg_vs_base"] = round(r["rg"] / base["rg"], 4)
            r["bg_vs_base"] = round(r["bg"] / base["bg"], 4)
            line += f"  {r['Y_vs_base']:7.3f}  {r['rg_vs_base']:7.3f}  {r['bg_vs_base']:7.3f}"
        print(line)
    for e in errs:
        print("ERROR", e["file"], "→", e["error"], file=sys.stderr)
    if args.json:
        Path(args.json).write_text(json.dumps({"base": base, "rows": rows, "errors": errs},
                                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", args.json)
    return 0 if rows and not errs else 1


if __name__ == "__main__":
    raise SystemExit(main())
