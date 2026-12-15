"""Build Recipe Studio on its native OS; actual frozen GUI and package checks are mandatory."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urljoin
import re
from PIL import Image, ImageDraw
from packaging.requirements import Requirement
from recipe_studio_release import *


def check_dependencies():
    for filename in ('requirements-bin-studio.txt', 'requirements-bin-studio-build.txt'):
        for line in (ROOT / filename).read_text().splitlines():
            line = line.strip()
            if not line or line.startswith(('#', '-r')):
                continue
            requirement = Requirement(line)
            if requirement.marker is None or requirement.marker.evaluate():
                require(importlib.metadata.version(requirement.name) in requirement.specifier,
                        'Installed dependency differs from the lock: ' + requirement.name)


def create_icon(folder):
    image = Image.new('RGBA', (1024, 1024), (0, 0, 0, 0)); draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((36, 36, 988, 988), radius=210, fill='#172536')
    colors = ('#6eb7e8', '#e79b81', '#e1c76a', '#86bc98', '#a79bd9', '#63c6c0')
    for index, color in enumerate(colors):
        col, row = index % 3, index // 3
        x, y = 170 + col * 235, 245 + row * 270
        draw.rounded_rectangle((x, y, x + 214, y + 234), radius=42, fill=color)
        draw.rounded_rectangle((x + 35, y + 38, x + 179, y + 151), radius=20, fill='#243b51')
        draw.rounded_rectangle((x + 35, y + 176, x + 126, y + 190), radius=7, fill='#ffffff')
    png = folder / 'AppIcon.png'; image.save(png)
    ico = folder / 'AppIcon.ico'; image.save(ico, sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
    icns = folder / 'AppIcon.icns'; image.save(icns)
    return icns if sys.platform == 'darwin' else ico


def write_spec(scratch, resources, icon, is_mac):
    name = APP_NAME
    spec = f'''from PyInstaller.utils.hooks import collect_data_files

datas = collect_data_files('recipe_studio')
datas += collect_data_files('bin_studio')
datas += collect_data_files('tools.native_recipe')
datas += [({str(resources / 'build-info.json')!r}, 'recipe_studio'),
          ({str(resources / 'licenses')!r}, 'licenses'),
          ({str(resources / 'docs')!r}, 'docs')]
a = Analysis([{str(ROOT / 'scripts/recipe_studio_entry.py')!r}], pathex=[{str(ROOT)!r}],
             binaries=[], datas=datas, hiddenimports=[], hookspath=[],
             excludes=['tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6.QtQml',
                       'PySide6.QtQuick', 'PySide6.QtWebEngineCore'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name={name!r},
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, icon={str(icon)!r},
          version={str(resources / "windows-version.txt")!r} if not {is_mac!r} else None,
          target_arch={'arm64'!r} if {is_mac!r} else None, codesign_identity=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name={name!r})
'''
    if is_mac:
        spec += f'''app = BUNDLE(coll, name={name + '.app'!r}, icon={str(icon)!r},
             bundle_identifier='local.a7cr.recipestudio',
             info_plist={{'CFBundleShortVersionString': {MAC_SHORT_VERSION!r}, 'CFBundleVersion': {MAC_BUILD_VERSION!r},
                          'A7CRRecipeStudioVersion': {VERSION!r}, 'LSMinimumSystemVersion': '14.0',
                          'NSHighResolutionCapable': True,
                          'LSApplicationCategoryType': 'public.app-category.photography'}})
'''
    target = scratch / 'bin-studio.spec'; target.write_text(spec, encoding='utf-8')
    return target


def write_portable_docs(destination):
    """Create identical UTF-8/LF guides on both build hosts."""
    docs = Path(destination); docs.mkdir(parents=True, exist_ok=False)
    for name in DOCS:
        text = (ROOT / 'docs' / name).read_text(encoding='utf-8')
        require('TODO' not in text, 'Unfinished usage document: ' + name)
        portable = re.sub(r'\]\(([^)]+)\)', lambda m: '](' + urljoin(
            f'https://github.com/{REPOSITORY}/blob/{TAG}/docs/', m[1]) + ')', text)
        (docs / name).write_text(portable, encoding='utf-8', newline='\n')
        (docs / name.replace('.md','.txt')).write_text(portable, encoding='utf-8-sig', newline='\n')
    return docs


def build(args):
    is_mac = sys.platform == 'darwin'
    require(is_mac or sys.platform == 'win32', 'Use native macOS or Windows to build this release')
    require(sys.version_info[:2] == (3,12), 'The locked build uses CPython 3.12')
    require(sys.flags.optimize == 0, 'Do not build with Python optimization enabled')
    require(platform.machine() == 'arm64' if is_mac else platform.machine().lower() in ('amd64', 'x86_64'),
            'Use native Apple Silicon or Windows x64, not cross-compilation')
    if not is_mac:
        require(pe_machine(sys.executable) == 0x8664, 'Python must be native Windows x64')
        require(args.makensis is not None and Path(args.makensis).is_file(), 'The pinned NSIS compiler is required')
    check_dependencies()
    sys.path.insert(0, str(ROOT))
    from recipe_studio import __version__
    require(__version__ == VERSION, 'Build and application versions differ')
    commit, dirty = source_identity(args.allow_dirty)
    source_before = source_manifest()
    out = Path(args.output).resolve(); out.mkdir(parents=True, exist_ok=False)
    evidence = out / 'validation'; evidence.mkdir()
    scratch = out / 'scratch'; scratch.mkdir()
    resources = scratch / 'resources'; resources.mkdir()
    license_report = distribution_licenses(resources / 'licenses')
    if not is_mac:
        nsis_license = Path(args.makensis).parent / 'COPYING'
        require(nsis_license.is_file(), 'Pinned NSIS license is missing')
        shutil.copyfile(nsis_license, resources / 'licenses/NSIS.txt')
    docs = write_portable_docs(resources / 'docs')
    label = 'macOS-arm64' if is_mac else 'Windows-x64'
    info = {'app_version': VERSION, 'source_commit': commit, 'source_dirty': dirty, 'platform': label,
            'python': platform.python_version(), 'camera_io': False,
            'target_firmware': TARGET_FIRMWARE, 'bin_version': BIN_VERSION, 'native_contract': NATIVE_CONTRACT}
    save(resources / 'build-info.json', info)
    save(evidence / 'environment.json', {**info, 'os': platform.platform(), 'architecture': platform.machine(),
         'dependencies': license_report, 'utc': datetime.now(timezone.utc).isoformat()})
    command([sys.executable, '-m', 'pip', 'freeze'], evidence, 'dependencies')
    test_files = source_test_files(p.relative_to(ROOT).as_posix() for p in (ROOT / 'tests').glob('test_*.py'))
    require(len(test_files) >= 4 and 'tests/test_bin_native_joint_fit.py' in test_files,
            'Conversion, project, GUI and shared fitter regression tests must be present')
    require(set(test_files) <= set(source_before), 'Every source test must be tracked in the source snapshot')
    test_env = source_test_environment()
    tests = command([sys.executable, '-m', 'pytest', '-q', *test_files, '--junitxml', evidence / 'pytest.xml'],
                    evidence, 'tests', timeout=1800, env=test_env)
    test_result = junit_result(evidence / 'pytest.xml', expected_test_files=test_files)
    require(source_manifest() == source_before, 'Source changed while source tests were running')
    pytest_summary = next((line for line in reversed(tests.stdout.decode('utf-8', errors='replace').splitlines())
                           if ' passed' in line), '')
    if not is_mac:
        (resources / 'windows-version.txt').write_text(windows_version_resource(), encoding='utf-8')
    icon = create_icon(resources)
    spec = write_spec(scratch, resources, icon, is_mac)
    command([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', out / 'frozen',
             '--workpath', scratch / 'pyinstaller', spec], evidence, 'pyinstaller', timeout=1800)
    app = out / 'frozen' / (APP_NAME + ('.app' if is_mac else ''))
    dist = out / 'distribution'; dist.mkdir()
    prefix = f'A7CR-Recipe-Studio-{VERSION}-{label}'
    dmg = None
    if is_mac:
        command(['/usr/bin/codesign', '--force', '--deep', '--sign', '-', app], evidence, 'adhoc-sign')
        stage = scratch / 'dmg'; stage.mkdir()
        command(['/usr/bin/ditto', app, stage / app.name], evidence, 'dmg-stage-copy')
        (stage / 'Applications').symlink_to('/Applications')
        shutil.copyfile(docs / 'RECIPE-STUDIO.zh-CN.txt', stage / '使用说明.txt')
        dmg = dist / (prefix + '.dmg')
        command(['/usr/bin/hdiutil', 'create', '-volname', APP_NAME, '-srcfolder', stage,
                 '-format', 'UDZO', dmg], evidence, 'dmg-create', timeout=900)
    else:
        save(app / 'PACKAGE-MANIFEST.json', snapshot(app))
    from verify_recipe_studio_package import verify
    verified = verify(app, evidence / 'package', source_commit=commit, dmg=dmg)
    installer_report = None
    if not is_mac:
        portable = dist / (prefix + '-portable.zip')
        zip_files(portable, [(p, APP_NAME + '/' + p.relative_to(app).as_posix())
                            for p in app.rglob('*') if p.is_file()])
        installation, deletion = nsis_manifests(app, scratch)
        setup = dist / (prefix + '-Setup.exe')
        command([args.makensis, '/INPUTCHARSET', 'UTF8', '/V3', f'/DINSTALL_MANIFEST={installation}',
                 f'/DDELETE_MANIFEST={deletion}', f'/DOUTPUT_FILE={setup}', f'/DICON_FILE={icon}',
                 f'/DAPP_VERSION={VERSION}', '/DPRODUCT_VERSION='+'.'.join(map(str, WINDOWS_VERSION)),
                 ROOT / 'scripts/recipe_studio_installer.nsi'], evidence, 'nsis', timeout=900)
        require(pe_machine(setup) in (0x14c, 0x8664), 'Installer is not a Windows executable')
        from verify_recipe_studio_install import verify_install
        installer_report = verify_install(setup, app, evidence / 'installer', source_commit=commit)
    tree = source_manifest()
    require(tree == source_before, 'Source changed during frozen build/package verification')
    final_commit, final_dirty = source_identity(args.allow_dirty)
    require((final_commit, final_dirty) == (commit, dirty), 'Git source identity changed during build')
    provenance = {**info, 'source_tree': tree, 'test_files': test_files, 'tests': test_result,
                  'pytest_summary': pytest_summary, 'source_stable': True,
                  'source_test_scope_verified': True, 'external_pytest_plugins_disabled': True,
                  'camera_io': False, 'hardware_acceptance': 'pending'}
    save(evidence / 'provenance.json', provenance)
    save(evidence / 'result.json', {'ok': True, **info, 'tests': test_result, 'pytest_summary': pytest_summary,
         'package_verification': verified, 'installer_verification': installer_report,
         'camera_io': False, 'hardware_acceptance': 'pending'})
    zip_files(dist / f'A7CR-Recipe-Studio-{VERSION}-source.zip',
              [(ROOT / name, 'A7CR-Recipe-Studio-source/' + name) for name in tree])
    zip_files(dist / (prefix + '-validation.zip'),
              [(p, p.relative_to(evidence).as_posix()) for p in evidence.rglob('*') if p.is_file()])
    shutil.copyfile(docs / 'RECIPE-STUDIO.zh-CN.txt', dist / 'RECIPE-STUDIO-USAGE.zh-CN.txt')
    (dist / 'SHA256SUMS.txt').write_text(''.join(f'{digest(p)}  {p.name}\n'
         for p in sorted(dist.iterdir()) if p.is_file()), encoding='utf-8')
    print(json.dumps({'ok': True, 'version': VERSION, 'platform': label, 'source_commit': commit,
                      'source_dirty': dirty, 'distribution': str(dist)}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--makensis', type=Path)
    parser.add_argument('--allow-dirty', action='store_true', help='Local development only; never publish this evidence')
    build(parser.parse_args())
