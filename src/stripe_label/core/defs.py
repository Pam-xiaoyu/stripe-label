"""条纹中心的三种定义与逐列亮带拟合（研究仓库 `docs/标注重标实施方案.md` §5.1、§5.5）。

中心定义（默认半高宽中点，在 8 个序列的对比图上确认定稿）：
  midline  半高宽中点：亮带上、下半高交点（线性插值）的中点；
  band     带宽范围重心：[下交点-2, 上交点+2] 行内、减范围内最小值的亮度重心；
  ridge    一维 Steger 脊：沿列方向高斯（σ=2）一阶导数由正变负的过零点，
           取离峰最近的那个。

三者在这个数据集上两两只差 0.17–0.29 px（中位）。条纹核心常是 9–12 行的饱和平顶：
峰取平顶首末最大值的中点，避免 argmax 偏到平顶一侧。
所有门限只用于标注，不是评测口径。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d

#: 拟合窗口半径（行）
R_FIT = 14
#: 带宽范围重心向外扩的行数
MARGIN = 2
#: 半高宽上限：超过按弧光饱和丢弃（候选级）
MAX_FWHM = 24.0

DEFNAMES = ("midline", "band", "ridge")


@dataclass
class BandFit:
    """一列亮带的拟合结果。行号都是绝对行坐标（亚像素）。"""

    midline: float        # 半高宽中点；交点找不到时 NaN
    band: float           # 带宽范围重心；同上
    ridge: float          # 一维 Steger 脊；没有过零点时 NaN
    peak: float           # 平顶中点峰
    fwhm: float
    peak_val: float
    bg: float
    contrast: float       # peak_val - bg
    nearby_bright: bool   # 亮带外的近旁（半径 半高宽/2+10 行）有比峰高 10 以上的像素
    ok: bool              # midline / band 是否算得出

    def center(self, defn: str) -> float:
        """按定义名取中心；该定义没有时回退到 midline、再 band。"""
        v = getattr(self, defn)
        if np.isfinite(v):
            return float(v)
        if np.isfinite(self.midline):
            return float(self.midline)
        return float(self.band)


@dataclass
class FitColumns:
    """多列一次拟合的结果（与 `fit_window` 同公式；行号是绝对行坐标，NaN = 算不出）。"""

    midline: np.ndarray
    band: np.ndarray
    ridge: np.ndarray
    fwhm: np.ndarray
    contrast: np.ndarray
    nearby_bright: np.ndarray    # bool
    ok: np.ndarray               # bool

    def center(self, defn: str) -> np.ndarray:
        """按定义名取中心（回退 midline → band），算不出的列是 NaN。"""
        v = getattr(self, defn).copy()
        fall = ~np.isfinite(v) & np.isfinite(self.midline)
        v[fall] = self.midline[fall]
        fall = ~np.isfinite(v) & np.isfinite(self.band)
        v[fall] = self.band[fall]
        return v


def prep_derivs(g: np.ndarray) -> np.ndarray:
    """整幅图沿列方向的高斯一阶导数（σ=2）。每张图算一次，反复用于逐列拟合。"""
    return gaussian_filter1d(g.astype(np.float64), 2.0, axis=0, order=1)


def fit_window(win: np.ndarray, d1: np.ndarray, y0: float) -> BandFit:
    """对一列的窗口亮度剖面拟合三种中心。

    ``win``：该列 ``[y0, y0+len)`` 行的亮度；``d1``：同一窗口的一阶导数；
    ``y0``：``win[0]`` 的绝对行号。
    """
    win = np.asarray(win, dtype=np.float64)
    d1 = np.asarray(d1, dtype=np.float64)
    n = win.size
    peak_val = float(win.max())
    bg = float(win.min())
    contrast = peak_val - bg
    ismax = win == win.max()
    first = int(ismax.argmax())
    last = int(n - ismax[::-1].argmax())          # 平顶末最大值的下一个下标
    pc = 0.5 * (first + last - 1)                  # 平顶中点（窗口下标）

    thr = bg + 0.5 * contrast
    idx = np.arange(n)
    below = win < thr
    jL = int(np.where(below & (idx < first), idx, -1).max())
    jR = int(np.where(below & (idx >= last), idx, n).min())
    ok = (jL >= 0) and (jR < n) and (jL + 1 <= jR)
    if ok:
        aL, bL = win[jL], win[jL + 1]
        yL = jL + (thr - aL) / max(bL - aL, 1e-9)
        aR, bR = win[jR - 1], win[jR]
        yR = (jR - 1) + (aR - thr) / max(aR - bR, 1e-9)
        midline = y0 + 0.5 * (yL + yR)
        fwhm = float(yR - yL)
        lo_i = max(int(np.floor(yL)) - MARGIN, 0)
        hi_i = min(int(np.ceil(yR)) + MARGIN, n - 1)
        seg = win[lo_i : hi_i + 1]
        w = np.clip(seg - seg.min(), 0.0, None)
        s = float(w.sum())
        band = y0 + lo_i + (float((w * np.arange(seg.size)).sum()) / s if s > 0 else np.nan)
    else:
        midline = band = fwhm = np.nan

    pos = (d1[:-1] > 0) & (d1[1:] <= 0)
    cand = np.where(pos)[0]
    if cand.size:
        dist = np.abs(cand + 0.5 - pc)
        b = int(cand[np.argmin(dist)])
        a, bb = d1[b], d1[b + 1]
        ridge = y0 + b + float(a) / max(float(a) - float(bb), 1e-9)
    else:
        ridge = np.nan

    nearby = False
    if ok:
        lo_r = int(max(0, pc - fwhm / 2 - 10))
        hi_r = int(min(n - 1, pc + fwhm / 2 + 10))
        mask = np.zeros(n, dtype=bool)
        mask[lo_r : hi_r + 1] = True
        mask[max(0, int(np.floor(yL)) - 1) : min(n, int(np.ceil(yR)) + 2)] = False
        nearby = bool(mask.any() and win[mask].max() >= peak_val + 10.0)

    return BandFit(
        midline=float(midline), band=float(band), ridge=float(ridge),
        peak=y0 + pc, fwhm=fwhm, peak_val=peak_val, bg=bg, contrast=contrast,
        nearby_bright=nearby, ok=bool(ok),
    )


def fit_at(g: np.ndarray, g1: np.ndarray, x: int, y_est: float, r: int = R_FIT) -> BandFit | None:
    """在 ``(x, y_est)`` 附近的 ±r 行窗口里拟合。窗口太贴近图像边缘时返回 None。"""
    H = g.shape[0]
    c = int(np.rint(np.clip(float(y_est), 0.0, float(H - 1))))
    lo = max(0, c - r)
    hi = min(H, c + r + 1)
    if hi - lo < 7:
        return None
    xi = int(np.clip(int(x), 0, g.shape[1] - 1))
    return fit_window(g[lo:hi, xi], g1[lo:hi, xi], float(lo))


def fit_many(g: np.ndarray, g1: np.ndarray, cols, rows, r: int = R_FIT) -> FitColumns:
    """对多列一次拟合，结果与逐列 `fit_at` 同公式（测试对拍）。

    ``cols``/``rows`` 是各列的列号和估计行号。窗口完整的列走向量化路径；
    贴近图像上下边缘、窗口会被截短的列逐列走 `fit_at`。整条线的质量评估、
    框选重算都走这里：1920 列从上百毫秒降到几毫秒。
    """
    g = np.asarray(g, dtype=np.float64)
    g1 = np.asarray(g1, dtype=np.float64)
    H, W = g.shape
    cols = np.clip(np.asarray(cols, dtype=np.int64).ravel(), 0, W - 1)
    rows = np.asarray(rows, dtype=np.float64).ravel()
    m = cols.size
    out = FitColumns(
        midline=np.full(m, np.nan), band=np.full(m, np.nan), ridge=np.full(m, np.nan),
        fwhm=np.full(m, np.nan), contrast=np.full(m, np.nan),
        nearby_bright=np.zeros(m, dtype=bool), ok=np.zeros(m, dtype=bool))
    if m == 0:
        return out
    c = np.rint(np.clip(rows, 0.0, float(H - 1))).astype(np.int64)
    interior = (c - r >= 0) & (c + r < H)

    for i in np.flatnonzero(~interior):
        f = fit_at(g, g1, int(cols[i]), float(rows[i]), r=r)
        if f is not None:
            out.midline[i], out.band[i], out.ridge[i] = f.midline, f.band, f.ridge
            out.fwhm[i], out.contrast[i] = f.fwhm, f.contrast
            out.nearby_bright[i], out.ok[i] = f.nearby_bright, f.ok

    ii = np.flatnonzero(interior)
    if ii.size == 0:
        return out
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        n = 2 * r + 1
        idx = np.arange(n)
        rowidx = c[ii][:, None] + np.arange(-r, r + 1)[None, :]
        colidx = cols[ii][:, None]
        win = g[rowidx, colidx]                       # [M, n]
        d1 = g1[rowidx, colidx]
        ar = np.arange(ii.size)
        y0 = (c[ii] - r).astype(np.float64)

        peak_val = win.max(axis=1)
        bg = win.min(axis=1)
        contrast = peak_val - bg
        ismax = win == peak_val[:, None]
        first = ismax.argmax(axis=1)
        last = n - ismax[:, ::-1].argmax(axis=1)
        pc = 0.5 * (first + last - 1)
        thr = bg + 0.5 * contrast
        below = win < thr[:, None]
        jL = np.where(below & (idx[None, :] < first[:, None]), idx[None, :], -1).max(axis=1)
        jR = np.where(below & (idx[None, :] >= last[:, None]), idx[None, :], n).min(axis=1)
        ok = (jL >= 0) & (jR < n) & (jL + 1 <= jR)
        jLc, jRc = np.clip(jL, 0, n - 1), np.clip(jR, 0, n - 1)
        aL, bL = win[ar, jLc], win[ar, np.clip(jLc + 1, 0, n - 1)]
        yL = jL + (thr - aL) / np.maximum(bL - aL, 1e-9)
        aR, bR = win[ar, np.clip(jRc - 1, 0, n - 1)], win[ar, jRc]
        yR = (jR - 1) + (aR - thr) / np.maximum(aR - bR, 1e-9)

        midline = np.where(ok, y0 + 0.5 * (yL + yR), np.nan)
        fwhm = np.where(ok, yR - yL, np.nan)

        # 带宽范围重心：各行窗口 [lo_i, hi_i] 不同，用下标矩阵取
        yL_s, yR_s = np.where(ok, yL, 0.0), np.where(ok, yR, 0.0)
        lo_i = np.maximum(np.floor(yL_s).astype(np.int64) - MARGIN, 0)
        hi_i = np.minimum(np.ceil(yR_s).astype(np.int64) + MARGIN, n - 1)
        span = np.arange(n + 2 * MARGIN + 1)
        rel = lo_i[:, None] + span[None, :]
        inwin = rel <= hi_i[:, None]
        got = np.take_along_axis(win, np.clip(rel, 0, n - 1), axis=1)
        mn = np.where(inwin, got, np.inf).min(axis=1)
        w = np.where(inwin, np.clip(got - mn[:, None], 0.0, None), 0.0)
        s = w.sum(axis=1)
        band = np.where(ok & (s > 0),
                        y0 + lo_i + (w * span[None, :]).sum(axis=1) / np.where(s > 0, s, 1.0),
                        np.nan)

        pos = (d1[:, :-1] > 0) & (d1[:, 1:] <= 0)
        has_pos = pos.any(axis=1)
        dist = np.abs(idx[None, :-1] + 0.5 - pc[:, None])
        b = np.where(pos, dist, np.inf).argmin(axis=1)
        a, bb = d1[ar, b], d1[ar, np.clip(b + 1, 0, n - 1)]
        ridge = np.where(has_pos, y0 + b + a / np.maximum(a - bb, 1e-9), np.nan)

        fwhm_s = np.where(ok, fwhm, 0.0)
        lo_r = np.floor(np.maximum(0.0, pc - fwhm_s / 2 - 10)).astype(np.int64)
        hi_r = np.floor(np.minimum(float(n - 1), pc + fwhm_s / 2 + 10)).astype(np.int64)
        b0 = np.maximum(np.floor(yL_s).astype(np.int64) - 1, 0)
        b1 = np.minimum(np.ceil(yR_s).astype(np.int64) + 2, n)
        mask = (idx[None, :] >= lo_r[:, None]) & (idx[None, :] <= hi_r[:, None])
        mask &= ~((idx[None, :] >= b0[:, None]) & (idx[None, :] < b1[:, None]))
        mask &= ok[:, None]
        nearby = ((win >= peak_val[:, None] + 10.0) & mask).any(axis=1)

    out.midline[ii], out.band[ii], out.ridge[ii] = midline, band, ridge
    out.fwhm[ii], out.contrast[ii] = fwhm, contrast
    out.nearby_bright[ii], out.ok[ii] = nearby, ok
    return out


def spread_of(fit: BandFit) -> float:
    """三种定义的最大两两之差（NaN 当 0）。衡量"这列的中心定义有没有争议"。"""
    v = [fit.midline, fit.band, fit.ridge]
    v = [x for x in v if np.isfinite(x)]
    if len(v) < 2:
        return 0.0
    return float(max(abs(a - b) for i, a in enumerate(v) for b in v[i + 1:]))
