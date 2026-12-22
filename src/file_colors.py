#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""文件标签按扩展名着色的规则表与主题色阶（第一阶段：仅支持红 / 蓝两色）。

规则（唯一事实来源，按顺序匹配）：
1. 头文件扩展名 -> 红色（固定，且红色只允许用于头文件）；
2. 其它登记为「需要着色」的源文件扩展名 -> 蓝色；
3. 未登记扩展名（.txt / .md / .json / 无扩展名等）-> 不着色，沿用主题标签前景色，
   图标使用中性灰白文档图标，不参与红 / 蓝配色。
同一套映射同时用于软件内文件标签和 Windows 资源管理器文件图标（header.ico / source.ico）。
扩展名不区分大小写（.H / .HPP 与 .h / .hpp 等同）；多后缀文件按最后一个后缀判定
（如 a.tar.h 视为头文件，a.hpp.bak 不视为头文件）。

对外接口（v1 冻结，见 __all__；后续版本只增不改）：
- 规则：HEADER_EXTENSIONS / SOURCE_EXTENSIONS / EXTENSION_COLORS / color_kind()
- 软件内标签：TAB_TEXT_COLORS / TAB_ICON_COLORS / tab_text_color() / tab_icon_color()
- Windows 资源管理器图标：EXPLORER_ICON_FILES / EXPLORER_ICON_PALETTES /
  EXPLORER_ICON_COLORS / EXPLORER_GRADIENT_DARKEN / explorer_icon_palette() /
  explorer_icon_color()

维护方式：
- 增删头文件 / 源文件类型：只改 HEADER_EXTENSIONS / SOURCE_EXTENSIONS；
- 调整标签配色：只改 TAB_TEXT_COLORS（文字，按暗 / 亮主题与选中 / 未选中分档）
  与 TAB_ICON_COLORS（文件图标主体色，按暗 / 亮主题分档）；
- 调整资源管理器图标配色：只改 EXPLORER_ICON_PALETTES（底色 base、提示符 accent、
  圆点 dot；渐变暗端由 base 按 EXPLORER_GRADIENT_DARKEN 派生）与 EXPLORER_ICON_FILES；
