"""Colour boot, recovery, overlapping loads and worker reentry, all in RAM.

Only modeled durable files survive process replacement. A completed syscall
is the cut boundary. Mounts, hook calls and CP load order are test inputs.
"""
import struct

import pytest

from sd260_boot_support import SD_LOG, TMP, ap_factory, baseline
from sd260_restart import first_frame, park_sd, record, reenter, resume_bin_read
from sd260_session import sha, window
from test_sd260_boot_recovery import changed, recovered_before_card, torn
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CP, CP_BACK, JOURNAL, durable, transaction_events
from tools.native_recipe.boot_snapshot import BootSnapshotGate
from tools.sd_lut import diagnostics
from tools.sd_lut.native_bin import NativeBIN
from tools.sd_lut.runtime.emulate import File, PowerCut
from tools.sd_lut.runtime.oracle import check_resources


def assert_targets(m, baseline, raw, session):
    expected = durable(baseline)
    actual = durable(m.files)
    assert len(actual) == 71 and actual.keys() == expected.keys()
    session.verify(actual[CP], raw)
    counts = check_resources({p: data for p, data in expected.items() if p != CP},
                             actual, NativeBIN.parse(raw).legacy.raw)
    assert (counts['language_files'], counts['names'], counts['exact_icons']) == (68, 408, 24)
    assert all(actual[p] != expected[p] for p in expected)


def interrupted_commit(ap_factory, baseline, changed, committed):
    def cut(m, e):
        when = 'after_rename' if committed else 'rename'
        if e['op'] == when and e['path'] == JOURNAL+'.commit':
            assert e['target'] == JOURNAL
            raise PowerCut()

    source = ap_factory(baseline, changed, fault=cut)
    source.boot(None)
    pending = source.files
    assert struct.unpack_from('<II', pending[JOURNAL].data, 20) == (71, int(committed))
    assert (JOURNAL+'.commit' in pending) != committed
    assert pending[CP_BACK].data == window(baseline[CP].data)
    # Both cuts leave a *complete*, readable new image and UI. Only the
    # durable marker distinguishes which version survives AP recovery.
    assert all(pending[p].data != f.data for p, f in baseline.items())
    return pending


@pytest.mark.parametrize('committed', [False, True], ids=['before-marker', 'after-marker'])
def test_cp_load_straddles_no_card_recovery(
        ap_factory, baseline, inputs, session, changed, committed, record_property):
    """A complete image may be visible on either side of the journal rename."""
    pending = interrupted_commit(ap_factory, baseline, changed, committed)
    current = ap_factory(pending, None, sd_present=False)

    def recover():
        log = current.boot(-130)
        assert not log['changed_targets'] and current.sd_scans == 31
        assert current.virtual_ns == 30_000_000_000
        assert current.sd_files == {} and not current.sd_handles
        recovered_before_card(current)
        assert len([e for e in current.events if e['op'] == 'sd_open']) == 806
        if committed:
            assert not any(e['op'] == 'pwrite' for e in current.events)
            assert_targets(current, baseline, changed, session)
        else:
            assert durable(current.files) == durable(baseline)

    early = first_frame(session, current.files[CP].data, changed, after_load=recover)
    final = first_frame(session, current.files[CP].data, changed if committed else inputs[0])
    assert (early['cp_sha256'] == final['cp_sha256']) == committed
    assert (early['frame_sha256'] == final['frame_sha256']) == committed
    record(record_property, marker_committed=committed, no_card_scans=current.sd_scans,
           loaded_before_recovery=early, loaded_after_recovery=final,
           same_first_frame=early['frame_sha256'] == final['frame_sha256'])


