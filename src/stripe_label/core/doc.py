"""单张图的文档模型：装载（自动初值 / 已有标注 / 参照线）与全部编辑操作。

不依赖 Qt——界面层只读它的状态、调用它的方法；保存和装载都是纯 Python + numpy，
可以放在后台线程里跑。界面层不直接改 ``st`` 里的数组，一律经这里的方法。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import io as lio
from .recovery import discard_recovery_copy, save_recovery_copy
from .autoinit import track
from .defs import fit_at, fit_many, prep_derivs
from .. import __version__
from .params import AutoInitParams
from .edit import (
    SRC_AUTO,
    SRC_INVALID,
    LabelState,
    alerts,
    apply_auto_values,
    connect_point,
    copy_previous,
    cut_links,
    interpolate_span,
    line_fill,
    relink_point,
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
    span: tuple[int, int]                # 标注范围（意图）：全宽 = 边距..W-1-边距
    img_f: np.ndarray = field(default=None, repr=False)
    old_y: np.ndarray | None = None      # 参照旧标注（只读）
    prev_y: np.ndarray | None = None     # 上一张图的标注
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
    status: str = ""                     # 最近一次操作的提示键（界面层翻译）
    project: Project | None = None       # 所属项目
    recovery_path: Path | None = None   # 上次保存失败时，暂存副本所在的目录（成功保存后清空）
    aip: AutoInitParams = field(default_factory=AutoInitParams)   # 自动初值参数（随项目）
    taper: int = 20                      # 平移选区时两端渐变的列数

    # ---- 基本量 ----

    @property
    def W(self) -> int:
        return self.st.W

    @property
    def H(self) -> int:
        return self.img.shape[0]

    def alerts_mask(self) -> np.ndarray:
        return alerts(self.st, self.quality_nearby, self.quality_spread)

    def sel_mask(self) -> np.ndarray | None:
        if self.selection is None:
            return None
        m = np.zeros(self.W, dtype=bool)
        m[self.selection[0]:self.selection[1] + 1] = True
        return m

    # ---- 人工操作 ----

    def set_point(self, x: int, value: float, pin: bool = True) -> None:
        """设一个控制点（默认锁定），并把它和两侧相邻的控制点连起来。"""
        x = int(np.clip(x, 0, self.W - 1))
        set_point(self.st, x, float(value), pin=pin)
        if pin:
            connect_point(self.st, x)
        self.dirty = True

    def relink_point(self, x: int) -> int:
        """控制点挪动之后，两侧连线里插值来的列跟着重算。"""
        n = relink_point(self.st, int(x))
        if n:
            self.dirty = True
        return n

    def snap_value(self, x: int, row: float) -> float:
        """人指位置、算法定小数：点击处 ±6 行内按当前定义取中心。"""
        fit = fit_at(self.img_f, self.g1, x, float(row), r=self.aip.fit_radius)
        if fit is not None:
            v = fit.center(self.st.defn)
            if np.isfinite(v) and abs(v - row) <= 6.0:
                return float(v)
        return float(row)

    def shift_sel(self, dy: float, taper: int | None = None) -> None:
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return
        shift_span(self.st, m, float(dy),
                   taper=int(self.taper if taper is None else taper))
        self.dirty = True

    def delete_sel(self) -> int:
        """选中区域整体删除（= 标无效）。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        n = set_invalid(self.st, m)
        self.dirty = True
        return n

    def invalid_toggle_sel(self) -> int:
        """选中区域在"无效 / 恢复"之间切换，返回改动的列数。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        if np.isfinite(self.st.y[m]).any():
            n = set_invalid(self.st, m)
            self.status = "invalidated"
        else:
            n = restore_invalid(self.st, m)
            self.status = "restored"
        self.dirty = True
        return n

    def cut_sel(self) -> int:
        """断开（B）：选区碰到的每一段连线整段删掉，两端控制点保留。返回断开的连线数。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        n = cut_links(self.st, m)
        if n:
            self.dirty = True
            self.refresh_quality()
        return n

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
        """沿用上一张图的标注；返回 (横移, 采纳的列, 差异 >2 px 的列)。"""
        if self.prev_y is None:
            self.status = "no_prev"
            return None
        res = copy_previous(self.st, self.prev_y)
        self.dirty = True
        return res

    # ---- 自动操作（都不会覆盖人工设的值和控制点）----

    def refit_span(self) -> int:
        """选中区域在当前位置附近重算（F）。返回重算出的列数。"""
        m = self.sel_mask()
        if m is None:
            self.status = "no_selection"
            return 0
        y0 = np.where(np.isfinite(self.st.y), self.st.y, self.st.y_auto)
        xs = np.flatnonzero(m & np.isfinite(y0))
        y_new = np.full(self.W, np.nan)
        if xs.size:
            fc = fit_many(self.img_f, self.g1, xs, y0[xs], r=self.aip.refit_radius)
            y_new[xs] = np.where(fc.ok, fc.center(self.st.defn), np.nan)
        apply_auto_values(self.st, m, y_new)
        self.dirty = True
        self.refresh_quality()
        return int(np.isfinite(y_new[xs]).sum()) if xs.size else 0

    def retrack_span(self) -> bool:
        """以当前列为中心值重新跟踪选中区域（Shift+F）。"""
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
                   params=self.aip)
        apply_auto_values(self.st, m, tr.y)
        self.dirty = True
        self.refresh_quality()
        return True

    def extend_span(self) -> bool:
        """扩展到整条条纹：只跟踪两侧缺口，不重算中间已有的列。

        没有任何列的值变化时不算修改（缺口里本来就没有条纹）。
        """
        cols = self.st.valid_cols()
        full_lo, full_hi = SPAN_MARGIN, self.W - 1 - SPAN_MARGIN
        if cols.size == 0:
            return False
        xa, xb = self.span
        if xa <= full_lo + 4 and xb >= full_hi - 4:
            self.status = "already_full"
            return False
        before = self.st.y.copy()
        if xa > full_lo + 4:                       # 左侧缺口
            tr = track(self.img_f, self.g1, full_lo, int(cols[0]) - 1, defn=self.st.defn,
                       seeds=[(int(cols[0]), float(self.st.y[cols[0]]))],
                       col_range=(full_lo, int(cols[0])), params=self.aip)
            m = np.zeros(self.W, dtype=bool)
            m[full_lo:int(cols[0])] = True
            apply_auto_values(self.st, m, tr.y)
        if xb < full_hi - 4:                       # 右侧缺口
            tr = track(self.img_f, self.g1, int(cols[-1]) + 1, full_hi, defn=self.st.defn,
                       seeds=[(int(cols[-1]), float(self.st.y[cols[-1]]))],
                       col_range=(int(cols[-1]) - 1, full_hi), params=self.aip)
            m = np.zeros(self.W, dtype=bool)
            m[int(cols[-1]) + 1:full_hi + 1] = True
            apply_auto_values(self.st, m, tr.y)
        self.span = (full_lo, full_hi)
        if not np.array_equal(before, self.st.y, equal_nan=True):
            self.dirty = True
        self.refresh_quality()
        return True

    def refresh_quality(self) -> None:
        """沿当前线算 band/ridge 参考线和告警用的质量数组；补回 auto 列缺失的 y_auto。

        只对 auto 且有效的列拟合：``nearby``/``spread`` 两类告警只作用于 auto 列。
        """
        band = np.full(self.W, np.nan)
        ridge = np.full(self.W, np.nan)
        nearby = np.zeros(self.W, dtype=bool)
        spread = np.zeros(self.W, dtype=np.float64)
        auto = self.st.src == SRC_AUTO
        valid = np.isfinite(self.st.y)
        xs = np.flatnonzero(valid & auto)
        if xs.size:
            fc = fit_many(self.img_f, self.g1, xs, self.st.y[xs], r=self.aip.fit_radius)
            band[xs] = fc.band
            ridge[xs] = fc.ridge
            nearby[xs] = fc.nearby_bright
            spread[xs] = np.maximum(np.nan_to_num(np.abs(fc.midline - fc.band), nan=0.0),
                                    np.nan_to_num(np.abs(fc.midline - fc.ridge), nan=0.0))
            center = fc.center(self.st.defn)
            miss = ~np.isfinite(self.st.y_auto[xs]) & np.isfinite(center)
            self.st.y_auto[xs[miss]] = center[miss]
        self.alt_defs = {"band": band, "ridge": ridge}
        self.quality_nearby = nearby
        self.quality_spread = spread

    # ---- 保存 ----

    def save(self, reviewed: bool | None = None) -> Path:
        """保存标注与元数据。路径在装载时已定，与图像严格同名。

        元数据里的 ``span`` 记的是标注范围（意图），不是首末有效列：全宽标注在
        图像两端可能没有条纹，首末有效列会比范围窄。
        """
        from .io import save_meta, save_v2

        # label_set 只在项目里显式配置了才写（标注集的名字因项目而异）
        label_set = None if self.project is None else self.project.settings.get("label_set")
        comment = {"label_set": label_set} if label_set else {}
        comment.update({
            "def": self.st.defn,
            "annotator": self.annotator,
            "source_image": self.name,
        })
        want_reviewed = bool(self.st.reviewed if reviewed is None else reviewed)
        extra = {"annotator": self.annotator, "tool_version": __version__,
                 "span": [int(self.span[0]), int(self.span[1])]}
        try:
            save_v2(self.label_file, self.st.y, comment=comment)
            save_meta(self.label_file, self.meta_file, self.st.src, self.st.pinned, self.st.defn,
                      reviewed=want_reviewed, extra=extra)
        except OSError:
            # 写不进标注目录（只读、被占用、权限……）：先把这份标注暂存到恢复目录，再把错误抛给调用方
            self.recovery_path = save_recovery_copy(
                self.project, self.label_file, self.meta_file, self.st.y, comment,
                self.st.src, self.st.pinned, self.st.defn, want_reviewed, extra)
            raise
        self.recovery_path = None
        discard_recovery_copy(self.project, self.label_file)   # 已经正常保存，暂存副本不要再提示恢复
        self.st.reviewed = want_reviewed
        self.st.dirty = False
        self.dirty = False
        self.status = "saved"
        return self.label_file


