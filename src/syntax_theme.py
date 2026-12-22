#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""新 DEV 暗色主题样式文件（.syntax）的解析、应用、自定义与导出。

变量结构与 Dev-C++ 5.11 的用户样式文件完全一致：
- [Editor.Custom]            14 个语法属性（前景, 背景, 黑体, 斜体, 下划线）
                             + 6 个组件状态（前景, 背景）
- [Style.Params]             编辑器属性→语法 对话框的组件状态
- [Editor.Custom.Modify]     样式自定义修改区域（关键样式参数覆盖）
- [Export]                   导出栏设置

颜色一律为 VCL TColor（BGR）：$00BBGGRR 或十进制整数；clWhite 等为 VCL 常量名。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import paths

ATTR_NAMES = ("Assembler", "Character", "Comment", "Float", "Hexadecimal",
              "Identifier", "Illegal Char", "Number", "Octal", "Preprocessor",
              "Reserved Word", "Space", "String", "Symbol")
STATE_NAMES = ("Selected text", "Gutter", "Breakpoints", "Error line",
               "Active breakpoints", "Folding lines")
KEY_PARAMS = ("Reserved Word", "Comment", "String", "Preprocessor", "Identifier",
              "Number", "Symbol", "Space", *STATE_NAMES)
PARAM_ORDER = ("Preset", "SelectedAttribute", "ForegroundCustom", "ForegroundColor",
               "BackgroundCustom", "BackgroundColor", "Bold", "Italic", "Underline",
               "UseSyntaxHighlighting", "Extensions", "FontName", "FontSize",
               "AttributeCount", "StateCount")
EXPORT_ORDER = ("Format", "Directory", "FileName", "IncludeModifyArea",
                "IncludeExportBar", "IncludeParams", "ColorNotation", "LineEnding",
                "Encoding", "LastExport")
VCL = {"clwhite": "#FFFFFF", "clblack": "#000000", "clred": "#0000FF",
       "clblue": "#FF0000", "clgreen": "#008000", "clnavy": "#000080",
       "clpurple": "#800080", "clteal": "#008080", "clbtnface": "#F0F0F0",
       "clwindow": "#FFFFFF", "clwindowtext": "#000000"}

