# -*- coding: utf-8 -*-
"""主窗口：菜单/工具栏、主视图+概览（左）、文件列表+剖面（右）、状态栏、全部快捷键。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressDialog, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)

from .. import __version__
from ..core import io as lio
from ..core.doc import ImageDoc, open_document
from ..core.edit import set_point as core_set_point
from ..core.project import (
    Project, label_path_for, load_project, meta_path_for, scan_images,
)
from ..i18n import LANGUAGES, language, set_language, tr
from . import theme
from .dialogs import GuideDialog, AboutDialog, ask_open_project, create_project_flow
from .files_panel import FilesPanel
from .overview import OverviewPanel
from .profile import ProfilePanel
from .view import StripeView, ZOOM_MAX
from .worker import batch_auto


class MainWindow(QMainWindow):
    def __init__(self, project: Project | None = None, settings: QSettings | None = None,
                 start_index: int | None = None):
        super().__init__()
        self.settings = settings or QSettings("stripe-label", "stripe-label")
        if project is None:
            last = self.settings.value("last_project", "", str)
            if last and Path(last).is_file():
                try:
                    project = load_project(last)
                except (ValueError, OSError):
                    project = None
        self.project: Project | None = project
        self.images: list[Path] = scan_images(project) if project else []
        self.index = 0
        self.doc: ImageDoc | None = None
        self._space_warned = False
        self._threads: list[object] = []

        self.setStyleSheet(theme.STYLESHEET)
        self._build_ui()
        self._build_shortcuts()
        self._retranslate()

        lang = self.settings.value("language", "", str) or (
            "zh_CN" if QLocale.system().name().lower().startswith("zh") else "en")
        self.lang_combo.setCurrentText(LANGUAGES[language()] if language() in LANGUAGES else lang)
        # 上面 setCurrentText 不触发 set_language；显式按保存值来：
        saved_lang = self.settings.value("language", "", str)
        if saved_lang:
            set_language(saved_lang)

        self.resize(1500, 940)
        geom = self.settings.value("geometry")
        if geom is not None:
            self.restoreGeometry(geom)

        if project is not None and self.images:
            self.switch_to(start_index if start_index is not None else self._first_pending())
        else:
            self._set_title(None)

    # ---------- UI 构建 ----------

    def _build_ui(self) -> None:
        self.view = StripeView(self)
        self.view.doc_changed.connect(self._on_doc_changed)
        self.view.col_moved.connect(lambda _c: self._update_status())
        self.view.selection_changed.connect(lambda: self._update_status())

        self.overview = OverviewPanel(lambda: self.view.doc)
        self.overview.view = self.view
        self.overview.jump_requested.connect(
            lambda x, y: (setattr(self.doc.view, "cx", x),
                          setattr(self.doc.view, "cy", y), self.view.update()))

        self.files = FilesPanel()
        self.files.jump_requested.connect(self.switch_to)
        self.files.status_changed.connect(self.files.rebuild)

        self.profile = ProfilePanel(
            get_doc=lambda: self.view.doc,
            get_cy=lambda: self.doc.view.cy if self.doc else 0.0,
            set_value=self._set_col_value,
        )

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(2)
        lv.addWidget(self.view, 1)
        lv.addWidget(self.overview)

        right = QSplitter(Qt.Vertical)
        right.addWidget(self.files)
        right.addWidget(self.profile)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1100, 340])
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
        self.act_save.triggered.connect(lambda: self._save_current(keep_next=False))
        tb.addAction(self.act_save)
        self.act_save_next = QAction(self)
        self.act_save_next.triggered.connect(lambda: self._accept(save_next=True))
        tb.addAction(self.act_save_next)
        self.act_auto_batch = QAction(self)
        self.act_auto_batch.triggered.connect(self.batch_auto_dialog)
        tb.addAction(self.act_auto_batch)
        tb.addSeparator()

        self.lbl_definition = QLabel()
        tb.addWidget(self.lbl_definition)
        self.def_combo = QComboBox()
        self.def_combo.addItems(["midline", "band", "ridge"])
        self.def_combo.currentTextChanged.connect(self._change_definition)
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

    # ---------- 快捷键 ----------

    def _build_shortcuts(self) -> None:
        def sc(seq, fn):
            s = QShortcut(QKeySequence(seq), self)
            s.activated.connect(fn)
            return s

        sc("Ctrl+S", lambda: self._save_current())
        sc("Space", lambda: self._accept(save_next=True))
        sc("D", lambda: self._step(+1))
        sc("A", lambda: self._step(-1))
        sc("U", lambda: self.switch_to(self._first_pending(from_index=self.index + 1)))
        sc("N", self._next_alert)
        sc("C", self._copy_prev)
        sc("E", self._extend)
        sc("F", self._refit)
        sc("Shift+F", self._retrack)
        sc("I", self._interpolate)
        sc("T", self._smooth)
        sc("L", self._line_fill)
        sc("V", self._invalid_toggle)
        sc("Del", self._delete_sel)
        sc("Ctrl+Z", self._undo)
        sc("Ctrl+Y", self._redo)
        sc("[", lambda: self._shift_sel(-1.0))
        sc("]", lambda: self._shift_sel(+1.0))
        sc("Shift+Up", lambda: self._shift_sel_dy(-1.0))
        sc("Shift+Down", lambda: self._shift_sel_dy(+1.0))
        sc("Ctrl+Shift+Up", lambda: self._shift_sel_dy(-0.1))
        sc("Ctrl+Shift+Down", lambda: self._shift_sel_dy(+0.1))
        sc("G", self._cycle_bright)
        sc("O", self._toggle_old)
        sc("K", self._toggle_alt)
        sc("H", self._show_output_path)
        sc("0", self.view.fit)
        sc("1", lambda: self.view.set_zoom_preset(4.0))
        sc("2", lambda: self.view.set_zoom_preset(8.0))
        sc("3", lambda: self.view.set_zoom_preset(16.0))
        sc("F1", lambda: GuideDialog(self).exec())

    def _typing(self) -> bool:
        w = QApplication.focusWidget()
        return isinstance(w, (QLineEdit, QComboBox, QTextEdit))

    def _guard(self) -> bool:
        """正在输入框里打字时不触发快捷键。"""
        if self._typing() or self.doc is None:
            return True
        return False

    # ---------- 导航与装载 ----------

    def _first_pending(self, from_index: int = 0) -> int:
        for k in range(len(self.images)):
            i = (from_index + k) % len(self.images)
            lp = label_path_for(self.project, self.images[i])
            meta = lio.load_meta(lp, meta_path_for(self.project, self.images[i]))
            if meta is None or not meta.get("reviewed"):
                return i
        return 0

    def switch_to(self, idx: int) -> None:
        if not self.images:
            return
        idx = int(np.clip(int(idx), 0, len(self.images) - 1))
        if self.doc is not None and idx == self.doc.index:
            return
        if self.doc is not None and self.doc.dirty:
            self.doc.save()          # 离开时自动保存（保持复核状态）
        self.index = idx
        self.doc = open_document(
            self.project, self.images[idx], idx, self.images,
            prev_labels=None,
            definition=self.def_combo.currentText(),
            annotator=self.project.settings.get("annotator", ""),
        )
        # 上一帧的标注（宽度按本图对上才用）
        if idx > 0:
            pp = label_path_for(self.project, self.images[idx - 1])
            if pp.is_file():
                try:
                    y, _, _ = lio.load_v2(pp, width=self.doc.W, max_y=self.doc.H)
                    self.doc.prev_y = y
                except ValueError:
                    self.doc.prev_y = None
        self._space_warned = False
        self.view.set_doc(self.doc)
        self._refresh_files()
        self._update_status()
        self._set_title(self.doc.name)

    def _step(self, d: int) -> None:
        if not self.images:
            return
        self.switch_to(self.index + d)

    # ---------- 操作 ----------

    def _accept(self, save_next: bool) -> None:
        if self._guard():
            return
        am = self.doc.alerts_mask()
        if am.any() and not self._space_warned:
            x = int(np.flatnonzero(am)[0])
            self._space_warned = True
            self.doc.view.cx = float(x)
            if np.isfinite(self.doc.st.y[x]):
                self.doc.view.cy = float(np.clip(self.doc.st.y[x], 0, self.doc.H - 1))
            self.doc.status = f"alert@{x}"
            self.view.update()
            return
        lp = self.doc.save(reviewed=True)
        self.doc.status = "saved"
        self.lbl_path.setText(tr("status_saved", path=str(lp)))
        if save_next:
            self._step(+1)
        else:
            self._refresh_files()
            self._update_status()
            self.view.update()

    def _save_current(self, keep_next: bool = True) -> None:
        if self._guard():
            return
        lp = self.doc.save()
        self.lbl_path.setText(tr("status_saved", path=str(lp)))
        self._refresh_files()
        self._update_status()
        self.view.update()

    def _refit(self):
        if self._guard():
            return
        n = self.doc.refit_span()
        self.doc.status = tr("hint_refit", n=n) if n else self.doc.status
        self._after_edit()

    def _retrack(self):
        if self._guard():
            return
        seed = self.doc.cur_col
        if self.doc.retrack_span():
            self.doc.status = tr("hint_retrack", seed=seed)
            self._after_edit()

    def _interpolate(self):
        if self._guard():
            return
        ok = self.doc.interpolate_sel()
        self.doc.status = tr("hint_interpolated") if ok else tr("hint_need_points")
        self._after_edit()

    def _smooth(self):
        if self._guard():
            return
        n = self.doc.smooth_sel()
        self.doc.status = tr("hint_smoothed", n=n) if n else ""
        self._after_edit()

    def _line_fill(self):
        if self._guard():
            return
        ok = self.doc.line_fill_sel()
        self.doc.status = tr("hint_line_fill") if ok else ""
        self._after_edit()

    def _delete_sel(self):
        if self._guard():
            return
        n = self.doc.delete_sel()
        if n:
            self.doc.status = tr("hint_deleted", n=n)
            self._after_edit()

    def _invalid_toggle(self):
        if self._guard():
            return
        msg = self.doc.invalid_toggle_sel()
        if msg.startswith("invalidated"):
            self.doc.status = tr("hint_invalidated", n=int(msg.split()[-1]))
        elif msg.startswith("restored"):
            self.doc.status = tr("hint_restored", n=int(msg.split()[-1]))
        self._after_edit()

    def _undo(self):
        if self._guard():
            return
        self.doc.st.undo()
        self.doc.dirty = True
        self.doc.refresh_quality()
        self._after_edit()

    def _redo(self):
        if self._guard():
            return
        self.doc.st.redo()
        self.doc.dirty = True
        self.doc.refresh_quality()
        self._after_edit()

    def _shift_sel(self, dy: float):
        if self._guard():
            return
        self.doc.shift_sel(dy, taper=0)
        self._after_edit()

    def _shift_sel_dy(self, dy: float):
        if self._guard():
            return
        self.doc.shift_sel(dy)
        self._after_edit()

    def _copy_prev(self):
        if self._guard():
            return
        res = self.doc.copy_prev()
        if res is None:
            self.doc.status = tr("hint_no_prev")
        else:
            _dx, _changed, hl = res
            self.doc.status = tr("hint_copied", n=int(hl.sum()))
            self._after_edit()

    def _extend(self):
        if self._guard():
            return
        ok = self.doc.extend_span()
        self.doc.status = tr("hint_extended") if ok else tr("hint_already_full")
        self._after_edit()

    def _next_alert(self):
        if self._guard():
            return
        am = self.doc.alerts_mask()
        if not am.any():
            return
        nxt = np.flatnonzero(am & (np.arange(self.doc.W) > self.doc.cur_col))
        x = int(nxt[0]) if nxt.size else int(np.flatnonzero(am)[0])
        self.doc.cur_col = x
        self.doc.view.cx = float(x)
        if np.isfinite(self.doc.st.y[x]):
            self.doc.view.cy = float(np.clip(self.doc.st.y[x], 0, self.doc.H - 1))
        self.view.update()
        self._update_status()

    def _cycle_bright(self):
        if self._guard():
            return
        self.view.view.bright = (self.view.view.bright + 1) % 3
        self.view._img_cache.clear()
        self.view.update()

    def _toggle_old(self):
        self.view.view.show_old = not self.view.view.show_old
        self.view.update()

    def _toggle_alt(self):
        self.view.view.show_alt = not self.view.view.show_alt
        self.view.update()

    def _show_output_path(self):
        if self._guard():
            return
        self.lbl_path.setText(tr("status_saved", path=str(self.doc.label_file)))

    def _set_col_value(self, col: int, value: float) -> None:
        if self.doc is None:
            return
        core_set_point(self.doc.st, col, float(value), pin=False)
        self.doc.dirty = True
        self._after_edit(repaint_view=False)

    def _after_edit(self, repaint_view: bool = True) -> None:
        self._update_status()
        self.view.update()
        self.profile.update()
        self.overview.update()
        if repaint_view:
            self.view.doc_changed.emit()

    def _change_definition(self, defn: str) -> None:
        if self.doc is None:
            return
        self.doc.st.defn = defn
        self.project.settings["definition"] = defn
        self.doc.dirty = True
        self.doc.refresh_quality()
        self._after_edit()

    def _change_language(self, _i: int) -> None:
        name = self.lang_combo.currentText()
        lang = next(k for k, v in LANGUAGES.items() if v == name)
        set_language(lang)
        self.settings.setValue("language", lang)
        self._retranslate()

    # ---------- 打开 ----------

    def open_folder(self):
        proj = create_project_flow(self, self.settings)
        if proj is None:
            return
        self._set_project(proj)

    def open_project(self):
        pf = ask_open_project(self)
        if pf is None:
            return
        try:
            proj = load_project(pf)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, tr("dlg_open_project_title"),
                                tr("msg_project_error", err=str(e)))
            return
        self._set_project(proj)

    def _set_project(self, proj: Project):
        self.project = proj
        self.settings.setValue("last_project", str(
            (proj.base_dir / "project.stripelabel.json")))
        self.images = scan_images(proj)
        if not self.images:
            QMessageBox.information(self, "", tr("msg_no_images"))
            return
        self.doc = None
        self.switch_to(self._first_pending())

    def batch_auto_dialog(self):
        if self.project is None or self._guard():
            return
        dlg = QProgressDialog(tr("msg_auto_batch_title"), "Cancel", 0, len(self.images), self)
        dlg.setWindowModality(Qt.WindowModal)
        result: dict = {}

        def progress(done, total):
            dlg.setValue(done)
            QApplication.processEvents()

        def work():
            result["r"] = batch_auto(self.project, progress, should_stop=dlg.wasCanceled)

        def finished():
            dlg.reset()
            done, skipped = result.get("r", (0, 0))
            QMessageBox.information(self, tr("msg_auto_batch_title"),
                                    tr("msg_auto_batch_done", done=done, skipped=skipped))
            self._refresh_files()
            self._update_status()
            self.view.update()

        from .worker import run_in_thread

        self._threads.append(run_in_thread(work, on_done=lambda _v: finished()))

    # ---------- 刷新 ----------

    def _refresh_files(self):
        codes = []
        done = 0
        for p in self.images:
            lp = label_path_for(self.project, p)
            meta = lio.load_meta(lp, meta_path_for(self.project, p))
            if not lp.is_file():
                codes.append(0)
            elif meta is not None and meta.get("reviewed"):
                codes.append(2)
                done += 1
            else:
                codes.append(1)
        self.files.set_data([p.name for p in self.images], codes, self.index)
        self._n_done = done

    def _update_status(self):
        if self.doc is None:
            self.lbl_index.setText("")
            self.lbl_alerts.setText("")
            return
        n_alerts = int(self.doc.alerts_mask().sum())
        self.lbl_alerts.setText(tr("status_alerts", n=n_alerts))
        mark = tr("status_reviewed") if self.doc.st.reviewed else tr("status_unsaved")
        self.lbl_index.setText(tr("status_index", i=self.index + 1, total=len(self.images),
                                  name=self.doc.name) + (" · " + mark if self.doc.st.reviewed else ""))
        if self.doc.status == "saved":
            self.lbl_path.setText(tr("status_saved", path=str(self.doc.label_file)))

    def _set_title(self, name: str | None):
        base = f"stripe-label {__version__}"
        self.setWindowTitle(base if name is None else f"{name} — {base}")

    def _on_doc_changed(self):
        self._update_status()
        self.profile.update()
        self.overview.update()

    # ---------- 语言 ----------

    def _retranslate(self):
        self.act_open_folder.setText(tr("act_open_folder"))
        self.act_open_project.setText(tr("act_open_project"))
        self.act_save.setText(tr("act_save"))
        self.act_save_next.setText(tr("act_save_next"))
        self.act_auto_batch.setText(tr("act_auto_batch"))
        self.act_guide.setText(tr("act_guide"))
        self.act_about.setText(tr("act_about"))
        self.act_exit.setText(tr("act_exit"))
        self.menu_file.setTitle(tr("menu_file"))
        self.menu_help.setTitle(tr("menu_help"))
        self.lbl_definition.setText(tr("lbl_definition"))
        self.lbl_language.setText(tr("lbl_language"))
        self.search_placeholder()

    def search_placeholder(self):
        self.files.search.setPlaceholderText(tr("files_search"))
        cur = self.files.filter.currentIndex()
        self.files.filter.setItemText(0, tr("files_all"))
        self.files.filter.setItemText(1, tr("files_pending"))
        self.files.filter.setItemText(2, tr("files_done"))
        self.files.filter.setCurrentIndex(cur)
        self.files.legend.setText(tr("files_legend"))

    # ---------- 关闭 ----------

    def closeEvent(self, e):  # noqa: N802
        if self.doc is not None and self.doc.dirty:
            self.doc.save()
        self.settings.setValue("geometry", self.saveGeometry())
        if self.project is not None:
            self.settings.setValue("last_project", str(
                self.project.base_dir / "project.stripelabel.json"))
        super().closeEvent(e)
