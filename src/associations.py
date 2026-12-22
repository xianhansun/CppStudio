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
卸载/解除关联时移除本软件写入的条目。
"""
from __future__ import annotations

import json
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

ROOT = r"Software\Classes"
# Windows 10/11 用户显式选择的默认应用；存在时优先于 HKCU\Software\Classes
USER_CHOICE_ROOT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
SHCNE_ASSOCCHANGED = 0x08000000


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


def _notify_shell_assoc_changed() -> None:
    """通知 Windows 资源管理器重新读取文件关联与 DefaultIcon（失败不影响关联结果）。"""
    if sys.platform != "win32":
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
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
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
                winreg.HKEY_CURRENT_USER,
                USER_CHOICE_ROOT + "\\" + ext + r"\UserChoiceLatest\ProgId") as k:
            return _named(k, "ProgId")
    except OSError:
        return ""


def user_choice(ext: str) -> str:
    """只读读取系统当前生效的默认应用 ProgId（兼容 UserChoice 与 UserChoiceLatest）。

    这些键受系统保护；程序只能检测并在系统锁定其它应用时提示用户手动设置。
    """
    return _classic_user_choice(ext) or _latest_user_choice(ext)


def _clear_legacy_header_lock(ext: str) -> bool:
    """清理头文件指向旧源文件 ProgID(CppStudio.Source) 的 UserChoice 锁定。

    只处理本软件旧版写入的 ProgID，不碰其它程序的选择；Windows 11 的
    UserChoiceLatest 允许当前用户删除，删除后回落到刚写入的 CppStudio.Header
    （红色图标）；旧版 UserChoice 受 ACL 保护时删除失败，交由上层给出提示。
    """
    if winreg is None:
        return False
    base = USER_CHOICE_ROOT + "\\" + ext
    cleared = False
    if (_latest_user_choice(ext) or "").lower() == PROGID.lower():
        if _delete_tree(base + r"\UserChoiceLatest"):
            cleared = True
    if (_classic_user_choice(ext) or "").lower() == PROGID.lower():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base + r"\UserChoice", 0,
                                winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "ProgId")
            cleared = True
        except OSError:
            pass
    return cleared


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
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ROOT + "\\" + ext) as k:
                rec["progid"] = _default(k)
        except OSError:
            pass
        pid = rec["progid"]
        if pid:
            try:
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        ROOT + "\\" + pid + r"\shell\open\command") as k:
                    rec["command"] = _default(k)
            except OSError:
                pass
            try:
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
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
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0,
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


def _purge_openwith_entry(ext: str) -> bool:
    """移除本软件在 FileExts\\<ext>\\OpenWithList 写入的 CppStudio.exe 记录（幂等）。"""
    if winreg is None:
        return False
    path = USER_CHOICE_ROOT + "\\" + ext + r"\OpenWithList"
    removed = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0,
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
                        winreg.SetValueEx(k, "MRUList", 0, winreg.REG_SZ, kept)
                except OSError:
                    pass
    except OSError:
        pass
    return removed


def associate(exe: Path, exts=EXTENSIONS, backup: Path | None = None) -> dict:
    """写入 HKCU 关联，先把原状态备份到项目目录内 JSON。

    - 源文件扩展名指向 `CppStudio.Source`（蓝色 source.ico），
      头文件扩展名指向 `CppStudio.Header`（红色 header.ico）；
    - 重复关联时保留首次备份（首次关联前的原始关联），否则第二次关联会把备份
      覆盖成「已指向本软件」，之后解除关联就无法还原用户原来的打开方式；
    - 备份写入失败时不改注册表；注册表写入中途失败时尽力回滚。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    exe = Path(exe)
    if not exe.is_file():
        return {"ok": False, "error": "关联目标不存在: %s" % exe}
    icons = icon_paths()
    missing = [str(p) for p in icons.values() if not p.is_file()]
    if missing:
        return {"ok": False,
                "error": "缺少文件类型图标: %s（请重新解压完整分享包，"
                         "或在源码目录运行 scripts/make_ico.py）" % "、".join(missing)}
    backup = Path(backup) if backup else backup_file()
    before = status()
    saved = _load_backup(backup)
    if saved is None:
        saved = {"progid": PROGID, "before": before}
    else:
        # 旧版备份可能只有 6 个扩展名：补齐新增扩展名的关联前状态，保证还原完整
        prev_map = saved.setdefault("before", {})
        for ext in exts:
            if ext not in prev_map and ext in before:
                prev_map[ext] = before[ext]
    report = {"ok": True, "exe": str(exe), "extensions": [], "backup": str(backup),
              "icons": {pid: str(p) for pid, p in icons.items()},
              "progids": {ext: progid_for_ext(ext) for ext in exts}}
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as ex:
        return {"ok": False, "error": "无法写入关联备份: %s" % ex, "backup": str(backup)}

    def reg_set(path, value):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
            winreg.SetValue(k, "", winreg.REG_SZ, value)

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

    after = status()
    # 旧版本曾把所有扩展名都指向 CppStudio.Source；Windows 11 的 UserChoiceLatest 会
    # 继续锁定头文件为旧 ProgID（蓝色图标），这里清理本软件自己的旧锁定再重新读取状态。
    migrated = [ext for ext in exts
                if str(ext).lower() in HEADER_EXTS and _clear_legacy_header_lock(ext)]
    if migrated:
        report["migrated_user_choice"] = migrated
        after = status()
    report["openwith_registered"] = all(_ensure_openwith_entry(ext) for ext in exts)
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
    if not report["verified"]:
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
        if not report["openwith_registered"]:
            warns.append(
                "未能完整写入资源管理器「打开方式」列表（OpenWithList），"
                "部分扩展名（如 .hh/.hxx/.cxx）可能仍显示「选择应用」；"
                "请检查 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts 权限。")
        if warns:
            report["warning"] = "\n\n".join(warns)
    _notify_shell_assoc_changed()
    return report


