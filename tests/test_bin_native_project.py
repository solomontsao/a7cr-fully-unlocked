"""Native stages survive authoring; unsupported exports never lose them."""
import copy
import hashlib
import json
from fractions import Fraction

import pytest

from bin_studio.native import read_native_file, write_native_file
from bin_studio.project import LEGACY_SCHEMA, Project, ProjectError, _json
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.native_bin import NativeBIN


def recipe():
    value = neutral_recipe()
    for i, curve in enumerate(value['gamma']):
        curve['y'] = [v * (950 + i) // 1000 for v in curve['y']]
    for plane in range(3):
        value['matrix'][plane][3][1] += 3 + plane
        value['cc1'][plane][0] += 2 + plane
    return value


def test_native_full_project_and_bin_roundtrip(tmp_path):
    p = Project.new_default(); r = recipe()
    p.apply_native_recipe(2, r, residual_table=bytes([11]) * 1215, strength=.375)
    assert p.format_version == 8
    project = tmp_path/'native.a7crproject'; p.save(project)
    q = Project.load(project)
    assert q.slots == p.slots and q.to_bin() == p.to_bin()
    target = tmp_path/'A7CR6.BIN'; q.export_bin(target)
    parsed = NativeBIN.parse(target.read_bytes())
    assert parsed.active_mask == 4
    assert parsed.native_recipes[2] == p.slots[2]['native_recipe']
    assert parsed.legacy.to_slots()[2]['table'] == p.slots[2]['table']
    imported = Project.from_bin(target)
    assert imported.to_bin() == target.read_bytes()
    # A BIN contains effective values, not authoring history; import is100%.
    assert imported.slots[2]['strength'] == 1.0
    assert imported.slots[2]['base_native_recipe'] == p.slots[2]['native_recipe']


def test_strength_interpolates_all_stages_and_zero_resets():
    p = Project.new_neutral(); target = recipe(); base = neutral_recipe(target['basis'])
    p.apply_native_recipe(0, target, residual_table=bytes([11]) * 1215)
    full = p.to_bin()
    p.set_strength(0, .5)
    current = p.slots[0]['native_recipe']
    for index in (0, 6, 13):
        assert current['gamma'][index]['y'][30] == round(Fraction(base['gamma'][index]['y'][30] + target['gamma'][index]['y'][30], 2))
    for plane in range(3):
        assert current['matrix'][plane][3][1] == round(Fraction(base['matrix'][plane][3][1] + target['matrix'][plane][3][1], 2))
        assert current['cc1'][plane][0] == round(Fraction(base['cc1'][plane][0] + target['cc1'][plane][0], 2))
    assert p.slots[0]['table'] == bytes([6]) * 1215
    p.set_strength(0, 0)
    assert p.slots[0]['native_recipe'] is None and p.slots[0]['table'] == bytes(1215)
    assert NativeBIN.parse(p.to_bin()).active_mask == 0
    assert p.slots[0]['base_native_recipe'] == target
    p.set_strength(0, 1)
    assert p.to_bin() == full


@pytest.mark.parametrize('version', [6, 7])
@pytest.mark.parametrize('strength', [0, .5, 1])
def test_legacy_export_never_drops_native_even_at_zero(tmp_path, version, strength):
    p = Project.new_neutral(); p.apply_native_recipe(0, recipe(), strength=strength)
    before = p.to_bin(); target = tmp_path/'legacy.BIN'
    with pytest.raises(ProjectError, match='不支持原生配方'):
        p.export_bin(target, format_version=version)
    assert not target.exists() and p.to_bin() == before
    p.clear_native_recipe(0)
    assert p.to_bin(version)


def test_native_copy_swap_reset_keep_records_and_labels():
    p = Project.new_neutral(); p.rename_slot(1, 'Native', 'NAT')
    p.apply_native_recipe(1, recipe(), residual_table=bytes([7])*1215, strength=.7)
    authored = p.slots[1]
    p.copy_slot(1, 5)
    assert p.slots[5]['native_recipe'] == authored['native_recipe']
    assert p.slots[5]['base_native_recipe'] == authored['base_native_recipe']
    assert p.slots[5]['icon_unsel'] != authored['icon_unsel']
    p.swap_slots(0, 5)
    assert p.slots[0]['native_recipe'] == authored['native_recipe']
    assert p.slots[5]['native_recipe'] is None
    p.reset_slot(1)
    assert p.slots[1]['native_recipe'] is None and p.slots[1]['base_native_recipe'] is None
    assert NativeBIN.parse(p.to_bin()).active_mask == 1


@pytest.mark.parametrize('field', ['endpoint', 'basis', 'abi', 'extra'])
def test_invalid_native_import_is_transactional(field):
    p = Project.new_default(); before = p.slots; rev = p.revision
    r = recipe()
    if field == 'endpoint': r['gamma'][0]['y'][-1] = 1
    elif field == 'basis': r['basis']['sha256'] = 'f'*64
    elif field == 'abi': r['abi_sha256'] = 'f'*64
    else: r['file'] = '/some/other/input'
    with pytest.raises(ValueError): p.apply_native_recipe(0, r)
    assert p.slots == before and p.revision == rev and p.format_version == 7


def test_raw_recipe_import_resets_unrelated_old_residual(tmp_path):
    p = Project.new_default(); r = recipe(); source = tmp_path/'native.json'
    source.write_text(json.dumps(r))
    p.apply_native_recipe(0, **read_native_file(source))
    assert p.slots[0]['table'] == bytes(1215)
    assert p.slots[0]['native_recipe'] == r


def test_native_slot_file_is_self_contained_and_checked(tmp_path):
    r = recipe(); table = bytes([13])*1215; path = tmp_path/'slot.json'
    write_native_file(path, r, table, .35)
    loaded = read_native_file(path)
    assert loaded['recipe'] == r and loaded['residual_table'] == table and loaded['strength'] == .35
    changed = json.loads(path.read_text()); changed['payload']['strength'] = .7; path.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match='摘要'): read_native_file(path)


