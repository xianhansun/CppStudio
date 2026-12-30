"""Run editor tests on a disposable copy, never on the developer's settings/output."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
import winreg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import associations as assoc


def run():
    if not __debug__ or os.getenv("CPPSTUDIO_TEST_HIVE") is not None:
        raise RuntimeError("Use a normal Python interpreter outside another registry test.")
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    (ROOT / "build").mkdir(exist_ok=True)
    report = reports / "selftest.txt"
    token = uuid.uuid4().hex
    branch = "Software\\CppStudio-Test-" + token
    with tempfile.TemporaryDirectory(prefix="check-", dir=ROOT/"build") as tmp:
        work = Path(tmp)
        for name in ("src", "tests", "themes", "plugins", "dist"):
            shutil.copytree(ROOT/name, work/name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ("CppStudio.exe", "app.ico", "source.ico", "header.ico"):
            shutil.copy2(ROOT/name, work/name)
        (work/"settings.json").write_text("{}", encoding="utf8")
        (work/"build").mkdir()
        env = dict(os.environ, CPPSTUDIO_TEST_HIVE=token, PYTHONUTF8="1",
                   QT_QPA_PLATFORM="offscreen", CPPSTUDIO_LOG_DIR=str(work/".tmp"/"logs"),
                   TEMP=tmp, TMP=tmp, TMPDIR=tmp)
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, branch, 0, winreg.KEY_ALL_ACCESS) as root:
                winreg.SetValueEx(root, "TestDirectory", 0, winreg.REG_SZ, str(work))
                with report.open("w", encoding="utf8") as log:
                    cmd = [sys.executable, "-u", "-c",
                           "import sys,pathlib; sys.path.insert(0,'tests'); import selftest as t; "
                           "t.TOOLCHAIN=pathlib.Path(sys.argv[1]);sys.exit(t.main())",
                           str(ROOT/"toolchain/MinGW64/bin")]
                    print("正在自检，请稍候。报告",report,flush=True)
                    result = subprocess.run(cmd, cwd=work, env=env, stdout=log,
                                            stderr=subprocess.STDOUT, timeout=360)
        finally:
            if branch == "Software\\CppStudio-Test-" + token and assoc._exists(branch):
                if not assoc._delete_tree(branch):
                    raise RuntimeError("无法清理测试注册表分支 " + branch)
    print("\n".join(report.read_text("utf8").splitlines()[-6:]))
    return result.returncode


if __name__=="__main__":
    sys.exit(run())
