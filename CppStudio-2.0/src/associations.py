#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""注册表 C/C++ 源文件打开方式关联（仅 HKCU，可逆）。

对应 5.11 能力证据：English.lng 66001=File Associations / 38061=Check file associations
on startup / 66014=External program associations；Chinese.lng 66001=文件关联。
只关联源文件扩展名，不关联 .dev（工程文件），与「不扩展为工程管理器」一致。
所有写入都记录在安装根目录的 associations_backup.json，可一键解除并还原。

资源管理器文件图标区分：
- 头文件扩展名（.h/.hpp/.hh/.hxx/.h++）指向 ProgID `CppStudio.Header`，
  DefaultIcon 为安装根目录 `header.ico`（红色 C++ 牌图标，应用图标换色）；
- 其它已登记源文件扩展名（.c/.cpp/.cc/.cxx）指向 ProgID `CppStudio.Source`，
  DefaultIcon 为安装根目录 `source.ico`（蓝色 C++ 牌图标，与应用图标同款）。
两者共用同一打开命令；写入后调用 SHChangeNotify 通知资源管理器刷新关联与图标。
Windows 11 对 HKLM 已有 OpenWithProgids 的扩展名（.hh/.hxx/.cxx 等）在
FileExts\\<ext>\\OpenWithList 没有 CppStudio.exe 记录时会忽略 HKCU 默认 ProgID
并回退到「选择应用」，因此关联时会在 OpenWithList 中登记 CppStudio.exe（不覆盖已有其它程序记录），
并在 Classes\\<ext>\\OpenWithProgids 与 FileExts\\<ext>\\OpenWithProgids 登记本软件 ProgID，
使 CppStudio 出现在资源管理器「打开方式」列表中；卸载/解除关联时移除本软件写入的条目。

一键注册直接调用 --associate，先保存原状态，再注册并验证当前用户的打开命令、
右键菜单、RegisteredApplications、Capabilities、应用路径及卸载入口。
不改写 Windows 的 UserChoice。手工导出 .reg 仅供检查，不参与一键安装。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import file_colors
import paths

try:
    import winreg
except ImportError:  # 非 Windows 环境仅提供只读状态
    winreg = None

# 与 file_colors 的扩展名规则保持单一事实来源：头文件红、其它着色源文件蓝
SOURCE_EXTS = (".c", ".cpp", ".cc", ".cxx")
HEADER_EXTS = (".h", ".hpp", ".hh", ".hxx", ".h++")
if (set(SOURCE_EXTS) != set(file_colors.SOURCE_EXTENSIONS) or
        set(HEADER_EXTS) != set(file_colors.HEADER_EXTENSIONS)):
    raise RuntimeError("associations 扩展名表与 file_colors 不一致，请同步更新")
EXTENSIONS = SOURCE_EXTS + HEADER_EXTS

PROGID = "CppStudio.Source"         # 源文件（蓝色 C++ 牌图标），兼容旧版已有关联
HEADER_PROGID = "CppStudio.Header"  # 头文件（红色 C++ 牌图标）
PROGIDS = (PROGID, HEADER_PROGID)
PROGID_BY_EXT = {ext: (HEADER_PROGID if ext in HEADER_EXTS else PROGID)
                 for ext in EXTENSIONS}
APP_NAME = "CppStudio C/C++ 源文件"
HEADER_APP_NAME = "CppStudio C/C++ 头文件"
PROGID_NAMES = {PROGID: APP_NAME, HEADER_PROGID: HEADER_APP_NAME}
ICON_FILES = {PROGID: file_colors.EXPLORER_ICON_FILES[file_colors.BLUE],
              HEADER_PROGID: file_colors.EXPLORER_ICON_FILES[file_colors.RED]}
_OWN_PROGIDS_LOWER = frozenset(p.lower() for p in PROGIDS)

# 系统「设置 → 应用」识别本软件所需的 HKCU 应用注册项（绿色版免管理员）
APPLICATIONS_KEY = r"Software\Classes\Applications\CppStudio.exe"
APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths\CppStudio.exe"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\CppStudio"
REGISTERED = r"Software\RegisteredApplications"
CAPS = r"Software\CppStudio\Capabilities"
APP_REG_KEYS = (APPLICATIONS_KEY, APP_PATHS_KEY, UNINSTALL_KEY, CAPS)


def verb(ext):
    return ROOT + r"\SystemFileAssociations" + "\\" + ext + r"\shell\CppStudio"


def registration_values(exe, ico, exts):
    cmd = '"%s" "%%1"' % exe
    yield APPLICATIONS_KEY, "FriendlyAppName", APP_DISPLAY_NAME
    yield CAPS, "ApplicationName", APP_DISPLAY_NAME
    yield CAPS, "ApplicationDescription", "CppStudio C/C++ 源文件与头文件编辑器"
    yield CAPS, "ApplicationIcon", _icon_value(ico)
    for ext in exts:
        yield CAPS + r"\FileAssociations", ext, progid_for_ext(ext)
        yield verb(ext), "MUIVerb", "使用 CppStudio 打开"
        yield verb(ext), "Icon", _icon_value(ico)
        yield verb(ext) + r"\command", "", cmd
    yield REGISTERED, APP_DISPLAY_NAME, CAPS

APP_DISPLAY_NAME = "CppStudio"
APP_PUBLISHER = "CppStudio"
APP_VERSION = "2.0.0"
APP_ICON_FILE = "app.ico"

ROOT = r"Software\Classes"
# Windows 10/11 用户显式选择的默认应用；存在时优先于 HKCU\Software\Classes
USER_CHOICE_ROOT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
SHCNE_ASSOCCHANGED = 0x08000000
REG_FILE_NAME = "关联C文件.reg"       # 一键导入时按当前安装根动态生成
REG_DEFAULT_EXTS = EXTENSIONS         # 一键导入的注册表配置覆盖全部 C/C++ 类型（源文件 + 头文件）
REG_BOM = b"\xff\xfe"                 # reg.exe 需 UTF-16 LE BOM 才能正确保留中文类型名
REG_HEADER = "Windows Registry Editor Version 5.00"


