"""Exercise real Qt controls and outputs without a device or network transport."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import sys
import time

from . import APP_NAME, __version__


REQUIRED_CHECKS = (
    'window_created', 'rear_lcd_target_visible', 'neutral_preview_identity',
    'parameters_edited', 'project_saved_and_reopened', 'patches_generated',
    'measurements_compared', 'report_exported', 'invalid_input_rejected',
    'existing_output_preserved', 'offline_scope_visible', 'screenshot_saved',
    'firmware_identity_panel_readonly',
)

NATIVE_CHECKS = (
    'window_created', 'firmware_pair_verified', 'candidate_exported_via_gui',
    'candidate_inputs_preserved', 'candidate_report_bound', 'project_parameters_preserved',
    'restored_via_gui', 'restored_cp_byte_exact', 'existing_outputs_preserved',
    'corrupt_candidate_rejected', 'research_scope_visible', 'screenshot_saved',
)


def write_synthetic_csv(path, *, baseline=False):
    """Deterministic test samples, explicitly not measurements from an A7CR."""
    import numpy as np
    from .color import rgb_to_xyz
    from .patches import patch_set

    with Path(path).open('x', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(('patch_id', 'r', 'g', 'b', 'X', 'Y', 'Z'))
        for patch in patch_set('standard30'):
            rgb = np.array(patch['rgb'], dtype=np.float64)/255.
            # Two known mathematical inputs only. Their difference is not a
            # prediction that the project would improve a physical panel.
            if baseline:
                rgb = np.clip(rgb*np.array([.94, .98, .91]), 0., 1.)
            xyz = rgb_to_xyz(rgb)
            writer.writerow((patch['id'], *patch['rgb'], *(f'{value:.9f}' for value in xyz)))


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _new_output(output):
    output = Path(output)
    if output.exists() or output.is_symlink():
        return None
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError:
        return None
    return output


def _settle_window(application):
    # A scrollbar introduced on the first frame posts a second layout pass.
    # Let the native layout settle before evaluating/capturing the viewport.
    for _ in range(4):
        application.processEvents()
        time.sleep(.02)


def self_test(output):
    """Return 0 for passing checks, 1 for failure, 2 for protected output.

    The existing-path rejection occurs before creating Qt or importing the UI.
    This permits frozen package verification to assert preservation reliably.
    """
    destination = _new_output(output)
    if destination is None:
        print(json.dumps({'ok': False, 'error': 'Self-test output must be a new directory',
                          'camera_io': False}, ensure_ascii=False))
        return 2
    result = {'app_name': APP_NAME, 'app_version': __version__,
              'frozen': bool(getattr(sys, 'frozen', False)),
              'checks': {name: False for name in REQUIRED_CHECKS},
              'camera_io': False, 'actual_camera_accuracy_verified': False,
              'hardware_acceptance': 'pending', 'measurement_source': 'synthetic',
              'measurement_scope': 'mathematical workflow fixture, not camera calibration'}
    window = None
    try:
        import numpy as np
        from PySide6.QtCore import qVersion
        from PySide6.QtWidgets import QApplication
        from .app import STYLE, Window, build_info
        from .measurements import compare_measurements, load_csv
        from .project import Project

        application = QApplication.instance() or QApplication([APP_NAME, '--self-test'])
        application.setApplicationName(APP_NAME)
        application.setStyleSheet(STYLE)
        result.update(qt_platform=application.platformName(), qt_version=qVersion(), build_info=build_info())
        window = Window(confirm_close=False)
        window.show()
        application.processEvents()
        checks = result['checks']
        checks['window_created'] = window.isVisible() and window.navigation.count() >= 5
        checks['rear_lcd_target_visible'] = 'A7CR' in window.target_label.text() and 'Rear LCD' in window.target_label.text()
        checks['neutral_preview_identity'] = np.array_equal(window.reference_rgb, window.preview_rgb)

        window.navigation.setCurrentRow(1)
        window.title_edit.setText('A7CR Display Studio offline acceptance')
        window.title_edit.editingFinished.emit()
        parameters = {'temperature_mired': 12., 'tint_duv': .002, 'saturation': .90,
                      'hue_degrees': 3., 'gamma_relative': 1.05, 'contrast': .06}
        for name, value in parameters.items():
            window.parameter_controls[name].setValue(value)
        for control, value in zip(window.gain_controls, (.98, .99, 1.)):
            control.setValue(value)
        application.processEvents()
        parameters['rgb_gain'] = [.98, .99, 1.]
        checks['parameters_edited'] = window.project.parameters == parameters and not np.array_equal(window.reference_rgb, window.preview_rgb)
        document = window.project.to_dict()
        assert window.save_project(destination/'project.a7crdisplay'), window.last_error
        window.reset_button.click()
        application.processEvents()
        assert np.array_equal(window.reference_rgb, window.preview_rgb)
        assert window.open_project(destination/'project.a7crdisplay'), window.last_error
        checks['project_saved_and_reopened'] = window.project.to_dict() == document == Project.load(destination/'project.a7crdisplay').to_dict()

        window.navigation.setCurrentRow(2)
        window.patch_output_edit.setText(str(destination/'patches'))
        window.generate_button.click()
        application.processEvents()
        assert window.patch_manifest is not None, window.last_error
        manifest = json.loads((destination/'patches'/'manifest.json').read_bytes())
        checks['patches_generated'] = manifest == window.patch_manifest and len(list((destination/'patches').glob('*.png'))) == 30

        write_synthetic_csv(destination/'before.csv', baseline=True)
        write_synthetic_csv(destination/'after.csv')
        window.navigation.setCurrentRow(3)
        window.source_kind_combo.setCurrentIndex(window.source_kind_combo.findData('synthetic'))
        for role in ('before', 'after'):
            window.measurement_path_edits[role].setText(str(destination/f'{role}.csv'))
            assert window.load_measurement_from_controls(role), window.last_error
        window.compare_button.click()
        application.processEvents()
        expected = compare_measurements(load_csv(destination/'before.csv', source_kind='synthetic'),
                                        load_csv(destination/'after.csv', source_kind='synthetic'))
        expected['display_studio_context'] = {'title': window.project.title,
            'parameters': window.project.parameters, 'scope': 'offline_preview',
            'applied_to_device': False, 'display_target': 'rear-lcd',
            'actual_camera_accuracy_verified': False, 'hardware_acceptance': 'pending'}
        checks['measurements_compared'] = window.report == expected and window.report['report_type'] == 'comparison'
        assert window.export_report(destination/'comparison.json'), window.last_error
        checks['report_exported'] = json.loads((destination/'comparison.json').read_bytes()) == expected

        before_document = window.project.to_dict()
        before_measurement = window.before_measurements.to_dict()
        before_report = json.loads(json.dumps(window.report))
        (destination/'invalid-project.json').write_text('{"schema":"not-a-display-project"}', encoding='utf-8')
        (destination/'invalid-measurements.csv').write_text('patch_id,r,g,b,X,Y,Z\ninvalid,256,0,0,1,1,1\n', encoding='utf-8')
        rejected = [not window.open_project(destination/'invalid-project.json'),
                    not window.apply_parameters({'gamma_relative': float('nan')}),
                    not window.load_measurement('before', destination/'invalid-measurements.csv', source_kind='synthetic')]
        checks['invalid_input_rejected'] = all(rejected) and window.project.to_dict() == before_document and window.before_measurements.to_dict() == before_measurement and window.report == before_report
        protected = [destination/'project.a7crdisplay', destination/'comparison.json', destination/'patches'/'manifest.json']
        hashes = [_digest(path) for path in protected]
        refused = [not window.save_project(protected[0]), not window.export_report(protected[1]),
                   not window.generate_patch_files(destination/'patches')]
        checks['existing_output_preserved'] = all(refused) and hashes == [_digest(path) for path in protected]

        window.navigation.setCurrentRow(5)
        cp_path, ap_path = destination/'unknown-CP.bin', destination/'unknown-AP.bin'
        cp_path.write_bytes(b'not an examined CP image\n')
        ap_path.write_bytes(b'not an examined AP image\n')
        image_hashes = _digest(cp_path), _digest(ap_path)
        window.firmware_path_edits['CP'].setText(str(cp_path))
        window.firmware_path_edits['AP'].setText(str(ap_path))
        window.inspect_button.click()
        submitted = window.inspection_worker is not None
        deadline = time.monotonic()+10
        while window.inspection_worker is not None and time.monotonic() < deadline:
            application.processEvents()
            time.sleep(.01)
        checks['firmware_identity_panel_readonly'] = (submitted and window.inspection_worker is None
            and bool(window.last_error) and window.identity_report is None
            and window.project.to_dict() == before_document
            and image_hashes == (_digest(cp_path), _digest(ap_path))
            and not window.native_export_button.isEnabled())
        checks['offline_scope_visible'] = ('未连接相机' in window.scope_label.text() and '未写入设备' in window.scope_label.text()
            and '硬件验收待完成' in window.report_scope_label.text() and not window.native_export_button.isEnabled())

        window.navigation.setCurrentRow(1)
        window._status('离线 GUI 验收已完成：工程、预览、色卡与合成测量；机身验收待完成。')
        _settle_window(application)
        screenshot = window.grab()
        checks['screenshot_saved'] = screenshot.width() >= 900 and screenshot.height() >= 500 and screenshot.save(str(destination/'gui.png'))
        result['files'] = {path.relative_to(destination).as_posix(): _digest(path)
                           for path in sorted(destination.rglob('*')) if path.is_file()}
        result['ok'] = all(checks.values())
    except Exception as error:
        result['ok'] = False
        result['error_type'] = type(error).__name__
        result['error'] = str(error).replace(str(destination.resolve()), '<self-test-output>')
    finally:
        if window is not None:
            window.close()
        (destination/'result.json').write_text(json.dumps(result, ensure_ascii=False, sort_keys=True,
                                                       indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print(json.dumps({'ok': result['ok'], 'app_version': __version__, 'camera_io': False,
                      'checks': result['checks']}, ensure_ascii=False))
    return 0 if result['ok'] else 1


def _wait_native_window(application, window, *, timeout=120):
    deadline = time.monotonic()+timeout
    while any(worker is not None for worker in (window.inspection_worker, window.native_worker)):
        if time.monotonic() >= deadline:
            raise TimeoutError('Local native file task did not finish before its deadline')
        application.processEvents()
        time.sleep(.01)
    application.processEvents()


def self_test_native(output, cp_path, ap_path):
    """Separate real-input GUI workflow; this is not one of the synthetic checks."""
    destination = _new_output(output)
    if destination is None:
        print(json.dumps({'ok': False, 'error': 'Native self-test output must be a new directory',
                          'camera_io': False}, ensure_ascii=False))
        return 2
    result = {'app_name': APP_NAME, 'app_version': __version__,
              'frozen': bool(getattr(sys, 'frozen', False)),
              'native_checks': {name: False for name in NATIVE_CHECKS},
              'camera_io': False, 'actual_camera_accuracy_verified': False,
              'hardware_acceptance': 'pending',
              'scope': 'local research CP candidate and exact local restoration; not a DAT or device installation'}
    window = None
    try:
        from PySide6.QtCore import qVersion
        from PySide6.QtWidgets import QApplication
        from .app import STYLE, Window, build_info
        from .project import Project, canonical_bytes, read_bytes, strict_json_loads
        from tools.display_calibration.evidence import BASELINES, inspect_firmware

        cp_path, ap_path = Path(cp_path).resolve(), Path(ap_path).resolve()
        cp = read_bytes(cp_path, limit=BASELINES['2.70']['cp_bytes'])
        ap = read_bytes(ap_path, limit=BASELINES['2.70']['ap_bytes'])
        identity = inspect_firmware(cp, ap)
        result['inputs'] = {'firmware': identity['firmware'],
            'cp': {'bytes': len(cp), 'sha256': hashlib.sha256(cp).hexdigest()},
            'ap': {'bytes': len(ap), 'sha256': hashlib.sha256(ap).hexdigest()}}
        application = QApplication.instance() or QApplication([APP_NAME, '--self-test-native'])
        application.setApplicationName(APP_NAME)
        application.setStyleSheet(STYLE)
        result.update(qt_platform=application.platformName(), qt_version=qVersion(), build_info=build_info())
        window = Window(confirm_close=False)
        window.show()
        application.processEvents()
        checks = result['native_checks']
        checks['window_created'] = window.isVisible() and window.navigation.count() >= 6
        window.title_edit.setText('A7CR Display Studio native offline acceptance')
        window.title_edit.editingFinished.emit()
        # Nontrivial, high-precision values exercise the actual saved project.
        parameters = {'temperature_mired': 5.125, 'tint_duv': .0012345,
            'saturation': .987654, 'hue_degrees': 1.25, 'gamma_relative': 1.05,
            'contrast': .02, 'rgb_gain': [.987654, .976543, .965432]}
        assert window.apply_parameters(parameters), window.last_error
        assert window.save_project(destination/'project.a7crdisplay'), window.last_error
        document = window.project.to_dict()

        window.navigation.setCurrentRow(5)
        window.native_tabs.setCurrentIndex(0)
        window.firmware_path_edits['CP'].setText(str(cp_path))
        window.firmware_path_edits['AP'].setText(str(ap_path))
        window.inspect_button.click()
        _wait_native_window(application, window)
        checks['firmware_pair_verified'] = window.identity_report == identity and window.native_export_button.isEnabled()
        assert checks['firmware_pair_verified'], window.last_error
        candidate_dir = destination/'candidate'
        window.native_output_edit.setText(str(candidate_dir))
        window.native_export_button.click()
        submitted = window.native_worker is not None
        _wait_native_window(application, window)
        assert window.last_candidate_result is not None, window.last_error
        candidate_path = candidate_dir/'cpapp-display-research.bin'
        record_path, report_path = candidate_dir/'RESTORE.json', candidate_dir/'REPORT.json'
        candidate = read_bytes(candidate_path, limit=len(cp))
        record, report = strict_json_loads(read_bytes(record_path)), strict_json_loads(read_bytes(report_path))
        checks['candidate_exported_via_gui'] = submitted and len(candidate) == len(cp) and candidate != cp
        checks['candidate_report_bound'] = (
            report == window.last_candidate_result['report']
            and record == window.last_candidate_result['restoration']
            and report.get('schema') == 'a7cr-display-cp-candidate/1'
            and record.get('schema') == 'a7cr-display-cp-restoration/1'
            and report.get('parameters') == window.project.parameters
            and report.get('parameters_sha256') == hashlib.sha256(canonical_bytes(window.project.parameters)).hexdigest()
            and all(item.get('source_cp_sha256') == result['inputs']['cp']['sha256']
                    and item.get('source_ap_sha256') == result['inputs']['ap']['sha256']
                    and item.get('candidate_cp_sha256') == hashlib.sha256(candidate).hexdigest()
                    and item.get('cp_bytes') == len(cp) for item in (report, record))
            and report.get('camera_io') is False and report.get('dat_created') is False
            and report.get('firmware_installed') is False and report.get('hardware_acceptance') == 'pending')
        restored_path = destination/'cpapp-restored.bin'
        window.native_tabs.setCurrentIndex(1)
        window.restore_path_edits['output'].setText(str(restored_path))
        window.restore_button.click()
        restore_submitted = window.native_worker is not None
        _wait_native_window(application, window)
        checks['restored_via_gui'] = restore_submitted and window.last_restore_result is not None and restored_path.is_file()
        assert checks['restored_via_gui'], window.last_error
        checks['restored_cp_byte_exact'] = read_bytes(restored_path, limit=len(cp)) == cp
        checks['project_parameters_preserved'] = window.project.to_dict() == document == Project.load(destination/'project.a7crdisplay').to_dict()

        protected = [candidate_path, record_path, report_path, restored_path]
        protected_hashes = [_digest(path) for path in protected]
        previous_candidate, previous_restore = window.last_candidate_result, window.last_restore_result
        window.native_tabs.setCurrentIndex(0)
        window.native_export_button.click()
        _wait_native_window(application, window)
        duplicate_export_rejected = bool(window.last_error)
        window.native_tabs.setCurrentIndex(1)
        window.restore_button.click()
        _wait_native_window(application, window)
        checks['existing_outputs_preserved'] = (duplicate_export_rejected and bool(window.last_error)
            and window.last_candidate_result == previous_candidate and window.last_restore_result == previous_restore
            and protected_hashes == [_digest(path) for path in protected])

        corrupt = bytearray(candidate)
        corrupt[0] ^= 1
        corrupt_path, rejected_output = destination/'corrupt-candidate.bin', destination/'must-not-be-restored.bin'
        corrupt_path.write_bytes(corrupt)
        window.restore_path_edits['candidate'].setText(str(corrupt_path))
        window.restore_path_edits['output'].setText(str(rejected_output))
        window.restore_button.click()
        _wait_native_window(application, window)
        checks['corrupt_candidate_rejected'] = (bool(window.last_error) and not rejected_output.exists()
            and window.last_restore_result == previous_restore and _digest(candidate_path) == protected_hashes[0])
        result['negative_case'] = {'operation': 'restore', 'mutated_byte_offset': 0,
            'xor_value': 1, 'corrupt_candidate_sha256': hashlib.sha256(corrupt).hexdigest(),
            'output_created': rejected_output.exists()}
        corrupt_path.unlink()
        checks['candidate_inputs_preserved'] = (read_bytes(cp_path, limit=len(cp)) == cp
            and read_bytes(ap_path, limit=len(ap)) == ap)
        checks['research_scope_visible'] = ('不是可直接升级的 DAT' in window.firmware_scope_label.text()
            and '不连接或刷写相机' in window.firmware_scope_label.text()
            and '机身验收待完成' in window.firmware_scope_label.text())
        window.restore_path_edits['candidate'].setText(str(candidate_path))
        window.restore_path_edits['record'].setText(str(record_path))
        window.restore_path_edits['output'].setText(str(restored_path))
        window.navigation.setCurrentRow(5)
        window.native_tabs.setCurrentIndex(1)
        window._status('原生候选导出与完整 CP 本地恢复已验收；没有生成 DAT 或连接相机，机身验收待完成。')
        _settle_window(application)
        screenshot = window.grab()
        checks['screenshot_saved'] = screenshot.width() >= 900 and screenshot.height() >= 500 and screenshot.save(str(destination/'gui-native.png'))
        paths = {'project': destination/'project.a7crdisplay', 'candidate': candidate_path,
                 'restoration': record_path, 'report': report_path, 'restored': restored_path}
        result['outputs'] = {name: {'path': path.relative_to(destination).as_posix(),
            'bytes': path.stat().st_size, 'sha256': _digest(path)} for name, path in paths.items()}
        result['candidate_report'], result['restoration_record'] = report, record
        result['files'] = {path.relative_to(destination).as_posix(): _digest(path)
                           for path in sorted(destination.rglob('*')) if path.is_file()}
        result['ok'] = all(checks.values())
    except Exception as error:
        result['ok'] = False
        result['error_type'] = type(error).__name__
        message = str(error).replace(str(destination.resolve()), '<self-test-output>')
        for path, marker in ((cp_path, '<source-cp>'), (ap_path, '<source-ap>')):
            message = message.replace(str(path), marker)
        result['error'] = message
    finally:
        if window is not None:
            for worker in (window.inspection_worker, window.native_worker):
                if worker is not None:
                    worker.wait(5000)
            window.close()
        (destination/'result.native.json').write_text(json.dumps(result, ensure_ascii=False, sort_keys=True,
            indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print(json.dumps({'ok': result['ok'], 'app_version': __version__, 'camera_io': False,
                      'native_checks': result['native_checks']}, ensure_ascii=False))
    return 0 if result['ok'] else 1
