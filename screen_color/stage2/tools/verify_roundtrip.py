#!/usr/bin/env python3
"""verify_roundtrip.py — explicit apply/rollback replay for round7/v2b/stage2.

Reads stage2_manifest.json + windows/*.json and replays every window set on the
real stock/candidate bytes (no camera, no root):

    apply(stock,     install)  == candidate   (sha + size)
    apply(candidate, rollback) == stock       (sha + size)
    apply(stock,     zero-change) == stock
    apply(candidate, reverse(install)) == stock

Also asserts the manifest shas/sizes match the files and that the UXC tail
numbers are the V2-B ones (EN 158,100 -> 158,964, tail 864 @ 158,100;
ZH 138,300 -> 139,180, tail 880 @ 138,300) while appFw stays 14 windows / 255 B.

Writes evidence/roundtrip.txt.  Exit 0 only if every check passes.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
WS = STAGE2.parents[4]
sys.path.insert(0, str(STAGE2))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402

MANIFEST = STAGE2 / "stage2_manifest.json"
DELIV = WS / "deliveries" / "A7CR-屏幕校准工具-20261221"
GOLDEN_APPFW_STOCK = WS / "work" / "ap" / "usr" / "lib" / "appFw.so"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(4 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    lines: list[str] = []
    fails: list[str] = []
    passed = 0
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))

    def ck(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed
        lines.append(("PASS  " if ok else "FAIL  ") + name
                     + (("  :: " + detail) if detail else ""))
        if not ok:
            fails.append(name)
        else:
            passed += 1

    lines.append("== round7/v2b/stage2 apply/rollback round-trip (offline) ==")
    for variant in ("studio211", "golden201"):
        v = m["variants"][variant]["targets"]
        roots: dict[str, dict[str, bytes]] = {}
        for t in A.TARGET_ORDER:
            if t == "appfw":
                stock_p = (STAGE2 / "build" / "stock_cache" / "appfw.bin"
                           if variant == "studio211" else GOLDEN_APPFW_STOCK)
                cand_p = (DELIV / "port" / "live-ap" / "out" / variant / "appFw-menu.so")
            elif t == "uxc_en":
                stock_p = STAGE2 / "stock" / "uxc_en.bin"
                cand_p = STAGE2 / "candidates" / "uxc_en.uxc"
            else:
                stock_p = STAGE2 / "stock" / "uxc_zh.bin"
                cand_p = STAGE2 / "candidates" / "uxc_zh.uxc"
            s = stock_p.read_bytes()
            c = cand_p.read_bytes()
            roots[t] = {"s": s, "c": c}
            tinfo = v[t]
            ck(f"{variant}/{t} stock sha+size == manifest",
               sha(s) == tinfo["stock_sha256"] and len(s) == tinfo["stock_size"],
               f"{len(s)} B {sha(s)[:16]}…")
            ck(f"{variant}/{t} candidate sha+size == manifest",
               sha(c) == tinfo["candidate_sha256"] and len(c) == tinfo["candidate_size"],
               f"{len(c)} B {sha(c)[:16]}…")
            docs = {}
            for d in ("install", "rollback", "zero-change"):
                path = STAGE2 / tinfo["windows"][d]
                doc = json.loads(path.read_text(encoding="utf-8"))
                ck(f"{variant}/{t}/{d} windows doc valid", not A.validate_windows_doc(doc))
                docs[d] = doc
            wins_i = A.windows_from_json(docs["install"])
            wins_r = A.windows_from_json(docs["rollback"])
            wins_z = A.windows_from_json(docs["zero-change"])
            as_dicts = lambda ws: [{"offset": o, "before": b, "after": a}
                                   for o, b, a in ws]
            got_i = A.apply_windows(s, as_dicts(wins_i), docs["install"]["after_size"])
            got_r = A.apply_windows(c, as_dicts(wins_r), docs["rollback"]["after_size"])
            got_z = A.apply_windows(s, as_dicts(wins_z), docs["zero-change"]["after_size"])
            got_rev = A.apply_windows(c, A.reverse_windows(as_dicts(wins_i)), len(s))
            ck(f"{variant}/{t} apply(stock, install) == candidate (sha+size)",
               got_i == c and sha(got_i) == tinfo["candidate_sha256"],
               f"{len(got_i)} B {sha(got_i)[:16]}…")
            ck(f"{variant}/{t} apply(candidate, rollback) == stock (sha+size)",
               got_r == s and sha(got_r) == tinfo["stock_sha256"],
               f"{len(got_r)} B {sha(got_r)[:16]}…")
            ck(f"{variant}/{t} apply(stock, zero-change) == stock",
               got_z == s)
            ck(f"{variant}/{t} apply(candidate, reverse(install)) == stock",
               got_rev == s)
            ck(f"{variant}/{t} rollback == reverse(install) window-wise",
               len(wins_i) == len(wins_r) and all(
                   (o1, b1, a1) == (o2, a2, b2)
                   for (o1, b1, a1), (o2, b2, a2) in zip(wins_i, wins_r)))
            if t == "appfw":
                ck(f"{variant}/appfw 14 windows / 255 changed B / sizes equal",
                   docs["install"]["window_count"] == 14
                   and docs["install"]["changed_bytes"] == 255
                   and len(s) == len(c) == 99960744,
                   f"{docs['install']['window_count']} windows / "
                   f"{docs['install']['changed_bytes']} B")
            else:
                exp_tail = 864 if t == "uxc_en" else 880
                ck(f"{variant}/{t} V2-B geometry: 3 windows, 46 edit B, "
                   f"{exp_tail} B append @ {len(s)}",
                   docs["install"]["window_count"] == 3
                   and docs["install"]["changed_bytes"] == 46
                   and docs["install"]["appended_bytes"] == exp_tail
                   and docs["install"]["windows"][-1]["offset"] == len(s)
                   and docs["install"]["windows"][-1]["before_len"] == 0
                   and docs["install"]["windows"][-1]["after_len"] == exp_tail,
                   f"windows={docs['install']['window_count']} edit="
                   f"{docs['install']['changed_bytes']} tail={exp_tail} @ {len(s)}")
                ck(f"{variant}/{t} zero-change 2 windows / 46 B",
                   docs["zero-change"]["window_count"] == 2
                   and docs["zero-change"]["before_bytes"] == 46)
        lines.append("")

    lines.append(f"roundtrip: {'PASS' if not fails else 'FAIL'} "
                 f"({passed}/{passed + len(fails)} checks)")
    out = STAGE2 / "evidence" / "roundtrip.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nwrote {out}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
