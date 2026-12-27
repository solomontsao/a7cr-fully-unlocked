"""Isolated AArch64 user-space test for the existing imaging message API.

All filesystem inputs are ordinary local application objects. The message
allocator, kernel queue, native C++ library services and delivery timing are
desktop fixtures. There is no system call forwarding, driver or device path.
"""
from collections import Counter, deque
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from struct import pack, unpack
import struct

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, arm64_const as A


def sha(data):
    return sha256(data).hexdigest()


OSAL = '09ebf5980237fc473077dc844763dcb00cba423f431646e3be7c0ca49ea70ff3'
APPS = {
    '211':'10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a',
    '253':'d2d721f76d49a7104482ede1b8af6067d95feecc8c77b7433c051a1f2ccff06f',
    '270':'005f129913e7aa4aa31bc93faf9ef9c8ad41c1a933fc74b3c2d5f5f5651786a8',
}
# CPU addresses in this test are private to Unicorn, with arbitrary load bias.
OS, APP, RAM = 0x48000000, 0x50000000, 0x6B000000
TOP, HALT, BOX, MSG = RAM+0x1f000, RAM+0x1ff00, RAM+0x800, RAM+0x4100
X, SP, PC, LR = A.UC_ARM64_REG_X0, A.UC_ARM64_REG_SP, A.UC_ARM64_REG_PC, A.UC_ARM64_REG_X30
RECV, SEND = 0x80020002, 0x90030001
# No hardware route is bound to this hypothetical extra pair of test queues.
LAB_RX, LAB_TX = 0xEE110003, 0xEE110004
DIAG_RX, DIAG_TX = 0xEE110005, 0xEE110006
CALLS = ('osal_valloc_msg_wait','osal_set_msg_src','osal_snd_msg','osal_free_msg',
         'osal_rcv_msg_tmo','osal_get_msg_src','osal_msg_size')
KERNEL = ('valloc_msg_wait','snd_msg','free_msg','rcv_msg_tmo')
SELECTION = (0,3,2,1,16,15,17,18,5,13,19,20)


def inputs():
    folder = Path(os.environ['A7CR_TEST_PROGRAMS'])
    code = (folder/'lib/libosal_uipc.so').read_bytes()
    assert sha(code)==OSAL
    apps = {'211':folder/'lib/appFw.so',
            '253':Path(os.environ['A7CR_NATIVE_AP_SOURCE']),
            '270':Path(os.environ['A7CR_CONTROL_270_AP'])}
    for key,path in apps.items():
        assert sha(path.read_bytes())==APPS[key]
    return code,apps


