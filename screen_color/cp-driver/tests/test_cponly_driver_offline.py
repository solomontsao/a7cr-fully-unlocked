#!/usr/bin/env python3
"""Offline CLI / preflight tests for cp_only_driver.py (no camera, no USB, no root).

Covers the check / windows / selftest subcommands, candidate & windows
rejection (including out-of-bounds and state-baked candidates), derive_windows
guards, A7G1W001 request round-trips, the CP-only candidate policy
(157 runs / 792 B; 10 coalesced windows / 1241 B; revert == stock) and the
non-root early refusals of write/verify.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CP = HERE.parent
WS = CP.parents[4]
sys.path.insert(0, str(CP))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import cp_only_driver as D  # noqa: E402

DRIVER = CP / "cp_only_driver.py"
STOCK = D.DEFAULT_STOCK
CAND = D.DEFAULT_CANDIDATE
WINDOWS = D.DEFAULT_WINDOWS
INDEX = D.DEFAULT_INDEX
MANIFEST = D.DEFAULT_MANIFEST
CAND_SHA = "7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7"
STOCK_SHA = "7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306"
OTHER_CAND = (WS / "work" / "screencolor-port" / "round4" / "fix" / "candidates"
              / "fix_demo" / "fix_demo.bin")


def run_cli(*args: str, timeout: int = 180):
    return subprocess.run([sys.executable, str(DRIVER), *args],
                          capture_output=True, text=True, timeout=timeout)


def tamper_candidate(mutate) -> bytes:
    b = bytearray(CAND.read_bytes())
    mutate(b)
    return bytes(b)


class CheckCli(unittest.TestCase):
    def test_01_check_candidate_pass(self):
        p = run_cli("check", "--candidate", str(CAND))
        self.assertEqual(p.returncode, 0, p.stdout[-2000:] + p.stderr[-500:])
        self.assertIn("check: PASS", p.stdout)
        self.assertIn("windows=10 bytes=1241", p.stdout)
        self.assertIn("diff_runs=157 diff_bytes=792", p.stdout)
        self.assertIn(CAND_SHA, p.stdout)

    def test_02_check_candidate_name_pass(self):
        p = run_cli("check", "--candidate-name", "live_cp_v3")
        self.assertEqual(p.returncode, 0, p.stdout[-1500:])
        self.assertIn("candidate=live_cp_v3", p.stdout)
        self.assertIn("windows=10 bytes=1241", p.stdout)

    def test_03_check_windows_pass(self):
        p = run_cli("check", "--windows", str(WINDOWS))
        self.assertEqual(p.returncode, 0, p.stdout[-1500:])
        self.assertIn("windows_valid", p.stdout)
        self.assertIn("windows_match_candidate_file", p.stdout)
        self.assertIn("windows_match_recomputed_coalescing", p.stdout)
        self.assertIn("check: PASS", p.stdout)

    def test_04_check_needs_candidate_or_windows(self):
        p = run_cli("check")
        self.assertEqual(p.returncode, 2, p.stdout[-800:])
        self.assertIn("candidate_or_windows_required", p.stdout)

    def test_05_check_rejects_other_cpapp(self):
        if not OTHER_CAND.is_file():
            self.skipTest("round4 fix_demo candidate absent")
        p = run_cli("check", "--candidate", str(OTHER_CAND))
        self.assertEqual(p.returncode, 2, p.stdout[-2000:])
        self.assertIn("candidate_config_invalid", p.stdout)
        self.assertNotIn("check: PASS", p.stdout)

    def test_06_check_rejects_stock(self):
        p = run_cli("check", "--candidate", str(STOCK))
        self.assertEqual(p.returncode, 2, p.stdout[-1200:])
        self.assertIn("candidate_config_invalid", p.stdout)

    def test_07_check_rejects_out_of_bounds_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "oob.bin"
            bad.write_bytes(tamper_candidate(lambda b: b.__setitem__(0x100, b[0x100] ^ 1)))
            p = run_cli("check", "--candidate", str(bad))
            self.assertEqual(p.returncode, 2, p.stdout[-1200:])
            self.assertIn("candidate_config_invalid", p.stdout)
            self.assertIn("outside ALLOWED_CHANGE_REGIONS: 0x100+1", p.stdout)
            self.assertNotIn("check: PASS", p.stdout)

    def test_08_check_rejects_state_baked_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "state.bin"
            bad.write_bytes(tamper_candidate(lambda b: b.__setitem__(0x4820, 1)))
            p = run_cli("check", "--candidate", str(bad))
            self.assertEqual(p.returncode, 2, p.stdout[-1200:])
            self.assertIn("candidate_config_invalid", p.stdout)
            self.assertIn("live_state file page 0x4800..0x4840 is not stock-zero", p.stdout)

    def test_09_check_rejects_tampered_windows(self):
        with tempfile.TemporaryDirectory() as td:
            w = json.loads(WINDOWS.read_text(encoding="utf-8"))
            w["windows"][0]["after_hex"] = "ff" * w["windows"][0]["length"]
            bad = Path(td) / "bad-windows.json"
            bad.write_text(json.dumps(w), encoding="utf-8")
            p = run_cli("check", "--windows", str(bad))
            self.assertEqual(p.returncode, 2, p.stdout[-1200:])
            self.assertIn("windows_invalid", p.stdout)

    def test_10_check_rejects_window_outside_allowed_region(self):
        with tempfile.TemporaryDirectory() as td:
            w = json.loads(WINDOWS.read_text(encoding="utf-8"))
            w["windows"][0]["offset"] = 0x100
            w["windows"][0]["offset_hex"] = "0x100"
            bad = Path(td) / "bad-windows.json"
            bad.write_text(json.dumps(w), encoding="utf-8")
            p = run_cli("check", "--windows", str(bad))
            self.assertEqual(p.returncode, 2, p.stdout[-1200:])
            self.assertIn("windows_invalid", p.stdout)

    def test_11_check_rejects_windows_with_wrong_candidate_sha(self):
        with tempfile.TemporaryDirectory() as td:
            w = json.loads(WINDOWS.read_text(encoding="utf-8"))
            w["candidate"]["sha256"] = "0" * 64
            bad = Path(td) / "bad-windows.json"
            bad.write_text(json.dumps(w), encoding="utf-8")
            p = run_cli("check", "--windows", str(bad), "--candidate", str(CAND))
            self.assertNotEqual(p.returncode, 0, p.stdout[-1200:])
            self.assertNotIn("check: PASS", p.stdout)

    def test_12_selftest_cli_passes(self):
        p = run_cli("selftest", timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout[-1500:] + p.stderr[-500:])
        self.assertIn("RESULT: PASS", p.stdout)
        self.assertRegex(p.stdout, r"selftest: (\d+)/\1 PASS")

    def test_13_windows_cli_matches_canonical(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "w.json"
            p = run_cli("windows", "--candidate", str(CAND), "--out", str(out), "--force")
            self.assertEqual(p.returncode, 0, p.stdout[-1000:] + p.stderr[-500:])
            got = json.loads(out.read_text(encoding="utf-8"))
            canon = json.loads(WINDOWS.read_text(encoding="utf-8"))
            self.assertEqual(got["windows"], canon["windows"])
            self.assertEqual(got["diff_runs"], canon["diff_runs"])
            self.assertEqual(got["window_count"], 10)
            self.assertEqual(got["window_bytes"], 1241)
            self.assertEqual(got["diff_run_count"], 157)
            self.assertEqual(got["diff_bytes"], 792)
            self.assertEqual(got["schema"], D.CPONLY_SCHEMA)

    def test_14_windows_cli_requires_candidate(self):
        p = run_cli("windows")
        self.assertEqual(p.returncode, 2, p.stdout[-800:])


class CandidatePolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = STOCK.read_bytes()
        cls.cand = CAND.read_bytes()
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.runs = D.diff_runs(cls.stock, cls.cand)

    def test_20_policy_ok(self):
        self.assertEqual(D.candidate_policy_problems(self.cand, self.stock, self.manifest), [])

    def test_21_revert_equals_stock(self):
        self.assertEqual(D.LIVE.patch_cp_live(self.cand, enabled=False), self.stock)

    def test_22_inspect_boot_cfg_neutral(self):
        info = D.LIVE.inspect_cp_live(self.cand)
        self.assertIsNotNone(info)
        self.assertEqual(info["flags"], 0xA1)
        self.assertEqual(tuple(info["gain_rgb_q7"]), (128, 128, 128))
        self.assertEqual(tuple(info["gamma_poly_q10"]), (0, 0, 0))
        self.assertEqual(tuple(info["matrix2_q8"]), (256, 0, 0, 0, 256, 0, 0, 0, 256))
        self.assertIs(info["through_en"], True)
        self.assertIs(info["mat2_en"], False)
        self.assertEqual(info["state"]["temp_idx"], 4)
        self.assertEqual(info["state"]["color_idx"], 7)
        self.assertEqual(info["state"]["display"], 8)
        self.assertEqual(info["state"]["profile_label_en"], "Firmware Default")
        self.assertEqual(info["state"]["profile_label_zh"], "固件默认")
        self.assertEqual(info["state"]["dirty"], 0)
        self.assertEqual(len(info["hooks"]), 7)

    def test_23_diff_counts_and_geometry(self):
        self.assertEqual(len(self.runs), 157)
        self.assertEqual(sum(l for _o, l in self.runs), 792)
        self.assertTrue(all(D.region_for(o, l) is not None for o, l in self.runs))
        mask = D.allowed_mask()
        allowed = {i for i, v in enumerate(mask) if v}
        changed = {i for i in range(len(self.stock)) if self.stock[i] != self.cand[i]}
        self.assertTrue(changed <= allowed)
        self.assertEqual(len(changed), 792)
        self.assertEqual(sum(mask), 1248)
        # state page is untouched and NOT allowed
        self.assertEqual(self.cand[0x4800:0x4840], bytes(64))
        self.assertIsNone(D.region_for(0x4800, 64))
        self.assertIsNone(D.region_for(0x4820, 1))

    def test_24_manifest_crosscheck(self):
        self.assertEqual(D.manifest_problems(self.manifest, self.stock, self.cand), [])
        self.assertEqual(D._manifest_changed_ranges(self.manifest), self.runs)
        self.assertEqual(self.manifest["changed_ranges_count"], 157)
        self.assertEqual(self.manifest["changed_bytes_total"], 792)
        self.assertEqual(len(self.manifest["checks"]), 30)
        self.assertTrue(all(v is True for v in self.manifest["checks"].values()))

    def test_25_policy_rejects_tampering(self):
        cases = {
            "stray 0x100": lambda b: b.__setitem__(0x100, b[0x100] ^ 1),
            "just past live_code 0xB278F4": lambda b: b.__setitem__(0xB278F4, b[0xB278F4] ^ 1),
            "state baked 0x4820": lambda b: b.__setitem__(0x4820, 1),
            "hook byte": lambda b: b.__setitem__(0x4516E2, b[0x4516E2] ^ 1),
            "mat2 hook byte": lambda b: b.__setitem__(0x4515A8, b[0x4515A8] ^ 1),
            "cave byte": lambda b: b.__setitem__(0xB273E0, b[0xB273E0] ^ 1),
            "live_code byte": lambda b: b.__setitem__(0xB274E0, b[0xB274E0] ^ 1),
        }
        for name, mutate in cases.items():
            with self.subTest(name=name):
                b = bytearray(self.cand)
                mutate(b)
                self.assertTrue(D.candidate_policy_problems(bytes(b), self.stock, self.manifest),
                                name)
        # stock itself is not a candidate
        self.assertTrue(D.candidate_policy_problems(self.stock, self.stock, self.manifest))
        # a candidate against a wrong stock also fails
        bad_stock = self.stock[:0x10] + b"\x00" + self.stock[0x11:]
        self.assertTrue(D.candidate_policy_problems(self.cand, bad_stock, self.manifest))

    def test_26_manifest_missing_is_a_problem(self):
        self.assertTrue(D.manifest_problems(None, self.stock, self.cand))
        self.assertTrue(D.manifest_problems({}, self.stock, self.cand))


class DeriveGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = STOCK.read_bytes()
        cls.cand = CAND.read_bytes()
        cls.wn = json.loads(WINDOWS.read_text(encoding="utf-8"))

    def test_30_derive_ok(self):
        wn = D.derive_windows(self.stock, self.cand, candidate_name="live_cp_v3")
        self.assertEqual(wn["window_count"], 10)
        self.assertEqual(wn["window_bytes"], 1241)
        self.assertEqual(wn["diff_run_count"], 157)
        self.assertEqual(wn["diff_bytes"], 792)
        self.assertEqual([(w["offset"], w["length"]) for w in wn["windows"]],
                         [(w["offset"], w["length"]) for w in self.wn["windows"]])
        self.assertEqual(wn["windows"], self.wn["windows"])
        self.assertEqual(wn["diff_runs"], self.wn["diff_runs"])

    def test_31_derive_rejects_stray_diff(self):
        bad = bytearray(self.cand)
        bad[0x100] ^= 1
        with self.assertRaises(ValueError) as cm:
            D.derive_windows(self.stock, bytes(bad))
        self.assertIn("outside ALLOWED_CHANGE_REGIONS", str(cm.exception))

    def test_32_derive_rejects_diff_just_past_live_code(self):
        bad = bytearray(self.cand)
        bad[0xB278F4] ^= 1
        with self.assertRaises(ValueError) as cm:
            D.derive_windows(self.stock, bytes(bad))
        self.assertIn("outside ALLOWED_CHANGE_REGIONS", str(cm.exception))

    def test_33_derive_rejects_state_baked(self):
        bad = bytearray(self.cand)
        bad[0x4820] = 1
        with self.assertRaises(ValueError):
            D.derive_windows(self.stock, bytes(bad))

    def test_34_derive_rejects_other_candidate(self):
        if not OTHER_CAND.is_file():
            self.skipTest("round4 fix_demo candidate absent")
        with self.assertRaises(ValueError):
            D.derive_windows(self.stock, OTHER_CAND.read_bytes())

    def test_35_derive_rejects_stock_identical(self):
        with self.assertRaises(ValueError):
            D.derive_windows(self.stock, self.stock)

    def test_36_derive_rejects_wrong_stock_sha(self):
        bad_stock = self.stock[:0x10] + b"\x01" + self.stock[0x11:]
        with self.assertRaises(ValueError):
            D.derive_windows(bad_stock, self.cand)

    def test_37_validate_rejects_bad_windows(self):
        wn = json.loads(WINDOWS.read_text(encoding="utf-8"))
        w1 = json.loads(json.dumps(wn))
        w1["all_zero_change"] = True
        self.assertTrue(D.validate_windows(w1))
        w2 = json.loads(json.dumps(wn))
        w2["window_count"] = 9
        self.assertTrue(D.validate_windows(w2))
        w3 = json.loads(json.dumps(wn))
        w3["windows"][0]["offset"] = 0x3000
        w3["windows"][0]["offset_hex"] = "0x3000"
        self.assertTrue(D.validate_windows(w3))
        w4 = json.loads(json.dumps(wn))
        w4["windows"][0]["after_hex"] = "ff" * w4["windows"][0]["length"]
        self.assertTrue(D.validate_windows(w4))
        w5 = json.loads(json.dumps(wn))
        w5["candidate"]["sha256"] = "0" * 64
        self.assertTrue(D.validate_windows(w5))
        w6 = json.loads(json.dumps(wn))
        w6["diff_runs"] = w6["diff_runs"][:-1]
        self.assertTrue(D.validate_windows(w6))
        w7 = json.loads(json.dumps(wn))
        w7["windows"][0]["length"] = 1025
        self.assertTrue(D.validate_windows(w7))

    def test_38_allowed_regions_exclude_everything_else(self):
        names = [r[0] for r in D.ALLOWED_CHANGE_REGIONS]
        self.assertEqual(names, ["hook_ipc_0xbc5ea", "hook_mat2_0x4515a8",
                                 "hook_gain1_0x4516e2", "hook_gain2_0xad975a",
                                 "hook_gain3_0xad9808", "hook_gain4_0xad9e60",
                                 "hook_tick_0xada6fa", "cave", "live_code"])
        self.assertIsNone(D.region_for(0x4800, 64))
        self.assertIsNone(D.region_for(0, 4))
        self.assertIsNone(D.region_for(0x100000, 16))
        self.assertEqual(D.region_for(0x4515A8, 4), "hook_mat2_0x4515a8")
        self.assertEqual(D.region_for(0xB273E0, 176), "cave")
        self.assertEqual(D.region_for(0xB274E0, 1024), "live_code")
        # live_code 1044 B needs 2 windows because G1_MAX_WINDOW_LEN == 1024
        self.assertEqual(D.G1_MAX_WINDOW_LEN, 1024)
        self.assertEqual(D.G1_MAX_WINDOWS, 32)
        self.assertEqual(D.G1_MAX_TOTAL_BYTES, 4096)


class RequestsAndResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wn = json.loads(WINDOWS.read_text(encoding="utf-8"))
        cls.req_bytes = 128 + 10 * 16 + 2 * 1241

    def test_40_apply_request(self):
        req = D.build_fix_request(self.wn, "apply")
        self.assertEqual(len(req), self.req_bytes)
        self.assertEqual(len(req), 2770)
        parsed = D.G1.parse_request(req)
        self.assertEqual(parsed["flags"], 0)
        self.assertEqual(parsed["mode"], 1)
        self.assertEqual(parsed["window_count"], 10)
        self.assertEqual(parsed["total"], 1241)
        self.assertEqual(parsed["expected_before"], bytes.fromhex(STOCK_SHA))
        self.assertEqual(parsed["expected_after"], bytes.fromhex(CAND_SHA))
        checks = D.check_fix_request(parsed, "apply", self.wn)
        self.assertTrue(all(ok for _c, ok, _d in checks),
                        [c for c, ok, _d in checks if not ok])

    def test_41_rollback_request_swaps_before_after(self):
        req = D.build_fix_request(self.wn, "rollback")
        parsed = D.G1.parse_request(req)
        self.assertEqual(parsed["expected_before"], bytes.fromhex(CAND_SHA))
        self.assertEqual(parsed["expected_after"], bytes.fromhex(STOCK_SHA))
        checks = D.check_fix_request(parsed, "rollback", self.wn)
        self.assertTrue(all(ok for _c, ok, _d in checks),
                        [c for c, ok, _d in checks if not ok])
        for w, x in zip(parsed["windows"], self.wn["windows"]):
            self.assertEqual(w["before"].hex(), x["after_hex"])
            self.assertEqual(w["after"].hex(), x["before_hex"])

    def test_42_request_window_bytes(self):
        parsed = D.G1.parse_request(D.build_fix_request(self.wn, "apply"))
        for w, x in zip(parsed["windows"], self.wn["windows"]):
            self.assertEqual(w["offset"], x["offset"])
            self.assertEqual(w["length"], x["length"])
            self.assertEqual(w["before"].hex(), x["before_hex"])
            self.assertEqual(w["after"].hex(), x["after_hex"])

    def test_43_readback_expectation(self):
        sha, wins, field = D.readback_expectation(self.wn, "candidate")
        self.assertEqual(sha, CAND_SHA)
        self.assertEqual(field, "after_hex")
        self.assertEqual(wins[0], (int(self.wn["windows"][0]["offset"]),
                                   bytes.fromhex(self.wn["windows"][0]["after_hex"])))
        sha, wins, field = D.readback_expectation(self.wn, "stock")
        self.assertEqual(sha, STOCK_SHA)
        self.assertEqual(field, "before_hex")

    def test_44_fake_result_roundtrip(self):
        fake = D.fake_result_blob(self.wn)
        res = D.G1.parse_g1_result(fake)
        self.assertIsNotNone(res)
        checks = D.check_fix_write_result(
            res, request_bytes=self.req_bytes,
            expected_before_sha=STOCK_SHA, expected_after_sha=CAND_SHA,
            window_count=10, window_bytes=1241)
        self.assertTrue(all(ok for _c, ok, _d in checks),
                        [c for c, ok, _d in checks if not ok])
        bad = D.fake_result_blob(self.wn, after_sha256=b"\x00" * 32)
        badres = D.G1.parse_g1_result(bad)
        self.assertFalse(all(
            ok for _c, ok, _d in D.check_fix_write_result(
                badres, request_bytes=self.req_bytes,
                expected_before_sha=STOCK_SHA, expected_after_sha=CAND_SHA,
                window_count=10, window_bytes=1241)))

    def test_45_schema_and_index(self):
        idx = json.loads(INDEX.read_text(encoding="utf-8"))
        self.assertEqual(idx["_meta"]["schema"], D.INDEX_SCHEMA)
        self.assertEqual(idx["_meta"]["stock"]["sha256"], STOCK_SHA)
        c = idx["live_cp_v3"]
        self.assertEqual(c["sha256"], CAND_SHA)
        self.assertEqual(c["diff_span_count"], 157)
        self.assertEqual(c["changed_bytes"], 792)
        self.assertEqual(c["window_count"], 10)
        self.assertEqual(c["window_bytes"], 1241)
        self.assertTrue(c["revert_equals_stock"])
        self.assertTrue(c["state_file_zero"])


class NonRootGuards(unittest.TestCase):
    def test_50_nonroot_write_refused_before_any_camera_io(self):
        if os.geteuid() == 0:
            self.skipTest("running as root; non-root guard cannot be exercised")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            p = run_cli("write", "--candidate", str(CAND), "--out", str(out))
            self.assertEqual(p.returncode, 2, p.stdout[-1200:])
            self.assertIn("euid_not_root", p.stdout)
            st = json.loads((out / "cponly-write.json").read_text(encoding="utf-8"))
            self.assertEqual(st["status"], "FAIL")
            self.assertEqual(st["stop_reason"], "euid_not_root")
            self.assertFalse((out / "cponly-request.bin").exists())
            self.assertFalse(any(st.get("camera_io") for _ in [0]))

    def test_51_nonroot_verify_refused(self):
        if os.geteuid() == 0:
            self.skipTest("running as root")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            out.mkdir()
            p = run_cli("verify", "--out", str(out))
            self.assertEqual(p.returncode, 2)
            self.assertIn("euid_not_root", p.stdout)
            self.assertFalse((out / "cponly-verify.json").exists())

    def test_52_verify_missing_out_dir_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p = run_cli("verify", "--out", str(Path(td) / "nope"))
            self.assertEqual(p.returncode, 2)
            self.assertIn("out_dir_missing", p.stdout)

    def test_53_rollback_missing_out_dir_refused(self):
        with tempfile.TemporaryDirectory() as td:
            p = run_cli("rollback", "--out", str(Path(td) / "nope"))
            self.assertEqual(p.returncode, 2)
            self.assertIn("out_dir_missing", p.stdout)


class DriverConstants(unittest.TestCase):
    def test_60_constants(self):
        self.assertEqual(D.EXPECTED_STOCK_SHA, STOCK_SHA)
        self.assertEqual(D.EXPECTED_CANDIDATE_SHA, CAND_SHA)
        self.assertEqual(D.EXPECTED_CANDIDATE_NAME, "live_cp_v3")
        self.assertEqual(D.EXPECTED_DIFF_RUN_COUNT, 157)
        self.assertEqual(D.EXPECTED_CHANGED_BYTES, 792)
        self.assertEqual(D.EXPECTED_WINDOW_COUNT, 10)
        self.assertEqual(D.EXPECTED_WINDOW_BYTES, 1241)
        self.assertEqual(D.CPONLY_FLAGS, 0)
        self.assertEqual(D.CPONLY_SCHEMA, "a7cr-cponly-windows/v1")
        self.assertEqual(D.STEP_SCHEMA, "a7cr-cponly-step/v1")
        self.assertEqual(D.RESULT_SCHEMA, "a7cr-cponly-result/v1")
        self.assertEqual(D.INDEX_SCHEMA, "a7cr-cponly-candidate-index/v1")

    def test_61_pins_and_paths(self):
        self.assertTrue(D.G1_WORKER_SHA.startswith("f5ef8fc7"))
        self.assertTrue(D.WBI_WORKER_SHA.startswith("e8b98ff5"))
        self.assertTrue(D.DUMP_WORKER_SHA.startswith("593c89e5"))
        self.assertEqual(D.G1_DRIVER_SHA_SNAPSHOT,
                         "ee7c0fca5e3f569ad7ca81a8d51db46b48d6b036fdb4222d782010cf72c9fc1d")
        self.assertEqual(D.CNAPLASHA8_SIZE, 67108864)
        self.assertEqual(D.CAVE_FILE, 0xB273E0)
        self.assertEqual(D.LIVE_CODE_FILE, 0xB274E0)
        self.assertEqual(D.LIVE_STATE_FILE, 0x4800)
        self.assertEqual(D.LIVE_STATE_VA, 0x10C800)


if __name__ == "__main__":
    unittest.main()
