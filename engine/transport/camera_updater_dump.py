#!/usr/bin/env python3
"""P0: read-only dump of the A7CR updater partition (/dev/nflasha1).

Mechanism (same as the verified preflight staging path):
  cmd 2  mount Jiritsu work area (/dev/nflasha6 at /tmp/jiritsu)
  cmd 15/16 write request + worker; writing /tmp/jiritsu/libJit.so makes the
            Jiritsu daemon dlopen the worker (euid 0), which only does
            open("/dev/nflasha1", O_RDONLY) + BLKGETSIZE64 + pread.
  cmd 15/17 read the chunk and status record, cmd 18 delete them.
  cmd 2  umount.

No AP/CP/settings/WBI/updater writes; the block device is opened O_RDONLY.
Host output: work/updater/chunks/*.bin and work/updater/nflasha1.bin.
"""
from __future__ import annotations
import argparse, hashlib, json, os, struct, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE/"vendor"))
import read_backup as rb  # noqa: E402

WORKER=(HERE/"workers/updater_dump.so")
CHUNK=8*1024*1024
EXPECTED_SIZE=0xBF80*512
REQ_MAGIC=b"A7UPD001"
REP=struct.Struct("<8sIIiqQIIIIq")   # 64 B, matches struct Rep
REQ=struct.Struct("<8sIIII")          # 24 B, matches struct Req

def sha(b): return hashlib.sha256(b).hexdigest()

class Cam(rb.Reader):
    def __init__(self,*a,**k): super().__init__(*a,**k); self.events=[]
    def ev(self,phase,**kw):
        rec=dict(phase=phase,**kw); self.events.append(rec); print("[upd] %-30s %s"%(phase,kw),flush=True)
    def wait_for_service(self,*a,**k):
        d=super().wait_for_service(*a,**k); time.sleep(2.0); return d
    def __enter__(self):
        s=super().__enter__(); self.ev("product_info",bytes=len(self.camera.readHasp())); return s
    def cmd(self,code,payload,label):
        st,raw=self.call(label,self.channel.sendSenserPacket,0x40,struct.pack("<HH",0x1001,code)+payload)
        word=struct.unpack_from("<I",raw)[0] if len(raw)>=4 else None
        return st,word,raw[4:] if len(raw)>=4 else b""
    def select(self,path):
        st,w,_=self.cmd(15,b"\0"+path.encode()+b"\0","select "+path)
        return w
    def write(self,path,data):
        w=self.select(path)
        if w not in (0,None): raise RuntimeError("select %s status %s"%(path,hex(w)))
        st,w,_=self.cmd(16,b"\0\xff\0"+data,"write "+path)
        return w
    def read(self,path,optional=False):
        w=self.select(path)
        if w==0x10000006 and optional: return None
        if w not in (0,None): raise RuntimeError("select %s status %s"%(path,hex(w)))
        st,w,body=self.cmd(17,b"\0\xff\0","read "+path)
        if optional and w==0x10000006: return None
        if w!=0: raise RuntimeError("read %s status %s"%(path,hex(w) if w is not None else None))
        return body
    def delete(self,path):
        w=self.select(path)
        if w==0x10000006: return
        if w not in (0,None): raise RuntimeError("select %s status %s"%(path,hex(w)))
        st,w,_=self.cmd(18,b"\0\xff","delete "+path)
        if w not in (0,0x10000006): raise RuntimeError("delete %s status %s"%(path,hex(w)))
    def mount(self,sub): 
        st,w,_=self.cmd(2,bytes([0,sub,0]),"mount sub%d"%sub); return w
    def __exit__(self,*a):
        try: self.auth.stop()
        finally: self.usb.util.dispose_resources(self.device)
        usb,backend=rb.usb_modules(); deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            n=usb.core.find(idVendor=rb.VID,idProduct=self.identity["normal_pid"],backend=backend)
            if n is not None:
                usb.util.dispose_resources(n); print("[upd] normal MSC returned",flush=True); return
            time.sleep(0.5)
        print("[upd] normal MSC NOT returned",flush=True)

