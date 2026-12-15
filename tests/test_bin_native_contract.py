"""Portable desktop/CLI contract preservation, including zero-strength slots."""
import copy
import json
from pathlib import Path

import pytest

from bin_studio.cli import main as studio_main
from bin_studio.project import Project
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.cli import export_assets, build_manifest, inspect, main as lut_main
from tools.sd_lut.native_bin import NativeBIN, build, migrate_native_contract


def project():
    value = Project.new_neutral()
    recipe = neutral_recipe(); recipe['matrix'][0][0][0] += 3
    value.apply_native_recipe(0, recipe, residual_table=bytes([1])*1215)
    return value


@pytest.mark.parametrize('strength', [0, 0.35, 1])
def test_project_migration_preserves_base_strength_and_effective_values(tmp_path, strength):
    value = project(); value.set_strength(0, strength)
    before = value.slots
    old = value.to_bin()
    report = value.migrate_native_contract()
    new = value.to_bin()
    assert new == migrate_native_contract(old)[0]
    assert report['target_contract'] == value.native_contract == 2
    after = value.slots
    for a,b in zip(before, after):
        for key in a:
            if key in ('native_recipe','base_native_recipe') and a[key] is not None:
                assert {k:v for k,v in a[key].items() if k not in ('schema','abi_sha256')} == {k:v for k,v in b[key].items() if k not in ('schema','abi_sha256')}
            else: assert a[key] == b[key]
    target = tmp_path/'迁移.a7crproject'; value.save(target)
    assert json.loads(target.read_text())['schema'] == 'a7cr-bin-studio-project/3'
    restored = Project.load(target)
    assert restored.to_bin() == new and restored.slots == after and restored.native_contract == 2
    restored.set_strength(0, 1)
    assert NativeBIN.parse(restored.to_bin()).native_contract == 2


@pytest.mark.parametrize('contract', [1, 2, 3])
def test_reset_only_bin_project_assets_roundtrip_retains_contract(tmp_path, contract):
    legacy = Project.new_neutral().to_bin()
    binary = build(legacy, [None]*6, native_contract=contract)
    value = Project._from_bytes(binary, 'reset.BIN')
    assert value.native_contract == contract and value.to_bin() == binary
    path = tmp_path/'reset.a7crproject'; value.save(path)
    assert Project.load(path).to_bin() == binary
    source = tmp_path/'input.BIN'; source.write_bytes(binary)
    assets = tmp_path/'assets'; export_assets(source, assets)
    output = tmp_path/'repacked.BIN'; build_manifest(assets/'manifest.json', output)
    assert output.read_bytes() == binary
    assert inspect(output)['literal_reencoding_identical']
    assert inspect(output)['native_contract'] == contract


def test_mixed_import_cannot_mutate_project_or_change_contract():
    value = project(); before = copy.deepcopy(value.slots); revision = value.revision
    with pytest.raises(ValueError, match='mixed native'):
        value.apply_native_recipe(1, neutral_recipe(contract=2), residual_table=bytes(1215))
    assert value.slots == before and value.revision == revision and value.native_contract == 1


@pytest.mark.parametrize('old,new', [(1, 2), (2, 1), (2, 3), (3, 2), (3, 1)])
def test_replace_last_authored_slot_cannot_switch_revisions(old, new):
    value = Project.new_neutral()
    value.apply_native_recipe(0, neutral_recipe(contract=old))
    before = value.slots
    with pytest.raises(ValueError, match='native contract'):
        value.apply_native_recipe(0, neutral_recipe(contract=new))
    assert value.slots == before and value.native_contract == old


