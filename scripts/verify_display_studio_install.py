"""Verify the actual user-level installer and uninstaller in an isolated Windows account."""
from __future__ import annotations
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from display_studio_release import APP_NAME, VERSION, digest, require, save, snapshot
from verify_display_studio_package import run_frozen, run_native_frozen, windows_identity


def verify_install(setup, portable, output, *, source_commit, fixtures):
    import winreg
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    tested_installer = {'bytes': Path(setup).stat().st_size, 'sha256': digest(setup)}
    setup_identity = windows_identity(setup, output, 'installer')
    keys = [r'Software\A7CRDisplayStudio', r'Software\Microsoft\Windows\CurrentVersion\Uninstall\A7CRDisplayStudio']
    def exists(key):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key): return True
        except FileNotFoundError: return False
    programs = ctypes.create_unicode_buffer(32768)
    require(ctypes.windll.shell32.SHGetFolderPathW(None, 2, None, 0, programs) == 0, 'Programs known folder unavailable')
    shortcuts = Path(programs.value) / APP_NAME
    require(not any(exists(k) for k in keys) and not shortcuts.exists(),
            'Existing user installation is preserved; use an isolated test account')
    parent = Path(tempfile.mkdtemp(prefix='binstudio-install-'))
    occupied = parent / 'existing user directory'; occupied.mkdir()
    occupied_note = occupied / 'preserve-me.a7crdisplay'; occupied_note.write_text('synthetic user file', encoding='utf-8')
    occupied_before = snapshot(occupied)
    occupied_argv = subprocess.list2cmdline([str(Path(setup).resolve()), '/S']) + ' /D=' + str(occupied)
    occupied_result = subprocess.run(occupied_argv, capture_output=True, timeout=60)
    require(occupied_result.returncode != 0 and snapshot(occupied) == occupied_before
            and not any(exists(k) for k in keys) and not shortcuts.exists(),
            'Installer modified an occupied destination without an existing installation record')
    occupied_note.unlink(); occupied.rmdir()
    installed = parent / '中文 Application'
    # NSIS requires the final /D and _?= arguments without embedded quotes.
    argv = subprocess.list2cmdline([str(Path(setup).resolve()), '/S']) + ' /D=' + str(installed)
    result = subprocess.run(argv, capture_output=True, timeout=600)
    (output / 'install.stdout.txt').write_bytes(result.stdout); (output / 'install.stderr.txt').write_bytes(result.stderr)
    require(result.returncode == 0, 'Installer failed')
    expected = snapshot(portable)
    for name, row in expected.items():
        path = installed / name
        require(row['type'] == 'file' and path.is_file() and path.stat().st_size == row['bytes']
                and digest(path) == row['sha256'], 'Installed payload differs: ' + name)
    require(all(exists(k) for k in keys), 'Installer registry records missing')
    require(all((shortcuts / name).is_file() for name in (APP_NAME+'.lnk', '使用说明.lnk', 'Uninstall.lnk')),
            'Installer shortcuts missing')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, keys[1]) as key:
        require(Path(winreg.QueryValueEx(key, 'InstallLocation')[0]) == installed, 'Wrong registry installation path')
        require(winreg.QueryValueEx(key, 'DisplayVersion')[0] == VERSION, 'Wrong installed version')
    def registry_state():
        result = {}
        for name in keys:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, name) as key:
                values = []
                for i in range(winreg.QueryInfoKey(key)[1]):
                    values.append(winreg.EnumValue(key, i))
                result[name] = sorted(values)
        return result
    registered_before = registry_state(); shortcuts_before = snapshot(shortcuts)
    alternate = parent / 'another empty installation'
    alternate_argv = subprocess.list2cmdline([str(Path(setup).resolve()), '/S']) + ' /D=' + str(alternate)
    payload_before = snapshot(installed)
    duplicate_elsewhere = subprocess.run(alternate_argv, capture_output=True, timeout=60)
    require(duplicate_elsewhere.returncode != 0 and not alternate.exists()
            and snapshot(installed) == payload_before and registry_state() == registered_before
            and snapshot(shortcuts) == shortcuts_before,
            'A second installation replaced existing ownership records or files')
    frozen = run_frozen(installed / (APP_NAME + '.exe'), output / 'installed-frozen',
                        platform_name='Windows-x64', source_commit=source_commit)
    native = run_native_frozen(installed/(APP_NAME+'.exe'), output/'installed-native',
                               fixtures=fixtures, platform_name='Windows-x64', source_commit=source_commit)
    note = installed / 'user-created-project.a7crdisplay'
    note.write_text('Synthetic uninstall preservation marker; not a project.\n', encoding='utf-8')
    note_sha = digest(note); before = snapshot(installed)
    duplicate = subprocess.run(argv, capture_output=True, timeout=60)
    require(duplicate.returncode != 0 and snapshot(installed) == before, 'Installer overwrote a non-empty destination')
    original = installed / 'Uninstall.exe'; copy = parent / 'verified-uninstaller.exe'
    shutil.copyfile(original, copy); require(digest(copy) == digest(original), 'Copied uninstaller differs')
    uninstaller_sha = digest(copy)
    removal = subprocess.list2cmdline([str(copy), '/S']) + ' _?=' + str(installed)
    removed = subprocess.run(removal, capture_output=True, timeout=300)
    (output / 'uninstall.stdout.txt').write_bytes(removed.stdout); (output / 'uninstall.stderr.txt').write_bytes(removed.stderr)
    require(removed.returncode == 0, 'Uninstaller failed')
    deadline = time.monotonic() + 60
    def remaining():
        return [name for name in [*expected, 'Uninstall.exe'] if (installed / name).exists()]
    while (remaining() or any(exists(k) for k in keys) or shortcuts.exists()) and time.monotonic() < deadline:
        time.sleep(.1)
    require(not remaining() and not any(exists(k) for k in keys) and not shortcuts.exists(), 'Uninstall cleanup incomplete')
    require(note.is_file() and digest(note) == note_sha, 'Uninstaller deleted a user-created file')
    require(tested_installer == {'bytes': Path(setup).stat().st_size, 'sha256': digest(setup)},
            'Installer bytes changed during native installation verification')
    report = {'ok': True, 'version': VERSION, 'source_commit': source_commit,
              'tested_installer': tested_installer,
              'setup_identity': setup_identity, 'installed_file_count': len(expected), 'installed_payload_byte_exact': True,
              'installed_frozen_workflow': frozen, 'existing_destination_rejected': True,
              'installed_native_candidate_workflow': native,
              'registered_installation_elsewhere_rejected': True, 'existing_installation_records_preserved': True,
              'user_file_preserved': True, 'registry_and_shortcuts_removed': True,
              'actual_uninstaller_process_waited': True, 'uninstaller_sha256': uninstaller_sha,
              'camera_io': False, 'hardware_acceptance': 'pending'}
    save(output / 'result.json', report)
    note.unlink(); installed.rmdir(); copy.unlink(); parent.rmdir()
    return report
