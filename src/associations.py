#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""注册表 C/C++ 源文件打开方式关联（仅 HKCU，可逆）。

对应 5.11 能力证据：English.lng 66001=File Associations / 38061=Check file associations
on startup / 66014=External program associations；Chinese.lng 66001=文件关联。
只关联源文件扩展名，不关联 .dev（工程文件），与「不扩展为工程管理器」一致。
所有写入都记录在安装根目录的 associations_backup.json，可一键解除并还原。
"""
from __future__ import annotations

import json
from pathlib import Path

import paths

try:
    import winreg
except ImportError:  # 非 Windows 环境仅提供只读状态
    winreg = None

EXTENSIONS = (".c", ".cpp", ".cc", ".cxx", ".h", ".hpp")
PROGID = "CppStudio.Source"
ROOT = r"Software\Classes"
# Windows 10/11 用户显式选择的默认应用；存在时优先于 HKCU\Software\Classes
USER_CHOICE_ROOT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts"
APP_NAME = "CppStudio C/C++ 源文件"


def project_root() -> Path:
    """安装根目录：源码版为 src/ 的上级，打包版为 dist/<name>/ 的上两级。

    统一由 paths.PROJECT_ROOT 计算（用 __file__ 而非 sys.executable 的旧问题
    已在 paths 中处理：源码版不受 .venv\\Scripts\\python.exe 启动方式影响）。
    """
    return paths.PROJECT_ROOT


def backup_file() -> Path:
    return project_root() / "associations_backup.json"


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


def user_choice(ext: str) -> str:
    """只读读取 Windows 10/11 的 UserChoice 键 ProgId（系统当前生效的默认应用）。

    该键受系统保护，写入无效；程序只能检测并在系统锁定其它应用时提示用户手动设置。
    """
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            USER_CHOICE_ROOT + "\\" + ext + r"\UserChoice") as k:
            return _named(k, "ProgId")
    except OSError:
        return ""


def status() -> dict:
    """只读返回每个扩展名当前关联状态。"""
    out = {}
    if winreg is None:
        return {e: {"progid": "", "command": "", "available": False,
                    "user_choice": ""} for e in EXTENSIONS}
    for ext in EXTENSIONS:
        rec = {"progid": "", "command": "", "available": True,
               "user_choice": user_choice(ext)}
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ROOT + "\\" + ext) as k:
                rec["progid"] = _default(k)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                ROOT + "\\" + ext + r"\shell\open\command") as k:
                rec["command"] = _default(k)
        except OSError:
            pass
        out[ext] = rec
    return out


def is_associated() -> bool:
    s = status()
    return bool(s) and all(s.get(e, {}).get("progid") == PROGID for e in EXTENSIONS)


def _user_choice_overrides(after: dict, exts=EXTENSIONS) -> list[str]:
    """返回被系统 UserChoice 锁定到其它程序的扩展名列表。"""
    return [e for e in exts
            if (after.get(e, {}).get("user_choice") or "") not in ("", PROGID)]


def associate(exe: Path, exts=EXTENSIONS, backup: Path | None = None) -> dict:
    """写入 HKCU 关联，先把原状态备份到项目目录内 JSON。

    重复关联时保留首次备份（首次关联前的原始关联），否则第二次关联会把备份
    覆盖成「已指向本软件」，之后解除关联就无法还原用户原来的打开方式。
    备份写入失败时不改注册表；注册表写入中途失败时尽力回滚。
    """
    if winreg is None:
        return {"ok": False, "error": "仅支持 Windows"}
    exe = Path(exe)
    if not exe.is_file():
        return {"ok": False, "error": "关联目标不存在: %s" % exe}
    backup = Path(backup) if backup else backup_file()
    before = status()
    saved = _load_backup(backup)
    if saved is None:
        saved = {"progid": PROGID, "before": before}
    report = {"ok": True, "exe": str(exe), "extensions": [], "backup": str(backup)}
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
        reg_set(ROOT + "\\" + PROGID, APP_NAME)
        reg_set(ROOT + "\\" + PROGID + r"\DefaultIcon", "%s,0" % exe)
        reg_set(ROOT + "\\" + PROGID + r"\shell\open\command", cmd)
        for ext in exts:
            reg_set(ROOT + "\\" + ext, PROGID)
            report["extensions"].append(ext)
    except OSError as ex:
        try:
            restore(backup, exts=exts)
        except OSError:
            pass
        report.update(ok=False, error="写入注册表失败: %s" % ex)
        return report
    after = status()
    report["verified"] = all(after.get(e, {}).get("progid") == PROGID for e in exts)
    overridden = _user_choice_overrides(after, exts)
    report["user_choice_overrides"] = overridden
    if not report["verified"]:
        report.update(ok=False, error="写入后校验未通过，请检查注册表权限")
    elif overridden:
        report["warning"] = (
            "已把关联写入 HKCU\\Software\\Classes，但 Windows 当前默认应用仍被系统"
            "锁定为其它程序：%s。\n"
            "Windows 10/11 不允许程序自动修改默认打开方式，请手动设置：\n"
            "设置 → 应用 → 默认应用 → 按文件类型指定默认应用 → 选中这些扩展名 → "
            "选择本目录的 CppStudio.exe；\n"
            "或右键源文件 → 打开方式 → 选择其他应用 → 勾选「始终使用此应用」。" %
            "、".join(overridden))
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
    """幂等清理本软件在 HKCU 的全部痕迹：只碰指向本 PROGID 的默认值与本 PROGID 子树。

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
                if winreg.QueryValue(k, "") == PROGID:
                    winreg.DeleteValue(k, "")
                    cleared.append(ext)
        except OSError:
            pass
    progid_removed = _delete_tree(ROOT + "\\" + PROGID)
    after = status()
    return {"ok": True, "cleared_extensions": cleared,
            "progid_removed": progid_removed,
            "progid_exists": (ROOT + "\\" + PROGID) in _enum_progids(),
            "remaining": [e for e in exts if after.get(e, {}).get("progid") == PROGID]}


def _enum_progids() -> list[str]:
    """只读列出 HKCU\\Software\\Classes 下与本软件同名的键（用于核对无残留）。"""
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ROOT) as k:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i); i += 1
                except OSError:
                    break
                if name.lower() == PROGID.lower():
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
            if isinstance(prev, str) and prev and prev != PROGID:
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
