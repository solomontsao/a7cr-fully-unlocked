#!/usr/bin/env python3
"""P3 camera-side host driver for the updater-partition chunk writer.

Modes:
  --validate (default) : offline plan + MockCam + fault cases; no USB.
  --preflight         : real service session, read-only checks only (no worker write).
  --apply             : real write path; requires the explicit authorization token.

The real paths are included for review but are NEVER executed by --validate.
"""
from __future__ import annotations
import argparse, hashlib, json, struct, sys, time
from dataclasses import dataclass
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import p3_updater_write as P
REQ_PATH="/tmp/jiritsu/a7cr.updater.write.request"
RES_PATH="/tmp/jiritsu/a7cr.updater.write.result"
LIBJIT="/tmp/jiritsu/libJit.so"
WORKER=P.WORKER
SUBCHUNK=64*1024
AUTH_TOKEN="I_UNDERSTAND_NFLASHA1_WRITE"
REP=P.REP

def sha(b): return hashlib.sha256(b).digest()
def hx(b): return b.hex()

def subchunks(plan:dict, size:int=SUBCHUNK)->list[P.Chunk]:
    out=[]
    for c in plan["chunks"]:
        for off in range(0,c.length,size):
            n=min(size,c.length-off)
            out.append(P.Chunk(c.offset+off,c.old[off:off+n],c.new[off:off+n]))
    return out

def make_request(ch: P.Chunk, plan:dict, first:bool)->bytes:
    return P.request_bytes(ch,plan["old_sha"],first)

def mock_apply(dev:P.MockDevice,ch:P.Chunk,plan:dict,flags:int,faults:P.Faults):
    verify_full=bool(flags&1)
    full_sha=sha(bytes(dev.data)) if verify_full else b"\0"*32
    r=P.sim_worker(dev,ch,plan["old_sha"],verify_full,faults)
    sectors=ch.length//P.SECTOR
    raw=REP.pack(b"A7UPW001",1,r["phase"],r["status"],ch.offset,ch.length,
                 r["written"],r["rolled"],r["err"],full_sha,sha(ch.new),
                 1 if verify_full else 0,sectors)
    return raw

class MockCam:
    """Emulates the service file API; executes the same Python worker model."""
    def __init__(self,device:bytes,plan:dict,faults:P.Faults|None=None):
        self.device=bytearray(device); self.plan=plan; self.faults=faults or P.Faults()
        self.files={}; self.writes=[]; self.worker_runs=0
    def mount(self,sub): return 0
    def write(self,path,data):
        self.writes.append((path,len(data)))
        if path==LIBJIT:
            req=self.files.get(REQ_PATH)
            if req is None: raise RuntimeError("worker without request")
            magic,ver,mode,off,ln,flags,full,oldh,newh=struct.unpack("<8sIIQII32s32s32s",req[:128])
            old=req[128:128+ln]; new=req[128+ln:128+2*ln]
            dev=P.MockDevice(bytes(self.device),self.faults)
            raw=mock_apply(dev,P.Chunk(off,old,new),self.plan,flags,self.faults)
            self.device=dev.data
            self.files[RES_PATH]=raw
            self.worker_runs+=1
            self.files.pop(LIBJIT,None)
        else:
            self.files[path]=data
        return 0
    def select(self,path): return 0 if path in self.files else 0x10000006
    def read(self,path,optional=False):
        if path not in self.files:
            if optional: return None
            raise RuntimeError("missing "+path)
        return self.files[path]
    def delete(self,path): self.files.pop(path,None)
    def device_sha(self): return hashlib.sha256(bytes(self.device)).hexdigest()

def parse_result(raw:bytes)->dict:
    if len(raw)<REP.size: raise RuntimeError("short result %d"%len(raw))
    magic,ver,phase,status,offset,length,written,rolled,err,full,chunk,full_checked,sectors=REP.unpack(raw[:REP.size])
    return dict(magic=magic,version=ver,phase=phase,status=status,offset=offset,length=length,
                written=written,rolled=rolled,err=err,full_sha=full.hex(),chunk_sha=chunk.hex(),
                full_checked=full_checked,sectors=sectors)

