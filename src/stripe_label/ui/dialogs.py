# -*- coding: utf-8 -*-
"""对话框：标注指南、关于、新建项目 / 打开项目的流程。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTextBrowser, QVBoxLayout,
)

from ..core.project import Project, load_project, save_project, scan_images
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
        btn = QPushButton(tr("dlg_ok"))
        btn.clicked.connect(self.accept)
        lay.addWidget(btn, 0, Qt.AlignRight)


class AboutDialog(QDialog):
    def __init__(self, version: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dlg_about_title"))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("dlg_about_body").format(version=version)))
        btn = QPushButton(tr("dlg_ok"))
        btn.clicked.connect(self.accept)
        lay.addWidget(btn, 0, Qt.AlignRight)


def ask_open_project(parent) -> Path | None:
    """文件对话框选一个项目文件。"""
    path, _ = QFileDialog.getOpenFileName(
        parent, tr("dlg_open_project_title"), "", tr("dlg_project_filter"))
    return Path(path) if path else None


def create_project_flow(parent, settings: QSettings) -> Project | None:
    """打开图像文件夹 → 填标注目录 → 填标注人 → 生成项目文件并返回。

    项目文件默认是 ``<图像文件夹的上一级>/<图像文件夹名>.stripelabel.json``，标注目录默认是同级的
    ``<图像文件夹名>_labels``。项目文件已经存在时先问：打开它，还是另存一个新项目（多人分工、
    换标注目录时用）——不会悄悄覆盖。取消任意一步返回 None。
    """
    images_dir = QFileDialog.getExistingDirectory(parent, tr("dlg_open_folder_title"))
    if not images_dir:
        return None
    images_dir = Path(images_dir)
    probe = Project(images_dir=images_dir, labels_dir=images_dir.parent / "labels")
    if not scan_images(probe):
        QMessageBox.information(parent, tr("dlg_open_folder_title"), tr("msg_no_images"))
        return None
    pf = default_project_path(images_dir)
    if pf.exists():
        choice = ask_existing_project(parent, pf)
        if choice == "open":
            try:
                return load_project(pf)
            except (ValueError, OSError) as e:
                QMessageBox.warning(parent, tr("dlg_open_folder_title"), tr("msg_project_error", err=str(e)))
                return None
        if choice != "new":
            return None
    labels_dir = _ask_path(parent, tr("dlg_labels_title"), tr("dlg_labels_path_label"),
                           default_labels_dir(images_dir))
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
    if pf.exists():                           # 已有项目的"另存新项目"：问位置，不覆盖
        pf = ask_save_as(parent, images_dir.parent / f"{images_dir.name}_2{PROJECT_SUFFIX}")
        if pf is None:
            return None
        if pf.exists() and not confirm_overwrite(parent, pf):
            return None
    return _save_project_somewhere(parent, proj, pf)


def default_project_path(images_dir: Path) -> Path:
    """项目文件默认放在图像文件夹的上一级，名字跟着图像文件夹走：``<名字>.stripelabel.json``。"""
    return images_dir.parent / f"{images_dir.name}{PROJECT_SUFFIX}"


def default_labels_dir(images_dir: Path) -> Path:
    """标注目录默认与图像文件夹同级：``<名字>_labels``（不同数据集不会撞到同一个目录）。"""
    return images_dir.parent / f"{images_dir.name}_labels"


def ask_existing_project(parent, pf: Path) -> str | None:
    """图像文件夹已经有项目文件时问一句：``"open"`` 打开它、``"new"`` 另存新项目、None 取消。"""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Question)
    box.setWindowTitle(tr("dlg_open_folder_title"))
    box.setText(tr("msg_project_exists", path=str(pf)))
    open_b = box.addButton(tr("btn_open_existing"), QMessageBox.AcceptRole)
    new_b = box.addButton(tr("btn_new_project"), QMessageBox.ActionRole)
    box.addButton(QMessageBox.Cancel)
    box.exec()
    clicked = box.clickedButton()
    if clicked is open_b:
        return "open"
    return "new" if clicked is new_b else None


def ask_save_as(parent, default: Path) -> Path | None:
    """另存为：补上扩展名，取消返回 None。"""
    path, _ = QFileDialog.getSaveFileName(parent, tr("dlg_project_save_as"), str(default), tr("dlg_project_filter"))
    if not path:
        return None
    path = Path(path)
    return path if path.name.endswith(PROJECT_SUFFIX) else path.with_name(path.name + PROJECT_SUFFIX)


def confirm_overwrite(parent, pf: Path) -> bool:
    return QMessageBox.question(parent, tr("dlg_project_save_as"), tr("msg_project_overwrite", path=str(pf)),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


def _save_project_somewhere(parent, proj: Project, pf: Path) -> Project | None:
    """把项目写到 ``pf``；写不进去（目录只读等）就说明原因，并让用户另选一个位置。"""
    target = pf
    while True:
        try:
            save_project(proj, target)
        except OSError as e:
            QMessageBox.warning(parent, tr("dlg_open_folder_title"),
                                tr("msg_project_save_failed", path=str(target), err=str(e)))
            target = ask_save_as(parent, target)
            if target is None:
                return None
            if target.exists() and not confirm_overwrite(parent, target):
                return None
            continue
        return load_project(target)


def _ask_text(parent, title: str, label: str, default: str) -> tuple[str, bool]:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel(label))
    edit = QLineEdit(default)
    lay.addWidget(edit)
    row = QHBoxLayout()
    okb, cancel = QPushButton(tr("dlg_ok")), QPushButton(tr("dlg_cancel"))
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
    okb, cancel = QPushButton(tr("dlg_ok")), QPushButton(tr("dlg_cancel"))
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
