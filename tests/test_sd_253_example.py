"""Offline Studio project and v8 revision 2 export controls."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

import pytest

from bin_studio.project import Project
from tools.sd_lut.native_bin import NativeBIN

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/make_sd_253_r2_example.py"
EXPECTED = "c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3"


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    folder = tmp_path_factory.mktemp("studio-example") / "six slots"
    # No Qt, NumPy, optional color model or third-party Python site packages.
    run = subprocess.run([sys.executable, "-I", "-B", "-S", str(SCRIPT), "--output", str(folder)],
                         cwd=folder.parent, capture_output=True, check=True)
    info = json.loads(run.stdout)
    assert info["ok"] and info["studio_source"] == "checkout" and info["studio"] == "1.1.0-rc3"
    assert info["camera_io"] is False and info["native_joint_fit"] is False
    binary = folder / "A7CR6.BIN"
    saved = folder / "six-slot-r2.a7crproject"
    assert hashlib.sha256(binary.read_bytes()).hexdigest() == info["bin_sha256"] == EXPECTED
    assert hashlib.sha256(saved.read_bytes()).hexdigest() == info["project_sha256"]
    for item in (binary, saved):
        assert item.read_bytes() == (ROOT/"docs/examples/sd253-r2"/item.name).read_bytes()
    return binary, saved


def test_release_example_keeps_six_distinct_grids_and_all_24_images(example):
    binary, saved = example
    data = binary.read_bytes()
    assert len(data) == 191452 and struct.unpack_from("<II", data, 48) == (2, 63)
    doc = NativeBIN.parse(data)
    assert doc.native_contract == 2 and doc.active_mask == 63
    assert Project.from_bin(binary).to_bin() == Project.load(saved).to_bin() == data
    assert doc.legacy.raw == (ROOT / "research/sd-lut/2.53/sd/A7CR6.BIN").read_bytes()
    grids = {table for table, _ in doc.legacy.tables}
    assert len(grids) == 6 and all(any(table) for table in grids)
    assert len(doc.legacy.icons) == 24
    recipe = json.loads((ROOT / "docs/examples/recipe-v8-r2.json").read_bytes())
    assert all(item == recipe for item in doc.native_recipes)


def test_zero_strength_resets_all_stages_and_project_restores_exactly(example, tmp_path):
    binary, saved = example
    project = Project.load(saved)
    for slot in range(6):
        project.set_strength(slot, 0)
    reset = NativeBIN.parse(project.to_bin())
    assert reset.native_contract == 2 and reset.active_mask == 0
    assert all(item is None for item in reset.native_recipes)
    assert all(table == bytes(1215) for table, _ in reset.legacy.tables)
    assert all(s["base_native_recipe"] and s["native_recipe"] is None for s in project.slots)
    zero = tmp_path / "zero.a7crproject"
    project.save(zero)
    reopened = Project.load(zero)
    for slot in range(6):
        reopened.set_strength(slot, 1)
    assert reopened.to_bin() == binary.read_bytes()


def test_clear_native_retains_all_six_residuals(example):
    binary, saved = example
    project = Project.load(saved)
    for slot in range(6):
        project.clear_native_recipe(slot)
    result = NativeBIN.parse(project.to_bin())
    assert result.native_contract == 2 and result.active_mask == 0
    assert all(item is None for item in result.native_recipes)
    assert all(s["base_native_recipe"] is None for s in project.slots)
    assert result.legacy.raw == NativeBIN.parse(binary.read_bytes()).legacy.raw
