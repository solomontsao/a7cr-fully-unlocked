#!/usr/bin/env python3
"""derive_stage2.py — offline: derive V4 Stage2 AP windows + manifest (no camera).

Round7/rprime/stage2 (R8-C): re-pin of the V3 stage2 AP writer to the
**V4** appFw candidate.  ONLY Studio 2.11 / variant ``studio211`` is
supported; golden201 has no V4 appFw candidate and is intentionally absent.

Inputs (read-only):
  * stock:    the Studio 2.11 nflasha15 dump (work/live/out/parts/nflasha15.bin)
              -> /lib/appFw.so + /share/app/string_{english,simplifiedchinese}_func_j.uxc
  * appFw candidate: round7/v4/appfw/candidates/studio211/appFw-menu.so
              (V4 = R′ f7a1f651… + S-A true switch + _f menu labels/values;
              26ca5183…, 99,960,744 B)
  * UXC candidates:  round7/v4/uxc/candidates/{uxc_f_en.uxc,uxc_f_zh.uxc}
              (+31 `_f` labels: EN 81887923… 146,472 B / ZH 37e982c8… 126,640 B)
  * V4 appFw windows reference: round7/v4/appfw/windows/studio211-appfw-*.json
              (cross-check: this script re-derives the same windows from
               stock + candidate; the two derivations must agree window-wise)

Outputs (write scope: this directory only):
  stock/uxc_en.bin, stock/uxc_zh.bin          (small stock UXC copies, 296 KB)
  build/stock_cache/{appfw,uxc_en,uxc_zh}.bin (stock copies; excluded from SHA256SUMS)
  candidates/appFw-menu.so                    (R′ appFw copy, 100 MB)
  candidates/uxc_en.uxc, candidates/uxc_zh.uxc (V3 UXC copies, 298 KB)
  windows/studio211-<target>-<direction>.json (install / rollback / zero-change)
  stage2_manifest.json                        (the index the driver reads)
  evidence/derive_stage2.txt                  (human-readable derivation log)

For every pair:
  appFw: 105 raw maximal diff runs / 527 B, coalesced deterministically by
         smallest-gap merging to 64 windows / 697 B (no size change)
  uxc_en: 2 edit windows (62 B) + 1 append window (812 B @ 145,660) -> 146,472 B
  uxc_zh: 2 edit windows (62 B) + 1 append window (728 B @ 125,912) -> 126,640 B
  zero-change: install windows replayed with before==after==stock bytes
               (appFw 64/697 identity changed 0; UXC 2/62; flags=1)
Every derivation is replayed in-memory: apply(stock, install) == candidate,
apply(candidate, rollback) == stock, apply(stock, zero-change) == stock.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[4]
RPRIME = HERE.parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402

NFLASHA15 = WS / "work" / "live" / "out" / "parts" / "nflasha15.bin"
EXT2_TOOL = WS / "tools" / "ext2.py"
V3_LIVE = WS / "work" / "screencolor-port" / "round7" / "v3" / "live"

APPFW_CAND = RPRIME / "appfw" / "candidates" / "studio211" / "appFw-menu.so"
UXC_CAND_DIR = RPRIME / "uxc" / "candidates"
UXC_CAND_FILES = {"uxc_en": "uxc_f_en.uxc", "uxc_zh": "uxc_f_zh.uxc"}
APPFW_REF_WINDOWS = RPRIME / "appfw" / "windows"
V3_CPAPP = V3_LIVE / "out" / "studio211" / "cpapp-menu.bin"
V3_CP_MANIFEST = V3_LIVE / "out" / "studio211" / "candidate-manifest.json"
V3_CPAPP_SHA = "7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7"

APPFW_SOURCES = {
    "stock": "work/live/out/parts/nflasha15.bin (ext2 /lib/appFw.so)",
    "rprime_base": "work/screencolor-port/round7/rprime/appfw/candidates/studio211/"
                   "appFw-menu.so (sha256 " + A.APPFW_RPRIME_SHA256 + " = V3 262977cd… + Design R′)",
    "candidate": str(APPFW_CAND),
    "design": "V4 = R′ + S-A true switch (speech gate off, 0x7d1 clamps stock, new 0x7d1 hook, "
              "helper 272 B with Off→(4,15)) + _f menu labels/values (screen color switch, 7 temp, "
              "15 tint G+6..M+6, _f descriptions)",
}
APPFW_DERIVATION = {
    "install": "105 raw maximal diff runs (527 B) coalesced deterministically to 64 windows / 697 B "
               "(repeatedly merge smallest gap; tie lower index)",
    "rollback": "reverse(install); same 64 offsets, candidate→stock",
    "zero-change": "zero-change drill: 64 install windows with before==after==stock bytes (flags=1)",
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


def stage_stock_and_candidates() -> dict[str, bytes]:
    """Extract stock from the dump, stage stock/candidate copies, verify pins."""
    cache = HERE / "build" / "stock_cache"
    cache.mkdir(parents=True, exist_ok=True)
    dump = extract_stock_from_dump()
    for name in A.TARGET_ORDER:
        meta = A.TARGETS[name]
        got = sha(dump[name])
        if got != meta["stock_sha256"]:
            raise SystemExit(f"dump stock sha mismatch for {name}: {got}")
        if len(dump[name]) != meta["stock_size"]:
            raise SystemExit(f"dump stock size mismatch for {name}: "
                             f"{len(dump[name])} != {meta['stock_size']}")
        (cache / (name + ".bin")).write_bytes(dump[name])

    # small stock copies used by the offline tests / roundtrip (UXC only; the
    # 100 MB appFw stock stays in build/stock_cache, matching V3 convention)
    (HERE / "stock").mkdir(parents=True, exist_ok=True)
    (HERE / "stock" / "uxc_en.bin").write_bytes(dump["uxc_en"])
    (HERE / "stock" / "uxc_zh.bin").write_bytes(dump["uxc_zh"])

    # --- appFw R′ candidate ------------------------------------------------
    meta = A.TARGETS["appfw"]
    if not APPFW_CAND.is_file():
        raise SystemExit(f"missing R′ appFw candidate: {APPFW_CAND}")
    af = APPFW_CAND.read_bytes()
    if sha(af) != meta["candidate_sha256"]:
        raise SystemExit(f"R′ appFw candidate sha mismatch: {sha(af)} != "
                         f"{meta['candidate_sha256']}")
    if len(af) != meta["candidate_size"]:
        raise SystemExit(f"R′ appFw candidate size mismatch: {len(af)} != "
                         f"{meta['candidate_size']}")
    (HERE / "candidates").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(APPFW_CAND, HERE / "candidates" / "appFw-menu.so")
    cands = {"appfw": af}

    # --- V3 UXC candidates (reused byte-identically by R′) -----------------
    for name in ("uxc_en", "uxc_zh"):
        fname = UXC_CAND_FILES[name]
        p = UXC_CAND_DIR / fname
        if not p.is_file():
            raise SystemExit(f"missing R′ UXC candidate: {p}")
        data = p.read_bytes()
        exp = A.TARGETS[name]["candidate_sha256"]
        if sha(data) != exp:
            raise SystemExit(f"{name} candidate sha mismatch: {sha(data)} != {exp}")
        if len(data) != A.TARGETS[name]["candidate_size"]:
            raise SystemExit(f"{name} candidate size mismatch: {len(data)}")
        shutil.copyfile(p, HERE / "candidates" / (name + ".uxc"))
        cands[name] = data
    return {"stock": dump, "cand": cands}


def check_appfw_geometry(wins: list[dict], zero: list[dict], c: bytes,
                         s: bytes) -> None:
    """Hard geometry pins for the V4 appFw candidate: 64 coalesced windows / 697 B."""
    got = tuple((w["offset"], len(w["before"])) for w in wins)
    if got != A.APPFW_EXPECTED_WINDOWS:
        raise SystemExit(
            "appfw window geometry differs from the V4 pin:\n"
            f"  got  {got[:4]}... ({len(got)})\n  want {A.APPFW_EXPECTED_WINDOWS[:4]}... ({len(A.APPFW_EXPECTED_WINDOWS)})")
    changed = sum(len(w["before"]) for w in wins if w["before"] != w["after"])
    assert changed == A.APPFW_V4_CHANGED_BYTES == 697, f"appfw changed bytes {changed} != 697"
    assert len(s) == len(c) == A.TARGETS["appfw"]["stock_size"] == 99960744
    assert len(wins) == len(zero) == A.APPFW_V4_MAX_WINDOWS == 64
    assert all(w["before"] == w["after"] for w in zero)
    assert all(len(w["before"]) == len(w["after"]) for w in wins)


def derive_all() -> dict:
    """Derive windows + manifest; returns the manifest dict."""
    for d in ("stock", "candidates", "windows", "evidence", "build"):
        (HERE / d).mkdir(parents=True, exist_ok=True)

    print("[derive] stock: nflasha15 dump", NFLASHA15, flush=True)
    staged = stage_stock_and_candidates()
    stock = staged["stock"]
    cands = staged["cand"]

    files = {
        "appfw": {"candidate_path": APPFW_CAND, "candidate": cands["appfw"]},
        "uxc_en": {"candidate_path": UXC_CAND_DIR / UXC_CAND_FILES["uxc_en"],
                   "candidate": cands["uxc_en"]},
        "uxc_zh": {"candidate_path": UXC_CAND_DIR / UXC_CAND_FILES["uxc_zh"],
                   "candidate": cands["uxc_zh"]},
    }

    log: list[str] = []
    targets_out = {}
    for name in A.TARGET_ORDER:
        meta = A.TARGETS[name]
        s = stock[name]
        c = files[name]["candidate"]
        stock_sha = sha(s)
        cand_sha = sha(c)
        if stock_sha != meta["stock_sha256"]:
            raise SystemExit(f"stock sha mismatch {name}: {stock_sha}")
        if cand_sha != meta["candidate_sha256"]:
            raise SystemExit(f"candidate sha mismatch {name}: {cand_sha}")
        if len(s) != meta["stock_size"] or len(c) != meta["candidate_size"]:
            raise SystemExit(f"size mismatch {name}: {len(s)} -> {len(c)}")
        raw_wins = A.derive_windows(s, c, gap=0)
        raw_reb = A.derive_windows(c, s, gap=0)
        if name == "appfw":
            # 105 raw runs / 527 B; stage2 allows at most 64 windows -> coalesce.
            raw_changed = sum(len(w["before"]) for w in raw_wins if w["before"] != w["after"])
            assert len(raw_wins) == A.APPFW_V4_RAW_RUNS == 105, f"appfw raw runs {len(raw_wins)}"
            assert raw_changed == A.APPFW_V4_RAW_BYTES == 527, f"appfw raw bytes {raw_changed}"
            wins = A.coalesce_windows(raw_wins, s, c, A.APPFW_V4_MAX_WINDOWS)
            reb = A.coalesce_windows(raw_reb, c, s, A.APPFW_V4_MAX_WINDOWS)
        else:
            wins = raw_wins
            reb = raw_reb
        rev = A.reverse_windows(wins)
        zero = A.zero_change_windows(wins, s)

        # exactness cross-checks -------------------------------------------------
        assert A.apply_windows(s, wins, len(c)) == c, \
            f"studio211/{name}: install replay != candidate"
        assert A.apply_windows(c, reb, len(s)) == s, \
            f"studio211/{name}: rollback derivation != stock"
        assert A.apply_windows(s, zero, len(s)) == s, \
            f"studio211/{name}: zero-change replay != stock"
        assert A.apply_windows(s, rev, len(s)) == s, \
            f"studio211/{name}: reversed install windows != stock"
        assert len(reb) == len(rev) and all(
            r["offset"] == v["offset"] and r["before"] == v["before"] and r["after"] == v["after"]
            for r, v in zip(reb, rev)), f"studio211/{name}: reverse != re-derived"
        assert all(len(w["before"]) == len(w["after"]) for w in zero)
        if name == "appfw":
            check_appfw_geometry(wins, zero, c, s)
        elif name == "uxc_en":
            assert len(wins) == 3 and wins[-1]["before"] == b"" \
                and wins[-1]["offset"] == 145660 and len(wins[-1]["after"]) == 812 \
                and sum(len(w["before"]) for w in wins
                        if w["before"] != w["after"]) == 62, \
                "uxc_en: expected 2 edits (62 B) + 812 B append @145,660"
            assert len(zero) == 2 and zero[0]["before"] == zero[0]["after"]
        elif name == "uxc_zh":
            assert len(wins) == 3 and wins[-1]["before"] == b"" \
                and wins[-1]["offset"] == 125912 and len(wins[-1]["after"]) == 728 \
                and sum(len(w["before"]) for w in wins
                        if w["before"] != w["after"]) == 62, \
                "uxc_zh: expected 2 edits (62 B) + 728 B append @125,912"
            assert len(zero) == 2 and zero[0]["before"] == zero[0]["after"]

        for direction, wl, bsha, asha, bsz, asz, fl in (
            ("install", wins, stock_sha, cand_sha, len(s), len(c), 0),
            ("rollback", rev, cand_sha, stock_sha, len(c), len(s), 0),
            ("zero-change", zero, stock_sha, stock_sha, len(s), len(s),
             A.FLAG_ZERO_CHANGE),
        ):
            if name == "appfw":
                sources = dict(APPFW_SOURCES)
                sources["derivation"] = APPFW_DERIVATION[direction]
            else:
                sources = {
                    "stock": "work/live/out/parts/nflasha15.bin (ext2 "
                              + meta["partition_path"] + ")",
                    "candidate": str(files[name]["candidate_path"]),
                    "derivation": "exact maximal diff runs (gap=0) "
                                  + ("+ append window" if direction != "zero-change"
                                     and len(c) != len(s) else ""),
                }
            doc = A.windows_to_json(
                wl, target=name, variant="studio211", direction=direction,
                before_sha=bsha, after_sha=asha, before_size=bsz, after_size=asz,
                flags=fl, stock_sha=stock_sha, candidate_sha=cand_sha,
                sources=sources,
            )
            errs = A.validate_windows_doc(doc)
            if errs:
                raise SystemExit(f"invalid windows studio211/{name}/{direction}: {errs}")
            fname = f"windows/studio211-{name}-{direction}.json"
            doc_text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
            (HERE / fname).write_text(doc_text, encoding="utf-8")
            if name == "appfw":
                ref = APPFW_REF_WINDOWS / f"studio211-appfw-{direction}.json"
                if not ref.is_file():
                    raise SystemExit(f"missing V4 appFw reference windows: {ref}")
                refdoc = json.loads(ref.read_text(encoding="utf-8"))
                if doc["windows"] != refdoc["windows"]:
                    raise SystemExit(
                        "V4 appFw windows derived here differ from "
                        f"round7/v4/appfw/windows/{ref.name}")
                if refdoc.get("sources") is not None:
                    doc["sources"] = refdoc.get("sources", doc["sources"])
            log.append(
                f"studio211 {name:7s} {direction:11s} windows={doc['window_count']:2d} "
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
                "install": f"windows/studio211-{name}-install.json",
                "rollback": f"windows/studio211-{name}-rollback.json",
                "zero-change": f"windows/studio211-{name}-zero-change.json",
            },
        }

    # V3 CP-live metadata for the Stage2 sequence / report (CP unchanged by R′)
    cp_info: dict = {}
    if V3_CPAPP.is_file():
        cp_info["path"] = str(V3_CPAPP)
        cp_info["size"] = V3_CPAPP.stat().st_size
        cp_info["sha256"] = hashlib.sha256(V3_CPAPP.read_bytes()).hexdigest()
        if cp_info["sha256"] != V3_CPAPP_SHA:
            raise SystemExit(f"V3 CP candidate sha mismatch: {cp_info['sha256']}")
    if V3_CP_MANIFEST.is_file():
        try:
            m = json.loads(V3_CP_MANIFEST.read_text(encoding="utf-8"))
            cp_info["candidate_manifest"] = str(V3_CP_MANIFEST)
            if isinstance(m.get("uxc"), dict):
                cp_info["v3_uxc_sha256"] = {
                    f["name"]: f.get("sha256") for f in m["uxc"].get("files", [])}
        except Exception as exc:  # noqa: BLE001
            cp_info["manifest_error"] = str(exc)
    cp_info["note"] = "CP is V3, unchanged by V4 (V4 writes AP only)"

    manifest = {
        "schema": "a7cr-s2-manifest/v1",
        "generated_utc": A.utcnow(),
        "round": "round7/v4/stage2 (V4 full combo port: appFw R′+S-A+_f menu 64/697 + _f UXC EN/ZH; "
                 "CP V3 unchanged; func_j untouched; /usr ro->rw->ro; studio211 only)",
        "note": "Stage2 AP write plan for round7 V4 full A7C2-combo-feature port (appFw "
                "26ca5183… = R′ f7a1f651… + S-A true switch + _f menu labels/values; "
                "64 coalesced windows / 697 B; UXC = `_f` EN 81887923… / ZH 37e982c8…, "
                "+31 labels; func_j NOT written and must remain stock). Studio 2.11 / "
                "studio211 ONLY; golden201 unsupported and absent. a7apwrite.so remounts "
                "/usr rw before target open and back to ro after; a7remountprobe.so probes "
                "without writing. Offline derived; no camera write performed by this script.",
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
        "variants": {"studio211": {"label": "studio211", "targets": targets_out}},
        "v3_cp_live": {"studio211": cp_info},
        "notes": [
            "ONLY Studio 2.11 / variant studio211 is supported. golden201 has no V4 appFw candidate and is intentionally not in this manifest.",
            "appFw stock sha 10eee311… -> V4 candidate sha 26ca5183… (= R′ f7a1f651… + S-A switch + menu _f labels/values). Size unchanged 99,960,744 B -> no new ext2 block.",
            "appFw windows: 105 raw diff runs / 527 B vs stock, coalesced deterministically to 64 windows / 697 B (stage2 MAX_WINDOWS=64; smallest-gap merge, tie lower index). install/rollback/zero-change use the same 64 offsets.",
            "UXC `_f` candidates (installed; replaces V3 func_j target set): EN 145,660 -> 146,472 B (sha 81887923…), +812 B tail, 2 edits/62 B; ZH 125,912 -> 126,640 B (sha 37e982c8…), +728 B tail, 2 edits/62 B. func_j files are NOT touched and remain stock (9609ba79… / 35f7f7ed…).",
            "ext2 block arithmetic (dump inodes, 1024 B blocks): EN inode 83666 maps 143 data blocks (12 direct + 131 indirect, i_blocks 288 = 143+1 indirect) and needs 144 for 146,472 B -> ftruncate() must ALLOCATE 1 new data block (expect i_blocks 290). ZH inode 83657 maps 123 data blocks and needs 124 for 126,640 B -> ALLOCATE 1 new data block (expect i_blocks 250). appFw unchanged (97,618 data blocks, i_blocks 196006).",
            "Request sizes: appFw install/rollback 2,546 B (128 + 64*16 + 697 + 697); zero-change 2,546 B (flags 1). UXC EN install 1,112 B (128 + 3*16 + 62 + 874) and ZH 1,028 B (128 + 3*16 + 62 + 790); zero-change EN/ZH 284 B (128 + 2*16 + 62 + 62). All < 65,517 B.",
            "CP stays V3 (round7/v3/live/out/studio211/cpapp-menu.bin 7e6b3763…); V4 modifies AP only. Install CP V3 first, then AP V4.",
            "Menu semantics: 屏幕校色 关(default value 1)=原厂直通 (AP helper sends temp=4/profile raw=15 -> display 0), 开(value 0)=apply current 色温/色调; 屏幕色温 7 档; 屏幕色调 15 档 (_f labels G+6..M+6; values 14..0 -> display 1..15). _f labels are installed by this plan; func_j stays stock.",
            "Risks: V4 never tested on camera; S-A non-speech screen-reader side effects (0x7d1=0), ui_type 0x3f4 vs 0xb81, old stored raw 15, R′ RELACOUNT inversion & stale SR children, no camera write performed here.",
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
    return {"manifest": manifest, "logs": log}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-write", action="store_true", help="derive + verify only")
    args = ap.parse_args(argv)

    out = derive_all()
    logs = out["logs"]
    if not args.no_write:
        (HERE / "stage2_manifest.json").write_text(
            json.dumps(out["manifest"], indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        text = "\n".join(logs)
        extra = [
            "",
            "V4 appFw: 64 coalesced windows / 697 B (105 raw diff runs / 527 B, "
            "smallest-gap merge, MAX_WINDOWS=64); changed 697 B",
            "V4 appFw zero-change: 64 windows / 697 B identity, changed 0, flags 1",
            "V4 appFw windows == round7/v4/appfw/windows/studio211-appfw-*.json: "
            "same offsets/bytes (independent re-derivation from stock + candidate)",
            "UXC `_f`: EN 3 windows (2 edits 62 B + append 812 B @145,660), "
            "ZH 3 windows (2 edits 62 B + append 728 B @125,912); "
            "zero-change 2 windows / 62 B each; func_j NOT written (stays stock)",
            "",
            "manifest: stage2_manifest.json",
        ]
        (HERE / "evidence" / "derive_stage2.txt").write_text(
            text + "\n" + "\n".join(extra) + "\n", encoding="utf-8")
    print("\n".join(logs))
    print("[derive] OK ->", HERE / "stage2_manifest.json", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
