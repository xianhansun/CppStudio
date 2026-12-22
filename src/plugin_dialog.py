#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""插件管理对话框：列出已注册插件、显示错误并用复选框启用/禁用。

界面入口：顶部菜单「插件 → 插件管理…」或功能栏「工具与帮助 → 插件管理…」。
勾选/取消后点「应用」才会加载或卸载对应插件并写入 settings.json 的 plugins；
「重新扫描」会重新读取 plugins/ 下全部 plugin.json（不改变已保存的启用偏好）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

import plugins as plugins_mod


class PluginManagerDialog(QDialog):
    def __init__(self, parent, manager: plugins_mod.PluginManager):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("插件管理")
        self.resize(820, 480)
        lay = QVBoxLayout(self)

        info = QLabel(
            "插件目录: %s\n"
            "启用/禁用：勾选后点击「应用」保存到 settings.json 的 plugins 字段。"
            "新增插件目录（含 plugin.json 与入口 .py）后点击「重新扫描」。\n"
            "插件为本地 Python 代码，请只启用可信插件。" % manager.plugins_dir)
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(info)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["启用", "插件 (ID)", "版本", "状态", "说明"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.setWordWrap(True)
        lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.btn_apply = QPushButton("应用")
        self.btn_reload = QPushButton("重新扫描")
        self.btn_dir = QPushButton("打开插件目录")
        self.btn_close = QPushButton("关闭")
        self.btn_apply.clicked.connect(self.apply_changes)
        self.btn_reload.clicked.connect(self.reload_plugins)
        self.btn_dir.clicked.connect(self.open_plugin_dir)
        self.btn_close.clicked.connect(self.accept)
        row.addWidget(self.btn_apply)
        row.addWidget(self.btn_reload)
        row.addWidget(self.btn_dir)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.refresh()

    # ---- 数据刷新 ----
    def refresh(self):
        """按 manager.status() 重建表格；保留当前勾选状态由 manager 配置决定。"""
        items = self.manager.status()
        self.table.setRowCount(len(items))
        for row, rec in enumerate(items):
            checkable = bool(rec.get("checkable"))
            chk = QTableWidgetItem("")
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if checkable:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            chk.setFlags(flags)
            chk.setData(Qt.ItemDataRole.UserRole, rec["id"])
            if checkable:
                chk.setCheckState(Qt.CheckState.Checked if rec.get("enabled")
                                  else Qt.CheckState.Unchecked)
                chk.setToolTip("勾选启用 / 取消禁用，点击「应用」生效")
            else:
                chk.setToolTip("清单无效或 API 不兼容，请修正 plugin.json 后重新扫描")
            self.table.setItem(row, 0, chk)

            name = rec["name"]
            pid = rec["id"]
            label = name if name == pid else "%s\n%s" % (name, pid)
            self.table.setItem(row, 1, QTableWidgetItem(label))
            self.table.setItem(row, 2, QTableWidgetItem(rec.get("version", "") or "-"))
            status_item = QTableWidgetItem(rec.get("status_label", rec.get("status", "")))
            if rec.get("error"):
                status_item.setForeground(Qt.GlobalColor.red)
            self.table.setItem(row, 3, status_item)

            note = rec.get("description", "") or ""
            if rec.get("error"):
                note = (note + "\n" if note else "") + "错误: " + rec["error"]
            note_item = QTableWidgetItem(note)
            note_item.setToolTip(note)
            self.table.setItem(row, 4, note_item)
        self.table.resizeRowsToContents()

    def checked_states(self) -> dict[str, bool]:
        """读取表格当前每个可勾选插件的勾选状态（id -> bool），供应用与自检使用。"""
        out: dict[str, bool] = {}
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is None or not (item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                continue
            pid = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(pid, str) and pid:
                out[pid] = item.checkState() == Qt.CheckState.Checked
        return out

    def set_checked(self, plugin_id: str, checked: bool) -> bool:
        """按插件 id 设置勾选状态（不立即应用）；供程序化操作与自检使用。"""
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 1)
            chk = self.table.item(row, 0)
            if chk is None or item is None:
                continue
            pid = chk.data(Qt.ItemDataRole.UserRole)
            if pid != plugin_id or not (chk.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                continue
            chk.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            return True
        return False

    # ---- 按钮动作 ----
    def _status(self, text: str, ms: int = 4000):
        """安全地在主窗口状态栏提示（主窗口对象销毁/不可用时静默忽略）。"""
        try:
            self.manager.window.statusBar().showMessage(text, ms)
        except (RuntimeError, AttributeError):
            pass

    def apply_changes(self):
        errors = self.manager.apply_changes(self.checked_states())
        self.refresh()
        if errors:
            QMessageBox.warning(self, "插件", "部分插件启用失败：\n\n" + "\n".join(errors))
        else:
            self._status("插件设置已应用", 4000)

    def reload_plugins(self):
        self.manager.reload_all()
        self.refresh()
        enabled = sum(1 for r in self.manager.records.values() if r.enabled)
        self._status("插件已重新扫描：共 %d 个，启用 %d 个" %
                     (len(self.manager.records), enabled), 5000)

    def open_plugin_dir(self):
        directory = self.manager.plugins_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as ex:
            QMessageBox.warning(self, "插件目录", "无法创建插件目录：\n%s\n%s" % (directory, ex))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            QMessageBox.information(self, "插件目录", "请手动打开目录：\n%s" % directory)
