"""R2 video queue QA using the integrated AP result and CP colour tasks.

The original producers, indirect target fetch, readers and uploads execute.
Host code owns queue delivery, record return, callback args, target selection,
frame masks, external service inputs and when a paused callback may resume.
"""
import gc
import json

import pytest

from sd260_dispatch_support import CAPACITY, OTHER, ColourQueue, ReaderTrace
from sd260_session import sha, window
from test_sd260_frame_validity import reopen
from test_sd260_integrated import CP, session, inputs, worker, cycle
from tools.native_recipe.cp_joint_frames_probe import DST
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, HANDLE, NP, NX, PRIMARY, TARGETS, TransferObserver, _dispatch, configure,
)
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_upload_receipt_probe import check_trace


@pytest.fixture
def video(session, inputs, cycle, request, record_property):
    slot, parameter = request.param
    raw, data = inputs[0], cycle[0][CP].data
    j = session.start(data, raw)
    j.pool.call(0xADB6A2)
    m = j.machine
    row = scheduled_slot(session.cp, session.bundle, slot, sd_bin=raw,
                         ap_window=window(data), parameter=parameter, joint=j)
    assert row['active'] and row['native_matrix_parameters'] == [parameter]*16
    assert not session.bundle.report['upload_policy']['cpu_receipt_reuse']
    frame = j.first_frame
    epoch = j.pool.call('nf_frame_epoch', frame+DST)
    assert epoch == row['published_epoch'] == 1
    j.frames.append((frame, epoch, j.pool.payload(frame), m.read32(frame+0x33F4)))
    _, _, expected, snapshot = configure(j)
    assert sha(expected) == row['frame_sha256']
    observer = TransferObserver(m.kernel, session.bundle.images['ack'])
    queue = ColourQueue(j, frame)
    trace = ReaderTrace(queue)
    try:
        yield j, queue, trace, observer, frame, expected, snapshot
        assert queue.take() is None and not queue.held
        assert m.read32(queue.pool+8) == CAPACITY
        assert not observer.pending and not m.read32(ACK+52)
        assert not m.read32(NP+8) and not m.read32(NX+12) and not m.read32(NX+24)
        j.verify_retained()
        record_property('video_boundaries', json.dumps(dict(
            ap_output_sha256=sha(data), source_bin_sha256=sha(raw),
            initial_slot=slot+1, initial_parameter=parameter, initial_frame_sha256=sha(expected),
            original_descriptors=CAPACITY, original_colour_jobs=len(queue.original),
            other_jobs_executed=False, host_fifo=True, native_video_dequeue=False,
            native_indirect_target_load=True, native_frame_kind_selection=False,
            physical_parallelism=False, exhaustive_indirect_dispatch=False,
            hardware_latch_confirmed=False, camera_io=False), sort_keys=True))
    finally:
        trace.close()
        del j, m, queue, trace, observer
        gc.collect()


def accepted(trace, observer, *, frame, epoch, expected, snapshot, target, number):
    m = trace.m
    assert m.u.mem_read(frame+0x14F7, 1) == b'\0'
    assert not observer.pending and len(observer.consumers) == len(observer.transfers) == number
    assert observer.consumers[-1] == (0xADB30E, snapshot)
    receipt = observer.assert_success(expected, target)
    assert receipt['payload'] == snapshot and receipt['ticket'] == number
    row = check_trace(trace.stores, target=target, source=snapshot, epoch=epoch,
                      ticket=receipt['ticket'], payload=expected)
    assert row['cpu_lut_words'] == 405 and row['cpu_lut_segments'] == 8
    assert not row['emulated_window_reads']
    assert m.read32(ACK+12*TARGETS.index(target)) == epoch
    assert not m.read32(NP+8) and not m.read32(NX+12) and not m.read32(NX+24)
    return row


def denied(trace, observer, frame, number):
    m = trace.m
    assert m.u.mem_read(frame+0x14F7, 1) == b'\1'
    assert len(observer.consumers) == len(observer.transfers) == number and not observer.pending
    assert not trace.stores.writes and not trace.stores.reads
    assert not m.read32(ACK+52) and not m.read32(NP+8)
    assert not m.read32(NX+12) and not m.read32(NX+24)


