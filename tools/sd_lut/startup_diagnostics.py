"""Decode a locally saved 64-byte A7CSTRT1 thread-start snapshot.

This describes one AP launch attempt. It does not establish worker completion,
SD loading, a recent boot, or hardware acceptance. No camera APIs are used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

from .diagnostics import DiagnosticError, _read_regular_file

MAGIC = b'A7CSTRT1'
RECORD_SIZE = 64
FIRMWARE_BCD = 0x252
FIRMWARE_VERSIONS = {0x252: '2.52', 0x253: '2.53', 0x260: '2.60', 0x270: '2.70'}
IN_PROGRESS = 0x7ffffffe
NOT_REACHED = 0x7fffffff
STAGES = {1: 'claimed', 2: 'resolve', 3: 'attr_init', 4: 'detach',
          5: 'stack', 6: 'create', 7: 'destroy', 8: 'finished'}
SYMBOLS = ('pthread_attr_init', 'pthread_attr_setdetachstate',
           'pthread_attr_setstacksize', 'pthread_create', 'pthread_attr_destroy')
OUTCOMES = {0: 'in_progress', 1: 'retryable_failure', 2: 'thread_created'}


def parse(data):
    if len(data) != RECORD_SIZE or data[:8] != MAGIC:
        raise DiagnosticError('Expected exactly 64 bytes with A7CSTRT1 magic')
    fields = struct.unpack_from('<14I', data, 8)
    schema, size, fw, attempt, stage, _, gate, mask, _, outcome, pid, failure, reserved, crc = fields
    result, destroyed = struct.unpack_from('<i', data, 28)[0], struct.unpack_from('<i', data, 40)[0]
    if schema != 1 or size != RECORD_SIZE or fw not in FIRMWARE_VERSIONS:
        raise DiagnosticError('Unsupported startup schema, size, or firmware BCD')
    if crc != zlib.crc32(data[:60]) & 0xffffffff:
        raise DiagnosticError('Startup snapshot CRC mismatch')
    if not attempt or stage not in STAGES or outcome not in OUTCOMES or mask & ~31 or reserved:
        raise DiagnosticError('Invalid startup attempt, stage, outcome, mask, or reserved field')
    if gate != (0 if outcome == 1 else 1):
        raise DiagnosticError('Startup outcome and post-attempt gate disagree')
    if destroyed != NOT_REACHED and destroyed < 0:
        raise DiagnosticError('pthread_attr_destroy must be a return code or not-reached')
    if outcome == 0:
        if stage == 8 or result != IN_PROGRESS or failure or destroyed != NOT_REACHED:
            raise DiagnosticError('In-progress startup record is inconsistent')
    elif outcome == 1:
        if stage not in (2, 3, 4, 5, 6) or failure != stage or result in (0, IN_PROGRESS, NOT_REACHED):
            raise DiagnosticError('Retryable startup failure lacks its precise cause')
        if stage == 2:
            if mask == 31 or result != -1 or destroyed != NOT_REACHED:
                raise DiagnosticError('Symbol-resolution failure is inconsistent')
        elif result < 0 or mask != 31 or (stage == 3) != (destroyed == NOT_REACHED):
            raise DiagnosticError('pthread startup failure is inconsistent')
    elif stage != 8 or result or failure or mask != 31 or destroyed == NOT_REACHED:
        raise DiagnosticError('Created-thread startup record is inconsistent')
    if stage >= 3 and mask != 31:
        raise DiagnosticError('pthread stages require all five resolved symbols')
    if outcome == 0 and stage in (1, 2) and mask:
        raise DiagnosticError('Pre-resolution startup stages must have an empty symbol mask')
    return {
        'ok': True, 'record_valid': True, 'schema_version': 1, 'record_bytes': RECORD_SIZE,
        'record_sha256': hashlib.sha256(data).hexdigest(),
        'firmware_version': FIRMWARE_VERSIONS[fw], 'firmware_bcd': f'0x{fw:08x}',
        'attempt': attempt, 'stage_id': stage, 'stage': STAGES[stage], 'result': result,
        'outcome': OUTCOMES[outcome], 'thread_created': outcome == 2,
        'retryable': outcome == 1, 'post_attempt_gate': gate, 'resolved_mask': mask,
        'missing_symbols': [name for i, name in enumerate(SYMBOLS) if not mask & (1 << i)],
        'destroy_result': None if destroyed == NOT_REACHED else destroyed,
        'failure_stage': None if not failure else STAGES[failure], 'pid': pid,
        'camera_io': False,
        'evidence_limits': {
            'freshness': 'PID and CRC do not prove a recent boot; /tmp may be unavailable or the copy may be stale.',
            'gate': 'Post-attempt gate is the intended outcome after the serialized snapshot, not an atomic live-memory read.',
            'worker': 'Thread creation does not prove worker execution, SD loading, transaction completion, or hardware acceptance.',
            'missing': 'A missing snapshot does not prove the hook was absent: diagnostic I/O is best effort.',
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path, help='Locally saved /tmp/a7cr.sync2.start')
    parser.add_argument('--output', type=Path, help='Write decoded JSON to this local path')
    args = parser.parse_args(argv)
    try:
        result = parse(_read_regular_file(args.snapshot, RECORD_SIZE, 'Startup snapshot'))
    except (DiagnosticError, OSError) as exc:
        print(json.dumps({'ok': False, 'record_valid': False, 'error': str(exc), 'camera_io': False}, ensure_ascii=False))
        return 1
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(rendered, encoding='utf-8')
    print(rendered, end='')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
