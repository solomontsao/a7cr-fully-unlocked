"""Offline cross-check of the 2.60 example kit and the HTML file checker.

Run from the repository root with Python 3.12 and Node 22+ on PATH.
    python -I -B -S docs/validation/sd260-runtime/check_desktop_r2.py

The page runs under a simulated DOM and
canvas in Node. No window, device, network, or output files are needed.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import struct
import subprocess
import sys
from functools import cache
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.dont_write_bytecode = True
if not __debug__:
    raise RuntimeError("Run without -O to keep checks enabled.")

PAGE = "A7CR-2.60-check.html"
SAMPLE = "A7CR6.BIN"
RESET = "six-reset-r2.BIN"
PROJECT = "six-slot-r2.a7crproject"
KIT = "A7CR-2.60-offline-kit"
EXPECTED = {
    SAMPLE: "c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3",
    RESET: "30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e",
    PROJECT: "78867557a8b62797f0bb206bef1c254072d4e722bcf29c4e2f177cc413a3ec8a",
}
MODES = {(False, False): "reset", (False, True): "residual-only",
         (True, False): "native-only", (True, True): "native+residual"}
CAPTIONS = {"reset": "复位", "residual-only": "仅残差",
            "native-only": "仅原生配方", "native+residual": "原生配方 + 残差"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_kit(repo, expected_digest):
    folder = repo / "docs/examples/sd260"
    archive = folder / f"{KIT}.zip"
    digest = sha(archive.read_bytes())
    if expected_digest:
        assert digest == expected_digest, (digest, expected_digest)
    names = {PAGE, SAMPLE, RESET, PROJECT, "README.md", "isp_observation.py"}
    with ZipFile(archive) as z:
        assert z.testzip() is None
        entries = sorted(f"{KIT}/{n}" for n in names | {"SHA256SUMS.txt"})
        assert sorted(z.namelist()) == entries
        manifest = z.read(f"{KIT}/SHA256SUMS.txt").decode().splitlines()
        assert len(manifest) == len(names)
        files = {}
        for line in manifest:
            file_hash, name = line.split()
            assert name in names and name not in files, name
            data = z.read(f"{KIT}/{name}")
            source = repo / "docs/tools" / name if name == PAGE else folder / name
            if name == "isp_observation.py":
                source = repo / "tools/native_recipe" / name
            assert data == source.read_bytes() and sha(data) == file_hash, name
            if name in EXPECTED:
                assert file_hash == EXPECTED[name], name
            files[name] = data
        assert set(files) == names
    return digest, files


def make_cases(repo, files):
    from bin_studio.native import read_native_file
    from bin_studio.project import Project
    from tools.sd_lut.native_bin import NativeBIN, build

    sample, reset = files[SAMPLE], files[RESET]
    p = Project._from_project_bytes(files[PROJECT])
    assert p.to_bin() == sample
    recipe = read_native_file(repo / "docs/examples/recipe-v8-r2.json")
    assert all(s["native_recipe"] == recipe["recipe"] for s in p.slots)
    assert [sum(map(bool, s["table"])) for s in p.slots] == [980, 750, 1200, 1181, 1197, 1195]

    zero = copy.deepcopy(p)
    for i in range(6):
        zero.set_strength(i, 0)
    assert zero.to_bin() == reset
    with patch("bin_studio.project._write_checked") as save:
        zero.save("memory-only.a7crproject")
        reloaded = Project._from_project_bytes(save.call_args.args[1])
    assert reloaded.to_bin() == reset
    assert all(s["base_native_recipe"] and not s["native_recipe"] for s in reloaded.slots)
    for i in range(6):
        reloaded.set_strength(i, 1)
    assert reloaded.to_bin() == sample
    reset_bin = Project._from_bytes(reset, RESET)
    assert all(s["strength"] == 1.0 and not s["base_native_recipe"] for s in reset_bin.slots)
    assert reset_bin.to_bin() == reset

    old = Project.new_default()
    bad = {"v6": old.to_bin(6), "v7": old.to_bin(7), "v8r1": old.to_bin(8),
           "empty": b"", "truncated": sample[:-1], "oversized": sample + b"\0",
           "project": files[PROJECT]}
    assert old.format_version == 7
    migrated = Project._from_bytes(bad["v8r1"], SAMPLE)
    migrated.migrate_native_contract()
    good = {"original": (sample, 63), "reset": (reset, 0), "migrated": (migrated.to_bin(), 0)}
    r3 = copy.deepcopy(p)
    r3.migrate_native_contract(profile21=True)
    bad["v8r3"] = r3.to_bin()
    for i in range(6):
        r3.set_strength(i, 0)
    bad["v8r3zero"] = r3.to_bin()
    p.set_strength(0, 0)
    p.clear_native_recipe(1)
    p.apply_native_recipe(2, **recipe)
    good["mixed"] = (p.to_bin(), 60)
    for i in range(6):
        p.clear_native_recipe(i)
    good["cleared"] = (p.to_bin(), 0)
    p.apply_native_recipe(5, **read_native_file(repo / "docs/examples/recipe-v8-r3.json"))
    bad["re-authored-r3"] = p.to_bin()

    doc = NativeBIN.parse(sample)
    for mask in range(64):
        active = [r if mask & (1 << i) else None for i, r in enumerate(doc.native_recipes)]
        good[f"mask{mask}"] = (build(doc.legacy.raw, active, native_contract=2), mask)
    return good, bad


@cache
def rgba_hash(raw, small):
    width, height, stride = (58, 30, 64) if small else (70, 35, 80)
    words = struct.unpack(f"<{height*stride}H", raw)
    pixels = bytes(17 * ((words[y * stride + x] >> shift) & 15)
                   for y in range(height) for x in range(width) for shift in (12, 8, 4, 0))
    return sha(pixels)


def verify_case(name, data, mask, page):
    from scripts.check_sd_260 import inspect_bin
    from tools.sd_lut.a7cr6 import VIEW_KEYS
    from tools.sd_lut.native_bin import NativeBIN

    info = inspect_bin(data)
    assert (info["format_version"], info["native_contract"]) == (8, 2), name
    assert info["parameter21_custom"] is False, name
    assert info["parameter21_scope"] == "authored_file", name
    assert info["runtime_profile21_verified"] is None, name
    assert info["native_recipe_slots"] == [i + 1 for i in range(6) if mask & (1 << i)], name
    assert info["active_mask"] == mask and info["all_native"] == (mask == 63), name
    assert info["full_reset"] == (name == "reset"), name
    assert not page["error"] and page["hash"] == info["sha256"] == sha(data), name
    assert page["summary"] == f"v8 revision 2  ·  {mask.bit_count()} / 6 槽含原生配方", name
    assets = NativeBIN.parse(data).legacy.to_slots()
    expected_modes = []
    for i, (row, s, displayed) in enumerate(zip(info["slots"], assets, page["rows"], strict=True)):
        native = bool(mask & (1 << i))
        count = sum(map(bool, s["table"]))
        mode = MODES[native, bool(count)]
        expected_modes.append(mode)
        pixels = [rgba_hash(s[key], view >= 2) for view, key in enumerate(VIEW_KEYS)]
        assert row["mode"] == mode and row["native"] == native, (name, i)
        assert row["nonzero_residual"] == bool(count), (name, i)
        assert displayed == [row["code"], row["name"], CAPTIONS[mode], f"{count:,}", pixels], (name, i)
    assert len(expected_modes) == 6
    residual, reset = expected_modes.count("residual-only"), expected_modes.count("reset")
    assert page["modes"] == f"仅残差 {residual} 槽　复位 {reset} 槽　标签图 24 / 24", name
    return expected_modes


DOM = r"""
"use strict";
const fs = require("node:fs");
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
class Element {
  constructor() {
    this.textContent = "";
    this.children = [];
    this.classList = {add() {}, remove() {}};
  }
  append(node) {this.children.push(node);}
  setAttribute(key, value) {this[key] = value;}
  replaceChildren() {this.children = [];}
  getContext() {
    return {
      createImageData: (w,h) => ({data:new Uint8ClampedArray(w*h*4)}),
      putImageData: image => {
        this.pixels = createHash("sha256").update(image.data).digest("hex");
      }
    };
  }
}
const nodes = {};
const document = {createElement: () => new Element(), getElementById: k => nodes[k] ??= new Element()};
const window = {addEventListener() {}};
"""

RUN = r"""
(async () => {
  const files = JSON.parse(fs.readFileSync(0, "utf8"));
  function file(name) {
    const bytes = new Uint8Array(Buffer.from(files[name], "base64"));
    return {name, size: bytes.length, arrayBuffer: async () => bytes.buffer};
  }
  const report = {};
  for (const name of Object.keys(files)) {
    await loadFile([file(name)]);
    const rows = el("rows").children;
    const error = el("status").textContent;
    assert.equal(el("panel").hidden, Boolean(error));
    assert.equal(el("guide").hidden, !error);
    assert.equal(rows.length, error ? 0 : 6);
    if (error) assert.equal(el("hash").textContent, "");
    report[name] = {
      summary: el("summary").textContent, modes: el("modes").textContent,
      hash: el("hash").textContent, error,
      rows: rows.map(({children: cells}) => [
        cells[1].children[0].textContent, cells[1].children[1].textContent,
        cells[2].children[0].textContent, cells[3].textContent,
        cells.slice(4).map(c => c.children[0].pixels)
      ])
    };
  }
  await Promise.all([loadFile([file("original")]), loadFile([file("reset")])]);
  assert.equal(el("hash").textContent, report.reset.hash);
  await Promise.all([loadFile([file("original")]), loadFile([file("v8r3")])]);
  assert.equal(el("hash").textContent, "");
  assert(el("panel").hidden);
  await loadFile([file("original"), file("reset")]);
  assert.match(el("status").textContent, /每次/);
  reset();
  assert.equal(el("rows").children.length, 0);
  assert.equal(el("status").textContent, "");
  assert(el("panel").hidden);
  console.log(JSON.stringify({node: process.version, report}));
})().catch(error => {console.error(error); process.exitCode = 1;});
"""


def run_page(node, html, cases):
    assert html.count("<script>") == html.count("</script>") == 1
    script = DOM + html.split("<script>")[1].split("</script>")[0] + RUN
    payload = {name: base64.b64encode(data).decode() for name, data in cases.items()}
    result = subprocess.run([node, "-e", script], input=json.dumps(payload), encoding="utf-8",
                            capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr)
    checked = json.loads(result.stdout)
    assert set(checked["report"]) == set(cases)
    return checked["node"], checked["report"]


def verify_cli(repo):
    for name, valid in ((SAMPLE, "--require-all-native"), (RESET, "--require-full-reset")):
        for flag in ("--require-all-native", "--require-full-reset"):
            run = subprocess.run([sys.executable, "-I", "-B", "-S", "scripts/check_sd_260.py",
                                  f"docs/examples/sd260/{name}", flag], cwd=repo,
                                 encoding="utf-8", capture_output=True, timeout=30)
            info = json.loads(run.stdout)
            assert run.returncode == int(flag != valid), (name, flag, run.stderr)
            assert info["checks_passed"] == (flag == valid) and info["bin_compatible"] is True
            assert info["native_recipe_slots"] == (list(range(1, 7)) if name == SAMPLE else [])
            assert info["parameter21_scope"] == "authored_file"
            assert info["parameter21_custom"] is False and info["runtime_profile21_verified"] is None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--expect-zip", default="c6e111326f0e96f6cdb890b10deaf9495eede86cda28fcde45d696678e60f280",
                        help="Expected SHA-256 for the complete ZIP")
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    repo = args.repo.resolve()
    sys.path.insert(0, str(repo))
    from bin_studio import __version__
    from scripts.check_sd_260 import inspect_bin
    digest, files = verify_kit(repo, args.expect_zip)
    good, bad = make_cases(repo, files)
    data = {name: raw for name, (raw, _) in good.items()} | bad
    node, report = run_page(args.node, files[PAGE].decode(), data)
    summary = {}
    for name, (raw, mask) in good.items():
        modes = verify_case(name, raw, mask, report[name])
        if not name.startswith("mask"):
            summary[name] = modes
    for name, raw in bad.items():
        assert report[name]["error"], f"Page accepted {name}"
        try:
            inspect_bin(raw)
        except ValueError:
            continue
        raise AssertionError(f"Python accepted {name}")
    verify_cli(repo)
    print(json.dumps({
        "passed": True, "scope": "desktop files, Node simulated DOM and RGBA canvas",
        "python": sys.version.split()[0], "node": node, "bin_studio": __version__,
        "zip_sha256": digest, "kit_files_checked": len(files), "page_sha256": sha(files[PAGE]),
        "accepted_cases": len(good), "rejected_cases": list(bad), "mask_range": [0, 63],
        "icons_per_accepted_case": 24, "modes": summary, "cli_flag_checks": 4,
        "checked_fields": ["parameter21_custom", "parameter21_scope", "runtime_profile21_verified",
                           "native_recipe_slots", "full_reset", "active_mask", "all_native"],
        "async_selection_multiple_and_clear": True, "zero_restore_in_memory": True
    }, indent=2))


if __name__ == "__main__":
    main()
