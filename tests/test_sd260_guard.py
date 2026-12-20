"""Compiled R2 worker and guard. Only the SDK and OS are modeled.

The second CPU makes a deadline decision before the paused service returns.
The caller does not remove a handle, unmap memory or change a file for it.
"""
import pytest

from sd260_boot_support import baseline, TMP
from sd260_guard_support import (Guarded, guarded, BIN_PATH, KEY, EXPIRED, OPEN, STOP_NEW,
                                 STAGING, STOP_STAGING, FINAL, STOP_DELIVERY, CLAIMED)
from sd260_restart import park_sd, resume_bin_read
from test_sd260_boot_recovery import changed
from test_sd260_integrated import inputs, session
from test_sd260_restart import interrupted_commit, assert_targets
from test_sd_native_contract import package
from test_sd_native_transaction import (BIN, BIN7, CP, CP_BACK, CP_STAGE, JOURNAL, PREPARE,
                                        durable, transaction_events as writes)
from tools.sd_lut import diagnostics
from tools.sd_lut.runtime.emulate import PowerCut


def paused(m, before, after):
    s = m.guard
    assert s.decision == before and s.started == 1 and s.returned == 0
    # The controller sees the live state, not the diagnostic on disk.
    m.cancel(after)
    assert m.control('duplicate') == 1
    assert m.guard.returned == 0 and m.guard.decision == after
    return dict(before=before, after=after, index=len(m.events), read_only=m.usr_ro,
                sd_handles=len(m.sd_handles), local_handles=len(m.fds),
                mapping_live=any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions()),
                worker_returned=False, claim_granted=False)


@pytest.mark.parametrize('case,op,offset,reply,status', [
    ('open', 'sd_open', None, None, EXPIRED),
    ('no-card', 'sd_open', None, None, EXPIRED),
    ('header', 'sd_read', 0, None, EXPIRED),
    ('body', 'sd_read', 8256, None, EXPIRED),
    ('eof', 'sd_read', 191452, None, EXPIRED),
    ('close', 'sd_close', None, None, EXPIRED),
    ('last-scan', 'sd_read', 0, None, EXPIRED),
    ('read-error', 'sd_read', 8256, -5, -131),
    ('close-error', 'sd_close', None, -5, -133),
    ('wait', 'sleep', None, None, EXPIRED),
    ('wait-eintr', 'sleep', None, -4, EXPIRED),
    ('wait-snapshot', 'after_write', None, None, EXPIRED),
])
def test_sdk_deadline(guarded, baseline, inputs, case, op, offset, reply, status, record_property):
    snapshot = {}

    def suspend(m, e):
        if e['op'] != op or snapshot:
            return
        if op.startswith('sd_') and (e['path'] != BIN_PATH or e.get('offset') != offset):
            return
        if op == 'after_write' and (e['path'] != TMP or
                diagnostics.parse(m.files[TMP].data)['lifecycle']['state'] != 'waiting'):
            return
        snapshot.update(paused(m, OPEN, STOP_NEW))
        assert m.usr_ro and m.usr_flags == m.initial_usr_flags and not writes(m)
        return reply

    absent = case == 'no-card' or case.startswith('wait')
    m = Guarded(guarded, baseline, inputs[1], fault=suspend, sd_present=not absent,
                sd_ready_after_scans=30 if case == 'last-scan' else 0)
    m.launch()
    result = m.complete(status)
    assert snapshot['mapping_live'] and snapshot['sd_handles'] == int(op == 'sd_read')
    assert snapshot['local_handles'] == int(op == 'after_write')
    assert result['changed_targets'] == 0 and durable(m.files) == durable(baseline)
    assert not writes(m) and not any(e['op'] == 'mount' for e in m.events)
    assert m.sd_scans == (31 if case == 'last-scan' else 1)
    assert m.guard.bin_close == (diagnostics.NOT_REACHED if absent else -5 if case=='close-error' else 0)
    assert m.guard.decision == STOP_NEW
    # After the deadline the sole permitted SDK call closes a valid handle.
    later = [e['op'] for e in m.events[snapshot['index']:]
             if e['op'].startswith('sd_') or e['op']=='sleep']
    assert later == (['sd_close'] if not absent and op != 'sd_close' else [])
    m.record(record_property, 'sdk-'+case, paused=snapshot, after_deadline=later,
             new_transaction=False, durable_unchanged=True)


