"""Read-only, standard-library inspection of an A7CR6.BIN file."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.a7cr6 import A7CR6, FILE_SIZE, FormatError, build, fnv1a32

RELEASE_SHA256 = '731a2abbb051ef4cfda484183799b22a2347c4ae3ae6102a6abb5870b50245f7'


def inspect(path, *, require_release=False):
    path = Path(path)
    with path.open('rb') as stream:
        raw = stream.read(FILE_SIZE + 1)
    doc = A7CR6.parse(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if require_release and digest != RELEASE_SHA256:
        raise FormatError('File is structurally valid but differs from the published 2.47 companion')
    slots = []
    rebuild = []
    for k in range(6):
        table = doc.tables[k][0]
        slots.append({'slot': k + 1, 'name': doc.long_names[k], 'code': doc.short_codes[k],
                      'table_bytes': len(table), 'table_sha256': hashlib.sha256(table).hexdigest(),
                      'cp_fnv1a32': '%08x' % fnv1a32(table),
                      'icons': [{'id': '0x%08x' % icon['index'],
                                 'selected': icon['selected'], 'code': icon['code'],
                                 'decoded_sha256': hashlib.sha256(icon['raw']).hexdigest()}
                                for icon in doc.icons[2*k:2*k+2]]})
        rebuild.append({'name': doc.long_names[k], 'code': doc.short_codes[k], 'table': table,
                        'icon_unsel': doc.icons[2*k]['raw'], 'icon_sel': doc.icons[2*k+1]['raw']})
    return {'schema': 'a7cr-sd-lut-inspection/1', 'ok': True, 'bytes': len(raw), 'sha256': digest,
            'matches_published_247_companion': digest == RELEASE_SHA256,
            'literal_reencoding_identical': build(rebuild) == raw,
            'checks': ['fixed_layout', 'header_crc32', 'signed_7_bit_coefficients', 'names_crc32',
                       'name_and_code_constraints', 'icon_directory', 'icon_crc32', 'icon_f0_decode',
                       'icon_code_matches_slot'],
            'table_payload_has_stored_checksum': False, 'slots': slots,
            'camera_io': False, 'hardware_acceptance': 'pending'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--release', action='store_true', help='Require exact published 2.47 BIN hash')
    args = parser.parse_args()
    try:
        result = inspect(args.file, require_release=args.release)
    except (OSError, ValueError) as exc:
        print(json.dumps({'ok': False, 'message': str(exc), 'camera_io': False}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
