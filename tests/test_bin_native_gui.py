"""Actual Qt events for native import, full-strength changes and honest preview."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from bin_studio.gui import StudioWindow
from bin_studio.project import Project
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.native_bin import NativeBIN


@pytest.fixture(scope='session')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    widget = StudioWindow(project=Project.new_neutral(), dialogs=False)
    widget.show(); QTest.qWait(20)
    yield widget
    widget.dirty = False; widget.close(); QApplication.processEvents()


def import_recipe(window, tmp_path, monkeypatch):
    value = neutral_recipe(); value['matrix'][1][8][2] += 3
    value['cc1'][0][0] += 2
    path = tmp_path/'native.json'; path.write_text(json.dumps(value))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(path), ''))
    QTest.mouseClick(window.native_import_button, Qt.MouseButton.LeftButton)
    assert window.project.slots[0]['native_recipe'] == value
    return value


def test_last_authored_slot_does_not_silently_change_contract(window, tmp_path, monkeypatch):
    import_recipe(window, tmp_path, monkeypatch)
    window.project.set_strength(0, 0)
    previous = tmp_path/'original.a7crproject'
    window.project.save(previous)
    window.project_path = previous
    original = previous.read_bytes()
    newer = tmp_path/'recipe3.json'
    newer.write_text(json.dumps(neutral_recipe(contract=3)))
    before = window.project.slots
    assert not window.import_native_recipe(newer)
    assert window.project.native_contract == 1 and window.project.slots == before
    assert window.project_path == previous
    assert window.clear_native_recipe()
    assert window.import_native_recipe(newer)
    assert window.project_path is None and window.project.native_contract == 3
    assert previous.read_bytes() == original


def test_native_import_button_strength_preview_and_roundtrip(window, tmp_path, monkeypatch):
    value = import_recipe(window, tmp_path, monkeypatch)
    assert window.format_combo.currentData() == 8
    assert '整套参数' in window.strength_label.text()
    assert '原生配方预览待标定' in window.photo_labels[1].text()
    assert window.photo_labels[1].pixmap().isNull()
    window.strength_spin.setValue(0); QApplication.processEvents()
    assert window.project.slots[0]['native_recipe'] is None
    window.strength_spin.setValue(100); QApplication.processEvents()
    assert window.project.slots[0]['native_recipe'] == value
    path = tmp_path/'native.a7crproject'; output = tmp_path/'A7CR6.BIN'
    assert window.save_project(path) and window.open_project(path) and window.export_bin(output)
    assert NativeBIN.parse(output.read_bytes()).native_recipes[0] == value


def test_gui_legacy_export_rejects_native_without_creating_file(window, tmp_path, monkeypatch):
    import_recipe(window, tmp_path, monkeypatch)
    window.format_combo.setCurrentIndex(window.format_combo.findData(7))
    path = tmp_path/'legacy.BIN'
    assert not window.export_bin(path) and not path.exists()
    assert '不支持原生配方' in window.last_error


def test_gui_failed_native_import_preserves_all_slot_fields(window, tmp_path, monkeypatch):
    import_recipe(window, tmp_path, monkeypatch)
    before = window.project.slots
    path = tmp_path/'bad.json'; path.write_text('{"schema":"not-native"}')
    assert not window.import_native_recipe(path)
    assert window.project.slots == before


def test_gui_copy_swap_clear_native_actions(window, tmp_path, monkeypatch):
    value = import_recipe(window, tmp_path, monkeypatch)
    window.destination_combo.setCurrentIndex(4)
    QTest.mouseClick(window.copy_slot_button, Qt.MouseButton.LeftButton)
    assert window.project.slots[4]['native_recipe'] == value
    window.destination_combo.setCurrentIndex(5)
    QTest.mouseClick(window.swap_slot_button, Qt.MouseButton.LeftButton)
    assert window.project.slots[0]['native_recipe'] is None
    assert window.project.slots[5]['native_recipe'] == value
    window.slot_list.setCurrentRow(5); QApplication.processEvents()
    QTest.mouseClick(window.native_clear_button, Qt.MouseButton.LeftButton)
    assert window.project.slots[5]['base_native_recipe'] is None
    assert not window.native_export_button.isEnabled()


def test_gui_explicit_contract_migration_preserves_reset_metadata(window, tmp_path, monkeypatch):
    import_recipe(window, tmp_path, monkeypatch)
    window.strength_spin.setValue(0); QApplication.processEvents()
    before = window.project.to_bin()
    assert not window.migrate_native_contract_dialog()  # Dialogs disabled cannot imply consent.
    assert window.project.to_bin() == before
    assert window.apply_native_contract_migration()
    assert window.project.native_contract == 2
    assert 'revision 2' in window.native_status_label.text()
    path = tmp_path/'absolute.a7crproject'; output = tmp_path/'absolute.BIN'
    assert window.save_project(path) and window.open_project(path) and window.export_bin(output)
    assert NativeBIN.parse(output.read_bytes()).native_contract == 2
    assert NativeBIN.parse(output.read_bytes()).active_mask == 0
    window.strength_spin.setValue(100); QApplication.processEvents()
    assert window.project.slots[0]['native_recipe']['schema'] == 'a7cr-native-recipe/2'


def test_profile21_switch_does_not_silently_overwrite_old_path(window, tmp_path):
    from tools.native_recipe.schema import neutral_recipe
    from tools.sd_lut.native_bin import enable_profile21
    window.project.apply_native_recipe(0, neutral_recipe(contract=2))
    before = window.project.to_bin()
    path = tmp_path/'prior.a7crproject'
    assert window.save_project(path)
    old = path.read_bytes()
    assert not window.enable_profile21_dialog()
    assert window.project.to_bin() == before
    assert window.apply_native_contract_migration(profile21=True)
    assert window.project_path is None and window.dirty
    assert window.project.to_bin() == enable_profile21(before)[0]
    assert path.read_bytes() == old
    assert 'revision 3' in window.native_status_label.text()