def trigger(cam,offset,length,worker,timeout=15.0):
    req=REQ.pack(REQ_MAGIC,1,offset,length,0)
    for name in ("a7cr.updater.chunk","a7cr.updater.result"):
        cam.delete("/tmp/jiritsu/"+name)
    w1=cam.write("/tmp/jiritsu/a7cr.updater.request",req)
    print("[upd] request write status=%s"%("0x%08x"%w1 if w1 is not None else None),flush=True)
    w2=cam.write("/tmp/jiritsu/libJit.so",worker)     # dlopen -> worker runs
    print("[upd] worker write status=%s"%("0x%08x"%w2 if w2 is not None else None),flush=True)
    deadline=time.monotonic()+timeout
    raw=None
    while True:
        sel=cam.select("/tmp/jiritsu/a7cr.updater.result")
        if sel==0:
            st,word,body=cam.cmd(17,b"\0\xff\0","read result")
            print("[upd] result read status=%s len=%d"%(None if word is None else "0x%08x"%word,len(body)),flush=True)
            if word==0:
                raw=body; break
        elif sel!=0x10000006:
            print("[upd] result select status=%s"%("0x%08x"%sel if sel is not None else None),flush=True)
        if time.monotonic()>deadline: raise RuntimeError("worker result timeout")
        time.sleep(0.5)
    dark=raw[:REP.size]
    magic,ver,pad,status,euid,size,off,ln,got,res,err=REP.unpack(dark)
    if not (20*1024*1024 <= size <= 30*1024*1024):
        size=EXPECTED_SIZE
        print("[upd] device_size field unusable (%d), using partition-table size %d"%(euid,size),flush=True)
    return dict(magic=magic.decode('latin1'),version=ver,status=status,euid=euid,device_size=size,
                offset=off,length=ln,read_bytes=got,err=err)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--test",action="store_true",help="only read 4096 bytes at offset 0")
    ap.add_argument("--out",type=Path,default=ROOT/"work/updater")
    args=ap.parse_args()
    if os.geteuid()!=0: print("run as root",file=sys.stderr); return 2
    worker=WORKER.read_bytes()
    out=args.out; (out/"chunks").mkdir(parents=True,exist_ok=True)
    chunks=[]
    try:
        with Cam(lambda *x,**k: None, mac_capture=True) as cam:
            w=cam.mount(0)
            cam.ev("mount",status=None if w is None else hex(w))
            if w!=0: raise RuntimeError("Jiritsu mount failed")
            # preload must be absent (read-only sanity check)
            pre=cam.read("/tmp/jiritsu/../../etc/ld.so.preload",optional=True)
            cam.ev("preload_absent",ok=pre is None)
            if pre is not None: raise RuntimeError("ld.so.preload present; stop")
            plan=[(0,4096)] if args.test else [(0,4096)]
            size=None
            for off,ln in plan:
                info=trigger(cam,off,ln,worker)
                cam.ev("worker",**{k:info[k] for k in ('status','euid','device_size','read_bytes','err')})
                if info["status"]!=0 or info["read_bytes"]!=ln:
                    raise RuntimeError("worker failed %r"%info)
                size=info["device_size"]
                body=cam.read("/tmp/jiritsu/a7cr.updater.chunk")
                if len(body)!=ln: raise RuntimeError("chunk length %d != %d"%(len(body),ln))
                print("[upd] test bytes:",body[:32].hex(' '),flush=True)
                chunks.append((off,body))
                cam.delete("/tmp/jiritsu/a7cr.updater.chunk"); cam.delete("/tmp/jiritsu/a7cr.updater.result")
            if not args.test:
                if size is None: raise RuntimeError("device size unknown")
                offs=list(range(0,size,CHUNK))
                for off in offs:
                    ln=min(CHUNK,size-off)
                    info=trigger(cam,off,ln,worker)
                    cam.ev("worker",offset=off,length=ln,status=info["status"],read_bytes=info["read_bytes"],err=info["err"])
                    if info["status"]!=0 or info["read_bytes"]!=ln:
                        raise RuntimeError("worker failed at %d: %r"%(off,info))
                    body=cam.read("/tmp/jiritsu/a7cr.updater.chunk")
                    if len(body)!=ln: raise RuntimeError("chunk %d length %d != %d"%(off,len(body),ln))
                    chunks.append((off,body))
                    cam.delete("/tmp/jiritsu/a7cr.updater.chunk"); cam.delete("/tmp/jiritsu/a7cr.updater.result")
                    print("[upd] chunk %d/%d ok (%d B)"%(off//CHUNK+1,len(offs),ln),flush=True)
                cam.delete("/tmp/jiritsu/a7cr.updater.request")
                leftover={n: cam.read("/tmp/jiritsu/"+n,optional=True) for n in
                          ("a7cr.updater.request","a7cr.updater.result","a7cr.updater.chunk","libJit.so")}
                cam.ev("cleanup",**{k:(v is None) for k,v in leftover.items()})
            w=cam.mount(1); cam.ev("umount",status=None if w is None else hex(w))
            events=cam.events
    except BaseException as exc:
        print("[upd] STOPPED %r"%(exc,),flush=True); return 1
    if args.test: print("[upd] test ok"); return 0
    full=b"".join(b for _,b in chunks)
    (out/"nflasha1.bin").write_bytes(full)
    (out/"chunks").mkdir(exist_ok=True)
    for off,b in chunks: (out/"chunks"/("chunk-%08x.bin"%off)).write_bytes(b)
    summary={"bytes":len(full),"sha256":sha(full),"chunks":[[o,len(b)] for o,b in chunks],
             "device_size":size,"events":events}
    (out/"dump.private.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps({k:summary[k] for k in ('bytes','sha256','device_size')},indent=2),flush=True)
    print("R5 reference sha256 acf32d30dd883ed349738e66fb081e85e0d6a3c746f5e3ca169031e8d69ed731",flush=True)
    return 0

if __name__=="__main__": sys.exit(main())
