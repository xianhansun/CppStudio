#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Unicode 编辑器：Dev-C++ 5.11 默认配色/语法高亮 + 行号栏 + 断点/调试行 + Ctrl+滚轮缩放。

高亮属性分类按 devcpp.exe 中的 SynEdit 属性名复现：
Keyword / Preprocessor / Comment / String / Number / Symbol / Identifier / Space。
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRegularExpression, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QContextMenuEvent, QFont, QMouseEvent, QPainter,
                           QSyntaxHighlighter, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QTextEdit, QWidget

from encoding_service import _native
import scrollbars
from theme import DEVCPP_DEFAULT, scheme

# 成对符号自动补全表：开符号 -> 闭符号。
# “”/‘’（中文弯引号）与 ""/''（ASCII 引号）为「自配对」，<> 为模板/头文件尖括号。
PAIR_OPEN = {
    "(": ")", "[": "]", "{": "}",
    '"': '"', "'": "'",
    "<": ">",
    "\u201c": "\u201d", "\u2018": "\u2019",
}
PAIR_CLOSE = {v: k for k, v in PAIR_OPEN.items()}
# 允许作为「匹配括号高亮」的符号（自配对引号单独处理）
BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">",
                 "\u201c": "\u201d", "\u2018": "\u2019"}
INDENT_UNIT = "    "          # 4 空格，与 setTabStopDistance(4 * 空格宽) 一致
INDENT_LEVEL = 4

KEYWORDS = (
    "auto|break|case|char|class|const|constexpr|continue|default|delete|do|double|"
    "else|enum|explicit|extern|false|float|for|friend|goto|if|inline|int|long|"
    "namespace|new|nullptr|operator|private|protected|public|register|return|short|"
    "signed|sizeof|static|struct|switch|template|this|throw|true|try|typedef|typename|"
    "union|unsigned|using|virtual|void|volatile|while|bool|catch"
)


