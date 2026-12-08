"""Assemble source, validation, instructions and SHA256SUMS after acceptance."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION

PREFIX = f'A7CR-Firmware-Studio-{VERSION}-Windows-x64'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main(args):
    release = Path(args.release_dir).resolve()
    for required in ('result.json', 'installer/result.json', 'frozen-entrypoints/result.json'):
        result = json.loads((release / 'validation' / required).read_text(encoding='utf-8'))
        if result.get('ok') is not True:
            raise ValueError('Acceptance has not passed: ' + required)
    evidence = {'source_commit': args.commit, 'hardware_acceptance': 'pending', 'camera_io': False,
                'application_signed': False, 'source_tree': {}}
    excluded = {'.git', '.venv', 'build', 'dist', '__pycache__', '.pytest_cache', '.DS_Store'}
    source_dirs = {'.github', 'assets', 'docs', 'engine', 'licenses', 'scripts', 'tests', 'ui', 'worker-source'}
    source_files = {'.gitattributes', '.gitignore', 'README.md', 'AppIcon.icns', 'requirements-build.txt', 'requirements-windows-build.txt'}
    source = release / (PREFIX + '-source.zip')
    with zipfile.ZipFile(source, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(ROOT.rglob('*')):
            relative = path.relative_to(ROOT)
            if path.is_relative_to(release) or (relative.parts[0] not in source_dirs and relative.as_posix() not in source_files):
                continue
            if not path.is_file() or path.is_symlink() or any(part in excluded or part.startswith('._') for part in relative.parts):
                continue
            if path.suffix.lower() in ('.dat', '.pyc', '.pyo') or 'private' in path.name.lower() or path.name.endswith('-priv.pem'):
                continue
            if path.stat().st_size > 64 * 1024 * 1024:
                raise ValueError('Unexpected large source file: ' + str(relative))
            evidence['source_tree'][relative.as_posix()] = digest(path)
            archive.write(path, 'A7CR-Firmware-Studio-source/' + relative.as_posix())
    (release / 'validation/provenance.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    shutil.make_archive(str(release / (PREFIX + '-validation')), 'zip', release / 'validation')
    shutil.copyfile(ROOT / 'docs/WINDOWS.zh-CN.md', release / 'WINDOWS-USAGE.zh-CN.txt')
    assets = [p for p in sorted(release.iterdir()) if p.is_file() and p.name != 'SHA256SUMS.txt']
    (release / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in assets), encoding='utf-8')
    print(json.dumps({'ok': True, 'assets': [{'name': p.name, 'bytes': p.stat().st_size, 'sha256': digest(p)} for p in assets]}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir', required=True)
    parser.add_argument('--commit', required=True)
    main(parser.parse_args())
