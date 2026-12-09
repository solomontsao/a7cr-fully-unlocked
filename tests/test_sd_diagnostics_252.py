"""Independent schema-2 vectors; schema-1 keeps its original strict contract."""
import struct
import pytest
from test_sd_diagnostics_format import record, patched
from tools.sd_lut import diagnostics as d


def vector():
    # A completed first attempt, with no wait, generated without the worker.
    return patched(record(), (8, 'I', 2), (16, 'I', 0x252),
                   (216, 'I', 1), (228, 'i', d.NOT_REACHED),
                   (236, 'I', 3), (244, 'I', 1))


def waiting():
    return patched(vector(), (20, 'I', 2),
                   (24, 'i', d.IN_PROGRESS), (28, 'i', -130),
                   (44, 'I', 3), (56, 'I', 0), (60, 'I', 0), (64, 'I', 0),
                   (128+3*4, 'i', -130), (128+17*4, 'i', d.NOT_REACHED),
                   (200, 'I', 1), (204, 'i', d.NOT_REACHED),
                   (220, 'I', 1), (224, 'I', 1000),
                   (228, 'i', d.IN_PROGRESS), (236, 'I', 2), (240, 'i', -130))


def test_completed_v252_and_v251_identity_are_distinct():
    new = d.parse(vector())
    assert new['schema_version'] == 2 and new['firmware_version'] == '2.52'
    assert new['transaction_ok']
    assert new['lifecycle']['attempt_count'] == 1
    assert new['lifecycle']['wait_count'] == 0
    assert new['lifecycle']['bin_scan_count'] == 1
    assert d.parse(record())['lifecycle'] is None


def test_waiting_snapshot_is_observation_not_success_or_sdk_timeout():
    out = d.parse(waiting())
    assert not out['transaction_ok'] and not out['flags']['worker_finished']
    assert out['lifecycle']['state'] == 'waiting'
    assert out['lifecycle']['last_attempt_status'] == -130
    assert out['lifecycle']['requested_wait_ms'] == 1000
    assert 'not elapsed time' in out['lifecycle']['timing_note']
    assert out['first_failure']['stage'] == 'bin_validate'


def test_final_attempt_after_thirty_waits():
    out = d.parse(patched(vector(), (216, 'I', 31), (220, 'I', 30),
                          (224, 'I', 30000), (228, 'i', 0),
                          (232, 'I', 90), (244, 'I', 31)))
    assert out['transaction_ok'] and out['lifecycle']['attempt_limit'] == 31


def test_allocation_failure_has_zero_attempts():
    raw = patched(vector(), (20, 'I', 4), (24, 'i', -160), (28, 'i', -160),
                  (32, 'i', d.NOT_REACHED), (44, 'I', 0), (56, 'I', 0),
                  (60, 'I', 0), (64, 'I', 0),
                  (112, 'Q', d.UNKNOWN_MOUNT), (120, 'Q', d.UNKNOWN_MOUNT),
                  (128, 'i', -160), (216, 'I', 0), (240, 'i', -160), (244, 'I', 0))
    out = d.parse(raw)
    assert out['lifecycle']['attempt_count'] == 0 and not out['transaction_ok']


@pytest.mark.parametrize('offset,fmt,value', [
    (16,'I',0x251), (8,'I',1), (216,'I',32), (216,'I',2),
    (220,'I',31), (224,'I',1), (228,'i',0), (232,'I',1),
    (236,'I',0), (236,'I',1), (236,'I',2), (240,'i',1), (244,'I',2),
    (240,'i',d.IN_PROGRESS), (240,'i',d.NOT_REACHED), (240,'i',-130),
    (24,'i',d.IN_PROGRESS),
])
def test_invalid_finished_lifecycle_vectors_rejected(offset,fmt,value):
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(vector(), (offset,fmt,value)))


@pytest.mark.parametrize('offset,fmt,value', [
    (216,'I',0), (220,'I',0), (220,'I',2), (232,'I',5),
    (236,'I',3), (240,'i',0), (228,'i',d.NOT_REACHED),
])
def test_invalid_waiting_vectors_rejected(offset,fmt,value):
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(waiting(), (offset,fmt,value)))


@pytest.mark.parametrize('value', [0, 5, -5, -2147483648, 0x7fffffff])
def test_raw_sdk_open_status_is_not_treated_as_errno_only(value):
    out = d.parse(patched(vector(), (248,'i',value)))
    assert out['lifecycle']['last_bin_open_result'] == value


def test_early_running_snapshot_with_no_attempt_is_valid():
    raw = patched(vector(), (20,'I',0), (24,'i',d.IN_PROGRESS),
                  (28,'i',d.NOT_REACHED), (56,'I',0), (60,'I',0), (64,'I',0),
                  (112,'Q',d.UNKNOWN_MOUNT), (120,'Q',d.UNKNOWN_MOUNT),
                  (128,'i',d.IN_PROGRESS), (128+17*4,'i',d.NOT_REACHED),
                  (200,'I',1), (204,'i',d.NOT_REACHED), (216,'I',0),
                  (236,'I',1), (240,'i',d.IN_PROGRESS), (244,'I',0))
    out = d.parse(raw)
    assert not out['transaction_ok'] and out['lifecycle']['state'] == 'running'


def test_finished_success_without_any_attempt_is_rejected():
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(vector(), (216,'I',0), (244,'I',0)))


def test_success_without_a_bin_scan_is_rejected():
    with pytest.raises(d.DiagnosticError):
        d.parse(patched(vector(), (244,'I',0)))
