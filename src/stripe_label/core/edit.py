"""标注状态与全部编辑操作。

纯函数/纯状态，不碰界面、不读图像——图像相关的操作（重算、重跟踪、换定义）
由调用方先算好值，再经 `apply_auto_values` 写入。

核心约定：**人工校正的值不会被自动操作覆盖。**
  - `pinned`（锁定列 = 控制点）：重算、重跟踪、换定义、沿用上一帧都跳过；
  - 平移的渐变过渡、平滑只作用于 auto 列；
  - 选区内的显式编辑（平移、插值）会覆盖该列并记为 manual；
  - 人删掉的列（`SRC_CUT`）不会被连线或重算填回来。

连线：一张图的标注是一条（或几条）由控制点连成的线，线经过的列都算标了。
新设的控制点自动和两侧的控制点连起来（`connect_point`），挪动控制点时两侧的连线跟着动
（`relink_point`）；条纹断开的地方用 `cut_links` 只删掉那一段连线，两端的控制点保留。
"""

from __future__ import annotations

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.signal import savgol_filter

# 来源编码常量定义在 io.py；在这里再导出一次，调用方统一从本模块取
from .io import SRC_AUTO, SRC_CUT, SRC_INTERP, SRC_INVALID, SRC_MANUAL  # noqa: F401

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


# ---- 连线：控制点之间的线 ----

def _links(st: LabelState) -> tuple[np.ndarray, np.ndarray]:
    """全部控制点的列号，以及相邻控制点之间每条连线是否被人断开。"""
    pins = np.flatnonzero(st.pinned & np.isfinite(st.y))
    cut = np.array([bool((st.src[a + 1:b] == SRC_CUT).any()) for a, b in zip(pins[:-1], pins[1:])],
                   dtype=bool)
    return pins, cut


def _chain_nodes(st: LabelState, a: int, b: int) -> np.ndarray:
    """连线 (a, b) 所在的那条链上的全部控制点：沿相邻控制点延伸，断开处停。"""
    pins, cut = _links(st)
    i = int(np.flatnonzero((pins[:-1] == a) & (pins[1:] == b))[0])
    lo = i
    while lo > 0 and not cut[lo - 1]:
        lo -= 1
    hi = i
    while hi < cut.size and not cut[hi]:
        hi += 1
    return pins[lo:hi + 1]


def _fill_link(st: LabelState, a: int, b: int, codes: tuple[int, ...]) -> int:
    """连线 (a, b) 中间来源在 ``codes`` 里的列，按所在链的控制点做单调三次插值重新取值。

    两个控制点时就是直线。返回改动的列数。
    """
    m = np.zeros(st.W, dtype=bool)
    m[a + 1:b] = True
    m &= np.isin(st.src, codes) & ~st.pinned
    xs = np.flatnonzero(m)
    if xs.size == 0:
        return 0
    nodes = _chain_nodes(st, a, b)
    if nodes.size < 2:
        return 0
    st.y[xs] = PchipInterpolator(nodes.astype(np.float64), st.y[nodes])(xs.astype(np.float64))
    st.src[xs] = SRC_INTERP
    return int(xs.size)


def _neighbor_links(st: LabelState, x: int) -> list[tuple[int, int]]:
    """控制点 x 与左右相邻控制点之间的连线（断开的不算）。"""
    pins, cut = _links(st)
    where = np.flatnonzero(pins == x)
    if where.size == 0:
        return []
    i = int(where[0])
    out = []
    if i > 0 and not cut[i - 1]:
        out.append((int(pins[i - 1]), x))
    if i + 1 < pins.size and not cut[i]:
        out.append((x, int(pins[i + 1])))
    return out