def test_lost_launch_collision_then_callback_finishes_before_factory(
        ap_factory, baseline, inputs, session, record_property):
    """Both initial entries can return without a worker when create fails."""
    m = ap_factory(baseline, inputs[1], slide=0x40000000)
    failed = m.begin_paused_hook(1, 'pthread_create', failure='create')
    assert failed == {'gate': 1, 'attempts': 1}
    assert m.invoke_hook(0) == failed and not m.created
    assert m.resume_hook() == {'gate': 0, 'attempts': 1}
    first = m.start_snapshot()
    assert first['retryable'] and first['failure_stage'] == 'create'
    assert not m.created and not m.worker_runs and TMP not in m.files
    assert durable(m.files) == durable(baseline) and not m.sd_scans
    # A later activation is explicit. The two original calls give no retry
    # guarantee if the losing hook has already returned.
    latched = m.begin_paused_hook(0, 'pthread_attr_destroy', failure='destroy')
    assert latched == {'gate': 1, 'attempts': 2} and m.created == [m.entry]
    assert m.start_snapshot()['outcome'] == 'in_progress'
    assert m.invoke_hook(1) == latched
    result = m.run_created_worker()
    assert not result['camera_io'] and not m.accelerate_crc and not m.crc_calls
    assert result['status'] == 0 and result['changed'] == 1
    assert m.start_snapshot()['stage'] == 'destroy'
    assert diagnostics.parse(m.files[TMP].data)['transaction_ok']
    assert diagnostics.parse(m.sd_files[SD_LOG])['transaction_ok']
    assert m.resume_hook() == latched
    last = m.start_snapshot()
    assert last['thread_created'] and not last['retryable'] and last['destroy_result'] == 11
    assert m.usr_ro and not m.fds and not m.sd_handles and m.worker_runs == 1
    reenter(m)
    assert durable(m.files) == durable(baseline) | {CP: m.files[CP].data}
    frame = first_frame(session, m.files[CP].data, inputs[1], parameter=0)
    assert frame['full_reset']
    record(record_property, initial_worker_count=0, host_retry=True, worker_count=m.worker_runs,
           create_error=first['result'], destroy_error=last['destroy_result'], reset=frame)


@pytest.mark.parametrize('operation', ['read', 'write'], ids=['bin-read', 'log-write'])
def test_unreturned_sdk_call_after_rollback_then_new_boot(
        ap_factory, torn, baseline, inputs, changed, session, operation, record_property):
    """Leave the call pending until the host discards the entire AP session."""
    old_log = {SD_LOG: b'prior record'}
    m = ap_factory(torn, changed, sd_files=old_log)
    m.launch(retry=True)
    log = park_sd(m, operation)
    writing = operation == 'write'
    assert log['initial_recovery_status'] == 0
    assert m.usr_ro and not m.fds and m.sd_scans == 1 and not m.virtual_ns
    assert m.sd_handles == ({2: SD_LOG} if writing else {1: 'A:/A7CR6.BIN'})
    assert log['lifecycle']['state'] == ('finished' if writing else 'running')
    assert log['transaction_ok'] == writing
    assert not log['sd_io']['write_result_recorded'] and not log['sd_io']['close_result_recorded']
    assert m.sd_files == ({SD_LOG: b''} if writing else old_log)
    assert not any(e['op'] == 'sd_'+operation for e in m.events)
    assert not any(e['op'] == 'sleep' for e in m.events)
    retired = next(i for i, e in enumerate(m.events)
                   if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
    first_sd = next(i for i, e in enumerate(m.events) if e['op'].startswith('sd_'))
    assert retired < first_sd
    mounts = [e['flags'] for e in m.events if e['op'] == 'after_mount']
    assert mounts == [m.initial_usr_flags & ~1, m.initial_usr_flags] * (1+int(writing))
    allocated, = [e['length'] for e in m.events if e['op'] == 'mmap']
    released = [e['length'] for e in m.events if e['op'] == 'munmap']
    assert released == ([allocated] if writing else [])
    assert any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions()) != writing
    if writing:
        assert log['sd_io']['open_result'] == 0 and m.reg(2) == 256
        assert_targets(m, baseline, changed, session)
    else:
        assert m.reg(2) == 64 and not m.sd_pos and durable(m.files) == durable(baseline)
    # Start a new process with only the modeled durable files. No watchdog,
    # SDK cancellation, elapsed-time bound or worker completion is implied.
    next_boot = ap_factory(m.files, None, sd_present=False)
    assert not next_boot.sd_handles and TMP not in next_boot.files
    done = next_boot.boot(-130)
    assert not transaction_events(next_boot) and next_boot.sd_scans == 31
    assert durable(next_boot.files) == durable(m.files)
    frame = first_frame(session, next_boot.files[CP].data, changed if writing else inputs[0],
                        parameter=0)
    record(record_property, sdk_entry=operation, sdk_returned=False, hooks_reentered=2,
           live_mapping_bytes=0 if writing else allocated, live_sd_handles=len(m.sd_handles),
           tmp_state=log['lifecycle']['state'], tmp_transaction_ok=log['transaction_ok'],
           log_truncated=writing, fresh_ap_status=done['final_status'], fresh_cp=frame)


