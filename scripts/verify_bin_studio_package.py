"""Execute and inspect the frozen BIN Studio package without camera access."""
from __future__ import annotations
import argparse
import copy
import json
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
import tempfile

from bin_studio_release import (APP_NAME, VERSION, MAC_SHORT_VERSION, MAC_BUILD_VERSION, REQUIRED_GUI_CHECKS, ROOT,
                               command, digest, pe_machine, require, save, snapshot)
sys.path.insert(0, str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6
from tools.sd_lut.native_bin import NativeBIN, FILE_SIZE as NATIVE_FILE_SIZE, migrate_native_contract
from bin_studio.project import Project
from PIL import Image

MACHO_MAGICS = {b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf',
                b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca',
                b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca'}


def verify_native_outputs(output):
    """Independently reopen the project and exact BIN emitted by the app."""
    output = Path(output)
    binary = output / 'native-A7CR6.BIN'
    data = binary.read_bytes()
    parsed = NativeBIN.parse(data)
    require(parsed.format_version == 8 and parsed.native_contract == 1 and len(data) == NATIVE_FILE_SIZE
            and parsed.active_mask != 0 and len(parsed.native_recipes) == 6
            and len(parsed.legacy.tables) == 6 and len(parsed.legacy.icons) == 24,
            'Frozen native output lacks a complete active recipe and residual payload')
    project = Project.load(output / 'native-project.a7crproject')
    require(project.to_bin(format_version=8) == data,
            'Frozen native project does not recreate the exact BIN')
    try:
        project.to_bin(format_version=7)
    except ValueError:
        pass
    else:
        raise ValueError('Legacy export silently discarded a frozen native recipe')
    return {'native_export_format': 8, 'native_export_bytes': len(data),
            'native_export_sha256': digest(binary), 'native_active_mask': parsed.active_mask,
            'native_project_roundtrip_byte_exact': True,
            'native_legacy_downgrade_rejected': True}


def verify_absolute_outputs(output):
    """Recompute migration and both strength endpoints from actual app files."""
    output = Path(output)
    original = (output/'native-A7CR6.BIN').read_bytes()
    expected, migration = migrate_native_contract(original)
    binary = output/'absolute-A7CR6.BIN'
    data = binary.read_bytes()
    require(data == expected, 'Frozen absolute output changed values/assets or did not migrate its old v8')
    require(json.loads((output/'native-migration.json').read_text(encoding='utf-8')) == migration,
            'Frozen migration receipt differs from the actual old/new BIN pair')
    project = Project.load(output/'absolute-project.a7crproject')
    require(project.native_contract == 2 and project.to_bin() == data,
            'Frozen absolute project lost its contract or changed its BIN')
    previous = Project.load(output/'native-project.a7crproject')
    previous.migrate_native_contract()
    require(previous.slots == project.slots,
            'Frozen absolute project changed base recipes, assets or strength during migration')
    require(project.slots[0]['base_native_recipe'] is not None, 'The absolute strength fixture must have a native target')
    hashes = {}
    for label, strength in [('reset', 0), ('full', 1)]:
        changed = copy.deepcopy(project)
        changed.set_strength(0, strength)
        target = output/('absolute-'+label+'-A7CR6.BIN')
        raw = target.read_bytes()
        require(changed.to_bin() == raw and NativeBIN.parse(raw).native_contract == 2,
                'Frozen absolute strength endpoint or its explicit contract differs')
        if not strength:
            require(changed.slots[0]['native_recipe'] is None and changed.slots[0]['table'] == bytes(1215),
                    'Zero strength did not reset the recipe and residual together')
        else:
            require(NativeBIN.parse(raw).native_recipes[0] == project.slots[0]['base_native_recipe'],
                    'Full strength differs from the complete imported target integers')
        for version in (6, 7):
            try: changed.to_bin(format_version=version)
            except ValueError: pass
            else: raise ValueError('Legacy export discarded an absolute target, including at zero strength')
        hashes[label] = digest(target)
    return {'absolute_native_contract': 2, 'absolute_export_sha256': digest(binary),
            'absolute_migration_byte_exact': True, 'absolute_project_roundtrip_byte_exact': True,
            'absolute_strength_endpoints_verified': True, 'absolute_endpoint_sha256': hashes,
            'absolute_legacy_downgrade_rejected': True, 'capability_descriptor_issued': False}


def run_frozen(executable, evidence, *, platform_name, source_commit, source_dirty=False):
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=False)
    output = evidence / '中文 self-test output'
    environment = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'QT_QPA_PLATFORM', 'QT_PLUGIN_PATH', 'QML2_IMPORT_PATH'):
        environment.pop(name, None)
    environment['PATH'] = (os.pathsep.join([os.path.join(os.environ['SystemRoot'], 'System32'), os.environ['SystemRoot']])
                           if sys.platform == 'win32' else '/usr/bin:/bin:/usr/sbin:/sbin')
    with tempfile.TemporaryDirectory(prefix='binstudio-empty-cwd-') as empty:
        command([executable, '--self-test', '--output', output], evidence, 'frozen-self-test',
                timeout=180, env=environment, cwd=empty)
        report = json.loads((output / 'result.json').read_text(encoding='utf-8'))
        require(report.get('ok') is True and report.get('app_version') == VERSION,
                'Frozen GUI did not report this app version successfully')
        require(report.get('camera_io') is False and report.get('frozen') is True,
                'Self-test must be executed by the frozen, device-free application')
        require(report.get('qt_platform') == ('cocoa' if platform_name == 'macOS-arm64' else 'windows'),
                'Native window system plugin was not exercised')
        identity = report.get('build_info', {})
        require(identity.get('source_commit') == source_commit and identity.get('app_version') == VERSION
                and identity.get('platform') == platform_name and identity.get('source_dirty') is source_dirty
                and identity.get('camera_io') is False, 'Actual GUI source identity differs from the tested package')
        checks = report.get('checks', {})
        require(REQUIRED_GUI_CHECKS <= set(checks) and all(value is True for value in checks.values()),
                'Required actual GUI workflow checks are missing or failed')
        data = (output / 'A7CR6.BIN').read_bytes(); parsed = A7CR6.parse(data)
        require(parsed.format_version == 7 and len(parsed.tables) == 6 and len(parsed.icons) == 24,
                'Frozen app output is not a strict six-slot, four-view BIN')
        restored = Project.load(output / 'project.a7crproject')
        require(restored.to_bin(format_version=7) == data, 'Saved project and frozen BIN differ')
        native = {**verify_native_outputs(output), **verify_absolute_outputs(output)}
        from tools.sd_lut.native_bin import enable_profile21
        original = (output / 'absolute-A7CR6.BIN').read_bytes()
        profiled = (output / 'profile-A7CR6.BIN').read_bytes()
        prior = Project.load(output / 'absolute-project.a7crproject')
        prior.migrate_native_contract(profile21=True)
        recovered = Project.load(output / 'profile-project.a7crproject')
        require(profiled == enable_profile21(original)[0] == recovered.to_bin()
                and recovered.slots == prior.slots and recovered.native_contract == 3,
                'Profile-21 migration changed the authoring data or assets')
        native.update(profile21_export_sha256=digest(output/'profile-A7CR6.BIN'),
                      profile21_migration_byte_exact=True)
        with Image.open(output / 'gui.png') as screenshot:
            screenshot.load()
            require(screenshot.width >= 900 and screenshot.height >= 500, 'GUI screenshot is too small')
            require(len(screenshot.convert('RGB').getcolors(screenshot.width * screenshot.height) or []) > 40,
                    'GUI screenshot does not contain the rendered editor')
            dimensions = list(screenshot.size)
        before = snapshot(output)
        repeated = subprocess.run([str(executable), '--self-test', '--output', str(output)],
                                  cwd=empty, env=environment, capture_output=True, timeout=90)
        (evidence / 'existing-output.stdout.txt').write_bytes(repeated.stdout)
        (evidence / 'existing-output.stderr.txt').write_bytes(repeated.stderr)
        require(repeated.returncode == 2 and snapshot(output) == before,
                'Existing self-test evidence was overwritten or silently accepted')
    result = {'ok': True, 'source_commit': source_commit, 'gui_checks': checks,
              'frozen': True, 'build_info': identity, 'qt_platform': report['qt_platform'], 'screenshot_dimensions': dimensions,
              'export_format': parsed.format_version, 'export_bytes': len(data),
              'export_sha256': digest(output / 'A7CR6.BIN'), 'project_roundtrip_byte_exact': True,
              'existing_output_preserved': True, 'existing_output_exit_code': repeated.returncode,
              'empty_cwd_and_clean_environment': True,
              'camera_io': False, 'hardware_acceptance': 'pending'}
    result.update(native)
    save(evidence / 'result.json', result)
    return result


