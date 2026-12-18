# -*- coding: utf-8 -*-
"""自动初值参数对话框：改项目文件里的 ``settings.auto_init``，带默认值、量到的数和三组配方。"""

from __future__ import annotations

import math
from dataclasses import asdict

from PySide6.QtWidgets import (
    QDialog, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout,
)

from ..core.params import AutoInitParams
from ..i18n import tr
from . import theme

#: (字段名, 是不是整数) —— 顺序就是对话框里的顺序
_FIELDS = (
    ("min_contrast", False), ("prominence", False), ("max_fwhm", False), ("wide_fwhm", False),
    ("thin_fwhm", False), ("fit_radius", True), ("refit_radius", True),
)


class AutoInitParamsDialog(QDialog):
    """``measured`` 是 (对比度, 半高宽) 或 None；有了它配方按钮才能用。"""

    def __init__(self, params: AutoInitParams, measured: tuple[float, float] | None = None, parent=None):
        super().__init__(parent)
        self._measured = measured
        self.setWindowTitle(tr("dlg_aip_title"))
        lay = QVBoxLayout(self)

        intro = QLabel(tr("dlg_aip_intro"))
        intro.setWordWrap(True)
        lay.addWidget(intro)
        if measured is not None:
            measure = QLabel(tr("dlg_aip_measured", contrast=measured[0], fwhm=measured[1]))
        else:
            measure = QLabel(tr("dlg_aip_no_measure"))
        measure.setWordWrap(True)
        lay.addWidget(measure)

        grid = QGridLayout()
        self._edits: dict[str, QDoubleSpinBox] = {}
        for row, (name, is_int) in enumerate(_FIELDS):
            lab = QLabel(tr(f"aip_{name}"))
            lab.setToolTip(tr(f"aip_{name}_tip"))
            box: QDoubleSpinBox = QSpinBox() if is_int else QDoubleSpinBox()
            box.setMaximum(9999)
            if not is_int:
                box.setDecimals(1)
                box.setSingleStep(1.0)
            box.setValue(getattr(params, name))
            box.setToolTip(tr(f"aip_{name}_tip"))
            grid.addWidget(lab, row, 0)
            grid.addWidget(box, row, 1)
            self._edits[name] = box
        lay.addLayout(grid)

        has = measured is not None
        row = QHBoxLayout()
        self.btn_defaults = QPushButton(tr("btn_aip_defaults"))
        self.btn_defaults.clicked.connect(self._reset)
        row.addWidget(self.btn_defaults)
        self.btn_dim = QPushButton(tr("btn_aip_recipe_dim"))
        self.btn_dim.clicked.connect(self._dim)
        self.btn_dim.setEnabled(has)
        row.addWidget(self.btn_dim)
        self.btn_thick = QPushButton(tr("btn_aip_recipe_thick"))
        self.btn_thick.clicked.connect(self._thick)
        self.btn_thick.setEnabled(has)
        row.addWidget(self.btn_thick)
        self.btn_thin = QPushButton(tr("btn_aip_recipe_thin"))
        self.btn_thin.clicked.connect(self._thin)
        row.addWidget(self.btn_thin)
        row.addStretch(1)
        lay.addLayout(row)

        self._err = QLabel("")
        self._err.setStyleSheet(f"color: {theme.ERROR};")
        self._err.setWordWrap(True)
        lay.addWidget(self._err)

        buttons = QHBoxLayout()
        cancel, ok = QPushButton(tr("dlg_cancel")), QPushButton(tr("dlg_ok"))
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        lay.addLayout(buttons)

    # ---- 配方 ----

    def _set(self, **kw) -> None:
        for name, value in kw.items():
            self._edits[name].setValue(value)

    def _reset(self) -> None:
        self._set(**asdict(AutoInitParams()))

    def _dim(self) -> None:
        c = self._measured[0]
        self._set(min_contrast=max(1.0, 0.6 * c), prominence=max(1.0, 0.25 * c))

    def _thick(self) -> None:
        f = max(self._measured[1], 1.0)
        self._set(max_fwhm=2.5 * f, wide_fwhm=1.5 * f,
                  fit_radius=max(4, math.ceil(1.5 * f)), refit_radius=max(2, math.ceil(f)))

    def _thin(self) -> None:
        self._edits["thin_fwhm"].setValue(0.0)

    # ---- 结果 ----

    def params(self) -> AutoInitParams:
        """当前输入的参数；不合法时抛 ``ValueError``（和读项目文件时同一套检查）。"""
        kw = {name: (int(box.value()) if is_int else float(box.value()))
              for name, is_int in _FIELDS for box in (self._edits[name],)}
        return AutoInitParams.from_settings({"auto_init": kw})

    def accept(self) -> None:  # noqa: N802
        try:
            self.params()
        except ValueError as e:
            self._err.setText(tr("dlg_aip_invalid", err=str(e)))
            return
        self._err.setText("")
        super().accept()
