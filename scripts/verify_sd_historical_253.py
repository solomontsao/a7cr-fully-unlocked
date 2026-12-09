"""Execute published historical/current 2.53 journal recovery in both directions.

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

SCHEMA = "a7cr-journal-compatibility-v253"
HISTORICAL = {
    "2.50": {"path": "research/sd-lut/2.51/fixtures/legacy-250-worker.elf", "elf": "f7f4bf44ede0dbd9e38d0f165f920ef44447469c99afb21d8bf7850047644ffc", "code": "e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595", "ap": "a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e", "address": 0x3e90310, "code_bytes": 21597},
    "2.51": {"path": "research/sd-lut/2.52/fixtures/legacy-251-worker.elf", "elf": "9aa637a5224c5278d2b76da6d46e53c93bde6bda056249044ec5d3656bc759bb", "code": "05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902", "ap": "69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b", "address": 0x3e96000, "code_bytes": 23644},
    "2.52": {"path": "research/sd-lut/2.53/fixtures/legacy-252-worker.elf", "elf": "7703cdb97dedf6f672018e97cbd38c1ea4f2c7830d1af10dd16aa80e71009cef", "code": "d51e166e26644167ba27bce1877a1f0f45a1d2a72ad6fe2889c72db489742485", "ap": "6594310363c5f5c9131075b713e1a5bf5e25943cfe0a7bbaefad3666c94ed93a", "address": 0x3e96000, "code_bytes": 25133},
}
JOURNAL = "/usr/share/app/.a7cr-sync2.journal"
IMAGE0 = "/usr/share/app/image_00_32_IPSX.uxc"
def case_specs(version):
    if version not in HISTORICAL:raise ValueError("Unsupported historical version")
    n=version.replace(".", "")
    return ((n+"_prepared_image_to_253",version,"2.53","image"),
            (n+"_committed_cleanup_to_253",version,"2.53","committed"),
            ("253_prepared_hardlink_to_"+n,"2.53",version,"link"),
            ("253_prepared_image_to_"+n,"2.53",version,"image"),
            ("253_committed_cleanup_to_"+n,"2.53",version,"committed"))


def legacy_binding(version, path=None):
    identity=HISTORICAL[version]
    path=ROOT/identity['path'] if path is None else Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest()!=identity['elf']:
        raise ValueError("Use the exact archived historical ELF, never a new compilation")
    entry,address,code,_=elf_code(path)
    assert entry==address==identity['address']
    assert len(code)==identity['code_bytes'] and hashlib.sha256(code).hexdigest()==identity['code']
    return path,code


def execute_case(spec, files, worker, *, version="2.52", free_blocks=59690):
    """One asserted interruption and one no-card recovery, with actual ARM64."""
    name, source_version, recovery_version, cut = spec
    assert spec in case_specs(version) and len(files) == 71
    legacy, _ = legacy_binding(version)
    workers = {version: legacy, "2.53": Path(worker)}
    assert elf_languages(workers[version]) == elf_languages(workers["2.53"])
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
    assert hardlinks, "Historical and current workers must retain hardlink backups"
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


def verify(fixtures, worker, output, version="2.52"):
    """Return and save the five-case report, using an already built 2.53 ELF."""
    output = Path(output)
    if output.exists():
        raise ValueError("Refusing to overwrite compatibility evidence")
    files, manifest, ap, ap_sha = read_fixture(fixtures)
    identity = HISTORICAL[version]
    assert ap_sha == identity["ap"], "Compatibility input must be the exact historical AP"
    _, historical = legacy_binding(version)
    address = identity["address"]
    assert ap[address:address + len(historical)] == historical
    published = json.loads((ROOT / "research/sd-lut/2.50/runtime-validation.json").read_text())["output_files"]
    actual = {p: {"bytes": len(f.data), "sha256": hashlib.sha256(f.data).hexdigest()} for p, f in files.items()}
    assert actual == published, "Use all 71 exact historical resources"
    entry, address, code, _ = elf_code(Path(worker))
    assert entry == address == 0x3e96000 and 0 < len(code) <= 0x8000
    rows = [execute_case(spec, files, worker, version=version) for spec in case_specs(version)]
    assert len(rows) == 5 and {r["case"] for r in rows} == {row[0] for row in case_specs(version)}
    report = {"schema": SCHEMA, "ok": True, "case_count": len(rows),
              "source_appFw_sha256": ap_sha,
              "worker_code_sha256": hashlib.sha256(code).hexdigest(),
              "legacy_version": version, "current_version": "2.53",
              "legacy_elf_sha256": identity["elf"],
              "legacy_code_sha256": identity["code"],
              "legacy_code_matches_published_AP": True, "legacy_recompiled": False,
              "input_files": actual, "cases": rows, "camera_io": False,
              "crc_acceleration": False, "hardware_acceptance": "pending",
              "limits": ["Actual worker instructions and exact resource bytes; Linux/Sony APIs are modeled.",
                         "PowerCut interrupts after a completed modeled syscall; flash torn writes, directory growth, UI and real boot timing are not modeled."]}
    output.mkdir(parents=True)
    (output / ("compatibility-"+version.replace(".", "")+"-253.json")).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", choices=sorted(HISTORICAL), default="2.52")
    options = parser.parse_args()
    result = verify(options.fixtures, options.worker, options.output, options.version)
    print(json.dumps({"ok": result["ok"], "case_count": result["case_count"],
                      "worker_code_sha256": result["worker_code_sha256"], "camera_io": False}))