class CppHighlighter(QSyntaxHighlighter):
    """按 5.11 SynEdit C++ 属性分类着色；颜色由 theme.scheme() 提供。"""

    def __init__(self, document, scheme_name=DEVCPP_DEFAULT):
        super().__init__(document)
        self.s = scheme(scheme_name)
        self.rules = []
        self._build()

    def _fmt(self, color, bold=False, italic=False):
        f = QTextCharFormat()
        f.setForeground(QColor(color))
        f.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
        f.setFontItalic(italic)
        return f

    def _build(self):
        s = self.s
        # 规则按「低优先级 → 高优先级」排列：后设置的格式覆盖先设置的格式。
        # 新增分类均来自 SynEdit 属性名，缺省时回落到 5.11 默认分类，外观不变。
        g = lambda key, fallback: s.get(key, s.get(fallback, "#000000"))
        # 字符串/字符字面量区间：注释规则须跳过落在其中的 "//"（如 "http://x"），
        # 否则会把字符串里的两个斜杠误染成注释色。
        self.string_patterns = (QRegularExpression(r'"(?:[^"\\]|\\.)*"'),
                                QRegularExpression(r"'(?:[^'\\]|\\.)*'"))
        self.line_comment_pattern = QRegularExpression(r"//[^\n]*")
        # 预处理指令整行统一色（供 highlightBlock 提前整行套用）
        self.preprocessor_fmt = self._fmt(s["preprocessor"])
        # 顺序原则（后者覆盖前者）：符号 → 字符串/字符 → 注释。
        # 符号先设置，字符串后设置可覆盖其中的 : / 等符号色；注释跳过字面量区间后
        # 最后设置，使真正的 "//" 与注释正文统一为注释色（而非被符号规则染成灰色）。
        self.rules = [
            (QRegularExpression(r"\b[A-Za-z_]\w*\b"), self._fmt(g("identifier", "identifier"))),
            (QRegularExpression(r"\b(?:%s)\b" % KEYWORDS),
             self._fmt(s["keyword"], s["keyword_bold"])),
            (QRegularExpression(r"\b0[xX][0-9a-fA-F]+\b"), self._fmt(g("hexadecimal", "number"))),
            (QRegularExpression(r"\b0[0-7]+\b"), self._fmt(g("octal", "number"))),
            (QRegularExpression(r"\b\d+\.\d+(?:[eE][+-]?\d+)?[fFlL]?\b"),
             self._fmt(g("float", "number"))),
            (QRegularExpression(r"\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), self._fmt(s["number"])),
            (QRegularExpression(r"#[a-zA-Z_]+"), self.preprocessor_fmt),
            (QRegularExpression(r"[+\-*/%=<>!&|^~?:;,.(){}\[\]]"), self._fmt(s["symbol"])),
            (self.string_patterns[0], self._fmt(s["string"])),
            (self.string_patterns[1], self._fmt(g("character", "string"))),
            (self.line_comment_pattern, self._fmt(s["comment"], italic=s["comment_italic"])),
        ]
        self.block_comment_start = QRegularExpression(r"/\*")
        self.block_comment_end = QRegularExpression(r"\*/")
        self.comment_fmt = self._fmt(s["comment"], italic=s["comment_italic"])

    def set_scheme(self, name):
        self.s = scheme(name)
        self._build()
        self.rehighlight()

    def set_colors(self, colors: dict):
        """直接套用自定义样式字典（样式自定义修改区域的即时预览用）。"""
        self.s = colors
        self._build()
        self.rehighlight()

    def highlightBlock(self, text):
        # 预处理指令行（# 前可有空白）整行统一为预处理色：#include/#define 等
        # 后面的关键字、数字、符号、头文件/字符串不再被拆成多种颜色。
        # 处于块注释延续状态（state==1）的行除外，仍按注释处理。
        if self.previousBlockState() != 1 and text.lstrip().startswith("#"):
            self.setFormat(0, len(text), self.preprocessor_fmt)
            self.setCurrentBlockState(0)
            return
        # 先算出字符串/字符字面量的字节区间，供注释规则跳过
        literal_spans = []
        for pat in self.string_patterns:
            it = pat.globalMatch(text)
            while it.hasNext():
                m = it.next()
                literal_spans.append((m.capturedStart(), m.capturedEnd()))
        for pattern, f in self.rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                m = it.next()
                start = m.capturedStart()
                if pattern is self.line_comment_pattern and any(
                        a <= start < b for a, b in literal_spans):
                    continue                    # "http://x" 中的 // 保持字符串色
                self.setFormat(start, m.capturedLength(), f)
        self.setCurrentBlockState(0)
        if self.previousBlockState() == 1:
            # 上一行仍在块注释内：从本行第 0 列起找结束符（不是 start+2）
            start, search_from = 0, 0
        else:
            m = self.block_comment_start.match(text)
            start = m.capturedStart() if m.hasMatch() else -1
            search_from = start + 2 if start >= 0 else -1
        while start >= 0:
            m = self.block_comment_end.match(text, search_from)
            if not m.hasMatch():
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self.comment_fmt)
                return
            self.setFormat(start, m.capturedEnd() - start, self.comment_fmt)
            nxt = self.block_comment_start.match(text, m.capturedEnd())
            if nxt.hasMatch():
                start, search_from = nxt.capturedStart(), nxt.capturedStart() + 2
            else:
                start = -1


class LineNumberArea(QWidget):
    """行号栏：左键按住上下滑动整行选中（Keil5 习惯）；左键单击切换断点。

    关键点（针对 Windows 原生鼠标事件验证过）：
    1. 左键按下时 grabMouse()：不捕获的话，指针稍一偏离这条 30 多像素的窄栏，
       后续的移动/释放事件就会被送到编辑区或视口，上下拖动选行立刻中断；
    2. 移动不超过阈值且未跨行 → 视为单击，保留原有的断点切换；
    3. 拖出上下边界时自动滚动，长文件也能连续向上/向下选行；
    4. 右键不再参与选行，转交编辑器显示标准右键菜单；拖动期间菜单被抑制。
    """

    DRAG_THRESHOLD = 4          # 像素：小于此位移且未跨行视为单击断点

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self._drag_anchor = None
        self._drag_active = False
        self._press_line = None
        self._press_y = 0.0
        self._last_y = 0.0
        self._grabbed = False
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(60)
        self._scroll_timer.timeout.connect(self._auto_scroll_step)
        # 右键交回默认策略：不再需要为选行屏蔽菜单
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.setMouseTracking(True)

    def is_dragging(self):
        return self._drag_active

    def sizeHint(self):
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event):
        self.editor.line_number_paint(event)

    def contextMenuEvent(self, event):
        """右键在行号栏等价于在编辑区右键：转发给编辑器弹标准菜单。"""
        if self.is_dragging():
            event.accept()
            return
        p = self.mapTo(self.editor.viewport(), event.pos())
        forwarded = QContextMenuEvent(event.reason(), p, event.globalPos(),
                                      event.modifiers())
        self.editor.contextMenuEvent(forwarded)
        event.setAccepted(forwarded.isAccepted())

    def _line_at(self, y) -> int:
        """把行号栏纵坐标换算成 1 起的行号（与视口滚动同步、越界钳制）。"""
        ed = self.editor
        y = max(0, min(int(y), max(0, ed.viewport().height() - 1)))
        line = ed.cursorForPosition(QPoint(0, y)).blockNumber() + 1
        return max(1, min(line, ed.document().blockCount()))

    def _set_range(self, line):
        if not self._drag_active:
            return
        rng = (min(self._drag_anchor, line), max(self._drag_anchor, line))
        if rng == self.editor.gutter_drag_range:
            return
        self.editor.gutter_drag_range = rng
        # 锚点保留在起始行：向上拖动时选区方向也符合「起始行 → 结束行」
        self.editor.select_line_range(*rng, anchor=self._drag_anchor)
        self.update()

    def _begin_drag(self):
        self._drag_active = True
        line = self._drag_anchor
        self.editor.gutter_drag_range = (line, line)
        self.editor.select_line_range(line, line)
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._finish_drag()                 # 防御：上一次按下未正常收尾
            y = float(event.position().y())
            self._drag_anchor = self._line_at(y)
            self._press_line = self._drag_anchor
            self._press_y = self._last_y = y
            self._drag_active = False
            self.grabMouse()                    # 指针移出窄栏仍持续接收移动/释放
            self._grabbed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_anchor is not None:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._finish_drag()             # 松键事件丢失时也能收尾
                event.accept()
                return
            y = float(event.position().y())
            self._last_y = y
            if not self._drag_active:
                # 微小抖动不触发选行，保证左键单击仍可切换断点
                if (abs(y - self._press_y) < self.DRAG_THRESHOLD and
                        self._line_at(y) == self._press_line):
                    event.accept()
                    return
                self._begin_drag()
            h = self.editor.viewport().height()
            if y < 0 or y > h:
                if not self._scroll_timer.isActive():
                    self._scroll_timer.start()
            else:
                self._scroll_timer.stop()
            self._set_range(self._line_at(y))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_anchor is not None:
            # 无论 event.button() 是哪个键都收尾，避免鼠标捕获/高亮残留
            if self._drag_active:
                self._set_range(self._line_at(event.position().y()))
            else:
                self.editor.breakpoint_toggled.emit(self._press_line)
            self._finish_drag()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _finish_drag(self):
        was_active = self._drag_active
        self._scroll_timer.stop()
        self._drag_anchor = None
        self._drag_active = False
        self._press_line = None
        self.editor.gutter_drag_range = None
        if self._grabbed:
            self._grabbed = False
            self.releaseMouse()
        if was_active:
            self.editor.note_gutter_drag_finished()
        self.update()

    def _auto_scroll_step(self):
        if not self._drag_active:
            self._scroll_timer.stop()
            return
        ed = self.editor
        h = ed.viewport().height()
        y = self._last_y
        if y >= 0 and y <= h:
            self._scroll_timer.stop()
            return
        line_h = max(1, ed.fontMetrics().height())
        step = max(1, min(6, int(abs(y - (0 if y < 0 else h)) / line_h) + 1))
        bar = ed.verticalScrollBar()
        bar.setValue(bar.value() + (step if y > h else -step))
        self._set_range(self._line_at(y))

    def hideEvent(self, event):
        if self._drag_anchor is not None:
            self._finish_drag()
        super().hideEvent(event)


