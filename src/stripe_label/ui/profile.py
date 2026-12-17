# -*- coding: utf-8 -*-
"""剖面面板：当前列的亮度曲线 + 可拖动的中心标记（0.1 px 步进，Shift 0.02）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from ..core.defs import fit_at
from . import theme

HALF = 60            # 显示当前视图中心上下各多少行


class ProfilePanel(QWidget):
    """依赖注入：doc、视图中心 getter、设值回调（窗口层转成 doc.set_point）。"""

    def __init__(self, get_doc, get_cy, set_value, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.get_cy = get_cy
        self.set_value = set_value      # set_value(col, value)
        self._dragging = False
        self.setMinimumWidth(200)

    def paintEvent(self, e):  # noqa: N802
        try:
            self._paint(e)
        except Exception:
            import traceback

            traceback.print_exc()

    def _paint(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        doc: ImageDoc | None = self.get_doc()
        if doc is None:
            p.end()
            return
        W, H = self.width(), self.height()
        cy = self.get_cy()
        top = cy - HALF
        xc = int(np.clip(doc.cur_col, 0, doc.W - 1))

        rows = np.arange(H)
        src_rows = np.clip((top + rows / (H / (2 * HALF))).astype(int), 0, doc.H - 1)
        vals = doc.img[src_rows, xc].astype(np.float32)
        xs = 8 + (vals / 255.0) * (W - 24)
        p.setPen(QPen(QColor("#bbbbbb"), 1))
        p.drawPolyline([QPointF(float(a), float(b)) for a, b in zip(xs, rows)])

        def py_of(v: float) -> float:
            return (v - top) * (H / (2 * HALF))

        p.setPen(QPen(QColor("#404040"), 1))
        p.drawLine(QPointF(0, py_of(cy)), QPointF(W, py_of(cy)))

        if np.isfinite(doc.st.y[xc]):
            yy = py_of(doc.st.y[xc])
            p.setPen(QPen(QColor(theme.LINE), 2))
            p.drawLine(QPointF(0, yy), QPointF(W, yy))
        if np.isfinite(doc.st.y_auto[xc]):
            yy = py_of(doc.st.y_auto[xc])
            p.setPen(QPen(QColor(theme.AUTOBASE), 1))
            p.drawLine(QPointF(W - 50, yy), QPointF(W, yy))

        fit = fit_at(doc.img_f, doc.g1, xc, float(cy))
        if fit is not None:
            for name, col_hex in (("midline", theme.LINE), ("band", "#e0a050"), ("ridge", "#c060c0")):
                v = getattr(fit, name)
                if np.isfinite(v):
                    p.setPen(QPen(QColor(col_hex), 1))
                    p.setBrush(QColor(col_hex))
                    p.drawEllipse(QPointF(W - 10, py_of(v)), 3, 3)

        p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
        yv = doc.st.y[xc]
        info = f"x={xc}  y={yv:.2f}  {doc.st.defn}" if np.isfinite(yv) else f"x={xc}  --  {doc.st.defn}"
        p.drawText(8, 14, info)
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
