"""Real Gamma, collector-mask and prepared-merge negative controls.

These tests construct scheduler boundaries. They do not replace a full native
worker with a return stub or claim full asynchronous publication acceptance.
"""
import os
from pathlib import Path

import pytest

from tools.native_recipe.cp_commit import (STATE_VA,STATE_BYTES,MASK_STORE,
    PREPARED_GATE,GAMMA_ENTRY,commit_patches)
from tools.native_recipe.cp_commit_probe import CommitMachine,build_images
from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
from tools.native_recipe.cp_pack import CP_BASE


@pytest.fixture(scope='module')
def source():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Set A7CR_NATIVE_CP_SOURCE to pinned CP; no device is read')
    return Path(path).read_bytes(),build_images()


@pytest.mark.parametrize('domain',(0,1))
@pytest.mark.parametrize('slot',range(6))
def test_complete_original_gamma_with_actual_generation_callback(source,domain,slot):
    cp,images=source
    actual=CommitMachine(cp,images,4,slot)
    actual.admit();actual.model_worker_boundary(0)
    output,result=actual.gamma(domain)
    native=CommitMachine(cp,images,0,slot,gamma=False)
    native.u.mem_write(GAMMA_ENTRY,cp[GAMMA_ENTRY-CP_BASE:GAMMA_ENTRY-CP_BASE+4])
    expected,expected_result=native.gamma(domain)
    assert result==expected_result
    assert output!=expected
    assert actual.statuses()==[0,0,0,1,0]
    assert actual.read32(STATE_VA+20)==0
    assert actual.invoke('nc_collector_mask',0)==12


@pytest.mark.parametrize('mode',(0,1,2,3))
@pytest.mark.parametrize('domain',(0,1))
def test_zero_invalid_and_non_native_pack_keep_original_gamma(source,mode,domain):
    cp,images=source
    actual=CommitMachine(cp,images,mode)
    actual.admit();actual.model_worker_boundary(0)
    output,result=actual.gamma(domain)
    native=CommitMachine(cp,images,mode,gamma=False)
    native.u.mem_write(GAMMA_ENTRY,cp[GAMMA_ENTRY-CP_BASE:GAMMA_ENTRY-CP_BASE+4])
    expected,expected_result=native.gamma(domain)
    assert (output,result)==(expected,expected_result)
    assert actual.statuses()==[0,0,0,6,0]


@pytest.mark.parametrize('debug',(0,0x80,0x81,0x82,0x83))
def test_actual_prepared_instructions_cannot_debug_bypass_pending_pair(source,debug):
    from unicorn.arm_const import (UC_ARM_REG_R7,UC_ARM_REG_R9,UC_ARM_REG_R11,
        UC_ARM_REG_SP,UC_ARM_REG_PC)
    cp,images=source
    m=CommitMachine(cp,images)
    m.admit()
    m.write32(m.owner+12,0x172EC00+0xE18)
    m.write32(0x172EC00+0x19AC,m.invoke('nc_collector_mask',0))
    persistent=0x2018BD8
    m.u.mem_write(persistent,b'\xA5'*0x1350)
    m.u.mem_write(0x2012838,b'\x5A'*0x1350)
    m.u.mem_write(0x1AD2E99,bytes([debug]))
    for reg,value in ((UC_ARM_REG_R7,m.stack+0x100),(UC_ARM_REG_R9,m.owner),
                      (UC_ARM_REG_R11,persistent),(UC_ARM_REG_SP,m.stack)):
        m.u.reg_write(reg,value)
    # Begin at the actual established-frame prefix; stop before its epilogue.
    m.u.emu_start(0x89D9E9,0x89DC7C,count=100000)
    assert m.u.reg_read(UC_ARM_REG_PC)==0x89DC7C
    assert bytes(m.u.mem_read(persistent,0xF4C))==b'\xA5'*0xF4C
    assert m.u.mem_read(persistent+0x1309,1)==b'\x01'


