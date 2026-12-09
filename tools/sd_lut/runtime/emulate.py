"""Run compiled ARM64 in memory, never invoking host/device operations.

Default /usr is ro,sync,noatime,nodiratime. Capacity tracks distinct inodes,
data and ext2 indirect blocks, including unlinked files held by modeled FDs or
explicit external resource mappings. Directory growth and physical persistence
are excluded. PowerCut preserves completed calls, not torn flash sectors.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass
import posixpath
import struct
import zlib
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X8, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC
from elftools.elf.elffile import ELFFile

class PowerCut(Exception):pass

class FileSystem(dict):
    """Carries the allocation origin across modeled cold boots."""
    pass

@dataclass
class File:
    data: bytes
    ino: int
    mode: int = 0o100644
    uid: int = 1000
    gid: int = 1000
    epoch: int = 1
    stat_size: int | None = None
    dev: int | None = None
    ctime: int | None = None

def ext2_blocks(size, block_size=1024):
    """Dense regular file allocation, including all pointer levels."""
    blocks=(size+block_size-1)//block_size;p=block_size//4
    remaining=max(0,blocks-12);extra=0
    if remaining:extra+=1;remaining=max(0,remaining-p)
    if remaining:
        used=min(remaining,p*p);extra+=1+(used+p-1)//p;remaining-=used
    if remaining:extra+=1+(remaining+p*p-1)//(p*p)+(remaining+p-1)//p
    return blocks+extra

def elf_code(elf):
    with open(elf,'rb') as f:
        e=ELFFile(f);s=e.get_section_by_name('.code')
        symbols={x.name:x['st_value'] for x in e.get_section_by_name('.symtab').iter_symbols()}
        return e.header['e_entry'],s['sh_addr'],s.data(),symbols

def elf_languages(elf):
    _,address,code,symbols=elf_code(elf);at=symbols['a7cr_languages']-address
    assert 0<=at and at+68*42<=len(code),'Language table must be embedded in this worker'
    return code[at:at+68*42]

class Machine:
    def __init__(self, elf, languages, files, bin_data, *, slide=0, accelerate_crc=True,
                 fault=None, usr_flags=0xc11, usr_readonly=None,
                 usr_device='/dev/nflasha15', usr_type='ext2', mount_options=None,
                 free_blocks=None, free_inodes=None, block_size=1024, mount_data=None,
                 euid=0, egid=0, reserved_blocks=0, held_paths=(),
                 sd_present=True, sd_drive='A', sd_files=None,
                 directories=None, sd_ready_after_scans=0,
                 directory_open_errors=None, directory_fsync_errors=None):
        origin=getattr(files,'capacity_origin',None)
        self.files=FileSystem(copy.deepcopy(files));self.bin=bin_data;self.sd_pos=0
        assert len(sd_drive)==1 and 'A'<=sd_drive<='Z'
        self.sd_present=sd_present;self.sd_drive=sd_drive;self.sd_files=dict(sd_files or {});self.sd_handles={}
        assert isinstance(sd_ready_after_scans,int) and sd_ready_after_scans>=0
        self.sd_ready_after_scans=sd_ready_after_scans;self.sd_scans=0;self.virtual_ns=0
        # Parent presence is explicit. In particular, O_CREAT cannot invent
        # /tmp/jiritsu. The compatibility default includes it for archived
        # workers; current worker tests also exercise a genuinely absent parent.
        self.directories=set(directories if directories is not None else
            ('/','/usr','/usr/share','/usr/share/app','/cp','/proc','/proc/self','/tmp','/tmp/jiritsu'))
        # Model filesystem-specific directory capabilities independently from
        # ordinary files: FAT/device mount points need not allow dir fsync.
        self.directory_open_errors=dict(directory_open_errors or {})
        self.directory_fsync_errors=dict(directory_fsync_errors or {})
        assert all(isinstance(value,int) and value<0 for errors in
                   (self.directory_open_errors,self.directory_fsync_errors) for value in errors.values())
        for path,f in self.files.items():
            if f.dev is None:f.dev=self.path_device(path)
        self.fds={};self.next_fd=20;self.next_ino=max((f.ino for f in files.values()),default=0)+1
        # These simulate another AP thread's FD/mmap, not a directory entry.
        # A new Machine represents a cold boot and does not inherit mappings.
        self.held_files={p:self.files[p] for p in held_paths}
        self.events=[];self.fault=fault;self.crc_calls=0;self.accelerate_crc=accelerate_crc;self.slide=slide
        self.usr_flags=usr_flags if usr_readonly is None else (usr_flags&~1)|int(usr_readonly)
        self.initial_usr_flags=self.usr_flags;self.usr_device=usr_device;self.usr_type=usr_type
        self.extra_mount_options=mount_options or [];self.block_size=block_size
        self.euid=euid;self.egid=egid;self.reserved_blocks=reserved_blocks
        if origin is not None and free_blocks is None and free_inodes is None and origin['block_size']==block_size:
            self.base_blocks=origin['base_blocks'];self.base_inodes=origin['base_inodes']
            self.initial_free_blocks=origin['free_blocks'];self.initial_free_inodes=origin['free_inodes']
        else:
            self.base_blocks=self.usr_blocks();self.base_inodes=len(self.usr_inodes())
            self.initial_free_blocks=59690 if free_blocks is None else free_blocks
            self.initial_free_inodes=10000 if free_inodes is None else free_inodes
        self.files.capacity_origin={'base_blocks':self.base_blocks,'base_inodes':self.base_inodes,
            'free_blocks':self.initial_free_blocks,'free_inodes':self.initial_free_inodes,'block_size':block_size}
        self.peak_extra_blocks=0;self.peak_extra_inodes=0
        self.uc=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        entry,address,code,symbols=elf_code(elf);self.entry=entry+slide
        lang_address=symbols['a7cr_languages'];offset=lang_address-address
        embedded=0<=offset and offset+68*42<=len(code)
        if embedded:
            actual=code[offset:offset+68*42]
            assert languages is None or languages==actual,'Do not overwrite candidate ROM constants'
            languages=actual
        assert languages is not None and len(languages)==68*42
        self.languages=languages
        sd_addresses=[symbols.get(n,a)+slide for n,a in [('a7cr_sd_open',0x367f67c),('a7cr_sd_read',0x367f6b0),('a7cr_sd_close',0x367f69c),('a7cr_sd_write',0x367f6ec)]]
        ranges=[(address+slide,address+slide+len(code)),(lang_address+slide,lang_address+slide+len(languages))]+[(a,a+4) for a in sd_addresses]
        for p in sorted({p for start,end in ranges for p in range(start&~4095,(end+4095)&~4095,4096)}):self.uc.mem_map(p,4096)
        self.uc.mem_write(address+slide,code)
        if not embedded:self.uc.mem_write(lang_address+slide,languages)
        self.heap=0x10000000;self.heap_size=34*1024*1024;self.uc.mem_map(self.heap,self.heap_size)
        self.uc.mem_map(0x20000000,0x40000);self.uc.reg_write(UC_ARM64_REG_SP,0x20040000-16)
        self.uc.reg_write(UC_ARM64_REG_X30,0x30000000);self.uc.mem_map(0x30000000,4096)
        self.uc.hook_add(UC_HOOK_INTR,self.syscall)
        for a,fn in zip(sd_addresses,[self.sd_open,self.sd_read,self.sd_close,self.sd_write]):self.uc.hook_add(UC_HOOK_CODE,fn,begin=a,end=a)
        if accelerate_crc:
            a=symbols['sync_crc']+slide;self.uc.hook_add(UC_HOOK_CODE,self.crc,begin=a,end=a)
        self.refresh_mounts(mount_data)

    @property
    def usr_ro(self):return bool(self.usr_flags&1)
    @staticmethod
    def path_device(path):
        return 1 if path=='/usr' or path.startswith('/usr/') else 2 if path=='/cp' or path.startswith('/cp/') else 3 if path.startswith('/proc/') else 4
    def usr_inodes(self):
        entries=list(self.files.items())+list(self.held_files.items())
        entries += [(fd[0],fd[3]) for fd in self.fds.values() if fd[3] is not None]
        return {(f.dev,f.ino):f for p,f in entries if p.startswith('/usr/')}
    def usr_blocks(self):return sum(ext2_blocks(len(f.data),self.block_size) for f in self.usr_inodes().values())
    def release_held(self,path=None):
        """Model external readers closing; existing unlinked inodes may free."""
        if path is None:self.held_files.clear()
        else:self.held_files.pop(path)
        self.capacity()
    def changed_metadata(self,f,*,content=False):
        f.ctime=max(f.epoch,f.ctime or f.epoch)+1
        if content:f.epoch=f.ctime
    def capacity(self):
        blocks=self.usr_blocks()-self.base_blocks;inodes=len(self.usr_inodes())-self.base_inodes
        self.peak_extra_blocks=max(self.peak_extra_blocks,blocks);self.peak_extra_inodes=max(self.peak_extra_inodes,inodes)
        return self.initial_free_blocks-blocks,self.initial_free_inodes-inodes
    def refresh_mounts(self,data=None):
        if data is None:
            opts=['ro' if self.usr_ro else 'rw']
            opts += [s for b,s in [(2,'nosuid'),(4,'nodev'),(8,'noexec'),(16,'sync'),(128,'dirsync'),(1024,'noatime'),(2048,'nodiratime'),(1<<21,'relatime'),(1<<24,'strictatime'),(1<<25,'lazytime')] if self.usr_flags&b]
            opts += self.extra_mount_options
            data=(f'{self.usr_device} /usr {self.usr_type} '+','.join(opts)+' 0 0\n/dev/nflasha8 /cp vfat rw,sync,noatime,nodiratime 0 0\n').encode()
        # Linux /proc/mounts is a symlink to self/mounts. O_NOFOLLOW applies
        # to the final component, so the worker must use /proc/self/mounts.
        if '/proc/self/mounts' in self.files:self.files['/proc/self/mounts'].data=data
        else:self.files['/proc/self/mounts']=File(data,self.next_ino,0o100444,stat_size=0,dev=3);self.next_ino+=1
        if '/proc/mounts' not in self.files:
            self.files['/proc/mounts']=File(b'self/mounts',self.next_ino,0o120777,dev=3);self.next_ino+=1
    def reg(self,n):return self.uc.reg_read(UC_ARM64_REG_X0+n)
    def ret(self,value,jump=False):
        self.uc.reg_write(UC_ARM64_REG_X0,value&((1<<64)-1))
        if jump:self.uc.reg_write(UC_ARM64_REG_PC,self.uc.reg_read(UC_ARM64_REG_X30))
    def cstr(self,a):
        out=b''
        while len(out)<512:
            chunk=bytes(self.uc.mem_read(a,min(512-len(out),4096-(a&4095))))
            if b'\0' in chunk:return (out+chunk.split(b'\0',1)[0]).decode('ascii')
            out+=chunk;a+=len(chunk)
        raise AssertionError('Unterminated modeled path')
    def crc(self,uc,a,size,user):
        self.crc_calls+=1;self.ret(zlib.crc32(bytes(uc.mem_read(self.reg(0),self.reg(1))))&0xffffffff,True)
    def event(self,op,path,**kw):
        e={'op':op,'path':path,**kw};self.events.append(e)
        return self.fault(self,e) if self.fault else None
    def sd_open(self,uc,a,size,user):
        p=self.cstr(self.reg(0))
        if p=='A:/A7CR6.BIN':self.sd_scans+=1
        r=self.event('sd_open',p,flags=self.reg(1),scan=self.sd_scans)
        ready=self.sd_present and self.sd_scans>self.sd_ready_after_scans
        if r is not None:self.ret(r,True)
        elif ready and p==self.sd_drive+':/A7CR6.BIN' and self.bin is not None:
            assert self.reg(1)==1
            self.sd_handles[1]=p;self.sd_pos=0;uc.mem_write(self.reg(2),struct.pack('<Q',1));self.ret(0,True)
        elif ready and p==self.sd_drive+':/A7CRSYN.LOG':
            assert self.reg(1)==14,'Only the audited Sony Create|Truncate mode'
            self.sd_files[p]=b'';self.sd_handles[2]=p;uc.mem_write(self.reg(2),struct.pack('<Q',2));self.ret(0,True)
        else:self.ret(-2,True)
    def sd_read(self,uc,a,size,user):
        assert self.reg(0)==1 and 1 in self.sd_handles
        count=self.reg(2);r=self.event('sd_read',self.sd_handles[1],offset=self.sd_pos,requested=count)
        if r is not None and r<0:self.ret(r,True);return
        if r is not None:count=min(count,r)
        chunk=self.bin[self.sd_pos:self.sd_pos+count];self.sd_pos+=len(chunk)
        if chunk:uc.mem_write(self.reg(1),chunk)
        uc.mem_write(self.reg(3),struct.pack('<Q',len(chunk)));self.ret(0,True)
    def sd_write(self,uc,a,size,user):
        assert self.reg(0)==2 and 2 in self.sd_handles
        p=self.sd_handles[2];count=self.reg(2);assert count==256
        r=self.event('sd_write',p,requested=count)
        if r is None or r==0:self.sd_files[p]=bytes(uc.mem_read(self.reg(1),count))
        elif r==1:self.sd_files[p]=bytes(uc.mem_read(self.reg(1),count//2)) # Sony wrapper reports short write as 1.
        self.ret(r or 0,True)
    def sd_close(self,uc,a,size,user):
        p=self.sd_handles.pop(self.reg(0));self.ret(self.event('sd_close',p) or 0,True)
    def readonly(self,*paths):return self.usr_ro and any(p=='/usr' or p.startswith('/usr/') for p in paths)
    def stat(self,f):
        raw=bytearray(128);links=sum(g is f for g in self.files.values())
        struct.pack_into('<QQIIII',raw,0,f.dev or 1,f.ino,f.mode,links,f.uid,f.gid)
        struct.pack_into('<q',raw,48,len(f.data) if f.stat_size is None else f.stat_size)
        blocks=ext2_blocks(len(f.data),self.block_size)*self.block_size//512 if f.dev==1 else (len(f.data)+511)//512
        struct.pack_into('<I',raw,56,self.block_size);struct.pack_into('<q',raw,64,blocks)
        struct.pack_into('<qq',raw,88,f.epoch,0);struct.pack_into('<qq',raw,104,f.ctime or f.epoch,0);return bytes(raw)
    def syscall(self,uc,intno,user):
        nr=uc.reg_read(UC_ARM64_REG_X8);a=[self.reg(i) for i in range(6)];result=0
        if nr==175:result=self.euid
        elif nr==172:result=123
        elif nr==101:
            sec,nsec=struct.unpack('<qq',bytes(uc.mem_read(a[0],16)))
            assert sec>=0 and 0<=nsec<1_000_000_000
            duration=sec*1_000_000_000+nsec
            # EINTR defaults to zero elapsed time. Tests can overwrite the
            # remainder via the recorded address to model partial waits.
            uc.mem_write(a[1],struct.pack('<qq',sec,nsec))
            r=self.event('sleep','nanosleep',requested_ns=duration,remaining_address=a[1],
                         usr_flags=self.usr_flags,virtual_ns=self.virtual_ns)
            result=r or 0
            if not result:self.virtual_ns+=duration
        elif nr==222:
            assert a[1]<=self.heap_size and a[2]==3 and a[3]==0x22
            r=self.event('mmap','anonymous',length=a[1]);result=self.heap if r is None else r
        elif nr==215:result=0
        elif nr==40:
            p=self.cstr(a[1]);data=self.cstr(a[4]) if a[4] else None
            r=self.event('mount',p,flags=a[3],data=data)
            if r is not None:result=r
            elif p!='/usr' or not a[3]&32:result=-22
            else:
                self.usr_flags=a[3]&~32
                if data is not None:self.extra_mount_options=data.split(',') if data else []
                self.refresh_mounts();self.event('after_mount',p,flags=self.usr_flags)
        elif nr==43:
            p=self.cstr(a[0]);free,inodes=self.capacity();r=self.event('statfs',p,free_blocks=free,free_inodes=inodes,block_size=self.block_size)
            if r is not None:result=r
            else:
                raw=bytearray(120);struct.pack_into('<7Q',raw,0,0xef53,self.block_size,752024,max(0,free),max(0,free-self.reserved_blocks),187680,max(0,inodes))
                struct.pack_into('<3Q',raw,64,255,self.block_size,self.usr_flags);uc.mem_write(a[1],bytes(raw))
        elif nr==56:
            p=self.cstr(a[1]);flags=a[2];r=self.event('open',p,flags=flags);normalized=p.rstrip('/') or '/'
            if r is not None:result=r
            elif self.readonly(p) and flags&(3|64|512):result=-30
            elif flags&0x10000 or normalized in self.directories:
                if normalized not in self.directories:result=-20 if p in self.files else -2
                elif normalized in self.directory_open_errors:result=self.directory_open_errors[normalized]
                else:result=self.next_fd;self.next_fd+=1;self.fds[result]=[p,0,flags,None]
            elif p in self.files and flags&64 and flags&128:result=-17
            elif p in self.files and self.files[p].mode&0o170000==0o120000:result=-40
            elif posixpath.dirname(p) not in self.directories:result=-2
            elif p not in self.files and not flags&64:result=-2
            elif p not in self.files and p.startswith('/usr/') and self.capacity()[1]<=0:result=-28
            else:
                if p not in self.files:self.files[p]=File(b'',self.next_ino,0o100000|a[3],self.euid,self.egid,dev=self.path_device(p));self.next_ino+=1
                if flags&512:self.files[p].data=b''
                result=self.next_fd;self.next_fd+=1;self.fds[result]=[p,0,flags,self.files[p]];self.capacity()
        elif nr==57:
            if a[0] not in self.fds:result=-9
            else:fd=self.fds.pop(a[0]);self.capacity();result=self.event('close',fd[0]) or 0
        elif nr in (63,67):
            p,pos,flags,f=self.fds[a[0]];pos=a[3] if nr==67 else pos;r=self.event('read',p,offset=pos,requested=a[2])
            if r is not None and r<0:result=r
            else:
                chunk=f.data[pos:pos+(a[2] if r is None else min(a[2],r))]
                if chunk:uc.mem_write(a[1],chunk)
                result=len(chunk)
                if nr==63:self.fds[a[0]][1]+=result
        elif nr in (64,68):
            p,pos,flags,f=self.fds[a[0]];pos=a[3] if nr==68 else pos;assert flags&3
            r=self.event('pwrite' if nr==68 else 'write',p,offset=pos,requested=a[2])
            if r is not None and r<0:result=r
            elif self.readonly(p):result=-30
            else:
                size=a[2] if r is None else min(a[2],r);old=f.data
                growth=ext2_blocks(max(len(old),pos+size),self.block_size)-ext2_blocks(len(old),self.block_size)
                if p.startswith('/usr/') and growth>self.capacity()[0]:result=-28
                else:
                    data=bytes(uc.mem_read(a[1],size));f.data=old[:pos]+bytes(max(0,pos-len(old)))+data+old[pos+size:]
                    self.changed_metadata(f,content=True);result=size
                    if nr==64:self.fds[a[0]][1]+=result
                    self.capacity();self.event('after_pwrite' if nr==68 else 'after_write',p,offset=pos,bytes=size)
        elif nr==62:assert a[2]==0;self.fds[a[0]][1]=a[1];result=a[1]
        elif nr in (79,80):
            p=self.cstr(a[1]) if nr==79 else self.fds[a[0]][0];r=self.event('stat',p,flags=a[3] if nr==79 else 0)
            if r is not None:result=r
            elif nr==79 and p not in self.files:result=-2
            else:uc.mem_write(a[2] if nr==79 else a[1],self.stat(self.files[p] if nr==79 else self.fds[a[0]][3]))
        elif nr in (52,55):
            p,_,_,f=self.fds[a[0]]
            if self.readonly(p):result=-30
            else:
                if nr==52:f.mode=(f.mode&0xf000)|a[1]
                else:f.uid=a[1];f.gid=a[2]
                self.changed_metadata(f)
        elif nr==82:
            path,_,_,file=self.fds[a[0]];r=self.event('fsync',path)
            result=r if r is not None else self.directory_fsync_errors.get(path.rstrip('/') or '/',0) if file is None else 0
        elif nr==35:
            p=self.cstr(a[1]);r=self.event('unlink',p)
            if r is not None:result=r
            elif self.readonly(p):result=-30
            elif p not in self.files:result=-2
            else:self.changed_metadata(self.files.pop(p));self.capacity();self.event('after_unlink',p)
        elif nr in (37,38):
            old,new=self.cstr(a[1]),self.cstr(a[3]);op='link' if nr==37 else 'rename';r=self.event(op,old,target=new)
            if r is not None:result=r
            elif self.readonly(old,new):result=-30
            elif old not in self.files:result=-2
            elif posixpath.dirname(new) not in self.directories:result=-2
            elif self.path_device(old)!=self.path_device(new):result=-18
            elif nr==37 and new in self.files:result=-17
            else:
                source=self.files[old]
                # POSIX: renaming two names of the same inode is a no-op,
                # preserving BOTH names, not unlinking the source name.
                if nr==37 or self.files.get(new) is not source:
                    if nr==38 and new in self.files:self.changed_metadata(self.files[new])
                    self.files[new]=source if nr==37 else self.files.pop(old)
                    self.changed_metadata(source)
                self.capacity();self.event('after_'+op,old,target=new)
        else:raise AssertionError('Unmodelled syscall %d'%nr)
        self.ret(result)
    def run(self,*,require_result=True):
        try:self.uc.emu_start(self.entry,0x30000000,timeout=120_000_000)
        except PowerCut:return {'power_cut':True,'camera_io':False,'usr_flags':self.usr_flags}
        assert self.uc.reg_read(UC_ARM64_REG_PC)==0x30000000,'Worker exceeded emulator timeout'
        # Do not mistake an inherited previous-boot record for this execution.
        written={e['path'] for e in self.events if e['op']=='after_write'}
        raw=None
        for path in ('/tmp/a7cr.sync2.result','/tmp/jiritsu/a7cr.sync2.result'):
            candidate=self.files[path].data if path in self.files and path in written else b''
            if len(candidate)==32 and candidate[:8]==b'A7CSYN02' and zlib.crc32(candidate[:28])==struct.unpack_from('<I',candidate,28)[0]:
                raw=candidate;break
        assert raw is not None or not require_result,'No valid result was emitted by this worker execution'
        status,changed,count=struct.unpack_from('<iII',raw,12) if raw else (None,None,None)
        assert not self.fds,'Leaked emulated descriptors'
        free,inodes=self.capacity()
        return {'status':status,'changed':changed,'count':count,'diagnostic_result_available':raw is not None,'crc_accelerated':self.accelerate_crc,
                'crc_calls':self.crc_calls,'events':len(self.events),'camera_io':False,
                'virtual_wait_ms':self.virtual_ns//1_000_000,'sd_scans':self.sd_scans,
                'usr_flags':self.usr_flags,'initial_usr_flags':self.initial_usr_flags,'free_blocks':free,
                'free_inodes':inodes,'peak_extra_blocks':self.peak_extra_blocks,'peak_extra_inodes':self.peak_extra_inodes,
                'held_resource_inodes':len({(f.dev,f.ino) for f in self.held_files.values()}),
                'hardware_acceptance':'pending','capacity_model':'distinct inode data and ext2 indirect blocks, including held/unlinked files; directory growth excluded'}
