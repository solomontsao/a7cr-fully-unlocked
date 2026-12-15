"""Revision migration and actual AP instructions; descriptors are synthetic.

No fixture descriptor is an installable firmware capability. These cases prove
format agreement and filesystem transactions, not CP worker/publication safety.
"""
import ctypes
import hashlib
import struct

import pytest

from tools.native_recipe import cp_pack
from tools.native_recipe.capability import decode_capability, require_package_contract
from tools.native_recipe.schema import (ABI_SHA256, ABSOLUTE_ABI_SHA256, CONTRACTS,
    RecipeError, decode_recipe, encode_recipe, migrate_to_absolute, neutral_recipe)
from tools.sd_lut.a7cr6 import A7CR6, FormatError, fnv1a32
from tools.sd_lut.native_bin import NativeBIN, NATIVE_OFFSET, _digest, build, migrate_native_contract
from tools.sd_lut.runtime.emulate import Machine, PowerCut
from tools.sd_lut.runtime.oracle import check_resources
from test_sd_native_pack import _compile
from test_sd_native_transaction import (BIN, BIN7, CP, JOURNAL, CAPABILITY, WINDOW,
    WINDOW_BYTES, TEMPLATES, TABLE_ROUTES, capable_fixture, raw, transaction_events, assert_clean)


def descriptor(contract):
    """Test precondition only, not a production capability emitter."""
    return struct.pack('<8s6I32s', f'A7NRAP0{contract}'.encode('ascii'),
        contract, WINDOW, WINDOW_BYTES, 0xA000, cp_pack.PACK_BYTES, 1,
        bytes.fromhex(CONTRACTS[contract][2]))


def package(contract, mask=63):
    r = neutral_recipe(contract=contract)
    r['matrix'][2][15][5] += 6
    r['cc1'][2][4] += 7
    for curve in r['gamma']:
        curve['y'] = [y*3//2 for y in curve['y']]
    return build(BIN7, [r if mask & (1 << s) else None for s in range(6)], native_contract=contract)


@pytest.mark.parametrize('mask,digest', [
    (0, '10459a76405f0d7f1c31dfcb74d53a4fb8bc57275f03bec8072fa32021d71d2f'),
    (1, '22d1e9b1766b26539e54c66ed8e92b56027478760d4cdfc389e527b00a357764'),
    (63, '961a89e278756954ba3a37013ae5afe0bc735b0769dedccaf15ec0397651bbee'),
])
def test_pre_migration_v8_golden_bytes_are_unchanged(mask, digest):
    # Digests independently captured from the pre-change HEAD encoder.
    data = build(BIN7, [neutral_recipe() if mask & (1 << s) else None for s in range(6)])
    assert hashlib.sha256(data).hexdigest() == digest
    doc = NativeBIN.parse(data)
    assert doc.native_contract == 1
    assert build(doc.legacy.raw, doc.native_recipes, native_contract=doc.native_contract) == data
    assert ABI_SHA256 == 'd38d78532b5eb5a0a27695422b3001a4e62791c3c801001140f40d18e4b030de'


@pytest.mark.parametrize('mask', [0, 1, 21, 63])
def test_explicit_migration_preserves_payloads_and_python_c_agree(compiled, mask):
    _, core, _ = compiled
    before = package(1, mask)
    after, report = migrate_native_contract(before)
    old, new = NativeBIN.parse(before), NativeBIN.parse(after)
    assert old.native_contract == 1 and new.native_contract == 2
    assert old.legacy.raw == new.legacy.raw and old.active_mask == new.active_mask == mask
    assert report['source_sha256'] == hashlib.sha256(before).hexdigest()
    assert report['target_sha256'] == hashlib.sha256(after).hexdigest()
    assert report['source_abi_sha256'] == ABI_SHA256 and report['target_abi_sha256'] == ABSOLUTE_ABI_SHA256
    assert not report['capability_descriptor_issued']
    for a, b in zip(old.native_recipes, new.native_recipes):
        if a is None:
            assert b is None
        else:
            assert {k:v for k,v in a.items() if k not in ('schema','abi_sha256')} == {k:v for k,v in b.items() if k not in ('schema','abi_sha256')}
            assert encode_recipe(a)[64:] == encode_recipe(b)[64:]
            assert decode_recipe(encode_recipe(b)) == b
    assert core.lib.sync_validate(after, len(after)) == 0
    assert build(new.legacy.raw, new.native_recipes, native_contract=2) == after
    grids = [x[0] for x in new.legacy.tables]
    expected, layout = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, new.native_recipes, grids, contract=2)
    n, actual = _compile(core, after)
    assert n == cp_pack.PACK_BYTES and actual == expected
    old_pack, _ = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, old.native_recipes, grids)
    assert actual[256:] == old_pack[256:]
    assert actual[:8] == b'A7NRRUN2' and struct.unpack_from('<I', actual, 8)[0] == 2
    assert layout['native_basis_runtime_equality_required'] is False


