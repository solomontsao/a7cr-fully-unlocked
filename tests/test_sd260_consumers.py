"""Compare the same NC input through persistent receivers and cancellation.

The fixture supplies the service boundary, tick times, the single kernel
owner during callbacks and when to resume each saved register context.
"""
from collections import Counter
import gc
import json
from types import SimpleNamespace

import pytest

from sd260_async_support import QUEUES, external_event
from sd260_consumers_support import collect, schedule, tick
from sd260_native_queue_support import AFFINITY_TIDS, DispatchTrace, descriptor, inventory, producers
from sd260_restart import native_reset_trace
from sd260_session import sha
from sd260_stream_support import CopyMeter
from test_native_cp_companions import COLOUR, GAMMA, PARENT, POST
from test_sd260_async_video import product, verify_rings
from test_sd260_integrated import session, inputs, worker
from test_sd260_native_queue import compare_transfers
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
from tools.native_recipe.cp_publication_ack_probe import ACK, CHUNKS, NP, PRIMARY, TARGETS


def retry_native(m):
    assert m.state()['epoch'] == m.state()['failed'] == m.state()['recovery_queued_epoch'] == 1
    assert not m.read32(NP+52) and not m.read32(ACK)
    m.run_task(PARENT)
    assert m.state()['native_only'] == 1 and m.state()['epoch'] == 2
    for index, (q, field, stale) in enumerate(((GAMMA, 'gamma', 6), (COLOUR, 'colour', 9))):
        # The original send storage is still intact. Use the CP queue
        # method, not a host memory copy, to requeue the old work.
        assert m.replay(q, stale) == 1
        m.run_task(q)
        assert m.taken[-1] == m.sent[15+index] and m.state()[field] == 4
        before = m.state()
        m.run_task(q)
        assert m.taken[-1] == m.sent[stale]
        assert m.state() == dict(before, rejected_callbacks=index+1)
        assert not m.read32(NP+52)
    external_event(m, 0x1000100)
    tick(m, 0x135A)


def check_native_only(trace, expected, snapshot):
    n = 0
    for entry, (count, writes, reads) in zip(trace.entered, trace.returned, strict=True):
        assert not reads
        if entry[2] == PRIMARY:
            row = trace.observer.assert_success(expected, TARGETS[0], index=n)
            assert row['payload'] == snapshot and row['ticket'] == 0
            native_reset_trace(SimpleNamespace(writes=writes), TARGETS[0], expected)
            n += 1
        else:
            assert not writes
        assert count == n
    assert n == 10 and trace.observer.consumers == [(0xADB30E, snapshot)]*n
    assert not trace.m.read32(ACK)


def receiver_checks(m):
    verify_rings(m)
    registry = {m.read32(q+20) for q in QUEUES}
    active = registry if m.ready else registry-set(AFFINITY_TIDS)
    assert set(m.contexts) == set(m.starts) == active
    saves = [t for t, _, _ in m.task_runs if t in active]
    assert len(m.starts) == len(active) and len(m.waits) == len(active)+len(saves)
    assert len(set(m.waits)) == len(active)  # Same native handle and stack slot every time.
    assert Counter(t for t, _, _ in m.waits) == Counter(m.starts)+Counter(saves)
    assert m.before_handoff == [20, 20, 20, 20, 18, 208, 208, 20]
    assert [n[0] for n in m.notices] == [147]*4+[86, 85, 85, 158]
    assert m.in_flight == {ptr:len(data) for ptr, data in m.watched.items()}
    assert len(m.in_flight) == 8 and not m.after_handoff
    assert len(m.extra_messages) == 4 and all(m.watched[p] == data for p, data in m.extra_messages)


