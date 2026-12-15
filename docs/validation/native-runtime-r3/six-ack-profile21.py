import hashlib, json, os, sys
from pathlib import Path
from tools.native_recipe.cp_absolute_profile_probe import install_profile21, profile_inputs
from tools.native_recipe.cp_joint_frames_probe import JointFrames, MASTER, SNAPSHOT, COMMIT
from tools.native_recipe.cp_publication_ack_probe import (TransferObserver, HANDLE, TARGETS, PRIMARY, ACK, configure, direct_calls, _dispatch, queue_callbacks)
from tools.native_recipe.cp_bundle import build_bundle

def review(cp,bundle):
    j=JointFrames(cp,bundle,contract=3,all_authored=True)
    m=j.machine
    install_profile21(m)
    profile_inputs(m,SNAPSHOT,MASTER)
    j.pool.call(0xADB6A2)
    o=TransferObserver(m.kernel,bundle.images['ack'])
    stale=active=retry=0
    rows=[]
    old=None
    for phase,(slot,fault,recover) in enumerate([(s,False,False) for s in range(6)]+[(4,True,False),(4,False,True),(4,False,False)]):
        last=len(m.parameters)
        row=j.generation(slot,fault=fault,recover=recover,drain=phase==0)
        print('phase',phase,slot,row['epoch'],row['published_epoch'],row['stages'],m.read32(COMMIT+60),m.read32(COMMIT+68),len(m.parameters)-last,flush=True)
        assert m.parameters[last:]==[21]*16
        if not recover:
            assert m.read32(COMMIT+60)==22 and m.read32(COMMIT+68)==1 and row['stages']==[1,1,0,1,1]
        else:
            assert row['stages']==[6,6,0,6,6]
        if fault:
            assert row['original_apply_bits']==0 and row['published_epoch']==6
            rows.append(dict(row,copies_this_generation=0))
            continue
        frame,epoch,expected,snapshot=configure(j)
        if old:
            before=len(o.consumers)
            _dispatch(j,callbacks,refuse=True)
            direct_calls(j,old,refuse=True)
            stale+=25
            assert len(o.consumers)==before
        before=len(o.transfers)
        for n,target in enumerate(TARGETS):
            m.write32(HANDLE+0x184,target)
            count=len(o.transfers)
            m.kernel.call(PRIMARY,frame,6)
            assert len(o.transfers)==count+1
            transfer=o.assert_success(expected,target)
            assert bool(transfer['ticket'])== (not recover)
            assert transfer['payload']==snapshot and m.read32(ACK+12*n)==(0 if recover else epoch)
            m.kernel.call(PRIMARY,frame,6)
            assert len(o.transfers)==count+1+int(recover)
            o.assert_success(expected,target)
            if not recover:retry+=1
        delta=len(o.transfers)-before
        assert delta==(8 if recover else 4)
        if not recover:
            old=frame
            callbacks=queue_callbacks(j,frame)
            before=len(o.consumers); trans=len(o.transfers)
            _dispatch(j,callbacks)
            direct_calls(j,frame)
            assert len(o.consumers)==before+13 and trans==len(o.transfers)
            active+=25
        rows.append(dict(row,copies_this_generation=delta*8))
    j.verify_retained()
    assert len(o.transfers)==36 and not o.pending and active==175 and stale==175 and retry==28
    assert rows[4]['expected_sha256']==rows[8]['expected_sha256']!=rows[7]['expected_sha256']
    return dict(schema='a7cr-profile21-six-slot-read-recovery/1',cp_sha256=hashlib.sha256(cp).hexdigest(),
        code_sha256={r['name']:r['sha256'] for r in bundle.report['code']},parameter=21,domain=1,contract=3,
        pack_sha256=hashlib.sha256(j.pack).hexdigest(),matrix_calls_per_generation=16,
        generations=rows,active_direct_and_queued_reads=active,refused_stale_reads=stale,
        cpu_transfers=len(o.transfers),native_cpu_memcpy_calls=8*len(o.transfers),
        all_targets_reused_same_epoch=retry,retained_frames=len(j.frames),
        evidence_scope=['six synthetic v8.3 slots and a synthetic native grid','explicit admission, retirement and external events','supplied mode, callbacks and queue order','three peer responses and storage-backed target registers'],
        hardware_latch_confirmed=False,camera_io=False,installable=False,full_scheduler_execution=False)

if __name__=='__main__':
    cp=Path(os.environ['A7CR_NATIVE_CP_SOURCE']).read_bytes()
    bundle=build_bundle(cp,frames=True)
    report=review(cp,bundle)
    with Path(sys.argv[1]).open('x',encoding='utf-8') as out:json.dump(report,out,indent=2);out.write('\n')
