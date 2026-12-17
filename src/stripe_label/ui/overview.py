# -*- coding: utf-8 -*-
"""概览面板：上半是全图缩略（单击跳转视图），下半是整条曲线（当前线/上一帧/告警刻度）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from . import theme

OV_H_RATIO = 0.45     # 上（缩略）：下（曲线）的高度比


class OverviewPanel(QWidget):
    jump_requested = Signal(float, float)      # 图像坐标 (col, row)

    def __init__(self, get_doc, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.view = None                 # 窗口层注入主视图（取缩放/视图中心画窗口框）
        self.setMinimumHeight(140)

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
        Wp, Hp = self.width(), self.height()
        h_thumb = int(Hp * OV_H_RATIO)
        H, W = doc.img.shape
        sx, sy = Wp / W, h_thumb / H

        # ---- 全图缩略（拉伸铺满整条横带——这个面板只负责定位跳转）----
        ox = oy = 0.0

        def thumb_pt(x: float, y: float) -> QPointF:
            return QPointF(ox + x * sx, oy + y * sy)

        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(0, 0, Wp - 1, h_thumb - 1)
        p.save()
        qimg = QImage(doc.img.data, W, H, W, QImage.Format_Grayscale8)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(QRectF(0, 0, Wp, h_thumb), qimg)
        p.restore()
        # 当前线压在缩略图上
        pts = [thumb_pt(x, float(doc.st.y[x])) for x in range(0, W, 4) if np.isfinite(doc.st.y[x])]
        if len(pts) >= 2:
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawPolyline(pts)
        # 无效段红条
        run = None
        for x in range(W):
            bad = int(doc.st.src[x]) == 0
            if bad and run is None:
                run = x
            elif not bad and run is not None:
                a, b = thumb_pt(run, 0), thumb_pt(x, 0)
                p.fillRect(int(a.x()), int(oy), max(1, int(b.x() - a.x())), 3, QColor(theme.BAD))
                run = None
        # 主视图窗口框
        v = self.view
        if v is not None and doc is not None:
            half_w = self.width() / 2 / v.zoom()
            half_h = self.height() / 2 / v.zoom()
            a = thumb_pt(v.view.cx - half_w, v.view.cy - half_h)
            b = thumb_pt(v.view.cx + half_w, v.view.cy + half_h)
            p.setPen(QPen(QColor("#777777"), 1))
            p.drawRect(int(a.x()), int(a.y()), int(b.x() - a.x()), int(b.y() - a.y()))

        # ---- 整条曲线 ----
        top2 = h_thumb + 4
        h2 = Hp - top2 - 4
        vals = [doc.st.y[doc.st.valid_cols()]]
        if np.isfinite(doc.st.y).any():
            vals.append(doc.st.y[np.isfinite(doc.st.y)])
        cat = np.concatenate(vals) if vals else np.array([0.0])
        vlo, vhi = float(np.nanmin(cat)) - 12, float(np.nanmax(cat)) + 12

        def curve_pt(x: float, vv: float) -> QPointF:
            return QPointF(x / W * (Wp - 1), top2 + (vhi - vv) / (vhi - vlo) * h2)

        if doc.old_y is not None:
            pts = [curve_pt(x, float(doc.old_y[x])) for x in range(0, W, 3) if np.isfinite(doc.old_y[x])]
            if len(pts) >= 2:
                p.setPen(QPen(QColor(theme.OLD), 1, Qt.DashLine))
                p.drawPolyline(pts)
        if doc.prev_y is not None:
            pts = [curve_pt(x, float(doc.prev_y[x])) for x in range(0, W, 3) if np.isfinite(doc.prev_y[x])]
            if len(pts) >= 2:
                p.setPen(QPen(QColor(theme.PREV), 1))
                p.drawPolyline(pts)
        pts = [curve_pt(x, float(doc.st.y[x])) for x in range(0, W, 3) if np.isfinite(doc.st.y[x])]
        if len(pts) >= 2:
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawPolyline(pts)
        am = doc.alerts_mask()
        for x in np.flatnonzero(am):
            a = curve_pt(x, vlo + 2)
            p.fillRect(int(a.x()), top2 + h2 + 1, 1, 3, QColor(theme.ALERT))
        cx = curve_pt(doc.cur_col, vlo)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx.x(), top2), QPointF(cx.x(), top2 + h2))
        p.end()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        doc = self.get_doc()
        if doc is None or e.button() != Qt.LeftButton:
            return
        H, W = doc.img.shape
        h_thumb = int(self.height() * OV_H_RATIO)
        if e.position().y() >= h_thumb:
            return
        x = e.position().x() / (self.width() / W)
        y = e.position().y() / (h_thumb / H)
        if 0 <= x < W and 0 <= y < H:
            self.jump_requested.emit(float(x), float(y))
