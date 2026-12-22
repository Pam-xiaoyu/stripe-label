# -*- coding: utf-8 -*-
"""标注编辑动作（主窗口的 mixin）：快捷键对应的全部文档操作。

这里只做三件事——改文档、刷新面板、给一行提示。保存、切图、项目这些流程在 `app.py`。
"""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QTextEdit

from ..core.edit import set_point as core_set_point
from ..i18n import tr


class DocActions:
    """混入 `MainWindow`。用到主窗口的 ``doc`` / ``view`` / ``busy`` 和几个刷新方法。"""

    # ---- 守卫 ----

    def _typing(self) -> bool:
        w = QApplication.focusWidget()
        return isinstance(w, (QLineEdit, QComboBox, QTextEdit))

    def _guard(self) -> bool:
        """不该响应编辑快捷键的时候：焦点在输入框、没有文档、后台正在装载或保存。"""
        return self._typing() or self.doc is None or self.busy

    def _hint(self, key: str, **kw) -> None:
        self.view.set_hint(tr(key, **kw))

    def _after_edit(self) -> None:
        """文档变了：主视图、剖面、概览、状态栏一起刷新。"""
        self._update_panels()

    def _no_selection(self) -> bool:
        if self.doc.status == "no_selection":
            self._hint("hint_no_selection")
        return self.doc.status == "no_selection"

    # ---- 六个核心操作 ----

    def do_refit(self) -> None:
        """F：选中区域在当前位置附近重算。"""
        if self._guard():
            return
        n = self.doc.refit_span()
        if self._no_selection():
            return
        self._hint("hint_refit", n=n)
        self._after_edit()

    def do_retrack(self) -> None:
        """Shift+F：以当前列为中心值重新跟踪选中区域。"""
        if self._guard():
            return
        seed = self.doc.cur_col
        if not self.doc.retrack_span():
            self._hint("hint_no_seed" if self.doc.status == "no_seed" else "hint_no_selection")
            return
        self._hint("hint_retrack", seed=seed)
        self._after_edit()

    def do_interpolate(self) -> None:
        """I：选中区域里的控制点之间连成平滑曲线。"""
        if self._guard():
            return
        ok = self.doc.interpolate_sel()
        self._hint("hint_interpolated" if ok else "hint_need_points")
        if ok:
            self._after_edit()

    def do_cut(self) -> None:
        """B：选区碰到的每一段连线整段断开（条纹中间断开的地方），两端控制点保留。"""
        if self._guard():
            return
        self.doc.status = ""                              # 上一个操作的"未框选"不算这一次的
        n = self.doc.cut_sel()
        if self._no_selection():
            return
        self._hint("hint_cut" if n else "hint_no_link", n=n)
        if n:
            self._after_edit()

    def do_delete(self) -> None:
        """Delete：选中区域整体删除（标为无效）。"""
        if self._guard():
            return
        n = self.doc.delete_sel()
        if self._no_selection():
            return
        if n:
            self._hint("hint_deleted", n=n)
            self._after_edit()

    def do_undo(self) -> None:
        if self._guard():
            return
        if self.doc.st.undo():
            self.doc.dirty = True
            self.doc.refresh_quality()
            self.view.set_hint("")
            self._after_edit()

    def do_redo(self) -> None:
        if self._guard():
            return
        if self.doc.st.redo():
            self.doc.dirty = True
            self.doc.refresh_quality()
            self.view.set_hint("")
            self._after_edit()

    # ---- 其余编辑 ----

    def do_shift_sel(self, dy: float) -> None:
        """选中区域整体上下挪动。"""
        if self._guard():
            return
        self.doc.shift_sel(dy, taper=0)
        if not self._no_selection():
            self._after_edit()

    def do_clear_selection(self) -> None:
        """X：取消选区（之后中键拖动又是平移）。"""
        if self.doc is None or self.busy:
            return
        self.doc.selection = None
        self.view.set_hint("")
        self._update_panels()

    def do_invalid_toggle(self) -> None:
        """V：选中区域在"无效 / 恢复"之间切换。"""
        if self._guard():
            return
        n = self.doc.invalid_toggle_sel()
        if self._no_selection():
            return
        self._hint("hint_invalidated" if self.doc.status == "invalidated" else "hint_restored", n=n)
        self._after_edit()

    def do_smooth(self) -> None:
        if self._guard():
            return
        n = self.doc.smooth_sel()
        if n:
            self._hint("hint_smoothed", n=n)
            self._after_edit()

    def do_line_fill(self) -> None:
        if self._guard():
            return
        if self.doc.line_fill_sel():
            self._hint("hint_line_fill")
            self._after_edit()

    def do_copy_prev(self) -> None:
        """C：沿用上一张图的标注。"""
        if self._guard():
            return
        res = self.doc.copy_prev()
        if res is None:
            self._hint("hint_no_prev")
            return
        _dx, _changed, hl = res
        self._hint("hint_copied", n=int(hl.sum()))
        self._after_edit()

    def do_extend(self) -> None:
        """E：扩展到整条条纹。"""
        if self._guard():
            return
        self._hint("hint_extended" if self.doc.extend_span() else "hint_already_full")
        self._after_edit()

    def set_col_value(self, col: int, value: float) -> None:
        """剖面面板里拖动中线：设当前列的值（不锁定）。"""
        if self.doc is None or self.busy:
            return
        core_set_point(self.doc.st, int(col), float(value), pin=False)
        self.doc.dirty = True
        self.view.set_hint("")
        self._after_edit()

    def change_definition(self, defn: str) -> None:
        if self.doc is None or self.busy:
            return
        self.doc.st.defn = defn
        self.project.settings["definition"] = defn
        self.save_project_file()
        self.doc.dirty = True
        self.doc.refresh_quality()
        self._after_edit()

    # ---- 只看不改 ----

    def next_alert(self) -> None:
        """N：跳到下一个告警列。"""
        if self._guard():
            return
        am = self.doc.alerts_mask()
        if not am.any():
            return
        nxt = np.flatnonzero(am & (np.arange(self.doc.W) > self.doc.cur_col))
        x = int(nxt[0]) if nxt.size else int(np.flatnonzero(am)[0])
        self.doc.cur_col = x
        y = self.doc.st.y[x]
        self.view.jump_to(x, y if np.isfinite(y) else self.view.view.cy)
        self._hint("hint_alert_at", x=x)
        self._update_panels()

    def cycle_brightness(self) -> None:
        """G：原始 → 提亮暗部 → 压暗亮部。"""
        self.view.set_brightness(self.view.view.bright + 1)

    def toggle_old(self) -> None:
        """O：显示 / 隐藏参照旧标注。"""
        self.view.view.show_old = not self.view.view.show_old
        self.view.update()

    def toggle_alt(self) -> None:
        """K：显示 / 隐藏另外两种中心定义的参考线。"""
        self.view.view.show_alt = not self.view.view.show_alt
        self.view.update()

    def show_output_path(self) -> None:
        """H：状态栏显示当前图的标注文件路径。"""
        if self.doc is not None:
            self.lbl_path.setText(tr("status_output", path=self.doc.label_file))
