"""Create a deterministic reference v9 project, full recipe BIN and reset BIN."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def make(output):
    from recipe_studio.project import Project
    from tools.sd_lut.native_bin_v9 import NativeBIN9
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    project = Project.new()
    project.save(output/'six-slot.a7crrecipe')
    project.export_bin(output/'A7CR6.BIN')
    expected = project.to_bin()
    for index in range(6):
        project.set_strength(index, 0)
    project.export_bin(output/'six-reset.BIN')
    project.save(output/'six-reset.a7crrecipe')
    restored = Project.load(output/'six-reset.a7crrecipe')
    for index in range(6):
        restored.set_strength(index, 1)
    if restored.to_bin() != expected:
        raise ValueError('Reference project did not preserve the complete authoring baseline')
    parsed = NativeBIN9.parse(expected)
    if parsed.active_mask != 63 or any(any(grid) for grid in parsed.residuals):
        raise ValueError('Reference BIN must contain six full reference recipes and zero residuals')
    if NativeBIN9.load(output/'six-reset.BIN').active_mask != 0:
        raise ValueError('Reference reset must reset every slot')
    files = {p.name: dict(bytes=p.stat().st_size, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
             for p in sorted(output.iterdir()) if p.is_file()}
    report = dict(schema='a7cr-sd270-reference/1', firmware_target='2.70',
        format_version=9, native_contract=4, files=files, baseline_retained=True,
        all_six_reset_restore_byte_exact=True, camera_io=False,
        color_scope='parameter-0 authoring reference, not six fitted styles or factory equivalence in every mode',
        camera_accuracy_verified=False)
    (output/'reference.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    print(json.dumps(make(parser.parse_args().output), indent=2))
