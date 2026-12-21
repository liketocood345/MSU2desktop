"""Idle standby for burn-in protection: rotating classic handheld-style mini games (AI demo).

Design manual: docs/待机游戏设计手册.md (SB-1 .. SB-10).
The module/class name stays ``PongStandby`` because burn_in.py imports it (SB-1).
"""

from __future__ import annotations

import json
import math
import os
import random
from typing import Dict, List, Optional, Tuple

from encode import SCREEN_H, SCREEN_W, encode_rgb565_bytes

STANDBY_FPS = 18.0
DEFAULT_GAME_SECONDS = 45.0
ALL_GAMES = ("pong", "crossing", "racing", "blocks", "tank")


def rgb(r: int, g: int, b: int) -> int:
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


WHITE = rgb(255, 255, 255)
GRAY = rgb(70, 70, 70)
DIM = rgb(40, 40, 40)
GREEN = rgb(60, 220, 90)
RED = rgb(230, 60, 50)
YELLOW = rgb(240, 200, 40)
CYAN = rgb(40, 200, 230)
BLUE = rgb(60, 110, 230)
PURPLE = rgb(180, 80, 220)
ORANGE = rgb(240, 130, 30)
BRICK = rgb(150, 70, 30)
CAR_COLORS = (RED, BLUE, YELLOW, PURPLE, ORANGE, CYAN)


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


class Canvas:
    """160x80 RGB565 big-endian frame buffer (same layout as the original pong)."""

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.buf = bytearray(w * h * 2)
        self._blank = bytes(w * h * 2)

    def clear(self) -> None:
        self.buf[:] = self._blank

    def px(self, x: float, y: float, c: int) -> None:
        x = int(math.floor(x))
        y = int(math.floor(y))
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 2
            self.buf[i] = c >> 8
            self.buf[i + 1] = c & 0xFF

    def rect(self, x: float, y: float, w: int, h: int, c: int) -> None:
        x0 = int(math.floor(x))
        y0 = int(math.floor(y))
        x1 = min(self.w, x0 + w)
        y1 = min(self.h, y0 + h)
        x0 = max(0, x0)
        y0 = max(0, y0)
        if x0 >= x1 or y0 >= y1:
            return
        row = bytes((c >> 8, c & 0xFF)) * (x1 - x0)
        n = len(row)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 2
            self.buf[i:i + n] = row

    def disc(self, cx: float, cy: float, r: int, c: int) -> None:
        cx = int(round(cx))
        cy = int(round(cy))
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r + 1:
                    self.px(x, y, c)


def _draw_explosion(cv: Canvas, x: float, y: float, t: int, color: int = ORANGE) -> None:
    """Expanding ring of sparks; t = frames since start."""
    r = 1 + t * 0.6
    for k in range(10):
        a = k * (math.pi * 2 / 10) + t * 0.15
        cv.px(x + math.cos(a) * r, y + math.sin(a) * r, color if k % 2 else YELLOW)
    if t < 4:
        cv.rect(x - 1, y - 1, 3, 3, WHITE)


# --------------------------------------------------------------------------- pong
class _Paddle:
    def __init__(self, x: float, w: int) -> None:
        self.x = x
        self.w = w
        self.aim_off: Optional[float] = None
        self.react = 0
        self.maxv = 1.6

    def cx(self) -> float:
        return self.x + self.w * 0.5


