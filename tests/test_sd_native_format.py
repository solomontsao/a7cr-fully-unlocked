"""Portable v8 Python/C agreement, integrity, and full-stage edit contracts."""
import copy
import ctypes
import hashlib
from pathlib import Path
import struct
import random

import pytest

from tools.native_recipe.schema import (ABI_SHA256, RECORD_SIZE, RecipeError,
    basis_values, blend_recipe, decode_recipe, encode_recipe, neutral_recipe,
    normalize_recipe, scale_recipe)
from tools.sd_lut.a7cr6 import A7CR6, FormatError
from tools.sd_lut.native_bin import (NativeBIN, NATIVE_OFFSET, FILE_SIZE,
    _digest, build, parse_package)

ROOT = Path(__file__).resolve().parents[1]
LEGACY = (ROOT / 'bin_studio/assets/default-A7CR6.BIN').read_bytes()


def _validate(core, raw):
    return core.lib.sync_validate(raw, len(raw))


def _signed(raw):
    raw = bytearray(raw)
    raw[64:96] = _digest(raw)
    return bytes(raw)


@pytest.mark.parametrize('mask', [0, 1, 21, 63])
def test_native_package_roundtrip_and_c_agreement(compiled, mask):
    _, core, _ = compiled
    recipe = neutral_recipe()
    recipes = [recipe if mask & (1 << i) else None for i in range(6)]
    raw = build(LEGACY, recipes)
    parsed = NativeBIN.parse(raw)
    assert len(raw) == FILE_SIZE == 191452
    assert parsed.legacy.raw == LEGACY and parsed.active_mask == mask
    assert list(parsed.native_recipes) == recipes
    assert build(parsed.legacy.raw, parsed.native_recipes) == raw
    assert _validate(core, raw) == 0
    assert isinstance(parse_package(LEGACY), A7CR6)
    assert isinstance(parse_package(raw), NativeBIN)
    with pytest.raises(FormatError):
        A7CR6.parse(raw)  # The old API cannot quietly drop native stages.


def test_native_record_basis_and_detached_canonical_roundtrip():
    recipe = neutral_recipe()
    raw = encode_recipe(recipe)
    assert len(raw) == RECORD_SIZE and decode_recipe(raw) == recipe
    assert encode_recipe(None) == bytes(RECORD_SIZE)
    assert decode_recipe(bytes(RECORD_SIZE)) is None
    result = normalize_recipe(recipe)
    result['gamma'][0]['y'][1] += 1
    assert result != recipe
    assert recipe['abi_sha256'] == ABI_SHA256
    assert basis_values(recipe['basis']) == (recipe['matrix'], recipe['cc1'])


def test_native_strength_is_explicit_baseline_integer_interpolation():
    base = neutral_recipe()
    target = copy.deepcopy(base)
    target['matrix'][0][0][0] += 3
    target['cc1'][0][0] += 3
    for curve in target['gamma']:
        curve['y'] = [2*y for y in curve['y']]
    target = normalize_recipe(target)
    assert scale_recipe(target, 0) is None
    assert scale_recipe(target, 1) == target
    assert blend_recipe(base, target, 0) == base
    assert blend_recipe(base, target, 1) == target
    half = scale_recipe(target, 0.5)
    assert half['gamma'][0]['y'][128] == round(base['gamma'][0]['y'][128] * 1.5)
    assert half['matrix'][0][0][0] == round(base['matrix'][0][0][0] + 1.5)
    assert half['cc1'][0][0] == round(base['cc1'][0][0] + 1.5)
    assert half['basis'] == base['basis']
    for bad in (True, -0.1, 1.1, float('nan'), '0.5'):
        with pytest.raises(RecipeError):
            scale_recipe(target, bad)


@pytest.mark.parametrize('mutation', [
    lambda r: r.update(extra=1),
    lambda r: r.update(parameter=True),
    lambda r: r.update(parameter=36),
    lambda r: r.update(domains=[False, 1]),
    lambda r: r.update(abi_sha256='00'*32),
    lambda r: r['basis'].update(sha256='00'*32),
    lambda r: r['basis'].update(matrix_hex=r['basis']['matrix_hex'].upper()),
    lambda r: r['gamma'][0].update(extra=1),
    lambda r: r['gamma'][0].update(template_id=1),
    lambda r: r['gamma'][0]['y'].__setitem__(0, 1),
    lambda r: r['gamma'][0]['y'].__setitem__(5, True),
    lambda r: r['gamma'][0]['y'].__setitem__(128, 0x40000),
    lambda r: r['gamma'][0]['y'].__setitem__(128, 0),
    lambda r: r['matrix'][0][0].__setitem__(0, 32768),
    lambda r: r['matrix'][0][0].__setitem__(slice(0, 2), [32767, 32767]),
    lambda r: r['cc1'][0].__setitem__(4, 1024),
    lambda r: r['cc1'][0].__setitem__(4, -1),
])
def test_portable_recipe_rejects_unknown_semantics(mutation):
    recipe = neutral_recipe()
    mutation(recipe)
    with pytest.raises(RecipeError):
        encode_recipe(recipe)


