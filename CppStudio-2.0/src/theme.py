#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""主题与配色管理：界面主题（暗/亮）与编辑器配色相互独立。

2026-12-19 二次核验 Dev-C++ 5.11 默认代码区配色的实测依据（均来自本机安装目录）：
- devcpp.exe 字符串含 VCL 颜色常量 clWindow / clWindowText / clNavy / clBlue /
  clGreen / clPurple / clTeal / clBtnFace / clWindowFrame，以及 fsBold / fsItalic；
- 字符串含 SynEdit 高亮属性名 CommentAttri / IdentifierAttri / NumberAttri /
  StringAttri / SymbolAttri / AsmAttri / DirecAttri / HexAttri / FloatAttri /
  InvalidAttri 及其 .Foreground / .Background / .Style 子项，Default Foreground /
  Default Background / %% Highlighter Attributes；
- 字符串含默认编辑器字体 Courier New，主题名 Classic / Classic Plus / Gnome；
- English.lng 23003=Fonts / 23004=Colors / 27013=Editor Font /
  27039=Background color / 76005=Tools >> Editor Options >> Fonts/Colors；
- 本机安装无编辑器选项 ini，故按 VCL 常量与 SynEdit 属性分类还原 5.11 默认值，
  不宣称与未提供源码的主题文件逐位相同。

VCL TColor 为 BGR：clNavy=0x800000→#000080，clBlue=0xFF0000→#0000FF，
clGreen=0x008000→#008000，clPurple=0x800080→#800080，clTeal=0x808000→#008080，
clWindow=0xFFFFFF→白底，clWindowText=0x000000→黑字，clBtnFace=系统按钮灰。
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

import applog
import scrollbars as _scrollbars

log = applog.get_logger("theme")
_dark_fallback_logged = False

UI_THEMES = ("暗色", "亮色")
# 编辑区：5.11 默认（白底，默认选中）+ 由基准样式文件生成的暗色样式文件。
# 原先的「暗色代码」方案已按用户要求替换掉；暗色方案来自 themes/CppStudio_Dark.syntax。
EDITOR_SCHEMES = ("Dev-C++ 5.11 默认", "深色主题")
DEVCPP_DEFAULT = EDITOR_SCHEMES[0]
DARK_SCHEME = EDITOR_SCHEMES[1]

# 5.11 默认语法高亮属性（SynEdit C++ highlighter 风格）
DEVCPP_5_11_COLORS = {
    "background": "#FFFFFF",   # clWindow
    "foreground": "#000000",   # clWindowText
    "gutter_bg": "#F0F0F0",    # clBtnFace
    "gutter_fg": "#808080",    # 行号灰
    "current_line": "#FFFFD8",
    "selection": "#C0D8F0",
    "keyword": "#000080",      # clNavy + fsBold
    "keyword_bold": True,
    "preprocessor": "#800080", # clPurple
    "comment": "#008000",      # clGreen + fsItalic
    "comment_italic": True,
    "string": "#0000FF",       # clBlue
    "number": "#008080",       # clTeal
    "symbol": "#000000",
    "identifier": "#000000",
    "debug_line": "#FFE0A0",
    "breakpoint": "#C00000",
}
CLASSIC = DEVCPP_5_11_COLORS


def scheme(name: str = "") -> dict:
    """默认返回 5.11 默认配色；「深色主题」从 .syntax 暗色样式文件读取。"""
    global _dark_fallback_logged
    if name == DARK_SCHEME:
        try:
            from syntax_theme import load_scheme
            return load_scheme()
        except (OSError, ValueError, ImportError, KeyError, TypeError, IndexError) as ex:
            if not _dark_fallback_logged:
                log.warning("读取暗色样式失败，使用内置兜底配色: %s: %s",
                            type(ex).__name__, ex)
                _dark_fallback_logged = True
            return FALLBACK_DARK
    return DEVCPP_5_11_COLORS


def normalize_scheme(name: str) -> str:
    """旧配置里的「暗色代码」/「Dev-C++ 5.11 经典」归一到 5.11 默认。"""
    return name if name in EDITOR_SCHEMES else DEVCPP_DEFAULT


