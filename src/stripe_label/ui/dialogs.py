# -*- coding: utf-8 -*-
"""对话框：标注指南、关于、打开文件夹/项目的流程。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from ..core.project import Project, save_project, scan_images
from ..i18n import tr

PROJECT_SUFFIX = "stripelabel.json"


class GuideDialog(QDialog):
    """标注指南（F1）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_help_title"))
        self.resize(760, 640)
        lay = QVBoxLayout(self)
        tb = QTextBrowser(self)
        tb.setOpenExternalLinks(False)
        tb.setHtml(tr("guide_body"))
        lay.addWidget(tb)
        btn = QPushButton("OK")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn, 0, Qt.AlignRight)


class AboutDialog(QDialog):
    def __init__(self, version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_about_title"))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("dlg_about_body").format(version=version)))
        btn = QPushButton("OK")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn, 0, Qt.AlignRight)


def ask_open_project(parent) -> Path | None:
    """文件对话框选一个项目文件。"""
    path, _ = QFileDialog.getOpenFileName(
        parent, tr("dlg_open_project_title"), "", tr("dlg_project_filter"))
    return Path(path) if path else None


def create_project_flow(parent, settings: QSettings) -> Project | None:
    """打开图像文件夹 → 选标注目录 → 问标注人 → 建项目文件并返回。

    取消任意一步返回 None。
    """
    images_dir = QFileDialog.getExistingDirectory(parent, tr("dlg_open_folder_title"))
    if not images_dir:
        return None
    images = Path(images_dir)
    if not scan_images(Project(images_dir=images, labels_dir=images.parent / "labels",
                               base_dir=images.parent)):
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(parent, tr("dlg_open_folder_title"), tr("msg_no_images"))
        return None
    labels_dir = Path(QFileDialog.getExistingDirectory(
        parent, tr("dlg_labels_title"), str(images.parent)))
    if not labels_dir:
        labels_dir = images.parent / "labels"
    annotator = settings.value("annotator", "", str)
    name, ok = _ask_text(parent, tr("dlg_annotator_title"), tr("dlg_annotator_label"), annotator)
    if not ok:
        return None
    annotator = name.strip()
    settings.setValue("annotator", annotator)
    proj = Project(images_dir=images, labels_dir=labels_dir,
                   settings={"definition": settings.value("definition", "midline", str),
                             "annotator": annotator})
    out = images.parent / f"project.{PROJECT_SUFFIX}"
    save_project(proj, out)
    return proj


def _ask_text(parent, title: str, label: str, default: str) -> tuple[str, bool]:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(label))
    edit = QLineEdit(default)
    lay.addWidget(edit)
    row = QHBoxLayout()
    okb = QPushButton("OK")
    cancel = QPushButton("Cancel")
    okb.clicked.connect(dlg.accept)
    cancel.clicked.connect(dlg.reject)
    row.addStretch(1)
    row.addWidget(cancel)
    row.addWidget(okb)
    lay.addLayout(row)
    dlg.exec()
    return edit.text(), bool(dlg.result() == QDialog.Accepted)
