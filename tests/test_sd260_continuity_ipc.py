"""Linked R2 admission from the size-qualified AP to an actual route-one task."""
from copy import deepcopy
import gc
import json

import pytest

from sd260_boot_support import baseline
from sd260_continuity_ipc import start
from sd260_handoff import SUCCESS
from sd260_route1_oracle import compare, retain
from sd260_route1_support import parent, workers, alternate, collect, PUB, SAVED, busy
from sd260_size_support import Compact
from test_sd260_integrated import inputs
from test_sd260_route1 import route_session
from test_sd260_route1_link import complete_ap, session
from test_sd_native_transaction import CP, durable


@pytest.mark.parametrize('parameter,route,final_ack', [
    (21, 1, 'delivered'), (0, 1, 'lost'), (21, 3, 'late')])
def test_linked_route(route_session, baseline, inputs, complete_ap, parameter, route,
                      final_ack, record_property):
    raw, zero = inputs
    initial = deepcopy(baseline)
    initial[CP].data = route_session.expected(zero)
    expected = durable(baseline) | {CP: route_session.expected(raw)}
    m = Compact(complete_ap, initial, raw, expected)
    m.boot(0)
    status, offer = m.publish_result()
    assert status == SUCCESS and m.frozen.files == expected
    assert m.code['code_bytes'] == 32344 and m.code['margin'] == 424
    assert m.usr_ro and not m.sd_handles and not m.fds
    assert offer[8:-4] == m.frozen.manifest(m.identity)
    m.no_log()
    j, row = start(route_session, m, parameter=parameter, route=route, final_ack=final_ack)
    cp = j.machine
    try:
        report, jobs = parent(j, parameter=parameter)
        epoch = cp.state()['epoch']
        assert report['complete_parent_returned'] and epoch
        assert workers(j, jobs) == [1, 1, 0, 1, 1]
        assert cp.parameters[-16:] == [parameter] * 16
        oracle = compare(j, raw, 4, parameter)
        assert alternate(j) == 0
        result = collect(j)
        assert result['actual_apply_return_bits'] == 3
        assert cp.read32(PUB + 52) == epoch
        assert cp.read32(SAVED) == 0 and busy(cp) == [0] * 13
        assert cp.state()['epoch'] == cp.state()['source_lease'] == 0
        frame = retain(j, 4, epoch)
        row.update(epoch=epoch, apply_bits=3, frame=frame, oracle=oracle,
                   ap_code_sha256=m.code['sha256'])
        record_property('continuity_ipc', json.dumps(row, sort_keys=True))
    finally:
        del cp, j, m
        gc.collect()