def test_no_implicit_mixed_contract_or_repeated_migration():
    with pytest.raises(FormatError, match='mixed native'):
        build(BIN7, [neutral_recipe(), neutral_recipe(contract=2)] + [None]*4)
    with pytest.raises(RecipeError, match='only revision-1'):
        migrate_to_absolute(neutral_recipe(contract=2))
    with pytest.raises(FormatError, match='revision-1'):
        migrate_native_contract(package(2))
    with pytest.raises(FormatError):
        migrate_native_contract(BIN7)


@pytest.mark.parametrize('mutation', ['envelope_only', 'record_only', 'old_abi', 'foreign_abi', 'unknown_revision'])
def test_resigned_contract_confusion_rejected_by_both_readers(compiled, mutation):
    _, core, _ = compiled
    data = bytearray(package(2, 1))
    if mutation == 'envelope_only': struct.pack_into('<I', data, 48, 1)
    elif mutation == 'record_only': data[NATIVE_OFFSET:NATIVE_OFFSET+9216] = encode_recipe(neutral_recipe())
    elif mutation == 'old_abi': data[NATIVE_OFFSET+32:NATIVE_OFFSET+64] = bytes.fromhex(ABI_SHA256)
    elif mutation == 'foreign_abi': data[NATIVE_OFFSET+32] ^= 1
    else: struct.pack_into('<I', data, 48, 4)
    data[64:96] = _digest(data)
    with pytest.raises(FormatError): NativeBIN.parse(bytes(data))
    assert core.lib.sync_validate(bytes(data), len(data)) < 0


@pytest.mark.parametrize('contract', [1, 2, 3])
def test_capability_decoders_bind_version_magic_abi_and_layout(compiled, contract):
    _, core, _ = compiled
    core.lib.sync_native_capability.argtypes = [ctypes.c_char_p, ctypes.c_uint]
    value = descriptor(contract)
    assert decode_capability(value).contract == contract
    assert core.lib.sync_native_capability(value, len(value)) == contract
    for at in (0, 7, 8, 12, 16, 20, 24, 28, 32, 63):
        changed = bytearray(value); changed[at] ^= 1
        with pytest.raises(ValueError): decode_capability(changed)
        assert core.lib.sync_native_capability(bytes(changed), len(changed)) < 0
    assert decode_capability(bytes(64)) is None
    assert core.lib.sync_native_capability(bytes(64), 64) == 0
    require_package_contract(value, BIN)
    require_package_contract(value, BIN7)
    require_package_contract(value, package(contract))
    with pytest.raises(ValueError, match='explicit migration'):
        require_package_contract(value, package(2 if contract == 1 else 1))
    if contract == 3:
        require_package_contract(value, package(2))
    else:
        with pytest.raises(ValueError, match='explicit migration'):
            require_package_contract(value, package(3))


def test_build_metadata_matches_python_and_ap_for_every_revision_pair(compiled):
    elf, _, report = compiled
    info = report['native_transaction']
    assert info['native_contracts'] == [1, 2, 3] and sorted(CONTRACTS) == [1, 2, 3, 4]
    assert info['capability_package_contract_must_match'] is False
    assert info['exact_match_exceptions'] == [{'capability': 3, 'package': 2}]
    assert info['accepted_v8_revisions_by_capability'] == {'1': [1], '2': [2], '3': [2, 3]}
    assert info['accepted_v9_revisions_by_capability'] == {}
    # This regression retains all historical v8 pairs. Revision 4 has a new
    # flat transport, whose complete cross-contract matrix is in test_sd_270.
    for cap in (1, 2, 3):
        for revision in (1, 2, 3):
            desc = descriptor(cap)
            payload = package(revision)
            languages, files = capable_fixture(elf)
            data = bytearray(files[CP].data)
            data[CAPABILITY:CAPABILITY+64] = desc
            files[CP].data = bytes(data)
            before = raw(files, files)
            machine = Machine(elf, languages, files, payload)
            status = machine.run()['status']
            if revision in info['accepted_v8_revisions_by_capability'][str(cap)]:
                assert require_package_contract(desc, payload).contract == cap
                assert status == 0
                assert_clean(machine)
            else:
                with pytest.raises(ValueError, match='explicit migration'):
                    require_package_contract(desc, payload)
                assert status == -90 and not transaction_events(machine)
                assert raw(machine.files, before) == before


