#!/usr/bin/env python3
"""Disassemble A7CR cpapp-b.bin around a VA (Thumb-2) or print raw hex.

usage: cpdis.py <bin> <va> [--before N] [--count N] [--hex N] [--bl]
VA is the CP virtual address (file offset = VA - 0x108000).
--bl  decode the single Thumb-2 BL (T1) at <va> and print its target.
"""
import sys
import struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_LITTLE_ENDIAN

BASE = 0x108000


def decode_bl(data, va):
    """Decode Thumb-2 BL (T1) at VA; return target VA."""
    off = va - BASE
    h1, h2 = struct.unpack_from('<HH', data, off)
    assert (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) == 0xD000, (hex(h1), hex(h2))
    S = (h1 >> 10) & 1
    imm10 = h1 & 0x3FF
    J1 = (h2 >> 13) & 1
    J2 = (h2 >> 11) & 1
    imm11 = h2 & 0x7FF
    I1 = (~(J1 ^ S)) & 1
    I2 = (~(J2 ^ S)) & 1
    imm = (S << 24) | (I1 << 23) | (I2 << 22) | (imm10 << 12) | (imm11 << 1)
    if S:
        imm -= 1 << 25
    return va + 4 + imm


def main():
    path = sys.argv[1]
    va = int(sys.argv[2], 0)
    args = sys.argv[3:]
    before = int(args[args.index('--before') + 1], 0) if '--before' in args else 0
    count = int(args[args.index('--count') + 1], 0) if '--count' in args else 24
    hexn = int(args[args.index('--hex') + 1], 0) if '--hex' in args else -1
    data = open(path, 'rb').read()
    if '--bl' in args:
        print('BL at 0x%x -> 0x%x' % (va, decode_bl(data, va)))
        return
    start = va - BASE - before
    if hexn >= 0:
        chunk = data[start:start + hexn]
        for i in range(0, len(chunk), 16):
            row = chunk[i:i + 16]
            print('%08x  %-48s %s' % (BASE + start + i, ' '.join('%02x' % b for b in row),
                                      ''.join(chr(b) if 32 <= b < 127 else '.' for b in row)))
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN)
    off = start
    n = 0
    while n < count and off < len(data):
        produced = False
        for ins in md.disasm(data[off:off + 64], BASE + off):
            print(('%08x  %-10s %s %s' % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str)).rstrip())
            n += 1
            off = ins.address + ins.size - BASE
            produced = True
            if n >= count:
                break
        if not produced:
            print('%08x  <undecodable> %s' % (BASE + off, data[off:off + 4].hex()))
            break


if __name__ == '__main__':
    main()
