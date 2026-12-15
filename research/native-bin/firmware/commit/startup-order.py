"""Independent inspection of USER_TSK_INIT2 registration and explicit activation control."""
import sys,struct,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
sys.path[:0]=[str(ROOT/'tests'),str(ROOT)]
if not __debug__:
    raise ValueError('Assertions are required for the offline control')
from test_native_cp_kernel import machine
from tools.native_recipe.cp_pack import CP_BASE, CP_SHA256
from unicorn import UC_HOOK_CODE
import argparse
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--cp',type=Path,required=True,help='Pinned 2.53 CP input file')
cp=parser.parse_args().cp.read_bytes()
assert hashlib.sha256(cp).hexdigest()==CP_SHA256
k=machine(cp)
k.enable_task_context()
u,a=k.u,k.a
def words(addr,n):return struct.unpack('<%dI'%n,u.mem_read(addr,n*4))
for i in range(4):
 record=words(0xEB0F00+(267+i)*40,10)
 assert record==(2,0,0x634998,0,0x2000,0x2d2d000+i*0x2000,0,0,i+1,1<<i)
assert words(0xEB44E8,1)==(14,)
assert words(0xEB44D4,5)==(0,0,0x153615,0xfffffffc,1)
assert u.mem_read(words(0xEB4520,1)[0],15)==b'USER_TSK_INIT2\x00'
assert words(0xC2F174,1)==(0x5EF040,)
# Invoke only this table item via the original dispatcher. Set the simulation
# mode input, never a branch or dispatch result. Stop before USER_TSK_INIT2.
def dispatch(mode):
 k.put(0x1A9D2EC,mode)
 u.reg_write(a.UC_ARM_REG_R0,0xEB44D4)
 u.reg_write(a.UC_ARM_REG_R1,0xEB4520)
 u.reg_write(a.UC_ARM_REG_R2,1)
 u.reg_write(a.UC_ARM_REG_R3,0x634A50)
 u.reg_write(a.UC_ARM_REG_SP,k.stack)
 k.put(k.stack,0x634A44)
 k.put(k.stack+4,0x58)
 u.reg_write(a.UC_ARM_REG_LR,k.return_pc|1)
 def stop(cpu,pc,size,_):
  if pc in (k.return_pc,0x153614,0x605e54):cpu.emu_stop()
 h=u.hook_add(UC_HOOK_CODE,stop)
 u.ctl_flush_tb()
 try:u.emu_start(0x634A5C,0,count=100000)
 finally:u.hook_del(h)
 return u.reg_read(a.UC_ARM_REG_PC)

# CPU identity records are authored fixture inputs. The upstream kernel
# CPU-query service runs and dispatch decides whether this entry matches.
matches=[]
for core in (4,3,2,1):
 k.put(k.base+0x4c,core)
 for mode in (0,1,2):
  at=dispatch(mode)
  assert at==(0x153614 if core==1 and mode==2 else k.return_pc)
  if at==0x153614:matches.append([core,mode])
assert matches==[[1,2]]
# A separate, fresh non-booted kernel. Only the activation site and kernel
# task activation will execute. The new task itself is never run.
k=machine(cp)
k.enable_task_context()
u,a=k.u,k.a
desc=0xeb26c0
assert words(desc,10)==(0,0,0x4b6e11,6,0x2000,0x2c46000,0,0,3,4)
task=k.base+0x10000+(0x99-1)*88
core=k.read32(0x1b2f308+8)
head=core+0x60+6*8
assert not k.read32(head) and not k.read32(head+4)
k.put(k.base+0x4c,1)
k.put(core+0x4c,3)
k.put(0x1b2f930+(0x99-1)*4,task)
k.put(task+8,desc)
k.put(task+0x14,core)
k.put(head,head)
k.put(head+4,head)
k.call(0x5e8bc0,task,thumb=False)
assert u.mem_read(task+12,4)==bytes((0,6,6,0))
visits=[]
def action(cpu,pc,size,_):
 if pc in (0x153840,0xB22C28,0xC2F16C,0x5EF040,0x5E8BEC,0x4B6E10):
  visits.append(pc)
u.hook_add(UC_HOOK_CODE,action)
def activate():
 u.reg_write(a.UC_ARM_REG_SP,k.stack)
 u.reg_write(a.UC_ARM_REG_LR,k.return_pc|1)
 u.ctl_flush_tb()
 u.emu_start(0x153841,0x153844,count=1000000)
 assert u.reg_read(a.UC_ARM_REG_PC)==0x153844 and u.reg_read(a.UC_ARM_REG_SP)==k.stack
 return [u.reg_read(a.UC_ARM_REG_R0),u.mem_read(task+12,1)[0],u.mem_read(task+15,1)[0]&1]
observed=[]
for i in range(3):
 visits.clear()
 observed.append(activate())
 assert visits==[0x153840,0xb22c28,0xc2f16c,0x5ef040]+([0x5e8bec] if i==0 else [])
 assert k.read32(head)==k.read32(head+4)==task
assert observed==[[0,1,0],[0,1,1],[0xffffffd5,1,1]]

print(json.dumps(dict(cp_sha256=CP_SHA256,dispatcher_cpu_mode_slices=12,
 matched_core_mode=matches,forced_activation_result_ready_pending=observed,
 first_activation_call_chain=['153840','B22C28','C2F16C','5EF040','5E8BEC'],
 task_id='0x99',task_body_executed=False,whole_boot=False,hardware_io=False)))
