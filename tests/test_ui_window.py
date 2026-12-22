"""主窗口（离屏）：切图走后台线程、连点只装最后一张、保存流程、语言、布局。"""

from __future__ import annotations

import json
import time

import cv2
import numpy as np
import pytest

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from stripe_label.core.doc import open_document
from stripe_label.core.edit import SRC_CUT, displayed_line
from stripe_label.core.project import load_project, scan_images
from stripe_label.i18n import LANGUAGES, tr
from stripe_label.ui.app import MainWindow

from tests.helpers import make_project, stripe_scene


def wait_idle(win: MainWindow, timeout: float = 20.0) -> bool:
    """处理事件直到后台任务都结束、显示的是想去的那一张。"""
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        settled = win.doc is None or win._want_index == win.doc.index
        if not win.busy and not win._tasks and settled:
            return True
        time.sleep(0.005)
    return False


@pytest.fixture()
def win(tmp_path, qapp):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    settings.setValue("language", "zh_CN")          # 起始语言固定，不依赖系统语言
    w = MainWindow(project=make_project(tmp_path), settings=settings)
    assert wait_idle(w)
    yield w
    wait_idle(w)
    w.close()
    w.settings.clear()


# ---- 装载与切图 ----


def test_window_loads_first_image(win: MainWindow):
    assert win.doc is not None and win.doc.index == 0
    assert win.files.listw.count() == 3
    assert win.images == scan_images(win.project)
    assert win.view.doc is win.doc and not win.busy and not win.view.readonly


def test_switch_returns_at_once_and_loads_in_background(win: MainWindow):
    t = time.perf_counter()
    win.switch_to(2)
    handler = time.perf_counter() - t
    assert handler < 0.05                       # 点击立刻返回，不等装载
    assert win.busy and win.view.readonly       # 装载期间只能看
    assert wait_idle(win)
    assert win.doc.index == 2 and not win.busy and not win.view.readonly


def test_rapid_clicks_load_only_the_last_one(win: MainWindow, monkeypatch):
    loaded: list[int] = []
    orig = type(win)._load

    def spy(self, idx, review_current=False):
        loaded.append(idx)
        return orig(self, idx, review_current)

    monkeypatch.setattr(type(win), "_load", spy)
    win.switch_to(1)
    win.switch_to(2)
    win.switch_to(0)
    assert wait_idle(win)
    assert win.doc.index == 0                   # 最后点的是第 0 张
    assert loaded == [1, 0]                     # 中间那张（2）不再装载


def test_leaving_a_dirty_image_saves_it(win: MainWindow):
    d0 = win.doc
    d0.set_point(400, float(d0.st.y[400]) + 1.0)
    assert d0.dirty
    win.switch_to(1)
    assert wait_idle(win)
    lp = win.project.labels_dir / "img_0.txt"
    assert lp.is_file()
    win.switch_to(0)
    assert wait_idle(win)
    assert not win.doc.dirty
    assert np.isfinite(win.doc.st.y[400]) and win.doc.st.pinned[400]


def test_plain_open_does_not_mark_dirty(win: MainWindow):
    """没有任何改动的图，切过去再切回来不应被标成"已修改"、不应写文件。"""
    win.switch_to(1)
    assert wait_idle(win)
    assert not win.doc.dirty
    assert not (win.project.labels_dir / "img_1.txt").exists()


# ---- 编辑 ----


def test_delete_and_undo(win: MainWindow):
    doc = win.doc
    y0 = doc.st.y.copy()
    doc.selection = (100, 150)
    win.do_delete()
    assert (np.asarray(doc.st.src[100:151]) == SRC_CUT).all()
    win.do_undo()
    assert np.allclose(doc.st.y[100:151], y0[100:151])