class Osal:
    """Run real exports down to a simulated, single-owner kernel mailbox."""
    def __init__(self, library, cpu=None):
        assert __debug__ and sha(library)==OSAL
        self.u=u=cpu if cpu is not None else Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        self.events=[]
        self.freed=[]
        self.owned=False
        self.inbound=deque()
        self.sent=[]
        self.service=None
        self.faults={}
        self.counts=Counter()
        self.hooks=[]
        self.u.mem_map(RAM,0x20000)
        self.u.mem_map(OS,0x20000)
        e=ELFFile(BytesIO(library))
        assert e['e_machine']=='EM_AARCH64' and e.little_endian
        for section in e.iter_segments():
            if section['p_type']=='PT_LOAD':
                u.mem_write(OS+section['p_vaddr'],section.data())
        sy=e.get_section_by_name('.dynsym')
        self.fn={s.name:OS+s['st_value'] for s in sy.iter_symbols()
                 if s.name and s['st_shndx']!='SHN_UNDEF'}
        dynamic=e.get_section_by_name('.rela.dyn')
        for entry in dynamic.iter_relocations():
            s=sy.get_symbol(entry['r_info_sym'])
            code=entry['r_info_type']
            if code==1027:
                val=OS+entry['r_addend']
            else:
                assert code in (257,1025)
                val=self.fn.get(s.name,0)+entry['r_addend']
            u.mem_write(OS+entry['r_offset'],pack('<Q',val))
        for entry in e.get_section_by_name('.rela.plt').iter_relocations():
            name=sy.get_symbol(entry['r_info_sym']).name
            if name in self.fn:
                target=self.fn[name]
            elif name=='ioctl':
                target=RAM+0x100
                self.tap(target,self.simulated_io)
            else:
                target=RAM+0x180
            u.mem_write(OS+entry['r_offset'],pack('<Q',target))
        self.tap(RAM+0x180,self.unexpected)
        for name in CALLS:
            self.tap(self.fn[name],self.trace,name)
        for name in KERNEL:
            self.tap(self.fn['u_osal_'+name],self.request,name)
        self.put('I',self.fn['uconf'],77)

    def tap(self,addr,fn,arg=None):
        self.hooks.append(self.u.hook_add(UC_HOOK_CODE,fn,arg,begin=addr,end=addr))

    def put(self,fmt,addr,*vals):
        self.u.mem_write(addr,pack('<'+fmt,*vals))

    def get(self,fmt,addr):
        return unpack('<'+fmt,self.u.mem_read(addr,struct.calcsize('<'+fmt)))

    def trace(self,u,pc,size,name):
        self.counts[name]+=1

    def request(self,u,pc,size,name):
        assert self.service is None
        self.service=name

    def unexpected(self,u,pc,size,ctx):
        raise AssertionError('Not a modeled user-space dependency')

    def reply(self,code):
        self.u.reg_write(X,code & 0xffffffff)
        self.u.reg_write(PC,self.u.reg_read(LR))

    def lend(self,size,source=0):
        assert not self.owned and 0<size<=4096
        self.owned=True
        self.u.mem_write(MSG-24,bytes(24+size))
        self.put('II',MSG-12,source,size)

    def simulated_io(self,u,pc,size,ctx):
        # Stop at the userspace ABI. Never issue a real ioctl.
        assert u.reg_read(X)==77 and self.service in KERNEL
        kind,self.service=self.service,None
        queue,p=self.get('I4xQ',u.reg_read(X+2))
        assert queue in (RECV,SEND,LAB_RX,LAB_TX,DIAG_RX)
        status=self.faults.pop(kind,0)
        count=wait=0
        if kind=='valloc_msg_wait':
            out,count,wait=self.get('QII',p)
            assert queue in (SEND,LAB_TX)
            if not status:
                self.lend(count)
                self.put('Q',out,MSG)
        elif kind=='rcv_msg_tmo':
            out,wait=self.get('QI',p)
            assert queue in (RECV,LAB_RX,DIAG_RX)
            if not status:
                source,data=self.inbound.popleft()
                count=len(data)
                self.lend(count,source)
                u.mem_write(MSG,data)
                self.put('Q',out,MSG)
        else:
            assert self.owned and p==MSG
            source,count=self.get('II',p-12)
            if kind=='snd_msg':
                assert (queue,source) in ((SEND,RECV),(LAB_TX,LAB_RX))
                if not status:
                    self.sent.append(bytes(u.mem_read(MSG,count)))
            elif kind == 'free_msg' and not status:
                self.freed.append((queue,source,count))
            if not status:
                self.owned=False
        self.events.append((kind,queue,count,wait,status))
        self.reply(status)

    def run(self,start,*args,end=HALT,budget=500000):
        u=self.u
        u.reg_write(SP,TOP)
        u.reg_write(LR,HALT)
        for i,x in enumerate(args):
            u.reg_write(X+i,x)
        u.emu_start(start,end,count=budget)
        assert u.reg_read(PC)==end, 'Unexpected interpreter exit'
        return u.reg_read(X)&0xffffffff

    def call(self,name,*args):
        assert name in CALLS
        return self.run(self.fn[name],*args)

    def echo(self,payload):
        out=BOX
        assert not self.owned
        assert self.call('osal_valloc_msg_wait',SEND,out,len(payload),0)==0
        msg,=self.get('Q',out)
        assert msg==MSG
        self.call('osal_set_msg_src',msg,RECV)
        self.u.mem_write(msg,payload)
        assert self.call('osal_snd_msg',SEND,msg)==0
        assert not self.owned and self.sent[-1]==payload
        self.inbound.append((SEND,self.sent[-1]))
        assert self.call('osal_rcv_msg_tmo',RECV,out,0)==0
        msg,=self.get('Q',out)
        assert msg==MSG and self.call('osal_get_msg_src',msg)==SEND
        assert self.call('osal_msg_size',msg)==len(payload)
        assert bytes(self.u.mem_read(msg,len(payload)))==payload
        assert self.call('osal_free_msg',RECV,msg)==0
        assert not self.owned


