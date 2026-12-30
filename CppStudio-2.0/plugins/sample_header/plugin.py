#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""示例插件：演示 PluginAPI 调用约定（register / unregister / add_action / 设置读写）。

启用方式：「插件 → 插件管理…」勾选本插件并点「应用」；启用后「插件」菜单出现
「示例：插入文件头注释」，点击即向当前编辑区开头插入注释。
"""
from PySide6.QtGui import QTextCursor


def register(api):
    """插件入口：由主程序在启用时调用一次。"""
    api.add_action(
        "示例：插入文件头注释",
        lambda: insert_header(api),
        tooltip="向当前文件开头插入一行示例注释（演示插件接口）",
    )


def unregister(api):
    """停用钩子：主程序禁用插件前调用；动作由主程序自动移除，此处无需手动清理。"""
    api.show_status("示例插件已停用", 3000)


def insert_header(api):
    editor = api.active_editor()
    if editor is None:
        api.show_status("示例插件：请先打开或新建一个文件", 5000)
        return
    doc = getattr(editor, "doc", None)
    filename = doc.path.name if doc is not None else "untitled.cpp"
    count = int(api.get_setting("run_count", 0)) + 1
    api.set_setting("run_count", count)
    cursor = editor.textCursor()
    cursor.beginEditBlock()
    cursor.movePosition(QTextCursor.MoveOperation.Start)
    cursor.insertText("// 示例插件插入（%s，第 %d 次）\n" % (filename, count))
    cursor.endEditBlock()
    api.show_status("示例插件已插入文件头注释（第 %d 次）" % count, 5000)
