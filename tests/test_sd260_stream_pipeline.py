"""Same AP inputs and CPU write oracle on two distinct R2 copy implementations."""
import gc
import json
import struct
from types import SimpleNamespace

import pytest

from sd260_session import sha, window
from sd260_native_queue_support import (
    prepare, producers, inventory, CAPACITY, DispatchTrace, OTHER, HEAD, descriptor,
)
from sd260_stream_support import CopyMeter, streamed
from test_sd260_integrated import session, inputs, worker, CP
from test_native_cp_companions import POST
from tools.native_recipe.cp_joint_frames_probe import DST
from tools.native_recipe.cp_publication_ack_probe import (
    ACK, CHUNKS, HANDLE, PRIMARY, TARGETS, TransferObserver, configure,
    direct_calls, queue_callbacks, _dispatch,
)
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_upload_receipt_probe import check_trace
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.sd_lut.native_bin import NativeBIN


@pytest.fixture(scope='module')
def products(session, streamed, worker, inputs):
    raw, zero = inputs
    result = []
    for s in (session, streamed):
        actual = worker(s.expected(zero), raw)[CP].data
        s.verify(actual, raw)
        result.append(actual)
    assert window(result[0]) == window(result[1]) and result[0] != result[1]
    return result


def check_batch(meter, observer, m, expected, snapshot, targets, fast):
    total = len(targets)
    assert not meter.running and not meter.failed and not observer.pending
    assert not meter.trace.reads and len(observer.transfers)==total
    assert not m.read32(ACK+52)
    assert meter.spans == [261 if fast else 563]*total
    assert meter.source == [(snapshot+i,4) for i in range(0,1620,4)]*total
    assert meter.dest == [(t+off+i,4) for t in targets for off,n in CHUNKS for i in range(0,n,4)]
    groups = [width for _,n in CHUNKS
              for width in [4]*(n//16)+([(n%16)//4] if n%16 else [])]
    assert meter.groups == groups*total
    writes = meter.trace.writes
    n, rem = divmod(len(writes),total)
    assert not rem
    for i,(t,e) in enumerate(zip(targets, observer.transfers, strict=True)):
        assert e['ticket']==i+1 and e['target']==t and e['payload']==snapshot
        assert e['status']==e['lock_result']==0 and e['gate_clear_before_finish']
        assert e['locks']==e['unlocks']==1 and len(e['copies'])==(0 if fast else 8)
        assert observer.payload(t)==expected and m.read32(ACK+12*TARGETS.index(t))==1
        item = check_trace(SimpleNamespace(writes=writes[i*n:(i+1)*n],reads=[]),
                           target=t, source=snapshot, epoch=1, ticket=i+1, payload=expected)
        assert item['cpu_lut_words']==405 and not item['hardware_latch_confirmed']
    return writes, meter.groups, meter.source, expected


def run(s, actual, raw, slot, parameter, native, fast):
    if native:
        j, post, snapshot = prepare(s, actual, raw, slot=slot, parameter=parameter)
        m, frame = j.machine, j.first_frame
        expected = j.frames[-1][2]
        assert inventory(m)[0]==[]
        dispatch = DispatchTrace(j)
        producers(m, frame)
        nodes, free = inventory(m)
        assert len(nodes)==12 and len(nodes)+len(free)==CAPACITY
        planned = [(node+8,frame,PRIMARY if arg is not None else OTHER,arg or 0)
                   for node,arg in zip(nodes,(6,None,6,None,6,6,4,1,6,6,0,0),strict=True)]
        assert [descriptor(m,node) for node in nodes]==planned
    else:
        j = s.start(actual, raw)
        j.pool.call(0xADB6A2)
        m = j.machine
        row = scheduled_slot(s.cp,s.bundle,slot,sd_bin=raw,ap_window=window(actual),
                             parameter=parameter,colour_first=bool(slot%2),joint=j)
        assert row['active'] and row['native_matrix_parameters']==[parameter]*16
        assert row['input_revision']==2 and row['apply_mask']==3
        frame = j.first_frame
        epoch = j.pool.call('nf_frame_epoch', frame+DST)
        expected = j.pool.payload(frame)
        assert epoch==row['published_epoch']==1 and sha(expected)==row['frame_sha256']
        j.frames.append((frame, epoch, expected, m.read32(frame+0x33F4)))
        j.verify_retained()
        _,_,_,snapshot = configure(j)
    observer = dispatch.observer if native else TransferObserver(m.kernel,s.bundle.images['ack'])
    meter = CopyMeter(m.u)
    try:
        if native:
            receive_scheduler(m,post,POST)
            assert m.delivered and not m.incoming
            assert inventory(m)==([],nodes[::-1]+free)
            assert dispatch.issued==12 and not dispatch.rejected
            assert dispatch.posts==[struct.unpack('<7I',post[1])[4]]==[0]
            assert dispatch.walks==[0x4DD84B]
            assert dispatch.entered==planned
            assert dispatch.loaded==[d+off for d,*_ in planned for off in (0,4,20,24,8)]
            assert dispatch.reset==[(HEAD,12,12)]
            assert dispatch.released==[(node,len(free)+i) for i,node in enumerate(nodes)]
            assert not m.state()['source_lease']
            n = 0
            for (_,_,fn,_),(count,writes,reads) in zip(planned,dispatch.returned,strict=True):
                n += int(fn==PRIMARY)
                assert count==n and not reads and bool(writes)==(fn==PRIMARY)
            targets = [TARGETS[0]]*10
        else:
            for target in TARGETS:
                m.write32(HANDLE+0x184,target)
                m.kernel.call(PRIMARY,frame,6)
            callbacks = queue_callbacks(j,frame)
            assert len(callbacks)==10
            _dispatch(j,callbacks)
            direct_calls(j,frame)
            targets = [*TARGETS]+[TARGETS[-1]]*13
        result = check_batch(meter,observer,m,expected,snapshot,targets,fast)
    finally:
        meter.close()
        if native:
            dispatch.close()
    j.verify_retained()
    return result


@pytest.mark.parametrize('slot,parameter,native', [(4,21,True),(4,0,True)]+
                         [(i,21,False) for i in (4,0,1,2,3,5)])
def test_copy_pipeline(session,streamed,inputs,products,slot,parameter,native,record_property):
    raw = inputs[0]
    code = NativeBIN.parse(raw).legacy.short_codes[slot]
    assert (code=='NC')==(slot==4)
    results = []
    for fast,s in enumerate((session,streamed)):
        results.append(run(s,products[fast],raw,slot,parameter,native,fast))
        gc.collect()
    assert results[0]==results[1]
    writes, groups, source, payload = results[0]
    count = 10 if native else 17
    record_property('stream_pipeline',json.dumps(dict(
        slot=slot+1,code=code,parameter=parameter,post_task=native,
        bin_sha256=sha(raw),ap_sha256=[sha(d) for d in products],frame_sha256=sha(payload),
        equal_issued_writes_sha256=sha(json.dumps(writes,separators=(',',':')).encode()),
        transfers_each=count,copy_instruction_visits=[count*563,count*261],
        words_each=sum(groups),groups_each=len(groups),cpu_receipts_each=count,
        cpu_reuse=False,hardware_ack=False,camera_io=False),sort_keys=True))
