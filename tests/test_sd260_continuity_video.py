"""Persistent R2 video receivers with real CP migration-request processing."""
import gc
import json
from unittest.mock import patch

import pytest

import sd260_async_support
from sd260_consumers_support import AFTER_CALLBACK, Consumers, collect, schedule, tick
from sd260_native_queue_support import DispatchTrace, descriptor, inventory, producers
from sd260_session import sha
from test_native_cp_companions import POST
from test_sd260_async_video import product, verify_rings
from test_sd260_integrated import session, inputs, worker
from test_sd260_native_queue import compare_transfers
from tools.native_recipe.continuity_video import (
    REQUEST, RETURN, ORDER, SEND, RECEIVE, MIGRATE, WAKE, SLEEP, MigrationSchedule,
    arm_receivers, EXTRA_RECEIVERS,
)
from tools.native_recipe.cp_publication_ack_probe import ACK, NP
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.continuity_video_notices import NotificationQueues, CALLBACK, ENQUEUE, LINK
from tools.native_recipe.continuity_video_sender import run_sender, SenderSchedule


def finish_post(m):
    tid, h = m.read32(POST+20), m.read32(POST+24)
    low, high = m.stacks[tid]
    assert m.task is None and not m.receiver and m.delivered
    m.task, m.receiver = tid, True
    m.u.emu_start(RETURN | 1, m.kernel.return_pc, count=1000000)
    assert m.u.reg_read(m.a.UC_ARM_REG_PC) == AFTER_CALLBACK
    assert low <= m.minimum_stack < high
    m.task_runs.append((tid, h, high-m.minimum_stack))
    m.receiver, m.delivered, m.task = False, False, None
    m.preparing, m.queue = tid, POST
    m.u.emu_start(AFTER_CALLBACK | 1, m.kernel.return_pc, count=5000)
    m.park(tid, POST)


@pytest.mark.parametrize('ready_input', [False, True], ids=['peer-low', 'peer-high'])
def test_native_notifications(session, inputs, product, ready_input, record_property):
    class Notifying(Consumers):
        ready = True
        notification_queues = None

        def _load_initial(self, cp, image, parent_guard, patches):
            assert cp is session.cp and image is session.bundle.images['lifecycle']
            self.u.mem_write(CP_BASE, product)
            assert self.u.mem_read(CP_BASE, len(product)) == product

        def _code(self, u, pc, size, unused):
            if self.notification_queues is not None:
                self.notification_queues.observe(pc)
            return super()._code(u, pc, size, unused)

    def register(m):
        m.notification_queues = NotificationQueues(m)

    with patch.object(sd260_async_support, 'interrupt', tick):
        j = sd260_async_support.start(session, product, inputs[0], machine_factory=Notifying,
                                      after_load=register)
        m = j.machine
        sd260_async_support.workers(m)
    collect(j)
    transport = m.notification_queues
    transport.verify()
    assert not transport.pending
    assert len(m.in_flight) == len(m.notices) == 8
    assert [n[0] for n in m.notices] == [147]*4+[86, 85, 85, 158]
    assert m.before_handoff == [20,20,20,20,18,208,208,20]
    assert [pc for pc, _ in transport.trace] == [CALLBACK, ENQUEUE, LINK]*8
    assert not m.after_handoff
    arm_receivers(m)
    scheduler = SenderSchedule(m)
    try:
        sender = run_sender(scheduler, ready_input=ready_input)
    finally:
        scheduler.close()
    record_property('continuity_notices', json.dumps(dict(
        source_sha256=sha(inputs[0]), ap_output_sha256=sha(product), format=8, native_contract=2,
        messages=len(m.notices), senders=[n[0] for n in m.notices],
        message_bytes=[len(n[4]) for n in m.notices], native_linked_list=True,
        initial_by_head={hex(h):len(v) for h,v in transport.handles.items()}, sender_boundary=sender,
        sender_written_bytes=m.before_handoff, external_notification_consumed=False,
        hardware_latch_confirmed=False, camera_io=False, host_schedule=True,
    ), sort_keys=True))


