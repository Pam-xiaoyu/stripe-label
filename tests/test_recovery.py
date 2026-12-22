"""标注目录写不进去时的保护：启动检查的提示、保存被拒的说法、暂存副本和恢复。"""

import json
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

import numpy as np

from stripe_label.core import io as lio
from stripe_label.core import recovery as rec
from stripe_label.core.doc import ImageDoc, open_document
from stripe_label.core.edit import displayed_line
from stripe_label.core.project import Project, dir_writable, load_project, save_project, scan_images
from stripe_label.i18n import set_language, tr
from stripe_label.ui import app as appmod
from stripe_label.ui.app import MainWindow

from tests.helpers import make_project


def _pump(app, timeout=0.3):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def _wait_idle(win, timeout=20.0):
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        settled = win.doc is None or win._want_index == win.doc.index
        if not win.busy and not win._tasks and settled:
            return True
        time.sleep(0.005)
    return False


def _blocked_project(tmp_path: Path) -> tuple[Project, Path]:
    """标注目录被一个同名文件挡住：目录建不出来，任何保存都会失败。"""
    base = make_project(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    proj = load_project(save_project(
        Project(images_dir=base.images_dir, labels_dir=blocker / "labels", meta_dir=blocker / "labels" / "_meta",
                settings=base.settings, base_dir=tmp_path), tmp_path / "blocked.stripelabel.json"))
    return proj, blocker


def test_dir_writable(tmp_path: Path) -> None:
    assert dir_writable(tmp_path / "does" / "not" / "exist" / "yet")     # 不存在就建
    assert not [p for p in (tmp_path / "does" / "not" / "exist" / "yet").iterdir()]   # 探针文件不留
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    assert not dir_writable(tmp_path / "f.txt" / "sub")                   # 路径被文件挡住


def test_failed_save_leaves_a_recovery_copy_then_restores(tmp_path: Path, qapp, monkeypatch) -> None:
    monkeypatch.setattr(rec, "recovery_dir", lambda: tmp_path / "recovery")
    proj, blocker = _blocked_project(tmp_path)
    images = scan_images(proj)
    doc = open_document(proj, images[0], 0, images)
    doc.set_point(400, float(doc.st.y[400]) + 1.0)
    with pytest.raises(OSError):
        doc.save(reviewed=True)
    assert doc.recovery_path is not None and doc.recovery_path.is_dir()

    pend = rec.pending_recovery(proj, proj.labels_dir)
    assert len(pend) == 1 and pend[0].label == doc.label_file and pend[0].meta == doc.meta_file
    saved_y, saved_ok = lio.parse_annotation(pend[0].txt, width=doc.W)
    assert saved_y[400] == pytest.approx(float(doc.st.y[400]), abs=0.006)   # 文件里是两位小数
    y_line, _src = displayed_line(doc.st.y, doc.st.src)
    assert (saved_ok == np.isfinite(y_line)).all()                          # 写进去的是显示的线
    meta = json.loads(pend[0].js.read_text(encoding="utf-8"))
    assert meta["reviewed"] is True and 400 in meta["pinned"] and meta["annotator"] == "tester"

    blocker.unlink()                                                       # 解除阻挡
    assert rec.restore_recovery(pend) == (1, 0)
    y, _x1, _x2 = lio.load_v2(doc.label_file, width=doc.W, max_y=doc.H)
    assert y[400] == pytest.approx(float(doc.st.y[400]), abs=0.006)
    assert 400 in json.loads(doc.meta_file.read_text(encoding="utf-8"))["pinned"]
    assert rec.pending_recovery(proj, proj.labels_dir) == []

    doc.set_point(410, float(doc.st.y[410]) + 0.5)                          # 之后正常保存：不再留暂存
    rec.save_recovery_copy(proj, doc.label_file, doc.meta_file, doc.st.y, {}, doc.st.src, doc.st.pinned,
                           doc.st.defn, False, {})                          # 造一个过期的暂存副本
    assert len(rec.pending_recovery(proj, proj.labels_dir)) == 1
    assert doc.save(reviewed=True) == doc.label_file
    assert doc.recovery_path is None and rec.pending_recovery(proj, proj.labels_dir) == []


def test_window_offers_recovery_and_restores(tmp_path: Path, qapp, monkeypatch) -> None:
    monkeypatch.setattr(rec, "recovery_dir", lambda: tmp_path / "recovery")
    proj, blocker = _blocked_project(tmp_path)
    images = scan_images(proj)
    with pytest.raises(OSError):
        open_document(proj, images[0], 0, images).save(reviewed=True)    # 失败，但留下了暂存副本
    blocker.unlink()
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(a[-1]) or QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    win = MainWindow(project=load_project(proj.path), settings=settings)
    assert _wait_idle(win)
    assert len(asked) == 1 and "1" in asked[0]
    assert (proj.labels_dir / "img_0.txt").is_file() and (proj.meta_dir_resolved() / "img_0.json").is_file()
    assert win._codes == [2, 0, 0]                                       # 暂存的那张是已复核的，另两张还没有标注
    assert rec.pending_recovery(proj, proj.labels_dir) == []
    win.close()


@pytest.mark.parametrize("low, word", [(False, "只读"), (True, "setintegritylevel")])
def test_unwritable_project_warns_at_open(tmp_path: Path, qapp, monkeypatch, low: bool, word: str) -> None:
    set_language("zh_CN")                                                  # 断言的是中文提示
    proj, _blocker = _blocked_project(tmp_path)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: warnings.append(a[-1]) or QMessageBox.Ok))
    monkeypatch.setattr(appmod, "_process_is_low_integrity", lambda: low)
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    settings.setValue("language", "zh_CN")                             # 窗口语言不跟随系统
    win = MainWindow(project=proj, settings=settings)
    assert _wait_idle(win)
    assert len(warnings) == 1
    assert str(proj.labels_dir) in warnings[0] and word in warnings[0]
    win.close()


def test_integrity_level_is_actually_detected() -> None:
    """Windows 上要真读出完整性级别（句柄被截断时会读不出来）；测试进程自己不该是低完整性。"""
    rid = appmod._process_integrity_rid()
    if sys.platform == "win32":
        assert rid is not None and rid >= 0x2000          # 中或更高
        assert appmod._process_is_low_integrity() is False
    else:
        assert rid is None and appmod._process_is_low_integrity() is False


def test_save_denied_is_explained_in_plain_language(tmp_path: Path, qapp, monkeypatch) -> None:
    proj = make_project(tmp_path)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    win = MainWindow(project=proj, settings=settings)
    assert _wait_idle(win)

    def deny(self, reviewed=None):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(ImageDoc, "save", deny)
    win.doc.set_point(400, float(win.doc.st.y[400]) + 1.0)
    win.save_current()
    assert _wait_idle(win)
    assert win.lbl_path.text() == tr("status_save_denied", what=tr("status_save_denied_kept"), err="[Errno 13] denied")
    assert win.doc.dirty                                                 # 改动还在
    win.doc.dirty = False                                                # 不让关闭时的保存再撞上替身
    win.close()


def test_cli_auto_refuses_when_the_folder_is_not_writable(tmp_path: Path, capsys) -> None:
    from stripe_label.cli import main

    proj, _blocker = _blocked_project(tmp_path)
    assert main(["auto", "--project", str(proj.path)]) == 2
    assert "cannot create files" in capsys.readouterr().err
