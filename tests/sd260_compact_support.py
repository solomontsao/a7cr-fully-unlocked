"""One AArch64 worker, guard and publisher in an offline ELF.

The original flat name table exists only as a host-side reference. The CPU
cannot access its fixture page. Guard storage and capture remain laboratory
services, without any allocation or transport contract for the camera.
"""
import ctypes
import json
import struct
import subprocess
import sys
from types import SimpleNamespace, FunctionType, MethodType

from elftools.elf.elffile import ELFFile
import pytest
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_PROT_NONE, UC_PROT_READ, UC_PROT_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_SP, UC_ARM64_REG_PC, UC_ARM64_REG_X30

from sd260_boot_support import BootMachine, SD_LOG
from sd260_guard_support import Guarded, CELL, STACK, KEY, OLD_LOG
from sd260_handoff import Frozen, Id, records
from sd260_linked import ACQUIRE, CAPTURE, BUFFER
from sd260_session import sha
import sd260_transport as wire
from test_sd_native_transaction import durable
from tools.sd_lut.runtime.build import SOURCE, ENTRY, END, STARTUP_STATE
from tools.sd_lut.runtime.emulate import elf_code, FileSystem
from tools.sd_lut.runtime.sd260_compact import language_names, worker_source, storage, LANGUAGES_SHA
from tools.sd_lut.runtime.sd260_guard import BASE

# Oracle-only page. The compiled compact path never references this symbol.
NAMES=0x63000000
PROBE=0x64000000
LINK_STORAGE=0x65000000


def build(folder,compact,*,transport=False,lto=False):
    stem='compact' if compact else 'flat'
    stem+=('-transport' if transport else '')+('-lto' if lto else '')
    generated=folder/(stem+'.c')
    generated.write_text(worker_source(compact=compact))
    script=folder/(stem+'.ld')
    bindings=f'\nsd260_guard_cell = {CELL};\nlab_acquire = {ACQUIRE};\nlab_capture = {CAPTURE};\n'
    if compact:
        bindings+=f'a7cr_languages = {NAMES};\n'
    script.write_text((SOURCE/'link.ld').read_text()+bindings)
    elf=folder/(stem+'.elf')
    zig=[sys.executable,'-m','ziglang']
    assert subprocess.check_output(zig+['version'],text=True).strip()=='0.13.0'
    native=SOURCE.parents[1]/'native_recipe'
    inputs=[generated,SOURCE/'sync_factory.c',native/'colour_handoff.c']
    if not compact:
        inputs.append(SOURCE/'languages.c')
    required=('a7cr_sync_entry','a7cr_sync_start','guard_worker','guarded_callback',
              'sd260_guard_cancel','sd260_guard_claim','ho_run','ho_publish','sd260_compact_path')
    if transport:
        inputs.append(native/'colour_transport.c')
        required+=('ct_init','ct_tick','ct_stop','ct_bind','ct_out','ct_in')
    subprocess.run(zig+['cc','-DA7CR_SD260=1','-DCOLOUR_EMULATION=1','-DHANDOFF_AP',
        *(['-DCT_AP'] if transport else []),
        '-target','aarch64-linux-gnu','-Oz','-g','-flto' if lto else '-fno-lto',
        '-fno-vectorize','-fno-slp-vectorize',
        '-I',str(SOURCE),'-I',str(native),'-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-mno-outline-atomics','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
        '-ffunction-sections','-fdata-sections','-Wl,--gc-sections',
        *['-Wl,-u,'+name for name in required],'-nostdlib','-static',
        '-Wl,--script='+str(script),'-Wl,--entry=a7cr_sync_entry','-Wl,--no-undefined',
        '-Wl,--build-id=none','-o',str(elf),*[str(p) for p in inputs]],check=True)
    with elf.open('rb') as f:
        e=ELFFile(f)
        assert e.header['e_machine']=='EM_AARCH64' and e.little_endian
        assert all(s.name=='.code' or not (s['sh_flags']&2 and s['sh_size']) for s in e.iter_sections())
        assert all(s['sh_type'] not in ('SHT_RELA','SHT_REL') or not s['sh_size'] for s in e.iter_sections())
    entry,at,code,symbols=elf_code(elf)
    assert entry==at==ENTRY
    assert all(at<=symbols[n]<at+len(code) for n in required)
    assert symbols['a7cr_startup_state']==symbols['a7cr_once']==STARTUP_STATE
    assert (symbols['a7cr_languages']==NAMES)==compact
    table={k:v for k,v in storage().items() if k not in ('stem_hex','offsets')}
    if compact and not transport:
        assert 0<len(code)<=END-ENTRY
    return elf,dict(code_bytes=len(code),margin=END-ENTRY-len(code),sha256=sha(code),
                    compiler='zig 0.13.0',compact=compact,table=table,
                    transport=transport,lto=lto,retained_entries=list(required),
                    generated_source_sha256=sha(generated.read_bytes()),
                    baseline_worker_sha256=BASE,baseline_language_sha256=LANGUAGES_SHA,
                    laboratory_bindings={k:hex(v) for k,v in dict(
                        guard=CELL,acquire=ACQUIRE,capture=CAPTURE,context=BUFFER,
                        language_oracle=NAMES,path_probe=PROBE,
                        transport_storage=LINK_STORAGE).items()},
                    external_guard_bytes=32,external_context_bytes=8448,installable=False)


