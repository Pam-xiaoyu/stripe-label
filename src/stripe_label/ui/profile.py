# -*- coding: utf-8 -*-
"""剖面面板：当前列的亮度曲线 + 可拖动的中心标记（0.1 px 一步，Shift 0.02）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from ..core.defs import BandFit, fit_at
from ..i18n import tr
from . import theme

HALF = 60            # 显示主视图中心上下各多少行


def current_fit(doc: ImageDoc | None, view_cy) -> tuple[int, BandFit | None]:
    """当前列、以主视图中心行为中心的亮带拟合。剖面面板和"自动初值参数"对话框共用。

    ``view_cy`` 是返回主视图中心连续坐标的函数（像素中心在 +0.5，所以先减半个像素）。
    """
    if doc is None:
        return 0, None
    xc = int(np.clip(doc.cur_col, 0, doc.W - 1))
    fit = fit_at(doc.img_f, doc.g1, xc, float(view_cy()) - 0.5, r=doc.aip.fit_radius)
    return xc, fit


class ProfilePanel(QWidget):
    """依赖注入：当前文档、主视图中心行、设值回调（窗口层转到 `set_col_value`）。"""

    def __init__(self, get_doc, get_cy, set_value, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.get_cy = get_cy
        self.set_value = set_value      # set_value(col, value)
        self._dragging = False
        self.setMinimumWidth(200)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        doc: ImageDoc | None = self.get_doc()
        if doc is None:
            p.end()
            return
        W, H = self.width(), self.height()
        # get_cy 给的是主视图中心的连续坐标；这里一律用标注坐标（像素下标），差半个像素
        cy = self.get_cy() - 0.5
        top = cy - HALF
        xc = int(np.clip(doc.cur_col, 0, doc.W - 1))

        rows = np.arange(H)
        src_rows = np.clip((top + rows / (H / (2 * HALF))).astype(int), 0, doc.H - 1)
        vals = doc.img[src_rows, xc].astype(np.float32)
        xs = 8 + (vals / 255.0) * (W - 24)

        def py_of(v: float) -> float:
            return (v - top) * (H / (2 * HALF))

        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#bbbbbb"), 1))
        p.drawPolyline([QPointF(float(a), float(b)) for a, b in zip(xs, rows)])
        p.setPen(QPen(QColor("#404040"), 1))
        p.drawLine(QPointF(0, py_of(cy)), QPointF(W, py_of(cy)))
        if np.isfinite(doc.st.y[xc]):
            p.setPen(QPen(QColor(theme.LINE), 2))
            p.drawLine(QPointF(0, py_of(doc.st.y[xc])), QPointF(W, py_of(doc.st.y[xc])))
        if np.isfinite(doc.st.y_auto[xc]):
            p.setPen(QPen(QColor(theme.AUTOBASE), 1))
            p.drawLine(QPointF(W - 50, py_of(doc.st.y_auto[xc])), QPointF(W, py_of(doc.st.y_auto[xc])))
        _xc, fit = current_fit(doc, self.get_cy)
        if fit is not None:
            for name, color in (("midline", theme.LINE), ("band", theme.BAND), ("ridge", theme.RIDGE)):
                v = getattr(fit, name)
                if np.isfinite(v):
                    p.setPen(QPen(QColor(color), 1))
                    p.setBrush(QColor(color))
                    p.drawEllipse(QPointF(W - 10, py_of(v)), 3, 3)

        p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
        yv = doc.st.y[xc]
        txt = f"x {xc}   y {yv:.2f}   {doc.st.defn}" if np.isfinite(yv) else f"x {xc}   y --   {doc.st.defn}"
        if fit is not None and fit.ok:                 # 调自动初值参数要用的两个数
            txt += "    " + tr("profile_fit", contrast=fit.contrast, fwhm=fit.fwhm)
        p.drawText(8, 14, txt)
        p.end()

    def _set_from_mouse(self, e, fine: bool) -> None:
        doc = self.get_doc()
        if doc is None:
            return
        row = self.get_cy() - HALF + e.position().y() * (2 * HALF / self.height())
        step = 50.0 if fine else 10.0
        self.set_value(doc.cur_col, round(row * step) / step)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        self._dragging = True
        self._set_from_mouse(e, bool(e.modifiers() & Qt.ShiftModifier))

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self._dragging:
            self._set_from_mouse(e, bool(e.modifiers() & Qt.ShiftModifier))

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._dragging = False
