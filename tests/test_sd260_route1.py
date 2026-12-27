"""Actual ARM route-one/route-three parent-worker-collector regressions."""
import gc
import hashlib
import json
import os
from pathlib import Path

import pytest

from test_sd260_integrated import inputs
from sd260_route1_support import (Route1Session,Observe,parent,workers,alternate,
    collect,stages,busy,recovery,COMMIT,LIFE,PUB,ROUTE,SAVED)


@pytest.fixture(scope='module')
def route_session(record_testsuite_property):
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:raise RuntimeError('A7CR_NATIVE_CP_SOURCE must name the pinned offline CP fixture')
    session=Route1Session(Path(path).read_bytes())
    from sd260_route1_profile import profile,PROFILE_SHA
    profile()
    report=session.bundle.report
    record_testsuite_property('route1_source_cp_sha256',report['cp_sha256'])
    record_testsuite_property('route1_parameter_bk4_sha256',PROFILE_SHA)
    record_testsuite_property('route1_boundary','Offline CPU; externally supplied route before initialization; not complete cold boot, hardware or camera acceptance')
    record_testsuite_property('route1_bundle',json.dumps({k:report[k] for k in ('code','fragments','route1')},sort_keys=True))
    record_testsuite_property('route1_test_source_sha256',json.dumps({name:
        hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ('test_sd260_route1.py','sd260_route1_support.py','sd260_route1_profile.py','sd260_route1_oracle.py')},sort_keys=True))
    return session


@pytest.mark.parametrize('route',[3,1])
@pytest.mark.parametrize('parameter',[0,21])
def test_complete_next_parent(route_session,inputs,route,parameter,record_property):
    raw=inputs[0]
    j=route_session.start(route_session.expected(raw),raw,route=route)
    m=j.machine;o=Observe(j);rows=[]
    try:
        for slot in (4,1):
            report,jobs=parent(j,slot=slot,parameter=parameter)
            epoch=m.state()['epoch']
            assert epoch and m.state()['source_phase']==4
            assert workers(j,jobs)==[1,1,0,1,1]
            assert m.parameters[-16:]==[parameter]*16
            from sd260_route1_oracle import compare,retain
            oracle=compare(j,raw,slot,parameter)
            assert m.call(j.commit['nc_generation_ready'],epoch,0)==1
            assert alternate(j)==0
            out=collect(j)
            assert out['actual_apply_return_bits']==3,out
            assert out['publication_words'][13]==epoch
            assert out['commit_words'][4:6]==[3,0]
            assert out['outer_selectors']==[epoch&1]*2
            assert m.read32(SAVED)==0 and busy(m)==[0]*13
            assert m.state()['epoch']==m.state()['source_lease']==0
            assert m.read32(ROUTE)==route
            frame=retain(j,slot,epoch)
            if route==1:
                assert m.read32(COMMIT+236)==15 and m.read32(COMMIT+240)==epoch
            # A late original alternate may report its native event but may
            # not consume or publish the completed generation again.
            before=(m.read32(PUB+52),m.selector(),m.gamma_selector())
            returns=len(o.returns)
            assert alternate(j)==0
            assert before==(m.read32(PUB+52),m.selector(),m.gamma_selector())
            assert returns==len(o.returns)
            rows.append(dict(slot=slot,slot_code='NC' if slot==4 else '5207',epoch=epoch,
                parameter=parameter,stages=stages(m),
                complete_parent_returned=report['complete_parent_returned'],
                apply_bits=out['actual_apply_return_bits'],published=out['publication_words'][13],
                output_oracle=oracle,frame=frame))
        assert rows[0]['output_oracle']['gamma_sha256']!=rows[1]['output_oracle']['gamma_sha256']
        assert rows[0]['frame']['sha256']!=rows[1]['frame']['sha256']
        assert not o.route_writes
        record_property('route1',json.dumps(dict(route=m.route_precondition,
            generations=rows,observation=o.report(),physical_boot=False,
            hardware_completion=False,camera_io=False),sort_keys=True))
    finally:
        o.close();del o,m,j;gc.collect()


