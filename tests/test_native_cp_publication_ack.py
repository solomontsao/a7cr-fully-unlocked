"""CPU-side receipt controls. Every register image is emulated RAM."""
from dataclasses import replace

import pytest

from test_native_cp_joint_frames import source
from test_native_cp_publication import nx_task_source
from tools.native_recipe.cp_frame_pool import STATE_VA as NF, SNAPSHOT_VA
from tools.native_recipe.cp_publication import STATE_VA as NP
from tools.native_recipe.cp_publication_ack import STATE as ACK, BYTES, ack_patches
from tools.native_recipe.cp_publication_ack_probe import (
    TARGETS,TABLE,TransferObserver,replay,DIRECT,PREPARE,CONDITIONAL,
)
from tools.native_recipe.cp_publication_mutex import STATE as NX,PAIRS
from tools.native_recipe.cp_workers_probe import COLOUR_BANK as BANK


def test_active_queued_and_direct_video_readers_across_rollback(source):
    report=replay(*source)
    assert [r['slot'] for r in report['cases']]==[1,6,3,5,1]
    assert [r['same_epoch_reuse'] for r in report['cases']]==[True]*3+[False,True]
    assert len(report['entered_direct_callers'])==15
    assert len(report['original_queued_callbacks'])==10
    assert report['rejected_stale_reads']==100 and report['cpu_transfers']==24
    assert report['original_cpu_memcpy_calls']==192
    assert not report['hardware_latch_confirmed'] and not report['installable']
    from tools.native_recipe.cp_publication_trace import trace
    record=trace(source[0])
    def refs(key,target):
        site='movw' if key=='split_pointer_candidates' else 'at'
        return {int(r[site],16) for r in record[key] if int(r['target'],16)&~1==target}
    # The active tests must use exactly the producer set observed in the
    # pinned direct/constructed-pointer inventory. No inference is made
    # about arbitrary computed dispatch or the physical image stream.
    expected={
        0xB2BFA4:set(DIRECT),0xB2BF1C:set(PREPARE),0xB2BF54:set(CONDITIONAL),
        0x78AC38:{0x42D01C},0x42CF40:{0xADAE8A,0xADAF42,0xADB30E},
        0xADB2EA:{0xB30862},0xB3080E:{0x4E2696},
        0xADB58A:{0x74C8A4},0x75E0BA:{0x74A9B6,0x74ACB4,0x74B644,0x74C8AA},
        0x4E2628:{0xB2BFD0},0x4E2718:{0xB2BF38,0xB2BF78},
        0x4E28E4:{0xB2BF3E,0xB2BF86},0x4E27E0:{0xB2BF48,0xB2BF98},
        0xADADCE:{0xADADCA,0xADAFAA,0xADB00A,0xADB066},
    }
    for pc,(builder,upload,raw,_) in PAIRS.items():
        expected.setdefault(builder,set()).add(pc)
        expected.setdefault(upload,set()).add(pc+len(bytes.fromhex(raw))-4)
    for target,sites in expected.items():
        assert refs('direct_branch_candidates',target)==sites,hex(target)
        assert not refs('short_tail_candidates',target)
        assert not refs('aligned_literal_candidates',target)
        callbacks={int(r['pointer'],16) for r in report['original_queued_callbacks']}
        assert refs('split_pointer_candidates',target)==(callbacks if target==0xB2BFA4 else set())


def test_active_alternate_builder_pairs_do_not_claim_primary_receipts(source):
    """The five serialized pairs use native domains, not domain-zero snapshots."""
    from tools.native_recipe.cp_joint_frames_probe import JointFrames
    exercise_alternates(source, JointFrames(*source))


