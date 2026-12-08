"""Real Qt events, project boundaries and asynchronous failure preservation."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')

import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from bin_studio.gui import StudioWindow,ICON_KEYS,_write_test_cube,_write_test_dcp
from bin_studio.icons import generate_icons
from bin_studio.project import Project
from tools.sd_lut.a7cr6 import A7CR6,table_decode

@pytest.fixture(scope='session')
def qtapp():
    return QApplication.instance() or QApplication([])

@pytest.fixture
def window(qtapp):
    w=StudioWindow(project=Project.new_neutral(),dialogs=False)
    w.show();QTest.qWait(20)
    yield w
    if w.worker is not None:
        w.cancel_conversion()
        wait_worker(w)
    w.name_edit.setText(w.project.slots[w.current_index]['name'])
    w.code_edit.setText(w.project.slots[w.current_index]['code'])
    w.dirty=False;w.close();QApplication.processEvents()


def wait_worker(window,timeout=30):
    end=time.monotonic()+timeout
    while window.worker is not None and time.monotonic()<end:
        QApplication.processEvents();time.sleep(.005)
    assert window.worker is None,'worker failed to stop within test bound'


def test_six_slots_and_four_views_render(window):
    assert window.slot_list.count()==6
    assert all(not p.pixmap().isNull() for p in window.icon_labels)
    assert all(not p.pixmap().isNull() for p in window.photo_labels)
    assert window.format_combo.currentData()==7
    assert not window.convert_button.isEnabled()


def test_edit_labels_via_button_and_export(window,tmp_path):
    old=[window.project.slots[0][k] for k in ICON_KEYS]
    window.name_edit.setText('My Portrait');window.code_edit.setText('PT')
    QTest.mouseClick(window.apply_names_button,Qt.MouseButton.LeftButton)
    assert window.dirty
    current=window.project.slots[0]
    assert current['name']=='My Portrait' and current['code']=='PT'
    assert all(current[k]!=value for k,value in zip(ICON_KEYS,old))
    path=tmp_path/'A7CR6.BIN'
    assert window.export_bin(path)
    parsed=A7CR6.load(path)
    assert parsed.short_codes[0]=='PT' and parsed.long_names[0]=='My Portrait'
    assert len(parsed.icons)==24
    assert all(parsed.icon_for(1,view)['code']=='PT' for view in ('normal','selected','compact','portrait'))


def test_invalid_label_does_not_mutate_slot_or_switch(window):
    before=window.project.to_bin()
    window.code_edit.setText('!!')
    QTest.mouseClick(window.apply_names_button,Qt.MouseButton.LeftButton)
    assert window.last_error and window.project.to_bin()==before
    window.slot_list.setCurrentRow(2);QApplication.processEvents()
    assert window.current_index==0 and window.slot_list.currentRow()==0
    assert window.project.to_bin()==before


def test_explicit_label_update_regenerates_unchanged_imported_icons(window,tmp_path):
    slots=Project.new_neutral().slots
    for key in ICON_KEYS:slots[0][key]=bytes(len(slots[0][key]))
    slots[0]['icon_origin']='imported'
    original=tmp_path/'imported.BIN';original.write_bytes(Project(slots).to_bin())
    assert window.import_bin(original)
    before=window.project.slots;revision=window.project.revision
    saved=tmp_path/'saved.a7crproject';exported=tmp_path/'copy.BIN'
    assert window.save_project(saved) and window.export_bin(exported)
    assert window.project.slots==before and window.project.revision==revision
    assert exported.read_bytes()==original.read_bytes()
    QTest.mouseClick(window.apply_names_button,Qt.MouseButton.LeftButton)
    current=window.project.slots[0]
    assert current['name']==before[0]['name'] and current['code']==before[0]['code']
    assert current['icon_origin']=='generated'
    assert {key:current[key] for key in ICON_KEYS}==generate_icons(current['code'],1)
    assert all(current[key]!=before[0][key] for key in ICON_KEYS)
    assert window.project.slots[1:]==before[1:]
    assert window.project.revision==revision+1 and window.dirty


def test_slider_changes_are_not_cumulative(window):
    table=bytes([32])*1215
    result=SimpleNamespace(table=table,report={'metrics':{'rgb_mae_8bit':2.0}},source={'kind':'test'})
    window.project.apply_conversion(0,result);window._refresh_current()
    window.strength_spin.setValue(50);QApplication.processEvents()
    assert set(window.project.slots[0]['table'])=={16}
    window.strength_spin.setValue(0);QApplication.processEvents()
    assert window.project.slots[0]['table']==bytes(1215)
    window.strength_spin.setValue(100);QApplication.processEvents()
    assert window.project.slots[0]['table']==table
    assert '100%' in window.quality_label.text()


def test_profile_selection_does_not_change_current_table(window,tmp_path):
    before=window.project.to_bin()
    assert window.select_profile(tmp_path/'look.dcp')
    assert not window.input_combo.isEnabled() and not window.output_combo.isEnabled()
    assert not window.space_widget.isVisible()
    assert window.convert_button.isEnabled()
    assert window.project.to_bin()==before
    assert window.select_profile(tmp_path/'look.cube')
    assert window.input_combo.isEnabled() and window.output_combo.isEnabled()
    assert window.space_widget.isVisible()
    assert not window.select_profile(tmp_path/'look.exe')
    assert window.project.to_bin()==before


def test_malformed_cube_worker_preserves_original(window,tmp_path):
    broken=tmp_path/'bad.cube';broken.write_text('LUT_3D_SIZE 2\n0 0 0\n')
    before=window.project.to_bin()
    window.select_profile(broken)
    QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton)
    assert not window.slot_list.isEnabled() and window.cancel_button.isEnabled()
    wait_worker(window)
    assert not window.last_conversion_success and window.last_error
    assert window.project.to_bin()==before and window.slot_list.isEnabled()


def test_cancelled_result_never_applies_even_if_backend_returns(window,tmp_path,monkeypatch):
    started=threading.Event();release=threading.Event()
    def converter(path,**kwargs):
        started.set()
        release.wait(5)
        return SimpleNamespace(table=bytes([1])*1215,report={},source={'kind':'instrumented'})
    monkeypatch.setattr('bin_studio.conversion.convert_file',converter)
    before=window.project.to_bin();window.select_profile(tmp_path/'unused.cube')
    window.name_edit.setText('Cancelled pending label');window.code_edit.setText('CAN')
    QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton)
    end=time.monotonic()+3
    while not started.is_set() and time.monotonic()<end:
        QApplication.processEvents();time.sleep(.005)
    assert started.is_set()
    QTest.mouseClick(window.cancel_button,Qt.MouseButton.LeftButton);release.set();wait_worker(window)
    assert window.last_conversion_cancelled and not window.last_conversion_success
    assert window.project.to_bin()==before


def test_save_reopen_and_invalid_open_preserve_project(window,tmp_path):
    window.name_edit.setText('Saved Look');window.code_edit.setText('SL')
    QTest.mouseClick(window.apply_names_button,Qt.MouseButton.LeftButton)
    target=tmp_path/'look.a7crproject'
    assert window.save_project(target) and not window.dirty
    assert window.open_project(target)
    before=window.project.to_bin()
    bad=tmp_path/'bad.a7crproject';bad.write_text('{}')
    assert not window.open_project(bad)
    assert window.project.to_bin()==before and window.project_path==target
    assert window.project.slots[0]['name']=='Saved Look'


def test_existing_output_requires_explicit_overwrite(window,tmp_path):
    path=tmp_path/'A7CR6.BIN';path.write_bytes(b'keep existing user file')
    assert not window.export_bin(path)
    assert path.read_bytes()==b'keep existing user file'
    assert window.export_bin(path,overwrite=True)
    assert len(A7CR6.load(path).tables)==6


def test_v6_export_is_explicit_and_still_has_six_slots(window,tmp_path):
    window.format_combo.setCurrentIndex(window.format_combo.findData(6))
    path=tmp_path/'legacy.BIN';assert window.export_bin(path)
    parsed=A7CR6.load(path)
    assert parsed.format_version==6 and len(parsed.tables)==6 and len(parsed.icons)==12
    assert path.stat().st_size==83802


def test_photo_input_and_failed_preview_are_not_faked(window,tmp_path,monkeypatch):
    photo=QImage(60,40,QImage.Format.Format_RGB32);photo.fill(QColor(20,80,130))
    path=tmp_path/'photo.png';assert photo.save(str(path))
    assert window.load_photo(path)
    assert window._preview_rgb.shape==(40,60,3)
    np.testing.assert_allclose(window._preview_rgb[0,0],[20/255,80/255,130/255],atol=1e-6)
    def failed(*args):raise ValueError('injected model error')
    monkeypatch.setattr('bin_studio.conversion.preview_table',failed)
    window._render_preview()
    assert window.photo_labels[1].text()=='模型预览不可用'
    assert 'injected model error' in window.last_error


def test_self_authored_sources_are_valid_for_conversion_module(tmp_path):
    from bin_studio.conversion import load_profile
    cube=tmp_path/'demo.cube';dcp=tmp_path/'demo.dcp'
    _write_test_cube(cube);_write_test_dcp(dcp)
    assert load_profile(cube).kind=='cube'
    profile=load_profile(dcp)
    assert profile.kind=='dcp' and profile.metadata['bytes']==50


@pytest.mark.parametrize('output_kind',['directory','file'])
@pytest.mark.parametrize('console_encoding',['utf-8','cp1252'])
def test_cli_existing_self_test_output_exits_before_qt_and_preserves_files(tmp_path,output_kind,console_encoding):
    output=tmp_path/'中文 existing output'
    if output_kind=='directory':
        output.mkdir();marker=output/'keep.txt'
    else:marker=output
    marker.write_bytes(b'previous evidence must survive')
    before={p.relative_to(tmp_path).as_posix():p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    environment=dict(os.environ,QT_QPA_PLATFORM='intentionally-missing-self-test-platform',
                     PYTHONUTF8='1' if console_encoding=='utf-8' else '0',
                     PYTHONIOENCODING=console_encoding+':strict')
    result=subprocess.run([sys.executable,'-m','bin_studio','--self-test','--output',str(output)],
                          cwd=Path(__file__).resolve().parents[1],env=environment,
                          capture_output=True,timeout=20)
    assert result.returncode==2,result.stderr.decode('ascii',errors='replace')
    assert 'new, nonexistent directory' in result.stderr.decode('ascii')
    assert b'error:' in result.stderr and b'Traceback' not in result.stderr
    assert {p.relative_to(tmp_path).as_posix():p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}==before


def test_self_test_api_retains_value_error_for_existing_output(tmp_path):
    from bin_studio.gui import run_self_test
    with pytest.raises(ValueError,match='尚未存在'):
        run_self_test(tmp_path)
    assert not list(tmp_path.iterdir())


def test_self_test_cp1252_stdout_supports_chinese_output_directory(tmp_path):
    output=tmp_path/'中文 self-test output'
    environment=dict(os.environ,QT_QPA_PLATFORM='offscreen',
                     PYTHONIOENCODING='cp1252:strict',PYTHONUTF8='0')
    result=subprocess.run([sys.executable,'-m','bin_studio','--self-test','--output',str(output)],
                          cwd=Path(__file__).resolve().parents[1],env=environment,
                          capture_output=True,timeout=60)
    assert result.returncode==0,result.stderr.decode('ascii',errors='replace')
    reported=json.loads(result.stdout.decode('ascii'))
    saved=json.loads((output/'result.json').read_text(encoding='utf-8'))
    assert reported==saved and reported['ok'] is True
    assert all(reported['checks'].values())
    assert Path(reported['export_path'])==(output/'A7CR6.BIN').resolve()
    assert Path(reported['project_path'])==(output/'project.a7crproject').resolve()
    assert '中文' in (output/'result.json').read_text(encoding='utf-8')


def test_failed_conversion_keeps_unapplied_labels_and_all_slot_bytes(window,tmp_path):
    before=window.project.to_bin();revision=window.project.revision
    window.name_edit.setText('Pending label');window.code_edit.setText('PND')
    bad=tmp_path/'bad.cube';bad.write_text('LUT_3D_SIZE 2\n0 0 0\n')
    window.select_profile(bad);QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton);wait_worker(window)
    assert window.last_error and not window.last_conversion_success
    assert window.project.to_bin()==before and window.project.revision==revision
    assert window.name_edit.text()=='Pending label' and window.code_edit.text()=='PND'


def test_successful_conversion_commits_pending_labels_and_table_once(window,tmp_path,monkeypatch):
    result=SimpleNamespace(table=bytes([7])*1215,report={},source={'kind':'instrumented'})
    monkeypatch.setattr('bin_studio.conversion.convert_file',lambda *a,**k:result)
    revision=window.project.revision
    window.name_edit.setText('Committed together');window.code_edit.setText('NEW')
    window.select_profile(tmp_path/'source.cube');QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton);wait_worker(window)
    assert window.last_conversion_success and window.project.revision==revision+1
    slot=window.project.slots[0]
    assert slot['name']=='Committed together' and slot['code']=='NEW' and slot['table']==bytes([7])*1215
    parsed=A7CR6.parse(window.project.to_bin())
    assert all(parsed.icon_for(1,view)['code']=='NEW' for view in ('normal','selected','compact','portrait'))


@pytest.mark.parametrize('report',[
    {'metrics':'not-an-object','quality':5,'warnings':True},
    {'metrics':['value'],'quality':{'saturated_fraction':False},'warnings':{'x':'value'}},
    {'metrics':{'rgb_mae_8bit':10**1000},'quality':{'saturated_fraction':'x'},'warnings':[{},None,3]},
])
def test_generic_json_report_cannot_crash_editor(window,report):
    window.project.apply_conversion(0,SimpleNamespace(table=bytes(1215),report=report,source={'filename':'<b>literal.cube</b>'}))
    window._refresh_current()
    assert window.source_label.textFormat()==Qt.TextFormat.PlainText
    assert '<b>literal.cube</b>' in window.source_label.text()
    assert window.detail_button.isEnabled()
    assert not window.photo_labels[1].pixmap().isNull()