@pytest.fixture(scope='module')
def compact_pair(tmp_path_factory):
    folder=tmp_path_factory.mktemp('compact-worker')
    return build(folder,True),build(folder,False)


@pytest.fixture(scope='module')
def transport_variants(tmp_path_factory):
    folder=tmp_path_factory.mktemp('compact-transport')
    return tuple(build(folder,True,transport=True,lto=enabled) for enabled in (False,True))


class BoundTransport:
    """Drive the worker ELF's six AP entries with host-owned protocol storage.

    The original Transport helper supplies clocks and frame buffers. No copy
    of separately compiled AP transport code is mapped into this processor.
    """
    def __init__(self,machine):
        self.ap=True
        self.u=machine.uc
        self.r0,self.lr=UC_ARM64_REG_X0,UC_ARM64_REG_X30
        self.pc,self.sp=UC_ARM64_REG_PC,UC_ARM64_REG_SP
        names=('ct_init','ct_tick','ct_stop','ct_bind','ct_out','ct_in')
        self.image=SimpleNamespace(entries={n:machine.symbols[n] for n in names})
        # The old transport fixture's page coincides with guard storage.
        # Reuse its exact helper code in a private namespace, without changing
        # that fixture or mapping a second copy of the AP executable.
        base=LINK_STORAGE
        relocated={n:getattr(wire,n)-wire.LAB+base for n in
                   ('LAB','LOCAL','KEY','FRAME','PACKET','END','STACK')}
        for name in ('call','init','state','bind','emit','feed'):
            original=getattr(wire.Transport,name)
            method=FunctionType(original.__code__,dict(original.__globals__,**relocated),
                                original.__name__,original.__defaults__,original.__closure__)
            setattr(self,name,MethodType(method,self))
        self.u.mem_map(base,65536)
        self.u.mem_write(relocated['KEY'],machine.identity.packed())
        self.u.mem_write(relocated['LOCAL']+2724,b'guard')
        self.size=wire.DATA
        self.calls=[]
        for name,pc in self.image.entries.items():
            self.u.hook_add(UC_HOOK_CODE,self.observe,name,begin=pc,end=pc)

    def observe(self,cpu,pc,width,name):
        self.calls.append(name)


def paths(elf):
    _,start,code,symbols=elf_code(elf)
    u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    u.mem_map(start,(len(code)+4095)&~4095)
    u.mem_write(start,code)
    u.mem_map(PROBE,0x10000)
    out=PROBE+128
    rows=[]
    for i in range(71):
        for kind in range(3):
            u.mem_write(PROBE,b'\xa5'*512)
            for r,n in enumerate((i,kind,out)):
                u.reg_write(UC_ARM64_REG_X0+r,n)
            u.reg_write(UC_ARM64_REG_SP,PROBE+0xfff0)
            u.reg_write(UC_ARM64_REG_X30,PROBE+0x1000)
            u.emu_start(symbols['sd260_compact_path'],PROBE+0x1000,count=10000)
            assert u.reg_read(UC_ARM64_REG_PC)==PROBE+0x1000
            data=bytes(u.mem_read(out,256))
            end=data.index(0)+1
            assert end<=180 and bytes(u.mem_read(PROBE,128))==b'\xa5'*128
            assert data[end:]==b'\xa5'*(256-end)
            rows.append(data[:end])
    return rows


