"""One interrupted AP run, recovery, six CP entries and a POST batch.

AP, CP and CPU transfers execute on the same in-memory product. The cut,
host admission, events, clock, peer cores and downstream sink are models.
The sink never supplies or changes data used by the CPU.
"""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from sd260_boot_support import ap_factory, baseline
from sd260_native_queue_support import prepare, producers, inventory, DispatchTrace, OTHER
from sd260_session import sha
from sd260_stream_support import streamed
from test_sd260_boot_recovery import changed
from test_sd260_integrated import session, inputs, CP
from test_sd260_isp_observation import Sink
from test_sd260_restart import interrupted_commit
from test_sd_native_transaction import durable
from test_native_cp_companions import POST
from test_native_cp_hot_init import CALLS, START
from tools.native_recipe.boot_snapshot import BootSnapshotGate
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
from tools.native_recipe.cp_publication_ack import BYTES
from tools.native_recipe.cp_publication_ack_probe import ACK, PRIMARY, TARGETS
from tools.native_recipe.cp_upload_receipt_probe import check_trace
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.isp_capture import FORMAT, compare
from tools.sd_lut.native_bin import NativeBIN


def logs(expected):
    # Freeze an independent plan BEFORE running the software under test.
    # Synthetic ticks, generation and frame labels belong to the harness.
    shared=dict(boot='recovery',segment='nc',clock='model',source='peripheral_model',
                format=FORMAT)
    entries=[]
    for i in range(10):
        entries.append(dict(boot=shared['boot'],generation=int(i>=5),frame=1,channel=0,
                            ticket=i+1,epoch=1,expected_hex=expected.hex(),
                            sequence=i+1,consume=10*i+7))
    return (dict(shared,role='manifest',entries=entries,channels=[0],start=0,end=100,
                 first_frame=1,last_frame=1,first_ticket=1,last_ticket=10,
                 initial_generation=0,resets=[50]),
            dict(shared,role='cpu',dropped_records=0,requests=[]),
            dict(shared,role='samples',dropped_records=0,resets=[],samples=[]))


def test_recover_before_colour_and_sample_at_post_return(
        ap_factory,baseline,streamed,inputs,changed,record_property):
    from types import SimpleNamespace
    from unicorn import UC_HOOK_CODE

    raw = inputs[0]
    expected = compact_expansion_oracle(streamed.cp,NativeBIN.parse(raw).legacy.tables[4][0])
    manifest,cpu,samples = logs(expected)
    source = dict(baseline)
    source[CP] = replace(source[CP],data=streamed.expected(raw))
    reference = durable(source)
    pending = interrupted_commit(ap_factory,source,changed,False)
    assert pending[CP].data!=reference[CP]
    machine = ap_factory(pending,raw)
    gate = BootSnapshotGate(machine,raw,reference)
    owner = gate.claim()
    assert owner is not None and not gate.ready(owner)
    assert gate.run_worker(owner) and gate.ready(owner)
    snapshot = gate.select_once(owner)
    assert snapshot.files==reference and gate.select_once(owner) is None
    assert machine.worker_runs==1 and snapshot.source_bin==raw
    # prepare_comparator already executes these five prologues plus the
    # registration caller. Observe the original calls once, never replay
    # a second initialization on the same machine.
    steps=(0x4B6E10,*CALLS[0])
    visits=[]
    watches=[]
    def observe(m):
        assert m.read32(START)==0
        def entry(u,pc,size,_):
            visits.append((pc,m.read32(START)))
            assert not any(u.mem_read(ACK,BYTES))
        for site in steps:
            watches.append(m.u.hook_add(UC_HOOK_CODE,entry,begin=site,end=site))
        m.u.ctl_flush_tb()

    j,post,src = prepare(streamed,snapshot.files[CP],snapshot.source_bin,
                         slot=4,parameter=21,before_initialize=observe)
    m,frame = j.machine,j.first_frame
    for handle in watches:
        m.u.hook_del(handle)
    assert visits==list(zip(steps,range(6),strict=True)), visits
    assert m.read32(START)==6 and j.frames[-1][2]==expected
    trace=DispatchTrace(j)
    sink=Sink(m.u,TARGETS[0])

    def sample(u,addr,size,_):
        assert len(trace.returned)==len(trace.entered)
        count,writes,reads=trace.returned[-1]
        _,f,kind,_=trace.entered[-1]
        assert f==frame
        if kind==OTHER:
            assert sink.pending is None and not writes and not reads
            return
        assert kind==PRIMARY
        i=len(cpu['requests'])
        assert len(trace.observer.transfers)==count==i+1
        e=trace.observer.transfers[i]
        assert not e['copies'] and e['gate_clear_before_finish']
        assert e['locks']==e['unlocks']==1 and e['payload']==src
        # ACK+48 is only the issued serial. Require the complete private
        # receipt, closed gate, cleared pending field and verified CPU trace.
        assert m.read32(ACK+48)==e['ticket'] and e['status']==0
        assert [m.read32(ACK+offset) for offset in (0,4,8,52)]==[1,src,TARGETS[0],0]
        seen=SimpleNamespace(writes=writes,reads=reads)
        request=check_trace(seen,target=e['target'],source=src,epoch=m.read32(ACK),
                            ticket=e['ticket'],payload=expected)
        assert not seen.reads and request['cpu_lut_words']==405
        tick=i*10
        ident=dict(boot='recovery',generation=len(samples['resets']),frame=1,
                   channel=TARGETS.index(e['target']),ticket=e['ticket'],epoch=m.read32(ACK))
        cpu['requests'].append(dict(ident,issued=tick+1,closed=tick+4,consume=tick+7,
            expected_hex=bytes(u.mem_read(src,1620)).hex(),status=e['status'],
            completed_ticket=request['ticket']))
        # The model consumes a pending LUT only at a distinct clock edge.
        assert sink.pending is not None
        if i==5:
            assert sink.active is None
        sink.advance()
        samples['samples'].append(dict(ident,sequence=sink.sequence,latched=tick+6,
            sampled=tick+7,active_hex=sink.active.hex()))
        if i==4:
            sink.active=None
            samples['resets'].append(50)

    hook=m.u.hook_add(UC_HOOK_CODE,sample,begin=0xB29134,end=0xB29134)
    m.u.ctl_flush_tb()
    try:
        _,pool=inventory(m)
        producers(m,frame)
        nodes,free=inventory(m)
        assert len(nodes)==12 and nodes+free==pool
        receive_scheduler(m,post,POST)
        assert inventory(m)==([],nodes[::-1]+free)
        assert len(trace.entered)==len(trace.returned)==12
        assert len(trace.observer.transfers)==sink.sequence==10
        assert not trace.observer.pending and not m.read32(ACK+52)
        assert m.state()['source_lease']==0 and m.read32(START)==6
        j.verify_retained()
        report=compare(manifest,cpu,samples)
        assert report['consistent'] and report['bytes_compared']==16200
        assert not report['hardware_latch_confirmed']
        broken=deepcopy(samples)
        broken['samples'][5]['generation']=0
        with pytest.raises(ValueError,match='generation'):
            compare(manifest,cpu,broken)
        broken=deepcopy(samples)
        broken['samples'][5]['active_hex']='00'*1620
        with pytest.raises(ValueError,match='active LUT'):
            compare(manifest,cpu,broken)
        record_property('recovery_post',json.dumps(dict(
            input_sha256=sha(raw),selected_sha256=sha(snapshot.files[CP]),frame_sha256=sha(expected),
            targets=len(reference),post_nodes=12,cold_entry_slices=6,admissions=1,host_gate=True,
            parameter=21,slot=5,negative_controls=2,modeled_reset=True,**report),sort_keys=True))
    finally:
        m.u.hook_del(hook)
        sink.close()
        trace.close()
