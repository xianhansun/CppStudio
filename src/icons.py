#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""程序图标与 16x16 工具栏图标（全部由 QPainter 矢量绘制，不依赖外部素材）。

风格依据：Dev-C++ 5.11 的 Icons/ 图标库与 Gnome 风格扁平小图标、
工具栏 16x16 位图；应用图标配色取自本软件暗色外壳 + 5.11 经典白底编辑区
（深蓝 #1B3A5C→#2E6EA8 渐变、青色 #3FC1C9 强调、白色 C++ 字形）。
运行时直接生成 QIcon / QPixmap，打包版无需附带图片资源。

图标分三组，互不影响（v1 冻结，对外接口见 __all__；后续版本只增不改）：
- 应用图标：app_pixmap() / app_icon() / write_app_ico() -> app.ico；
- 软件内文件标签：file_tab_pixmap() / file_tab_icon()（彩色文档 H/C 或灰白文档，随主题）；
- Windows 资源管理器文件类型图标：explorer_file_pixmap() / write_explorer_file_ico()
  -> header.ico（红色 C++ 牌）/ source.ico（蓝色 C++ 牌，与应用图标同配色），
  造型复用应用图标的 _plate()，配色统一由 file_colors.EXPLORER_ICON_PALETTES 维护。
scripts/make_ico.py 用这些导出函数生成根目录 3 个 .ico 文件。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QImage, QLinearGradient,
                           QPainter, QPen, QPixmap, QPolygonF)

import file_colors

NAVY = QColor("#1B3A5C")
BLUE = QColor("#2E6EA8")
CYAN = QColor("#3FC1C9")
WHITE = QColor("#FFFFFF")
INK = QColor("#26323C")
GREY = QColor("#8A99A6")
YELLOW = QColor("#F2C14E")
ORANGE = QColor("#E89A3C")
GREEN = QColor("#43A047")
RED = QColor("#D64545")
PURPLE = QColor("#8E6BB5")

_APP_SIZES = (16, 24, 32, 48, 64, 128, 256)
ICON_API_VERSION = "1"          # 图标对外接口版本（v1 冻结）


def _canvas(painter_fn, size: int = 64) -> QImage:
    im = QImage(size, size, QImage.Format.Format_ARGB32)
    im.fill(Qt.GlobalColor.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    p.scale(size / 64.0, size / 64.0)
    painter_fn(p)
    p.end()
    return im


def _plate(p: QPainter, dark: QColor, light: QColor, accent: QColor,
           dot: QColor) -> None:
    """应用图标造型：圆角渐变牌 + 白色 C++ + 终端提示符条 + 右上角圆点（64x64 坐标系）。"""
    g = QLinearGradient(0, 0, 54, 64)
    g.setColorAt(0, dark)
    g.setColorAt(1, light)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 13, 13)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 55), 1.5))
    p.drawRoundedRect(QRectF(4.5, 4.5, 55, 55), 11, 11)
    # 白色 C++ 字形
    f = QFont("Consolas")
    f.setPixelSize(27)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QPen(WHITE))
    p.drawText(QRectF(0, 7, 64, 36), Qt.AlignmentFlag.AlignCenter, "C++")
    # 终端提示符条
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(accent))
    p.drawRoundedRect(QRectF(11, 47, 42, 5), 2.5, 2.5)
    poly = QPolygonF([QPointF(42, 41), QPointF(49, 45.5), QPointF(42, 50)])
    p.drawPolygon(poly)
    # 右上角强调点
    p.setBrush(QBrush(dot))
    p.drawEllipse(QRectF(48, 8, 7, 7))


def app_pixmap(size: int = 256) -> QPixmap:
    """应用主图标：圆角深蓝牌 + 白色 C++ + 青色终端提示符。"""
    def draw(p: QPainter):
        _plate(p, QColor("#1B3A5C"), QColor("#2E6EA8"), CYAN, QColor("#7FE3E8"))
    return QPixmap.fromImage(_canvas(draw, size))


def app_icon() -> QIcon:
    ic = QIcon()
    for s in _APP_SIZES:
        ic.addPixmap(app_pixmap(s))
    return ic


