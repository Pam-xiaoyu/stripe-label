"""标注状态与全部编辑操作。

纯函数/纯状态，不碰界面、不读图像——图像相关的操作（重算、重跟踪、换定义）
由调用方先算好值，再经 `apply_auto_values` 写入。

核心约定：**人工校正的值不会被自动操作覆盖。**
  - `pinned`（锁定列 = 控制点）：重算、重跟踪、换定义、沿用上一帧都跳过；
  - 平移的渐变过渡、平滑只作用于 auto 列；
  - 选区内的显式编辑（平移、插值）会覆盖该列并记为 manual；
  - 人删掉的线（`SRC_CUT`）：画面上不再画、保存时不写入，自动操作也不会把它接回来。

**显示的线就是标注**：线上经过、文件里还没有的列（两个有效列之间没被删掉的空列），保存时按显示的
直线写入（`displayed_line`）；被人删掉的那一段例外。
"""

from __future__ import annotations

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.signal import savgol_filter

# 来源编码常量定义在 io.py；在这里再导出一次，调用方统一从本模块取
from .io import (  # noqa: F401
    SRC_AUTO, SRC_CUT, SRC_INTERP, SRC_INVALID, SRC_LINE, SRC_MANUAL,
)

UNDO_CAP = 300
#: 常数段告警的最短长度（列）。全宽标注时两侧的直线段本来就是平的，
#: 阈值放宽避免把"货真价实的直线段"当告警；真正要抓的是拐角被画成横穿线。
CONST_RUN_MIN = 150


class LabelState:
    """一张图的标注状态。``y`` 是 [W] 亚像素行号，NaN=无效。"""

    def __init__(self, width: int, defn: str = "midline"):
        self.W = int(width)
        self.y = np.full(self.W, np.nan)
        self.y_auto = np.full(self.W, np.nan)      # 最近一次自动值（按当前定义）
        self.y_prev = np.full(self.W, np.nan)      # 标无效前的值（恢复用，内存态）
        self.src = np.full(self.W, SRC_INVALID, dtype=np.uint8)
        self.pinned = np.zeros(self.W, dtype=bool)
        self.defn = defn
        self.reviewed = False
        self.dirty = False
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []

    # ---- 撤销 / 重做 ----

    def _snapshot(self) -> tuple:
        return (self.y.copy(), self.y_auto.copy(), self.y_prev.copy(),
                self.src.copy(), self.pinned.copy())

    def push_undo(self) -> None:
        self._undo.append(self._snapshot())
        if len(self._undo) > UNDO_CAP:
            self._undo.pop(0)
        self._redo.clear()
        self.dirty = True

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snapshot())
        self.y, self.y_auto, self.y_prev, self.src, self.pinned = self._undo.pop()
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snapshot())
        self.y, self.y_auto, self.y_prev, self.src, self.pinned = self._redo.pop()
        self.dirty = True
        return True

    @property
    def valid(self) -> np.ndarray:
        return np.isfinite(self.y)

    def valid_cols(self) -> np.ndarray:
        return np.flatnonzero(self.valid)


def _auto_cols(st: LabelState, cols: np.ndarray) -> np.ndarray:
    """选区内可被自动操作改动的列：非锁定、当前是 auto、有值。"""
    return cols & ~st.pinned & (st.src == SRC_AUTO) & np.isfinite(st.y)


def shift_span(st: LabelState, cols: np.ndarray, dy: float, taper: int = 20) -> bool:
    """选区（bool [W]）内非锁定、有值的列整体加 dy（记 manual）。

    两端各 ``taper`` 列做余弦渐变，只作用于 auto 列（y 与 y_auto 一起移，
    保持人工位移记账一致）；taper=0 时是硬台阶（拐角用）。
    """
    dy = float(dy)
    if dy == 0.0:
        return False
    sel = np.flatnonzero(cols)
    if sel.size == 0:
        return False
    a, b = int(sel[0]), int(sel[-1])
    st.push_undo()

    inner = cols & ~st.pinned & np.isfinite(st.y)
    st.y[inner] += dy
    st.src[inner] = SRC_MANUAL

    if taper > 0:
        T = int(taper)
        t = np.arange(1, T + 1, dtype=np.float64) / (T + 1)
        wl = 0.5 * (1.0 + np.cos(np.pi * (1.0 - t)))       # 1/(T+1) → T/(T+1)
        wr = wl[::-1]
        for start, w in ((a - T, wl), (b + 1, wr)):
            lo = max(start, 0)
            hi = min(start + T, st.W)
            if hi <= lo:
                continue
            wseg = w[lo - start : hi - start]
            m = np.zeros(st.W, dtype=bool)
            m[lo:hi] = True
            m &= _auto_cols(st, m)
            sel2 = np.flatnonzero(m)
            st.y[sel2] += dy * wseg[sel2 - lo]
            st.y_auto[sel2] += dy * wseg[sel2 - lo]
    return True


