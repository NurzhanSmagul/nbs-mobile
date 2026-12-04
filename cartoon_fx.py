# -*- coding: utf-8 -*-
"""cartoon_fx.py - NBS PREMIUM v4.7, агент C: реквизит, инфографика, эффекты, цветовой грейд.

Публичный API (контракт):
    PROP_KINDS, draw_prop(kind, opt, size_px, t=0.0) -> RGBA   (size_px = высота холста)
    FX_KINDS,   draw_fx(kind, t, params, size=(720,1280)) -> RGBA (полный кадр)
    GRADES,     grade(img, name, amount=1.0, vignette=True) -> RGB
Дополнительно: PROP_ALIASES, PROP_DEFAULT_OPT, nearest_prop(), nearest_fx(), nearest_grade().

Стиль: плоские 2D-спрайты, сливовая обводка #241726 (толще снизу), лёгкая
светотень полосой, без бликов в глазах. Python 3.8+, только PIL + numpy + stdlib.
Все размеры внутри реквизита - в «единицах дизайна» (1000 = высота холста).
"""
import os
import sys
import math
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------- палитра
PLUM = (36, 23, 38)
CREAM = (250, 238, 214)
WHITE = (255, 252, 246)
ORANGE = (255, 150, 52)
YELLOW = (255, 214, 92)
GOLD = (255, 196, 70)
PINK = (238, 132, 172)
BLUE = (64, 88, 206)
SKY = (120, 190, 255)
GREEN = (84, 204, 120)
RED = (232, 72, 72)
STEEL = (166, 174, 192)
WOOD = (214, 160, 100)
LAV = (150, 140, 235)


def hx(s):
    if isinstance(s, (tuple, list)):
        return tuple(int(v) for v in s[:3])
    s = str(s).lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def col(v, default):
    if v is None:
        return default
    try:
        return hx(v)
    except Exception:
        return default


