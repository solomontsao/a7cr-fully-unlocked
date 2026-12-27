"""Bounded route-one fixtures: route is supplied before every initializer.

The complete queued source parent and two original worker bodies execute.
Other six recipe-unrelated child transports remain explicitly unavailable.
This is neither parameter-template boot replay nor whole-device scheduling.
"""
from collections import Counter
import hashlib
import struct
from types import FunctionType, SimpleNamespace

from sd260_session import R2Session, COMPONENTS, window
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_route1 import build_route1_bundle
from tools.native_recipe.cp_joint_frames_probe import JointFrames
from tools.native_recipe.cp_workers_parent_probe import ParentMachine, run_parent
from tools.native_recipe.cp_commit_collector_probe import run_collector

COMMIT, LIFE, PUB = 0x111D80, 0x111D00, 0x111E80
ROUTE, SAVED, BUSY = 0x1105CF0, 0x17305AC, 0x1A695CC


class Route1Session(R2Session):
    def __init__(self, cp):
        initialize = FunctionType(R2Session.__init__.__code__, {
            **R2Session.__init__.__globals__,
            'COMPONENTS': COMPONENTS | {'route1','route1_adapters','route1_main','route1_entry','route1_pending','route1_stage','route1_tail','route1_reuse'},
            'build_bundle': lambda cp, **flags: build_route1_bundle(cp),
        })
        initialize(self, cp)

    def start(self, actual, raw, *, route=1):
        if route not in (1, 3):
            raise ValueError('Route fixture supports only 1 and 3')
        self.verify(actual, raw)
        class LoadedRoute(ParentMachine):
            def _load_initial(inner, cp, image, parent_guard, patches):
                assert cp is self.cp and image is self.bundle.images['lifecycle']
                inner.u.mem_write(CP_BASE, actual)
                assert inner.u.mem_read(CP_BASE, len(actual)) == actual
                inner.write32(ROUTE, route)
            def _code(inner,u,pc,size,unused):
                # Exact existing ComparatorMachine OS-queue contract in
                # test_native_cp_irq_schedule.py:29..47 and archived flow.
                # This accepts transport ownership only: no consumer, free,
                # platform completion, or colour-stage receipt is supplied.
                a=inner.a
                if (hasattr(inner,'async_callback') and pc==inner.async_callback
                    and u.reg_read(a.UC_ARM_REG_LR)==0xA48CEB
                    and u.reg_read(a.UC_ARM_REG_R0)==0x807A0020):
                    pointer=u.reg_read(a.UC_ARM_REG_R1)
                    item=inner.allocations[pointer]
                    assert item==dict(identity=0x807A0020,length=20,result=0,state='allocated')
                    assert not inner.reject_async
                    item['state']='queued'
                    if not hasattr(inner,'route1_messages'):inner.route1_messages=[]
                    inner.route1_messages.append((pointer,bytes(u.mem_read(pointer,20))))
                    u.reg_write(a.UC_ARM_REG_R0,0)
                    u.reg_write(a.UC_ARM_REG_PC,0xA48CEB)
                    return
                if (pc==0xB443D8 and getattr(inner,'route1_timeout_driver',None)
                    and u.reg_read(a.UC_ARM_REG_LR)==0x4DCE73):
                    # The expected real Wait timeout is diagnostic input.
                    # B443D8 and its allocator/ring-submit code still run.
                    # Only the narrower base fixture's diagnostic assertion
                    # is inapplicable to this declared native timeout case.
                    return
                return super()._code(u,pc,size,unused)
            def call(inner,name,*args,count=200000):
                driver=getattr(inner,'route1_timeout_driver',None)
                if driver is not None:return driver.call(name,*args,count=count)
                return super().call(name,*args,count=count)
        joint = JointFrames(self.cp,self.bundle,sd_bin=raw,ap_window=window(actual),
                            machine_factory=LoadedRoute,preloaded=True)
        joint.machine.route_precondition = dict(value=route,
            supplied='before native initializers and warmup',parameter_template_boot=False)
        if route==1:
            from tools.native_recipe.cp_workers_parent_probe import initialize_parent
            initialize_parent(joint.machine,{})
            from sd260_route1_profile import initialize
            joint.machine.route_precondition['native_profile']=initialize(joint.machine,self.cp)
        assert joint.machine.read32(ROUTE)==route
        joint.machine.route_precondition['extra_transport_contract']=dict(
            caller='0xa48ceb',identity='0x807a0020',bytes=20,
            source='tests/test_native_cp_irq_schedule.py:ComparatorMachine',
            scope='existing offline queue model; consumer not executed',
            host_provided_return=0,native_service_contract_verified=False,
            native_consumer_executed=False,service_completion_supplied=False)
        return joint


