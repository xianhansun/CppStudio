#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""滚动条显示策略与统一 QSS 片段。

显示规则（设置项 ``scrollbar_mode``，界面入口：视图 → 滚动条 / 功能栏）：
- ``auto``   ：内容超出可视区时才显示（QAbstractScrollArea 默认行为）；
- ``always`` ：纵向与横向滚动条始终显示（内容不足时滑块置灰不可拖）；
- ``hidden`` ：纵向与横向滚动条隐藏，但仍可用鼠标滚轮 / 键盘翻页滚动。

适用范围：
- 代码编辑器 CodeEditor（每个文件标签各一份）；
- 底部输出 / 调试 / 程序输出三个只读 QPlainTextEdit；
- 表格 / 列表 / 对话框内的滚动条由全局界面 QSS 统一配色，但保持系统默认的
  “按需显示”，不受本开关影响（避免表格无内容时出现无意义空白条）。

颜色由调用方（theme.py）根据当前界面主题 / 编辑区配色传入，本模块不直接依赖
theme，避免循环导入。
"""
from __future__ import annotations

from PySide6.QtCore import Qt

SCROLLBAR_MODES = ("auto", "always", "hidden")
DEFAULT_SCROLLBAR_MODE = "always"
SCROLLBAR_MODE_LABELS = {
    "auto": "自动（内容超出时显示）",
    "always": "始终显示",
    "hidden": "隐藏（仍可用滚轮 / 键盘滚动）",
}


def policies(mode: str) -> tuple:
    """返回 (纵向, 横向) 的 Qt.ScrollBarPolicy。非法值按 auto 处理。"""
    if mode == "always":
        return (Qt.ScrollBarPolicy.ScrollBarAlwaysOn,
                Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    if mode == "hidden":
        return (Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return (Qt.ScrollBarPolicy.ScrollBarAsNeeded,
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)


def apply_to_plain_text_edit(edit, mode: str) -> None:
    """把显示规则应用到 QPlainTextEdit（编辑区与只读输出区共用）。"""
    v, h = policies(mode)
    edit.setVerticalScrollBarPolicy(v)
    edit.setHorizontalScrollBarPolicy(h)


def qss(*, track: str, handle: str, handle_hover: str, handle_pressed: str,
        handle_disabled: str, size: int = 12, radius: int = 4,
        min_length: int = 28) -> str:
    """生成纵向 + 横向 QScrollBar 样式（无箭头按钮、圆角滑块、主题适配）。"""
    return f"""
QScrollBar:vertical {{ background: {track}; width: {size}px; margin: 0px; border: none; }}
QScrollBar:horizontal {{ background: {track}; height: {size}px; margin: 0px; border: none; }}
QScrollBar::handle:vertical {{ background: {handle}; min-height: {min_length}px;
    border-radius: {radius}px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {handle}; min-width: {min_length}px;
    border-radius: {radius}px; margin: 2px; }}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {handle_hover}; }}
QScrollBar::handle:vertical:pressed, QScrollBar::handle:horizontal:pressed {{ background: {handle_pressed}; }}
QScrollBar::handle:vertical:disabled, QScrollBar::handle:horizontal:disabled {{ background: {handle_disabled}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; width: 0px;
    border: none; background: transparent; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ height: 0px; width: 0px;
    border: none; background: transparent; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
"""
