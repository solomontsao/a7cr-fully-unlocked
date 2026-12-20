"""Exercise native POST list handling, separately from the host FIFO controls."""
import gc
import json
from types import SimpleNamespace

import pytest

from sd260_native_queue_support import (
    AFFINITY_TIDS, CAPACITY, HEAD, OTHER, POST_REQUEST, DispatchTrace, descriptor,
    interleave, inventory, prepare, producers,
)
from sd260_session import sha
from test_native_cp_companions import POST
from test_sd260_frame_validity import reopen
from test_sd260_integrated import CP, session, inputs, worker
from tools.native_recipe.cp_publication_ack_probe import ACK, NP, NX, PRIMARY, TARGETS
from tools.native_recipe.cp_upload_receipt_probe import check_trace
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


@pytest.fixture(scope='module')
def applied(session, inputs, worker):
    assert session.bundle.report['upload_policy']['cpu_receipt_reuse'] is False
    return worker(session.expected(inputs[1]), inputs[0])[CP].data


def compare_transfers(trace, expected, snapshot, denied):
    observer = trace.observer
    receipts = []
    for entry, (count, writes, reads) in zip(trace.entered, trace.returned, strict=True):
        if entry[2] == PRIMARY and not denied:
            ticket = len(receipts)+1
            row = observer.assert_success(expected, TARGETS[0], index=ticket-1)
            assert row['ticket'] == ticket and row['payload'] == snapshot
            receipt = check_trace(SimpleNamespace(writes=writes, reads=reads), target=TARGETS[0],
                                  source=snapshot, epoch=1, ticket=ticket, payload=expected)
            assert receipt['cpu_lut_words'] == 405 and receipt['cpu_lut_segments'] == 8
            assert not receipt['emulated_window_reads']
            receipts.append(receipt)
        else:
            assert not writes and not reads
        assert count == len(receipts)
    assert len(observer.transfers) == len(receipts)
    assert observer.consumers == [(0xADB30E, snapshot)] * len(receipts)
    assert not observer.pending and not trace.m.read32(ACK+52)
    return receipts


NORMAL = (6, None, 6, None, 6, 6, 4, 1, 6, 6, 0, 0)


@pytest.mark.parametrize('case,indices,order', [
    ('reentrant', range(10), NORMAL),
    ('shuffled', (9, 4, 5, 0, 1), (0, 4, 1, 6, None, 6)),
    ('empty', (), ()),
    ('full', (4,)*(CAPACITY+1), (4,)*CAPACITY),
    ('revoked', range(10), NORMAL),
    ('mixed', range(10), NORMAL),
], ids=['reentrant', 'shuffled', 'empty', 'full', 'revoked', 'mixed'])
def test_native_post_queue(session, inputs, applied, case, indices, order, record_property):
    j, post, snapshot = prepare(session, applied, inputs[0])
    m, frame, expected = j.machine, j.first_frame, j.frames[-1][2]
    trace = DispatchTrace(j)
    try:
        queue, all_nodes = inventory(m)
        assert not queue and len(all_nodes) == CAPACITY
        producers(m, frame, indices)
        queue, free = inventory(m)
        assert queue == all_nodes[:len(order)] and free == all_nodes[len(order):]
        assert trace.issued == len(order) + (case == 'full')
        assert trace.rejected == int(case == 'full')
        planned = [descriptor(m, node) for node in queue]
        assert planned == [(node+8, frame, PRIMARY if arg is not None else OTHER, arg or 0)
                           for node, arg in zip(queue, order, strict=True)]
        if case == 'revoked':
            j.pool.call(0x23D314, 0, m.native_output_descriptor)
            reopen(j)
            assert j.pool.state()[11:13] == [0, 0]
            j.verify_retained()
            # The service teardown invalidates prior CPU tickets before POST.
            trace.stores.clear()
        if case == 'reentrant':
            queue, free = interleave(j, post, trace)
            planned.append((queue[-1]+8, frame, PRIMARY, 4))
            assert trace.issued == len(planned)
        else:
            receive_scheduler(m, post, POST)
        assert m.delivered and not m.incoming
        assert m.state()['source_lease'] == m.state()['epoch'] == m.state()['failed'] == 0
        assert m.read32(NP+60) == m.read32(0x111F24) == 0
        assert not m.read32(NX+12) and not m.read32(NX+24) and not m.read32(NP+8)
        assert inventory(m) == ([], queue[::-1]+free)
        # Redeliver only the original message after its ticket has been retired.
        receive_scheduler(m, post, POST)
        assert m.delivered and not m.incoming
        states = [1, 0x80000001, 0] if case == 'reentrant' else [1, 0]
        assert trace.deliveries == [(POST_REQUEST, 1, state) for state in states]
        assert trace.posts == [POST_REQUEST] and trace.walks == [0x4DD84B]
        trace.assert_between_callbacks()
        assert trace.affinity == [(tid, 0xFFFFFFD7) for tid in reversed(AFFINITY_TIDS)]
        assert trace.entered == planned
        assert trace.loaded == [d+off for d, *_ in planned for off in (0, 4, 20, 24, 8)]
        assert trace.reset == [(HEAD, len(queue), len(queue))]
        assert trace.released == [(node, len(free)+i) for i, node in enumerate(queue)]
        assert inventory(m) == ([], queue[::-1]+free)
        assert m.u.mem_read(frame+0x14F7, 1) == bytes([case == 'revoked'])
        receipts = compare_transfers(trace, expected, snapshot, case == 'revoked')
        j.verify_retained()
        record_property('native_queue', json.dumps(dict(
            case=case, ap_output_sha256=sha(applied), source_bin_sha256=sha(inputs[0]),
            frame_sha256=sha(expected), slot=5, parameter=21, native_contract=2,
            enqueued=len(queue), attempts=trace.issued, exhausted=trace.rejected,
            callback_order=[kind if pc == PRIMARY else None for _, _, pc, kind in trace.entered],
            other_callbacks=sum(pc == OTHER for _, _, pc, _ in trace.entered),
            post_calls=len(trace.posts), native_walks=len(trace.walks), host_fifo=False,
            returned=len(trace.released), free_nodes=len(inventory(m)[1]),
            cpu_tickets=[r['ticket'] for r in receipts],
            cpu_lut_words=sum(r['cpu_lut_words'] for r in receipts),
            cpu_lut_segments=sum(r['cpu_lut_segments'] for r in receipts),
            post_ticket_states=states, post_request=POST_REQUEST,
            appended_in_walk=[4] if case == 'reentrant' else [],
            stale_redelivery=True, running_redelivery=case == 'reentrant',
            comparator_ticks=[0x1357, 0x1359], external_events=[0xE0040, 0x1000000, 0x8080],
            peer_event_simulated=True, asynchronous_consumers=False,
            rtos_delivery='by_value', dormant_affinity_tasks=len(trace.affinity),
            producer_slices=list(indices), target=hex(TARGETS[0]),
            synthetic_capability=True, cpu_receipt_reuse=False,
            descriptor_words_read=len(trace.loaded), native_video_dequeue=True,
            native_pool_return=True, native_indirect_target_load=True,
            native_frame_kind_selection=True, full_rtos=False,
            hardware_latch_confirmed=False, physical_parallelism=False, camera_io=False,
        ), sort_keys=True))
    finally:
        trace.close()
        del j, m, trace
        gc.collect()
