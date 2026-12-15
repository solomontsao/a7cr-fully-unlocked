"""Real source/parent hook instructions; no synthetic worker completion."""
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_pack import CP_BASE,PROPOSED_VA,compile_pack
from tools.native_recipe.cp_lifecycle import prototype_patches
from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
from tools.native_recipe.cp_publication import publication_patches
from tools.native_recipe.cp_commit import commit_patches
from tools.native_recipe.cp_workers_schedule import build_schedule_images,source_adapter_patches
from tools.native_recipe.schema import neutral_recipe


@pytest.fixture(scope='module')
def fixture():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned offline CP; no device is read')
    cp=Path(path).read_bytes()
    images=build_schedule_images()
    pack,_=compile_pack(cp,[neutral_recipe(contract=2)]*6,[bytes(1215)]*6,contract=2)
    patches=prototype_patches(cp,images.lifecycle)
    for group in (publication_patches(cp,images.publication,collector_guard=True),
                  commit_patches(cp,images.commit),source_adapter_patches(cp,images.source)):
        for at,raw in group.items():
            assert at not in patches or patches[at]==raw
            patches[at]=raw
    images.test_patches=patches
    return cp,images,pack


def machine(fixture):
    cp,images,pack=fixture
    m=LifecycleMachine(cp,images.lifecycle,patches=images.test_patches)
    for image in (images.runtime,images.policy,images.recovery):
        m.u.mem_write(image.base,image.code)
    m.u.mem_write(PROPOSED_VA,pack)
    return m


