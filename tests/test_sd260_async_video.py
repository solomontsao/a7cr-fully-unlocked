"""Original asynchronous CP colour queue consumption on the strict R2 build.

The host supplies ticks, scheduling choices, test notifications and task
storage for affinity. After the fixture's two modeled setup jobs, the kernel
moves all records into receiving tasks. The host provides no delivery bytes.
"""
import gc
import json
import struct
from types import SimpleNamespace

import pytest

from sd260_async_support import QUEUES, collect, external_event, start, workers
from sd260_native_queue_support import (
    AFFINITY_TIDS, DispatchTrace, descriptor, inventory, producers,
)
from sd260_session import sha
from sd260_restart import native_reset_trace
from test_native_cp_companions import COLOUR, GAMMA, PARENT, POST
from test_native_cp_irq_schedule import interrupt
from test_sd260_integrated import CP, inputs, session, worker
from test_sd260_native_queue import compare_transfers
from tools.native_recipe.cp_publication_ack_probe import ACK, NP, PRIMARY, TARGETS
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle


@pytest.fixture(scope='module')
def product(session, inputs, worker):
    assert not session.bundle.report['upload_policy']['cpu_receipt_reuse']
    return worker(session.expected(inputs[1]), inputs[0])[CP].data


def verify_rings(m):
    assert not m.pending and not m.receiver and m.task is None
    assert len(m.records) == 2 and not m.incoming  # Only JointFrames warm-up jobs.
    assert len(m.sent) == len(m.taken) == len(m.task_runs)
    assert len({m.read32(q+24) for q in QUEUES}) == len(QUEUES) == 12
    assert {t[0] for t in m.task_runs} == {m.read32(q+20) for q in QUEUES}
    for q in QUEUES:
        h = m.read32(q+24)
        assert not m.ring(h)[-1]
        assert [r for r in m.sent if r[0] == h] == [r for r in m.taken if r[0] == h]
        m.poll_empty(q)
    assert not any(m.ring(h)[-1] for h in range(1, 91))
    assert not m.notification_accesses
    assert all(m.u.mem_read(p, len(b)) == b and m.allocations[p]['state'] == 'queued'
               for p, b in m.watched.items())


def report(record_property, m, data, raw, **observations):
    verify_rings(m)
    parent = [(p, b) for tid, ident, lr, p, b, state in m.notices
              if tid == 147 and ident == 0x807A0020 and lr == 0xA48CEB and state == 'queued']
    assert parent == m.extra_messages
    assert all(m.watched[p] == b for p, b in parent)
    words = [struct.unpack('<5I', b) for p, b in parent]
    assert [w[0] for w in words] == [0x70BE, 0x70BF, 0x70C0, 0x12000008]
    assert all(w[1:4] == (0, 0, 0) for w in words)
    assert [(tid, ident, link, len(b)) for tid, ident, link, _, b, _ in m.notices[4:]] == [
        (86, 0x811006E9, 0x35336F, 20),
        (85, 0x80920871, 0x8ABCE5, 208),
        (85, 0x80920871, 0x8ABE11, 208),
        (158, 0x807A0020, 0x335687, 20),
    ]
    refused = [p for _, _, _, p, _, result in m.notices if result == 'transport_rejected']
    assert len(refused) == (2 if observations['case'] == 'reject-gamma' else 0)
    assert len(m.watched) == 8-len(refused)
    freed = [f['pointer'] for f in m.gamma_frees if f['result'] == 0]
    for p in refused:
        freed.remove(hex(p))  # Count distinct frees even when the allocator reuses an address.
    # Read-only instrumentation control after the measured work ends. An
    # explicit CPU memcpy on test scratch must be seen by the same hooks.
    measured_accesses = len(m.notification_accesses)
    for p, b in parent:
        prior = len(m.notification_accesses)
        dst = m.kernel.base+0xD0000
        m.kernel.call(0x61E824, dst, p, len(b), thumb=False)
        assert m.u.mem_read(dst, len(b)) == b
        touched = {i for _, _, addr, size in m.notification_accesses[prior:]
                   for i in range(addr, addr+size)}
        assert set(range(p, p+len(b))) <= touched
    overlap = sorted(set(AFFINITY_TIDS) & {tid for tid, _, _ in m.task_runs})
    assert overlap == [75, 85] and [m.read32(q+20) for q in (COLOUR, GAMMA)] == overlap
    record_property('async_video', json.dumps(dict(
        ap_output_sha256=sha(data), bin_sha256=sha(raw), format=8, native_contract=2,
        slot=5, parameter=21, setup_warmups=2, named_rings=len(QUEUES),
        initialized_rings=90, native_sends=len(m.sent), native_receives=len(m.taken),
        ring_full_rejections=len(m.full), empty_polls=len(QUEUES),
        task_finish_order=[tid for tid, _, _ in m.task_runs],
        notification_senders=[tid for tid, *_ in m.notices],
        notification_bytes=[len(b) for _, _, _, _, b, _ in m.notices],
        external_notifications=len(m.notices), retained_notifications=len(m.watched),
        gamma_transport_rejected=len(refused), native_frees_after_rejection=len(refused),
        notification_accesses=measured_accesses, trace_controls=len(parent),
        notification_read_window='after_sender_return_through_post',
        external_events=[0xE0040, 0x1000000] + ([0x1000100] if observations['case'] == 'cancel'
                                                else []) + [0x8080],
        parent_commands=[hex(w[0]) for w in words], parent_held_accesses=measured_accesses,
        affinity_overlap=overlap, host_schedule=True, external_notification_consumed=False,
        physical_multicore=False, native_task_switch=False, hardware_latch_confirmed=False,
        cpu_receipt_reuse=False, synthetic_capability=True, camera_io=False, **observations
    ), sort_keys=True))


