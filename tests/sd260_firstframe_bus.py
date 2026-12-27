"""Measure one real desktop channel, not a camera bus.

The receiver never receives a source file, expected table or a host pointer.
It has a distinct C library, address space, pending state and table storage.
Supervisor-only audit records are returned after the two actors exit.
"""
from __future__ import annotations

import ctypes as ct
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from tests import sd260_firstframe_schedule as oracle
from tools.native_recipe import firstframe_isolate as iso
from tools.native_recipe import firstframe_planes as planes
from tools.native_recipe.firstframe_colour import PACKAGE

HERE=Path(__file__).resolve().parent
SRC=HERE.parent/'tools'/'native_recipe'
DOC=HERE.parent/'docs'/'validation'/'sd260-firstframe'/'bus.json'
# Each RPC has a one-byte request and one-byte response tag. A rejected
# request returns only its high-bit tag. 0 is the normal end of the run.
EXTENT={0:(0,0),2:(0,12),3:(0,4),4:(28,32),5:(1620,0),6:(0,32),
        7:(0,1652),8:(28,36),9:(0,4),10:(0,32),**{i:(1620,0) for i in range(11,15)}}
TRIALS={'forced':(0,0),'stable':(1,0),'reset':(1,1),'loss':(1,2),'vanish':(1,3),
        'old-completion':(1,4),'bad-barrier':(1,5),'changed':(1,6),'old-end':(1,7)}
U,Ptr=ct.c_uint,ct.c_void_p
CALLBACK=ct.CFUNCTYPE(ct.c_int,U,Ptr,U,Ptr,U)
HEADER=struct.Struct('<5I')
AUDIT=struct.Struct('<6I')


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def build(folder):
    cc=shutil.which('clang' if os.name=='nt' else 'cc')
    need(cc and sys.byteorder=='little','need a little-endian host C11 compiler')
    path=Path(folder).resolve()
    flags=[cc,'-std=c11','-Wall','-Wextra','-Werror','-I',str(SRC)]
    opt=os.environ.get('A7CR_BUS_OPT','-O2')
    need(opt in ('-O0','-O2','-Os'),'unknown optimization')
    if os.name!='nt':
        flags.extend(['-fPIC','-fvisibility=hidden'])
    ext='.dll' if os.name=='nt' else '.so'
    libs=[]
    for tool,pieces in [('bus',('firstframe_colour','firstframe_budget','continuity_isp')),
                        ('peer',('continuity_sink',))]:
        lib=path/(tool+ext)
        subprocess.run([*flags,opt,'-dynamiclib' if sys.platform=='darwin' else '-shared',
                        str(HERE/('sd260_firstframe_'+tool+'.c')),
                        *(str(SRC/(part+'.c')) for part in pieces),'-o',str(lib)],
                       cwd=path,check=True,timeout=120)
        libs.append(str(lib))
    return tuple(libs)


def _exchange(ch,op,body):
    need(op in EXTENT and len(body)==EXTENT[op][0],'request length')
    ch.send_bytes(bytes([op])+body)
    response=ch.recv_bytes()
    if response==bytes([op|128]):
        return None
    need(response[:1]==bytes([op]) and len(response)==1+EXTENT[op][1],'response extent')
    return response[1:]


def _sender(ch,library,table,slot,provider):
    lib=ct.CDLL(library)
    lib.exercise.restype=ct.c_int
    lib.exercise.argtypes=[CALLBACK,ct.c_char_p,U,U,U,Ptr]
    records=bytearray()
    errors=[]
    if not provider:
        # The local transport has a startup message in both arms.
        need(_exchange(ch,2,b'') is not None,'transport initialization')
        records.append(2)

    @CALLBACK
    def transfer(op,src,length,dst,capacity):
        # No exception crosses a C callback, including a receiver failure.
        try:
            need(not errors and op in EXTENT and op!=0 and
                 EXTENT[op]==(length,capacity) and bool(src)==bool(length) and
                 bool(dst)==bool(capacity),'callback contract')
            data=ct.string_at(src,length) if length else b''
            value=_exchange(ch,op,data)
            if value is None:
                records.append(op|128)
                return -1
            records.append(op)
            if value:
                ct.memmove(dst,value,len(value))
            return len(value)
        except BaseException as exc:
            errors.append(exc)
            return -1

    actions=ct.create_string_buffer(17)
    size=lib.exercise(transfer,table,len(table),slot,provider,actions)
    need(not errors and 0<=size<=17,'dispatcher failed')
    need(_exchange(ch,0,b'')==b'','end reply')
    records.append(0)
    return HEADER.pack(os.getpid(),*ch.traffic(),len(records))+records+actions.raw[:size]


