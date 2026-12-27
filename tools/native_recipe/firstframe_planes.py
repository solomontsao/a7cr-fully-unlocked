"""Host-only comparison of authored v8 revision 2 colour inputs.

The payload is never a measurement of dynamically adjusted coefficients,
an ISP transfer or an acknowledgement. Slot numbers here are one-based.
"""
from __future__ import annotations

import hashlib
from itertools import product
import struct
import zlib

from tools.sd_lut.a7cr6 import A7CR6
from tools.sd_lut.native_bin import NativeBIN

from . import firstframe_colour
from .schema import ABSOLUTE_SCHEMA, decode_recipe


SIZE = 9524
_PARTIAL = "residual-only slot is unsupported by this four-stage comparison"


def _index(raw: bytes, slot: int) -> int:
    if type(raw) is not bytes:
        raise ValueError("R2 input must be immutable bytes")
    if type(slot) is not int or not 1 <= slot <= 6:
        raise ValueError("slot must be an integer from 1 through 6")
    return slot - 1


def project(raw: bytes, slot: int) -> tuple[int, bytes]:
    """Pack decoded authored values (1) or identify an explicit reset (2)."""
    i = _index(raw, slot)
    package = NativeBIN.parse(raw)
    if (package.format_version, package.native_contract) != (8, 2):
        raise ValueError("expected v8 revision 2")
    recipe = package.native_recipes[i]
    grid = package.legacy.tables[i][0]
    if recipe is None:
        if any(grid):
            raise ValueError(_PARTIAL)
        return 2, b""

    curves = recipe["gamma"]
    data = b"".join((
        struct.pack("<14I", *(c["template_id"] for c in curves)),
        struct.pack("<1806I", *(v for c in curves for v in c["y"])),
        struct.pack("<288h", *(v for p in recipe["matrix"] for row in p for v in row)),
        struct.pack("<24h", *(v for p in recipe["cc1"] for v in p)),
        firstframe_colour.expand(grid),
    ))
    if len(data) != SIZE:
        raise ValueError("unexpected authored colour payload size")
    return 1, data


def _parity_words(grid: bytes) -> bytes:
    """Visit output order directly, without table_decode or a sort/permutation."""
    words = bytearray()
    for slow, middle, fast in product((0, 1), repeat=3):
        for z, y, x in product(range(slow, 5, 2), range(middle, 9, 2), range(fast, 9, 2)):
            i = (z * 9 + y) * 9 + x
            # The v7 reader has validated each sign-extended seven-bit value.
            r, g, b = grid[i], grid[405 + i], grid[810 + i]
            word = ((r & 127) << 22) | ((g & 127) << 12) | ((b & 127) << 2)
            words.extend(word.to_bytes(4, "little"))
    return bytes(words)


def independent(raw: bytes, slot: int) -> tuple[int, bytes]:
    """Check the fixed R2 layout and copy wire values independently of project.

    Keep the usual v7 asset and canonical recipe validators. Neither their
    decoded colour values nor NativeBIN's offsets, mask or expander supply the
    comparison bytes.
    """
    i = _index(raw, slot)
    if len(raw) != 191452 or struct.unpack_from("<8s11I", raw) != (
        b"A7CR6\0\0\0", 8, 6, 1215, 191452, zlib.crc32(raw[:24]),
        128, 128, 136026, 136156, 55296, 2,
    ):
        raise ValueError("expected the fixed v8 revision 2 layout")
    if any(raw[56:64]) or any(raw[96:128]) or any(raw[136154:136156]):
        raise ValueError("nonzero R2 reserved bytes or padding")
    checked = bytearray(raw)
    checked[24:28] = bytes(4)
    checked[64:96] = bytes(32)
    if hashlib.sha256(checked).digest() != raw[64:96]:
        raise ValueError("R2 package digest differs")
    A7CR6.parse(raw[128:136154])

    mask = 0
    records = []
    for n in range(6):
        start = 136156 + n * 9216
        record = raw[start:start + 9216]
        if any(record):
            if decode_recipe(record)["schema"] != ABSOLUTE_SCHEMA:
                raise ValueError("non-R2 native record")
            mask |= 1 << n
        records.append(record)
    if int.from_bytes(raw[52:56], "little") != mask:
        raise ValueError("R2 native mask differs from the six records")

    begin = 128 + 64 + 1215 * i
    grid = raw[begin:begin + 1215]
    if not mask & (1 << i):
        if grid != bytes(1215):
            raise ValueError(_PARTIAL)
        return 2, b""

    # Omit header, authoring basis, eight bytes of padding and record tail.
    record = records[i]
    data = record[768:824] + record[832:8680] + _parity_words(grid)
    if len(data) != SIZE:
        raise ValueError("unexpected wire colour payload size")
    return 1, data
