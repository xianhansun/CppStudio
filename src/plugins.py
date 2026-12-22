#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开放插件接口：发现 / 注册 / 启用 / 禁用 / 插件 API 与设置存储。

目录约定（安装根目录下，源码版与打包版一致）::

    plugins/
      <插件目录>/
        plugin.json    清单（id / name / version / api_version / entry / description）
        plugin.py      入口：必须提供 register(api)，可选 unregister(api)

plugin.json 字段::

    {
      "id": "sample_header",            必填，仅字母数字 _ . -，1~64 位，全局唯一
      "name": "示例：插入文件头注释",    显示名（缺省回退 id）
      "version": "1.0.0",
      "api_version": "1",               必须等于 API_VERSION
      "entry": "plugin.py",             相对插件目录的 Python 入口，禁止越界
      "description": "…",
      "default_enabled": false          未在 settings.json 配置时是否默认启用
    }

生命周期：
- 启动时 discover() 读取所有清单登记到插件目录（注册），再按 settings["plugins"]
  的布尔配置启用；未配置时使用清单的 default_enabled；清单非法或 API 不兼容的
  条目只登记错误、永不加载；
- 启用 = 动态导入入口并调用 register(api)，插件通过 api.add_action() 把动作加进
  「插件」菜单；register 抛异常时回滚已登记动作，不影响其他插件与主程序；
- 禁用 = 调用可选 unregister(api)，移除该插件登记的全部 QAction 并卸载模块；
- 配置入口：界面「插件 → 插件管理…」；配置文件 settings.json::

      "plugins": {"sample_header": true},
      "plugin_settings": {"sample_header": {"run_count": 3}}

  插件私有设置通过 api.get_setting / api.set_setting 读写（必须可 JSON 序列化）。

接口调用约定（PluginAPI，api_version = "1"）：
- api.active_editor() -> CodeEditor | None：当前标签页编辑器；
- api.add_action(text, callback, tooltip="", shortcut="") -> QAction：向「插件」
  菜单追加动作，callback() 无参数；仅启用期间可调用；
- api.get_setting(key, default=None) / api.set_setting(key, value) -> bool；
- api.show_status(text, timeout=5000)：状态栏提示；
- api.open_file(path) -> bool：在主窗口打开文件；
- api.app_name / api.plugin_id / api.api_version / api.window：只读信息与主窗口。

安全说明：插件是运行在本进程内的本地 Python 代码，拥有与主程序相同权限；只放
置并启用可信插件。单条插件失败（清单损坏、入口不存在、register 抛异常、动作回调
抛异常）都会被隔离并记录错误，不会使主程序崩溃。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMessageBox

import applog
import paths

log = applog.get_logger("plugins")

API_VERSION = "1"
PLUGIN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
MANIFEST_NAME = "plugin.json"

# 可显示/可切换状态：registered/disabled/failed 允许启用重试；error/incompatible 不可启用
STATUS_LABELS = {
    "registered": "已注册",
    "disabled": "未启用",
    "enabled": "已启用",
    "failed": "启用失败",
    "error": "清单无效",
    "incompatible": "API 不兼容",
}


@dataclass
class PluginRecord:
    plugin_id: str
    name: str = ""
    version: str = ""
    description: str = ""
    api_version: str = API_VERSION
    entry: str = "plugin.py"
    default_enabled: bool = False
    path: Path | None = None
    manifest: dict = field(default_factory=dict)
    status: str = "registered"
    error: str = ""
    enabled: bool = False
    actions: list = field(default_factory=list)
    api: object = None
    module: object = None
    module_name: str = ""

    @property
    def display_name(self) -> str:
        return self.name or self.plugin_id

    @property
    def checkable(self) -> bool:
        """清单有效/API 兼容的插件可在管理界面勾选启用或禁用。"""
        return self.status not in ("error", "incompatible")


def _error_record(directory: Path, message: str, *, plugin_id: str | None = None,
                  name: str | None = None, status: str = "error",
                  manifest: dict | None = None) -> PluginRecord:
    return PluginRecord(plugin_id=plugin_id or ("dir:" + directory.name),
                        name=name or directory.name, path=directory,
                        manifest=manifest or {}, status=status, error=message)


