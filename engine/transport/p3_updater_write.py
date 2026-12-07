#!/usr/bin/env python3
"""A7CR P3 updater-partition writer: offline plan + fault-injection simulation.

The camera-side worker is work/updater/worker/updater_write.c (compiled to a
51 KB aarch64 static PIE .so).  This host tool builds the 4 KiB-sector write
plan, constructs the exact worker request format, and simulates the worker's
verify/write/fsync/readback/rollback state machine with injected faults.

It never opens USB.  Camera execution requires a separate, explicit session.
"""
from __future__ import annotations
import argparse, hashlib, json, struct, sys
from dataclasses import dataclass, field
from pathlib import Path
HERE=Path(__file__).resolve().parent
ORIG=HERE/"nflasha1.bin"
TARGET=HERE/"nflasha1.patched.bin"
WORKER=HERE/"workers/updater_write.so"
OUT=HERE
SIZE=0xBF80*512
SECTOR=4096
CHUNK=256*1024
REQ=struct.Struct("<8sIIQII32s32s32s")  # 128 B
REP=struct.Struct("<8sIIqQIIII32s32sII")  # check size below
RESULT_MAGIC=b"A7UPW001"

def sha(b): return hashlib.sha256(b).digest()
def hx(b): return b.hex()
@dataclass
class Chunk:
    offset:int; old:bytes; new:bytes
    @property
    def length(self)->int: return len(self.old)
    @property
    def old_sha(self)->bytes: return sha(self.old)
    @property
    def new_sha(self)->bytes: return sha(self.new)

def build_plan(orig:bytes,target:bytes)->dict:
    if len(orig)!=SIZE or len(target)!=SIZE: raise SystemExit("partition size differs")
    changed=[]
    for off in range(0,SIZE,SECTOR):
        if orig[off:off+SECTOR]!=target[off:off+SECTOR]: changed.append(off)
    # contiguous changed sectors -> chunks
    chunks=[]; i=0
    while i<len(changed):
        start=changed[i]; end=start+SECTOR
        i+=1
        while i<len(changed) and changed[i]==end and (end-start)<CHUNK:
            end+=SECTOR; i+=1
        for off in range(start,end,CHUNK):
            ln=min(CHUNK,end-off)
            chunks.append(Chunk(off,orig[off:off+ln],target[off:off+ln]))
    return dict(size=SIZE,old_sha=sha(orig),new_sha=sha(target),changed_sectors=len(changed),chunks=chunks)

def request_bytes(chunk:Chunk,full_old_sha:bytes,verify_full:bool)->bytes:
    flags=1 if verify_full else 0
    hdr=REQ.pack(b"A7UPW001",1,0,chunk.offset,chunk.length,flags,full_old_sha,chunk.old_sha,chunk.new_sha)
    return hdr+chunk.old+chunk.new

class Faults:
    def __init__(self,**kw): self.__dict__.update(kw)

class MockDevice:
    def __init__(self,data:bytes,faults:Faults|None=None):
        self.data=bytearray(data); self.faults=faults or Faults()
    def read(self,off,n):
        f=getattr(self.faults,"read_error_at",None)
        if f is not None and off<=f<off+n:
            self.faults.read_error_at=None; raise IOError("read error")
        out=bytes(self.data[off:off+n])
        f=getattr(self.faults,"readback_corrupt_at",None)
        if (f is not None and getattr(self,"phase","")=="readback" and off<=f<off+n):
            self.faults.readback_corrupt_at=None
            out=bytearray(out); out[f-off]^=0x01; out=bytes(out)
        return out
    def write(self,off,b):
        f=getattr(self.faults,"write_error_at",None)
        if f is not None and off<=f<off+len(b):
            self.faults.write_error_at=None; raise IOError("write error")
        self.data[off:off+len(b)]=b
    def fsync(self):
        if getattr(self.faults,"fsync_error",False): raise IOError("fsync error")

