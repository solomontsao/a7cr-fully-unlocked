"""Deferred active-bank verification. The provider is always software."""
from contextlib import contextmanager
import gc
import json

import pytest
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0

from sd260_continuity_isp_support import (
    continuity_isp, DeferredSink, ASK, END, READ, STATE, PORT, SAMPLE_SIZE, SNAPSHOT_VA,
)
from sd260_session import sha, window
from test_native_cp_publication_ack import Receiver
from test_sd260_integrated import inputs, worker, CP
from test_sd260_provider import step
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, TARGETS, PRIMARY, HANDLE, DIRECT, PREPARE, CONDITIONAL,
    TransferObserver, configure, queue_callbacks, _dispatch,
)
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace


@pytest.fixture(scope='module')
def session(continuity_isp):
    return continuity_isp


@pytest.fixture(scope='module')
def loaded(session, worker, inputs):
    raw, zero = inputs
    data = worker(session.expected(zero), raw)[CP].data
    session.verify(data, raw)
    return data


@contextmanager
def connection(session, enabled=True):
    r = Receiver((session.cp, session.bundle))
    p = DeferredSink(r.u, session, enabled)
    try:
        yield r, p
    finally:
        p.close()


def measured(p, uses):
    result = p.counters()
    assert result['uploads'] + result['holds'] == len(p.consumed) == uses
    assert result['write_bytes'] == result['uploads'] * 1620
    assert result['service_bytes'] == (result['queries'] * 60 +
        result['completions'] * 32 + result['readbacks'] * 1652)
    assert result['total_bytes'] == result['service_bytes'] + result['write_bytes']
    return dict(uses=uses, **result)


@pytest.mark.parametrize('case,expected', [
    ('absent', (17, 0, 0, 0)),
    ('stable', (4, 17, 4, 1)),
    ('once', (5, 17, 5, 2)),
    ('every-loss', (17, 6, 6, 0)),
    ('alternating', (16, 7, 6, 1)),
    ('cpu-stale', (17, 5, 5, 0)),
    ('reset-storm', (17, 5, 5, 0)),
])
def test_monitor_budget(session, case, expected, record_property):
    with connection(session, enabled=case != 'absent') as (r, p):
        for i, ch in enumerate([0, 1, 2, 3] + [3] * 13):
            if i >= 4:
                if (case == 'every-loss' or (case == 'once' and i == 8)
                        or (case == 'alternating' and not i % 2)):
                    p.drop(ch)
                if case == 'cpu-stale':
                    r.k.put(ACK + 12 * ch, 0)
                if case == 'reset-storm':
                    p.reset_all()
            step(r, p, ch)
        row = measured(p, 17)
        assert tuple(row[k] for k in ('uploads', 'queries', 'completions', 'readbacks')) == expected
        assert bool(p.retired()) == (case == 'absent')
        assert all(sample == r.pattern for sample in p.samples)
        record_property('continuity_isp_unit', json.dumps(dict(case=case, **row, **session.lab),
                                                        sort_keys=True))


@pytest.mark.parametrize('fault', [
    'reply-stale', 'reply-wrong', 'timeout', 'no-completion',
    'completion-stale', 'completion-wrong', 'counter-stale',
    ('drop', 0xD000), ('drop', 0xD87C),
])
def test_bad_completion_never_grants_later_hold(session, fault):
    with connection(session) as (r, p):
        assert step(r, p) and not step(r, p)
        p.drop(0)
        p.fault = fault
        assert step(r, p, expect=False)
        assert p.retired() == 1
        n = len(p.queries)
        p.fault = None
        assert step(r, p) and step(r, p)
        assert len(p.queries) == n


@pytest.mark.parametrize('offset', [0xD000, 0xD87C])
def test_bad_upload_is_detected_before_first_reuse(session, offset):
    with connection(session) as (r, p):
        p.fault = ('corrupt', offset)
        assert step(r, p, expect=False)
        # A deferred sample cannot validate the initial physical display.
        assert not p.consumed and not p.samples
        p.fault = None
        assert step(r, p)
        assert len(p.samples) == 1 and p.samples[0] != r.pattern and p.retired()
        assert step(r, p) and not p.holds