def set_point(st: LabelState, x: int, value: float, pin: bool = True) -> None:
    """把第 x 列设为给定值（manual），默认锁定为控制点。"""
    x = int(np.clip(x, 0, st.W - 1))
    st.push_undo()
    st.y[x] = float(value)
    st.y_auto[x] = float(value)          # 设点后自动基准跟随，人工位移清零
    st.src[x] = SRC_MANUAL
    st.pinned[x] = bool(pin)


def drag_point(st: LabelState, x: int, dy: float) -> bool:
    """拖动第 x 列的控制点（该列必须是锁定列）。

    不走 `shift_span`——它按设计跳过锁定列，控制点本身要直接改。
    """
    x = int(np.clip(x, 0, st.W - 1))
    if not st.pinned[x] or dy == 0.0:
        return False
    st.push_undo()
    st.y[x] += float(dy)
    st.src[x] = SRC_MANUAL
    return True


def delete_point(st: LabelState, x: int) -> bool:
    """删除第 x 列的控制点：回到自动值（有）或置无效。"""
    x = int(np.clip(x, 0, st.W - 1))
    if not st.pinned[x]:
        return False
    st.push_undo()
    st.pinned[x] = False
    if np.isfinite(st.y_auto[x]):
        st.y[x] = st.y_auto[x]
        st.src[x] = SRC_AUTO
    else:
        st.y[x] = np.nan
        st.src[x] = SRC_INVALID
    return True


def interpolate_span(st: LabelState, cols: np.ndarray) -> bool:
    """选区内以锁定列为节点做单调三次插值（PCHIP），其余列记 interp。

    节点少于 2 个不动。
    """
    nodes = np.flatnonzero(cols & st.pinned & np.isfinite(st.y))
    if nodes.size < 2:
        return False
    sel = np.flatnonzero(cols)
    inner = sel[(~st.pinned[sel])]
    if inner.size == 0:
        return False
    st.push_undo()
    f = PchipInterpolator(nodes.astype(np.float64), st.y[nodes], extrapolate=True)
    st.y[inner] = f(inner.astype(np.float64))
    st.src[inner] = SRC_INTERP
    return True


def apply_auto_values(st: LabelState, cols: np.ndarray, y_new: np.ndarray) -> None:
    """把自动算的值写进选区（跳过锁定列）；没算出的列置无效。src=auto。

    重算（F）、重跟踪（Shift+F）、换定义重算都走这里——这是自动值进状态的唯一入口。
    """
    y_new = np.asarray(y_new, dtype=np.float64)
    if y_new.shape != (st.W,):
        raise ValueError(f"y_new 形状 {y_new.shape}，期望 ({st.W},)")
    m = cols & ~st.pinned
    ok = m & np.isfinite(y_new)
    bad = m & ~np.isfinite(y_new)
    st.push_undo()
    st.y[ok] = y_new[ok]
    st.y_auto[ok] = y_new[ok]
    st.src[ok] = SRC_AUTO
    st.y[bad] = np.nan
    st.y_auto[bad] = np.nan
    # 没算出来的列回到"没有值"；人删掉的线（CUT）仍然记着，别因为重算又接回来
    st.src[bad] = np.where(st.src[bad] == SRC_CUT, SRC_CUT, SRC_INVALID)