class CodeEditor(QPlainTextEdit):
    zoom_requested = Signal(int)
    breakpoint_toggled = Signal(int)

    def __init__(self, parent=None, scheme_name=DEVCPP_DEFAULT,
                 font_family="Consolas", font_size=11):
        super().__init__(parent)
        self.scheme_name = scheme_name
        self.breakpoints: set[int] = set()
        self.debug_line = 0
        self.gutter_drag_range: tuple[int, int] | None = None
        # 右键释放后原生 WM_CONTEXTMENU 稍晚才冒泡到编辑器，短暂屏蔽标准菜单
        self._gutter_menu_until = 0.0
        # ---- 编辑增强开关（默认全部启用，不改变既有外观与保存链路）----
        self.auto_pair = True          # 成对符号自动补全
        self.auto_indent = True        # 换行继承缩进
        self.indent_guides = True      # 缩进竖直辅助线
        self.bracket_match = True      # 匹配括号高亮
        self.comment_at_line_start = True   # Ctrl+/ 的 // 统一放行首
        self._auto_close = None        # 最近一次自动补全插入的 (位置, 闭符号)
        self._extra_key = None         # ExtraSelections 去重键，避免每次光标移动全量重绘
        self._click_count = 0
        self._last_click = 0.0
        self.font_family, self.base_size = font_family, font_size
        self.font_bold = self.font_italic = False
        self.setFont(QFont(font_family, font_size))
        self.apply_scheme(scheme_name)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.scrollbar_mode = "auto"   # 由 MainWindow 按 settings["scrollbar_mode"] 同步
        self.set_scrollbar_mode("auto")
        self.area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_area_width)
        self.updateRequest.connect(self.update_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.update_area_width()
        # 光标常亮不闪烁：Qt 中 0 表示禁用闪烁；配合 ExtraSelections 去重，
        # 消除编辑时反复重绘造成的视觉抖动与误操作（BUG 2）。
        app = QApplication.instance()
        if app is not None:
            app.setCursorFlashTime(0)
        self.highlight_current_line()

    # ---- 主题 / 字体 / 缩放 / 滚动条 ----
    def set_scrollbar_mode(self, mode: str):
        """应用滚动条显示规则：auto=超出才显示 / always=始终显示 / hidden=隐藏。"""
        if mode not in scrollbars.SCROLLBAR_MODES:
            mode = "auto"
        self.scrollbar_mode = mode
        scrollbars.apply_to_plain_text_edit(self, mode)

    def apply_scheme(self, name):
        from theme import editor_stylesheet
        self.scheme_name = name
        s = scheme(name)
        self.setStyleSheet(editor_stylesheet(name))
        if hasattr(self, "highlighter"):
            self.highlighter.set_scheme(name)
        else:
            self.highlighter = CppHighlighter(self.document(), name)
        self.area_color_bg, self.area_color_fg = QColor(s["gutter_bg"]), QColor(s["gutter_fg"])
        self.curr_line_color = QColor(s["current_line"])
        self.debug_line_color = QColor(s["debug_line"])
        self.bp_color = QColor(s["breakpoint"])
        # 缩进辅助线用行号栏前景色的低透明度；匹配括号高亮用选中色的柔和版本，
        # 两套主题都能看清，且不引入新的主题文件结构。
        self.guide_color = QColor(s["gutter_fg"]); self.guide_color.setAlpha(70)
        self.match_color = QColor(s.get("selection", "#C0D8F0")); self.match_color.setAlpha(150)
        self._extra_key = None
        self.update()
        self.highlight_current_line()

    def set_editor_font(self, family, size, bold=False, italic=False):
        self.font_family, self.base_size = family, size
        self.font_bold, self.font_italic = bool(bold), bool(italic)
        f = QFont(family, size)
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setBold(bold)
        f.setItalic(italic)
        self.setFont(f)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))
        self.update_area_width()
        self.highlight_current_line()

    def zoom(self, steps: int):
        """缩放字号并保留当前粗体/斜体设置。"""
        self.set_editor_font(self.font_family,
                             max(8, min(28, self.base_size + steps)),
                             self.font_bold, self.font_italic)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = event.angleDelta().y()
            if dy:
                self.zoom_requested.emit(1 if dy > 0 else -1)
                event.accept()
                return
        super().wheelEvent(event)

    # ---- 行号栏 / 断点 / 调试定位 ----
    def line_number_width(self):
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 18 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_area_width(self):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def update_area(self, rect, dy):
        if dy:
            self.area.scroll(0, dy)
        else:
            self.area.update(0, rect.y(), self.area.width(), rect.height())
        if rect.contains(self.viewport().rect().bottomRight()):
            self.update_area_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_width(), cr.height()))

    def note_gutter_drag_finished(self):
        self._gutter_menu_until = time.monotonic() + 0.4

    def contextMenuEvent(self, event):
        """右键选行期间/刚结束时吞掉编辑器的标准右键菜单，避免菜单抢走鼠标。"""
        if self.area.is_dragging() or time.monotonic() < self._gutter_menu_until:
            event.accept()
            return
        super().contextMenuEvent(event)

    def mousePressEvent(self, event):
        # 窗口边框内约 2px 属于 QPlainTextEdit 本身，右键落在这里也当作行号栏处理
        g = self.area.geometry()
        p = event.position()
        if (event.button() == Qt.MouseButton.LeftButton and
                g.left() - 4 <= p.x() < g.left() and g.top() <= p.y() <= g.bottom()):
            local = p - QPointF(g.left(), g.top())
            ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, local, local,
                             event.button(), event.buttons(), event.modifiers())
            self.area.mousePressEvent(ev)
            event.accept()
            return
        # 双击选词（Qt 默认 WordUnderCursor）/ 三击选整行（P1 补充习惯）
        if event.button() == Qt.MouseButton.LeftButton:
            now = time.monotonic()
            gap = (QApplication.instance().doubleClickInterval() / 1000.0
                   if QApplication.instance() else 0.4)
            if now - self._last_click <= gap:
                self._click_count += 1
            else:
                self._click_count = 1
            self._last_click = now
            if self._click_count >= 3:
                cur = self.cursorForPosition(p.toPoint())
                cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cur.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                 QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(cur)
                self._click_count = 0
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            cur = self.cursorForPosition(event.position().toPoint())
            cur.select(QTextCursor.SelectionType.WordUnderCursor)
            self.setTextCursor(cur)
            self._click_count = 2
            self._last_click = time.monotonic()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def line_number_paint(self, event):
        p = QPainter(self.area)
        p.fillRect(event.rect(), self.area_color_bg)
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        h = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                if (self.gutter_drag_range and
                        self.gutter_drag_range[0] <= num + 1 <= self.gutter_drag_range[1]):
                    p.fillRect(0, top, self.area.width(), h, QColor(70, 130, 210, 95))
                if num + 1 in self.breakpoints:
                    p.setBrush(self.bp_color)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(3, top + (h - 9) // 2, 9, 9)
                p.setPen(self.area_color_fg)
                p.drawText(0, top, self.area.width() - 6, h,
                           Qt.AlignmentFlag.AlignRight, str(num + 1))
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            num += 1
        p.end()

    def set_breakpoint(self, line: int, on: bool):
        if on:
            self.breakpoints.add(line)
        else:
            self.breakpoints.discard(line)
        self.area.update()

    def set_debug_line(self, line: int):
        self.debug_line = line
        self.highlight_current_line()
        if line:
            self.goto_line(line)
        self.area.update()

    def _selection(self, color):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(color)
        sel.format.setProperty(QTextCharFormat.Property.FullWidthSelection, True)
        return sel

    def _char_selection(self, pos):
        sel = QTextEdit.ExtraSelection()
        c = QTextCursor(self.document())
        c.setPosition(pos)
        c.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
        sel.cursor = c
        sel.format.setBackground(self.match_color)
        return sel

    def _search_index(self, needle, case, whole):
        # Qt remains authoritative for Unicode case folding and word boundaries.
        if _native is None or not needle or (not case and not needle.isascii()):
            return None
        doc = self.document()
        key = (doc.revision(), needle, case, whole)
        if getattr(self, "_search_key", None) != key:
            text = doc.toRawText()
            if not case and not text.isascii() and any(c in text for c in "Kſİı"):
                return None
            self._search_hits = _native.SearchIndex(text, needle, case, whole)
            self._search_key = key
        return self._search_hits

    def find_wrapped(self, needle, case=False, whole=False):
        doc = self.document()
        index = self._search_index(needle, case, whole)
        if index is not None:
            hit = index.next_hit(self.textCursor().selectionEnd())
            if hit is None:
                return False
            c = QTextCursor(doc)
            c.setPosition(hit[0])
            c.setPosition(hit[1], QTextCursor.MoveMode.KeepAnchor)
        else:
            flags = self._find_flags(case, whole)
            c = doc.find(needle, self.textCursor(), flags)
            if c.isNull():
                c = doc.find(needle, 0, flags)
            if c.isNull():
                return False
        self.setTextCursor(c)
        return True

    @staticmethod
    def _find_flags(case, whole):
        from PySide6.QtGui import QTextDocument
        flags = QTextDocument.FindFlag(0)
        if case:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if whole:
            flags |= QTextDocument.FindFlag.FindWholeWords
        return flags

    def replace_everywhere(self, needle, repl, case=False, whole=False):
        if not needle:
            return 0
        doc = self.document()
        c = QTextCursor(doc)
        text = doc.toRawText()
        if _native is not None and (case or (needle.isascii() and not any(
                ch in text for ch in "Kſİı"))):
            result, count = _native.replace_all(text, needle, repl, case, whole)
            if count and result != text:
                c.select(QTextCursor.SelectionType.Document)
                c.insertText(result)
            return count
        count = 0
        flags = self._find_flags(case, whole)
        c.beginEditBlock()
        try:
            while True:
                match = doc.find(needle, c, flags)
                if match.isNull():
                    break
                match.insertText(repl)
                c.setPosition(match.position())
                count += 1
        finally:
            c.endEditBlock()
        return count

    def _bracket_map(self):
        """扫描全文，返回 {括号位置: 匹配位置}；跳过字符串/字符/注释中的括号。

        文本未变化时复用缓存，避免光标移动时反复全量扫描。
        """
        doc = self.document()
        revision = doc.revision()
        if getattr(self, "_bm_revision", None) == revision:
            return self._bm_map
        text = doc.toPlainText()
        if _native is not None:
            self._bm_map = _native.Brackets(text)
            self._bm_revision = revision
            return self._bm_map
        opens = {o: c for o, c in BRACKET_PAIRS.items()}
        closes = {c: o for o, c in BRACKET_PAIRS.items()}
        stack, result, i, n = [], {}, 0, len(text)
        in_line = in_block = in_str = in_char = False
        quote_pairs = {'"': '"', "'": "'", "\u201c": "\u201d", "\u2018": "\u2019"}
        while i < n:
            ch = text[i]
            nxt = text[i + 1] if i + 1 < n else ""
            if in_line:
                if ch == "\n": in_line = False
                i += 1; continue
            if in_block:
                if ch == "*" and nxt == "/":
                    in_block = False; i += 2; continue
                i += 1; continue
            if in_str or in_char:
                if ch == "\\": i += 2; continue
                if (in_str and ch == '"') or (in_char and ch == "'"):
                    in_str = in_char = False
                i += 1; continue
            if ch == "/" and nxt == "/":
                in_line = True; i += 2; continue
            if ch == "/" and nxt == "*":
                in_block = True; i += 2; continue
            if ch == '"':
                in_str = True; i += 1; continue
            if ch == "'":
                in_char = True; i += 1; continue
            # 中文弯引号按「自配对」处理：向前找最近的配对引号
            if ch in ("\u201c", "\u2018"):
                j = text.find(quote_pairs[ch], i + 1)
                if j >= 0 and "\n" not in text[i + 1:j]:
                    result[i] = j; result[j] = i
                i += 1; continue
            if ch in opens:
                stack.append((ch, i))
            elif ch in closes:
                for k in range(len(stack) - 1, -1, -1):
                    if opens.get(stack[k][0]) == ch:
                        _, p = stack.pop(k)
                        result[p] = i; result[i] = p
                        break
            i += 1
        self._bm_revision, self._bm_map = revision, result
        return result

    def _bracket_selections(self):
        if not self.bracket_match:
            return []
        cur = self.textCursor()
        pos = cur.position()
        doc = self.document()
        if not any(0 <= i < doc.characterCount() - 1 and
                   doc.characterAt(i) in "()[]{}<>“”‘’" for i in (pos, pos - 1)):
            return []
        m = self._bracket_map()
        # 光标位于括号上（右侧）、紧邻括号（左侧），或单选一个括号
        for p in (pos, pos - 1):
            if p in m:
                return [self._char_selection(p), self._char_selection(m[p])]
        if cur.hasSelection() and cur.selectionEnd() - cur.selectionStart() == 1 \
                and cur.selectionStart() in m:
            p = cur.selectionStart()
            return [self._char_selection(p), self._char_selection(m[p])]
        return []

    def highlight_current_line(self):
        """当前行 + 调试行 + 匹配括号合并为一次 setExtraSelections，并按键去重。

        去重是 BUG 2 的关键：此前每次 cursorPositionChanged 都全量重设，编辑时
        逐字符触发整视口重绘，视觉上就是光标/高亮闪烁抖动。
        """
        cur = self.textCursor()
        pairs = self._bracket_selections()
        key = (cur.blockNumber(), self.debug_line,
               tuple(s.cursor.selectionStart() for s in pairs))
        if key == self._extra_key:
            return
        self._extra_key = key
        sels = []
        line = self._selection(self.curr_line_color)
        line.cursor = QTextCursor(cur); line.cursor.clearSelection()
        sels.append(line)
        if self.debug_line:
            d = self._selection(self.debug_line_color)
            d.cursor = QTextCursor(self.document().findBlockByNumber(self.debug_line - 1))
            sels.append(d)
        sels.extend(pairs)
        self.setExtraSelections(sels)

    def paintEvent(self, event):
        """在文本绘制之后叠加 VSCode 式缩进竖直辅助线。"""
        super().paintEvent(event)
        if not self.indent_guides:
            return
        p = QPainter(self.viewport())
        p.setPen(self.guide_color)
        step = max(1, self.fontMetrics().horizontalAdvance(" ") * INDENT_LEVEL)
        off = self.contentOffset()
        block = self.firstVisibleBlock()
        top = int(self.blockBoundingGeometry(block).translated(off).top())
        height = int(self.blockBoundingRect(block).height())
        bottom_limit = event.rect().bottom()
        while block.isValid() and top <= bottom_limit:
            if block.isValid() and block.isVisible():
                text = block.text()
                levels = len(self._leading_indent(text).expandtabs(INDENT_LEVEL)) // INDENT_LEVEL
                for lv in range(1, min(levels, 40) + 1):
                    x = int(off.x() + lv * step)
                    p.drawLine(x, top, x, top + height)
            block = block.next()
            top += height
            if block.isValid():
                height = int(self.blockBoundingRect(block).height())
        p.end()

    def goto_line(self, line: int, col: int = 1):
        """跳到 1 起的行列；越界行列钳制到有效范围，避免无效 block/光标跑到下一行。"""
        doc = self.document()
        try:
            line = int(line)
            col = int(col)
        except (TypeError, ValueError):
            line, col = 1, 1
        line = max(1, min(line, doc.blockCount()))
        block = doc.findBlockByNumber(line - 1)
        # length() 含段落分隔符：最大列 = length()，对应光标停在行尾（分隔符之前）
        max_col = max(1, block.length())
        col = max(1, min(col, max_col))
        cur = QTextCursor(block)
        cur.setPosition(block.position() + col - 1)
        self.setTextCursor(cur)
        self.centerCursor()
        self.setFocus()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        # QAction 的 Ctrl+/ 快捷键在窗口获得焦点时由 Qt 快捷表消费；此处兜底，
        # 保证编辑器内嵌/焦点异常时按键仍生效（两条路径互斥，不会重复切换）。
        if key == Qt.Key_Slash and ctrl:
            self.toggle_comment()
            event.accept()
            return
        # 撤销/重做统一走本类覆写，确保光标停在对应编辑位置（BUG 1）
        if ctrl and key in (Qt.Key_Z, Qt.Key_Y):
            if key == Qt.Key_Z and not shift:
                self.undo()
            else:
                self.redo()
            event.accept()
            return
        # Tab / Shift+Tab：选中多行时整体缩进/反缩进，未选中时缩进当前行
        if key in (Qt.Key_Tab, Qt.Key_Backtab) and not ctrl:
            if self._shift_indent(dedent=(key == Qt.Key_Backtab or shift)):
                event.accept()
                return
        # 退格落在自动补全的空成对符号中间时，两侧一起删
        if key == Qt.Key_Backspace and not ctrl and self._handle_backspace():
            event.accept()
            return
        # 回车：继承当前行缩进，{ ( [ 后自动增一级
        if key in (Qt.Key_Return, Qt.Key_Enter) and not ctrl and self.auto_indent:
            if self._handle_return():
                event.accept()
                return
        # 成对符号补全 / 智能跳过（ASCII 与中文弯引号、基础括号、<>）
        if self.auto_pair and not ctrl and not (mods & Qt.KeyboardModifier.AltModifier):
            t = event.text()
            if len(t) == 1 and (self._try_skip_close(t) or self._handle_pair_input(t)):
                event.accept()
                return
        super().keyPressEvent(event)

    # ---- 成对符号自动补全 ----
    @staticmethod
    def _leading_indent(text: str) -> str:
        i = 0
        while i < len(text) and text[i] in " \t":
            i += 1
        return text[:i]

    def _should_complete_angle(self, before: str, after: str) -> bool:
        """`<` 只在模板/头文件语境补 `>`，避免把比较运算 a < b / a<=b 误补全。"""
        if after.startswith(("<", "=")):
            return False
        if QRegularExpression(r"#\s*include\s+$").match(before).hasMatch():
            return True
        # 模板：紧邻光标前是一段至少 2 字符的标识符或嵌套模板 `>`/「::」
        m = QRegularExpression(r"([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*>?)$").match(before)
        return m.hasMatch() and len(m.captured(1).rstrip(">")) >= 2

    def _handle_pair_input(self, ch: str) -> bool:
        if ch not in PAIR_OPEN:
            return False
        close = PAIR_OPEN[ch]
        cur = self.textCursor()
        block = cur.block()
        line = block.text()
        col = cur.columnNumber()
        if ch == "<" and not self._should_complete_angle(line[:col], line[col:]):
            return False
        edit = QTextCursor(cur)
        edit.beginEditBlock()
        if cur.hasSelection():
            # 选中文本时直接包裹，保留选区内容，单次撤销即可回退
            inner = cur.selectionStart(), cur.selectionEnd()
            edit.setPosition(inner[1])
            edit.insertText(close)
            edit.setPosition(inner[0])
            edit.insertText(ch)
            edit.setPosition(inner[0] + 1)
            edit.setPosition(inner[1] + 1, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(edit)
        else:
            edit.insertText(ch + close)
            edit.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(edit)
            self._auto_close = (edit.position(), close)
        edit.endEditBlock()
        return True

    def _close_pending(self, pos: int, ch: str) -> bool:
        """光标右侧的 ch 是否是「尚待闭合」的自动补出符号（type-over 判定）。

        不依赖记住的绝对位置：中间输入内容后位置会漂移，所以按当前内容判定。
        """
        doc = self.document()
        if pos >= doc.characterCount()-1 or doc.characterAt(pos) != ch:
            return False
        if ch in ('"', "'"):
            c = QTextCursor(doc)
            c.setPosition(pos)
            c.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
            return c.selectedText().count(ch) % 2 == 1
        return pos in self._bracket_map()      # 括号/中文引号有配对开符号

    def _try_skip_close(self, ch: str) -> bool:
        """光标正好停在成对的闭符号前时，再输入它只右移一位，不重复插入。"""
        if ch not in PAIR_CLOSE or getattr(self, "_auto_close", None) is None:
            return False
        cur = self.textCursor()
        if cur.hasSelection() or not self._close_pending(cur.position(), ch):
            return False
        cur.movePosition(QTextCursor.MoveOperation.Right)
        self.setTextCursor(cur)
        self._auto_close = None
        return True

    def _handle_backspace(self) -> bool:
        """退格落在空的成对符号中间时，两侧一起删（单次撤销）。"""
        cur = self.textCursor()
        if cur.hasSelection() or getattr(self, "_auto_close", None) is None:
            return False
        pos = cur.position()
        doc = self.document()
        if pos < 1 or pos >= doc.characterCount()-1:
            return False
        left, right = doc.characterAt(pos - 1), doc.characterAt(pos)
        if left not in PAIR_OPEN or PAIR_OPEN[left] != right:
            return False
        edit = QTextCursor(cur)
        edit.beginEditBlock()
        edit.setPosition(pos - 1)
        edit.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
        edit.removeSelectedText()
        edit.endEditBlock()
        self._auto_close = None
        return True

    def _handle_return(self) -> bool:
        cur = self.textCursor()
        block = cur.block()
        line = block.text()
        prefix = QTextCursor(cur)
        prefix.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        col = len(prefix.selectedText())
        indent = self._leading_indent(line)
        before = line[:col].rstrip()
        # 只按括号层级增一级；不改动用户原有的空格/制表符习惯
        if before.endswith(("{", "(", "[")):
            indent += INDENT_UNIT
        after = line[col:]
        closing = after.lstrip().startswith(("}", ")", "]"))
        edit = QTextCursor(cur)
        edit.beginEditBlock()
        if closing and not cur.hasSelection():
            # 让闭合括号另起一行并回到原缩进，光标留在中间新行
            edit.insertText("\n" + indent + "\n" + self._leading_indent(line))
            edit.movePosition(QTextCursor.MoveOperation.Up)
            edit.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        else:
            edit.insertText("\n" + indent)
        edit.endEditBlock()
        self.setTextCursor(edit)
        self.ensureCursorVisible()
        return True

    def _shift_indent(self, dedent: bool) -> bool:
        cur = self.textCursor()
        doc = self.document()
        if cur.hasSelection():
            a = doc.findBlock(cur.selectionStart()).blockNumber()
            b = doc.findBlock(cur.selectionEnd()).blockNumber()
            if cur.selectionEnd() > cur.selectionStart() and \
                    doc.findBlock(cur.selectionEnd()).position() == cur.selectionEnd():
                b = max(a, b - 1)
            edit = QTextCursor(doc)
            edit.beginEditBlock()
            for n in range(b, a - 1, -1):
                blk = doc.findBlockByNumber(n)
                c = QTextCursor(blk)
                if dedent:
                    t = blk.text()
                    n_cut = 0
                    if t.startswith(INDENT_UNIT):
                        n_cut = len(INDENT_UNIT)
                    elif t.startswith("\t"):
                        n_cut = 1
                    elif t.startswith(" "):
                        n_cut = min(len(t) - len(t.lstrip(" ")), INDENT_LEVEL)
                    if n_cut:
                        c.setPosition(blk.position() + n_cut, QTextCursor.MoveMode.KeepAnchor)
                        c.removeSelectedText()
                else:
                    c.insertText(INDENT_UNIT)
            edit.endEditBlock()
            # 尽量保持选区覆盖同样的行
            self.setTextCursor(cur)
        else:
            blk = cur.block()
            c = QTextCursor(blk)
            edit = QTextCursor(doc)
            edit.beginEditBlock()
            if dedent:
                t = blk.text()
                n_cut = len(INDENT_UNIT) if t.startswith(INDENT_UNIT) else (
                    1 if t.startswith("\t") else min(len(t) - len(t.lstrip(" ")), INDENT_LEVEL))
                if n_cut:
                    c.setPosition(blk.position() + n_cut, QTextCursor.MoveMode.KeepAnchor)
                    c.removeSelectedText()
            else:
                c.setPosition(blk.position())
                c.insertText(INDENT_UNIT)
            edit.endEditBlock()
        return True

    # ---- 撤销/重做光标保护（BUG 1）----
    def _restore_edit_cursor(self, before: int):
        """撤销/重做后若光标被 Qt 带回文档首行，恢复到对应的编辑位置并保持可见。"""
        doc = self.document()
        cur = self.textCursor()
        if before > 0 and cur.position() == 0:
            target = min(before, max(0, doc.characterCount() - 1))
            c = QTextCursor(doc)
            c.setPosition(target)
            self.setTextCursor(c)
        self.ensureCursorVisible()
        self.highlight_current_line()

    def undo(self):
        before = self.textCursor().position()
        super().undo()
        self._auto_close = None
        self._restore_edit_cursor(before)

    def redo(self):
        before = self.textCursor().position()
        super().redo()
        self._auto_close = None
        self._restore_edit_cursor(before)

    # ---- 整行选区 / 行注释切换（Ctrl+/） ----
    def select_line_range(self, first: int, last: int, anchor: int | None = None):
        """按 1 起的行号整行选中（含两端），供行号栏右键滑动使用。

        anchor 为拖动起始行时保留选区方向：向上拖动时光标在首行、锚点在末行。
        """
        doc = self.document()
        a, b = sorted((max(1, first), max(1, last)))
        a = min(a, doc.blockCount())
        b = min(b, doc.blockCount())
        fb, lb = doc.findBlockByNumber(a - 1), doc.findBlockByNumber(b - 1)
        start = fb.position()
        # length() 含段落分隔，减 1 落在行尾，使 Ctrl+/ 不会多注释下一行
        end = lb.position() + max(0, lb.length() - 1)
        cur = QTextCursor(doc)
        if anchor is not None and anchor >= b:
            cur.setPosition(end)
            cur.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
        else:
            cur.setPosition(start)
            cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cur)
        self.setFocus()
        return (a, b)

    @staticmethod
    def _indent_len(text: str) -> int:
        return len(text) - len(text.lstrip(" \t"))

    def _comment_col(self, text: str) -> int:
        """注释符所在列：默认 0（统一放行首）；关闭开关时沿用旧的首个非空白字符前。"""
        return 0 if self.comment_at_line_start else self._indent_len(text)

    def _comment_span(self, text: str) -> tuple[int, int]:
        """返回 (注释符所在列, 长度)；识别行首与历史「缩进后注释」两种写法。

        添加时统一用 _comment_col（行首），取消时兼容旧文件缩进后的 `//`。
        """
        ind = self._indent_len(text)
        for col in dict.fromkeys((self._comment_col(text), ind)):
            body = text[col:]
            if body.startswith("// "):
                return col, 3
            if body.startswith("//"):
                return col, 2
        return self._comment_col(text), 0

    def _comment_prefix_len(self, text: str) -> int:
        return self._comment_span(text)[1]

    def toggle_comment(self) -> dict:
        """Ctrl+/：选区多行批量加/去 `// `，未选中处理当前行。

        默认把 `// ` 统一放在每行行首（第 0 列），按每行位移还原光标与选区；
        全部已注释则整体取消，否则整体添加；单次撤销即可回退。
        comment_at_line_start=False 时回到旧的「插在首个非空白字符前」行为。
        """
        doc = self.document()
        cur = self.textCursor()
        s, e = cur.selectionStart(), cur.selectionEnd()
        bs, be = doc.findBlock(s).blockNumber(), doc.findBlock(e).blockNumber()
        if e > s and doc.findBlock(e).position() == e:
            be = max(bs, be - 1)      # 选区恰好停在下一行行首，不算那一行
        blocks = [doc.findBlockByNumber(i) for i in range(bs, be + 1)]
        all_idx = set(range(bs, be + 1))
        base = {b.blockNumber() for b in blocks if b.text().strip()} or all_idx
        commented = {i for i in base
                     if self._comment_prefix_len(doc.findBlockByNumber(i).text()) > 0}
        # 全部已注释 -> 整段取消；否则只给尚未注释的行加（避免 `// //` 双重注释）
        remove = bool(commented) and commented == base
        targets = base if remove else (base - commented)

        anchor, pos = cur.anchor(), cur.position()
        ab = doc.findBlock(anchor)
        pb = doc.findBlock(pos)
        a_num, a_col = ab.blockNumber(), anchor - ab.position()
        p_num, p_col = pb.blockNumber(), pos - pb.position()

        deltas: dict[int, int] = {}
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for i in range(be, bs - 1, -1):      # 倒序编辑，前面的位置不受影响
            if i not in targets:
                continue
            b = doc.findBlockByNumber(i)
            text = b.text()
            span_col, span_len = self._comment_span(text)
            # 添加统一放行首；取消时按实际识别到的列删除（兼容缩进后注释）
            col0 = span_col if remove else self._comment_col(text)
            c = QTextCursor(b)
            c.setPosition(b.position() + col0)
            if remove:
                c.setPosition(b.position() + col0 + span_len, QTextCursor.MoveMode.KeepAnchor)
                c.removeSelectedText()
                deltas[i] = -span_len
            else:
                c.insertText("// ")
                deltas[i] = 3
        edit.endEditBlock()

        def restore(num: int, col: int) -> int:
            b = doc.findBlockByNumber(num)
            text = b.text()
            d = deltas.get(num, 0)
            col0 = self._comment_span(text)[0] if d < 0 else self._comment_col(text)
            if d and col >= col0:
                col = max(col0, col + d)
            return b.position() + min(max(0, col), len(text))

        c = QTextCursor(doc)
        c.setPosition(restore(a_num, a_col))
        c.setPosition(restore(p_num, p_col), QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(c)
        self.ensureCursorVisible()
        return {"remove": remove, "lines": list(range(bs + 1, be + 2)),
                "changed": [i + 1 for i in sorted(deltas)]}
