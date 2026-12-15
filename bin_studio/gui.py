"""Qt editor for six-slot A7CR BIN projects; no camera or card access."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import struct
import sys
import threading
import time
import traceback

import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSize, QTimer, QSignalBlocker, qVersion
from PySide6.QtGui import QAction, QCloseEvent, QColorSpace, QImage, QImageReader, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .project import Project

try:
    from . import __version__
except ImportError:
    __version__ = '1.0.0-rc1'

APP_NAME = 'A7CR BIN Studio'
PROJECT_SUFFIX = '.a7crproject'
VIEWS = ('normal', 'selected', 'compact', 'portrait')
ICON_KEYS = ('icon_unsel', 'icon_sel', 'icon_compact', 'icon_portrait')
VIEW_LABELS = ('普通', '选中', '紧凑', '纵向')

STYLE = '''
QMainWindow, QDialog { background: #f4f6f9; color: #1e2a39; }
QWidget { font-size: 13px; color: #1e2a39; }
QMenuBar, QMenu { background: #ffffff; }
QFrame#header { background: #172536; border-radius: 12px; }
QLabel#brand { color: #ffffff; font-size: 25px; font-weight: 700; }
QLabel#brandSub { color: #bac9db; font-size: 12px; }
QLabel#versionBadge { color: #badaff; background: #2c4057; border-radius: 11px; padding: 7px 13px; }
QFrame#card { background: #ffffff; border: 1px solid #e1e7ef; border-radius: 10px; }
QLabel#sectionTitle { font-weight: 650; font-size: 16px; }
QLabel#muted { color: #64748b; }
QLabel#status { color: #235a46; background: #e9f5ef; border-radius: 6px; padding: 8px; }
QLabel#error { color: #8b2631; background: #fceef0; border-radius: 6px; padding: 8px; }
QLabel#notice { color: #795b24; background: #fff6df; border-radius: 6px; padding: 9px; }
QLabel#imageCanvas { background: #e7edf4; border: 1px solid #d8e1eb; border-radius: 5px; }
QWidget#editorPane, QWidget#editorViewport, QScrollArea#editorScroll { background: #f4f6f9; }
QLineEdit, QComboBox, QSpinBox { background: #ffffff; border: 1px solid #ccd6e3; border-radius: 5px; padding: 6px; min-height: 21px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid #3876c3; }
QPushButton { background: #ffffff; border: 1px solid #c8d3e0; border-radius: 6px; padding: 7px 13px; min-height: 20px; }
QPushButton:hover { background: #edf3fa; border-color: #7f9cbe; }
QPushButton:disabled { color: #a5adba; background: #f2f4f7; border-color: #e3e8ef; }
QPushButton#primary { background: #2c69b3; color: #ffffff; border: 1px solid #2c69b3; font-weight: 600; }
QPushButton#primary:hover { background: #225995; }
QPushButton#primary:disabled { background: #a9bed6; border-color: #a9bed6; }
QListWidget { background: #ffffff; border: 0; outline: 0; }
QListWidget::item { padding: 10px 9px; margin: 3px 0; border-radius: 7px; }
QListWidget::item:selected { background: #e5effc; color: #174d8e; }
QListWidget::item:hover:!selected { background: #f1f5fa; }
QProgressBar { border: 1px solid #cbd7e5; border-radius: 4px; background: #e9eff7; text-align: center; min-height: 19px; }
QProgressBar::chunk { background: #3d7abd; border-radius: 3px; }
QSlider::groove:horizontal { height: 5px; background: #dfe7f1; border-radius: 2px; }
QSlider::handle:horizontal { width: 15px; margin: -5px 0; background: #3475be; border-radius: 7px; }
QSplitter::handle { background: transparent; }
QStatusBar { background: #eef2f7; color: #63748a; }
'''


def _card():
    panel = QFrame()
    panel.setObjectName('card')
    return panel


def _muted(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName('muted')
    label.setWordWrap(True)
    return label


def _display(value,limit=160):
    text=' '.join(str(value).split())
    return text if len(text)<=limit else text[:limit-1]+'…'


def _finite_metric(value,maximum):
    if type(value) not in (int,float):return None
    try:
        number=float(value)
    except (OverflowError,ValueError):return None
    return number if math.isfinite(number) and 0<=number<=maximum else None


def _qimage(rgb):
    a = np.ascontiguousarray(np.rint(np.clip(rgb, 0, 1) * 255).astype(np.uint8))
    if a.ndim != 3 or a.shape[2] != 3:
        raise ValueError('预览必须是 RGB 图像')
    return QImage(a.data, a.shape[1], a.shape[0], a.strides[0], QImage.Format.Format_RGB888).copy()


def _default_preview():
    """An original procedural RGB reference, not a licensed photograph."""
    h, w = 280, 420
    x = np.linspace(0, 1, w)[None, :]
    y = np.linspace(0, 1, h)[:, None]
    rgb = np.empty((h, w, 3), dtype=np.float64)
    rgb[..., 0] = 0.10 + 0.78 * x
    rgb[..., 1] = 0.13 + 0.74 * (1 - y)
    rgb[..., 2] = 0.18 + 0.58 * y + 0.11 * np.sin(x * 6.28)
    colors = [(0.76, .54, .42), (.96, .80, .65), (.16, .35, .65), (.24, .49, .25), (.74, .13, .15), (.84, .67, .14)]
    for i, color in enumerate(colors):
        rgb[92:210, 12+i*68:70+i*68] = color
    for i in range(12):
        rgb[226:265, 8+i*34:38+i*34] = i / 11
    return rgb


def _icon_image(raw, small=False):
    width, height, stride = (58, 30, 64) if small else (70, 35, 80)
    words = np.frombuffer(raw, dtype='<u2').reshape(height, stride)[:, :width]
    rgba = np.empty((height, width, 4), dtype=np.uint8)
    for channel, shift in enumerate((12, 8, 4, 0)):
        rgba[..., channel] = ((words >> shift) & 15) * 17
    rgba = np.ascontiguousarray(rgba)
    return QImage(rgba.data, width, height, rgba.strides[0], QImage.Format.Format_RGBA8888).copy()


class ConversionWorker(QThread):
    progress_changed = Signal(float, str)
    converted = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, path, input_space, output_space, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self.input_space = input_space
        self.output_space = output_space
        self.cancel_event = threading.Event()

    def request_cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            from .conversion import convert_file
            result = convert_file(
                self.path, input_space=self.input_space, output_space=self.output_space,
                progress=lambda fraction, message: self.progress_changed.emit(float(fraction), str(message)),
                cancelled=self.cancel_event.is_set,
            )
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.converted.emit(result)
        except Exception as exc:
            if self.cancel_event.is_set() or type(exc).__name__ == 'ConversionCancelled':
                self.cancelled.emit()
            else:
                self.failed.emit(f'{type(exc).__name__}: {exc}')


class StudioWindow(QMainWindow):
    """Model mutations happen through Project only; failed imports retain state."""
    def __init__(self, *, project=None, dialogs=True):
        super().__init__()
        self.project = project if project is not None else Project.new_default()
        self.project_path = None
        self.dirty = False
        self.dialogs = dialogs
        self.current_index = 0
        self.worker = None
        self._worker_slot = None
        self._worker_strength = 1.0
        self._worker_name = None
        self._worker_code = None
        self._loading = False
        self._close_when_finished = False
        self._source_paths = {}
        self._preview_rgb = _default_preview()
        self._preview_name = '内置参考色块（sRGB）'
        self.last_error = ''
        self.last_conversion_success = False
        self.last_export_report = None
        self.last_conversion_cancelled = False
        self.setMinimumSize(1040, 740)
        self.resize(1220, 850)
        self.setStyleSheet(STYLE)
        self._build_menu()
        self._build_widgets()
        self._refresh_slots()
        self.slot_list.setCurrentRow(0)
        self._refresh_current()
        self._update_title()

    def _build_menu(self):
        file_menu = self.menuBar().addMenu('文件')
        self.actions = {}
        for name, text, shortcut, callback in [
            ('new', '新建内置示例项目', QKeySequence.StandardKey.New, self.new_project),
            ('open', '打开项目…', QKeySequence.StandardKey.Open, self.open_project_dialog),
            ('save', '保存项目', QKeySequence.StandardKey.Save, self.save_project_dialog),
            ('save_as', '项目另存为…', QKeySequence.StandardKey.SaveAs, lambda: self.save_project_dialog(force_as=True)),
            ('import_bin', '从现有 BIN 建立项目…', None, self.import_bin_dialog),
            ('export', '导出六槽 BIN…', QKeySequence('Ctrl+E'), self.export_bin_dialog),
            ('migrate_native', '迁移旧 v8 原生配方契约…', None, self.migrate_native_contract_dialog),
            ('profile21', '启用参数 21（v8 revision 3）…', None, self.enable_profile21_dialog),
        ]:
            action = QAction(text, self)
            if shortcut is not None:
                action.setShortcut(shortcut)
            action.triggered.connect(callback)
            file_menu.addAction(action)
            self.actions[name] = action
        file_menu.addSeparator()
        neutral = file_menu.addAction('新建六个中性槽位')
        neutral.triggered.connect(lambda: self.new_project(neutral=True))
        self.actions['neutral'] = neutral
        help_menu = self.menuBar().addMenu('帮助')
        help_menu.addAction('格式与使用说明', self.show_help)
        help_menu.addAction('原生模型与校准要求', self.show_native_model_status)
        help_menu.addAction('关于', self.show_about)

    def _build_widgets(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(18, 14, 18, 10)
        outer.setSpacing(12)
        self.setCentralWidget(central)
        header = QFrame(); header.setObjectName('header')
        hb = QHBoxLayout(header); hb.setContentsMargins(21, 16, 21, 16)
        titles = QVBoxLayout(); titles.setSpacing(3)
        brand = QLabel(APP_NAME); brand.setObjectName('brand')
        sub = QLabel('DCP / CUBE · 六槽编辑 · A7CR6.BIN'); sub.setObjectName('brandSub')
        titles.addWidget(brand); titles.addWidget(sub); hb.addLayout(titles); hb.addStretch()
        version = QLabel(f'桌面工具 {__version__}'); version.setObjectName('versionBadge'); hb.addWidget(version)
        outer.addWidget(header)
        toolbar = QHBoxLayout()
        self.new_button = QPushButton('新建项目'); self.new_button.clicked.connect(self.new_project)
        self.open_button = QPushButton('打开项目'); self.open_button.clicked.connect(self.open_project_dialog)
        self.save_button = QPushButton('保存项目'); self.save_button.clicked.connect(self.save_project_dialog)
        self.import_bin_button = QPushButton('导入 BIN'); self.import_bin_button.clicked.connect(self.import_bin_dialog)
        self.export_button = QPushButton('导出六槽 BIN'); self.export_button.setObjectName('primary'); self.export_button.clicked.connect(self.export_bin_dialog)
        for button in (self.new_button, self.open_button, self.save_button, self.import_bin_button): toolbar.addWidget(button)
        toolbar.addStretch(); toolbar.addWidget(_muted('离线编辑 · 无需相机驱动')); toolbar.addWidget(self.export_button)
        outer.addLayout(toolbar)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        sidebar = _card(); side = QVBoxLayout(sidebar); side.setContentsMargins(14, 15, 14, 14)
        title = QLabel('六个滤镜槽位'); title.setObjectName('sectionTitle'); side.addWidget(title)
        side.addWidget(_muted('选择槽位，再导入滤镜或修改标签。'))
        self.slot_list = QListWidget(); self.slot_list.setObjectName('slotList')
        self.slot_list.setMinimumWidth(205)
        self.slot_list.currentRowChanged.connect(self._slot_changed)
        side.addWidget(self.slot_list, 1)
        slot_actions = QVBoxLayout()
        self.destination_combo = QComboBox()
        for i in range(6): self.destination_combo.addItem(f'目标槽位 {i+1}', i)
        slot_actions.addWidget(self.destination_combo)
        operations = QHBoxLayout()
        self.copy_slot_button = QPushButton('复制到'); self.copy_slot_button.clicked.connect(self.copy_selected_slot)
        self.swap_slot_button = QPushButton('交换'); self.swap_slot_button.clicked.connect(self.swap_selected_slot)
        self.reset_slot_button = QPushButton('重置本槽'); self.reset_slot_button.clicked.connect(self.reset_selected_slot)
        operations.addWidget(self.copy_slot_button); operations.addWidget(self.swap_slot_button)
        slot_actions.addLayout(operations); slot_actions.addWidget(self.reset_slot_button)
        side.addLayout(slot_actions)
        side.addWidget(_muted('默认载入内置示例。\n导出始终包含全部六个槽位。'))
        self.format_combo = QComboBox()
        self.format_combo.addItem('v7 · 24 图（推荐）', 7)
        self.format_combo.addItem('v6 · 12 图（兼容）', 6)
        self.format_combo.addItem('v8 · 原生配方 + 24 图（离线）', 8)
        self.format_combo.setToolTip('v8 当前仅用于离线编辑与校验；现有 2.53 固件使用 v6/v7。v6/v7 无法保存 Gamma、CC1、矩阵配方。')
        side.addWidget(self.format_combo)
        splitter.addWidget(sidebar)
        right = QWidget();right.setObjectName('editorPane');content = QVBoxLayout(right); content.setContentsMargins(0,0,0,0); content.setSpacing(10)
        editor = _card(); formbox = QVBoxLayout(editor); formbox.setContentsMargins(17,14,17,14)
        self.slot_heading = QLabel(); self.slot_heading.setObjectName('sectionTitle'); formbox.addWidget(self.slot_heading)
        names = QGridLayout(); names.setHorizontalSpacing(10)
        names.addWidget(QLabel('机身名称'),0,0); names.addWidget(QLabel('短码'),0,1)
        self.name_edit = QLineEdit(); self.name_edit.setObjectName('slotName'); self.name_edit.setMaxLength(31)
        self.name_edit.setPlaceholderText('1–31 位可打印 ASCII 字符')
        self.code_edit = QLineEdit(); self.code_edit.setObjectName('slotCode'); self.code_edit.setMaxLength(4)
        self.code_edit.setPlaceholderText('2–4 位 A–Z / 0–9')
        self.apply_names_button = QPushButton('更新四视图标签'); self.apply_names_button.clicked.connect(lambda checked=False:self.apply_names(force=True))
        names.addWidget(self.name_edit,1,0); names.addWidget(self.code_edit,1,1); names.addWidget(self.apply_names_button,1,2)
        names.setColumnStretch(0,4); names.setColumnStretch(1,1)
        formbox.addLayout(names)
        icons = QHBoxLayout(); icons.setSpacing(14); self.icon_labels = []
        for view in VIEW_LABELS:
            group = QVBoxLayout(); group.setSpacing(4)
            canvas = QLabel(); canvas.setAlignment(Qt.AlignmentFlag.AlignCenter); canvas.setMinimumSize(142,76); canvas.setObjectName('imageCanvas')
            caption = _muted(view); caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            group.addWidget(canvas); group.addWidget(caption); icons.addLayout(group)
            self.icon_labels.append(canvas)
        formbox.addLayout(icons)
        source_row = QHBoxLayout(); self.source_label = _muted('')
        source_row.addWidget(self.source_label,1)
        self.choose_source_button = QPushButton('选择 DCP / CUBE'); self.choose_source_button.clicked.connect(self.choose_profile_dialog)
        self.convert_button = QPushButton('仅色表转换'); self.convert_button.setObjectName('primary'); self.convert_button.clicked.connect(self.start_selected_conversion)
        source_row.addWidget(self.choose_source_button); source_row.addWidget(self.convert_button)
        formbox.addLayout(source_row)
        settings = QHBoxLayout()
        settings.addWidget(QLabel('CUBE 输入空间'))
        self.input_combo = QComboBox(); self.input_combo.setObjectName('inputSpace')
        settings.addWidget(self.input_combo,1); settings.addWidget(QLabel('输出空间'))
        self.output_combo = QComboBox(); self.output_combo.setObjectName('outputSpace'); settings.addWidget(self.output_combo,1)
        from .conversion import SPACE_CHOICES
        for key,label in SPACE_CHOICES:
            self.input_combo.addItem(label,key); self.output_combo.addItem(label,key)
        for combo in (self.input_combo,self.output_combo):
            combo.setToolTip('选择滤镜设计时使用的空间；不根据文件名猜测。预览照片按 sRGB 显示。')
            idx=combo.findData('srgb');combo.setCurrentIndex(max(idx,0))
        self.space_widget=QWidget();self.space_widget.setLayout(settings);settings.setContentsMargins(0,0,0,0)
        formbox.addWidget(self.space_widget)
        self.source_notice = _muted('DCP 提取可表达的外观；相机校准与完整 RAW 渲染不写入 BIN。')
        formbox.addWidget(self.source_notice)
        native_actions = QHBoxLayout()
        self.native_import_button = QPushButton('导入原生配方'); self.native_import_button.clicked.connect(self.import_native_dialog)
        self.native_export_button = QPushButton('导出原生槽位'); self.native_export_button.clicked.connect(self.export_native_dialog)
        self.native_clear_button = QPushButton('清除原生配方'); self.native_clear_button.clicked.connect(self.clear_native_recipe)
        for button in (self.native_import_button, self.native_export_button, self.native_clear_button): native_actions.addWidget(button)
        formbox.addLayout(native_actions)
        self.native_status_label = _muted('')
        formbox.addWidget(self.native_status_label)
        strength_row = QHBoxLayout(); self.strength_label = QLabel('色表强度'); strength_row.addWidget(self.strength_label)
        self.strength_slider = QSlider(Qt.Orientation.Horizontal); self.strength_slider.setRange(0,100); self.strength_slider.setValue(100)
        self.strength_spin = QSpinBox(); self.strength_spin.setRange(0,100); self.strength_spin.setSuffix(' %'); self.strength_spin.setValue(100)
        self.strength_slider.valueChanged.connect(self.strength_spin.setValue)
        self.strength_spin.valueChanged.connect(self.strength_slider.setValue)
        self.strength_spin.valueChanged.connect(self._strength_changed)
        strength_row.addWidget(self.strength_slider,1);strength_row.addWidget(self.strength_spin);formbox.addLayout(strength_row)
        self.quality_label = _muted('')
        self.detail_button = QPushButton('查看转换报告'); self.detail_button.clicked.connect(self.show_report)
        self.detail_button.setMaximumWidth(155)
        quality_row=QHBoxLayout();quality_row.addWidget(self.quality_label,1);quality_row.addWidget(self.detail_button);formbox.addLayout(quality_row)
        content.addWidget(editor)
        preview = _card(); pv = QVBoxLayout(preview); pv.setContentsMargins(17,13,17,13)
        ph = QHBoxLayout(); lab = QLabel('照片对照'); lab.setObjectName('sectionTitle'); ph.addWidget(lab)
        self.preview_caption = _muted(self._preview_name);ph.addWidget(self.preview_caption,1)
        self.load_photo_button = QPushButton('打开照片');self.load_photo_button.clicked.connect(self.load_photo_dialog);ph.addWidget(self.load_photo_button)
        pv.addLayout(ph)
        images=QHBoxLayout();self.photo_labels=[]
        for title in ('原图 · sRGB','BIN 模型预览 · 近似'):
            col=QVBoxLayout();col.addWidget(_muted(title))
            image=QLabel();image.setObjectName('imageCanvas');image.setMinimumSize(240,160);image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Ignored)
            col.addWidget(image,1);images.addLayout(col,1);self.photo_labels.append(image)
        pv.addLayout(images,1)
        pv.addWidget(_muted('预览用于比较已编译色表的近似效果，不代表机身实拍或完整 DCP / RAW 渲染。'))
        content.addWidget(preview,1)
        scroll=QScrollArea();scroll.setObjectName('editorScroll');scroll.viewport().setObjectName('editorViewport');scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame);scroll.setWidget(right)
        splitter.addWidget(scroll);splitter.setSizes([235,935]);splitter.setStretchFactor(1,1)
        outer.addWidget(splitter,1)
        self.message_label=QLabel('项目已就绪。先选择一个槽位。');self.message_label.setTextFormat(Qt.TextFormat.PlainText);self.message_label.setObjectName('status');self.message_label.setWordWrap(True)
        outer.addWidget(self.message_label)
        progress_row=QHBoxLayout();self.progress_bar=QProgressBar();self.progress_bar.setRange(0,1000);self.progress_bar.setValue(0)
        self.cancel_button=QPushButton('取消转换');self.cancel_button.clicked.connect(self.cancel_conversion)
        progress_row.addWidget(self.progress_bar,1);progress_row.addWidget(self.cancel_button)
        self.progress_widget=QWidget();self.progress_widget.setLayout(progress_row);self.progress_widget.hide();outer.addWidget(self.progress_widget)
        self.statusBar().showMessage('仅在电脑读写项目和 BIN 文件。安装与真机验收请按固件使用说明操作。')
        self._busy_controls=[self.slot_list,self.new_button,self.open_button,self.save_button,self.import_bin_button,self.export_button,self.name_edit,self.code_edit,self.apply_names_button,self.choose_source_button,self.convert_button,self.input_combo,self.output_combo,self.strength_slider,self.strength_spin,self.format_combo,self.destination_combo,self.copy_slot_button,self.swap_slot_button,self.reset_slot_button,self.native_import_button,self.native_export_button,self.native_clear_button]

    def _message(self,text,error=False):
        self.message_label.setText(str(text));self.message_label.setObjectName('error' if error else 'status')
        self.message_label.style().unpolish(self.message_label);self.message_label.style().polish(self.message_label)
        if error:self.last_error=str(text)

    def _update_title(self):
        project_name=self.project_path.name if self.project_path else '未命名项目'
        self.setWindowTitle(f'{"● " if self.dirty else ""}{project_name} — {APP_NAME}')

    def _mark_dirty(self):
        self.dirty=True;self._update_title()

    def _refresh_slots(self):
        blocker=QSignalBlocker(self.slot_list)
        self.slot_list.clear()
        for i,slot in enumerate(self.project.slots):
            item=QListWidgetItem(f'{i+1:02d}  {slot["code"]}\n      {slot["name"]}')
            item.setSizeHint(QSize(190,63));self.slot_list.addItem(item)
        self.slot_list.setCurrentRow(self.current_index)
        del blocker

    def _refresh_current(self):
        self._loading=True
        slot=self.project.slots[self.current_index]
        self.slot_heading.setText(f'槽位 {self.current_index+1} · 标签与滤镜')
        self.name_edit.setText(slot['name']);self.code_edit.setText(slot['code'])
        self.strength_spin.setValue(round(float(slot.get('strength',1.0))*100))
        from .native import PREVIEW_SCOPE, STRENGTH_SCOPE
        has_native = slot.get('base_native_recipe') is not None
        self.strength_label.setText('整套参数强度' if has_native else '色表强度')
        self.strength_spin.setToolTip(STRENGTH_SCOPE if has_native else '缩放已拟合的残差色表，不会重新拟合。')
        self.strength_slider.setToolTip(self.strength_spin.toolTip())
        self.native_status_label.setText(('本槽含 Gamma / CC1 / 矩阵配方；v8 当前仅用于离线编辑与校验。\n'
                                          '现有 2.53 固件使用 v6/v7。\n' + PREVIEW_SCOPE)
                                         if has_native else '当前槽位使用原生基底与残差色表；尚未导入原生配方。')
        if self.project.format_version == 8:
            contract = {
                1: '旧原生契约 revision 1，使用新绝对配方前须显式迁移。',
                2: '绝对配方契约 revision 2，仅使用颜色参数 0。',
                3: '绝对配方契约 revision 3，支持参数 0 与已核对的参数 21，仅供离线测试。',
            }[self.project.native_contract]
            self.native_status_label.setText(self.native_status_label.text()+'\n'+contract)
        self.native_export_button.setEnabled(has_native and self.worker is None)
        self.native_clear_button.setEnabled(has_native and self.worker is None)
        for i,(key,widget) in enumerate(zip(ICON_KEYS,self.icon_labels)):
            image=_icon_image(slot[key],i>=2)
            widget.setPixmap(QPixmap.fromImage(image).scaled(image.width()*2,image.height()*2,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))
        self._refresh_source()
        report=slot.get('report') or {}
        metrics=report.get('metrics');quality=report.get('quality')
        metrics=metrics if isinstance(metrics,dict) else {}
        quality=quality if isinstance(quality,dict) else {}
        if metrics:
            mae=_finite_metric(metrics.get('rgb_mae_8bit'),255)
            sat=_finite_metric(quality.get('saturated_fraction'),1)
            chunks=['100% 拟合报告']
            if mae is not None:chunks.append(f'平均模型误差 {mae:.2f} / 255')
            if sat is not None:chunks.append(f'系数触边 {sat*100:.1f}%')
            if mae is None and sat is None:chunks.append('无可用误差指标')
            chunks.append(f'当前强度 {self.strength_spin.value()}%')
            warnings=report.get('warnings')
            warnings=warnings if isinstance(warnings,list) else []
            summary=' · '.join(chunks)
            actionable=[w for w in warnings if isinstance(w,str) and w.startswith(('约束拟合','该外观','较多系数','参考输出','独立验证'))]
            if actionable:summary+='\n'+_display(actionable[0],150)
            self.quality_label.setText(summary)
        else:
            self.quality_label.setText('此槽保留已编译色表；没有原始滤镜的拟合误差报告。')
        self.detail_button.setEnabled(bool(report))
        self._loading=False
        self._render_preview()

    def _refresh_source(self):
        slot=self.project.slots[self.current_index]
        path=self._source_paths.get(self.current_index)
        if path is not None:
            self.source_label.setText(f'待转换文件：{path.name}')
            self.source_label.setToolTip(str(path))
        else:
            source=slot.get('source') or {}
            if isinstance(source,dict):name=source.get('name') or source.get('filename') or source.get('kind')
            else:name=None
            self.source_label.setText(f'当前来源：{_display(name,80)}' if name else '当前来源：内置或已导入 BIN')
            self.source_label.setToolTip('项目保存已编译色表，不依赖外部滤镜路径。需要重新转换时请选择源文件。')
        dcp=path is not None and path.suffix.lower()=='.dcp'
        self.space_widget.setVisible(path is not None and not dcp)
        self.input_combo.setEnabled(not dcp and self.worker is None)
        self.output_combo.setEnabled(not dcp and self.worker is None)
        self.convert_button.setEnabled(path is not None and self.worker is None)
        self.source_notice.setText('仅色表转换会替换本槽残差并清除已有原生配方；原生联合拟合需要经过验证的 A7CR 模型。'
                                   if slot.get('base_native_recipe') is not None else
                                   'DCP 提取可表达的外观；此转换只拟合残差色表，不移植原生阶段或完整 RAW 渲染。')

    def _slot_changed(self,index):
        if index<0 or index==self.current_index:return
        if not self.apply_names(silent=True):
            blocker=QSignalBlocker(self.slot_list);self.slot_list.setCurrentRow(self.current_index);del blocker;return
        self.current_index=index;self._refresh_current()

    def apply_names(self,checked=False,*,silent=False,force=False):
        if self._loading:return True
        slot=self.project.slots[self.current_index]
        name=self.name_edit.text();code=self.code_edit.text().upper()
        if not force and name==slot['name'] and code==slot['code']:return True
        try:self.project.rename_slot(self.current_index,name,code)
        except (ValueError,TypeError) as exc:self._message(f'标签尚未更新：{exc}',True);return False
        self._mark_dirty();self._refresh_slots();self._refresh_current()
        if not silent:self._message('已同步更新名称、短码和四种标签图像。')
        return True

    def _strength_changed(self,value):
        if self._loading or self.worker is not None:return
        try:self.project.set_strength(self.current_index,value/100)
        except (ValueError,TypeError) as exc:
            self._refresh_current();self._message(f'强度未更新：{exc}',True);return
        self._mark_dirty();self._refresh_current()

    def _slot_operation(self, operation):
        if self.worker is not None or not self.apply_names(silent=True): return False
        try:
            if operation == 'copy': self.project.copy_slot(self.current_index, self.destination_combo.currentData())
            elif operation == 'swap': self.project.swap_slots(self.current_index, self.destination_combo.currentData())
            else: self.project.reset_slot(self.current_index)
        except Exception as exc:
            self._message(f'槽位操作未应用：{exc}', True); return False
        self._mark_dirty(); self._refresh_slots(); self._refresh_current()
        self._message('槽位内容、原生配方与四视图标签已同步更新。'); return True

    def copy_selected_slot(self): return self._slot_operation('copy')
    def swap_selected_slot(self): return self._slot_operation('swap')
    def reset_selected_slot(self): return self._slot_operation('reset')

    def import_native_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, '导入原生配方或完整原生槽位', '', '原生配方 (*.json)')
        return self.import_native_recipe(path) if path else False

    def migrate_native_contract_dialog(self):
        if self.worker is not None: return False
        if self.project.format_version != 8 or self.project.native_contract != 1:
            self._message('仅旧 v8 revision 1 工程需要此迁移。', True); return False
        if not self.dialogs: return False
        choice = QMessageBox.question(self, '显式迁移原生契约',
            '迁移会保留六槽配方整数、残差、图标与强度，取消运行时基底必须等于作者基底的条件。'
            '\n新契约保留原生动态行和及用户调节，颜色结果可能与旧条件不同。'
            '\n旧工具会拒绝新契约；本操作不代表新固件已获验收。继续迁移当前工程？',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return self.apply_native_contract_migration() if choice == QMessageBox.StandardButton.Yes else False

    def enable_profile21_dialog(self):
        if self.worker is not None or not self.dialogs:
            return False
        if self.project.format_version != 8 or self.project.native_contract != 2:
            self._message('需要 v8 revision 2 工程。旧 revision 1 请先迁移至 revision 2。', True)
            return False
        choice = QMessageBox.question(
            self, '启用参数 21',
            'revision 3 允许在已核对的参数 21 上使用同一套绝对配方。'
            '色彩结果可能不同。六槽数值、图标、残差和强度保持不变。\\n'
            '旧版工具无法打开新格式。2.53 机身不支持 v8。继续后请另存新工程。',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return self.apply_native_contract_migration(profile21=True) if choice == QMessageBox.StandardButton.Yes else False

    def apply_native_contract_migration(self, *, profile21=False):
        if self.worker is not None: return False
        try:
            candidate = copy.deepcopy(self.project)
            report = candidate.migrate_native_contract(profile21=profile21)
        except Exception as exc:
            self._message(f'契约未迁移，原工程已保留：{exc}', True); return False
        self.project = candidate
        self.last_migration_report = report
        # A normal Save after migration must prompt for a new path.
        self.project_path = None
        self._mark_dirty(); self._refresh_slots(); self._refresh_current()
        self._message(f'已迁移到 revision {self.project.native_contract}。请另存为新工程，保留原文件。')
        return True

    def import_native_recipe(self, path):
        if self.worker is not None: return False
        try:
            from .native import read_native_file
            candidate = copy.deepcopy(self.project)
            candidate.rename_slot(self.current_index, self.name_edit.text(), self.code_edit.text().upper())
            candidate.apply_native_recipe(self.current_index, **read_native_file(path))
        except Exception as exc:
            self._message(f'原生配方未导入，原槽位已保留：{exc}', True); return False
        changed = self.project.native_contract != candidate.native_contract
        if changed:
            self.project_path = None
        self.project = candidate
        self.format_combo.setCurrentIndex(self.format_combo.findData(8))
        self._mark_dirty(); self._refresh_slots(); self._refresh_current()
        note = f'工程已切换到 revision {candidate.native_contract}，请另存为新工程。' if changed else ''
        self._message('已导入并核验原生配方。纯配方 JSON 使用零残差；原生槽位文件同时恢复其残差和强度。' + note)
        return True

    def export_native_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, '导出原生槽位', 'native-slot.json', 'JSON (*.json)', options=QFileDialog.Option.DontConfirmOverwrite)
        if not path or not self._overwrite_allowed(path): return False
        return self.export_native_recipe(path, overwrite=Path(path).exists())

    def export_native_recipe(self, path, *, overwrite=False):
        if self.worker is not None or not self.apply_names(silent=True): return False
        try:
            from .native import write_native_file
            slot = self.project.slots[self.current_index]
            write_native_file(path, slot['base_native_recipe'], slot['base_table'], slot['strength'], overwrite=overwrite)
        except Exception as exc:
            self._message(f'原生槽位未导出：{exc}', True); return False
        self._message('已导出原生配方、基础残差与强度，可独立重新导入。'); return True

    def clear_native_recipe(self):
        if self.worker is not None: return False
        self.project.clear_native_recipe(self.current_index)
        self._mark_dirty(); self._refresh_current()
        self._message('已清除本槽原生配方，保留残差色表；此操作只修改当前项目。')
        return True

    def choose_profile_dialog(self):
        path,_=QFileDialog.getOpenFileName(self,'选择滤镜','','滤镜文件 (*.cube *.CUBE *.dcp *.DCP)')
        if path:self.select_profile(path)

    def select_profile(self,path):
        path=Path(path)
        if path.suffix.lower() not in ('.cube','.dcp'):
            self._message('请选择 .cube 或 .dcp 文件。',True);return False
        self._source_paths[self.current_index]=path
        self._refresh_source()
        self._message('已选择源文件。确认输入/输出空间后点击“转换并应用”。原槽位尚未改变。')
        return True

    def start_selected_conversion(self):
        path=self._source_paths.get(self.current_index)
        if path is None:return False
        return self.start_conversion(path)

    def start_conversion(self,path):
        if self.worker is not None:return False
        name,code=self.name_edit.text(),self.code_edit.text().upper()
        # Validate pending labels in an isolated snapshot. A failed or cancelled
        # conversion must leave every byte of the real slot unchanged.
        try:
            candidate=copy.deepcopy(self.project)
            candidate.rename_slot(self.current_index,name,code)
        except (ValueError,TypeError) as exc:
            self._message(f'转换尚未开始，标签无效：{exc}',True);return False
        self.last_conversion_success=False;self.last_conversion_cancelled=False;self.last_error=''
        self._worker_slot=self.current_index;self._worker_strength=self.strength_spin.value()/100
        self._worker_name=name;self._worker_code=code
        is_dcp=Path(path).suffix.lower()=='.dcp'
        self.worker=ConversionWorker(path,'srgb' if is_dcp else self.input_combo.currentData(),'srgb' if is_dcp else self.output_combo.currentData(),self)
        self.worker.progress_changed.connect(self._conversion_progress)
        self.worker.converted.connect(self._conversion_complete)
        self.worker.failed.connect(self._conversion_failed)
        self.worker.cancelled.connect(self._conversion_cancelled)
        self.worker.finished.connect(self._conversion_finished)
        for control in self._busy_controls:control.setEnabled(False)
        for action in self.actions.values():action.setEnabled(False)
        self.progress_widget.show();self.progress_bar.setValue(0);self.cancel_button.setEnabled(True)
        self._message('正在读取并拟合滤镜…可取消，完成前原槽位保持不变。')
        self.worker.start();return True

    def _conversion_progress(self,fraction,message):
        self.progress_bar.setValue(round(max(0,min(1,fraction))*1000));self._message(message)

    def _conversion_complete(self,result):
        if self.worker is not None and self.worker.cancel_event.is_set():
            self._conversion_cancelled();return
        try:self.project.apply_conversion(self._worker_slot,result,strength=self._worker_strength,name=self._worker_name,code=self._worker_code)
        except Exception as exc:self._conversion_failed(f'应用转换结果失败：{exc}');return
        self.last_conversion_success=True;self._mark_dirty();self._refresh_slots();self._refresh_current()
        self._message(f'槽位 {self._worker_slot+1} 残差色表转换完成，已清除本槽原生配方。预览为模型近似，请查看转换报告。')

    def _conversion_failed(self,message):
        self.last_conversion_success=False;self._message(f'转换未应用，原槽位已保留。{message}',True)

    def _conversion_cancelled(self):
        self.last_conversion_success=False;self.last_conversion_cancelled=True
        self._message('转换已取消，原槽位保持不变。')

    def _conversion_finished(self):
        worker=self.worker;self.worker=None
        if worker is not None:worker.deleteLater()
        for control in self._busy_controls:control.setEnabled(True)
        for action in self.actions.values():action.setEnabled(True)
        self.progress_widget.hide();self._refresh_source()
        has_native = self.project.slots[self.current_index].get('base_native_recipe') is not None
        self.native_export_button.setEnabled(has_native); self.native_clear_button.setEnabled(has_native)
        if self._close_when_finished:QTimer.singleShot(0,self.close)

    def cancel_conversion(self):
        if self.worker is not None:
            self.worker.request_cancel();self.cancel_button.setEnabled(False);self._message('正在取消…等待当前计算安全结束，原槽位不变。')

    def _confirm_discard(self):
        if not self.apply_names(silent=True):
            if not self.dialogs:return False
            discard=self._ask('尚未应用的标签','当前标签格式无效。放弃这些标签编辑并继续？',QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)
            if discard!=QMessageBox.StandardButton.Discard:return False
            self._refresh_current()
        if not self.dirty:return True
        if not self.dialogs:return False
        result=self._ask('未保存项目','项目有未保存的修改。是否保存后继续？',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Save)
        if result==QMessageBox.StandardButton.Cancel:return False
        if result==QMessageBox.StandardButton.Save:return self.save_project_dialog()
        return True

    def _replace_project(self,project,path=None):
        self.project=project;self.project_path=Path(path) if path else None;self.dirty=False
        self.format_combo.setCurrentIndex(self.format_combo.findData(project.format_version))
        self.current_index=0;self._source_paths={};self._refresh_slots();self._refresh_current();self._update_title()

    def new_project(self,checked=False,*,neutral=False):
        if self.worker is not None or not self._confirm_discard():return False
        self._replace_project(Project.new_neutral() if neutral else Project.new_default())
        self._message('已新建六个中性槽位。' if neutral else '已新建内置示例项目。');return True

    def open_project_dialog(self):
        if not self._confirm_discard():return False
        path,_=QFileDialog.getOpenFileName(self,'打开项目','','A7CR 项目 (*.a7crproject *.json);;所有文件 (*)')
        return self.open_project(path) if path else False

    def open_project(self,path):
        try:project=Project.load(Path(path))
        except Exception as exc:self._message(f'项目未打开：{exc}',True);return False
        self._replace_project(project,path);self._message('项目已打开，六槽内容与图标已核验。');return True

    def import_bin_dialog(self):
        if not self._confirm_discard():return False
        path,_=QFileDialog.getOpenFileName(self,'从现有 BIN 建立项目','','A7CR BIN (*.BIN *.bin)')
        if not path:return False
        return self.import_bin(path)

    def import_bin(self,path):
        try:project=Project.from_bin(Path(path))
        except Exception as exc:self._message(f'BIN 未导入：{exc}',True);return False
        self._replace_project(project);self._message('已导入并核验六个槽位。已有图像保留，修改标签时重新生成四图。');return True

    def _overwrite_allowed(self,path):
        if not Path(path).exists():return True
        return self.dialogs and self._ask('覆盖已有文件',f'文件已存在：{Path(path).name}\n确定覆盖此文件？',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes

    def _ask(self,title,text,buttons,default):
        box=QMessageBox(self);box.setWindowTitle(title);box.setIcon(QMessageBox.Icon.Question)
        box.setTextFormat(Qt.TextFormat.PlainText);box.setText(text)
        box.setStandardButtons(buttons);box.setDefaultButton(default)
        return box.exec()

    def save_project_dialog(self,checked=False,*,force_as=False):
        if not self.apply_names(silent=True):return False
        if self.project_path is not None and not force_as:return self.save_project(self.project_path,overwrite=True)
        path,_=QFileDialog.getSaveFileName(self,'保存项目','六槽滤镜'+PROJECT_SUFFIX,'A7CR 项目 (*'+PROJECT_SUFFIX+')',options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:return False
        if not Path(path).suffix:path+=PROJECT_SUFFIX
        if not self._overwrite_allowed(path):return False
        return self.save_project(path,overwrite=Path(path).exists())

    def save_project(self,path,*,overwrite=False):
        if not self.apply_names(silent=True):return False
        try:self.project.save(Path(path),overwrite=overwrite)
        except Exception as exc:self._message(f'项目未保存：{exc}',True);return False
        self.project_path=Path(path);self.dirty=False;self._update_title();self._message(f'项目已保存：{Path(path).name}');return True

    def export_bin_dialog(self):
        if not self.apply_names(silent=True):return False
        path,_=QFileDialog.getSaveFileName(self,'导出六槽 BIN','A7CR6.BIN','BIN 文件 (*.BIN *.bin)',options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:return False
        if not Path(path).suffix:path+='.BIN'
        if not self._overwrite_allowed(path):return False
        return self.export_bin(path,overwrite=Path(path).exists())

    def export_bin(self,path,*,overwrite=False):
        if not self.apply_names(silent=True):return False
        try:report=self.project.export_bin(Path(path),format_version=self.format_combo.currentData(),overwrite=overwrite)
        except Exception as exc:self._message(f'BIN 未导出：{exc}',True);return False
        self.last_export_report=report
        guidance = ('v8 当前仅用于离线编辑与校验；现有 2.53 固件请使用 v6/v7。'
                    if report['format_version'] == 8 else
                    '保存项目可继续编辑；复制到卡请按固件指南操作。')
        self._message(f'已导出并回读核验全部六槽：{Path(path).name}。{guidance}')
        return True

    def load_photo_dialog(self):
        path,_=QFileDialog.getOpenFileName(self,'打开预览照片','','照片 (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.bmp)')
        if path:self.load_photo(path)

    def load_photo(self,path):
        try:
            path=Path(path)
            if path.stat().st_size>256*1024*1024:raise ValueError('预览照片超过 256 MiB，请先导出缩小版 JPEG / PNG。')
            reader=QImageReader(str(path));reader.setAutoTransform(True)
            size=reader.size()
            if not size.isValid() or size.width()*size.height()>150_000_000:raise ValueError('无法读取图像尺寸，或图像超过 1.5 亿像素。')
            if size.width()>840 or size.height()>560:
                reader.setScaledSize(size.scaled(840,560,Qt.AspectRatioMode.KeepAspectRatio))
            image=reader.read()
            if image.isNull():raise ValueError(reader.errorString())
            if image.colorSpace().isValid():image=image.convertedToColorSpace(QColorSpace(QColorSpace.NamedColorSpace.SRgb))
            image=image.convertToFormat(QImage.Format.Format_RGB888)
            array=np.frombuffer(image.constBits(),dtype=np.uint8).reshape(image.height(),image.bytesPerLine())[:,:image.width()*3].reshape(image.height(),image.width(),3).copy()/255
            self._preview_rgb=array;self._preview_name=path.name;self.preview_caption.setText(path.name)
            self._render_preview();self._message('预览照片已载入。有色彩配置时转换至 sRGB，无配置时按 sRGB 解释。');return True
        except Exception as exc:self._message(f'照片未打开：{exc}',True);return False

    def _render_preview(self):
        if self.project.slots[self.current_index].get('base_native_recipe') is not None:
            from .native import PREVIEW_SCOPE
            self._preview_images = (_qimage(self._preview_rgb), None)
            self._scale_preview_images()
            self.photo_labels[1].setText(PREVIEW_SCOPE)
            self.photo_labels[1].setWordWrap(True)
            return
        try:
            from .conversion import preview_table
            after=preview_table(self._preview_rgb,self.project.slots[self.current_index]['table'])
            if after.shape!=self._preview_rgb.shape or not np.isfinite(after).all():raise ValueError('模型返回无效预览')
            self._preview_images=(_qimage(self._preview_rgb),_qimage(after))
            self._scale_preview_images()
        except Exception as exc:
            self._preview_images=(_qimage(self._preview_rgb),None)
            self._scale_preview_images();self._message(f'模型预览不可用：{exc}',True)

    def _scale_preview_images(self):
        for label,image in zip(self.photo_labels,getattr(self,'_preview_images',())):
            if image is None:
                label.clear();label.setText('模型预览不可用')
            else:
                label.setPixmap(QPixmap.fromImage(image).scaled(max(1,label.width()-4),max(1,label.height()-4),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'photo_labels'):self._scale_preview_images()

    def show_report(self):
        report=self.project.slots[self.current_index].get('report') or {}
        dialog=QDialog(self);dialog.setWindowTitle('100% 转换报告 · 离线模型');dialog.resize(720,540)
        layout=QVBoxLayout(dialog);layout.addWidget(_muted('误差针对 100% 基础色表的离线模型。改变强度不会重新拟合；这些数值不是相机实测色差。'))
        text=QPlainTextEdit();text.setReadOnly(True);text.setPlainText(json.dumps(report,ensure_ascii=False,indent=2));layout.addWidget(text)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Close);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons);dialog.exec()

    def show_help(self):
        QMessageBox.information(self,'使用步骤',
            '1. 从内置示例、中性槽位或已有 BIN 开始。\n'
            '2. 选择槽位，设置 ASCII 名称与短码，更新四视图标签。\n'
            '3. 选择 DCP / CUBE；CUBE 要选择正确的输入、输出空间。\n'
            '4. 转换并查看近似预览与 100% 拟合报告，调整强度。\n'
            '5. 原生配方 JSON 可完整导入/导出；v8 当前仅用于离线编辑与校验。\n'
            '6. 保存自包含项目，导出全部六槽 BIN；现有 2.53 固件使用 v6/v7。\n\n'
            'DCP/CUBE 当前转换只拟合残差色表，不能充当原生联合拟合。\n'
            '原生配方预览需要经过验证的 A7CR 全阶段模型，目前不会显示仅网格的伪预览。\n'
            '此工具不会连接相机或自动制卡。请使用发布包内完整说明；相机的实际外观效果仍需实拍确认。')

    def show_native_model_status(self):
        from .conversion.native_model import native_model_status
        diagnostic = native_model_status()
        QMessageBox.information(self, '原生联合拟合与预览', diagnostic['message'] + '\n\n需要的证据：\n' +
                                '\n'.join('• ' + row['purpose'] for row in diagnostic['requirements']))

    def show_about(self):
        QMessageBox.about(self,'关于',f'{APP_NAME} {__version__}\nMac / Windows 六槽滤镜制作工具\nDCP / CUBE 转换采用受限色表近似，非完整 RAW 渲染。\n离线编辑，不连接相机。')

    def closeEvent(self,event:QCloseEvent):
        if self.worker is not None:
            if self.dialogs and self._ask('转换尚未完成','取消当前转换后关闭？',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
                event.ignore();return
            self._close_when_finished=True;self.cancel_conversion();event.ignore();return
        if self._close_when_finished:self._close_when_finished=False
        if not self._confirm_discard():event.ignore();return
        event.accept()


def _write_test_cube(path):
    text='TITLE "BIN Studio self-test"\nLUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n'
    for b in (0.,1.):
        for g in (0.,1.):
            for r in (0.,1.):text+=f'{r:.6f} {g*.94:.6f} {b*.88:.6f}\n'
    Path(path).write_text(text,encoding='utf-8')


def _write_test_dcp(path):
    """Self-authored DCP tone-curve fixture, not a camera calibration profile."""
    header=struct.pack('<2sHIH',b'II',0x4352,8,1)
    entry=struct.pack('<HHII',50940,11,6,26)
    Path(path).write_bytes(header+entry+bytes(4)+struct.pack('<6f',0,0,0.5,0.55,1,1))


def run_self_test(output):
    """Exercise the packaged Qt event path, not a mock GUI or source inspection."""
    from PySide6.QtTest import QTest
    from tools.sd_lut.a7cr6 import A7CR6
    output=Path(output)
    if output.is_symlink() or output.exists():raise ValueError('自测输出必须为尚未存在的新目录')
    output.mkdir(parents=True,exist_ok=False)
    result={'ok':False,'app_version':__version__,'platform':platform.system(),'architecture':platform.machine(),
            'qt_version':qVersion(),'qt_platform':QApplication.platformName(),'frozen':bool(getattr(sys,'frozen',False)),'camera_io':False,
            'model_scope':'offline approximation','checks':{}}
    window=None
    def check(name,value):
        result['checks'][name]=bool(value)
        if not value:raise AssertionError(name)
    def wait_conversion(timeout=180):
        until=time.monotonic()+timeout
        # QTest.qWait can retain Python's GIL in some PySide builds. Pump Qt
        # then yield explicitly so the Python-backed conversion thread runs.
        while window.worker is not None and time.monotonic()<until:
            QApplication.processEvents();time.sleep(.01)
        if window.worker is not None:
            window.cancel_conversion()
            while window.worker is not None:
                QApplication.processEvents();time.sleep(.01)
            raise TimeoutError('conversion self-test timed out')
    try:
        window=StudioWindow(dialogs=False);window.show();QTest.qWait(100)
        check('window_created',window.isVisible())
        check('six_slots_visible',window.slot_list.count()==6)
        window.name_edit.setText('Studio Test');window.code_edit.setText('TEST')
        old_icons=[window.project.slots[0][key] for key in ICON_KEYS]
        QTest.mouseClick(window.apply_names_button,Qt.MouseButton.LeftButton);QTest.qWait(20)
        check('metadata_and_four_icons_updated',window.project.slots[0]['code']=='TEST' and all(window.project.slots[0][key]!=old for key,old in zip(ICON_KEYS,old_icons)))
        cube=output/'test.cube';_write_test_cube(cube);window.select_profile(cube)
        QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton);wait_conversion()
        check('cube_conversion_completed',window.last_conversion_success and bool(window.project.slots[0].get('report')))
        dcp=output/'test.dcp';_write_test_dcp(dcp)
        window.slot_list.setCurrentRow(1);QTest.qWait(20);window.select_profile(dcp)
        QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton);wait_conversion()
        check('dcp_conversion_completed',window.last_conversion_success and bool(window.project.slots[1].get('report')))
        before=bytes(window.project.slots[1]['table'])
        broken=output/'broken.cube';broken.write_text('LUT_3D_SIZE 2\n0 0 0\n')
        window.select_profile(broken);QTest.mouseClick(window.convert_button,Qt.MouseButton.LeftButton);wait_conversion()
        check('failed_import_preserved_slot',not window.last_conversion_success and bool(window.last_error) and window.project.slots[1]['table']==before)
        project=output/('project'+PROJECT_SUFFIX)
        check('project_saved_and_reopened',window.save_project(project) and window.open_project(project) and window.project.slots[1]['table']==before)
        exported=output/'A7CR6.BIN';check('bin_exported_and_reparsed',window.export_bin(exported) and A7CR6.load(exported).short_codes[0]=='TEST')
        QTest.qWait(50)
        check('preview_rendered',all(not label.pixmap().isNull() for label in window.photo_labels))
        # Native authoring goes through the actual window methods and project
        # exporter. This checks integers/packaging, never camera pixels.
        from tools.native_recipe.schema import neutral_recipe
        from tools.sd_lut.native_bin import NativeBIN
        recipe = neutral_recipe()
        recipe['gamma'][0]['y'] = [v * 99 // 100 for v in recipe['gamma'][0]['y']]
        recipe['matrix'][0][0][0] += 3
        recipe['cc1'][0][0] += 2
        native_source = output/'native-input.json'
        native_source.write_text(json.dumps(recipe, indent=2)+'\n', encoding='utf-8')
        window.slot_list.setCurrentRow(0); QTest.qWait(20)
        check('native_recipe_imported', window.import_native_recipe(native_source)
              and window.project.slots[0]['native_recipe'] == recipe)
        initial_native = window.project.slots[0]['native_recipe']
        window.strength_spin.setValue(0); QApplication.processEvents()
        reset_ok = window.project.slots[0]['native_recipe'] is None and window.project.slots[0]['table'] == bytes(1215)
        window.strength_spin.setValue(100); QApplication.processEvents()
        check('native_full_strength_reset_restore', reset_ok and window.project.slots[0]['native_recipe'] == initial_native)
        window.strength_spin.setValue(50); QApplication.processEvents()
        native_slots = window.project.slots
        native_project = output/'native-project.a7crproject'
        check('native_project_roundtrip_exact', window.save_project(native_project)
              and window.open_project(native_project) and window.project.slots == native_slots)
        window.format_combo.setCurrentIndex(window.format_combo.findData(7))
        rejected = output/'native-invalid-v7.BIN'
        check('legacy_export_rejected_native', not window.export_bin(rejected) and not rejected.exists())
        window.format_combo.setCurrentIndex(window.format_combo.findData(8))
        native_export = output/'native-A7CR6.BIN'
        check('native_export_roundtrip_exact', window.export_bin(native_export)
              and list(NativeBIN.parse(native_export.read_bytes()).native_recipes)
                  == [s['native_recipe'] for s in native_slots])
        check('native_preview_scope_visible', '原生配方预览待标定' in window.photo_labels[1].text()
              and window.photo_labels[1].pixmap().isNull())
        check('native_contract1_preserved', NativeBIN.parse(native_export.read_bytes()).native_contract == 1)
        check('native_explicit_contract_migration', window.apply_native_contract_migration()
              and window.project.native_contract == 2)
        (output/'native-migration.json').write_text(json.dumps(window.last_migration_report, indent=2)+'\n', encoding='utf-8')
        absolute_slots = window.project.slots
        absolute_project = output/'absolute-project.a7crproject'
        check('absolute_project_roundtrip_exact', window.save_project(absolute_project)
              and window.open_project(absolute_project) and window.project.slots == absolute_slots
              and window.project.native_contract == 2)
        absolute_export = output/'absolute-A7CR6.BIN'
        check('absolute_export_roundtrip_exact', window.export_bin(absolute_export)
              and NativeBIN.parse(absolute_export.read_bytes()).native_contract == 2)
        window.strength_spin.setValue(0); QApplication.processEvents()
        reset_export = output/'absolute-reset-A7CR6.BIN'
        reset_ok = (window.export_bin(reset_export)
                    and window.project.slots[0]['native_recipe'] is None
                    and window.project.slots[0]['table'] == bytes(1215)
                    and NativeBIN.parse(reset_export.read_bytes()).native_contract == 2)
        window.strength_spin.setValue(100); QApplication.processEvents()
        full_export = output/'absolute-full-A7CR6.BIN'
        check('absolute_strength_reset_full_restore', reset_ok and window.export_bin(full_export)
              and window.project.slots[0]['native_recipe'] == window.project.slots[0]['base_native_recipe'])
        window.format_combo.setCurrentIndex(window.format_combo.findData(7))
        rejected = output/'absolute-invalid-v7.BIN'
        check('absolute_legacy_downgrade_rejected', not window.export_bin(rejected) and not rejected.exists())
        window.format_combo.setCurrentIndex(window.format_combo.findData(8))
        window.strength_spin.setValue(50); QApplication.processEvents()
        from tools.sd_lut.native_bin import enable_profile21
        profile_expected, profile_report = enable_profile21(window.project.to_bin())
        check('profile21_explicit', window.apply_native_contract_migration(profile21=True)
              and window.project_path is None and window.project.native_contract == 3
              and window.last_migration_report == profile_report)
        profile_project = output / 'profile-project.a7crproject'
        profile_export = output / 'profile-A7CR6.BIN'
        check('profile21_project_and_export', window.save_project(profile_project)
              and window.open_project(profile_project) and window.export_bin(profile_export)
              and profile_export.read_bytes() == profile_expected)
        window.strength_spin.setValue(0); QApplication.processEvents()
        cleared = NativeBIN.parse(window.project.to_bin())
        window.strength_spin.setValue(50); QApplication.processEvents()
        check('profile21_reset_restore', cleared.native_contract == 3 and not cleared.active_mask & 1
              and window.project.to_bin() == profile_expected)
        screenshot=output/'gui.png';check('screenshot_saved',window.grab().save(str(screenshot),'PNG') and screenshot.stat().st_size>1000)
        result.update(ok=True,export_path=str(exported.resolve()),project_path=str(project.resolve()),export_sha256=hashlib.sha256(exported.read_bytes()).hexdigest())
        result.update(native_export_path=str(native_export.resolve()), native_project_path=str(native_project.resolve()),
                      native_export_sha256=hashlib.sha256(native_export.read_bytes()).hexdigest(),
                      native_model_available=False, native_model_scope='No verified A7CR full-stage pixel renderer; no native preview or joint fitting claimed')
        result.update(absolute_export_path=str(absolute_export.resolve()),
                      absolute_project_path=str(absolute_project.resolve()),
                      absolute_export_sha256=hashlib.sha256(absolute_export.read_bytes()).hexdigest(),
                      native_contracts_exercised=[1,2,3])
        info=Path(__file__).with_name('build-info.json')
        if info.is_file():result['build_info']=json.loads(info.read_text())
    except Exception as exc:
        result['error']=f'{type(exc).__name__}: {exc}';result['traceback']=traceback.format_exc()
    finally:
        if window is not None:
            if window.worker is not None:
                window.cancel_conversion()
                while window.worker is not None:
                    QApplication.processEvents();time.sleep(.01)
            window.dirty=False;window.close();QApplication.processEvents()
        (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    from .cli import COMMANDS
    if argv and (argv[0] == '--cli' or argv[0] in COMMANDS):
        from .cli import main as cli_main
        return cli_main(argv[1:] if argv[0] == '--cli' else argv)
    parser=argparse.ArgumentParser(description='A7CR 六槽 BIN 制作工具')
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    if args.self_test:
        if args.output is None:parser.error('--self-test requires --output')
        # An expected CLI mistake must exit before Qt is created. An uncaught
        # ValueError would open PyInstaller's windowed exception dialog.
        if args.output.is_symlink() or args.output.exists():
            parser.error('--self-test output must be a new, nonexistent directory')
    app=QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME);app.setOrganizationName('A7CR Research')
    app.setApplicationVersion(__version__)
    if args.self_test:
        result=run_self_test(args.output)
        # Redirected Windows stdout may use a legacy code page even when the
        # UTF-8 result.json file succeeded. JSON escapes keep CLI output safe.
        if sys.stdout is not None:print(json.dumps(result,ensure_ascii=True))
        return 0 if result['ok'] else 1
    window=StudioWindow();window.show();return app.exec()
