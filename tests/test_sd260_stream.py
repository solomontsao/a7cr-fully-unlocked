"""Fixed-copy candidate with no transfer reuse or peripheral authority."""
import json
from dataclasses import replace

import pytest

from sd260_stream_support import CopyMeter, streamed
from test_sd260_integrated import session
from test_native_cp_publication_ack import Receiver
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack import STATE as ACK
from tools.native_recipe.cp_publication_ack_probe import CHUNKS, TARGETS
from tools.native_recipe.cp_r2_stream import specialise


def test_four_channels_byte_and_instruction_comparison(session, streamed, record_property):
    totals = []
    reference = []
    for fast, fixture in enumerate((session, streamed)):
        r = Receiver((fixture.cp, fixture.bundle))
        meter = CopyMeter(r.u)
        counts = []
        try:
            for serial, target in enumerate(TARGETS*2,1):
                r.k.put(r.handle+0x184,target)
                for offset,n in CHUNKS:
                    r.u.mem_write(target+offset, bytes(n))
                meter.clear()
                r.transfer()
                count, writes, groups = meter.finish(r.observer, r.epoch,r.pattern,target,
                                                      SNAPSHOT_VA,serial,fast=fast)
                assert r.receipt(TARGETS.index(target))==(r.epoch,SNAPSHOT_VA,target)
                counts.append(count)
                if not fast:
                    reference.append((writes,groups))
                else:
                    assert reference[serial-1]==(writes,groups)
        finally:
            meter.close()
        assert len(set(counts))==1
        totals.append(counts[0])
    assert 0 < totals[1] < totals[0]
    record_property('copy_counts', json.dumps(dict(visits_per_copy=totals, transfers_per_implementation=8,
        groups=len(reference[0][1]), lut_words=405, hardware_timing=False,
        hardware_latch_confirmed=False, sequence_equal=True),sort_keys=True))


@pytest.mark.parametrize('mode,status,after',[
    ('reject_lock',-25,False),('peer_failure',-41,False),('reject_unlock',-25,True),
])
def test_stream_sync_errors(streamed,mode,status,after):
    r=Receiver((streamed.cp,streamed.bundle))
    meter=CopyMeter(r.u)
    try:
        r.observer.mode=mode
        r.transfer()
        row=r.observer.transfers[-1]
        assert row['status']==status&0xFFFFFFFF and row['ticket']==1
        assert row['unlocks']==int(after) and not row['copies']
        assert not r.receipt()[0] and not r.k.read32(ACK+52)
        assert not r.k.read32(r.target+0xAD40)
        assert len(meter.source)==len(meter.dest)==405*int(after)
        if after:
            assert meter.spans==[261] and r.k.read32(0x1A8EF84)
        else:
            assert not meter.spans and not meter.running
            r.observer.mode='success'
            meter.clear()
            r.transfer()
            meter.finish(r.observer,r.epoch,r.pattern,r.target,SNAPSHOT_VA,2,fast=True)
            r.assert_credited()
    finally:
        meter.close()


@pytest.mark.parametrize('piece', range(8))
@pytest.mark.parametrize('tail', (False,True))
def test_abort_during_store_and_retry(streamed,piece,tail):
    from unicorn import UC_HOOK_MEM_WRITE
    from test_sd260_receipt import PEER_ABORT
    r=Receiver((streamed.cp,streamed.bundle))
    meter=CopyMeter(r.u)
    off,n=CHUNKS[piece]
    at=r.target+off+(n-4 if tail else 0)
    hits=[]
    def abort(u,kind,address,size,value,_):
        hits.append((address,size,r.k.read32(ACK+52),r.k.read32(r.target+0xAD40)))
        r.k.put(PEER_ABORT,1)
    hook=r.u.hook_add(UC_HOOK_MEM_WRITE,abort,begin=at,end=at+3)
    try:
        r.transfer()
        r.u.hook_del(hook)
        assert hits==[(at,4,1,1)]
        row=r.observer.transfers[-1]
        assert row['status']==0 and row['gate_clear_before_finish'] and not row['copies']
        assert meter.spans==[261] and len(meter.dest)==405
        assert not r.k.read32(r.target+0xAD40)
        assert not r.receipt()[0] and not r.k.read32(ACK+52)
        r.k.put(PEER_ABORT,0)
        meter.clear()
        r.transfer()
        meter.finish(r.observer,r.epoch,r.pattern,r.target,SNAPSHOT_VA,2,fast=True)
        r.assert_credited()
    finally:
        meter.close()