def test_first_cp_loaded_after_recovery_before_last_scan_commit(
        ap_factory, torn, baseline, inputs, changed, session, record_property):
    """The same AP invocation can roll back, wait and publish different bytes."""
    for candidate in (inputs[0], changed):
        # This check belongs to the host. No claim that a camera refuses
        # the torn image, nor is it executed as part of this replay.
        with pytest.raises(ValueError, match='Full AP output'):
            session.start(torn[CP].data, candidate)
    m = ap_factory(torn, changed, sd_drive='Z', sd_ready_after_scans=30)
    m.launch()
    parked = park_sd(m, 'read')
    assert parked['lifecycle']['attempt_count'] == m.sd_scans == 31
    assert m.sd_handles == {1: 'Z:/A7CR6.BIN'} and not m.sd_pos
    assert len([e for e in m.events if e['op'] == 'sd_open']) == 806
    assert m.virtual_ns == 30_000_000_000
    assert m.usr_ro and durable(m.files) == durable(baseline)
    recovered_before_card(m)

    def finish():
        done = resume_bin_read(m)
        assert done['transaction_ok'] and done['changed_targets'] == 71
        assert done['lifecycle']['bin_scan_count'] == m.sd_scans == 31
        assert diagnostics.parse(m.sd_files['Z:/A7CRSYN.LOG'])['transaction_ok']
        assert_targets(m, baseline, changed, session)

    early = first_frame(session, m.files[CP].data, inputs[0], after_load=finish)
    after = first_frame(session, m.files[CP].data, changed)
    assert early['frame_sha256'] != after['frame_sha256']
    assert early['cp_sha256'] == sha(baseline[CP].data)
    assert after['cp_sha256'] == sha(m.files[CP].data)
    record(record_property, host_rejected_torn_image=True, scans=m.sd_scans,
           requested_wait_ms=m.virtual_ns // 1_000_000, sdk_returned=True,
           loaded_before_bin_read=early, loaded_after_commit=after, same_first_frame=False)


def test_committed_targets_persist_after_denied_final_remount(
        ap_factory, baseline, changed, session, record_property):
    """A fresh process inherits the files, but mount flags come from the OS."""
    def refuse(m, event):
        if event['op'] == 'mount' and event['flags'] & 1:
            return -16

    old_log = {SD_LOG: b'prior record'}
    m = ap_factory(baseline, changed, sd_files=old_log, fault=refuse)
    m.launch()
    result = m.run_created_worker()
    assert not result['camera_io'] and not m.accelerate_crc and not m.crc_calls
    assert result['status'] == -184 and not m.usr_ro and m.initial_usr_flags & 1
    assert not m.fds and not m.sd_handles
    assert sum(1 for e in m.events if e['op'] == 'mount' and e['flags'] & 1) == 1
    assert not any(e['path'].endswith('.LOG') for e in m.events)
    assert m.sd_files == old_log
    log = diagnostics.parse(m.files[TMP].data)
    assert log['primary_status'] == 0 and log['restore_mount_status'] == -182
    assert log['final_status'] == -184 and not log['transaction_ok']
    assert log['first_failure'] == dict(stage='restore_mount', stage_id=16,
                                        result=-182, target=None)
    assert log['mount']['final_flags'] is None
    assert_targets(m, baseline, changed, session)
    reenter(m)
    next_mounts = []
    for readonly in (False, True):
        new = ap_factory(m.files, changed, usr_readonly=readonly, sd_files=m.sd_files)
        again = new.boot(0)
        assert not again['changed_targets'] and not transaction_events(new)
        assert new.usr_ro == readonly and not any(e['op'] == 'mount' for e in new.events)
        assert durable(new.files) == durable(m.files)
        assert diagnostics.parse(new.sd_files[SD_LOG])['transaction_ok']
        next_mounts.append(again['mount'])
    assert [r['final_flags'] for r in next_mounts] == [m.usr_flags, m.initial_usr_flags]
    record(record_property, status=result['status'], completion=log['primary_status'],
           final_mount_status=log['restore_mount_status'], remount_attempts=1,
           left_writable=not m.usr_ro, known_drive_log_untouched=m.sd_files == old_log,
           committed_cp_sha256=sha(m.files[CP].data), fresh_process_mounts=next_mounts)


