"""AP-produced R2 contents through original CP queues and optional callbacks."""
import json
import pytest
from unicorn import UC_HOOK_CODE
from sd260_async_support import start,workers,collect
from sd260_native_queue_support import DispatchTrace,OTHER,inventory,producers
from sd260_proof_support import proven
from sd260_receipt_provider import Provider
from sd260_session import sha
from test_sd260_integrated import inputs,worker,session,CP
from test_native_cp_companions import POST
from tools.native_recipe.cp_publication_ack_probe import PRIMARY,TARGETS,ACK
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle

@pytest.fixture(scope='module')
def source(proven,inputs,worker):
    raw,zero=inputs
    output=worker(proven.expected(zero),raw)[CP].data
    proven.verify(output,raw)
    return output

@pytest.mark.parametrize('mode,case',[(0,'none'),(2,'stable'),(3,'stable'),(3,'loss'),(3,'every-loss')])
def test_post_and_receiver(proven,source,inputs,mode,case,record_property):
    j=start(proven,source,inputs[0],slot=4,parameter=21)
    m=j.machine
    workers(m)
    collect(j)
    expected=j.frames[-1][2]
    assert expected==compact_expansion_oracle(j.cp,j.grids[4])
    assert expected!=compact_expansion_oracle(j.cp,j.native) and m.parameters[-16:]==[21]*16
    t=DispatchTrace(j)
    p=Provider(m.u,proven,mode)
    results=[]
    def finish(u,pc,size,user):
        fn=t.entered[-1][2]
        if fn==OTHER:return
        assert fn==PRIMARY
        n,writes,reads=t.returned[-1]
        uploaded=n>sum(results)
        assert p.consume(0,expected,uploaded)==expected
        results.append(uploaded)
        if case=='every-loss' or (case=='loss' and len(results)==5):p.drop(0)
    hook=m.u.hook_add(UC_HOOK_CODE,finish,begin=0xB29134,end=0xB29134)
    m.u.ctl_flush_tb()
    try:
        producers(m,j.first_frame)
        nodes,free=inventory(m)
        m.run_task(POST)
        assert inventory(m)==([],nodes[::-1]+free)
        assert len(results)==10 and len(t.entered)==len(t.returned)==12
        assert len(m.sent)==len(m.taken)==16
        assert not m.read32(ACK+52) and not m.state()['source_lease']
        expected_at={'none':list(range(1,11)),'every-loss':list(range(1,11)),
            'loss':[1,2,6],'stable':[1] if mode==2 else [1,2]}[case]
        assert [i+1 for i,v in enumerate(results) if v]==expected_at
        assert p.written==sum(results)*1620
        j.verify_retained()
        record_property('receiver_post',json.dumps(dict(mode=mode,case=case,uses=10,
            upload_at=expected_at,queries=len(p.queries),completions=len(p.completions),
            readbacks=len(p.samples),write_bytes=p.written,service_bytes=p.cost,
            total=p.written+p.cost,source_sha256=sha(inputs[0]),ap_sha256=sha(source),
            payload_sha256=sha(expected),runtime_bound_in_emulator=True,
            hardware=False,device_enabled=False),sort_keys=True))
    finally:
        m.u.hook_del(hook)
        p.close()
        t.close()

