"""Execute the complete queued source parent on declared offline inputs.

Unknown inputs and diagnostics stop execution. Parent return, worker
completion and whole-system quiescence are independently observable.
"""
from collections import Counter,deque
import hashlib
import struct
from types import SimpleNamespace

from .cp_bundle import build_bundle
from .cp_commit_collector_probe import CollectorMachine
from .cp_pack import CP_BASE
from .cp_workers_probe import SNAPSHOT,install_candidate,ColourWorkerMachine
from .cp_workers_services import ColourBufferService


class ParentMachine(CollectorMachine):
    # Explicit no-temperature-channel profile, *not* an assertion that an
    # A7CR has no sensors. A75292 uses -1 as the missing-channel sentinel
    # and consults secondary keys for two pairs. Retain the native BK4
    # decoder, mutex and parent conditionals rather than answering ADC IPC.
    temp_keys=tuple(0xF90000+k for k in
        (0xE1,0x33,0xDA,0x14,0x840,0x83F,0xE0,0x23F,0xD9,0x23E,0x84E,0x84D))

    def configure_lens_inputs(self):
        base=0x31100000
        raw=bytearray(self.u.mem_read(base,self.collector_database['bytes']))
        table=0x100+0xFA*6
        for key in self.temp_keys:
            at=table+(key&65535)*6
            assert struct.unpack_from('<HI',raw,at)==(0,0xffffffff)
            struct.pack_into('<HI',raw,at,0,(4<<24)|len(raw))
            raw.extend(struct.pack('<I',0xffffffff))
            self.collector_database['explicit_values'][hex(key)]='0xffffffff'
        self.u.mem_write(base,bytes(raw))
        self.collector_database.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        self.call(0xA75292)

    def _code(self,u,address,size,unused):
        if address==0xBE9146 and u.reg_read(self.a.UC_ARM_REG_R0) in self.temp_keys:
            return ColourWorkerMachine._code(self,u,address,size,unused)
        return super()._code(u,address,size,unused)


def prepare(cp,*,slot=0):
    if not 0<=slot<6:raise ValueError('Authored slot must be 0..5')
    bundle=build_bundle(cp,schedule=True)
    images=SimpleNamespace(**bundle.images)
    m=ParentMachine(cp,images.lifecycle)
    m.colour_stack_top=0x300DE000
    m.write32(SNAPSHOT+0x964,249+slot)
    m.fixture['slot']=slot
    m.fixture['writes'].append(dict(address=hex(SNAPSHOT+0x964),bytes=4,
        value=249+slot,purpose='authored custom-slot marker input'))
    for offset,raw in bundle.fragments.items():
        m.u.mem_write(CP_BASE+offset,raw)
    m.prepare_inner_route()
    m.warmup()
    service=ColourBufferService(m)
    service.initialize_native()
    m.u.mem_write(0x172EC00,bytes(m.u.mem_read(SNAPSHOT,0x5088)))
    m.call(0xB2E73E,0x172EC00,0x173DD98)
    request=m.read32(0x173DD98+4)
    m.write32(request,0x1357)
    for entry in (0x8D0F84,0x8CEF7A,0xA15A46):m.call(entry)
    assert install_candidate(m,images,images.absolute,slot=slot,admit=False) is None
    return m,images,dict(master_source='authored snapshot copy, not camera RAM',
        master_bytes=0x5088,request_address=hex(request),request=0x1357,
        service=service.report(),parameter_database=m.collector_database,
        original_initializers=['B2E73E','8D0F84','8CEF7A','A15A46'],
        task_stacks=dict(parent='0x300be000',gamma='0x300ee000',colour='0x300de000'))


