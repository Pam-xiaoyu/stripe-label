"""测试共用的素材：合成场景图、临时标注项目。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from stripe_label.core.project import Project, load_project, save_project


def synthetic_scene(h: int = 300, w: int = 800, seed: int = 0):
    """合成一张图：平直条纹 + 一段斜坡抬升 + 竖直辉光柱 + 暗段 + 飞溅亮斑。

    返回 ``(灰度 float 图, 每列真值行号, x1, x2)``。
    """
    rng = np.random.default_rng(seed)
    r = np.arange(h, dtype=np.float64)[:, None]
    x = np.arange(w, dtype=np.float64)[None, :]
    y_truth = np.full(w, 100.0)
    slope = (w * 0.45 < x) & (x < w * 0.7)
    y_truth[slope[0]] = 100.0 + (x[0][slope[0]] - w * 0.45) * 0.3
    y_truth[x[0] >= w * 0.7] = 100.0 + (w * 0.7 - w * 0.45) * 0.3
    stripe = 180.0 * np.exp(-((r - y_truth[None, :]) ** 2) / (2 * 3.0**2))
    g = 20.0 + stripe + rng.normal(0, 2.0, (h, w))
    gx = int(w * 0.55)                                  # 辉光柱：整列饱和
    g[:, gx - 2 : gx + 3] = 250.0
    g[:, int(w * 0.75) : int(w * 0.79)] -= 175.0        # 暗段：条纹被淹没
    g[40:52, int(w * 0.9) - 6 : int(w * 0.9) + 7] = 255.0   # 飞溅亮斑（远离条纹）
    return np.clip(g, 0, 255), y_truth, int(w * 0.1), int(w * 0.95)


def stripe_scene(h: int = 300, w: int = 800, sigma: float = 3.0, amp: float = 180.0, seed: int = 0):
    """一条亮度 ``amp``、粗细 ``sigma``（高斯标准差，行）可变的大致水平条纹，背景 25、噪声 σ=2。

    返回 ``(灰度 float 图, 每列真值行号)``。默认参数下对比度约 180、半高宽约 7 行。
    """
    rng = np.random.default_rng(seed)
    r = np.arange(h, dtype=np.float64)[:, None]
    x = np.arange(w, dtype=np.float64)[None, :]
    yc = h * 0.4 + 30.0 * np.sin(x / w * 2.0 * np.pi * 0.7)
    g = 25.0 + amp * np.exp(-((r - yc) ** 2) / (2 * sigma**2)) + rng.normal(0, 2.0, (h, w))
    return np.clip(g, 0, 255), yc[0]


def make_project(tmp_path: Path, n: int = 3, h: int = 300, w: int = 800) -> Project:
    """在 ``tmp_path`` 下建一个 ``n`` 张合成图的项目（标注目录为空）。"""
    images = tmp_path / "images"
    images.mkdir(parents=True, exist_ok=True)
    for k in range(n):
        g, _y, _x1, _x2 = synthetic_scene(h, w, seed=k)
        cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(images / f"img_{k}.png"))
    proj = Project(images_dir=images, labels_dir=tmp_path / "labels",
                   meta_dir=tmp_path / "labels" / "_meta",
                   settings={"definition": "midline", "annotator": "tester"},
                   base_dir=tmp_path)
    return load_project(save_project(proj, tmp_path / "project.stripelabel.json"))
