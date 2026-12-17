# -*- coding: utf-8 -*-
"""对话框：标注指南、关于、新建项目 / 打开项目的流程。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from ..core.project import Project, save_project, scan_images
from ..i18n import tr

PROJECT_SUFFIX = ".stripelabel.json"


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
    """打开图像文件夹 → 填标注目录 → 填标注人 → 生成项目文件并返回。

    取消任意一步返回 None。项目文件写在图像文件夹的上一级：``project.stripelabel.json``。
    """
    images_dir = QFileDialog.getExistingDirectory(parent, tr("dlg_open_folder_title"))
    if not images_dir:
        return None
    images_dir = Path(images_dir)
    probe = Project(images_dir=images_dir, labels_dir=images_dir.parent / "labels")
    if not scan_images(probe):
        QMessageBox.information(parent, tr("dlg_open_folder_title"), tr("msg_no_images"))
        return None
    default_labels = images_dir.parent / "labels"
    labels_dir = _ask_path(parent, tr("dlg_labels_title"), tr("dlg_labels_path_label"), default_labels)
    if labels_dir is None:
        return None
    annotator, ok = _ask_text(parent, tr("dlg_annotator_title"), tr("dlg_annotator_label"),
                              settings.value("annotator", "", str))
    if not ok:
        return None
    annotator = annotator.strip()
    settings.setValue("annotator", annotator)
    proj = Project(images_dir=images_dir, labels_dir=labels_dir, base_dir=images_dir.parent,
                   settings={"definition": settings.value("definition", "midline", str),
                             "annotator": annotator})
    save_project(proj, images_dir.parent / f"project{PROJECT_SUFFIX}")
    return proj


def _ask_text(parent, title: str, label: str, default: str) -> tuple[str, bool]:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(label))
    edit = QLineEdit(default)
    lay.addWidget(edit)
    row = QHBoxLayout()
    okb, cancel = QPushButton("OK"), QPushButton("Cancel")
    okb.clicked.connect(dlg.accept)
    cancel.clicked.connect(dlg.reject)
    row.addStretch(1)
    row.addWidget(cancel)
    row.addWidget(okb)
    lay.addLayout(row)
    edit.returnPressed.connect(dlg.accept)
    dlg.exec()
    return edit.text(), bool(dlg.result() == QDialog.Accepted)


def _ask_path(parent, title: str, label: str, default: Path) -> Path | None:
    """让用户填一个文件夹路径（可以还不存在），带"浏览"按钮。"""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(label))
    row = QHBoxLayout()
    edit = QLineEdit(str(default))
    browse = QPushButton(tr("dlg_browse"))
    row.addWidget(edit, 1)
    row.addWidget(browse)
    lay.addLayout(row)

    def do_browse():
        d = QFileDialog.getExistingDirectory(dlg, title, edit.text())
        if d:
            edit.setText(d)

    browse.clicked.connect(do_browse)
    buttons = QHBoxLayout()
    okb, cancel = QPushButton("OK"), QPushButton("Cancel")
    okb.clicked.connect(dlg.accept)
    cancel.clicked.connect(dlg.reject)
    buttons.addStretch(1)
    buttons.addWidget(cancel)
    buttons.addWidget(okb)
    lay.addLayout(buttons)
    edit.returnPressed.connect(dlg.accept)
    dlg.exec()
    if dlg.result() != QDialog.Accepted or not edit.text().strip():
        return None
    return Path(edit.text().strip())
