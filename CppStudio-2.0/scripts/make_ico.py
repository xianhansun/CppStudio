#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""导出根目录图标资源与预览图（图标/配色的唯一导出入口，v1 冻结）。

产物（相对工程根目录）：
- app.ico       应用主图标（启动器 / PyInstaller / 窗口）
- header.ico    资源管理器头文件图标（红色 C++ 牌，扩展名规则见 file_colors）
- source.ico    资源管理器源文件图标（蓝色 C++ 牌，与应用图标同配色）
- build/icon_preview.png / build/toolbar_preview.png   可选预览图

文件名来自 file_colors.EXPLORER_ICON_FILES，配色来自 file_colors.EXPLORER_ICON_PALETTES，
绘制与 ICO 封装来自 icons 的公开接口；本脚本不硬编码任何文件名或色值。

运行: .venv\\Scripts\\python.exe scripts\\make_ico.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from PySide6.QtWidgets import QApplication  # noqa: E402
import file_colors  # noqa: E402
import icons  # noqa: E402

app = QApplication.instance() or QApplication([])


def main() -> int:
    sizes = icons.write_app_ico(ROOT / "app.ico")
    print("ICO: app.ico", (ROOT / "app.ico").stat().st_size, "bytes, sizes", sizes)
    for kind, name in file_colors.EXPLORER_ICON_FILES.items():
        p = ROOT / name
        fsizes = icons.write_explorer_file_ico(p, kind)
        print("ICO: %s (%s) %d bytes, sizes %s" % (name, kind, p.stat().st_size, fsizes))

    prev = ROOT / "build" / "icon_preview.png"
    prev.parent.mkdir(parents=True, exist_ok=True)
    icons.app_pixmap(256).save(str(prev))
    print("PNG:", prev)

    from PySide6.QtGui import QImage, QPainter, QColor, QFont  # noqa: E402
    from PySide6.QtCore import QRectF, Qt  # noqa: E402

    keys = list(icons.TOOL_ICON_KEYS)
    sheet = ROOT / "build" / "toolbar_preview.png"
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