def exercise_alternates(source, j, *, slot=0, check_retired=None):
    from tools.native_recipe.cp_joint_frames_probe import DST,OWNER,MODE
    from tools.native_recipe.cp_publication_ack_probe import HANDLE,configure
    from tools.native_recipe.cp_workers_services import BUFFER_VIRTUAL
    m=j.machine
    a,u,k=m.a,m.u,m.kernel
    j.pool.call(0xADB6A2)
    j.generation(slot,drain=True)
    _,epoch,_,_=configure(j)
    o=TransferObserver(k,source[1].images['ack'])
    m.call(0x86D6BC,0x164EB20)
    for pc,(builder,_,raw,_) in PAIRS.items():
        f=j.pool.factory()
        k.call(0x749C94,f+DST,OWNER,MODE,0)
        assert j.pool.call('nf_frame_epoch',f+DST)==epoch
        k.put(f+0x120,249+slot)
        pointer=k.read32(f+0x33F4)
        k.put(f+0x5A28,0x303C0000);k.put(f+0x5A2C,0x303C1000)
        for n in range(4):k.put(f+0xBF8+n*4,HANDLE+n*0x1000)
        for n,target in enumerate(TARGETS[:2]):k.put(HANDLE+0x184+n*0x2000,target)
        for reg in (4,5,8,9,10):u.reg_write(getattr(a,'UC_ARM_REG_R'+str(reg)),f+0x20)
        u.reg_write(a.UC_ARM_REG_R0,f+DST);u.reg_write(a.UC_ARM_REG_R1,f+0x20)
        u.reg_write(a.UC_ARM_REG_R2,0);u.reg_write(a.UC_ARM_REG_R3,int(pc==0x486880))
        u.reg_write(a.UC_ARM_REG_SP,k.stack)
        end=pc+len(bytes.fromhex(raw))
        o.consumers.clear();o.transfers.clear()
        u.emu_start(pc|1,end,count=1000000)
        assert u.reg_read(a.UC_ARM_REG_PC)==end and u.reg_read(a.UC_ARM_REG_SP)==k.stack
        assert not k.read32(NX+12) and not k.read32(NX+24) and not k.read32(NP+8)
        domain={0x74A6D6:3,0x74A9D4:2,0x74B364:1}[builder]
        payload=0 if domain==3 else BUFFER_VIRTUAL+domain*1620
        assert o.consumers==[(0xADAE8A,payload),(0xADAF42,payload)]
        assert len(o.transfers)==(2 if payload else 0)
        for n,row in enumerate(o.transfers):
            assert row['payload']==payload and row['ticket']==0
            o.assert_success(bytes(u.mem_read(payload,1620)),TARGETS[n],index=n)
            assert not k.read32(ACK+12*n)
        if check_retired is not None:
            check_retired(j, f, pointer, epoch, o)


