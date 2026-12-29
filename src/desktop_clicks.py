"""Ten left clicks in a row on the desktop open a cmd window. Design manual: docs/画面模式设计手册.md (VM-5)."""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
from ctypes import wintypes
from typing import Optional, Set

DEFAULT_CLICKS = 10
GAP_S = 1.0
POLL_S = 0.01


def wanted_clicks(cfg) -> int:
    v = cfg.get("desktop_clicks_open_cmd", DEFAULT_CLICKS) if isinstance(cfg, dict) else DEFAULT_CLICKS
    if isinstance(v, bool) or not isinstance(v, int) or not (v == 0 or 3 <= v <= 50):
        return DEFAULT_CLICKS
    return v


class Counter:
    """True once per run of `need` desktop clicks; the run ends with a pause or a click elsewhere."""

    def __init__(self, need: int) -> None:
        self.need, self.count, self.last, self.fired = need, 0, float("-inf"), False

    def click(self, on_desktop: bool, now: float) -> bool:
        if now - self.last > GAP_S:
            self.count, self.fired = 0, False
        self.last = now
        if not on_desktop:
            self.count = 0
            return False
        self.count += 1
        if self.fired or self.count < self.need:
            return False
        self.fired = True
        return True


def _user32():
    u = ctypes.WinDLL("user32")
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    u.GetAncestor.argtypes, u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetAsyncKeyState.restype = ctypes.c_short
    u.GetForegroundWindow.restype = wintypes.HWND
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.IsWindowVisible.argtypes = [wintypes.HWND]
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPVOID]
    return u


def _class(u, hwnd) -> str:
    name = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(hwnd, name, 64)
    return name.value


def over_desktop(u) -> bool:
    p = wintypes.POINT()
    if not u.GetCursorPos(ctypes.byref(p)):
        return False
    hwnd = u.WindowFromPoint(p)
    return bool(hwnd) and _class(u, u.GetAncestor(hwnd, 2)) in ("Progman", "WorkerW")


def consoles(u) -> Set[int]:
    found: Set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if u.IsWindowVisible(hwnd) and _class(u, hwnd) == "ConsoleWindowClass":
            found.add(hwnd)
        return True

    u.EnumWindows(each, 0)
    return found


def bring_forward(u, hwnd) -> bool:
    if u.GetForegroundWindow() == hwnd or (u.SetForegroundWindow(hwnd) and u.GetForegroundWindow() == hwnd):
        return True
    # Windows refuses a background program; sharing the input queue of the window in front lifts that.
    me, front = ctypes.windll.kernel32.GetCurrentThreadId(), u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    joined = bool(front) and front != me and u.AttachThreadInput(me, front, True)
    try:
        u.SetForegroundWindow(hwnd)
    finally:
        if joined:
            u.AttachThreadInput(me, front, False)
    return u.GetForegroundWindow() == hwnd


def open_cmd(u) -> None:
    before = consoles(u)
    system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
    subprocess.Popen([os.path.join(system, "conhost.exe"), os.path.join(system, "cmd.exe")], cwd=os.path.expanduser("~"), env=env)
    end = time.monotonic() + 5
    while time.monotonic() < end:
        new = consoles(u) - before
        if new:
            bring_forward(u, new.pop())
            return
        time.sleep(0.05)


def watch(need: int) -> None:
    u = _user32()
    counter, was_down = Counter(need), False
    while True:
        try:
            down = u.GetAsyncKeyState(2 if u.GetSystemMetrics(23) else 1) < 0      # swapped buttons
            if down and not was_down and counter.click(over_desktop(u), time.monotonic()):
                open_cmd(u)
            was_down = down
        except OSError:
            time.sleep(1)
        time.sleep(POLL_S)


def install(cfg=None) -> Optional[threading.Thread]:
    if cfg is None:
        try:
            from autostart import load_config

            cfg = load_config()
        except Exception:
            cfg = {}
    need = wanted_clicks(cfg)
    if not need:
        return None
    t = threading.Thread(target=watch, args=(need,), daemon=True, name="desktop-clicks")
    t.start()
    return t
