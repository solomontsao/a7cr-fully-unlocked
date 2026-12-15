"""Actual native readiness/refusal instructions and software ownership only.

Successful readers stop at the original uploader entry. No uploader, worker,
event wait or MMIO completion is replaced with a success stub.
"""
import hashlib
import os
from pathlib import Path
import struct

import pytest

from tools.native_recipe.cp_pack import CP_BASE,CP_SHA256
from tools.native_recipe.cp_publication import (build_publication,publication_patches,
    STATE_VA,STATE_BYTES,CODE_LIMIT)

CALLERS=(0x4C30EC,0xB2B3C0,0xB2B892)


@pytest.fixture(scope='module')
def source():
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:pytest.skip('Set A7CR_NATIVE_CP_SOURCE; no camera is read')
    cp=Path(path).read_bytes()
    assert hashlib.sha256(cp).hexdigest()==CP_SHA256
    image=build_publication()
    return cp,image,publication_patches(cp,image)


class Machine:
    frame=0x30000000
    stack=0x3001F000
    stop=0x3001E000
    def __init__(self,source):
        from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB
        from unicorn.arm_const import UC_ARM_REG_CPSR
        self.cp,self.image,patches=source
        self.u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
        self.u.mem_map(0x100000,0x3000000)
        self.u.mem_map(self.frame,0x20000)
        self.u.mem_write(CP_BASE,self.cp)
        for at,raw in patches.items():self.u.mem_write(CP_BASE+at,raw)
        self.u.reg_write(UC_ARM_REG_CPSR,0x53)
        self.u.mem_write(self.frame+0x14AF,b'\x01'+bytes(71))
        self.u.mem_write(0x1A52758,bytes(72*64))
        self.u.mem_write(0x1A52758+5,b'\x01')

    def word(self,offset):
        return struct.unpack('<I',self.u.mem_read(STATE_VA+offset,4))[0]

    def put(self,offset,value):
        self.u.mem_write(STATE_VA+offset,struct.pack('<I',value))

    def call(self,address,*args,stop=None):
        from unicorn import arm_const as r
        saved=[getattr(r,'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
        values=[0x73740000+i*19 for i in range(8)]
        for reg,value in zip(saved,values):self.u.reg_write(reg,value)
        for i,value in enumerate(args):self.u.reg_write(getattr(r,'UC_ARM_REG_R'+str(i)),value)
        self.u.reg_write(r.UC_ARM_REG_SP,self.stack)
        self.u.reg_write(r.UC_ARM_REG_LR,self.stop|1)
        end=self.stop if stop is None else stop
        self.u.emu_start(address|1,end,count=1000000)
        assert self.u.reg_read(r.UC_ARM_REG_PC)==end
        if end!=0x4E2628:
            assert self.u.reg_read(r.UC_ARM_REG_SP)==self.stack
            assert [self.u.reg_read(reg) for reg in saved]==values
        return self.u.reg_read(r.UC_ARM_REG_R0)

    def invoke(self,name,*args):
        return self.call(self.image.entries[name],*args)


@pytest.mark.parametrize('caller',CALLERS)
@pytest.mark.parametrize('reason',('counter','not_ready','native_blocked','writer','writer_intent'))
def test_real_three_callers_use_original_frame_refusal(source,caller,reason):
    from unicorn import UC_HOOK_CODE
    m=Machine(source)
    if reason=='counter':m.u.mem_write(0x1A52758,b'\x01\0')
    elif reason=='not_ready':m.u.mem_write(0x1A52758+5,b'\0')
    elif reason=='native_blocked':m.u.mem_write(0x1A52758+4,b'\x01')
    elif reason=='writer':assert m.invoke('np_write_try',11)==1
    else:
        assert m.invoke('np_read_try')==1
        assert m.invoke('np_write_try',11)==0
    def forbidden(*unused):raise AssertionError('Refused frame reached the native uploader')
    m.u.hook_add(UC_HOOK_CODE,forbidden,begin=0x4E2628,end=0x4E2628)
    result=m.call(caller,m.frame,0,stop=caller+4)
    assert result==m.frame+0x14F7  # exact original failure-path r0
    assert m.u.mem_read(m.frame+0x14F7,1)==b'\x01'
    assert m.word(8)==int(reason=='writer_intent')
    assert m.word(12)==(11 if reason=='writer' else 0)


@pytest.mark.parametrize('caller',CALLERS)
def test_real_three_callers_hold_reader_at_actual_upload_entry(source,caller):
    from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_CPSR
    m=Machine(source)
    m.call(caller,m.frame,6,stop=0x4E2628)
    assert m.word(8)==1 and m.word(12)==0
    assert m.u.reg_read(UC_ARM_REG_R0)==m.frame
    assert m.u.reg_read(UC_ARM_REG_R1)==6
    assert not m.u.reg_read(UC_ARM_REG_CPSR)&0x80  # no IRQ lock spans native upload
    assert m.u.mem_read(m.frame+0x14F7,1)==b'\0'
    # The original uploader has not returned; no completion/acceptance is claimed.
    assert m.word(36)==0 and m.word(52)==0


def test_writer_intent_drains_existing_readers_without_spinning_or_revocation(source):
    m=Machine(source)
    assert m.invoke('np_read_try')==1 and m.invoke('np_read_try')==1
    assert m.invoke('np_write_try',11)==0 and m.word(24)==11
    assert m.invoke('np_read_try')==0
    assert m.invoke('np_cancel',12)==0
    assert m.invoke('np_read_end')==1 and m.word(8)==1
    assert m.invoke('np_write_try',11)==0
    assert m.invoke('np_read_end')==1
    ticket=m.invoke('np_write_try',11)
    assert ticket==1 and m.word(8)==0 and m.word(24)==0
    assert m.invoke('np_publication_active',0)==1
    assert m.invoke('np_publication_active',11)==1
    assert m.invoke('np_publication_active',12)==0
    assert m.invoke('np_cancel',11)==0
    assert m.invoke('np_read_try')==0
    assert m.invoke('np_write_end',12,ticket,1)==0
    assert m.invoke('np_write_end',11,ticket+1,1)==0
    assert m.word(12)==11 and m.word(52)==0
    assert m.invoke('np_write_end',11,ticket,1)==1
    assert m.word(52)==11 and m.invoke('np_read_try')==1


def test_cancelled_pending_generation_restores_reader_progress(source):
    m=Machine(source)
    assert m.invoke('np_read_try')==1
    assert m.invoke('np_write_try',21)==0
    assert m.invoke('np_cancel',21)==1
    assert m.invoke('np_read_try')==1
    assert m.invoke('np_read_end')==1 and m.invoke('np_read_end')==1
    ticket=m.invoke('np_write_try',22)
    assert ticket==1
    assert m.invoke('np_write_end',22,ticket,0)==1 and m.word(52)==0
    next_ticket=m.invoke('np_write_try',23)
    assert next_ticket==2
    assert m.invoke('np_write_end',22,ticket,1)==0 and m.word(12)==23


@pytest.mark.parametrize('cpsr,allowed',((0x53,1),(0xD3,1),(0x52,1),(0x51,0),(0x10,0)))
def test_short_state_lock_restores_control_and_refuses_fiq_user(source,cpsr,allowed):
    from unicorn.arm_const import UC_ARM_REG_CPSR
    m=Machine(source);m.u.reg_write(UC_ARM_REG_CPSR,cpsr)
    assert m.invoke('np_read_try')==allowed
    assert m.u.reg_read(UC_ARM_REG_CPSR)&0xDF==cpsr&0xDF
    assert m.word(4)==0 and m.word(8)==allowed


@pytest.mark.parametrize('kind,mask',tuple(enumerate((0x10101,0x101,0x101,0x10000,0x10101,1,0x10100))))
def test_original_frame_masks_are_preserved_without_forcing_missing_uploads(source,kind,mask):
    m=Machine(source)
    assert m.call(0x4E258C,kind)==mask


def test_actual_next_frame_flag_reset_does_not_clear_publication_ownership(source):
    from unicorn.arm_const import UC_ARM_REG_R5,UC_ARM_REG_R11,UC_ARM_REG_PC
    m=Machine(source)
    assert m.invoke('np_write_try',31)==1
    m.u.mem_write(m.frame+0x14F7,b'\x01')
    m.u.reg_write(UC_ARM_REG_R5,0)  # actual producer sets r5=0 at 4BE4FC
    m.u.reg_write(UC_ARM_REG_R11,m.frame)
    m.u.emu_start(0x4BE579,0x4BE580,count=4)
    assert m.u.reg_read(UC_ARM_REG_PC)==0x4BE580
    assert m.u.mem_read(m.frame+0x14F7,1)==b'\0'
    assert m.word(12)==31 and m.invoke('np_read_try')==0


def test_publication_state_and_patch_scope(source):
    cp,image,patches=source
    assert STATE_BYTES==80 and STATE_VA==0x111E80
    assert image.base+len(image.code)<=CODE_LIMIT
    assert set(patches)=={image.base-CP_BASE,STATE_VA-CP_BASE,
        *(at-CP_BASE for at in (0xB2BFBE,0xB2BFD0,0xB2BF30,0xB2BF68,0xB2BF48,0xB2BF98,0xB2BF90,0x42CF8A,
                               0x77194E,0x771964,0x75A11A,0x76D792,0x7600EA,0x749C94,0x749CDA))}
    assert all(not (at<=0x4E2628-CP_BASE<at+len(raw)) for at,raw in patches.items())
    assert all(not (at<=0x78AC38-CP_BASE<at+len(raw)) for at,raw in patches.items())


@pytest.mark.parametrize('mode',('cold','admitted','source','writer'))
def test_frame_copy_count_prevents_source_recycling_without_blocking_publication(source,mode):
    m=Machine(source)
    m.u.mem_write(0x1ACC337,b'\x01')
    if mode=='admitted':m.u.mem_write(0x111D04,struct.pack('<I',1))
    if mode=='source':assert m.invoke('np_source_try',41)==1
    if mode=='writer':
        m.u.mem_write(0x111D04,struct.pack('<I',1))
        assert m.invoke('np_write_try',9)==1
    token=m.invoke('np_frame_begin')
    assert token==(1 if mode=='cold' else (0x2003518+0x19FC)|3)
    assert m.word(64)==1 and m.invoke('np_source_try',42)==0
    if mode=='writer':assert m.invoke('np_write_end',9,1,1)==1
    m.invoke('np_frame_end',token)
    assert m.word(64)==0 and m.word(68)==1
    if mode=='source':assert m.invoke('np_source_end',41)==1
    assert m.invoke('np_source_try',42)==1


def test_never_admitted_frame_copy_preserves_original_getters_and_output(source):
    from tools.native_recipe.cp_publication_frame_probe import frame_input,PRIVATE,COLOUR,COLOUR_BYTES
    from unicorn import UC_HOOK_CODE
    results=[]
    for patched in (False,True):
        m=Machine(source)
        if not patched:
            for at in (0x77194E,0x771964,0x75A11A,0x76D792,0x7600EA):
                m.u.mem_write(at,m.cp[at-CP_BASE:at-CP_BASE+4])
        args,_=frame_input(m)
        m.u.mem_write(COLOUR,bytes((i*7+3)&255 for i in range(COLOUR_BYTES)))
        m.u.mem_write(0x1ACC337,b'\0')
        calls=[]
        m.u.hook_add(UC_HOOK_CODE,lambda *unused:calls.append(1),begin=0x74C408,end=0x74C408)
        if patched:
            # The original caller is 749C94. This isolated 771930 input
            # reproduces that caller's saved-R7 token slot, without claiming
            # a complete constructor. Full 749C94 executes in the next test.
            from unicorn import arm_const as reg
            parent=PRIVATE+0x17000
            m.u.mem_write(parent+8,struct.pack('<I',m.invoke('np_frame_begin')))
            m.u.reg_write(reg.UC_ARM_REG_R7,parent)
            # Machine.call initializes R7; invoke the actual body directly
            # with the same explicit caller frame instead.
            for index,value in enumerate(args):m.u.reg_write(getattr(reg,'UC_ARM_REG_R'+str(index)),value)
            m.u.reg_write(reg.UC_ARM_REG_SP,m.stack);m.u.reg_write(reg.UC_ARM_REG_LR,m.stop|1)
            m.u.emu_start(0x771931,m.stop,count=100000)
            assert m.u.reg_read(reg.UC_ARM_REG_PC)==m.stop
            assert m.u.reg_read(reg.UC_ARM_REG_R7)==parent
            result=m.u.reg_read(reg.UC_ARM_REG_R0)
            m.invoke('np_frame_end',1)
        else:result=m.call(0x771930,*args)
        assert len(calls)==3
        assert m.word(64)==0 and m.word(68)==int(patched)
        results.append((result,bytes(m.u.mem_read(PRIVATE,0x10000))))
    assert results[0]==results[1]


def test_complete_collector_between_frame_consumers_keeps_one_captured_bank(source):
    from tools.native_recipe.cp_publication_frame_probe import probe
    report=probe(source[0])
    assert report['same_captured_bank_for_three_consumers']
    assert report['source_admission_denied_until_copy_return']
    assert not report['read_write_intersection']
    assert report['collector']['actual_apply_return_bits']==3


@pytest.fixture(scope='module')
def owned_source(source):
    from tools.native_recipe.cp_frame_pool import build_frame_pool,probe_patches
    cp=source[0];pool=build_frame_pool()
    image=build_publication(frame_pool=pool)
    return cp,image,{**probe_patches(cp,pool),**publication_patches(cp,image)}


def test_owned_frame_copy_and_all_five_current_stale_readiness_paths(source):
    from tools.native_recipe.cp_publication_frame_probe import owned_frame_probe
    report=owned_frame_probe(source[0])
    assert len(report['cases'])==4
    assert len(report['stale_frame_refusals'])==30
    assert len(report['alternate_frame_operations'])==5
    assert set(report['alternate_refusals'])=={
        'pending','writer','quarantine','stale_0','stale_11','stale_12'}
    assert all(len(group)==5 and all(row['frame_unchanged'] for row in group)
               for group in report['alternate_refusals'].values())
    assert {int(row['entry'],16) for row in report['stale_frame_refusals']}=={
        *CALLERS,0xB2BF1C,0xB2BF54}
    assert not report['managed_worker_schedule'] and not report['camera_io']


def test_owned_adapter_and_frame_callback_ranges_checked(owned_source):
    from dataclasses import replace
    from tools.native_recipe.cp_frame_pool import build_frame_pool
    from tools.native_recipe.cp_publication import FRAME_CODE_VA
    cp,image,_=owned_source
    assert image.base==FRAME_CODE_VA and image.base+len(image.code)<=CODE_LIMIT
    with pytest.raises(ValueError,match='reserved interval'):
        publication_patches(cp,replace(image,base=FRAME_CODE_VA+256))
    pool=build_frame_pool()
    for bad in ({'nf_frame_epoch':pool.base|1},{'nf_frame_copy':pool.base-2},
                {'nf_frame_copy':pool.base+len(pool.code)}):
        with pytest.raises(ValueError,match='frame ownership'):
            build_publication(frame_pool=replace(pool,entries={**pool.entries,**bad}))


def test_cold_readers_block_first_source_and_unpublished_admission_refuses_frames(owned_source):
    m=Machine(owned_source)
    assert m.invoke('np_frame_ready',m.frame+0x14AF)==1
    assert m.invoke('np_source_try',41)==0 and m.word(56)==0
    assert m.invoke('np_read_end')==1
    assert m.invoke('np_source_try',41)==1
    assert m.invoke('np_frame_ready',m.frame+0x14AF)==0 and m.word(8)==0
    assert m.invoke('np_source_end',41)==1
    assert m.invoke('np_frame_ready',m.frame+0x14AF)==1
    assert m.invoke('np_read_end')==1
    m.u.mem_write(0x111D04,struct.pack('<I',1))
    assert m.invoke('np_frame_ready',m.frame+0x14AF)==0 and m.word(8)==0
    assert m.invoke('np_write_try',11)==1
    assert m.invoke('np_write_end',11,1,1)==1
    # The old standalone fixture is outside the factory allocation.
    for flags in (0,0xFFFFFFFF,m.frame+0x14AF):
        assert m.invoke('np_frame_ready',flags)==0 and m.word(8)==0
    assert not m.word(48)


def test_cold_native_frame_stays_live_only_for_this_unadmitted_source(owned_source):
    m=Machine(owned_source)
    flags=m.frame+0x14AF
    assert m.invoke('np_source_try',41)==1
    for serial, lease, bits, allowed in (
            (0,40,2,0),(0,41,0,0),(0,41,2,1),(1,41,2,0)):
        for off,value in ((4,serial),(72,lease),(124,bits)):
            m.u.mem_write(0x111D00+off,struct.pack('<I',value))
        assert m.invoke('np_frame_ready',flags)==allowed
        if allowed: assert m.invoke('np_read_end')==1
        assert m.word(8)==0 and m.word(48)==0


def test_owned_frame_construction_delays_writer_and_quarantine_rejects_custom(owned_source):
    m=Machine(owned_source)
    token=m.invoke('np_frame_begin')
    assert token==1 and m.word(64)==1
    assert m.invoke('np_write_try',1)==0 and m.word(24)==1
    m.invoke('np_frame_end',token)
    assert m.invoke('np_write_try',1)==1
    assert m.invoke('np_write_end',1,1,0)==1
    m.put(76,1)
    assert not m.invoke('np_read_try')
    assert not m.invoke('np_write_try',2)
    m.u.mem_write(0x111D08,struct.pack('<I',2))
    assert not m.invoke('np_write_try',2)
    m.u.mem_write(0x111D3C,struct.pack('<I',1))
    assert not m.invoke('np_write_try',1)
    ticket=m.invoke('np_write_try',2)
    assert ticket and m.invoke('np_write_end',2,ticket,0)
    assert m.word(76)==1 and not m.invoke('np_read_try')


@pytest.mark.parametrize('selector',(0x40,0x41))
@pytest.mark.parametrize('busy',('none','pending','writer'))
def test_status_cache_lease_covers_native_query_and_actual_write(owned_source,selector,busy):
    from unicorn import UC_HOOK_CODE
    m=Machine(owned_source)
    if busy=='writer':assert m.invoke('np_write_try',11)==1
    if busy=='pending':
        assert m.invoke('np_read_try')==1
        assert m.invoke('np_write_try',11)==0
    m.u.mem_write(0x1A21AF4+0x28,struct.pack('<I',m.frame+0x400))
    m.u.mem_write(m.frame+0x400,b'\x75\x94'+bytes(6)+b'\x6a')
    seen=[]
    def observe(cpu,pc,size,unused):
        if pc in (0xACD34C,0xACD37E,0xB4242E):
            seen.append(pc)
            assert m.word(8)==1 and not m.word(4)
    m.u.hook_add(UC_HOOK_CODE,observe)
    for channel in range(8):
        cache=0x1B1D1CC+channel*8
        m.u.mem_write(0x1AC4A8C+0xC8+channel*2,bytes((0x31,selector)))
        m.u.mem_write(cache,b'previous')
        result=m.call(0xACC572,channel)
        expected=b'\x75\0\x94\x6a'+bytes(4) if busy=='none' else b'previous'
        assert bytes(m.u.mem_read(cache,8))==expected
        assert result==(cache if busy=='none' else 0)
        assert m.word(8)==int(busy=='pending')
    assert seen==([0xACD34C if selector==0x40 else 0xACD37E,0xB4242E]*8 if busy=='none' else [])
    assert m.word(36)==(8 if busy=='none' else 0) and not m.word(48)


def test_unrelated_status_selector_is_still_dispatched_when_a_writer_is_active(owned_source):
    from unicorn import UC_HOOK_CODE
    m=Machine(owned_source)
    assert m.invoke('np_write_try',11)==1
    m.u.mem_write(0x1AC4A8C+0xC8,b'\x31\x30')
    table=struct.unpack('<I',m.u.mem_read(0xE048CC+4*0x30,4))[0]&~1
    entries=[]
    def observe(cpu,pc,size,unused):
        entries.append(pc);cpu.emu_stop()
    m.u.hook_add(UC_HOOK_CODE,observe,begin=table,end=table)
    from unicorn import arm_const as r
    m.u.reg_write(r.UC_ARM_REG_R0,0);m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
    m.u.emu_start(0xACC573,m.stop,count=100000)
    assert entries==[table] and m.word(8)==0 and not m.word(28)


@pytest.mark.parametrize('busy',('none','pending','writer'))
def test_master_pair_rebind_retains_both_old_families_only_when_busy(owned_source,busy):
    from unicorn import UC_HOOK_CODE,arm_const as r
    cp,image,_=owned_source
    owner=0x173DD98;master=0x172EC00
    inputs=((master,0x4E38,0x24),(owner,0,0xC8))
    def run(patched):
        m=Machine(owned_source if patched else (cp,image,{}))
        m.call(0x8D0F84);m.call(0x8CEF7A)
        seen=[]
        def execute():
            m.u.reg_write(r.UC_ARM_REG_R4,master)
            m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
            m.u.emu_start(0xB2E461,0xB2E4CA,count=100000)
            assert m.u.reg_read(r.UC_ARM_REG_PC)==0xB2E4CA
            assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack
            return [bytes(m.u.mem_read(base+offset,size)) for base,offset,size in inputs]
        def observe(cpu,pc,size,unused):
            if pc in (0x8C9A5A,0x74C408,0x991E28,0xB2E7C2):
                seen.append(pc)
                if patched and busy=='none':assert m.word(8)==1 and not m.word(4)
        m.u.hook_add(UC_HOOK_CODE,observe)
        old=execute();seen.clear()
        if patched and busy=='writer':assert m.invoke('np_write_try',11)==1
        if patched and busy=='pending':
            assert m.invoke('np_read_try')==1
            assert m.invoke('np_write_try',11)==0
        for at in (0x1ACC337,0x1AD32CD,0x1B14C18):m.u.mem_write(at,b'\1')
        new=execute()
        if patched:
            assert m.word(8)==int(busy=='pending') and not m.word(48)
            assert m.word(36)==(2 if busy=='none' else 1)
            assert seen==([0x8C9A5A,0x991E28,0x74C408,0xB2E7C2] if busy=='none'
                           else [0x991E28,0xB2E7C2])
        return old,new
    native_old,native_new=run(False)
    old,new=run(True)
    assert old==native_old
    for index,offsets in enumerate(((4,12),(0x40,0x68,0x8C,0x48,0x78,0xA4))):
        target=bytearray(native_new[index])
        for offset in offsets:
            assert old[index][offset:offset+4]!=native_new[index][offset:offset+4]
            if busy!='none':target[offset:offset+4]=old[index][offset:offset+4]
        assert new[index]==target


def test_native_mutex_queue_transfer_and_context_errors(owned_source):
    """Execute queueing and handoff. Host switches at the scheduler boundary.

    The fixture changes only the current task identity when alternating
    instruction streams. The owner chain, ready queues, wait result and
    task wake are entirely original kernel operations.
    """
    from unicorn import arm_const as a
    from tools.native_recipe.cp_kernel_probe import NativeKernelFixture
    from tools.native_recipe.cp_publication_mutex import STATE
    m=Machine(owned_source);u=m.u
    u.reg_write(a.UC_ARM_REG_C1_C0_2,0xF00000);u.reg_write(a.UC_ARM_REG_FPEXC,0x40000000)
    k=NativeKernelFixture(u);k.initialize();k.enable_task_context()
    k.call(0x5E6708,thumb=False)
    image=m.image.extra
    def invoke(name):return k.call(image.entries[name])
    assert invoke('nx_lock')==0
    assert invoke('nx_lock')==0xFFFFFFD7  # original recursive-owner refusal
    assert invoke('nx_unlock')==0
    assert invoke('nx_unlock')==0xFFFFFFD7
    for mode in (0xD3,0x52,0x51,0x10):
        u.reg_write(a.UC_ARM_REG_CPSR,mode)
        assert invoke('nx_lock')==0xFFFFFFE7 and not k.read32(STATE+12)
        assert u.reg_read(a.UC_ARM_REG_CPSR)&0xDF==mode
    u.reg_write(a.UC_ARM_REG_CPSR,0x13)
    assert k.call(0x5F25C8,thumb=False)==0
    assert invoke('nx_lock')==0xFFFFFFE7
    assert k.call(0x5F270C,thumb=False)==0
    first=k.read32(k.base);second=k.base+0x11000;descriptor=k.base+0x21000
    k.put(second+8,descriptor);k.put(second+0x14,k.base)
    k.put(descriptor+0x10,0x1000);k.put(descriptor+0x14,k.base+0x82000)
    k.call(0x5e8bc0,second,thumb=False);k.call(0x5e8bec,second,thumb=False)
    assert invoke('nx_lock')==0 and k.read32(STATE+12)==first
    k.put(k.base,second)
    u.reg_write(a.UC_ARM_REG_SP,k.stack-0x4000)
    u.reg_write(a.UC_ARM_REG_LR,k.return_pc|1)
    u.emu_start(image.entries['nx_lock']|1,0x5e72dc,count=100000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x5e72dc
    pending=u.context_save()
    assert k.read32(STATE)==second and k.read32(STATE+12)==first
    assert k.read32(second+0x44)==STATE and u.mem_read(second+0xC,1)==b'\x52'
    k.put(k.base,first)
    u.reg_write(a.UC_ARM_REG_CPSR,0x13)
    assert invoke('nx_unlock')==0
    assert k.read32(STATE)==STATE and k.read32(STATE+12)==second
    assert k.read32(second+0x54)==STATE and not k.read32(first+0x54)
    assert k.read32(second+0x24)==0 and u.mem_read(second+0xC,1)==b'\x01'
    k.put(k.base,second)
    u.context_restore(pending)
    u.emu_start(0x5E72E0,k.return_pc,count=100000)
    assert u.reg_read(a.UC_ARM_REG_R0)==0 and u.reg_read(a.UC_ARM_REG_PC)==k.return_pc
    assert u.reg_read(a.UC_ARM_REG_SP)==k.stack-0x4000
    assert invoke('nx_unlock')==0
    assert not k.read32(STATE+12) and not k.read32(second+0x54)
    k.put(k.base,first)


def test_workspace_rejection_preserves_selector_without_worker_or_completion(owned_source):
    from tools.native_recipe.cp_kernel_probe import NativeKernelFixture
    from tools.native_recipe.cp_publication_mutex import STATE
    from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
    from unicorn import UC_HOOK_CODE,arm_const as a
    m=Machine(owned_source);u=m.u
    u.reg_write(a.UC_ARM_REG_C1_C0_2,0xF00000);u.reg_write(a.UC_ARM_REG_FPEXC,0x40000000)
    k=NativeKernelFixture(u);k.initialize();k.enable_task_context()
    k.call(0x5E6708,thumb=False)
    k.put(0x111F40,1)
    k.put(LIFE+8,7);k.put(LIFE+28,3)
    # A nested callback is ineligible for a second acquisition. The
    # original owner stays responsible for release and no waiter is faked.
    assert k.call(m.image.extra.entries['nx_lock'])==0
    def unexpected(*_unused):raise AssertionError('Rejected callback entered native work')
    for at in (0x23CF10,0x74C4E2,0x4DE3AC):
        u.hook_add(UC_HOOK_CODE,unexpected,begin=at,end=at)
    assert k.call(0x74C4B2)==0xFFFFFFD7
    assert k.read32(STATE+24)==0xFFFFFFD7
    assert k.read32(LIFE+28)==5 and k.read32(LIFE+40)==1
    assert k.read32(STATE+12)==k.read32(k.base)
    assert k.call(m.image.extra.entries['nx_unlock'])==0
    assert not k.read32(STATE+12) and u.mem_read(0x1ACC337,1)==b'\0'


def test_source_admission_and_whole_collector_ownership_are_ordered(source):
    m=Machine(source)
    assert m.invoke('np_collector_enter')==1
    assert m.invoke('np_source_try',91)==0 and m.word(56)==0
    assert m.invoke('np_collector_end')==1
    assert m.invoke('np_read_try')==1  # accepted software remains readable
    assert m.invoke('np_source_try',91)==1 and m.word(56)==91
    assert m.invoke('np_source_try',92)==0
    assert m.invoke('np_collector_enter')==1  # never skip a native callback
    assert m.invoke('np_source_end',91)==0
    assert m.invoke('np_collector_end')==1
    assert m.invoke('np_source_end',92)==0 and m.word(56)==91
    assert m.invoke('np_write_try',11)==0
    assert m.invoke('np_source_end',91)==0  # outstanding publication intent
    assert m.invoke('np_read_end')==1
    ticket=m.invoke('np_write_try',11)
    assert ticket==1 and m.invoke('np_source_end',91)==0
    assert m.invoke('np_write_end',11,ticket,0)==1
    assert m.invoke('np_source_end',91)==1 and m.word(56)==0
    assert m.invoke('np_source_try',92)==1


@pytest.mark.parametrize('entry,body,epilogue,local_bytes',(
    (0x4DCE08,0x4DCE12,0x4DD554,0x1C),
    (0x4DDB24,0x4DDB2E,0x4DDD38,0xC)))
def test_original_collector_frames_hold_source_until_true_return_segment(
        source,entry,body,epilogue,local_bytes):
    """Original frame/return ABI only; the collector body is not replaced.

    Stop before body execution, then independently replay its real epilogue
    with an explicit synthetic return register. This proves the trampoline's
    lifetime and ABI, not a successful collector or hardware publication.
    """
    from unicorn import arm_const as r
    cp,image,_=source
    m=Machine((cp,image,publication_patches(cp,image,collector_guard=True)))
    saved_regs=[getattr(r,'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
    saved_values=[0x53540000+i*23 for i in range(8)]
    for reg,value in zip(saved_regs,saved_values):m.u.reg_write(reg,value)
    m.u.reg_write(r.UC_ARM_REG_R0,0x1357)
    m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
    m.u.reg_write(r.UC_ARM_REG_LR,m.stop|1)
    m.u.emu_start(entry|1,body,count=1000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==body
    assert m.word(60)==1 and m.word(56)==0
    assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack-32-36-local_bytes
    assert m.u.reg_read(r.UC_ARM_REG_R0)==0x1357
    assert not m.u.reg_read(r.UC_ARM_REG_CPSR)&0x80
    paused=m.u.context_save();stack=m.stack;m.stack-=0x1000
    try:assert m.invoke('np_source_try',93)==0
    finally:m.stack=stack
    m.u.context_restore(paused)
    m.u.reg_write(r.UC_ARM_REG_R0,0xA5A51357)
    m.u.emu_start(epilogue|1,m.stop,count=1000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(r.UC_ARM_REG_R0)==0xA5A51357
    assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack
    assert [m.u.reg_read(reg) for reg in saved_regs]==saved_values
    assert m.word(60)==0 and m.word(52)==0
    assert m.invoke('np_source_try',93)==1


@pytest.mark.parametrize('entry',(0xB2BF1C,0xB2BF54))
@pytest.mark.parametrize('reason',('already_blocked','not_ready','writer'))
def test_preparation_readers_keep_original_native_refusal(source,entry,reason):
    from unicorn import UC_HOOK_CODE
    m=Machine(source)
    if reason=='already_blocked':m.u.mem_write(m.frame+0x14F7,b'\x01')
    elif reason=='not_ready':m.u.mem_write(0x1A52758+5,b'\0')
    else:assert m.invoke('np_write_try',81)==1
    def forbidden(*args):raise AssertionError('Denied preparation entered a native helper')
    for at in (0x4E2718,0x4E28E4,0x4E27E0):
        m.u.hook_add(UC_HOOK_CODE,forbidden,begin=at,end=at)
    m.call(entry,m.frame)
    assert m.u.mem_read(m.frame+0x14F7,1)==b'\x01'
    assert m.word(8)==0 and m.word(36)==0 and m.word(48)==0


def test_successful_preparation_without_selected_helpers_releases_exactly_once(source):
    from unicorn import UC_HOOK_CODE
    m=Machine(source)
    # These are the original per-helper selectors, all disabled. The full
    # original B2BF54 executes and returns; no native helper is substituted.
    m.u.mem_write(m.frame+0x1089,bytes(3))
    def forbidden(*args):raise AssertionError('Native disabled helper was called')
    for at in (0x4E2718,0x4E28E4,0x4E27E0):
        m.u.hook_add(UC_HOOK_CODE,forbidden,begin=at,end=at)
    assert m.call(0xB2BF54,m.frame)==0
    assert m.u.mem_read(m.frame+0x14F7,1)==b'\0'
    assert m.word(8)==0 and m.word(36)==1 and m.word(48)==0
    assert m.invoke('np_write_try',82)==1


def test_complete_original_uploader_returns_reader_with_inactive_channel_fixture(source):
    """Execute the full native body; disabled ISP channels are explicit input.

    This is software-call completion, not a hardware upload or a complete
    candidate generation. No original callee returns through a test stub.
    """
    from collections import Counter
    from unicorn import UC_HOOK_CODE,arm_const as r
    cp,image,patches=source
    selected=(0x4E2628,0x934A6E,0x74C9F0,0x42CF40,0xADB316,0xAD512E,0xAD56B8)
    def run(patched):
        m=Machine((cp,image,patches if patched else {}))
        m.u.reg_write(r.UC_ARM_REG_C1_C0_2,0xF00000)
        m.u.reg_write(r.UC_ARM_REG_FPEXC,0x40000000)
        # Execute the real selected-getter initialization prefix. The later
        # unrelated object initialization is not claimed to have executed.
        m.u.reg_write(r.UC_ARM_REG_R4,0x172EC00)
        m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
        m.u.emu_start(0xB2E461,0xB2E49C,count=100000)
        assert m.u.reg_read(r.UC_ARM_REG_PC)==0xB2E49C
        m.call(0xB2E73E,0x172EC00,0x173DD98)
        m.call(0xADB6A2)
        # Four actual input objects exist, but contain no enabled hardware
        # channel. The native code selects its own inactive-channel branches.
        for offset,address in zip((0x930,0x934,0xB84,0xB88),
                                  (0x30002000,0x30004000,0x30006000,0x30008000)):
            m.u.mem_write(m.frame+offset,struct.pack('<I',address))
        counts=Counter()
        def actual(cpu,address,size,unused):
            if address in (0xB443D8,0x6033CC):
                raise AssertionError('Unexpected native diagnostic/trace in explicit upload fixture')
            if address in selected:counts[address]+=1
        m.u.hook_add(UC_HOOK_CODE,actual)
        result=m.call(0xB2BFA4,m.frame,6)
        observed=[bytes(m.u.mem_read(at,size)) for at,size in (
            (m.frame,0xA000),(0x172EC00,0x5100),(0x173DD98,0xC8),
            (0x1A21AF4,0x400),(0x206E198,0x3F90),(0x2003518,2*0x19FC),
            (0x2018BD8,0x1350))]
        return m,result,counts,observed
    native,native_result,native_counts,native_bytes=run(False)
    owned,result,counts,observed=run(True)
    assert result==native_result==0
    assert counts==native_counts==Counter({at:1 for at in selected})
    assert observed==native_bytes
    assert owned.word(8)==0 and owned.word(36)==1 and owned.word(48)==0
    assert owned.word(12)==0 and owned.word(52)==0


@pytest.fixture(scope='module')
def joint(source):
    from tools.native_recipe.cp_absolute import build_absolute
    from tools.native_recipe.cp_commit_probe import build_images
    images=build_images(publication=True)
    absolute=build_absolute(source[0],images.commit.entries['nc_absolute_acquire'])
    return source[0],images,absolute


def component_generation(joint):
    """Actual component results, explicitly constructed scheduler boundaries.

    This is not a complete asynchronous generation or a hardware acceptance
    fixture. No expected component status is written directly by this test.
    """
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,absolute=joint
    m=CommitMachine(cp,images)
    m.u.mem_write(absolute.base,absolute.code)
    m.write32(m.context+8,0x30007000)
    m.u.mem_write(0x179176C,b'\0')
    m.u.mem_write(0x1A9D964+0x30,bytes(8))
    m.admit();m.model_worker_boundary(1)
    m.call(absolute.entries['matrix'],0x30006000,7,m.context,0)
    m.call(absolute.entries['primary_cc1'],0x30006000,0,m.context,0)
    m.residual()
    m.model_worker_boundary(0);m.gamma()
    assert m.statuses()==[1,1,0,1,1]
    m.model_worker_boundary(0,4);m.model_worker_boundary(1,4)
    m.invoke('nl_dispatch_end',m.epoch)
    m.u.mem_write(0x2012838+0x5D,b'\x01')
    return m


@pytest.mark.parametrize('mode',range(5))
def test_never_admitted_path_preserves_legacy_and_never_activates_v8(joint,mode):
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint
    m=CommitMachine(cp,images,mode)
    before=bytes(m.u.mem_read(CSTATE,256))
    assert m.invoke('nc_collector_mask',0x120)==0x120
    assert m.invoke('nc_prepared_allowed',m.owner)==1
    assert m.invoke('nc_alternate_busy',0)==0
    pointer,tag=m.residual()
    assert (pointer,tag)==((0x110020,0x201) if mode==1 else (m.native_grid,0x101))
    assert bytes(m.u.mem_read(CSTATE,256))==before
    assert m.read32(STATE_VA+12)==0 and m.read32(STATE_VA+52)==0


@pytest.mark.parametrize('tracked',(False,True))
@pytest.mark.parametrize('busy',(0,1,2))
def test_second_collector_actual_store_and_following_tst_use_same_hold(joint,tracked,busy):
    from unicorn import arm_const as r
    from tools.native_recipe.cp_commit import ALTERNATE_STORE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint;m=CommitMachine(cp,images)
    if tracked:m.admit()
    cpsr=(m.u.reg_read(r.UC_ARM_REG_CPSR)&0x0FFFFFFF)|0xA8000000
    aggregate=0x100|(busy<<2)
    for reg,value in ((r.UC_ARM_REG_CPSR,cpsr),(r.UC_ARM_REG_SP,m.stack),
        (r.UC_ARM_REG_R0,0x19AC),(r.UC_ARM_REG_R1,aggregate),
        (r.UC_ARM_REG_R2,busy),(r.UC_ARM_REG_R6,0x172EC00)):
        m.u.reg_write(reg,value)
    m.u.emu_start(ALTERNATE_STORE|1,ALTERNATE_STORE+4,count=1000000)
    expected=busy|int(tracked)
    assert m.read32(0x172EC00+0x19AC)==aggregate|(expected<<2)
    assert m.u.reg_read(r.UC_ARM_REG_R2)==expected
    assert m.u.reg_read(r.UC_ARM_REG_R0)==4
    assert m.u.reg_read(r.UC_ARM_REG_CPSR)&0x38000000==cpsr&0x38000000
    assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack
    m.u.emu_start((ALTERNATE_STORE+4)|1,ALTERNATE_STORE+8,count=2)
    assert bool(m.u.reg_read(r.UC_ARM_REG_CPSR)&0x40000000)==(not bool(expected&1))


def test_collector_reader_intent_precedes_actual_selector_publication(joint):
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    m=component_generation(joint)
    assert m.invoke('np_read_try')==1
    assert m.invoke('nc_collector_mask',0x120)==0x12C
    assert m.read32(STATE_VA+24)==m.epoch and m.read32(STATE_VA+12)==0
    assert m.u.mem_read(0x1ACC337,1)==b'\0' and m.u.mem_read(0x1AD32CD,1)==b'\0'
    assert m.invoke('np_read_try')==0
    assert m.invoke('np_read_end')==1
    assert m.invoke('nc_collector_mask',0x120)==0x120
    assert m.read32(CSTATE+16)==2
    assert m.read32(CSTATE+224)==1 and m.read32(CSTATE+228)==0
    assert m.read32(STATE_VA+12)==m.epoch and m.read32(STATE_VA+52)==0
    assert m.u.mem_read(0x1ACC337,1)==b'\x01' and m.u.mem_read(0x1AD32CD,1)==b'\x01'
    assert m.invoke('nc_prepared_allowed',m.owner)==1
    assert m.invoke('nc_discard',m.epoch)==0
    assert m.invoke('np_cancel',m.epoch)==0
    assert m.invoke('np_read_try')==0
    before=bytes(m.u.mem_read(CSTATE+192,32))
    assert m.invoke('nc_finish',m.owner,m.epoch)==0
    m.invoke('nc_event_finish')
    assert bytes(m.u.mem_read(CSTATE+192,32))==before
    assert m.read32(STATE_VA+12)==m.epoch  # no invented apply/rollback completion


def test_pending_discard_cancels_intent_without_reopening_failed_native_state(joint):
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    m=component_generation(joint)
    assert m.invoke('np_read_try')==1
    assert m.invoke('nc_collector_mask',0)==12
    assert m.invoke('nc_discard',m.epoch)==1
    assert m.read32(STATE_VA+24)==0 and m.read32(CSTATE+16)==0
    assert m.invoke('np_read_try')==1
    assert m.invoke('nc_collector_mask',0)==12
    assert m.invoke('nc_prepared_allowed',m.owner)==0
    assert m.invoke('nc_alternate_busy',0)==1


def test_original_skip_gamma_predicate_prevents_joint_claim(joint):
    m=component_generation(joint)
    m.write32(0x1105CF0,1)
    assert m.call(0xA96C02)==1
    assert m.invoke('nc_collector_mask',0)==12
    assert m.read32(STATE_VA+12)==0 and m.read32(STATE_VA+24)==0
    assert m.u.mem_read(0x1ACC337,1)==b'\0' and m.u.mem_read(0x1AD32CD,1)==b'\0'


@pytest.mark.parametrize('phase',range(1,6))
@pytest.mark.parametrize('same_epoch',(False,True))
def test_source_owned_collection_requires_original_parent_return_and_same_epoch(joint,phase,same_epoch):
    from tools.native_recipe.cp_lifecycle import STATE_VA as LIFE
    m=component_generation(joint)
    # The component fixture constructs these scheduler boundaries explicitly;
    # only the separate full-parent replay may establish their reachability.
    m.write32(LIFE+72,1)
    m.write32(LIFE+88,phase)
    m.write32(LIFE+96,m.epoch if same_epoch else m.epoch+1)
    allowed=phase==4 and same_epoch
    assert m.invoke('nc_collector_mask',0)==(0 if allowed else 12)
    assert m.read32(STATE_VA+12)==(m.epoch if allowed else 0)
    assert m.u.mem_read(0x1ACC337,1)==bytes([int(allowed)])
    assert m.u.mem_read(0x1AD32CD,1)==bytes([int(allowed)])


@pytest.mark.parametrize('callsite,entry',((0x4DD3AC,0x74C830),(0x4DD3B2,0xADB18C)))
@pytest.mark.parametrize('state',('unmanaged','held','granted'))
def test_actual_apply_calls_only_enter_original_callee_when_allowed(joint,callsite,entry,state):
    from unicorn import UC_HOOK_CODE,arm_const as r
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint
    m=component_generation(joint) if state=='granted' else CommitMachine(cp,images)
    if state=='held':m.admit()
    if state=='granted':assert m.invoke('nc_collector_mask',0)==0
    if state=='held':
        def forbidden(*args):raise AssertionError('Unqualified generation entered native apply')
        m.u.hook_add(UC_HOOK_CODE,forbidden,begin=entry,end=entry)
    for reg,value in ((r.UC_ARM_REG_SP,m.stack),(r.UC_ARM_REG_R0,m.owner),
                      (r.UC_ARM_REG_R1,0x172EC00+0x3964)):
        m.u.reg_write(reg,value)
    end=callsite+4 if state=='held' else entry
    m.u.emu_start(callsite|1,end,count=1000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==end
    if state=='held':assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack
    else:
        assert m.u.reg_read(r.UC_ARM_REG_R0)==m.owner
        assert m.u.reg_read(r.UC_ARM_REG_R1)==0x172EC00+0x3964
    assert m.read32(CSTATE+228)==0  # entry is not a returned native apply
    assert m.read32(STATE_VA+52)==0


def test_original_event_tail_keeps_native_arguments_without_false_finish(joint):
    from unicorn import arm_const as r
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint;m=CommitMachine(cp,images);m.admit()
    values={r.UC_ARM_REG_R0:0x40,r.UC_ARM_REG_R1:7,r.UC_ARM_REG_R2:11,
            r.UC_ARM_REG_R3:13,r.UC_ARM_REG_R12:17,r.UC_ARM_REG_SP:m.stack}
    for reg,value in values.items():m.u.reg_write(reg,value)
    m.u.emu_start(0x4DD4BD,0xB0A46E,count=1000000)
    assert {reg:m.u.reg_read(reg) for reg in values}==values
    assert m.u.reg_read(r.UC_ARM_REG_LR)==0x4DD4C1
    assert m.read32(STATE_VA+52)==0


def test_initialization_reset_never_reopens_unmanaged_collector_paths(joint):
    from unicorn import UC_HOOK_CODE,arm_const as r
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint;m=CommitMachine(cp,images)
    epoch=m.invoke('nl_admit',0x1729)
    m.write32(CSTATE,0x31434E41)
    m.write32(CSTATE+4,123)
    m.write32(CSTATE+16,3)
    stopped=[]
    def pause(cpu,address,size,unused):
        if m.read32(CSTATE+16)==5 and m.read32(CSTATE)==0 and m.read32(CSTATE+4)==0:
            stopped.append(address);cpu.emu_stop()
    h=m.u.hook_add(UC_HOOK_CODE,pause)
    for reg,value in ((r.UC_ARM_REG_R0,m.owner),(r.UC_ARM_REG_R1,epoch),
        (r.UC_ARM_REG_R2,m.slot),(r.UC_ARM_REG_R3,m.snapshot),
        (r.UC_ARM_REG_SP,m.stack),(r.UC_ARM_REG_LR,m.stop|1)):
        m.u.reg_write(reg,value)
    m.u.emu_start(images.commit.entries['nc_begin']|1,m.stop,count=12000000)
    m.u.hook_del(h)
    assert len(stopped)==1
    saved=m.u.context_save();before=bytes(m.u.mem_read(CSTATE,256))
    stack=m.stack;m.stack-=0x4000
    try:
        assert m.invoke('nc_collector_mask',0x100)==0x10C
        assert m.invoke('nc_prepared_allowed',m.owner)==0
        assert m.invoke('nc_alternate_busy',0)==1
        assert m.invoke('nc_discard',epoch)==0
    finally:m.stack=stack
    assert bytes(m.u.mem_read(CSTATE,256))==before
    m.u.context_restore(saved)
    m.u.emu_start(stopped[0]|1,m.stop,count=12000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(r.UC_ARM_REG_R0)==4 and m.read32(CSTATE+16)==1


def test_source_lease_closes_legacy_bypass_before_first_epoch(joint):
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint;m=CommitMachine(cp,images)
    assert m.invoke('nc_collector_mask',0x100)==0x100
    assert m.invoke('np_source_try',101)==1
    assert m.invoke('np_collector_enter')==1
    before=bytes(m.u.mem_read(CSTATE,256))
    assert m.invoke('nc_collector_mask',0x100)==0x10C
    assert m.invoke('nc_alternate_busy',0)==1
    assert m.invoke('nc_prepared_allowed',m.owner)==0
    assert bytes(m.u.mem_read(CSTATE,256))==before
    assert m.invoke('np_source_end',101)==0
    assert m.invoke('np_collector_end')==1
    # Only the source owner may determine that this was an unbound discarded
    # attempt. This direct API release is not a proved scheduler recovery.
    assert m.invoke('np_source_end',101)==1
    assert m.invoke('nc_collector_mask',0x100)==0x100


def residual_reader_fixture(source,channel,case,*,patched=True):
    """Private frame/expanded LUT and write-only MMIO-register backing.

    No ISR, table upload or hardware acknowledgement is synthesized. The
    original 78ABA4 writes run; execution stops before 78AC38's CPU sync/upload.
    """
    from tools.native_recipe.cp_publication import RESIDUAL_REUSE
    m=Machine(source)
    if not patched:
        m.u.mem_write(RESIDUAL_REUSE,m.cp[RESIDUAL_REUSE-CP_BASE:RESIDUAL_REUSE-CP_BASE+4])
    handle,secondary,parameters,descriptor=(m.frame+x for x in (0x2000,0x4000,0x6000,0x7000))
    grid=m.frame+0x8000
    mmio=0x40000000+(channel<<20)
    m.u.mem_map(mmio,0x10000)
    def word(at,value):m.u.mem_write(at,struct.pack('<I',value))
    word(handle+0x184,mmio)
    word(descriptor+0x14,grid)
    m.u.mem_write(descriptor+0x18,bytes([0 if case=='frame_disabled' else 0x80]))
    bank=0x2003518
    word(bank+0x684,grid+4 if case=='different_pointer' else grid)
    flags=0 if case=='bank_disabled' else 0x80
    if case!='unacknowledged':flags|=(2<<channel)&255
    m.u.mem_write(bank+0x688,bytes([flags]))
    return m,(handle,secondary,parameters,descriptor),grid,mmio


def residual_reader_decision(m,args,*,start=0x42CF40):
    from unicorn import UC_HOOK_CODE,arm_const as r
    decisions=[]
    def observe(cpu,pc,size,unused):
        if pc==0x78AC38:
            packet=cpu.reg_read(r.UC_ARM_REG_R1)
            decisions.append(('upload',struct.unpack('<I',cpu.mem_read(packet+4,4))[0],
                              cpu.reg_read(r.UC_ARM_REG_R4)))
            cpu.emu_stop()
        elif pc==0x42D036:
            decisions.append(('reuse',));cpu.emu_stop()
    h=m.u.hook_add(UC_HOOK_CODE,observe)
    if args is not None:
        for i,value in enumerate(args):m.u.reg_write(getattr(r,'UC_ARM_REG_R'+str(i)),value)
        m.u.mem_write(m.stack,bytes(8))
        m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
        m.u.reg_write(r.UC_ARM_REG_LR,m.stop|1)
    m.u.emu_start(start|1,m.stop,count=1000000)
    m.u.hook_del(h)
    assert len(decisions)==1
    assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack-64
    assert m.word(8)==0
    assert not m.u.reg_read(r.UC_ARM_REG_CPSR)&0x80
    return decisions[0]


@pytest.mark.parametrize('channel',range(8))
@pytest.mark.parametrize('case',('frame_disabled','bank_disabled','different_pointer',
                               'unacknowledged','acknowledged'))
def test_residual_ack_reader_matches_original_branches_and_frame_pointer(source,channel,case):
    oracle,args,grid,mmio=residual_reader_fixture(source,channel,case,patched=False)
    original=residual_reader_decision(oracle,args)
    m,args,_,_=residual_reader_fixture(source,channel,case)
    assert residual_reader_decision(m,args)==original
    assert bytes(m.u.mem_read(mmio+0xAD00,0x4C))==bytes(oracle.u.mem_read(mmio+0xAD00,0x4C))
    if original[0]=='upload':assert original[1]==grid
    assert m.word(12)==0 and m.word(52)==0


def test_active_publication_forces_original_frame_upload_without_false_ack(source):
    from unicorn import UC_HOOK_CODE
    m,args,grid,_=residual_reader_fixture(source,0,'acknowledged')
    assert m.invoke('np_write_try',111)==1
    def forbidden(*unused):raise AssertionError('Writer-active reader entered accepted-bank getter')
    m.u.hook_add(UC_HOOK_CODE,forbidden,begin=0x74C408,end=0x74C408)
    assert residual_reader_decision(m,args)==('upload',grid,0)
    assert m.word(12)==111 and m.word(52)==0 and m.word(36)==0


@pytest.mark.parametrize('selector',(2,255))
def test_out_of_range_selector_never_dereferences_an_unowned_bank(source,selector):
    from unicorn import UC_HOOK_MEM_READ
    m,args,grid,_=residual_reader_fixture(source,0,'acknowledged')
    m.u.mem_write(0x1ACC337,bytes([selector]))
    address=0x2003518+selector*0x19FC
    def forbidden(*args):raise AssertionError('Invalid selector was dereferenced')
    m.u.hook_add(UC_HOOK_MEM_READ,forbidden,begin=address,end=address+0x19FB)
    assert residual_reader_decision(m,args)==('upload',grid,0)
    assert m.word(36)==1


def test_native_cpu_transfer_slice_reads_all_eight_payload_segments(source):
    """Execute the actual eight ARM memcpy calls against private RAM.

    This starts after the first original CPU synchronization and stops before
    the second. It cannot prove cache visibility, ACK, MMIO or ISP completion.
    """
    from unicorn import arm_const as r
    m,args,grid,mmio=residual_reader_fixture(source,0,'different_pointer')
    payload=bytes((i*19+7)&255 for i in range(0x654))
    m.u.mem_write(grid,payload)
    assert residual_reader_decision(m,args)==('upload',grid,0)
    handle=m.u.reg_read(r.UC_ARM_REG_R0)
    packet=m.u.reg_read(r.UC_ARM_REG_R1)
    m.u.reg_write(r.UC_ARM_REG_R4,handle);m.u.reg_write(r.UC_ARM_REG_R5,packet)
    m.u.reg_write(r.UC_ARM_REG_C1_C0_2,0xF00000)
    m.u.reg_write(r.UC_ARM_REG_FPEXC,0x40000000)
    m.u.emu_start(0x78AC53,0x78ACE0,count=100000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==0x78ACE0
    segments=((0xD000,0x12C),(0xD200,0xF0),(0xD300,0xF0),(0xD400,0xC0),
              (0xD500,0xC8),(0xD600,0xA0),(0xD700,0xA0),(0xD800,0x80))
    assert b''.join(bytes(m.u.mem_read(mmio+at,n)) for at,n in segments)==payload


def test_residual_pointer_and_ack_read_hold_publication_during_real_interleaving(source):
    from unicorn import arm_const as r
    m,args,_,_=residual_reader_fixture(source,0,'acknowledged')
    for i,value in enumerate(args):m.u.reg_write(getattr(r,'UC_ARM_REG_R'+str(i)),value)
    m.u.mem_write(m.stack,bytes(8))
    m.u.reg_write(r.UC_ARM_REG_SP,m.stack)
    m.u.reg_write(r.UC_ARM_REG_LR,m.stop|1)
    m.u.emu_start(0x42CF41,0x74C408,count=1000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==0x74C408 and m.word(8)==1
    paused=m.u.context_save();stack=m.stack;m.stack-=0x1000
    try:
        assert m.invoke('np_write_try',112)==0
        assert m.word(12)==0 and m.word(24)==112
        assert m.invoke('np_read_try')==0
    finally:m.stack=stack
    m.u.context_restore(paused)
    assert residual_reader_decision(m,None,start=0x74C408)==('reuse',)
    assert m.word(36)==1 and m.word(24)==112
    assert m.invoke('np_write_try',112)==1


def test_old_idle_observation_cannot_become_legacy_during_next_reset(joint):
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,arm_const as r
    from tools.native_recipe.cp_commit import STATE_VA as CSTATE
    from tools.native_recipe.cp_commit_probe import CommitMachine
    cp,images,_=joint;m=CommitMachine(cp,images)
    m.admit();m.invoke('nl_dispatch_end',m.epoch)
    assert m.invoke('nc_discard',m.epoch)==1
    assert m.invoke('nl_retire',m.epoch)==1
    observed=[];stopped=[]
    def memory(cpu,access,address,size,value,unused):
        if address==CSTATE+16:observed.append(address)
    def after_load(cpu,address,size,unused):
        if observed:stopped.append(address);cpu.emu_stop()
    h1=m.u.hook_add(UC_HOOK_MEM_READ,memory)
    h2=m.u.hook_add(UC_HOOK_CODE,after_load)
    for reg,value in ((r.UC_ARM_REG_R0,0),(r.UC_ARM_REG_SP,m.stack),(r.UC_ARM_REG_LR,m.stop|1)):
        m.u.reg_write(reg,value)
    m.u.emu_start(images.commit.entries['nc_collector_mask']|1,m.stop,count=1000000)
    m.u.hook_del(h1);m.u.hook_del(h2)
    assert len(stopped)==1 and m.read32(CSTATE+16)==0
    reader=m.u.context_save();reader_pc=stopped[0]
    reader_stack=m.stack;m.stack-=0x4000
    epoch=m.invoke('nl_admit',0x1729)
    assert epoch==2
    resetting=[]
    def reset_pause(cpu,address,size,unused):
        if m.read32(CSTATE+16)==5 and m.read32(CSTATE)==0 and m.read32(CSTATE+4)==0:
            resetting.append(address);cpu.emu_stop()
    h=m.u.hook_add(UC_HOOK_CODE,reset_pause)
    for reg,value in ((r.UC_ARM_REG_R0,m.owner),(r.UC_ARM_REG_R1,epoch),
        (r.UC_ARM_REG_R2,m.slot),(r.UC_ARM_REG_R3,m.snapshot),
        (r.UC_ARM_REG_SP,m.stack),(r.UC_ARM_REG_LR,m.stop|1)):
        m.u.reg_write(reg,value)
    m.u.emu_start(images.commit.entries['nc_begin']|1,m.stop,count=12000000)
    m.u.hook_del(h)
    assert len(resetting)==1
    initializer=m.u.context_save();before=bytes(m.u.mem_read(CSTATE,256))
    m.u.context_restore(reader)
    m.u.emu_start(reader_pc|1,m.stop,count=1000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(r.UC_ARM_REG_SP)==reader_stack
    assert m.u.reg_read(r.UC_ARM_REG_R0)==12
    assert bytes(m.u.mem_read(CSTATE,256))==before
    m.u.context_restore(initializer)
    m.u.emu_start(resetting[0]|1,m.stop,count=12000000)
    assert m.u.reg_read(r.UC_ARM_REG_PC)==m.stop
    assert m.u.reg_read(r.UC_ARM_REG_SP)==m.stack
    assert m.u.reg_read(r.UC_ARM_REG_R0)==4 and m.read32(CSTATE+16)==1


def nx_task_source(owned_source, managed=True):
    from tools.native_recipe.cp_kernel_probe import NativeKernelFixture
    from unicorn import arm_const as a
    m=Machine(owned_source);u=m.u
    u.reg_write(a.UC_ARM_REG_C1_C0_2,0xF00000);u.reg_write(a.UC_ARM_REG_FPEXC,0x40000000)
    k=NativeKernelFixture(u);k.initialize();k.enable_task_context()
    k.call(0x5E6708,thumb=False)
    if managed:k.put(0x111F40,1)
    m.call(0x8D0F84);m.call(0x8CEF7A)
    u.reg_write(a.UC_ARM_REG_R4,0x172EC00)
    u.reg_write(a.UC_ARM_REG_SP,m.stack)
    u.emu_start(0xB2E461,0xB2E4CA,count=100000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0xB2E4CA
    m.call(0xB2E73E,0x172EC00,0x173DD98)
    m.call(0xADB6A2)
    for offset,address in zip((0x930,0x934,0xB84,0xB88),
                              (0x30002000,0x30004000,0x30006000,0x30008000)):
        k.put(m.frame+offset,address)
    k.put(m.frame+0x18C0,6)
    assert m.word(8)==0
    return m,k


@pytest.mark.parametrize("managed",(True,False))
def test_complete_native_reader_ownership_through_every_tail(owned_source,managed):
    """All helper masks under inactive hardware channels, without return stubs."""
    from unicorn import UC_HOOK_CODE,arm_const as a
    from tools.native_recipe.cp_publication_mutex import STATE
    m,k=nx_task_source(owned_source,managed)
    u=m.u
    stages=(0x4E2718,0x4E28E4,0x4E27E0)
    seen=[]
    poll,unlock=0x5E765C,0x5E7AB8
    finish=m.image.entries['np_read_end']
    def observe(cpu,pc,size,_):
        if pc not in (poll,unlock,0xB2724E,0x4E2628,*stages,finish):return
        seen.append(pc)
        owner=k.read32(STATE+12)
        assert owner==(k.read32(k.base) if managed and pc!=poll else 0)
        assert not m.word(4)
        assert m.word(8)==int(pc not in (poll,unlock,0xB2724E))
        if pc not in (poll,unlock):assert not cpu.reg_read(a.UC_ARM_REG_CPSR)&128
    u.hook_add(UC_HOOK_CODE,observe)
    for entry,mask in ((0xB2BFA4,0),(0xB2BF1C,7),*((0xB2BF54,j) for j in range(8))):
        u.mem_write(m.frame+0x1089,bytes((mask>>i)&1 for i in range(3)))
        selected=[0x4E2628] if entry==0xB2BFA4 else [
            pc for i,pc in enumerate(stages) if (mask>>i)&1]
        previous=m.word(36)
        seen.clear()
        assert not m.call(entry,m.frame,6)
        inside=[0xB2724E,*selected,finish]
        assert seen==([poll,*inside,unlock] if managed else inside)
        assert not u.mem_read(m.frame+0x14F7,1)[0]
        assert not k.read32(STATE+12) and not k.read32(STATE+24)
        assert not m.word(8) and m.word(36)==previous+1 and not m.word(48)


def test_main_reader_releases_nx_on_native_and_publication_refusal(owned_source):
    from unicorn import UC_HOOK_CODE
    from tools.native_recipe.cp_publication_mutex import STATE,READERS
    m,k=nx_task_source(owned_source);u=m.u
    seen=[]
    def observe(cpu,pc,size,_):
        if pc in (0x5E765C,0x5E7AB8):seen.append(pc)
        assert pc not in (0x4E2628,0x4E2718,0x4E28E4,0x4E27E0)
    u.hook_add(UC_HOOK_CODE,observe)
    for reason in ('preblocked','not_ready','quarantine','writer','pending'):
        m.put(76,29 if reason=='quarantine' else 0)
        if reason=='writer':ticket=m.invoke('np_write_try',31);assert ticket
        if reason=='pending':
            assert m.invoke('np_read_try') and not m.invoke('np_write_try',32)
        for entry in READERS:
            seen.clear()
            u.mem_write(m.frame+0x14F7,bytes([reason=='preblocked']))
            u.mem_write(0x1A52758+5,bytes([reason!='not_ready']))
            previous=m.word(36)
            m.call(entry,m.frame,6)
            assert u.mem_read(m.frame+0x14F7,1)==b'\1'
            assert seen==[0x5E765C,0x5E7AB8]
            assert not k.read32(STATE+12) and not k.read32(STATE+24)
            assert m.word(8)==int(reason=='pending') and m.word(36)==previous
            assert not m.word(48)
        if reason=='writer':assert m.invoke('np_write_end',31,ticket,0)
        if reason=='pending':
            assert m.invoke('np_read_end') and m.invoke('np_cancel',32)


def test_reader_refuses_recursive_and_contended_nx_without_releasing_owner(owned_source):
    from unicorn import arm_const as a,UC_HOOK_CODE
    from tools.native_recipe.cp_publication_mutex import STATE,READERS
    m,k=nx_task_source(owned_source);u=m.u
    first=k.read32(k.base);second=k.base+0x11000;descriptor=k.base+0x21000
    k.put(second+8,descriptor);k.put(second+0x14,k.base)
    k.put(descriptor+0x10,0x1000);k.put(descriptor+0x14,k.base+0x82000)
    k.call(0x5E8BC0,second,thumb=False);k.call(0x5E8BEC,second,thumb=False)
    image=m.image.extra
    assert k.call(image.entries['nx_lock'])==0
    seen=[]
    def observe(cpu,pc,size,_):
        if pc in (0x5E7980,0x5E79E4):seen.append(pc)
        assert pc not in (0x5E7AB8,0xB2724E,0x5F5928,0x4E2628)
    hook=u.hook_add(UC_HOOK_CODE,observe)
    for task,expected in ((first,0x5E7980),(second,0x5E79E4)):
        # The fixture selects an already initialized current task. There is
        # no instruction shortcut for the private mutex or its owner fields.
        k.put(k.base,task)
        for entry in READERS:
            seen.clear()
            u.mem_write(m.frame+0x14F7,b'\0')
            assert m.call(entry,m.frame,6)==m.frame+0x14F7
            assert u.mem_read(m.frame+0x14F7,1)==b'\1'
            assert seen==[expected]
            assert k.read32(STATE+12)==first and k.read32(STATE)==STATE
            assert k.read32(first+0x54)==STATE and not k.read32(second+0x54)
            assert not k.read32(STATE+24) and not m.word(8)
    k.put(k.base,first)
    for mode in (0xD3,0x52,0x51,0x10):
        u.reg_write(a.UC_ARM_REG_CPSR,mode)
        seen.clear();u.mem_write(m.frame+0x14F7,b'\0')
        assert m.call(0xB2BFA4,m.frame,6)==m.frame+0x14F7
        assert not seen and k.read32(STATE+12)==first
        assert u.reg_read(a.UC_ARM_REG_CPSR)&0xDF==mode
    u.reg_write(a.UC_ARM_REG_CPSR,0x13)
    u.hook_del(hook)
    assert k.call(image.entries['nx_unlock'])==0
    assert not k.read32(STATE+12) and not k.read32(first+0x54)



def test_queued_same_frame_rechecks_writer_after_real_main_return(owned_source):
    """Stop at an actual uploader, queue a competing native alternate caller,
    then turn on a writer before the kernel hands back the alternate stack.
    """
    from unicorn import arm_const as a,UC_HOOK_CODE
    from tools.native_recipe.cp_publication_mutex import STATE
    m,k=nx_task_source(owned_source);u=m.u
    first=k.read32(k.base);second=k.base+0x11000;descriptor=k.base+0x21000
    k.put(second+8,descriptor);k.put(second+0x14,k.base)
    k.put(descriptor+0x10,0x1000);k.put(descriptor+0x14,k.base+0x82000)
    k.call(0x5E8BC0,second,thumb=False);k.call(0x5E8BEC,second,thumb=False)
    m.call(0xB2BFA4,m.frame,6,stop=0x4E2628)
    assert m.word(8)==1 and k.read32(STATE+12)==first
    host=u.context_save()
    k.put(k.base,second)
    altstack=m.stack-0x6000
    u.reg_write(a.UC_ARM_REG_SP,altstack)
    u.reg_write(a.UC_ARM_REG_R0,m.frame+0x2E7C)
    u.reg_write(a.UC_ARM_REG_R1,m.frame+0x20)
    u.reg_write(a.UC_ARM_REG_R2,0);u.reg_write(a.UC_ARM_REG_R3,1)
    u.reg_write(a.UC_ARM_REG_R9,m.frame+0x20)
    u.emu_start(0x486881,0x5E72DC,count=100000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x5E72DC
    waiting=u.context_save()
    assert k.read32(STATE)==second and k.read32(STATE+12)==first
    assert k.read32(second+0x44)==STATE and m.word(8)==1
    k.put(k.base,first);u.context_restore(host)
    u.emu_start(0x4E2629,m.stop,count=1000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==m.stop and not m.word(8)
    assert k.read32(STATE)==STATE and k.read32(STATE+12)==second
    assert not k.read32(first+0x54) and k.read32(second+0x54)==STATE
    ticket=m.invoke('np_write_try',11);assert ticket
    def forbidden(*args):raise AssertionError('A queued frame crossed the active writer')
    for pc in (0x74A6D6,0xADADC6):u.hook_add(UC_HOOK_CODE,forbidden,begin=pc,end=pc)
    before=m.word(28)
    k.put(k.base,second);u.context_restore(waiting)
    # As above, the fixture only supplies which stack is running at the
    # actual native dispatch boundaries. Exit and wake checks are original.
    hook=u.hook_add(UC_HOOK_CODE,lambda cpu,*_:cpu.emu_stop(),begin=0x5E7BEC,end=0x5E7BEC)
    u.ctl_flush_tb()
    u.emu_start(0x5E72E0,0x5E7BEC,count=100000)
    u.hook_del(hook)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x5E7BEC and not k.read32(STATE+12)
    u.emu_start(0x5E7BF0,0x48688A,count=100000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x48688A and u.reg_read(a.UC_ARM_REG_SP)==altstack
    assert not k.read32(STATE+12) and not k.read32(STATE+24) and not k.read32(second+0x54)
    assert not m.word(8) and m.word(12)==11 and m.word(28)==before+1
    k.put(k.base,first)
    assert m.invoke('np_write_end',11,ticket,0)


def test_alternate_native_zero_pack_and_under_capacity_match_original(owned_source):
    """Compare all five original pairs on cold frames with no stamped payload."""
    from unicorn import UC_HOOK_CODE
    from tools.native_recipe.cp_publication_mutex import PAIRS,STATE
    from tools.native_recipe.cp_frame_pool import (
        MAIN_POOL_BYTES,MIN_POOL_BYTES,SHARED_BYTES,build_frame_pool)
    from tools.native_recipe.cp_frame_pool_probe import FramePoolProbe,BoundedColourService
    from tools.native_recipe.cp_workers_services import BUFFER_VIRTUAL
    from tools.native_recipe.cp_expanded_probe import authored_grids,install_legacy_grids
    from tools.native_recipe.cp_workers_probe import SNAPSHOT
    from tools.native_recipe.cp_publication_frame_probe import PRIVATE,STACK
    cp,image,fragments=owned_source
    pool=build_frame_pool()
    def run(short,patched):
        capacity=MIN_POOL_BYTES-1 if short else MAIN_POOL_BYTES
        x=FramePoolProbe(cp,capacity,want=None,image=pool,patched=False)
        m=x.m;u=m.u;a=m.a
        if patched:
            for at,raw in fragments.items():
                u.mem_write(CP_BASE+at,raw)
                u.ctl_remove_cache(CP_BASE+at,CP_BASE+at+len(raw))
        # The immutable zero pack or a nonzero boot marker controls storage
        # only. This fixture never accepts a generation or invokes a policy.
        u.mem_write(0x112000,bytes(0x11280))
        if short:m.write32(0x112000,0x524E3741)
        m.call(0x86D6BC,0x164EB20)
        m.warmup();service=BoundedColourService(m,SHARED_BYTES)
        assert service.initialize_native()==BUFFER_VIRTUAL
        install_legacy_grids(m,authored_grids())
        master,owner=0x172EC00,0x173DD98
        u.mem_write(master,bytes(u.mem_read(SNAPSHOT,0x5088)))
        m.call(0xB2E73E,master,owner);m.write32(m.read32(owner+4),0x1357)
        u.mem_map(PRIVATE,0x20000)
        frame=x.factory()
        assert frame and not x.ready() and not x.tail_writes
        m.write32(SNAPSHOT+0x964,249)
        m.run_colour()
        u.reg_write(a.UC_ARM_REG_R5,owner);u.reg_write(a.UC_ARM_REG_R11,master)
        u.emu_start(0x4DD0D5,0x4DD0F2,count=100)
        entered=[];out=[]
        def observe(cpu,pc,size,_):
            if pc in (0x74A6D6,0x74A9D4,0x74B364,0x42CF40):
                entered.append(pc)
                assert bool(m.read32(STATE+12))==bool(patched and short)
                assert m.read32(STATE_VA+8)==int(patched and short)
        for at,(builder,upload,raw,_) in PAIRS.items():
            x.call(0x749C94,frame+0x2E7C,owner,frame+0x100,0)
            assert not x.call('nf_frame_epoch',frame+0x2E7C)
            m.write32(frame+0x120,249)
            m.write32(frame+0x5A28,0x303C0000);m.write32(frame+0x5A2C,0x303C1000)
            for i in range(4):m.write32(frame+0xBF8+4*i,0x303B0000+0x1000*i)
            for r in (4,5,8,9,10):u.reg_write(getattr(a,'UC_ARM_REG_R'+str(r)),frame+0x20)
            u.reg_write(a.UC_ARM_REG_R0,frame+0x2E7C);u.reg_write(a.UC_ARM_REG_R1,frame+0x20)
            u.reg_write(a.UC_ARM_REG_R2,0);u.reg_write(a.UC_ARM_REG_R3,int(at==0x486880))
            u.reg_write(a.UC_ARM_REG_SP,STACK)
            entered.clear()
            end=at+len(bytes.fromhex(raw))
            hook=u.hook_add(UC_HOOK_CODE,observe)
            u.ctl_flush_tb()
            u.emu_start(at|1,end,count=1000000)
            u.hook_del(hook)
            assert u.reg_read(a.UC_ARM_REG_PC)==end and u.reg_read(a.UC_ARM_REG_SP)==STACK
            assert entered==[builder,0x42CF40,0x42CF40]
            assert not m.read32(STATE+12) and not m.read32(STATE+24)
            assert not m.read32(STATE_VA+8) and not m.read32(STATE_VA+48)
            assert not x.tail_writes
            out.append((bytes(u.mem_read(frame,0x67B8)),u.reg_read(a.UC_ARM_REG_R0)))
        return out
    for short in (False,True):
        assert run(short,True)==run(short,False)

