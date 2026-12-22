#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""集成自测：编码 / 编译 / 运行 / 调试定位 / 主题 / 缩放 / 快捷键 / 关联 / 打包版启动。

运行: .venv\\Scripts\\python.exe tests\\selftest.py（或双击根目录 自检.bat）

测试夹具全部位于 tests/fixtures/，不依赖开发机桌面或旧工作区；旧 P0 基线回归
仅在设置环境变量 CPPSTUDIO_P0_WORKSPACE 指向旧工程目录时执行，
否则打印 SKIP，不影响本工程自测结果。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 自测期间日志重定向到 .tmp/logs，不污染安装目录 logs/
os.environ.setdefault("CPPSTUDIO_LOG_DIR", str(ROOT / ".tmp" / "logs"))
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from PySide6.QtWidgets import (QApplication, QCheckBox, QLineEdit, QPushButton,
                               QWidget)
from PySide6.QtCore import QPointF, QPoint, QTimer, Qt
from PySide6.QtGui import (QContextMenuEvent, QKeyEvent, QMouseEvent, QTextCursor,
                           QWheelEvent)
from PySide6.QtTest import QTest

import encoding_service as es
import associations
import main_window as mw
import plugins
import scrollbars
import settings_schema as schema
import syntax_theme as st
import style_dialog as sd
from compiler_service import (CXX_STANDARDS, CXX_STANDARD_LABELS,
                              DEFAULT_CXX_STANDARD, LANQIAO_STANDARD, CompilerService,
                              compile_sync, parse_diagnostics, run_sync)
from debug_service import DebugService
from editor import CodeEditor
from main_window import MainWindow

APP = QApplication.instance() or QApplication([])
FIX = ROOT / "tests" / "fixtures" / "encoding"
STYLE_FIX = ROOT / "tests" / "fixtures" / "基准样式.syntax"
EXERCISES_DIR = ROOT / "tests" / "fixtures" / "exercises"
_p0_ws = os.environ.get("CPPSTUDIO_P0_WORKSPACE", "").strip()
WORKSPACE = Path(_p0_ws) if _p0_ws else None
DATA = ROOT / "selftest_data"
OUT = ROOT / "output"
EXE = ROOT / "dist" / "CppStudio" / "CppStudio.exe"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TOOLCHAIN = ROOT / "toolchain" / "MinGW64" / "bin"
RESULTS: list[tuple[bool, str]] = []
UTF8_BOM = b"\xef\xbb\xbf"


def check(cond, label):
    RESULTS.append((bool(cond), label))
    print(("PASS " if cond else "FAIL ") + label)
    return bool(cond)


