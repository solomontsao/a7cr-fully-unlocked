import copy
import json
from pathlib import Path

import pytest

from recipe_studio.cli import main
from recipe_studio.project import Project, PROJECT_SCHEMA
from recipe_studio.storage import envelope
from tools.native_recipe.schema import neutral_recipe, scale_recipe
from tools.sd_lut.a7cr6 import build as build_old
from tools.sd_lut.native_bin import build as build_v8
from tools.sd_lut.native_bin_v9 import NativeBIN9


def authored():
    value = Project.new()
    recipe = neutral_recipe(contract=4)
    recipe['gamma'][0]['y'][64] += 1
    recipe['matrix'][0][0][0] += 1
    recipe['cc1'][0][0] += 1
    residual = bytes([3])*1215
    value.import_recipe(0, recipe, residual=residual)
    return value, recipe, residual


def old_slots(project):
    return [dict(name=s['name'], code=s['code'], table=bytes(1215),
        **{k:s[k] for k in ('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')}) for s in project.slots]


def test_new_project_contains_six_complete_contract4_recipes():
    project = Project.new()
    parsed = NativeBIN9.parse(project.to_bin())
    assert parsed.active_mask == 63 and parsed.format_version == 9 and parsed.native_contract == 4
    assert len(parsed.raw) == 190684 and all(r is not None for r in parsed.native_recipes)
    assert all(table == bytes(1215) for table in parsed.residuals)


def test_all_native_integer_values_and_residual_survive_project_bin_and_slot(tmp_path):
    project, recipe, residual = authored()
    full = project.to_bin()
    project.save(tmp_path/'source.a7crrecipe')
    assert Project.load(tmp_path/'source.a7crrecipe').to_bin() == full
    project.export_bin(tmp_path/'A7CR6.BIN')
    assert Project.from_bin(tmp_path/'A7CR6.BIN').to_bin() == full
    parsed = NativeBIN9.parse(full)
    assert parsed.native_recipes[0] == recipe and parsed.residuals[0] == residual
    project.export_slot(0, tmp_path/'slot.json')
    other = Project.new(); other.import_slot(0, tmp_path/'slot.json')
    assert other.to_bin() == full


@pytest.mark.parametrize('strength', [0., .125, .5, 1.])
def test_whole_recipe_strength_keeps_authoring_baseline_and_restores_exactly(tmp_path, strength):
    project, recipe, residual = authored(); original = project.to_bin()
    project.set_strength(0, strength)
    assert project.effective(0)[0] == scale_recipe(recipe, strength)
    assert project.slots[0]['base_recipe'] == recipe and project.slots[0]['base_residual'] == residual
    project.save(tmp_path/'strength.a7crrecipe')
    restored = Project.load(tmp_path/'strength.a7crrecipe')
    assert restored.to_bin() == project.to_bin()
    if strength == 0:
        assert restored.effective(0) == (None, bytes(1215))
        assert NativeBIN9.parse(restored.to_bin()).active_mask == 62
    restored.set_strength(0, 1)
    assert restored.to_bin() == original


def test_reset_bin_does_not_invent_lost_authoring_baseline(tmp_path):
    project, unused, unused2 = authored(); project.set_strength(0, 0)
    project.export_bin(tmp_path/'reset.BIN')
    imported = Project.from_bin(tmp_path/'reset.BIN')
    before = imported.to_bin()
    with pytest.raises(ValueError, match='没有保存原配方'):
        imported.set_strength(0, 1)
    assert imported.to_bin() == before


@pytest.mark.parametrize('version', [6, 7, 8])
def test_old_valid_bins_rejected_without_migration(tmp_path, version):
    project = Project.new()
    legacy = build_old(old_slots(project), format_version=7 if version==8 else version)
    raw = build_v8(legacy, [neutral_recipe(contract=2)]*6, native_contract=2) if version==8 else legacy
    path = tmp_path/'old.BIN';path.write_bytes(raw)
    with pytest.raises(ValueError):Project.from_bin(path)


@pytest.mark.parametrize('contract', [1, 2, 3])
def test_foreign_recipe_import_is_transactional(contract):
    project = Project.new(); before = project.to_bin(); revision = project.revision
    with pytest.raises(ValueError, match='contract 4'):
        project.import_recipe(0, neutral_recipe(contract=contract))
    assert project.to_bin() == before and project.revision == revision


def test_residual_only_and_invalid_edits_cannot_replace_previous_state():
    project = Project.new(); before = project.to_bin(); revision = project.revision
    slots = project.slots; slots[0]['base_recipe'] = None; slots[0]['base_residual'] = bytes([1])*1215
    with pytest.raises(ValueError, match='仅残差'):Project(slots)
    with pytest.raises(ValueError):project.rename(0, 'Non ASCII 名称', 'N1')
    with pytest.raises(ValueError):project.set_strength(0, float('nan'))
    with pytest.raises(ValueError):project.import_recipe(0, None, residual=bytes([1])*1215)
    assert project.to_bin()==before and project.revision==revision


def test_copy_swap_and_slot_import_keep_recipe_and_residual_together(tmp_path):
    project, recipe, residual = authored()
    project.copy_slot(0, 3)
    assert project.slots[3]['base_recipe']==recipe and project.slots[3]['base_residual']==residual
    assert project.slots[3]['icon_unsel'] != project.slots[0]['icon_unsel']
    project.swap_slots(3, 5)
    assert project.slots[5]['base_recipe']==recipe and project.slots[5]['base_residual']==residual
    project.export_slot(5,tmp_path/'slot.json')
    other=Project.new();other.import_slot(2,tmp_path/'slot.json')
    assert other.slots[2]['base_recipe']==recipe and other.slots[2]['base_residual']==residual


def test_corrupt_project_old_schema_duplicate_keys_and_overwrite_are_rejected(tmp_path):
    project=Project.new();path=tmp_path/'p.a7crrecipe';project.save(path)
    original=path.read_bytes()
    with pytest.raises(Exception):project.save(path)
    assert path.read_bytes()==original
    data=json.loads(original);data['payload']['native_contract']=3
    path.write_text(json.dumps(envelope(PROJECT_SCHEMA,data['payload'])))
    with pytest.raises(ValueError):Project.load(path)
    path.write_text('{"schema":"x","schema":"y"}')
    with pytest.raises(ValueError):Project.load(path)


def test_cli_new_export_inspect_and_reject_legacy_options(tmp_path, capsys):
    path=tmp_path/'new.a7crrecipe';binary=tmp_path/'A7CR6.BIN'
    assert main(['new','--output',str(path)])==0
    assert main(['export',str(path),'--output',str(binary)])==0
    assert main(['inspect',str(binary)])==0
    final=json.loads(capsys.readouterr().out.splitlines()[-1])
    assert final['active_mask']==63 and final['native_contract']==4 and final['format_version']==9
    with pytest.raises(SystemExit):main(['new','--format','7','--output',str(tmp_path/'bad')])
