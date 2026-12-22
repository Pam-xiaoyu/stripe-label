"""主视图（离屏渲染）：标注线必须压在图像的条纹上——任何缩放、任何平移。

直接量渲染出来的截图像素：绿色标注线的中心行、白色亮带的中心行，两者都要落在
"按坐标变换算出来的位置"上。这是"标注线和图像不重叠"那个 bug 的回归测试。
"""

from __future__ import annotations

import numpy as np
import pytest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from stripe_label.core.doc import open_document
from stripe_label.core.project import scan_images
from stripe_label.ui import theme
from stripe_label.ui.geometry import anchored_center, clamp_zoom, visible_rect
from stripe_label.ui.view import StripeView

from tests.helpers import make_project, synthetic_scene


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))


def _render(view: StripeView) -> np.ndarray:
    """把控件画到一张图上，返回 [高, 宽, 3] 的 RGB 数组。"""
    img = view.grab().toImage().convertToFormat(QImage_FormatRGB32())
    arr = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4)
    return arr[:, :, :3][:, :, ::-1].copy()


def QImage_FormatRGB32():
    from PySide6.QtGui import QImage

    return QImage.Format_RGB32


def _centers(arr: np.ndarray, view: StripeView, x: float, y: float) -> tuple[float, float, float]:
    """渲染图里第 x 列：标注线中心行、亮带中心行（亮度加权重心）、期望行。"""
    wx, wy = view.img_to_widget(x, y)
    col = arr[:, int(round(wx)), :].astype(float)
    r, g, b = col[:, 0], col[:, 1], col[:, 2]
    rows = np.arange(col.shape[0])
    line = (g - r > 30) & (g - b > 8)                      # 绿线（含抗锯齿的过渡色）
    assert line.any(), "没画标注线"
    c_line = float(rows[line].mean())

    # 亮带重心：被绿线盖住的行用上下最近的亮行线性插值补上，再按亮度加权
    z = view.zoom()
    win = (rows >= wy - 6 * z - 6) & (rows <= wy + 6 * z + 6)
    w = np.clip(np.maximum(np.maximum(r, g), b) - 60.0, 0.0, None)
    covered = line | (np.abs(rows - c_line) <= 1.5)
    use = win & ~covered
    w_int = np.interp(rows, rows[use], w[use])              # 窗口外、被盖住的行都插值
    w_final = np.where(win, np.where(covered, w_int, w), 0.0)
    c_bright = float((w_final * rows).sum() / w_final.sum())
    return c_line, c_bright, float(wy)


@pytest.fixture()
def scene(qapp, tmp_path):
    proj = make_project(tmp_path, n=1)
    imgs = scan_images(proj)
    doc = open_document(proj, imgs[0], 0, imgs)
    # 把标注线精确放到合成条纹的真值上：这里测的是"画得对不对"，不是算法准不准
    doc.st.y[:] = synthetic_scene(seed=0)[1]
    doc.refresh_quality()
    view = StripeView()
    view.resize(900, 560)
    view.set_doc(doc)
    return view, doc


# 避开辉光柱（438–442）、暗段（600–631）和飞溅亮斑所在列
COLUMNS = [60, 250, 400, 470, 500, 520, 540, 560, 650, 790]


@pytest.mark.parametrize("zoom,dx,dy", [
    (None, 0.0, 0.0),          # 整图适配
    (2.0, 37.3, 12.1),
    (6.0, 100.7, 5.2),
    (0.9, -200.5, 20.0),
])
def test_label_line_overlaps_stripe_at_any_zoom(scene, zoom, dx, dy):
    view, doc = scene
    view.show()
    view._zoom_inited = True
    if zoom is None:
        view.fit()
    else:
        view.view.zoom = zoom
        view.view.cx = doc.W / 2 + dx
        view.view.cy = doc.H / 2 + dy
        view.view.at_fit = False
    QApplication_instance().processEvents()
    arr = _render(view)
    checked = 0
    for x in COLUMNS:
        wx, wy = view.img_to_widget(x, doc.st.y[x])
        if not (2 < wx < view.width() - 2 and 2 < wy < view.height() - 2):
            continue                                           # 平移后这一列不在视口里
        c_line, c_bright, want = _centers(arr, view, x, doc.st.y[x])
        assert abs(c_line - want) <= 1.5, f"列 {x} 标注线中心 {c_line:.1f} ≠ 期望 {want:.1f}"
        assert abs(c_bright - want) <= 1.5, f"列 {x} 亮带中心 {c_bright:.1f} ≠ 标注线 {want:.1f}"
        checked += 1
    assert checked >= 4                                       # 每种缩放至少量到 4 列


