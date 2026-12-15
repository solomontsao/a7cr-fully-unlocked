"""A7CR offline video reader and CPU transfer replay.

The native video queue writes, descriptor reads, lock/transfer/unlock, eight
copy functions and frame mask decisions execute in the CP interpreter. The
three peer CPUs, interrupt delivery and storage-backed registers are inputs.
No device receipt, ISP latch or display/recording result is inferred.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .cp_frame_pool import SNAPSHOT_VA, PAYLOAD_BYTES
from .cp_publication import STATE_VA as NP
from .cp_publication_ack import STATE as ACK
from .cp_publication_mutex import STATE as NX
from .cp_workers_probe import COLOUR_BANK, COLOUR_BYTES
from .cp_workers_services import BUFFER_VIRTUAL

# Target register images in emulated RAM and exact destination slices.
TARGETS=(0xF3830000,0xF3930000,0xF3A30000,0xF3C30000)
CHUNKS=((0xD000,300),(0xD200,240),(0xD300,240),(0xD400,192),
        (0xD500,200),(0xD600,160),(0xD700,160),(0xD800,128))
PRIMARY=0xB2BFA4
DIRECT=(0x4C30EC,0xB2B3C0,0xB2B892)
PREPARE=(0x4C75D2,0x4C7AC6,0x4C7B60,0x4C7B82,0xB2B3B4,0xB2B7D8,0xB2B886,0xB2BC7C)
CONDITIONAL=(0x4C3110,0xB2AFDC,0xB2B0A0,0xB2B0C8)
TABLE=0x1A21AF4
HANDLE=0x303B0000


class TransferObserver:
    """Observe real synchronization and copies, author only peer input."""
    def __init__(self,kernel,ack):
        from unicorn import UC_HOOK_CODE
        from unicorn import arm_const as a
        self.k=kernel
        self.u=u=kernel.u
        self.a=a
        self.mode='success'
        self.pending=[]
        self.transfers=[]
        self.consumers=[]
        self.delayed_calls=[]
        self.stop=None
        self.extra=None
        self.ack=ack.entries
        self.io=kernel.base+0xE0000
        kernel.put(0x1A8EF98,self.io)
        for target in TARGETS:u.mem_map(target,0x10000)
        self.points={0x42CF40,0x78AC38,0x60747C,0x607568,0x6075DC,0x78ACE0,0x78ACEA,
                     0x61E824,0x78AC52,0x78ACE4,self.ack['na_finish']}
        for pc in self.points:
            u.hook_add(UC_HOOK_CODE,self._observe,begin=pc,end=pc)

    def _observe(self,u,pc,size,_):
        a=self.a;k=self.k
        r0,r1,r2,r3=(u.reg_read(v) for v in (a.UC_ARM_REG_R0,a.UC_ARM_REG_R1,
                                            a.UC_ARM_REG_R2,a.UC_ARM_REG_R3))
        if pc==0x42CF40:
            self.consumers.append((u.reg_read(a.UC_ARM_REG_LR)-5,k.read32(r3+0x14)))
        if pc==0x78AC38:
            assert not self.pending
            self.pending.append(dict(ticket=k.read32(ACK+52), target=k.read32(r0+4),
                                     payload=k.read32(r1+4), copies=[], locks=0, unlocks=0))
        if not self.pending:return
        row=self.pending[0]
        if pc==0x60747C:
            row['locks']+=1
            if self.mode=='reject_lock':k.put(k.base+0x40,1)
        elif pc==0x607568:
            # Original CPU0 has requested responses from cores 1..3. A
            # private event replaces WFE. No CPU0 return value is supplied.
            assert k.read32(self.io+0xF00)==0xE0004 and k.read32(0x1A8EF84)==1
            if self.mode=='peer_failure':k.put(0x1A9D2A4,1)
            else:k.put(0x1A8EF84,15)
            u.reg_write(a.UC_ARM_REG_PC,pc+4)
        elif pc==0x78AC52:
            row['lock_result']=r0
            if self.mode=='reject_lock':k.put(k.base+0x40,0)
            if self.mode=='peer_failure':k.put(0x1A9D2A4,0)
        elif pc==0x61E824:
            row['copies'].append((r0,r1,r2))
        elif pc==0x6075DC:
            row['unlocks']+=1
            if self.mode=='reject_unlock':k.put(k.base+0x40,1)
        elif pc==0x78ACE4:
            row['status']=r0
            if self.mode=='reject_unlock':k.put(k.base+0x40,0)
        elif pc==self.ack['na_finish']:
            if r0!=row['ticket']:
                self.delayed_calls.append((r0,row['ticket']))
                return
            assert (r0,r3)==(row['ticket'],row['status'])
            assert k.read32(row['target']+0xAD40)==0
            row['gate_clear_before_finish']=True
        if self.extra:self.extra(self,pc,row)
        if self.stop==pc:
            self.stop=None
            u.emu_stop()
        if pc==self.ack['na_finish'] or (pc==0x78ACEA and self.mode=='legacy'):
            self.transfers.append(self.pending.pop())

    def payload(self,target):
        return b''.join(bytes(self.u.mem_read(target+offset,n)) for offset,n in CHUNKS)

    def assert_success(self,expected,target,*,index=-1):
        row=self.transfers[index]
        assert row['target']==target
        assert row['locks']==row['unlocks']==1
        assert row['lock_result']==row['status']==0
        assert self.mode=='legacy' or row['gate_clear_before_finish']
        source=row['payload']
        for n,(offset,length) in enumerate(CHUNKS):
            assert row['copies'][n]==(target+offset,source,length)
            source+=length
        assert len(row['copies'])==8 and self.payload(target)==expected
        assert self.k.read32(target+0xAD40)==0 and not self.k.read32(ACK+52)
        return row


def queue_callbacks(joint,frame):
    """Enter all ten MOVW/MOVT descriptor builders at named input slices.

    Only these paths enqueue B2BFA4 via B289E8 in the pinned inventory.
    Two slices first enqueue an unrelated B2F4A8 callback. They remain in
    the list. Dequeue timing and selection are explicit replay boundaries.
    """
    m=joint.machine
    k,u,a=m.kernel,m.u,m.a
    cases=(
        (0x4C2808,0x4C281C,0x4C282E,{10:frame,11:frame+0x18C0}),
        (0x4C2AE2,0x4C2B08,0x4C2B2A,{10:frame}),
        (0x4C3D4E,0x4C3D80,0x4C3DAC,{8:frame}),
        (0x4C52C0,0x4C52D2,0x4C52EE,{10:frame,8:frame+0x18C0}),
        (0x4C61AC,0x4C61C2,0x4C61CE,{2:frame,3:4}),
        (0x4C80A4,0x4C80B4,0x4C80C2,{2:frame,3:1}),
        (0x4CA2D4,0x4CA2E6,0x4CA2F8,{11:frame,6:0x18C0}),
        (0x4CBD72,0x4CBD84,0x4CBD96,{11:frame,8:0x18C0}),
        (0x4CC6B2,0x4CC6C2,0x4CC6D0,{2:frame,3:0}),
        (0x4CD832,0x4CD842,0x4CD850,{2:frame,3:0}),
    )
    head=0x1A688C4
    pool,node,stack=(k.base+off for off in (0xB0000,0xC0000,0xD0000))
    k.put(head,head);k.put(head+4,head);k.put(head+8,0);k.put(head+12,pool)
    k.put(pool,node);k.put(pool+8,12)
    for j in range(12):k.put(node+40*j,node+40*(j+1) if j<11 else 0)
    rows=[]
    for start,site,end,args in cases:
        for r in range(12):
            u.reg_write(getattr(a,'UC_ARM_REG_R'+str(r)),args.get(r,0))
        u.reg_write(a.UC_ARM_REG_SP,stack)
        u.mem_write(stack,bytes(256))
        u.emu_start(start|1,end+4,count=300000)
        assert u.reg_read(a.UC_ARM_REG_PC)==end+4 and u.reg_read(a.UC_ARM_REG_SP)==stack
        q=k.read32(head+4)+8
        assert k.read32(q)==0xB2B311 and k.read32(q+8)==PRIMARY+1
        assert k.read32(q+20)==frame
        rows.append(dict(setup=hex(start),pointer=hex(site),enqueue=hex(end),
                         descriptor=q,kind=k.read32(q+24)))
    assert k.read32(head+8)==12 and not k.read32(pool+8)
    assert len({r['descriptor'] for r in rows})==10
    u.mem_write(stack,bytes([0xA5])*256)
    return rows


def _dispatch(joint,rows,*,refuse=False):
    m=joint.machine;k=m.kernel
    for row in rows:
        descriptor=row['descriptor'];frame=m.read32(descriptor+20)
        m.u.mem_write(frame+0x14F7,b'\0')
        assert m.read32(descriptor+8)==PRIMARY+1
        assert not m.read32(NX+12) and not m.read32(NP+8)
        k.call(m.read32(descriptor)&~1,descriptor,frame,m.read32(descriptor+24))
        assert not m.read32(NX+12) and not m.read32(NX+24) and not m.read32(NP+8)
        assert m.u.mem_read(frame+0x14F7,1)==bytes([refuse])


def configure(joint):
    m=joint.machine
    frame,epoch,expected,pointer=joint.frames[-1]
    index=m.selector();bank=COLOUR_BANK+index*COLOUR_BYTES
    snapshot=SNAPSHOT_VA+index*PAYLOAD_BYTES
    assert m.read32(NP+52)==epoch
    assert m.read32(bank+0x62C)==m.read32(bank+0x684)==snapshot
    assert m.read32(m.read32(TABLE+32)+0x14)==snapshot
    assert m.u.mem_read(pointer,PAYLOAD_BYTES)==m.u.mem_read(snapshot,PAYLOAD_BYTES)==expected
    assert pointer!=snapshot and pointer!=BUFFER_VIRTUAL
    m.u.mem_write(0x1A52758,bytes(72*64));m.u.mem_write(0x1A52758+5,b'\1')
    m.u.mem_write(frame+0x14AF,b'\1'+bytes(72))
    for i,off in enumerate((0x930,0x934,0xB84,0xB88)):
        m.write32(frame+off,HANDLE+0x2000*i)
    m.write32(frame+0x18C0,6)
    # Retire the temporary workspace contents before attempting transfer.
    m.u.mem_write(BUFFER_VIRTUAL,bytes(v^0x55 for v in expected))
    return frame,epoch,expected,snapshot


def direct_calls(joint,frame,*,refuse=False):
    """Enter at the original BL with frame and kind provided explicitly."""
    m=joint.machine
    u,a,k=m.u,m.a,m.kernel
    for pc in (*DIRECT,*PREPARE,*CONDITIONAL):
        u.mem_write(frame+0x14F7,b'\0')
        u.mem_write(frame+0x1089,b'\1\1\1')
        u.reg_write(a.UC_ARM_REG_R0,frame);u.reg_write(a.UC_ARM_REG_R1,6)
        u.reg_write(a.UC_ARM_REG_SP,k.stack)
        u.emu_start(pc|1,pc+4,count=2000000)
        assert u.reg_read(a.UC_ARM_REG_PC)==pc+4 and u.reg_read(a.UC_ARM_REG_SP)==k.stack
        assert not k.read32(NX+12) and not k.read32(NX+24) and not k.read32(NP+8)
        assert u.mem_read(frame+0x14F7,1)==bytes([refuse]),hex(pc)


def replay(cp,bundle,*,contract=2):
    from .cp_joint_frames_probe import JointFrames
    j=JointFrames(cp,bundle,contract=contract)
    m=j.machine
    # Native registration must precede the collector's real 74C830 call.
    j.pool.call(0xADB6A2)
    observer=TransferObserver(m.kernel,bundle.images['ack'])
    results=[]
    for slot in (0,5,2,4,0):
        j.generation(slot,drain=not results)
        frame,epoch,expected,snapshot=configure(j)
        if results:
            # The older queue entries still carry the original frame.
            before=len(observer.consumers)
            _dispatch(j,callbacks,refuse=True)
            direct_calls(j,first_frame,refuse=True)
            assert len(observer.consumers)==before
        for n,target in enumerate(TARGETS):
            m.write32(HANDLE+0x184,target)
            before=len(observer.transfers)
            m.kernel.call(PRIMARY,frame,6)
            row=observer.assert_success(expected,target)
            assert row['payload']==snapshot and len(observer.transfers)==before+1
            active=slot!=4
            assert bool(row['ticket'])==active and m.read32(ACK+n*12)==(epoch if active else 0)
            m.kernel.call(PRIMARY,frame,6)
            assert len(observer.transfers)==before+1+int(not active)
            observer.assert_success(expected,target)
        results.append(dict(slot=slot+1,epoch=epoch,targets=len(TARGETS),
            payload_sha256=hashlib.sha256(expected).hexdigest(),
            snapshot=hex(snapshot),same_epoch_reuse=active,
            hardware_latch_confirmed=False))
        if len(results)==1:
            first_frame=frame
            callbacks=queue_callbacks(j,frame)
            before=len(observer.consumers)
            transfers=len(observer.transfers)
            _dispatch(j,callbacks)
            direct_calls(j,frame)
            assert len(observer.consumers)==before+len(DIRECT)+len(callbacks)
            assert len(observer.transfers)==transfers
    j.verify_retained()
    assert len(observer.transfers)==24
    return dict(schema='a7cr-cpu-transfer/1',contract=contract,cp_sha256=hashlib.sha256(cp).hexdigest(),
        cases=results, cpu_transfers=len(observer.transfers),cpu_transfer_bytes=PAYLOAD_BYTES,
        original_cpu_sync=True,original_cpu_memcpy_calls=8*len(observer.transfers),
        entered_direct_callers=[hex(v) for v in (*DIRECT,*PREPARE,*CONDITIONAL)],
        original_queued_callbacks=callbacks,
        rejected_stale_reads=(len(results)-1)*(len(callbacks)+len(DIRECT)+len(PREPARE)+len(CONDITIONAL)),
        supplied_boundaries=['pinned 2.53 input digest','explicit worker admission and retirement',
            'video frame kind and queue selection','three peer CPU responses at WFE',
            'storage-only target registers and resource transport'],
        exhaustive_indirect_dispatch=False,hardware_latch_confirmed=False,
        real_video_frames=False,camera_io=False,installable=False)


def main():
    from .cp_bundle import build_bundle
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--contract',type=int,choices=(2,3),default=2)
    args=parser.parse_args()
    cp=args.cp.read_bytes()
    report=replay(cp,build_bundle(cp,frames=True),contract=args.contract)
    with args.output.open('x',encoding='utf-8') as out:
        json.dump(report,out,indent=2);out.write('\n')
    print(report['cpu_transfers'],report['rejected_stale_reads'])


if __name__=='__main__':main()
