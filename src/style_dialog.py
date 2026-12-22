#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""样式自定义修改区域 + 导出栏：复现 Dev-C++ 5.11「编辑器属性 → 语法」的交互。

左侧：属性列表 / 前景 / 背景 / 黑体·斜体·下划线 / 使用语法加亮 / 预设 / 扩展名
中部：关键样式参数自定义区 + 即时预览（含断点、错误行、活动断点、选中文本状态）
底部：导出栏（格式、文件名、导出当前配置 / 另存为 / 恢复默认 / 应用为编辑区配色）
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QTextCharFormat
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
                               QFileDialog, QFontComboBox, QFormLayout, QGridLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QTextEdit, QVBoxLayout)

import syntax_theme as st
import theme
from editor import CppHighlighter

SAMPLE = """#include <iostream>
#include <conio.h>

int main(int argc, char *argv[])
{
    int numbers[20];
    float average, total = 0;
    for (int i = 0; i < 20; ++i)
    { // active breakpoint
        numbers[i] = i;
        Total += i; // error line
    }
    average = total / 20;
    cout << "total: " << average;
    getch();
}
"""

# 关键样式参数（中文标签, 变量名, 颜色索引）
KEY_LABELS = (
    ("关键字", "Reserved Word", 0), ("注释", "Comment", 0),
    ("字符串", "String", 0), ("预处理", "Preprocessor", 0),
    ("标识符", "Identifier", 0), ("数字", "Number", 0),
    ("符号", "Symbol", 0), ("空白/默认", "Space", 0),
    ("选中文本", "Selected text", 1), ("行号栏", "Gutter", 1),
    ("断点", "Breakpoints", 1), ("错误行", "Error line", 1),
    ("活动断点", "Active breakpoints", 1), ("折叠线", "Folding lines", 1),
)
EXPORT_FORMATS = ("完整样式文件（含自定义区与导出栏）",
                  "当前配置（覆盖写回原始参数区）",
                  "Dev-C++ 5.11 .syntax（仅原始参数区）")


def _swatch(color: str) -> QPushButton:
    b = QPushButton("Custom...")
    b.setObjectName("ColorSwatch")
    b.setStyleSheet("QPushButton { background: %s; color: %s; border: 1px solid #666; padding: 3px; }"
                    % (color, "#000000" if _luma(color) > 140 else "#FFFFFF"))
    return b


def _luma(color: str) -> int:
    h = (color or "").lstrip("#")
    try:
        return int(h[0:2], 16) * 0.299 + int(h[2:4], 16) * 0.587 + int(h[4:6], 16) * 0.114
    except (ValueError, IndexError):
        return 0


