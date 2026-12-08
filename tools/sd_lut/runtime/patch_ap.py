"""Strict pure-byte AP patching for the pinned 2.49 base. No device access."""
from __future__ import annotations
import hashlib
import io
import struct
import numpy as np
from elftools.elf.elffile import ELFFile
from .build import ENTRY, END

BASE_SHA='e7e57c6980ded8749e7d96db3ede30437d54fa0d26c2b1f1b104ba24232d4768'
STUB_START=0x3e95834
STUB_END=0x3e95a5c
CALLS=(0x3e958b8,0x3e959cc)
STUB_SHA='10a440bb001b9c95d2e19a46c1bac5f2e6b9adafb4ae668997de5bc3036879e8'
STUB_249_SHA='f29a76987827655a70927b42ec328350004928c51922b836ef6d81bafac8d334'
BASE_FACTORY=0x3e90e1c
BASE_LANGUAGES=0x3e94a05

def retarget_stubs(stubs,factory,source_factory=0x3e9385c):
    assert hashlib.sha256(stubs).hexdigest()=={0x3e9385c:STUB_SHA,BASE_FACTORY:STUB_249_SHA}[source_factory]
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

def external_branches(ap):
    result=[]
    for segment in ELFFile(io.BytesIO(ap)).iter_segments():
        if segment['p_type']!='PT_LOAD' or not segment['p_flags']&1:continue
        words=np.frombuffer(segment.data()[:segment['p_filesz']//4*4],dtype='<u4')
        indices=np.flatnonzero((words&0x7c000000)==0x14000000)
        address=segment['p_vaddr']+indices.astype(np.int64)*4
        imm=(words[indices]&0x3ffffff).astype(np.int64)
        imm=np.where(imm&(1<<25),imm-(1<<26),imm)
        target=address+imm*4
        for i in np.flatnonzero((target>=ENTRY)&(target<END)&((address<ENTRY)|(address>=END))):
            result.append((int(address[i]),int(target[i])))
    return result

def patch(ap,code,build):
    assert hashlib.sha256(ap).hexdigest()==BASE_SHA,'Wrong AP base'
    assert build['entry']==hex(ENTRY) and build['cave_end']==hex(END)
    assert 0<len(code)<=END-ENTRY and hashlib.sha256(code).hexdigest()==build['code_sha256']
    assert external_branches(ap)==[(a,BASE_FACTORY) for a in CALLS]
    factory=int(build['symbols']['a7cr_sync_start'],16)
    language=int(build['symbols']['a7cr_languages'],16)
    assert ENTRY<=language and language+68*42<=ENTRY+len(code)
    assert code[language-ENTRY:language-ENTRY+68*42]==ap[BASE_LANGUAGES:BASE_LANGUAGES+68*42]
    assert int(build['symbols']['a7cr_once'],16)==0x8ec7acc
    out=bytearray(ap)
    assert ap[0x3e902f8:0x3e90308]==b'A7C2H001A7CRIC03'
    out[0x3e902f8:0x3e90308]=b'A7C2H001A7CRIC04'
    padded=code+bytes(-len(code)%4)
    padded+=bytes.fromhex('1f2003d5')*((END-ENTRY-len(padded))//4)
    assert len(padded)==END-ENTRY
    out[ENTRY:END]=padded
    out[STUB_START:STUB_END]=retarget_stubs(ap[STUB_START:STUB_END],factory,BASE_FACTORY)
    ranges=[(0x3e902f8,0x3e90308),(ENTRY,END)]+[(a,a+4) for a in CALLS]
    previous=0
    for a,b in ranges:
        assert out[previous:a]==ap[previous:a]
        previous=b
    assert out[previous:]==ap[previous:] and len(out)==len(ap)
    assert external_branches(out)==[(a,factory) for a in CALLS]
    return bytes(out),{'patched_ap_ranges':[[hex(a),hex(b)] for a,b in ranges],
        'external_branches':[[hex(a),hex(factory)] for a in CALLS],
        'thread_factory_abi_preserved':True,'language_table_bytes_preserved':True,
        'base_appFw_sha256':BASE_SHA,'appFw_sha256':hashlib.sha256(out).hexdigest()}