def run_plan(cam,plan:dict,worker:bytes,stop_on_fail=True)->dict:
    subs=subchunks(plan); applied=0; events=[]
    for i,ch in enumerate(subs):
        req=make_request(ch,plan,i==0)
        cam.delete(REQ_PATH); cam.delete(RES_PATH)
        cam.write(REQ_PATH,req)
        cam.write(LIBJIT,worker)
        raw=None; deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if cam.select(RES_PATH)==0:
                raw=cam.read(RES_PATH); break
            time.sleep(0.01)
        if raw is None: raise RuntimeError("result timeout at subchunk %d"%i)
        r=parse_result(raw)
        events.append(dict(index=i,offset=ch.offset,length=ch.length,status=r["status"],
                           phase=r["phase"],written=r["written"],rolled=r["rolled"]))
        if r["status"]!=0:
            return dict(ok=False,failed=i,applied=applied,events=events,last=r)
        if r["offset"]!=ch.offset or r["length"]!=ch.length or r["written"]!=ch.length//P.SECTOR:
            return dict(ok=False,failed=i,applied=applied,events=events,last=r,error="result geometry")
        applied+=1
        cam.delete(REQ_PATH); cam.delete(RES_PATH)
    return dict(ok=True,failed=None,applied=applied,events=events,last=None)

def validate(plan:dict)->dict:
    worker=WORKER.read_bytes(); subs=subchunks(plan)
    sizes=[len(make_request(c,plan,i==0)) for i,c in enumerate(subs)]
    first_flag=bool(struct.unpack("<I",make_request(subs[0],plan,True)[28:32])[0]&1)
    later_flags=[struct.unpack("<I",make_request(c,plan,False)[28:32])[0]&1 for c in subs[1:3]]
    results={}
    # happy
    cam=MockCam(P.ORIG.read_bytes(),plan); r=run_plan(cam,plan,worker)
    results["happy"]=dict(ok=r["ok"],applied=r["applied"],subchunks=len(subs),
                          final_sha=cam.device_sha(),want=hx(plan["new_sha"]),
                          final_ok=cam.device_sha()==hx(plan["new_sha"]))
    # write failure at subchunk 10 -> stop, later subchunks untouched
    cam=MockCam(P.ORIG.read_bytes(),plan,P.Faults(write_error_at=subs[10].offset+7))
    r=run_plan(cam,plan,worker)
    results["write_failure_stop"]=dict(ok=not r["ok"] and r["failed"]==10 and r["applied"]==10,
        failed=r["failed"],applied=r["applied"],worker_runs=cam.worker_runs,
        device_sha=cam.device_sha())
    # full hash mismatch -> no write
    bad=bytearray(P.ORIG.read_bytes()); bad[0]^=1
    cam=MockCam(bytes(bad),plan); r=run_plan(cam,plan,worker)
    results["full_hash_mismatch"]=dict(ok=not r["ok"] and r["failed"]==0 and
        cam.device_sha()==hashlib.sha256(bytes(bad)).hexdigest(),
        failed=r["failed"],status=None if r["last"] is None else r["last"]["status"],
        device_sha=cam.device_sha())
    # request sizes/flag
    limits=dict(max_request=max(sizes),subchunk=SUBCHUNK,first_full_flag=first_flag,
                later_full_flags=later_flags,all_aligned=all(c.offset%P.SECTOR==0 and c.length%P.SECTOR==0 for c in subs))
    checks=dict(worker_size=len(worker),worker_sha=hashlib.sha256(worker).hexdigest(),
                subchunks=len(subs),request_sizes_ok=max(sizes)<=2*SUBCHUNK+128,
                first_only_full=first_flag and not any(later_flags),limits=limits)
    return dict(results=results,checks=checks,
                all_passed=all([results["happy"]["ok"],results["happy"]["final_ok"],
                                results["write_failure_stop"]["ok"],
                                results["full_hash_mismatch"]["ok"],
                                checks["request_sizes_ok"],checks["first_only_full"],
                                limits["all_aligned"]]))

