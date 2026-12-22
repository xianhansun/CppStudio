#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成应用图标 app.ico 与工具栏图标 PNG 预览（仅写入项目目录内）。

运行: .venv\\Scripts\\python.exe scripts\\make_ico.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from PySide6.QtWidgets import QApplication  # noqa: E402
import icons  # noqa: E402

app = QApplication.instance() or QApplication([])

ico = ROOT / "app.ico"
sizes = icons.write_ico(ico)
print("ICO:", ico, ico.stat().st_size, "bytes, sizes", sizes)

prev = ROOT / "build" / "icon_preview.png"
prev.parent.mkdir(parents=True, exist_ok=True)
icons.app_pixmap(256).save(str(prev))
print("PNG:", prev)

sheet = ROOT / "build" / "toolbar_preview.png"
from PySide6.QtGui import QImage, QPainter, QColor, QFont  # noqa: E402
from PySide6.QtCore import QRectF, Qt  # noqa: E402

keys = list(icons._DRAWERS)
im = QImage(16 * 44, 2 * 44, QImage.Format.Format_ARGB32)
im.fill(QColor("#2B2B2B"))
p = QPainter(im)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setFont(QFont("Arial", 7))
p.setPen(QColor("#DDDDDD"))
for i, k in enumerate(keys):
    x, y = (i % 8) * 44, (i // 8) * 44
    p.drawPixmap(x + 6, y + 2, icons.tool_icon(k).pixmap(32, 32))
    p.drawText(QRectF(x, y + 34, 44, 10), Qt.AlignmentFlag.AlignCenter, k)
p.end()
im.save(str(sheet))
print("SHEET:", sheet, keys)
