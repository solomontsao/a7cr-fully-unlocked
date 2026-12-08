"""Restore fixed public release inputs on an Apple Silicon build machine."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys

from release_common import digest
from restore_release_assets import restore

REPO = 'solomontsao/a7cr-fully-unlocked'
SOURCE = 'A7CR-Firmware-Studio-1.0.0-rc1-source.zip'
DMG = 'A7CR-Firmware-Studio-1.0.0-rc1-macOS-arm64.dmg'
EXPECTED = {SOURCE: '8f658cd0e9a445bf928c52b91eaf20936eea6862ccb494bbdbbaeaa1b20ef1c9',
            DMG: '9277ffa7872abdcb047e85b99169b86eb613dd6de104e04083d239314f2e338c',
            'BODYDATA-2.01.DAT': '6f0e088e2aea121fcb6fc32bf57b225c68705939a284741d529d477f0ad90128'}


def main(destination):
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        raise ValueError('This input preparation requires native Apple Silicon macOS')
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('Choose a new empty input directory')
    subprocess.run(['gh', 'release', 'download', 'v1.0.0-rc1', '--repo', REPO,
                    '--pattern', SOURCE, '--pattern', DMG, '--dir', str(destination)], check=True)
    for name in (SOURCE, DMG):
        if digest(destination / name) != EXPECTED[name]:
            raise ValueError('Pinned input hash mismatch: ' + name)
    restore(destination / SOURCE)
    mounted = subprocess.run(['/usr/bin/hdiutil', 'attach', '-readonly', '-nobrowse', '-plist', str(destination / DMG)],
                             check=True, capture_output=True)
    mounts = [entry['mount-point'] for entry in plistlib.loads(mounted.stdout).get('system-entities', []) if 'mount-point' in entry]
    try:
        if len(mounts) != 1:
            raise ValueError('Expected one mounted verified application volume')
        original = Path(mounts[0]) / 'A7CR Firmware Studio.app/Contents/Resources/firmware/BODYDATA-2.01.DAT'
        if original.is_symlink() or digest(original) != EXPECTED['BODYDATA-2.01.DAT']:
            raise ValueError('Mounted original firmware differs')
        shutil.copyfile(original, destination / 'BODYDATA-2.01.DAT')
        if digest(destination / 'BODYDATA-2.01.DAT') != EXPECTED['BODYDATA-2.01.DAT']:
            raise ValueError('Copied original firmware differs')
    finally:
        for mount in reversed(mounts):
            subprocess.run(['/usr/bin/hdiutil', 'detach', mount], check=True)
    # Inputs already verified and restored; remove only our downloaded archives.
    for name in (SOURCE, DMG):
        (destination / name).unlink()
    (destination / 'verified-inputs.json').write_text(json.dumps({'source_release': 'v1.0.0-rc1',
        'sha256': EXPECTED, 'camera_io': False}, indent=2) + '\n', encoding='utf-8')
    print('Verified original firmware and build assets are ready.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True)
    main(parser.parse_args().destination)
