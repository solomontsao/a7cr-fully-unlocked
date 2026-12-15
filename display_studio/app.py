"""Independent, offline rear-display authoring and measurement workspace."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtCore import Qt, QSignalBlocker, QThread, Signal
from PySide6.QtGui import QCloseEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QStackedWidget, QTabWidget,
    QVBoxLayout, QWidget,
)

from . import APP_NAME, __version__
from .color import apply_rgb
from .measurements import compare_measurements, evaluate_measurements, load_csv, save_report
from .patches import generate_patches
from .project import Project, atomic_write, read_bytes, strict_json_loads


STYLE = '''
QMainWindow, QWidget { background:#f4f6f8; color:#243445; font-size:13px; }
QLabel#brand { font-size:25px; font-weight:650; color:#142a3d; }
QLabel#pageTitle { font-size:21px; font-weight:600; }
QLabel#muted { color:#596a79; }
QLabel#scope { background:#e9f0f6; color:#314f68; padding:11px; border-radius:7px; }
QLabel#status { background:#e5ede9; color:#294f40; padding:9px; border-radius:6px; }
QLabel#error { background:#fcebea; color:#82362e; padding:9px; border-radius:6px; }
QLineEdit, QComboBox, QDoubleSpinBox, QPlainTextEdit { background:#fff; border:1px solid #c9d3dc; border-radius:5px; padding:6px; }
QPushButton { background:#fff; border:1px solid #b9c8d4; border-radius:6px; padding:8px 13px; }
QPushButton:hover { background:#eaf0f5; }
QPushButton#primary { background:#205c7d; border-color:#205c7d; color:white; }
QPushButton:disabled { background:#e6eaee; color:#83919d; }
QListWidget { background:#eef2f5; border:0; border-radius:8px; }
QListWidget::item { padding:16px 12px; }
QListWidget::item:selected { background:#dce9f2; color:#143f5a; border-radius:5px; }
QLabel#preview { background:#131a21; border:1px solid #c2cdd6; border-radius:5px; padding:5px; }
QFrame#card { background:white; border:1px solid #d9e1e7; border-radius:7px; }
QScrollArea { border:0; }
'''

PARAMETER_SPECS = (
    ('temperature_mired', '色温偏移（mired）', -50., 50., 1., 1),
    ('tint_duv', '色调偏移（Δuv）', -.02, .02, .001, 4),
    ('saturation', '饱和度倍率', 0., 2., .05, 2),
    ('hue_degrees', '色相偏移（°）', -30., 30., 1., 1),
    ('gamma_relative', '相对 Gamma', .5, 2., .05, 2),
    ('contrast', '相对对比度', -.5, .5, .05, 2),
)


def build_info():
    """Read the manifest shipped beside this package, without probing devices."""
    path = Path(__file__).with_name('build-info.json')
    if path.is_file():
        raw = path.read_bytes()
        if len(raw) > 65536:
            raise ValueError('Build manifest is too large')
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError('Build manifest must be an object')
        return result
    return {'app_version': __version__, 'source_commit': None, 'source_dirty': True,
            'platform': 'source', 'camera_io': False, 'display_target': 'rear-lcd',
            'actual_camera_accuracy_verified': False}


def preview_reference():
    """A built-in sRGB reference; no external or upstream artwork is used."""
    width, height = 360, 220
    x = np.linspace(0., 1., width)
    y = np.linspace(0., 1., height)[:, None]
    result = np.empty((height, width, 3), dtype=np.float64)
    result[..., 0] = x
    result[..., 1] = (1. - y) * .85
    result[..., 2] = .15 + .7 * (1. - x)
    result[0:35] = np.broadcast_to(x[None, :, None], (35, width, 3))
    swatches = np.array([[.85, .18, .13], [.19, .65, .28], [.14, .32, .88],
                         [.90, .72, .17], [.74, .26, .66], [.14, .72, .76],
                         [.70, .47, .35], [.94, .94, .94], [.12, .12, .12]])
    for index, rgb in enumerate(swatches):
        result[-55:, index*40:(index+1)*40] = rgb
    return result


def _pixmap(rgb):
    pixels = np.ascontiguousarray(np.rint(np.clip(rgb, 0, 1)*255).astype(np.uint8))
    image = QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.strides[0],
                   QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(image)


def _read_firmware_pair(cp_path, ap_path):
    """Read and identify bounded local images; never edit or execute them."""
    from tools.display_calibration.evidence import BASELINES, inspect_firmware

    paths = [('CP', Path(cp_path), BASELINES['2.70']['cp_bytes']),
             ('AP', Path(ap_path), BASELINES['2.70']['ap_bytes'])]
    for label, path, size in paths:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError(f'{label} 文件须为本地普通文件，大小严格为 {size:,} 字节。')
    images = [read_bytes(path, limit=size) for _, path, size in paths]
    if any(len(raw) != item[2] for raw, item in zip(images, paths)):
        raise ValueError('固件文件在核验时发生变化。')
    return images[0], images[1], inspect_firmware(*images)


def inspect_local_firmware(cp_path, ap_path):
    return _read_firmware_pair(cp_path, ap_path)[2]


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2,
                       allow_nan=False)+'\n').encode('utf-8')


def _new_bundle(output, members):
    """Reserve a new directory; every file commit independently forbids replacement."""
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError('研究输出文件夹必须是尚不存在的新目录。')
    if not output.parent.is_dir():
        raise ValueError('请先选择一个已有的本地父目录。')
    output.mkdir(exist_ok=False)
    written = []
    try:
        for name, raw in members.items():
            target = output/name
            atomic_write(target, raw)
            written.append((target, _sha(raw)))
    except Exception:
        # Remove only successfully written, unchanged files owned by this call.
        # Never recursively remove a directory that could contain another file.
        for target, digest in reversed(written):
            try:
                if not target.is_symlink() and target.is_file() and _sha(read_bytes(target, limit=max(len(members[target.name]), 1))) == digest:
                    target.unlink()
            except (OSError, ValueError):
                pass
        try:
            output.rmdir()
        except OSError:
            pass
        raise
    return {name: {'bytes': len(raw), 'sha256': _sha(raw)} for name, raw in members.items()}


def export_local_candidate(cp_path, ap_path, parameters, output, *, expected_identity, enabled=True):
    """Create an offline research bundle and prove full local restoration first."""
    from tools.display_calibration.candidate import build_candidate, restore_candidate

    if Path(output).exists() or Path(output).is_symlink():
        raise FileExistsError('研究输出文件夹已存在，保留其中原有文件。')
    cp, ap, identity = _read_firmware_pair(cp_path, ap_path)
    if not isinstance(expected_identity, dict) or any(identity.get(key) != expected_identity.get(key)
            for key in ('firmware', 'cp_sha256', 'ap_sha256')):
        raise ValueError('所选固件与最近一次身份核验不同，请重新核验。')
    candidate = build_candidate(cp, ap, parameters, enabled=enabled)
    if (type(candidate) is not dict or type(candidate.get('image')) is not bytes
            or len(candidate['image']) != len(cp) or type(candidate.get('restoration')) is not dict
            or type(candidate.get('report')) is not dict):
        raise ValueError('研究适配器返回了不完整的候选结果。')
    if restore_candidate(candidate['image'], candidate['restoration']) != cp:
        raise ValueError('候选未通过完整 CP 字节恢复验证，拒绝导出。')
    if read_bytes(cp_path, limit=len(cp)) != cp or read_bytes(ap_path, limit=len(ap)) != ap:
        raise ValueError('原始输入在计算期间发生变化，拒绝导出。')
    members = {'cpapp-display-research.bin': candidate['image'],
               'RESTORE.json': _json_bytes(candidate['restoration']),
               'REPORT.json': _json_bytes(candidate['report'])}
    files = _new_bundle(output, members)
    return {'output_name': Path(output).name, 'files': files, 'report': candidate['report'],
            'restoration': candidate['restoration'], 'cp_sha256': _sha(cp), 'ap_sha256': _sha(ap),
            'candidate_sha256': _sha(candidate['image']), 'local_restore_byte_exact': True,
            'camera_io': False, 'hardware_acceptance': 'pending'}


def restore_local_candidate(candidate_path, record_path, output):
    """Restore a validated candidate to a new file; preserve both input files."""
    from tools.display_calibration.candidate import restore_candidate
    from tools.display_calibration.evidence import BASELINES

    if Path(output).exists() or Path(output).is_symlink():
        raise FileExistsError('恢复目标已存在，请使用新的文件名。')
    candidate = read_bytes(candidate_path, limit=BASELINES['2.70']['cp_bytes'])
    raw_record = read_bytes(record_path)
    record = strict_json_loads(raw_record)
    restored = restore_candidate(candidate, record)
    if type(restored) is not bytes or len(restored) != BASELINES['2.70']['cp_bytes']:
        raise ValueError('还原结果不是完整的 CP 映像。')
    if read_bytes(candidate_path, limit=len(candidate)) != candidate or read_bytes(record_path) != raw_record:
        raise ValueError('还原输入在计算期间发生变化，拒绝保存。')
    digest = atomic_write(output, restored)
    return {'output_name': Path(output).name, 'bytes': len(restored), 'sha256': digest,
            'candidate_sha256': _sha(candidate), 'restoration_sha256': _sha(raw_record),
            'camera_io': False, 'hardware_acceptance': 'pending'}


class IdentityWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, cp_path, ap_path):
        super().__init__()
        self.cp_path, self.ap_path = cp_path, ap_path

    def run(self):
        try:
            self.succeeded.emit(inspect_local_firmware(self.cp_path, self.ap_path))
        except Exception as error:
            self.failed.emit(str(error))


class NativeFileWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, args, kwargs=None):
        super().__init__()
        self.operation, self.args, self.kwargs = operation, args, kwargs or {}

    def run(self):
        try:
            self.succeeded.emit(self.operation(*self.args, **self.kwargs))
        except Exception as error:
            self.failed.emit(str(error))


class Window(QMainWindow):
    """Local files and numerical reports only; this class has no camera transport."""

    def __init__(self, *, confirm_close=True):
        super().__init__()
        self.project = Project.new()
        self.confirm_close = confirm_close
        self.last_error = None
        self.before_measurements = None
        self.after_measurements = None
        self.report = None
        self.patch_manifest = None
        self.identity_report = None
        self.inspection_worker = None
        self.native_worker = None
        self.last_candidate_result = None
        self.last_restore_result = None
        self._verified_paths = None
        self._submitted_identity_paths = None
        self.reference_rgb = preview_reference()
        self.preview_rgb = self.reference_rgb.copy()
        self._saved_document = self.project.to_dict()
        self._loading = False
        self.setWindowTitle(f'{APP_NAME} · {__version__}')
        self.resize(1180, 850)
        self.setMinimumSize(1000, 740)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        brand = QLabel(APP_NAME)
        brand.setObjectName('brand')
        layout.addWidget(brand)
        subtitle = QLabel(f'A7CR 后屏 · 相对预览与测量评估 · {__version__}')
        subtitle.setObjectName('muted')
        layout.addWidget(subtitle)
        self.scope_label = QLabel('离线工作区 · 未连接相机，未写入设备。电脑预览不是机身校准结果；A7CR 后屏效果与色卡回放仍待真机验证。')
        self.scope_label.setObjectName('scope')
        self.scope_label.setWordWrap(True)
        layout.addWidget(self.scope_label)
        toolbar = QHBoxLayout()
        self.new_button = self._button('新建工程', self.new_project)
        self.open_button = self._button('打开工程…', self.open_dialog)
        self.save_button = self._button('保存工程', self.save_current_dialog)
        self.save_as_button = self._button('工程另存为…', self.save_dialog)
        for button in (self.new_button, self.open_button, self.save_button, self.save_as_button):
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.project_path_label = QLabel('尚未保存')
        self.project_path_label.setObjectName('muted')
        toolbar.addWidget(self.project_path_label)
        layout.addLayout(toolbar)
        body = QHBoxLayout()
        self.navigation = QListWidget()
        self.navigation.addItems(['01  工程与目标', '02  相对参数预览', '03  生成测试色卡', '04  测量与对比', '05  报告与范围', '06  全局后屏研究'])
        self.navigation.setFixedWidth(182)
        self.pages = QStackedWidget()
        for factory in (self._project_page, self._preview_page, self._patch_page,
                        self._measurement_page, self._report_page, self._firmware_page):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(factory())
            self.pages.addWidget(scroll)
        body.addWidget(self.navigation)
        body.addWidget(self.pages, 1)
        layout.addLayout(body, 1)
        self.status_label = QLabel('工程已就绪。所有操作均为本地文件处理。')
        self.status_label.setObjectName('status')
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.setCentralWidget(root)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.navigation.setCurrentRow(0)
        self._refresh_project()

    def _button(self, label, callback, *, primary=False):
        button = QPushButton(label)
        if primary:
            button.setObjectName('primary')
        button.clicked.connect(lambda checked=False: callback())
        return button

    @staticmethod
    def _page(title, description):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(20, 12, 12, 12)
        box.setSpacing(12)
        heading = QLabel(title)
        heading.setObjectName('pageTitle')
        box.addWidget(heading)
        note = QLabel(description)
        note.setWordWrap(True)
        note.setObjectName('muted')
        box.addWidget(note)
        return page, box

    def _project_page(self):
        page, box = self._page('工程与后屏目标', '工程保存相对调节参数。它不包含机身实测校准曲线，也不会修改照片、视频或相机固件。')
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setMaxLength(128)
        self.title_edit.editingFinished.connect(self.commit_title)
        form.addRow('工程名称', self.title_edit)
        self.target_label = QLabel('A7CR 后屏（Rear LCD）')
        form.addRow('显示目标', self.target_label)
        form.addRow('设备状态', QLabel('未连接 · 此版本不执行相机 I/O'))
        form.addRow('预览输入', QLabel('标准 sRGB，D65；内置数字测试图'))
        form.addRow('初始参数', QLabel('中性恒等变换，不假定 A7CR 原厂 Gamma 或白点偏差'))
        box.addLayout(form)
        self.project_summary = QPlainTextEdit()
        self.project_summary.setReadOnly(True)
        self.project_summary.setMaximumHeight(205)
        box.addWidget(self.project_summary)
        box.addWidget(self._button('开始相对参数预览 →', lambda: self.navigation.setCurrentRow(1), primary=True))
        box.addStretch()
        return page

    def _preview_page(self):
        page, box = self._page('相对参数预览', '左右图用于观察数字参数的相对变化。显示器自身色彩管理、A7CR 面板响应及固件消费者均未由这张预览验证。')
        pictures = QHBoxLayout()
        self.original_preview = QLabel()
        self.adjusted_preview = QLabel()
        for label, caption in ((self.original_preview, '参考输入 · sRGB'),
                               (self.adjusted_preview, '调节后 · 电脑预览')):
            column = QVBoxLayout()
            column.addWidget(QLabel(caption))
            label.setObjectName('preview')
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumSize(300, 190)
            column.addWidget(label)
            pictures.addLayout(column)
        box.addLayout(pictures)
        controls = QHBoxLayout()
        left, right = QFormLayout(), QFormLayout()
        self.parameter_controls = {}
        for index, (key, label, low, high, step, decimals) in enumerate(PARAMETER_SPECS):
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setDecimals(decimals)
            spin.setKeyboardTracking(False)
            spin.setObjectName(key)
            spin.valueChanged.connect(lambda value, key=key: self._parameter_changed(key, value))
            self.parameter_controls[key] = spin
            (left if index < 3 else right).addRow(label, spin)
        self.gain_controls = []
        gains = QHBoxLayout()
        gains.addWidget(QLabel('RGB 通道倍率'))
        for index, channel in enumerate(('R', 'G', 'B')):
            spin = QDoubleSpinBox()
            spin.setRange(.25, 1.)
            spin.setSingleStep(.01)
            spin.setDecimals(3)
            spin.setKeyboardTracking(False)
            spin.setObjectName('gain_'+channel.lower())
            spin.valueChanged.connect(lambda value, index=index: self._gain_changed(index, value))
            self.gain_controls.append(spin)
            gains.addWidget(QLabel(channel))
            gains.addWidget(spin)
        gains.addStretch()
        controls.addLayout(left, 1)
        controls.addSpacing(20)
        controls.addLayout(right, 1)
        box.addLayout(controls)
        box.addLayout(gains)
        self.reset_button = self._button('恢复工程中性参数', self.reset_parameters)
        box.addWidget(self.reset_button)
        info = QLabel('色温偏移正值偏暖；Δuv 正值偏绿、负值偏品红。\n恢复只影响当前工程；不会恢复或写入设备。相对 Gamma = 1 表示不改变输入，不能解释为面板的绝对 Gamma。')
        info.setWordWrap(True)
        info.setObjectName('muted')
        box.addWidget(info)
        box.addStretch()
        return page

    def _patch_page(self):
        page, box = self._page('生成测试色卡', '生成未经工程参数调整的标准 sRGB PNG / JPEG 与 manifest.json。请在整个测量前后使用同一组 RGB 输入；相机是否接受这些图片仍需实际回放验证。')
        form = QFormLayout()
        self.preset_combo = QComboBox()
        for label, value in (('标准 30 色块', 'standard30'), ('17 级灰阶', 'gray17'), ('RGB / CMY 六原色', 'primaries6')):
            self.preset_combo.addItem(label, value)
        form.addRow('色卡组合', self.preset_combo)
        self.patch_output_edit = QLineEdit()
        self.patch_output_edit.setPlaceholderText('选择父目录后创建一个尚不存在的新文件夹')
        row = QHBoxLayout()
        row.addWidget(self.patch_output_edit, 1)
        row.addWidget(self._button('选择父目录…', self.patch_directory_dialog))
        form.addRow('输出文件夹', row)
        form.addRow('图片尺寸', QLabel('640 × 480 · 标准 RGB 数字输入'))
        box.addLayout(form)
        self.generate_button = self._button('生成色卡和清单', self.generate_from_controls, primary=True)
        box.addWidget(self.generate_button)
        self.patch_summary = QPlainTextEdit()
        self.patch_summary.setReadOnly(True)
        self.patch_summary.setPlaceholderText('生成后显示文件清单。已存在的文件夹会被拒绝，不覆盖用户文件。')
        box.addWidget(self.patch_summary, 1)
        return page

    def _measurement_page(self):
        page, box = self._page('导入测量并对比', 'CSV 列必须为 patch_id,r,g,b,X,Y,Z。RGB 为 0–255 整数，XYZ 使用相对 Y = 100 单位，参考白点 D65。实测数据须注明仪器；合成数据仅用于验证软件流程。')
        form = QFormLayout()
        self.source_kind_combo = QComboBox()
        self.source_kind_combo.addItem('仪器实测（需填写仪器）', 'measured')
        self.source_kind_combo.addItem('合成数据（仅流程验证）', 'synthetic')
        self.instrument_edit = QLineEdit()
        self.instrument_edit.setPlaceholderText('例如：仪器型号 / 测量方式；不自动采集仪器数据')
        form.addRow('来源声明', self.source_kind_combo)
        form.addRow('测量仪器', self.instrument_edit)
        self.measurement_path_edits = {}
        for role, label in (('before', '基线 / 调整前'), ('after', '对比 / 调整后')):
            edit = QLineEdit()
            edit.setPlaceholderText('选择测量 CSV')
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(self._button('浏览…', lambda role=role: self.measurement_dialog(role)))
            row.addWidget(self._button('导入', lambda role=role: self.load_measurement_from_controls(role)))
            self.measurement_path_edits[role] = edit
            form.addRow(label, row)
        box.addLayout(form)
        self.measurement_summary = QLabel('尚未导入数据。文件内容及来源声明均由用户提供；导入成功不代表机身校准通过。')
        self.measurement_summary.setWordWrap(True)
        self.measurement_summary.setObjectName('scope')
        box.addWidget(self.measurement_summary)
        actions = QHBoxLayout()
        self.evaluate_button = self._button('评估基线', self.evaluate_baseline)
        self.compare_button = self._button('对比两组测量', self.compare, primary=True)
        actions.addWidget(self.evaluate_button)
        actions.addWidget(self.compare_button)
        actions.addStretch()
        box.addLayout(actions)
        self.measurement_result = QPlainTextEdit()
        self.measurement_result.setReadOnly(True)
        box.addWidget(self.measurement_result, 1)
        return page

    def _report_page(self):
        page, box = self._page('报告与验证范围', '报告保留 CSV 文件摘要、数据来源、相对参数与色差指标。数值评估不等同于完成 A7CR 校准，实测来源声明也不由本软件自动认证。')
        self.report_scope_label = QLabel('本地离线预览 · 尚未应用到相机\n机身测色与硬件验收待完成\n报告描述导入数据，不代表 A7CR 已完成校准')
        self.report_scope_label.setObjectName('scope')
        box.addWidget(self.report_scope_label)
        self.export_report_button = self._button('导出 JSON 评估报告…', self.report_dialog, primary=True)
        box.addWidget(self.export_report_button)
        self.report_view = QPlainTextEdit()
        self.report_view.setReadOnly(True)
        self.report_view.setPlaceholderText('先在“测量与对比”中评估一组数据，或对比两组数据。')
        box.addWidget(self.report_view, 1)
        return page

    def _firmware_page(self):
        page, box = self._page('全局后屏研究适配', '目标是研究普通后屏显示参数。这项工作不替代相机官方的视频 Display LUT 功能，也不改变当前离线工程的验证范围。')
        self.firmware_scope_label = QLabel('离线研究候选 · 尚未接入机身\n输出是 CP 研究模块，不是可直接升级的 DAT\n原始 CP / AP 保留；不连接或刷写相机；机身验收待完成')
        self.firmware_scope_label.setObjectName('scope')
        self.firmware_scope_label.setWordWrap(True)
        box.addWidget(self.firmware_scope_label)
        explanation = QLabel('固件显示路径与消费者证据由每个候选的报告记录。后屏物理效果、EVF / HDMI 隔离及完整使用模式仍须真机验收。\n电脑预览使用 sRGB 线性计算；原生曲线作用于不同输出码域，不能将预览视为机身像素等效结果。')
        explanation.setWordWrap(True)
        box.addWidget(explanation)
        self.native_tabs = QTabWidget()
        export_page, restore_page, identity_page = QWidget(), QWidget(), QWidget()
        export_box, restore_box, identity_box = QVBoxLayout(export_page), QVBoxLayout(restore_page), QVBoxLayout(identity_page)
        self.native_tabs.addTab(export_page, '候选导出')
        self.native_tabs.addTab(restore_page, '本地恢复')
        self.native_tabs.addTab(identity_page, '身份详情')
        box.addWidget(self.native_tabs, 1)
        form = QFormLayout()
        self.firmware_path_edits = {}
        self.firmware_browse_buttons = []
        for kind in ('CP', 'AP'):
            edit = QLineEdit()
            edit.setPlaceholderText(f'已持有的本地 {kind} 映像；不由本工具提取或修改')
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            browse = self._button('浏览…', lambda kind=kind: self.firmware_file_dialog(kind))
            self.firmware_browse_buttons.append(browse)
            row.addWidget(browse)
            form.addRow(kind+' 映像', row)
            self.firmware_path_edits[kind] = edit
            edit.textChanged.connect(self._firmware_paths_changed)
        export_box.addLayout(form)
        self.inspect_button = self._button('只读核验 CP / AP 身份', self.inspect_from_controls, primary=True)
        export_box.addWidget(self.inspect_button)
        self.identity_status = QLabel('先核验已持有的同版 2.53 / 2.70 CP 与 AP 文件。身份通过后可生成本地研究候选；不代表机身安装或测色通过。')
        self.identity_status.setWordWrap(True)
        self.identity_status.setObjectName('muted')
        export_box.addWidget(self.identity_status)
        self.identity_details = QPlainTextEdit()
        self.identity_details.setReadOnly(True)
        self.identity_details.setPlaceholderText('身份核验详情将在这里显示。未知文件会被拒绝，不会自动修正或写入。')
        identity_box.addWidget(self.identity_details)
        export_form = QFormLayout()
        self.native_output_edit = QLineEdit()
        self.native_output_edit.setPlaceholderText('候选、还原记录与报告写入尚不存在的新文件夹')
        export_row = QHBoxLayout()
        export_row.addWidget(self.native_output_edit, 1)
        self.native_directory_button = self._button('选择父目录…', self.native_directory_dialog)
        export_row.addWidget(self.native_directory_button)
        export_form.addRow('候选输出目录', export_row)
        self.native_enabled_checkbox = QCheckBox('候选配置中启用相对调色（研究用途，尚未应用到相机）')
        self.native_enabled_checkbox.setChecked(True)
        export_form.addRow('', self.native_enabled_checkbox)
        export_box.addLayout(export_form)
        self.native_export_button = self._button('导出本地 CP 研究候选', self.export_candidate_from_controls, primary=True)
        self.native_export_button.setEnabled(False)
        export_box.addWidget(self.native_export_button)
        export_box.addStretch()
        restore_form = QFormLayout()
        self.restore_path_edits = {}
        self.restore_browse_buttons = []
        for key, label in (('candidate', '待恢复候选 CP'), ('record', '对应 RESTORE.json'), ('output', '新的恢复文件')):
            edit = QLineEdit()
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            browse = self._button('浏览…', lambda key=key: self.restore_file_dialog(key))
            self.restore_browse_buttons.append(browse)
            row.addWidget(browse)
            restore_form.addRow(label, row)
            self.restore_path_edits[key] = edit
        restore_box.addLayout(restore_form)
        self.restore_button = self._button('验证还原记录并恢复到新文件', self.restore_from_controls)
        restore_box.addWidget(self.restore_button)
        self.native_result_view = QPlainTextEdit()
        self.native_result_view.setReadOnly(True)
        self.native_result_view.setMinimumHeight(135)
        self.native_result_view.setPlaceholderText('候选导出或本地还原完成后显示文件摘要和研究报告。原文件不会被覆盖。')
        restore_box.addWidget(self.native_result_view, 1)
        return page

    def _current_firmware_paths(self):
        return tuple(self.firmware_path_edits[kind].text().strip() for kind in ('CP', 'AP'))

    def _firmware_paths_changed(self, unused=None):
        if hasattr(self, 'native_export_button'):
            self.native_export_button.setEnabled(self.identity_report is not None
                and self._verified_paths == self._current_firmware_paths()
                and self.inspection_worker is None and self.native_worker is None)

    def firmware_file_dialog(self, kind):
        path, _ = QFileDialog.getOpenFileName(self, '选择本地 '+kind+' 映像', '', '所有文件 (*)')
        if path:
            self.firmware_path_edits[kind].setText(path)

    def inspect_from_controls(self):
        if self.inspection_worker is not None or self.native_worker is not None:
            return False
        paths = self._current_firmware_paths()
        if not all(paths):
            return self._error(ValueError('请先选择同一已研究版本的 CP 与 AP 文件。'))
        self.inspect_button.setEnabled(False)
        self.native_export_button.setEnabled(False)
        for edit in self.firmware_path_edits.values():
            edit.setEnabled(False)
        for button in self.firmware_browse_buttons:
            button.setEnabled(False)
        self._submitted_identity_paths = paths
        self.identity_status.setText('正在只读核验文件大小与摘要；不会访问相机。')
        self.inspection_worker = IdentityWorker(*paths)
        self.inspection_worker.succeeded.connect(self._identity_succeeded)
        self.inspection_worker.failed.connect(self._identity_failed)
        self.inspection_worker.finished.connect(self._identity_finished)
        self.inspection_worker.start()
        return True

    def _identity_succeeded(self, report):
        self.identity_report = report
        self._verified_paths = self._submitted_identity_paths
        self.identity_details.setPlainText(json.dumps(report, ensure_ascii=False, indent=2))
        self.identity_status.setText(f"{report['firmware']} 身份核验通过，可生成本地研究候选；安装与机身验收仍未完成。")
        self._status('已核对本地 CP / AP 身份；未修改文件，未操作设备。')

    def _identity_failed(self, message):
        self._verified_paths = None
        self.identity_status.setText('所选文件未通过身份核验。已有核验记录保持不变；候选导出未启用。')
        self._error(message)

    def _identity_finished(self):
        worker = self.inspection_worker
        self.inspection_worker = None
        self.inspect_button.setEnabled(True)
        for edit in self.firmware_path_edits.values():
            edit.setEnabled(True)
        for button in self.firmware_browse_buttons:
            button.setEnabled(True)
        self._firmware_paths_changed()
        if worker is not None:
            worker.deleteLater()

    def native_directory_dialog(self):
        parent = QFileDialog.getExistingDirectory(self, '选择新候选文件夹的父目录')
        if parent:
            self.native_output_edit.setText(str(Path(parent)/'A7CR-Display-Research'))

    def restore_file_dialog(self, key):
        if key == 'output':
            path, _ = QFileDialog.getSaveFileName(self, '恢复到新文件', 'cpapp-restored.bin',
                'CP 映像 (*.bin);;所有文件 (*)', options=QFileDialog.Option.DontConfirmOverwrite)
        else:
            path, _ = QFileDialog.getOpenFileName(self, '选择候选或对应还原记录', '',
                'JSON (*.json)' if key == 'record' else '所有文件 (*)')
        if path:
            self.restore_path_edits[key].setText(path)

    def _native_busy(self, busy):
        controls = [self.new_button, self.open_button, self.save_button, self.save_as_button,
                    self.title_edit, self.reset_button, self.inspect_button, self.native_output_edit,
                    self.native_directory_button, self.native_enabled_checkbox, self.restore_button,
                    *self.parameter_controls.values(), *self.gain_controls,
                    *self.firmware_path_edits.values(), *self.firmware_browse_buttons,
                    *self.restore_path_edits.values(), *self.restore_browse_buttons]
        for control in controls:
            control.setEnabled(not busy)
        self.native_export_button.setEnabled(False)
        if not busy:
            self._firmware_paths_changed()

    def _start_native(self, action, operation, args, kwargs=None):
        if self.native_worker is not None or self.inspection_worker is not None:
            return False
        self.native_worker = NativeFileWorker(operation, args, kwargs)
        self.native_worker.succeeded.connect(lambda result: self._native_succeeded(action, result))
        self.native_worker.failed.connect(self._error)
        self.native_worker.finished.connect(self._native_finished)
        self._native_busy(True)
        self._status('正在处理本地研究文件；原始文件保留，不访问相机。')
        self.native_worker.start()
        return True

    def export_candidate_from_controls(self):
        if self.native_worker is not None or self.inspection_worker is not None:
            return False
        if self.identity_report is None or self._verified_paths != self._current_firmware_paths():
            return self._error(ValueError('请先核验当前所选 CP / AP 的完整身份。'))
        output = self.native_output_edit.text().strip()
        if not output:
            return self._error(ValueError('请指定尚不存在的新候选输出文件夹。'))
        if not self.commit_title():
            return False
        self._native_submitted_output = output
        return self._start_native('candidate', export_local_candidate,
            (*self._current_firmware_paths(), self.project.parameters, output),
            {'expected_identity': copy.deepcopy(self.identity_report),
             'enabled': self.native_enabled_checkbox.isChecked()})

    def restore_from_controls(self):
        paths = [self.restore_path_edits[key].text().strip() for key in ('candidate', 'record', 'output')]
        if not all(paths):
            return self._error(ValueError('请选择候选 CP、对应还原记录和新的恢复文件名。'))
        return self._start_native('restore', restore_local_candidate, paths)

    def _native_succeeded(self, action, result):
        if action == 'candidate':
            self.last_candidate_result = result
            folder = Path(self._native_submitted_output)
            self.restore_path_edits['candidate'].setText(str(folder/'cpapp-display-research.bin'))
            self.restore_path_edits['record'].setText(str(folder/'RESTORE.json'))
            self.restore_path_edits['output'].setText(str(folder.parent/'cpapp-restored.bin'))
            self._status('本地 CP 研究候选与还原记录已导出；它不是 DAT，尚未应用到相机。')
        else:
            self.last_restore_result = result
            self._status('已恢复到新的 CP 文件并记录摘要；这不是机身恢复或刷写操作。')
        summary = {key: value for key, value in result.items() if key != 'restoration'}
        self.native_result_view.setPlainText(json.dumps(summary, ensure_ascii=False, indent=2))

    def _native_finished(self):
        worker = self.native_worker
        self.native_worker = None
        self._native_busy(False)
        if worker is not None:
            worker.deleteLater()

    def _status(self, message, *, error=False):
        self.last_error = message if error else None
        self.status_label.setObjectName('error' if error else 'status')
        self.status_label.setText(message)
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _error(self, error):
        self._status(str(error), error=True)
        return False

    def _invalidate_report(self):
        self.report = None
        if hasattr(self, 'report_view'):
            self.report_view.clear()
            self.measurement_result.clear()

    def _refresh_project(self):
        self._loading = True
        try:
            self.title_edit.setText(self.project.title)
            parameters = self.project.parameters
            for key, control in self.parameter_controls.items():
                blocker = QSignalBlocker(control)
                control.setValue(parameters[key])
                del blocker
            for control, value in zip(self.gain_controls, parameters['rgb_gain']):
                blocker = QSignalBlocker(control)
                control.setValue(value)
                del blocker
            path = self.project.path
            self.project_path_label.setText(Path(path).name if path else '尚未保存')
            self.project_summary.setPlainText(json.dumps({'target': 'A7CR rear LCD',
                'parameters': parameters, 'applied_to_device': False}, ensure_ascii=False, indent=2))
            self._refresh_preview()
        finally:
            self._loading = False

    def _refresh_preview(self):
        self.preview_rgb = apply_rgb(self.reference_rgb, self.project.parameters)
        self.original_preview.setPixmap(_pixmap(self.reference_rgb))
        self.adjusted_preview.setPixmap(_pixmap(self.preview_rgb))

    def commit_title(self):
        try:
            title = self.title_edit.text().strip()
            changed = title != self.project.title
            self.project.set_title(title)
            if changed:
                self._invalidate_report()
            return True
        except Exception as error:
            return self._error(error)

    def apply_parameters(self, parameters):
        try:
            self.project.set_parameters(parameters)
            self._invalidate_report()
            self._refresh_project()
            self._status('相对参数已更新，仅用于电脑预览与工程。')
            return True
        except Exception as error:
            return self._error(error)

    def _parameter_changed(self, key, value):
        if self._loading:
            return
        if not self.commit_title():
            return
        # Controls display rounded values; untouched project values retain their
        # full stored precision when another control emits a change.
        self.apply_parameters({key: value})

    def _gain_changed(self, index, value):
        if self._loading or not self.commit_title():
            return
        gains = self.project.parameters['rgb_gain']
        gains[index] = value
        self.apply_parameters({'rgb_gain': gains})

    def reset_parameters(self):
        self.project.reset_parameters()
        self._invalidate_report()
        self._refresh_project()
        self._status('当前工程已恢复中性参数；未操作相机。')

    def _may_discard(self):
        if not self.confirm_close or (self.title_edit.text() == self.project.title and
                                     self.project.to_dict() == self._saved_document):
            return True
        return QMessageBox.question(self, '未保存的工程', '继续将放弃当前尚未保存的工程改动。',
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Discard

    def new_project(self):
        if not self._may_discard():
            return False
        self.project = Project.new()
        self._saved_document = self.project.to_dict()
        self.before_measurements = self.after_measurements = None
        self._invalidate_report()
        self._refresh_project()
        self._refresh_measurement_summary()
        self._status('已新建中性工程。')
        return True

    def open_project(self, path):
        try:
            project = Project.load(path)
            if not self._may_discard():
                return False
            self.project = project
            self._saved_document = project.to_dict()
            self.before_measurements = self.after_measurements = None
            self._invalidate_report()
            self._refresh_project()
            self._refresh_measurement_summary()
            self._status('已打开工程；工程参数尚未应用到任何设备。')
            return True
        except Exception as error:
            return self._error(error)

    def save_project(self, path, *, overwrite=False):
        if not self.commit_title():
            return False
        try:
            # An explicit Save may replace only the exact version this project read.
            expected = self.project.file_sha256 if overwrite else None
            if overwrite and (not self.project.path or Path(path).resolve() != Path(self.project.path).resolve()):
                raise ValueError('只能覆盖本工程此前读取或保存的文件；请另存到新文件。')
            self.project.save(path, overwrite=overwrite, expected_sha256=expected)
            self._saved_document = self.project.to_dict()
            self._refresh_project()
            self._status('工程已保存。')
            return True
        except Exception as error:
            return self._error(error)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, '打开 Display Studio 工程', '', 'Display Studio (*.a7crdisplay);;JSON (*.json)')
        if path:
            self.open_project(path)

    def save_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, '另存到新工程文件', 'project.a7crdisplay',
            'Display Studio (*.a7crdisplay)', options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            self.save_project(path)

    def save_current_dialog(self):
        if not self.project.path:
            self.save_dialog()
            return
        if QMessageBox.question(self, '保存工程', '确认替换已打开的工程文件？若文件已由其他程序更改，将拒绝保存。',
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Save:
            self.save_project(self.project.path, overwrite=True)

    def patch_directory_dialog(self):
        parent = QFileDialog.getExistingDirectory(self, '选择新色卡文件夹的父目录')
        if parent:
            self.patch_output_edit.setText(str(Path(parent)/'A7CR-Display-Patches'))

    def generate_from_controls(self):
        path = self.patch_output_edit.text().strip()
        if not path:
            return self._error(ValueError('请填写一个尚不存在的色卡输出文件夹。'))
        return self.generate_patch_files(path, preset=self.preset_combo.currentData())

    def generate_patch_files(self, path, *, preset='standard30'):
        try:
            manifest = generate_patches(path, preset=preset, size=(640, 480), formats=('png', 'jpeg'))
            self.patch_manifest = manifest
            self.patch_summary.setPlainText(json.dumps(manifest, ensure_ascii=False, indent=2))
            self._status('色卡与清单已生成。尚未验证 A7CR 回放兼容性。')
            return True
        except Exception as error:
            return self._error(error)

    def measurement_dialog(self, role):
        path, _ = QFileDialog.getOpenFileName(self, '选择测量 CSV', '', 'CSV (*.csv)')
        if path:
            self.measurement_path_edits[role].setText(path)

    def load_measurement_from_controls(self, role):
        return self.load_measurement(role, self.measurement_path_edits[role].text().strip(),
            source_kind=self.source_kind_combo.currentData(), instrument=self.instrument_edit.text().strip())

    def load_measurement(self, role, path, *, source_kind='measured', instrument=''):
        try:
            if role not in ('before', 'after'):
                raise ValueError('未知测量角色')
            if not str(path).strip():
                raise ValueError('请先选择测量 CSV 文件。')
            data = load_csv(path, source_kind=source_kind, instrument=instrument)
            setattr(self, role+'_measurements', data)
            self.measurement_path_edits[role].setText(str(path))
            self._invalidate_report()
            self._refresh_measurement_summary()
            self._status('已导入测量数据。来源为用户声明，尚未验证机身校准。')
            return True
        except Exception as error:
            return self._error(error)

    def _refresh_measurement_summary(self):
        lines = []
        for role, label in (('before', '基线'), ('after', '对比')):
            data = getattr(self, role+'_measurements')
            if data is not None:
                kind = '合成 / 仅流程验证' if data.source_kind == 'synthetic' else '仪器实测 / 用户声明'
                lines.append(f'{label}：{len(data.rows)} 色块 · {kind} · {data.source_name}')
            else:
                lines.append(f'{label}：尚未导入')
        self.measurement_summary.setText('\n'.join(lines))

    def _set_report(self, report):
        if not self.commit_title():
            return False
        report = copy.deepcopy(report)
        report['display_studio_context'] = {'title': self.project.title,
            'parameters': self.project.parameters, 'scope': 'offline_preview',
            'applied_to_device': False, 'display_target': 'rear-lcd',
            'actual_camera_accuracy_verified': False, 'hardware_acceptance': 'pending'}
        self.report = report
        rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        self.measurement_result.setPlainText(rendered)
        self.report_view.setPlainText(rendered)
        return True

    def evaluate_baseline(self):
        try:
            if self.before_measurements is None:
                raise ValueError('请先导入基线测量。')
            result = self._set_report(evaluate_measurements(self.before_measurements))
            if result:
                self._status('基线色差已计算；这不是机身校准验收。')
            return result
        except Exception as error:
            return self._error(error)

    def compare(self):
        try:
            if self.before_measurements is None or self.after_measurements is None:
                raise ValueError('请先导入基线与对比两组测量。')
            result = self._set_report(compare_measurements(self.before_measurements, self.after_measurements))
            if result:
                self._status('两组测量已对比。色差只对应导入数据，未验证相机输出。')
            return result
        except Exception as error:
            return self._error(error)

    def export_report(self, path):
        try:
            if self.report is None:
                raise ValueError('请先评估或对比测量数据，再导出报告。')
            save_report(self.report, path)
            self._status('报告已导出，并保留未进行硬件验收的标识。')
            return True
        except Exception as error:
            return self._error(error)

    def report_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, '导出到新报告文件', 'display-measurements.json',
            'JSON (*.json)', options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            self.export_report(path)

    def closeEvent(self, event: QCloseEvent):
        if any(worker is not None and worker.isRunning() for worker in (self.inspection_worker, self.native_worker)):
            self._status('请等待当前本地文件核验结束后关闭窗口。')
            event.ignore()
            return
        if self._may_discard():
            event.accept()
        else:
            event.ignore()


def run():
    application = QApplication.instance() or QApplication(sys.argv[:1])
    application.setApplicationName(APP_NAME)
    application.setOrganizationName('A7CR Research')
    application.setStyleSheet(STYLE)
    window = Window()
    window.show()
    return application.exec()
