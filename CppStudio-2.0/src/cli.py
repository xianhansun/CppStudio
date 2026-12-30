#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""命令行入口：文件关联 / 卸载 / 状态查询 / 打包版自检钩子。

与 GUI 主流程分离，main_window.main() 只负责创建 QApplication 并调度到这里。
自检钩子创建的窗口一律使用 fresh_settings() + persist_window=False，不读取也不
写回用户 settings.json，避免自检结果受本机配置影响或污染用户配置。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer

import associations
import encoding_service as es
import paths
import scrollbars
import syntax_theme
import theme
from compiler_service import (CXX_PRESETS, CXX_STANDARDS, CXX_STANDARD_LABELS,
                              LANQIAO_STANDARD, CompilerService)
from editor import PAIR_OPEN


def emit_result(argv, obj, code: int = 0) -> int:
    """CLI 结果同时写文件（--out），便于 --windowed 打包版无控制台时读取。"""
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)
    try:
        print(text)
    except (OSError, UnicodeError):
        pass
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 >= len(argv) or not argv[i + 1] or argv[i + 1].startswith("--"):
            print("参数错误: --out 缺少输出文件路径", file=sys.stderr)
            return 2
        try:
            out = Path(argv[i + 1])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        except OSError as ex:
            print("无法写入结果文件: %s" % ex, file=sys.stderr)
            return 3
    return 1 if isinstance(obj, dict) and obj.get("ok") is False else code


def _opt_value(argv: list[str], name: str, default: str | None = None) -> str | None:
    """取 --name 的值（run_cli 会在末尾追加 --out <path>）。"""
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
            return argv[i + 1]
    return default


def _exts_option(argv: list[str], default) -> tuple[str, ...]:
    raw = _opt_value(argv, "--exts")
    if not raw:
        return tuple(default)
    exts = tuple(e.strip().lower() for e in raw.split(",") if e.strip())
    return exts or tuple(default)


def cli_files(args: list[str]) -> list[str]:
    """从命令行挑出真实存在的文件参数，跳过 --out 的结果文件路径。"""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--out":
            skip = True
            continue
        if a and not a.startswith("--") and Path(a).is_file():
            out.append(a)
    return out


