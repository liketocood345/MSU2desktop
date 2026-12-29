"""Readable views on the 160x80 LCD: magnify when the mouse rests, 8 text lines for console windows.

Design manual: docs/画面模式设计手册.md (VM-1 .. VM-4).
install() replaces capture.DesktopCapturer.capture_canvas; the other modules stay untouched.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

ROWS = 8
CELL_W, CELL_H = 5, 10
READER_FLAG = "--console-reader"
READ_EVERY_S = 0.25
STALE_S = 1.5
FG, BG = (225, 225, 225), (0, 0, 0)

DEFAULTS = {"zoom_idle_seconds": 2.0, "zoom_width": 320, "show_console_text": True}


def _number(v, lo: float, hi: float, default: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        return default
    return v


def options(cfg) -> dict:
    cfg = cfg if isinstance(cfg, dict) else {}
    show = cfg.get("show_console_text", True)
    return {
        "zoom_idle_seconds": float(_number(cfg.get("zoom_idle_seconds"), 0, 3600, DEFAULTS["zoom_idle_seconds"])),
        "zoom_width": int(_number(cfg.get("zoom_width"), 160, 960, DEFAULTS["zoom_width"])),
        "show_console_text": show if isinstance(show, bool) else True,
    }


# --------------------------------------------------------------------------- text layout (VM-3)
def char_cells(ch: str) -> int:
    import unicodedata

    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def join_rows(rows: List[Tuple[str, bool]]) -> List[str]:
    """rows: (text, full) - full means the text ran to the console's right edge, so the next row continues it."""
    out: List[str] = []
    cont = False
    for text, full in rows:
        if cont:
            out[-1] += text
        else:
            out.append(text)
        cont = full
    return [t.rstrip() for t in out]


def wrap(line: str, cells: int) -> List[str]:
    out, cur, used = [], "", 0
    for ch in line:
        w = char_cells(ch)
        if used + w > cells:
            out.append(cur)
            cur, used = "", 0
        cur += ch
        used += w
    out.append(cur)
    return out


def last_lines(rows: List[Tuple[str, bool]], cells: int, count: int = ROWS) -> List[str]:
    lines = join_rows(rows)
    while lines and not lines[-1]:
        lines.pop()
    out: List[str] = []
    for line in reversed(lines):
        out[:0] = wrap(line, cells)
        if len(out) >= count:
            break
    return out[-count:]


_fonts: Optional[tuple] = None


def _load_fonts() -> tuple:
    global _fonts
    if _fonts is None:
        d = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts")

        def pick(names, size):
            for n in names:
                try:
                    return ImageFont.truetype(os.path.join(d, n), size)
                except OSError:
                    pass
            return ImageFont.load_default()

        _fonts = pick(("consola.ttf", "lucon.ttf", "cour.ttf"), 9), pick(("msyh.ttc", "simsun.ttc", "msgothic.ttc"), 10)
    return _fonts


def stack_to_row(buf, n: int, w: int, h: int) -> bytes:
    """n screens stacked top to bottom -> side by side, the layout the push loop cuts tiles from (VM-7)."""
    if n == 1:
        return bytes(buf)
    row, view = w * 2, memoryview(buf)
    return b"".join(view[(i * h + y) * row:][:row] for y in range(h) for i in range(n))