def run_cli(args, timeout=180):
    """调用打包版 CLI（无控制台输出，统一用 --out 文件取结果）。"""
    out = ROOT / "build" / "cli_result.json"
    if out.exists():
        out.unlink()
    cmd = [str(EXE)] + args + ["--out", str(out)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    data = None
    if out.is_file():
        try:
            data = json.loads(out.read_text(encoding="utf-8"))
        except ValueError:
            data = out.read_text(encoding="utf-8")
    return p, data


# ---------------- 1. 编码服务 ----------------
def test_encoding():
    print("\n=== 1. 编码服务（工具层）===")
    exp = {
        "utf8_nobom_chinese_crlf.cpp": ("UTF-8", "无", "CRLF", "High"),
        "utf8_bom_chinese_crlf.cpp": ("UTF-8", "UTF-8 BOM", "CRLF", "High"),
        "gbk_chinese_crlf.cpp": ("GBK/CP936(ANSI)", "无", "CRLF", "Medium"),
        "ascii_only_crlf.cpp": ("ASCII/UTF-8(编码无关)", "无", "CRLF", "High"),
        "utf8_nobom_chinese_lf.cpp": ("UTF-8", "无", "LF", "High"),
        "utf8_bom_chinese_identifier.cpp": ("UTF-8", "UTF-8 BOM", "CRLF", "High"),
    }
    for name, e in exp.items():
        i = es.detect((FIX / name).read_bytes())
        check((i.encoding, i.bom_name, i.line_ending, i.confidence) == e,
              "判定 %s -> %s/%s" % (name, i.encoding, i.confidence))
    m = es.detect((FIX / "utf8_mixed_gbk.cpp").read_bytes())
    check(m.mixed and m.needs_confirm, "混合编码识别并需确认")
    print("\n=== 2. 保存后回读字节保真 ===")
    for name in list(exp) + ["utf8_mixed_gbk.cpp"]:
        d = (FIX / name).read_bytes(); i = es.detect(d)
        t, i = es.decode_document(d, i)
        check(es.encode_document(t, i, d, t) == d, "sha256 全等 " + name)
    d = (FIX / "utf8_bom_chinese_crlf.cpp").read_bytes(); t0, i0 = es.decode_document(d)
    check(all(es.encode_document(t0, i0, d, t0) == d for _ in range(20)), "20 次循环零漂移")
    for name in ("utf8_nobom_chinese_crlf.cpp", "utf8_bom_chinese_crlf.cpp",
                 "gbk_chinese_crlf.cpp", "utf8_nobom_chinese_lf.cpp"):
        d = (FIX / name).read_bytes(); i = es.detect(d)
        t, i = es.decode_document(d, i)
        edited = t.replace("return 0;", "return 0; // 新增中文注释")
        out = es.encode_document(edited, i, d, t)
        t2, _ = es.decode_document(out)
        eol = b"\r\n" if i.line_ending == "CRLF" else b"\n"
        check("新增中文注释" in t2 and out.startswith(es.BOM_UTF8) == d.startswith(es.BOM_UTF8)
              and out.count(eol) == edited.count("\n"), "编辑保存中文/BOM/换行 " + name)
    check(es.gbk_outside_report("中文🙂𠀀") == 2, "GBK 外字符报告（路线 A 已知限制）")
    check(es.decode_output("中文输出".encode("utf-8")) == "中文输出" and
          es.decode_output("中文输出".encode("gbk")) == "中文输出", "UTF8ThenACP 输出解码")


# ---------------- 2. 编译 / 运行 / 诊断 ----------------
def test_compiler():
    print("\n=== 3. 真实编译与运行（g++ 4.9.2 + -g）===")
    OUT.mkdir(exist_ok=True); DATA.mkdir(exist_ok=True)
    for name, charset in (("utf8_nobom_chinese_crlf.cpp", "UTF-8"),
                          ("utf8_bom_chinese_crlf.cpp", "UTF-8"),
                          ("gbk_chinese_crlf.cpp", "GBK")):
        src = FIX / name; info = es.detect(src.read_bytes())
        r = compile_sync(TOOLCHAIN, OUT, src, info)
        check(r["code"] == 0, "编译 %s" % name)
        check("-finput-charset=" + charset in r["args"] and "-g" in r["args"],
              "字符集与调试信息参数 " + name)
        check("stray" not in r["output"].lower(), "无 BOM 类错误 " + name)
        if r["code"] == 0:
            check("中文输出" in run_sync(r["exe"])["output"], "运行中文输出 " + name)
    print("\n=== 4. 中文路径 / 诊断定位 ===")
    zh = DATA / "中文路径"; zh.mkdir(parents=True, exist_ok=True)
    src = zh / "中文源码.cpp"
    src.write_bytes(es.BOM_UTF8 +
                    '#include <iostream>\r\nint main(){ std::cout << "中文路径输出" << std::endl; return 0; }\r\n'.encode("utf-8"))
    r = compile_sync(TOOLCHAIN, OUT, src, es.detect(src.read_bytes()))
    check(r["code"] == 0, "中文路径编译")
    if r["code"] == 0:
        check("中文路径输出" in run_sync(r["exe"], zh)["output"], "中文路径运行输出")
    bad = DATA / "diag.cpp"; bad.write_text("int main(){ return 未定义; }\n", encoding="utf-8")
    r = compile_sync(TOOLCHAIN, OUT, bad, es.detect(bad.read_bytes()))
    check(r["code"] != 0 and any(d.line >= 1 for d in parse_diagnostics(r["output"])),
          "错误诊断含行号")


# ---------------- 2b. C++11 练习夹具（本地、稳定，不依赖桌面文件）----------------
# (夹具文件名, 编码, stdin, 期望输出子串元组)
EXERCISES = (
    ("gbk_cpp11_sum.cpp", "GBK", "5\n1 2 3 4 5\n", ("15",)),
    ("utf8_bits_cpp11.cpp", "UTF-8", "5 2\n5 1 4 2 3\n", ("3 1",)),
    ("utf8_cpp11_queries.cpp", "UTF-8", "5 2\n1 2 3 4 5\n1 2\n2 5\n", ("no", "yes")),
)
PANEL_FIXTURE = "utf8_cpp11_queries.cpp"
PANEL_INPUTS = ("5 2", "1 2 3 4 5", "1 2", "2 5")


def test_exercises():
    print("\n=== 11. C++11 练习夹具实测（编译 / 标准 / 输入 / 输出）===")
    panel_exe = None
    for name, charset, stdin_data, expected in EXERCISES:
        src = EXERCISES_DIR / name
        if not src.is_file():
            check(False, "夹具文件存在 " + name); continue
        info = es.detect(src.read_bytes())
        check(info.codec.lower() == ("gbk" if charset == "GBK" else "utf-8"),
              "编码识别 %s -> %s" % (src.name, info.encoding))
        r = compile_sync(TOOLCHAIN, OUT, src, info)
        check(r["code"] == 0, "编译 %s（C++11 特性）" % src.name)
        check("-std=" + DEFAULT_CXX_STANDARD in r["args"] and "-finput-charset=" +
              ("GBK" if charset == "GBK" else "UTF-8") in r["args"],
              "标准与输入字符集参数 " + src.name)
        if r["code"] != 0:
            print("     诊断:", r["output"][:400]); continue
        p = subprocess.run([str(r["exe"])], input=stdin_data.encode("ascii"),
                           capture_output=True, timeout=15)
        out = p.stdout.decode("utf-8", "replace")
        check(p.returncode == 0 and all(x in out for x in expected),
              "喂入 stdin 运行 %s -> %s" % (src.name, repr(out.strip())))
        if name == PANEL_FIXTURE:
            panel_exe = r["exe"]
    # 反证根因：不加 -std=c++11 时 TDM-GCC 4.9.2 默认 gnu++98 会编译失败
    c11 = DATA / "c11_probe.cpp"
    c11.parent.mkdir(parents=True, exist_ok=True)
    c11.write_text("using ll=long long;\nint main(){ ll x=0; return (int)x; }\n", encoding="utf-8")
    r98 = compile_sync(TOOLCHAIN, OUT, c11, es.detect(c11.read_bytes()), std="gnu++98")
    r11 = compile_sync(TOOLCHAIN, OUT, c11, es.detect(c11.read_bytes()), std=LANQIAO_STANDARD)
    check(r98["code"] != 0 and r11["code"] == 0,
          "gnu++98 失败 / c++11 通过（蓝桥杯标准修复依据）")
    # 不使用 ConsolePauser.exe；暂停由 cmd 内建 pause 完成，不生成脚本文件
    svc = CompilerService(TOOLCHAIN, OUT)
    check(not (TOOLCHAIN / "ConsolePauser.exe").is_file() and
          svc.console_temp_files() == [], "无 ConsolePauser 副本、无命令行脚本文件")
    check(not hasattr(svc, "console_pauser"), "编译服务未使用 ConsolePauser 程序")
    # 输出面板模式：write_stdin 把输入栏内容喂给 cin
    if panel_exe:
        got = {"out": [], "done": False}
        svc2 = CompilerService(TOOLCHAIN, OUT)
        svc2.output.connect(lambda k, t: got["out"].append(t))
        svc2.finished.connect(lambda k, c: got.update(done=True, code=c))
        ok = svc2.run(panel_exe)
        check(ok, "输出面板模式启动程序")
        if ok:
            for line in PANEL_INPUTS:
                svc2.write_stdin(line)
            t0 = time.monotonic()
            while time.monotonic() - t0 < 10 and not got["done"]:
                APP.processEvents(); time.sleep(0.01)
            text = "".join(got["out"])
            check(got["done"] and "yes" in text and "no" in text,
                  "输入栏 write_stdin 驱动 cin -> %s" % repr(text.strip()[-120:]))
            svc2.stop()


# ---------------- 2c. C++ 标准 / 蓝桥杯预设 / 窗口关闭清理 ----------------
def test_std_and_cleanup():
    print("\n=== 12. C++ 标准支持 / 蓝桥杯预设 / 命令行窗口清理 ===")
    # 1) 实测每个标准的 __cplusplus 宏，明确工具链支持范围
    probe = ROOT / ".tmp" / "std_probe.cpp"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text("#include <iostream>\nint main(){ std::cout << __cplusplus; return 0; }\n",
                     encoding="utf-8")
    macros = {"c++98": "199711", "gnu++98": "199711", "c++11": "201103",
              "gnu++11": "201103", "c++14": "201300", "gnu++14": "201300"}
    for std, macro in macros.items():
        r = compile_sync(TOOLCHAIN, OUT, probe, es.detect(probe.read_bytes()), std=std)
        val = run_sync(r["exe"], timeout_ms=10000)["output"].strip() if r["code"] == 0 else "?"
        check(r["code"] == 0 and val == macro,
              "-std=%s 可用，__cplusplus=%s" % (std, val))
    r17 = compile_sync(TOOLCHAIN, OUT, probe, es.detect(probe.read_bytes()), std="c++17")
    check(r17["code"] != 0, "C++17 不被 TDM-GCC 4.9.2 支持（不会误选）")
    # 2) 蓝桥杯典型代码：bits/stdc++.h / using / auto / lambda / 初始化列表 / 范围for /
    #    to_string / nullptr / long long，严格 ISO C++11 下编译运行
    lq = ROOT / ".tmp" / "lanqiao_probe.cpp"
    lq.write_text(
        "#include <bits/stdc++.h>\nusing namespace std;\nusing ll = long long;\n"
        "int main(){ auto f=[](int x){return x*2;}; vector<int> v={1,2,3};\n"
        " int s=0; for(int x:v) s+=f(x); string t=to_string(s); int* p=nullptr;\n"
        " ll big=1LL<<40; cout<<t<<\" \"<<(p==nullptr)<<\" \"<<big<<endl; return 0; }\n",
        encoding="utf-8")
    rl = compile_sync(TOOLCHAIN, OUT, lq, es.detect(lq.read_bytes()), std=LANQIAO_STANDARD)
    out_lq = run_sync(rl["exe"], timeout_ms=10000)["output"] if rl["code"] == 0 else rl["output"]
    check(rl["code"] == 0 and "12 1 1099511627776" in out_lq,
          "蓝桥杯典型 C++11 代码在 -std=c++11 下编译并运行")
    r98 = compile_sync(TOOLCHAIN, OUT, lq, es.detect(lq.read_bytes()), std="c++98")
    check(r98["code"] != 0, "同样代码在 C++98 下编译失败（标准确实生效）")
    # 3) 配置切换：settings.json -> CLI --std-status -> 真正编译命令
    p, d = run_cli(["--std-status"])
    check(isinstance(d, dict) and d.get("cxx_standard") == LANQIAO_STANDARD and
          d.get("cxx_preset") == "蓝桥杯专用" and
          "-std=" + LANQIAO_STANDARD in d.get("compile_command", ""),
          "配置为蓝桥杯专用，编译命令含 -std=c++11")
    check(isinstance(d, dict) and d.get("console_temp_files") == [],
          "配置状态无命令行临时文件")
    sf = ROOT / "settings.json"
    orig = sf.read_text(encoding="utf-8")
    try:
        s = json.loads(orig)
        s.update(cxx_standard="gnu++14", cxx_preset="自定义")
        sf.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        p2, d2 = run_cli(["--std-status"])
        check(isinstance(d2, dict) and d2.get("cxx_standard") == "gnu++14" and
              "-std=gnu++14" in d2.get("compile_command", ""),
              "切换到 gnu++14 后编译命令随配置改变")
        s.update(cxx_standard=LANQIAO_STANDARD, cxx_preset="蓝桥杯专用")
        sf.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        p3, d3 = run_cli(["--std-status"])
        check(isinstance(d3, dict) and "-std=" + LANQIAO_STANDARD in d3.get("compile_command", ""),
              "切回蓝桥杯专用后命令恢复 -std=c++11")
    finally:
        sf.write_text(orig, encoding="utf-8")
    # 4) 临时控制台窗口：结束后保留窗口、输出同步面板、停止后无残留
    probe_src = ROOT / ".tmp" / "console_probe.cpp"
    probe_src.parent.mkdir(parents=True, exist_ok=True)
    probe_src.write_text('#include <cstdio>\nint main(){ printf("CONSOLE_OUTPUT_OK\\n"); '
                         'return 0; }\n', encoding="utf-8")
    rc = compile_sync(TOOLCHAIN, OUT, probe_src, es.detect(probe_src.read_bytes()))
    check(rc["code"] == 0, "控制台输出探针编译")
    quick = OUT / "console_probe.exe"                 # 立即退出且有明确输出
    waiter_src = ROOT / ".tmp" / "cleanup_wait.cpp"   # 等待 stdin 的长命程序
    waiter_src.write_text("#include <iostream>\nint main(){int x; std::cin>>x; "
                          "std::cout<<x; return 0;}\n", encoding="utf-8")
    rw = compile_sync(TOOLCHAIN, OUT, waiter_src, es.detect(waiter_src.read_bytes()))
    svc = CompilerService(TOOLCHAIN, OUT)
    got = []
    svc.output.connect(lambda k, t: got.append(t))
    before = set(p.name for p in OUT.iterdir())
    ok = svc.run_console(quick)
    check(ok and svc._console_proc is not None, "独立控制台窗口启动")
    t0 = time.monotonic()
    while time.monotonic() - t0 < 15 and "CONSOLE_OUTPUT_OK" not in "".join(got):
        APP.processEvents(); time.sleep(0.02)
    panel_text = "".join(got)
    check("CONSOLE_OUTPUT_OK" in panel_text, "程序实际输出同步到「程序输出」面板")
    check("无暂停器" not in panel_text and "已打开独立命令行窗口" not in panel_text,
          "面板不再显示无关占位文本")
    check(svc._console_proc is not None and svc._console_proc.poll() is None,
          "程序结束后控制台保留（pause 等待按键）")
    killed = svc.cleanup_console()
    check(killed and svc._console_proc is None, "停止后进程树终止并回收")
    check(svc.console_temp_files() == [] and set(p.name for p in OUT.iterdir()) == before,
          "临时日志已清理，运行前后文件集合不变")
    tl = subprocess.run(["tasklist", "/FI", "IMAGENAME eq console_probe.exe"],
                        capture_output=True, text=True, errors="replace").stdout
    check("console_probe.exe" not in tl, "任务列表无残留程序进程")
    if rw["code"] == 0:
        ok2 = svc.run_console(rw["exe"])
        check(ok2 and svc._console_proc is not None, "启动等待输入的程序（模拟窗口挂着）")
        killed2 = svc.cleanup_console()
        check(killed2 and svc._console_proc is None, "关闭窗口/停止后进程树已终止并回收")
        tl2 = subprocess.run(["tasklist", "/FI", "IMAGENAME eq cleanup_wait.exe"],
                             capture_output=True, text=True, errors="replace").stdout
        check("cleanup_wait.exe" not in tl2, "无残留子进程（关闭窗口后完全消失）")
    check(svc.console_temp_files() == [] and svc._temp_files == [],
          "临时文件登记表清空，无命令行脚本/日志残留")


# ---------------- 3. 调试定位（gdb MI2）----------------
def test_debug():
    print("\n=== 5. 调试定位（gdb 7.8.1 MI2）===")
    src = DATA / "debug_sample.cpp"
    src.write_text('#include <iostream>\nint main() {\n    int count = 3;\n'
                   '    std::cout << "调试定位测试" << std::endl;\n    return 0;\n}\n',
                   encoding="utf-8")
    r = compile_sync(TOOLCHAIN, OUT, src, es.detect(src.read_bytes()))
    check(r["code"] == 0, "调试样例编译")
    if r["code"] != 0:
        return
    d = DebugService(TOOLCHAIN)
    got = {"lines": [], "vars": [], "states": [], "out": []}
    d.line_changed.connect(lambda f, l: got["lines"].append((f, l)))
    d.variables.connect(lambda rows: got["vars"].extend(rows))
    d.state.connect(lambda s: got["states"].append(s))
    d.output.connect(lambda t: got["out"].append(t))
    # 手动驱动事件，避免与 compile_sync 的嵌套 exec 相互抢 quit 信号
    d.start(r["exe"], src, [4])
    t0 = time.monotonic()
    while time.monotonic() - t0 < 20 and not got["lines"]:
        APP.processEvents(); time.sleep(0.01)
    d.pump(1.5)
    check(any(l == 4 for _, l in got["lines"]), "断点命中并定位到第 4 行 %s" % got["lines"])
    check(any(n == "count" for n, _ in got["vars"]), "局部变量 count 可读 %s" % got["vars"][:6])
    check("stopped" in got["states"], "调试状态 stopped")
    d.stop()


# ---------------- 3.5 暗色主题样式文件 / 自定义修改区域 / 导出栏 ----------------
def test_style():
    print("\n=== 5.5 暗色主题样式文件（与基准样式.syntax 变量结构一致）===")
    f = st.default_path()
    check(f.is_file(), "样式文件存在 " + str(f.name))
    raw_bytes = f.read_bytes()
    raw_theme = raw_bytes.decode("utf-8")
    check(not raw_bytes.startswith(UTF8_BOM) and b"\r\n" in raw_bytes and
          b"\n" not in raw_bytes.replace(b"\r\n", b""),
          "样式文件 UTF-8 无 BOM + CRLF（纯 CRLF 换行）")
    check("Users" not in raw_theme and "AppData" not in raw_theme and "ZK" not in raw_theme,
          "样式文件头已脱敏（不含本机用户名/路径）")
    m = st.SyntaxTheme.load()
    src = STYLE_FIX
    check(src.is_file(), "基准参数夹具随项目自检提供（tests/fixtures，不含本机路径）")
    s = st.SyntaxTheme.load(src)
    check(list(s.attributes) == list(m.attributes) and list(s.states) == list(m.states),
          "20 个变量键名与顺序一致（14 语法属性 + 6 组件状态）")
    check(s.attributes == m.attributes and s.states == m.states,
          "[Editor.Custom] 全部取值与参数文件完全一致")
    check(len(m.modify) == 14 and all(k in s.attributes or k in s.states for k in m.modify),
          "样式自定义修改区域：14 个关键参数且键名属于原变量集")
    check(all(m.modify[k] == (s.attributes.get(k) or s.states.get(k)) for k in m.modify),
          "自定义区初值与原参数一致（配色关系不变）")
    check(m.export_cfg.get("Format", "").startswith("Dev-C++ 5.11") and
          m.export_cfg.get("ColorNotation") == "BGR" and
          m.export_cfg.get("LineEnding") == "CRLF", "导出栏设置完整")
    check(m.params.get("Preset") == "CppStudio_Dark" and
          m.params.get("SelectedAttribute") == "Assembler"
          and m.params.get("UseSyntaxHighlighting") == "1" and
          m.params.get("ForegroundCustom") == "1" and m.params.get("BackgroundCustom") == "1",
          "组件状态复现（预设/选中属性/语法加亮/Custom 前景背景）")
    c = m.scheme()
    exp = {"background": "#171717", "foreground": "#FFFFFF", "keyword": "#FF8A44",
           "comment": "#6DAB78", "preprocessor": "#FF75FC", "string": "#FF5300",
           "identifier": "#44A6FF", "number": "#4AFBAF", "gutter_bg": "#001111",
           "gutter_fg": "#80FFFF", "selection": "#4E5F1C", "breakpoint": "#41AD00",
           "error_line": "#C22026", "debug_line": "#008E99"}
    check(all(c[k] == v for k, v in exp.items()), "BGR 解码与截图视觉层级一致 %d 项" % len(exp))
    check(m.text().replace("\r\n", "\n") == f.read_text(encoding="utf-8").replace("\r\n", "\n"),
          "序列化往返逐字节一致（导出格式可再解析）")
    d = sd.StyleCustomDialog()
    check(d.list.count() == 20 and len(d.param_buttons) == 14 and
          len(d.preview.extraSelections()) == 4, "自定义面板：属性列表/关键参数/组件状态预览")
    check("#171717" in d.preview.styleSheet() and d.highlighter.s["keyword"] == "#FF8A44",
          "自定义面板即时预览为暗色且关键字色正确")
    d.model.set_color("Reserved Word", 0, "#112233")
    d.refresh_controls(); d.refresh_preview()
    check(d.highlighter.s["keyword"] == "#112233", "关键样式参数调整即时生效")
    probe = ROOT / "build" / "style_export_probe.syntax"
    d.ed_file.setText(str(probe)); d.export_current()
    check(probe.is_file() and st.SyntaxTheme.load(probe).color("Reserved Word", 0) == "#112233",
          "导出当前配置并回读一致")
    check(st.SyntaxTheme.load().color("Reserved Word", 0) == "#FF8A44",
          "面板调整不污染交付样式文件")
    d.close()
    if EXE.is_file():
        p, a = run_cli(["--style-status"])
        check(isinstance(a, dict) and a.get("structure_matches_source") is True and
              a.get("scheme", {}).get("background") == "#171717",
              "打包版读取样式文件且结构与参数文件一致")
        p, r = run_cli(["--selftest-style"])
        check(isinstance(r, dict) and all(r.values()),
              "打包版自定义/导出/暗色编辑区功能 %s" % ([k for k, v in (r or {}).items() if not v] or "全部通过"))


# ---------------- 4. GUI / 主题 / 缩放 / 快捷键 ----------------
def test_ctrl_wheel():
    print("\n=== 6. Ctrl+滚轮缩放与文字样式 ===")
    w = MainWindow(settings=mw.fresh_settings(), persist_window=False); w.new_file(); e = w.editor(); f0 = e.base_size
    ev = QWheelEvent(QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, 120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
                     Qt.ScrollPhase.NoScrollPhase, False)
    e.wheelEvent(ev)
    check(e.base_size > f0, "Ctrl+滚轮放大 (%d -> %d)" % (f0, e.base_size))
    e.set_editor_font("Courier New", 13, True)
    check(e.font().bold() and e.base_size == 13, "文字样式/字号可选择")
    w.close()


def test_editor_features():
    print("\n=== 6b. Ctrl+/ 行注释 / 行号栏左键滑动选行 / 输出区折叠 ===")
    app = QApplication.instance() or QApplication([])
    # 注释高亮：整行注释的 "//" 须与注释正文同色，且不得误染字符串内的 "//"
    from PySide6.QtGui import QTextDocument
    from editor import CppHighlighter
    import theme as _theme

    def _colors(text, name):
        doc = QTextDocument(); doc.setPlainText(text)
        hi = CppHighlighter(doc, name)
        calls = []
        orig = hi.setFormat
        def rec(start, count, fmt):
            calls.append((start, count, fmt.foreground().color().name().lower()))
            orig(start, count, fmt)
        hi.setFormat = rec
        hi.highlightBlock(text)
        arr = [None] * len(text)
        for st, cnt, col in calls:
            for k in range(st, st + cnt):
                if 0 <= k < len(text): arr[k] = col
        return arr

    for _name in ("Dev-C++ 5.11 默认", "深色主题"):
        _c = _theme.scheme(_name)["comment"].lower()
        _line = "// 初始化"
        _arr = _colors(_line, _name)
        check(_arr[0] == _arr[1] == _arr[3] == _c,
              "%s 注释符 // 与正文同色" % _name)
        _u = 'const char* u = "http://x";'
        _arr2 = _colors(_u, _name)
        _i = _u.index("//")
        check(_arr2[_i] == _theme.scheme(_name)["string"].lower(),
              "%s 字符串内 // 不被误染成注释色" % _name)
        # 预处理指令行整行同色：#include/#define 后的关键字、头文件、数字不再变色
        _p = _theme.scheme(_name)["preprocessor"].lower()
        for _pp in ("#include <bits/stdc++.h>", "#define int long long",
                    "   #define PI 3.14"):
            _pa = _colors(_pp, _name)
            check(all(_x == _p for _x in _pa),
                  "%s 预处理行整行同色: %s" % (_name, _pp.strip()))

    e = CodeEditor()
    e.setPlainText("int a;\n    int b;\n\n    // int c;\n")
    c = QTextCursor(e.document().findBlockByNumber(1))
    c.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, 4)
    e.setTextCursor(c)
    r = e.toggle_comment()
    check(r["lines"] == [2] and r["changed"] == [2], "Ctrl+/ 未选中只处理当前行")
    check(e.toPlainText().split("\n")[1] == "//     int b;", "注释符统一放行首，原缩进保留在后面")
    check(e.textCursor().position() - e.textCursor().block().position() == 7,
          "添加后光标列随之平移 (4 -> 7)")
    e.toggle_comment()
    check(e.toPlainText().split("\n")[1] == "    int b;" and
          e.textCursor().position() - e.textCursor().block().position() == 4,
          "再次 Ctrl+/ 取消注释且光标列还原 (7 -> 4)")

    check(e.select_line_range(1, 4) == (1, 4), "整行选区覆盖 1-4 行")
    r = e.toggle_comment()
    check(r["lines"] == [1, 2, 3, 4] and not r["remove"], "多行选区批量加行注释")
    ls = e.toPlainText().split("\n")
    check(ls[0] == "// int a;" and ls[1] == "//     int b;" and ls[2] == "" and
          ls[3] == "    // int c;", "统一放行首 / 空行不加 / 缩进后注释不产生 // //")
    check(e.textCursor().hasSelection(), "操作后选区保留")
    r = e.toggle_comment()
    check(r["remove"] and e.toPlainText().split("\n")[3] == "    int c;",
          "全部已注释时整段取消（兼容行首 // 与缩进后 // 两种写法）")
    e.setPlainText("  // a\n    // b\n  //c\n")
    e.select_line_range(1, 3); e.toggle_comment()
    check(e.toPlainText().split("\n")[:3] == ["  a", "    b", "  c"],
          "不同缩进的全注释段可整体取消（历史缩进后注释兼容）")
    e.setPlainText("int u;\n"); e.toggle_comment(); e.undo()
    check(e.toPlainText() == "int u;\n", "批量注释属单次撤销")

    e.setPlainText("l1\nl2\nl3\nl4\nl5\n")
    a = e.area

    def mev(t, y, buttons, button):
        return QMouseEvent(t, QPointF(3, y), QPointF(3, y), button, buttons,
                           Qt.KeyboardModifier.NoModifier)

    a.mousePressEvent(mev(QMouseEvent.Type.MouseButtonPress, 1,
                          Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    a.mouseMoveEvent(mev(QMouseEvent.Type.MouseMove, 40,
                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    check(e.gutter_drag_range == (1, 3), "行号栏左键滑动高亮划过的行")
    c = e.textCursor()
    check(c.hasSelection() and
          e.document().findBlock(c.selectionStart()).blockNumber() == 0 and
          e.document().findBlock(c.selectionEnd()).blockNumber() == 2,
          "整行选中光标划过的 1-3 行")
    a.mouseReleaseEvent(mev(QMouseEvent.Type.MouseButtonRelease, 40,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    check(e.gutter_drag_range is None and e.textCursor().hasSelection(),
          "松开左键后高亮消失、选区保留")
    r = e.toggle_comment()
    check(r["lines"] == [1, 2, 3] and
          e.toPlainText().split("\n")[:3] == ["// l1", "// l2", "// l3"],
          "左键滑动选行后可直接 Ctrl+/ 批量注释，不多注释第 4 行")
    got = []
    e.breakpoint_toggled.connect(got.append)
    a.mousePressEvent(mev(QMouseEvent.Type.MouseButtonPress, 1,
                          Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    a.mouseReleaseEvent(mev(QMouseEvent.Type.MouseButtonRelease, 1,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    check(got == [1], "行号栏左键单击（不拖动）仍用于切换断点")

    w = MainWindow(settings=mw.fresh_settings(), persist_window=False)
    check(w.out_dock.isHidden() and not w.acts["outdock"].isChecked(),
          "启动与文件打开时输出区默认折叠")
    w.set_output_dock_visible(True)
    check(not w.out_dock.isHidden() and w.acts["outdock"].isChecked(),
          "视图菜单 / 功能栏 / X 按钮可手动展开")
    DATA.mkdir(parents=True, exist_ok=True)
    probe_src = DATA / "open_probe.cpp"
    probe_src.write_text("int main() { return 0; }\n", encoding="utf-8")
    w.open_file(probe_src, ask=False)
    check(w.out_dock.isHidden() and not w.acts["outdock"].isChecked(),
          "打开文件时恢复折叠（仍可手动重新展开）")
    w.ensure_saved = lambda: True
    w.service.compile = lambda *a, **k: None
    w.compile_current()
    check(not w.out_dock.isHidden() and w.acts["outdock"].isChecked(),
          "编译/运行/调试产生结果时自动展开并同步菜单状态")
    w.show(); app.processEvents()
    ed = w.editor(); ed.setPlainText("int k;\n"); ed.setFocus(); app.processEvents()
    QTest.keyClick(ed, Qt.Key_Slash, Qt.KeyboardModifier.ControlModifier); app.processEvents()
    check(ed.toPlainText() == "// int k;\n", "真实 Ctrl+/ 按键触发（QAction 快捷键）")
    QTest.keyClick(ed, Qt.Key_Slash, Qt.KeyboardModifier.ControlModifier); app.processEvents()
    check(ed.toPlainText() == "int k;\n", "再按一次取消注释（无重复切换）")
    ed.setPlainText("int m;\n")
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key_Slash,
                               Qt.KeyboardModifier.ControlModifier, "/"))
    check(ed.toPlainText() == "// int m;\n", "编辑器 keyPressEvent 兜底路径生效")
    w.close()


def test_gutter_drag():
    """左键拖动选行：上下双向、单击仍切断点、右键菜单恢复、捕获释放、越界滚动。"""
    print("\n=== 6c. 行号栏左键拖动双向选行 / 单击断点 / 右键菜单 ===")
    e = CodeEditor()
    e.setPlainText("".join("s%03d\n" % i for i in range(1, 121)))
    a, lh = e.area, e.fontMetrics().height()

    def mev(t, y, buttons, button, x=3):
        return QMouseEvent(t, QPointF(x, y), QPointF(x, y), button, buttons,
                           Qt.KeyboardModifier.NoModifier)

    def sel():
        c = e.textCursor()
        return (e.document().findBlock(c.selectionStart()).blockNumber() + 1,
                e.document().findBlock(c.selectionEnd()).blockNumber() + 1)

    check(a.contextMenuPolicy() == Qt.ContextMenuPolicy.DefaultContextMenu,
          "右键恢复标准菜单策略，选行改由左键负责")
    got = []
    e.breakpoint_toggled.connect(got.append)
    a.mousePressEvent(mev(QMouseEvent.Type.MouseButtonPress, lh * 10,
                          Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    check(QWidget.mouseGrabber() is a and not a.is_dragging(),
          "左键按下即捕获鼠标，但尚未进入拖动")
    a.mouseMoveEvent(mev(QMouseEvent.Type.MouseMove, lh * 10 + 2,
                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    check(not a.is_dragging() and e.gutter_drag_range is None,
          "阈值内抖动不误触发选行")
    a.mouseReleaseEvent(mev(QMouseEvent.Type.MouseButtonRelease, lh * 10 + 2,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    check(got == [10] and QWidget.mouseGrabber() is None,
          "左键单击（不拖动）切换断点并释放捕获")

    a.mousePressEvent(mev(QMouseEvent.Type.MouseButtonPress, lh * 10,
                          Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton))
    # x=120 模拟指针横向漂移到编辑区，捕获后事件仍送回行号栏
    a.mouseMoveEvent(mev(QMouseEvent.Type.MouseMove, lh * 4,
                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, 120))
    check(a.is_dragging() and e.gutter_drag_range == (4, 10) and sel() == (4, 10),
          "向上拖动：起始行到结束行整行选中")
    check(e.textCursor().position() < e.textCursor().anchor(),
          "向上拖动保留选区方向（光标在首行）")
    a.mouseMoveEvent(mev(QMouseEvent.Type.MouseMove, lh * 16,
                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, 120))
    check(e.gutter_drag_range == (10, 16) and sel() == (10, 16),
          "反向向下拖动同样以起始行为锚点选中 10-16 行")
    ce = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(3, 40), QPoint(3, 40))
    e.contextMenuEvent(ce)
    check(ce.isAccepted() and QApplication.activePopupWidget() is None,
          "拖动期间编辑器右键菜单被抑制，不抢占鼠标")
    a.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse,
                                         QPoint(3, 40), QPoint(3, 40)))
    # 拖出下边界：自动滚动后选区继续延伸
    vh = e.viewport().height()
    scroll0 = e.verticalScrollBar().value()
    a.mouseMoveEvent(mev(QMouseEvent.Type.MouseMove, vh + 60,
                         Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton))
    check(a._scroll_timer.isActive(), "拖出视口边界时启动自动滚动")
    a._auto_scroll_step()
    check(e.verticalScrollBar().value() > scroll0 and
          e.gutter_drag_range[1] > 16, "越界向下自动滚动并延伸选区")
    a.mouseReleaseEvent(mev(QMouseEvent.Type.MouseButtonRelease, vh + 60,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    check(not a.is_dragging() and not a._scroll_timer.isActive() and
          QWidget.mouseGrabber() is None and e.gutter_drag_range is None,
          "松开左键释放捕获、停滚动、清高亮")
    check(e.textCursor().hasSelection(), "松开后文本选区保留")
    check(got == [10], "拖动选行不会误加断点")
    # 非拖动期间行号栏右键显示编辑器标准菜单
    QTest.qWait(450)                # 等拖动后的短暂菜单抑制期结束
    shown = []

    def close_menu():
        m = QApplication.activePopupWidget()
        shown.append(m is not None)
        if m:
            m.close()

    QTimer.singleShot(60, close_menu)
    cme = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(3, 40), QPoint(3, 40))
    a.contextMenuEvent(cme)
    QTest.qWait(120)
    check(shown == [True] and cme.isAccepted(), "行号栏右键转发为编辑器标准菜单")
    # 边框 2px 处的左键按下转发到行号栏（先显示以得到真实的行号栏几何）
    e.show(); APP.processEvents()
    p = QPointF(1, lh * 3)
    e.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, p, p,
                                  Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                  Qt.KeyboardModifier.NoModifier))
    check(QWidget.mouseGrabber() is a and e.gutter_drag_range is None,
          "窗口左边框内左键也算行号栏按下")
    a.mouseReleaseEvent(mev(QMouseEvent.Type.MouseButtonRelease, lh * 3,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    e.close()


def test_window_state():
    """退出保存窗口位置/大小，下次启动恢复；非法状态回落默认尺寸。"""
    print("\n=== 6d. 窗口位置与大小持久化 ===")
    probe = ROOT / "build" / "window_state_probe.json"
    probe.parent.mkdir(parents=True, exist_ok=True)
    if probe.exists():
        probe.unlink()
    old = mw.SETTINGS_FILE
    mw.SETTINGS_FILE = probe
    try:
        cfg = mw.load_settings()
        cfg["window_geometry"] = {"x": 120, "y": 90, "width": 1000, "height": 640,
                                  "maximized": False}
        w = MainWindow(settings=dict(cfg))
        check(w.window_state_restored and
              (w.geometry().x(), w.geometry().y(), w.geometry().width(),
               w.geometry().height()) == (120, 90, 1000, 640), "启动时恢复已保存的窗口状态")
        w.resize(940, 620); w.move(150, 110)
        w.show(); APP.processEvents(); w.close()
        saved = json.loads(probe.read_text(encoding="utf-8"))["window_geometry"]
        check(saved["width"] == 940 and saved["height"] == 620 and
              saved["x"] == 150, "关闭时保存当前窗口位置与大小")
        w2 = MainWindow(persist_window=False)          # 等价于下次启动
        check(w2.window_state_restored and
              (w2.geometry().x(), w2.geometry().y(), w2.geometry().width(),
               w2.geometry().height()) ==
              (saved["x"], saved["y"], saved["width"], saved["height"]),
              "下次启动恢复上次保存值，不重置为 1120x720")
        w2.close()
        for label, bad in (("缺失", None),
                           ("损坏", {"x": "oops", "y": 1}),
                           ("屏幕外", {"x": -9000, "y": -9000,
                                      "width": 900, "height": 600})):
            c = dict(cfg); c["window_geometry"] = bad
            w3 = MainWindow(settings=c, persist_window=False)
            check(not w3.window_state_restored and
                  w3.geometry().width() == 1120 and w3.geometry().height() == 720,
                  "%s状态安全回落默认尺寸" % label)
            w3.close()
        c = dict(cfg); c["window_geometry"] = {"x": 100, "y": 100, "width": 900,
                                               "height": 600, "maximized": True}
        w4 = MainWindow(settings=c, persist_window=False)
        check(bool(w4.windowState() & Qt.WindowState.WindowMaximized) and
              w4.normalGeometry().width() == 900, "最大化状态及还原尺寸一并恢复")
        w4.close()
        check(mw.capture_window_state(w4)["maximized"] is True, "窗口状态序列化含最大化标记")
    finally:
        mw.SETTINGS_FILE = old
        if probe.exists():
            probe.unlink()


def test_save_and_reveal():
    """新建文件首次保存自选路径 + 文件标签栏右键打开所在文件夹（源码侧，不弹真实对话框）。"""
    print("\n=== 6e. 新建自选保存路径 / 标签右键定位文件夹 ===")
    import tempfile
    from PySide6.QtWidgets import QFileDialog, QInputDialog
    from PySide6.QtCore import Qt as _Qt

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_selftest_save_"))
    target = tmp / "自建目录" / "答案.cpp"
    old_save = QFileDialog.getSaveFileName
    old_input = QInputDialog.getItem
    QFileDialog.getSaveFileName = lambda *a, **k: (str(target), "*.cpp")
    QInputDialog.getItem = lambda *a, **k: ("UTF-8 无 BOM", True)
    try:
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        win.new_file()
        d = win.doc()
        check(d.untitled is True, "新建文档标记为未命名（首次保存须自选路径）")
        check(win.save_current() is True, "未命名文档首次保存走另存为并返回成功")
        check(target.is_file(), "文件落盘到用户自选目录（非项目根占位路径）")
        check(d.untitled is False and d.path == target, "保存后清除未命名标记并采用新路径")
        check(Path(win.settings["last_dir"]) == target.parent, "记住保存目录供下次使用")
        saved_bytes = target.read_bytes()
        check(b"".join(saved_bytes.split(b"\r\n")) == b"" and
              b"int main" not in saved_bytes and "中文输出".encode("utf-8") not in saved_bytes,
              "自选路径保存后为空白文件（仅末尾 CRLF，无模板内容）")
        from encoding_service import decode_document
        decoded, _ = decode_document(saved_bytes, es.detect(saved_bytes))
        check(decoded.replace("\n", "") == "", "空白文件重新读取不产生多余内容")
        # 右键菜单：已落盘文件可用，未命名文件禁用
        m = win.build_tab_context_menu(win.tabs.currentIndex())
        acts = {a.text(): a for a in m.actions()}
        reveal = acts.get("在资源管理器中打开所在文件夹")
        check(reveal is not None and reveal.isEnabled(), "已保存文件右键菜单含可用「打开所在文件夹」")
        check(callable(win.reveal_in_folder), "reveal_in_folder 处理器存在")
        check(win.tabs.tabBar().contextMenuPolicy() == _Qt.ContextMenuPolicy.CustomContextMenu,
              "文件标签栏启用自定义右键菜单")
        win.new_file()
        m2 = win.build_tab_context_menu(win.tabs.currentIndex())
        a2 = next(a for a in m2.actions() if a.text() == "在资源管理器中打开所在文件夹")
        check(not a2.isEnabled(), "未保存文件右键「打开所在文件夹」禁用并给出提示")
        check(win.build_tab_context_menu(-1) is None, "标签栏空白处(idx<0)不构造菜单")
        win.close()
    finally:
        QFileDialog.getSaveFileName = old_save
        QInputDialog.getItem = old_input
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def test_autosave_and_problem_jump():
    """运行前自动保存 / 原地覆写保持文件身份 / 问题列表双击定位（Keil5 习惯）。"""
    print("\n=== 6f. 运行前自动保存 / 保存不重置文件位置 / 问题列表双击定位 ===")
    import os
    from PySide6.QtWidgets import QMessageBox, QTableWidgetItem

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_selftest_prob_"))
    src = tmp / "bad.cpp"
    src.write_text("#include <iostream>\nint main() {\n    int x = oops;\n    return 0;\n}\n",
                   encoding="utf-8")
    other = tmp / "other.cpp"
    other.write_text("int a;\nint b;\nint c = oops;\n", encoding="utf-8")
    win = win2 = None
    old_q = QMessageBox.question
    asked = []

    def fake_question(*a, **k):
        asked.append(a)
        return QMessageBox.StandardButton.No

    QMessageBox.question = fake_question
    try:
        win = MainWindow(settings=mw.fresh_settings(), persist_window=False)
        win.open_file(src, ask=False)
        ed = win.editor()
        ed.setPlainText(ed.toPlainText().replace("oops", "42"))
        check(win.doc().dirty is True, "编辑后文档标记为已修改")
        ino_before = os.stat(src).st_ino
        check(win.ensure_saved() is True, "编译/运行前自动保存成功")
        check(not asked, "自动保存不弹确认框")
        check(win.doc().dirty is False, "自动保存后清除已修改标记")
        check("42" in src.read_text(encoding="utf-8"), "修改内容已写入磁盘")
        check(os.stat(src).st_ino == ino_before,
              "原地覆写保持文件身份（桌面图标位置不重置）")
        check(not (tmp / "bad.cpp.tmp").exists(), "保存不产生 .tmp 临时文件")

        win2 = MainWindow(settings=mw.fresh_settings(), persist_window=False)
        win2.open_file(src, ask=False)
        win2._compile_dir = tmp
        win2.show_output_dock()
        win2.bottom_tabs.setCurrentWidget(win2.problem_table)
        win2.problem_table.setRowCount(0)
        win2.problem_table.insertRow(0)
        for c, v in enumerate(("error", "other.cpp", "3:9", "oops 未定义")):
            win2.problem_table.setItem(0, c, QTableWidgetItem(v))
        win2.on_problem_double_click(0, 0)
        check(win2.doc().path.resolve() == other.resolve(),
              "双击问题打开对应文件（相对路径按编译目录解析）")
        check(win2.editor().textCursor().blockNumber() == 2,
              "双击问题定位到错误行（第 3 行）")
        check(not win2.out_dock.isHidden() and
              win2.bottom_tabs.currentWidget() is win2.problem_table,
              "跳转后问题列表保持展开，不立即收起/退出")
        # 编译失败时切到问题列表且保持展开
        win2.on_finished("compile", 1)
        check(not win2.out_dock.isHidden() and
              win2.bottom_tabs.currentWidget() is win2.problem_table,
              "编译失败后问题列表保持展开")
        win2.problem_table.item(0, 1).setText("not_exist.cpp")
        win2.on_problem_double_click(0, 0)
        check(True, "问题文件不存在时安全提示不崩溃")
        win2.on_problem_double_click(99, 0)
        check(True, "越界行号双击安全忽略")
    finally:
        QMessageBox.question = old_q
        if win is not None:
            win.close()
        if win2 is not None:
            win2.close()
        shutil.rmtree(tmp, ignore_errors=True)


def test_packaged():
    print("\n=== 7. 打包版 GUI 与功能自测 ===")
    if not EXE.is_file():
        check(False, "打包版存在 " + str(EXE)); return
    paths = [str(FIX / n) for n in (
        "utf8_nobom_chinese_crlf.cpp", "utf8_bom_chinese_crlf.cpp",
        "gbk_chinese_crlf.cpp", "ascii_only_crlf.cpp", "utf8_mixed_gbk.cpp")]
    p, d = run_cli(["--selftest-gui"] + paths)
    check(p.returncode == 0 and isinstance(d, dict), "打包版 GUI 自检退出正常")
    if not isinstance(d, dict):
        return
    check(d["tabs"] == 5, "打开 5 个单文件标签页")
    sw = d.get("single_window", {})
    check(d.get("single_editor") is True and sw.get("single_editor") is True,
          "单一窗口 / 单一编辑区，无并排视图 %s" % sw)
    check("Ctrl+Shift+V" not in d.get("shortcuts", {}) and
          "Ctrl+Alt+Right" not in d.get("shortcuts", {}), "并排视图快捷键已移除")
    check(not any("项目" in x for x in d["menu_titles"]), "菜单无工程管理器入口 %s" % d["menu_titles"])
    check(d["docks"] == ["输出 / 调试 / 问题"], "无「文件/工程」面板")
    check(d["ui_theme"] == "暗色" and d["editor_scheme"] in
          ("Dev-C++ 5.11 默认", "深色主题"),
          "暗色 UI + 5.11 默认/深色主题编辑区配色（当前 %s）" % d["editor_scheme"])
    check("#FFFFFF" in d["editor_style"], "编辑区 5.11 白底")
    c = d["editor_colors"]
    check(c["keyword"] == "#000080" and c["comment"] == "#008000" and
          c["preprocessor"] == "#800080" and c["string"] == "#0000FF" and
          c["number"] == "#008080" and c["background"] == "#FFFFFF",
          "5.11 默认 VCL 颜色常量 (clNavy/clGreen/clPurple/clBlue/clTeal/clWindow)")
    check(not any("暗色代码" in t for t in d["scheme_action_texts"]),
          "主题菜单已无「暗色代码」%s" % d["scheme_action_texts"])
    check(d["toolbar_icon_size"] == [16, 16], "工具栏 16x16 小图标（参考 5.11）")
    check(d["toolbar_action_count"] <= 12, "工具栏精简：仅 %d 项" % d["toolbar_action_count"])
    check(len(d["feature_groups"]) == 5 and d["feature_action_count"] >= 25,
          "功能栏聚合 %d 组 / %d 项" % (len(d["feature_groups"]), d["feature_action_count"]))
    check(d["run_mode"] == "console" and d["console_temp_files"] == [],
          "默认运行方式=临时控制台窗口（无命令行临时文件）")
    check(d["shortcuts"].get("run_console") == "Ctrl+F10" and len(d["run_mode_actions"]) == 2,
          "Ctrl+F10 控制台运行 + 运行方式切换菜单")
    check(d["panel_input_widget"], "程序输出页含 stdin 输入栏与发送按钮")
    check(d["shortcuts"].get("comment") == "Ctrl+/" and
          d["comment_shortcut"] == "Ctrl+/" and
          "Ctrl+/" in d["action_shortcuts"].values(),
          "Ctrl+/ 行注释动作已注册并标注在菜单")
    check(d["output_dock_visible"] is False and d["output_dock_action_checked"] is False,
          "打包版打开文件后输出区默认折叠")
    check(d["gutter_drag_range"] is None, "行号栏无残留拖动状态")
    check(d.get("tab_context_menu") is True and d.get("has_reveal_handler") is True,
          "文件标签栏右键自定义菜单 + 打开所在文件夹 handler 已就位")
    check(all(d.get(k) is True for k in ("auto_pair", "auto_indent", "indent_guides",
                                        "bracket_match", "comment_at_line_start")),
          "打包版编辑增强开关全部启用")
    check(d.get("cursor_flash_time") == 0 and d.get("replace_shortcut") == "Ctrl+H",
          "打包版光标常亮 + 查找替换快捷键")
    check(d.get("new_file_template") == "空白" and len(d.get("template_options", [])) >= 3
          and set(('<', '\u201c', '\u2018')) <= set(d.get("pair_open_symbols", [])),
          "打包版默认空白模板 / 三组新增成对符号就位")
    check(d.get("scrollbar_mode") == "always" and
          d.get("auto_utf8_on_save") is False and
          "sample_header" in d.get("plugin_ids", []) and d.get("plugin_count", 0) >= 1,
          "打包版滚动条规则=always + 自动转码默认关闭 + 内置插件列表就绪")
    check(d["cxx_standard"] == LANQIAO_STANDARD == DEFAULT_CXX_STANDARD and
          d["cxx_preset"] == "蓝桥杯专用" and
          "-std=" + LANQIAO_STANDARD in d["compile_command"] and
          d["presets"].get("蓝桥杯专用") == LANQIAO_STANDARD,
          "默认蓝桥杯专用 C++11，编译命令含 -std=c++11")
    check(set(d["supported_standards"]) == set(CXX_STANDARDS) and
          len(d["labels"]) == len(CXX_STANDARD_LABELS), "支持的标准列表与说明完整")
    check("CppStudio" in d["window_title"] and d["app_icon"], "新名称与自绘图标生效")
    need = ("new", "open", "save", "compile", "run", "debug", "stop",
            "zoom_in", "toggle_theme")
    check(all(k in d["shortcuts"] for k in need), "快捷键覆盖新建/打开/保存/编译/运行/调试/停止/缩放/主题")
    ac = d["action_shortcuts"]
    check(any(v == "F9" for v in ac.values()) and any(v == "F5" for v in ac.values()),
          "菜单项已标注 F9 编译 / F5 调试")
    for row in d["rows"]:
        check(row["opened"], "GUI 打开 " + row["file"] + " -> " + row["encoding"])
        if row["file"] in ("utf8_nobom_chinese_crlf.cpp", "utf8_bom_chinese_crlf.cpp", "gbk_chinese_crlf.cpp"):
            check(row["has_chinese"], "GUI 中文显示正确 " + row["file"])
        if row["file"] == "utf8_mixed_gbk.cpp":
            check(row["mixed"] is True and row["replace_count"] == 0 and
                  row["has_chinese"],
                  "GUI 混合编码按段解码：UTF-8/GBK 两段中文均正确、无替换符")
    p, f = run_cli(["--selftest-features"])
    check(isinstance(f, dict) and all(f.values()), "缩放/主题/配色/断点/文字样式功能 %s" % f)
    p, swrep = run_cli(["--selftest-singlewindow", str(FIX / "utf8_nobom_chinese_crlf.cpp"),
                        str(FIX / "gbk_chinese_crlf.cpp")])
    check(isinstance(swrep, dict) and swrep.get("tabs_after_two") == 2 and
          all(swrep.get(k) is True for k in (
              "single_editor", "duplicate_no_new_tab", "duplicate_keeps_content",
              "tab_switch", "tab_switch_back")),
          "打包版单窗口：顶部标签切换 / 重复打开复用 %s" % swrep)
    p, inst = run_cli(["--instance-status"])
    check(isinstance(inst, dict) and "owner_pid" in inst and "requests" in inst,
          "打包版提供单实例状态查询")


# ---------------- 5. 注册表关联能力（可逆）----------------
def test_associations():
    print("\n=== 8. 注册表 C/C++ 源文件打开方式关联 ===")
    if not EXE.is_file():
        check(False, "打包版存在（关联目标）"); return
    # 保护用户原有备份：自测反复关联/解除，结束时还原首份备份原文
    bk = ROOT / "associations_backup.json"
    saved = bk.read_bytes() if bk.is_file() else None
    try:
        _test_associations_body()
    finally:
        if saved is not None:
            try:
                if not bk.is_file() or bk.read_bytes() != saved:
                    bk.parent.mkdir(parents=True, exist_ok=True)
                    bk.write_bytes(saved)
            except OSError:
                pass


def _test_associations_body():
    from PySide6.QtGui import QIcon

    def ico_primary(name):
        ic = QIcon(str(ROOT / name))
        if ic.isNull():
            return ""
        img = ic.pixmap(48, 48).toImage()
        if img.isNull():
            return ""
        red = blue = 0
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                if c.alpha() < 60:
                    continue
                if c.red() > max(c.green(), c.blue()) + 30:
                    red += 1
                elif c.blue() > max(c.red(), c.green()) + 30:
                    blue += 1
        if red > 50 and blue == 0:
            return "red"
        if blue > 50 and red == 0:
            return "blue"
        return "other"

    check((ROOT / "header.ico").is_file() and (ROOT / "source.ico").is_file() and
          ico_primary("header.ico") == "red" and ico_primary("source.ico") == "blue",
          "资源管理器图标资源：header.ico 红色 C++ 牌 / source.ico 蓝色 C++ 牌，多尺寸 ICO 可加载")
    # 图标对外接口 v1 冻结：公开函数 / 键列表齐全，文件名统一来自 file_colors（两模块不各写一份）
    import file_colors as fc
    import icons
    try:
        icons.explorer_file_pixmap("green", 16)
        _bad_kind = False
    except ValueError:
        _bad_kind = True
    check(icons.ICON_API_VERSION == "1" and
          all(hasattr(icons, n) for n in icons.__all__) and
          len(icons.__all__) == len(set(icons.__all__)) and
          all(callable(getattr(icons, n)) for n in icons.__all__
              if n not in ("ICON_API_VERSION", "TOOL_ICON_KEYS")) and
          "compile" in icons.TOOL_ICON_KEYS and
          not hasattr(icons, "write_file_ico") and not hasattr(icons, "write_ico") and
          not hasattr(icons, "file_type_pixmap"),
          "图标对外接口 v1 冻结：__all__ 公开函数齐全、工具栏键公开，旧混合接口已移除")
    check(associations.ICON_FILES == {
              associations.PROGID: fc.EXPLORER_ICON_FILES[fc.BLUE],
              associations.HEADER_PROGID: fc.EXPLORER_ICON_FILES[fc.RED]} and
          _bad_kind and
          icons.explorer_file_pixmap(fc.RED, 16).width() == 16 and
          icons.file_tab_pixmap(fc.RED, 16).width() == 16 and
          not icons.file_tab_icon(fc.RED).isNull() and
          not icons.file_tab_icon(None).isNull(),
          "图标接口分工：关联模块从 file_colors 取图标文件名；资源管理器接口仅接受红/蓝，标签图标互不混用")
    check(set(associations.EXTENSIONS) ==
          set(associations.HEADER_EXTS) | set(associations.SOURCE_EXTS) and
          all(associations.progid_for_ext(e) == associations.HEADER_PROGID
              for e in associations.HEADER_EXTS) and
          all(associations.progid_for_ext(e) == associations.PROGID
              for e in associations.SOURCE_EXTS),
          "关联映射：头文件 → CppStudio.Header（红），源文件 → CppStudio.Source（蓝）")
    def openwith_cppstudio():
        """列出当前 FileExts\\<ext>\\OpenWithList 中含 CppStudio.exe 的扩展名。"""
        import winreg
        found = []
        for ext in associations.EXTENSIONS:
            try:
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        associations.USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList") as k:
                    i = 0
                    while True:
                        try:
                            n, v, _t = winreg.EnumValue(k, i); i += 1
                        except OSError:
                            break
                        if (n.lower() != "mrulist" and isinstance(v, str)
                                and v.lower() == "cppstudio.exe"):
                            found.append(ext)
                            break
            except OSError:
                pass
        return found

    run_cli(["--restore"])
    p, a = run_cli(["--associate"])
    check(isinstance(a, dict) and a.get("verified") and a.get("icons_verified")
          and a.get("openwith_registered"),
          "写入 HKCU 关联并校验（ProgID、DefaultIcon 与 OpenWithList）")
    p, st = run_cli(["--assoc-status"])
    if isinstance(st, dict):
        check(all(st[e]["progid"] == associations.PROGID_BY_EXT[e]
                  for e in associations.EXTENSIONS),
              "%d 个 C/C++ 扩展名 ProgID 正确（头文件 CppStudio.Header / 源文件 CppStudio.Source）"
              % len(associations.EXTENSIONS))

        def icon_ok(e):
            name = "header.ico" if e in associations.HEADER_EXTS else "source.ico"
            return (str(ROOT / name).lower() in (st[e].get("icon") or "").lower() and
                    str(ROOT).lower() in (st[e].get("command") or "").lower())

        check(all(icon_ok(e) for e in associations.EXTENSIONS),
              "各扩展名 DefaultIcon 指向 header.ico / source.ico，打开命令指向本目录")
        check(len(openwith_cppstudio()) == len(associations.EXTENSIONS),
              "资源管理器 OpenWithList 已登记全部扩展名的 CppStudio.exe（Win11 不回落「选择应用」）")
        check(".dev" not in st, "未关联 .dev 工程文件")
    run_cli(["--restore"])
    p, st2 = run_cli(["--assoc-status"])
    check(isinstance(st2, dict) and all(st2[e]["progid"] not in associations.PROGIDS
                                        for e in associations.EXTENSIONS) and
          openwith_cppstudio() == [], "解除关联并还原（含清理 OpenWithList 本软件条目）")
    p, ur0 = run_cli(["--uninstall"])
    check(isinstance(ur0, dict) and ur0.get("ok") and ur0.get("uninstall")
          and ur0.get("registry_only") and ur0.get("manual_delete"),
          "--uninstall 返回卸载清理报告（仅注册表 + 手动删除目录）")
    check(isinstance(ur0, dict) and not ur0.get("progid_exists")
          and ur0.get("remaining") == [] and openwith_cppstudio() == [],
          "--uninstall 后无注册表残留（含 OpenWithList 清理）")
    # 备份文件丢失时仍须能清理：模拟器收到分享包后误删备份的情形
    bk = ROOT / "associations_backup.json"
    hidden = ROOT / "build" / "associations_backup_hidden.json"
    run_cli(["--associate"])
    try:
        if bk.is_file():
            hidden.write_bytes(bk.read_bytes())
            bk.unlink()
        p, ur = run_cli(["--uninstall"])
        check(isinstance(ur, dict) and ur.get("ok") and ur.get("backup_available") is False,
              "备份丢失时 --uninstall 仍能清理注册表")
        check(isinstance(ur, dict) and ur.get("progid_removed") is True
              and not ur.get("progid_exists") and ur.get("remaining") == [] and
              ur.get("progids_remaining") == [],
              "两棵 ProgID 子树（Source/Header）自底向上删除 + 全部扩展名默认值清空")
        p, st4 = run_cli(["--assoc-status"])
        check(isinstance(st4, dict) and
              all(st4[e]["progid"] not in associations.PROGIDS
                  for e in associations.EXTENSIONS),
              "卸载后全部 C/C++ 扩展名不再指向 CppStudio.Source / CppStudio.Header")
        p, ur2 = run_cli(["--uninstall"])
        check(isinstance(ur2, dict) and ur2.get("ok") and not ur2.get("progid_exists"),
              "重复卸载幂等（无残留、无报错）")
    finally:
        if hidden.is_file():
            bk.write_bytes(hidden.read_bytes())
            hidden.unlink()
    try:
        import winreg
        hits = []
        for hk, name in ((winreg.HKEY_CURRENT_USER,
                          r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                         (winreg.HKEY_LOCAL_MACHINE,
                          r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")):
            try:
                with winreg.OpenKey(hk, name) as k:
                    i = 0
                    while True:
                        try:
                            s = winreg.EnumKey(k, i); i += 1
                        except OSError:
                            break
                        if "cppstudio" in s.lower():
                            hits.append(s)
            except OSError:
                pass
        check(not hits, "绿色版无安装/卸载注册表项（HKCU + HKLM Uninstall）")
    except ImportError:
        pass
    run_cli(["--associate"])   # 最终交付状态：保持关联
    p, st3 = run_cli(["--assoc-status"])
    check(isinstance(st3, dict) and
          all(st3[e]["progid"] == associations.PROGID_BY_EXT[e]
              for e in associations.EXTENSIONS),
          "交付状态：关联已启用（头文件红图标 / 源文件蓝图标）")


# ---------------- 6. 启动器快速路径 / 启动耗时 / P0 回归 ----------------
def _pe_subsystem(path: Path) -> int:
    """读 PE 可选头 Subsystem：2=GUI，3=CONSOLE。"""
    try:
        data = path.read_bytes()[:4096]
        off = int.from_bytes(data[0x3c:0x40], "little")
        return int.from_bytes(data[off + 24 + 68:off + 24 + 70], "little")
    except (OSError, IndexError):
        return -1


def _count_cppstudio_procs() -> int:
    if sys.platform != "win32":
        return 0
    p = subprocess.run(["tasklist", "/FI", "IMAGENAME eq CppStudio.exe"],
                       capture_output=True, text=True, errors="replace")
    return p.stdout.count("CppStudio.exe")


def test_launcher_fastpath():
    print("\n=== 8b. 启动器快速路径（无黑框 / 不重启 Python）===")
    main_src = (SRC / "main_window.py").read_text(encoding="utf-8")
    pid_fn = main_src.split("def _pid_alive")[1].split("def acquire_instance")[0]
    check('["tasklist"' not in pid_fn and "OpenProcess" in pid_fn,
          "_pid_alive 用 Win32 API 而非 tasklist 子进程（无控制台黑框）")
    launcher = ROOT / "CppStudio.exe"
    check(launcher.is_file(), "根目录免依赖启动器存在")
    check(_pe_subsystem(launcher) == 2, "启动器为 GUI 子系统（自身不弹控制台）")
    if not EXE.is_file() or not launcher.is_file():
        return
    # owner 目录需与打包版一致，确保 launcher 能定位到真实实例。
    # 先清掉上一轮强杀残留的陈旧 owner，保证本次由新启动的实例认领。
    req_dir = mw.INSTANCE_REQUESTS
    owner = mw.INSTANCE_OWNER
    if owner.is_file():
        try: owner.unlink()
        except OSError: pass
    for junk in req_dir.glob("*.json"):
        try: junk.unlink()
        except OSError: pass
    proc = None
    owner_pid = 0
    try:
        proc = subprocess.Popen([str(EXE)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 15:
            if owner.is_file():
                try:
                    owner_pid = int(json.loads(owner.read_text(encoding="utf-8")).get("pid", 0))
                except (OSError, ValueError):
                    owner_pid = 0
                if owner_pid and mw._pid_alive(owner_pid):
                    break
            time.sleep(0.05)
        check(owner_pid > 0 and mw._pid_alive(owner_pid),
              "打包版实例已认领单实例标记（pid %d）" % owner_pid)
        time.sleep(0.4)   # 等窗口完成初始化、轮询定时器起来
        alive = _count_cppstudio_procs()
        # 用启动器投递文件（走快速路径，不启动 Python）
        f = FIX / "utf8_nobom_chinese_crlf.cpp"
        times, rc_ok = [], True
        # 首次运行可能被杀毒软件扫描新 EXE 拖慢，测 3 次取最快（仍能发现真实性能回退）
        for _ in range(3):
            t1 = time.monotonic()
            r = subprocess.run([str(launcher), str(f)], capture_output=True, timeout=10)
            times.append(time.monotonic() - t1)
            rc_ok = rc_ok and r.returncode == 0
            if times[-1] < 0.25:
                break
        dt = min(times)
        check(rc_ok, "启动器投递文件成功")
        check(dt < 0.25, "快速路径 < 250ms（%d 次最快 %.0fms，对比完整启动 ~340ms）"
              % (len(times), dt * 1000))
        # 请求可能被秒消费，先等一小段时间再数进程，避免竞态
        time.sleep(0.3)
        after = _count_cppstudio_procs()
        check(after <= alive, "投递后未新增 Python 进程（%d -> %d）" % (alive, after))
        # 等实例轮询消费请求（请求可能已被消费，队列为空即视为成功）
        t2 = time.monotonic()
        while time.monotonic() - t2 < 5 and list(req_dir.glob("*.json")):
            time.sleep(0.05)
        remaining = list(req_dir.glob("*.json"))
        check(not remaining, "请求已被现有实例消费（文件合并进同一窗口）%s" %
              (("残留:" + ",".join(x.name for x in remaining)) if remaining else ""))
    finally:
        # 用 owner 记录的真实 pid 清理整棵进程树，避免 taskkill 只杀转发进程
        if owner_pid and sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(owner_pid), "/T", "/F"],
                           capture_output=True)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.SubprocessError:
                pass
        time.sleep(0.3)
        if owner.is_file():
            try: owner.unlink()
            except OSError: pass


def test_startup_and_p0():
    print("\n=== 9. 打包版启动耗时 ===")
    if EXE.is_file():
        marker = ROOT / "build" / "startup_marker.txt"
        if marker.exists(): marker.unlink()
        t0 = time.monotonic()
        p = subprocess.run([str(EXE), "--smoke"], capture_output=True, timeout=120)
        dt = time.monotonic() - t0
        check(p.returncode == 0 and marker.exists(), "打包版独立启动成功 (%.2fs)" % dt)
        check(dt < 8, "冷启动 < 8s（实测 %.2fs；onedir 免解压）" % dt)
    print("\n=== 10. P0 基线与回归（旧工作区可选）===")
    if WORKSPACE is None:
        print("SKIP P0 基线回归：未设置环境变量 CPPSTUDIO_P0_WORKSPACE")
        return
    harness = WORKSPACE / "tests" / "encoding" / "tools" / "encoding_harness.py"
    manifest = WORKSPACE / "tests" / "encoding" / "baseline" / "manifest.sha256"
    if not (harness.is_file() and manifest.is_file() and (WORKSPACE / "Dev-Cpp").is_dir()):
        print("SKIP P0 基线回归：未找到旧工作区 %s（可用环境变量 CPPSTUDIO_P0_WORKSPACE 指定）"
              % WORKSPACE)
        return
    p = subprocess.run([sys.executable, str(harness), "verify"],
                       cwd=str(WORKSPACE), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    check(p.returncode == 0 and "34/34" in p.stdout, "P0 verify 34/34")
    m = {}
    for ln in manifest.read_text(encoding="utf-8").splitlines():
        if ln and not ln.startswith("#"):
            h, rel = ln.split("  ", 1); m[rel] = h
    missing = [r for r in m if not (WORKSPACE / "Dev-Cpp" / r).is_file()]
    if missing:
        print("SKIP P0 基线哈希比对：缺文件 %s" % missing[:3])
        return
    diff = [r for r in m if hashlib.sha256((WORKSPACE / "Dev-Cpp" / r).read_bytes()).hexdigest() != m[r]]
    check(diff == ["config/devcpp.ini"], "基线差异仅 P0 追加段 (实际 %s)" % diff)


def test_edit_enhancements():
    """成对补全/自动缩进/匹配高亮/缩进线/注释行首/Tab/三击/撤销保护/模板/查找替换。"""
    print("\n=== 6d. 编辑增强：成对符号 / 自动缩进 / 匹配高亮 / 撤销保护 ===")
    from editor import CodeEditor, PAIR_OPEN, INDENT_UNIT

    def fresh(text=""):
        e = CodeEditor(); e.setPlainText(text); e.show(); QTest.qWaitForWindowExposed(e)
        return e

    def send_char(e, ch):
        app.sendEvent(e, QKeyEvent(QKeyEvent.Type.KeyPress, 0,
                                   Qt.KeyboardModifier.NoModifier, ch))

    app = QApplication.instance()

    # ---- 成对符号补全（含新增三组 “” / ‘’ / <>）----
    check(set(('(', '[', '{', '"', "'", '<', '\u201c', '\u2018')) <= set(PAIR_OPEN),
          "配对表含基础括号、ASCII 引号、<>、中文弯引号")
    check(PAIR_OPEN['<'] == '>' and PAIR_OPEN['\u201c'] == '\u201d'
          and PAIR_OPEN['\u2018'] == '\u2019', "三组新增符号成对关系正确")

    e = fresh()
    QTest.keyClicks(e, "(")
    check(e.toPlainText() == "()" and e.textCursor().position() == 1,
          "输入 '(' 补出 ')', 光标停在中间")
    QTest.keyClicks(e, "x")
    QTest.keyClicks(e, ")")
    check(e.toPlainText() == "(x)", "输入闭符号时智能跳过，不重复插入")
    e.close()

    for label, seq, expected in (
            ("ASCII 双引号", ['"abc"'], '"abc"'),
            ("ASCII 单引号", ["'a'"], "'a'"),
            ("模板 <>", ["vector<int>"], "vector<int>"),
            ("头文件 <>", ["#include <iostream>"], "#include <iostream>"),
            ("比较运算不补", ["a < b"], "a < b")):
        e = fresh()
        for t in seq: QTest.keyClicks(e, t)
        check(e.toPlainText() == expected, "%s 补全结果正确" % label)
        e.close()

    e = fresh(); send_char(e, "\u201c"); send_char(e, "中"); send_char(e, "\u201d")
    check(e.toPlainText() == "\u201c中\u201d", "中文弯双引号 “” 成对补全")
    e.close()
    e = fresh(); send_char(e, "\u2018"); send_char(e, "中"); send_char(e, "\u2019")
    check(e.toPlainText() == "\u2018中\u2019", "中文弯单引号 ‘’ 成对补全")
    e.close()

    e = fresh()
    QTest.keyClicks(e, "("); QTest.keyClick(e, Qt.Key_Backspace)
    check(e.toPlainText() == "", "退格删空成对符号（两侧一起删）")
    e.close()

    e = fresh("abc\n")
    c = e.textCursor(); c.setPosition(0); c.setPosition(3, QTextCursor.MoveMode.KeepAnchor)
    e.setTextCursor(c); e._handle_pair_input("[")
    check(e.toPlainText() == "[abc]\n" and e.textCursor().selectedText() == "abc",
          "选中文本时被成对符号包裹且保留选区")
    e.close()

    # ---- 换行自动缩进 ----
    e = fresh()
    QTest.keyClicks(e, "    if (x) {"); QTest.keyClick(e, Qt.Key_Return)
    check(e.toPlainText() == "    if (x) {\n" + "        \n    }",
          "回车继承缩进并增一级，闭合括号另起一行")
    e.close()
    e = fresh("    int a;\n")
    c = e.textCursor()
    c.setPosition(e.document().findBlockByNumber(0).position())
    c.movePosition(QTextCursor.MoveOperation.EndOfBlock); e.setTextCursor(c)
    QTest.keyClick(e, Qt.Key_Return)
    check(e.toPlainText().split("\n")[1] == "    ", "普通换行只继承当前缩进")
    e.close()

    # ---- 匹配括号高亮 ----
    e = fresh("(a + (b))\n")
    c = e.textCursor(); c.setPosition(0); e.setTextCursor(c); app.processEvents()
    starts = [s.cursor.selectionStart() for s in e.extraSelections()]
    check(0 in starts and 8 in starts, "光标在括号上时成对高亮匹配项")
    e.close()

    # ---- 缩进辅助线 / 开关 ----
    e = fresh(INDENT_UNIT + "int x;\n")
    check(e.indent_guides is True and hasattr(e, "guide_color"),
          "缩进竖直辅助线默认启用且颜色随主题")
    e.indent_guides = False; app.processEvents()
    check(e.indent_guides is False, "缩进辅助线可关闭")
    e.close()

    # ---- 注释统一行首 ----
    e = fresh("    int a;\n        int b;\n")
    c = e.textCursor(); c.setPosition(0)
    c.setPosition(e.document().characterCount() - 1, QTextCursor.MoveMode.KeepAnchor)
    e.setTextCursor(c); e.toggle_comment()
    check(e.toPlainText().split("\n")[:2] == ["//     int a;", "//         int b;"],
          "多行注释 // 统一放在每行行首")
    e.toggle_comment()
    check(e.toPlainText() == "    int a;\n        int b;\n", "整体取消注释后原文不变")
    e.close()

    # ---- Tab / Shift+Tab 多行缩进 ----
    e = fresh("aaa\nbbb\n")
    c = e.textCursor(); c.setPosition(0); c.setPosition(7, QTextCursor.MoveMode.KeepAnchor)
    e.setTextCursor(c); e._shift_indent(dedent=False)
    check(e.toPlainText() == "    aaa\n    bbb\n", "Tab 对多行选区整体缩进")
    e._shift_indent(dedent=True)
    check(e.toPlainText() == "aaa\nbbb\n", "Shift+Tab 对多行选区整体反缩进")
    e.close()

    # ---- 三击选行 / 双击选词 ----
    e = fresh("aaa bbb\nccc\n")
    p = QPointF(20, 5)
    for _ in range(3):
        e.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, p, p,
                                      Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                      Qt.KeyboardModifier.NoModifier))
    check(e.textCursor().selectedText() == "aaa bbb", "三击选中整行")
    e.mouseDoubleClickEvent(QMouseEvent(QMouseEvent.Type.MouseButtonDblClick, p, p,
                                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                        Qt.KeyboardModifier.NoModifier))
    check(e.textCursor().selectedText() == "aaa", "双击选中单词")
    e.close()

    # ---- BUG 1 / BUG 2 ----
    e = fresh("line1\nline2\n")
    c = e.textCursor(); c.setPosition(9); e.setTextCursor(c)
    QTest.keyClicks(e, "ZZ")
    e.undo()
    check(e.textCursor().position() == 9 and e.textCursor().blockNumber() == 1,
          "Ctrl+Z 撤销后光标停在对应编辑位置，不跳首行")
    check(app.cursorFlashTime() == 0, "光标常亮不闪烁（BUG 2）")
    key0 = e._extra_key
    c = e.textCursor(); c.setPosition(9); e.setTextCursor(c); app.processEvents()
    check(e._extra_key == key0, "ExtraSelections 去重：同行内移动不重复重绘")
    e.close()

    # ---- 新建文件模板（默认空白）----
    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    check(w.template_text() == "" and w.settings["new_file_template"] == "空白",
          "新建文件默认空白，不套用模板")
    w.new_file(); ed = w.editor()
    check(ed.toPlainText() == "" and not ed.doc.dirty, "新建空白标签无初始内容且不标脏")
    w.settings["new_file_template"] = "基础 C++ 框架"
    w.new_file()
    check("int main()" in w.editor().toPlainText() and w.tabs.count() == 2,
          "可选模板生效且多文件在同一窗口集中管理")
    check(len(mw.NEW_FILE_TEMPLATES) >= 3, "模板提供多个可选项")
    check(mw.SHORTCUTS.get("replace") == "Ctrl+H", "查找替换快捷键 Ctrl+H")
    check("新建文件模板(&N)..." in [a.text() for a in w.findChildren(__import__(
        'PySide6.QtGui', fromlist=['QAction']).QAction)], "工具菜单含模板设置入口")
    w.close()

    # ---- 查找替换 ----
    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False); w.new_file(); ed = w.editor()
    ed.setPlainText("int a; int b; int a;\n")
    w.find_replace_dialog(); dlg = w._find_replace_dlg
    check(dlg.isVisible() and dlg.windowTitle() == "查找替换", "查找替换对话框非模态显示")
    eds = dlg.findChildren(QLineEdit); eds[0].setText("int"); eds[1].setText("long")
    btns = dlg.findChildren(QPushButton)
    check(len(dlg.findChildren(QCheckBox)) == 2, "含区分大小写 / 全词匹配选项")
    [b for b in btns if b.text() == "全部替换"][0].click()
    check(ed.toPlainText() == "long a; long b; long a;\n", "全部替换生效")
    ed.undo()
    check(ed.toPlainText() == "int a; int b; int a;\n", "替换可经 Ctrl+Z 回退")
    dlg.close(); w.close()


def test_single_instance_and_tabs():
    print("\n=== 13. 单实例路由 / 单窗口标签切换 ===")
    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_instance_test_"))
    old_dir, old_owner, old_req = mw.INSTANCE_DIR, mw.INSTANCE_OWNER, mw.INSTANCE_REQUESTS
    mw.INSTANCE_DIR = tmp
    mw.INSTANCE_OWNER = tmp / "owner.json"
    mw.INSTANCE_REQUESTS = tmp / "requests"
    win = None
    try:
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        check(mw.acquire_instance([]) is False, "首个进程认领单实例")
        check(mw.acquire_instance([]) is True, "无文件重复启动不再新建窗口")
        win._poll_instance_requests()          # 消费「仅激活窗口」的空请求
        f1, f2 = FIX / "utf8_nobom_chinese_crlf.cpp", FIX / "gbk_chinese_crlf.cpp"
        check(mw.acquire_instance([str(f1)]) is True, "已有实例时投递文件打开请求")
        check(len(list(mw.INSTANCE_REQUESTS.glob("*.json"))) == 1, "请求文件进入队列")
        win._poll_instance_requests()
        check(win.find_editor(f1)[1] is not None, "请求文件合并进现有窗口")
        check(win.tabs.count() == 1, "首个文件是唯一编辑区的第 1 个标签")
        check(mw.acquire_instance([str(f2)]) is True, "第二个文件继续投递到同一实例")
        win._poll_instance_requests()
        check(win.tabs.count() == 2, "第二个文件进入同一窗口的标签栏")
        check(not hasattr(win, "panes") and not hasattr(win, "splitter"), "未创建并排视图")
        win.open_file(f1, ask=False)
        check(win.tabs.count() == 2, "重复打开同一文件不新增标签")
        _i, e1 = win.find_editor(f1)
        e1.setPlainText(e1.toPlainText() + "\n// KEEP_EDIT\n")
        win.open_file(f1, ask=False)
        _i, e1 = win.find_editor(f1)
        check("// KEEP_EDIT\n" in e1.toPlainText(), "重复打开保留未保存内容")
        win.tabs.setCurrentIndex(1)
        check(win.tabs.currentIndex() == 1 and win.editor() is not None, "顶部标签栏可切换")
        win.tabs.setCurrentIndex(0)
        check(win.tabs.currentIndex() == 0, "可切回原标签")
        _i2, e2 = win.find_editor(f2)
        win.close_tab(win.tabs.indexOf(e2))
        check(win.tabs.count() == 1 and win.editor() is e1, "关闭标签后其余文件保留")
    finally:
        if win is not None:
            win.close()
        mw.release_instance()
        mw.INSTANCE_DIR, mw.INSTANCE_OWNER, mw.INSTANCE_REQUESTS = old_dir, old_owner, old_req
        shutil.rmtree(tmp, ignore_errors=True)


def test_hardening():
    """输入校验 / 错误处理 / 异常恢复：配置、CLI、保存回滚、关联、服务层、编辑器。"""
    print("\n=== 6g. 稳健性与边界（配置/CLI/保存/关联/服务/编辑器）===")
    import contextlib
    import io
    from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_selftest_hard_"))
    try:
        _hardening_body(tmp, QFileDialog, QInputDialog, QMessageBox,
                        contextlib, io)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _hardening_body(tmp, QFileDialog, QInputDialog, QMessageBox, contextlib, io):
    import cli

    # ---- 配置校验 ----
    d = schema.DEFAULT_SETTINGS
    bad = schema.sanitize_settings(
        {"ui_theme": 5, "editor_scheme": None, "font_family": "   ",
         "font_size": "big", "font_bold": "yes", "font_italic": 1, "toolchain": 123,
         "last_dir": 42, "run_mode": "weird", "cxx_standard": "c++99", "cxx_preset": 7,
         "output_dock_visible": "true", "window_geometry": [1, 2],
         "new_file_template": "不存在"}, tmp)
    check(bad["ui_theme"] == d["ui_theme"] and bad["editor_scheme"] == d["editor_scheme"] and
          bad["font_family"] == d["font_family"] and bad["font_size"] == d["font_size"] and
          bad["font_bold"] is False and bad["font_italic"] is False and
          bad["toolchain"] == "" and bad["last_dir"] == str(tmp) and
          bad["run_mode"] == d["run_mode"] and bad["cxx_standard"] == d["cxx_standard"] and
          bad["cxx_preset"] == d["cxx_preset"] and bad["output_dock_visible"] is False and
          bad["window_geometry"] is None and bad["new_file_template"] == d["new_file_template"],
          "sanitize_settings 非法类型/越界值全部回落默认")
    good = schema.sanitize_settings(
        {"font_size": 999, "cxx_standard": "gnu++14", "cxx_preset": "自定义",
         "last_dir": str(tmp), "window_geometry": {"x": 1}, "run_mode": "panel",
         "new_file_template": "基础 C++ 框架", "editor_scheme": "已废弃方案"}, tmp)
    check(good["font_size"] == schema.FONT_MAX and good["cxx_standard"] == "gnu++14" and
          good["cxx_preset"] == "自定义" and good["last_dir"] == str(tmp) and
          good["window_geometry"] == {"x": 1} and good["run_mode"] == "panel" and
          good["new_file_template"] == "基础 C++ 框架" and
          good["editor_scheme"] == d["editor_scheme"],
          "sanitize_settings 合法值保留 + 字号钳制 + 旧配色名归一")
    check(schema.sanitize_settings(True, tmp) == schema.sanitize_settings({}, tmp) and
          schema._clamp_int(True, 11, 8, 28) == 11 and
          schema._clamp_int(1, 11, 8, 28) == 8 and
          schema._clamp_int("x", 11, 8, 28) == 11,
          "非对象配置回落默认 / 布尔不当作字号 / 非法字号回落默认")
    fs = mw.fresh_settings()
    fs["run_mode"] = "panel"
    check(mw.fresh_settings()["run_mode"] == "console" and
          schema.DEFAULT_SETTINGS["run_mode"] == "console",
          "fresh_settings 返回独立副本，不受磁盘/调用方修改影响")

    # ---- 配置原子读写 ----
    cfg = tmp / "s.json"
    schema.write_settings_atomic(cfg, {"a": 1, "中文": "值"})
    check(schema.read_settings_file(cfg) == {"a": 1, "中文": "值"} and
          not cfg.with_name(cfg.name + ".tmp").exists(),
          "配置原子写入并可回读（无 .tmp 残留）")
    cfg.write_text("{ 坏 json", encoding="utf-8")
    check(schema.read_settings_file(cfg) == {} and
          schema.read_settings_file(tmp / "缺失.json") == {},
          "配置损坏/缺失读取返回空字典不崩溃")
    cfg.write_text("[1, 2, 3]", encoding="utf-8")
    check(schema.read_settings_file(cfg) == {}, "顶层非对象配置忽略")
    badp = tmp / "不存在的目录" / "s.json"
    raised = False
    try:
        schema.write_settings_atomic(badp, {"a": 1})
    except OSError:
        raised = True
    check(raised and not badp.with_name(badp.name + ".tmp").exists(),
          "原子写入失败抛 OSError 且不残留 .tmp")

    # ---- CLI 结果输出 / 参数过滤 ----
    out_dir = tmp / "out_dir"; out_dir.mkdir()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        r_missing = cli.emit_result(["--version", "--out"], {"a": 1})
        r_flag = cli.emit_result(["--version", "--out", "--smoke"], {"a": 1})
        r_fail = cli.emit_result(["--version", "--out", str(out_dir)], {"a": 1})
        r_ok = cli.emit_result(["--version", "--out", str(tmp / "r.json")], {"a": 1})
    check(r_missing == 2 and r_flag == 2, "--out 缺参/后跟选项返回退出码 2")
    check(r_fail == 3, "--out 目标不可写返回退出码 3")
    check(r_ok == 0 and
          json.loads((tmp / "r.json").read_text(encoding="utf-8")) == {"a": 1},
          "--out 正常写出 JSON 并返回 0")
    real = tmp / "real.cpp"; real.write_text("int main(){}\n", encoding="utf-8")
    check(cli.cli_files(["--out", str(real), "--flag", str(real)]) == [str(real)] and
          cli.cli_files(["--out"]) == [],
          "cli_files 跳过 --out 结果文件与非文件参数")
    check(cli.run_cli_command(["--不存在"], APP) is None, "未知参数交回 GUI 主流程")

    # ---- 单实例请求健壮性 ----
    inst = tmp / "inst"; inst.mkdir()
    old_req, old_dir, old_owner = mw.INSTANCE_REQUESTS, mw.INSTANCE_DIR, mw.INSTANCE_OWNER
    mw.INSTANCE_REQUESTS = inst
    win = None
    try:
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        (inst / "01_bad.json").write_text("{坏", encoding="utf-8")
        (inst / "02_list.json").write_text("[1, 2]", encoding="utf-8")
        (inst / "03_files.json").write_text(json.dumps({"files": "not-a-list"}),
                                             encoding="utf-8")
        (inst / "04_mixed.json").write_text(
            json.dumps({"files": [123, "", str(tmp / "不存在.cpp"), str(real)]}),
            encoding="utf-8")
        win._poll_instance_requests()
        check(win.tabs.count() == 1 and win.doc().path.resolve() == real.resolve(),
              "单实例请求畸形 JSON/非法字段跳过，合法文件仍打开")
        check(not list(inst.glob("*.json")), "畸形请求文件被消费删除，不会反复报错")
    finally:
        if win is not None:
            win.close()
        mw.INSTANCE_REQUESTS, mw.INSTANCE_DIR, mw.INSTANCE_OWNER = old_req, old_dir, old_owner

    # ---- 保存失败回滚 / 未修改不写盘 / 工具链校验 / 关闭确认 ----
    old_crit = QMessageBox.critical
    old_gi = QInputDialog.getText
    old_gi2 = QInputDialog.getItem
    old_gsf = QFileDialog.getSaveFileName
    old_warn = QMessageBox.warning
    old_q = QMessageBox.question
    win = None
    win2 = None
    try:
        QMessageBox.critical = lambda *a, **k: QMessageBox.StandardButton.Ok
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        src = tmp / "keep.cpp"
        src.write_bytes(b"int main(){return 0;}\r\n")
        win.open_file(src, ask=False)
        before_bytes = src.read_bytes()
        ino = os.stat(src).st_ino
        check(win.save_current() is True and src.read_bytes() == before_bytes and
              os.stat(src).st_ino == ino and win.doc().dirty is False,
              "未修改文档保存为无操作（不写盘、不换文件）")
        ed = win.editor()
        ed.setPlainText("int main(){return 1;}\n")
        doc = win.doc()
        check(doc.dirty is True and win.tabs.tabText(0).endswith(" *"),
              "编辑后标记已修改并更新标签")
        ro = tmp / "dir_as_file.cpp"; ro.mkdir()
        old_path, old_bytes, old_text = doc.path, doc.original_bytes, doc.original_text
        doc.path = ro
        ok_fail = win.save_current()
        check(ok_fail is False and doc.dirty is True and
              doc.original_bytes == old_bytes and doc.original_text == old_text and
              win.tabs.tabText(0).endswith(" *"),
              "写盘失败：返回 False，文档保持已修改且原字节/原文本元数据未变")
        doc.path = old_path
        check(win.save_current() is True and b"return 1" in src.read_bytes(),
              "恢复可写路径后可正常保存")

        win.new_file()
        nd = win.doc()
        idx = win.tabs.currentIndex()
        tab_before = win.tabs.tabText(idx)
        state_before = (nd.path, nd.info, nd.original_bytes, nd.original_text,
                        nd.dirty, nd.untitled)
        old_save_cur = win.save_current
        win.save_current = lambda force=False: False
        QFileDialog.getSaveFileName = lambda *a, **k: (str(tmp / "never.cpp"), "*.cpp")
        QInputDialog.getItem = lambda *a, **k: ("UTF-8 无 BOM", True)
        try:
            ok_as = win.save_as()
        finally:
            QFileDialog.getSaveFileName = old_gsf
            QInputDialog.getItem = old_gi2
            win.save_current = old_save_cur
        check(ok_as is False and
              (nd.path, nd.info, nd.original_bytes, nd.original_text,
               nd.dirty, nd.untitled) == state_before and
              win.tabs.tabText(idx) == tab_before and not (tmp / "never.cpp").exists(),
              "另存为写盘失败：文档元数据/标签完整回滚，不留半成品文件")

        old_tc = win.settings["toolchain"]
        warned = []
        QInputDialog.getText = lambda *a, **k: (str(tmp / "没有g++"), True)
        QMessageBox.warning = lambda *a, **k: warned.append(a)
        try:
            win.edit_toolchain()
        finally:
            QInputDialog.getText = old_gi
            QMessageBox.warning = old_warn
        check(win.settings["toolchain"] == old_tc and len(warned) == 1,
              "设置工具链：目录无 g++.exe 时提示并保持原配置不变")

        win2 = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        win2.new_file()
        win2.editor().setPlainText("int x;\n")
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Cancel
        check(win2.doc().dirty is True and win2._confirm_close_unsaved() is False,
              "关闭确认选「取消」阻止关闭")
        win2.save_current = lambda force=False: False
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        check(win2._confirm_close_unsaved() is False, "关闭确认选「保存」但保存失败仍阻止关闭")
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        check(win2._confirm_close_unsaved() is True, "关闭确认选「不保存」允许关闭")
        QMessageBox.question = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("persist_window=False 不应弹确认框"))
        win2.close(); win2 = None
        check(True, "自检窗口(persist_window=False)关闭不弹确认框")
    finally:
        QMessageBox.critical = old_crit
        QInputDialog.getText = old_gi
        QInputDialog.getItem = old_gi2
        QFileDialog.getSaveFileName = old_gsf
        QMessageBox.warning = old_warn
        QMessageBox.question = old_q
        if win is not None:
            win.close()
        if win2 is not None:
            win2.close()

    # ---- 关联备份校验 / 容错恢复（不触碰真实注册表） ----
    bad_bk = tmp / "bad_backup.json"
    bad_bk.write_text("{坏", encoding="utf-8")
    check(associations._load_backup(bad_bk) is None and
          associations._load_backup(tmp / "缺失.json") is None,
          "关联备份损坏/缺失返回 None")
    bad_bk.write_text(json.dumps({"before": "not-dict"}), encoding="utf-8")
    bad1 = associations._load_backup(bad_bk) is None
    bad_bk.write_text(json.dumps([1, 2]), encoding="utf-8")
    check(bad1 and associations._load_backup(bad_bk) is None,
          "关联备份结构非法返回 None")
    odd = tmp / "odd_backup.json"
    odd.write_text(json.dumps({"before": {".c": "坏", ".cpp": {"progid": 123},
                                          ".h": {"progid": None}, ".hpp": {}}}),
                   encoding="utf-8")
    calls = {"purge": 0}
    old_purge = associations.purge

    def fake_purge(exts=associations.EXTENSIONS):
        calls["purge"] += 1
        return {"ok": True, "cleared_extensions": [], "progid_removed": True,
                "progid_exists": False, "remaining": []}

    associations.purge = fake_purge
    try:
        rep = associations.restore(backup=odd, exts=(".c", ".cpp", ".h", ".hpp"))
        rep2 = associations.restore(backup=tmp / "缺失.json", exts=(".c",))
    finally:
        associations.purge = old_purge
    check(rep["ok"] and rep["backup_available"] is True and rep["restored"] == [] and
          "restore_errors" not in rep and calls["purge"] == 2,
          "备份条目损坏时逐项跳过并照常清理")
    check(rep2["ok"] and rep2["backup_available"] is False,
          "备份缺失时恢复流程幂等清理并标记 backup_available=False")
    r_no = associations.associate(tmp / "没有的.exe")
    check(r_no.get("ok") is False and "不存在" in r_no.get("error", ""),
          "关联目标不存在时返回失败报告，不写备份/注册表")
    bk_dir = tmp / "bk_dir"; bk_dir.mkdir()
    r_bk = associations.associate(mw.assoc_exe(), backup=bk_dir)
    check(r_bk.get("ok") is False and "备份" in r_bk.get("error", ""),
          "关联备份路径不可写时提前失败，不改动注册表")
    check(associations._user_choice_overrides(
              {".cpp": {"user_choice": "Old.App"}, ".c": {"user_choice": ""},
               ".h": {"user_choice": associations.PROGID}}, (".cpp", ".c", ".h")) == [".cpp"]
          and associations._legacy_header_user_choice(
              {".h": {"user_choice": associations.PROGID},
               ".hpp": {"user_choice": associations.HEADER_PROGID}}, (".h", ".hpp")) == [".h"]
          and isinstance(associations.user_choice(".cpp"), str),
          "UserChoice 被其它程序占用时识别为需用户手动设置，不误报已生效；旧 ProgID 锁定头文件被单独提示")
    check(associations._icon_value_matches(
              '"%s",0' % (ROOT / "header.ico"), ROOT / "header.ico") and
          associations._icon_value_matches(
              "%s,0" % (ROOT / "source.ico"), ROOT / "source.ico") and
          not associations._icon_value_matches(
              '"%s",0' % mw.assoc_exe(), ROOT / "header.ico"),
          "DefaultIcon 校验兼容带/不带引号的路径，并拒绝仍指向可执行文件的旧图标")

    # ---- 样式对话框 / 主题接口 ----
    check(sd._luma("#FFFFFF") > 200 and sd._luma("#000000") == 0 and
          sd._luma("坏颜色") == 0, "_luma 非法颜色安全回落 0")
    check(sd._safe_int("abc", 7, 0, 10) == 7 and sd._safe_int("99", 7, 0, 10) == 10 and
          sd._safe_int(None, 7, 0, 10) == 7 and sd._safe_int("3", 7, 0, 10) == 3,
          "_safe_int 非法/越界值回落与钳制")
    th = st.SyntaxTheme.load()
    check(len(th.attr_lines()) == len(st.ATTR_NAMES) + len(st.STATE_NAMES) and
          th.attr_lines() == st.SyntaxTheme.load(STYLE_FIX).attr_lines(),
          "主题 attr_lines 序列化完整且与基准夹具一致")

    # ---- 服务层失败路径 ----
    build = tmp / "构建"; build.mkdir()
    svc = CompilerService(tmp / "无工具链", build)
    src1 = tmp / "p.cpp"; src1.write_text("int main(){}\n", encoding="utf-8")
    info = es.detect(src1.read_bytes())
    check(svc.compile(src1, info) is False, "缺少编译器时 compile 返回 False")
    check(svc.run(tmp / "无.exe") is False, "缺少可执行文件时 run 返回 False")
    check(svc.run_console(tmp / "无.exe") is False, "缺少可执行文件时 run_console 返回 False")
    check(svc.busy is False and svc.console_running is False,
          "无进程时 busy/console_running 为 False")

    log = tmp / "console.log"
    log.write_bytes("第一行\n半行".encode("utf-8"))
    svc2 = CompilerService(TOOLCHAIN, build)
    svc2._console_log = log
    svc2._console_log_pos = 0
    got = []
    svc2.output.connect(lambda k, t: got.append(t))
    svc2._flush_console_log(final=False)
    first = "".join(got); pos1 = svc2._console_log_pos
    svc2._flush_console_log(final=False)
    svc2._flush_console_log(final=True)
    rest = "".join(got)[len(first):]
    check(first == "第一行\n" and pos1 == len("第一行\n".encode("utf-8")) and
          rest == "半行", "控制台日志按行增量提交，半行与字节偏移保留到最终刷新")
    with log.open("ab") as fh:
        fh.write("后续\n".encode("utf-8"))
    got.clear()
    svc2._flush_console_log(final=False)
    check("".join(got) == "后续\n", "控制台日志仅追加读取新增字节（不重复输出）")

    dbg = DebugService(TOOLCHAIN)
    dmsgs = []
    dbg.output.connect(dmsgs.append)
    dbg.start(tmp / "无.exe", src1, [])
    dbg.start(tmp / "无.exe", tmp / "无.cpp", [])
    check(dbg.active is False and dbg.proc is None and len(dmsgs) >= 2,
          "DebugService 缺少可执行文件/源文件时提示且不启动 gdb 进程")

    # ---- 编辑器边界 ----
    e = CodeEditor()
    e.setPlainText("abc\ndef")
    e.show(); QTest.qWaitForWindowExposed(e)
    e.goto_line(999, 999)
    check(e.textCursor().blockNumber() == 1 and e.textCursor().positionInBlock() == 3,
          "goto_line 越界行列钳制到末行行尾")
    e.goto_line(1, 2)
    check(e.textCursor().blockNumber() == 0 and e.textCursor().positionInBlock() == 1,
          "goto_line 正常行列定位（1 起始）")
    e.goto_line(0, 0)
    check(e.textCursor().blockNumber() == 0 and e.textCursor().positionInBlock() == 0,
          "goto_line 非正行列钳制到首行首列")
    e.goto_line("坏", None)
    check(e.textCursor().blockNumber() == 0 and e.textCursor().positionInBlock() == 0,
          "goto_line 非法参数安全回落首行首列")
    e.set_editor_font("Consolas", 11, True, False)
    e.zoom(1)
    check(e.base_size == 12 and e.font_bold is True and e.font_italic is False and
          e.font().bold() is True, "缩放保留粗体/斜体设置")
    e.set_editor_font("Consolas", 28, False, True)
    e.zoom(5)
    check(e.base_size == schema.FONT_MAX, "缩放字号上限 28")
    e.set_editor_font("Consolas", 8)
    e.zoom(-5)
    check(e.base_size == schema.FONT_MIN, "缩放字号下限 8")
    e.close()


# ---------------- 13. 滚动条显示规则 ----------------
def test_scrollbars():
    print("\n=== 13. 滚动条显示规则 / 主题适配 ===")
    app = QApplication.instance() or QApplication([])
    check(scrollbars.DEFAULT_SCROLLBAR_MODE == "always" and
          schema.DEFAULT_SETTINGS["scrollbar_mode"] == "always",
          "默认滚动条规则=始终显示")
    bad = schema.sanitize_settings({"scrollbar_mode": "未知"}, ROOT)
    good = schema.sanitize_settings({"scrollbar_mode": "hidden"}, ROOT)
    check(bad["scrollbar_mode"] == "always" and good["scrollbar_mode"] == "hidden",
          "配置校验：非法模式回落默认，合法模式保留")

    w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
    try:
        w.new_file()
        e = w.editor()
        always = Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        as_needed = Qt.ScrollBarPolicy.ScrollBarAsNeeded
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        check(e.scrollbar_mode == "always" and
              e.verticalScrollBarPolicy() == always and
              e.horizontalScrollBarPolicy() == always,
              "新建编辑区滚动条始终显示（纵/横 AlwaysOn）")
        check(all(out.verticalScrollBarPolicy() == always and
                  out.horizontalScrollBarPolicy() == always
                  for out in (w.out_compile, w.out_program, w.out_debug)),
              "输出/调试/程序输出面板同步滚动条规则")
        check(set(w.scrollbar_actions) == set(scrollbars.SCROLLBAR_MODES) and
              w.scrollbar_actions["always"].isChecked() and
              not w.scrollbar_actions["auto"].isChecked(),
              "视图→滚动条提供 auto/always/hidden 三个勾选项")
        style = e.styleSheet()
        check("QScrollBar:vertical" in style and "QScrollBar::handle:vertical" in style and
              "QPlainTextEdit" in style,
              "编辑区配 5.11 浅色滚动条 QSS（无箭头圆角滑块）")
        check("QScrollBar:vertical" in w.out_program.styleSheet() and
              "QScrollBar::handle:horizontal" in w.out_program.styleSheet(),
              "输出面板带主题滚动条样式")
        check("QScrollBar:vertical" in app.styleSheet() and
              "QScrollBar::handle:vertical" in app.styleSheet(),
              "界面外壳（表格/列表/对话框）统一滚动条样式")

        # 通过菜单动作切换到自动模式
        w.scrollbar_actions["auto"].trigger()
        check(w.settings["scrollbar_mode"] == "auto" and
              e.verticalScrollBarPolicy() == as_needed and
              e.horizontalScrollBarPolicy() == as_needed and
              w.scrollbar_actions["auto"].isChecked() and
              not w.scrollbar_actions["always"].isChecked(),
              "自动模式：纵向/横向 ScrollBarAsNeeded 并互斥勾选")
        check(w.out_program.verticalScrollBarPolicy() == as_needed,
              "自动模式同步到输出面板")

        # 长文本在 auto 下应出现可滚动范围；hidden 下仍可用滚轮滚动
        e.resize(480, 260); w.show(); app.processEvents()
        e.setPlainText("\n".join("int line_%d;" % i for i in range(240)) + "\n" + "x" * 300)
        app.processEvents()
        check(e.verticalScrollBar().maximum() > 0 and e.horizontalScrollBar().maximum() > 0,
              "超出行列内容时滚动范围 > 0")
        w.set_scrollbar_mode("hidden"); app.processEvents()
        check(e.verticalScrollBarPolicy() == off and e.horizontalScrollBarPolicy() == off and
              not e.verticalScrollBar().isVisible() and not e.horizontalScrollBar().isVisible() and
              w.out_program.verticalScrollBarPolicy() == off,
              "隐藏模式：滚动条不可见（输出面板同步）")
        v0 = e.verticalScrollBar().value()
        ev = QWheelEvent(QPointF(50, 50), QPointF(50, 50), QPoint(0, 0), QPoint(0, -120),
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                         Qt.ScrollPhase.NoScrollPhase, False)
        e.wheelEvent(ev); app.processEvents()
        check(e.verticalScrollBar().value() > v0,
              "隐藏滚动条仍可用鼠标滚轮滚动（%d -> %d）" %
              (v0, e.verticalScrollBar().value()))
        check(w.settings["scrollbar_mode"] == "hidden" and
              w.scrollbar_actions["hidden"].isChecked() and
              not w.scrollbar_actions["auto"].isChecked(),
              "隐藏模式写入窗口配置并同步勾选")

        # 切深色编辑区配色 + 切换界面主题：滚动条颜色随主题更新且策略不变
        w.set_editor_scheme(mw.theme.DARK_SCHEME)
        dark_style = e.styleSheet()
        check("#171717" in dark_style and "QScrollBar:vertical" in dark_style and
              "QScrollBar::handle:vertical" in dark_style and
              e.verticalScrollBarPolicy() == off,
              "深色编辑区配深色滚动条（策略保持 hidden）")
        w.set_ui_theme("亮色")
        check(w.settings["ui_theme"] == "亮色" and
              "QScrollBar:vertical" in app.styleSheet() and
              "QScrollBar::handle:vertical" in w.out_program.styleSheet(),
              "切换亮色界面主题后外壳/输出面板滚动条样式仍在")
        w.set_ui_theme("暗色")
        w.set_scrollbar_mode("非法模式")
        check(w.settings["scrollbar_mode"] == "hidden",
              "set_scrollbar_mode 忽略非法值，配置不被破坏")
    finally:
        w.close()


# ---------------- 14. 插件接口 / 注册 / 启用禁用 / 设置 ----------------
def _write_plugin(base: Path, dirname: str, manifest, source):
    d = base / dirname
    d.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        (d / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    if source is not None:
        (d / "plugin.py").write_text(source, encoding="utf-8")
    return d


def test_plugins():
    print("\n=== 14. 插件接口（注册 / 启用禁用 / 配置 / 异常隔离）===")
    from PySide6.QtWidgets import QMessageBox
    from plugin_dialog import PluginManagerDialog

    # 配置校验
    d = schema.sanitize_settings({
        "plugins": {"demo_ok": True, "demo_ok2": False, "bad": 1,
                    "../evil": True, "中文": True},
        "plugin_settings": {
            "demo_ok": {"n": 1, "items": [1, "中文"], "bad_nan": float("nan")},
            "bad id": {"x": 1}, "demo_bad": "not-dict", "demo_obj": {"ok": True},
        },
    }, ROOT)
    check(d["plugins"] == {"demo_ok": True, "demo_ok2": False} and
          d["plugin_settings"] == {"demo_ok": {"n": 1, "items": [1, "中文"]},
                                   "demo_obj": {"ok": True}},
          "配置校验：plugins 仅保留合法 id+bool，plugin_settings 丢弃非法 id/不可序列化值")

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_plugins_test_"))
    warn_old = QMessageBox.warning
    try:
        base = tmp / "plugins"
        base.mkdir()
        good_src = """from PySide6.QtGui import QTextCursor


def register(api):
    api.add_action("演示：追加标记", lambda: run(api), tooltip="demo")


def unregister(api):
    api.set_setting("unregistered", True)


def run(api):
    editor = api.active_editor()
    if editor is None:
        api.show_status("no editor")
        return
    count = int(api.get_setting("count", 0)) + 1
    api.set_setting("count", count)
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    cursor.insertText("// DEMO_%d\\n" % count)
"""
        good_manifest = {"id": "demo_ok", "name": "演示插件", "version": "1.2.0",
                         "api_version": "1", "entry": "plugin.py",
                         "description": "测试插件", "default_enabled": False}
        _write_plugin(base, "demo_ok", good_manifest, good_src)
        _write_plugin(base, "boom", {"id": "demo_boom", "name": "异常插件",
                                     "api_version": "1", "entry": "plugin.py"},
                      "def register(api):\n    raise RuntimeError('boom-register')\n")
        _write_plugin(base, "cb_bad", {"id": "demo_cb", "name": "回调异常",
                                       "api_version": "1", "entry": "plugin.py"},
                      "def register(api):\n    api.add_action('坏回调', lambda: 1 / 0)\n")
        _write_plugin(base, "broken_json", None, None)
        (base / "broken_json" / "plugin.json").write_text("{ 坏 json", encoding="utf-8")
        _write_plugin(base, "future", {"id": "future_api", "name": "未来接口",
                                       "api_version": "99", "entry": "plugin.py"},
                      "def register(api):\n    pass\n")
        _write_plugin(base, "missing_entry", {"id": "missing_entry", "name": "缺入口",
                                              "api_version": "1", "entry": "nope.py"},
                      None)
        (tmp / "evil.py").write_text("def register(api): pass\n", encoding="utf-8")
        _write_plugin(base, "escape", {"id": "escape", "name": "越界入口",
                                       "api_version": "1", "entry": "../evil.py"},
                      None)
        _write_plugin(base, "bad_id", {"id": "../bad", "name": "非法 id",
                                       "api_version": "1", "entry": "plugin.py"},
                      "def register(api): pass\n")
        _write_plugin(base, "dup_ok", {"id": "demo_ok", "name": "重复 id",
                                       "api_version": "1", "entry": "plugin.py"},
                      "def register(api): pass\n")
        (base / "empty_dir").mkdir()

        recs = plugins.discover(base)
        byid = {r.plugin_id: r for r in recs}
        check(byid["demo_ok"].status == "registered" and byid["demo_ok"].name == "演示插件" and
              byid["demo_ok"].version == "1.2.0" and byid["demo_ok"].default_enabled is False,
              "插件清单注册：读取 id/名称/版本/默认禁用")
        check(byid["dir:broken_json"].status == "error" and
              "解析" in byid["dir:broken_json"].error,
              "损坏 plugin.json 隔离为错误记录")
        check(byid["dir:empty_dir"].status == "error" and
              "缺少" in byid["dir:empty_dir"].error,
              "缺少 plugin.json 的目录不加载")
        check(byid["future_api"].status == "incompatible" and
              "API" in byid["future_api"].error,
              "api_version 不匹配标记 incompatible，不加载")
        check(byid["missing_entry"].status == "error" and
              "入口" in byid["missing_entry"].error and
              not byid["missing_entry"].checkable,
              "entry 不存在判为错误且不可启用")
        check(byid["escape"].status == "error" and
              "越出" in byid["escape"].error and not byid["escape"].checkable,
              "entry 越出插件目录被拒绝")
        check(byid["dir:bad_id"].status == "error" and
              "id" in byid["dir:bad_id"].error,
              "非法插件 id 被拒绝")
        check(byid["dir:dup_ok"].status == "error" and
              "重复" in byid["dir:dup_ok"].error,
              "重复插件 id 只保留首个，后者记错")
        check(plugins.discover(tmp / "不存在的目录") == [],
              "插件目录缺失时安全返回空列表")

        # GUI：默认仅注册不启用；启停、菜单动作、私有设置、对话框入口
        w = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False, plugins_dir=base)
        try:
            check(any(a.text().startswith("插件管理") for a in w.plugin_menu.actions()) and
                  hasattr(w, "a_plugins") and hasattr(w, "a_plugin_reload"),
                  "「插件」菜单提供插件管理/打开目录/重新扫描入口")
            check(all(a.text() != "演示：追加标记" for a in w.plugin_menu.actions()),
                  "默认禁用的插件不注入菜单动作")
            w.new_file(); ed = w.editor(); ed.setPlainText("int main(){}\n")
            ok, err = w.plugin_manager.set_enabled("demo_ok", True, persist=False)
            rec = w.plugin_manager.records["demo_ok"]
            action = rec.actions[0] if rec.actions else None
            check(ok and rec.enabled and rec.status == "enabled" and
                  action is not None and action in w.plugin_menu.actions(),
                  "启用插件：register 注入动作到「插件」菜单")
            if action is not None:
                action.trigger()
                check(ed.toPlainText().endswith("// DEMO_1\n") and
                      w.settings["plugin_settings"]["demo_ok"]["count"] == 1,
                      "插件动作通过 PluginAPI 修改编辑器并写入私有设置")
                action.trigger()
                check(ed.toPlainText().count("// DEMO_") == 2 and
                      w.settings["plugin_settings"]["demo_ok"]["count"] == 2,
                      "插件私有设置跨次调用保持（plugin_settings.demo_ok.count=2）")

            dlg = w.plugin_manager_dialog()
            check(isinstance(dlg, PluginManagerDialog) and dlg.isVisible() and
                  dlg.checked_states().get("demo_ok") is True,
                  "插件管理对话框非模态显示注册列表与勾选状态")
            check(dlg.checked_states().get("demo_ok") is True and
                  "future_api" not in dlg.checked_states() and
                  "dir:broken_json" not in dlg.checked_states() and
                  dlg.checked_states().get("demo_boom") is False,
                  "可加载插件可勾选，API 不兼容/清单错误条目不可勾选")
            check(dlg.set_checked("demo_ok", False) and
                  dlg.checked_states().get("demo_ok") is False,
                  "管理对话框可切换勾选")
            dlg.apply_changes()
            check(not rec.enabled and w.settings["plugins"].get("demo_ok") is False and
                  action is not None and action not in w.plugin_menu.actions() and
                  w.settings["plugin_settings"]["demo_ok"].get("unregistered") is True,
                  "取消勾选并应用：调用 unregister、移除动作、配置写回 false")
            dlg.close()

            ok_b, err_b = w.plugin_manager.set_enabled("demo_boom", True, persist=False)
            check(ok_b is False and "boom-register" in err_b and
                  w.plugin_manager.records["demo_boom"].status == "failed" and
                  w.settings["plugins"].get("demo_boom") is False and
                  w.plugin_manager.records["demo_boom"].actions == [],
                  "register 抛异常被隔离：状态 failed、配置 false、无残留动作")
            ok_c, _ = w.plugin_manager.set_enabled("demo_cb", True, persist=False)
            warned = []
            QMessageBox.warning = lambda *a, **k: warned.append(a)
            try:
                w.plugin_manager.records["demo_cb"].actions[0].trigger()
            finally:
                QMessageBox.warning = warn_old
            check(ok_c and len(warned) == 1 and
                  w.plugin_manager.records["demo_cb"].enabled is True,
                  "插件回调异常转为警告框提示，不崩溃且保持已启用状态")
            check(w.plugin_manager.records["demo_boom"].error and
                  "future_api" in w.plugin_manager.records and
                  not w.plugin_manager.records["future_api"].checkable,
                  "错误摘要与不可启用标记可查询")
            check("boom-register" in w.plugin_manager.error_summary(),
                  "error_summary 汇总失败原因")
        finally:
            w.close()

        # 启动自动启用 + 恢复私有设置 + apply_changes/reload
        s2 = mw.fresh_settings()
        s2["plugins"] = {"demo_ok": True}
        s2["plugin_settings"] = {"demo_ok": {"count": 5}}
        w2 = mw.MainWindow(settings=s2, persist_window=False, plugins_dir=base)
        try:
            rec2 = w2.plugin_manager.records["demo_ok"]
            check(rec2.enabled and len(rec2.actions) == 1,
                  "启动时按 settings.plugins 自动启用并在菜单恢复动作")
            w2.new_file(); w2.editor().setPlainText("x\n")
            rec2.actions[0].trigger()
            check(w2.editor().toPlainText().endswith("// DEMO_6\n"),
                  "启动时恢复插件私有设置（count=5 → 6）")
            errs = w2.plugin_manager.apply_changes({"demo_ok": False}, persist=False)
            check(errs == [] and not rec2.enabled and
                  w2.settings["plugins"]["demo_ok"] is False,
                  "apply_changes 批量关闭并更新开关")
            w2.plugin_manager.reload_all()
            rec2b = w2.plugin_manager.records["demo_ok"]
            check(not rec2b.enabled and rec2b.status == "disabled" and
                  len(w2.plugin_manager.records) == len(recs),
                  "reload_all 重新扫描全部清单且保持禁用偏好")
        finally:
            w2.close()

        # 空目录/缺失目录窗口不崩溃
        w3 = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False,
                           plugins_dir=tmp / "no_plugins")
        try:
            check(w3.plugin_manager.records == {} and w3.plugin_manager.status() == [],
                  "插件目录缺失时主窗口正常启动（0 插件）")
        finally:
            w3.close()

        # 项目内置示例插件（真实 plugins/sample_header）
        w4 = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        try:
            rec_s = w4.plugin_manager.records.get("sample_header")
            check(rec_s is not None and rec_s.status == "disabled" and
                  rec_s.name.startswith("示例插件"),
                  "内置示例插件 sample_header 已注册且默认禁用")
            w4.new_file(); w4.editor().setPlainText("int x;\n")
            ok_s, err_s = w4.plugin_manager.set_enabled("sample_header", True, persist=False)
            act_s = rec_s.actions[0] if rec_s and rec_s.actions else None
            check(ok_s and rec_s.enabled and act_s is not None and
                  act_s in w4.plugin_menu.actions(),
                  "示例插件可启用并出现在「插件」菜单")
            if act_s is not None:
                act_s.trigger()
                text_s = w4.editor().toPlainText()
                check("示例插件插入" in text_s and "第 1 次" in text_s and
                      w4.settings["plugin_settings"]["sample_header"]["run_count"] == 1,
                      "示例插件动作生效并记录运行次数")
            w4.plugin_manager.set_enabled("sample_header", False, persist=False)
            check(not rec_s.enabled and
                  (act_s is None or act_s not in w4.plugin_menu.actions()),
                  "示例插件可禁用并自动移除动作")
        finally:
            w4.close()
    finally:
        QMessageBox.warning = warn_old
        shutil.rmtree(tmp, ignore_errors=True)


def test_encoding_convert():
    """编码转换：GBK → UTF-8（无 BOM/带 BOM）、回写 GBK、自动转码设置、批量与失败回滚。"""
    print("\n=== 8c. 编码转换（GBK → UTF-8）===")
    from PySide6.QtWidgets import QMessageBox

    # 服务层：target_info / encode_as 保真换行与 BOM
    raw = (FIX / "gbk_chinese_crlf.cpp").read_bytes()
    text, info0 = es.decode_document(raw)
    check(info0.codec == "gbk", "编码转换夹具按 GBK 解码")
    u8 = es.encode_as(text, es.target_info("utf-8", info0))
    iu = es.detect(u8)
    check(iu.encoding == "UTF-8" and iu.bom_name == "无" and iu.line_ending == "CRLF" and
          "中文" in u8.decode("utf-8") and not u8.startswith(es.BOM_UTF8),
          "GBK → UTF-8 无 BOM、中文正确且保留 CRLF")
    ub = es.encode_as(text, es.target_info("utf-8-bom", info0))
    check(ub.startswith(es.BOM_UTF8) and es.detect(ub).bom_name == "UTF-8 BOM",
          "UTF-8 带 BOM 目标写入 BOM")
    gb = es.encode_as(text, es.target_info("gbk", info0))
    check(gb == raw and es.detect(gb).codec == "gbk",
          "同一文本转回 GBK 与原始 GBK 字节一致（中文/CRLF 无损）")
    check(schema.DEFAULT_SETTINGS["auto_utf8_on_save"] is False and
          schema.sanitize_settings({"auto_utf8_on_save": True}, ROOT)["auto_utf8_on_save"] is True
          and schema.sanitize_settings({"auto_utf8_on_save": "yes"}, ROOT)["auto_utf8_on_save"] is False,
          "配置校验：auto_utf8_on_save 默认 False，仅接受 bool")

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_sw_enc_"))
    win = None
    q_old = QMessageBox.question
    crit_old = QMessageBox.critical
    try:
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        check(win.encoding_menu.title().startswith("编码转换") and
              all(a in win.encoding_menu.actions() for a in (
                  win.a_auto_utf8, win.a_convert_utf8, win.a_convert_utf8_bom,
                  win.a_convert_gbk, win.a_convert_all)),
              "工具菜单含「编码转换」子菜单及 5 个动作")
        check(win.a_convert_utf8.shortcut().toString() == "Ctrl+Shift+U",
              "当前文件转 UTF-8 快捷键 Ctrl+Shift+U")
        check(any(win.a_convert_utf8 in sub.actions() for _t, sub in win.feature_groups),
              "功能栏「工具与帮助」含编码转换入口")

        content = "// 中文注释：你好\r\nint main() {\r\n    return 0;\r\n}\r\n"
        gbk_src = tmp / "gbk_file.cpp"
        gbk_src.write_bytes(content.encode("gbk"))
        check(win.open_file(gbk_src, ask=False) and win.doc().info.codec == "gbk" and
              "中文注释" in win.editor().toPlainText(),
              "打开 GBK 文件识别为 GBK 且中文正常")
        check(win.convert_current_to_utf8() is True, "当前文件转 UTF-8 返回成功")
        d = win.doc()
        new_bytes = gbk_src.read_bytes()
        check(new_bytes == content.encode("utf-8") and not new_bytes.startswith(es.BOM_UTF8)
              and d.info.codec == "utf-8" and d.info.bom_name == "无" and d.dirty is False,
              "GBK 文件已写为 UTF-8 无 BOM，文档元数据同步且不标脏")
        check(es.detect(new_bytes).encoding == "UTF-8" and
              new_bytes.count(b"\r\n") == content.count("\n") and
              "中文注释" in new_bytes.decode("utf-8"),
              "转换后编码判定 UTF-8、CRLF 与中文保持")
        check("UTF-8" in win.lbl_encoding.text(), "状态栏编码显示更新为 UTF-8")
        check(win.convert_current_to_utf8() is True and gbk_src.read_bytes() == new_bytes,
              "已是 UTF-8 时再次转换不改写字节（幂等）")
        check(win.convert_current_encoding("utf-8-bom") is True and
              gbk_src.read_bytes().startswith(es.BOM_UTF8) and
              win.doc().info.bom_name == "UTF-8 BOM",
              "转 UTF-8 带 BOM 写入 BOM 并更新元数据")
        check(win.convert_current_encoding("gbk") is True and
              gbk_src.read_bytes() == content.encode("gbk") and
              win.doc().info.codec == "gbk",
              "转回 GBK/CP936 字节与原始 GBK 一致")

        # 写盘失败：编码元数据与源文件保持不变
        before_bytes = gbk_src.read_bytes()
        d = win.doc()
        old_path = d.path
        ro_dir = tmp / "as_dir.cpp"; ro_dir.mkdir()
        d.path = ro_dir
        QMessageBox.critical = lambda *a, **k: QMessageBox.StandardButton.Ok
        try:
            ok_fail = win.convert_current_to_utf8()
        finally:
            QMessageBox.critical = crit_old
            d.path = old_path
        check(ok_fail is False and d.info.codec == "gbk" and d.dirty is False and
              gbk_src.read_bytes() == before_bytes,
              "转换写盘失败：返回 False，编码元数据与源文件保持不变")

        # 混合编码：确认框选「否」不转换
        mixed = tmp / "mixed.cpp"
        mixed_bytes = (FIX / "utf8_mixed_gbk.cpp").read_bytes()
        mixed.write_bytes(mixed_bytes)
        win.open_file(mixed, ask=False)
        d = win.doc()
        check(d.info.mixed is True, "混合编码文件识别为 mixed")
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        try:
            r_no = win.convert_current_to_utf8()
        finally:
            QMessageBox.question = q_old
        check(r_no is False and mixed.read_bytes() == mixed_bytes and d.info.mixed is True,
              "混合编码转换确认选「否」：不转换、不改文件")

        # 目标 GBK 含字符集外字符：确认框选「否」不转换
        u8src = tmp / "emoji.cpp"
        emoji_text = "// 中文🙂\r\nint main(){return 0;}\r\n"
        u8src.write_bytes(emoji_text.encode("utf-8"))
        win.open_file(u8src, ask=False)
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        try:
            r_no2 = win.convert_current_encoding("gbk")
        finally:
            QMessageBox.question = q_old
        check(r_no2 is False and win.doc().info.codec == "utf-8" and
              u8src.read_bytes() == emoji_text.encode("utf-8"),
              "转 GBK 含字符集外字符：确认选「否」不转换")

        # 自动转码设置：开启后保存 GBK 文件即转 UTF-8；关闭后保持 GBK
        auto_src = tmp / "auto.cpp"
        auto_src.write_bytes(content.encode("gbk"))
        win.open_file(auto_src, ask=False)
        check(win.settings.get("auto_utf8_on_save") is False, "自动转码设置默认关闭")
        win.set_auto_utf8_on_save(True)
        check(win.settings["auto_utf8_on_save"] is True and win.a_auto_utf8.isChecked(),
              "开启自动转码设置并同步勾选状态")
        check(win.save_current() is True and
              auto_src.read_bytes() == content.encode("utf-8") and
              win.doc().info.codec == "utf-8" and win.doc().dirty is False,
              "开启自动转码后保存未修改 GBK 文件即转为 UTF-8（无 BOM）")
        win.set_auto_utf8_on_save(False)
        ksrc = tmp / "keep_gbk.cpp"
        ksrc.write_bytes(content.encode("gbk"))
        win.open_file(ksrc, ask=False)
        win.editor().setPlainText(content.replace("你好", "世界"))
        check(win.save_current() is True and es.detect(ksrc.read_bytes()).codec == "gbk" and
              "世界" in ksrc.read_bytes().decode("gbk"),
              "关闭自动转码后保存 GBK 文件仍按 GBK 写回（默认行为不变）")

        # 未命名文件：仅更新编码元数据，不写盘
        win.new_file()
        win.editor().setPlainText("// 未命名\r\n")
        check(win.convert_current_encoding("gbk", confirm=False) is True and
              win.doc().info.codec == "gbk" and win.doc().untitled is True and
              win.doc().dirty is True,
              "未命名文件转换仅更新编码元数据并标记待保存")

        # 批量转换：GBK 与无替换符的混合编码文件一并转 UTF-8；含坏字节的混合文件跳过
        wb = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        try:
            b1 = tmp / "b1.cpp"; b1.write_bytes("// 批一\r\nint a;\r\n".encode("gbk"))
            b2 = tmp / "b2.cpp"; b2.write_bytes("// 批二\r\nint b;\r\n".encode("gbk"))
            mixed.write_bytes(mixed_bytes)
            wb.open_file(b1, ask=False)
            wb.open_file(b2, ask=False)
            wb.open_file(mixed, ask=False)
            n = wb.convert_all_open_to_utf8(confirm=False)
            mb = mixed.read_bytes()
            check(n == 3 and es.detect(b1.read_bytes()).encoding == "UTF-8" and
                  es.detect(b2.read_bytes()).encoding == "UTF-8" and
                  "批一" in b1.read_bytes().decode("utf-8") and
                  es.detect(mb).encoding == "UTF-8" and
                  "中文注释" in mb.decode("utf-8") and "中文输出" in mb.decode("utf-8") and
                  wb.doc().info.mixed is False,
                  "批量转换：GBK 与混合编码文件均无损转为 UTF-8（两段中文均正确）")
            check(wb.convert_all_open_to_utf8(confirm=False) == 0,
                  "无可转换 GBK 文件时批量返回 0")
        finally:
            wb.close()
    finally:
        QMessageBox.question = q_old
        QMessageBox.critical = crit_old
        if win is not None:
            win.close()
        shutil.rmtree(tmp, ignore_errors=True)


def test_encoding_mixed():
    """混合编码：逐段解码、打开确认框逐段选项、转换/批量/保存不再把 UTF-8 段写坏。"""
    print("\n=== 8d. 混合编码逐段识别与转换 ===")
    from PySide6.QtWidgets import QMessageBox, QFileDialog, QInputDialog

    raw = (FIX / "utf8_mixed_gbk.cpp").read_bytes()
    info = es.detect(raw)
    check(info.encoding == "混合编码" and info.mixed and info.needs_confirm,
          "混合编码识别为 mixed 且需确认")
    text, dinfo = es.decode_document(raw, es.detect(raw))
    check("// 中文注释" in text and '"中文输出"' in text and "\ufffd" not in text and
          dinfo.replace_count == 0,
          "混合编码逐段解码：GBK 段与 UTF-8 段中文均正确、无替换符")
    check(es.encode_document(text, dinfo, raw, text) == raw,
          "混合编码未修改时按原字节保真写回（sha256 全等）")

    # 紧邻（无 ASCII 分隔）的 GBK/UTF-8 字节也能正确拆开
    expect_adj = {"GBK+UTF-8": "中文输出", "UTF-8+GBK": "中文输出",
                  "UTF-8+GBK+UTF-8": "中文输出结束"}
    for label, blob in (
            ("GBK+UTF-8", "中文".encode("gbk") + "输出".encode("utf-8")),
            ("UTF-8+GBK", "中文".encode("utf-8") + "输出".encode("gbk")),
            ("UTF-8+GBK+UTF-8", "中文".encode("utf-8") + "输出".encode("gbk") +
             "结束".encode("utf-8"))):
        t, unk = es.decode_hybrid(blob)
        check(t == expect_adj[label] and unk == 0 and es.detect(blob).mixed,
              "紧邻混合字节逐段解码 " + label)

    # GBK 尾字节落在 ASCII 区间（0x40-0x7E）的字符（如「丂」81 40）不再被误判
    lt = "// 丂\r\n".encode("gbk")
    li = es.detect(lt)
    lt_text, _ = es.decode_document(lt, li)
    check(li.encoding == "GBK/CP936(ANSI)" and li.confidence == "Medium" and
          not li.mixed and "丂" in lt_text,
          "GBK 低位尾字节字符（丂 0x81 0x40）正确识别为 GBK")

    # 含无法识别字节的混合文件：仍逐段解码，仅坏字节记替换符
    bad_raw = raw + b"// \xff\xff\r\n"
    bad_info = es.detect(bad_raw)
    bad_text, bad_info2 = es.decode_document(bad_raw, bad_info)
    check(bad_info.mixed and bad_info2.replace_count == 2 and
          "中文注释" in bad_text and "中文输出" in bad_text,
          "混合编码含坏字节：逐段解码正常内容，坏字节计 2 个替换符")

    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_mixed_"))
    win = None
    q_old, crit_old = QMessageBox.question, QMessageBox.critical
    try:
        win = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        mixed = tmp / "open.cpp"
        mixed.write_bytes(raw)

        # 1) 普通打开（ask=False）：编辑区两段中文都正确
        win.open_file(mixed, ask=False)
        d = win.doc()
        shown = win.editor().toPlainText()
        check(d.info.mixed is True and "// 中文注释" in shown and '"中文输出"' in shown and
              "\ufffd" not in shown,
              "打开混合编码文件：编辑区同时正确显示 GBK 段与 UTF-8 段")

        # 2) 转换确认选「否」不写盘
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.No
        try:
            r_no = win.convert_current_to_utf8()
        finally:
            QMessageBox.question = q_old
        check(r_no is False and mixed.read_bytes() == raw and d.info.mixed is True,
              "混合编码转换确认选「否」：不转换、不改文件")

        # 3) 确认选「是」：两段中文无损统一为 UTF-8 无 BOM，保留 CRLF
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        try:
            r_ok = win.convert_current_to_utf8()
        finally:
            QMessageBox.question = q_old
        expect_u8 = ("#include <iostream>\r\n\r\nint main() {\r\n"
                     "    // 中文注释\r\n"
                     '    std::cout << "中文输出" << std::endl;\r\n'
                     "    return 0;\r\n}\r\n").encode("utf-8")
        check(r_ok is True and mixed.read_bytes() == expect_u8 and
              es.detect(mixed.read_bytes()).encoding == "UTF-8" and
              d.info.codec == "utf-8" and d.info.mixed is False and d.dirty is False,
              "混合编码转 UTF-8：GBK 段与 UTF-8 段均无损、CRLF/无 BOM 保持")
        check("中文注释" in win.editor().toPlainText() and
              "中文输出" in win.editor().toPlainText(),
              "混合编码转换后编辑区文本保持正确")

        # 4) 混合编码转 GBK：UTF-8 段也统一为 GBK
        mixed_gbk = tmp / "to_gbk.cpp"
        mixed_gbk.write_bytes(raw)
        win.open_file(mixed_gbk, ask=False)
        QMessageBox.question = lambda *a, **k: QMessageBox.StandardButton.Yes
        try:
            r_gbk = win.convert_current_encoding("gbk")
        finally:
            QMessageBox.question = q_old
        gb = mixed_gbk.read_bytes()
        check(r_gbk is True and es.detect(gb).codec == "gbk" and
              "中文注释" in gb.decode("gbk") and "中文输出" in gb.decode("gbk"),
              "混合编码转 GBK：UTF-8 段统一为 GBK 且中文无乱码")

        # 5) 打开确认框选「按混合编码逐段识别打开（推荐）」
        mixed_ask = tmp / "ask.cpp"
        mixed_ask.write_bytes(raw)
        cap = {}
        had_exec = "exec" in QMessageBox.__dict__
        old_exec = QMessageBox.__dict__.get("exec")
        had_clicked = "clickedButton" in QMessageBox.__dict__
        old_clicked = QMessageBox.__dict__.get("clickedButton")
        QMessageBox.exec = lambda self: cap.setdefault("box", self) and 0
        QMessageBox.clickedButton = lambda self: next(
            (b for b in self.buttons() if "逐段识别" in b.text()), None)
        try:
            opened = win.open_file(mixed_ask, ask=True)
        finally:
            if had_exec:
                QMessageBox.exec = old_exec
            else:
                delattr(QMessageBox, "exec")
            if had_clicked:
                QMessageBox.clickedButton = old_clicked
            else:
                delattr(QMessageBox, "clickedButton")
        texts = [b.text() for b in cap["box"].buttons()] if "box" in cap else []
        cur = win.editor().toPlainText()
        check(opened is True and any("逐段识别" in t for t in texts) and
              "// 中文注释" in cur and '"中文输出"' in cur and win.doc().info.mixed is True,
              "打开确认框提供「逐段识别（推荐）」选项且打开后两段中文均正确")

        # 6) 编辑后原地保存（未开启自动转码）：按 GBK 统一写回，元数据刷新为干净 GBK
        mixed_save = tmp / "save_inplace.cpp"
        mixed_save.write_bytes(raw)
        win.open_file(mixed_save, ask=False)
        win.editor().setPlainText(win.editor().toPlainText().replace("注释", "说明"))
        ok_save = win.save_current()
        sb = mixed_save.read_bytes()
        sd = win.doc()
        check(ok_save is True and es.detect(sb).codec == "gbk" and
              not es.detect(sb).mixed and "中文说明" in sb.decode("gbk") and
              "中文输出" in sb.decode("gbk") and sd.info.mixed is False and
              sd.info.codec == "gbk",
              "混合编码编辑后保存：统一为 GBK，文档元数据同步为干净 GBK")

        # 7) 另存为 UTF-8：写出的内容两段中文正确，且 mixed 标记被清除
        mixed_as = tmp / "save_as.cpp"
        mixed_as.write_bytes(raw)
        win.open_file(mixed_as, ask=False)
        target = tmp / "saved_utf8.cpp"
        old_gsf, old_gi = QFileDialog.getSaveFileName, QInputDialog.getItem
        QFileDialog.getSaveFileName = lambda *a, **k: (str(target), "*.cpp")
        QInputDialog.getItem = lambda *a, **k: ("UTF-8 无 BOM", True)
        try:
            saved = win.save_as()
        finally:
            QFileDialog.getSaveFileName, QInputDialog.getItem = old_gsf, old_gi
        check(saved is True and target.read_bytes() == expect_u8 and
              win.doc().info.mixed is False and win.doc().info.codec == "utf-8",
              "混合编码另存为 UTF-8：两段中文无损且元数据为干净 UTF-8")

        # 8) 开启自动转码后编辑保存：直接转为 UTF-8
        win.set_auto_utf8_on_save(True)
        mixed_auto = tmp / "auto_mixed.cpp"
        mixed_auto.write_bytes(raw)
        win.open_file(mixed_auto, ask=False)
        win.editor().setPlainText(win.editor().toPlainText().replace("注释", "备注"))
        ok_auto = win.save_current()
        ab = mixed_auto.read_bytes()
        check(ok_auto is True and es.detect(ab).encoding == "UTF-8" and
              "中文备注" in ab.decode("utf-8") and "中文输出" in ab.decode("utf-8") and
              win.doc().info.codec == "utf-8" and win.doc().info.mixed is False,
              "开启自动转码：混合编码保存时无损统一转为 UTF-8")
        win.set_auto_utf8_on_save(False)

        # 9) 批量转换：无坏字节的混合文件一并转换，含坏字节的跳过
        wb = mw.MainWindow(settings=mw.fresh_settings(), persist_window=False)
        try:
            m_ok = tmp / "batch_mixed.cpp"; m_ok.write_bytes(raw)
            m_bad = tmp / "batch_bad.cpp"; m_bad.write_bytes(bad_raw)
            wb.open_file(m_ok, ask=False)
            wb.open_file(m_bad, ask=False)
            n = wb.convert_all_open_to_utf8(confirm=False)
            check(n == 1 and es.detect(m_ok.read_bytes()).encoding == "UTF-8" and
                  "中文注释" in m_ok.read_bytes().decode("utf-8") and
                  "中文输出" in m_ok.read_bytes().decode("utf-8") and
                  m_bad.read_bytes() == bad_raw,
                  "批量转换：干净混合文件转 UTF-8，含坏字节混合文件跳过")
        finally:
            wb.close()
    finally:
        QMessageBox.question = q_old
        QMessageBox.critical = crit_old
        if win is not None:
            win.close()
        shutil.rmtree(tmp, ignore_errors=True)


def test_robustness_review():
    """全面复查加固：日志 / 配置控制字符 / 样式容错与路径穿越 / 流式解码 /
    编译目录不可用 / 控制台 % 路径 / 调试清理 / 插件异常隔离 / 查找替换与编码框边界。"""
    print("\n=== 19. 工程健壮性复查（日志/校验/资源清理/边界）===")
    import applog
    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_selftest_review_"))
    try:
        _robustness_review_body(tmp, applog)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _robustness_review_body(tmp, applog):
    from PySide6.QtWidgets import QMessageBox, QPushButton

    # ---- 1) 运行日志 ----
    probe = "robustness_probe_%d" % os.getpid()
    applog.get_logger("selftest").warning(probe)
    log_file = Path(os.environ["CPPSTUDIO_LOG_DIR"]) / "cppstudio.log"
    check(log_file.is_file() and probe in log_file.read_text(encoding="utf-8", errors="replace"),
          "运行日志写入 CPPSTUDIO_LOG_DIR/cppstudio.log")
    check(not str(log_file).lower().startswith(str(ROOT / "logs").lower()),
          "自测日志已重定向到 .tmp/logs，不写入安装目录 logs/")

    # ---- 2) 配置校验：控制字符 / 超大文件 ----
    s = schema.sanitize_settings(
        {"font_family": "Con\x00sol\nX", "toolchain": "C:\\a\tb",
         "last_dir": str(tmp) + "\x00bad"}, tmp)
    check("\x00" not in s["font_family"] and "\n" not in s["font_family"]
          and "\t" not in s["toolchain"] and s["last_dir"] == str(tmp),
          "配置字符串含 NUL/控制字符时被清理且不崩溃（last_dir 回落默认）")
    big = tmp / "big.json"
    big.write_text('{"a":"' + "x" * (schema.MAX_SETTINGS_BYTES + 16) + '"}', encoding="utf-8")
    check(schema.read_settings_file(big) == {}, "超大配置文件(>2MB)按损坏处理返回空字典")

    # ---- 3) 样式文件容错 + 导出路径穿越防护 ----
    bad_syntax = tmp / "bad.syntax"
    bad_syntax.write_text(
        "[Editor.Custom]\nReserved Word=$00FF0000\nComment=bad, value\n"
        "Space=$00171717, $00FFFFFF\n[Export]\nDirectory=../../evil\n"
        "FileName=../x.syntax\n", encoding="utf-8")
    m = st.SyntaxTheme.load(bad_syntax)
    sc = m.scheme()
    check(sc["keyword"] == "#FFFFFF" and sc["background"] == "#FFFFFF"
          and m.color("Space", 4) == "#FFFFFF" and m.color("不存在", 0) == "#FFFFFF",
          "畸形 .syntax（缺列/越界）不抛异常，配色回落安全默认值")
    m = st.SyntaxTheme.load()
    m.export_cfg["Directory"] = ".."
    m.export_cfg["FileName"] = "evil.syntax"
    raised1 = False
    try:
        m.export()
    except ValueError:
        raised1 = True
    m.export_cfg["Directory"] = str(tmp)
    m.export_cfg["FileName"] = "evil.syntax"
    raised2 = False
    try:
        m.export()
    except ValueError:
        raised2 = True
    check(raised1 and raised2 and not (ROOT.parent / "evil.syntax").exists()
          and not (tmp / "evil.syntax").exists(),
          "样式导出拒绝 .. 与绝对路径（ValueError，不落盘到程序目录外）")

    # ---- 4) 流式解码（编译/调试输出跨块不截断中文）----
    sd1 = es.StreamDecoder()
    u8 = "中文输出测试ABC\n".encode("utf-8")
    out1 = "".join(sd1.feed(bytes([b])) for b in u8) + sd1.flush()
    check(out1 == "中文输出测试ABC\n", "StreamDecoder 逐字节 UTF-8 不产生替换符")
    sd2 = es.StreamDecoder()
    gbk_text = "编译成功：中文\r\n"
    gb = gbk_text.encode("gbk")
    out2 = "".join(sd2.feed(gb[i:i + 1]) for i in range(len(gb))) + sd2.flush()
    check(out2 == gbk_text, "StreamDecoder 逐字节 GBK 不产生替换符")
    sd3 = es.StreamDecoder()
    z = "中".encode("utf-8")
    out3 = sd3.feed(z[:2]) + sd3.feed(z[2:]) + sd3.flush()
    check(out3 == "中", "StreamDecoder 残缺 UTF-8 尾字节跨块拼合")
    sd4 = es.StreamDecoder()
    out4 = sd4.feed(b"plain ascii\n") + sd4.flush()
    check(out4 == "plain ascii\n", "StreamDecoder 纯 ASCII 立即提交且 flush 无残留")

    # ---- 5) 编译服务：输出目录不可用不崩溃；控制台路径含 % ----
    blocker = tmp / "blocker_file"
    blocker.write_text("x", encoding="utf-8")
    svc = CompilerService(TOOLCHAIN, blocker)
    got = []
    svc.output.connect(lambda k, t: got.append(t))
    check(not svc._build_ready("compile") and svc._build_error != ""
          and "输出目录不可用" in "".join(got),
          "输出目录被文件占用时构造不崩溃，_build_ready 返回 False 并提示")
    pct_dir = tmp / "out%1"
    pct_dir.mkdir()
    psrc = tmp / "pct.cpp"
    psrc.write_text('#include <cstdio>\nint main(){ printf("PCT_OUTPUT_OK\\n"); return 0; }\n',
                    encoding="utf-8")
    rc = compile_sync(TOOLCHAIN, pct_dir, psrc, es.detect(psrc.read_bytes()))
    if rc["code"] == 0 and "%" in str(rc["exe"]):
        svc2 = CompilerService(TOOLCHAIN, pct_dir)
        got2 = []
        svc2.output.connect(lambda k, t: got2.append(t))
        okc = svc2.run_console(rc["exe"])
        t0 = time.monotonic()
        while time.monotonic() - t0 < 15 and "PCT_OUTPUT_OK" not in "".join(got2):
            APP.processEvents(); time.sleep(0.02)
        txt2 = "".join(got2)
        svc2.cleanup_console()
        check(okc and "PCT_OUTPUT_OK" in txt2,
              "控制台运行：路径含 % 的程序可正常启动并把输出镜像到面板")
        check(svc2._console_proc is None and svc2._temp_files == [],
              "控制台清理后进程与临时日志均已回收")
    else:
        check(False, "含 % 路径的探针编译失败: %s" % rc.get("output"))

    # ---- 6) 调试服务停止清理 ----
    dbg = DebugService(TOOLCHAIN)
    dbg.breakpoints = {4: "1"}
    dbg._buf = b"abc"
    dbg._pending_bp_lines = [4]
    raised = False
    try:
        dbg.stop()
    except Exception:
        raised = True
    check(not raised and dbg.breakpoints == {} and dbg._buf == b""
          and dbg._pending_bp_lines == [] and dbg.proc is None and not dbg.active,
          "DebugService.stop 清空断点/缓冲区/待处理断点并复位状态")

    # ---- 7) 插件：持久化异常隔离 + 清单损坏/越界登记为错误 ----
    calls = []

    def bad_persist():
        calls.append(1)
        raise RuntimeError("boom")

    class _Stub:
        settings = {"plugins": {}, "plugin_settings": {}}

    mgr = plugins.PluginManager(_Stub(), tmp / "no_plugins",
                                persist_callback=bad_persist, menu=None)
    raised = False
    try:
        mgr._persist()
    except Exception:
        raised = True
    check(not raised and calls, "插件配置持久化抛异常被隔离，不影响启用/禁用")
    check(plugins.discover(tmp / "missing_plugins") == [], "插件目录缺失返回空列表")
    pdir = tmp / "plugins_t"
    (pdir / "b1").mkdir(parents=True)
    (pdir / "b1" / "plugin.json").write_text("{bad json", encoding="utf-8")
    (pdir / "b2").mkdir()
    (pdir / "b2" / "plugin.json").write_text(
        json.dumps({"id": "x1", "entry": "../evil.py"}), encoding="utf-8")
    recs = plugins.discover(pdir)
    check(len(recs) == 2 and all(r.status == "error" for r in recs),
          "插件清单损坏 / entry 越界登记为错误记录，不抛出")

    # ---- 8) 编码确认框：直接关窗（clickedButton 为 None）不误判 ----
    win = MainWindow(settings=mw.fresh_settings(), persist_window=False)
    old_exec, old_clicked = QMessageBox.exec, QMessageBox.clickedButton
    QMessageBox.exec = lambda self: 0
    QMessageBox.clickedButton = lambda self: None
    try:
        info = es.EncodingInfo("GBK/CP936(ANSI)", "gbk", b"", "无", "CRLF",
                               True, "Low", "test")
        picked = win.ask_encoding(Path("x.cpp"), info)
    except Exception:
        picked = "raised"
    finally:
        QMessageBox.exec, QMessageBox.clickedButton = old_exec, old_clicked
    check(picked is None, "编码确认框未选择（None）返回 None，不误按 GBK 打开")

    # ---- 9) 查找替换：无关选区不误替换 ----
    win.new_file()
    e = win.editor()
    e.setPlainText("Foo bar foo")
    win.find_replace_dialog()
    dlg = win._find_replace_dlg
    edits = dlg.findChildren(QLineEdit)
    btns = {b.text(): b for b in dlg.findChildren(QPushButton)}
    edits[0].setText("Foo")
    edits[1].setText("ZZZ")
    c = e.textCursor()
    c.setPosition(4)
    c.setPosition(7, QTextCursor.MoveMode.KeepAnchor)   # 选中无关文本 "bar"
    e.setTextCursor(c)
    btns["替换"].click()
    check(e.toPlainText() == "Foo bar foo"
          and e.textCursor().selectedText().lower() == "foo",
          "替换：无关选区不被误替换，改为定位下一个匹配项")
    c = e.textCursor()
    c.setPosition(0)
    c.setPosition(3, QTextCursor.MoveMode.KeepAnchor)   # 选中 "Foo"
    e.setTextCursor(c)
    btns["替换"].click()
    check(e.toPlainText() == "ZZZ bar foo", "替换：选区等于查找词时正确替换")
    btns["关闭"].click()
    APP.processEvents()
    win.close()
    APP.processEvents()


def test_file_colors():
    """按文件扩展名区分标签颜色：头文件固定红 / 登记源文件蓝 / 其余不着色，动态同步。"""
    print("\n=== 20. 文件标签颜色（按扩展名）===")
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QFileDialog, QInputDialog
    import file_colors as fc

    def norm(hexstr):
        return str(hexstr or "").lower()

    def is_red(hexstr):
        c = QColor(hexstr)
        return c.red() > max(c.green(), c.blue())

    def is_blue(hexstr):
        c = QColor(hexstr)
        return c.blue() > max(c.red(), c.green())

    # ---- 1) 规则表：头文件固定红色，源文件蓝色，红色绝不落到非头文件 ----
    hdrs = (".h", ".hpp", ".hh", ".hxx", ".h++", ".H", ".HPP", ".HH", ".HXX")
    srcs = (".c", ".cpp", ".cc", ".cxx", ".C", ".CPP", ".CC", ".CXX")
    check(all(fc.color_kind("file" + e) == fc.RED for e in hdrs),
          "头文件扩展名（.h/.hpp/.hh/.hxx/.h++，大小写不敏感）映射为红色")
    check(all(fc.color_kind("file" + e) == fc.BLUE for e in srcs),
          "源文件扩展名（.c/.cpp/.cc/.cxx，大小写不敏感）映射为蓝色")
    check(set(fc.HEADER_EXTENSIONS).isdisjoint(fc.SOURCE_EXTENSIONS) and
          all(e in fc.HEADER_EXTENSIONS
              for e, c in fc.EXTENSION_COLORS.items() if c == fc.RED),
          "映射表校验：头/源扩展名集合不相交，红色只属于头文件扩展名")
    check(all(fc.color_kind(n) is None for n in
              ("readme.txt", "data.json", "Makefile", "a.hpp.bak", "b.h.orig", "noext")) and
          fc.tab_text_color(None, dark=True, selected=False) is None,
          "未登记扩展名不着色（.txt/.json/无扩展名/非头文件多后缀均不会变红）")
    check(fc.color_kind("a.tar.h") == fc.RED and
          fc.color_kind(Path("dir") / "x.HPP") == fc.RED,
          "多后缀按最后后缀判定，Path 对象同样适用")
    check(all(is_red(fc.tab_text_color(fc.RED, dark=d, selected=s))
              for d in (False, True) for s in (False, True)) and
          all(is_blue(fc.tab_text_color(fc.BLUE, dark=d, selected=s))
              for d in (False, True) for s in (False, True)),
          "暗/亮主题 × 选中/未选中的红色、蓝色阶保持红/蓝主通道语义")
    check(all(is_red(fc.tab_icon_color(fc.RED, dark=d)) and
              is_blue(fc.tab_icon_color(fc.BLUE, dark=d)) and
              fc.tab_icon_color(None, dark=d) is None
              for d in (False, True)) and
          fc.tab_icon_color(fc.RED, dark=True) != fc.tab_icon_color(fc.RED, dark=False) and
          fc.tab_icon_color(fc.BLUE, dark=True) != fc.tab_icon_color(fc.BLUE, dark=False) and
          is_red(fc.explorer_icon_color(fc.RED)) and
          is_blue(fc.explorer_icon_color(fc.BLUE)) and
          fc.explorer_icon_color(None) is None,
          "文件图标主体色：头文件红 / 源文件蓝（暗亮各一档 + 资源管理器独立配色），未登记无红蓝色")
    # ---- 1b) 接口与配色固化（v1 冻结，2026-12-22 确认）：改名 / 改色 / 改文件名都会在此报警 ----
    frozen_palettes = {
        fc.RED: {"base": "#D64545", "accent": "#FFC9B8", "dot": "#FFE6DE"},
        fc.BLUE: {"base": "#2E6EA8", "accent": "#3FC1C9", "dot": "#7FE3E8"},
    }
    check(fc.EXPLORER_ICON_PALETTES == frozen_palettes and
          fc.EXPLORER_GRADIENT_DARKEN == 185 and
          fc.EXPLORER_ICON_FILES == {fc.RED: "header.ico", fc.BLUE: "source.ico"} and
          fc.EXPLORER_ICON_COLORS == {fc.RED: "#D64545", fc.BLUE: "#2E6EA8"},
          "资源管理器图标配色 v1 冻结：红/蓝色板、渐变系数与文件名固定")
    _pal = fc.explorer_icon_palette(fc.RED)
    _pal["base"] = "#000000"
    check(fc.explorer_icon_palette(fc.RED) == frozen_palettes[fc.RED] and
          fc.explorer_icon_palette(fc.BLUE) == frozen_palettes[fc.BLUE] and
          fc.explorer_icon_palette(None) is None,
          "explorer_icon_palette 返回副本（外部改写不污染冻结配色），未登记返回 None")
    check(all(n in fc.__all__ for n in (
              "RED", "BLUE", "HEADER_EXTENSIONS", "SOURCE_EXTENSIONS", "EXTENSION_COLORS",
              "TAB_TEXT_COLORS", "TAB_ICON_COLORS", "EXPLORER_ICON_FILES",
              "EXPLORER_ICON_PALETTES", "EXPLORER_ICON_COLORS", "EXPLORER_GRADIENT_DARKEN",
              "extension_of", "color_kind", "tab_text_color", "tab_icon_color",
              "explorer_icon_color", "explorer_icon_palette")) and
          all(hasattr(fc, n) for n in fc.__all__) and len(fc.__all__) == len(set(fc.__all__)),
          "file_colors 对外接口清单 __all__ 完整、无重名且全部可解析")

    # ---- 2) 主窗口标签实际着色 + 切换/编辑/主题/拖动/另存/新建同步 ----
    tmp = Path(tempfile.mkdtemp(prefix="cppstudio_selftest_colors_"))
    win = None
    try:
        names = ("main.cpp", "util.h", "lib.hpp", "extra.hh", "types.hxx", "notes.txt")
        for n in names:
            (tmp / n).write_text("int main(){return 0;}\n", encoding="utf-8")
        win = MainWindow(settings=mw.fresh_settings(), persist_window=False)
        for n in names:
            win.open_file(tmp / n, ask=False)
        bar = win.tabs.tabBar()
        dark = win.settings["ui_theme"] == "暗色"
        fallback = "#e6e6e6" if dark else "#202020"

        def idx_of(name):
            for i in range(win.tabs.count()):
                if win.tabs.widget(i).doc.path.name == name:
                    return i
            return -1

        def color_of(name):
            i = idx_of(name)
            return norm(bar.tabTextColor(i).name()) if i >= 0 else ""

        def icon_kind(name):
            """读取标签图标 16x16 像素，按主通道判定图标类别（red / blue / neutral / none）。"""
            i = idx_of(name)
            if i < 0:
                return "missing"
            ic = bar.tabIcon(i)
            if ic.isNull():
                return "none"
            img = ic.pixmap(16, 16).toImage()
            red = blue = 0
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    if c.alpha() < 60:
                        continue
                    if c.red() > max(c.green(), c.blue()) + 30:
                        red += 1
                    elif c.blue() > max(c.red(), c.green()) + 30:
                        blue += 1
            if red > 20 and blue == 0:
                return fc.RED
            if blue > 20 and red == 0:
                return fc.BLUE
            if red == 0 and blue == 0:
                return "neutral"
            return "mixed"

        def all_icons_match():
            for i in range(win.tabs.count()):
                d = win.tabs.widget(i).doc
                exp = fc.color_kind(d.path) or "neutral"
                if icon_kind(d.path.name) != exp:
                    return False
            return True

        def all_colors_match():
            cur = win.tabs.currentIndex()
            is_dark = win.settings["ui_theme"] == "暗色"
            fb = "#e6e6e6" if is_dark else "#202020"
            for i in range(win.tabs.count()):
                d = win.tabs.widget(i).doc
                kind = fc.color_kind(d.path)
                exp = fc.tab_text_color(kind, dark=is_dark, selected=(i == cur))
                if exp is None:
                    exp = "#FFFFFF" if i == cur else fb
                if bar.tabTextColor(i).name().lower() != exp.lower():
                    return False
            return True

        sel_hdr = norm(fc.tab_text_color(fc.RED, dark=dark, selected=False))
        sel_hdr_on = norm(fc.tab_text_color(fc.RED, dark=dark, selected=True))
        sel_src = norm(fc.tab_text_color(fc.BLUE, dark=dark, selected=False))
        check(all(color_of(n) == sel_hdr for n in names[1:5]) and
              color_of("main.cpp") == sel_src,
              "打开后标签着色：头文件红、源文件蓝（当前标签之外均为未选中态）")
        check(color_of("notes.txt") == "#ffffff" and
              win.tabs.currentIndex() == idx_of("notes.txt"),
              "未登记扩展名保持主题选中文字色（白色），不被红/蓝覆盖")
        check(all(icon_kind(n) == fc.RED for n in names[1:5]) and
              icon_kind("main.cpp") == fc.BLUE and icon_kind("notes.txt") == "neutral" and
              all_icons_match(),
              "打开后文件图标着色：头文件红色 H 图标、源文件蓝色 C 图标、未登记灰白文档图标")

        win.tabs.setCurrentIndex(idx_of("util.h"))
        check(color_of("util.h") == sel_hdr_on and is_red(color_of("util.h")) and
              icon_kind("util.h") == fc.RED and icon_kind("main.cpp") == fc.BLUE and
              color_of("main.cpp") == sel_src and
              color_of("notes.txt") == fallback,
              "切换标签：选中头文件使用红色浅色阶与红色图标，源文件仍蓝、未登记回主题前景色")

        win.editor().setPlainText("int main(){return 1;}\n")
        check(win.tabs.tabText(bar.currentIndex()).endswith(" *") and
              color_of("util.h") == sel_hdr_on and icon_kind("util.h") == fc.RED,
              "编辑出现 * 标记后文字颜色与文件图标保持不变")

        win.set_ui_theme("亮色")
        l_hdr = norm(fc.tab_text_color(fc.RED, dark=False, selected=False))
        l_hdr_sel = norm(fc.tab_text_color(fc.RED, dark=False, selected=True))
        l_src = norm(fc.tab_text_color(fc.BLUE, dark=False, selected=False))
        check(color_of("util.h") == l_hdr_sel and color_of("lib.hpp") == l_hdr and
              color_of("main.cpp") == l_src and color_of("notes.txt") == "#202020" and
              all_colors_match() and is_red(l_hdr_sel) and is_blue(l_src),
              "切换亮色主题：全部标签切换到亮色红/蓝色阶，未登记用亮色前景色")
        bbar, bcur = win.bottom_tabs.tabBar(), win.bottom_tabs.currentIndex()
        check(all(bbar.tabTextColor(i).name() == ("#ffffff" if i == bcur else "#202020")
                  for i in range(win.bottom_tabs.count())),
              "底部输出面板标签保持原主题配色（未选中前景色 / 选中白色）")
        check(all_icons_match() and
              all(icon_kind(n) == (fc.RED if n in names[1:5] else
                                   fc.BLUE if n == "main.cpp" else "neutral")
                  for n in names) and
              all(bbar.tabIcon(i).isNull() for i in range(win.bottom_tabs.count())),
              "切换亮色主题后图标仍按红/蓝/中性分类，底部输出面板标签不带文件图标")
        win.set_ui_theme("暗色")

        win.tabs.setCurrentIndex(0)
        bar.moveTab(0, 3)
        APP.processEvents()
        check(all_colors_match() and all_icons_match() and
              color_of("main.cpp") == norm(fc.tab_text_color(fc.BLUE, dark=True, selected=True)) and
              all(color_of(n) == sel_hdr for n in ("util.h", "lib.hpp")) and
              icon_kind("main.cpp") == fc.BLUE and icon_kind("util.h") == fc.RED,
              "拖动标签后文字色与图标跟随对应文件，不因索引变化串色")

        # 另存为 .h：扩展名变化后颜色从未着色变为红色
        win.tabs.setCurrentIndex(idx_of("notes.txt"))
        before_as = color_of("notes.txt")
        target = tmp / "converted.h"
        old_gsf, old_gi = QFileDialog.getSaveFileName, QInputDialog.getItem
        QFileDialog.getSaveFileName = lambda *a, **k: (str(target), "*.h")
        QInputDialog.getItem = lambda *a, **k: ("UTF-8 无 BOM", True)
        try:
            saved = win.save_as()
        finally:
            QFileDialog.getSaveFileName, QInputDialog.getItem = old_gsf, old_gi
        check(saved is True and before_as == "#ffffff" and
              win.doc().path.name == "converted.h" and
              color_of("converted.h") == norm(fc.tab_text_color(fc.RED, dark=True, selected=True)) and
              icon_kind("converted.h") == fc.RED,
              "另存为 .h 后标签颜色与图标随新扩展名实时变为红色")

        win.new_file()
        check(win.doc().untitled and win.tabs.tabText(win.tabs.currentIndex()) == "untitled.cpp"
              and color_of("untitled.cpp") ==
              norm(fc.tab_text_color(fc.BLUE, dark=True, selected=True)) and
              icon_kind("untitled.cpp") == fc.BLUE,
              "新建未命名 .cpp 标签按蓝色文字与蓝色图标显示")
    finally:
        if win is not None:
            win.close()
        APP.processEvents()
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    test_encoding(); test_compiler(); test_exercises(); test_debug(); test_ctrl_wheel()
    test_editor_features(); test_gutter_drag(); test_window_state(); test_save_and_reveal()
    test_autosave_and_problem_jump()
    test_edit_enhancements()
    test_hardening()
    test_scrollbars(); test_plugins(); test_encoding_convert(); test_encoding_mixed()
    test_robustness_review()
    test_file_colors()
    test_style(); test_packaged(); test_std_and_cleanup()
    test_single_instance_and_tabs()
    test_associations(); test_launcher_fastpath(); test_startup_and_p0()
    ok = sum(1 for c, _ in RESULTS if c)
    print("\n合计: %d/%d 通过" % (ok, len(RESULTS)))
    print("失败项:", [l for c, l in RESULTS if not c] or "无")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
