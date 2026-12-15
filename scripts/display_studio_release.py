"""Build identity for the independent A7CR rear-display research application."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess

from bin_studio_release import (
    ROOT, command, digest, distribution_licenses as _licenses, junit_result,
    nsis_literal, nsis_manifests, pe_machine, require, save, snapshot,
    source_identity, source_test_environment, zip_files,
)

VERSION = '1.0.0-rc1'
WINDOWS_VERSION = (1, 0, 0, 1)
MAC_SHORT_VERSION = '1.0.0'
MAC_BUILD_VERSION = '1.0.1'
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


def included_source(name):
    return (
        name.startswith(('display_studio/', 'tools/display_calibration/', 'licenses/bin-studio/'))
        or name.startswith(('tests/test_display_', 'tests/research/test_display_')) and name.endswith('.py')
        or name.startswith('scripts/') and 'display_studio' in Path(name).name
        or name.startswith(('docs/DISPLAY-STUDIO', 'docs/examples/display/'))
        or name.startswith('research/display-calibration/')
        or name in {
            'requirements-bin-studio.txt', 'requirements-bin-studio-build.txt',
            '.github/workflows/display-studio.yml', '.github/workflows/publish-display-studio.yml',
            'scripts/bin_studio_release.py', 'scripts/fetch_bin_studio_inputs.py',
            'bin_studio/LICENSE.txt', 'tests/conftest.py', 'tests/__init__.py',
            'tools/__init__.py', 'requirements-display-research.txt', 'LICENSE', '.gitignore',
        }
    )


def source_test_files(paths):
    return sorted(name for name in paths if name.startswith('tests/test_display_')
                  and name.endswith('.py'))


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
    result = _licenses(destination)
    (Path(destination)/'A7CR-Display-Studio-LICENSE.txt').write_bytes(
        (ROOT/'display_studio/LICENSE.txt').read_bytes())
    return result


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