# ---------------- 工具栏 / 菜单小图标 ----------------
def _paper(p: QPainter, x=14, y=9, w=36, h=46):
    p.setPen(QPen(QColor("#6F8394"), 1.6))
    p.setBrush(QBrush(WHITE))
    p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
    p.setPen(QPen(QColor("#C4D2DD"), 1.4))
    for i in range(3):
        p.drawLine(QPointF(x + 6, y + 20 + i * 8), QPointF(x + w - 6, y + 20 + i * 8))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(BLUE))
    poly = QPolygonF([QPointF(x + w - 13, y), QPointF(x + w, y + 13), QPointF(x + w - 13, y + 13)])
    p.drawPolygon(poly)


def _folder(p: QPainter):
    p.setPen(QPen(ORANGE, 1.5))
    p.setBrush(QBrush(YELLOW))
    p.drawRoundedRect(QRectF(9, 22, 46, 30), 3, 3)
    p.setBrush(QBrush(QColor("#F8D77B")))
    p.drawRoundedRect(QRectF(9, 15, 22, 10), 2, 2)
    p.setBrush(QBrush(QColor("#FFE6A8")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(9, 26, 46, 24), 2, 2)


def _gear(p: QPainter, cx, cy, r, color):
    p.save()
    p.translate(cx, cy)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(color))
    for i in range(8):
        p.save()
        p.rotate(i * 45)
        p.drawRoundedRect(QRectF(-r * 0.22, -r * 1.32, r * 0.44, r * 0.55), 1, 1)
        p.restore()
    p.drawEllipse(QRectF(-r, -r, 2 * r, 2 * r))
    p.setBrush(QBrush(WHITE))
    p.drawEllipse(QRectF(-r * 0.34, -r * 0.34, r * 0.68, r * 0.68))
    p.restore()


def _triangle(p: QPainter, x, y, s, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(color))
    p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + s, y + s / 2), QPointF(x, y + s)]))


