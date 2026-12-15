"""Execute the actual rear-display research application package and inspect its native runtime."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import subprocess
import sys
import tempfile

from display_studio_release import (
    APP_NAME, VERSION, MAC_SHORT_VERSION, MAC_BUILD_VERSION, MAC_MINIMUM_VERSION, REQUIRED_GUI_CHECKS,
    ROOT, REQUIRED_NATIVE_CHECKS,
    command, digest, native_fixtures, pe_machine, require, save, snapshot,
)
sys.path.insert(0, str(ROOT))
from PIL import Image

MACHO_MAGICS = {b'\xfe\xed\xfa\xce', b'\xce\xfa\xed\xfe', b'\xfe\xed\xfa\xcf',
                b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca',
                b'\xca\xfe\xba\xbf', b'\xbf\xba\xfe\xca'}

NATIVE_OUTPUT_PATHS = {
    'project': 'project.a7crdisplay', 'candidate': 'candidate/cpapp-display-research.bin',
    'restoration': 'candidate/RESTORE.json', 'report': 'candidate/REPORT.json',
    'restored': 'cpapp-restored.bin',
}


def frozen_environment():
    environment = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'QT_QPA_PLATFORM',
                 'QT_PLUGIN_PATH', 'QML2_IMPORT_PATH'):
        environment.pop(name, None)
    environment['PATH'] = (os.pathsep.join([
        os.path.join(os.environ['SystemRoot'], 'System32'), os.environ['SystemRoot']])
        if sys.platform == 'win32' else '/usr/bin:/bin:/usr/sbin:/sbin')
    return environment


def verify_native_outputs(output, fixtures):
    """Rebuild from pinned original inputs, then restore actual GUI output independently."""
    from display_studio.project import Project, strict_json_loads
    from tools.display_calibration.candidate import build_candidate, restore_candidate
    output, fixtures = Path(output), Path(fixtures)
    inputs = native_fixtures(fixtures)
    project = Project.load(output/NATIVE_OUTPUT_PATHS['project'])
    cp, ap = (fixtures/name for name in ('cpapp-b.bin', 'appFw.so'))
    expected = build_candidate(cp.read_bytes(), ap.read_bytes(), project.parameters, enabled=True)
    actual = (output/NATIVE_OUTPUT_PATHS['candidate']).read_bytes()
    restoration = strict_json_loads((output/NATIVE_OUTPUT_PATHS['restoration']).read_bytes())
    report = strict_json_loads((output/NATIVE_OUTPUT_PATHS['report']).read_bytes())
    require(actual == expected['image'] and restoration == expected['restoration'] and report == expected['report'],
            'GUI candidate differs from an independent rebuild of the exact project and firmware')
    restored = restore_candidate(actual, restoration)
    require(restored == cp.read_bytes() == (output/NATIVE_OUTPUT_PATHS['restored']).read_bytes(),
            'Candidate restoration is not byte-exact to the pinned original CP')
    self_report = strict_json_loads((output/'result.native.json').read_bytes())
    source = {'firmware': '2.70', 'cp': inputs['files']['cpapp-b.bin'], 'ap': inputs['files']['appFw.so']}
    outputs = {key: {'path': name, 'bytes': (output/name).stat().st_size, 'sha256': digest(output/name)}
               for key, name in NATIVE_OUTPUT_PATHS.items()}
    require(self_report.get('inputs') == source and self_report.get('outputs') == outputs
            and self_report.get('candidate_report') == report and self_report.get('restoration_record') == restoration,
            'Actual native output identities differ from the self-test record')
    return dict(inputs=source, outputs=outputs, candidate_report=report,
                restoration_record=restoration, project=project.to_dict(),
                independently_rebuilt=True, restored_cp_byte_exact=True,
                actual_camera_accuracy_verified=False)


def run_native_frozen(executable, evidence, *, fixtures, platform_name, source_commit, source_dirty=False):
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=False)
    before_inputs = native_fixtures(fixtures)
    output = evidence/'中文 native output'
    argv = [executable, '--self-test-native', '--cp', Path(fixtures)/'cpapp-b.bin',
            '--ap', Path(fixtures)/'appFw.so', '--output', output]
    environment = frozen_environment()
    with tempfile.TemporaryDirectory(prefix='display-native-empty-cwd-') as empty:
        command(argv, evidence, 'frozen-native-self-test', timeout=300, env=environment, cwd=empty)
        from display_studio.project import strict_json_loads
        report = strict_json_loads((output/'result.native.json').read_bytes())
        checks = report.get('native_checks', {})
        require(report.get('ok') is True and report.get('app_version') == VERSION
                and report.get('frozen') is True and report.get('camera_io') is False
                and report.get('hardware_acceptance') == 'pending'
                and report.get('actual_camera_accuracy_verified') is False
                and set(checks) == REQUIRED_NATIVE_CHECKS and all(v is True for v in checks.values()),
                'Frozen native candidate GUI checks are incomplete')
        require(report.get('qt_platform') == ('cocoa' if platform_name == 'macOS-arm64' else 'windows'),
                'Native candidate workflow did not exercise the real window-system plugin')
        identity = report.get('build_info', {})
        require(identity.get('source_commit') == source_commit and identity.get('source_dirty') is source_dirty
                and identity.get('platform') == platform_name and identity.get('app_version') == VERSION
                and identity.get('target_model') == 'ILCE-7CR' and identity.get('target_display') == 'rear-lcd'
                and identity.get('camera_io') is False and identity.get('research_build') is True,
                'Native candidate app identity differs')
        verified = verify_native_outputs(output, fixtures)
        with Image.open(output/'gui-native.png') as screenshot:
            screenshot.load()
            require(screenshot.width >= 900 and screenshot.height >= 500
                    and len(screenshot.convert('RGB').getcolors(screenshot.width*screenshot.height) or []) > 40,
                    'Native candidate GUI screenshot is incomplete')
            dimensions = list(screenshot.size)
        before = snapshot(output)
        repeated = subprocess.run(list(map(str, argv)), cwd=empty, env=environment,
                                  capture_output=True, timeout=90)
        (evidence/'existing-native-output.stdout.txt').write_bytes(repeated.stdout)
        (evidence/'existing-native-output.stderr.txt').write_bytes(repeated.stderr)
        require(repeated.returncode == 2 and snapshot(output) == before,
                'Native GUI self-test did not preserve existing output')
    require(native_fixtures(fixtures) == before_inputs, 'Native GUI workflow modified the original inputs')
    result = dict(ok=True, source_commit=source_commit, native_checks=checks, frozen=True,
                  build_info=identity, qt_platform=report['qt_platform'], screenshot_dimensions=dimensions,
                  existing_output_preserved=True, existing_output_exit_code=2,
                  empty_cwd_and_clean_environment=True, camera_io=False,
                  hardware_acceptance='pending', **verified)
    save(evidence/'result.json', result)
    return result


def verify_outputs(output):
    from display_studio.project import Project, strict_json_loads
    from display_studio.measurements import load_csv, compare_measurements
    from display_studio.patches import verify_patch_manifest
    output = Path(output)
    project = Project.load(output/'project.a7crdisplay')
    document = project.to_dict()
    require(document['payload']['target'] == {'model': 'ILCE-7CR', 'surface': 'rear-lcd'}
            and document['payload']['verification']['hardware_verified'] is False,
            'Project target or evidence scope differs')
    with tempfile.TemporaryDirectory(prefix='display-project-roundtrip-') as temporary:
        rebuilt = Path(temporary)/'roundtrip.a7crdisplay'
        project.save(rebuilt)
        require(rebuilt.read_bytes() == (output/'project.a7crdisplay').read_bytes(),
                'Frozen project does not reserialize byte-for-byte')
    before = load_csv(output/'before.csv', source_kind='synthetic')
    after = load_csv(output/'after.csv', source_kind='synthetic')
    recomputed = compare_measurements(before, after)
    recomputed['display_studio_context'] = {
        'title': project.title, 'parameters': project.parameters,
        'scope': 'offline_preview', 'applied_to_device': False,
        'display_target': 'rear-lcd', 'actual_camera_accuracy_verified': False,
        'hardware_acceptance': 'pending',
    }
    archived = strict_json_loads((output/'comparison.json').read_bytes())
    require(recomputed == archived, 'Archived comparison differs from independently evaluated CSV input')
    manifest = verify_patch_manifest(output/'patches')
    require(manifest['preset'] == 'standard30' and len(manifest['patches']) == 30,
            'Expected the complete standard reference set')
    patch_files = sorted(p for p in (output/'patches').iterdir() if p.suffix.lower() in ('.png', '.jpg', '.jpeg'))
    require(len(patch_files) == 60, 'Expected PNG and JPEG for thirty test patches')
    for path in patch_files:
        with Image.open(path) as patch:
            patch.load()
            require(patch.mode == 'RGB' and patch.size == (640, 480), 'Patch raster differs')
    return dict(project_sha256=digest(output/'project.a7crdisplay'),
        before_sha256=digest(output/'before.csv'), after_sha256=digest(output/'after.csv'),
        comparison_sha256=digest(output/'comparison.json'),
        patch_manifest_sha256=digest(output/'patches/manifest.json'),
        patch_count=30, measurements_independently_recomputed=True,
        project_roundtrip_verified=True, camera_accuracy_verified=False)


def run_frozen(executable, evidence, *, platform_name, source_commit, source_dirty=False):
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=False)
    output = evidence/'中文 self-test output'
    environment = frozen_environment()
    with tempfile.TemporaryDirectory(prefix='display-studio-empty-cwd-') as empty:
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
                and identity.get('target_model') == 'ILCE-7CR'
                and identity.get('target_display') == 'rear-lcd'
                and identity.get('research_build') is True,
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
    environment['DISPLAYSTUDIO_VERIFY_EXE'] = str(Path(executable).resolve())
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=True)
    save(evidence / (name + '-identity-environment.json'), {
        'powershell_path': str(powershell),
        'removed_inherited_module_paths': {k:v for k,v in os.environ.items()
                                         if k.casefold() in ('psmodulepath', 'winpsmodulepath')},
        'execution_policy_scope': 'child process only', 'execution_policy': 'Bypass'})
    script = r"""$ErrorActionPreference='Stop'; $p=$env:DISPLAYSTUDIO_VERIFY_EXE;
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


