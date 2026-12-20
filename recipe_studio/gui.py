"""Native desktop editor for complete 2.70 recipes and explicit research fits."""
from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path
import sys
import threading
import time

from PySide6.QtCore import Qt, QThread, Signal, QSignalBlocker, qVersion
from PySide6.QtGui import QAction, QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSlider, QSplitter, QVBoxLayout, QWidget)

from bin_studio.icons import generate_icons, rgba_bytes
from tools.native_recipe.schema import neutral_recipe
from tools.sd_lut.native_bin_v9 import NativeBIN9

from . import __version__
from .project import Project
from .storage import read_json, sha, write_json

STYLE = '''
QMainWindow { background:#f2f5f9; }
QWidget { background:#f2f5f9; color:#1c2b3c; font-size:13px; }
QLabel#brand { font-size:24px; font-weight:650; }
QLabel#scope { background:#fff4dc; padding:10px; border-radius:7px; color:#785b20; }
QLabel#status { background:#e4eee8; padding:8px; border-radius:6px; }
QLineEdit,QComboBox,QDoubleSpinBox,QPlainTextEdit { background:white; border:1px solid #cad5e2; border-radius:5px; padding:6px; }
QPushButton { background:white; border:1px solid #bbcbdc; border-radius:6px; padding:8px 12px; }
QPushButton:hover { background:#e6eef8; }
QPushButton#primary { background:#255ea7; color:white; border-color:#255ea7; }
QPushButton:disabled { color:#8d9aad; background:#e9edf2; }
QListWidget { background:white; border:1px solid #dbe2ea; border-radius:7px; }
QListWidget::item { padding:15px; }
QListWidget::item:selected { background:#e2ecfa; color:#16477d; }
QLabel#icon { background:#e0e6ec; padding:6px; border-radius:4px; }
QProgressBar { border:1px solid #bccbda; border-radius:4px; text-align:center; }
QProgressBar::chunk { background:#3877be; }
'''
ICON_KEYS = ('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')


def build_info():
    path = Path(__file__).with_name('build-info.json')
    if path.is_file():
        data, unused = read_json(path, 64*1024)
        return data
    return {'app_version': __version__, 'source_commit': None, 'source_dirty': True,
            'platform': 'source', 'camera_io': False, 'target_firmware': '2.70',
            'bin_version': 9, 'native_contract': 4}


class FitWorker(QThread):
    progress = Signal(float, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, source, model, recipe, residual, input_space, output_space):
        super().__init__()
        self.arguments = source, model, recipe, residual, input_space, output_space
        self.cancelled = threading.Event()

    def run(self):
        try:
            from .model import fit_experimental
            source, model, recipe, residual, input_space, output_space = self.arguments
            result = fit_experimental(source, model, recipe, residual, input_space=input_space,
                output_space=output_space, cancelled=self.cancelled.is_set,
                progress=lambda fraction, message: self.progress.emit(fraction, message))
            self.succeeded.emit(result)
        except Exception as error:
            self.failed.emit(str(error))


