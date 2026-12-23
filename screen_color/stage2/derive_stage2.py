#!/usr/bin/env python3
"""derive_stage2.py — offline: derive V2-B Stage2 AP windows + manifest (no camera).

Inputs (read-only):
  * stock:    the Studio 2.11 nflasha15 dump (work/live/out/parts/nflasha15.bin)
              -> /lib/appFw.so + /share/app/string_{english,simplifiedchinese}_func_j.uxc
  * appFw candidates: port/live-ap/out/{studio211,golden201}/appFw-menu.so
  * UXC candidates:  work/screencolor-port/round7/v2b/live/out/studio211/uxc/*.uxc (V2-B)
  * golden stock appFw: work/ap/usr/lib/appFw.so

Outputs (write scope: this directory only):
  stock/uxc_en.bin, stock/uxc_zh.bin          (small stock UXC copies, 296 KB)
  candidates/uxc_en.uxc, candidates/uxc_zh.uxc (V2-B UXC copies, 298 KB)
  windows/<variant>-<target>-<direction>.json  (install / rollback / zero-change)
  stage2_manifest.json                        (the index the driver reads)
  evidence/derive_stage2.txt                  (human-readable derivation log)

For every pair: windows are the exact maximal diff runs (gap=0):
  appFw: 14 windows / 255 B (no size change)
  uxc_en: 2 edit windows (46 B) + 1 append window (864 B @ 158,100) -> 158,964 B
  uxc_zh: 2 edit windows (46 B) + 1 append window (880 B @ 138,300) -> 139,180 B
Every derivation is replayed in-memory: apply(stock, install) == candidate,
apply(candidate, rollback) == stock, apply(stock, zero-change) == stock.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402

NFLASHA15 = WS / "work" / "live" / "out" / "parts" / "nflasha15.bin"
EXT2_TOOL = WS / "tools" / "ext2.py"
DELIV = WS / "deliveries" / "A7CR-屏幕校准工具-20261221"
V2B_LIVE = WS / "work" / "screencolor-port" / "round7" / "v2b" / "live"

APPFW_STUDIO_CAND = DELIV / "port" / "live-ap" / "out" / "studio211" / "appFw-menu.so"
APPFW_GOLDEN_CAND = DELIV / "port" / "live-ap" / "out" / "golden201" / "appFw-menu.so"
APPFW_GOLDEN_STOCK = WS / "work" / "ap" / "usr" / "lib" / "appFw.so"
UXC_STOCK_DIR = WS / "work" / "ap" / "usr" / "share" / "app"
UXC_CAND_DIR = V2B_LIVE / "out" / "studio211" / "uxc"
V2B_CPAPP = {
    "studio211": V2B_LIVE / "out" / "studio211" / "cpapp-menu.bin",
    "golden201": V2B_LIVE / "out" / "golden201" / "cpapp-menu.bin",
}

EXPECTED_APPFW = {
    "studio211": (A.TARGETS["appfw"]["stock_sha256"],
                  A.TARGETS["appfw"]["studio211_candidate_sha256"]),
    "golden201": (A.TARGETS["appfw"]["stock_sha256"],
                  A.TARGETS["appfw"]["golden201_candidate_sha256"]),
}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load_ext2_reader():
    """Load tools/ext2.py and return an Ext2 over the nflasha15 dump."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("stage2_tools_ext2", EXT2_TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Ext2(str(NFLASHA15))


def extract_stock_from_dump() -> dict[str, bytes]:
    """Extract the three stock files from nflasha15 via tools/ext2.py."""
    ext = load_ext2_reader()
    out = {}
    for name in A.TARGET_ORDER:
        meta = A.TARGETS[name]
        ino = ext.resolve(meta["partition_path"])
        data = ext.read_file(ino)
        out[name] = data
    return out


GOLDEN_APPFW_STOCK_SHA = "6848096ac8c0c736dd084ee813215c2937c055908c36660cf274ba7249db608e"