def windows_identity(executable, evidence, name):
    # pwsh -> Python -> powershell.exe otherwise inherits PS7 module locations.
    # Windows PowerShell must discover/import its own built-in modules instead.
    environment = {k:v for k,v in os.environ.items()
                   if k.casefold() not in ('psmodulepath', 'winpsmodulepath')}
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    require(powershell.is_file(), 'System Windows PowerShell is unavailable; signature verification cannot be skipped')
    environment['BINSTUDIO_VERIFY_EXE'] = str(Path(executable).resolve())
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=True)
    save(evidence / (name + '-identity-environment.json'), {
        'powershell_path': str(powershell),
        'removed_inherited_module_paths': {k:v for k,v in os.environ.items()
                                         if k.casefold() in ('psmodulepath', 'winpsmodulepath')},
        'execution_policy_scope': 'child process only', 'execution_policy': 'Bypass'})
    script = r"""$ErrorActionPreference='Stop'; $p=$env:BINSTUDIO_VERIFY_EXE;
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false);
[Console]::Error.WriteLine(('PowerShell={0}; PSHOME={1}; PSModulePath={2}' -f $PSVersionTable.PSVersion,$PSHOME,$env:PSModulePath));
$security=$PSHOME+'\Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1';
$utility=$PSHOME+'\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1';
Import-Module -Name $security -ErrorAction Stop;
Import-Module -Name $utility -ErrorAction Stop;
$c=Get-Command 'Microsoft.PowerShell.Security\Get-AuthenticodeSignature' -ErrorAction Stop;
$v=[System.Diagnostics.FileVersionInfo]::GetVersionInfo($p);
$s=Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $p -ErrorAction Stop;
[ordered]@{file_version=$v.FileVersion; product_name=$v.ProductName;
authenticode_status=$s.Status.ToString(); signer_present=($null -ne $s.SignerCertificate);
powershell_version=$PSVersionTable.PSVersion.ToString(); powershell_home=$PSHOME;
security_manifest=$security; security_module_name=$c.ModuleName; security_module_path=$c.Module.Path;
module_path=$env:PSModulePath;
process_execution_policy=(Microsoft.PowerShell.Security\Get-ExecutionPolicy -Scope Process).ToString();
effective_execution_policy=(Microsoft.PowerShell.Security\Get-ExecutionPolicy).ToString()} |
Microsoft.PowerShell.Utility\ConvertTo-Json -Compress"""
    captured = command([powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command', script],
                       evidence, name + '-identity', env=environment)
    report = json.loads(captured.stdout.decode('utf-8-sig'))
    require(report['file_version'] == VERSION and report['product_name'] == APP_NAME,
            'Actual Windows version resource differs')
    require(report['authenticode_status'] == 'NotSigned' and report['signer_present'] is False,
            'Expected explicit unsigned Windows release identity')
    require(report['powershell_version'].startswith('5.1.')
            and Path(report['powershell_home']) == powershell.parent
            and report['security_module_name'] == 'Microsoft.PowerShell.Security'
            and report['process_execution_policy'] == 'Bypass',
            'Windows signature probe did not use the requested system PowerShell environment')
    return report


def verify(app, output, *, source_commit, dmg=None):
    app = Path(app).resolve(); output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    is_mac = sys.platform == 'darwin'
    require(is_mac or sys.platform == 'win32', 'Package verification requires native macOS or Windows')
    require(platform.machine() == 'arm64' if is_mac else platform.machine().lower() in ('amd64', 'x86_64'),
            'Wrong native host architecture')
    label = 'macOS-arm64' if is_mac else 'Windows-x64'
    executable = app / 'Contents/MacOS' / APP_NAME if is_mac else app / (APP_NAME + '.exe')
    require(executable.is_file(), 'Frozen GUI executable is missing')
    build_infos = [p for p in app.rglob('build-info.json') if p.is_file() and p.parent.name == 'bin_studio']
    require(len(build_infos) == 1, 'Expected one package source identity resource')
    identity = json.loads(build_infos[0].read_text(encoding='utf-8'))
    require(identity['source_commit'] == source_commit and identity['app_version'] == VERSION and identity.get('platform') == label
            and identity.get('camera_io') is False and type(identity.get('source_dirty')) is bool,
            'Bundled source identity differs')
    require(not any(p.name.upper() == 'BODYDATA.DAT' for p in app.rglob('*')), 'Unrelated firmware must not be bundled')
    inventory = snapshot(app); binaries = []
    if is_mac:
        plist = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        require(plist.get('CFBundleIdentifier') == 'local.a7cr.binstudio'
                and plist.get('A7CRBINStudioVersion') == VERSION
                and plist.get('CFBundleShortVersionString') == MAC_SHORT_VERSION
                and plist.get('CFBundleVersion') == MAC_BUILD_VERSION, 'Bundle identity differs')
        command(['/usr/bin/codesign', '--verify', '--deep', '--strict', app], output, 'signature-verify')
        signature = command(['/usr/bin/codesign', '--display', '--verbose=4', app], output, 'signature-display')
        require(b'Signature=adhoc' in signature.stderr, 'Expected explicit ad-hoc signature')
    for name, row in inventory.items():
        if row['type'] != 'file':
            continue
        path = app / name
        if is_mac:
            with path.open('rb') as stream:
                magic = stream.read(4)
            if magic not in MACHO_MAGICS:
                continue
            arches = subprocess.check_output(['/usr/bin/lipo', '-archs', path], text=True).split()
            require(arches == ['arm64'], f'Non-native Mach-O in package: {name}: {arches}')
            linked = subprocess.check_output(['/usr/bin/otool', '-L', path], text=True)
            for line in linked.splitlines()[1:]:
                dep = line.strip().split(' (', 1)[0]
                require(not dep or dep.startswith(('/System/Library/', '/usr/lib/', '@rpath/', '@loader_path/', '@executable_path/')),
                        f'Unbundled library dependency: {name}: {dep}')
        else:
            if path.suffix.lower() not in ('.exe', '.dll', '.pyd'):
                continue
            require(pe_machine(path) == 0x8664, 'Non-AMD64 binary in application: ' + name)
        binaries.append({'path': name, 'architecture': 'arm64' if is_mac else 'AMD64', 'sha256': row['sha256']})
    require(len(binaries) >= 10, 'Expected Python, Qt, NumPy and SciPy native runtime binaries')
    save(output / 'package-manifest.json', inventory); save(output / 'host-binaries.json', binaries)
    frozen = run_frozen(executable, output / 'frozen', platform_name=label, source_commit=source_commit,
                        source_dirty=identity['source_dirty'])
    result = {'ok': True, 'version': VERSION, 'platform': label, 'source_commit': source_commit,
              'source_dirty': identity['source_dirty'], 'native_runtime_files': len(binaries),
              'frozen_workflow': frozen, 'camera_io': False, 'hardware_acceptance': 'pending',
              'developer_id_signed': False, 'apple_notarized': False, 'authenticode_signed': False,
              'dmg_verified': False, 'dmg_application_byte_exact': False}
    if not is_mac:
        result['windows_identity'] = windows_identity(executable, output, 'application')
    if dmg is not None:
        require(is_mac, 'DMG verification requires macOS')
        command(['/usr/bin/hdiutil', 'verify', dmg], output, 'dmg-verify', timeout=600)
        with tempfile.TemporaryDirectory(prefix='binstudio-dmg-check-') as temporary:
            mount = Path(temporary) / 'volume'; mount.mkdir(); attached = False
            try:
                command(['/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen',
                         '-mountpoint', mount, dmg], output, 'dmg-attach')
                attached = True
                require(snapshot(mount / app.name) == inventory, 'Mounted DMG app differs from inspected app')
                require((mount / 'Applications').is_symlink()
                        and os.readlink(mount / 'Applications') == '/Applications', 'DMG Applications link differs')
            finally:
                if attached:
                    command(['/usr/bin/hdiutil', 'detach', mount], output, 'dmg-detach')
        result.update(dmg_verified=True, dmg_application_byte_exact=True)
    save(output / 'result.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--dmg', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.app, args.output, source_commit=args.source_commit, dmg=args.dmg), indent=2))
