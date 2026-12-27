"""Replay two observed host manifests over a real, disposable desktop channel.

No loaded camera image, SDK or physical receiver is present in either process.
The fixed identities are isolated replay inputs, never live session credentials.
"""
from __future__ import annotations

import ctypes
from hashlib import sha256
from itertools import count
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zlib

from bin_studio.project import Project
from tools.native_recipe import firstframe_isolate as isolate
from tools.native_recipe import firstframe_planes as planes
from tools.native_recipe.firstframe_colour import PACKAGE

HERE = Path(__file__).resolve().parent
SRC = HERE.parent/'tools'/'native_recipe'
DOC = HERE.parent/'docs'/'validation'/'sd260-firstframe'/'relay.json'
TAGS = {
    'activate': ('b1428bf71675766b49a7c0d0922df39650b082515541ba73b7c20798b9f40c9a',
                 'd72cdfe00ccd73a6039dc6fcdb6dcdfb3b8da690261cc9498262b2f58db6fdd7'),
    'neutralize': ('1ced4c1e00656a51ff10cf456e29f32cb8902e31bc1874358f4a32b9af4879bf',
                   'c452534eff367157f098b20c520dd571d8e0b1fe9bd1cad26047711e7489ae23'),
}
SHAPES = (7280, 576, 48, 1620)
LIMIT = sum(SHAPES)+1620
IDENTITY = (34, 2, 11)
TICKET = 17
# One parent-run sequence. Never attach a new trial to any prior channel.
_tickets = count(TICKET+1)


def _need(ok, reason):
    if not ok:
        raise ValueError(reason)


def _sha(raw):
    return sha256(raw).hexdigest()


def _words(*values):
    return struct.pack('<%dI' % len(values), *values)


def _flip(raw, index):
    return raw[:index] + bytes([raw[index] ^ 1]) + raw[index+1:]


def build(directory):
    cc = shutil.which('clang' if os.name=='nt' else 'cc')
    _need(cc and sys.byteorder=='little', 'a little-endian host with a C11 compiler is required')
    root = Path(directory).resolve()
    opt = os.environ.get('A7CR_RELAY_OPT','-O2')
    _need(opt in ('-O0','-O2','-Os'), 'unexpected optimization level')
    common = [cc,'-std=c11',opt,'-Wall','-Wextra','-Werror','-I',str(SRC)]
    if os.name!='nt':
        common.append('-fPIC')
    ap = root/('ap.obj' if os.name=='nt' else 'ap.o')
    lib = root/('relay.dll' if os.name=='nt' else 'relay.so')
    subprocess.run([*common,'-DHANDOFF_AP=1','-c',str(SRC/'firstframe_post.c'),
                    '-o',str(ap)],cwd=root,timeout=90,check=True)
    parts = ('firstframe_batch','firstframe_defer','firstframe_post','colour_handoff',
             'continuity_isp','continuity_sink','firstframe_colour','firstframe_budget')
    subprocess.run([*common,'-dynamiclib' if sys.platform=='darwin' else '-shared',
                    str(ap),*(str(SRC/(p+'.c')) for p in parts),
                    str(HERE/'sd260_firstframe_relay.c'),'-o',str(lib)],
                   cwd=root,timeout=120,check=True)
    return str(lib)


def inputs(case):
    _need(case in TAGS,'case')
    if case=='activate':
        return PACKAGE.read_bytes()
    p = Project.from_bin(PACKAGE)
    for n in range(6):
        p.set_strength(n,0)
    return p.to_bin()


def envelopes(raw,case,slot):
    """Rebuild the AP offer. Verify the independent loaded-manifest digest.

    Store 71 content identities once. The 72nd item (the actual BIN), header,
    checksums and colour messages are rebuilt from the public R2 fixture.
    This is a replay. Fresh observation requires the separate lab inputs.
    """
    _need(case in TAGS and type(slot) is int and 1<=slot<=6,'case or slot')
    data=json.loads(DOC.read_bytes())
    _need(data['schema']=='a7cr-firstframe-desktop-1' and
          data['hardware'] is False and data['installable'] is False,'scope')
    entry=data['cases'][case]
    rows=entry['items_after_bin']
    _need(len(rows)==71 and all(type(n) is int and n>0 and len(d)==64 for n,d in rows),'rows')
    prefix=(_words(*IDENTITY,71)+raw[:64]+_words(zlib.crc32(raw),len(raw))+sha256(raw).digest())
    manifest=prefix+b''.join(_words(n)+bytes.fromhex(d) for n,d in rows)
    head=_words(0x324f4843,2688)+manifest
    offer=head+_words(zlib.crc32(head))
    _need(len(manifest)==2676 and len(offer)==2688 and
          (_sha(offer),_sha(manifest))==TAGS[case],'offer or loaded digest')
    serial=0x1324+slot-1
    marker=248+slot
    key=_words(*IDENTITY,TICKET,serial,marker)
    selector=_words(0x402f0005,serial,marker)
    _need(_sha(b''.join(_words(0x402f0005,0x1324+i,249+i) for i in range(6)))
          ==data['six_selections_sha256'],'native colour message')
    return key,offer,manifest,selector


class Bridge:
    def __init__(self,library):
        u=ctypes.c_uint
        self.lib=ctypes.CDLL(library)
        self.call=self.lib.relay
        self.call.restype=ctypes.c_int
        self.call.argtypes=[u,ctypes.c_char_p,u,ctypes.c_void_p,u]

    def __call__(self,op,data=b'',length=0):
        limit=191452+2676+24+4 if op==3 else LIMIT
        _need(type(data) is bytes and len(data)<=limit,'API buffer length')
        out=ctypes.create_string_buffer(LIMIT)
        result=self.call(op,data,len(data),out,LIMIT)
        _need(result==length and 0<=result<=LIMIT,'rejected host transition '+str(op))
        return out.raw[:result]