@pytest.mark.parametrize('case,status', [
    ('unchanged', 0), ('replace', 0), ('wait-ready', 0), ('cancel-after-return',0),
    ('absent', -130), ('oversize', -132), ('partial', -131),
    ('v6', -90), ('v7', -90), ('v8r1', -90), ('v8r3', -90),
    ('no-identity', EXPIRED), ('no-memory', -160),
])
def test_return_and_single_delivery(guarded, baseline, inputs, session, case, status, record_property):
    key = (0, 0, 0) if case == 'no-identity' else KEY
    raw = {'unchanged':inputs[0], 'oversize':inputs[1]+b'!', 'partial':inputs[1][:-1],
           'v6':BIN, 'v7':BIN7, 'absent':None}.get(case, inputs[1])
    if case.startswith('v8r'):
        raw = package(int(case[-1]))

    def reject_log(m, e):
        # A simulated card logger would never return. This build must not enter it.
        assert not e['path'].endswith('A7CRSYN.LOG') and e['op'] != 'sd_write'
        if case == 'no-memory' and e['op'] == 'mmap':
            return -12

    m = Guarded(guarded, baseline, raw, key, fault=reject_log, sd_present=raw is not None,
                sd_ready_after_scans=1 if case == 'wait-ready' else 0)
    m.launch(retry=case == 'wait-ready')
    assert 0 < m.code['code_bytes'] <= 32768
    assert not m.control('claim')
    for i in range(3):
        other = list(key)
        other[i] += 1
        assert not m.control('cancel',other) and not m.control('claim',other)
    assert m.guard.decision == OPEN
    late = case == 'cancel-after-return'
    claim = not status and not late
    log = m.complete(status, claim=claim, expire_after_return=late)
    changed = not status and case != 'unchanged'
    expected = durable(baseline)
    if changed:
        expected[CP] = session.expected(raw)
    assert durable(m.files) == expected
    assert bool(writes(m)) == changed and log['changed_targets'] == int(changed)
    if case in ('no-identity','no-memory'):
        assert not m.sd_scans
    if case == 'absent':
        assert m.sd_scans == 31 and m.virtual_ns == 30_000_000_000
        assert sum(e['op']=='sd_open' for e in m.events) == 806
    if case == 'wait-ready':
        assert m.sd_scans == 2 and m.virtual_ns == 1_000_000_000
    n = len(m.events)
    assert m.invoke_hook(0)['gate'] == 1 and len(m.events) == n and len(m.created) == 1
    assert m.guard.decision == (STOP_DELIVERY if late else CLAIMED if claim else OPEN)
    m.record(record_property,'return-'+case, claim_granted=claim,
             new_transaction=bool(changed), durable_unchanged=not changed)


