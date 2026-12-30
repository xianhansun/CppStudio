#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""CppStudio 构建脚本：启动器 -> PyInstaller 打包 -> 可选的分享包 ZIP。

步骤：
  1. 用工程自带 TDM-GCC 编译根目录 CppStudio.exe（GUI 子系统免依赖启动器）
  2. 用 PyInstaller 按 CppStudio.spec 生成 dist/CppStudio/（onedir）
  3. --zip 时生成脱敏的 CppStudio_分享版.zip（不含 src/ tests/ 缓存/本机配置）
  4. 写出 build/build_info.json 记录两个 EXE 的 sha256 与大小

运行: .venv\\Scripts\\python.exe scripts\\build.py [--zip] [--skip-launcher] [--skip-app]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
import file_colors  # noqa: E402  图标文件名唯一来源（v1 冻结）

TOOLCHAIN = ROOT / "toolchain" / "MinGW64" / "bin"
LAUNCHER = ROOT / "CppStudio.exe"
DIST_DIR = ROOT / "dist"
DIST_APP = DIST_DIR / "CppStudio"
APP_EXE = DIST_APP / "CppStudio.exe"
BUILD_DIR = ROOT / "build"
SHARE_ZIP = ROOT / "releases" / "CppStudio_分享版.zip"
SHARE_TOP = "CppStudio"
# 资源管理器文件图标（header.ico / source.ico）随分享包放在安装根目录
EXPLORER_ICONS = tuple(dict.fromkeys(file_colors.EXPLORER_ICON_FILES.values()))
SHARE_FILES = ("CppStudio.exe", "启动.bat", "一键关联C文件.bat", "设置默认应用.bat", "卸载.bat",
               "README.md", "app.ico") + EXPLORER_ICONS
SHARE_DIRS = ("dist/CppStudio", "toolchain/MinGW64", "themes", "plugins", "output")

# 分享包内 settings.json：脱敏（不含本机用户名/路径），默认临时控制台 + 5.11 白底配色
SHARE_SETTINGS = {
    "ui_theme": "暗色",
    "editor_scheme": "Dev-C++ 5.11 默认",
    "font_family": "Consolas",
    "font_size": 11,
    "font_bold": False,
    "font_italic": False,
    "toolchain": "",
    "last_dir": "",
    "run_mode": "console",
    "cxx_standard": "c++11",
    "cxx_preset": "蓝桥杯专用",
    "output_dock_visible": False,
    "window_geometry": None,
    "new_file_template": "空白",
    "scrollbar_mode": "always",
    "auto_utf8_on_save": False,
    "plugins": {},
    "plugin_settings": {},
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], cwd: Path = ROOT, extra_env: dict | None = None) -> None:
    print("+", " ".join(cmd))
    env = None
    if extra_env:
        import os
        env = dict(os.environ)
        env.update(extra_env)
    subprocess.run(cmd, cwd=str(cwd), check=True, env=env)


def pe_subsystem(path: Path) -> int:
    """读 PE 可选头 Subsystem：2=GUI，3=CONSOLE；用于校验启动器不弹控制台。"""
    try:
        data = path.read_bytes()[:4096]
        off = int.from_bytes(data[0x3C:0x40], "little")
        return int.from_bytes(data[off + 24 + 68:off + 24 + 70], "little")
    except (OSError, IndexError, ValueError):
        return -1


def build_launcher() -> None:
    windres = TOOLCHAIN / "windres.exe"
    gxx = TOOLCHAIN / "g++.exe"
    for tool in (windres, gxx):
        if not tool.is_file():
            raise SystemExit("缺少工具链文件: %s" % tool)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    res = BUILD_DIR / "launcher_res.o"
    run([str(windres), "launcher.rc", "-o", str(res)])
    run([str(gxx), "-O2", "-s", "-mwindows", "-municode", "-std=c++11",
         "launcher.cpp", str(res), "-o", LAUNCHER.name])
    if not LAUNCHER.is_file():
        raise SystemExit("启动器编译失败: %s 不存在" % LAUNCHER)
    sub = pe_subsystem(LAUNCHER)
    if sub != 2:
        raise SystemExit("启动器 PE 子系统应为 GUI(2)，实际 %s" % sub)
    print("启动器: %s  %d 字节  GUI子系统  sha256=%s" %
          (LAUNCHER.name, LAUNCHER.stat().st_size, sha256_file(LAUNCHER)[:16]))


