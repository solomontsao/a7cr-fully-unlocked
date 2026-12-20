"""Single Thumb application entry for a complete AP-to-POST replay.

The loader and transport are host services. The six colour entry slices
omit intervening OS and hardware calls. Timing and bank events are inputs.
"""
from dataclasses import replace
import json
import struct
from unittest.mock import patch
import test_native_cp_irq_schedule as irq

import pytest
from unicorn import UC_HOOK_CODE, arm_const as arm

from sd260_async_support import start, RingMachine
from sd260_boot_support import baseline
from sd260_handoff import (Adapter, Id, Frozen, REF, MAIL, END, DECLINED, SPENT,
                           TEST_BASE, STATE, SUCCESS)
from sd260_linked import Joined
from sd260_reservation_support import reservation
from sd260_session import sha
from test_native_cp_hot_init import START, cold_prefix, CALLS
from test_sd260_integrated import inputs, session
from test_sd260_linked import pair, FLOW
from test_sd260_reservation_rings import post_case
from test_sd_native_transaction import CP, durable
from tools.native_recipe.colour_handoff import build
from tools.native_recipe.cp_pack import CP_BASE
from tools.native_recipe.cp_joint_frames_probe import compact_expansion_oracle
from tools.native_recipe.cp_publication_ack_probe import ACK
from tools.native_recipe.cp_publication_ack import BYTES

SERVICES, LOAD, LOADED = (TEST_BASE+n*4096 for n in (7,8,9))
TASK = 0x4B6E11


@pytest.fixture(scope='module')
def release_set(pair,baseline,reservation,inputs):
    raw, zero = inputs
    initial = dict(baseline)
    initial[CP] = replace(initial[CP],data=reservation.expected(zero))
    key = Id(boot=53,owner=6,generation=31)
    expected = durable(initial) | {CP:reservation.expected(raw)}
    m = Joined(pair[0],key,initial,raw,expected)
    log = m.boot(0,retry=True)
    status, packet = m.result()
    assert status==SUCCESS and m.events_cpu==FLOW and log['changed_targets']==1
    assert m.frozen.files==expected and packet[8:-4]==m.frozen.manifest(key)
    return build('PRELOAD'), key, packet, m.frozen


def setup(group,cpu=None,*,mode='ok'):
    image,key,packet,frozen = group
    reader = Adapter(image,key,cpu)
    assert reader.is_ap is False and len(packet)==2688
    u=reader.u
    u.mem_write(REF,frozen.manifest(key))
    u.mem_write(MAIL,packet)
    u.mem_write(LOAD,bytes.fromhex('7047'))  # synthetic service returns with bx lr
    u.mem_write(SERVICES,struct.pack('<3I',REF,0 if mode=='no-load' else LOAD|1,
                                    0 if mode=='no-task' else TASK))
    reader.trace=[]
    def seen(u,pc,width,name):
        reader.trace.append(name)
    for name,addr in (dict(image.entries)|{'load':LOAD,'task':TASK}).items():
        u.hook_add(UC_HOOK_CODE,seen,name,begin=addr & ~1,end=addr & ~1)
    return reader


def read_back(reader,key,manifest,stop):
    assert reader.flags()==(1,1,0)
    assert reader.u.reg_read(arm.UC_ARM_REG_R0)==STATE+24
    if manifest is not None:
        reader.u.mem_write(LOADED,manifest)
    reader.u.reg_write(arm.UC_ARM_REG_R0,0 if manifest is None else LOADED)
    return reader.drive(LOAD|1,stop)


def record(group,record_property,**data):
    image,key,packet,frozen=group
    record_property('preload',json.dumps(dict(
        code=image.report(),ap_sha256=sha(frozen.files[CP]),source_sha256=sha(frozen.raw),
        manifest_sha256=sha(frozen.manifest(key)),packet_bytes=len(packet),
        host_loader=True,host_schedule=True,platform_ipc=False,camera_io=False,
        physical_bandwidth=False,hardware_ack=False,installable=False,**data),sort_keys=True))


@pytest.mark.parametrize('mode',['no-offer','no-load','no-task','no-services','no-image',
                                 'changed-cp','changed-ui','other-generation'])