def _cmd_instance_status(argv, mw):
    owner_pid = 0
    try:
        owner_pid = int(json.loads(mw.INSTANCE_OWNER.read_text(encoding="utf-8")).get("pid", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    reqs = sorted(p.name for p in mw.INSTANCE_REQUESTS.glob("*.json")) \
        if mw.INSTANCE_REQUESTS.is_dir() else []
    return emit_result(argv, {"instance_dir": str(mw.INSTANCE_DIR), "owner_pid": owner_pid,
                              "owner_alive": mw._pid_alive(owner_pid), "requests": reqs})


def _cmd_std_status(argv, mw):
    s = mw.load_settings()
    svc = CompilerService(Path(s["toolchain"]), mw.OUT_DIR)
    svc.cxx_standard, svc.cxx_preset = s["cxx_standard"], s["cxx_preset"]
    src_arg = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else ""
    src = Path(src_arg) if src_arg else Path("示例.cpp")
    info = es.detect(src.read_bytes()) if src.is_file() else es.detect(b"int main(){}")
    return emit_result(argv, {
        "cxx_standard": svc.cxx_standard, "cxx_preset": svc.cxx_preset,
        "lanqiao_standard": LANQIAO_STANDARD, "supported": list(CXX_STANDARDS),
        "labels": CXX_STANDARD_LABELS, "presets": {k: v[0] for k, v in CXX_PRESETS.items()},
        "compile_command": svc.compile_command(src, info),
        "console_temp_files": [str(p) for p in svc.console_temp_files()],
        "run_mode": s["run_mode"],
    })


def _cmd_style_status(argv):
    m = syntax_theme.SyntaxTheme.load()
    # 基准参数夹具仅用于本地自检，不随分享包发布；缺失时 match=None，不影响功能。
    src = paths.FIXTURES_DIR / "基准样式.syntax"
    match = None
    if src.is_file():
        s = syntax_theme.SyntaxTheme.load(src)
        match = (list(s.attributes) == list(m.attributes) and
                 list(s.states) == list(m.states) and
                 s.attributes == m.attributes and s.states == m.states)
    return emit_result(argv, {
        "file": str(syntax_theme.default_path()),
        "exists": syntax_theme.default_path().is_file(),
        "attributes": list(m.attributes), "states": list(m.states),
        "modify": list(m.modify), "params": m.params, "export": m.export_cfg,
        "structure_matches_source": match, "scheme": m.scheme(),
        "sections": ["Editor.Custom", "Style.Params", "Editor.Custom.Modify", "Export"],
    })


def _cmd_style_export(argv):
    try:
        m = syntax_theme.SyntaxTheme.load()
        arg = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else None
        p = m.export(arg)
        return emit_result(argv, {"exported": str(p), "bytes": p.stat().st_size})
    except (OSError, ValueError) as ex:
        return emit_result(argv, {"ok": False, "error": "导出失败: %s" % ex}, code=1)


def _cmd_selftest_style(argv, mw):
    from style_dialog import StyleCustomDialog

    m = syntax_theme.SyntaxTheme.load()
    dlg = StyleCustomDialog()
    rec = {
        "file": syntax_theme.default_path().is_file(),
        "structure_20": len(m.attributes) + len(m.states) == 20,
        "modify_14": len(m.modify) == 14,
        "export_bar": bool(m.export_cfg),
        "attribute_list": dlg.list.count() == 20,
        "key_params": len(dlg.param_buttons) == 14,
        "dark_preview": "#171717" in dlg.preview.styleSheet(),
        "keyword_color": dlg.highlighter.s["keyword"] == "#FF8A44",
        "state_rows": len(dlg.preview.extraSelections()) == 4,
    }
    dlg.model.set_color("Reserved Word", 0, "#112233")
    dlg.refresh_controls(); dlg.refresh_preview()
    rec["param_adjust"] = dlg.highlighter.s["keyword"] == "#112233"
    probe = mw.PROJECT_ROOT / "build" / "style_export_probe.syntax"
    dlg.ed_file.setText(str(probe)); dlg.export_current()
    rec["export_file"] = probe.is_file()
    rec["export_roundtrip"] = (probe.is_file() and
                               syntax_theme.SyntaxTheme.load(probe).color("Reserved Word", 0) == "#112233")
    dlg.close()
    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    w.new_file()
    w.set_editor_scheme(theme.DARK_SCHEME)
    e = w.editor()
    rec["apply_dark"] = ("#171717" in e.styleSheet() and
                         e.highlighter.s["keyword"] == "#FF8A44" and
                         e.area_color_bg.name() == "#001111")
    w.set_editor_scheme(theme.DEVCPP_DEFAULT)
    rec["restore_default"] = ("#FFFFFF" in e.styleSheet() and
                              e.highlighter.s["keyword"] == "#000080")
    w.close()
    return emit_result(argv, rec)


def _cmd_selftest_features(argv, mw):
    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    rec = {}
    f0 = w.settings["font_size"]
    w.apply_zoom(1); rec["zoom_in"] = w.settings["font_size"] > f0
    w.reset_zoom(); rec["zoom_reset"] = w.settings["font_size"] == 11
    t0 = w.settings["ui_theme"]; w.cycle_ui_theme()
    rec["theme_cycle"] = w.settings["ui_theme"] != t0
    w.set_ui_theme(t0)
    s0 = w.settings["editor_scheme"]; w.cycle_editor_scheme()
    rec["scheme_cycle"] = w.settings["editor_scheme"] != s0
    rec["dark_scheme_available"] = (theme.scheme(theme.DARK_SCHEME)["background"] == "#171717")
    w.set_editor_scheme(s0)
    rec["scheme_5_11_default"] = (w.settings["editor_scheme"] == theme.DEVCPP_DEFAULT
                                  and theme.scheme()["background"] == "#FFFFFF")
    rec["feature_groups"] = [t for t, _ in w.feature_groups]
    rec["feature_action_count"] = sum(len(m.actions()) for _, m in w.feature_groups)
    rec["toolbar_icon"] = [w.toolbar.iconSize().width(), w.toolbar.iconSize().height()]
    rec["app_icon"] = not w.windowIcon().isNull()
    w.new_file(); e = w.editor()
    w.toggle_breakpoint(e, 3); rec["breakpoint"] = 3 in e.breakpoints
    w.clear_breakpoints(); rec["breakpoint_clear"] = 3 not in e.breakpoints
    # 滚动条显示规则 / 插件接口（打包版同样可用，插件目录位于安装根 plugins/）
    rec["scrollbar_style"] = "QScrollBar:vertical" in e.styleSheet()
    rec["scrollbar_modes"] = (sorted(getattr(w, "scrollbar_actions", {}))
                               == sorted(scrollbars.SCROLLBAR_MODES))
    w.set_scrollbar_mode("auto")
    rec["scrollbar_auto"] = (w.settings.get("scrollbar_mode") == "auto" and
                             e.verticalScrollBarPolicy() ==
                             Qt.ScrollBarPolicy.ScrollBarAsNeeded and
                             w.out_program.verticalScrollBarPolicy() ==
                             Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    w.set_scrollbar_mode("hidden")
    rec["scrollbar_hidden"] = (e.verticalScrollBarPolicy() ==
                               Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w.set_scrollbar_mode(scrollbars.DEFAULT_SCROLLBAR_MODE)
    sample = w.plugin_manager.records.get("sample_header")
    rec["plugin_sample"] = sample is not None
    if sample is not None:
        ok_p, _err = w.plugin_manager.set_enabled("sample_header", True, persist=False)
        rec["plugin_enabled"] = ok_p and any(a.text().startswith("示例：")
                                              for a in w.plugin_menu.actions())
        w.plugin_manager.set_enabled("sample_header", False, persist=False)
        rec["plugin_disabled"] = (
            not w.plugin_manager.records["sample_header"].enabled and
            all(not a.text().startswith("示例：") for a in w.plugin_menu.actions()))
        rec["plugin_dialog"] = len(w.plugin_manager.status()) >= 1
    # 编码转换：GBK 文件直接转 UTF-8（无 BOM / 带 BOM / 转回 GBK）与自动转码设置开关
    import shutil
    import tempfile
    tmpdir = Path(tempfile.mkdtemp(prefix="cppstudio_enc_"))
    try:
        gbk_src = tmpdir / "gbk_probe.cpp"
        gbk_src.write_bytes("// 中文 GBK 探针\r\nint main(){return 0;}\r\n".encode("gbk"))
        rec["encoding_open_gbk"] = (w.open_file(gbk_src, ask=False) and
                                    w.doc() is not None and w.doc().info.codec == "gbk")
        rec["encoding_convert_utf8"] = (
            w.convert_current_encoding("utf-8", confirm=False) and
            es.detect(gbk_src.read_bytes()).encoding == "UTF-8" and
            "中文 GBK 探针" in gbk_src.read_text(encoding="utf-8"))
        rec["encoding_convert_bom"] = (
            w.convert_current_encoding("utf-8-bom", confirm=False) and
            gbk_src.read_bytes().startswith(es.BOM_UTF8))
        rec["encoding_convert_gbk"] = (
            w.convert_current_encoding("gbk", confirm=False) and
            es.detect(gbk_src.read_bytes()).codec == "gbk")
        w.set_auto_utf8_on_save(True)
        rec["encoding_auto_setting"] = (w.settings.get("auto_utf8_on_save") is True
                                        and w.a_auto_utf8.isChecked())
        w.set_auto_utf8_on_save(False)
        # 混合编码探针：GBK 行 + UTF-8 行共存，打开需逐段解码正确，转 UTF-8 无损
        mixed_src = tmpdir / "mixed_probe.cpp"
        mixed_src.write_bytes("// 中文注释\r\n".encode("gbk") +
                              '// 中文输出\r\n'.encode("utf-8"))
        rec["encoding_mixed_open"] = (
            w.open_file(mixed_src, ask=False) and w.doc().info.mixed is True and
            "中文注释" in w.editor().toPlainText() and
            "中文输出" in w.editor().toPlainText() and w.doc().info.replace_count == 0)
        rec["encoding_mixed_convert"] = (
            w.convert_current_encoding("utf-8", confirm=False) and
            es.detect(mixed_src.read_bytes()).encoding == "UTF-8" and
            "中文注释" in mixed_src.read_text(encoding="utf-8") and
            "中文输出" in mixed_src.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    w.settings.update(font_family="Courier New", font_bold=True); w.apply_theme()
    rec["font_apply"] = (e.font().bold() and "Courier" in e.font().family())
    w.settings.update(font_family="Consolas", font_bold=False); w.apply_theme()
    rec["ui_theme"] = w.settings["ui_theme"]; rec["editor_scheme"] = w.settings["editor_scheme"]
    emit_result(argv, rec)
    w.close()
    return 0


def _cmd_selftest_singlewindow(argv, mw):
    files = cli_files(argv[1:])
    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    rec = {"files": [Path(f).name for f in files]}
    if len(files) >= 2:
        w.open_file(Path(files[0]), ask=False)
        w.open_file(Path(files[1]), ask=False)
        rec["tabs_after_two"] = w.tabs.count()
        rec["single_editor"] = (not hasattr(w, "splitter") and not hasattr(w, "panes"))
        w.open_file(Path(files[0]), ask=False)
        rec["duplicate_no_new_tab"] = w.tabs.count() == 2
        _idx, e0 = w.find_editor(Path(files[0]))
        e0.setPlainText(e0.toPlainText() + "\n// SINGLEWINDOW_PROBE\n")
        w.open_file(Path(files[0]), ask=False)
        _idx, e0 = w.find_editor(Path(files[0]))
        rec["duplicate_keeps_content"] = "// SINGLEWINDOW_PROBE\n" in e0.toPlainText()
        # 顶部标签切换：切到第二个标签再切回，编辑内容保持不丢失
        w.tabs.setCurrentIndex(1)
        rec["tab_switch"] = w.tabs.currentIndex() == 1
        w.tabs.setCurrentIndex(0)
        rec["tab_switch_back"] = w.tabs.currentIndex() == 0
    emit_result(argv, rec)
    w.close()
    return 0


def _cmd_selftest_gui(argv, mw):
    from PySide6.QtWidgets import QApplication, QDockWidget
    from PySide6.QtGui import QAction

    args = argv[1:]
    if "--out" in args:
        args = args[:args.index("--out")]     # 结果文件参数不是夹具
    win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    rows = []
    for p in args:
        ok = win.open_file(Path(p), ask=False)
        e = win.editor()
        rows.append({"file": Path(p).name, "opened": ok,
                     "encoding": e.doc.info.encoding if ok else "-",
                     "confidence": e.doc.info.confidence if ok else "-",
                     "mixed": bool(e.doc.info.mixed) if ok else False,
                     "replace_count": e.doc.info.replace_count if ok else -1,
                     "text": e.toPlainText() if ok else ""})
    report = {
        "tabs": win.tabs.count(),
        "single_editor": (not hasattr(win, "splitter") and not hasattr(win, "panes")),
        "ui_theme": win.settings["ui_theme"], "editor_scheme": win.settings["editor_scheme"],
        "font_size": win.settings["font_size"], "window_title": win.windowTitle(),
        "app_icon": not win.windowIcon().isNull(),
        "toolbar_icon_size": [win.toolbar.iconSize().width(), win.toolbar.iconSize().height()],
        "toolbar_action_count": len([a for a in win.toolbar.actions() if not a.isSeparator()]),
        "feature_groups": [t for t, _ in win.feature_groups],
        "feature_action_count": sum(len(m.actions()) for _, m in win.feature_groups),
        "editor_colors": theme.scheme(),
        "scheme_action_texts": [a.text() for a in win.scheme_actions.values()],
        "menu_titles": [a.text() for a in win.menuBar().actions()],
        "docks": [d.windowTitle() for d in win.findChildren(QDockWidget)],
        "shortcuts": mw.SHORTCUTS,
        "single_window": {"tabs": win.tabs.count(),
                          "single_editor": (not hasattr(win, "splitter")
                                            and not hasattr(win, "panes"))},
        "action_shortcuts": {a.text(): a.shortcut().toString()
                             for a in win.findChildren(QAction) if not a.shortcut().isEmpty()},
        "editor_style": win.editor().styleSheet() if win.editor() else "",
        "run_mode": win.settings["run_mode"],
        "cxx_standard": win.service.cxx_standard,
        "cxx_preset": win.settings["cxx_preset"],
        "lanqiao_standard": LANQIAO_STANDARD,
        "supported_standards": list(CXX_STANDARDS),
        "labels": CXX_STANDARD_LABELS,
        "presets": {k: v[0] for k, v in CXX_PRESETS.items()},
        "compile_command": win._std_preview(win.service.cxx_standard),
        "console_temp_files": [str(p) for p in win.service.console_temp_files()],
        "panel_input_widget": win.in_line is not None and win.btn_send is not None,
        "run_mode_actions": [a.text() for a in win.mode_actions.values()],
        "output_dock_visible": not win.out_dock.isHidden(),
        "output_dock_action_checked": win.acts["outdock"].isChecked(),
        "comment_shortcut": win.a_comment.shortcut().toString(),
        "gutter_drag_range": win.editor().gutter_drag_range if win.editor() else None,
        "gutter_context_menu": (
            win.editor().area.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu
            if win.editor() else False),
        "tab_context_menu": (
            win.tabs.tabBar().contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu),
        "has_reveal_handler": callable(getattr(win, "reveal_in_folder", None)),
        "window_state_restored": win.window_state_restored,
        # 编辑增强：成对补全 / 自动缩进 / 匹配高亮 / 缩进线 / 注释行首 / 撤销保护
        "auto_pair": win.editor().auto_pair if win.editor() else False,
        "auto_indent": win.editor().auto_indent if win.editor() else False,
        "indent_guides": win.editor().indent_guides if win.editor() else False,
        "bracket_match": win.editor().bracket_match if win.editor() else False,
        "comment_at_line_start": (win.editor().comment_at_line_start
                                  if win.editor() else False),
        "cursor_flash_time": QApplication.instance().cursorFlashTime(),
        "scrollbar_mode": win.settings.get("scrollbar_mode"),
        "auto_utf8_on_save": win.settings.get("auto_utf8_on_save"),
        "plugin_count": len(win.plugin_manager.records),
        "plugin_ids": [r["id"] for r in win.plugin_manager.status()],
        "replace_shortcut": win.a_replace.shortcut().toString(),
        "new_file_template": win.settings.get("new_file_template", "空白"),
        "template_options": list(mw.NEW_FILE_TEMPLATES),
        "pair_open_symbols": list(PAIR_OPEN),
        "rows": [{k: v for k, v in r.items() if k != "text"} |
                 {"has_chinese": "中文" in r["text"]} for r in rows],
    }
    emit_result(argv, report)
    win.close()
    return 0


def _cmd_smoke(argv, mw, app):
    win = mw.MainWindow()
    win.show()
    (mw.PROJECT_ROOT / "build").mkdir(exist_ok=True)
    (mw.PROJECT_ROOT / "build" / "startup_marker.txt").write_text("ok", encoding="utf-8")
    QTimer.singleShot(300, app.quit)
    return app.exec()


def run_cli_command(argv: list[str], app) -> int | None:
    """识别并执行 CLI 子命令；不是 CLI 子命令时返回 None 交给 GUI 主流程。"""
    cmd = argv[0] if argv else ""
    known = ("--associate", "--restore", "--uninstall", "--assoc-status", "--export-reg",
             "--version", "--instance-status", "--std-status", "--style-status",
             "--style-export", "--selftest-style", "--selftest-features",
             "--selftest-singlewindow", "--selftest-gui", "--smoke")
    if cmd not in known:
        return None
    import main_window as mw            # 延迟导入：避免与 main_window 形成循环依赖

    if cmd == "--associate":
        report = associations.associate(
            mw.assoc_exe(), exts=_exts_option(argv, associations.EXTENSIONS))
        return emit_result(argv, report)
    if cmd == "--export-reg":
        out = _opt_value(argv, "--out")
        reg = _opt_value(argv, "--reg-out") or associations.project_root() / associations.REG_FILE_NAME
        if out and Path(out).resolve() == Path(reg).resolve():
            return 2
        return emit_result(argv, associations.export_reg(
            _opt_value(argv, "--reg-out"), associations.launcher_exe(),
            _exts_option(argv, associations.REG_DEFAULT_EXTS)))
    if cmd == "--restore":
        return emit_result(argv, associations.restore())
    if cmd == "--uninstall":
        rep = associations.restore()
        rep.update({
            "uninstall": True, "registry_only": True,
            "manual_delete": str(mw.PROJECT_ROOT),
            "note": ("已清理 CppStudio 注册项，可手动删除程序目录。"
                     if rep.get("ok") else "清理未完成，请查看错误和剩余项。"),
        })
        if "--out" not in argv:
            from PySide6.QtWidgets import QMessageBox
            show = QMessageBox.information if rep["ok"] else QMessageBox.warning
            show(None, "CppStudio", rep.get("error", rep["note"]))
        return emit_result(argv, rep)
    if cmd == "--assoc-status":
        result = associations.status()
        if associations._TEST_ID is not None:
            associations._hive()
            result["test_id"] = associations._TEST_ID
        return emit_result(argv, result)
    if cmd == "--version":
        return emit_result(argv, "CppStudio 2.0 (frozen=%s, storage=%s)" %
                           (mw.FROZEN, mw.save_bytes.__module__))
    if cmd == "--instance-status":
        return _cmd_instance_status(argv, mw)
    if cmd == "--std-status":
        return _cmd_std_status(argv, mw)
    if cmd == "--style-status":
        return _cmd_style_status(argv)
    if cmd == "--style-export":
        return _cmd_style_export(argv)
    if cmd == "--selftest-style":
        return _cmd_selftest_style(argv, mw)
    if cmd == "--selftest-features":
        return _cmd_selftest_features(argv, mw)
    if cmd == "--selftest-singlewindow":
        return _cmd_selftest_singlewindow(argv, mw)
    if cmd == "--selftest-gui":
        return _cmd_selftest_gui(argv, mw)
    if cmd == "--smoke":
        return _cmd_smoke(argv, mw, app)
    return None
