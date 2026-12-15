"""Full original parent and joint frame consumers on declared CP fixtures."""
import os
from pathlib import Path
import struct
from types import SimpleNamespace
import pytest

from tools.native_recipe.cp_bundle import build_bundle
from tools.native_recipe.cp_joint_frames_probe import (JointFrames,OWNER,MODE,DST,
                                                       compact_expansion_oracle)
from tools.native_recipe.cp_workers_parent_probe import ParentMachine,run_parent
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler


@pytest.fixture(scope='module')
def linked():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned offline CP')
    cp=Path(path).read_bytes()
    return cp,build_bundle(cp,frames=True)


@pytest.mark.parametrize('isolated',(True,False))
def test_actual_parent_to_linked_workers_and_frame(linked,isolated):
    cp,bundle=linked
    j=JointFrames(cp,bundle,machine_factory=ParentMachine)
    m=j.machine;images=SimpleNamespace(**j.images)
    assert 'timer' in j.images
    m.fixture['slot']=5
    for off in (0x14,0x18):m.write32(0x1A694F8+off,12)
    report=run_parent(m,images,{},isolate_recipe=isolated,domain_match=isolated)
    assert report['complete_parent_returned'] and not report['error'],report['error']
    assert report['final_marker']==254 and m.read32(0x111D80+28)==5
    assert report['native_points']=={hex(pc):1 for pc in
        (0x4D76A4,0x4D7802,0x4D9B7E,0x4D9C90,0x4D9CA2,0x4D9D68,0x4DA03E)}
    assert m.state()['source_phase']==4 and not m.state()['native_only']
    assert not m.state()['dispatch_open']
    jobs=[record for record in m.records[-report['queue_records']:] if record[0] in (1,2)]
    assert len(jobs)==2
    assert not m.receive(jobs[0])
    assert not m.receive(jobs[1])
    assert m.state()['gamma']==m.state()['colour']==4
    stages=struct.unpack('<5I',m.u.mem_read(0x111D80+92,20))
    if not isolated:
        # Domain mismatch, actual Gamma skip and other native transports
        # still pending. Neither worker return is a whole-source drain.
        assert stages==(1,1,0,0,1)
        assert report['queue_records']==10 and m.state()['source_aux']==1
        assert m.call(images.recovery.entries['nq_pump'])==0
        assert m.call(images.source.entries['ns_collector_return'])==0
        assert m.state()['source_lease']==m.state()['epoch']==1
        assert m.read32(0x111E80+52)==0
        return
    # Primary queue slice and six negative non-recipe transport inputs.
    # Only the two recipe jobs were pending at actual parent return.
    assert report['native_busy']==[0,0,1,1]+9*[0]
    assert stages==(1,1,0,1,1)
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    m.call(0x4D6CB4,0x1358,count=400000)
    assert m.records[-1][0]==12
    receive_scheduler(m,m.records[-1],0x1A694F8)
    assert m.read32(0x111D80+228)==3
    assert m.state()['epoch']==m.state()['source_lease']==0
    assert m.read32(0x111E80+52)==1
    m.kernel.call(0x749C94,j.first_frame+DST,OWNER,MODE,0)
    expected=compact_expansion_oracle(cp,j.grids[5])
    j.frames.append((j.first_frame,1,expected,m.read32(j.first_frame+0x33F4)))
    j.verify_retained()


def test_matching_domain_cannot_publish_during_real_companion_work(linked):
    cp, bundle = linked
    joint = JointFrames(cp, bundle, machine_factory=ParentMachine)
    m, images = joint.machine, SimpleNamespace(**joint.images)
    m.fixture['slot'] = 5
    for offset in (0x14, 0x18):
        m.write32(0x1A694F8+offset, 12)
    report = run_parent(m, images, {}, isolate_recipe=False, domain_match=True)
    assert report['complete_parent_returned'] and not report['error']
    jobs = [record for record in m.records[-report['queue_records']:] if record[0] in (1,2)]
    assert len(jobs) == 2 and m.state()['source_aux']
    for job in jobs:
        assert not m.receive(job)
    assert struct.unpack('<5I',m.u.mem_read(0x111D80+92,20)) == (1,1,0,1,1)
    assert m.state()['gamma'] == m.state()['colour'] == 4
    epoch = m.state()['epoch']
    assert epoch and m.call(images.lifecycle.entries['nl_publication_seal'], epoch) == 0
    # Even an early main collector observing busy=0 cannot advance either
    # selector across a second task queue's live lease.
    assert m.call(images.commit.entries['nc_generation_ready'], epoch, 0) == 1
    assert m.call(images.commit.entries['nc_collector_mask'], 0) == 12
    assert m.state()['source_aux'] and m.state()['epoch'] == epoch
    assert m.read32(0x111D80+16) == 1 and not m.read32(0x111D80+20)
    assert m.selector() == m.gamma_selector() == 0
    assert not any(m.read32(0x111E80+i) for i in (12,16,24,52))


