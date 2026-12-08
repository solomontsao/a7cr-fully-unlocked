"""Build and validate the Windows x64 portable app and optional NSIS installer.

Run on Windows with 64-bit CPython 3.12. No camera or card commands are run.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION

PREFIX = f'A7CR-Firmware-Studio-{VERSION}-Windows-x64'
OFFICIAL_SHA = '6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128'
SOURCE_ASSET_SHA = {
    'nflasha1.factory.bin': '273817df8362f94add8606b1cbc84afa8dcd46ad4ad7eb5b82ca027b54548b01',
    'nflasha1.pin.bin': '266479f94a470ba9875982e373db241964c3bff7eda2a52e26068f19d4b9fdb3',
}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def pe_machine(path):
    with Path(path).open('rb') as stream:
        if stream.read(2) != b'MZ':
            raise ValueError(f'Not a PE file: {path}')
        stream.seek(0x3c)
        stream.seek(struct.unpack('<I', stream.read(4))[0])
        if stream.read(4) != b'PE\0\0':
            raise ValueError(f'Invalid PE signature: {path}')
        return struct.unpack('<H', stream.read(2))[0]


def command(args, evidence, name, expected=0, timeout=1800):
    print('+', subprocess.list2cmdline([str(a) for a in args]), flush=True)
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    result = subprocess.run([str(a) for a in args], cwd=ROOT, env=env, capture_output=True, timeout=timeout)
    (evidence / f'{name}.stdout.txt').write_bytes(result.stdout)
    (evidence / f'{name}.stderr.txt').write_bytes(result.stderr)
    row = {'name': name, 'command': [str(a) for a in args], 'returncode': result.returncode,
           'expected_returncode': expected, 'passed': result.returncode == expected}
    save(evidence / f'{name}.json', row)
    if result.returncode != expected:
        print(result.stdout.decode('utf-8', errors='replace')[-6000:])
        print(result.stderr.decode('utf-8', errors='replace')[-6000:])
        raise RuntimeError(f'{name} failed: exit {result.returncode}; see {evidence}')
    return result


def archive_tree(root, output):
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        for path in sorted(root.rglob('*')):
            if path.is_symlink():
                raise ValueError(f'Unexpected symlink in package: {path}')
            if path.is_file():
                # DAT is encrypted and already compressed; avoid an expensive futile deflate.
                method = zipfile.ZIP_STORED if path.suffix.upper() == '.DAT' else zipfile.ZIP_DEFLATED
                archive.write(path, Path(root.name) / path.relative_to(root), compress_type=method)


def _nsis_literal(value):
    text = str(value)
    if any(character in text for character in ('\0', '\r', '\n')):
        raise ValueError('Unsupported control character in installer path')
    return text.replace('$', '$$').replace('"', '$\\"')


def write_nsis_manifests(app: Path, scratch: Path) -> tuple[Path, Path]:
    """Install and remove the same exact files; compression is path-specific."""
    app = Path(app).absolute()
    paths = sorted(app.rglob('*'))
    if app.is_symlink() or any(path.is_symlink() for path in paths):
        raise ValueError('Unexpected symlink in installer source')
    files = [path for path in paths if path.is_file()]
    directories = [path for path in paths if path.is_dir()]
    official = app / 'firmware' / 'BODYDATA-2.01.DAT'
    if official not in files:
        raise ValueError('Official DAT is missing from the installer source')

    def target(path):
        relative = '\\'.join(path.relative_to(app).parts)
        return '$INSTDIR' + ('\\' + _nsis_literal(relative) if relative else '')

    install_lines = [f'CreateDirectory "{target(path)}"' for path in directories]
    uninstall_lines = []
    parent = None
    for path in files:
        if path.parent != parent:
            install_lines.append(f'SetOutPath "{target(path.parent)}"')
            parent = path.parent
        if path == official:
            # Only the root official DAT is stored without compression. A nested
            # docs/firmware directory or another DAT must still be installed.
            install_lines.append('SetCompress off')
        install_lines.append(f'File "{_nsis_literal(path)}"')
        if path == official:
            install_lines.append('SetCompress auto')
        uninstall_lines.append(f'Delete "{target(path)}"')
    for path in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        uninstall_lines.append(f'RMDir "{target(path)}"')
    installation, deletion = Path(scratch) / 'install-files.nsh', Path(scratch) / 'uninstall-files.nsh'
    installation.write_text('\n'.join(install_lines) + '\n', encoding='utf-8-sig')
    deletion.write_text('\n'.join(uninstall_lines) + '\n', encoding='utf-8-sig')
    return installation, deletion


def build(args):
    if sys.platform != 'win32' or struct.calcsize('P') != 8 or pe_machine(sys.executable) != 0x8664:
        raise SystemExit('Build requires Windows and x64 CPython (not a macOS cross-build).')
    destination = Path(args.output).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit('Choose a new or empty output directory; existing artifacts are preserved.')
    official = Path(args.official_dat).resolve()
    if not official.is_file() or official.is_symlink() or digest(official) != OFFICIAL_SHA:
        raise SystemExit('Official A7CR 2.01 DAT is missing or its SHA-256 differs.')
    for name, expected in SOURCE_ASSET_SHA.items():
        if digest(ROOT / 'assets' / name) != expected:
            raise SystemExit(f'Invalid build asset: {name}. Restore the verified Release source assets.')
    if not (ROOT / 'docs/WINDOWS.zh-CN.md').is_file():
        raise SystemExit('Windows usage and driver guide is required in the package.')
    destination.mkdir(parents=True, exist_ok=True)
    evidence = destination / 'validation'
    evidence.mkdir()
    (ROOT / 'build').mkdir(exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix='windows-', dir=ROOT / 'build'))
    save(evidence / 'environment.json', {
        'utc': datetime.now(timezone.utc).isoformat(), 'version': VERSION,
        'python': sys.version, 'platform': platform.platform(), 'machine': platform.machine(),
        'processor_architecture': os.environ.get('PROCESSOR_ARCHITECTURE'),
        'processor_architew6432': os.environ.get('PROCESSOR_ARCHITEW6432'),
        'python_pe_machine': 'AMD64', 'official_dat_sha256': OFFICIAL_SHA,
        'camera_io': False, 'hardware_acceptance': 'pending', 'signed': False,
    })
    command([sys.executable, '-m', 'pip', 'freeze'], evidence, 'dependencies')
    command([sys.executable, '-m', 'pytest', '-q', 'tests', '--junitxml', evidence / 'pytest.xml'], evidence, 'tests')
    command([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', destination / 'portable',
             '--workpath', scratch, ROOT / 'scripts/windows.spec'], evidence, 'pyinstaller')
    app = destination / 'portable/A7CR Firmware Studio'
    for name in ('licenses', 'docs'):
        shutil.copytree(ROOT / name, app / name)
    python_root = Path(sys.base_prefix)
    for source, target in [(python_root / 'LICENSE.txt', 'Python-Windows.txt'),
                           (ROOT / 'licenses/Tcl.txt', 'Tcl.txt'),
                           (python_root / 'tcl/tk8.6/license.terms', 'Tk.txt')]:
        if not source.is_file():
            raise RuntimeError(f'Required runtime license missing: {source}')
        shutil.copyfile(source, app / 'licenses' / target)
    if args.makensis:
        nsis_license = Path(args.makensis).resolve().parent / 'COPYING'
        if not nsis_license.is_file():
            raise RuntimeError('NSIS COPYING must accompany the compiler')
        shutil.copyfile(nsis_license, app / 'licenses/NSIS.txt')
    # .txt opens in Notepad on a fresh Windows installation with no Markdown handler.
    (app / 'docs/WINDOWS.zh-CN.txt').write_text((ROOT / 'docs/WINDOWS.zh-CN.md').read_text(encoding='utf-8'), encoding='utf-8-sig')
    (app / 'firmware').mkdir()
    shutil.copyfile(official, app / 'firmware/BODYDATA-2.01.DAT')
    binaries = []
    for path in sorted(app.rglob('*')):
        if path.is_file() and path.suffix.lower() in ('.exe', '.dll', '.pyd'):
            machine = pe_machine(path)
            if machine != 0x8664:
                raise RuntimeError(f'Non-x64 host binary in package: {path} ({machine:#x})')
            binaries.append({'file': path.relative_to(app).as_posix(), 'machine': 'AMD64', 'sha256': digest(path)})
    save(evidence / 'host-binaries.json', binaries)
    helper = app / 'A7CR Engine.exe'
    checked = command([helper, 'selfcheck'], evidence, 'packaged-selfcheck')
    if not json.loads(checked.stdout.decode('utf-8-sig'))['ok']:
        raise RuntimeError('Packaged selfcheck did not report success')
    inspected = command([helper, 'inspect-dat', '--file', app / 'firmware/BODYDATA-2.01.DAT'], evidence, 'packaged-official-dat')
    dat = json.loads(inspected.stdout.decode('utf-8-sig'))
    if not dat['ok'] or dat['details']['sha256'] != OFFICIAL_SHA:
        raise RuntimeError('Packaged official DAT validation differs')
    command([helper, 'inspect-dat', '--file', evidence / 'does-not-exist.DAT'], evidence, 'packaged-missing-dat', expected=1)
    smoke_path = evidence / 'gui-smoke.json'
    command([app / 'A7CR Firmware Studio.exe', '--smoke-test', '--report', smoke_path], evidence, 'packaged-gui-smoke')
    if not smoke_path.is_file():
        raise RuntimeError('GUI did not create its smoke-test evidence')
    smoke = json.loads(smoke_path.read_text(encoding='utf-8-sig'))
    if (smoke.get('ok') is not True or smoke.get('device_buttons_disabled_without_camera') is not True
            or smoke.get('camera_io') is not False or smoke.get('privilege_requested') is not False):
        raise RuntimeError('Packaged GUI smoke test failed')
    command([sys.executable, ROOT / 'scripts/verify_windows_package.py', '--app-dir', app,
             '--output', evidence / 'frozen-entrypoints'], evidence, 'packaged-entrypoints')
    command([sys.executable, ROOT / 'scripts/verify_windows_permissions.py', '--app-dir', app,
             '--output', evidence / 'windows-permissions'], evidence, 'packaged-permissions', timeout=600)
    manifest = {p.relative_to(app).as_posix(): {'bytes': p.stat().st_size, 'sha256': digest(p)}
                for p in sorted(app.rglob('*')) if p.is_file()}
    save(app / 'PACKAGE-MANIFEST.json', manifest)
    save(evidence / 'package-manifest.json', manifest)
    package = destination / (PREFIX + '-portable.zip')
    archive_tree(app, package)
    with zipfile.ZipFile(package) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError('Portable ZIP CRC mismatch: ' + bad)
    if args.makensis:
        installation, deletion = write_nsis_manifests(app, scratch)
        setup = destination / (PREFIX + '-Setup.exe')
        command([args.makensis, '/INPUTCHARSET', 'UTF8', '/V3', f'/DINSTALL_MANIFEST={installation}',
                 f'/DOUTPUT_FILE={setup}', f'/DDELETE_MANIFEST={deletion}', ROOT / 'scripts/windows-installer.nsi'],
                evidence, 'nsis', timeout=3600)
        if not setup.is_file() or pe_machine(setup) not in (0x14c, 0x8664):
            raise RuntimeError('Installer is not a Windows executable')
    save(evidence / 'result.json', {'ok': True, 'version': VERSION, 'host_binary_count': len(binaries),
         'package_file_count': len(manifest), 'camera_io': False, 'hardware_acceptance': 'pending',
         'installer_execution': 'requires_separate_install_uninstall_test' if args.makensis else 'not_built'})
    artifacts = [p for p in sorted(destination.iterdir()) if p.is_file()]
    (destination / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in artifacts), encoding='utf-8')
    print(json.dumps({'ok': True, 'output': str(destination), 'artifacts': [p.name for p in artifacts]}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--official-dat', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--makensis', help='Optional path to the NSIS 3.x makensis.exe compiler')
    build(parser.parse_args())