def build_app() -> None:
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    python = str(py if py.is_file() else Path(sys.executable))
    cargo = shutil.which("cargo") or str(Path("E:/Rust/cargo/bin/cargo.exe"))
    run([cargo, "build", "--locked", "--release", "--manifest-path", "native/Cargo.toml"],
        extra_env={"PYO3_PYTHON": python})
    shutil.copy2(ROOT / "native/target/release/cppstudio_native.dll", SRC / "cppstudio_native.pyd")
    shutil.copy2(ROOT / "native/target/release/cppstudio-runner.exe", SRC / "cppstudio-runner.exe")
    if DIST_APP.exists():
        print("清理旧打包目录:", DIST_APP)
        try:
            shutil.rmtree(DIST_APP)
        except OSError as ex:
            raise SystemExit("无法清理旧打包目录（可能仍有 CppStudio 进程占用）：%s\n%s\n"
                             "请先关闭正在运行的 CppStudio / 资源管理器窗口后重试。" %
                             (DIST_APP, ex))
    # 旧 CLI 结果/探针不属于打包产物
    for junk in (BUILD_DIR / "cli_result.json",):
        if junk.exists():
            junk.unlink()
    run([python, "-m", "PyInstaller", "--noconfirm",
         "--distpath", str(DIST_DIR), "--workpath", str(BUILD_DIR),
         str(ROOT / "CppStudio.spec")])
    if not APP_EXE.is_file():
        raise SystemExit("打包失败: %s 不存在" % APP_EXE)
    print("打包版: %s  sha256=%s" %
          (APP_EXE, sha256_file(APP_EXE)[:16]))


def _skip_share_entry(rel: str) -> bool:
    parts = Path(rel).parts
    if not parts:
        return True
    return any(p in ("__pycache__", ".DS_Store") for p in parts) or rel.endswith(".pyc")


def make_share_zip() -> None:
    if not LAUNCHER.is_file() or not APP_EXE.is_file():
        raise SystemExit("缺少启动器或打包版，无法生成分享包")
    SHARE_ZIP.parent.mkdir(exist_ok=True)
    tmp_zip = SHARE_ZIP.with_name(SHARE_ZIP.name + ".tmp")
    if tmp_zip.exists():
        tmp_zip.unlink()
    t0 = time.monotonic()
    count = 0
    with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in SHARE_FILES:
            src = ROOT / name
            if not src.is_file():
                raise SystemExit("分享包缺少文件: %s" % src)
            z.write(src, "%s/%s" % (SHARE_TOP, name))
            count += 1
        z.writestr("%s/settings.json" % SHARE_TOP,
                   json.dumps(SHARE_SETTINGS, ensure_ascii=False, indent=2) + "\n")
        count += 1
        for d in SHARE_DIRS:
            base = ROOT / d
            if not base.exists():
                raise SystemExit("分享包缺少目录: %s" % base)
            for p in [base] + sorted(base.rglob("*")):
                rel = p.relative_to(ROOT).as_posix()
                if _skip_share_entry(rel):
                    continue
                # output/ 只写空目录占位，不带入本机编译产物（.exe/.o 等）
                if d == "output" and p != base:
                    continue
                arc = "%s/%s" % (SHARE_TOP, rel)
                if p.is_dir():
                    z.writestr(arc.rstrip("/") + "/", b"")
                else:
                    z.write(p, arc)
                count += 1
    tmp_zip.replace(SHARE_ZIP)
    print("分享包: %s  %d 个条目  %.1f MB  用时 %.0fs" %
          (SHARE_ZIP.name, count, SHARE_ZIP.stat().st_size / 1048576,
           time.monotonic() - t0))