class Receiver:
    """Supply data and descriptors at the parameter-table boundary.

    Unlike the linked test above, these negative controls declare the initial
    epoch and frame resource fields as inputs. The actual CPU service,
    ingress, uploader, native ACK decision and all stores still execute.
    """
    def __init__(self,source,legacy=False):
        cp,bundle=source
        pub=bundle.images['publication']
        self.m,self.k=m,k=nx_task_source((cp,pub,bundle.fragments),not legacy)
        self.u=u=m.u
        self.handle=m.frame+0x2000
        self.pair=m.frame+0x6000
        self.packet=m.frame+0x5000
        self.descriptor=m.frame+0x7000
        self.entry=pub.ack.entries
        self.pattern=bytes((j*73+1)&255 for j in range(1620))
        self.target=TARGETS[0]
        self.epoch=13
        self.observer=TransferObserver(k,pub.ack)
        k.put(self.handle+0x184,self.target)
        k.put(TABLE+0x20,self.descriptor)
        k.put(TABLE+0x28,m.frame+0x4000)
        k.put(self.pair,self.handle);k.put(self.pair+4,m.frame+0x8000)
        u.mem_write(SNAPSHOT_VA,self.pattern)
        u.mem_write(0x1ACC337,b'\0')
        for desc in (BANK+0x618,BANK+0x670,self.descriptor):
            k.put(desc+0x14,SNAPSHOT_VA)
            u.mem_write(desc+0x18,b'\x81')
        k.put(self.packet+4,SNAPSHOT_VA)
        if legacy:
            self.observer.mode='legacy'
        else:
            k.put(NF+4,1);k.put(NF+32,0x80100000);k.put(NF+44,self.epoch)
            ticket=m.invoke('np_write_try',self.epoch)
            assert ticket and m.invoke('np_write_end',self.epoch,ticket,1)
            assert m.call(pub.extra.entries['nx_reader_begin'])==0
            assert m.invoke('np_read_try')==1

    def transfer(self):
        self.m.call(0xADB2EA,self.pair)

    def receipt(self,n=0):
        return tuple(self.k.read32(ACK+12*n+j) for j in (0,4,8))

    def assert_credited(self):
        assert self.receipt()==(self.epoch,SNAPSHOT_VA,self.target)
        assert not self.k.read32(ACK+52)
        assert self.u.mem_read(BANK+0x688,1)==b'\x81'

    def pause_at(self,pc):
        from unicorn import arm_const as a
        self.observer.stop=pc
        self.u.reg_write(a.UC_ARM_REG_R0,self.pair)
        self.u.reg_write(a.UC_ARM_REG_SP,self.m.stack)
        self.u.reg_write(a.UC_ARM_REG_LR,self.m.stop|1)
        self.u.emu_start(0xADB2EB,self.m.stop,count=1000000)
        assert self.u.reg_read(a.UC_ARM_REG_PC)==pc
        target=self.k.read32(self.handle+0x184)
        assert not self.receipt(TARGETS.index(target))[0] and self.k.read32(ACK+52)
        return self.k.read32(ACK+52)

    def resume(self):
        from unicorn import arm_const as a
        pc=self.u.reg_read(a.UC_ARM_REG_PC)
        self.u.emu_start(pc|((self.u.reg_read(a.UC_ARM_REG_CPSR)>>5)&1),
                         self.m.stop,count=1000000)
        assert self.u.reg_read(a.UC_ARM_REG_PC)==self.m.stop
        assert self.u.reg_read(a.UC_ARM_REG_SP)==self.m.stack


def test_native_unmanaged_ack_and_channel_cache_remain_unchanged(source):
    r=Receiver(source,legacy=True)
    r.transfer()
    r.observer.assert_success(r.pattern,r.target)
    assert r.u.mem_read(BANK+0x688,1)==b'\x83'
    r.transfer()
    assert len(r.observer.transfers)==1
    assert r.u.mem_read(ACK,BYTES)==bytes(BYTES)


@pytest.mark.parametrize('pack_word',(0,0x1127C))
@pytest.mark.parametrize('startup',(0,1,5))
def test_unadmitted_nonzero_pack_cannot_consume_legacy_pointer_ack(source,pack_word,startup):
    r=Receiver(source,legacy=True)
    r.observer.mode='success'
    r.k.put(0x112000+pack_word,1)
    r.k.put(0x111FF0,startup)
    r.u.mem_write(BANK+0x688,b'\x83')
    r.transfer();r.transfer()
    assert len(r.observer.transfers)==2
    assert not r.observer.assert_success(r.pattern,r.target)['ticket']
    assert r.u.mem_read(ACK,BYTES)==bytes(BYTES)
    assert r.u.mem_read(BANK+0x688,1)==b'\x83'


@pytest.mark.parametrize('mode,status,copies',[
    ('reject_lock',-25,0),('peer_failure',-41,0),('reject_unlock',-25,8),
])
def test_sync_errors_never_grant_reuse(source,mode,status,copies):
    r=Receiver(source);o=r.observer
    o.mode=mode
    r.transfer()
    row=o.transfers[-1]
    assert row['ticket'] and row['status']==status&0xFFFFFFFF
    assert len(row['copies'])==copies
    assert row['unlocks']==int(copies>0)
    assert r.k.read32(r.target+0xAD40)==0
    assert not r.receipt()[0] and not r.k.read32(ACK+52)
    if copies:
        # A failed original unlock can retain its interprocessor state.
        # Even complete bytes in output storage are not a reusable credit.
        assert o.payload(r.target)==r.pattern
        assert r.k.read32(0x1A8EF84)
    else:
        assert not any(o.payload(r.target))
        o.mode='success';r.transfer()
        o.assert_success(r.pattern,r.target)
        r.assert_credited()