def mixc(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def dark(c, k=0.62):
    """тень: темнее и чуть фиолетовее"""
    return mixc(tuple(int(v * k) for v in c), (70, 40, 110), 0.14)


def light(c, k=0.35):
    return mixc(c, (255, 250, 238), k)


def clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def sstep(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


# ----------------------------------------------------------------- шрифты
_FONTFILE = None
_fcache = {}


def _fontfile():
    global _FONTFILE
    if _FONTFILE is not None:
        return _FONTFILE
    cands = [os.path.join(HERE, "fonts", "DejaVuSans-Bold.ttf"),
             os.path.join(HERE, "DejaVuSans-Bold.ttf"),
             "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
             "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
             "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"]
    for p in cands:
        if os.path.exists(p):
            _FONTFILE = p
            return p
    _FONTFILE = ""
    return ""


def _font(sz):
    sz = max(6, int(sz))
    f = _fcache.get(sz)
    if f is None:
        p = _fontfile()
        try:
            f = ImageFont.truetype(p, sz) if p else ImageFont.load_default()
        except Exception:
            f = ImageFont.load_default()
        if len(_fcache) > 80:
            _fcache.clear()
        _fcache[sz] = f
    return f


# ----------------------------------------------------------------- геометрия
def ell_pts(cx, cy, rx, ry, rot=0.0, n=56):
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def rr_pts(x0, y0, x1, y1, r, n=7):
    r = max(0.0, min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    pts = []
    for (cx, cy, a0) in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def rot_pts(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in pts]


def star_pts(cx, cy, R, n=5, inner=0.45, rot=-90.0):
    pts = []
    for i in range(n * 2):
        r = R if i % 2 == 0 else R * inner
        a = math.radians(rot + 180.0 * i / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def bez(p0, p1, p2, p3=None, n=16):
    out = []
    for i in range(n + 1):
        u = i / float(n)
        if p3 is None:
            x = (1 - u) ** 2 * p0[0] + 2 * (1 - u) * u * p1[0] + u * u * p2[0]
            y = (1 - u) ** 2 * p0[1] + 2 * (1 - u) * u * p1[1] + u * u * p2[1]
        else:
            x = (1 - u) ** 3 * p0[0] + 3 * (1 - u) ** 2 * u * p1[0] + 3 * (1 - u) * u * u * p2[0] + u ** 3 * p3[0]
            y = (1 - u) ** 3 * p0[1] + 3 * (1 - u) ** 2 * u * p1[1] + 3 * (1 - u) * u * u * p2[1] + u ** 3 * p3[1]
        out.append((x, y))
    return out


def drop_pts(cx, cy, r, ang=0.0, n=20):
    """капля: остриём вверх (ang=0), центр круга (cx,cy)"""
    pts = [(0.0, -2.4 * r)]
    for i in range(n + 1):
        a = math.radians(-58 + 296.0 * i / n)
        pts.append((r * math.sin(a + math.pi) * -1 if False else r * math.cos(a + math.radians(0)), r * math.sin(a)))
    # собираем честно: дуга снизу + остриё
    pts = [(0.0, -2.4 * r)]
    for i in range(n + 1):
        a = math.radians(-32 + 244.0 * i / n)   # от правого верха вокруг низа к левому верху
        pts.append((r * math.cos(a), r * math.sin(a)))
    return [(cx + x * math.cos(math.radians(ang)) - y * math.sin(math.radians(ang)),
             cy + x * math.sin(math.radians(ang)) + y * math.cos(math.radians(ang))) for x, y in pts]


# ----------------------------------------------------------------- холст реквизита
class Cv(object):
    """Холст в единицах дизайна: высота = 1000, ширина = w_units."""

    def __init__(self, w_units, h_px, ss=2):
        self.ss = ss
        self.H = int(round(h_px)) * ss
        self.k = self.H / 1000.0
        self.W = max(ss, int(round(w_units * self.k / ss)) * ss)
        self.im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.ow = 7.0

    # -- вспомогательное
    def P(self, pts):
        k = self.k
        return [(x * k, y * k) for x, y in pts]

    def sub(self):
        c = Cv.__new__(Cv)
        c.ss, c.H, c.k, c.W = self.ss, self.H, self.k, self.W
        c.im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        c.d = ImageDraw.Draw(c.im)
        c.ow = self.ow
        return c

    def mask(self, pts):
        m = Image.new("L", self.im.size, 0)
        ImageDraw.Draw(m).polygon(self.P(pts), fill=255)
        return m

    def clip_paste(self, sub, mask):
        a = ImageChops.multiply(sub.im.getchannel("A"), mask)
        im = sub.im.copy()
        im.putalpha(a)
        self.im.alpha_composite(im)

    def _shade(self, P, fill, amt=0.55):
        xs = [p[0] for p in P]
        ys = [p[1] for p in P]
        x0, y0, x1, y1 = int(min(xs)) - 3, int(min(ys)) - 3, int(max(xs)) + 4, int(max(ys)) + 4
        bw, bh = x1 - x0, y1 - y0
        if min(bw, bh) < 10 * self.ss:
            return
        m = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(m).polygon([(x - x0, y - y0) for x, y in P], fill=255)
        o = max(2, int(min(bw, bh) * 0.085))
        sh = ImageChops.subtract(m, ImageChops.offset(m, -o, -o))
        hl = ImageChops.subtract(m, ImageChops.offset(m, o, o))
        sh = sh.point(lambda v: int(v * amt))
        hl = hl.point(lambda v: int(v * 0.30))
        self.im.paste(Image.new("RGBA", (bw, bh), dark(fill) + (255,)), (x0, y0), sh)
        self.im.paste(Image.new("RGBA", (bw, bh), light(fill, 0.55) + (255,)), (x0, y0), hl)

    # -- примитивы
    def poly(self, pts, fill, ow=None, shade=True, ink=PLUM):
        ow = self.ow if ow is None else ow
        P = self.P(pts)
        w = ow * self.k
        if ow > 0:
            Pb = [(x, y + w * 0.55) for x, y in P]
            self.d.line(Pb + [Pb[0]], fill=ink + (255,), width=max(1, int(2 * w)), joint="curve")
            self.d.polygon(Pb, fill=ink + (255,))
            self.d.line(P + [P[0]], fill=ink + (255,), width=max(1, int(2 * w)), joint="curve")
        self.d.polygon(P, fill=fill + (255,))
        if shade:
            self._shade(P, fill)

    def ell(self, cx, cy, rx, ry, fill, rot=0.0, ow=None, shade=True, ink=PLUM):
        self.poly(ell_pts(cx, cy, rx, ry, rot), fill, ow, shade, ink)

    def rrect(self, x0, y0, x1, y1, r, fill, ow=None, shade=True, ink=PLUM):
        self.poly(rr_pts(x0, y0, x1, y1, r), fill, ow, shade, ink)

    def line(self, pts, w, fill, ink=None, caps=True):
        """полилиния толщиной w (ед.), с обводкой ink (цвет) толщиной self.ow"""
        P = self.P(pts)
        k = self.k
        if ink is not None:
            wi = (w + 2 * self.ow) * k
            self.d.line(P, fill=ink + (255,), width=max(1, int(wi)), joint="curve")
            if caps:
                for (x, y) in (P[0], P[-1]):
                    self.d.ellipse([x - wi / 2, y - wi / 2, x + wi / 2, y + wi / 2], fill=ink + (255,))
        wc = max(1, int(w * k))
        self.d.line(P, fill=fill + (255,), width=wc, joint="curve")
        if caps:
            for (x, y) in (P[0], P[-1]):
                self.d.ellipse([x - wc / 2, y - wc / 2, x + wc / 2, y + wc / 2], fill=fill + (255,))

    def dot(self, x, y, r, fill):
        k = self.k
        self.d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=fill + (255,))

    def text(self, x, y, s, size, fill, anchor="mm", ink=None, sw=0):
        f = _font(size * self.k)
        kw = {}
        if ink is not None and sw > 0:
            kw = {"stroke_width": max(1, int(sw * self.k)), "stroke_fill": ink + (255,)}
        try:
            self.d.text((x * self.k, y * self.k), s, font=f, fill=fill + (255,), anchor=anchor, **kw)
        except Exception:
            self.d.text((x * self.k, y * self.k), s, font=f, fill=fill + (255,))

    def glow(self, cx, cy, r, color, strength=0.8, power=2.0):
        k = self.k
        R = int(r * k)
        if R < 2:
            return
        x0, y0 = int(cx * k) - R, int(cy * k) - R
        yy, xx = np.mgrid[0:2 * R, 0:2 * R].astype(np.float32)
        d = np.sqrt((xx - R) ** 2 + (yy - R) ** 2) / float(R)
        a = np.clip(1 - d, 0, 1) ** power * strength
        arr = np.zeros((2 * R, 2 * R, 4), np.uint8)
        arr[..., 0], arr[..., 1], arr[..., 2] = color
        arr[..., 3] = (a * 255).astype(np.uint8)
        g = Image.fromarray(arr, "RGBA")
        layer = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        layer.paste(g, (x0, y0))
        self.im = Image.alpha_composite(layer, self.im) if False else self.im
        # glow подкладываем ПОД уже нарисованное
        base = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        base.alpha_composite(layer)
        base.alpha_composite(self.im)
        self.im = base
        self.d = ImageDraw.Draw(self.im)

    def out(self):
        im = self.im
        if self.ss > 1:
            im = im.reduce(self.ss)
        return im


def _hand(c, cx, cy, ang, length, width, fill, tail=0.14):
    """стрелка часов: ang в градусах от 12 по часовой"""
    a = math.radians(ang)
    ux, uy = math.sin(a), -math.cos(a)
    nx, ny = -uy, ux
    pts = [(cx - ux * length * tail + nx * width * 0.5, cy - uy * length * tail + ny * width * 0.5),
           (cx + ux * length + nx * width * 0.18, cy + uy * length + ny * width * 0.18),
           (cx + ux * length - nx * width * 0.18, cy + uy * length - ny * width * 0.18),
           (cx - ux * length * tail - nx * width * 0.5, cy - uy * length * tail - ny * width * 0.5)]
    c.poly(pts, fill, ow=4.5, shade=False)


def _parse_time(s, default=(8, 0)):
    try:
        h, m = str(s).split(":")[:2]
        return int(h) % 24, int(m) % 60
    except Exception:
        return default


def _blink_at(t, seed=0.0, period=3.1):
    """0 открыт .. 1 закрыт, моргание 4 кадра (30fps)"""
    ph = (t + seed) % period
    fr = ph * 30.0
    if fr < 1:
        return 0.5
    if fr < 3:
        return 1.0
    if fr < 4:
        return 0.5
    return 0.0


def _rotate_expand(im, deg):
    if abs(deg) < 0.05:
        return im
    return im.rotate(deg, resample=Image.BICUBIC, expand=True)


# ======================================================================
#                            РЕКВИЗИТ
# ======================================================================
def _toggle_draw(c, cx, cy, w, h, k, on_col=GREEN, off_col=(150, 152, 176)):
    track = mixc(off_col, on_col, k)
    c.rrect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, h / 2, track, ow=6)
    r = h / 2 - h * 0.1
    kx = lerp(cx - w / 2 + h / 2, cx + w / 2 - h / 2, k)
    c.ell(kx, cy, r, r, WHITE, ow=5)


def _ui_icon_plane(c, cx, cy, s, fill=WHITE):
    pts = [(cx - s, cy + s * 0.1), (cx + s, cy - s * 0.75), (cx + s * 0.25, cy + s * 0.8), (cx - s * 0.05, cy + s * 0.2)]
    c.poly(pts, fill, ow=3, shade=False)


def _p_phone(o, size, t):
    glow_c = o.get("glow")
    ss = 2 if size <= 1000 else 1
    c = Cv(520, size, ss)
    scr = str(o.get("screen", "blank"))
    gcol = col(glow_c, None) if glow_c else None
    if gcol is None:
        gcol = {"nightshift_on": (255, 176, 90), "send": (110, 170, 255), "notification": (120, 180, 255),
                "feed": (130, 150, 255), "display": (150, 190, 255), "settings": (170, 190, 255)}.get(scr)
    if gcol is not None:
        c.glow(260, 500, 520, gcol, 0.55 if glow_c else 0.32, 2.2)
    # корпус
    body = rr_pts(30, 16, 490, 984, 78)
    c.poly(body, (58, 54, 86), ow=8, shade=True)
    c.poly(rr_pts(44, 30, 476, 970, 68), (30, 28, 48), ow=0, shade=False)
    S = (58, 62, 462, 938)
    smask = c.mask(rr_pts(S[0], S[1], S[2], S[3], 48))
    s = c.sub()
    W0, Y0, W1, Y1 = S
    sx = lambda u: lerp(W0, W1, u)
    if scr == "feed":
        s.d.rectangle([0, 0, s.W, s.H], fill=(24, 24, 50, 255))
        off = (t * float(o.get("scroll", 0.0)) * 120.0) % 420 if o.get("scroll") else 0
        for i in range(3):
            y = 130 + i * 420 - off
            s.rrect(sx(.05), y, sx(.95), y + 330, 26, [(255, 150, 120), (140, 120, 255), (90, 200, 220)][i % 3], ow=0, shade=False)
            s.poly([(sx(.43), y + 110), (sx(.43), y + 230), (sx(.58), y + 170)], WHITE, ow=0, shade=False)
            s.rrect(sx(.05), y + 350, sx(.55), y + 366, 8, (140, 140, 190), ow=0, shade=False)
            s.ell(sx(.88), y + 358, 14, 14, (255, 100, 130), ow=0, shade=False)
        s.rrect(W0, Y0, W1, Y0 + 62, 0, (40, 40, 82), ow=0, shade=False)
        s.ell(sx(.1), Y0 + 31, 18, 18, (255, 150, 120), ow=0, shade=False)
        s.rrect(sx(.2), Y0 + 25, sx(.6), Y0 + 38, 6, (200, 200, 240), ow=0, shade=False)
    elif scr == "settings":
        s.d.rectangle([0, 0, s.W, s.H], fill=(238, 236, 248, 255))
        s.rrect(W0, Y0, W1, Y0 + 110, 0, (252, 252, 255), ow=0, shade=False)
        s.rrect(sx(.1), Y0 + 44, sx(.5), Y0 + 62, 9, (60, 60, 100), ow=0, shade=False)
        cols = [(255, 140, 70), (90, 150, 255), (110, 200, 130), (200, 120, 230), (255, 100, 120), (255, 200, 70)]
        for i in range(6):
            y = Y0 + 150 + i * 118
            s.rrect(sx(.06), y, sx(.94), y + 94, 20, (252, 252, 255), ow=0, shade=False)
            s.rrect(sx(.1), y + 18, sx(.1) + 58, y + 76, 14, cols[i], ow=0, shade=False)
            s.rrect(sx(.28), y + 34, sx(.28) + 150 - (i % 3) * 18, y + 52, 8, (90, 90, 130), ow=0, shade=False)
            s.line([(sx(.86), y + 34), (sx(.89), y + 47), (sx(.86), y + 60)], 7, (190, 190, 210))
    elif scr == "display":
        s.d.rectangle([0, 0, s.W, s.H], fill=(236, 240, 252, 255))
        s.rrect(sx(.1), Y0 + 50, sx(.55), Y0 + 70, 10, (50, 60, 110), ow=0, shade=False)
        s.rrect(sx(.06), Y0 + 130, sx(.94), Y0 + 330, 28, (252, 252, 255), ow=0, shade=False)
        s.ell(sx(.14), Y0 + 230, 26, 26, (255, 190, 60), ow=0, shade=False)
        s.rrect(sx(.28), Y0 + 224, sx(.86), Y0 + 238, 7, (200, 205, 230), ow=0, shade=False)
        s.rrect(sx(.28), Y0 + 224, sx(.66), Y0 + 238, 7, (90, 140, 255), ow=0, shade=False)
        s.ell(sx(.66), Y0 + 231, 22, 22, WHITE, ow=3, shade=False)
        for i in range(3):
            y = Y0 + 370 + i * 130
            s.rrect(sx(.06), y, sx(.94), y + 104, 22, (252, 252, 255), ow=0, shade=False)
            s.rrect(sx(.12), y + 38, sx(.12) + 170, y + 56, 8, (90, 90, 130), ow=0, shade=False)
            if i == 1:
                _toggle_draw(s, sx(.78), y + 52, 90, 52, 0.0, GREEN)
            else:
                s.line([(sx(.86), y + 40), (sx(.89), y + 52), (sx(.86), y + 64)], 7, (190, 190, 210))
    elif scr in ("nightshift_off", "nightshift_on"):
        on = scr.endswith("_on")
        s.d.rectangle([0, 0, s.W, s.H], fill=((255, 226, 176, 255) if on else (226, 234, 252, 255)))
        mc = (255, 160, 60) if on else (110, 130, 230)
        s.ell(sx(.5), Y0 + 250, 120, 120, (255, 238, 205) if on else (248, 250, 255), ow=0, shade=False)
        pts = []
        s.ell(sx(.5) + 40, Y0 + 230, 105, 105, (255, 226, 176) if on else (226, 234, 252), ow=0, shade=False)
        s.ell(sx(.5) - 20, Y0 + 255, 86, 86, mc, ow=0, shade=False)
        s.ell(sx(.5) + 30, Y0 + 238, 78, 78, (255, 226, 176) if on else (226, 234, 252), ow=0, shade=False)
        s.rrect(sx(.1), Y0 + 440, sx(.9), Y0 + 560, 30, (255, 250, 240) if on else (252, 252, 255), ow=0, shade=False)
        s.rrect(sx(.16), Y0 + 490, sx(.16) + 170, Y0 + 508, 8, (110, 90, 90) if on else (90, 100, 140), ow=0, shade=False)
        _toggle_draw(s, sx(.78), Y0 + 500, 100, 58, 1.0 if on else 0.0, (255, 150, 50) if on else GREEN)
        # шкала тёплости
        s.rrect(sx(.1), Y0 + 650, sx(.9), Y0 + 676, 13, (150, 190, 255), ow=0, shade=False)
        if on:
            s.rrect(sx(.1), Y0 + 650, sx(.9), Y0 + 676, 13, (255, 160, 70), ow=0, shade=False)
        s.ell(sx(.72 if on else .3), Y0 + 663, 24, 24, WHITE, ow=3, shade=False)
    elif scr == "notification":
        s.d.rectangle([0, 0, s.W, s.H], fill=(20, 22, 46, 255))
        s.text(sx(.5), Y0 + 190, str(o.get("clock", "23:47")), 120, (240, 244, 255))
        slide = sstep(t / 0.4) if o.get("animate") else 1.0
        y = Y0 + 340 - (1 - slide) * 300
        s.rrect(sx(.06), y, sx(.94), y + 170, 32, (244, 246, 252), ow=0, shade=False)
        s.rrect(sx(.1), y + 30, sx(.1) + 100, y + 130, 22, (80, 190, 120), ow=0, shade=False)
        s.rrect(sx(.1) + 26, y + 56, sx(.1) + 74, y + 100, 10, WHITE, ow=0, shade=False)
        s.rrect(sx(.1) + 130, y + 44, sx(.1) + 280, y + 66, 9, (50, 52, 92), ow=0, shade=False)
        s.rrect(sx(.1) + 130, y + 84, sx(.1) + 250, y + 102, 8, (150, 152, 190), ow=0, shade=False)
        s.ell(sx(.92), y + 8, 24, 24, RED, ow=0, shade=False)
    elif scr == "send":
        s.d.rectangle([0, 0, s.W, s.H], fill=(70, 120, 235, 255))
        s.rrect(W0, Y0 + 520, W1, Y1, 0, (60, 108, 220), ow=0, shade=False)
        _ui_icon_plane(s, sx(.5), Y0 + 330, 120, WHITE)
        s.ell(sx(.5), Y0 + 640, 56, 56, GREEN, ow=0, shade=False)
        s.line([(sx(.5) - 24, Y0 + 640), (sx(.5) - 6, Y0 + 660), (sx(.5) + 28, Y0 + 620)], 12, WHITE)
        s.rrect(sx(.25), Y0 + 740, sx(.75), Y0 + 758, 9, (170, 200, 255), ow=0, shade=False)
    else:  # blank
        s.d.rectangle([0, 0, s.W, s.H], fill=(18, 20, 38, 255))
        s.poly([(W0, Y0 + 80), (W0 + 150, Y0), (W0 + 260, Y0), (W0, Y0 + 400)], (30, 34, 62), ow=0, shade=False)
    c.clip_paste(s, smask)
    # камера-пилюля
    c.rrect(sx(.36), 36, sx(.64), 54, 9, (20, 18, 32), ow=0, shade=False)
    # световая плёнка экрана
    if gcol is not None and scr not in ("blank",):
        c.glow(260, 480, 330, gcol, 0.10, 1.2)
    return c.out(), None


def _p_alarm_clock(o, size, t):
    c = Cv(950, size)
    ringing = bool(o.get("ringing"))
    hh, mm = _parse_time(o.get("time", "08:00"))
    sh = 0.0
    if ringing:
        sh = math.sin(2 * math.pi * 13 * t)
    body = o.get("color")
    bc = col(body, (236, 82, 82))
    # колокольчики
    off = sh * 14
    for sgn in (-1, 1):
        cx = 475 + sgn * 250
        c.ell(cx, 170 - abs(off) * .3, 150, 95, (255, 200, 80), rot=sgn * 28 + off * sgn * .5, ow=8)
    c.line([(475, 100), (475, 175)], 22, (120, 100, 110), ink=PLUM)
    c.ell(475, 96, 46, 46, (120, 100, 110), ow=6, shade=False)
    # ножки
    c.poly([(250, 840), (190, 970), (330, 970), (370, 880)], dark(bc, .8), ow=7)
    c.poly([(700, 840), (760, 970), (620, 970), (580, 880)], dark(bc, .8), ow=7)
    c.ell(475, 530, 365, 365, bc, ow=10)
    c.ell(475, 530, 292, 292, CREAM, ow=7, shade=True)
    for i in range(12):
        a = math.radians(i * 30)
        r0, r1 = (232, 272) if i % 3 == 0 else (250, 272)
        c.line([(475 + r0 * math.sin(a), 530 - r0 * math.cos(a)), (475 + r1 * math.sin(a), 530 - r1 * math.cos(a))],
               11 if i % 3 == 0 else 7, PLUM)
    _hand(c, 475, 530, (hh % 12 + mm / 60.0) * 30, 150, 34, PLUM)
    _hand(c, 475, 530, mm * 6, 225, 24, PLUM)
    if o.get("alarm_hand", True):
        _hand(c, 475, 530, 8 * 30 + 0, 190, 12, (230, 80, 70), tail=0.1)
    c.ell(475, 530, 24, 24, (230, 80, 70), ow=5, shade=False)
    # лучи звона
    if ringing:
        ph = (t * 5) % 1.0
        for sgn in (-1, 1):
            for j in range(3):
                rr = 40 + j * 38 + ph * 14
                cx, cy = 475 + sgn * 395, 150
                pts = []
                for a in np.linspace(-55, 55, 10):
                    aa = math.radians(a)
                    pts.append((cx + sgn * rr * math.cos(aa), cy - 50 + rr * 1.1 * math.sin(aa) * 1.0))
                c.line(pts, 11, ORANGE, ink=None)
    im = c.out()
    return _rotate_expand(im, sh * 4.5 if ringing else 0.0), None


def _clock_core(c, cx, cy, R, o, t, rim=BLUE):
    c.ell(cx, cy, R, R, rim, ow=10)
    c.ell(cx, cy, R * 0.86, R * 0.86, CREAM, ow=7)
    for i in range(12):
        a = math.radians(i * 30)
        r0, r1 = (R * 0.64, R * 0.77) if i % 3 == 0 else (R * 0.70, R * 0.77)
        c.line([(cx + r0 * math.sin(a), cy - r0 * math.cos(a)), (cx + r1 * math.sin(a), cy - r1 * math.cos(a))],
               13 if i % 3 == 0 else 8, PLUM)
    hh, mm = _parse_time(o.get("time", "10:10"))
    rate = float(o.get("rate", 0.0) or 0.0)       # минут хода за секунду
    total = hh * 60.0 + mm + rate * t
    tick = bool(o.get("hand_ticks"))
    sec = 0.0
    if tick:
        # секундная стрелка щёлкает раз в секунду с отскоком
        ph = t % 1.0
        step = int(t)
        over = math.exp(-ph * 9) * math.cos(ph * 28) * 0.9 if ph < 0.5 else 0.0
        sec = (step + over) * 6.0
    m_ang = (total % 60.0) * 6.0
    h_ang = ((total / 60.0) % 12.0) * 30.0
    _hand(c, cx, cy, h_ang, R * 0.44, 38, PLUM)
    _hand(c, cx, cy, m_ang, R * 0.66, 26, PLUM)
    if tick:
        _hand(c, cx, cy, sec, R * 0.72, 11, (230, 80, 70), tail=0.22)
    c.ell(cx, cy, R * 0.07, R * 0.07, (230, 80, 70) if tick else PLUM, ow=5, shade=False)


def _p_clock_face(o, size, t):
    c = Cv(1000, size)
    q = bool(o.get("question"))
    moon = bool(o.get("moon"))
    R = 360 if (q or moon) else 470
    cx, cy = 500, (560 if (q or moon) else 500)
    pulse = 0.5 + 0.5 * math.sin(t * 3.0)
    if o.get("glow", False):
        c.glow(cx, cy, R * 1.5, (140, 160, 255), 0.35, 2.0)
    _clock_core(c, cx, cy, R, o, t)
    if q:
        ang = math.sin(t * 2.4) * 6
        tmp = Cv(1000, size)
        tmp.ow = 7
        tmp.text(160, 190, "?", 330, ORANGE, ink=PLUM, sw=11)
        c.im.alpha_composite(_rotate_about(tmp.im, ang, (160 * tmp.k, 190 * tmp.k)))
    if moon:
        _moon_shape(c, 830, 190, 120, GOLD, rot=-20)
    return c.out(), None


def _rotate_about(im, deg, center):
    return im.rotate(deg, resample=Image.BICUBIC, center=center)


def _moon_shape(c, cx, cy, R, fill, rot=0.0, face=False):
    ix, iy, ir = R * 0.45, -R * 0.18, R * 0.82
    gd = math.atan2(iy, ix)
    TW = 2 * math.pi
    outer = []
    for a in np.linspace(0, TW, 160, endpoint=False):
        p = (R * math.cos(a), R * math.sin(a))
        if (p[0] - ix) ** 2 + (p[1] - iy) ** 2 >= ir * ir:
            outer.append(((a - gd) % TW, p))
    outer.sort(key=lambda q: q[0])
    pts_o = [q[1] for q in outer]
    inner = []
    for a in np.linspace(0, TW, 160, endpoint=False):
        p = (ix + ir * math.cos(a), iy + ir * math.sin(a))
        if p[0] ** 2 + p[1] ** 2 <= R * R:
            inner.append((((a - gd - math.pi) + math.pi) % TW, p))
    inner.sort(key=lambda q: q[0])
    pts_i = [q[1] for q in inner]
    if not pts_o or not pts_i:
        return

    def _d(p, q):
        return (p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2
    if _d(pts_o[-1], pts_i[0]) > _d(pts_o[-1], pts_i[-1]):
        pts_i = pts_i[::-1]
    pts = rot_pts([(cx + x, cy + y) for x, y in pts_o + pts_i], cx, cy, rot)
    c.poly(pts, fill, ow=8)
    if face:
        fx, fy = cx - R * 0.55, cy + R * 0.02
        c.line([(fx - 20, fy), (fx, fy + 10), (fx + 20, fy)], 8, PLUM)
        c.line([(fx - 26, fy + 60), (fx, fy + 80), (fx + 26, fy + 62)], 7, PLUM)


def _p_moon(o, size, t):
    c = Cv(800, size)
    bob = math.sin(t * 2.0) * 10
    c.glow(400, 500 + bob, 460, (255, 226, 140), 0.14, 3.0)
    _moon_shape(c, 400, 500 + bob, 330, col(o.get("color"), (255, 226, 140)), rot=-25, face=bool(o.get("face", False)))
    for (x, y, r) in ((690, 200, 28), (730, 350, 18), (110, 800, 22)):
        tw = 0.6 + 0.4 * math.sin(t * 4 + x)
        c.poly(star_pts(x, y + bob * .3, r * tw * 1.4, 4, 0.32), (255, 238, 170), ow=4, shade=False)
    return c.out(), None


def _p_battery_flask(o, size, t):
    pct = float(o.get("pct", 100))
    pct = clamp(pct, 0, 100)
    label = o.get("label", "Мелатонин")
    moon = o.get("moon", True)
    show_pct = o.get("show_pct", True)
    c = Cv(500, size)
    low = pct < 20
    base_col = (92, 100, 250)
    if low:
        base_col = mixc((92, 100, 250), (220, 70, 80), (20 - pct) / 20.0 * 0.8)
    # подпись
    if label:
        c.rrect(60, 18, 440, 100, 34, (120, 112, 190), ow=5, shade=False)
        c.text(250, 59, str(label), 50, (240, 238, 255))
    # крышка
    c.rrect(160, 108, 340, 160, 14, (130, 122, 190), ow=7)
    # корпус
    bx0, bx1, by0, by1 = 90, 410, 150, 830
    body_pts = rr_pts(bx0, by0, bx1, by1, 70)
    c.poly(body_pts, (60, 58, 112) if not low else (66, 50, 90), ow=9, shade=False)
    inner = rr_pts(bx0 + 14, by0 + 14, bx1 - 14, by1 - 14, 58)
    inner_mask = c.mask(inner)
    ytop = lerp(by1 - 14, by0 + 40, pct / 100.0)
    s = c.sub()
    if pct > 0.5:
        amp = 9 if pct < 98 else 3
        wave = []
        for i in range(41):
            x = bx0 + (bx1 - bx0) * i / 40.0
            wave.append((x, ytop + amp * math.sin(i * 0.55 + t * 3.2) + 0.4 * amp * math.sin(i * 1.3 - t * 2.0)))
        pts = wave + [(bx1 + 10, by1 + 10), (bx0 - 10, by1 + 10)]
        s.poly(pts, base_col, ow=0, shade=False)
        top2 = [(x, y + 28) for x, y in wave]
        s.poly(top2 + [(bx1 + 10, by1 + 10), (bx0 - 10, by1 + 10)], dark(base_col, .85), ow=0, shade=False)
        s.line(wave, 8, light(base_col, .45), caps=False)
        # пузырьки
        for i in range(6):
            ph = (t * 0.35 + i * 0.173) % 1.0
            bxp = bx0 + 50 + ((i * 137) % 220)
            byp = lerp(by1 - 30, ytop + 20, ph)
            if byp > ytop + 12:
                s.ell(bxp + 8 * math.sin(t * 2 + i), byp, 7 + (i % 3) * 3, 7 + (i % 3) * 3, light(base_col, .5), ow=0, shade=False)
        if moon and pct > 25:
            mcol = mixc((200, 200, 214), (255, 236, 160), clamp(pct / 60.0))
            my = clamp(lerp(by1 - 150, 470, pct / 100.0), ytop + 100, by1 - 120)
            s.glow(250, my, 120, (255, 236, 170), 0.25 * clamp(pct / 80.0), 2.0)
            _moon_shape(s, 250, my, 76, mcol, rot=-25)
    c.clip_paste(s, inner_mask)
    # деления
    for i in range(1, 10):
        y = by1 - 14 - (by1 - by0 - 54) * i / 10.0
        c.line([(bx0 + 14, y), (bx0 + (34 if i % 5 else 52), y)], 5, (190, 190, 235), caps=False)
    # блик стекла
    c.line([(bx0 + 36, by0 + 90), (bx0 + 36, by0 + 330)], 10, (230, 232, 255), caps=True)
    # капельница
    c.rrect(226, 830, 274, 884, 8, (150, 150, 200), ow=6, shade=False)
    c.poly([(250, 884), (236, 910), (264, 910)], (150, 150, 200), ow=5, shade=False)
    drip = (t * 0.9) % 1.0
    if pct > 0.5:
        c.poly(drop_pts(250, 912 + drip * 22, 9 * (1 - drip * .3)), light(base_col, .2), ow=3, shade=False)
    if show_pct:
        pc = (220, 226, 255) if not low else mixc((230, 200, 210), (240, 70, 90), (20 - pct) / 20.0)
        c.text(250, 960, "%d%%" % int(round(pct)), 92, pc, ink=PLUM, sw=3)
    if pct <= 0.5:
        c.rrect(185, 440, 315, 540, 18, (230, 60, 70), ow=6, shade=False)
        c.text(250, 492, "!", 90, WHITE)
    return c.out(), None


def _brain_blob(c, ell_list, fill):
    ow = c.ow
    for (cx, cy, rx, ry) in ell_list:
        wk = ow * c.k
        k = c.k
        c.d.ellipse([(cx - rx) * k - wk, (cy - ry) * k - wk + wk * .5, (cx + rx) * k + wk, (cy + ry) * k + wk + wk * .5],
                    fill=PLUM + (255,))
    for (cx, cy, rx, ry) in ell_list:
        k = c.k
        c.d.ellipse([(cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k], fill=fill + (255,))


def _p_brain(o, size, t):
    mood = str(o.get("mood", "awake"))
    c = Cv(1150, size)
    c.ow = 8
    bob = math.sin(t * 2.4) * (6 if mood != "shock" else 3)
    shk = math.sin(t * 40) * 6 if mood == "shock" else 0.0
    base = (238, 134, 176)
    if mood == "sleepy":
        base = (208, 138, 186)
    if mood == "shock":
        base = (244, 120, 150)
    cy0 = bob
    ex = shk
    # хвост-ствол
    c.poly([(520, 760 + cy0), (480, 880 + cy0), (560, 930 + cy0), (640, 800 + cy0)], dark(base, .85), ow=7)
    ells = [(575 + ex, 470 + cy0, 420, 330), (350 + ex, 340 + cy0, 240, 210), (800 + ex, 340 + cy0, 240, 210),
            (575 + ex, 280 + cy0, 260, 170), (230 + ex, 520 + cy0, 170, 200), (920 + ex, 520 + cy0, 170, 200)]
    _brain_blob(c, ells, base)
    # затенение нижней части
    m = Image.new("L", c.im.size, 0)
    md = ImageDraw.Draw(m)
    k = c.k
    for (cx, cy, rx, ry) in ells:
        md.ellipse([(cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k], fill=255)
    off = Image.new("L", c.im.size, 0)
    off.paste(m, (int(-14 * k), int(-18 * k)))
    shade = ImageChops.subtract(m, off).point(lambda v: int(v * 0.45))
    c.im.paste(Image.new("RGBA", c.im.size, dark(base) + (255,)), (0, 0), shade)
    # извилины
    fc = dark(base, .8)
    c.line(bez((575 + ex, 160 + cy0), (540 + ex, 300 + cy0), (600 + ex, 380 + cy0)), 9, fc, caps=True)
    c.line(bez((300 + ex, 250 + cy0), (360 + ex, 300 + cy0), (330 + ex, 380 + cy0)), 8, fc)
    c.line(bez((850 + ex, 250 + cy0), (790 + ex, 300 + cy0), (820 + ex, 380 + cy0)), 8, fc)
    c.line(bez((150 + ex, 480 + cy0), (210 + ex, 520 + cy0), (190 + ex, 600 + cy0)), 8, fc)
    c.line(bez((1000 + ex, 480 + cy0), (940 + ex, 520 + cy0), (960 + ex, 600 + cy0)), 8, fc)
    # лицо
    bl = _blink_at(t, 0.4) if o.get("blink", True) else 0.0
    lid = {"sleepy": 0.62, "awake": 0.0, "shock": 0.0}.get(mood, 0.0)
    lid = max(lid, bl)
    for ex_x in (440, 710):
        rr = 78 if mood != "shock" else 92
        c.ell(ex_x + ex, 500 + cy0, rr, rr * 1.05, WHITE, ow=6, shade=False)
        pr = 36 if mood != "shock" else 22
        dx = 8 * math.sin(t * 1.3) if mood == "awake" else 0
        c.ell(ex_x + ex + dx, 506 + cy0, pr, pr, (88, 52, 40), ow=0, shade=False)
        c.dot(ex_x + ex + dx, 506 + cy0, pr * .45, PLUM)
        if lid > 0.02:
            top = 500 + cy0 - rr * 1.05
            bot = top + (2 * rr * 1.05) * lid
            pts = [(ex_x + ex - rr - 6, top - 4), (ex_x + ex + rr + 6, top - 4), (ex_x + ex + rr + 6, bot), (ex_x + ex - rr - 6, bot)]
            mk = c.mask(ell_pts(ex_x + ex, 500 + cy0, rr, rr * 1.05))
            s2 = c.sub()
            s2.poly(pts, dark(base, .92), ow=0, shade=False)
            s2.line([(ex_x + ex - rr, bot), (ex_x + ex + rr, bot)], 9, PLUM, caps=False)
            c.clip_paste(s2, mk)
    # брови
    if mood == "sleepy":
        c.line([(360 + ex, 395 + cy0), (520 + ex, 410 + cy0)], 14, PLUM, caps=True)
        c.line([(630 + ex, 410 + cy0), (790 + ex, 395 + cy0)], 14, PLUM, caps=True)
    elif mood == "shock":
        c.line([(370 + ex, 360 + cy0), (500 + ex, 330 + cy0)], 14, PLUM)
        c.line([(650 + ex, 330 + cy0), (780 + ex, 360 + cy0)], 14, PLUM)
    else:
        c.line([(370 + ex, 385 + cy0), (510 + ex, 372 + cy0)], 14, PLUM)
        c.line([(640 + ex, 372 + cy0), (780 + ex, 385 + cy0)], 14, PLUM)
    # рот
    mx, my = 575 + ex, 640 + cy0
    if mood == "shock":
        c.ell(mx, my + 10, 36, 50, (120, 40, 70), ow=6, shade=False)
    elif mood == "sleepy":
        c.line([(mx - 40, my), (mx, my + 8), (mx + 40, my)], 9, PLUM)
        c.ell(mx + 8, my + 40, 28, 36, (230, 100, 130), ow=5, shade=False)
    else:
        c.line(bez((mx - 55, my - 6), (mx, my + 50), (mx + 55, my - 6)), 9, PLUM)
    if mood == "shock":
        for i, (sx_, sy_) in enumerate(((190, 200), (960, 170), (1010, 320))):
            a = 0.5 + 0.5 * math.sin(t * 20 + i)
            c.line([(sx_, sy_), (sx_ + (30 if sx_ > 575 else -30), sy_ - 36 * a)], 9, YELLOW, ink=None)
    return c.out(), None


def _p_eye(o, size, t):
    red = float(o.get("red", 0) or 0)
    red = 1.0 if o.get("red") is True else clamp(red)
    pdx = float(o.get("pupil_dx", 0.0))
    lid = o.get("lid")
    if lid is None:
        lid = _blink_at(t, 0.7, 3.7) if o.get("blink") else 0.0
    lid = clamp(float(lid))
    c = Cv(1500, size)
    L, R_, cy = 120, 1380, 520
    topH = 330 * (1 - lid * 0.97)
    pts_top = [(lerp(L, R_, u), cy - topH * math.sin(math.pi * u) ** 0.85 - 4 * (1 - u) * 0) for u in np.linspace(0, 1, 40)]
    pts_bot = [(lerp(R_, L, u), cy + 210 * math.sin(math.pi * u) ** 0.9) for u in np.linspace(0, 1, 40)]
    almond = pts_top + pts_bot[1:-1]
    sclera = mixc((250, 244, 238), (255, 205, 205), red * 0.6)
    c.poly(almond, sclera, ow=0, shade=False)
    m = c.mask(almond)
    s = c.sub()
    # радужка
    icx = 750 + pdx * 200
    ir = 205
    ic = col(o.get("iris"), (122, 96, 84))
    s.ell(icx, cy, ir, ir, ic, ow=7, shade=False)
    s.ell(icx, cy, ir * 0.62, ir * 0.62, dark(ic, .55), ow=0, shade=False)
    s.ell(icx, cy, ir * 0.40, ir * 0.40, PLUM, ow=0, shade=False)
    for a in range(0, 360, 30):
        ar = math.radians(a)
        s.line([(icx + math.cos(ar) * ir * .65, cy + math.sin(ar) * ir * .65), (icx + math.cos(ar) * ir * .92, cy + math.sin(ar) * ir * .92)], 6, dark(ic, .8), caps=False)
    # жилки
    if red > 0.02:
        vc = (220, 60, 70)
        rng = np.random.RandomState(7)
        for i in range(int(7 + 9 * red)):
            side = -1 if i % 2 == 0 else 1
            x0 = L + 30 if side < 0 else R_ - 30
            ang = rng.uniform(-0.5, 0.5)
            ln = rng.uniform(150, 330)
            ex_ = x0 - side * ln * math.cos(ang) * -1
            pts = bez((x0, cy + rng.uniform(-60, 60)), (x0 - side * -ln * .4, cy + rng.uniform(-120, 120)),
                      (ex_ - side * 0, cy + math.sin(ang) * ln * .6), n=10)
            s.line(pts, 5 + 4 * red, vc, caps=False)
    s.d.rectangle([0, 0, s.W, 0], fill=(0, 0, 0, 0))
    c.clip_paste(s, m)
    # тень верхнего века
    top_shadow = [(x, y) for x, y in pts_top] + [(x, y + 70) for x, y in reversed(pts_top)]
    st = c.sub()
    st.poly(top_shadow, (60, 30, 60), ow=0, shade=False)
    st.im.putalpha(st.im.getchannel("A").point(lambda v: int(v * 0.35)))
    c.clip_paste(st, m)
    # обводка века
    c.line(pts_top, 22, PLUM, caps=True)
    c.line(pts_bot, 12, PLUM, caps=True)
    # складка и ресницы
    crease = [(lerp(L + 80, R_ - 80, u), cy - topH * 1.25 * math.sin(math.pi * u) ** 0.85 - 40) for u in np.linspace(0, 1, 30)]
    c.line(crease, 10, dark((196, 150, 140), .9))
    # мешок под глазом
    bag = [(lerp(L + 120, R_ - 120, u), cy + 210 * math.sin(math.pi * u) ** 0.9 + 80 + 20 * math.sin(math.pi * u)) for u in np.linspace(0, 1, 30)]
    if red > 0.02 or o.get("bag"):
        c.line(bag, 34, (150, 110, 170), caps=True)
    return c.out(), None


def _p_sun_burst(o, size, t):
    c = Cv(1000, size)
    n = int(o.get("rays", 14))
    rot = float(o.get("spin", 12.0)) * t
    cc = col(o.get("color"), (255, 206, 80))
    c.glow(500, 500, 520, (255, 220, 120), 0.35, 2.0)
    for i in range(n):
        a = rot + i * 360.0 / n
        long_ = 1.0 if i % 2 == 0 else 0.72
        pts = []
        for da, rr in ((-5.5, 300), (0, 300 + 175 * long_), (5.5, 300)):
            aa = math.radians(a + da)
            pts.append((500 + rr * math.sin(aa), 500 - rr * math.cos(aa)))
        c.poly(pts, mixc(cc, (255, 150, 60), 0.4), ow=6, shade=False)
    c.ell(500, 500, 270, 270, cc, ow=10)
    return c.out(), None


def _p_blue_waves(o, size, t):
    c = Cv(1000, size)
    n = int(o.get("n", 4))
    direction = float(o.get("dir", 0.0))
    cc = col(o.get("color"), (126, 200, 255))
    speed = float(o.get("speed", 0.9))
    span = float(o.get("span", 46))
    for i in range(n):
        u = ((t * speed + i / float(n)) % 1.0)
        r = 60 + u * 430
        alpha = clamp(1.0 - u ** 1.5) * clamp(u * 6)
        pts = [(500 + r * math.cos(math.radians(direction + a)), 500 + r * math.sin(math.radians(direction + a)))
               for a in np.linspace(-span, span, 24)]
        layer = c.sub()
        layer.line(pts, 26 - 12 * u, cc, ink=None)
        layer.line(pts, 11 - 5 * u, (226, 246, 255), ink=None)
        a = layer.im.getchannel("A").point(lambda v, al=alpha: int(v * al))
        layer.im.putalpha(a)
        c.im.alpha_composite(layer.im)
    return c.out(), None


def _p_toggle(o, size, t):
    c = Cv(1700, size)
    on = bool(o.get("on", False))
    k = float(o["k"]) if "k" in o else (1.0 if on else 0.0)
    onc = col(o.get("color"), GREEN)
    _toggle_draw(c, 850, 500, 1360, 800, clamp(k), onc)
    if o.get("moon"):
        _moon_shape(c, 1120, 500, 160, (255, 238, 170), rot=-25)
    return c.out(), None


def _p_send_plane(o, size, t):
    c = Cv(1300, size)
    bob = math.sin(t * 3.0) * 14
    cc = col(o.get("color"), (240, 246, 255))
    # пунктирный след
    tr = bez((40, 930), (260, 1000), (520, 560 + bob), n=40)
    for i in range(0, len(tr) - 2, 4):
        c.line([tr[i], tr[i + 1]], 12, (150, 190, 255), ink=None, caps=True)
    tip = (1200, 190 + bob)
    A = (180, 470 + bob)
    B = (560, 800 + bob)
    Cc = (600, 540 + bob)
    c.poly([tip, A, Cc], cc, ow=8)
    c.poly([tip, Cc, B], mixc(cc, (140, 170, 230), .55), ow=8)
    c.poly([A, Cc, (360, 700 + bob)], mixc(cc, (110, 140, 210), .7), ow=8, shade=False)
    c.line([tip, Cc], 8, (110, 130, 190), caps=False)
    return c.out(), None


def _p_notification_card(o, size, t):
    c = Cv(2800, size)
    ic = col(o.get("color"), (84, 196, 120))
    c.rrect(60, 230, 2750, 800, 140, (0, 0, 0), ow=0, shade=False)
    c.im.putalpha(c.im.getchannel("A").point(lambda v: int(v * 0.25)))
    c.rrect(30, 190, 2770, 770, 140, (246, 248, 253), ow=9)
    c.rrect(160, 300, 560, 660, 90, ic, ow=7)
    c.poly([(290, 400), (430, 400), (430, 520), (370, 520), (320, 575), (322, 520), (290, 520)], WHITE, ow=4, shade=False)
    c.rrect(660, 320, 1800, 410, 40, (50, 52, 96), ow=0, shade=False)
    c.rrect(660, 470, 2300, 540, 34, (150, 154, 190), ow=0, shade=False)
    c.rrect(660, 580, 1950, 640, 28, (190, 194, 220), ow=0, shade=False)
    c.rrect(2320, 330, 2640, 390, 28, (190, 194, 220), ow=0, shade=False)
    if o.get("badge", True):
        pulse = 1 + 0.10 * math.sin(t * 8)
        c.ell(2690, 200, 62 * pulse, 62 * pulse, RED, ow=6, shade=False)
    return c.out(), None


def _wrap(text, n):
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 <= n or not cur:
            cur = (cur + " " + w).strip()
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _p_sign(o, size, t):
    c = Cv(800, size)
    sw = math.sin(t * 2.2) * float(o.get("sway", 0.8))
    text = str(o.get("text", "ВНИМАНИЕ"))
    c.poly([(350, 520), (450, 520), (460, 985), (340, 985)], (156, 108, 72), ow=8)
    bc = col(o.get("color"), (226, 172, 106))
    c.rrect(40, 70, 760, 580, 34, bc, ow=10)
    for y in (200, 330, 450):
        c.line([(60, y), (740, y)], 5, dark(bc, .78), caps=False)
    if o.get("nails", True):
        for (x, y) in ((92, 122), (708, 122), (92, 528), (708, 528)):
            c.ell(x, y, 17, 17, (120, 126, 146), ow=4, shade=False)
    lines = text.split("\n") if "\n" in text else _wrap(text, 9)
    lines = lines[:4]
    fs = min(150, 420 / max(1, len(lines)) * 0.8)
    longest = max(len(l) for l in lines) if lines else 1
    fs = min(fs, 600.0 / max(1, longest) / 0.8)
    y0 = 325 - (len(lines) - 1) * fs * 0.55
    for i, ln in enumerate(lines):
        c.text(400, y0 + i * fs * 1.1, ln, fs, (74, 42, 34))
    return _rotate_expand(c.out(), sw), None


def _p_hammer(o, size, t):
    c = Cv(800, size)
    ang = float(o.get("angle", 0.0))
    # рукоять
    c.rrect(340, 220, 460, 960, 50, (176, 120, 76), ow=9)
    for y in range(700, 950, 50):
        c.line([(345, y), (455, y + 18)], 6, dark((176, 120, 76), .75), caps=False)
    # боёк
    c.poly([(120, 70), (640, 70), (690, 120), (690, 230), (640, 270), (120, 270), (80, 230), (80, 120)], (160, 168, 188), ow=10)
    c.poly([(120, 70), (330, 70), (330, 270), (120, 270), (80, 230), (80, 120)], dark((160, 168, 188), .8), ow=0, shade=False)
    c.line([(160, 100), (600, 100)], 12, (232, 238, 250), caps=True)
    c.poly([(640, 120), (780, 90), (770, 250), (640, 230)], (140, 148, 168), ow=8, shade=False)
    return _rotate_expand(c.out(), ang), None


def _p_chain(o, size, t):
    n = int(clamp(float(o.get("links", 6)), 2, 12))
    sag = float(o.get("sag", 0.0))
    snap = clamp(float(o.get("snap", 0.0)))
    c = Cv(400, size)
    lh = 230.0
    pitch = (940.0 - lh) / (n - 1)
    mid = n // 2
    metal = (150, 156, 176)
    items = []
    for i in range(n):
        u = i / float(n - 1)
        x = 200 + sag * 70 * math.sin(math.pi * u)
        y = 40 + lh / 2 + i * pitch
        if snap > 0 and i >= mid:
            y += snap * 140
            x += snap * 30 * (i - mid + 1) / n * 2
        items.append((i, x, y))
    for (i, x, y) in items:
        if i % 2 == 1:   # ребром
            c.rrect(x - 30, y - lh / 2, x + 30, y + lh / 2, 30, dark(metal, .85), ow=7)
    for (i, x, y) in items:
        if i % 2 == 0:
            if snap > 0 and i == mid:
                # разорванное звено - дуга
                pts = []
                for a in np.linspace(35, 325, 24):
                    pts.append((x + 95 * math.cos(math.radians(a - 90)), y + lh / 2 * math.sin(math.radians(a - 90))))
                c.line(pts, 40, metal, ink=PLUM)
                continue
            c.d.ellipse([(x - 100) * c.k - 8 * c.k, (y - lh / 2) * c.k - 8 * c.k + 4 * c.k, (x + 100) * c.k + 8 * c.k, (y + lh / 2) * c.k + 8 * c.k + 4 * c.k], fill=PLUM + (255,))
            c.d.ellipse([(x - 100) * c.k, (y - lh / 2) * c.k, (x + 100) * c.k, (y + lh / 2) * c.k], fill=metal + (255,))
            c.d.ellipse([(x - 56) * c.k - 6 * c.k, (y - lh / 2 + 44) * c.k - 6 * c.k, (x + 56) * c.k + 6 * c.k, (y + lh / 2 - 44) * c.k + 6 * c.k], fill=PLUM + (255,))
            c.d.ellipse([(x - 56) * c.k, (y - lh / 2 + 44) * c.k, (x + 56) * c.k, (y + lh / 2 - 44) * c.k], fill=(0, 0, 0, 0))
            c.line([(x - 78, y - 40), (x - 70, y - 10)], 10, (226, 232, 246), caps=True)
    return c.out(), None


def _p_bolt(o, size, t):
    crack = clamp(float(o.get("crack", 0.0)))
    broken = bool(o.get("broken", False))
    c = Cv(700, size)
    steel = (166, 174, 192)
    st_d = dark(steel, .7)
    gap = 50 if broken else 0

    def top_half(dy, dx):
        c.rrect(110 + dx, 60 + dy, 590 + dx, 200 + dy, 30, steel, ow=9)
        c.poly([(110 + dx, 200 + dy), (590 + dx, 200 + dy), (560 + dx, 250 + dy), (140 + dx, 250 + dy)], st_d, ow=8, shade=False)
        pts = [(260 + dx, 250 + dy), (440 + dx, 250 + dy), (440 + dx, 480 + dy)]
        if broken:
            for i in range(6):
                pts.append((440 - i * 36 + dx, 480 + dy + (14 if i % 2 else -10)))
        else:
            pts += [(440 + dx, 640 + dy), (260 + dx, 640 + dy)]
        pts += [(260 + dx, 480 + dy)] if broken else []
        c.poly(pts, steel, ow=9)
        for y in range(280, 470, 36):
            c.line([(268 + dx, y + dy + 18), (432 + dx, y + dy - 6)], 8, st_d, caps=False)

    if broken:
        # нижняя часть
        pts = [(260, 540 + gap)]
        for i in range(6):
            pts.append((260 + i * 36, 540 + gap + (-10 if i % 2 else 14)))
        pts += [(440, 540 + gap), (440, 780), (260, 780)]
        c.poly(pts, steel, ow=9)
        for y in range(600 + gap, 760, 36):
            c.line([(268, y + 18), (432, y - 6)], 8, st_d, caps=False)
        top_half(-gap * 0.6, 10)
    else:
        top_half(0, 0)
        # гайка
        c.rrect(190, 640, 510, 780, 24, (140, 148, 172), ow=9)
        c.line([(205, 660), (495, 660)], 10, (226, 232, 246), caps=True)
    if not broken and crack > 0.02:
        pts = [(440, 480 - 0), (400, 500), (420, 520), (370, 550), (390, 570)]
        n = max(2, int(2 + crack * (len(pts) - 2)))
        c.line(pts[:n], 7 + 7 * crack, (30, 20, 30), ink=None, caps=True)
        c.line(pts[:n], 3, (255, 150, 80), ink=None, caps=True) if crack > 0.7 else None
    if o.get("rust"):
        for (x, y, rx, ry) in ((330, 560, 38, 22), (410, 330, 22, 16), (260, 690, 30, 18)):
            c.ell(x, y, rx, ry, (170, 96, 50), ow=0, shade=False)
    return c.out(), None


def _p_planks(o, size, t):
    n = int(clamp(float(o.get("n", 3)), 1, 5))
    c = Cv(1600, size)
    ph = 900.0 / n
    rng = np.random.RandomState(int(o.get("seed", 3)))
    for i in range(n):
        y0 = 40 + i * ph
        x0 = 60 + (i % 2) * 40
        x1 = 1540 - ((i + 1) % 2) * 60
        base = mixc((214, 160, 100), (190, 134, 84), (i % 3) / 3.0)
        c.rrect(x0, y0, x1, y0 + ph - 30, 18, base, ow=9)
        for j in range(5):
            yy = y0 + 22 + rng.uniform(0, ph - 76)
            xa = rng.uniform(x0 + 40, x1 - 500)
            c.line([(xa, yy), (xa + rng.uniform(250, 600), yy + rng.uniform(-8, 8))], 5, dark(base, .78), caps=False)
        for xx in (x0 + 50, x1 - 50):
            c.ell(xx, y0 + (ph - 30) / 2, 14, 14, (110, 116, 140), ow=4, shade=False)
    return c.out(), None


def _boot(c, x, y, lift=0.0, flip=False):
    """сапог: (x,y) - левый-верх шахты; профиль, носок вправо"""
    k = 1
    leather = (50, 42, 58)
    sole = (118, 76, 54)
    ang = -lift * 26
    pts_shaft = [(x, y), (x + 230, y), (x + 245, y + 420), (x + 520, y + 470), (x + 540, y + 600), (x + 500, y + 650), (x - 10, y + 650), (x - 10, y + 420)]
    pts_sole = [(x - 14, y + 640), (x + 506, y + 640), (x + 540, y + 700), (x + 536, y + 735), (x - 14, y + 735)]
    cx, cy = x + 120, y + 700
    pts_shaft = rot_pts(pts_shaft, cx, cy, ang)
    pts_sole = rot_pts(pts_sole, cx, cy, ang)
    c.poly(pts_shaft, leather, ow=9)
    c.poly(pts_sole, sole, ow=8)
    band = rot_pts([(x - 6, y + 12), (x + 236, y + 12), (x + 236, y + 78), (x - 6, y + 78)], cx, cy, ang)
    c.poly(band, (74, 64, 84), ow=6, shade=False)
    hl = rot_pts([(x + 40, y + 120), (x + 40, y + 400)], cx, cy, ang)
    c.line(hl, 12, (120, 108, 134), caps=True)
    buck = rot_pts([(x + 120, y + 500)], cx, cy, ang)[0]
    c.rrect(buck[0] - 42, buck[1] - 24, buck[0] + 42, buck[1] + 24, 8, (214, 186, 100), ow=5, shade=False)


def _p_boots(o, size, t):
    c = Cv(1250, size)
    lift = clamp(float(o.get("lift", 0.0)))
    c.ow = 7
    # вынос ноги: второй сапог приподнят
    _boot(c, 40, 20, 0.0)
    _boot(c, 650, 20 - lift * 70, lift)
    if o.get("mud"):
        for (x, y, r) in ((130, 740, 24), (700, 748, 18), (900, 740, 20)):
            c.ell(x, y, r, r * 0.6, (96, 66, 46), ow=0, shade=False)
    return c.out(), None


def _p_thought_bubble(o, size, t):
    c = Cv(1200, size)
    c.ow = 8
    bob = math.sin(t * 2.2) * 6
    ells = [(600, 400 + bob, 480, 300), (270, 330 + bob, 220, 190), (930, 330 + bob, 220, 190),
            (420, 190 + bob, 220, 170), (780, 190 + bob, 220, 170), (320, 520 + bob, 200, 150), (880, 520 + bob, 200, 150)]
    _brain_blob(c, ells, (252, 250, 255))
    for (x, y, r) in ((310, 790 + bob, 62), (210, 890 + bob, 40), (150, 960 + bob, 26)):
        c.ell(x, y, r, r, (252, 250, 255), ow=7, shade=False)
    icon = o.get("icon")
    text = o.get("text")
    if icon and icon in PROP_KINDS and icon != "thought_bubble" and not o.get("_nested"):
        o2 = dict(o.get("icon_opt") or {})
        ih = 420
        im = draw_prop(icon, o2, ih, t)
        c.im.alpha_composite(im, (int(600 * c.k - im.size[0] / 2.0 * (c.k / c.k)), int(400 * c.k - im.size[1] / 2.0 * 1.0) + 0)) if False else _paste_c(c, im, 600, 400 + bob, ih, size)
    elif text:
        lines = str(text).split("\n")
        fs = 150 if len(lines) == 1 else 110
        for i, ln in enumerate(lines[:3]):
            c.text(600, 400 + bob + (i - (len(lines) - 1) / 2.0) * fs * 1.1, ln, fs, PLUM)
    return c.out(), None


def _paste_c(c, im, cx, cy, ih_units, size):
    """вставить готовый RGBA (рассчитанный под size px высоты) в холст c с центром (cx,cy) ед."""
    scale = (ih_units * c.k) / float(im.size[1] if im.size[1] else 1)
    # im сделан под высоту ih_units * (size/1000)?? нет - просто масштабируем по высоте
    nw, nh = max(1, int(im.size[0] * scale)), max(1, int(ih_units * c.k))
    im2 = im.resize((nw, nh), Image.LANCZOS)
    c.im.alpha_composite(im2, (int(cx * c.k - nw / 2.0), int(cy * c.k - nh / 2.0)))


def _p_icon_zzz(o, size, t):
    c = Cv(1000, size)
    cc = col(o.get("color"), (170, 178, 255))
    for i, (x, y, fs) in enumerate(((200, 780, 260), (420, 500, 340), (690, 190, 430))):
        ph = ((t * 0.5 + i * 0.22) % 1.0)
        dy = -ph * 120
        al = clamp(ph * 6) * clamp((1 - ph) * 4)
        layer = c.sub()
        layer.text(x, y + dy, "Z", fs, cc, ink=PLUM, sw=11)
        if al < 0.999:
            layer.im.putalpha(layer.im.getchannel("A").point(lambda v, a=al: int(v * a)))
        c.im.alpha_composite(rot_im(layer.im, -10 + i * 10))
    return c.out(), None


def rot_im(im, deg):
    return im.rotate(deg, resample=Image.BICUBIC)


def _p_arrow(o, size, t):
    c = Cv(1000, size)
    cc = col(o.get("color"), ORANGE)
    bounce = math.sin(t * 5.0) * 26
    pts = [(60 + bounce, 400), (560 + bounce, 400), (560 + bounce, 200), (940 + bounce, 500), (560 + bounce, 800), (560 + bounce, 600), (60 + bounce, 600)]
    c.poly(pts, cc, ow=10)
    im = c.out()
    return _rotate_expand(im, -float(o.get("dir", 0.0))), None


def _p_question_mark(o, size, t):
    c = Cv(700, size)
    cc = col(o.get("color"), ORANGE)
    ang = math.sin(t * 2.4) * 6
    c.text(350, 520, "?", 980, cc, ink=PLUM, sw=18)
    return _rotate_expand(c.out(), ang), None


def _p_stars_row(o, size, t):
    n = int(clamp(float(o.get("n", 5)), 1, 9))
    c = Cv(1050 * n, size)
    for i in range(n):
        tw = 0.88 + 0.12 * math.sin(t * 5 + i * 1.3)
        cx = 525 + i * 1050
        c.poly(star_pts(cx, 520, 460 * tw, 5, 0.46), col(o.get("color"), GOLD), ow=14)
    return c.out(), None


def _p_tooltip_icon(o, size, t):
    c = Cv(1000, size)
    g = str(o.get("glyph", "i"))
    cc = col(o.get("color"), (90, 130, 255))
    pulse = 1 + 0.04 * math.sin(t * 5)
    c.ell(500, 500, 440 * pulse, 440 * pulse, cc, ow=14)
    c.text(500, 515, g, 640, WHITE, ink=None)
    return c.out(), None


def _p_heart(o, size, t):
    c = Cv(1000, size)
    p = 1 + 0.06 * math.sin(t * 7)
    pts = []
    for a in np.linspace(0, 2 * math.pi, 60, endpoint=False):
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        pts.append((500 + x * 28 * p, 470 - y * 28 * p))
    c.poly(pts, col(o.get("color"), (240, 80, 110)), ow=12)
    return c.out(), None


def _p_check(o, size, t):
    c = Cv(1000, size)
    c.ell(500, 500, 440, 440, col(o.get("color"), GREEN), ow=14)
    c.line([(270, 520), (440, 690), (740, 330)], 90, WHITE, caps=True)
    return c.out(), None


def _p_cross(o, size, t):
    c = Cv(1000, size)
    c.ell(500, 500, 440, 440, col(o.get("color"), RED), ow=14)
    c.line([(320, 320), (680, 680)], 90, WHITE)
    c.line([(680, 320), (320, 680)], 90, WHITE)
    return c.out(), None


_PROPS = {
    "phone": _p_phone, "alarm_clock": _p_alarm_clock, "wall_clock": _p_clock_face, "clock_face": _p_clock_face,
    "battery_flask": _p_battery_flask, "brain": _p_brain, "eye": _p_eye, "moon": _p_moon,
    "sun_burst": _p_sun_burst, "blue_waves": _p_blue_waves, "toggle": _p_toggle, "send_plane": _p_send_plane,
    "notification_card": _p_notification_card, "sign": _p_sign, "hammer": _p_hammer, "chain": _p_chain,
    "bolt": _p_bolt, "planks": _p_planks, "boots": _p_boots, "thought_bubble": _p_thought_bubble,
    "icon_zzz": _p_icon_zzz, "arrow": _p_arrow, "question_mark": _p_question_mark, "stars_row": _p_stars_row,
    "tooltip_icon": _p_tooltip_icon, "heart": _p_heart, "check": _p_check, "cross": _p_cross,
}
PROP_KINDS = tuple(sorted(_PROPS.keys()))
PROP_ALIASES = {
    "clock": "clock_face", "watch": "alarm_clock", "alarm": "alarm_clock", "flask": "battery_flask",
    "battery": "battery_flask", "melatonin": "battery_flask", "smartphone": "phone", "mobile": "phone",
    "notification": "notification_card", "notify": "notification_card", "plane": "send_plane",
    "paper_plane": "send_plane", "switch": "toggle", "nightshift": "toggle", "board": "sign", "plaque": "sign",
    "tablet": "sign", "табличка": "sign", "mallet": "hammer", "link": "chain", "chains": "chain", "screw": "bolt",
    "nut": "bolt", "wood": "planks", "boards": "planks", "boot": "boots", "shoes": "boots", "cloud": "thought_bubble",
    "thought": "thought_bubble", "zzz": "icon_zzz", "sleep": "icon_zzz", "star": "stars_row", "stars": "stars_row",
    "question": "question_mark", "info": "tooltip_icon", "sun": "sun_burst", "waves": "blue_waves",
    "light": "blue_waves", "будильник": "alarm_clock", "телефон": "phone", "мозг": "brain", "глаз": "eye",
    "луна": "moon", "часы": "clock_face", "цепь": "chain", "болт": "bolt", "сапоги": "boots", "молоток": "hammer",
}
# в каких видах реквизит зависит от t (для кэша)
_ANIMATED = set(["alarm_clock", "wall_clock", "clock_face", "battery_flask", "brain", "eye", "moon", "sun_burst",
                 "blue_waves", "send_plane", "notification_card", "sign", "thought_bubble", "icon_zzz", "arrow",
                 "question_mark", "stars_row", "tooltip_icon", "heart", "phone"])
PROP_DEFAULT_OPT = {
    "phone": {"screen": "blank"}, "alarm_clock": {"time": "08:00", "ringing": False},
    "clock_face": {"time": "10:10"}, "wall_clock": {"time": "10:10"}, "battery_flask": {"pct": 100, "label": "Мелатонин"},
    "brain": {"mood": "awake"}, "eye": {"red": 0}, "toggle": {"on": False}, "sign": {"text": "ВНИМАНИЕ"},
    "chain": {"sag": 0, "snap": 0}, "bolt": {"crack": 0}, "blue_waves": {"dir": 0},
}

_pcache = {}


def nearest_prop(kind):
    k = str(kind).strip().lower()
    if k in _PROPS:
        return k
    if k in PROP_ALIASES:
        return PROP_ALIASES[k]
    for name in _PROPS:
        if name in k or k in name:
            return name
    return "tooltip_icon"


def draw_prop(kind, opt=None, size_px=300, t=0.0):
    """Реквизит: RGBA, высота холста size_px; t - секунды с начала сцены."""
    opt = dict(opt or {})
    size_px = int(max(8, min(3000, size_px)))
    kk = nearest_prop(kind)
    tq = round(float(t) * 30) / 30.0 if kk in _ANIMATED or opt.get("animate") else 0.0
    try:
        key = (kk, json.dumps(opt, sort_keys=True, default=str), size_px, tq)
    except Exception:
        key = None
    if key is not None and key in _pcache:
        return _pcache[key].copy()
    if kk == "tooltip_icon" and kk != str(kind).lower() and "glyph" not in opt:
        opt["glyph"] = "?"
    fn = _PROPS[kk]
    ss = 2 if size_px <= 1000 else 1
    try:
        im, _ = fn(opt, size_px, tq)
    except Exception:
        im, _ = _PROPS["tooltip_icon"]({"glyph": "!"}, size_px, tq)
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    if key is not None:
        if len(_pcache) > 120:
            _pcache.clear()
        _pcache[key] = im
    return im.copy()


# ======================================================================
#                              ЭФФЕКТЫ
# ======================================================================
FX_KINDS = ("sparks", "dust", "stars", "rings", "splash", "rust_crumbs", "rays", "zzz", "flash", "confetti",
            "sweat", "shake_lines", "glow_pulse")
FX_ALIASES = {"spark": "sparks", "smoke": "dust", "puff": "dust", "sparkle": "stars", "twinkle": "stars",
              "ripple": "rings", "wave": "rings", "water": "splash", "drops": "splash", "rust": "rust_crumbs",
              "debris": "rust_crumbs", "sunburst": "rays", "sleep": "zzz", "white": "flash", "pop": "flash",
              "party": "confetti", "sweat_drops": "sweat", "shake": "shake_lines", "speed_lines": "shake_lines",
              "glow": "glow_pulse", "pulse": "glow_pulse"}


def nearest_fx(kind):
    k = str(kind).strip().lower()
    if k in FX_KINDS:
        return k
    if k in FX_ALIASES:
        return FX_ALIASES[k]
    for n in FX_KINDS:
        if n in k or k in n:
            return n
    return "stars"


class _F(object):
    """полноразмерный слой 2x для эффектов"""

    def __init__(self, size, ss=2):
        self.w, self.h = int(size[0]), int(size[1])
        self.ss = ss
        self.im = Image.new("RGBA", (self.w * ss, self.h * ss), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def poly(self, pts, fill, alpha=1.0, ink=None, iw=0):
        s = self.ss
        P = [(x * s, y * s) for x, y in pts]
        a = int(clamp(alpha) * 255)
        if ink is not None and iw > 0:
            self.d.line(P + [P[0]], fill=ink + (a,), width=max(1, int(iw * s * 2)), joint="curve")
        self.d.polygon(P, fill=fill + (a,))

    def ell(self, x, y, rx, ry, fill, alpha=1.0, ink=None, iw=0):
        s = self.ss
        a = int(clamp(alpha) * 255)
        if ink is not None and iw > 0:
            self.d.ellipse([(x - rx - iw) * s, (y - ry - iw) * s, (x + rx + iw) * s, (y + ry + iw) * s], fill=ink + (a,))
        self.d.ellipse([(x - rx) * s, (y - ry) * s, (x + rx) * s, (y + ry) * s], fill=fill + (a,))

    def line(self, pts, w, fill, alpha=1.0, cap=True):
        s = self.ss
        P = [(x * s, y * s) for x, y in pts]
        a = int(clamp(alpha) * 255)
        self.d.line(P, fill=fill + (a,), width=max(1, int(w * s)))
        if cap:
            r = w * s / 2.0
            for (x, y) in (P[0], P[-1]):
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=fill + (a,))

    def out(self):
        return self.im.reduce(self.ss) if self.ss > 1 else self.im


def _fparam(p, k, d):
    v = p.get(k, d)
    return d if v is None else v


def _fx_sparks(f, t, p, dur):
    n = int(24 * float(p.get("amp", 1)) + 4)
    rng = np.random.RandomState(int(p.get("seed", 1)))
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    cols = [hx(c) for c in p["colors"]] if p.get("colors") else [(255, 224, 110), (255, 160, 50), (255, 245, 200)]
    spread = float(p.get("spread", 360))
    base = float(p.get("dir", -90))
    scale = f.w / 720.0
    for i in range(n):
        a = math.radians(base + rng.uniform(-spread / 2, spread / 2))
        v = rng.uniform(280, 900) * float(p.get("amp", 1)) ** .5 * scale
        life = rng.uniform(.35, .9) * max(dur, .6) * 0.9
        if t > life:
            continue
        tau = t
        x = x0 + math.cos(a) * v * tau
        y = y0 + math.sin(a) * v * tau + 0.5 * 1500 * scale * tau * tau
        vx, vy = math.cos(a) * v, math.sin(a) * v + 1500 * scale * tau
        sp = math.hypot(vx, vy) + 1e-6
        ln = clamp(sp * 0.035, 6, 60 * scale)
        k = 1 - tau / life
        c = cols[i % len(cols)]
        w = (3 + 4 * k) * scale
        f.line([(x - vx / sp * ln, y - vy / sp * ln), (x, y)], w, c, alpha=clamp(k * 1.6))
        if i % 3 == 0:
            f.ell(x, y, 2.5 * scale * (1 + k), 2.5 * scale * (1 + k), (255, 252, 230), alpha=clamp(k * 1.5))
    if t < 0.12:
        r = (14 + t * 400) * scale
        f.poly(star_pts(x0, y0, r, 4, .25, 0), (255, 246, 210), alpha=1 - t / 0.12)


def _fx_dust(f, t, p, dur):
    n = int(8 + 6 * float(p.get("amp", 1)))
    rng = np.random.RandomState(int(p.get("seed", 2)))
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .8))
    c0 = hx(p["color"]) if p.get("color") else (226, 208, 184)
    sc = f.w / 720.0
    u = t / max(dur, 1e-3)
    for i in range(n):
        side = rng.uniform(-1, 1)
        dx = side * (30 + 190 * sstep(u * 1.3)) * sc * rng.uniform(.5, 1)
        dy = -rng.uniform(10, 90) * sstep(u) * sc - rng.uniform(0, 12) * sc
        r = (16 + rng.uniform(0, 26)) * (0.5 + 1.1 * sstep(u)) * sc
        al = clamp(1 - u) ** 1.2 * 0.85 * clamp(u * 12)
        c = mixc(c0, (255, 248, 236), rng.uniform(0, .4))
        f.ell(x0 + dx, y0 + dy, r, r * .78, c, alpha=al, ink=dark(c0, .6), iw=1.5 * sc)


def _fx_stars(f, t, p, dur):
    n = int(10 * float(p.get("amp", 1)) + 3)
    rng = np.random.RandomState(int(p.get("seed", 3)))
    cx, cy = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    rw, rh = float(p.get("w", .6)) * f.w, float(p.get("h", .5)) * f.h
    c = hx(p["color"]) if p.get("color") else (255, 238, 170)
    sc = f.w / 720.0
    for i in range(n):
        x = cx + rng.uniform(-.5, .5) * rw
        y = cy + rng.uniform(-.5, .5) * rh
        t0 = rng.uniform(0, .5) * dur
        life = rng.uniform(.35, .6) * dur
        tt = t - t0
        if tt < 0 or tt > life:
            continue
        u = tt / life
        r = (12 + rng.uniform(0, 22)) * sc * math.sin(math.pi * u)
        f.poly(star_pts(x, y, r, 4, .28, rng.uniform(-10, 10) - 90), c, alpha=1.0, ink=PLUM, iw=1.2 * sc)


def _fx_rings(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    n = int(p.get("n", 3))
    c = hx(p["color"]) if p.get("color") else (255, 255, 255)
    sc = f.w / 720.0
    R = float(p.get("r", 220)) * sc * float(p.get("amp", 1)) ** .5
    squash = float(p.get("squash", 1.0))
    for i in range(n):
        u = (t / max(dur, 1e-3) - i * 0.14)
        if u <= 0 or u >= 1:
            continue
        r = R * (1 - (1 - u) ** 2.2)
        w = max(2.0, (14 - 11 * u) * sc)
        pts = [(x0 + r * math.cos(a), y0 + r * squash * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 64)]
        f.line(pts, w + 3 * sc, PLUM, alpha=(1 - u) * .8, cap=False)
        f.line(pts, w, c, alpha=(1 - u) ** .8, cap=False)


def _fx_splash(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .6))
    sc = f.w / 720.0 * 1.4
    amp = float(p.get("amp", 1))
    rng = np.random.RandomState(int(p.get("seed", 4)))
    foam = hx(p["color"]) if p.get("color") else (240, 253, 255)
    deep = (26, 127, 174)
    n = int(12 * amp + 5)
    u = t / max(dur, 1e-3)
    # основание: расходящееся эллиптическое кольцо
    rb = (30 + 150 * sstep(u * 1.2)) * sc * amp ** .5
    f.ell(x0, y0, rb, rb * .22, foam, alpha=clamp(1 - u * 1.1), ink=PLUM, iw=2 * sc)
    for i in range(n):
        a = math.radians(-90 + rng.uniform(-62, 62))
        v = rng.uniform(380, 820) * sc * amp ** .5
        tt = t * 1.0
        x = x0 + math.cos(a) * v * tt
        y = y0 + math.sin(a) * v * tt + 0.5 * 1700 * sc * tt * tt
        vy = math.sin(a) * v + 1700 * sc * tt
        vx = math.cos(a) * v
        if y > y0 + 6 * sc and vy > 0:
            continue
        r = rng.uniform(5, 12) * sc * (1 - .4 * u)
        ang = math.degrees(math.atan2(vx, -vy))
        f.poly(drop_pts(x, y, r, ang), foam, alpha=clamp(1.6 - 1.6 * u), ink=PLUM, iw=1.6 * sc)
    # корона из столбиков
    for i, o_ in enumerate((-.7, -.25, .2, .65)):
        h_ = (60 + 90 * (1 - abs(o_))) * math.sin(math.pi * clamp(u * 1.4)) * sc * amp ** .5
        if h_ < 2:
            continue
        f.poly([(x0 + o_ * 70 * sc - 14 * sc, y0), (x0 + o_ * 90 * sc, y0 - h_), (x0 + o_ * 70 * sc + 14 * sc, y0)],
               foam, alpha=clamp(1.4 - u * 1.4), ink=PLUM, iw=1.6 * sc)
    f.ell(x0, y0 + 5 * sc, rb * .85, rb * .16, deep, alpha=clamp(.5 - u * .5))


def _fx_rust(f, t, p, dur):
    n = int(14 * float(p.get("amp", 1)) + 4)
    rng = np.random.RandomState(int(p.get("seed", 5)))
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    sc = f.w / 720.0
    cols = [(170, 96, 50), (138, 74, 44), (204, 128, 70), (112, 62, 46)]
    for i in range(n):
        vx = rng.uniform(-160, 160) * sc
        vy = rng.uniform(-260, 40) * sc
        x = x0 + rng.uniform(-30, 30) * sc + vx * t
        y = y0 + vy * t + 0.5 * 1800 * sc * t * t
        r = rng.uniform(4, 11) * sc
        nv = rng.randint(5, 8)
        ph = rng.uniform(0, 6.28)
        spin = rng.uniform(-9, 9)
        pts = [(x + (r * (0.6 + 0.4 * ((j * 7 + i) % 3 / 2.0))) * math.cos(ph + spin * t + 2 * math.pi * j / nv),
                y + (r * (0.6 + 0.4 * ((j * 7 + i) % 3 / 2.0))) * math.sin(ph + spin * t + 2 * math.pi * j / nv)) for j in range(nv)]
        f.poly(pts, cols[i % 4], alpha=clamp(1.5 * (1 - t / max(dur, 1e-3))), ink=PLUM, iw=1.2 * sc)


def _fx_rays(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .3))
    n = int(p.get("n", 14))
    c = hx(p["color"]) if p.get("color") else (255, 238, 170)
    u = t / max(dur, 1e-3)
    env = math.sin(math.pi * clamp(u)) ** 0.7
    R = math.hypot(f.w, f.h) * 1.1
    rot = float(p.get("spin", 14)) * t
    for i in range(n):
        a = math.radians(rot + i * 360.0 / n)
        wd = math.radians(360.0 / n * 0.22)
        pts = [(x0, y0), (x0 + R * math.cos(a - wd), y0 + R * math.sin(a - wd)), (x0 + R * math.cos(a + wd), y0 + R * math.sin(a + wd))]
        f.poly(pts, c, alpha=0.15 * env * float(p.get("amp", 1)))


def _fx_zzz(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    sc = f.w / 720.0
    c = hx(p["color"]) if p.get("color") else (176, 184, 255)
    fnt = None
    for i in range(3):
        t0 = i * dur * 0.22
        tt = t - t0
        life = dur * 0.7
        if tt < 0 or tt > life:
            continue
        u = tt / life
        size = (85 + 50 * i + 60 * u) * sc
        x = x0 + (i * 34 + 24 * math.sin(u * 5 + i)) * sc
        y = y0 - u * 200 * sc - i * 40 * sc
        tmp = Image.new("RGBA", (int(size * 3), int(size * 3)), (0, 0, 0, 0))
        td = ImageDraw.Draw(tmp)
        fn = _font(size * 2)
        td.text((tmp.size[0] / 2.0, tmp.size[1] / 2.0), "Z", font=fn, fill=c + (255,), anchor="mm",
                stroke_width=max(2, int(size * .11)), stroke_fill=PLUM + (255,)) if _safe_anchor() else \
            td.text((tmp.size[0] / 3.0, tmp.size[1] / 3.0), "Z", font=fn, fill=c + (255,))
        tmp = tmp.rotate(-12 + i * 12, resample=Image.BICUBIC)
        tmp = tmp.resize((max(1, int(tmp.size[0] / 2.0)), max(1, int(tmp.size[1] / 2.0))), Image.LANCZOS)
        al = clamp(u * 6) * clamp((1 - u) * 3)
        tmp.putalpha(tmp.getchannel("A").point(lambda v, a=al: int(v * a)))
        small = f.im.reduce(1)
        f.im.alpha_composite(_up(tmp, f.ss), (int((x - tmp.size[0] / 2.0) * f.ss), int((y - tmp.size[1] / 2.0) * f.ss)))


def _safe_anchor():
    return hasattr(ImageDraw.ImageDraw, "textbbox")


def _up(im, ss):
    if ss == 1:
        return im
    return im.resize((im.size[0] * ss, im.size[1] * ss), Image.BICUBIC)


def _fx_flash(f, t, p, dur):
    c = hx(p["color"]) if p.get("color") else (255, 255, 255)
    u = t / max(dur, 1e-3)
    a = clamp(float(p.get("amp", 1)) * (1 - u) ** 2.2)
    f.d.rectangle([0, 0, f.im.size[0], f.im.size[1]], fill=c + (int(a * 255),))


def _fx_confetti(f, t, p, dur):
    n = int(50 * float(p.get("amp", 1)) + 10)
    rng = np.random.RandomState(int(p.get("seed", 6)))
    sc = f.w / 720.0
    cols = [(255, 90, 120), (255, 206, 70), (90, 200, 255), (130, 230, 130), (190, 130, 255), (255, 150, 60)]
    burst = p.get("burst", False)
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .35))
    for i in range(n):
        if burst:
            a = math.radians(-90 + rng.uniform(-70, 70))
            v = rng.uniform(300, 900) * sc
            x = x0 + math.cos(a) * v * t * (1 - 0.3 * t)
            y = y0 + math.sin(a) * v * t + 0.5 * 1100 * sc * t * t
        else:
            xs = rng.uniform(0, f.w)
            t0 = rng.uniform(0, 0.4) * dur
            tt = max(0.0, t - t0)
            x = xs + math.sin(tt * rng.uniform(3, 6) + i) * 26 * sc
            y = -30 * sc + tt * rng.uniform(300, 600) * sc
        sz = rng.uniform(8, 15) * sc
        ang = rng.uniform(0, 6.28) + t * rng.uniform(-9, 9)
        w_ = sz * (0.35 + 0.65 * abs(math.cos(ang * 1.7)))
        pts = rot_pts([(x - w_, y - sz * .5), (x + w_, y - sz * .5), (x + w_, y + sz * .5), (x - w_, y + sz * .5)], x, y, math.degrees(ang))
        f.poly(pts, cols[i % 6], alpha=clamp((1 - t / max(dur, 1e-3)) * 3))


def _fx_sweat(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .35))
    sc = f.w / 720.0
    u = t / max(dur, 1e-3)
    for i, (dx, vx, vy) in enumerate(((-60, -190, -330), (60, 210, -300), (-85, -260, -150), (85, 280, -170))):
        t0 = i * 0.06 * dur
        tt = t - t0
        if tt < 0 or tt > dur * .8:
            continue
        x = x0 + dx * sc + vx * sc * tt
        y = y0 + vy * sc * tt + 0.5 * 1400 * sc * tt * tt
        vyy = vy * sc + 1400 * sc * tt
        ang = math.degrees(math.atan2(vx * sc, -vyy))
        f.poly(drop_pts(x, y, 14 * sc, ang), (170, 220, 255), alpha=clamp(1 - tt / (dur * .8)), ink=PLUM, iw=1.8 * sc)


