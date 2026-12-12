"""Execute compiled Thumb joint eligibility with explicit CP fragments/RAM."""
import copy
import json
from pathlib import Path
import struct
import zlib

import pytest

from tools.native_recipe.cp_pack import (PROPOSED_VA, RECORDS_OFFSET, RECORD_BYTES,
    GAMMA_OFFSET, BASIS_MATRIX_OFFSET, BASIS_CC1_OFFSET, GRIDS_OFFSET, DIRECTORY_OFFSET)
from tools.native_recipe.cp_runtime import build_runtime, TOKEN_BYTES
from tools.native_recipe.cp_runtime_probe import RuntimeMachine
from tools.native_recipe.schema import neutral_recipe

ROOT = Path(__file__).resolve().parents[1]
FRAGMENTS = json.loads((ROOT/'tests/fixtures/native-source.json').read_text())
TEMPLATES = tuple(bytes.fromhex(x['raw_hex']) for x in FRAGMENTS['templates'])
TABLE_ROUTES = bytes.fromhex(FRAGMENTS['table_routes']['raw_hex'])


@pytest.fixture(scope='module')
def runtime():
    return build_runtime()


@pytest.fixture
def machine(runtime):
    m = RuntimeMachine(runtime, TEMPLATES, TABLE_ROUTES)
    m.configure_basis(neutral_recipe())
    m.set_request()
    return m


def _repair_checks(raw):
    raw = bytearray(raw)
    for slot in range(6):
        def fnv(data):
            h = 2166136261
            for b in data:
                h = (h ^ b) * 16777619 & 0xFFFFFFFF
            return h
        at = RECORDS_OFFSET + slot*RECORD_BYTES
        g = GRIDS_OFFSET + slot*1215
        struct.pack_into('<2I', raw, DIRECTORY_OFFSET+slot*16+8,
                         fnv(raw[at:at+RECORD_BYTES]), fnv(raw[g:g+1215]))
    struct.pack_into('<I', raw, 64, 0)
    struct.pack_into('<I', raw, 64, zlib.crc32(raw))
    return bytes(raw)


@pytest.mark.parametrize('slot', range(6))
def test_six_independent_slots_select_all_four_components(machine, slot):
    recipes = []
    for i in range(6):
        r = neutral_recipe()
        r['matrix'][0][0][0] += i
        r['cc1'][1][5] += i
        recipes.append(r)
    machine.load_recipes(recipes)
    machine.set_request(slot=slot, domain=slot % 2)
    assert machine.call('nr_validate_pack') == 1
    assert machine.prepare() == 1
    record = PROPOSED_VA + RECORDS_OFFSET + slot*RECORD_BYTES
    assert machine.components() == [record, record, PROPOSED_VA+0x8A8+slot*8,
                                    PROPOSED_VA+GRIDS_OFFSET+slot*1215]


@pytest.mark.parametrize('bank', [0, 1, 31, 56, 255])
def test_original_matrix_bank_addressing_and_clamp(machine, bank):
    machine.configure_basis(neutral_recipe(), matrix_bank=bank)
    machine.load_recipes([neutral_recipe()]+[None]*5)
    assert machine.prepare() == 1


@pytest.mark.parametrize('bank', [0, 1, 39, 40, 255])
def test_original_chroma_bank_addressing_and_clamp(machine, bank):
    machine.configure_basis(neutral_recipe(), cc1_bank=bank)
    machine.load_recipes([neutral_recipe()]+[None]*5)
    assert machine.prepare() == 1


@pytest.mark.parametrize('failure', ['matrix', 'cc1', 'override', 'bank32', 'bank55',
                                    'owner', 'epoch', 'slot', 'parameter', 'domain', 'root'])
