"""Build a source-only archive for desktop colour authoring and offline analysis."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import argparse

ROOT = Path(__file__).resolve().parents[1]
NAME = 'A7CR-2.80-Offline'
FILES = """
requirements-bin-studio.txt
docs/A7CR-2.80-OFFLINE.zh-CN.md
docs/examples/sd280/preview.png
research/sd-lut/2.80/README.md
research/sd-lut/2.80/trace_review.py
research/sd-lut/2.80/test_trace_review.py
research/sd-lut/2.80/summary.json
recipe_studio/__init__.py
recipe_studio/__main__.py
recipe_studio/cli.py
recipe_studio/project.py
recipe_studio/gui.py
recipe_studio/storage.py
recipe_studio/library.py
recipe_studio/library_gui.py
recipe_studio/model.py
recipe_studio/examples.py
recipe_studio/EXPERIMENTAL-MODEL.zh-CN.md
bin_studio/__init__.py
bin_studio/project.py
bin_studio/icons.py
bin_studio/native.py
bin_studio/LICENSE.txt
bin_studio/conversion/__init__.py
bin_studio/conversion/color.py
bin_studio/conversion/cube.py
bin_studio/conversion/dcp.py
bin_studio/conversion/fit.py
bin_studio/conversion/joint_fit.py
bin_studio/conversion/native_model.py
bin_studio/conversion/NOTICE.md
bin_studio/conversion/LICENSE-UPSTREAM.txt
bin_studio/conversion/assets/rendering-model-v1.json
bin_studio/examples/identity.cube
bin_studio/examples/appearance-look-tone.dcp
bin_studio/examples/mild-warm.cube
bin_studio/examples/generate.py
tools/native_recipe/__init__.py
tools/native_recipe/assets/parameter0.json
tools/native_recipe/assets/parameter21.json
tools/native_recipe/schema.py
tools/sd_lut/__init__.py
tools/sd_lut/a7cr6.py
tools/sd_lut/native_bin.py
tools/sd_lut/native_bin_v9.py
tests/test_recipe_studio_gui.py
tests/test_recipe_studio_project.py
tests/test_recipe_studio_model.py
tests/test_recipe_library.py
tests/test_recipe_library_gui.py
scripts/package_recipe_library.py
""".split()


def build():
    docs = ('# A7CR 2.80 离线工具源码包\n\n'
            '**2.70 已停推，2.80 固件未发布。请勿操作相机或原卡。**\n\n'
            '请先阅读 [macOS 和 Windows 使用说明](docs/A7CR-2.80-OFFLINE.zh-CN.md)。\n\n'
            '[故障调查与证据边界](research/sd-lut/2.80/README.md)\n')
    members = {'README.md': docs.encode()}
    for name in FILES:
        src = ROOT / name
        if name in members or src.is_symlink() or not src.is_file():
            raise ValueError(name)
        members[name] = src.read_bytes()
    members['SHA256SUMS.txt'] = ''.join(
        f'{sha256(data).hexdigest()}  {name}\n' for name, data in sorted(members.items())
    ).encode()
    buf = BytesIO()
    with ZipFile(buf, 'w') as archive:
        for name, data in sorted(members.items()):
            item = ZipInfo(f'{NAME}/{name}')
            item.external_attr = 0o100644 << 16
            item.create_system = 3
            archive.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_directory', type=Path, help='Existing empty directory')
    folder = parser.parse_args().output_directory
    target = folder / (NAME + '.zip')
    checks = folder / 'SHA256SUMS.txt'
    if target.exists() or checks.exists():
        raise FileExistsError('Choose a new directory')
    raw = build()
    with target.open('xb') as f:
        f.write(raw)
    line = f'{sha256(raw).hexdigest()}  {target.name}\n'
    with checks.open('x', encoding='ascii', newline='\n') as f:
        f.write(line)
    print(line, end='')