def smooth_span(st: LabelState, cols: np.ndarray, window: int = 9, order: int = 2) -> int:
    """Savitzky–Golay 平滑选区内的 auto 列。返回平滑的列数。

    只对长度 ≥ window 的连续 auto 段做；manual / interp / pinned / 无效列不动。
    """
    m = _auto_cols(st, cols)
    if not m.any():
        return 0
    st.push_undo()
    n_done = 0
    starts = np.flatnonzero(np.diff(np.concatenate([[0], m.astype(np.int8)])) == 1)
    ends = np.flatnonzero(np.diff(np.concatenate([m.astype(np.int8), [0]])) == -1)
    for a, b in zip(starts, ends):
        seg = slice(a, b)
        n = b - a
        w = min(int(window), n if n % 2 == 1 else n - 1)
        if w % 2 == 0:
            w -= 1
        if w <= order:
            continue
        vals = savgol_filter(st.y[seg], w, order, mode="interp")
        st.y[seg] = vals
        st.y_auto[seg] = vals
        n_done += b - a
    return n_done


def line_fill(st: LabelState, cols: np.ndarray) -> bool:
    """选区两端（选区内最外侧的有效列）之间线性插值，记 interp。"""
    sel = np.flatnonzero(cols & np.isfinite(st.y))
    if sel.size < 2:
        return False
    xa, xb = int(sel[0]), int(sel[-1])
    if xb - xa < 2:
        return False
    st.push_undo()
    inner = np.arange(xa + 1, xb)
    t = (inner - xa) / (xb - xa)
    st.y[inner] = (1 - t) * st.y[xa] + t * st.y[xb]
    st.src[inner] = SRC_INTERP
    return True


def set_invalid(st: LabelState, cols: np.ndarray) -> int:
    """把选区内的线删掉，记为人删掉的（`SRC_CUT`）。返回删掉的列数。

    有值的列记下原值（恢复用）并置无效；本来就没有值、只是被线跨过去的空列也记上——
    不然画面上还会连过去、保存时还会写入。
    """
    m = cols & (st.src != SRC_CUT)
    if not m.any():
        return 0
    st.push_undo()
    had = m & np.isfinite(st.y)
    st.y_prev[had] = st.y[had]
    st.y[m] = np.nan
    st.y_auto[m] = np.nan
    st.src[m] = SRC_CUT
    st.pinned[m] = False
    return int(m.sum())


def restore_invalid(st: LabelState, cols: np.ndarray) -> int:
    """把选区内此前被删掉的线恢复成之前的值（auto）。返回恢复的列数。"""
    m = cols & ((st.src == SRC_INVALID) | (st.src == SRC_CUT)) & np.isfinite(st.y_prev)
    if not m.any():
        return 0
    st.push_undo()
    st.y[m] = st.y_prev[m]
    st.y_auto[m] = st.y_prev[m]
    st.src[m] = SRC_AUTO
    return int(m.sum())


def copy_previous(
    st: LabelState, prev_y: np.ndarray, search: int = 20
) -> tuple[int, np.ndarray, np.ndarray]:
    """沿用上一帧：在 ±``search`` 列内找最优整体横移 dx，非锁定列取 prev_y[x+dx]。

    返回 ``(dx, changed, highlight)``：changed = 采纳了上一帧值的列；
    highlight = 与原值差超过 2 px 的列（提示人工看一眼）。
    与原 auto 值差 ≤0.5 px 的 auto 列保持 auto（只更新值），其余记 manual。
    """
    prev_y = np.asarray(prev_y, dtype=np.float64)
    cur = st.y
    best_dx, best_err = 0, np.inf
    # 按 |dx| 升序遍历：误差打平时取横移小的（避免无谓的大幅横移）
    for dx in sorted(range(-int(search), int(search) + 1), key=lambda d: (abs(d), d)):
        src = np.roll(prev_y, -dx)               # src[x] = prev_y[(x+dx) % W]
        ok = np.isfinite(cur) & np.isfinite(src)
        if ok.sum() < 30:
            continue
        err = float(np.median(np.abs(src[ok] - cur[ok])))
        if err < best_err:
            best_err, best_dx = err, dx
    adopted = np.roll(prev_y, -best_dx)          # adopted[x] = prev_y[(x+best_dx) % W]
    m = (~st.pinned) & np.isfinite(adopted)
    st.push_undo()
    highlight = m & np.isfinite(cur) & (np.abs(adopted - cur) > 2.0)
    keep_auto = m & (st.src == SRC_AUTO) & np.isfinite(st.y_auto) & (
        np.abs(adopted - np.nan_to_num(st.y_auto, nan=1e9)) <= 0.5)
    changed = m & (~np.isfinite(cur) | (np.abs(adopted - np.nan_to_num(cur, nan=1e9)) > 0.05))
    st.y[m] = adopted[m]
    st.y_auto[keep_auto] = adopted[keep_auto]
    st.src[m & ~keep_auto & np.isfinite(st.y)] = SRC_MANUAL
    return best_dx, changed, highlight