def stages(m):
    return list(struct.unpack('<5I',m.u.mem_read(COMMIT+92,20)))


def busy(m):
    return [m.read32(BUSY+4*i) for i in range(13)]


def parent(j, *, slot=4, domain_match=True, parameter=0):
    m=j.machine
    if parameter not in (0,21):
        raise ValueError('Only the existing parameter-zero and verified-21 fixtures are supported')
    if parameter==21:
        from tools.native_recipe.cp_absolute_profile_probe import install_profile21,profile_inputs
        from tools.native_recipe.cp_joint_frames_probe import MASTER
        from tools.native_recipe.cp_workers_probe import SNAPSHOT
        install_profile21(m)
        profile_inputs(m,SNAPSHOT,MASTER)
    m.fixture['slot']=slot
    for offset in (0x14,0x18):
        m.write32(0x1A694F8+offset,12)
    report=run_parent(m,SimpleNamespace(**j.images),{},
                      isolate_recipe=True,domain_match=domain_match)
    assert report['complete_parent_returned'] and report['error'] is None, report
    jobs=[r for r in m.records[-report['queue_records']:] if r[0] in (1,2)]
    assert [r[0] for r in jobs]==[1,2], report
    report['runtime_parameter_input']=parameter
    return report,jobs


def workers(j, jobs, *, reverse=False):
    for record in (list(reversed(jobs)) if reverse else jobs):
        assert not j.machine.receive(record)
    assert busy(j.machine)==[0]*13
    return stages(j.machine)


def alternate(j):
    m=j.machine
    request=m.read32(m.read32(0x173DD98+4))
    m.call(0x4DDB24,request,count=5000000)
    return m.read32(SAVED)


def collect(j):
    m=j.machine
    # These two flags are external scheduler inputs. Route-one's extra 0x200
    # must be emitted by the real alternate SetFlag, never injected here.
    assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
    out=run_collector(m)
    assert out['original_collector_returned'] and out['error'] is None,out['error']
    return out


