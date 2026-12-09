"""Independent A7CR native CP consumer/owner/uploader proof, offline only.

Executes existing CP instructions and the reviewed equivalent copy-loop bytes.
It does not install an upstream patch or claim physical frame synchronization.
"""
from pathlib import Path
import argparse, hashlib, json, random, struct, sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *

BASE=0x108000
CURRENT_SHA='09c23cdd04585fe35d108bb05932b7b968a944cda70c33d95e61f271aab893e0'
NATIVE_SHA='7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306'
OWNER=0x1acc337
FRAME=0x2003518
STRIDE=0x19fc
STACK=0x300ff000
STOP=0x31000000
MMIOS=[0xf3830000,0xf3930000,0xf3a30000,0xf3c30000]
CHUNKS=[(0xd000,0x12c),(0xd200,0xf0),(0xd300,0xf0),(0xd400,0xc0),(0xd500,0xc8),(0xd600,0xa0),(0xd700,0xa0),(0xd800,0x80)]
R0,R1,R2,R3,R4,R5,R6,R7,R8=UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_R5,UC_ARM_REG_R6,UC_ARM_REG_R7,UC_ARM_REG_R8
REGIONS={
 'consumer':(0x324f40,0x325132),
 'consumer_copy':(0x324f52,0x324fbe),
 'consume':(0x324ffc,0x325036),
 'consumer_override_copy':(0x32507a,0x32510a),
 'uploader':(0x682c38,0x682cf0),
 'unlock_hook':(0x682ce0,0x682ce4),
 'owner_getter':(0x644408,0x644424),
 'owner_publish':(0x6444b2,0x6444f2),
 'owner_copy_and_state_wiring':(0x134f10,0x135058),
 'parameter_accessors':(0x651714,0x65171c),
 'destination_index':(0x162bd8,0x162c0c),
}

def sha(b):return hashlib.sha256(b).hexdigest()

class Native:
 def __init__(self,cp):
  self.u=Uc(UC_ARCH_ARM,UC_MODE_THUMB)
  self.u.mem_map(BASE,(len(cp)+4095)&~4095);self.u.mem_write(BASE,cp)
  for address,size in [(0x1280000,0x20000),(0x1ac0000,0x10000),(0x2000000,0x10000),(0x30000000,0x100000),(STOP,4096)]:self.u.mem_map(address,size)
  for a in MMIOS:self.u.mem_map(a,0x10000)
  self.events=[];self.intercepts={}
  self.u.hook_add(UC_HOOK_CODE,self.hook)
 def hook(self,u,at,size,_):
  if at in self.intercepts:self.intercepts[at](u,at)
 def ret(self):self.u.reg_write(UC_ARM_REG_PC,self.u.reg_read(UC_ARM_REG_LR))
 def write32(self,a,v):self.u.mem_write(a,struct.pack('<I',v))
 def read32(self,a):return struct.unpack('<I',self.u.mem_read(a,4))[0]
 def call(self,at,regs=None,stop=STOP):
  self.u.reg_write(UC_ARM_REG_SP,STACK);self.u.reg_write(UC_ARM_REG_LR,STOP|1)
  for r,v in (regs or {}).items():self.u.reg_write(r,v)
  self.u.emu_start(at|1,stop,count=50000)
  assert self.u.reg_read(UC_ARM_REG_PC)==stop
 def memcpy(self,u,at):
  dst,src,n=[u.reg_read(r)for r in (R0,R1,R2)]
  assert 0<n<=0x10000
  self.events.append({'op':'memcpy','destination':hex(dst),'source':hex(src),'bytes':n})
  u.mem_write(dst,bytes(u.mem_read(src,n)));self.ret()

