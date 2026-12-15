"""Original one-shot programming, callback expiry and timer re-entry queue."""
import os
from pathlib import Path
import struct
import pytest

from tools.native_recipe.cp_kernel_probe import NativeKernelFixture
from tools.native_recipe.cp_lifecycle import build_lifecycle,initial_state
from tools.native_recipe.cp_lifecycle_probe import LifecycleMachine
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
from tools.native_recipe.cp_workers_timer import build_timer,timer_patches,STATE_VA

TIMER=0x17A7638
STACK=0x300FC000
QUEUE=0x1A69478
OWNER=0x173DD98


@pytest.fixture(scope='module')
def fragments():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:pytest.skip('Set A7CR_NATIVE_CP_SOURCE to the pinned offline CP')
    cp=Path(path).read_bytes()
    life=build_lifecycle(source_guard=True)
    timer=build_timer(life)
    patches={life.base-CP_BASE:life.code,life.state-CP_BASE:initial_state(),
             **timer_patches(cp,timer)}
    return cp,life,timer,patches


def setup_timer(fragments,*,legacy=False):
    cp,life,timer,patches=fragments
    m=LifecycleMachine(cp,life,patches=patches)
    kernel=NativeKernelFixture(m.u)
    kernel.initialize();kernel.enable_task_context();kernel.initialize_events()
    # Storage-only comparator MMIO, authored index 1 timer descriptor and
    # first periodic count. Expiry is invoked explicitly, not by a fake IRQ.
    assert m.read32(0xD72460)==0xF4830000
    m.u.mem_map(0xF4830000,4096)
    m.write32(TIMER,0);m.write32(TIMER+4,1)
    m.write32(OWNER,0x172EC00)
    m.write32(OWNER+12,0x30002000);m.write32(OWNER+0x2C,0x30004000)
    m.write32(0x30002000+0x3C,1)
    m.write32(0x1A695A0,1);m.write32(0x1A6959C,1);m.write32(0x110F4DC,0)
    for off in (0x14,0x18):m.write32(QUEUE+off,10)
    if legacy:
        m.write32(life.state+108,1)  # explicitly classified zero-pack boundary
    else:
        assert m.call('nl_source_try',0x1357)==1
        m.write32(life.state+120,1)  # actual source IRQ open boundary
    a,u=m.a,m.u
    u.reg_write(a.UC_ARM_REG_SP,STACK);u.reg_write(a.UC_ARM_REG_R6,OWNER)
    u.reg_write(a.UC_ARM_REG_R5,0);m.write32(STACK+0x14,234)
    u.emu_start(0x4D72A9,0x4D72EA,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x4D72EA
    m.write32(life.state+120,0)
    assert m.read32(TIMER+8)==234 and m.read32(TIMER+20)==0x4DC615
    assert m.read32(TIMER+12)==(0x63728D if legacy else timer.entries['nt_expire']|1)
    return m


def test_real_timer_arm_rearm_and_companion_drain(fragments):
    from unicorn import UC_HOOK_CODE
    m=setup_timer(fragments);timer=fragments[2]
    original=bytes(m.u.mem_read(TIMER,32));entered=[]
    def trace(u,pc,size,data):
        if pc in (0x4DC614,0x4DA0D8,0x4DB378,0x4DB7CC):
            entered.append(pc)
            assert m.state()['source_aux']&0x80000000
            assert not m.state()['lock']
    m.u.hook_add(UC_HOOK_CODE,trace)
    assert m.call(0x7A78EE,TIMER,count=300000)==1
    assert entered==[0x4DC614]
    assert m.read32(STATE_VA+8)==2 and m.read32(TIMER+28)==2
    assert m.read32(STATE_VA+24)==7 and m.read32(STATE_VA+28)==0
    assert [struct.unpack('<7I',raw) for _,raw in m.records]==[
        (timer.entries['nt_job']|1,0,target,i,0,0x135701,1)
        for i,target in enumerate((0x4DA0D9,0x4DB379,0x4DB7CD))]
    assert m.call('nl_source_rejected_end',1)==0
    # Duplicate expiry from arm 1 cannot consume current arm 2.
    m.u.mem_write(0x30008000,original)
    m.call(0x7A78EE,0x30008000,count=300000)
    assert entered==[0x4DC614] and m.read32(STATE_VA+8)==2
    # Stale packed native request exercises the original refusal paths,
    # including logging, through the real receiver and PMF instructions.
    m.write32(m.read32(OWNER+4),0x1358)
    for index,record in enumerate(m.records[:3]):
        receive_scheduler(m,record,QUEUE)
        assert m.read32(STATE_VA+24)==(6,4,0)[index]
        assert bool(m.state()['source_aux'])==(index<2)
    assert entered==[0x4DC614,0x4DA0D8,0x4DB378,0x4DB7CC]
    receive_scheduler(m,m.records[0],QUEUE)
    assert len(entered)==4
    # A future arm from a released source cannot enter a newer source.
    assert m.call('nl_source_rejected_end',1)==1
    assert m.call('nl_source_try',0x1359)==2
    m.call(0x7A78EE,TIMER,count=300000)
    assert len(entered)==4 and m.state()['source_aux']==0
    assert m.read32(STATE_VA+32)==3


@pytest.mark.parametrize('legacy',(False,True))
def test_timer_transport_rejects_without_new_work(fragments,legacy):
    m=setup_timer(fragments,legacy=legacy)
    m.reject={10}
    assert m.call(0x7A78EE,TIMER,count=300000)==1
    sends=[struct.unpack('<7I',bytes.fromhex(e['record']))
           for e in m.events if e['kind']=='native_send']
    assert [words[2] for words in sends]==[0x4DA0D9,0x4DB379,0x4DB7CD]
    assert not m.records and not m.state()['source_aux']
    assert m.read32(STATE_VA+24)==m.read32(STATE_VA+28)==0
    if legacy:
        assert all(words[0]==0x870A91 and not words[6] for words in sends)
        assert not any(m.u.mem_read(STATE_VA,0x70))
    else:
        assert all(words[6]==1 for words in sends)
        assert m.read32(STATE_VA+36)==3
        assert m.read32(STATE_VA+40)==m.read32(STATE_VA+44)==1


def test_expiry_cannot_enter_after_release_handshake_starts(fragments):
    m=setup_timer(fragments)
    # Authored parent-return boundary for a cold, unadmitted source. Once
    # its collector starts the release handshake, even a matching lease
    # cannot start new work between the publication and lifecycle releases.
    m.write32(fragments[1].state+88,4)
    assert m.call('nl_source_drained',1)==1
    assert m.state()['source_collected']&4
    assert m.call(0x7A78EE,TIMER,count=300000)==1
    assert m.read32(STATE_VA+32)==1 and m.read32(STATE_VA+40)==0
    assert not m.records and m.state()['source_aux']==0