def load_or_extract_stock(*, stock_appfw: Path | None) -> dict[str, dict[str, bytes]]:
    """Return per-variant stock bytes: {"studio211": {...}, "golden201": {...}}.

    UXC stock is identical in 2.01 golden and Studio 2.11 (same sha); the appFw
    stock differs: studio211 = 10eee311… (nflasha15 dump), golden201 = 6848096a…
    (2.01 analysis/a7cr_tar + work/ap/usr/lib/appFw.so).
    """
    cache = HERE / "build" / "stock_cache"
    cache.mkdir(parents=True, exist_ok=True)
    dump = extract_stock_from_dump()
    for name in A.TARGET_ORDER:
        meta = A.TARGETS[name]
        if sha(dump[name]) != meta["stock_sha256"]:
            raise SystemExit(f"dump stock sha mismatch for {name}: {sha(dump[name])}")
        cp = cache / (name + ".bin")
        if not cp.is_file():
            cp.write_bytes(dump[name])

    golden_path = None
    for cand in (stock_appfw, APPFW_GOLDEN_STOCK):
        if cand and Path(cand).is_file() and \
                sha(Path(cand).read_bytes()) == GOLDEN_APPFW_STOCK_SHA:
            golden_path = Path(cand)
            break
    if golden_path is None:
        raise SystemExit("golden201 stock appFw (6848096a…) not found; "
                         "pass --golden-stock-appfw")
    golden_af = golden_path.read_bytes()
    return {
        "studio211": {"appfw": dump["appfw"], "uxc_en": dump["uxc_en"],
                      "uxc_zh": dump["uxc_zh"]},
        "golden201": {"appfw": golden_af, "uxc_en": dump["uxc_en"],
                      "uxc_zh": dump["uxc_zh"]},
    }