@pytest.mark.parametrize('case', ['normal', 'reject-gamma', 'pressure'])
def test_native_task_rings_and_retained_notifications(session, inputs, product, case, record_property):
    j = start(session, product, inputs[0])
    m = j.machine
    pressure = case == 'pressure'
    workers(m, reject_gamma=case == 'reject-gamma')
    assert m.parameters[-16:] == [21]*16
    snapshot = collect(j)
    assert [h for h, _ in m.taken] == [60, 20, 27, 21, 14, 26, 46, 24, 40, 60, 60, 69, 60, 69, 67]
    assert len(m.sent) == 16 and len(m.notices) == 8
    if pressure:
        # The native POST descriptor permits eight 32-byte entries including
        # the original. These redeliveries use no host-synthesized ticket.
        assert [m.replay(POST, 15) for _ in range(8)] == [1]*7+[0]
        assert m.full == [(65, 0xFFFFFFCE)]
        assert m.ring(65)[1:] == (0, 0, 0, 8)
    t = DispatchTrace(j)
    try:
        frame, _, expected, _ = j.frames[-1]
        producers(m, frame)
        queue, free = inventory(m)
        assert len(queue) == 12
        plan = [descriptor(m, n) for n in queue]
        assert sum(row[2] == PRIMARY for row in plan) == 10
        m.run_task(POST)
        assert not m.state()['source_lease'] and not m.read32(NP+60)
        assert t.entered == plan and len(t.released) == 12
        assert inventory(m) == ([], queue[::-1]+free)
        assert t.affinity == [(tid, 0xFFFFFFD7) for tid in reversed(AFFINITY_TIDS)]
        if pressure:
            for _ in range(7):
                m.run_task(POST)
            assert m.ring(65)[1:] == (256, 0, 0, 0)
        assert t.deliveries == [(0, 1, 1)] + [(0, 1, 0)]*(7 if pressure else 0)
        assert t.posts == [0] and len(t.walks) == 1 and t.entered == plan
        assert inventory(m) == ([], queue[::-1]+free)
        t.assert_between_callbacks()
        receipts = compare_transfers(t, expected, snapshot, False)
        assert len(receipts) == 10 and m.read32(ACK) == 1
        j.verify_retained()
        report(record_property, m, product, inputs[0], case=case, epoch=1,
               post_calls=len(t.posts), nodes=len(plan), affinity_dormant=len(t.affinity),
               cpu_uploads=len(receipts), cpu_lut_words=sum(r['cpu_lut_words'] for r in receipts),
               duplicate_post_ignored=len(t.deliveries)-1, frame_sha256=sha(expected))
    finally:
        t.close()
        del m, j, t
        gc.collect()