def test_gate_withholds_early_load_then_consumes_one_recovered_snapshot(
        ap_factory, baseline, changed, inputs, session, record_property):
    """Positive control for the exact pre-marker cut in the load-order test."""
    pending = interrupted_commit(ap_factory, baseline, changed, False)
    reference = durable(baseline)
    raw = inputs[0]
    observed = []

    def inspect(m, e):
        point = (e['op'], e['path'])
        if point in (('read', JOURNAL), ('after_pwrite', CP), ('after_unlink', JOURNAL),
                     ('sd_open', 'A:/A7CR6.BIN'), ('sd_write', SD_LOG), ('sd_close', SD_LOG)):
            assert not gate.ready(owner) and not gate.ready(wrong)
            assert not gate.run_worker(owner) and gate.claim() is None
            observed.append(point)
            if point == ('sd_write', SD_LOG):
                # Even the real completion snapshot precedes callback return.
                assert diagnostics.parse(m.files[TMP].data)['transaction_ok']

    m = ap_factory(pending, raw, fault=inspect)
    gate = BootSnapshotGate(m, raw, reference)
    other = BootSnapshotGate(ap_factory(baseline, raw), raw, reference)
    wrong = other.claim()
    assert wrong is not None and gate.select_once(wrong) is None
    assert not gate.run_worker(None) and not gate.run_worker(wrong)
    owner = gate.claim()
    assert owner is not None and gate.claim() is None and not gate.ready(owner)
    assert not gate.run_worker(wrong) and not m.events and m.worker_runs == 0
    assert gate.run_worker(owner) and m.worker_runs == 1
    assert list(dict.fromkeys(observed)) == [
        ('read', JOURNAL), ('after_pwrite', CP), ('after_unlink', JOURNAL),
        ('sd_open', 'A:/A7CR6.BIN'), ('sd_write', SD_LOG), ('sd_close', SD_LOG)]
    assert durable(m.files) == reference and gate.select_once(wrong) is None
    assert not gate.ready(wrong) and gate.ready(owner) and gate.ready(owner)
    assert not gate.run_worker(owner) and gate.claim() is None
    reused = BootSnapshotGate(m, raw, reference)
    reused_owner = reused.claim()
    assert not reused.run_worker(reused_owner) and reused.select_once(reused_owner) is None
    # Replace the mutable AP file objects before consumption. No subsequent
    # host read may change the exact version captured at callback return.
    for p in reference:
        m.files[p].data = pending[p].data
    snapshot = gate.select_once(owner)
    assert snapshot is not None and snapshot.files == reference
    assert snapshot.source_bin == raw and len(snapshot.files) == 71
    assert not gate.ready(owner) and gate.select_once(owner) is None and m.worker_runs == 1
    with pytest.raises(TypeError):
        snapshot.files[CP] = pending[CP].data
    assert all(snapshot.files[p] != m.files[p].data for p in reference)
    frame = first_frame(session, snapshot.files[CP], snapshot.source_bin)
    assert frame['cp_sha256'] == sha(baseline[CP].data)
    record(record_property, custom_snapshot_grants=1, host_gate=True,
           refused_during=[p[0] for p in dict.fromkeys(observed)], immutable_targets=71,
           native_boot_verified=False, delivered=frame)


@pytest.fixture(scope='module')
def success_logs(ap_factory, baseline, inputs):
    m = ap_factory(baseline, inputs[0])
    assert m.boot(0)['transaction_ok'] and durable(m.files) == durable(baseline)
    return m.files[TMP].data, m.sd_files[SD_LOG]


