"""Strict pure-byte AP patching for the pinned 2.50 base. No device access."""
from __future__ import annotations
import hashlib
import io
import struct
import numpy as np
from elftools.elf.elffile import ELFFile
from .build import ENTRY, END

BASE_SHA='a6da67ae993a7d9589f9cfe90f3a78060bae9c0d9643f2560e8bf49565b2756e'
STUB_START=0x3e95834
STUB_END=0x3e95a5c
CALLS=(0x3e958b8,0x3e959cc)
STUB_SHA='10a440bb001b9c95d2e19a46c1bac5f2e6b9adafb4ae668997de5bc3036879e8'
STUB_249_SHA='f29a76987827655a70927b42ec328350004928c51922b836ef6d81bafac8d334'
STUB_250_SHA='006028e9e701b6d815dce8620e88995eb65191b67e31614dbb3d9f6df29294b5'
BASE_FACTORY=0x3e90e1c
FACTORY_250=0x3e90e60
BASE_LANGUAGES=0x3e94c45

def retarget_stubs(stubs,factory,source_factory=0x3e9385c):
    assert hashlib.sha256(stubs).hexdigest()=={0x3e9385c:STUB_SHA,BASE_FACTORY:STUB_249_SHA,FACTORY_250:STUB_250_SHA}[source_factory]
    assert ENTRY<=factory<END and factory%4==0
    out=bytearray(stubs)
    for address in CALLS:
        expected=0x94000000|(((source_factory-address)//4)&0x3ffffff)
        at=address-STUB_START
        assert struct.unpack_from('<I',stubs,at)[0]==expected
        relative=factory-address
        assert -(1<<27)<=relative<(1<<27) and relative%4==0
        struct.pack_into('<I',out,at,0x94000000|((relative//4)&0x3ffffff))
    return bytes(out)

def external_branches(ap,start=ENTRY,end=END):
    result=[]
    for segment in ELFFile(io.BytesIO(ap)).iter_segments():
        if segment['p_type']!='PT_LOAD' or not segment['p_flags']&1:continue
        words=np.frombuffer(segment.data()[:segment['p_filesz']//4*4],dtype='<u4')
        indices=np.flatnonzero((words&0x7c000000)==0x14000000)
        address=segment['p_vaddr']+indices.astype(np.int64)*4
        imm=(words[indices]&0x3ffffff).astype(np.int64)
        imm=np.where(imm&(1<<25),imm-(1<<26),imm)
        target=address+imm*4
        for i in np.flatnonzero((target>=start)&(target<end)&((address<start)|(address>=end))):
            result.append((int(address[i]),int(target[i])))
    return result

def patch(ap,code,build):
    assert hashlib.sha256(ap).hexdigest()==BASE_SHA,'Wrong AP base'
    assert build['entry']==hex(ENTRY) and build['cave_end']==hex(END)
    assert 0<len(code)<=END-ENTRY and hashlib.sha256(code).hexdigest()==build['code_sha256']
    assert external_branches(ap)==[]
    assert external_branches(ap,0x3e90310,0x3e95834)==[(a,FACTORY_250) for a in CALLS]
    assert ap[ENTRY:END]==bytes(END-ENTRY),'New worker range must be the audited zero-filled RX region'
    assert any(s['p_type']=='PT_LOAD' and s['p_flags']==5 and s['p_vaddr']<=ENTRY and END<=s['p_vaddr']+s['p_filesz'] and s['p_vaddr']==s['p_offset'] for s in ELFFile(io.BytesIO(ap)).iter_segments())
    factory=int(build['symbols']['a7cr_sync_start'],16)
    language=int(build['symbols']['a7cr_languages'],16)
    assert ENTRY<=language and language+68*42<=ENTRY+len(code)
    assert code[language-ENTRY:language-ENTRY+68*42]==ap[BASE_LANGUAGES:BASE_LANGUAGES+68*42]
    assert int(build['symbols']['a7cr_once'],16)==0x8ec7acc
    out=bytearray(ap)
    assert ap[0x3e902f8:0x3e90308]==b'A7C2H001A7CRIC04'
    out[0x3e902f8:0x3e90308]=b'A7C2H001A7CRIC05'
    padded=code+bytes(-len(code)%4)
    padded+=bytes.fromhex('1f2003d5')*((END-ENTRY-len(padded))//4)
    assert len(padded)==END-ENTRY
    out[ENTRY:END]=padded
    out[STUB_START:STUB_END]=retarget_stubs(ap[STUB_START:STUB_END],factory,FACTORY_250)
    ranges=sorted([(0x3e902f8,0x3e90308),(ENTRY,END)]+[(a,a+4) for a in CALLS])
    previous=0
    for a,b in ranges:
        assert out[previous:a]==ap[previous:a]
        previous=b
    assert out[previous:]==ap[previous:] and len(out)==len(ap)
    assert external_branches(out)==[(a,factory) for a in CALLS]
    assert external_branches(out,0x3e90310,0x3e95834)==[]
    return bytes(out),{'patched_ap_ranges':[[hex(a),hex(b)] for a,b in ranges],
        'external_branches':[[hex(a),hex(factory)] for a in CALLS],
        'thread_factory_abi_preserved':True,'language_table_bytes_preserved':True,'previous_worker_bytes_preserved':True,
        'base_appFw_sha256':BASE_SHA,'appFw_sha256':hashlib.sha256(out).hexdigest()}
