"""Install/uninstall the actual Windows package; no camera or card access."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
import winreg


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify(args):
    release = Path(args.release_dir).resolve()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    installers = list(release.glob('*-Setup.exe'))
    if len(installers) != 1:
        raise ValueError('Exactly one installer is required')
    registry_key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRFirmwareStudio'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_key):
            raise ValueError('An existing user installation is present; preserved. Use an isolated test account.')
    except FileNotFoundError:
        pass
    parent = Path(tempfile.mkdtemp(prefix='a7cr-install-check-'))
    target = parent / 'Application'
    # NSIS /D is intentionally the final, unquoted argument; no shell is used.
    command = subprocess.list2cmdline([str(installers[0]), '/S']) + ' /D=' + str(target)
    installed = subprocess.run(command, capture_output=True, timeout=600)
    (output / 'install.stdout').write_bytes(installed.stdout)
    (output / 'install.stderr').write_bytes(installed.stderr)
    if installed.returncode != 0:
        raise RuntimeError(f'Installer failed: {installed.returncode}')
    manifest = json.loads((target / 'PACKAGE-MANIFEST.json').read_text(encoding='utf-8'))
    for name, expected in manifest.items():
        path = target / name
        if not path.is_file() or path.stat().st_size != expected['bytes'] or digest(path) != expected['sha256']:
            raise RuntimeError('Installed file differs: ' + name)
    result = subprocess.run([str(target / 'A7CR Engine.exe'), 'selfcheck'], capture_output=True, timeout=120)
    (output / 'installed-selfcheck.stdout.json').write_bytes(result.stdout)
    (output / 'installed-selfcheck.stderr.txt').write_bytes(result.stderr)
    if result.returncode or not json.loads(result.stdout.decode('utf-8-sig')).get('ok'):
        raise RuntimeError('Installed engine selfcheck failed')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_key) as key:
        if Path(winreg.QueryValueEx(key, 'InstallLocation')[0]) != target:
            raise RuntimeError('Uninstall registry points to a different directory')
    note = target / 'user-created-note.txt'
    note.write_text('This user-created file must survive uninstall.\n', encoding='utf-8')
    jobs = Path(os.environ['LOCALAPPDATA']) / 'A7CR Firmware Studio/jobs' / ('installer-check-' + uuid.uuid4().hex)
    jobs.mkdir(parents=True)
    backup = jobs / 'synthetic-backup.bin'
    backup.write_bytes(b'INSTALLER TEST DATA - NOT A CAMERA BACKUP\n')
    backup_sha = digest(backup)
    second = subprocess.run(command, capture_output=True, timeout=60)
    if second.returncode == 0 or note.read_text(encoding='utf-8') != 'This user-created file must survive uninstall.\n':
        raise RuntimeError('Installer did not reject a non-empty destination')
    uninstalled = subprocess.run([str(target / 'Uninstall.exe'), '/S'], capture_output=True, timeout=300)
    if uninstalled.returncode:
        raise RuntimeError('Uninstaller failed')
    deadline = time.monotonic() + 120
    while any((target / name).exists() for name in [*manifest, 'PACKAGE-MANIFEST.json']) and time.monotonic() < deadline:
        time.sleep(0.2)
    remaining = [name for name in [*manifest, 'PACKAGE-MANIFEST.json'] if (target / name).exists()]
    if remaining:
        raise RuntimeError('Installed files remain after uninstall: ' + ', '.join(remaining[:10]))
    if not note.is_file() or digest(backup) != backup_sha:
        raise RuntimeError('Uninstaller removed user-created files or job backups')
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_key):
            raise RuntimeError('Uninstall registry still present')
    except FileNotFoundError:
        pass
    report = {'ok': True, 'installed_files_verified': len(manifest), 'installed_engine_selfcheck': True,
              'existing_destination_rejected': True, 'uninstalled_package_files': True,
              'user_file_preserved': True, 'job_backup_preserved': True, 'registry_removed': True,
              'camera_io': False, 'hardware_acceptance': 'pending', 'installer_returncode': installed.returncode,
              'repeat_install_returncode': second.returncode, 'uninstaller_returncode': uninstalled.returncode}
    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    backup.unlink()
    jobs.rmdir()
    note.unlink()
    print(json.dumps(report))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--release-dir', required=True)
    p.add_argument('--output', required=True)
    verify(p.parse_args())
