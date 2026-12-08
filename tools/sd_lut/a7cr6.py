#!/usr/bin/env python3
"""Strict A7CR6.BIN v6/v7 reader and writer; no camera or filesystem writes.

Both formats contain six 1215-byte tables and the same A7NM v2 names. V6
(83802 bytes) carries A7IC v2 with 12 large icons; v7 (136026 bytes) carries
A7IC v3 with 24 icons, including explicit compact and portrait assets.
The header field at +8 is the format discriminator, not the slot count.
Legacy constants and build()'s v6 default remain compatible with 2.47/2.48.
"""
from __future__ import annotations

import struct
import zlib

# ---------------------------------------------------------------- constants
MAGIC = b"A7CR6\x00\x00\x00"
FILE_SIZE_V7 = 136026
MAX_BIN_SIZE = FILE_SIZE_V7
FILE_SIZES = {6: 83802, 7: FILE_SIZE_V7}
FILE_SIZE = 83802                      # legacy v6 size
BIN_SIZE = FILE_SIZE                   # same spelling as the C core
BIN_SIZE_V7 = FILE_SIZE_V7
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
ICON_ID_COMPACT = 0x0200181A
ICON_ID_PORTRAIT = 0x020033A3
VIEWS = ("normal", "selected", "compact", "portrait")
VIEW_KEYS = ("icon_unsel", "icon_sel", "icon_compact", "icon_portrait")
SMALL_W, SMALL_H, SMALL_STRIDE = 58, 30, 64
SMALL_RAW, SMALL_PAYLOAD_BYTES = 3840, 4324
DATA_OFF_V7 = A7IC_DIR_OFF + 24 * A7IC_REC
VARIANTS = (0, 3, 2, 1)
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