@pytest.mark.parametrize('fault', [
    'missing', 'short', 'oversize', 'incomplete-copy', 'old-read', 'wrong-count',
    'reset', 'cpu-cancel', 'service-changed', 'middle-bit', 'wrong-active',
])
def test_failed_first_hold_falls_back_in_same_call(session, fault):
    with connection(session) as (r, p):
        assert step(r, p)
        if fault == 'incomplete-copy':
            p.copy_bytes = SAMPLE_SIZE - 1
        def change(pc):
            if pc != READ:
                return
            lengths = {'missing': 0, 'short': SAMPLE_SIZE - 1, 'oversize': SAMPLE_SIZE + 1}
            if fault in lengths:
                r.u.reg_write(UC_ARM_REG_R0, lengths[fault])
            elif fault == 'wrong-count':
                r.k.put(p.out + 28, 404)
            elif fault == 'old-read':
                r.k.put(p.out + 8, 1)
            elif fault == 'wrong-active':
                r.k.put(p.out + 24, 0)
            elif fault == 'reset':
                p.reset_all()
            elif fault == 'cpu-cancel':
                r.k.put(ACK, 0)
            elif fault == 'service-changed':
                r.k.put(PORT + 24, END | 1)
            elif fault == 'middle-bit':
                r.k.put(p.out + 840, r.k.read32(p.out + 840) ^ 1)
        p.after_service = change
        assert step(r, p)
        p.after_service = None
        assert p.retired() and len(p.samples) == 1 and step(r, p)
        assert p.loads == 3 and p.holds == 0


@pytest.mark.parametrize('offset,value', [
    (0, 1), (0, 3), (4, 3), (8, 0), (8, 52), (12, 0), (12, 0xffffffff),
    (16, 0), (20, 0), (24, 0), (28, 7), (28, 9),
])
def test_changed_witness_or_non_r2_is_terminal(session, offset, value):
    with connection(session) as (r, p):
        assert step(r, p) and not step(r, p)
        original = r.k.read32(PORT + offset)
        r.k.put(PORT + offset, value)
        assert step(r, p) and p.retired()
        r.k.put(PORT + offset, original)
        assert step(r, p)
        assert len(p.queries) == 2


def test_reset_cancels_a_pending_use_and_forces_revalidation(session):
    with connection(session) as (r, p):
        assert step(r, p)
        r.transfer()
        assert p.hold and len(p.samples) == 1 and len(r.observer.transfers) == 1
        p.reset_all()
        # The provider, not the CPU, must cancel use after a lost hold.
        assert not p.hold and not p.banks and len(p.consumed) == 1
        assert step(r, p) and not step(r, p)
        assert len(p.samples) == 2 and not p.retired()
        r.k.put(PORT + 12, 1)
        assert step(r, p) and p.retired()


@pytest.mark.parametrize('service', [ASK, END, READ])
def test_reentrant_service_retires_the_entire_session(session, service):
    with connection(session) as (r, p):
        calls = []
        def enter(pc):
            if pc != service:
                return
            p.on_service = None
            calls.append(pc)
            saved = r.u.context_save()
            r.m.stack -= 0x2000
            try:
                assert not r.m.call(session.client_entries['lab_choose'],
                                    r.epoch, SNAPSHOT_VA, TARGETS[0])
                assert p.retired()
            finally:
                r.m.stack += 0x2000
                r.u.context_restore(saved)
        p.on_service = enter
        assert step(r, p) and step(r, p)
        assert calls == [service] and p.retired()
        assert step(r, p) and not p.holds


