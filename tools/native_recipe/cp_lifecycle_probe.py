"""Original task/queue/tail instruction evidence for the bounded lifecycle.

Only RTOS queue send/receive are modeled as a byte-preserving transport. No
worker is replaced with a successful return: delayed-worker cases pause after
entering original 351780/23CF10 and deliberately remain RUNNING. Native bank
tails are a separate slice test, not proof that a full producer has returned.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct

from .cp_pack import CP_BASE, CP_SHA256
from .cp_lifecycle import (build_lifecycle, prototype_patches, STATE_VA, STATE_BYTES,
                           STATE_FIELDS, initial_state)


class LifecycleMachine:
    def __init__(self, cp, image, *, parent_guard=False, patches=None, cp_image=None):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
        from unicorn import arm_const as a
        if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
            raise ValueError('Exact pinned A7CR 2.53 CP required')
        self.a=a; self.image=image; self.cp=cp
        self.u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
        if getattr(self, "armv8_queue_model", False):
            self.u.ctl_set_cpu_model(a.UC_CPU_ARM_MAX)
        self.u.mem_map(0x100000,0x3000000)
        self.u.mem_map(0x30000000,0x100000)
        if cp_image is not None and (patches is not None or len(cp_image) != len(cp)):
            raise ValueError('A complete CP image cannot be combined with post-load patches')
        loaded = cp if cp_image is None else bytes(cp_image)
        self.u.mem_write(CP_BASE,loaded)
        self.loaded_cp_sha256 = hashlib.sha256(loaded).hexdigest()
        self.loaded_protocol_state = bytes(self.u.mem_read(0x111D00, 0x300))
        fragments = ({} if cp_image is not None else patches if patches is not None else
                     prototype_patches(cp,image,experimental_parent_guard=parent_guard))
        for at,data in fragments.items():
            self.u.mem_write(CP_BASE+at,data)
        self.u.reg_write(a.UC_ARM_REG_C1_C0_2,0xF00000)
        self.u.reg_write(a.UC_ARM_REG_FPEXC,0x40000000)
        self.write32(0x173DD9C,0x30001000)
        self.write32(0x30001000,0x1357)
        self.write32(0x1A695D4,0); self.write32(0x1A695D8,0)
        self.write32(0x186DAE8+0x18,1); self.write32(0x186DAE8+0x14,1)
        self.write32(0x179C69C+0x18,2); self.write32(0x179C69C+0x14,2)
        self.u.mem_write(0x1B1D26C,b'\x0a')  # Suppress native send-error logging only.
        self.source=0x1A6960C; self.descriptor=0x30003000
        self.u.mem_write(self.source,bytes((i*7+3)&255 for i in range(0xC8)))
        self.u.mem_write(self.descriptor,struct.pack('<5I',0x63728D,0,0x4DE3AD,0,0))
        self.u.mem_write(0x1AD32CD,b'\x00'); self.u.mem_write(0x1ACC337,b'\x01')
        self.records=[]; self.reject=set(); self.events=[]; self.incoming=[]
        self.receiver=False; self.delivered=False; self.paused=False
        self.parent_prefix=False; self.parent_helpers=False; self.parent_checkpoint=False
        self.u.hook_add(UC_HOOK_CODE,self._code)

    def read32(self,at): return struct.unpack('<I',self.u.mem_read(at,4))[0]
    def write32(self,at,n): self.u.mem_write(at,struct.pack('<I',n))
    def state(self):
        words=struct.unpack('<32I',self.u.mem_read(STATE_VA,STATE_BYTES))
        return dict(zip(STATE_FIELDS,words))

    def _code(self,u,at,size,unused):
        a=self.a
        if at in (0x51013C,0x510240,0x5ECD9C,0x5EDBB0,0x351780,0x23CF10,
                  0x4DE3AC,0x4D76A4):
            assert self.read32(STATE_VA+64)==0, 'State lock crossed a native call boundary'
        if self.parent_helpers and at in (0xC2F044,0xB0A2FE,0x7A76A0,0xB443D8,0xB4347A):
            # Explicit non-worker fixture boundaries for the native parent
            # prefix/error epilogue. None is a producer or a completion.
            self.events.append(dict(kind='modeled_parent_helper',pc=at))
            u.reg_write(a.UC_ARM_REG_R0,1 if at==0xB0A2FE else 0)
            u.reg_write(a.UC_ARM_REG_PC,u.reg_read(a.UC_ARM_REG_LR))
            return
        if self.parent_prefix and at==0x4D7804:
            self.parent_checkpoint=True;u.emu_stop();return
        if at==0x5ECD9C:
            handle=u.reg_read(a.UC_ARM_REG_R0); source=u.reg_read(a.UC_ARM_REG_R1)
            count=u.reg_read(a.UC_ARM_REG_R2)
            assert count==28
            raw=bytes(u.mem_read(source,count))
            self.events.append(dict(kind='native_send',handle=handle,record=raw.hex()))
            if handle not in self.reject: self.records.append((handle,raw))
            u.reg_write(a.UC_ARM_REG_R0,1 if handle in self.reject else 0)
            u.reg_write(a.UC_ARM_REG_PC,u.reg_read(a.UC_ARM_REG_LR))
        elif at==0x5EDBB0:
            assert self.receiver and self.incoming
            handle,raw=self.incoming.pop(0)
            assert handle==u.reg_read(a.UC_ARM_REG_R0)
            u.mem_write(u.reg_read(a.UC_ARM_REG_R1),raw)
            u.reg_write(a.UC_ARM_REG_R0,0)
            u.reg_write(a.UC_ARM_REG_PC,u.reg_read(a.UC_ARM_REG_LR))
            self.delivered=True
        elif at==0x510266 and self.receiver and self.delivered:
            self.events.append(dict(kind='native_receiver_completed_one_callback'))
            u.emu_stop()
        elif at in (0x351780,0x23CF10):
            self.events.append(dict(kind='real_worker_entry',pc=at,
                vector=u.reg_read(a.UC_ARM_REG_R0),output=u.reg_read(a.UC_ARM_REG_R1)))
        elif at in (0x351788,0x23CF20):
            self.events.append(dict(kind='pause_inside_real_worker',pc=at))
            self.paused=True; u.emu_stop()
        elif at==0x4DE3AC:
            self.events.append(dict(kind='original_completion',component=u.reg_read(a.UC_ARM_REG_R0)))

    def call(self,name,*args,count=200000):
        a=self.a; u=self.u
        entry=self.image.entries[name] if isinstance(name,str) else name
        regs=[a.UC_ARM_REG_R0,a.UC_ARM_REG_R1,a.UC_ARM_REG_R2,a.UC_ARM_REG_R3]
        saved=[getattr(a,'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
        values=[0x6a000000+i*0x121 for i in range(8)]
        for reg,value in zip(regs,args): u.reg_write(reg,value)
        for reg,value in zip(saved,values):u.reg_write(reg,value)
        u.reg_write(a.UC_ARM_REG_SP,0x300FE000);u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
        control=u.reg_read(a.UC_ARM_REG_CPSR)&0xDF
        u.emu_start(entry|1,0x300FF000,count=count)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000
        assert u.reg_read(a.UC_ARM_REG_SP)==0x300FE000
        assert [u.reg_read(x) for x in saved]==values
        assert u.reg_read(a.UC_ARM_REG_CPSR)&0xDF==control
        assert self.read32(STATE_VA+64)==0
        return u.reg_read(a.UC_ARM_REG_R0)

    def admit(self): return self.call('nl_admit',self.read32(0x30001000))
    def enqueue(self,component):
        self.write32(0x1A695CC+4*(component+2),1)
        return self.call(0x8C6F1A if component==0 else 0x74C42E,
                         self.source,self.descriptor,component+2)

    def receive(self,record):
        a=self.a; u=self.u; handle,raw=record
        self.receiver=True; self.delivered=False; self.paused=False; self.incoming=[record]
        u.reg_write(a.UC_ARM_REG_R0,0x186DAE8 if handle==1 else 0x179C69C)
        u.reg_write(a.UC_ARM_REG_SP,0x300EE000);u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
        u.emu_start(0x510241,0x300EF000,count=200000)
        self.receiver=False
        return self.paused

    def parent_to_health_counter(self, request):
        self.parent_helpers=self.parent_prefix=True
        self.u.reg_write(self.a.UC_ARM_REG_R0,request)
        self.u.reg_write(self.a.UC_ARM_REG_SP,0x300FE000)
        self.u.reg_write(self.a.UC_ARM_REG_LR,0x300FF001)
        self.u.emu_start(0x4D76A1,0x300FF000,count=200000)
        assert self.parent_checkpoint
        self.parent_helpers=self.parent_prefix=False
        assert self.read32(STATE_VA+64)==0

    def bank_tail(self,component,active,old_selector,virtual):
        """Replay only a native callback tail with explicit synthetic state.

        Reaching this slice is not modeled as a worker return. The lifecycle
        worker remains RUNNING throughout and cannot authorize collection.
        """
        a=self.a;u=self.u
        selector=0x1ACC337 if component else 0x1AD32CD
        base=0x128A338 if component else 0x186DA08
        descriptor=base+(0xC8 if component else 0xCC)
        self.write32(base+(0xDC if component else 0),component+2)
        words=(0,17,0x30004000,0,0x4DE3AD) if virtual else (0x63728D,0,0x4DE3AD,0,0)
        u.mem_write(descriptor,struct.pack('<5I',*words));self.write32(0x30004000,0x63728D)
        u.mem_write(selector,bytes([old_selector]))
        self.write32(0x1A695CC+4*(component+2),1)
        if active:
            self.write32(STATE_VA+8,1);self.write32(STATE_VA+24+4*component,3)
        u.reg_write(a.UC_ARM_REG_R4,base if component else selector)
        u.reg_write(a.UC_ARM_REG_R5,selector if component else base)
        u.reg_write(a.UC_ARM_REG_R7,0x76543210)
        stack=0x300FDFF0
        u.mem_write(stack,struct.pack('<4I',0x44004400,0x55005500,0x77007700,0x300FF001))
        u.reg_write(a.UC_ARM_REG_SP,stack)
        u.emu_start((0x74C4E2 if component else 0x8C6FCE)|1,0x300FF000,count=200000)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000
        assert u.reg_read(a.UC_ARM_REG_SP)==stack+16
        assert [u.reg_read(x) for x in (a.UC_ARM_REG_R4,a.UC_ARM_REG_R5,a.UC_ARM_REG_R7)]==[0x44004400,0x55005500,0x77007700]
        expected=old_selector if active else old_selector^1
        assert bytes(u.mem_read(selector,1))==bytes([expected])
        assert self.read32(0x1A695CC+4*(component+2))==0
        if active:assert self.state()['gamma' if not component else 'colour']==3
        assert [x['component'] for x in self.events if x['kind']=='original_completion']==[component+2]
        return expected


def probe(cp):
    image=build_lifecycle(); rows=[]
    fragments={flag:prototype_patches(cp,image,experimental_parent_guard=flag) for flag in (False,True)}
    def machine(parent_guard=False):
        return LifecycleMachine(cp,image,patches=fragments[parent_guard])
    # Real send constructs immutable 28B records. Queueing does not complete.
    m=machine(); epoch=m.admit(); assert epoch==1
    for component in range(2):m.enqueue(component)
    m.call('nl_dispatch_end',epoch)
    assert m.state()['gamma']==m.state()['colour']==2
    assert m.call('nl_pair_returned',epoch)==m.call('nl_retire',epoch)==0
    for handle,raw in m.records:
        words=struct.unpack('<7I',raw)
        assert words[0]==0x870A91 and words[5]==epoch and words[6]==0
        assert words[2]==(image.entries['nl_gamma_job' if handle==1 else 'nl_colour_job']|1)
    before=bytes(m.u.mem_read(0x186DA08,0xE0))
    m.enqueue(0)
    assert bytes(m.u.mem_read(0x186DA08,0xE0))==before and len(m.records)==2
    assert m.state()['failed']==0 and m.read32(0x1A695D4)==1
    assert m.admit()==0
    rows.append(dict(case='native_queue_records_own_epoch_and_duplicate_does_not_overwrite_descriptor',
        queue_records=[struct.unpack('<7I',raw) for _,raw in m.records],state=m.state()))

    # Deliver each actual native queue record later, through original receive,
    # PMF thunk and worker entry. Pause, do not invent a body return.
    for component in range(2):
        d=machine(); e=d.admit(); d.enqueue(component)
        d.call('nl_dispatch_end',e)
        assert d.receive(d.records[0])
        paused=d.u.context_save()
        assert d.state()['gamma' if component==0 else 'colour']==3
        assert d.call('nl_pair_returned',e)==0 and d.call('nl_cancel',e)==1
        assert d.call('nl_retire',e)==0 and d.admit()==0
        d.u.context_restore(paused)
        assert not any(x['kind']=='original_completion' for x in d.events)
        rows.append(dict(case='delayed_'+('gamma' if component==0 else 'colour')+'_entered_real_body_never_claimed_returned',
                         events=d.events,state=d.state(),worker_body_replaced=False))

    # Full original rejection path, including native PMF completion. Both old
    # callbacks are terminal without executing any worker; recovery is pending.
    r=machine(); old=r.admit(); r.reject={1,2}
    for component in range(2):r.enqueue(component)
    r.call('nl_dispatch_end',old)
    assert r.state()['gamma']==r.state()['colour']==5 and r.state()['failed']==1
    assert r.read32(0x1A695D4)==r.read32(0x1A695D8)==0
    assert r.call('nl_pair_returned',old)==r.call('nl_commit_retire',old)==0
    assert r.call('nl_retire',old)==1
    new=r.admit();assert new==2 and r.state()['native_only']==1
    r.reject=set();r.enqueue(0)
    pending_before=r.state()
    stale=bytearray(r.records[0][1]);struct.pack_into('<I',stale,20,old)
    assert not r.receive((1,bytes(stale)))
    pending_after=r.state()
    assert pending_after['gamma']==pending_before['gamma']==2
    assert pending_after['rejected_callbacks']==pending_before['rejected_callbacks']+1
    assert not any(x['kind']=='real_worker_entry' for x in r.events)
    assert r.read32(0x1A695D4)==1
    rows.append(dict(case='queue_rejection_real_completion_then_reordered_stale_callback',
                     old_epoch=old,new_epoch=new,state=pending_after,events=r.events,
                     busy_zero_does_not_mean_worker_completed=True))

    # Source/state integrity boundaries; no epoch alias after u32 saturation.
    s=machine();s.write32(STATE_VA+4,0xfffffffe)
    assert s.admit()==0 and s.state()['serial']==0xfffffffe
    s.write32(STATE_VA+4,0);s.write32(0x1A695D4,1)
    assert s.admit()==0
    rows.append(dict(case='existing_native_job_and_epoch_saturation_refuse_admission'))

    # Re-entering the actual native parent never bypasses the original valid
    # request health counter. This stops at that counter, not at a fake parent
    # or worker return. New identities revoke; repeated identities do not.
    for kind in ('first','repeat_same','changed_valid','existing_busy'):
        p=machine(parent_guard=True)
        if kind in ('repeat_same','changed_valid'):
            p.admit();p.enqueue(0);p.call('nl_dispatch_end',1)
            # Model the other callback as queued, not a fabricated completion.
            p.write32(STATE_VA+28,2);p.write32(STATE_VA+40,0)
        if kind=='changed_valid':p.write32(0x30001000,0x1358)
        if kind=='existing_busy':p.write32(0x1A695D4,1)
        p.write32(0x1A695A4,0x314)
        p.parent_to_health_counter(p.read32(0x30001000))
        assert p.read32(0x1A695A4)==0x315
        assert p.state()['failed']==(1 if kind=='changed_valid' else 0)
        assert p.state()['epoch']==(0 if kind=='existing_busy' else 1)
        rows.append(dict(case='native_parent_health_'+kind,state=p.state(),
                         actual_health_counter=0x315,stopped_at='4D7804',
                         complete_parent_execution=False,events=p.events))

    # Stale request follows the complete original reject/epilogue and keeps
    # the admitted ticket; it is not converted into a new native request.
    p=machine(parent_guard=True);p.admit()
    p.write32(0x1A695A4,99);p.parent_helpers=True
    p.call('nl_dispatch',0x2468)
    assert p.read32(0x1A695A4)==99 and p.state()['epoch']==1 and not p.state()['failed']
    rows.append(dict(case='stale_parent_request_preserves_original_reject_and_epilogue',
                     state=p.state(),events=p.events))

    # Both values of each bank byte and both native member-call forms. These
    # are tail slices; no synthetic successful worker return is introduced.
    for component in range(2):
        for active in (False,True):
            for old_selector in (0,1):
                for virtual in (False,True):
                    t=machine()
                    selected=t.bank_tail(component,active,old_selector,virtual)
                    rows.append(dict(case='native_bank_tail',component=component,
                        active=active,old_selector=old_selector,virtual_member=virtual,
                        resulting_selector=selected,tail_slice_only=True,
                        worker_return_proven=False,events=t.events))

    # Terminal duplicate clears the new rejected submit's busy via native
    # completion, without replacing static storage or claiming new work.
    t=machine();e=t.admit();t.reject={1,2}
    for component in range(2):t.enqueue(component)
    t.call('nl_dispatch_end',e)
    before=bytes(t.u.mem_read(0x186DA08,0xE0));count=len(t.events)
    t.enqueue(0)
    assert bytes(t.u.mem_read(0x186DA08,0xE0))==before and t.read32(0x1A695D4)==0
    assert len(t.events)==count+1 and t.events[-1]['kind']=='original_completion'
    assert t.state()['gamma']==5 and t.call('nl_publish_banks',e)==0
    rows.append(dict(case='terminal_duplicate_rejects_without_new_worker_or_descriptor_write',state=t.state()))

    # A pending recovery is inert until a real caller schedules/admit new work.
    t.call('nl_retire',e);before=t.state();events=len(t.events)
    assert t.call('nl_current_epoch')==0 and t.call('nl_pair_returned',e)==0
    assert t.state()==before and len(t.events)==events and not t.records
    rows.append(dict(case='recovery_pending_is_not_a_scheduler_or_stage_success',state=t.state(),
                     new_worker_records=0,automatic_recovery=False))

    # Negative-only constructed terminal state: an owner request change before
    # the next parent observer must still revoke publication permanently. No
    # worker-return or successful-publication evidence is inferred here.
    t=machine();e=t.admit()
    t.write32(STATE_VA+20,0)
    for offset in (24,28):t.write32(STATE_VA+offset,4)
    for offset in (32,36):t.write32(STATE_VA+offset,1)
    t.write32(0x30001000,0x1358)
    assert t.call('nl_pair_returned',e)==0 and t.state()['failed']==1
    t.write32(0x30001000,0x1357)
    assert t.call('nl_pair_returned',e)==t.call('nl_publish_banks',e)==0
    assert t.u.mem_read(0x1AD32CD,1)==b'\0' and t.u.mem_read(0x1ACC337,1)==b'\1'
    rows.append(dict(case='owner_request_change_before_parent_observer_cannot_revive_publication',
                     constructed_terminal_state=True,worker_return_proven=False,
                     publication_attempts_rejected=True,state=t.state()))

    # State-only APIs may write the owned ticket and their bounded stack; they
    # must restore the caller's IRQ mask, including callers already masked.
    from unicorn import UC_HOOK_MEM_WRITE
    q=machine();writes=[]
    hook=q.u.hook_add(UC_HOOK_MEM_WRITE,lambda _u,_access,at,size,_value,_data:writes.append((at,size)))
    for masked in (False,True):
        q.u.mem_write(STATE_VA,initial_state())
        cpsr=q.u.reg_read(q.a.UC_ARM_REG_CPSR)
        q.u.reg_write(q.a.UC_ARM_REG_CPSR,(cpsr&~0x80)|(0x80 if masked else 0))
        e=q.admit();assert e==1
        q.call('nl_dispatch_end',e);q.call('nl_cancel',e)
        assert q.call('nl_retire',e)==1
        assert all(STATE_VA<=at and at+size<=STATE_VA+STATE_BYTES or
                   0x300FD000<=at and at+size<=0x300FE000 for at,size in writes)
        assert q.read32(STATE_VA+64)==0
    q.u.hook_del(hook)
    rows.append(dict(case='short_state_critical_sections_restore_both_irq_masks_and_bound_writes',
                     state_bytes=STATE_BYTES,writes_outside_state_and_stack=False,
                     native_calls_under_lock=False))

    # Original event-3A handling is not a generation lock: modes 0..2 bypass
    # it, and mode 3 proceeds even when the bounded wait returns nonzero.
    from unicorn import UC_HOOK_CODE
    for mode,wait_result in ((0,0),(1,0),(2,0),(3,0),(3,1)):
        q=machine();a=q.a;waits=[];diagnostics=[]
        q.write32(0x173DD98+0x2C,0x30001100)
        q.u.mem_write(0x30001101,bytes([mode]))
        def event_boundary(cpu,at,size,unused):
            if at==0x5EA744:
                args=[cpu.reg_read(x) for x in (a.UC_ARM_REG_R0,a.UC_ARM_REG_R1,a.UC_ARM_REG_R2)]
                timeout=q.read32(cpu.reg_read(a.UC_ARM_REG_SP))
                assert args==[0x3A,0x800,2] and timeout==1
                waits.append(dict(event=args[0],mask=args[1],mode=args[2],timeout=timeout,result=wait_result))
                cpu.reg_write(a.UC_ARM_REG_R0,wait_result)
                cpu.reg_write(a.UC_ARM_REG_PC,cpu.reg_read(a.UC_ARM_REG_LR))
            elif at==0xB443D8:
                diagnostics.append(at)
                cpu.reg_write(a.UC_ARM_REG_PC,cpu.reg_read(a.UC_ARM_REG_LR))
        hook=q.u.hook_add(UC_HOOK_CODE,event_boundary)
        q.u.reg_write(a.UC_ARM_REG_R0,(0x1357<<8)|mode)
        q.u.reg_write(a.UC_ARM_REG_SP,0x300FE000)
        q.u.emu_start(0x4DA0D9,0x4DA188,count=100000)
        q.u.hook_del(hook)
        assert q.u.reg_read(a.UC_ARM_REG_PC)==0x4DA188
        assert len(waits)==int(mode==3) and len(diagnostics)==int(mode==3 and wait_result!=0)
        rows.append(dict(case='original_4DA0D8_event_3A_does_not_establish_exclusion',
                         mode=mode,waits=waits,diagnostic_calls=len(diagnostics),
                         continued_at='4DA188',worker_completion_claimed=False))

    spans={'request_check':(0x4D76CC,0x4D76DC),'health_counter':(0x4D77F6,0x4D7804),
           'parent_queue':(0x4D71B6,0x4D71E0),'collector_queue':(0xB2DF18,0xB2DF46),
           'timer_rearm':(0x4DC7CA,0x4DC824),'gamma_bank_tail':(0x8C6FCE,0x8C6FF6),
           'colour_bank_tail':(0x74C4E2,0x74C508),'event_3a_gate':(0x4DA130,0x4DA188)}
    source_spans=[]
    for name,(lo,hi) in spans.items():
        raw=cp[lo-CP_BASE:hi-CP_BASE]
        source_spans.append(dict(name=name,start_va=hex(lo),end_va_exclusive=hex(hi),
                                 sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw)))

    return dict(schema='a7cr-native-cp-lifecycle-probe/1',passed=True,camera_io=False,
        cp_sha256=CP_SHA256,code_bytes=len(image.code),code_sha256=hashlib.sha256(image.code).hexdigest(),
        source_sha256=image.source_sha256,state_va=hex(STATE_VA),state_bytes=STATE_BYTES,
        case_count=len(rows),cases=rows,source_spans=source_spans,
        native_queues=dict(producer='0x1A69478',collector='0x1A694F8',same_queue=False),
        actual_instructions=['8C6F1A','74C42E','61E824','51013C','510240','870A90',
            '63728C','4DE3AC','8C6F9E','74C4B2','351780 entry','23CF10 entry',
            '4D76A0 parent prefix/reject epilogue','4D77F6 health counter',
            '8C6FCE Gamma tail','74C4E2 colour tail','4DA0D8 event-3A gate'],
        modeled_boundaries=['5ECD9C RTOS message send: copy exact 28 bytes or reject',
                            '5EDBB0 RTOS message receive: copy captured exact 28 bytes',
                            'C2F044 event clear / B0A2FE eligibility in parent-prefix fixture',
                            '7A76A0 clock / B443D8 and B4347A diagnostics in stale-parent fixture',
                            '5EA744 bounded event-3A wait / B443D8 diagnostic in 4DA0D8 fixture'],
        full_worker_returns_proven=False,recipe_stage_success_claimed=False,
        parent_direct_return_guard_enabled=False,parent_observer_tested=True,
        production_parent_patch_enabled=False,producer_integration_accepted=False,
        forced_native_recovery_proven=False,collector_reader_exclusion_proven=False,
        capability_descriptor_release_allowed=False)


def main():
    if not __debug__:raise SystemExit('Run without -O')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,default=os.environ.get('A7CR_NATIVE_CP_SOURCE'))
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.cp is None:parser.error('Provide --cp or A7CR_NATIVE_CP_SOURCE')
    result=probe(args.cp.read_bytes()); raw=json.dumps(result,indent=2)+'\n'
    if args.output:
        with args.output.open('x') as stream:stream.write(raw)
        print(json.dumps(dict(passed=result['passed'],cases=len(result['cases']),output=str(args.output))))
    else:print(raw,end='')


if __name__=='__main__':main()
