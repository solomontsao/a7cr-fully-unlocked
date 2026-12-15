"""Separate build and publication identity for the 2.70-only recipe editor."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess

from bin_studio_release import (
    ROOT, command, digest, distribution_licenses as _licenses, junit_result,
    nsis_literal, nsis_manifests, pe_machine, require, save, snapshot,
    source_identity, source_test_environment, zip_files,
)

VERSION = '2.0.0-rc1'
WINDOWS_VERSION = (2, 0, 0, 1)
MAC_SHORT_VERSION = '2.0.0'
MAC_BUILD_VERSION = '2.0.1'
APP_NAME = 'A7CR Recipe Studio'
BUNDLE_ID = 'local.a7cr.recipestudio'
TAG = 'recipe-studio-v' + VERSION
REPOSITORY = 'solomontsao/a7cr-fully-unlocked'
TARGET_FIRMWARE = '2.70'
BIN_VERSION = 9
NATIVE_CONTRACT = 4
DOCS = ('RECIPE-STUDIO.zh-CN.md', 'FIRMWARE-2.70.zh-CN.md',
        'RECIPE-STUDIO-BUILD.zh-CN.md', 'RECIPE-STUDIO-MODEL.zh-CN.md')
REQUIRED_GUI_CHECKS = {
    'window_created', 'six_slots_visible', 'metadata_and_four_icons_updated',
    'project_saved_and_reopened', 'bin_exported_and_reparsed',
    'full_recipe_and_residual_preserved', 'whole_recipe_reset_restore',
    'old_bin_rejected_without_mutation', 'failed_import_preserved_slot',
    'experimental_fit_scope_visible', 'screenshot_saved',
    'experimental_joint_fit_completed', 'experimental_project_and_bin_roundtrip',
}


def included_source(name):
    return (
        name.startswith(('recipe_studio/', 'bin_studio/', 'tools/native_recipe/',
                         'licenses/bin-studio/'))
        or name.startswith('tests/test_recipe_') and name.endswith('.py')
        or name == 'tests/test_bin_native_joint_fit.py'
        or name.startswith('scripts/') and 'recipe_studio' in Path(name).name
        or name.startswith(('docs/RECIPE-STUDIO', 'docs/examples/sd270/'))
        or name in {
            'docs/FIRMWARE-2.70.zh-CN.md', 'requirements-bin-studio.txt',
            'requirements-bin-studio-build.txt', '.github/workflows/recipe-studio.yml',
            '.github/workflows/publish-recipe-studio.yml',
            'tools/sd_lut/__init__.py', 'tools/sd_lut/a7cr6.py',
            'tools/sd_lut/native_bin.py', 'tools/sd_lut/native_bin_v9.py',
            'scripts/bin_studio_release.py', 'scripts/fetch_bin_studio_inputs.py',
            'tests/conftest.py', 'tests/fixtures/native-source.json', 'LICENSE', '.gitignore',
        }
    )


def source_test_files(paths):
    """The editor's complete test closure, including its changed shared fitter."""
    return sorted(name for name in paths if (
        name.startswith('tests/test_recipe_') and name.endswith('.py')
        or name == 'tests/test_bin_native_joint_fit.py'))


def source_manifest():
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    result = {}
    for name in sorted(p for p in paths if p and included_source(p)):
        path = ROOT / name
        require(path.is_file() and not path.is_symlink(), 'Source is not a regular file: ' + name)
        raw = path.read_bytes()
        result[name] = dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
            git_blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest())
    required = ('recipe_studio/__main__.py', 'recipe_studio/project.py',
                'tools/sd_lut/native_bin_v9.py', 'scripts/recipe_studio_entry.py')
    require(all(p in result for p in required), 'The new editor and codec must be tracked')
    return result


def distribution_licenses(destination):
    result = _licenses(destination)
    old = Path(destination)/'A7CR-BIN-Studio-LICENSE.txt'
    old.rename(Path(destination)/'A7CR-Recipe-Studio-LICENSE.txt')
    return result


def windows_version_resource():
    return f'''VSVersionInfo(
  ffi=FixedFileInfo(filevers={WINDOWS_VERSION!r}, prodvers={WINDOWS_VERSION!r}, mask=0x3f, flags=2,
                   OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', {APP_NAME!r}),
    StringStruct('FileDescription', 'A7CR 2.70 native recipe and residual LUT editor'),
    StringStruct('FileVersion', {VERSION!r}),
    StringStruct('ProductVersion', {VERSION!r}),
    StringStruct('OriginalFilename', {APP_NAME+'.exe'!r})])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
'''
