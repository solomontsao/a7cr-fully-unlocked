"""Bounded portable native recipe. No camera pointers or implicit base state.

Revision 1 requires live raw-basis equality. Revision 2 deliberately changes
that activation contract: the basis is immutable authoring data, while the
consumer preserves actual native dynamic sums/adjustments. Changing revision
requires an explicit migration; parsing never changes an existing recipe.
"""
from __future__ import annotations

import copy
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import struct

SCHEMA = "a7cr-native-recipe/1"
MAGIC = b"A7NRCP01"
VERSION = 1
ABSOLUTE_SCHEMA = "a7cr-native-recipe/2"
ABSOLUTE_MAGIC = b"A7NRCP02"
ABSOLUTE_VERSION = 2
PROFILE_VERSION = 3
PROFILE_SCHEMA = "a7cr-native-recipe/3"
PROFILE_MAGIC = b"A7NRCP03"
SD270_VERSION = 4
SD270_SCHEMA = "a7cr-native-recipe/4"
SD270_MAGIC = b"A7NRCP04"
RECORD_SIZE = 9216
SLOT_COUNT = 6
TEMPLATE_IDS = (0,) * 6 + (1,) * 7 + (2,)
BASIS_MATRIX_OFFSET = 128
BASIS_CC1_OFFSET = 704
TEMPLATE_OFFSET = 768
GAMMA_OFFSET = 832
MATRIX_OFFSET = 8056
CC1_OFFSET = 8632
USED_BYTES = 8680
_ASSET = json.loads((Path(__file__).with_name("assets") / "parameter0.json").read_text())
_ABI = {
    "schema": SCHEMA, "record_size": RECORD_SIZE,
    "parameter": 0, "domains": [0, 1],
    "gamma_template_sha256": [x["record_sha256"] for x in _ASSET["gamma_templates"]],
    "template_ids": list(TEMPLATE_IDS),
    "gamma": "14x129 native uint32; immutable local axis; endpoint is point128",
    "matrix": "3x16x6 signed16 absolute; preserve native dynamic row sums",
    "cc1": "3x8 signed16 absolute; gains 0..1023; preserve native adjustments",
    "activation": "parameter0; raw selected matrix576 and chroma64 basis equality; joint fallback",
}
ABI_SHA256 = hashlib.sha256(json.dumps(_ABI, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
_ABSOLUTE_ABI = {
    **_ABI, "schema": ABSOLUTE_SCHEMA,
    "activation": "parameter0; immutable authored absolute coefficients; no live basis equality; preserve actual native dynamic matrix row sums and single-call CC1 adjustments; owner/epoch complete-generation joint fallback including residual",
}
ABSOLUTE_ABI_SHA256 = hashlib.sha256(json.dumps(_ABSOLUTE_ABI, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
# Parameter zero remains the authoring reference. Only this revision also
# permits the original engine to select the independently checked bank 1.
_PROFILE_ABI = {
    **_ABSOLUTE_ABI, "schema": PROFILE_SCHEMA,
    "activation": _ABSOLUTE_ABI["activation"] + "; also parameter21 on gamma domain 1 with matrix/CC1 selectors 1/1 and FNV1a32 21b5b9c0/0c6a4792; one profile per generation",
}
PROFILE_ABI_SHA256 = hashlib.sha256(json.dumps(_PROFILE_ABI, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
_SD270_ABI = {
    **_PROFILE_ABI, "schema": SD270_SCHEMA,
    "activation": _PROFILE_ABI["activation"] + "; SD BIN v9 only; each slot is complete native recipe with canonical residual or explicit reset with zero recipe and residual; no legacy or residual-only admission; invalid or zero runtime pack never implies legacy",
}
SD270_ABI_SHA256 = hashlib.sha256(json.dumps(_SD270_ABI, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
CONTRACTS = {
    VERSION: (SCHEMA, MAGIC, ABI_SHA256),
    ABSOLUTE_VERSION: (ABSOLUTE_SCHEMA, ABSOLUTE_MAGIC, ABSOLUTE_ABI_SHA256),
    PROFILE_VERSION: (PROFILE_SCHEMA, PROFILE_MAGIC, PROFILE_ABI_SHA256),
    SD270_VERSION: (SD270_SCHEMA, SD270_MAGIC, SD270_ABI_SHA256),
}


class RecipeError(ValueError):
    pass


def _keys(value, keys, label):
    if type(value) is not dict or set(value) != set(keys):
        raise RecipeError(label + " has unknown or missing fields")


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise RecipeError(label + " is outside its integer encoding")
    return value


def _array(value, count, label):
    if type(value) is not list or len(value) != count:
        raise RecipeError(label + " has the wrong dimensions")
    return value


def _hex(value, size, label):
    if type(value) is not str or re.fullmatch("[0-9a-f]{%d}" % (2 * size), value) is None:
        raise RecipeError(label + " must be canonical lowercase hex")
    return bytes.fromhex(value)


def normalize_basis(value):
    _keys(value, ("matrix_hex", "cc1_hex", "sha256"), "basis")
    matrix = _hex(value["matrix_hex"], 576, "basis matrix")
    chroma = _hex(value["cc1_hex"], 64, "basis CC1")
    digest = _hex(value["sha256"], 32, "basis SHA-256")
    if hashlib.sha256(matrix + chroma).digest() != digest:
        raise RecipeError("basis SHA-256 mismatch")
    return dict(matrix_hex=matrix.hex(), cc1_hex=chroma.hex(), sha256=digest.hex())


def _signed16(value):
    return (value + 32768) % 65536 - 32768


def basis_values(basis):
    """Decode literal native basis; preserve native signed16 expansion."""
    basis = normalize_basis(basis)
    m = struct.unpack("<288h", bytes.fromhex(basis["matrix_hex"]))
    c = struct.unpack("<24h", bytes.fromhex(basis["cc1_hex"])[:48])
    matrices = [[list(m[p * 96 + s * 6:p * 96 + s * 6 + 6]) for s in range(16)] for p in range(3)]
    chroma = [list(c[:8])] + [[_signed16(c[i] + c[p * 8 + i]) for i in range(8)] for p in (1, 2)]
    return matrices, chroma


def normalize_recipe(value):
    """Return a detached canonical object; None explicitly disables all stages."""
    if value is None:
        return None
    _keys(value, ("schema", "abi_sha256", "parameter", "domains", "basis", "gamma", "matrix", "cc1"), "recipe")
    if (value["schema"], value["abi_sha256"]) not in ((v[0], v[2]) for v in CONTRACTS.values()):
        raise RecipeError("unsupported native recipe ABI")
    _integer(value["parameter"], 0, 0, "parameter")
    if type(value["domains"]) is not list or len(value["domains"]) != 2 or any(type(x) is not int for x in value["domains"]) or value["domains"] != [0, 1]:
        raise RecipeError("unsupported native domain contract")
    basis = normalize_basis(value["basis"])
    old_matrix, old_cc1 = basis_values(basis)
    for index, curve in enumerate(_array(value["gamma"], 14, "gamma")):
        _keys(curve, ("template_id", "y"), "gamma record")
        _integer(curve["template_id"], TEMPLATE_IDS[index], TEMPLATE_IDS[index], "template ID")
        y = _array(curve["y"], 129, "Gamma Y")
        for v in y:
            _integer(v, 0, 0x3ffff, "Gamma ordinate")
        if y[0] != 0 or any(a > b for a, b in zip(y, y[1:])):
            raise RecipeError("Gamma must start at zero and be monotone, including its endpoint")
    for p, plane in enumerate(_array(value["matrix"], 3, "matrix planes")):
        for s, row in enumerate(_array(plane, 16, "matrix selectors")):
            row = _array(row, 6, "matrix coefficients")
            for v in row:
                _integer(v, -32768, 32767, "matrix coefficient")
            d = [v - old_matrix[p][s][j] for j, v in enumerate(row)]
            a, b, c, d0, e, f = d
            for v in (a+b, -a, -b, -c, c+d0, -d0, -e, -f, e+f):
                _integer(v, -32768, 32767, "expanded matrix delta")
    for p, plane in enumerate(_array(value["cc1"], 3, "CC1 planes")):
        for j, v in enumerate(_array(plane, 8, "CC1 channels")):
            _integer(v, 0 if j >= 4 else -32768, 1023 if j >= 4 else 32767, "CC1 value")
            _integer(v-old_cc1[p][j], -32768, 32767, "CC1 delta")
    return copy.deepcopy(value)


def recipe_contract(value):
    """Return the explicit revision, or None for a complete native reset."""
    value = normalize_recipe(value)
    if value is None:
        return None
    return next(version for version, item in CONTRACTS.items() if item[0] == value['schema'])


def resolve_contract(recipes, contract=None):
    """Keep reset-only envelopes explicit and prohibit mixed active revisions."""
    versions = {recipe_contract(value) for value in recipes} - {None}
    if len(versions) > 1:
        raise RecipeError('mixed native contracts require explicit migration')
    if contract is None:
        contract = next(iter(versions), VERSION)
    if type(contract) is not int or contract not in CONTRACTS or versions - {contract}:
        raise RecipeError('native contract differs from its recipes')
    return contract


def migrate_to_absolute(value):
    """Explicitly opt out of revision-1 live-basis equality; retain all numbers.

    This changes eligibility, not a pixel prediction or firmware capability.
    New readers/builders never call this function implicitly.
    """
    value = normalize_recipe(value)
    if value is None:
        return None
    if recipe_contract(value) != VERSION:
        raise RecipeError('only revision-1 recipes can be explicitly migrated')
    value.update(schema=ABSOLUTE_SCHEMA, abi_sha256=ABSOLUTE_ABI_SHA256)
    return normalize_recipe(value)


def migrate_to_profile(value):
    """Explicitly allow the verified parameter-21 path for an absolute recipe."""
    value = normalize_recipe(value)
    if value is None:
        return None
    if recipe_contract(value) != ABSOLUTE_VERSION:
        raise RecipeError('profile migration requires revision-2 absolute recipes')
    value.update(schema=PROFILE_SCHEMA, abi_sha256=PROFILE_ABI_SHA256)
    return normalize_recipe(value)


def neutral_recipe(basis=None, *, contract=VERSION):
    """A numerically neutral recipe relative to the explicitly supplied basis.

    The default basis is the dated historical parameter-0 snapshot. It still
    is authoring data. Revision 1 additionally requires runtime equality;
    revision 2 does not promise visual neutrality against an arbitrary bank.
    """
    basis = normalize_basis(_ASSET["basis"] if basis is None else basis)
    matrix, cc1 = basis_values(basis)
    contract = resolve_contract([], contract)
    schema, unused_magic, abi = CONTRACTS[contract]
    value = dict(schema=schema, abi_sha256=abi, parameter=0, domains=[0, 1], basis=basis,
                 gamma=[dict(template_id=t, y=list(_ASSET["gamma_templates"][t]["y"])) for t in TEMPLATE_IDS],
                 matrix=matrix, cc1=cc1)
    return normalize_recipe(value)


def blend_recipe(base, target, strength):
    """Nearest-even integer interpolation, not a perceptual color blend."""
    base, target = normalize_recipe(base), normalize_recipe(target)
    if base is None or target is None:
        raise RecipeError("blend requires two explicit recipes; use scale_recipe for reset")
    if type(strength) not in (int, float) or not math.isfinite(strength) or not 0 <= strength <= 1:
        raise RecipeError("native strength must be in 0..1")
    for key in ("abi_sha256", "parameter", "domains", "basis"):
        if base[key] != target[key]:
            raise RecipeError("cannot blend different native bases or contexts")
    if strength == 0:
        return base
    if strength == 1:
        return target
    ratio = Fraction(str(strength))
    mix = lambda a, b: round(a + (b-a) * ratio)
    out = copy.deepcopy(target)
    for i in range(14):
        out["gamma"][i]["y"] = [mix(a, b) for a, b in zip(base["gamma"][i]["y"], target["gamma"][i]["y"])]
    out["matrix"] = [[[mix(a, b) for a, b in zip(ra, rb)] for ra, rb in zip(pa, pb)] for pa, pb in zip(base["matrix"], target["matrix"])]
    out["cc1"] = [[mix(a, b) for a, b in zip(pa, pb)] for pa, pb in zip(base["cc1"], target["cc1"])]
    return normalize_recipe(out)


def scale_recipe(target, strength):
    target = normalize_recipe(target)
    if type(strength) not in (int, float) or not math.isfinite(strength) or not 0 <= strength <= 1:
        raise RecipeError("native strength must be in 0..1")
    if target is None or strength == 0:
        return None
    return blend_recipe(neutral_recipe(target["basis"], contract=recipe_contract(target)), target, strength)


def encode_recipe(value):
    value = normalize_recipe(value)
    if value is None:
        return bytes(RECORD_SIZE)
    out = bytearray(RECORD_SIZE)
    version = recipe_contract(value)
    unused_schema, magic, abi = CONTRACTS[version]
    struct.pack_into("<8s6I", out, 0, magic, version, RECORD_SIZE, 0, 3, 14, 0)
    out[32:64] = bytes.fromhex(abi)
    out[64:96] = bytes.fromhex(value["basis"]["sha256"])
    out[BASIS_MATRIX_OFFSET:BASIS_CC1_OFFSET] = bytes.fromhex(value["basis"]["matrix_hex"])
    out[BASIS_CC1_OFFSET:TEMPLATE_OFFSET] = bytes.fromhex(value["basis"]["cc1_hex"])
    struct.pack_into("<14I", out, TEMPLATE_OFFSET, *TEMPLATE_IDS)
    struct.pack_into("<1806I", out, GAMMA_OFFSET, *(y for g in value["gamma"] for y in g["y"]))
    struct.pack_into("<288h", out, MATRIX_OFFSET, *(v for p in value["matrix"] for s in p for v in s))
    struct.pack_into("<24h", out, CC1_OFFSET, *(v for p in value["cc1"] for v in p))
    return bytes(out)


def decode_recipe(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) != RECORD_SIZE:
        raise RecipeError("native record extent differs")
    raw = bytes(raw)
    if not any(raw):
        return None
    version = struct.unpack_from('<I', raw, 8)[0]
    if version not in CONTRACTS or struct.unpack_from("<8s6I", raw) != (CONTRACTS[version][1], version, RECORD_SIZE, 0, 3, 14, 0):
        raise RecipeError("native record header differs")
    if any(raw[96:128]) or any(raw[824:832]) or any(raw[USED_BYTES:]):
        raise RecipeError("native record reserved bytes must be zero")
    m = struct.unpack_from("<288h", raw, MATRIX_OFFSET)
    c = struct.unpack_from("<24h", raw, CC1_OFFSET)
    out = dict(schema=CONTRACTS[version][0], abi_sha256=raw[32:64].hex(), parameter=0, domains=[0, 1],
               basis=dict(matrix_hex=raw[128:704].hex(), cc1_hex=raw[704:768].hex(), sha256=raw[64:96].hex()),
               gamma=[dict(template_id=struct.unpack_from("<I", raw, TEMPLATE_OFFSET+4*i)[0],
                           y=list(struct.unpack_from("<129I", raw, GAMMA_OFFSET+516*i))) for i in range(14)],
               matrix=[[list(m[p*96+s*6:p*96+s*6+6]) for s in range(16)] for p in range(3)],
               cc1=[list(c[p*8:p*8+8]) for p in range(3)])
    result = normalize_recipe(out)
    if encode_recipe(result) != raw:
        raise RecipeError("native record canonical encoding differs")
    return result
