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


@pytest.fixture(scope="session")
def qapp():
    """整个测试会话共用一个 QApplication（QWidget 必须在它之后构造）。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