def test_ctrl_d_removes_the_selected_line(win: MainWindow):
    """Ctrl+D：框选的那段线真的消失（记 cut，保存时不写入），别的线不动；Ctrl+Z 退回。"""
    doc = win.doc
    doc.selection = (100, 150)
    bound = [s for s in win.findChildren(QShortcut)
             if s.key().matches(QKeySequence("Ctrl+D")) == QKeySequence.SequenceMatch.ExactMatch]
    assert len(bound) == 1 and bound[0].context() == Qt.WindowShortcut   # 快捷键登记在主窗口上
    bound[0].activated.emit()                                            # 离屏测试里窗口不是活动窗口，直接触发
    assert (np.asarray(doc.st.src[100:151]) == SRC_CUT).all() and np.isnan(doc.st.y[100:151]).all()
    assert np.isfinite(doc.st.y[200:300]).all()
    y_line, _ = displayed_line(doc.st.y, doc.st.src)
    assert np.isnan(y_line[100:151]).all()
    win.do_undo()
    assert np.isfinite(doc.st.y[100:151]).all()


def test_edit_shortcuts_ignored_while_busy(win: MainWindow):
    doc = win.doc
    doc.selection = (100, 150)
    win.switch_to(1)
    win.do_delete()                            # 后台在忙：不响应
    assert (np.asarray(doc.st.src[100:151]) != SRC_CUT).all()
    assert wait_idle(win)
    assert win.doc.index == 1


def test_clear_selection(win: MainWindow):
    doc = win.doc
    doc.selection = (100, 150)
    win.do_clear_selection()
    assert doc.selection is None
    # 取消选区后，中键拖动是平移而不是挪选区
    v = win.view
    v.set_zoom(4.0)
    cx0 = v.view.cx
    pos = QPoint(*(int(round(c)) for c in v.img_to_widget(300.0, float(doc.st.y[300]))))
    QTest.mousePress(v, Qt.MiddleButton, Qt.NoModifier, pos)
    QTest.mouseMove(v, QPoint(pos.x() + 30, pos.y()))
    QTest.mouseRelease(v, Qt.MiddleButton, Qt.NoModifier, QPoint(pos.x() + 30, pos.y()))
    assert v.view.cx < cx0 and not doc.dirty


def test_arrow_keys_pan_view(win: MainWindow):
    win.show()
    QApplication.instance().processEvents()
    v = win.view
    v.set_zoom(4.0)                             # 放大后才有平移的余地
    cy0 = v.view.cy
    QTest.keyClick(v, Qt.Key_Up)
    assert v.view.cy < cy0
    cx0 = v.view.cx
    QTest.keyClick(v, Qt.Key_Right)
    assert v.view.cx > cx0


def test_profile_set_value(win: MainWindow):
    doc = win.doc
    col = doc.cur_col
    target = round(float(doc.st.y[col]) + 1.7, 1)
    win.set_col_value(col, target)
    assert abs(doc.st.y[col] - target) < 1e-9 and not doc.st.pinned[col]


# ---- 复核与保存 ----


def test_space_accept_saves_reviewed_and_advances(win: MainWindow):
    doc = win.doc
    pressed = 0
    while doc.alerts_mask().any() and not win._space_warned and pressed < 5:
        win.accept_and_next()                   # 有告警：第一次只跳到告警处
        assert win.doc is doc
        pressed += 1
    win.accept_and_next()
    assert win.busy
    assert wait_idle(win)
    meta = json.loads((win.project.meta_dir_resolved() / "img_0.json").read_text(encoding="utf-8"))
    assert meta["reviewed"] is True
    assert win.doc.index == 1
    assert win._codes[0] == 2 and "✓" in win.files.listw.item(0).text()
    assert win.files.title.text() == tr("files_title", done=1, total=3)


def test_files_title_reminds_to_switch_when_all_reviewed(win: MainWindow):
    """全部复核完时，文件列表标题带"全部已复核"；没标完时不带。"""
    assert tr("files_all_reviewed") not in win.files.title.text()
    for i in range(len(win._codes)):
        win._sync_code(i, reviewed=True)
    assert tr("files_all_reviewed") in win.files.title.text()


