"""pytest 公共夹具。

测试的临时目录固定在仓库内的 ``.pytest-out/``（已被 .gitignore 忽略），不散落在
仓库根或系统临时目录；界面测试用离屏平台（不需要显示器）。
"""

from __future__ import annotations

import os
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = os.path.join(os.path.dirname(_HERE), ".pytest-out")
os.makedirs(_TMP, exist_ok=True)
for _key in ("TMP", "TEMP", "TMPDIR"):
    os.environ[_key] = _TMP
tempfile.tempdir = _TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_language(monkeypatch):
    """测试里的界面一律中文，和运行机器无关：主窗口启动时会跟随系统语言（CI 是英文系统），
    命令行子命令又会把语言切成英文。这里把"系统语言"钉成中文，并在每个测试前后复位。"""
    from PySide6.QtCore import QLocale

    from stripe_label.i18n import set_language
    from stripe_label.ui import app as app_module

    monkeypatch.setattr(app_module.QLocale, "system",
                        staticmethod(lambda: QLocale(QLocale.Chinese, QLocale.China)))
    set_language("zh_CN")
    yield
    set_language("zh_CN")


@pytest.fixture(scope="session")
def qapp():
    """整个测试会话共用一个 QApplication（QWidget 必须在它之后构造）。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
