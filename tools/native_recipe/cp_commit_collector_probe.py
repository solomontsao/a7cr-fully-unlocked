"""Replay complete native workers followed by their original collector.

All fixture inputs and remaining instruction boundaries are reported. This
does not install firmware, manufacture stage results, or claim hardware/frame
acceptance. The shared-buffer transport is the separate declared service model.
"""
from __future__ import annotations

from collections import Counter, deque
import hashlib
import struct

from .cp_commit_probe import build_images
from .cp_gamma_worker_probe import GammaWorkerMachine,PARAMETER_KEYS
from .cp_workers_probe import SNAPSHOT, install_candidate,ColourWorkerMachine
from .cp_workers_services import ColourBufferService

# The exact 41 reads in original A81B40. Values below preserve its pinned
# static destinations 1105A70..1105B10 (38 FFFFFFFF words and three 6 words).
# They are explicit fixture inputs, not camera calibration or a read fallback.
COLLECTOR_DEBUG_KEYS=tuple(0xF90000+key for key in (
    0xB7,0x73,0x12E,0xFF,0x4B2,0x4B3,0x556,0x557,0x69F,0x6A0,
    0x540,0x541,0x51E,0x51F,0x86,0x42,0x39B,0x39C,0x7DF,0x7E0,
    0x7C8,0x7C9,0x613,0x614,0x617,0x618,0x619,0x61A,0x615,0x616,
    0xB3C,0xB3B,0xB3E,0xB3D,0xB40,0xB3F,0xB42,0xB41,0x6BE,0x544,0x570))


class CollectorMachine(GammaWorkerMachine):
    def __init__(self,cp,image,*,cp_image=None):
        self.collector_parameter_reads=Counter()
        self.collector_messages=[]
        super().__init__(cp,image,cp_image=cp_image)
        defaults=struct.unpack_from('<41I',cp,0x1105A70-0x108000)
        assert defaults==(0xFFFFFFFF,)*38+(6,)*3
        keys=PARAMETER_KEYS+COLLECTOR_DEBUG_KEYS
        values=(0xFFFFFFFF,)*len(PARAMETER_KEYS)+defaults
        records=max(key&65535 for key in keys)+1
        table=0x100+0xFA*6;data=table+records*6
        raw=bytearray(data+len(keys)*4)
        raw[12:15]=b'BK4';struct.pack_into('<I',raw,16,0xFA)
        struct.pack_into('<HI',raw,0x100+0xF9*6,records,0)
        for index in range(records):struct.pack_into('<HI',raw,table+index*6,0,0xFFFFFFFF)
        for offset,(key,value) in enumerate(zip(keys,values)):
            struct.pack_into('<HI',raw,table+(key&65535)*6,0,(4<<24)|(data+offset*4))
            struct.pack_into('<I',raw,data+offset*4,value)
        self.u.mem_map(0x31100000,(len(raw)+4095)&~4095)
        self.u.mem_write(0x31100000,bytes(raw))
        assert self.kernel.call(0x55E1B4,0x31100000)==0
        self.collector_database=dict(address='0x31100000',bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            explicit_values={hex(k):hex(v) for k,v in zip(keys,values)},
            camera_parameter_dump=False)
        # A61922's single enable-bit RMW is modeled as a storage register.
        # No hardware progress, IRQ, ready flag, or completion is generated.
        from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
        # 7AAA84 reads F3590084 only for 2751A8's "mmu error detected"
        # diagnostic. Zero is an authored no-error status input, not an
        # upload/IRQ acknowledgement or a bypass of the original read.
        # 7A747E's F48300E0 read supplies B4307E diagnostic timing. The
        # fixture clock remains zero; no timer tick or wakeup is synthesized.
        self.mmio_registers={0xF4808000:0,0xF101D000:0,0xF101D010:0,
            0xF3590084:0,0xF48300E0:0,
            0xF4804300:0,0xF4804304:0,0xF4804308:0,0xF480430C:0}
        self.mmio_accesses=[]
        self.u.mem_map(0xF4808000,0x1000)
        self.u.mem_map(0xF101D000,0x1000)
        self.u.mem_map(0xF4804000,0x1000)
        self.u.mem_map(0xF3590000,0x1000)
        self.u.mem_map(0xF4830000,0x1000)
        def register_access(u,access,address,size,value,unused):
            pc=u.reg_read(self.a.UC_ARM_REG_PC)
            if address not in self.mmio_registers or size!=4:
                raise AssertionError('Unmodeled collector MMIO %08x at %08x'%(address,pc))
            self.mmio_accesses.append(dict(pc=hex(pc),address=hex(address),
                bytes=size,access=access,value=value))
        for page in (0xF4808000,0xF101D000,0xF4804000,0xF3590000,0xF4830000):
            self.u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,register_access,
                           begin=page,end=page+0xFFF)

    def _code(self,u,address,size,unused):
        if address==0xBE9146:
            key=u.reg_read(self.a.UC_ARM_REG_R0)
            if key in COLLECTOR_DEBUG_KEYS:
                self.collector_parameter_reads[hex(key)]+=1
                # Only bypass the narrower fixture's key allowlist. The
                # real parameter decoder and original mutex still execute.
                return ColourWorkerMachine._code(self,u,address,size,unused)
        if hasattr(self,'async_callback') and address==self.async_callback:
            identity=u.reg_read(self.a.UC_ARM_REG_R0)
            pointer=u.reg_read(self.a.UC_ARM_REG_R1)
            if identity==0x807A0020 and u.reg_read(self.a.UC_ARM_REG_LR)==0x335687:
                allocation=self.allocations.get(pointer)
                if allocation!=dict(identity=identity,length=20,result=0,state='allocated'):
                    raise AssertionError('Collector message is not an owned native 20-byte allocation')
                raw=bytes(u.mem_read(pointer,20));accepted=not self.reject_async
                allocation['state']='queued' if accepted else 'transport_rejected'
                self.collector_messages.append(dict(identity=hex(identity),pointer=hex(pointer),
                    bytes=20,sha256=hashlib.sha256(raw).hexdigest(),
                    accepted_into_offline_queue=accepted,consumer_executed=False))
                u.reg_write(self.a.UC_ARM_REG_R0,int(not accepted))
                u.reg_write(self.a.UC_ARM_REG_PC,u.reg_read(self.a.UC_ARM_REG_LR))
                return
        return super()._code(u,address,size,unused)