# An opt-in test can use only a pre-created, unique subkey for this extracted copy.
# Refuse invalid test settings instead of falling through to the user's real keys.
_TEST_ID = os.environ.get("CPPSTUDIO_TEST_HIVE")
_test_root = None


def _hive():
    global _test_root
    if _TEST_ID is None:
        return winreg.HKEY_CURRENT_USER
    if _test_root is None:
        if len(_TEST_ID) != 32 or any(c not in "0123456789abcdef" for c in _TEST_ID):
            raise ValueError("Invalid registry test id")
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\CppStudio-Test-" + _TEST_ID,
                             0, winreg.KEY_ALL_ACCESS)
        if winreg.QueryValueEx(key, "TestDirectory")[0] != str(project_root()):
            key.Close()
            raise ValueError("Registry test directory does not match")
        _test_root = key
    return _test_root


def project_root() -> Path:
    """安装根目录：源码版为 src/ 的上级，打包版为 dist/<name>/ 的上两级。

    统一由 paths.PROJECT_ROOT 计算（用 __file__ 而非 sys.executable 的旧问题
    已在 paths 中处理：源码版不受 .venv\\Scripts\\python.exe 启动方式影响）。
    """
    return paths.PROJECT_ROOT


def backup_file() -> Path:
    return project_root() / "associations_backup.json"


def progid_for_ext(ext: str) -> str:
    """扩展名对应的 ProgID：头文件 -> CppStudio.Header，其余 -> CppStudio.Source。"""
    return HEADER_PROGID if str(ext).lower() in HEADER_EXTS else PROGID


def launcher_exe() -> Path:
    """注册到「打开方式」与 shell\\open\\command 的入口：优先根目录免依赖启动器。

    启动器会把双击打开的文件与 --associate / --export-reg 等参数透传给
    dist\\CppStudio\\CppStudio.exe，并先做单实例路由。路径由 paths.PROJECT_ROOT
    实时推导，因此换电脑或换解压目录后无需修改任何配置。
    """
    root = project_root()
    launcher = root / "CppStudio.exe"
    if launcher.is_file():
        return launcher
    inner = root / "dist" / "CppStudio" / "CppStudio.exe"
    return inner if inner.is_file() else Path(sys.executable)


def icon_paths() -> dict[str, Path]:
    """各 ProgID 的 DefaultIcon 图标文件（安装根目录下的 header.ico / source.ico）。"""
    return {pid: project_root() / name for pid, name in ICON_FILES.items()}


def _icon_value(path: Path) -> str:
    """DefaultIcon 注册表值：带引号路径 + 图标索引 0（路径含空格/中文也可靠）。"""
    return '"%s",0' % Path(path)


def _normalized_icon_path(value: str) -> str:
    """把 DefaultIcon 值还原成可比较的小写路径（兼容带引号/不带引号、,0 后缀）。"""
    v = str(value or "").strip()
    if not v:
        return ""
    if v.startswith('"'):
        end = v.find('"', 1)
        path = v[1:end] if end > 0 else v.strip('"')
    else:
        path = v.rsplit(",", 1)[0] if "," in v else v
    return path.replace("/", "\\").lower()


def _icon_value_matches(actual: str, expected_path: Path) -> bool:
    return _normalized_icon_path(actual) == _normalized_icon_path(str(expected_path))


def _first_path_token(value: str) -> str:
    """从 DefaultIcon / shell\\open\\command 中取第一个路径（引号内或首个空格/逗号前）。"""
    v = str(value or "").strip()
    if v.startswith('"'):
        end = v.find('"', 1)
        return v[1:end] if end > 0 else ""
    return v.split(" ", 1)[0].split(",", 1)[0]


