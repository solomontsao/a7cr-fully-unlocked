"""A7CR v8 envelope: complete v7 assets plus six portable native recipes.

Every byte is bound by a whole-package SHA-256. It is an integrity check, not
an author signature. Old parsers reject v8; native stages are never silently
dropped. No CP offset or unproven allocation is encoded by this transport.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
import zlib

from tools.native_recipe.schema import RECORD_SIZE, SLOT_COUNT, RecipeError, decode_recipe, encode_recipe
from tools.sd_lut.a7cr6 import A7CR6, FILE_SIZE_V7, FormatError, MAGIC

VERSION = 8
HEADER_SIZE = 128
LEGACY_OFFSET = HEADER_SIZE
NATIVE_OFFSET = (HEADER_SIZE + FILE_SIZE_V7 + 3) & ~3
NATIVE_SIZE = SLOT_COUNT * RECORD_SIZE
FILE_SIZE = NATIVE_OFFSET + NATIVE_SIZE
MAX_BIN_SIZE = FILE_SIZE


def _digest(raw):
    # The inexpensive legacy-compatible header CRC and digest field are
    # zeroed for the digest; every other header/body/padding byte is covered.
    return hashlib.sha256(raw[:24] + bytes(4) + raw[28:64] + bytes(32) + raw[96:]).digest()


@dataclass(frozen=True)
class NativeBIN:
    raw: bytes
    legacy: A7CR6
    native_recipes: tuple
    active_mask: int
    format_version: int = VERSION

    @classmethod
    def parse(cls, data):
        if not isinstance(data, (bytes, bytearray)) or len(data) != FILE_SIZE:
            raise FormatError("v8 fixed package size differs")
        raw = bytes(data)
        if struct.unpack_from("<8s4I", raw) != (MAGIC, VERSION, 6, 1215, FILE_SIZE):
            raise FormatError("v8 header contract differs")
        if struct.unpack_from("<I", raw, 24)[0] != zlib.crc32(raw[:24]):
            raise FormatError("v8 header CRC differs")
        header = struct.unpack_from("<7I", raw, 28)
        if header[:6] != (HEADER_SIZE, LEGACY_OFFSET, FILE_SIZE_V7, NATIVE_OFFSET, NATIVE_SIZE, 1):
            raise FormatError("v8 section layout differs")
        mask = header[6]
        if mask > 63 or any(raw[56:64]) or any(raw[96:128]):
            raise FormatError("v8 flags or reserved bytes differ")
        if raw[64:96] != _digest(raw):
            raise FormatError("v8 whole-package SHA-256 differs")
        if any(raw[LEGACY_OFFSET + FILE_SIZE_V7:NATIVE_OFFSET]):
            raise FormatError("v8 section padding differs")
        legacy = A7CR6.parse(raw[LEGACY_OFFSET:LEGACY_OFFSET + FILE_SIZE_V7])
        if legacy.format_version != 7:
            raise FormatError("v8 must contain a complete v7 asset package")
        try:
            recipes = tuple(decode_recipe(raw[NATIVE_OFFSET+i*RECORD_SIZE:NATIVE_OFFSET+(i+1)*RECORD_SIZE]) for i in range(6))
        except RecipeError as exc:
            raise FormatError("v8 native recipe: " + str(exc)) from exc
        if mask != sum((recipe is not None) << i for i, recipe in enumerate(recipes)):
            raise FormatError("v8 native mask differs from its records")
        return cls(raw, legacy, recipes, mask)


def build(legacy_v7, native_recipes):
    """Build a complete package. None means reset that slot to native stages."""
    legacy = A7CR6.parse(legacy_v7)
    if legacy.format_version != 7:
        raise FormatError("v8 requires explicitly promoted v7 assets")
    if type(native_recipes) not in (list, tuple) or len(native_recipes) != 6:
        raise FormatError("v8 requires six explicit native recipe/reset entries")
    try:
        records = [encode_recipe(recipe) for recipe in native_recipes]
    except RecipeError as exc:
        raise FormatError("v8 native recipe: " + str(exc)) from exc
    out = bytearray(FILE_SIZE)
    struct.pack_into("<8s4I", out, 0, MAGIC, VERSION, 6, 1215, FILE_SIZE)
    struct.pack_into("<I", out, 24, zlib.crc32(out[:24]))
    mask = sum((recipe is not None) << i for i, recipe in enumerate(native_recipes))
    struct.pack_into("<7I", out, 28, HEADER_SIZE, LEGACY_OFFSET, FILE_SIZE_V7, NATIVE_OFFSET, NATIVE_SIZE, 1, mask)
    out[LEGACY_OFFSET:LEGACY_OFFSET + FILE_SIZE_V7] = legacy.raw
    out[NATIVE_OFFSET:] = b"".join(records)
    out[64:96] = _digest(out)
    raw = bytes(out)
    NativeBIN.parse(raw)
    return raw


def parse_package(raw):
    """Explicit union reader; callers must retain the native side of v8."""
    if len(raw) >= 12 and raw[:8] == MAGIC and struct.unpack_from("<I", raw, 8)[0] == 8:
        return NativeBIN.parse(raw)
    return A7CR6.parse(raw)
