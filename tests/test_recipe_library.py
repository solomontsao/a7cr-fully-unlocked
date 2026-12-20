"""Portable authoring and catalogue regressions. No camera or external fixtures."""
import json
from fractions import Fraction
from pathlib import Path
import struct

import pytest

from bin_studio.icons import generate_icons
from recipe_studio.cli import main as studio
from recipe_studio.library import checked, changes, compose, main, save_mix, snapshot
from recipe_studio.project import Project, PROJECT_SCHEMA, strength_from_percent
from recipe_studio.storage import envelope, write_json
from tools.native_recipe.schema import neutral_recipe


def example():
    p = Project.new()
    r = neutral_recipe(contract=4)
    r['gamma'][0]['y'][63] += 125
    r['cc1'][0][4] += 125
    r['matrix'][0][0][1] += 125
    p.import_recipe(0, r, residual=struct.pack('4b', 47, -47, 58, -58) + bytes(1211))
    p.rename(0, 'Sunset', 'SUN')
    return p


def test_percent_grid_and_rejected_values():
    for i in range(1001):
        assert Fraction(str(strength_from_percent(i/10))) == Fraction(i, 1000)
    for bad in (True, None, 'nan', 'inf', '-0.1', '100.000000000000001', '1e-324',
                '1__0', '1e_2', '0.123456789012345678901', '1e99999999'):
        with pytest.raises(ValueError):
            strength_from_percent(bad)


@pytest.mark.parametrize('pct', ['66.8', '69.2', '72.4', '79.6', '50', '100', '0',
                                 '35.1063829787234', '35.3448275862069'])
def test_cli_roundtrip_nearest_even(tmp_path, pct):
    source = tmp_path/'in.a7crrecipe'
    target = tmp_path/'out.a7crrecipe'
    project = example()
    project.save(source)
    assert studio(['strength', str(source), '--slot', '1', '--percent', pct,
                   '--output', str(target)]) == 0
    want = Fraction(pct)/100
    after = Project.load(target)
    assert after.slots[0]['strength'] == float(want)
    assert after.slots[1:] == project.slots[1:]
    recipe, table = after.effective(0)
    assert struct.unpack('4b', table[:4]) == tuple(round(n*want) for n in (47, -47, 58, -58))
    if not want:
        assert recipe is None and after.slots[0]['base_recipe'] is not None
    else:
        observed = recipe['gamma'][0]['y'][63], recipe['matrix'][0][0][1], recipe['cc1'][0][4]
        assert observed == tuple(round(n + 125*want) for n in (30308, -124, 408))


def test_saved_noncanonical_ratio_is_not_rewritten(tmp_path):
    p = example()
    p.set_strength(0, 0.6679999999999999)
    src = tmp_path/'old.a7crrecipe'
    dst = tmp_path/'new.a7crrecipe'
    p.save(src)
    checked(src, create=True)
    save_mix(src, [(1, 1, src)], dst)
    assert src.read_bytes() == dst.read_bytes()


def test_offline_mix_readback_and_label_reindex(tmp_path):
    a, b, out = [tmp_path/(name+'.a7crrecipe') for name in ('底 稿', '另一个', '组合')]
    Project.new().save(a)
    p = example()
    p.set_strength_percent(0, '66.8')
    p.save(b)
    assert main(['index', str(a)]) == main(['index', str(b)]) == 0
    assert main(['mix', '--base', str(a), '--take', '2:1', str(b), '--take', '4:3', str(a),
                 '-o', str(out)]) == 0
    assert main(['index', str(out)]) == main(['verify', str(out)]) == 0
    assert main(['diff', str(a), str(out)]) == 0
    new = Project.load(out)
    assert new.effective(1) == p.effective(0)
    assert new.slots[1] == {**p.slots[0], **generate_icons('SUN', 2)}
    assert new.slots[4:] == Project.load(a).slots[4:]
    c = checked(out).catalog
    assert c['slots'][1]['color_sha256'] == checked(b).catalog['slots'][0]['color_sha256']
    assert c['hardware_acceptance'] == 'pending' and c['camera_io'] is False
    diff = changes(checked(a).catalog, c)
    assert [r['slot'] for r in diff] == [2, 4]
    assert {'gamma_sha256','cc1_sha256','matrix_sha256','residual_sha256'} <= set(diff[0]['changed'])
    assert str(tmp_path) not in json.dumps(c, ensure_ascii=False)


