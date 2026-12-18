"""自动初值：逐列候选 + 沿列动态规划选整条线。

流程：
  1. 每列亮度剖面（高斯 σ=0.7 轻平滑压 JPEG 噪声）做 find_peaks（prominence 门限），
     取至多 6 个峰；每个峰在 ±fit_radius 行的窗口里拟合三种中心（`defs.py`）；
     半高宽超过 max_fwhm 的候选丢掉。
  2. 沿列动态规划一次选出整条线，不需要起点：候选代价 = 对比度 + 宽带 + 近旁更亮
     + 细带四项；相邻列转移 |Δy| ≤ 8 行，代价 (Δy/4)²；另有"无检测"状态
     （进入代价 5.0，每列停留 0.3）——弧光淹没、看不见条纹的列在这里落网，标无效。
  3. 种子模式（界面 Shift+F）：给种子附近的候选减代价；多个种子时离种子连线远的
     候选加代价。

门限类的数值都在 `params.py` 的 `AutoInitParams` 里（默认值等于下面的常数），
项目文件可以按数据集改。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from .defs import BandFit, fit_window, spread_of
from .params import NEARBY_PENALTY, NO_DETECTION_COST, THIN_PENALTY, WIDE_PENALTY, AutoInitParams

MAX_CAND = 6             # 每列最多几个候选
PEAK_DISTANCE = 3        # 相邻峰的最小间距（行）
MAX_STEP = 8.0           # 相邻列中心最大跳变（行）
STEP_SCALE = 4.0         # 转移代价 (Δy / STEP_SCALE)²
NO_ENTER = 5.0           # 进入"无检测"状态的代价（停留代价见 params.NO_DETECTION_COST）
SEED_BONUS = 6.0         # 种子附近候选的代价减免
SEED_TOL = 2.5           # 种子附近（行）减代价的范围
SEED_COL_TOL = 3         # 种子附近（列）
SEED_RADIUS = 10.0       # 离种子连线超过这个行距的候选加代价


@dataclass
class TrackResult:
    """一条跟踪线及其质量。数组都是 [W]，没跑的列（范围外）为 NaN/False。"""

    y: np.ndarray
    contrast: np.ndarray
    fwhm: np.ndarray
    nearby: np.ndarray       # bool：近旁有更亮结构
    spread: np.ndarray       # 三种定义的最大两两之差
    n_cand: int              # 候选总数（工作量参考）


def column_candidates(
    g: np.ndarray,
    g1: np.ndarray,
    x: int,
    prof_smooth: np.ndarray | None = None,
    prominence: float | None = None,
    distance: int = PEAK_DISTANCE,
    max_cand: int = MAX_CAND,
    prof_col: np.ndarray | None = None,
    params: AutoInitParams | None = None,
) -> list[tuple[int, BandFit]]:
    """一列的亮带候选 ``[(峰行, BandFit)]``，按行排序。

    ``prof_col`` 直接给这一列的平滑剖面（省掉整幅平滑的切片索引）。
    """
    H = g.shape[0]
    prm = params or AutoInitParams()
    prom = prm.prominence if prominence is None else float(prominence)
    if prof_col is not None:
        prof = prof_col
    else:
        prof = prof_smooth[:, x] if prof_smooth is not None else gaussian_filter1d(
            g[:, x].astype(np.float64), 0.7)
    pk, props = find_peaks(prof, prominence=prom, distance=distance)
    if pk.size == 0:
        return []
    order = np.argsort(props["prominences"])[::-1][:max_cand]
    out: list[tuple[int, BandFit]] = []
    for j in order:
        p = int(pk[j])
        lo = max(0, p - prm.fit_radius)
        hi = min(H, p + prm.fit_radius + 1)
        if hi - lo < 7:
            continue
        fit = fit_window(g[lo:hi, x], g1[lo:hi, x], float(lo))
        if fit is None or not fit.ok:
            continue
        if not np.isfinite(fit.fwhm) or fit.fwhm > prm.max_fwhm:
            continue
        out.append((p, fit))
    out.sort(key=lambda t: t[0])
    return out


def _cand_cost(f: BandFit, prm: AutoInitParams) -> float:
    """候选代价：对比度越低越贵（对比度 ≥ prm.contrast_scale 时为 0）；宽带、近旁更亮、细带各加分。"""
    scale = prm.contrast_scale
    c = 1.0 * (1.0 - min(f.contrast, scale) / scale)
    if f.fwhm > prm.wide_fwhm:
        c += WIDE_PENALTY
    if f.nearby_bright:
        c += NEARBY_PENALTY
    if f.fwhm < prm.thin_fwhm:
        c += THIN_PENALTY
    return c


def track(
    g: np.ndarray,
    g1: np.ndarray,
    x1: int,
    x2: int,
    defn: str = "midline",
    seeds: list[tuple[int, float]] | None = None,
    prominence: float | None = None,
    col_range: tuple[int, int] | None = None,
    params: AutoInitParams | None = None,
) -> TrackResult:
    """对 ``[x1, x2]`` 的列跑动态规划，返回整条线。``seeds`` 是 [(列, 行)]。

    ``prominence`` 调低可以找回淡条纹（auto_label 在有效列太少时的宽松重试）。
    ``col_range=(lo, hi)`` 时只对 ``[lo, hi]`` 的列做剖面平滑与候选检测
    （整幅 sigma=0.7 平滑很贵；扩展到全宽时缺的只是一小段）。
    """
    H, W = g.shape
    prm = params or AutoInitParams()
    x1 = max(0, int(x1))
    x2 = min(W - 1, int(x2))
    cols = list(range(x1, x2 + 1))
    if col_range is None:
        lo, hi = x1, x2
        prof_all = gaussian_filter1d(g.astype(np.float64), 0.7, axis=0)
    else:
        lo = max(0, int(col_range[0]))
        hi = min(W - 1, int(col_range[1]))
        prof_all = gaussian_filter1d(g[:, lo:hi + 1].astype(np.float64), 0.7, axis=0)

    # column_candidates 期望 prof_smooth 覆盖全部列；传一个只覆盖 [lo, hi] 的切片视图
    # 时改用 x - lo 取列——所以这里给候选检测加个偏移（直接改函数签名太侵入）。
    def _cand(x: int):
        if col_range is None:
            return column_candidates(g, g1, x, prof_smooth=prof_all, prominence=prominence, params=prm)
        return column_candidates(g, g1, x, prof_smooth=None, prominence=prominence,
                                 prof_col=prof_all[:, x - lo], params=prm)
    cands = {x: _cand(x) for x in cols}
    ys_arr: list[np.ndarray] = []
    cs_arr: list[np.ndarray] = []
    for x in cols:
        cl = cands[x]
        ys = np.array([f.center(defn) for _, f in cl], dtype=np.float64)
        cs = np.array([_cand_cost(f, prm) for _, f in cl], dtype=np.float64)
        ys_arr.append(ys)
        cs_arr.append(cs)

    # 种子调整
    if seeds:
        seed_arr = [(int(sx), float(sy)) for sx, sy in seeds]
        for i, x in enumerate(cols):
            for k in range(ys_arr[i].size):
                for sx, sy in seed_arr:
                    if abs(x - sx) <= SEED_COL_TOL and abs(ys_arr[i][k] - sy) <= SEED_TOL:
                        cs_arr[i][k] -= SEED_BONUS
                        break
        if len(seed_arr) >= 2:
            sxs = np.array([s[0] for s in seed_arr], dtype=np.float64)
            sys_ = np.array([s[1] for s in seed_arr], dtype=np.float64)
            for i, x in enumerate(cols):
                line_y = float(np.interp(x, sxs, sys_))
                for k in range(ys_arr[i].size):
                    if abs(ys_arr[i][k] - line_y) > SEED_RADIUS:
                        cs_arr[i][k] += SEED_BONUS

    # 动态规划：状态 = 候选 0..K-1 + 无检测（索引 K）
    INF = 1e15
    dps: list[np.ndarray] = []
    parents: list[np.ndarray] = []
    for i, x in enumerate(cols):
        nc = ys_arr[i].size
        if i == 0:
            dp = np.concatenate([cs_arr[i], [0.0]])
            dps.append(dp)
            parents.append(np.full(nc + 1, -1, dtype=np.int32))
            continue
        prev = dps[-1]
        npc = prev.size - 1
        dp = np.full(nc + 1, INF)
        par = np.full(nc + 1, -1, dtype=np.int32)
        for j in range(nc):
            yj = ys_arr[i][j]
            best, arg = INF, -1
            for k in range(npc):
                if prev[k] >= INF:
                    continue
                dy = abs(yj - ys_arr[i - 1][k])
                if dy > MAX_STEP:
                    continue
                v = prev[k] + cs_arr[i][j] + (dy / STEP_SCALE) ** 2
                if v < best:
                    best, arg = v, k
            if prev[npc] < INF and prev[npc] + cs_arr[i][j] < best:
                best, arg = prev[npc] + cs_arr[i][j], npc
            dp[j] = best
            par[j] = arg
        no_from_no = prev[npc] + NO_DETECTION_COST if prev[npc] < INF else INF
        no_from_cand = prev[:npc].min() + NO_ENTER if npc > 0 and prev[:npc].min() < INF else INF
        dp[nc] = min(no_from_no, no_from_cand)
        par[nc] = npc if no_from_no <= no_from_cand else int(np.argmin(prev[:npc])) if npc > 0 else npc
        dps.append(dp)
        parents.append(par)

    # 回溯
    y = np.full(W, np.nan)
    contrast = np.full(W, np.nan)
    fwhm = np.full(W, np.nan)
    nearby = np.zeros(W, dtype=bool)
    spread = np.zeros(W, dtype=np.float64)
    n_cand = sum(a.size for a in ys_arr)
    if not cols:
        return TrackResult(y, contrast, fwhm, nearby, spread, n_cand)
    state = int(np.argmin(dps[-1]))
    for i in range(len(cols) - 1, -1, -1):
        x = cols[i]
        cl = cands[x]
        if 0 <= state < len(cl):
            _, fit = cl[state]
            y[x] = fit.center(defn)
            contrast[x] = fit.contrast
            fwhm[x] = fit.fwhm
            nearby[x] = fit.nearby_bright
            spread[x] = spread_of(fit)
        state = int(parents[i][state])
        if state < 0:
            break
    return TrackResult(y, contrast, fwhm, nearby, spread, n_cand)


def retrack(
    g: np.ndarray,
    g1: np.ndarray,
    cols: np.ndarray,
    defn: str,
    seed_x: int,
    seed_y: float,
    params: AutoInitParams | None = None,
) -> TrackResult:
    """选区内以一个种子列重新跟踪（界面的 Shift+F）。"""
    c = np.asarray(cols)
    xs = np.flatnonzero(c)
    if xs.size == 0:
        raise ValueError("重跟踪的选区为空")
    return track(g, g1, int(xs[0]), int(xs[-1]), defn=defn, seeds=[(int(seed_x), float(seed_y))],
                 params=params)