def _read_manifest(directory: Path) -> PluginRecord:
    manifest_path = directory / MANIFEST_NAME
    if not manifest_path.is_file():
        return _error_record(directory, "缺少 %s" % MANIFEST_NAME)
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as ex:
        return _error_record(directory, "%s 无法解析: %s" % (MANIFEST_NAME, ex))
    if not isinstance(raw, dict):
        return _error_record(directory, "%s 顶层必须是对象" % MANIFEST_NAME)
    pid = raw.get("id")
    if not isinstance(pid, str) or not PLUGIN_ID_RE.match(pid):
        return _error_record(directory, "id 缺失或非法（仅允许字母/数字/下划线/点/连字符，1~64 位）",
                             manifest=raw)
    name = raw.get("name") if isinstance(raw.get("name"), str) and raw["name"].strip() \
        else pid
    version = raw.get("version") if isinstance(raw.get("version"), str) else ""
    description = raw.get("description") if isinstance(raw.get("description"), str) else ""
    api_version = raw.get("api_version", API_VERSION)
    api_version = str(api_version).strip() if isinstance(api_version, (str, int, float)) else ""
    default_enabled = raw.get("default_enabled") if isinstance(raw.get("default_enabled"), bool) \
        else False
    entry = raw.get("entry", "plugin.py")
    if not isinstance(entry, str) or not entry.strip():
        entry = "plugin.py"
    rec = PluginRecord(plugin_id=pid, name=name, version=version,
                       description=description, api_version=api_version,
                       entry=entry.strip(), default_enabled=default_enabled,
                       path=directory, manifest=raw, status="registered")
    if api_version != API_VERSION:
        rec.status = "incompatible"
        rec.error = "API 版本不兼容：需要 %s，清单声明 %s" % (API_VERSION, api_version or "空")
        return rec
    entry_path = (directory / rec.entry)
    try:
        resolved = entry_path.resolve()
        resolved.relative_to(directory.resolve())
    except (OSError, ValueError):
        rec.status = "error"
        rec.error = "entry 越出插件目录: %s" % rec.entry
        return rec
    if resolved.suffix.lower() != ".py":
        rec.status = "error"
        rec.error = "entry 必须是 .py 文件: %s" % rec.entry
        return rec
    if not resolved.is_file():
        rec.status = "error"
        rec.error = "入口文件不存在: %s" % rec.entry
        return rec
    return rec


def discover(plugins_dir: Path | str) -> list[PluginRecord]:
    """扫描插件目录并登记清单（不导入模块、不改配置）。损坏条目以错误记录保留。"""
    base = Path(plugins_dir)
    if not base.is_dir():
        return []
    records: list[PluginRecord] = []
    seen: set[str] = set()
    try:
        entries = sorted(base.iterdir(), key=lambda p: p.name.lower())
    except OSError as ex:
        log.warning("无法扫描插件目录 %s: %s", base, ex)
        return []
    for directory in entries:
        if not directory.is_dir() or directory.name.startswith((".", "__")):
            continue
        try:
            rec = _read_manifest(directory)
        except Exception as ex:        # 目录权限/编码等异常不应中断整个插件扫描
            log.warning("读取插件清单失败 %s: %s", directory, ex)
            rec = _error_record(directory, "读取清单异常: %s: %s" % (type(ex).__name__, ex))
        if rec.plugin_id in seen:
            rec = _error_record(directory, "插件 id 重复: %s" % rec.plugin_id,
                                manifest=rec.manifest)
        else:
            seen.add(rec.plugin_id)
        records.append(rec)
    return records


