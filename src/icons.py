#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""程序图标与 16x16 工具栏图标（全部由 QPainter 矢量绘制，不依赖外部素材）。

风格依据：Dev-C++ 5.11 的 Icons/ 图标库与 Gnome 风格扁平小图标、
工具栏 16x16 位图；应用图标配色取自本软件暗色外壳 + 5.11 经典白底编辑区
（深蓝 #1B3A5C→#2E6EA8 渐变、青色 #3FC1C9 强调、白色 C++ 字形）。
运行时直接生成 QIcon / QPixmap，打包版无需附带图片资源；
make_ico.py 用同一绘制函数导出 app.ico 供 PyInstaller 与窗口图标使用。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QImage, QLinearGradient,
                           QPainter, QPen, QPixmap, QPolygonF)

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


def app_pixmap(size: int = 256) -> QPixmap:
    """应用主图标：圆角深蓝牌 + 白色 C++ + 青色终端提示符。"""
    def draw(p: QPainter):
        g = QLinearGradient(0, 0, 54, 64)
        g.setColorAt(0, QColor("#1B3A5C"))
        g.setColorAt(1, QColor("#2E6EA8"))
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
        # 青色终端提示符条
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(CYAN))
        p.drawRoundedRect(QRectF(11, 47, 42, 5), 2.5, 2.5)
        poly = QPolygonF([QPointF(42, 41), QPointF(49, 45.5), QPointF(42, 50)])
        p.drawPolygon(poly)
        # 右上角强调点
        p.setBrush(QBrush(QColor("#7FE3E8")))
        p.drawEllipse(QRectF(48, 8, 7, 7))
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


def png_bytes(size: int = 256) -> bytes:
    """导出应用图标 PNG 字节（用于组装 ICO）。"""
    from PySide6.QtCore import QBuffer, QByteArray
    ba = QByteArray(); buf = QBuffer(ba); buf.open(QBuffer.OpenModeFlag.WriteOnly)
    app_pixmap(size).toImage().save(buf, "PNG")
    buf.close()
    return bytes(ba.data())


def write_ico(path) -> list[int]:
    """生成多尺寸 ICO（PNG 帧，Vista+ 支持），返回尺寸列表。"""
    import struct
    from pathlib import Path
    frames = [(s, png_bytes(s)) for s in _APP_SIZES]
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
