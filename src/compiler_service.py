#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""编译与运行服务：复用 Dev-C++ 5.11 自带的 MinGW64/TDM-GCC 4.9.2，不升级工具链。

依据方案 §3.2 / §4.2 CompilerArgs、DiagnosticsCodec、ConsoleCodec，
G10/G12/G13/G14/G15、R6/R7/R8、C4「不替换工具链」。
输出捕获后按 UTF8ThenACP 解码，在 Unicode 面板显示，无需 chcp、无需改系统区域设置。
"""
from __future__ import annotations

import os
import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal, QCoreApplication

import applog
from encoding_service import (CODEC_TO_CHARSET_ARG, EncodingInfo, StreamDecoder,
                              decode_output)

log = applog.get_logger("compiler")

# TDM-GCC 4.9.2 支持的标准（实测 __cplusplus）：
#   c++98 / gnu++98   -> 199711L
#   c++11 / gnu++11   -> 201103L
#   c++14 / gnu++14   -> 201300L（GCC 4.9 的实验性 C++1y，非最终 201402L）
#   c++17 / gnu++17   -> 不支持（unrecognized command line option）
# 蓝桥杯官方比赛环境为 Dev-C++ 5.11「支持 C++11 标准」，需在编译选项里手动填 -std=c++11，
# 故「蓝桥杯专用」= 严格 ISO C++11，不使用 GNU 扩展、不使用 C++14。
LANQIAO_STANDARD = "c++11"
DEFAULT_CXX_STANDARD = LANQIAO_STANDARD
CXX_STANDARDS = ("c++11", "gnu++11", "c++98", "gnu++98", "c++14", "gnu++14")
CXX_STANDARD_LABELS = {
    "c++11": "C++11  [蓝桥杯专用 / Dev-C++ 5.11 官方]  严格 ISO，__cplusplus=201103",
    "gnu++11": "GNU C++11  ISO C++11 + GNU 扩展，__cplusplus=201103",
    "c++98": "C++98  严格 ISO 旧标准，__cplusplus=199711",
    "gnu++98": "GNU C++98  TDM-GCC 4.9.2 默认，__cplusplus=199711",
    "c++14": "C++14  实验性（__cplusplus=201300），比赛不建议",
    "gnu++14": "GNU C++14  实验性（__cplusplus=201300），比赛不建议",
}
CXX_PRESETS = {
    "蓝桥杯专用": ("c++11", "Dev-C++ 5.11 官方比赛环境，严格 ISO C++11（-std=c++11）"),
    "通用开发": ("gnu++11", "ISO C++11 + GNU 扩展，适合本地练习"),
    "旧版兼容": ("gnu++98", "GCC 4.9.2 默认旧标准，验证老代码"),
}
CREATE_NEW_CONSOLE = 0x00000010

DIAG_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):(?:(?P<col>\d+):)?\s*"
    r"(?P<kind>fatal error|error|warning|note)\s*:\s*(?P<msg>.*)$"
)


@dataclass
class Diagnostic:
    file: str
    line: int
    col: int
    kind: str
    msg: str


def parse_diagnostics(text: str) -> list[Diagnostic]:
    out = []
    for ln in text.splitlines():
        m = DIAG_RE.match(ln.strip())
        if m:
            out.append(Diagnostic(m.group("file"), int(m.group("line")),
                                  int(m.group("col") or 0), m.group("kind"),
                                  m.group("msg")))
    return out


def build_args(compiler: str, source: Path, exe: Path, info: EncodingInfo,
               compile_only: bool = False, std: str = DEFAULT_CXX_STANDARD) -> list[str]:
    """保持原有编译习惯：注入 -finput-charset / -std / -g，不改 -fexec-charset（R8 / D4 KeepDefault）。

    -g 生成行号信息，供单文件 gdb 调试定位使用；不影响运行期字节与字符串字面量。
    -std 仅对 C++ 源文件生效（C 文件用 gcc 默认 gnu11 兼容行为，不额外注入）。
    """
    charset = CODEC_TO_CHARSET_ARG.get(info.codec, "UTF-8")
    args = ["-finput-charset=" + charset, "-g"]
    is_cpp = Path(source).suffix.lower() != ".c"
    if is_cpp and std:
        args += ["-std=" + std]
    if compile_only:
        args += ["-c", str(source), "-o", str(exe.with_suffix(".o"))]
    else:
        args += ["-static-libgcc", "-o", str(exe), str(source)]
    return args


class CompilerService(QObject):
    """异步编译/运行，供 GUI 使用。signals: output(kind, text), diagnostics(list), finished(kind, code)."""

    output = Signal(str, str)
    diagnostics = Signal(list)
    finished = Signal(str, int)

    def __init__(self, toolchain: Path, build_dir: Path, parent=None):
        super().__init__(parent)
        self.toolchain = Path(toolchain)
        self.build_dir = Path(build_dir)
        self._build_error = ""
        try:
            self.build_dir.mkdir(parents=True, exist_ok=True)
        except OSError as ex:
            # 只读目录/路径被文件占用：不在构造阶段崩溃，编译/运行时再给出明确提示
            self._build_error = str(ex)
            log.warning("无法创建输出目录 %s: %s", self.build_dir, ex)
        self._proc: QProcess | None = None
        self._console_proc: subprocess.Popen | None = None
        self._console_timer = QTimer(self)
        self._console_timer.setInterval(250)
        self._console_timer.timeout.connect(self._poll_console)
        self._kind = ""
        self.last_exe: Path | None = None
        self.last_diagnostics: list[Diagnostic] = []
        self.output_policy = "UTF8ThenACP"
        self.cxx_standard = DEFAULT_CXX_STANDARD
        self.cxx_preset = "蓝桥杯专用"
        # 运行期临时文件登记表：当前仅控制台模式用一个 .log 收集原始输出字节，
        # 窗口关闭/程序退出时一并删除；.bat/.cmd 脚本一律不生成。
        self._temp_files: list[Path] = []
        # 控制台模式镜像：日志路径 + 已提交到面板的字节偏移
        self._console_log: Path | None = None
        self._console_log_pos = 0

    def _build_ready(self, kind: str) -> bool:
        """输出目录可用性检查；不可用时向对应面板给出原因并返回 False。"""
        if self.build_dir.is_dir():
            return True
        try:
            self.build_dir.mkdir(parents=True, exist_ok=True)
        except OSError as ex:
            self._build_error = str(ex)
        if self.build_dir.is_dir():
            return True
        self.output.emit(kind, "输出目录不可用: %s\n%s\n请检查目录权限，或先关闭占用该目录的程序。\n"
                         % (self.build_dir, self._build_error or "目录不存在且无法创建"))
        log.warning("输出目录不可用: %s (%s)", self.build_dir, self._build_error)
        return False

    def _start(self, program: str, args: list[str], workdir: Path, kind: str):
        if self._proc is not None:
            self.output.emit(kind, "已有进程在运行，请先停止。\n")
            return False
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        p.setWorkingDirectory(str(workdir))
        # 逐流增量解码：块边界不截断多字节字符（UTF-8/GBK 输出均可）
        streams = {"out": StreamDecoder(self.output_policy),
                   "err": StreamDecoder(self.output_policy)}

        def pump(channel: str, final: bool = False) -> str:
            if channel == "out":
                text = streams["out"].feed(bytes(p.readAllStandardOutput()), final)
            else:
                text = streams["err"].feed(bytes(p.readAllStandardError()), final)
            return text

        def on_out():
            text = pump("out")
            if text:
                self.output.emit(kind, text)

        err_text = []

        def on_err():
            text = pump("err")
            if text:
                err_text.append(text)
                self.output.emit(kind, text)

        p.readyReadStandardOutput.connect(on_out)
        p.readyReadStandardError.connect(on_err)
        self._kind = kind
        self._err_text = err_text

        def on_finished(code, _status):
            # 进程结束时把两条流排空并冲刷增量解码器，避免丢失末尾无换行的输出
            tail_out = pump("out", final=True)
            if tail_out:
                self.output.emit(kind, tail_out)
            tail_err = pump("err", final=True)
            if tail_err:
                err_text.append(tail_err)
                self.output.emit(kind, tail_err)
            text = "".join(err_text)
            self.last_diagnostics = parse_diagnostics(text)
            self.diagnostics.emit(list(self.last_diagnostics))
            self.output.emit(kind, "\n[退出码 %d]\n" % code)
            self._proc = None
            # 先断开父子关系再 deleteLater：若父对象（CompilerService）在延迟删除事件
            # 送达前被回收，仍作为子对象会让 C++ 对象被二次销毁导致进程 abort。
            p.setParent(None)
            p.deleteLater()                 # 释放 QProcess，避免每次编译累积子对象
            self.finished.emit(kind, code)

        p.finished.connect(on_finished)
        self._proc = p
        p.start(program, args)
        if not p.waitForStarted(10000):
            self.output.emit(kind, "无法启动: %s\n" % program)
            log.warning("无法启动进程: %s (%s)", program, p.errorString())
            self._proc = None
            p.setParent(None)
            p.deleteLater()
            return False
        return True

    @property
    def busy(self) -> bool:
        """是否有编译/输出面板程序进程在运行。"""
        return self._proc is not None

    @property
    def console_running(self) -> bool:
        """独立控制台窗口进程是否仍在运行。"""
        p = self._console_proc
        return p is not None and p.poll() is None

    def compile(self, source: Path, info: EncodingInfo):
        source = Path(source)
        compiler = str(self.toolchain / ("gcc.exe" if source.suffix.lower() == ".c" else "g++.exe"))
        if not Path(compiler).is_file():
            self.output.emit("compile", "未找到编译器: %s\n请检查「工具 → 设置工具链」中的 MinGW64 bin 目录。\n" % compiler)
            return False
        if not self._build_ready("compile"):
            return False
        exe = self.build_dir / (source.stem + ".exe")
        self.last_exe = exe
        args = build_args(compiler, source, exe, info, std=self.cxx_standard)
        self.output.emit("compile", "命令: %s %s\n\n" % (Path(compiler).name, " ".join(args)))
        return self._start(compiler, args, source.parent, "compile")

    def run(self, exe: Path | None = None, workdir: Path | None = None):
        """输出面板模式：捕获 stdout/stderr 到 Unicode 面板，stdin 由 write_stdin 提供。"""
        exe = Path(exe or self.last_exe or "")
        if not exe.is_file():
            self.output.emit("program", "可执行文件不存在，请先编译。\n")
            return False
        if not self._build_ready("program"):
            return False
        self.output.emit("program", "运行: %s\n\n" % exe.name)
        return self._start(str(exe), [], workdir or exe.parent, "program")

    def write_stdin(self, text: str) -> bool:
        """把输入栏内容写给正在运行的程序（cin / scanf）。本机 ACP=936，按 GBK 编码字节。"""
        p = self._proc
        if p is None or self._kind != "program" or p.state() == QProcess.ProcessState.NotRunning:
            return False
        if not text.endswith("\n"):
            text += "\n"
        try:
            p.write(text.encode("gbk", "replace"))
            return True
        except (OSError, UnicodeError):
            return False

    def compile_command(self, source: Path, info: EncodingInfo,
                        std: str | None = None) -> str:
        """返回真正会执行的编译命令（供配置预览 / CLI 状态 / 自检核对）。"""
        source = Path(source)
        compiler = str(self.toolchain / ("gcc.exe" if source.suffix.lower() == ".c" else "g++.exe"))
        exe = self.build_dir / (source.stem + ".exe")
        args = build_args(compiler, source, exe, info, std=std or self.cxx_standard)
        return "%s %s" % (Path(compiler).name, " ".join(args))

    def console_temp_files(self) -> list[Path]:
        """运行期临时命令行文件（*.bat / *.cmd / ConsolePauser 副本），本版不生成任何。"""
        pats = ("*.bat", "*.cmd", "*.pif", "*ConsolePauser*", "*pauser*")
        return sorted({p for pat in pats for p in self.build_dir.glob(pat)})

    def run_console(self, exe: Path | None = None, workdir: Path | None = None) -> bool:
        """独立控制台窗口：输出镜像到「程序输出」面板，结束后暂停等待按键。

        使用 cmd /D /C 的内建 pause 保留窗口，不依赖 ConsolePauser.exe，
        不生成 .bat/.cmd 脚本；仅用一个临时 .log 收集原始字节，供面板按
        UTF8ThenACP 解码显示，窗口关闭/停止时自动清理。
        """
        if self._console_proc is not None and self._console_proc.poll() is None:
            self.output.emit("program", "已有程序在控制台运行，请先停止。\n")
            return False
        exe = Path(exe or self.last_exe or "")
        if not exe.is_file():
            self.output.emit("program", "可执行文件不存在，请先编译。\n")
            return False
        if not self._build_ready("program"):
            return False
        workdir = Path(workdir or exe.parent)
        log = self.build_dir / ("cppstudio_console_%s.log" % uuid.uuid4().hex[:8])
        self._temp_files.append(log)
        self._console_log = log
        self._console_log_pos = 0
        # 路径通过环境变量传给 cmd，避免路径含 % 时被 cmd 当变量展开、或含 & 等
        # 元字符破坏命令；双引号仍负责含空格/括号的路径。
        env = dict(os.environ)
        env["CPPSTUDIO_EXE"] = str(exe)
        env["CPPSTUDIO_LOG"] = str(log)
        inner = ('"%CPPSTUDIO_EXE%" > "%CPPSTUDIO_LOG%" 2>&1 & '
                 'type "%CPPSTUDIO_LOG%" & echo. & '
                 'echo [Program finished. Press any key to close...] & pause')
        cmdline = 'cmd.exe /D /C "%s"' % inner
        try:
            self._console_proc = subprocess.Popen(
                cmdline, cwd=str(workdir), env=env,
                creationflags=CREATE_NEW_CONSOLE, close_fds=True)
            self._console_timer.start()
            self.output.emit("program", "运行: %s（独立控制台窗口，输出同步显示）\n" % exe.name)
            return True
        except OSError as e:
            self._console_proc = None
            self._console_log = None
            self._remove_temp_files()
            self.output.emit("program", "无法启动命令行窗口: %s\n" % e)
            return False

    def _flush_console_log(self, final: bool = False):
        """把临时日志新增字节解码后写入「程序输出」面板；按行提交避免拆坏多字节字符。"""
        log = self._console_log
        if log is None or not log.is_file():
            return
        try:
            # 只读新增部分，避免长输出时每 250ms 重读整个日志（O(n^2)）
            with log.open("rb") as f:
                f.seek(self._console_log_pos)
                new = f.read()
        except OSError:
            return
        if not new:
            return
        cut = new.rfind(b"\n")
        if not final and cut < 0:
            # 半行/半个多字节字符先留着，下一轮或最终刷新再提交（偏移不变）
            return
        chunk = new if final else new[:cut + 1]
        self._console_log_pos += len(chunk)
        text = decode_output(chunk, self.output_policy)
        if text:
            self.output.emit("program", text)

    def _poll_console(self):
        """轮询临时控制台：镜像输出；cmd 结束（用户按键）后回收句柄并清理。"""
        self._flush_console_log()
        p = self._console_proc
        if p is None:
            self._console_timer.stop(); return
        if p.poll() is None:
            return
        code = p.returncode
        self._flush_console_log(final=True)
        self._console_proc = None
        self._console_timer.stop()
        self._remove_temp_files()
        self._console_log = None
        self.output.emit("program", "\n[程序已结束，控制台窗口已关闭]\n")
        self.finished.emit("console", code)

    def _remove_temp_files(self):
        for f in self._temp_files:
            try:
                if f.is_file(): f.unlink()
            except OSError:
                pass
        self._temp_files.clear()

    def cleanup_console(self) -> bool:
        """主动关闭窗口（停止按钮 / 软件退出）：终止进程树、镜像剩余输出并清理临时文件。"""
        p = self._console_proc
        if p is None:
            self._remove_temp_files(); self._console_log = None; return False
        self._flush_console_log(final=True)
        if p.poll() is None:
            try:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                               capture_output=True, timeout=5)
            except (OSError, subprocess.SubprocessError):
                p.terminate()
        try:
            p.wait(timeout=3)
        except (OSError, subprocess.SubprocessError):
            pass
        self._console_proc = None
        self._console_timer.stop()
        self._remove_temp_files()
        self._console_log = None
        return True

    def stop(self):
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self.output.emit(self._kind, "\n[已停止]\n")
        if self.cleanup_console():
            self.output.emit("program", "[命令行窗口已关闭并清理]\n")


def compile_sync(toolchain: Path, build_dir: Path, source: Path,
                 info: EncodingInfo, timeout_ms: int = 60000,
                 std: str = DEFAULT_CXX_STANDARD) -> dict:
    """自检用同步编译：不写 GUI，返回退出码、诊断与解码后的输出。"""
    app = QCoreApplication.instance() or QCoreApplication([])
    build_dir.mkdir(parents=True, exist_ok=True)
    exe = build_dir / (source.stem + ".exe")
    compiler = str(toolchain / ("gcc.exe" if source.suffix.lower() == ".c" else "g++.exe"))
    args = build_args(compiler, source, exe, info, std=std)
    p = QProcess()
    p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    p.setWorkingDirectory(str(source.parent))
    chunks: list[str] = []
    done = {"code": None}

    def on_ready():
        chunks.append(decode_output(bytes(p.readAllStandardOutput())))

    guard = QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(app.quit)
    guard.start(timeout_ms)

    def finish(code, _status):
        tail = bytes(p.readAllStandardOutput())
        if tail:
            chunks.append(decode_output(tail))
        done["code"] = code
        guard.stop()
        app.quit()

    p.readyReadStandardOutput.connect(on_ready)
    p.finished.connect(finish)
    p.start(compiler, args)
    if not p.waitForStarted(10000):
        return {"code": -1, "output": "无法启动编译器", "diagnostics": [], "exe": None, "args": args}
    app.exec()
    if p.state() != QProcess.ProcessState.NotRunning:
        p.kill()
    text = "".join(chunks)
    return {"code": done["code"] if done["code"] is not None else -1,
            "output": text, "diagnostics": parse_diagnostics(text),
            "exe": exe, "args": args}


def run_sync(exe: Path, workdir: Path | None = None, timeout_ms: int = 30000) -> dict:
    """自检用同步运行：捕获 stdout/stderr 并按 UTF8ThenACP 解码。"""
    app = QCoreApplication.instance() or QCoreApplication([])
    p = QProcess()
    p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
    p.setWorkingDirectory(str(workdir or exe.parent))
    chunks: list[str] = []
    done = {"code": None}

    def on_ready():
        chunks.append(decode_output(bytes(p.readAllStandardOutput())))

    guard = QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(app.quit)
    guard.start(timeout_ms)

    def finish(code, _status):
        tail = bytes(p.readAllStandardOutput())
        if tail:
            chunks.append(decode_output(tail))
        done["code"] = code
        guard.stop()
        app.quit()

    p.readyReadStandardOutput.connect(on_ready)
    p.finished.connect(finish)
    p.start(str(exe), [])
    if not p.waitForStarted(10000):
        return {"code": -1, "output": "无法启动程序"}
    app.exec()
    if p.state() != QProcess.ProcessState.NotRunning:
        p.kill()
    return {"code": done["code"] if done["code"] is not None else -1,
            "output": "".join(chunks)}
