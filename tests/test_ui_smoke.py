"""主窗口烟雾测试（offscreen）：装载、文件列表跳转、删除/撤销、空格接受、语言切换。"""

import json
from pathlib import Path

import numpy as np
import pytest

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from stripe_label.core.project import load_project, scan_images
from stripe_label.i18n import set_language, tr
from stripe_label.ui.app import MainWindow

from tests.test_doc import make_project

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture()
def win(tmp_path, qapp):
    proj = make_project(tmp_path)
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
    # 离开时自动保存了 img_0
    lp = win.project.labels_dir / "img_0.txt"
    assert lp.is_file()
    # 回跳
    win.switch_to(0)
    assert win.doc.index == 0 and not win.doc.dirty


def test_delete_and_undo(win: MainWindow):
    doc = win.doc
    y0 = doc.st.y.copy()
    doc.selection = (100, 150)
    win._delete_sel()
    assert (doc.st.src[100:151] == doc.st.src.dtype.type(0)).all() or \
        (np.asarray(doc.st.src[100:151]) == 0).all()
    win._undo()
    assert np.allclose(doc.st.y[100:151], y0[100:151])


def test_space_accept_saves_reviewed_and_advances(win: MainWindow):
    doc = win.doc
    # 有告警时第一次按只跳到告警处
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


def test_arrow_keys_pan_view(win: MainWindow):
    v = win.view
    cy0 = v.view.cy
    QTest.keyClick(v, Qt.Key_Up)
    assert v.view.cy < cy0                           # 上=平移（不再挪选区）
    cx0 = v.view.cx
    QTest.keyClick(v, Qt.Key_Right)
    assert v.view.cx > cx0


def test_language_switch(win: MainWindow):
    i_en = [k for k, v in __import__("stripe_label.i18n", fromlist=["LANGUAGES"]).LANGUAGES.items()].index("en") \
        if False else list(
            __import__("stripe_label.i18n", fromlist=["LANGUAGES"]).LANGUAGES.values()).index("English")
    win.lang_combo.setCurrentIndex(i_en)
    assert tr("menu_file") == "File"
    assert win.menu_file.title() == "File"
    assert win.settings.value("language") == "en"
    # 切回中文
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
    from stripe_label.ui.dialogs import ask_open_project  # noqa: F401（流程在 dialogs 里测过）

    win2 = MainWindow(project=load_project(pf),
                      settings=QSettings(str(tmp_path / "s2.ini"), QSettings.IniFormat))
    assert win2.doc is not None and win2.doc.index == win.doc.index % len(win2.images)
    win2.close()
