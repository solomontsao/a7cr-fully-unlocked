"""2.60 R2 AP startup and interrupted colour transactions in RAM.

The AP hooks, thread callback and selected CP colour paths run instructions.
The loader, pthreads, filesystem and SD calls are modeled. PowerCut keeps
completed calls only. A fresh CP run is an explicit test step after recovery,
not evidence of AP/CP boot order, full hardware startup or ISP acceptance.
"""
import json
import struct

import pytest

from sd260_boot_support import SD_LOG, TMP, ap_factory, baseline
from sd260_session import START, sha, window
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CP, CP_BACK, CAPABILITY, durable, transaction_events
from test_sd_runtime import JOURNAL, PREPARE, changed_bin
from tools.sd_lut import diagnostics
from tools.sd_lut.native_bin import NativeBIN, build
from tools.sd_lut.runtime.emulate import File, PowerCut
from tools.sd_lut.runtime.oracle import check_resources


def test_mount_interrupt_storm_returns_before_bin_validation(ap_factory, record_property):
    interrupted = 0

    def fault(m, event):
        nonlocal interrupted
        if event['op'] == 'read' and event['path'] == '/proc/self/mounts':
            interrupted += 1
            # Bail out of a regressed loop without relying on a wall-clock timeout.
            assert interrupted <= 32, 'Worker keeps retrying without progress'
            return -4

    m = ap_factory({}, None, fault=fault, sd_present=False)
    log = m.boot(-180)
    record_property('mount_interrupts', interrupted)
    assert interrupted == 4 and not log['changed_targets']
    assert not any(e['op'].startswith('sd_') for e in m.events)
    assert log['first_failure']['stage'] == 'mount_inspect'
    assert not log['lifecycle']['bin_scan_count'] and not log['transaction_ok']


