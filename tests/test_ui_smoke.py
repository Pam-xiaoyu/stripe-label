"""主窗口烟雾测试（offscreen）：装载、文件列表、布局、保存、语言切换、批量初值。"""

import json
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from stripe_label.core.project import load_project, scan_images
from stripe_label.i18n import LANGUAGES, set_language, tr
from stripe_label.ui.app import MainWindow

from tests.test_core_labeling import _scene

pytestmark = pytest.mark.filterwarnings("ignore")


def _fresh_project(tmp_path: Path):
    """每个用例一个干净的小项目（合成图 + 空标注目录）。"""
    from stripe_label.core.project import Project, save_project
    import shutil
    images = tmp_path / "images"
    images.mkdir(parents=True, exist_ok=True)
    for k in range(3):
        g, _y, _x1, _x2 = _scene(h=300, w=800, seed=k)
        cv2.imencode(".png", np.clip(g, 0, 255).astype(np.uint8))[1].tofile(
            str(images / f"img_{k}.png"))
    labels = tmp_path / "labels"
    if labels.exists():
        shutil.rmtree(labels)
    proj = Project(images_dir=images, labels_dir=labels, meta_dir=labels / "_meta",
                   settings={"definition": "midline", "annotator": "tester",
                             "label_set": "gt_v2"}, base_dir=tmp_path)
    save_project(proj, tmp_path / "project.stripelabel.json")
    return load_project(tmp_path / "project.stripelabel.json")


@pytest.fixture()
def win(tmp_path, qapp):
    proj = _fresh_project(tmp_path)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    w = MainWindow(project=proj, settings=settings)
    yield w
    w.settings.clear()
    w.close()


def test_window_loads_first_image(win: MainWindow):
    assert win.doc is not None
    assert win.doc.index == 0
    assert win.files.listw.count() == 3
    assert win.images == scan_images(win.project)


def test_files_jump_saves_dirty_current(win: MainWindow):
    d0 = win.doc
    d0.set_point(400, float(d0.st.y[400]) + 1.0)     # 弄脏
    assert d0.dirty
    win.switch_to(1)
    assert win.doc.index == 1
    lp = win.project.labels_dir / "img_0.txt"
    assert lp.is_file()
    win.switch_to(0)
    assert win.doc.index == 0 and not win.doc.dirty


def test_delete_and_undo(win: MainWindow):
    doc = win.doc
    y0 = doc.st.y.copy()
    doc.selection = (100, 150)
    win._delete_sel()
    assert (np.asarray(doc.st.src[100:151]) == 0).all()
    win._undo()
    assert np.allclose(doc.st.y[100:151], y0[100:151])


def test_space_accept_saves_reviewed_and_advances(win: MainWindow):
    doc = win.doc
    pressed = 0
    while doc.alerts_mask().any() and not win._space_warned and pressed < 5:
        win._accept(save_next=True)
        pressed += 1
    win._accept(save_next=True)
    assert doc.st.reviewed is True
    assert (win.project.labels_dir / "img_0.txt").is_file()
    meta = json.loads((win.project.meta_dir_resolved() / "img_0.json").read_text(encoding="utf-8"))
    assert meta["reviewed"] is True
    assert win.doc.index == 1                        # 进入下一张
    # 文件列表里那一项同步变成"已复核"，标题计数跟着变
    assert win._codes[0] == 2
    assert "✓" in win.files.listw.item(0).text()
    assert win.files.title.text() == tr("files_title", done=1, total=3)


def test_accept_save_next_updates_list_without_rebuild(win: MainWindow):
    """空格保存并下一张：只更新那一项状态并挪高亮，不重建列表。"""
    win.resize(1500, 940)
    win.show()
    d0 = win.doc
    while d0.alerts_mask().any() and not win._space_warned:
        win._accept(save_next=True)
    win._accept(save_next=True)
    assert win.index == 1
    assert win._codes[0] == 2
    cur = win.files.listw.currentItem()
    assert cur is not None and int(cur.data(Qt.UserRole)) == 1
    assert win.files.title.text() == tr("files_title", done=1, total=3)
    win.switch_to(2)
    assert win._codes[0] == 2


def test_arrow_keys_pan_view(win: MainWindow):
    v = win.view
    cy0 = v.view.cy
    QTest.keyClick(v, Qt.Key_Up)
    assert v.view.cy < cy0                           # 上=平移（不再挪选区）
    cx0 = v.view.cx
    QTest.keyClick(v, Qt.Key_Right)
    assert v.view.cx > cx0