def real_parent_entry(m,images,request=0x1357,*,include_companion=True):
    """Queue and enter the real parent; pause before executing its body."""
    from unicorn import UC_HOOK_CODE
    a,u=m.a,m.u
    lease=m.call('nl_source_try',request)
    assert lease and m.call(images.publication.entries['np_source_try'],lease)
    queue=0x1A69478
    m.write32(queue+0x14,10);m.write32(queue+0x18,10)
    stack=0x300FC000
    u.reg_write(a.UC_ARM_REG_SP,stack)
    u.reg_write(a.UC_ARM_REG_R8,0)
    u.reg_write(a.UC_ARM_REG_R9,request)
    u.reg_write(a.UC_ARM_REG_R11,(request<<8)|3)
    previous=len(m.records)
    end=0x4D71FE if include_companion else 0x4D71E0
    u.emu_start(0x4D71B3,end,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==end
    assert len(m.records)==previous+1+int(include_companion) and m.state()['source_phase']==2
    record=m.records[previous]
    words=struct.unpack('<7I',record[1])
    assert words[2]==images.lifecycle.entries['nl_source_parent']|1
    assert words[5]==lease
    def stop(cpu,pc,size,unused):cpu.emu_stop()
    hook=u.hook_add(UC_HOOK_CODE,stop,begin=0x4D76A4,end=0x4D76A4)
    m.receiver=True;m.delivered=False;m.incoming=[record]
    u.reg_write(a.UC_ARM_REG_R0,queue)
    u.reg_write(a.UC_ARM_REG_SP,0x300EE000)
    u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
    u.emu_start(0x510241,0x300EF000,count=200000)
    m.receiver=False
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4D76A4
    assert m.state()['source_phase']==3 and m.state()['epoch']==0
    u.hook_del(hook)
    return lease


@pytest.mark.parametrize('marker,slot,native_only',[(249,0,0),(254,5,0),(0,0,1)])
def test_begin_is_after_original_vector_and_before_native_children(fixture,marker,slot,native_only):
    from unicorn import UC_HOOK_CODE
    _,images,_=fixture
    m=machine(fixture)
    lease=real_parent_entry(m,images)
    a,u=m.a,m.u
    m.write32(0x1733C88+0x964,marker)
    saved={}
    def before_hook(cpu,pc,size,unused):
        saved['registers']={r:cpu.reg_read(r) for r in (a.UC_ARM_REG_R0,a.UC_ARM_REG_R1,
            a.UC_ARM_REG_R2,a.UC_ARM_REG_R3,a.UC_ARM_REG_R12,a.UC_ARM_REG_LR)}
        saved['apsr']=cpu.reg_read(a.UC_ARM_REG_CPSR)&0xF8000000
    hook=u.hook_add(UC_HOOK_CODE,before_hook,begin=0x4D9C9E,end=0x4D9C9E)
    u.reg_write(a.UC_ARM_REG_R6,0x1733C88)
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    # A separate native parent slice: B2E73E executes, followed by ns_begin.
    # The remaining full parent body is not claimed to have run.
    u.emu_start(0x4D9C91,0x4D9CA2,count=12000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4D9CA2
    assert m.read32(0x1A6960C)==0x1733C88
    assert all(u.reg_read(r)==v for r,v in saved['registers'].items())
    assert u.reg_read(a.UC_ARM_REG_CPSR)&0xF8000000==saved['apsr']
    assert u.reg_read(a.UC_ARM_REG_R4)==0x19AC
    assert u.reg_read(a.UC_ARM_REG_SP)==0x300FC000
    state=m.state()
    assert state['epoch']==1 and state['source_epoch']==1 and state['source_lease']==lease
    assert state['native_only']==native_only and state['failed']==0
    assert m.read32(0x111D80+4)==1 and m.read32(0x111D80+16)==1
    assert m.read32(0x111D80+28)==slot
    assert m.read32(0x111D80+24)==native_only
    assert state['gamma']==state['colour']==0
    assert m.call(images.source.entries['ns_begin'])==0  # no same-epoch reset
    assert m.call(images.source.entries['ns_collector_return'])==0
    assert m.state()['source_lease']==lease
    u.hook_del(hook)


def test_cold_collector_blocks_irq_without_entering_source_or_faking_tasks(fixture):
    _,images,_=fixture
    m=machine(fixture)
    pub=images.publication.entries
    assert m.call(pub['np_collector_enter'])==1
    m.call(0x4D6CB4,0x1357)  # native IRQ dispatcher ignores the callback's r0
    state=m.state()
    assert state['source_lease']==0 and state['source_pending']==1
    assert state['epoch']==state['serial']==0 and not m.records
    assert m.call(pub['np_source_active'])==0
    assert m.call(pub['np_collector_end'])==1


@pytest.mark.parametrize('kind',('zero_magic','nonzero_last_word'))
def test_partial_zero_pack_cannot_bypass_managed_irq_admission(fixture,kind):
    _,images,_=fixture
    m=machine(fixture)
    if kind=='zero_magic':
        m.u.mem_write(PROPOSED_VA,bytes(4))
    else:
        m.u.mem_write(PROPOSED_VA,bytes(0x11280))
        m.write32(PROPOSED_VA+0x1127C,1)
    pub=images.publication.entries
    assert m.call(pub['np_collector_enter'])==1
    m.call(0x4D6CB4,0x1357,count=400000)
    assert m.state()['source_serial']==1
    assert m.state()['source_pack_mode']==2
    assert m.state()['source_lease']==0 and not m.records
    assert m.call(pub['np_collector_end'])==1


@pytest.mark.parametrize('rejected',(False,True))
def test_zero_pack_keeps_original_never_admitted_irq_entry(fixture,rejected):
    from unicorn import UC_HOOK_CODE
    _,images,_=fixture
    m=machine(fixture);a,u=m.a,m.u
    u.mem_write(PROPOSED_VA,bytes(0x11280))
    hit=[]
    def stop(cpu,pc,size,unused):hit.append(pc);cpu.emu_stop()
    u.hook_add(UC_HOOK_CODE,stop,begin=0x4D6CB8,end=0x4D6CB8)
    u.reg_write(a.UC_ARM_REG_R0,0x1357)
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
    u.emu_start(0x4D6CB5,0x300FF000,count=200000)
    assert hit==[0x4D6CB8]
    assert u.reg_read(a.UC_ARM_REG_R0)==0x1357
    state=m.state()
    assert state['source_lease']==state['source_serial']==state['epoch']==state['serial']==0
    assert not m.records
    # A legacy IRQ must also reach *both* real queue sends, including the
    # native continue-on-rejection behavior after the first send fails.
    queue=0x1A69478;request=0x1357
    m.write32(queue+0x14,10);m.write32(queue+0x18,10)
    m.reject={10} if rejected else set()
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    u.reg_write(a.UC_ARM_REG_R8,0)
    u.reg_write(a.UC_ARM_REG_R9,request)
    u.reg_write(a.UC_ARM_REG_R11,(request<<8)|3)
    u.emu_start(0x4D71B3,0x4D71FE,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4D71FE
    sends=[struct.unpack('<7I',bytes.fromhex(e['record']))
           for e in m.events if e['kind']=='native_send']
    assert sends==[(0x870A91,0,0x4D76A1,0,0,request,0),
                   (0x870A91,0,0x4DA0D9,0,0,(request<<8)|3,0)]
    assert len(m.records)==(0 if rejected else 2)
    assert m.state()==state


def test_source_gap_rejects_runtime_overlap(fixture):
    from dataclasses import replace
    from tools.native_recipe.cp_workers_schedule import build_source_adapters
    _,i,_=fixture
    broken=replace(i.runtime,code=i.runtime.code+bytes(0x100))
    with pytest.raises(ValueError,match='overlaps'):
        build_source_adapters(i.lifecycle,i.commit,i.publication,broken)


def test_frame_not_ready_cold_native_and_prior_managed_serial(fixture):
    """Preflight is a real frame function. Parent/collector returns here are
    explicit boundary inputs, not a claim to execute a whole native boot."""
    from dataclasses import replace
    from tools.native_recipe.cp_frame_pool import build_frame_pool,probe_patches
    from tools.native_recipe.cp_workers_schedule import build_source_adapters
    cp,_,pack=fixture
    pool=build_frame_pool()
    images=build_schedule_images(frame_pool=pool)
    assert images.source.bindings['NF_READY']==pool.entries['nf_admission_ready']
    with pytest.raises(ValueError,match='Frame admission'):
        bad=replace(pool,entries={**pool.entries,'nf_admission_ready':pool.base+len(pool.code)})
        build_source_adapters(images.lifecycle,images.commit,images.publication,images.runtime,
                              images.recovery,frame_pool=bad)
    patches=prototype_patches(cp,images.lifecycle)
    for group in (publication_patches(cp,images.publication,collector_guard=True),
                  commit_patches(cp,images.commit),source_adapter_patches(cp,images.source),
                  probe_patches(cp,pool)):
        for at,raw in group.items():
            assert at not in patches or patches[at]==raw
            patches[at]=raw
    images.test_patches=patches
    for prior in (0,1):
        m=machine((cp,images,pack))
        if prior:m.write32(0x111D04,prior)  # explicit earlier admission boundary
        assert m.call(pool.entries['nf_admission_ready'])==0
        lease=real_parent_entry(m,images,include_companion=False)
        m.write32(0x1733C88+0x964,254)
        result=m.call(images.source.entries['ns_begin'],count=12000000)
        if prior:
            assert result==2 and m.state()['native_only']==1
            assert m.read32(0x111D80+28)==5
        else:
            assert result==m.state()['epoch']==m.state()['serial']==0
            assert m.state()['source_collected']==2
            assert m.state()['source_lease']==lease
            assert m.call(images.commit.entries['nc_collector_mask'],0)==0
            m.write32(0x111D00+88,4)  # declared full-parent return
            assert m.call('nl_source_drained',0)==0
            assert m.call(images.source.entries['ns_collector_return'])==1
            assert m.state()['source_collected']==0
            assert m.state()['source_lease']==m.read32(0x111E80+56)==0
            assert m.call('nl_source_try',0x1358)==lease+1


def rejected_children_at_declared_parent_return(fixture,*,include_companion=False):
    """Real queue rejection; parent-return word is an explicit API fixture.

    This helper does not claim the complete original parent executed. No
    RETURNED, stage result, prepared flag or worker-success value is supplied.
    """
    _,images,_=fixture
    m=machine(fixture)
    real_parent_entry(m,images,include_companion=include_companion)
    m.write32(0x1733C88+0x964,249)
    a,u=m.a,m.u
    u.reg_write(a.UC_ARM_REG_R6,0x1733C88)
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    u.emu_start(0x4D9C91,0x4D9CA2,count=12000000)
    epoch=m.state()['epoch']
    assert epoch
    m.reject={1,2}
    m.enqueue(0);m.enqueue(1)
    m.call('nl_dispatch_end',epoch)
    assert m.state()['gamma']==m.state()['colour']==5
    assert m.state()['failed']==1
    assert m.call(images.source.entries['ns_recovery_quiescent'],epoch)==0
    m.write32(0x111D00+88,4)  # declared parent-return boundary, not a native-body claim
    assert m.call(images.source.entries['ns_recovery_quiescent'],epoch)==int(not include_companion)
    m.reject=set()
    return m,epoch


def scheduler_receive(m,record,queue):
    """Original receive/PMF invocation, using a separate authored task stack."""
    a,u=m.a,m.u
    m.receiver=True;m.delivered=False;m.incoming=[record]
    u.reg_write(a.UC_ARM_REG_R0,queue)
    u.reg_write(a.UC_ARM_REG_SP,0x300BE000)
    u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
    u.emu_start(0x510241,0x300EF000,count=16000000)
    m.receiver=False
    assert u.reg_read(a.UC_ARM_REG_PC)==0x510266, hex(u.reg_read(a.UC_ARM_REG_PC))


@pytest.mark.parametrize('index',range(13))
def test_recovery_checks_all_thirteen_original_busy_slots(fixture,index):
    _,images,_=fixture
    m,epoch=rejected_children_at_declared_parent_return(fixture)
    m.write32(0x1A695CC+4*index,1)
    before=len(m.records)
    assert m.call(images.recovery.entries['nq_pump'])==0
    assert len(m.records)==before and m.state()['epoch']==epoch
    assert m.state()['recovery_queued_epoch']==0


def test_recovery_queue_rejection_retry_and_real_child_resubmission(fixture):
    _,images,_=fixture
    m,epoch=rejected_children_at_declared_parent_return(fixture)
    before=len(m.records)
    m.reject={10}
    assert m.call(images.recovery.entries['nq_pump'])==0
    assert len(m.records)==before and m.state()['recovery_queued_epoch']==0
    assert m.state()['epoch']==epoch
    m.reject=set()
    assert m.call(images.recovery.entries['nq_pump'])==1
    request=m.records[-1]
    words=struct.unpack('<7I',request[1])
    assert request[0]==10 and words[0]==0x870A91
    assert words[2]==images.recovery.entries['nq_restart']|1 and words[5]==epoch
    assert m.call(images.recovery.entries['nq_pump'])==0  # one queued callback per epoch
    scheduler_receive(m,request,0x1A69478)
    state=m.state()
    assert state['epoch']==epoch+1 and state['source_epoch']==epoch+1
    assert state['native_only']==1 and state['gamma']==state['colour']==2
    assert state['dispatch_open']==state['recovery_queued_epoch']==0
    assert state['source_lease']==1 and state['source_phase']==4
    assert [handle for handle,_ in m.records[-2:]]==[1,2]
    for _,raw in m.records[-2:]:
        assert struct.unpack('<7I',raw)[5]==epoch+1
    assert not any(x['kind']=='real_worker_entry' for x in m.events)
    # A duplicate old queue record cannot modify the admitted replacement.
    before=bytes(m.u.mem_read(0x111D00,128));count=len(m.records)
    scheduler_receive(m,request,0x1A69478)
    assert bytes(m.u.mem_read(0x111D00,128))==before and len(m.records)==count
    assert m.call(images.recovery.entries['nq_pump'])==0  # actual callbacks remain pending


def test_failed_native_replacement_is_not_requeued_without_new_source(fixture):
    _,images,_=fixture
    m,epoch=rejected_children_at_declared_parent_return(fixture)
    assert m.call(images.recovery.entries['nq_pump'])==1
    request=m.records[-1]
    m.reject={1,2}  # real native child enqueue rejection, not worker completion
    scheduler_receive(m,request,0x1A69478)
    state=m.state()
    assert state['epoch']==epoch+1 and state['native_only']==1
    assert state['gamma']==state['colour']==5 and state['failed']==1
    assert state['source_lease']==1
    before=len(m.records)
    assert m.call(images.recovery.entries['nq_pump'])==1
    discard=m.records[-1]
    assert discard[0]==10 and struct.unpack('<7I',discard[1])[5]==epoch+1
    for _ in range(3):
        assert m.call(images.recovery.entries['nq_pump'])==0
    assert len(m.records)==before+1 and m.state()['recovery_queued_epoch']==epoch+1
    scheduler_receive(m,discard,0x1A69478)
    assert len(m.records)==before+1 and m.state()['epoch']==m.state()['recovery_queued_epoch']==0
    assert m.state()['source_lease']==1 and m.state()['recovery_pending']==1
    assert m.call(images.source.entries['ns_collector_return'])==1
    assert m.state()['source_lease']==m.call(images.publication.entries['np_source_active'])==0
    assert m.call(images.commit.entries['nc_collector_mask'],0)==12
    assert m.call('nl_source_try',0x1358)==2
    assert m.call(images.publication.entries['np_source_try'],2)==1
    assert m.call('nl_admit_mode',0x1357,0)==epoch+2
    assert m.state()['native_only']==1
    assert struct.unpack('<5I',m.u.mem_read(0x111D80+92,20))==(0,0,0,0,0)


def test_pending_and_running_companion_prevent_discard(fixture):
    from unicorn import UC_HOOK_CODE
    _,images,_=fixture
    m,epoch=rejected_children_at_declared_parent_return(fixture,include_companion=True)
    assert m.state()['source_aux']==1
    companion=m.records[1]
    assert struct.unpack('<7I',companion[1])==(images.lifecycle.entries['nl_aux_return']|1,
        0,0x4DA0D9,0,0,0x135703,1)
    assert m.call(images.recovery.entries['nq_pump'])==0
    a,u=m.a,m.u
    def stop(cpu,pc,size,unused):cpu.emu_stop()
    u.hook_add(UC_HOOK_CODE,stop,begin=0x4DA0D8,end=0x4DA0D8)
    m.receiver=True;m.delivered=False;m.incoming=[companion]
    u.reg_write(a.UC_ARM_REG_R0,0x1A69478)
    u.reg_write(a.UC_ARM_REG_SP,0x300BE000)
    u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
    u.emu_start(0x510241,0x300EF000,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4DA0D8
    assert u.reg_read(a.UC_ARM_REG_R0)==0x135703
    assert m.state()['source_aux']==0x100
    assert m.call(images.recovery.entries['nq_pump'])==0
    assert m.state()['epoch']==epoch


@pytest.mark.parametrize('condition',('collector','writer','wrong_source','wrong_magic'))
def test_recovery_keeps_foreign_ownership_and_boot_identity(fixture,condition):
    _,images,_=fixture
    m,epoch=rejected_children_at_declared_parent_return(fixture)
    if condition=='collector':
        assert m.call(images.publication.entries['np_collector_enter'])==1
    elif condition=='writer':
        assert m.call(images.publication.entries['np_write_try'],epoch)
    elif condition=='wrong_source':
        m.write32(0x111E80+56,99)  # explicit corrupted-ownership negative input
    else:
        m.write32(0x111D00,0)
    before=len(m.records)
    assert m.call(images.recovery.entries['nq_pump'])==0
    assert len(m.records)==before and m.state()['epoch']==epoch


def test_recovery_gap_rejects_policy_overlap(fixture):
    from dataclasses import replace
    from tools.native_recipe.cp_workers_recovery import build_recovery
    _,i,_=fixture
    broken=replace(i.policy,code=i.policy.code+bytes(0x20))
    with pytest.raises(ValueError,match='overlaps'):
        build_recovery(i.lifecycle,i.commit,broken,i.source)


def test_source_bound_original_parent_slices_feed_both_complete_workers(fixture):
    """The full parent is deliberately still paused, so publication stays held."""
    from types import SimpleNamespace
    from tools.native_recipe.cp_bundle import build_bundle
    from tools.native_recipe.cp_gamma_worker_probe import GammaWorkerMachine
    from tools.native_recipe.cp_workers_probe import install_candidate
    from tools.native_recipe.cp_workers_services import ColourBufferService
    cp,_,_=fixture
    bundle=build_bundle(cp,schedule=True)
    images=SimpleNamespace(**bundle.images)
    m=GammaWorkerMachine(cp,images.lifecycle)
    # Separate authored task stacks. Pausing one task must not let another
    # task overwrite its native stack frames before the real resume.
    m.colour_stack_top=0x300DE000
    for offset,raw in bundle.fragments.items():
        m.u.mem_write(CP_BASE+offset,raw)
    m.prepare_inner_route()
    m.warmup()
    service=ColourBufferService(m)
    service.initialize_native()
    assert install_candidate(m,images,images.absolute,admit=False) is None
    assert m.state()['epoch']==0
    lease=real_parent_entry(m,images)
    a,u=m.a,m.u
    u.reg_write(a.UC_ARM_REG_R6,0x1733C88)
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    u.emu_start(0x4D9C91,0x4D9CA2,count=12000000)
    epoch=m.state()['epoch']
    assert epoch and m.state()['source_epoch']==epoch
    assert m.read32(0x172EC00+0x19AC)==0  # declared native dispatch eligibility input
    previous=len(m.records)
    for start,stop in ((0x4D9CA2,0x4D9CE4),(0x4D9D68,0x4D9DAA)):
        u.reg_write(a.UC_ARM_REG_R0,0)
        u.reg_write(a.UC_ARM_REG_R4,0x19AC)
        u.reg_write(a.UC_ARM_REG_R5,0x172EC00)
        u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
        u.emu_start(start|1,stop,count=200000)
        assert u.reg_read(a.UC_ARM_REG_PC)==stop
    assert [handle for handle,_ in m.records[previous:]]==[1,2]
    m.call('nl_dispatch_end',epoch)  # explicit API boundary; not a full-parent return
    assert m.receive(m.records[previous],pause_at=0x351788)
    assert m.state()['gamma']==3
    assert not m.receive(m.records[previous+1])
    assert m.state()['colour']==4 and m.state()['gamma']==3
    before=bytes(u.mem_read(0x1733C88,0xE18))
    m.call(0x4D6CB4,0x1358,count=400000)
    assert bytes(u.mem_read(0x1733C88,0xE18))==before
    assert m.state()['source_lease']==lease and m.state()['source_pending_tick']==0x1358
    assert m.state()['failed']==0  # a later IRQ does not cancel a progressing generation
    m.resume()
    assert m.state()['gamma']==m.state()['colour']==4
    assert m.call('nl_pair_returned',epoch)==1
    statuses=struct.unpack('<5I',u.mem_read(0x111D80+92,20))
    assert statuses==(1,1,0,1,1)
    assert m.read32(0x111D80+20)==0
    assert m.gamma_counts['0x351780']==1 and m.gamma_counts['0x42be40']==1
    # These raw residual/stage receipts do not attest the expanded upload
    # buffer, a full parent callback, either collector body, or hardware.
    assert m.state()['source_phase']==3
    assert m.call(images.commit.entries['nc_collector_mask'],0)==12
    assert m.call(images.source.entries['ns_collector_return'])==0
    assert m.state()['source_lease']==lease
