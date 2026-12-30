"""End-to-end portable ZIP test. HKCU writes are confined to a disposable test branch."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid
import winreg
import zipfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT/"src"))
import associations as a
import compiler_service as cs

def snapshot(root):
    out = {}
    def walk(key, name):
        n, m, _ = winreg.QueryInfoKey(key)
        out[name] = {k: (v,t) for k,v,t in (winreg.EnumValue(key,i) for i in range(m))}
        for i in range(n):
            sub = winreg.EnumKey(key,i)
            with winreg.OpenKey(key,sub) as child:
                walk(child, name+"\\"+sub if name else sub)
    walk(root,"")
    return out


def query_shell(root, exe):
    # Redirect both user and merged class lookups in this test process only.
    override = c.windll.advapi32.RegOverridePredefKey
    override.argtypes = [c.c_void_p, c.c_void_p]
    override.restype = c.c_long
    shell = c.windll.shell32
    ole = c.windll.ole32
    ole.CoTaskMemFree.argtypes = [c.c_void_p]
    ole.CoInitialize(None)
    def method(obj, index, *args):
        addr = c.cast(obj,c.POINTER(c.POINTER(c.c_void_p))).contents[index]
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *args)(addr)
    def candidates(ext):
        enum = c.c_void_p()
        names = []
        if shell.SHAssocEnumHandlers(ext, 0, c.byref(enum)) != 0 or not enum:
            return names
        try:
            for _ in range(256):
                handler = c.c_void_p()
                fetched = c.c_ulong()
                if method(enum,3,c.c_ulong,c.c_void_p,c.c_void_p)(
                        enum,1,c.byref(handler),c.byref(fetched)) or not handler:
                    break
                try:
                    name = c.c_void_p()
                    if not method(handler,3,c.c_void_p)(handler,c.byref(name)) and name:
                        names.append(c.wstring_at(name))
                        ole.CoTaskMemFree(name)
                finally:
                    method(handler,2)(handler)
        finally:
            method(enum,2)(enum)
        return names

    results={}
    with winreg.OpenKey(root, a.ROOT) as classes:
        try:
            for predefined, key in [(winreg.HKEY_CURRENT_USER,root),(winreg.HKEY_CLASSES_ROOT,classes)]:
                assert override(c.c_void_p(c.c_int32(int(predefined)).value),int(key)) == 0
            for ext in a.EXTENSIONS:
                buf=c.create_unicode_buffer(4096)
                n=c.c_ulong(len(buf))
                hr=c.windll.shlwapi.AssocQueryStringW(0,2,ext,"open",buf,c.byref(n))
                names=candidates(ext)
                results[ext]={"default":hr==0 and Path(buf.value)==exe,
                              "open_with":any(Path(name)==exe for name in names)}
        finally:
            for h in (winreg.HKEY_CLASSES_ROOT, winreg.HKEY_CURRENT_USER):
                override(c.c_void_p(c.c_int32(int(h)).value),None)
            ole.CoUninitialize()
    return results


def exercise(archive, folder, root, token):
    with zipfile.ZipFile(archive) as z:
        z.extractall(folder)
    app=folder/"CppStudio"
    exe=app/"CppStudio.exe"
    assert not (app/"associations_backup.json").exists()
    assert not json.loads((app/"settings.json").read_text("utf8"))["toolchain"]
    assert not list((app/"output").iterdir())
    temp=folder/"临时报告"
    temp.mkdir()
    env=dict(os.environ, CPPSTUDIO_TEST_HIVE=token, QT_QPA_PLATFORM="offscreen",
             TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    def cli(*args):
        out=temp/"result.json"
        out.unlink(missing_ok=True)
        subprocess.run([exe,*args,"--out",out],cwd=app,env=env,check=True,timeout=25)
        return json.loads(out.read_text("utf8"))
    def bat(install, should_pass=True):
        name="一键关联C文件.bat" if install else "卸载.bat"
        path=temp/("CppStudio_associations_report.json" if install else "CppStudio_uninstall_report.json")
        path.unlink(missing_ok=True)
        p=subprocess.run([os.environ["ComSpec"],"/D","/C",name],cwd=app,env=env,
                         input=b"\r\n",capture_output=True,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW)
        report=json.loads(path.read_text("utf8")) if path.is_file() else {}
        if (p.returncode==0)!=should_pass or report.get("ok")!=should_pass:
            raise AssertionError((p.returncode, p.stdout.decode("utf8","replace"),p.stderr,report))
        return report
    def setval(key,name,value):
        with winreg.CreateKeyEx(root,key,0,winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k,name,0,winreg.REG_SZ,value)
    def val(key,name=""):
        with winreg.OpenKey(root,key) as k:
            return winreg.QueryValueEx(k,name)[0]
    setval("","TestDirectory",str(app))
    for key in (a.ROOT, a.USER_CHOICE_ROOT, a.UNINSTALL_KEY.rsplit("\\",1)[0],
                a.APP_PATHS_KEY.rsplit("\\",1)[0]):
        with winreg.CreateKeyEx(root,key): pass
    # Reject an older build before ever running its association command.
    preflight=cli("--assoc-status")
    assert preflight.get("test_id")==token and not any(preflight[e]["progid"] for e in a.EXTENSIONS)
    before=snapshot(root)
    def verify_uninstalled(expected):
        after=snapshot(root)
        diff=[k for k in set(expected)|set(after) if expected.get(k)!=after.get(k)]
        assert not diff, diff
        print("PASS exact registry snapshot restored:",len(expected),"keys,",len(diff),"differences")
    icon=app/"header.ico"
    icon.rename(app/"missing.ico")
    try:
        bat(True,False)
        verify_uninstalled(before)
    finally:
        (app/"missing.ico").rename(icon)
    # Cold profile, before even the Shell has enumerated these extensions.
    bat(True)
    bat(False)
    verify_uninstalled(before)
    baseline = query_shell(root,exe)
    # SHAssocEnumHandlers may itself create empty OpenWithList keys. Record
    # these before the next install and require their exact preservation.
    observed = snapshot(root)
    assert all(observed[k] == v for k,v in before.items())
    additions = set(observed) - set(before)
    print("Shell enumeration alone created",len(additions),"keys")
    assert not any(observed[k] for k in additions), additions
    before = observed
    assert not any(any(v.values()) for v in baseline.values()), baseline
    print("PASS Windows Shell initially has no matching test application")
    installed=bat(True)
    assert installed["verified"] and installed["app_registered"] and installed["openwith_verified"]
    cap=val(a.REGISTERED,"CppStudio")
    assert cap==a.CAPS and val(cap,"ApplicationName")=="CppStudio"
    assert val(a.UNINSTALL_KEY,"UninstallString")==f'"{exe}" --uninstall'
    assert "ms-settings:defaultapps?registeredAppUser=CppStudio" in (app/"设置默认应用.bat").read_text()
    cases=[]
    for ext in a.EXTENSIONS:
        pid=val(cap+r"\FileAssociations",ext)
        assert pid==val(a.ROOT+"\\"+ext)==a.progid_for_ext(ext)
        expected=f'"{exe}" "%1"'
        cmd=val(a.verb(ext)+r"\command")
        assert cmd==expected==val(a.ROOT+"\\"+pid+r"\shell\open\command")
        assert val(a.APPLICATIONS_KEY+r"\SupportedTypes",ext)==""
        for key in a._openwith_progids_paths(ext):
            assert val(key,pid)==""
        history=a.USER_CHOICE_ROOT+"\\"+ext+r"\OpenWithList"
        assert val(history,val(history,"MRUList")[0])=="CppStudio.exe"
        sample=folder/("源 文件"+ext)
        sample.write_text("int main(){return 0;}\n",encoding="utf8")
        cases.append(sample)
    print("PASS real install BAT, 9 context commands, both OpenWithProgids, history, SupportedTypes, Capabilities")
    shell=query_shell(root,exe)
    print("Windows Shell",json.dumps(shell))
    rows=cli("--selftest-gui",*cases)["rows"]
    assert len(rows)==9 and all(row["opened"] for row in rows),rows
    # Run the exact registered command for a file and route another into its instance.
    job, runner, args=cs._launch_plan(exe,[str(cases[0])])
    p=subprocess.Popen([runner,*args],env=env,cwd=app,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(8):
            state=cli("--instance-status")
            if state["owner_alive"]:break
            time.sleep(.1)
        assert state["owner_alive"],state
        subprocess.run(val(a.verb(".cpp")+r"\command").replace("%1",str(cases[1])),
                       cwd=app,env=env,check=True,timeout=10)
        time.sleep(.6)
        state2=cli("--instance-status")
        assert state2["owner_pid"]==state["owner_pid"] and not state2["requests"]
    finally:
        job.stop()
        p.wait(timeout=5)
    print("PASS real launcher, opened 9 files, routed registered .cpp command")
    bat(True)
    bat(False)
    verify_uninstalled(before)
    removed = query_shell(root,exe)
    print("Windows Shell after uninstall", json.dumps(removed))
    assert removed == baseline, removed
    bat(False)
    verify_uninstalled(before)
    setval(a.ROOT+r"\.cpp","","Existing.Editor")
    setval(a.ROOT+r"\.cc","","")
    setval(a.USER_CHOICE_ROOT+r"\.c\UserChoice","ProgId","OtherApp")
    setval(a.USER_CHOICE_ROOT+r"\.cpp\OpenWithList","a","other.exe")
    setval(a.USER_CHOICE_ROOT+r"\.cpp\OpenWithList","MRUList","a")
    setval(a.USER_CHOICE_ROOT+r"\.cc\OpenWithList","MRUList","")
    setval(a.REGISTERED,"OtherApp","OtherCapabilities")
    competing=snapshot(root)
    assert ".c" in bat(True)["user_choice_overrides"]
    (app/"associations_backup.json").unlink()
    result=bat(False)
    assert not result["backup_available"] and result["registry_backup"]
    verify_uninstalled(competing)
    print("PASS third-party associations and empty values preserved without backup JSON")
    return shell


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so all safety checks are enabled")
    archive=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else PROJECT/"releases/CppStudio_分享版.zip"
    print("ZIP SHA256",hashlib.sha256(archive.read_bytes()).hexdigest())
    token=uuid.uuid4().hex
    key="Software\\CppStudio-Test-"+token
    with tempfile.TemporaryDirectory(prefix="CppStudio 新机 & ") as tmp:
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,key,0,winreg.KEY_ALL_ACCESS) as root:
                results=exercise(archive,Path(tmp),root,token)
        finally:
            if key=="Software\\CppStudio-Test-"+token and a._exists(key):
                assert a._delete_tree(key)
        assert not a._exists(key)
    print("PASS isolated test branch and temporary files removed")
    assert all(all(item.values()) for item in results.values()),results


if __name__=="__main__":
    main()