@pytest.mark.parametrize('offset,value,width', [
    (28, 256, 4), (32, 132, 4), (36, 83802, 4), (40, 0, 4),
    (44, 0xffffffff, 4), (48, 2, 4), (52, 0, 4), (56, 1, 1),
    (96, 1, 1), (128+136026, 1, 1), (128+64, 0x40, 1),
    (NATIVE_OFFSET, 0, 1), (NATIVE_OFFSET+16, 36, 4),
    (NATIVE_OFFSET+20, 1, 4), (NATIVE_OFFSET+32, 0, 1),
    (NATIVE_OFFSET+64, 0, 1), (NATIVE_OFFSET+96, 1, 1),
    (NATIVE_OFFSET+768, 1, 4), (NATIVE_OFFSET+824, 1, 1),
    (NATIVE_OFFSET+832, 1, 4), (NATIVE_OFFSET+832+128*4, 0, 4),
    (NATIVE_OFFSET+832+128*4, 0x40000, 4),
    (NATIVE_OFFSET+8632+8, 1024, 2), (NATIVE_OFFSET+8680, 1, 1),
])
def test_resigned_structural_and_semantic_corruption_rejected(compiled, offset, value, width):
    _, core, _ = compiled
    raw = bytearray(build(LEGACY, [neutral_recipe()]*6))
    raw[offset:offset+width] = value.to_bytes(width, 'little')
    raw = _signed(raw)
    with pytest.raises(FormatError):
        NativeBIN.parse(raw)
    assert _validate(core, raw) < 0


@pytest.mark.parametrize('offset', [20, 24, 52, 64, 128+64, 128+0x1cc2,
                                    NATIVE_OFFSET+128, NATIVE_OFFSET+900, FILE_SIZE-1])
def test_whole_package_integrity_covers_header_lut_basis_and_recipe(compiled, offset):
    _, core, _ = compiled
    raw = bytearray(build(LEGACY, [neutral_recipe()]*6))
    raw[offset] ^= 1
    with pytest.raises(FormatError):
        NativeBIN.parse(bytes(raw))
    assert _validate(core, bytes(raw)) < 0


@pytest.mark.parametrize('size', [0, 1, 55, 56, 63, 64, 65, 8192, 191452])
def test_c_sha256_matches_hashlib(compiled, size):
    _, core, _ = compiled
    core.lib.sync_sha256.argtypes = [ctypes.c_char_p, ctypes.c_uint, ctypes.c_void_p]
    core.lib.sync_sha256.restype = None
    raw = bytes(i % 251 for i in range(size))
    output = ctypes.create_string_buffer(32)
    core.lib.sync_sha256(raw, size, output)
    assert output.raw == hashlib.sha256(raw).digest()


def test_legacy_cp_api_refuses_v8_without_partial_native_install(compiled):
    _, core, _ = compiled
    raw = build(LEGACY, [neutral_recipe()]*6)
    cp = bytearray(0x9c9a)
    cp[0x8000:0x8008] = b'A7L6' + struct.pack('<I', 0x10006)
    output = ctypes.create_string_buffer(bytes(cp))
    assert core.lib.sync_cp(output, len(cp), raw) < 0
    assert output.raw[:len(cp)] == cp


def test_python_c_semantic_boundary_differential(compiled):
    """Resign mutations so agreement cannot be explained by the outer hash."""
    _, core, _ = compiled
    rng = random.Random(81054)
    original = build(LEGACY, [neutral_recipe()]*6)
    regions = [(128, 640), (832, 7224), (8056, 576), (8632, 48)]
    accepted = rejected = 0
    for i in range(64):
        raw = bytearray(original)
        start, size = regions[i % len(regions)]
        slot = i % 6
        record = NATIVE_OFFSET + slot*RECORD_SIZE
        raw[record+start+rng.randrange(size)] ^= 1 << rng.randrange(8)
        if start == 128:
            raw[record+64:record+96] = hashlib.sha256(raw[record+128:record+768]).digest()
        candidate = _signed(raw)
        try:
            NativeBIN.parse(candidate)
            py_valid = True
        except FormatError:
            py_valid = False
        assert (_validate(core, candidate) == 0) == py_valid, i
        accepted += py_valid
        rejected += not py_valid
    assert accepted and rejected
