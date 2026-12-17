"""命令行入口：``stripe-label [--project 项目文件]`` 打开标注界面。"""

from __future__ import annotations

import argparse
import sys

from stripe_label import __version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="stripe-label",
        description="半自动激光条纹中心线标注工具（自动初值 + 人工细微校正）",
    )
    ap.add_argument("--version", action="version", version=f"stripe-label {__version__}")
    ap.add_argument("--project", default=None,
                    help="项目文件（.stripelabel.json）；不给就打开上一次的项目")
    args = ap.parse_args(argv)
    return run_gui(args.project)


def run_gui(project_path: str | None = None) -> int:
    """启动界面。装载/保存在工作线程里跑，把 Python 的线程切换间隔调短一点，
    界面线程在工作线程算东西时也能及时拿到时间片。"""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from .core.project import load_project
    from .ui.app import MainWindow

    sys.setswitchinterval(0.002)
    app = QApplication.instance() or QApplication(sys.argv)
    project = load_project(project_path) if project_path else None
    win = MainWindow(project=project, settings=QSettings("stripe-label", "stripe-label"))
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
