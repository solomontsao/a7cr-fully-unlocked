"""Prepare exact public 2.70 CP/AP inputs for native application verification.

The existing released DAT is fully verified before read-only extraction. Nothing
is signed, patched, mounted or written to a camera. Only a new local directory
is created; the desktop application does not import this build-only helper.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DAT_URL = 'https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.70/BODYDATA.DAT'
DAT_BYTES = 1140252120
DAT_SHA256 = '08856b3be93531817a5717fba92518b5d56c7c339c9b6e762a6b608580aa9d0f'
PLAINTEXT_SHA256 = 'd182adb77a04beb534555fe650e9c70ce6b5e6f4a63f271b8f8b5064f7be4e34'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def prepare(output, *, dat=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT/'engine/vendor'))
    from extract_sd_firmware import extract, PINNED
    from audit_firmware_270 import _extract_partitions, _extract_components
    from tools.display_calibration.evidence import inspect_firmware
    with tempfile.TemporaryDirectory(prefix='verified-dat-', dir=output) as temporary:
        temporary = Path(temporary)
        source = Path(dat) if dat is not None else temporary/'BODYDATA.DAT'
        if dat is None:
            with urlopen(DAT_URL, timeout=120) as response, source.open('xb') as destination:
                total = 0
                while block := response.read(1024*1024):
                    total += len(block)
                    if total > DAT_BYTES:
                        raise ValueError('Download exceeds the exact released DAT size')
                    destination.write(block)
        if source.is_symlink() or not source.is_file() or source.stat().st_size != DAT_BYTES or digest(source) != DAT_SHA256:
            raise ValueError('Only the unchanged public firmware-v2.70 DAT is accepted')
        PINNED['2.70'] = DAT_SHA256, PLAINTEXT_SHA256
        plain = temporary/'validated.fdat'
        extraction = extract(source, plain)
        if extraction['version'] != '2.70' or extraction['plaintext_sha256'] != PLAINTEXT_SHA256:
            raise ValueError('Verified plaintext identity differs')
        parts = temporary/'parts'
        _extract_partitions(plain, parts)
        _extract_components(parts)
        identity = inspect_firmware((parts/'cpapp-b.bin').read_bytes(), (parts/'appFw.so').read_bytes())
        if identity['firmware'] != '2.70' or digest(source) != DAT_SHA256:
            raise ValueError('Firmware inputs changed during extraction')
        files = {}
        for name in ('cpapp-b.bin', 'appFw.so'):
            target = output/name
            with target.open('xb') as destination, (parts/name).open('rb') as original:
                shutil.copyfileobj(original, destination, 1024*1024)
            files[name] = {'bytes': target.stat().st_size, 'sha256': digest(target)}
        report = {'schema': 'a7cr-display-native-build-fixtures/1', 'firmware': '2.70',
                  'source_url': DAT_URL, 'dat_sha256': DAT_SHA256, 'dat_bytes': DAT_BYTES,
                  'plaintext_sha256': PLAINTEXT_SHA256, 'files': files,
                  'signature_and_container_verified': True, 'camera_io': False,
                  'source_modified': False, 'hardware_acceptance': 'pending'}
        (output/'fixtures.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dat', type=Path, help='Use an already downloaded exact public DAT without downloading again')
    args = parser.parse_args()
    print(json.dumps(prepare(args.output, dat=args.dat), sort_keys=True))
