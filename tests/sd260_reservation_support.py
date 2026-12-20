"""Isolated CP colour cache comparison. Not an ISP implementation.

The mailbox exists only in Unicorn. A modeled bank can be frozen for one
consumer. The real camera has no verified source for this observation.
The existing AP and CP inputs remain in memory. No image is exported.
"""
from dataclasses import replace
from pathlib import Path
import os
import struct
import subprocess
import sys
from unittest.mock import patch

import pytest

from sd260_session import R2Session, sha
from sd260_stream_support import StreamSession
from test_sd260_isp_observation import WINDOW
from tools.native_recipe import cp_publication_ack as original
from tools.native_recipe.cp_frame_pool import SNAPSHOT_VA
from tools.native_recipe.cp_publication_ack_probe import ACK, NP, TARGETS

# Private harness pages, not part of the CP image or suggested board addresses.
ENTRY=0x6F000000
BOX=ENTRY+4096
DOORBELL=BOX+32
REPLY=BOX+48
REQUEST=struct.Struct('<6I')
RESPONSE=struct.Struct('<7I')
BLOCK=1620


def compile_client(path,lookup):
    from elftools.elf.elffile import ELFFile
    cc=[sys.executable,'-m','ziglang']
    assert subprocess.check_output(cc+['version'],text=True).strip()=='0.13.0'
    ld=path/'test.ld'
    target=path/'test.elf'
    ld.write_text(f'SECTIONS {{ . = {ENTRY}; .code : {{ *(.entry) *(.text*) *(.rodata*) }} '
                  '/DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment*) } }')
    defs=dict(R2_SOFTWARE_RECEIVER_TEST=1,TEST_BOX=BOX,ORIGINAL_LOOKUP=lookup,
              CPU_RECEIPTS=ACK,FIRST_SNAPSHOT=SNAPSHOT_VA,PUBLISH_EPOCH=NP+52)
    subprocess.run(cc+['cc','-target','thumb-freestanding-eabi','-mcpu=cortex_a9',
        '-mthumb','-mfloat-abi=soft','-mfpu=none','-fno-vectorize','-fno-slp-vectorize',
        '-Oz','-fno-lto','-fno-pic','-fno-pie','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-fno-unwind-tables','-fno-asynchronous-unwind-tables',
        '-nostdlib','-Wl,--no-undefined','-Wl,--build-id=none','-Wl,--entry=choose',
        f'-Wl,--script={ld}',*[f'-D{k}={v}u' for k,v in defs.items()],
        str(Path(__file__).with_name('sd260_reservation_client.c')),'-o',str(target)],check=True)
    with target.open('rb') as f:
        elf=ELFFile(f)
        image=elf.get_section_by_name('.code')
        assert elf.header['e_machine']=='EM_ARM' and elf.header['e_entry']==ENTRY+1
        assert image['sh_addr']==ENTRY and 0<len(image.data())<=4096
        assert all(s.name=='.code' or not (s['sh_flags']&2 and s['sh_size']) for s in elf.iter_sections())
        return image.data()


@pytest.fixture(scope='module')
def reservation(tmp_path_factory):
    path=os.environ.get('A7CR_NATIVE_CP_SOURCE')
    if not path:
        pytest.skip('Pinned CP input required')
    from tools.native_recipe import cp_publication
    build=original.build_ack
    build_reader=cp_publication.build_publication
    lookups=set()
    issued=[]

    def fixture(*,sd260):
        assert sd260 is True
        image=build(sd260=sd260)
        issued.append(image)
        lookups.add(image.entries['na_reuse'])
        return replace(image,entries=dict(image.entries,na_reuse=ENTRY))
    # Bind only the normal colour lookup callback at compile time. The
    # injected test-only function calls the original lookup unconditionally.
    def test_reader(**kw):
        # Only the reader's compile-time argument is the external test client.
        # No test symbol belongs in the original receipt image's symbol table.
        with patch.object(original,'build_ack',fixture):
            reader=build_reader(**kw)
        assert reader.ack.entries['na_reuse']==ENTRY and issued[-1].code==reader.ack.code
        return replace(reader,ack=issued[-1])

    with patch.object(cp_publication,'build_publication',test_reader):
        linked=R2Session(Path(path).read_bytes())
    assert len(issued)==2 and issued[0]==issued[1]==linked.bundle.images['ack']
    s=StreamSession(linked)
    lookup,=lookups
    s.test_code=compile_client(tmp_path_factory.mktemp('reservation'),lookup)
    s.bundle.report.update(test_receiver_only=True,peripheral_address_known=False)
    assert not s.bundle.report['installable'] and not s.bundle.report['camera_io']
    assert s.bundle.report['upload_policy']['hardware_ack_source'] is None
    return s