# ---- 装载 ----


def _relaxed_prominence(prominence: float) -> float:
    """淡条纹宽松重试用的 prominence：与 prominence 保持 25:60 的比例，最多用到 RELAX_PROMINENCE。"""
    return min(RELAX_PROMINENCE, prominence * RELAX_PROMINENCE / AutoInitParams().prominence)


def _auto_init(img: np.ndarray, g1: np.ndarray, old_y: np.ndarray | None,
               full_span: tuple[int, int], prm: AutoInitParams) -> tuple[np.ndarray, str]:
    """没有标注的图：动态规划跟踪 → 淡条纹宽松重试 → 参照旧线兜底。"""
    x1, x2 = full_span
    tr = track(img, g1, x1, x2, params=prm)
    if int(np.isfinite(tr.y).sum()) >= RELAX_RATIO * (x2 - x1 + 1):
        return tr.y.copy(), "track"
    tr = track(img, g1, x1, x2, prominence=_relaxed_prominence(prm.prominence), params=prm)
    if np.isfinite(tr.y).any():
        return tr.y.copy(), "relaxed"
    if old_y is not None and np.isfinite(old_y).any():
        return old_y.copy(), "oldgt"
    return np.full(img.shape[1], np.nan), "none"


def _label_span(meta: dict | None, project: Project, img_path: Path,
                xa: int, xb: int, W: int, H: int) -> tuple[int, int]:
    """标注文件对应的标注范围（意图）。

    - 元数据里记了 ``span``：以它为准。
    - 旧工具写的文件没有 ``span``：端点与参照旧标注的端点完全相同，才是"只标坡口段"
      的旧式文件；否则按全宽算（全宽标注在两端没有条纹时，首末有效列会比范围窄）。
    - 没有参照旧标注：按全宽算。
    """
    full = (SPAN_MARGIN, W - 1 - SPAN_MARGIN)
    if meta:
        sp = meta.get("span")
        if isinstance(sp, (list, tuple)) and len(sp) == 2:
            return int(sp[0]), int(sp[1])
    rp = reference_path_for(project, img_path)
    if rp is not None and rp.is_file():
        try:
            _, ok = lio.parse_annotation(rp, width=W, max_y=H)
        except ValueError:
            return full
        cols = np.flatnonzero(ok)
        if cols.size and (int(cols[0]), int(cols[-1])) == (xa, xb):
            return xa, xb
    return full