@pytest.mark.parametrize('stop,bits', [(0x4DD3AC,0), (0x4DD3B2,1), (0x4DD4BC,3)])
def test_late_cancel_keeps_readers_out_until_both_native_workers_publish(linked, stop, bits):
    """Cancel after the selector grant without forging any stage or return."""
    from unicorn import UC_HOOK_CODE
    cp, bundle = linked
    joint = JointFrames(cp,bundle,machine_factory=ParentMachine)
    m, images = joint.machine, SimpleNamespace(**joint.images)
    a, u = m.a, m.u
    m.fixture['slot'] = 5
    for offset in (0x14,0x18):
        m.write32(0x1A694F8+offset,12)
    report = run_parent(m,images,{},isolate_recipe=True,domain_match=True)
    assert report['complete_parent_returned'] and not report['error'],report['error']
    jobs = [record for record in m.records[-report['queue_records']:] if record[0] in (1,2)]
    assert len(jobs)==2
    for job in jobs:
        assert not m.receive(job)
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    m.call(0x4D6CB4,0x1358,count=400000)
    assert m.records[-1][0]==12
    hook = u.hook_add(UC_HOOK_CODE, lambda cpu,*args:cpu.emu_stop(), begin=stop,end=stop)
    m.receiver=True
    m.delivered=False
    m.incoming=[m.records[-1]]
    u.reg_write(a.UC_ARM_REG_R0,0x1A694F8)
    u.reg_write(a.UC_ARM_REG_SP,0x300BE000)
    u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
    u.emu_start(0x510241,0x300EF000,count=16000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==stop
    u.hook_del(hook)
    saved=u.context_save()
    commit, pub = 0x111D80, 0x111E80
    assert m.read32(commit+16)==2 and m.read32(commit+228)==bits
    assert m.read32(pub+12)==1 and m.read32(pub+60)==1
    assert m.call('nl_cancel',1)==1
    u.context_restore(saved)
    u.emu_start(stop|1,0x300EF000,count=16000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x510266
    m.receiver=False
    assert m.read32(commit+16)==1 and m.read32(commit+20)==41
    assert m.read32(commit+228)==bits
    assert m.read32(pub+76)==1 and not m.read32(pub+12) and not m.read32(pub+52)
    assert m.call(images.publication.entries['np_read_try'])==0
    assert m.call(images.publication.entries['np_write_try'],1)==0
    assert m.state()['epoch']==m.state()['source_lease']==1
    m.call(0x4D6CB4,0x1359,count=400000)
    assert m.records[-1][0]==10
    receive_scheduler(m,m.records[-1],0x1A69478)
    jobs=m.records[-2:]
    assert [h for h,_ in jobs]==[1,2]
    assert m.state()['epoch']==2 and m.state()['native_only']==1
    for job in jobs:
        assert not m.receive(job)
    assert struct.unpack('<5I',u.mem_read(commit+92,20))==(6,6,0,6,6)
    assert m.call(images.publication.entries['np_read_try'])==0
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    m.call(0x4D6CB4,0x135A,count=400000)
    assert m.records[-1][0]==12
    receive_scheduler(m,m.records[-1],0x1A694F8)
    assert m.state()['epoch']==m.state()['source_lease']==0
    assert not m.read32(pub+76) and m.read32(pub+52)==2
    assert m.read32(commit+228)==3 and m.read32(commit+16)==3
    assert m.call(images.publication.entries['np_read_try'])==1
    assert m.call(images.publication.entries['np_read_end'])==1
    m.kernel.call(0x749C94,joint.first_frame+DST,OWNER,MODE,0)
    expected=compact_expansion_oracle(cp,joint.native)
    joint.frames.append((joint.first_frame,2,expected,m.read32(joint.first_frame+0x33F4)))
    joint.verify_retained()