def _magnifier(p: QPainter, sign: str):
    p.setPen(QPen(BLUE, 4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(12, 10, 30, 30))
    p.drawLine(QPointF(38, 38), QPointF(54, 54))
    f = QFont("Arial", 22); f.setBold(True)
    p.setFont(f); p.setPen(QPen(BLUE))
    p.drawText(QRectF(12, 9, 30, 31), Qt.AlignmentFlag.AlignCenter, sign)


# ---------------- 文件标签图标（按扩展名区分配色） ----------------
_FILE_ICON_CACHE: dict[tuple[str, bool], QIcon] = {}
_FILE_ICON_SIZES = (16, 20, 24, 32, 48)


def _file_type_drawer(letter: str, color: QColor | None):
    """64x64 文档图标：彩色文档（白描边 + 白色 H/C + 折角）；color=None 为中性灰白文档。"""
    def draw(p: QPainter):
        x, y, w, h = 11, 5, 42, 54
        if color is not None:
            # 白色描边保证图标在深色标签底和选中蓝色高亮底上都轮廓清晰
            p.setPen(QPen(QColor(255, 255, 255, 235), 2.4))
            p.setBrush(QBrush(color))
            p.drawRoundedRect(QRectF(x, y, w, h), 5, 5)
            p.setPen(Qt.PenStyle.NoPen)             # 右上折角
            p.setBrush(QBrush(QColor(255, 255, 255, 190)))
            p.drawPolygon(QPolygonF([QPointF(x + w - 14, y + 1),
                                     QPointF(x + w - 1, y + 14),
                                     QPointF(x + w - 14, y + 14)]))
            f = QFont("Arial")                      # 类别字母：H=头文件，C=源文件
            f.setPixelSize(31)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QPen(WHITE))
            p.drawText(QRectF(x, y + 15, w, h - 20),
                       Qt.AlignmentFlag.AlignCenter, letter)
        else:
            # 未登记扩展名：灰白文档 + 行线，不使用红 / 蓝
            p.setPen(QPen(QColor("#8A99A6"), 2.2))
            p.setBrush(QBrush(QColor("#F5F8FB")))
            p.drawRoundedRect(QRectF(x, y, w, h), 5, 5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#D3DEE7")))
            p.drawPolygon(QPolygonF([QPointF(x + w - 14, y + 1),
                                     QPointF(x + w - 1, y + 14),
                                     QPointF(x + w - 14, y + 14)]))
            p.setPen(QPen(QColor("#9FB0BF"), 2.2))
            for i in range(3):
                yy = y + 29 + i * 8
                p.drawLine(QPointF(x + 8, yy), QPointF(x + w - 8, yy))
    return draw


def _file_icon_drawer(kind: str | None, *, dark: bool = False):
    """软件内文件标签图标：彩色文档（白描边 + 白色 H/C + 折角），未登记为灰白文档。"""
    color_hex = file_colors.tab_icon_color(kind, dark=dark)
    letter = "H" if kind == file_colors.RED else ("C" if kind == file_colors.BLUE else "")
    return _file_type_drawer(letter, QColor(color_hex) if color_hex else None)


# 资源管理器文件图标：复用应用图标牌面（_plate），只按类别换配色。
# 完整调色板（base / accent / dot）与文件名由 file_colors 统一维护（v1 冻结）。
def _explorer_file_drawer(kind: str):
    """资源管理器 .ico 绘制函数：与应用图标同造型（圆角牌 + 白 C++ + 提示符 + 圆点），
    配色取 file_colors.explorer_icon_palette(kind)，渐变暗端按
    EXPLORER_GRADIENT_DARKEN 从 base 派生；仅红 / 蓝两色有定义。"""
    palette = file_colors.explorer_icon_palette(kind)
    base = QColor(palette["base"])
    dark = base.darker(file_colors.EXPLORER_GRADIENT_DARKEN)
    accent = QColor(palette["accent"])
    dot = QColor(palette["dot"])

    def draw(p: QPainter):
        _plate(p, dark, base, accent, dot)
    return draw


def file_tab_pixmap(kind: str | None, size: int = 64, *, dark: bool = False) -> QPixmap:
    """软件内文件标签图标位图：RED=红 H 文档，BLUE=蓝 C 文档，其余灰白文档（随主题）。"""
    return QPixmap.fromImage(_canvas(_file_icon_drawer(kind, dark=dark), size))


def explorer_file_pixmap(kind: str, size: int = 64) -> QPixmap:
    """资源管理器文件类型图标位图：RED=红色 C++ 牌（header），BLUE=蓝色 C++ 牌（source）。

    与应用图标同造型、同尺寸栅格化；配色与主题无关，只接受 RED / BLUE。
    """
    if kind not in (file_colors.RED, file_colors.BLUE):
        raise ValueError("未登记的图标类别: %r（仅支持 RED / BLUE）" % (kind,))
    return QPixmap.fromImage(_canvas(_explorer_file_drawer(kind), size))


def file_tab_icon(kind: str | None, *, dark: bool = False) -> QIcon:
    """按颜色类别返回文件标签图标（带缓存）：RED=红 H，BLUE=蓝 C，其余灰白文档。

    颜色规则与暗 / 亮主题色阶统一由 file_colors 维护；图标自带白色描边，
    在未选中标签底与选中蓝色高亮底上都清晰，所以不随选中态换色。
    """
    key = (kind or "", bool(dark))
    cached = _FILE_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    drawer = _file_icon_drawer(kind, dark=dark)
    ic = QIcon()
    for s in _FILE_ICON_SIZES:
        ic.addPixmap(QPixmap.fromImage(_canvas(drawer, s)))
    _FILE_ICON_CACHE[key] = ic
    return ic


_DRAWERS = {
    "new": lambda p: (_paper(p), _plus(p, 12, 12, GREEN)),
    "open": lambda p: _folder(p),
    "save": lambda p: _save(p),
    "compile": lambda p: _gear(p, 32, 32, 21, BLUE),
    "run": lambda p: _triangle(p, 18, 12, 34, GREEN),
    "compile_run": lambda p: (_triangle(p, 10, 14, 30, GREEN), _gear(p, 47, 46, 11, BLUE)),
    # 独立命令行窗口：深色终端 + 青色 >_ 提示符
    "console": lambda p: (
        p.setPen(Qt.PenStyle.NoPen), p.setBrush(QBrush(NAVY)),
        p.drawRoundedRect(QRectF(4, 9, 56, 46), 5, 5),
        p.setBrush(QBrush(QColor("#0E2233"))),
        p.drawRoundedRect(QRectF(8, 20, 48, 31), 3, 3),
        p.setPen(QPen(CYAN, 3)),
        p.drawLine(QPointF(14, 29), QPointF(22, 34)),
        p.drawLine(QPointF(22, 34), QPointF(14, 39)),
        p.drawLine(QPointF(26, 42), QPointF(38, 42)),
    ),
    "stop": lambda p: (p.setPen(Qt.PenStyle.NoPen), p.setBrush(QBrush(RED)),
                       p.drawRoundedRect(QRectF(14, 14, 36, 36), 4, 4)),
    "debug": lambda p: (_triangle(p, 12, 12, 32, BLUE),
                        p.setBrush(QBrush(RED)), p.drawEllipse(QRectF(44, 40, 14, 14))),
    "breakpoint": lambda p: (p.setPen(QPen(WHITE, 2)), p.setBrush(QBrush(RED)),
                             p.drawEllipse(QRectF(12, 12, 40, 40))),
    "step": lambda p: _step(p),
    "zoom_in": lambda p: _magnifier(p, "+"),
    "zoom_out": lambda p: _magnifier(p, "-"),
    "features": lambda p: _hamburger(p),
    "theme": lambda p: _moon(p),
    "font": lambda p: _letter_a(p),
    "assoc": lambda p: (_paper(p, 10, 8, 32, 44), _link(p)),
    "info": lambda p: _info(p),
}


def _plus(p: QPainter, x, y, color):
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(color))
    p.drawRoundedRect(QRectF(x, y + 7, 20, 6), 2, 2)
    p.drawRoundedRect(QRectF(x + 7, y, 6, 20), 2, 2)
    p.setPen(QPen(WHITE, 1.4)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(x - 3, y - 3, 26, 26), 5, 5)


