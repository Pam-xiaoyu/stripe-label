"""命令行入口。当前版本：批量自动初值与统计（GUI 在后续轮次接入）。"""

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
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="打开标注界面（默认）")
    sub.add_parser("auto", help="批量出自动初值（不覆盖已复核的标注）")
    sub.add_parser("stats", help="统计标注进度（总数/已复核/仅自动/无标注）")
    sub.add_parser("merge", help="合并多个标注文件夹，冲突清单落盘")
    sub.add_parser("audit", help="逐图审计：有效列占比、人工占比、告警数")
    ap.add_argument("--project", default=None,
                    help="项目文件（.stripelabel.json）；gui 用")
    args = ap.parse_args(argv)
    if args.cmd in (None, "gui"):
        return _run_gui(args.project)
    print(f"子命令 {args.cmd} 在后续版本实现（当前已交付：界面 + 核心库 + 项目文件）。")
    return 0


def _run_gui(project_path: str | None) -> int:
    import sys as _sys

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from .core.project import load_project
    from .ui.app import MainWindow

    app = QApplication.instance() or QApplication(_sys.argv)
    settings = QSettings("stripe-label", "stripe-label")
    project = None
    if project_path:
        project = load_project(project_path)
    win = MainWindow(project=project, settings=settings)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