def _fx_shake(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    sc = f.w / 720.0
    n = int(p.get("n", 10))
    seed = int(t * 15)
    rng = np.random.RandomState(int(p.get("seed", 7)) + seed)
    r0, r1 = float(p.get("r0", 150)) * sc, float(p.get("r1", 230)) * sc
    c = hx(p["color"]) if p.get("color") else (255, 244, 222)
    env = clamp(1 - t / max(dur, 1e-3) * .6) * float(p.get("amp", 1))
    for i in range(n):
        a = 2 * math.pi * i / n + rng.uniform(-.12, .12)
        ra = r0 + rng.uniform(0, 30) * sc
        rb = r1 * rng.uniform(.8, 1.0)
        f.line([(x0 + ra * math.cos(a), y0 + ra * math.sin(a)), (x0 + rb * math.cos(a), y0 + rb * math.sin(a))],
               (5 + 3 * env) * sc, c, alpha=clamp(env * 1.3))


def _fx_glow(f, t, p, dur):
    x0, y0 = f.w * float(p.get("x", .5)), f.h * float(p.get("y", .5))
    sc = f.w / 720.0
    R = float(p.get("r", 300)) * sc
    c = hx(p["color"]) if p.get("color") else (140, 170, 255)
    hz = float(p.get("hz", 1.4))
    pulse = 0.5 + 0.5 * math.sin(2 * math.pi * hz * t)
    env = sstep(t / max(0.15, dur * .15)) * sstep((dur - t) / max(0.15, dur * .15))
    rr = R * (0.85 + 0.2 * pulse)
    a = (0.25 + 0.45 * pulse) * env * float(p.get("amp", 1))
    s = f.ss
    Rp = int(rr * s)
    if Rp < 3:
        return
    # ограничим размер для скорости: градиент считается на 1/2 и растягивается
    q = 2
    n = Rp * 2 // q
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    d = np.sqrt((xx - n / 2.0) ** 2 + (yy - n / 2.0) ** 2) / (n / 2.0)
    arr = np.zeros((n, n, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = c
    arr[..., 3] = (np.clip(1 - d, 0, 1) ** 2 * a * 255).astype(np.uint8)
    g = Image.fromarray(arr, "RGBA").resize((Rp * 2, Rp * 2), Image.BILINEAR)
    f.im.alpha_composite(g, (int(x0 * s) - Rp, int(y0 * s) - Rp)) if (
        int(x0 * s) - Rp >= 0 and int(y0 * s) - Rp >= 0) else _paste_clip(f.im, g, int(x0 * s) - Rp, int(y0 * s) - Rp)


def _paste_clip(dst, src, x, y):
    layer = Image.new("RGBA", dst.size, (0, 0, 0, 0))
    layer.paste(src, (x, y))
    dst.alpha_composite(layer)


_FX = {"sparks": _fx_sparks, "dust": _fx_dust, "stars": _fx_stars, "rings": _fx_rings, "splash": _fx_splash,
       "rust_crumbs": _fx_rust, "rays": _fx_rays, "zzz": _fx_zzz, "flash": _fx_flash, "confetti": _fx_confetti,
       "sweat": _fx_sweat, "shake_lines": _fx_shake, "glow_pulse": _fx_glow}
_FX_DUR = {"sparks": 1.0, "dust": 0.8, "stars": 1.2, "rings": 0.9, "splash": 0.9, "rust_crumbs": 1.0, "rays": 1.6,
           "zzz": 2.4, "flash": 0.25, "confetti": 2.0, "sweat": 0.7, "shake_lines": 0.5, "glow_pulse": 2.0}


def draw_fx(kind, t, params=None, size=(720, 1280)):
    """Полноразмерный RGBA-слой эффекта; t отсчитывается от начала эффекта; вне [0,dur] - пусто."""
    p = dict(params or {})
    kk = nearest_fx(kind)
    W, H = int(size[0]), int(size[1])
    dur = float(p.get("dur") or _FX_DUR[kk])
    if dur <= 0 or t < 0 or t > dur:
        return Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ss = 1 if kk in ("flash", "glow_pulse") else 2
    f = _F((W, H), ss)
    try:
        _FX[kk](f, float(t), p, dur)
    except Exception:
        pass
    return f.out()


# ======================================================================
#                                ГРЕЙД
# ======================================================================
KNOTS = (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0)

# кривая (y в узлах), насыщенность тени/середины/света, тинт (RGB, доли 0..1), виньетка (k, r0),
# чёрная точка, k - множитель amount по умолчанию (golden: 0.8 по grade.md)
GRADES = {
    "day": {"curve": (0.0, 0.1828, 0.3812, 0.6605, 0.8814, 0.9631, 1.0), "sat": (0.98, 1.27, 1.45),
            "tint": ((0.0, 0.0, 0.0), (-0.010, -0.002, 0.014), (-0.004, 0.0, 0.010)),
            "vig": (0.10, 0.45), "bp": (35, 19, 20), "k": 1.0},
    "golden": {"curve": (0.0, 0.1877, 0.4017, 0.6754, 0.8750, 0.9582, 1.0), "sat": (0.83, 0.88, 1.70),
               "tint": ((0.034, -0.012, 0.050), (0.012, -0.010, 0.032), (0.0, 0.0, 0.0)),
               "vig": (0.16, 0.40), "bp": (40, 20, 26), "k": 0.8},
    "warm": {"curve": (0.0, 0.17, 0.37, 0.64, 0.87, 0.96, 1.0), "sat": (1.0, 1.15, 1.25),
             "tint": ((0.020, 0.004, -0.010), (0.028, 0.008, -0.026), (0.020, 0.008, -0.012)),
             "vig": (0.12, 0.42), "bp": (38, 21, 20), "k": 1.0},
    "night": {"curve": (0.0, 0.075, 0.20, 0.43, 0.67, 0.85, 0.96), "sat": (0.95, 0.95, 0.85),
              "tint": ((-0.020, -0.006, 0.050), (-0.010, 0.000, 0.034), (-0.012, 0.004, 0.030)),
              "vig": (0.24, 0.34), "bp": (22, 16, 38), "k": 1.0},
    "gray": {"curve": (0.0, 0.12, 0.30, 0.55, 0.79, 0.92, 0.98), "sat": (0.30, 0.30, 0.30),
             "tint": ((0.0, 0.0, 0.01), (0.0, 0.0, 0.004), (0.004, 0.0, 0.0)),
             "vig": (0.14, 0.40), "bp": (34, 30, 34), "k": 1.0},
    "cold_blue": {"curve": (0.0, 0.11, 0.28, 0.52, 0.77, 0.92, 0.99), "sat": (1.0, 1.0, 0.9),
                  "tint": ((-0.025, 0.0, 0.055), (-0.030, 0.004, 0.040), (-0.020, 0.008, 0.026)),
                  "vig": (0.18, 0.38), "bp": (22, 20, 36), "k": 1.0},
    "red_alert": {"curve": (0.0, 0.09, 0.24, 0.47, 0.72, 0.88, 0.97), "sat": (1.15, 1.20, 1.05),
                  "tint": ((0.080, -0.030, -0.040), (0.090, -0.050, -0.070), (0.070, -0.040, -0.070)),
                  "vig": (0.30, 0.30), "bp": (46, 12, 16), "k": 1.0},
}
_GALIAS = {"cold": "cold_blue", "blue": "cold_blue", "red": "red_alert", "alert": "red_alert", "sunset": "golden",
           "dusk": "golden", "bw": "gray", "grey": "gray", "none": None, "": None}


def nearest_grade(name):
    n = str(name).strip().lower()
    if n in GRADES:
        return n
    if n in _GALIAS:
        return _GALIAS[n]
    for g in GRADES:
        if g in n or n in g:
            return g
    return "day"


def _pchip_lut(ys, n=1024):
    """монотонная кубическая кривая Эрмита (Fritsch-Carlson) через KNOTS"""
    x = np.array(KNOTS, np.float64)
    y = np.array(ys, np.float64)
    h = np.diff(x)
    d = np.diff(y) / h
    m = np.zeros(len(x))
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            m[i] = (h[i - 1] + h[i]) / ((h[i - 1] / d[i] + h[i] / d[i - 1]) * 1.0) * (1.0) if False else \
                2 * d[i - 1] * d[i] / (d[i - 1] + d[i])
    for i in range(len(d)):
        if d[i] == 0:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            s = a * a + b * b
            if s > 9:
                tt = 3.0 / math.sqrt(s)
                m[i], m[i + 1] = tt * a * d[i], tt * b * d[i]
    xs = np.linspace(0, 1, n)
    idx = np.clip(np.searchsorted(x, xs, side="right") - 1, 0, len(h) - 1)
    u = (xs - x[idx]) / h[idx]
    h00 = 2 * u ** 3 - 3 * u ** 2 + 1
    h10 = u ** 3 - 2 * u ** 2 + u
    h01 = -2 * u ** 3 + 3 * u ** 2
    h11 = u ** 3 - u ** 2
    out = h00 * y[idx] + h10 * h[idx] * m[idx] + h01 * y[idx + 1] + h11 * h[idx] * m[idx + 1]
    return np.clip(out, 0, 1).astype(np.float32)


_lut_cache = {}
_vig_cache = {}


def _vig_r(w, h):
    key = (w, h)
    r = _vig_cache.get(key)
    if r is None:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        r = np.sqrt(((xx - (w - 1) / 2.0) / (w / 2.0)) ** 2 + ((yy - (h - 1) / 2.0) / (h / 2.0)) ** 2) / math.sqrt(2.0)
        if len(_vig_cache) > 4:
            _vig_cache.clear()
        _vig_cache[key] = r
    return r


def grade(img, name="day", amount=1.0, vignette=True):
    """Цветовой грейд RGB-кадра: кривая -> насыщенность по зонам -> тинт -> виньетка -> чёрная точка."""
    gn = nearest_grade(name)
    if gn is None:
        return img.convert("RGB")
    g = GRADES[gn]
    src = img.convert("RGB")
    a = np.asarray(src, np.float32) / 255.0
    lut = _lut_cache.get(gn)
    if lut is None:
        lut = _pchip_lut(g["curve"])
        _lut_cache[gn] = lut
    idx = np.clip(a * 1023.0 + 0.5, 0, 1023).astype(np.int32)
    c = lut[idx]
    y = (c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722)[..., None]
    ws = 1.0 - np.clip((y - 0.15) / 0.35, 0, 1)
    wh = np.clip((y - 0.5) / 0.35, 0, 1)
    ws = ws * ws * (3 - 2 * ws)
    wh = wh * wh * (3 - 2 * wh)
    wm = np.clip(1.0 - ws - wh, 0, 1)
    sat = ws * g["sat"][0] + wm * g["sat"][1] + wh * g["sat"][2]
    c = y + (c - y) * sat
    ts, tm, th = [np.array(v, np.float32).reshape(1, 1, 3) for v in g["tint"]]
    c = c + ws * ts + wm * tm + wh * th
    c = np.clip(c, 0, 1)
    if vignette:
        k, r0 = g["vig"]
        r = _vig_r(src.size[0], src.size[1])
        v = 1.0 - k * (lambda z: z * z * (3 - 2 * z))(np.clip((r - r0) / (1.0 - r0), 0, 1))
        c = c * v[..., None]
    bp = np.array(g["bp"], np.float32).reshape(1, 1, 3) / 255.0
    c = bp + (1.0 - bp) * c
    am = float(amount) * g.get("k", 1.0)
    out = a + (c - a) * am
    return Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


# ======================================================================
#                              САМОТЕСТ
# ======================================================================
def _bg_grad(w, h, top=(70, 80, 130), bot=(40, 36, 78)):
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    arr = np.array(top, np.float32) * (1 - ys) + np.array(bot, np.float32) * ys
    arr = np.repeat(arr, w, axis=1)
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")


def _props_sheet(out_png):
    items = [
        ("phone feed", "phone", {"screen": "feed", "scroll": 1}), ("phone settings", "phone", {"screen": "settings"}),
        ("phone display", "phone", {"screen": "display"}), ("phone ns_off", "phone", {"screen": "nightshift_off"}),
        ("phone ns_on", "phone", {"screen": "nightshift_on"}), ("phone notif", "phone", {"screen": "notification"}),
        ("phone send", "phone", {"screen": "send"}), ("phone blank", "phone", {"screen": "blank"}),
        ("alarm", "alarm_clock", {"time": "08:00"}), ("alarm ring", "alarm_clock", {"time": "07:00", "ringing": True}),
        ("clock ?", "clock_face", {"time": "11:58", "question": True, "moon": True, "hand_ticks": True}),
        ("wall_clock", "wall_clock", {"time": "03:20"}),
        ("flask 100", "battery_flask", {"pct": 100}), ("flask 45", "battery_flask", {"pct": 45}),
        ("flask 12", "battery_flask", {"pct": 12}), ("flask 0", "battery_flask", {"pct": 0}),
        ("brain awake", "brain", {"mood": "awake"}), ("brain sleepy", "brain", {"mood": "sleepy"}),
        ("brain shock", "brain", {"mood": "shock"}), ("eye", "eye", {"pupil_dx": .1}),
        ("eye red", "eye", {"red": 1, "pupil_dx": -.2}), ("eye lid", "eye", {"lid": .6}),
        ("moon", "moon", {"face": True}), ("sun_burst", "sun_burst", {}),
        ("blue_waves", "blue_waves", {"dir": 0}), ("toggle off", "toggle", {"on": False}),
        ("toggle on", "toggle", {"on": True, "moon": True}), ("send_plane", "send_plane", {}),
        ("notification", "notification_card", {}), ("sign", "sign", {"text": "ОСТОРОЖНО МОСТ"}),
        ("hammer", "hammer", {"angle": 25}), ("chain", "chain", {"sag": 1}),
        ("chain snap", "chain", {"snap": 1, "links": 7}), ("bolt", "bolt", {"rust": True}),
        ("bolt crack", "bolt", {"crack": 1}), ("bolt broken", "bolt", {"broken": True}),
        ("planks", "planks", {}), ("boots", "boots", {"lift": .7, "mud": True}),
        ("thought moon", "thought_bubble", {"icon": "moon"}), ("thought txt", "thought_bubble", {"text": "?!"}),
        ("zzz", "icon_zzz", {}), ("arrow", "arrow", {}), ("question", "question_mark", {}),
        ("stars_row", "stars_row", {"n": 3}), ("tooltip", "tooltip_icon", {"glyph": "!"}),
        ("heart", "heart", {}), ("check", "check", {}), ("cross", "cross", {}),
    ]
    cw, ch, cols = 250, 330, 8
    rows = (len(items) + cols - 1) // cols
    sheet = _bg_grad(cw * cols, ch * rows)
    d = ImageDraw.Draw(sheet)
    for i, (lab, kind, opt) in enumerate(items):
        x, y = (i % cols) * cw, (i // cols) * ch
        im = draw_prop(kind, opt, 280, t=0.55 + i * 0.01)
        im.thumbnail((cw - 14, ch - 40), Image.LANCZOS)
        sheet.alpha_composite(im, (x + (cw - im.size[0]) // 2, y + 6 + (ch - 40 - im.size[1]) // 2))
        d.text((x + 6, y + ch - 24), lab, fill=(255, 255, 255, 255), font=_font(14))
    d_dir = os.path.dirname(out_png)
    if d_dir and not os.path.isdir(d_dir):
        os.makedirs(d_dir)
    sheet.convert("RGB").save(out_png)


def _fx_sheet(out_png):
    samples = {"sparks": (0.05, 0.2, 0.45, 0.8), "dust": (0.1, 0.3, 0.5, 0.7), "stars": (0.2, 0.5, 0.8, 1.0),
               "rings": (0.1, 0.3, 0.5, 0.7), "splash": (0.1, 0.25, 0.45, 0.7), "rust_crumbs": (0.1, 0.3, 0.5, 0.8),
               "rays": (0.3, 0.7, 1.0, 1.4), "zzz": (0.6, 1.0, 1.5, 2.0), "flash": (0.0, 0.06, 0.12, 0.2),
               "confetti": (0.3, 0.7, 1.2, 1.7), "sweat": (0.1, 0.25, 0.4, 0.55),
               "shake_lines": (0.0, 0.1, 0.2, 0.3), "glow_pulse": (0.3, 0.8, 1.2, 1.7)}
    pa = {"sparks": {"x": .5, "y": .55, "amp": 1.2}, "dust": {"x": .5, "y": .6}, "stars": {"x": .5, "y": .5},
          "rings": {"x": .5, "y": .5}, "splash": {"x": .5, "y": .65}, "rust_crumbs": {"x": .5, "y": .4},
          "rays": {"x": .5, "y": .3}, "zzz": {"x": .35, "y": .6}, "flash": {}, "confetti": {"burst": True},
          "sweat": {"x": .5, "y": .5}, "shake_lines": {"x": .5, "y": .5}, "glow_pulse": {"x": .5, "y": .5}}
    tw, th = 180, 320
    keys = list(FX_KINDS)
    sheet = Image.new("RGB", (tw * 4, th * len(keys)), (0, 0, 0))
    for r, k in enumerate(keys):
        for cI, tt in enumerate(samples[k]):
            bg = _bg_grad(720, 1280, (62, 74, 120), (38, 30, 70))
            bg.alpha_composite(draw_fx(k, tt, pa[k]))
            sheet.paste(bg.convert("RGB").resize((tw, th), Image.LANCZOS), (cI * tw, r * th))
    sheet.save(out_png)


def _grade_sheet(out_png):
    base = Image.new("RGB", (360, 640), (0, 0, 0))
    ys = np.linspace(0, 1, 640, dtype=np.float32)[:, None, None]
    sky = np.array((89, 151, 226), np.float32) * (1 - ys) + np.array((159, 182, 230), np.float32) * ys
    arr = np.repeat(sky, 360, axis=1)
    arr[420:] = (200, 160, 110)
    base = Image.fromarray(arr.astype(np.uint8), "RGB")
    d = ImageDraw.Draw(base)
    d.ellipse([130, 260, 230, 360], fill=(238, 134, 176))
    d.rectangle([40, 440, 140, 600], fill=(60, 80, 200))
    d.rectangle([220, 450, 320, 600], fill=(80, 190, 120))
    names = ["(orig)"] + list(GRADES.keys())
    sheet = Image.new("RGB", (360 * len(names) // 2 + 0, 640 // 2), (0, 0, 0))
    for i, n in enumerate(names):
        im = base if i == 0 else grade(base, n)
        sheet.paste(im.resize((180, 320), Image.LANCZOS), (i * 180, 0))
    sheet.save(out_png)


def selftest(out_dir=None):
    out_dir = out_dir or os.path.join(HERE, "_tests")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    _props_sheet(os.path.join(out_dir, "props_sheet.png"))
    _fx_sheet(os.path.join(out_dir, "fx_sheet.png"))
    _grade_sheet(os.path.join(out_dir, "grade_sheet.png"))
    return out_dir


if __name__ == "__main__":
    import time
    t0 = time.time()
    print(selftest())
    print("%.1f s" % (time.time() - t0))
