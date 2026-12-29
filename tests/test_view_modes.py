"""VM-1..VM-4. python -m pytest tests（要 Windows；build_kit/mods 里有原模块）"""
import json, subprocess, sys, time
from pathlib import Path
import pytest
R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R / "src"), str(R / "build_kit/mods")]
import capture as cap
import view_modes as v


def test_rows_are_joined_then_wrapped_to_the_small_screen():
    rows = [("x" * 40, True), ("y" * 10 + " " * 30, False), ("", False), ("ab" + " " * 38, False), ("", False)]
    assert v.join_rows(rows)[:3] == ["x" * 40 + "y" * 10, "", "ab"]
    assert v.last_lines(rows, 32) == ["x" * 32, "x" * 8 + "y" * 10, "", "ab"]           # 尾部空行不占位
    assert v.wrap("中文abc", 5) == ["中文a", "bc"] and v.wrap("a中中", 4) == ["a中", "中"]   # 汉字不劈成两半


def test_only_the_last_eight_lines():
    assert v.last_lines([(f"line {i}", False) for i in range(30)], 32) == [f"line {i}" for i in range(22, 30)]
    assert v.last_lines([("z" * 32 * 10, False)], 32) == ["z" * 32] * 8 and v.last_lines([], 32) == []


@pytest.mark.parametrize("cur,box", [((960, 540), (800, 460, 1120, 620)), ((0, 0), (0, 0, 320, 160)), ((1919, 1079), (1600, 920, 1920, 1080))])
def test_zoom_stays_inside(cur, box): assert v.zoom_box(cur, (1920, 1080), (320, 160)) == box


def test_options_fall_back():
    assert v.options(None) == v.DEFAULTS == v.options({"zoom_idle_seconds": "x", "zoom_width": 5, "show_console_text": 1}) == v.options({"zoom_idle_seconds": True})
    assert v.options({"zoom_idle_seconds": 0, "zoom_width": 160, "show_console_text": False}) == {"zoom_idle_seconds": 0, "zoom_width": 160, "show_console_text": False}


@pytest.fixture
def views(monkeypatch):
    t = [100.0]; pos = [(500, 400)]; pid = [0]
    monkeypatch.setattr(v.time, "monotonic", lambda: t[0]); monkeypatch.setattr(cap, "get_cursor_pos", lambda: pos[0]); monkeypatch.setattr(v, "foreground_console", lambda: pid[0])
    x = v.Views(cap, lambda c, n: "desktop", v.options({})); x.t, x.pos, x.pid = t, pos, pid
    x.console.get = lambda p: x.rows; x.rows = [("hello", False)]
    x.zoomed = lambda *a: "zoom"
    return x


def test_order(views):
    f = lambda: views.frame(None, 1)
    assert f() == "desktop"
    views.t[0] += 2.0; assert f() == "desktop"
    views.t[0] += 0.1; assert f() == "zoom"                                             # 超过 2 秒
    views.pos[0] = (501, 400); assert f() == "desktop"                                  # 一动就恢复
    views.t[0] += 9; views.pid[0] = 7; out = f(); assert len(out[0]) == 160 * 80 * 2 and out[1:] == (160, 80) and any(out[0])
    views.rows = None; assert f() == "zoom"                                             # 读不到文字
    views.pid[0] = 0; views.opt["zoom_idle_seconds"] = 0; assert f() == "desktop"


def test_two_screens_make_more_lines(views):
    views.pid[0] = 7; views.rows = [("w" * 64, False)]
    out = views.frame(None, 2); assert out[1:] == (320, 80) and len(out[0]) == 320 * 80 * 2 and len(views._shown[0][0]) == 2
    views.rows = [(f"line {i}", False) for i in range(40)]
    out = views.frame(None, 2); assert views._shown[0][0] == tuple(f"line {i}" for i in range(24, 40))          # 每块 8 行


def test_zoom_grabs_a_region_and_restores():
    class Shot: width, height, rgb = 320, 160, bytes([200, 10, 10]) * (320 * 160)
    class Sct:
        def grab(self, m): self.m = m; return Shot
    class C: _monitor = dict(left=100, top=50, width=1920, height=1080); _sct = Sct()
    x = v.Views(cap, None, v.options({}))
    buf, w, h = x.zoomed(C, (100 + 960, 50 + 540), 1, 160, 80)
    assert C._sct.m == dict(left=900, top=510, width=320, height=160) and (w, h, len(buf)) == (160, 80, 25600)
    px = lambda a, b: buf[(b * 160 + a) * 2:][:2]
    assert px(80, 40) == px(0, 0) != px(83, 40)                                         # 中心留空，十字在旁边
    assert x.zoomed(C, (5, 5), 1, 160, 80) is None                                      # 鼠标在别的屏幕


@pytest.fixture
def hidden():
    si = subprocess.STARTUPINFO(); si.dwFlags = subprocess.STARTF_USESHOWWINDOW; si.wShowWindow = 0
    procs = []
    def run(cmd):
        p = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=si); procs.append(p); return p
    yield run
    for p in procs: p.kill()


def wait_rows(c, pid, want, s=12):
    end = time.monotonic() + s
    while time.monotonic() < end:
        rows = c.get(pid)
        if rows and want in "\n".join(v.join_rows(rows)): return rows
        time.sleep(0.1)
    raise AssertionError(rows)


def test_reads_real_consoles_and_survives_their_end(hidden):
    c = v.ConsoleText()
    long = "0123456789" * 15
    a = hidden(["cmd", "/k", f"chcp 936>nul& echo 中文输出abc& echo {long}"])
    rows = wait_rows(c, a.pid, long); lines = v.join_rows(rows)
    assert "中文输出abc" in lines and long in lines                                       # 汉字不重复，折断的长行接回
    assert a.poll() is None
    b = hidden(["powershell", "-NoProfile", "-NoExit", "-Command", "Write-Output second-one"])
    assert wait_rows(c, b.pid, "second-one") and "second-one" not in "\n".join(v.join_rows(c.get(a.pid) or []))
    b.kill(); b.wait(); time.sleep(2); assert c.get(b.pid) is None                       # 关掉后不留旧内容
    assert wait_rows(c, a.pid, long)
    helper = c._proc; helper.kill(); helper.wait(); time.sleep(v.STALE_S + 1); assert wait_rows(c, a.pid, long) and c._proc is not helper   # 读取进程没了会重开
    helper = c._proc; helper.stdin.close(); assert helper.wait(5) == 0                   # 主程序退出时它也退出