def test_pan_clamped_and_zero_fits(tmp_path, qapp):
    """方向键平移有边界（图不会跑丢）。"""
    proj = _fresh_project(tmp_path)
    w = MainWindow(project=proj, settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.show()
    qapp.processEvents()
    v = w.view
    for _ in range(30):
        v.pan(400.0, 0.0)
    assert v.view.cx <= w.doc.W + 2.0
    for _ in range(30):
        v.pan(-400.0, 0.0)
    assert v.view.cx >= -2.0
    v.fit()
    assert v.view.zoom == pytest.approx(v.fit_zoom(), rel=1e-6)
    w.close()


def test_bottom_overview_side_by_side(win: MainWindow):
    """下方概览条：缩略图与整条曲线左右并排，不是上下挤压；高度固定、宽度撑满。"""
    from stripe_label.ui.overview import OV_W_RATIO
    w = win
    w.resize(1500, 940)
    w.show()
    w.overview.resize(1000, 168)
    assert w.overview.width() >= 800 and w.overview.height() == 168
    assert w.view.height() > w.overview.height() * 3
    assert 0.3 < OV_W_RATIO < 0.9
    assert w.files.height() >= 100 and w.profile.height() >= 80
    w.close()


def test_language_switch(win: MainWindow):
    vals = list(LANGUAGES.values())
    i_en = vals.index("English")
    win.lang_combo.setCurrentIndex(i_en)
    assert tr("menu_file") == "File"
    assert win.menu_file.title() == "File"
    assert win.settings.value("language") == "en"
    win.lang_combo.setCurrentIndex(i_en - 1)
    assert tr("menu_file") == "文件"


def test_profile_set_value(win: MainWindow):
    doc = win.doc
    col = doc.cur_col
    target = float(doc.st.y[col]) + 1.7
    win._set_col_value(col, round(target, 1))
    assert np.isfinite(doc.st.y[col]) and abs(doc.st.y[col] - round(target, 1)) < 1e-9
    assert doc.st.src[col] == 2                      # manual，不锁定


def test_open_project_roundtrip(win: MainWindow, tmp_path):
    pf = win.project.base_dir / "project.stripelabel.json"
    assert pf.is_file()
    win2 = MainWindow(project=load_project(pf),
                      settings=QSettings(str(tmp_path / "s2.ini"), QSettings.IniFormat))
    assert win2.doc is not None and win2.doc.index == win.doc.index % len(win2.images)
    win2.close()


def test_switch_does_not_rebuild_files_list(win: MainWindow, monkeypatch):
    """切图/navigation 不应重建文件列表（只挪高亮、按需改一项）。"""
    calls = {"rebuild": 0}
    orig = win.files.rebuild

    def counted():
        calls["rebuild"] += 1
        return orig()

    monkeypatch.setattr(win.files, "rebuild", counted)
    win.switch_to(1)
    win.switch_to(2)
    win.switch_to(0)
    assert calls["rebuild"] == 0


def test_open_with_auto_extend_syncs_code(win: MainWindow, tmp_path):
    """打开未复核的窄标注后会自动扩展(变脏)：文件列表状态同步，且不需要重扫。"""
    d = win.doc
    d.st.y[:150] = np.nan
    d.st.y[650:] = np.nan
    d.save(reviewed=False)
    win.switch_to(1)                     # 离开，img_0 进缓存
    win._doc_cache.clear()               # 模拟重新打开项目：缓存空
    win._preload.clear()
    win._refresh_files()
    assert win._codes[0] == 1
    win.switch_to(0)
    assert win.doc.dirty                  # 重新装载时自动扩展 → 变脏
    assert win._codes[0] == 1


def test_batch_auto_runs_in_thread(win: MainWindow, monkeypatch):
    """批量自动初值跑在后台线程里：不冻结界面，完成后重扫状态。"""
    from PySide6.QtWidgets import QApplication, QMessageBox

    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    win.batch_auto_dialog()
    thr = win._threads[-1]
    deadline = time.monotonic() + 60
    while not thr.isFinished() and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.02)
    QApplication.processEvents()
    assert thr.isFinished()
    assert win._codes == [1, 1, 1]           # 三张都写了自动初值（未复核）
    assert win.files.title.text() == tr("files_title", done=0, total=3)


def test_navigate_by_keys_saves_dirty(win: MainWindow):
    """D/A 切图：脏文档自动保存，文件列表状态同步。"""
    win.resize(1500, 940)
    win.show()
    win.doc.set_point(400, float(win.doc.st.y[400]) + 1.0)
    assert win.doc.dirty
    win._step(+1)
    assert win.index == 1
    assert win._codes[0] == 1
    win._step(-1)
    assert win.index == 0
