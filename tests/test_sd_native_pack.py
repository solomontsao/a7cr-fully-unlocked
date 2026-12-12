"""Differential CP data compilation. These are not executable/flash tests."""
import copy
import ctypes
import hashlib
import json
from pathlib import Path
import struct

import pytest

from tools.native_recipe import cp_pack
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.a7cr6 import A7CR6, build as legacy_build
from tools.sd_lut.native_bin import build

ROOT = Path(__file__).resolve().parents[1]
V7 = (ROOT/'bin_studio/assets/default-A7CR6.BIN').read_bytes()
FIXTURE = json.loads((ROOT/'tests/fixtures/native-source.json').read_text())
TEMPLATES = tuple(bytes.fromhex(x['raw_hex']) for x in FIXTURE['templates'])
TABLE_ROUTES = bytes.fromhex(FIXTURE['table_routes']['raw_hex'])


def _compile(core, raw, templates=TEMPLATES, table_routes=TABLE_ROUTES, capacity=cp_pack.PACK_BYTES):
    core.lib.sync_compile_native_pack.argtypes = [ctypes.c_void_p, ctypes.c_uint,
        ctypes.c_char_p, ctypes.c_uint, ctypes.c_char_p, ctypes.c_uint, ctypes.c_char_p, ctypes.c_uint]
    output = ctypes.create_string_buffer(bytes([0x55])*cp_pack.PACK_BYTES)
    template_bytes = b''.join(templates)
    result = core.lib.sync_compile_native_pack(output, capacity, raw, len(raw),
        template_bytes, len(template_bytes), table_routes, len(table_routes))
    return result, output.raw[:cp_pack.PACK_BYTES]


def _recipes(mask):
    value = neutral_recipe()
    value['matrix'][2][15][5] += 6
    value['cc1'][2][4] += 7
    for curve in value['gamma']:
        curve['y'] = [y*3//2 for y in curve['y']]
    return [copy.deepcopy(value) if mask & (1 << i) else None for i in range(6)]


@pytest.mark.parametrize('mask', [0, 1, 2, 21, 42, 63])
def test_python_c_native_pack_byte_identical(compiled, mask):
    _, core, _ = compiled
    recipes = _recipes(mask)
    raw = build(V7, recipes)
    grids = [x[0] for x in A7CR6.parse(V7).tables]
    expected, report = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, recipes, grids)
    count, actual = _compile(core, raw)
    assert count == cp_pack.PACK_BYTES and actual == expected
    assert report['mask'] == mask and report['camera_io'] is False
    assert actual[cp_pack.TABLE_OFFSET:cp_pack.TABLE_OFFSET+1456] == TABLE_ROUTES[:1456]
    assert actual[cp_pack.ROUTES_OFFSET:cp_pack.ROUTES_OFFSET+168] == TABLE_ROUTES[1456:]
    assert struct.unpack_from('<4I', actual, cp_pack.ROUTES_OFFSET+19*8) == (48, 50, 49, 51)
    for slot, recipe in enumerate(recipes):
        at = cp_pack.RECORDS_OFFSET + cp_pack.RECORD_BYTES*slot
        if recipe is None:
            assert actual[at:at+cp_pack.RECORD_BYTES] == bytes(cp_pack.RECORD_BYTES)
        else:
            for i, curve in enumerate(recipe['gamma']):
                y = struct.unpack_from('<129I', actual, at+cp_pack.GAMMA_OFFSET+576*i)
                assert list(y) == curve['y']
                assert struct.unpack_from('<I', actual, at+cp_pack.GAMMA_OFFSET+576*i+0x220)[0] == y[-1]


@pytest.mark.parametrize('version', [6, 7])
def test_legacy_package_resets_all_native_records(compiled, version):
    _, core, _ = compiled
    doc = A7CR6.parse(V7)
    raw = legacy_build(doc.to_slots(), format_version=version)
    expected, _ = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, [None]*6, [x[0] for x in doc.tables])
    count, actual = _compile(core, raw)
    assert count == cp_pack.PACK_BYTES and actual == expected
    assert struct.unpack_from('<I', actual, 16)[0] == 0
    for slot in range(6):
        at = cp_pack.RECORDS_OFFSET + slot*cp_pack.RECORD_BYTES
        assert actual[at:at+cp_pack.RECORD_BYTES] == bytes(cp_pack.RECORD_BYTES)


@pytest.mark.parametrize('which', ['template0', 'template1', 'template2', 'table', 'route', 'short', 'capacity', 'bin'])
def test_source_contract_rejection_precedes_output_mutation(compiled, which):
    _, core, _ = compiled
    templates = list(TEMPLATES)
    table_routes = TABLE_ROUTES
    raw = build(V7, _recipes(63))
    capacity = cp_pack.PACK_BYTES
    if which.startswith('template'):
        i = int(which[-1]); changed = bytearray(templates[i]); changed[0x224] ^= 1; templates[i] = bytes(changed)
    elif which in ('table', 'route'):
        changed = bytearray(table_routes); changed[0 if which == 'table' else 1456] ^= 1; table_routes = bytes(changed)
    elif which == 'short':
        templates[0] = templates[0][:-1]
    elif which == 'capacity':
        capacity -= 1
    elif which == 'bin':
        changed = bytearray(raw); changed[128+64] ^= 1; raw = bytes(changed)
    status, output = _compile(core, raw, templates, table_routes, capacity)
    assert status < 0 and output == bytes([0x55])*cp_pack.PACK_BYTES


def test_fragment_fixture_hashes_and_extent_are_explicit():
    assert FIXTURE['fragment_bytes'] == 3352
    assert FIXTURE['source_cp_sha256'] == cp_pack.CP_SHA256
    assert tuple(hashlib.sha256(x).hexdigest() for x in TEMPLATES) == cp_pack.TEMPLATE_SHA256
    assert hashlib.sha256(TABLE_ROUTES).hexdigest() == '04ffe46d99562900270647a318ec33346c915d4b0f1b0838161054d847b12e95'
