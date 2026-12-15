"""Original pool/factory/reference lifetime with a bounded tail experiment.

Resource handles, allocation capacity and transport replies are authored
inputs. Native pool division/link construction, mutexes, allocation, common
factory (empty optional callbacks), retain, final release and resource-close
validation execute. No frame/task/worker success callback is substituted.
"""
from __future__ import annotations
from collections import Counter
import hashlib
import struct

from .cp_pack import CP_BASE, CP_SHA256
from .cp_lifecycle import build_lifecycle
from .cp_workers_probe import ColourWorkerMachine, SNAPSHOT, COLOUR_BANK, COLOUR_BYTES
from .cp_workers_services import ColourBufferService,BUFFER_VIRTUAL,BUFFER_BYTES
from .cp_frame_pool import (build_frame_pool,probe_patches,POOL,STATE_VA,STATE_BYTES,
                           OLD_STRIDE,NEW_STRIDE,PAYLOAD_BYTES,FRAME_COUNT,SLOT_COUNT,SLOT_BYTES,
                           SNAPSHOT_VA,TAIL_BYTES,MAIN_POOL_BYTES,SECOND_POOL_BYTES,SHARED_BYTES,
                           MIN_POOL_BYTES)

BUFFER=0x80200000
PHYSICAL=0x500200000
MAIN_HANDLE=0x1234
SECOND_HANDLE=0x5678
SECOND_BUFFER=0x81800000
SECOND_PHYSICAL=0x501800000
SECOND_CAPACITY=SECOND_POOL_BYTES
SHARED_HANDLE=0x1001
TAIL=BUFFER+FRAME_COUNT*OLD_STRIDE
FIRST_SLOT=TAIL+4*(FRAME_COUNT+2)


class BoundedColourService(ColourBufferService):
    """Independently vary declared 39D length within the two mapped pages.

    Only change the authored transport reply, before the original parser
    reads it. The descriptor, count, work pointer and acceptance state are
    written by executed instructions.
    """
    def __init__(self,machine,capacity):
        if not 0<capacity<=BUFFER_BYTES:
            raise ValueError('The declared shared allocation exceeds the mapping')
        self.capacity=capacity
        super().__init__(machine)

    def _code(self,u,at,size,unused):
        if not self.enabled:return
        pointer=u.reg_read(self.machine.a.UC_ARM_REG_R1)
        super()._code(u,at,size,unused)
        row=self.requests[-1]
        u.mem_write(pointer+0x20,struct.pack('<I',self.capacity))
        reply=bytes(u.mem_read(pointer,row['reply_bytes']))
        row.update(buffer_bytes=self.capacity,reply_sha256=hashlib.sha256(reply).hexdigest())

    def report(self):
        result=super().report()
        result.update(buffer_bytes=self.capacity,mapped_bytes=BUFFER_BYTES)
        result['expanded_stores']['allocation_bytes']=self.capacity
        return result