@pytest.mark.parametrize('case', ['repeat', 'wake', 'cancel'])
def test_persistent_video_receivers(session, inputs, product, case, record_property):
    cancel, direct = case == 'cancel', case != 'repeat'
    j = schedule(session, product, inputs[0], cancel=cancel)
    m = j.machine
    assert m.parameters[-16:] == [21]*16
    if cancel:
        retry_native(m)
    if direct:
        m.wait_for_post()
    snapshot = collect(j, epoch=2 if cancel else 1)
    assert len(m.sent) == (21 if cancel else 16)
    frame, epoch, payload, _ = j.frames[-1]
    assert (payload == compact_expansion_oracle(j.cp, j.grids[4])) == (not cancel)
    assert (payload == compact_expansion_oracle(j.cp, j.native)) == cancel
    for tid in AFFINITY_TIDS:
        if tid not in m.control:
            m.activate(tid, None)
    assert len(m.control) == 17 and len(m.activations) == 10
    before = m.bindings()
    trace = DispatchTrace(j)
    meter = CopyMeter(m.u)
    try:
        producers(m, frame)
        nodes, free = inventory(m)
        plan = [descriptor(m, node) for node in nodes]
        assert len(plan) == 12 and sum(r[2] == PRIMARY for r in plan) == 10
        if direct:
            m.run_task(POST)
        else:
            # Pause the consumer inside its first callback return. The original
            # loop must finish before its next receive sees the duplicate.
            finish = m.run_task(POST, stop=0xB29134)
            assert len(trace.observer.transfers) == 1 and not trace.released
            assert not m.call('nl_cancel', 1) and m.state()['source_lease'] == 1
            assert m.replay(POST, 15) == 1 and m.ring(m.read32(POST+24))[-1] == 1
            finish()
            assert inventory(m) == ([], nodes[::-1]+free)
            m.run_task(POST)
        assert trace.posts == [0] and trace.walks == [0x4DD84B]
        assert trace.deliveries == [(0, 1, 1)] + ([] if direct else [(0, 1, 0)])
        assert trace.entered == plan and len(trace.released) == 12
        assert inventory(m) == ([], nodes[::-1]+free)
        assert not m.state()['source_lease'] and not m.read32(NP+60) and not m.read32(ACK+52)
        assert len(trace.observer.transfers) == 10
        assert meter.source == [(snapshot+i, 4) for i in range(0, 1620, 4)]*10
        assert meter.dest == [(TARGETS[0]+off+i, 4)
                              for off, n in CHUNKS for i in range(0, n, 4)]*10
        assert not meter.failed and len(meter.spans) == 10
        if cancel:
            check_native_only(trace, payload, snapshot)
        else:
            assert len(compare_transfers(trace, payload, snapshot, False)) == 10
        trace.assert_between_callbacks()
        j.verify_retained()
        receiver_checks(m)
        assert len(m.taken) == {'repeat': 17, 'wake': 16, 'cancel': 21}[case]
        assert before == m.bindings() and m.state()['rejected_callbacks'] == 2*int(cancel)
        assert trace.affinity == [(tid, 0xFFFFFFD7) for tid in reversed(AFFINITY_TIDS)]
        record_property('video_consumers', json.dumps(dict(
            case=case, source_sha256=sha(inputs[0]), ap_output_sha256=sha(product),
            frame_sha256=sha(payload), format=8, native_contract=2, slot=5, parameter=21,
            parameter_reads=16, epoch=epoch, native_only=cancel, task_entries=m.starts,
            kernel_activations=len(m.activations), affinity_only=m.activations[12:],
            affinity_before=before, affinity_after=m.bindings(), affinity_returns=trace.affinity,
            native_sends=len(m.sent), native_receives=len(m.taken), saved_waits=len(m.waits),
            repeated_receiver_calls=len(m.waits)-2*len(m.starts),
            task_finish_order=[t for t, _, _ in m.task_runs],
            max_stack_bytes=max(n for _, _, n in m.task_runs),
            native_queue_control=True, native_blocking_wait=direct, native_task_switch=False,
            direct_stack_bytes=len(m.direct_writes) if direct else 0,
            dispatch_to_woken_task=direct, ring_records=len(m.sent)-int(direct),
            post_returned=True, post_running=False, dormant_affinity=list(AFFINITY_TIDS),
            host_schedule=True, shared_kernel_owner=True, physical_multicore=False,
            notification_bytes=[len(n[4]) for n in m.notices],
            sender_written_bytes=m.before_handoff, notification_accesses=len(m.after_handoff),
            external_notification_consumed=False, external_notification_service='host',
            parent_notifications=len(m.extra_messages), external_notifications=len(m.in_flight),
            stale_rejections=m.state()['rejected_callbacks'], duplicate_posts=len(trace.deliveries)-1,
            nodes=len(trace.entered), returned=len(trace.released), post_calls=len(trace.posts),
            cpu_uploads=len(trace.observer.transfers), cpu_words_read=len(meter.source),
            cpu_words_written=len(meter.dest), tickets=[r['ticket'] for r in trace.observer.transfers],
            peer_response_simulated=True, cpu_receipt_reuse=False, synthetic_capability=True,
            camera_io=False, hardware_latch_confirmed=False, physical_bandwidth=False,
        ), sort_keys=True))
    finally:
        meter.close()
        trace.close()
        del j, m, trace, meter
        gc.collect()


