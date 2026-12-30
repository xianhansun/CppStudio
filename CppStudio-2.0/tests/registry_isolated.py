"""Exercise real registry APIs under a disposable key, never the user's Classes."""
from pathlib import Path
import sys
import tempfile
import uuid
import winreg
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import associations as a


def run():
    sandbox = "Software\\CppStudio-Test-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp, winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, sandbox, 0, winreg.KEY_ALL_ACCESS) as root:
        try:
            with patch.object(a, "_hive", return_value=root), patch.object(a, "_notify_shell_assoc_changed"):
                backup = Path(tmp) / "original.json"
                def set_value(path, name, value):
                    with winreg.CreateKeyEx(root, path, 0, winreg.KEY_WRITE) as k:
                        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)

                set_value(a.ROOT + r"\.cpp", "", "Previous.Editor")
                set_value(a.REGISTERED, "OtherApp", "OtherCapabilities")
                set_value(a.USER_CHOICE_ROOT + r"\.c\UserChoice", "ProgId", "OtherApp")
                for _ in range(2):
                    rep = a.associate(a.launcher_exe(), backup=backup)
                    assert rep["ok"] and rep["openwith_registered"], rep
                    assert a._value(a.REGISTERED, "CppStudio") == a.CAPS
                    for ext in a.EXTENSIONS:
                        assert a._value(a.CAPS + r"\FileAssociations", ext) == a.progid_for_ext(ext)
                        assert a._value(a.verb(ext) + r"\command") == f'"{a.launcher_exe()}" "%1"'
                set_value(a.ROOT + r"\.h", "", "Later.Editor")
                for _ in range(2):
                    rep = a.restore(backup)
                    assert rep["ok"], rep
                    assert a._value(a.ROOT + r"\.cpp") == "Previous.Editor"
                    assert a._value(a.ROOT + r"\.h") == "Later.Editor"
                    assert a._value(a.REGISTERED, "OtherApp") == "OtherCapabilities"
                    assert a._value(a.USER_CHOICE_ROOT + r"\.c\UserChoice", "ProgId") == "OtherApp"
                    assert not a._value(a.REGISTERED, "CppStudio")
                    assert not any(a._exists(k) for k in (*a.APP_REG_KEYS, *map(a.verb, a.EXTENSIONS)))
                assert a.associate(backup=backup)["ok"]
                backup.unlink()
                assert a.restore(backup)["ok"]
                print("PASS 9 extensions / repeat install / repeat removal / other defaults / missing backup")
        finally:
            assert sandbox.startswith("Software\\CppStudio-Test-")
            with patch.object(a, "_hive", return_value=winreg.HKEY_CURRENT_USER):
                if not a._delete_tree(sandbox):
                    raise RuntimeError("Could not remove the temporary registry key")


if __name__ == "__main__":
    run()
