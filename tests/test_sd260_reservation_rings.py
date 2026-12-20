"""Native message rings plus a software-only immutable-bank experiment."""
import json
from types import SimpleNamespace

import pytest

from sd260_async_support import start, workers, collect
from sd260_native_queue_support import DispatchTrace, OTHER, producers, inventory
from sd260_reservation_support import ActiveBanks, reservation
from sd260_session import sha
from test_sd260_integrated import inputs,worker,session
from test_sd260_reservation_pipeline import actual, validate
from test_native_cp_companions import POST
from tools.native_recipe.cp_publication_ack_probe import PRIMARY, TARGETS, ACK


@pytest.mark.parametrize('mode',['stable','lost','reset','disconnected'])
def test_post_with_original_rings(reservation,inputs,actual,mode,record_property):
    j=start(reservation,actual,inputs[0],slot=4,parameter=21)
    post_case(j,reservation,inputs,actual,mode,record_property)


def post_case(j,reservation,inputs,actual,mode,record_property):
    from unicorn import UC_HOOK_CODE
    m=j.machine
    workers(m)
    src=collect(j)
    expected=j.frames[-1][2]
    trace=DispatchTrace(j)
    sink=ActiveBanks(m.u,reservation,attached=mode!='disconnected')
    uses=[]
    def finish(u,pc,size,_):
        assert len(trace.entered)==len(trace.returned)
        count,writes,reads=trace.returned[-1]
        fn=trace.entered[-1][2]
        if fn==OTHER:
            assert not writes and not reads and not sink.pending
            return
        assert fn==PRIMARY
        full=(not uses or mode=='disconnected' or (len(uses)==5 and mode in ('lost','reset')))
        assert count==sum(uses)+int(full)
        validate(m,trace.observer,SimpleNamespace(writes=writes,reads=reads),sink,
                 TARGETS[0],src,expected,sum(uses),full,mode!='disconnected')
        uses.append(full)
        if len(uses)==5:
            if mode=='lost':
                sink.clear_bank(0)
            if mode=='reset':
                sink.reset_all()

    hook=m.u.hook_add(UC_HOOK_CODE,finish,begin=0xB29134,end=0xB29134)
    m.u.ctl_flush_tb()
    try:
        _,pool=inventory(m)
        producers(m,j.first_frame)
        nodes,free=inventory(m)
        assert len(nodes)==12 and nodes+free==pool
        m.run_task(POST)
        assert len(m.sent)==len(m.taken)==16 and m.sent!=m.taken
        assert len({h for h,_ in m.sent})==12
        for h in {h for h,_ in m.sent}:
            assert [x for x in m.sent if x[0]==h]==[x for x in m.taken if x[0]==h]
        assert inventory(m)==([],nodes[::-1]+free)
        assert len(trace.entered)==len(trace.returned)==len(trace.released)==12
        assert len(uses)==len(trace.observer.consumers)==10
        assert sink.loads==sum(uses)==len(trace.observer.transfers)
        assert sink.writes==405*sum(uses) and len(sink.frozen)==10-sum(uses)
        assert not m.state()['source_lease'] and not m.read32(ACK+52)
        j.verify_retained()
        record_property('reservation_rings',json.dumps(dict(
            case=mode,slot=5,parameter=21,source_sha256=sha(inputs[0]),
            ap_output_sha256=sha(actual),payload_sha256=sha(expected),callbacks=12,
            messages=len(m.taken),receivers=len(uses),transfers=sum(uses),
            upload_at=[i+1 for i,send in enumerate(uses) if send],
            bytes_written=4*sink.writes,bytes_readback=sink.readback_bytes,
            held=len(sink.frozen),protocol_bytes=52*len(sink.records),
            physical_bandwidth=False,hardware_ack=False,camera_io=False),sort_keys=True))
    finally:
        m.u.hook_del(hook)
        sink.close()
        trace.close()