def set_range(st: LabelState, x1: int, x2: int) -> None:
    """端点调整：``[x1, x2]`` 之外的列置无效；范围内的"曾无效"列恢复（有值才恢复）。"""
    x1 = int(np.clip(x1, 0, st.W - 1))
    x2 = int(np.clip(x2, x1, st.W - 1))
    st.push_undo()
    out = np.zeros(st.W, dtype=bool)
    out[:x1] = True
    out[x2 + 1:] = True
    set_invalid(st, out)
    inn = np.zeros(st.W, dtype=bool)
    inn[x1 : x2 + 1] = True
    restore_invalid(st, inn)


# ---- 显示的线就是标注 ----

def displayed_line(y: np.ndarray, src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """显示的线：有效列的值，加上线上经过、没被删掉的空列（按两侧有效列连成的直线取值，记 `SRC_LINE`）。

    两个有效列之间如果有人删掉的列（`SRC_CUT`），只有没被删掉的那几段算线经过——画面上就是
    从有效列画到断开处为止。这些列没量过也没插值过，不算人工改动，纯自动值的标注保存后仍可重算。
    返回 ``(y, src)`` 的新数组，不改原来的。画线和保存都用它，看到的就是存下的。
    """
    y = np.array(y, dtype=np.float64)
    src = np.array(src, dtype=np.uint8)
    v = np.flatnonzero(np.isfinite(y))
    for a, b in zip(v[:-1].tolist(), v[1:].tolist()):
        if b - a <= 1:
            continue
        free = np.flatnonzero(src[a + 1:b] != SRC_CUT) + a + 1      # 没被删掉的空列
        if free.size == 0:
            continue
        t = (free - a) / (b - a)
        y[free] = (1.0 - t) * y[a] + t * y[b]
        src[free] = SRC_LINE
    return y, src


def alerts(
    st: LabelState,
    nearby: np.ndarray | None = None,
    spread: np.ndarray | None = None,
    spread_thresh: float = 1.5,
) -> np.ndarray:
    """告警列（bool [W]）：标得可疑、值得看一眼的列。只提示，不拦保存。

    ① 相邻有效列跳变 > 3 px；② ≥30 列的常数段（auto/interp 列）；
    ③ auto 且近旁有更亮结构；④ auto 且三种定义差 > 1.5 px。
    """
    a = np.zeros(st.W, dtype=bool)
    y = st.y
    ok = np.isfinite(y)
    d = np.full(st.W, np.nan)
    both = ok[1:] & ok[:-1]
    d[1:][both] = y[1:][both] - y[:-1][both]
    a |= np.abs(np.nan_to_num(d, nan=0.0)) > 3.0

    # 常数段：连续同值且整段没有 manual 列
    eq = np.zeros(st.W, dtype=bool)
    both = ok[1:] & ok[:-1]
    eq[1:][both] = y[1:][both] == y[:-1][both]
    i = 0
    while i < st.W:
        if not eq[i]:
            i += 1
            continue
        j = i
        while j + 1 < st.W and eq[j + 1]:
            j += 1
        run = slice(i, j + 2)                    # 相等差分段比点数多 1
        if (j + 1 - i) + 1 >= CONST_RUN_MIN and not np.any(st.src[run] == SRC_MANUAL):
            a[run] = True
        i = j + 1

    auto = st.src == SRC_AUTO
    if nearby is not None:
        a |= auto & np.asarray(nearby, dtype=bool)
    if spread is not None:
        a |= auto & (np.asarray(spread) > spread_thresh)
    return a
