"""VM-5"""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import desktop_clicks as d


def run(c, n, t0, step=0.3, desk=True): return [c.click(desk, t0 + i * step) for i in range(n)]


def test_tenth_click_opens_once_until_a_pause():
    c = d.Counter(10)
    assert run(c, 25, 0) == [False] * 9 + [True] + [False] * 15          # 多点不再开
    assert run(c, 10, 100) == [False] * 9 + [True]                       # 停手后重新数


def test_pause_or_other_window_starts_over():
    c = d.Counter(10)
    run(c, 9, 0); assert not any(run(c, 9, 10)) and c.click(True, 12.5)  # 停顿后从头数
    c = d.Counter(10)
    run(c, 9, 0); assert not c.click(False, 2.6)
    assert run(c, 10, 2.8) == [False] * 9 + [True]
    c = d.Counter(10); assert not any(run(c, 30, 0, 1.1))                # 太慢不算连续


@pytest.mark.parametrize("v,n", [(0, 0), (3, 3), (50, 50), (2, 10), (51, 10), (-1, 10), ("5", 10), (True, 10), (False, 10), (4.0, 10), (None, 10)])
def test_setting(v, n): assert d.wanted_clicks({"desktop_clicks_open_cmd": v}) == n


def test_defaults_and_off():
    assert d.wanted_clicks(None) == d.wanted_clicks({}) == 10
    assert d.install({"desktop_clicks_open_cmd": 0}) is None


def test_window_calls_work():
    u = d._user32()
    assert isinstance(d.over_desktop(u), bool) and isinstance(d.consoles(u), set)
