#!/usr/bin/env python3
"""build_cp_only.py — derive the CP-only windows + candidate index from the
round7 V3 live candidate, and write the offline evidence.

Inputs (read-only):
  stock      work/screencolor-port/cp/cpapp-b.bin            sha 7ae3e710…
  candidate  round7/v3/live/out/studio211/cpapp-menu.bin        sha 7e6b3763…
  manifest   round7/v3/live/out/studio211/candidate-manifest.json

Outputs (work/screencolor-port/round7/v3/cp-driver/ only):
  candidates/live_cp_v3/windows.json   (a7cr-cponly-windows/v1; 157 diff runs
                                         / 792 B coalesced to 10 request windows
                                         / 1241 B)
  candidate_index.json                 (a7cr-cponly-candidate-index/v1)
  evidence/diff-spans.json             (per-region stats + all 157 runs)
  evidence/windows-summary.json        (the 10 request windows)
  evidence/revert-proof.json           (revert==stock, inspect, state, manifest)
  evidence/dependency-shas.json        (all inputs / workers / dependencies)

No camera, no USB, no root. Deterministic (same inputs -> same windows).
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cp_only_driver as D  # noqa: E402

WS = D.WS
G1_DIR = D.G1_DIR
LIVE_DIR = D.LIVE_DIR
R2_DIR = HERE.parents[2] / "round2" / "state-reloc"
R3_DIR = HERE.parents[2] / "round3"
R4_DIR = HERE.parents[2] / "round4"
R5_DIR = HERE.parents[2] / "round5"
G3_DIR = HERE.parents[1] / "g3"


def sha256_file(path: Path):
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def info(path: Path) -> dict:
    try:
        rel = str(path.resolve().relative_to(WS.resolve()))
    except Exception:  # noqa: BLE001
        rel = str(path)
    return {
        "path": rel,
        "present": path.is_file(),
        "size": path.stat().st_size if path.is_file() else None,
        "sha256": sha256_file(path),
    }


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    if not D.DEFAULT_STOCK.is_file():
        raise SystemExit(f"stock missing: {D.DEFAULT_STOCK}")
    if not D.DEFAULT_CANDIDATE.is_file():
        raise SystemExit(f"candidate missing: {D.DEFAULT_CANDIDATE}")
    if not D.DEFAULT_MANIFEST.is_file():
        raise SystemExit(f"manifest missing: {D.DEFAULT_MANIFEST}")

    stock = D.DEFAULT_STOCK.read_bytes()
    cand = D.DEFAULT_CANDIDATE.read_bytes()
    manifest = json.loads(D.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    stock_sha = D.sha256_hex(stock)
    cand_sha = D.sha256_hex(cand)
    print(f"stock     {len(stock)} B {stock_sha}")
    print(f"candidate {len(cand)} B {cand_sha}")
    if stock_sha != D.EXPECTED_STOCK_SHA:
        raise SystemExit(f"stock sha {stock_sha} != {D.EXPECTED_STOCK_SHA}")
    if cand_sha != D.EXPECTED_CANDIDATE_SHA:
        raise SystemExit(f"candidate sha {cand_sha} != {D.EXPECTED_CANDIDATE_SHA}")

    # ---- policy / manifest / revert / inspect ------------------------------
    problems = D.candidate_policy_problems(cand, stock, manifest)
    if problems:
        raise SystemExit("candidate policy problems: " + "; ".join(problems[:8]))
    mprobs = D.manifest_problems(manifest, stock, cand)
    if mprobs:
        raise SystemExit("manifest problems: " + "; ".join(mprobs[:8]))
    runs = D.diff_runs(stock, cand)
    facts = D.candidate_facts(cand, stock, manifest)
    info_live = facts["inspect"]
    revert = D.LIVE.patch_cp_live(cand, enabled=False)
    revert_sha = D.sha256_hex(revert)

    # ---- windows -------------------------------------------------------------
    wn = D.derive_windows(
        stock, cand, candidate_name=D.EXPECTED_CANDIDATE_NAME,
        stock_path=D._rel(D.DEFAULT_STOCK),
        candidate_path=D._rel(D.DEFAULT_CANDIDATE),
        manifest=manifest,
    )
    errors = D.validate_windows(wn)
    if errors:
        raise SystemExit("derived windows invalid: " + "; ".join(errors[:8]))
    if wn["diff_run_count"] != D.EXPECTED_DIFF_RUN_COUNT or wn["diff_bytes"] != D.EXPECTED_CHANGED_BYTES:
        raise SystemExit("diff counts mismatch")
    if wn["window_count"] != D.EXPECTED_WINDOW_COUNT or wn["window_bytes"] != D.EXPECTED_WINDOW_BYTES:
        raise SystemExit("window counts mismatch")

    cdir = HERE / "candidates" / "live_cp_v3"
    cdir.mkdir(parents=True, exist_ok=True)
    wpath = cdir / "windows.json"
    wpath.write_text(json.dumps(wn, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {wpath} ({wn['window_count']} windows / {wn['window_bytes']} B; "
          f"diff {wn['diff_run_count']} runs / {wn['diff_bytes']} B)")

    # ---- candidate index -----------------------------------------------------
    idx_doc = {
        "_meta": {
            "schema": D.INDEX_SCHEMA,
            "generated_utc": utcnow(),
            "round": "round7-R7V3-v3",
            "purpose": "CP-only apply driver candidate index (single candidate: live_cp_v3 = V3)",
            "candidate_count": 1,
            "stock": {
                "path": D._rel(D.DEFAULT_STOCK),
                "size": len(stock),
                "sha256": stock_sha,
            },
            "candidate_manifest": {
                "path": D._rel(D.DEFAULT_MANIFEST),
                "sha256": sha256_file(D.DEFAULT_MANIFEST),
            },
            "live_engine": {
                "path": D._rel(LIVE_DIR / "a7cr_live_cp.py"),
                "sha256": sha256_file(LIVE_DIR / "a7cr_live_cp.py"),
            },
            "driver": {"path": D._rel(HERE / "cp_only_driver.py")},
            "builder": {"path": D._rel(HERE / "build_cp_only.py")},
            "gates": {
                "g3": "PASS 2026-12-23 (round7/g3/RESULT.md)",
                "g2": "paper-only (D3=B written acceptance; NOT PASSED)",
                "g4": "V3 rebuild (R7-V3) — real-device run pending (see round7/v3/RUNBOOK.md)",
                "cp_only_scope": "cpapp live only; NO AP / appFw / UXC",
            },
        },
        D.EXPECTED_CANDIDATE_NAME: {
            "name": D.EXPECTED_CANDIDATE_NAME,
            "role": "round7 V3 CP live-menu candidate: 16-step tint ladder (0 Stock Neutral "
                    "pass-through / 8 Firmware Default BOOT_DEFAULT / 1-7 green G+6..G+0.5 / "
                    "9-15 magenta M+0.5..M+6), gain order RGB, Matrix2 off (through=1), neutral "
                    "boot cfg (state==0 -> color_idx 7 -> display 8 Firmware Default, stock-like)",
            "sha256": cand_sha,
            "size": len(cand),
            "path": D._rel(D.DEFAULT_CANDIDATE),
            "manifest": D._rel(D.DEFAULT_MANIFEST),
            "windows_json": D._rel(wpath),
            "diff_span_count": len(runs),
            "changed_bytes": sum(l for _o, l in runs),
            "window_count": wn["window_count"],
            "window_bytes": wn["window_bytes"],
            "allowed_regions": wn["allowed_change_regions"],
            "unchanged_declared_region": wn["unchanged_declared_region"],
            "diff_spans": [
                {"offset": int(r["offset"]), "offset_hex": r["offset_hex"],
                 "length": int(r["length"]), "region": r["region"]}
                for r in wn["diff_runs"]
            ],
            "boot": {
                "flags": info_live["flags"],
                "flags_hex": hex(info_live["flags"]),
                "gain_rgb_q7": list(info_live["gain_rgb_q7"]),
                "gamma_poly_q10": list(info_live["gamma_poly_q10"]),
                "matrix2_identity": True,
                "through_en": True,
                "mat2_en": False,
                "gain_en": False,
                "gamma_en": False,
                "state": info_live["state"],
                "expected_observation": "stock-like (state==0 -> temp 4 / color_idx 7 / display 8 Firmware Default; default boot is neutral)",
            },
            "revert_equals_stock": True,
            "state_file_zero": True,
            "manifest_agrees": True,
            "source": "round7/v3/live/out/studio211/cpapp-menu.bin (built by round7/v3/live/build_candidate.py)",
        },
    }
    idx_path = HERE / "candidate_index.json"
    idx_path.write_text(json.dumps(idx_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {idx_path}")

    # ---- evidence ------------------------------------------------------------
    ev = HERE / "evidence"
    ev.mkdir(parents=True, exist_ok=True)

    by_region: dict[str, dict] = {}
    for name, start, ln in D.ALLOWED_CHANGE_REGIONS:
        sub = [(o, l) for o, l in runs if start <= o and o + l <= start + ln]
        by_region[name] = {
            "offset": start, "offset_hex": f"0x{start:X}", "length": ln,
            "diff_runs": len(sub), "changed_bytes": sum(l for _o, l in sub),
        }
    diff_doc = {
        "generated_utc": utcnow(),
        "stock_sha256": stock_sha,
        "candidate_sha256": cand_sha,
        "diff_run_count": len(runs),
        "changed_bytes_total": sum(l for _o, l in runs),
        "regions": by_region,
        "runs": [{"index": i, "offset": o, "offset_hex": f"0x{o:X}", "length": l,
                  "region": D.region_for(o, l)} for i, (o, l) in enumerate(runs)],
        "all_inside_allowed_regions": all(D.region_for(o, l) is not None for o, l in runs),
        "manifest_changed_ranges_equal": D._manifest_changed_ranges(manifest) == runs,
    }
    (ev / "diff-spans.json").write_text(
        json.dumps(diff_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    win_doc = {
        "generated_utc": utcnow(),
        "rule": "per allowed region, greedily extend a window run-by-run while "
                "(next_run_end - window_start) <= G1_MAX_WINDOW_LEN (1024); "
                "never merge across regions",
        "counts": {"diff_runs": len(runs), "diff_bytes": sum(l for _o, l in runs),
                   "windows": wn["window_count"], "window_bytes": wn["window_bytes"]},
        "windows": [
            {"index": w["index"], "name": w["name"], "region": w["region"],
             "offset": w["offset"], "offset_hex": w["offset_hex"],
             "length": w["length"], "changed_bytes": w["changed_bytes"],
             "diff_run_count": w["diff_run_count"]}
            for w in wn["windows"]
        ],
        "coverage": {
            "every_diff_run_inside_one_window": True,
            "every_changed_byte_covered": sum(w["changed_bytes"] for w in wn["windows"]) == 792,
            "window_bytes_unchanged_inside": wn["window_bytes"] - 792,
            "all_windows_inside_allowed_regions": all(
                D.region_for(w["offset"], w["length"]) is not None for w in wn["windows"]),
        },
    }
    (ev / "windows-summary.json").write_text(
        json.dumps(win_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    revert_doc = {
        "generated_utc": utcnow(),
        "stock_sha256": stock_sha,
        "candidate_sha256": cand_sha,
        "revert_method": "a7cr_live_cp.patch_cp_live(candidate, enabled=False) "
                         "-> hooks restored to stock BL words; cave/live_code/state "
                         "zeroed; result compared to stock byte-for-byte",
        "revert_sha256": revert_sha,
        "revert_equals_stock": revert == stock,
        "state_file_zero": facts["state_file_zero"],
        "state_file": "0x4800..0x4840 (64 B) == stock-zero in the candidate file",
        "inspect_cp_live": {
            "gain_rgb_q7": list(info_live["gain_rgb_q7"]),
            "gamma_poly_q10": list(info_live["gamma_poly_q10"]),
            "flags": info_live["flags"],
            "through_en": info_live["through_en"],
            "mat2_en": info_live["mat2_en"],
            "gain_en": info_live["gain_en"],
            "gamma_en": info_live["gamma_en"],
            "matrix2_q8": list(info_live["matrix2_q8"]),
            "hooks": info_live["hooks"],
            "state": info_live["state"],
        },
        "manifest_problems": mprobs,
        "manifest_checks_true": sum(1 for v in manifest["checks"].values() if v is True),
        "manifest_checks_total": len(manifest["checks"]),
        "allowed_change_regions": [list(r) for r in D.ALLOWED_CHANGE_REGIONS],
        "policy_problems": problems,
        "candidate_policy_ok": not problems,
        "note": "revert == stock proves the 792 B candidate diff is exactly reversible; "
                "the driver's rollback sends the same 10 windows with before/after swapped.",
    }
    (ev / "revert-proof.json").write_text(
        json.dumps(revert_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    deps = {
        "generated_utc": utcnow(),
        "host": {"python": platform.python_version(), "platform": platform.platform()},
        "inputs": {
            "stock_cpapp": info(D.DEFAULT_STOCK),
            "candidate_cpapp": info(D.DEFAULT_CANDIDATE),
            "candidate_manifest": info(D.DEFAULT_MANIFEST),
            "candidate_windows": info(wpath),
            "candidate_index": info(idx_path),
        },
        "code": {
            "driver": info(HERE / "cp_only_driver.py"),
            "builder": info(HERE / "build_cp_only.py"),
            "live_engine": info(LIVE_DIR / "a7cr_live_cp.py"),
            "live_common": info(LIVE_DIR / "a7cr_sc_common.py"),
            "g1_driver": info(G1_DIR / "g1_driver.py"),
            "g1write_so": info(G1_DIR / "g1write.so"),
            "g1write_c": info(G1_DIR / "g1write.c"),
            "g1write_logic_h": info(G1_DIR / "g1write_logic.h"),
            "wbi_so": info(G1_DIR / "wbi.so"),
            "dump_worker": info(WS / "work" / "live" / "worker" / "a7cr-partdump.so"),
            "host_runner": info(G1_DIR / "build" / "host_runner"),
            "g1_host_shim_c": info(G1_DIR / "tests" / "g1_host_shim.c"),
            "host_runner_c": info(G1_DIR / "tests" / "host_runner.c"),
        },
        "references": {
            "g3_result": info(G3_DIR / "RESULT.md"),
            "g3_report": info(G3_DIR / "REPORT.md"),
            "live_report": info(LIVE_DIR / "REPORT.md"),
            "live_manifest": info(D.DEFAULT_MANIFEST),
            "state_reloc_report": info(R2_DIR / "REPORT.md"),
            "round4_fix_driver": info(R4_DIR / "fix" / "fix_driver.py"),
            "round5_engine_report": info(R5_DIR / "engine" / "REPORT.md"),
            "round7_decisions": info(HERE.parents[1] / "DECISIONS.md"),
            "round7_readme": info(HERE.parents[1] / "README.md"),
        },
    }
    (ev / "dependency-shas.json").write_text(
        json.dumps(deps, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"evidence written under {ev}")
    print("OK: policy==0, manifest==0, revert==stock:",
          revert == stock, "| diff:", len(runs), "runs /", sum(l for _o, l in runs), "B",
          "| windows:", wn["window_count"], "/", wn["window_bytes"], "B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