- 模块导入时校验两张扩展名表不相交、红色只落在头文件扩展名上，配置错误直接报错。
"""
from __future__ import annotations

from pathlib import PurePath

RED = "red"
BLUE = "blue"

# 头文件扩展名：固定红色，禁止加入其它类别
HEADER_EXTENSIONS = frozenset({".h", ".hpp", ".hh", ".hxx", ".h++"})
# 其它需要着色的扩展名：蓝色
SOURCE_EXTENSIONS = frozenset({".c", ".cpp", ".cc", ".cxx"})

# 扩展名 -> 颜色类别 的显式映射表（由上面两张集合派生，供查询与自测核对）
EXTENSION_COLORS: dict[str, str] = {
    **{ext: RED for ext in sorted(HEADER_EXTENSIONS)},
    **{ext: BLUE for ext in sorted(SOURCE_EXTENSIONS)},
}

# 标签文字色：未选中态使用饱和红 / 蓝；选中态沿用主题的蓝色高亮底，
# 因此用同色系浅色阶（仍是红 / 蓝）保证对比度。
TAB_TEXT_COLORS = {
    "dark": {
        RED: {"normal": "#FF6B6B", "selected": "#FFD6D6"},
        BLUE: {"normal": "#4FC3F7", "selected": "#CFE8FF"},
    },
    "light": {
        RED: {"normal": "#C62828", "selected": "#FFE0E0"},
        BLUE: {"normal": "#1565C0", "selected": "#D8ECFF"},
    },
}

# 文件图标主体色（图标形式为「彩色文档 + 白色描边 + 白色字母 H / C」）：
# 比同主题文字色略深以托住白字；选中态图标自带白边，在蓝色高亮标签底上同样清晰，
# 因此不按选中态分档，只随暗 / 亮界面主题切换。
TAB_ICON_COLORS = {
    "dark": {RED: "#E53935", BLUE: "#1E88E5"},
    "light": {RED: "#C62828", BLUE: "#1565C0"},
}

# Windows 资源管理器文件图标（header.ico / source.ico）：
# 沿用应用图标的圆角 C++ 牌面造型，仅按类别换底色——头文件红、源文件蓝（应用图标原蓝）。
# 独立于软件界面主题，也与软件内标签图标（彩色文档 H/C）互不影响。
# 文件名约定：RED -> header.ico（头文件），BLUE -> source.ico（源文件），由 make_ico.py 导出、
# associations.py 写入 DefaultIcon；两处都从这里取文件名，禁止另行硬编码。
EXPLORER_ICON_FILES = {
    RED: "header.ico",
    BLUE: "source.ico",
}

# 各类别的完整调色板（v1 冻结配色，2026-12-22 确认）：
#   base   牌面底色（渐变亮端；暗端由 icons 侧按 EXPLORER_GRADIENT_DARKEN 派生）
#   accent 终端提示符条 / 三角
#   dot    右上角圆点
# 红色牌不引入蓝 / 青色像素，避免在资源管理器里与蓝色牌混淆。
EXPLORER_ICON_PALETTES = {
    RED: {"base": "#D64545", "accent": "#FFC9B8", "dot": "#FFE6DE"},
    BLUE: {"base": "#2E6EA8", "accent": "#3FC1C9", "dot": "#7FE3E8"},
}
# 牌面渐变暗端 = base.darker(EXPLORER_GRADIENT_DARKEN)（QColor.darker 的百分比参数）
EXPLORER_GRADIENT_DARKEN = 185

# 主体色（= 调色板 base），供校验与只需要主色的调用方使用
EXPLORER_ICON_COLORS = {kind: spec["base"] for kind, spec in EXPLORER_ICON_PALETTES.items()}


def _validate_rules() -> None:
    """启动时校验映射表；任何违反「红色只给头文件」的改动都会立即暴露。"""
    overlap = HEADER_EXTENSIONS & SOURCE_EXTENSIONS
    if overlap:
        raise RuntimeError("文件颜色规则冲突：头文件与源文件扩展名重叠: %s"
                           % sorted(overlap))
    non_header_red = [e for e, c in EXTENSION_COLORS.items()
                      if c == RED and e not in HEADER_EXTENSIONS]
    if non_header_red:
        raise RuntimeError("红色只能用于头文件扩展名: %s" % sorted(non_header_red))
    for ext in EXTENSION_COLORS:
        if not ext.startswith(".") or ext != ext.lower():
            raise RuntimeError("扩展名须为小写且以点开头: %r" % ext)
    for theme_key, palette in TAB_TEXT_COLORS.items():
        for kind in (RED, BLUE):
            for state in ("normal", "selected"):
                if not palette.get(kind, {}).get(state):
                    raise RuntimeError("缺少标签颜色: %s/%s/%s"
                                       % (theme_key, kind, state))
    for theme_key, palette in TAB_ICON_COLORS.items():
        for kind in (RED, BLUE):
            if not palette.get(kind):
                raise RuntimeError("缺少文件图标颜色: %s/%s" % (theme_key, kind))
    for kind in (RED, BLUE):
        spec = EXPLORER_ICON_PALETTES.get(kind)
        if not spec:
            raise RuntimeError("缺少资源管理器文件图标配色: %s" % kind)
        for key in ("base", "accent", "dot"):
            value = spec.get(key, "")
            if not (isinstance(value, str) and len(value) == 7 and value.startswith("#")):
                raise RuntimeError("资源管理器图标配色非法: %s/%s=%r" % (kind, key, value))
        name = EXPLORER_ICON_FILES.get(kind, "")
        if not name.lower().endswith(".ico"):
            raise RuntimeError("资源管理器图标文件名非法: %s=%r" % (kind, name))
    if not isinstance(EXPLORER_GRADIENT_DARKEN, int) or not 100 <= EXPLORER_GRADIENT_DARKEN <= 400:
        raise RuntimeError("渐变暗端系数非法: %r" % (EXPLORER_GRADIENT_DARKEN,))


_validate_rules()


def extension_of(path_or_name) -> str:
    """取小写扩展名（含点）；无扩展名返回 ""。支持 Path 或字符串。"""
    try:
        ext = PurePath(str(path_or_name)).suffix
    except (TypeError, ValueError):
        return ""
    return ext.lower() if ext else ""


def color_kind(path_or_name) -> str | None:
    """返回文件应使用的颜色类别（RED / BLUE / None=不着色）。

    头文件优先判定，且只有 HEADER_EXTENSIONS 能命中红色，
    从结构上保证红色永远不会应用到非头文件。
    """
    ext = extension_of(path_or_name)
    if ext in HEADER_EXTENSIONS:
        return RED
    if ext in SOURCE_EXTENSIONS:
        return BLUE
    return None


def tab_text_color(kind: str | None, *, dark: bool = False,
                   selected: bool = False) -> str | None:
    """把颜色类别映射为当前主题 / 选中状态下的标签文字色（#RRGGBB）；不着色返回 None。"""
    if kind not in (RED, BLUE):
        return None
    state = "selected" if selected else "normal"
    return TAB_TEXT_COLORS["dark" if dark else "light"][kind][state]


def tab_icon_color(kind: str | None, *, dark: bool = False) -> str | None:
    """把颜色类别映射为文件图标主体色（#RRGGBB）；未登记返回 None（中性灰白图标）。"""
    if kind not in (RED, BLUE):
        return None
    return TAB_ICON_COLORS["dark" if dark else "light"][kind]


def explorer_icon_color(kind: str | None) -> str | None:
    """Windows 资源管理器文件图标主体色（header.ico=红 / source.ico=蓝）；未登记返回 None。"""
    if kind not in (RED, BLUE):
        return None
    return EXPLORER_ICON_COLORS[kind]


def explorer_icon_palette(kind: str | None) -> dict[str, str] | None:
    """Windows 资源管理器文件图标的完整调色板副本（base / accent / dot）；未登记返回 None。

    返回副本，避免调用方改写冻结配色表。
    """
    if kind not in (RED, BLUE):
        return None
    return dict(EXPLORER_ICON_PALETTES[kind])


# 对外接口清单（v1 冻结）：后续版本只允许新增，不改名、不删除、不改语义。
__all__ = [
    "RED", "BLUE",
    "HEADER_EXTENSIONS", "SOURCE_EXTENSIONS", "EXTENSION_COLORS",
    "TAB_TEXT_COLORS", "TAB_ICON_COLORS",
    "EXPLORER_ICON_FILES", "EXPLORER_ICON_PALETTES", "EXPLORER_ICON_COLORS",
    "EXPLORER_GRADIENT_DARKEN",
    "extension_of", "color_kind",
    "tab_text_color", "tab_icon_color",
    "explorer_icon_color", "explorer_icon_palette",
]
