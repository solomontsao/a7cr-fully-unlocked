"""Headless authoring and explicit rejection of unsupported joint fitting."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from bin_studio.cli import main
from bin_studio.conversion import convert_file
from bin_studio.conversion.native_model import (
    ARTIFACT_KINDS, INPUT_SCHEMA, NativeModelUnavailable,
    inspect_calibration_input, native_model_status, require_native_model,
)
from bin_studio.project import Project
from tools.native_recipe.schema import ABI_SHA256, neutral_recipe
from tools.sd_lut.native_bin import NativeBIN


def manifest(tmp_path):
    artifacts = []
    for kind in ARTIFACT_KINDS:
        raw = ('synthetic integrity fixture: ' + kind).encode()
        filename = kind + '.fixture'
        (tmp_path/filename).write_bytes(raw)
        artifacts.append(dict(kind=kind, file=filename, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    obj = dict(schema=INPUT_SCHEMA, camera_model='ILCE-7CR', abi_sha256=ABI_SHA256,
               context=dict(parameter=0, domains=[0, 1]), artifacts=artifacts)
    path = tmp_path/'calibration.json'; path.write_text(json.dumps(obj))
    return path, obj


def test_integrity_intake_cannot_enable_renderer_or_claim_calibration(tmp_path):
    path, _ = manifest(tmp_path)
    result = inspect_calibration_input(path)
    assert result['input_integrity_verified'] is True
    assert result['native_joint_fit_available'] is False and result['native_preview_available'] is False
    assert result['semantic_model_validation'] == 'pending' and result['renderer_registered'] is False
    with pytest.raises(NativeModelUnavailable) as error: require_native_model(path)
    assert error.value.diagnostic['input_integrity_verified'] is True


@pytest.mark.parametrize('mutation', ['foreign-body', 'abi', 'traversal', 'hash', 'duplicate', 'claim', 'bool-parameter'])
def test_bad_calibration_inputs_fail_closed(tmp_path, mutation):
    path, obj = manifest(tmp_path)
    if mutation == 'foreign-body': obj['camera_model'] = 'ILCE-7CM2'
    elif mutation == 'abi': obj['abi_sha256'] = '0'*64
    elif mutation == 'traversal': obj['artifacts'][0]['file'] = '../outside.dat'
    elif mutation == 'hash': obj['artifacts'][0]['sha256'] = '0'*64
    elif mutation == 'duplicate': obj['artifacts'][1] = dict(obj['artifacts'][0])
    elif mutation == 'claim': obj['calibrated'] = True
    else: obj['context']['parameter'] = False
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError): inspect_calibration_input(path)


def test_native_fit_does_not_silently_return_grid(tmp_path):
    with pytest.raises(NativeModelUnavailable) as error:
        convert_file(tmp_path/'not-read.cube', mode='native')
    assert error.value.diagnostic['code'] == 'A7CR_NATIVE_RENDERER_NOT_VALIDATED'
    assert error.value.diagnostic['actual_camera_accuracy_verified'] is False


def test_cli_native_roundtrip_and_failed_downgrade_preserve_output(tmp_path, capsys):
    original = tmp_path/'original.a7crproject'
    assert main(['new', '--neutral', '--output', str(original)]) == 0
    recipe = neutral_recipe(); recipe['matrix'][2][10][3] += 2
    source = tmp_path/'recipe.json'; source.write_text(json.dumps(recipe))
    native = tmp_path/'native.a7crproject'
    assert main(['native-import', str(original), str(source), '--slot', '6', '--output', str(native)]) == 0
    output = tmp_path/'A7CR6.BIN'
    assert main(['export', str(native), '--output', str(output)]) == 0
    parsed = NativeBIN.parse(output.read_bytes())
    assert parsed.active_mask == 32 and parsed.native_recipes[5] == recipe
    previous = output.read_bytes()
    assert main(['export', str(native), '--output', str(output), '--format', '7', '--force']) == 2
    assert output.read_bytes() == previous
    assert main(['inspect', str(output)]) == 0
    report = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert report['native_slots'] == [6] and report['camera_io'] is False


def test_cli_native_fit_failure_does_not_create_project(tmp_path, capsys):
    source = tmp_path/'source.a7crproject'; Project.new_neutral().save(source)
    output = tmp_path/'not-created.a7crproject'
    assert main(['convert', str(source), str(tmp_path/'not-read.dcp'), '--native', '--slot', '1', '--output', str(output)]) == 2
    assert not output.exists()
    result = json.loads(capsys.readouterr().out)
    assert result['diagnostic']['native_joint_fit_available'] is False


def test_cli_is_headless_even_when_qt_platform_is_invalid(tmp_path):
    environment = dict(os.environ, QT_QPA_PLATFORM='not-a-real-platform', PYTHONIOENCODING='cp1252:strict')
    result = subprocess.run([sys.executable, '-m', 'bin_studio', '--cli', 'model-check'],
                            cwd=Path(__file__).resolve().parents[1], env=environment,
                            capture_output=True, timeout=20)
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert data['available'] is False and data['camera_io'] is False
    assert b'Traceback' not in result.stderr


def test_cli_copy_strength_export_preserves_native_baseline(tmp_path):
    p = Project.new_neutral(); r = neutral_recipe(); r['cc1'][2][1] += 3
    p.apply_native_recipe(0, r); a = tmp_path/'a.a7crproject'; p.save(a)
    b = tmp_path/'b.a7crproject'; c = tmp_path/'c.a7crproject'
    assert main(['copy', str(a), '--source-slot', '1', '--destination-slot', '3', '--output', str(b)]) == 0
    assert main(['strength', str(b), '--slot', '3', '--percent', '50', '--output', str(c)]) == 0
    q = Project.load(c)
    assert q.slots[2]['base_native_recipe'] == r and q.slots[2]['native_recipe'] != r
    assert q.slots[0]['native_recipe'] == r