def test_explicit_cli_migration_keeps_original_and_reports_change(tmp_path, capsys):
    value = project(); source = tmp_path/'旧工程.a7crproject'; target = tmp_path/'新工程.a7crproject'
    value.save(source); old = source.read_bytes()
    assert studio_main(['migrate-native', str(source), '--output', str(target)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['migration']['source_contract'] == 1 and result['migration']['target_contract'] == 2
    assert source.read_bytes() == old
    assert Project.load(target).native_contract == 2
    binary = tmp_path/'旧版.BIN'; output = tmp_path/'新版.BIN'; binary.write_bytes(value.to_bin())
    assert lut_main(['migrate-native', str(binary), str(output)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['authored_numbers_preserved'] and result['residuals_labels_icons_byte_identical']
    assert output.read_bytes() == Project.load(target).to_bin()
    before = output.read_bytes()
    assert lut_main(['migrate-native', str(binary), str(output)]) == 1
    capsys.readouterr()
    assert output.read_bytes() == before


@pytest.mark.parametrize('corrupt', [None, 'missing_receipt', 'old_contract', 'wrong_strength'])
def test_frozen_output_verifier_binds_old_new_project_and_endpoints(tmp_path, monkeypatch, corrupt):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'scripts'))
    from verify_bin_studio_package import verify_absolute_outputs
    value = project(); value.set_strength(0, .5)
    value.save(tmp_path/'native-project.a7crproject')
    (tmp_path/'native-A7CR6.BIN').write_bytes(value.to_bin())
    report = value.migrate_native_contract()
    value.save(tmp_path/'absolute-project.a7crproject')
    (tmp_path/'absolute-A7CR6.BIN').write_bytes(value.to_bin())
    (tmp_path/'native-migration.json').write_text(json.dumps(report))
    for label, strength in [('reset',0),('full',1)]:
        changed = copy.deepcopy(value); changed.set_strength(0,strength)
        (tmp_path/('absolute-'+label+'-A7CR6.BIN')).write_bytes(changed.to_bin())
    if corrupt == 'missing_receipt': (tmp_path/'native-migration.json').unlink()
    elif corrupt == 'old_contract': (tmp_path/'absolute-A7CR6.BIN').write_bytes((tmp_path/'native-A7CR6.BIN').read_bytes())
    elif corrupt == 'wrong_strength': (tmp_path/'absolute-full-A7CR6.BIN').write_bytes(value.to_bin())
    if corrupt:
        with pytest.raises((OSError, ValueError)): verify_absolute_outputs(tmp_path)
    else:
        verified = verify_absolute_outputs(tmp_path)
        assert verified['absolute_native_contract'] == 2
        assert verified['absolute_migration_byte_exact'] and verified['absolute_strength_endpoints_verified']
        assert not verified['capability_descriptor_issued']


@pytest.mark.parametrize('strength', [0, .35, 1])
def test_profile21_migration_is_explicit_and_keeps_numbers(tmp_path, capsys, strength):
    from tools.sd_lut.native_bin import enable_profile21
    value = project()
    with pytest.raises(ValueError):
        value.migrate_native_contract(profile21=True)
    value.migrate_native_contract()
    value.set_strength(0, strength)
    before = value.to_bin()
    original = tmp_path/'双平台.a7crproject'
    value.save(original)
    stored = original.read_bytes()
    moved = tmp_path/'参数21.a7crproject'
    assert studio_main(['enable-profile21', str(original), '--output', str(moved)]) == 0
    report = json.loads(capsys.readouterr().out)['migration']
    assert original.read_bytes() == stored
    assert report['target_contract'] == 3 and report['source_contract'] == 2
    assert report['authored_numbers_preserved'] and not report['capability_descriptor_issued']
    after = Project.load(moved)
    assert after.native_contract == 3 and after.to_bin() == enable_profile21(before)[0]
    assert json.loads(moved.read_bytes())['schema'] == 'a7cr-bin-studio-project/4'
    old_bin, new_bin = tmp_path/'old.BIN', tmp_path/'profile.BIN'
    old_bin.write_bytes(before)
    assert lut_main(['enable-profile21', str(old_bin), str(new_bin)]) == 0
    capsys.readouterr()
    assert new_bin.read_bytes() == after.to_bin()
    assert NativeBIN.parse(before).legacy.raw == NativeBIN.parse(after.to_bin()).legacy.raw
    with pytest.raises(ValueError):
        after.migrate_native_contract(profile21=True)
    for level in (1, 0, 0.25, 1):
        after.set_strength(0, level)
        value.set_strength(0, level)
        assert after.to_bin() == enable_profile21(value.to_bin())[0]
