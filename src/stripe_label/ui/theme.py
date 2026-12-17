# -*- coding: utf-8 -*-
"""暗色主题：颜色常量 + 全局样式表。"""

from __future__ import annotations

# 标注元素颜色（BGR 的项目里用 RGB 三元组，Qt 用 #rrggbb）
LINE = "#4ec9b0"          # 当前标注线（绿）
BAND = "#e0a050"          # "带宽重心"定义的参考线（橙）
RIDGE = "#c060c0"         # "Steger 脊"定义的参考线（品红）
AUTOBASE = "#1d6e5c"      # y_auto 基准
OLD = "#b05555"           # 参照旧标注（暗红，默认隐藏）
PREV = "#9a9a9a"          # 上一帧
PIN = "#ffd866"           # 控制点
SEL_FILL = "#3f7fbf"      # 选区边线
ALERT = "#d7ba7d"         # 告警（琥珀）
BAD = "#f48771"           # 无效（红）
ERROR = "#f48771"
BG = "#1e1e1e"
PANEL = "#252526"
BORDER = "#3c3c3c"
TEXT = "#d4d4d4"
TEXT_DIM = "#808080"
CURSOR = "#8a8a8a"

STYLESHEET = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-size: 10pt;
}}
QMenuBar, QMenuBar::item {{ background: {PANEL}; color: {TEXT}; }}
QMenu {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background: {SEL_FILL}; }}
QToolBar {{ background: {PANEL}; border: none; spacing: 6px; }}
QToolBar QLabel {{ color: {TEXT_DIM}; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; }}
QSplitter::handle {{ background: {BORDER}; }}
QLineEdit, QComboBox {{
    background: {BG}; color: {TEXT};
    border: 1px solid {BORDER}; border-radius: 3px; padding: 2px 6px;
}}
QComboBox QAbstractItemView {{ background: {PANEL}; color: {TEXT}; }}
QListWidget {{
    background: {BG}; color: {TEXT}; border: 1px solid {BORDER};
    outline: none; font-size: 9pt;
}}
QListWidget::item {{ padding: 1px 4px; }}
QListWidget::item:selected {{ background: {SEL_FILL}; color: #ffffff; }}
QDialog {{ background: {PANEL}; }}
QPushButton {{
    background: #2d2d2d; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 3px; padding: 4px 14px;
}}
QPushButton:hover {{ background: {SEL_FILL}; }}
QTextBrowser {{ background: {BG}; color: {TEXT}; border: none; }}
QProgressDialog {{ background: {PANEL}; color: {TEXT}; }}
"""