def load_prev_labels(project: Project, idx: int, images: list[Path],
                     width: int, height: int) -> np.ndarray | None:
    """上一张图已保存的标注（宽度、高度与本图一致才用）。"""
    if idx <= 0:
        return None
    pp = label_path_for(project, images[idx - 1])
    if not pp.is_file():
        return None
    try:
        y, _, _ = lio.load_v2(pp, width=width, max_y=height)
        return y
    except (ValueError, OSError):
        return None


def open_document(
    project: Project,
    img_path: Path,
    index: int,
    images: list[Path],
    definition: str | None = None,
    annotator: str = "",
    with_prev: bool = True,
    reinit: bool = False,
) -> ImageDoc:
    """装载一张图：已有标注就加载，没有就自动初值。

    ``reinit=True`` 时，纯自动值（未复核、没有人工改动）的已有标注也重算；别的标注不动。
    只读文件、不算界面相关的东西，可以在后台线程调用。
    """
    img = read_image(img_path)
    g1 = prep_derivs(img)
    H, W = img.shape
    prm = AutoInitParams.from_settings(project.settings)
    defn = definition or project.settings.get("definition", "midline")
    annotator = annotator or str(project.settings.get("annotator", ""))
    st = LabelState(W, defn=defn)
    full_span = (SPAN_MARGIN, W - 1 - SPAN_MARGIN)
    span = full_span

    lp = label_path_for(project, img_path)
    mf = meta_path_for(project, img_path)
    meta = lio.load_meta(lp, meta_file=mf)
    mode = "auto"
    if lp.is_file() and not (reinit and lio.is_pure_auto(meta)):
        y, xa, xb = lio.load_v2(lp, width=W, max_y=H)
        st.y = y
        st.src = np.where(np.isfinite(y), SRC_AUTO, SRC_INVALID).astype(np.uint8)
        if meta:
            st.defn = meta.get("def", st.defn)
            st.reviewed = bool(meta.get("reviewed"))
            st.src = lio.decode_rle(meta.get("src", []), W)
            st.pinned = np.zeros(W, dtype=bool)
            st.pinned[np.asarray(meta.get("pinned", []), dtype=int)] = True
            # 已有标注记着是谁标的：原样保留，别人打开再保存不改写
            # （多人分工合并进同一个项目后，同一个人会打开、修别人的图）
            if meta.get("annotator"):
                annotator = str(meta["annotator"])
        span = _label_span(meta, project, img_path, xa, xb, W, H)
        mode = "loaded"

    old_y = None
    rp = reference_path_for(project, img_path)
    if rp is not None and rp.is_file() and rp != lp:
        try:
            old_y, _ = lio.parse_annotation(rp, width=W, max_y=H)
        except ValueError:
            old_y = None

    if not st.valid.any():
        y_auto, mode = _auto_init(img.astype(np.float64), g1, old_y, full_span, prm)
        apply_auto_values(st, np.ones(W, dtype=bool), y_auto)
        span = full_span
        mode = f"auto:{mode}"

    doc = ImageDoc(
        name=img_path.name, index=index, total=len(images), img=img, g1=g1, st=st,
        span=span, img_f=img.astype(np.float64), old_y=old_y,
        prev_y=load_prev_labels(project, index, images, W, H) if with_prev else None,
        cur_col=int(np.clip(W // 2, 0, W - 1)),
        reviewed=st.reviewed, annotator=annotator,
        label_file=lp, meta_file=mf, project=project, aip=prm,
    )

    # 范围比全宽窄：未复核的自动扩展到全宽；已复核的不动，只提示。
    if st.valid.any() and (span[0] > full_span[0] + 4 or span[1] < full_span[1] - 4):
        if st.reviewed:
            mode = "narrow_span"
        else:
            doc.extend_span()
    doc.status = mode
    doc.refresh_quality()
    vcols = st.valid_cols()
    if vcols.size:
        doc.cur_col = int(np.clip(int(np.median(vcols)), 0, W - 1))
    return doc
