#!/usr/bin/env python3
"""A7CR6.BIN reader / writer.

Format reverse-engineered from appFw.so's embedded module "A7C2H001A7CRIC01"
(VA 0x3e902f8..0x3e958xx, entry 0x3e90310).  Every constant below is backed by
an instruction address in research/sd-lut/2.47/upstream/FORMAT.md; the round-trip
test at the bottom of this file reproduces the supplied A7CR6.BIN byte for
byte.

File layout (total 83802 = 0x1475a bytes, size is fixed and enforced):
    0x00000  struct A7CR6Hdr   (64 B)
    0x00040  6 x 1215 B  look correction tables  (slot 1..6)
    0x01cba  struct A7NMHdr + names
    0x01e46  struct A7ICHdr + 12 icon records + 12 icon payloads
    0x14756  u32 crc32 of 0x1e46..0x14756

No camera I/O, no firmware writes: pure bytes in / bytes out.
"""
from __future__ import annotations

import struct
import zlib

# ---------------------------------------------------------------- constants
MAGIC = b"A7CR6\x00\x00\x00"
FILE_SIZE = 83802                      # 0x1475a   checked at 0x3e90550
HDR_SIZE = 0x40                        # slots start at 0x40 (0x3e91634 mov w14,#0x40)
SLOT_COUNT = 6                         # 0x3e90520 / 0x3e90534
SLOT_BYTES = 1215                      # 0x4bf      (0x3e90540)
TABLE_BYTES = SLOT_BYTES               # one slot = one 1215 B look table

A7NM_OFF = 0x1cba                      # 0x40 + 6*1215
A7NM_MAGIC = b"A7NM"
A7NM_VERSION = 2
NAME_LEN = 32                          # 12 names x 32 B
NAME_COUNT = 12                        # 6 long names + 6 short codes
A7NM_BODY = 8 + NAME_COUNT * NAME_LEN  # 392 = 0x188  (0x3e916fc cmp x11,#0x188)
A7NM_CRC_OFF = A7NM_OFF + A7NM_BODY    # 0x1e42

A7IC_OFF = A7NM_CRC_OFF + 4            # 0x1e46
A7IC_MAGIC = b"A7IC"
A7IC_VERSION = 2                       # 0x3e91b10
A7IC_COUNT = 12                        # 0x3e91b24
A7IC_REC = 28                          # 0x1c       (0x3e91d84 mov w13,#0x1c)
A7IC_DIR_OFF = A7IC_OFF + 16           # 0x1e56     (0x3e91d8c mov w14,#0x1e56)
PAYLOAD_BYTES = 6308                   # 0x18a4     (0x3e91d90 mov w15,#0x18a4)
DATA_OFF = A7IC_DIR_OFF + A7IC_COUNT * A7IC_REC   # 0x1fa6 (0x3e91d9c mov w17,#0x1fa6)
A7IC_CRC_OFF = FILE_SIZE - 4           # 0x14756
A7IC_CRC_LEN = A7IC_CRC_OFF - A7IC_OFF  # 76048 = 0x12910 (0x3e91b5c mov w14,#0x1e46)

# A7IC icon record: image-id table is fully determined by the slot number.
#   0x3e91ddc..0x3e91dfc  even i: id == 0x020006c5 + i//2
#                         odd  i: id == 0x020008ef + 13*(i//2)
ICON_ID_UNSEL = 0x020006C5             # + slot-1
ICON_ID_SEL_BASE = 0x020008EF          # + 13*(slot-1)
ICON_ID_SEL_STRIDE = 13
VARIANT = (0, 3)                       # even record -> 0, odd record -> 3
NAME_MIN, NAME_MAX = 1, 31             # 0x3e91a08 / 0x3e919fc
CODE_MIN, CODE_MAX = 2, 4              # 0x3e91a70..0x3e91a78

# look table geometry: 3 planes x 405 nodes, 5 x 9 x 9 grid, signed 7 bit
PLANE_BYTES = 405                      # 3*405 = 1215
GRID = (5, 9, 9)
COEF_MIN, COEF_MAX = -64, 63           # 0x3e91638 sub #0x40 / tbz #7


class FormatError(ValueError):
    pass


