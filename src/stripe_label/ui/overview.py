# -*- coding: utf-8 -*-
"""概览条：左边是全图缩略（单击或按住拖动 = 把主视图移到那里），右边是整条曲线。

缩略图拉伸铺满左栏（只负责定位，不保持长宽比）。上面的白框是"主视图此刻看到的
范围"，裁在图像范围之内，所以永远不会超出缩略图；白框以外的部分压暗。
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from ..core.edit import displayed_line
from . import theme
from .geometry import ViewState, visible_rect

THUMB_W_RATIO = 0.62      # 左（缩略）：整条概览的宽度比


def thumb_metrics(panel_w: int, panel_h: int, img_w: int, img_h: int) -> tuple[int, float, float]:
    """缩略图的宽，以及图像连续坐标 → 缩略图像素的横、纵比例。"""
    w_thumb = int(panel_w * THUMB_W_RATIO)
    return w_thumb, w_thumb / img_w, panel_h / img_h


def viewport_rect(state: ViewState, view_w: float, view_h: float,
                  img_w: int, img_h: int, panel_w: int, panel_h: int) -> tuple[QRectF, int]:
    """主视图此刻看到的范围画在缩略图上的矩形，以及缩略图的宽。

    可见范围比图像大时（主视图长宽比和图像不同，会留黑边）裁到图像范围，
    矩形因此不会超出缩略图；可见范围和图像完全不相交时缩成贴边的一条线。
    """
    w_thumb, sx, sy = thumb_metrics(panel_w, panel_h, img_w, img_h)
    x0, y0, x1, y1 = visible_rect(state, view_w, view_h)
    left, right = min(max(0.0, x0), float(img_w)) * sx, max(0.0, min(float(img_w), x1)) * sx
    top, bottom = min(max(0.0, y0), float(img_h)) * sy, max(0.0, min(float(img_h), y1)) * sy
    if left > right:
        left = right = min(max(left, 0.0), float(w_thumb))
    if top > bottom:
        top = bottom = min(max(top, 0.0), float(panel_h))
    return QRectF(QPointF(left, top), QPointF(right, bottom)), w_thumb


class OverviewPanel(QWidget):
    jump_requested = Signal(float, float)      # 标注坐标 (列, 行)

    def __init__(self, get_doc, parent=None):
        super().__init__(parent)
        self.get_doc = get_doc
        self.view = None                 # 窗口层注入主视图（取缩略图、视图范围）
        self.setMinimumHeight(120)
        self._dragging = False

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        doc: ImageDoc | None = self.get_doc()
        if doc is None or self.view is None:
            p.end()
            return
        Wp, Hp = self.width(), self.height()
        H, W = doc.img.shape
        rect, w_thumb = viewport_rect(self.view.view, self.view.width(), self.view.height(),
                                      W, H, Wp, Hp)
        sx, sy = w_thumb / W, Hp / H

        # ---- 左：全图缩略 ----
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(QRectF(0, 0, w_thumb, Hp), self.view.thumb())
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(0.5, 0.5, w_thumb - 1.0, Hp - 1.0))
        p.setPen(QPen(QColor(theme.LINE), 1))
        # 标注坐标是像素下标：+0.5 换到像素中心再映射到缩略图；画的是保存时写入的那条线
        self._draw_curve(p, displayed_line(doc.st.y, doc.st.src)[0], W,
                         lambda x, yy: ((x + 0.5) * sx, (yy + 0.5) * sy))

        # ---- 主视图此刻看到的范围：框外压暗，白框标出 ----
        whole = rect.width() >= w_thumb - 0.5 and rect.height() >= Hp - 0.5
        if not whole:
            dim = QColor(0, 0, 0, 120)
            for r in (
                QRectF(0, 0, rect.left(), Hp),                                    # 左
                QRectF(rect.right(), 0, w_thumb - rect.right(), Hp),              # 右
                QRectF(rect.left(), 0, rect.width(), rect.top()),                 # 上
                QRectF(rect.left(), rect.bottom(), rect.width(), Hp - rect.bottom()),   # 下
            ):
                if r.width() > 0 and r.height() > 0:
                    p.fillRect(r, dim)
        p.setPen(QPen(QColor("#f2f2f2"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rect)

        # ---- 右：整条曲线 ----
        x0w, w2 = w_thumb + 8, max(10, Wp - w_thumb - 12)
        top, h2 = 6, max(10, Hp - 18)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.drawRect(QRectF(x0w - 1.5, top - 1.5, w2 + 2, h2 + 3))
        valid = doc.st.y[np.isfinite(doc.st.y)]
        vlo, vhi = (float(valid.min()) - 12, float(valid.max()) + 12) if valid.size else (0.0, float(H))

        def curve(x: float, yy: float) -> tuple[float, float]:
            return x0w + x / max(1, W - 1) * (w2 - 1), top + (vhi - yy) / (vhi - vlo) * h2

        if doc.prev_y is not None and self.view.view.show_prev:
            p.setPen(QPen(QColor(theme.PREV), 1))
            self._draw_curve(p, doc.prev_y, W, curve)
        p.setPen(QPen(QColor(theme.LINE), 1))
        self._draw_curve(p, displayed_line(doc.st.y, doc.st.src)[0], W, curve)
        p.setPen(QPen(QColor(theme.ALERT), 1))
        for x in np.flatnonzero(doc.alerts_mask()):
            cx, _ = curve(x, vlo)
            p.drawLine(QPointF(cx, top + h2 + 1), QPointF(cx, top + h2 + 4))
        cx, _ = curve(doc.cur_col, vlo)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx, top), QPointF(cx, top + h2))
        p.end()

    @staticmethod
    def _polylines(y: np.ndarray | None, W: int, map_fn) -> list[QPolygonF]:
        """有值的列连成的折线：每一段连续有值的列一条（传入的是 ``displayed_line`` 算好的线）。"""
        if y is None:
            return []
        step = max(1, W // 640)
        xs = np.arange(0, W, step, dtype=np.float64)
        ys = np.asarray(y[0:W:step], dtype=np.float64)
        ok = np.isfinite(ys)
        if not ok.any():
            return []
        d = np.diff(np.concatenate([[0], ok.view(np.int8), [0]]))
        return [QPolygonF([QPointF(*map_fn(float(xs[i]), float(ys[i]))) for i in range(a, b)])
                for a, b in zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist())]

    @classmethod
    def _draw_curve(cls, p: QPainter, y: np.ndarray | None, W: int, map_fn) -> None:
        """用当前画笔画整条曲线；只剩一列的那一段画成小圆点。"""
        polys = cls._polylines(y, W, map_fn)
        for poly in polys:
            if poly.size() > 1:
                p.drawPolyline(poly)
            elif len(polys) > 1:
                p.save()
                p.setBrush(p.pen().color())
                p.drawEllipse(poly[0], 1.5, 1.5)
                p.restore()

    # ---- 鼠标：单击或按住拖动，把主视图移到指的位置 ----

    def _label_at(self, px: float, py: float) -> tuple[float, float] | None:
        """缩略图上的像素 → 标注坐标；不在缩略图里返回 None。"""
        doc = self.get_doc()
        if doc is None:
            return None
        H, W = doc.img.shape
        w_thumb, sx, sy = thumb_metrics(self.width(), self.height(), W, H)
        if not (0 <= px < w_thumb and 0 <= py < self.height()):
            return None
        x = min(max(px / sx - 0.5, 0.0), float(W - 1))
        y = min(max(py / sy - 0.5, 0.0), float(H - 1))
        return x, y

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() != Qt.LeftButton:
            return
        pos = self._label_at(e.position().x(), e.position().y())
        if pos is None:
            return
        self._dragging = True
        self.jump_requested.emit(*pos)

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if not self._dragging or not (e.buttons() & Qt.LeftButton):
            return
        pos = self._label_at(e.position().x(), e.position().y())
        if pos is not None:
            self.jump_requested.emit(*pos)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        self._dragging = False