def test_preload_closes_on_admission_or_load_error(release_set,mode,record_property):
    _,key,packet,frozen=release_set
    reader=setup(release_set,mode=mode)
    called=mode in ('no-image','changed-cp','changed-ui','other-generation')
    status=reader.call('ho_preload',key,0 if mode=='no-offer' else MAIL,
                       0 if mode=='no-services' else SERVICES,stop=LOAD if called else END)
    if called:
        ref=frozen.manifest(key)
        if mode=='changed-cp':
            ref=ref[:-1]+bytes([ref[-1]^1])
        if mode=='changed-ui':
            ref=ref[:124]+bytes([ref[124]^1])+ref[125:]
        if mode=='other-generation':
            ref=replace(key,generation=32).packed()+ref[12:]
        status=read_back(reader,key,None if mode=='no-image' else ref,END)
    assert status==DECLINED and reader.flags()==((1,2,1) if called else (1,0,0))
    reader.u.mem_write(SERVICES,struct.pack('<3I',REF,LOAD|1,TASK))
    assert reader.call('ho_preload',key,MAIL,SERVICES)==SPENT
    begin=['ho_preload','ho_choose']
    assert reader.trace==begin+(['load','ho_enter'] if called else [])+begin
    record(release_set,record_property,refusal=mode,loader_called='load' in reader.trace,
           flow=reader.trace,custom_entry=False)


@pytest.mark.parametrize('mode',['disconnected','stable','lost','reset'])
def test_one_invocation_before_load_to_async_post(
        release_set,inputs,reservation,mode,record_property):
    _,key,packet,frozen=release_set
    actual=frozen.files[CP]
    assert inputs[0]==frozen.raw
    class Loaded(RingMachine):
        def _load_initial(self,cp,image,parent_guard,patches):
            assert cp is reservation.cp and image is reservation.bundle.images['lifecycle']
            c=self.reader=setup(release_set,self.u)
            assert not any(self.u.mem_read(CP_BASE,16))
            c.call('ho_preload',key,MAIL,SERVICES,stop=LOAD)
            assert c.flags()==(1,1,0) and not self.read32(START)
            # Only the local loader can populate executable memory.
            assert bytes(self.u.mem_read(STATE+24,2676))==frozen.manifest(key)
            reservation.verify(actual,inputs[0])
            self.u.mem_write(CP_BASE,actual)
            read=bytes(self.u.mem_read(CP_BASE,len(actual)))
            assert read==actual and self.read32(START)==0
            verified=Frozen(frozen.raw,dict(frozen.files)|{CP:read},frozen.paths)
            # Complete the readback check before allowing ANY loaded code.
            # Pause before the task prologue changes the original cold window.
            read_back(c,key,verified.manifest(key),TASK & ~1)
            assert c.flags()==(1,1,1) and self.read32(START)==0
            assert c.trace==['ho_preload','ho_choose','load','ho_enter']
            self.pending_call=self.u.context_save()

        def prepare_inner_route(self, **kwargs):
            assert self.read32(START)==0 and self.reader.flags()==(1,1,1)
            caller=self.u.context_save()
            self.u.context_restore(self.pending_call)
            c=self.reader
            c.drive(TASK,0x4B6E14)
            self.first_stop=self.u.reg_read(arm.UC_ARM_REG_PC)
            assert self.read32(START)==1 and c.flags()==(1,1,1)
            assert c.trace==['ho_preload','ho_choose','load','ho_enter','task']
            assert c.call('ho_preload',key,MAIL,SERVICES)==SPENT
            assert c.trace[-2:]==['ho_preload','ho_choose'] and len(c.trace)==7
            self.u.context_restore(caller)
            return super().prepare_inner_route(**kwargs)

    # The existing test scheduler also drives a first task. Account for
    # the already executed prologue once and run the remaining four slices
    # and the original comparator registration. No CPU state is substituted.
    steps=[]
    def remaining(m,site,stop):
        if not steps:
            assert site==TASK-1 and stop==0x4B6E14 and m.read32(START)==1
            assert m.first_stop==stop and m.reader.trace.count('task')==1
        else:
            assert site==CALLS[0][len(steps)-1]
            cold_prefix(m,site,stop)
        steps.append(site)
        assert m.read32(START)==len(steps) and not any(m.u.mem_read(ACK,BYTES))

    with patch.object(irq,'cold_prefix',remaining):
        j=start(reservation,actual,inputs[0],machine_factory=Loaded)
    assert steps==[TASK-1,*CALLS[0][:-1]] and j.machine.read32(START)==6
    assert j.machine.reader.trace.count('task')==1
    rows={}
    post_case(j,reservation,inputs,actual,mode,rows.__setitem__)
    assert j.machine.reader.flags()==(1,1,1) and j.machine.read32(START)==6
    assert j.machine.parameters[-16:]==[21]*16
    assert j.frames[-1][2]==compact_expansion_oracle(j.cp,j.grids[4])
    assert j.frames[-1][2]!=compact_expansion_oracle(j.cp,j.native)
    record(release_set,record_property,custom_entry=True,loader_called=True,
           flow=j.machine.reader.trace,cold_entry_slices=6,post=json.loads(rows['reservation_rings']))