def _reg_escape(value: str) -> str:
    """转义 .reg 字符串值中的反斜杠与双引号。"""
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def export_reg(out_path: Path | None = None, exe: Path | None = None,
               exts=REG_DEFAULT_EXTS) -> dict:
    """生成随当前解压目录自适应的注册表配置文件（UTF-16 LE + BOM，供 reg import 导入）。

    - 默认导出全部 9 个 C/C++ 扩展名（REG_DEFAULT_EXTS），也可传子集（如 .c）仅导出部分；
    - 所有绝对路径均取自当前安装根（exe 默认 launcher_exe()，图标取 icon_paths()），
      因此换电脑、换盘符或换解压目录后重新生成并导入即可；
    - 写入 Classes\\<ext> 默认值、Classes/FileExts 两处 OpenWithProgids，
      两棵 ProgID 的类型名、DefaultIcon 与 shell\\open\\command，
      以及系统「已安装的应用」/「设置应用程序的默认值」所需的三处 HKCU 应用注册项；
    - 不写受系统保护的 UserChoice，也不覆盖 OpenWithList 已有条目（由 associate 安全补齐）。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    root_dir = project_root()
    exe = Path(exe) if exe else launcher_exe()
    if not exe.is_file():
        return {"ok": False, "error": "关联目标不存在: %s" % exe}
    app_icon = root_dir / APP_ICON_FILE
    if not app_icon.is_file():
        return {"ok": False,
                "error": "缺少应用图标 %s（请重新解压完整分享包）" % app_icon}
    ext_list = []
    for raw in exts:
        e = str(raw).strip().lower()
        e = e if e.startswith(".") else "." + e
        if e in EXTENSIONS and e not in ext_list:
            ext_list.append(e)
    if not ext_list:
        return {"ok": False, "error": "没有可导出的扩展名"}
    icons = icon_paths()
    missing = sorted({str(icons[progid_for_ext(e)]) for e in ext_list
                      if not icons[progid_for_ext(e)].is_file()})
    if missing:
        return {"ok": False,
                "error": "缺少文件类型图标: %s（请重新解压完整分享包，"
                         "或在源码目录运行 scripts/make_ico.py）" % "、".join(missing)}
    cmd = '"%s" "%%1"' % exe
    lines = [REG_HEADER, ""]
    written_pids = set()
    for ext in ext_list:
        pid = progid_for_ext(ext)
        lines += [
            "[HKEY_CURRENT_USER\\%s\\%s]" % (ROOT, ext),
            '@="%s"' % _reg_escape(pid), "",
            "[HKEY_CURRENT_USER\\%s\\%s\\OpenWithProgids]" % (ROOT, ext),
            '"%s"=""' % _reg_escape(pid), "",
            "[HKEY_CURRENT_USER\\%s\\%s\\OpenWithProgids]" % (USER_CHOICE_ROOT, ext),
            '"%s"=""' % _reg_escape(pid), "",
        ]
        if pid not in written_pids:
            lines += [
                "[HKEY_CURRENT_USER\\%s\\%s]" % (ROOT, pid),
                '@="%s"' % _reg_escape(PROGID_NAMES[pid]), "",
                "[HKEY_CURRENT_USER\\%s\\%s\\DefaultIcon]" % (ROOT, pid),
                '@="%s"' % _reg_escape(_icon_value(icons[pid])), "",
                "[HKEY_CURRENT_USER\\%s\\%s\\shell\\open\\command]" % (ROOT, pid),
                '@="%s"' % _reg_escape(cmd), "",
            ]
            written_pids.add(pid)
    lines += _app_reg_lines(root_dir, exe, app_icon, ext_list)
    path = Path(out_path) if out_path else root_dir / REG_FILE_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(REG_BOM + ("\r\n".join(lines) + "\r\n").encode("utf-16-le"))
    except OSError as ex:
        return {"ok": False, "error": "无法写入注册表配置: %s" % ex, "file": str(path)}
    return {"ok": True, "file": str(path), "exe": str(exe), "extensions": ext_list,
            "progids": {e: progid_for_ext(e) for e in ext_list},
            "app_registered": True,
            "bytes": path.stat().st_size}


def _app_reg_lines(root_dir: Path, exe: Path, ico: Path, exts) -> list[str]:
    """系统「应用」设置中识别本软件所需的三处 HKCU 项（.reg 文本）。"""
    cmd = '"%s" "%%1"' % exe
    uninstall = '"%s" --uninstall' % exe
    lines = [
        "[HKEY_CURRENT_USER\\%s]" % APPLICATIONS_KEY,
        '@="%s"' % _reg_escape(APP_DISPLAY_NAME), "",
        "[HKEY_CURRENT_USER\\%s\\DefaultIcon]" % APPLICATIONS_KEY,
        '@="%s"' % _reg_escape(_icon_value(ico)), "",
        "[HKEY_CURRENT_USER\\%s\\shell\\open\\command]" % APPLICATIONS_KEY,
        '@="%s"' % _reg_escape(cmd), "",
        "[HKEY_CURRENT_USER\\%s\\SupportedTypes]" % APPLICATIONS_KEY,
    ]
    for ext in exts:
        lines.append('"%s"=""' % _reg_escape(ext))
    lines += [
        "",
        "[HKEY_CURRENT_USER\\%s]" % APP_PATHS_KEY,
        '@="%s"' % _reg_escape(str(exe)),
        '"Path"="%s"' % _reg_escape(str(root_dir) + "\\"), "",
        "[HKEY_CURRENT_USER\\%s]" % UNINSTALL_KEY,
        '"DisplayName"="%s"' % _reg_escape(APP_DISPLAY_NAME),
        '"DisplayVersion"="%s"' % _reg_escape(APP_VERSION),
        '"Publisher"="%s"' % _reg_escape(APP_PUBLISHER),
        '"DisplayIcon"="%s"' % _reg_escape(str(ico)),
        '"InstallLocation"="%s"' % _reg_escape(str(root_dir) + "\\"),
        '"UninstallString"="%s"' % _reg_escape(uninstall),
        '"NoModify"=dword:00000001',
        '"NoRepair"=dword:00000001', "",
    ]
    for key, name, value in registration_values(exe, ico, exts):
        label = '"%s"' % name if name else "@"
        lines += ["[HKEY_CURRENT_USER\\%s]" % key, '%s="%s"' % (label, _reg_escape(value)), ""]
    return lines


def app_registration_status() -> dict:
    """只读检查系统「已安装的应用」/「设置应用程序的默认值」三处注册是否指向当前目录。"""
    if winreg is None:
        return {"ok": False, "verified": False, "checks": {}}
    root_dir = project_root()
    exe = launcher_exe()
    ico = root_dir / APP_ICON_FILE

    def get(path: str, name: str = "") -> str:
        try:
            with winreg.OpenKey(_hive(), path) as k:
                return _named(k, name) if name else _default(k)
        except OSError:
            return ""

    checks = {
        "applications": get(APPLICATIONS_KEY + r"\shell\open\command") ==
                        '"%s" "%%1"' % exe,
        "app_paths": get(APP_PATHS_KEY).lower() == str(exe).lower(),
        "uninstall": (get(UNINSTALL_KEY, "DisplayName") == APP_DISPLAY_NAME and
                      get(UNINSTALL_KEY, "UninstallString") ==
                      '"%s" --uninstall' % exe and
                      get(UNINSTALL_KEY, "DisplayIcon").lower() == str(ico).lower()),
    }
    for ext in EXTENSIONS:
        checks["SupportedTypes:" + ext] = _value(APPLICATIONS_KEY + r"\SupportedTypes", ext) == ""
    for key, name, value in registration_values(exe, ico, EXTENSIONS):
        checks[key + ":" + name] = get(key, name) == value
    return {"ok": all(checks.values()), "verified": all(checks.values()),
            "checks": checks, "keys": list(APP_REG_KEYS),
            "exe": str(exe), "icon": str(ico)}


def register_app(exe: Path | None = None) -> dict:
    """在 HKCU 注册本软件，使其出现在系统设置的「已安装的应用」与应用默认值列表中。

    路径全部取自当前安装根，换电脑 / 换解压目录后重新执行即自适应；不写 HKLM。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    root_dir = project_root()
    exe = Path(exe) if exe else launcher_exe()
    ico = root_dir / APP_ICON_FILE
    if not exe.is_file() or not ico.is_file():
        return {"ok": False, "error": "缺少启动器或应用图标: %s / %s" % (exe, ico)}
    cmd = '"%s" "%%1"' % exe
    uninstall = '"%s" --uninstall' % exe

    def set_val(path: str, name: str, value, regtype=winreg.REG_SZ):
        with winreg.CreateKeyEx(_hive(), path, 0,
                                winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, name, 0, regtype, value)

    try:
        set_val(APPLICATIONS_KEY, "", APP_DISPLAY_NAME)
        set_val(APPLICATIONS_KEY + r"\DefaultIcon", "", _icon_value(ico))
        set_val(APPLICATIONS_KEY + r"\shell\open\command", "", cmd)
        for ext in EXTENSIONS:
            set_val(APPLICATIONS_KEY + r"\SupportedTypes", ext, "")
        set_val(APP_PATHS_KEY, "", str(exe))
        set_val(APP_PATHS_KEY, "Path", str(root_dir) + "\\")
        set_val(UNINSTALL_KEY, "DisplayName", APP_DISPLAY_NAME)
        set_val(UNINSTALL_KEY, "DisplayVersion", APP_VERSION)
        set_val(UNINSTALL_KEY, "Publisher", APP_PUBLISHER)
        set_val(UNINSTALL_KEY, "DisplayIcon", str(ico))
        set_val(UNINSTALL_KEY, "InstallLocation", str(root_dir) + "\\")
        set_val(UNINSTALL_KEY, "UninstallString", uninstall)
        set_val(UNINSTALL_KEY, "NoModify", 1, winreg.REG_DWORD)
        set_val(UNINSTALL_KEY, "NoRepair", 1, winreg.REG_DWORD)
        for key, name, value in registration_values(exe, ico, EXTENSIONS):
            set_val(key, name, value)
    except OSError as ex:
        return {"ok": False, "error": "写入应用注册失败: %s" % ex}
    return {"ok": True, "keys": list(APP_REG_KEYS),
            "exe": str(exe), "icon": str(ico),
            "verified": app_registration_status()["verified"]}


