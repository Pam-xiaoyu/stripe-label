"""真实窗口平台下的自检（不是 pytest 用例，手动跑）：

    python tests/selfcheck_gui.py --images 图像文件夹
        [--labels 标注文件夹 --meta 元数据文件夹] [--reference 参照旧标注文件夹]

在**标注副本**上启动真实界面（窗口会真的弹出来），用 Qt 的输入模拟去点文件列表、
滚轮缩放、Ctrl+单击、Ctrl+Z、空格，量界面线程最长一次卡了多久，并存几张截图。
``--labels`` 给了就先把标注复制一份、只在副本上操作；不给就从空标注开始（每张图走自动初值）。

产物在 ``.pytest-out/selfcheck/``：``summary.json``、``*.png``。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
tempfile.tempdir = str(ROOT / ".pytest-out")

import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

OUT = ROOT / ".pytest-out" / "selfcheck"


class Heartbeat:
    """10 ms 一次心跳，记录界面线程最长一次没响应多久。"""

    def __init__(self):
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)
        self.last = time.perf_counter()
        self.max_stall = 0.0

    def _tick(self):
        now = time.perf_counter()
        self.max_stall = max(self.max_stall, now - self.last)
        self.last = now

    def reset(self):
        self.max_stall = 0.0
        self.last = time.perf_counter()

    def start(self):
        self.timer.start(10)


def wait_idle(win, timeout=30.0):
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if not win.busy and not win._tasks and win.doc is not None and win._want_index == win.doc.index:
            return True
        time.sleep(0.005)
    return False


def pump(app, ms=150):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def click_item(win, idx: int) -> float:
    for r in range(win.files.listw.count()):
        it = win.files.listw.item(r)
        if int(it.data(0x0100)) == idx:
            win.files.listw.scrollToItem(it)
            QApplication.instance().processEvents()
            pos = win.files.listw.visualItemRect(it).center()
            t = time.perf_counter()
            QTest.mouseClick(win.files.listw.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(pos))
            return time.perf_counter() - t
    raise RuntimeError(f"列表里没有第 {idx} 张")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="stripe-label 真实窗口自检")
    ap.add_argument("--images", required=True, type=Path, help="图像文件夹")
    ap.add_argument("--labels", type=Path, default=None, help="已有的标注文件夹（会复制一份，只在副本上操作）")
    ap.add_argument("--meta", type=Path, default=None, help="与 --labels 配套的元数据文件夹")
    ap.add_argument("--reference", type=Path, default=None, help="参照旧标注文件夹（只读）")
    ap.add_argument("--annotator", default="selfcheck")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    work = Path(tempfile.mkdtemp(prefix="run_", dir=OUT))
    labels, meta = work / "labels", work / "labels" / "_meta"
    if args.labels is not None:
        shutil.copytree(args.labels, labels)
        if args.meta is not None:
            shutil.copytree(args.meta, meta)
    else:
        labels.mkdir(parents=True)

    from stripe_label.core.project import Project, load_project, save_project
    from stripe_label.ui.app import MainWindow

    pf = work / "selfcheck.stripelabel.json"
    save_project(Project(images_dir=args.images, labels_dir=labels, meta_dir=meta,
                         reference_dir=args.reference,
                         settings={"definition": "midline", "annotator": args.annotator},
                         base_dir=work), pf)

    app = QApplication([])
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    win = MainWindow(project=load_project(pf), settings=QSettings(str(work / "s.ini"), QSettings.IniFormat))
    win.resize(1600, 1000)
    win.show()
    if not wait_idle(win):
        print("启动后 30 秒还没有装载完")
        return 1
    hb = Heartbeat()
    hb.start()
    pump(app, 200)

    n = len(win.images)
    targets = sorted({int(i) for i in np.linspace(0, n - 1, min(10, n))})   # 均匀抽 10 张
    report = {"images": n, "targets": [], "zoom_levels": [], "overview": []}

    # ---- 1. 点击文件列表切图 ----
    for idx in targets:
        hb.reset()
        handler = click_item(win, idx)
        ok = wait_idle(win)
        pump(app, 120)
        d = win.doc
        report["targets"].append({
            "index": idx, "loaded": ok and d.index == idx, "handler_ms": round(handler * 1000, 1),
            "max_ui_stall_ms": round(hb.max_stall * 1000, 1), "reviewed": bool(d.st.reviewed),
            "dirty_after_open": bool(d.dirty), "status": d.status, "span": list(d.span),
        })
        print(f"点击 -> {idx:4d}: 处理 {handler * 1000:6.1f} ms | 界面最长卡顿 {hb.max_stall * 1000:6.1f} ms | "
              f"已复核 {int(d.st.reviewed)} | 打开后 dirty {int(d.dirty)} | {d.status}")

    # ---- 2. 缩放：滚轮放大到 6 倍再平移，确认标注线压在条纹上；缩略图方框不超出缩略图 ----
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    from stripe_label.ui.overview import viewport_rect

    def wheel_notches(widget, pos, n: int) -> None:
        """发 n 格真实的滚轮事件。"""
        for _ in range(n):
            app.sendEvent(widget, QWheelEvent(
                QPointF(pos), QPointF(widget.mapToGlobal(pos)), QPoint(0, 120), QPoint(0, 120),
                Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False))
            app.processEvents()

    def overview_check(tag: str) -> dict:
        """抓缩略图，并核对"主视图可见范围"方框完全落在缩略图里。"""
        H, W = doc.img.shape
        rect, w_thumb = viewport_rect(v.view, v.width(), v.height(), W, H,
                                      win.overview.width(), win.overview.height())
        inside = rect.left() >= 0 and rect.top() >= 0 and rect.right() <= w_thumb and rect.bottom() <= win.overview.height()
        win.overview.grab().save(str(OUT / f"overview_{tag}.png"))
        row = {"tag": tag, "zoom": round(v.zoom(), 3), "thumb_w": w_thumb,
               "rect": [round(c, 1) for c in (rect.left(), rect.top(), rect.right(), rect.bottom())],
               "inside": bool(inside)}
        report["overview"].append(row)
        print(f"缩略图 {tag}: 缩略图宽 {w_thumb}，方框 {row['rect']}，在缩略图内 {inside}")
        return row

    # 找一张有有效列的图做缩放与编辑检查
    for idx in targets:
        win.switch_to(idx)
        wait_idle(win)
        pump(app, 100)
        if win.doc.st.valid_cols().size > 0:
            break
    else:
        print("抽样的图都没有有效列，跳过缩放与编辑检查")
        win.close()
        shutil.rmtree(work, ignore_errors=True)
        return 1
    pump(app, 100)
    doc = win.doc
    v = win.view
    v.setFocus()
    center = QPoint(v.width() // 2, v.height() // 2)
    vcols = doc.st.valid_cols()
    col0 = int(np.clip(np.median(vcols), 0, doc.W - 1))

    # 整图状态最容易出问题：主视图的长宽比和图像不同，"可见范围"比图像还大
    win.resize(1900, 950)                 # 宽窗口
    pump(app, 200)
    v.fit()
    pump(app, 150)
    win.grab().save(str(OUT / "fit_wide.png"))
    assert overview_check("fit_wide")["inside"], "整图 + 宽窗口：方框超出了缩略图"

    win.resize(1600, 1000)
    pump(app, 200)
    shots = [("fit", None, 0), ("zoom2", 2.0, 0), ("zoom6", 6.0, 0), ("zoom6_pan", 6.0, 260)]
    for name, zoom, shift in shots:
        hb.reset()
        v.fit()
        if zoom is not None:
            col = int(np.clip(col0 + shift, 0, doc.W - 1))
            v.jump_to(col, float(doc.st.y[col]))
            wheel_notches(v, center, int(round(np.log(zoom / v.zoom()) / np.log(1.25))))
        pump(app, 150)
        win.grab().save(str(OUT / f"{name}.png"))
        row = overview_check(name)
        assert row["inside"], f"{name}：方框超出了缩略图"
        report["zoom_levels"].append({"name": name, "zoom": round(v.zoom(), 3),
                                      "max_ui_stall_ms": round(hb.max_stall * 1000, 1)})
        print(f"缩放 {name}: {v.zoom():.2f}x，界面最长卡顿 {hb.max_stall * 1000:.1f} ms -> {name}.png")

    # 在缩略图上按住拖动：主视图跟着走
    v.set_zoom(6.0)
    pump(app, 100)
    cx0 = v.view.cx
    QTest.mousePress(win.overview, Qt.LeftButton, Qt.NoModifier, QPoint(int(win.overview.width() * 0.2), 84))
    QTest.mouseMove(win.overview, QPoint(int(win.overview.width() * 0.45), 84))
    pump(app, 100)
    QTest.mouseRelease(win.overview, Qt.LeftButton, Qt.NoModifier, QPoint(int(win.overview.width() * 0.45), 84))
    pump(app, 100)
    report["overview_drag"] = {"cx_before": round(cx0, 1), "cx_after": round(v.view.cx, 1)}
    print(f"缩略图拖动：主视图中心列 {cx0:.0f} -> {v.view.cx:.0f}")

    # ---- 3. 真实键盘 / 鼠标编辑：Ctrl+单击设点 → Ctrl+Z 撤销 ----
    v.fit()
    pump(app, 100)
    x = int(vcols[len(vcols) // 5])
    y = float(doc.st.y[x])
    pos = QPoint(*(int(round(c)) for c in v.img_to_widget(x, y + 2.0)))
    n_pin = int(doc.st.pinned.sum())
    QTest.mouseClick(v, Qt.LeftButton, Qt.ControlModifier, pos)
    pump(app, 80)
    pinned_after = int(doc.st.pinned.sum())
    QTest.keyClick(v, Qt.Key_Z, Qt.ControlModifier)
    pump(app, 80)
    report["edit"] = {"pinned_before": n_pin, "pinned_after_ctrl_click": pinned_after,
                      "pinned_after_undo": int(doc.st.pinned.sum())}
    print(f"Ctrl+单击设点：控制点 {n_pin} -> {pinned_after}；Ctrl+Z 后 -> {int(doc.st.pinned.sum())}")

    # ---- 4. 空格复核并进下一张（写到标注副本）----
    was = win.doc.index
    for _ in range(4):
        if win.doc.alerts_mask().any() and not win._space_warned:
            QTest.keyClick(v, Qt.Key_Space)
            pump(app, 80)
    QTest.keyClick(v, Qt.Key_Space)
    ok = wait_idle(win)
    pump(app, 150)
    report["space"] = {"from": was, "to": win.doc.index, "saved_reviewed": bool(
        json.loads((meta / (win.images[was].stem + ".json")).read_text(encoding="utf-8")).get("reviewed"))}
    print(f"空格：第 {was} 张标记已复核并保存，进入第 {win.doc.index} 张（装载完成 {ok}）")

    # ---- 5. 关窗口 ----
    hb.reset()
    win.close()
    pump(app, 200)
    report["close_stall_ms"] = round(hb.max_stall * 1000, 1)
    (OUT / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    worst = max(t["max_ui_stall_ms"] for t in report["targets"])
    print(f"\n切图时界面最长一次卡顿：{worst:.0f} ms；关窗口 {report['close_stall_ms']:.0f} ms")
    print(f"截图与 summary.json 在 {OUT}")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
