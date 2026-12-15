"""Shared, device-free build/release contracts for A7CR BIN Studio."""
from __future__ import annotations
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.1.0-rc3'
WINDOWS_VERSION = (1, 1, 0, 3)
MAC_SHORT_VERSION = '1.1.0'
MAC_BUILD_VERSION = '1.1.3'
APP_NAME = 'A7CR BIN Studio'
TAG = 'bin-studio-v' + VERSION
REPOSITORY = 'solomontsao/a7cr-fully-unlocked'
REQUIRED_GUI_CHECKS = {
    'window_created', 'six_slots_visible', 'metadata_and_four_icons_updated',
    'cube_conversion_completed', 'dcp_conversion_completed',
    'failed_import_preserved_slot', 'project_saved_and_reopened',
    'bin_exported_and_reparsed', 'preview_rendered', 'screenshot_saved',
    'native_recipe_imported', 'native_project_roundtrip_exact',
    'native_export_roundtrip_exact', 'legacy_export_rejected_native',
    'native_preview_scope_visible', 'native_full_strength_reset_restore',
    'native_contract1_preserved', 'native_explicit_contract_migration',
    'absolute_project_roundtrip_exact', 'absolute_export_roundtrip_exact',
    'absolute_strength_reset_full_restore', 'absolute_legacy_downgrade_rejected',
    'profile21_explicit', 'profile21_project_and_export', 'profile21_reset_restore',
}
RUNTIME_DISTRIBUTIONS = ('PySide6-Essentials', 'shiboken6', 'numpy', 'scipy', 'Pillow')
DOCS = ('BIN-STUDIO.zh-CN.md', 'BIN-STUDIO-BUILD.zh-CN.md', 'BIN-STUDIO-LIMITATIONS.zh-CN.md',
        'NATIVE-SD-BIN.zh-CN.md', 'NATIVE-CONTRACT-MIGRATION.zh-CN.md')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def command(argv, evidence, name, *, expected=0, timeout=600, env=None, cwd=None):
    evidence = Path(evidence); evidence.mkdir(parents=True, exist_ok=True)
    args = [str(item) for item in argv]
    try:
        result = subprocess.run(args, cwd=cwd or ROOT, env=env,
                                capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        # subprocess.run kills/waits its own child on timeout. Preserve evidence
        # before raising; never dismiss or modify any desktop dialog.
        (evidence / (name + '.stdout.txt')).write_bytes(exc.stdout or b'')
        (evidence / (name + '.stderr.txt')).write_bytes(exc.stderr or b'')
        failure = {'argv': args, 'returncode': None, 'expected': expected, 'ok': False,
                   'error': 'timeout', 'timeout_seconds': timeout}
        if sys.platform == 'win32':
            try:
                from PIL import ImageGrab
                screenshot = evidence / (name + '.timeout.png')
                ImageGrab.grab(all_screens=True).save(screenshot)
                failure['desktop_screenshot'] = screenshot.name
            except Exception as capture_error:
                failure['desktop_screenshot_error'] = type(capture_error).__name__ + ': ' + str(capture_error)
        save(evidence / (name + '.json'), failure)
        raise RuntimeError(f'{name} timed out after {timeout} seconds; partial diagnostics were preserved') from exc
    (evidence / (name + '.stdout.txt')).write_bytes(result.stdout)
    (evidence / (name + '.stderr.txt')).write_bytes(result.stderr)
    save(evidence / (name + '.json'), {'argv': args, 'returncode': result.returncode,
                                     'expected': expected, 'ok': result.returncode == expected})
    if result.returncode != expected:
        print(result.stdout.decode('utf-8', errors='replace')[-4000:])
        print(result.stderr.decode('utf-8', errors='replace')[-4000:])
        raise RuntimeError(f'{name} exited {result.returncode}, expected {expected}')
    return result


def source_identity(allow_dirty=False):
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip())
    require(re.fullmatch('[0-9a-f]{40}', commit), 'A Git checkout with a full commit is required')
    if os.environ.get('GITHUB_ACTIONS') == 'true':
        require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY
                and os.environ.get('GITHUB_SHA') == commit and not dirty,
                'CI must build its exact clean source commit')
    else:
        require(allow_dirty or not dirty, 'Source is modified; commit it or use --allow-dirty for local development only')
    return commit, dirty


