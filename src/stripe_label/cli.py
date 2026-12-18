"""命令行入口。

    stripe-label [--project 项目文件]                 打开界面（不给就打开上一次的项目）
    stripe-label auto   --project P [--overwrite-unreviewed]
                                                      批量自动初值：没有标注文件的图都算一遍
    stripe-label stats --project P [--by annotator|dir] [--json]
                                                      总数 / 已复核 / 已标未复核 / 无标注
    stripe-label merge --out DIR A B [C …] [--keep-first]
                                                      合并几个标注目录；多人已复核且内容不同时记冲突
    stripe-label audit --project P --out 审计.csv     逐图的审计表
    stripe-label --screenshot OUT.png --project P [--lang zh_CN|en] [--col C] [--zoom Z]
                                                      不开窗口，离屏渲染一张界面图

子命令的帮助和输出用英文；界面中英双语。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

from stripe_label import __version__


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="stripe-label",
        description="Semi-automatic laser-stripe centerline annotation tool "
                    "(auto init + fine manual correction)",
    )
    ap.add_argument("--version", action="version", version=f"stripe-label {__version__}")
    ap.add_argument("--project", default=None,
                    help="project file (*.stripelabel.json); omit to reopen the last project")
    ap.add_argument("--screenshot", metavar="PNG", default=None,
                    help="render the window offscreen to a PNG and exit (needs --project)")
    ap.add_argument("--lang", choices=["zh_CN", "en"], default=None, help="UI language for --screenshot")
    ap.add_argument("--index", type=int, default=None, help="image index for --screenshot")
    ap.add_argument("--col", type=int, default=None, help="column to center on for --screenshot")
    ap.add_argument("--zoom", type=float, default=None, help="zoom factor for --screenshot")

    sub = ap.add_subparsers(dest="command", metavar="COMMAND")
    p = sub.add_parser("auto", help="batch auto-init, no window")
    p.add_argument("--project", required=True)
    p.add_argument("--overwrite-unreviewed", action="store_true",
                   help="also recompute existing unreviewed labels that are pure automatic values")
    p = sub.add_parser("stats", help="counts of reviewed / labeled / unlabelled images")
    p.add_argument("--project", required=True)
    p.add_argument("--by", choices=["annotator", "dir"], default=None, help="group by annotator or by subfolder")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p = sub.add_parser("merge", help="merge several label folders into one")
    p.add_argument("--out", required=True, help="output label folder")
    p.add_argument("--keep-first", action="store_true",
                   help="on conflict keep the first source instead of the newest")
    p.add_argument("sources", nargs="+", help="label folders to merge")
    p = sub.add_parser("audit", help="per-image audit table as CSV")
    p.add_argument("--project", required=True)
    p.add_argument("--out", required=True, help="CSV file to write")
    return ap


def run_gui(project_path: str | None = None) -> int:
    """启动界面。装载/保存在工作线程里跑，把 Python 的线程切换间隔调短一点，
    界面线程在工作线程算东西时也能及时拿到时间片。"""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from .core.project import load_project
    from .ui.app import MainWindow

    sys.setswitchinterval(0.002)
    app = QApplication.instance() or QApplication(sys.argv)
    _set_app_icon(app)
    _install_excepthook()
    project = load_project(project_path) if project_path else None
    win = MainWindow(project=project, settings=QSettings("stripe-label", "stripe-label"))
    win.show()
    return app.exec()


def _set_app_icon(app) -> None:
    """窗口和任务栏图标（打包成 exe 时，exe 文件本身的图标由 PyInstaller 的 --icon 设）。"""
    from importlib.resources import files

    from PySide6.QtGui import QIcon

    icon = files("stripe_label") / "assets" / "icon.ico"
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))


def _install_excepthook() -> None:
    """打包成无控制台的 exe 后，没接住的异常会一声不响地没了：写日志文件，再弹个框告诉人。"""
    import traceback
    from pathlib import Path

    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QMessageBox

    from .i18n import tr

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)) / "stripe-label" / "error.log"
        try:
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as f:
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{text}")
        except OSError:
            pass
        QMessageBox.critical(None, "stripe-label", tr("msg_crashed", err=str(exc), log=str(log)))

    sys.excepthook = hook


def run_screenshot(args) -> int:
    """不开窗口，把界面离屏渲染成一张 PNG（写 README、做检查用）。设置放临时文件，不动用户自己的。"""
    import tempfile

    if not args.project:
        print("--screenshot needs --project", file=sys.stderr)
        return 2
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    from .core.project import load_project
    from .ui.app import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    _set_app_icon(app)
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    with tempfile.TemporaryDirectory() as td:
        settings = QSettings(os.path.join(td, "s.ini"), QSettings.IniFormat)
        if args.lang:
            settings.setValue("language", args.lang)
        win = MainWindow(project=load_project(args.project), settings=settings, start_index=args.index)
        win.resize(1500, 940)
        win.show()
        end = time.monotonic() + 60.0
        while time.monotonic() < end:
            app.processEvents()
            if not win.busy and not win._tasks and win.doc is not None:
                break
            time.sleep(0.01)
        if win.doc is None:
            print("no image was loaded", file=sys.stderr)
            return 1
        if args.col is not None:
            y = float(win.doc.st.y[args.col])
            win.view.jump_to(args.col, y if y == y else win.view.view.cy)
        if args.zoom:
            win.view.set_zoom(args.zoom)
        for _ in range(20):
            app.processEvents()
            time.sleep(0.01)
        ok = win.grab().save(args.screenshot)
        win.close()
    if not ok:
        print(f"could not write {args.screenshot}", file=sys.stderr)
        return 1
    print(f"saved {args.screenshot}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command:
        from . import commands
        from .i18n import set_language
        set_language("en")                    # 子命令的帮助和输出是英文，报错也是
        return {"auto": commands.cmd_auto, "stats": commands.cmd_stats,
                "merge": commands.cmd_merge, "audit": commands.cmd_audit}[args.command](args)
    if args.screenshot:
        return run_screenshot(args)
    return run_gui(args.project)


if __name__ == "__main__":
    sys.exit(main())
