# -*- coding: utf-8 -*-
"""主视图：图像 + 标注线的绘制，以及缩放、平移、框选、设点等全部鼠标键盘交互。

坐标约定：图像坐标 (x=列, y=行)，浮点；控件坐标是 Qt 逻辑像素。
图像和标注线用同一个变换（``img_to_widget``），所以任何缩放、任何平移下都严格重叠。
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..core.doc import ImageDoc
from ..core.edit import SRC_CUT, delete_point, displayed_line, drag_point, restore_invalid
from ..i18n import tr
from . import theme
from .geometry import (
    ZOOM_STEP, ViewState, anchored_center, clamp_zoom, visible_rect,
)

#: 左键按下后移动超过这个像素才算拖动框选，否则当作单击
DRAG_MIN_PX = 3

_LUT = {
    1: np.clip((np.arange(256) / 255.0) ** 0.5 * 255, 0, 255).astype(np.uint8),   # 提亮暗部
    2: np.clip((np.arange(256) / 255.0) ** 1.8 * 255, 0, 255).astype(np.uint8),   # 压暗亮部
}


def _runs(mask: np.ndarray, x0: int, x1: int) -> list[tuple[int, int]]:
    """mask 在 [x0, x1] 内为 True 的连续段 [(起, 止)]，止含。"""
    seg = np.asarray(mask[x0 : x1 + 1], dtype=bool)
    if not seg.any():
        return []
    d = np.diff(np.concatenate([[0], seg.view(np.int8), [0]]))
    starts = np.flatnonzero(d == 1) + x0
    ends = np.flatnonzero(d == -1) - 1 + x0
    return list(zip(starts.tolist(), ends.tolist()))


class StripeView(QWidget):
    """主视图。只认一个 ``doc``（`ImageDoc`）；改动了文档就发 ``doc_changed``。"""

    selection_changed = Signal()
    doc_changed = Signal()          # 标注被改（其他面板要刷新）
    col_moved = Signal(int)         # 当前列移动

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: ImageDoc | None = None
        self.view = ViewState()
        self.readonly = False       # 后台装载 / 保存期间：只能看，不能改
        self.hint = ""              # 左上角的一行提示（窗口层设置）
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._drag: dict = {}
        self._img_cache: dict[int, QImage] = {}
        self._thumb_cache: QImage | None = None
        self._zoom_inited = False
        self._cursor_img: tuple[float, float] | None = None     # 光标处的图像坐标

    # ---- 数据绑定 ----

    def set_doc(self, doc: ImageDoc | None) -> None:
        self.doc = doc
        self._img_cache.clear()
        self._thumb_cache = None
        self._zoom_inited = False
        if doc is not None and self.width() > 100 and self.height() > 100:
            self.fit()                           # 已经有尺寸就先适配；否则等第一次绘制
        self.update()

    def set_hint(self, text: str) -> None:
        self.hint = text
        self.update()

    # ---- 坐标变换（约定见 geometry.py：标注坐标 = 像素下标；显示时 +0.5 到像素中心）----

    def fit_zoom(self) -> float:
        if self.doc is None:
            return 1.0
        H, W = self.doc.img.shape
        return min(self.width() / W, self.height() / H)

    def zoom(self) -> float:
        return max(self.view.zoom, 1e-6)

    def cont_to_widget(self, xc: float, yc: float) -> tuple[float, float]:
        """图像连续坐标 → 控件坐标。画图像本身、选区边线用这个。"""
        z = self.zoom()
        return (self.width() / 2 + (xc - self.view.cx) * z,
                self.height() / 2 + (yc - self.view.cy) * z)

    def widget_to_cont(self, px: float, py: float) -> tuple[float, float]:
        z = self.zoom()
        return (self.view.cx + (px - self.width() / 2) / z,
                self.view.cy + (py - self.height() / 2) / z)

    def img_to_widget(self, x: float, y: float) -> tuple[float, float]:
        """标注坐标（像素下标）→ 控件坐标，落在该像素的正中。画标注线、控制点用这个。"""
        return self.cont_to_widget(x + 0.5, y + 0.5)

    def widget_to_img(self, px: float, py: float) -> tuple[float, float]:
        """控件坐标 → 标注坐标。鼠标操作得到的是列号 / 行号。"""
        xc, yc = self.widget_to_cont(px, py)
        return xc - 0.5, yc - 0.5

    # ---- 缩放 / 平移 ----

    def _clamp_view(self) -> None:
        """视图中心不跑出图像（最多留半个视口的余量）。"""
        if self.doc is None:
            return
        H, W = self.doc.img.shape
        hw, hh = self.width() / 2 / self.zoom(), self.height() / 2 / self.zoom()
        self.view.cx = float(np.clip(self.view.cx, min(0.0, W / 2), max(float(W), W - hw)))
        self.view.cy = float(np.clip(self.view.cy, min(0.0, H / 2), max(float(H), H - hh)))

    def fit(self) -> None:
        self.view.zoom = max(self.fit_zoom(), 1e-6)
        if self.doc is not None:
            H, W = self.doc.img.shape
            self.view.cx, self.view.cy = W / 2, H / 2
        self.view.at_fit = True
        self._zoom_inited = True
        self.update()

    def zoom_at(self, px: float, py: float, factor: float) -> None:
        """以控件坐标 (px, py) 为锚缩放 factor 倍：锚点底下的图像点不动。"""
        if self.doc is None:
            return
        xc, yc = self.widget_to_cont(px, py)
        z_old = self.zoom()
        z_new = clamp_zoom(z_old * factor, self.fit_zoom())
        if abs(z_new - z_old) < 1e-9:
            return
        self.view.cx, self.view.cy = anchored_center(
            self.view.cx, self.view.cy, xc, yc, z_old, z_new)
        self.view.zoom = z_new
        self.view.at_fit = False
        self._clamp_view()
        self.update()

    def set_zoom(self, z: float) -> None:
        """按给定的倍率缩放，锚点是光标所在处（没有光标就是视图中心）。"""
        z_old = self.zoom()
        z_new = clamp_zoom(z, self.fit_zoom())
        if abs(z_new - z_old) < 1e-9:
            return
        if self._cursor_img is not None:
            xc, yc = self._cursor_img[0] + 0.5, self._cursor_img[1] + 0.5
        else:
            xc, yc = self.view.cx, self.view.cy
        self.view.cx, self.view.cy = anchored_center(
            self.view.cx, self.view.cy, xc, yc, z_old, z_new)
        self.view.zoom = z_new
        self.view.at_fit = False
        self._clamp_view()
        self.update()

    def pan(self, dx_cols: float, dy_rows: float) -> None:
        self.view.cx += dx_cols
        self.view.cy += dy_rows
        self.view.at_fit = False
        self._clamp_view()
        self.update()

    def jump_to(self, col: float, row: float) -> None:
        """把视图中心移到标注坐标 (col, row) 所在像素的中心。"""
        self.view.cx, self.view.cy = float(col) + 0.5, float(row) + 0.5
        self.view.at_fit = False
        self._clamp_view()
        self.update()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        if self.doc is not None and self.view.at_fit:
            self.fit()
        else:
            self._clamp_view()

    # ---- 事件 ----

    def wheelEvent(self, e) -> None:  # noqa: N802
        d = 1 if e.angleDelta().y() > 0 else -1
        self.zoom_at(e.position().x(), e.position().y(), ZOOM_STEP ** d)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self.doc is None:
            return
        self.setFocus()
        px, py = e.position().x(), e.position().y()
        col, row = self.widget_to_img(px, py)
        col = int(np.clip(round(col), 0, self.doc.W - 1))
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        shift = bool(e.modifiers() & Qt.ShiftModifier)

        if e.button() == Qt.MiddleButton:
            if self.doc.selection is not None and not self.readonly:
                self._drag = {"kind": "span", "y0": row, "span_dy": 0.0}
            else:
                self._drag = {"kind": "pan", "last": (px, py)}
            return
        if self.readonly:
            return                                     # 后台在忙：只许平移、缩放
        if e.button() == Qt.LeftButton:
            if ctrl:
                near = self._pinned_near(col)
                if near is not None:
                    self._drag = {"kind": "point", "x": near, "last_row": row}
                else:
                    self.doc.set_point(col, self.doc.snap_value(col, row) if shift else row)
                    self.doc_changed.emit()
                    self._drag = {"kind": "point_new", "x": col, "last_row": row}
            else:
                self.doc.cur_col = col
                self.col_moved.emit(col)
                self._drag = {"kind": "select", "x0": col, "x0_px": px, "moved": False,
                              "before": self.doc.selection}
        elif e.button() == Qt.RightButton:
            if ctrl:
                self._drag = {"kind": "restore", "last_col": col, "pushed": False}
                self._paint(restore_invalid, col, col)
            else:
                near = self._pinned_near(col)
                if near is not None:
                    delete_point(self.doc.st, near)
                    self.doc.dirty = True
                    self.doc_changed.emit()
                else:
                    self._drag = {"kind": "invalid", "last_col": col, "first": None}
                    self._paint(_mark_invalid, col, col)
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.doc is None:
            return
        px, py = e.position().x(), e.position().y()
        col, row = self.widget_to_img(px, py)
        self._cursor_img = (col, row)
        col_i = int(np.clip(round(col), 0, self.doc.W - 1))
        kind = self._drag.get("kind")
        if kind == "select":
            d = self._drag
            if not d["moved"] and abs(px - d["x0_px"]) >= DRAG_MIN_PX:
                d["moved"] = True
            if d["moved"]:
                self.doc.selection = tuple(sorted((int(d["x0"]), col_i)))
                self.selection_changed.emit()
        elif kind == "pan":
            lx, ly = self._drag["last"]
            self.pan((lx - px) / self.zoom(), (ly - py) / self.zoom())
            self._drag["last"] = (px, py)
        elif kind == "span":
            dy = row - self._drag["y0"]
            if e.modifiers() & Qt.ShiftModifier:
                dy = round(dy * 5) / 5               # 0.2 px 步进
            self._drag["span_dy"] = dy
        elif kind == "point":
            dy = row - self._drag["last_row"]
            if dy:
                drag_point(self.doc.st, self._drag["x"], float(np.clip(dy, -50, 50)))
                self.doc.dirty = True
                self._drag["last_row"] = row
                self.doc_changed.emit()
        elif kind == "point_new":
            dy = row - self._drag["last_row"]
            if dy:
                x = self._drag["x"]
                self.doc.st.y[x] += float(np.clip(dy, -50, 50))
                self.doc.dirty = True
                self._drag["last_row"] = row
                self.doc_changed.emit()
        elif kind in ("invalid", "restore"):
            if col_i != self._drag["last_col"]:
                self._paint(_mark_invalid if kind == "invalid" else restore_invalid,
                            self._drag["last_col"], col_i)
                self._drag["last_col"] = col_i
                self.doc_changed.emit()
        elif col_i != self.doc.cur_col:
            self.doc.cur_col = col_i
            self.col_moved.emit(col_i)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        kind = self._drag.get("kind")
        if self.doc is not None:
            if kind == "span":
                dy = float(self._drag.get("span_dy", 0.0))
                if dy and self.doc.selection is not None:
                    self.doc.shift_sel(dy)
                    self.doc_changed.emit()
            elif kind == "select" and not self._drag["moved"]:
                self.doc.selection = self._drag["before"]   # 单击不改变选区
                self.selection_changed.emit()
        self._drag = {}
        self.update()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        step = max(40.0, 400.0 / self.zoom())
        key = e.key()
        if key == Qt.Key_Left:
            self.pan(-step, 0)
        elif key == Qt.Key_Right:
            self.pan(step, 0)
        elif key == Qt.Key_Up:
            self.pan(0, -step)
        elif key == Qt.Key_Down:
            self.pan(0, step)
        elif key == Qt.Key_0:
            self.fit()
        else:
            e.ignore()
            return
        e.accept()

    # ---- 右键刷无效 / 恢复：一次拖动只占一步撤销 ----

    def _paint(self, fn, c0: int, c1: int) -> None:
        st = self.doc.st
        m = np.zeros(self.doc.W, dtype=bool)
        m[min(c0, c1):max(c0, c1) + 1] = True
        if self._drag["kind"] == "invalid":
            if self._drag["first"] is None:
                st.push_undo()
                self._drag["first"] = m.copy()
            else:
                m &= ~self._drag["first"] & (st.src != SRC_CUT)     # 这一笔里还没删到的列（包括没有值的空列）
                if not m.any():
                    return
                self._drag["first"] |= m
            _mark_invalid(st, m)
        else:
            if not self._drag.get("pushed"):
                st.push_undo()
                self._drag["pushed"] = True
            restore_invalid(st, m)
        self.doc.dirty = True

    def _pinned_near(self, col: int) -> int | None:
        for d in (0, -1, 1, -2, 2):
            x = int(np.clip(col + d, 0, self.doc.W - 1))
            if self.doc.st.pinned[x]:
                return x
        return None

    # ---- 绘制 ----

    def _qimage(self) -> QImage:
        """当前亮度显示模式下的整幅图（按模式缓存）。"""
        mode = self.view.bright
        if mode not in self._img_cache:
            img = self.doc.img if mode == 0 else _LUT[mode][self.doc.img]
            h, w = img.shape
            self._img_cache[mode] = QImage(img.data, w, h, w, QImage.Format_Grayscale8).copy()
        return self._img_cache[mode]

    def thumb(self) -> QImage:
        """整图缩略图（宽 320），概览面板用；每张图只算一次。"""
        if self._thumb_cache is None and self.doc is not None:
            q = self._qimage()
            tw = min(320, q.width())
            th = max(1, round(q.height() * tw / q.width()))
            self._thumb_cache = q.scaled(tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        return self._thumb_cache

    def set_brightness(self, mode: int) -> None:
        self.view.bright = int(mode) % 3
        self._img_cache.clear()
        self._thumb_cache = None
        self.update()

    def paintEvent(self, e) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        doc = self.doc
        if doc is None:
            p.end()
            return
        if not self._zoom_inited:
            self.fit()
        v = self.view
        z = self.zoom()
        W, H = doc.W, doc.H
        ix0, iy0, ix1, iy1 = visible_rect(v, self.width(), self.height())

        # ---- 图像：只画视口里可见的那一块，按倍率缩放到对应的目标矩形 ----
        sx0, sy0 = max(0, int(np.floor(ix0))), max(0, int(np.floor(iy0)))
        sx1, sy1 = min(W, int(np.ceil(ix1))), min(H, int(np.ceil(iy1)))
        if sx1 > sx0 and sy1 > sy0:
            tx0, ty0 = self.cont_to_widget(float(sx0), float(sy0))
            tx1, ty1 = self.cont_to_widget(float(sx1), float(sy1))
            p.setRenderHint(QPainter.SmoothPixmapTransform, z < 1.0)
            p.drawImage(QRectF(tx0, ty0, tx1 - tx0, ty1 - ty0), self._qimage(),
                        QRectF(float(sx0), float(sy0), float(sx1 - sx0), float(sy1 - sy0)))

        p.setRenderHint(QPainter.Antialiasing, True)

        # ---- 顶部刻度：无效段（红）、告警列（琥珀）。列 a..b 占连续坐标 [a, b+1) ----
        xa, _ = self.widget_to_img(0.0, 0.0)
        xb, _ = self.widget_to_img(float(self.width()), 0.0)
        vx0, vx1 = max(0, int(np.floor(xa)) - 1), min(W - 1, int(np.ceil(xb)) + 1)

        def span_rect(a: int, b: int, y0: float, h: float) -> QRectF:
            x0, _ = self.cont_to_widget(float(a), 0.0)
            x1, _ = self.cont_to_widget(float(b) + 1.0, 0.0)
            return QRectF(x0, y0, x1 - x0, h)

        for a, b in _runs(~np.isfinite(doc.st.y), vx0, vx1):
            p.fillRect(span_rect(a, b, 0.0, 4.0), QColor(theme.BAD))
        for a, b in _runs(doc.alerts_mask(), vx0, vx1):
            p.fillRect(span_rect(a, b, 6.0, 3.0), QColor(theme.ALERT))

        # ---- 选区：列 sa..sb，占连续坐标 [sa, sb+1) ----
        if doc.selection is not None:
            sa, sb = doc.selection
            p.fillRect(span_rect(sa, sb, 0.0, float(self.height())), QColor(0x26, 0x4F, 0x78, 70))
            p.setPen(QPen(QColor(theme.SEL_FILL), 1))
            r = span_rect(sa, sb, 0.0, float(self.height()))
            p.drawLine(QPointF(r.left(), 0), QPointF(r.left(), self.height()))
            p.drawLine(QPointF(r.right(), 0), QPointF(r.right(), self.height()))

        # ---- 参考线（默认都不显示）----
        if v.show_old and doc.old_y is not None:
            self._draw_poly(p, doc.old_y, QColor(theme.OLD), 1, dashed=True)
        if v.show_alt:
            self._draw_poly(p, doc.alt_defs.get("band"), QColor(theme.BAND), 1)
            self._draw_poly(p, doc.alt_defs.get("ridge"), QColor(theme.RIDGE), 1)
        if v.show_prev and doc.prev_y is not None:
            self._draw_poly(p, doc.prev_y, QColor(theme.PREV), 1, dashed=True)

        # ---- 当前标注线（拖动选区时画平移后的虚影）----
        ys = doc.st.y
        dy = self._drag.get("span_dy", 0.0) if self._drag.get("kind") == "span" else 0.0
        if dy and doc.selection is not None:
            ys = ys.copy()
            ys[doc.selection[0]:doc.selection[1] + 1] += dy
        # 显示的线就是标注：画出来的这条线就是保存时写进文件的那条
        y_line, _ = displayed_line(ys, doc.st.src)
        self._draw_line(p, y_line, QColor(theme.LINE), 2)

        # ---- 控制点 ----
        p.setPen(QPen(QColor(theme.PIN), 1))
        for x in np.flatnonzero(doc.st.pinned):
            if np.isfinite(doc.st.y[x]):
                px, py = self.img_to_widget(int(x), float(doc.st.y[x]))
                p.drawEllipse(QPointF(px, py), 3.5, 3.5)

        # ---- 当前列竖线 ----
        cx, _ = self.img_to_widget(doc.cur_col, 0)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx, 0), QPointF(cx, self.height()))

        # ---- 角标：只留一行 ----
        yv = doc.st.y[doc.cur_col]
        p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
        p.drawText(8, self.height() - 8,
                   f"x {doc.cur_col}   y {yv:.2f}   {z:.2f}x" if np.isfinite(yv)
                   else f"x {doc.cur_col}   y --   {z:.2f}x")
        if self.hint:
            p.setPen(QPen(QColor(theme.ALERT), 1))
            p.drawText(8, 18, self.hint)
        if self.readonly:
            p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
            p.drawText(self.width() - 8, 18, tr("status_busy"))
        p.end()

    def _draw_poly(self, p: QPainter, y: np.ndarray | None, color: QColor, width: int,
                   dashed: bool = False) -> None:
        if y is None:
            return
        xa, _ = self.widget_to_img(0.0, 0.0)
        xb, _ = self.widget_to_img(float(self.width()), 0.0)
        x0 = max(0, int(np.floor(xa)) - 1)
        x1 = min(self.doc.W - 1, int(np.ceil(xb)) + 1)
        xs = np.arange(x0, x1 + 1, dtype=np.float64)
        ys = np.asarray(y[x0:x1 + 1], dtype=np.float64)
        ok = np.isfinite(ys)
        if ok.sum() < 2:
            return
        z = self.zoom()
        w2, h2 = self.width() / 2, self.height() / 2
        pts = QPolygonF([QPointF(float(a), float(b)) for a, b in zip(
            w2 + (xs[ok] + 0.5 - self.view.cx) * z, h2 + (ys[ok] + 0.5 - self.view.cy) * z)])
        pen = QPen(color, width)
        if dashed:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawPolyline(pts)

    def _draw_line(self, p: QPainter, y: np.ndarray, color: QColor, width: int) -> None:
        """画当前的标注线——就是保存时写入的那条线（``displayed_line`` 算好的）：
        连续有值的列各成一条折线，人删掉的地方断开；只剩一列的画成圆点。"""
        xa, _ = self.widget_to_img(0.0, 0.0)
        xb, _ = self.widget_to_img(float(self.width()), 0.0)
        x0 = max(0, int(np.floor(xa)) - 1)
        x1 = min(self.doc.W - 1, int(np.ceil(xb)) + 1)
        xs = np.arange(x0, x1 + 1, dtype=np.float64)
        ys = np.asarray(y[x0:x1 + 1], dtype=np.float64)
        z = self.zoom()
        w2, h2 = self.width() / 2, self.height() / 2
        p.setPen(QPen(color, width))
        for a, b in _runs(np.isfinite(ys), 0, int(xs.size) - 1):
            pts = QPolygonF([QPointF(float(u), float(v)) for u, v in zip(
                w2 + (xs[a:b + 1] + 0.5 - self.view.cx) * z, h2 + (ys[a:b + 1] + 0.5 - self.view.cy) * z)])
            if b > a:
                p.drawPolyline(pts)
            else:
                p.save()
                p.setBrush(color)
                p.drawEllipse(pts[0], float(width), float(width))
                p.restore()


def _mark_invalid(st, m: np.ndarray) -> None:
    """把掩码 m 内的线删掉（记住原值以便恢复）。"""
    st.y_prev[m] = st.y[m]
    st.y[m] = np.nan
    st.y_auto[m] = np.nan
    st.src[m] = SRC_CUT
    st.pinned[m] = False
