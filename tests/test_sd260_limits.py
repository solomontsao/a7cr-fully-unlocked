"""Boundaries of the R2 boot contract. The OS and storage are simulations."""
import pytest

from sd260_boot_support import TMP, ap_factory, baseline
from test_sd260_boot_recovery import changed, torn
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CAPABILITY, CP, durable
from test_sd_runtime import PREPARE
from tools.sd_lut import diagnostics


def test_persistent_restore_failure_is_visible_and_stops_before_sd(
        ap_factory, baseline, torn, inputs, record_property):
    attempts = 0

    def reject_restore(m, event):
        nonlocal attempts
        if event['op'] == 'mount' and event['flags'] & 1:
            attempts += 1
            assert attempts <= 2
            return -16

    m = ap_factory(torn, inputs[1], fault=reject_restore)
    # Deliberately avoid the success fixture's final mount assertion. The
    # mocked OS refuses *every* attempt to put the volume back to read-only.
    m.launch()
    report = m.run_created_worker()
    assert report['status'] == -184 and attempts == 2
    assert m.initial_usr_flags & 1 and not m.usr_ro
    assert not m.fds and not m.sd_handles and not m.sd_scans
    assert not any(e['op'].startswith('sd_') for e in m.events)
    assert durable(m.files) == durable(baseline)
    log = diagnostics.parse(m.files[TMP].data)
    assert log['primary_status'] == log['restore_mount_status'] == -182
    assert log['first_failure']['stage'] == 'restore_mount'
    assert log['mount']['final_flags'] is None
    assert log['final_status'] == -184 and not log['transaction_ok']
    record_property('persistent_restore_error', report['status'])
    record_property('simulated_mount_left_writable', not m.usr_ro)


@pytest.mark.parametrize('boundary,status', [('mount',-180),('descriptor',-88),('prepare',-103)])
def test_short_progress_does_not_reset_interrupt_budget(
        ap_factory, baseline, inputs, boundary, status, record_property):
    offsets = []
    operation, path, at = {'mount':('read','/proc/self/mounts',0),
                           'descriptor':('read',CP,CAPABILITY),
                           'prepare':('write',PREPARE,0)}[boundary]

    def interrupt(m, event):
        if event['op'] == operation and event['path'] == path:
            offsets.append(event['offset'])
            assert len(offsets) <= 5
            return 9 if len(offsets) == 3 else -4

    m = ap_factory(baseline, inputs[1], fault=interrupt)
    log = m.boot(status)
    assert offsets == [at,at,at,at+9,at+9]
    assert not log['transaction_ok'] and durable(m.files) == durable(baseline)
    record_property('interrupted_after_short_progress', status)
