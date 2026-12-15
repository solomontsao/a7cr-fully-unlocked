"""Whole native Gamma worker, real queue records, and held bank ownership."""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_gamma_worker_probe import GammaWorkerMachine, PARAMETER_KEYS
from tools.native_recipe.cp_lifecycle import build_lifecycle


@pytest.fixture(scope='module')
def source():
    path = os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    return Path(path).read_bytes(), build_lifecycle()


@pytest.mark.parametrize('slot', range(6))
def test_complete_original_gamma_and_colour_share_declared_fixture(source, slot):
    cp, image = source
    m = GammaWorkerMachine(cp, image, slot=slot)
    gamma = m.run_gamma()
    assert gamma['counts']['0x351780'] == gamma['counts']['0x8c6fce'] == 1
    assert gamma['selector'] == gamma['output_bank'] == 1
    assert m.read32(0x1A695D4) == 0
    assert gamma['counts'].get('0x42be40', 0) == 0
    assert len(gamma['messages']) == 2
    for row in gamma['messages']:
        assert row['bytes'] == 208 and row['accepted_into_offline_queue']
        assert not row['consumer_executed']
        assert m.allocations[int(row['pointer'], 16)]['state'] == 'queued'
    init, colour = m.warmup()
    assert init['native_mode'] == 1 and colour['native_mode'] == 2
    assert colour['counts']['matrix_callsite'] == 16
    assert colour['counts']['primary_cc1_callsite'] == 1
    assert set(m.parameter_reads) == {hex(key) for key in PARAMETER_KEYS}
    assert all(count == 1 for count in m.parameter_reads.values())
    assert len(m.parameter_mutex_results) == 4
    assert all(row['result'] == 0 for row in m.parameter_mutex_results)
    report = m.gamma_report()
    assert not report['worker_or_algorithm_success_stub']
    assert not report['hardware_publication_verified']
    assert not report['asynchronous_consumers_executed']


@pytest.mark.parametrize('action', ('cancel', 'changed_request', 'duplicate_enqueue'))
def test_original_gamma_return_does_not_release_a_cancelled_or_incomplete_pair(source, action):
    cp, image = source
    m = GammaWorkerMachine(cp, image)
    m.warmup()
    epoch = m.admit()
    m.enqueue(0)
    m.enqueue(1)
    m.call('nl_dispatch_end', epoch)
    assert m.receive(m.records[-2], pause_at=0x351788)
    assert m.state()['gamma'] == 3 and m.state()['colour'] == 2
    assert m.read32(0x1A695D4) == 1
    if action == 'cancel':
        assert m.call('nl_cancel', epoch) == 1
    elif action == 'changed_request':
        m.write32(0x30001000, 0x1358)
    else:
        records = len(m.records)
        before = bytes(m.u.mem_read(0x186DA08, 0xE0))
        m.enqueue(0)
        assert len(m.records) == records
        assert bytes(m.u.mem_read(0x186DA08, 0xE0)) == before
    assert m.call('nl_pair_returned', epoch) == m.call('nl_retire', epoch) == 0
    m.resume()
    assert m.state()['gamma'] == 4 and m.state()['colour'] == 2
    assert m.read32(0x1A695D4) == 0 and m.gamma_selector() == 0
    assert m.call('nl_pair_returned', epoch) == m.call('nl_retire', epoch) == 0
    m.receive(m.records[-1])
    assert m.state()['gamma'] == m.state()['colour'] == 4
    assert m.gamma_selector() == m.selector() == 0
    assert m.call('nl_pair_returned', epoch) == int(action == 'duplicate_enqueue')
    # No collector ran: completion is not a publication or recovery result.


def test_rejected_async_transport_runs_original_free_and_does_not_claim_consumption(source):
    cp, image = source
    m = GammaWorkerMachine(cp, image, reject_async=True)
    gamma = m.run_gamma()
    assert gamma['counts']['0x351780'] == gamma['counts']['0x8c6fce'] == 1
    assert len(gamma['messages']) == 2
    for row in gamma['messages']:
        assert not row['accepted_into_offline_queue'] and not row['consumer_executed']
        assert m.allocations[int(row['pointer'], 16)]['state'] == 'freed'
        assert dict(pointer=row['pointer'], result=0) in m.free_results
    # The original worker can return after the OS rejects its messages. This
    # test specifically does NOT treat native return as stage application.
    assert not m.gamma_report()['hardware_publication_verified']


def test_zero_ratio_input_reaches_original_diagnostic_before_completion(source):
    from tools.native_recipe.cp_workers_probe import SNAPSHOT
    cp, image = source
    m = GammaWorkerMachine(cp, image)
    m.write32(SNAPSHOT+0x3B8, 0)
    before = m.gamma_counts['0x8c6fce']
    m.enqueue(0)
    with pytest.raises(AssertionError, match='Native diagnostic'):
        m.receive(m.records[-1])
    assert m.gamma_counts['0x8c6fce'] == before
    assert m.read32(0x1A695D4) == 1