def prepare(cp):
    from .cp_absolute import build_absolute
    from .cp_gamma import build_gamma, prototype_patches
    from .cp_publication import publication_patches
    images=build_images(publication=True)
    m=CollectorMachine(cp,images.lifecycle)
    m.prepare_inner_route()
    m.warmup()
    service=ColourBufferService(m)
    service.initialize_native()
    # An explicit private master input, not a running-parent or camera dump.
    # Original B2E73E constructs every owner-vector pointer from this master.
    m.u.mem_write(0x172EC00,bytes(m.u.mem_read(SNAPSHOT,0x5088)))
    m.call(0xB2E73E,0x172EC00,0x173DD98)
    request=m.read32(0x173DD98+4)
    m.write32(request,0x1357)
    # Actual constructor and registration of the collector's double buffer.
    m.call(0x8D0F84)
    m.call(0x8CEF7A)
    m.call(0xA15A46)
    for offset,raw in publication_patches(cp,images.publication,collector_guard=True).items():
        at=0x108000+offset
        m.u.mem_write(at,raw);m.u.ctl_remove_cache(at,at+len(raw))
    absolute=build_absolute(cp,images.commit.entries['nc_absolute_acquire'])
    epoch=install_candidate(m,images,absolute)
    gamma=build_gamma(0x126000,images.commit.entries['nc_gamma_acquire'])
    for offset,raw in prototype_patches(cp,gamma).items():
        at=0x108000+offset
        m.u.mem_write(at,raw);m.u.ctl_remove_cache(at,at+len(raw))
    gamma_result=m.run_gamma()
    colour_result=m.run_colour()
    m.call('nl_dispatch_end',epoch)
    stages=struct.unpack('<5I',m.u.mem_read(0x111D80+92,20))
    if stages!=(1,1,0,1,1):
        raise AssertionError('Actual workers did not produce the complete required stage set: '+str(stages))
    # These flags are explicitly supplied scheduler inputs. The original
    # SetFlag executes, but this is not a claim that the real parent ran.
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    fixture=dict(master_source='explicit copy of authored snapshot',
        master_bytes=0x5088,request_address=hex(request),request=0x1357,
        original_initializers=['B2E73E','8D0F84','8CEF7A','A15A46'],
        native_set_flag=dict(event=0x3A,mask=0x1000100),
        parent_or_timer_executed=False,stages=list(stages),
        gamma=gamma_result,colour=colour_result,service=service.report(),
        parameter_database=m.collector_database)
    return m,images,fixture


