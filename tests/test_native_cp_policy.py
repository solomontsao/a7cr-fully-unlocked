"""Actual compiled classifier/controller with synthetic package inputs, no devices."""
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import zlib

import pytest

from tools.native_recipe.cp_pack import PROPOSED_VA, PACK_BYTES, GRIDS_OFFSET
from tools.native_recipe.cp_policy import (build_policy, ADMISSION_BYTES, POLICY_VA,
    INVALID, LEGACY, RESET, RESIDUAL_ONLY, NATIVE)
from tools.native_recipe.cp_runtime import build_runtime
from tools.native_recipe.cp_runtime_probe import RuntimeMachine
from tools.native_recipe.schema import neutral_recipe


def fnv(raw):
    value = 2166136261
    for byte in raw:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


@pytest.fixture(scope='module')
def compiled():
    controller = build_runtime()
    assert controller.base + len(controller.code) <= POLICY_VA
    policy = build_policy(controller.entries['nr_validate_pack'])
    fragments = json.loads((Path(__file__).parent/'fixtures/native-source.json').read_text())
    templates = tuple(bytes.fromhex(x['raw_hex']) for x in fragments['templates'])
    routes = bytes.fromhex(fragments['table_routes']['raw_hex'])
    return controller, policy, templates, routes


@pytest.fixture
def machine(compiled):
    controller, policy, templates, routes = compiled
    # RuntimeMachine executes real Thumb code and verifies return/SP/r4-r11.
    image = SimpleNamespace(base=controller.base, code=controller.code,
        entries={**controller.entries, 'nr_classify': policy.entry})
    machine = RuntimeMachine(image, templates, routes)
    machine.u.mem_write(policy.base, policy.code)
    machine.configure_basis(neutral_recipe())
    raw = b'A7L6' + struct.pack('<I', 0x10006)
    grids = [bytes([slot])*1215 for slot in range(6)]
    raw += struct.pack('<6I', *(fnv(grid) for grid in grids)) + b''.join(grids)
    machine.u.mem_write(0x110000, bytes(raw))
    return machine


def classify(machine, slot):
    output = machine.token
    machine.u.mem_write(output, b'\xa5' * ADMISSION_BYTES)
    mode = machine.call('nr_classify', output, slot)
    fields = struct.unpack('<6I', machine.u.mem_read(output, ADMISSION_BYTES))
    assert fields[0] == mode
    return mode, fields


def test_immutable_boot_validation_only_reuses_the_read_only_data(compiled):
    from unicorn import UC_HOOK_CODE, UC_PROT_READ
    from tools.native_recipe.cp_pack import NATIVE_TABLE_VA, NATIVE_ROUTES_VA, TEMPLATE_POINTERS
    from tools.native_recipe.cp_memory import RECEIPT_VA
    _, _, templates, routes = compiled
    controller = build_runtime(immutable=True)
    assert controller.base+len(controller.code) <= 0x124800
    policy = build_policy(controller.entries['nr_validate_pack'])
    image = SimpleNamespace(base=controller.base, code=controller.code,
        entries={**controller.entries, 'nr_classify': policy.entry})
    cold_calls = []
    def boot(bad):
        m = RuntimeMachine(image, templates, routes)
        m.u.mem_write(policy.base, policy.code)
        raw = m.load_recipes([None]*5+[neutral_recipe(contract=2)], contract=2)
        if bad:
            m.u.mem_write(PROPOSED_VA+len(raw)-1, b'\x80')
        m.u.mem_protect(PROPOSED_VA, (len(raw)+4095)&~4095, UC_PROT_READ)
        at = controller.entries['nr_validate_full']
        m.u.hook_add(UC_HOOK_CODE, lambda *_: cold_calls.append(True), begin=at, end=at)
        return m
    m = boot(False)
    for slot in (5, 1, 5, 0, 5):
        assert classify(m, slot)[0] == (NATIVE if slot==5 else RESET)
    assert len(cold_calls)==1
    for address in (NATIVE_TABLE_VA+17, NATIVE_ROUTES_VA+167,
                    *(base+offset for base in TEMPLATE_POINTERS for offset in (516,575))):
        value = m.u.mem_read(address,1)[0]
        m.u.mem_write(address,bytes([value^1]))
        assert classify(m,5)[0]==INVALID
        m.u.mem_write(address,bytes([value]))
        assert classify(m,5)[0]==NATIVE
    assert len(cold_calls)==1
    m = boot(True)
    assert classify(m,5)[0]==classify(m,0)[0]==INVALID
    assert len(cold_calls)==3 and m.u.mem_read(RECEIPT_VA,8)==bytes(8)


