"""Real Qt interaction tests for the independent offline display workspace."""
import copy
import hashlib
import json
import os
import sys
import time
import types

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication
from display_studio.app import STYLE, Window
from display_studio.cli import main
from display_studio.color import DEFAULT_PARAMETERS
from display_studio.measurements import compare_measurements, load_csv
from display_studio.project import Project
from display_studio.selftest import REQUIRED_CHECKS, self_test, self_test_native, write_synthetic_csv, _wait_native_window


@pytest.fixture(scope='module')
def app():
    application = QApplication.instance() or QApplication(['display-studio-tests'])
    application.setStyleSheet(STYLE)
    return application


@pytest.fixture
def window(app):
    value = Window(confirm_close=False)
    value.show()
    app.processEvents()
    yield value
    if value.inspection_worker is not None:
        value.inspection_worker.wait(5000)
        app.processEvents()
    if value.native_worker is not None:
        value.native_worker.wait(5000)
        app.processEvents()
    value.close()
    app.processEvents()


def test_neutral_startup_has_rear_target_and_honest_offline_scope(window):
    assert window.project.parameters == DEFAULT_PARAMETERS
    assert np.array_equal(window.reference_rgb, window.preview_rgb)
    assert 'Rear LCD' in window.target_label.text()
    assert '未连接相机' in window.scope_label.text()
    assert '未写入设备' in window.scope_label.text()
    assert not window.native_export_button.isEnabled()
    assert '未接入机身' in window.firmware_scope_label.text()


def test_controls_update_preview_and_reset_local_project(window, app):
    window.title_edit.setText('Preserved pending title')
    window.parameter_controls['temperature_mired'].setValue(14)
    window.parameter_controls['gamma_relative'].setValue(1.1)
    window.gain_controls[2].setValue(.85)
    app.processEvents()
    assert window.project.title == 'Preserved pending title'
    assert window.project.parameters['temperature_mired'] == 14
    assert window.project.parameters['gamma_relative'] == 1.1
    assert window.project.parameters['rgb_gain'] == [1., 1., .85]
    assert not np.array_equal(window.preview_rgb, window.reference_rgb)
    window.reset_button.click()
    app.processEvents()
    assert window.project.parameters == DEFAULT_PARAMETERS
    assert np.array_equal(window.preview_rgb, window.reference_rgb)


def test_single_control_edit_preserves_other_loaded_parameter_precision(tmp_path, window, app):
    project = Project.new(title='High precision parameters')
    parameters = {'temperature_mired': 12.345, 'tint_duv': .0034567,
                  'saturation': .912345, 'hue_degrees': 2.34567,
                  'gamma_relative': 1.123456, 'contrast': .1234567,
                  'rgb_gain': [.987654, .976543, .965432]}
    project.set_parameters(parameters)
    path = tmp_path/'high-precision.a7crdisplay'
    project.save(path)
    assert window.open_project(path)
    assert window.project.parameters == parameters
    window.parameter_controls['gamma_relative'].setValue(1.2)
    app.processEvents()
    expected = copy.deepcopy(parameters)
    expected['gamma_relative'] = 1.2
    assert window.project.parameters == expected
    window.gain_controls[1].setValue(.95)
    app.processEvents()
    expected['rgb_gain'][1] = .95
    assert window.project.parameters == expected
    output = tmp_path/'edited.a7crdisplay'
    assert window.save_project(output)
    assert Project.load(output).parameters == expected


def test_project_save_reopen_retains_title_parameters_and_never_overwrites_silently(tmp_path, window):
    path = tmp_path/'后屏 project.a7crdisplay'
    window.title_edit.setText('后屏实验工程')
    assert window.apply_parameters({'contrast': .1, 'rgb_gain': [.9, .95, 1.]})
    # The ordinary commit is also triggered when the name field loses focus.
    window.title_edit.setText('后屏实验工程')
    window.title_edit.editingFinished.emit()
    assert window.save_project(path)
    original = path.read_bytes()
    document = window.project.to_dict()
    assert not window.save_project(path)
    assert path.read_bytes() == original
    window.reset_button.click()
    assert window.open_project(path)
    assert window.project.to_dict() == document == Project.load(path).to_dict()


