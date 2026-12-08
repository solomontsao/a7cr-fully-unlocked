"""Conversion-agent cross review of real Qt -> project -> BIN pixel data.

These exercise the conversion backend itself, not a replacement/mock renderer.
"""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import time
import numpy as np
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from bin_studio.conversion import convert_file,preview_table
from bin_studio.gui import StudioWindow,_write_test_dcp
from bin_studio.project import Project,scale_table
from tools.sd_lut.a7cr6 import A7CR6


@pytest.fixture
def reviewed_window():
    app=QApplication.instance() or QApplication([])
    window=StudioWindow(project=Project.new_neutral(),dialogs=False)
    yield window
    if window.worker is not None:
        window.cancel_conversion();await_conversion(window)
    window.name_edit.setText(window.project.slots[window.current_index]['name'])
    window.code_edit.setText(window.project.slots[window.current_index]['code'])
    window.dirty=False;window.close();app.processEvents()


def await_conversion(window):
    end=time.monotonic()+30
    while window.worker is not None and time.monotonic()<end:
        QApplication.processEvents();time.sleep(.005)
    assert window.worker is None


def image_array(image):
    image=image.convertToFormat(QImage.Format.Format_RGB888)
    return np.frombuffer(image.constBits(),dtype=np.uint8).reshape(image.height(),image.bytesPerLine())[:,:image.width()*3].reshape(image.height(),image.width(),3).copy()


def test_real_cube_spaces_strength_preview_export_and_source_removal(reviewed_window,tmp_path):
    window=reviewed_window
    assert window.input_combo.currentData()==window.output_combo.currentData()=='srgb'
    # Linear RGB -> encoded sRGB means even this simple 1D map is not identity.
    source=tmp_path/'Own contrast.cube'
    source.write_text('LUT_1D_SIZE 3\n.02 .02 .02\n.48 .52 .46\n.98 1 .96\n')
    original_other_slots=window.project.slots[1:]
    window.select_profile(source)
    window.input_combo.setCurrentIndex(window.input_combo.findData('linear-srgb'))
    window.output_combo.setCurrentIndex(window.output_combo.findData('srgb'))
    window.strength_spin.setValue(37)
    assert window.start_selected_conversion();await_conversion(window)
    assert window.last_conversion_success,window.last_error
    expected=convert_file(source,input_space='linear-srgb',output_space='srgb')
    slot=window.project.slots[0]
    assert slot['base_table']==expected.table
    assert slot['table']==scale_table(expected.table,.37)
    assert slot['report']['input_space']=='linear-srgb' and slot['report']['output_space']=='srgb'
    assert slot['report']['strength']==1.0 and slot['strength']==.37
    assert window.project.slots[1:]==original_other_slots
    displayed=image_array(window._preview_images[1])
    expected_pixels=np.rint(preview_table(window._preview_rgb,slot['table'])*255).astype(np.uint8)
    np.testing.assert_array_equal(displayed,expected_pixels)
    output=tmp_path/'A7CR6.BIN';assert window.export_bin(output)
    assert A7CR6.load(output).tables[0][0]==slot['table']
    project_path=tmp_path/'Saved.a7crproject';assert window.save_project(project_path)
    source.unlink()
    reopened=Project.load(project_path);reopened.set_strength(0,.71)
    assert reopened.slots[0]['table']==scale_table(expected.table,.71)
    assert reopened.slots[0]['report']['strength']==1.0
    reopened.export_bin(tmp_path/'After source moved.BIN')
    assert A7CR6.load(tmp_path/'After source moved.BIN').tables[0][0]==reopened.slots[0]['table']


def test_dcp_always_uses_appearance_reference_despite_old_cube_choices(reviewed_window,tmp_path):
    window=reviewed_window
    window.input_combo.setCurrentIndex(window.input_combo.findData('slog3-sgamut3'))
    window.output_combo.setCurrentIndex(window.output_combo.findData('rec709'))
    source=tmp_path/'Own tone.dcp';_write_test_dcp(source)
    window.select_profile(source)
    assert not window.input_combo.isEnabled() and not window.output_combo.isEnabled()
    assert window.start_selected_conversion();await_conversion(window)
    assert window.last_conversion_success,window.last_error
    slot=window.project.slots[0]
    assert slot['report']['input_space']==slot['report']['output_space']=='srgb'
    assert slot['report']['source']['full_adobe_renderer'] is False
    assert slot['base_table']==convert_file(source).table and any(slot['base_table'])
    assert window.input_combo.isEnabled() is False
