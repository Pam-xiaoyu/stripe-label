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
    sub.add_parser("auto", help="批量出自动初值（不覆盖已复核的标注）")
    sub.add_parser("stats", help="统计标注进度（总数/已复核/仅自动/无标注）")
    sub.add_parser("merge", help="合并多个标注文件夹，冲突清单落盘")
    sub.add_parser("audit", help="逐图审计：有效列占比、人工占比、告警数")
    args = ap.parse_args(argv)
    if args.cmd is None:
        print(__doc__)
        print("\n界面（stripe-label 直接启动）在后续版本提供；当前可用子命令见 --help。")
        return 0
    print(f"子命令 {args.cmd} 在后续版本实现（本轮只交付核心库与项目文件）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
