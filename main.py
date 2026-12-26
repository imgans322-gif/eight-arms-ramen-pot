#!/usr/bin/env python3
"""Eight Arms, One Ramen Pot.

A focused octopus chef runs a busy ramen counter with all eight arms:
stirring the pot, lifting noodles, flipping gyoza, serving a bowl,
sprinkling spring onions, ringing the bell, checking an order ticket
and keeping a tiny coffee going for itself.

Pure Python standard library. The scene is drawn with a small custom
rasterizer at 2x supersampling and downscaled to a 1024x1024 PNG.
"""

import math
import os
import struct
import zlib

SIZE = 1024
SS = 2                      # supersampling factor
W = SIZE * SS
H = SIZE * SS


# ---------------------------------------------------------------- canvas

_blend_tables = {}


def _blend_table(value, alpha):
    key = (value, alpha)
    table = _blend_tables.get(key)
    if table is None:
        inv = 255 - alpha
        table = bytes((value * alpha + i * inv) // 255 for i in range(256))
        _blend_tables[key] = table
    return table


class Canvas:
    """RGB canvas stored as three bytearray planes (fast span fills)."""

    def __init__(self):
        self.planes = [bytearray(W * H) for _ in range(3)]

    def span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= H:
            return
        if x0 < 0:
            x0 = 0
        if x1 > W:
            x1 = W
        if x1 <= x0:
            return
        base = y * W
        if alpha >= 255:
            n = x1 - x0
            for ch in range(3):
                self.planes[ch][base + x0:base + x1] = bytes((color[ch],)) * n
        elif alpha > 0:
            for ch in range(3):
                seg = bytes(self.planes[ch][base + x0:base + x1])
                self.planes[ch][base + x0:base + x1] = seg.translate(
                    _blend_table(color[ch], alpha))

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, outline=None, ow=6):
        if outline is not None:
            self.ellipse(cx, cy, rx + ow, ry + ow, outline, alpha)
        cxp, cyp = cx * SS, cy * SS
        rxp, ryp = max(1.0, rx * SS), max(1.0, ry * SS)
        y0 = int(cyp - ryp)
        y1 = int(cyp + ryp)
        for y in range(y0, y1 + 1):
            dy = (y + 0.5 - cyp) / ryp
            if dy <= -1.0 or dy >= 1.0:
                continue
            dx = rxp * math.sqrt(1.0 - dy * dy)
            self.span(y, int(cxp - dx), int(cxp + dx), color, alpha)

    def circle(self, cx, cy, r, color, alpha=255, outline=None, ow=6):
        self.ellipse(cx, cy, r, r, color, alpha, outline, ow)

    def poly(self, points, color, alpha=255, outline=None, ow=6):
        if outline is not None:
            self.poly(points, outline, alpha)
            self.path(points + [points[0]], ow * 2, ow * 2, outline, alpha)
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        y0 = max(0, int(min(ys)))
        y1 = min(H - 1, int(max(ys)))
        n = len(pts)
        for y in range(y0, y1 + 1):
            yc = y + 0.5
            nodes = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= yc < yy2) or (yy2 <= yc < yy1):
                    nodes.append(x1 + (yc - yy1) / (yy2 - yy1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, int(nodes[i]), int(nodes[i + 1]), color, alpha)

    def rect(self, x, y, w, h, color, alpha=255, outline=None, ow=6):
        self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                  color, alpha, outline, ow)

    def path(self, points, w0, w1, color, alpha=255, outline=None, ow=6):
        """Thick tapered polyline with round caps, stamped with circles."""
        if outline is not None:
            self.path(points, w0 + ow * 2, w1 + ow * 2, outline, alpha)
        # cumulative lengths for taper + even stamping
        segs = []
        total = 0.0
        for i in range(len(points) - 1):
            dx = points[i + 1][0] - points[i][0]
            dy = points[i + 1][1] - points[i][1]
            ln = math.hypot(dx, dy)
            segs.append(ln)
            total += ln
        if total == 0:
            self.circle(points[0][0], points[0][1], w0 / 2, color, alpha)
            return
        dist = 0.0
        for i, ln in enumerate(segs):
            if ln == 0:
                continue
            x1, y1 = points[i]
            x2, y2 = points[i + 1]
            steps = max(1, int(ln / max(2.0, min(w0, w1) * 0.22)))
            for s in range(steps + 1):
                t = s / steps
                frac = (dist + ln * t) / total
                r = (w0 + (w1 - w0) * frac) / 2
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                            r, color, alpha)
            dist += ln

    def line(self, p1, p2, width, color, alpha=255, outline=None, ow=5):
        self.path([p1, p2], width, width, color, alpha, outline, ow)


# ---------------------------------------------------------------- helpers

