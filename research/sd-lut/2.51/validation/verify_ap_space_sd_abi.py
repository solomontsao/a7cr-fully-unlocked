"""Independent fixed-base AP/SD ABI verification. No camera or signing APIs."""
from pathlib import Path
import io,json,hashlib,struct
import numpy as np
from elftools.elf.elffile import ELFFile
import argparse,stat
parser=argparse.ArgumentParser(description="Read-only published 2.50 AP code-space and Sony SD wrapper audit; no camera access")
parser.add_argument('--ap',type=Path,required=True)
parser.add_argument('--worker-elf',type=Path,required=True,help='Published 2.50 validation artifact sync-worker.elf, not a newly compiled 2.51 worker')
parser.add_argument('--fsys-lib',type=Path,required=True,help='libInfraFsys.so extracted read-only from the same pinned 2.50 n15')
parser.add_argument('--output',type=Path,required=True)
options=parser.parse_args()
if options.output.exists():raise ValueError('Refusing to overwrite output')
def regular_read(path,maximum):
 import os
 fd=os.open(path,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NONBLOCK',0))
 with os.fdopen(fd,'rb') as f:
  info=os.fstat(f.fileno())
  if not stat.S_ISREG(info.st_mode) or info.st_size>maximum:raise ValueError('Expected bounded regular file')
  raw=f.read(maximum+1)
  if len(raw)>maximum:raise ValueError('Input grew beyond bound')
  return raw
b=regular_read(options.ap,99960744)
assert hashlib.sha256(b).hexdigest()=='a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'
e=ELFFile(io.BytesIO(b));new=(0x3e96000,0x3e9e000);old=(0x3e90310,0x3e95834)
worker_elf=regular_read(options.worker_elf,2*1024*1024)
we=ELFFile(io.BytesIO(worker_elf));wc=we.get_section_by_name('.code');assert wc.data()==b[old[0]:old[0]+wc['sh_size']]
assert hashlib.sha256(wc.data()).hexdigest()=='e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595'
worker_maps=sorted(set((s['st_value'],s.name[:2]) for s in we.get_section_by_name('.symtab').iter_symbols() if s.name.startswith(('$x','$d')) and old[0]<=s['st_value']<old[1]))
assert worker_maps[:3]==[(0x3e90310,'$x'),(0x3e90e60,'$x'),(0x3e90f7c,'$x')] and all(kind=='$d' for _,kind in worker_maps[3:])
worker_code_end=worker_maps[3][0];assert worker_code_end==0x3e948e0
def signed(v,n):return np.where(v&(1<<(n-1)),v-(1<<n),v)
def references(data,base,target):
 w=np.frombuffer(data[:len(data)//4*4],'<u4');pc=base+np.arange(len(w),dtype=np.int64)*4
 specs=[('B/BL',(w&0x7c000000)==0x14000000,signed((w&0x3ffffff).astype(np.int64),26)*4+pc),
 ('B.cond',(w&0xff000010)==0x54000000,signed(((w>>5)&0x7ffff).astype(np.int64),19)*4+pc),
 ('CBZ/CBNZ',(w&0x7e000000)==0x34000000,signed(((w>>5)&0x7ffff).astype(np.int64),19)*4+pc),
 ('TBZ/TBNZ',(w&0x7e000000)==0x36000000,signed(((w>>5)&0x3fff).astype(np.int64),14)*4+pc),
 ('ADR',(w&0x9f000000)==0x10000000,signed((((w>>5)&0x7ffff)*4+((w>>29)&3)).astype(np.int64),21)+pc),
 ('ADRP',(w&0x9f000000)==0x90000000,signed((((w>>5)&0x7ffff)*4+((w>>29)&3)).astype(np.int64),21)*4096+(pc&~4095)),
 ('LDR-literal',(w&0x3b000000)==0x18000000,signed(((w>>5)&0x7ffff).astype(np.int64),19)*4+pc)]
 result=[]
 for kind,mask,dest in specs:
  indices=np.flatnonzero(mask&(dest>=target[0])&(dest<target[1])&((pc<target[0])|(pc>=target[1])))
  result.extend({'kind':kind,'source':hex(int(pc[i])),'target':hex(int(dest[i])),'word':hex(int(w[i]))} for i in indices)
 return sorted(result,key=lambda r:int(r['source'],16))
execs=[]
for s in e.iter_sections():
 if s['sh_flags']&4 and s['sh_size']:execs.append((s.name,s['sh_addr'],s.data()))
execs += [('legacy-custom-prefix',0x3e90000,b[0x3e90000:old[0]]),('worker250-code',old[0],b[old[0]:worker_code_end]),('stubs250',old[1],b[old[1]:0x3e95a5c])]
scans={}
for tag,ran in [('new_worker',new),('old_worker',old)]:
 rows=[]
 for name,a,data in execs:
  for r in references(data,a,ran):r['source_region']=name;rows.append(r)
 scans[tag]=rows
all_rx={}
for tag,ran in [('new_worker',new),('old_worker',old)]:
 rows=[]
 for s in e.iter_segments():
  if s['p_type']=='PT_LOAD' and s['p_flags']&1:rows+=references(s.data(),s['p_vaddr'],ran)
 all_rx[tag]=rows
rel=[];sym=[]
for s in e.iter_sections():
 if s['sh_type'] in ('SHT_RELA','SHT_REL'):
  for r in s.iter_relocations():
   for kind,value in [('location',r['r_offset']),('addend',r.entry.get('r_addend',-1))]:
    if new[0]<=value<new[1] or old[0]<=value<old[1]:rel.append({'section':s.name,'kind':kind,'value':hex(value),'relocation_location':hex(r['r_offset'])})
 if s['sh_type'] in ('SHT_DYNSYM','SHT_SYMTAB'):
  for x in s.iter_symbols():
   if new[0]<=x['st_value']<new[1] or old[0]<=x['st_value']<old[1]:sym.append({'name':x.name,'value':hex(x['st_value']),'size':x['st_size']})
pointer_hits={}
for tag,ran in [('new_worker',new),('old_worker',old)]:
 rows=[]
 for sz,dt in [(8,'<u8'),(4,'<u4')]:
  # Every byte alignment is scanned; matches are candidates, not proof of a pointer.
  for residue in range(sz):
   data=memoryview(b)[residue:];data=data[:len(data)//sz*sz];v=np.frombuffer(data,dt)
   ids=np.flatnonzero((v>=ran[0])&(v<ran[1]))
   rows.extend({'size':sz,'file_offset':hex(int(i)*sz+residue),'value':hex(int(v[i]))} for i in ids)
 pointer_hits[tag]=rows
new_zero=b[new[0]:new[1]]==bytes(new[1]-new[0])
aligned_pointers={k:[x for x in rows if int(x['file_offset'],16)%x['size']==0] for k,rows in pointer_hits.items()}
report={'ok':new_zero and not scans['new_worker'] and not aligned_pointers['new_worker'] and not rel,'AP_sha256':hashlib.sha256(b).hexdigest(),'requested_range':[hex(x) for x in new],'bytes':new[1]-new[0],'all_zero':new_zero,'zero_sha256':hashlib.sha256(b[new[0]:new[1]]).hexdigest(),'containing_zero_run':['0x3e95a5c','0x3ea2a7c'],'mapped_executable':any(s['p_type']=='PT_LOAD' and s['p_flags']&1 and s['p_vaddr']<=new[0] and new[1]<=s['p_vaddr']+s['p_filesz'] for s in e.iter_segments()),'code_region_references':scans,'raw_executable_segment_word_candidates':all_rx,'relocations_touching_either_worker':rel,'symbols_touching_either_worker':sym,'absolute_word_candidates_all_alignments':pointer_hits,'aligned_absolute_word_candidates':aligned_pointers,'worker_ELF_byte_binding':{'elf_sha256':hashlib.sha256(worker_elf).hexdigest(),'code_sha256':hashlib.sha256(wc.data()).hexdigest(),'mapping_symbols':[[hex(a),kind] for a,kind in worker_maps],'instruction_end':hex(worker_code_end)},'candidate_interpretation':'All non-instruction PC-relative candidates originate in data; the six old-worker branch-looking words are ASCII path/name strings after the ELF $d boundary. All absolute-word candidates are unaligned byte overlaps, not aligned address table entries. One 8-byte overlap crosses consecutive scalar-table records near 0x37145fe; two 4-byte overlaps near 0x504a2c3/0x504a2d3 cross scalar table fields.','camera_io':False,'limitations':['Static scans include all direct PC-relative branch families, ADR/ADRP, literal loads, ELF relocations and absolute 4/8-byte patterns. Arbitrarily constructed pointers, opaque index arithmetic or references from a separately loaded module cannot be ruled out by these scans alone.','Raw executable segment includes .rodata; decoded-looking words and absolute integer matches outside known executable code are candidates and require interpretation.']}
space_report=report

from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_CODE
from unicorn.arm64_const import *
rows=[]
for slide in [0,0x40000000]:
 for label,entry,plt,raw,args,expect in [
  ('open_read',0x367f67c,0x165e4d0,0,[0x10000000,1,0x10001000],0),
  ('open_create_truncate',0x367f67c,0x165e4d0,0,[0x10000000,14,0x10001000],0),
  ('open_create_append',0x367f67c,0x165e4d0,0,[0x10000000,22,0x10001000],0),
  ('open_error_81',0x367f67c,0x165e4d0,0x80000081,[0x10000000,14,0x10001000],6),
  ('write_full',0x367f6ec,0x165dc00,256,[0x1122334455667788,0x10000000,256],0),
  ('write_short',0x367f6ec,0x165dc00,128,[0x1122334455667788,0x10000000,256],1),
  ('write_zero',0x367f6ec,0x165dc00,0,[0x1122334455667788,0x10000000,256],1),
  ('write_error_82',0x367f6ec,0x165dc00,0x80000082,[0x1122334455667788,0x10000000,256],5),
  ('close_full',0x367f69c,0x165fb00,0,[0x1122334455667788],0),
  ('close_error_51',0x367f69c,0x165fb00,0x80000051,[0x1122334455667788],4)]:
  u=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
  for a in [0x367f000,plt&~4095]:u.mem_map(a+slide,4096);u.mem_write(a+slide,b[a:a+4096])
  u.mem_map(0x10000000,0x20000);u.mem_map(0x30000000,4096);u.mem_write(0x10000000,b'A:/A7CRSYN.LOG\0'+bytes(256))
  sp=0x1001fff0;u.reg_write(UC_ARM64_REG_SP,sp);u.reg_write(UC_ARM64_REG_X30,0x30000000)
  preserved={globals()['UC_ARM64_REG_X'+str(k)]:0x71f0000000000000+k for k in range(19,30)}
  for reg,v in preserved.items():u.reg_write(reg,v)
  for k,v in enumerate(args):u.reg_write(globals()['UC_ARM64_REG_X'+str(k)],v)
  calls=[]
  def hook(uc,a,size,data):
   regs=[uc.reg_read(globals()['UC_ARM64_REG_X'+str(k)]) for k in range(3)];calls.append(regs)
   if label.startswith('open') and raw==0:uc.mem_write(regs[1],(0x1122334455667788).to_bytes(8,'little'))
   uc.reg_write(UC_ARM64_REG_X0,raw);uc.reg_write(UC_ARM64_REG_PC,uc.reg_read(UC_ARM64_REG_X30))
  u.hook_add(UC_HOOK_CODE,hook,begin=plt+slide,end=plt+slide);u.emu_start(entry+slide,0x30000000,count=100)
  assert u.reg_read(UC_ARM64_REG_PC)==0x30000000 and u.reg_read(UC_ARM64_REG_SP)==sp and len(calls)==1
  result=u.reg_read(UC_ARM64_REG_W0);assert result==expect and all(u.reg_read(reg)==v for reg,v in preserved.items())
  expected=[args[0],args[2],args[1]] if label.startswith('open') else args
  assert calls[0][:len(expected)]==expected
  rows.append({'case':label,'ASLR_slide':hex(slide),'underlying_result_u32':raw,'wrapper_result':result,'arguments_reordered_as_expected':True,'callee_saved_and_stack_preserved':True})
wrapper_report={'ok':True,'scope':'Actual published AP wrapper instructions, with only the imported Fsys calls modeled; no SD/card access','AP_sha256':hashlib.sha256(b).hexdigest(),'case_count':len(rows),'cases':rows,'camera_io':False}

fs=regular_read(options.fsys_lib,687960)
assert hashlib.sha256(fs).hexdigest()=='33451a884b65f946ac8aca44b620cd3cec677d05752c52f2ff0e212a01824bfa'
fe=ELFFile(io.BytesIO(fs));functions={s.name:{'address':hex(s['st_value']),'bytes':s['st_size']} for s in fe.get_section_by_name('.dynsym').iter_symbols() if s.name in ['Fsys_Open','Fsys_Close','Fsys_Write','Fsys_Flush','Fsys_WriteAndFlush']}
assert functions['Fsys_Flush']['address']=='0x33494'
assert b'Create|Truncate' in fs and b'Create|Append' in fs
provider_report={'sha256':hashlib.sha256(fs).hexdigest(),'bytes':len(fs),'functions':functions,'open_flags':{'1':'read','14':'write plus Create|Truncate','22':'write plus Create|Append'},'flag_branch_evidence':['0x2cccc: flags & 0x1c','0x2ccd0: 0x0c -> 0x2cf8c (Create|Truncate)','0x2cd6c: 0x14 -> 0x2d034 (Create|Append)'],'flush_evidence':'Fsys_Flush(handle) is exported; non-NTFS path 0x33600 calls PrFILE_fsync and 0x33610 calls PrFILE_buffering(2). The published AP close wrapper does not separately call Fsys_Flush. This does not prove physical SD power-loss durability.'}
combined={'ok':space_report['ok'] and wrapper_report['ok'],'scope':'Pinned 2.50 bytes only; candidate new-code layout precondition and actual Sony wrapper execution with imported calls modeled. No camera, SD, mount, signing, or network operations.','space':space_report,'sony_sd_wrapper_execution':wrapper_report,'fsys_provider':provider_report,'camera_io':False,'hardware_acceptance':'not performed'}
with options.output.open('x',encoding='utf-8') as f:f.write(json.dumps(combined,indent=2)+'\n')
print(json.dumps({'ok':combined['ok'],'wrapper_cases':len(rows),'range':space_report['requested_range'],'camera_io':False}))
