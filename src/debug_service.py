#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""单文件调试定位服务：gdb 7.8.1 MI2，不做工程/多目标调试。

对应 5.11 能力证据：Chinese.lng 10=调试[&D]，10001=调试[&D]，10002=切换断点[&T]；
gdb 随原 MinGW64 附带（`MinGW64/bin/gdb.exe`），实测支持 `--interpreter=mi2`。
能力范围：断点切换、开始/继续、单步跳过/进入、停止、当前执行行定位、局部变量查看。
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, QProcess, Signal

import applog
from encoding_service import decode_output

log = applog.get_logger("debug")

# gdb 7.8.1(Windows) 的路径/命令按 ACP(936) 解释字节，不能用 UTF-8 传中文路径
GDB_IO_CODEC = "gbk"

_FRAME_RE = re.compile(r'frame=\{(?P<frame>[^}]*)\}')
_LINE_RE = re.compile(r'line="(?P<line>\d+)"')
_FILE_RE = re.compile(r'fullname="(?P<file>[^"]*)"')
_VAR_RE = re.compile(r'variables=\[(?P<body>.*)\]\s*$')
_VAR_ITEM = re.compile(r'\{name="(?P<name>[^"]*)"(?:,[^}]*value="(?P<value>[^"]*)")?[^}]*\}')


def _unescape(s: str) -> str:
    """解 gdb MI 的 C 风格转义；中文路径常被写成 \\270\\304 之类的八进制 ACP 字节。"""
    out = bytearray()
    i = 0
    while i < len(s):
        if (s[i] == "\\" and i + 3 < len(s)
                and all(c in "01234567" for c in s[i + 1:i + 4])):
            out.append(int(s[i + 1:i + 4], 8)); i += 4; continue
        if s[i] == "\\" and i + 1 < len(s):
            c = s[i + 1]
            if c == "\\": out.extend(b"\\"); i += 2; continue
            if c == '"': out.extend(b'"'); i += 2; continue
            if c == "n": out.extend(b"\n"); i += 2; continue
        out.extend(s[i].encode("gbk", errors="replace")); i += 1
    return out.decode("gbk", errors="replace")


