"""Recreate the offline six-slot BIN Studio 1.1.0-rc3 example with Python 3.12.

Use the checkout by default, or --source-zip with the unmodified release.
This creates an editable Studio project and one v8 revision 2 BIN only.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zipfile

SOURCE = "7eb75963097c8b9d53b5faf2543dfe57dfef46f03e8920ece4056c2b2a3b40c8"
ASSETS = "56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3"
RECIPE = "7382aafb0bb85f29a829a4ef497d021be9225a550a1599ff2473358e7f5524e2"
EXAMPLE = "c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3"
PROJECT = "78867557a8b62797f0bb206bef1c254072d4e722bcf29c4e2f177cc413a3ec8a"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, why):
    if not condition:
        raise ValueError(why)


def studio(root, *args):
    result = subprocess.run([sys.executable, "-E", "-B", "-S", "-m", "bin_studio", "--cli", *args],
                            cwd=root, capture_output=True, check=True)
    info = json.loads(result.stdout)
    require(info["ok"] is True, "Studio command failed")
    return info


def make_example(root, output):
    sys.path.insert(0, str(root))
    from bin_studio import __version__
    from bin_studio.project import Project
    from bin_studio.native import read_native_file

    require(__version__ == "1.1.0-rc3", "Expected BIN Studio 1.1.0-rc3")
    assets = (root / "bin_studio/assets/default-A7CR6.BIN").read_bytes()
    template = root / "docs/examples/recipe-v8-r2.json"
    require(digest(assets) == ASSETS and digest(template.read_bytes()) == RECIPE,
            "The published default BIN and revision 2 recipe are required")
    recipe = read_native_file(template)["recipe"]
    slots = Project.new_default().slots
    # Plain recipe import resets residuals and regenerates icons. Construct
    # complete Studio slots to preserve all six grids and 24 original images.
    for slot in slots:
        slot.update(base_native_recipe=recipe, native_recipe=recipe)
        slot["source"].update(recipe=template.name, recipe_sha256=RECIPE)
        slot["report"] = {
            "kind": "offline-six-slot-v8-r2-example",
            "note": "六槽共用历史参数 0 示例配方，分别沿用 2.53 随包网格及四视图图标。未做联合拟合或实拍标定。",
            "actual_camera_accuracy_verified": False,
        }
    project = Project(slots, title="A7CR v8 r2 offline example", format_version=8, native_contract=2)
    project_path = output / "six-slot-r2.a7crproject"
    binary_path = output / "A7CR6.BIN"
    require(not any(p.exists() or p.is_symlink() for p in (project_path, binary_path)),
            "Choose an output directory without existing example files")
    output.mkdir(parents=True, exist_ok=True)
    project.save(project_path)
    studio(root, "export", str(project_path), "--format", "8", "--output", str(binary_path))
    check = studio(root, "inspect", str(binary_path))
    raw = binary_path.read_bytes()
    require((check["format_version"], check["native_contract"], check["native_slots"]) ==
            (8, 2, [1, 2, 3, 4, 5, 6]), "Unexpected Studio export")
    require(len(raw) == 191452 and struct.unpack_from("<II", raw, 48) == (2, 63),
            "Unexpected revision or active mask")
    require(raw[128:136154] == assets, "Bundled residuals or labels changed")
    require(Project.load(project_path).to_bin() == Project.from_bin(binary_path).to_bin() == raw,
            "Studio round-trip differs")
    require(digest(raw) == EXAMPLE and digest(project_path.read_bytes()) == PROJECT,
            "Example differs from the published Studio source output")
    return dict(ok=True, studio=__version__, format_version=8, native_contract=2,
                active_mask=63, bytes=len(raw), bin_sha256=EXAMPLE, project_sha256=PROJECT,
                camera_io=False, hardware_acceptance="pending", native_joint_fit=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, help="Original BIN Studio 1.1.0-rc3 source ZIP")
    parser.add_argument("--output", required=True, type=Path, help="Local project and BIN output directory")
    args = parser.parse_args()
    output = args.output.resolve()
    if args.source_zip is None:
        result = make_example(Path(__file__).resolve().parents[1], output)
        result["studio_source"] = "checkout"
    else:
        source = args.source_zip.read_bytes()
        require(digest(source) == SOURCE, "Expected the unmodified Studio 1.1.0-rc3 source ZIP")
        with tempfile.TemporaryDirectory(prefix="studio-r2-") as temp:
            with zipfile.ZipFile(io.BytesIO(source)) as archive:
                archive.extractall(temp)
            result = make_example(Path(temp) / "A7CR-BIN-Studio-source", output)
        result.update(studio_source="release-zip", source_zip_sha256=SOURCE)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
