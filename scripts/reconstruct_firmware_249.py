"""Reproduce the published 2.49 DAT exactly from the published 2.30 artifact.

This is lossless artifact transport, not a firmware authoring/signing tool.
The published 2.49 container and RSA signature are preserved. No private key,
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

BASE_SHA = '248f4032381a81dd64796dabc6a1cf3f44d339856f5dd0bd603b7c7ab2e311d7'
TARGET_SHA = '1b691a51a09775358ae423b25f3626a92a5ecdf472c83c311315225aca5e0320'
TARGET_SIZE = 1140252120
DATA = ROOT / 'research/sd-lut/2.49/reconstruction'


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
            '2.49 artifact identity has not been pinned; publication is disabled')
    manifest = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))
    require(manifest['base_sha256'] == BASE_SHA and manifest['target_sha256'] == TARGET_SHA
            and manifest['target_bytes'] == TARGET_SIZE, 'Unexpected artifact identity')
    patch = DATA / 'framed-xor.xz'
    require(manifest['delta_file'] == patch.name and digest(patch) == manifest['delta_sha256']
            and patch.stat().st_size == manifest['delta_bytes'], 'Delta digest or size differs')
    require(base.stat().st_size == TARGET_SIZE and digest(base) == BASE_SHA, 'Wrong 2.30 base DAT')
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
        raise ValueError('Reconstructed output differs from published 2.49 DAT')
    report = inspect_dat(output, ROOT / 'assets')
    require(report['ok'] and report['version'] == '2.49' and report['kind'] == 'research',
            'Reconstructed DAT failed complete firmware validation')
    return {'ok': True, 'sha256': TARGET_SHA, 'bytes': TARGET_SIZE, 'version': '2.49',
            'original_signature_preserved': True, 'camera_io': False, 'hardware_acceptance': 'pending'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(reconstruct(args.base, args.output), indent=2))