def test_one_failure_disables_all_components_and_erases_previous_token(machine, failure):
    machine.load_recipes([neutral_recipe()]*6)
    assert machine.prepare() == 1 and all(machine.components())
    if failure == 'matrix':
        machine.u.mem_write(0x1794E60+0x1E0+575, b'\x01')
    elif failure == 'cc1':
        machine.u.mem_write(0x1792960+0x1250+63, b'\x01')
    elif failure == 'override':
        machine.configure_basis(neutral_recipe(), override=True)
    elif failure.startswith('bank'):
        machine.configure_basis(neutral_recipe(), matrix_bank=int(failure[4:]))
    elif failure == 'root':
        machine.u.mem_write(machine.context, bytes(4))
    else:
        machine.set_request(**{failure: {'owner': 0, 'epoch': 0, 'slot': 6,
                               'parameter': 21, 'domain': 2}[failure]})
    assert machine.prepare() == 0
    assert bytes(machine.u.mem_read(machine.token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)
    assert machine.components() == [0]*4


@pytest.mark.parametrize('failure', ['header', 'abi', 'source', 'mask', 'native_table_crc', 'native_table',
    'native_route', 'custom_route', 'gamma_pointer', 'directory_pointer', 'reserved',
    'record_padding', 'grid', 'gamma_metadata', 'gamma_decreasing', 'gamma_endpoint',
    'gamma_range', 'matrix_rowsum', 'matrix_target', 'cc1_target', 'disabled_record'])
def test_pack_corruption_rejected_even_with_recomputed_crc_and_fnv(machine, failure):
    raw = bytearray(machine.load_recipes([neutral_recipe()]+[None]*5))
    at = RECORDS_OFFSET
    offsets = {'header': 0, 'abi': 32, 'source': 80, 'native_table_crc': 68, 'native_table': 0x100,
        'native_route': 0x800, 'custom_route': 0x8A8, 'gamma_pointer': 0x100+52*28,
        'directory_pointer': 0x900, 'reserved': 0x8D8, 'record_padding': at+9616,
        'gamma_metadata': at+GAMMA_OFFSET+516, 'gamma_endpoint': at+GAMMA_OFFSET+544,
        'disabled_record': at+RECORD_BYTES}
    if failure in offsets:
        raw[offsets[failure]] ^= 1
    elif failure == 'mask':
        struct.pack_into('<I', raw, 16, 64)
    elif failure == 'grid':
        raw[GRIDS_OFFSET] = 127
    elif failure == 'gamma_decreasing':
        struct.pack_into('<I', raw, at+GAMMA_OFFSET+120*4, 0)
    elif failure == 'gamma_range':
        struct.pack_into('<I', raw, at+GAMMA_OFFSET+128*4, 0x40000)
        struct.pack_into('<I', raw, at+GAMMA_OFFSET+544, 0x40000)
    elif failure == 'matrix_rowsum':
        struct.pack_into('<h', raw, at, 1)
    elif failure == 'matrix_target':
        struct.pack_into('<3h', raw, at, 32767, -32768, 1)
    elif failure == 'cc1_target':
        struct.pack_into('<h', raw, at+864+8, 32767)
    machine.u.mem_write(PROPOSED_VA, _repair_checks(raw))
    assert machine.call('nr_validate_pack') == 0
    assert machine.prepare() == 0 and machine.components() == [0]*4


@pytest.mark.parametrize('failure', ['owner', 'epoch', 'context', 'slot', 'parameter', 'domain'])
def test_context_or_generation_mismatch_cannot_borrow_a_token(machine, failure):
    machine.load_recipes([neutral_recipe()]*6)
    assert machine.prepare() == 1
    original_request = bytes(machine.u.mem_read(machine.request, 24))
    machine.set_request(**{failure: {'owner': 0x22, 'epoch': 2, 'context': machine.context+8,
        'slot': 1, 'parameter': 1, 'domain': 1}[failure]})
    assert machine.components() == [0]*4
    machine.u.mem_write(machine.request, original_request)
    assert machine.components() == [0]*4
    assert bytes(machine.u.mem_read(machine.token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)
    assert machine.prepare() == 1 and all(machine.components())


def test_interleaved_owners_have_independent_tokens(machine):
    machine.load_recipes([neutral_recipe()]*6)
    request2, token2 = machine.request+64, machine.token+64
    machine.set_request(slot=1, epoch=2, owner=0x2222, at=request2)
    assert machine.prepare() == machine.prepare(token2, request2) == 1
    a, b = machine.components(), machine.components(token2, request2)
    assert all(a) and all(b) and a != b
    assert machine.components(token2, machine.request) == [0]*4
    assert machine.components(token2, request2) == [0]*4
    assert machine.components() == a
    assert machine.prepare(token2, request2) == 1
    machine.call('nr_end', machine.token)
    assert machine.components() == [0]*4
    assert machine.components(token2, request2) == b


@pytest.mark.parametrize('failure', ['matrix_bank', 'cc1_bank', 'matrix_basis', 'cc1_basis', 'override'])
def test_live_native_change_revokes_transaction_without_automatic_revival(machine, failure):
    machine.load_recipes([neutral_recipe()]*6)
    assert machine.prepare() == 1 and all(machine.components())
    addresses = {'matrix_bank': 0x1794E60+0x196, 'cc1_bank': 0x1792960+0x1200,
                 'matrix_basis': 0x1794E60+0x1E0, 'cc1_basis': 0x1792960+0x1250}
    if failure == 'override':
        machine.configure_basis(neutral_recipe(), override=True)
    else:
        at = addresses[failure]
        old = bytes(machine.u.mem_read(at, 1))
        machine.u.mem_write(at, bytes([old[0] ^ 1]))
    assert machine.components() == [0]*4
    assert bytes(machine.u.mem_read(machine.token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)
    if failure == 'override':
        machine.configure_basis(neutral_recipe())
    else:
        machine.u.mem_write(at, old)
    assert machine.components() == [0]*4
    assert machine.prepare() == 1 and all(machine.components())


@pytest.mark.parametrize('mode', ['legacy_reset', 'all_zero', 'package_changed', 'token_corrupt'])
def test_reset_or_changed_package_never_retains_previous_custom_state(machine, mode):
    machine.load_recipes([neutral_recipe()]*6)
    assert machine.prepare() == 1
    if mode == 'legacy_reset':
        machine.load_recipes([None]*6)
        assert machine.call('nr_validate_pack') == 1
    elif mode == 'all_zero':
        machine.u.mem_write(PROPOSED_VA, bytes(0x11280))
    elif mode == 'token_corrupt':
        machine.u.mem_write(machine.token+32, bytes(4))
    else:
        changed = copy.deepcopy(neutral_recipe())
        changed['matrix'][0][0][0] += 1
        machine.load_recipes([changed]*6)
    assert machine.components() == [0]*4
    if mode in ('legacy_reset', 'all_zero'):
        assert machine.prepare() == 0
        assert bytes(machine.u.mem_read(machine.token, TOKEN_BYTES)) == bytes(TOKEN_BYTES)


def test_controller_has_no_unowned_runtime_globals(runtime):
    assert runtime.base == 0x124000 and 0 < len(runtime.code) <= 0x4000
    assert set(runtime.entries) == {'nr_validate_pack', 'nr_prepare', 'nr_component', 'nr_end'}
