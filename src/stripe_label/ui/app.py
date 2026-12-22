# -*- coding: utf-8 -*-
"""主窗口：布局、切图与保存的流程、项目打开、语言切换。

线程约定
--------
界面线程只做"画"和"响应输入"。装载一张图、保存一张图都在 `Task` 工作线程里做，
结果经 Qt 信号回到这里（槽是本窗口的方法，Qt 自动排队到界面线程）。工作线程里
不碰任何控件。后台忙的时候 ``busy=True``：主视图只读，快捷键不响应编辑，
状态栏显示"装载中… / 保存中…"，连点文件列表只会去最后点的那一张。
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import numpy as np
from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QLabel, QMainWindow, QMessageBox,
    QDialog, QProgressDialog, QSizePolicy, QSplitter, QVBoxLayout, QWidget,
)

from .. import __version__
from ..core import io as lio
from ..core.batch import batch_auto
from ..core.doc import ImageDoc, open_document
from ..core.edit import SRC_MANUAL
from ..core.params import AutoInitParams
from ..core.project import (
    Project, dir_writable, label_path_for, load_project, meta_path_for, save_project, scan_images,
)
from ..core.recovery import pending_recovery, restore_recovery
from ..i18n import LANGUAGES, set_language, tr
from . import theme
from .actions import DocActions
from .dialogs import GuideDialog, AboutDialog, ask_open_project, create_project_flow
from .params_dialog import AutoInitParamsDialog
from .files_panel import FilesPanel
from .overview import OverviewPanel
from .profile import ProfilePanel, current_fit
from .view import StripeView
from .tasks import Task, UserError


def _process_integrity_rid() -> int | None:
    """Windows：本进程的完整性级别（RID：0x1000 低、0x2000 中、0x3000 高、0x4000 系统）。

    非 Windows、或查不出来，都返回 None。
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        advapi32 = ctypes.windll.advapi32
        kernel32 = ctypes.windll.kernel32
        # 64 位下必须声明类型，否则句柄被截成 32 位（ pseudo 句柄 -1 会变成无效句柄）
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                 wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return None
        try:
            needed = wintypes.DWORD()
            advapi32.GetTokenInformation(token, 25, None, 0, ctypes.byref(needed))       # TokenIntegrityLevel
            buf = ctypes.create_string_buffer(needed.value)
            if not advapi32.GetTokenInformation(token, 25, buf, needed, ctypes.byref(needed)):
                return None
            sid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]                    # TOKEN_MANDATORY_LABEL.Label.Sid
            advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
            advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
            advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
            advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            count = advapi32.GetSidSubAuthorityCount(sid)[0]
            rid = int(advapi32.GetSidSubAuthority(sid, count - 1)[0])
            return rid
        finally:
            kernel32.CloseHandle(token)
    except Exception:
        return None


def _process_is_low_integrity() -> bool:
    """本进程是不是以低于"中"的完整性级别运行（这种进程写不进普通文件夹）。"""
    rid = _process_integrity_rid()
    return rid is not None and rid < 0x2000                                      # SECURITY_MANDATORY_MEDIUM_RID


def _save_denied_message(doc: ImageDoc, err: OSError) -> str:
    """写不进标注目录时状态栏上的话：说清楚改动现在在哪。"""
    if doc.recovery_path is not None:
        what = tr("status_save_denied_recovered", path=doc.recovery_path)
    else:
        what = tr("status_save_denied_kept")
    return tr("status_save_denied", what=what, err=str(err))