@pytest.mark.parametrize('case', ['absent', 'stable', 'once', 'every-loss'])
@pytest.mark.parametrize('slot', [4, 0, 1, 2, 3, 5])
def test_six_slot_transfer_pressure(session, loaded, inputs, case, slot, record_property):
    """Independent CP startup per case and slot. No cross-trial ACK state."""
    from test_sd260_reservation_pipeline import direct
    from tools.native_recipe.cp_joint_frames_probe import DST, compact_expansion_oracle
    from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
    from tools.sd_lut.native_bin import NativeBIN
    raw = inputs[0]
    j = session.start(loaded, raw)
    j.pool.call(0xADB6A2)
    m, frame = j.machine, j.first_frame
    row = scheduled_slot(session.cp, session.bundle, slot, sd_bin=raw, ap_window=window(loaded),
                         parameter=21, colour_first=bool(slot % 2), joint=j)
    assert row['active'] and row['native_matrix_parameters'] == [21] * 16
    assert row['input_revision'] == 2 and row['apply_mask'] == 3
    epoch = j.pool.call('nf_frame_epoch', frame + DST)
    expected = j.pool.payload(frame)
    assert epoch == 1 and sha(expected) == row['frame_sha256']
    assert expected == compact_expansion_oracle(j.cp, j.grids[slot])
    j.frames.append((frame, epoch, expected, m.read32(frame + 0x33F4)))
    _, _, _, src = configure(j)
    observer = TransferObserver(m.kernel, session.bundle.images['ack'])
    sink = DeferredSink(m.u, session, enabled=case != 'absent')
    trace = UploadTrace(m.u)
    writes = []
    try:
        def invoke(ch, call):
            i = len(writes)
            lost = (i >= 4 and case == 'every-loss') or (i == 8 and case == 'once')
            if lost:
                sink.drop(ch)
            trace.clear()
            count = len(observer.transfers)
            call()
            full = case == 'absent' or lost or i < 4
            target = TARGETS[ch]
            assert len(observer.consumers) == i + 1
            assert len(observer.transfers) == count + int(full)
            assert not trace.reads and not observer.pending and not m.read32(ACK + 52)
            assert not m.read32(target + 0xAD40)
            assert [m.read32(ACK + 12 * ch + v) for v in (0, 4, 8)] == [epoch, src, target]
            if full:
                tr = observer.transfers[-1]
                assert tr['locks'] == tr['unlocks'] == 1 and tr['ticket'] == count + 1
                assert tr['lock_result'] == tr['status'] == 0 and tr['gate_clear_before_finish']
                check = check_trace(trace, target=target, source=src, epoch=epoch,
                                    ticket=count + 1, payload=expected)
                assert check['cpu_lut_words'] == 405 and not check['hardware_latch_confirmed']
            else:
                assert trace.writes == [(target + 0xAD40, 4, 0)]
            assert sink.consume(ch, expected, full) == expected
            writes.append(full)

        for ch, target in enumerate(TARGETS):
            m.write32(HANDLE + 0x184, target)
            invoke(ch, lambda: m.kernel.call(PRIMARY, frame, 6))
        callbacks = queue_callbacks(j, frame)
        assert len(callbacks) == 10
        for cb in callbacks:
            invoke(3, lambda: _dispatch(j, [cb]))
        for pc in DIRECT:
            invoke(3, lambda: direct(m, pc, frame))
        for pc in (*PREPARE, *CONDITIONAL):
            trace.clear()
            direct(m, pc, frame)
            assert not trace.writes and not trace.reads and not observer.pending
        j.verify_retained()
        result = measured(sink, 17)
        assert len(DIRECT) == 3 and len(PREPARE) + len(CONDITIONAL) == 12
        assert len(writes) == 17 and sum(writes) == result['uploads']
        assert len(observer.consumers) == 17 and len(observer.transfers) == sum(writes)
        assert result['total_bytes'] == {'absent': 27540, 'stable': 9280,
                                         'once': 12584, 'every-loss': 28092}[case]
        record_property('continuity_isp_pressure', json.dumps(dict(
            case=case, slot=slot + 1, code=NativeBIN.parse(raw).legacy.short_codes[slot],
            parameter=21, format=8, revision=2, source_sha256=sha(raw),
            payload_sha256=sha(expected), ap_output_sha256=sha(loaded),
            write_at=[i + 1 for i, yes in enumerate(writes) if yes], **result,
            **session.lab, physical_bandwidth=False, camera_io=False), sort_keys=True))
    finally:
        trace.close()
        sink.close()
    del j, m, observer, sink
    gc.collect()


@pytest.mark.parametrize('case', ['absent', 'stable', 'once', 'every-loss'])
def test_original_post_dispatch(session, loaded, inputs, case, record_property):
    from sd260_async_support import start, workers, collect
    from sd260_native_queue_support import DispatchTrace, OTHER, inventory, producers
    from test_native_cp_companions import POST
    from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle

    j = start(session, loaded, inputs[0], slot=4, parameter=21)
    m = j.machine
    workers(m)
    collect(j)
    expected = j.frames[-1][2]
    assert expected == compact_expansion_oracle(j.cp, j.grids[4])
    assert expected != compact_expansion_oracle(j.cp, j.native) and m.parameters[-16:] == [21]*16
    t = DispatchTrace(j)
    p = DeferredSink(m.u, session, enabled=case != 'absent')
    writes = []
    def finish(u, pc, size, user):
        fn = t.entered[-1][2]
        if fn == OTHER:
            return
        assert fn == PRIMARY
        count = t.returned[-1][0]
        assert count in (sum(writes), sum(writes) + 1)
        full = count > sum(writes)
        assert p.consume(0, expected, full) == expected
        writes.append(full)
        if case == 'every-loss' or (case == 'once' and len(writes) == 5):
            p.drop(0)
    hook = m.u.hook_add(UC_HOOK_CODE, finish, begin=0xB29134, end=0xB29134)
    m.u.ctl_flush_tb()
    try:
        producers(m, j.first_frame)
        nodes, free = inventory(m)
        m.run_task(POST)
        assert inventory(m) == ([], nodes[::-1] + free)
        assert len(writes) == 10 and len(t.entered) == len(t.returned) == 12
        assert len(m.sent) == len(m.taken) == 16
        assert not m.read32(ACK + 52) and not m.state()['source_lease']
        result = measured(p, 10)
        expected_at = {'absent': list(range(1, 11)), 'every-loss': list(range(1, 11)),
                       'once': [1, 6], 'stable': [1]}[case]
        assert [i + 1 for i, yes in enumerate(writes) if yes] == expected_at
        assert result['total_bytes'] == {'absent': 16200, 'stable': 3904,
                                          'once': 7208, 'every-loss': 16476}[case]
        j.verify_retained()
        record_property('continuity_isp_post', json.dumps(dict(case=case, slot=5, parameter=21,
            format=8, revision=2, write_at=expected_at, source_sha256=sha(inputs[0]),
            ap_output_sha256=sha(loaded), payload_sha256=sha(expected), **result,
            **session.lab, physical_bandwidth=False, camera_io=False), sort_keys=True))
    finally:
        m.u.hook_del(hook)
        p.close()
        t.close()