class DebugService(QObject):
    output = Signal(str)
    line_changed = Signal(str, int)
    variables = Signal(list)
    state = Signal(str)

    def __init__(self, toolchain: Path, parent=None):
        super().__init__(parent)
        self.toolchain = Path(toolchain)
        self.proc: QProcess | None = None
        self.breakpoints: dict[int, str] = {}   # 行号 -> gdb 断点号
        self.source: Path | None = None
        self.exe: Path | None = None
        self.active = False
        self._pending_bp_lines: list[int] = []
        self._buf = b""

    def _send(self, cmd: str):
        if self.proc is None or self.proc.state() == QProcess.ProcessState.NotRunning:
            self.output.emit("调试器未启动。\n")
            return False
        self.proc.write(("%s\n" % cmd).encode(GDB_IO_CODEC, errors="replace"))
        return True

    def start(self, exe: Path, source: Path, breakpoints: list[int]):
        if self.active:
            self.output.emit("调试会话进行中，请先停止。\n")
            return
        exe, source = Path(exe), Path(source)
        if not exe.is_file():
            self.output.emit("可执行文件不存在，请先编译: %s\n" % exe)
            return
        if not source.is_file():
            self.output.emit("源文件不存在，无法调试: %s\n" % source)
            return
        self.exe, self.source = exe, source
        self.breakpoints.clear()        # 上一次 gdb 会话的断点号已失效，不能带到新会话
        self._pending_bp_lines = []
        gdb = str(self.toolchain / "gdb.exe")
        if not Path(gdb).is_file():
            self.output.emit("gdb.exe 不存在: %s\n" % gdb)
            return
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.setWorkingDirectory(str(self.exe.parent))
        p.readyReadStandardOutput.connect(self._on_ready)
        p.finished.connect(self._on_finished)
        self.proc, self._buf, self.active = p, b"", True
        p.start(gdb, ["-q", "--nx", "--interpreter=mi2"])
        if not p.waitForStarted(10000):
            self.output.emit("无法启动 gdb。\n")
            self.active = False
            self.proc = None
            self._buf = b""
            log.warning("无法启动 gdb: %s (%s)", gdb, p.errorString())
            p.setParent(None)
            p.deleteLater()
            return
        self.state.emit("running")
        self._send('-file-exec-and-symbols "%s"' % self.exe.as_posix())
        clean_bps = set()
        for x in breakpoints or []:
            try:
                n = int(x)
            except (TypeError, ValueError):
                continue
            if n > 0:
                clean_bps.add(n)
        self._pending_bp_lines = sorted(clean_bps)
        for line in self._pending_bp_lines:
            self._send('-break-insert "%s:%d"' % (self.source.as_posix(), line))
        self._send("-exec-run")

    def _on_ready(self):
        # 先按字节缓冲再逐行解码，避免多字节序列跨 read 被切断
        proc = self.proc
        if proc is None:
            return
        self._buf += bytes(proc.readAllStandardOutput())
        lines = self._buf.split(b"\n")
        self._buf = lines.pop()
        for ln in lines:
            try:
                self._parse(decode_output(ln).strip())
            except Exception as ex:   # 单行解析异常不能让 gdb 输出处理中断
                log.warning("解析 gdb 输出失败: %r (%s: %s)", ln[:200], type(ex).__name__, ex)

    def _parse(self, ln: str):
        if not ln:
            return
        if ln.startswith("=breakpoint-created"):
            m = re.search(r'number="(\d+)"', ln)
            fm = re.search(r'line="(\d+)"', ln)
            if m and fm:
                line = int(fm.group(1))
                self.breakpoints[line] = m.group(1)
                if line in getattr(self, "_pending_bp_lines", []):
                    self._pending_bp_lines.remove(line)
        if ln.startswith("^error"):
            m = re.search(r'msg="([^"]*)"', ln)
            msg = _unescape(m.group(1) if m else ln)
            self.output.emit("gdb 错误: %s\n" % msg)
            # 老版 gdb 不接受带路径的 location 时，退化为「当前源文件:行号」
            if "break-insert" in msg and getattr(self, "_pending_bp_lines", None):
                line = self._pending_bp_lines.pop(0)
                self.output.emit("改用行号断点: 第 %d 行\n" % line)
                self._send("-break-insert %d" % line)
            return
        if ln.startswith("~\"") or ln.startswith("&\"") or ln.startswith("@\""):
            m = re.search(r'"(.*)"\s*$', ln)
            if m:
                self.output.emit(_unescape(m.group(1)) + "\n")
        if ln.startswith("*stopped") or ln.startswith("=stopped"):
            fm = _FRAME_RE.search(ln)
            if fm:
                body = fm.group("frame")
                lm, ff = _LINE_RE.search(body), _FILE_RE.search(body)
                if lm and ff:
                    self.line_changed.emit(_unescape(ff.group("file")), int(lm.group("line")))
            self.state.emit("stopped")
            self._send("-stack-list-variables --simple-values")
        elif ln.startswith("*running"):
            self.state.emit("running")
        elif ln.startswith("*exited") or "=thread-group-exited" in ln:
            self.state.emit("exited")
            self.active = False
        vm = _VAR_RE.search(ln)
        if vm and "variables=[" in ln:
            rows = [(x.group("name"), _unescape(x.group("value") or ""))
                    for x in _VAR_ITEM.finditer(vm.group("body"))]
            self.variables.emit(rows)

    def _on_finished(self, _code, _status):
        self.active = False
        self.proc = None
        self._buf = b""
        self._pending_bp_lines = []
        self.breakpoints.clear()
        p = self.sender()
        if isinstance(p, QProcess):
            p.setParent(None)          # 脱离父对象后再延迟删除，避免父对象先回收时二次销毁
            p.deleteLater()            # QProcess 以 self 为父对象，结束时释放避免累积
        self.state.emit("idle")
        self.output.emit("[调试会话结束]\n")

    def pump(self, seconds: float):
        """供自测/无事件循环场景手动驱动 Qt 事件（避免嵌套 exec 导致信号丢失）。"""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.01)

    def add_breakpoint(self, line: int):
        if self.active and self.source and line not in self.breakpoints:
            self._send('-break-insert "%s:%d"' % (self.source.as_posix(), line))
            self.breakpoints[line] = "pending"
        elif not self.active:
            self.breakpoints[line] = "pending"

    def remove_breakpoint(self, line: int):
        num = self.breakpoints.pop(line, None)
        if num and num != "pending" and self.active:
            self._send("-break-delete " + num)

    def step_over(self):
        self._send("-exec-next")

    def step_into(self):
        self._send("-exec-step")

    def continue_run(self):
        self._send("-exec-continue")
        self.state.emit("running")

    def stop(self):
        p = self.proc   # 局部引用，_on_finished 可能把 self.proc 置空
        if p is not None:
            try:
                if self.proc is p:
                    self._send("-gdb-exit")
                if p.state() != QProcess.ProcessState.NotRunning:
                    p.waitForFinished(1500)
                    if p.state() != QProcess.ProcessState.NotRunning:
                        p.kill()
                        p.waitForFinished(500)
            except (RuntimeError, OSError) as ex:
                log.warning("停止调试失败: %s", ex)
            if p.state() == QProcess.ProcessState.NotRunning:
                p.setParent(None)
                p.deleteLater()
        self.active = False
        self.proc = None
        self._buf = b""
        self._pending_bp_lines = []
        self.breakpoints.clear()
        self.state.emit("idle")