def connect_point(st: LabelState, x: int) -> int:
    """新设了控制点 x 之后，把它和左右相邻的控制点连起来。

    连线中间还没有值的列（`SRC_INVALID`）按这条链的控制点插值填上；已经有值的列不动
    （量出来的比插出来的好）。连线里有人删掉的列（`SRC_CUT`）就不连——断开过的地方
    不会因为别处加了一个点又接上。不压撤销，跟设点算同一步。返回填上的列数。
    """
    n = 0
    for a, b in _neighbor_links(st, x):
        n += _fill_link(st, a, b, (SRC_INVALID,))
    return n


def relink_point(st: LabelState, x: int) -> int:
    """控制点 x 挪动之后，两侧连线里由插值来的列跟着重算。返回改动的列数。"""
    n = 0
    for a, b in _neighbor_links(st, x):
        n += _fill_link(st, a, b, (SRC_INTERP,))
    return n


def cut_links(st: LabelState, cols: np.ndarray) -> int:
    """断开：选区碰到的每一段连线（两个相邻控制点之间的线）整段删掉，两端的控制点保留。

    中间的列标为无效并记 `SRC_CUT`。选区里没有任何连线时不动。返回断开的连线数。
    """
    pins, _cut = _links(st)
    m = np.zeros(st.W, dtype=bool)
    n = 0
    for a, b in zip(pins[:-1].tolist(), pins[1:].tolist()):
        if b - a > 1 and cols[a + 1:b].any():
            m[a + 1:b] = True
            n += 1
    if n:
        set_invalid(st, m)
    return n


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
    """删除第 x 列的控制点：回到自动值（有）；原来在一条连线中间的，这一列取连线的值；否则置无效。"""
    x = int(np.clip(x, 0, st.W - 1))
    if not st.pinned[x]:
        return False
    links = _neighbor_links(st, x)
    st.push_undo()
    st.pinned[x] = False
    if (len(links) == 2 and 0 < x < st.W - 1
            and np.isfinite(st.y[x - 1]) and np.isfinite(st.y[x + 1])):
        st.src[x] = SRC_INTERP                     # 两侧本来是连着的：删掉这个点，两侧直接连起来
        _fill_link(st, links[0][0], links[1][1], (SRC_INTERP,))
    elif np.isfinite(st.y_auto[x]):
        st.y[x] = st.y_auto[x]                     # 链的一头：这一列的值留着，只是不再是控制点
        st.src[x] = SRC_AUTO
    else:
        st.y[x] = np.nan
        st.src[x] = SRC_INVALID
    return True


def interpolate_span(st: LabelState, cols: np.ndarray) -> bool:
    """选区内以锁定列为节点做单调三次插值（PCHIP），其余列记 interp。

    只填第一个和最后一个控制点之间的列；选区里第一个点左边、最后一个点右边不动
    （外推会飞出去）。节点少于 2 个不动。
    """
    nodes = np.flatnonzero(cols & st.pinned & np.isfinite(st.y))
    if nodes.size < 2:
        return False
    sel = np.flatnonzero(cols)
    inner = sel[(~st.pinned[sel]) & (sel >= nodes[0]) & (sel <= nodes[-1])]
    if inner.size == 0:
        return False
    st.push_undo()
    f = PchipInterpolator(nodes.astype(np.float64), st.y[nodes])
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
    # 没算出来的列回到"没有值"；人删掉的列（CUT）仍然记着，别因为重算丢了"这里是断开的"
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
    """把选区内的列标为无效（这些列不写入有效范围），记为人删掉的（`SRC_CUT`）。返回置无效的列数。"""
    m = cols & np.isfinite(st.y)
    if not m.any():
        return 0
    st.push_undo()
    st.y_prev[m] = st.y[m]
    st.y[m] = np.nan
    st.y_auto[m] = np.nan
    st.src[m] = SRC_CUT
    st.pinned[m] = False
    return int(m.sum())


def restore_invalid(st: LabelState, cols: np.ndarray) -> int:
    """把选区内此前被标无效的列恢复成之前的值（auto）。返回恢复的列数。"""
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