# 样式文件缺失时的兜底（与 themes/CppStudio_Dark.syntax 首版取值一致）
FALLBACK_DARK = dict(DEVCPP_5_11_COLORS,
                     background="#171717", foreground="#FFFFFF",
                     gutter_bg="#001111", gutter_fg="#80FFFF",
                     current_line="#212121", selection="#4E5F1C",
                     keyword="#FF8A44", keyword_bold=False,
                     preprocessor="#FF75FC", comment="#6DAB78", comment_italic=False,
                     string="#FF5300", number="#4AFBAF", symbol="#EAEAEA",
                     identifier="#44A6FF", debug_line="#008E99", breakpoint="#41AD00",
                     error_line="#C22026")


def ui_palette(name: str) -> QPalette:
    p = QPalette()
    if name == "亮色":
        p.setColor(QPalette.ColorRole.Window, QColor("#F0F0F0"))
        p.setColor(QPalette.ColorRole.WindowText, QColor("#202020"))
        p.setColor(QPalette.ColorRole.Base, QColor("#FFFFFF"))
        p.setColor(QPalette.ColorRole.AlternateBase, QColor("#F5F5F5"))
        p.setColor(QPalette.ColorRole.Text, QColor("#202020"))
        p.setColor(QPalette.ColorRole.Button, QColor("#F0F0F0"))
        p.setColor(QPalette.ColorRole.ButtonText, QColor("#202020"))
        p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#FFFFE1"))
        p.setColor(QPalette.ColorRole.ToolTipText, QColor("#202020"))
        p.setColor(QPalette.ColorRole.Highlight, QColor("#0078D7"))
        p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    else:
        p.setColor(QPalette.ColorRole.Window, QColor("#2B2B2B"))
        p.setColor(QPalette.ColorRole.WindowText, QColor("#E6E6E6"))
        p.setColor(QPalette.ColorRole.Base, QColor("#1E1E1E"))
        p.setColor(QPalette.ColorRole.AlternateBase, QColor("#333333"))
        p.setColor(QPalette.ColorRole.Text, QColor("#E6E6E6"))
        p.setColor(QPalette.ColorRole.Button, QColor("#3A3A3A"))
        p.setColor(QPalette.ColorRole.ButtonText, QColor("#E6E6E6"))
        p.setColor(QPalette.ColorRole.ToolTipBase, QColor("#454545"))
        p.setColor(QPalette.ColorRole.ToolTipText, QColor("#E6E6E6"))
        p.setColor(QPalette.ColorRole.Highlight, QColor("#3A6EA5"))
        p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ColorRole.Link, QColor("#7FB3E0"))
    return p