def initialize_parent(m,fixture):
    """Initialize dependencies once, never reset a live pool or a task."""
    if getattr(m,'parent_initialized',False):return
    fixture.setdefault('original_initializers',[])
    m.colour_stack_top=0x300DE000
    # Original B9F302 performs field-preserving RMW and readback only. These
    # are storage values, not synthesized ready bits or device completion.
    from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
    m.u.mem_map(0xF5410000,0x1000)
    m.mmio_registers.update({0xF5410A90:0,0xF5410A94:0})
    def register_access(u,access,address,size,value,data):
        pc=u.reg_read(m.a.UC_ARM_REG_PC)
        if address not in m.mmio_registers or size!=4:
            raise AssertionError('Unmodeled parent MMIO %08x at %08x'%(address,pc))
        m.mmio_accesses.append(dict(pc=hex(pc),address=hex(address),bytes=size,
                                    access=access,value=value))
    m.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,register_access,
                begin=0xF5410000,end=0xF5410FFF)
    count=m.read32(0xEB453C)
    if not 0<count<=1024:raise AssertionError('Unexpected native semaphore table extent')
    for index in range(count):
        m.kernel.put(0x1B2AE90+index*4,m.kernel.base+0x50000+index*16)
    m.kernel.call(0x5E210C,thumb=False)
    for index in range(count):
        at=m.kernel.base+0x50000+index*16
        assert m.read32(at)==m.read32(at+4)==at
        assert m.read32(at+8)==0xEB081C+index*12
        assert m.read32(at+12)==m.read32(0xEB0820+index*12)
    fixture['original_initializers'].append('5E210C')
    fixture['semaphores']=dict(count=count,storage='authored private object storage',
        initial_counts='original EB081C descriptor table',synthetic_grants=False)
    objects=m.read32(0xEB4578)
    if objects!=111:raise AssertionError('Unexpected native object table extent')
    if not m.read32(0x1B27D94):
        for index in range(objects):
            m.kernel.put(0x1B27D94+4*index,m.kernel.base+0x60000+index*12)
        m.kernel.call(0x5EE5A0,thumb=False)
        fixture['original_initializers'].append('5EE5A0')
    else:
        assert all(m.read32(0x1B27D94+i*4)==m.kernel.base+0x60000+i*12 for i in range(objects))
        fixture['original_initializers'].append('5EE5A0 (frame fixture, reused)')
    fixture['kernel_objects']=dict(count=objects,storage='private, 12 bytes per object')
    # Needed by B292E4's callback-list traversal. Its own CRT/allocator
    # dependencies must execute, or be reported as an initializer stop.
    assert m.kernel.call(0x613764,0x1B8462C,thumb=False)==0
    fixture['original_initializers'].append('613764(atexit lock)')
    m.call(0xB29468)
    fixture['original_initializers'].append('B29468')
    m.call(0xB2C7E0)
    fixture['original_initializers'].append('B2C7E0')
    # CamShadowInitialize 4B8CAC..4B8CB4 obtains MRLockSem's OSAL
    # handle. Use the native lookup and leave MRLockSem's try-wait
    # and release untouched. This is not the whole shadow boot path.
    assert m.call(0x565F3C,0x32,3,0x1A526A4)==0
    fixture['original_initializers'].append('565F3C(0x32,3,MRLockSem)')
    fixture['mr_lock_id']=m.read32(0x1A526A4)
    m.configure_lens_inputs()
    fixture['lens_temperature_profile']='authored no-channel BK4 input, sensor IPC untested'
    fixture['original_initializers'].append('A75292')
    fixture['lens_temp_channel_words']=[hex(m.read32(0x19F738C+4*i)) for i in range(8)]
    m.call(0x9E07B2)
    assert m.read32(0x18CEA3C)==0xDEF794
    fixture['original_initializers'].append('9E07B2')
    m.call(0x9E05A2)
    assert m.read32(0x16678A8)==0xDEF718
    fixture['original_initializers'].append('9E05A2')
    m.parent_initialized=True