def included_source(name):
    return (name.startswith(('bin_studio/', 'licenses/bin-studio/', 'tools/native_recipe/'))
            or name.startswith('tests/test_bin') and name.endswith('.py')
            or name.startswith('scripts/') and 'bin_studio' in Path(name).name
            or name.startswith(('docs/BIN-STUDIO', 'docs/validation/bin-studio/'))
            or name in {'docs/NATIVE-SD-BIN.zh-CN.md', 'docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md',
                        'docs/examples/recipe-v8-r2.json', 'docs/examples/recipe-v8-r3.json'}
            or name in {'.github/workflows/bin-studio.yml', '.github/workflows/publish-bin-studio.yml', 'requirements-bin-studio.txt',
                        'requirements-bin-studio-build.txt', 'tools/sd_lut/a7cr6.py', 'tools/sd_lut/native_bin.py',
                        'tools/sd_lut/cli.py', 'scripts/inspect_sd_lut.py',
                        'tools/sd_lut/__init__.py', 'tests/conftest.py', 'LICENSE', 'README.md', '.gitignore'})


def source_manifest():
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    result = {}
    for name in sorted(n for n in tracked if n and included_source(n)):
        path = ROOT / name
        require(path.is_file() and not path.is_symlink(), 'Source must be a regular file: ' + name)
        data = path.read_bytes()
        result[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'git_blob': hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()}
    return result


def junit_result(path, *, expected_test_files=None):
    root = ET.parse(path).getroot()
    suites = list(root.iter('testsuite'))
    require(suites and list(root.iter('testcase')), 'Empty test report')
    result = {key: sum(int(s.get(key, '0')) for s in suites)
              for key in ('tests', 'failures', 'errors', 'skipped')}
    require(result['tests'] > 0 and not any(result[k] for k in ('failures', 'errors', 'skipped')),
            'Required native tests failed, errored or skipped')
    result['xml_testcase_elements'] = len(list(root.iter('testcase')))
    require(result['tests'] == result['xml_testcase_elements'], 'JUnit testcase count differs')
    if expected_test_files is not None:
        modules = {str(case.get('classname', '')) for case in root.iter('testcase')}
        missing = []
        for name in expected_test_files:
            stem = Path(name).stem
            if not any(value == stem or value.startswith(stem+'.')
                       or value == 'tests.'+stem or value.startswith('tests.'+stem+'.')
                       for value in modules):
                missing.append(name)
        require(not missing, 'Required source test modules are absent: '+', '.join(missing))
    return result


