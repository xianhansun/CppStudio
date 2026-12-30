#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""settings.json 的默认值、类型校验与原子写入。

所有来自磁盘的配置都视为不可信输入：通过 sanitize_settings() 归一化后再交给
界面使用，避免损坏/手改/旧版本配置导致启动崩溃或运行期 TypeError。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import applog
import scrollbars
import theme
from compiler_service import (CXX_PRESETS, CXX_STANDARDS, DEFAULT_CXX_STANDARD,
                              LANQIAO_STANDARD)
from plugins import PLUGIN_ID_RE

log = applog.get_logger("settings")
MAX_SETTINGS_BYTES = 2 * 1024 * 1024      # 正常配置仅几 KB，超大文件按损坏处理
MAX_PLUGIN_SETTING_KEY = 128

FONT_MIN, FONT_MAX = 8, 28
WINDOW_MIN_W, WINDOW_MIN_H = 640, 420
RUN_MODES = ("console", "panel")

# 新建文件可选模板（默认「空白」= 空文件，不套用任何初始内容）
NEW_FILE_TEMPLATES = {
    "空白": "",
    "基础 C++ 框架": "#include <iostream>\n\nint main() {\n    \n    return 0;\n}\n",
    "C 框架": "#include <stdio.h>\n\nint main(void) {\n    \n    return 0;\n}\n",
}

DEFAULT_SETTINGS = {
    "ui_theme": "暗色",
    "editor_scheme": theme.DEVCPP_DEFAULT,
    "font_family": "Consolas", "font_size": 11, "font_bold": False, "font_italic": False,
    "toolchain": "", "last_dir": "",
    # console：Dev-C++ 5.11 风格独立命令行窗口（可键盘输入、结束暂停）
    # panel  ：Unicode 输出面板（中文输出无乱码，用面板下方输入栏喂 stdin）
    "run_mode": "console", "cxx_standard": DEFAULT_CXX_STANDARD,
    # 蓝桥杯专用 = 严格 ISO C++11（Dev-C++ 5.11 官方环境，需 -std=c++11）
    "cxx_preset": "蓝桥杯专用",
    # 输出 / 调试 / 问题面板：打开文件时默认折叠，编译/运行/调试时自动展开
    "output_dock_visible": False,
    # 窗口位置/大小/最大化状态；None = 首次运行使用默认尺寸
    "window_geometry": None,
    # 新建文件模板：默认空白，不套用初始示例代码
    "new_file_template": "空白",
    # 滚动条显示规则：auto=溢出才显示 / always=始终显示（默认）/ hidden=隐藏
    "scrollbar_mode": scrollbars.DEFAULT_SCROLLBAR_MODE,
    # 保存时自动把 GBK 文件转为 UTF-8（无 BOM）；默认关闭，保持存量 GBK 行为不变
    "auto_utf8_on_save": False,
    # 插件开关：分类配置 {plugin_id: bool}；未配置时回退插件清单 default_enabled
    "plugins": {},
    # 插件私有设置：{plugin_id: {key: JSON 值}}，由 PluginAPI.set_setting 写入
    "plugin_settings": {},
}


