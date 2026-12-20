"""Replay identical six-slot calls with a disconnected and a modeled sink."""
import gc
import json
from types import SimpleNamespace
import pytest

from sd260_session import sha,window
from sd260_reservation_support import ActiveBanks, BOX, REQUEST, RESPONSE, reservation
from sd260_native_queue_support import prepare, producers, inventory, DispatchTrace, OTHER
from test_sd260_integrated import inputs,worker,CP,session
from test_native_cp_companions import POST
from tools.native_recipe.cp_joint_frames_probe import DST
from tools.native_recipe.cp_sd260_activation_probe import scheduled_slot
from tools.native_recipe.cp_publication_ack_probe import (
    TARGETS,ACK,PRIMARY,HANDLE,NX,NP,DIRECT,PREPARE,CONDITIONAL,
    TransferObserver,configure,queue_callbacks,_dispatch)
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.cp_upload_receipt_probe import UploadTrace,check_trace
from tools.sd_lut.native_bin import NativeBIN


@pytest.fixture(scope='module')
def actual(reservation,inputs,worker):
    raw,zero=inputs
    data=worker(reservation.expected(zero),raw)[CP].data
    reservation.verify(data,raw)
    return data


def validate(m,observer,trace,sink,target,src,expected,old_count,full,attached):
    ch=TARGETS.index(target)
    assert not trace.reads and not m.read32(ACK+52) and not observer.pending
    assert not m.read32(target+0xAD40)
    assert len(observer.transfers)==old_count+int(full)
    assert [m.read32(ACK+12*ch+v) for v in (0,4,8)]==[1,src,target]
    if full:
        e=observer.transfers[-1]
        assert e['locks']==e['unlocks']==1 and e['ticket']==old_count+1
        assert e['lock_result']==e['status']==0 and e['gate_clear_before_finish']
        assert e['target']==target and e['payload']==src and not e['copies']
        result=check_trace(trace,target=target,source=src,epoch=1,
                           ticket=old_count+1,payload=expected)
        assert result['cpu_lut_words']==405 and not result['hardware_latch_confirmed']
        assert sink.copied[-1]==(ch,expected)
    else:
        assert trace.writes==[(target+0xAD40,4,0)]
    assert sink.consume(ch,uploaded=full,expected=expected)==(expected if attached else None)


def direct(m,pc,frame):
    u,a,k=m.u,m.a,m.kernel
    u.mem_write(frame+0x14F7,bytes(1))
    u.mem_write(frame+0x1089,bytes([1,1,1]))
    u.reg_write(a.UC_ARM_REG_R0,frame)
    u.reg_write(a.UC_ARM_REG_R1,6)
    u.reg_write(a.UC_ARM_REG_SP,k.stack)
    u.emu_start(pc|1,pc+4,count=2000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==pc+4 and u.reg_read(a.UC_ARM_REG_SP)==k.stack
    assert not k.read32(NX+12) and not k.read32(NX+24) and not k.read32(NP+8)
    assert u.mem_read(frame+0x14F7,1)==bytes(1)


def trial(j,sink,observer,expected,src,case,slot):
    m,frame=j.machine,j.first_frame
    attached=case!='disconnected'
    m.write32(BOX,int(attached))
    sink.reset_all()
    assert not sink.active
    before=(sink.loads,sink.writes,len(sink.records),len(sink.frozen),len(sink.accepted))
    previous=len(observer.consumers)
    reads=sink.readback_bytes
    trace=UploadTrace(m.u)
    actions=[]
    try:
        def invoke(index,ch,run):
            lose=index>=4 and (case=='every_loss' or (case=='once' and index==4+slot*2))
            if lose:
                assert ch in sink.active
                sink.clear_bank(ch)
            full=index<4 or not attached or lose
            trace.clear()
            old=len(observer.transfers)
            run()
            assert len(observer.consumers)==previous+index+1
            validate(m,observer,trace,sink,TARGETS[ch],src,expected,old,full,attached)
            actions.append('write' if full else 'hold')
        for i,t in enumerate(TARGETS):
            m.write32(HANDLE+0x184,t)
            invoke(i,i,lambda:m.kernel.call(PRIMARY,frame,6))
        callbacks=queue_callbacks(j,frame)
        assert len(callbacks)==10
        for i,row in enumerate(callbacks,4):
            invoke(i,3,lambda:_dispatch(j,[row]))
        for i,pc in enumerate(DIRECT,14):
            invoke(i,3,lambda:direct(m,pc,frame))
        for pc in (*PREPARE,*CONDITIONAL):
            trace.clear()
            direct(m,pc,frame)
            assert not trace.writes and not trace.reads and not sink.pending
        assert len(observer.consumers)==previous+17 and len(actions)==17
        now=(sink.loads,sink.writes,len(sink.records),len(sink.frozen),len(sink.accepted))
        full,words,n,holds,consumed=[e-s for e,s in zip(now,before,strict=True)]
        assert full=={'disconnected':17,'retained':4,'once':5,'every_loss':17}[case]
        assert words==405*full and full+holds==17 and consumed==n==17*int(attached)
        assert sink.writes==405*len(observer.transfers)
        assert all(r[2]==i for i,r in enumerate(sink.records,1))
        j.verify_retained()
        assert sink.readback_bytes-reads==int(attached)*1620*full
        return dict(readback_bytes=sink.readback_bytes-reads,case=case,uses=len(actions),actions=actions,uploads=full,lut_bytes=words*4,
                    held=holds,query_bytes=n*REQUEST.size,reply_bytes=n*RESPONSE.size,
                    held_data_observed=holds,model_consumptions=consumed)
    finally:
        trace.close()


@pytest.mark.parametrize('slot',[4,0,1,2,3,5])
def test_calls_and_stores(reservation,actual,inputs,slot,record_property):
    s=reservation
    raw=inputs[0]
    j=s.start(actual,raw)
    j.pool.call(0xADB6A2)
    m=j.machine
    row=scheduled_slot(s.cp,s.bundle,slot,sd_bin=raw,ap_window=window(actual),parameter=21,
                       colour_first=bool(slot%2),joint=j)
    assert row['active'] and row['native_matrix_parameters']==[21]*16
    assert row['input_revision']==2 and row['apply_mask']==3
    frame=j.first_frame
    epoch=j.pool.call('nf_frame_epoch',frame+DST)
    expected=j.pool.payload(frame)
    assert sha(expected)==row['frame_sha256'] and epoch==1
    j.frames.append((frame,epoch,expected,m.read32(frame+0x33F4)))
    j.verify_retained()
    _,_,_,src=configure(j)
    observer=TransferObserver(m.kernel,s.bundle.images['ack'])
    sink=ActiveBanks(m.u,s,attached=False)
    try:
        results=[trial(j,sink,observer,expected,src,key,slot)
                 for key in ('disconnected','retained','once','every_loss')]
        assert len(observer.consumers)==68 and len(observer.transfers)==43
        record_property('reservation_pressure',json.dumps(dict(
            slot=slot+1,parameter=21,code=NativeBIN.parse(raw).legacy.short_codes[slot],
            source_sha256=sha(raw),ap_output_sha256=sha(actual),payload_sha256=sha(expected),
            report=results,hardware=False,real_frames=False,physical_bandwidth=False,
            requires_immutable_bank=True,default_changed=False),sort_keys=True))
    finally:
        sink.close()
    del j,m,observer,sink
    gc.collect()
