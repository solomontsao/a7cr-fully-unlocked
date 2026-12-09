"""Independent byte vectors for the 64-byte startup wire contract."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import zlib

import pytest

from tools.sd_lut import startup_diagnostics as d
from tools.sd_lut.diagnostics import DiagnosticError

ROOT = Path(__file__).resolve().parents[1]


def record(*changes):
    out = bytearray(64)
    out[:8] = b'A7CSTRT1'
    struct.pack_into('<14I', out, 8, 1, 64, 0x252, 1, 8, 0, 1, 31, 0, 2, 123, 0, 0, 0)
    for at, fmt, value in changes:
        struct.pack_into('<' + fmt, out, at, value)
    struct.pack_into('<I', out, 60, zlib.crc32(out[:60]))
    return bytes(out)


def failure(stage=6):
    return record((24, 'I', stage), (28, 'i', 11), (32, 'I', 0),
                  (44, 'I', 1), (52, 'I', stage))


def test_success_is_thread_start_evidence_only():
    result = d.parse(record())
    assert result['thread_created'] and not result['retryable'] and result['post_attempt_gate'] == 1
    assert result['stage'] == 'finished' and result['destroy_result'] == 0
    assert result['failure_stage'] is None and result['pid'] == 123
    assert result['camera_io'] is False
    assert 'not prove' in result['evidence_limits']['worker']
    assert 'not an atomic' in result['evidence_limits']['gate']


@pytest.mark.parametrize('stage', [4, 5, 6])
def test_error_and_cleanup_return_codes_are_independent(stage):
    data = bytearray(failure(stage))
    struct.pack_into('<I', data, 40, 22)
    struct.pack_into('<I', data, 60, zlib.crc32(data[:60]))
    result = d.parse(bytes(data))
    assert result['retryable'] and result['result'] == 11 and result['destroy_result'] == 22
    assert result['stage_id'] == stage and result['failure_stage'] == d.STAGES[stage]


def test_create_success_with_destroy_warning_keeps_once_gate():
    result = d.parse(record((40, 'I', 22)))
    assert result['thread_created'] and result['destroy_result'] == 22 and not result['retryable']


def test_resolve_failure_and_running_snapshot():
    failed = record((24, 'I', 2), (28, 'i', -1), (32, 'I', 0), (36, 'I', 23),
                    (40, 'I', d.NOT_REACHED), (44, 'I', 1), (52, 'I', 2))
    assert d.parse(failed)['missing_symbols'] == ['pthread_create']
    running = record((24, 'I', 6), (28, 'I', d.IN_PROGRESS),
                     (40, 'I', d.NOT_REACHED), (44, 'I', 0))
    result = d.parse(running)
    assert result['outcome'] == 'in_progress' and not result['thread_created']


@pytest.mark.parametrize('at,fmt,value', [
    (8, 'I', 2), (12, 'I', 63), (16, 'I', 0x251), (20, 'I', 0),
    (24, 'I', 0), (24, 'I', 9), (24, 'I', 6), (28, 'i', 11),
    (32, 'I', 0), (36, 'I', 32), (36, 'I', 23), (40, 'i', -1),
    (40, 'I', d.NOT_REACHED), (44, 'I', 3), (44, 'I', 0),
    (52, 'I', 6), (56, 'I', 1),
])
def test_repaired_crc_cannot_bypass_schema(at, fmt, value):
    with pytest.raises(DiagnosticError):
        d.parse(record((at, fmt, value)))


@pytest.mark.parametrize('size', [0, 8, 32, 63, 65, 128])
def test_short_long_and_legacy_records_rejected(size):
    with pytest.raises(DiagnosticError):
        d.parse((record() + bytes(64))[:size])


@pytest.mark.parametrize('at', [0, 8, 24, 40, 60, 63])
def test_record_corruption_rejected(at):
    data = bytearray(record())
    data[at] ^= 1
    with pytest.raises(DiagnosticError):
        d.parse(bytes(data))


def test_cli_is_local_and_emits_reviewable_json(tmp_path):
    source = tmp_path / 'startup.bin'
    output = tmp_path / 'startup.json'
    source.write_bytes(record())
    command = [sys.executable, '-I', str(ROOT / 'scripts/inspect_sd_startup.py'), str(source), '--output', str(output)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0
    assert json.loads(result.stdout) == json.loads(output.read_text())
    assert json.loads(result.stdout)['thread_created']
    source.write_bytes(b'bad')
    result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    assert result.returncode == 1 and not json.loads(result.stdout)['record_valid']
