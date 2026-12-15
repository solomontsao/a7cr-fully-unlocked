"""Compile a bounded A7CR native-stage image, without patching a CP executable.

The image is a research/runtime data contract. Compilation does not certify the
prospective BOOT allocation, install its consumers, or make a flashable firmware.
Code/lifetime/activation acceptance must precede any installation integration.
"""
from __future__ import annotations

import hashlib
import struct
import zlib

from .schema import CONTRACTS, TEMPLATE_IDS, basis_values, normalize_recipe, resolve_contract

CP_SHA256 = '1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c'
CP_BYTES = 18085024
CP_BASE = 0x108000
PROPOSED_FILE_OFFSET = 0xA000
PROPOSED_VA = CP_BASE + PROPOSED_FILE_OFFSET
PACK_BYTES = 0x11280
MAGIC = b'A7NRRUN1'
ABSOLUTE_MAGIC = b'A7NRRUN2'
PROFILE_MAGIC = b'A7NRRUN3'
SD270_MAGIC = b'A7NRRUN4'
HEADER_BYTES = 0x100
TABLE_OFFSET = 0x100
NATIVE_ROWS = 52
TOTAL_ROWS = 64
ROUTES_OFFSET = 0x800
CUSTOM_ROUTES_OFFSET = ROUTES_OFFSET + 21 * 8
DIRECTORY_OFFSET = 0x900
RECORDS_OFFSET = 0x1000
RECORD_BYTES = 0x2600
GRIDS_OFFSET = 0xF400
GRID_BYTES = 1215
MATRIX_DELTA_BYTES = 864
CC1_DELTA_OFFSET = 864
GAMMA_OFFSET = 912
BASIS_MATRIX_OFFSET = 8976
BASIS_CC1_OFFSET = 9552
RECORD_USED_BYTES = 9616
NATIVE_TABLE_VA = 0x1208220
NATIVE_ROUTES_VA = 0x12087D0
TEMPLATE_POINTERS = (0xE050C4, 0xE05304, 0xE062C4)
TEMPLATE_SHA256 = (
    '0e2b1d1da8201474f351ecc18a49c9f1e4df6ad597984a965e7c06c23ebd1b50',
    '6cb6c94bbb2e59a8398b7fbfbaedcf8e4a49834bd7e6368f261ec7586986443b',
    'e34e307eca6ae13116f6207dc088a7123501ace18cd5f52dfea376d4e897f6c1',
)
TABLE_ROUTES_SHA256 = '04ffe46d99562900270647a318ec33346c915d4b0f1b0838161054d847b12e95'


class CPContractError(ValueError):
    pass


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _fnv(raw):
    value = 2166136261
    for byte in raw:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


def source_records(cp):
    """Verify the original 2.53 source, never infer an ABI from a file length."""
    if not isinstance(cp, (bytes, bytearray)) or len(cp) != CP_BYTES or _sha(cp) != CP_SHA256:
        raise CPContractError('Exact default-table A7CR 2.53 CP is required')
    templates = []
    for pointer, expected in zip(TEMPLATE_POINTERS, TEMPLATE_SHA256):
        record = bytes(cp[pointer - CP_BASE:pointer - CP_BASE + 576])
        if _sha(record) != expected:
            raise CPContractError('Native Gamma template differs')
        templates.append(record)
    table = bytes(cp[NATIVE_TABLE_VA - CP_BASE:NATIVE_ROUTES_VA - CP_BASE])
    routes = bytes(cp[NATIVE_ROUTES_VA - CP_BASE:NATIVE_ROUTES_VA - CP_BASE + 168])
    if len(table) != NATIVE_ROWS * 28 or struct.unpack_from('<4I', routes, 19 * 8) != (48, 50, 49, 51):
        raise CPContractError('A7CR native table/FL2/FL3 route contract differs')
    return tuple(templates), table, routes


def _expand_delta(values):
    a, b, c, d, e, f = values
    result = (a + b, -a, -b, -c, c + d, -d, -e, -f, e + f)
    if any(not -32768 <= x <= 32767 for x in result):
        raise CPContractError('Native expanded matrix delta overflows int16')
    return result


def compile_record(recipe, templates):
    """Retain A7CR metadata, and compile explicit-basis numeric target deltas."""
    recipe = normalize_recipe(recipe)
    if recipe is None:
        return bytes(RECORD_BYTES)
    if len(templates) != 3 or tuple(_sha(x) for x in templates) != TEMPLATE_SHA256:
        raise CPContractError('Unrecognized pointer-bearing A7CR templates')
    old_matrix, old_cc1 = basis_values(recipe['basis'])
    matrix = []
    for selector in range(16):
        for plane in range(3):
            matrix.extend(_expand_delta([recipe['matrix'][plane][selector][j] - old_matrix[plane][selector][j] for j in range(6)]))
    cc1 = [recipe['cc1'][p][j] - old_cc1[p][j] for p in range(3) for j in range(8)]
    out = bytearray(RECORD_BYTES)
    struct.pack_into('<432h24h', out, 0, *matrix, *cc1)
    for index, curve in enumerate(recipe['gamma']):
        record = bytearray(templates[curve['template_id']])
        y = curve['y']
        struct.pack_into('<129I', record, 0, *y)
        struct.pack_into('<I', record, 0x220, y[-1])
        at = GAMMA_OFFSET + index * 576
        out[at:at + 576] = record
    out[BASIS_MATRIX_OFFSET:BASIS_CC1_OFFSET] = bytes.fromhex(recipe['basis']['matrix_hex'])
    out[BASIS_CC1_OFFSET:RECORD_USED_BYTES] = bytes.fromhex(recipe['basis']['cc1_hex'])
    return bytes(out)


