"""Exact-base, reversible offline A7CR 2.52 -> 2.53 CP code patch.

The runtime SD worker and table payload are outside every allowed window.
This module does not import a USB library or open a device.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

SOURCE_SHA256 = '09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0'
TARGET_SHA256 = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
SOURCE_BYTES = 18085024
MANIFEST_PATH = Path(__file__).with_name('a7cr_253.json')
WINDOW_BOUNDS = {
    'producer_islands': (0x1354dc, 12), 'initial_branch': (0x13552c, 2),
    'native_gate': (0x13555a, 4), 'cache_branch': (0x13556c, 2),
    'settle_exits': (0xb274f4, 10), 'pending_dispatch': (0xb2750e, 18),
    'preview_guard': (0xb27520, 56), 'pending_tail': (0xb27578, 22),
    'consumer_copy': (0x324f52, 108), 'consume': (0x324ffc, 58),
    'consumer_override_copy': (0x32507a, 144), 'unlock_hook': (0x682ce0, 4),
}


def sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def manifest() -> dict:
    value = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    if (value['schema'] != 'a7cr-cp-video-patch-manifest-v1'
            or value['source_sha256'] != SOURCE_SHA256
            or value['target_sha256'] != TARGET_SHA256 or value['file_bytes'] != SOURCE_BYTES):
        raise ValueError('A7CR video patch identity differs')
    if (len(value['windows']) != len(WINDOW_BOUNDS)
            or {r['name']: (r['offset'], r['bytes']) for r in value['windows']} != WINDOW_BOUNDS):
        raise ValueError('A7CR video patch owned instruction ranges differ')
    previous = 0
    for row in sorted(value['windows'], key=lambda r: r['offset']):
        at, size = row['offset'], row['bytes']
        if at < previous or not (0x20000 <= at < at + size <= SOURCE_BYTES):
            raise ValueError('A7CR code patch ranges overlap or exceed the file')
        if len(bytes.fromhex(row['before'])) != size or len(bytes.fromhex(row['after'])) != size:
            raise ValueError('A7CR code patch range length differs')
        previous = at + size
    return value


def _check_source(source: bytes, spec: dict) -> None:
    if len(source) != SOURCE_BYTES or sha(source) != SOURCE_SHA256:
        raise ValueError('Exact default-table A7CR 2.52 CP required; file size or SHA-256 differs')
    for row in spec['guards'] + spec['windows']:
        at, raw = row['offset'], bytes.fromhex(row['before'])
        if source[at:at + len(raw)] != raw:
            raise ValueError('A7CR native code context differs: ' + row['name'])
    # The CP has its own load descriptor. No expanded extent or cave is used.
    import struct
    offset, size, address = struct.unpack_from('<3I', source, 0x20124)
    if address != 0x128000 + offset:
        raise ValueError('A7CR text mapping differs')
    for row in spec['windows']:
        if not 0x20000 + offset <= row['offset'] < row['offset'] + row['bytes'] <= 0x20000 + offset + size:
            raise ValueError('A7CR patch exceeds the existing loaded text')


def restore(candidate: bytes) -> bytes:
    """Reconstruct the exact base; partial, unknown or table-modified inputs fail."""
    spec = manifest()
    if len(candidate) != SOURCE_BYTES or sha(candidate) != spec['target_sha256']:
        raise ValueError('Exact A7CR 2.53 candidate required')
    source = bytearray(candidate)
    for row in spec['windows']:
        at, after = row['offset'], bytes.fromhex(row['after'])
        if candidate[at:at + len(after)] != after:
            raise ValueError('A7CR candidate instruction differs: ' + row['name'])
        source[at:at + len(after)] = bytes.fromhex(row['before'])
    _check_source(bytes(source), spec)
    return bytes(source)


def apply(source: bytes) -> tuple[bytes, dict]:
    """Return a complete code candidate and byte-level audit report."""
    spec = manifest()
    _check_source(source, spec)
    target = bytearray(source)
    for row in spec['windows']:
        at = row['offset']
        target[at:at + row['bytes']] = bytes.fromhex(row['after'])
    target = bytes(target)
    if sha(target) != spec['target_sha256'] or restore(target) != source:
        raise ValueError('A7CR video patch target or inverse differs')
    ranges = []
    start = None
    changed = 0
    for i, (a, b) in enumerate(zip(source, target)):
        if a != b:
            changed += 1
            if start is None:
                start = i
        elif start is not None:
            ranges.append({'offset': start, 'bytes': i - start})
            start = None
    if start is not None:
        ranges.append({'offset': start, 'bytes': len(source) - start})
    for row in ranges:
        if not any(w['offset'] <= row['offset'] and row['offset'] + row['bytes'] <= w['offset'] + w['bytes'] for w in spec['windows']):
            raise ValueError('A7CR video patch changed undeclared bytes')
    report = {
        'schema': 'a7cr-cp-video-patch-v1', 'ok': True,
        'source_version': '2.52', 'target_version': '2.53',
        'source_sha256': SOURCE_SHA256, 'target_sha256': sha(target),
        'file_bytes': len(target), 'manifest_sha256': sha(MANIFEST_PATH.read_bytes()),
        'window_count': len(spec['windows']), 'windows': spec['windows'],
        'changed_byte_count': changed, 'changed_ranges': ranges,
        'inverse_matches_source': True, 'outside_windows_unchanged': True,
        'six_table_payload_unchanged': source[0x8000:0x9c9a] == target[0x8000:0x9c9a],
        'six_table_payload_sha256': sha(source[0x8000:0x9c9a]),
        'loader_descriptor_unchanged': source[0x20124:0x20154] == target[0x20124:0x20154],
        'new_ram_or_loaded_extent': False, 'camera_io': False,
        'hardware_acceptance': 'pending',
    }
    return target, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Exact default-table 2.52 cpapp-b.bin')
    parser.add_argument('--output', required=True, type=Path, help='New offline CP candidate (must not exist)')
    parser.add_argument('--report', required=True, type=Path, help='New JSON byte audit (must not exist)')
    args = parser.parse_args()
    if args.output.exists() or args.report.exists():
        parser.error('Output/report already exists; choose new paths')
    if not args.source.is_file():
        parser.error('Source must be a regular file')
    target, report = apply(args.source.read_bytes())
    with args.output.open('xb') as stream:
        stream.write(target)
    with args.report.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('ok', 'target_sha256', 'changed_byte_count', 'camera_io', 'hardware_acceptance')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
