"""生成 README 用的界面截图。图像是现场合成的，不含任何真实数据。

    python docs/screenshot.py

产物：``docs/screenshot.png``（中文界面）、``docs/screenshot_en.png``（英文界面）。
窗口带 ``WA_DontShowOnScreen``：走真实平台插件（字体、抗锯齿正常），但不会出现在屏幕上。
"""

from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from stripe_label.core.doc import open_document  # noqa: E402
from stripe_label.core.project import Project, load_project, save_project, scan_images  # noqa: E402
from stripe_label.i18n import tr  # noqa: E402
from stripe_label.ui.app import MainWindow  # noqa: E402

H, W = 1000, 1600


def centerline() -> np.ndarray:
    """V 形坡口上的条纹：左平段 → 上升到拐角 → 短平段 → 缓降到右平段。"""
    x = np.arange(W, dtype=np.float64)
    yc = np.full(W, 700.0)
    m = (x >= 600) & (x < 760)
    yc[m] = 700.0 - (x[m] - 600) / 160 * 140
    m = (x >= 760) & (x < 880)
    yc[m] = 560.0
    m = (x >= 880) & (x < 1120)
    yc[m] = 560.0 + (x[m] - 880) / 240 * 100
    m = x >= 1120
    yc[m] = 660.0
    # 真实条纹不会是绝对平的：加一点缓慢起伏（否则平直段会被当成"常数段"告警）
    return yc + 0.5 * np.sin(x / 95.0) + 0.25 * np.sin(x / 23.0 + 1.0)


def synthetic_frame(seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    r = np.arange(H, dtype=np.float64)[:, None]
    yc = centerline()
    g = 18.0 + rng.normal(0, 2.0, (H, W))
    # 工件表面在条纹下方约 22 行：左板较暗、右板略亮，带一点横向渐变
    surface = yc[None, :] + 22.0
    left, right = np.arange(W)[None, :] < 760, np.arange(W)[None, :] >= 760
    g = np.where((r > surface) & left, 52.0 + rng.normal(0, 3.0, (H, W)), g)
    g = np.where((r > surface) & right, 66.0 + rng.normal(0, 3.0, (H, W)), g)
    # 条纹：饱和的核心（约 9 行）+ 一圈弱光晕
    d = r - yc[None, :]
    core = 255.0 * np.exp(-(d**2) / (2 * 4.5**2))
    g = np.maximum(g, core)
    g += 26.0 * np.exp(-np.abs(d) / 16.0)
    # 右上方的弧光辉光和几粒飞溅
    cg = np.exp(-(((np.arange(W)[None, :] - 1310.0) ** 2 + (r - 250.0) ** 2)) / (2 * 150.0**2))
    g += 60.0 * cg
    for cx, cy, rad in ((260, 330, 7), (1180, 820, 9), (430, 880, 5), (1480, 930, 6), (980, 240, 4)):
        blob = ((np.arange(W)[None, :] - cx) ** 2 + (r - cy) ** 2) <= rad**2
        g[blob] = 235.0
    return np.clip(g, 0, 255).astype(np.uint8)


def pump(ms: float) -> None:
    app = QApplication.instance()
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_idle(win: MainWindow, timeout: float = 30.0) -> bool:
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if not win.busy and not win._tasks and win.doc is not None and win._want_index == win.doc.index:
            return True
        time.sleep(0.005)
    return False


def main() -> int:
    work = ROOT / ".pytest-out" / "screenshot"
    shutil.rmtree(work, ignore_errors=True)
    images = work / "images"
    images.mkdir(parents=True)
    for k in range(3):
        cv2.imencode(".png", synthetic_frame(seed=k))[1].tofile(str(images / f"frame_000{k + 1}.png"))
    proj = load_project(save_project(
        Project(images_dir=images, labels_dir=work / "labels", meta_dir=work / "labels" / "_meta",
                settings={"definition": "midline", "annotator": "张三"}, base_dir=work),
        work / "demo.stripelabel.json"))

    app = QApplication([])
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    imgs = scan_images(proj)
    first = open_document(proj, imgs[0], 0, imgs)                 # 第一张：标成已复核，带两个控制点
    for c in (760, 1000):
        first.set_point(c, float(first.st.y[c]))
    first.save(reviewed=True)

    for lang, name in (("zh_CN", "screenshot.png"), ("en", "screenshot_en.png")):
        settings = QSettings(str(work / f"{lang}.ini"), QSettings.IniFormat)
        settings.setValue("language", lang)
        win = MainWindow(project=load_project(proj.path), settings=settings, start_index=1)
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        win.resize(1500, 940)
        win.show()
        if not wait_idle(win):
            print("装载没有完成")
            return 1
        pump(250)
        doc = win.doc
        win.view.jump_to(780, float(doc.st.y[780]))
        win.view.set_zoom(4.0)
        pump(250)
        # 状态栏里的标注路径是本机临时目录：截图里换成相对路径的样子
        win.lbl_path.setText(tr("status_output", path="../demo_labels/frame_0002.txt"))
        out = ROOT / "docs" / name
        win.grab().save(str(out))
        print("已保存", out)
        win.close()
        settings.clear()
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
