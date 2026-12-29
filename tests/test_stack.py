"""VM-7"""
import sys, types
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(R / "src"), str(R / "build_kit/mods")]
import capture as cap
import device_manager as dm
import stack_order as s
import view_modes as v

dev = lambda p: types.SimpleNamespace(port=p, online=True, device=types.SimpleNamespace(is_connected=True))
ports = lambda l: [m.port for m in l]


def test_first_plugged_is_first():
    t = {"COM3": 300, "COM4": 100, "COM10": 200}; o = s.Order(t.get)
    assert ports(o.sort([dev("COM3"), dev("COM4"), dev("COM10")])) == ["COM4", "COM10", "COM3"]
    assert ports(o.sort([dev("COM3"), dev("COM10")])) == ["COM10", "COM3"]
    assert ports(o.sort([dev("COM3"), dev("COM4"), dev("COM10")])) == ["COM4", "COM10", "COM3"]    # 通信失败后重连，顺序不变
    t["COM4"] = 999; o.sort([dev("COM3")])
    assert ports(o.sort([dev("COM3"), dev("COM4")])) == ["COM3", "COM4"]                           # 拔了再插排最后
    assert ports(s.Order(lambda p: 5).sort([dev("COM3"), dev("COM4")])) == ["COM3", "COM4"]


def test_unknown_times_go_by_first_sight():
    o = s.Order(lambda p: None); o.sort([dev("COM9")])
    assert ports(o.sort([dev("COM3"), dev("COM9")])) == ["COM9", "COM3"]


def test_hooks_into_the_real_manager(monkeypatch):
    monkeypatch.setattr(dm.DeviceManager, "online_ordered", dm.DeviceManager.online_ordered)
    s.install(dm.DeviceManager, s.Order({"COM3": 2, "COM7": 1}.get))
    m = dm.DeviceManager(None, 1.0); m._devices = {p: dev(p) for p in ("COM3", "COM7")}
    assert ports(m.online_ordered()) == ["COM7", "COM3"] and m.device_count() == 2


def test_missing_port(): assert s.arrival("COM250") is None


def test_tiles_come_out_top_to_bottom():
    buf = b"".join(bytes([i + 1, y]) * 160 for i in range(3) for y in range(80))
    row = v.stack_to_row(buf, 3, 160, 80); c = cap.DesktopCapturer.__new__(cap.DesktopCapturer)
    for i in range(3): assert c.crop_tile(row, 480, i) == buf[i * 25600:(i + 1) * 25600]


def test_view_moves_only_near_its_edge():
    assert v.cover((1920, 1080), 160, 160) == (1080, 1080) and v.cover((1080, 1920), 160, 160) == (1080, 1080) and v.cover((1920, 1080), 160, 240) == (720, 1080)
    assert v.follow(420, 960, 1080, 1920) == 420 and v.follow(420, 1919, 1080, 1920) == 840 and v.follow(420, 0, 1080, 1920) == 0
    assert v.follow(420, 1400, 1080, 1920) == 500 and v.follow(0, 700, 1080, 1080) == 0


def test_two_screens_fill_the_column(monkeypatch):
    class Sct:
        def grab(self, m):
            self.m = m; w, h = m["width"], m["height"]
            return types.SimpleNamespace(width=w, height=h, rgb=bytes([250, 0, 0]) * (w * (h // 2)) + bytes([0, 0, 250]) * (w * (h - h // 2)))
    c = cap.DesktopCapturer.__new__(cap.DesktopCapturer); c._monitor = dict(left=0, top=0, width=1920, height=1080); c._sct = Sct()
    monkeypatch.setattr(cap, "get_cursor_pos", lambda: (1900, 1000))
    x = v.Views(cap, None, v.options({"zoom_idle_seconds": 0, "show_console_text": False}))
    buf, w, h = x.frame(c, 2); assert (w, h, len(buf)) == (320, 80, 51200) and c._sct.m == dict(left=840, top=0, width=1080, height=1080)
    top, low = c.crop_tile(buf, w, 0), c.crop_tile(buf, w, 1)
    assert top[:2] != low[:2] and top[:2] == top[320 * 70:][:2] and low[320 * 10:][:2] == low[320 * 79:][:2]
