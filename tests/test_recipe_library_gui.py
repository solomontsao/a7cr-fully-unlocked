"""Offscreen keyboard and six-slot catalogue acceptance for the host only."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from fractions import Fraction
import pytest
from PySide6.QtCore import QLocale, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from recipe_studio.gui import Window
from recipe_studio.library import checked
from recipe_studio.library_gui import Library
from recipe_studio.project import Project
from recipe_studio.storage import write_json


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication(['library-test'])


@pytest.mark.parametrize('locale,typed', [('de_DE','69,2'), ('zh_CN','72.4'), ('en_US','66.8')])
@pytest.mark.parametrize('key', [Qt.Key.Key_Return, Qt.Key.Key_Tab])
def test_typing_decimal_keeps_fraction(locale, typed, key, app, tmp_path):
    editor = Window(confirm_close=False)
    try:
        editor.show()
        app.processEvents()
        control = editor.strength_spin
        control.setLocale(QLocale(locale))
        control.setFocus()
        control.selectAll()
        QTest.keyClicks(control, typed)
        QTest.keyClick(control, key)
        app.processEvents()
        dst = tmp_path/'decimal.a7crrecipe'
        editor.project.save(dst)
        after = Project.load(dst)
        assert after.slots[0]['strength'] == float(Fraction(typed.replace(',', '.')) / 100)
        assert all(s['strength'] == 1 for s in after.slots[1:])
    finally:
        editor.close()


def test_fraction_below_spin_precision_remains_active(app):
    editor = Window(confirm_close=False)
    try:
        editor.project.set_strength_percent(0, '0.01')
        editor.refresh()
        assert '0.01%' in editor.strength_notice.text()
        assert editor.project.effective(0)[0] is not None
        editor.change_strength(0)
        assert '实际强度' not in editor.strength_notice.text()
        assert editor.project.effective(0)[0] is None
    finally:
        editor.close()


def test_editor_opens_same_library_without_changing_project(app):
    editor = Window(confirm_close=False)
    try:
        before = editor.project.to_bin()
        editor.library_button.click()
        app.processEvents()
        first = editor.library
        assert first.isVisible()
        first.close()
        editor.library_button.click()
        assert editor.library is first and editor.project.to_bin() == before
    finally:
        editor.close()


def test_catalog_preview_rechecks_all_pinned_sources(app, tmp_path):
    window = Library()
    try:
        a, b, out = [tmp_path/f'{n}.a7crrecipe' for n in ('初始', '来源', '组合')]
        Project.new().save(a)
        p = Project.new()
        p.rename(1, 'Evening', 'EVE')
        p.save(b)
        assert window.add_source(a) and window.add_source(b)
        window.rows[4][0].setCurrentIndex(7)
        app.processEvents()
        assert not window.rows[4][1].pixmap().isNull()
        assert window.save_to(out)
        assert Project.load(out).slots[4]['name'] == 'Evening'
        assert not window.save_to(out)
        p.rename(1, 'Replacement', 'RP')
        p.save(b, overwrite=True)
        from recipe_studio.library import snapshot
        snap = snapshot(b)
        write_json(snap.sidecar, snap.catalog, overwrite=True)
        assert checked(b).catalog['slots'][1]['code'] == 'RP'
        assert not window.save_to(tmp_path/'stale.a7crrecipe')
        assert not (tmp_path/'stale.a7crrecipe').exists()
        window.clear_sources()
        assert not window.save_button.isEnabled()
        assert all(not row[0].toolTip() and not row[0].count() for row in window.rows)
    finally:
        window.close()