@pytest.mark.parametrize('route',[3,1])
@pytest.mark.parametrize('hold',['unfinished_worker','reader'])
def test_refusal_does_not_become_native_work(route_session,inputs,route,hold,record_property):
    raw=inputs[0];j=route_session.start(route_session.expected(raw),raw,route=route)
    m=j.machine;o=Observe(j)
    try:
        report,jobs=parent(j)
        epoch=m.state()['epoch']
        if hold=='unfinished_worker':
            assert not m.receive(jobs[0])
            assert stages(m)==[0,0,0,1,0] and busy(m)[2:4]==[0,1]
        else:
            assert workers(j,jobs)==[1,1,0,1,1]
            assert m.call(j.publication['np_read_try'])==1
        assert alternate(j)==0
        before=o.counts.copy();held=collect(j)
        expected_busy=8 if hold=='unfinished_worker' and route!=1 else 0
        assert m.read32(SAVED)==expected_busy
        assert held['actual_apply_return_bits']==0 and held['publication_words'][13]==0
        assert held['outer_selectors']==[0,0] and held['commit_words'][4]==1
        assert m.state()['source_lease'] and m.state()['epoch']==epoch
        assert not m.read32(COMMIT+236) and not m.read32(COMMIT+240)
        assert not any(o.counts[hex(pc)]-before[hex(pc)] for pc in (0x74C830,0xADB18C))
        if hold=='unfinished_worker':assert not m.receive(jobs[1])
        else:assert m.call(j.publication['np_read_end'])==1
        alternate(j)
        out=collect(j)
        assert out['actual_apply_return_bits']==3 and out['publication_words'][13]==epoch
        assert m.read32(SAVED)==0 and busy(m)==[0]*13
        record_property('route1_hold',json.dumps(dict(route=route,hold=hold,
            held_saved_busy=expected_busy,published_after_real_return=epoch,
            first_apply_bits=0,observation=o.report(),hardware_completion=False),sort_keys=True))
    finally:o.close();del o,m,j;gc.collect()


