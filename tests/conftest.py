import os
import tempfile

# 测试的临时目录一律放在项目根的 .pytest-out/（不在系统 %TEMP% 里碰运气，
# 也不落在仓库根——pytest 会把根目录下的 pytest-of-* / tmp* 当成包去收集）
_HERE = os.path.dirname(os.path.abspath(__file__))
_TMP = os.path.join(os.path.dirname(_HERE), ".pytest-out")
os.makedirs(_TMP, exist_ok=True)
os.environ["TMP"] = _TMP
os.environ["TEMP"] = _TMP
os.environ["TMPDIR"] = _TMP
tempfile.tempdir = _TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