@pytest.mark.parametrize('case,op,path,initial,expected,cp_writes', [
    ('preflight', 'statfs', '/usr/share/app', OPEN, STOP_NEW, 0),
    ('remount', 'after_mount', '/usr', OPEN, STOP_NEW, 0),
    ('before-prepare', 'after_write', TMP, OPEN, STOP_NEW, 0),
    ('prepare', 'open', PREPARE, STAGING, STOP_STAGING, 0),
    ('backup', 'after_write', CP_BACK, STAGING, STOP_STAGING, 0),
    ('stage', 'after_write', CP_STAGE, STAGING, STOP_STAGING, 0),
    ('live', 'after_pwrite', CP, STAGING, STOP_STAGING, 2),
    ('mark-ready', 'after_write', JOURNAL+'.commit', STAGING, STOP_STAGING, 2),
    ('rename-in-flight', 'rename', JOURNAL+'.commit', FINAL, STOP_DELIVERY, 1),
    ('marked', 'after_rename', JOURNAL+'.commit', FINAL, STOP_DELIVERY, 1),
    ('retired', 'after_unlink', JOURNAL, FINAL, STOP_DELIVERY, 1),
    ('unmap', 'munmap', 'anonymous', FINAL, STOP_DELIVERY, 1),
    ('finished-record', 'after_write', '/tmp/jiritsu/a7cr.sd-diagnostic',
     FINAL, STOP_DELIVERY, 1),
])
def test_write_and_delivery_boundaries(guarded, baseline, inputs, session, case, op, path,
                                       initial, expected, cp_writes, record_property):
    snapshot = {}

    def suspend(m, e):
        if (e['op'], e['path']) != (op, path) or snapshot:
            return
        if case=='prepare' and not (e['flags'] & 64):
            return
        if case=='before-prepare' and m.files[TMP].data[164:168] != b'\xfe\xff\xff\x7f':
            return
        snapshot.update(paused(m, initial, expected))
        snapshot['committed'] = any(event['op']=='after_rename' and
                                     event['path']==JOURNAL+'.commit' for event in m.events)
        snapshot['tmp_ok'] = diagnostics.parse(m.files[TMP].data)['transaction_ok']
        assert not m.sd_handles

    keep = expected == STOP_DELIVERY
    m = Guarded(guarded, baseline, inputs[1], fault=suspend)
    m.launch()
    log = m.complete(0 if keep else EXPIRED)
    assert snapshot['tmp_ok'] == (case == 'finished-record')
    assert snapshot['committed'] == (keep and case != 'rename-in-flight')
    assert m.guard.decision == expected and log['changed_targets'] == 1
    correct = durable(baseline)
    if keep:
        correct[CP] = session.expected(inputs[1])
    assert durable(m.files) == correct and JOURNAL not in m.files
    assert bool(writes(m)) == (initial != OPEN)
    assert sum(e['op']=='after_pwrite' for e in m.events) == cp_writes
    rolled_back = expected == STOP_STAGING
    assert log['rollback_status'] == (0 if rolled_back else diagnostics.NOT_REACHED)
    m.record(record_property, 'write-'+case, paused=snapshot, rollback=rolled_back,
             durable_unchanged=not keep, new_transaction=initial!=OPEN, claim_granted=False)


def test_restore_changed_language_before_installing_cp(guarded, baseline, changed, record_property):
    snap = {}

    def cancel_on_first(m, e):
        if e['op']=='after_rename' and e['path'].endswith('.a7s2-stage') and not snap:
            assert m.files[e['target']].data != baseline[e['target']].data
            snap.update(paused(m, STAGING, STOP_STAGING))

    m = Guarded(guarded, baseline, changed, fault=cancel_on_first)
    m.launch()
    log = m.complete(EXPIRED)
    assert snap and log['changed_targets'] == 71 and log['rollback_status'] == 0
    assert durable(m.files) == durable(baseline)
    assert not any(e['op']=='after_pwrite' for e in m.events)
    assert len([e for e in m.events if e['op']=='after_rename']) == 2
    m.record(record_property,'write-restore-language', paused=snap, rollback=True,
             initial_targets=71, new_transaction=True, durable_unchanged=True, claim_granted=False)


def test_deadline_does_not_release_live_handle(guarded, baseline, inputs, record_property):
    m = Guarded(guarded, baseline, inputs[1])
    m.launch()
    log = park_sd(m, 'read')
    assert not log['transaction_ok'] and not writes(m)
    snap = paused(m, OPEN, STOP_NEW)
    assert snap['mapping_live'] and m.sd_handles == {1:BIN_PATH}
    assert m.guard.bin_close == diagnostics.NOT_REACHED and not m.guard.returned
    assert not any(e['op']=='sd_read' for e in m.events)
    final = resume_bin_read(m)
    assert final['final_status'] == m.guard.status == EXPIRED
    assert m.guard.returned and not m.control('claim') and not writes(m)
    assert not any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions())
    assert [e['op'] for e in m.events if e['op'].startswith('sd_')] == [
        'sd_open', 'sd_read', 'sd_close']
    assert durable(m.files) == durable(baseline)
    m.record(record_property, 'parked-read', paused=snap, delayed_service_return=True,
             durable_unchanged=True, new_transaction=False, claim_granted=False)


