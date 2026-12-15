import copy
import json

import pytest

from display_studio.measurements import (MeasurementSet, compare_measurements,
    evaluate_measurements, load_csv, save_report)


CSV = ('patch_id,r,g,b,X,Y,Z\n'
       'black,0,0,0,0,0,0\n'
       'white,255,255,255,95.047,100.00001,108.883\n'
       'red,255,0,0,41.24564,21.26729,1.93339\n')


def test_actual_csv_import_reference_errors_and_report_roundtrip(tmp_path):
    path = tmp_path/'reference.csv'; path.write_text(CSV)
    samples = load_csv(path, source_kind='synthetic')
    report = evaluate_measurements(samples)
    assert report['summary']['count'] == 3
    assert report['summary']['max_delta_e_2000'] < 1e-10
    assert report['verification']['display_calibration_verified'] is False
    assert report['source_kind'] == 'synthetic' and report['source_name'] == path.name
    target = tmp_path/'report.json'; save_report(report, target)
    assert json.loads(target.read_bytes()) == report
    with pytest.raises(FileExistsError): save_report(report, target)
    with pytest.raises(TypeError): samples.rows[0]['id'] = 'mutated'
    copied = samples.to_dict(); copied['rows'][0]['rgb'][0] = 255
    assert samples.rows[0]['rgb'] == (0, 0, 0)


def test_measured_is_explicit_operator_declaration_not_calibration_approval(tmp_path):
    path = tmp_path/'meter.csv'; path.write_text(CSV)
    with pytest.raises(TypeError): load_csv(path)
    with pytest.raises(ValueError): load_csv(path, source_kind='measured')
    measured = load_csv(path, source_kind='measured', instrument='Example meter; supplied by operator')
    report = evaluate_measurements(measured)
    assert report['source_declaration'] == 'operator-declared measurement'
    assert report['verification'] == {'hardware_verified': False, 'display_calibration_verified': False, 'camera_io': False}
    with pytest.raises(ValueError): compare_measurements(measured, load_csv(path, source_kind='synthetic'))


@pytest.mark.parametrize('text', [
    'patch_id,r,g,b,X,Y,X\na,0,0,0,0,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,0,0,0,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,0,0,0,0,0,0\na,1,1,1,1,1,1\n',
    'patch_id,r,g,b,X,Y,Z\na,0,0,0,NaN,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,0,0,0,Infinity,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,0,0,0,-1,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,256,0,0,0,0,0\n',
    'patch_id,r,g,b,X,Y,Z\na,0.0,0,0,0,0,0\n',
    'patch_id,r,g,b,X,Y,Z\n',
    'patch_id,r,g,b,X,Y,Z\n../outside,0,0,0,0,0,0\n',
])
def test_bad_csv_is_rejected_without_modification(tmp_path, text):
    path = tmp_path/'bad.csv'; path.write_text(text); before = path.read_bytes()
    with pytest.raises(ValueError): load_csv(path, source_kind='synthetic')
    assert path.read_bytes() == before


def test_comparison_aligns_patch_identity_and_rejects_incompatible_inputs(tmp_path):
    path = tmp_path/'a.csv'; path.write_text(CSV)
    perfect = load_csv(path, source_kind='synthetic')
    rows = [{'id': r['id'], 'rgb': r['rgb'], 'xyz': tuple(v * .8 for v in r['xyz'])} for r in perfect.rows]
    dim = MeasurementSet(rows, 'synthetic')
    report = compare_measurements(dim, perfect)
    assert report['summary']['change_mean_delta_e_2000'] < 0
    reordered = MeasurementSet(list(reversed(rows)), 'synthetic')
    assert compare_measurements(dim, reordered)['summary']['change_mean_delta_e_2000'] == pytest.approx(0, abs=1e-12)
    changed = copy.deepcopy(rows); changed[0]['rgb'] = (1, 1, 1)
    with pytest.raises(ValueError): compare_measurements(dim, MeasurementSet(changed, 'synthetic'))
    with pytest.raises(ValueError): MeasurementSet(rows, 'synthetic', white_xyz=(95, 1, 109))
    with pytest.raises(ValueError): compare_measurements(dim, MeasurementSet(rows, 'synthetic', white_xyz=(96, 100, 109)))


def test_export_never_promotes_preview_or_measured_label_to_hardware_acceptance(tmp_path):
    path = tmp_path/'a.csv'; path.write_text(CSV)
    report = evaluate_measurements(load_csv(path, source_kind='synthetic'))
    for invalid in (True, 0):
        altered = copy.deepcopy(report); altered['verification']['hardware_verified'] = invalid
        with pytest.raises(ValueError): save_report(altered, tmp_path/'invalid.json')
    report['display_studio_context'] = {'title': 'Example', 'scope': 'offline_preview', 'applied_to_device': False}
    save_report(report, tmp_path/'context.json')
    report['display_studio_context']['applied_to_device'] = True
    with pytest.raises(ValueError): save_report(report, tmp_path/'claimed.json')
    assert not (tmp_path/'claimed.json').exists()