class MainWindow(DocActions, QMainWindow):
    def __init__(self, project: Project | None = None, settings: QSettings | None = None,
                 start_index: int | None = None):
        super().__init__()
        self.settings = settings or QSettings("stripe-label", "stripe-label")
        self.project: Project | None = None
        self.images: list[Path] = []
        self.index = 0
        self.doc: ImageDoc | None = None
        self.busy = False                      # 后台正在装载 / 保存
        self._want_index: int | None = None    # 连点时最终想去的那一张
        self._tasks: set[Task] = set()
        self._meta_cache: dict[Path, dict | None] = {}
        self._codes: list[int] = []            # 每张图的状态：0 无标注 / 1 已标未复核 / 2 已复核
        self._space_warned = False

        self.setStyleSheet(theme.STYLESHEET)
        self._build_ui()
        self._build_shortcuts()
        self._init_language()
        self._retranslate()

        self.resize(1500, 940)
        geom = self.settings.value("geometry")
        if geom is not None:
            self.restoreGeometry(geom)

        proj = project if project is not None else self._last_project()
        if proj is not None:
            self.load_project(proj, start_index)
        else:
            self._set_title(None)

    # ---------- 构建 ----------

    def _build_ui(self) -> None:
        self.view = StripeView(self)
        self.view.doc_changed.connect(self._update_panels)
        self.view.col_moved.connect(lambda _c: self._update_panels())
        self.view.selection_changed.connect(lambda: self._update_panels())

        self.overview = OverviewPanel(lambda: self.view.doc)
        self.overview.view = self.view
        self.overview.jump_requested.connect(self.view.jump_to)
        self.overview.setFixedHeight(168)       # 底部概览条：左缩略图 + 右整条曲线
        self.overview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.files = FilesPanel()
        self.files.jump_requested.connect(self.switch_to)
        self.files.filter_changed.connect(self.files.rebuild)

        self.profile = ProfilePanel(
            get_doc=lambda: self.view.doc,
            get_cy=lambda: self.view.view.cy,
            set_value=self.set_col_value,
        )

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(2)
        lv.addWidget(self.view, 1)
        lv.addWidget(self.overview, 0)

        right = QSplitter(Qt.Vertical)
        right.addWidget(self.files)
        right.addWidget(self.profile)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)
        right.setSizes([520, 260])

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1080, 420])
        split.setHandleWidth(3)
        self.setCentralWidget(split)

        # ---- 工具栏 ----
        tb = self.addToolBar("main")
        tb.setMovable(False)

        self.act_open_folder = QAction(self)
        self.act_open_folder.triggered.connect(self.open_folder)
        tb.addAction(self.act_open_folder)
        self.act_open_project = QAction(self)
        self.act_open_project.triggered.connect(self.open_project)
        tb.addAction(self.act_open_project)
        tb.addSeparator()
        self.act_save = QAction(self)
        self.act_save.triggered.connect(self.save_current)
        tb.addAction(self.act_save)
        self.act_save_next = QAction(self)
        self.act_save_next.triggered.connect(self.accept_and_next)
        tb.addAction(self.act_save_next)
        self.act_auto_batch = QAction(self)
        self.act_auto_batch.triggered.connect(self.batch_auto_dialog)
        tb.addAction(self.act_auto_batch)
        self.act_aip = QAction(self)
        self.act_aip.triggered.connect(self.auto_params_dialog)
        tb.addAction(self.act_aip)
        tb.addSeparator()

        self.lbl_definition = QLabel()
        tb.addWidget(self.lbl_definition)
        self.def_combo = QComboBox()
        self.def_combo.addItems(["midline", "band", "ridge"])
        self.def_combo.currentTextChanged.connect(self.change_definition)
        tb.addWidget(self.def_combo)
        tb.addSeparator()
        self.lbl_language = QLabel()
        tb.addWidget(self.lbl_language)
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(list(LANGUAGES.values()))
        self.lang_combo.currentIndexChanged.connect(self._change_language)
        tb.addWidget(self.lang_combo)
        tb.addSeparator()
        self.act_guide = QAction(self)
        self.act_guide.triggered.connect(lambda: GuideDialog(self).exec())
        tb.addAction(self.act_guide)

        # ---- 菜单 ----
        mfile = self.menuBar().addMenu("")
        mfile.addAction(self.act_open_folder)
        mfile.addAction(self.act_open_project)
        mfile.addSeparator()
        mfile.addAction(self.act_save)
        mfile.addAction(self.act_save_next)
        mfile.addSeparator()
        self.act_exit = QAction(self)
        self.act_exit.triggered.connect(self.close)
        mfile.addAction(self.act_exit)
        mhelp = self.menuBar().addMenu("")
        mhelp.addAction(self.act_guide)
        self.act_about = QAction(self)
        self.act_about.triggered.connect(lambda: AboutDialog(__version__, self).exec())
        mhelp.addAction(self.act_about)
        self.menu_file = mfile
        self.menu_help = mhelp

        # ---- 状态栏 ----
        self.lbl_path = QLabel("")
        self.lbl_alerts = QLabel("")
        self.lbl_index = QLabel("")
        sb = self.statusBar()
        sb.addWidget(self.lbl_path, 1)
        sb.addPermanentWidget(self.lbl_alerts)
        sb.addPermanentWidget(self.lbl_index)

    def _build_shortcuts(self) -> None:
        def sc(seq, fn):
            s = QShortcut(QKeySequence(seq), self)
            s.activated.connect(fn)

        sc("Ctrl+S", self.save_current)
        sc("Space", self.accept_and_next)
        sc("D", lambda: self.step(+1))
        sc("A", lambda: self.step(-1))
        sc("U", self.jump_next_pending)
        sc("N", self.next_alert)
        sc("C", self.do_copy_prev)
        sc("E", self.do_extend)
        sc("F", self.do_refit)
        sc("Shift+F", self.do_retrack)
        sc("I", self.do_interpolate)
        sc("T", self.do_smooth)
        sc("L", self.do_line_fill)
        sc("V", self.do_invalid_toggle)
        sc("Del", self.do_delete)
        sc("Ctrl+D", self.do_delete)                 # 选中的这段线真的消失：不画、不写入
        sc("Ctrl+Z", self.do_undo)
        sc("Ctrl+Y", self.do_redo)
        sc("[", lambda: self.do_shift_sel(-1.0))
        sc("X", self.do_clear_selection)
        sc("]", lambda: self.do_shift_sel(+1.0))
        sc("Shift+Up", lambda: self.do_shift_sel(-1.0))
        sc("Shift+Down", lambda: self.do_shift_sel(+1.0))
        sc("Ctrl+Shift+Up", lambda: self.do_shift_sel(-0.1))
        sc("Ctrl+Shift+Down", lambda: self.do_shift_sel(+0.1))
        sc("G", self.cycle_brightness)
        sc("O", self.toggle_old)
        sc("K", self.toggle_alt)
        sc("H", self.show_output_path)
        sc("0", self.view.fit)
        sc("1", lambda: self.view.set_zoom(4.0))
        sc("2", lambda: self.view.set_zoom(8.0))
        sc("3", lambda: self.view.set_zoom(16.0))
        sc("F1", lambda: GuideDialog(self).exec())

    # ---------- 后台任务 ----------

    def _run(self, fn, on_done, on_failed=None, with_progress=False) -> Task:
        """在工作线程里跑 ``fn``；``on_done`` / ``on_failed`` 在界面线程执行。"""
        task = Task(fn, parent=self, with_progress=with_progress)
        task.done.connect(on_done)
        task.failed.connect(on_failed or self._on_task_failed)
        task.finished.connect(lambda t=task: self._tasks.discard(t))
        self._tasks.add(task)
        task.start()
        return task

    def _set_busy(self, busy: bool, message: str = "") -> None:
        if busy == self.busy:
            return
        self.busy = busy
        self.view.readonly = busy
        if busy:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.lbl_path.setStyleSheet("")
        else:
            QApplication.restoreOverrideCursor()
        if message:
            self.lbl_path.setText(message)
        self.view.update()

    def _on_task_failed(self, message: str) -> None:
        self._set_busy(False)
        self.lbl_path.setText(message)
        self.lbl_path.setStyleSheet(f"color: {theme.ERROR};")
        self._update_panels()

    # ---------- 每张图的状态（文件列表的 ✓ ● ○）----------

    def _code_of(self, idx: int) -> int:
        lp = label_path_for(self.project, self.images[idx])
        if not lp.is_file():
            return 0
        mf = meta_path_for(self.project, self.images[idx])
        if mf not in self._meta_cache:
            self._meta_cache[mf] = lio.load_meta(lp, meta_file=mf)
        meta = self._meta_cache[mf]
        return 2 if (meta is not None and meta.get("reviewed")) else 1

    def _compute_codes(self) -> list[int]:
        self._meta_cache.clear()
        return [self._code_of(i) for i in range(len(self.images))]

    def _sync_code(self, idx: int, reviewed: bool | None = None) -> None:
        """保存之后只更新那一张图的状态（磁盘上的元数据刚变过）。"""
        if not self.images or not (0 <= idx < len(self.images)):
            return
        self._meta_cache.pop(meta_path_for(self.project, self.images[idx]), None)
        code = self._code_of(idx) if reviewed is None else (2 if reviewed else 1)
        self._codes[idx] = code
        self.files.update_code(idx, code)

    def _first_pending(self, from_index: int = 0) -> int:
        n = len(self.images)
        for k in range(n):
            i = (from_index + k) % n
            if self._code_of(i) != 2:
                return i
        return 0

    # ---------- 切图（后台装载）----------

    def switch_to(self, idx: int) -> None:
        """切到第 idx 张。后台在忙时只记下目标，忙完再去——连点只装最后点的那张。"""
        if not self.images:
            return
        self._want_index = int(np.clip(int(idx), 0, len(self.images) - 1))
        if self.busy:
            return
        if self.doc is not None and self._want_index == self.doc.index:
            return
        self._load(self._want_index)

    def step(self, d: int) -> None:
        if self.images and not self.busy:
            self.switch_to(self.index + d)

    def jump_next_pending(self) -> None:
        if self.images and not self.busy:
            self.switch_to(self._first_pending(from_index=self.index + 1))

    def _load(self, idx: int, review_current: bool = False, reinit: bool = False) -> None:
        """后台：先保存当前图（有改动，或是要复核），再装载第 idx 张。"""
        prev = self.doc
        need_save = prev is not None and (prev.dirty or review_current)
        project, images = self.project, self.images
        definition = self.def_combo.currentText()
        annotator = project.settings.get("annotator", "")
        self._space_warned = False
        self._set_busy(True, tr("msg_loading_name", name=images[idx].name))

        def work():
            if need_save:
                try:
                    prev.save(reviewed=True if review_current else None)
                except lio.EmptyLabelError as e:      # 一个有效列都没有：告诉人怎么办
                    raise UserError(tr("status_empty_label")) from e
                except OSError as e:                  # 写不进标注目录：说清楚改动在哪
                    raise UserError(_save_denied_message(prev, e)) from e
            return open_document(project, images[idx], idx, images,
                                 definition=definition, annotator=annotator, reinit=reinit)

        def loaded(doc: ImageDoc) -> None:
            if need_save:
                self._sync_code(prev.index, reviewed=bool(prev.st.reviewed))
            self.doc = doc
            self.index = idx
            self._set_busy(False)
            self.view.set_doc(doc)
            self.view.set_hint(self._doc_hint(doc))
            self.files.set_current(idx)
            self._sync_code(idx)
            self.lbl_path.setText(tr("status_output", path=doc.label_file))
            self._update_panels()
            self._set_title(doc.name)
            self.view.setFocus()
            if self._want_index is not None and self._want_index != idx:
                self._load(self._want_index)

        self._run(work, loaded)

    @staticmethod
    def _doc_hint(doc: ImageDoc) -> str:
        s = doc.status
        if s == "narrow_span":
            return tr("hint_narrow")
        if s == "auto:none":
            return tr("hint_auto_none")
        if s == "auto:oldgt":
            return tr("hint_auto_oldgt")
        if s.startswith("auto:"):
            return tr("hint_auto", mode=s[5:])
        return ""

    # ---------- 保存 ----------

    def save_current(self, checked: bool = False, reviewed: bool | None = None) -> None:
        """Ctrl+S：后台保存当前图。"""
        if self._guard():
            return
        doc = self.doc
        if not doc.dirty and reviewed is None:
            self.show_output_path()
            return
        self._set_busy(True, tr("status_saving"))

        def saved(path: Path) -> None:
            self._set_busy(False)
            self._sync_code(doc.index, reviewed=bool(doc.st.reviewed))
            self.lbl_path.setStyleSheet("")
            self.lbl_path.setText(tr("status_saved", path=path))
            self._update_panels()

        def save():
            try:
                return doc.save(reviewed=reviewed)
            except OSError as e:
                raise UserError(_save_denied_message(doc, e)) from e

        self._run(save, saved)

    def accept_and_next(self) -> None:
        """空格：标记为已复核，保存，进下一张。有告警时第一次按只跳到告警处。"""
        if self._guard():
            return
        am = self.doc.alerts_mask()
        if am.any() and not self._space_warned:
            self._space_warned = True
            self.next_alert()
            return
        nxt = self.index + 1
        if nxt < len(self.images):
            self._want_index = nxt
            self._load(nxt, review_current=True)
        else:
            self.save_current(reviewed=True)

    # ---------- 项目 ----------

    def _last_project(self) -> Project | None:
        last = self.settings.value("last_project", "", str)
        if last and Path(last).is_file():
            try:
                return load_project(last)
            except (ValueError, OSError):
                return None
        return None

    def open_folder(self) -> None:
        proj = create_project_flow(self, self.settings)
        if proj is not None:
            self.load_project(proj)

    def open_project(self) -> None:
        pf = ask_open_project(self)
        if pf is None:
            return
        try:
            proj = load_project(pf)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, tr("dlg_open_project_title"), tr("msg_project_error", err=str(e)))
            return
        self.load_project(proj)

    def load_project(self, proj: Project, start_index: int | None = None) -> None:
        if self.busy:
            return
        if self.doc is not None and self.doc.dirty:
            self.doc.save()                      # 换项目是低频操作：这里同步保存
        self.project = proj
        if proj.path is not None:
            self.settings.setValue("last_project", str(proj.path))
        try:
            self.images = scan_images(proj)
        except OSError as e:
            QMessageBox.warning(self, tr("dlg_open_project_title"), tr("msg_project_error", err=str(e)))
            return
        self.doc = None
        self.view.set_doc(None)
        if not self.images:
            QMessageBox.information(self, "", tr("msg_no_images"))
            return
        self._offer_recovery(proj)
        self._codes = self._compute_codes()
        self._meta_cache.clear()
        self.files.set_data([p.name for p in self.images], list(self._codes), -1)
        self._warn_if_unwritable(proj)
        self.def_combo.blockSignals(True)
        self.def_combo.setCurrentText(proj.settings.get("definition", "midline"))
        self.def_combo.blockSignals(False)
        self.switch_to(start_index if start_index is not None else self._first_pending())

    def auto_params_dialog(self) -> None:
        """编辑项目的自动初值参数：改完写回项目文件。当前图没有人工改动、也没复核时，立刻按新参数重算。"""
        if self.project is None or self.busy:
            return
        old = AutoInitParams.from_settings(self.project.settings)
        fit = current_fit(self.doc, lambda: self.view.view.cy)[1] if self.doc is not None else None
        measured = (fit.contrast, fit.fwhm) if fit is not None and fit.ok else None
        dlg = AutoInitParamsDialog(old, measured, self)
        if dlg.exec() != QDialog.Accepted:
            return
        new = dlg.params()
        self.project.settings["auto_init"] = new.as_settings()
        self.save_project_file()
        self.view.set_hint(tr("hint_aip_saved"))
        doc = self.doc
        if doc is None or new == old:
            return
        doc.aip = new
        pure_auto = (not doc.st.reviewed and not doc.st.pinned.any()
                     and not (doc.st.src == SRC_MANUAL).any())
        if pure_auto:
            self._load(doc.index, reinit=True)
        else:
            doc.refresh_quality()
            self._update_panels()

    def _offer_recovery(self, proj: Project) -> None:
        """上次有标注没存进标注目录（暂存过）：问一句要不要写回去。"""
        pend = pending_recovery(proj, proj.labels_dir)
        if not pend:
            return
        if QMessageBox.question(self, tr("msg_recovery_title"),
                                tr("msg_recovery_body", n=len(pend), folder=str(pend[0].info.parent))) != QMessageBox.Yes:
            return
        done, failed = restore_recovery(pend)
        key = "msg_recovery_done" if not failed else "msg_recovery_failed"
        QMessageBox.information(self, tr("msg_recovery_title"), tr(key, n=done if not failed else failed))

    def _warn_if_unwritable(self, proj: Project) -> None:
        """打开项目时先试一次"能不能往标注目录新建文件"——存不了要现在就说，不要等人标完一张才发现。"""
        bad = [str(d) for d in (proj.labels_dir, proj.meta_dir_resolved()) if not dir_writable(d)]
        if not bad:
            return
        if _process_is_low_integrity():
            hint = tr("hint_low_integrity")
        else:
            hint = tr("hint_unwritable_generic")
        QMessageBox.warning(self, tr("msg_unwritable_title"), tr("msg_unwritable_body", dirs="\n".join(bad), hint=hint))

    def save_project_file(self) -> None:
        """把项目设置写回项目文件（中心定义等）。写不进去只在主视图提示，不打断标注。"""
        if self.project is None or self.project.path is None:
            return
        try:
            save_project(self.project, self.project.path)
        except OSError as e:
            self.view.set_hint(tr("status_save_failed", err=str(e)))

    def batch_auto_dialog(self) -> None:
        """批量自动初值：给所有未复核的图重算（当前打开的这张跳过，避免和内存里的冲突）。"""
        if self.project is None or self.busy:
            return
        project, images, skip = self.project, self.images, self.index
        dlg = QProgressDialog(tr("msg_auto_batch_title"), tr("dlg_cancel"), 0, len(images), self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setAutoClose(False)               # 收尾统一放在 finished / failed 里
        dlg.setAutoReset(False)
        stop = threading.Event()              # 取消标志：工作线程只读它，不碰任何控件
        dlg.canceled.connect(stop.set)
        result: dict = {}

        def work(progress):
            return batch_auto(project, images, stop.is_set, progress,
                             overwrite_unreviewed=True, skip={skip})

        def close_dlg() -> None:
            dlg.reset()
            dlg.hide()
            dlg.deleteLater()

        def finished() -> None:
            close_dlg()
            done, skipped = result.get("r", (0, 0))
            self._codes = self._compute_codes()
            self._meta_cache.clear()
            self.files.set_data([p.name for p in self.images], list(self._codes), self.index)
            failed = len(result.get("failed", []))
            key = "msg_auto_batch_canceled" if stop.is_set() else "msg_auto_batch_done"
            QMessageBox.information(self, tr("msg_auto_batch_title"),
                                    tr(key, done=done, skipped=skipped, failed=failed))

        def failed(message: str) -> None:
            close_dlg()
            QMessageBox.warning(self, tr("msg_auto_batch_title"), message)

        def got(value) -> None:
            result["r"] = (value.done, value.skipped)
            result["failed"] = value.failed
            finished()

        task = self._run(work, got, on_failed=failed, with_progress=True)
        task.progress.connect(dlg.setValue)   # 进度 = 已处理的图片数，量程 = 图片总数
        dlg.setValue(0)

    # ---------- 刷新 ----------

    def _update_panels(self) -> None:
        self.view.update()
        self.profile.update()
        self.overview.update()
        if self.doc is None:
            self.lbl_index.setText("")
            self.lbl_alerts.setText("")
            return
        self.lbl_alerts.setText(tr("status_alerts", n=int(self.doc.alerts_mask().sum())))
        mark = tr("status_reviewed") if self.doc.st.reviewed else tr("status_unsaved")
        self.lbl_index.setText(tr("status_index", i=self.index + 1, total=len(self.images),
                                  name=self.doc.name) + " · " + mark)

    def _set_title(self, name: str | None) -> None:
        base = f"stripe-label {__version__}"
        self.setWindowTitle(base if name is None else f"{name} — {base}")

    # ---------- 语言 ----------

    def _init_language(self) -> None:
        lang = self.settings.value("language", "", str)
        if lang not in LANGUAGES:
            lang = "zh_CN" if QLocale.system().name().lower().startswith("zh") else "en"
        set_language(lang)
        self.lang_combo.blockSignals(True)
        self.lang_combo.setCurrentText(LANGUAGES[lang])
        self.lang_combo.blockSignals(False)

    def _change_language(self, _i: int) -> None:
        lang = next(k for k, v in LANGUAGES.items() if v == self.lang_combo.currentText())
        set_language(lang)
        self.settings.setValue("language", lang)
        self._retranslate()
        self.view.set_hint(self._doc_hint(self.doc) if self.doc is not None else "")
        self._update_panels()

    def _retranslate(self) -> None:
        self.act_open_folder.setText(tr("act_open_folder"))
        self.act_open_project.setText(tr("act_open_project"))
        self.act_save.setText(tr("act_save"))
        self.act_save_next.setText(tr("act_save_next"))
        self.act_auto_batch.setText(tr("act_auto_batch"))
        self.act_aip.setText(tr("act_aip"))
        self.act_guide.setText(tr("act_guide"))
        self.act_about.setText(tr("act_about"))
        self.act_exit.setText(tr("act_exit"))
        self.menu_file.setTitle(tr("menu_file"))
        self.menu_help.setTitle(tr("menu_help"))
        self.lbl_definition.setText(tr("lbl_definition"))
        self.lbl_language.setText(tr("lbl_language"))
        self.files.retranslate()

    # ---------- 关闭 ----------

    def closeEvent(self, e) -> None:  # noqa: N802
        for t in list(self._tasks):               # 后台任务都很短，等它们收尾
            t.wait(5000)
        if self.doc is not None and self.doc.dirty:
            try:
                self.doc.save()
            except OSError as err:
                if self.doc.recovery_path is None:          # 哪儿都没存上：不放人走
                    QMessageBox.warning(self, tr("dlg_open_project_title"),
                                        tr("status_save_failed", err=str(err)))
                    e.ignore()
                    return
                QMessageBox.information(self, tr("dlg_open_project_title"),   # 已暂存：下次打开时恢复
                                         tr("status_saved_to_recovery", path=self.doc.recovery_path))
        self.settings.setValue("geometry", self.saveGeometry())
        if self.project is not None and self.project.path is not None:
            self.settings.setValue("last_project", str(self.project.path))
        super().closeEvent(e)