class FramePoolProbe:
    def __init__(self,cp,capacity=MAIN_POOL_BYTES,*,want=1,patched=True,machine=None,image=None):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
            raise ValueError('Pinned CP required')
        if not 0<capacity<=0x1000000:
            raise ValueError('The declared service allocation is at most 16 MiB')
        self.cp=cp;self.image=build_frame_pool() if image is None else image;self.capacity=capacity
        self.m=machine if machine is not None else ColourWorkerMachine(cp,build_lifecycle(),kernel=True)
        m=self.m;u=m.u;self.requests=[];self.calls=Counter();self.returns=[];self.tail_writes=[]
        if not m.kernel.task_context_initialized:m.kernel.enable_task_context()
        count=m.read32(0xEB4578)
        assert count==111
        if not m.read32(0x1B27D94):
            for i in range(count):m.write32(0x1B27D94+i*4,m.kernel.base+0x60000+i*12)
            m.kernel.call(0x5EE5A0,thumb=False)
        # Native object mutex initializer, including its six priority hooks.
        m.kernel.call(0x5E6708,thumb=False)
        u.mem_map(BUFFER,0x1000000)
        m.write32(0x1A92AF4,0x303D0000)
        u.mem_map(SECOND_BUFFER,SECOND_CAPACITY)
        for at in (*range(BUFFER,BUFFER+0x1000000,0x100000),SECOND_BUFFER):
            # Unlike resource39D, 479798 uses the original cacheable-page
            # predicate 5FEDAC. Cache attribute is an explicit OS fixture.
            m.write32(0x303D0000+(at>>20)*4,at|0xC0E)
        if patched:
            for offset,raw in probe_patches(cp,self.image).items():
                u.mem_write(CP_BASE+offset,raw)
                u.ctl_remove_cache(CP_BASE+offset,CP_BASE+offset+len(raw))
        elif machine is None:u.mem_write(self.image.base,self.image.code)
        else:
            assert bytes(u.mem_read(self.image.base,len(self.image.code)))==self.image.code
        if want is not None:m.write32(STATE_VA,want)
        # Already-open resource handles are authored service inputs. The
        # main free list/base/size are built ONLY by original 479798.
        u.mem_write(0x110D7AC,struct.pack('<4I',2,MAIN_HANDLE,SECOND_HANDLE,0))
        u.mem_write(POOL,struct.pack('<6I',0,0,0,0xFFFFFFFF,0,0))
        # The original 4799F8 obtains a separate service segment for its
        # 16-byte secondary entries. This also runs again after a full close.
        u.mem_write(POOL+24,struct.pack('<6I',0,0,0,0xFFFFFFFF,0,0))
        self.callbacks=0x303E0000;u.mem_write(self.callbacks,bytes(20))
        u.hook_add(UC_HOOK_CODE,self._code)
        u.hook_add(UC_HOOK_MEM_WRITE,self._write,begin=BUFFER,end=BUFFER+0x1000000-1)

    def _write(self,u,access,at,size,value,unused):
        pc=u.reg_read(self.m.a.UC_ARM_REG_PC)
        if self.image.base<=pc<self.image.base+len(self.image.code):
            if at<TAIL:
                assert size==4 and (at-BUFFER)%OLD_STRIDE==0x33F4
                assert FIRST_SLOT+12<=value<=TAIL+TAIL_BYTES-PAYLOAD_BYTES
                return
            assert TAIL<=at and at+size<=TAIL+TAIL_BYTES<=BUFFER+self.capacity
            self.tail_writes.append(dict(pc=hex(pc),address=hex(at),bytes=size))

    def _code(self,u,at,size,unused):
        m=self.m;a=m.a
        if at in (0x473C3C,0x473DD0,0x473E28,0xB0C242,0x479798,0x4799F8,0x4798C0,0xB0F762,
                  0xB0F7E6,0x473F68,0x47400C,0x474092,0xB0F1B4,0xB0F71C,
                  0x23D208,0x23D314,0x5111FC,0x511638,0x511880,0x5E6FA4,0x5EE668,0x749C94,0x749CEA):
            self.calls[hex(at)]+=1
        if at in (0xB0F184,0xB0F1D0,0x473F84,0x47402C):
            result=u.reg_read(a.UC_ARM_REG_R0)
            self.returns.append(dict(pc=hex(at),result=result))
            assert result==0, 'Original frame lock failed'
        if at!=0xBEBE76:return
        pointer=u.reg_read(a.UC_ARM_REG_R1)
        raw=bytes(u.mem_read(pointer,0xD8));kind=struct.unpack_from('<H',raw)[0]
        if kind not in (0x23,0x24,0x25):return
        handle=struct.unpack_from('<I',raw,8)[0]
        assert u.reg_read(a.UC_ARM_REG_R0)==0x61003C
        assert handle in (MAIN_HANDLE,SECOND_HANDLE,SHARED_HANDLE)
        assert struct.unpack_from('<H',raw,20)[0]==0x55
        if kind==0x23:assert handle==SHARED_HANDLE
        if kind==0x24:
            assert handle!=SHARED_HANDLE and struct.unpack_from('<I',raw,12)[0]==0xFFFFFFFF
            physical,capacity=((PHYSICAL,self.capacity) if handle==MAIN_HANDLE
                               else (SECOND_PHYSICAL,SECOND_CAPACITY))
        reply=bytearray(0xD8)
        struct.pack_into('<HHHHHHI',reply,0,kind|0x8000,0,0,0x55,1,0,0x1001)
        if kind==0x24:struct.pack_into('<QI',reply,0x18,physical,capacity)
        u.mem_write(pointer,bytes(reply));u.reg_write(a.UC_ARM_REG_R0,0)
        u.reg_write(a.UC_ARM_REG_PC,u.reg_read(a.UC_ARM_REG_LR))
        self.requests.append(dict(operation=hex(kind),handle=hex(handle),
            request_sha256=hashlib.sha256(raw).hexdigest(),
            reply_sha256=hashlib.sha256(reply).hexdigest(),reply_bytes=len(reply),
            allocation_capacity=capacity if kind==0x24 else None))

    def call(self,name,*args):
        return self.m.kernel.call(self.image.entries[name] if isinstance(name,str) else name,*args)

    def open(self):return self.call('nf_pool_open',POOL,MAIN_HANDLE,490)
    def factory(self):return self.call(0x473C3C,self.callbacks,self.callbacks,0)
    def ready(self):return self.call('nf_pool_ready')
    def state(self):return list(struct.unpack('<16I',self.m.u.mem_read(STATE_VA,STATE_BYTES)))

    def copy_slice(self,frame,bank):
        """Original 749CEA ARM memcpy slice, including the pointer and flag."""
        self.m.kernel.call(0x61E824,frame+0x33B0,bank+0x640,0x5A8,thumb=False)
        assert self.m.read32(frame+0x33F4)==self.m.read32(bank+0x684)

    def payload(self,frame):
        at=self.m.read32(frame+0x33F4)
        assert FIRST_SLOT+12<=at<=TAIL+TAIL_BYTES-PAYLOAD_BYTES
        assert (at-FIRST_SLOT-12)%SLOT_BYTES==0
        return bytes(self.m.u.mem_read(at,PAYLOAD_BYTES))

    def report(self):
        return dict(cp_sha256=CP_SHA256,declared_capacity=self.capacity,
            physical=hex(PHYSICAL),virtual=hex(BUFFER),actual_device_capacity_known=False,
            native_stride=OLD_STRIDE,experimental_stride=NEW_STRIDE,payload_bytes=PAYLOAD_BYTES,
            total_snapshot_slots=SLOT_COUNT,tail_bytes=TAIL_BYTES,tail_writes=len(self.tail_writes),
            static_pool_capacity=MAIN_POOL_BYTES,static_shared_capacity=SHARED_BYTES,
            snapshot_page=hex(SNAPSHOT_VA),
            code_bytes=len(self.image.code),code_sha256=hashlib.sha256(self.image.code).hexdigest(),
            code_va=hex(self.image.base),code_mapping_audited=False,
            state_va=hex(STATE_VA),state_bytes=STATE_BYTES,private_emulator_execution=True,
            original_calls=dict(self.calls),original_lock_returns=self.returns,
            service_requests=self.requests,native_common_factory_optional_callbacks='empty descriptors',
            original_B0C242_executed=bool(self.calls['0xb0c242']),
            original_resource_open_executed=False,original_service_allocator_and_free_list=True,
            native_frame_count_reduced=False,installable=False,capability_issued=False,
            production_admission_integrated=False,pool_reopen_lifetime_guarantee=False)


