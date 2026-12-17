# -*- coding: utf-8 -*-
"""主窗口：菜单/工具栏、主视图+概览（左）、文件列表+剖面（右）、状态栏、全部快捷键。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressDialog, QSizePolicy, QSplitter, QTextEdit, QVBoxLayout, QWidget,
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
from .worker import run_in_thread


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
        self._meta_cache: dict[Path, dict | None] = {}     # meta 路径 -> 已解析的 meta
        self._codes: list[int] = []                        # 每张图的状态码（0 无 / 1 已标未复核 / 2 已复核）
        self._doc_cache: "OrderedDict[int, ImageDoc]" = __import__("collections").OrderedDict()
        self._preload: dict[int, tuple] = {}               # idx -> (thread, box, gen)
        self._preload_queue: "OrderedDict[int, int]" = __import__("collections").OrderedDict()
        self._preload_busy = False
        self._preload_gen = 0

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
            self._load_files_panel()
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
        self.files.filter_changed.connect(self._on_filter_changed)

        self.profile = ProfilePanel(
            get_doc=lambda: self.view.doc,
            get_cy=lambda: self.doc.view.cy if self.doc else 0.0,
            set_value=self._set_col_value,
        )

        self.overview.setFixedHeight(168)        # 底部概览条：左缩略 + 右整条曲线并排
        self.overview.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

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
        right.setChildrenCollapsible(True)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1080, 420])
        split.setHandleWidth(3)
        self.split = split
        self.right_split = right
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

    # ---------- 状态缓存（切图 O(1)：不再每次重扫 415 张的标注/元数据） ----------

    def _code_of(self, idx: int) -> int:
        """单张图的状态码：0 无标注 / 1 已标未复核 / 2 已复核。"""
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

    def _load_files_panel(self) -> None:
        self._codes = self._compute_codes()
        self.files.set_data([p.name for p in self.images], list(self._codes), self.index)

    def _on_filter_changed(self) -> None:
        self.files.rebuild()

    def _sync_code(self, idx: int, reviewed: bool | None = None) -> None:
        """保存/复核之后：只更新那一张图的状态（元数据已变，先让缓存失效）。"""
        if not self.images or not (0 <= idx < len(self.images)):
            return
        lp = label_path_for(self.project, self.images[idx])
        mf = meta_path_for(self.project, self.images[idx])
        self._meta_cache.pop(mf, None)             # 磁盘上的 meta 刚变过
        if not lp.is_file():
            code = 0
        elif reviewed is True:
            code = 2
        elif reviewed is False:
            code = 1
        else:
            code = self._code_of(idx)              # 按磁盘上的 meta 重新判
        if idx < len(self._codes):
            self._codes[idx] = code
        self.files.update_code(idx, code)

    def _first_pending(self, from_index: int = 0) -> int:
        n = len(self.images)
        if not n:
            return 0
        for k in range(n):
            i = (from_index + k) % n
            if self._code_of(i) != 2:
                return i
        return 0

    # ---------- 导航与装载 ----------

    def switch_to(self, idx: int) -> None:
        if not self.images:
            return
        idx = int(np.clip(int(idx), 0, len(self.images) - 1))
        if self.doc is not None and idx == self.doc.index:
            return
        if self.doc is not None and self.doc.dirty:
            self._save_doc(self.doc)          # 离开时自动保存（保持复核状态）
        if self.doc is not None:
            self._put_doc(self.doc)           # 离开的文档进缓存（再回来不用重算）
        self.index = idx
        self._preload_gen += 1                # 作废更早的后台预载
        self._preload_queue.clear()           # 过期排队的直接丢
        self._preload = {k: v for k, v in self._preload.items() if k == idx}
        doc = self._get_doc(idx)
        self.doc = doc
        doc.prev_y = self._prev_labels(idx)
        self._preload_next()                   # 先把下一张排进后台（最新优先）
        self._space_warned = False
        self.view.set_doc(doc)
        self.files.set_current(idx)            # 只挪高亮，不重建文件列表
        self._sync_code(idx)                   # 打开时可能自动扩展了标注 → 刷新该项状态
        self._update_status()
        self._set_title(doc.name)

    # ---------- 文档缓存 + 后台预载（切图不卡） ----------

    _DOC_CACHE_MAX = 6

    def _get_doc(self, idx: int) -> ImageDoc:
        """取某张图的文档：当前文档 → 缓存 → 预载结果/队列 → 同步装载。"""
        if self.doc is not None and idx == self.doc.index:
            return self.doc
        cached = self._doc_cache.pop(idx, None)
        if cached is not None:
            self._doc_cache[idx] = cached          # 重新排到最近使用
            return cached
        pre = self._preload.get(idx)
        if pre is not None:
            self._preload.pop(idx, None)
            doc = self._wait_preload(pre)       # 等后台那一张算完（≤ 0.2 s 量级）
            if doc is not None:
                return doc
        if idx in self._preload_queue:
            # 还在队列里：跳过队列直接让后台算这张（最新优先），再等结果
            self._preload_queue.clear()
            self._preload_queue[idx] = self._preload_gen
            self._pump_preload()
            nxt = self._preload.get(idx)
            if nxt is not None:
                self._preload.pop(idx, None)
                doc = self._wait_preload(nxt)
                if doc is not None:
                    return doc
        return open_document(
            self.project, self.images[idx], idx, self.images,
            prev_labels=None,
            definition=self.def_combo.currentText(),
            annotator=self.project.settings.get("annotator", ""),
        )

    def _wait_preload(self, pre):
        """等预载线程出结果（一般是瞬时的）；失败则回退同步装载。"""
        thr, box, _gen = pre
        if thr is not None and thr.isRunning():
            thr.wait(30000)
        return box.get("doc")

    def _put_doc(self, doc: ImageDoc) -> None:
        self._doc_cache.pop(doc.index, None)
        self._doc_cache[doc.index] = doc
        while len(self._doc_cache) > self._DOC_CACHE_MAX:
            self._doc_cache.pop(next(iter(self._doc_cache)))

    def _prev_labels(self, idx: int):
        """上一张已保存的标注（宽度按图对上才用；宽度取自本图的标注/图像）。"""
        if idx <= 0:
            return None
        pp = label_path_for(self.project, self.images[idx - 1])
        if not pp.is_file():
            return None
        cur = self.doc
        try:
            y, _, _ = lio.load_v2(pp, width=cur.W if cur is not None else 1920,
                                  max_y=cur.H if cur is not None else None)
            return y
        except (ValueError, OSError):
            return None

    def _preload_next(self) -> None:
        """后台线程预载下一张（解码 + 质量检查），点下列表项时秒开。"""
        if self.project is None or not self.images:
            return
        nxt = (self.index + 1) % len(self.images)
        if nxt == self.index or nxt in self._doc_cache or nxt in self._preload:
            return
        self._preload_queue[nxt] = self._preload_gen
        self._pump_preload()

    def _pump_preload(self) -> None:
        """预载在一条常驻线程上串行跑；队列按"最新优先"，过期任务直接跳过。

        当前没有在跑的（`_preload_busy` 为 False）才起线程；
        在跑时由 `done()` 回调自己续上队列。
        """
        if self._preload_busy or not self._preload_queue:
            return
        idx = next(reversed(self._preload_queue))
        gen = self._preload_queue.pop(idx)
        if gen != self._preload_gen or idx in self._doc_cache:
            return
        if idx in self._preload:               # 已有结果（done() 刚存进去）就不要再算
            return
        self._preload_busy = True
        project = self.project
        img_path = self.images[idx]
        images = self.images
        defn = self.def_combo.currentText()
        annotator = project.settings.get("annotator", "")
        box: dict = {}

        def work():
            try:
                box["doc"] = open_document(project, img_path, idx, images, prev_labels=None,
                                           definition=defn, annotator=annotator)
            except Exception:                 # noqa: BLE001
                box["doc"] = None

        def done(_v):
            self._preload_busy = False
            if gen == self._preload_gen and box.get("doc") is not None:
                self._preload[idx] = (None, box, gen)
            self._threads[:] = [t for t in self._threads if t.isRunning()]
            self._pump_preload()

        thr = run_in_thread(work, on_done=done)
        self._threads.append(thr)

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
        lp = self._save_doc(self.doc, reviewed=True)
        self.doc.status = "saved"
        self.lbl_path.setText(tr("status_saved", path=str(lp)))
        if save_next:
            self._step(+1)
        else:
            self._update_status()
            self.view.update()

    def _save_doc(self, doc: ImageDoc, reviewed: bool | None = None) -> Path:
        """保存一张图并同步文件列表里那一项的状态（不重建列表）。"""
        lp = doc.save(reviewed=reviewed)
        self._sync_code(doc.index, reviewed=bool(doc.st.reviewed))
        self._doc_cache.pop(doc.index, None)   # 磁盘上的文件变了：缓存作废
        self._put_doc(doc)
        return lp

    def _save_current(self, keep_next: bool = True) -> None:
        if self._guard():
            return
        lp = self._save_doc(self.doc)
        self.lbl_path.setText(tr("status_saved", path=str(lp)))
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
        if self.doc is not None and self.doc.dirty:
            self._save_doc(self.doc)
        self.project = proj
        self.settings.setValue("last_project", str(
            (proj.base_dir / "project.stripelabel.json")))
        self.images = scan_images(proj)
        self._meta_cache.clear()
        self._codes = []
        if not self.images:
            QMessageBox.information(self, "", tr("msg_no_images"))
            return
        self.doc = None
        self._load_files_panel()
        self.switch_to(self._first_pending())

    def batch_auto_dialog(self):
        if self.project is None or self._guard():
            return
        dlg = QProgressDialog(tr("msg_auto_batch_title"), "Cancel", 0, len(self.images), self)
        dlg.setWindowModality(Qt.WindowModal)
        result: dict = {}

        def finished():
            dlg.reset()
            done, skipped = result.get("r", (0, 0))
            # 批处理写了很多文件：一次性重扫（缓存作废），不逐张重读
            self._refresh_files()
            self._update_status()
            self.view.update()
            QMessageBox.information(self, tr("msg_auto_batch_title"),
                                    tr("msg_auto_batch_done", done=done, skipped=skipped))

        def failed(msg):
            dlg.reset()
            QMessageBox.warning(self, tr("msg_auto_batch_title"), str(msg))

        # 进度从 worker 线程信号回来（不在 worker 里碰 QWidget / processEvents）
        self._threads.append(run_in_thread(
            lambda progress: _batch_auto_thread(self.project, progress, lambda: dlg.wasCanceled()),
            on_worker_signal=lambda d: dlg.setValue(int(d)),
            on_done=lambda v: (result.__setitem__("r", v), finished()),
            on_error=failed,
            with_progress=True,
        ))

    # ---------- 刷新 ----------

    def _refresh_files(self):
        """全量重扫（只在打开项目 / 批处理之后用）。平常走 _sync_code。"""
        self._codes = self._compute_codes()
        self.files.set_data([p.name for p in self.images], list(self._codes), self.index)
        self._n_done = sum(1 for c in self._codes if c == 2)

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
        self._shutdown_threads()
        super().closeEvent(e)

    def _shutdown_threads(self) -> None:
        """退出前停掉后台预载/批处理线程，避免 QThread 被析构时还在跑。"""
        self._preload_queue.clear()
        self._preload_gen += 1
        self._preload.clear()
        for th in list(self._threads):
            try:
                if th.isRunning():
                    th.quit()
                    th.wait(3000)
            except RuntimeError:          # 已析构的 QThread
                pass
        self._threads.clear()


def _batch_auto_thread(project: Project, progress, should_stop) -> tuple[int, int]:
    """worker 线程里跑批量自动初值；进度经 Qt 信号回主线程（不在这里碰界面）。"""
    from ..core import io as lio
    from ..core.doc import open_document as _open
    from ..core.project import label_path_for, meta_path_for, scan_images

    images = scan_images(project)
    done = skipped = 0
    for i, p in enumerate(images):
        if should_stop():
            break
        try:
            lp = label_path_for(project, p)
            meta = lio.load_meta(lp, meta_file=meta_path_for(project, p)) if lp.is_file() else None
            if meta is not None and meta.get("reviewed"):
                skipped += 1
            else:
                _open(project, p, i, images, prev_labels=None,
                      definition=project.settings.get("definition", "midline"),
                      annotator=project.settings.get("annotator", "")).save(reviewed=False)
                done += 1
        except (ValueError, OSError):
            pass                              # 个别坏图跳过，不拖垮整批
        progress((i + 1) * 1000 // max(1, len(images)))
    return done, skipped