class Window(QMainWindow):
    def __init__(self, *, confirm_close=True):
        super().__init__()
        self.project = Project.new()
        self.current_slot = 0
        self.worker = None
        self.last_error = None
        self.confirm_close = confirm_close
        self._busy_controls = []
        self.setWindowTitle('Recipe Studio 2.0 · A7CR 2.70')
        self.resize(1080, 830)
        self.setMinimumSize(900, 720)
        root = QWidget(); outer = QVBoxLayout(root); outer.setContentsMargins(22, 18, 22, 18)
        brand = QLabel('BIN Studio 2.0  ·  A7CR 2.70'); brand.setObjectName('brand'); outer.addWidget(brand)
        outer.addWidget(QLabel('离线工程  ·  2.70 已停推，禁止安装或操作原卡  ·  v9  ·  '+__version__))
        bar = QHBoxLayout()
        self.new_button = self._button('新建', self.new_project)
        self.open_button = self._button('打开工程', self.open_dialog)
        self.save_button = self._button('工程另存为', self.save_dialog)
        self.library_button = self._button('六槽滤镜库', self.open_library)
        self.import_bin_button = self._button('导入新版 BIN', self.import_bin_dialog)
        self.export_button = self._button('导出六槽 BIN', self.export_dialog, primary=True)
        for button in (self.new_button, self.open_button, self.save_button, self.library_button,
                       self.import_bin_button, self.export_button):
            bar.addWidget(button)
        outer.addLayout(bar)
        split = QSplitter(); self.slot_list = QListWidget(); self.slot_list.setMinimumWidth(180)
        self.slot_list.currentRowChanged.connect(self.select_slot); split.addWidget(self.slot_list)
        pane = QWidget(); content = QVBoxLayout(pane); content.setContentsMargins(16, 4, 4, 4)
        fields = QFormLayout(); self.name_edit = QLineEdit(); self.code_edit = QLineEdit()
        self.name_edit.setMaxLength(31); self.code_edit.setMaxLength(4)
        fields.addRow('名称（英数／ASCII）', self.name_edit); fields.addRow('短码（2–4 位大写英数）', self.code_edit)
        content.addLayout(fields)
        self.rename_button = self._button('应用名称与全部标签', self.apply_names)
        content.addWidget(self.rename_button)
        views = QHBoxLayout(); self.icon_labels = []
        for label in ('普通', '选中', '紧凑', '纵向'):
            column = QVBoxLayout(); image = QLabel(); image.setObjectName('icon'); image.setMinimumSize(130, 65)
            image.setAlignment(Qt.AlignmentFlag.AlignCenter); column.addWidget(image)
            caption = QLabel(label); caption.setAlignment(Qt.AlignmentFlag.AlignCenter); column.addWidget(caption)
            views.addLayout(column); self.icon_labels.append(image)
        content.addLayout(views)
        self.recipe_label = QLabel(); self.recipe_label.setWordWrap(True); content.addWidget(self.recipe_label)
        strength = QHBoxLayout(); strength.addWidget(QLabel('整套参数强度'))
        self.strength_slider = QSlider(Qt.Orientation.Horizontal); self.strength_slider.setRange(0, 100)
        self.strength_spin = QDoubleSpinBox(); self.strength_spin.setRange(0, 100); self.strength_spin.setDecimals(1)
        # A whole-slot refresh after the first digit would erase the decimal separator.
        self.strength_spin.setKeyboardTracking(False)
        self.strength_spin.setSuffix('%')
        self.strength_slider.valueChanged.connect(lambda value: self.change_strength(float(value)))
        self.strength_spin.valueChanged.connect(self.change_strength)
        strength.addWidget(self.strength_slider, 1); strength.addWidget(self.strength_spin); content.addLayout(strength)
        self.strength_notice = QLabel()
        self.strength_notice.setWordWrap(True)
        content.addWidget(self.strength_notice)
        slot_actions = QHBoxLayout()
        self.import_slot_button = self._button('导入完整槽位／配方', self.import_slot_dialog)
        self.export_slot_button = self._button('导出完整槽位', self.export_slot_dialog)
        self.reset_button = self._button('整套归零', lambda: self.change_strength(0.0))
        for button in (self.import_slot_button, self.export_slot_button, self.reset_button):slot_actions.addWidget(button)
        content.addLayout(slot_actions)
        copy_bar = QHBoxLayout(); copy_bar.addWidget(QLabel('目标槽位'))
        self.destination = QComboBox()
        for i in range(6):self.destination.addItem(str(i+1), i)
        self.copy_button = self._button('复制', lambda: self._move(False))
        self.swap_button = self._button('交换', lambda: self._move(True))
        copy_bar.addWidget(self.destination);copy_bar.addWidget(self.copy_button);copy_bar.addWidget(self.swap_button);copy_bar.addStretch()
        content.addLayout(copy_bar)
        self.scope_label = QLabel('实验联合拟合：需要用户提供的响应模型。模型未验证 A7CR 实际颜色，误差仅在模型内评估。已验证模型入口尚不可用。')
        self.scope_label.setObjectName('scope');self.scope_label.setWordWrap(True);content.addWidget(self.scope_label)
        source_bar = QHBoxLayout(); self.source_edit = QLineEdit();self.source_edit.setPlaceholderText('DCP / CUBE 文件')
        source_bar.addWidget(self.source_edit,1);self.source_button=self._button('选择滤镜',self.choose_source);source_bar.addWidget(self.source_button);content.addLayout(source_bar)
        model_bar = QHBoxLayout();self.model_edit=QLineEdit();self.model_edit.setPlaceholderText('显式实验响应模型 JSON')
        model_bar.addWidget(self.model_edit,1);self.model_button=self._button('选择模型',self.choose_model);model_bar.addWidget(self.model_button);content.addLayout(model_bar)
        spaces = QHBoxLayout();self.input_space=QComboBox();self.output_space=QComboBox()
        from bin_studio.conversion.color import SPACE_CHOICES
        for key,label in SPACE_CHOICES:
            self.input_space.addItem(label,key);self.output_space.addItem(label,key)
        spaces.addWidget(QLabel('输入'));spaces.addWidget(self.input_space,1);spaces.addWidget(QLabel('输出'));spaces.addWidget(self.output_space,1);content.addLayout(spaces)
        fit_bar = QHBoxLayout();self.fit_button=self._button('实验联合拟合',self.start_fit,primary=True)
        self.cancel_button=QPushButton('取消拟合');self.cancel_button.clicked.connect(self.cancel_fit);self.cancel_button.setEnabled(False)
        fit_bar.addWidget(self.fit_button);fit_bar.addWidget(self.cancel_button);self.progress=QProgressBar();self.progress.setRange(0,100);fit_bar.addWidget(self.progress,1);content.addLayout(fit_bar)
        self.report_view=QPlainTextEdit();self.report_view.setReadOnly(True);self.report_view.setMinimumHeight(120);content.addWidget(self.report_view)
        content.addStretch()
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(pane);split.addWidget(scroll);split.setStretchFactor(1,1)
        outer.addWidget(split,1);self.status=QLabel();self.status.setObjectName('status');self.status.setWordWrap(True);outer.addWidget(self.status)
        self.setCentralWidget(root)
        self._busy_controls += [self.slot_list,self.name_edit,self.code_edit,self.strength_slider,self.strength_spin,
                                self.destination,self.source_edit,self.model_edit,self.input_space,self.output_space]
        help_action=QAction('查看模型范围',self);help_action.triggered.connect(lambda:QMessageBox.information(self,'模型范围',self.scope_label.text()))
        self.menuBar().addMenu('帮助').addAction(help_action)
        self.refresh();self.message('已新建六槽完整参考配方。旧 BIN／旧工程不属于此产品的输入格式。')

    def _button(self,text,callback,primary=False):
        button=QPushButton(text);button.clicked.connect(callback)
        if primary:button.setObjectName('primary')
        self._busy_controls.append(button);return button

    def message(self,text,error=False):
        self.last_error=text if error else None
        self.status.setText(str(text));self.status.setStyleSheet('color:#9d2433;' if error else '')

    def _discard(self):
        if self.worker is not None:
            self.message('请先取消或完成拟合。',True);return False
        if not self.apply_names():return False
        if not self.confirm_close or not self.project.is_dirty:return True
        choice=QMessageBox.question(self,'保留工程','当前工程尚未保存。放弃未保存的修改？',QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)
        return choice==QMessageBox.StandardButton.Discard

    def new_project(self):
        if not self._discard():return False
        self.project=Project.new();self.current_slot=0;self.refresh();self.message('已新建六槽完整配方。');return True

    def refresh(self):
        blocker=QSignalBlocker(self.slot_list);self.slot_list.clear()
        for i,s in enumerate(self.project.slots):
            mode='复位' if self.project.effective(i)[0] is None else f'{s["strength"]*100:g}%'
            self.slot_list.addItem(f'{i+1}   {s["code"]}   {mode}\n{s["name"]}')
        self.slot_list.setCurrentRow(self.current_slot);del blocker
        self.select_slot(self.current_slot)

    def select_slot(self,index):
        if not 0<=index<6:return
        if index!=self.current_slot:
            previous=self.project.slots[self.current_slot]
            if previous['name']!=self.name_edit.text() or previous['code']!=self.code_edit.text():
                try:self.project.rename(self.current_slot,self.name_edit.text(),self.code_edit.text())
                except Exception as error:
                    self.message(error,True);blocked=QSignalBlocker(self.slot_list);self.slot_list.setCurrentRow(self.current_slot);del blocked;return
                self.slot_list.item(self.current_slot).setText(f'{self.current_slot+1}   {self.code_edit.text()}   {previous["strength"]*100:g}%\n{self.name_edit.text()}')
        self.current_slot=index;slot=self.project.slots[index]
        self.name_edit.setText(slot['name']);self.code_edit.setText(slot['code'])
        a=QSignalBlocker(self.strength_slider);b=QSignalBlocker(self.strength_spin)
        self.strength_slider.setValue(round(slot['strength']*100));self.strength_spin.setValue(slot['strength']*100);del a,b
        for i,key in enumerate(ICON_KEYS):
            small=i>=2;width,height=(58,30) if small else (70,35)
            pixels=rgba_bytes(slot[key],small=small)
            image=QImage(pixels,width,height,width*4,QImage.Format.Format_RGBA8888).copy()
            self.icon_labels[i].setPixmap(QPixmap.fromImage(image).scaled(width*2,height*2,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))
        effective,table=self.project.effective(index)
        exact = Decimal(str(slot['strength'])) * 100
        if exact != Decimal(str(self.strength_spin.value())):
            self.strength_notice.setText(
                f'工程实际强度 {exact.normalize()}%（生效中）。输入框仅显示一位小数，编辑才会改写强度。')
        else:
            self.strength_notice.setText('0% 同时复位 Gamma、矩阵、CC1 与残差。保存完整工程可保留已有配方基底。')
        self.recipe_label.setText(('已整套复位；工程中保留原配方基底。' if slot['base_recipe'] is not None else '此输入为复位，未包含可恢复的作者配方。') if effective is None else
            '完整配方：14 条 Gamma · 3 × 16 × 6 矩阵系数 · 3 × 8 CC1 · 1,215 字节残差')
        report=slot['fit_report']
        if report:self.report_view.setPlainText(json.dumps(report,ensure_ascii=False,indent=2))
        else:self.report_view.setPlainText('当前为原生配方导入／编辑；尚未进行联合拟合或机身色彩验收。')

    def apply_names(self):
        slot=self.project.slots[self.current_slot]
        if slot['name']==self.name_edit.text() and slot['code']==self.code_edit.text():return True
        try:self.project.rename(self.current_slot,self.name_edit.text(),self.code_edit.text())
        except Exception as error:self.message(error,True);return False
        self.refresh();self.message('名称与普通、选中、紧凑、纵向四种标签已一起更新。');return True

    def change_strength(self,value):
        if not self.apply_names():return False
        try:self.project.set_strength_percent(self.current_slot,value)
        except Exception as error:self.message(error,True);self.refresh();return False
        self.refresh();self.message('整套参数强度已更新；保存工程可保留恢复基底。');return True

    def _move(self,swap):
        if not self.apply_names():return False
        try:
            (self.project.swap_slots if swap else self.project.copy_slot)(self.current_slot,self.destination.currentData())
        except Exception as error:self.message(error,True);return False
        self.refresh();self.message('完整配方、残差和强度已一起'+('交换。' if swap else '复制。'));return True

    def open_library(self):
        from .library_gui import Library, STYLE as library_style
        if not hasattr(self, 'library'):
            self.library = Library()
            self.library.setParent(self, Qt.WindowType.Window)
            self.library.setStyleSheet(library_style)
        self.library.show()
        self.library.raise_()
        self.message('滤镜库读取磁盘副本。要使用当前编辑，请先另存工程。')

    def open_dialog(self):
        if not self._discard():return False
        path,_=QFileDialog.getOpenFileName(self,'打开 2.70 工程','','2.70 工程 (*.a7crrecipe)')
        return self.open_project(path) if path else False

    def open_project(self,path):
        try:project=Project.load(path)
        except Exception as error:self.message(error,True);return False
        self.project=project;self.current_slot=0;self.refresh();self.message('已打开工程与完整作者基底。');return True

    def save_dialog(self):
        path,_=QFileDialog.getSaveFileName(self,'工程另存为','six-looks.a7crrecipe','2.70 工程 (*.a7crrecipe)')
        return self.save_project(path,overwrite=Path(path).exists()) if path else False

    def save_project(self,path,*,overwrite=False):
        if not self.apply_names():return False
        try:self.project.save(path,overwrite=overwrite)
        except Exception as error:self.message(error,True);return False
        self.message('工程已保存，0% 状态仍保留作者基底。');return True

    def import_bin_dialog(self):
        if not self._discard():return False
        path,_=QFileDialog.getOpenFileName(self,'导入新 v9 BIN','','BIN (*.bin *.BIN)')
        return self.import_bin(path) if path else False

    def import_bin(self,path):
        try:project=Project.from_bin(path)
        except Exception as error:self.message(error,True);return False
        self.project=project;self.current_slot=0;self.refresh();self.message('已完整回读新版 BIN。BIN 只含有效配方，不含导出前的强度基底。');return True

    def export_dialog(self):
        path,_=QFileDialog.getSaveFileName(self,'导出六槽 BIN','A7CR6.BIN','BIN (*.BIN)')
        return self.export_bin(path,overwrite=Path(path).exists()) if path else False

    def export_bin(self,path,*,overwrite=False):
        if not self.apply_names():return False
        try:self.project.export_bin(path,overwrite=overwrite)
        except Exception as error:self.message(error,True);return False
        self.message('已回读六槽 v9 离线文件。2.70 已停推，请勿将文件用于相机或原卡。');return True

    def import_slot_dialog(self):
        path,_=QFileDialog.getOpenFileName(self,'导入完整槽位；裸配方使用零残差','','JSON (*.json)')
        return self.import_slot(path) if path else False

    def import_slot(self,path):
        try:self.project.import_slot(self.current_slot,path)
        except Exception as error:self.message(error,True);return False
        self.refresh();self.message('完整配方与残差已一起载入；裸配方输入使用零残差。');return True

    def export_slot_dialog(self):
        if not self.apply_names():return False
        path,_=QFileDialog.getSaveFileName(self,'导出完整槽位','native-slot-270.json','JSON (*.json)')
        if not path:return False
        try:self.project.export_slot(self.current_slot,path,overwrite=Path(path).exists())
        except Exception as error:self.message(error,True);return False
        self.message('完整作者配方、残差、强度与名称已保存。');return True

    def choose_source(self):
        path,_=QFileDialog.getOpenFileName(self,'选择滤镜','','滤镜 (*.dcp *.DCP *.cube *.CUBE)')
        if path:self.source_edit.setText(path)

    def choose_model(self):
        path,_=QFileDialog.getOpenFileName(self,'选择实验响应模型','','JSON (*.json)')
        if path:self.model_edit.setText(path)

    def start_fit(self):
        if self.worker is not None:return False
        if not self.apply_names():return False
        if not self.source_edit.text() or not self.model_edit.text():
            self.message('实验联合拟合需要同时选择 DCP／CUBE 和纯数据模型 JSON。',True);return False
        slot=self.project.slots[self.current_slot]
        if slot['base_recipe'] is None:
            self.message('请先导入完整原生配方。',True);return False
        self._fit_slot=self.current_slot;self._fit_revision=self.project.revision
        worker=FitWorker(self.source_edit.text(),self.model_edit.text(),slot['base_recipe'],slot['base_residual'],self.input_space.currentData(),self.output_space.currentData())
        self.worker=worker
        worker.progress.connect(self._fit_progress);worker.succeeded.connect(self._fit_done);worker.failed.connect(lambda error:self.message('拟合未应用：'+error,True))
        worker.finished.connect(self._fit_finished)
        for control in self._busy_controls:control.setEnabled(False)
        self.cancel_button.setEnabled(True);self.progress.setValue(0);worker.start();return True

    def _fit_progress(self,value,message):
        self.progress.setValue(round(value*100));self.message(message)

    def _fit_done(self,result):
        try:
            if self.project.revision!=self._fit_revision:raise ValueError('拟合期间工程已变化，结果未应用')
            self.project.apply_experimental_fit(self._fit_slot,result)
        except Exception as error:self.message(error,True);return
        self.refresh();self.message('实验结果已写入工程；机身色彩未验证。训练、选型与独立目标留出误差见报告。')

    def _fit_finished(self):
        worker=self.worker;self.worker=None
        for control in self._busy_controls:control.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if worker:worker.deleteLater()

    def cancel_fit(self):
        if self.worker:self.worker.cancelled.set();self.message('正在取消，已有工程保持不变。')

    def closeEvent(self,event):
        if not self._discard():event.ignore();return
        event.accept()