@pytest.mark.parametrize('marked', [False, True], ids=['before', 'after'])
def test_old_journal_precedes_early_stop(guarded, baseline, inputs, session, changed,
                                        marked, record_property):
    def factory(files, raw, **options):
        return Guarded(guarded, files, raw, **options)

    interrupted = interrupted_commit(factory, baseline, changed, marked)
    # A fresh process has no live owner from the interrupted one. A late
    # deadline message naming that process must not stop this new instance.
    m = Guarded(guarded, interrupted, inputs[1], key=(35, 2, 12))
    assert not m.control('cancel', KEY) and not m.control('claim', KEY)
    m.cancel(STOP_NEW)
    m.launch()
    log = m.complete(EXPIRED)
    assert log['initial_recovery_status'] == 0 and not m.sd_scans and not m.sd_handles
    assert not any(e['op'].startswith('sd_') for e in m.events)
    assert JOURNAL not in m.files and CP_BACK not in m.files
    if marked:
        assert_targets(m, baseline, changed, session)
    else:
        assert durable(m.files) == durable(baseline)
    assert sum(e['op']=='after_pwrite' for e in m.events) == int(not marked)
    # Start again only after the previous worker returned and with new state.
    later = Guarded(guarded, m.files, changed if marked else inputs[0], key=(36,2,13))
    assert not later.control('cancel', m.key) and not later.control('claim', m.key)
    later.launch()
    assert later.complete(0,claim=True)['changed_targets'] == 0
    assert not writes(later) and durable(later.files) == durable(m.files)
    m.record(record_property, 'recovery-'+('marked' if marked else 'unmarked'),
             initial_targets=71, prior_commit=marked, retained=marked, no_sdk_on_recovery=True,
             new_transaction=False, claim_granted=False, later_unchanged=True,
             later_guard=later.guard._asdict())


@pytest.mark.parametrize('fault', ['rollback', 'restore', 'after-marker'])
def test_recovery_errors_do_not_authorize(guarded, baseline, inputs, session, fault, record_property):
    snapshot = {}

    def inject(m, e):
        if fault == 'restore':
            if e['op']=='after_mount' and not snapshot:
                snapshot.update(paused(m, OPEN, STOP_NEW))
            if e['op']=='mount' and e['flags'] & 1:
                return -16
        elif fault == 'rollback':
            if e['op']=='after_pwrite' and not snapshot:
                snapshot.update(paused(m, STAGING, STOP_STAGING))
            if e['op']=='pwrite' and snapshot:
                return -5
        elif e['op']=='after_rename' and e['path']==JOURNAL+'.commit':
            snapshot.update(paused(m, FINAL, STOP_DELIVERY))
            raise PowerCut()

    m = Guarded(guarded, baseline, inputs[1], fault=inject)
    m.launch()
    if fault == 'after-marker':
        assert m.run_created_worker()['power_cut'] and not m.guard.returned
        assert m.guard.decision == STOP_DELIVERY and not m.control('claim')
    elif fault == 'restore':
        log = m.complete(-184, restored=False)
        assert log['primary_status'] == EXPIRED and not writes(m) and not m.usr_ro
        assert durable(m.files) == durable(baseline)
    else:
        log = m.complete(-125)
        assert log['primary_status'] == EXPIRED and log['rollback_status'] == -125
    assert snapshot and (JOURNAL in m.files) == (fault != 'restore')
    kept = fault == 'after-marker'
    expected = durable(baseline)
    if kept:
        expected[CP] = session.expected(inputs[1])
    recovered = Guarded(guarded, m.files, None, key=(35,2,12))
    recovered.cancel(STOP_NEW)
    recovered.launch()
    assert recovered.complete(EXPIRED)['initial_recovery_status'] == 0
    assert not recovered.sd_scans and durable(recovered.files) == expected
    assert recovered.usr_ro and not recovered.control('claim')
    m.record(record_property, 'error-'+fault, paused=snapshot, prior_commit=kept,
             new_transaction=fault!='restore', claim_granted=False,
             simulated_reboot=True, reboot_initial_mount_read_only=True,
             recovered_guard=recovered.guard._asdict(), retained=kept)