@pytest.mark.parametrize('piece',range(8))
def test_pause_before_each_original_copy_is_not_a_receipt(source,piece):
    from unicorn import arm_const as a
    r=Receiver(source);o=r.observer
    def pause(obs,pc,row):
        if pc==0x61E824 and len(row['copies'])==piece+1:obs.stop=pc
    o.extra=pause
    u=r.u;m=r.m
    u.reg_write(a.UC_ARM_REG_R0,r.pair)
    u.reg_write(a.UC_ARM_REG_SP,m.stack)
    u.reg_write(a.UC_ARM_REG_LR,m.stop|1)
    u.emu_start(0xADB2EB,m.stop,count=1000000)
    assert u.reg_read(a.UC_ARM_REG_PC)==0x61E824
    assert r.k.read32(ACK+52) and not r.receipt()[0]
    assert r.k.read32(r.target+0xAD40)==1 and not o.transfers
    assert len(o.pending[0]['copies'])==piece+1


@pytest.mark.parametrize('pc',(0x78ACE0,0x78ACE4))
def test_no_credit_before_unlock_and_gate_clear(source,pc):
    r=Receiver(source)
    ticket=r.pause_at(pc)
    assert r.observer.payload(r.target)==r.pattern
    assert r.k.read32(r.target+0xAD40)==1
    r.resume()
    r.observer.assert_success(r.pattern,r.target)
    r.assert_credited()
    before=bytes(r.u.mem_read(ACK,BYTES))
    assert not r.m.call(r.entry['na_finish'],ticket,r.handle+0x180,r.packet,0)
    assert bytes(r.u.mem_read(ACK,BYTES))==before


def test_old_completion_cannot_consume_a_later_pending_ticket(source):
    r=Receiver(source)
    r.transfer();r.assert_credited()
    expired=r.k.read32(ACK+48)
    r.k.put(NP+52,14);r.k.put(NF+44,14);r.epoch=14
    current=r.pause_at(0x78ACE4)
    assert expired!=current
    saved=r.u.context_save();r.m.stack-=0x2000
    try:
        assert not r.m.call(r.entry['na_finish'],expired,r.handle+0x180,r.packet,0)
        assert r.observer.delayed_calls==[(expired,current)]
        assert r.k.read32(ACK+52)==current and not r.receipt()[0]
        assert not r.m.invoke('np_write_try',15)
        assert r.m.word(24)==15 and r.m.word(8)==1
    finally:
        r.m.stack+=0x2000
        r.u.context_restore(saved)
    r.resume()
    r.assert_credited()


@pytest.mark.parametrize('change',('target','owner','epoch','quarantine','withdraw','task','mirror'))
def test_revalidate_identity_after_last_copy(source,change):
    r=Receiver(source);k=r.k
    r.pause_at(0x78ACE4)
    if change=='target':k.put(r.handle+0x184,TARGETS[1])
    elif change=='owner':r.u.mem_write(0x1ACC337,b'\1')
    elif change=='epoch':k.put(NP+52,15);k.put(NF+44,15)
    elif change=='quarantine':k.put(NP+76,14)
    elif change=='withdraw':k.put(NF+32,0)
    elif change=='task':k.put(NX+12,k.read32(k.base)+88)
    elif change=='mirror':k.put(BANK+0x62C,SNAPSHOT_VA+4)
    r.resume()
    assert not r.receipt()[0] and not k.read32(ACK+52)