def QApplication_instance():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()


def test_zoom_at_cursor_keeps_point_under_cursor(scene):
    view, doc = scene
    view.fit()
    px, py = 300.0, 200.0
    before = view.widget_to_img(px, py)
    for _ in range(6):
        view.zoom_at(px, py, 1.25)
    after = view.widget_to_img(px, py)
    assert after == pytest.approx(before, abs=1e-6)
    assert view.zoom() > 2.0


def test_brightness_modes_render(scene):
    view, _doc = scene
    for mode in range(3):
        view.set_brightness(mode)
        assert _render(view).shape == (560, 900, 3)


def _mouse(view: StripeView, kind: QEvent.Type, pos: tuple[float, float], button, modifier=Qt.NoModifier):
    local = QPointF(*pos)
    e = QMouseEvent(kind, local, view.mapToGlobal(QPoint(int(pos[0]), int(pos[1]))),
                    button, button, modifier)
    if kind == QEvent.MouseButtonPress:
        view.mousePressEvent(e)
    elif kind == QEvent.MouseButtonRelease:
        view.mouseReleaseEvent(e)
    else:
        view.mouseMoveEvent(e)


def test_click_keeps_selection_but_drag_selects(scene):
    view, doc = scene
    view.fit()
    view.doc.selection = (10, 20)
    a = view.img_to_widget(300.0, 150.0)
    b = view.img_to_widget(320.0, 150.0)
    _mouse(view, QEvent.MouseButtonPress, a, Qt.LeftButton)
    _mouse(view, QEvent.MouseButtonRelease, a, Qt.LeftButton)          # 原地单击
    assert doc.selection == (10, 20)                                    # 单击不改选区
    _mouse(view, QEvent.MouseButtonPress, a, Qt.LeftButton)
    _mouse(view, QEvent.MouseMove, b, Qt.LeftButton)                     # 拖 20 列
    _mouse(view, QEvent.MouseButtonRelease, b, Qt.LeftButton)
    assert doc.selection is not None
    assert doc.selection[1] - doc.selection[0] >= 18                    # 框选生效


def test_readonly_view_ignores_edits(scene):
    view, doc = scene
    view.fit()
    view.readonly = True
    pos = view.img_to_widget(300.0, float(doc.st.y[300]) + 3.0)
    _mouse(view, QEvent.MouseButtonPress, pos, Qt.LeftButton, Qt.ControlModifier)
    _mouse(view, QEvent.MouseButtonRelease, pos, Qt.LeftButton, Qt.ControlModifier)
    assert not doc.st.pinned.any() and not doc.dirty
    # 中键平移仍然可以
    _mouse(view, QEvent.MouseButtonPress, pos, Qt.MiddleButton)
    _mouse(view, QEvent.MouseMove, (pos[0] + 20, pos[1]), Qt.MiddleButton)
    _mouse(view, QEvent.MouseButtonRelease, (pos[0] + 20, pos[1]), Qt.MiddleButton)
    assert not doc.dirty


def test_geometry_helpers():
    cx, cy = anchored_center(500.0, 300.0, 520.0, 280.0, 4.0, 6.0)
    # 缩放后光标下的图像点：新中心 + 偏移 / 新倍率
    assert cx + (520.0 - 500.0) * 4.0 / 6.0 == pytest.approx(520.0)
    assert cy + (280.0 - 300.0) * 4.0 / 6.0 == pytest.approx(280.0)
    assert clamp_zoom(50.0, 0.5) == 32.0
    assert clamp_zoom(0.1, 0.5) == 0.5
    x0, y0, x1, y1 = visible_rect(type("S", (), {"zoom": 2.0, "cx": 100.0, "cy": 50.0})(), 400, 200)
    assert (x0, x1) == (0.0, 200.0) and (y0, y1) == (0.0, 100.0)