class PongGame:
    PW = 28
    PH = 2
    R = 2

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.top = _Paddle((w - self.PW) * 0.5, self.PW)
        self.bot = _Paddle((w - self.PW) * 0.5, self.PW)
        self.serve(random.choice((-1, 1)))

    def serve(self, direction: int) -> None:
        self.bx = self.w * 0.5
        self.by = self.h * 0.5
        sp = 1.35
        ang = random.uniform(-0.9, 0.9)  # radians from vertical
        self.vx = sp * math.sin(ang)
        self.vy = direction * sp * math.cos(ang)
        self.passed = False
        self.wait = 14
        for p in (self.top, self.bot):
            p.aim_off = None

    def _predict_x(self, plane_y: float) -> float:
        if abs(self.vy) < 1e-6:
            return self.bx
        t = (plane_y - self.by) / self.vy
        lo, hi = float(self.R), float(self.w - 1 - self.R)
        span = hi - lo
        x = self.bx + self.vx * t - lo
        x = x % (2 * span)
        if x > span:
            x = 2 * span - x
        return lo + x

    # ----2026-12-21 板子不再严格跟随球：只在来球时按「预测落点+随机瞄准偏移」追，有限速与反应延迟 SB-2s
    def _drive(self, p: _Paddle, incoming: bool, plane_y: float) -> None:
        if incoming:
            if p.aim_off is None:
                p.react = random.randint(2, 6)
                p.maxv = random.uniform(1.7, 2.5)
                if random.random() < 0.05:
                    # deliberately misjudge: the rally can end (looks human)
                    p.aim_off = random.choice((-1, 1)) * (p.w * 0.5 + random.uniform(4, 10))
                else:
                    p.aim_off = random.uniform(-0.42, 0.42) * p.w
            if p.react > 0:
                p.react -= 1
                return
            target = self._predict_x(plane_y) + p.aim_off
            gain = 0.35
        else:
            p.aim_off = None
            target = self.w * 0.5 + math.sin(self.bx * 0.05) * 10
            gain = 0.05
        dx = target - p.cx()
        p.x += _clamp(dx * gain, -p.maxv, p.maxv)
        p.x = _clamp(p.x, 0.0, float(self.w - p.w))
    # ----2026-12-21 板子不再严格跟随球：只在来球时按「预测落点+随机瞄准偏移」追，有限速与反应延迟 SB-2e

    # ----2026-12-21 碰板时给予一定范围内的随机反射角，并限制角度、轻微加速 SB-3s
    def _bounce(self, p: _Paddle, direction: int) -> None:
        off = _clamp((self.bx - p.cx()) / (p.w * 0.5), -1.0, 1.0)
        ang = off * 0.8 + random.uniform(-math.radians(18), math.radians(18))
        ang = _clamp(ang, -math.radians(60), math.radians(60))
        sp = min(2.6, math.hypot(self.vx, self.vy) * 1.04 + 0.02)
        self.vx = sp * math.sin(ang)
        self.vy = direction * sp * math.cos(ang)
        p.aim_off = None
    # ----2026-12-21 碰板时给予一定范围内的随机反射角，并限制角度、轻微加速 SB-3e

    def step(self) -> None:
        top_plane = float(self.PH + self.R)
        bot_plane = float(self.h - self.PH - self.R - 1)
        self._drive(self.top, self.vy < 0 and self.wait == 0, top_plane)
        self._drive(self.bot, self.vy > 0 and self.wait == 0, bot_plane)
        if self.wait > 0:
            self.wait -= 1
            return
        self.bx += self.vx
        self.by += self.vy
        if self.bx - self.R <= 0:
            self.bx = float(self.R)
            self.vx = abs(self.vx)
        elif self.bx + self.R >= self.w - 1:
            self.bx = float(self.w - 1 - self.R)
            self.vx = -abs(self.vx)
        if not self.passed:
            if self.vy < 0 and self.by <= top_plane:
                p = self.top
                if p.x - self.R <= self.bx <= p.x + p.w + self.R:
                    self.by = top_plane
                    self._bounce(p, 1)
                else:
                    self.passed = True
            elif self.vy > 0 and self.by >= bot_plane:
                p = self.bot
                if p.x - self.R <= self.bx <= p.x + p.w + self.R:
                    self.by = bot_plane
                    self._bounce(p, -1)
                else:
                    self.passed = True
        if self.by < -6:
            self.serve(1)
        elif self.by > self.h + 6:
            self.serve(-1)

    def draw(self, cv: Canvas) -> None:
        cv.rect(self.top.x, 0, self.PW, self.PH, WHITE)
        cv.rect(self.bot.x, self.h - self.PH, self.PW, self.PH, WHITE)
        if self.wait == 0 or (self.wait // 3) % 2 == 0:
            cv.disc(self.bx, self.by, self.R, WHITE)


# --------------------------------------------------------------------------- crossing
class _Lane:
    PERIOD_PAD = 30

    def __init__(self, w: int) -> None:
        self.w = w
        self.period = w + self.PERIOD_PAD
        self.dir = random.choice((-1, 1))
        self.speed = random.uniform(0.35, 1.3)
        self.color = random.choice(CAR_COLORS)
        self.cars: List[Tuple[float, int]] = []
        x = random.uniform(0, 20)
        while x < self.period - 12:
            ln = random.choice((10, 12, 16, 22))
            self.cars.append((x, ln))
            x += ln + random.uniform(22, 55)
        self.offset = 0.0

    def positions(self, ahead: int = 0) -> List[Tuple[float, int]]:
        off = self.offset + self.dir * self.speed * ahead
        out = []
        for base, ln in self.cars:
            x = (base + off) % self.period - self.PERIOD_PAD
            out.append((x, ln))
        return out

    def hits(self, x0: float, x1: float, ahead: int = 0, margin: float = 0.0) -> bool:
        for x, ln in self.positions(ahead):
            if x - margin < x1 and x + ln + margin > x0:
                return True
        return False


class CrossingGame:
    ROW = 8
    FROG = 6

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.rows = h // self.ROW  # 10
        self.safe = {0, self.rows // 2, self.rows - 1}
        self.new_level()

    def new_level(self) -> None:
        self.lanes: Dict[int, _Lane] = {r: _Lane(self.w) for r in range(self.rows) if r not in self.safe}
        for _ in range(random.randint(30, 120)):
            for ln in self.lanes.values():
                ln.offset += ln.dir * ln.speed
        self.restart()

    def restart(self) -> None:
        self.row = self.rows - 1
        self.fx = float(random.randint(8, self.w - 8 - self.FROG))
        self.cool = 6
        self.dead = 0
        self.win = 0
        self.patience = random.randint(4, 20)

    def _row_safe(self, row: int, x: float, ahead_frames: int) -> bool:
        if row in self.safe:
            return True
        lane = self.lanes[row]
        for t in range(0, ahead_frames + 1, 2):
            if lane.hits(x, x + self.FROG, t, margin=2):
                return False
        return True

    def step(self) -> None:
        for ln in self.lanes.values():
            ln.offset += ln.dir * ln.speed
        if self.dead:
            self.dead -= 1
            if self.dead == 0:
                self.restart()
            return
        if self.win:
            self.win -= 1
            if self.win == 0:
                if random.random() < 0.5:
                    self.new_level()
                else:
                    self.restart()
            return
        if self.row in self.lanes and self.lanes[self.row].hits(self.fx, self.fx + self.FROG):
            self.dead = 24
            return
        here_ok = self._row_safe(self.row, self.fx, 6)
        if self.cool > 0 and here_ok:
            self.cool -= 1
            return
        nxt = self.row - 1
        # look further ahead than our own hop cooldown, or we hop into a car (SB-7)
        if self._row_safe(nxt, self.fx, random.randint(8, 12)):
            self.row = nxt
            self.cool = random.randint(2, 5)
            if self.row == 0:
                self.win = 30
            return
        if not here_ok:
            # escape: forward if at least briefly clear, else back, else sidestep
            if self._row_safe(nxt, self.fx, 4):
                self.row = nxt
            elif self.row + 1 < self.rows and self._row_safe(self.row + 1, self.fx, 8):
                self.row += 1
            else:
                for dx in random.sample((-6, 6, -12, 12, -20, 20), 6):
                    nx = _clamp(self.fx + dx, 2, self.w - 2 - self.FROG)
                    if self._row_safe(self.row, nx, 6):
                        self.fx = nx
                        break
            self.cool = 2
            if self.row == 0:
                self.win = 30
            return
        self.patience -= 1
        if self.patience <= 0:
            for dx in random.sample((-6, 6, -12, 12), 4):
                nx = _clamp(self.fx + dx, 2, self.w - 2 - self.FROG)
                if self._row_safe(self.row, nx, 10):
                    self.fx = nx
                    break
            self.patience = random.randint(4, 16)
        self.cool = 1

    def draw(self, cv: Canvas) -> None:
        for r, ln in self.lanes.items():
            y = r * self.ROW + 1
            for x, length in ln.positions():
                cv.rect(x, y, length, self.ROW - 2, ln.color)
                # headlights hint direction
                hx = x + length - 1 if ln.dir > 0 else x
                cv.px(hx, y + 1, WHITE)
                cv.px(hx, y + self.ROW - 4, WHITE)
        y = self.row * self.ROW + 1
        if self.dead:
            _draw_explosion(cv, self.fx + 3, y + 3, 24 - self.dead, RED)
            return
        if self.win and (self.win // 4) % 2:
            return
        f = self.FROG
        cv.rect(self.fx, y, f, f, GREEN)
        cv.px(self.fx + 1, y + 1, WHITE)
        cv.px(self.fx + f - 2, y + 1, WHITE)


# --------------------------------------------------------------------------- racing
class RacingGame:
    CAR_W = 14
    CAR_H = 9
    TOP = 8
    LANE_H = 21

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.lane_y = [self.TOP + i * self.LANE_H + (self.LANE_H - self.CAR_H) // 2 for i in range(3)]
        self.restart()

    def restart(self) -> None:
        self.v = 1.6
        self.px_x = 14.0
        self.lane = 1
        self.py = float(self.lane_y[1])
        self.obs: List[List[float]] = []  # [x, lane]
        self.spawn_in = 40.0
        self.scroll = 0.0
        self.crash = 0
        self.sight = random.uniform(45, 70)

    def _lane_clear(self, lane: int, x0: float, x1: float) -> bool:
        for ox, ol in self.obs:
            if int(ol) == lane and ox < x1 and ox + self.CAR_W > x0:
                return False
        return True

    def step(self) -> None:
        if self.crash:
            self.crash -= 1
            if self.crash == 0:
                self.restart()
            return
        self.v = min(4.0, self.v + 0.002)
        self.scroll += self.v
        for o in self.obs:
            o[0] -= self.v
        self.obs = [o for o in self.obs if o[0] > -self.CAR_W - 2]
        self.spawn_in -= self.v
        if self.spawn_in <= 0:
            lanes = random.sample(range(3), random.choice((1, 1, 2)))
            for ln in lanes:
                self.obs.append([float(self.w + random.randint(0, 6)), float(ln)])
            self.spawn_in = random.uniform(38, 80)
        # AI: look ahead in the lane we are in / heading to
        reach = self.px_x + self.sight + self.v * 6
        if not self._lane_clear(self.lane, self.px_x - 2, reach):
            choices = [ln for ln in (self.lane - 1, self.lane + 1) if 0 <= ln < 3]
            random.shuffle(choices)
            for ln in choices:
                if self._lane_clear(ln, self.px_x - self.CAR_W, reach):
                    self.lane = ln
                    break
        elif random.random() < 0.004:
            ln = self.lane + random.choice((-1, 1))
            if 0 <= ln < 3 and self._lane_clear(ln, self.px_x - self.CAR_W, reach + 30):
                self.lane = ln
        if random.random() < 0.01:
            self.sight = random.uniform(30, 75)
        ty = self.lane_y[self.lane]
        self.py += _clamp(ty - self.py, -2.2, 2.2)
        for ox, ol in self.obs:
            oy = self.lane_y[int(ol)]
            if ox < self.px_x + self.CAR_W and ox + self.CAR_W > self.px_x and \
                    oy < self.py + self.CAR_H and oy + self.CAR_H > self.py:
                self.crash = 30
                return

    def _car(self, cv: Canvas, x: float, y: float, body: int, facing: int) -> None:
        cv.rect(x + 2, y, self.CAR_W - 4, self.CAR_H, body)
        cv.rect(x, y, 3, 2, DIM if body != CYAN else GRAY)
        cv.rect(x + self.CAR_W - 3, y, 3, 2, GRAY)
        cv.rect(x, y + self.CAR_H - 2, 3, 2, GRAY)
        cv.rect(x + self.CAR_W - 3, y + self.CAR_H - 2, 3, 2, GRAY)
        wx = x + (self.CAR_W - 5 if facing > 0 else 2)
        cv.rect(wx, y + 2, 2, self.CAR_H - 4, WHITE)

    def draw(self, cv: Canvas) -> None:
        off = int(self.scroll) % 14
        for x in range(-off, self.w, 14):
            cv.rect(x, self.TOP - 3, 8, 1, GRAY)
            cv.rect(x, self.TOP + 3 * self.LANE_H + 2, 8, 1, GRAY)
            for i in (1, 2):
                cv.rect(x + 3, self.TOP + i * self.LANE_H - 1, 4, 1, DIM)
        for ox, ol in self.obs:
            self._car(cv, ox, self.lane_y[int(ol)], RED, -1)
        if self.crash:
            _draw_explosion(cv, self.px_x + self.CAR_W / 2, self.py + self.CAR_H / 2, 30 - self.crash)
            if self.crash > 15 and (self.crash // 3) % 2:
                self._car(cv, self.px_x, self.py, CYAN, 1)
        else:
            self._car(cv, self.px_x, self.py, CYAN, 1)


# --------------------------------------------------------------------------- blocks
_SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(0, 0), (1, 0), (0, 1), (1, 1)],
    "T": [(0, 1), (1, 1), (2, 1), (1, 0)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}
_SHAPE_COLORS = {"I": CYAN, "O": YELLOW, "T": PURPLE, "S": GREEN, "Z": RED, "J": BLUE, "L": ORANGE}


def _rotations(cells: List[Tuple[int, int]]) -> List[Tuple[Tuple[int, int], ...]]:
    out: List[Tuple[Tuple[int, int], ...]] = []
    cur = cells
    for _ in range(4):
        mx = min(x for x, _ in cur)
        my = min(y for _, y in cur)
        norm = tuple(sorted((x - mx, y - my) for x, y in cur))
        if norm not in out:
            out.append(norm)
        cur = [(y, -x) for x, y in cur]
    return out


_ROTS = {k: _rotations(v) for k, v in _SHAPES.items()}


class BlocksGame:
    COLS = 10
    ROWS = 20
    CELL = 4

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.ox = random.randint(20, w - self.COLS * self.CELL - 20)
        self.cell = min(self.CELL, h // self.ROWS)
        self.new_board()

    def new_board(self) -> None:
        self.board: List[List[int]] = [[0] * self.COLS for _ in range(self.ROWS)]
        self.flash_rows: List[int] = []
        self.flash = 0
        self.over = 0
        self.bag: List[str] = []
        self.spawn()

    def _fits(self, cells, x: int, y: int) -> bool:
        for cx, cy in cells:
            bx, by = x + cx, y + cy
            if bx < 0 or bx >= self.COLS or by >= self.ROWS:
                return False
            if by >= 0 and self.board[by][bx]:
                return False
        return True

    def _drop_y(self, cells, x: int) -> int:
        y = 0
        if not self._fits(cells, x, y):
            return -1
        while self._fits(cells, x, y + 1):
            y += 1
        return y

    def _score(self, cells, x: int, y: int) -> float:
        b = [row[:] for row in self.board]
        for cx, cy in cells:
            b[y + cy][x + cx] = 1
        lines = sum(1 for row in b if all(row))
        b = [row for row in b if not all(row)]
        b = [[0] * self.COLS for _ in range(lines)] + b
        heights = []
        holes = 0
        for c in range(self.COLS):
            hgt = 0
            seen = False
            for r in range(self.ROWS):
                if b[r][c]:
                    if not seen:
                        hgt = self.ROWS - r
                        seen = True
                elif seen:
                    holes += 1
            heights.append(hgt)
        bump = sum(abs(heights[i] - heights[i + 1]) for i in range(self.COLS - 1))
        return (-0.51 * sum(heights) + 0.76 * lines - 0.36 * holes - 0.18 * bump
                + random.uniform(0, 0.25))

    def spawn(self) -> None:
        if not self.bag:
            self.bag = list(_SHAPES)
            random.shuffle(self.bag)
        self.kind = self.bag.pop()
        self.rots = _ROTS[self.kind]
        self.rot = 0
        self.x = 3
        self.y = 0
        self.tick = 0
        if not self._fits(self.rots[0], self.x, self.y):
            self.over = 40
            return
        best = None
        for ri, cells in enumerate(self.rots):
            for x in range(-3, self.COLS):
                y = self._drop_y(cells, x)
                if y < 0:
                    continue
                s = self._score(cells, x, y)
                if best is None or s > best[0]:
                    best = (s, ri, x)
        if best is None:
            self.target_rot, self.target_x = 0, self.x
        else:
            _, self.target_rot, self.target_x = best

    def _lock(self) -> None:
        color = _SHAPE_COLORS[self.kind]
        for cx, cy in self.rots[self.rot]:
            if 0 <= self.y + cy < self.ROWS:
                self.board[self.y + cy][self.x + cx] = color
        self.flash_rows = [r for r in range(self.ROWS) if all(self.board[r])]
        if self.flash_rows:
            self.flash = 10
        else:
            self.spawn()

    def step(self) -> None:
        if self.over:
            self.over -= 1
            if self.over == 0:
                self.new_board()
            return
        if self.flash:
            self.flash -= 1
            if self.flash == 0:
                keep = [row for i, row in enumerate(self.board) if i not in self.flash_rows]
                self.board = [[0] * self.COLS for _ in range(self.ROWS - len(keep))] + keep
                self.flash_rows = []
                self.spawn()
            return
        self.tick += 1
        aligned = self.rot == self.target_rot and self.x == self.target_x
        if not aligned and self.tick % 2 == 0:
            if self.rot != self.target_rot:
                nr = (self.rot + 1) % len(self.rots)
                if self._fits(self.rots[nr], self.x, self.y):
                    self.rot = nr
                elif self._fits(self.rots[nr], self.x - 1, self.y):
                    self.rot, self.x = nr, self.x - 1
                else:
                    self.target_rot = self.rot
            elif self.x != self.target_x:
                dx = 1 if self.target_x > self.x else -1
                if self._fits(self.rots[self.rot], self.x + dx, self.y):
                    self.x += dx
                else:
                    self.target_x = self.x
        gravity = 1 if aligned else 5
        if self.tick % gravity == 0:
            if self._fits(self.rots[self.rot], self.x, self.y + 1):
                self.y += 1
            else:
                self._lock()

    def draw(self, cv: Canvas) -> None:
        c = self.cell
        oy = self.h - self.ROWS * c
        ww = self.COLS * c
        cv.rect(self.ox - 2, oy, 1, self.ROWS * c, DIM)
        cv.rect(self.ox + ww + 1, oy, 1, self.ROWS * c, DIM)
        for r in range(self.ROWS):
            blink = r in self.flash_rows and (self.flash // 2) % 2 == 0
            for col in range(self.COLS):
                v = self.board[r][col]
                if v:
                    if self.over and (self.over // 3) % 2:
                        v = GRAY
                    cv.rect(self.ox + col * c, oy + r * c, c - 1, c - 1, WHITE if blink else v)
        if not self.flash and not self.over:
            color = _SHAPE_COLORS[self.kind]
            for cx, cy in self.rots[self.rot]:
                y = self.y + cy
                if y >= 0:
                    cv.rect(self.ox + (self.x + cx) * c, oy + y * c, c - 1, c - 1, color)


# --------------------------------------------------------------------------- tank
_DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))


class _Tank:
    S = 7

    def __init__(self, x: int, y: int, d: int, player: bool) -> None:
        self.x = x
        self.y = y
        self.d = d
        self.player = player
        self.bullet: Optional[List[float]] = None
        self.turn_in = random.randint(10, 40)
        self.cool = 0


class TankGame:
    T = 4  # brick tile size in px

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self.gw = w // self.T
        self.gh = h // self.T
        self.new_map()

    def new_map(self) -> None:
        self.bricks = [[False] * self.gw for _ in range(self.gh)]
        keep_out = [(0, 0, self.gw, 3), (self.gw // 2 - 4, self.gh - 4, 8, 4)]
        for _ in range(random.randint(16, 26)):
            bw, bh = random.choice(((2, 2), (4, 1), (1, 4), (2, 4), (4, 2)))
            gx = random.randint(1, self.gw - bw - 1)
            gy = random.randint(3, self.gh - bh - 1)
            bad = any(gx < kx + kw and gx + bw > kx and gy < ky + kh and gy + bh > ky
                      for kx, ky, kw, kh in keep_out)
            if bad:
                continue
            for yy in range(gy, gy + bh):
                for xx in range(gx, gx + bw):
                    self.bricks[yy][xx] = True
        self.player: Optional[_Tank] = None
        self.enemies: List[_Tank] = []
        self.booms: List[List[float]] = []
        self.p_respawn = 1
        self.e_respawn = 10
        self.frame = 0

    # geometry ---------------------------------------------------------------
    def _blocked(self, x: int, y: int, s: int, me: Optional[_Tank]) -> bool:
        if x < 0 or y < 0 or x + s > self.w or y + s > self.h:
            return True
        for gy in range(y // self.T, (y + s - 1) // self.T + 1):
            for gx in range(x // self.T, (x + s - 1) // self.T + 1):
                if self.bricks[gy][gx]:
                    return True
        for t in self._tanks():
            if t is not me and x < t.x + t.S and x + s > t.x and y < t.y + t.S and y + s > t.y:
                return True
        return False

    def _tanks(self) -> List[_Tank]:
        return ([self.player] if self.player else []) + self.enemies

    def _move(self, t: _Tank) -> bool:
        dx, dy = _DIRS[t.d]
        nx, ny = t.x + dx, t.y + dy
        if self._blocked(nx, ny, t.S, t):
            return False
        t.x, t.y = nx, ny
        return True

    def _fire(self, t: _Tank) -> None:
        if t.bullet is not None or t.cool > 0:
            return
        dx, dy = _DIRS[t.d]
        cx = t.x + t.S // 2 + dx * (t.S // 2 + 1)
        cy = t.y + t.S // 2 + dy * (t.S // 2 + 1)
        t.bullet = [float(cx), float(cy), dx, dy]
        t.cool = 10 if t.player else 22

    def _spawn_player(self) -> None:
        x = self.w // 2 - 3
        y = self.h - _Tank.S - 1
        if not self._blocked(x, y, _Tank.S, None):
            self.player = _Tank(x, y, 0, True)

    def _spawn_enemy(self) -> None:
        for _ in range(4):
            x = random.choice((2, self.w // 2 - 3, self.w - _Tank.S - 2, self.w // 4, 3 * self.w // 4))
            if not self._blocked(x, 1, _Tank.S, None):
                self.enemies.append(_Tank(x, 1, 2, False))
                return

    # ai -----------------------------------------------------------------------
    def _player_ai(self, p: _Tank) -> None:
        if not self.enemies:
            return
        pcx, pcy = p.x + 3, p.y + 3
        tgt = min(self.enemies, key=lambda e: abs(e.x - p.x) + abs(e.y - p.y))
        dx, dy = tgt.x + 3 - pcx, tgt.y + 3 - pcy
        if abs(dx) <= 2 or abs(dy) <= 2:
            want = (1 if dx > 0 else 3) if abs(dy) <= 2 else (2 if dy > 0 else 0)
            p.d = want
            self._fire(p)
            return
        p.turn_in -= 1
        if p.turn_in <= 0:
            p.turn_in = random.randint(6, 20)
            if abs(dx) < abs(dy) or random.random() < 0.3:
                p.d = 1 if dx > 0 else 3
            else:
                p.d = 2 if dy > 0 else 0
        if not self._move(p):
            if random.random() < 0.5:
                self._fire(p)  # shoot through bricks
            else:
                p.d = random.randrange(4)

    def _enemy_ai(self, e: _Tank) -> None:
        p = self.player
        if p and (abs(e.x - p.x) <= 2 or abs(e.y - p.y) <= 2) and random.random() < 0.08:
            if abs(e.x - p.x) <= 2:
                e.d = 2 if p.y > e.y else 0
            else:
                e.d = 1 if p.x > e.x else 3
            self._fire(e)
        if self.frame % 2:
            return
        e.turn_in -= 1
        if e.turn_in <= 0 or not self._move(e):
            e.turn_in = random.randint(12, 50)
            e.d = random.choice((0, 1, 2, 2, 3))  # bias downward toward player side
        if random.random() < 0.025:
            self._fire(e)

    # bullets ----------------------------------------------------------------
    def _bullets(self) -> None:
        for t in list(self._tanks()):
            if t.cool > 0:
                t.cool -= 1
            b = t.bullet
            if b is None:
                continue
            for _ in range(3):
                b[0] += b[2]
                b[1] += b[3]
                x, y = int(b[0]), int(b[1])
                if x < 0 or y < 0 or x >= self.w or y >= self.h:
                    t.bullet = None
                    break
                gx, gy = x // self.T, y // self.T
                if self.bricks[gy][gx]:
                    self.bricks[gy][gx] = False
                    # widen hit perpendicular to travel, like classic brick games
                    if b[2] == 0:
                        for nx in (gx - 1, gx + 1):
                            if 0 <= nx < self.gw and random.random() < 0.6:
                                self.bricks[gy][nx] = False
                    else:
                        for ny in (gy - 1, gy + 1):
                            if 0 <= ny < self.gh and random.random() < 0.6:
                                self.bricks[ny][gx] = False
                    t.bullet = None
                    break
                hit = None
                for o in self._tanks():
                    if o.player != t.player and o.x <= x < o.x + o.S and o.y <= y < o.y + o.S:
                        hit = o
                        break
                if hit is not None:
                    t.bullet = None
                    self.booms.append([hit.x + 3.0, hit.y + 3.0, 0])
                    if hit.player:
                        self.player = None
                        self.p_respawn = 45
                    else:
                        self.enemies.remove(hit)
                        self.e_respawn = random.randint(20, 60)
                    break

    def step(self) -> None:
        self.frame += 1
        if self.player is None:
            self.p_respawn -= 1
            if self.p_respawn <= 0:
                self._spawn_player()
        if len(self.enemies) < 3:
            self.e_respawn -= 1
            if self.e_respawn <= 0:
                self._spawn_enemy()
                self.e_respawn = random.randint(30, 80)
        if self.player:
            self._player_ai(self.player)
        for e in list(self.enemies):
            self._enemy_ai(e)
        self._bullets()
        for bm in self.booms:
            bm[2] += 1
        self.booms = [bm for bm in self.booms if bm[2] < 18]
        # map got too empty: rebuild for variety
        if self.frame % 180 == 0 and sum(map(sum, self.bricks)) < 15:
            self.new_map()

    def _draw_tank(self, cv: Canvas, t: _Tank) -> None:
        body = GREEN if t.player else RED
        track = rgb(30, 110, 45) if t.player else rgb(120, 30, 25)
        s = t.S
        if t.d in (0, 2):
            cv.rect(t.x, t.y, 2, s, track)
            cv.rect(t.x + s - 2, t.y, 2, s, track)
            cv.rect(t.x + 2, t.y + 1, s - 4, s - 2, body)
        else:
            cv.rect(t.x, t.y, s, 2, track)
            cv.rect(t.x, t.y + s - 2, s, 2, track)
            cv.rect(t.x + 1, t.y + 2, s - 2, s - 4, body)
        dx, dy = _DIRS[t.d]
        cx, cy = t.x + 3, t.y + 3
        for k in range(4):
            cv.px(cx + dx * k, cy + dy * k, WHITE)

    def draw(self, cv: Canvas) -> None:
        T = self.T
        for gy in range(self.gh):
            row = self.bricks[gy]
            for gx in range(self.gw):
                if row[gx]:
                    cv.rect(gx * T, gy * T, T - 1, T - 1, BRICK)
        for t in self._tanks():
            self._draw_tank(cv, t)
            if t.bullet is not None:
                cv.rect(t.bullet[0], t.bullet[1], 2, 2, WHITE if t.player else YELLOW)
        for x, y, f in self.booms:
            _draw_explosion(cv, x, y, int(f))


_GAME_TYPES = {
    "pong": PongGame,
    "crossing": CrossingGame,
    "racing": RacingGame,
    "blocks": BlocksGame,
    "tank": TankGame,
}


def _load_config() -> Tuple[List[str], float]:
    games = list(ALL_GAMES)
    seconds = DEFAULT_GAME_SECONDS
    try:
        path = os.path.join(os.environ.get("LOCALAPPDATA", ""), "MSU2_DesktopMirror", "config.json")
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        g = cfg.get("standby_games")
        if isinstance(g, list):
            g = [str(x).lower() for x in g if str(x).lower() in _GAME_TYPES]
            if g:
                games = g
        s = cfg.get("standby_game_seconds")
        if isinstance(s, (int, float)) and s > 0:
            seconds = float(_clamp(s, 5, 3600))
    except Exception:
        pass
    return games, seconds


class PongStandby:
    """
    160x80 black field standby. Rotates AI-played mini games (SB-4).
    Public API unchanged: reset(), step(), render_rgb565(), next_payload().
    """

    def __init__(self, width: int = SCREEN_W, height: int = SCREEN_H) -> None:
        self.w = width
        self.h = height
        self.cv = Canvas(width, height)
        self.games, seconds = _load_config()
        self.round_frames = max(1, int(seconds * STANDBY_FPS))
        self.name: Optional[str] = None
        self.game = None
        self.reset()

    def _pick(self) -> str:
        choices = [g for g in self.games if g != self.name] or self.games
        return random.choice(choices)

    def switch(self, name: Optional[str] = None) -> None:
        self.name = name if name in _GAME_TYPES else self._pick()
        self.game = _GAME_TYPES[self.name](self.w, self.h)
        self.frames = 0
        self.gap = 6  # short black pause between games

    def reset(self) -> None:
        self.switch()

    def step(self) -> None:
        if self.gap > 0:
            self.gap -= 1
            return
        self.frames += 1
        if self.frames >= self.round_frames and len(self.games) > 1:
            self.switch()
            return
        self.game.step()

    def render_rgb565(self) -> bytes:
        self.cv.clear()
        if self.gap == 0:
            self.game.draw(self.cv)
        return bytes(self.cv.buf)

    def next_payload(self) -> bytes:
        self.step()
        return encode_rgb565_bytes(self.render_rgb565(), self.w, self.h)


def demo_frame_stats() -> Tuple[int, int]:
    """Debug: lit pixel count and encoded payload size of one frame."""
    g = PongStandby()
    for _ in range(10):
        g.step()
    raw = g.render_rgb565()
    lit = sum(1 for i in range(0, len(raw), 2) if raw[i] or raw[i + 1])
    payload = encode_rgb565_bytes(raw)
    return lit, len(payload)
