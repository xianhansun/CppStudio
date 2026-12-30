"""Integration checks for the Windows runner. No registry or user settings changes."""
import os
import sys
import time
import tempfile
import subprocess
from pathlib import Path
from unittest.mock import patch
import ctypes

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if len(sys.argv) > 1:
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    import cppstudio_native
    sys.path.pop(0)

import selftest as t
import compiler_service as cs
assert cs.native is not None
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.OpenProcess.restype = ctypes.c_void_p
kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p,ctypes.c_uint]
kernel.CloseHandle.argtypes = [ctypes.c_void_p]


def alive(pid):
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        assert ctypes.get_last_error() == 87, ctypes.get_last_error()
        return False
    try:
        return kernel.WaitForSingleObject(handle, 0) == 258
    finally:
        kernel.CloseHandle(handle)


def wait_for(condition):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        t.QTest.qWait(15)
        if condition():
            return
    raise TimeoutError(condition)


def check():
    with tempfile.TemporaryDirectory(prefix="CppStudio ") as tmp:
        path = Path(tmp)
        win = t.MainWindow(settings=t.mw.fresh_settings(), persist_window=False)
        svc = win.service
        svc.build_dir = path
        svc.toolchain = t.TOOLCHAIN
        chunks = []
        svc.output.connect(lambda kind, text: chunks.append(text))
        codes = []
        svc.finished.connect(lambda kind, code: codes.append(code))
        mark = path / "child.txt"
        # The child writes its own PID. The timeout bounds failures independently of the IDE.
        child = "import os,time;open('child.txt','w').write(str(os.getpid()));time.sleep(20)"
        parent = "import sys,subprocess,time;subprocess.Popen([sys.executable,'-c',sys.argv[1]]);time.sleep(20)"
        def tree():
            mark.unlink(missing_ok=True)
            assert svc._start(sys.executable, ["-c", parent, child], path, "program")
            wait_for(lambda: mark.exists() and mark.stat().st_size)
            pid = int(mark.read_text())
            assert alive(pid)
            return pid
        try:
            for name in ["a.c","文件.cpp","test.cc"]:
                for std in ("c++11","gnu++14",""):
                    for only in (True,False):
                        args = ("gcc",path/name,path/"t.exe",t.es.detect(b""),only,std)
                        actual = cs.build_args(*args)
                        with patch.object(cs,"native",None):
                            assert actual == cs.build_args(*args)
            print("PASS 18 compiler argument variants")
            assert svc._start(sys.executable,["-c","import sys;print(input());sys.stderr.write('ERR');sys.exit(17)"], path,"program")
            assert svc.write_stdin("PANEL_OK")
            wait_for(lambda: not svc.busy)
            assert codes[-1] == 17 and all(x in "".join(chunks) for x in ("PANEL_OK","ERR")), chunks
            print("PASS stdin, stdout, stderr, exit code")
            first = tree()
            with subprocess.Popen([sys.executable,"-c","import time;time.sleep(15)"]) as other:
                try:
                    svc.stop()
                    wait_for(lambda: not alive(first))
                    assert other.poll() is None and not svc.busy
                finally:
                    other.terminate()
            print("PASS descendant cleanup, unrelated process preserved")
            for _ in range(10):
                assert svc._start(sys.executable,["-c","import time;time.sleep(5)"],path,"program")
                svc.stop()
                assert not svc.busy
            print("PASS 10 immediate cancellations")
            special = path / "out %1 & !"
            special.mkdir()
            console = t.CompilerService(t.TOOLCHAIN, special)
            console.output.connect(lambda kind, text: chunks.append(text))
            src = path / "console.c"
            src.write_text(r"""
#include <stdio.h>
#include <windows.h>
#include <process.h>
int main(int argc, char **argv) {
    if (argc == 2) {
        FILE *f = fopen("child.txt", "w");
        if (!f) return 9;
        fprintf(f, "%lu", (unsigned long)GetCurrentProcessId());
        fclose(f);
        Sleep(20000);
        return 0;
    }
    puts("CONSOLE_CHILD_READY");
    fflush(stdout);
    _spawnl(_P_WAIT, argv[0], "console.exe", "child", NULL);
    return 0;
}
""", encoding="ascii")
            result = cs.compile_sync(t.TOOLCHAIN, special, src, t.es.detect(src.read_bytes()))
            assert not result["code"], result
            mark = special / "child.txt"
            try:
                assert console.run_console(result["exe"])
                wait_for(lambda: mark.exists() and mark.stat().st_size and
                         "CONSOLE_CHILD_READY" in "".join(chunks))
                pid = int(mark.read_text())
                assert alive(pid)
            finally:
                console.cleanup_console()
            wait_for(lambda: not alive(pid))
            assert not list(special.glob("*.log"))
            print("PASS special console path, descendant cleanup, no logs")
            mark.unlink()
            timed = cs.run_sync(result["exe"], timeout_ms=1200)
            assert timed["code"] == -1 and mark.exists(), timed
            pid = int(mark.read_text())
            wait_for(lambda: not alive(pid))
            print("PASS timeout stops descendants")
            mark = path / "child.txt"
            calls = []
            win._after_compile(lambda: calls.append(True))
            win.stop_all()
            t.QTest.qWait(20)
            assert not calls
            print("PASS queued run cancelled")
            pid = tree()
            win.close()
            wait_for(lambda: not alive(pid))
            assert not svc.busy
            print("PASS closing editor stops descendants")
            mark.unlink()
            owner = """import os,sys,time,subprocess,uuid
sys.path.insert(0,sys.argv[1])
import cppstudio_native as native
name = 'Local\\\\CppStudio-' + uuid.uuid4().hex
job = native.ProcessJob(name)
runner = subprocess.Popen([sys.argv[2],name,'panel',sys.executable,'-c',sys.argv[3]])
while not os.path.exists('child.txt') or not os.stat('child.txt').st_size:
    time.sleep(.01)
os._exit(0)
"""
            folder = Path(cs.native.__file__).parent
            subprocess.run([sys.executable,"-c",owner,str(folder),str(folder/"cppstudio-runner.exe"),child],cwd=path,check=True,timeout=8)
            pid = int(mark.read_text())
            wait_for(lambda: not alive(pid))
            print("PASS abrupt editor process exit")
        finally:
            svc.stop()
            win.close()


if __name__ == "__main__":
    check()
