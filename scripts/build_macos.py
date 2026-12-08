"""Rebuild the Apple Silicon app and DMG from this source directory."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION
sys.path.insert(0, str(ROOT))
from scripts.verify_macos_package import command, save, verify


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(args):
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise SystemExit('Build requires native Apple Silicon macOS and arm64 CPython.')
    destination = Path(args.output).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit('Choose a new or empty output directory; previous artifacts are preserved.')
    destination.mkdir(parents=True, exist_ok=True)
    evidence = destination / 'validation'
    evidence.mkdir()
    def run(*argv, name, expected=0, timeout=1800):
        return command(argv, evidence, name, expected=expected, timeout=timeout)
    scratch = ROOT / "build"
    scratch.mkdir(exist_ok=True)
    app = destination / "A7CR Firmware Studio.app"
    if app.exists():
        raise SystemExit("Output app already exists; choose a fresh output directory")
    official = Path(args.official_dat).resolve()
    if sha(official) != "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128":
        raise SystemExit("Official A7CR 2.01 input hash mismatch")
    # The released manifest is an input contract. Never rewrite it to bless
    # whatever happens to be in assets, or mutate the source being archived.
    expected_assets = json.loads((ROOT / 'assets/manifest.json').read_text(encoding='utf-8'))
    manifest = {str(p.relative_to(ROOT / "assets")): sha(p) for p in sorted((ROOT / "assets").rglob("*")) if p.is_file() and p.name != "manifest.json"}
    if manifest != expected_assets or any(p.is_symlink() for p in (ROOT / 'assets').rglob('*')):
        raise SystemExit('Source assets differ from the fixed manifest, or contain a link.')
    swift_version = re.search(r'private let appVersion = "([^"]+)"', (ROOT / 'ui/App.swift').read_text())
    if swift_version is None or swift_version[1] != VERSION:
        raise SystemExit('Swift GUI and engine source versions disagree.')
    build_number = args.build_number or datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')
    if re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,2}', build_number) is None:
        raise SystemExit('Bundle build number must contain one to three numeric components.')
    save(evidence / 'environment.json', {'utc': datetime.now(timezone.utc).isoformat(),
        'version': VERSION, 'bundle_build_number': build_number, 'platform': platform.platform(),
        'python': sys.version, 'machine': platform.machine(), 'official_dat_sha256': sha(official),
        'source_assets': manifest, 'camera_io': False, 'hardware_acceptance': 'pending',
        'application_signed': 'ad-hoc', 'apple_notarized': False})
    run(sys.executable, '-m', 'pip', 'freeze', name='dependencies')
    tests = run(sys.executable, '-m', 'pytest', '-q', 'tests', '--junitxml', evidence / 'pytest.xml', name='tests')
    (evidence / 'tests.stdout.txt').write_bytes(tests.stdout)
    (evidence / 'tests.stderr.txt').write_bytes(tests.stderr)
    run(sys.executable, ROOT / 'scripts/verify_macos_terminal.py', '--output', evidence / 'terminal-protocol', name='terminal-protocol')
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "a7cr-engine",
        "--distpath", scratch / "dist", "--workpath", scratch / "pyinstaller", "--specpath", scratch,
        "--paths", ROOT / "engine", "--paths", ROOT / "engine/transport", "--paths", ROOT / "engine/transport/vendor",
        "--hidden-import", "read_backup", "--hidden-import", "p3_updater_write", "--hidden-import", "inspect_sources",
        "--hidden-import", "usb.backend.libusb1", "--collect-all", "libusb_package",
        "--add-data", str(ROOT / "assets")+":assets", ROOT / "engine/main.py", name='pyinstaller')
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    resources = contents / "Resources"
    resources.mkdir()
    shutil.copytree(scratch / "dist/a7cr-engine", resources / "engine")
    shutil.copytree(ROOT / "licenses", resources / "licenses")
    shutil.copytree(ROOT / "docs", resources / "docs")
    (resources / "firmware").mkdir()
    shutil.copyfile(official, resources / "firmware/BODYDATA-2.01.DAT")
    if (ROOT / "AppIcon.icns").exists():
        shutil.copyfile(ROOT / "AppIcon.icns", resources / "AppIcon.icns")
    info = {"CFBundleIdentifier": "local.a7cr.firmwarestudio.service", "CFBundleName": "A7CR Firmware Studio",
            "CFBundleDisplayName": "A7CR Firmware Studio", "CFBundleExecutable": "A7CR Firmware Studio",
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": VERSION.split('-')[0], "CFBundleVersion": build_number,
            "A7CRStudioVersion": VERSION,
            "LSMinimumSystemVersion": "14.0", "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True, "CFBundleIconFile": "AppIcon",
            "NSHumanReadableCopyright": "Internal service evaluation; third-party licenses in Resources/licenses."}
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    swift_files = sorted((ROOT / "ui").glob("*.swift"))
    run("/usr/bin/xcrun", "swiftc", "-parse-as-library", "-O", "-framework", "AppKit", "-framework", "CryptoKit",
        "-target", "arm64-apple-macos14.0", *swift_files, "-o", contents / "MacOS/A7CR Firmware Studio", name='swift')
    # Ad-hoc signature is explicit: this build does not claim Developer ID or notarization.
    run("/usr/bin/codesign", "--force", "--deep", "--sign", "-", app, name='codesign-sign')
    dmg = None
    if args.dmg:
        with tempfile.TemporaryDirectory(prefix='dmg-stage-', dir=scratch) as stage_name:
            stage = Path(stage_name)
            # APFS clone saves scratch space on both local builds and CI.
            run("/bin/cp", "-cR", app, stage / app.name, name='dmg-stage')
            (stage / "Applications").symlink_to("/Applications")
            if (ROOT / "docs/使用说明.txt").exists():
                shutil.copyfile(ROOT / "docs/使用说明.txt", stage / "使用说明.txt")
            dmg = destination / f"A7CR-Firmware-Studio-{VERSION}-macOS-arm64.dmg"
            run("/usr/bin/hdiutil", "create", "-volname", "A7CR Firmware Studio", "-srcfolder", stage, "-format", "UDZO", dmg, name='dmg-create')
    report = verify(app, evidence, dmg)
    if not report['ok']:
        raise RuntimeError('Mac package verification did not pass.')
    if dmg is not None:
        (destination / "SHA256SUMS.txt").write_text(f"{sha(dmg)}  {dmg.name}\n", encoding="utf-8")
    return app


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--official-dat", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--dmg", action="store_true")
    p.add_argument('--build-number', help='Optional reproducible numeric CFBundleVersion; defaults to UTC build timestamp.')
    build(p.parse_args())