HEADER = [
    "; ============================================================================",
    "; CppStudio 暗色主题样式文件（新 DEV / 新编译软件）",
    "; Version    : 2.1",
    "; 基准参数  : 基准样式.syntax（Dev-C++ 5.11 用户样式，变量结构一致）",
    "; 参考依据  : 编辑器属性→语法（样式配置截图）+ 暗色代码实际展示效果截图",
    "; 文件编码  : UTF-8 无 BOM；行尾 CRLF",
    "; 颜色记法  : VCL TColor(BGR) —— $00BBGGRR 或十进制整数；clWhite 等为 VCL 常量名",
    "; 变量结构  : 语法属性 = 前景, 背景, 黑体, 斜体, 下划线",
    ";             组件状态 = 前景, 背景",
    "; 视觉层级  : 背景 #171717 / 行号栏 #001111 + #80FFFF / 语法属性 14 项 /",
    ";             组件状态 6 项（选中文本、行号栏、断点、错误行、活动断点、折叠线）",
    "; ============================================================================",
    "",
]
# 样式文件缺失/损坏时的内嵌兜底（与 themes/CppStudio_Dark.syntax 有效键值一致，
# 不含任何本机路径或用户名，保证分享版误删 themes 后仍可正常打开样式面板）
EMBEDDED_SYNTAX = """
[Editor.Custom]
Assembler=$00FF9C00, $00171717, 0, 0, 0
Character=$00FB32C7, $00171717, 0, 0, 0
Comment=$0078AB6D, $00171717, 0, 0, 0
Float=$00DBDB00, $00171717, 0, 0, 0
Hexadecimal=$00C9DEEE, $00171717, 0, 0, 0
Identifier=$00FFA644, $00171717, 0, 0, 0
Illegal Char=clWhite, $00096105, 0, 0, 0
Number=$00AFFB4A, $00171717, 0, 0, 0
Octal=$00C9DEEE, $00171717, 0, 0, 0
Preprocessor=$00FC75FF, $00171717, 0, 0, 0
Reserved Word=$00448AFF, $00171717, 0, 0, 0
Space=clWhite, $00171717, 0, 0, 0
String=$000053FF, $00171717, 0, 0, 0
Symbol=$00EAEAEA, $00171717, 0, 0, 0
Selected text=16777215, 1859406
Gutter=16777088, 1118464
Breakpoints=0, 44353
Error line=16777215, 2498754
Active breakpoints=16777215, 10063360
Folding lines=10855845, 1513239
[Style.Params]
Preset=CppStudio_Dark
SelectedAttribute=Assembler
ForegroundCustom=1
ForegroundColor=$00FF9C00
BackgroundCustom=1
BackgroundColor=$00171717
Bold=0
Italic=0
Underline=0
UseSyntaxHighlighting=1
Extensions=c;cpp;h;hpp;cc;cxx;cp;hp;rh;fx;inl;tcc;win;;
FontName=Courier New
FontSize=11
AttributeCount=14
StateCount=6
[Editor.Custom.Modify]
Reserved Word=$00448AFF, $00171717, 0, 0, 0
Comment=$0078AB6D, $00171717, 0, 0, 0
String=$000053FF, $00171717, 0, 0, 0
Preprocessor=$00FC75FF, $00171717, 0, 0, 0
Identifier=$00FFA644, $00171717, 0, 0, 0
Number=$00AFFB4A, $00171717, 0, 0, 0
Symbol=$00EAEAEA, $00171717, 0, 0, 0
Space=clWhite, $00171717, 0, 0, 0
Selected text=16777215, 1859406
Gutter=16777088, 1118464
Breakpoints=0, 44353
Error line=16777215, 2498754
Active breakpoints=16777215, 10063360
Folding lines=10855845, 1513239
[Export]
Format=Dev-C++ 5.11 .syntax
Directory=themes
FileName=CppStudio_Dark.syntax
IncludeModifyArea=1
IncludeExportBar=1
IncludeParams=1
ColorNotation=BGR
LineEnding=CRLF
Encoding=UTF-8
LastExport=-
"""


SECTION_COMMENTS = {
    "Editor.Custom": ["; ---------- [1] 原始参数区：变量结构与基准样式.syntax 完全一致，勿改键名 ----------"],
    "Style.Params": ["; ---------- [2] 组件状态区：复现「编辑器属性→语法」对话框当前状态 ----------"],
    "Editor.Custom.Modify": [
        "; ---------- [3] 样式自定义修改区域 (Style Customization Area) ----------",
        "; 仅列出关键样式参数；变量名与 [Editor.Custom] 一致，值结构一致。",
        "; 此区覆盖 [Editor.Custom] 同名项，修改后即时预览，「导出栏」可写回完整配置。",
    ],
    "Export": [
        "; ---------- [4] 导出栏 (Export Bar) ----------",
        "; 与样式自定义面板底部「导出栏」一一对应；导出时按本段设置写回 .syntax 文件。",
    ],
}


def project_root() -> Path:
    return paths.PROJECT_ROOT


def default_path() -> Path:
    return paths.THEMES_DIR / "CppStudio_Dark.syntax"


def parse_color(token: str) -> str:
    """VCL TColor(BGR) → Qt #RRGGBB。"""
    t = (token or "").strip()
    if t.lower() in VCL:
        return VCL[t.lower()]
    try:
        n = int(t[1:], 16) if t.startswith("$") else int(t, 10)
    except ValueError:
        return "#FFFFFF"
    return "#%02X%02X%02X" % (n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF)


def to_bgr(color: str, decimal: bool = False) -> str:
    """Qt #RRGGBB → VCL TColor(BGR) 十进制或 $00BBGGRR。"""
    h = color.lstrip("#")
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return "16777215" if decimal else "$00FFFFFF"
    n = (b << 16) | (g << 8) | r
    return str(n) if decimal else "$%08X" % n


def lighten(color: str, amount: int = 10) -> str:
    h = (color or "").lstrip("#")
    try:
        return "#%02X%02X%02X" % tuple(min(255, int(h[i:i + 2], 16) + amount)
                                       for i in (0, 2, 4))
    except (ValueError, IndexError):
        return "#FFFFFF"