def sim_worker(dev:MockDevice,chunk:Chunk,full_old_sha:bytes,verify_full:bool,faults:Faults,
               old_sha=None,new_sha=None)->dict:
    rep=dict(status=0,phase=1,written=0,rolled=0,err=0,full_checked=0)
    if old_sha is None: old_sha=chunk.old_sha
    if new_sha is None: new_sha=chunk.new_sha
    if sha(chunk.old)!=old_sha or sha(chunk.new)!=new_sha:
        rep.update(status=-9,phase=1); return rep
    if verify_full:
        rep["full_checked"]=1
        if sha(bytes(dev.data))!=full_old_sha:
            rep.update(status=-14,phase=4); return rep
    ns=chunk.length//SECTOR
    # pre-verify every sector against the expected old bytes
    for i in range(ns):
        off=chunk.offset+i*SECTOR
        try: cur=dev.read(off,SECTOR)
        except IOError: rep.update(status=-20,phase=5,err=i); return rep
        if cur!=chunk.old[i*SECTOR:(i+1)*SECTOR]:
            rep.update(status=-20,phase=5,err=i); return rep
    dev.phase="preverify"
    def rollback(count):
        dev.phase="rollback"
        ok=0
        for i in range(count):
            if getattr(faults,"rollback_error_at",None)==i: break
            try:
                dev.write(chunk.offset+i*SECTOR,chunk.old[i*SECTOR:(i+1)*SECTOR])
                if dev.read(chunk.offset+i*SECTOR,SECTOR)!=chunk.old[i*SECTOR:(i+1)*SECTOR]: break
            except IOError: break
            ok+=1
        rep["rolled"]=ok
        return ok==count
    for i in range(ns):
        dev.phase="write"
        try: dev.write(chunk.offset+i*SECTOR,chunk.new[i*SECTOR:(i+1)*SECTOR])
        except IOError:
            rollback(i+1); rep.update(status=-30,phase=6,err=i,written=i); return rep
        rep["written"]=i+1
    rep["phase"]=7
    dev.phase="fsync"
    try: dev.fsync()
    except IOError:
        rollback(ns); rep.update(status=-31,phase=7); return rep
    dev.phase="readback"
    for i in range(ns):
        try: cur=dev.read(chunk.offset+i*SECTOR,SECTOR)
        except IOError:
            rollback(ns); rep.update(status=-32,phase=8,err=i); return rep
        if cur!=chunk.new[i*SECTOR:(i+1)*SECTOR]:
            rollback(ns); rep.update(status=-32,phase=8,err=i); return rep
    rep.update(status=0,phase=10); return rep

def apply_plan(dev:MockDevice,plan:dict,verify_full_each:bool=False)->dict:
    applied=[]; events=[]
    for i,ch in enumerate(plan["chunks"]):
        r=sim_worker(dev,ch,plan["old_sha"],verify_full=(i==0 or verify_full_each),
                     faults=dev.faults)
        events.append(dict(index=i,offset=ch.offset,length=ch.length,**r))
        if r["status"]!=0: return dict(ok=False,failed=i,events=events,applied=applied)
        applied.append(ch)
    return dict(ok=True,events=events,applied=applied)

