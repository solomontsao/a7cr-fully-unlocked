"""Validate actual Apple Silicon application/DMG bytes without camera access."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION

OFFICIAL_SHA = '6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128'
MACHO_MAGICS = {b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf',
                b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca',
                b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca'}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def command(args, evidence, name, *, expected=0, timeout=600):
    directory = Path(evidence) / 'commands'
    directory.mkdir(parents=True, exist_ok=True)
    args = [str(arg) for arg in args]
    print('+', ' '.join(args), flush=True)
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    env.pop('A7CR_UI_SMOKE_HOLD', None)
    result = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=timeout, env=env)
    (directory / (name + '.stdout')).write_bytes(result.stdout)
    (directory / (name + '.stderr')).write_bytes(result.stderr)
    save(directory / (name + '.json'), {'command': args, 'returncode': result.returncode,
        'expected_returncode': expected, 'passed': result.returncode == expected})
    if result.returncode != expected:
        print(result.stdout.decode('utf-8', errors='replace')[-6000:])
        print(result.stderr.decode('utf-8', errors='replace')[-6000:])
        raise RuntimeError(f'{name}: exit {result.returncode}, expected {expected}; see {directory}')
    return result


def snapshot(folder):
    folder = Path(folder).resolve()
    manifest = {}
    for path in sorted(folder.rglob('*')):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(folder):
                raise ValueError('Bundle link leaves the application: ' + name)
            manifest[name] = {'type': 'symlink', 'target': os.readlink(path)}
        elif path.is_file():
            manifest[name] = {'type': 'file', 'bytes': path.stat().st_size,
                'sha256': digest(path), 'mode': path.stat().st_mode & 0o777}
    return manifest


def verify(app, evidence, dmg=None):
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise RuntimeError('Package verification requires native Apple Silicon macOS.')
    app, evidence = Path(app).resolve(), Path(evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    result_path = evidence / 'result.json'
    if result_path.exists():
        raise FileExistsError('Choose a new validation directory; existing results are preserved.')
    report = {'schema': 'a7cr-studio/macos-package-validation/1', 'ok': False,
        'utc': datetime.now(timezone.utc).isoformat(), 'version': VERSION,
        'platform': platform.platform(), 'python': sys.version, 'architecture': platform.machine(),
        'camera_io': False, 'usb_device_enumeration': False, 'real_sudo_executed': False,
        'hardware_acceptance': 'pending', 'application_signed': 'ad-hoc', 'apple_notarized': False,
        'dmg_verified': False, 'dmg_mounted_files_match': False}
    try:
        contents = app / 'Contents'
        resources = contents / 'Resources'
        engine = resources / 'engine/a7cr-engine'
        gui = contents / 'MacOS/A7CR Firmware Studio'
        info = plistlib.loads((contents / 'Info.plist').read_bytes())
        if info.get('CFBundleShortVersionString') != VERSION.split('-')[0] or info.get('A7CRStudioVersion') != VERSION:
            raise ValueError('App metadata does not match the full source version.')
        report['bundle_build_number'] = info['CFBundleVersion']
        command(['/usr/bin/codesign', '--verify', '--deep', '--strict', '--verbose=2', app], evidence, 'codesign-verify')
        signature = command(['/usr/bin/codesign', '--display', '--verbose=4', app], evidence, 'codesign-display')
        if b'Signature=adhoc' not in signature.stderr:
            raise ValueError('The inspected candidate must report its actual ad-hoc signature.')

        manifest = snapshot(app)
        save(evidence / 'package-manifest.json', manifest)
        binaries = []
        dependency_lines = []
        for name, row in manifest.items():
            if row['type'] != 'file':
                continue
            path = app / name
            with path.open('rb') as stream:
                magic = stream.read(4)
            if magic not in MACHO_MAGICS:
                continue
            arches = subprocess.run(['/usr/bin/lipo', '-archs', str(path)], capture_output=True, check=True).stdout.decode().split()
            if arches != ['arm64']:
                raise ValueError(f'Non-native host binary {name}: {arches}')
            linked = subprocess.run(['/usr/bin/otool', '-L', str(path)], capture_output=True, check=True).stdout.decode()
            dependency_lines.append(linked)
            for line in linked.splitlines()[1:]:
                dependency = line.strip().split(' (', 1)[0]
                if dependency and not dependency.startswith(('/System/Library/', '/usr/lib/', '@rpath/', '@loader_path/', '@executable_path/')):
                    raise ValueError(f'Non-bundled runtime dependency {name}: {dependency}')
            binaries.append({'file': name, 'architecture': 'arm64', 'sha256': row['sha256']})
        if not any(row['file'] == 'Contents/MacOS/A7CR Firmware Studio' for row in binaries) or not any(row['file'] == 'Contents/Resources/engine/a7cr-engine' for row in binaries):
            raise ValueError('GUI and Engine were not inspected as actual Mach-O executables.')
        save(evidence / 'host-binaries.json', binaries)
        (evidence / 'runtime-dependencies.txt').write_text('\n'.join(dependency_lines), encoding='utf-8')
        report.update(host_binary_count=len(binaries), bundle_file_count=len(manifest))

        checked = json.loads(command([engine, 'selfcheck'], evidence, 'engine-selfcheck').stdout)
        if checked.get('ok') is not True or checked.get('app_version') != VERSION or checked.get('details', {}).get('camera_io') is not False:
            raise ValueError('Packaged engine selfcheck/version/no-camera assertion failed.')
        runtime_checks = [row for row in checked.get('details', {}).get('checks', []) if 'runtime' in row]
        if not runtime_checks or any(row.get('device_enumeration') is not False for row in runtime_checks):
            raise ValueError('USB runtime selfcheck must explicitly avoid enumeration.')
        save(evidence / 'engine-selfcheck.json', checked)
        official = resources / 'firmware/BODYDATA-2.01.DAT'
        inspected = json.loads(command([engine, 'inspect-dat', '--file', official], evidence, 'official-dat', timeout=1200).stdout)
        if inspected.get('ok') is not True or inspected.get('details', {}).get('sha256') != OFFICIAL_SHA:
            raise ValueError('Packaged original Sony DAT did not pass full validation.')
        save(evidence / 'official-dat.json', inspected)
        missing = evidence / 'missing-input.DAT'
        if missing.exists():
            raise ValueError('Negative DAT fixture must not exist.')
        rejected = json.loads(command([engine, 'inspect-dat', '--file', missing], evidence, 'missing-dat', expected=1).stdout)
        if rejected.get('ok') is not False:
            raise ValueError('Missing DAT did not report failure.')
        smoke = json.loads(command([gui, '--ui-smoke-test'], evidence, 'gui-smoke').stdout)
        if (smoke.get('ok') is not True or smoke.get('version') != VERSION or
                smoke.get('device_buttons_disabled_without_camera') is not True or
                smoke.get('camera_io') is not False or smoke.get('privilege_requested') is not False):
            raise ValueError('Actual GUI smoke/version/no-camera assertions failed.')
        if len(smoke.get('tabs', [])) != 4 or smoke.get('button_count', 0) < 19:
            raise ValueError('GUI did not construct the expected pages and controls.')
        save(evidence / 'gui-smoke.json', smoke)

        if dmg is not None:
            dmg = Path(dmg).resolve()
            command(['/usr/bin/hdiutil', 'verify', dmg], evidence, 'dmg-verify', timeout=1200)
            report['dmg_verified'] = True
            with tempfile.TemporaryDirectory(prefix='a7cr-dmg-verify-') as temporary:
                mount = Path(temporary) / 'mounted'
                mount.mkdir()
                attached = False
                try:
                    command(['/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen',
                        '-mountpoint', mount, dmg], evidence, 'dmg-attach', timeout=300)
                    attached = True
                    mounted = mount / app.name
                    if snapshot(mounted) != manifest:
                        raise ValueError('Mounted DMG application differs from the validated app.')
                    applications = mount / 'Applications'
                    if not applications.is_symlink() or os.readlink(applications) != '/Applications':
                        raise ValueError('DMG Applications link differs.')
                    usage = ROOT / 'docs/使用说明.txt'
                    if usage.is_file() and (mount / usage.name).read_bytes() != usage.read_bytes():
                        raise ValueError('Mounted DMG usage text differs from its source.')
                    command(['/usr/bin/codesign', '--verify', '--deep', '--strict', '--verbose=2', mounted], evidence, 'mounted-codesign-verify')
                    report.update(dmg_mounted_files_match=True, dmg_sha256=digest(dmg),
                        dmg_bytes=dmg.stat().st_size)
                finally:
                    if attached:
                        command(['/usr/bin/hdiutil', 'detach', mount], evidence, 'dmg-detach', timeout=300)
        report['ok'] = True
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        save(result_path, report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--dmg', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.app, args.output, args.dmg), ensure_ascii=False))