def test_cancelled_generation_requeues_native_only(session, inputs, product, record_property):
    j = start(session, product, inputs[0])
    m = j.machine
    workers(m, cancel=True)
    assert m.state()['epoch'] == m.state()['failed'] == m.state()['recovery_queued_epoch'] == 1
    assert not m.read32(NP+52) and not m.read32(ACK)
    assert m.sent[-1][0] == m.read32(PARENT+24)
    m.run_task(PARENT)
    assert m.state()['epoch'] == 2 and m.state()['native_only'] == 1
    assert m.state()['gamma'] == m.state()['colour'] == 2
    assert [h for h, _ in m.sent[-2:]] == [20, 14]
    for idx, (queue, key, first) in enumerate(((GAMMA, 'gamma', 6), (COLOUR, 'colour', 9))):
        # The new job is already in the ring. Queue the actual old record
        # behind it. Only the new generation may complete work.
        new = m.sent[15+idx]
        old = m.sent[first]
        assert [struct.unpack_from('<I', r[1], 20)[0] for r in (old, new)] == [1, 2]
        assert m.replay(queue, first) == 1
        m.run_task(queue)
        assert m.taken[-1] == new and m.state()[key] == 4
        before = m.state()
        assert before['rejected_callbacks'] == idx
        m.run_task(queue)
        assert m.taken[-1] == old
        assert m.state() == dict(before, rejected_callbacks=idx+1)
        assert not m.read32(NP+52)
    assert struct.unpack('<5I', m.u.mem_read(0x111D80+92, 20)) == (6, 6, 0, 6, 6)
    external_event(m, 0x1000100)
    interrupt(m, 0x135A)
    snapshot = collect(j, epoch=2)
    assert len(m.sent) == 21 and not m.state()['recovery_pending']
    frame, epoch, expected, _ = j.frames[-1]
    assert epoch == 2 and expected != compact_expansion_oracle(j.cp, j.grids[4])
    assert expected == compact_expansion_oracle(j.cp, j.native)
    t = DispatchTrace(j)
    try:
        producers(m, frame)
        queue, free = inventory(m)
        plan = [descriptor(m, n) for n in queue]
        assert len(plan) == 12
        m.run_task(POST)
        assert t.entered == plan and len(t.released) == 12
        assert inventory(m) == ([], queue[::-1]+free)
        assert t.posts == [0] and t.deliveries == [(0, 1, 1)]
        assert not m.state()['source_lease'] and not m.read32(NP+60)
        assert t.affinity == [(tid, 0xFFFFFFD7) for tid in reversed(AFFINITY_TIDS)]
        n = 0
        for item, (count, writes, reads) in zip(plan, t.returned, strict=True):
            assert not reads
            if item[2] == PRIMARY:
                r = t.observer.assert_success(expected, TARGETS[0], index=n)
                assert r['payload'] == snapshot and not r['ticket']
                native_reset_trace(SimpleNamespace(writes=writes), TARGETS[0], expected)
                n += 1
            else:
                assert not writes
            assert count == n
        assert n == len(t.observer.transfers) == 10 and not m.read32(ACK)
        assert t.observer.consumers == [(0xADB30E, snapshot)]*10
        t.assert_between_callbacks()
        j.verify_retained()
        report(record_property, m, product, inputs[0], case='cancel', epoch=2,
               cancelled_epoch=1, stale_worker_rejections=m.state()['rejected_callbacks'],
               native_only=True, managed_tickets=0, post_calls=len(t.posts),
               nodes=len(plan), affinity_dormant=len(t.affinity), cpu_uploads=n,
               cpu_lut_words=n*405, frame_sha256=sha(expected))
    finally:
        t.close()
        del m, j, t
        gc.collect()