def unregister_app() -> dict:
    """移除系统设置中本软件的三处 HKCU 应用注册（仅删自建键，可逆）。"""
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    removed = {key: _delete_tree(key) for key in (*APP_REG_KEYS, *map(verb, EXTENSIONS))}
    try:
        with winreg.OpenKey(_hive(), REGISTERED, 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            if _named(k, APP_DISPLAY_NAME) == CAPS:
                winreg.DeleteValue(k, APP_DISPLAY_NAME)
    except OSError:
        pass
    remaining = [key for key in removed if _exists(key)]
    if _value(REGISTERED, APP_DISPLAY_NAME) in (CAPS, "<unreadable>"):
        remaining.append(REGISTERED)
    _notify_shell_assoc_changed()
    return {"ok": not remaining, "removed": removed, "remaining": remaining,
            "exists": bool(remaining)}


def _exists(path):
    try:
        with winreg.OpenKey(_hive(), path):
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _value(path, name=""):
    try:
        with winreg.OpenKey(_hive(), path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None
    except OSError:
        return "<unreadable>"


def stale_paths() -> dict[str, list[str]]:
    """检测本软件 ProgID 是否仍指向旧解压目录 / 已不存在的 exe 或 ico。"""
    if winreg is None:
        return {}
    expected = {PROGID: launcher_exe(), HEADER_PROGID: launcher_exe()}
    issues: dict[str, list[str]] = {}
    for pid in PROGIDS:
        bad = []
        items = ((r"shell\open\command", expected[pid]),
                 (r"DefaultIcon", icon_paths()[pid]))
        for sub, want in items:
            try:
                with winreg.OpenKey(_hive(),
                                    ROOT + "\\" + pid + "\\" + sub) as k:
                    val = _default(k)
            except OSError:
                continue
            if not val:
                continue
            actual = _first_path_token(val).replace("/", "\\").lower()
            if actual != str(want).lower() or not Path(actual).is_file():
                bad.append(sub)
        if bad:
            issues[pid] = bad
    # 系统「已安装的应用」与应用默认值列表中的三处应用注册路径
    root_dir = project_root()
    exe = launcher_exe()
    ico = root_dir / APP_ICON_FILE
    app_items = (
        (APPLICATIONS_KEY + r"\shell\open\command", "", '"%s" "%%1"' % exe,
         "Applications\\CppStudio.exe"),
        (APPLICATIONS_KEY + r"\DefaultIcon", "", _icon_value(ico),
         "Applications\\CppStudio.exe"),
        (APP_PATHS_KEY, "", str(exe), "App Paths\\CppStudio.exe"),
        (UNINSTALL_KEY, "UninstallString", '"%s" --uninstall' % exe,
         "Uninstall\\CppStudio"),
        (UNINSTALL_KEY, "DisplayIcon", str(ico), "Uninstall\\CppStudio"),
    )
    for path, name, want, label in app_items:
        try:
            with winreg.OpenKey(_hive(), path) as k:
                val = _named(k, name) if name else _default(k)
        except OSError:
            continue
        if val and val.lower() != want.lower():
            issues.setdefault(label, []).append(name or "默认")
    return issues


def repair_if_stale(backup: Path | None = None) -> dict | None:
    """移动解压目录后启动时自动把失效的本软件关联改回当前目录；无失效项时不写注册表。"""
    owner = _value(APP_PATHS_KEY)
    if owner and Path(owner).is_file() and Path(owner) != launcher_exe():
        return None
    if not stale_paths():
        return None
    return associate(launcher_exe(), backup=backup)


def _notify_shell_assoc_changed() -> None:
    """通知 Windows 资源管理器重新读取文件关联与 DefaultIcon（失败不影响关联结果）。"""
    if sys.platform != "win32" or _TEST_ID is not None:
        return
    try:
        import ctypes
        from ctypes import wintypes
        fn = ctypes.windll.shell32.SHChangeNotify
        fn.argtypes = [wintypes.LONG, wintypes.UINT, wintypes.LPCVOID, wintypes.LPCVOID]
        fn.restype = None
        fn(SHCNE_ASSOCCHANGED, 0, None, None)
    except Exception:
        pass


def _load_backup(path: Path) -> dict | None:
    """读取并校验备份文件；缺失/损坏/结构不对一律返回 None。"""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("before"), dict):
        return None
    return data


def _default(key) -> str:
    try:
        return winreg.QueryValue(key, "")
    except (OSError, WindowsError):
        return ""


def _named(key, name: str) -> str:
    try:
        val = winreg.QueryValueEx(key, name)[0]
    except (OSError, WindowsError):
        return ""
    return val if isinstance(val, str) else ""


def _classic_user_choice(ext: str) -> str:
    """读取旧版 UserChoice 键的命名值 ProgId（Windows 10/11 早期）。"""
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(_hive(),
                            USER_CHOICE_ROOT + "\\" + ext + r"\UserChoice") as k:
            return _named(k, "ProgId")
    except OSError:
        return ""


def _latest_user_choice(ext: str) -> str:
    """读取 Windows 11 的 UserChoiceLatest\\ProgId 子键（命名值 ProgId）。"""
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(
                _hive(),
                USER_CHOICE_ROOT + "\\" + ext + r"\UserChoiceLatest\ProgId") as k:
            return _named(k, "ProgId")
    except OSError:
        return ""


def user_choice(ext: str) -> str:
    """只读读取系统当前生效的默认应用 ProgId（兼容 UserChoice 与 UserChoiceLatest）。

    这些键受系统保护；程序只能检测并在系统锁定其它应用时提示用户手动设置。
    """
    return _classic_user_choice(ext) or _latest_user_choice(ext)


def status() -> dict:
    """只读返回每个扩展名当前关联状态（含生效的 ProgID 打开命令与 DefaultIcon）。"""
    out = {}
    if winreg is None:
        return {e: {"progid": "", "command": "", "icon": "", "available": False,
                    "user_choice": ""} for e in EXTENSIONS}
    for ext in EXTENSIONS:
        rec = {"progid": "", "command": "", "icon": "", "available": True,
               "user_choice": user_choice(ext)}
        try:
            with winreg.OpenKey(_hive(), ROOT + "\\" + ext) as k:
                rec["progid"] = _default(k)
        except OSError:
            pass
        pid = rec["progid"]
        if pid:
            try:
                with winreg.OpenKey(
                        _hive(),
                        ROOT + "\\" + pid + r"\shell\open\command") as k:
                    rec["command"] = _default(k)
            except OSError:
                pass
            try:
                with winreg.OpenKey(
                        _hive(),
                        ROOT + "\\" + pid + r"\DefaultIcon") as k:
                    rec["icon"] = _default(k)
            except OSError:
                pass
        out[ext] = rec
    return out


def is_associated() -> bool:
    s = status()
    return bool(s) and all(
        s.get(e, {}).get("progid") == progid_for_ext(e) for e in EXTENSIONS)


def _user_choice_overrides(after: dict, exts=EXTENSIONS) -> list[str]:
    """返回被系统 UserChoice 锁定到其它程序的扩展名列表（本软件任何 ProgID 不算占用）。"""
    return [e for e in exts
            if (after.get(e, {}).get("user_choice") or "").lower()
            not in ({"", *_OWN_PROGIDS_LOWER})]


def _legacy_header_user_choice(after: dict, exts=EXTENSIONS) -> list[str]:
    """头文件仍被 UserChoice 锁定在旧源文件 ProgID 时，图标可能还是旧蓝色图标。"""
    return [e for e in exts
            if str(e).lower() in HEADER_EXTS and
            (after.get(e, {}).get("user_choice") or "").lower() == PROGID.lower()]


def _ensure_openwith_entry(ext: str) -> bool:
    """在 FileExts\\<ext>\\OpenWithList 登记 CppStudio.exe（缺失时加入并置 MRU 首位）。

    Windows 11 对 HKLM 已有 OpenWithProgids 的扩展名（.hh/.hxx/.cxx 等）在缺少
    OpenWithList 记录时会忽略 HKCU 默认 ProgID 并回退到「选择应用」；登记后资源管理器
    才会按 ProgID 的 DefaultIcon 显示头文件红 / 源文件蓝图标。保留其它程序已有条目，
    仅在缺失时追加（优先用 a..z 中未占用的键名）。
    """
    if winreg is None:
        return False
    path = USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList"
    try:
        with winreg.CreateKeyEx(_hive(), path, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            apps = {}
            i = 0
            while True:
                try:
                    n, v, _t = winreg.EnumValue(k, i); i += 1
                except OSError:
                    break
                if n.lower() != "mrulist":
                    apps[n] = v
            key_for_app = next(
                (n for n, v in apps.items()
                 if isinstance(v, str) and v.lower() == "cppstudio.exe"), None)
            if key_for_app is None:
                used = {n.lower() for n in apps}
                key_for_app = next(
                    (chr(ord("a") + i) for i in range(26)
                     if chr(ord("a") + i) not in used), None)
                if key_for_app is None:
                    return False
                winreg.SetValueEx(k, key_for_app, 0, winreg.REG_SZ, "CppStudio.exe")
            try:
                mru = winreg.QueryValueEx(k, "MRUList")[0]
                if not isinstance(mru, str):
                    mru = ""
            except OSError:
                mru = ""
            if key_for_app not in mru:
                winreg.SetValueEx(k, "MRUList", 0, winreg.REG_SZ, key_for_app + mru)
            return True
    except OSError:
        return False


def _openwith_progids_paths(ext: str) -> tuple[str, str]:
    return (ROOT + "\\" + ext + r"\OpenWithProgids",
            USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithProgids")


def _ensure_openwith_progids(ext: str) -> bool:
    """在两处 OpenWithProgids 登记本软件 ProgID，使 CppStudio 出现在「打开方式」列表中。

    只追加本软件 ProgID 值，不覆盖其它程序已有条目；与 OpenWithList 一起保证
    Windows 10/11 的资源管理器与「打开方式」菜单都能识别本软件。
    """
    if winreg is None:
        return False
    pid = progid_for_ext(ext)
    ok = True
    for path in _openwith_progids_paths(ext):
        try:
            with winreg.CreateKeyEx(_hive(), path, 0,
                                    winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, pid, 0, winreg.REG_SZ, "")
        except OSError:
            ok = False
    return ok


def _purge_openwith_progids(ext: str) -> bool:
    """移除本软件在两处 OpenWithProgids 写入的 ProgID 条目（含旧版 Source）。"""
    if winreg is None:
        return False
    removed = False
    for path in _openwith_progids_paths(ext):
        for pid in PROGIDS:
            try:
                with winreg.OpenKey(_hive(), path, 0,
                                    winreg.KEY_SET_VALUE) as k:
                    winreg.DeleteValue(k, pid)
                removed = True
            except OSError:
                pass
    return removed


def _purge_openwith_entry(ext: str, keep_empty=False) -> bool:
    """移除本软件在 FileExts\\<ext>\\OpenWithList 写入的 CppStudio.exe 记录（幂等）。"""
    if winreg is None:
        return False
    path = USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList"
    removed = False
    try:
        with winreg.OpenKey(_hive(), path, 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
            ours = []
            i = 0
            while True:
                try:
                    n, v, _t = winreg.EnumValue(k, i); i += 1
                except OSError:
                    break
                if n.lower() != "mrulist" and isinstance(v, str) \
                        and v.lower() == "cppstudio.exe":
                    ours.append(n)
            for n in ours:
                try:
                    winreg.DeleteValue(k, n)
                    removed = True
                except OSError:
                    pass
            if removed:
                try:
                    mru = winreg.QueryValueEx(k, "MRUList")[0]
                    if isinstance(mru, str):
                        drop = set(ours)
                        kept = "".join(ch for ch in mru if ch not in drop)
                        if kept or keep_empty:
                            winreg.SetValueEx(k, "MRUList", 0, winreg.REG_SZ, kept)
                        else:
                            winreg.DeleteValue(k, "MRUList")
                except OSError:
                    pass
    except OSError:
        pass
    return removed


def _shared_keys():
    """Only these bounded paths may be pruned, and only when empty and created by us."""
    keys = {ROOT + r"\Applications", ROOT + r"\SystemFileAssociations",
            REGISTERED, r"Software\CppStudio"}
    for ext in EXTENSIONS:
        base = USER_CHOICE_ROOT + "\\" + ext
        menu = ROOT + r"\SystemFileAssociations" + "\\" + ext
        keys.update((ROOT + "\\" + ext, base, base + r"\OpenWithList",
                     menu, menu + r"\shell", *_openwith_progids_paths(ext)))
    return keys


def _journal():
    try:
        value = json.loads(_value(UNINSTALL_KEY, "AssociationState") or "{}")
        if isinstance(value, dict) and isinstance(value.get("before"), dict):
            return value
    except (ValueError, TypeError):
        pass
    return None


def _cleanup_created(data):
    errors = []
    created = data.get("created", []) if data else []
    if not isinstance(created, list):
        return errors
    for key in sorted(_shared_keys(), key=len, reverse=True):
        if key not in created:
            continue
        try:
            with winreg.OpenKey(_hive(), key) as k:
                if winreg.QueryInfoKey(k)[:2] != (0, 0):
                    continue
            winreg.DeleteKey(_hive(), key)
        except FileNotFoundError:
            pass
        except OSError as ex:
            errors.append(f"{key}: {ex}")
    return errors


def associate(exe: Path | None = None, exts=EXTENSIONS, backup: Path | None = None) -> dict:
    """写入 HKCU 关联，先把原状态备份到项目目录内 JSON。

    - 源文件扩展名指向 `CppStudio.Source`（蓝色 source.ico），
      头文件扩展名指向 `CppStudio.Header`（红色 header.ico）；
    - 重复关联时保留首次备份（首次关联前的原始关联），否则第二次关联会把备份
      覆盖成「已指向本软件」，之后解除关联就无法还原用户原来的打开方式；
    - 备份写入失败时不改注册表；注册表写入中途失败时尽力回滚。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    exe = Path(exe) if exe else launcher_exe()
    if not exe.is_file():
        return {"ok": False, "error": "关联目标不存在: %s" % exe}
    icons = icon_paths()
    missing = [str(p) for p in icons.values() if not p.is_file()]
    if missing:
        return {"ok": False,
                "error": "缺少文件类型图标: %s（请重新解压完整分享包，"
                         "或在源码目录运行 scripts/make_ico.py）" % "、".join(missing)}
    backup = Path(backup) if backup else backup_file()
    if not exts or any(ext not in EXTENSIONS for ext in exts):
        return {"ok": False, "error": "不支持的文件扩展名"}
    before = status()
    journal = _journal()
    saved = journal or _load_backup(backup)
    if saved is None:
        saved = {"progid": PROGID, "before": before}
    else:
        # 旧版备份可能只有 6 个扩展名：补齐新增扩展名的关联前状态，保证还原完整
        prev_map = saved.setdefault("before", {})
        for ext in exts:
            if ext not in prev_map or before[ext]["progid"].lower() not in _OWN_PROGIDS_LOWER:
                prev_map[ext] = before[ext]
    if not journal:
        saved["created"] = sorted(key for key in _shared_keys() if not _exists(key))
        saved["empty_defaults"] = [ext for ext in EXTENSIONS if _value(ROOT + "\\" + ext) == ""]
        saved["empty_mru"] = [ext for ext in EXTENSIONS if _value(
            USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList", "MRUList") == ""]
    report = {"ok": True, "exe": str(exe), "extensions": [], "backup": str(backup),
              "icons": {pid: str(p) for pid, p in icons.items()},
              "progids": {ext: progid_for_ext(ext) for ext in exts}}
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", dir=backup.parent, encoding="utf-8",
                                         delete=False) as tmp:
            json.dump(saved, tmp, ensure_ascii=False, indent=2)
        try:
            Path(tmp.name).replace(backup)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    except OSError as ex:
        return {"ok": False, "error": "无法写入关联备份: %s" % ex, "backup": str(backup)}

    def reg_set(path, value):
        with winreg.CreateKeyEx(_hive(), path, 0, winreg.KEY_WRITE) as k:
            winreg.SetValue(k, "", winreg.REG_SZ, value)

    try:
        # A user-scoped copy survives relocation and a missing local JSON backup.
        with winreg.CreateKeyEx(_hive(), UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "AssociationState", 0, winreg.REG_SZ,
                              json.dumps(saved, ensure_ascii=False))
    except OSError as ex:
        return {"ok": False, "error": f"无法记录原关联：{ex}"}
    cmd = '"%s" "%%1"' % exe
    try:
        for pid, name in PROGID_NAMES.items():
            reg_set(ROOT + "\\" + pid, name)
            reg_set(ROOT + "\\" + pid + r"\DefaultIcon", _icon_value(icons[pid]))
            reg_set(ROOT + "\\" + pid + r"\shell\open\command", cmd)
        for ext in exts:
            reg_set(ROOT + "\\" + ext, progid_for_ext(ext))
            report["extensions"].append(ext)
    except OSError as ex:
        try:
            restore(backup, exts=exts)
        except OSError:
            pass
        report.update(ok=False, error="写入注册表失败: %s" % ex)
        return report

    results = {ext: _ensure_openwith_entry(ext) for ext in exts}
    report["openwith_registered"] = all(results.values())
    report["openwith_history_unavailable"] = [ext for ext in exts if not results[ext]]
    report["openwith_progids_registered"] = all([_ensure_openwith_progids(ext) for ext in exts])
    app_rep = register_app(exe)
    report["app_registered"] = bool(app_rep.get("ok")) and bool(app_rep.get("verified"))
    after = status()
    report["verified"] = all(
        after.get(e, {}).get("progid") == progid_for_ext(e) for e in exts)
    report["icons_verified"] = all(
        _icon_value_matches(after.get(e, {}).get("icon", ""),
                            icons[progid_for_ext(e)])
        for e in exts)
    overridden = _user_choice_overrides(after, exts)
    legacy = _legacy_header_user_choice(after, exts)
    report["user_choice_overrides"] = overridden
    if legacy:
        report["legacy_user_choice"] = legacy
    report["application"] = app_rep
    report["settings_uri"] = "ms-settings:defaultapps?registeredAppUser=CppStudio"
    report["openwith_verified"] = all(
        _value(path, progid_for_ext(ext)) == "" for ext in exts
        for path in _openwith_progids_paths(ext))
    if not report["app_registered"] or not report["openwith_verified"] or not all(
            after[e]["command"] == cmd for e in exts):
        report.update(ok=False, error="应用、打开方式或打开命令未通过回读校验，请查看报告。")
    elif not report["verified"]:
        report.update(ok=False, error="写入后校验未通过，请检查注册表权限")
    elif not report["icons_verified"]:
        report.update(ok=False,
                      error="文件图标注册校验未通过：DefaultIcon 未指向 header.ico / source.ico")
    else:
        warns = []
        if overridden:
            warns.append(
                "已把关联写入 HKCU\\Software\\Classes，但 Windows 当前默认应用仍被系统"
                "锁定为其它程序：%s。\n"
                "Windows 10/11 不允许程序自动修改默认打开方式，请手动设置：\n"
                "设置 → 应用 → 默认应用 → 按文件类型指定默认应用 → 选中这些扩展名 → "
                "选择本目录的 CppStudio.exe；\n"
                "或右键源文件 → 打开方式 → 选择其他应用 → 勾选「始终使用此应用」。" %
                "、".join(overridden))
        if legacy:
            warns.append(
                "以下头文件仍被 Windows UserChoice 锁定在旧 ProgID %s：%s。\n"
                "资源管理器可能继续使用旧蓝色图标；请在「设置 → 应用 → 默认应用 → "
                "按文件类型指定默认应用」中重新为它们选择 CppStudio.exe，"
                "或右键头文件 → 打开方式 → 选择其他应用 → 始终使用此应用。" %
                (PROGID, "、".join(legacy)))
        if not report["openwith_registered"] or not report["openwith_progids_registered"]:
            warns.append(
                "未能完整写入资源管理器「打开方式」列表（OpenWithList / OpenWithProgids），"
                "部分扩展名（如 .hh/.hxx/.cxx）可能仍显示「选择应用」或不出现在打开方式中；"
                "请检查 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts 权限。")
        if not report["app_registered"]:
            warns.append(
                "未能完整写入系统「已安装的应用」注册项（Applications / App Paths / Uninstall），"
                "设置 → 应用中可能找不到 CppStudio；请检查 HKCU 注册表写入权限。")
        if warns:
            report["warning"] = "\n\n".join(warns)
    if not report["ok"] and not journal:
        report["rollback"] = restore(backup)
    _notify_shell_assoc_changed()
    return report


def _delete_tree(path: str) -> bool:
    """自底向上删除整棵注册表键（DeleteKey 只能删空键，必须先删子键）。"""
    try:
        with winreg.OpenKey(_hive(), path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                if not _delete_tree(path + "\\" + sub):
                    return False
    except OSError:
        return False
    try:
        winreg.DeleteKey(_hive(), path)
        return True
    except OSError:
        return False


def purge(exts=EXTENSIONS) -> dict:
    """幂等清理本软件在 HKCU 的全部痕迹：只碰指向本软件 ProgID 的默认值与本软件子树。

    同时清理 `CppStudio.Source`（含旧版关联）与 `CppStudio.Header` 两棵子树；
    不删除其它 ProgID、不删除扩展名键本身、不删除别人写的 shell\\open\\command，
    因此即使备份文件丢失，也能把注册表恢复到「未安装」状态。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    cleared = []
    state = _journal() or {}
    empty_mru = state.get("empty_mru") or []
    for ext in exts:
        key = ROOT + "\\" + ext
        try:
            # QueryValue 需要 KEY_QUERY_VALUE、DeleteValue 需要 KEY_SET_VALUE；
            # 只给 KEY_WRITE 时 QueryValue 会抛 OSError，导致默认值残留成悬空引用。
            with winreg.OpenKey(_hive(), key, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                cur = winreg.QueryValue(k, "")
                if isinstance(cur, str) and cur.lower() in _OWN_PROGIDS_LOWER:
                    winreg.DeleteValue(k, "")
                    cleared.append(ext)
        except OSError:
            pass
        _purge_openwith_entry(ext, isinstance(empty_mru, list) and ext in empty_mru)
        _purge_openwith_progids(ext)
    for pid in PROGIDS:
        _delete_tree(ROOT + "\\" + pid)
    progids_left = _enum_progids()
    after = status()
    remaining = [e for e in exts
                 if (after.get(e, {}).get("progid") or "").lower() in _OWN_PROGIDS_LOWER]
    _notify_shell_assoc_changed()
    for ext in exts:
        if any(_value(key, pid) is not None for key in _openwith_progids_paths(ext)
               for pid in PROGIDS):
            remaining.append(ext + "/OpenWithProgids")
        path = USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList"
        try:
            with winreg.OpenKey(_hive(), path) as k:
                count = winreg.QueryInfoKey(k)[1]
                if any(str(winreg.EnumValue(k, i)[1]).lower() == "cppstudio.exe"
                       for i in range(count)):
                    remaining.append(ext + "/OpenWithList")
        except FileNotFoundError:
            pass
        except OSError:
            remaining.append(ext + "/OpenWithList (unreadable)")
    return {"ok": not remaining and not progids_left, "cleared_extensions": cleared,
            "progid_removed": not progids_left,
            "progid_exists": bool(progids_left),
            "progids_remaining": progids_left,
            "remaining": remaining}


def _enum_progids() -> list[str]:
    """只读列出 HKCU\\Software\\Classes 下属于本软件的 ProgID 键（用于核对无残留）。"""
    found = []
    try:
        with winreg.OpenKey(_hive(), ROOT) as k:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i); i += 1
                except OSError:
                    break
                if name.lower() in _OWN_PROGIDS_LOWER:
                    found.append(ROOT + "\\" + name)
    except OSError:
        pass
    return found


def restore(backup: Path | None = None, exts=EXTENSIONS) -> dict:
    """解除关联并还原到关联前的状态（含删除自建 ProgID 整棵子树）。

    备份缺失/损坏时照常幂等清理；备份里的异常条目逐项跳过，不让一条坏数据
    中断整个卸载流程。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    backup = Path(backup) if backup else backup_file()
    disk = _load_backup(backup)
    journal = _journal()
    data = journal or disk
    restored, errors = [], []
    owner = _value(APP_PATHS_KEY)
    if owner and Path(owner).is_file() and Path(owner) != launcher_exe():
        return {"ok": False, "error": "注册属于另一份 CppStudio，请从该目录卸载。", "owner": owner}
    current = status()
    if data:
        before = data["before"]
        for ext in exts:
            if current[ext]["progid"].lower() not in _OWN_PROGIDS_LOWER:
                continue
            rec = before.get(ext)
            if not isinstance(rec, dict):
                continue
            prev = rec.get("progid")
            empty = data.get("empty_defaults")
            if (isinstance(prev, str) and (prev or (isinstance(empty, list) and ext in empty))
                    and prev.lower() not in _OWN_PROGIDS_LOWER):
                try:
                    with winreg.CreateKeyEx(_hive(),
                                            ROOT + "\\" + ext, 0,
                                            winreg.KEY_WRITE) as k:
                        winreg.SetValue(k, "", winreg.REG_SZ, prev)
                    restored.append(ext)
                except OSError as ex:
                    errors.append("%s: %s" % (ext, ex))
    rep = purge(exts=exts)          # 备份缺失时也照常清理，不留下注册表残留
    rep.update({"restored": restored, "backup": str(backup),
                "backup_available": disk is not None, "registry_backup": journal is not None})
    if tuple(exts) == EXTENSIONS:
        rep["app_unregistered"] = unregister_app()
        rep["ok"] = rep["ok"] and rep["app_unregistered"]["ok"]
        errors.extend(_cleanup_created(journal))
    rep["protected_choices"] = [e for e in exts if str(current[e].get("user_choice", "")).lower()
                                 in (*_OWN_PROGIDS_LOWER, r"applications\cppstudio.exe")]
    if errors:
        rep["restore_errors"] = errors
        rep["ok"] = False
    return rep
