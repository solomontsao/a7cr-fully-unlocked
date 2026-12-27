"""A blocked host SDK provider and an expiring CP receiver share one boot identity.

The new boot uses actual preserved application files only after the previous
worker and local thread have both returned. No camera task is synthesized.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gc
import json
from threading import Event, current_thread

import pytest

from sd260_boot_support import baseline
from sd260_continuity_ipc import Endpoint, CLOSED, EXPIRED, FREE, RX, SPENT, start
from sd260_guard_support import KEY, STOP_NEW
from sd260_handoff import DECLINED, SUCCESS
from sd260_route1_oracle import compare, retain
from sd260_route1_support import parent, workers, alternate, collect, PUB, SAVED, busy
from test_sd260_continuity_sdk import BlockingWorker, InterruptibleCall, build
from test_sd260_integrated import inputs
from test_sd260_route1 import route_session
from test_sd260_route1_link import session
from test_sd_native_transaction import CP, JOURNAL, durable, transaction_events


@pytest.fixture(scope='module')
def sdk_ap(tmp_path_factory):
    return build(tmp_path_factory.mktemp('ipc-sdk'))


@pytest.mark.parametrize('wake', ['interrupt', 'late'])
def test_expired_receiver_and_fresh_boot(route_session, baseline, inputs, sdk_ap, wake,
                                        record_property):
    raw, zero = inputs
    initial = deepcopy(baseline)
    initial[CP].data = route_session.expected(zero)
    expected = durable(baseline)
    old_files = durable(initial)
    assert expected[CP] != old_files[CP]
    entered, held, release = (Event() for _ in range(3))
    op = {}

    def block(m, event):
        if event['op'] != 'sd_read' or event.get('offset') != 8256 or op:
            return
        token = m.stamp
        io = InterruptibleCall(m.key, token,
                               lambda: m.guard.decision == STOP_NEW and m.stamp == token)
        op.update(token=token, io=io, thread=current_thread())
        entered.set()
        op['interrupted'] = io.wait()
        held.set()
        assert release.wait(30)
        return -4 if op['interrupted'] else None

    old = BlockingWorker(sdk_ap, initial, raw, expected, fault=block)
    receiver = Endpoint(old.identity)
    assert receiver.begin(100, 60) == RX
    old.launch()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(old.run_created_worker)
        try:
            assert entered.wait(30)
            io, token = op['io'], op['token']
            assert io.armed.wait(10)
            assert not old.guard.returned and not old.control('claim')
            assert not io.interrupt(KEY, token)
            assert len(old.sd_handles) == 1 and not transaction_events(old)
            assert receiver.tick(159) == RX and receiver.tick(160) == CLOSED
            assert receiver.state() == (CLOSED, FREE, EXPIRED, 0)
            assert not old.guard.returned and old.control('cancel') == STOP_NEW
            assert old.guard.decision == STOP_NEW and old.stamp == token
            if wake == 'interrupt':
                assert io.interrupt(KEY, token)
            else:
                assert io.complete()
            assert held.wait(10)
            assert not future.done() and not old.guard.returned and len(old.sd_handles) == 1
            assert receiver.claim(None, 161) == SPENT and not old.control('claim')
        finally:
            release.set()
            if 'io' in op:
                op['io'].complete()
        result = future.result(timeout=60)
    assert old.guard.returned and old.guard.decision == STOP_NEW
    assert bool(op['interrupted']) == (wake == 'interrupt')
    assert not op['thread'].is_alive() and not old.sd_handles and not old.fds
    assert old.usr_ro and not transaction_events(old) and JOURNAL not in old.files
    assert old.publish_result() == (DECLINED, None) and 'ho_publish' not in old.trace
    assert durable(old.files) == old_files
    assert receiver.begin(162, 60) == SPENT
    assert 'ct_take' not in receiver.calls and 'ho_choose' not in receiver.calls
    assert 'ho_enter' not in receiver.calls
    receiver.close()

    # New explicit boot identity and receiver. Reuse only the closed files.
    fresh_key = (KEY[0]+1, KEY[1], KEY[2]+1)
    fresh = BlockingWorker(sdk_ap, old.files, raw, expected, key=fresh_key)
    fresh.boot(0)
    assert fresh.identity != old.identity and fresh.publish_result()[0] == SUCCESS
    assert fresh.frozen.files == expected and not fresh.fds and not fresh.sd_handles
    assert fresh.guard.returned and not fresh.stamp & 3
    assert not io.interrupt(fresh_key, token)
    j, row = start(route_session, fresh, parameter=21, route=1)
    cp = j.machine
    try:
        report, jobs = parent(j, parameter=21)
        epoch = cp.state()['epoch']
        assert report['complete_parent_returned'] and epoch == 1
        assert workers(j, jobs) == [1, 1, 0, 1, 1]
        assert cp.parameters[-16:] == [21]*16
        oracle = compare(j, raw, 4, 21)
        assert alternate(j) == 0
        output = collect(j)
        assert output['actual_apply_return_bits'] == 3 and cp.read32(PUB + 52) == epoch
        assert cp.read32(SAVED) == 0 and busy(cp) == [0]*13
        assert cp.state()['epoch'] == cp.state()['source_lease'] == 0
        row.update(wake=wake, old_receiver=receiver.state(), old_status=result['status'],
                   old_offer=False, old_worker_returned=True, old_host_thread_joined=True,
                   old_retained_files=True, sdk_on_camera=False, host_provider=True,
                   ap_code_sha256=fresh.code['sha256'], ap_code_bytes=fresh.code['code_bytes'],
                   fresh_key=True, epoch=epoch, apply_bits=3, frame=retain(j, 4, epoch),
                   oracle=oracle)
        record_property('continuity_ipc_sdk', json.dumps(row, sort_keys=True))
    finally:
        del cp, j, fresh, old
        gc.collect()
