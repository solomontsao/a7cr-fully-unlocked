"""Execute published 2.51/current 2.52 journal recovery in both directions.

The historical ELF is archived, never rebuilt. All Linux/Sony interfaces are
modeled in memory; real resource bytes and the historical AP are hash checked.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.runtime.emulate import Machine, PowerCut, elf_code, elf_languages
from tools.sd_lut.runtime.oracle import check_resources
from scripts.verify_sd_runtime_fixtures import read_fixture
sys.path.insert(0, str(ROOT / "tests"))
from test_sd_runtime import changed_bin

SCHEMA = "a7cr-251-252-journal-compatibility-v1"
LEGACY = ROOT / "research/sd-lut/2.52/fixtures/legacy-251-worker.elf"
LEGACY_ELF_SHA = "9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb"
LEGACY_CODE_SHA = "05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902"
BASE_AP_SHA = "69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b"
JOURNAL = "/usr/share/app/.a7cr-sync2.journal"
IMAGE0 = "/usr/share/app/image_00_32_IPSX.uxc"
CASES = (
    ("251_prepared_image_to_252", "2.51", "2.52", "image"),
    ("251_committed_cleanup_to_252", "2.51", "2.52", "committed"),
    ("252_prepared_hardlink_to_251", "2.52", "2.51", "link"),
    ("252_prepared_image_to_251", "2.52", "2.51", "image"),
    ("252_committed_cleanup_to_251", "2.52", "2.51", "committed"),
)
CASE_NAMES = frozenset(row[0] for row in CASES)


def legacy_binding(path=LEGACY):
    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != LEGACY_ELF_SHA:
        raise ValueError("Use the byte-pinned archived 2.51 ELF, never a new compilation")
    entry, address, code, _ = elf_code(path)
    assert entry == address == 0x3e96000
    assert len(code) == 23644 and hashlib.sha256(code).hexdigest() == LEGACY_CODE_SHA
    return code


def execute_case(spec, files, worker, *, legacy=LEGACY, free_blocks=59690):
    """One asserted interruption and one no-card recovery, with actual ARM64."""
    name, source_version, recovery_version, cut = spec
    assert spec in CASES and len(files) == 71
    legacy_binding(legacy)
    workers = {"2.51": Path(legacy), "2.52": Path(worker)}
    assert elf_languages(workers["2.51"]) == elf_languages(workers["2.52"])
    before = {p: f.data for p, f in files.items()}
    data = changed_bin(7)
    cut_events, hardlinks = [], []

    def interrupt(machine, event):
        if event["op"] == "after_link" and event["target"].endswith(".a7s2-back"):
            assert machine.files[event["path"]] is machine.files[event["target"]]
            hardlinks.append((event["path"], event["target"]))
        hit = (
            cut == "link" and event["op"] == "after_link" and event["target"].endswith(".a7s2-back")
            or cut == "image" and event["op"] == "after_rename" and event["target"] == IMAGE0
            or cut == "committed" and event["op"] == "after_unlink" and event["path"].endswith(".a7s2-back")
        )
        if hit:
            cut_events.append(dict(event))
            raise PowerCut()

    stopped = Machine(workers[source_version], None, files, data,
                      accelerate_crc=False, fault=interrupt, free_blocks=free_blocks)
    assert stopped.run().get("power_cut") and len(cut_events) == 1
    assert hardlinks, "Both published 2.51 and 2.52 must retain hardlink backups"
    journal = stopped.files[JOURNAL].data
    assert journal[:8] == b"A7CSYNC2" and struct.unpack_from("<I", journal, 24)[0] == int(cut == "committed")
    committed = {p: stopped.files[p].data for p in files}
    if cut == "committed":
        check_resources(before, committed, data)
    expected = committed if cut == "committed" else before
    resumed = Machine(workers[recovery_version], None, stopped.files, None,
                      accelerate_crc=False, sd_present=False)
    result = resumed.run()
    assert result["status"] == -130 and result["usr_flags"] == 0xc11
    assert {p: resumed.files[p].data for p in files} == expected
    assert not [p for p in resumed.files if p not in files and p.startswith(("/usr", "/cp"))]
    assert not resumed.sd_handles
    return {"name": name, "case": name, "ok": True, "source_version": source_version,
            "recovery_version": recovery_version, "cut": cut,
            "cut_fired_once": True, "cut_event": cut_events[0],
            "journal_state": int(cut == "committed"),
            "observed_hardlink_backups": len(hardlinks),
            "recovery_without_SD_or_BIN": True, "all_71_targets_byte_exact": True,
            "expected_state": "committed" if cut == "committed" else "previous",
            "no_transaction_sidecars_remain": True, "result": result}


def verify(fixtures, worker, output):
    """Return and save the five-case report, using an already built 2.52 ELF."""
    output = Path(output)
    if output.exists():
        raise ValueError("Refusing to overwrite compatibility evidence")
    files, manifest, ap, ap_sha = read_fixture(fixtures)
    assert ap_sha == BASE_AP_SHA, "Compatibility input must be the pinned 2.51 AP"
    historical = legacy_binding()
    assert ap[0x3e96000:0x3e96000 + len(historical)] == historical
    published = json.loads((ROOT / "research/sd-lut/2.50/runtime-validation.json").read_text())["output_files"]
    actual = {p: {"bytes": len(f.data), "sha256": hashlib.sha256(f.data).hexdigest()} for p, f in files.items()}
    assert actual == published, "Use all 71 exact published 2.51 resources"
    entry, address, code, _ = elf_code(Path(worker))
    assert entry == address == 0x3e96000 and 0 < len(code) <= 0x8000
    rows = [execute_case(spec, files, worker) for spec in CASES]
    assert len(rows) == 5 and {r["case"] for r in rows} == CASE_NAMES
    report = {"schema": SCHEMA, "ok": True, "case_count": len(rows),
              "source_appFw_sha256": ap_sha,
              "worker_code_sha256": hashlib.sha256(code).hexdigest(),
              "legacy_251_elf_sha256": LEGACY_ELF_SHA,
              "legacy_251_code_sha256": LEGACY_CODE_SHA,
              "legacy_code_matches_published_AP": True, "legacy_recompiled": False,
              "input_files": actual, "cases": rows, "camera_io": False,
              "crc_acceleration": False, "hardware_acceptance": "pending",
              "limits": ["Actual worker instructions and exact resource bytes; Linux/Sony APIs are modeled.",
                         "PowerCut interrupts after a completed modeled syscall; flash torn writes, directory growth, UI and real boot timing are not modeled."]}
    output.mkdir(parents=True)
    (output / "compatibility-251-252.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    result = verify(options.fixtures, options.worker, options.output)
    print(json.dumps({"ok": result["ok"], "case_count": result["case_count"],
                      "worker_code_sha256": result["worker_code_sha256"], "camera_io": False}))
