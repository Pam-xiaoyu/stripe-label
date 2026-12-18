"""新建项目流程：项目文件跟着图像文件夹命名、不悄悄覆盖、写不进去有提示并能另存。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox

from stripe_label.ui import dialogs as dl

from tests.helpers import stripe_scene


def _make_images(root: Path, name: str) -> Path:
    d = root / "sets" / name
    d.mkdir(parents=True)
    g, _t = stripe_scene(h=120, w=200, seed=0)
    cv2.imencode(".png", g.astype(np.uint8))[1].tofile(str(d / "a.png"))
    return d


@pytest.fixture()
def ui(tmp_path, qapp, monkeypatch):
    """替身掉全部对话框。st 里预设每个问题的回答，boxes 记录弹过的提示框文字。"""
    st = {"pick": "", "existing": None, "save_as": None, "overwrite": True, "boxes": [], "asked_labels": 0}
    st["root"] = tmp_path
    st["settings"] = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    monkeypatch.setattr(dl.QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: st["pick"]))
    monkeypatch.setattr(dl.QMessageBox, "information",
                        staticmethod(lambda *a, **k: st["boxes"].append(("info", a[-1])) or QMessageBox.Ok))
    monkeypatch.setattr(dl.QMessageBox, "warning",
                        staticmethod(lambda *a, **k: st["boxes"].append(("warn", a[-1])) or QMessageBox.Ok))
    monkeypatch.setattr(dl.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.Yes if st["overwrite"] else QMessageBox.No))

    def _ask_path(parent, title, label, default):
        st["asked_labels"] += 1
        return default

    monkeypatch.setattr(dl, "_ask_path", _ask_path)
    monkeypatch.setattr(dl, "_ask_text", lambda parent, title, label, default: ("Alice", True))
    monkeypatch.setattr(dl, "ask_existing_project", lambda parent, pf: st["existing"])
    monkeypatch.setattr(dl, "ask_save_as", lambda parent, default: st["save_as"])
    return st


def test_new_project_is_named_after_the_image_folder(ui) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    proj = dl.create_project_flow(None, ui["settings"])
    assert proj.path == a.parent / "welding_a.stripelabel.json"
    assert proj.labels_dir == a.parent / "welding_a_labels"
    assert proj.settings["annotator"] == "Alice"
    assert proj.path.is_file()


def test_sibling_datasets_do_not_collide(ui) -> None:
    a = _make_images(ui["root"], "welding_a")
    b = _make_images(ui["root"], "welding_b")
    ui["pick"] = str(a)
    first = dl.create_project_flow(None, ui["settings"])
    text = first.path.read_text(encoding="utf-8")
    ui["pick"] = str(b)
    second = dl.create_project_flow(None, ui["settings"])
    assert first.path != second.path and second.path == b.parent / "welding_b.stripelabel.json"
    assert second.labels_dir != first.labels_dir
    assert first.path.read_text(encoding="utf-8") == text          # 第一个项目原样保留


def test_existing_project_can_be_opened_directly(ui) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    dl.create_project_flow(None, ui["settings"])
    ui["existing"] = "open"
    again = dl.create_project_flow(None, ui["settings"])
    assert again.path == a.parent / "welding_a.stripelabel.json"
    assert ui["asked_labels"] == 1                                 # 没有再问一遍标注目录


def test_second_project_for_the_same_folder_goes_elsewhere(ui, monkeypatch) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    first = dl.create_project_flow(None, ui["settings"])
    text = first.path.read_text(encoding="utf-8")
    ui["existing"] = "new"
    ui["save_as"] = a.parent / "welding_a_bob.stripelabel.json"
    second = dl.create_project_flow(None, ui["settings"])
    assert second.path == ui["save_as"] and second.path.is_file()
    assert first.path.read_text(encoding="utf-8") == text


def test_existing_project_cancel_changes_nothing(ui) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    dl.create_project_flow(None, ui["settings"])
    ui["existing"] = None                                          # 在"打开还是另存"里选了取消
    assert dl.create_project_flow(None, ui["settings"]) is None
    assert sorted(p.name for p in a.parent.iterdir()) == ["welding_a", "welding_a.stripelabel.json"]


def test_unwritable_location_offers_save_as(ui, monkeypatch) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    real_save = dl.save_project

    def refuse_default_location(proj, path):                       # 目录只读：默认位置写不进去
        if Path(path) == dl.default_project_path(a):
            raise PermissionError(13, "拒绝访问", str(path))
        return real_save(proj, path)

    monkeypatch.setattr(dl, "save_project", refuse_default_location)
    ui["save_as"] = ui["root"] / "elsewhere.stripelabel.json"
    proj = dl.create_project_flow(None, ui["settings"])
    assert proj is not None and proj.path == ui["save_as"] and proj.path.is_file()
    assert ui["boxes"][0][0] == "warn" and "拒绝访问" in ui["boxes"][0][1]   # 先说明原因


def test_unwritable_and_cancelled_leaves_a_warning(ui, monkeypatch) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    monkeypatch.setattr(dl, "save_project",
                        lambda proj, path: (_ for _ in ()).throw(PermissionError(13, "拒绝访问", str(path))))
    ui["save_as"] = None                                           # 另存对话框里选了取消
    assert dl.create_project_flow(None, ui["settings"]) is None
    assert len(ui["boxes"]) == 1 and ui["boxes"][0][0] == "warn" and "拒绝访问" in ui["boxes"][0][1]


def test_save_as_target_is_not_overwritten_without_confirmation(ui) -> None:
    a = _make_images(ui["root"], "welding_a")
    ui["pick"] = str(a)
    dl.create_project_flow(None, ui["settings"])
    target = ui["root"] / "existing.stripelabel.json"
    target.write_text("keep me", encoding="utf-8")
    ui["existing"] = "new"
    ui["save_as"] = target
    ui["overwrite"] = False
    assert dl.create_project_flow(None, ui["settings"]) is None
    assert target.read_text(encoding="utf-8") == "keep me"