@pytest.mark.parametrize('busy',(0,1,4,8,12,0x1000,0xFFFFFFFF))
def test_actual_collector_store_retains_native_bits_and_flags(source,busy):
    from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R11,
        UC_ARM_REG_SP,UC_ARM_REG_CPSR,UC_ARM_REG_PC)
    cp,images=source
    m=CommitMachine(cp,images)
    m.admit()
    cpsr=(m.u.reg_read(UC_ARM_REG_CPSR)&0x0FFFFFFF)|0xA0000000
    for reg,value in ((UC_ARM_REG_CPSR,cpsr),(UC_ARM_REG_R0,busy),(UC_ARM_REG_R1,0x19AC),
                      (UC_ARM_REG_R11,0x172EC00),(UC_ARM_REG_SP,m.stack),
                      ):
        m.u.reg_write(reg,value)
    m.u.emu_start(MASK_STORE|1,MASK_STORE+4,count=100000)
    assert m.u.reg_read(UC_ARM_REG_PC)==MASK_STORE+4
    assert m.read32(0x172EC00+0x19AC)==busy|12
    assert m.u.reg_read(UC_ARM_REG_CPSR)&0xF8000000==cpsr&0xF8000000
    assert m.u.reg_read(UC_ARM_REG_SP)==m.stack


def test_commit_allocation_and_pinned_fragments(source):
    cp,images=source
    image=images.commit
    patches=commit_patches(cp,image)
    assert STATE_BYTES==256 and STATE_VA+STATE_BYTES<=0x112000
    assert image.base+len(image.code)<=images.residual.base
    assert set(patches)=={image.base-CP_BASE,STATE_VA-CP_BASE,MASK_STORE-CP_BASE,
                         PREPARED_GATE-CP_BASE,GAMMA_ENTRY-CP_BASE}
    assert images.residual.base+len(images.residual.code)<=0x128000
    broken=bytearray(cp);broken[MASK_STORE-CP_BASE]^=1
    with pytest.raises(ValueError): commit_patches(bytes(broken),image)