def _verify_binding(raw,manifest,key,slot):
    _need(type(slot) is int and 1<=slot<=6 and
          len(key)==24 and key[:12]==_words(*IDENTITY) and key[12:16]!=bytes(4) and
          key[16:]==_words(0x1324+slot-1,248+slot),'session or slot')
    _need(len(manifest)==2676 and manifest[:16]==_words(*IDENTITY,71) and
          manifest[16:80]==raw[:64] and manifest[80:120]==(
              _words(zlib.crc32(raw),len(raw))+sha256(raw).digest()),'BIN binding')


def _ap(ch,library,raw,key,offer,selector,slot,fault):
    port=Bridge(library)
    mode,authored=planes.project(raw,slot)
    _verify_binding(raw,offer[8:-4],key,slot)
    _need(selector==_words(0x402f0005)+key[-8:],'selector')
    ready=ch.recv_bytes()
    _need(len(ready)==40,'READY extent')
    wire=port(1,key+offer+ready,2688)
    _need(wire==offer,'changed outgoing offer')
    ch.send_bytes(_flip(wire,720) if fault=='offer' else wire)
    ch.send_bytes(_flip(selector,8) if fault=='selector' else selector)
    result=ch.recv_bytes()
    port(2,result)
    return _words(os.getpid(),mode)+result+authored

def _cp(ch,library,raw,key,manifest,slot,fault,previous):
    port=Bridge(library)
    _verify_binding(raw,manifest,key,slot)
    mode,reference=planes.independent(raw,slot)
    ready=port(3,key+manifest+_words(mode)+raw,40)
    ch.send_bytes(_flip(ready,4) if fault=='ready' else ready)
    wire=ch.recv_bytes()
    port(4,wire)
    selection=ch.recv_bytes()
    _need(selection==_words(0x402f0005)+key[-8:],'selection')
    port(5,selection)
    if fault=='prep':
        port(14)
        port(13,b'',40)  # Must be refused after the negative observation.
        return b''
    authored_mode,authored=planes.project(raw,slot)
    _need(mode==authored_mode,'mode')
    chunks=[]
    start=0
    for n in SHAPES:
        chunks.append(authored[start:start+n])
        start+=n
    for index in (3,1,2,0):
        if fault=='gamma' and index==0:
            continue
        data=chunks[index]
        if fault=='mismatch' and index==2:
            data=_flip(data,len(data)-1)
        port(6+index,data)
    port(10,reference)
    if fault=='timeout':
        port(15)
        port(13,b'',40)
        return b''
    wanted = reference+reference[-1620:] if mode==1 else bytes(planes.SIZE)
    main=port(11,b'',len(wanted))
    if fault=='missing-aux':
        port(13,b'',40)
        return b''
    aux=port(12,b'',len(wanted))
    _need(main==wanted and aux==wanted,'CP readback differs')
    receipt=port(13,b'',40)
    if previous is not None:
        _need(len(previous)==len(receipt)==40 and previous[:12]==receipt[:12] and
              previous[12:16]!=receipt[12:16] and previous[16:]==receipt[16:],'replay setup')
    ch.send_bytes(previous if previous is not None else
                  _flip(receipt,36) if fault=='old' else receipt)
    return _words(os.getpid(),mode)+receipt+main+aux


def trial(library,case,slot,*,fault=None,timeout=30.0,previous=None):
    """Both independent exits and complete local data reads precede the result."""
    raw=inputs(case)
    key,offer,witness,selector=envelopes(raw,case,slot)
    ticket=next(_tickets)
    _need(ticket<0xffffffff,'new supervisor required')
    key=key[:12]+_words(ticket)+key[16:]
    _need(fault in (None,'ready','offer','selector','prep','gamma','mismatch','old',
                    'timeout','missing-aux','loaded','raw'),'fault type')
    cp_raw=_flip(raw,1000) if fault=='raw' else raw
    cp_witness=_flip(witness,900) if fault=='loaded' else witness
    a,b=isolate.run(_ap,_cp,(library,raw,key,offer,selector,slot,fault),
                    (library,cp_raw,key,cp_witness,slot,fault,previous),timeout=timeout)
    apid,am=struct.unpack_from('<2I',a)
    cpid,cm=struct.unpack_from('<2I',b)
    _need(apid and cpid and len({apid,cpid,os.getpid()})==3,'actor separation')
    done=key+_words(0x32474d49,0)+offer[-4:]+_words(1)
    _need(a[8:48]==b[8:48]==done and am==cm=={'activate':1,'neutralize':2}[case],
          'software status')
    expected=planes.independent(raw,slot)[1]
    copy=expected+expected[-1620:] if cm==1 else bytes(planes.SIZE)
    _need(a[48:]==expected and b[48:]==copy*2,'supervisor byte comparison')
    return dict(case=case,slot=slot,host_processes=2,software_epoch=1,
                replay_ticket=ticket,software_note_hex=a[8:48].hex(),
                mailbox_bytes=[40,2688,12,40],mode=cm,readbacks=2,
                clear_confirmed_in_host_copy=cm==2,authored_bytes=len(expected),
                authored_sha256=_sha(expected) if expected else None,
                original_cpu_table_bytes=3240 if cm==1 else 0,
                hardware_completed=False,platform_ipc=False,camera_io=False,installable=False)
