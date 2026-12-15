"""A7CR 2.70 six-slot transport: complete native recipes and residual LUTs.

The flat file contains no embedded v6/v7/v8 package. Offsets are canonical
file offsets, never camera addresses. SHA-256 detects corruption, not authorship.
All six entries explicitly select NATIVE or RESET; residual-only is rejected.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct
import zlib

from tools.native_recipe.schema import (
    RECORD_SIZE, SD270_VERSION, SD270_ABI_SHA256, RecipeError,
    decode_recipe, encode_recipe, recipe_contract,
)
from .a7cr6 import (
    FormatError, VIEW_KEYS, VIEWS, _icon_spec, f0_decode, f0_encode_literal,
    table_decode, table_encode,
)

MAGIC = b'A7CR270\0'
VERSION = 9
FIRMWARE_BCD = 0x270
NATIVE_CONTRACT = SD270_VERSION
SLOT_COUNT = 6
HEADER_SIZE = 128
DIRECTORY_OFFSET = HEADER_SIZE
DIRECTORY_STRIDE = 64
NATIVE_OFFSET = DIRECTORY_OFFSET + SLOT_COUNT * DIRECTORY_STRIDE  # 512
NATIVE_SIZE = SLOT_COUNT * RECORD_SIZE
RESIDUAL_OFFSET = NATIVE_OFFSET + NATIVE_SIZE  # 55808
RESIDUAL_STRIDE = 1215
ICONS_OFFSET = (RESIDUAL_OFFSET + SLOT_COUNT * RESIDUAL_STRIDE + 3) & ~3  # 63100
ICON_SIZES = (6308, 6308, 4324, 4324)
ICON_RAW_SIZES = (5600, 5600, 3840, 3840)
ICON_RELATIVE_OFFSETS = (0, 6308, 12616, 16940)
ICON_SLOT_STRIDE = sum(ICON_SIZES)
ICONS_SIZE = SLOT_COUNT * ICON_SLOT_STRIDE
FILE_SIZE = ICONS_OFFSET + ICONS_SIZE  # 190684
MAX_BIN_SIZE = FILE_SIZE
RESET = 0
NATIVE = 1


def _digest(raw):
    return hashlib.sha256(raw[:64] + bytes(32) + raw[96:]).digest()


def _text(raw, *, code=False):
    try:
        end = raw.index(0)
        value = raw[:end].decode('ascii')
    except (ValueError, UnicodeError) as error:
        raise FormatError('v9 label must be zero-terminated ASCII') from error
    if any(raw[end:]):
        raise FormatError('v9 label padding must be zero')
    if code:
        valid = 2 <= len(value) <= 4 and all('A' <= c <= 'Z' or '0' <= c <= '9' for c in value)
    else:
        valid = 1 <= len(value) <= 31 and all(32 <= ord(c) <= 126 for c in value)
    if not valid:
        raise FormatError('v9 short code or display name is outside its encoding')
    return value


def _encode_text(value, size, *, code=False):
    if type(value) is not str:
        raise FormatError('v9 labels must be strings')
    try:
        raw = value.encode('ascii')
    except UnicodeError as error:
        raise FormatError('v9 labels must be ASCII') from error
    if len(raw) >= size:
        raise FormatError('v9 label is too long')
    raw += bytes(size - len(raw))
    _text(raw, code=code)
    return raw


@dataclass(frozen=True)
class NativeBIN9:
    raw: bytes
    native_recipes: tuple
    long_names: tuple
    short_codes: tuple
    tables: tuple
    icons: tuple
    active_mask: int
    format_version: int = VERSION
    native_contract: int = NATIVE_CONTRACT

    @property
    def residuals(self):
        return tuple(value[0] for value in self.tables)

    @property
    def modes(self):
        return tuple('native' if recipe is not None else 'reset' for recipe in self.native_recipes)

    @classmethod
    def parse(cls, data):
        if not isinstance(data, (bytes, bytearray)) or len(data) != FILE_SIZE:
            raise FormatError('v9 requires its exact fixed file size')
        raw = bytes(data)
        if struct.unpack_from('<8s6I', raw) != (
            MAGIC, VERSION, HEADER_SIZE, FILE_SIZE, SLOT_COUNT, FIRMWARE_BCD, NATIVE_CONTRACT
        ):
            raise FormatError('v9 target, format or native contract differs')
        if raw[32:64].hex() != SD270_ABI_SHA256 or raw[64:96] != _digest(raw):
            raise FormatError('v9 ABI or whole-package SHA-256 differs')
        if struct.unpack_from('<8I', raw, 96) != (
            DIRECTORY_OFFSET, DIRECTORY_STRIDE, NATIVE_OFFSET, RECORD_SIZE,
            RESIDUAL_OFFSET, RESIDUAL_STRIDE, ICONS_OFFSET, ICONS_SIZE,
        ):
            raise FormatError('v9 section directory differs from the fixed layout')
        if any(raw[RESIDUAL_OFFSET + SLOT_COUNT * RESIDUAL_STRIDE:ICONS_OFFSET]):
            raise FormatError('v9 alignment must be zero')
        recipes, names, codes, tables, icons = [], [], [], [], []
        mask = 0
        for slot in range(SLOT_COUNT):
            at = DIRECTORY_OFFSET + slot * DIRECTORY_STRIDE
            index, mode = struct.unpack_from('<2I', raw, at)
            if index != slot + 1 or mode not in (RESET, NATIVE):
                raise FormatError('v9 slot index or mode differs')
            native_at, residual_at, icons_at, reserved = struct.unpack_from('<4I', raw, at + 48)
            if (native_at, residual_at, icons_at, reserved) != (
                NATIVE_OFFSET + slot * RECORD_SIZE,
                RESIDUAL_OFFSET + slot * RESIDUAL_STRIDE,
                ICONS_OFFSET + slot * ICON_SLOT_STRIDE, 0,
            ):
                raise FormatError('v9 slot layout is not canonical')
            names.append(_text(raw[at + 8:at + 40]))
            codes.append(_text(raw[at + 40:at + 48], code=True))
            try:
                recipe = decode_recipe(raw[native_at:native_at + RECORD_SIZE])
                if recipe is not None and recipe_contract(recipe) != NATIVE_CONTRACT:
                    raise RecipeError('2.70 requires native revision 4')
            except RecipeError as error:
                raise FormatError('v9 native recipe: ' + str(error)) from error
            residual = raw[residual_at:residual_at + RESIDUAL_STRIDE]
            decoded = table_decode(residual)
            if (mode == NATIVE) != (recipe is not None) or (mode == RESET and any(residual)):
                raise FormatError('v9 slot must contain a complete native recipe or complete reset')
            mask |= (mode == NATIVE) << slot
            recipes.append(recipe)
            tables.append((residual, decoded))
            for view, (relative, size, raw_size) in enumerate(zip(ICON_RELATIVE_OFFSETS, ICON_SIZES, ICON_RAW_SIZES)):
                start = icons_at + relative
                payload = raw[start:start + size]
                raster = f0_decode(payload, raw_size)
                icon = _icon_spec(slot + 1, view)
                icon.update(code=codes[-1], crc=zlib.crc32(payload), payload=payload,
                            raw=raster, payload_offset=start, derived=False)
                icons.append(icon)
        return cls(raw, tuple(recipes), tuple(names), tuple(codes), tuple(tables), tuple(icons), mask)

    @classmethod
    def load(cls, path):
        with Path(path).open('rb') as stream:
            return cls.parse(stream.read(FILE_SIZE + 1))

    def icon_for(self, slot, view):
        if type(slot) is not int or not 1 <= slot <= SLOT_COUNT or view not in VIEWS:
            raise FormatError('v9 icon requires slot 1..6 and a declared view')
        return self.icons[(slot - 1) * 4 + VIEWS.index(view)]

    def to_slots(self):
        return [dict(name=self.long_names[k], code=self.short_codes[k], table=self.residuals[k],
                     **{key: self.icon_for(k + 1, view)['raw']
                        for key, view in zip(VIEW_KEYS, VIEWS)}) for k in range(SLOT_COUNT)]

    def slot_view(self, slot):
        if type(slot) is not int or not 1 <= slot <= SLOT_COUNT:
            raise FormatError('v9 slot must be 1..6')
        k = slot - 1
        return dict(slot=slot, mode=self.modes[k], name=self.long_names[k], code=self.short_codes[k],
                    native_recipe=self.native_recipes[k], table_raw=self.tables[k][0], table=self.tables[k][1],
                    **{'icon_' + view: self.icon_for(slot, view) for view in VIEWS})

    def report(self):
        lines = [f'A7CR6.BIN v9 / native revision 4 / firmware target 2.70 / {FILE_SIZE} bytes',
                 'SHA-256: ' + hashlib.sha256(self.raw).hexdigest()]
        lines += [f'{i+1}: {self.short_codes[i]} {self.long_names[i]} [{self.modes[i]}]' for i in range(SLOT_COUNT)]
        return '\n'.join(lines)


def build(slots, native_recipes):
    """Build six explicit new slots; no old-container promotion or migration."""
    if type(slots) not in (list, tuple) or len(slots) != SLOT_COUNT:
        raise FormatError('v9 requires exactly six asset slots')
    if type(native_recipes) not in (list, tuple) or len(native_recipes) != SLOT_COUNT:
        raise FormatError('v9 requires six explicit native/reset entries')
    out = bytearray(FILE_SIZE)
    struct.pack_into('<8s6I', out, 0, MAGIC, VERSION, HEADER_SIZE, FILE_SIZE,
                     SLOT_COUNT, FIRMWARE_BCD, NATIVE_CONTRACT)
    out[32:64] = bytes.fromhex(SD270_ABI_SHA256)
    struct.pack_into('<8I', out, 96, DIRECTORY_OFFSET, DIRECTORY_STRIDE, NATIVE_OFFSET, RECORD_SIZE,
                     RESIDUAL_OFFSET, RESIDUAL_STRIDE, ICONS_OFFSET, ICONS_SIZE)
    for slot, (assets, recipe) in enumerate(zip(slots, native_recipes, strict=True)):
        if type(assets) is not dict:
            raise FormatError('v9 asset slot must be an object')
        try:
            name = _encode_text(assets['name'], 32)
            code = _encode_text(assets['code'], 8, code=True)
            residual = assets.get('table')
            if residual is None:
                residual = table_encode(assets['planes'])
            if not isinstance(residual, (bytes, bytearray)):
                raise FormatError('v9 residual must be encoded bytes')
            residual = bytes(residual)
            table_decode(residual)
            record = encode_recipe(recipe)
            if recipe is not None and recipe_contract(recipe) != NATIVE_CONTRACT:
                raise RecipeError('2.70 requires native revision 4')
            if recipe is None and any(residual):
                raise FormatError('v9 reset cannot retain a residual LUT')
            native_at = NATIVE_OFFSET + slot * RECORD_SIZE
            residual_at = RESIDUAL_OFFSET + slot * RESIDUAL_STRIDE
            icons_at = ICONS_OFFSET + slot * ICON_SLOT_STRIDE
            at = DIRECTORY_OFFSET + slot * DIRECTORY_STRIDE
            struct.pack_into('<2I', out, at, slot + 1, RESET if recipe is None else NATIVE)
            out[at + 8:at + 40] = name
            out[at + 40:at + 48] = code
            struct.pack_into('<4I', out, at + 48, native_at, residual_at, icons_at, 0)
            out[native_at:native_at + RECORD_SIZE] = record
            out[residual_at:residual_at + RESIDUAL_STRIDE] = residual
            for key, relative, size, raw_size in zip(VIEW_KEYS, ICON_RELATIVE_OFFSETS, ICON_SIZES, ICON_RAW_SIZES):
                raster = assets[key]
                if not isinstance(raster, (bytes, bytearray)) or len(raster) != raw_size:
                    raise FormatError('v9 requires all four explicit icon rasters of the declared dimensions')
                payload = f0_encode_literal(bytes(raster))
                if len(payload) != size:
                    raise FormatError('v9 icon encoding size differs')
                out[icons_at + relative:icons_at + relative + size] = payload
        except KeyError as error:
            raise FormatError('v9 asset slot is incomplete: ' + str(error)) from error
        except RecipeError as error:
            raise FormatError('v9 native recipe: ' + str(error)) from error
    out[64:96] = _digest(out)
    result = bytes(out)
    NativeBIN9.parse(result)
    return result