@pytest.mark.parametrize('video', [(i, 21) for i in range(6)] + [(4, 0)], indirect=True)
def test_fifo_versus_explicit_selection(video, record_property):
    j, q, t, observer, frame, expected, snapshot = video
    m = j.machine
    initial = q.check()
    m.write32(HANDLE+0x184, TARGETS[0])
    last = q.original[-1]
    d = last['descriptor']
    args = dict(frame=frame, epoch=1, expected=expected, snapshot=snapshot)
    # This control directly calls the reader. No descriptor is fetched.
    t.clear()
    m.kernel.call(PRIMARY, frame, last['kind'])
    assert t.events == [(PRIMARY, frame, last['kind'])]
    accepted(t, observer, target=TARGETS[0], number=1, **args)
    # The historical helper executes an indirect fetch, but the caller
    # chooses the tail explicitly and never removes it from the queue.
    t.clear()
    _dispatch(j, [last])
    assert t.events == t.expected(d) and d == initial[-1]+8 and q.check() == initial
    accepted(t, observer, target=TARGETS[0], number=2, **args)

    order, receipts = [], []
    while (d := q.take()) is not None:
        if m.read32(d+8) == OTHER+1:
            order.append(None)
        else:
            target = TARGETS[len(receipts) % len(TARGETS)]
            m.write32(HANDLE+0x184, target)
            actual, kind = t.invoke(d)
            assert actual == frame
            order.append(kind)
            receipts.append(accepted(t, observer, target=target, number=3+len(receipts), **args))
        q.release(d)
    assert order == [6, None, 6, None, 6, 6, 4, 1, 6, 6, 0, 0]
    assert len(receipts) == 10
    record_property('fifo', json.dumps(dict(
        order=order, other_jobs_dropped=2, queued_transfers=len(receipts),
        explicit_tail_control=1, direct_control=1, queue_tickets=[r['ticket'] for r in receipts],
        queue_targets=[r['target'] for r in receipts],
        queued_cpu_words=sum(r['cpu_lut_words'] for r in receipts),
        queued_cpu_segments=sum(r['cpu_lut_segments'] for r in receipts)), sort_keys=True))


@pytest.mark.parametrize('video', [(4, 21)], indirect=True)
@pytest.mark.parametrize('restart', [False, True], ids=['republish', 'reopen'])
def test_inflight_callback_and_recycled_node(video, restart, record_property):
    """Suspend after the CP has read the target, before any reader lock."""
    j, q, t, observer, old, payload, snapshot = video
    m = j.machine
    m.write32(HANDLE+0x184, TARGETS[0])
    d = q.take()
    resume = t.pause(d, PRIMARY)
    assert not m.read32(NX+12) and not m.read32(NP+8)
    if restart:
        j.pool.call(0x23D314, 0, m.native_output_descriptor)
        reopen(j)
    # Subsequent generations use the existing explicit worker driver.
    # Reuse bank, slot and colour bytes without reusing the old frame.
    for slot in (5, 4):
        j.generation(slot)
    fresh, epoch, expected, source = configure(j)
    assert fresh != old and epoch == 3 and expected == payload and source == snapshot
    assert q.check() and len(q.held) == 1
    t.stores.clear()
    resume()
    denied(t, observer, old, 0)
    q.release(d)
    # The real producer appends to the tail using the just-returned node.
    assert q.append_colour(fresh) == d
    stale, skipped = 1, 0
    while (next_d := q.take()) is not None:
        if m.read32(next_d+8) == OTHER+1:
            skipped += 1
        elif next_d != d:
            assert t.invoke(next_d)[0] == old
            denied(t, observer, old, 0)
            stale += 1
        else:
            assert stale == 10 and skipped == 2 and not q.check()
            assert t.invoke(d) == (fresh, 4)
            accepted(t, observer, frame=fresh, epoch=epoch, expected=expected,
                     snapshot=source, target=TARGETS[0], number=1)
        q.release(next_d)
    assert len(observer.transfers) == 1
    record_property('recycled', json.dumps(dict(
        service_reopened=restart, epochs=[1, 2, 3], explicit_worker_steps=2,
        same_snapshot_and_payload=True, suspended_after_target_fetch=1,
        stale_refused=stale, original_producer_refills=1, fresh_transfers=1,
        other_jobs_dropped=skipped), sort_keys=True))


@pytest.mark.parametrize('video', [(4, 21)], indirect=True)
def test_pending_writer_during_queued_transfer(video, record_property):
    j, q, t, observer, frame, expected, snapshot = video
    m = j.machine
    m.write32(HANDLE+0x184, TARGETS[0])
    d = q.take()
    resume = t.pause(d, 0x78ACE4)
    assert m.read32(ACK+52) == 1 and not m.read32(ACK)
    assert m.read32(NX+12) and m.read32(NP+8) == 1
    assert not m.call(j.publication['np_write_try'], 2)
    assert m.read32(NP+24) == 2 and not m.read32(NP+12)
    resume()
    args = dict(frame=frame, epoch=1, expected=expected, snapshot=snapshot, target=TARGETS[0])
    accepted(t, observer, number=1, **args)
    q.release(d)
    count, dropped = 1, 0
    while (d := q.take()) is not None:
        if m.read32(d+8) == OTHER+1:
            dropped += 1
        else:
            count += 1
            assert t.invoke(d)[0] == frame
            if count == 2:
                denied(t, observer, frame, 1)
                token = m.call(j.publication['np_write_try'], 2)
                assert token and m.read32(NP+12) == 2 and not m.read32(NP+24)
            elif count == 3:
                denied(t, observer, frame, 1)
                assert m.call(j.publication['np_write_end'], 2, token, 0)
                assert m.read32(NP+52) == 1
            else:
                accepted(t, observer, number=count-2, **args)
        q.release(d)
    assert count == 10 and dropped == 2 and len(observer.transfers) == 8
    record_property('writer', json.dumps(dict(
        in_flight_transfer_completed=1, pending_refused=1, writer_refused=1,
        post_abort_transfers=7, other_jobs_dropped=dropped), sort_keys=True))