def test_old_project_schema_loads_with_explicit_native_reset(tmp_path):
    p = Project.new_default(); path = tmp_path/'old.a7crproject'; p.save(path)
    document = json.loads(path.read_text()); document['schema'] = LEGACY_SCHEMA
    for slot in document['payload']['slots']:
        del slot['native_recipe']; del slot['base_native_recipe']
    document['sha256'] = hashlib.sha256(_json(document['payload'])).hexdigest()
    path.write_text(json.dumps(document))
    q = Project.load(path)
    assert q.to_bin() == p.to_bin()
    assert all(s['native_recipe'] is None for s in q.slots)


def test_recomputed_project_digest_cannot_hide_native_strength_mismatch(tmp_path):
    p = Project.new_neutral(); p.apply_native_recipe(0, recipe())
    path = tmp_path/'bad.a7crproject'; p.save(path)
    document = json.loads(path.read_text())
    document['payload']['slots'][0]['native_recipe']['matrix'][0][0][0] += 1
    document['sha256'] = hashlib.sha256(_json(document['payload'])).hexdigest()
    path.write_text(json.dumps(document))
    with pytest.raises(ProjectError, match='基础配方/强度'): Project.load(path)


def test_legacy_conversion_explicitly_replaces_native_stages():
    p = Project.new_neutral(); p.apply_native_recipe(0, recipe())
    p.apply_conversion(0, dict(table=bytes([9])*1215, source={}, report={}))
    assert p.slots[0]['native_recipe'] is None and p.slots[0]['base_native_recipe'] is None
    assert p.slots[0]['table'] == bytes([9])*1215


def test_native_objects_are_defensive_copies():
    p = Project.new_neutral(); r = recipe(); p.apply_native_recipe(0, r)
    before = p.to_bin(); r['cc1'][0][0] += 1
    p.slots[0]['base_native_recipe']['matrix'][0][0][0] += 1
    assert p.to_bin() == before
