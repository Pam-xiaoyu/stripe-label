# -*- coding: utf-8 -*-
"""概览面板：左侧是全图缩略（单击跳转视图），右侧是整条曲线（当前线/上一帧/告警刻度）。"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from . import theme

OV_W_RATIO = 0.62     # 左（缩略）：右（曲线）的宽度比


class OverviewPanel(QWidget):
    jump_requested = Signal(float, float)      # 图像坐标 (col, row)

    def __init__(self, get_doc, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.view = None                 # 窗口层注入主视图（取缩放/视图中心画窗口框）
        self.setMinimumHeight(120)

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
        w_thumb = int(Wp * OV_W_RATIO)
        H, W = doc.img.shape
        sx = w_thumb / W
        sy = Hp / H

        # ---- 全图缩略（拉伸铺满左栏——这个面板只负责定位跳转）----
        def thumb_pt(x: float, y: float) -> QPointF:
            return QPointF(x * sx, y * sy)

        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(0, 0, w_thumb - 1, Hp - 1)
        p.save()
        thumb = self.view._thumb() if self.view is not None else None
        if thumb is None:
            key = id(doc)
            if getattr(self, "_thumb_key", None) != key:
                self._thumb_key = key
                self._thumb_img = QImage(doc.img.data, W, H, W, QImage.Format_Grayscale8).copy().scaled(
                    min(320, W), max(1, int(round(H * min(320, W) / W))),
                    Qt.KeepAspectRatio, Qt.SmoothTransformation)
            thumb = self._thumb_img
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(QRectF(0, 0, w_thumb, Hp), thumb)
        p.restore()
        # 当前线压在缩略图上
        step = max(1, W // max(1, w_thumb // 2))
        pts = [thumb_pt(x, float(doc.st.y[x])) for x in range(0, W, step) if np.isfinite(doc.st.y[x])]
        if len(pts) >= 2:
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawPolyline(pts)
        # 无效段红条
        run = None
        src = doc.st.src
        for x in range(W + 1):
            bad = x < W and int(src[x]) == 0
            if bad and run is None:
                run = x
            elif not bad and run is not None:
                xa = int(run * sx)
                xb = int(x * sx)
                p.fillRect(xa, Hp - 3, max(1, xb - xa), 3, QColor(theme.BAD))
                run = None
        # 主视图窗口框
        v = self.view
        if v is not None and doc is not None:
            half_w = v.width() / 2 / v.zoom()
            half_h = v.height() / 2 / v.zoom()
            a = thumb_pt(v.view.cx - half_w, v.view.cy - half_h)
            b = thumb_pt(v.view.cx + half_w, v.view.cy + half_h)
            p.setPen(QPen(QColor("#e0e0e0"), 1))
            p.drawRect(int(a.x()), int(a.y()), int(b.x() - a.x()), int(b.y() - a.y()))

        # ---- 整条曲线（右栏）----
        top2 = 6
        h2 = max(10, Hp - top2 - 12)
        x0 = w_thumb + 8
        w2 = max(10, Wp - x0 - 4)
        valid = doc.st.y[doc.st.valid_cols()]
        if valid.size:
            vlo, vhi = float(np.nanmin(valid)) - 12, float(np.nanmax(valid)) + 12
        else:
            vlo, vhi = 0.0, float(H)

        def curve_pt(x: float, vv: float) -> QPointF:
            return QPointF(x0 + x / max(1, W - 1) * (w2 - 1),
                           top2 + (vhi - vv) / (vhi - vlo) * h2)

        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(x0 - 1, top2 - 1, w2 + 1, h2 + 2)
        step = max(1, W // 400)
        if doc.old_y is not None:
            pts = [curve_pt(x, float(doc.old_y[x])) for x in range(0, W, step) if np.isfinite(doc.old_y[x])]
            if len(pts) >= 2:
                p.setPen(QPen(QColor(theme.OLD), 1, Qt.DashLine))
                p.drawPolyline(pts)
        if doc.prev_y is not None:
            pts = [curve_pt(x, float(doc.prev_y[x])) for x in range(0, W, step) if np.isfinite(doc.prev_y[x])]
            if len(pts) >= 2:
                p.setPen(QPen(QColor(theme.PREV), 1))
                p.drawPolyline(pts)
        pts = [curve_pt(x, float(doc.st.y[x])) for x in range(0, W, step) if np.isfinite(doc.st.y[x])]
        if len(pts) >= 2:
            p.setPen(QPen(QColor(theme.LINE), 1))
            p.drawPolyline(pts)
        am = doc.alerts_mask()
        for x in np.flatnonzero(am):
            a = curve_pt(x, vlo)
            p.fillRect(int(a.x()), int(top2 + h2 + 2), 1, 3, QColor(theme.ALERT))
        cx = curve_pt(doc.cur_col, vlo)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx.x(), top2), QPointF(cx.x(), top2 + h2))
        p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
        p.drawText(x0, 14, "y (row)")
        p.end()

    def mousePressEvent(self, e) -> None:  # noqa: N802
        doc = self.get_doc()
        if doc is None or e.button() != Qt.LeftButton:
            return
        H, W = doc.img.shape
        w_thumb = int(self.width() * OV_W_RATIO)
        if e.position().x() >= w_thumb:
            return
        x = e.position().x() / (w_thumb / W)
        y = e.position().y() / (self.height() / H)
        if 0 <= x < W and 0 <= y < H:
            self.jump_requested.emit(float(x), float(y))