@pytest.mark.parametrize('slot', range(6))
def test_complete_zero_native_window_allows_only_valid_legacy(machine, slot):
    mode, fields = classify(machine, slot)
    assert mode == LEGACY
    assert fields == (LEGACY, slot, 0, 0, 0x110020 + slot*1215, 0)


@pytest.mark.parametrize('where', [0, 4, 8, 32, 7321])
def test_bad_legacy_window_never_admits(machine, where):
    raw = bytearray(machine.u.mem_read(0x110000, 7322))
    raw[where] ^= 1
    machine.u.mem_write(0x110000, bytes(raw))
    assert classify(machine, 0) == (INVALID, (0,)*6)


def test_canonical_range_is_checked_even_with_recomputed_legacy_fnv(machine):
    raw = bytearray(machine.u.mem_read(0x110000, 7322))
    raw[32+5*1215] = 64
    struct.pack_into('<I', raw, 8+5*4, fnv(raw[32+5*1215:]))
    machine.u.mem_write(0x110000, bytes(raw))
    assert classify(machine, 0) == (INVALID, (0,)*6)


@pytest.mark.parametrize('where', [0, 16, 0x1000, PACK_BYTES-1])
def test_nonzero_native_window_never_silently_uses_old_grid(machine, where):
    machine.u.mem_write(PROPOSED_VA+where, b'\x01')
    assert classify(machine, 0) == (INVALID, (0,)*6)


@pytest.mark.parametrize('slot', range(6))
def test_valid_native_reset_and_residual_only_have_distinct_policies(machine, slot):
    grids = [bytes(1215)]*6
    raw = machine.load_recipes([None]*6, grids, contract=2)
    crc = struct.unpack_from('<I', raw, 64)[0]
    assert classify(machine, slot) == (RESET, (RESET, slot, crc, 0, 0, 0))
    grids[slot] = bytes([255])*1215
    raw = machine.load_recipes([None]*6, grids, contract=2)
    crc = struct.unpack_from('<I', raw, 64)[0]
    assert classify(machine, slot) == (RESIDUAL_ONLY,
        (RESIDUAL_ONLY, slot, crc, 0, PROPOSED_VA+GRIDS_OFFSET+slot*1215, 0))


@pytest.mark.parametrize('slot', range(6))
def test_native_policy_binds_all_four_components_to_one_record(machine, slot):
    recipes = [None]*6
    recipes[slot] = neutral_recipe(contract=2)
    raw = machine.load_recipes(recipes, [bytes([3])*1215]*6)
    crc = struct.unpack_from('<I', raw, 64)[0]
    assert classify(machine, slot) == (NATIVE,
        (NATIVE, slot, crc, PROPOSED_VA+0x1000+slot*0x2600,
         PROPOSED_VA+GRIDS_OFFSET+slot*1215, PROPOSED_VA+0x8a8+slot*8))


def test_repaired_crc_does_not_authorize_invalid_native_semantics(machine):
    raw = bytearray(machine.load_recipes([neutral_recipe(contract=2)]*6))
    raw[0x1000+9616] = 1
    struct.pack_into('<I', raw, 64, 0)
    struct.pack_into('<I', raw, 64, zlib.crc32(raw))
    machine.u.mem_write(PROPOSED_VA, bytes(raw))
    assert classify(machine, 0) == (INVALID, (0,)*6)


@pytest.mark.parametrize('slot', [6, 0xffffffff])
def test_invalid_slot_clears_a_previous_output_without_dereferencing_records(machine, slot):
    assert classify(machine, slot) == (INVALID, (0,)*6)


def test_classifier_does_not_claim_producer_or_dynamic_basis_eligibility(machine):
    machine.load_recipes([neutral_recipe(contract=2)]*6)
    machine.u.mem_write(0x1794e60+0x1e0, bytes([0xff])*576)
    assert classify(machine, 0)[0] == NATIVE
    # Revision 2 has no live-basis-equality condition. Producer/context and
    # complete-generation checks remain separate. The historical token API
    # deliberately accepts only revision 1 and cannot reinterpret revision 2.
    machine.set_request()
    assert machine.prepare() == 0


@pytest.mark.parametrize('active', [False, True])
def test_old_v8_contract_is_valid_but_never_admitted_as_absolute(machine, active):
    machine.load_recipes([neutral_recipe() if active else None]*6)
    assert machine.call('nr_validate_pack') == 1
    assert classify(machine, 0) == (INVALID, (0,)*6)