def _safe_int(value, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


class StyleCustomDialog(QDialog):
    def __init__(self, parent=None, on_apply=None, model=None):
        super().__init__(parent)
        self.model = model or st.SyntaxTheme.load()
        self.on_apply = on_apply
        self.setWindowTitle("样式自定义与导出（暗色主题 · %s）" % self.model.params.get("Preset", "CppStudio_Dark"))
        self.resize(1010, 720)
        root = QVBoxLayout(self)

        body = QHBoxLayout()
        body.addWidget(self._build_left(), 3)
        body.addWidget(self._build_right(), 6)
        root.addLayout(body)
        root.addWidget(self._build_export_bar())

        names = list(st.ATTR_NAMES) + list(st.STATE_NAMES)
        selected = self.model.params.get("SelectedAttribute", "Assembler")
        self.list.setCurrentRow(names.index(selected) if selected in names else 0)
        self.list.currentTextChanged.connect(self.refresh_controls)
        self.refresh_controls()
        self.refresh_preview()

    # ---------------- 左：属性与组件状态 ----------------
    def _build_left(self):
        box = QGroupBox("属性（编辑器属性 → 语法）")
        v = QVBoxLayout(box)
        self.list = QListWidget()
        self.list.addItems(list(st.ATTR_NAMES) + list(st.STATE_NAMES))
        v.addWidget(self.list)

        f = QFormLayout()
        self.btn_fg = _swatch("#FFFFFF"); self.btn_fg.clicked.connect(lambda: self.pick(0))
        self.btn_bg = _swatch("#171717"); self.btn_bg.clicked.connect(lambda: self.pick(1))
        f.addRow("前景", self.btn_fg)
        f.addRow("背景", self.btn_bg)
        v.addLayout(f)
        v.addWidget(QLabel("样式"))
        h = QHBoxLayout()
        self.cb_style = []
        for label in ("黑体", "斜体", "下划线"):
            c = QCheckBox(label)
            c.stateChanged.connect(lambda _s, i=len(self.cb_style): self.on_style(i))
            self.cb_style.append(c); h.addWidget(c)
        v.addLayout(h)

        box2 = QGroupBox("组件状态")
        f2 = QFormLayout(box2)
        self.cb_syntax = QCheckBox("使用语法加亮")
        self.cb_syntax.setChecked(self.model.params.get("UseSyntaxHighlighting", "1") == "1")
        self.cb_syntax.stateChanged.connect(self.refresh_preview)
        f2.addRow(self.cb_syntax)
        self.cmb_preset = QComboBox()
        self.cmb_preset.addItems(["CppStudio_Dark"])
        self.cmb_preset.setCurrentText(self.model.params.get("Preset", "CppStudio_Dark"))
        f2.addRow("预设", self.cmb_preset)
        self.ed_ext = QLineEdit(self.model.params.get("Extensions", ""))
        f2.addRow("扩展名", self.ed_ext)
        self.fc_font = QFontComboBox(); self.fc_font.setCurrentFont(QFont(self.model.params.get("FontName", "Courier New")))
        self.sp_size = QSpinBox(); self.sp_size.setRange(8, 28)
        self.sp_size.setValue(_safe_int(self.model.params.get("FontSize", "11"), 11, 8, 28))
        self.sp_size.valueChanged.connect(self.refresh_preview)
        f2.addRow("字体", self.fc_font)
        f2.addRow("字号", self.sp_size)
        w = QVBoxLayout(); w.addWidget(box); w.addWidget(box2)
        wrap = QGroupBox(); wrap.setLayout(w)
        wrap.setTitle("")
        wrap.setFlat(True)
        return wrap

    # ---------------- 右：自定义区域 + 预览 ----------------
    def _build_right(self):
        wrap = QGroupBox(); wrap.setFlat(True); wrap.setTitle("")
        v = QVBoxLayout(wrap)
        g = QGroupBox("样式自定义修改区域（关键样式参数）")
        grid = QGridLayout(g)
        self.param_buttons = {}
        for i, (label, name, idx) in enumerate(KEY_LABELS):
            b = _swatch(self.model.color(name, idx))
            b.setToolTip("%s → %s" % (label, name))
            b.clicked.connect(lambda _c, n=name, j=idx: self.pick_param(n, j))
            grid.addWidget(QLabel(label), i // 4 * 2, (i % 4) * 2)
            grid.addWidget(b, i // 4 * 2 + 1, (i % 4) * 2)
            self.param_buttons[name] = b
        v.addWidget(g)

        p = QGroupBox("预览（语法高亮 + 组件状态）")
        pv = QVBoxLayout(p)
        self.preview = QPlainTextEdit(SAMPLE)
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.highlighter = CppHighlighter(self.preview.document())
        pv.addWidget(self.preview)
        v.addWidget(p, 1)
        return wrap

    # ---------------- 底：导出栏 ----------------
    def _build_export_bar(self):
        g = QGroupBox("导出栏")
        h = QHBoxLayout(g)
        self.cmb_format = QComboBox(); self.cmb_format.addItems(EXPORT_FORMATS)
        h.addWidget(QLabel("格式")); h.addWidget(self.cmb_format, 2)
        self.ed_file = QLineEdit(str(st.default_path()))
        h.addWidget(QLabel("文件")); h.addWidget(self.ed_file, 4)
        self.b_export = QPushButton("导出当前配置")
        self.b_export.clicked.connect(self.export_current)
        self.b_as = QPushButton("另存为..."); self.b_as.clicked.connect(self.export_as)
        self.b_restore = QPushButton("恢复默认"); self.b_restore.clicked.connect(self.restore_defaults)
        self.b_apply = QPushButton("应用为编辑区配色"); self.b_apply.clicked.connect(self.apply_scheme)
        self.b_close = QPushButton("关闭"); self.b_close.clicked.connect(self.close)
        for b in (self.b_export, self.b_as, self.b_restore, self.b_apply, self.b_close):
            h.addWidget(b)
        self.lbl_msg = QLabel("就绪")
        v = QVBoxLayout(); v.addWidget(g); v.addWidget(self.lbl_msg)
        wrap = QGroupBox(); wrap.setFlat(True); wrap.setTitle(""); wrap.setLayout(v)
        return wrap

    # ---------------- 交互 ----------------
    def current_name(self):
        return self.list.currentItem().text() if self.list.currentItem() else "Assembler"

    def refresh_controls(self):
        self.model.params["SelectedAttribute"] = self.current_name()
        n = self.current_name()
        self.btn_fg.setStyleSheet(_swatch(self.model.color(n, 0)).styleSheet())
        self.btn_bg.setStyleSheet(_swatch(self.model.color(n, 1)).styleSheet())
        is_attr = n in st.ATTR_NAMES
        for i, c in enumerate(self.cb_style):
            c.blockSignals(True)          # 刷新控件状态不应反向触发 on_style 写模型
            c.setEnabled(is_attr)
            c.setChecked(self.model.flag(n, i) if is_attr else False)
            c.blockSignals(False)
        for name, b in self.param_buttons.items():
            idx = next(j for _l, k, j in KEY_LABELS if k == name)
            b.setStyleSheet(_swatch(self.model.color(name, idx)).styleSheet())

    def pick(self, idx):
        n = self.current_name()
        c = QColorDialog.getColor(QColor(self.model.color(n, idx)), self,
                                  "选择%s" % ("前景" if idx == 0 else "背景"))
        if c.isValid():
            self.model.set_color(n, idx, c.name())
            self.model.params["ForegroundColor" if idx == 0 else "BackgroundColor"] = \
                st.to_bgr(c.name())
            self.refresh_controls(); self.refresh_preview()

    def pick_param(self, name, idx):
        c = QColorDialog.getColor(QColor(self.model.color(name, idx)), self, "调整 " + name)
        if c.isValid():
            self.model.set_color(name, idx, c.name())
            self.refresh_controls(); self.refresh_preview()

    def on_style(self, i):
        self.model.set_flag(self.current_name(), i, self.cb_style[i].isChecked())
        self.model.params[("Bold", "Italic", "Underline")[i]] = \
            "1" if self.cb_style[i].isChecked() else "0"
        self.refresh_preview()

    def refresh_preview(self):
        s = self.model.scheme()
        self.preview.setStyleSheet("QPlainTextEdit { background-color: %s; color: %s; "
                                  "selection-background-color: %s; }" %
                                  (s["background"], s["foreground"], s["selection"]))
        f = QFont(self.fc_font.currentFont().family(), self.sp_size.value())
        f.setStyleHint(QFont.StyleHint.Monospace)
        self.preview.setFont(f)
        if self.cb_syntax.isChecked():
            self.highlighter.set_colors(s)
        else:
            self.highlighter.set_colors(dict(DEVCPP_UNCOLORED))
        self.preview.setExtraSelections(self._state_rows(s))

    def _state_rows(self, s):
        rows = []
        states = ((7, "breakpoint"), (9, "debug_line"), (11, "error_line"),
                  (15, "selection"))
        for line, key in states:
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor(s[key]))
            sel.format.setProperty(QTextCharFormat.Property.FullWidthSelection, True)
            cur = self.preview.textCursor()
            cur.movePosition(cur.MoveOperation.Start)
            cur.movePosition(cur.MoveOperation.Down, cur.MoveMode.MoveAnchor, line - 1)
            sel.cursor = cur
            rows.append(sel)
        return rows

    def sync_params(self):
        self.model.params["Preset"] = self.cmb_preset.currentText()
        self.model.params["Extensions"] = self.ed_ext.text()
        self.model.params["FontName"] = self.fc_font.currentFont().family()
        self.model.params["FontSize"] = str(self.sp_size.value())
        self.model.params["UseSyntaxHighlighting"] = "1" if self.cb_syntax.isChecked() else "0"

    def export_text(self, fmt=None):
        fmt = fmt or self.cmb_format.currentText()
        self.sync_params()
        if fmt == EXPORT_FORMATS[2]:
            return "\r\n".join(st.HEADER + st.SECTION_COMMENTS["Editor.Custom"] +
                               ["[Editor.Custom]"] + self.model.attr_lines()) + "\r\n"
        if fmt == EXPORT_FORMATS[1]:
            a, s = self.model.effective()
            saved = (dict(self.model.attributes), dict(self.model.states))
            self.model.attributes, self.model.states = a, s
            t = self.model.text()
            self.model.attributes, self.model.states = saved
            return t
        return self.model.text()

    def export_current(self):
        raw = self.ed_file.text().strip()
        if not raw:
            QMessageBox.warning(self, "导出失败", "请填写导出文件路径。")
            return None
        try:
            p = Path(raw)
            if p.is_dir():
                QMessageBox.warning(self, "导出失败", "目标路径是文件夹: %s" % p)
                return None
            old_export = dict(self.model.export_cfg)
            try:
                self.model.export_cfg["LastExport"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.model.export_cfg["FileName"] = p.name
                self.model.export_cfg["Directory"] = str(p.parent.name)
                # 导出栏配置（含 LastExport）随文件一起落盘
                text = self.export_text()
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(text.encode("utf-8"))
            except (OSError, ValueError) as ex:
                self.model.export_cfg = old_export
                QMessageBox.warning(self, "导出失败", str(ex))
                return None
            self.lbl_msg.setText("已导出 %s（%d 字节，格式：%s）" % (p, p.stat().st_size,
                                                                self.cmb_format.currentText()))
            return p
        except (OSError, ValueError, TypeError) as ex:
            QMessageBox.warning(self, "导出失败", str(ex))
            return None

    def export_as(self):
        p, _ = QFileDialog.getSaveFileName(self, "导出当前配置", self.ed_file.text(),
                                           "样式文件 (*.syntax *.ini);;所有文件 (*.*)")
        if p:
            self.ed_file.setText(p)
            return self.export_current()
        return None

    def restore_defaults(self):
        self.model = st.SyntaxTheme.load()
        self.cb_syntax.setChecked(self.model.params.get("UseSyntaxHighlighting", "1") == "1")
        self.ed_ext.setText(self.model.params.get("Extensions", ""))
        self.fc_font.setCurrentFont(QFont(self.model.params.get("FontName", "Courier New")))
        self.sp_size.setValue(_safe_int(self.model.params.get("FontSize", "11"), 11, 8, 28))
        preset = self.model.params.get("Preset", "CppStudio_Dark")
        if self.cmb_preset.findText(preset) < 0:
            preset = "CppStudio_Dark"
        self.cmb_preset.setCurrentText(preset)
        self.refresh_controls(); self.refresh_preview()
        self.lbl_msg.setText("已恢复为样式文件默认值")

    def apply_scheme(self):
        self.sync_params()
        try:
            self.model.save(st.default_path())
        except OSError as ex:
            QMessageBox.warning(self, "应用失败", "无法写入样式文件:\n%s" % ex)
            return
        if self.on_apply:
            self.on_apply(theme.DARK_SCHEME)
        self.lbl_msg.setText("已应用：编辑区配色 = %s（样式文件已更新）" % theme.DARK_SCHEME)


# 关闭语法加亮时所有分类统一为默认前景
DEVCPP_UNCOLORED = {
    "background": "#171717", "foreground": "#FFFFFF", "keyword": "#FFFFFF",
    "keyword_bold": False, "preprocessor": "#FFFFFF", "comment": "#FFFFFF",
    "comment_italic": False, "string": "#FFFFFF", "number": "#FFFFFF",
    "symbol": "#FFFFFF", "identifier": "#FFFFFF", "gutter_bg": "#001111",
    "gutter_fg": "#80FFFF", "current_line": "#212121", "selection": "#4E5F1C",
    "debug_line": "#008E99", "breakpoint": "#41AD00",
}