class PluginAPI:
    """传给插件 register(api) 的接口对象；只暴露白名单能力，不直接暴露管理器内部。"""

    def __init__(self, manager: "PluginManager", record: PluginRecord):
        self._manager = manager
        self._record = record
        self._active = False
        self.app_name = paths.APP_NAME
        self.api_version = API_VERSION
        self.plugin_id = record.plugin_id
        self.window = manager.window

    # ---- 只读宿主信息 ----
    def active_editor(self):
        """当前标签页的 CodeEditor；没有打开的文件时返回 None。"""
        return self.window.editor()

    def get_setting(self, key: str, default=None):
        """读取本插件私有设置（存于 settings.json 的 plugin_settings[plugin_id]）。"""
        store = self.window.settings.get("plugin_settings")
        data = store.get(self.plugin_id) if isinstance(store, dict) else None
        return data.get(key, default) if isinstance(data, dict) else default

    # ---- 主动能力 ----
    def add_action(self, text: str, callback, tooltip: str = "",
                   shortcut: str = "") -> QAction:
        """向「插件」菜单追加动作；text 为空或 callback 不可调用时抛 ValueError/TypeError。"""
        if not self._active:
            raise RuntimeError("插件当前未启用，不能注册动作")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("动作标题不能为空")
        if not callable(callback):
            raise TypeError("callback 必须可调用（无参函数）")
        return self._manager._add_plugin_action(
            self._record, text.strip(), callback,
            tooltip if isinstance(tooltip, str) else "",
            shortcut if isinstance(shortcut, str) else "")

    def set_setting(self, key: str, value) -> bool:
        """写入本插件私有设置；值必须可 JSON 序列化，写入后立即持久化配置。"""
        if not isinstance(key, str) or not key:
            raise ValueError("设置键必须是非空字符串")
        try:
            json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as ex:
            raise ValueError("插件设置值必须可 JSON 序列化: %s" % ex) from ex
        settings = self.window.settings
        store = settings.get("plugin_settings")
        if not isinstance(store, dict):
            store = {}
            settings["plugin_settings"] = store
        data = store.get(self.plugin_id)
        if not isinstance(data, dict):
            data = {}
            store[self.plugin_id] = data
        data[key] = value
        self._manager._persist()
        return True

    def show_status(self, text: str, timeout: int = 5000) -> None:
        """在状态栏显示提示（默认 5 秒）。"""
        try:
            self.window.statusBar().showMessage(str(text), int(timeout))
        except (TypeError, ValueError):
            self.window.statusBar().showMessage(str(text), 5000)

    def open_file(self, path) -> bool:
        """请求主窗口打开一个本地文件（走正常编码判定流程）。"""
        p = Path(path)
        if not p.is_file():
            return False
        return bool(self.window.open_file(p, ask=True))


