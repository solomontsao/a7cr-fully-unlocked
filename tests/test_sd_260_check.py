"""The checker validates finished files independently of the project editor."""
import hashlib
import json
from pathlib import Path

import pytest

from scripts.check_sd_260 import OLD_DAT, inspect_bin, main
from tools.sd_lut.a7cr6 import build as legacy
from tools.sd_lut.native_bin import NativeBIN, build, enable_profile21

EXAMPLE = Path(__file__).resolve().parents[1]/'docs/examples/sd260/A7CR6.BIN'


def result(capsys, *args):
    exit_code = main([str(arg) for arg in args])
    output = json.loads(capsys.readouterr().out)
    assert output['target'] == '2.60' and not output['dat_released']
    assert output['checks_passed'] == (exit_code == 0)
    assert not output['install_authorized'] and not output['camera_io']
    return output


def test_real_export(capsys):
    report = result(capsys, EXAMPLE, '--require-all-native')
    assert report['checks_passed'] and not report['full_reset']
    assert report['active_mask'] == 63 and not report['parameter21_custom']
    assert report['parameter21_scope'] == 'authored_file'
    assert report['runtime_profile21_verified'] is None
    assert report['native_recipe_slots'] == [1, 2, 3, 4, 5, 6]
    assert all(row['mode'] == 'native+residual' for row in report['slots'])
    assert report['sha256'] == hashlib.sha256(EXAMPLE.read_bytes()).hexdigest()
    assert not result(capsys, EXAMPLE, '--require-full-reset')['checks_passed']


def test_never_accept_project_trailing_bytes_or_broken_digest(tmp_path, capsys):
    path = tmp_path/'test.bin'
    raw = EXAMPLE.read_bytes()
    for bad in (b'', raw[:-1], raw+b'0', raw[:-1]+bytes([raw[-1]^1])):
        path.write_bytes(bad)
        assert not result(capsys, path)['bin_compatible']
        assert path.read_bytes() == bad
    assert not result(capsys, EXAMPLE.with_name('six-slot-r2.a7crproject'))['bin_compatible']
    assert not result(capsys, tmp_path/'missing')['checks_passed']


def test_valid_but_incompatible_revisions():
    doc = NativeBIN.parse(EXAMPLE.read_bytes())
    for raw in (doc.legacy.raw, build(doc.legacy.raw, [None]*6, native_contract=1),
                enable_profile21(doc.raw)[0], build(doc.legacy.raw, [None]*6, native_contract=3)):
        with pytest.raises(ValueError, match='Expected v8 revision 2'):
            inspect_bin(raw)


def test_mixed_slots_empty_records_and_full_reset(tmp_path, capsys):
    doc = NativeBIN.parse(EXAMPLE.read_bytes())
    slots = doc.legacy.to_slots()
    slots[0]['table'] = slots[1]['table'] = bytes(1215)
    path = tmp_path/'A7CR6.BIN'
    path.write_bytes(build(legacy(slots,format_version=7), [None,doc.native_recipes[1]]+[None]*4,
                           native_contract=2))
    report = result(capsys, path, '--require-all-native')
    assert report['bin_compatible'] and not report['checks_passed']
    assert report['native_recipe_slots'] == [2] and report['runtime_profile21_verified'] is None
    assert [x['mode'] for x in report['slots']] == ['reset','native-only']+['residual-only']*4
    path.write_bytes(build(doc.legacy.raw, [None]*6, native_contract=2))
    assert not result(capsys, path, '--require-full-reset')['checks_passed']
    for slot in slots:
        slot['table'] = bytes(1215)
    path.write_bytes(build(legacy(slots,format_version=7), [None]*6, native_contract=2))
    assert result(capsys, path, '--require-full-reset')['checks_passed']


def test_unreleased_and_original_firmware_rejected(tmp_path, monkeypatch, capsys):
    path = tmp_path/'BODYDATA.DAT'
    path.write_bytes(b'2.53')
    report = result(capsys, EXAMPLE, '--dat', path)
    assert report['bin_compatible'] and not report['checks_passed']
    assert 'Unrecognized' in report['error']
    class Old:
        def hexdigest(self):
            return OLD_DAT
    monkeypatch.setattr(hashlib, 'file_digest', lambda *args: Old())
    assert 'firmware-v2.53' in result(capsys, EXAMPLE, '--dat', path)['error']
