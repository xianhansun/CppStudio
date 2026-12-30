"""End-to-end debug and large document checks. No system registration."""
from pathlib import Path
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if len(sys.argv) > 1:
    sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
    import cppstudio_native
    sys.path.pop(0)
import selftest as t
import cppstudio_native as native


def wait_for(condition, description):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        t.QTest.qWait(15)
        if condition():
            return
    raise AssertionError(description)


def debug():
    mi = native.MiSession()
    assert mi.insert("a.c", 7).startswith("1-")
    assert mi.insert("a.c", 9).startswith("2-")
    assert mi.parse(b'2^done,bkpt={number="12",line="10"}')[2] == (9, True)
    assert mi.parse(b'1^error,msg="bad"')[2] == (7, True)
    _, data, _ = mi.parse(br'^done,variables=[{name="s",value="a\"b,}c"},{name="v",value="\326\320\316\304"}]')
    assert data[-3:] == [("value",'a"b,}c'), ("name","v"), ("value","中文")], data
    print("PASS token correlation, escaped strings, octal CP936")
    with tempfile.TemporaryDirectory(prefix="调试 测试 ") as folder:
        path = Path(folder)
        src = path / "main.c"
        src.write_text("int twice(int n) {\n  return 2*n;\n}\nint main(void) {\n  int n = 3;\n  n = twice(n);\n  n++;\n  return n;\n}\n", encoding="ascii")
        result = t.compile_sync(t.TOOLCHAIN, path, src, t.es.detect(src.read_bytes()))
        assert result["code"] == 0, result
        d = t.DebugService(t.TOOLCHAIN)
        locations, values, states, messages = [], [], [], []
        d.line_changed.connect(lambda f, n: locations.append((Path(f),n)))
        d.variables.connect(values.append)
        d.state.connect(states.append)
        d.output.connect(messages.append)
        try:
            for step, line in [(d.step_into,2), (d.step_over,7)]:
                locations.clear()
                values.clear()
                states.clear()
                d.start(result["exe"], src, [6,8])
                wait_for(lambda: values and d.paused,"breakpoint")
                assert locations[-1] == (src,6) and ("n","3") in values[-1], (locations,values)
                assert all(d.breakpoints[i].isdigit() for i in (6,8)), d.breakpoints
                d.remove_breakpoint(8)
                step()
                wait_for(lambda: len(locations)>=2,"step")
                assert locations[-1] == (src,line),locations
                d.continue_run()
                wait_for(lambda: d.proc is None,"exit")
                assert "exited" in states and states[-1]=="idle" and len(locations)==2,states
                assert d._job is None and not d.active
                print("PASS",step.__name__,"variables, remove breakpoint, continue, natural exit")
            d.start(result["exe"],src,[6])
            wait_for(lambda:d.paused,"restart")
            d.stop()
            assert d.proc is None and d._job is None and not d.breakpoints
            print("PASS restart and manual stop")
        except Exception:
            print(locations,states,messages[-12:])
            raise
        finally:
            d.stop()


def editor():
    win = t.MainWindow(settings=t.mw.fresh_settings(), persist_window=False)
    win.new_file()
    e = win.editor()
    try:
        e.setPlainText('🙂(a) // [b]\n"{}" /* () */ <c>')
        m = e._bracket_map()
        assert m[2]==4 and 9 not in m and 14 not in m
        assert e.find_wrapped("a") and e.textCursor().selectionStart()==3
        assert e.find_wrapped("a") and e.textCursor().selectionStart()==3
        e.setPlainText("中文 abc ABC abcD abc_  \n🙂abc")
        assert e.replace_everywhere("abc","xy",True,True)==3,e.toPlainText()
        e.undo()
        assert e.replace_everywhere("中文","汉字",False,False)==1
        assert e.toPlainText().startswith("汉字")
        e.setPlainText("a\u00a0a\n\nb\n")
        assert e.replace_everywhere("a","b")==2
        assert "\u00a0" in e.document().toRawText()
        e.undo()
        assert e.document().toRawText()=="a\u00a0a\u2029\u2029b\u2029"
        e.setPlainText("x")
        assert e.replace_everywhere("x","xx")==1
        e.undo()
        assert e.toPlainText()=="x"
        print("PASS UTF16 locations, comments, word boundaries, Unicode, NBSP, undo")
        line = "int value = (12); // 中文🙂 value\n"
        original = line * 25000
        e.setPlainText(original)
        e.set_breakpoint(12,True)
        t.APP.processEvents()
        started = time.perf_counter()
        assert e.find_wrapped("value")
        index=e._search_hits
        for _ in range(99):
            assert e.find_wrapped("value")
            assert e._search_hits is index
        elapsed=time.perf_counter()-started
        print("PASS 25,000 lines, 100 indexed searches, %.1f ms" % (elapsed*1000))
        started = time.perf_counter()
        assert e.replace_everywhere("value","count")==50000
        elapsed=time.perf_counter()-started
        assert e.toPlainText()==original.replace("value","count") and 12 in e.breakpoints
        assert not e.find_wrapped("value")
        e.undo()
        assert e.toPlainText()==original and e.find_wrapped("value")
        print("PASS 50,000 replacements, %.1f ms, index invalidation, single undo" % (elapsed*1000))
        e.setPlainText("")
        assert not win.doc().dirty
    finally:
        win.close()
        t.APP.processEvents()


if __name__=="__main__":
    debug()
    editor()