def test_all_ready_until_affinity_service(session, inputs, product, record_property):
    """Stop at the unavailable processor service. Never fake its response."""
    from unicorn import UC_HOOK_MEM_READ
    j = schedule(session, product, inputs[0], all_ready=True)
    m = j.machine
    assert m.parameters[-16:] == [21]*16
    snapshot = collect(j)
    for tid in AFFINITY_TIDS:
        if tid not in m.control:
            m.activate(tid, None)
    assert len(m.control) == len(m.activations) == 17
    assert len(m.starts) == 12 and {75, 85} <= set(m.starts)
    assert set(m.activations)-set(m.starts) == set(AFFINITY_TIDS)-{75, 85}
    assert all(m.u.mem_read(m.control[t]+12, 1) == b'\1' for t in AFFINITY_TIDS)
    frame, epoch, payload, ptr = j.frames[-1]
    assert epoch == 1 and payload == compact_expansion_oracle(j.cp, j.grids[4])
    assert payload != compact_expansion_oracle(j.cp, j.native)
    # The original task descriptors specify logical CPU numbers 1..4.
    # Supply these identities in the otherwise empty fixture CPU blocks.
    for index, block in enumerate(m.blocks, 1):
        assert not m.read32(block+0x4C)
        m.kernel.put(block+0x4C, index)
    access = []

    def seen(u, kind, addr, n, value, unused):
        assert n == 4
        access.append((addr-0xEA51A0, m.read32(addr)))

    hook = m.u.hook_add(UC_HOOK_MEM_READ, seen, begin=0xEA51A0, end=0xEA51A0+7*16-1)
    trace = DispatchTrace(j)
    meter = CopyMeter(m.u)
    try:
        producers(m, frame)
        nodes, free = inventory(m)
        plan = [descriptor(m, n) for n in nodes]
        assert len(nodes) == 12 and sum(t[2] == PRIMARY for t in plan) == 10
        # This is the first request observed after the final colour read.
        # The queue has been read, but POST has not returned to its caller.
        service = 0x5F9C44
        m.run_task(POST, stop=service)
        assert m.u.reg_read(m.a.UC_ARM_REG_PC) == service
        assert m.u.reg_read(m.a.UC_ARM_REG_LR) == 0x606B88
        assert m.u.reg_read(m.a.UC_ARM_REG_R0) == m.bindings()[-1] == 4
        assert access == [(96, 75), (100, 4)]
        assert not trace.affinity and trace.deliveries == [(0, 1, 1)]
        assert m.read32(0x111F28) == 0x80000001 and m.read32(NP+60) == 1
        assert m.state()['source_lease'] == 1
        assert trace.entered == plan and len(trace.returned) == 12
        assert len(compare_transfers(trace, payload, snapshot, False)) == 10
        assert meter.source == [(snapshot+i, 4) for i in range(0, 1620, 4)]*10
        assert meter.dest == [(TARGETS[0]+off+i, 4)
                              for off, n in CHUNKS for i in range(0, n, 4)]*10
        assert len(m.taken) == len(m.sent) == 16 and len(m.task_runs) == 15
        assert m.u.mem_read(ptr, len(payload)) == payload
        for q in QUEUES:
            h = m.read32(q+24)
            assert [r for r in m.sent if r[0] == h] == [r for r in m.taken if r[0] == h]
            assert not m.ring(h)[-1]
        assert not m.notification_accesses and not m.after_handoff
        assert len(m.in_flight) == len(m.notices) == len(m.watched) == 8
        assert m.before_handoff == [20, 20, 20, 20, 18, 208, 208, 20]
        record_property('video_consumers', json.dumps(dict(
            case='ready-boundary', source_sha256=sha(inputs[0]), ap_output_sha256=sha(product),
            frame_sha256=sha(payload), format=8, native_contract=2, slot=5, parameter=21,
            parameter_reads=16, epoch=epoch, native_only=False, task_entries=m.starts,
            kernel_activations=len(m.activations), affinity_only=m.activations[12:],
            ready_affinity_tasks=list(AFFINITY_TIDS), placement=m.bindings(),
            first_request_tid=75, first_request_cpu=4, affinity_returns=trace.affinity,
            post_returned=False, post_running=True, service_executed=False,
            native_sends=len(m.sent), native_receives=len(m.taken), saved_waits=len(m.waits),
            task_finish_order=[t for t, _, _ in m.task_runs], ring_records=16,
            native_queue_control=True, native_blocking_wait=False, native_task_switch=False,
            host_schedule=True, shared_kernel_owner=True, physical_multicore=False,
            notification_bytes=[len(n[4]) for n in m.notices],
            sender_written_bytes=m.before_handoff, notification_accesses=len(m.after_handoff),
            external_notification_consumed=False, external_notification_service='host',
            parent_notifications=len(m.extra_messages), external_notifications=len(m.in_flight),
            nodes=len(trace.entered), returned=len(trace.released), post_calls=len(trace.posts),
            cpu_uploads=len(trace.observer.transfers), cpu_words_read=len(meter.source),
            cpu_words_written=len(meter.dest), tickets=[r['ticket'] for r in trace.observer.transfers],
            peer_response_simulated=True, cpu_receipt_reuse=False, synthetic_capability=True,
            camera_io=False, hardware_latch_confirmed=False, physical_bandwidth=False,
        ), sort_keys=True))
    finally:
        meter.close()
        trace.close()
        m.u.hook_del(hook)
        del j, m, trace, meter
        gc.collect()

