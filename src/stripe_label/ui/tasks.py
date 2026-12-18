# -*- coding: utf-8 -*-
"""后台任务：耗时的装载和保存放到工作线程，结果经 Qt 信号回到主线程。

用法（在主线程里）::

    task = Task(lambda: open_document(...), parent=self)
    task.done.connect(self._on_loaded)        # 槽是主线程 QObject 的方法 → 自动排队到主线程
    task.failed.connect(self._on_failed)
    task.start()

约定：``fn`` 里不许碰任何 Qt 控件，只做纯 Python / numpy / 文件读写。
``with_progress=True`` 时 ``fn(emit)`` 拿到一个 ``emit(value)``，调用它就把进度
发到主线程（连 ``task.progress``）。
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal


class UserError(Exception):
    """给用户看的错误：界面原样显示这句话，不带异常类名。"""


class Task(QThread):
    """在工作线程里跑 ``fn``；成功发 ``done(结果)``，异常发 ``failed(信息)``。"""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int)

    def __init__(self, fn: Callable, parent=None, with_progress: bool = False):
        super().__init__(parent)
        self._fn = fn
        self._with_progress = with_progress

    def run(self) -> None:  # QThread 的工作线程
        try:
            result = self._fn(self.progress.emit) if self._with_progress else self._fn()
        except Exception as e:  # noqa: BLE001 —— 任何异常都变成信号，不让线程静默死掉
            self.failed.emit(str(e) if isinstance(e, UserError) else f"{type(e).__name__}: {e}")
            return
        self.done.emit(result)
