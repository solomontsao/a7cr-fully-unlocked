"""Build identity for the independent A7CR rear-display research application."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
from pathlib import Path, PurePosixPath
import subprocess
import xml.etree.ElementTree as ET

from bin_studio_release import (
    ROOT, RUNTIME_DISTRIBUTIONS, command, digest, junit_result,
    nsis_literal, nsis_manifests, pe_machine, require, save, snapshot,
    source_identity, source_test_environment, zip_files,
)

VERSION = '1.0.0-rc1'
WINDOWS_VERSION = (1, 0, 0, 1)
MAC_SHORT_VERSION = '1.0.0'
MAC_BUILD_VERSION = '1.0.1'
MAC_MINIMUM_VERSION = '15.0'
APP_NAME = 'A7CR Display Studio'
BUNDLE_ID = 'local.a7cr.displaystudio'
TAG = 'display-studio-v' + VERSION
REPOSITORY = 'solomontsao/a7cr-fully-unlocked'
DOCS = ('DISPLAY-STUDIO.zh-CN.md', 'DISPLAY-STUDIO-BUILD.zh-CN.md',
        'DISPLAY-STUDIO-RESEARCH.zh-CN.md', 'DISPLAY-STUDIO-RUNTIME.zh-CN.md')
REQUIRED_GUI_CHECKS = {
    'window_created', 'rear_lcd_target_visible', 'neutral_preview_identity',
    'parameters_edited', 'project_saved_and_reopened', 'patches_generated',
    'measurements_compared', 'report_exported', 'invalid_input_rejected',
    'existing_output_preserved', 'offline_scope_visible', 'screenshot_saved',
    'firmware_identity_panel_readonly',
}
REQUIRED_NATIVE_CHECKS = {
    'window_created', 'firmware_pair_verified', 'candidate_exported_via_gui',
    'candidate_inputs_preserved', 'candidate_report_bound', 'project_parameters_preserved',
    'restored_via_gui', 'restored_cp_byte_exact', 'existing_outputs_preserved',
    'corrupt_candidate_rejected', 'research_scope_visible', 'screenshot_saved',
}


def included_source(name):
    return (
        name.startswith(('display_studio/', 'tools/display_calibration/', 'licenses/display-studio/'))
        or name.startswith(('engine/vendor/fwtool/archive/', 'engine/vendor/fwtool/io/',
                            'engine/vendor/fwtool/util/', 'engine/vendor/fwtool/lz77/'))
        or name.startswith(('tests/test_display_', 'tests/research/test_display_')) and name.endswith('.py')
        or name.startswith('scripts/') and 'display_studio' in Path(name).name
        or name.startswith(('docs/DISPLAY-STUDIO', 'docs/examples/display/'))
        or name.startswith('research/display-calibration/')
        or name in {
            'requirements-display-core.txt', 'requirements-display-studio.txt',
            'requirements-display-studio-build.txt',
            'requirements-display-fixtures.txt',
            '.github/workflows/display-studio.yml', '.github/workflows/publish-display-studio.yml',
            'scripts/bin_studio_release.py', 'scripts/fetch_bin_studio_inputs.py',
            'bin_studio/LICENSE.txt', 'tests/conftest.py', 'tests/__init__.py',
            'tools/__init__.py', 'requirements-display-research.txt', 'LICENSE', '.gitignore',
            'research/sd-lut/2.70/cp_components.json',
            'scripts/extract_sd_firmware.py', 'scripts/audit_firmware_270.py',
            'engine/firmware.py', 'engine/vendor/fwtool/__init__.py',
            'assets/sony-original-public.pem', 'assets/updater-research-pub.pem',
            'licenses/LICENSE.GPL3', 'licenses/NOTICE.txt', 'licenses/pycryptodomex/LICENSE.rst',
        }
    )


def source_test_files(paths):
    return sorted(name for name in paths if name.startswith('tests/test_display_')
                  and name.endswith('.py'))


def checked_research_cases(raw, group):
    """Require every collected case from this fixed release, not just a count."""
    pinned = json.loads((ROOT/'research/display-calibration/ci-test-cases.json').read_bytes())
    require(pinned.get('schema') == 'a7cr-display-fixed-ci-cases/1' and pinned.get('firmware') == '2.70'
            and group in ('audit', 'replay'), 'Invalid research case manifest')
    expected = pinned['groups'][group]['cases']
    root = ET.fromstring(raw)
    actual = []
    for case in root.iter('testcase'):
        module, name = case.get('classname', ''), case.get('name', '')
        stem = module.rsplit('.', 1)[-1]
        require(module in (stem, 'tests.'+stem, 'tests.research.'+stem), 'Unexpected research test module identity')
        actual.append({'module': stem, 'name': name})
    actual.sort(key=lambda row: (row['module'], row['name']))
    require(len(expected) == {'audit': 4, 'replay': 62}[group] and actual == expected,
            'Research case identities differ from the complete fixed collection')
    return actual


def source_manifest():
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    result = {}
    for name in sorted(p for p in paths if p and included_source(p)):
        path = ROOT / name
        require(path.is_file() and not path.is_symlink(), 'Source is not a regular file: ' + name)
        raw = path.read_bytes()
        result[name] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            git_blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest())
    required = ('display_studio/__main__.py', 'display_studio/project.py',
                'display_studio/color.py', 'scripts/display_studio_entry.py')
    require(all(p in result for p in required), 'The display application must be tracked')
    return result


def distribution_licenses(destination):
    destination = Path(destination); destination.mkdir(parents=True, exist_ok=False)
    result = {}
    for name in RUNTIME_DISTRIBUTIONS + ('pyinstaller',):
        distribution = importlib.metadata.distribution(name)
        files = []
        for member in distribution.files or []:
            relative = str(member).replace('\\', '/')
            if not any(word in relative.lower() for word in ('license', 'copying')):
                continue
            require(not PurePosixPath(relative).is_absolute() and '..' not in PurePosixPath(relative).parts,
                    'Dependency license path is not contained in its distribution')
            source = Path(distribution.locate_file(member))
            if source.is_file():
                target = destination/name/relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes()); files.append(target.relative_to(destination).as_posix())
        require(files or name in ('PySide6-Essentials', 'shiboken6'), 'Runtime license missing: '+name)
        result[name] = {'version': distribution.version,
                        'license_expression': distribution.metadata.get('License-Expression'), 'files': files}
    for path in (ROOT/'licenses/display-studio').rglob('*'):
        if path.is_file():
            target = destination/'upstream-notices'/path.relative_to(ROOT/'licenses/display-studio')
            target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(path.read_bytes())
    require((destination/'upstream-notices/Python-3.12-LICENSE.txt').is_file()
            and (destination/'upstream-notices/Qt6-LICENSES.txt').is_file()
            and (destination/'upstream-notices/NOTICE.md').is_file(),
            'Version-specific Display Studio dependency notices are missing')
    (destination/'A7CR-Display-Studio-LICENSE.txt').write_bytes((ROOT/'display_studio/LICENSE.txt').read_bytes())
    (destination/'Shared-build-helper-LICENSE.txt').write_bytes((ROOT/'bin_studio/LICENSE.txt').read_bytes())
    save(destination/'DEPENDENCIES.json', result)
    return result


def native_fixtures(directory):
    from display_studio.project import strict_json_loads
    from tools.display_calibration.evidence import inspect_firmware
    directory = Path(directory)
    cp, ap = directory/'cpapp-b.bin', directory/'appFw.so'
    require(all(path.is_file() and not path.is_symlink() for path in (cp, ap)),
            'Exact regular CP/AP inputs are required for native candidate verification')
    identity = inspect_firmware(cp.read_bytes(), ap.read_bytes())
    require(identity['firmware'] == '2.70', 'The packaged application acceptance fixture is firmware 2.70')
    report = strict_json_loads((directory/'fixtures.json').read_bytes())
    require(report.get('schema') == 'a7cr-display-native-build-fixtures/1'
            and report.get('firmware') == '2.70' and report.get('signature_and_container_verified') is True
            and report.get('source_modified') is False and report.get('camera_io') is False
            and report.get('hardware_acceptance') == 'pending'
            and report.get('source_url') == 'https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.70/BODYDATA.DAT'
            and report.get('dat_bytes') == 1140252120
            and report.get('dat_sha256') == '08856b3be93531817a5717fba92518b5d56c7c339c9b6e762a6b608580aa9d0f'
            and report.get('plaintext_sha256') == 'd182adb77a04beb534555fe650e9c70ce6b5e6f4a63f271b8f8b5064f7be4e34'
            and report.get('files') == {p.name: {'bytes': p.stat().st_size, 'sha256': digest(p)} for p in (cp, ap)},
            'Native verification fixture provenance differs')
    return report


def windows_version_resource():
    return f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={WINDOWS_VERSION!r}, prodvers={WINDOWS_VERSION!r}, mask=0x3f, flags=2,
                   OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', {APP_NAME!r}),
    StringStruct('FileDescription', 'A7CR rear-display adjustment research application'),
    StringStruct('FileVersion', {VERSION!r}),
    StringStruct('ProductVersion', {VERSION!r}),
    StringStruct('OriginalFilename', {APP_NAME+'.exe'!r})])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
'''