def compact_raw(raw: bytes) -> bytes:
    """V6 fallback: deterministic nearest-neighbor 70x35 -> 58x30, stride 64."""
    if len(raw) != ICON_RAW:
        raise FormatError("large icon raster must be %d bytes" % ICON_RAW)
    out = bytearray(SMALL_RAW)
    for y in range(SMALL_H):
        for x in range(SMALL_W):
            src = ((y * ICON_H // SMALL_H) * ICON_STRIDE + x * ICON_W // SMALL_W) * 2
            dst = (y * SMALL_STRIDE + x) * 2
            out[dst:dst + 2] = raw[src:src + 2]
    return bytes(out)


def _icon_spec(slot, view):
    k = slot - 1
    index = (ICON_ID_UNSEL + k, ICON_ID_SEL_BASE + 13 * k,
             ICON_ID_COMPACT + 13 * k, ICON_ID_PORTRAIT + k)[view]
    return dict(index=index, slot=slot, selected=(view == 1), view=VIEWS[view],
                image_bank=int(view == 3), variant=VARIANTS[view],
                width=ICON_W if view < 2 else SMALL_W,
                height=ICON_H if view < 2 else SMALL_H,
                stride=ICON_STRIDE if view < 2 else SMALL_STRIDE)


# --------------------------------------------------------------------- parse
class A7CR6:
    __slots__ = ("raw", "format_version", "long_names", "short_codes", "tables", "icons")

    def __init__(self):
        self.raw = b""
        self.format_version = 6
        self.long_names = []
        self.short_codes = []
        self.tables = []
        self.icons = []  # Physical records: 12 for v6, 24 for v7.

    @classmethod
    def parse(cls, data: bytes):
        if len(data) not in FILE_SIZES.values():
            raise FormatError("size %d is not a supported fixed BIN size (83802 or 136026)" % len(data))
        self = cls()
        self.raw = data = bytes(data)
        if data[:8] != MAGIC:
            raise FormatError("magic %r" % data[:8])
        version = _u32(data, 8)
        if version not in FILE_SIZES or FILE_SIZES[version] != len(data):
            raise FormatError("format version / fixed size mismatch")
        self.format_version = version
        per_slot = 2 if version == 6 else 4
        count = SLOT_COUNT * per_slot
        a7ic_version = 2 if version == 6 else 3
        payload_at = A7IC_DIR_OFF + count * A7IC_REC
        crc_at = len(data) - 4
        if _u32(data, 0x0c) != SLOT_COUNT:
            raise FormatError("u32@0x0c != 6")
        if _u32(data, 0x10) != SLOT_BYTES:
            raise FormatError("u32@0x10 != 1215")
        if _u32(data, 0x14) != len(data):
            raise FormatError("u32@0x14 != filesize")
        if _u32(data, 0x18) != _crc(data[:24]):
            raise FormatError("header crc32 mismatch")
        if any(data[0x1c:0x40]):
            raise FormatError("reserved 0x1c..0x3f not zero")
        for i in range(SLOT_COUNT):
            raw = data[HDR_SIZE + i * SLOT_BYTES:HDR_SIZE + (i + 1) * SLOT_BYTES]
            self.tables.append((raw, table_decode(raw)))
        if data[A7NM_OFF:A7NM_OFF + 4] != A7NM_MAGIC:
            raise FormatError("A7NM magic")
        if _u32(data, A7NM_OFF + 4) != A7NM_VERSION:
            raise FormatError("A7NM version")
        if _u32(data, A7NM_CRC_OFF) != _crc(data[A7NM_OFF:A7NM_CRC_OFF]):
            raise FormatError("A7NM crc")
        names = [_cstr(data[A7NM_OFF + 8 + i * NAME_LEN:A7NM_OFF + 8 + (i + 1) * NAME_LEN])
                 for i in range(NAME_COUNT)]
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
        if _u32(data, A7IC_OFF + 4) != a7ic_version:
            raise FormatError("A7IC version")
        if _u32(data, A7IC_OFF + 8) != count:
            raise FormatError("A7IC count")
        if _u32(data, A7IC_OFF + 12) != PAYLOAD_BYTES:
            raise FormatError("A7IC large payload size")
        if _u32(data, crc_at) != _crc(data[A7IC_OFF:crc_at]):
            raise FormatError("A7IC crc")
        for i in range(count):
            at = A7IC_DIR_OFF + i * A7IC_REC
            iid, size, checksum, bank, variant = struct.unpack_from("<5I", data, at)
            code = _cstr(data[at + 20:at + 28])
            slot, view = i // per_slot + 1, i % per_slot
            icon = _icon_spec(slot, view)
            wanted_size = PAYLOAD_BYTES if view < 2 else SMALL_PAYLOAD_BYTES
            if code != self.short_codes[slot - 1]:
                raise FormatError("A7IC code does not match A7NM slot code")
            if iid != icon['index']:
                raise FormatError("A7IC[%d] id 0x%08x != 0x%08x" % (i, iid, icon['index']))
            if size != wanted_size:
                raise FormatError("A7IC[%d] size %d" % (i, size))
            if bank != icon['image_bank']:
                raise FormatError("A7IC[%d] image bank %d" % (i, bank))
            if variant != icon['variant']:
                raise FormatError("A7IC[%d] variant %d" % (i, variant))
            if size > crc_at - payload_at:
                raise FormatError("A7IC payload exceeds file bounds")
            payload = data[payload_at:payload_at + size]
            if checksum != _crc(payload):
                raise FormatError("A7IC[%d] payload crc" % i)
            decoded = f0_decode(payload, ICON_RAW if view < 2 else SMALL_RAW)
            icon.update(code=code, crc=checksum, payload=payload, raw=decoded,
                        payload_offset=payload_at, derived=False)
            self.icons.append(icon)
            payload_at += size
        if payload_at != crc_at:
            raise FormatError("A7IC trailing bytes")
        return self

    @classmethod
    def load(cls, path):
        with open(path, "rb") as fh:
            return cls.parse(fh.read(MAX_BIN_SIZE + 1))

    def icon_for(self, slot, view):
        """One logical view. V6 small views are explicitly marked derived=True.

        selected is the legacy ordinary-selected-view boolean; use view and
        image_bank to distinguish all four views, not selected alone.
        """
        if slot not in range(1, 7) or view not in VIEWS:
            raise FormatError("slot must be 1..6 and view one of %s" % (VIEWS,))
        i = VIEWS.index(view)
        per_slot = 2 if self.format_version == 6 else 4
        if i < per_slot:
            return self.icons[(slot - 1) * per_slot + i]
        source = self.icons[(slot - 1) * 2 + (i == 2)]
        raw = compact_raw(source['raw'])
        payload = f0_encode_literal(raw)
        icon = _icon_spec(slot, i)
        icon.update(code=self.short_codes[slot - 1], raw=raw, payload=payload,
                    crc=_crc(payload), payload_offset=None, derived=True)
        return icon

    def to_slots(self):
        """Builder input, including derived v6 small views for explicit promotion."""
        return [dict(name=self.long_names[k], code=self.short_codes[k],
                     table=self.tables[k][0],
                     **{key: self.icon_for(k + 1, view)['raw']
                        for key, view in zip(VIEW_KEYS, VIEWS)}) for k in range(6)]

    def slot_view(self, slot):
        k = slot - 1
        normal, selected = self.icon_for(slot, 'normal'), self.icon_for(slot, 'selected')
        return dict(slot=slot, name=self.long_names[k], code=self.short_codes[k],
                    table_raw=self.tables[k][0], table=self.tables[k][1],
                    icon_unselected=normal, icon_selected=selected,
                    icon_compact=self.icon_for(slot, 'compact'),
                    icon_portrait=self.icon_for(slot, 'portrait'))

    def report(self):
        lines = ["A7CR6.BIN v%d  %d bytes  (0x%x)" % (self.format_version, len(self.raw), len(self.raw)),
                 "  header crc32=0x%08x  a7nm crc32=0x%08x  a7ic crc32=0x%08x"
                 % (_u32(self.raw, 0x18), _u32(self.raw, A7NM_CRC_OFF), _u32(self.raw, len(self.raw) - 4))]
        for k in range(SLOT_COUNT):
            lines.append("  slot %d  code=%-4s name=%-30s table@0x%05x  cpapp-fnv=0x%08x"
                         % (k + 1, self.short_codes[k], self.long_names[k], HDR_SIZE + k * SLOT_BYTES,
                            fnv1a32(self.tables[k][0])))
            for view in VIEWS:
                icon = self.icon_for(k + 1, view)
                lines.append("           %-8s id=0x%08x bank=%d %dx%d %s"
                             % (view, icon['index'], icon['image_bank'], icon['width'], icon['height'],
                                'derived from large view' if icon['derived'] else 'stored asset'))
        return "\n".join(lines)


# --------------------------------------------------------------------- build
def build(slots, *, format_version=6, a7nm_version=A7NM_VERSION, a7ic_version=None) -> bytes:
    """Assemble exactly six slots. Default v6 API and bytes remain unchanged.

    Each slot has name, code, table (1215 bytes) or planes, icon_unsel and
    icon_sel (5600-byte RGBA4444LE, 70x35 with stride 80). In v6, omitted large
    icons retain the legacy transparent default. V7 requires all four explicit
    assets, adding icon_compact and icon_portrait (3840 bytes, 58x30 stride 64).
    No image OCR, color-brand inference or LUT semantic validation is implied.
    """
    if type(format_version) is not int or format_version not in FILE_SIZES:
        raise FormatError("format_version must be 6 or 7")
    wanted_ic = 2 if format_version == 6 else 3
    if a7ic_version is None:
        a7ic_version = wanted_ic
    if a7nm_version != A7NM_VERSION or a7ic_version != wanted_ic:
        raise FormatError("unsupported A7NM/A7IC version for format")
    if len(slots) != SLOT_COUNT:
        raise FormatError("need exactly 6 slots")
    names = []
    for s in slots:
        name, code = s['name'], s['code']
        if not 1 <= len(name) <= 31 or any(not 32 <= ord(c) < 127 for c in name):
            raise FormatError("bad long name %r" % name)
        if not CODE_MIN <= len(code) <= CODE_MAX or any(
                not ("0" <= c <= "9" or "A" <= c <= "Z") for c in code):
            raise FormatError("bad short code %r (must be %d..%d of [A-Z0-9])" % (code, CODE_MIN, CODE_MAX))
        names.append(name)
    names.extend(s['code'] for s in slots)
    file_size = FILE_SIZES[format_version]
    out = bytearray(MAGIC + struct.pack('<5I', format_version, SLOT_COUNT, SLOT_BYTES, file_size, 0))
    out += bytes(HDR_SIZE - len(out))
    struct.pack_into('<I', out, 24, _crc(out[:24]))
    for s in slots:
        raw = s.get('table')
        if raw is None:
            raw = table_encode(s['planes'])
        table_decode(raw)
        out += raw
    a7nm = bytearray(A7NM_MAGIC + struct.pack('<I', a7nm_version))
    for text in names:
        enc = text.encode('ascii')
        a7nm += enc + bytes(NAME_LEN - len(enc))
    out += a7nm + struct.pack('<I', _crc(a7nm))
    per_slot = 2 if format_version == 6 else 4
    blobs = []
    for k, s in enumerate(slots):
        for view, key in enumerate(VIEW_KEYS[:per_slot]):
            size = ICON_RAW if view < 2 else SMALL_RAW
            raw = s.get(key)
            if raw is None:
                if format_version == 7:
                    raise FormatError("v7 slot %d requires explicit %s" % (k + 1, key))
                raw = bytes(size)
            if len(raw) != size:
                raise FormatError("%s raster must be %d bytes" % (key, size))
            payload = f0_encode_literal(raw)
            if len(payload) != (PAYLOAD_BYTES if view < 2 else SMALL_PAYLOAD_BYTES):
                raise FormatError("unexpected icon payload size")
            blobs.append((_icon_spec(k + 1, view), payload))
    a7ic = bytearray(A7IC_MAGIC + struct.pack('<III', a7ic_version, len(blobs), PAYLOAD_BYTES))
    for icon, payload in blobs:
        code = slots[icon['slot'] - 1]['code'].encode('ascii')
        a7ic += struct.pack('<5I', icon['index'], len(payload), _crc(payload),
                           icon['image_bank'], icon['variant']) + code + bytes(8 - len(code))
    for _, payload in blobs:
        a7ic += payload
    out += a7ic + struct.pack('<I', _crc(a7ic))
    if len(out) != file_size:
        raise FormatError("unexpected assembled file size")
    return bytes(out)


def cpapp_prefix(slots) -> bytes:
    """Camera A7L6 prefix; BIN itself contains no stored per-table checksum."""
    tables = [s['table'] if s.get('table') is not None else table_encode(s['planes']) for s in slots]
    return struct.pack('<8I', 0x364C3741, 0x10006, *[fnv1a32(t) for t in tables])


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        raise SystemExit('usage: a7cr6.py A7CR6.BIN')
    doc = A7CR6.load(sys.argv[1])
    print(doc.report())
    print('round-trip identical:', build(doc.to_slots(), format_version=doc.format_version) == doc.raw)
