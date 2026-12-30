# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：只打包 src/main_window.py 及其依赖（不含 tests/ 与自检夹具）。

路径一律相对脚本所在目录（SPECPATH），换盘符/目录后无需修改。
用法: .venv\\Scripts\\python.exe -m PyInstaller CppStudio.spec
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve()
SRC = ROOT / "src"

a = Analysis(
    [str(SRC / "main_window.py")],
    pathex=[str(SRC)],
    binaries=[(str(SRC / "cppstudio-runner.exe"), ".")],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtNetwork', 'PySide6.QtSql',
              'PySide6.QtCharts', 'PySide6.QtMultimedia', 'PySide6.QtTest'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CppStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[str(ROOT / 'app.ico')],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='CppStudio',
)