def test_reset_baselines_and_bin_without_original(tmp_path):
    a, b = tmp_path/'a.a7crrecipe', tmp_path/'b.a7crrecipe'
    p = example()
    p.set_strength(0, 0)
    p.save(a)
    slots = p.slots
    slots[0]['base_residual'] = bytes(1215)
    Project(slots).save(b)
    x, y = snapshot(a).catalog, snapshot(b).catalog
    assert x['effective_sha256'] == y['effective_sha256']
    assert changes(x, y) == [{'slot': 1, 'changed': ['baseline_sha256']}]
    assert x['slots'][1]['mode'] == 'NATIVE' and not x['slots'][1]['nonzero_residual']
    transport = tmp_path/'copy.bin'
    transport.write_bytes(p.to_bin())
    s = checked(transport, create=True)
    assert s.catalog['slots'][0]['mode'] == 'RESET'
    assert not s.catalog['slots'][0]['retained_baseline']
    with pytest.raises(ValueError):
        s.project.set_strength(0, 1)


def test_no_silent_replacement_or_self_overwrite(tmp_path):
    a = tmp_path/'a.a7crrecipe'
    out = tmp_path/'mix.a7crrecipe'
    p = example()
    p.save(a)
    snap = checked(a, create=True)
    picked = [(2, 1, a)]
    for pins in ({}, {a: None}, {a: 'stale'}):
        with pytest.raises(ValueError):
            compose(a, picked, pins=pins)
    for picks in ([], picked*2, [(True, 1, a)], [(0, 1, a)], [(1, 7, a)]):
        with pytest.raises(ValueError):
            compose(a, picks)
    with pytest.raises(ValueError):
        save_mix(a, picked, tmp_path/'x.bin')
    with pytest.raises((ValueError, FileExistsError)):
        save_mix(a, picked, a)
    p.rename(0, 'Another', 'NN')
    p.save(a, overwrite=True)
    with pytest.raises(ValueError):
        save_mix(a, picked, out)
    assert not out.exists()
    write_json(snap.sidecar, snapshot(a).catalog, overwrite=True)
    with pytest.raises(ValueError):
        save_mix(a, picked, out, pins={a: snap.catalog['source_sha256']})
    assert not out.exists()


@pytest.mark.parametrize('damage', ['boolean', 'duplicate', 'extra', 'rename', 'oversize'])
def test_catalog_is_untrusted(tmp_path, damage):
    a = tmp_path/'a.a7crrecipe'
    example().save(a)
    snap = checked(a, create=True)
    doc = snap.catalog
    if damage == 'boolean':
        doc['slots'][0]['slot'] = True
    if damage == 'extra':
        doc['camera_tested'] = True
    if damage == 'rename':
        doc['slots'][0]['code'] = 'XYZ'
    data = json.dumps(doc)
    if damage == 'duplicate':
        data = '{"schema":"duplicate",' + data[1:]
    if damage == 'oversize':
        data += ' ' * 65536
    snap.sidecar.write_text(data, encoding='utf-8')
    assert main(['index', str(a)]) == 1
    assert snap.sidecar.read_text(encoding='utf-8') == data


def test_non_standard_portrait_cannot_be_silently_replaced(tmp_path):
    a = tmp_path/'a.a7crrecipe'
    slots = example().slots
    slots[0]['icon_portrait'] = slots[1]['icon_portrait']
    Project(slots).save(a)
    assert not checked(a, create=True).catalog['slots'][0]['standard_labels']
    assert compose(a, [(1, 1, a)])[0].slots == slots
    with pytest.raises(ValueError):
        compose(a, [(2, 1, a)])


def test_target_types_and_text_roundtrip(tmp_path):
    a = tmp_path/'a.a7crrecipe'
    p = example()
    p.save(a)
    payload = json.loads(a.read_bytes())['payload']
    for key in ('transport_version', 'native_contract'):
        bad = {**payload, key: float(payload[key])}
        with pytest.raises(ValueError):
            Project.from_document(envelope(PROJECT_SCHEMA, bad))
    for key in ('code', 'name'):
        slots = p.slots
        slots[0][key] += '\0'
        with pytest.raises(ValueError):
            Project(slots)


@pytest.mark.parametrize('header', [b'', b'R5CUST4', b'A7CR260', b'A7CR270'])
def test_no_empty_file_foreign_or_partial_import(tmp_path, header):
    path = tmp_path/'other.BIN'
    path.write_bytes(header)
    with pytest.raises(ValueError):
        checked(path, create=True)
    assert not Path(str(path)+'.json').exists()