class ColourApp(Osal):
    """Unchanged application serializer through the library to the model queue."""
    def load_app(self,code):
        digest = sha(code)
        self.version = next(name for name, pin in APPS.items() if digest == pin)
        elf=ELFFile(BytesIO(code))
        segments=[s for s in elf.iter_segments() if s['p_type']=='PT_LOAD']
        image=bytearray(max(s['p_vaddr']+s['p_filesz'] for s in segments))
        end=max(s['p_vaddr']+s['p_memsz'] for s in segments)
        u=self.u
        for s in segments:
            a=s['p_vaddr']
            image[a:a+s['p_filesz']]=s.data()
        sy=elf.get_section_by_name('.dynsym')
        plt=elf.get_section_by_name('.plt')['sh_addr']
        self.operators={}
        for offset,tag,add in struct.iter_unpack('<QQq',elf.get_section_by_name('.rela.dyn').data()):
            if (tag&0xffffffff)==1027:
                assert offset+8<=len(image)
                struct.pack_into('<Q',image,offset,APP+add)
            elif offset==0x5ba42e8:
                assert sy.get_symbol(tag>>32).name=='__pthread_key_create'
                struct.pack_into('<Q',image,offset,RAM+0x2f0)
        for i,e in enumerate(elf.get_section_by_name('.rela.plt').iter_relocations()):
            sym=sy.get_symbol(e['r_info_sym']).name
            if sym in CALLS:
                struct.pack_into('<Q',image,e['r_offset'],self.fn[sym])
            else:
                self.operators[APP+plt+32+i*16]=sym
        u.mem_map(APP,(end+4095)&~4095)
        u.mem_write(APP,bytes(image))
        self.hooks.append(u.hook_add(UC_HOOK_CODE,self.boundary,
                   begin=APP+plt,end=APP+plt+elf.get_section_by_name('.plt')['sh_size']-1))
        self.tap(APP+0x3682ab8,self.log)
        self.alloc={}
        self.base=RAM+0xb000
        self.messages=[]
        self.external=Counter()
        self.locks=set()
        self.tap(APP+0x3535da0,self.submission)
    def submission(self,u,pc,size,k):
        dst,raw,n,k,out,cnt=[u.reg_read(X+i) for i in range(6)]
        assert dst==SEND and n in (12,0xa04) and not (k or out or cnt)
        self.messages.append(bytes(u.mem_read(raw,n)))
    def log(self,u,pc,size,k):
        self.external['log']+=1
        self.reply(0)
    def boundary(self,u,pc,size,arg):
        name=self.operators.get(pc)
        if name is None:return
        self.external[name]+=1
        x,y,n=[u.reg_read(X+i) for i in range(3)]
        if name=='_Znwm':
            assert 0<x<256
            p=self.base;self.base+=((x+15)&~15)
            assert self.base<RAM+0x10000
            self.alloc[p]=x
            self.u.mem_write(p,bytes(x))
            self.reply(p)
        elif name in ('_ZdlPv','_ZdlPvm'):
            assert self.alloc.pop(x)>0
            self.reply(0)
        elif name in ('_ZNSt13__future_base12_Result_baseC2Ev','_ZNSt13__future_base12_Result_baseD2Ev'):
            self.reply(x)
        elif name=='pthread_mutex_lock':
            assert x not in self.locks
            self.locks.add(x);self.reply(0)
        elif name=='pthread_mutex_unlock':
            self.locks.remove(x);self.reply(0)
        elif name=='memcpy':
            assert n<=4096
            u.mem_write(x,bytes(u.mem_read(y,n)))
            self.reply(x)
        elif name=='memset':
            assert n<=8192
            u.mem_write(x,bytes([y&255])*n)
            self.reply(x)
        else:raise RuntimeError('Not available in portable app boundary: '+name)
    def colour(self,look=0,mode=0,seq=1):
        assert 0<=look<len(SELECTION) and 0<=mode<=16 and 0<seq<=0xffffffff
        assert not self.alloc and not self.locks and not self.owned
        self.base=RAM+0xb000
        self.put('III',BOX,seq,mode,look)
        self.put('I',BOX+16,0xffffffff)
        self.run(APP+0x3541aec,BOX,BOX+16)
        assert self.get('I',BOX+16)==(0,)
        selector = 255 if mode == 16 else SELECTION[look]
        if self.version != '211' and look == 0 and 10 <= mode < 16:
            selector = 249 + mode - 10
        want=pack('<III',0x402f0005,seq,selector)
        assert self.sent[-1]==self.messages[-1]==want
        assert not self.alloc and not self.locks and not self.owned
        return self.sent[-1]

    def received_prefix(self, data):
        """Observe only the known 12-byte colour header up to the size call.

        A reflected copy here tests routing ABI. This does not assert the
        existence or content of a completion, nor run any operation handler.
        """
        assert len(data)==12 and unpack('<I', data[:4])==(0x402f0005,)
        assert not self.owned and not self.inbound
        self.inbound.append((SEND,data))
        size=self.run(APP+0x35319e4,end=APP+0x3531bd4)
        assert self.owned and not self.inbound and size==len(data)
        assert self.u.reg_read(X+20)==MSG and self.u.reg_read(X+21)==0x402f
        assert bytes(self.u.mem_read(MSG,size))==data
        assert self.call('osal_free_msg',RECV,MSG)==0
        assert not self.owned

    def close(self):
        assert not self.owned and not self.locks and not self.alloc
        assert not self.inbound and self.service is None
        for h in self.hooks:
            self.u.hook_del(h)
        self.hooks.clear()