def run_collector(m):
    """Execute one entire native callback, retaining an explicit failure stop."""
    from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_INVALID
    counts=Counter();recent=deque(maxlen=16);invalid=[]
    selected={0x4DCE08,0x4DD01C,0x4DD082,0x4DD0D4,0x89D9CC,0x74C830,
              0xADB18C,0x4DD4BC,0x4DD554,0x4DD55A}
    def trace(u,pc,size,data):
        recent.append(hex(pc))
        if pc in selected:counts[hex(pc)]+=1
    def bad(u,access,address,size,value,data):
        invalid.append(dict(pc=hex(u.reg_read(m.a.UC_ARM_REG_PC)),
            address=hex(address),bytes=size,access=access))
        return False
    hooks=[m.u.hook_add(UC_HOOK_CODE,trace),m.u.hook_add(UC_HOOK_MEM_INVALID,bad)]
    returned=False;error=None;result=None
    try:
        result=m.call(0x4DCE08,0x1357,count=5000000)
        returned=True
    except Exception as exc:
        error=dict(type=type(exc).__name__,message=str(exc),
            pc=hex(m.u.reg_read(m.a.UC_ARM_REG_PC)),
            lr=hex(m.u.reg_read(m.a.UC_ARM_REG_LR)),recent=list(recent),
            registers={f'r{k}':hex(m.u.reg_read(getattr(m.a,'UC_ARM_REG_R'+str(k))))
                       for k in range(4)})
    finally:
        for hook in hooks:m.u.hook_del(hook)
    return dict(
        original_collector_returned=returned,return_value=result,error=error,
        original_calls=dict(counts),invalid_accesses=invalid,
        commit_words=list(struct.unpack('<64I',m.u.mem_read(0x111D80,256))),
        actual_apply_return_bits=m.read32(0x111D80+228),
        inner_gamma_bank_selector=bytes(m.u.mem_read(0x206E198+0x3F88,1))[0],
        publication_words=list(struct.unpack('<20I',m.u.mem_read(0x111E80,80))),
        lifecycle=m.state(),outer_selectors=[m.gamma_selector(),m.selector()])


def reader_drain(m,images):
    """Real full callbacks on either side of an outstanding reader's return.

    The reader admission is a constructed API boundary. Its release and both
    original collector bodies execute; no worker/status/bank is reset between
    the two attempts and no event is manually reasserted for the retry.
    """
    epoch=m.state()['epoch']
    ready=images.commit.entries['nc_generation_ready']
    before=bytes(m.u.mem_read(0x111D80,256))+bytes(m.u.mem_read(0x111E80,64))
    assert m.call(ready,epoch,0)==1
    assert bytes(m.u.mem_read(0x111D80,256))+bytes(m.u.mem_read(0x111E80,64))==before
    assert m.call(images.publication.entries['np_read_try'])==1
    held=run_collector(m)
    assert held['original_collector_returned'] and held['error'] is None
    assert held['commit_words'][4:6]==[1,0]
    assert held['actual_apply_return_bits']==0
    assert held['inner_gamma_bank_selector']==0 and held['outer_selectors']==[0,0]
    assert held['publication_words'][2]==1 and held['publication_words'][6]==epoch
    assert held['publication_words'][15]==0
    assert '0x74c830' not in held['original_calls'] and '0xadb18c' not in held['original_calls']
    assert held['original_calls']['0x4dd55a']==1
    assert m.call(images.publication.entries['np_read_try'])==0
    assert m.call(images.publication.entries['np_read_end'])==1
    retry=run_collector(m)
    assert retry['original_collector_returned'] and retry['error'] is None
    assert retry['commit_words'][4:6]==[3,0]
    assert retry['actual_apply_return_bits']==3
    assert retry['inner_gamma_bank_selector']==1 and retry['outer_selectors']==[1,1]
    assert retry['publication_words'][2:5]==[0,0,0]
    assert retry['publication_words'][13]==epoch and retry['publication_words'][15]==0
    assert retry['lifecycle']['epoch']==0
    assert retry['original_calls']['0x74c830']==retry['original_calls']['0xadb18c']==1
    return dict(constructed_reader_admission=True,first=held,retry=retry,
                stage_or_bank_result_authored=False,event_reasserted_for_retry=False)


def probe(cp,*,scenario='direct'):
    if scenario not in ('direct','reader-drain'):raise ValueError('Unknown collector scenario')
    m,images,fixture=prepare(cp)
    replay=run_collector(m) if scenario=='direct' else reader_drain(m,images)
    return dict(schema='a7cr-native-full-collector/1',scenario=scenario,
        cp_sha256=hashlib.sha256(cp).hexdigest(),fixture=fixture,replay=replay,
        code_sha256={name:hashlib.sha256(getattr(images,name).code).hexdigest()
                     for name in ('commit','publication','lifecycle','residual')},
        parameter_reads=dict(m.collector_parameter_reads),
        allocations={hex(k):v for k,v in m.allocations.items()},
        collector_messages=m.collector_messages,
        mmio_model=dict(kind='storage-only register; no progress/completion',
            initial_values={hex(k):v for k,v in m.mmio_registers.items()},
            accesses=m.mmio_accesses),
        full_parent_executed=False,expanded_residual_lifetime_verified=False,
        worker_or_collector_success_stub=False,hardware_publication_verified=False,
        capability_release_allowed=False,camera_io=False)


def main():
    import argparse,json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cp',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--scenario',choices=('direct','reader-drain'),default='direct')
    args=parser.parse_args()
    report=probe(args.cp.read_bytes(),scenario=args.scenario)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(report,stream,indent=2);stream.write('\n')
    replays=([report['replay']] if args.scenario=='direct'
             else [report['replay']['first'],report['replay']['retry']])
    print(json.dumps(dict(scenario=args.scenario,replays=[{k:r[k] for k in
        ('original_collector_returned','error','original_calls','actual_apply_return_bits')}
        for r in replays]),indent=2))


if __name__=='__main__':main()