def _delete_tree(path: str) -> bool:
    """自底向上删除整棵注册表键（DeleteKey 只能删空键，必须先删子键）。"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _delete_tree(path + "\\" + sub)
    except OSError:
        return False
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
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
    for ext in exts:
        key = ROOT + "\\" + ext
        try:
            # QueryValue 需要 KEY_QUERY_VALUE、DeleteValue 需要 KEY_SET_VALUE；
            # 只给 KEY_WRITE 时 QueryValue 会抛 OSError，导致默认值残留成悬空引用。
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0,
                                winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                cur = winreg.QueryValue(k, "")
                if isinstance(cur, str) and cur.lower() in _OWN_PROGIDS_LOWER:
                    winreg.DeleteValue(k, "")
                    cleared.append(ext)
        except OSError:
            pass
        _purge_openwith_entry(ext)
    for pid in PROGIDS:
        _delete_tree(ROOT + "\\" + pid)
    progids_left = _enum_progids()
    after = status()
    remaining = [e for e in exts
                 if (after.get(e, {}).get("progid") or "").lower() in _OWN_PROGIDS_LOWER]
    _notify_shell_assoc_changed()
    return {"ok": True, "cleared_extensions": cleared,
            "progid_removed": not progids_left,
            "progid_exists": bool(progids_left),
            "progids_remaining": progids_left,
            "remaining": remaining}


def _enum_progids() -> list[str]:
    """只读列出 HKCU\\Software\\Classes 下属于本软件的 ProgID 键（用于核对无残留）。"""
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ROOT) as k:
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
    data = _load_backup(backup)
    restored, errors = [], []
    if data:
        before = data["before"]
        for ext in exts:
            rec = before.get(ext)
            if not isinstance(rec, dict):
                continue
            prev = rec.get("progid")
            if (isinstance(prev, str) and prev
                    and prev.lower() not in _OWN_PROGIDS_LOWER):
                try:
                    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                            ROOT + "\\" + ext, 0,
                                            winreg.KEY_WRITE) as k:
                        winreg.SetValue(k, "", winreg.REG_SZ, prev)
                    restored.append(ext)
                except OSError as ex:
                    errors.append("%s: %s" % (ext, ex))
    rep = purge(exts=exts)          # 备份缺失时也照常清理，不留下注册表残留
    rep.update({"restored": restored, "backup": str(backup),
                "backup_available": data is not None})
    if errors:
        rep["restore_errors"] = errors
    return rep
