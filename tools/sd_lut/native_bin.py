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

from tools.native_recipe.schema import (RECORD_SIZE, SLOT_COUNT, CONTRACTS, RecipeError,
    decode_recipe, encode_recipe, resolve_contract, migrate_to_absolute)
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
    native_contract: int = 1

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
        if header[:5] != (HEADER_SIZE, LEGACY_OFFSET, FILE_SIZE_V7, NATIVE_OFFSET, NATIVE_SIZE) or header[5] not in (1, 2, 3):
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
            resolve_contract(recipes, header[5])
        except RecipeError as exc:
            raise FormatError("v8 native recipe: " + str(exc)) from exc
        if mask != sum((recipe is not None) << i for i, recipe in enumerate(recipes)):
            raise FormatError("v8 native mask differs from its records")
        return cls(raw, legacy, recipes, mask, VERSION, header[5])


def build(legacy_v7, native_recipes, *, native_contract=None):
    """Build a complete package. None means reset that slot to native stages."""
    legacy = A7CR6.parse(legacy_v7)
    if legacy.format_version != 7:
        raise FormatError("v8 requires explicitly promoted v7 assets")
    if type(native_recipes) not in (list, tuple) or len(native_recipes) != 6:
        raise FormatError("v8 requires six explicit native recipe/reset entries")
    try:
        native_contract = resolve_contract(native_recipes, native_contract)
        if native_contract not in (1, 2, 3):
            raise RecipeError('revision 4 requires the separate v9 transport')
        records = [encode_recipe(recipe) for recipe in native_recipes]
    except RecipeError as exc:
        raise FormatError("v8 native recipe: " + str(exc)) from exc
    out = bytearray(FILE_SIZE)
    struct.pack_into("<8s4I", out, 0, MAGIC, VERSION, 6, 1215, FILE_SIZE)
    struct.pack_into("<I", out, 24, zlib.crc32(out[:24]))
    mask = sum((recipe is not None) << i for i, recipe in enumerate(native_recipes))
    struct.pack_into("<7I", out, 28, HEADER_SIZE, LEGACY_OFFSET, FILE_SIZE_V7, NATIVE_OFFSET, NATIVE_SIZE, native_contract, mask)
    out[LEGACY_OFFSET:LEGACY_OFFSET + FILE_SIZE_V7] = legacy.raw
    out[NATIVE_OFFSET:] = b"".join(records)
    out[64:96] = _digest(out)
    raw = bytes(out)
    NativeBIN.parse(raw)
    return raw


def enable_profile21(raw):
    """Explicitly move an absolute v8 file to the extended parameter contract."""
    from tools.native_recipe.schema import migrate_to_profile
    source = NativeBIN.parse(raw)
    if source.native_contract != 2:
        raise FormatError('profile opt-in requires an existing v8 revision-2 package')
    recipes = tuple(migrate_to_profile(value) for value in source.native_recipes)
    target = build(source.legacy.raw, recipes, native_contract=3)
    readback = NativeBIN.parse(target)
    if readback.legacy.raw != source.legacy.raw or readback.active_mask != source.active_mask or any(
        encode_recipe(before)[64:] != encode_recipe(after)[64:]
        for before, after in zip(source.native_recipes, readback.native_recipes, strict=True)
    ):
        raise FormatError('profile migration changed native or residual data')
    return target, dict(schema='a7cr-native-contract-migration/1',
        source_sha256=hashlib.sha256(source.raw).hexdigest(),
        target_sha256=hashlib.sha256(target).hexdigest(),
        source_contract=2, target_contract=3,
        source_abi_sha256=CONTRACTS[2][2], target_abi_sha256=CONTRACTS[3][2],
        active_mask=source.active_mask, authored_numbers_preserved=True,
        residuals_labels_icons_byte_identical=True,
        semantics_change='Revision 3 additionally permits verified parameter 21, domain 1. The original parameter-0 authoring reference and all numbers remain unchanged.',
        camera_io=False, capability_descriptor_issued=False, hardware_acceptance='pending')


def migrate_native_contract(raw):
    """Explicit v8 revision-1 to revision-2 conversion, with an audit receipt."""
    source = NativeBIN.parse(raw)
    if source.native_contract != 1:
        raise FormatError('native migration requires an existing v8 revision-1 package')
    recipes = tuple(migrate_to_absolute(value) for value in source.native_recipes)
    target = build(source.legacy.raw, recipes, native_contract=2)
    report = dict(schema='a7cr-native-contract-migration/1',
        source_sha256=hashlib.sha256(source.raw).hexdigest(),
        target_sha256=hashlib.sha256(target).hexdigest(),
        source_contract=1, target_contract=2,
        source_abi_sha256=CONTRACTS[1][2], target_abi_sha256=CONTRACTS[2][2],
        active_mask=source.active_mask, authored_numbers_preserved=True,
        residuals_labels_icons_byte_identical=True,
        semantics_change='Revision 2 uses authored absolute coefficients without requiring equality with the live native basis; native dynamic matrix row sums and actual CC1 adjustments remain in use. All components and residual require one complete owner/epoch generation.',
        camera_io=False, capability_descriptor_issued=False, hardware_acceptance='pending')
    return target, report


def parse_package(raw):
    """Explicit union reader; callers must retain the native side of v8."""
    if len(raw) >= 12 and raw[:8] == MAGIC and struct.unpack_from("<I", raw, 8)[0] == 8:
        return NativeBIN.parse(raw)
    return A7CR6.parse(raw)