def test_unmanaged_colour_call_stays_on_original_copy(streamed):
    from tools.native_recipe.cp_publication_ack import BYTES
    r=Receiver((streamed.cp,streamed.bundle),legacy=True)
    for number in (1,2):
        r.transfer()
        assert not r.observer.assert_success(r.pattern,r.target)['ticket']
        assert len(r.observer.transfers)==number and r.u.mem_read(ACK,BYTES)==bytes(BYTES)


def test_withdrawn_before_copy(streamed):
    from tools.native_recipe.cp_publication_ack import LOCK_RETURN
    r=Receiver((streamed.cp,streamed.bundle))
    assert r.pause_at(LOCK_RETURN)==1
    r.k.put(ACK+52,0)
    r.resume()
    assert r.observer.assert_success(r.pattern,r.target)['ticket']==1
    assert not r.receipt()[0]
    r.transfer()
    assert r.observer.transfers[-1]['ticket']==2
    assert not r.observer.transfers[-1]['copies']
    r.assert_credited()


@pytest.mark.parametrize('field,value', [
    ('hardware_ack_source','cpu'), ('hardware_timing_validated',True),
    ('autonomous_reset_detection',True), ('cpu_receipt_reuse',True),
    ('refresh','per_epoch')])
def test_baseline_policy_is_pinned(session,field,value):
    b=session.bundle
    policy=dict(b.report['upload_policy'])
    policy[field]=value
    with pytest.raises(ValueError):
        specialise(session.cp,replace(b,report=dict(b.report,upload_policy=policy)))


def test_forced_refresh_silent_loss_and_incomplete_store(streamed,record_property):
    from test_sd260_isp_observation import Sink
    r=Receiver((streamed.cp,streamed.bundle))
    meter=CopyMeter(r.u)
    sinks=[Sink(r.u,t) for t in TARGETS]
    lost=0
    def send(t,serial):
        channel=TARGETS.index(t)
        r.k.put(r.handle+0x184,t)
        meter.clear()
        r.transfer()
        meter.finish(r.observer,r.epoch,r.pattern,t,SNAPSHOT_VA,serial,fast=True)
        assert r.receipt(channel)==(r.epoch,SNAPSHOT_VA,t)
        sink=sinks[channel]
        sink.advance()
        return sink.active
    try:
        for trial in range(6):
            for channel,t in enumerate(TARGETS):
                assert send(t,trial*17+channel+1)==r.pattern
            for n in range(13):
                sinks[-1].active=None
                assert r.receipt(3)==(r.epoch,SNAPSHOT_VA,TARGETS[-1])
                assert send(TARGETS[-1],trial*17+n+5)==r.pattern
                lost+=1
        assert lost==78
        for i,(off,n) in enumerate(CHUNKS):
            sink=sinks[0]
            sink.active=None
            sink.drop=off+n-4
            seq=sink.sequence
            assert send(r.target,103+2*i) is None and sink.sequence==seq
            sink.drop=None
            assert send(r.target,104+2*i)==r.pattern and sink.sequence==seq+1
        record_property('sink_loss',json.dumps(dict(
            repeats=lost,refreshed=lost,stale_cpu_receipts=lost,
            cpu_success_with_incomplete_sink=8,next_full_recovery=8,
            inputs='synthetic_pattern',hardware=False),sort_keys=True))
    finally:
        for sink in sinks:
            sink.close()
        meter.close()