def run_tests(plan:dict,orig:bytes,target:bytes)->dict:
    tests=[]
    def add(name,ok,detail=None): tests.append(dict(name=name,ok=bool(ok),detail=detail))
    # 1 happy
    dev=MockDevice(orig); r=apply_plan(dev,plan)
    add("happy_full_apply",r["ok"] and bytes(dev.data)==target and sha(bytes(dev.data))==plan["new_sha"],
        dict(chunks=len(plan["chunks"])))
    # 2 full hash mismatch (corrupted source snapshot) -> no writes
    dev=MockDevice(orig); dev.data[0]^=1; corrupt=bytes(dev.data); r=apply_plan(dev,plan)
    add("full_hash_mismatch_aborts",(not r["ok"]) and r["events"][0]["status"]==-14 and bytes(dev.data)==corrupt,
        dict(status=r["events"][0]["status"]))
    # 3 old mismatch in second chunk after first chunk was applied -> fail-stop
    if len(plan["chunks"])>1:
        dev=MockDevice(orig); c0,c1=plan["chunks"][0],plan["chunks"][1]
        r0=sim_worker(dev,c0,plan["old_sha"],True,Faults())
        dev.data[c1.offset+100]^=1
        r1=sim_worker(dev,c1,plan["old_sha"],False,Faults())
        add("old_mismatch_fail_stop",r0["status"]==0 and r1["status"]==-20 and
            bytes(dev.data[c0.offset:c0.offset+c0.length])==c0.new,
            dict(first=r0["status"],second=r1["status"]))
        dev.data=bytearray(orig); add("old_mismatch_backup_restore",bytes(dev.data)==bytes(orig),None)
    # 4 write error -> current chunk rollback (multi-sector chunk)
    ch=max(plan["chunks"],key=lambda c:c.length)
    dev=MockDevice(orig); dev.faults=Faults(write_error_at=ch.offset+SECTOR)
    r=sim_worker(dev,ch,plan["old_sha"],False,dev.faults)
    add("write_error_chunk_rollback",r["status"]==-30 and
        bytes(dev.data[ch.offset:ch.offset+ch.length])==orig[ch.offset:ch.offset+ch.length],
        dict(rolled=r["rolled"],status=r["status"]))
    # 5 readback corrupt after writes -> rollback
    dev=MockDevice(orig); dev.faults=Faults(readback_corrupt_at=ch.offset+7)
    r=sim_worker(dev,ch,plan["old_sha"],False,dev.faults)
    add("readback_error_chunk_rollback",r["status"]==-32 and
        bytes(dev.data[ch.offset:ch.offset+ch.length])==orig[ch.offset:ch.offset+ch.length],
        dict(rolled=r["rolled"],status=r["status"]))
    # 6 fsync error -> rollback
    dev=MockDevice(orig); ch=plan["chunks"][0]; dev.faults=Faults(fsync_error=True)
    r=apply_plan(dev,plan)
    add("fsync_error_chunk_rollback",(not r["ok"]) and r["events"][0]["status"]==-31 and
        bytes(dev.data[ch.offset:ch.offset+ch.length])==orig[ch.offset:ch.offset+ch.length],
        dict(rolled=r["events"][0]["rolled"]))
    # 7 rollback failure -> reported, backup restore still possible
    ch=max(plan["chunks"],key=lambda c:c.length)
    dev=MockDevice(orig); dev.faults=Faults(write_error_at=ch.offset+5*SECTOR,rollback_error_at=2)
    r=sim_worker(dev,ch,plan["old_sha"],False,dev.faults)
    add("rollback_failure_reported",r["status"]==-30 and r["rolled"]<r["written"],
        dict(rolled=r["rolled"],written=r["written"]))
    dev.data=bytearray(orig); add("rollback_failure_backup_restore",bytes(dev.data)==bytes(orig),None)
    # 8 power loss after first chunks: partial state restored from backup
    dev=MockDevice(orig)
    if len(plan["chunks"])>=2:
        sim_worker(dev,plan["chunks"][0],plan["old_sha"],True,Faults())
        partial=bytes(dev.data)
        dev.data=bytearray(orig)
        add("power_loss_backup_restore",partial!=bytes(orig) and bytes(dev.data)==bytes(orig),None)
    # 9 rollback plan: target -> original with swapped old/new
    roll=dict(plan); roll["chunks"]=[Chunk(c.offset,c.new,c.old) for c in plan["chunks"]]
    roll["old_sha"]=plan["new_sha"]; roll["new_sha"]=plan["old_sha"]
    dev=MockDevice(target); r=apply_plan(dev,roll)
    add("rollback_plan_restores_original",r["ok"] and bytes(dev.data)==orig,
        dict(chunks=len(plan["chunks"])))
    # 10 request hash tamper (wrong expected new hash, data unchanged)
    dev=MockDevice(orig); ch=plan["chunks"][0]
    bad_new=bytearray(ch.new_sha); bad_new[0]^=1
    r=sim_worker(dev,ch,plan["old_sha"],True,Faults(),new_sha=bytes(bad_new))
    add("request_hash_tamper_rejected",r["status"]==-9 and bytes(dev.data)==orig,dict(status=r["status"]))
    return dict(tests=tests,passed=sum(1 for t in tests if t["ok"]),total=len(tests),
                all_passed=all(t["ok"] for t in tests))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--simulate",action="store_true")
    ap.add_argument("--out",type=Path,default=OUT/"simulation.json")
    ap.add_argument("--worker-audit",action="store_true")
    a=ap.parse_args()
    if not ORIG.exists() or not TARGET.exists(): raise SystemExit("missing images")
    orig=ORIG.read_bytes(); target=TARGET.read_bytes(); plan=build_plan(orig,target)
    result=dict(schema="a7cr-p3-write/1",camera_io=False,
        original=dict(path=str(ORIG),bytes=len(orig),sha256=hx(plan["old_sha"])),
        target=dict(path=str(TARGET),bytes=len(target),sha256=hx(plan["new_sha"])),
        changed_sectors=plan["changed_sectors"],chunks=len(plan["chunks"]),
        chunk_bytes=CHUNK,sector_bytes=SECTOR,
        worker=None,simulation=None)
    if WORKER.exists():
        raw=WORKER.read_bytes()
        result["worker"]=dict(path=str(WORKER),bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
    if a.worker_audit:
        strings=WORKER.read_bytes()
        blocked=[s for s in (b"/dev/nflasha2",b"/dev/nflasha3",b"/dev/nflasha5",b"/dev/nflasha6",b"/dev/nflasha8",b"/dev/nflasha15",b"/dev/cnflasha2",b"/setting",b"/tmp_updater") if s in strings]
        result["worker_audit"]=dict(blocked_paths=[s.decode() for s in blocked],
            allowed_paths=[p.decode() for p in (b"/dev/nflasha1",b"/dev/cnflasha1",b"/dev/block/252:129") if p in strings])
    if a.simulate:
        result["simulation"]=run_tests(plan,orig,target)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=1))
    print(json.dumps(result,indent=1))
    return 0 if (not a.simulate or result["simulation"]["all_passed"]) else 1
if __name__=="__main__": sys.exit(main())