def test_overview_viewport_rect_never_exceeds_thumbnail():
    """缩略图上的"主视图可见范围"方框：主视图留黑边时可见范围比图像大，
    方框必须裁到图像范围内，不能伸出缩略图。"""
    from stripe_label.ui.geometry import ViewState
    from stripe_label.ui.overview import thumb_metrics, viewport_rect

    def inside(rect, w_thumb, h_thumb):
        return (rect.left() >= 0 and rect.top() >= 0
                and rect.right() <= w_thumb + 1e-6 and rect.bottom() <= h_thumb + 1e-6)

    # 宽窗口、整图：可见范围横向超出图像 → 方框就是整个缩略图
    rect, w_thumb = viewport_rect(ViewState(zoom=0.65, cx=960, cy=540), 1477, 702, 1920, 1080, 1477, 168)
    assert inside(rect, w_thumb, 168)
    assert (rect.width(), rect.height()) == pytest.approx((w_thumb, 168))
    # 高窗口：纵向超出图像 → 同样裁住
    rect, w_thumb = viewport_rect(ViewState(zoom=1.2, cx=960, cy=540), 800, 1500, 1920, 1080, 800, 168)
    assert inside(rect, w_thumb, 168) and rect.height() == pytest.approx(168)
    # 平移到角落：_clamp_view 允许中心略出界，方框仍不能出缩略图
    rect, w_thumb = viewport_rect(ViewState(zoom=4.0, cx=-5.0, cy=2000.0), 1200, 800, 1920, 1080, 1400, 168)
    assert inside(rect, w_thumb, 168)
    # 放大后：方框 = 可见范围按缩略图比例
    rect, w_thumb = viewport_rect(ViewState(zoom=6.0, cx=960, cy=540), 1200, 800, 1920, 1080, 1400, 168)
    sx, sy = thumb_metrics(1400, 168, 1920, 1080)[1:]
    assert rect.width() == pytest.approx(1200 / 6 * sx) and rect.height() == pytest.approx(800 / 6 * sy)
    assert inside(rect, w_thumb, 168)


def test_line_color_is_distinct_from_gray():
    """渲染对齐测试靠颜色把标注线和亮带分开：线色必须明显偏绿。"""
    r, g, b = _rgb(theme.LINE)
    assert g - r > 60 and g - b > 15


def _is_line(col: np.ndarray) -> np.ndarray:
    """一列渲染像素里哪些行是标注线（含抗锯齿的过渡色）。"""
    c = col.astype(float)
    return (c[:, 1] - c[:, 0] > 30) & (c[:, 1] - c[:, 2] > 8)


def test_separate_segments_are_not_connected(scene):
    """两段分开的中心线之间是无效列：各画各的，中间不能有一条连线
    （以前把有效点连成一条折线，两段看上去是连着的）。"""
    view, doc = scene
    truth = doc.st.y.copy()
    doc.st.y[:] = np.nan
    doc.st.y[100:300] = truth[100:300]
    doc.st.y[500:700] = truth[500:700] + 40.0          # 第二段挪开 40 行，连线会是明显的斜线
    view.show()
    view._zoom_inited = True
    view.fit()
    QApplication_instance().processEvents()
    arr = _render(view)
    for x in (150, 250, 550, 650):                      # 两段里面：有线，且在标注的行上
        wx, wy = view.img_to_widget(x, doc.st.y[x])
        rows = np.flatnonzero(_is_line(arr[:, int(round(wx)), :]))
        assert rows.size and abs(rows.mean() - wy) <= 1.5, f"列 {x} 没画线或画偏了"
    for x in range(310, 490, 10):                       # 两段之间：整列都没有线
        wx, _ = view.img_to_widget(x, 0.0)
        assert not _is_line(arr[:, int(round(wx)), :]).any(), f"列 {x} 在两段之间画了连线"


def test_isolated_single_column_is_drawn_as_a_dot(scene):
    """只有一个有效列（还没连线的控制点）：画成圆点，不能因为凑不成折线就不画。"""
    view, doc = scene
    doc.st.y[:] = np.nan
    doc.st.y[400] = float(synthetic_scene(seed=0)[1][400])
    view.show()
    view._zoom_inited = True
    view.fit()
    QApplication_instance().processEvents()
    arr = _render(view)
    wx, wy = view.img_to_widget(400, doc.st.y[400])
    rows = np.flatnonzero(_is_line(arr[:, int(round(wx)), :]))
    assert rows.size and abs(rows.mean() - wy) <= 1.5


def test_overview_polylines_break_at_invalid_columns():
    """概览条按连续有效列分段，每段的首尾列一定取到；一列宽的段单独成一个点。"""
    from stripe_label.ui.overview import OverviewPanel

    ident = lambda x, yy: (float(x), float(yy))  # noqa: E731
    y = np.full(1920, np.nan)
    y[100:300] = 50.0
    y[500:700] = 60.0
    y[900] = 70.0
    polys = OverviewPanel._polylines(y, 1920, ident)
    xs = [[polys[k][i].x() for i in range(polys[k].size())] for k in range(len(polys))]
    assert xs[0][0] == 100 and xs[0][-1] == 299
    assert xs[1][0] == 500 and xs[1][-1] == 699
    assert xs[2] == [900]
    assert OverviewPanel._polylines(None, 1920, ident) == []