@pytest.mark.parametrize('service', [ASK, END, READ])
def test_reset_while_provider_returns_is_terminal(session, service):
    with connection(session) as (r, p):
        def trigger(pc):
            if pc == service:
                p.after_service = None
                p.reset_all()
        p.after_service = trigger
        assert step(r, p, expect=service != END)
        assert step(r, p)
        assert p.retired() and not p.holds and step(r, p)


@pytest.mark.parametrize('size', [0, 31, 33, 0xffffffff])
def test_invalid_completion_length_never_binds(session, size):
    with connection(session) as (r, p):
        def truncate(pc):
            if pc == END:
                r.u.reg_write(UC_ARM_REG_R0, size)
        p.after_service = truncate
        assert step(r, p) and p.retired()
        assert step(r, p) and not p.holds and not p.samples


def test_previous_identical_sample_cannot_fill_a_short_read(session):
    with connection(session) as (r, p):
        assert step(r, p) and not step(r, p)
        p.drop(0)
        assert step(r, p)
        p.copy_bytes = SAMPLE_SIZE - 1
        assert step(r, p) and p.retired()
        assert len(p.samples) == 2 and p.samples[0] == p.samples[1] == r.pattern
        assert p.holds == 1 and p.loads == 3


def test_counter_limit_retires_across_all_channels(session):
    with connection(session) as (r, p):
        assert step(r, p, 0) and step(r, p, 1) and not step(r, p, 1)
        r.k.put(STATE + 8, 0xfffffffe)
        assert step(r, p, 0) and step(r, p, 1)
        assert p.retired() and len(p.queries) == 3


def test_across_two_verified_banks_a_single_loss_is_local(session):
    with connection(session) as (r, p):
        assert step(r, p, 0) and step(r, p, 1)
        assert not step(r, p, 0) and not step(r, p, 1)
        p.drop(0)
        assert step(r, p, 0) and not step(r, p, 1)
        assert len(p.samples) == 2
        assert not step(r, p, 0)
        assert len(p.samples) == 3 and p.loads == 3


def test_receiver_storage_and_callback_stack(session, record_property):
    from unicorn.arm_const import UC_ARM_REG_SP
    with connection(session) as (r, p):
        depths = []
        def log(pc):
            depths.append((pc, r.m.stack - r.u.reg_read(UC_ARM_REG_SP)))
        p.on_service = log
        assert step(r, p) and not step(r, p) and not step(r, p)
        assert [pc for pc, _ in depths] == [ASK, END, ASK, READ, ASK]
        assert all(0 < depth <= 1024 and depth % 4 == 0 for _, depth in depths)
        assert p.out == STATE + 132 and p.out + SAMPLE_SIZE == STATE + 1784
        record_property('continuity_isp_storage', json.dumps(dict(
            state_bytes=1784, sample_bytes=SAMPLE_SIZE, callback_depths=[n for _, n in depths],
            full_stack_measured=False, **session.lab), sort_keys=True))


@pytest.mark.parametrize('service', [ASK, END])
@pytest.mark.parametrize('count', [16, 28, 29, 30, 31])
def test_successful_return_with_partial_status_is_refused(session, service, count):
    from unicorn.arm_const import UC_ARM_REG_R1
    with connection(session) as (r, p):
        assert step(r, p)
        if service == END:
            p.drop(0)
        before = []
        def save(pc):
            if pc == service:
                out = r.u.reg_read(UC_ARM_REG_R1 if service == ASK else UC_ARM_REG_R0)
                before.append((out, bytes(r.u.mem_read(out, 32))))
        def partial(pc):
            if pc == service:
                out, original = before[-1]
                # Model a provider which incorrectly reports success after
                # copying only the prefix. Leave the original suffix untouched.
                r.u.mem_write(out + count, original[count:])
        p.on_service, p.after_service = save, partial
        assert step(r, p) and p.retired()
        assert len(before) == 1 and step(r, p) and not p.holds