def verify_zip() -> None:
    settings_name = "%s/settings.json" % SHARE_TOP
    with zipfile.ZipFile(SHARE_ZIP) as z:
        bad = z.testzip()
        if bad:
            raise SystemExit("分享包 CRC 校验失败: %s" % bad)
        names = set(z.namelist())
        try:
            share_settings = json.loads(z.read(settings_name).decode("utf-8"))
        except (KeyError, ValueError, UnicodeError) as ex:
            raise SystemExit("分享包 settings.json 无法解析: %s" % ex)
    if not isinstance(share_settings, dict):
        raise SystemExit("分享包 settings.json 顶层必须是对象")
    # 分享包配置必须与脱敏默认值一致（不含本机路径/插件开关/未脱敏字段）
    diff = {k: (share_settings.get(k), v) for k, v in SHARE_SETTINGS.items()
            if share_settings.get(k) != v or k not in share_settings}
    if diff:
        raise SystemExit("分享包 settings.json 与脱敏默认值不一致: %s" % diff)
    must = {"%s/CppStudio.exe" % SHARE_TOP, settings_name,
            "%s/dist/CppStudio/CppStudio.exe" % SHARE_TOP,
            "%s/一键关联C文件.bat" % SHARE_TOP,
            "%s/设置默认应用.bat" % SHARE_TOP,
            "%s/dist/CppStudio/_internal/cppstudio_native.pyd" % SHARE_TOP,
            "%s/dist/CppStudio/_internal/cppstudio-runner.exe" % SHARE_TOP,
            "%s/卸载.bat" % SHARE_TOP,
            *("%s/%s" % (SHARE_TOP, n) for n in EXPLORER_ICONS),
            "%s/plugins/sample_header/plugin.json" % SHARE_TOP,
            "%s/plugins/sample_header/plugin.py" % SHARE_TOP}
    missing = must - names
    if missing:
        raise SystemExit("分享包缺少关键条目: %s" % sorted(missing))
    top_forbidden = ("src", "tests", ".venv", ".tmp", "build", "selftest_data")
    leaked = []
    for n in names:
        rest = n[len(SHARE_TOP) + 1:] if n.startswith(SHARE_TOP + "/") else n
        head = rest.split("/", 1)[0]
        if head in top_forbidden or "associations_backup" in rest or "__pycache__" in rest:
            leaked.append(n)
    if leaked:
        raise SystemExit("分享包混入开发文件: %s" % leaked[:5])
    print("分享包校验通过：CRC 全部正常、关键条目齐全、无 src/tests/.venv 泄漏")


def write_build_info() -> None:
    info = {
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "launcher": {"path": str(LAUNCHER), "bytes": LAUNCHER.stat().st_size,
                     "sha256": sha256_file(LAUNCHER), "subsystem": pe_subsystem(LAUNCHER)},
        "app": {"path": str(APP_EXE), "bytes": APP_EXE.stat().st_size,
                "sha256": sha256_file(APP_EXE)},
        "share_zip": ({"path": str(SHARE_ZIP), "bytes": SHARE_ZIP.stat().st_size,
                       "sha256": sha256_file(SHARE_ZIP)}
                      if SHARE_ZIP.is_file() else None),
    }
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    (BUILD_DIR / "build_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="构建 CppStudio 启动器与打包版")
    ap.add_argument("--zip", action="store_true", help="同时重建 CppStudio_分享版.zip")
    ap.add_argument("--skip-launcher", action="store_true", help="跳过启动器编译")
    ap.add_argument("--skip-app", action="store_true", help="跳过 PyInstaller 打包")
    args = ap.parse_args(argv)
    if not args.skip_launcher:
        build_launcher()
    if not args.skip_app:
        build_app()
    if args.zip:
        make_share_zip()
        verify_zip()
    write_build_info()
    return 0


if __name__ == "__main__":
    sys.exit(main())
