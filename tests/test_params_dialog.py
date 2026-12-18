"""自动初值参数对话框：配方、校验、写回项目文件、当前图按新参数重算。"""

import json
import time

import cv2
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog

from stripe_label.core.params import AutoInitParams
from stripe_label.core.project import scan_images
from stripe_label.ui.app import MainWindow
from stripe_label.ui.params_dialog import AutoInitParamsDialog

from tests.helpers import make_project, stripe_scene

DIM = AutoInitParams(min_contrast=54.0, prominence=22.5)


def test_recipes_follow_the_measured_values(qapp) -> None:
    dlg = AutoInitParamsDialog(AutoInitParams(), measured=(100.0, 8.0))
    assert dlg.params() == AutoInitParams()
    dlg._dim()
    assert dlg.params() == AutoInitParams(min_contrast=60.0, prominence=25.0)
    dlg._reset()
    dlg._thick()
    assert dlg.params() == AutoInitParams(max_fwhm=20.0, wide_fwhm=12.0, fit_radius=12, refit_radius=8)
    dlg._reset()
    dlg._thin()
    assert dlg.params() == AutoInitParams(thin_fwhm=0.0)


def test_invalid_values_are_reported_not_accepted(qapp) -> None:
    dlg = AutoInitParamsDialog(AutoInitParams())
    dlg._edits["max_fwhm"].setValue(60.0)                 # 不小于 2 × fit_radius
    with pytest.raises(ValueError, match="fit_radius"):
        dlg.params()
    dlg.accept()
    assert dlg.result() != QDialog.Accepted and "fit_radius" in dlg._err.text()
    dlg._reset()
    dlg.accept()
    assert dlg.result() == QDialog.Accepted and dlg._err.text() == ""


def test_recipe_buttons_need_a_measurement(qapp) -> None:
    dlg = AutoInitParamsDialog(AutoInitParams())
    assert not dlg.btn_dim.isEnabled() and not dlg.btn_thick.isEnabled()
    dlg2 = AutoInitParamsDialog(AutoInitParams(), measured=(200.0, 10.0))
    assert dlg2.btn_dim.isEnabled() and dlg2.btn_thick.isEnabled()


def _wait_idle(win: MainWindow, timeout: float = 20.0) -> bool:
    app = QApplication.instance()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if not win.busy and not win._tasks and win.doc is not None and win._want_index == win.doc.index:
            return True
        time.sleep(0.005)
    return False


@pytest.fixture()
def dim_win(tmp_path, qapp):
    """两张偏暗的图：默认参数下自动初值一条线都没有。"""
    proj = make_project(tmp_path, n=2)
    for k, p in enumerate(scan_images(proj)):
        g, _t = stripe_scene(h=300, w=800, amp=90.0, seed=k)
        cv2.imencode(".png", g.astype("uint8"))[1].tofile(str(p))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    settings.setValue("language", "zh_CN")
    w = MainWindow(project=proj, settings=settings)
    assert _wait_idle(w) and w.doc.st.valid_cols().size == 0
    yield w
    w.close()
    w.settings.clear()


def _apply(values: dict):
    def fake_exec(self):
        for name, value in values.items():
            self._edits[name].setValue(value)
        return QDialog.Accepted
    return fake_exec


def test_recipe_in_dialog_makes_the_dim_stripe_appear(dim_win, monkeypatch) -> None:
    monkeypatch.setattr(AutoInitParamsDialog, "exec", _apply({"min_contrast": 54.0, "prominence": 22.5}))
    dim_win.auto_params_dialog()
    assert _wait_idle(dim_win)
    assert dim_win.doc.st.valid_cols().size > 100                    # 当前图按新参数重算出了线
    assert dim_win.doc.aip == DIM
    saved = json.loads(dim_win.project.path.read_text(encoding="utf-8"))["settings"]["auto_init"]
    assert saved == {"min_contrast": 54.0, "prominence": 22.5, "max_fwhm": 24.0, "wide_fwhm": 16.0,
                     "thin_fwhm": 2.5, "fit_radius": 14, "refit_radius": 8}


def test_manual_work_survives_a_parameter_change(dim_win, monkeypatch) -> None:
    """当前图有人工改动时，改参数不重算这张图；取消对话框什么都不改。"""
    dim_win.doc.set_point(400, 120.0)
    monkeypatch.setattr(AutoInitParamsDialog, "exec", lambda self: QDialog.Rejected)
    dim_win.auto_params_dialog()
    assert "auto_init" not in dim_win.project.settings

    monkeypatch.setattr(AutoInitParamsDialog, "exec", _apply({"min_contrast": 54.0, "prominence": 22.5}))
    dim_win.auto_params_dialog()
    assert _wait_idle(dim_win)
    assert dim_win.doc.st.pinned[400] and dim_win.doc.st.y[400] == 120.0
    assert dim_win.doc.aip == DIM
