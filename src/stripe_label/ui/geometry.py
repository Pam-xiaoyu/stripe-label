# -*- coding: utf-8 -*-
"""主视图的几何：坐标约定、视图状态、缩放锚点。纯 Python，不依赖 Qt，单独测试。

坐标约定
--------
- **标注坐标**：存在标注文件里的列号 / 行号，都是像素下标。像素 (x, y) 的中心
  就在 (x, y)。
- **图像连续坐标**：Qt 画图用的坐标，像素 (x, y) 占 [x, x+1) × [y, y+1)，中心在
  (x+0.5, y+0.5)。视图中心 ``cx, cy`` 和"整图适配"都用这种坐标。

两种坐标差半个像素：画标注线、选区边线时要换算，放大后才能压在像素正中。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

ZOOM_MAX = 32.0             # 最大缩放（图像像素 : 控件逻辑像素）
ZOOM_STEP = 1.25            # 每格滚轮的倍率


@dataclass
class ViewState:
    """主视图此刻怎么看图。``zoom`` = 一个图像像素占多少控件逻辑像素。"""

    zoom: float = 1.0
    cx: float = 0.0            # 视图中心的图像连续坐标（列）
    cy: float = 0.0            # 视图中心的图像连续坐标（行）
    at_fit: bool = True        # 是否处于"整图适配"（窗口大小变化时跟着重算）
    bright: int = 0            # 0 原始 / 1 提亮暗部 / 2 压暗亮部
    show_old: bool = False     # 参照旧标注
    show_alt: bool = False     # 另外两种中心定义的参考线
    show_prev: bool = True     # 上一张图的标注


def anchored_center(cx: float, cy: float, col: float, row: float,
                    z_old: float, z_new: float) -> tuple[float, float]:
    """缩放前后保持图像点 (col, row) 不动的新视图中心。"""
    k = float(z_old) / float(z_new)
    return float(col + (cx - col) * k), float(row + (cy - row) * k)


def clamp_zoom(z: float, z_min: float) -> float:
    """倍率限制在 [z_min, ZOOM_MAX]；z_min 是"整图适配"的倍率。"""
    return float(min(max(float(z), max(float(z_min), 1e-6)), ZOOM_MAX))


def visible_rect(state: ViewState, w: float, h: float) -> tuple[float, float, float, float]:
    """控件 (0,0)-(w,h) 对应的图像连续坐标矩形 (x0, y0, x1, y1)。"""
    hw, hh = w / 2.0 / state.zoom, h / 2.0 / state.zoom
    return state.cx - hw, state.cy - hh, state.cx + hw, state.cy + hh


def runs(mask, x0: int, x1: int) -> list[tuple[int, int]]:
    """``mask`` 在 [x0, x1] 内为 True 的连续段 [(起, 止)]，止含。

    画曲线时按它分段：一张图里分开的几段中心线各自成线，无效列处不连线。
    """
    seg = np.asarray(mask[x0 : x1 + 1], dtype=bool)
    if not seg.any():
        return []
    d = np.diff(np.concatenate([[0], seg.view(np.int8), [0]]))
    starts = np.flatnonzero(d == 1) + x0
    ends = np.flatnonzero(d == -1) - 1 + x0
    return list(zip(starts.tolist(), ends.tolist()))