def audit(cp,native,upstream):
 assert sha(cp)==CURRENT_SHA and sha(native)==NATIVE_SHA
 assert len(cp)==len(native)==18085024
 sys.path.insert(0,str(upstream/'src/looks'))
 from looktool import uploadpending
 windows={name:(at,bytes.fromhex(before),bytes.fromhex(after))for name,at,before,after in uploadpending.WINDOWS}
 # Both copied native ranges are byte-identical; this is not an offset-only inference.
 assert cp[0x324f52:0x324fbe]==windows['consumer_copy'][1]
 assert cp[0x32507a:0x32510a]==windows['consumer_override_copy'][1]
 guards={}
 for name,(lo,hi)in REGIONS.items():
  assert cp[lo:hi]==native[lo:hi],name
  guards[name]={'file_offset':hex(lo),'address':hex(lo+BASE),'bytes':hi-lo,'sha256':sha(cp[lo:hi]),'expected_hex':cp[lo:hi].hex(),'native_reference_identical':True}
 descriptor=struct.unpack_from('<3I',cp,0x20124)
 for lo,hi in REGIONS.values():assert 0x20000+descriptor[0]<=lo<hi<=0x20000+descriptor[0]+descriptor[1]
 rows=[]
 # Native owner: two actual selector values and the real getter.
 for index in (0,1):
  m=Native(cp);m.u.mem_write(OWNER,bytes([index]));m.call(0x74c408)
  assert m.u.reg_read(R0)==FRAME+STRIDE*index
  rows.append({'name':f'owner_getter_{index}','ok':True,'frame':hex(m.u.reg_read(R0))})
 # Actual publisher calls the builder for the other frame before toggling owner.
 for index in (0,1):
  m=Native(cp);m.u.mem_write(OWNER,bytes([index]));calls=[]
  def build(u,at):
   calls.append({'owner_during_build':u.mem_read(OWNER,1)[0],'source':hex(u.reg_read(R0)),'destination':hex(u.reg_read(R1))});m.ret()
  m.intercepts[0x23cf10]=build;m.call(0x74c4b2,stop=0x74c4f2)
  assert calls==[{'owner_during_build':index,'source':'0x128a338','destination':hex(FRAME+STRIDE*(index^1))}]
  assert m.u.mem_read(OWNER,1)[0]==index^1
  rows.append({'name':f'owner_publication_{index}','ok':True,'builder_call':calls[0],'owner_after':index^1,'builder_body_modeled_in_this_case':True})
 # The real accessor and copy segment establish 2dc+388=664, and copy dirty/ptr into the next frame.
 for index in (0,1):
  m=Native(cp);old=FRAME+STRIDE*index;new=FRAME+STRIDE*(index^1)
  rng=random.Random(index);raw=bytes(rng.randrange(256)for _ in range(STRIDE));m.u.mem_write(old,raw)
  m.call(0x759714,{R0:new});assert m.u.reg_read(R0)==new+0x2dc
  m.intercepts[0x61e824]=m.memcpy;m.call(0x23cf56,{R8:new+0x2dc,R5:old+0x2dc},stop=0x23cf7a)
  assert bytes(m.u.mem_read(new+0x640,0x6b8))==raw[0x640:0xcf8]
  assert bytes(m.u.mem_read(new+0x664,0x29))==raw[0x664:0x68d]
  rows.append({'name':f'owner_frame_copy_{index}','ok':True,'copy_operations':m.events,'state_offset':'0x664','consumer_parameter_offset':'0x670'})
 # Native hardware mapping, including the reserved address between the four valid destinations.
 for addr,expected in zip(MMIOS+[0xf3b30000,0xf3d30000,0,0xffffffff],[0,1,2,3,4,4,4,4]):
  m=Native(cp);m.write32(0x30010004,addr);m.call(0x26abd8,{R0:0x30010000})
  assert m.u.reg_read(R0)==expected,(hex(addr),m.u.reg_read(R0))
  rows.append({'name':f'destination_{addr:x}','ok':True,'native_index':expected,'ack_bit':hex(2<<((addr>>20)&7))if addr in MMIOS else None})
 # Replay native expansion and the upstream compressed loops at the A7CR addresses.
 for kind,start,end,length in [('consumer_copy',0x42cf52,0x42cfbe,22),('consumer_override_copy',0x42d07a,0x42d10a,48)]:
  replacement=windows[kind][2][:length]
  for seed in range(16):
   results=[]
   for loop in (False,True):
    m=Native(cp);rng=random.Random(seed);raw=bytes(rng.randrange(256)for _ in range(0x100));m.u.mem_write(0x30010000,raw)
    m.u.mem_write(STACK-16,bytes([0xa5])*64)
    if loop:m.u.mem_write(start,replacement)
    reads=[];writes=[]
    def read(u,access,address,size,value,_):
     if 0x30010000<=address<0x30010100:reads.append((address-0x30010000,size))
    def write(u,access,address,size,value,_):
     if STACK-16<=address<STACK+48:writes.append((address-STACK,size))
    m.u.hook_add(UC_HOOK_MEM_READ,read);m.u.hook_add(UC_HOOK_MEM_WRITE,write)
    m.call(start,{R0:0x30010000,R6:0x30010000},stop=end)
    results.append((bytes(m.u.mem_read(STACK-16,64)),reads,writes))
   assert results[0]==results[1],(kind,seed)
   expected=[0,1]+list(range(3,19))if kind=='consumer_copy'else[0x95,0x96]+list(range(0x98,0xa7))+[0x97]
   assert results[0][1]==[(offset,1)for offset in expected]
   assert results[0][2]==[(offset,1)for offset in range(0xc,0x1e)]
   rows.append({'name':f'{kind}_equivalence_{seed}','ok':True,'source_read_order':expected,'destination_bytes':18,'only_stack_0c_to_1d_written':True})
 # Actual uploader issues the same eight synchronous copies to each native destination.
 for addr in MMIOS:
  m=Native(cp);m.write32(0x30010004,addr);m.write32(0x30012004,0x30020000)
  raw=bytes((i*37+9)&255 for i in range(1620));m.u.mem_write(0x30020000,raw)
  def lock(u,at):m.events.append({'op':'lock'});m.ret()
  def unlock(u,at):m.events.append({'op':'unlock','copies_completed':sum(e['op']=='memcpy'for e in m.events)});m.ret()
  m.intercepts.update({0x60747c:lock,0x6075dc:unlock,0x61e824:m.memcpy})
  preserved={reg:0x55000000+reg for reg in (R4,R5,R6,R7,R8,UC_ARM_REG_R9,UC_ARM_REG_R10,UC_ARM_REG_R11)}
  m.call(0x78ac38,{R0:0x30010000,R1:0x30012000,**preserved})
  assert [e['op']for e in m.events]==['lock']+['memcpy']*8+['unlock']
  assert m.events[-1]['copies_completed']==8
  assert b''.join(bytes(m.u.mem_read(addr+at,n))for at,n in CHUNKS)==raw
  assert m.read32(addr+0xad40)==0
  assert all(m.u.reg_read(r)==v for r,v in preserved.items())and m.u.reg_read(UC_ARM_REG_SP)==STACK
  rows.append({'name':f'native_uploader_{addr:x}','ok':True,'events':m.events,'bytes_copied':1620,'registers_and_stack_preserved':True})
 # Exact native consumer treats every nonzero dirty byte as true. No bit7 equality test.
 m=Native(cp);dev,param,control=0x30010000,0x30012000,0x30013000;m.write32(dev+0x184,MMIOS[0]);m.write32(param+0x14,0x30020000)
 m.intercepts[0x78aba4]=lambda u,at:m.ret()
 uploads=[];reads=[]
 def upload(u,at):uploads.append(at);m.ret()
 def read_dirty(u,access,address,size,value,_):
  if address==param+0x18:reads.append(u.reg_read(UC_ARM_REG_PC))
 m.intercepts[0x78ac38]=upload;m.u.hook_add(UC_HOOK_MEM_READ,read_dirty)
 for dirty in range(256):
  uploads.clear();reads.clear();m.u.mem_write(param+0x18,bytes([dirty]));m.u.mem_write(STACK,bytes(8))
  m.call(0x42cf40,{R0:dev,R1:dev,R2:control,R3:param})
  assert len(uploads)==int(dirty!=0) and reads==[0x42cfe4]
  assert m.u.mem_read(param+0x18,1)[0]==dirty
 rows.append({'name':'all_256_native_dirty_values','ok':True,'values_checked':256,'reader':'0x42cfe4','predicate':'nonzero','parameter_copy_unmodified':True,'uploader_and_config_call_modeled_in_this_case':True})
 # Verify actual producer island capacity and preserve the following live shift instruction.
 assert cp[0x1354dc:0x1354e8]==bytes.fromhex('00bf')*6
 assert cp[0x1354e8:0x1354ea]==bytes.fromhex('8901')
 rows.append({'name':'producer_island_is_12_bytes_not_14','ok':True,'start':'0x23d4dc','end_exclusive':'0x23d4e8','preserved_following':'lsls r1, r1, #6','proposed_layout_bytes':[2,4,4,2]})
 return {'schema':'a7cr-video-native-consumer-contract-v1','ok':True,'cp_sha256':sha(cp),'native_gate_reference_sha256':sha(native),'reference_is_fully_stock':False,
  'native_unchanged_guards':guards,'case_count':len(rows),'cases':rows,
  'mapping':{'consumer':'0x42cf40','copy':'0x42cf52','mark':'0x42cf68','resolver':'0x42cf8a','consume':'0x42cffc','override_copy':'0x42d07a','ack_storage':'0x42d0aa','uploader':'0x78ac38','unlock_hook':'0x78ace0','unlock_function':'0x6075dc','memcpy':'0x61e824','owner_getter':'0x74c408','owner_byte':hex(OWNER),'frame_base':hex(FRAME),'frame_stride':hex(STRIDE),'state_offset':'0x664','consumer_parameter_offset':'0x670','ack_frame_0':hex(FRAME+0x670),'ack_frame_1':hex(FRAME+STRIDE+0x670)},
  'camera_io':False,'hardware_acceptance':'pending','limits':['CP is executed with synthetic RAM and MMIO. Locks, memcpy and selected call boundaries are modeled and explicitly scoped per case.','No physical video, DMA scheduling, cache coherence or frame-display completion is established.','All-256 dirty values covers the exact native consumer. It is not a formal proof excluding arbitrary computed aliases elsewhere in firmware.','The two reused copy windows are original executable instruction ranges; no new RAM, file extent or zero-filled cave is assumed.']}

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cp',type=Path,required=True);p.add_argument('--native-reference',type=Path,required=True);p.add_argument('--upstream',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 assert not a.output.exists()
 report=audit(a.cp.read_bytes(),a.native_reference.read_bytes(),a.upstream)
 report['verifier_sha256']=sha(Path(__file__).read_bytes());a.output.write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({'ok':report['ok'],'case_count':report['case_count'],'cp_sha256':report['cp_sha256']}))
