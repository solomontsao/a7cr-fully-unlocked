"""Source archives shared by the native Mac and Windows release builders."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import zipfile


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def source_entry_included(name):
    path = PurePosixPath(name)
    excluded = {'.git', '.venv', 'build', 'dist', '__pycache__', '.pytest_cache', '.DS_Store'}
    directories = {'.github', 'assets', 'docs', 'engine', 'licenses', 'scripts', 'tests', 'ui', 'worker-source'}
    files = {'.gitattributes', '.gitignore', 'README.md', 'AppIcon.icns',
             'requirements-build.txt', 'requirements-windows-build.txt'}
    return (not path.is_absolute() and '..' not in path.parts and bool(path.parts)
            and (path.parts[0] in directories or path.as_posix() in files)
            and not any(part in excluded or part.startswith('._') for part in path.parts)
            and path.suffix.lower() not in ('.dat', '.pyc', '.pyo')
            and 'private' not in path.name.lower() and not path.name.endswith('-priv.pem'))


def archive_source(root, destination, commit, *, platform, signed):
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('A complete source commit SHA is required')
    root, destination = Path(root).resolve(), Path(destination).resolve()
    evidence = {'source_commit': commit, 'platform': platform,
                'hardware_acceptance': 'pending', 'camera_io': False,
                'application_signed': signed, 'source_tree': {}}
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(root.rglob('*')):
            relative = path.relative_to(root)
            if not source_entry_included(relative.as_posix()) or not path.is_file() or path.is_symlink():
                continue
            if path.stat().st_size > 64 * 1024 * 1024:
                raise ValueError('Unexpected large source file: ' + str(relative))
            evidence['source_tree'][relative.as_posix()] = digest(path)
            archive.write(path, 'A7CR-Firmware-Studio-source/' + relative.as_posix())
    return evidence


def require_results(validation, names):
    for name in names:
        result = json.loads((Path(validation) / name).read_text(encoding='utf-8-sig'))
        if result.get('ok') is not True:
            raise ValueError('Acceptance has not passed: ' + name)


def write_checksums(release):
    release = Path(release)
    assets = [p for p in sorted(release.iterdir()) if p.is_file() and p.name != 'SHA256SUMS.txt']
    (release / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in assets), encoding='utf-8')
    return [{'name': p.name, 'bytes': p.stat().st_size, 'sha256': digest(p)} for p in assets]
