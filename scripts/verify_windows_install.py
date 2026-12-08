"""Install/uninstall the actual Windows package; no camera or card access."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import winreg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'engine'))
from windows_host import powershell_json


def registry_exists(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, name):
            return True
    except FileNotFoundError:
        return False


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
    registry_keys = [registry_key, r'Software\A7CRFirmwareStudio']
    programs = Path(powershell_json("@{path=[Environment]::GetFolderPath('Programs')} | ConvertTo-Json -Compress")['path'])
    if not programs.is_absolute():
        raise ValueError('Current-user Programs known folder is unavailable')
    shortcut_folder = programs / 'A7CR Firmware Studio'
    shortcuts = [shortcut_folder / name for name in (
        'A7CR Firmware Studio.lnk', 'Windows 使用说明.lnk', 'Uninstall.lnk')]
    if any(registry_exists(name) for name in registry_keys) or any(path.exists() for path in shortcuts):
        raise ValueError('An existing user installation record is present; preserved. Use an isolated test account.')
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
    note_sha = digest(note)
    jobs = Path(os.environ['LOCALAPPDATA']) / 'A7CR Firmware Studio/jobs' / ('installer-check-' + uuid.uuid4().hex)
    jobs.mkdir(parents=True)
    backup = jobs / 'synthetic-backup.bin'
    backup.write_bytes(b'INSTALLER TEST DATA - NOT A CAMERA BACKUP\n')
    backup_sha = digest(backup)
    second = subprocess.run(command, capture_output=True, timeout=60)
    if second.returncode == 0 or note.read_text(encoding='utf-8') != 'This user-created file must survive uninstall.\n':
        raise RuntimeError('Installer did not reject a non-empty destination')
    # NSIS normally copies itself, starts a child, then exits before that child
    # removes shortcuts/registry keys. Copy the exact generated uninstaller and
    # pass the documented final _?= argument so we wait for the real process.
    # https://nsis.sourceforge.io/Docs/AppendixD.html#D.1
    original_uninstaller = target / 'Uninstall.exe'
    copied_uninstaller = parent / 'uninstall-verifier.exe'
    original_uninstaller_sha256 = digest(original_uninstaller)
    with original_uninstaller.open('rb') as source, copied_uninstaller.open('xb') as destination:
        shutil.copyfileobj(source, destination)
    if digest(copied_uninstaller) != original_uninstaller_sha256:
        raise RuntimeError('Copied uninstaller differs from the installed executable')
    uninstall_command = subprocess.list2cmdline([str(copied_uninstaller), '/S']) + ' _?=' + str(target)
    uninstalled = subprocess.run(uninstall_command, capture_output=True, timeout=300)
    (output / 'uninstall.stdout').write_bytes(uninstalled.stdout)
    (output / 'uninstall.stderr').write_bytes(uninstalled.stderr)
    (output / 'uninstall-process.json').write_text(json.dumps({
        'command': uninstall_command, 'returncode': uninstalled.returncode,
        'copied_uninstaller_sha256': original_uninstaller_sha256,
        'copied_bytes_verified': True, 'actual_uninstaller_process_waited': True,
        'camera_io': False}, indent=2) + '\n', encoding='utf-8')
    if uninstalled.returncode:
        raise RuntimeError('Uninstaller failed')
    def uninstall_state():
        return {
            'remaining_files': [name for name in [*manifest, 'PACKAGE-MANIFEST.json', 'Uninstall.exe'] if (target / name).exists()],
            'remaining_registry_keys': [name for name in registry_keys if registry_exists(name)],
            'remaining_shortcuts': [str(path) for path in shortcuts if path.exists()],
        }
    deadline = time.monotonic() + 120
    state = uninstall_state()
    while any(state.values()) and time.monotonic() < deadline:
        time.sleep(0.2)
        state = uninstall_state()
    (output / 'uninstall-final-state.json').write_text(json.dumps(state, indent=2) + '\n', encoding='utf-8')
    if any(state.values()):
        raise RuntimeError('Uninstall did not reach its complete final state: ' + json.dumps(state))
    if not note.is_file() or digest(note) != note_sha or digest(backup) != backup_sha:
        raise RuntimeError('Uninstaller removed user-created files or job backups')
    report = {'ok': True, 'installed_files_verified': len(manifest), 'installed_engine_selfcheck': True,
              'existing_destination_rejected': True, 'uninstalled_package_files': True,
              'user_file_preserved': True, 'job_backup_preserved': True, 'registry_removed': True,
              'shortcuts_removed': True, 'original_uninstaller_removed': True,
              'actual_uninstaller_process_waited': True,
              'copied_uninstaller_sha256': original_uninstaller_sha256,
              'camera_io': False, 'hardware_acceptance': 'pending', 'installer_returncode': installed.returncode,
              'repeat_install_returncode': second.returncode, 'uninstaller_returncode': uninstalled.returncode}
    (output / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    backup.unlink()
    jobs.rmdir()
    note.unlink()
    copied_uninstaller.unlink()
    print(json.dumps(report))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--release-dir', required=True)
    p.add_argument('--output', required=True)
    verify(p.parse_args())