def run():
    app=QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName('A7CR Recipe Studio');app.setStyleSheet(STYLE)
    window=Window();window.show();return app.exec()


def self_test(output):
    """Real widget interactions with deterministic local fixtures; no device IO."""
    requested=Path(output).absolute()
    if requested.exists() or requested.is_symlink():
        if sys.stderr:print('Self-test output must be a new directory.',file=sys.stderr)
        return 2
    output=requested.resolve()
    try:
        output.mkdir(parents=True,exist_ok=False)
    except OSError as error:
        if sys.stderr:print('Cannot create self-test output: '+str(error),file=sys.stderr)
        return 2
    app=QApplication.instance() or QApplication(['recipe-studio-self-test'])
    app.setStyleSheet(STYLE)
    result={'app_version':__version__,'frozen':bool(getattr(sys,'frozen',False)),
            'qt_platform':app.platformName(),'qt_version':qVersion(),'build_info':build_info(),
            'checks':{},'camera_io':False,'target_firmware':'2.70','bin_version':9,
            'native_contract':4,'hardware_acceptance':'pending'}
    window=None
    def check(name,condition):
        result['checks'][name]=bool(condition)
        if not condition:raise AssertionError(name)
    try:
        window=Window(confirm_close=False);window.show();app.processEvents()
        check('window_created',window.isVisible());check('six_slots_visible',window.slot_list.count()==6)
        original=window.project.slots[0]
        window.name_edit.setText('Six stage test');window.code_edit.setText('T1');window.rename_button.click();app.processEvents()
        edited=window.project.slots[0]
        check('metadata_and_four_icons_updated',edited['name']=='Six stage test' and edited['code']=='T1'
              and all(edited[k]!=original[k] for k in ICON_KEYS))
        fixture=Project.new();recipe=neutral_recipe(contract=4)
        recipe['gamma'][0]['y'][64]+=1;recipe['matrix'][0][0][0]+=1;recipe['cc1'][0][0]+=1
        residual=bytearray(1215);residual[7]=2
        fixture.import_recipe(0,recipe,residual=bytes(residual));fixture.rename(0,'Complete recipe','T1')
        fixture.export_slot(0,output/'input-slot.json')
        check('full_recipe_and_residual_preserved',window.import_slot(output/'input-slot.json')
              and window.project.slots[0]['base_recipe']==recipe and window.project.slots[0]['base_residual']==bytes(residual))
        check('project_saved_and_reopened',window.save_project(output/'project.a7crrecipe')
              and window.open_project(output/'project.a7crrecipe'))
        check('bin_exported_and_reparsed',window.export_bin(output/'A7CR6.BIN')
              and NativeBIN9.load(output/'A7CR6.BIN').active_mask==63
              and Project.load(output/'project.a7crrecipe').to_bin()==(output/'A7CR6.BIN').read_bytes())
        full=(output/'A7CR6.BIN').read_bytes()
        window.strength_spin.setValue(0);app.processEvents()
        reset_ok=window.project.effective(0)==(None,bytes(1215))
        reset_ok=reset_ok and window.export_bin(output/'reset-A7CR6.BIN') and window.save_project(output/'reset-project.a7crrecipe')
        reset_ok=reset_ok and NativeBIN9.load(output/'reset-A7CR6.BIN').active_mask==62
        reset_ok=reset_ok and window.open_project(output/'reset-project.a7crrecipe')
        window.strength_spin.setValue(100);app.processEvents()
        check('whole_recipe_reset_restore',reset_ok and window.export_bin(output/'restored-A7CR6.BIN')
              and (output/'restored-A7CR6.BIN').read_bytes()==full)
        before=window.project.to_bin()
        from tools.sd_lut.a7cr6 import build as build_old
        legacy_slots=[]
        for s in window.project.slots:
            legacy_slots.append(dict(name=s['name'],code=s['code'],table=bytes(1215),**{k:s[k] for k in ICON_KEYS}))
        (output/'old-v7.BIN').write_bytes(build_old(legacy_slots,format_version=7))
        check('old_bin_rejected_without_mutation',not window.import_bin(output/'old-v7.BIN') and window.project.to_bin()==before)
        (output/'invalid-slot.json').write_text('{"schema":"invalid"}',encoding='utf-8')
        check('failed_import_preserved_slot',not window.import_slot(output/'invalid-slot.json') and window.project.to_bin()==before)
        check('experimental_fit_scope_visible',window.scope_label.isVisible() and '未验证' in window.scope_label.text())
        from .examples import synthetic_response_document, identity_cube
        write_json(output/'synthetic-model.json',synthetic_response_document())
        (output/'identity.cube').write_bytes(identity_cube())
        window.source_edit.setText(str(output/'identity.cube'));window.model_edit.setText(str(output/'synthetic-model.json'))
        window.fit_button.click();app.processEvents();deadline=time.monotonic()+60
        while window.worker is not None and time.monotonic()<deadline:
            app.processEvents();time.sleep(.01)
        if window.worker is not None:
            window.cancel_fit();window.worker.wait(5000);app.processEvents()
            raise AssertionError('experimental fit did not finish within the frozen self-test budget')
        report=window.project.slots[0]['fit_report']
        check('experimental_joint_fit_completed',report.get('export_class')=='experimental-recipe'
              and report.get('actual_camera_accuracy_verified') is False
              and report.get('native_fit_export_eligible') is False
              and set(report.get('metrics_by_split',{}))=={'train','selection','holdout'})
        check('experimental_project_and_bin_roundtrip',window.save_project(output/'experimental-project.a7crrecipe')
              and window.export_bin(output/'experimental-A7CR6.BIN')
              and Project.load(output/'experimental-project.a7crrecipe').to_bin()==(output/'experimental-A7CR6.BIN').read_bytes())
        window.message('新 2.70 配方编辑、完整归零与恢复、旧格式拒绝已完成离线自检。')
        app.processEvents();check('screenshot_saved',window.grab().save(str(output/'gui.png')))
        result.update(ok=True,bin_sha256=sha(full),reset_bin_sha256=sha((output/'reset-A7CR6.BIN').read_bytes()),
                      restored_bin_sha256=sha((output/'restored-A7CR6.BIN').read_bytes()),
                      experimental_bin_sha256=sha((output/'experimental-A7CR6.BIN').read_bytes()),actual_camera_accuracy_verified=False)
        return_code=0
    except Exception as error:
        result.update(ok=False,error=str(error),error_type=type(error).__name__);return_code=1
    finally:
        write_json(output/'result.json',result)
        if window:window.close();app.processEvents()
    print(json.dumps(result,ensure_ascii=False))
    return return_code
