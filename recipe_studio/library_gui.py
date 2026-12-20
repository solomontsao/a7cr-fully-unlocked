"""Optional Qt interface for the offline catalogue. Run with -m recipe_studio.library_gui."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from bin_studio.icons import generate_icons, rgba_bytes
from .library import checked, save_mix
from .project import Project

STYLE = """
QWidget { background:#f4f6f9; color:#192d43; font-size:14px; }
QLabel#title { font-size:25px; font-weight:bold; }
QLabel#alert { background:#fff0dd; color:#823908; border-radius:6px; padding:11px; }
QLabel#info { background:#e1ebfa; color:#21486e; padding:10px; border-radius:6px; }
QLabel#warning { background:#fbe7e6; color:#9c2a29; padding:10px; border-radius:6px; }
QLabel#code { font-weight:bold; color:#134d72; }
QPushButton,QComboBox { background:white; border:1px solid #bacadd; padding:8px; border-radius:6px; }
QPushButton:hover { background:#eef7ff; }
QPushButton#primary { background:#145e93; color:white; border-color:#145e93; font-weight:bold; }
QPushButton:disabled,QPushButton#primary:disabled,QComboBox:disabled { color:#677886; background:#e3e9ef; border-color:#d9e2ea; }
QComboBox QAbstractItemView { color:#192d43; background:white; selection-background-color:#d2e7ff; selection-color:#123f62; }
QScrollArea { border:0; }
"""


def label(text='', name=''):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(name)
    return item


class Library(QWidget):
    def __init__(self):
        super().__init__()
        self.sources = []
        self.setWindowTitle('A7CR  ·  六槽滤镜库  ·  离线研究')
        self.resize(1060, 770)
        self.setMinimumSize(760, 510)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(label('A7CR   六槽滤镜库', 'title'))
        header.addStretch()
        header.addWidget(label('2.80  /  离线工具     ·     v9  /  contract 4', 'code'))
        root.addLayout(header)
        alert = label('2.70 已停推。只选电脑上的副本，不操作相机和原卡。2.80 固件尚未发布，真机验收待定。', 'alert')
        alert.setWordWrap(True)
        root.addWidget(alert)
        actions = QHBoxLayout()
        for title, fn in [('添加来源并核对清单', self.open_dialog), ('新建示例工程', self.sample_dialog),
                          ('清空选择', self.clear_sources)]:
            button = QPushButton(title)
            button.clicked.connect(fn)
            actions.addWidget(button)
        actions.addStretch()
        self.count = label()
        actions.addWidget(self.count)
        root.addLayout(actions)
        area = QScrollArea()
        area.setWidgetResizable(True)
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(9)
        for col, text in enumerate(('目标', '来源工程  /  槽位  /  名称', '编号预览', '强度与基底', '配方和残差摘要')):
            grid.addWidget(label(text, 'code'), 0, col)
        self.rows = []
        for i in range(6):
            choice = QComboBox()
            choice.setMinimumWidth(260)
            choice.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            image, status, digest = label('—'), label('—'), label('—')
            image.setFixedSize(140, 70)
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for col, item in enumerate((label(f'0{i+1}', 'code'), choice, image, status, digest)):
                grid.addWidget(item, i+1, col)
            self.rows.append((choice, image, status, digest))
            choice.currentIndexChanged.connect(lambda _, target=i: self.refresh(target))
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(7, 1)
        area.setWidget(panel)
        root.addWidget(area, 1)
        footer = QHBoxLayout()
        self.info = label()
        self.info.setWordWrap(True)
        footer.addWidget(self.info, 1)
        self.save_button = QPushButton('核对并另存工程')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.save_dialog)
        footer.addWidget(self.save_button)
        root.addLayout(footer)
        self.clear_sources()

    def message(self, text, error=False):
        self.info.setObjectName('warning' if error else 'info')
        self.info.setText(text)
        self.info.style().unpolish(self.info)
        self.info.style().polish(self.info)

    def clear_sources(self):
        self.sources.clear()
        for choice, image, status, digest in self.rows:
            choice.clear()
            choice.setToolTip('')
            choice.setEnabled(False)
            for widget in (image, status, digest):
                widget.setToolTip('')
                widget.setText('—')
        self.count.setText('尚无来源')
        self.save_button.setEnabled(False)
        self.message('第一个来源作为底稿。添加时在副本旁建立或核对 .json 清单。')

    def add_source(self, path):
        path = Path(path).absolute()
        try:
            if any(s.path == path for s in self.sources):
                raise ValueError('已添加该文件。如已修改，请清空选择并重新核对。')
            snap = checked(path, create=True)
        except Exception as exc:
            self.message(f'未添加，保留原有选择。{exc}', True)
            return False
        self.sources.append(snap)
        number = len(self.sources)
        for dest, (choice, *_) in enumerate(self.rows):
            for slot in snap.catalog['slots']:
                choice.addItem(f'{number} · {path.name}  /  {slot["slot"]}   {slot["code"]}   {slot["name"]}')
            if number == 1:
                choice.setCurrentIndex(dest)
                choice.setEnabled(True)
        self.count.setText(f'{number} 份来源    /    {number * 6} 个槽位')
        self.save_button.setEnabled(True)
        self.message(f'已核对 {path.name}。每行可单独换槽，已选来源将在另存前重新核对。')
        return True

    def selected(self, dest):
        idx = self.rows[dest][0].currentIndex()
        if idx < 0:
            raise ValueError('请先添加来源')
        return self.sources[idx // 6], idx % 6

    def refresh(self, dest):
        choice, image, status, digest = self.rows[dest]
        if choice.currentIndex() < 0:
            return
        snap, src = self.selected(dest)
        row = snap.catalog['slots'][src]
        choice.setToolTip(str(snap.path))
        digest.setText(row['color_sha256'][:12])
        digest.setToolTip(row['color_sha256'])
        if src != dest and not row['standard_labels']:
            image.setText('自定义标签')
            status.setText('不可跨槽')
            self.message('自定义图片不能自动改号，请选原槽或使用标准标签。', True)
            return
        if row['standard_labels']:
            pixels = generate_icons(row['code'], dest+1)['icon_unsel']
        else:
            pixels = snap.project.slots[src]['icon_unsel']
        data = rgba_bytes(pixels)
        img = QImage(data, 70, 35, 70*4, QImage.Format.Format_RGBA8888).copy()
        image.setPixmap(QPixmap.fromImage(img).scaled(140, 70))
        strength = Decimal(str(row['strength'])) * 100
        if row['mode'] == 'RESET':
            state = '复位 · 有基底' if row['retained_baseline'] else '复位 · 无基底'
        elif snap.catalog['source_kind'] == 'effective-bin':
            state = '仅有效值'
        else:
            state = f'{strength.normalize():f}%' if strength >= Decimal('0.001') else f'{strength.normalize():E}%'
        status.setText(state + ('\n实验拟合' if row['experimental_fit'] else ''))
        self.message('预览为文件标签。另存保留全部四种视图，不代表机身实际效果。')

    def save_to(self, output):
        try:
            picks = []
            pins = {}
            for dest in range(6):
                snap, src = self.selected(dest)
                picks.append((dest+1, src+1, snap.path))
            for snap in self.sources:
                pins[snap.path] = snap.catalog['source_sha256']
            result = save_mix(self.sources[0].path, picks, output, pins=pins)
        except Exception as exc:
            self.message(f'另存失败。{exc}', True)
            return False
        self.message(f'已另存 {result["output"]["file"]}。工程 SHA-256 前 12 位为 {result["output"]["sha256"][:12]}。')
        return True

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择电脑副本', '', 'A7CR (*.a7crrecipe *.bin *.BIN)')
        if path:
            self.add_source(path)

    def sample_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, '保存示例工程', 'sample.a7crrecipe', 'A7CR (*.a7crrecipe)')
        if not path:
            return
        try:
            if Path(path).suffix.lower() != '.a7crrecipe':
                raise ValueError('请以 .a7crrecipe 结尾')
            Project.new().save(path)
        except Exception as exc:
            self.message(f'示例另存失败。{exc}', True)
            return
        self.add_source(path)

    def save_dialog(self):
        path, _ = QFileDialog.getSaveFileName(self, '另存工程', 'mix.a7crrecipe', 'A7CR (*.a7crrecipe)')
        if path:
            self.save_to(path)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    window = Library()
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
