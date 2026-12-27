"""Offline variant of continuity_joint. Receiver and time are software inputs."""
import gc
import os
from pathlib import Path
import struct
import subprocess
import sys
from unittest.mock import patch
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
import sd260_continuity_joint as joint
from sd260_continuity_isp_support import DeferredSink, STATE, PORT, ROOT, IMAGE, cpu
from sd260_proof_support import HERE, SNAPSHOT_VA, TARGETS, READ, ASK, END, QUERY
from sd260_continuity_start import baseline, inputs, make_case

INPUT, PLAN = PORT+64, PORT+96
BARRIER, TERMINAL = READ+4, READ+8

def linked(folder, adapter):
    """Link the laboratory controller in the same CP interpreter."""
    zig = [sys.executable, '-m', 'ziglang']
    assert subprocess.check_output(zig + ['version'], text=True).strip() == '0.13.0'
    from tools.native_recipe.cp_publication import STATE_VA
    ld, elf = folder/'session.ld', folder/'session.elf'
    ld.write_text(f'SECTIONS {{ . = {IMAGE}; .code : {{ *(.text*) *(.rodata*) }} '
                  '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
    defs = dict(R2_RECEIVER_LAB=1, LAB_PORT=PORT, LAB_STATE=STATE, LAB_ACK=cpu.STATE,
                LAB_PUBLICATION=STATE_VA, TEST_FIRST=SNAPSHOT_VA, LAB_INPUT=INPUT, LAB_PLAN=PLAN)
    defs.update({'TEST_TARGET'+str(i):v for i,v in enumerate(TARGETS)})
    paths = [HERE/'sd260_firstframe_colour_adapter.c', ROOT/'tools/native_recipe/firstframe_colour.c',
             ROOT/'tools/native_recipe/continuity_isp.c']
    subprocess.run(zig + ['cc', '-target', 'thumb-freestanding-eabi', '-mcpu=cortex_a9',
        '-mthumb', '-mfloat-abi=soft', '-mfpu=none', '-fno-vectorize', '-fno-slp-vectorize',
        '-Oz', '-g', '-flto', '-fno-pic', '-fno-pie', '-ffreestanding', '-fno-builtin',
        '-fno-stack-protector', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
        '-Wall', '-Wextra', '-Werror', '-nostdlib', '-Wl,--no-undefined', '-Wl,--build-id=none',
        '-Wl,--entry=lab_reuse', f'-Wl,--script={ld}',
        *[f'-D{k}={v}u' for k,v in defs.items()], *map(str,paths), '-o', str(elf)],check=True)
    with elf.open('rb') as stream:
        app=ELFFile(stream)
        section=app.get_section_by_name('.code')
        code=section.data()
        assert app.header['e_machine']=='EM_ARM'
        assert section['sh_addr']==IMAGE and 0<len(code)<=4096,len(code)
        assert all(s.name=='.code' or not (s['sh_flags']&2 and s['sh_size'])
                   for s in app.iter_sections())
        names={'lab_reuse','lab_finish','ffc_finish'}
        entries={s.name:s['st_value'] for s in app.get_section_by_name('.symtab').iter_symbols()
                 if s.name in names}
        assert entries.keys()==names
        assert all(v&1 and IMAGE<=v<IMAGE+len(code) for v in entries.values())
    return code,None,entries


class JoinedSink(DeferredSink):
    """Software observation of actually executed 405-word CPU stores."""
    def __init__(self, u, session, *, enabled, model, machine, out, stress=False):
        self.model=model
        self.stress=stress
        self.edges=0
        self.decision=session.client_entries['ffc_finish']&~1
        self.outcome=out
        self.instructions=0
        self.last_reset=None
        self.sequence=1
        self.issued=self.acted=0
        self.terminal_bytes=self.barrier_bytes=0
        self.terminals=[]
        self.barriers=0
        self.rejected=0
        self.actions=[]
        self.stages=[]
        self.modeled=model!='absent'
        super().__init__(u,session,enabled=self.modeled)
        self.hooks.extend([
            u.hook_add(UC_HOOK_CODE,self.step,begin=IMAGE,end=IMAGE+len(session.client)-1),
            u.hook_add(UC_HOOK_CODE,self.receiving,begin=BARRIER,end=TERMINAL),
        ])
        u.mem_write(BARRIER,bytes(u.mem_read(READ,4))*2)
        if self.modeled:
            u.mem_write(PORT+32, struct.pack('<3I',BARRIER|1,TERMINAL|1,self.sequence))
        m=machine
        slot,bank=m.fixture['slot']+1,m.selector()
        assert bank in (0,1)
        address=SNAPSHOT_VA+bank*1620
        assert m.state()['source_lease']==1
        u.mem_write(INPUT,struct.pack('<6I',m.read32(joint.PUB+52),slot,0,bank,address,1))
        plan=(1,1,1,14) if stress else (10,0,0,0)
        u.mem_write(PLAN,struct.pack('<4I',*plan))
        u.ctl_flush_tb()

    def step(self,u,pc,size,tag):
        self.instructions+=1
        if (self.model=='reset-edge' and pc==self.decision and self.hold and
                len(self.actions)==8 and not self.edges):
            self.edges+=1
            self.reset_all()

    def observe(self):
        self.sequence+=1
        self.u.mem_write(PORT+40,struct.pack('<I',self.sequence))

    def reset_all(self):
        previous=self.reset
        super().reset_all()
        self.observe()
        self.last_reset=(self.boot,previous,self.reset,self.sequence,self.issued,
                         self.acted,self.issued if self.issued>self.acted else 0,0)

    def service(self,u,pc,size,tag):
        super().service(u,pc,size,tag)
        if pc==ASK:
            self.issued=self.last[2]
            assert self.last[4]==(3 if self.stress else 0)
        if pc==END and self.model=='missed-completion':
            self.rejected+=1
            u.reg_write(UC_ARM_REG_R0,0)

    def receiving(self,u,pc,size,tag):
        a,b=u.reg_read(UC_ARM_REG_R0),u.reg_read(UC_ARM_REG_R1)
        if pc==BARRIER:
            assert self.last_reset and b==32
            self.barriers+=1
            self.barrier_bytes+=36
            barrier=list(self.last_reset)
            if self.model=='stale-drain':
                barrier[3]-=1
                self.rejected+=1
            u.mem_write(a,struct.pack('<8I',*barrier))
            u.reg_write(UC_ARM_REG_R0,32)
            return
        assert pc==TERMINAL and u.reg_read(UC_ARM_REG_R2)==36
        self.terminal_bytes+=68
        q=QUERY.unpack(u.mem_read(a,QUERY.size))
        assert q[:2]==(self.boot,self.reset) and q[2]==self.issued>self.acted
        generation,payload,owner=self.banks[q[4]]
        assert owner and self.last[:6]==q[:6] and owner[:2]==q[:2] and owner[3:6]==q[3:6]
        assert q[6]==generation
        if self.hold is not None:
            assert self.hold==(q,payload) and not self.armed
        else:
            assert self.armed==owner==self.last
        if self.model=='late-loss' and self.issued==2:
            self.drop(q[4])
            self.rejected+=1
            self.hold=None
            u.reg_write(UC_ARM_REG_R0,0)
            return
        self.observe()
        self.acted=self.issued
        self.terminals.append((q,payload,owner[2]))
        u.mem_write(b,struct.pack('<9I',*q,self.sequence,owner[2]))
        u.reg_write(UC_ARM_REG_R0,36)

    def consume(self,ch,expected,uploaded):
        fresh=len(self.terminals)>self.actions.count('U')+self.actions.count('H')
        if fresh:
            q,payload,source=self.terminals[-1]
            assert q[4]==ch and payload==expected
            assert (q[2]==source)==uploaded
            self.actions.append('U' if uploaded else 'H')
        else:
            assert uploaded
            self.actions.append('N')
        self.stages.append(self.instructions)
        actual=super().consume(ch,expected,uploaded)
        # Inject a stale reset after that read, before the next call.
        if len(self.actions)==1 and self.model=='stale-drain':
            self.reset_all()
        return actual

    def close(self):
        basic=self.counters()
        extras=self.terminal_bytes+self.barrier_bytes+4*int(self.modeled)
        self.outcome.update(
            controller_instructions=self.instructions, after_use=self.stages,
            path=''.join(self.actions),monitored=len(self.terminals),
            retired=bool(self.retired()), rejected=self.rejected,
            terminal_allowance=self.terminal_bytes,barriers=self.barriers,
            barrier_allowance=self.barrier_bytes,additional_bytes=extras,
            model_bytes=basic['total_bytes']+extras,**basic)
        super().close()

def components(folder):
    """Drop-in build for sd260_continuity_joint.components on the host."""
    test_bridge=joint._bind(joint.bridge,linked=linked)
    return joint._bind(joint.components,bridge=test_bridge)(folder)

def video_cycle(j,s,report,*,condition,epoch=1,parked=True):
    """Same API as continuity_joint.video_cycle, first publication only."""
    assert epoch==1
    assert condition in ('stable','loss','reset','every-loss','absent','missed-completion',
                         'stale-drain','late-loss')
    out={}
    def provider(*args,**kwargs):
        return JoinedSink(*args,model=condition,machine=j.machine,out=out,**kwargs)
    baseline_case=condition if condition in ('stable','loss','reset','every-loss') else 'absent'
    execute=joint._bind(joint.video_cycle,DeferredSink=provider)
    result=execute(j,s,report,condition=baseline_case,epoch=epoch,parked=parked)
    result['isp_model']=condition
    result['firstframe_colour']=out
    assert len(out['path'])==10
    return result

def launch(folder):
    session,pair=components(folder)
    bins=inputs.__wrapped__()
    files=baseline.__wrapped__(session,bins,lambda *_:None)
    return session,pair,bins,files

def run(build,model,route=1,slot=4,parameter=21):
    s,bundle,bins,files=build
    app,ap=make_case(s,files,bins,bundle,'activate',sdk=True)
    ticks=[]
    tick=joint.receivers.tick
    def watch(m,value):
        tick(m,value)
        ticks.append(value)
    with patch.object(joint.receivers,'tick',watch):
        j,report=joint.schedule(s,app,route=route,slot=slot,parameter=parameter,final_ack='delivered')
    assert ticks==[0x1357,0x1359]
    try:
        result=video_cycle(j,s,report,condition=model)
        out=result['firstframe_colour']
        out.update(model=model,route=route,parameter=parameter,slot=slot+1,
                   controller_bytes=len(s.client),controller_sha256=joint.sha(s.client),
                   frame=result['frame_sha256'],writes=result['write_at'],
                   cp_comparator_ticks=ticks,route_timing_input=report.get('timing_after',[]),
                   stages=report['initial_stages'],post_returned=report['post_returned'],
                   lease=report['source_lease'],native_queues=report['native_queues'],
                   notifications_pending=report['external_pending'])
        return out
    finally:
        j.verify_retained()


PRESSURE=('absent','stable','once','reset','every-loss','reset-edge','every-reset')
POST=('stable','absent','reset','every-loss','loss','missed-completion','stale-drain','late-loss')


def trial(j,s,observer,slot,case):
    """Same four-channel pressure mix as the older 4.25 ratio exercise.

    Unlike the ten-call POST flow, the host dispatches these 17 operations
    at known call boundaries, and samples the local CP transfer interlock.
    """
    from test_sd260_reservation_pipeline import direct
    from tools.native_recipe.firstframe_colour import PAYLOADS, EXPECTED
    from tools.native_recipe.cp_publication_ack_probe import (
        ACK, TARGETS, PRIMARY, HANDLE, DIRECT, PREPARE, CONDITIONAL,
        configure, queue_callbacks, _dispatch)
    from tools.native_recipe.cp_upload_receipt_probe import UploadTrace, check_trace
    m=j.machine
    frame,epoch,expected,src=configure(j)
    assert epoch==1 and joint.sha(expected)==PAYLOADS[slot]
    first=len(observer.consumers)
    start=m.read32(ACK+48)
    assert not m.read32(ACK+52)
    out={}
    sink=JoinedSink(m.u,s,enabled=case!='absent',model=case,machine=m,out=out,stress=True)
    if case!='absent':
        sink.boot=1000+slot*len(PRESSURE)+PRESSURE.index(case)
        m.write32(PORT+8,sink.boot)
    trace=UploadTrace(m.u)
    writes=[]

    def take(ch,operation):
        pos=len(writes)+1
        if (case=='every-loss' and pos>=5) or (case=='once' and pos==9):
            sink.drop(ch)
        if (case=='every-reset' and pos>=5) or (case=='reset' and pos==9):
            sink.reset_all()
        target=TARGETS[ch]
        count=len(observer.transfers)
        ticket=m.read32(ACK+48)
        trace.clear()
        operation()
        full=len(observer.transfers)>count
        assert len(observer.consumers)==first+pos
        assert len(observer.transfers)==count+int(full)
        assert not observer.pending and not m.read32(ACK+52)
        assert not trace.reads and not m.read32(target+0xAD40)
        assert m.read32(ACK+48)==ticket+int(full)
        assert [m.read32(ACK+ch*12+v) for v in (0,4,8)]==[epoch,src,target]
        if full:
            row=observer.transfers[-1]
            assert row['locks']==row['unlocks']==1 and row['ticket']==ticket+1
            assert row['lock_result']==row['status']==0 and row['gate_clear_before_finish']
            rec=check_trace(trace,target=target,source=src,epoch=epoch,
                            ticket=ticket+1,payload=expected)
            assert rec['cpu_lut_words']==405 and not rec['hardware_latch_confirmed']
        else:
            assert trace.writes==[(target+0xAD40,4,0)]
        assert sink.consume(ch,expected,full)==expected
        writes.append(full)

    try:
        for ch,target in enumerate(TARGETS):
            m.write32(HANDLE+0x184,target)
            take(ch,lambda:m.kernel.call(PRIMARY,frame,6))
        callbacks=queue_callbacks(j,frame)
        assert len(callbacks)==10 and len(DIRECT)==3
        for callback in callbacks:
            take(3,lambda:_dispatch(j,[callback]))
        for pc in DIRECT:
            take(3,lambda:direct(m,pc,frame))
        assert len(PREPARE)+len(CONDITIONAL)==12
        for pc in (*PREPARE,*CONDITIONAL):
            trace.clear()
            direct(m,pc,frame)
            assert not trace.writes and not trace.reads and not observer.pending
        assert len(writes)==len(sink.consumed)==len(observer.consumers)-first==17
        assert m.read32(ACK+48)==start+sum(writes)
        assert sink.loads==sum(writes) and sink.written==1620*sum(writes)
        assert sink.edges==(case=='reset-edge') and not sink.rejected
        assert all(q[0]==sink.boot and q[2]==k for k,q in enumerate(sink.queries,1))
        j.verify_retained()
    finally:
        trace.close()
        sink.close()
        for n in range(3):
            m.u.mem_unmap(IMAGE+4096*n,4096)
        m.u.ctl_flush_tb()
    assert out['path']==EXPECTED[case][0],(case,out)
    out.update(edges=sink.edges,writes=[i+1 for i,full in enumerate(writes) if full])
    return out


def stress(build,slot):
    from tools.native_recipe.cp_publication_ack_probe import TransferObserver
    s,bundle,bins,files=build
    app,ap=make_case(s,files,bins,bundle,'activate',sdk=True)
    j,report=joint.schedule(s,app,route=1,slot=slot,parameter=21,final_ack='delivered')
    m=j.machine
    joint.receivers.collect(j,epoch=1)
    assert m.state()['source_lease']==1
    observer=TransferObserver(m.kernel,s.bundle.images['ack'])
    records={case:trial(j,s,observer,slot,case) for case in PRESSURE}
    assert len(observer.transfers)==sum(row['uploads'] for row in records.values())
    assert m.state()['source_lease']==1 and m.read32(joint.PUB+52)==1
    return dict(slot=slot+1,payload=joint.sha(j.frames[-1][2]),cases=records,
                ap_output=ap['cp_sha256'],ap_code=ap['ap_sha256'],held_to_end=True)


def replay(folder):
    """Independent post activations followed by held-frame stress trials."""
    from tools.native_recipe.firstframe_colour_joint import assemble
    if not __debug__:
        raise RuntimeError('Assertions are required')
    session=launch(folder)
    post={}
    for name in POST:
        post[name]=run(session,name)
        print('POST',name,file=sys.stderr,flush=True)
        gc.collect()
    slots=[]
    for slot in range(6):
        slots.append(stress(session,slot))
        print('slot',slot+1,file=sys.stderr,flush=True)
        gc.collect()
    return assemble(post,slots)


if __name__=='__main__':
    from tempfile import TemporaryDirectory
    from tools.native_recipe.firstframe_colour_joint import review, same
    from tools.native_recipe.firstframe_colour import dump
    with TemporaryDirectory(prefix='cp-colour-') as tmp:
        result=replay(Path(tmp))
    same(result,review(),'Controller replay differs')
    print(dump(result),end='')
