"""核心算法测试：中心定义、标注 IO、编辑操作、自动初值。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from stripe_label.core import io as lio
from stripe_label.core.autoinit import retrack, track
from stripe_label.core.defs import BandFit, fit_at, prep_derivs, spread_of
from stripe_label.core.edit import (
    SRC_AUTO,
    SRC_CUT,
    SRC_INTERP,
    SRC_INVALID,
    SRC_LINE,
    SRC_MANUAL,
    LabelState,
    alerts,
    apply_auto_values,
    copy_previous,
    delete_point,
    displayed_line,
    drag_point,
    interpolate_span,
    line_fill,
    restore_invalid,
    set_invalid,
    set_point,
    set_range,
    shift_span,
    smooth_span,
)
from stripe_label.core.io import parse_annotation

from tests.helpers import synthetic_scene as _scene

# ---- defs：合成剖面 ----

H = 220


def _img_from_profile(profile: np.ndarray, w: int = 8) -> np.ndarray:
    """一列剖面复制成整图（每列相同）。"""
    g = np.repeat(profile[:, None].astype(np.float64), w, axis=1)
    return g


def _gauss_profile(center: float, sigma: float = 2.0, amp: float = 200.0,
                   bg: float = 20.0, h: int = H) -> np.ndarray:
    r = np.arange(h, dtype=np.float64)
    return bg + amp * np.exp(-((r - center) ** 2) / (2 * sigma**2))


def test_defs_gaussian_midline_accurate() -> None:
    c = 100.3
    g = _img_from_profile(_gauss_profile(c))
    g1 = prep_derivs(g)
    fit = fit_at(g, g1, 3, c)
    assert fit is not None and fit.ok
    assert fit.midline == pytest.approx(c, abs=0.15)
    assert fit.band == pytest.approx(c, abs=0.2)
    assert fit.ridge == pytest.approx(c, abs=0.2)
    assert fit.fwhm == pytest.approx(2 * np.sqrt(2 * np.log(2)) * 2.0, abs=0.4)


def test_defs_plateau_center() -> None:
    prof = np.full(H, 20.0)
    prof[50:60] = 255.0                     # 10 行饱和平顶
    g = _img_from_profile(prof)
    g1 = prep_derivs(g)
    fit = fit_at(g, g1, 2, 54.5)
    assert fit is not None and fit.ok
    assert fit.peak == pytest.approx(54.5, abs=0.01)
    assert fit.midline == pytest.approx(54.5, abs=0.2)
    assert fit.fwhm == pytest.approx(10.0, abs=0.6)
    assert np.isfinite(fit.ridge)


def test_defs_shift_equivariance() -> None:
    """梯形剖面（短平顶 + 两侧坡）上移 5 行，midline 和 band 都跟着移 5 行。"""
    r = np.arange(H, dtype=np.float64)
    prof = np.full(H, 20.0)
    rise = (r >= 40) & (r < 60)
    prof[rise] = 20.0 + (r[rise] - 40) * 9.0
    prof[60:80] = 200.0
    fall = (r >= 80) & (r < 100)
    prof[fall] = 200.0 - (r[fall] - 80) * 9.0
    g = _img_from_profile(prof)
    g1 = prep_derivs(g)
    f1 = fit_at(g, g1, 4, 70.0)
    g2 = np.roll(g, 5, axis=0)
    g12 = prep_derivs(g2)
    f2 = fit_at(g2, g12, 4, 75.0)
    assert f1 is not None and f2 is not None and f1.ok and f2.ok
    for name in ("midline", "band"):
        assert getattr(f2, name) - getattr(f1, name) == pytest.approx(5.0, abs=0.2)
    assert f1.midline == pytest.approx(70.0, abs=0.2)


def test_defs_no_crossing_returns_not_ok() -> None:
    prof = np.full(H, 20.0)
    prof[50:60] = 255.0
    prof[40:50] = 255.0                     # 全窗饱和，没有低于半高的行
    prof[30:40] = 255.0
    prof[20:30] = 255.0
    g = _img_from_profile(prof)
    g1 = prep_derivs(g)
    fit = fit_at(g, g1, 0, 45.0)
    assert fit is not None and not fit.ok   # ok=False，midline/band 是 NaN
    assert not np.isfinite(fit.midline)


# ---- io：v2 读写与 _meta ----


def _y_with_invalid(w: int = 60) -> np.ndarray:
    y = np.full(w, np.nan)
    y[10:40] = 50.0 + 0.25 * np.arange(30) + 0.125      # 两位小数
    y[20:24] = np.nan                                    # 无效段
    return y


def test_v2_roundtrip(tmp_path: Path) -> None:
    y = _y_with_invalid()
    p = tmp_path / "seq_a" / "a.txt"
    x1, x2 = lio.save_v2(p, y, comment={"label_set": "set_a", "def": "midline"})
    assert (x1, x2) == (10, 39)
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[2].startswith("# label_set: set_a")
    assert "-1" in lines[0]
    assert "50.12" in lines[0].split()                  # 两位小数格式
    y2, a, b = lio.load_v2(p, width=60)
    assert (a, b) == (10, 39)
    fin = np.isfinite(y) & np.isfinite(y2)
    assert np.allclose(y[fin], y2[fin], atol=0.006)      # 存储精度是两位小数
    bad = (np.arange(60) >= 20) & (np.arange(60) <= 23)
    assert np.isnan(y2[bad]).all()
    y3, col_ok = parse_annotation(p, width=60)
    fin3 = np.isfinite(y3) & np.isfinite(y)
    assert np.allclose(y[fin3], y3[fin3], atol=0.006)


def test_v2_save_rejects_empty(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        lio.save_v2(tmp_path / "a.txt", np.full(60, np.nan))


def test_rle_roundtrip() -> None:
    src = np.array([0, 0, 1, 1, 1, 2, 0, 3], dtype=np.uint8)
    runs = lio.encode_rle(src)
    assert lio.decode_rle(runs, src.size).tolist() == src.tolist()
    assert runs[0] == [0, 2, 0]


def test_meta_roundtrip(tmp_path: Path) -> None:
    y = _y_with_invalid()
    p = tmp_path / "a.txt"
    lio.save_v2(p, y)
    src = np.full(60, SRC_AUTO, dtype=np.uint8)
    src[20:24] = SRC_INVALID
    src[30] = SRC_MANUAL
    pinned = np.zeros(60, dtype=bool)
    pinned[[10, 30]] = True
    lio.save_meta(p, None, src, pinned, "midline", reviewed=False, extra={"mode": "auto"})
    m = lio.load_meta(p)
    assert m is not None and m["def"] == "midline" and m["reviewed"] is False
    assert lio.decode_rle(m["src"], 60).tolist() == src.tolist()
    assert m["pinned"] == [10, 30]
    assert lio.load_meta(tmp_path / "missing.txt") is None


# ---- edit：编辑操作 ----


def _state(w: int = 200, a: int = 20, b: int = 180) -> LabelState:
    st = LabelState(w)
    x = np.arange(a, b)
    y = np.full(w, np.nan)
    y[a:b] = 100.0 + 0.1 * (x - a)
    st.y = y.copy()
    st.y_auto = y.copy()
    st.src[a:b] = SRC_AUTO
    return st


def _sel(w: int, lo: int, hi: int) -> np.ndarray:
    m = np.zeros(w, dtype=bool)
    m[lo:hi] = True
    return m


def test_shift_span_moves_and_marks_manual() -> None:
    st = _state()
    y0 = st.y.copy()
    assert shift_span(st, _sel(200, 60, 120), 2.0, taper=0)
    m = np.zeros(200, bool)
    m[60:120] = True
    assert np.allclose(st.y[m], y0[m] + 2.0)
    assert (st.src[m] == SRC_MANUAL).all()
    assert np.allclose(st.y[~m], y0[~m], equal_nan=True)     # 选区外不动
    assert np.allclose(st.y_auto[m], y0[m])          # y_auto 不动（人工位移记账）


def test_shift_span_taper_only_touches_auto() -> None:
    st = _state()
    st.src[145] = SRC_MANUAL                          # 右渐变区 [141,151) 里的人工厂
    y145 = st.y[145]
    y0 = st.y.copy()
    shift_span(st, _sel(200, 100, 140), 3.0, taper=10)
    # 右渐变区里：manual 列没动；auto 列只动部分位移（0 < Δ < 3，y 与 y_auto 同移）
    assert st.y[145] == y145
    right_auto = [x for x in range(140, 150) if st.src[x] == SRC_AUTO]
    assert right_auto and all(
        0.0 < (st.y[x] - y0[x]) < 3.0 + 1e-9 for x in right_auto)
    assert np.allclose(st.y_auto[right_auto], st.y[right_auto])
    # 渐变在 auto 列上是单调过渡；manual 列按设计不动（两侧移、它不动会留锯齿，
    # 由人工再调），所以只检查 manual 列两侧各自的过渡
    assert np.all(np.diff(st.y[138:145]) <= 0.35 + 1e-9)
    assert np.all(np.diff(st.y[146:152]) <= 0.35 + 1e-9)


def test_shift_span_skips_pinned() -> None:
    st = _state()
    set_point(st, 80, st.y[80])                       # 锁定
    y80 = st.y[80]
    shift_span(st, _sel(200, 60, 120), 5.0, taper=0)
    assert st.y[80] == y80 and st.pinned[80]


def test_set_point_and_delete() -> None:
    st = _state()
    set_point(st, 90, 55.5)
    assert st.y[90] == 55.5 and st.src[90] == SRC_MANUAL and st.pinned[90]
    st.y_auto[90] = 54.0                              # 假装自动值是 54
    assert delete_point(st, 90)
    assert not st.pinned[90] and st.src[90] == SRC_AUTO and st.y[90] == 54.0


def test_drag_point_moves_only_that_column() -> None:
    st = _state()
    set_point(st, 80, st.y[80])
    before = st.y.copy()
    assert drag_point(st, 80, 1.5)
    assert st.y[80] == before[80] + 1.5
    assert np.allclose(np.delete(st.y, 80), np.delete(before, 80), equal_nan=True)


def test_interpolate_span_pchip() -> None:
    st = _state()
    set_point(st, 50, 10.0)
    set_point(st, 100, 40.0)
    set_point(st, 150, 12.0)
    assert interpolate_span(st, _sel(200, 40, 160))
    assert st.src[70] == SRC_INTERP and st.src[125] == SRC_INTERP
    assert st.src[50] == SRC_MANUAL                    # 节点保持
    assert st.y[100] == 40.0
    assert 10.0 < st.y[75] < 40.0                      # 单调段内取中间值附近
    # 50..100 之间单调递增
    assert np.all(np.diff(st.y[51:100]) > 0)
    # 少于 2 个节点不动
    st2 = _state()
    assert not interpolate_span(st2, _sel(200, 40, 160))


def test_apply_auto_values_skips_pinned() -> None:
    st = _state()
    set_point(st, 60, st.y[60])
    y_new = st.y + 3.0
    y_new[70:80] = np.nan                              # 没算出的段
    apply_auto_values(st, _sel(200, 50, 90), y_new)
    assert st.y[60] != y_new[60]                       # 锁定列没被覆盖
    assert st.pinned[60] and st.y[60] != np.nan
    assert st.src[55] == SRC_AUTO and np.isclose(st.y[55], y_new[55])
    assert st.src[70] == SRC_INVALID and np.isnan(st.y[70])
    assert not np.isclose(st.y[120], st.y_auto[120] + 3.0)  # 选区外没动


def test_smooth_span_only_auto() -> None:
    st = _state()
    rng = np.random.default_rng(0)
    seg = np.arange(100, 150)
    st.y[seg] = 120.0 + rng.normal(0, 2.0, seg.size)
    st.y_auto[seg] = st.y[seg]
    set_point(st, 120, 120.0)                          # 段中间一个锁定点
    noisy = st.y[seg].copy()
    n = smooth_span(st, _sel(200, 100, 150), window=9)
    assert n > 0
    assert st.y[120] == 120.0                          # 锁定列不动
    dev_before = np.abs(noisy - 120.0)[seg != 120].mean()
    dev_after = np.abs(st.y[seg][seg != 120] - 120.0).mean()
    assert dev_after < dev_before                      # 噪声被压小


def test_line_fill_and_invalid_restore() -> None:
    st = _state()
    y_before = st.y.copy()
    n0 = set_invalid(st, _sel(200, 100, 150))
    assert n0 == 50 and (st.src[100:150] == SRC_CUT).all()       # 人删掉的线：记 cut
    n = restore_invalid(st, _sel(200, 100, 150))
    assert n == 50
    assert np.allclose(st.y[100:150], y_before[100:150])
    assert (st.src[100:150] == SRC_AUTO).all()
    # 两端之间补直线
    st2 = _state()
    st2.y[100:150] = np.nan
    st2.src[100:150] = SRC_INVALID
    assert line_fill(st2, _sel(200, 90, 160))
    assert np.isfinite(st2.y[125])
    assert np.isclose(st2.y[100], st2.y[99], atol=0.35)


def test_set_invalid_and_range() -> None:
    st = _state()
    n = set_invalid(st, _sel(200, 40, 60))
    assert n == 20 and (st.src[40:60] == SRC_CUT).all()
    st.y_prev[50] = 999.0
    restore_invalid(st, _sel(200, 50, 51))
    assert st.y[50] == 999.0
    set_range(st, 30, 170)
    assert (st.src[20:30] == SRC_CUT).all() and (st.src[171:180] == SRC_CUT).all()   # 范围外原来有值的列
    assert (st.src[30:171] != SRC_CUT).all()


def test_undo_redo_full_state() -> None:
    st = _state()
    y0 = st.y.copy()
    src0 = st.src.copy()
    pin0 = st.pinned.copy()
    shift_span(st, _sel(200, 60, 120), 2.0, taper=0)
    set_point(st, 90, 77.0)
    set_invalid(st, _sel(200, 30, 35))
    assert st.undo() and st.undo() and st.undo()
    assert np.allclose(st.y, y0, equal_nan=True)
    assert (st.src == src0).all() and (st.pinned == pin0).all()
    assert st.redo() and st.redo() and st.redo()
    assert st.y[90] == 77.0 and (st.src[30:35] == SRC_CUT).all()


def test_displayed_line_is_what_gets_saved() -> None:
    """显示的线就是标注：没删掉的空列按显示的直线写入（记 line）；删掉的那一段保持无效。"""
    st = LabelState(200)
    for x, v in ((40, 100.0), (140, 120.0)):             # 只有两个控制点，中间是空的：显示时连成直线
        set_point(st, x, v)
    y, src = displayed_line(st.y, st.src)
    assert np.isfinite(y[40:141]).all() and (src[41:140] == SRC_LINE).all()
    assert y[90] == pytest.approx(110.0) and src[40] == SRC_MANUAL and src[90] == SRC_LINE
    assert np.isnan(y[:40]).all() and np.isnan(y[141:]).all()
    assert np.isnan(st.y[41:140]).all()                  # 不改内存里的状态
    st.src[100:110] = SRC_CUT                            # 中间一段被人删掉：线在这里断开，两边照常
    st.y[100:110] = np.nan
    y, src = displayed_line(st.y, st.src)
    assert np.isnan(y[100:110]).all() and (src[100:110] == SRC_CUT).all()
    assert np.isfinite(y[41:100]).all() and np.isfinite(y[110:140]).all()
    assert y[99] == pytest.approx(111.8) and y[110] == pytest.approx(114.0)   # 两侧仍是那条直线上的值


def test_copy_previous_finds_offset() -> None:
    st = _state()
    prev = np.full(200, np.nan)
    prev[20:180] = st.y[20:180]
    prev = np.roll(prev, -3)                 # prev[x] = 当前线在 x+3 列的值（特征左移 3）
    dx, changed, highlight = copy_previous(st, prev, search=6)
    assert dx == -3
    assert not highlight.any()               # 对齐后无大差异
    # 上一帧整体高 5 px（平线，横移帮不上忙）：dx=0，差异列被高亮
    st_f = LabelState(200)
    st_f.y[20:180] = 120.0
    st_f.y_auto[20:180] = 120.0
    st_f.src[20:180] = SRC_AUTO
    prev2 = np.full(200, np.nan)
    prev2[20:180] = 125.0
    dx2, _, hl2 = copy_previous(st_f, prev2, search=6)
    assert dx2 == 0 and hl2[25:175].mean() > 0.9


def test_alerts() -> None:
    st = LabelState(200)
    st.y[20:180] = 100.0
    st.y_auto[20:180] = 100.0
    st.src[20:180] = SRC_AUTO
    st.y[100] = 100.0
    st.y[101] = 104.0                                  # 跳变 4 px
    st.y_auto[101] = 104.0
    a = alerts(st)
    assert a[101]
    assert a[20:180].any()                             # 160 列常数段（auto，>=150 报）
    st2 = LabelState(200)
    st2.y[50:150] = 100.0
    st2.src[50:150] = SRC_MANUAL                       # 人工设的常数段不告警
    assert not alerts(st2)[50:150].any()
    st3 = LabelState(200)
    st3.y[50:150] = 100.0 + 0.01 * np.arange(100)
    st3.y_auto[50:150] = st3.y[50:150]
    st3.src[50:150] = SRC_AUTO
    nearby = np.zeros(200, bool)
    nearby[60] = True
    spread = np.zeros(200)
    spread[70] = 2.0
    a3 = alerts(st3, nearby, spread)
    assert a3[60] and a3[70]


def test_bandfit_dataclass_center_fallback() -> None:
    f = BandFit(midline=np.nan, band=51.0, ridge=np.nan, peak=50, fwhm=4,
                peak_val=200, bg=20, contrast=180, nearby_bright=False, ok=False)
    assert f.center("ridge") == 51.0                   # 回退到 band
    assert spread_of(f) == 0.0


# ---- autoinit：合成场景跟踪 ----


def test_track_recovers_v_groove() -> None:
    g, y_truth, x1, x2 = _scene()
    g1 = prep_derivs(g)
    tr = track(g, g1, x1, x2, defn="midline")
    vis = np.isfinite(tr.y)
    assert vis[x1:x2].mean() > 0.8                      # 大部分列有检测
    ok = vis & np.isfinite(y_truth)
    err = np.abs(tr.y[ok] - y_truth[ok])
    assert np.median(err) <= 0.3
    assert (err <= 0.5).mean() >= 0.9
    dark = np.arange(*[int(g.shape[1] * 0.75), int(g.shape[1] * 0.79)])
    assert np.isnan(tr.y[dark]).all()                   # 暗段无检测
    gx = int(g.shape[1] * 0.55)
    assert np.isnan(tr.y[gx - 1 : gx + 2]).all()        # 辉光柱无检测


def test_retrack_with_seed_sticks_to_seed() -> None:
    g, y_truth, x1, x2 = _scene()
    g1 = prep_derivs(g)
    xs = int(g.shape[1] * 0.3)
    tr = retrack(g, g1, _sel(g.shape[1], x1, x2), "midline", xs, y_truth[xs])
    ok = np.isfinite(tr.y) & np.isfinite(y_truth)
    err = np.abs(tr.y[ok] - y_truth[ok])
    assert np.median(err) <= 0.5
