"""Offscreen Qt replay of BIN Studio RC3, using its pinned published source ZIP."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
from unittest.mock import patch
import zipfile

SOURCE = '7eb75963097c8b9d53b5faf2543dfe57dfef46f03e8920ece4056c2b2a3b40c8'
EXAMPLES = Path(__file__).resolve().parents[3] / 'docs/examples/sd260'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def replay(source, temp):
    assert digest(source.read_bytes()) == SOURCE
    with zipfile.ZipFile(source) as z:
        z.extractall(temp / 'src')
    src = temp / 'src' / 'A7CR-BIN-Studio-source'
    sys.path.insert(0, str(src))
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    import PySide6
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
    from PySide6.QtTest import QTest
    import bin_studio.gui as gui
    from tools.sd_lut.native_bin import NativeBIN
    assert gui.__version__ == '1.1.0-rc3'
    assert Path(gui.__file__).resolve().is_relative_to(src.resolve())
    app = QApplication.instance() or QApplication([])
    assert app.platformName() == 'offscreen'
    project = EXAMPLES / 'six-slot-r2.a7crproject'
    original, reset = [(EXAMPLES / k).read_bytes() for k in ('A7CR6.BIN', 'six-reset-r2.BIN')]
    source_hash = digest(project.read_bytes())
    # Work only on disposable copies. Qt supplies real signals, slots and widgets.
    start = temp / '示例工程.a7crproject'
    start.write_bytes(project.read_bytes())
    events = []

    def click(widget):
        assert widget.isEnabled()
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
        app.processEvents()

    def file_action(name, callback, path):
        with patch.object(QFileDialog, name, return_value=(str(path), '')) as picker:
            callback()
            app.processEvents()
            picker.assert_called_once()

    def export(name, revision, expected=None):
        path = temp / name / 'A7CR6.BIN'
        path.parent.mkdir()
        file_action('getSaveFileName', lambda: click(w.export_button), path)
        value = path.read_bytes()
        doc = NativeBIN.parse(value)
        assert doc.format_version == 8 and doc.native_contract == revision
        assert expected is None or value == expected
        events.append(dict(step=name, native_contract=revision, active_mask=doc.active_mask,
                           sha256=digest(value), matches_reference=expected is not None))
        return path

    def open_project(path):
        file_action('getOpenFileName', lambda: click(w.open_button), path)
        assert w.project_path == path and w.format_combo.currentData() == 8
        assert w.slot_list.count() == 6 and w.project.native_contract == 2

    def save_as(path):
        file_action('getSaveFileName', w.actions['save_as'].trigger, path)
        assert w.project_path == path and path.exists() and not w.dirty

    def strength(n):
        for row in range(6):
            w.slot_list.setCurrentRow(row)
            app.processEvents()
            assert w.current_index == row
            w.strength_spin.setValue(n)
            app.processEvents()
            assert w.strength_slider.value() == w.strength_spin.value() == n

    def confirm(action):
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes) as box:
            w.actions[action].trigger()
            app.processEvents()
            box.assert_called_once()

    w = gui.StudioWindow(dialogs=True)
    w.show()
    QTest.qWait(20)
    try:
        open_project(start)
        copy = temp / '自用副本.a7crproject'
        save_as(copy)
        export('original', 2, original)
        strength(0)
        export('reset', 2, reset)
        saved = temp / '六槽归零.a7crproject'
        save_as(saved)
        open_project(saved)
        export('reset-reopened', 2, reset)
        strength(100)
        export('restore', 2, original)
        confirm('profile21')
        export('enable-21', 3)
        assert digest(start.read_bytes()) == digest(project.read_bytes()) == source_hash
    finally:
        w.dirty = False
        w.close()
    w = gui.StudioWindow(dialogs=True)
    w.show()
    QTest.qWait(20)
    try:
        assert w.project.format_version == 7
        w.format_combo.setCurrentIndex(w.format_combo.findData(8))
        app.processEvents()
        path = export('fresh-v8', 1)
        assert w.project.format_version == 7
        file_action('getOpenFileName', lambda: click(w.import_bin_button), path)
        assert w.project.native_contract == 1
        confirm('migrate_native')
        export('migrated', 2)
    finally:
        w.dirty = False
        w.close()
    return dict(schema='a7cr-sd260-source-gui/1', studio=gui.__version__, host=platform.system(),
                machine=platform.machine(), qt=PySide6.__version__, platform=app.platformName(),
                source_zip_sha256=SOURCE, project_sha256=source_hash, exports=events,
                file_dialogs_simulated=True, confirmations_simulated=True, packaged_gui=False,
                camera_io=False, passed=True)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions must be enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = replay(args.source, Path(tmp))
    with args.output.open('x', encoding='utf-8', newline='\n') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    print(result['host'], result['machine'], 'verified exports', len(result['exports']))
