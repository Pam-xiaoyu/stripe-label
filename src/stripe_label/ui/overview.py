# -*- coding: utf-8 -*-
"""概览条：左边是全图缩略（单击跳转视图），右边是整条曲线（当前线 / 上一张 / 告警刻度）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from . import theme
from .geometry import visible_rect

THUMB_W_RATIO = 0.62      # 左（缩略）：整条概览的宽度比


class OverviewPanel(QWidget):
    jump_requested = Signal(float, float)      # 标注坐标 (列, 行)

    def __init__(self, get_doc, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.view = None                 # 窗口层注入主视图（取缩略图、视图窗口框）
        self.setMinimumHeight(120)

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        doc: ImageDoc | None = self.get_doc()
        if doc is None or self.view is None:
            p.end()
            return
        Wp, Hp = self.width(), self.height()
        H, W = doc.img.shape
        w_thumb = int(Wp * THUMB_W_RATIO)
        sx, sy = w_thumb / W, Hp / H

        # ---- 左：全图缩略（拉伸铺满；这个面板只负责定位）----
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(QRectF(0, 0, w_thumb, Hp), self.view.thumb())
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(QRectF(0, 0, w_thumb - 1, Hp - 1))
        p.setPen(QPen(QColor(theme.LINE), 1))
        # 标注坐标是像素下标：+0.5 换到像素中心再映射到缩略图
        p.drawPolyline(self._polyline(doc.st.y, W, lambda x, yy: ((x + 0.5) * sx, (yy + 0.5) * sy)))
        # 主视图此刻看到的范围（连续坐标，直接映射）
        x0, y0, x1, y1 = visible_rect(self.view.view, self.view.width(), self.view.height())
        p.setPen(QPen(QColor("#e0e0e0"), 1))
        p.drawRect(QRectF(QRectF(x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy).normalized()))

        # ---- 右：整条曲线 ----
        x0w, w2 = w_thumb + 8, max(10, Wp - w_thumb - 12)
        top, h2 = 6, max(10, Hp - 18)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(QRectF(x0w - 1, top - 1, w2 + 1, h2 + 2))
        valid = doc.st.y[np.isfinite(doc.st.y)]
        vlo, vhi = (float(valid.min()) - 12, float(valid.max()) + 12) if valid.size else (0.0, float(H))

        def curve(x: float, yy: float) -> tuple[float, float]:
            return x0w + x / max(1, W - 1) * (w2 - 1), top + (vhi - yy) / (vhi - vlo) * h2

        if doc.prev_y is not None and self.view.view.show_prev:
            p.setPen(QPen(QColor(theme.PREV), 1))
            p.drawPolyline(self._polyline(doc.prev_y, W, curve))
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawPolyline(self._polyline(doc.st.y, W, curve))
        p.setPen(QPen(QColor(theme.ALERT), 1))
        for x in np.flatnonzero(doc.alerts_mask()):
            cx, _ = curve(x, vlo)
            p.drawLine(QPointF(cx, top + h2 + 1), QPointF(cx, top + h2 + 4))
        cx, _ = curve(doc.cur_col, vlo)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx, top), QPointF(cx, top + h2))
        p.end()

    @staticmethod
    def _polyline(y: np.ndarray, W: int, map_fn) -> QPolygonF:
        step = max(1, W // 640)
        xs = np.arange(0, W, step, dtype=np.float64)
        ys = np.asarray(y[0:W:step], dtype=np.float64)
        ok = np.isfinite(ys)
        return QPolygonF([QPointF(*map_fn(float(a), float(b))) for a, b in zip(xs[ok], ys[ok])])

    def mousePressEvent(self, e) -> None:  # noqa: N802
        doc = self.get_doc()
        if doc is None or self.view is None or e.button() != Qt.LeftButton:
            return
        H, W = doc.img.shape
        w_thumb = int(self.width() * THUMB_W_RATIO)
        if e.position().x() >= w_thumb:
            return
        # 缩略图上的点 → 图像连续坐标 → 标注坐标（像素下标）
        x = e.position().x() / (w_thumb / W) - 0.5
        y = e.position().y() / (self.height() / H) - 0.5
        self.jump_requested.emit(float(x), float(y))
