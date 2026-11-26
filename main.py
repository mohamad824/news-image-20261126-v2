#!/usr/bin/env python3
"""news-image-20261126 v2 — MIDNIGHT EDITION.

One-day world news summary as a single 1024x1024 PNG.
Stdlib only. Reads only atlas.png + metrics.json shipped beside this file.
Writes entry.png to $MAKEFUN_OUTPUT_DIR (fallback /output).
"""
import json
import os
import struct
import sys
import zlib

W = 1024
H = 1024

# ---------------------------------------------------------------- palette
NAVY = (13, 27, 46)
NAVY2 = (18, 38, 63)
NAVY3 = (24, 50, 80)
CREAM = (247, 242, 231)
CREAM2 = (238, 230, 211)
PAPER = (247, 242, 231)
INK = (18, 32, 54)
SLATE = (84, 92, 110)
GOLD = (212, 169, 78)
GOLD_LT = (232, 200, 122)
CORAL = (232, 93, 61)
CORAL_DK = (198, 64, 38)
TEAL = (42, 157, 143)
TEAL_DK = (28, 122, 110)
GREEN = (63, 166, 106)
WHITE = (255, 255, 255)
SKY = (120, 170, 210)

BASE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- PNG decode (atlas)
def _unfilter(raw, w, h, bpp, ch):
    stride = w * ch
    out = bytearray(h * stride)
    prev = bytearray(stride)
    pos = 0
    for y in range(h):
        f = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif f == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def read_png_gray(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos = 8
    idat = b""
    width = height = bitdepth = ctype = None
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        typ = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            width, height, bitdepth, ctype, comp, filt, inter = struct.unpack(">IIBBBBB", chunk)
            assert bitdepth == 8 and inter == 0, "unsupported PNG"
            assert ctype in (0, 2, 6), "unsupported colour type"
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
        pos += 12 + ln
    ch = {0: 1, 2: 3, 6: 4}[ctype]
    raw = zlib.decompress(idat)
    px = _unfilter(raw, width, height, ch, ch)
    if ctype == 0:
        return width, height, px
    if ctype == 2:
        gray = bytearray(width * height)
        for i in range(width * height):
            gray[i] = (px[i * 3] * 299 + px[i * 3 + 1] * 587 + px[i * 3 + 2] * 114) // 1000
        return width, height, gray
    gray = bytearray(width * height)
    for i in range(width * height):
        gray[i] = px[i * 4 + 3]
    return width, height, gray


def write_png_rgb(path, w, h, rgb):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 6)

    def chunk(typ, payload):
        c = struct.pack(">I", len(payload)) + typ + payload
        return c + struct.pack(">I", zlib.crc32(typ + payload) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def set(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = color

    def blend(self, x, y, color, alpha):
        """alpha 0..255"""
        if 0 <= x < self.w and 0 <= y < self.h and alpha:
            i = (y * self.w + x) * 3
            inv = 255 - alpha
            self.px[i] = (color[0] * alpha + self.px[i] * inv) // 255
            self.px[i + 1] = (color[1] * alpha + self.px[i + 1] * inv) // 255
            self.px[i + 2] = (color[2] * alpha + self.px[i + 2] * inv) // 255

    def fill(self, color):
        r, g, b = color
        for i in range(0, len(self.px), 3):
            self.px[i], self.px[i + 1], self.px[i + 2] = r, g, b

    def rect(self, x, y, w, h, color):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                i = base + (xx - x0) * 3
                self.px[i], self.px[i + 1], self.px[i + 2] = color

    def hline(self, x, y, w, color, t=1):
        self.rect(x, y, w, t, color)

    def vline(self, x, y, h, color, t=1):
        self.rect(x, y, t, h, color)

    def line(self, x0, y0, x1, y1, color, t=1):
        dx = x1 - x0
        dy = y1 - y0
        n = max(abs(dx), abs(dy), 1)
        r = t // 2
        for i in range(n + 1):
            x = x0 + dx * i // n
            y = y0 + dy * i // n
            self.rect(x - r, y - r, t, t, color)

    def circle(self, cx, cy, r, color):
        for yy in range(cy - r, cy + r + 1):
            dy = yy - cy
            dx = int((r * r - dy * dy) ** 0.5) if abs(dy) <= r else 0
            self.rect(cx - dx, yy, dx * 2 + 1, 1, color)

    def ring(self, cx, cy, r, color, t=2):
        for k in range(t):
            rr = r - k
            for a in range(360):
                import math
                x = cx + int(rr * math.cos(math.radians(a)))
                y = cy + int(rr * math.sin(math.radians(a)))
                self.set(x, y, color)

    def poly(self, pts, color):
        """Scanline fill, even-odd."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0, y1 = max(0, min(ys)), min(self.h - 1, max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x0, yy0 = pts[i]
                x1, yy1 = pts[(i + 1) % n]
                if (yy0 <= y < yy1) or (yy1 <= y < yy0):
                    t = (y - yy0) / (yy1 - yy0)
                    xs.append(x0 + t * (x1 - x0))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                self.rect(int(xs[j]), y, max(1, int(xs[j + 1]) - int(xs[j])), 1, color)

    def tri(self, x0, y0, x1, y1, x2, y2, color):
        self.poly([(x0, y0), (x1, y1), (x2, y2)], color)


# ---------------------------------------------------------------- text (glyph atlas)
class Atlas:
    def __init__(self, base):
        with open(os.path.join(base, "metrics.json")) as f:
            m = json.load(f)
        self.size = m["size"]
        aw, ah, px = read_png_gray(os.path.join(base, "atlas.png"))
        self.aw = aw
        self.px = px
        self.glyphs = {"regular": m["regular"], "bold": m["bold"]}
        self.cache = {}

    def _scaled(self, ch, weight, size):
        key = (ch, weight, size)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        g = self.glyphs[weight][ch]
        scale = size / self.size
        w = max(1, int(round(g["w"] * scale)))
        h = max(1, int(round(g["h"] * scale)))
        bmp = bytearray(w * h)
        if g["w"] and g["h"]:
            sw, sh = g["w"], g["h"]
            for dy in range(h):
                sy0 = dy * sh / h
                sy1 = (dy + 1) * sh / h
                for dx in range(w):
                    sx0 = dx * sw / w
                    sx1 = (dx + 1) * sw / w
                    total = 0
                    cnt = 0
                    ix0 = int(sx0)
                    ix1 = min(sw, int(sx1) + 1)
                    iy0 = int(sy0)
                    iy1 = min(sh, int(sy1) + 1)
                    for sy in range(iy0, iy1):
                        row = (g["y"] + sy) * self.aw + g["x"]
                        for sx in range(ix0, ix1):
                            total += self.px[row + sx]
                            cnt += 1
                    bmp[dy * w + dx] = total // max(1, cnt)
        out = (w, h, int(round(g["bx"] * scale)), int(round(g["top"] * scale)),
               int(round(g["adv"] * scale)), bmp)
        self.cache[key] = out
        return out

    def width(self, text, weight, size):
        tw = 0
        for ch in text:
            g = self.glyphs[weight].get(ch)
            if g is None:
                raise KeyError("char not in atlas: %r" % ch)
            tw += int(round(g["adv"] * size / self.size))
        return tw

    def draw(self, cv, x, y_top, text, weight, size, color):
        """y_top = top of the text box (cap-height top)."""
        baseline = y_top + int(round(0.72 * size))
        cx = x
        for ch in text:
            if ch == " ":
                cx += self._scaled(ch, weight, size)[4]
                continue
            w, h, bx, top, adv, bmp = self._scaled(ch, weight, size)
            ox = cx + bx
            oy = baseline + top
            for dy in range(h):
                row = oy + dy
                if row < 0 or row >= cv.h:
                    continue
                for dx in range(w):
                    a = bmp[dy * w + dx]
                    if a:
                        cv.blend(ox + dx, row, color, a)
            cx += adv
        return cx

    def wrap(self, text, weight, size, max_w):
        lines = []
        for para in text.split("\n"):
            words = para.split(" ")
            cur = ""
            for wd in words:
                trial = (cur + " " + wd).strip()
                if self.width(trial, weight, size) <= max_w or not cur:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = wd
            if cur:
                lines.append(cur)
        return lines


ATLAS = None


def text(cv, x, y, s, weight, size, color):
    return ATLAS.draw(cv, x, y, s, weight, size, color)


def tw(s, weight, size):
    return ATLAS.width(s, weight, size)


def chip(cv, x, y, label, fill, fg):
    """Status chip; returns width."""
    w = tw(label, "bold", 8) + 10
    cv.rect(x, y, w, 13, fill)
    text(cv, x + 5, y + 2, label, "bold", 8, fg)
    return w


# ---------------------------------------------------------------- map data (lat/lon, coarse, authored in-session)
POLYS = [
    # North America
    [(-168, 66), (-160, 58), (-152, 60), (-140, 60), (-135, 57), (-130, 54),
     (-125, 49), (-124, 42), (-120, 34), (-114, 29), (-110, 24), (-105, 20),
     (-97, 16), (-92, 15), (-86, 12), (-83, 9), (-80, 8), (-77, 7), (-80, 10),
     (-83, 15), (-87, 16), (-90, 14), (-91, 19), (-96, 19), (-97, 26),
     (-93, 30), (-89, 30), (-84, 30), (-81, 25), (-80, 32), (-76, 35),
     (-74, 40), (-70, 42), (-68, 45), (-65, 44), (-60, 47), (-55, 47),
     (-60, 52), (-65, 60), (-68, 58), (-75, 62), (-78, 62), (-85, 66),
     (-90, 66), (-95, 69), (-110, 68), (-125, 70), (-140, 70), (-155, 71),
     (-165, 68)],
    # Greenland
    [(-58, 64), (-52, 60), (-43, 60), (-40, 64), (-32, 68), (-22, 70),
     (-20, 74), (-25, 78), (-35, 80), (-50, 80), (-58, 76), (-60, 72)],
    # South America
    [(-77, 7), (-72, 11), (-64, 10), (-60, 8), (-52, 5), (-50, 0), (-44, -3),
     (-35, -8), (-37, -13), (-40, -20), (-48, -27), (-52, -33), (-58, -38),
     (-62, -41), (-65, -45), (-68, -50), (-70, -54), (-74, -52), (-73, -44),
     (-72, -37), (-71, -30), (-70, -20), (-77, -12), (-80, -5), (-81, 0),
     (-80, 5)],
    # Africa
    [(-17, 15), (-16, 20), (-13, 27), (-10, 31), (-6, 35), (0, 36), (10, 37),
     (11, 34), (20, 32), (30, 31), (32, 31), (34, 28), (37, 22), (39, 18),
     (41, 11), (44, 11), (48, 11), (51, 10), (51, 2), (48, -2), (42, -8),
     (40, -15), (36, -20), (32, -26), (28, -33), (20, -35), (17, -32),
     (15, -27), (13, -18), (12, -10), (9, -1), (9, 4), (4, 6), (-8, 5),
     (-13, 8), (-17, 12)],
    # Madagascar
    [(44, -16), (47, -15), (50, -16), (50, -20), (47, -25), (44, -25), (43, -21)],
    # Eurasia (coarse; includes Arabia, India, SE Asia)
    [(-10, 36), (-9, 43), (-2, 44), (-1, 46), (-4, 48), (-1, 50), (2, 51),
     (5, 53), (8, 55), (8, 57), (10, 59), (6, 62), (12, 64), (18, 69),
     (25, 71), (30, 70), (35, 68), (40, 67), (50, 69), (60, 69), (70, 72),
     (75, 73), (80, 73), (90, 75), (100, 76), (110, 74), (120, 73),
     (130, 72), (140, 72), (150, 70), (160, 69), (170, 67), (178, 65),
     (178, 64), (170, 60), (162, 58), (158, 52), (150, 59), (142, 55),
     (140, 50), (138, 46), (135, 43), (132, 43), (128, 38), (127, 35),
     (126, 40), (124, 40), (120, 35), (122, 31), (120, 28), (118, 25),
     (110, 20), (108, 18), (105, 10), (103, 8), (100, 7), (98, 10),
     (94, 16), (92, 21), (89, 22), (86, 20), (82, 17), (80, 13), (77, 8),
     (75, 12), (73, 16), (70, 20), (66, 25), (62, 25), (58, 26), (56, 27),
     (54, 26), (52, 26), (50, 29), (48, 30), (47, 30), (44, 29), (42, 25),
     (43, 20), (43, 15), (45, 12), (48, 14), (52, 15), (55, 17), (58, 20),
     (59, 22), (57, 25), (54, 24), (52, 26), (51, 28), (50, 30), (48, 30),
     (44, 29), (41, 27), (39, 21), (37, 20), (35, 28), (34, 29), (33, 31),
     (30, 36), (27, 37), (23, 36), (22, 37), (19, 40), (16, 38), (12, 44),
     (8, 44), (3, 43), (0, 40), (-2, 37), (-6, 36), (-9, 37)],
    # UK
    [(-5, 50), (-3, 53), (-5, 56), (-3, 58), (-1, 57), (1, 52), (1, 51),
     (-4, 50)],
    # Ireland
    [(-10, 52), (-8, 51), (-6, 52), (-6, 54), (-8, 55), (-10, 54)],
    # Iceland
    [(-22, 64), (-15, 64), (-14, 66), (-20, 66), (-24, 65)],
    # Japan
    [(130, 31), (132, 33), (135, 34), (137, 35), (139, 35), (140, 38),
     (141, 40), (142, 42), (144, 44), (142, 45), (140, 42), (139, 38),
     (136, 35), (133, 34), (130, 33)],
    # Taiwan
    [(120, 22), (121, 23), (122, 25), (121, 25), (120, 24)],
    # Sri Lanka
    [(80, 6), (81, 7), (81, 9), (80, 9), (79, 7)],
    # Philippines
    [(120, 18), (122, 18), (122, 14), (124, 11), (123, 9), (121, 10),
     (120, 13), (119, 16)],
    # Sumatra
    [(95, 5), (98, 3), (101, 0), (104, -3), (106, -6), (104, -5), (101, -2),
     (98, 1), (95, 4)],
    # Borneo
    [(109, 1), (112, 3), (116, 5), (118, 2), (119, -1), (117, -3),
     (114, -4), (111, -3), (109, 0)],
    # Java
    [(106, -6), (110, -7), (114, -8), (113, -8), (109, -7), (105, -7)],
    # New Guinea
    [(131, -1), (136, -2), (141, -3), (146, -6), (150, -9), (147, -9),
     (142, -8), (137, -6), (132, -4)],
    # Australia
    [(113, -22), (114, -30), (115, -35), (118, -35), (124, -33), (129, -32),
     (132, -32), (135, -35), (138, -35), (140, -38), (145, -38), (150, -37),
     (153, -32), (153, -27), (150, -23), (146, -19), (142, -15), (142, -11),
     (137, -12), (135, -15), (132, -12), (130, -13), (126, -14), (122, -17),
     (118, -20), (113, -22)],
    # Tasmania
    [(145, -41), (148, -41), (148, -43), (146, -43), (145, -42)],
    # New Zealand
    [(167, -45), (170, -43), (173, -41), (175, -38), (177, -38), (175, -41),
     (172, -43), (168, -46)],
]
# inland water exclusions (kept empty)
EXCL = [
    [(46, 47), (50, 47), (52, 44), (54, 42), (52, 38), (50, 37), (48, 39),
     (46, 42)],  # Caspian
    [(28, 41), (33, 41), (38, 41), (41, 43), (39, 46), (35, 46), (31, 44),
     (28, 43)],  # Black Sea
    [(-92, 47), (-88, 48), (-84, 46), (-82, 43), (-79, 43), (-76, 44),
     (-79, 46), (-84, 46), (-88, 47)],  # Great Lakes
]


def in_poly(lon, lat, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > lat) != (y1 > lat):
            xi = x0 + (lat - y0) * (x1 - x0) / (y1 - y0)
            if lon < xi:
                inside = not inside
    return inside


def on_land(lon, lat):
    if any(in_poly(lon, lat, p) for p in EXCL):
        return False
    return any(in_poly(lon, lat, p) for p in POLYS)


# pins: (number, name, lat, lon, nudge_dx, nudge_dy)
PINS = [
    (1, "Brussels", 50.85, 4.35, 0, 0),
    (2, "Ras Tanura", 26.64, 50.16, 3, -5),
    (3, "Riyadh", 24.71, 46.68, -2, 7),
    (4, "Hormuz", 26.50, 56.30, 0, 0),
    (5, "Taipei", 25.03, 121.57, 0, 0),
    (6, "Seoul", 37.57, 126.98, -4, 5),
    (7, "Tokyo", 35.68, 139.69, 6, 1),
    (8, "New Delhi", 28.61, 77.21, 0, 0),
    (9, "Kyiv", 50.45, 30.52, 0, 0),
    (10, "Oslo", 59.91, 10.75, 0, 0),
    (11, "Kinshasa", -4.32, 15.31, 0, 0),
    (12, "Accra", 5.60, -0.19, 0, 0),
    (13, "Pyongyang", 39.04, 125.75, 3, -8),
]
PIN_COLORS = [CORAL, TEAL, GOLD]


# ---------------------------------------------------------------- illustrations
def illo_bg(cv, x, y, w, h, color=NAVY2):
    cv.rect(x, y, w, h, color)


def draw_lead1(cv, x, y, w, h):
    """EU summit table with 27 place markers and two opposing blocks."""
    illo_bg(cv, x, y, w, h, NAVY2)
    # two opposing blocks, top
    cv.rect(x + 28, y + 8, 78, 30, GOLD)
    text(cv, x + 34, y + 13, "€1.582tn", "bold", 11, INK)
    text(cv, x + 34, y + 27, "MFF DRAFT", "bold", 7, INK)
    cv.rect(x + w - 106, y + 8, 78, 30, CORAL)
    text(cv, x + w - 100, y + 13, "€45bn", "bold", 11, WHITE)
    text(cv, x + w - 100, y + 27, "UKRAINE", "bold", 7, WHITE)
    # facing arrows between the blocks
    cv.line(x + 112, y + 23, x + w - 112, y + 23, GOLD_LT, 2)
    cv.tri(x + w - 112, y + 18, x + w - 112, y + 28, x + w - 102,
           y + 23, GOLD_LT)
    cv.tri(x + 112, y + 18, x + 112, y + 28, x + 122, y + 23, GOLD_LT)
    # skyline silhouette behind the table
    for bx, bw, bh in [(6, 22, 16), (34, 16, 24), (56, 26, 14), (88, 14, 22),
                       (108, 20, 16), (134, 16, 26), (156, 22, 14),
                       (184, 16, 22), (206, 22, 16), (232, 16, 24),
                       (254, 22, 14), (276, 16, 22)]:
        cv.rect(x + bx, y + h - 18 - bh, bw, bh, NAVY3)
    # long table
    cv.rect(x + 8, y + h - 18, w - 16, 8, (122, 96, 62))
    cv.rect(x + 8, y + h - 10, w - 16, 3, (92, 72, 46))
    # 27 place markers along the table
    cols = [(232, 93, 61), (42, 157, 143), (212, 169, 78), (120, 170, 210),
            (240, 220, 180)]
    for i in range(27):
        mx = x + 14 + i * ((w - 28) // 27)
        cv.rect(mx, y + h - 25, 7, 6, cols[i % len(cols)])


def draw_lead2(cv, x, y, w, h):
    """Gulf oil: refinery + flame, tanker on teal sea, rising gold arrow."""
    illo_bg(cv, x, y, w, h, NAVY2)
    # smoke puffs
    cv.circle(x + 52, y + 20, 11, (120, 130, 145))
    cv.circle(x + 66, y + 14, 9, (140, 148, 160))
    cv.circle(x + 40, y + 14, 7, (140, 148, 160))
    # CLAIM tag on the smoke
    cv.rect(x + 84, y + 10, 44, 13, CORAL)
    text(cv, x + 88, y + 12, "CLAIM", "bold", 8, WHITE)
    # refinery towers
    cv.rect(x + 18, y + 32, 12, 32, (200, 205, 210))
    cv.rect(x + 34, y + 24, 12, 40, (180, 185, 192))
    cv.rect(x + 50, y + 38, 12, 26, (200, 205, 210))
    cv.rect(x + 14, y + 28, 56, 4, (160, 165, 172))
    # flame
    cv.tri(x + 40, y + 8, x + 32, y + 24, x + 48, y + 24, GOLD)
    cv.tri(x + 40, y + 14, x + 35, y + 24, x + 45, y + 24, CORAL)
    # teal sea
    cv.rect(x, y + 64, w, h - 64, TEAL_DK)
    cv.rect(x, y + 64, w, 3, TEAL)
    # tanker
    cv.rect(x + 130, y + 72, 120, 11, (30, 38, 52))
    cv.rect(x + 136, y + 61, 34, 11, (240, 220, 180))
    cv.rect(x + 174, y + 61, 34, 11, (220, 200, 160))
    cv.rect(x + 236, y + 57, 10, 15, (240, 220, 180))
    # rising gold arrow with price (left of the REPORTED chip)
    cv.line(x + 210, y + 58, x + 236, y + 34, GOLD, 4)
    cv.tri(x + 236, y + 40, x + 236, y + 28, x + 244, y + 34, GOLD)
    text(cv, x + 150, y + 4, "$94.61", "bold", 13, GOLD_LT)


def draw_lead3(cv, x, y, w, h):
    """Kyiv night: skyline, lit mall, siren arc, 88/112 shield."""
    illo_bg(cv, x, y, w, h, (10, 20, 38))
    # stars
    for sx, sy in [(20, 10), (60, 18), (120, 8), (180, 14), (240, 8),
                   (280, 16), (300, 30), (90, 26), (150, 20)]:
        cv.rect(x + sx, y + sy, 2, 2, GOLD_LT)
    # siren arcs above the mall roof (bottom halves hidden behind the mall)
    cv.ring(x + 169, y + h - 34, 22, GOLD, 3)
    cv.ring(x + 169, y + h - 34, 15, GOLD, 2)
    # skyline
    for bx, bw, bh in [(8, 24, 20), (38, 18, 30), (62, 26, 22), (94, 16, 32),
                       (116, 22, 20), (200, 20, 26), (226, 26, 20),
                       (258, 18, 28), (282, 22, 18)]:
        cv.rect(x + bx, y + h - bh, bw, bh, NAVY3)
    # lit shopping mall block
    cv.rect(x + 138, y + h - 34, 62, 34, CREAM2)
    cv.rect(x + 138, y + h - 34, 62, 6, CORAL)
    for wx in range(144, 196, 10):
        cv.rect(x + wx, y + h - 24, 6, 8, GOLD)
    for wx in range(144, 196, 10):
        cv.rect(x + wx, y + h - 12, 6, 6, NAVY2)
    # shield with 88/112, top right (clear of the CONFIRMED chip)
    cv.poly([(x + 214, y + 6), (x + 248, y + 6), (x + 248, y + 22),
             (x + 231, y + 32), (x + 214, y + 22)], TEAL)
    text(cv, x + 216, y + 10, "88/112", "bold", 8, WHITE)
    text(cv, x + 206, y + 36, "DRONES DOWNED", "bold", 6, GOLD_LT)


def draw_grid4(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # bank building
    cv.rect(x + 14, y + 14, 62, 8, CREAM2)
    cv.rect(x + 18, y + 22, 6, 16, CREAM2)
    cv.rect(x + 34, y + 22, 6, 16, CREAM2)
    cv.rect(x + 50, y + 22, 6, 16, CREAM2)
    cv.rect(x + 66, y + 22, 6, 16, CREAM2)
    cv.rect(x + 12, y + 38, 66, 4, CREAM2)
    # rising arrow + rate (kept left/below the status chip zone)
    cv.line(x + 84, y + 30, x + 112, y + 8, GOLD, 3)
    cv.tri(x + 112, y + 13, x + 112, y + 3, x + 120, y + 8, GOLD)
    text(cv, x + 118, y + 26, "3.25%", "bold", 11, GOLD_LT)


def draw_grid5(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # skyline
    for bx, bw, bh in [(6, 14, 12), (24, 12, 18), (40, 16, 10), (60, 12, 16),
                       (76, 14, 12), (150, 14, 14), (168, 12, 10)]:
        cv.rect(x + bx, y + h - 6 - bh, bw, bh, NAVY3)
    # five rising arrows (left/centre, clear of the chip zone)
    starts = [(8, 28), (26, 32), (44, 26), (62, 30), (80, 24)]
    for i, (ax, ay) in enumerate(starts):
        col = GREEN if i != 2 else GOLD
        cv.line(x + ax, y + ay + 8, x + ax + 12, y + ay - 4, col, 2)
        cv.tri(x + ax + 12, y + ay - 1, x + ax + 12, y + ay - 8,
               x + ax + 17, y + ay - 4, col)
    text(cv, x + 8, y + 2, "+2.3% KOSPI", "bold", 9, GOLD_LT)


def draw_grid6(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # bar chart: Taiwan 15, China 20, Vietnam 35 (labels inside the bars)
    bars = [(20, 10, TEAL, "15%"), (58, 13, GOLD, "20%"), (96, 20, CORAL, "35%")]
    for bx, bh, col, lab in bars:
        cv.rect(x + bx, y + h - 14 - bh, 26, bh, col)
        text(cv, x + bx + 2, y + h - 14 - bh + 1, lab, "bold", 8, WHITE)
    text(cv, x + 20, y + h - 12, "TW", "bold", 7, GOLD_LT)
    text(cv, x + 58, y + h - 12, "CN", "bold", 7, GOLD_LT)
    text(cv, x + 96, y + h - 12, "VN", "bold", 7, GOLD_LT)
    # PROPOSED stamp (below the status chip zone)
    cv.rect(x + 130, y + 24, 52, 12, CORAL)
    text(cv, x + 133, y + 26, "PROPOSED", "bold", 7, WHITE)


def draw_grid7(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, (16, 24, 44))
    # storm cloud
    cv.circle(x + 40, y + 14, 12, (70, 80, 95))
    cv.circle(x + 58, y + 10, 14, (85, 95, 110))
    cv.circle(x + 78, y + 14, 11, (70, 80, 95))
    cv.rect(x + 28, y + 14, 64, 8, (70, 80, 95))
    # wind streaks
    for wy in (26, 30, 34):
        cv.line(x + 96, y + wy, x + 130, y + wy, SKY, 2)
    # balloon character tethered low (fits inside the band)
    cv.circle(x + 52, y + 26, 12, CORAL)
    cv.circle(x + 47, y + 24, 2, WHITE)
    cv.circle(x + 57, y + 24, 2, WHITE)
    cv.rect(x + 49, y + 28, 6, 2, INK)
    text(cv, x + 120, y + 26, "SAT 28 NOV", "bold", 9, GOLD_LT)


def draw_grid8(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # gold bar
    cv.poly([(x + 16, y + 22), (x + 26, y + 12), (x + 62, y + 12),
             (x + 72, y + 22), (x + 62, y + 32), (x + 26, y + 32)], GOLD)
    cv.rect(x + 30, y + 18, 28, 4, GOLD_LT)
    # falling arrow
    cv.line(x + 78, y + 10, x + 106, y + 28, CORAL, 3)
    cv.tri(x + 106, y + 22, x + 106, y + 34, x + 114, y + 28, CORAL)
    text(cv, x + 76, y + 28, "<$3,500", "bold", 9, CORAL)
    # WATCH tag, bottom right (below the status chip zone)
    cv.rect(x + 128, y + 26, 48, 11, GOLD)
    text(cv, x + 131, y + 28, "WATCH", "bold", 7, INK)


def draw_grid9(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, (20, 18, 28))
    # road
    cv.rect(x, y + h - 10, w, 10, (60, 60, 70))
    cv.rect(x + 8, y + h - 6, 20, 2, GOLD_LT)
    cv.rect(x + 40, y + h - 6, 20, 2, GOLD_LT)
    # tanker truck silhouette
    cv.rect(x + 30, y + 18, 90, 12, (150, 155, 165))
    cv.rect(x + 120, y + 22, 26, 8, (150, 155, 165))
    cv.circle(x + 48, y + 32, 5, INK)
    cv.circle(x + 132, y + 32, 5, INK)
    # flame
    cv.tri(x + 74, y + 2, x + 66, y + 18, x + 82, y + 18, GOLD)
    cv.tri(x + 74, y + 8, x + 69, y + 18, x + 79, y + 18, CORAL)
    # barrier
    cv.rect(x + 156, y + 22, 4, 14, GOLD)
    cv.rect(x + 156, y + 22, 22, 4, GOLD)


def draw_grid10(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # courthouse
    cv.rect(x + 12, y + 10, 52, 5, CREAM2)
    for cx in (16, 28, 40, 52):
        cv.rect(x + cx, y + 15, 5, 16, CREAM2)
    cv.rect(x + 10, y + 31, 56, 4, CREAM2)
    # gavel
    cv.rect(x + 78, y + 8, 26, 6, GOLD)
    cv.line(x + 90, y + 14, x + 102, y + 30, GOLD, 3)
    # document with struck-through line (below the chip zone)
    cv.rect(x + 122, y + 20, 44, 16, CREAM)
    cv.rect(x + 127, y + 24, 34, 2, SLATE)
    cv.line(x + 127, y + 29, x + 161, y + 29, CORAL, 2)
    cv.rect(x + 127, y + 32, 22, 2, SLATE)


def draw_grid11(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # waves
    cv.rect(x, y + 28, w, h - 28, TEAL_DK)
    cv.line(x + 6, y + 32, x + 40, y + 32, TEAL, 2)
    cv.line(x + 120, y + 34, x + 160, y + 34, TEAL, 2)
    # cargo ship (right half)
    cv.rect(x + 70, y + 18, 90, 10, (30, 38, 52))
    for bx, col in [(76, CORAL), (96, GOLD), (116, TEAL), (136, (240, 220, 180))]:
        cv.rect(x + bx, y + 8, 16, 10, col)
    # rising arrow + 4.2% (left, clear of the chip zone)
    text(cv, x + 8, y + 2, "4.2%", "bold", 10, GOLD_LT)
    cv.line(x + 12, y + 32, x + 38, y + 16, GOLD, 3)
    cv.tri(x + 38, y + 20, x + 38, y + 10, x + 44, y + 16, GOLD)


def draw_grid12(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, NAVY2)
    # basket
    cv.poly([(x + 16, y + 16), (x + 56, y + 16), (x + 50, y + 34),
             (x + 22, y + 34)], GOLD)
    cv.line(x + 22, y + 10, x + 50, y + 10, GOLD, 2)
    # price tag
    cv.poly([(x + 62, y + 8), (x + 92, y + 8), (x + 92, y + 22),
             (x + 62, y + 22)], CREAM)
    text(cv, x + 65, y + 10, "3.8%", "bold", 10, CORAL_DK)
    # small chart bars
    for i, bh in enumerate((8, 12, 10, 16)):
        cv.rect(x + 116 + i * 16, y + 34 - bh, 10, bh,
                TEAL if i < 3 else CORAL)


def draw_grid13(cv, x, y, w, h):
    illo_bg(cv, x, y, w, h, (10, 20, 38))
    # missile on launcher
    cv.line(x + 14, y + 32, x + 70, y + 32, (120, 125, 135), 3)
    cv.poly([(x + 30, y + 12), (x + 34, y + 8), (x + 38, y + 12)], CREAM)
    cv.rect(x + 30, y + 12, 8, 16, CREAM)
    cv.rect(x + 30, y + 28, 8, 4, CORAL)
    # warning triangle
    cv.tri(x + 92, y + 10, x + 80, y + 30, x + 104, y + 30, GOLD)
    text(cv, x + 90, y + 20, "!", "bold", 10, INK)
    # closed office door with Swiss cross (below the chip zone)
    cv.rect(x + 128, y + 20, 34, 18, (120, 60, 55))
    cv.rect(x + 139, y + 27, 12, 4, WHITE)
    cv.rect(x + 143, y + 24, 4, 10, WHITE)
    cv.circle(x + 156, y + 30, 2, GOLD_LT)


GRID_ILLOS = [draw_grid4, draw_grid5, draw_grid6, draw_grid7, draw_grid8,
              draw_grid9, draw_grid10, draw_grid11, draw_grid12, draw_grid13]

STATUS_FILL = {"CONFIRMED": TEAL, "REPORTED": GOLD, "CLAIM": CORAL,
               "OFFICIAL": TEAL, "FORECAST": GOLD}
STATUS_FG = {"CONFIRMED": WHITE, "REPORTED": INK, "CLAIM": WHITE,
             "OFFICIAL": WHITE, "FORECAST": INK}


# ---------------------------------------------------------------- content
LEADS = [
    dict(num=1, kicker="BRUSSELS — EU SUMMIT", kcol=CORAL,
         head="EU summit opens; Merz standoff over Ukraine cash",
         body=("Special European Council opens Thu; von der Leyen's €45bn "
               "programme covers two thirds of Ukraine's ~€70bn gap. Merz "
               "ties MFF progress to shared burden; Fico calls it "
               "'classic blackmail'."),
         status="CONFIRMED", source="Consilium · TASS",
         illo=draw_lead1),
    dict(num=2, kicker="GULF — OIL", kcol=TEAL,
         head="Houthi fallout lifts Brent to $94.61",
         body=("Brent settled Wed at $94.61 (+3.5%) after Houthis claimed "
               "drone hits on Ras Tanura refinery and Riyadh; coalition "
               "says 4 drones intercepted, no hit confirmed. OPEC+ meets "
               "Sun 29 Nov."),
         status="REPORTED", source="Reuters",
         illo=draw_lead2),
    dict(num=3, kicker="KYIV — WAR", kcol=CORAL,
         head="Kyiv mall hit by missiles; 4 hurt",
         body=("Russia fired up to 8 ballistic missiles late Wed, striking "
               "a mall and two buildings east of the Dnipro; 4 hurt, 2 "
               "seriously. Ukraine says it hit a Russian air base, "
               "damaging 5 planes."),
         status="CONFIRMED", source="Reuters · Kyiv Independent",
         illo=draw_lead3),
]

GRID = [
    dict(num=4, kicker="SEOUL — BANK OF KOREA", kcol=CORAL,
         head="Bank of Korea hikes to 3.25%",
         body="Rate up 25 bps to 3.25%, highest since Nov 2024; vote 5–2.",
         status="CONFIRMED", source="Reuters"),
    dict(num=5, kicker="ASIA — MARKETS", kcol=TEAL,
         head="Asia markets rebound after rout",
         body="Taiex +2.0%, Kospi +2.3%, Nikkei +1.5%; chips led the comeback.",
         status="CONFIRMED", source="WSJ"),
    dict(num=6, kicker="WASHINGTON — TRADE", kcol=GOLD,
         head="USTR tariff detail: Taiwan 15%, Vietnam 35%",
         body="Proposed: Taiwan 15%, China 20%, Vietnam 35%; not yet in effect.",
         status="CONFIRMED", source="USTR"),
    dict(num=7, kicker="NEW YORK — PARADE", kcol=CORAL,
         head="Macy's 100th parade postponed to Saturday",
         body="100th parade moves to Sat 28 Nov; gusts top 60 mph, balloons grounded.",
         status="CONFIRMED", source="NorthJersey · USA Today"),
    dict(num=8, kicker="GOLD — MARKETS", kcol=TEAL,
         head="Gold slips below $3,500; Nvidia on credit watch",
         body="Gold below $3,500; Nvidia on credit watch, shares −3.9% to $149.30.",
         status="CONFIRMED", source="MarketWatch"),
    dict(num=9, kicker="CAIRO — DISASTER", kcol=CORAL,
         head="Fuel tanker fire kills 31 in Egypt",
         body="31 killed, 21 wounded as a fuel tanker overturns and burns in Giza.",
         status="CONFIRMED", source="Reuters"),
    dict(num=10, kicker="JERUSALEM — TRIAL", kcol=GOLD,
         head="Judges urge dropping gravest Netanyahu charges",
         body="Judges urge dropping gravest charges; Netanyahu wants trial ended.",
         status="REPORTED", source="news wires"),
    dict(num=11, kicker="TOKYO — ECONOMY", kcol=TEAL,
         head="Japan services PPI +4.2%, fastest since 1990",
         body="Services PPI +4.2% y/y, fastest since 1990; ocean freight +120.4%.",
         status="CONFIRMED", source="investingLive"),
    dict(num=12, kicker="CANBERRA — INFLATION", kcol=CORAL,
         head="Australia CPI 3.8% keeps RBA hike on table",
         body="Trimmed mean CPI 3.8% y/y; Dec hold likely, hikes stay on table.",
         status="CONFIRMED", source="investingLive"),
    dict(num=13, kicker="PYONGYANG — NUCLEAR", kcol=GOLD,
         head="Kim orders wider tactical nuclear deployment",
         body="Kim orders wider tactical nuclear deployment; Swiss office shut.",
         status="REPORTED", source="Reuters summary"),
]

WIRES = [
    (14, "Washington — Fed Beige Book: modest growth, price pressure."),
    (15, "Brussels — EU–Balkans summit held; Serbia absent."),
    (16, "Brussels — Costa's €40bn cuts hit competitiveness, defence."),
    (17, "Moscow — Military budget surges; ~500,000 deaths claimed."),
    (18, "Kyiv — Ukraine, Hungary pursue renewed economic cooperation."),
    (19, "Gaza — Israeli strike kills Hamas official (25 Nov)."),
    (20, "Paris — France seeks independence in critical minerals."),
    (21, "London — Britain probes nuclear-test legacy; RAF on alert."),
    (22, "Warsaw — Poland asks NATO to down Russian missiles."),
    (23, "Brasília — Petrobras unveils US$122bn investment strategy."),
    (24, "Caracas — Venezuela reveals US$237.5bn public debt."),
    (25, "San Salvador — El Salvador allocates US$860m debt financing."),
    (26, "Bridgetown — Barbados sets Feb deadline for Caribbean AI plan."),
    (27, "Bogotá — 10 years since peace deal; bomb hurts 23."),
    (28, "Beijing — Pakistani astronaut aboard Tiangong; Shanghai chief falls."),
    (29, "Darmstadt/Tokyo — Joint mission reaches Mercury after 8 years."),
    (30, "Canberra/Honiara — Australia–Solomon Islands security pact."),
    (31, "Hanoi — Vietnam advances sustainable agriculture."),
    (32, "Seoul — South Korea to reinforce its electric vehicle industry."),
    (33, "Addis Ababa — Ethiopia champions healthcare independence."),
    (34, "Cairo — Egypt celebrates gradual Suez Canal revenue recovery."),
    (35, "Tehran — Iran confronts deepening financial hardship."),
    (36, "Space — ESA's Hera to investigate asteroid impact (Didymos)."),
]

STATS = [
    ("$94.61", "BRENT CRUDE", "WED SETTLE, +3.5%", CORAL),
    ("3.25%", "BANK OF KOREA RATE", "HIKE, VOTE 5–2", TEAL),
    ("€45bn", "UKRAINE FUNDING", "2/3 OF €70bn GAP", CORAL),
    ("15%", "TAIWAN TARIFF", "LOWEST TIER; VIETNAM 35%", TEAL),
    ("31", "KILLED IN EGYPT", "TANKER FIRE", CORAL),
    ("4.1%", "KOREA 2027 GROWTH", "FASTEST SINCE 2021", TEAL),
]

TIMELINE = [
    ("19:00 UTC 25 NOV", "Fed Beige Book: modest growth, price pressure."),
    ("20:46 UTC 25 NOV", "Air alert in Kyiv; missiles follow, mall hit, 4 hurt."),
    ("22:00 UTC 25 NOV", "Brent settles $94.61, +3.5% on Gulf fallout."),
    ("01:00 UTC 26 NOV", "Bank of Korea hikes to 3.25%, outlook raised."),
    ("02:00 UTC 26 NOV", "Asia rebounds: Taiex +2.0%, Kospi +2.3%."),
    ("05:00 UTC 26 NOV", "Thanksgiving Day begins; US markets closed."),
]

DATE_CHECK = (
    "Cut-off ~05:00 UTC, Thursday 26 November 2026. NOW INCLUDED: the EU "
    "summit opening with the Merz–Fico budget standoff, Brent at $94.61 "
    "after the Houthi refinery claim, the Kyiv ballistic strike, the Bank "
    "of Korea's hike to 3.25%, Asia's rebound, the full USTR tariff detail, "
    "and the Macy's parade postponement. CORRECTED from the morning "
    "edition: Brent is $94.61 (not $90.47) and China's proposed rate is 20% "
    "(not nearly 45%). LEFT OUT (covered in the 25 Nov editions): the "
    "Kospi −6.16% close, the Nasdaq −0.62% close, US Q3 GDP 4.3% and Oct "
    "core PCE 3.3%, the Shenzhou-24 docking, the Cartagena hostage rescue, "
    "Dell's $132.3bn backlog. STILL TO COME (after press time): EU summit "
    "conclusions (Fri 27 Nov), the OPEC+ meeting (Sun 29 Nov), US markets "
    "reopen Friday."
)

SOURCES_LINE = (
    "Sources: Reuters, WSJ, Consilium (EU), USTR, TASS, Kyiv Independent, "
    "MoneyToday, NorthJersey, MarketWatch. Cut-off ~05:00 UTC, Thursday "
    "26 November 2026."
)


# ---------------------------------------------------------------- build
def build():
    global ATLAS
    ATLAS = Atlas(BASE)
    cv = Canvas(W, H)
    cv.fill(NAVY)
    MX = 24
    CW = W - 2 * MX  # 976

    # ---- top strip
    text(cv, MX, 8, "THE WORLD IN ONE PAGE — MIDNIGHT EDITION", "bold", 11, GOLD)
    right = "36 STORIES · 7 REGIONS · THURSDAY 26 NOVEMBER 2026"
    text(cv, W - MX - tw(right, "bold", 11), 8, right, "bold", 11, CREAM)
    cv.hline(MX, 30, CW, GOLD, 2)

    # ---- masthead
    text(cv, MX, 34, "Thursday 26 November 2026", "bold", 42, CREAM)
    cv.hline(MX, 82, CW, GOLD, 3)

    # ---- sub-deck (3 lines)
    sub = [
        "EU summit opens in Brussels — Merz ties Ukraine cash to shared burden",
        "Brent $94.61 as Houthi fallout spreads — Kyiv mall hit, 4 hurt",
        "Bank of Korea hikes to 3.25% — Taiwan wins lowest 15% tariff tier",
    ]
    y = 90
    for line in sub:
        text(cv, MX, y, line, "regular", 13, CREAM)
        y += 14

    # ---- stats strip (6 cream panels)
    y = 138
    pw, gap = 158, 5
    for i, (num, cap1, cap2, col) in enumerate(STATS):
        px = MX + i * (pw + gap)
        cv.rect(px, y, pw, 48, CREAM)
        cv.rect(px, y, pw, 3, col)
        nx = px + (pw - tw(num, "bold", 22)) // 2
        text(cv, nx, y + 6, num, "bold", 22, col)
        c1x = px + (pw - tw(cap1, "bold", 8)) // 2
        text(cv, c1x, y + 30, cap1, "bold", 8, INK)
        c2x = px + (pw - tw(cap2, "bold", 8)) // 2
        text(cv, c2x, y + 39, cap2, "bold", 8, SLATE)

    # ---- timeline: 2 columns x 3 rows, one line per beat
    y = 192
    text(cv, MX, y, "UTC TIMELINE — OVERNIGHT TO 05:00 UTC", "bold", 11, GOLD)
    y += 16
    cell_w = CW // 2
    for i, (tm, txt) in enumerate(TIMELINE):
        cx = MX + (i % 2) * cell_w
        cy = y + (i // 2) * 13
        text(cv, cx, cy, tm, "bold", 9, GOLD_LT)
        text(cv, cx + tw(tm, "bold", 9) + 5, cy, txt, "regular", 9, CREAM)
    y += 42

    # ---- leads
    y = 251
    text(cv, MX, y, "TOP STORIES", "bold", 11, GOLD)
    cv.hline(MX + tw("TOP STORIES", "bold", 11) + 8, y + 4, CW - tw("TOP STORIES", "bold", 11) - 8, NAVY3, 2)
    y += 14
    lw = 318
    for i, lead in enumerate(LEADS):
        lx = MX + i * (lw + 11)
        ly = y
        lh = 228
        cv.rect(lx, ly, lw, lh, CREAM)
        cv.rect(lx, ly, lw, 3, lead["kcol"])
        # illustration band
        lead["illo"](cv, lx, ly + 3, lw, 84)
        # status chip top-right over illustration
        chip(cv, lx + lw - 8 - (tw(lead["status"], "bold", 8) + 10), ly + 10,
             lead["status"], STATUS_FILL[lead["status"]],
             STATUS_FG[lead["status"]])
        # number badge
        cv.circle(lx + 16, ly + 97, 10, lead["kcol"])
        text(cv, lx + 13, ly + 90, str(lead["num"]), "bold", 11, WHITE)
        text(cv, lx + 32, ly + 90, lead["kicker"], "bold", 10, lead["kcol"])
        # headline (2 lines)
        hl = ATLAS.wrap(lead["head"], "bold", 17, lw - 24)
        hy = ly + 110
        for ln in hl[:2]:
            text(cv, lx + 12, hy, ln, "bold", 17, INK)
            hy += 19
        # body (max 4 lines)
        bl = ATLAS.wrap(lead["body"], "regular", 10, lw - 24)
        by = hy + 4
        for ln in bl[:4]:
            text(cv, lx + 12, by, ln, "regular", 10, INK)
            by += 12
        # source pinned to bottom with clear space
        text(cv, lx + 12, ly + lh - 18, lead["source"], "regular", 9, SLATE)
        text(cv, lx + lw - 12 - tw("— " + lead["status"], "bold", 9),
             ly + lh - 18, "— " + lead["status"], "bold", 9, lead["kcol"])
    y += 228

    # ---- grid
    y += 6
    text(cv, MX, y, "MORE TOP STORIES", "bold", 11, GOLD)
    cv.hline(MX + tw("MORE TOP STORIES", "bold", 11) + 8, y + 4,
             CW - tw("MORE TOP STORIES", "bold", 11) - 8, NAVY3, 2)
    y += 14
    gw, gh = 188, 120
    for row in range(2):
        for col in range(5):
            g = GRID[row * 5 + col]
            gx = MX + col * (gw + 9)
            gy = y + row * (gh + 5)
            cv.rect(gx, gy, gw, gh, CREAM)
            cv.rect(gx, gy, gw, 3, g["kcol"])
            GRID_ILLOS[row * 5 + col](cv, gx, gy + 3, gw, 38)
            chip(cv, gx + gw - 8 - (tw(g["status"], "bold", 8) + 10), gy + 8,
                 g["status"], STATUS_FILL[g["status"]], STATUS_FG[g["status"]])
            text(cv, gx + 8, gy + 45, g["kicker"], "bold", 8, g["kcol"])
            hl = ATLAS.wrap(g["head"], "bold", 13, gw - 16)
            hy = gy + 57
            for ln in hl[:2]:
                text(cv, gx + 8, hy, ln, "bold", 13, INK)
                hy += 14
            bl = ATLAS.wrap(g["body"], "regular", 9, gw - 16)
            by = hy + 2
            for ln in bl[:2]:
                text(cv, gx + 8, by, ln, "regular", 9, INK)
                by += 10
            text(cv, gx + 8, gy + gh - 12, g["source"], "regular", 8, SLATE)
    y += 2 * gh + 5

    # ---- also in + map
    y += 6
    text(cv, MX, y, "ALSO IN — 23 MORE STORIES", "bold", 11, GOLD)
    cv.hline(MX + tw("ALSO IN — 23 MORE STORIES", "bold", 11) + 8, y + 4,
             CW - tw("ALSO IN — 23 MORE STORIES", "bold", 11) - 8, NAVY3, 2)
    y += 14
    row_h = 150
    cv.rect(MX, y, CW, row_h, CREAM)
    # wires columns
    col_w = 296
    for ci in range(2):
        cx = MX + 10 + ci * (col_w + 10)
        wires = WIRES[ci * 12:(ci + 1) * 12] if ci == 0 else WIRES[12:23]
        wy = y + 6
        for num, wtxt in wires:
            line = "%d. %s" % (num, wtxt)
            text(cv, cx, wy, line, "regular", 8, INK)
            wy += 12
    # map panel
    map_x = MX + 10 + 2 * (col_w + 10)
    map_w = MX + CW - map_x - 10
    cv.rect(map_x, y, map_w, row_h, NAVY2)
    text(cv, map_x + 8, y + 4, "WHERE IT HAPPENED", "bold", 10, GOLD)
    draw_h = 76
    draw_x, draw_y = map_x, y + 18
    # dotted land
    step = 4
    for py in range(draw_y, draw_y + draw_h, step):
        lat = 80 - (py - draw_y + step / 2) * (80 + 54) / draw_h
        for px in range(draw_x, draw_x + map_w, step):
            lon = -180 + (px - draw_x + step / 2) * 360 / map_w
            if on_land(lon, lat):
                cv.rect(px, py, 2, 2, CREAM2)
    # pins
    for num, name, lat, lon, ndx, ndy in PINS:
        px = draw_x + int((lon + 180) / 360 * map_w) + ndx
        py = draw_y + int((80 - lat) / (80 + 54) * draw_h) + ndy
        col = PIN_COLORS[(num - 1) % 3]
        cv.circle(px, py, 6, col)
        cv.ring(px, py, 6, WHITE, 1)
        lw_ = tw(str(num), "bold", 8)
        text(cv, px - lw_ // 2, py - 5, str(num), "bold", 8, WHITE)
    # legend: three columns x five rows (fits inside the panel)
    ly = y + 18 + draw_h + 4
    for i, (num, name, _la, _lo, _a, _b) in enumerate(PINS):
        col = i // 5
        lx = map_x + 8 + col * (map_w // 3)
        lyy = ly + (i % 5) * 10
        cv.circle(lx + 4, lyy + 4, 4, PIN_COLORS[(num - 1) % 3])
        text(cv, lx + 12, lyy, "%d %s" % (num, name), "regular", 8, CREAM)
    y += row_h

    # ---- date check
    y += 6
    dc_h = 58
    cv.rect(MX, y, CW, dc_h, CREAM)
    cv.rect(MX, y, CW, 3, GOLD)
    cv.rect(MX, y + dc_h - 3, CW, 3, GOLD)
    cv.rect(MX, y, 3, dc_h, GOLD)
    cv.rect(MX + CW - 3, y, 3, dc_h, GOLD)
    text(cv, MX + 10, y + 4, "DATE CHECK — MIDNIGHT EDITION", "bold", 10, CORAL_DK)
    right = "Cut-off ~05:00 UTC, Thursday 26 November 2026"
    text(cv, MX + CW - 10 - tw(right, "bold", 9), y + 5, right, "bold", 9, SLATE)
    dl = ATLAS.wrap(DATE_CHECK, "regular", 9, CW - 20)
    dy = y + 15
    for ln in dl[:4]:
        text(cv, MX + 10, dy, ln, "regular", 9, INK)
        dy += 11
    y += dc_h

    # ---- sources line
    y += 6
    text(cv, MX, y, SOURCES_LINE, "regular", 9, CREAM)

    # ---- footer (bottom edge of the page)
    cv.rect(0, 1008, W, 16, NAVY2)
    cv.hline(0, 1008, W, GOLD, 2)
    text(cv, MX, 1011, "THE WORLD IN ONE DAY", "bold", 9, CREAM)
    fr = "THURSDAY 26 NOVEMBER 2026 · ONE PAGE"
    text(cv, W - MX - tw(fr, "bold", 9), 1011, fr, "bold", 9, GOLD_LT)

    return cv


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(outdir, exist_ok=True)
    cv = build()
    write_png_rgb(os.path.join(outdir, "entry.png"), W, H, cv.px)


if __name__ == "__main__":
    main()
