"""The size-qualified AP result is passed unchanged to the route-one CP replay.

Local synthetic capability and platform services remain explicit fixtures.
This test does not build a firmware container or access a device.
"""
from copy import deepcopy
import gc
import json

import pytest

from sd260_boot_support import baseline
from sd260_handoff import adapters, Adapter, SUCCESS
from sd260_size_support import build, Compact, BoundTransport
from sd260_transport import Transport, build as peer_build, SENT, TAKEN, SIZE, PARTS, BIND, WAIT, SEND
from sd260_linked import BUFFER
from sd260_session import sha, window
from sd260_route1_support import parent, workers, alternate, collect, PUB, SAVED, busy
from test_sd260_integrated import inputs
from test_sd260_route1 import route_session
from test_sd260_transport import round_trip
from test_sd_native_transaction import CP, durable


@pytest.fixture(scope='module')
def session(route_session):
    return route_session

@pytest.fixture(scope='module')
def complete_ap(tmp_path_factory):
    return build(tmp_path_factory.mktemp('route1-ap-link'))


@pytest.mark.parametrize('parameter', [0, 21])
def test_real_ap_output_becomes_route_one_input(
        session, baseline, inputs, complete_ap, adapters, parameter, record_property):
    raw, zero = inputs
    initial = deepcopy(baseline)
    initial[CP].data = session.expected(zero)
    expected = durable(baseline)
    m = Compact(complete_ap, initial, raw, expected)
    m.boot(0)
    status, offer = m.publish_result()
    assert status == SUCCESS and m.frozen.files == expected
    actual = bytes(m.files[CP].data)
    assert actual == expected[CP] == session.expected(raw)
    assert actual != initial[CP].data
    assert m.code['code_bytes'] == 32344 and m.code['margin'] == 424
    assert m.code['sha256'] == 'b200b3677ce524e787912432439ce8ab62088848fee6be51aac20b9640321d34'
    assert m.usr_ro and not m.sd_handles and not m.fds
    writes = [e for e in m.events if e['op'] == 'after_pwrite']
    assert writes and all(e['path'] == CP for e in writes)
    m.no_log()

    tx = BoundTransport(m)
    rx = Transport(peer_build('CP'), m.identity)
    assert tx.u is m.uc and tx.init(100, 60) == BIND
    assert rx.init(100, 60) == WAIT
    assert tx.call('bind', BUFFER + 5756, SIZE, 100) == SEND
    for i in range(PARTS):
        round_trip(tx, rx, (m.identity, offer), i, 101 + i)
    assert tx.state() == (SENT, 12)
    receipt_status, received_offer = rx.take(114)
    assert receipt_status == TAKEN and received_offer == offer
    reader = Adapter(adapters[1], m.identity)
    assert reader.choose(m.identity, received_offer, m.reference) == SUCCESS
    assert bytes(m.files[CP].data) == actual

    j = session.start(actual, raw, route=1)
    cp = j.machine
    report, jobs = parent(j, parameter=parameter)
    epoch = cp.state()['epoch']
    assert report['complete_parent_returned'] and epoch
    assert workers(j, jobs) == [1, 1, 0, 1, 1]
    assert alternate(j) == 0
    result = collect(j)
    assert result['actual_apply_return_bits'] == 3
    assert cp.read32(PUB + 52) == epoch
    assert cp.read32(SAVED) == 0 and busy(cp) == [0] * 13
    assert cp.state()['epoch'] == cp.state()['source_lease'] == 0

    record_property('route1_link', json.dumps(dict(
        runtime_parameter=parameter, ap_code_sha256=m.code['sha256'],
        actual_cp_sha256=sha(actual), actual_window_sha256=sha(window(actual)),
        cp_bytes_repaired_between_processors=False,
        transaction_targets=len(expected), file_writes=len(writes),
        one_ap_elf=True, worker_publisher_transport_same_ap_cpu=True,
        separate_guard_controller_cpu=True, frames=12, receipts=12,
        actual_original_parent_returned=True, actual_apply_bits=3,
        published_epoch=epoch, route_precondition=cp.route_precondition,
        synthetic_capability=True, platform_services='host fixtures',
        cp_transport_chooser_native_are_three_separate_cpus=True,
        native_start_after_verified_choose_is_host_dispatch=True,
        platform_native_enter_executed=False,
        platform_ipc=False, hardware_completion=False, camera_io=False,
        full_cold_boot=False, installable=False), sort_keys=True))
    del cp, j, tx, rx, reader, m
    gc.collect()
