"""Independent software sink driven solely by CPU output stores.

The callback ports are private interpreter pages. Boot, reset, completion
and consume events are supplied by the test. There is no hardware provider.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
from sd260_proof_support import IMAGE, STATE, PORT, DONE, DATA, ASK, END, READ, QUERY, REPLY
from test_sd260_isp_observation import WINDOW
from tools.native_recipe.cp_publication_ack_probe import TARGETS

class Provider:
    def __init__(self,u,session,mode):
        self.u=u
        self.boot,self.reset=51,1
        self.mode=mode
        self.banks={}
        self.high=[0]*4
        self.staging={}
        self.pending=None
        self.hold=None
        self.last=None
        self.armed=None
        self.fault=None
        self.queries=[]
        self.completions=[]
        self.samples=[]
        self.written=0
        self.loads=0
        self.holds=0
        self.consumed=[]
        self.words=[]
        self.cost=0
        self.on_service=None
        self.hooks=[]
        u.mem_map(IMAGE,4096)
        u.mem_write(IMAGE,session.client)
        u.mem_protect(IMAGE,4096,UC_PROT_READ|UC_PROT_EXEC)
        u.mem_map(STATE,4096)
        u.mem_map(ASK&~4095,4096)
        u.mem_write(ASK,bytes.fromhex('704700bf')*3)
        u.mem_write(PORT,struct.pack('<7I',2,mode,self.boot,self.reset,ASK|1,END|1,READ|1))
        self.hooks.append(u.hook_add(UC_HOOK_CODE,self.service,begin=ASK,end=READ))
        for target in TARGETS:
            for a,b in ((0xAD40,0xAD43),(0xD000,0xD87F)):
                self.hooks.append(u.hook_add(UC_HOOK_MEM_WRITE,self.store,begin=target+a,end=target+b))
        u.ctl_flush_tb()

    def store(self,u,access,at,size,value,user):
        ch=TARGETS.index(at&~0xffff)
        offset=at&0xffff
        assert size==4
        if offset==0xAD40:
            if value==1:
                self.staging[ch]=[]
                self.banks.pop(ch,None)
                self.hold=None
            elif ch in self.staging:
                words=self.staging.pop(ch)
                self.loads+=1
                if tuple(p for p,v in words)==WINDOW:
                    data=struct.pack('<405I',*(v for p,v in words))
                    self.high[ch]+=1
                    self.banks[ch]=(self.high[ch],data,self.armed)
            return
        assert ch in self.staging and offset in WINDOW
        self.written+=4
        if self.fault==('drop',offset):return
        if self.fault==('corrupt',offset):value^=1
        self.staging[ch].append((offset,value))

    def service(self,u,pc,size,user):
        if self.on_service is not None:self.on_service(pc)
        if pc==ASK:
            q=QUERY.unpack(u.mem_read(u.reg_read(UC_ARM_REG_R0),QUERY.size))
            out=u.reg_read(UC_ARM_REG_R1)
            boot,reset,use,epoch,ch,bank,active=q
            assert ch<4 and boot==self.boot and reset==self.reset
            self.queries.append(q)
            self.cost+=QUERY.size+REPLY.size
            self.last=q
            old=self.banks.get(ch)
            held=bool(active and old and active==old[0] and old[2] and
                old[2][:2]==q[:2] and old[2][3:6]==q[3:6])
            if self.mode==1:assert not held
            self.hold=(q,old[1]) if held else None
            self.armed=None if held else q
            response=[*q,2 if held else 1]
            if self.fault=='reply-stale':response[2]-=1
            if self.fault=='reply-wrong':response[6]^=1
            u.mem_write(out,REPLY.pack(*response))
            u.reg_write(UC_ARM_REG_R0,0 if self.fault=='timeout' else 1)
        elif pc==END:
            q=self.armed
            self.completions.append(q)
            self.cost+=32
            old=self.banks.get(q[4]) if q else None
            if old is None or old[2]!=q or self.fault=='no-completion':
                u.reg_write(UC_ARM_REG_R0,0)
                return
            reply=[*q[:6],old[0],3]
            if self.fault=='completion-stale':reply[2]-=1
            if self.fault=='counter-stale':reply[6]=max(1,old[0]-1)
            if self.fault=='completion-wrong':reply[4]=(reply[4]+1)%4
            self.done=reply
            u.mem_write(DONE,REPLY.pack(*reply))
            u.reg_write(UC_ARM_REG_R0,DONE)
        elif pc==READ:
            q=self.armed
            old=self.banks[q[4]]
            self.samples.append(old[1])
            self.cost+=1620
            u.mem_write(DATA,old[1])
            if self.fault=='reset-during-read':
                self.reset_all()
            if self.fault=='completion-changed':
                u.mem_write(DONE+24,struct.pack('<I',self.done[6]+1))
            u.reg_write(UC_ARM_REG_R0,DATA)

    def reset_all(self):
        self.reset+=1
        self.banks.clear()
        self.high=[0]*4
        self.hold=None
        self.u.mem_write(PORT+12,struct.pack('<I',self.reset))

    def drop(self,ch):
        self.banks.pop(ch,None)

    def consume(self,ch,expected,uploaded):
        if uploaded:
            bank=self.banks.get(ch)
            actual=None if bank is None else bank[1]
        else:
            assert self.hold and self.hold[0][4]==ch
            actual=self.hold[1]
            self.holds+=1
        self.hold=None
        self.armed=None
        if actual==expected:self.consumed.append(ch)
        return actual

    def retired(self):
        return struct.unpack('<I',self.u.mem_read(STATE+16,4))[0]

    def close(self):
        for hook in self.hooks:self.u.hook_del(hook)