@pytest.mark.parametrize('cap,bin_contract,mask', [(1,2,0),(1,2,63),(2,1,0),(2,1,63),(3,1,63),(2,3,0),(2,3,63),(1,3,63)])
def test_actual_ap_cross_contract_rejection_precedes_all_target_writes(compiled, cap, bin_contract, mask):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    data = bytearray(files[CP].data); data[CAPABILITY:CAPABILITY+64] = descriptor(cap); files[CP].data = bytes(data)
    before = raw(files, files)
    machine = Machine(elf, languages, files, package(bin_contract, mask))
    assert machine.run()['status'] == -90
    assert raw(machine.files, before) == before and not transaction_events(machine)


def expected_cp(before, data):
    doc = NativeBIN.parse(data) if len(data) > len(BIN7) else A7CR6.parse(data)
    legacy = doc.legacy if isinstance(doc, NativeBIN) else doc
    grids = [x[0] for x in legacy.tables]
    out = bytearray(before)
    struct.pack_into('<6I', out, WINDOW+8, *(fnv1a32(g) for g in grids))
    out[WINDOW+32:WINDOW+7322] = b''.join(grids)
    pack = cp_pack.compile_pack_records(TEMPLATES, TABLE_ROUTES, doc.native_recipes, grids, contract=doc.native_contract)[0] if isinstance(doc, NativeBIN) else bytes(cp_pack.PACK_BYTES)
    out[0xA000:0xA000+len(pack)] = pack
    return bytes(out)


@pytest.mark.parametrize('version', (2, 3))
def test_actual_ap_v82_v7_v6_reset_and_reentry_keep_old_assets(compiled, version):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    data = bytearray(files[CP].data); data[CAPABILITY:CAPABILITY+64] = descriptor(version); files[CP].data = bytes(data)
    targets = tuple(files)
    for target in (package(version, 21), BIN7, package(version, 0), BIN, package(2, 63), package(version, 63)):
        before = raw(files, targets)
        machine = Machine(elf, languages, files, target)
        assert machine.run()['status'] == 0
        after = raw(machine.files, before)
        assert after[CP] == expected_cp(before[CP], target)
        legacy = NativeBIN.parse(target).legacy.raw if len(target) > len(BIN7) else target
        check_resources({p:b for p,b in before.items() if p != CP}, after, legacy)
        assert_clean(machine)
        assert after[CP][CAPABILITY:CAPABILITY+64] == descriptor(version)
        if target in (BIN, BIN7): assert after[CP][0xA000:0xA000+cp_pack.PACK_BYTES] == bytes(cp_pack.PACK_BYTES)
        files = machine.files
        repeated = Machine(elf, languages, files, target)
        assert repeated.run()['changed'] == 0 and not transaction_events(repeated)
        files = repeated.files


@pytest.mark.parametrize('cut', ['first_rename', 'partial_pack', 'commit_rename'])
@pytest.mark.parametrize('version', (2, 3))
def test_actual_ap_interruption_restores_or_finishes_without_card(compiled, cut, version):
    elf, _, _ = compiled
    languages, files = capable_fixture(elf)
    data = bytearray(files[CP].data); data[CAPABILITY:CAPABILITY+64] = descriptor(version); files[CP].data = bytes(data)
    before = raw(files, files); target = package(version, 21); first = next(iter(files))
    def fault(machine, event):
        if cut == 'partial_pack' and event['op'] == 'pwrite': return 40000
        if (cut == 'first_rename' and event['op'] == 'after_rename' and event.get('target') == first
                or cut == 'partial_pack' and event['op'] == 'after_pwrite'
                or cut == 'commit_rename' and event['op'] == 'after_rename' and event['path'] == JOURNAL+'.commit'):
            raise PowerCut()
    machine = Machine(elf, languages, files, target, fault=fault)
    assert machine.run()['power_cut']
    resumed = Machine(elf, languages, machine.files, None, sd_present=False)
    assert resumed.run()['status'] == -130
    after = raw(resumed.files, before)
    if cut != 'commit_rename': assert after == before
    else:
        assert after[CP] == expected_cp(before[CP], target)
        check_resources({p:b for p,b in before.items() if p != CP}, after, NativeBIN.parse(target).legacy.raw)
    assert_clean(resumed)