@pytest.mark.parametrize('case,expected_status', [
    ('no-card', -130), ('mount-denied', -184), ('old-tmp', 0),
    ('late-ui-change', 0), ('late-cp-change', 0), ('late-journal', 0),
])
def test_gate_rejects_stale_or_incomplete_results(
        ap_factory, torn, baseline, inputs, success_logs, case, expected_status, record_property):
    """Denial applies only to custom data. The native system is not simulated."""
    tmp, sd = success_logs
    assert diagnostics.parse(tmp)['transaction_ok'] and diagnostics.parse(sd)['transaction_ok']
    raw = inputs[0]
    probes = []

    def fault(m, e):
        if e['op'] == 'sleep':
            assert not gate.ready(owner)
            probes.append('sleep')
        if case == 'mount-denied' and e['op'] == 'mount' and e['flags'] & 1:
            probes.append('denied')
            return -16
        if case == 'old-tmp' and e['op'] == 'open' and e['path'] == TMP:
            probes.append('old-tmp')
            return -13
        if case.startswith('late-') and e['op'] == 'sd_close' and e['path'] == SD_LOG:
            probes.append('late')
            if case == 'late-journal':
                m.files[JOURNAL] = File(b'incomplete', 720)
            else:
                path = CP if case == 'late-cp-change' else next(p for p in baseline if '/string_' in p)
                m.files[path].data = m.files[path].data[:-1]

    missing = case == 'no-card'
    m = ap_factory(torn if case == 'mount-denied' else baseline, None if missing else raw,
                   sd_files={SD_LOG: sd}, fault=fault, sd_present=not missing)
    if case == 'old-tmp':
        m.files[TMP] = File(tmp, 721)
    gate = BootSnapshotGate(m, raw, durable(baseline))
    owner = gate.claim()
    assert owner is not None and not gate.ready(owner)
    assert not gate.run_worker(owner) and gate.select_once(owner) is None
    assert not gate.run_worker(owner) and gate.claim() is None
    assert m.worker_runs == 1 and not m.sd_handles and not m.fds
    report = diagnostics.parse(m.files['/tmp/jiritsu/a7cr.sd-diagnostic'].data)
    assert report['final_status'] == expected_status
    if missing:
        assert probes == ['sleep']*30 and m.sd_scans == 31 and m.sd_files[SD_LOG] == sd
    elif case == 'mount-denied':
        assert probes == ['denied']*2 and not m.usr_ro and not m.sd_scans
        assert not any(e['op'].startswith('sd_') for e in m.events)
        assert durable(m.files) == durable(baseline) and report['mount']['final_flags'] is None
    elif case == 'old-tmp':
        assert probes and set(probes) == {'old-tmp'}
        assert m.files[TMP].data == tmp and not any(
            e['op'] == 'after_write' and e['path'] == TMP for e in m.events)
    else:
        assert probes == ['late'] and durable(m.files) != durable(baseline)
    record(record_property, custom_snapshot_grants=0, host_gate=True, reason=case,
           worker_status=report['final_status'], native_boot_verified=False,
           worker_scans=m.sd_scans, probes_during_wait=probes.count('sleep'),
           mount_writable=not m.usr_ro)


@pytest.mark.parametrize('decision', ['before-launch', 'recovering', 'waiting', 'log-close'])
def test_gate_early_cp_choice_cannot_switch_to_a_later_success(
        ap_factory, baseline, torn, inputs, decision, record_property):
    """An early decision never waits and a later valid AP result stays unused."""
    choices = []

    def choose():
        assert not gate.ready(owner)
        before = len(m.events), m.sd_scans, m.virtual_ns
        assert gate.select_once(owner) is None
        assert before == (len(m.events), m.sd_scans, m.virtual_ns)
        choices.append(m.sd_scans)

    def inspect(m, e):
        if choices:
            return
        if decision == 'recovering' and e['op'] == 'read' and e['path'] == JOURNAL:
            assert m.files[CP].data != baseline[CP].data
            choose()
        if decision == 'waiting' and e['op'] == 'sleep':
            assert diagnostics.parse(m.files[TMP].data)['lifecycle']['state'] == 'waiting'
            choose()
        if decision == 'log-close' and e['op'] == 'sd_close' and e['path'] == SD_LOG:
            assert diagnostics.parse(m.files[TMP].data)['transaction_ok']
            choose()

    raw = inputs[0]
    m = ap_factory(torn if decision == 'recovering' else baseline, raw,
                   sd_ready_after_scans=int(decision == 'waiting'), fault=inspect)
    gate = BootSnapshotGate(m, raw, durable(baseline))
    owner = gate.claim()
    assert owner is not None
    if decision == 'before-launch':
        choose()
    assert not gate.run_worker(owner)
    assert choices == [int(decision in ('waiting', 'log-close'))]
    assert m.worker_runs == 1 and m.sd_scans == 1+int(decision == 'waiting')
    assert diagnostics.parse(m.files[TMP].data)['transaction_ok']
    assert diagnostics.parse(m.sd_files[SD_LOG])['transaction_ok']
    assert m.usr_ro and durable(m.files) == durable(baseline)
    assert not gate.ready(owner) and gate.select_once(owner) is None
    assert not gate.run_worker(owner) and gate.claim() is None
    record(record_property, host_gate=True, decision=decision, custom_snapshot_grants=0,
           cp_choice_at_scan=choices[0], completed_scans=m.sd_scans,
           later_worker_success=True, native_boot_verified=False)