def _save(p: QPainter):
    p.setPen(QPen(QColor("#1C4F80"), 1.6)); p.setBrush(QBrush(BLUE))
    p.drawRoundedRect(QRectF(11, 9, 42, 46), 3, 3)
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(WHITE))
    p.drawRect(QRectF(22, 12, 20, 17))
    p.setBrush(QBrush(QColor("#CFE2F3")))
    p.drawRect(QRectF(17, 36, 30, 16))
    p.setBrush(QBrush(WHITE))
    p.drawRect(QRectF(22, 39, 20, 10))


def _step(p: QPainter):
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(BLUE))
    p.drawRoundedRect(QRectF(27, 9, 9, 30), 2, 2)
    p.drawPolygon(QPolygonF([QPointF(14, 36), QPointF(49, 36), QPointF(31.5, 55)]))
    p.setBrush(QBrush(CYAN)); p.drawRect(QRectF(11, 8, 42, 4))


def _hamburger(p: QPainter):
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(CYAN))
    for i, y in enumerate((14, 29, 44)):
        p.drawRoundedRect(QRectF(10, y, 44 - i * 5, 7), 3, 3)


def _moon(p: QPainter):
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(BLUE))
    p.drawEllipse(QRectF(9, 9, 46, 46))
    p.setBrush(QBrush(QColor("#2B2B2B")))
    p.drawEllipse(QRectF(25, 5, 42, 42))
    p.setBrush(QBrush(CYAN)); p.drawEllipse(QRectF(42, 16, 7, 7))


def _letter_a(p: QPainter):
    f = QFont("Consolas", 38); f.setBold(True)
    p.setFont(f); p.setPen(QPen(BLUE))
    p.drawText(QRectF(4, 4, 56, 56), Qt.AlignmentFlag.AlignCenter, "A")
    p.setPen(QPen(CYAN, 3)); p.drawLine(QPointF(12, 56), QPointF(52, 56))


def _link(p: QPainter):
    p.setPen(QPen(BLUE, 6)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(33, 34, 22, 15), 7, 7)
    p.drawRoundedRect(QRectF(41, 26, 15, 22), 7, 7)