class PluginManager:
    """负责插件发现、菜单动作托管、启用/禁用持久化与异常隔离。"""

    def __init__(self, window, plugins_dir: Path | str | None = None,
                 persist_callback=None, menu=None):
        self.window = window
        self.plugins_dir = Path(plugins_dir) if plugins_dir else paths.PLUGINS_DIR
        self.persist_callback = persist_callback
        self.menu = menu                 # 主窗口的「插件」QMenu（动态动作追加在这里）
        self.records: dict[str, PluginRecord] = {}
        self.order: list[str] = []

    # ---- 内部：持久化 / 清理 ----
    def _persist(self) -> None:
        if self.persist_callback is not None:
            try:
                self.persist_callback()
            except Exception as ex:    # 插件开关不能因配置写入失败而中断
                log.warning("插件配置持久化失败: %s: %s", type(ex).__name__, ex)

    def _preference(self, rec: PluginRecord) -> bool:
        """读取用户对某插件的启用偏好；未配置时回退清单的 default_enabled。"""
        prefs = self.window.settings.get("plugins")
        if isinstance(prefs, dict) and isinstance(prefs.get(rec.plugin_id), bool):
            return prefs[rec.plugin_id]
        return rec.default_enabled

    def _set_preference(self, plugin_id: str, enabled: bool) -> None:
        settings = self.window.settings
        prefs = settings.get("plugins")
        if not isinstance(prefs, dict):
            prefs = {}
            settings["plugins"] = prefs
        prefs[plugin_id] = bool(enabled)

    def _remove_actions(self, rec: PluginRecord) -> None:
        for action in list(rec.actions):
            try:
                if self.menu is not None:
                    self.menu.removeAction(action)
                action.setParent(None)
                action.deleteLater()
            except RuntimeError:
                pass                      # 底层 C++ 对象已销毁
        rec.actions = []

    @staticmethod
    def _drop_module(rec: PluginRecord) -> None:
        if rec.module_name:
            sys.modules.pop(rec.module_name, None)
        rec.module = None
        rec.module_name = ""

    # ---- 发现 / 加载 ----
    def discover(self) -> list[PluginRecord]:
        """重新读取清单覆盖内存中的目录（不自动启用）。"""
        recs = discover(self.plugins_dir)
        self.records = {}
        self.order = []
        for rec in recs:
            # 错误记录若与有效插件重名已被 discover() 改成 dir:<目录名>，不会冲突
            self.records[rec.plugin_id] = rec
            self.order.append(rec.plugin_id)
        return recs

    def load_enabled(self) -> list[dict]:
        """启动流程：扫描全部插件，按配置启用；单插件失败不抛出。"""
        for rec in list(self.records.values()):
            if rec.enabled or rec.module is not None:
                self._deactivate(rec)
        self.discover()
        for pid in self.order:
            rec = self.records[pid]
            if not rec.checkable:
                continue
            if self._preference(rec):
                self._activate(rec)
            else:
                rec.status = "disabled"
        return self.status()

    def reload_all(self) -> list[dict]:
        """关闭全部已加载插件后重新扫描并启用（对应「重新扫描插件」）。"""
        for rec in list(self.records.values()):
            if rec.enabled or rec.module is not None:
                self._deactivate(rec)
        self.records = {}
        self.order = []
        self.load_enabled()
        self._persist()
        return self.status()

    def _import_entry(self, rec: PluginRecord):
        source = (rec.path / rec.entry).resolve()
        digest = hashlib.md5(str(source).encode("utf-8")).hexdigest()[:8]
        safe_id = re.sub(r"[^0-9A-Za-z_]", "_", rec.plugin_id)
        module_name = "cppstudio_plugin_%s_%s" % (safe_id, digest)
        spec = importlib.util.spec_from_file_location(module_name, str(source))
        if spec is None or spec.loader is None:
            raise ImportError("无法创建模块规格: %s" % source)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        old_path = list(sys.path)
        # 允许入口导入同目录的辅助模块；退出后恢复 sys.path，避免污染全局导入路径
        sys.path.insert(0, str(rec.path))
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(module_name, None)
            raise
        finally:
            sys.path[:] = old_path
        if not callable(getattr(module, "register", None)):
            sys.modules.pop(module_name, None)
            raise ImportError("入口未定义可调用的 register(api)")
        rec.module_name = module_name
        return module

    def _activate(self, rec: PluginRecord) -> tuple[bool, str]:
        """加载入口并调用 register(api)；失败时完整回滚该插件已注册的动作。"""
        if rec.enabled:
            return True, ""
        if not rec.checkable:
            return False, rec.error or "插件清单无效"
        try:
            module = self._import_entry(rec)
        except Exception as ex:
            rec.status = "failed"
            rec.enabled = False
            rec.error = "加载失败: %s: %s" % (type(ex).__name__, ex)
            return False, rec.error
        api = PluginAPI(self, rec)
        rec.module, rec.api, rec.actions = module, api, []
        api._active = True
        try:
            module.register(api)
        except Exception as ex:
            api._active = False
            unregister = getattr(module, "unregister", None)
            if callable(unregister):
                try:
                    unregister(api)
                except Exception:
                    pass
            self._remove_actions(rec)
            self._drop_module(rec)
            rec.api = None
            rec.status = "failed"
            rec.enabled = False
            rec.error = "启用失败: %s: %s" % (type(ex).__name__, ex)
            return False, rec.error
        rec.enabled = True
        rec.status = "enabled"
        rec.error = ""
        return True, ""

    def _deactivate(self, rec: PluginRecord) -> None:
        """调用自定义 unregister（若存在）并移除动作、卸载模块。"""
        error = ""
        if rec.module is not None and rec.api is not None:
            unregister = getattr(rec.module, "unregister", None)
            if callable(unregister):
                try:
                    unregister(rec.api)
                except Exception as ex:
                    error = "停用清理异常: %s: %s" % (type(ex).__name__, ex)
            if rec.api is not None:
                rec.api._active = False
        self._remove_actions(rec)
        self._drop_module(rec)
        rec.api = None
        rec.enabled = False
        rec.status = "disabled"
        rec.error = error

    def _add_plugin_action(self, rec: PluginRecord, text: str, callback,
                           tooltip: str, shortcut: str) -> QAction:
        action = QAction(text, self.window)
        if tooltip:
            action.setToolTip(tooltip)
            action.setStatusTip(tooltip)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda _checked=False, c=callback, r=rec: self._invoke(r, c))
        if self.menu is not None:
            self.menu.addAction(action)
        rec.actions.append(action)
        return action

    def _invoke(self, rec: PluginRecord, callback) -> None:
        """插件动作回调统一入口：异常转成提示框，不让异常冒泡崩溃主事件循环。"""
        try:
            callback()
        except Exception as ex:
            message = "插件「%s」执行失败：%s: %s" % (rec.display_name, type(ex).__name__, ex)
            self.window.statusBar().showMessage(message, 8000)
            QMessageBox.warning(self.window, "插件错误", message)

    # ---- 对外设置 / 查询接口 ----
    def set_enabled(self, plugin_id: str, enabled: bool,
                    persist: bool = True) -> tuple[bool, str]:
        """启用或禁用单个插件；成功返回 (True, "")，失败返回 (False, 错误说明)。"""
        rec = self.records.get(plugin_id)
        if rec is None:
            return False, "未知插件: %s" % plugin_id
        if not rec.checkable:
            return False, rec.error or "插件清单无效"
        enabled = bool(enabled)
        if enabled:
            if rec.enabled:
                return True, ""
            ok, err = self._activate(rec)
            self._set_preference(plugin_id, ok)
            if persist:
                self._persist()
            return ok, err
        if rec.enabled or rec.module is not None:
            self._deactivate(rec)
        else:
            rec.status = "disabled"
            rec.error = ""
        self._set_preference(plugin_id, False)
        if persist:
            self._persist()
        return True, ""

    def apply_changes(self, desired: dict[str, bool],
                      persist: bool = True) -> list[str]:
        """批量应用「插件 id -> 是否启用」；只处理发生变化的条目并统一持久化。"""
        errors: list[str] = []
        changed = False
        for pid, want in desired.items():
            rec = self.records.get(pid)
            if rec is None or not rec.checkable:
                continue
            want = bool(want)
            if want == rec.enabled and want == self._preference(rec):
                continue
            ok, err = self.set_enabled(pid, want, persist=False)
            changed = True
            if not ok:
                errors.append("%s: %s" % (pid, err))
        if changed and persist:
            self._persist()
        return errors

    def status(self) -> list[dict]:
        """返回可直接 JSON 序列化的插件目录状态（管理界面 / 自检 / 诊断共用）。"""
        out = []
        for pid in self.order:
            rec = self.records.get(pid)
            if rec is None:
                continue
            out.append({
                "id": rec.plugin_id, "name": rec.display_name,
                "version": rec.version, "status": rec.status,
                "status_label": STATUS_LABELS.get(rec.status, rec.status),
                "enabled": rec.enabled, "checkable": rec.checkable,
                "error": rec.error, "description": rec.description,
                "default_enabled": rec.default_enabled,
                "actions": len(rec.actions),
                "path": str(rec.path) if rec.path else "",
            })
        return out

    def error_summary(self) -> str:
        """所有加载失败/无效插件的摘要（空字符串表示全部正常）。"""
        lines = []
        for item in self.status():
            if item["status"] in ("error", "incompatible", "failed") and item["error"]:
                lines.append("%s: %s" % (item["name"], item["error"]))
        return "\n".join(lines)
