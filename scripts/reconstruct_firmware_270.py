"""Reproduce the published 2.70 DAT exactly from the published 2.53 artifact.

This is lossless artifact transport, not a firmware authoring/signing tool.
The published 2.70 container and RSA signature are preserved. No private key,
camera, USB, mount, or SD-card API is used. Output must be a new local file.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from pathlib import Path
import sys

import numpy as np
from Cryptodome.Cipher import AES

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'engine'))
from firmware import KEY_AES, KEY_K8, BATCH, TAIL, _container, inspect_dat

BASE_SHA = '27b037f52d113d32f23a397dbaf7f063a4fbde7f79c781f73b4582021e22dadd'
TARGET_SHA = '08856b3be93531817a5717fba92518b5d56c7c339c9b6e762a6b608580aa9d0f'
TARGET_SIZE = 1140252120
DATA = ROOT / 'research/sd-lut/2.70/reconstruction'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def reconstruct(base, output):
    base, output = Path(base), Path(output)
    require(not output.exists() and not output.is_symlink(), 'Output must be a new file')
    require(len(TARGET_SHA) == 64 and all(c in '0123456789abcdef' for c in TARGET_SHA),
            '2.70 artifact identity has not been pinned; publication is disabled')
    manifest = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))
    require(manifest['base_sha256'] == BASE_SHA and manifest['target_sha256'] == TARGET_SHA
            and manifest['target_bytes'] == TARGET_SIZE, 'Unexpected artifact identity')
    patch = DATA / 'framed-xor.xz'
    require(manifest['delta_file'] == patch.name and digest(patch) == manifest['delta_sha256']
            and patch.stat().st_size == manifest['delta_bytes'], 'Delta digest or size differs')
    require(base.stat().st_size == TARGET_SIZE and digest(base) == BASE_SHA, 'Wrong 2.53 base DAT')
    prefix, suffix = bytes.fromhex(manifest['prefix_hex']), bytes.fromhex(manifest['suffix_hex'])
    with base.open('rb') as src:
        start, size = _container(src, TARGET_SIZE)[b'FDAT']
        length = size - TAIL
        require(start == manifest['body_offset'] == len(prefix)
                and length == manifest['body_bytes'] and len(prefix)+length+len(suffix) == TARGET_SIZE
                and len(suffix) == TAIL + 12, 'Container geometry differs')
        src.seek(start + length)
        decrypt = AES.new(KEY_K8, AES.MODE_CBC, src.read(16))
        encrypt = AES.new(KEY_K8, AES.MODE_CBC, suffix[:16])
        ecb = AES.new(KEY_AES, AES.MODE_ECB)
        src.seek(start)
        # XB protects existing user files. A failed newly created result is removed.
        with output.open('xb') as dst:
            try:
                with lzma.open(patch, 'rb') as delta:
                    dst.write(prefix)
                    for at in range(0, length, BATCH):
                        count = min(BATCH, length-at)
                        cipher, change = src.read(count), delta.read(count)
                        require(len(cipher) == count == len(change), 'Truncated input or delta')
                        plain = (ecb.decrypt(cipher[:512]) + decrypt.decrypt(cipher[512:])
                                 if at == 0 else decrypt.decrypt(cipher))
                        result = np.bitwise_xor(np.frombuffer(plain, dtype=np.uint8),
                                               np.frombuffer(change, dtype=np.uint8)).tobytes()
                        dst.write(ecb.encrypt(result[:512]) + encrypt.encrypt(result[512:])
                                  if at == 0 else encrypt.encrypt(result))
                    require(delta.read(1) == b'', 'Delta exceeds fixed output size')
                    dst.write(suffix)
            except BaseException:
                dst.close()
                output.unlink()
                raise
    if output.stat().st_size != TARGET_SIZE or digest(output) != TARGET_SHA:
        output.unlink()
        raise ValueError('Reconstructed output differs from published 2.70 DAT')
    report = inspect_dat(output, ROOT / 'assets')
    require(report['ok'] and report['version'] == '2.70' and report['kind'] == 'research',
            'Reconstructed DAT failed complete firmware validation')
    return {'ok': True, 'sha256': TARGET_SHA, 'bytes': TARGET_SIZE, 'version': '2.70',
            'original_signature_preserved': True, 'camera_io': False, 'hardware_acceptance': 'pending'}


def extract_pair(base, target, output):
    """Extract only the two fixed, fully validated artifact identities."""
    from extract_sd_firmware import extract, PINNED
    PINNED['2.70'] = (TARGET_SHA, 'd182adb77a04beb534555fe650e9c70ce6b5e6f4a63f271b8f8b5064f7be4e34')
    output = Path(output)
    first, second = output/'base.fdat', output/'target.fdat'
    require(digest(base) == BASE_SHA and digest(target) == TARGET_SHA, 'Wrong fixed DAT pair')
    require(extract(base, first)['version'] == '2.53', 'Wrong base version')
    require(extract(target, second)['version'] == '2.70', 'Wrong target version')
    return first, second


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(reconstruct(args.base, args.output), indent=2))