class Compact(Guarded):
    def __init__(self,built,files,raw,expected,*,key=KEY,mode='ok',capture_cancel=False,**options):
        # Reuse Guarded's controller and recovery assertions, supplying the
        # reference table explicitly because it is absent from this ELF.
        elf,self.code=built
        persisted=FileSystem({p:f for p,f in files.items() if p.startswith(('/usr/','/cp/'))})
        if hasattr(files,'capacity_origin'):
            persisted.capacity_origin=files.capacity_origin
        names,_=language_names()
        table=b''.join(n.encode().ljust(42,b'\0') for n in names)
        BootMachine.__init__(self,elf,table,persisted,raw,accelerate_crc=False,
                             sd_files={SD_LOG:OLD_LOG},**options)
        self.uc.mem_protect(NAMES,4096,UC_PROT_NONE)
        self.key=key
        self.controller=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        _,start,code,_=elf_code(elf)
        self.controller.mem_map(start,(len(code)+4095)&~4095)
        self.controller.mem_write(start,code)
        self.controller.mem_map(STACK,8192)
        self.shared=ctypes.create_string_buffer(8192)
        page=(ctypes.addressof(self.shared)+4095)&~4095
        for cpu in (self.uc,self.controller):
            cpu.mem_map_ptr(CELL,4096,UC_PROT_READ|UC_PROT_WRITE,page)
        self.uc.mem_write(CELL,struct.pack('<3I',*key))
        self.identity=Id(*key)
        self.mode=mode
        self.capture_cancel=capture_cancel
        self.frozen=None
        self.trace=[]
        self.uc.mem_map(ACQUIRE,4096)
        self.uc.mem_write(ACQUIRE,bytes.fromhex('c0035fd6')*2)
        self.uc.mem_map(BUFFER,3*4096)
        self.uc.mem_write(BUFFER,self.identity.packed())
        self.uc.mem_write(BUFFER+24,self.identity.packed() if mode!='wrong-owner' else bytes(12))
        self.reference=Frozen.freeze(self,raw or b'',expected).manifest(self.identity)
        self.uc.mem_write(BUFFER+3080,self.reference)
        for name in ('a7cr_sync_entry','lab_acquire','ho_run','guarded_callback',
                     'guard_worker','lab_capture','sd260_guard_claim','ho_publish'):
            pc=self.symbols[name]
            self.uc.hook_add(UC_HOOK_CODE,self.observe,name,begin=pc,end=pc)

    def observe(self,cpu,pc,width,name):
        self.trace.append(name)
        if pc==ACQUIRE:
            cpu.reg_write(UC_ARM64_REG_X0,0 if self.mode=='missing' else BUFFER)
        elif pc==CAPTURE:
            assert self.guard.returned and cpu.reg_read(UC_ARM64_REG_X0)==BUFFER
            assert not self.fds and not self.sd_handles
            self.frozen=Frozen.freeze(self,self.bin or b'',durable(self.files))
            proof=records(self,self.frozen.manifest(self.identity))
            if self.mode=='bad-record':
                proof=bytes(4)+proof[4:]
            cpu.mem_write(BUFFER+36,proof)
            cpu.reg_write(UC_ARM64_REG_X0,int(self.mode!='no-snapshot'))
            if self.capture_cancel:
                assert self.control('cancel')==5

    def publish_result(self):
        status,=struct.unpack('<I',self.uc.mem_read(BUFFER+8444,4))
        data=bytes(self.uc.mem_read(BUFFER+5756,2688))
        return status,data if any(data) else None

    def record_compact(self,record_property,case,**extra):
        self.no_log()
        status,packet=self.publish_result()
        record_property('compact',json.dumps(dict(case=case,code=self.code,flow=self.trace,
            guard=self.guard._asdict(),publish_status=status,offer_bytes=len(packet) if packet else 0,
            targets=len(durable(self.files)),readonly=self.usr_ro,sd_log_calls=0,
            bin_sha256=sha(self.bin or b''),reference_sha256=sha(self.reference),
            cp_sha256=sha(self.files['/cp/cpapp-b.bin'].data),host_snapshot=True,
            host_shared_memory=True,camera_io=False,hardware_ack=False,platform_ipc=False,
            installable=False,**extra),sort_keys=True))