def _peer(ch,library,fault):
    lib=ct.CDLL(library)
    lib.peer.restype=ct.c_int
    lib.peer.argtypes=[U,ct.c_char_p,U,Ptr,U]
    buf=ct.create_string_buffer(AUDIT.size+17*1620)
    def call(op,data):
        return lib.peer(op,data,len(data),buf,len(buf))
    need(call(1,struct.pack('<I',fault))==0,'receiver boot')
    records=bytearray()
    for _ in range(256):
        b=ch.recv_bytes()
        need(b and b[0] in EXTENT and len(b)-1==EXTENT[b[0]][0],'bad request')
        op=b[0]
        if not op:
            ch.send_bytes(b)
            records.append(0)
            break
        n=call(op,b[1:])
        if n<0:
            records.append(op|128)
            ch.send_bytes(bytes([op|128]))
            continue
        need(n==EXTENT[op][1],'receiver output')
        records.append(op)
        ch.send_bytes(bytes([op])+buf.raw[:n])
    else:
        raise ValueError('too many messages')
    n=call(15,b'')
    need(AUDIT.size<=n<=len(buf),'audit extent')
    return HEADER.pack(os.getpid(),*ch.traffic(),len(records))+records+buf.raw[:n]


def _view(data):
    pid,tx,rx,total,size=HEADER.unpack_from(data)
    end=HEADER.size+size
    need(pid>0 and 2<=size<=256 and end<len(data),'audit header')
    return pid,tx,rx,total,data[HEADER.size:end],data[end:]

def trial(libraries,case,slot):
    provider,fault=TRIALS[case]
    raw=PACKAGE.read_bytes()
    mode,p=planes.project(raw,slot)
    need(mode==1 and (mode,p)==planes.independent(raw,slot),'authored input')
    table=p[-1620:]
    a,b=iso.run(_sender,_peer,(libraries[0],table,slot,provider),(libraries[1],fault),
                timeout=30)
    client,tx,rx,total,records,actions=_view(a)
    peer,back,forth,size,other,audit=_view(b)
    need(len({client,peer,os.getpid()})==3 and (tx,rx,total,records)==(forth,back,size,other),
         'actor or frame accounting')
    need(records[0]==2 and records[-1]==0 and records.count(0)==1,'handshake')
    need(tx==sum(1+EXTENT[o&127][0] for o in records) and
         rx==sum(1+(0 if o&128 else EXTENT[o][1]) for o in records) and
         total==tx+rx+len(records)*32,'traffic formula')
    ordinary,monitored,uploads,resets,losses,pending=AUDIT.unpack_from(audit)
    oracle.verify(case,records,(ordinary,monitored,uploads,resets,losses,pending),len(actions))
    need(total==oracle.accounting(records),"independent frame budget")
    observed=ordinary+monitored
    need(observed<=17 and audit[AUDIT.size:]==table*observed,'actual receiver contents')
    need(ordinary==actions.count(1) and all(x in (1,2,3) for x in actions)
         and len(actions)<=observed and pending<=1,'inconsistent actions')
    need(uploads==records.count(5) and observed-len(actions)<=1,'unmatched consumption')
    return dict(case=case,slot=slot,paths=''.join('NUH'[i-1] for i in actions),
                receiver_actions=observed,unconfirmed=observed-len(actions),pending=pending,
                normal=ordinary,monitored=monitored,uploads=uploads,readbacks=records.count(7),
                resets=resets,losses=losses,barriers=records.count(10),
                receiver_refusals=[o&127 for o in records if o&128],
                transfer_bytes=1620*(ordinary+uploads),transactions=len(records),
                business_bytes=tx+rx-2*len(records),application_frame_bytes=total,
                all_confirmed=(not pending and len(actions)==observed==17),
                transport='desktop-memory',camera_io=False,hardware_completion=False)


def measure():
    with TemporaryDirectory(prefix='r2-peer-') as folder:
        libs=build(folder)
        rows=[trial(libs,case,slot) for case in TRIALS for slot in range(1,7)]
    return dict(schema='a7cr-desktop-bus-1',installable=False,hardware_completion=False,
                actual_isp_bytes=None,rows=rows)


if __name__=='__main__':
    print(json.dumps(measure(),sort_keys=True,indent=2))