class ActiveBanks:
    """Model four independent sinks. Never read CPU source bytes to answer.

    New active data comes only from complete, ordered gate and word stores.
    The receiver can hold an immutable bank for one logical use. Boot and
    reset signals in this test are explicit inputs from the harness.
    """
    def __init__(self,u,session,attached=True,boot=37):
        from unicorn import UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_EXEC, UC_PROT_WRITE
        self.u=u
        self.boot=boot
        self.reset=1
        self.fault=None
        self.pending=None
        self.held=None
        self.active={}
        self.staging={}
        self.records=[]
        self.frozen=[]
        self.offered=[]
        self.writes=0
        self.loads=0
        self.verified={}
        self.readback_bytes=0
        self.dropped=0
        self.observed=[]
        self.copied=[]
        self.last=0
        self.gates=[]
        self.accepted=[]
        u.mem_map(ENTRY,4096)
        u.mem_write(ENTRY,session.test_code)
        u.mem_protect(ENTRY,4096,UC_PROT_READ|UC_PROT_EXEC)
        u.mem_map(BOX,4096,UC_PROT_READ|UC_PROT_WRITE)
        u.mem_write(BOX,struct.pack('<6I',int(attached),8,2,boot,self.reset,0))
        self.hooks=[u.hook_add(UC_HOOK_MEM_WRITE,self.reserve,begin=DOORBELL,end=DOORBELL+3)]
        for target in TARGETS:
            for start,end in ((0xAD40,0xAD43),(0xD000,0xD87F)):
                self.hooks.append(u.hook_add(UC_HOOK_MEM_WRITE,self.store,begin=target+start,
                                             end=target+end))
        u.ctl_flush_tb()

    def clear_bank(self,channel):
        self.active.pop(channel,None)
        self.verified.pop(channel,None)

    def reset_all(self):
        self.reset+=1
        self.active.clear()
        self.verified.clear()
        self.held=None
        self.u.mem_write(BOX+16,struct.pack('<I',self.reset))

    def reserve(self,u,kind,addr,size,value,_):
        # A memory-write hook sees the previous value of the triggering word.
        # All other request fields must already have been stored by the client.
        assert size==4 and addr==DOORBELL
        raw=bytearray(u.mem_read(BOX+24,REQUEST.size))
        struct.pack_into('<I',raw,8,value)
        boot,reset,use,epoch,ch,bank=req=REQUEST.unpack(raw)
        assert self.pending is None and self.held is None
        self.pending=req
        self.records.append(req)
        if self.fault=='timeout':
            return
        valid=(boot==self.boot and reset==self.reset and use>self.last and ch<4 and
               0<epoch<0xffffffff and bank in (0,1))
        if valid:
            self.last=use
        key=(boot,reset,epoch,ch,bank)
        current=self.active.get(ch)
        ok=valid and current is not None and key==current[0] and self.verified.get(ch) is current
        if ok:
            self.held=(req,current[1])
            self.offered.append(use)
        reply=[*req,int(ok)]
        if self.fault in ('boot','reset','use','epoch','channel','bank','held'):
            index=('boot','reset','use','epoch','channel','bank','held').index(self.fault)
            reply[index]=2 if index==6 else reply[index]^1
        if self.fault=='stale':
            reply=list(self.observed[-1])
        if self.fault=='contract_change':
            u.mem_write(BOX+8,struct.pack('<I',3))
        if self.fault=='race':
            self.reset_all()
        if self.fault=='after_hold':
            self.clear_bank(ch)
        self.observed.append(tuple(reply))
        u.mem_write(REPLY,RESPONSE.pack(*reply))

    def store(self,u,kind,address,size,value,_):
        target=address&~0xffff
        ch=TARGETS.index(target)
        offset=address-target
        assert size==4
        if offset==0xAD40:
            self.gates.append((ch,value))
            if value:
                assert value==1 and ch not in self.staging
                self.held=None
                self.clear_bank(ch)
                self.staging[ch]=[]
            elif ch in self.staging:
                words=self.staging.pop(ch)
                self.loads+=1
                if tuple(a for a,v in words)==WINDOW:
                    self.copied.append((ch,struct.pack('<405I',*(v for a,v in words))))
                if tuple(a for a,v in words)==WINDOW and self.pending is not None:
                    boot,reset,use,epoch,channel,bank=self.pending
                    if (boot,reset,channel)==(self.boot,self.reset,ch):
                        key=(boot,reset,epoch,ch,bank)
                        self.active[ch]=(key,self.copied[-1][1],use)
            return
        assert ch in self.staging and offset in WINDOW, (ch,hex(offset),self.gates[-3:])
        self.writes+=1
        if self.fault==('drop',offset):
            self.dropped+=1
            return
        if self.fault==('damage',offset):
            value^=1
        self.staging[ch].append((offset,value))

    def consume(self,ch,*,uploaded,expected):
        # Called exactly at the test consumption boundary, including every
        # native POST callback. No read of the CP source or CPU target RAM.
        request,self.pending=self.pending,None
        held,self.held=self.held,None
        assert not self.staging
        if request is None:
            assert uploaded and held is None
            return None
        boot,reset,use,epoch,channel,bank=request
        assert ch==channel
        if (boot,reset)!=(self.boot,self.reset):
            return None
        if uploaded:
            # In the observed dispatch paths even a failed lock brackets
            # the attempt with gate edges. A retained hold must be gone.
            assert held is None
            record=self.active.get(ch)
            if record is None or record[2]!=use or record[0]!=(boot,reset,epoch,ch,bank):
                return None
            # One full comparison on each new latch. Charge a complete
            # readback to the modeled interface rather than hiding it.
            self.readback_bytes+=BLOCK
            if record[1]!=expected:
                self.clear_bank(ch)
                return None
            self.verified[ch]=record
            payload=record[1]
        else:
            if held is None or held[0]!=request:
                return None
            payload=held[1]
            self.frozen.append(use)
        self.accepted.append((channel,use,sha(payload)))
        return payload

    def close(self):
        for h in self.hooks:
            self.u.hook_del(h)
        self.hooks.clear()
