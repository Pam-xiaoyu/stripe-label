"""标注文件与元数据的读写（v2 格式）。

文件格式（每张图一个同名 ``.txt``）：
  第 1 行：与图像等宽的数。有效列写中心行号（两位小数）；无效列写 -1；
  第 2 行：``x1 y1 x2 y2``（整数），取首末有效列及其行号取整；
  第 3 行起：``# key: value`` 注释，解析器忽略。

元数据 ``_meta/<同名>.json`` 记每列来源（游程编码）、锁定列（控制点）、
是否已复核、标注人。``src`` 编码：0=invalid，1=auto，2=manual，3=interp。

旧式的两行整数标注（没有 -1）也能读。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import numpy as np

SRC_INVALID = 0
SRC_AUTO = 1
SRC_MANUAL = 2
SRC_INTERP = 3
SRC_CUT = 4        # 人删掉的线（Ctrl+D、Delete、右键拖过）：不画、不写入，也不会被自动操作接回来
SRC_LINE = 5       # 显示的线经过的列：没量过也没插值过，保存时按显示的直线写入
SRC_NAMES = {"invalid": SRC_INVALID, "auto": SRC_AUTO, "manual": SRC_MANUAL, "interp": SRC_INTERP,
             "cut": SRC_CUT, "line": SRC_LINE}


class EmptyLabelError(ValueError):
    """整张图没有一个有效列，保存不了。"""


def meta_path(txt_path: str | Path) -> Path:
    """默认元数据路径：``<标注目录>/x.txt`` -> 上一级 ``_meta/x.json``。

    项目模式下用 `stripe_label.core.project.meta_path_for`（镜像目录结构），
    这个函数只在单文件场景用。
    """
    txt_path = Path(txt_path)
    return txt_path.parents[1] / "_meta" / (txt_path.stem + ".json")


def atomic_write_text(p: Path, text: str, retries: int = 10) -> None:
    """写文本，先写临时文件再改名替换；被杀毒/同步短暂占用时退避重试。

    只应在后台线程调用：最坏情况会等 ``retries`` 轮（约 3 秒）才放弃。
    """
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".tmp{os.getpid()}")
    last: Exception | None = None
    for i in range(retries):
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, p)
            return
        except PermissionError as e:            # Windows 上被杀毒/同步短暂占用
            last = e
            time.sleep(0.05 + 0.05 * i)
    raise last if last else RuntimeError("写入失败")


def parse_annotation(txt_path: str | Path, width: int,
                     max_y: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """解析标注，返回 ``(y[W]（NaN=无效）, col_ok[W])``。

    ``col_ok`` 为 True 处 ``y`` 一定是有限值——下游读取以它为准。
    ``max_y`` 是图像高度：给了就检查行号不越界，不给（读标注、不知道图像时）跳过。

    报错的情况：第 1 行个数不对；坡口段内有非数值；有 -1 以外的负数；
    x1 或 x2 自己是无效列；有效值超出 ``[0, max_y)``。
    """
    text = Path(txt_path).read_text(encoding="utf-8", errors="replace")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError(f"标注不足两行：{txt_path}")

    y_raw = np.array([float(v) for v in lines[0].replace(",", " ").split()], dtype=np.float64)
    if y_raw.size != width:
        raise ValueError(f"第 1 行有 {y_raw.size} 个值，期望 {width}：{txt_path}")

    parts = lines[1].replace(",", " ").split()
    if len(parts) < 4:
        raise ValueError(f"第 2 行端点数量不足 4 个：{lines[1]!r}")
    x1, _y1, x2, _y2 = (int(float(p)) for p in parts[:4])
    if x1 > x2:
        x1, x2 = x2, x1
    x1 = max(0, min(x1, width - 1))
    x2 = max(0, min(x2, width - 1))

    seg = y_raw[x1 : x2 + 1]
    if not np.isfinite(seg).all():
        raise ValueError(f"坡口段内有非数值：{txt_path}")
    neg = seg < 0
    if neg.any():
        if not (seg[neg] == -1).all():
            raise ValueError(f"坡口段内有 -1 以外的负数：{txt_path}")
        if neg[0] or neg[-1]:
            raise ValueError(f"端点列（x1 或 x2）是无效列（-1）：{txt_path}")
    vals = seg[~neg]
    if vals.size and max_y is not None and vals.max() >= max_y:
        raise ValueError(f"坡口段内有超出 [0, {max_y}) 的行号：{txt_path}")

    y = np.full(width, np.nan, dtype=np.float64)
    col_ok = np.zeros(width, dtype=bool)
    idx = np.arange(x1, x2 + 1)[~neg]
    y[idx] = seg[~neg]
    col_ok[idx] = True
    return y, col_ok


def load_v2(txt_path: str | Path, width: int,
            max_y: int | None = None) -> tuple[np.ndarray, int, int]:
    """读标注，返回 ``(y[W]（NaN=无效）, x1, x2)``。兼容旧的两行整数文件。"""
    y, col_ok = parse_annotation(txt_path, width, max_y)
    cols = np.flatnonzero(col_ok)
    if cols.size == 0:
        raise ValueError(f"标注里没有有效列：{txt_path}")
    return y, int(cols[0]), int(cols[-1])


def save_v2(
    txt_path: str | Path,
    y: np.ndarray,
    comment: dict[str, str] | None = None,
) -> tuple[int, int]:
    """写标注。``y`` 是 ``[W]`` 亚像素行号（宽度随图像），NaN=无效。返回 (x1, x2)。"""
    text, x1, x2 = encode_v2(y, comment)
    atomic_write_text(Path(txt_path), text)
    return x1, x2


def encode_v2(y: np.ndarray, comment: dict[str, str] | None = None) -> tuple[str, int, int]:
    """标注文件的文本内容，不写盘。返回 (文本, x1, x2)。

    端点行取首末有效列；调用方应保证两端列有效（标注工具里保存前已满足）。
    """
    y = np.asarray(y, dtype=np.float64)
    valid = np.isfinite(y)
    if not valid.any():
        raise EmptyLabelError("没有有效列，拒绝保存")
    cols = np.flatnonzero(valid)
    x1, x2 = int(cols[0]), int(cols[-1])
    toks = ["-1" if not v_ok else f"{float(v):.2f}" for v, v_ok in zip(y, valid)]
    lines = [" ".join(toks), f"{x1} {int(round(y[x1]))} {x2} {int(round(y[x2]))}"]
    for k, v in (comment or {}).items():
        lines.append(f"# {k}: {v}")
    return "\n".join(lines) + "\n", x1, x2


def encode_rle(src: np.ndarray) -> list[list[int]]:
    """来源数组 -> [[start, end-exclusive, code], ...]。"""
    src = np.asarray(src, dtype=np.uint8)
    runs: list[list[int]] = []
    if src.size == 0:
        return runs
    change = np.flatnonzero(np.diff(src)) + 1
    bounds = np.concatenate([[0], change, [src.size]])
    for a, b in zip(bounds[:-1], bounds[1:]):
        runs.append([int(a), int(b), int(src[a])])
    return runs


def decode_rle(runs: list[list[int]], width: int) -> np.ndarray:
    src = np.full(width, SRC_INVALID, dtype=np.uint8)
    for a, b, c in runs:
        src[int(a) : int(b)] = int(c)
    return src


def is_pure_auto(meta: dict | None) -> bool:
    """未复核、没有任何人工 / 插值列和控制点的标注：重算自动初值不会丢掉人的工作。"""
    if not meta or meta.get("reviewed"):
        return False
    if any(int(run[2]) in (SRC_MANUAL, SRC_INTERP) for run in (meta.get("src") or [])):
        return False
    return not meta.get("pinned")


def save_meta(
    txt_path: str | Path,
    meta_file: str | Path | None,
    src: np.ndarray,
    pinned: np.ndarray,
    defn: str,
    reviewed: bool,
    extra: dict | None = None,
) -> Path:
    """写元数据。``meta_file`` 给出确切路径（项目模式镜像目录）；None 用默认 `meta_path`。

    ``pinned`` 是 bool [W]（锁定列即控制点）。
    """
    data = meta_dict(src, pinned, defn, reviewed, extra)
    p = Path(meta_file) if meta_file is not None else meta_path(txt_path)
    atomic_write_text(p, json.dumps(data, ensure_ascii=False, indent=1))
    return p


def meta_dict(
    src: np.ndarray,
    pinned: np.ndarray,
    defn: str,
    reviewed: bool,
    extra: dict | None = None,
) -> dict:
    """元数据字典，不写盘（`save_meta` 和恢复副本共用）。"""
    data = {
        "def": defn,
        "reviewed": bool(reviewed),
        "src": encode_rle(src),
        "pinned": np.flatnonzero(np.asarray(pinned)).astype(int).tolist(),
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    if extra:
        data.update(extra)
    return data


def load_meta(txt_path: str | Path, meta_file: str | Path | None = None) -> dict | None:
    """读元数据；没有或坏了返回 None（当成全新标注处理）。"""
    p = Path(meta_file) if meta_file is not None else meta_path(txt_path)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
