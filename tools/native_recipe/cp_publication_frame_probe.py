"""Original frame-copy consumers around a complete original collector.

The private destination/mode graph is an authored function input. This is not
a complete B0C242 constructor, frame lifetime, scheduler, or hardware model.
No consumer, collector, memcpy, or allocator success is substituted here.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import struct

from .cp_commit_collector_probe import prepare,run_collector

PRIVATE=0x31400000
STACK=PRIVATE+0x1F000
STOP=PRIVATE+0x1E000
COLOUR=0x2003518
COLOUR_BYTES=0x19FC


def frame_input(machine):
    u=machine.u
    u.mem_map(PRIVATE,0x20000)
    context,root,parameters,view,mode=(PRIVATE+offset for offset in
                                     (0,0x1000,0x2000,0x3000,0x4000))
    pointers={context:root,context+4:parameters,context+0x18:PRIVATE+0x5000,
        root+0x1E0:1,view+8:PRIVATE+0x6000,view+0x11C:PRIVATE+0x7000,
        PRIVATE+0x7000:PRIVATE+0x8000,PRIVATE+0x701C:PRIVATE+0x9000,
        view+0x110:PRIVATE+0xA000,view+0x198:PRIVATE+0xB000,
        view+0x18C:PRIVATE+0xC000,view+0x104:PRIVATE+0xD000}
    for address,value in pointers.items():u.mem_write(address,struct.pack('<I',value))
    return (context,view,mode),dict(kind='authored native context/view graph',
        camera_frame_dump=False,original_constructor_executed=False,
        pointer_words={hex(k):hex(v) for k,v in pointers.items()})


def spans(addresses):
    result=[]
    for address in sorted(addresses):
        if result and result[-1][0]+result[-1][1]==address:result[-1][1]+=1
        else:result.append([address,1])
    return [dict(address=hex(a),bytes=n) for a,n in result]


def probe(cp):
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
    m,images,worker_fixture=prepare(cp)
    # Bind the initial accepted colour referent by executing its actual
    # collector getter/store slice. This is explicit fixture setup; it is
    # neither a complete parent nor another successful collector generation.
    m.u.reg_write(m.a.UC_ARM_REG_R5,0x173DD98)
    m.u.reg_write(m.a.UC_ARM_REG_R11,0x172EC00)
    m.u.emu_start(0x4DD0D5,0x4DD0F2,count=100)
    assert m.read32(0x173DD98+0xA4)==COLOUR+0x2DC
    m.u.mem_map(PRIVATE,0x20000)
    args=(PRIVATE+0x2E7C,0x173DD98,PRIVATE+0x100,0)
    fixture=dict(kind='authored native frame colour destination and mode',
        camera_frame_dump=False,original_constructor_executed=False,
        original_accepted_binding_slice=['0x4dd0d4','0x4dd0f2'],
        arguments=[hex(v) for v in args])
    a=m.a;u=m.u
    phase=['frame'];reads=set();writes=set();getters=[];counts=Counter();stopped=[]
    def access(cpu,kind,address,size,value,unused):
        if phase[0]=='frame' and kind==16:reads.update(range(address,address+size))
        if phase[0]=='collector' and kind==17:writes.update(range(address,address+size))
    def code(cpu,pc,size,unused):
        if phase[0]!='frame':return
        if pc in (0x75A10E,0x76D77E,0x7600B2):counts[hex(pc)]+=1
        if pc in (0x75A11E,0x76D796,0x7600EE):
            getters.append(dict(pc=hex(pc),bank=hex(cpu.reg_read(a.UC_ARM_REG_R0))))
        if pc==0x771952 and not stopped:
            stopped.append(pc);cpu.emu_stop()
    u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,access,
               begin=COLOUR,end=COLOUR+2*COLOUR_BYTES-1)
    u.hook_add(UC_HOOK_CODE,code)
    saved=[getattr(a,'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
    values=[0x75400000+i*29 for i in range(8)]
    for reg,value in zip(saved,values):u.reg_write(reg,value)
    for index,value in enumerate(args):u.reg_write(getattr(a,'UC_ARM_REG_R'+str(index)),value)
    u.reg_write(a.UC_ARM_REG_SP,STACK);u.reg_write(a.UC_ARM_REG_LR,STOP|1)
    u.emu_start(0x749C95,STOP,count=100000)
    assert stopped==[0x771952]
    suspended=u.context_save()
    assert m.read32(0x111E80+64)==1
    assert m.call(images.publication.entries['np_source_try'],99)==0
    phase[0]='collector'
    collector=run_collector(m)
    assert collector['original_collector_returned'] and collector['actual_apply_return_bits']==3
    phase[0]='frame'
    u.context_restore(suspended)
    u.emu_start(0x771953,STOP,count=100000)
    assert u.reg_read(a.UC_ARM_REG_PC)==STOP and u.reg_read(a.UC_ARM_REG_SP)==STACK
    assert [u.reg_read(reg) for reg in saved]==values
    assert counts=={'0x75a10e':1,'0x76d77e':1,'0x7600b2':1}
    assert [row['bank'] for row in getters]==[hex(COLOUR)]*3
    assert not reads&writes
    assert m.read32(0x111E80+64)==0 and m.read32(0x111E80+68)==1
    assert m.call(images.publication.entries['np_source_try'],99)==1
    assert m.call(images.publication.entries['np_source_end'],99)==1
    return dict(schema='a7cr-native-frame-copy-interleave/1',
        cp_sha256=hashlib.sha256(cp).hexdigest(),input=fixture,
        workers=worker_fixture,collector=collector,getter_results=getters,
        original_consumer_calls=dict(counts),
        frame_bank_read_spans=spans(reads),collector_bank_write_spans=spans(writes),
        read_write_intersection=spans(reads&writes),
        original_frame_copy_returned=True,complete_constructor_executed=False,
        same_captured_bank_for_three_consumers=True,
        source_admission_denied_until_copy_return=True,
        full_colour_frame_copy_entry='0x749c94',
        task_interleave_is_explicit=True,frame_payload_lifetime_verified=False,
        camera_io=False,capability_release_allowed=False)


def alternate_readers(x,frames,*,denied=False):
    """Execute each original frame algorithm and its associated uploader.

    The caller register inputs, metadata referents and inactive hardware
    channels are authored. Clock/interrupt scheduling is not simulated.
    The original algorithms may recompute a domain and revoke a frame's
    prior residual descriptor. A different domain never reuses a stamp.
    """
    from .cp_publication_mutex import PAIRS,STATE
    from .cp_publication import STATE_VA as NP
    from .cp_frame_pool import PAYLOAD_BYTES
    from unicorn import UC_HOOK_CODE
    m=x.m;a=m.a;u=m.u
    rows=[];points=[]
    def observe(cpu,pc,size,unused):
        if pc not in (0x74A6D6,0x74A9D4,0x74B364,0x23D3E2,0xC2F490,
                      0xADADCE,0x42CF40,0x78AC38):return
        assert m.read32(STATE+12)==m.kernel.read32(m.kernel.base)
        assert m.read32(NP+8)==1 and not m.read32(NP+4)
        assert not cpu.reg_read(a.UC_ARM_REG_CPSR)&128
        assert pc!=0x78AC38
        if pc==0x23D3E2:
            root=cpu.reg_read(a.UC_ARM_REG_R10)
            view=cpu.reg_read(a.UC_ARM_REG_R8)
            environment=m.read32(cpu.reg_read(a.UC_ARM_REG_R9)+4)
            assert not m.read32(root+4) and m.read32(root+8)==frame+0x20
            assert m.read32(root+12)==frame+0x33B0 and m.read32(view+8)==frame+0x33D4
            points.append((pc,cpu.reg_read(a.UC_ARM_REG_R11),
                           cpu.mem_read(environment+6,1)[0],cpu.mem_read(root+0x2E,1)[0]))
        elif pc==0x42CF40:
            assert cpu.reg_read(a.UC_ARM_REG_R3)==frame+0x335C
            points.append((pc,cpu.reg_read(a.UC_ARM_REG_LR)-5))
        else:points.append((pc,))
    hook=u.hook_add(UC_HOOK_CODE,observe)
    u.ctl_flush_tb()
    for (at,(builder,upload,raw,_)),(frame,epoch,expected) in zip(PAIRS.items(),frames,strict=True):
        pointer=m.read32(frame+0x33F4)
        assert x.call('nf_frame_epoch',frame+0x2E7C)==epoch
        # Alternate-domain inputs. 0x5A28/2C are the native metadata output
        # referents. A refused reader must leave every frame byte intact.
        marker=249 if not epoch else 239+epoch
        m.write32(frame+0x120,marker)
        m.write32(frame+0x5A28,0x303C0000);m.write32(frame+0x5A2C,0x303C1000)
        for index in range(4):m.write32(frame+0xBF8+index*4,0x303B0000+index*0x1000)
        for reg in (4,5,8,9,10):u.reg_write(getattr(a,'UC_ARM_REG_R'+str(reg)),frame+0x20)
        u.reg_write(a.UC_ARM_REG_R0,frame+0x2E7C);u.reg_write(a.UC_ARM_REG_R1,frame+0x20)
        u.reg_write(a.UC_ARM_REG_R2,0);u.reg_write(a.UC_ARM_REG_R3,int(at==0x486880))
        u.reg_write(a.UC_ARM_REG_SP,STACK)
        end=at+len(bytes.fromhex(raw));points.clear()
        before=bytes(u.mem_read(frame,0x67B8))
        readers=m.read32(NP+8);returns=m.read32(NP+36)
        tries=m.read32(NP+28)
        u.emu_start(at|1,end,count=1000000)
        assert u.reg_read(a.UC_ARM_REG_PC)==end and u.reg_read(a.UC_ARM_REG_SP)==STACK
        assert not m.read32(STATE+12) and not m.read32(STATE+24)
        domain={0x74A6D6:3,0x74A9D4:2,0x74B364:1}[builder]
        assert m.read32(NP+8)==readers and not m.read32(NP+48)
        if denied:
            assert not points and before==bytes(u.mem_read(frame,0x67B8))
            assert m.read32(NP+36)-returns+m.read32(NP+28)-tries==1
            assert x.call('nf_frame_epoch',frame+0x2E7C)==epoch
            rows.append(dict(callsite=hex(at),frame=hex(frame),prior_epoch=epoch,
                             current_epoch=m.read32(NP+52),frame_unchanged=True))
            continue
        assert m.read32(NP+36)==returns+1
        assert points==[(builder,),(0x23D3E2,domain,0,marker),(0xC2F490,),
                        (0xADADCE,),(0x42CF40,0xADAE8A),(0x42CF40,0xADAF42)]
        assert m.read32(frame+0x3370)==m.read32(frame+0x33F4)
        assert u.mem_read(frame+0x3374,1)==u.mem_read(frame+0x33F8,1)
        assert bytes(u.mem_read(pointer,PAYLOAD_BYTES))==expected
        assert m.read32(frame+0x33F4)==0 and x.call('nf_frame_epoch',frame+0x2E7C)==0
        rows.append(dict(callsite=hex(at),builder=hex(builder),uploader=hex(upload),
            frame=hex(frame),prior_epoch=epoch,slot_marker=marker,domain=domain,
            native_priority=0,frame_removed_original_pointer=True,
            previous_frame_payload_preserved=True,prior_stamp_rejected=True,
            workspace_owner_through_both_native_upload_calls=True))
    u.hook_del(hook)
    return rows


def owned_frame_probe(cp):
    """Use an actual allocation and worker output at explicit component boundaries.

    This runs the full 749C94 copy. B0C242's mode inputs, the otherwise empty
    callback descriptors of 473C3C and the publication calls are fixtures.
    The stock worker selects its output before the explicit stage here. This
    cannot stand in for the production collector's ordered selector changes.
    """
    from unicorn import UC_HOOK_CODE
    from .cp_frame_pool_probe import FramePoolProbe,BoundedColourService,TAIL,BUFFER
    from .cp_workers_services import BUFFER_VIRTUAL
    from .cp_expanded_probe import authored_grids,install_legacy_grids,compact_expansion_oracle
    from .cp_workers_probe import SNAPSHOT
    from .cp_frame_pool import PAYLOAD_BYTES,SHARED_BYTES
    from .cp_publication import build_publication,publication_patches,STATE_VA
    from .cp_pack import CP_BASE
    x=FramePoolProbe(cp)
    m=x.m;a=m.a;u=m.u
    image=build_publication(frame_pool=x.image)
    for at,raw in publication_patches(cp,image).items():
        u.mem_write(CP_BASE+at,raw)
        u.ctl_remove_cache(CP_BASE+at,CP_BASE+at+len(raw))
    m.call(0x86D6BC,0x164EB20)
    m.warmup();service=BoundedColourService(m,SHARED_BYTES)
    assert service.initialize_native()==BUFFER_VIRTUAL
    grids=authored_grids();install_legacy_grids(m,grids)
    assert x.call('nf_expanded_ready')==1
    master,owner=0x172EC00,0x173DD98
    u.mem_write(master,bytes(u.mem_read(SNAPSHOT,0x5088)))
    m.call(0xB2E73E,master,owner)
    m.write32(m.read32(owner+4),0x1357)
    u.mem_map(PRIVATE,0x20000)
    u.mem_write(0x1A52758,bytes(72*64));u.mem_write(0x1A52758+5,b'\1')
    def pub(name,*args):return x.call(image.entries[name],*args)
    def state(offset):return m.read32(STATE_VA+offset)
    trace=[]
    def observe(cpu,pc,size,unused):
        if pc in (0x749CEA,0x75A11E,0x76D796,0x7600EE,x.image.entries['nf_frame_copy'],
                  image.entries['np_frame_end']):
            trace.append((pc,cpu.reg_read(a.UC_ARM_REG_R0),cpu.reg_read(a.UC_ARM_REG_R1),state(64)))
        if pc in (0x4E2628,0x4E2718,0x4E28E4,0x4E27E0):
            raise AssertionError('Denied frame or disabled channel entered an uploader')
    def present(frame,entry,*,denied):
        u.mem_write(frame+0x14AF,b'\1'+bytes(72))
        u.mem_write(frame+0x1089,bytes(3))
        previous=state(36)
        if entry in (0xB2BF1C,0xB2BF54):
            x.call(entry,frame)
        else:
            u.reg_write(a.UC_ARM_REG_R0,frame);u.reg_write(a.UC_ARM_REG_R1,6)
            u.reg_write(a.UC_ARM_REG_SP,STACK)
            u.emu_start(entry|1,entry+4,count=100000)
            assert u.reg_read(a.UC_ARM_REG_PC)==entry+4 and u.reg_read(a.UC_ARM_REG_SP)==STACK
        assert u.mem_read(frame+0x14F7,1)==bytes([denied])
        assert state(36)==previous+1 and not state(8) and not state(48)
    frames=[];rows=[];checks=[]
    for slot,epoch in enumerate((0,11,12,13)):
        frame=x.factory()
        assert x.call('nf_admission_ready')==1 and not x.call('nf_frame_epoch',frame+0x2E7C)
        if epoch:assert pub('np_source_try',epoch+100)==1
        m.write32(SNAPSHOT+0x964,249+slot)
        worker=m.run_colour();bank=COLOUR+worker['output_bank']*COLOUR_BYTES
        expected=compact_expansion_oracle(cp,grids[slot])
        assert m.read32(bank+0x684)==BUFFER_VIRTUAL
        assert bytes(u.mem_read(BUFFER_VIRTUAL,PAYLOAD_BYTES))==expected
        if epoch:
            ticket=pub('np_write_try',epoch)
            assert ticket and x.call('nf_expanded_stage',bank,epoch)==1
            assert pub('np_write_end',epoch,ticket,1)==1
            assert pub('np_source_end',epoch+100)==1
        u.reg_write(a.UC_ARM_REG_R5,owner);u.reg_write(a.UC_ARM_REG_R11,master)
        u.emu_start(0x4DD0D5,0x4DD0F2,count=100)
        assert m.read32(owner+0xA4)==bank+0x2DC
        trace.clear()
        handle=u.hook_add(UC_HOOK_CODE,observe)
        x.call(0x749C94,frame+0x2E7C,owner,frame+0x100,0)
        assert [t[0] for t in trace]==[0x749CEA,0x75A11E,0x76D796,0x7600EE,
                                        x.image.entries['nf_frame_copy'],image.entries['np_frame_end']]
        assert all(t[3]==1 for t in trace)
        assert trace[0][1:3]==(frame+0x33B0,bank+0x640)
        assert [t[1] for t in trace[1:4]]==[bank]*3
        assert trace[4][1:3]==(frame+0x2E7C,bank if epoch else 0)
        assert state(64)==0 and state(68)==slot+1
        pointer=m.read32(frame+0x33F4)
        assert TAIL<=pointer<=BUFFER+x.capacity-PAYLOAD_BYTES
        assert pointer!=m.read32(bank+0x684)
        assert x.call('nf_frame_epoch',frame+0x2E7C)==epoch
        assert bytes(u.mem_read(pointer,PAYLOAD_BYTES))==expected
        present(frame,0xB2BF54,denied=False)
        for old,stamp,payload in frames:
            assert bytes(u.mem_read(m.read32(old+0x33F4),PAYLOAD_BYTES))==payload
            assert x.call('nf_frame_epoch',old+0x2E7C)==stamp
            for entry in (0x4C30EC,0xB2B3C0,0xB2B892,0xB2BF1C,0xB2BF54):
                present(old,entry,denied=True)
                checks.append(dict(frame=hex(old),entry=hex(entry),old_epoch=stamp,epoch=epoch))
        u.hook_del(handle)
        rows.append(dict(slot=slot+1,frame=hex(frame),bank=hex(bank),epoch=epoch,payload=hex(pointer),
            payload_sha256=hashlib.sha256(expected).hexdigest(),worker=worker,
            early_and_three_later_reads_one_bank=True,private_payload_equal=True,
            lease_held_through_private_copy=True,native_no_tail_returned=True))
        frames.append((frame,epoch,expected))
    assert rows[1]['bank']==rows[3]['bank']
    assert rows[1]['payload_sha256']!=rows[3]['payload_sha256']
    # A writer, pending intent, failed publication and stale generation
    # must all refuse each complete pair, before the builder executes.
    last=[frames[-1]]*5
    refused={}
    assert pub('np_read_try')==1 and not pub('np_write_try',14)
    refused['pending']=alternate_readers(x,last,denied=True)
    assert pub('np_read_end')==1
    ticket=pub('np_write_try',14)
    assert ticket
    refused['writer']=alternate_readers(x,last,denied=True)
    assert pub('np_write_end',14,ticket,0)==1
    # Explicit quarantine input. The real failed collector and regeneration
    # are exercised separately by the linked scheduling fixture.
    m.write32(STATE_VA+76,14)
    refused['quarantine']=alternate_readers(x,last,denied=True)
    m.write32(STATE_VA+76,0)
    for old in frames[:-1]:
        refused[f'stale_{old[1]}']=alternate_readers(x,[old]*5,denied=True)
    current=[frames[-1]]
    for i in range(4):
        recent=x.factory()
        x.call(0x749C94,recent+0x2E7C,owner,recent+0x100,0)
        frames.append((recent,epoch,expected))
        current.append(frames[-1])
    alternate=alternate_readers(x,current)
    for frame,_,_ in frames:
        for index in range(4):m.write32(frame+0xBF8+index*4,0)
        m.write32(frame+0x5A28,0);m.write32(frame+0x5A2C,0)
        x.call(0x47400C,frame)
    assert not x.ready()
    return dict(schema='a7cr-native-owned-frame/1',cp_sha256=hashlib.sha256(cp).hexdigest(),
        cases=rows,stale_frame_refusals=checks,alternate_frame_operations=alternate,
        alternate_refusals=refused,quarantine_input_explicit=True,
        source_admission_and_publication_calls='explicit',
        original_colour_worker=True,managed_worker_schedule=False,
        original_749C94_returned=True,complete_B0C242_executed=False,
        frame_resource_and_transport_are_fixtures=True,active_hardware_upload_executed=False,
        all_reader_coverage=False,camera_io=False,capability_release_allowed=False)


def main():
    import argparse,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--owned-frame',action='store_true',
                        help='Use real pool allocations and the frame-epoch variant')
    args=parser.parse_args()
    report=(owned_frame_probe if args.owned_frame else probe)(args.cp.read_bytes())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    if args.owned_frame:
        print(json.dumps(dict(cases=len(report['cases']),
                              stale_frame_refusals=len(report['stale_frame_refusals']))))
    else:
        print(json.dumps({key:report[key] for key in ('getter_results','read_write_intersection',
                                                    'original_frame_copy_returned')},indent=2))


if __name__=='__main__':main()
