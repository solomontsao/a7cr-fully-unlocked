"""Compiled per-operation ownership across actual blocking host I/O.

Only the local pipe belongs to the host operating system. Camera SDK
services, the two AArch64 CPUs, hooks, snapshots and filesystem are models.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import struct
from threading import Event, current_thread
from unittest.mock import patch

import pytest

import sd260_size_support
from sd260_boot_support import baseline
from sd260_compact_support import Compact, paths
from sd260_guard_support import EXPIRED, STOP_NEW, KEY, CELL
from sd260_handoff import DECLINED, SUCCESS, adapters
from sd260_session import sha
from test_sd260_boot_recovery import changed
from test_sd260_integrated import inputs, session, worker
from test_sd_native_contract import package
# Reuse original assertions with this ELF as the application under test.
from test_sd260_compact import (
    all_changed, interrupted, test_complete_callback_publishes_exact_frozen_set,
    test_deadline_never_publishes_after_revocation,
    test_claimed_guard_does_not_override_snapshot_validation,
    test_missing_delivery_context_still_recovers_prior_journal,
    test_transport_entries_in_same_elf_replay_exact_published_offer,
)
from test_sd_native_transaction import CP, BIN, BIN7, JOURNAL, durable, transaction_events
from tools.sd_lut.runtime import continuity_sdk as sdk
from tools.sd_lut.runtime.continuity_sdk_provider import InterruptibleCall


def build(folder, *, lto=False):
    # Only the input generator changes. Preserve all 15 functions, original
    # linker script, code budget, and checks on unresolved/allocated sections.
    with patch.object(sd260_size_support, 'sd260_size', sdk):
        elf, report = sd260_size_support.build(folder, lto=lto)
    report['external_guard_bytes'] = sdk.GUARD_BYTES
    report['sdk_provider'] = 'host-only cooperative adapter'
    for name in ('continuity_sdk.py', 'continuity_sdk.c', 'continuity_sdk_provider.py'):
        p = sdk.SOURCE/name
        report['sources'][str(p.relative_to(sdk.SOURCE.parents[2]))] = sha(p.read_bytes())
    elf.with_suffix('.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    return elf, report


@pytest.fixture(scope='module')
def candidates(tmp_path_factory):
    folder = tmp_path_factory.mktemp('continuity')
    return (build(folder), build(folder, lto=True))


@pytest.fixture(scope='module')
def compact_pair(candidates):
    return candidates


@pytest.fixture(scope='module')
def transport_variants(candidates):
    return candidates


def test_worker_layout_and_paths(candidates, record_property):
    assert paths(candidates[0][0]) == paths(candidates[1][0])
    for _, report in candidates:
        assert len(report['retained_entries']) == 15
        assert report['external_guard_bytes'] == 36
        assert report['extra_allocated_bytes'] == report['bss_bytes'] == 0
        assert report['margin'] > 0 and report['code_bytes']+report['margin'] == 32768
        assert not report['installable'] and not report['camera_bindings_verified']
    record_property('sdk_builds', json.dumps([r for _, r in candidates], sort_keys=True))


class BlockingWorker(Compact):
    @property
    def stamp(self):
        return struct.unpack('<I', self.controller.mem_read(CELL+sdk.IO_OFFSET, 4))[0]

    def sd_close(self, uc, a, size, user):
        # The old fixture popped its handle before entering the blocking
        # hook. Model retention for the full call, including on cancellation.
        handle = self.reg(0)
        path = self.sd_handles[handle]
        result = self.event('sd_close', path) or 0
        assert self.sd_handles.pop(handle) == path
        self.ret(result, True)


@pytest.mark.parametrize('operation,offset,mode,status', [
    ('sd_open', None, 'interrupt', EXPIRED),
    ('sd_open', None, 'late', EXPIRED),
    ('sd_read', 0, 'interrupt', -131),
    ('sd_read', 8256, 'interrupt', -131),
    ('sd_read', 191452, 'interrupt', -132),
    ('sd_read', 8256, 'late', EXPIRED),
    ('sd_close', None, 'mandatory', EXPIRED),
    ('sd_close', None, 'close-error', -133),
])
def test_interrupt_and_retirement(
        operation, offset, mode, status, candidates, baseline, inputs, record_property):
    pending, service_return, leave = (Event() for _ in range(3))
    stamps, state = [], {}
    kinds = {'sd_open': sdk.IO_OPEN, 'sd_read': sdk.IO_READ, 'sd_close': sdk.IO_CLOSE}

    def service(m, e):
        if e['op'] not in kinds:
            return
        token = m.stamp
        assert token == (len(stamps)+1)*4 + kinds[e['op']]
        stamps.append(token)
        if state or e['op'] != operation or e.get('offset') != offset:
            return
        call = InterruptibleCall(m.key, token,
                                 lambda: m.guard.decision == STOP_NEW and m.stamp == token)
        state.update(call=call, thread=current_thread(), stamp=token,
                     mapping=any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions()))
        pending.set()
        state['interrupted'] = call.wait()
        service_return.set()
        # Even a cooperative wake must not relinquish the worker's handle
        # or mapping while the SDK wrapper is still completing the request.
        assert leave.wait(15)
        if state['interrupted']:
            return -4
        if mode == 'close-error':
            return -5

    lto = int(mode in ('late', 'close-error'))
    m = BlockingWorker(candidates[lto], baseline, inputs[1], durable(baseline), fault=service)
    m.launch()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(m.run_created_worker)
        try:
            assert pending.wait(20)
            op, token = state['call'], state['stamp']
            assert op.armed.wait(5) and not op.done.is_set()
            assert state['mapping'] and len(m.sd_handles) == int(operation != 'sd_open')
            assert not future.done() and not m.guard.returned and not m.control('claim')
            assert not op.interrupt(KEY, token)
            assert not m.control('cancel', (KEY[0]+1, *KEY[1:]))
            assert m.control('cancel') == m.control('cancel') == STOP_NEW
            assert not m.control('claim') and m.stamp == token
            for i in range(3):
                wrong = list(KEY)
                wrong[i] += 1
                assert not op.interrupt(tuple(wrong), token)
            for bad in (token+4, token-4, token^1, True, token+2**32):
                assert not op.interrupt(KEY, bad)
            if mode == 'interrupt':
                assert op.interrupt(KEY, token)
                assert not op.interrupt(KEY, token)
            else:
                # Late completion models a non-cancellable provider. A close
                # must never receive a cancel even if a controller requests it.
                if operation == 'sd_close':
                    assert not op.interrupt(KEY, token)
                assert not future.done() and not op.done.is_set()
                assert op.complete()
            assert service_return.wait(5)
            assert state['interrupted'] == (mode == 'interrupt')
            assert state['thread'].is_alive() and op.done.is_set()
            assert not future.done() and m.stamp == token and not m.guard.returned
            assert len(m.sd_handles) == int(operation != 'sd_open')
            assert not transaction_events(m) and not m.control('claim')
            assert not op.interrupt(KEY, token) and not op.complete()
        finally:
            leave.set()
            if 'call' in state:
                state['call'].complete()
        result = future.result(timeout=30)
        assert state['thread'].is_alive()  # Thread pool still holds the thread.
    assert not state['thread'].is_alive()
    assert result['status'] == status == m.guard.status
    assert m.guard.returned and m.guard.decision == STOP_NEW
    assert m.stamp == len(stamps)*4 and not m.sd_handles and not m.fds
    assert not any(lo <= m.heap <= hi for lo, hi, _ in m.uc.mem_regions())
    assert m.worker_runs == len(m.created) == 1 and not m.control('claim')
    assert m.publish_result() == (DECLINED, None) and 'ho_publish' not in m.trace
    assert m.usr_ro and m.usr_flags == m.initial_usr_flags
    assert durable(m.files) == durable(baseline) and not transaction_events(m)
    assert JOURNAL not in m.files and not any(e['op']=='mount' for e in m.events)
    assert sum(e['op']=='sd_close' for e in m.events) == int(
        operation != 'sd_open' or mode == 'late')
    assert m.guard.bin_close == (0x7fffffff if operation == 'sd_open' and mode == 'interrupt'
                                 else -5 if mode == 'close-error' else 0)
    assert not op.interrupt(KEY, token)
    record_property('sdk_continuity', json.dumps(dict(
        operation=operation, offset=offset, mode=mode, stamp=token, stamps=stamps, lto=bool(lto),
        code_sha256=m.code['sha256'], status=status, callback_returned=True,
        host_blocking_pipe=True, host_pipe_wake=state['interrupted'], host_thread_joined=True,
        pending_wake_released_buffers=False, active_at_return=False, post_cancel_delivery=False,
        guard=m.guard._asdict(), sdk_interruption_on_camera=False, camera_thread_exit=False,
        camera_io=False, installable=False, device_timeout_bound=False,
    ), sort_keys=True))


@pytest.mark.parametrize('lto', [False, True])
def test_strict_r2_and_complete_handoff(candidates, baseline, inputs, session, lto):
    expected = durable(baseline) | {CP:session.expected(inputs[1])}
    operations = []
    def collect(m, e):
        if e['op'].startswith('sd_'):
            operations.append((e['op'], m.stamp))
    m = BlockingWorker(candidates[lto], baseline, inputs[1], expected, fault=collect)
    m.boot(0)
    assert m.publish_result()[0] == SUCCESS and durable(m.files) == expected
    assert [name for name, _ in operations] == ['sd_open']+['sd_read']*26+['sd_close']
    assert [token >> 2 for _, token in operations] == list(range(1, len(operations)+1))
    assert m.stamp == 4*len(operations)
    assert m.guard.returned and not m.guard.status


@pytest.mark.parametrize('legacy', [BIN, BIN7, 1, 3], ids=['v6', 'v7', 'v8r1', 'v8r3'])
def test_no_legacy(candidates, baseline, legacy):
    if type(legacy) is int:
        legacy = package(legacy)
    m = BlockingWorker(candidates[0], baseline, legacy, durable(baseline))
    m.boot(-90)
    assert m.publish_result() == (DECLINED, None)
    assert not transaction_events(m) and m.stamp & 3 == sdk.IO_NONE


def test_no_card_has_unique_operation_numbers(candidates, baseline):
    calls = []
    def watch(m, e):
        if e['op'] == 'sd_open':
            calls.append(m.stamp)
    m = BlockingWorker(candidates[0], baseline, None, durable(baseline),
                       sd_present=False, fault=watch)
    m.boot(-130)
    assert m.sd_scans == 31
    assert calls == list(range(5, 4*806+2, 4)) and m.stamp == 4*806
    assert not transaction_events(m) and m.publish_result() == (DECLINED, None)


def test_cancel_before_provider_registration():
    call = InterruptibleCall(KEY, 6, lambda:True)
    assert not call.interrupt(KEY, 6) and call.wait()
    assert call.done.is_set() and not call.interrupt(KEY, 6)
    with pytest.raises(RuntimeError):
        call.wait()
    for stamp in (0, 1, 2, 3, 4, 2**32+1, 7.0, False):
        with pytest.raises(ValueError):
            InterruptibleCall(KEY, stamp, lambda:True)
