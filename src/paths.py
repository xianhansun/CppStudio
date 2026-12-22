#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""项目路径与全局常量：源码版与 PyInstaller 打包版共用同一套定位规则。

打包版布局（分享包）：
    <安装根>/CppStudio.exe                 免依赖启动器（根目录）
    <安装根>/dist/CppStudio/CppStudio.exe  打包主程序（sys.executable）
    <安装根>/dist/CppStudio/_internal/     运行库
因此 frozen 时安装根 = sys.executable 的上三级目录；源码版取 src/ 的上级。
"""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
SRC_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = (Path(sys.executable).resolve().parent.parent.parent if FROZEN
                else SRC_DIR.parent)

SETTINGS_FILE = PROJECT_ROOT / "settings.json"
OUT_DIR = PROJECT_ROOT / "output"
THEMES_DIR = PROJECT_ROOT / "themes"
PLUGINS_DIR = PROJECT_ROOT / "plugins"
TESTS_DIR = PROJECT_ROOT / "tests"
FIXTURES_DIR = TESTS_DIR / "fixtures"

APP_NAME = "CppStudio"
APP_TITLE = "CppStudio"
EXE_NAME = "CppStudio.exe"


def project_root() -> Path:
    """返回安装根目录（兼容旧的 associations/syntax_theme 接口）。"""
    return PROJECT_ROOT


def fixture_path(*parts: str) -> Path:
    """测试夹具路径；分享包不含 tests/，调用方需自行判断是否存在。"""
    return FIXTURES_DIR.joinpath(*parts)
