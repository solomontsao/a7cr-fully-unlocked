"""Hold the entire real CP snapshot pool across R2 colour transactions.

Uses the route fixture's isolated worker transports. Deliberate pressure,
not an assertion that a camera naturally schedules 56 concurrent consumers.
"""
import gc
import json

from sd260_continuity_ipc import start
from sd260_continuity_start import inputs, baseline, make_case
from sd260_route1_support import parent, workers, alternate, collect, PUB, busy
from sd260_route1_oracle import retain
from test_sd260_continuity_joint import build_once, session
from tools.native_recipe.cp_commit_collector_probe import run_collector


def release(j):
    frame, epoch, *_ = j.frames.pop(0)
    j.pool.call(0x47400C, frame)
    assert j.pool.call('nf_frame_epoch', frame+0x2E7C) == 0
    j.verify_retained()
    return epoch


def test_no_slot_replay(build_once, baseline, inputs, record_property):
    s, bundle = build_once
    ap, origin = make_case(s, baseline, inputs, bundle, 'activate', sdk=True)
    j, link = start(s, ap, route=1, parameter=21)
    m = j.machine
    rows = []
    try:
        for epoch in range(1, 69):
            slot = (epoch+3)%6
            ready = j.pool.call('nf_snapshot_available')
            assert ready == int(epoch <= 56)
            assert m.read32(PUB+52) == epoch - 1
            _, jobs = parent(j, slot=slot, parameter=21)
            assert len(jobs) == 2
            assert workers(j, jobs, reverse=not epoch%2) == [1,1,0,1,1]
            assert m.parameters[-16:] == [21]*16
            assert not alternate(j)
            result = collect(j)
            details = {}
            if not ready:
                assert result['actual_apply_return_bits'] == 0
                assert result['publication_words'][13] == epoch-1
                assert m.state()['source_lease'] == m.state()['epoch'] == epoch
                assert not any(result['original_calls'].get(k) for k in ('0x74c830','0xadb18c'))
                j.verify_retained()
                frame = j.frames[0][0]
                j.pool.call(0x473F68, frame)
                j.pool.call(0x47400C, frame)
                assert not j.pool.call('nf_snapshot_available')
                j.verify_retained()
                released = release(j)
                assert released == epoch-56 and j.pool.call('nf_snapshot_available') == 1
                # Try the bare collector first. Route 1 may need the next
                # alternate service turn as well as the ordinary input flags.
                probe = run_collector(m)
                assert probe['original_collector_returned'] and not probe['error'], probe['error']
                assert probe['actual_apply_return_bits'] == 0
                assert probe['publication_words'][13] == epoch-1
                assert probe['original_calls'] == {'0x4dce08':1}
                assert probe['outer_selectors'] == result['outer_selectors']
                assert m.state()['source_lease'] == epoch
                j.verify_retained()
                assert not alternate(j)
                result = collect(j)
                assert all(result['original_calls'][k]==1 for k in ('0x74c830','0xadb18c'))
                details = dict(first_bits=0, prior_visible=epoch-1, lease=epoch,
                               pinned_release=False, released=released,
                               probe_bits=probe['actual_apply_return_bits'],
                               scheduled=True, both_apply_calls=True,
                               selectors_before=probe['outer_selectors'],
                               selectors_after=result['outer_selectors'])
            assert result['actual_apply_return_bits'] == 3
            assert result['publication_words'][13] == m.read32(PUB+52) == epoch
            assert result['outer_selectors'] == [epoch%2]*2
            assert not (m.state()['epoch'] or m.state()['source_lease'] or any(busy(m)))
            info = retain(j,slot,epoch)
            rows.append(dict(epoch=epoch, slot=slot+1, held=len(j.frames), bits=3,
                             expanded=info['sha256'], **details))
        drained = [release(j) for _ in range(len(j.frames))]
        assert drained == list(range(13,69))
        assert not j.frames and not j.pool.ready()
        record_property('continuity_pool', json.dumps(dict(
            route=1, parameter=21, revision=2, capacity=56, cp=origin['cp_sha256'],
            raw=origin['input_sha256'], rows=rows, drained=drained, camera_io=False,
            host_pressure=True, platform_completion=False), sort_keys=True))
    finally:
        del j, m
        gc.collect()
