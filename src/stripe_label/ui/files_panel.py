# -*- coding: utf-8 -*-
"""文件列表：搜索过滤 + 状态过滤 + 单击跳转。状态由窗口层刷新。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout, QWidget,
)

from ..i18n import tr
from . import theme

#: item 的 data 角色：0 = 图像在列表里的下标；1 = 状态码
ROLE_INDEX = Qt.UserRole
ROLE_STATUS = Qt.UserRole + 1

_STATUS_COLOR = {0: "#606060", 1: "#c8c8c8", 2: "#4ec9b0"}
_STATUS_MARK = {0: "○", 1: "●", 2: "✓"}


def _dot_icon(hexcolor: str) -> QIcon:
    pm = QPixmap(12, 12)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setPen(QColor(hexcolor))
    p.setBrush(QColor(hexcolor))
    p.drawEllipse(2, 2, 8, 8)
    p.end()
    return QIcon(pm)


class FilesPanel(QWidget):
    jump_requested = Signal(int)          # 图像下标
    filter_changed = Signal()             # 过滤条件变化（窗口层重刷列表）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._names: list[str] = []
        self._codes: list[int] = []
        self._current: int = -1
        self._icons = {code: _dot_icon(hexcolor) for code, hexcolor in _STATUS_COLOR.items()}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.title = QLabel("")
        self.title.setStyleSheet("font-weight: bold; padding: 0 2px;")
        lay.addWidget(self.title)

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("files_search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.filter_changed.emit())
        lay.addWidget(self.search)

        self.filter = QComboBox()
        self.filter.addItems([tr("files_all"), tr("files_pending"), tr("files_done")])
        self.filter.currentIndexChanged.connect(lambda _i: self.filter_changed.emit())
        lay.addWidget(self.filter)

        self.listw = QListWidget()
        self.listw.itemClicked.connect(self._on_click)
        lay.addWidget(self.listw, 1)

        self.legend = _legend_label()
        lay.addWidget(self.legend)

    # ---- 数据 ----

    def set_data(self, names: list[str], codes: list[int], current: int) -> None:
        """全量给数据（打开项目时一次）。只重建列表，不重建图标。"""
        self._names = list(names)
        self._codes = list(codes)
        self._current = int(current)
        self.listw.blockSignals(True)
        self.rebuild()
        self.listw.blockSignals(False)

    def set_current(self, idx: int) -> None:
        """只移动高亮（切图时用，不重建列表）。"""
        self._current = int(idx)
        for r in range(self.listw.count()):
            it = self.listw.item(r)
            if it.data(ROLE_INDEX) == self._current:
                self.listw.blockSignals(True)
                self.listw.setCurrentItem(it)
                self.listw.blockSignals(False)
                self.listw.scrollToItem(it, QListWidget.PositionAtCenter)
                break
        self._update_title()

    def update_code(self, idx: int, code: int) -> None:
        """一张图的状态变了：只改那一项（不重建、不滚动）。"""
        if not (0 <= idx < len(self._codes)) or self._codes[idx] == code:
            return
        self._codes[idx] = code
        for r in range(self.listw.count()):
            it = self.listw.item(r)
            if int(it.data(ROLE_INDEX)) == idx:
                stem = self._names[idx].rsplit(".", 1)[0]
                it.setText(f"{_STATUS_MARK[code]} {stem}")
                it.setData(ROLE_STATUS, code)
                it.setIcon(self._icons[code])
                it.setForeground(QColor(_STATUS_COLOR[code]))
                break
        self._update_title()

    def _update_title(self) -> None:
        done = sum(1 for c in self._codes if c == 2)
        self.title.setText(tr("files_title", done=done, total=len(self._codes)))

    def rebuild(self) -> None:
        """按搜索词 + 状态过滤重建列表项。"""
        text = self.search.text().strip().lower()
        mode = self.filter.currentIndex()          # 0 全部 / 1 未复核 / 2 已复核
        self.listw.clear()
        for idx, (name, code) in enumerate(zip(self._names, self._codes)):
            if mode == 1 and code == 2:
                continue
            if mode == 2 and code != 2:
                continue
            if text and text not in name.lower():
                continue
            stem = name.rsplit(".", 1)[0]
            it = QListWidgetItem(f"{_STATUS_MARK[code]} {stem}")
            it.setData(ROLE_INDEX, idx)
            it.setData(ROLE_STATUS, code)
            it.setIcon(self._icons[code])
            it.setForeground(QColor(_STATUS_COLOR[code]))
            it.setToolTip(name)
            self.listw.addItem(it)
            if idx == self._current:
                self.listw.setCurrentItem(it)
                self.listw.scrollToItem(it, QListWidget.PositionAtCenter)
        self._update_title()

    def _on_click(self, item: QListWidgetItem) -> None:
        idx = int(item.data(ROLE_INDEX))
        if idx != self._current:
            self.jump_requested.emit(idx)


def _legend_label() -> QLabel:
    lab = QLabel(tr("files_legend"))
    lab.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 8pt;")
    return lab
