"""Execute the actual 2.70 editor package and inspect its native runtime."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import plistlib
import subprocess
import sys
import tempfile

from recipe_studio_release import (
    APP_NAME, VERSION, MAC_SHORT_VERSION, MAC_BUILD_VERSION, REQUIRED_GUI_CHECKS,
    ROOT, TARGET_FIRMWARE, BIN_VERSION, NATIVE_CONTRACT,
    command, digest, pe_machine, require, save, snapshot,
)
sys.path.insert(0, str(ROOT))
from tools.sd_lut.native_bin_v9 import NativeBIN9, FILE_SIZE
from PIL import Image

MACHO_MAGICS = {b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf',
                b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca',
                b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca'}


def verify_outputs(output):
    from recipe_studio.project import Project
    from tools.native_recipe.cp_pack import compile_pack_records, PACK_BYTES
    output = Path(output)
    raw = (output/'A7CR6.BIN').read_bytes()
    parsed = NativeBIN9.parse(raw)
    require(len(raw) == FILE_SIZE and parsed.format_version == BIN_VERSION
            and parsed.native_contract == NATIVE_CONTRACT and parsed.active_mask == 63
            and len(parsed.icons) == 24, 'Frozen output does not contain six complete new recipes')
    project = Project.load(output/'project.a7crrecipe')
    require(project.to_bin() == raw, 'Frozen project does not reproduce the exact BIN')
    reset_raw = (output/'reset-A7CR6.BIN').read_bytes()
    reset = NativeBIN9.parse(reset_raw)
    require(reset.native_recipes[0] is None and reset.residuals[0] == bytes(1215)
            and reset.active_mask == 62, 'Whole recipe reset did not clear native and residual together')
    require(reset.native_recipes[1:] == parsed.native_recipes[1:]
            and reset.residuals[1:] == parsed.residuals[1:]
            and reset.long_names == parsed.long_names and reset.short_codes == parsed.short_codes
            and [x['payload'] for x in reset.icons] == [x['payload'] for x in parsed.icons],
            'Reset changed another slot or its labels')
    restored = (output/'restored-A7CR6.BIN').read_bytes()
    require(restored == raw, 'Reopened project did not restore the complete recipe and residual exactly')
    experimental_raw = (output/'experimental-A7CR6.BIN').read_bytes()
    experimental = NativeBIN9.parse(experimental_raw)
    experimental_project = Project.load(output/'experimental-project.a7crrecipe')
    require(experimental_project.to_bin() == experimental_raw
            and experimental.active_mask == 63,
            'Experimental fitted project does not preserve its complete BIN')
    experimental_report = experimental_project.slots[0]['fit_report']
    require(experimental_report.get('export_class') == 'experimental-recipe'
            and experimental_report.get('native_fit_export_eligible') is False
            and experimental_report.get('actual_camera_accuracy_verified') is False
            and experimental_report.get('model_intake', {}).get('model_validated') is False
            and set(experimental_report.get('metrics_by_split', {})) == {'train', 'selection', 'holdout'}
            and experimental_report.get('fit', {}).get('holdout_used_for_selection') is False,
            'Experimental model scope or independent holdout record changed')
    fixture = json.loads((ROOT/'tests/fixtures/native-source.json').read_text(encoding='utf-8'))
    pack, pack_report = compile_pack_records([bytes.fromhex(r['raw_hex']) for r in fixture['templates']],
        bytes.fromhex(fixture['table_routes']['raw_hex']), parsed.native_recipes,
        parsed.residuals, contract=NATIVE_CONTRACT)
    require(len(pack) == PACK_BYTES and pack[:8] == b'A7NRRUN4',
            'Frozen BIN does not compile to the strict new CP contract')
    (output/'verified-native-pack.bin').write_bytes(pack)
    save(output/'verified-native-pack.json', pack_report)
    return dict(bin_version=BIN_VERSION, native_contract=NATIVE_CONTRACT,
        target_firmware=TARGET_FIRMWARE, export_bytes=len(raw),
        export_sha256=digest(output/'A7CR6.BIN'), native_active_mask=parsed.active_mask,
        reset_sha256=digest(output/'reset-A7CR6.BIN'),
        restored_sha256=digest(output/'restored-A7CR6.BIN'),
        compiled_pack_sha256=digest(output/'verified-native-pack.bin'),
        experimental_bin_sha256=digest(output/'experimental-A7CR6.BIN'),
        experimental_project_roundtrip_byte_exact=True,
        project_roundtrip_byte_exact=True, whole_recipe_reset_restore=True,
        camera_accuracy_verified=False)


def run_frozen(executable, evidence, *, platform_name, source_commit, source_dirty=False):
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=False)
    output = evidence/'中文 self-test output'
    environment = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'QT_QPA_PLATFORM',
                 'QT_PLUGIN_PATH', 'QML2_IMPORT_PATH'):
        environment.pop(name, None)
    environment['PATH'] = (os.pathsep.join([
        os.path.join(os.environ['SystemRoot'], 'System32'), os.environ['SystemRoot']])
        if sys.platform == 'win32' else '/usr/bin:/bin:/usr/sbin:/sbin')
    with tempfile.TemporaryDirectory(prefix='recipe-studio-empty-cwd-') as empty:
        command([executable, '--self-test', '--output', output], evidence, 'frozen-self-test',
                timeout=300, env=environment, cwd=empty)
        report = json.loads((output/'result.json').read_text(encoding='utf-8'))
        require(report.get('ok') is True and report.get('app_version') == VERSION
                and report.get('frozen') is True and report.get('camera_io') is False,
                'Actual frozen editor did not complete its workflow')
        require(report.get('qt_platform') == ('cocoa' if platform_name == 'macOS-arm64' else 'windows'),
                'The native window-system plugin was not exercised')
        identity = report.get('build_info', {})
        require(identity.get('source_commit') == source_commit
                and identity.get('app_version') == VERSION
                and identity.get('platform') == platform_name
                and identity.get('source_dirty') is source_dirty
                and identity.get('camera_io') is False
                and identity.get('target_firmware') == TARGET_FIRMWARE
                and identity.get('bin_version') == BIN_VERSION
                and identity.get('native_contract') == NATIVE_CONTRACT,
                'Frozen editor source or target identity differs')
        checks = report.get('checks', {})
        require(REQUIRED_GUI_CHECKS <= set(checks) and all(v is True for v in checks.values()),
                'Required actual GUI checks are missing or failed')
        outputs = verify_outputs(output)
        with Image.open(output/'gui.png') as screenshot:
            screenshot.load()
            require(screenshot.width >= 900 and screenshot.height >= 500,
                    'GUI screenshot does not show the full editor')
            require(len(screenshot.convert('RGB').getcolors(screenshot.width*screenshot.height) or []) > 40,
                    'GUI screenshot is not a rendered editor')
            dimensions = list(screenshot.size)
        before = snapshot(output)
        repeated = subprocess.run([str(executable), '--self-test', '--output', str(output)],
            cwd=empty, env=environment, capture_output=True, timeout=90)
        (evidence/'existing-output.stdout.txt').write_bytes(repeated.stdout)
        (evidence/'existing-output.stderr.txt').write_bytes(repeated.stderr)
        require(repeated.returncode == 2 and snapshot(output) == before,
                'Self-test overwrote existing output or silently accepted it')
    result = dict(ok=True, source_commit=source_commit, gui_checks=checks,
        frozen=True, build_info=identity, qt_platform=report['qt_platform'],
        screenshot_dimensions=dimensions, existing_output_preserved=True,
        existing_output_exit_code=repeated.returncode, empty_cwd_and_clean_environment=True,
        camera_io=False, hardware_acceptance='pending', **outputs)
    save(evidence/'result.json', result)
    return result


def windows_identity(executable, evidence, name):
    # pwsh -> Python -> powershell.exe otherwise inherits PS7 module locations.
    # Windows PowerShell must discover/import its own built-in modules instead.
    environment = {k:v for k,v in os.environ.items()
                   if k.casefold() not in ('psmodulepath', 'winpsmodulepath')}
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    require(powershell.is_file(), 'System Windows PowerShell is unavailable; signature verification cannot be skipped')
    environment['RECIPESTUDIO_VERIFY_EXE'] = str(Path(executable).resolve())
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=True)
    save(evidence / (name + '-identity-environment.json'), {
        'powershell_path': str(powershell),
        'removed_inherited_module_paths': {k:v for k,v in os.environ.items()
                                         if k.casefold() in ('psmodulepath', 'winpsmodulepath')},
        'execution_policy_scope': 'child process only', 'execution_policy': 'Bypass'})
    script = r"""$ErrorActionPreference='Stop'; $p=$env:RECIPESTUDIO_VERIFY_EXE;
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
    build_infos = [p for p in app.rglob('build-info.json') if p.is_file() and p.parent.name == 'recipe_studio']
    require(len(build_infos) == 1, 'Expected one package source identity resource')
    identity = json.loads(build_infos[0].read_text(encoding='utf-8'))
    require(identity['source_commit'] == source_commit and identity['app_version'] == VERSION and identity.get('platform') == label
            and identity.get('camera_io') is False and type(identity.get('source_dirty')) is bool,
            'Bundled source identity differs')
    require(not any(p.name.upper() == 'BODYDATA.DAT' for p in app.rglob('*')), 'Unrelated firmware must not be bundled')
    inventory = snapshot(app); binaries = []
    if is_mac:
        plist = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        require(plist.get('CFBundleIdentifier') == 'local.a7cr.recipestudio'
                and plist.get('A7CRRecipeStudioVersion') == VERSION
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