def run_parent(m,images,fixture,*,isolate_recipe=False,domain_match=True,real_queues=False):
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_INVALID,UC_HOOK_MEM_WRITE
    a,u=m.a,m.u
    # Original 8DAF8C first copies D64 bytes from this upstream producer
    # buffer, then 4D9B8E snapshots E18 bytes from master into the vector.
    # Supply the slot at the actual upstream input, never inside a worker.
    upstream=bytearray(u.mem_read(SNAPSHOT,0xD64))
    struct.pack_into('<I',upstream,0x964,249+m.fixture['slot'])
    u.mem_write(0x1659720,bytes(upstream))
    # 4D7DF8/4D7E0C refresh mode and frame-code independently via B1EFFE.
    # It indexes halfwords at 1A51838+18, not the upstream block above.
    u.mem_write(0x1A51854,bytes(upstream[6:8]+upstream[10:12]))
    fixture['mode_frame_inputs']=dict(address='0x1a51854',values=list(
        struct.unpack('<HH',u.mem_read(0x1A51854,4))))
    # In this mode 4D828C reads request+38 before 4D86A4 compares its
    # interpreted domain with request+18. An inconsistent request causes
    # 4D86CC -> 328AE8 -> 8C921E to skip Gamma. Keep that as a negative
    # control; never write the derived skip byte, dirty or prepared flags.
    request=m.read32(0x173DD98+4)
    domain=m.read32(request+0x18)
    assert domain==1
    u.mem_write(request+0x38,bytes([domain if domain_match else 0]))
    fixture['domain_inputs']=dict(request_address=hex(request),domain=domain,
                             requested=domain if domain_match else 0)
    fixture['upstream_profile']=dict(address='0x1659720',bytes=len(upstream),
            sha256=hashlib.sha256(upstream).hexdigest(),kind='authored algorithm fixture input')
    fixture['upstream_slot_input']=dict(address='0x165a084',value=249+m.fixture['slot'])
    lease=m.call('nl_source_try',0x1357)
    assert lease and m.call(images.publication.entries['np_source_try'],lease)
    queue=0x1A69478
    if real_queues:
        assert not isolate_recipe and (m.read32(queue+0x14),m.read32(queue+0x18))==(0x93,0x3c)
    else:
        m.write32(queue+0x14,10);m.write32(queue+0x18,10)
    u.reg_write(a.UC_ARM_REG_SP,0x300FC000)
    u.reg_write(a.UC_ARM_REG_R8,0)
    u.reg_write(a.UC_ARM_REG_R9,0x1357)
    # Original 4D705A produces request<<8 for the initial HS_Main.
    # Its low byte must match [OWNER+0x2c]->byte[1], here zero.
    # Other probes preserve the historical packed-three transport input.
    u.reg_write(a.UC_ARM_REG_R11,(0x1357<<8)|(0 if real_queues else 3))
    previous=len(m.records)
    end=0x4D71E0 if isolate_recipe else 0x4D71FE
    u.emu_start(0x4D71B3,end,count=200000)
    assert u.reg_read(a.UC_ARM_REG_PC)==end
    assert len(m.records)==previous+(1 if isolate_recipe else 2) and m.state()['source_phase']==2
    record=m.records[previous]
    counts=Counter();recent=deque(maxlen=20);invalid=[];waits=[]
    points={0x4D76A4,0x4D7802,0x4D9B7E,0x4D9C90,0x4D9CA2,0x4D9D68,0x4DA03E}
    hooks=[];marker_writes=[];marker_copies=[]
    def marker(cpu,access,address,size,value,unused):
        marker_writes.append(dict(pc=hex(cpu.reg_read(a.UC_ARM_REG_PC)),
            lr=hex(cpu.reg_read(a.UC_ARM_REG_LR)),address=hex(address),bytes=size,value=hex(value),
            args=[hex(cpu.reg_read(getattr(a,'UC_ARM_REG_R'+str(i)))) for i in range(4)]))
    for at in (SNAPSHOT+0x964,0x172EC00+0x964,SNAPSHOT+6,0x172EC06,SNAPSHOT+10,0x172EC0A):
        hooks.append(u.hook_add(UC_HOOK_MEM_WRITE,marker,begin=at,end=at+3))
    def trace(cpu,pc,size,data):
        recent.append(hex(pc))
        if pc in points:counts[hex(pc)]+=1
        if pc==0x61E824:
            dst,src,size=[cpu.reg_read(getattr(a,'UC_ARM_REG_R'+str(i))) for i in range(3)]
            for target in (SNAPSHOT+0x964,0x172EC00+0x964,SNAPSHOT+6,0x172EC06,SNAPSHOT+10,0x172EC0A):
                if dst<=target<dst+size:
                    marker_copies.append(dict(lr=hex(cpu.reg_read(a.UC_ARM_REG_LR)),
                        dst=hex(dst),src=hex(src),bytes=size,slot_input=hex(src+target-dst)))
        if pc==0x5EA744:
            waits.append(dict(arguments=[cpu.reg_read(getattr(a,'UC_ARM_REG_R'+str(i)))
                                         for i in range(4)],timeout=m.read32(cpu.reg_read(a.UC_ARM_REG_SP))))
    def bad(cpu,access,address,size,value,data):
        invalid.append(dict(pc=hex(cpu.reg_read(a.UC_ARM_REG_PC)),address=hex(address),
                            bytes=size,access=access))
        return False
    hooks.append(u.hook_add(UC_HOOK_CODE,trace))
    hooks.append(u.hook_add(UC_HOOK_MEM_INVALID,bad))
    returned=False;error=None
    try:
        initialize_parent(m,fixture)
        if isolate_recipe:
            # The six unrelated child transports are explicitly unavailable.
            # Their native enqueue-failure paths must run, including any
            # original completion. No busy words are cleared by this probe.
            m.reject.add(0)
        m.receiver=True;m.delivered=False;m.incoming=[record]
        u.reg_write(a.UC_ARM_REG_R0,queue)
        u.reg_write(a.UC_ARM_REG_SP,0x300BE000)
        u.reg_write(a.UC_ARM_REG_LR,0x300EF001)
        u.emu_start(0x510241,0x300EF000,count=10000000)
        returned=u.reg_read(a.UC_ARM_REG_PC)==0x510266
    except Exception as exc:
        error=dict(type=type(exc).__name__,message=str(exc))
    m.receiver=False
    for hook in hooks:u.hook_del(hook)
    if isolate_recipe:m.reject.discard(0)
    return dict(schema='a7cr-native-parent-development/2',cp_sha256=hashlib.sha256(m.cp).hexdigest(),
        fixture=fixture,complete_parent_returned=returned,
        isolated_recipe=isolate_recipe,companion_slice_included=not isolate_recipe,
        rejected_transport_handles=[0] if isolate_recipe else [],
        error=error,pc=hex(u.reg_read(a.UC_ARM_REG_PC)),lr=hex(u.reg_read(a.UC_ARM_REG_LR)),
        registers={f'r{i}':hex(u.reg_read(getattr(a,'UC_ARM_REG_R'+str(i)))) for i in range(13)},
        recent_instructions=list(recent),native_points=dict(counts),waits=waits,
        invalid_accesses=invalid,lifecycle=m.state(),queue_records=len(m.records)-previous,
        queue_words=[[handle,*[hex(i) for i in struct.unpack('<7I',record)]]
                     for handle,record in m.records[previous:]],
        native_busy=[m.read32(0x1A695CC+i*4) for i in range(13)],
        marker_writes=marker_writes,final_marker=m.read32(SNAPSHOT+0x964),
        marker_copies=marker_copies,
        stages=list(struct.unpack('<5I',u.mem_read(0x111D80+92,20))),
        mmio_model=dict(kind='storage-only registers, no hardware progress',
            initial_values={hex(k):v for k,v in m.mmio_registers.items()},accesses=m.mmio_accesses),
        parent_worker_or_wait_success_stub=False,hardware_verified=False,
        capability_release_allowed=False,camera_io=False)


def probe(cp,*,slot=0,isolate_recipe=False):
    m,images,fixture=prepare(cp,slot=slot)
    return run_parent(m,images,fixture,isolate_recipe=isolate_recipe)


def main():
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cp',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();report=probe(args.cp.read_bytes())
    with args.output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps({k:report[k] for k in ('complete_parent_returned','error','pc','native_points')},indent=2))


if __name__=='__main__':main()