def test_explicit_save_refuses_external_modification(tmp_path, window):
    path = tmp_path/'project.a7crdisplay'
    assert window.save_project(path)
    external = Project.new(title='Another writer')
    other = tmp_path/'other.a7crdisplay'
    external.save(other)
    path.write_bytes(other.read_bytes())
    assert window.apply_parameters({'contrast': .2})
    assert not window.save_project(path, overwrite=True)
    assert path.read_bytes() == other.read_bytes()
    assert 'SHA-256' in window.last_error


def test_explicit_save_replaces_only_opened_version(tmp_path, window):
    path = tmp_path/'project.a7crdisplay'
    assert window.save_project(path)
    first = path.read_bytes()
    assert window.apply_parameters({'contrast': -.1})
    assert window.save_project(path, overwrite=True)
    assert path.read_bytes() != first
    assert Project.load(path).parameters['contrast'] == -.1
    other = tmp_path/'other.a7crdisplay'
    Project.new().save(other)
    other_bytes = other.read_bytes()
    assert not window.save_project(other, overwrite=True)
    assert other.read_bytes() == other_bytes


@pytest.mark.parametrize('parameters', [
    {'gamma_relative': float('nan')}, {'tint_duv': .2}, {'rgb_gain': [1, 1]},
    {'saturation': True}, {'unknown': 1},
])
def test_invalid_parameters_preserve_project_and_preview(window, parameters):
    before = window.project.to_dict()
    preview = window.preview_rgb.copy()
    assert not window.apply_parameters(parameters)
    assert window.project.to_dict() == before
    assert np.array_equal(window.preview_rgb, preview)
    assert window.last_error


def test_invalid_project_keeps_current_project(tmp_path, window):
    assert window.apply_parameters({'saturation': .7})
    before = window.project.to_dict()
    path = tmp_path/'bad.json'
    path.write_text('{"schema":"recipe-studio/old"}', encoding='utf-8')
    assert not window.open_project(path)
    assert window.project.to_dict() == before


def test_patch_button_writes_images_manifest_and_refuses_existing_directory(tmp_path, window, app):
    target = tmp_path/'色卡'
    window.preset_combo.setCurrentIndex(window.preset_combo.findData('primaries6'))
    window.patch_output_edit.setText(str(target))
    window.generate_button.click()
    app.processEvents()
    assert (target/'manifest.json').is_file(), window.last_error
    assert len(list(target.glob('*.png'))) == 6
    before = {path.name: path.read_bytes() for path in target.iterdir()}
    window.generate_button.click()
    assert window.last_error
    assert before == {path.name: path.read_bytes() for path in target.iterdir()}


def _load_pair(tmp_path, window, *, source_kind='synthetic', instrument=''):
    for role in ('before', 'after'):
        path = tmp_path/f'{role}.csv'
        write_synthetic_csv(path, baseline=role == 'before')
        assert window.load_measurement(role, path, source_kind=source_kind, instrument=instrument)


def test_measurement_compare_export_matches_independent_calculation(tmp_path, window, app):
    _load_pair(tmp_path, window)
    window.compare_button.click()
    app.processEvents()
    expected = compare_measurements(load_csv(tmp_path/'before.csv', source_kind='synthetic'),
                                    load_csv(tmp_path/'after.csv', source_kind='synthetic'))
    context = window.report['display_studio_context']
    assert context['parameters'] == window.project.parameters
    assert context['scope'] == 'offline_preview' and context['applied_to_device'] is False
    assert {key: value for key, value in window.report.items() if key != 'display_studio_context'} == expected
    assert window.report['source_kind'] == 'synthetic'
    output = tmp_path/'comparison.json'
    assert window.export_report(output)
    original = output.read_bytes()
    assert json.loads(original) == window.report
    assert not window.export_report(output)
    assert output.read_bytes() == original


def test_measurement_invalid_import_retains_successful_inputs_and_report(tmp_path, window):
    _load_pair(tmp_path, window)
    assert window.compare()
    before, report = window.before_measurements.to_dict(), copy.deepcopy(window.report)
    path = tmp_path/'invalid.csv'
    path.write_text('patch_id,r,g,b,X,Y,Z\ninvalid,1,2,3,nan,1,1\n', encoding='utf-8')
    assert not window.load_measurement('before', path, source_kind='synthetic')
    assert window.before_measurements.to_dict() == before
    assert window.report == report


def test_measured_source_requires_instrument_and_cannot_mix_synthetic(tmp_path, window):
    path = tmp_path/'sample.csv'
    write_synthetic_csv(path)
    assert not window.load_measurement('before', path, source_kind='measured')
    assert window.before_measurements is None
    assert window.load_measurement('before', path, source_kind='measured', instrument='Declared fixture instrument')
    assert window.load_measurement('after', path, source_kind='synthetic')
    assert not window.compare()
    assert window.report is None