def test_close_and_same_address_reopen_revoke_pending_and_cache(source):
    from unicorn import arm_const as a
    r=Receiver(source)
    r.transfer();r.assert_credited()
    r.k.put(r.handle+0x184,TARGETS[1])
    latest=r.pause_at(0x78ACE4)
    state=r.u.context_save()
    r.u.reg_write(a.UC_ARM_REG_SP,r.m.stack-0x2000)
    r.u.emu_start(0x23D315,0x23D318,count=10000)
    assert r.u.reg_read(a.UC_ARM_REG_PC)==0x23D318
    assert not r.k.read32(ACK+52) and not r.receipt()[0]
    assert not r.k.read32(NF+32) and not r.k.read32(NF+44)
    # Simulate immediate address reuse, without inventing new CPU progress.
    r.k.put(NF+32,0x80100000);r.k.put(NF+44,r.epoch)
    r.u.context_restore(state)
    r.resume()
    assert not r.receipt(1)[0] and r.k.read32(ACK+48)==latest
    r.k.put(r.handle+0x184,r.target)
    r.transfer();r.assert_credited()
    assert r.k.read32(ACK+48)>latest


def test_target_is_pinned_for_all_eight_segments_even_if_handle_changes(source):
    r=Receiver(source);o=r.observer
    def change(obs,pc,row):
        if pc==0x61E824 and len(row['copies'])==3:r.k.put(r.handle+0x184,TARGETS[1])
    o.extra=change
    r.transfer()
    o.assert_success(r.pattern,r.target)
    assert not any(o.payload(TARGETS[1]))
    assert not r.receipt()[0] and not r.receipt(1)[0]


@pytest.mark.parametrize('slot',(0,1))
def test_alternate_upload_revokes_old_destination_credit(source,slot):
    r=Receiver(source);k=r.k;o=r.observer
    r.transfer();r.assert_credited()
    # Supply a separate alternate-domain result at ADADCE. Both native
    # callsites consume this descriptor with the original transfer flag.
    alt=r.m.frame+0x20
    other=r.m.frame+0xB000
    different=bytes(v^0x33 for v in r.pattern)
    r.u.mem_write(other,different)
    k.put(alt+0xBD8+slot*8,r.handle)
    k.put(alt+0xBDC+slot*8,r.m.frame+0x8000)
    k.put(alt+0x333C+0x14,other)
    r.u.mem_write(alt+0x333C+0x18,b'\x01')
    r.m.call(0xADADCE,alt,0,0)
    assert o.consumers[-1]==((0xADAE8A,0xADAF42)[slot],other)
    assert len(o.transfers)==2
    assert o.assert_success(different,r.target)['ticket']==0
    assert not r.receipt()[0]
    r.transfer()
    assert len(o.transfers)==3
    o.assert_success(r.pattern,r.target)
    r.assert_credited()


def test_copy_only_dispatch_grants_no_transfer_receipt(source):
    r=Receiver(source)
    dest=r.m.frame+0xB000
    r.u.mem_write(r.m.stack,(1).to_bytes(4,'little')+dest.to_bytes(4,'little'))
    r.m.call(0x42CF40,r.handle,r.m.frame+0x8000,r.m.frame+0x4004,r.descriptor)
    assert r.u.mem_read(dest,len(r.pattern))==r.pattern
    assert not r.observer.transfers and not r.receipt()[0]


def test_ticket_exhaustion_keeps_original_forced_copy(source):
    r=Receiver(source)
    r.k.put(ACK+48,0xFFFFFFFE)
    r.transfer();r.transfer()
    assert not r.receipt()[0] and not r.k.read32(ACK+52)
    assert len(r.observer.transfers)==2
    assert not r.observer.assert_success(r.pattern,r.target)['ticket']


def test_transfer_layout_is_bounded(source):
    cp,bundle=source
    ack=bundle.images['ack']
    assert ACK+BYTES==NX+96
    for invalid in (replace(ack,base=ack.base+4),replace(ack,code=bytes(0x581)),
                    replace(ack,entries={**ack.entries,'na_begin':ack.base+1})):
        with pytest.raises(ValueError,match='layout'):ack_patches(cp,invalid)