# ------------------------------------------------------------- basic helpers
def _u32(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def _crc(buf):
    return zlib.crc32(buf) & 0xFFFFFFFF


def _cstr(raw):
    end = raw.find(b"\x00")
    if end < 0 or any(raw[end:]):
        raise FormatError("name/code must be NUL-terminated with zero padding")
    try:
        return raw[:end].decode("ascii", "strict")
    except UnicodeDecodeError as exc:
        raise FormatError("name/code must be ASCII") from exc


# ------------------------------------------------------------------ look LUT
def table_decode(raw: bytes):
    """1215 B -> [(405 int), (405 int), (405 int)]  (R, G, B planes).

    A7CR6 stores signed 7-bit corrections; every byte must be a valid
    sign-extended 7-bit value (0x00..0x3f or 0xc0..0xff) - that is exactly the
    per-byte gate at 0x3e91638.
    """
    if len(raw) != TABLE_BYTES:
        raise FormatError("look table must be %d bytes" % TABLE_BYTES)
    bad = [i for i, b in enumerate(raw) if (b & 0xC0) not in (0x00, 0xC0)]
    if bad:
        raise FormatError("look table byte %d (0x%02x) is not a signed 7-bit value"
                          % (bad[0], raw[bad[0]]))
    return [list(struct.unpack_from("<405b", raw, p * PLANE_BYTES)) for p in range(3)]


def table_encode(planes) -> bytes:
    """[(405 int),(405 int),(405 int)] -> 1215 B, range checked."""
    if len(planes) != 3 or any(len(p) != PLANE_BYTES for p in planes):
        raise FormatError("look table needs 3 planes of %d values" % PLANE_BYTES)
    out = bytearray()
    for plane in planes:
        for v in plane:
            if not (COEF_MIN <= v <= COEF_MAX):
                raise FormatError("coefficient %r outside %d..%d" % (v, COEF_MIN, COEF_MAX))
        out += struct.pack("<405b", *plane)
    return bytes(out)


def table_node(x, y, z):
    """Legacy grid index; physical axis meanings remain unverified."""
    if not (0 <= x < 9 and 0 <= y < 5 and 0 <= z < 9):
        raise FormatError("grid coordinate outside 9 x 5 x 9")
    return y * 81 + x * 9 + z


def fnv1a32(raw: bytes) -> int:
    """FNV-1a 32 used by the camera for cpapp-b.bin 0x8008 (and by A7CRIC01)."""
    h = 0x811C9DC5
    for b in raw:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


# -------------------------------------------------------- A7IC icon (F0/LZ)
_LZ_LEN = tuple(range(3, 17)) + (32, 64)


def f0_decode(enc: bytes, decoded_bytes: int = 5600) -> bytes:
    """Decode the camera's F0/LZ page codec used for 70x35 UXC icons.

    Mirrors looktool.menuicons.decode; a page is  up to 4096 decoded bytes:
    0xf0, then [flags byte][8 tokens]; token bit 0 = literal byte, bit 1 =
    (a,b) back-reference distance=((a&15)<<8)|b, length=_LZ_LEN[a>>4];
    (a,b)==(0,0) terminates the page.
    """
    out = bytearray()
    at = 0
    for start in range(0, decoded_bytes, 4096):
        count = min(4096, decoded_bytes - start)
        if at >= len(enc) or enc[at] != 0xF0:
            raise FormatError("icon payload: missing 0xf0 page header at %d" % at)
        at += 1
        page = bytearray()
        done = False
        while not done:
            if at >= len(enc):
                raise FormatError("icon payload: truncated flags")
            flags = enc[at]
            at += 1
            for bit in range(8):
                if flags >> bit & 1:
                    if at + 2 > len(enc):
                        raise FormatError("icon payload: truncated token")
                    a, b = enc[at], enc[at + 1]
                    at += 2
                    if a == 0 and b == 0:
                        done = True
                        break
                    dist = ((a & 15) << 8) | b
                    size = _LZ_LEN[a >> 4]
                    if not 0 < dist <= len(page) or len(page) + size > count:
                        raise FormatError("icon payload: bad back-reference")
                    for _ in range(size):
                        page.append(page[-dist])
                else:
                    if at >= len(enc) or len(page) >= count:
                        raise FormatError("icon payload: truncated or oversized literal")
                    page.append(enc[at])
                    at += 1
        if len(page) != count:
            raise FormatError("icon payload: page decoded to %d of %d" % (len(page), count))
        out += page
    if at != len(enc):
        raise FormatError("icon payload: %d trailing bytes" % (len(enc) - at))
    return bytes(out)


def f0_encode_literal(raw: bytes) -> bytes:
    """Emit a literal-only F0 stream.  5600 decoded bytes -> exactly 6308 bytes,
    which is what the camera demands (record +4 must be 0x18a4)."""
    out = bytearray()
    for start in range(0, len(raw), 4096):
        page = raw[start:start + 4096]
        out.append(0xF0)
        full, rest = divmod(len(page), 8)
        for g in range(full):
            out.append(0x00)
            out += page[g * 8:g * 8 + 8]
        out.append(1 << rest)          # bit `rest` = terminator, lower bits = literals
        out += page[full * 8:]
        out += b"\x00\x00"             # (a,b)==(0,0) closes the page
    return bytes(out)


ICON_W, ICON_H, ICON_STRIDE = 70, 35, 80   # stride in u16 pixels -> 35*80*2 = 5600
ICON_RAW = ICON_H * ICON_STRIDE * 2


def icon_pixels_to_raw(pixels) -> bytes:
    """pixels[y][x] = u16 word (R<<12|G<<8|B<<4|A) -> 5600 B stride-80 raster."""
    if len(pixels) != ICON_H or any(len(r) != ICON_STRIDE for r in pixels):
        raise FormatError("icon raster must be %d rows x %d px" % (ICON_H, ICON_STRIDE))
    return b"".join(struct.pack("<%dH" % ICON_STRIDE, *row) for row in pixels)


def icon_raw_to_pixels(raw: bytes):
    if len(raw) != ICON_RAW:
        raise FormatError("icon raster must be %d bytes" % ICON_RAW)
    return [list(struct.unpack_from("<%dH" % ICON_STRIDE, raw, y * ICON_STRIDE * 2))
            for y in range(ICON_H)]


def icon_blank_raw(alpha=0) -> bytes:
    return struct.pack("<H", alpha & 0xF) * (ICON_H * ICON_STRIDE)


# --------------------------------------------------------------------- parse
class A7CR6:
    __slots__ = ("raw", "long_names", "short_codes", "tables", "icons")

    def __init__(self):
        self.raw = b""
        self.long_names = []       # 6 strings, slot 1..6
        self.short_codes = []      # 6 strings, slot 1..6
        self.tables = []           # 6 x (b'..1215', decoded planes)
        self.icons = []            # 12 dicts as stored

    # ---- parse
    @classmethod
    def parse(cls, data: bytes):
        if len(data) != FILE_SIZE:
            raise FormatError("size %d != %d" % (len(data), FILE_SIZE))
        self = cls()
        self.raw = data
        if data[:8] != MAGIC:
            raise FormatError("magic %r" % data[:8])
        if _u32(data, 0x08) != SLOT_COUNT:
            raise FormatError("u32@0x08 != 6")
        if _u32(data, 0x0C) != SLOT_COUNT:
            raise FormatError("u32@0x0c != 6")
        if _u32(data, 0x10) != SLOT_BYTES:
            raise FormatError("u32@0x10 != 1215")
        if _u32(data, 0x14) != FILE_SIZE:
            raise FormatError("u32@0x14 != filesize")
        if _u32(data, 0x18) != _crc(data[:24]):
            raise FormatError("header crc32 mismatch")
        if any(data[0x1C:0x40]):
            raise FormatError("reserved 0x1c..0x3f not zero")
        self.tables = [(data[HDR_SIZE + i * SLOT_BYTES:HDR_SIZE + (i + 1) * SLOT_BYTES],
                        None) for i in range(SLOT_COUNT)]
        self.tables = [(raw, table_decode(raw)) for raw, _ in self.tables]

        if data[A7NM_OFF:A7NM_OFF + 4] != A7NM_MAGIC:
            raise FormatError("A7NM magic")
        if _u32(data, A7NM_OFF + 4) != A7NM_VERSION:
            raise FormatError("A7NM version")
        if _u32(data, A7NM_CRC_OFF) != _crc(data[A7NM_OFF:A7NM_CRC_OFF]):
            raise FormatError("A7NM crc")
        names = []
        for i in range(NAME_COUNT):
            at = A7NM_OFF + 8 + i * NAME_LEN
            names.append(_cstr(data[at:at + NAME_LEN]))
        self.long_names, self.short_codes = names[:6], names[6:]
        for name in self.long_names:
            if not 1 <= len(name) <= 31 or any(not 32 <= ord(c) < 127 for c in name):
                raise FormatError("invalid long name")
        for code in self.short_codes:
            if not CODE_MIN <= len(code) <= CODE_MAX or any(
                    not ("0" <= c <= "9" or "A" <= c <= "Z") for c in code):
                raise FormatError("invalid short code")

        if data[A7IC_OFF:A7IC_OFF + 4] != A7IC_MAGIC:
            raise FormatError("A7IC magic")
        if _u32(data, A7IC_OFF + 4) != A7IC_VERSION:
            raise FormatError("A7IC version")
        if _u32(data, A7IC_OFF + 8) != A7IC_COUNT:
            raise FormatError("A7IC count")
        if _u32(data, A7IC_OFF + 12) != PAYLOAD_BYTES:
            raise FormatError("A7IC record size")
        if _u32(data, A7IC_CRC_OFF) != _crc(data[A7IC_OFF:A7IC_CRC_OFF]):
            raise FormatError("A7IC crc")
        for i in range(A7IC_COUNT):
            at = A7IC_DIR_OFF + i * A7IC_REC
            iid, size, crc, zero, variant = struct.unpack_from("<5I", data, at)
            code = _cstr(data[at + 20:at + 28])
            slot = i // 2 + 1
            if code != self.short_codes[slot - 1]:
                raise FormatError("A7IC code does not match A7NM slot code")
            want_id = (ICON_ID_UNSEL + slot - 1 if i % 2 == 0
                       else ICON_ID_SEL_BASE + ICON_ID_SEL_STRIDE * (slot - 1))
            if iid != want_id:
                raise FormatError("A7IC[%d] id 0x%08x != 0x%08x" % (i, iid, want_id))
            if size != PAYLOAD_BYTES:
                raise FormatError("A7IC[%d] size %d" % (i, size))
            if zero != 0:
                raise FormatError("A7IC[%d] +12 must be 0" % i)
            if variant != VARIANT[i % 2]:
                raise FormatError("A7IC[%d] variant %d" % (i, variant))
            payload = data[DATA_OFF + i * PAYLOAD_BYTES:DATA_OFF + (i + 1) * PAYLOAD_BYTES]
            if crc != _crc(payload):
                raise FormatError("A7IC[%d] payload crc" % i)
            self.icons.append(dict(index=iid, slot=slot, selected=(i % 2 == 1),
                                   code=code, variant=variant, crc=crc,
                                   payload=payload, raw=f0_decode(payload)))
        return self

    @classmethod
    def load(cls, path):
        with open(path, "rb") as fh:
            return cls.parse(fh.read())

    # ---- convenience
    def slot_view(self, slot):
        """slot 1..6 -> dict with its long name, short code, look table and icons."""
        k = slot - 1
        return dict(slot=slot,
                    name=self.long_names[k],
                    code=self.short_codes[k],
                    table_raw=self.tables[k][0],
                    table=self.tables[k][1],
                    icon_unselected=self.icons[2 * k],
                    icon_selected=self.icons[2 * k + 1])

    def report(self):
        lines = ["A7CR6.BIN  %d bytes  (0x%x)" % (len(self.raw), len(self.raw)),
                 "  header crc32=0x%08x  a7nm crc32=0x%08x  a7ic crc32=0x%08x"
                 % (_u32(self.raw, 0x18), _u32(self.raw, A7NM_CRC_OFF), _u32(self.raw, A7IC_CRC_OFF))]
        for k in range(SLOT_COUNT):
            v = self.slot_view(k + 1)
            lines.append("  slot %d  code=%-4s name=%-30s table@0x%05x  cpapp-fnv=0x%08x"
                         % (k + 1, v["code"], v["name"], HDR_SIZE + k * SLOT_BYTES,
                            fnv1a32(v["table_raw"])))
            lines.append("           icons: unselected id=0x%08x selected id=0x%08x  "
                         "(payload %d B, 70x35 F0 icons)"
                         % (v["icon_unselected"]["index"], v["icon_selected"]["index"],
                            PAYLOAD_BYTES))
        return "\n".join(lines)


# --------------------------------------------------------------------- build
def build(slots, *, a7nm_version=A7NM_VERSION, a7ic_version=A7IC_VERSION) -> bytes:
    """Assemble an A7CR6.BIN.

    slots: list of 6 dicts with keys
        name        str  1..31 printable ASCII          -> A7NM long name
        code        str  2..4  of [A-Z0-9]              -> A7NM short code
        table       bytes 1215  (or planes=[r,g,b])
        icon_unsel  bytes 5600 raw raster 70x35 stride 80 u16   (optional)
        icon_sel    bytes 5600 raw raster                (optional)
    Missing icons are filled with a fully transparent raster so the container
    stays structurally valid (the camera always wants 12 icon slots).
    """
    if len(slots) != SLOT_COUNT:
        raise FormatError("need exactly 6 slots")
    names = []
    for s in slots:
        name, code = s["name"], s["code"]
        if not 1 <= len(name) <= 31 or any(not 32 <= ord(c) < 127 for c in name):
            raise FormatError("bad long name %r" % name)
        # 0x3e91a70 sub w17,w15(-5),w0(-len); cmn w17,#3 -> len-5 must wrap,
        # i.e. len in 2..4; chars gated to [A-Z0-9] at 0x3e91a88
        if not CODE_MIN <= len(code) <= CODE_MAX or any(
                not ("0" <= c <= "9" or "A" <= c <= "Z") for c in code):
            raise FormatError("bad short code %r (must be %d..%d of [A-Z0-9])"
                              % (code, CODE_MIN, CODE_MAX))
        names.append(name)
    for s in slots:
        names.append(s["code"])

    out = bytearray()
    # 0x00 header: crc only over the first 24 bytes, so zero the rest first
    out += MAGIC + struct.pack("<5I", SLOT_COUNT, SLOT_COUNT, SLOT_BYTES, FILE_SIZE, 0)
    out += bytes(0x40 - len(out))
    struct.pack_into("<I", out, 0x18, _crc(bytes(out[:24])))

    for s in slots:
        raw = s.get("table")
        if raw is None:
            raw = table_encode(s["planes"])
        table_decode(raw)
        out += raw
    assert len(out) == A7NM_OFF

    a7nm = bytearray(A7NM_MAGIC + struct.pack("<I", a7nm_version))
    for text in names:
        enc = text.encode("ascii")
        a7nm += enc + bytes(NAME_LEN - len(enc))
    assert len(a7nm) == A7NM_BODY
    out += a7nm + struct.pack("<I", _crc(bytes(a7nm)))
    assert len(out) == A7IC_OFF

    icon_blobs = []
    for k, s in enumerate(slots):
        for selected, key in ((False, "icon_unsel"), (True, "icon_sel")):
            raw = s.get(key)
            if raw is None:
                raw = bytes(ICON_RAW)
            if len(raw) != ICON_RAW:
                raise FormatError("icon raster must be %d bytes" % ICON_RAW)
            payload = f0_encode_literal(raw)
            if len(payload) != PAYLOAD_BYTES:
                raise FormatError("icon payload %d != %d" % (len(payload), PAYLOAD_BYTES))
            if f0_decode(payload) != raw:
                raise FormatError("icon codec round-trip failed")
            icon_blobs.append((k + 1, selected, payload))

    a7ic = bytearray(A7IC_MAGIC + struct.pack("<III", a7ic_version, A7IC_COUNT, PAYLOAD_BYTES))
    for k, selected, payload in icon_blobs:
        iid = (ICON_ID_SEL_BASE + ICON_ID_SEL_STRIDE * (k - 1) if selected
               else ICON_ID_UNSEL + k - 1)
        code = slots[k - 1]["code"].encode("ascii")
        a7ic += struct.pack("<5I", iid, PAYLOAD_BYTES, _crc(payload), 0,
                            VARIANT[1 if selected else 0])
        a7ic += code + bytes(8 - len(code))
    assert len(a7ic) == DATA_OFF - A7IC_OFF
    for _, _, payload in icon_blobs:
        a7ic += payload
    assert len(a7ic) == A7IC_CRC_LEN
    out += a7ic + struct.pack("<I", _crc(bytes(a7ic)))
    assert len(out) == FILE_SIZE
    return bytes(out)


def cpapp_prefix(slots) -> bytes:
    """32-byte 'A7L6' prefix that the camera keeps in /cp/cpapp-b.bin@0x8000
    (informational: A7CR6.BIN itself does not carry it; the plugin rebuilds it
    with FNV-1a hashes at install time)."""
    tables = [s["table"] if s.get("table") is not None else table_encode(s["planes"])
              for s in slots]
    return struct.pack("<8I", 0x364C3741, 0x10006, *[fnv1a32(t) for t in tables])


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        raise SystemExit("usage: a7cr6.py A7CR6.BIN")
    doc = A7CR6.load(sys.argv[1])
    print(doc.report())
    again = build([dict(name=doc.long_names[k], code=doc.short_codes[k],
                        table=doc.tables[k][0],
                        icon_unsel=doc.icons[2 * k]["raw"],
                        icon_sel=doc.icons[2 * k + 1]["raw"]) for k in range(6)])
    print("round-trip identical:", again == doc.raw)
