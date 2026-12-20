"""Blocked AP SDK calls and real competing host readers. No device access.

Only the main thread touches the emulator and runs the AP worker. Each
modeled SDK call is held at its event until all four readers finish. The
timeouts guard the test runner and are never supplied to the worker as I/O
results. This is not an on-camera watchdog or proof of OS responsiveness.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier, Event, get_ident

import pytest

from sd260_boot_support import SD_LOG, TMP, ap_factory, baseline
from sd260_session import sha
from test_sd260_integrated import inputs, session
from test_sd_native_transaction import CP, durable
from tools.native_recipe.boot_snapshot import BootSnapshotGate
from tools.sd_lut import diagnostics


BIN = 'A:/A7CR6.BIN'
READERS = 4
PREVIOUS = b'previous record'


def race(pool, gate, owner, *, select):
    """No polling or AP calls. Race four readers against one decision."""
    barrier = Barrier(READERS, timeout=10)

    def reader():
        barrier.wait()
        return get_ident(), gate.select_once(owner) if select else gate.ready(owner)

    futures = [pool.submit(reader) for _ in range(READERS)]
    results = [f.result(timeout=15) for f in futures]
    assert len({thread for thread, _ in results}) == READERS
    return results


class Pause:
    """Take a snapshot from the AP thread before the modeled call returns."""

    def __init__(self, op, path, reply):
        self.op, self.path, self.reply = op, path, reply
        self.entered, self.release = Event(), Event()
        self.seen = None

    def __call__(self, m, event):
        if self.seen is not None or (event['op'], event['path']) != (self.op, self.path):
            return
        if self.op == 'sd_read' and self.reply and event['offset'] < 8192:
            return
        self.thread = get_ident()
        self.local = diagnostics.parse(m.files[TMP].data)
        mapped = [e['op'] for e in m.events if e['op'] in ('mmap', 'munmap')] == ['mmap']
        self.seen = dict(
            sdk=self.op, path=self.path, scan=m.sd_scans, offset=event.get('offset'),
            live_sd_handles=len(m.sd_handles), mapping_live=mapped,
            card_bytes=len(m.sd_files[SD_LOG]), tmp_finished=self.local['flags']['worker_finished'],
            tmp_transaction_ok=self.local['transaction_ok'],
            tmp_close_recorded=self.local['sd_io']['close_result_recorded'],
            cp_sha256=sha(m.files[CP].data),
        )
        assert m.usr_ro and m.usr_flags == m.initial_usr_flags and not m.fds
        assert mapped == (self.path == BIN)
        if self.op == 'sd_close' and self.path == SD_LOG:
            # sd_close removes the model handle *before* emitting its event.
            card = diagnostics.parse(m.sd_files[SD_LOG])
            assert card['transaction_ok'] and card['sink'] == 'sd'
            assert not card['sd_io']['write_result_recorded']
            assert not card['sd_io']['close_result_recorded']
        position = len(m.events), m.sd_scans, m.virtual_ns
        self.entered.set()
        assert self.release.wait(timeout=30), 'Readers failed to finish before test cleanup'
        assert position == (len(m.events), m.sd_scans, m.virtual_ns)
        return self.reply


def exercise(gate, owner, pause, choose_early):
    """Keep SDK work separate from observer and selector threads."""
    returned = Event()

    def observe(pool):
        try:
            assert pause.entered.wait(timeout=180), 'SDK event not reached'
            assert not returned.is_set() and pause.seen is not None
            assert not gate.ready(owner) and gate.claim() is None
            assert gate.select_once(object()) is None
            first = race(pool, gate, owner, select=choose_early)
            for thread, value in first:
                assert thread != pause.thread
                assert value is (None if choose_early else False)
            assert not pause.release.is_set() and not returned.is_set()
        finally:
            pause.release.set()

    with ThreadPoolExecutor(max_workers=READERS+1) as pool:
        observer = pool.submit(observe, pool)
        try:
            offered = gate.run_worker(owner)
        finally:
            returned.set()
            pause.entered.set()
        observer.result(timeout=15)
        assert gate.ready(owner) == offered
        second = race(pool, gate, owner, select=True)
        grants = [value for _, value in second if value is not None]
        assert len(grants) == int(offered)
        assert not gate.ready(owner) and gate.select_once(owner) is None
        assert not gate.run_worker(owner) and gate.claim() is None
        return grants


CASES = [
    ('no-card', 'sd_open', BIN, None, False, -130),
    ('last-scan', 'sd_read', BIN, None, True, 0),
    ('partial-read', 'sd_read', BIN, -5, False, -131),
    ('bin-close', 'sd_close', BIN, -5, False, -133),
    ('log-open', 'sd_open', SD_LOG, None, True, 0),
    ('log-write', 'sd_write', SD_LOG, None, True, 0),
    ('log-close', 'sd_close', SD_LOG, None, True, 0),
    ('log-short', 'sd_write', SD_LOG, 1, False, 0),
    ('log-close-error', 'sd_close', SD_LOG, -5, False, 0),
    ('complete', 'sd_close', SD_LOG, None, False, 0),
]


@pytest.mark.parametrize('case,op,path,reply,early,status', CASES, ids=[row[0] for row in CASES])
def test_suspended_worker_isolation(
        ap_factory, baseline, inputs, session, case, op, path, reply, early, status, record_property):
    raw = inputs[1]
    original = durable(baseline)
    expected = original | {CP: session.expected(raw)}
    assert len(expected) == 71 and expected[CP] != original[CP]
    pause = Pause(op, path, reply)
    m = ap_factory(baseline, raw, sd_files={SD_LOG: PREVIOUS}, fault=pause,
                   sd_present=case != 'no-card', sd_ready_after_scans=30 if case == 'last-scan' else 0)
    gate = BootSnapshotGate(m, raw, expected)
    owner = gate.claim()
    assert owner is not None
    grants = exercise(gate, owner, pause, early)
    parked = pause.seen
    assert parked['tmp_finished'] == parked['tmp_transaction_ok'] == (path == SD_LOG)
    assert not parked['tmp_close_recorded']
    assert parked['cp_sha256'] == sha((expected if path == SD_LOG else original)[CP])
    assert parked['live_sd_handles'] == int(op in ('sd_write', 'sd_read'))
    assert parked['card_bytes'] == (len(PREVIOUS) if path == BIN or op == 'sd_open'
                                    else 0 if op == 'sd_write' else 256)
    if case == 'partial-read':
        assert parked['offset'] >= 8192
    assert parked['scan'] == (31 if case == 'last-scan' else 1)
    scans = 31 if case in ('last-scan', 'no-card') else 1
    assert m.sd_scans == scans and m.virtual_ns == (scans-1)*1_000_000_000
    assert m.worker_runs == len(m.created) == 1 and m.usr_flags == m.initial_usr_flags
    assert not m.fds and not m.sd_handles and not m.accelerate_crc and not m.crc_calls
    assert not any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions())
    final = diagnostics.parse(m.files[TMP].data)
    assert final['final_status'] == status and final['transaction_ok'] == (status == 0)
    assert final['changed_targets'] == int(status == 0)
    assert not final['native_candidate']['runtime_activation_verified']
    assert durable(m.files) == (original if status else expected)
    io = final['sd_io']
    if case == 'no-card':
        assert m.sd_files == {SD_LOG: PREVIOUS}
        assert io['open_result'] == diagnostics.NOT_REACHED
        assert len([e for e in m.events if e['op'].startswith('sd_')]) == 806
    else:
        assert io['open_result'] == 0
        assert io['write_result'] == int(case == 'log-short')
        assert io['close_result'] == (-5 if case == 'log-close-error' else 0)
        if case == 'log-short':
            assert len(m.sd_files[SD_LOG]) == 128
            with pytest.raises(diagnostics.DiagnosticError):
                diagnostics.parse(m.sd_files[SD_LOG])
        else:
            card = diagnostics.parse(m.sd_files[SD_LOG])
            assert card['final_status'] == status and not card['sd_io']['close_result_recorded']
    # Optional diagnostic failure cannot undo a completed internal transaction.
    assert len(grants) == int(status == 0 and not early)
    if grants:
        snapshot, = grants
        assert snapshot.source_bin == raw and snapshot.files == expected
    record_property('isolation', json.dumps(dict(
        case=case, paused=parked, early_selection=early, readers=READERS,
        readers_finished_while_blocked=READERS, worker_runs=m.worker_runs,
        post_return_grants=len(grants), final_status=status, final_sd_io=io,
        scans=scans, requested_wait_ms=m.virtual_ns//1_000_000, card_bytes=len(m.sd_files[SD_LOG]),
        changed_targets=final['changed_targets'], final_cp_sha256=sha(m.files[CP].data),
        host_threads=True, synthetic_capability=True, modeled_storage=True,
        sdk_cancellation=False, device_timeout_proven=False, physical_boot_order=False,
        hardware_latch_confirmed=False, cpu_receipt_reuse=False, camera_io=False,
    ), sort_keys=True))
