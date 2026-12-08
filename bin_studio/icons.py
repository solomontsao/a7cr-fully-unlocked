"""Deterministic, system-font-independent labels for all four A7CR views."""
from __future__ import annotations

import re
import struct

from tools.sd_lut.a7cr6 import VIEW_KEYS

# Five columns, seven rows. Rows are left-to-right bits 4..0.
_GLYPHS = {
    "0": (14,17,19,21,25,17,14), "1": (4,12,4,4,4,4,14),
    "2": (14,17,1,2,4,8,31), "3": (30,1,1,14,1,1,30),
    "4": (2,6,10,18,31,2,2), "5": (31,16,16,30,1,1,30),
    "6": (14,16,16,30,17,17,14), "7": (31,1,2,4,8,8,8),
    "8": (14,17,17,14,17,17,14), "9": (14,17,17,15,1,1,14),
    "A": (14,17,17,31,17,17,17), "B": (30,17,17,30,17,17,30),
    "C": (14,17,16,16,16,17,14), "D": (30,17,17,17,17,17,30),
    "E": (31,16,16,30,16,16,31), "F": (31,16,16,30,16,16,16),
    "G": (14,17,16,23,17,17,15), "H": (17,17,17,31,17,17,17),
    "I": (14,4,4,4,4,4,14), "J": (7,2,2,2,18,18,12),
    "K": (17,18,20,24,20,18,17), "L": (16,16,16,16,16,16,31),
    "M": (17,27,21,21,17,17,17), "N": (17,25,21,19,17,17,17),
    "O": (14,17,17,17,17,17,14), "P": (30,17,17,30,16,16,16),
    "Q": (14,17,17,17,21,18,13), "R": (30,17,17,30,20,18,17),
    "S": (15,16,16,14,1,1,30), "T": (31,4,4,4,4,4,4),
    "U": (17,17,17,17,17,17,14), "V": (17,17,17,17,17,10,4),
    "W": (17,17,17,21,21,21,10), "X": (17,17,10,4,10,17,17),
    "Y": (17,17,10,4,4,4,4), "Z": (31,1,2,4,8,16,31),
}


def _raster(code: str, slot: int, *, small: bool, selected: bool) -> bytes:
    width, height, stride = (58, 30, 64) if small else (70, 35, 80)
    pixels = [0] * (stride * height)
    foreground = 0xF80F if selected else 0xFFFF
    background = 0x111F
    badge = 0xF80F if selected else 0xDDDF

    def rect(x, y, w, h, color):
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if 0 <= xx < width and 0 <= yy < height:
                    pixels[yy * stride + xx] = color

    def glyph(char, x, y, scale, color):
        for yy, bits in enumerate(_GLYPHS[char]):
            for xx in range(5):
                if bits & (1 << (4 - xx)):
                    rect(x + xx * scale, y + yy * scale, scale, scale, color)

    rect(0, 0, width, height, background)
    # All variants use the same code; only size/selection styling differs.
    badge_width, number_scale = (9, 1) if small else (15, 2)
    rect(1, 2, badge_width, height - 4, badge)
    glyph(str(slot), 3, (height - 7 * number_scale) // 2, number_scale, 0x111F)
    scale = 2
    advance = 11 if small else 12
    text_width = advance * (len(code) - 1) + 5 * scale
    left = badge_width + 3
    x = left + (width - left - text_width) // 2
    y = (height - 7 * scale) // 2
    for char in code:
        glyph(char, x, y, scale, foreground)
        x += advance
    return struct.pack("<%dH" % len(pixels), *pixels)


def generate_icons(code: str, slot: int) -> dict[str, bytes]:
    """Return 70x35 normal/selected and 58x30 compact/portrait RGBA4444."""
    if not isinstance(code, str) or re.fullmatch(r"[A-Z0-9]{2,4}", code) is None:
        raise ValueError("短码须为 2–4 个大写英文字母或数字")
    if type(slot) is not int or not 1 <= slot <= 6:
        raise ValueError("槽位必须在 1–6 之间")
    return dict(zip(VIEW_KEYS, (
        _raster(code, slot, small=False, selected=False),
        _raster(code, slot, small=False, selected=True),
        _raster(code, slot, small=True, selected=False),
        _raster(code, slot, small=True, selected=False),
    )))


def rgba_bytes(raw: bytes, *, small: bool = False) -> bytes:
    """Visible pixels only, in RGBA8 order, for a Qt/Pillow preview."""
    width, height, stride = (58, 30, 64) if small else (70, 35, 80)
    if len(raw) != height * stride * 2:
        raise ValueError("图标数据长度不符")
    out = bytearray()
    for y in range(height):
        for x in range(width):
            v = struct.unpack_from("<H", raw, 2 * (y * stride + x))[0]
            out.extend((((v >> 12) & 15) * 17, ((v >> 8) & 15) * 17,
                        ((v >> 4) & 15) * 17, (v & 15) * 17))
    return bytes(out)