def _other_task(m,entry,*args):
    """Run actual callback instructions on a separate private test stack."""
    a,u=m.a,m.u;stack=0x300AC000
    for index,value in enumerate(args):u.reg_write(getattr(a,'UC_ARM_REG_R'+str(index)),value)
    u.reg_write(a.UC_ARM_REG_SP,stack);u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
    u.emu_start(entry|1,0x300FF000,count=5000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000
    assert u.reg_read(a.UC_ARM_REG_SP)==stack
    return u.reg_read(a.UC_ARM_REG_R0)


@pytest.mark.parametrize('cancel',[False,True])
def test_same_epoch_other_stack_cannot_borrow_alternate_claim(route_session,inputs,cancel,record_property):
    raw=inputs[0];j=route_session.start(route_session.expected(raw),raw,route=1)
    m=j.machine;o=Observe(j)
    try:
        _,jobs=parent(j);assert workers(j,jobs)==[1,1,0,1,1]
        from unicorn import UC_HOOK_CODE
        a,u=m.a,m.u;native=j.publication['np_alternate_native'];stopped=[]
        def pause(cpu,pc,size,unused):
            if pc==native:stopped.append(pc);cpu.emu_stop()
        hook=u.hook_add(UC_HOOK_CODE,pause,begin=native,end=native)
        request=m.read32(m.read32(0x173DD98+4));epoch=m.state()['epoch']
        u.reg_write(a.UC_ARM_REG_R0,request);u.reg_write(a.UC_ARM_REG_SP,0x300FE000)
        u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
        u.emu_start(0x4DDB25,0x300FF000,count=5000000)
        assert stopped==[native] and m.read32(COMMIT+232)==epoch
        assert m.read32(COMMIT+244)==0x300FE000 and m.read32(PUB+60)==1
        owner=u.context_save();u.hook_del(hook)
        prior=(bytes(u.mem_read(COMMIT,256)),bytes(u.mem_read(PUB,80)))
        calls=o.counts.copy();flags=len(o.flags)
        for entry in (0x4DDB24,0x4DCE08):_other_task(m,entry,request)
        assert prior==(bytes(u.mem_read(COMMIT,256)),bytes(u.mem_read(PUB,80)))
        assert len(o.flags)==flags
        for pc in o.points-{0x4DCE08,0x4DDB24}:assert o.counts[hex(pc)]==calls[hex(pc)]
        queued=len(m.records);_other_task(m,0x4D6CB4,0x1358)
        assert len(m.records)==queued and m.read32(PUB+60)==1
        for entry in (0x4B6E10,0xB2DF9E,0x8C6FF6,0x74C508,0xADB132):
            assert _other_task(m,entry,0)==0
        assert m.read32(PUB+60)==1 and m.read32(PUB+12)==epoch
        if cancel:assert _other_task(m,m.image.entries['nl_cancel'],epoch)==1
        u.context_restore(owner);u.emu_start(native|1,0x300FF000,count=5000000)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000 and u.reg_read(a.UC_ARM_REG_SP)==0x300FE000
        assert m.read32(PUB+60)==m.read32(COMMIT+232)==m.read32(COMMIT+244)==0
        if cancel:
            assert not m.read32(COMMIT+240) and not m.read32(PUB+52)
            assert m.read32(COMMIT+20)==42 and m.read32(PUB+12)==0
            jobs=recovery(j,0x1359,handle=10)
            assert workers(j,jobs)==[6,6,0,6,6]
            assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
            recovery(j,0x135A,handle=12)
            assert m.read32(PUB+52)==epoch+1
        else:
            assert m.read32(COMMIT+240)==epoch and m.read32(COMMIT+236)==15
            assert collect(j)['publication_words'][13]==epoch
        record_property('route1_active_owner',json.dumps(dict(cancel=cancel,
            same_request_and_epoch=True,owner_stack='0x300fe000',other_stack='0x300ac000',
            hardware_task_id_authored=False,original_body_returns_observed=True,
            observation=o.report(),hardware_completion=False),sort_keys=True))
    finally:o.close();del o,m,j;gc.collect()


@pytest.mark.parametrize('fault',['none','cancel','configuration','route'])
def test_waiting_main_uses_real_queue_and_rejects_foreign_bodies(route_session,inputs,fault,record_property):
    from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle,DST,OWNER,MODE,SIZE
    from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
    raw=inputs[0];j=route_session.start(route_session.expected(raw),raw,route=1)
    m=j.machine;o=Observe(j);replacement_evidence=None
    try:
        _,jobs=parent(j,parameter=21)
        epoch=m.state()['epoch'];lease=m.state()['source_lease']
        assert workers(j,jobs)==[1,1,0,1,1]
        assert alternate(j)==0
        assert m.read32(COMMIT+16)==2 and m.read32(COMMIT+236)==15
        assert m.read32(COMMIT+240)==epoch and m.read32(PUB+12)==epoch
        assert m.read32(PUB+60)==m.read32(COMMIT+232)==m.read32(COMMIT+244)==0
        request=m.read32(m.read32(0x173DD98+4))
        prior=(bytes(m.u.mem_read(COMMIT,256)),bytes(m.u.mem_read(PUB,80)))
        calls=o.counts.copy();flags=len(o.flags)
        # Repeat alternate, foreign alternate and wrong main each enter the
        # real public callback. They must not run an original body or return
        # another callback's source-completion receipt.
        alternate(j)
        m.call(0x4DDB24,request^1,count=5000000)
        m.call(0x4DCE08,request^1,count=5000000)
        assert prior==(bytes(m.u.mem_read(COMMIT,256)),bytes(m.u.mem_read(PUB,80)))
        assert len(o.flags)==flags
        for pc in o.points-{0x4DCE08,0x4DDB24}:
            assert o.counts[hex(pc)]==calls[hex(pc)],hex(pc)
        assert not m.call(j.publication['np_read_try'])
        if fault=='cancel':assert m.call('nl_cancel',epoch)==1
        if fault=='configuration':m.u.mem_write(0x1AD2E99,b'\x80')
        if fault=='route':m.write32(ROUTE,3)
        held_selectors=(m.selector(),m.gamma_selector())
        calls=o.counts.copy()
        assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
        assert recovery(j,0x1358,handle=12)==[]
        if fault=='none':
            assert m.read32(PUB+52)==epoch and m.read32(COMMIT+228)==3
        else:
            assert m.read32(PUB+52)==m.read32(COMMIT+228)==0
            assert (m.selector(),m.gamma_selector())==held_selectors
            for pc in (0x8C9A5A,0x74C408,0x74C830,0xADB18C):
                assert o.counts[hex(pc)]==calls[hex(pc)],hex(pc)
            assert m.state()['source_lease']==lease and m.read32(PUB+12)==0
            if fault=='configuration':m.u.mem_write(0x1AD2E99,b'\x00')
            if fault=='route':m.write32(ROUTE,1)
            replacement=recovery(j,0x1359,handle=10)
            assert m.state()['epoch']==epoch+1 and m.state()['native_only']==1
            assert workers(j,replacement)==[6,6,0,6,6]
            expected=compact_expansion_oracle(j.cp,j.native)
            # The completed original alternate already advanced the outer
            # selectors. Read the actual replacement worker's bank identity;
            # bank one still holds the failed custom generation in this case.
            replacement_index=m.read32(LIFE+36)
            assert replacement_index in (0,1)
            pointer=int.from_bytes(m.bank(replacement_index)[0x684:0x688],'little')
            assert bytes(m.u.mem_read(pointer,SIZE))==expected
            sealed=bytes(m.u.mem_read(SNAPSHOT_VA+replacement_index*SIZE,SIZE))
            assert sealed==expected
            assert expected!=compact_expansion_oracle(j.cp,j.grids[4])
            # Real collect receiver now invokes one actual alternate and main.
            assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
            assert recovery(j,0x135A,handle=12)==[]
            assert m.read32(PUB+52)==epoch+1 and m.read32(COMMIT+228)==3
            frame=j.first_frame
            m.kernel.call(0x749C94,frame+DST,OWNER,MODE,0)
            assert j.pool.call('nf_frame_epoch',frame+DST)==epoch+1
            assert j.pool.payload(frame)==expected
            replacement_evidence=dict(bank=replacement_index,bytes=SIZE,
                sealed_sha256=hashlib.sha256(sealed).hexdigest(),
                actual_frame_sha256=hashlib.sha256(j.pool.payload(frame)).hexdigest(),
                oracle_sha256=hashlib.sha256(expected).hexdigest(),
                actual_frame_epoch=epoch+1,original_copy_749c94=True)
        assert m.state()['epoch']==m.state()['source_lease']==m.state()['recovery_pending']==0
        assert all(m.read32(PUB+4*i)==0 for i in (2,3,4,6,14,15,16))
        assert m.read32(COMMIT+232)==m.read32(COMMIT+244)==0
        record_property('route1_waiting_main',json.dumps(dict(fault=fault,
            initial_epoch=epoch,publication_epoch=m.read32(PUB+52),
            foreign_and_repeated_original_bodies_executed=False,
            actual_scheduler_receiver=True,replacement_output=replacement_evidence,
            observation=o.report(),
            hardware_completion=False,camera_io=False),sort_keys=True))
    finally:o.close();del o,m,j;gc.collect()


@pytest.mark.parametrize('route',[3,1])
@pytest.mark.parametrize('fault',['cancel_running','expanded_pointer'])
def test_real_native_regeneration_after_cancel_or_error(route_session,inputs,fault,route,record_property):
    from tools.native_recipe.cp_workers_probe import COLOUR_BANK,COLOUR_BYTES
    raw=inputs[0];j=route_session.start(route_session.expected(raw),raw,route=route)
    m=j.machine;o=Observe(j)
    try:
        report,jobs=parent(j,parameter=21)
        epoch=m.state()['epoch'];lease=m.state()['source_lease']
        if fault=='cancel_running':
            assert m.receive(jobs[0],pause_at=0x351788)
            assert not m.receive(jobs[1])
            assert m.call('nl_cancel',epoch)==1
            recovery(j,0x1358,handle=0)
            assert m.state()['gamma']==3 and m.state()['source_lease']==lease
            m.resume()
        else:
            workers(j,jobs)
            # Corrupt only the supplied expanded-pointer input, not a receipt.
            bank=COLOUR_BANK+(m.selector()^1)*COLOUR_BYTES
            m.write32(bank+0x684,m.read32(bank+0x684)+4)
        alternate(j);held=collect(j)
        assert held['actual_apply_return_bits']==0 and held['publication_words'][13]==0
        assert held['outer_selectors']==[0,0]
        replacement_jobs=recovery(j,0x1359,handle=10)
        replacement=m.state()['epoch']
        assert replacement==epoch+1 and m.state()['native_only']==1
        assert m.state()['source_lease']==lease and m.read32(COMMIT+28)==4
        assert [r[0] for r in replacement_jobs]==[1,2]
        assert workers(j,replacement_jobs,reverse=True)==[6,6,0,6,6]
        alternate(j)
        assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
        recovery(j,0x135A,handle=12)
        assert m.read32(PUB+52)==replacement and m.read32(COMMIT+228)==3
        assert m.state()['epoch']==m.state()['source_lease']==m.state()['recovery_pending']==0
        if route==1:assert m.read32(COMMIT+236)==15 and m.read32(COMMIT+240)==replacement
        assert busy(m)==[0]*13 and m.read32(SAVED)==0
        from sd260_route1_oracle import retain_native,retain
        native_output=retain_native(j,replacement)
        _,fresh_jobs=parent(j,slot=1,parameter=21)
        assert workers(j,fresh_jobs)==[1,1,0,1,1]
        alternate(j);fresh=collect(j)
        assert fresh['publication_words'][13]==replacement+1 and fresh['actual_apply_return_bits']==3
        fresh_output=retain(j,1,replacement+1)
        record_property('route1_recovery',json.dumps(dict(fault=fault,first_epoch=epoch,
            native_replacement=replacement,fresh_custom_epoch=replacement+1,
            replacement_stages=[6,6,0,6,6],runtime_parameter=21,slot_codes=['NC','5207'],
            actual_native_output=native_output,actual_fresh_custom_output=fresh_output,
            observation=o.report(),hardware_completion=False,camera_io=False),sort_keys=True))
    finally:o.close();del o,m,j;gc.collect()


@pytest.mark.parametrize('route',[3,1])
def test_unavailable_gamma_stops_retries_until_fresh_input(route_session,inputs,route,record_property):
    raw=inputs[0];j=route_session.start(route_session.expected(raw),raw,route=route)
    m=j.machine;o=Observe(j)
    try:
        m.set_inner_producer_input(0,0)
        _,jobs=parent(j)
        epoch=m.state()['epoch']
        assert workers(j,jobs)==[1,1,0,0,1]
        alternate(j);held=collect(j)
        assert held['actual_apply_return_bits']==held['publication_words'][13]==0
        replacement_jobs=recovery(j,0x1358,handle=10)
        assert workers(j,replacement_jobs)==[6,6,0,0,6]
        replacement=m.state()['epoch']
        assert replacement==epoch+1
        assert recovery(j,0x1359,handle=10)==[]
        assert m.state()['epoch']==0 and m.state()['source_phase']==5
        assert m.state()['recovery_pending']==1 and m.read32(PUB+52)==0
        # The full original collector epilogue performs the drained release.
        # No direct source-release or lifecycle receipt is authored.
        lease=m.state()['source_lease']
        alternate(j)
        if route==1:assert m.state()['source_lease']==lease
        if route==1:
            from sd260_route1_support import collect_native_timeout
            terminal=collect_native_timeout(j)
            timeout=terminal['native_wait_timeout']
            assert timeout['actual_waits'][0]['actual_return']==0xFFFFFFCE
            assert len(timeout['ticks'])==5 and timeout['blocked']['resources']['source_lease']==lease
            assert timeout['final_resources']['source_lease']==timeout['final_resources']['collectors']==0
            assert timeout['final_resources']['publication_epoch']==timeout['final_resources']['actual_apply_bits']==0
            assert timeout['irq_simulation']['restored']==0
            assert timeout['blocked']['event_flags']==timeout['event_flags_before_external']|0x1000100
            assert timeout['event_flags']==timeout['blocked']['event_flags']|0x1800
            assert timeout['actual_waits'][1]['actual_return']==0
            assert not timeout['event_flags']&0x200
            record_property('route1_terminal_original_wait',json.dumps(dict(
                expected_native_mask='0x1000200',external_input_flags='0x1000100',
                alternate_200_authored=False,report=terminal,observation=o.report(),
                native_timeout_scheduler_verified=True,
                scheduler_scope='declared offline timer IRQ slice; five native kernel ticks',
                camera_irq_binding_verified=False,hardware_completion=False),sort_keys=True))
            assert terminal['original_collector_returned'] and terminal['error'] is None,terminal
        else:terminal=collect(j)
        assert terminal['actual_apply_return_bits']==terminal['publication_words'][13]==0
        assert m.state()['source_lease']==0
        m.set_inner_producer_input(0,1)
        _,fresh_jobs=parent(j)
        assert workers(j,fresh_jobs)==[6,6,0,6,6]
        alternate(j);fresh=collect(j)
        assert fresh['publication_words'][13]==replacement+1 and fresh['actual_apply_return_bits']==3
        from sd260_route1_oracle import retain_native,retain
        fresh_output=retain_native(j,replacement+1)
        assert m.state()['recovery_pending']==m.state()['source_lease']==0
        # A successful native replacement must restore a later real custom
        # generation. The supplied slot change is input, not a native_only
        # or lifecycle-result write. Retain both actual private frames.
        _,custom_jobs=parent(j,slot=1,parameter=21)
        assert m.state()['native_only']==0 and workers(j,custom_jobs)==[1,1,0,1,1]
        alternate(j);custom=collect(j)
        assert custom['publication_words'][13]==replacement+2 and custom['actual_apply_return_bits']==3
        custom_output=retain(j,1,replacement+2)
        assert custom_output['sha256']!=fresh_output['sealed_and_actual_frame_sha256']
        record_property('route1_unavailable',json.dumps(dict(
            first_stages=[1,1,0,0,1],replacement_stages=[6,6,0,0,6],
            replacement_attempts=1,fresh_stages=[6,6,0,6,6],
            full_original_release_collector=True,observation=o.report(),
            actual_fresh_native_output=fresh_output,
            following_custom_stages=[1,1,0,1,1],following_custom_parameter=21,
            following_custom_slot='5207',actual_following_custom_output=custom_output,
            hardware_completion=False,camera_io=False),sort_keys=True))
    finally:o.close();del o,m,j;gc.collect()
