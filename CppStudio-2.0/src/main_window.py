#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CppStudio —— C/C++ 单文件编译 / 运行 / 调试定位环境。

- 无「文件/工程」面板、无工程管理器入口（不做 .dev 工程、不做项目树）。
- 界面外壳暗色系；代码编辑区默认使用 Dev-C++ 5.11 默认配色（VCL 颜色常量）与
  SynEdit 风格语法高亮；另可选「深色主题」方案，由 themes/CppStudio_Dark.syntax
  提供（含样式自定义修改区域与导出栏，Ctrl+Shift+Y）。
- 工具栏为 16x16 小图标（参考 5.11 图标库），可归类功能聚合到「功能」下拉栏。
- 快捷键方案在菜单中标注，另有「帮助 → 快捷键一览」。
- 复用 MinGW64 / TDM-GCC 4.9.2 + gdb 7.8.1；不升级工具链、不改系统区域设置。
"""
from __future__ import annotations

import atexit
from file_storage import read_bytes, save_bytes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont,
                           QKeySequence, QTextCursor, QTextDocument)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDockWidget, QFileDialog,
                               QFontComboBox, QFormLayout, QHeaderView, QInputDialog,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QStatusBar, QTabWidget, QTableWidget,
                               QTableWidgetItem, QToolBar, QToolButton, QVBoxLayout,
                               QWidget)

import applog
import associations
import cli
import file_colors
import icons
import scrollbars
import theme
from plugin_dialog import PluginManagerDialog
from plugins import PluginManager
from style_dialog import StyleCustomDialog
from compiler_service import CXX_PRESETS, CXX_STANDARDS, CXX_STANDARD_LABELS, CompilerService
from debug_service import DebugService
from editor import CodeEditor
from encoding_service import (ENCODING_TARGETS, EncodingInfo, detect, decode_document,
                              encode_as, encode_document, gbk_outside_report,
                              normalize_lines, sha256, target_info)
from paths import (APP_NAME, APP_TITLE, EXE_NAME, OUT_DIR, PLUGINS_DIR,
                   PROJECT_ROOT, SETTINGS_FILE, SRC_DIR, FROZEN)
from settings_schema import (DEFAULT_SETTINGS, NEW_FILE_TEMPLATES, WINDOW_MIN_H,
                             WINDOW_MIN_W, read_settings_file, sanitize_settings,
                             write_settings_atomic)

log = applog.get_logger("main")

# 单实例路由：按安装目录派生独立掩码，避免不同绿色版互相抢占。
# 首个进程写 owner.json，后续进程把待打开的文件写成请求文件后立即退出，
# 由首个进程用 QTimer 轮询并合并到同一个窗口，杜绝桌面双击产生多个进程窗口。
INSTANCE_DIR = (Path(tempfile.gettempdir()) /
                ("CppStudio_" + hashlib.sha1(str(PROJECT_ROOT).encode("utf-8")).hexdigest()[:12]))
INSTANCE_OWNER = INSTANCE_DIR / "owner.json"
INSTANCE_REQUESTS = INSTANCE_DIR / "requests"


def _pid_alive(pid: int) -> bool:
    """判断 owner 进程是否仍存活。

    Windows 用 Win32 API（OpenProcess + GetExitCodeProcess）：GUI 程序调用 tasklist
    这类控制台子进程会闪一下黑框，而且 tasklist 本身要百毫秒级；Win32 API 无子进程、
    无窗口，更快。其他平台用 kill(0)。
    """
    if not pid:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
            k32.OpenProcess.restype = ctypes.c_void_p
            k32.GetExitCodeProcess.argtypes = (ctypes.c_void_p,
                                               ctypes.POINTER(ctypes.c_uint32))
            k32.GetExitCodeProcess.restype = ctypes.c_int
            k32.CloseHandle.argtypes = (ctypes.c_void_p,)
            k32.CloseHandle.restype = ctypes.c_int
            h = k32.OpenProcess(0x1000, 0, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = ctypes.c_uint32()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return False
                return code.value == 259          # STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        except (OSError, ValueError, AttributeError, TypeError):
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def acquire_instance(files: list[str] | None = None) -> bool:
    """首个进程认领实例返回 False；已有实例时投递文件请求并返回 True。

    无文件参数也会认领/复用：这样先开软件再双击文件，同样不会多开窗口。
    """
    files = [str(Path(f).resolve()) for f in (files or []) if f and Path(f).is_file()]
    for _ in range(3):
        try:
            INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
            INSTANCE_REQUESTS.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        if INSTANCE_OWNER.is_file():
            try:
                owner = json.loads(INSTANCE_OWNER.read_text(encoding="utf-8"))
                pid = int(owner.get("pid", 0))
            except (OSError, ValueError, TypeError):
                pid = 0
            if _pid_alive(pid):
                req = INSTANCE_REQUESTS / ("%d_%s.json" % (os.getpid(), uuid.uuid4().hex[:8]))
                tmp = req.with_suffix(".tmp")
                try:
                    tmp.write_text(json.dumps({"files": files}, ensure_ascii=False),
                                   encoding="utf-8")
                    tmp.replace(req)
                    return True
                except OSError:
                    return False
            try:
                INSTANCE_OWNER.unlink()
            except OSError:
                pass
        try:
            with INSTANCE_OWNER.open("x", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "started": time.time()}, f)
            atexit.register(release_instance)
            return False
        except FileExistsError:
            continue
        except OSError:
            return False
    return False


def release_instance():
    """进程退出时释放 owner 标记；仅本人可删，避免误删新实例。"""
    try:
        if INSTANCE_OWNER.is_file():
            owner = json.loads(INSTANCE_OWNER.read_text(encoding="utf-8"))
            if int(owner.get("pid", 0)) == os.getpid():
                INSTANCE_OWNER.unlink()
    except (OSError, ValueError, TypeError):
        pass

# 快捷键方案：覆盖新建/打开/保存/编译/运行/调试/停止/缩放/主题切换，全部在菜单中标注
SHORTCUTS = {
    "new": "Ctrl+N", "open": "Ctrl+O", "save": "Ctrl+S", "save_as": "Ctrl+Shift+S",
    "close": "Ctrl+W", "find": "Ctrl+F", "replace": "Ctrl+H", "comment": "Ctrl+/",
    "compile": "F9", "run": "F10", "compile_run": "F11", "run_console": "Ctrl+F10",
    "stop": "Ctrl+Break",
    "debug": "F5", "debug_stop": "Shift+F5", "breakpoint": "Ctrl+B",
    "step_over": "F8", "step_into": "F7",
    "zoom_in": "Ctrl++", "zoom_out": "Ctrl+-", "zoom_reset": "Ctrl+0",
    "toggle_theme": "Ctrl+Shift+T", "toggle_scheme": "Ctrl+Shift+E",
    "font": "Ctrl+Shift+F", "style_custom": "Ctrl+Shift+Y",
    "convert_utf8": "Ctrl+Shift+U",
}
SHORTCUT_LABELS = {
    "new": "新建", "open": "打开", "save": "保存", "save_as": "另存为",
    "close": "关闭标签", "find": "查找", "replace": "查找替换", "comment": "切换行注释",
    "compile": "编译", "run": "运行",
    "compile_run": "编译运行", "run_console": "在控制台窗口运行",
    "stop": "停止运行/调试", "debug": "开始/继续调试",
    "debug_stop": "停止调试", "breakpoint": "切换断点", "step_over": "单步跳过",
    "step_into": "单步进入", "zoom_in": "放大界面与文字", "zoom_out": "缩小界面与文字",
    "zoom_reset": "重置缩放", "toggle_theme": "切换界面主题",
    "toggle_scheme": "切换编辑器配色", "font": "文字样式选择",
    "style_custom": "样式自定义与导出",
    "convert_utf8": "当前文件转 UTF-8（无 BOM）",
}
# DEFAULT_SETTINGS / NEW_FILE_TEMPLATES 由 settings_schema 定义并在此模块导入，
# 旧代码中的 main_window.DEFAULT_SETTINGS / main_window.NEW_FILE_TEMPLATES 引用保持可用。

def capture_window_state(w: QMainWindow) -> dict:
    """读取当前窗口状态；最大化/最小化时用 normalGeometry 保存还原尺寸。"""
    maximized = bool(w.windowState() & Qt.WindowState.WindowMaximized)
    rect = w.normalGeometry() if (maximized or w.isMinimized()) else w.geometry()
    if not rect.isValid() or rect.width() < 1 or rect.height() < 1:
        rect = w.geometry()
    return {"x": rect.x(), "y": rect.y(), "width": rect.width(),
            "height": rect.height(), "maximized": maximized}


def apply_window_state(w: QMainWindow, state) -> bool:
    """恢复窗口状态；配置缺失/损坏/窗口已不在任何可用屏幕内时回落到默认尺寸。"""
    if not isinstance(state, dict):
        return False
    try:
        x, y = int(state["x"]), int(state["y"])
        width, height = int(state["width"]), int(state["height"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    width = max(WINDOW_MIN_W, min(width, 4096))
    height = max(WINDOW_MIN_H, min(height, 4096))
    rect = QRect(x, y, width, height)
    app = QApplication.instance()
    screens = [s.availableGeometry() for s in app.screens()] if app else []
    # 至少有一块可用屏幕与该矩形明显相交，避免换显示器/改分辨率后窗口跑到屏幕外
    if not any((g.intersected(rect).width() >= 120 and
                g.intersected(rect).height() >= 80) for g in screens):
        return False
    w.setGeometry(rect)
    if state.get("maximized"):
        w.setWindowState(w.windowState() | Qt.WindowState.WindowMaximized)
    return True


def resolve_toolchain(preferred: str = "") -> Path:
    cands = ([Path(preferred)] if preferred else []) + [
        PROJECT_ROOT / "toolchain" / "MinGW64" / "bin",
    ]
    for c in cands:
        if (c / "g++.exe").is_file():
            return c
    return cands[0]


def _apply_local_toolchain(s: dict) -> dict:
    """打包版必须自带工具链：本机存在 toolchain/MinGW64 时纠正越界/失效的旧路径。"""
    local = PROJECT_ROOT / "toolchain" / "MinGW64" / "bin"
    pref = s.get("toolchain", "")
    if (local / "g++.exe").is_file():
        inside = bool(pref) and str(Path(pref)).lower().startswith(str(PROJECT_ROOT).lower())
        if not inside or not (Path(pref) / "g++.exe").is_file():
            s["toolchain"] = str(local)
    s["toolchain"] = str(resolve_toolchain(s["toolchain"]))
    return s


def load_settings() -> dict:
    """读取并校验 settings.json；损坏/类型错误/旧版本字段自动回落默认值。"""
    raw = read_settings_file(SETTINGS_FILE)
    s = sanitize_settings(raw, PROJECT_ROOT)
    return _apply_local_toolchain(s)


def fresh_settings() -> dict:
    """出厂默认配置（不读磁盘），供自检 / CLI 隔离运行，避免污染用户配置。"""
    return _apply_local_toolchain(sanitize_settings({}, PROJECT_ROOT))


def save_settings(s: dict):
    """原子写入配置；只读目录/磁盘满等写入失败不阻断界面操作。"""
    try:
        write_settings_atomic(SETTINGS_FILE, s)
    except OSError as ex:
        # 只读安装目录/磁盘满：不阻断界面，但记入日志便于排查配置为何未保存
        log.warning("保存配置失败: %s (%s)", SETTINGS_FILE, ex)


def assoc_exe() -> Path:
    """优先用根目录的免依赖启动器（可透传命令行）；否则用打包版主程序。"""
    launcher = PROJECT_ROOT / EXE_NAME
    if launcher.is_file():
        return launcher
    return Path(sys.executable) if FROZEN else PROJECT_ROOT / "dist" / APP_NAME / EXE_NAME


@dataclass
class Document:
    path: Path
    info: EncodingInfo
    original_bytes: bytes
    original_text: str
    dirty: bool = False
    untitled: bool = False   # 新建未落盘文件：首次保存须弹出另存为让用户自选目录


class MainWindow(QMainWindow):
    def __init__(self, settings: dict | None = None, parent=None,
                 persist_window: bool = True, plugins_dir: Path | None = None):
        super().__init__(parent)
        self.settings = settings if settings is not None else load_settings()
        # 自检 / CLI 模式创建的窗口不写回窗口状态与配置，避免污染用户设置
        self.persist_window = persist_window
        self.setWindowTitle(APP_TITLE)
        self.setWindowIcon(icons.app_icon())
        self.resize(1120, 720)
        try:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass                      # 只读目录：编译时再由编译输出给出明确错误
        toolchain = Path(self.settings["toolchain"])
        self.service = CompilerService(toolchain, OUT_DIR)
        self.service.cxx_standard = self.settings["cxx_standard"]
        self.service.cxx_preset = self.settings["cxx_preset"]
        self.debug = DebugService(toolchain)
        self.service.output.connect(self.on_output)
        self.service.diagnostics.connect(self.on_diagnostics)
        self.service.finished.connect(self.on_finished)
        self.debug.output.connect(lambda t: self.append_output(self.out_debug, t))
        self.debug.line_changed.connect(self.on_debug_line)
        self.debug.variables.connect(self.on_variables)
        self.debug.state.connect(self.on_debug_state)
        self._launch_generation = 0
        self._pending_run = False
        self._pending_debug = False
        self._compile_dir: Path | None = None   # 最近一次编译源文件所在目录（解析相对诊断路径）
        self._built: dict[Path, Path] = {}
        self._compile_source: Path | None = None  # 最近一次编译的源文件（调试启动前校验标签仍在）
        self._build_ui()
        self._build_actions()
        # 插件目录可在测试中替换；配置只在 persist_window=True 的交互窗口落盘
        self._plugin_dlg = None
        self.plugin_manager = PluginManager(
            self, plugins_dir if plugins_dir is not None else PLUGINS_DIR,
            persist_callback=self._save_settings, menu=self.plugin_menu)
        self.plugin_manager.load_enabled()
        self.apply_theme()
        self._apply_scrollbar_mode()
        self.update_action_states()
        if persist_window:
            # 只有真正交互窗口接收外部文件请求；自检/CLI 窗口不参与单实例路由
            self._start_instance_watcher()
        # 构造完成后再覆盖默认的 1120x720，避免被中心部件/停靠面板的尺寸提示重置
        self.window_state_restored = apply_window_state(
            self, self.settings.get("window_geometry"))
        self.statusBar().showMessage("就绪 | 工具链 %s | 界面 %s | 编辑区 %s" %
                                     (toolchain.name, self.settings["ui_theme"],
                                      self.settings["editor_scheme"]), 10000)

    # ---------------- 界面 ----------------
    def _build_ui(self):
        # 单窗口 + 单一编辑区：所有文件以顶部标签切换，不新建窗口、不开并排视图。
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setIconSize(QSize(16, 16))
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.refresh_status)
        self.tabs.currentChanged.connect(lambda _i: self._apply_tab_colors())
        bar = self.tabs.tabBar()
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self.on_tab_context_menu)
        bar.tabMoved.connect(lambda *_: self._apply_tab_colors())
        self.setCentralWidget(self.tabs)

        self.out_compile = QPlainTextEdit()
        self.out_program = QPlainTextEdit()
        self.out_debug = QPlainTextEdit()
        for w in (self.out_compile, self.out_program, self.out_debug):
            w.setReadOnly(True)
            w.setMaximumBlockCount(4000)
            f = QFont(self.settings["font_family"], max(8, self.settings["font_size"] - 1))
            f.setStyleHint(QFont.StyleHint.Monospace)
            w.setFont(f)
        # 程序输出页 = 输出面板 + stdin 输入栏（解决 cin/scanf 类题目无法输入的问题）
        self.program_view = QWidget()
        pv = QVBoxLayout(self.program_view)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(3)
        pv.addWidget(self.out_program)
        bar = QWidget()
        hb = QHBoxLayout(bar)
        hb.setContentsMargins(2, 0, 2, 2)
        hb.setSpacing(4)
        hb.addWidget(QLabel("输入(stdin):"))
        self.in_line = QLineEdit()
        self.in_line.setPlaceholderText("程序运行时在此输入数据并回车发送给 cin / scanf；如 5 2 3")
        self.in_line.returnPressed.connect(self.send_input)
        self.in_line.setEnabled(False)
        hb.addWidget(self.in_line, 1)
        self.btn_send = QPushButton("发送")
        self.btn_send.setEnabled(False)
        self.btn_send.clicked.connect(self.send_input)
        hb.addWidget(self.btn_send)
        pv.addWidget(bar)
        self.problem_table = QTableWidget(0, 4)
        self.problem_table.setHorizontalHeaderLabels(["类型", "文件", "行:列", "说明"])
        self.problem_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.problem_table.cellDoubleClicked.connect(self.on_problem_double_click)
        self.var_table = QTableWidget(0, 2)
        self.var_table.setHorizontalHeaderLabels(["变量", "值"])
        self.var_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        bottom = QTabWidget()
        for w, name in ((self.out_compile, "编译输出"), (self.program_view, "程序输出"),
                        (self.out_debug, "调试输出"), (self.problem_table, "问题列表"),
                        (self.var_table, "局部变量")):
            bottom.addTab(w, name)
        self.bottom_tabs = bottom
        bottom.currentChanged.connect(lambda _i, tw=bottom: self._apply_plain_tab_colors(tw))
        self.out_dock = QDockWidget("输出 / 调试 / 问题", self)
        self.out_dock.setObjectName("OutputDock")
        self.out_dock.setWidget(bottom)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.out_dock)
        self.resizeDocks([self.out_dock], [210], Qt.Orientation.Vertical)
        # 默认折叠：把代码区完整让给编辑器；需要结果时由编译/运行/调试自动展开
        self.out_dock.setVisible(bool(self.settings.get("output_dock_visible", False)))

        self.lbl_encoding = QLabel("编码: -")
        self.lbl_bom = QLabel("BOM: -")
        self.lbl_eol = QLabel("换行: -")
        self.lbl_pos = QLabel("行:1 列:1")
        self.lbl_state = QLabel("缩放: 100%")
        sb = QStatusBar()
        for w in (self.lbl_encoding, self.lbl_bom, self.lbl_eol, self.lbl_pos, self.lbl_state):
            sb.addPermanentWidget(w)
        self.setStatusBar(sb)

    # ---------------- 单实例 / 标签复用 ----------------
    def find_editor(self, path: Path) -> tuple[int, CodeEditor | None]:
        """按绝对路径找已打开文档；重复打开时复用同一编辑器，不重载、不丢未保存内容。"""
        target = Path(path).resolve()
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            d = getattr(e, "doc", None)
            if d and not d.untitled and d.path.resolve() == target:
                return i, e
        return -1, None

    def _start_instance_watcher(self):
        self._instance_timer = QTimer(self)
        self._instance_timer.setInterval(250)
        self._instance_timer.timeout.connect(self._poll_instance_requests)
        self._instance_timer.start()

    def _poll_instance_requests(self):
        """接收后续双击/命令行进程投递的文件请求，合并进当前窗口。"""
        if not INSTANCE_REQUESTS.is_dir():
            return
        for req in sorted(INSTANCE_REQUESTS.glob("*.json")):
            try:
                data = json.loads(req.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeError):
                data = None
            try:
                req.unlink()
            except OSError:
                pass
            if not isinstance(data, dict):
                continue
            names = data.get("files", [])
            if not isinstance(names, list):
                continue
            # 无文件参数（用户再次启动程序）也要把已有窗口带到前台；
            # 带文件时必须至少成功打开一个才激活，避免无效请求抢焦点。
            activate = not names
            for name in names:
                if not isinstance(name, str) or not name:
                    continue
                p = Path(name)
                try:
                    if p.is_file() and self.open_file(p, ask=False):
                        activate = True
                except (OSError, ValueError):
                    continue              # 单个请求文件异常不影响其余文件
            if activate:
                if self.isMinimized():
                    self.showNormal()  # 最小化时先还原，避免对最大化窗口用 showNormal 取消最大化
                self.raise_()
                self.activateWindow()

    # ---------------- 动作 / 菜单 / 工具栏 ----------------
    def _build_actions(self):
        self.acts = {}

        def act(key, text, fn, checkable=False, tip=None):
            a = QAction(text, self)
            sc = SHORTCUTS.get(key)
            if sc:
                a.setShortcut(QKeySequence(sc))
            a.setIcon(icons.icon_for(key))
            a.setToolTip((tip or text) + ("  [%s]" % sc if sc else ""))
            a.setStatusTip((tip or text) + ("  [%s]" % sc if sc else ""))
            a.setCheckable(checkable)
            a.triggered.connect(fn)
            self.acts[key] = a
            return a

        self.a_new = act("new", "新建(&N)", self.new_file)
        self.a_open = act("open", "打开(&O)...", self.open_dialog)
        self.a_save = act("save", "保存(&S)", self.save_current)
        self.a_saveas = act("save_as", "另存为(&A)...", self.save_as)
        self.a_close = act("close", "关闭标签(&C)", lambda: self.close_tab(self.tabs.currentIndex()))
        a_exit = QAction("退出(&X)", self); a_exit.setShortcut(QKeySequence("Alt+F4"))
        a_exit.triggered.connect(self.close); self.acts["exit"] = a_exit
        self.a_undo = act("undo", "撤销(&U)", lambda: self.editor().undo() if self.editor() else None)
        self.a_redo = act("redo", "重做(&R)", lambda: self.editor().redo() if self.editor() else None)
        self.a_find = act("find", "查找(&F)", self.find_text)
        self.a_replace = act("replace", "查找替换(&H)...", self.find_replace_dialog)
        self.a_zoomin = act("zoom_in", "放大(&I)", lambda: self.apply_zoom(1))
        self.a_zoomout = act("zoom_out", "缩小(&O)", lambda: self.apply_zoom(-1))
        self.a_zoomreset = act("zoom_reset", "重置缩放(&0)", self.reset_zoom)
        a_tb = QAction("工具栏(&T)", self); a_tb.setCheckable(True); a_tb.setChecked(True)
        a_tb.triggered.connect(lambda on: self.toolbar.setVisible(on)); self.acts["toolbar"] = a_tb
        a_od = QAction("输出面板(&P)", self); a_od.setCheckable(True)
        a_od.setChecked(not self.out_dock.isHidden())
        a_od.triggered.connect(self.set_output_dock_visible); self.acts["outdock"] = a_od
        self.out_dock.visibilityChanged.connect(a_od.setChecked)
        self.a_comment = act("comment", "切换行注释(&/)", self.toggle_comment_current)
        self.a_compile = act("compile", "编译(&C)", self.compile_current)
        self.a_run = act("run", "运行(&R)", self.run_current)
        self.a_crun = act("compile_run", "编译运行(&o)", self.compile_and_run)
        self.a_console = act("run_console", "在控制台窗口运行(&W)...", self.run_in_console)
        self.a_stop = act("stop", "停止(&S)", self.stop_all)
        self.a_debug = act("debug", "开始/继续调试(&D)", self.debug_current)
        self.a_bp = act("breakpoint", "切换断点(&T)", self.toggle_breakpoint_current)
        self.a_step = act("step_over", "单步跳过(&N)", self.debug.step_over)
        self.a_stepin = act("step_into", "单步进入(&I)", self.debug.step_into)
        self.a_dbgstop = act("debug_stop", "停止调试(&X)", self.debug.stop)
        a_clr = QAction("清除所有断点(&C)", self)
        a_clr.triggered.connect(self.clear_breakpoints); self.acts["clearbp"] = a_clr
        self.a_font = act("font", "文字样式(&F)...", self.choose_font)
        self.a_theme = act("toggle_theme", "切换界面主题(&T)", self.cycle_ui_theme)
        self.a_scheme = act("toggle_scheme", "切换编辑器配色(&E)", self.cycle_editor_scheme)
        self.a_style = act("style_custom", "样式自定义与导出(&Y)...", self.style_custom_dialog)
        a_assoc = QAction("C/C++ 文件关联(&A)...", self)
        a_assoc.triggered.connect(self.file_associations); self.acts["assoc"] = a_assoc
        self.a_plugins = QAction("插件管理(&M)...", self)
        self.a_plugins.setToolTip("查看插件注册状态并勾选启用/禁用，保存到 settings.json")
        self.a_plugins.triggered.connect(self.plugin_manager_dialog)
        self.a_plugin_dir = QAction("打开插件目录(&O)", self)
        self.a_plugin_dir.triggered.connect(self.open_plugins_dir)
        self.a_plugin_reload = QAction("重新扫描插件(&R)", self)
        self.a_plugin_reload.triggered.connect(self.reload_plugins)
        self.a_info = act("info", "编码信息(&I)", self.show_encoding_info)
        # 编码转换：手动 GBK → UTF-8（含 BOM/GBK 目标）与「保存时自动转 UTF-8」设置
        self.a_convert_utf8 = act("convert_utf8", "当前文件转 UTF-8（无 BOM）(&U)",
                                  self.convert_current_to_utf8)
        self.a_convert_utf8_bom = QAction("当前文件转 UTF-8（带 BOM）(&B)", self)
        self.a_convert_utf8_bom.triggered.connect(
            lambda: self.convert_current_encoding("utf-8-bom"))
        self.a_convert_gbk = QAction("当前文件转 GBK/CP936(&G)", self)
        self.a_convert_gbk.triggered.connect(lambda: self.convert_current_encoding("gbk"))
        self.a_auto_utf8 = QAction("保存时自动将 GBK 转为 UTF-8（无 BOM）(&S)",
                                   self, checkable=True)
        self.a_auto_utf8.setChecked(bool(self.settings.get("auto_utf8_on_save", False)))
        self.a_auto_utf8.setToolTip("勾选后，保存 GBK 文件时自动改写为 UTF-8（无 BOM）；"
                                    "默认关闭，不影响未勾选时的字节保真保存")
        self.a_auto_utf8.triggered.connect(self.set_auto_utf8_on_save)
        self.a_convert_all = QAction("所有已打开 GBK 文件转 UTF-8（无 BOM）(&A)...", self)
        self.a_convert_all.triggered.connect(
            lambda: self.convert_all_open_to_utf8(confirm=True))
        a_tc = QAction("设置工具链(&S)...", self)
        a_tc.triggered.connect(self.edit_toolchain); self.acts["toolchain"] = a_tc
        a_std = QAction("C++ 标准(&C)...", self)
        a_std.triggered.connect(self.choose_cxx_standard); self.acts["cxx_standard"] = a_std
        a_keys = QAction("快捷键一览(&K)", self)
        a_keys.triggered.connect(self.show_shortcuts); self.acts["keys"] = a_keys
        a_tpl = QAction("新建文件模板(&N)...", self)
        a_tpl.triggered.connect(self.choose_template); self.acts["template"] = a_tpl
        a_about = QAction("关于(&A)...", self)
        a_about.triggered.connect(self.about); self.acts["about"] = a_about

        mb = self.menuBar()
        m = mb.addMenu("文件(&F)")
        for a in (self.a_new, self.a_open, self.a_save, self.a_saveas, self.a_close, a_exit): m.addAction(a)
        m = mb.addMenu("编辑(&E)")
        for a in (self.a_undo, self.a_redo): m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_comment)
        m = mb.addMenu("搜索(&S)")
        m.addAction(self.a_find)
        m.addAction(self.a_replace)
        m = mb.addMenu("视图(&V)")
        for a in (self.a_zoomin, self.a_zoomout, self.a_zoomreset): m.addAction(a)
        m.addSeparator()
        for a in (a_tb, a_od): m.addAction(a)
        # 滚动条显示规则：互斥勾选项，立即应用到编辑区与输出面板并写入 settings.json
        scroll_menu = m.addMenu("滚动条(&B)")
        self.scrollbar_actions = {}
        current_mode = self.settings.get("scrollbar_mode", scrollbars.DEFAULT_SCROLLBAR_MODE)
        for mode in scrollbars.SCROLLBAR_MODES:
            x = QAction(scrollbars.SCROLLBAR_MODE_LABELS[mode], self, checkable=True)
            x.setChecked(mode == current_mode)
            x.triggered.connect(lambda _checked=False, md=mode: self.set_scrollbar_mode(md))
            scroll_menu.addAction(x)
            self.scrollbar_actions[mode] = x
        m = mb.addMenu("运行(&R)")
        for a in (self.a_compile, self.a_run, self.a_crun, self.a_console, self.a_stop):
            m.addAction(a)
        m.addSeparator()
        # 运行方式：控制台窗口（5.11 习惯，可输入） ⇄ 输出面板（Unicode，输入栏喂 stdin）
        mode_menu = m.addMenu("运行方式(&M)")
        self.mode_actions = {}
        for key, text in (("console", "控制台窗口（5.11 风格，可输入 / 结束暂停）"),
                          ("panel", "输出面板（UTF-8 无乱码，用输入栏输入）")):
            x = QAction(text, self, checkable=True)
            x.setChecked(self.settings["run_mode"] == key)
            x.triggered.connect(lambda _c, k=key: self.set_run_mode(k))
            mode_menu.addAction(x); self.mode_actions[key] = x
        m = mb.addMenu("调试(&D)")
        for a in (self.a_debug, self.a_bp, self.a_step, self.a_stepin, self.a_dbgstop, a_clr): m.addAction(a)
        m = mb.addMenu("工具(&T)")
        for a in (self.a_font, self.a_theme, self.a_scheme, self.a_style): m.addAction(a)
        m.addSeparator()
        for a in (a_assoc, self.a_info): m.addAction(a)
        # 编码转换子菜单：自动转码设置（可勾选）+ 当前文件/批量手动转换
        enc_menu = m.addMenu("编码转换(&V)")
        self.encoding_menu = enc_menu
        enc_menu.addAction(self.a_auto_utf8)
        enc_menu.addSeparator()
        enc_menu.addAction(self.a_convert_utf8)
        enc_menu.addAction(self.a_convert_utf8_bom)
        enc_menu.addAction(self.a_convert_gbk)
        enc_menu.addSeparator()
        enc_menu.addAction(self.a_convert_all)
        for a in (a_tc, a_std, a_tpl): m.addAction(a)
        m = mb.addMenu("插件(&P)")
        self.plugin_menu = m
        m.addAction(self.a_plugins)
        m.addAction(self.a_plugin_dir)
        m.addAction(self.a_plugin_reload)
        m.addSeparator()                 # 启用插件通过 PluginAPI.add_action 追加在此之后
        m = mb.addMenu("帮助(&H)")
        for a in (a_keys, a_about): m.addAction(a)

        # 主题 / 配色子项（可勾选，明确当前状态）
        self.theme_actions, self.scheme_actions = {}, {}
        theme_menu = mb.addMenu("主题(&M)")
        for name in theme.UI_THEMES:
            x = QAction(name, self, checkable=True)
            x.setChecked(name == self.settings["ui_theme"])
            x.triggered.connect(lambda _c, n=name: self.set_ui_theme(n))
            theme_menu.addAction(x); self.theme_actions[name] = x
        theme_menu.addSeparator()
        for name in theme.EDITOR_SCHEMES:
            x = QAction("编辑区: " + name, self, checkable=True)
            x.setChecked(name == self.settings["editor_scheme"])
            x.triggered.connect(lambda _c, n=name: self.set_editor_scheme(n))
            theme_menu.addAction(x); self.scheme_actions[name] = x
        theme_menu.addSeparator()
        theme_menu.addAction(self.a_style)

        # 15x15 位图 / Icons 图标库风格：16x16 纯图标小按钮，不占用代码区高度
        tb = QToolBar("主工具栏"); tb.setObjectName("MainToolbar")
        tb.setIconSize(QSize(16, 16))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        tb.setMovable(False)
        self.toolbar = tb
        for a in (self.a_new, self.a_open, self.a_save):
            tb.addAction(a)
        tb.addSeparator()
        for a in (self.a_compile, self.a_run, self.a_crun, self.a_console, self.a_stop):
            tb.addAction(a)
        tb.addSeparator()
        for a in (self.a_debug, self.a_bp):
            tb.addAction(a)
        tb.addSeparator()
        # 「功能」栏：把可归类、可合并的功能选项聚合到一个下拉栏，菜单入口全部保留
        self.feature_menu = QMenu("功能", self)
        groups = (
            ("文件", "save", (self.a_new, self.a_open, self.a_save,
                               self.a_saveas, self.a_close)),
            ("运行", "run", (self.a_compile, self.a_run, self.a_crun, self.a_console,
                              self.a_stop)),
            ("调试", "debug", (self.a_debug, self.a_bp, self.a_step,
                               self.a_stepin, self.a_dbgstop, a_clr)),
            ("界面与主题", "theme", (self.a_zoomin, self.a_zoomout, self.a_zoomreset,
                                     self.a_font, self.a_theme, self.a_scheme,
                                     self.a_style, self.a_comment, a_tb, a_od)),
            ("工具与帮助", "assoc", (a_assoc, self.a_plugins, self.a_plugin_dir,
                                      self.a_plugin_reload, self.a_info,
                                      self.a_convert_utf8, self.a_convert_all,
                                      a_tc, a_std, a_tpl, a_keys, a_about)),
        )
        self.feature_groups = []
        for title, ico, group in groups:
            sub = QMenu(title, self)
            sub.setIcon(icons.tool_icon(ico))
            for a in group:
                sub.addAction(a)
            self.feature_menu.addMenu(sub)
            self.feature_groups.append((title, sub))
        btn = QToolButton(tb)
        btn.setIcon(icons.tool_icon("features"))
        btn.setIconSize(QSize(16, 16))
        btn.setText("功能")
        btn.setToolTip("功能栏：全部功能按类别聚合（文件 / 运行 / 调试 / 界面与主题 / 工具与帮助）")
        btn.setMenu(self.feature_menu)
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.feature_button = btn
        tb.addWidget(btn)
        self.addToolBar(tb)

    # ---------------- 主题 / 字体 / 缩放 ----------------
    def _save_settings(self):
        """仅交互主窗口写回配置；自检/CLI 窗口（persist_window=False）不落盘。"""
        if self.persist_window:
            save_settings(self.settings)

    def apply_theme(self):
        app = QApplication.instance()
        app.setPalette(theme.ui_palette(self.settings["ui_theme"]))
        scale = self.settings["font_size"] - DEFAULT_SETTINGS["font_size"]
        app.setStyleSheet(theme.ui_stylesheet(self.settings["ui_theme"], scale))
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            if isinstance(e, CodeEditor):
                e.apply_scheme(self.settings["editor_scheme"])
                e.set_editor_font(self.settings["font_family"], self.settings["font_size"],
                                  self.settings["font_bold"], self.settings["font_italic"])
                e.set_scrollbar_mode(self.settings.get("scrollbar_mode",
                                                       scrollbars.DEFAULT_SCROLLBAR_MODE))
        for w in (self.out_compile, self.out_program, self.out_debug):
            w.setStyleSheet(theme.output_stylesheet(self.settings["ui_theme"]))
            scrollbars.apply_to_plain_text_edit(
                w, self.settings.get("scrollbar_mode", scrollbars.DEFAULT_SCROLLBAR_MODE))
        self._apply_tab_colors()   # 主题切换后按暗/亮色阶刷新标签文字色
        self.lbl_state.setText("缩放: %d%%" % int(self.settings["font_size"] / 11 * 100))
        self._save_settings()

    def set_ui_theme(self, name):
        self.settings["ui_theme"] = name
        for n, a in self.theme_actions.items(): a.setChecked(n == name)
        self.apply_theme()
        self.statusBar().showMessage("界面主题: %s (Ctrl+Shift+T 切换；编辑区仍为 %s)" %
                                     (name, self.settings["editor_scheme"]), 8000)

    def cycle_ui_theme(self):
        i = theme.UI_THEMES.index(self.settings["ui_theme"])
        self.set_ui_theme(theme.UI_THEMES[(i + 1) % len(theme.UI_THEMES)])

    def set_editor_scheme(self, name):
        # 5.11 默认（白底）或 深色主题（由 themes/CppStudio_Dark.syntax 加载）
        name = theme.normalize_scheme(name)
        self.settings["editor_scheme"] = name
        for n, a in self.scheme_actions.items(): a.setChecked(n == name)
        self.apply_theme()
        self.statusBar().showMessage("编辑区配色: %s（Ctrl+Shift+E 切换；Ctrl+Shift+Y 自定义与导出）"
                                     % name, 8000)

    def cycle_editor_scheme(self):
        i = theme.EDITOR_SCHEMES.index(self.settings["editor_scheme"])
        self.set_editor_scheme(theme.EDITOR_SCHEMES[(i + 1) % len(theme.EDITOR_SCHEMES)])

    # ---------------- 滚动条显示规则 ----------------
    def _apply_scrollbar_mode(self):
        """把 settings["scrollbar_mode"] 同步到所有编辑区与输出面板。"""
        mode = self.settings.get("scrollbar_mode", scrollbars.DEFAULT_SCROLLBAR_MODE)
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            if isinstance(e, CodeEditor):
                e.set_scrollbar_mode(mode)
        for w in (self.out_compile, self.out_program, self.out_debug):
            scrollbars.apply_to_plain_text_edit(w, mode)

    def set_scrollbar_mode(self, mode: str):
        """切换滚动条显示规则（视图 → 滚动条），立即生效并持久化。"""
        if mode not in scrollbars.SCROLLBAR_MODES:
            return
        self.settings["scrollbar_mode"] = mode
        for md, action in getattr(self, "scrollbar_actions", {}).items():
            action.setChecked(md == mode)
        self._apply_scrollbar_mode()
        self._save_settings()
        self.statusBar().showMessage("滚动条: %s" % scrollbars.SCROLLBAR_MODE_LABELS[mode], 5000)

    def style_custom_dialog(self):
        dlg = StyleCustomDialog(self, on_apply=self.set_editor_scheme)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.show()
        return dlg

    def apply_zoom(self, steps: int):
        new = max(8, min(28, self.settings["font_size"] + steps))
        if new == self.settings["font_size"]:
            return
        self.settings["font_size"] = new
        self.apply_theme()
        self.statusBar().showMessage("缩放 %d%% (Ctrl+滚轮 / Ctrl++ / Ctrl+- / Ctrl+0)" %
                                     int(new / 11 * 100), 5000)

    def reset_zoom(self):
        self.settings["font_size"] = DEFAULT_SETTINGS["font_size"]
        self.apply_theme()

    def choose_font(self):
        dlg = QDialog(self); dlg.setWindowTitle("文字样式选择 (Ctrl+Shift+F)")
        lay = QFormLayout(dlg)
        fc = QFontComboBox(); fc.setCurrentFont(QFont(self.settings["font_family"]))
        sb = QSpinBox(); sb.setRange(8, 28); sb.setValue(self.settings["font_size"])
        cb = QCheckBox("粗体"); cb.setChecked(self.settings["font_bold"])
        ci = QCheckBox("斜体"); ci.setChecked(self.settings["font_italic"])
        prev = QLabel("示例: int 计数器 = 1; // 中文注释 AaBb 123")
        lay.addRow("字体:", fc); lay.addRow("字号:", sb)
        lay.addRow("", cb); lay.addRow("", ci); lay.addRow("预览:", prev)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); lay.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.settings.update(font_family=fc.currentFont().family(), font_size=sb.value(),
                                 font_bold=cb.isChecked(), font_italic=ci.isChecked())
            self.apply_theme()

    # ---------------- 文档 ----------------
    def editor(self) -> CodeEditor | None:
        return self.tabs.currentWidget() if hasattr(self, "tabs") else None

    def doc(self) -> Document | None:
        e = self.editor()
        return getattr(e, "doc", None) if e else None

    def _attach(self, e: CodeEditor, d: Document, text: str):
        e.doc = d
        e.setPlainText(text)
        e.saved_length = 1 if d.untitled else e.document().characterCount()
        e.zoom_requested.connect(self.apply_zoom)
        e.breakpoint_toggled.connect(lambda line, ed=e: self.toggle_breakpoint(ed, line))
        e.textChanged.connect(lambda: self.on_text_changed(e))
        e.cursorPositionChanged.connect(self.refresh_status)
        self.tabs.addTab(e, d.path.name)
        self.tabs.setCurrentWidget(e)
        self._apply_tab_colors()
        self.refresh_status()
        self.update_action_states()

    # ---------------- 文件标签颜色（按扩展名） ----------------
    def _apply_plain_tab_colors(self, tabs: QTabWidget):
        """普通标签（输出面板等）：未选中用主题前景色、选中用白色，与旧样式表一致。"""
        dark = self.settings.get("ui_theme", "暗色") == "暗色"
        fg = "#E6E6E6" if dark else "#202020"
        bar, cur = tabs.tabBar(), tabs.currentIndex()
        for i in range(tabs.count()):
            bar.setTabTextColor(i, QColor("#FFFFFF" if i == cur else fg))

    def _apply_tab_colors(self):
        """按扩展名刷新全部文件标签的图标与文字色（头文件红 / 其它登记源文件蓝 / 其余中性）。

        样式表不再固定 QTabBar 文字色，否则会覆盖 setTabTextColor 的逐标签颜色；
        选中态文字改用同色系浅色阶，保证在主题高亮底上仍然清晰；图标为白描边彩色文档，
        暗 / 亮主题各有一档主体色，未登记扩展名用灰白文档图标（不使用红 / 蓝）。
        每次切换标签、移动标签、主题变化、标签标题 / 路径变化后都会重新套用。
        """
        theme_name = self.settings.get("ui_theme", "暗色")
        dark = theme_name == "暗色"
        fallback = "#E6E6E6" if dark else "#202020"
        bar, cur = self.tabs.tabBar(), self.tabs.currentIndex()
        for i in range(self.tabs.count()):
            d = getattr(self.tabs.widget(i), "doc", None)
            kind = file_colors.color_kind(d.path) if d is not None else None
            selected = i == cur
            color = file_colors.tab_text_color(kind, dark=dark, selected=selected)
            if color is None:
                color = "#FFFFFF" if selected else fallback
            bar.setTabTextColor(i, QColor(color))
            bar.setTabIcon(i, icons.file_tab_icon(kind, dark=dark))
        if hasattr(self, "bottom_tabs"):
            self._apply_plain_tab_colors(self.bottom_tabs)

    def _set_tab_title(self, e: CodeEditor, d: Document):
        """更新标签文字（文件名 + 未保存星号），并同步按扩展名决定的标签颜色。"""
        idx = self.tabs.indexOf(e)
        if idx >= 0:
            self.tabs.setTabText(idx, d.path.name + (" *" if d.dirty else ""))
            self._apply_tab_colors()

    def template_text(self) -> str:
        """按设置取新建文件内容；默认「空白」，不套用初始模板。"""
        name = self.settings.get("new_file_template", "空白")
        return NEW_FILE_TEMPLATES.get(name, "")

    def choose_template(self):
        """工具菜单：选择新建文件模板（默认空白）。"""
        names = list(NEW_FILE_TEMPLATES)
        cur = self.settings.get("new_file_template", "空白")
        choice, ok = QInputDialog.getItem(self, "新建文件模板", "新建文件时填入:",
                                          names, names.index(cur) if cur in names else 0, False)
        if not ok: return
        self.settings["new_file_template"] = choice
        self._save_settings()
        self.statusBar().showMessage("新建文件模板: %s（下次新建生效）" % choice, 6000)

    def new_file(self):
        e = CodeEditor(scheme_name=self.settings["editor_scheme"],
                       font_family=self.settings["font_family"], font_size=self.settings["font_size"])
        e.set_scrollbar_mode(self.settings.get("scrollbar_mode",
                                               scrollbars.DEFAULT_SCROLLBAR_MODE))
        # 新建文件为「未命名」：路径仅为占位，首次保存必须弹另存为让用户自选目录，
        # 不直接写到项目根目录的 untitled.cpp（避免覆盖与无法选地址）。
        text = self.template_text()
        d = Document(PROJECT_ROOT / "untitled.cpp",
                     EncodingInfo("UTF-8", "utf-8", b"", "无", "CRLF", True, "High", "新建文件"),
                     b"", "", False, untitled=True)
        self._attach(e, d, text)
        # 空白模板不标脏（未产生任何改动）；非空模板沿用既有「待保存」状态
        e.doc.dirty = bool(text)
        if text:
            self._set_tab_title(e, d)

    def ask_encoding(self, path: Path, info: EncodingInfo) -> EncodingInfo | None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("编码歧义 - 需要确认")
        if info.mixed:
            # 混合编码 / 含非法字节：提供「逐段识别」而非只能整篇选 GBK 或 UTF-8。
            # 选逐段识别时保留 mixed=True，打开与转换都走逐段解码，中文均可正常显示。
            box.setText("文件：%s\n\n判定：%s（置信度 %s）\n%s\n行尾：%s\n\n"
                        "文件同时含 UTF-8 与 GBK 字节序列（或个别无法识别字节）。\n"
                        "推荐逐段识别：UTF-8 段按 UTF-8、GBK 段按 GBK 解码，打开后中文正常显示，"
                        "之后可用「工具 → 编码转换」统一为 UTF-8。" %
                        (path.name, info.encoding, info.confidence, info.note or "-",
                         info.line_ending))
            b_hybrid = box.addButton("按混合编码逐段识别打开（推荐）",
                                     QMessageBox.ButtonRole.AcceptRole)
            b_gbk = box.addButton("全部按 GBK/CP936 打开", QMessageBox.ButtonRole.ActionRole)
            b_utf8 = box.addButton("全部按 UTF-8 打开", QMessageBox.ButtonRole.ActionRole)
            b_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(b_hybrid)
            box.exec()
            clicked = box.clickedButton()
            if clicked is None or clicked is b_cancel:
                return None
            if clicked is b_hybrid:
                return replace(info, confidence="Medium",
                               note="用户确认按混合编码逐段识别打开")
            codec = "utf-8" if clicked is b_utf8 else "gbk"
            return replace(info, encoding="UTF-8" if codec == "utf-8" else "GBK/CP936(ANSI)",
                           codec=codec, confidence="Medium", mixed=False,
                           replace_count=0,
                           note="用户确认全部按 %s 打开" % ("UTF-8" if codec == "utf-8" else "GBK"))
        box.setText("文件：%s\n\n判定：%s（置信度 %s）\n%s\n行尾：%s\n\n"
                    "为保持存量 GBK 文件读取行为不变，默认按 GBK/CP936 打开。" %
                    (path.name, info.encoding, info.confidence, info.note or "-", info.line_ending))
        b_gbk = box.addButton("按 GBK/CP936 打开（存量优先）", QMessageBox.ButtonRole.AcceptRole)
        b_utf8 = box.addButton("按 UTF-8 打开", QMessageBox.ButtonRole.AcceptRole)
        b_cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_gbk); box.exec()
        clicked = box.clickedButton()
        if clicked is None or clicked is b_cancel:
            return None            # 直接关窗口（X / Esc）时 clickedButton 可能为 None
        codec = "utf-8" if clicked is b_utf8 else "gbk"
        return replace(info, encoding="UTF-8" if codec == "utf-8" else "GBK/CP936(ANSI)",
                       codec=codec, confidence="Medium", mixed=False,
                       note="用户确认按 %s 打开" % ("UTF-8" if codec == "utf-8" else "GBK"),
                       replace_count=0)

    def open_file(self, path: Path, ask: bool = True, collapse: bool = True) -> bool:
        path = Path(path)
        # 重复打开同一文件：只切到已有标签，绝不重载或新建标签/窗口，
        # 因而未保存的改动不会丢失。
        idx, existing = self.find_editor(path)
        if existing is not None:
            self.tabs.setCurrentIndex(idx)
            existing.setFocus()
            if collapse:
                self.collapse_output_on_open()
            self.settings["last_dir"] = str(path.parent)
            self.statusBar().showMessage("已定位到已打开的文件: %s（内容保持不变）" % path.name, 5000)
            return True
        try:
            data = read_bytes(path)
        except OSError as ex:
            log.warning("打开文件失败: %s (%s)", path, ex)
            if ask:
                QMessageBox.critical(self, "打开失败", "%s\n%s" % (path, ex))
            else:
                # 单实例请求/问题列表跳转等后台路径：只写状态栏，不弹模态框打断当前操作
                self.statusBar().showMessage("打开失败: %s（%s）" % (path.name, ex), 8000)
            return False
        info = detect(data)
        if info.needs_confirm and ask:
            chosen = self.ask_encoding(path, info)
            if chosen is None: return False
            info = chosen
        text, info = decode_document(data, info)
        # 所有文件都进同一个编辑区的顶部标签，只用标签切换，不再开第二个视图/窗口。
        e = CodeEditor(scheme_name=self.settings["editor_scheme"],
                       font_family=self.settings["font_family"], font_size=self.settings["font_size"])
        e.set_scrollbar_mode(self.settings.get("scrollbar_mode",
                                               scrollbars.DEFAULT_SCROLLBAR_MODE))
        self._attach(e, Document(path, info, data, text, False), text)
        if collapse:
            self.collapse_output_on_open()
        self.settings["last_dir"] = str(path.parent)
        if info.mixed:
            self.statusBar().showMessage(
                "混合编码：已按段识别显示（UTF-8/GBK 各自解码，无法识别字节 %d 个）；"
                "可用「工具 → 编码转换」统一为 UTF-8" % info.replace_count, 12000)
        elif info.replace_count:
            self.statusBar().showMessage("注意: %s（替换符 %d 个），未写盘/未转码" %
                                         (info.note, info.replace_count), 10000)
        return True

    def open_dialog(self):
        p, _ = QFileDialog.getOpenFileName(self, "打开源文件", self.settings["last_dir"],
                                           "C/C++ 源文件 (*.c *.cpp *.cc *.cxx *.h *.hpp *.txt);;所有文件 (*)")
        if p: self.open_file(Path(p))

    # ---------------- 编辑增强 / 输出面板折叠 ----------------
    def toggle_comment_current(self):
        e = self.editor()
        if e:
            e.toggle_comment()

    def set_output_dock_visible(self, on: bool):
        """手动展开/关闭（视图菜单、功能栏、面板 X 三条入口统一走这里）。"""
        self.out_dock.setVisible(bool(on))
        self.acts["outdock"].setChecked(bool(on))

    def show_output_dock(self):
        """编译/运行/调试产生结果时自动展开，并同步视图菜单勾选状态。"""
        self.out_dock.setVisible(True)
        self.acts["outdock"].setChecked(True)

    def collapse_output_on_open(self):
        """文件打开时默认折叠输出区；有编译/运行/调试进程时不打断正在看的输出。"""
        busy = (self.service.busy or self.service.console_running
                or self.debug.active)
        if not busy:
            self.out_dock.setVisible(False)
            self.acts["outdock"].setChecked(False)

    def on_text_changed(self, e: CodeEditor):
        d: Document = e.doc
        dirty = (e.document().characterCount() != e.saved_length or
                 normalize_lines(e.toPlainText()) != d.original_text)
        if d.dirty != dirty:
            d.dirty = dirty
            self._set_tab_title(e, d)
        self.refresh_status()

    def _write_doc_bytes(self, d: Document, out: bytes) -> bool:
        try:
            d.path.parent.mkdir(parents=True, exist_ok=True)
            save_bytes(d.path, d.original_bytes, out)
        except OSError as ex:
            QMessageBox.critical(self, "保存失败", f"{d.path}\n{ex}")
            return False
        return True

    def _auto_utf8_target(self, d: Document, force: bool) -> str | None:
        """保存时自动转码目标：仅当勾选 auto_utf8_on_save 且源为 GBK 系文档时返回 utf-8。

        混合编码文件经逐段解码后文本已正确，无替换符时同样可安全统一为 UTF-8；
        含无法识别字节（replace_count > 0）时不自动转，避免静默丢失。
        force=True（另存为选定的编码）时不干预，保证用户显式选择的 GBK 不被改写。
        """
        if force or not self.settings.get("auto_utf8_on_save", False):
            return None
        if d.info.codec != "gbk" or d.info.replace_count > 0:
            return None
        return "utf-8"

    def save_current(self, force=False) -> bool:
        e, d = self.editor(), self.doc()
        if not e or not d: return False
        if d.untitled:
            # 新建文件首次保存：强制走「另存为」，由用户自行选择保存目录与文件名
            return self.save_as()
        text = normalize_lines(e.toPlainText())
        auto_target = self._auto_utf8_target(d, force)
        if (not d.dirty and not force and d.path.is_file() and auto_target is None):
            self.statusBar().showMessage("未修改：不写盘，保持字节级保真 (sha256 %s)" %
                                         sha256(d.original_bytes)[:12], 6000)
            return True
        old_info = d.info
        try:
            if auto_target is not None:
                out = encode_as(text, target_info(auto_target, d.info))
            else:
                out = encode_document(text, d.info, d.original_bytes, d.original_text)
        except UnicodeEncodeError as ex:
            QMessageBox.critical(self, "无法保存", f"{d.info.encoding} 无法表示字符 "
                                 f"{ex.object[ex.start]!r}。请另存为 UTF-8。")
            return False
        if not self._write_doc_bytes(d, out):
            return False
        if auto_target is not None:
            d.info = target_info(auto_target, d.info)
        elif d.info.mixed:
            # 混合编码编辑后按原主编码（codec）统一写回，文件已是单一编码：重新探测元数据，
            # 避免状态栏与后续转换仍把它当混合编码。未修改强制保存时 out 为原始字节，
            # detect 仍会返回混合编码，元数据保持正确。
            d.info = detect(out)
        d.original_bytes, d.original_text, d.dirty = out, text, False
        e.saved_length = e.document().characterCount()
        self._set_tab_title(e, d)
        if auto_target is not None and old_info.codec != d.info.codec:
            msg = "已保存并转为 UTF-8（无 BOM）: %s | sha256 %s" % (
                d.path.name, sha256(out)[:12])
        else:
            msg = "已保存 %s | %s | BOM %s | %s | sha256 %s" % (
                d.path.name, d.info.encoding, d.info.bom_name,
                d.info.line_ending, sha256(out)[:12])
        self.statusBar().showMessage(msg, 8000)
        self.refresh_status(); return True

    def save_as(self):
        e, d = self.editor(), self.doc()
        if not e or not d: return False
        # 初始目录用上次使用目录，未命名文件不拿项目根占位路径当默认值
        start = (self.settings.get("last_dir") or str(PROJECT_ROOT)) if d.untitled else str(d.path)
        p, _ = QFileDialog.getSaveFileName(self, "另存为", start,
                                           "C/C++ 源文件 (*.c *.cpp *.cc *.cxx *.h *.hpp);;所有文件 (*)")
        if not p: return False
        new_path = Path(p)
        if not d.untitled and new_path.absolute() == d.path.absolute():
            snapshot = d.original_bytes
        else:
            if self.find_editor(new_path)[1] is not None:
                QMessageBox.critical(self, "无法另存为", "目标文件已在另一个标签中打开。")
                return False
            try:
                snapshot = read_bytes(new_path)
            except FileNotFoundError:
                snapshot = None
            except OSError as ex:
                QMessageBox.critical(self, "无法读取目标文件", str(ex))
                return False
        choice, ok = QInputDialog.getItem(self, "选择保存编码", "编码:",
                                          ["UTF-8 无 BOM", "UTF-8 带 BOM", "GBK/CP936"], 0, False)
        if not ok: return False
        from encoding_service import BOM_UTF8
        if choice == "UTF-8 带 BOM":
            info = replace(d.info, encoding="UTF-8", codec="utf-8", bom=BOM_UTF8,
                           bom_name="UTF-8 BOM", confidence="High", note="",
                           mixed=False, replace_count=0)
        elif choice == "GBK/CP936":
            info = replace(d.info, encoding="GBK/CP936(ANSI)", codec="gbk", bom=b"",
                           bom_name="无", confidence="High", note="",
                           mixed=False, replace_count=0)
        else:
            info = replace(d.info, encoding="UTF-8", codec="utf-8", bom=b"",
                           bom_name="无", confidence="High", note="",
                           mixed=False, replace_count=0)
        old_state = (d.path, d.info, d.original_bytes, d.original_text, d.dirty, d.untitled)
        d.path, d.info, d.original_bytes, d.original_text = new_path, info, snapshot, None
        d.dirty, d.untitled = True, False
        ok_saved = self.save_current(force=True)
        if not ok_saved:
            # 写盘失败：回滚文档元数据，保留未命名/原路径与未保存状态
            (d.path, d.info, d.original_bytes, d.original_text,
             d.dirty, d.untitled) = old_state
            self._set_tab_title(e, d)
            return False
        self.settings["last_dir"] = str(new_path.parent)
        self._save_settings()
        self._set_tab_title(e, d)
        return True

    # ---------------- 文件标签栏右键 ----------------
    def build_tab_context_menu(self, idx: int) -> QMenu | None:
        """构造第 idx 个文件标签的右键菜单（不弹出），便于自检直接检查。"""
        if idx < 0 or idx >= self.tabs.count():
            return None
        w = self.tabs.widget(idx)
        d = getattr(w, "doc", None)
        menu = QMenu(self)
        path = d.path if d else None
        # 未命名文件即使占位路径恰好存在也不算落盘，避免右键定位到错误的占位文件
        exists = bool(d and not d.untitled and path and path.is_file())
        act = menu.addAction("在资源管理器中打开所在文件夹")
        act.setEnabled(exists)
        if d and not exists:
            tip = menu.addAction("（文件尚未保存到磁盘）")
            tip.setEnabled(False)
        act.triggered.connect(lambda checked=False, p=path: self.reveal_in_folder(p))
        return menu

    def on_tab_context_menu(self, pos):
        """在文件标签上右键：显示「在资源管理器中打开所在文件夹」。"""
        bar = self.tabs.tabBar()
        idx = bar.tabAt(pos)
        if idx < 0:
            return                      # 点在标签栏空白处不弹菜单
        menu = self.build_tab_context_menu(idx)
        if menu is not None:
            menu.exec(bar.mapToGlobal(pos))

    @staticmethod
    def reveal_in_folder(path: Path):
        """在 Windows 资源管理器中打开文件夹并选中该文件；其他平台打开所在目录。"""
        if not path:
            return
        try:
            p = Path(path)
            folder = str(p.parent)
            if sys.platform == "win32":
                # explorer 要求 /select, 与带引号的路径作为同一条命令行传递，
                # 用单字符串交给 CreateProcess（不经过 shell），空格/中文/& 都安全。
                subprocess.Popen('explorer /select,"%s"' % p, close_fds=True)
            else:
                subprocess.Popen(["xdg-open", folder], close_fds=True)
        except (OSError, ValueError) as ex:
            log.warning("在资源管理器中定位失败: %s (%s)", path, ex)
            QMessageBox.warning(None, "打开文件夹失败", str(ex))

    def close_tab(self, idx: int):
        if idx < 0: return
        e = self.tabs.widget(idx); d = getattr(e, "doc", None)
        if d and d.dirty:
            r = QMessageBox.question(self, "未保存", "%s 已修改，是否保存？" % d.path.name,
                                     QMessageBox.StandardButton.Yes |
                                     QMessageBox.StandardButton.No |
                                     QMessageBox.StandardButton.Cancel)
            if r == QMessageBox.StandardButton.Cancel: return
            if r == QMessageBox.StandardButton.Yes:
                self.tabs.setCurrentIndex(idx)
                if not self.save_current(): return
        self.tabs.removeTab(idx)
        self._apply_tab_colors()
        e.deleteLater()
        self.update_action_states()

    # ---------------- 编译 / 运行 / 停止 ----------------
    def ensure_saved(self) -> bool:
        """编译/运行前自动保存：默认不弹确认框，直接落盘；未命名文件才需选保存路径。"""
        d = self.doc()
        if not d:
            QMessageBox.information(self, "提示", "请先新建或打开源文件。"); return False
        if d.untitled:
            return self.save_as()
        if d.dirty:
            return self.save_current()
        try:
            if read_bytes(d.path) != d.original_bytes:
                raise OSError("文件已被外部修改，请重新打开后编译。")
        except OSError as ex:
            QMessageBox.critical(self, "无法编译", f"{d.path}\n{ex}")
            return False
        return True

    def compile_current(self, and_run=False, and_debug=False):
        if self.service.busy:
            self.statusBar().showMessage("已有进程在运行，请先停止。", 5000)
            return
        if not self.ensure_saved(): return
        self._launch_generation += 1
        self._pending_run, self._pending_debug = and_run, and_debug
        # 记住本次编译源文件所在目录/路径：相对诊断按目录解析，调试启动前校验标签仍在
        doc = self.doc()
        if doc is None:
            self._pending_run = self._pending_debug = False
            return
        self._compile_dir = doc.path.parent
        self._compile_source = doc.path.resolve()
        self._built.pop(self._compile_source, None)
        self.show_output_dock()
        self.bottom_tabs.setCurrentWidget(self.out_compile)
        self.out_compile.clear(); self.problem_table.setRowCount(0)
        if not self.service.compile(doc.path, doc.info):
            # 启动失败（已有进程、编译器缺失等）时清除待运行/调试标记，避免下次编译误触发
            self._pending_run = self._pending_debug = False
        self.update_action_states()

    def run_current(self, mode=None):
        doc = self.doc()
        exe = self._built.get(doc.path.resolve()) if doc and not doc.untitled else None
        if not exe or not exe.is_file():
            self.statusBar().showMessage("当前文件没有可用的编译结果，请先按 F9 编译或按 F11 编译运行。", 8000)
            return False
        return self._run_executable(exe, mode)

    def _run_executable(self, exe: Path, mode=None):
        """按「运行方式」运行：console 弹独立命令行窗口；panel 走 Unicode 输出面板 + 输入栏。"""
        if not isinstance(mode, str):   # QAction.triggered 可能传入 checked=False
            mode = None
        mode = mode or self.settings.get("run_mode", "console")
        self.show_output_dock()
        self.bottom_tabs.setCurrentWidget(self.program_view)
        self.out_program.clear()
        if mode == "console":
            started = self.service.run_console(exe)
        else:
            started = self.service.run(exe)
            if started:
                self.append_output(self.out_program,
                                   "程序输出面板：程序需要键盘输入时，请在下方「输入(stdin)」栏输入并回车。\n")
        if not started:
            self.statusBar().showMessage("无法运行：可执行文件不存在或已有程序在运行，请先编译", 8000)
        self.update_action_states()
        return started

    def run_in_console(self):
        if not self.run_current("console"):
            return
        self.statusBar().showMessage("已在新命令行窗口运行；F10/F11 的默认方式可在「运行 → 运行方式」切换", 10000)

    def send_input(self):
        text = self.in_line.text()
        if not text:
            return
        if self.service.write_stdin(text):
            self.append_output(self.out_program, ">> %s\n" % text)
            self.in_line.clear()
        else:
            self.statusBar().showMessage("当前没有在输出面板中运行的程序（F10/F11 或切换运行方式）", 6000)

    def set_run_mode(self, mode):
        if mode not in ("console", "panel"):
            return
        self.settings["run_mode"] = mode
        for k, a in self.mode_actions.items(): a.setChecked(k == mode)
        self._save_settings()
        self.statusBar().showMessage(
            "运行方式: " + ("控制台窗口（可键盘输入，结束暂停）" if mode == "console"
                          else "输出面板（下方输入栏喂 stdin）"), 10000)

    def _std_preview(self, std: str) -> str:
        d = self.doc()
        src = d.path if d else Path("示例.cpp")
        info = d.info if d else detect(b"int main(){}")
        return self.service.compile_command(src, info, std=std)

    def choose_cxx_standard(self):
        """配置 C++ 标准：可选蓝桥杯专用预设，并实时预览真正使用的编译命令。"""
        dlg = QDialog(self)
        dlg.setWindowTitle("C++ 标准 / 比赛预设")
        dlg.resize(660, 320)
        lay = QVBoxLayout(dlg)
        info = QLabel("工具链 TDM-GCC 4.9.2：支持 C++98 / C++11 / C++14(实验性)，"
                      "不支持 C++17 及以上。\n"
                      "蓝桥杯官方环境 Dev-C++ 5.11「支持 C++11 标准」，"
                      "需在编译选项填 -std=c++11（严格 ISO，不含 GNU 扩展）。")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        preset = QComboBox()
        preset.addItems(list(CXX_PRESETS) + ["自定义"])
        preset.setCurrentText(self.settings["cxx_preset"])
        std_box = QComboBox()
        std_box.addItems([CXX_STANDARD_LABELS[s] for s in CXX_STANDARDS])
        std_box.setCurrentIndex(list(CXX_STANDARDS).index(self.settings["cxx_standard"]))
        form.addRow("比赛预设:", preset)
        form.addRow("编译标准:", std_box)
        lay.addLayout(form)
        desc = QLabel("")
        desc.setWordWrap(True)
        cmd = QLabel("")
        cmd.setWordWrap(True)
        cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(desc); lay.addWidget(cmd)

        def refresh():
            s = list(CXX_STANDARDS)[std_box.currentIndex()]
            if preset.currentText() in CXX_PRESETS:
                desc.setText("预设说明: " + CXX_PRESETS[preset.currentText()][1])
            else:
                desc.setText("预设说明: 自定义标准，编译命令将使用 -std=" + s)
            cmd.setText("编译命令: " + self._std_preview(s))

        def on_preset(_):
            p = preset.currentText()
            if p in CXX_PRESETS:
                std_box.setCurrentIndex(list(CXX_STANDARDS).index(CXX_PRESETS[p][0]))
            refresh()

        def on_std(_):
            s = list(CXX_STANDARDS)[std_box.currentIndex()]
            if preset.currentText() in CXX_PRESETS and CXX_PRESETS[preset.currentText()][0] != s:
                preset.setCurrentText("自定义")
            refresh()

        preset.currentTextChanged.connect(on_preset)
        std_box.currentIndexChanged.connect(on_std)
        refresh()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                              QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        std = list(CXX_STANDARDS)[std_box.currentIndex()]
        self.settings["cxx_standard"] = std
        self.settings["cxx_preset"] = preset.currentText()
        self.service.cxx_standard = std
        self.service.cxx_preset = preset.currentText()
        self._save_settings()
        self.statusBar().showMessage("C++ 标准: -std=%s（%s）；F9/F11 编译即生效" %
                                     (std, preset.currentText()), 12000)

    def compile_and_run(self): self.compile_current(and_run=True)

    def _cancel_launch(self):
        self._launch_generation += 1
        self._pending_run = self._pending_debug = False

    def _after_compile(self, action):
        generation = self._launch_generation
        def start_if_current():
            if generation == self._launch_generation:
                action()
        QTimer.singleShot(0, start_if_current)

    def stop_all(self):
        self._cancel_launch()
        self.service.stop(); self.debug.stop()
        self.bottom_tabs.setCurrentWidget(self.program_view)
        self.append_output(self.out_program, "\n[已停止运行与调试]\n")
        self.update_action_states()

    def append_output(self, w: QPlainTextEdit, text: str):
        w.moveCursor(QTextCursor.MoveOperation.End)
        w.insertPlainText(text)
        w.moveCursor(QTextCursor.MoveOperation.End)

    def on_output(self, kind: str, text: str):
        self.append_output(self.out_program if kind == "program" else self.out_compile, text)

    def on_diagnostics(self, items):
        self.problem_table.setRowCount(0)
        for it in items:
            r = self.problem_table.rowCount(); self.problem_table.insertRow(r)
            for c, v in enumerate((it.kind, it.file, "%d:%d" % (it.line, it.col), it.msg)):
                self.problem_table.setItem(r, c, QTableWidgetItem(str(v)))

    def on_problem_double_click(self, row, _col):
        """双击问题行：跳到对应文件与行列（Keil5 习惯），并保持输出/问题面板不收起。"""
        if row < 0 or row >= self.problem_table.rowCount():
            return
        f, ln = self.problem_table.item(row, 1), self.problem_table.item(row, 2)
        if f is None:
            return
        try:
            raw_path = Path(f.text().strip().strip('"'))
        except (OSError, ValueError):
            self.statusBar().showMessage("问题列表中的路径非法，无法定位", 6000)
            return
        if not raw_path.is_absolute():
            base = (getattr(self, "_compile_dir", None) or
                    (self.doc().path.parent if self.doc() else PROJECT_ROOT))
            raw_path = base / raw_path
        if not raw_path.is_file():
            d = self.doc()
            if d is not None and d.path.name == raw_path.name:
                raw_path = d.path        # 路径解析失败但当前文档同名时兜底
            else:
                self.statusBar().showMessage("无法定位问题文件: %s" % raw_path, 6000)
                return
        try:
            parts = (ln.text() if ln else "").split(":")
            line = int(parts[0]) if len(parts) > 0 and parts[0] else 1
            col = int(parts[1]) if len(parts) > 1 and parts[1] else 1
        except (ValueError, AttributeError):
            line, col = 1, 1
        # 关键：collapse=False，避免双击后输出区被自动折叠（问题列表立即消失）
        try:
            if not self.open_file(raw_path, ask=False, collapse=False):
                return
            self.show_output_dock()
            self.bottom_tabs.setCurrentWidget(self.problem_table)
            e = self.editor()
            if e is not None:
                e.goto_line(max(1, line), max(1, col))
            self.statusBar().showMessage("已定位到 %s 第 %d 行第 %d 列" %
                                         (raw_path.name, max(1, line), max(1, col)), 6000)
        except Exception as ex:          # 双击跳转失败不能影响主界面继续使用
            log.warning("问题跳转失败: %s (%s: %s)", raw_path, type(ex).__name__, ex)
            self.statusBar().showMessage("无法跳转到问题位置: %s" % ex, 8000)

    def _start_debug_session(self, exe, source, breakpoints=None):
        """延迟启动调试前重新确认源文件标签仍打开，避免引用已关闭的编辑器。"""
        _idx, e = self.find_editor(Path(source)) if source else (-1, None)
        if e is None:
            self.statusBar().showMessage("编译成功，但源文件标签已关闭，未启动调试", 8000)
            return
        self.debug.start(exe, source, sorted(e.breakpoints))

    def on_finished(self, kind: str, code: int):
        self.update_action_states()
        if kind != "compile": return
        if code != 0:
            # 编译失败时直接把用户带到错误列表，避免"按了 F11 什么都没发生"
            self._pending_run = self._pending_debug = False
            self.bottom_tabs.setCurrentWidget(
                self.problem_table if self.problem_table.rowCount() else self.out_compile)
            self.statusBar().showMessage(
                "编译失败（退出码 %d）：请查看「编译输出 / 问题列表」，未生成可执行文件" % code, 15000)
            return
        exe = self.service.last_exe
        if self._compile_source and exe:
            self._built[self._compile_source] = exe
        if code == 0 and self._pending_debug:
            self._pending_debug = False
            source = self._compile_source
            exe = self.service.last_exe
            _idx, e = self.find_editor(Path(source)) if source else (-1, None)
            if e is None:
                self.statusBar().showMessage("编译成功，但源文件标签已关闭，未启动调试", 8000)
            else:
                bps = sorted(e.breakpoints)
                self._after_compile(lambda: self._start_debug_session(exe, source, bps))
        elif code == 0 and self._pending_run:
            self._pending_run = False
            self._after_compile(lambda: self._run_executable(exe))
        elif code == 0:
            self.statusBar().showMessage("编译成功：%s" % self.service.last_exe, 8000)

    def update_action_states(self):
        running = self.service.busy
        console = self.service.console_running
        dbg = self.debug.active
        self.a_stop.setEnabled(running or dbg or console)
        self.a_run.setEnabled(not running)
        self.a_compile.setEnabled(not running)
        self.a_dbgstop.setEnabled(dbg)
        self.a_step.setEnabled(dbg and self.debug.paused)
        self.a_stepin.setEnabled(dbg and self.debug.paused)
        self.a_debug.setEnabled(True)   # 未启动时「开始」，已启动时「继续」
        # 仅当程序在输出面板中运行时，stdin 输入栏可用
        panel_input = running and self.service._kind == "program"
        self.in_line.setEnabled(panel_input)
        self.btn_send.setEnabled(panel_input)

    # ---------------- 调试定位 ----------------
    def debug_current(self):
        if self.debug.active:
            self.debug.continue_run(); return
        self.show_output_dock()
        self.bottom_tabs.setCurrentWidget(self.out_debug)
        self.out_debug.clear()
        self.compile_current(and_debug=True)

    def toggle_breakpoint_current(self):
        e = self.editor()
        if e: self.toggle_breakpoint(e, e.textCursor().blockNumber() + 1)

    def toggle_breakpoint(self, e: CodeEditor, line: int):
        on = line not in e.breakpoints
        e.set_breakpoint(line, on)
        if self.debug.active and self.debug.source and e.doc.path.resolve() == self.debug.source.resolve():
            if on: self.debug.add_breakpoint(line)
            else: self.debug.remove_breakpoint(line)
        self.statusBar().showMessage("%s断点: %s 第 %d 行 (Ctrl+B)" %
                                     ("设置" if on else "清除", e.doc.path.name, line), 6000)

    def clear_breakpoints(self):
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            if isinstance(e, CodeEditor):
                for line in list(e.breakpoints):
                    e.set_breakpoint(line, False)
                    if self.debug.active and self.debug.source and e.doc.path.resolve() == self.debug.source.resolve():
                        self.debug.remove_breakpoint(line)
        self.statusBar().showMessage("已清除所有断点", 5000)

    def on_debug_line(self, file: str, line: int):
        p = Path(file)
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            if isinstance(e, CodeEditor) and e.doc.path.resolve() == p.resolve():
                self.tabs.setCurrentWidget(e)
                e.set_debug_line(line)
                break
        else:
            if p.is_file():
                if self.open_file(p, ask=False) and self.editor() is not None:
                    self.editor().set_debug_line(line)
        self.bottom_tabs.setCurrentWidget(self.out_debug)
        self.statusBar().showMessage("调试定位: %s 第 %d 行" % (p.name, line), 8000)

    def on_variables(self, rows):
        self.var_table.setRowCount(0)
        for name, value in rows:
            r = self.var_table.rowCount(); self.var_table.insertRow(r)
            self.var_table.setItem(r, 0, QTableWidgetItem(name))
            self.var_table.setItem(r, 1, QTableWidgetItem(value))

    def on_debug_state(self, state: str):
        if state in ("running", "idle", "exited"):
            for i in range(self.tabs.count()):
                ed = self.tabs.widget(i)
                if ed.debug_line:
                    ed.set_debug_line(0)
            if state != "running":
                self.var_table.setRowCount(0)
        self.update_action_states()
        self.statusBar().showMessage("调试状态: %s" % state, 5000)

    # ---------------- 工具 ----------------
    def find_text(self):
        e = self.editor()
        if not e: return
        s, ok = QInputDialog.getText(self, "查找", "查找内容:")
        if not ok or not s:
            return
        if e.find_wrapped(s):
            return
        self.statusBar().showMessage("未找到: %s" % s, 5000)

    @staticmethod
    def find_flags(case, whole):
        f = QTextDocument.FindFlag(0)
        if case.isChecked():
            f |= QTextDocument.FindFlag.FindCaseSensitively
        if whole.isChecked():
            f |= QTextDocument.FindFlag.FindWholeWords
        return f

    def find_replace_dialog(self):
        """查找替换（Ctrl+H）：非模态对话框，支持查找下一个 / 替换 / 全部替换。

        用 QTextDocument.find 精确定位，替换走 QTextCursor.insertText，
        保证走编辑器的撤销栈（Ctrl+Z 可回退）。
        """
        e = self.editor()
        if not e:
            return
        old = getattr(self, "_find_replace_dlg", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:
                pass
        dlg = QDialog(self)
        dlg.setWindowTitle("查找替换")
        lay = QVBoxLayout(dlg)
        form = QFormLayout()
        ed_find = QLineEdit(); ed_repl = QLineEdit()
        # 已有选区时预填查找词，符合编辑器习惯
        cur = e.textCursor()
        if cur.hasSelection():
            ed_find.setText(cur.selectedText())
        form.addRow("查找:", ed_find)
        form.addRow("替换为:", ed_repl)
        lay.addLayout(form)
        cb_case = QCheckBox("区分大小写"); cb_whole = QCheckBox("全词匹配")
        row = QHBoxLayout(); row.addWidget(cb_case); row.addWidget(cb_whole); row.addStretch(1)
        lay.addLayout(row)
        btns = QHBoxLayout()
        b_next, b_repl, b_all, b_close = (QPushButton(x) for x in
                                           ("查找下一个", "替换", "全部替换", "关闭"))
        for b in (b_next, b_repl, b_all, b_close): btns.addWidget(b)
        lay.addLayout(btns)
        lbl = QLabel(" "); lay.addWidget(lbl)

        def flags():
            return self.find_flags(cb_case, cb_whole)

        def target():
            """始终作用于当前标签的编辑器：对话框非模态期间标签可能被切走/关闭。"""
            ed = self.editor()
            if ed is None or not isinstance(ed, CodeEditor):
                lbl.setText("没有可操作的编辑区")
                return None
            return ed

        def do_next(ed=None, quiet=False):
            ed = ed or target()
            if ed is None:
                return
            s = ed_find.text()
            if not s: return
            if not ed.find_wrapped(s, cb_case.isChecked(), cb_whole.isChecked()):
                if not quiet:
                    lbl.setText("未找到: %s" % s)
                return
            if not quiet:
                lbl.setText("已定位")

        def do_replace():
            ed = target()
            if ed is None:
                return
            c = ed.textCursor()
            if not c.hasSelection():
                do_next(ed); return
            s = ed_find.text()
            if not s: return
            sel = c.selectedText()
            # 仅当当前选区确实就是查找词（区分大小写时严格相等，否则忽略大小写相等）
            # 才替换，避免把无关选区误替换成替换文本。
            if cb_case.isChecked():
                matched = sel == s
            else:
                matched = sel.lower() == s.lower()
            if matched and cb_whole.isChecked():
                hit = ed.document().find(s, c.selectionStart(), flags())
                matched = not hit.isNull() and hit.selectionStart() == c.selectionStart()
            if not matched:
                do_next(ed)
                return
            pos = c.selectionStart()
            c.insertText(ed_repl.text())
            c.setPosition(pos)
            ed.setTextCursor(c)
            lbl.setText("已替换 1 处")
            do_next(ed)

        def do_all():
            ed = target()
            if ed is None:
                return
            s, repl = ed_find.text(), ed_repl.text()
            if not s: return
            count = ed.replace_everywhere(s, repl, cb_case.isChecked(), cb_whole.isChecked())
            self.refresh_status()
            lbl.setText("全部替换: %d 处" % count)

        b_next.clicked.connect(lambda: do_next())
        b_repl.clicked.connect(do_replace)
        b_all.clicked.connect(do_all)
        b_close.clicked.connect(dlg.close)
        dlg.setModal(False)
        # 关闭即销毁，避免反复开关对话框累积子窗口与信号连接
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.show()
        self._find_replace_dlg = dlg

    def show_encoding_info(self):
        d = self.doc()
        if not d: return
        i = d.info
        out = gbk_outside_report(self.editor().toPlainText())
        QMessageBox.information(self, "编码信息",
                                "文件: %s\n编码: %s (%s)\nBOM: %s\n换行: %s / 末尾换行 %s\n"
                                "置信度: %s\n备注: %s\n混合编码: %s / 替换符: %d\n"
                                "原始 SHA-256: %s\n\nGBK 字符集外字符: %d 个"
                                "（Unicode 内核可显示/保存；导出为 GBK 需显式标注 —— 方案 §2.3/R14）" %
                                (d.path, i.encoding, i.codec, i.bom_name, i.line_ending,
                                 "有" if i.final_newline else "无", i.confidence,
                                 i.note or "-", "是" if i.mixed else "否", i.replace_count,
                                 sha256(d.original_bytes), out))

    # ---------------- 编码转换（GBK → UTF-8 等） ----------------
    def _refresh_tab_title(self, e, d: Document):
        self._set_tab_title(e, d)

    def _convert_doc_encoding(self, e, d: Document, target: str,
                              save: bool = True, confirm: bool = True) -> bool:
        """把指定文档转换为目标编码（保留原换行 / 末尾换行策略）。

        - 已是目标编码：不写盘，直接返回 True；
        - 未命名或 save=False：只更新文档编码元数据并标记待保存；
        - save=True：立即按新编码写盘；写盘失败不改动任何元数据与旧文件内容；
        - 源含混合编码/替换符、或目标 GBK 含字符集外字符时先询问确认。
        """
        if target not in ENCODING_TARGETS:
            return False
        new_info = target_info(target, d.info)
        # 混合编码即使主编码与目标相同（如 codec=gbk 转 GBK）也要真正统一转码，
        # 不能按「已是目标编码」直接跳过。
        if (not d.info.mixed) and d.info.codec == new_info.codec and d.info.bom == new_info.bom:
            self.statusBar().showMessage("%s: 已是 %s，无需转换" %
                                         (d.path.name, new_info.encoding), 5000)
            return True
        text = normalize_lines(e.toPlainText())
        if confirm and (d.info.mixed or d.info.replace_count > 0):
            if d.info.mixed and d.info.replace_count == 0:
                # 逐段解码后文本已正确（UTF-8 段与 GBK 段各自还原），统一转码不丢字
                msg = ("源文件 %s 为混合编码（同时含 UTF-8 与 GBK 字节序列），\n"
                       "已按段正确识别显示；转换后将统一以 %s 保存，两段中文均按原文保留。\n"
                       "是否继续？" % (d.path.name, new_info.encoding))
            else:
                msg = ("源文件 %s 含无法识别的字节（%d 处将保留为 U+FFFD 替换字符），\n"
                       "转换可能损坏这些位置。是否继续？" %
                       (d.path.name, d.info.replace_count))
            r = QMessageBox.question(
                self, "编码转换", msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
        try:
            out = encode_as(text, new_info)
        except UnicodeEncodeError as ex:
            QMessageBox.critical(self, "无法转换", f"{new_info.encoding} 无法表示字符 "
                                 f"{ex.object[ex.start]!r}。请使用 UTF-8。")
            return False
        old_info = d.info
        if d.untitled or not save:
            d.info = new_info
            if not d.untitled:
                d.dirty = True          # 编码元数据已变，保存后才与磁盘一致
            elif text:
                d.dirty = True
            self._refresh_tab_title(e, d)
            self.refresh_status()
            self.statusBar().showMessage("编码已设为 %s（尚未写盘）" % new_info.encoding, 6000)
            return True
        if not self._write_doc_bytes(d, out):
            return False
        d.info = new_info
        d.original_bytes, d.original_text, d.dirty = out, text, False
        e.saved_length = e.document().characterCount()
        self._refresh_tab_title(e, d)
        self.refresh_status()
        self.statusBar().showMessage(
            "已转换 %s: %s → %s | %s | BOM %s | sha256 %s" %
            (d.path.name, old_info.encoding, new_info.encoding, new_info.line_ending,
             new_info.bom_name, sha256(out)[:12]), 10000)
        return True

    def convert_current_encoding(self, target: str = "utf-8", save: bool = True,
                                 confirm: bool = True) -> bool:
        """把当前标签页文档转换为目标编码（utf-8 / utf-8-bom / gbk）。"""
        e, d = self.editor(), self.doc()
        if not e or not d:
            self.statusBar().showMessage("没有打开的文件", 4000)
            return False
        return self._convert_doc_encoding(e, d, target, save=save, confirm=confirm)

    def convert_current_to_utf8(self) -> bool:
        """菜单「当前文件转 UTF-8（无 BOM）」：GBK 文件一键转 UTF-8 并写盘。"""
        return self.convert_current_encoding("utf-8")

    def convert_all_open_to_utf8(self, save: bool = True, confirm: bool = True) -> int:
        """把所有已打开的 GBK 系文件转为 UTF-8（无 BOM）；返回成功转换数。

        混合编码文件经逐段解码后内容已正确，无无法识别字节时一并转换；
        含替换符（replace_count > 0）的文件跳过，避免批量中静默丢字。
        """
        all_gbk = []
        targets = []
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            d = getattr(e, "doc", None)
            if isinstance(e, CodeEditor) and d is not None and not d.untitled \
                    and d.info.codec == "gbk":
                all_gbk.append((e, d))
                if d.info.replace_count == 0:
                    targets.append((e, d))
        skipped = len(all_gbk) - len(targets)
        if not targets:
            msg = ("没有可批量转换的 GBK 文件" if not all_gbk
                   else "已跳过 %d 个含无法识别字节的 GBK 文件" % skipped)
            self.statusBar().showMessage(msg, 6000)
            return 0
        if confirm:
            names = "\n".join("  - %s" % d.path.name for _e, d in targets[:12])
            if len(targets) > 12:
                names += "\n  ... 共 %d 个" % len(targets)
            mixed_n = sum(1 for _e, d in targets if d.info.mixed)
            mixed_note = ("\n其中 %d 个为混合编码文件，已按段识别内容，将统一转码为 UTF-8（无损）。"
                          % mixed_n) if mixed_n else ""
            extra = ("\n另有 %d 个含无法识别字节的文件将跳过。" % skipped) if skipped else ""
            r = QMessageBox.question(
                self, "批量编码转换",
                "将以下 %d 个已打开的 GBK 文件转换为 UTF-8（无 BOM）并立即保存？\n%s%s%s" %
                (len(targets), names, mixed_note, extra),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return 0
        done = 0
        for e, d in targets:
            if self._convert_doc_encoding(e, d, "utf-8", save=save, confirm=False):
                done += 1
        tail = ("，跳过 %d 个" % skipped) if skipped else ""
        self.statusBar().showMessage("批量转换完成: %d/%d 个文件已转为 UTF-8（无 BOM）%s" %
                                     (done, len(targets), tail), 10000)
        return done

    def set_auto_utf8_on_save(self, enabled: bool):
        """设置项：保存 GBK 文件时自动转为 UTF-8（无 BOM），写入 settings.json。"""
        enabled = bool(enabled)
        self.settings["auto_utf8_on_save"] = enabled
        if hasattr(self, "a_auto_utf8"):
            self.a_auto_utf8.setChecked(enabled)
        self._save_settings()
        self.statusBar().showMessage(
            "保存时自动将 GBK 转为 UTF-8（无 BOM）: %s" % ("开启" if enabled else "关闭"),
            6000)

    def file_associations(self):
        dlg = QDialog(self); dlg.setWindowTitle("C/C++ 文件关联与文件图标 (HKCU, 可逆)")
        dlg.resize(860, 360)
        v = QVBoxLayout(dlg)
        tab = QTableWidget(0, 4)
        tab.setHorizontalHeaderLabels(["扩展名", "注册表 ProgID", "打开命令",
                                       "Windows 默认(UserChoice)"])
        tab.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        tab.setColumnWidth(0, 70); tab.setColumnWidth(1, 160); tab.setColumnWidth(3, 190)
        v.addWidget(tab)
        info = QLabel(
            "关联 9 个 C/C++ 扩展名：源文件 .c/.cpp/.cc/.cxx ↔ 蓝色 C++ 图标（source.ico），"
            "头文件 .h/.hpp/.hh/.hxx/.h++ ↔ 红色 C++ 图标（header.ico）；不关联 .dev 工程文件。\n"
            "关联会写入 HKCU 下的 ProgID、DefaultIcon、OpenWithList / OpenWithProgids，"
            "并注册「设置 → 应用 → 已安装的应用」与「设置应用程序的默认值」中的 CppStudio（无需管理员）；"
            "Windows 10/11 若「Windows 默认」列仍是其它程序，需到「设置 → 应用 → "
            "默认应用 → 按文件类型指定默认应用」为对应扩展名选择 CppStudio.exe。\n"
            "关联后若资源管理器图标未立刻变化，按 F5 刷新或重新打开文件夹；"
            "备份: associations_backup.json")
        info.setWordWrap(True)
        v.addWidget(info)
        bb = QDialogButtonBox()
        b_ok = bb.addButton("关联", QDialogButtonBox.ButtonRole.AcceptRole)
        b_undo = bb.addButton("解除关联并还原", QDialogButtonBox.ButtonRole.ActionRole)
        b_ref = bb.addButton("刷新", QDialogButtonBox.ButtonRole.ActionRole)
        b_defaults = bb.addButton("Windows 默认应用", QDialogButtonBox.ButtonRole.ActionRole)
        b_defaults.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl("ms-settings:defaultapps?registeredAppUser=CppStudio")))
        bb.addButton("关闭", QDialogButtonBox.ButtonRole.RejectRole)
        v.addWidget(bb)

        def refresh():
            st = associations.status(); tab.setRowCount(0)
            for ext, rec in st.items():
                r = tab.rowCount(); tab.insertRow(r)
                for c, x in enumerate((ext, rec["progid"], rec["command"],
                                       rec.get("user_choice") or "")):
                    tab.setItem(r, c, QTableWidgetItem(x))
        refresh()
        def do_assoc():
            exe = assoc_exe()
            if not exe.is_file():
                QMessageBox.warning(dlg, "关联", "未找到已打包程序: %s" % exe); return
            try:
                rep = associations.associate(exe)
            except OSError as ex:
                QMessageBox.warning(dlg, "关联", "写入注册表失败:\n%s" % ex)
            else:
                if rep.get("ok") and rep.get("warning"):
                    QMessageBox.warning(dlg, "关联", rep["warning"])
                elif rep.get("ok"):
                    QMessageBox.information(dlg, "关联",
                                            "结果: %s\n已关联: %s\n文件图标: 头文件红色 C++ 牌 / 源文件蓝色 C++ 牌\n"
                                            "系统设置可见: %s" %
                                            (rep.get("verified"), ", ".join(rep.get("extensions", [])),
                                             rep.get("app_registered")))
                else:
                    QMessageBox.warning(dlg, "关联", "关联失败: %s" % rep.get("error", "未知错误"))
            refresh()
        def do_undo():
            try:
                rep = associations.restore()
            except OSError as ex:
                QMessageBox.warning(dlg, "解除关联", "清理注册表失败:\n%s" % ex)
            else:
                QMessageBox.information(dlg, "解除关联", str(rep))
            refresh()
        b_ok.clicked.connect(do_assoc); b_undo.clicked.connect(do_undo); b_ref.clicked.connect(refresh)
        bb.rejected.connect(dlg.reject)
        dlg.exec()

    # ---------------- 插件管理入口 ----------------
    def plugin_manager_dialog(self):
        """打开非模态插件管理对话框（单实例，重复点击先关闭旧窗口）。"""
        if self._plugin_dlg is not None:
            try:
                self._plugin_dlg.close()
            except RuntimeError:
                pass
        dlg = PluginManagerDialog(self, self.plugin_manager)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._plugin_dlg = dlg
        dlg.show()
        return dlg

    def open_plugins_dir(self):
        directory = self.plugin_manager.plugins_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as ex:
            QMessageBox.warning(self, "插件目录", "无法创建插件目录：\n%s\n%s" % (directory, ex))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            QMessageBox.information(self, "插件目录", "请手动打开目录：\n%s" % directory)

    def reload_plugins(self):
        """重新扫描 plugins/ 并按已保存的启用配置重新加载。"""
        self.plugin_manager.reload_all()
        if self._plugin_dlg is not None:
            try:
                if self._plugin_dlg.isVisible():
                    self._plugin_dlg.refresh()
            except RuntimeError:
                self._plugin_dlg = None
        total = len(self.plugin_manager.records)
        enabled = sum(1 for r in self.plugin_manager.records.values() if r.enabled)
        self.statusBar().showMessage("插件已重新扫描：共 %d 个，启用 %d 个" % (total, enabled), 5000)
        err = self.plugin_manager.error_summary()
        if err:
            QMessageBox.warning(self, "插件", "部分插件无法加载：\n\n" + err)

    def edit_toolchain(self):
        p, ok = QInputDialog.getText(self, "设置工具链", "MinGW64 bin 目录:",
                                     QLineEdit.EchoMode.Normal, self.settings["toolchain"])
        if not ok or not p.strip():
            return
        path = Path(p.strip())
        if not (path / "g++.exe").is_file():
            QMessageBox.warning(self, "设置工具链",
                                "该目录下未找到 g++.exe:\n%s\n\n请选择 MinGW64\\bin 目录。" % path)
            return
        self.settings["toolchain"] = str(path)
        self.service.toolchain = path
        self.debug.toolchain = path
        self._save_settings()
        self.statusBar().showMessage("工具链已更新: %s" % path, 6000)

    def show_shortcuts(self):
        lines = ["%-22s %s" % (SHORTCUT_LABELS[k], v) for k, v in SHORTCUTS.items()]
        lines.append("%-22s %s" % ("缩放(滚轮)", "Ctrl+滚轮 (5.11: 27009 提示)"))
        QMessageBox.information(self, "快捷键一览", "\n".join(lines))

    def about(self):
        QMessageBox.about(self, "关于 CppStudio", "CppStudio\n"
                          "单文件 C/C++ IDE（仿 Dev-C++ 5.11 编辑器风格）\n\n"
                          "暗色界面外壳 + Dev-C++ 5.11 默认编辑区配色；\n"
                          "16x16 小图标工具栏，全部功能聚合于「功能」栏；\n"
                          "无工程管理器；复用 MinGW64/TDM-GCC 4.9.2 与 gdb 7.8.1。\n"
                          "快捷键见「帮助 → 快捷键一览」，主题见「主题」菜单。")

    def refresh_status(self):
        d, e = self.doc(), self.editor()
        if not d or not e:
            for w in (self.lbl_encoding, self.lbl_bom, self.lbl_eol, self.lbl_pos):
                w.setText("-")
            return
        cur = e.textCursor()
        self.lbl_encoding.setText("编码: %s%s" % (d.info.encoding, " *" if d.dirty else ""))
        self.lbl_bom.setText("BOM: %s" % d.info.bom_name)
        self.lbl_eol.setText("换行: %s" % d.info.line_ending)
        self.lbl_pos.setText("行:%d 列:%d" % (cur.blockNumber() + 1, cur.columnNumber() + 1))

    def _confirm_close_unsaved(self) -> bool:
        """关闭主窗口前逐个确认未保存标签；取消或有文件保存失败则阻止关闭。"""
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i)
            d = getattr(e, "doc", None)
            if not d or not d.dirty:
                continue
            self.tabs.setCurrentIndex(i)
            r = QMessageBox.question(self, "未保存", "%s 已修改，是否保存？" % d.path.name,
                                     QMessageBox.StandardButton.Yes |
                                     QMessageBox.StandardButton.No |
                                     QMessageBox.StandardButton.Cancel)
            if r == QMessageBox.StandardButton.Cancel:
                return False
            if r == QMessageBox.StandardButton.Yes and not self.save_current():
                return False
        return True

    def closeEvent(self, event):
        # 自检 / CLI 窗口不弹提示、不写配置、不释放真实实例
        if self.persist_window:
            if not self._confirm_close_unsaved():
                event.ignore()
                return
            self.settings["window_geometry"] = capture_window_state(self)
            save_settings(self.settings)
        self._cancel_launch()
        self.debug.stop()
        # 退出软件时一并终止编译/运行/临时控制台进程树，不留常驻窗口与临时文件
        self.service.stop()
        self.service.cleanup_console()
        if self.persist_window:
            release_instance()
        super().closeEvent(event)




def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        applog.install_excepthook()   # 未捕获异常写入 logs/cppstudio.log，便于事后排查
    except Exception:
        pass
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setWindowIcon(icons.app_icon())
    handled = cli.run_cli_command(argv, app)
    if handled is not None:
        return handled
    # 文件关联 / 命令行传入的源文件：首个进程认领实例；后续进程投递请求后立即退出，
    # 不会生成第二个 CppStudio 窗口。
    files = cli.cli_files(argv)
    if acquire_instance(files):
        return 0
    # 换解压目录 / 换电脑后首次启动：若注册表里本软件的打开命令或图标仍指向旧目录，
    # 自动按当前安装根修复；无失效项时不写任何注册表。
    try:
        associations.repair_if_stale()
    except Exception:
        pass
    win = MainWindow()
    if files:
        win.open_file(Path(files[0]), ask=True)
        for f in files[1:]:
            win.open_file(Path(f), ask=False)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
