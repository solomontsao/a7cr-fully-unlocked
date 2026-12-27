"""Existing ordinary BK4 colour inputs and native initializers for route one.

Reads the already-plaintext regional backup member of the pinned local source
archive. It does not implement an updater, security transform or camera IO.
The application object is produced exclusively by original A900A2.
"""
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import struct
import tarfile

PROFILE_SHA='160a1ec64af7b83e5258049561535f94fa84fc9cb608167d89706c888e9c59c8'


@lru_cache(maxsize=1)
def profile():
    path=os.environ.get('A7CR_ROUTE1_PARAMETER_ARCHIVE')
    if not path:
        raise RuntimeError('A7CR_ROUTE1_PARAMETER_ARCHIVE must name the pinned local ordinary-parameter source archive')
    # This is the existing plaintext archive offset in the source fixture,
    # independently checked by the archived P0ABC ordinary-data inspection.
    with Path(path).open('rb') as stream:
        stream.seek(0x132200)
        with tarfile.open(fileobj=stream,mode='r:') as archive:
            member=archive.getmember('0110_backup/SYSIPSX-DSLR/SP/CX89800_UC2.bin')
            raw=archive.extractfile(member).read()
    cut=(struct.unpack_from('<I',raw,24)[0]+struct.unpack_from('<I',raw,28)[0]+4095)&~4095
    block=raw[cut:]
    assert len(raw)==2390264 and cut==0xED000 and block[12:15]==b'BK4'
    assert hashlib.sha256(block).hexdigest()==PROFILE_SHA
    return block


def initialize(m, cp):
    raw=profile();old=m.read32(0x1A7D60C);src=0x32000000
    m.u.mem_map(src,(len(raw)+4095)&~4095);m.u.mem_write(src,raw)
    assert m.kernel.call(0x55E1B4,src)==0
    ctors=struct.unpack_from('<2048I',cp,0xFFCD30-0x108000)
    ctors=ctors[:ctors.index(0)]
    chosen=(0x98FD58,0x9ED888,0xA19804,0xA41EE0,0x9E1524,
            0x9E1548,0x9FE13C,0x9FE798,0xA16ABA)
    assert len(ctors)==1111
    positions=[ctors.index(p+1) for p in chosen]
    assert positions==[808,834,861,874,906,907,914,916,927]
    for at in chosen:
        try:m.call(at,count=3000000)
        except Exception as exc:
            raise RuntimeError('Original constructor %08x stopped at PC %08x'%(at,m.u.reg_read(m.a.UC_ARM_REG_PC))) from exc
    def param64(index):
        banks=struct.unpack_from('<I',raw,16)[0]
        count,first=struct.unpack_from('<HI',raw,0x100+250*6)
        assert index<count
        ref=struct.unpack_from('<I',raw,0x100+6*(banks+first+index)+2)[0]
        assert ref>>24==8
        return struct.unpack_from('<Q',raw,ref&0xFFFFFF)[0]
    physical,size=param64(0x112),param64(0xAB)
    start,_,address,extent=struct.unpack('<4Q',m.u.mem_read(0xCEEDB0+32,32))
    assert start<=physical and physical+size<=start+extent
    virtual=address+physical-start;table=m.read32(0x1A92AF4)
    assert (physical,size,virtual,table)==(0x808000500,0xB980,0x8000500,0x303D0000)
    m.u.mem_map(virtual&~4095,((virtual+size+4095)&~4095)-(virtual&~4095))
    # Same ordinary RAM page descriptor as this existing emulator OS fixture.
    m.write32(table+(virtual>>20)*4,(virtual&0xFFF00000)|0xC0E)
    for at in (0xA900A2,0xA8D6DE,0xA5FABC,0xA8B040):m.call(at,count=3000000)
    assert m.read32(0x1A02A8C)==0x1FD85C0
    assert m.read32(0x1A02AC8)==0x1105B90 and m.read32(0x1A02AD0)==0x1105B78
    assert m.kernel.call(0x55E1B4,old)==0
    return dict(bk4_sha256=PROFILE_SHA,member='CX89800_UC2.bin',
        native_constructor_positions=positions,
        native_initializers=['A900A2','A8D6DE','A5FABC','A8B040'],
        original_parameter_decoder=True,application_object_authored=False,
        memory={'physical':hex(physical),'virtual':hex(virtual),'bytes':size},
        full_parameter_boot=False,camera_io=False)
