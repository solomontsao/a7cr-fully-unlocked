"""AArch64 worker execution against an in-memory filesystem, never a camera.

The syscall/VFS model is explicit. CRC acceleration is optional and recorded;
all filesystem/state-machine instructions remain the compiled ARM64 worker.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass
import struct
import zlib
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X8, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC
from elftools.elf.elffile import ELFFile

class PowerCut(Exception):
    pass

@dataclass
class File:
    data: bytes
    ino: int
    mode: int = 0o100644
    uid: int = 1000
    gid: int = 1000
    epoch: int = 1

class Machine:
    def __init__(self, elf, languages, files, bin_data, *, slide=0, accelerate_crc=True, fault=None):
        self.files = copy.deepcopy(files)
        self.bin = bin_data
        self.sd_pos = 0
        self.fds = {}
        self.next_fd = 20
        self.next_ino = max((f.ino for f in self.files.values()), default=0)+1
        self.events = []
        self.fault = fault
        self.crc_calls = 0
        self.accelerate_crc = accelerate_crc
        self.slide = slide
        self.uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        with open(elf,'rb') as f:
            e = ELFFile(f);section=e.get_section_by_name('.code');code=section.data()
            self.entry=e.header['e_entry']+slide
            symbols={s.name:s['st_value'] for s in e.get_section_by_name('.symtab').iter_symbols()}
        assert len(code)<=0x3e9385c-0x3e90310
        self.uc.mem_map(0x3e90000+slide,0x6000)
        self.uc.mem_write(0x3e90310+slide,code)
        assert len(languages)==68*42
        self.uc.mem_write(0x3e94d0c+slide,languages)
        self.uc.mem_map(0x367f000+slide,0x1000)
        self.heap=0x10000000;self.heap_size=34*1024*1024
        self.uc.mem_map(self.heap,self.heap_size)
        self.uc.mem_map(0x20000000,0x80000)
        self.uc.reg_write(UC_ARM64_REG_SP,0x20080000-16)
        self.uc.reg_write(UC_ARM64_REG_X30,0x30000000)
        self.uc.mem_map(0x30000000,0x1000)
        self.uc.hook_add(UC_HOOK_INTR,self.syscall)
        for address,method in [(0x367f67c,self.sd_open),(0x367f6b0,self.sd_read),(0x367f69c,self.sd_close)]:
            self.uc.hook_add(UC_HOOK_CODE,method,begin=address+slide,end=address+slide)
        if accelerate_crc:
            self.uc.hook_add(UC_HOOK_CODE,self.crc,begin=symbols['sync_crc']+slide,end=symbols['sync_crc']+slide)

    def reg(self,n):return self.uc.reg_read(UC_ARM64_REG_X0+n)
    def ret(self,value,jump=False):
        self.uc.reg_write(UC_ARM64_REG_X0,value&((1<<64)-1))
        if jump:self.uc.reg_write(UC_ARM64_REG_PC,self.uc.reg_read(UC_ARM64_REG_X30))
    def cstr(self,address):
        raw=bytes(self.uc.mem_read(address,180));return raw.split(b'\0',1)[0].decode('ascii')
    def crc(self,uc,address,size,user):
        self.crc_calls+=1;self.ret(zlib.crc32(bytes(uc.mem_read(self.reg(0),self.reg(1))))&0xffffffff,True)
    def sd_open(self,uc,address,size,user):
        path=self.cstr(self.reg(0))
        if path=='A:/A7CR6.BIN' and self.bin is not None:
            self.sd_pos=0;uc.mem_write(self.reg(2),struct.pack('<Q',1));self.ret(0,True)
        else:self.ret(-2,True)
    def sd_read(self,uc,address,size,user):
        count=self.reg(2);chunk=self.bin[self.sd_pos:self.sd_pos+count];self.sd_pos+=len(chunk)
        uc.mem_write(self.reg(1),chunk);uc.mem_write(self.reg(3),struct.pack('<Q',len(chunk)));self.ret(0,True)
    def sd_close(self,uc,address,size,user):self.ret(0,True)
    def event(self,op,path,**kw):
        data={'op':op,'path':path,**kw};self.events.append(data)
        return self.fault(self,data) if self.fault else None
    def syscall(self,uc,intno,user):
        nr=uc.reg_read(UC_ARM64_REG_X8);a=[self.reg(i) for i in range(6)];result=0
        if nr==222:
            assert a[1]<=self.heap_size and a[2]==3 and a[3]==0x22
            result=self.heap
        elif nr==215:result=0
        elif nr==56:
            path=self.cstr(a[1]);flags=a[2]
            override=self.event('open',path,flags=flags)
            if override is not None:result=override
            elif flags&0x10000:
                if path not in ['/usr/share/app','/cp']:result=-2
                else:result=self.next_fd;self.next_fd+=1;self.fds[result]=[path,0,flags]
            elif path in self.files and flags&64 and flags&128:result=-17
            elif path in self.files and self.files[path].mode&0o170000 == 0o120000:result=-40
            elif path not in self.files and not flags&64:result=-2
            else:
                if path not in self.files:
                    self.files[path]=File(b'',self.next_ino,0o100000|a[3]);self.next_ino+=1
                if flags&512:self.files[path].data=b''
                result=self.next_fd;self.next_fd+=1;self.fds[result]=[path,0,flags]
        elif nr==57:
            if a[0] not in self.fds:result=-9
            else:self.fds.pop(a[0]);result=0
        elif nr in (63,67):
            path,pos,flags=self.fds[a[0]];pos=a[3] if nr==67 else pos
            override=self.event('read',path,offset=pos,requested=a[2])
            if override is not None and override<0:result=override
            else:
                count=a[2] if override is None else min(a[2],override)
                chunk=self.files[path].data[pos:pos+count];uc.mem_write(a[1],chunk);result=len(chunk)
                if nr==63:self.fds[a[0]][1]+=result
        elif nr in (64,68):
            path,pos,flags=self.fds[a[0]];pos=a[3] if nr==68 else pos
            assert flags&3
            override=self.event('pwrite' if nr==68 else 'write',path,offset=pos,requested=a[2])
            if override is not None and override<0:result=override
            else:
                size=a[2] if override is None else min(a[2],override)
                data=bytes(uc.mem_read(a[1],size));old=self.files[path].data
                self.files[path].data=old[:pos]+bytes(max(0,pos-len(old)))+data+old[pos+size:]
                self.files[path].epoch+=1;result=size
                if nr==64:self.fds[a[0]][1]+=result
                self.event('after_pwrite' if nr==68 else 'after_write',path,offset=pos,bytes=size)
        elif nr==62:
            assert a[2]==0;self.fds[a[0]][1]=a[1];result=a[1]
        elif nr==80:
            path=self.fds[a[0]][0];f=self.files[path];raw=bytearray(128)
            struct.pack_into('<QQIIII',raw,0,1,f.ino,f.mode,1,f.uid,f.gid)
            struct.pack_into('<q',raw,48,len(f.data));struct.pack_into('<I',raw,56,4096)
            struct.pack_into('<q',raw,64,(len(f.data)+511)//512)
            struct.pack_into('<qq',raw,88,f.epoch,0);struct.pack_into('<qq',raw,104,f.epoch,0)
            uc.mem_write(a[1],bytes(raw))
        elif nr in (52,55):
            f=self.files[self.fds[a[0]][0]]
            if nr==52:f.mode=(f.mode&0xf000)|a[1]
            else:f.uid=a[1];f.gid=a[2]
            f.epoch+=1
        elif nr==82:
            path=self.fds[a[0]][0];override=self.event('fsync',path)
            result=0 if override is None else override
        elif nr==35:
            path=self.cstr(a[1]);override=self.event('unlink',path)
            if override is not None:result=override
            elif path not in self.files:result=-2
            else:self.files.pop(path);self.event('after_unlink',path)
        elif nr==38:
            old,new=self.cstr(a[1]),self.cstr(a[3]);override=self.event('rename',old,target=new)
            if override is not None:result=override
            elif old not in self.files:result=-2
            else:self.files[new]=self.files.pop(old);self.event('after_rename',old,target=new)
        else:raise AssertionError('Unmodelled syscall %d'%nr)
        self.ret(result)
    def run(self):
        try:self.uc.emu_start(self.entry,0x30000000)
        except PowerCut:return {'power_cut':True,'camera_io':False}
        path='/tmp/jiritsu/a7cr.sync2.result'
        assert path in self.files
        raw=self.files[path].data
        assert len(raw)==32 and raw[:8]==b'A7CSYN02' and zlib.crc32(raw[:28])==struct.unpack_from('<I',raw,28)[0]
        status,changed,count=struct.unpack_from('<iII',raw,12)
        assert not self.fds, 'Leaked emulated descriptors'
        return {'status':status,'changed':changed,'count':count,'crc_accelerated':self.accelerate_crc,
                'crc_calls':self.crc_calls,'events':len(self.events),'camera_io':False,'hardware_acceptance':'pending'}
