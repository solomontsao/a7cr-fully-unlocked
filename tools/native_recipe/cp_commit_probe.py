"""Original-instruction component/collector probes with explicit RAM fixtures.

RUNNING/RETURNED scheduler boundaries are constructed here. No native worker
is replaced by a success stub, and this module does not claim either complete
351780/23CF10 execution or production scheduling acceptance.
"""
from __future__ import annotations

from dataclasses import dataclass,field
import hashlib
import struct

from .cp_commit import build_commit, commit_patches, STATE_VA
from .cp_lifecycle import build_lifecycle, initial_state, STATE_VA as LIFE
from .cp_pack import CP_BASE, CP_SHA256, PROPOSED_VA, compile_pack
from .cp_policy import build_policy
from .cp_residual import build_residual, residual_patches
from .cp_runtime import build_runtime
from .schema import neutral_recipe


@dataclass(frozen=True)
class Images:
    runtime: object
    policy: object
    lifecycle: object
    commit: object
    residual: object
    patch_cache: dict = field(default_factory=dict,compare=False,repr=False)
    publication: object | None = None


def build_images(*,publication=False):
    runtime=build_runtime()
    policy=build_policy(runtime.entries['nr_validate_pack'])
    lifecycle=build_lifecycle()
    pub=None
    if publication:
        from .cp_publication import build_publication
        pub=build_publication()
    commit=build_commit(lifecycle,policy,pub)
    residual=build_residual(0x127F00 if pub else 0x127D00,commit.entries['nc_residual_acquire'],
                             commit.entries['nc_residual_completed'])
    return Images(runtime,policy,lifecycle,commit,residual,publication=pub)