def source_test_environment(environment=None):
    """Do not inherit pytest selection, third-party plugins or optimization."""
    result = dict(os.environ if environment is None else environment)
    for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONOPTIMIZE', 'PYTHONPATH'):
        result.pop(name, None)
    result.update(QT_QPA_PLATFORM='offscreen', PYTHONUTF8='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    return result


def windows_version_resource():
    return f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={WINDOWS_VERSION!r}, prodvers={WINDOWS_VERSION!r}, mask=0x3f, flags=2,
                   OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', {APP_NAME!r}),
    StringStruct('FileDescription', 'A7CR six-slot BIN authoring tool'),
    StringStruct('FileVersion', {VERSION!r}),
    StringStruct('ProductVersion', {VERSION!r}),
    StringStruct('OriginalFilename', 'A7CR BIN Studio.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
'''


def pe_machine(path):
    with Path(path).open('rb') as f:
        require(f.read(2) == b'MZ', 'Not a Windows PE file')
        f.seek(0x3c); offset = struct.unpack('<I', f.read(4))[0]
        f.seek(offset); require(f.read(4) == b'PE\0\0', 'Invalid PE signature')
        return struct.unpack('<H', f.read(2))[0]


def snapshot(root):
    root = Path(root).resolve(); result = {}
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            require(path.resolve(strict=True).is_relative_to(root), 'Package symlink escapes its root: ' + name)
            result[name] = {'type': 'symlink', 'target': os.readlink(path)}
        elif path.is_file():
            result[name] = {'type': 'file', 'bytes': path.stat().st_size,
                            'sha256': digest(path), 'mode': path.stat().st_mode & 0o777}
    return result


def zip_files(output, files):
    seen = set()
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path, name in sorted(files, key=lambda item: item[1]):
            require(name not in seen and PurePosixPath(name).is_relative_to('.')
                    and '..' not in PurePosixPath(name).parts and '\\' not in name,
                    'Invalid or duplicate archive member: ' + name)
            require(Path(path).is_file() and not Path(path).is_symlink(), 'Archive input must be a regular file')
            z.write(path, name); seen.add(name)
    with zipfile.ZipFile(output) as z:
        require(z.testzip() is None, 'ZIP integrity check failed')


def distribution_licenses(destination):
    destination = Path(destination); destination.mkdir(parents=True)
    result = {}
    for name in RUNTIME_DISTRIBUTIONS + ('pyinstaller',):
        dist = importlib.metadata.distribution(name)
        files = []
        for member in dist.files or []:
            relative = str(member).replace('\\', '/')
            if not any(word in relative.lower() for word in ('license', 'copying')):
                continue
            source = Path(dist.locate_file(member))
            if source.is_file():
                target = destination / name / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes()); files.append(target.relative_to(destination).as_posix())
        # Qt's binary wheels omit license text. Exact v6.12.1 upstream license
        # collections and source references are vendored separately below.
        require(files or name in ('PySide6-Essentials', 'shiboken6'), 'Runtime license missing: ' + name)
        result[name] = {'version': dist.version, 'license_expression': dist.metadata.get('License-Expression'),
                        'files': files}
    for path in (ROOT / 'licenses/bin-studio').rglob('*'):
        if path.is_file():
            target = destination / 'upstream-notices' / path.relative_to(ROOT / 'licenses/bin-studio')
            target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(path.read_bytes())
    require((destination / 'upstream-notices/Python-3.12-LICENSE.txt').is_file(), 'Python license missing')
    require((destination / 'upstream-notices/Qt6-LICENSES.txt').is_file(), 'Qt license collection missing')
    (destination / 'A7CR-BIN-Studio-LICENSE.txt').write_bytes((ROOT / 'bin_studio/LICENSE.txt').read_bytes())
    save(destination / 'DEPENDENCIES.json', result)
    return result


def nsis_literal(value):
    value = str(value)
    require(not any(c in value for c in ('\0', '\r', '\n')), 'Unsupported installer path')
    return value.replace('$', '$$').replace('"', '$\\"')


def nsis_manifests(app, scratch):
    app, scratch = Path(app).absolute(), Path(scratch)
    paths = sorted(app.rglob('*'))
    require(not app.is_symlink() and not any(p.is_symlink() for p in paths), 'Installer inputs must not contain links')
    def target(path):
        return '$INSTDIR\\' + nsis_literal('\\'.join(path.relative_to(app).parts))
    install = []; remove = []; parent = None
    for path in paths:
        if path.is_dir():
            install.append(f'CreateDirectory "{target(path)}"')
        elif path.is_file():
            if path.parent != parent:
                install.append(f'SetOutPath "{target(path.parent) if path.parent != app else "$INSTDIR"}"')
                parent = path.parent
            install.append(f'File "{nsis_literal(path)}"')
            remove.append(f'Delete "{target(path)}"')
    for path in sorted((p for p in paths if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        remove.append(f'RMDir "{target(path)}"')
    a, b = scratch / 'install-files.nsh', scratch / 'remove-files.nsh'
    a.write_text('\n'.join(install) + '\n', encoding='utf-8-sig')
    b.write_text('\n'.join(remove) + '\n', encoding='utf-8-sig')
    return a, b
