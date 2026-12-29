#!/usr/bin/env python3
"""test_driver_mock.py — end-to-end V4 stage2_driver.py tests against a mock camera.

The driver runs as a real subprocess (exact CLI a human would use) with
`--test-mock-root <dir>`; the in-process mock JIRITSU session (tests/mock_camera.py)
runs the same a7apwrite.c via the x86_64 host shim and emulates the dump-worker
ext2 readback + wbi.so drop on a cloned nflasha15 image.

Scenarios:
  S1  G1-AP zero-change drill: write --plan zero-change --wbi-drop -> verify
      --expect stock -> verdict PASS (stock_after_zero_change), all shas unchanged
  S2  Stage2 AP install: write --plan install --wbi-drop -> verify -> rollback
      --wbi-drop -> rollback-verify -> verdict ROLLED_BACK, stock restored
      (also asserts the intermediate per-target shas / R′ appFw 31 windows /
      UXC sizes)
  S3  before mismatch: corrupt one appFw byte inside an R′ window -> worker
      BEFORE_SHA, no write, driver exit 4, file untouched
  S4  worker pwrite failure -> worker auto-rollback -> file restored to stock,
      driver FAIL (exit 4) with the auto_rollback_ok check recorded
  S5  readback mismatch: image not synced after a successful worker write ->
      readback gate FAILs the write (exit 4, stop_reason=readback_mismatch)
  S6  leftovers: stale /tmp/jiritsu path refuses (exit 2); --cleanup-leftovers
      removes the allow-listed leftovers and the zero-change write proceeds
  S7  verify mismatch: corrupt one byte after install -> verify exits 4

No camera, no root, no USB.  Uses temp copies only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE2 = HERE.parent
WS = STAGE2.parents[4]
sys.path.insert(0, str(STAGE2))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import stage2_abi as A  # noqa: E402
import mock_camera as MC  # noqa: E402

DRIVER = STAGE2 / "stage2_driver.py"
NFLASHA15 = WS / "work" / "live" / "out" / "parts" / "nflasha15.bin"
def _appfw_stock_path() -> Path:
    want = "10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a"
    for cand in (Path("/tmp/appFw.211.so"), STAGE2 / "build" / "stock_cache" / "appfw.bin"):
        if cand.is_file() and hashlib.sha256(cand.read_bytes()).hexdigest() == want:
            return cand
    return Path("/tmp/appFw.211.so")


APPFW_STOCK = _appfw_stock_path()
STOCK_UXC_EN = STAGE2 / "stock" / "uxc_en.bin"
STOCK_UXC_ZH = STAGE2 / "stock" / "uxc_zh.bin"

SHAS = {
    "appfw_stock": A.TARGETS["appfw"]["stock_sha256"],
    "appfw_cand": A.TARGETS["appfw"]["candidate_sha256"],
    "uxc_en_stock": A.TARGETS["uxc_en"]["stock_sha256"],
    "uxc_en_cand": A.TARGETS["uxc_en"]["candidate_sha256"],
    "uxc_zh_stock": A.TARGETS["uxc_zh"]["stock_sha256"],
    "uxc_zh_cand": A.TARGETS["uxc_zh"]["candidate_sha256"],
}
FILES = {
    "appfw": "usr/lib/appFw.so",
    "uxc_en": "usr/share/app/string_english_f.uxc",
    "uxc_zh": "usr/share/app/string_simplifiedchinese_f.uxc",
}


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blk in iter(lambda: f.read(4 << 20), b""):
            h.update(blk)
    return h.hexdigest()


RO_MOUNTS_LINE = "/dev/nflasha15 /usr ext2 ro,nodiratime,noatime,sync 0 0"
RW_MOUNTS_LINE = "/dev/nflasha15 /usr ext2 rw,nodiratime,noatime,sync 0 0"


def make_mock_root(base: Path, *, appfw: Path | None = None) -> Path:
    root = base / "root"
    (root / "usr/lib").mkdir(parents=True, exist_ok=True)
    (root / "usr/share/app").mkdir(parents=True, exist_ok=True)
    (root / "tmp/jiritsu").mkdir(parents=True, exist_ok=True)
    (root / "proc").mkdir(parents=True, exist_ok=True)
    (root / "proc/mounts").write_text(RO_MOUNTS_LINE + "\n")
    src_af = appfw or APPFW_STOCK
    shutil.copyfile(src_af, root / FILES["appfw"])
    shutil.copyfile(STOCK_UXC_EN, root / FILES["uxc_en"])
    shutil.copyfile(STOCK_UXC_ZH, root / FILES["uxc_zh"])
    MC.rebuild_mock_image(NFLASHA15, root / "dev/cnflasha15")
    return root


def mounts_text(root: Path) -> str:
    return (root / "proc/mounts").read_text().strip()


def root_shas(root: Path) -> dict:
    return {t: sha_file(root / rel) for t, rel in FILES.items()}


def run_driver(args: list[str], *, env_extra: dict | None = None,
               timeout: float = 900.0) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.pop("S2_MOCK_OPTS", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, str(DRIVER), *args],
                          capture_output=True, text=True, env=env, timeout=timeout)


def main() -> int:
    checks: list[dict] = []
    t_start = time.time()

    def ck(name, cond, detail=""):
        # normalise random temp-dir paths so evidence/*.txt is deterministic
        detail = re.sub(r"/private/var/folders/[^\s]+|/var/folders/[^\s]+",
                        "<tmp>", str(detail))
        checks.append({"id": name, "ok": bool(cond), "detail": detail})
        print(("PASS  " if cond else "FAIL  ") + name
              + (("  :: " + detail) if detail else ""))
        return bool(cond)

    print("== stage2_driver mock-camera end-to-end tests ==", flush=True)
    ck("nflasha15 dump present", NFLASHA15.is_file(), str(NFLASHA15))
    ck("appFw stock copy present", APPFW_STOCK.is_file(), str(APPFW_STOCK))
    ck("mock camera module importable", hasattr(MC, "MockSession"))

    with tempfile.TemporaryDirectory(prefix="s2_mock_") as td:
        base = Path(td)

        # ==================================================================
        # S1: G1-AP zero-change drill
        # ==================================================================
        print("\n--- S1: G1-AP zero-change drill ---", flush=True)
        b1 = base / "s1"
        root1 = make_mock_root(b1)
        out1 = b1 / "out"
        p = run_driver(["write", "--plan", "zero-change", "--wbi-drop",
                        "--out", str(out1), "--test-mock-root", str(root1)])
        ck("S1 write zero-change exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else p.stderr[-300:])
        if p.returncode != 0:
            print(p.stdout[-1500:])
        ck("S1 root shas unchanged (stock)", root_shas(root1) == {
            "appfw": SHAS["appfw_stock"], "uxc_en": SHAS["uxc_en_stock"],
            "uxc_zh": SHAS["uxc_zh_stock"]}, root_shas(root1))
        w1 = json.loads((out1 / "s2-write.json").read_text())
        ck("S1 write step PASS, plan=zero-change",
           w1["status"] == "PASS" and w1["plan"] == "zero-change", w1["status"])
        ck("S1 all 3 worker results status 0 / zero_change=1",
           all(r["status"] == 0 and r["zero_change"] == 1
               for r in w1["results"].values()),
           {t: r["status"] for t, r in w1["results"].items()})
        ck("S1 worker result after_sha == stock for all 3",
           all(r["after_sha256"] == r["expected_after_sha256"]
               for r in w1["results"].values()))
        ck("S1 appFw zero-change 64 windows / 697 B, writes=64 readback=64/697",
           w1["results"]["appfw"]["window_count"] == 64
           and w1["results"]["appfw"]["writes"] == 64
           and w1["results"]["appfw"]["readback_windows_ok"] == 64
           and w1["results"]["appfw"]["readback_bytes"] == 697,
           (w1["results"]["appfw"]["window_count"],
            w1["results"]["appfw"]["writes"],
            w1["results"]["appfw"]["readback_bytes"]))
        ck("S1 readback candidate? -> stock expected, all_ok",
           w1.get("readback", {}).get("all_ok") is True
           and w1["readback"]["expected_state"] == "stock")
        ck("S1 wbi drop PASS", (json.loads((out1 / "s2-wbi-drop.json").read_text())
                                )["status"] == "PASS")
        rmr1 = w1.get("remount") or {}
        ck("S1 remount report OK for all 3 targets (rw+ro verified, errno 0)",
           set(rmr1) == {"appfw", "uxc_en", "uxc_zh"}
           and all(v.get("status") == A.RM_ST_OK and v.get("rw_verified") == 1
                   and v.get("ro_verified") == 1 and v.get("rw_errno") == 0
                   and v.get("ro_errno") == 0 for v in rmr1.values()),
           {t: (v.get("status"), v.get("rw_errno"), v.get("ro_errno"))
            for t, v in rmr1.items()})
        ck("S1 remount: initial ro; s2-remount-<target>.bin saved for all 3",
           all(v.get("initial_ro") == 1 for v in rmr1.values())
           and all((out1 / f"s2-remount-{t}.bin").is_file() for t in rmr1),
           sorted(rmr1))
        ck("S1 /proc/mounts back to ro after the 3-target zero-change write",
           mounts_text(root1) == RO_MOUNTS_LINE, mounts_text(root1))
        p = run_driver(["verify", "--expect", "stock", "--out", str(out1),
                        "--test-mock-root", str(root1)])
        ck("S1 verify exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        r1 = json.loads((out1 / "s2-result.json").read_text())
        ck("S1 verdict PASS / final_state stock_after_zero_change",
           r1["verdict"] == "PASS"
           and r1["final_state"] == "stock_after_zero_change",
           (r1["verdict"], r1["final_state"]))
        ck("S1 verify readback expected_state=stock, all_ok",
           json.loads((out1 / "s2-verify.json").read_text())["readback"]["all_ok"] is True)
        p = run_driver(["status", "--out", str(out1)])
        ck("S1 status exit 0", p.returncode == 0)

        # ==================================================================
        # S2: install -> verify -> rollback -> rollback-verify (full flow)
        # ==================================================================
        print("\n--- S2: install -> verify -> rollback -> rollback-verify ---", flush=True)
        b2 = base / "s2"
        root2 = make_mock_root(b2)
        out2 = b2 / "out"
        p = run_driver(["write", "--plan", "install", "--wbi-drop",
                        "--out", str(out2), "--test-mock-root", str(root2)])
        ck("S2 write install exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else p.stderr[-400:])
        if p.returncode != 0:
            print(p.stdout[-2000:])
        sh2 = root_shas(root2)
        ck("S2 root shas == candidates after write",
           sh2 == {"appfw": SHAS["appfw_cand"], "uxc_en": SHAS["uxc_en_cand"],
                   "uxc_zh": SHAS["uxc_zh_cand"]}, sh2)
        ck("S2 UXC sizes grew: 145,660->146,472 / 125,912->126,640 (V4 _f)",
           (root2 / FILES["uxc_en"]).stat().st_size == 146472
           and (root2 / FILES["uxc_zh"]).stat().st_size == 126640,
           ((root2 / FILES["uxc_en"]).stat().st_size,
            (root2 / FILES["uxc_zh"]).stat().st_size))
        w2 = json.loads((out2 / "s2-write.json").read_text())
        ck("S2 write PASS + readback candidate all_ok",
           w2["status"] == "PASS"
           and w2["readback"]["all_ok"] is True
           and w2["readback"]["expected_state"] == "candidate")
        ck("S2 uxc_en install: writes=3 readback_bytes=874 (62 edit + 812 append)",
           w2["results"]["uxc_en"]["writes"] == 3
           and w2["results"]["uxc_en"]["readback_bytes"] == 874,
           (w2["results"]["uxc_en"]["writes"],
            w2["results"]["uxc_en"]["readback_bytes"]))
        ck("S2 appfw install: 64 windows / 697 B, writes=64 readback=64/697",
           w2["results"]["appfw"]["window_count"] == 64
           and w2["results"]["appfw"]["writes"] == 64
           and w2["results"]["appfw"]["readback_windows_ok"] == 64
           and w2["results"]["appfw"]["readback_bytes"] == 697,
           (w2["results"]["appfw"]["window_count"],
            w2["results"]["appfw"]["writes"],
            w2["results"]["appfw"]["readback_bytes"]))
        ck("S2 appFw after_sha == V4 26ca5183… (R′ + S-A + menu)",
           w2["results"]["appfw"]["after_sha256"] == SHAS["appfw_cand"]
           and SHAS["appfw_cand"] ==
           "26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2",
           w2["results"]["appfw"]["after_sha256"])
        ck("S2 uxc_en readback i_blocks 290 (288+2 = 1 new block allocated)",
           w2["readback"]["targets"]["uxc_en"]["i_blocks_sectors"] == 290,
           w2["readback"]["targets"]["uxc_en"]["i_blocks_sectors"])
        ck("S2 uxc_zh readback i_blocks 250 (248+2 = 1 new block allocated)",
           w2["readback"]["targets"]["uxc_zh"]["i_blocks_sectors"] == 250,
           w2["readback"]["targets"]["uxc_zh"]["i_blocks_sectors"])
        rmr2 = w2.get("remount") or {}
        ck("S2 install remount reports OK for all 3 (grow windows written while rw)",
           set(rmr2) == {"appfw", "uxc_en", "uxc_zh"}
           and all(v.get("status") == A.RM_ST_OK and v.get("rw_verified") == 1
                   and v.get("ro_verified") == 1 for v in rmr2.values()),
           {t: (v.get("status"), v.get("rw_errno"), v.get("ro_errno"))
            for t, v in rmr2.items()})
        ck("S2 /proc/mounts back to ro after install",
           mounts_text(root2) == RO_MOUNTS_LINE, mounts_text(root2))

        p = run_driver(["verify", "--out", str(out2), "--test-mock-root", str(root2)])
        ck("S2 verify (expect candidate) exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        r2 = json.loads((out2 / "s2-result.json").read_text())
        ck("S2 verdict PASS / final_state candidate",
           r2["verdict"] == "PASS" and r2["final_state"] == "candidate",
           (r2["verdict"], r2["final_state"]))

        p = run_driver(["rollback", "--wbi-drop", "--out", str(out2),
                        "--test-mock-root", str(root2)])
        ck("S2 rollback exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        if p.returncode != 0:
            print(p.stdout[-2000:])
        sh2r = root_shas(root2)
        ck("S2 root shas == stock after rollback",
           sh2r == {"appfw": SHAS["appfw_stock"], "uxc_en": SHAS["uxc_en_stock"],
                    "uxc_zh": SHAS["uxc_zh_stock"]}, sh2r)
        ck("S2 UXC sizes back to 145,660 / 125,912",
           (root2 / FILES["uxc_en"]).stat().st_size == 145660
           and (root2 / FILES["uxc_zh"]).stat().st_size == 125912)
        rb2 = json.loads((out2 / "s2-rollback.json").read_text())
        ck("S2 rollback PASS + readback stock all_ok",
           rb2["status"] == "PASS" and rb2["readback"]["all_ok"] is True
           and rb2["readback"]["expected_state"] == "stock")
        ck("S2 rollback uxc_en writes=2 (truncate window not pwritten)",
           rb2["results"]["uxc_en"]["writes"] == 2,
           rb2["results"]["uxc_en"]["writes"])
        ck("S2 rollback readback i_blocks uxc_en back to 288",
           rb2["readback"]["targets"]["uxc_en"]["i_blocks_sectors"] == 288,
           rb2["readback"]["targets"]["uxc_en"]["i_blocks_sectors"])

        p = run_driver(["rollback-verify", "--out", str(out2),
                        "--test-mock-root", str(root2)])
        ck("S2 rollback-verify exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        r2b = json.loads((out2 / "s2-result.json").read_text())
        ck("S2 verdict ROLLED_BACK / final_state stock",
           r2b["verdict"] == "ROLLED_BACK" and r2b["final_state"] == "stock",
           (r2b["verdict"], r2b["final_state"]))
        ck("S2 step_status all PASS",
           r2b["step_status"] == {"write": "PASS", "wbi_drop": "PASS",
                                  "verify": "PASS", "rollback": "PASS",
                                  "rollback_wbi_drop": "PASS",
                                  "rollback_verify": "PASS"}, r2b["step_status"])

        # ==================================================================
        # S3: before mismatch -> refuse, no write
        # ==================================================================
        print("\n--- S3: before mismatch refuses write ---", flush=True)
        b3 = base / "s3"
        root3 = make_mock_root(b3)
        out3 = b3 / "out"
        af3 = root3 / FILES["appfw"]
        data = bytearray(af3.read_bytes())
        data[0x51E3878] ^= 0xFF  # inside an R′ window (page-0x36 count)
        af3.write_bytes(bytes(data))
        corrupted_sha = sha_file(af3)
        p = run_driver(["write", "--plan", "install", "--out", str(out3),
                        "--test-mock-root", str(root3)])
        ck("S3 write exits 4 (verification)", p.returncode == 4, p.returncode)
        w3 = json.loads((out3 / "s2-write.json").read_text())
        ck("S3 write FAIL stop_reason worker_result_not_ok",
           w3["status"] == "FAIL" and w3["stop_reason"] == "worker_result_not_ok",
           (w3["status"], w3["stop_reason"]))
        r3 = w3["results"]["appfw"]
        ck("S3 worker status 9 BEFORE_SHA, writes=0, rollback_status=0",
           r3["status"] == 9 and r3["writes"] == 0 and r3["rollback_status"] == 0,
           (r3["status_name"], r3["writes"], r3["rollback_status"]))
        ck("S3 file untouched (still corrupted sha, no pwrite)",
           sha_file(af3) == corrupted_sha)
        ck("S3 other targets not attempted after appfw failed",
           len(w3["results"]) == 1, sorted(w3["results"]))

        # ==================================================================
        # S4: worker pwrite failure -> auto rollback -> stock restored, FAIL
        # ==================================================================
        print("\n--- S4: worker pwrite failure -> auto rollback ---", flush=True)
        b4 = base / "s4"
        root4 = make_mock_root(b4)
        out4 = b4 / "out"
        p = run_driver(["write", "--plan", "install", "--out", str(out4),
                        "--test-mock-root", str(root4)],
                       env_extra={"S2_MOCK_OPTS": json.dumps(
                           {"host_faults": ["--fail-pwrite-at", "1"]})})
        ck("S4 write exits 4", p.returncode == 4, p.returncode)
        w4 = json.loads((out4 / "s2-write.json").read_text())
        r4 = w4["results"]["appfw"]
        ck("S4 worker status 12 PWRITE, rollback_status 0, after_sha == stock",
           r4["status"] == 12 and r4["rollback_status"] == 0
           and r4["after_sha256"] == SHAS["appfw_stock"],
           (r4["status_name"], r4["rollback_status"], r4["after_sha256"][:12]))
        ck("S4 root appFw restored to stock after worker auto-rollback",
           sha_file(root4 / FILES["appfw"]) == SHAS["appfw_stock"])
        ck("S4 driver recorded auto_rollback_ok check",
           any(c["id"] == "appfw_auto_rollback_ok" and c["ok"]
               for c in w4["checks"]))
        ck("S4 write FAIL, verdict FAIL",
           json.loads((out4 / "s2-result.json").read_text())["verdict"] == "FAIL")

        # ==================================================================
        # S5: readback mismatch (image not synced) -> write FAIL readback_mismatch
        # ==================================================================
        print("\n--- S5: readback mismatch gate ---", flush=True)
        b5 = base / "s5"
        root5 = make_mock_root(b5)
        out5 = b5 / "out"
        p = run_driver(["write", "--plan", "install", "--out", str(out5),
                        "--test-mock-root", str(root5)],
                       env_extra={"S2_MOCK_OPTS": json.dumps({"skip_sync": True})})
        ck("S5 write exits 4", p.returncode == 4, p.returncode)
        w5 = json.loads((out5 / "s2-write.json").read_text())
        ck("S5 stop_reason readback_mismatch",
           w5["stop_reason"] == "readback_mismatch", w5["stop_reason"])
        ck("S5 worker results were OK (status 0) but readback gate failed",
           all(r["status"] == 0 for r in w5["results"].values())
           and any(c["id"].startswith("readback_") and not c["ok"]
                   for c in w5["checks"]))
        ck("S5 root files are candidate (worker wrote) though readback image stale",
           sha_file(root5 / FILES["appfw"]) == SHAS["appfw_cand"])

        # ==================================================================
        # S6: leftovers refuse; --cleanup-leftovers then proceeds
        # ==================================================================
        print("\n--- S6: leftover refusal + cleanup ---", flush=True)
        b6 = base / "s6"
        root6 = make_mock_root(b6)
        (root6 / "tmp/jiritsu/a7cr.s2.result").write_bytes(b"stale-result")
        out6 = b6 / "out"
        p = run_driver(["write", "--plan", "zero-change", "--out", str(out6),
                        "--test-mock-root", str(root6)])
        ck("S6 stale leftover -> exit 2 preflight",
           p.returncode == 2, p.returncode)
        w6 = json.loads((out6 / "s2-write.json").read_text())
        ck("S6 stop_reason leftover_tmp_jiritsu",
           w6["stop_reason"] == "leftover_tmp_jiritsu", w6["stop_reason"])
        p = run_driver(["write", "--plan", "zero-change", "--out", str(out6),
                        "--cleanup-leftovers", "--force",
                        "--test-mock-root", str(root6)])
        ck("S6 --cleanup-leftovers allows zero-change write (exit 0)",
           p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        ck("S6 leftover file removed", not (root6 / "tmp/jiritsu/a7cr.s2.result").exists())
        ck("S6 root shas unchanged after zero-change",
           root_shas(root6) == {"appfw": SHAS["appfw_stock"],
                                "uxc_en": SHAS["uxc_en_stock"],
                                "uxc_zh": SHAS["uxc_zh_stock"]})

        # ==================================================================
        # S7: verify mismatch after install -> exit 4
        # ==================================================================
        print("\n--- S7: verify catches a post-write modification ---", flush=True)
        b7 = base / "s7"
        root7 = make_mock_root(b7)
        out7 = b7 / "out"
        p = run_driver(["write", "--plan", "install", "--wbi-drop",
                        "--out", str(out7), "--test-mock-root", str(root7)])
        ck("S7 install write exit 0", p.returncode == 0, p.returncode)
        af7 = root7 / FILES["appfw"]
        d = bytearray(af7.read_bytes())
        d[0x17B0800] ^= 0x01
        af7.write_bytes(bytes(d))
        # also patch the mock image so the readback sees the corrupted bytes
        MC.ext2_patch_file((root7 / "dev/cnflasha15").resolve(), "/lib/appFw.so",
                           bytes(d))
        p = run_driver(["verify", "--out", str(out7), "--test-mock-root", str(root7)])
        ck("S7 verify exits 4 on modified appFw", p.returncode == 4, p.returncode)
        v7 = json.loads((out7 / "s2-verify.json").read_text())
        ck("S7 verify FAIL readback_mismatch",
           v7["status"] == "FAIL" and v7["stop_reason"] == "readback_mismatch",
           (v7["status"], v7["stop_reason"]))

        # ==================================================================
        # S8: partial write failure -> automatic partial rollback recovery
        # ==================================================================
        print("\n--- S8: partial write failure -> partial rollback recovery ---", flush=True)
        b8 = base / "s8"
        root8 = make_mock_root(b8)
        out8 = b8 / "out"
        p = run_driver(["write", "--plan", "install", "--out", str(out8),
                        "--test-mock-root", str(root8)],
                       env_extra={"S2_MOCK_OPTS": json.dumps(
                           {"target_faults": {"1": ["--fail-pwrite-at", "1"]}})})
        ck("S8 write exits 4 (uxc_en pwrite failure after appfw success)",
           p.returncode == 4, p.returncode)
        sh8 = root_shas(root8)
        ck("S8 partial state: appfw==candidate, uxc_en/uxc_zh==stock",
           sh8["appfw"] == SHAS["appfw_cand"]
           and sh8["uxc_en"] == SHAS["uxc_en_stock"]
           and sh8["uxc_zh"] == SHAS["uxc_zh_stock"], sh8)
        w8 = json.loads((out8 / "s2-write.json").read_text())
        ck("S8 write results: appfw 0, uxc_en 12 with rollback 0, no uxc_zh result",
           w8["results"]["appfw"]["status"] == 0
           and w8["results"]["uxc_en"]["status"] == 12
           and w8["results"]["uxc_en"]["rollback_status"] == 0
           and "uxc_zh" not in w8["results"])
        p = run_driver(["rollback", "--wbi-drop", "--out", str(out8),
                        "--test-mock-root", str(root8)])
        ck("S8 partial rollback (auto targets) exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        if p.returncode != 0:
            print(p.stdout[-1200:])
        rb8 = json.loads((out8 / "s2-rollback.json").read_text())
        ck("S8 partial rollback auto-selected only appfw",
           rb8["targets"] == ["appfw"]
           and rb8.get("rollback_evidence", {}).get("auto_targets") == ["appfw"],
           rb8.get("targets"))
        ck("S8 partial rollback readback stock all_ok",
           rb8["status"] == "PASS" and rb8["readback"]["all_ok"] is True)
        ck("S8 all root shas == stock after recovery",
           root_shas(root8) == {"appfw": SHAS["appfw_stock"],
                                "uxc_en": SHAS["uxc_en_stock"],
                                "uxc_zh": SHAS["uxc_zh_stock"]})
        p = run_driver(["rollback-verify", "--out", str(out8),
                        "--test-mock-root", str(root8)])
        r8 = json.loads((out8 / "s2-result.json").read_text())
        ck("S8 rollback-verify step PASS on all 3 stock shas",
           json.loads((out8 / "s2-rollback-verify.json").read_text())["status"] == "PASS")
        ck("S8 verdict stays FAIL (write failed) but recovery.recovered_to_stock=true",
           r8["verdict"] == "FAIL"
           and r8["recovery"]["recovered_to_stock"] is True, r8["verdict"])

        # ==================================================================
        # S9: remount-probe subcommand (mock): PASS, writes no data byte
        # ==================================================================
        print("\n--- S9: remount-probe subcommand ---", flush=True)
        b9 = base / "s9"
        root9 = make_mock_root(b9)
        out9 = b9 / "probe-out"
        p = run_driver(["remount-probe", "--out", str(out9),
                        "--test-mock-root", str(root9)])
        ck("S9 remount-probe exit 0", p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:200] if p.stdout.strip() else p.stderr[-300:])
        if p.returncode != 0:
            print(p.stdout[-2000:])
        pr9 = json.loads((out9 / "s2-remount-probe.json").read_text())
        ck("S9 probe status/verdict PASS; report kind=probe status=OK",
           pr9["status"] == "PASS" and pr9["verdict"] == "PASS"
           and pr9["report"]["kind"] == A.RM_KIND_PROBE
           and pr9["report"]["status"] == A.RM_ST_OK,
           (pr9["status"], pr9["report"]["status_name"]))
        ck("S9 probe report: rw verified, O_RDWR open ok, ro verified, open EROFS",
           pr9["report"]["rw_verified"] == 1 and pr9["report"]["ro_verified"] == 1
           and pr9["report"]["open_rw_errno"] == 0
           and pr9["report"]["open_ro_errno"] == 30
           and mounts_text(root9) == RO_MOUNTS_LINE,
           (pr9["report"]["open_rw_errno"], pr9["report"]["open_ro_errno"],
            mounts_text(root9)))
        ck("S9 probe wrote no target byte (all 3 still stock)",
           root_shas(root9) == {"appfw": SHAS["appfw_stock"],
                                "uxc_en": SHAS["uxc_en_stock"],
                                "uxc_zh": SHAS["uxc_zh_stock"]})
        ck("S9 s2-remount-probe.bin saved + report sha recorded",
           (out9 / "s2-remount-probe.bin").is_file()
           and pr9["report_sha256"] == hashlib.sha256(
               (out9 / "s2-remount-probe.bin").read_bytes()).hexdigest(),
           pr9.get("report_sha256"))
        ck("S9 probe out dir has a probe worker sha record",
           pr9.get("probe_worker", {}).get("sha256")
           == hashlib.sha256((STAGE2 / "a7remountprobe.so").read_bytes()).hexdigest(),
           pr9.get("probe_worker", {}).get("sha256"))
        # the same root can then run the zero-change write in a fresh out dir
        out9w = b9 / "write-out"
        p = run_driver(["write", "--plan", "zero-change", "--out", str(out9w),
                        "--test-mock-root", str(root9)])
        ck("S9 zero-change write after probe succeeds (exit 0)",
           p.returncode == 0,
           p.stdout.strip().splitlines()[-1][:160] if p.stdout.strip() else "")
        ck("S9 result aggregate carries remount reports",
           len(json.loads((out9w / "s2-result.json").read_text())
               .get("remount", {}).get("write", {})) == 3)

        # ==================================================================
        # S10: remount rw failure -> stop before open, no write
        # ==================================================================
        print("\n--- S10: remount rw failure -> remount_rw_failed ---", flush=True)
        b10 = base / "s10"
        root10 = make_mock_root(b10)
        out10 = b10 / "out"
        p = run_driver(["write", "--plan", "install", "--out", str(out10),
                        "--test-mock-root", str(root10)],
                       env_extra={"S2_MOCK_OPTS": json.dumps(
                           {"host_faults": ["--fail-mount-at", "1"]})})
        ck("S10 write exits 4", p.returncode == 4, p.returncode)
        w10 = json.loads((out10 / "s2-write.json").read_text())
        ck("S10 stop_reason remount_rw_failed",
           w10["status"] == "FAIL" and w10["stop_reason"] == "remount_rw_failed",
           (w10["status"], w10["stop_reason"]))
        r10 = w10["results"]["appfw"]
        ck("S10 appfw status 22 REMOUNT_RW, errno 1 (EPERM), writes 0",
           r10["status"] == 22 and r10["status_name"] == "REMOUNT_RW"
           and r10["errno_value"] == 1 and r10["writes"] == 0,
           (r10["status_name"], r10["errno_value"], r10["writes"]))
        ck("S10 report saved: RW_FAILED rw_errno=1; file untouched; mounts ro",
           w10["remount"]["appfw"]["status"] == A.RM_ST_RW_FAILED
           and w10["remount"]["appfw"]["rw_errno"] == 1
           and (out10 / "s2-remount-appfw.bin").is_file()
           and root_shas(root10) == {"appfw": SHAS["appfw_stock"],
                                     "uxc_en": SHAS["uxc_en_stock"],
                                     "uxc_zh": SHAS["uxc_zh_stock"]}
           and mounts_text(root10) == RO_MOUNTS_LINE,
           w10["remount"]["appfw"]["status_name"])
        ck("S10 readback not reached (write failed before open)",
           w10.get("readback") in (None, {}))

        # ==================================================================
        # S11: ro restore failure after a successful write -> remount_ro_failed
        # ==================================================================
        print("\n--- S11: ro restore failure -> remount_ro_failed ---", flush=True)
        b11 = base / "s11"
        root11 = make_mock_root(b11)
        out11 = b11 / "out"
        p = run_driver(["write", "--plan", "install", "--out", str(out11),
                        "--test-mock-root", str(root11)],
                       env_extra={"S2_MOCK_OPTS": json.dumps(
                           {"host_faults": ["--fail-mount-at", "2"]})})
        ck("S11 write exits 4", p.returncode == 4, p.returncode)
        w11 = json.loads((out11 / "s2-write.json").read_text())
        ck("S11 stop_reason remount_ro_failed",
           w11["status"] == "FAIL" and w11["stop_reason"] == "remount_ro_failed",
           (w11["status"], w11["stop_reason"]))
        r11 = w11["results"]["appfw"]
        ck("S11 appfw status 23 REMOUNT_RO, errno 1, writes=64 (data written)",
           r11["status"] == 23 and r11["status_name"] == "REMOUNT_RO"
           and r11["errno_value"] == 1 and r11["writes"] == 64,
           (r11["status_name"], r11["errno_value"], r11["writes"]))
        ck("S11 report RO_FAILED ro_errno=1 ro_verified=0",
           w11["remount"]["appfw"]["status"] == A.RM_ST_RO_FAILED
           and w11["remount"]["appfw"]["ro_errno"] == 1
           and w11["remount"]["appfw"]["ro_verified"] == 0,
           w11["remount"]["appfw"]["status_name"])
        ck("S11 appFw == candidate (write finished), mock /proc/mounts left rw",
           sha_file(root11 / FILES["appfw"]) == SHAS["appfw_cand"]
           and mounts_text(root11) == RW_MOUNTS_LINE)
        ck("S11 no partial-rollback step was started by the driver (results only appfw)",
           "uxc_en" not in w11["results"])

        # ==================================================================
        # S12: remount-probe failure (EPERM) -> verdict FAIL, exit 4
        # ==================================================================
        print("\n--- S12: remount-probe failure (EPERM) ---", flush=True)
        b12 = base / "s12"
        root12 = make_mock_root(b12)
        out12 = b12 / "probe-out"
        p = run_driver(["remount-probe", "--out", str(out12),
                        "--test-mock-root", str(root12)],
                       env_extra={"S2_MOCK_OPTS": json.dumps(
                           {"probe_faults": ["--fail-mount-at", "1"]})})
        ck("S12 remount-probe exits 4 on EPERM", p.returncode == 4, p.returncode)
        pr12 = json.loads((out12 / "s2-remount-probe.json").read_text())
        ck("S12 probe status FAIL, stop_reason remount_probe_failed",
           pr12["status"] == "FAIL" and pr12["verdict"] == "FAIL"
           and pr12["stop_reason"] == "remount_probe_failed",
           (pr12["status"], pr12["stop_reason"]))
        ck("S12 report RW_FAILED rw_errno=1, mounts still ro, target untouched",
           pr12["report"]["status"] == A.RM_ST_RW_FAILED
           and pr12["report"]["rw_errno"] == 1
           and mounts_text(root12) == RO_MOUNTS_LINE
           and root_shas(root12)["appfw"] == SHAS["appfw_stock"])
        ck("S12 probe cleanup removed camera-side report/worker leftovers",
           not (root12 / "tmp/jiritsu/a7cr.s2.remount").exists()
           and not (root12 / "tmp/jiritsu/libJit.so").exists())

    passed = sum(1 for c in checks if c["ok"])
    print(f"\ntest_driver_mock: {passed}/{len(checks)} PASS; {time.time() - t_start:.1f}s")
    print("RESULT:", "PASS" if passed == len(checks) else "FAIL")
    outp = STAGE2 / "evidence" / "test_driver_mock.txt"
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text("\n".join(
        f"{'PASS' if c['ok'] else 'FAIL'}  {c['id']}"
        + (f"  :: {c['detail']}" if c["detail"] else "") for c in checks)
        + f"\n\ntest_driver_mock: {passed}/{len(checks)} PASS\n", encoding="utf-8")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