class CommitMachine:
    context=0x30000000
    root=0x30001000
    environment=0x30002000
    request=0x30003000
    source=0x30004000
    snapshot=0x1733C88
    native_grid=0x3000C000
    stack=0x3001F000
    stop=0x3001E000
    owner=0x173DD98
    gamma_input=0x206E198+0x1DC

    def __init__(self,cp,images,mode=4,slot=0,*,residual=True,gamma=True):
        from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_HOOK_CODE
        from unicorn.arm_const import UC_ARM_REG_LR
        if hashlib.sha256(cp).hexdigest()!=CP_SHA256:
            raise ValueError('Exact A7CR 2.53 CP is required')
        self.cp,self.images,self.mode,self.slot=cp,images,mode,slot
        self.u=u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
        u.mem_map(0x100000,0x3000000)
        u.mem_map(self.context,0x20000)
        u.mem_write(CP_BASE,cp)
        for image in (images.runtime,images.policy,images.lifecycle):
            u.mem_write(image.base,image.code)
        cache=images.patch_cache
        if images.publication is not None:
            from .cp_publication import publication_patches
            if 'publication' not in cache:
                cache['publication']=publication_patches(cp,images.publication)
            for at,raw in cache['publication'].items():
                u.mem_write(CP_BASE+at,raw)
        if 'commit' not in cache:
            cache['commit']=commit_patches(cp,images.commit)
        for at,raw in cache['commit'].items():
            u.mem_write(CP_BASE+at,raw)
        if residual:
            if 'residual' not in cache:
                cache['residual']=residual_patches(cp,images.residual)
            for at,raw in cache['residual'].items():
                u.mem_write(CP_BASE+at,raw)
        if gamma:
            if 'gamma' not in cache:
                from .cp_gamma import build_gamma,prototype_patches
                wrapper=build_gamma(0x126000,images.commit.entries['nc_gamma_acquire'])
                cache['gamma']=prototype_patches(cp,wrapper)
            for at,raw in cache['gamma'].items():
                u.mem_write(CP_BASE+at,raw)
        self.recipe=neutral_recipe(contract=2)
        # An authored algorithm fixture, never an A7CR colour calibration.
        for curve in self.recipe['gamma']:
            end=curve['y'][-1]
            curve['y']=[round(end*(index/128)**1.17) for index in range(129)]
        self.grids=[bytes(((index+slot*17)%127-63)&255 for index in range(1215))
                    for slot in range(6)]
        recipes=[self.recipe]*6 if mode==4 else [None]*6
        grids=[bytes(1215)]*6 if mode==2 else self.grids
        self.pack,_=compile_pack(cp,recipes,grids,contract=2)
        if mode==1:
            self.pack=bytes(len(self.pack))
        elif mode==0:
            self.pack=b'BAD!'+self.pack[4:]
        u.mem_write(PROPOSED_VA,self.pack)
        u.mem_write(LIFE,initial_state())
        self.write32(self.owner+4,self.request)
        self.write32(self.request,0x1729)
        self.write32(self.context,self.root)
        self.write32(self.context+4,self.environment)
        self.write32(self.root+4,self.source)
        self.write32(self.source,self.snapshot)
        u.mem_write(self.root+1,b'\x01')
        u.mem_write(self.root+0x2E,bytes([249+slot]))
        self.write32(self.snapshot+0x964,249+slot)
        u.mem_write(self.environment+0x1A0,struct.pack('<3H',997,1003,1109))
        u.mem_write(0x1794E60+0x1E0,bytes.fromhex(self.recipe['basis']['matrix_hex']))
        u.mem_write(0x1792960+0x1250,bytes.fromhex(self.recipe['basis']['cc1_hex']))
        u.mem_write(0x1792960+0xF00,struct.pack('<16h',*range(-16,0)))
        u.mem_write(self.native_grid,b'\x09'*1215)
        self.native_logs=[]
        def trace(cpu,address,size,unused):
            if address==0xB443D8:
                self.native_logs.append(cpu.reg_read(UC_ARM_REG_LR))
                raise AssertionError(f'Native log/assert in component probe: {self.native_logs[-1]:08x}')
        u.hook_add(UC_HOOK_CODE,trace,begin=0xB443D8,end=0xB443D8)

    def write32(self,at,value):
        self.u.mem_write(at,struct.pack('<I',value))

    def read32(self,at):
        return struct.unpack('<I',self.u.mem_read(at,4))[0]

    def call(self,address,*args,registers=None,count=12000000):
        from unicorn.arm_const import (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
            UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,
            UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11,UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC)
        saved=(UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8,
               UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11)
        values={reg:0x77110000+index*0x123 for index,reg in enumerate(saved)}
        for reg,value in values.items(): self.u.reg_write(reg,value)
        for reg,value in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3),args):
            self.u.reg_write(reg,value)
        for reg,value in (registers or {}).items():
            self.u.reg_write(reg,value)
            if reg in values: values[reg]=value
        self.u.reg_write(UC_ARM_REG_SP,self.stack)
        self.u.reg_write(UC_ARM_REG_LR,self.stop|1)
        self.u.emu_start(address|1,self.stop,count=count)
        if self.u.reg_read(UC_ARM_REG_PC)!=self.stop or self.u.reg_read(UC_ARM_REG_SP)!=self.stack:
            raise AssertionError('Actual instruction call failed to return with its original stack')
        if any(self.u.reg_read(reg)!=value for reg,value in values.items()):
            raise AssertionError('Callee-saved register changed')
        return self.u.reg_read(UC_ARM_REG_R0)

    def invoke(self,name,*args):
        entries={**self.images.runtime.entries,**self.images.lifecycle.entries,**self.images.commit.entries}
        if self.images.publication is not None:
            entries.update(self.images.publication.entries)
        return self.call(entries[name],*args)

    def admit(self):
        self.epoch=self.invoke('nl_admit',0x1729)
        if not self.epoch: raise AssertionError('Native lifecycle admission rejected the fixture')
        mode=self.invoke('nc_begin',self.owner,self.epoch,self.slot,self.snapshot)
        if mode!=self.mode: raise AssertionError(('Actual classifier differs',mode,self.mode))
        return self.epoch

    def model_worker_boundary(self,component,state=3):
        """Construct scheduler state explicitly; does not execute a worker."""
        self.write32(LIFE+24+component*4,state)
        if state in (3,4): self.write32(LIFE+32+component*4,1)

    def residual(self,*,native_tag=0x101):
        from unicorn.arm_const import UC_ARM_REG_R5,UC_ARM_REG_R9,UC_ARM_REG_R10
        state=0x2003518+0x19FC+0x664
        self.call(0xC2F490,native_tag>>8,native_tag&255,self.native_grid,registers={
            UC_ARM_REG_R5:state,UC_ARM_REG_R9:self.context,UC_ARM_REG_R10:self.root})
        return self.read32(state+0x184),int.from_bytes(self.u.mem_read(state+0x188,2),'little')

    def gamma(self,domain=0):
        inp=self.gamma_input
        self.u.mem_write(inp,bytes(0x80))
        self.u.mem_write(inp+6,b'\x01')
        self.u.mem_write(inp+4,bytes([domain]))
        self.write32(inp+12,249+self.slot)
        self.write32(inp+40,3 if domain else 0)
        bank=0x206E198+0x1FCC+0xA94
        result=self.call(0x42BE40,0,inp,bank+0x1B0,bank)
        return bytes(self.u.mem_read(bank,0xA94)),result

    def statuses(self):
        return list(struct.unpack('<5I',self.u.mem_read(STATE_VA+92,20)))