def _clamp_int(value, default: int, lo: int, hi: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(lo, min(hi, n))


def _as_bool(value, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _as_str(value, default: str) -> str:
    return value if isinstance(value, str) else default


def _clean_text(value: str, max_len: int = 4096) -> str:
    """去掉控制字符（含 NUL/换行）并限制长度。

    Windows 路径含 NUL 时 Path.is_file()/is_dir() 会抛 ValueError，损坏或手改的
    settings.json 足以让程序在启动阶段崩溃，因此所有字符串配置先在此归一化。
    """
    cleaned = "".join(ch for ch in value if ord(ch) >= 32 and ord(ch) != 127)
    return cleaned[:max_len]


def _safe_isdir(value: str) -> bool:
    try:
        return Path(value).is_dir()
    except (OSError, ValueError):
        return False


def _plugin_setting_key_ok(key) -> bool:
    return (isinstance(key, str) and 0 < len(key) <= MAX_PLUGIN_SETTING_KEY
            and all(ord(ch) >= 32 and ord(ch) != 127 for ch in key))


def _sanitize_plugins(raw) -> dict:
    """插件开关只接受合法 id 与严格 bool，其余丢弃，避免损坏配置触发加载异常。"""
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items()
            if isinstance(k, str) and PLUGIN_ID_RE.match(k) and isinstance(v, bool)}


def _sanitize_plugin_settings(raw) -> dict:
    """插件私有设置只保留 {合法 id: {str: JSON 可序列化值}}。"""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for pid, data in raw.items():
        if not isinstance(pid, str) or not PLUGIN_ID_RE.match(pid) \
                or not isinstance(data, dict):
            continue
        clean = {}
        for key, value in data.items():
            if not _plugin_setting_key_ok(key):
                continue
            try:
                json.dumps(value, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError, OverflowError, RecursionError):
                continue
            clean[key] = value
        out[pid] = clean
    return out


def sanitize_settings(raw, project_root: Path) -> dict:
    """把任意 JSON 值归一化为完整、类型正确的配置字典。"""
    src = raw if isinstance(raw, dict) else {}
    d = DEFAULT_SETTINGS
    s = dict(d)
    s["ui_theme"] = src.get("ui_theme") if src.get("ui_theme") in theme.UI_THEMES \
        else d["ui_theme"]
    s["editor_scheme"] = theme.normalize_scheme(_as_str(src.get("editor_scheme"), ""))
    family = _clean_text(_as_str(src.get("font_family"), d["font_family"]), 128).strip()
    s["font_family"] = family or d["font_family"]
    s["font_size"] = _clamp_int(src.get("font_size"), d["font_size"], FONT_MIN, FONT_MAX)
    s["font_bold"] = _as_bool(src.get("font_bold"), d["font_bold"])
    s["font_italic"] = _as_bool(src.get("font_italic"), d["font_italic"])
    s["toolchain"] = _clean_text(_as_str(src.get("toolchain"), "")).strip()

    last_dir = _clean_text(_as_str(src.get("last_dir"), "")).strip()
    s["last_dir"] = last_dir if last_dir and _safe_isdir(last_dir) else str(project_root)

    run_mode = src.get("run_mode")
    s["run_mode"] = run_mode if run_mode in RUN_MODES else d["run_mode"]

    std = src.get("cxx_standard")
    s["cxx_standard"] = std if std in CXX_STANDARDS else DEFAULT_CXX_STANDARD
    preset = src.get("cxx_preset")
    if preset not in tuple(CXX_PRESETS) + ("自定义",):
        preset = "蓝桥杯专用" if s["cxx_standard"] == LANQIAO_STANDARD else "自定义"
    s["cxx_preset"] = preset

    s["output_dock_visible"] = _as_bool(src.get("output_dock_visible"),
                                        d["output_dock_visible"])
    geo = src.get("window_geometry")
    s["window_geometry"] = geo if isinstance(geo, dict) else None
    tpl = src.get("new_file_template")
    s["new_file_template"] = tpl if tpl in NEW_FILE_TEMPLATES else d["new_file_template"]
    mode = src.get("scrollbar_mode")
    s["scrollbar_mode"] = mode if mode in scrollbars.SCROLLBAR_MODES else d["scrollbar_mode"]
    s["auto_utf8_on_save"] = _as_bool(src.get("auto_utf8_on_save"),
                                      d["auto_utf8_on_save"])
    s["plugins"] = _sanitize_plugins(src.get("plugins"))
    s["plugin_settings"] = _sanitize_plugin_settings(src.get("plugin_settings"))
    return s


def read_settings_file(path: Path) -> dict:
    """读取 JSON 配置；文件缺失/损坏/非对象时返回空字典，不抛异常。"""
    if not path.is_file():
        return {}
    try:
        if path.stat().st_size > MAX_SETTINGS_BYTES:
            log.warning("配置文件过大，按损坏处理: %s", path)
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as ex:
        log.warning("读取配置失败，回落默认值: %s (%s)", path, ex)
        return {}
    if not isinstance(data, dict):
        log.warning("配置顶层不是对象，回落默认值: %s", path)
        return {}
    return data


def write_settings_atomic(path: Path, data: dict) -> None:
    """先写同目录临时文件再 os.replace，避免写入中断留下半截 settings.json。"""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise
