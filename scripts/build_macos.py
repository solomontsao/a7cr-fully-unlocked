"""Rebuild the Apple Silicon app and DMG from this source directory."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from common import VERSION


def run(*args):
    print("+", " ".join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), check=True, cwd=ROOT)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(args):
    destination = Path(args.output).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    scratch = ROOT / "build"
    scratch.mkdir(exist_ok=True)
    app = destination / "A7CR Firmware Studio.app"
    if app.exists():
        raise SystemExit("Output app already exists; choose a fresh output directory")
    official = Path(args.official_dat).resolve()
    if sha(official) != "6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128":
        raise SystemExit("Official A7CR 2.01 input hash mismatch")
    manifest = {str(p.relative_to(ROOT / "assets")): sha(p) for p in sorted((ROOT / "assets").rglob("*")) if p.is_file() and p.name != "manifest.json"}
    (ROOT / "assets/manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "a7cr-engine",
        "--distpath", scratch / "dist", "--workpath", scratch / "pyinstaller", "--specpath", scratch,
        "--paths", ROOT / "engine", "--paths", ROOT / "engine/transport", "--paths", ROOT / "engine/transport/vendor",
        "--hidden-import", "read_backup", "--hidden-import", "p3_updater_write", "--hidden-import", "inspect_sources",
        "--hidden-import", "usb.backend.libusb1", "--collect-all", "libusb_package",
        "--add-data", str(ROOT / "assets")+":assets", ROOT / "engine/main.py")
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
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": VERSION.split('-')[0], "CFBundleVersion": "2026120801",
            "LSMinimumSystemVersion": "14.0", "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True, "CFBundleIconFile": "AppIcon",
            "NSHumanReadableCopyright": "Internal service evaluation; third-party licenses in Resources/licenses."}
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    swift_files = sorted((ROOT / "ui").glob("*.swift"))
    run("/usr/bin/xcrun", "swiftc", "-parse-as-library", "-O", "-framework", "AppKit", "-framework", "CryptoKit",
        "-target", "arm64-apple-macos14.0", *swift_files, "-o", contents / "MacOS/A7CR Firmware Studio")
    # Ad-hoc signature is explicit: this build does not claim Developer ID or notarization.
    run("/usr/bin/codesign", "--force", "--deep", "--sign", "-", app)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", "--verbose=2", app)
    run(resources / "engine/a7cr-engine", "selfcheck")
    run(contents / "MacOS/A7CR Firmware Studio", "--ui-smoke-test")
    if args.dmg:
        stage = scratch / ("dmg-stage-"+os.urandom(4).hex())
        stage.mkdir()
        # APFS clone where available saves both time and scratch space.
        run("/bin/cp", "-cR", app, stage / app.name)
        (stage / "Applications").symlink_to("/Applications")
        if (ROOT / "docs/使用说明.txt").exists():
            shutil.copyfile(ROOT / "docs/使用说明.txt", stage / "使用说明.txt")
        dmg = destination / f"A7CR-Firmware-Studio-{VERSION}-macOS-arm64.dmg"
        run("/usr/bin/hdiutil", "create", "-volname", "A7CR Firmware Studio", "-srcfolder", stage, "-format", "UDZO", "-ov", dmg)
        run("/usr/bin/hdiutil", "verify", dmg)
        (destination / "SHA256SUMS.txt").write_text(f"{sha(dmg)}  {dmg.name}\n", encoding="utf-8")
        shutil.rmtree(stage)
    return app


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--official-dat", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--dmg", action="store_true")
    build(p.parse_args())
