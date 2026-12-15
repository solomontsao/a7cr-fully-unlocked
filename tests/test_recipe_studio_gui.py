import json
import os
import time

import pytest

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')

from PySide6.QtWidgets import QApplication
from recipe_studio.examples import synthetic_response_document, identity_cube
from recipe_studio.gui import Window, STYLE
from recipe_studio.project import Project
from recipe_studio.storage import canonical
from tools.sd_lut.native_bin_v9 import NativeBIN9


@pytest.fixture(scope='module')
def app():
    value=QApplication.instance() or QApplication(['recipe-studio-tests'])
    value.setStyleSheet(STYLE)
    return value


@pytest.fixture
def window(app):
    value=Window(confirm_close=False);value.show();app.processEvents()
    yield value
    if value.worker is not None:
        value.cancel_fit();value.worker.wait(5000);app.processEvents()
    value.close();app.processEvents()


def test_gui_edits_pending_name_before_switch_and_keeps_four_icons(window,app):
    before=window.project.slots[0]
    window.name_edit.setText('Full native');window.code_edit.setText('R1')
    window.slot_list.setCurrentRow(1);app.processEvents()
    edited=window.project.slots[0]
    assert edited['name']=='Full native' and edited['code']=='R1'
    assert all(edited[k]!=before[k] for k in ('icon_unsel','icon_sel','icon_compact','icon_portrait'))
    assert window.current_slot==1


def test_gui_invalid_name_prevents_switch_without_discarding_edit(window,app):
    original=window.project.to_bin()
    window.code_edit.setText('bad!');window.slot_list.setCurrentRow(1);app.processEvents()
    assert window.current_slot==0 and window.slot_list.currentRow()==0
    assert window.code_edit.text()=='bad!' and window.last_error
    assert window.project.to_bin()==original
    window.code_edit.setText('N1')


def test_gui_pending_metadata_survives_strength_and_copy(window,app):
    window.name_edit.setText('Preserved label');window.code_edit.setText('P1')
    window.strength_spin.setValue(50);app.processEvents()
    assert window.project.slots[0]['name']=='Preserved label'
    assert window.project.slots[0]['strength']==.5
    window.name_edit.setText('Copied complete');window.code_edit.setText('C1')
    window.destination.setCurrentIndex(2);window.copy_button.click();app.processEvents()
    assert window.project.slots[2]['name']=='Copied complete' and window.project.slots[2]['strength']==.5


def test_gui_zero_save_reopen_restore_and_invalid_import(tmp_path,window,app):
    original=window.project.to_bin()
    window.strength_spin.setValue(0);app.processEvents()
    assert window.project.effective(0)==(None,bytes(1215))
    assert window.save_project(tmp_path/'zero.a7crrecipe')
    assert window.open_project(tmp_path/'zero.a7crrecipe')
    window.strength_spin.setValue(100);app.processEvents()
    assert window.project.to_bin()==original
    (tmp_path/'bad.json').write_text('{"schema":"old"}')
    assert not window.import_slot(tmp_path/'bad.json')
    assert window.project.to_bin()==original


def test_gui_real_experimental_fit_runs_async_and_exports_complete_new_bin(tmp_path,window,app):
    (tmp_path/'model.json').write_bytes(canonical(synthetic_response_document()))
    (tmp_path/'identity.cube').write_bytes(identity_cube())
    window.source_edit.setText(str(tmp_path/'identity.cube'))
    window.model_edit.setText(str(tmp_path/'model.json'))
    window.fit_button.click();app.processEvents()
    assert window.worker is not None
    assert not window.slot_list.isEnabled()
    deadline=time.monotonic()+30
    while window.worker is not None and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert window.worker is None
    report=window.project.slots[0]['fit_report']
    assert report['export_class']=='experimental-recipe'
    assert not report['actual_camera_accuracy_verified']
    assert set(report['metrics_by_split'])=={'train','selection','holdout'}
    assert window.export_bin(tmp_path/'A7CR6.BIN')
    assert NativeBIN9.load(tmp_path/'A7CR6.BIN').active_mask==63
    assert '未验证' in window.scope_label.text()


def test_gui_missing_experimental_model_preserves_project(window,app):
    before=window.project.to_bin();window.fit_button.click();app.processEvents()
    assert window.worker is None and window.last_error
    assert window.project.to_bin()==before
def test_self_test_preserves_existing_output_before_qt_start(tmp_path, monkeypatch):
    from recipe_studio import gui
    folder = tmp_path / 'existing'
    folder.mkdir()
    user_file = folder / 'user-project.a7crrecipe'
    user_file.write_bytes(b'preserve exact user bytes')
    def unexpected(*args, **kwargs):
        raise AssertionError('Existing output must be rejected before constructing the editor')
    monkeypatch.setattr(gui, 'Window', unexpected)
    assert gui.self_test(folder) == 2
    assert list(folder.iterdir()) == [user_file]
    assert user_file.read_bytes() == b'preserve exact user bytes'