def bez(p0, p1, p2, p3, n=28):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        x = u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0]
        y = u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def curve(points, n=22):
    """Catmull-Rom spline through points."""
    if len(points) < 3:
        return list(points)
    ext = [points[0]] + list(points) + [points[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i:i + 4]
        for j in range(n):
            t = j / n
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(points[-1])
    return out


def arc_pts(cx, cy, rx, ry, a0, a1, n=40):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


def lerp_color(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


# ---------------------------------------------------------------- palette

INK = (58, 32, 40)            # warm plum-brown outline
WALL_TOP = (13, 56, 64)       # deep teal
WALL_BOT = (22, 68, 66)       # teal, warmed by the glow
GLOW = (255, 176, 84)
NOREN = (27, 78, 96)
NOREN_D = (20, 60, 76)
CREAM = (255, 243, 219)
LANTERN = (255, 166, 66)
LANTERN_HI = (255, 214, 130)
RED = (214, 48, 49)
CORAL = (255, 122, 102)       # octopus
CORAL_D = (232, 92, 82)
CORAL_L = (255, 168, 148)
CHEEK = (255, 105, 120)
WOOD = (146, 90, 52)
WOOD_D = (104, 60, 34)
WOOD_L = (186, 124, 74)
BROTH = (244, 164, 66)
NOODLE = (255, 222, 150)
STEEL = (84, 96, 108)
STEEL_D = (52, 62, 74)
GOLD = (250, 196, 66)
GREEN = (84, 176, 92)
GREEN_D = (46, 128, 66)
WHITE = (255, 252, 246)
SKIN = (255, 205, 168)
HAIR = (44, 36, 44)


# ---------------------------------------------------------------- pieces

def steam(cv, cx, cy, height=110, width=17, alpha=120, sway=26, phase=0.0):
    pts = []
    steps = 26
    for i in range(steps + 1):
        t = i / steps
        pts.append((cx + math.sin(phase + t * 4.6) * sway * t,
                    cy - height * t))
    cv.path(pts, width, width * 1.9, (255, 246, 232), alpha)


def heart_steam(cv, cx, cy, size=34, alpha=170):
    pts = []
    for i in range(41):
        t = i / 40 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = (13 * math.cos(t) - 5 * math.cos(2 * t)
             - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * size / 16, cy - y * size / 16))
    cv.poly(pts, (255, 214, 220), alpha)


def sparkle(cv, cx, cy, r, color=(255, 226, 140), alpha=255):
    pts = []
    for i in range(8):
        ang = i * math.pi / 4
        rad = r if i % 2 == 0 else r * 0.34
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    cv.poly(pts, color, alpha)


def lantern(cv, cx, cy, rx, ry):
    for i in range(14, 0, -1):                     # halo
        cv.ellipse(cx, cy, rx + i * 8.5, ry + i * 8.5, GLOW, 7)
    cv.line((cx, 0), (cx, cy - ry - 12), 5, INK)
    cv.ellipse(cx, cy, rx, ry, LANTERN, outline=INK, ow=5)
    cv.ellipse(cx, cy, rx * 0.62, ry * 0.8, LANTERN_HI, 150)
    for k in (-0.62, -0.32, 0.0, 0.32, 0.62):      # ribs
        yy = cy + k * ry
        half = rx * math.sqrt(max(0.0, 1 - k * k)) * 0.97
        pts = [(cx - half + 2 * half * i / 20,
                yy + 7 * math.sin(math.pi * i / 20)) for i in range(21)]
        cv.path(pts, 4, 4, (206, 110, 44), 170)
    cv.circle(cx, cy, rx * 0.34, RED, outline=INK, ow=4)
    cv.circle(cx, cy, rx * 0.15, CREAM)
    cv.rect(cx - rx * 0.42, cy - ry - 14, rx * 0.84, 16, INK)
    cv.rect(cx - rx * 0.42, cy + ry - 2, rx * 0.84, 16, INK)
    cv.line((cx, cy + ry + 14), (cx, cy + ry + 44), 5, RED)
    cv.poly([(cx - 9, cy + ry + 44), (cx + 9, cy + ry + 44),
             (cx + 5, cy + ry + 78), (cx - 5, cy + ry + 78)], RED,
            outline=INK, ow=3)


def bowl(cv, cx, cy, rx, body=(38, 84, 110), rim=CREAM, detailed=True):
    """Ramen bowl seen slightly from above; cy is the rim centre."""
    depth = rx * 0.62
    pts = arc_pts(cx, cy, rx, depth, 0, 180, 36)
    cv.poly(pts, body, outline=INK, ow=5)
    cv.path(arc_pts(cx, cy + depth * 0.42, rx * 0.86, depth * 0.55, 15, 165),
            7, 7, rim, 200)
    cv.ellipse(cx - rx * 0.3, cy + depth * 0.62, rx * 0.16, depth * 0.16,
               WHITE, 60)                                     # sheen
    cv.ellipse(cx, cy, rx, rx * 0.34, rim, outline=INK, ow=5)
    cv.ellipse(cx, cy, rx * 0.88, rx * 0.28, BROTH)
    if not detailed:
        return
    for k in range(3):                                        # noodle swirls
        cv.path(arc_pts(cx - rx * 0.34 + k * rx * 0.1, cy + 2,
                        rx * (0.34 - k * 0.09), rx * (0.13 - k * 0.035),
                        0, 300), 6, 6, NOODLE)
    # halved egg
    cv.ellipse(cx + rx * 0.44, cy - rx * 0.05, rx * 0.2, rx * 0.13, WHITE,
               outline=INK, ow=3)
    cv.circle(cx + rx * 0.44, cy - rx * 0.05, rx * 0.09, (255, 178, 44))
    # narutomaki swirl
    cv.circle(cx + rx * 0.08, cy - rx * 0.13, rx * 0.13, WHITE,
              outline=INK, ow=3)
    cv.path(arc_pts(cx + rx * 0.08, cy - rx * 0.13, rx * 0.07, rx * 0.07,
                    0, 330), 5, 5, (244, 114, 158))
    # chashu slice
    cv.ellipse(cx - rx * 0.62, cy - rx * 0.08, rx * 0.17, rx * 0.11,
               (176, 106, 70), outline=INK, ow=3)
    cv.ellipse(cx - rx * 0.62, cy - rx * 0.08, rx * 0.08, rx * 0.05,
               (214, 158, 112))
    for dx, dy in ((-0.15, 0.1), (0.22, 0.12), (0.62, 0.08), (-0.45, 0.14),
                   (0.0, -0.02), (0.35, -0.16)):             # spring onions
        cv.circle(cx + dx * rx, cy + dy * rx, rx * 0.045, GREEN,
                  outline=GREEN_D, ow=2)


def arm(cv, points, r0=34, r1=20, sucker_side=1):
    pts = curve(points)
    cv.path(pts, r0 * 2, r1 * 2, CORAL, outline=INK, ow=6)
    hi = [(x - 7, y - 9) for x, y in pts]                     # top light
    cv.path(hi, r0 * 0.85, r1 * 0.85, CORAL_L, 110)
    # suckers along the underside
    total = sum(math.hypot(pts[i + 1][0] - pts[i][0],
                           pts[i + 1][1] - pts[i][1])
                for i in range(len(pts) - 1))
    acc, next_at = 0.0, total * 0.3
    for i in range(len(pts) - 1):
        seg = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if acc + seg >= next_at and seg > 0:
            dx = (pts[i + 1][0] - pts[i][0]) / seg
            dy = (pts[i + 1][1] - pts[i][1]) / seg
            frac = next_at / total
            r = r0 + (r1 - r0) * frac
            sx = pts[i][0] - dy * sucker_side * r * 0.48
            sy = pts[i][1] + dx * sucker_side * r * 0.48
            cv.circle(sx, sy, r * 0.34, CREAM, outline=CORAL_D, ow=3)
            cv.circle(sx, sy, r * 0.15, CORAL_D)
            next_at += 58
        acc += seg
    return pts[-1]


def tip(cv, x, y, r=19):
    cv.circle(x, y, r, CORAL, outline=INK, ow=5)
    cv.circle(x - r * 0.55, y - r * 0.5, r * 0.52, CORAL, outline=INK, ow=4)
    cv.circle(x + r * 0.5, y - r * 0.62, r * 0.48, CORAL, outline=INK, ow=4)


def sweat_drop(cv, cx, cy, s=26, tilt=0.5):
    pts = []
    for i in range(25):
        t = i / 24 * 2 * math.pi
        x = math.sin(t) * (0.55 + 0.45 * math.cos(t))
        y = -math.cos(t)
        pts.append((cx + (x * math.cos(tilt) - y * math.sin(tilt)) * s,
                    cy + (x * math.sin(tilt) + y * math.cos(tilt)) * s))
    cv.poly(pts, (150, 216, 244), outline=INK, ow=4)
    cv.circle(cx - s * 0.22, cy + s * 0.25, s * 0.16, WHITE, 220)


# ---------------------------------------------------------------- scene

def draw(cv):
    # ---- background wall + warm glow
    for y in range(SIZE):
        c = lerp_color(WALL_TOP, WALL_BOT, (y / SIZE) ** 1.25)
        cv.span(y * SS, 0, W, c)
        cv.span(y * SS + 1, 0, W, c)
    for x in range(64, SIZE, 128):                            # wall panels
        cv.line((x, 96), (x, 706), 4, (0, 0, 0), 46)
    for i in range(44, 0, -1):                                # hero glow
        cv.ellipse(512, 440, 70 + i * 12.5, 62 + i * 11, GLOW, 3)

    # ---- noren curtain
    cv.rect(0, 0, SIZE, 14, WOOD_D)
    panel_w = SIZE / 6
    for i in range(6):
        x = i * panel_w
        cv.rect(x + 5, 14, panel_w - 10, 104,
                NOREN if i % 2 == 0 else NOREN_D, outline=INK, ow=4)
        cv.circle(x + panel_w / 2, 66, 27, CREAM, 235)
        cv.path(arc_pts(x + panel_w / 2, 64, 17, 13, 0, 180), 7, 7, NOREN)
        cv.line((x + panel_w / 2 - 19, 64), (x + panel_w / 2 + 19, 64),
                6, NOREN)
        cv.circle(x + panel_w / 2, 52, 5, RED)

    lantern(cv, 118, 228, 56, 68)
    lantern(cv, 906, 228, 56, 68)

    # ---- clock (rush hour, just past twelve)
    cv.circle(112, 392, 46, CREAM, outline=WOOD_D, ow=8)
    for k in range(12):
        a = math.radians(k * 30)
        r1 = 34 if k % 3 == 0 else 38
        cv.line((112 + r1 * math.sin(a), 392 - r1 * math.cos(a)),
                (112 + 41 * math.sin(a), 392 - 41 * math.cos(a)),
                5 if k % 3 == 0 else 3, INK)
    cv.line((112, 392), (118, 368), 8, INK)                   # hour
    cv.line((112, 392), (140, 384), 6, INK)                   # minute
    cv.line((112, 392), (96, 416), 3, RED)
    cv.circle(112, 392, 6, RED, outline=INK, ow=3)

    # ---- menu plaque (bowl icon + abstract lines, no gibberish text)
    cv.rect(872, 392, 108, 168, WOOD, outline=INK, ow=5)
    cv.rect(884, 404, 84, 144, CREAM)
    cv.path(arc_pts(926, 448, 30, 20, 0, 180), 9, 9, RED)
    cv.line((896, 448), (956, 448), 7, RED)
    cv.path(bez((916, 432), (908, 424), (924, 418), (916, 408), 12), 5, 5, STEEL)
    cv.path(bez((938, 432), (930, 424), (946, 418), (938, 408), 12), 5, 5, STEEL)
    for i, wdt in enumerate((64, 48, 58)):
        cv.line((894, 492 + i * 24), (894 + wdt, 492 + i * 24), 7, WOOD_D)
        cv.circle(956, 492 + i * 24, 6, RED)

    # ---- order-ticket rail, top right
    cv.line((716, 150), (986, 138), 5, INK)
    for tx, ty, rot in ((742, 150, 0.06), (884, 143, -0.05), (946, 141, 0.09)):
        pts = []
        for dx, dy in ((-26, 0), (26, 0), (26, 66), (-26, 66)):
            pts.append((tx + dx * math.cos(rot) - dy * math.sin(rot),
                        ty + dx * math.sin(rot) + dy * math.cos(rot)))
        cv.poly(pts, CREAM, outline=INK, ow=4)
        cv.circle(tx, ty + 2, 7, GOLD, outline=INK, ow=3)
        for i in range(3):
            cv.line((tx - 16, ty + 24 + i * 15), (tx + 12 - i * 5, ty + 24 + i * 15),
                    5, (150, 140, 130))

    # ---- stove block behind counter, left
    cv.rect(48, 652, 318, 58, STEEL_D, outline=INK, ow=5)
    cv.ellipse(205, 664, 118, 17, (30, 34, 40))
    for fx in (130, 180, 230, 280):                           # burner flames
        cv.path(bez((fx - 13, 668), (fx - 6, 644), (fx + 4, 652),
                    (fx + 2, 634), 14), 9, 3, (255, 140, 50), 200)
        cv.path(bez((fx - 6, 668), (fx, 652), (fx + 5, 656), (fx + 2, 646), 12),
                6, 2, (255, 205, 90), 220)

    # ---- octopus body (counter will occlude the bottom)
    cv.ellipse(512, 452, 196, 186, CORAL, outline=INK, ow=7)
    cv.ellipse(512, 610, 172, 108, CORAL)                     # lower body
    for sx, sy, sr in ((408, 322, 15), (462, 288, 11), (586, 292, 13),
                       (640, 330, 10), (512, 272, 9)):        # head spots
        cv.circle(sx, sy, sr, CORAL_L, 170)
    cv.ellipse(512, 560, 118, 92, (255, 196, 168), 150)       # belly light

    # apron + neckerchief
    cv.poly([(428, 548), (596, 548), (628, 716), (396, 716)], CREAM,
            outline=INK, ow=6)
    cv.poly([(478, 540), (546, 540), (512, 606)], RED, outline=INK, ow=5)
    cv.circle(512, 544, 15, RED, outline=INK, ow=4)
    cv.rect(462, 632, 100, 58, (244, 232, 206), outline=INK, ow=4)
    cv.line((462, 652), (562, 652), 5, (206, 190, 160))
    cv.poly([(404, 566), (446, 556), (452, 640), (412, 648)],
            (120, 180, 205), outline=INK, ow=4)               # shoulder towel
    cv.line((414, 580), (448, 572), 6, WHITE, 200)
    cv.line((418, 606), (450, 598), 6, WHITE, 200)
    cv.line((420, 630), (452, 622), 6, WHITE, 200)

    # ---- counter
    cv.poly([(0, 706), (SIZE, 706), (SIZE, 762), (0, 762)], WOOD_L,
            outline=INK, ow=6)                                # top surface
    for i in range(9):                                        # grain
        y = 716 + i * 6
        cv.line((10 + (i * 137) % 300, y), (700 + (i * 211) % 310, y),
                3, WOOD, 130)
    cv.rect(0, 762, SIZE, SIZE - 762, WOOD, outline=INK, ow=6)
    for x in range(86, SIZE, 128):                            # front planks
        cv.line((x, 770), (x, SIZE), 5, WOOD_D, 160)
    cv.rect(0, 762, SIZE, 16, WOOD_D, 120)
    cv.ellipse(512, 726, 470, 26, (255, 190, 110), 42)        # warm sheen

    # ============================================================ ARMS
    # 8 (tiny, for itself): coffee held high, top-left
    arm(cv, [(372, 372), (300, 300), (238, 262), (196, 268)],
        r0=25, r1=14, sucker_side=-1)
    # 2: chopsticks lifting noodles from the pot
    arm(cv, [(348, 452), (314, 402), (316, 352), (340, 320)],
        r0=33, r1=19, sucker_side=1)
    # 1: ladle stirring the big pot
    arm(cv, [(362, 562), (318, 538), (308, 500), (326, 470)],
        r0=34, r1=20, sucker_side=1)
    # 5: flipping gyoza in the pan on the counter
    arm(cv, [(372, 628), (322, 668), (292, 700), (276, 716)],
        r0=33, r1=19, sucker_side=-1)
    # 7: holding up an order ticket, top-right
    arm(cv, [(650, 378), (720, 318), (782, 272), (818, 252)],
        r0=32, r1=18, sucker_side=1)
    # 4: sprinkling spring onions over the serving bowl
    arm(cv, [(664, 452), (724, 428), (766, 452), (772, 492)],
        r0=32, r1=17, sucker_side=-1)
    # 3: serving a finished bowl out to the customers
    arm(cv, [(656, 556), (716, 600), (756, 632), (772, 652)],
        r0=34, r1=20, sucker_side=1)
    # 6: ringing the service bell
    arm(cv, [(630, 636), (656, 672), (670, 696), (672, 708)],
        r0=30, r1=17, sucker_side=1)

    # ---- face (over arm origins, under nothing else)
    # headband tails fluttering right
    cv.poly([(676, 372), (742, 348), (726, 388), (756, 404), (682, 412)],
            WHITE, outline=INK, ow=5)
    band_top = [(512 + 178 * t, 322 + 40 * t * t)
                for t in [i / 12 - 1 for i in range(25)]]
    band = band_top + [(x, y + 50) for x, y in reversed(band_top)]
    cv.poly(band, WHITE, outline=INK, ow=6)
    cv.circle(512, 348, 25, RED, outline=INK, ow=5)
    cv.circle(680, 392, 17, WHITE, outline=INK, ow=5)          # knot

    cv.ellipse(408, 502, 34, 21, CHEEK, 150)                  # cheeks
    cv.ellipse(616, 502, 34, 21, CHEEK, 150)
    for ex, look in ((452, 6), (572, -6)):                    # determined eyes
        cv.ellipse(ex, 456, 37, 44, WHITE, outline=INK, ow=6)
        cv.circle(ex + look, 466, 19, INK)
        cv.circle(ex + look - 6, 458, 7, WHITE)
        cv.circle(ex + look + 7, 474, 4, WHITE, 220)
    cv.path([(406, 402), (452, 416), (496, 430)], 17, 14, INK)   # brows
    cv.path([(618, 402), (572, 416), (528, 430)], 17, 14, INK)
    cv.path(arc_pts(512, 492, 13, 9, 20, 160), 6, 6, CORAL_D)    # nose bump
    cv.ellipse(512, 522, 17, 21, (122, 36, 44), outline=INK, ow=5)
    cv.ellipse(512, 532, 11, 9, (244, 130, 140))              # tongue
    sweat_drop(cv, 724, 330, 27, tilt=0.7)
    sweat_drop(cv, 306, 330, 19, tilt=-0.7)
    cv.line((752, 306), (778, 292), 7, CREAM, 200)            # motion ticks
    cv.line((272, 308), (248, 296), 7, CREAM, 200)

    # ============================================================ PROPS
    # ---- big pot (left), bubbling broth
    cv.ellipse(205, 700, 150, 20, (0, 0, 0), 70)              # shadow
    cv.poly([(78, 566), (332, 566), (316, 676), (94, 676)], STEEL,
            outline=INK, ow=6)
    cv.path(arc_pts(205, 620, 112, 58, 20, 160), 10, 10, STEEL_D, 160)
    cv.ellipse(150, 622, 26, 42, WHITE, 52)                   # sheen
    cv.path(arc_pts(78, 596, 26, 20, 90, 270), 13, 13, STEEL_D,
            outline=INK, ow=4)                                # handles
    cv.path(arc_pts(332, 596, 26, 20, -90, 90), 13, 13, STEEL_D,
            outline=INK, ow=4)
    cv.ellipse(205, 566, 132, 40, STEEL_D, outline=INK, ow=6)
    cv.ellipse(205, 564, 118, 33, BROTH)
    cv.ellipse(205, 560, 92, 24, (250, 190, 92), 170)
    for bx, by, br in ((140, 556, 13), (196, 546, 17), (262, 558, 12),
                       (226, 574, 10), (160, 576, 9), (288, 548, 8)):
        cv.circle(bx, by, br, (255, 214, 130), outline=(214, 140, 60), ow=3)
        cv.circle(bx - br * 0.3, by - br * 0.3, br * 0.32, WHITE, 200)
    for k in range(3):                                        # noodle mound
        cv.path(arc_pts(205, 556, 58 - k * 15, 17 - k * 4, 180, 360),
                7, 7, NOODLE)

    # ladle: handle from hand into broth, cup half-submerged
    cv.line((326, 470), (242, 556), 14, (196, 140, 84), outline=INK, ow=4)
    cv.ellipse(230, 566, 34, 19, STEEL, outline=INK, ow=5)
    cv.ellipse(230, 561, 25, 12, BROTH)
    cv.circle(222, 558, 7, (255, 214, 130))
    cv.ellipse(216, 572, 12, 5, WHITE, 90)  # steel highlight
    tip(cv, 326, 470, 20)

    # chopsticks + lifted noodle arc
    cv.line((352, 306), (292, 404), 9, WOOD_D, outline=INK, ow=3)
    cv.line((366, 320), (314, 412), 9, WOOD_D, outline=INK, ow=3)
    for i in range(9):
        x0 = 290 + i * 3.2
        pts = [(x0 + math.sin(t * 4.4 + i * 0.9) * 5, 408 + t * 142)
               for t in [j / 18 for j in range(19)]]
        cv.path(pts, 6, 6, NOODLE, outline=(214, 164, 84), ow=2)
    cv.ellipse(303, 408, 25, 15, NOODLE, outline=(214, 164, 84), ow=3)
    cv.path(arc_pts(303, 404, 16, 9, 180, 360), 6, 6, (255, 238, 190))
    tip(cv, 342, 320, 19)
    sparkle(cv, 262, 452, 15)
    sparkle(cv, 372, 452, 11, CREAM)

    # tiny coffee cup (arm 8's reward)
    cv.ellipse(196, 292, 34, 9, CREAM, outline=INK, ow=4)     # saucer
    cv.poly([(172, 252), (220, 252), (214, 290), (178, 290)], WHITE,
            outline=INK, ow=5)
    cv.ellipse(196, 252, 24, 8, (96, 56, 34), outline=INK, ow=3)
    cv.path(arc_pts(224, 270, 13, 12, -80, 80), 8, 8, WHITE,
            outline=INK, ow=3)
    cv.circle(196, 272, 8, RED)
    tip(cv, 196, 298, 15)
    steam(cv, 196, 238, height=52, width=9, alpha=130, sway=13)

    # order ticket in hand (arm 7)
    tpts = [(792, 196), (852, 186), (862, 262), (802, 272)]
    cv.poly(tpts, CREAM, outline=INK, ow=5)
    for i in range(3):
        cv.line((806, 220 + i * 17), (844 - i * 7, 214 + i * 17), 6,
                (150, 140, 130))
    cv.circle(842, 250, 11, RED, 210)                          # stamp
    tip(cv, 820, 258, 18)

    # gyoza pan on the counter (arm 5)
    cv.ellipse(154, 748, 108, 18, (0, 0, 0), 70)
    cv.line((238, 732), (284, 724), 17, INK, outline=INK, ow=3)
    cv.ellipse(154, 732, 96, 34, (40, 40, 48), outline=INK, ow=6)
    cv.ellipse(154, 728, 82, 27, (66, 62, 66))
    for gx, gy in ((104, 726), (154, 736), (202, 724), (130, 714), (182, 714)):
        cv.poly(arc_pts(gx, gy, 24, 15, 180, 360, 18) + [(gx + 24, gy)],
                (250, 220, 170), outline=INK, ow=4)
        for k in range(4):
            cv.circle(gx - 15 + k * 10, gy - 13 + abs(k - 1.5) * 3, 5,
                      (226, 178, 116))
    # one gyoza flipping in the air
    cv.path(arc_pts(154, 726, 82, 46, 200, 340), 6, 6, CREAM, 190)
    cv.poly(arc_pts(136, 692, 30, 19, 160, 370, 18) + [(164, 706)],
            (252, 226, 178), outline=INK, ow=4)
    for k in range(4):
        cv.circle(116 + k * 12, 680 + abs(k - 1.5) * 4, 5, (226, 178, 116))
    sparkle(cv, 204, 672, 11)
    tip(cv, 266, 726, 18)
    sparkle(cv, 96, 652, 12)
    steam(cv, 210, 700, height=64, width=11, alpha=100, sway=16, phase=2.0)

    # service bell (arm 6)
    cv.ellipse(674, 746, 54, 11, (0, 0, 0), 70)
    cv.ellipse(674, 740, 48, 12, STEEL_D, outline=INK, ow=4)
    cv.poly(arc_pts(674, 738, 42, 38, 180, 360, 30), GOLD, outline=INK, ow=5)
    cv.ellipse(657, 715, 12, 18, WHITE, 110)
    cv.circle(674, 696, 10, GOLD, outline=INK, ow=4)
    tip(cv, 672, 702, 16)
    for r in (60, 79):                                        # ring arcs
        cv.path(arc_pts(674, 718, r, r * 0.8, -155, -115), 6, 6, CREAM, 190)
        cv.path(arc_pts(674, 718, r, r * 0.8, -65, -25), 6, 6, CREAM, 190)
    sparkle(cv, 742, 676, 13)

    # serving bowl held out (arm 3) + spring-onion rain (arm 4)
    bowl(cv, 772, 606, 88, body=RED)
    tip(cv, 772, 656, 18)
    tip(cv, 772, 492, 17)
    for i in range(18):                                       # falling onions
        fx = 722 + (i * 41) % 104
        fy = 514 + (i * 31) % 72
        cv.circle(fx, fy, 6, GREEN, outline=GREEN_D, ow=2)
        cv.circle(fx, fy, 2.5, CREAM)
    steam(cv, 742, 578, height=74, width=12, alpha=105, sway=17, phase=1.0)
    steam(cv, 806, 578, height=88, width=12, alpha=105, sway=17, phase=3.4)
    sparkle(cv, 884, 560, 15)
    sparkle(cv, 676, 556, 11, CREAM)

    # pot steam (big, behind the noodle lift visually)
    steam(cv, 172, 538, height=88, width=18, alpha=95, sway=24, phase=0.6)
    steam(cv, 262, 536, height=92, width=16, alpha=90, sway=22, phase=2.8)

    # ---- customers' bowls on the counter
    cv.ellipse(330, 752, 78, 13, (0, 0, 0), 65)
    bowl(cv, 330, 724, 72, body=(38, 84, 110))
    cv.ellipse(556, 756, 82, 13, (0, 0, 0), 65)
    bowl(cv, 556, 728, 76, body=(52, 128, 92))
    # salaryman's empty spot: sauce dish + chopsticks ready
    cv.ellipse(856, 744, 40, 13, CREAM, outline=INK, ow=4)
    cv.ellipse(856, 742, 28, 8, (122, 60, 40))
    cv.line((812, 756), (884, 726), 7, WOOD_D, outline=INK, ow=3)
    cv.line((820, 764), (892, 734), 7, WOOD_D, outline=INK, ow=3)

    # ============================================================ CUSTOMERS
    # -- cat (left), paw raised for seconds
    cv.poly([(238, 1024), (252, 934), (408, 934), (422, 1024)],
            (52, 128, 140), outline=INK, ow=6)                # body / sweater
    arm_cat = curve([(398, 962), (448, 900), (462, 838)])
    cv.path(arm_cat, 52, 44, (244, 150, 74), outline=INK, ow=6)
    cv.circle(464, 822, 34, (244, 150, 74), outline=INK, ow=6)
    cv.ellipse(464, 830, 15, 12, (255, 170, 180))             # paw pads
    for px, py in ((440, 802), (458, 794), (478, 796), (492, 808)):
        cv.circle(px, py, 8, (255, 170, 180))
    cv.poly([(262, 872), (252, 786), (330, 838)], (244, 150, 74),
            outline=INK, ow=6)                                # ears
    cv.poly([(398, 872), (408, 786), (330, 838)], (244, 150, 74),
            outline=INK, ow=6)
    cv.poly([(274, 850), (268, 806), (312, 838)], (255, 170, 180))
    cv.poly([(386, 850), (392, 806), (348, 838)], (255, 170, 180))
    cv.circle(330, 902, 88, (244, 150, 74), outline=INK, ow=7)
    for sx in (-44, 0, 44):                                   # tabby stripes
        cv.path([(330 + sx, 822), (330 + sx * 1.12, 862)], 13, 9,
                (206, 106, 44))
    cv.ellipse(330, 958, 52, 30, (255, 196, 150), 160)
    cv.path(arc_pts(330, 936, 96, 40, 25, 155), 26, 26, RED,
            outline=INK, ow=5)                                # scarf

    # -- kid (centre), backwards cap, chopsticks mid-lift
    cv.poly([(462, 1024), (476, 950), (636, 950), (650, 1024)],
            (250, 190, 60), outline=INK, ow=6)
    cv.circle(556, 906, 74, SKIN, outline=INK, ow=7)
    cv.ellipse(556, 884, 76, 58, HAIR)                        # hair
    cv.poly(arc_pts(556, 872, 80, 62, 180, 360, 30), RED, outline=INK, ow=6)
    cv.circle(556, 812, 13, (178, 34, 40), outline=INK, ow=4)
    cv.circle(486, 914, 15, SKIN, outline=INK, ow=4)          # ears
    cv.circle(626, 914, 15, SKIN, outline=INK, ow=4)
    cv.path(curve([(622, 976), (640, 906), (616, 838)]), 44, 36, SKIN,
            outline=INK, ow=6)                                # arm up
    cv.circle(612, 826, 24, SKIN, outline=INK, ow=5)
    cv.line((612, 826), (566, 742), 8, WOOD_D, outline=INK, ow=3)
    cv.line((626, 836), (586, 748), 8, WOOD_D, outline=INK, ow=3)
    for i in range(5):                                        # noodle strand
        x0 = 566 + i * 5
        pts = [(x0 + math.sin(t * 6 + i) * 6, 748 + t * 34)
               for t in [j / 10 for j in range(11)]]
        cv.path(pts, 6, 6, NOODLE, outline=(214, 164, 84), ow=2)

    # -- salaryman (right), tie loosened over his shoulder, waving
    cv.poly([(748, 1024), (762, 934), (950, 934), (964, 1024)],
            (44, 54, 84), outline=INK, ow=6)                  # suit
    cv.line((856, 940), (856, 1024), 5, (30, 38, 62), 170)   # suit back seam
    cv.path(curve([(776, 962), (726, 900), (714, 836)]), 50, 40,
            (44, 54, 84), outline=INK, ow=6)                  # waving arm
    cv.circle(712, 820, 26, SKIN, outline=INK, ow=5)
    for fx in (-16, -5, 6, 17):                               # fingers
        cv.line((712 + fx, 800), (712 + fx * 1.25, 772), 11, SKIN,
                outline=INK, ow=3)
    cv.circle(856, 896, 80, SKIN, outline=INK, ow=7)
    cv.poly(arc_pts(856, 884, 82, 76, 180, 360, 30), HAIR, outline=INK, ow=5)
    cv.ellipse(856, 856, 60, 36, HAIR)
    cv.circle(780, 904, 16, SKIN, outline=INK, ow=4)          # ears
    cv.circle(932, 904, 16, SKIN, outline=INK, ow=4)
    cv.path(curve([(898, 942), (918, 996), (912, 1046)]), 21, 17, RED,
            outline=INK, ow=4)                                # loosened tie
    cv.poly([(900, 1024), (924, 1024), (912, 1058)], RED, outline=INK, ow=4)
    sweat_drop(cv, 756, 856, 17, tilt=-0.6)

    # ---- foreground steam + heart, sparkles, vignette
    steam(cv, 300, 700, height=92, width=13, alpha=100, sway=18, phase=1.8)
    steam(cv, 520, 704, height=84, width=12, alpha=95, sway=16, phase=4.2)
    heart_steam(cv, 498, 622, size=32, alpha=205)
    sparkle(cv, 512, 196, 16)
    sparkle(cv, 196, 470, 12, CREAM)
    sparkle(cv, 936, 640, 13)
    for cx, cy in ((0, 0), (SIZE, 0), (0, SIZE), (SIZE, SIZE)):
        for i in range(6, 0, -1):
            cv.ellipse(cx, cy, i * 74, i * 74, (24, 12, 16), 12)


# ---------------------------------------------------------------- output

def downscale(planes):
    out = []
    for plane in planes:
        rows = []
        for y in range(SIZE):
            r0 = plane[(2 * y) * W:(2 * y) * W + W]
            r1 = plane[(2 * y + 1) * W:(2 * y + 1) * W + W]
            rows.append(bytes((a + b + c + d) >> 2 for a, b, c, d in
                              zip(r0[0::2], r0[1::2], r1[0::2], r1[1::2])))
        out.append(rows)
    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)
        line = bytearray(SIZE * 3)
        line[0::3] = out[0][y]
        line[1::3] = out[1][y]
        line[2::3] = out[2][y]
        raw += line
    return bytes(raw)


def write_png(path, raw):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)


def main():
    cv = Canvas()
    draw(cv)
    raw = downscale(cv.planes)
    if os.path.isdir("/output") and os.access("/output", os.W_OK):
        out = "/output/entry.png"
    else:
        out = os.path.join(os.getcwd(), "entry.png")
    write_png(out, raw)
    print(out)


if __name__ == "__main__":
    main()
