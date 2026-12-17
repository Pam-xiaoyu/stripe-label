"""单张图的文档模型：装载（自动初值/旧标注/参照线）与全部编辑操作。

不依赖 Qt——界面层只读它的状态、调用它的方法；测试也直接驱动它。
装载与操作逻辑从研究仓库的 `scripts/label_stripe.py` 移植，行为一致。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import io as lio
from .autoinit import track
from .defs import fit_at, prep_derivs
from .edit import (
    SRC_AUTO,
    SRC_INVALID,
    LabelState,
    alerts,
    apply_auto_values,
    copy_previous,
    interpolate_span,
    line_fill,
    restore_invalid,
    set_invalid,
    set_point,
    shift_span,
    smooth_span,
)
from .project import Project, label_path_for, meta_path_for, reference_path_for

#: 全宽标注的边距（列）：条纹在图像最边缘处可能被裁掉，留几列不标
SPAN_MARGIN = 6
#: 低于这个有效比例就用更低的 prominence 重试
RELAX_RATIO = 0.3
RELAX_PROMINENCE = 25.0


def read_image(path: str | Path) -> np.ndarray:
    """读灰度图，兼容中文路径（不用 cv2.imread）。"""
    buf = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"图像解码失败：{path}")
    return img


@dataclass
class ImageDoc:
    """一张图的工作状态。``st`` 是 `LabelState`（核心编辑模型）。"""

    name: str
    index: int
    total: int
    img: np.ndarray                      # 灰度 uint8
    g1: np.ndarray                       # 一阶导数（prep_derivs）
    st: LabelState
    span: tuple[int, int]                # 标注范围（全宽 = 边距..W-边距）
    img_f: np.ndarray = field(default=None, repr=False)
    old_y: np.ndarray | None = None      # 参照旧标注
    prev_y: np.ndarray | None = None     # 上一帧
    alt_defs: dict = field(default_factory=dict)     # band / ridge 参考线
    quality_nearby: np.ndarray | None = None
    quality_spread: np.ndarray | None = None
    selection: tuple[int, int] | None = None
    cur_col: int = 0
    reviewed: bool = False
    dirty: bool = False
    annotator: str = ""
    label_file: Path | None = None
    meta_file: Path | None = None
    status: str = ""
    view: object | None = None          # UI 侧共享的 ViewState（core 不使用）
    project: Project | None = None      # 所属项目（save 用它的 settings）
    params: dict = field(default_factory=lambda: {"taper": 20, "refit_win": 8, "prominence": 60})

    # ---- 基本量 ----

    @property
    def W(self) -> int:
        return self.st.W

    @property
    def H(self) -> int:
        return self.img.shape[0]

    def alerts_mask(self) -> np.ndarray:
        return alerts(self.st, self.quality_nearby, self.quality_spread)

    def valid_span(self) -> tuple[int, int]:
        cols = self.st.valid_cols()
        if cols.size == 0:
            return self.span
        return int(cols[0]), int(cols[-1])

    def sel_mask(self) -> np.ndarray | None:
        if self.selection is None:
            return None
        m = np.zeros(self.W, dtype=bool)
        m[self.selection[0]:self.selection[1] + 1] = True
        return m

    # ---- 编辑操作（核心六个 + 更多）----

    def set_point(self, x: int, value: float, pin: bool = True) -> None:
        set_point(self.st, int(np.clip(x, 0, self.W - 1)), float(value), pin=pin)
        self.dirty = True

    def snap_value(self, x: int, row: float) -> float:
        """人指位置、算法定小数：点击处 ±6 行内按当前定义取中心。"""
        fit = fit_at(self.img_f, self.g1, x, float(row))
        if fit is not None:
            v = fit.center(self.st.defn)
            if np.isfinite(v) and abs(v - row) <= 6.0:
                return float(v)
        return float(row)

    def interpolate_sel(self) -> bool:
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return False
        ok = interpolate_span(self.st, m)
        if ok:
            self.dirty = True
            self.refresh_quality()
        return ok

    def shift_sel(self, dy: float, taper: int | None = None) -> None:
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return
        shift_span(self.st, m, float(dy), taper=int(self.params["taper"] if taper is None else taper))
        self.dirty = True

    def delete_sel(self) -> int:
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        n = set_invalid(self.st, m)
        self.dirty = True
        return n

    def restore_sel(self) -> int:
        m = self.sel_mask()
        if m is None:
            return 0
        n = restore_invalid(self.st, m)
        self.dirty = True
        return n

    def invalid_toggle_sel(self) -> str:
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return ""
        if (self.st.src[m] != SRC_INVALID).any():
            n = set_invalid(self.st, m)
            self.dirty = True
            return f"invalidated {n}"
        n = restore_invalid(self.st, m)
        self.dirty = True
        return f"restored {n}"

    def smooth_sel(self) -> int:
        m = self.sel_mask()
        if m is None:
            return 0
        n = smooth_span(self.st, m, window=9)
        if n:
            self.dirty = True
            self.refresh_quality()
        return n

    def line_fill_sel(self) -> bool:
        m = self.sel_mask()
        if m is None:
            return False
        ok = line_fill(self.st, m)
        if ok:
            self.dirty = True
        return ok

    def copy_prev(self) -> tuple[int, np.ndarray, np.ndarray] | None:
        if self.prev_y is None:
            self.status = "no_prev"
            return None
        res = copy_previous(self.st, self.prev_y)
        self.dirty = True
        return res

    # ---- 自动操作 ----

    def refit_span(self) -> int:
        """框选区域在当前值附近重算（F）。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        y_new = np.full(self.W, np.nan)
        r = int(self.params["refit_win"])
        for x in np.flatnonzero(m):
            y0 = self.st.y[x] if np.isfinite(self.st.y[x]) else self.st.y_auto[x]
            if not np.isfinite(y0):
                continue
            f = fit_at(self.img_f, self.g1, int(x), float(y0), r=r)
            if f is not None and f.ok and np.isfinite(f.center(self.st.defn)):
                y_new[x] = f.center(self.st.defn)
        apply_auto_values(self.st, m, y_new)
        self.dirty = True
        self.refresh_quality()
        return int(np.isfinite(y_new).sum())

    def retrack_span(self) -> bool:
        """以种子列（当前列）重新跟踪框选区域（Shift+F）。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return False
        if not np.isfinite(self.st.y[self.cur_col]):
            self.status = "no_seed"
            return False
        xs = np.flatnonzero(m)
        tr = track(self.img_f, self.g1, int(xs[0]), int(xs[-1]), defn=self.st.defn,
                   seeds=[(int(self.cur_col), float(self.st.y[self.cur_col]))],
                   prominence=float(self.params["prominence"]))
        apply_auto_values(self.st, m, tr.y)
        self.dirty = True
        self.refresh_quality()
        return True

    def extend_span(self, refresh: bool = True) -> bool:
        """扩展到整条条纹：只在两侧缺口列上跟踪，不重算中间已有标注的列。"""
        cols = self.st.valid_cols()
        full_lo, full_hi = SPAN_MARGIN, self.W - 1 - SPAN_MARGIN
        if cols.size == 0:
            return False
        xa, xb = self.span
        if xa <= full_lo + 4 and xb >= full_hi - 4:
            self.status = "already_full"
            return False
        did = False
        if xa > full_lo + 4:                       # 左侧缺口
            tr = track(self.img_f, self.g1, full_lo, int(cols[0]) - 1, defn=self.st.defn,
                       seeds=[(int(cols[0]), float(self.st.y[cols[0]]))],
                       col_range=(full_lo, int(cols[0])))
            m = np.zeros(self.W, dtype=bool)
            m[full_lo:int(cols[0])] = True
            apply_auto_values(self.st, m, tr.y)
            did = True
        if xb < full_hi - 4:                       # 右侧缺口
            tr = track(self.img_f, self.g1, int(cols[-1]) + 1, full_hi, defn=self.st.defn,
                       seeds=[(int(cols[-1]), float(self.st.y[cols[-1]]))],
                       col_range=(int(cols[-1]) - 1, full_hi))
            m = np.zeros(self.W, dtype=bool)
            m[int(cols[-1]) + 1:full_hi + 1] = True
            apply_auto_values(self.st, m, tr.y)
            did = True
        self.span = (full_lo, full_hi)
        self.dirty = True
        if refresh:
            self.refresh_quality()
        return did

    def refresh_quality(self) -> None:
        """沿当前线算 band/ridge 参考线和质量数组；顺带补回 auto 列缺失的 y_auto。

        只对 auto 且有效的列做拟合：告警里 `nearby`/`spread` 只作用于 auto 列
        （manual/interp 列不会被判"有更亮结构"或"定义有争议"），人工改过的列
        不参与拟合，一张 1920 广的图省掉一半以上的拟合。
        """
        band = np.full(self.W, np.nan)
        ridge = np.full(self.W, np.nan)
        nearby = np.zeros(self.W, dtype=bool)
        spread = np.zeros(self.W, dtype=np.float64)
        auto = self.st.src == SRC_AUTO
        valid = np.isfinite(self.st.y)
        xs = np.flatnonzero(valid & auto)
        for x in xs:
            f = fit_at(self.img_f, self.g1, int(x), float(self.st.y[x]))
            if f is None:
                continue
            band[x] = f.band
            ridge[x] = f.ridge
            nearby[x] = f.nearby_bright
            spread[x] = max(
                abs(f.midline - f.band) if np.isfinite(f.midline) and np.isfinite(f.band) else 0.0,
                abs(f.midline - f.ridge) if np.isfinite(f.midline) and np.isfinite(f.ridge) else 0.0,
            )
        self.alt_defs = {"band": band, "ridge": ridge}
        self.quality_nearby = nearby
        self.quality_spread = spread
        missing_auto = auto & valid & ~np.isfinite(self.st.y_auto)
        for x in np.flatnonzero(missing_auto):
            f = fit_at(self.img_f, self.g1, int(x), float(self.st.y[x]))
            if f is not None and np.isfinite(f.center(self.st.defn)):
                self.st.y_auto[x] = f.center(self.st.defn)

    # ---- 保存 ----

    def save(self, reviewed: bool | None = None) -> Path:
        """保存标注与元数据（路径在装载时已定，与图像严格同名）。"""
        from .io import save_meta, save_v2

        lp = self.label_file
        mf = self.meta_file
        label_set = "gt_v2"
        if self.project is not None:
            label_set = self.project.settings.get("label_set", "gt_v2")
        comment = {
            "label_set": label_set,
            "def": self.st.defn,
            "annotator": self.annotator,
            "source_image": self.name,
        }
        x1, x2 = save_v2(lp, self.st.y, comment=comment)
        self.span = (x1, x2)
        want_reviewed = bool(self.st.reviewed if reviewed is None else reviewed)
        save_meta(lp, mf, self.st.src, self.st.pinned, self.st.defn,
                  reviewed=want_reviewed,
                  extra={"annotator": self.annotator,
                         "span": [int(self.span[0]), int(self.span[1])]})
        self.st.reviewed = want_reviewed
        self.st.dirty = False
        self.dirty = False
        self.status = "saved"
        return lp


# ---- 装载 ----


def _auto_init(img: np.ndarray, g1: np.ndarray, old_y: np.ndarray | None,
               full_span: tuple[int, int]) -> tuple[np.ndarray, str]:
    x1, x2 = full_span
    tr = track(img, g1, x1, x2)
    if int(np.isfinite(tr.y).sum()) >= RELAX_RATIO * (x2 - x1 + 1):
        return tr.y.copy(), "track"
    tr = track(img, g1, x1, x2, prominence=RELAX_PROMINENCE)
    if np.isfinite(tr.y).any():
        return tr.y.copy(), "relaxed"
    if old_y is not None and np.isfinite(old_y).any():
        return old_y.copy(), "oldgt"
    return np.full(img.shape[1], np.nan), "none"


def open_document(
    project: Project,
    img_path: Path,
    index: int,
    images: list[Path],
    prev_labels: np.ndarray | None = None,
    definition: str | None = None,
    annotator: str = "",
) -> ImageDoc:
    """装载一张图：已有标注就加载，没有就自动初值；淡条纹宽松重试，再不行旧线兜底。"""
    img = read_image(img_path)
    g1 = prep_derivs(img)
    H, W = img.shape
    defn = definition or project.settings.get("definition", "midline")
    annotator = annotator or str(project.settings.get("annotator", ""))
    st = LabelState(W, defn=defn)
    full_span = (SPAN_MARGIN, W - 1 - SPAN_MARGIN)
    span = full_span

    lp = label_path_for(project, img_path)
    mf = meta_path_for(project, img_path)
    meta = lio.load_meta(lp, meta_file=mf)
    src_mode = "new"
    if lp.is_file():
        y, xa, xb = lio.load_v2(lp, width=W, max_y=H)
        span = (xa, xb)
        st.y = y
        st.src = np.where(np.isfinite(y), SRC_AUTO, SRC_INVALID).astype(np.uint8)
        if meta:
            st.defn = meta.get("def", st.defn)
            st.reviewed = bool(meta.get("reviewed"))
            st.src = lio.decode_rle(meta.get("src", []), W)
            st.pinned = np.zeros(W, dtype=bool)
            st.pinned[np.asarray(meta.get("pinned", []), dtype=int)] = True
            # 元数据里显式记录的标注范围优先：全宽文件两端可能有没检出的段，
            # 只看端点会把它们误判成"旧的坡口窄标注"
            sp = meta.get("span")
            if isinstance(sp, (list, tuple)) and len(sp) == 2:
                span = (int(sp[0]), int(sp[1]))
        src_mode = "loaded"

    old_y = None
    rp = reference_path_for(project, img_path)
    if rp is not None and rp.is_file() and rp != lp:
        try:
            old_y, _ = lio.parse_annotation(rp, width=W, max_y=H)
        except ValueError:
            old_y = None

    if not st.valid.any():
        y_auto, mode = _auto_init(img.astype(np.float64), g1, old_y, full_span)
        apply_auto_values(st, np.ones(W, dtype=bool), y_auto)
        span = full_span
        src_mode = f"auto:{mode}"

    doc = ImageDoc(
        name=img_path.name, index=index, total=len(images), img=img, g1=g1, st=st,
        span=span, img_f=img.astype(np.float64), old_y=old_y, prev_y=prev_labels,
        cur_col=int(np.clip(W // 2, 0, W - 1)),
        reviewed=st.reviewed, annotator=annotator,
        label_file=lp, meta_file=mf, project=project,
    )
    doc.status = src_mode

    # 全宽决策：未复核的窄标注自动扩展；已复核的提示手动扩展。
    # 扩展时先不算质量（refresh=False），由下面的 refresh_quality 一次算完。
    cols = st.valid_cols()
    if cols.size:
        xa, xb = span
        if xa > full_span[0] + 4 or xb < full_span[1] - 4:
            if st.reviewed:
                doc.status = "narrow_span"
            else:
                doc.extend_span(refresh=False)
    doc.refresh_quality()
    vcols = st.valid_cols()
    if vcols.size:
        doc.cur_col = int(np.clip(int(np.median(vcols)), 0, W - 1))
    return doc


# 说明：不再用全局"当前项目"句柄——每张图的文档自己持有 project 引用
#（app 打开项目时经 open_document 传入），便于多窗口与测试隔离。
