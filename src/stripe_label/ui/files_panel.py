# -*- coding: utf-8 -*-
"""文件列表：搜索过滤 + 状态过滤 + 单击跳转。状态由窗口层维护。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from ..i18n import tr
from . import theme

#: 列表项里存的数据：图像下标 / 状态码
ROLE_INDEX = Qt.UserRole

#: 状态码 ->（标记、颜色）：0 无标注 / 1 已标未复核 / 2 已复核
STATUS_MARK = {0: "○", 1: "●", 2: "✓"}
STATUS_COLOR = {0: "#707070", 1: "#c8c8c8", 2: "#4ec9b0"}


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
    filter_changed = Signal()             # 搜索词 / 状态过滤变了（窗口层调 rebuild）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._names: list[str] = []
        self._codes: list[int] = []
        self._current: int = -1
        self._icons = {code: _dot_icon(color) for code, color in STATUS_COLOR.items()}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.title = QLabel("")
        self.title.setStyleSheet("font-weight: bold; padding: 0 2px;")
        lay.addWidget(self.title)

        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.filter_changed.emit())
        lay.addWidget(self.search)

        self.filter = QComboBox()
        self.filter.currentIndexChanged.connect(lambda _i: self.filter_changed.emit())
        lay.addWidget(self.filter)

        self.listw = QListWidget()
        self.listw.itemClicked.connect(self._on_click)
        lay.addWidget(self.listw, 1)

        self.legend = QLabel("")
        self.legend.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 8pt; padding-left: 4px;")
        lay.addWidget(self.legend)
        self.retranslate()

    # ---- 文案（切换语言时由窗口层调用）----

    def retranslate(self) -> None:
        self.search.setPlaceholderText(tr("files_search"))
        cur = self.filter.currentIndex()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItems([tr("files_all"), tr("files_pending"), tr("files_done")])
        self.filter.setCurrentIndex(cur if cur >= 0 else 0)
        self.filter.blockSignals(False)
        self.legend.setText(tr("files_legend"))
        self._update_title()

    # ---- 数据 ----

    def set_data(self, names: list[str], codes: list[int], current: int) -> None:
        """全量给数据（打开项目、批量之后）。"""
        self._names = list(names)
        self._codes = list(codes)
        self._current = int(current)
        self.rebuild()

    def set_current(self, idx: int) -> None:
        """切图：只挪高亮，不重建列表。"""
        self._current = int(idx)
        row = self._row_of(idx)
        if row >= 0:
            it = self.listw.item(row)
            self.listw.setCurrentItem(it)
            self.listw.scrollToItem(it, QListWidget.PositionAtCenter)

    def update_code(self, idx: int, code: int) -> None:
        """一张图的状态变了：只改那一项。"""
        if not (0 <= idx < len(self._codes)) or self._codes[idx] == code:
            return
        self._codes[idx] = code
        row = self._row_of(idx)
        if row >= 0:
            self._fill_item(self.listw.item(row), idx, code)
        self._update_title()

    def rebuild(self) -> None:
        """按搜索词 + 状态过滤重建列表。"""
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
            it = QListWidgetItem()
            self._fill_item(it, idx, code)
            self.listw.addItem(it)
            if idx == self._current:
                self.listw.setCurrentItem(it)
                self.listw.scrollToItem(it, QListWidget.PositionAtCenter)
        self._update_title()

    # ---- 内部 ----

    def _fill_item(self, it: QListWidgetItem, idx: int, code: int) -> None:
        it.setText(f"{STATUS_MARK[code]} {self._names[idx].rsplit('.', 1)[0]}")
        it.setData(ROLE_INDEX, idx)
        it.setIcon(self._icons[code])
        it.setForeground(QColor(STATUS_COLOR[code]))
        it.setToolTip(self._names[idx])

    def _row_of(self, idx: int) -> int:
        for r in range(self.listw.count()):
            if int(self.listw.item(r).data(ROLE_INDEX)) == idx:
                return r
        return -1

    def _update_title(self) -> None:
        done = sum(1 for c in self._codes if c == 2)
        text = tr("files_title", done=done, total=len(self._codes))
        if self._codes and done == len(self._codes):
            text += "   " + tr("files_all_reviewed")
        self.title.setText(text)

    def _on_click(self, item: QListWidgetItem) -> None:
        idx = int(item.data(ROLE_INDEX))
        if idx != self._current:
            self.jump_requested.emit(idx)