def real_cam():
    if __import__("os").geteuid()!=0: raise RuntimeError("real camera driver requires root")
    from camera_updater_dump import Cam
    return Cam(lambda *a,**k: None,mac_capture=True)

def preflight():
    with real_cam() as cam:
        w=cam.mount(0)
        if w!=0: raise RuntimeError("Jiritsu mount failed "+str(w))
        try:
            pre=cam.read("/tmp/jiritsu/../../etc/ld.so.preload",optional=True)
            if pre is not None: raise RuntimeError("ld.so.preload present; stop")
            # read-only: no request/worker/device writes in this mode
            print(json.dumps(dict(mode="preflight",mount=w,preload_absent=True,
                                  write_attempted=False),indent=1))
        finally:
            cam.mount(1)

def apply(plan:dict,args):
    if args.authorize_write!=AUTH_TOKEN:
        raise SystemExit("refusing --apply without --authorize-write "+AUTH_TOKEN)
    worker=WORKER.read_bytes()
    with real_cam() as cam:
        w=cam.mount(0)
        if w!=0: raise RuntimeError("Jiritsu mount failed")
        try:
            pre=cam.read("/tmp/jiritsu/../../etc/ld.so.preload",optional=True)
            if pre is not None: raise RuntimeError("ld.so.preload present; stop")
            r=run_plan(cam,plan,worker)
            if not r["ok"]:
                print(json.dumps(dict(mode="apply",ok=False,result=r),indent=1)); return 1
            # final read-only full dump, compare target
            import camera_updater_dump as D
            read_worker=(HERE/"workers/updater_dump.so").read_bytes()
            h=hashlib.sha256(); off=0
            while off<P.SIZE:
                n=min(8*1024*1024,P.SIZE-off)
                info=D.trigger(cam,off,n,read_worker)
                if info["status"]!=0 or info["read_bytes"]!=n: raise RuntimeError("readback failed %r"%info)
                h.update(cam.read("/tmp/jiritsu/a7cr.updater.chunk")); cam.delete("/tmp/jiritsu/a7cr.updater.chunk")
                off+=n
            ok=h.hexdigest()==hx(plan["new_sha"])
            print(json.dumps(dict(mode="apply",ok=ok,subchunks=r["applied"],final_sha=h.hexdigest()),indent=1))
            return 0 if ok else 1
        finally:
            try: cam.mount(1)
            except Exception as exc: print("[apply] umount error %r"%exc,flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--validate",action="store_true")
    ap.add_argument("--preflight",action="store_true")
    ap.add_argument("--apply",action="store_true")
    ap.add_argument("--authorize-write",default=None)
    ap.add_argument("--out",type=Path,default=ROOT/"work/phaseB/sd-route/p3/camera-driver.json")
    a=ap.parse_args()
    plan=P.build_plan(P.ORIG.read_bytes(),P.TARGET.read_bytes())
    if a.apply: return apply(plan,a)
    if a.preflight: preflight(); return 0
    # default and --validate: strictly offline
    result=dict(schema="a7cr-p3-camera-driver/1",mode="validate",camera_io=False,
                plan=dict(old_sha=hx(plan["old_sha"]),new_sha=hx(plan["new_sha"]),
                          size=plan["size"],changed_sectors=plan["changed_sectors"],
                          plan_chunks=len(plan["chunks"]),subchunk=SUBCHUNK),
                worker=dict(path=str(WORKER),bytes=WORKER.stat().st_size,
                            sha256=hashlib.sha256(WORKER.read_bytes()).hexdigest()),
                validation=validate(plan))
    a.out.parent.mkdir(parents=True,exist_ok=True); a.out.write_text(json.dumps(result,indent=1))
    print(json.dumps(result,indent=1))
    return 0 if result["validation"]["all_passed"] else 1
if __name__=="__main__": sys.exit(main())
