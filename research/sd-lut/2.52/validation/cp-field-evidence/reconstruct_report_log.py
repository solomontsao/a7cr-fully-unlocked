"""Reconstruct schema1 bytes from the supplied Markdown, not from a camera.

The exact supplied report is hash pinned. Report fields and the documented
stage table are combined with schema1 SD-snapshot constants. No unknown field
is guessed or searched to obtain the stated SHA. A match proves consistency
with the report, not the report's device provenance.
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
from tools.sd_lut.diagnostics import parse, _read_regular_file

# Full supplied Markdown identity, separate from the reconstructed log SHA.
SOURCE_SHA = '62108612543150214daa7bcfde5f0abd8e6774f80dde92a6323181ca3857e53b'
DEFAULT_SOURCE = Path(__file__).resolve().parents[2] / 'field-report-251-cp-original.zh-CN.md'


def reconstruct(source, output):
    raw_source = _read_regular_file(source, 1024 * 1024, 'Supplied Markdown report')
    assert hashlib.sha256(raw_source).hexdigest() == SOURCE_SHA, 'Different supplied report'
    text = raw_source.decode('utf-8')
    supplied = json.loads(re.search(r'```json\s*\n(.*?)\n```', text, re.S).group(1))
    reported = re.search(r'record_sha256:\s*([0-9a-f]{64})', text).group(1)
    out = bytearray(256)
    out[:8] = b'A7CSDG01'
    struct.pack_into('<4I', out, 8, 1, 256, int(supplied['firmware_bcd'], 16), supplied['flags']['raw'])
    struct.pack_into('<5i', out, 24, *(supplied[key] for key in (
        'final_status', 'primary_status', 'initial_recovery_status', 'rollback_status', 'restore_mount_status')))
    failure = supplied['first_failure']
    struct.pack_into('<3I', out, 44, failure['stage_id'], failure['target']['index'], supplied['changed_targets'])
    bin_info = supplied['bin']
    struct.pack_into('<4I', out, 56, bin_info['format_version'], bin_info['size'],
                     int(bin_info['whole_crc32'], 16), ord(bin_info['drive']))
    struct.pack_into('<5Q', out, 72, *(supplied['capacity'][key] for key in (
        'block_size', 'free_blocks', 'required_blocks', 'free_inodes', 'required_inodes')))
    struct.pack_into('<2Q', out, 112, supplied['mount']['original_flags'], supplied['mount']['final_flags'])
    # Exact18-stage table in the pinned Markdown:0..9 passed;10 failed-147;
    # 11..14 not reached;15..17 passed. These are not inferred syscall results.
    struct.pack_into('<18i', out, 128, *([0] * 10 + [-147] + [0x7fffffff] * 4 + [0] * 3))
    struct.pack_into('<I3i', out, 200, 0, 0, 0x7fffffff, 0x7fffffff)
    struct.pack_into('<I', out, 252, zlib.crc32(out[:252]))
    actual = hashlib.sha256(out).hexdigest()
    decoded = parse(bytes(out))
    result = {
        'schema': 'a7cr-field-report-log-reconstruction-v1', 'ok': actual == reported,
        'origin': 'Reconstructed bytes from supplied Markdown plus schema1 SD constants; not an independently obtained original device log.',
        'report_file_sha256': SOURCE_SHA, 'bytes': 256,
        'reported_log_sha256': reported, 'reconstructed_log_sha256': actual,
        'exact_sha_match': actual == reported,
        'reported_fields': ['firmware0x251', 'flags7', 'final/primary-147',
                            'recovery/rollback/restore0', 'stage10 target70 changed71',
                            'v7 136026 CRCf7109ffe driveA', 'capacity1024/59690/29579/186512/74',
                            'mount0xc11/0xc11', 'all18 stages'],
        'schema_inferred_fields': {'magic': 'A7CSDG01', 'schema': 1, 'length': 256,
                                  'sink': 0, 'sd_open': 0, 'sd_write': 0x7fffffff,
                                  'sd_close': 0x7fffffff, 'reserved216_251': 'all zero',
                                  'record_crc32': f'{zlib.crc32(out[:252]):08x}'},
        'independent_original_log_received': False, 'proves_camera_provenance': False,
        'conclusion': ('The bytes reconstructed from the report match the SHA stated by the report.'
                       if actual == reported else 'The reconstruction differs; no unknown field was guessed or searched.'),
        'decoder': decoded, 'camera_io': False,
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / 'reconstructed-report-log.bin').write_bytes(out)
    (output / 'reported-log-reconstruction.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, default=DEFAULT_SOURCE)
    parser.add_argument('--output', type=Path, required=True, help='New output directory')
    args = parser.parse_args()
    result = reconstruct(args.report, args.output)
    print(json.dumps({key: result[key] for key in (
        'ok', 'exact_sha_match', 'reconstructed_log_sha256', 'independent_original_log_received', 'camera_io')}))
    raise SystemExit(0 if result['ok'] else 1)