@pytest.mark.parametrize('parked', [False, True], ids=['early-wake', 'blocked'])
def test_ready_post_migrations(session, inputs, product, parked, record_property):
    j = schedule(session, product, inputs[0], all_ready=True)
    m = j.machine
    assert m.parameters[-16:] == [21]*16
    snapshot = collect(j)
    arm_receivers(m)
    assert len(m.control) == len(m.activations) == 17
    assert len(set(m.starts)) == 17 and set(ORDER) <= set(m.starts)
    frame, epoch, payload, ptr = j.frames[-1]
    before = m.bindings()
    trace = DispatchTrace(j)
    scheduler = MigrationSchedule(m)
    try:
        producers(m, frame)
        nodes, free = inventory(m)
        plan = [descriptor(m, n) for n in nodes]
        assert len(nodes) == 12
        m.run_task(POST, stop=REQUEST)
        assert not trace.affinity and trace.deliveries == [(0, 1, 1)]
        assert trace.entered == plan and len(trace.returned) == 12
        assert len(compare_transfers(trace, payload, snapshot, False)) == 10
        assert m.state()['source_lease'] == 1 and m.read32(NP+60) == 1
        rows = scheduler.run(parked=parked)
        assert rows == [(75, 4, 4, 277), (85, 1, 1, 274), (169, 1, 1, 274),
                        (166, 4, 4, 277), (94, 1, 4, 274), (168, 1, 4, 274),
                        (107, 4, 4, 277)]
        order = [SEND, SLEEP, RECEIVE, MIGRATE, WAKE] if parked else [SEND, RECEIVE, MIGRATE, WAKE, SLEEP]
        assert [c[0] for c in scheduler.calls] == order*7
        assert scheduler.blocks_observed == (list(ORDER) if parked else [])
        assert scheduler.starts == [277, 274]
        assert before == [4, 1, 1, 4, 1, 1, 4]
        assert m.bindings() == [4, 4, 4, 4, 1, 1, 4]
        finish_post(m)
        assert trace.affinity == [(tid, 0) for tid in ORDER]
        assert len(m.sent) == len(m.taken) == len(m.task_runs) == 16
        assert len(trace.released) == 12 and inventory(m) == ([], nodes[::-1]+free)
        assert not m.state()['source_lease'] and not m.read32(NP+60) and not m.read32(ACK+52)
        assert m.u.mem_read(ptr, len(payload)) == payload
        verify_rings(m)
        assert set(m.contexts) == set(m.starts)
        assert len(m.waits) == len(m.starts)+len(m.task_runs)
        assert m.before_handoff == [20, 20, 20, 20, 18, 208, 208, 20]
        assert len(m.in_flight) == 8 and not m.after_handoff
        assert all(not m.ring(handle)[-1] for _, _, handle in EXTRA_RECEIVERS.values())
        record_property('continuity_video', json.dumps(dict(
            source_sha256=sha(inputs[0]), ap_output_sha256=sha(product), format=8,
            native_contract=2, slot=5, parameter=21, epoch=epoch,
            frame_sha256=sha(payload), managers=scheduler.starts, requests=rows,
            receiver_entries=m.starts, extra_receivers_waiting=list(EXTRA_RECEIVERS),
            blocked_requests=scheduler.blocks_observed, wake_before_wait=not parked,
            affinity_results=trace.affinity, bindings_before=before, bindings_after=m.bindings(),
            source_lease=m.state()['source_lease'], post_returned=True,
            application_messages=len(m.sent), application_returns=len(m.task_runs),
            cpu_uploads=len(trace.observer.transfers), notification_pending=len(m.in_flight),
            external_notification_consumed=False, physical_multicore=False,
            mpidr_reads=scheduler.cpu_reads, host_schedule=True, hardware_latch_confirmed=False,
            camera_io=False, synthetic_capability=True,
        ), sort_keys=True))
    finally:
        scheduler.close()
        trace.close()
        del m, j, trace, scheduler
        gc.collect()