def verify(app, output, *, source_commit, fixtures, dmg=None):
    app = Path(app).resolve(); output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    is_mac = sys.platform == 'darwin'
    require(is_mac or sys.platform == 'win32', 'Package verification requires native macOS or Windows')
    require(platform.machine() == 'arm64' if is_mac else platform.machine().lower() in ('amd64', 'x86_64'),
            'Wrong native host architecture')
    label = 'macOS-arm64' if is_mac else 'Windows-x64'
    executable = app / 'Contents/MacOS' / APP_NAME if is_mac else app / (APP_NAME + '.exe')
    require(executable.is_file(), 'Frozen GUI executable is missing')
    build_infos = [p for p in app.rglob('build-info.json') if p.is_file() and p.parent.name == 'display_studio']
    require(len(build_infos) == 1, 'Expected one package source identity resource')
    identity = json.loads(build_infos[0].read_text(encoding='utf-8'))
    require(identity['source_commit'] == source_commit and identity['app_version'] == VERSION and identity.get('platform') == label
            and identity.get('camera_io') is False and type(identity.get('source_dirty')) is bool,
            'Bundled source identity differs')
    require(not any(p.name.upper() == 'BODYDATA.DAT' for p in app.rglob('*')), 'Unrelated firmware must not be bundled')
    inventory = snapshot(app); binaries = []
    if is_mac:
        plist = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        require(plist.get('CFBundleIdentifier') == 'local.a7cr.displaystudio'
                and plist.get('A7CRDisplayStudioVersion') == VERSION
                and plist.get('CFBundleShortVersionString') == MAC_SHORT_VERSION
                and plist.get('CFBundleVersion') == MAC_BUILD_VERSION
                and plist.get('LSMinimumSystemVersion') == MAC_MINIMUM_VERSION, 'Bundle identity differs')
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
            loads = subprocess.check_output(['/usr/bin/otool', '-l', path], text=True)
            minimums = re.findall(r'\bminos\s+([\d.]+)', loads)
            minimums += re.findall(r'cmd LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version ([\d.]+)', loads)
            def version_tuple(value):
                return tuple(map(int, (value.split('.')+['0','0'])[:3]))
            require(minimums and all(version_tuple(v) <= version_tuple(MAC_MINIMUM_VERSION) for v in minimums),
                    'Bundled library requires a newer macOS than the application declares: '+name)
            linked = subprocess.check_output(['/usr/bin/otool', '-L', path], text=True)
            for line in linked.splitlines()[1:]:
                dep = line.strip().split(' (', 1)[0]
                require(not dep or dep.startswith(('/System/Library/', '/usr/lib/', '@rpath/', '@loader_path/', '@executable_path/')),
                        f'Unbundled library dependency: {name}: {dep}')
        else:
            if path.suffix.lower() not in ('.exe', '.dll', '.pyd'):
                continue
            require(pe_machine(path) == 0x8664, 'Non-AMD64 binary in application: ' + name)
        binaries.append({'path': name, 'architecture': 'arm64' if is_mac else 'AMD64', 'sha256': row['sha256'],
                         **({'minimum_macos': minimums} if is_mac else {})})
    require(len(binaries) >= 10, 'Expected bundled Python, Qt and colour mathematics runtime binaries')
    save(output / 'package-manifest.json', inventory); save(output / 'host-binaries.json', binaries)
    frozen = run_frozen(executable, output / 'frozen', platform_name=label, source_commit=source_commit,
                        source_dirty=identity['source_dirty'])
    native = run_native_frozen(executable, output/'native', fixtures=fixtures,
                              platform_name=label, source_commit=source_commit,
                              source_dirty=identity['source_dirty'])
    result = {'ok': True, 'version': VERSION, 'platform': label, 'source_commit': source_commit,
              'source_dirty': identity['source_dirty'], 'native_runtime_files': len(binaries),
              'frozen_workflow': frozen, 'native_candidate_workflow': native,
              'camera_io': False, 'hardware_acceptance': 'pending',
              'developer_id_signed': False, 'apple_notarized': False, 'authenticode_signed': False,
              'dmg_verified': False, 'dmg_application_byte_exact': False}
    if not is_mac:
        result['windows_identity'] = windows_identity(executable, output, 'application')
    if dmg is not None:
        require(is_mac, 'DMG verification requires macOS')
        tested_dmg = {'bytes': Path(dmg).stat().st_size, 'sha256': digest(dmg)}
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
        require(tested_dmg == {'bytes': Path(dmg).stat().st_size, 'sha256': digest(dmg)},
                'DMG bytes changed during native package verification')
        result.update(dmg_verified=True, dmg_application_byte_exact=True, tested_dmg=tested_dmg)
    save(output / 'result.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--firmware-fixtures', required=True, type=Path)
    parser.add_argument('--dmg', type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.app, args.output, source_commit=args.source_commit,
                           fixtures=args.firmware_fixtures, dmg=args.dmg), indent=2))