def _parts(value: str) -> list[str]:
    return [x.strip() for x in value.split(",")]


@dataclass
class SyntaxTheme:
    attributes: dict = field(default_factory=dict)   # 14 项，5 值
    states: dict = field(default_factory=dict)       # 6 项，2 值
    params: dict = field(default_factory=dict)
    modify: dict = field(default_factory=dict)       # 关键参数覆盖，5 值或 2 值
    export_cfg: dict = field(default_factory=dict)
    path: Path | None = None

    # ---------- 读取 ----------
    @classmethod
    def load(cls, path: Path | str | None = None) -> "SyntaxTheme":
        p = Path(path) if path else default_path()
        m = cls(path=p)
        section = ""
        try:
            text = p.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            text = EMBEDDED_SYNTAX
        for raw in text.splitlines():
            ln = raw.strip()
            if ln.startswith("[") and ln.endswith("]"):
                section = ln[1:-1]
                continue
            if not ln or ln.startswith(";") or "=" not in ln:
                continue
            key, value = ln.split("=", 1)
            key, ps = key.strip(), _parts(value)
            if section == "Editor.Custom":
                # 语法属性固定 5 值、组件状态固定 2 值；其余畸形行忽略，
                # 避免损坏的 .syntax 让后续 scheme()/color() 下标越界。
                if len(ps) >= 5:
                    m.attributes[key] = ps[:5]
                elif len(ps) >= 2:
                    m.states[key] = ps[:2]
            elif section == "Editor.Custom.Modify":
                if len(ps) >= 2:
                    m.modify[key] = ps
            elif section == "Style.Params":
                m.params[key] = value.strip()
            elif section == "Export":
                m.export_cfg[key] = value.strip()
        return m

    # ---------- 有效值（自定义区覆盖原始区） ----------
    def effective(self):
        a = {k: list(v) for k, v in self.attributes.items()}
        s = {k: list(v) for k, v in self.states.items()}
        for k, v in self.modify.items():
            (a if len(v) >= 5 else s)[k] = list(v)
        return a, s

    def color(self, name: str, idx: int = 0) -> str:
        a, s = self.effective()
        v = a.get(name) or s.get(name)
        return parse_color(v[idx]) if v and 0 <= idx < len(v) else "#FFFFFF"

    def set_color(self, name: str, idx: int, color: str):
        """改关键参数（写到自定义修改区域），保持 5 值 / 2 值结构。"""
        a, s = self.effective()
        src = a.get(name) or s.get(name)
        need = 2 if (name not in a and name in s) else 5
        ps = list(src) if src else ["clWhite"] * need
        if len(ps) < need:
            ps += ["clWhite"] * (need - len(ps))
        if 0 <= idx < len(ps):
            ps[idx] = to_bgr(color, decimal=len(ps) == 2)
        self.modify[name] = ps

    def flag(self, name: str, i: int) -> bool:
        a, _ = self.effective()
        ps = a.get(name, [])
        return len(ps) >= 5 and ps[2 + i] == "1"

    def set_flag(self, name: str, i: int, on: bool):
        a, _ = self.effective()
        ps = list(a.get(name) or [])
        if len(ps) >= 5:
            ps[2 + i] = "1" if on else "0"
            self.modify[name] = ps

    # ---------- 映射为编辑器配色 ----------
    def scheme(self) -> dict:
        a, s = self.effective()

        def c(n, i=0):
            v = a.get(n)
            return parse_color(v[i]) if v and 0 <= i < len(v) else "#FFFFFF"

        def g(n, i=0):
            v = s.get(n)
            return parse_color(v[i]) if v and 0 <= i < len(v) else "#171717"

        bg = c("Space", 1)

        def f(n, i):
            v = a.get(n)
            return bool(v and len(v) >= 5 and v[2 + i] == "1")

        return {
            "background": bg, "foreground": c("Space", 0),
            "keyword": c("Reserved Word"), "keyword_bold": f("Reserved Word", 0),
            "preprocessor": c("Preprocessor"), "comment": c("Comment"),
            "comment_italic": f("Comment", 1), "string": c("String"),
            "number": c("Number"), "symbol": c("Symbol"),
            "identifier": c("Identifier"), "character": c("Character"),
            "float": c("Float"), "hexadecimal": c("Hexadecimal"),
            "octal": c("Octal"), "assembler": c("Assembler"),
            "illegal_char": c("Illegal Char"), "space": c("Space"),
            "gutter_bg": g("Gutter", 1), "gutter_fg": g("Gutter", 0),
            "selection": g("Selected text", 1), "selection_fg": g("Selected text", 0),
            "current_line": lighten(bg, 10),
            "debug_line": g("Active breakpoints", 1),
            "breakpoint": g("Breakpoints", 1),
            "error_line": g("Error line", 1),
            "folding": g("Folding lines", 0),
        }

    # ---------- 序列化（与样式文件同构，可再次被 Dev-C++ 5.11 读取） ----------
    def text(self) -> str:
        out = list(HEADER)
        for sec, lines in (("Editor.Custom", self.attr_lines()),
                           ("Style.Params", self._scalar_lines(PARAM_ORDER, self.params)),
                           ("Editor.Custom.Modify", self._modify_lines()),
                           ("Export", self._scalar_lines(EXPORT_ORDER, self.export_cfg))):
            out += SECTION_COMMENTS[sec] + ["[%s]" % sec] + lines + [""]
        return "\r\n".join(out).rstrip("\r\n") + "\r\n"

    def attr_lines(self):
        """序列化 [Editor.Custom] 的 14 个语法属性 + 6 个组件状态。"""
        return ["%s=%s" % (k, ", ".join(self.attributes.get(k, ["clWhite", "$00171717", "0", "0", "0"])))
                for k in ATTR_NAMES] + \
               ["%s=%s" % (k, ", ".join(self.states.get(k, ["16777215", "1513239"])))
                for k in STATE_NAMES]

    def _modify_lines(self):
        a, s = self.effective()
        fallback = ["clWhite", "$00171717", "0", "0", "0"]
        lines = []
        for k in KEY_PARAMS:
            value = self.modify.get(k) or a.get(k) or s.get(k) or fallback
            lines.append("%s=%s" % (k, ", ".join(value)))
        return lines

    @staticmethod
    def _scalar_lines(order, values):
        return ["%s=%s" % (k, values.get(k, "")) for k in order]

    def save(self, path: Path | str | None = None) -> Path:
        p = Path(path) if path else (self.path or default_path())
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.text().encode("utf-8"))
        self.path = p
        return p

    def export(self, path: Path | str | None = None) -> Path:
        """按 [Export] 导出栏设置写回当前配置，并记录导出时间。

        path 显式给出时由用户/调用方负责（界面另存为即走此支）；path 缺省时按
        [Export] 段拼接路径，必须落在安装根目录内，防止被篡改的样式文件把
        导出写到程序目录之外（路径穿越/绝对路径）。
        """
        if path is None:
            rel_dir = self.export_cfg.get("Directory", "themes").strip() or "themes"
            fname = self.export_cfg.get("FileName", "CppStudio_Dark.syntax").strip() \
                or "CppStudio_Dark.syntax"
            for part in (rel_dir, fname):
                if Path(part).is_absolute() or Path(part).drive \
                        or part.startswith(("/", "\\")) or ".." in Path(part).parts:
                    raise ValueError("导出路径非法（禁止绝对路径或 ..）: %s" % part)
            if Path(fname).name != fname:
                raise ValueError("导出文件名不能包含目录: %s" % fname)
            root = project_root().resolve()
            p = (root / rel_dir / fname)
            try:
                resolved = p.resolve()
                resolved.relative_to(root)
            except (OSError, ValueError) as ex:
                raise ValueError("导出路径越出程序目录: %s" % p) from ex
            p = resolved
        else:
            p = Path(path)
        self.export_cfg["LastExport"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.export_cfg["Directory"] = str(p.parent.name)
        self.export_cfg["FileName"] = p.name
        return self.save(p)


def load_scheme(path: Path | str | None = None) -> dict:
    """供 theme.scheme() 使用：读取暗色样式文件并映射为编辑器配色字典。"""
    return SyntaxTheme.load(path).scheme()