def _info(p: QPainter):
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(BLUE))
    p.drawEllipse(QRectF(9, 9, 46, 46))
    f = QFont("Arial", 30); f.setBold(True)
    p.setFont(f); p.setPen(QPen(WHITE))
    p.drawText(QRectF(9, 9, 46, 46), Qt.AlignmentFlag.AlignCenter, "i")


def tool_icon(kind: str) -> QIcon:
    """返回 16/32 两档的小图标；未知类型回退到 features 图标。"""
    fn = _DRAWERS.get(kind, _DRAWERS["features"])
    ic = QIcon()
    for s in (16, 24, 32):
        ic.addPixmap(QPixmap.fromImage(_canvas(fn, s)),
                     QIcon.Mode.Normal, QIcon.State.Off)
    return ic


def icon_for(key: str) -> QIcon:
    """动作键 -> 图标（工具栏与菜单共用，保证视觉一致）。"""
    alias = {
        "new": "new", "open": "open", "save": "save", "save_as": "save",
        "close": "stop", "find": "zoom_in", "compile": "compile", "run": "run",
        "compile_run": "compile_run", "run_console": "console",
        "stop": "stop", "debug": "debug",
        "breakpoint": "breakpoint", "step_over": "step", "step_into": "step",
        "debug_stop": "stop", "zoom_in": "zoom_in", "zoom_out": "zoom_out",
        "zoom_reset": "font", "toggle_theme": "theme", "toggle_scheme": "theme",
        "font": "font", "assoc": "assoc", "info": "info",
    }
    return tool_icon(alias.get(key, "features"))


# 工具栏 / 菜单可用图标键（按 _DRAWERS 声明顺序），供导出预览与自测遍历
TOOL_ICON_KEYS = tuple(_DRAWERS)


def _pixmap_png_bytes(pixmap: QPixmap) -> bytes:
    """把位图编码为 PNG 字节（用于组装 ICO 文件）。"""
    from PySide6.QtCore import QBuffer, QByteArray
    ba = QByteArray(); buf = QBuffer(ba); buf.open(QBuffer.OpenModeFlag.WriteOnly)
    pixmap.toImage().save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


def png_bytes(size: int = 256) -> bytes:
    """导出应用图标 PNG 字节（用于组装 ICO）。"""
    return _pixmap_png_bytes(app_pixmap(size))


def _write_ico_frames(path, frames: list[tuple[int, bytes]]) -> list[int]:
    """写出多尺寸 ICO（PNG 帧，Vista+ 支持），返回尺寸列表。"""
    import struct
    from pathlib import Path
    out = bytearray(struct.pack("<HHH", 0, 1, len(frames)))
    offset = 6 + 16 * len(frames)
    for s, data in frames:
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32,
                           len(data), offset)
        offset += len(data)
    for _s, data in frames:
        out += data
    Path(path).write_bytes(bytes(out))
    return [s for s, _ in frames]


def write_app_ico(path) -> list[int]:
    """生成应用主图标多尺寸 ICO（app.ico：PyInstaller、窗口与启动器图标共用）。"""
    return _write_ico_frames(path, [(s, png_bytes(s)) for s in _APP_SIZES])


def write_explorer_file_ico(path, kind: str) -> list[int]:
    """生成资源管理器文件类型图标 ICO（应用图标同造型换配色）。

    kind=RED -> 红色 C++ 牌（文件名为 file_colors.EXPLORER_ICON_FILES[RED] = header.ico）；
    kind=BLUE -> 蓝色 C++ 牌（source.ico）；其它类别抛 ValueError。
    """
    frames = [(s, _pixmap_png_bytes(explorer_file_pixmap(kind, s)))
              for s in _APP_SIZES]
    return _write_ico_frames(path, frames)


# 对外接口清单（v1 冻结）：后续版本只允许新增，不改名、不删除、不改语义。
__all__ = [
    "ICON_API_VERSION",
    "app_pixmap", "app_icon", "write_app_ico",
    "file_tab_pixmap", "file_tab_icon",
    "explorer_file_pixmap", "write_explorer_file_ico",
    "tool_icon", "icon_for", "TOOL_ICON_KEYS",
    "png_bytes",
]