@pytest.mark.parametrize('problem,status', [
    ('allocation', -160), ('mount', -181), ('invalid-journal', -120),
    ('no-card', -130), ('no-bin', -130),
])
def test_unknown_volume_never_probed_or_written_for_logging(ap_factory, baseline, inputs,
                                                            problem, status, record_property):
    def fault(m, e):
        if problem == 'allocation' and e['op'] == 'mmap':
            return -12

    files = dict(baseline)
    if problem == 'invalid-journal':
        files[JOURNAL] = File(b'incomplete', 72)
    raw = None if status == -130 else inputs[1]
    original = {SD_LOG: b'previous diagnostic'}
    m = ap_factory(files, raw, sd_files=original, sd_present=problem != 'no-card',
                   usr_type='unknown' if problem == 'mount' else 'ext2', fault=fault)
    diag = m.boot(status)
    events = [e for e in m.events if e['op'].startswith('sd_')]
    record_property('sd_events', len(events))
    record_property('status', diag['final_status'])
    record_property('virtual_wait_ms', m.virtual_ns // 1_000_000)
    assert durable(m.files) == durable(files) and not transaction_events(m)
    assert not any(e['op'] == 'mount' for e in m.events)
    assert m.virtual_ns == (30_000_000_000 if status == -130 else 0)
    assert diag['lifecycle']['bin_scan_count'] == (31 if status == -130 else 0)
    assert len(events) == (31 * 26 if status == -130 else 0)
    assert all(e['op'] == 'sd_open' and e['flags'] == 1 and e['path'].endswith(':/A7CR6.BIN')
               for e in events)
    assert m.sd_files == original and not m.sd_handles
    assert diag['sd_io']['open_result'] == diagnostics.NOT_REACHED


@pytest.mark.parametrize('problem,status', [
    ('empty', -131), ('truncated', -131), ('trailing', -132), ('digest', -83),
    ('removed', -131), ('close', -133),
])
def test_known_drive_log_after_releasing_scratch_mapping(ap_factory, baseline, inputs,
                                                         problem, status, record_property):
    raw = inputs[1]
    bad = {'empty': b'', 'truncated': raw[:-1], 'trailing': raw+b'!',
           'digest': raw[:-1]+bytes([raw[-1] ^ 1])}.get(problem, raw)

    def fault(m, e):
        if problem == 'removed' and e['op'] == 'sd_read' and e['offset'] >= 8192:
            m.sd_present = False
            return -5
        if problem == 'close' and e['op'] == 'sd_close' and e['path'].endswith('.BIN'):
            return -5

    original = {SD_LOG: b'other volume'}
    m = ap_factory(baseline, bad, sd_drive='Z', sd_files=original, fault=fault)
    diag = m.boot(status)
    assert durable(m.files) == durable(baseline) and not transaction_events(m)
    assert not any(e['op'] in ('mount', 'sleep') for e in m.events)
    assert not diag['bin']['validated'] and diag['lifecycle']['attempt_count'] == 1
    assert diag['bin']['drive'] == 'Z' and m.sd_files[SD_LOG] == original[SD_LOG]
    log = 'Z:/A7CRSYN.LOG'
    names = [e['op'] for e in m.events if e['op'] == 'munmap' or e['path'] == log]
    record_property('status', status)
    record_property('log_sequence', ','.join(names))
    if problem == 'removed':
        assert log not in m.sd_files and diag['sd_io']['open_result'] == -2
        assert names == ['munmap', 'sd_open']
    else:
        assert diagnostics.parse(m.sd_files[log])['final_status'] == status
        assert diag['sd_io']['close_result'] == 0
        assert names == ['munmap', 'sd_open', 'sd_write', 'sd_close']


@pytest.mark.parametrize('point,status', [
    ('descriptor-read', -88), ('prepare-write', -103), ('partial-cp-write', -125),
])
def test_interrupt_storm_during_transfer(ap_factory, baseline, inputs, point, status, record_property):
    def matches(e):
        if point == 'descriptor-read':
            return e['op'] == 'read' and e['path'] == CP and e['offset'] == CAPABILITY
        if point == 'prepare-write':
            return e['op'] == 'write' and e['path'] == PREPARE
        return e['op'] == 'pwrite' and e['path'] == CP

    offsets = []
    def fault(m, e):
        if matches(e):
            offsets.append(e['offset'])
            assert len(offsets) <= 32, 'Interrupted colour transfer never returns'
            if len(offsets) == 1 and point != 'descriptor-read':
                return 9 if point == 'prepare-write' else 40000
            return -4

    m = ap_factory(baseline, inputs[1], fault=fault)
    diag = m.boot(status)
    record_property('transfer_offsets', json.dumps(offsets))
    record_property('status', diag['final_status'])
    if point == 'partial-cp-write':
        # Both the remaining write and its immediate rollback are interrupted.
        # The next boot must recover the saved image before it can probe a card.
        at = START+8
        assert offsets == [at] + [at+40000]*4 + [at]*4
        assert diag['primary_status'] == -148 and diag['rollback_status'] == -125
        assert m.files[CP_BACK].data == window(baseline[CP].data)
        assert m.files[CP].data != baseline[CP].data and JOURNAL in m.files
        resumed = ap_factory(m.files, None, sd_present=False)
        assert resumed.boot(-130)['initial_recovery_status'] == 0
        recovered_before_card(resumed)
        assert durable(resumed.files) == durable(baseline)
    else:
        assert offsets == ([0]+[9]*4 if point == 'prepare-write' else [CAPABILITY]*4)
        assert durable(m.files) == durable(baseline)
        assert all(e['path'] == PREPARE for e in transaction_events(m))


def test_failed_launch_then_last_scan_short_io_and_reset(ap_factory, baseline, inputs, session,
                                                         record_property):
    # Three interrupts are recoverable even around short and positioned writes.
    counts = {}
    def fault(m, e):
        key = e['op'], e['path']
        if key in (('read', '/proc/self/mounts'), ('write', PREPARE), ('pwrite', CP)):
            counts[key] = counts.get(key, 0) + 1
            if counts[key] <= 3:
                return -4
            if counts[key] == 4:
                return 9

    m = ap_factory(baseline, inputs[1], sd_ready_after_scans=30, sd_drive='Z',
                   slide=0x40000000, fault=fault)
    log = m.boot(0, retry=True)
    assert len(counts) == 3 and min(counts.values()) >= 5
    assert log['lifecycle']['attempt_count'] == m.sd_scans == 31
    assert log['changed_targets'] == 1 and m.virtual_ns == 30_000_000_000
    assert log['bin']['drive'] == 'Z' and diagnostics.parse(m.sd_files['Z:/A7CRSYN.LOG'])['transaction_ok']
    session.verify(m.files[CP].data, inputs[1])
    assert durable(m.files) == durable(baseline) | {CP: m.files[CP].data}
    record_property('attempts', m.sd_scans)
    record_property('reset_cp_sha256', sha(m.files[CP].data))
    again = ap_factory(m.files, inputs[1])
    assert not again.boot(0)['changed_targets'] and not transaction_events(again)
    assert durable(again.files) == durable(m.files)


def recovered_before_card(m):
    retired = next(i for i, e in enumerate(m.events)
                   if e['op'] == 'after_unlink' and e['path'] == JOURNAL)
    first = next(i for i, e in enumerate(m.events) if e['op'].startswith('sd_'))
    assert retired < first
    assert not any(e['op'] in ('write', 'pwrite', 'rename', 'link', 'unlink') and
                   e['path'].startswith(('/usr/', '/cp/')) for e in m.events[first:])


@pytest.fixture(scope='module')
def changed(inputs):
    # Keep the R2 recipes. Change every name, icon and residual table.
    return build(changed_bin(7), NativeBIN.parse(inputs[0]).native_recipes, native_contract=2)


@pytest.fixture(scope='module')
def torn(ap_factory, baseline, changed, session):
    def partial(m, e):
        if e['op'] == 'pwrite' and e['path'] == CP:
            return 40000
        if e['op'] == 'after_pwrite':
            raise PowerCut()

    m = ap_factory(baseline, changed, fault=partial)
    m.boot(None)
    assert all(m.files[p].data != f.data for p, f in baseline.items())
    assert m.files[CP_BACK].data == window(baseline[CP].data)
    old, new = baseline[CP].data, session.expected(changed)
    at = START+8
    assert m.files[CP].data == old[:at]+new[at:at+40000]+old[at+40000:]
    assert m.files[CP].data != new
    assert struct.unpack_from('<II', m.files[JOURNAL].data, 20) == (71, 0)
    return m.files


@pytest.mark.parametrize('failure,status', [
    ('journal-interrupt', -120), ('backup-damage', -124), ('remount-denied', -182),
])
def test_recovery_failure_retains_evidence_and_never_probes_card(ap_factory, torn, inputs,
                                                                failure, status):
    interrupts = 0
    def fault(m, e):
        nonlocal interrupts
        if failure == 'journal-interrupt' and e['op'] == 'read' and e['path'] == JOURNAL:
            interrupts += 1
            assert interrupts <= 32
            return -4
        if failure == 'remount-denied' and e['op'] == 'mount':
            return -1

    m = ap_factory(torn, inputs[1], fault=fault)
    if failure == 'backup-damage':
        old = m.files[CP_BACK].data
        m.files[CP_BACK].data = old[:-1]+bytes([old[-1] ^ 1])
    before = durable(m.files)
    diag = m.boot(status)
    assert diag['initial_recovery_status'] == status
    assert interrupts == (4 if failure == 'journal-interrupt' else 0)
    assert durable(m.files) == before and not transaction_events(m)
    assert not any(e['op'].startswith('sd_') for e in m.events)
    assert JOURNAL in m.files and CP_BACK in m.files


def check_first_colour_frame(session, files, raw, record_property):
    from test_native_cp_hot_init import CALLS, REGISTER, START as STEP, cold_prefix
    from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot

    # This is a host-side handoff of the exact recovered image. Only the
    # entry prologues and scheduled colour work run, not the OS or hardware.
    cp = files[CP].data
    joint = session.start(cp, raw)
    machine = joint.machine
    assert not machine.read32(STEP)
    entries = (0x4B6E10, *CALLS[0])
    stops = (0x4B6E14, 0xB2DFA2, 0x8C6FFA, 0x74C50C, 0xADB136, REGISTER)
    for step, (entry, stop) in enumerate(zip(entries, stops, strict=True), 1):
        cold_prefix(machine, entry, stop)
        assert machine.read32(STEP) == step
        if step < 6:
            assert not machine.admit()
    row = scheduled_slot(session.cp, session.bundle, 4, sd_bin=raw, ap_window=window(cp),
                         parameter=21, joint=joint)
    assert row['input_revision'] == 2 and row['active'] and row['published_epoch'] == 1
    assert not row['first_error'] and row['apply_mask'] == 3 and not row['hardware_acceptance']
    record_property('recovered_cp_sha256', sha(cp))
    record_property('scheduled_after_recovery', json.dumps(row, sort_keys=True))


def test_repeated_cuts_during_rollback_then_invalid_card_and_cold_boot(
        ap_factory, torn, baseline, session, inputs, record_property):
    restored = 0
    def stop_ui(m, e):
        nonlocal restored
        if e['op'] == 'after_rename' and e['path'].endswith('.a7s2-back'):
            restored += 1
            if restored == 17:
                raise PowerCut()

    def stop_cp(m, e):
        if e['op'] == 'pwrite' and e['path'] == CP:
            return 4096
        if e['op'] == 'after_pwrite':
            raise PowerCut()

    # Resume twice with a valid, different BIN already available. Neither
    # interrupted recovery may start a transaction or touch that volume.
    state = torn
    for stop, matched in ((stop_ui, 17), (stop_cp, 70)):
        m = ap_factory(state, inputs[1], fault=stop)
        m.boot(None)
        state = m.files
        assert not any(e['op'].startswith('sd_') for e in m.events)
        assert state[JOURNAL].data == torn[JOURNAL].data
        assert state[CP_BACK].data == window(baseline[CP].data)
        assert sum(f.data == state[p].data for p, f in baseline.items()) == matched
    assert state[CP].data != torn[CP].data
    m = ap_factory(state, inputs[1][:-1])
    diag = m.boot(-131, retry=True)
    assert diag['initial_recovery_status'] == 0 and diag['restore_mount_status'] == 0
    recovered_before_card(m)
    assert durable(m.files) == durable(baseline)
    assert all((f.ino, f.uid, f.gid, f.mode) ==
               (m.files[p].ino, m.files[p].uid, m.files[p].gid, m.files[p].mode)
               for p, f in baseline.items())
    again = ap_factory(m.files, None, sd_present=False)
    again.boot(-130)
    assert not transaction_events(again) and durable(again.files) == durable(baseline)
    record_property('restored_targets', len(baseline))
    record_property('cuts', 'commit_cp_40000,rollback_ui_17,rollback_cp_4096')
    check_first_colour_frame(session, again.files, inputs[0], record_property)


def test_committed_marker_survives_interrupted_cleanup_without_bin(
        ap_factory, baseline, changed, session, record_property):
    def marker(m, e):
        if e['op'] == 'after_rename' and e['path'] == JOURNAL+'.commit':
            raise PowerCut()

    def cleanup(m, e):
        if e['op'] == 'after_unlink' and e['path'].endswith('.a7s2-back'):
            raise PowerCut()

    committed = ap_factory(baseline, changed, fault=marker)
    committed.boot(None)
    assert struct.unpack_from('<II', committed.files[JOURNAL].data, 20) == (71, 1)
    expected = {p: committed.files[p].data for p in baseline}
    assert all(data != baseline[p].data for p, data in expected.items())
    ui = {p: f.data for p, f in baseline.items() if p != CP}
    counts = check_resources(ui, expected, NativeBIN.parse(changed).legacy.raw)
    assert (counts['language_files'], counts['names'], counts['exact_icons']) == (68, 408, 24)
    interrupted = ap_factory(committed.files, None, fault=cleanup, sd_present=False)
    interrupted.boot(None)
    assert JOURNAL in interrupted.files and not any(e['op'].startswith('sd_') for e in interrupted.events)
    done = ap_factory(interrupted.files, None, sd_present=True)
    done.boot(-130)
    recovered_before_card(done)
    assert durable(done.files) == expected
    assert not any(e['op'] in ('pwrite', 'rename') for e in done.events)
    assert done.sd_files == {}
    record_property('retained_targets', len(expected))
    record_property('cuts', 'commit_marker,cleanup_first_backup')
    check_first_colour_frame(session, done.files, changed, record_property)


def test_second_ap_entry_returns_while_worker_waits_at_first_sd_call(ap_factory, baseline):
    """Suspend before one external call, then resume with the SD model.

    This checks the AP entry does not wait on the worker's gate. It cannot
    bound an SDK call that never returns or model AP scheduler starvation.
    """
    from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X30
    m = ap_factory(baseline, None, sd_present=False)
    m.launch()
    cpu, exit_pc = m.uc, 0x30000000
    first_open = m.symbols['a7cr_sd_open'] + m.slide
    cpu.reg_write(UC_ARM64_REG_X0, 0)
    cpu.reg_write(UC_ARM64_REG_SP, 0x24040000 - 16)
    cpu.reg_write(UC_ARM64_REG_X30, exit_pc)
    cpu.emu_start(m.created[0], first_open, count=1_000_000)
    assert cpu.reg_read(UC_ARM64_REG_PC) == first_open and m.cstr(m.reg(0)) == 'A:/A7CR6.BIN'
    assert diagnostics.parse(m.files[TMP].data)['lifecycle']['state'] == 'running'
    parked = cpu.context_save()
    prior = len(m.events), len(m.actions)
    assert m.invoke_hook(1) == {'gate': 1, 'attempts': 1}
    assert prior == (len(m.events), len(m.actions)) and m.created == [m.entry]
    cpu.context_restore(parked)
    cpu.emu_start(first_open, exit_pc, count=20_000_000)
    assert cpu.reg_read(UC_ARM64_REG_PC) == exit_pc
    assert diagnostics.parse(m.files[TMP].data)['final_status'] == -130
    assert m.sd_scans == 31 and not m.sd_handles and not m.fds
    assert not transaction_events(m) and durable(m.files) == durable(baseline)


@pytest.mark.parametrize('readonly', [True, False], ids=['initial-ro', 'initial-rw'])
def test_recovery_mount_is_restored_before_card_and_new_commit(
        ap_factory, torn, baseline, changed, session, readonly, record_property):
    """Roll back the torn 71-target attempt, then install the new R2 set."""
    flags = []

    def observe(m, e):
        if e['op'].startswith('sd_'):
            if not flags:
                assert durable(m.files) == durable(baseline)
            flags.append(m.usr_flags)

    m = ap_factory(torn, changed, usr_readonly=readonly, sd_drive='Z', fault=observe)
    log = m.boot(0)
    record_property('first_sd_flags', flags[0])
    record_property('original_flags', m.initial_usr_flags)
    assert set(flags) == {m.initial_usr_flags}
    assert log['initial_recovery_status'] == 0 and log['changed_targets'] == 71
    remounts = [(i, e['flags']) for i, e in enumerate(m.events) if e['op'] == 'after_mount']
    original = m.initial_usr_flags
    # The transaction must reacquire write access independently of recovery.
    assert [f for _, f in remounts] == ([original & ~1, original]*2 if readonly else [])
    if readonly:
        # A mount call alone is insufficient. Inspect and close the mount
        # stream before both the first BIN open and the final log export.
        for event, suffix in zip((remounts[1], remounts[3]), ('.BIN', '.LOG'), strict=True):
            start = event[0]
            stop = next(i for i, e in enumerate(m.events)
                        if e['op'] == 'sd_open' and e['path'].endswith(suffix))
            observed = [e['op'] for e in m.events[start+1:stop] if e['path'] == '/proc/self/mounts']
            assert observed[0] == 'open' and 'read' in observed and observed[-1] == 'close'
    assert diagnostics.parse(m.sd_files['Z:/A7CRSYN.LOG'])['transaction_ok']
    assert durable(m.files).keys() == baseline.keys()
    assert all(m.files[p].data != f.data for p, f in baseline.items())
    session.verify(m.files[CP].data, changed)
    counts = check_resources({p: f.data for p, f in baseline.items() if p != CP},
                             durable(m.files), NativeBIN.parse(changed).legacy.raw)
    assert (counts['names'], counts['exact_icons']) == (408, 24)


@pytest.mark.parametrize('fault_at', ['mount', 'readback'])
def test_recovery_mount_failure_preempts_card_even_after_successful_retry(
        ap_factory, torn, baseline, inputs, fault_at, record_property):
    attempts = 0
    failures = 0

    def fault(m, e):
        nonlocal attempts, failures
        if e['op'] == 'mount' and e['flags'] & 1:
            attempts += 1
            if attempts == 1 and fault_at == 'mount':
                failures += 1
                return -16
        if (fault_at == 'readback' and attempts == 1 and not failures
                and e['op'] == 'read' and e['path'] == '/proc/self/mounts'):
            failures += 1
            return -5

    old = {SD_LOG: b'prior log'}
    m = ap_factory(torn, inputs[1], sd_files=old, fault=fault)
    log = m.boot(-184)
    record_property('restore_attempts', attempts)
    record_property('final_status', log['final_status'])
    assert failures == 1 and attempts == 2
    first = -182 if fault_at == 'mount' else -183
    assert log['primary_status'] == first and log['initial_recovery_status'] == 0
    assert log['first_failure'] == dict(stage_id=16, stage='restore_mount',
                                         result=first, target=None)
    assert log['restore_mount_status'] == 0 and log['final_status'] == -184
    record_property('primary_status', log['primary_status'])
    record_property('first_failure', json.dumps(log['first_failure'], sort_keys=True))
    record_property('restore_mount_status', log['restore_mount_status'])
    assert m.usr_ro and durable(m.files) == durable(baseline)
    assert not log['lifecycle']['bin_scan_count'] and not log['transaction_ok']
    assert not any(e['op'].startswith('sd_') for e in m.events)
    assert m.sd_files == old and log['sd_io']['open_result'] == diagnostics.NOT_REACHED


def test_known_drive_mount_readback_failure_suppresses_sd_log(
        ap_factory, baseline, inputs, session, record_property):
    restored = False
    failed = False

    def fault(m, e):
        nonlocal restored, failed
        if e['op'] == 'after_mount' and m.usr_ro:
            restored = True
        if restored and not failed and e['op'] == 'read' and e['path'] == '/proc/self/mounts':
            failed = True
            return -5

    old = {'Z:/A7CRSYN.LOG': b'prior log'}
    m = ap_factory(baseline, inputs[1], sd_drive='Z', sd_files=old, fault=fault)
    log = m.boot(-184)
    assert restored and failed and m.usr_ro
    assert log['bin']['validated'] and log['bin']['drive'] == 'Z'
    assert log['restore_mount_status'] == -183 and not log['transaction_ok']
    assert log['sd_io']['open_result'] == diagnostics.NOT_REACHED
    assert m.sd_files == old and not any(e['path'].endswith('.LOG') for e in m.events)
    # Failure to verify the mount is not a rollback of the committed reset.
    assert durable(m.files) == durable(baseline) | {CP: m.files[CP].data}
    session.verify(m.files[CP].data, inputs[1])
    record_property('restore_status', log['restore_mount_status'])
    record_property('final_status', log['final_status'])