def derive_for_variant(variant: str, stock: dict[str, bytes], *,
                       allow_new_uxc: bool = False) -> dict:
    """Return manifest entry for one variant; write windows files."""
    files = {}
    log = []
    # --- appFw candidate ---------------------------------------------------
    cand_path = APPFW_STUDIO_CAND if variant == "studio211" else APPFW_GOLDEN_CAND
    cand = cand_path.read_bytes()
    exp_stock, exp_cand = EXPECTED_APPFW[variant]
    want_stock = (A.TARGETS["appfw"]["stock_sha256"] if variant == "studio211"
                  else GOLDEN_APPFW_STOCK_SHA)
    if sha(stock["appfw"]) != want_stock:
        raise SystemExit(f"{variant} appFw stock sha mismatch: {sha(stock['appfw'])} "
                         f"!= {want_stock}")
    if sha(cand) != exp_cand:
        raise SystemExit(f"{variant} appFw candidate sha mismatch: {sha(cand)} != {exp_cand}")
    files["appfw"] = {"candidate_path": str(cand_path), "candidate": cand,
                      "candidate_sha256": sha(cand)}
    # --- UXC candidates ----------------------------------------------------
    for name, fname in (("uxc_en", "string_english_func_j.uxc"),
                        ("uxc_zh", "string_simplifiedchinese_func_j.uxc")):
        p = UXC_CAND_DIR / fname
        if not p.is_file():
            raise SystemExit(f"missing V2-B UXC candidate: {p}")
        cand_u = p.read_bytes()
        exp = A.TARGETS[name]["candidate_sha256"]
        if sha(cand_u) != exp and not allow_new_uxc:
            raise SystemExit(
                f"{name} candidate sha mismatch: {sha(cand_u)} != {exp} "
                f"(V2-B output changed? rerun with --allow-new-uxc and update stage2_abi)"
            )
        files[name] = {"candidate_path": str(p), "candidate": cand_u,
                       "candidate_sha256": sha(cand_u)}

    targets_out = {}
    for name in A.TARGET_ORDER:
        meta = A.TARGETS[name]
        s = stock[name]
        c = files[name]["candidate"]
        cand_sha = files[name]["candidate_sha256"]
        stock_sha = sha(s)
        if name != "appfw" and stock_sha != meta["stock_sha256"]:
            raise SystemExit(f"stock sha mismatch {name}: {stock_sha}")
        if name == "appfw" and variant == "studio211" and \
                stock_sha != meta["stock_sha256"]:
            raise SystemExit(f"studio211 appFw stock sha mismatch: {stock_sha}")
        wins = A.derive_windows(s, c, gap=0)
        reb = A.derive_windows(c, s, gap=0)
        rev = A.reverse_windows(wins)
        zero = A.zero_change_windows(wins, s)

        # exactness cross-checks -------------------------------------------------
        assert A.apply_windows(s, wins, len(c)) == c, \
            f"{variant}/{name}: install replay != candidate"
        assert A.apply_windows(c, reb, len(s)) == s, \
            f"{variant}/{name}: rollback derivation != stock"
        assert A.apply_windows(s, zero, len(s)) == s, \
            f"{variant}/{name}: zero-change replay != stock"
        assert A.apply_windows(s, rev, len(s)) == s, \
            f"{variant}/{name}: reversed install windows != stock"
        assert len(reb) == len(rev) and all(
            r["offset"] == v["offset"] and r["before"] == v["before"] and r["after"] == v["after"]
            for r, v in zip(reb, rev)), f"{variant}/{name}: reverse != re-derived"
        # zero-change windows must be same-size edits only
        assert all(len(w["before"]) == len(w["after"]) for w in zero)
        # V2-B expected geometry: appFw unchanged (14 windows / 255 B);
        # UXC EN 2 edits + 864 B append @158,100; ZH 2 edits + 880 B append @138,300
        if name == "appfw":
            assert len(wins) == 14 and sum(
                len(w["before"]) for w in wins if w["before"] != w["after"]) == 255, \
                f"{variant}/appfw: expected 14 windows / 255 B"
        elif name == "uxc_en":
            assert len(wins) == 3 and wins[-1]["before"] == b"" \
                and wins[-1]["offset"] == 158100 and len(wins[-1]["after"]) == 864 \
                and sum(len(w["before"]) for w in wins
                        if w["before"] != w["after"]) == 46, \
                f"{variant}/uxc_en: expected 2 edits (46 B) + 864 B append @158,100"
        elif name == "uxc_zh":
            assert len(wins) == 3 and wins[-1]["before"] == b"" \
                and wins[-1]["offset"] == 138300 and len(wins[-1]["after"]) == 880 \
                and sum(len(w["before"]) for w in wins
                        if w["before"] != w["after"]) == 46, \
                f"{variant}/uxc_zh: expected 2 edits (46 B) + 880 B append @138,300"

        for direction, wl, bsha, asha, bsz, asz, fl in (
            ("install", wins, stock_sha, cand_sha, len(s), len(c), 0),
            ("rollback", rev, cand_sha, stock_sha, len(c), len(s), 0),
            ("zero-change", zero, stock_sha, stock_sha, len(s), len(s),
             A.FLAG_ZERO_CHANGE),
        ):
            doc = A.windows_to_json(
                wl, target=name, variant=variant, direction=direction,
                before_sha=bsha, after_sha=asha, before_size=bsz, after_size=asz,
                flags=fl, stock_sha=stock_sha, candidate_sha=cand_sha,
                sources={"stock": "work/live/out/parts/nflasha15.bin (ext2 "
                                  + meta["partition_path"] + ")",
                         "candidate": str(files[name]["candidate_path"]),
                         "derivation": "exact maximal diff runs (gap=0) "
                                       + ("+ append window" if direction != "zero-change"
                                          and len(c) != len(s) else "")},
            )
            errs = A.validate_windows_doc(doc)
            if errs:
                raise SystemExit(f"invalid windows {variant}/{name}/{direction}: {errs}")
            fname = f"windows/{variant}-{name}-{direction}.json"
            (HERE / fname).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
            log.append(
                f"{variant:9s} {name:7s} {direction:11s} windows={doc['window_count']:2d} "
                f"before={doc['before_bytes']:4d} after={doc['after_bytes']:4d} "
                f"changed={doc['changed_bytes']:3d}  before_sha={bsha[:12]}… "
                f"after_sha={asha[:12]}…"
            )
        targets_out[name] = {
            "target_id": meta["target_id"],
            "runtime_path": meta["runtime_path"],
            "partition_path": meta["partition_path"],
            "inode": meta["inode"],
            "stock_sha256": stock_sha,
            "stock_size": len(s),
            "candidate_sha256": cand_sha,
            "candidate_size": len(c),
            "changed_bytes": sum(len(w["before"]) for w in wins
                                 if w["before"] != w["after"]),
            "window_count_install": len(wins),
            "window_count_rollback": len(rev),
            "window_count_zero_change": len(zero),
            "windows": {
                "install": f"windows/{variant}-{name}-install.json",
                "rollback": f"windows/{variant}-{name}-rollback.json",
                "zero-change": f"windows/{variant}-{name}-zero-change.json",
            },
        }
    return {"label": variant, "targets": targets_out, "log": log}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variant", choices=("studio211", "golden201", "both"), default="both")
    ap.add_argument("--stock-appfw", default=None,
                    help="optional local 2.01 golden appFw copy (6848096a…)")
    ap.add_argument("--golden-stock-appfw", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--allow-new-uxc", action="store_true",
                    help="accept V2-B UXC whose sha differs from stage2_abi constants")
    ap.add_argument("--no-write", action="store_true", help="derive + verify only")
    args = ap.parse_args(argv)

    for d in ("stock", "candidates", "windows", "evidence", "build"):
        (HERE / d).mkdir(parents=True, exist_ok=True)

    print("[derive] stock: nflasha15 dump", NFLASHA15, flush=True)
    stock_by_variant = load_or_extract_stock(
        stock_appfw=Path(args.stock_appfw) if args.stock_appfw else None)
    # small stock copies for offline use / tests (UXC is variant-independent)
    (HERE / "stock" / "uxc_en.bin").write_bytes(stock_by_variant["studio211"]["uxc_en"])
    (HERE / "stock" / "uxc_zh.bin").write_bytes(stock_by_variant["studio211"]["uxc_zh"])
    shutil.copyfile(UXC_CAND_DIR / "string_english_func_j.uxc",
                    HERE / "candidates" / "uxc_en.uxc")
    shutil.copyfile(UXC_CAND_DIR / "string_simplifiedchinese_func_j.uxc",
                    HERE / "candidates" / "uxc_zh.uxc")

    variants = ("studio211", "golden201") if args.variant == "both" else (args.variant,)
    entries = {}
    logs = []
    for v in variants:
        e = derive_for_variant(v, stock_by_variant[v], allow_new_uxc=args.allow_new_uxc)
        logs.extend(e.pop("log"))
        entries[v] = e

    # optional V2-B CP-live info for the Stage2 sequence / report
    cp_info = {}
    for v in variants:
        p = V2B_CPAPP[v]
        if p.is_file():
            cp_info[v] = {"path": str(p), "size": p.stat().st_size,
                          "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        cp_manifest = V2B_LIVE / "out" / v / "candidate-manifest.json"
        if cp_manifest.is_file():
            try:
                m = json.loads(cp_manifest.read_text(encoding="utf-8"))
                cp_info.setdefault(v, {})["candidate_manifest"] = str(cp_manifest)
                if isinstance(m.get("uxc"), dict):
                    cp_info[v]["v2b_uxc_sha256"] = {
                        f["name"]: f.get("sha256") for f in m["uxc"].get("files", [])}
            except Exception as exc:  # noqa: BLE001
                cp_info.setdefault(v, {})["manifest_error"] = str(exc)

    manifest = {
        "schema": "a7cr-s2-manifest/v1",
        "generated_utc": A.utcnow(),
        "round": "round7/v2b/stage2 (V2-B UXC rebuild; appFw unchanged; /usr ro->rw->ro)",
        "note": "Stage2 AP write plan for round7 V2-B (appFw 262977cd… + V2-B UXC "
                "EN c810ec67… / ZH 611a4b73…, variable-length). a7apwrite.so remounts "
                "/usr rw before the target open and back to ro after; "
                "a7remountprobe.so probes the capability without writing. "
                "Offline derived; no camera write performed by this script.",
        "default_variant": "studio211",
        "worker": {"file": "a7apwrite.so",
                   "sha256": hashlib.sha256((HERE / "a7apwrite.so").read_bytes()).hexdigest()
                   if (HERE / "a7apwrite.so").is_file() else None,
                   "size": (HERE / "a7apwrite.so").stat().st_size
                   if (HERE / "a7apwrite.so").is_file() else None},
        "driver": {"file": "stage2_driver.py",
                   "sha256": hashlib.sha256((HERE / "stage2_driver.py").read_bytes()).hexdigest()
                   if (HERE / "stage2_driver.py").is_file() else None,
                   "abi": "stage2_abi.py",
                   "abi_sha256": hashlib.sha256((HERE / "stage2_abi.py").read_bytes()).hexdigest()
                   if (HERE / "stage2_abi.py").is_file() else None},
        "stock_partition": {
            "dump": "work/live/out/parts/nflasha15.bin",
            "device_path": "/dev/cnflasha15",
            "partition": "nflasha15",
            "fs": "ext2",
            "size": A.NFLASHA15_SIZE,
            "runtime_mount": "/usr",
        },
        "api": {"request_magic": "A7S2W001", "result_magic": "A7S2R001",
                "max_request_bytes": A.MAX_REQUEST_HOST,
                "remount_report_magic": "A7S2M001",
                "remount_report_bytes": A.RM_SIZE,
                "probe_request_magic": "A7RPW001",
                "probe_request_bytes": A.PROBE_REQ_SIZE},
        "variants": entries,
        "v2b_cp_live": cp_info,
        "notes": [
            "values for variant studio211 are the ones to use on THIS camera "
            "(Studio 2.11; body SN D1327034D646)",
            "appFw stock sha 10eee311…; candidate sha 262977cd… (unchanged from "
            "round1 live-ap). UXC candidate sha = round7 V2-B (c810ec67… / 611a4b73…).",
            "UXC changed sizes: EN 158,100 -> 158,964 (tail 864 B); "
            "ZH 138,300 -> 139,180 (tail 880 B).",
            "ext2 block arithmetic (dump inodes, 1024 B blocks): EN maps 155 data "
            "blocks (12 direct + 143 indirect, i_blocks 312 = 155+1 indirect) and "
            "needs 156 for 158,964 B -> ftruncate() must ALLOCATE 1 new data block "
            "(nflasha15 has 59,908 free blocks; inode group 41 has 6,144 free; "
            "expect i_blocks 312 -> 314 after install). ZH maps 136 data blocks "
            "(12+124) and needs 136 for 139,180 B -> no new block (i_blocks 274 "
            "unchanged). appFw is size-unchanged (97,618 data blocks, i_blocks 196006). "
            "A read-only /usr or a full ext2 would make the EN ftruncate/pwrite fail "
            "-> the worker then reports PWRITE/TRUNCATE and rolls back.",
        ],
        "probe_worker": {"file": "a7remountprobe.so",
                         "sha256": hashlib.sha256(
                             (HERE / "a7remountprobe.so").read_bytes()).hexdigest()
                         if (HERE / "a7remountprobe.so").is_file() else None,
                         "size": (HERE / "a7remountprobe.so").stat().st_size
                         if (HERE / "a7remountprobe.so").is_file() else None},
        "remount": {
            "report_path": "/tmp/jiritsu/a7cr.s2.remount",
            "report_magic": "A7S2M001",
            "report_bytes": A.RM_SIZE,
            "probe_worker": "a7remountprobe.so",
            "request_magic": "A7RPW001",
            "new_status": {"REMOUNT_RW": A.ST_ERR_REMOUNT_RW,
                           "REMOUNT_RO": A.ST_ERR_REMOUNT_RO},
            "new_phases": {"REMOUNT_RW": A.PHASE_REMOUNT_RW,
                           "REMOUNT_RO": A.PHASE_REMOUNT_RO},
            "mount_syscall": 40,
            "MS_REMOUNT": 32,
            "MS_RDONLY": 1,
        },
    }
    if not args.no_write:
        (HERE / "stage2_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        text = "\n".join(logs)
        (HERE / "evidence" / "derive_stage2.txt").write_text(
            text + "\n\nmanifest: stage2_manifest.json\n", encoding="utf-8")
    print(text if logs else "(no write)", flush=True)
    print("[derive] OK ->", HERE / "stage2_manifest.json", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