def test_report_invalidates_when_project_context_changes(tmp_path, window):
    _load_pair(tmp_path, window)
    assert window.compare()
    assert window.apply_parameters({'contrast': .1})
    assert window.report is None
    assert not window.export_report(tmp_path/'must-not-exist.json')
    assert not (tmp_path/'must-not-exist.json').exists()
    assert window.compare()
    window.title_edit.setText('A different context')
    window.title_edit.editingFinished.emit()
    assert window.report is None


def test_new_project_discards_measurements_and_returns_neutral(tmp_path, window):
    _load_pair(tmp_path, window)
    assert window.apply_parameters({'contrast': .1})
    assert window.compare()
    assert window.new_project()
    assert window.project.parameters == DEFAULT_PARAMETERS
    assert window.before_measurements is window.after_measurements is window.report is None


def test_cli_local_project_and_existing_file_protection(tmp_path, capsys):
    path = tmp_path/'cli.a7crdisplay'
    assert main(['new', '--title', 'CLI fixture', '--output', str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['camera_io'] is False
    assert result['actual_camera_accuracy_verified'] is False
    original = path.read_bytes()
    assert main(['new', '--output', str(path)]) == 1
    assert not json.loads(capsys.readouterr().out)['ok']
    assert path.read_bytes() == original
    assert main(['inspect', str(path)]) == 0
    assert json.loads(capsys.readouterr().out)['project'] == Project.load(path).to_dict()


def test_cli_measurement_report_keeps_synthetic_scope(tmp_path, capsys):
    before, after = tmp_path/'before.csv', tmp_path/'after.csv'
    write_synthetic_csv(before, baseline=True)
    write_synthetic_csv(after)
    report = tmp_path/'report.json'
    assert main(['compare', str(before), str(after), '--source-kind', 'synthetic', '--output', str(report)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['report']['source_kind'] == 'synthetic'
    assert result['report']['verification']['hardware_verified'] is False
    assert result['report'] == json.loads(report.read_bytes())


def test_self_test_real_widgets_and_output_files(tmp_path, app):
    destination = tmp_path/'完整 GUI 验收'
    assert self_test(destination) == 0
    result = json.loads((destination/'result.json').read_bytes())
    assert set(REQUIRED_CHECKS) == set(result['checks'])
    assert all(result['checks'].values())
    assert result['camera_io'] is False
    assert result['actual_camera_accuracy_verified'] is False
    assert result['hardware_acceptance'] == 'pending'
    assert result['measurement_source'] == 'synthetic'
    assert result['qt_platform'] == app.platformName()
    assert Project.load(destination/'project.a7crdisplay').title == 'A7CR Display Studio offline acceptance'
    assert (destination/'gui.png').stat().st_size > 1000
    original = {path.relative_to(destination): path.read_bytes() for path in destination.rglob('*') if path.is_file()}
    assert self_test(destination) == 2
    assert original == {path.relative_to(destination): path.read_bytes() for path in destination.rglob('*') if path.is_file()}


def test_self_test_existing_output_is_rejected_before_window(tmp_path, monkeypatch):
    from display_studio import app as app_module
    destination = tmp_path/'existing'
    destination.mkdir()
    user_file = destination/'user-data.txt'
    user_file.write_bytes(b'user data must be preserved')
    def unexpected(*args, **kwargs):
        raise AssertionError('Existing output must be rejected before constructing a window')
    monkeypatch.setattr(app_module, 'Window', unexpected)
    assert self_test(destination) == 2
    assert list(destination.iterdir()) == [user_file]
    assert user_file.read_bytes() == b'user data must be preserved'


def test_self_test_parent_file_error_returns_two(tmp_path):
    parent = tmp_path/'ordinary-file'
    parent.write_bytes(b'preserve')
    assert self_test(parent/'new-output') == 2
    assert parent.read_bytes() == b'preserve'


def test_firmware_inspection_is_read_only_and_rejects_wrong_images(tmp_path, window, app):
    assert not window.inspect_from_controls()
    assert window.inspection_worker is None
    cp, ap = tmp_path/'CP.bin', tmp_path/'AP.bin'
    cp.write_bytes(b'not a supported CP image')
    ap.write_bytes(b'not a supported AP image')
    before = cp.read_bytes(), ap.read_bytes(), window.project.to_dict()
    window.firmware_path_edits['CP'].setText(str(cp))
    window.firmware_path_edits['AP'].setText(str(ap))
    window.inspect_button.click()
    assert window.inspection_worker is not None
    deadline = time.monotonic()+5
    while window.inspection_worker is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert window.inspection_worker is None
    assert window.last_error
    assert window.identity_report is None
    assert not window.native_export_button.isEnabled()
    assert before == (cp.read_bytes(), ap.read_bytes(), window.project.to_dict())
    assert window.inspect_button.isEnabled()


@pytest.fixture
def mock_candidate_boundary(tmp_path, monkeypatch):
    """UI/file lifecycle fixture only; this does not exercise camera firmware."""
    import display_studio.app as ui
    from tools.display_calibration import evidence

    cp, ap = b'CP mock GUI input only', b'AP mock GUI input only'
    cp_path, ap_path = tmp_path/'mock-cp.bin', tmp_path/'mock-ap.bin'
    cp_path.write_bytes(cp)
    ap_path.write_bytes(ap)
    sha = lambda raw: hashlib.sha256(raw).hexdigest()
    identity = {'schema': 'mock-identity/1', 'firmware': '2.70',
                'cp_sha256': sha(cp), 'ap_sha256': sha(ap)}
    def read_pair(cp_source, ap_source):
        if ui.read_bytes(cp_source) != cp or ui.read_bytes(ap_source) != ap:
            raise ValueError('Mock source changed')
        return cp, ap, copy.deepcopy(identity)
    monkeypatch.setattr(ui, '_read_firmware_pair', read_pair)
    monkeypatch.setitem(evidence.BASELINES, '2.70', {'cp_bytes': len(cp), 'ap_bytes': len(ap)})
    module = types.ModuleType('tools.display_calibration.candidate')
    calls = []
    candidate_bytes = bytes([cp[0] ^ 1])+cp[1:]
    def build(source_cp, source_ap, parameters, *, enabled=True):
        assert (source_cp, source_ap) == (cp, ap)
        calls.append({'parameters': copy.deepcopy(parameters), 'enabled': enabled})
        return {'image': candidate_bytes,
                'restoration': {'schema': 'mock-restoration/1', 'candidate_cp_sha256': sha(candidate_bytes)},
                'report': {'schema': 'mock-candidate-api/1', 'parameters': copy.deepcopy(parameters),
                           'source_kind': 'synthetic-unit-boundary', 'camera_io': False}}
    def restore(candidate, record):
        if candidate != candidate_bytes or record.get('candidate_cp_sha256') != sha(candidate):
            raise ValueError('Mock candidate or restore record differs')
        return cp
    module.build_candidate, module.restore_candidate = build, restore
    monkeypatch.setitem(sys.modules, 'tools.display_calibration.candidate', module)
    return {'cp': cp, 'ap': ap, 'cp_path': cp_path, 'ap_path': ap_path,
            'identity': identity, 'calls': calls, 'module': module}


def _verify_mock_pair(window, app, fixture):
    for key in ('CP', 'AP'):
        window.firmware_path_edits[key].setText(str(fixture[key.lower()+'_path']))
    window.inspect_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.identity_report == fixture['identity']
    assert window.native_export_button.isEnabled()


def test_mock_boundary_gui_candidate_restore_preserves_parameters_and_inputs(tmp_path, window, app, mock_candidate_boundary):
    fixture = mock_candidate_boundary
    assert not window.export_candidate_from_controls()
    _verify_mock_pair(window, app, fixture)
    precise = {'temperature_mired': 3.123456, 'tint_duv': .00123456,
               'rgb_gain': [.987654, .976543, .965432]}
    assert window.apply_parameters(precise)
    document = window.project.to_dict()
    folder = tmp_path/'candidate'
    window.native_output_edit.setText(str(folder))
    window.native_export_button.click()
    assert window.native_worker is not None
    assert not window.parameter_controls['gamma_relative'].isEnabled()
    _wait_native_window(app, window, timeout=5)
    assert fixture['calls'] == [{'parameters': window.project.parameters, 'enabled': True}]
    assert window.last_candidate_result['local_restore_byte_exact'] is True
    assert set(path.name for path in folder.iterdir()) == {'cpapp-display-research.bin', 'RESTORE.json', 'REPORT.json'}
    window.restore_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.last_restore_result is not None
    assert (tmp_path/'cpapp-restored.bin').read_bytes() == fixture['cp']
    assert fixture['cp_path'].read_bytes() == fixture['cp']
    assert fixture['ap_path'].read_bytes() == fixture['ap']
    assert window.project.to_dict() == document
    assert window.parameter_controls['gamma_relative'].isEnabled()


def test_mock_boundary_path_change_disables_export_until_identity_matches(window, app, mock_candidate_boundary):
    fixture = mock_candidate_boundary
    _verify_mock_pair(window, app, fixture)
    window.firmware_path_edits['CP'].setText('different-file.bin')
    assert not window.native_export_button.isEnabled()
    assert not window.export_candidate_from_controls()
    assert window.native_worker is None
    assert fixture['calls'] == []


def test_mock_boundary_existing_outputs_and_invalid_candidate_preserve_valid_result(tmp_path, window, app, mock_candidate_boundary):
    fixture = mock_candidate_boundary
    _verify_mock_pair(window, app, fixture)
    folder = tmp_path/'candidate'
    window.native_output_edit.setText(str(folder))
    window.native_export_button.click()
    _wait_native_window(app, window, timeout=5)
    expected = {path.name: path.read_bytes() for path in folder.iterdir()}
    previous = copy.deepcopy(window.last_candidate_result)
    window.native_export_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.last_error and window.last_candidate_result == previous
    assert expected == {path.name: path.read_bytes() for path in folder.iterdir()}
    window.restore_button.click()
    _wait_native_window(app, window, timeout=5)
    restored = tmp_path/'cpapp-restored.bin'
    restore_result = copy.deepcopy(window.last_restore_result)
    window.restore_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.last_error and window.last_restore_result == restore_result
    assert restored.read_bytes() == fixture['cp']
    corrupt = tmp_path/'corrupt.bin'
    corrupt.write_bytes(b'invalid candidate')
    rejected = tmp_path/'must-not-exist.bin'
    window.restore_path_edits['candidate'].setText(str(corrupt))
    window.restore_path_edits['output'].setText(str(rejected))
    window.restore_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.last_error and not rejected.exists()
    assert window.last_restore_result == restore_result
    assert expected == {path.name: path.read_bytes() for path in folder.iterdir()}


def test_mock_boundary_adapter_failure_creates_no_output(tmp_path, window, app, mock_candidate_boundary, monkeypatch):
    fixture = mock_candidate_boundary
    _verify_mock_pair(window, app, fixture)
    def fail(*args, **kwargs):
        raise ValueError('Intentional mock adapter failure')
    monkeypatch.setattr(fixture['module'], 'build_candidate', fail)
    output = tmp_path/'must-not-exist'
    window.native_output_edit.setText(str(output))
    before = window.project.to_dict()
    window.native_export_button.click()
    _wait_native_window(app, window, timeout=5)
    assert window.last_error and not output.exists()
    assert window.last_candidate_result is None
    assert window.project.to_dict() == before
    assert fixture['cp_path'].read_bytes() == fixture['cp']
    assert fixture['ap_path'].read_bytes() == fixture['ap']


def test_native_self_test_preserves_existing_output_before_reading_images(tmp_path, monkeypatch):
    import display_studio.app as ui
    output = tmp_path/'existing'
    output.mkdir()
    marker = output/'user-data.txt'
    marker.write_bytes(b'preserve')
    def unexpected(*args, **kwargs):
        raise AssertionError('Existing output must be rejected before constructing Qt')
    monkeypatch.setattr(ui, 'Window', unexpected)
    assert self_test_native(output, tmp_path/'missing-cp', tmp_path/'missing-ap') == 2
    assert list(output.iterdir()) == [marker]
    assert marker.read_bytes() == b'preserve'


def test_native_self_test_unknown_images_are_not_firmware_acceptance(tmp_path):
    cp, ap = tmp_path/'unknown-cp.bin', tmp_path/'unknown-ap.bin'
    cp.write_bytes(b'not firmware')
    ap.write_bytes(b'not firmware')
    output = tmp_path/'failed-native-check'
    assert self_test_native(output, cp, ap) == 1
    result = json.loads((output/'result.native.json').read_bytes())
    assert result['ok'] is False
    assert not any(result['native_checks'].values())
    assert result['camera_io'] is False and result['hardware_acceptance'] == 'pending'
    assert not (output/'candidate').exists()
    assert cp.read_bytes() == ap.read_bytes() == b'not firmware'