def draw_text(lines: List[str], w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    narrow, wide = _load_fonts()
    for r, line in enumerate(lines[:h // CELL_H]):
        x, base = 0, r * CELL_H + 8                    # fixed cells keep console tables aligned
        for ch in line:
            n = char_cells(ch)
            if ch > " ":
                d.text((x, base), ch, font=wide if ord(ch) > 0x2E7F else narrow, fill=FG, anchor="ls")
            x += n * CELL_W
    return img


# --------------------------------------------------------------------------- magnifier (VM-2)
def zoom_box(cursor: Tuple[int, int], size: Tuple[int, int], want: Tuple[int, int]) -> Tuple[int, int, int, int]:
    """Region of the captured image around the cursor, pushed back inside at the edges."""
    w, h = min(want[0], size[0]), min(want[1], size[1])
    x = min(max(0, cursor[0] - w // 2), size[0] - w)
    y = min(max(0, cursor[1] - h // 2), size[1] - h)
    return x, y, x + w, y + h


def cover(size: Tuple[int, int], w: int, h: int) -> Tuple[int, int]:
    """Largest part of the desktop with the shape of the canvas."""
    return (size[0], max(1, size[0] * h // w)) if size[0] * h <= size[1] * w else (max(1, size[1] * w // h), size[1])


def follow(old: int, cur: int, view: int, full: int) -> int:
    """Start of the visible stretch; it moves only when the mouse nears its edge."""
    edge = view // 6
    return max(0, min(max(min(old, cur - edge), cur + edge - view), full - view))


class Still:
    """How long the mouse has rested."""

    def __init__(self) -> None:
        self.pos: Optional[Tuple[int, int]] = None
        self.since = 0.0

    def rested(self, pos: Tuple[int, int], now: float) -> float:
        if pos != self.pos:
            self.pos, self.since = pos, now
        return now - self.since


def mark_cursor(cap, buf: bytearray, w: int, h: int, cx: int, cy: int) -> None:
    for d in (2, 3, 4, 5):
        for x, y in ((cx + d, cy), (cx - d, cy), (cx, cy + d), (cx, cy - d)):
            if 0 <= x < w and 0 <= y < h:
                i = (y * w + x) * 2
                buf[i], buf[i + 1] = cap.invert_rgb565(buf[i], buf[i + 1])


# --------------------------------------------------------------------------- which window is in front
def foreground_console() -> int:
    """pid of the console window in front, else 0."""
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wintypes.HWND
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return 0
    name = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(wintypes.HWND(hwnd), name, 64)
    if name.value != "ConsoleWindowClass" or u.IsIconic(wintypes.HWND(hwnd)):
        return 0
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


# --------------------------------------------------------------------------- reader process (VM-3)
class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _RECT(ctypes.Structure):
    _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short), ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]


class _CSBI(ctypes.Structure):
    _fields_ = [("dwSize", _COORD), ("dwCursorPosition", _COORD), ("wAttributes", wintypes.WORD), ("srWindow", _RECT), ("dwMaximumWindowSize", _COORD)]


class _CELL(ctypes.Structure):
    _fields_ = [("ch", ctypes.c_wchar), ("attr", wintypes.WORD)]


def read_console(pid: int, rows: int = 60) -> Optional[List[Tuple[str, bool]]]:
    """Attach, copy the rows up to the bottom of the visible window, detach. Never writes to the console."""
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.GetConsoleScreenBufferInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_CSBI)]
    k.ReadConsoleOutputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_CELL), _COORD, _COORD, ctypes.POINTER(_RECT)]
    k.FreeConsole()
    if not k.AttachConsole(wintypes.DWORD(pid)):
        return None
    try:
        h = k.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)
        if not h or h == wintypes.HANDLE(-1).value:
            return None
        try:
            info = _CSBI()
            if not k.GetConsoleScreenBufferInfo(h, ctypes.byref(info)):
                return None
            width, bottom = info.dwSize.X, info.srWindow.Bottom
            out = []
            line = (_CELL * width)()
            for y in range(max(0, bottom - rows + 1), bottom + 1):
                region = _RECT(0, y, width - 1, y)
                if not k.ReadConsoleOutputW(h, line, _COORD(width, 1), _COORD(0, 0), ctypes.byref(region)):
                    return None
                text = "".join(c.ch if c.ch >= " " else " " for c in line if not c.attr & 0x200)   # 0x200: right half of a wide character
                out.append((text, line[width - 1].ch not in ("\0", " ")))
            return out
        finally:
            k.CloseHandle(h)
    finally:
        k.FreeConsole()


def reader_main() -> int:
    """stdin: one pid per line; stdout: one JSON line per answer. Ends when the parent goes away."""
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, True)
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    while True:
        line = inp.readline()
        if not line:
            return 0
        try:
            rows = read_console(int(line))
        except (ValueError, OSError):
            rows = None
        out.write(json.dumps(rows).encode("ascii") + b"\n")
        out.flush()


class ConsoleText:
    """Keeps the text of the wanted console fresh in a background thread, so the picture never waits for it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._pid = 0
        self._wanted = 0.0
        self._rows: Optional[list] = None
        self._rows_pid = 0
        self._at = 0.0
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None

    def get(self, pid: int) -> Optional[list]:
        now = time.monotonic()
        with self._lock:
            self._pid, self._wanted = pid, now
            rows = self._rows if self._rows_pid == pid and now - self._at < STALE_S else None
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True, name="console-text")
                self._thread.start()
        self._wake.set()
        return rows

    def _command(self) -> List[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, READER_FLAG]
        return [sys.executable, os.path.abspath(__file__), READER_FLAG]

    def _ask(self, pid: int) -> Optional[list]:
        if self._proc is None or self._proc.poll() is not None:
            self._proc = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self._proc.stdin.write(b"%d\n" % pid)
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise OSError("reader ended")
        return json.loads(line)

    def _run(self) -> None:
        while True:
            with self._lock:
                pid, wanted = self._pid, self._wanted
            if time.monotonic() - wanted > 1.0:            # nobody is looking at a console now
                self._wake.clear()
                self._wake.wait()
                continue
            try:
                rows = self._ask(pid)
            except (OSError, ValueError):                  # it goes down with a console that closes while attached
                self._stop()
                rows = None
                time.sleep(0.5)
            with self._lock:
                self._rows, self._rows_pid = rows, pid
                self._at = time.monotonic() if rows is not None else 0.0
            time.sleep(READ_EVERY_S)

    def _stop(self) -> None:
        p, self._proc = self._proc, None
        if p is not None:
            try:
                p.kill()
            except OSError:
                pass


# --------------------------------------------------------------------------- putting it together (VM-1)
class Views:
    def __init__(self, cap, original, opt: dict) -> None:
        self.cap, self.original, self.opt = cap, original, opt
        self.still, self.console = Still(), ConsoleText()
        self._shown: tuple = (None, b"")
        self._at: Optional[Tuple[int, int]] = None         # VM-7: top left of the visible part

    def frame(self, capturer, device_count: int):
        n = max(1, device_count)
        w, h = self.cap.SCREEN_W, self.cap.SCREEN_H * n    # one column (VM-7)
        cursor = self.cap.get_cursor_pos()
        rested = self.still.rested(cursor, time.monotonic())
        if self.opt["show_console_text"]:
            pid = foreground_console()
            rows = self.console.get(pid) if pid else None
            if rows is not None:
                key = (tuple(last_lines(rows, w // CELL_W, ROWS * n)), n)
                if key != self._shown[0]:
                    self._shown = key, self._row(self.cap._pil_to_rgb565_bytes(draw_text(list(key[0]), w, h)), n)
                time.sleep(0.03)                           # no screen grab to pace this path
                return self._shown[1], w * n, self.cap.SCREEN_H
        idle = self.opt["zoom_idle_seconds"]
        if idle and rested > idle:
            out = self.zoomed(capturer, cursor, n, w, h)
            if out is not None:
                return out
        return self.original(capturer, device_count) if n == 1 else self.column(capturer, cursor, n, w, h)

    def _row(self, buf, n: int) -> bytes:
        return stack_to_row(buf, n, self.cap.SCREEN_W, self.cap.SCREEN_H)

    def column(self, capturer, cursor, n: int, w: int, h: int):
        m = capturer._monitor
        size = int(m["width"]), int(m["height"])
        x, y = cursor[0] - int(m["left"]), cursor[1] - int(m["top"])
        inside = 0 <= x < size[0] and 0 <= y < size[1]
        bw, bh = cover(size, w, h)
        left, top = self._at or ((size[0] - bw) // 2, (size[1] - bh) // 2)
        left, top = (follow(left, x, bw, size[0]), follow(top, y, bh, size[1])) if inside else (min(left, size[0] - bw), min(top, size[1] - bh))
        self._at = left, top
        buf = self._grab(capturer, (left, top, left + bw, top + bh), w, h, Image.BILINEAR)
        if inside:
            self.cap.draw_inverted_crosshair(buf, w, h, (x - left) * w // bw, (y - top) * h // bh)
        return self._row(buf, n), w * n, self.cap.SCREEN_H

    def _grab(self, capturer, box, w: int, h: int, how):
        m = capturer._monitor
        shot = capturer._sct.grab({"left": int(m["left"]) + box[0], "top": int(m["top"]) + box[1], "width": box[2] - box[0], "height": box[3] - box[1]})
        return self.cap._pil_to_rgb565_bytes(Image.frombytes("RGB", (shot.width, shot.height), shot.rgb).resize((w, h), how))

    def zoomed(self, capturer, cursor, n: int, w: int, h: int):
        m = capturer._monitor
        size = int(m["width"]), int(m["height"])
        x, y = cursor[0] - int(m["left"]), cursor[1] - int(m["top"])
        if not (0 <= x < size[0] and 0 <= y < size[1]):
            return None
        zw = self.opt["zoom_width"]
        box = zoom_box((x, y), size, (zw, zw * h // w))
        bw, bh = box[2] - box[0], box[3] - box[1]
        buf = self._grab(capturer, box, w, h, Image.LANCZOS)
        mark_cursor(self.cap, buf, w, h, (x - box[0]) * w // bw, (y - box[1]) * h // bh)
        return self._row(buf, n), w * n, self.cap.SCREEN_H


def install(cap=None, cfg=None) -> Views:
    if cap is None:
        import capture as cap
    if cfg is None:
        try:
            from autostart import load_config

            cfg = load_config()
        except Exception:
            cfg = {}
    views = Views(cap, cap.DesktopCapturer.capture_canvas, options(cfg))

    def capture_canvas(self, device_count: int):
        return views.frame(self, device_count)

    cap.DesktopCapturer.capture_canvas = capture_canvas
    return views


if __name__ == "__main__" and READER_FLAG in sys.argv:
    sys.exit(reader_main())
