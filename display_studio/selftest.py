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
        application.processEvents()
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