class NativeTimeoutDriver:
    """Advance a real timed Wait in the existing declared kernel fixture.

    Original 5F0498 supplies the time heap. A paused, genuinely blocked Wait
    gives one explicitly authored timer-IRQ slice a turn: +40=1 is the same
    nesting input used by cp_workers_schedule_probe's event fixture, and its
    separate saved context has I clear, as original 5F1778 does before its
    call to 5F0950. These are simulation scheduling inputs, not a verified
    camera interrupt binding. Every heap, timeout, waiter and ready-list
    update executes original code. No event bit or Wait result is supplied.
    """
    def __init__(self,j):
        from unicorn import UC_HOOK_CODE
        self.j=j;self.m=j.machine;self.k=self.m.kernel;self.u=self.m.u;self.a=self.m.a
        self.heap=0x1B2F2F4;self.task=self.m.read32(self.k.base)
        self.event=self.m.read32(0x1B2FDA4+57*4)
        self.event_flags_before_external=self.m.read32(self.event+12)
        self.expected_event_flags=self.event_flags_before_external|0x1000100
        assert not self.expected_event_flags&0x200
        self.waits=[];self.ticks=[];self.points=Counter();self.blocked=None
        self.diag=[];self.flag_sets=[];self.body_returns=0;self.started=False;self.switch_resumed=False
        assert self.k.task_context_initialized and self.k.event_count==90
        assert self.m.read32(self.k.base+0x40)==0
        self.before_initialize=self.heap_state()
        assert self.before_initialize['percpu_pointer']==0
        self.k.call(0x5F0498,thumb=False)
        self.after_initialize=self.heap_state()
        assert self.after_initialize==dict(percpu_pointer=self.heap,
            words=[0,0,1,0,0x1B2A00C])
        self.hook=self.u.hook_add(UC_HOOK_CODE,self.trace)

    def heap_state(self):
        return dict(percpu_pointer=self.m.read32(self.k.base+0x38),
            words=list(struct.unpack('<5I',self.u.mem_read(self.heap,20))))

    def resources(self):
        m=self.m
        return dict(source_lease=m.state()['source_lease'],
            collectors=m.read32(PUB+60),writer=m.read32(PUB+12),
            readers=m.read32(PUB+8),frame_copies=m.read32(PUB+64),
            publication_epoch=m.read32(PUB+52),actual_apply_bits=m.read32(COMMIT+228))

    def trace(self,u,pc,size,unused):
        a=self.a;m=self.m
        if pc in (0x5F0498,0x5F063C,0x5F0950,0x5F1858,0x5F462C,
                  0x5E8F10,0x5F5928,0xB443D8,
                  self.j.images['source'].entries['ns_collector_return']):
            self.points[hex(pc)]+=1
        if pc==0x5E9A4C and u.reg_read(a.UC_ARM_REG_R0)==0x3A:
            self.flag_sets.append(dict(mask=u.reg_read(a.UC_ARM_REG_R1),
                caller=u.reg_read(a.UC_ARM_REG_LR),flags_before=m.read32(self.event+12)))
        if pc==0x5EA744:
            self.waits.append(dict(event=u.reg_read(a.UC_ARM_REG_R0),
                mask=u.reg_read(a.UC_ARM_REG_R1),mode=u.reg_read(a.UC_ARM_REG_R2),
                timeout=m.read32(u.reg_read(a.UC_ARM_REG_SP)),
                entry_cpsr=u.reg_read(a.UC_ARM_REG_CPSR),
                irq_nesting=m.read32(self.k.base+0x40)))
        if pc in (0x4DCE5C,0x4DD37E):
            self.waits[-1]['actual_return']=u.reg_read(a.UC_ARM_REG_R0)
        if pc==0xB443D8:
            self.diag.append(dict(format=u.reg_read(a.UC_ARM_REG_R0),
                request=u.reg_read(a.UC_ARM_REG_R1),
                return_address=u.reg_read(a.UC_ARM_REG_LR)))
            assert self.diag==[dict(format=0x4DD568,request=0x1357,return_address=0x4DCE73)]
        if pc==0x4DCE72 and self.diag:self.body_returns+=1
        if pc==0x5F5928 and u.reg_read(a.UC_ARM_REG_LR)==0x5EA98C:
            if self.blocked is not None:
                assert len(self.ticks)==5 and not self.switch_resumed
                self.switch_resumed=True
                return  # Execute the original switch after the genuine expiry.
            self.blocked=dict(task=self.task,status=bytes(u.mem_read(self.task+12,1))[0],
                event=m.read32(self.task+0x44),mask=m.read32(self.task+0x48),
                mode=m.read32(self.task+0x4C),callback=m.read32(self.task+0x2C),
                scheduled=m.read32(self.k.base+4),heap=self.heap_state(),
                event_flags=m.read32(self.event+12),resources=self.resources())
            u.emu_stop()

    def call(self,entry,*args,count):
        # Same native-call ABI and preservation checks as LifecycleMachine.
        # The only difference is yielding a blocked original Wait to the
        # declared timer slice, then resuming at the actual native switch.
        assert entry==0x4DCE08 and args==(0x1357,) and not self.started
        self.started=True;m,u,a,k=self.m,self.u,self.a,self.k
        timer_context=u.context_save()
        assert not u.reg_read(a.UC_ARM_REG_CPSR)&0x80
        saved=[getattr(a,'UC_ARM_REG_R'+str(i)) for i in range(4,12)]
        values=[0x6A000000+i*0x121 for i in range(8)]
        u.reg_write(a.UC_ARM_REG_R0,args[0])
        for reg,value in zip(saved,values):u.reg_write(reg,value)
        u.reg_write(a.UC_ARM_REG_SP,0x300FE000);u.reg_write(a.UC_ARM_REG_LR,0x300FF001)
        control=u.reg_read(a.UC_ARM_REG_CPSR)&0xDF
        u.emu_start(entry|1,0x300FF000,count=count)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x5F5928 and self.blocked is not None
        blocked=self.blocked
        assert self.waits==[dict(event=0x3A,mask=0x1000200,mode=2,timeout=4,
            entry_cpsr=self.waits[0]['entry_cpsr'],irq_nesting=0)]
        assert not self.waits[0]['entry_cpsr']&0x80
        assert (blocked['status'],blocked['event'],blocked['mask'],blocked['mode'],
                blocked['callback'],blocked['scheduled'])==(0x2A,self.event,0x1000200,2,0x5F462C,0)
        assert blocked['event_flags']==self.expected_event_flags and blocked['heap']['words'][2:4]==[1,1]
        assert blocked['resources']['source_lease'] and blocked['resources']['collectors']==1
        assert m.read32(self.event)==m.read32(self.event+4)==self.task
        assert m.read32(self.task)==m.read32(self.task+4)==self.event
        wait_context=u.context_save()
        u.context_restore(timer_context)
        # Explicit offline IRQ nesting, never a task/waiter/completion object.
        k.put(k.base+0x40,1)
        try:
            for tick in range(1,6):
                assert not u.reg_read(a.UC_ARM_REG_CPSR)&0x80
                k.call(0x5F0950,thumb=False)
                row=dict(tick=tick,clock=m.read32(self.heap+8),count=m.read32(self.heap+12),
                    task_status=bytes(u.mem_read(self.task+12,1))[0],
                    task_wait_return=m.read32(self.task+36),scheduled=m.read32(k.base+4),
                    event_flags=m.read32(self.event+12),resources=self.resources())
                self.ticks.append(row)
                assert row['clock']==tick+1 and row['event_flags']==self.expected_event_flags
                assert row['resources']==blocked['resources']
                if tick<5:
                    assert row['count']==1 and row['task_status']==0x2A and row['scheduled']==0
                    assert self.points['0x5f462c']==0
                else:
                    assert (row['count'],row['task_status'],row['task_wait_return'],row['scheduled'])==(0,1,0xFFFFFFCE,self.task)
                    assert self.points['0x5f462c']==self.points['0x5e8f10']==1
        finally:
            k.put(k.base+0x40,0)
            u.context_restore(wait_context)
        assert m.read32(k.base+0x40)==0
        u.emu_start(0x5F5928,0x300FF000,count=count)
        assert u.reg_read(a.UC_ARM_REG_PC)==0x300FF000
        assert u.reg_read(a.UC_ARM_REG_SP)==0x300FE000
        assert [u.reg_read(reg) for reg in saved]==values
        assert u.reg_read(a.UC_ARM_REG_CPSR)&0xDF==control and m.state()['lock']==0
        return u.reg_read(a.UC_ARM_REG_R0)

    def report(self):
        assert self.waits[0]['actual_return']==0xFFFFFFCE
        assert len(self.waits)==2 and self.waits[1]==dict(
            event=0x3A,mask=0x100,mode=2,timeout=4,
            entry_cpsr=self.waits[1]['entry_cpsr'],irq_nesting=0,actual_return=0)
        assert not self.waits[1]['entry_cpsr']&0x80
        assert self.body_returns==1 and len(self.diag)==1
        assert self.switch_resumed and self.points['0x5f5928']==2
        assert self.points['0x5f0950']==5 and self.points['0x5f1858']==1
        assert self.points[hex(self.j.images['source'].entries['ns_collector_return'])]==1
        assert self.m.read32(self.event)==self.m.read32(self.event+4)==self.event
        assert self.flag_sets==[
            dict(mask=0x1000100,caller=self.k.return_pc|1,flags_before=self.event_flags_before_external),
            dict(mask=0x800,caller=0x4DD3C7,flags_before=self.expected_event_flags),
            dict(mask=0x1000,caller=0x4DD4BB,flags_before=self.expected_event_flags|0x800)]
        assert self.m.read32(self.event+12)==self.expected_event_flags|0x1800
        return dict(schema=1,time_initializer='0x5f0498',
            before_initialize=self.before_initialize,after_initialize=self.after_initialize,
            actual_waits=self.waits,blocked=self.blocked,ticks=self.ticks,
            native_calls=dict(self.points),diagnostics=self.diag,
            original_switch_resumed=self.switch_resumed,
            diagnostic_returned_to_original_body=self.body_returns==1,
            final_heap=self.heap_state(),final_resources=self.resources(),
            irq_simulation=dict(nesting_address=hex(self.k.base+0x40),input=1,restored=0,
                entry_i_clear_from='saved pre-Wait context; same I prerequisite as original 5F1778',
                camera_irq_binding_verified=False,wall_clock_duration_known=False),
            event_flags_before_external=self.event_flags_before_external,
            external_set_mask=0x1000100,event_flags=self.m.read32(self.event+12),
            original_set_flag_calls=self.flag_sets,
            alternate_200_authored=False,
            wait_return_authored=False,task_or_waiter_result_authored=False,
            diagnostic_native_ring_consumers_executed=False,hardware_completion=False)

    def close(self):self.u.hook_del(self.hook)