def test_switch_does_not_rebuild_files_list(win: MainWindow, monkeypatch):
    calls = {"n": 0}
    orig = win.files.rebuild
    monkeypatch.setattr(win.files, "rebuild", lambda: (calls.__setitem__("n", calls["n"] + 1), orig())[1])
    for idx in (1, 2, 0):
        win.switch_to(idx)
    assert wait_idle(win)
    assert calls["n"] == 0


def test_batch_auto_runs_in_background(win: MainWindow, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    win.batch_auto_dialog()
    assert wait_idle(win, timeout=60)
    assert win._codes == [0, 1, 1]              # 当前这张跳过，另外两张写了自动初值（未复核）


def test_overview_click_and_drag_move_the_view(win: MainWindow):
    """缩略图是定位用的：单击、按住拖动都把主视图移到指的位置。"""
    from stripe_label.ui.overview import thumb_metrics

    win.show()
    QApplication.instance().processEvents()
    v = win.view
    v.set_zoom(4.0)                             # 放大后才有可移动的余地
    ov = win.overview
    doc = win.doc
    w_thumb, sx, sy = thumb_metrics(ov.width(), ov.height(), doc.W, doc.H)
    target = QPoint(int(w_thumb * 0.25), int(ov.height() * 0.5))
    QTest.mousePress(ov, Qt.LeftButton, Qt.NoModifier, target)
    QApplication.instance().processEvents()
    assert abs(v.view.cx - target.x() / sx) < 0.6
    far = QPoint(int(w_thumb * 0.75), target.y())
    QTest.mouseMove(ov, far)
    QApplication.instance().processEvents()
    assert abs(v.view.cx - far.x() / sx) < 0.6
    QTest.mouseRelease(ov, Qt.LeftButton, Qt.NoModifier, far)
    # 松开后移动鼠标不再带动视图
    QTest.mouseMove(ov, target)
    QApplication.instance().processEvents()
    assert abs(v.view.cx - far.x() / sx) < 0.6


def test_close_while_loading_is_safe(tmp_path, qapp):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    w = MainWindow(project=make_project(tmp_path), settings=settings)
    w.switch_to(2)
    w.close()                                   # 装载还没完就关窗口
    assert not w.isVisible()
    w.settings.clear()


# ---- 项目与语言 ----


def test_open_project_roundtrip(win: MainWindow, tmp_path):
    pf = win.project.path
    assert pf is not None and pf.is_file()
    w2 = MainWindow(project=load_project(pf),
                    settings=QSettings(str(tmp_path / "s2.ini"), QSettings.IniFormat))
    assert wait_idle(w2) and w2.doc is not None and w2.doc.index == win.doc.index
    assert w2.settings.value("last_project", "", str) == str(pf)
    w2.close()


def test_language_switch(win: MainWindow):
    vals = list(LANGUAGES.values())
    win.lang_combo.setCurrentIndex(vals.index("English"))
    assert tr("menu_file") == "File" and win.menu_file.title() == "File"
    assert win.files.filter.itemText(0) == "All"
    assert win.settings.value("language") == "en"
    win.lang_combo.setCurrentIndex(vals.index("中文"))
    assert tr("menu_file") == "文件" and win.files.filter.itemText(0) == "全部"


def test_bottom_overview_side_by_side(win: MainWindow):
    """底部概览条：左缩略图、右整条曲线并排，高度固定；主视图占大部分高度。"""
    win.resize(1500, 940)
    win.show()
    QApplication.instance().processEvents()
    assert win.overview.height() == 168 and win.overview.width() >= 800
    assert win.view.height() > win.overview.height() * 3
    assert win.files.height() >= 100 and win.profile.height() >= 80


# ---- 批量自动初值 ----


def test_batch_progress_counts_images(win: MainWindow, monkeypatch):
    """进度对话框的量程是图片总数、进度是已处理的张数——必须是同一个单位。"""
    from PySide6.QtWidgets import QProgressDialog

    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    seen = {"maximum": None, "values": []}
    orig = type(win)._run

    def spy(self, fn, on_done, on_failed=None, with_progress=False):
        task = orig(self, fn, on_done, on_failed, with_progress)
        seen["maximum"] = [d.maximum() for d in QApplication.topLevelWidgets()
                           if isinstance(d, QProgressDialog)]
        task.progress.connect(seen["values"].append)
        return task

    monkeypatch.setattr(type(win), "_run", spy)
    win.batch_auto_dialog()
    assert wait_idle(win, timeout=60)
    assert seen["maximum"] == [3]
    assert seen["values"] == [1, 2, 3]


def test_batch_auto_reports_progress_and_honors_cancel(tmp_path):
    from stripe_label.core.batch import batch_auto

    proj = make_project(tmp_path, n=4)
    images = scan_images(proj)
    ticks = []
    res = batch_auto(proj, images, progress=ticks.append)
    assert ticks == [1, 2, 3, 4] and (res.done, res.skipped) == (4, 0) and not res.failed

    ticks = []
    res = batch_auto(proj, images, progress=ticks.append, should_stop=lambda: len(ticks) >= 2)   # 两张后取消
    assert ticks == [1, 2] and res.done + res.skipped == 2


def test_batch_auto_never_overwrites_manual_work(tmp_path):
    """纯自动值的未复核标注可以重算；有人工改动或已复核的，批量操作不碰。"""
    from stripe_label.core.batch import batch_auto, needs_auto_init

    proj = make_project(tmp_path, n=3)
    images = scan_images(proj)
    batch_auto(proj, images)                                   # 先都出自动初值
    assert [needs_auto_init(proj, p, True) for p in images] == [True, True, True]
    d0 = open_document(proj, images[0], 0, images)
    d0.set_point(400, float(d0.st.y[400]))
    d0.save(reviewed=False)                                    # 图 0：有人工改动，未复核
    open_document(proj, images[1], 1, images).save(reviewed=True)   # 图 1：已复核
    assert [needs_auto_init(proj, p, True) for p in images] == [False, False, True]
    assert [needs_auto_init(proj, p, False) for p in images] == [False, False, False]
    y0 = float(open_document(proj, images[0], 0, images).st.y[400])
    res = batch_auto(proj, images, overwrite_unreviewed=True)
    assert res.done == 1 and res.skipped == 2
    assert open_document(proj, images[0], 0, images).st.y[400] == y0
    assert json.loads((proj.meta_dir_resolved() / "img_1.json").read_text(encoding="utf-8"))["reviewed"] is True


def _pump_until_idle(app, win, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if not win.busy and not win._tasks:
            return True
        time.sleep(0.005)
    return False


@pytest.fixture()
def dim_win(tmp_path, qapp):
    """两张偏暗的图：默认参数下自动初值一条线都没有。"""
    proj = make_project(tmp_path, n=2)
    for k, p in enumerate(scan_images(proj)):
        g, _t = stripe_scene(h=300, w=800, amp=90.0, seed=k)
        cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(p))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    settings.setValue("language", "zh_CN")
    w = MainWindow(project=proj, settings=settings)
    assert wait_idle(w)
    assert w.doc.st.valid_cols().size == 0
    yield w
    w.close()
    w.settings.clear()


@pytest.mark.parametrize("lang", ["zh_CN", "en"])
def test_space_on_empty_label_explains_what_to_do(dim_win, lang):
    from stripe_label.i18n import set_language

    set_language(lang)
    try:
        dim_win.accept_and_next()
        assert _pump_until_idle(QApplication.instance(), dim_win)
        assert dim_win.doc.index == 0 and dim_win.lbl_path.text() == tr("status_empty_label")
        assert "Error" not in dim_win.lbl_path.text()              # 不显示原始异常
    finally:
        set_language("zh_CN")


def test_definition_change_is_written_to_the_project_file(win: MainWindow):
    win.def_combo.setCurrentText("band")
    data = json.loads(win.project.path.read_text(encoding="utf-8"))
    assert data["settings"]["definition"] == "band"
    assert load_project(win.project.path).settings["definition"] == "band"
    win.def_combo.setCurrentText("midline")
    assert json.loads(win.project.path.read_text(encoding="utf-8"))["settings"]["definition"] == "midline"
