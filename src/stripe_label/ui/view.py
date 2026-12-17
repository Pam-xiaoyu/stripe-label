# -*- coding: utf-8 -*-
"""主视图：绘制 + 缩放/平移/框选/设点等全部鼠标键盘交互。

坐标约定：图像坐标 (x=列, y=行)，浮点；控件坐标是 Qt 逻辑像素。
缩放以光标为锚点（`anchored_center` 纯函数，有单测）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core.edit import SRC_INVALID, set_point
from ..core.doc import ImageDoc
from ..i18n import tr
from . import theme

ZOOM_MIN_FACTOR = 1.0        # 最小缩放 = 整图适配（动态算）
ZOOM_MAX = 32.0
ZOOM_STEP = 1.25             # 每格滚轮的倍率


def anchored_center(cx: float, cy: float, col: float, row: float,
                    z_old: float, z_new: float) -> tuple[float, float]:
    """缩放后保持 (col, row) 处的图像点不动的视图中心（纯函数，有单测）。"""
    k = float(z_old) / float(z_new)
    return float(col + (cx - col) * k), float(row + (cy - row) * k)


@dataclass
class ViewState:
    zoom: float = 6.0
    cx: float = 0.0            # 视图中心（图像列）
    cy: float = 0.0
    bright: int = 0            # 0 原始 / 1 提暗 / 2 压亮
    show_old: bool = False
    show_alt: bool = False
    show_grid: bool = False
    show_prev: bool = True     # 上一帧的线（灰色虚线）


class StripeView(QWidget):
    """主视图。依赖外层注入的 `doc` 与回调（设点后刷新、告警跳转等在窗口层做）。"""

    selection_changed = Signal()
    doc_changed = Signal()          # 标注被改（刷新其他面板）
    col_moved = Signal(int)         # 当前列移动

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: ImageDoc | None = None
        self.view = ViewState()
        self.setMinimumSize(400, 300)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._drag: dict = {}
        self._img_cache: dict[int, QImage] = {}
        self._thumb_cache: QImage | None = None
        self._cursor_img: tuple[float, float] | None = None   # 光标处图像坐标
        self._zoom_inited = False

    # ---- 数据绑定 ----

    def set_doc(self, doc: ImageDoc | None) -> None:
        self.doc = doc
        self._img_cache.clear()
        self._thumb_cache = None
        self._zoom_inited = False
        if doc is not None:
            vcols = doc.st.valid_cols()
            H, W = doc.img.shape
            doc.view = self.view              # 共享同一个 ViewState 数据（StripeView.view 即 ViewState）
            if vcols.size:
                self.view.cx = float(np.clip(np.median(vcols), 0, W - 1))
                self.view.cy = float(np.clip(np.median(doc.st.y[vcols]), 0, H - 1))
            else:
                self.view.cx, self.view.cy = W / 2, H / 2
            if self.isVisible():
                self.fit()                    # 换图后重置为"整图适配"，避免沿用上一张的缩放
        self.update()

    # ---- 坐标变换 ----

    def fit_zoom(self) -> float:
        if self.doc is None:
            return 1.0
        H, W = self.doc.img.shape
        return min(self.width() / W, self.height() / H)

    def zoom(self) -> float:
        return max(self.view.zoom, 1e-6)

    def widget_to_img(self, px: float, py: float) -> tuple[float, float]:
        w2 = self.width() / 2
        h2 = self.height() / 2
        return (self.view.cx + (px - w2) / self.zoom(),
                self.view.cy + (py - h2) / self.zoom())

    def img_to_widget(self, x: float, y: float) -> tuple[float, float]:
        w2 = self.width() / 2
        h2 = self.height() / 2
        return (w2 + (x - self.view.cx) * self.zoom(),
                h2 + (y - self.view.cy) * self.zoom())

    # ---- 缩放 / 平移 ----

    def zoom_at(self, px: float, py: float, factor: float) -> None:
        """以控件坐标 (px, py) 为锚缩放 factor 倍。"""
        col, row = self.widget_to_img(px, py)
        z_old = self.zoom()
        z_new = float(np.clip(z_old * factor, max(self.fit_zoom(), 1e-6), ZOOM_MAX))
        if abs(z_new - z_old) < 1e-9:
            return
        self.view.cx, self.view.cy = anchored_center(
            self.view.cx, self.view.cy, col, row, z_old, z_new)
        self.view.zoom = z_new
        self.update()

    def pan(self, dx_cols: float, dy_rows: float) -> None:
        self.view.cx += dx_cols
        self.view.cy += dy_rows
        self._clamp_view()
        self.update()

    def _clamp_view(self) -> None:
        """视图中心不跑出图像（最多留半个视口的余量），避免"图丢了"。"""
        if self.doc is None:
            return
        H, W = self.doc.img.shape
        hw = self.width() / 2 / self.zoom()
        hh = self.height() / 2 / self.zoom()
        self.view.cx = float(np.clip(self.view.cx, min(0.0, W / 2), max(float(W), W - hw)))
        self.view.cy = float(np.clip(self.view.cy, min(0.0, H / 2), max(float(H), H - hh)))

    def fit(self) -> None:
        self.view.zoom = max(self.fit_zoom(), 1e-6)
        if self.doc is not None:
            H, W = self.doc.img.shape
            self.view.cx, self.view.cy = W / 2, H / 2
        self.update()

    def refresh_fit(self) -> None:
        """首次真尺寸或窗口尺寸变化：还在"适配"档（或更小）就重算缩放，保证整图可见。"""
        if self.doc is None or self.width() <= 0 or self.height() <= 0:
            return
        fit = self.fit_zoom()
        if not self._zoom_inited or self.view.zoom < fit:
            self.view.zoom = max(fit, 1e-6)
            self._zoom_inited = True
            self._clamp_view()
            self.update()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._zoom_inited = False
        self.refresh_fit()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self.fit()

    def set_zoom_preset(self, z: float) -> None:
        if self._cursor_img is None:
            cx, cy = self.view.cx, self.view.cy
        else:
            cx, cy = self._cursor_img
        z_old = self.zoom()
        z_new = float(np.clip(z, max(self.fit_zoom(), 1e-6), ZOOM_MAX))
        self.view.cx, self.view.cy = anchored_center(self.view.cx, self.view.cy, cx, cy, z_old, z_new)
        self.view.zoom = z_new
        self._clamp_view()
        self.update()

    # ---- 事件 ----

    def wheelEvent(self, e) -> None:  # noqa: N802
        d = 1 if e.angleDelta().y() > 0 else -1
        self.zoom_at(e.position().x(), e.position().y(), ZOOM_STEP ** d)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if self.doc is None:
            return
        col, row = self.widget_to_img(e.position().x(), e.position().y())
        col = int(np.clip(round(col), 0, self.doc.W - 1))
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        self.setFocus()
        if e.button() == Qt.LeftButton:
            if ctrl:
                near = self._pinned_near(col)
                if near is not None:
                    self._drag = {"kind": "point", "x": near, "last_row": row}
                else:
                    v = self.doc.snap_value(col, row) if shift else row
                    self.doc.set_point(col, v)
                    self.doc_changed.emit()
                    self._drag = {"kind": "point_new", "x": col, "last_row": row}
            else:
                self.doc.cur_col = col
                self.col_moved.emit(col)
                self._drag = {"kind": "select", "x0": col}
        elif e.button() == Qt.MiddleButton:
            if self.doc.selection is not None:
                self._drag = {"kind": "span", "y0": row, "span_dy": 0.0}
            else:
                self._drag = {"kind": "pan", "last": (e.position().x(), e.position().y())}
        elif e.button() == Qt.RightButton:
            if ctrl:
                self._drag = {"kind": "restore", "last_col": col, "pushed": False}
                self._restore_paint(col, col)
            else:
                near = self._pinned_near(col)
                if near is not None:
                    from ..core.edit import delete_point

                    delete_point(self.doc.st, near)
                    self.doc.dirty = True
                    self.doc_changed.emit()
                    self._drag = {}
                else:
                    self._drag = {"kind": "invalid", "last_col": col, "pushed": False, "first": None}
                    self._invalid_paint(col, col)
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.doc is None:
            return
        col, row = self.widget_to_img(e.position().x(), e.position().y())
        self._cursor_img = (col, row)
        col_i = int(np.clip(round(col), 0, self.doc.W - 1))
        kind = self._drag.get("kind")
        if kind == "select":
            a, b = sorted((int(self._drag["x0"]), col_i))
            self.doc.selection = (a, b)
            self.selection_changed.emit()
        elif kind == "pan":
            lx, ly = self._drag["last"]
            self.view.cx -= (e.position().x() - lx) / self.zoom()
            self.view.cy -= (e.position().y() - ly) / self.zoom()
            self._drag["last"] = (e.position().x(), e.position().y())
        elif kind == "span":
            dy = row - self._drag["y0"]
            if e.modifiers() & Qt.ShiftModifier:
                dy = round(dy * 5) / 5
            self._drag["span_dy"] = dy
        elif kind == "point":
            dy = row - self._drag["last_row"]
            if dy:
                from ..core.edit import drag_point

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
        elif kind == "invalid":
            if col_i != self._drag["last_col"]:
                self._invalid_paint(self._drag["last_col"], col_i)
                self._drag["last_col"] = col_i
                self.doc_changed.emit()
        elif kind == "restore":
            if col_i != self._drag["last_col"]:
                self._restore_paint(self._drag["last_col"], col_i)
                self._drag["last_col"] = col_i
                self.doc_changed.emit()
        else:
            if col_i != self.doc.cur_col:
                self.doc.cur_col = col_i
                self.col_moved.emit(col_i)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        kind = self._drag.get("kind")
        if kind == "span":
            dy = float(self._drag.get("span_dy", 0.0))
            if dy and self.doc is not None and self.doc.selection is not None:
                self.doc.shift_sel(dy)
                self.doc_changed.emit()
        elif kind == "select":
            # 单击（没拖动）时 drag 里只留 x0：选区保持不变
            pass
        self._drag = {}
        self.update()

    def keyPressEvent(self, e):  # noqa: N802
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
        else:
            e.ignore()
            return
        e.accept()

    # ---- 无效/恢复刷（一次撤销；增量合并到同一掩码）----

    def _invalid_paint(self, c0: int, c1: int) -> None:
        st = self.doc.st
        m = np.zeros(self.doc.W, dtype=bool)
        m[min(c0, c1):max(c0, c1) + 1] = True
        if not self._drag.get("pushed"):
            st.push_undo()
            self._drag["pushed"] = True
            self._drag["first"] = m.copy()
        else:
            m &= ~self._drag["first"] & np.isfinite(st.y)
            if not m.any():
                return
            self._drag["first"] = self._drag["first"] | m
        st.y_prev[m] = st.y[m]
        st.y[m] = np.nan
        st.y_auto[m] = np.nan
        st.src[m] = SRC_INVALID
        st.pinned[m] = False
        self.doc.dirty = True

    def _restore_paint(self, c0: int, c1: int) -> None:
        from ..core.edit import restore_invalid

        m = np.zeros(self.doc.W, dtype=bool)
        m[min(c0, c1):max(c0, c1) + 1] = True
        if not self._drag.get("pushed"):
            self.doc.st.push_undo()
            self._drag["pushed"] = True
        restore_invalid(self.doc.st, m)
        self.doc.dirty = True

    def _pinned_near(self, col: int) -> int | None:
        for d in (0, -1, 1, -2, 2):
            x = int(np.clip(col + d, 0, self.doc.W - 1))
            if self.doc.st.pinned[x]:
                return x
        return None

    # ---- 绘制 ----

    def _thumb(self) -> QImage:
        """整图缩略图（固定 320 宽），概览面板用；按图缓存。"""
        if self._thumb_cache is None and self.doc is not None:
            img = self.doc.img
            h, w = img.shape
            th = QImage(img.data, w, h, w, QImage.Format_Grayscale8).copy()
            tw = min(320, w)
            self._thumb_cache = th.scaled(tw, max(1, int(round(th.height() * tw / w))),
                                          Qt.KeepAspectRatio, Qt.SmoothTransformation)
        return self._thumb_cache

    def _qimage(self) -> QImage:
        mode = self.view.bright
        if mode not in self._img_cache:
            img = self.doc.img
            if mode == 1:
                lut = np.clip((np.arange(256) / 255.0) ** 0.5 * 255, 0, 255).astype(np.uint8)
                img = lut[img]
            elif mode == 2:
                lut = np.clip((np.arange(256) / 255.0) ** 1.8 * 255, 0, 255).astype(np.uint8)
                img = lut[img]
            h, w = img.shape
            q = QImage(img.data, w, h, w, QImage.Format_Grayscale8)
            self._img_cache[mode] = q.copy()
        return self._img_cache[mode]

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG))
        if self.doc is None:
            p.end()
            return
        doc, v = self.doc, self.view
        z = self.zoom()
        W, H = doc.W, doc.H
        if not self._zoom_inited and self.width() > 100:      # 首次真实尺寸：适配
            v.zoom = min(max(self.fit_zoom() * 1.5, self.fit_zoom()), ZOOM_MAX)
            self._zoom_inited = True

        # 图像：只画视口可见的源矩形（放大后省掉大量无用的缩放绘制）
        qimg = self._qimage()
        cx0, cy0 = self.widget_to_img(0.0, 0.0)
        cx1, cy1 = self.widget_to_img(float(self.width()), float(self.height()))
        sx0 = int(np.clip(np.floor(cx0), 0, W))
        sy0 = int(np.clip(np.floor(cy0), 0, H))
        sx1 = int(np.clip(np.ceil(cx1), 0, W))
        sy1 = int(np.clip(np.ceil(cy1), 0, H))
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if sx1 > sx0 and sy1 > sy0:
            dx, dy = self.img_to_widget(float(sx0), float(sy0))
            p.drawImage(QPointF(dx, dy), qimg, QRectF(float(sx0), float(sy0),
                                                       float(sx1 - sx0), float(sy1 - sy0)))
        p.restore()

        def wpt(x: float, y: float) -> QPointF:
            return QPointF(*self.img_to_widget(x, y))

        # 网格（放大时）
        if v.show_grid and z >= 6:
            p.setPen(QPen(QColor(theme.GRID), 1))
            x0 = int(np.floor(v.cx - self.width() / 2 / z))
            for gx in range(x0 - x0 % 10, x0 + int(self.width() / z) + 10, 10):
                pt = wpt(gx, 0)
                p.drawLine(pt, QPointF(pt.x(), self.height()))
            y0 = int(np.floor(v.cy - self.height() / 2 / z))
            for gy in range(y0 - y0 % 10, y0 + int(self.height() / z) + 10, 10):
                pt = wpt(0, gy)
                p.drawLine(QPointF(0, pt.y()), QPointF(self.width(), pt.y()))

        # 无效段：顶部红条；告警：琥珀点
        am = doc.alerts_mask()
        bad_c = QColor(theme.BAD)
        alr_c = QColor(theme.ALERT)
        for x in range(max(0, int(v.cx - self.width() / 2 / z) - 1),
                       min(W, int(v.cx + self.width() / 2 / z) + 2)):
            px, py_top = self.img_to_widget(x, 0)
            if doc.st.src[x] == SRC_INVALID:
                p.fillRect(int(px), 0, max(1, int(z)), 4, bad_c)
            if am[x]:
                p.fillRect(int(px), 6, max(1, int(z)), 3, alr_c)

        # 选区（半透明蓝）
        if doc.selection is not None:
            sa, sb = doc.selection
            x1, _ = self.img_to_widget(sa, 0)
            x2, _ = self.img_to_widget(sb + 1, 0)
            p.fillRect(int(min(x1, x2)), 0, abs(int(x2 - x1)), self.height(),
                       QColor(0x26, 0x4f, 0x78, 70))
            p.setPen(QPen(QColor(theme.SEL_FILL), 1))
            for xx in (x1, x2):
                p.drawLine(QPointF(xx, 0), QPointF(xx, self.height()))

        # 参照 / 参考线
        if v.show_old and doc.old_y is not None:
            self._draw_poly(p, doc.old_y, QColor(theme.OLD), 1, dash=True)
        if v.show_alt:
            for name, col_hex in (("band", "#e0a050"), ("ridge", "#c060c0")):
                arr = doc.alt_defs.get(name)
                if arr is not None:
                    self._draw_poly(p, arr, QColor(col_hex), 1)

        # 当前线（span 拖动时画虚影）
        ys = doc.st.y
        if kind_span_dy := (self._drag.get("span_dy", 0.0) if self._drag.get("kind") == "span" else 0.0):
            ys = ys.copy()
            sel = np.zeros(doc.W, dtype=bool)
            sel[doc.selection[0]:doc.selection[1] + 1] = True
            ys[sel] += kind_span_dy
        self._draw_poly(p, ys, QColor(theme.LINE), 2)
        if v.show_prev and doc.prev_y is not None:
            self._draw_poly(p, doc.prev_y, QColor(theme.PREV), 1, dash=True)

        # 控制点
        p.setPen(QPen(QColor(theme.PIN), 1))
        for x in np.flatnonzero(doc.st.pinned):
            if not np.isfinite(doc.st.y[x]):
                continue
            px, py = self.img_to_widget(x, doc.st.y[x])
            p.drawRect(int(px - 3), int(py - 3), 6, 6)

        # 当前列竖线 + 角标
        cx_px, _ = self.img_to_widget(doc.cur_col, 0)
        p.setPen(QPen(QColor(theme.CURSOR), 1))
        p.drawLine(QPointF(cx_px, 0), QPointF(cx_px, self.height()))

        p.setPen(QPen(QColor(theme.TEXT_DIM), 1))
        yv = doc.st.y[doc.cur_col]
        pos = tr("view_pos", x=doc.cur_col,
                 y=f"{yv:.2f}" if np.isfinite(yv) else "--", z=f"{z:.1f}")
        p.drawText(8, self.height() - 8, pos)
        if doc.status and doc.status != "saved":
            p.setPen(QPen(QColor(theme.ALERT), 1))
            p.drawText(8, 18, doc.status[:100])
        p.end()

    def _draw_poly(self, p: QPainter, y: np.ndarray, color: QColor, width: int,
                   dash: bool = False) -> None:
        z = self.zoom()
        x0 = max(0, int(self.view.cx - self.width() / 2 / z) - 1)
        x1 = min(self.doc.W - 1, int(self.view.cx + self.width() / 2 / z) + 1)
        pts = []
        for x in range(x0, x1 + 1):
            v = y[x]
            if np.isfinite(v):
                pts.append(QPointF(*self.img_to_widget(x, float(v))))
        if len(pts) < 2:
            return
        pen = QPen(color, width)
        if dash:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawPolyline(pts)