@pytest.mark.parametrize('boundary',('claimed','reset','classified','claimed_stale_epoch'))
def test_initialization_claim_blocks_real_interleaved_begin_and_discard(source,boundary):
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,
        UC_ARM_REG_R3,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC)
    cp,images=source
    m=CommitMachine(cp,images)
    m.epoch=m.invoke('nl_admit',0x1729)
    assert m.epoch
    m.write32(STATE_VA,0x31434E41)
    m.write32(STATE_VA+4,777)
    m.write32(STATE_VA+16,3)  # an older published generation
    baseline=bytes(range(32))
    m.u.mem_write(STATE_VA+192,baseline)
    original=bytes(m.u.mem_read(STATE_VA,256))
    stopped=[]
    def pause(cpu,address,size,unused):
        if m.read32(STATE_VA+16)!=5:
            return
        magic=m.read32(STATE_VA)
        reached=(boundary.startswith('claimed') and magic==0x31434E41
                 or boundary=='reset' and magic==0
                 or boundary=='classified' and m.read32(STATE_VA+32)==4)
        if reached:
            stopped.append(address)
            cpu.emu_stop()
    handle=m.u.hook_add(UC_HOOK_CODE,pause)
    for reg,value in ((UC_ARM_REG_R0,m.owner),(UC_ARM_REG_R1,m.epoch),
                      (UC_ARM_REG_R2,m.slot),(UC_ARM_REG_R3,m.snapshot),
                      (UC_ARM_REG_SP,m.stack),(UC_ARM_REG_LR,m.stop|1)):
        m.u.reg_write(reg,value)
    m.u.emu_start(images.commit.entries['nc_begin']|1,m.stop,count=12000000)
    m.u.hook_del(handle)
    assert len(stopped)==1 and m.read32(STATE_VA+16)==5
    suspended=m.u.context_save()
    before=bytes(m.u.mem_read(STATE_VA,256))
    first_stack=m.stack
    m.stack-=0x4000  # the competing task owns a separate stack
    try:
        if boundary=='claimed_stale_epoch':
            m.invoke('nl_dispatch_end',m.epoch)
            assert m.invoke('nl_retire',m.epoch)==1
            m.epoch=m.invoke('nl_admit',0x1729)
            assert m.epoch==2
        assert m.invoke('nc_begin',m.owner,m.epoch,m.slot,m.snapshot)==0
        assert m.invoke('nc_discard',m.epoch)==0
    finally:
        m.stack=first_stack
    assert bytes(m.u.mem_read(STATE_VA,256))==before
    m.u.context_restore(suspended)
    m.u.emu_start(stopped[0]|1,m.stop,count=12000000)
    assert m.u.reg_read(UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(UC_ARM_REG_SP)==m.stack
    if boundary=='claimed_stale_epoch':
        assert m.u.reg_read(UC_ARM_REG_R0)==0
        assert bytes(m.u.mem_read(STATE_VA,256))==original
        assert m.invoke('nc_begin',m.owner,m.epoch,m.slot,m.snapshot)==4
        assert bytes(m.u.mem_read(STATE_VA+192,32))==baseline
        return
    assert m.u.reg_read(UC_ARM_REG_R0)==4
    assert m.read32(STATE_VA+16)==1
    assert m.statuses()==[0]*5
    assert bytes(m.u.mem_read(STATE_VA+192,32))==baseline


def test_rejected_discard_restores_phase_without_touching_published_baseline(source):
    cp,images=source
    m=CommitMachine(cp,images)
    m.admit()
    m.u.mem_write(STATE_VA+192,b'\xA5'*32)
    before=bytes(m.u.mem_read(STATE_VA,256))
    assert m.invoke('nc_discard',m.epoch+1)==0
    assert bytes(m.u.mem_read(STATE_VA,256))==before


def test_collector_cannot_publish_a_new_epoch_using_old_component_checks(source):
    from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
    from tools.native_recipe.cp_absolute import build_absolute
    cp,images=source
    m=CommitMachine(cp,images)
    absolute=build_absolute(cp,images.commit.entries['nc_absolute_acquire'])
    m.u.mem_write(absolute.base,absolute.code)
    m.write32(m.context+8,0x30007000)
    m.u.mem_write(0x179176C,b'\0')
    m.u.mem_write(0x1A9D964+0x30,bytes(8))
    m.admit();m.model_worker_boundary(1)
    m.call(absolute.entries['matrix'],0x30006000,7,m.context,0)
    m.call(absolute.entries['primary_cc1'],0x30006000,0,m.context,0)
    m.residual()
    m.model_worker_boundary(0);m.gamma()
    assert m.statuses()==[1,1,0,1,1]  # every status came from an actual consumer
    # Only scheduler/collector-entry boundaries are constructed. This is not
    # evidence that either full asynchronous worker produced these buffers.
    m.model_worker_boundary(0,4);m.model_worker_boundary(1,4)
    m.invoke('nl_dispatch_end',m.epoch)
    m.u.mem_write(0x2012838+0x5D,b'\x01')
    image=images.commit
    start=image.entries['nc_collector_mask']
    instructions=Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(image.code[start-image.base:],start)
    pause_at=next(i.address for i in instructions if i.mnemonic=='ldrex')
    stopped=[]
    def pause(cpu,address,size,unused):
        stopped.append(address);cpu.emu_stop()
    handle=m.u.hook_add(UC_HOOK_CODE,pause,begin=pause_at,end=pause_at)
    for reg,value in ((UC_ARM_REG_R0,0),(UC_ARM_REG_SP,m.stack),(UC_ARM_REG_LR,m.stop|1)):
        m.u.reg_write(reg,value)
    m.u.emu_start(start|1,m.stop,count=12000000)
    m.u.hook_del(handle)
    assert stopped==[pause_at] and m.read32(STATE_VA+16)==1
    suspended=m.u.context_save()
    first_stack=m.stack;m.stack-=0x4000
    try:
        assert m.invoke('nc_discard',m.epoch)==1
        assert m.invoke('nl_retire',m.epoch)==1
        m.epoch=m.invoke('nl_admit',0x1729)
        assert m.epoch==2
        assert m.invoke('nc_begin',m.owner,m.epoch,m.slot,m.snapshot)==4
    finally:
        m.stack=first_stack
    assert m.statuses()==[0]*5
    m.u.context_restore(suspended)
    m.u.emu_start(pause_at|1,m.stop,count=12000000)
    assert m.u.reg_read(UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(UC_ARM_REG_SP)==m.stack
    assert m.u.reg_read(UC_ARM_REG_R0)==12
    assert m.read32(STATE_VA+4)==2 and m.read32(STATE_VA+16)==1
    assert m.read32(STATE_VA+20)==40
    assert m.u.mem_read(0x1ACC337,1)==b'\0'
    assert m.u.mem_read(0x1AD32CD,1)==b'\0'


def test_complete_original_collector_waits_for_reader_then_retries_without_stage_resets(source):
    from tools.native_recipe.cp_commit_collector_probe import prepare,reader_drain
    cp,_=source
    machine,images,fixture=prepare(cp)
    assert fixture['stages']==[1,1,0,1,1]
    assert fixture['parent_or_timer_executed'] is False
    result=reader_drain(machine,images)
    assert result['first']['original_calls']['0x89d9cc']==1
    assert result['retry']['original_calls']['0x89d9cc']==1
    # The complete original callback, including work after event-2B/40,
    # returned its collector registration on both attempts.
    assert result['first']['publication_words'][15]==0
    assert result['retry']['publication_words'][15]==0
