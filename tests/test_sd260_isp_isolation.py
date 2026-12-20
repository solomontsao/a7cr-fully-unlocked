"""Two modeled downstream banks observe one and the same CPU store stream.

One silently loses a previously sampled LUT, then misses one word in a
later transfer. Its active bytes can be identical even though its last
transition is old. All timing and identity labels are host inputs.
"""
from copy import deepcopy
import json

import pytest

from sd260_stream_support import streamed
from test_native_cp_publication_ack import Receiver
from test_sd260_integrated import session
from test_sd260_isp_observation import Sink, WINDOW
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack import BYTES
from tools.native_recipe.cp_publication_ack_probe import ACK, TARGETS
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace
from tools.native_recipe.isp_capture import FORMAT, compare


def logs(channel, epoch, payload):
    common = dict(format=FORMAT, source='peripheral_model', boot='twin', segment='A',
                  clock='synthetic')
    plan = dict(common, role='manifest', start=0, end=30, channels=[channel], resets=[],
                initial_generation=0, first_ticket=1, last_ticket=3,
                first_frame=1, last_frame=3, entries=[])
    for n in (1, 2, 3):
        plan['entries'].append(dict(boot='twin', channel=channel, epoch=epoch,
            generation=0, ticket=n, frame=n, consume=n*10-3, sequence=n,
            expected_hex=payload.hex()))
    cpu = dict(common, role='cpu', dropped_records=0, requests=[])
    samples = dict(common, role='samples', dropped_records=0, resets=[], samples=[])
    return plan, cpu, samples, deepcopy(samples)


@pytest.mark.parametrize('channel', range(4))
def test_same_issued_stores_do_not_attest_to_bank_state(streamed, channel, record_property):
    assert streamed.bundle.report['upload_policy']['cpu_receipt_reuse'] is False
    assert streamed.bundle.report['upload_policy']['hardware_ack_source'] is None
    r = Receiver((streamed.cp, streamed.bundle))
    target = TARGETS[channel]
    r.k.put(r.handle+0x184, target)
    trace = UploadTrace(r.u)
    a, b = Sink(r.u, target), Sink(r.u, target)
    plan, cpu, healthy, impaired = logs(channel, r.epoch, r.pattern)
    first = dict(plan, end=10, last_ticket=1, last_frame=1, entries=plan['entries'][:1])
    last_latch = [None, None]

    def send(n):
        trace.clear()
        r.transfer()
        assert len(r.observer.transfers) == n and not r.observer.pending
        event = r.observer.transfers[-1]
        assert event['ticket'] == n and event['target'] == target
        assert event['payload'] == SNAPSHOT_VA and not event['copies']
        assert event['status'] == event['lock_result'] == 0 and event['gate_clear_before_finish']
        assert event['locks'] == event['unlocks'] == 1
        assert r.receipt(channel) == (r.epoch, SNAPSHOT_VA, target)
        receipt = check_trace(trace, target=target, source=SNAPSHOT_VA, epoch=r.epoch,
                              ticket=n, payload=r.pattern)
        assert receipt['cpu_lut_words'] == 405 and not trace.reads
        assert not receipt['hardware_latch_confirmed'] and not r.k.read32(ACK+52)
        tick = (n-1)*10
        ident = dict(boot='twin', channel=TARGETS.index(event['target']),
                     epoch=receipt['epoch'], ticket=event['ticket'], generation=0, frame=n)
        cpu['requests'].append(dict(ident, issued=tick+1, closed=tick+4, consume=tick+7,
            completed_ticket=receipt['ticket'], status=event['status'],
            expected_hex=bytes(r.u.mem_read(SNAPSHOT_VA, 1620)).hex()))
        for index, (sink, observations) in enumerate(((a, healthy), (b, impaired))):
            before = sink.sequence
            sink.advance()
            if sink.sequence != before:
                last_latch[index] = tick+6
            assert sink.active == r.pattern
            observations['samples'].append(dict(ident, latched=last_latch[index],
                sampled=tick+7, sequence=sink.sequence, active_hex=sink.active.hex()))

    try:
        send(1)
        assert healthy == impaired and a.sequence == b.sequence == 1
        report = compare(first, cpu, healthy)
        assert report['consistent'] and not report['cpu_receipt_reuse']
        before = bytes(r.u.mem_read(ACK, BYTES))
        b.active = None
        assert a.active == r.pattern and b.active is None
        assert bytes(r.u.mem_read(ACK, BYTES)) == before and r.observer.payload(target) == r.pattern
        assert compare(first, cpu, impaired) == report
        # The second real CPU transfer refreshes both, even on the same epoch.
        send(2)
        assert healthy == impaired and a.sequence == b.sequence == 2
        # Lose the final word at B only. Its old bank still holds the same
        # bytes. Neither a CPU receipt nor byte equality implies a fresh latch.
        b.drop = WINDOW[-1]
        send(3)
        assert tuple(a.staging) == WINDOW and tuple(b.staging) == WINDOW[:-1]
        assert a.sequence == 3 and b.sequence == 2 and last_latch == [26, 16]
        assert a.active == b.active == r.pattern
        accepted = compare(plan, cpu, healthy)
        assert accepted['consistent'] and accepted['bytes_compared'] == 4860
        assert not accepted['hardware_acceptance'] and not accepted['cpu_receipt_reuse']
        with pytest.raises(ValueError, match='late latch'):
            compare(plan, cpu, impaired)
        # Even a mislabeled current timestamp must not hide a stale sequence.
        retimed = deepcopy(impaired)
        retimed['samples'][-1]['latched'] = 26
        with pytest.raises(ValueError, match='sequence mismatch'):
            compare(plan, cpu, retimed)
        record_property('isp_isolation', json.dumps(dict(
            channel=channel, shared_transfers=3, cpu_receipts=3, lut_words=1215,
            sampled_before_loss=True, identical_prior_capture=True,
            refreshed_on_next_transfer=True, same_final_bytes=True,
            transitions=[a.sequence, b.sequence], rejected_controls=2, missing_words=1,
            independent_hardware_observation=False, physical_reset_verified=False,
            software_banks=2, **accepted,
        ), sort_keys=True))
    finally:
        a.close()
        b.close()
        trace.close()
