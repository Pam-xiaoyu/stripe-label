# -*- coding: utf-8 -*-
"""后台线程：单图自动初值、批量自动初值（不冻结界面）。"""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from ..core import io as lio
from ..core.autoinit import track as _track  # noqa: F401（保留给后续扩展）
from ..core.doc import open_document
from ..core.project import Project, label_path_for, meta_path_for, scan_images


def run_in_thread(fn, on_done=None, on_error=None, on_worker_signal=None,
                  with_progress: bool = False) -> QThread:
    """在 QThread 里跑 `fn`；结束/出错/进度都经 Qt 信号回到主线程。

    ``with_progress=True`` 时 ``fn(emit)`` 拿一个 ``emit(value)`` 回调：调用它就把
    ``value`` 发到 ``on_worker_signal(value)``（主线程执行）；不调也没关系。
    """
    from PySide6.QtCore import Signal

    class _Runner(QObject):
        done = Signal(object)
        failed = Signal(str)
        progress = Signal(object)

        def run(self):
            try:
                result = fn(self.progress.emit) if with_progress else fn()
                self.done.emit(result)
            except Exception as e:  # noqa: BLE001
                self.failed.emit(f"{type(e).__name__}: {e}")

    thread = QThread()
    runner = _Runner()
    runner.moveToThread(thread)
    thread._runner = runner                     # 防 GC

    def _cleanup():
        thread.quit()          # 不在这里 wait：done 信号可能回到 worker 线程自身，wait 会自锁

    runner.done.connect(on_done or (lambda _v: None))
    runner.done.connect(_cleanup)
    if on_worker_signal is not None:
        runner.progress.connect(on_worker_signal)
    if on_error is not None:
        runner.failed.connect(on_error)
    else:
        runner.failed.connect(lambda msg: None)
        runner.failed.connect(_cleanup)
    thread.started.connect(runner.run)
    thread.start()
    return thread


def load_doc_in_thread(project: Project, img_path, index: int, images: list,
                       prev_labels, definition: str, annotator: str,
                       on_done, on_error=None) -> QThread:
    """后台装载一张图（含自动初值），完成回 `on_done(doc)`。"""
    return run_in_thread(
        lambda: open_document(project, img_path, index, images,
                              prev_labels=prev_labels, definition=definition,
                              annotator=annotator),
        on_done=on_done, on_error=on_error,
    )


def batch_auto(project: Project, progress_cb, should_stop=lambda: False) -> tuple[int, int]:
    """同步批处理（在 worker 线程里调用）：给未复核的图出自动初值。

    返回 (完成数, 跳过数)。progress_cb(done, total) 每张报一次。
    """
    images = scan_images(project)
    done = skipped = 0
    total = len(images)
    for i, p in enumerate(images):
        if should_stop():
            break
        lp = label_path_for(project, p)
        meta = lio.load_meta(lp, meta_file=meta_path_for(project, p)) if lp.is_file() else None
        if meta is not None and meta.get("reviewed"):
            skipped += 1
        else:
            open_document(project, p, i, images, prev_labels=None,
                          definition=project.settings.get("definition", "midline"),
                          annotator=project.settings.get("annotator", "")).save(reviewed=False)
            done += 1
        progress_cb(i + 1, total)
    return done, skipped