def ui_stylesheet(name: str, ui_scale: int = 0) -> str:
    """只作用于「界面外壳」，不触及 QPlainTextEdit 编辑区（编辑区由 editor_stylesheet 控制）。"""
    dark = name == "暗色"
    bg = "#2B2B2B" if dark else "#F0F0F0"
    panel = "#333333" if dark else "#FFFFFF"
    fg = "#E6E6E6" if dark else "#202020"
    border = "#555555" if dark else "#C0C0C0"
    sel = "#3A6EA5" if dark else "#0078D7"
    sz = max(8, 9 + ui_scale // 2)
    sb_qss = _scrollbars.qss(
        track="#262626" if dark else "#E8E8E8",
        handle="#555555" if dark else "#B0B0B0",
        handle_hover="#6E6E6E" if dark else "#929292",
        handle_pressed="#858585" if dark else "#787878",
        handle_disabled="#353535" if dark else "#D4D4D4")
    return f"""
QMainWindow {{ background: {bg}; }}
QMenuBar {{ background: {panel}; color: {fg}; font-size: {sz}pt; }}
QMenuBar::item:selected {{ background: {sel}; color: #FFFFFF; }}
QMenu {{ background: {panel}; color: {fg}; border: 1px solid {border}; font-size: {sz}pt; }}
QMenu::item:selected {{ background: {sel}; color: #FFFFFF; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 3px 6px; }}
QToolBar {{ background: {panel}; border: 0px; border-bottom: 1px solid {border};
    spacing: 1px; padding: 1px; }}
QToolBar::separator {{ background: {border}; width: 1px; margin: 2px 3px; }}
QToolBar QToolButton {{ color: {fg}; background: transparent;
    border: 1px solid transparent; border-radius: 2px;
    padding: 2px; margin: 0px; min-width: 20px; min-height: 20px; }}
QToolBar QToolButton:hover {{ background: {sel}; color: #FFFFFF;
    border: 1px solid {border}; }}
QToolBar QToolButton:pressed {{ background: {bg}; }}
QToolBar QToolButton::menu-indicator {{ image: none; width: 0px; }}
QDockWidget {{ color: {fg}; font-size: {sz}pt; }}
QDockWidget::title {{ background: {panel}; padding: 4px; border-bottom: 1px solid {border}; }}
QTabWidget::pane {{ border: 1px solid {border}; background: {bg}; }}
/* 标签文字色由代码逐标签设置（setTabTextColor，见 main_window._apply_tab_colors）；
   此处不能写 color，否则 QSS 会覆盖按扩展名区分的标签颜色。 */
QTabBar::tab {{ background: {panel}; padding: 4px 10px; border: 1px solid {border}; }}
QTabBar::tab:selected {{ background: {sel}; }}
QStatusBar {{ background: {panel}; color: {fg}; font-size: {sz}pt; }}
QTableWidget, QTreeView, QListView {{ background: {panel}; color: {fg};
    alternate-background-color: {"#313131" if dark else "#F7F7F7"};
    gridline-color: {border}; font-size: {sz}pt; }}
QHeaderView::section {{ background: {panel}; color: {fg}; border: 1px solid {border}; padding: 3px; }}
QDialog, QMessageBox {{ background: {bg}; color: {fg}; font-size: {sz}pt; }}
QLabel, QCheckBox, QRadioButton, QGroupBox {{ color: {fg}; font-size: {sz}pt; }}
QPushButton, QComboBox, QLineEdit, QSpinBox {{ background: {panel}; color: {fg};
    border: 1px solid {border}; padding: 3px 6px; font-size: {sz}pt; }}
QPushButton:hover {{ background: {sel}; color: #FFFFFF; }}
QToolTip {{ background: {"#454545" if dark else "#FFFFE1"}; color: {"#E6E6E6" if dark else "#202020"}; }}
{sb_qss}"""


def _mix_hex(color_a: str, color_b: str, ratio: float) -> str:
    """按比例混合两色（0=color_a，1=color_b），用于派生滚动条滑块/轨道色。"""
    a, b = QColor(color_a), QColor(color_b)
    return QColor(
        int(round(a.red() + (b.red() - a.red()) * ratio)),
        int(round(a.green() + (b.green() - a.green()) * ratio)),
        int(round(a.blue() + (b.blue() - a.blue()) * ratio)),
    ).name()


def editor_stylesheet(name: str = "") -> str:
    """编辑区底色/前景/选区 + 随该配色自适应的滚动条样式。"""
    s = scheme(name)
    bg, fg = s["background"], s["foreground"]
    sb = _scrollbars.qss(
        track=_mix_hex(bg, fg, 0.08),
        handle=_mix_hex(bg, fg, 0.32),
        handle_hover=_mix_hex(bg, fg, 0.46),
        handle_pressed=_mix_hex(bg, fg, 0.58),
        handle_disabled=_mix_hex(bg, fg, 0.16))
    return ("QPlainTextEdit { background-color: %s; color: %s; "
            "selection-background-color: %s; }" %
            (bg, fg, s["selection"]) + sb)


def output_stylesheet(ui_theme: str) -> str:
    """输出面板随界面主题走（含滚动条），不属于代码编辑区。"""
    dark = ui_theme == "暗色"
    sb = _scrollbars.qss(
        track="#1A1A1A" if dark else "#EFEFEF",
        handle="#4A4A4A" if dark else "#BDBDBD",
        handle_hover="#666666" if dark else "#A6A6A6",
        handle_pressed="#7A7A7A" if dark else "#8E8E8E",
        handle_disabled="#2E2E2E" if dark else "#DADADA")
    return ("QPlainTextEdit { background-color: %s; color: %s; }" %
            ("#1E1E1E" if dark else "#FFFFFF", "#D4D4D4" if dark else "#202020") + sb)