def capacity_probe(cp,image=None):
    rows=[]
    # Exact boundary and one-byte-short values preserve the original count;
    # no authored expanded payload or synthetic list is used.
    for want,capacity in ((1,MIN_POOL_BYTES-1),(1,MIN_POOL_BYTES),
                          (0,MAIN_POOL_BYTES),(1,OLD_STRIDE),(1,MAIN_POOL_BYTES)):
        x=FramePoolProbe(cp,capacity,want=want,image=image)
        count=x.open();expected=min(490,capacity//OLD_STRIDE)
        assert count==expected==x.m.read32(POOL+4)==x.m.read32(POOL+8)
        accepted=bool(want==1 and capacity>=MIN_POOL_BYTES)
        assert bool(x.ready())==accepted
        assert bool(x.tail_writes)==accepted
        stride=OLD_STRIDE
        cursor=x.m.read32(POOL)
        for i in range(count):
            assert cursor==BUFFER+i*stride
            cursor=x.m.read32(cursor)
        assert cursor==0
        rows.append(dict(want=want,capacity=capacity,original_count=count,
            resulting_count=x.m.read32(POOL+4),ready=accepted,stride=stride,
            every_link_in_bounds=True,native_count_preserved=True,report=x.report()))
    return rows


def lifetime_probe(cp,image=None):
    x=FramePoolProbe(cp,image=image);m=x.m
    first=x.factory();second=x.factory()
    assert first==BUFFER and second==BUFFER+NEW_STRIDE and x.ready()==1
    assert m.read32(first)==m.read32(second)==0xE78088
    assert m.read32(first+4)==m.read32(second+4)==1
    assert m.read32(POOL+8)==488
    x.call(0x473F68,first);assert m.read32(first+4)==2
    x.call(0x47400C,first)
    assert m.read32(first+4)==1 and m.read32(POOL+8)==488 and x.ready()==1
    x.call(0x47400C,first)
    assert m.read32(first+4)==0 and m.read32(POOL+8)==489 and x.ready()==1
    assert not any(r['operation']=='0x25' for r in x.requests)
    reused=x.factory()
    assert reused==first and m.read32(reused+4)==1 and m.read32(POOL+8)==488
    x.call(0x47400C,reused);x.call(0x47400C,second)
    assert x.ready()==0 and m.read32(POOL+12)==0xFFFFFFFF
    assert m.read32(POOL+16)==m.read32(POOL+20)==0
    closed=[r['handle'] for r in x.requests if r['operation']=='0x25']
    assert closed==[hex(MAIN_HANDLE),hex(SECOND_HANDLE)]
    reopened=x.factory()
    assert reopened==first and x.ready()==1
    assert m.read32(POOL+24+16)==SECOND_BUFFER and m.read32(POOL+8)==489
    assert x.call('nf_frame_epoch',reopened+0x2E7C)==0
    x.call(0x47400C,reopened)
    assert not x.ready() and m.read32(POOL+12)==0xFFFFFFFF
    assert [(r['operation'],r['handle']) for r in x.requests]==[
        (op,hex(handle)) for op in ('0x24','0x25') for handle in (MAIN_HANDLE,SECOND_HANDLE)]*2
    return dict(first=hex(first),second=hex(second),reused=hex(reused),
        retained_frame_not_reused=True,final_reference_returns_original_pool=True,
        original_resource_close_validated=True,readiness_revoked_after_close=True,
        both_pool_segments_reopened=True,after_reopen_frame_epoch=0,
        report=x.report())


def payload_lifetime_probe(cp,image=None):
    from .cp_expanded_probe import authored_grids,install_legacy_grids,compact_expansion_oracle
    x=FramePoolProbe(cp,image=image);m=x.m;m.warmup()
    service=BoundedColourService(m,SHARED_BYTES)
    assert service.initialize_native()==BUFFER_VIRTUAL
    grids=authored_grids();install_legacy_grids(m,grids)
    assert x.call('nf_expanded_bind',m.native_output_descriptor)==1
    assert x.call('nf_expanded_ready')==1
    rows=[];frames=[];held=[];banks=[]
    first=x.factory();assert first==BUFFER and x.call('nf_admission_ready')==1
    for step,slot in enumerate((0,1,2,2,3,4,5,0)):
        m.write32(SNAPSHOT+0x964,249+slot)
        worker=m.run_colour();bank=COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
        expected=compact_expansion_oracle(cp,grids[slot])
        assert m.read32(bank+0x684)==BUFFER_VIRTUAL
        assert bytes(m.u.mem_read(BUFFER_VIRTUAL,PAYLOAD_BYTES))==expected
        # Explicit component publication boundary, no fake worker readiness.
        # Production source/collector exclusion has NOT been integrated.
        epoch=step+11
        assert x.call('nf_expanded_stage',bank,epoch)==1
        snapshot=SNAPSHOT_VA+worker['output_bank']*PAYLOAD_BYTES
        assert m.read32(bank+0x684)==snapshot
        assert bytes(m.u.mem_read(snapshot,PAYLOAD_BYTES))==expected
        if step<2:
            frame=first if step==0 else x.factory();frames.append(frame);banks.append(bank)
            # Exact original 749CEA memcpy arguments, run original ARM memcpy.
            # This is a copy slice, not the full B0C242/749C94 constructor.
            x.copy_slice(frame,bank)
            assert m.read32(frame+0x33F4)==snapshot
            assert x.call('nf_frame_epoch',frame+0x2E7C)==0
            assert x.call('nf_frame_copy',frame+0x2E7C,bank)==1
            assert x.call('nf_frame_epoch',frame+0x2E7C)==epoch
            held.append(x.payload(frame))
            assert held[-1]==expected
        for index,frame in enumerate(frames):
            assert x.payload(frame)==held[index]
            assert x.call('nf_frame_epoch',frame+0x2E7C)==11+index
        rows.append(dict(slot=slot+1,epoch=epoch,bank=hex(bank),snapshot=hex(snapshot),
            original_worker=worker,numerical_oracle_equal=True,
            held_frame_payloads_unchanged=len(frames),
            payload_sha256=hashlib.sha256(expected).hexdigest()))
    assert banks[0]==int(rows[2]['bank'],16)
    assert held[0]!=bytes(m.u.mem_read(int(rows[2]['snapshot'],16),PAYLOAD_BYTES))
    native_writes=service.expanded_writes
    assert native_writes and all(r['pc']=='0x23e1dc' and
        r['offset']+r['bytes']<=PAYLOAD_BYTES for r in native_writes)
    assert all(not x.image.base<=int(r['pc'],16)<x.image.base+len(x.image.code)
               for r in service.expanded_writes)
    # The stale frame's data still exists, but its epoch differs from the new
    # published generation. A real downstream readiness gate remains needed.
    assert x.call('nf_frame_epoch',frames[0]+0x2E7C)!=rows[2]['epoch']
    x.call(0x473F68,frames[0]);x.call(0x47400C,frames[0])
    assert m.read32(frames[0]+4)==1
    assert x.payload(frames[0])==held[0]
    x.call(0x47400C,frames[0]);assert x.call('nf_frame_epoch',frames[0]+0x2E7C)==0
    reused=x.factory();assert reused==frames[0]
    assert x.call('nf_frame_epoch',reused+0x2E7C)==0
    x.call(0x47400C,reused);x.call(0x47400C,frames[1]);assert x.ready()==0
    return dict(cases=rows,frames=[hex(frame) for frame in frames],
        two_bank_snapshot_reused_while_old_frame_retained=True,
        old_frame_payload_preserved=True,original_retain_final_release=True,
        reused_frame_epoch_cleared=True,full_B0C242_or_749C94_executed=False,
        native_expansion_slot_indices_executed=[0],other_two_expansion_slots_executed=False,
        native_stores_outside_slot_zero=0,original_worker_calls=len(rows),
        original_749CEA_copy_slice_executed=True,
        production_snapshot_bootstrap_executed=False,production_admission_integrated=False,
        downstream_old_epoch_rejection_integrated=False,
        service=service.report(),report=x.report())


def resource_probe(cp,capacity,*,native=True,image=None):
    """Boot with an actual compiled PACK or a completely empty legacy window."""
    from .cp_pack import compile_pack,PROPOSED_VA,PACK_BYTES
    from .schema import neutral_recipe
    from .cp_expanded_probe import authored_grids
    x=FramePoolProbe(cp,want=None,image=image);m=x.m
    pack=bytes(PACK_BYTES)
    if native:
        pack,_=compile_pack(cp,[neutral_recipe(contract=2)]*6,authored_grids(),contract=2)
        m.u.mem_write(PROPOSED_VA,pack)
    assert not any(x.state()) and x.call('nf_admission_ready')==0
    m.warmup()
    service=BoundedColourService(m,capacity)
    assert service.initialize_native()==BUFFER_VIRTUAL
    expected=int(native and capacity>=SHARED_BYTES)
    assert x.call('nf_expanded_ready')==expected
    assert x.call('nf_admission_ready')==0 and x.call('nf_expanded_stage',COLOUR_BANK,1)==0
    frame=x.factory()
    stride=NEW_STRIDE if native else OLD_STRIDE
    assert frame==BUFFER and m.read32(POOL)==BUFFER+stride
    assert x.ready()==int(native) and x.call('nf_admission_ready')==expected
    assert x.state()[0]==(1 if native else 2)
    assert bytes(m.u.mem_read(PROPOSED_VA,PACK_BYTES))==pack
    if not expected:
        assert x.call('nf_expanded_stage',COLOUR_BANK,1)==0
        assert not service.expanded_writes
        if not native:assert not x.tail_writes
    second=x.call(0x473E28,x.callbacks,x.callbacks,0)
    assert second==BUFFER+stride and m.read32(second)==0xE780AC
    assert x.call('nf_frame_copy',second+0x2E7C,0)==0
    assert x.call('nf_frame_epoch',second+0x2E7C)==0
    return dict(contract=2 if native else None,declared_bytes=capacity,admitted=bool(expected),
        pack_sha256=hashlib.sha256(pack).hexdigest(),pack_unchanged=True,
        automatic_reservation=True,actual_stride=stride,second_factory_uncredited=True,
        service=service.report(),report=x.report())


def revoke_probe(cp,image=None):
    """Cold frame, failed re-copy, actual close and same-address rebind."""
    from .cp_expanded_probe import authored_grids,install_legacy_grids,compact_expansion_oracle
    x=FramePoolProbe(cp,image=image);m=x.m;m.warmup()
    service=BoundedColourService(m,SHARED_BYTES)
    frame=x.factory();cold=x.factory()
    assert x.call('nf_admission_ready')==0
    assert service.initialize_native()==BUFFER_VIRTUAL and x.call('nf_admission_ready')==1
    grids=authored_grids();install_legacy_grids(m,grids)
    m.write32(SNAPSHOT+0x964,249)
    worker=m.run_colour();bank=COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
    cold_expected=compact_expansion_oracle(cp,grids[0])
    assert m.read32(bank+0x684)==BUFFER_VIRTUAL
    x.copy_slice(cold,bank)
    assert x.call('nf_frame_copy',cold+0x2E7C,bank)==0
    assert x.call('nf_frame_copy',cold+0x2E7C,0)==1
    assert x.call('nf_frame_epoch',cold+0x2E7C)==0
    assert x.payload(cold)==cold_expected
    assert not x.call('nf_expanded_stage',bank,0)
    assert not x.call('nf_expanded_stage',bank+4,7)
    assert x.call('nf_expanded_stage',bank,7)==1
    assert not x.call('nf_expanded_stage',bank,8)  # no stale snapshot as raw source
    dst=frame+0x2E7C
    def restore():
        x.copy_slice(frame,bank)
        assert x.call('nf_frame_copy',dst,bank)==1 and x.call('nf_frame_epoch',dst)==7
    restore()
    assert x.call('nf_frame_epoch',dst+4)==0 and x.call('nf_frame_epoch',0)==0
    # Inject a stale pointer and a dangling nonzero flag independently.
    for wrong in (BUFFER_VIRTUAL,frame+OLD_STRIDE+4,0):
        m.write32(frame+0x33F4,wrong)
        assert m.u.mem_read(frame+0x33F8,1)[0] and not x.call('nf_frame_epoch',dst)
        restore()
    for wrong in (bank+4,COLOUR_BANK+(worker['output_bank']^1)*COLOUR_BYTES,bank):
        # The existing frame pointer is private. Without a fresh native copy
        # a second call must not retain its previous epoch, even for the same bank.
        assert x.call('nf_frame_copy',dst,wrong)==0 and not x.call('nf_frame_epoch',dst)
        restore()
    descriptor=x.state()[10]
    tamper=[]
    for at in (8,12,16,24,28,32):
        # Deliberate descriptor corruption after an accepted allocation.
        original=m.read32(descriptor+at)
        m.write32(descriptor+at,original^1)
        assert not x.call('nf_admission_ready')
        assert not x.call('nf_frame_copy',dst,bank) and not x.call('nf_frame_epoch',dst)
        m.write32(descriptor+at,original)
        assert x.call('nf_admission_ready')==1
        restore()
        tamper.append(at)
    x.call(0x23D314,0,m.native_output_descriptor)
    assert x.state()[8]==0 and x.state()[11:13]==[0,0]
    assert not x.call('nf_expanded_ready') and not x.call('nf_admission_ready')
    assert m.read32(descriptor+8)==0xFFFFFFFF and m.read32(descriptor+32)==0
    assert [(r['operation'],r['handle']) for r in x.requests[-2:]]==[
        ('0x25',hex(SHARED_HANDLE)),('0x23',hex(SHARED_HANDLE))]
    assert x.call('nf_frame_epoch',dst)==7
    assert x.payload(frame)==cold_expected
    service.enabled=True
    try:assert x.call(0x23D208,0,m.native_output_descriptor)==BUFFER_VIRTUAL
    finally:service.enabled=False
    assert len(service.requests)==2 and x.call('nf_admission_ready')==1
    assert x.state()[11:13]==[0,0]
    x.copy_slice(frame,bank)
    assert x.call('nf_frame_copy',dst,bank)==0 and x.call('nf_frame_epoch',dst)==0
    m.write32(SNAPSHOT+0x964,250)
    worker=m.run_colour();fresh=COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
    assert x.call('nf_expanded_stage',fresh,8)==1
    x.copy_slice(frame,fresh)
    assert x.call('nf_frame_copy',dst,fresh)==1 and x.call('nf_frame_epoch',dst)==8
    assert x.payload(frame)==compact_expansion_oracle(cp,grids[1])
    assert x.payload(cold)==cold_expected
    assert not x.call('nf_frame_epoch',cold+0x2E7C)
    from .cp_publication_mutex import STATE as MUTEX
    assert MUTEX+24==0x111FA8
    m.write32(MUTEX+24,1) # Inject a sticky unsupported task-context fault.
    assert not x.call('nf_admission_ready') and not x.call('nf_snapshot_available')
    assert not x.call('nf_expanded_stage',fresh,9)
    return dict(old_epoch=7,new_epoch=8,cold_epoch=0,cold_payload_unchanged=True,
        failed_recopy_revoked=True,original_close_and_rebind=True,mutex_fault_blocks_work=True,
        stale_snapshot_uncredited=True,rejected_descriptor_offsets=tamper,
        service=service.report(),report=x.report())


def saturation_probe(cp,image=None):
    """Retain a frame from every generation through a saturated writer retry."""
    from .cp_expanded_probe import authored_grids,install_legacy_grids,compact_expansion_oracle
    x=FramePoolProbe(cp,image=image);m=x.m;m.warmup()
    service=BoundedColourService(m,SHARED_BYTES)
    assert service.initialize_native()==BUFFER_VIRTUAL
    grids=authored_grids();install_legacy_grids(m,grids)
    oracles=[compact_expansion_oracle(cp,grid) for grid in grids]
    frames=[];pointers=[]
    for i in range(SLOT_COUNT):
        frame=x.factory();frames.append(frame)
        m.write32(SNAPSHOT+0x964,249+i%6)
        worker=m.run_colour();bank=COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
        assert x.call('nf_snapshot_available')==1
        assert x.call('nf_expanded_stage',bank,i+1)==1
        x.copy_slice(frame,bank)
        assert x.call('nf_frame_copy',frame+0x2E7C,bank)==1
        assert x.call('nf_frame_epoch',frame+0x2E7C)==i+1
        assert x.payload(frame)==oracles[i%6]
        pointers.append(m.read32(frame+0x33F4))
        assert x.call('nf_snapshot_available')==int(i+1<SLOT_COUNT)
    assert len(set(pointers))==SLOT_COUNT
    clone=x.factory();x.copy_slice(clone,bank)
    assert x.call('nf_frame_copy',clone+0x2E7C,bank)==1
    assert m.read32(clone+0x33F4)==pointers[-1]
    assert x.call('nf_frame_epoch',clone+0x2E7C)==SLOT_COUNT
    m.write32(SNAPSHOT+0x964,249)
    worker=m.run_colour();bank=COLOUR_BANK+worker['output_bank']*COLOUR_BYTES
    before=bytes(m.u.mem_read(SNAPSHOT_VA,2*PAYLOAD_BYTES))
    assert x.call('nf_snapshot_available')==0 and x.call('nf_expanded_stage',bank,99)==0
    assert bytes(m.u.mem_read(SNAPSHOT_VA,2*PAYLOAD_BYTES))==before
    for i,frame in enumerate(frames):
        assert x.payload(frame)==oracles[i%6] and x.call('nf_frame_epoch',frame+0x2E7C)==i+1
    x.call(0x473F68,frames[0]);x.call(0x47400C,frames[0])
    assert not x.call('nf_snapshot_available')
    x.call(0x47400C,frames[0])
    assert x.call('nf_snapshot_available')==1 and x.call('nf_expanded_stage',bank,99)==1
    for i,frame in enumerate(frames[1:],1):
        assert x.payload(frame)==oracles[i%6] and x.call('nf_frame_epoch',frame+0x2E7C)==i+1
        x.call(0x47400C,frame)
    assert x.payload(clone)==oracles[(SLOT_COUNT-1)%6]
    x.call(0x47400C,clone)
    assert x.ready()==0 and x.call('nf_snapshot_available')==0
    again=x.factory()
    x.copy_slice(again,bank)
    assert x.call('nf_frame_copy',again+0x2E7C,bank)==1
    assert x.payload(again)==oracles[0] and x.call('nf_frame_epoch',again+0x2E7C)==99
    return dict(generations_held=SLOT_COUNT,unique_slots=len(set(pointers)),
        in_use_contents_unchanged=True,additional_frame_same_generation_shared=True,
        pressure_delayed_stage=True,retry_after_last_release=True,
        active_bank_survives_close_and_reopen=True,reopened_epoch=99,
        unchanged_full_frame_count=m.read32(POOL+4),report=x.report())


def probe(cp):
    image=build_frame_pool()
    return dict(schema='a7cr-native-frame-tail-experiment/2',cp_sha256=CP_SHA256,
        capacity_cases=capacity_probe(cp,image),lifetime=lifetime_probe(cp,image),
        payload_lifetime=payload_lifetime_probe(cp,image),
        resources=[resource_probe(cp,SHARED_BYTES-extra,native=native,image=image)
            for extra,native in ((1,True),(0,True),(0,False))],
        revoke=revoke_probe(cp,image),
        saturation=saturation_probe(cp,image),
        admission_or_complete_frame_copy_proven=False,installable=False,camera_io=False)


def main():
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();report=probe(args.cp.read_bytes())
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(capacity_cases=len(report['capacity_cases']),
                         lifetime_passed=True,installable=False)))


if __name__=='__main__':main()