def compile_pack(cp, recipes, grids, *, contract=None):
    """Return a non-executable data image and its research-only layout report.

    Residual grids are inside the image's CRC and directory, so an eventual
    joint gate can reject every custom stage when a native recipe is invalid.
    None is explicit legacy/native reset, not an all-zero absolute target.
    """
    templates, native_table, routes = source_records(cp)
    return compile_pack_records(templates, native_table + routes, recipes, grids, contract=contract)


def compile_pack_records(templates, table_routes, recipes, grids, *, contract=None):
    """Compile only from hash-pinned fragments of the same exact A7CR CP.

    This entry point makes independent C/Python and CI checks possible without
    distributing the entire executable. It does not relax source identity or
    attest that a target CP executable is compatible with the resulting image.
    """
    templates = tuple(bytes(x) for x in templates)
    table_routes = bytes(table_routes)
    if (len(templates) != 3 or tuple(_sha(x) for x in templates) != TEMPLATE_SHA256
            or len(table_routes) != 1624 or _sha(table_routes) != TABLE_ROUTES_SHA256):
        raise CPContractError('Native fragments differ from the pinned A7CR CP')
    native_table, routes = table_routes[:1456], table_routes[1456:]
    if len(recipes) != 6 or len(grids) != 6:
        raise CPContractError('Exactly six recipes and six residual grids are required')
    recipes = [normalize_recipe(x) for x in recipes]
    contract = resolve_contract(recipes, contract)
    grids = tuple(bytes(x) for x in grids)
    if any(len(x) != GRID_BYTES or any(64 <= y < 192 for y in x) for x in grids):
        raise CPContractError('Expected six canonical signed-seven-bit residual grids')
    if contract == 4 and any(recipe is None and any(grid) for recipe, grid in zip(recipes, grids)):
        raise CPContractError('2.70 reset requires both the complete recipe and residual to be zero')
    out = bytearray(PACK_BYTES)
    mask = sum(1 << i for i, value in enumerate(recipes) if value is not None)
    struct.pack_into('<8s6I', out, 0, {1: MAGIC, 2: ABSOLUTE_MAGIC, 3: PROFILE_MAGIC, 4: SD270_MAGIC}[contract],
                     contract, PACK_BYTES, mask, 6, RECORD_BYTES, 0)
    out[32:64] = bytes.fromhex(CONTRACTS[contract][2])
    struct.pack_into('<I', out, 68, zlib.crc32(native_table))
    out[80:112] = bytes.fromhex(CP_SHA256)
    struct.pack_into('<7I', out, 112, PROPOSED_VA + TABLE_OFFSET, NATIVE_ROWS, TOTAL_ROWS,
                     PROPOSED_VA + ROUTES_OFFSET, PROPOSED_VA + CUSTOM_ROUTES_OFFSET,
                     PROPOSED_VA + RECORDS_OFFSET, PROPOSED_VA + GRIDS_OFFSET)
    out[TABLE_OFFSET:TABLE_OFFSET + len(native_table)] = native_table
    out[ROUTES_OFFSET:CUSTOM_ROUTES_OFFSET] = routes
    for slot, (recipe, grid) in enumerate(zip(recipes, grids)):
        at = RECORDS_OFFSET + slot * RECORD_BYTES
        record = compile_record(recipe, templates)
        out[at:at + RECORD_BYTES] = record
        grid_at = GRIDS_OFFSET + slot * GRID_BYTES
        out[grid_at:grid_at + GRID_BYTES] = grid
        struct.pack_into('<4I', out, DIRECTORY_OFFSET + slot * 16,
                         PROPOSED_VA + grid_at, PROPOSED_VA + at, _fnv(record), _fnv(grid))
        struct.pack_into('<2I', out, CUSTOM_ROUTES_OFFSET + slot * 8, 52 + slot * 2, 53 + slot * 2)
        for column in range(14):
            struct.pack_into('<I', out, TABLE_OFFSET + (52 + slot * 2) * 28 + column * 4,
                             PROPOSED_VA + at + GAMMA_OFFSET + column * 576)
    struct.pack_into('<I', out, 64, zlib.crc32(out))
    report = dict(schema='a7cr-native-cp-data-prototype/1', bytes=PACK_BYTES, sha256=_sha(out), mask=mask,
                  proposed_file_offset=PROPOSED_FILE_OFFSET, proposed_va=PROPOSED_VA,
                  native_rows_preserved=52, native_routes_preserved=21,
                  record_bytes=RECORD_BYTES, native_contract=contract,
                  native_abi_sha256=CONTRACTS[contract][2],
                  native_basis_runtime_equality_required=contract == 1,
                  new_layout_proposal_only=True, consumers_installed=False,
                  allocation_lifetime_accepted=False, joint_activation_accepted=False,
                  flashable_firmware=False, camera_io=False)
    return bytes(out), report


def verify_pack(cp, raw, recipes, grids, *, contract=None):
    """Byte-exact reconstruction, including canonical metadata and pointers."""
    expected, report = compile_pack(cp, recipes, grids, contract=contract)
    if bytes(raw) != expected:
        raise CPContractError('Runtime data image differs from its complete portable recipe and residuals')
    return report
