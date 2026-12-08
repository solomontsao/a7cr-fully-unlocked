"""Independent Python resource readers and pixel oracle for runtime acceptance."""
from __future__ import annotations
import ctypes
import struct
from tools.sd_lut.a7cr6 import A7CR6, f0_decode, f0_encode_literal, fnv1a32

def u16(data, at): return struct.unpack_from('<H', data, at)[0]
def u32(data, at): return struct.unpack_from('<I', data, at)[0]

def names(data):
    count = u32(data, 12)&8191
    base = (16+2*count+3)&~3
    result = {}
    for i in range(count):
        pointer = u16(data, 16+2*i)
        if pointer == 65535: continue
        at = base+4*pointer
        assert u32(data, at) == 0x1e00a000+i
        result[i] = data[at+4:data.index(0, at+4)]
    return result

def bank(data):
    group = u16(data, 10)
    base = 16+((u32(data,12)>>11)&0x7ffc)
    records = {}
    for i in range(u32(data,12)&8191):
        pointer = u16(data,16+2*i)
        if pointer == 65535: continue
        at = base+4*pointer
        assert u32(data,at) == 0x1a000000+group*8192+i
        field = 32 if u32(data,at+4)&0x8000000 else 12
        size = u32(data,at+field)
        start = at+4+u32(data,at+field+4)
        records[i] = {'at':at, 'width':u16(data,at+8), 'height':u16(data,at+10),
                      'payload':data[start:start+size]}
    return records

def resized(raw):
    out = bytearray(3840)
    for y in range(30):
        for x in range(58):
            src = ((y*35//30)*80+x*70//58)*2
            out[(y*64+x)*2:(y*64+x)*2+2] = raw[src:src+2]
    return bytes(out)

def check_resources(before, after, raw_bin):
    doc = A7CR6.parse(raw_bin)
    counts = {'language_files':0, 'names':0, 'exact_icons':0, 'derived_icons':0, 'cp_tables':0}
    for path, original in before.items():
        result = after[path]
        if path.endswith('cpapp-b.bin'):
            assert result[:0x8008] == original[:0x8008] and result[0x8020+7290:] == original[0x8020+7290:]
            assert result[0x8020:0x8020+7290] == raw_bin[64:64+7290]
            assert [u32(result, 0x8008+4*k) for k in range(6)] == [fnv1a32(t[0]) for t in doc.tables]
            counts['cp_tables'] += 6
        elif '/string_' in path:
            old, new = names(original), names(result)
            assert {i:v for i,v in old.items() if i<2860} == {i:v for i,v in new.items() if i<2860}
            assert [new[2860+k].decode('ascii') for k in range(6)] == doc.long_names
            counts['language_files'] += 1; counts['names'] += 6
        else:
            group = u16(result,10); old, new = bank(original), bank(result)
            targets = {}
            for k in range(6):
                if doc.format_version == 7:
                    # Four independently authored images per slot. Do not call
                    # the production helper that chooses/derives a view here.
                    if group == 0:
                        for j, rid in enumerate((0x6c5+k, 0x8ef+13*k, 0x181a+13*k)):
                            targets[rid] = doc.icons[4*k+j]['payload']
                        counts['exact_icons'] += 3
                    else:
                        targets[0x13a3+k] = doc.icons[4*k+3]['payload']
                        counts['exact_icons'] += 1
                elif group == 0:
                    targets[0x6c5+k] = doc.icons[k*2]['payload']
                    targets[0x8ef+13*k] = doc.icons[k*2+1]['payload']
                    targets[0x181a+13*k] = f0_encode_literal(resized(doc.icons[k*2+1]['raw']))
                    counts['exact_icons'] += 2; counts['derived_icons'] += 1
                else:
                    targets[0x13a3+k] = f0_encode_literal(resized(doc.icons[k*2]['raw']))
                    counts['derived_icons'] += 1
            assert old.keys() == new.keys()
            for i, rec in new.items():
                assert rec['payload'] == targets.get(i, old[i]['payload'])
                assert rec['width'] == old[i]['width'] and rec['height'] == old[i]['height']
                if i in targets:
                    raw_size = 5600 if rec['width']==70 else 3840
                    assert len(f0_decode(rec['payload'],raw_size)) == raw_size
    return counts

class Core:
    def __init__(self, library):
        self.lib = ctypes.CDLL(str(library))
        for name, types in {'sync_validate':[ctypes.c_char_p,ctypes.c_uint],
            'sync_crc':[ctypes.c_char_p,ctypes.c_ulong],
            'sync_decode':[ctypes.c_char_p,ctypes.c_uint,ctypes.c_void_p,ctypes.c_uint],
            'sync_bank':[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_char_p,ctypes.c_uint],
            'sync_names':[ctypes.c_void_p,ctypes.c_uint,ctypes.c_uint,ctypes.c_char_p],
            'sync_cp':[ctypes.c_void_p,ctypes.c_uint,ctypes.c_char_p]}.items():
            getattr(self.lib,name).argtypes = types
        self.lib.sync_crc.restype = ctypes.c_uint
    def transform(self, path, data, raw_bin):
        out = ctypes.create_string_buffer(len(data)+200000)
        out[:len(data)] = data
        if path.endswith('cpapp-b.bin'): n = self.lib.sync_cp(out,len(data),raw_bin)
        elif '/string_' in path: n = self.lib.sync_names(out,len(data),len(out),raw_bin)
        else: n = self.lib.sync_bank(out,len(data),len(out),raw_bin,u16(data,10))
        if n < 0: raise ValueError((path,n))
        return out.raw[:n]