def collect_native_timeout(j):
    """Run the whole original collector through its real -50 timed Wait."""
    m=j.machine;driver=NativeTimeoutDriver(j)
    try:
        assert m.kernel.call(0x5E9A4C,0x3A,0x1000100,thumb=False)==0
        m.route1_timeout_driver=driver
        out=run_collector(m)
        assert out['original_collector_returned'] and out['error'] is None,out
        out['native_wait_timeout']=driver.report()
        return out
    finally:
        m.route1_timeout_driver=None
        driver.close()


class Observe:
    """Read-only CPU observation of source/body/actual return boundaries."""
    def __init__(self,j):
        from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_WRITE
        self.m=j.machine;self.counts=Counter();self.returns=[];self.flags=[];self.saved=[]
        self.route_writes=[];self.entries=j.images['route1'].entries
        self.points={0x4DCE08,0x4DCE0C,0x4DDB24,0x4DDB28,0x8C9A5A,0x8C9A6A,0x8C9A6E,0x8C9A72,
                     0x74C408,0x74C830,0xADB18C,0x351780,0x23CF10,0x42BE40,
                     0xB4307E,0xB0A466,0xB0A46E,j.images['source'].entries['ns_collector_return']}
        self.hooks=[self.m.u.hook_add(UC_HOOK_CODE,self.code),
                    self.m.u.hook_add(UC_HOOK_MEM_WRITE,self.write,begin=SAVED,end=SAVED+3),
                    self.m.u.hook_add(UC_HOOK_MEM_WRITE,self.route_write,begin=ROUTE,end=ROUTE+3)]

    def code(self,u,pc,size,data):
        m=self.m;a=m.a
        if pc in self.points:
            self.counts[hex(pc)]+=1
        if pc==self.entries['n1_return']:
            self.returns.append(dict(component=u.reg_read(a.UC_ARM_REG_R0),
                value=u.reg_read(a.UC_ARM_REG_R1),active=m.read32(COMMIT+232),
                epoch=m.read32(COMMIT+4),phase=m.read32(COMMIT+16),
                writer=m.read32(PUB+12),collectors=m.read32(PUB+60),
                source=m.read32(LIFE+72)))
        if pc==0x5E9A4C and u.reg_read(a.UC_ARM_REG_R0)==0x3A:
            self.flags.append(dict(mask=u.reg_read(a.UC_ARM_REG_R1),
                phase=m.read32(COMMIT+16),collectors=m.read32(PUB+60),
                writer=m.read32(PUB+12),source=m.read32(LIFE+72)))

    def write(self,u,access,address,size,value,data):
        self.saved.append(dict(pc=hex(u.reg_read(self.m.a.UC_ARM_REG_PC)),value=value))

    def route_write(self,u,access,address,size,value,data):
        self.route_writes.append(dict(pc=hex(u.reg_read(self.m.a.UC_ARM_REG_PC)),value=value))

    def report(self):
        messages=[]
        for pointer,raw in getattr(self.m,'route1_messages',[]):
            assert self.m.allocations[pointer]==dict(identity=0x807A0020,length=20,result=0,state='queued')
            assert bytes(self.m.u.mem_read(pointer,20))==raw
            messages.append(dict(pointer=hex(pointer),bytes=20,sha256=hashlib.sha256(raw).hexdigest(),
                words=[hex(v) for v in struct.unpack('<5I',raw)],
                accepted_into_offline_queue=True,host_provided_return=0,
                native_service_contract_verified=False,consumer_executed=False,
                service_completion_supplied=False,freed=False))
        return dict(original_calls=dict(self.counts),returns=self.returns,
                    event_set_flags=self.flags,saved_busy_stores=self.saved,
                    native_route_writes=self.route_writes,retained_route1_messages=messages)

    def close(self):
        for h in self.hooks:self.m.u.hook_del(h)


def recovery(j, tick, *, handle):
    """Use the original IRQ gate and full original scheduler receiver."""
    from tools.native_recipe.cp_workers_recovery_probe import receive_scheduler
    m=j.machine
    before=len(m.records)
    m.call(0x4D6CB4,tick,count=400000)
    assert len(m.records)==before+int(bool(handle))
    if not handle:return
    record=m.records[-1]
    assert record[0]==handle
    receive_scheduler(m,record,0x1A694F8 if handle==12 else 0x1A69478)
    return m.records[before+1:]
