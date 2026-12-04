# -*- coding: utf-8 -*-
"""anim2d: 2D-мультфильм для NBS SOFT.

Векторные персонажи с эмоциями, морганием, жестами и ртом под озвучку, инфографика (плашки, счётчик,
графики, иконки, карта, окно комментария, доска), фоны со звёздами и пузырями. Всё рисуется кодом:
без ИИ-картинок и без платных сервисов. Совместимо с Python 3.8.
"""
import math, random, re, subprocess, os, sys, json, array
from collections import OrderedDict
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FPS = 30
GOLD = (245, 166, 35)
WHITE = (255, 255, 255)
PALETTE = ["#F5A623", "#2F6FDE", "#1FB5A0", "#E0508B", "#7B57D6", "#D9473F", "#4CAF50", "#8A93A5"]
EXPRS = ["neutral", "happy", "laugh", "sad", "cry", "shocked", "worried", "angry", "sleepy", "thinking", "smirk", "scared"]
GESTURES = ["idle", "wave", "point", "shrug", "raise", "cheer", "think", "sad", "scared", "walk", "run"]
BGS = ["night", "space", "room", "paper", "classroom", "street", "ocean", "sunset", "map", "white"]
SHOTS = ["full", "medium", "close"]
ICONS = ["infinity", "clock", "earth", "dna", "bone", "heart", "check", "cross", "question", "hourglass", "sun", "star", "coin", "bulb"]
ELEMENTS = ["title", "tag", "counter", "chart", "icon", "ring", "comment", "map", "chalk", "bars", "arrow"]


# ------------------------------------------------------------------ мелочи
def hex2rgb(h):
    if isinstance(h, (tuple, list)):
        return tuple(int(v) for v in h[:3])
    h = str(h).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return GOLD


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(t):
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_io(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_back(t, s=1.9):
    t = clamp(t) - 1
    return t * t * ((s + 1) * t + s) + 1


_FONTS = {}
_FONT_NAMES = ["arialbd.ttf", "Arial Bold.ttf", "segoeuib.ttf", "tahomabd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf",
               "NotoSans-Bold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
               "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
               "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"]


def font(size):
    size = max(8, int(size))
    if size not in _FONTS:
        f = None
        for n in _FONT_NAMES:
            try:
                f = ImageFont.truetype(n, size)
                break
            except Exception:
                continue
        if f is None:
            try:
                f = ImageFont.load_default(size)
            except TypeError:
                f = ImageFont.load_default()
        _FONTS[size] = f
    return _FONTS[size]


def text_w(s, size):
    try:
        return font(size).getlength(s)
    except Exception:
        return len(s) * size * 0.6


def sprite(w, h, fn, k=3):
    """Рисует картинку со сглаживанием: в k раз крупнее, потом уменьшает."""
    w, h = max(2, int(w)), max(2, int(h))
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    fn(ImageDraw.Draw(im), k)
    return im.resize((w, h), Image.LANCZOS)


class LRU(object):
    def __init__(self, budget=320 * 1024 * 1024):
        self.d, self.size, self.budget = OrderedDict(), 0, budget

    def get(self, key):
        if key in self.d:
            self.d.move_to_end(key)
            return self.d[key]
        return None

    def put(self, key, im):
        self.d[key] = im
        self.size += im.width * im.height * 4
        while self.size > self.budget and len(self.d) > 4:
            _, old = self.d.popitem(last=False)
            self.size -= old.width * old.height * 4


SPRITES = LRU()


def thick_line(d, pts, w, fill, k=1):
    d.line(pts, fill=fill, width=int(w), joint="curve")
    r = w / 2.0
    for (x, y) in (pts[0], pts[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


# ------------------------------------------------------------------ фоны
def _vgrad(W, H, c1, c2):
    g = Image.linear_gradient("L").resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), c2), Image.new("RGB", (W, H), c1), g)


def _rgrad(base, c_in, c_out, cx=0.5, cy=0.5, r=0.7):
    W, H = base.size
    m = Image.radial_gradient("L").resize((max(2, int(W * 2 * r)), max(2, int(H * 2 * r))), Image.BILINEAR)
    full = Image.new("L", (W, H), 255)
    full.paste(m, (int(cx * W - m.width / 2), int(cy * H - m.height / 2)))
    return Image.composite(Image.new("RGB", (W, H), c_out), Image.new("RGB", (W, H), c_in), full)


def make_bg(kind, W, H, seed=1):
    """Фон крупнее кадра на 12%, чтобы можно было сдвигать (параллакс)."""
    BW, BH = int(W * 1.12), int(H * 1.12)
    rnd = random.Random(seed)
    if kind in ("night", "space"):
        c_in = (28, 40, 110) if kind == "night" else (60, 36, 120)
        im = _rgrad(Image.new("RGB", (BW, BH)), c_in, (6, 10, 40) if kind == "night" else (8, 6, 30), 0.5, 0.55, 0.85)
        if kind == "space":
            glow = _rgrad(Image.new("RGB", (BW, BH)), (255, 120, 60), (0, 0, 0), 0.5, 1.0, 0.5).filter(ImageFilter.GaussianBlur(BH * 0.02))
            from PIL import ImageChops
            im = ImageChops.add(im, shade_img(glow, 0.45))
    elif kind == "room":
        im = _vgrad(BW, BH, (120, 88, 60), (70, 48, 34))
        d = ImageDraw.Draw(im)
        d.rectangle((0, int(BH * 0.82), BW, BH), fill=(54, 38, 28))
        win = Image.new("RGB", (BW, BH), (0, 0, 0))
        ImageDraw.Draw(win).rectangle((int(BW * 0.14), int(BH * 0.12), int(BW * 0.30), int(BH * 0.80)), fill=(238, 214, 168))
        win = win.filter(ImageFilter.GaussianBlur(BH * 0.012))
        from PIL import ImageChops
        im = ImageChops.screen(im, shade_img(win, 0.9))
    elif kind == "classroom":
        im = _vgrad(BW, BH, (214, 232, 222), (178, 206, 192))
        d = ImageDraw.Draw(im)
        d.rectangle((0, int(BH * 0.84), BW, BH), fill=(150, 120, 96))
    elif kind == "street":
        im = _vgrad(BW, BH, (170, 176, 186), (84, 84, 92))
        d = ImageDraw.Draw(im)
        d.rectangle((0, int(BH * 0.38), BW, BH), fill=(96, 96, 104))
        for i in range(7):
            x0 = BW * (0.02 + i * 0.15)
            d.polygon([(x0 + BW * 0.02, BH * 0.52), (x0 + BW * 0.10, BH * 0.52), (x0 + BW * 0.12 + i * 6, BH * 0.78), (x0 - BW * 0.02 + i * 6, BH * 0.78)], fill=(226, 226, 228))
    elif kind == "ocean":
        im = _vgrad(BW, BH, (18, 92, 150), (6, 24, 70))
        rays = Image.new("RGB", (BW, BH), (0, 0, 0))
        dr = ImageDraw.Draw(rays)
        for i in range(5):
            x = BW * (0.1 + i * 0.2)
            dr.polygon([(x, 0), (x + BW * 0.08, 0), (x + BW * 0.22, BH), (x + BW * 0.08, BH)], fill=(28, 60, 70))
        from PIL import ImageChops
        im = ImageChops.add(im, rays.filter(ImageFilter.GaussianBlur(BH * 0.03)))
    elif kind == "sunset":
        im = _rgrad(Image.new("RGB", (BW, BH)), (255, 110, 50), (46, 10, 12), 0.3, 0.55, 0.9)
        ImageDraw.Draw(im).rectangle((0, int(BH * 0.86), BW, BH), fill=(40, 14, 14))
    elif kind == "map":
        im = _vgrad(BW, BH, (206, 232, 214), (186, 214, 198))
    else:   # paper / white
        im = _vgrad(BW, BH, (244, 236, 218), (232, 222, 200)) if kind == "paper" else _vgrad(BW, BH, (248, 244, 236), (236, 232, 222))
        circ = Image.new("RGB", (BW, BH), (0, 0, 0))
        dc = ImageDraw.Draw(circ)
        for _ in range(7):
            r = rnd.randint(int(BH * 0.08), int(BH * 0.2))
            x, y = rnd.randint(0, BW), rnd.randint(0, BH)
            dc.ellipse((x - r, y - r, x + r, y + r), fill=(14, 12, 6))
        from PIL import ImageChops
        im = ImageChops.subtract(im, circ.filter(ImageFilter.GaussianBlur(BH * 0.05)))
    if kind in ("night", "space", "ocean"):
        d = ImageDraw.Draw(im)
        for _ in range(110 if kind != "ocean" else 0):
            x, y, r = rnd.randint(0, BW), rnd.randint(0, int(BH * 0.9)), rnd.choice([1, 1, 1, 2])
            b = rnd.randint(120, 230)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(b, b, min(255, b + 20)))
    return im


def shade_img(im, f):
    return im.point(lambda v: int(v * f))


def make_stars(kind, W, H, seed=2):
    rnd = random.Random(seed)
    n = {"night": 30, "space": 46, "ocean": 22, "sunset": 18}.get(kind, 0)
    return [(rnd.random() * W, rnd.random() * H * (0.9 if kind != "ocean" else 1.0), rnd.uniform(0, 6.28), rnd.uniform(0.7, 1.6), rnd.uniform(0.25, 0.8)) for _ in range(n)]


def draw_particles(d, kind, stars, t, W, H):
    for (x, y, ph, sp, sz) in stars:
        if kind == "ocean":                       # пузырьки поднимаются
            yy = (y - t * 40 * sp) % H
            r = max(2, int(H * 0.006 * (0.6 + sz)))
            d.ellipse((x - r, yy - r, x + r, yy + r), outline=(190, 230, 255), width=2)
        elif kind == "sunset":                    # пыль и искры
            yy = (y - t * 22 * sp) % H
            r = max(1, int(H * 0.003 * (0.6 + sz)))
            d.ellipse((x - r, yy - r, x + r, yy + r), fill=(255, 190, 120))
        else:                                     # мерцание
            b = int(130 + 120 * (0.5 + 0.5 * math.sin(t * 2.2 * sp + ph)))
            r = max(1, int(H * 0.0028 * (0.7 + sz)))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(b, b, min(255, b + 25)))


# ------------------------------------------------------------------ персонаж
SHOT_CFG = {"full": dict(u=0.050, ref="feet", yv=0.90, b=(-6.6, -1.7, 6.6, 10.7)),
            "medium": dict(u=0.088, ref="head", yv=0.34, b=(-5.6, -1.7, 5.6, 7.2)),
            "close": dict(u=0.165, ref="head", yv=0.46, b=(-4.4, -1.7, 4.4, 5.4))}

EXPR_DEF = {  # eye, brow tilt (+ = внутренний край выше), brow lift, mouth
    "neutral": ("dot", 0.0, 0.0, "line"), "happy": ("arch_up", 0.0, 0.12, "smile"), "laugh": ("arch_up", 0.0, 0.18, "laugh"),
    "sad": ("dot", 0.34, 0.0, "frown"), "cry": ("arch_down", 0.36, 0.0, "wave"), "shocked": ("wide", 0.0, 0.34, "O"),
    "worried": ("dot", 0.30, 0.1, "wave"), "angry": ("dot_narrow", -0.34, -0.04, "frown"), "sleepy": ("closed", 0.0, -0.05, "line"),
    "thinking": ("dot", 0.0, 0.1, "side"), "smirk": ("dot_half", -0.1, 0.0, "smirk"), "scared": ("wide", 0.4, 0.28, "owave")}


def draw_face(d, k, cx, cy, R, face, fg=(255, 255, 255), bg=(0, 0, 0), balls=False):
    ex = EXPR_DEF.get(face["expr"], EXPR_DEF["neutral"])
    eye, tilt, lift, mouth = ex
    W = fg
    blink = face.get("blink") and eye in ("dot", "wide", "dot_narrow", "dot_half")
    lx, ly = face.get("look", (0, 0))
    ey = cy - 0.02 * R
    sw = max(2, int(0.085 * R))
    for sgn in (-1, 1):
        ecx = cx + sgn * 0.40 * R + lx * 0.05 * R
        ecy = ey + ly * 0.04 * R
        if blink or eye == "closed":
            thick_line(d, [(ecx - 0.15 * R, ecy), (ecx + 0.15 * R, ecy)], sw, W)
        elif balls and eye in ("dot", "dot_narrow", "dot_half", "wide"):
            rx_, ry_ = (0.21, 0.27) if eye != "dot_narrow" else (0.21, 0.17)
            if eye == "wide":
                rx_, ry_ = 0.25, 0.33
            d.ellipse((ecx - rx_ * R, ecy - ry_ * R, ecx + rx_ * R, ecy + ry_ * R), fill=(255, 255, 255), outline=bg, width=max(1, int(0.045 * R)))
            pr_ = (0.1 if eye != "wide" else 0.07) * R
            px_, py_ = ecx + lx * 0.06 * R, ecy + ly * 0.05 * R + 0.03 * R
            d.ellipse((px_ - pr_, py_ - pr_, px_ + pr_, py_ + pr_), fill=bg)
            d.ellipse((px_ - pr_ * 0.15, py_ - pr_ * 0.7, px_ + pr_ * 0.45, py_ - pr_ * 0.1), fill=(255, 255, 255))
            if eye == "dot_half":
                d.pieslice((ecx - rx_ * R, ecy - ry_ * R, ecx + rx_ * R, ecy + ry_ * R), 180, 360, fill=mix(fg, (255, 255, 255), 0.3))
        elif eye == "dot":
            d.ellipse((ecx - 0.14 * R, ecy - 0.2 * R, ecx + 0.14 * R, ecy + 0.2 * R), fill=W)
        elif eye == "dot_narrow":
            d.ellipse((ecx - 0.15 * R, ecy - 0.12 * R, ecx + 0.15 * R, ecy + 0.12 * R), fill=W)
        elif eye == "dot_half":
            d.ellipse((ecx - 0.14 * R, ecy - 0.19 * R, ecx + 0.14 * R, ecy + 0.19 * R), fill=W)
            d.rectangle((ecx - 0.2 * R, ecy - 0.22 * R, ecx + 0.2 * R, ecy - 0.04 * R), fill=bg)
        elif eye == "wide":
            d.ellipse((ecx - 0.2 * R, ecy - 0.27 * R, ecx + 0.2 * R, ecy + 0.27 * R), fill=W)
            d.ellipse((ecx - 0.07 * R + lx * 0.04 * R, ecy - 0.07 * R, ecx + 0.07 * R + lx * 0.04 * R, ecy + 0.07 * R), fill=bg)
        elif eye == "arch_up":
            d.arc((ecx - 0.19 * R, ecy - 0.14 * R, ecx + 0.19 * R, ecy + 0.24 * R), 195, 345, fill=W, width=sw)
        elif eye == "arch_down":
            d.arc((ecx - 0.19 * R, ecy - 0.2 * R, ecx + 0.19 * R, ecy + 0.18 * R), 20, 160, fill=W, width=sw)
        # брови
        if face["expr"] not in ("neutral", "sleepy") or face.get("brows"):
            by = ey - 0.40 * R - lift * R
            inner = -sgn   # внутренний край смотрит к центру лица
            x_in, x_out = ecx + inner * 0.18 * R, ecx - inner * 0.18 * R
            y_in, y_out = by - tilt * 0.22 * R, by + tilt * 0.12 * R
            if face["expr"] == "thinking" and sgn == 1:
                y_in -= 0.18 * R
                y_out -= 0.18 * R
            thick_line(d, [(x_in, y_in), (x_out, y_out)], max(2, int(0.07 * R)), W)
    my = cy + 0.5 * R
    ml = face.get("mouth", 0)
    mw = max(2, int(0.075 * R))
    if ml > 0:
        h = (0.06 + ml * 0.075) * R
        d.ellipse((cx - 0.25 * R, my - h, cx + 0.25 * R, my + h), fill=W)
    elif mouth == "line":
        thick_line(d, [(cx - 0.17 * R, my), (cx + 0.17 * R, my)], mw, W)
    elif mouth == "smile":
        d.pieslice((cx - 0.3 * R, my - 0.22 * R, cx + 0.3 * R, my + 0.2 * R), 0, 180, fill=W)
    elif mouth == "laugh":
        d.pieslice((cx - 0.38 * R, my - 0.3 * R, cx + 0.38 * R, my + 0.3 * R), 0, 180, fill=W)
    elif mouth == "frown":
        d.arc((cx - 0.26 * R, my - 0.02 * R, cx + 0.26 * R, my + 0.36 * R), 200, 340, fill=W, width=mw)
    elif mouth == "O":
        d.ellipse((cx - 0.12 * R, my - 0.17 * R, cx + 0.12 * R, my + 0.17 * R), fill=W)
    elif mouth in ("wave", "owave"):
        pts = [(cx - 0.3 * R + i * 0.1 * R, my + (0.04 * R if i % 2 else -0.04 * R)) for i in range(7)]
        thick_line(d, pts, mw, W)
    elif mouth == "side":
        thick_line(d, [(cx - 0.05 * R, my + 0.02 * R), (cx + 0.3 * R, my - 0.05 * R)], mw, W)
    elif mouth == "smirk":
        d.arc((cx - 0.05 * R, my - 0.18 * R, cx + 0.38 * R, my + 0.16 * R), 20, 150, fill=W, width=mw)
    tear = face.get("tear")
    if tear is not None and face["expr"] in ("sad", "cry", "worried"):
        for sgn in (-1,) if face["expr"] != "cry" else (-1, 1):
            tx, ty = cx + sgn * 0.46 * R, cy + 0.12 * R + tear * 0.13 * R
            d.ellipse((tx - 0.06 * R, ty - 0.06 * R, tx + 0.06 * R, ty + 0.1 * R), fill=(120, 205, 255))
    if face.get("sweat"):
        tx, ty = cx + 0.78 * R, cy - 0.55 * R
        d.polygon([(tx, ty - 0.2 * R), (tx - 0.1 * R, ty + 0.02 * R), (tx + 0.1 * R, ty + 0.02 * R)], fill=(150, 215, 255))
        d.ellipse((tx - 0.1 * R, ty - 0.06 * R, tx + 0.1 * R, ty + 0.14 * R), fill=(150, 215, 255))


def arm_pts(sx, sy, u, side, a1, a2):
    """side: -1 левая, +1 правая. Углы от «вниз», положительный = в сторону от тела."""
    r1, r2 = math.radians(a1), math.radians(a2)
    ex, ey = sx + side * math.sin(r1) * 1.75 * u, sy + math.cos(r1) * 1.75 * u
    hx, hy = ex + side * math.sin(r2) * 1.6 * u, ey + math.cos(r2) * 1.6 * u
    return (sx, sy), (ex, ey), (hx, hy)


def draw_figure(d, k, o, u, color, rim, face, pose, shot):
    """o = центр головы на холсте (в пикселях k-кратного холста), u = единица длины (радиус головы) в тех же пикселях."""
    cx, cy = o
    dark, light = shade(color, 0.72), shade(color, 1.18)
    black = (8, 8, 12)
    body_y = cy + 1.15 * u
    # ноги
    if shot == "full":
        la, ra = pose["leg"]
        for sgn, ang in ((-1, la), (1, ra)):
            hx, hy = cx + sgn * 0.55 * u, cy + 4.5 * u
            fx, fy = hx + math.sin(math.radians(ang)) * 5.2 * u, hy + math.cos(math.radians(ang)) * 5.2 * u
            thick_line(d, [(hx, hy), (fx, fy)], 0.24 * u, black)
            d.ellipse((fx - 0.42 * u + sgn * 0.12 * u, fy - 0.12 * u, fx + 0.42 * u + sgn * 0.12 * u, fy + 0.2 * u), fill=black)
    # руки (за туловищем, если опущены)
    arms = []
    for side, key in ((-1, "la"), (1, "ra")):
        a1, a2 = pose[key]
        arms.append(arm_pts(cx + side * 1.12 * u, body_y + 0.55 * u, u, side, a1, a2))
    down = [pose["la"][0] < 60, pose["ra"][0] < 60]

    def draw_arm(p, back):
        (s, e, h) = p
        for w, col in ((0.66 * u, dark), (0.54 * u, color)):
            thick_line(d, [s, e, h], w, col)
        r = 0.3 * u
        d.ellipse((h[0] - r, h[1] - r, h[0] + r, h[1] + r), fill=black)
    if shot != "close":
        for i in (0, 1):
            if down[i]:
                draw_arm(arms[i], True)
    # туловище
    tx0, tx1, ty0, ty1 = cx - 1.3 * u, cx + 1.3 * u, body_y - 0.1 * u, cy + 4.75 * u
    d.ellipse((cx - 1.15 * u, body_y - 0.5 * u, cx + 1.15 * u, body_y + 0.7 * u), fill=dark)   # капюшон сзади
    d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=0.75 * u, fill=color, outline=dark, width=max(1, int(0.07 * u)))
    d.rounded_rectangle((tx0 + 1.9 * u, ty0 + 0.5 * u, tx1 - 0.15 * u, ty1 - 0.25 * u), radius=0.5 * u, fill=shade(color, 0.9))
    d.arc((cx - 0.95 * u, ty1 - 1.6 * u, cx + 0.95 * u, ty1 - 0.35 * u), 0, 180, fill=dark, width=max(1, int(0.07 * u)))   # карман
    d.line([(tx0 + 0.15 * u, ty1 - 0.3 * u), (tx1 - 0.15 * u, ty1 - 0.3 * u)], fill=dark, width=max(1, int(0.1 * u)))
    d.rectangle((cx - 0.15 * u, cy + 0.85 * u, cx + 0.15 * u, body_y + 0.3 * u), fill=black)   # шея
    d.arc((cx - 0.75 * u, body_y - 0.35 * u, cx + 0.75 * u, body_y + 0.65 * u), 0, 180, fill=dark, width=max(1, int(0.09 * u)))
    for sgn in (-1, 1):                                                                       # шнурки капюшона
        thick_line(d, [(cx + sgn * 0.3 * u, body_y + 0.3 * u), (cx + sgn * 0.34 * u, body_y + 1.5 * u)], 0.08 * u, (235, 235, 235))
    if shot != "close":
        for i in (0, 1):
            if not down[i]:
                draw_arm(arms[i], False)
    elif True:
        for i in (0, 1):
            if not down[i] and arms[i][2][1] < cy + 5.2 * u:
                draw_arm(arms[i], False)
    # голова с контровым светом
    r = u
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rim)
    d.ellipse((cx - r * 0.93 + 0.06 * r, cy - r * 0.93 + 0.05 * r, cx + r * 0.93 + 0.06 * r, cy + r * 0.93 + 0.05 * r), fill=black)
    draw_face(d, k, cx, cy, r, face)


def q(v, step=3.0):
    return int(round(v / step) * step)


def get_figure(shot, W, H, color, rim, face, pose, flip):
    cfg = SHOT_CFG[shot]
    u = cfg["u"] * H
    key = (shot, int(u), color, rim, flip, face["expr"], bool(face.get("blink")), face.get("mouth", 0), face.get("look", (0, 0)),
           face.get("tear"), bool(face.get("sweat")), pose["la"], pose["ra"], pose.get("leg", (0, 0)), bool(face.get("brows")))
    im = SPRITES.get(key)
    if im is None:
        bx0, by0, bx1, by1 = cfg["b"]
        w, h = (bx1 - bx0) * u, (by1 - by0) * u
        kk = 3 if u < 45 else (2 if u < 95 else 2)
        o = (-bx0 * u * kk, -by0 * u * kk)
        im = sprite(w, h, lambda d, k: draw_figure(d, k, o, u * k, color, rim, face, pose, shot), kk)
        if flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        SPRITES.put(key, im)
    return im, (-cfg["b"][0] * u, -cfg["b"][1] * u)


def gesture_pose(g, t, seed=0):
    s = math.sin
    ph = 2 * math.pi * t
    P = dict(la=(10 + 2 * s(ph * 0.35), 4), ra=(10 + 2 * s(ph * 0.35 + 1), 4), leg=(0, 0), bob=0.0)
    if g == "wave":
        P["ra"] = (125, 150 + 26 * s(ph * 2.2))
    elif g == "point":
        P["ra"] = (82, 84)
    elif g == "shrug":
        P["la"], P["ra"] = (34, 82 + 6 * s(ph * 0.8)), (34, 82 + 6 * s(ph * 0.8))
    elif g == "raise":
        P["ra"] = (150, 170 + 4 * s(ph * 1.2))
    elif g == "cheer":
        P["la"], P["ra"] = (150 + 8 * s(ph * 2), 168), (150 + 8 * s(ph * 2 + 2), 168)
    elif g == "think":
        P["ra"] = (38, 158)
    elif g == "sad":
        P["la"], P["ra"] = (6, -8), (6, -8)
    elif g == "scared":
        P["la"], P["ra"] = (48 + 3 * s(ph * 9), 118), (48 + 3 * s(ph * 9 + 1), 118)
    elif g in ("walk", "run"):
        sp, amp = (1.7, 24) if g == "walk" else (2.6, 38)
        w = s(ph * sp)
        P["la"], P["ra"] = (14 + amp * w, 10 + amp * w * 0.6), (14 - amp * w, 10 - amp * w * 0.6)
        P["leg"] = (amp * 0.9 * -w, amp * 0.9 * w)
        P["bob"] = abs(s(ph * sp)) * (0.2 if g == "walk" else 0.35)
    P["la"] = (q(P["la"][0]), q(P["la"][1]))
    P["ra"] = (q(P["ra"][0]), q(P["ra"][1]))
    P["leg"] = (q(P["leg"][0], 4), q(P["leg"][1], 4))
    return P


# ------------------------------------------------------------------ иконки и элементы
def icon_sprite(kind, S, phase=0.0):
    """Иконка размером S x S (цвета фиксированы). phase: анимация (0..1)."""
    def fn(d, k):
        s = S * k
        c = s / 2.0
        w = max(2, int(s * 0.07))
        if kind == "infinity":
            pts = []
            for i in range(121):
                a = i / 120.0 * 2 * math.pi
                den = 1 + math.sin(a) ** 2
                pts.append((c + 0.42 * s * math.cos(a) / den * 1.25, c + 0.42 * s * math.sin(a) * math.cos(a) / den * 1.6))
            thick_line(d, pts, s * 0.1, (122, 84, 62))
        elif kind == "clock":
            d.ellipse((c - 0.42 * s, c - 0.42 * s, c + 0.42 * s, c + 0.42 * s), fill=(250, 244, 230), outline=GOLD, width=int(s * 0.07))
            for i in range(12):
                a = i / 12.0 * 2 * math.pi
                d.line([(c + math.sin(a) * 0.34 * s, c - math.cos(a) * 0.34 * s), (c + math.sin(a) * 0.38 * s, c - math.cos(a) * 0.38 * s)], fill=(60, 60, 70), width=w // 2 + 1)
            a = phase * 2 * math.pi
            thick_line(d, [(c, c), (c + math.sin(a) * 0.3 * s, c - math.cos(a) * 0.3 * s)], s * 0.04, (30, 30, 40))
            a2 = a / 12.0
            thick_line(d, [(c, c), (c + math.sin(a2) * 0.2 * s, c - math.cos(a2) * 0.2 * s)], s * 0.055, (30, 30, 40))
        elif kind == "earth":
            d.ellipse((c - 0.44 * s, c - 0.44 * s, c + 0.44 * s, c + 0.44 * s), fill=(48, 120, 220))
            for (x, y, r) in ((-0.15, -0.12, 0.2), (0.18, 0.08, 0.17), (-0.05, 0.28, 0.1), (0.25, -0.25, 0.09)):
                d.ellipse((c + x * s - r * s, c + y * s - r * s, c + x * s + r * s, c + y * s + r * s), fill=(80, 190, 110))
        elif kind == "dna":
            for sgn in (-1, 1):
                x0 = c + sgn * 0.2 * s
                thick_line(d, [(x0 - 0.17 * s, c - 0.4 * s), (x0 + 0.17 * s, c + 0.4 * s)], s * 0.12, (96, 128, 230))
                thick_line(d, [(x0 + 0.17 * s, c - 0.4 * s), (x0 - 0.17 * s, c + 0.4 * s)], s * 0.12, (96, 128, 230))
                for (px, py) in ((-0.17, -0.4), (0.17, -0.4), (-0.17, 0.4), (0.17, 0.4)):
                    d.ellipse((x0 + px * s - 0.06 * s, c + py * s - 0.06 * s, x0 + px * s + 0.06 * s, c + py * s + 0.06 * s), fill=(250, 200, 60))
        elif kind == "bone":
            thick_line(d, [(c - 0.28 * s, c + 0.28 * s), (c + 0.28 * s, c - 0.28 * s)], s * 0.16, (246, 240, 226))
            for sx, sy in ((-1, 1), (1, -1)):
                for off in (-0.08, 0.08):
                    x, y = c + sx * 0.33 * s + (off * s if sx != sy else 0) * 1, c + sy * 0.33 * s
                    d.ellipse((x - 0.1 * s + off * s * 0.7, y - 0.1 * s - off * s * 0.7, x + 0.1 * s + off * s * 0.7, y + 0.1 * s - off * s * 0.7), fill=(246, 240, 226))
        elif kind == "heart":
            col = (232, 64, 90)
            d.ellipse((c - 0.4 * s, c - 0.36 * s, c + 0.02 * s, c + 0.06 * s), fill=col)
            d.ellipse((c - 0.02 * s, c - 0.36 * s, c + 0.4 * s, c + 0.06 * s), fill=col)
            d.polygon([(c - 0.39 * s, c - 0.1 * s), (c + 0.39 * s, c - 0.1 * s), (c, c + 0.42 * s)], fill=col)
        elif kind == "check":
            d.ellipse((c - 0.44 * s, c - 0.44 * s, c + 0.44 * s, c + 0.44 * s), fill=(54, 190, 110))
            thick_line(d, [(c - 0.22 * s, c), (c - 0.05 * s, c + 0.18 * s), (c + 0.26 * s, c - 0.18 * s)], s * 0.1, WHITE)
        elif kind == "cross":
            d.ellipse((c - 0.44 * s, c - 0.44 * s, c + 0.44 * s, c + 0.44 * s), fill=(224, 70, 70))
            thick_line(d, [(c - 0.2 * s, c - 0.2 * s), (c + 0.2 * s, c + 0.2 * s)], s * 0.1, WHITE)
            thick_line(d, [(c + 0.2 * s, c - 0.2 * s), (c - 0.2 * s, c + 0.2 * s)], s * 0.1, WHITE)
        elif kind == "question":
            d.ellipse((c - 0.44 * s, c - 0.44 * s, c + 0.44 * s, c + 0.44 * s), fill=(96, 110, 220))
            f = font(int(s * 0.6 / k) if False else int(s * 0.62))
            d.text((c, c), "?", font=f, fill=WHITE, anchor="mm")
        elif kind == "hourglass":
            col = (236, 222, 190)
            d.rectangle((c - 0.3 * s, c - 0.42 * s, c + 0.3 * s, c - 0.36 * s), fill=GOLD)
            d.rectangle((c - 0.3 * s, c + 0.36 * s, c + 0.3 * s, c + 0.42 * s), fill=GOLD)
            d.polygon([(c - 0.26 * s, c - 0.36 * s), (c + 0.26 * s, c - 0.36 * s), (c, c)], outline=col, width=w // 2 + 1)
            d.polygon([(c - 0.26 * s, c + 0.36 * s), (c + 0.26 * s, c + 0.36 * s), (c, c)], outline=col, width=w // 2 + 1)
            top = 0.3 * (1 - phase)
            d.polygon([(c - 0.2 * s * (1 - phase), c - 0.36 * s + 0.2 * s * phase), (c + 0.2 * s * (1 - phase), c - 0.36 * s + 0.2 * s * phase), (c, c - 0.02 * s)], fill=(245, 200, 90))
            d.polygon([(c, c + 0.2 * s - 0.2 * s * phase), (c - 0.2 * s * phase - 0.05 * s, c + 0.36 * s), (c + 0.2 * s * phase + 0.05 * s, c + 0.36 * s)], fill=(245, 200, 90))
        elif kind == "sun":
            for i in range(12):
                a = i / 12.0 * 2 * math.pi + phase * 2 * math.pi / 12
                thick_line(d, [(c + math.sin(a) * 0.34 * s, c - math.cos(a) * 0.34 * s), (c + math.sin(a) * 0.46 * s, c - math.cos(a) * 0.46 * s)], s * 0.05, (250, 190, 50))
            d.ellipse((c - 0.26 * s, c - 0.26 * s, c + 0.26 * s, c + 0.26 * s), fill=(252, 206, 70))
        elif kind == "star":
            pts = []
            for i in range(10):
                a = i / 10.0 * 2 * math.pi - math.pi / 2
                r = 0.46 * s if i % 2 == 0 else 0.2 * s
                pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
            d.polygon(pts, fill=(252, 206, 70))
        elif kind == "coin":
            d.ellipse((c - 0.42 * s, c - 0.42 * s, c + 0.42 * s, c + 0.42 * s), fill=(250, 200, 60), outline=(200, 140, 20), width=int(s * 0.05))
            d.text((c, c), "$", font=font(int(s * 0.5)), fill=(150, 100, 10), anchor="mm")
        elif kind == "bulb":
            d.ellipse((c - 0.3 * s, c - 0.44 * s, c + 0.3 * s, c + 0.16 * s), fill=(252, 226, 120))
            d.rectangle((c - 0.14 * s, c + 0.14 * s, c + 0.14 * s, c + 0.34 * s), fill=(150, 150, 160))
            d.ellipse((c - 0.12 * s, c + 0.3 * s, c + 0.12 * s, c + 0.42 * s), fill=(110, 110, 120))
    return sprite(S, S, fn, 3)


def draw_text_shadow(d, xy, s, f, fill, anchor="mm", sh=2, shc=(0, 0, 0, 120)):
    d.text((xy[0] + sh, xy[1] + sh), s, font=f, fill=shc, anchor=anchor)
    d.text(xy, s, font=f, fill=fill, anchor=anchor)


def wrap_words(words, size, maxw):
    lines, cur = [], []
    for w in words:
        trial = " ".join(cur + [w])
        if cur and text_w(trial, size) > maxw:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def pos_xy(pos, W, H, default=(0.5, 0.5)):
    names = {"top": (0.5, 0.09), "bottom": (0.5, 0.9), "center": (0.5, 0.5), "topleft": (0.17, 0.09), "topright": (0.87, 0.1),
             "left": (0.2, 0.5), "right": (0.8, 0.5), "bottomleft": (0.17, 0.9), "bottomright": (0.83, 0.9)}
    if isinstance(pos, str):
        p = names.get(pos, default)
    elif isinstance(pos, (list, tuple)) and len(pos) == 2:
        try:
            p = (float(pos[0]), float(pos[1]))
        except (TypeError, ValueError):
            p = default
    else:
        p = default
    return p[0] * W, p[1] * H


def curve(kind, x):
    if kind == "flat":
        return 0.28
    if kind == "rise":
        return 0.12 + 0.8 * x
    if kind == "fall":
        return 0.92 - 0.8 * x
    if kind == "exp":
        return 0.1 + 0.85 * x ** 3
    if kind == "wave":
        return 0.5 + 0.28 * math.sin(x * 6.0)
    return 0.08 + 0.84 / (1 + math.exp(-9 * (x - 0.55)))      # sigmoid


class Scene(object):
    """Готовая к отрисовке сцена: фон, персонажи, элементы. Всё считается от времени t."""

    def __init__(self, spec, W, H, dur, env=None, seed=1):
        self.spec, self.W, self.H, self.dur, self.env, self.seed = spec, W, H, dur, env, seed
        self.bg_kind = spec.get("bg", "night")
        self.bg = make_bg(self.bg_kind, W, H, seed)
        self.stars = [(x, y, ph, sp, sz) for (x, y, ph, sp, sz) in make_stars(self.bg_kind, W, H, seed)]
        self.rnd = random.Random(seed)
        self.blinks = []
        t = self.rnd.uniform(0.8, 2.0)
        while t < dur + 2:
            self.blinks.append(t)
            t += self.rnd.uniform(2.4, 4.6)
        vm = Image.radial_gradient("L").resize((W, H), Image.BILINEAR)
        self.vig = vm.point(lambda v: int(max(0, v - 120) * 1.1))
        self.black = Image.new("RGB", (W, H), (0, 0, 0))
        self.zoom = spec.get("zoom", 0.045)
        # лёгкий цветной свет на фоне: ночью холодный, на закате тёплый
        self.rimcol = {"sunset": (255, 160, 90), "ocean": (120, 220, 255), "room": (255, 214, 150)}.get(self.bg_kind, (120, 160, 255))

    # ---- персонажи
    def draw_chars(self, base, t):
        W, H = self.W, self.H
        for i, ch in enumerate(self.spec.get("chars", [])):
            shot = ch.get("shot", "full")
            cfg = SHOT_CFG[shot]
            u = cfg["u"] * H
            n_e, n_g = max(1, len(ch["exprs"])), max(1, len(ch["gest"]))
            ei = min(n_e - 1, int(t / max(0.1, self.dur) * n_e))
            gi = min(n_g - 1, int(t / max(0.1, self.dur) * n_g))
            expr, g = ch["exprs"][ei], ch["gest"][gi]
            since = t - ei * self.dur / n_e
            tt = t + i * 0.37
            move = ch.get("move")
            x_f = ch["x"]
            if move:
                p = ease_io(t / max(0.5, self.dur - 0.3))
                x_f = move[0] + (move[1] - move[0]) * p
                if g not in ("walk", "run"):
                    g = "walk"
            pose = gesture_pose(g, tt, self.seed + i)
            if g == "point":
                pass
            r = random.Random(int(t / 1.3) * 7 + self.seed + i)
            look = (r.choice((-1, 0, 0, 1)), r.choice((0, 0, 1)))
            if ch.get("look") == "left":
                look = (-1, 0)
            elif ch.get("look") == "right":
                look = (1, 0)
            blink = any(abs(t - b) < 0.075 for b in self.blinks)
            mouth = 0
            tw = self.spec.get("talkwin")
            talk_now = ch.get("talk")
            if tw is not None:      # герой говорит только в своих репликах
                tt_ = t + getattr(self, "toff", 0.0)
                talk_now = any(a <= tt_ <= b for a, b in tw.get(str(ch.get("who", "")).strip().lower(), []))
            if talk_now:
                lvl = self.env.level(t) if self.env else (1 + int(abs(math.sin(t * 9.0)) * 2))
                mouth = lvl
            tear = int((t * 3) % 6) if expr in ("sad", "cry") else None
            face = dict(expr=expr, blink=blink, look=look, mouth=mouth, tear=tear, sweat=(expr in ("worried", "scared")) and int(t * 2) % 2 == 0)
            rim = tuple(min(255, int(a * 0.45 + b * 0.55)) for a, b in zip(ch["rgb"], self.rimcol))
            flip = bool(ch.get("flip"))
            if g == "point" and flip:
                pass
            im, (hx, hy) = get_figure(shot, W, H, tuple(ch["rgb"]), rim, face, pose, flip)
            if flip:
                hx = im.width - hx
            # вход и «подпрыгивание» при смене эмоции
            sc = 1.0
            enter = ch.get("enter", "pop")
            at = ch.get("at", 0.0)
            if enter == "pop":
                sc = ease_back((t - at) / 0.45) if t < at + 0.45 else 1.0
                if t < at:
                    continue
            bounce = 0.0
            if since < 0.25 and ei > 0:
                bounce = 0.05 * math.sin(math.pi * since / 0.25)
            sc *= 1.0 + bounce
            bob = pose["bob"] * u + (math.sin(tt * 2.2) * 0.05 * u)
            cx = x_f * W
            if enter == "slide" and t < at + 0.6:
                cx += (1 - ease_out((t - at) / 0.6)) * (-0.4 * W if cx < W / 2 else 0.4 * W)
            if cfg["ref"] == "feet":
                cy = cfg["yv"] * H - 9.9 * u
            else:
                cy = cfg["yv"] * H
            if sc != 1.0:
                nw, nh = max(2, int(im.width * sc)), max(2, int(im.height * sc))
                im2 = im.resize((nw, nh), Image.BILINEAR)
                hx, hy = hx * sc, hy * sc
            else:
                im2 = im
            if shot == "full":                              # тень под ногами
                sh = Image.new("RGBA", (int(u * 5), int(u * 1.0)), (0, 0, 0, 0))
                ImageDraw.Draw(sh).ellipse((0, 0, sh.width - 1, sh.height - 1), fill=(0, 0, 0, 70))
                base.paste(sh, (int(cx - sh.width / 2), int(cfg["yv"] * H - sh.height * 0.45)), sh)
            base.paste(im2, (int(cx - hx), int(cy - hy + bob)), im2)

    # ---- элементы
    def draw_elements(self, t):
        W, H = self.W, self.H
        els = [e for e in self.spec.get("elements", []) if t >= e.get("at", 0.0)]
        if not els:
            return None
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for e in els:
            try:
                getattr(self, "el_" + e["type"])(ov, d, e, t - e.get("at", 0.0), t)
            except Exception:
                pass
        return ov

    def fs(self, frac):
        return int(self.H * frac)

    def el_title(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        text = str(e.get("text", ""))
        words = text.split()
        if not words:
            return
        size = self.fs(float(e.get("size", 0.085)) * (0.75 if H > W else 1.0))
        maxw = W * 0.88
        lines = wrap_words(words, size, maxw)
        while len(lines) > 3 and size > 18:
            size = int(size * 0.88)
            lines = wrap_words(words, size, maxw)
        hl = set(re.sub(r"[^\w]", "", w).lower() for w in str(e.get("hl", "")).split())
        cx, cy = pos_xy(e.get("pos", [0.5, 0.45]), W, H)
        lh = size * 1.18
        y0 = cy - lh * (len(lines) - 1) / 2
        f = font(size)
        idx = 0
        for li, line in enumerate(lines):
            wtot = text_w(" ".join(line), size)
            x = cx - wtot / 2
            for w in line:
                ww = text_w(w, size)
                p = ease_back((lt - idx * 0.09) / 0.35)
                if lt - idx * 0.09 > 0:
                    col = GOLD if re.sub(r"[^\w]", "", w).lower() in hl else WHITE
                    a = int(255 * clamp((lt - idx * 0.09) / 0.2))
                    wf = font(max(8, int(size * clamp(p, 0.05, 1.25))))
                    ty = y0 + li * lh + (1 - clamp(p, 0, 1)) * size * 0.4
                    d.text((x + ww / 2 + 3, ty + 3), w, font=wf, fill=(0, 0, 0, int(a * 0.5)), anchor="mm")
                    d.text((x + ww / 2, ty), w, font=wf, fill=col + (a,), anchor="mm")
                x += ww + text_w(" ", size)
                idx += 1

    def el_tag(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        text = str(e.get("text", ""))
        if not text:
            return
        size = self.fs(float(e.get("size", 0.034)) * (1.25 if H > W else 1.0))
        f = font(size)
        tw = text_w(text, size)
        pad = size * 0.55
        cx, cy = pos_xy(e.get("pos", "top"), W, H, (0.5, 0.09))
        p = ease_out(lt / 0.35)
        cy = cy - (1 - p) * size * 1.2
        box = (cx - tw / 2 - pad, cy - size * 0.75, cx + tw / 2 + pad, cy + size * 0.75)
        a = int(255 * p)
        d.rounded_rectangle(box, radius=size * 0.4, fill=(8, 12, 40, int(205 * p)))
        col = hex2rgb(e["color"]) if e.get("color") else WHITE
        d.text((cx, cy), text, font=f, fill=col + (a,), anchor="mm")

    def el_counter(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        a, b = float(e.get("from", 0)), float(e.get("to", 10))
        span = float(e.get("span", min(3.0, max(1.0, self.dur - e.get("at", 0.0) - 0.4))))
        val = a + (b - a) * ease_io(lt / span)
        cx, cy = pos_xy(e.get("pos", "topright"), W, H, (0.87, 0.1))
        s = self.fs(0.115 * (1.3 if H > W else 1.0))
        p = ease_back(lt / 0.4)
        s = int(s * clamp(p, 0.05, 1.2))
        d.rounded_rectangle((cx - s / 2, cy - s * 0.5, cx + s / 2, cy + s * 0.5), radius=s * 0.18, fill=(90, 90, 100, 235))
        lab_ = str(e.get("label", "YEAR"))
        fz_ = max(8, int(s * 0.16))
        while fz_ > 8 and text_w(lab_, fz_) > s * 0.88:
            fz_ -= 1
        d.text((cx, cy - s * 0.28), lab_, font=font(fz_), fill=(215, 215, 225), anchor="mm")
        d.text((cx, cy + s * 0.1), str(int(round(val))), font=font(max(8, int(s * 0.46))), fill=WHITE, anchor="mm")

    def el_chart(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        x0, x1, y0, y1 = W * 0.12, W * 0.88, H * 0.2, H * 0.76
        lw = max(2, int(H * 0.004))
        p = ease_out(lt / 0.5)
        d.line([(x0, y0), (x0, y1), (x0 + (x1 - x0) * p, y1)], fill=(235, 238, 250, 255), width=lw)
        fs = self.fs(0.03)
        d.text((x0 + 8, y0 - 6), str(e.get("title", "")), font=font(fs), fill=WHITE, anchor="lb")
        d.text((x1, y1 + fs), str(e.get("xlabel", "")), font=font(int(fs * 0.9)), fill=WHITE, anchor="rt")
        prog = ease_io((lt - 0.4) / float(e.get("span", 2.6)))
        for ln in e.get("lines", [])[:3]:
            col = hex2rgb(ln.get("color", "#FFFFFF"))
            pts = [(x0 + (x1 - x0) * i / 60.0, y1 - (y1 - y0) * 0.95 * curve(ln.get("kind", "sigmoid"), i / 60.0)) for i in range(int(60 * prog) + 1)]
            if len(pts) < 2:
                continue
            if ln.get("dashed"):
                for i in range(0, len(pts) - 1, 3):
                    d.line(pts[i:i + 2], fill=col + (255,), width=lw)
            else:
                d.line(pts, fill=col + (255,), width=lw + 1, joint="curve")
            if prog > 0.9 and ln.get("label"):
                d.text((pts[-1][0] - 4, pts[-1][1] - fs * 0.6), str(ln["label"]), font=font(int(fs * 0.8)), fill=col + (255,), anchor="rb")

    def el_icon(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        kind = e.get("kind", "star")
        if kind not in ICONS:
            kind = "star"
        S = self.fs(float(e.get("size", 0.28)) * (0.9 if H > W else 1.0))
        cx, cy = pos_xy(e.get("pos", "center"), W, H)
        phase = (lt * 0.5) % 1.0 if kind in ("clock", "sun") else (clamp(lt / max(1.0, self.dur - e.get("at", 0.0))) if kind == "hourglass" else 0.0)
        phase = round(phase * 36) / 36.0
        key = ("icon", kind, S, phase)
        im = SPRITES.get(key)
        if im is None:
            im = icon_sprite(kind, S, phase)
            SPRITES.put(key, im)
        sc = ease_back(lt / 0.5) * (1.0 + (0.04 * math.sin(lt * 4) if kind in ("heart", "star", "coin", "bulb") else 0.0))
        sc = clamp(sc, 0.02, 1.4)
        if abs(sc - 1.0) > 0.01:
            im = im.resize((max(2, int(im.width * sc)), max(2, int(im.height * sc))), Image.BILINEAR)
        ov.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))
        if e.get("label"):
            size = self.fs(0.034)
            tw = text_w(str(e["label"]), size)
            ly = cy + S * 0.62
            pp = ease_out((lt - 0.3) / 0.3)
            d.rounded_rectangle((cx - tw / 2 - size * 0.5, ly - size * 0.7, cx + tw / 2 + size * 0.5, ly + size * 0.7), radius=size * 0.35, fill=(8, 12, 40, int(205 * pp)))
            d.text((cx, ly), str(e["label"]), font=font(size), fill=WHITE + (int(255 * pp),), anchor="mm")

    def el_ring(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        cx, cy = pos_xy(e.get("pos", "center"), W, H)
        r = self.fs(0.16)
        val = clamp(float(e.get("value", 75)) / 100.0) * ease_io(lt / 2.0)
        w = int(r * 0.2)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(40, 52, 110, 255), width=w)
        d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * val, fill=GOLD + (255,), width=w)
        d.text((cx, cy), "%d%%" % int(round(val * 100)), font=font(int(r * 0.6)), fill=WHITE, anchor="mm")
        if e.get("label"):
            d.text((cx, cy + r * 1.35), str(e["label"]), font=font(self.fs(0.035)), fill=WHITE, anchor="mm")

    def el_comment(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        cx, cy = pos_xy(e.get("pos", "center"), W, H)
        bw, bh = W * (0.62 if H <= W else 0.9), H * (0.2 if H <= W else 0.12)
        p = ease_back(lt / 0.5)
        bw2, bh2 = bw * clamp(p, 0.05, 1.1), bh * clamp(p, 0.05, 1.1)
        d.rounded_rectangle((cx - bw2 / 2 + 6, cy - bh2 / 2 + 8, cx + bw2 / 2 + 6, cy + bh2 / 2 + 8), radius=bh * 0.14, fill=(0, 0, 0, 80))
        d.rounded_rectangle((cx - bw2 / 2, cy - bh2 / 2, cx + bw2 / 2, cy + bh2 / 2), radius=bh * 0.14, fill=(244, 236, 220, 255))
        if p < 0.9:
            return
        r = bh * 0.17
        d.ellipse((cx - bw / 2 + bh * 0.14, cy - bh / 2 + bh * 0.14, cx - bw / 2 + bh * 0.14 + 2 * r, cy - bh / 2 + bh * 0.14 + 2 * r), fill=GOLD + (255,))
        txt = str(e.get("text", "Add a comment..."))
        n = int(max(0, lt - 0.6) * 18)
        shown = txt[:n]
        d.text((cx - bw / 2 + bh * 0.14 + 2 * r + bh * 0.1, cy - bh * 0.18), shown + ("|" if int(t * 2) % 2 == 0 and n < len(txt) + 8 else ""), font=font(int(bh * 0.18)), fill=(40, 36, 30, 255), anchor="lm")
        bt = str(e.get("button", "COMMENT"))
        bf = font(int(bh * 0.13))
        btw = text_w(bt, int(bh * 0.13)) + bh * 0.3
        d.rounded_rectangle((cx + bw / 2 - bh * 0.14 - btw, cy + bh * 0.16, cx + bw / 2 - bh * 0.14, cy + bh * 0.4), radius=bh * 0.07, fill=(46, 110, 230, 255))
        d.text((cx + bw / 2 - bh * 0.14 - btw / 2, cy + bh * 0.28), bt, font=bf, fill=WHITE, anchor="mm")

    def el_map(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        x0, y0, x1, y1 = W * 0.1, H * 0.2, W * 0.9, H * 0.82
        p = ease_out(lt / 0.5)
        pts = [(x0, y0 + 14), (x0 + (x1 - x0) * 0.3, y0), (x0 + (x1 - x0) * 0.7, y0 + 18), (x1, y0 + 6), (x1 - 10, y1), (x0 + (x1 - x0) * 0.4, y1 + 14), (x0 + 6, y1 - 6)]
        d.polygon(pts, fill=(232, 220, 186, int(255 * p)), outline=(150, 170, 150, int(255 * p)))
        rnd = random.Random(self.seed + 5)
        places = [str(x) for x in e.get("places", [])][:6]
        for i, name in enumerate(places):
            tt = lt - 0.6 - i * 0.55
            if tt <= 0:
                continue
            px = x0 + (x1 - x0) * (0.12 + 0.76 * ((i * 0.37 + rnd.random() * 0.2) % 1.0))
            py = y0 + (y1 - y0) * (0.2 + 0.6 * ((i * 0.53 + rnd.random() * 0.2) % 1.0))
            r = self.fs(0.014) * clamp(ease_back(tt / 0.3), 0.05, 1.3)
            d.ellipse((px - r, py - r, px + r, py + r), fill=(224, 60, 52, 255))
            d.text((px, py + r * 2.4), name, font=font(self.fs(0.024)), fill=(40, 40, 50, 255), anchor="mt")

    def el_chalk(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        bw, bh = W * (0.7 if H <= W else 0.92), H * (0.38 if H <= W else 0.22)
        cx, cy = pos_xy(e.get("pos", [0.5, 0.3]), W, H)
        p = ease_out(lt / 0.5)
        d.rounded_rectangle((cx - bw / 2 - 12, cy - bh / 2 - 12, cx + bw / 2 + 12, cy + bh / 2 + 12), radius=14, fill=(150, 112, 78, int(255 * p)))
        d.rounded_rectangle((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), radius=8, fill=(62, 96, 88, int(255 * p)))
        if p < 0.9:
            return
        lines = [str(e.get("title", ""))] + [str(x) for x in e.get("lines", [])][:3]
        n = int(max(0, lt - 0.5) * 24)
        y = cy - bh * 0.3
        for i, ln in enumerate(lines):
            if not ln:
                continue
            sz = self.fs(0.06 if i == 0 else 0.036)
            while text_w(ln, sz) > bw * 0.9 and sz > 10:
                sz -= 2
            d.text((cx, y), ln[:max(0, n)], font=font(sz), fill=(240, 244, 240, 255), anchor="mm")
            n -= len(ln) + 4
            y += bh * (0.3 if i == 0 else 0.2)

    def el_bars(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        items = e.get("items", [])[:5]
        if not items:
            return
        x0, x1, base = W * 0.18, W * 0.82, H * 0.74
        slot = (x1 - x0) / len(items)
        mx = max(float(i.get("value", 1)) for i in items) or 1.0
        for k, it in enumerate(items):
            pp = ease_out((lt - k * 0.25) / 0.8)
            hh = (H * 0.45) * float(it.get("value", 1)) / mx * pp
            col = hex2rgb(it.get("color", PALETTE[k % len(PALETTE)]))
            bx = x0 + slot * k + slot * 0.15
            d.rounded_rectangle((bx, base - hh, bx + slot * 0.7, base), radius=slot * 0.1, fill=col + (255,))
            d.text((bx + slot * 0.35, base + self.fs(0.03)), str(it.get("label", "")), font=font(self.fs(0.03)), fill=WHITE, anchor="mm")
            if pp > 0.8:
                d.text((bx + slot * 0.35, base - hh - self.fs(0.025)), str(it.get("value", "")), font=font(self.fs(0.034)), fill=WHITE, anchor="mm")

    def el_arrow(self, ov, d, e, lt, t):
        W, H = self.W, self.H
        cx, cy = pos_xy(e.get("pos", "center"), W, H)
        s = self.fs(0.07)
        cy += math.sin(t * 5) * s * 0.25 - (1 - ease_out(lt / 0.3)) * s
        d.polygon([(cx, cy + s), (cx - s * 0.6, cy), (cx - s * 0.22, cy), (cx - s * 0.22, cy - s), (cx + s * 0.22, cy - s), (cx + s * 0.22, cy), (cx + s * 0.6, cy)], fill=GOLD + (255,), outline=(120, 70, 10, 255))

    # ---- кадр
    def frame(self, t):
        W, H = self.W, self.H
        BW, BH = self.bg.size
        prog = clamp(t / max(0.5, self.dur))
        ox = (BW - W) / 2 + math.sin(t * 0.35 + self.seed) * (BW - W) * 0.35
        oy = (BH - H) / 2 + math.cos(t * 0.27) * (BH - H) * 0.25
        base = self.bg.crop((int(ox), int(oy), int(ox) + W, int(oy) + H))
        if self.stars:
            draw_particles(ImageDraw.Draw(base), self.bg_kind, self.stars, t, W, H)
        self.draw_chars_rgba(base, t)
        z = 1.0 + self.zoom * ease_io(prog)
        if z > 1.001:
            cw, ch = W / z, H / z
            l, tp = (W - cw) / 2, (H - ch) / 2
            base = base.resize((W, H), Image.BILINEAR, box=(l, tp, l + cw, tp + ch))
        base.paste(self.black, (0, 0), self.vig)
        ov = self.draw_elements(t)
        if ov is not None:
            base = base.convert("RGBA")
            base.alpha_composite(ov)
            base = base.convert("RGB")
        if t < 0.18:
            a = 1 - t / 0.18
            base = Image.blend(base, self.black, a * 0.85)
        return base

    def draw_chars_rgba(self, base, t):
        self.draw_chars(base, t)


# ------------------------------------------------------------------ звук: огибающая для рта
class Envelope(object):
    def __init__(self, path, ffmpeg="ffmpeg"):
        self.vals = []
        try:
            p = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"], capture_output=True, timeout=120)
            a = array.array("h")
            a.frombytes(p.stdout[:len(p.stdout) // 2 * 2])
            step = 8000 // FPS
            for i in range(0, len(a) - step, step):
                seg = a[i:i + step]
                self.vals.append(math.sqrt(sum(v * v for v in seg) / float(len(seg))))
        except Exception:
            self.vals = []
        if self.vals:
            srt = sorted(self.vals)
            self.hi = max(300.0, srt[int(len(srt) * 0.92)])
        else:
            self.hi = 1.0

    def level(self, t):
        if not self.vals:
            return 1 + int(abs(math.sin(t * 9.0)) * 2)
        i = int(t * FPS)
        if i < 0 or i >= len(self.vals):
            return 0
        v = (self.vals[i] + (self.vals[i - 1] if i else 0)) / 2.0 / self.hi
        return 0 if v < 0.12 else (1 if v < 0.38 else (2 if v < 0.7 else 3))


# ------------------------------------------------------------------ спецификация сцены
def hero_color(i):
    return PALETTE[i % len(PALETTE)]


def norm_spec(spec, heroes, text="", idx=0, vertical=False):
    """Чистит спецификацию от Claude: допустимые значения, цвета героев по порядку."""
    spec = dict(spec or {})
    bg = spec.get("bg")
    spec["bg"] = bg if bg in BGS else BGS[idx % 6]
    names = [h["name"].strip().lower() for h in heroes]
    chars = []
    for c in (spec.get("chars") or [])[:3]:
        if not isinstance(c, dict):
            continue
        nm = str(c.get("who", "")).strip().lower()
        hi = names.index(nm) if nm in names else (len(chars) + (len(heroes) if heroes else 0))
        col = c.get("color") if nm not in names else hero_color(hi)
        exprs = [e for e in (c.get("expr") if isinstance(c.get("expr"), list) else [c.get("expr")]) if e in EXPRS] or ["neutral"]
        gest = [g for g in (c.get("gesture") if isinstance(c.get("gesture"), list) else [c.get("gesture")]) if g in GESTURES] or ["idle"]
        try:
            x = clamp(float(c.get("x", 0.5)), 0.08, 0.92)
        except (TypeError, ValueError):
            x = 0.5
        mv = c.get("move")
        if isinstance(mv, list) and len(mv) == 2:
            try:
                mv = [clamp(float(mv[0]), -0.1, 1.1), clamp(float(mv[1]), -0.1, 1.1)]
            except (TypeError, ValueError):
                mv = None
        else:
            mv = None
        shot = c.get("shot") if c.get("shot") in SHOTS else ("full" if len(spec.get("chars") or []) > 1 else "medium")
        chars.append({"who": str(c.get("who", "")), "rgb": hex2rgb(col or hero_color(hi)), "x": x, "shot": shot, "flip": bool(c.get("flip")),
                      "exprs": exprs, "gest": gest, "talk": bool(c.get("talk")), "move": mv, "enter": "slide" if c.get("enter") == "slide" else "pop",
                      "at": clamp(float(c.get("at", 0.0) or 0.0), 0, 8), "look": c.get("look")})
    spec["chars"] = chars
    els = []
    for e in (spec.get("elements") or [])[:5]:
        if isinstance(e, dict) and e.get("type") in ELEMENTS:
            e = dict(e)
            try:
                e["at"] = clamp(float(e.get("at", 0.2) or 0.2), 0, 20)
            except (TypeError, ValueError):
                e["at"] = 0.2
            els.append(e)
    spec["elements"] = els
    try:
        spec["zoom"] = clamp(float(spec.get("zoom", 0.045)), 0, 0.12)
    except (TypeError, ValueError):
        spec["zoom"] = 0.045
    return spec


def auto_spec(text, heroes, idx=0):
    """Запасной вариант без ИИ: герой, эмоция по знакам препинания, год из текста как счётчик."""
    t = text or ""
    ex = "shocked" if "!" in t else ("worried" if "?" in t else ("sad" if re.search(r"\b(умер|смерт|плак|грусть|died|cry|lost|алым)", t, re.I) else "neutral"))
    gest = ["idle", "shrug"] if "?" in t else (["idle", "raise"] if "!" in t else ["idle", "think"])
    hero = heroes[idx % len(heroes)]["name"] if heroes else "Hero"
    spec = {"bg": BGS[idx % 6], "chars": [{"who": hero, "x": 0.5 if idx % 2 == 0 else 0.42, "shot": "medium", "expr": ["neutral", ex], "gesture": gest, "enter": "pop"}], "elements": []}
    m = re.search(r"\b(1[5-9]\d\d|20[0-4]\d)\b", t)
    if m:
        y = int(m.group(1))
        spec["elements"].append({"type": "counter", "label": "ГОД" if re.search(r"[а-яА-Я]", t) else "YEAR", "from": y - 10, "to": y, "at": 0.4})
    return spec


SPEC_HELP = """Return ONLY valid JSON: {"scenes": [ <spec>, ... ]} with exactly one spec per numbered narration, same order.
A spec describes a 2D vector explainer animation (flat characters with a black round head, hoodie body, white eyes and mouth):
{"bg": one of %(bg)s,
 "chars": [ up to 2 of {"who": hero name from the list or any name, "x": 0.15-0.85, "shot": "full"|"medium"|"close",
   "expr": [1-3 of %(expr)s changing along the line], "gesture": [1-2 of %(gest)s], "talk": true only if this hero speaks a quoted line,
   "flip": true to face left, "move": [x_from, x_to] to walk across (gesture walk), "enter": "pop"|"slide"} ],
 "elements": [ up to 3 of:
   {"type":"title","text":"max 6 words","hl":"1-2 key words to highlight","at":0.2,"pos":[0.5,0.45]},
   {"type":"tag","text":"max 4 words","pos":"top|bottom|topleft|topright|[x,y]","at":0.5},
   {"type":"counter","label":"YEAR","from":10,"to":600,"at":0.4,"pos":"topright"},
   {"type":"chart","title":"RISK","xlabel":"TIME","lines":[{"label":"A","color":"#E24B4B","kind":"sigmoid|flat|rise|fall|exp|wave","dashed":true}],"at":0.4},
   {"type":"icon","kind":"one of %(icon)s","label":"optional","pos":"center|left|right|[x,y]","size":0.28,"at":0.3},
   {"type":"ring","value":75,"label":"text","at":0.3},
   {"type":"comment","text":"typed text","button":"COMMENT","at":0.3},
   {"type":"map","places":["City A","City B"],"at":0.3},
   {"type":"chalk","title":"heading","lines":["line 1","line 2"],"at":0.3},
   {"type":"bars","items":[{"label":"A","value":3},{"label":"B","value":7}],"at":0.3},
   {"type":"arrow","pos":[x,y],"at":0.5} ] }
Rules: all visible text in %(lang)s and SHORT. Match emotion to the narration (laugh/happy/sad/cry/shocked/worried/angry/scared/thinking).
Vary backgrounds, shots and gestures from scene to scene; use infographics (counter for years/ages, chart for trends, icon for the key object,
map for places, tag for a term) when the narration has numbers, time, places or a definition; a title card (no chars) for hooks and key
statements. Keep each narration's main idea visible. Do not put text inside chars. Never repeat the same spec twice in a row."""


def plan_prompt(lang_name):
    return SPEC_HELP % {"bg": "|".join(BGS), "expr": "|".join(EXPRS), "gest": "|".join(GESTURES), "icon": "|".join(ICONS), "lang": lang_name}


def parse_plan(text, n):
    t = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, flags=re.S)
        data = json.loads(m.group(0)) if m else {}
    sc = data.get("scenes") if isinstance(data, dict) else data
    sc = [x for x in (sc or []) if isinstance(x, dict)]
    return (sc + [None] * n)[:n]


def plan_specs(call, scenes, heroes, lang_name="English", style="", batch=8, log=None):
    """call(system, user) -> текст от Claude. scenes: список текстов диктора. Возвращает список спецификаций."""
    out = []
    hero_txt = ", ".join("%s (%s)" % (h["name"], h.get("description", "")[:60]) for h in heroes) or "(no named heroes: invent one)"
    for b0 in range(0, len(scenes), batch):
        part = scenes[b0:b0 + batch]
        user = "Heroes: %s\nStory style: %s\n\nNarrations:\n%s" % (hero_txt, style[:200], "\n".join("%d. %s" % (i + 1, s) for i, s in enumerate(part)))
        if log:
            log("ИИ планирует 2D-анимацию: сцены %d-%d из %d" % (b0 + 1, b0 + len(part), len(scenes)))
        try:
            out += parse_plan(call(plan_prompt(lang_name), user), len(part))
        except Exception as ex:
            if log:
                log("План анимации не получился (%s), использую простую" % str(ex)[:80])
            out += [None] * len(part)
    return out


# ------------------------------------------------------------------ вывод видео
def frame_size(vertical, scale=1.0):
    W, H = (720, 1280) if vertical else (1280, 720)
    return int(W * scale) // 2 * 2, int(H * scale) // 2 * 2


def render_scene(spec, out_path, dur, audio=None, vertical=False, seed=1, ffmpeg="ffmpeg", fps=FPS, progress=None, cancel=None, scale=1.0):
    """Рисует сцену в mp4 (без звука). dur: секунд. Рот двигается под audio, если у героя talk."""
    W, H = frame_size(vertical, scale)
    env = Envelope(audio, ffmpeg) if (audio and any(c.get("talk") for c in spec.get("chars", []))) else None
    sc = Scene(spec, W, H, dur, env, seed)
    n = int(round(dur * fps))
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(out_path)]
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    try:
        for i in range(n):
            if cancel is not None and cancel():
                raise RuntimeError("остановлено")
            try:
                p.stdin.write(sc.frame(i / float(fps)).tobytes())
            except (BrokenPipeError, OSError):
                raise RuntimeError("FFmpeg остановился: " + p.stderr.read().decode("utf-8", "ignore")[-300:])
            if progress and i % 20 == 0:
                progress(i / float(n))
        p.stdin.close()
        err = p.stderr.read().decode("utf-8", "ignore")
        if p.wait() != 0:
            raise RuntimeError(err[-400:] or "ffmpeg завершился с ошибкой")
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        raise
    return out_path


def render_still(spec, path, t=1.2, dur=4.0, vertical=False, seed=1, scale=1.0):
    W, H = frame_size(vertical, scale)
    Scene(spec, W, H, dur, None, seed).frame(t).save(str(path))
    return path


# =====================================================================================================
# ВЕРСИЯ 2: больше фонов, шапки, призрак, 3D, панели, нарезка кадров (монтаж) внутри сцены
# =====================================================================================================
from PIL import ImageChops

BGS += ["kitchen", "bedroom", "gym", "party", "citynight", "lab", "yellow", "lilac", "mint", "grid", "skyline", "dark", "cafe", "wall"]
ELEMENTS += ["battery", "calendar", "clock", "gauge", "stop", "heart", "dna", "wave", "agetag", "bubble", "burst", "bolt", "cubes", "cube3d",
             "thermo", "tree", "phone", "cards", "stamp", "paper", "eye"]
SHOTS.append("tiny")
SHOT_CFG["tiny"] = dict(u=0.030, ref="feet", yv=0.84, b=(-6.6, -1.7, 6.6, 10.7))
HATS = ["cap", "beanie", "bucket", "hair"]
_CHARSTYLE = {"default": ""}
FXS = ["rain", "snow", "confetti", "sparks", "dust"]
TRANS = ["cut", "flash", "whip", "fade"]
CPAL = [(231, 76, 60), (52, 152, 219), (46, 204, 113), (241, 196, 15), (155, 89, 182), (230, 126, 34)]


def _R(d, BW, BH, x0, y0, x1, y1, col, r=0):
    box = (BW * x0, BH * y0, BW * x1, BH * y1)
    if r:
        d.rounded_rectangle(box, radius=BH * r, fill=col)
    else:
        d.rectangle(box, fill=col)


def _blurred(im, f):
    return im.filter(ImageFilter.GaussianBlur(im.height * f))


def _shop_row(d, BW, BH, rnd, y_top, y_floor):
    cols = [(236, 222, 196), (205, 224, 214), (240, 206, 190), (214, 214, 232), (232, 232, 214), (222, 200, 214)]
    awn = [(240, 190, 60), (214, 90, 80), (70, 160, 150), (230, 150, 70)]
    x = -BW * 0.02
    while x < BW:
        w = BW * rnd.uniform(0.15, 0.22)
        c = rnd.choice(cols)
        d.rectangle((x, BH * y_top, x + w, BH * y_floor), fill=c)
        for i in range(3):
            d.rectangle((x + w * (0.10 + i * 0.3), BH * (y_top + 0.06), x + w * (0.30 + i * 0.3), BH * (y_top + 0.17)), fill=(176, 206, 224))
        d.rectangle((x, BH * (y_floor - 0.22), x + w, BH * (y_floor - 0.17)), fill=rnd.choice(awn))
        d.rectangle((x + w * 0.32, BH * (y_floor - 0.17), x + w * 0.68, BH * y_floor), fill=(150, 124, 100))
        x += w


def _bg2(kind, BW, BH, rnd):
    if kind in ("street", "cafe"):
        im = _vgrad(BW, BH, (206, 214, 222), (232, 226, 214))
        d = ImageDraw.Draw(im)
        _shop_row(d, BW, BH, rnd, 0.14, 0.76)
        tx = BW * rnd.uniform(0.55, 0.72)
        d.rectangle((tx - BW * 0.008, BH * 0.5, tx + BW * 0.008, BH * 0.78), fill=(110, 86, 64))
        d.ellipse((tx - BW * 0.06, BH * 0.28, tx + BW * 0.06, BH * 0.58), fill=(112, 176, 108))
        d.rectangle((0, BH * 0.76, BW, BH), fill=(214, 184, 144))
        return _blurred(im, 0.007)
    if kind == "kitchen":
        im = _vgrad(BW, BH, (170, 204, 198), (150, 190, 184))
        d = ImageDraw.Draw(im)
        _R(d, BW, BH, 0.04, 0.08, 0.34, 0.30, (96, 160, 160), 0.01)
        _R(d, BW, BH, 0.66, 0.08, 0.96, 0.30, (96, 160, 160), 0.01)
        _R(d, BW, BH, 0.38, 0.12, 0.62, 0.58, (150, 206, 236))
        d.ellipse((BW * 0.36, BH * 0.46, BW * 0.66, BH * 0.8), fill=(126, 190, 112))
        _R(d, BW, BH, 0.0, 0.58, 1.0, 0.64, (214, 188, 150))
        _R(d, BW, BH, 0.0, 0.64, 1.0, 0.8, (120, 176, 176))
        _R(d, BW, BH, 0.0, 0.8, 1.0, 1.0, (196, 144, 92))
        return _blurred(im, 0.006)
    if kind == "bedroom":
        im = _vgrad(BW, BH, (84, 76, 118), (60, 52, 92))
        d = ImageDraw.Draw(im)
        _R(d, BW, BH, 0.1, 0.1, 0.34, 0.56, (24, 34, 86))
        d.ellipse((BW * 0.2, BH * 0.18, BW * 0.24, BH * 0.18 + BW * 0.04), fill=(250, 250, 236))
        _R(d, BW, BH, 0.1, 0.1, 0.12, 0.56, (226, 176, 60))
        _R(d, BW, BH, 0.32, 0.1, 0.34, 0.56, (226, 176, 60))
        _R(d, BW, BH, 0.66, 0.5, 0.98, 0.78, (70, 150, 150), 0.02)
        _R(d, BW, BH, 0.0, 0.78, 1.0, 1.0, (120, 84, 62))
        return _blurred(im, 0.006)
    if kind == "gym":
        im = _vgrad(BW, BH, (34, 44, 96), (24, 30, 70))
        d = ImageDraw.Draw(im)
        cols = [(240, 190, 60), (220, 90, 120), (90, 160, 230), (120, 210, 150), (240, 130, 70)]
        for r_ in range(4):
            for i in range(26):
                d.ellipse((BW * (0.02 + i * 0.04), BH * (0.12 + r_ * 0.07), BW * (0.02 + i * 0.04) + BH * 0.03, BH * (0.12 + r_ * 0.07) + BH * 0.03), fill=rnd.choice(cols))
        _R(d, BW, BH, 0.0, 0.62, 1.0, 1.0, (222, 150, 76))
        d.ellipse((BW * 0.3, BH * 0.78, BW * 0.7, BH * 0.96), outline=(250, 236, 210), width=max(2, int(BH * 0.006)))
        _R(d, BW, BH, 0.84, 0.18, 0.96, 0.36, (240, 240, 244))
        d.rectangle((BW * 0.86, BH * 0.29, BW * 0.94, BH * 0.32), fill=(230, 70, 50))
        return _blurred(im, 0.005)
    if kind == "party":
        im = _vgrad(BW, BH, (240, 224, 196), (226, 206, 176))
        d = ImageDraw.Draw(im)
        for i in range(18):
            x = BW * i / 17.0
            d.polygon([(x, BH * 0.03), (x + BW * 0.035, BH * 0.03), (x + BW * 0.0175, BH * 0.12)], fill=CPAL[i % 6])
        for bx, c in ((0.1, (230, 70, 60)), (0.9, (60, 130, 230)), (0.82, (240, 200, 60))):
            d.ellipse((BW * bx - BH * 0.07, BH * 0.3, BW * bx + BH * 0.07, BH * 0.3 + BH * 0.18), fill=c)
        _R(d, BW, BH, 0.0, 0.8, 1.0, 1.0, (168, 118, 82))
        _R(d, BW, BH, 0.2, 0.62, 0.8, 0.66, (122, 84, 60))
        for lx in (0.24, 0.5, 0.76):
            _R(d, BW, BH, lx, 0.66, lx + 0.012, 0.82, (122, 84, 60))
        return _blurred(im, 0.004)
    if kind == "citynight":
        im = _vgrad(BW, BH, (26, 28, 70), (60, 44, 100))
        d = ImageDraw.Draw(im)
        x = 0.0
        while x < BW:
            w = BW * rnd.uniform(0.04, 0.09)
            h = BH * rnd.uniform(0.25, 0.62)
            d.rectangle((x, BH * 0.9 - h, x + w, BH * 0.9), fill=(18, 20, 44))
            for _ in range(int(w * h / (BW * BH) * 220)):
                wx, wy = x + rnd.random() * w, BH * 0.9 - h + rnd.random() * h
                d.rectangle((wx, wy, wx + BH * 0.008, wy + BH * 0.012), fill=(250, 210, 110) if rnd.random() < 0.6 else (60, 60, 90))
            x += w
        _R(d, BW, BH, 0.0, 0.9, 1.0, 1.0, (24, 26, 56))
        return _blurred(im, 0.002)
    if kind == "lab":
        im = _vgrad(BW, BH, (190, 198, 208), (156, 164, 176))
        d = ImageDraw.Draw(im)
        hz = BH * 0.52
        d.polygon([(0, hz), (BW, hz), (BW, BH), (0, BH)], fill=(206, 208, 212))
        for i in range(-8, 9):
            d.line([(BW * 0.5 + i * BW * 0.012, hz), (BW * 0.5 + i * BW * 0.16, BH)], fill=(176, 180, 188), width=2)
        for j in range(1, 7):
            y = hz + (BH - hz) * (j / 6.0) ** 1.7
            d.line([(0, y), (BW, y)], fill=(176, 180, 188), width=2)
        for px_ in (0.08, 0.35, 0.65, 0.92):
            d.rectangle((BW * px_ - BW * 0.012, BH * 0.1, BW * px_ + BW * 0.012, hz), fill=(150, 156, 168))
        for i in range(6):
            d.ellipse((BW * (0.16 + i * 0.13), BH * 0.14, BW * (0.16 + i * 0.13) + BH * 0.04, BH * 0.14 + BH * 0.04), fill=(236, 220, 190))
        return _blurred(im, 0.002)
    if kind in ("yellow", "lilac", "mint"):
        a, b, f = {"yellow": ((250, 204, 78), (246, 196, 70), (112, 112, 120)), "lilac": ((202, 184, 226), (190, 170, 218), (148, 128, 170)),
                   "mint": ((196, 230, 218), (186, 222, 208), (146, 178, 166))}[kind]
        im = _vgrad(BW, BH, a, b)
        _R(ImageDraw.Draw(im), BW, BH, 0.0, 0.82, 1.0, 1.0, f)
        return im
    if kind == "grid":
        im = _vgrad(BW, BH, (14, 22, 58), (8, 12, 36))
        d = ImageDraw.Draw(im)
        for i in range(0, BW, max(8, int(BH * 0.06))):
            d.line([(i, 0), (i, BH)], fill=(24, 40, 88), width=1)
        for j in range(0, BH, max(8, int(BH * 0.06))):
            d.line([(0, j), (BW, j)], fill=(24, 40, 88), width=1)
        return im
    if kind == "skyline":
        im = _vgrad(BW, BH, (150, 200, 238), (200, 226, 244))
        d = ImageDraw.Draw(im)
        x = 0.0
        while x < BW:
            w = BW * rnd.uniform(0.07, 0.13)
            h = BH * rnd.uniform(0.3, 0.62)
            d.rectangle((x, BH * 0.84 - h, x + w, BH * 0.84), fill=(214, 186, 140))
            x += w
        _R(d, BW, BH, 0.0, 0.84, 1.0, 1.0, (62, 64, 74))
        for i in range(8):
            _R(d, BW, BH, 0.04 + i * 0.12, 0.915, 0.1 + i * 0.12, 0.925, (232, 232, 232))
        return _blurred(im, 0.003)
    if kind == "dark":
        return _rgrad(Image.new("RGB", (BW, BH)), (14, 16, 34), (2, 3, 8), 0.5, 0.55, 0.8)
    if kind == "classroom":
        im = _vgrad(BW, BH, (226, 214, 186), (214, 198, 166))
        d = ImageDraw.Draw(im)
        _R(d, BW, BH, 0.2, 0.1, 0.8, 0.5, (52, 104, 78), 0.01)
        _R(d, BW, BH, 0.0, 0.78, 1.0, 1.0, (178, 142, 100))
        return _blurred(im, 0.006)
    if kind == "wall":
        im = _vgrad(BW, BH, (226, 214, 190), (210, 196, 170))
        _R(ImageDraw.Draw(im), BW, BH, 0.0, 0.8, 1.0, 1.0, (176, 140, 100))
        return _blurred(im, 0.004)
    return None


_make_bg_v1 = make_bg


def make_bg(kind, W, H, seed=1):
    BW, BH = int(W * 1.12), int(H * 1.12)
    if kind in BGS_V2:
        try:
            im = _bg2(kind, BW, BH, random.Random(seed))
            if im is not None:
                return im
        except Exception:
            pass
    return _make_bg_v1(kind, W, H, seed)


BGS_V2 = ("street", "cafe", "kitchen", "bedroom", "gym", "party", "citynight", "lab", "yellow", "lilac", "mint", "grid", "skyline", "dark", "classroom", "wall")
_make_stars_v1 = make_stars


def make_stars(kind, W, H, seed=2):
    return _make_stars_v1(kind, W, H, seed) if kind in ("night", "space", "ocean", "sunset") else (_make_stars_v1("night", W, H, seed)[:14] if kind in ("grid", "dark", "citynight") else [])


_draw_particles_v1 = draw_particles


def draw_particles(d, kind, stars, t, W, H):
    _draw_particles_v1(d, "night" if kind in ("grid", "dark", "citynight") else kind, stars, t, W, H)


# ---------------------------------------------------------------- шапки и причёски
def draw_hat(d, cx, cy, r, hat):
    kind, col = hat
    dark = shade(col, 0.7)
    if kind == "cap":
        d.pieslice((cx - r * 1.02, cy - r * 1.3, cx + r * 1.02, cy + r * 0.62), 180, 360, fill=col)
        d.rounded_rectangle((cx - r * 0.05, cy - r * 0.5, cx + r * 1.45, cy - r * 0.32), radius=r * 0.09, fill=dark)
    elif kind == "beanie":
        d.pieslice((cx - r * 1.04, cy - r * 1.34, cx + r * 1.04, cy + r * 0.7), 180, 360, fill=col)
        d.rounded_rectangle((cx - r * 1.04, cy - r * 0.56, cx + r * 1.04, cy - r * 0.3), radius=r * 0.1, fill=dark)
        d.ellipse((cx - r * 0.2, cy - r * 1.58, cx + r * 0.2, cy - r * 1.18), fill=dark)
    elif kind == "bucket":
        d.polygon([(cx - r * 0.82, cy - r * 0.2), (cx - r * 0.62, cy - r * 1.12), (cx + r * 0.62, cy - r * 1.12), (cx + r * 0.82, cy - r * 0.2)], fill=col)
        d.ellipse((cx - r * 1.25, cy - r * 0.42, cx + r * 1.25, cy + r * 0.0), fill=dark)
        d.polygon([(cx - r * 0.82, cy - r * 0.2), (cx - r * 0.62, cy - r * 1.12), (cx + r * 0.62, cy - r * 1.12), (cx + r * 0.82, cy - r * 0.2)], fill=col)
    else:   # hair
        d.pieslice((cx - r * 1.04, cy - r * 1.12, cx + r * 1.04, cy + r * 0.9), 170, 370, fill=col)
        d.ellipse((cx - r * 1.1, cy - r * 0.55, cx - r * 0.7, cy + r * 0.35), fill=col)


_draw_figure_v1 = draw_figure


def draw_figure(d, k, o, u, color, rim, face, pose, shot):
    _draw_figure_v1(d, k, o, u, color, rim, face, pose, shot)
    if face.get("hat"):
        draw_hat(d, o[0], o[1], u, face["hat"])


_get_figure_v1 = get_figure


def get_figure(shot, W, H, color, rim, face, pose, flip):
    # ключ кэша v1 не знает про шапку: для героев в шапках кэшируем отдельно
    if not (face.get("hat") or face.get("style") or face.get("acc") or face.get("skin")):
        return _get_figure_v1(shot, W, H, color, rim, face, pose, flip)
    cfg = SHOT_CFG[shot]
    u = cfg["u"] * H
    key = ("hat", shot, int(u), color, rim, flip, face["expr"], bool(face.get("blink")), face.get("mouth", 0), face.get("look", (0, 0)),
           face.get("tear"), bool(face.get("sweat")), pose["la"], pose["ra"], pose.get("leg", (0, 0)), face.get("hat"),
           face.get("style"), face.get("acc"), tuple(face.get("skin") or ()), bool(face.get("brows")))
    im = SPRITES.get(key)
    if im is None:
        bx0, by0, bx1, by1 = cfg["b"]
        w, h = (bx1 - bx0) * u, (by1 - by0 + 0.6) * u
        kk = 2
        o = (-bx0 * u * kk, (-by0 + 0.6) * u * kk)
        im = sprite(w, h, lambda dd, k: draw_figure(dd, k, o, u * k, color, rim, face, pose, shot), kk)
        if flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        SPRITES.put(key, im)
    return im, (-cfg["b"][0] * u, (-cfg["b"][1] + 0.6) * u)


# ---------------------------------------------------------------- персонажи: шапки, призрак, прозрачность
def _draw_chars_v2(self, base, t):
    W, H = self.W, self.H
    ids = list(self.spec.get("chars", []))
    ids.sort(key=lambda c: {"tiny": 0, "full": 1, "medium": 2, "close": 3}.get(c.get("shot", "full"), 1))
    spec0 = self.spec
    for i, ch in enumerate(ids):
        self.spec = dict(spec0, chars=[ch])
        sub = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hat = (ch.get("hat"), tuple(ch.get("hatrgb") or (240, 200, 40))) if ch.get("hat") in HATS else None
        self._cur_hat, self._cur_i = hat, i
        _draw_one_char(self, sub, t, ch, i)
        al = 1.0
        if ch.get("ghost"):
            al = 0.10
        elif ch.get("alpha"):
            a0, a1 = ch["alpha"]
            al = a0 + (a1 - a0) * ease_io(t / max(0.5, self.dur - 0.3))
        if al < 0.99:
            a = sub.getchannel("A").point(lambda v, al=al: int(v * al))
            sub.putalpha(a)
            base.paste(sub, (0, 0), sub)
            if ch.get("ghost") or al < 0.4:
                self._ghost_eyes(base, ch, t, max(al, 0.9 if ch.get("ghost") else al))
        else:
            base.paste(sub, (0, 0), sub)
    self.spec = spec0


def _draw_one_char(self, sub, t, ch, i):
    """Рисует одного героя (код v1 draw_chars), в sub; запоминает позицию головы."""
    # v1 рисует через base.paste: временно подменяем face-словарь, добавляя шапку
    global get_figure
    hat = self._cur_hat
    orig = get_figure

    extra = dict((k_, ch[k_]) for k_ in ("style", "skin", "acc") if ch.get(k_))

    def gf(shot, W, H, color, rim, face, pose, flip):
        if hat:
            face = dict(face, hat=hat)
        if extra:
            face = dict(face, **extra)
        return orig(shot, W, H, color, rim, face, pose, flip)
    get_figure = gf
    try:
        _draw_chars_v1(self, sub, t)
    finally:
        get_figure = orig
    cfg = SHOT_CFG[ch.get("shot", "full")]
    self._head = ch


def _ghost_eyes(self, base, ch, t, a):
    W, H = self.W, self.H
    cfg = SHOT_CFG[ch.get("shot", "full")]
    u = cfg["u"] * H
    x_f = ch["x"]
    mv = ch.get("move")
    if mv:
        x_f = mv[0] + (mv[1] - mv[0]) * ease_io(t / max(0.5, self.dur - 0.3))
    cx = x_f * W
    cy = (cfg["yv"] * H - 9.9 * u) if cfg["ref"] == "feet" else cfg["yv"] * H
    cy += math.sin(t * 2.2 + self._cur_i * 0.37) * 0.05 * u
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse((cx - u * 0.95, cy - u * 0.5, cx + u * 0.95, cy + u * 0.45), fill=(40, 44, 70, 90))
    blink = any(abs(t - b) < 0.07 for b in self.blinks)
    for sgn in (-1, 1):
        ex = cx + sgn * 0.40 * u
        if blink:
            d.line([(ex - u * 0.14, cy), (ex + u * 0.14, cy)], fill=(255, 255, 255, 255), width=max(2, int(u * 0.06)))
        else:
            d.ellipse((ex - u * 0.15, cy - u * 0.2, ex + u * 0.15, cy + u * 0.2), fill=(255, 255, 255, int(255 * a)))
    base.paste(ov, (0, 0), ov)


_draw_chars_v1 = Scene.draw_chars
Scene.draw_chars = _draw_chars_v2
Scene._ghost_eyes = _ghost_eyes


# ---------------------------------------------------------------- новые элементы
def _pop(lt, dur=0.4):
    return clamp(ease_back(lt / dur), 0.04, 1.12)


def _glow(base_rgba_fn, W, H, pad, blur, strength=1.0):
    pass


def _panel(d, box, r, fill=(12, 16, 40, 230), outline=None, w=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=w)


def _hms(s):
    try:
        p = [int(x) for x in str(s).split(":")]
        while len(p) < 3:
            p = [0] + p
        return p[0] * 3600 + p[1] * 60 + p[2]
    except Exception:
        return 0


def el_battery(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    a = float(e.get("from", e.get("value", 80)))
    b = float(e.get("to", e.get("value", a)))
    v = a + (b - a) * ease_io(lt / max(0.5, float(e.get("span", 2.5))))
    cx, cy = pos_xy(e.get("pos", "topright"), W, H, (0.82, 0.08))
    s = self.fs(0.05)
    p = _pop(lt)
    bw, bh = s * 5.6 * p, s * 1.15 * p
    _panel(d, (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), bh * 0.3, (14, 18, 30, 240), (130, 140, 160, 255))
    col = (72, 200, 112) if v > 50 else ((240, 190, 52) if v > 20 else (232, 72, 72))
    if p > 0.9:
        d.text((cx - bw * 0.36, cy), str(e.get("label", "BATTERY"))[:9], font=font(max(7, int(s * 0.22))), fill=(190, 198, 215, 255), anchor="mm")
        x0, x1 = cx - bw * 0.14, cx + bw * 0.2
        d.rounded_rectangle((x0, cy - bh * 0.22, x1, cy + bh * 0.22), radius=bh * 0.1, outline=(150, 160, 180, 255), width=2)
        d.rounded_rectangle((x0 + 3, cy - bh * 0.22 + 3, x0 + 3 + (x1 - x0 - 6) * clamp(v / 100.0), cy + bh * 0.22 - 3), radius=bh * 0.08, fill=col + (255,))
        d.text((cx + bw * 0.36, cy), "%d%%" % int(round(v)), font=font(max(9, int(s * 0.46))), fill=col + (255,), anchor="mm")


def el_calendar(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.3 * float(e.get("size", 1.0))) * _pop(lt) / 1.0
    w, h = s * 0.8, s * 0.85
    d.rounded_rectangle((cx - w / 2 + 6, cy - h / 2 + 8, cx + w / 2 + 6, cy + h / 2 + 8), radius=s * 0.08, fill=(0, 0, 0, 90))
    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=s * 0.08, fill=(246, 246, 250, 255), outline=(220, 70, 70, 255), width=max(2, int(s * 0.025)))
    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy - h / 2 + h * 0.3), radius=s * 0.08, fill=(220, 62, 62, 255))
    d.text((cx, cy - h / 2 + h * 0.15), str(e.get("weekday", "MONDAY")), font=font(max(8, int(s * 0.12))), fill=WHITE, anchor="mm")
    day = str(e.get("day", "14"))
    d.text((cx, cy + h * 0.12), day, font=font(max(8, int(s * 0.46))), fill=(30, 32, 44, 255), anchor="mm")
    if e.get("month"):
        d.text((cx, cy + h * 0.38), str(e["month"]), font=font(max(8, int(s * 0.1))), fill=(110, 112, 130, 255), anchor="mm")


def el_clock(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.2 * float(e.get("size", 1.0)))
    if e.get("from") is not None:
        v = _hms(e.get("from")) + (1 if str(e.get("dir", "up")) != "down" else -1) * int(lt)
        v = max(0, v)
        txt = "%02d:%02d:%02d" % (v // 3600, (v // 60) % 60, v % 60)
    else:
        txt = str(e.get("text", "11:59:54"))
    f = font(int(s * 0.62))
    tw = text_w(txt, int(s * 0.62))
    p = _pop(lt)
    bw, bh = (tw + s * 0.8) * p, s * 1.1 * p
    red = bool(e.get("red", True))
    _panel(d, (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), s * 0.14, (14, 14, 20, 245), (60, 62, 76, 255))
    if p > 0.9:
        col = (255, 70, 50, 255) if red else (110, 230, 255, 255)
        for off, al in ((6, 40), (3, 90)):
            d.text((cx, cy), txt, font=f, fill=col[:3] + (al,), anchor="mm", stroke_width=off)
        d.text((cx, cy), txt, font=f, fill=col, anchor="mm")


def el_gauge(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    r = self.fs(0.13 * float(e.get("size", 1.0))) * _pop(lt)
    a = float(e.get("from", e.get("value", 2)))
    b = float(e.get("to", e.get("value", a)))
    v = clamp((a + (b - a) * ease_io(lt / 1.8)) / 10.0)
    w = max(4, int(r * 0.28))
    for i, col in enumerate(((72, 200, 112), (240, 200, 60), (232, 72, 72))):
        d.arc((cx - r, cy - r, cx + r, cy + r), 180 + i * 60, 240 + i * 60, fill=col + (255,), width=w)
    ang = math.radians(180 + 180 * v)
    d.line([(cx, cy), (cx + math.cos(ang) * r * 0.85, cy + math.sin(ang) * r * 0.85)], fill=(245, 245, 250, 255), width=max(3, int(r * 0.07)))
    d.ellipse((cx - r * 0.09, cy - r * 0.09, cx + r * 0.09, cy + r * 0.09), fill=(245, 245, 250, 255))
    d.text((cx, cy + r * 0.38), "%s: %d" % (str(e.get("label", "PAIN")), int(round(v * 10))), font=font(max(8, int(r * 0.26))), fill=WHITE, anchor="mm")


def el_stop(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    r = self.fs(0.2 * float(e.get("size", 1.0))) * _pop(lt)
    pts = [(cx + math.cos(math.radians(22.5 + i * 45)) * r, cy + math.sin(math.radians(22.5 + i * 45)) * r) for i in range(8)]
    d.polygon(pts, fill=(216, 52, 48, 255), outline=(248, 240, 240, 255))
    pts2 = [(cx + math.cos(math.radians(22.5 + i * 45)) * r * 0.88, cy + math.sin(math.radians(22.5 + i * 45)) * r * 0.88) for i in range(8)]
    d.line(pts2 + [pts2[0]], fill=(250, 240, 240, 255), width=max(2, int(r * 0.04)))
    d.text((cx, cy), str(e.get("text", "STOP")), font=font(int(r * 0.52)), fill=WHITE, anchor="mm")


def _heart_pts(cx, cy, s, n=60):
    pts = []
    for i in range(n + 1):
        a = i / float(n) * 2 * math.pi
        x = 16 * math.sin(a) ** 3
        y = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
        pts.append((cx + x * s / 17.0, cy + y * s / 17.0))
    return pts


def el_heart(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.16 * float(e.get("size", 1.0)))
    beat = 1.0 + 0.09 * max(0.0, math.sin(t * 7.0)) ** 3 * (0 if e.get("still") else 1)
    s *= _pop(lt) * beat
    pts = _heart_pts(cx, cy, s)
    if e.get("kind") == "neon":
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glow).line(pts, fill=(255, 60, 150, 255), width=max(4, int(s * 0.16)))
        glow = glow.filter(ImageFilter.GaussianBlur(s * 0.12))
        ov.alpha_composite(glow)
        d.line(pts, fill=(255, 150, 210, 255), width=max(3, int(s * 0.07)))
    else:
        d.polygon(pts, fill=(224, 52, 56, 255))
        d.polygon(_heart_pts(cx - s * 0.2, cy - s * 0.25, s * 0.35, 30), fill=(244, 120, 120, 120))
    if e.get("text"):
        fz = int(s * 0.62)
        tw = max(text_w(str(e["text"]), fz), text_w(str(e.get("sub", "")), int(s * 0.28)))
        if cx + s * 1.5 + tw > W * 0.97:        # не влезает справа: подпись под сердцем
            d.text((cx, cy + s * 1.45), str(e["text"]), font=font(fz), fill=WHITE, anchor="mm")
            if e.get("sub"):
                d.text((cx, cy + s * 2.05), str(e["sub"]), font=font(int(s * 0.28)), fill=(200, 210, 235, 255), anchor="mm")
        else:
            d.text((cx + s * 1.5, cy - s * 0.1), str(e["text"]), font=font(fz), fill=WHITE, anchor="lm")
            if e.get("sub"):
                d.text((cx + s * 1.5, cy + s * 0.5), str(e["sub"]), font=font(int(s * 0.28)), fill=(200, 210, 235, 255), anchor="lm")


def el_dna(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    wd = W * (0.8 if H <= W else 0.9) * ease_out(lt / 0.6)
    amp = self.fs(0.09)
    n = 46
    ph = t * 1.6
    cols = [(90, 150, 240), (230, 90, 100), (245, 200, 70), (110, 220, 160)]
    for i in range(n):
        x = cx - wd / 2 + wd * i / (n - 1.0)
        y1 = cy + math.sin(i * 0.5 + ph) * amp
        y2 = cy - math.sin(i * 0.5 + ph) * amp
        c = cols[i % 4]
        d.line([(x, y1), (x, y2)], fill=c + (170,), width=max(2, int(amp * 0.05)))
        z = math.cos(i * 0.5 + ph)
        r1, r2 = amp * (0.1 + 0.04 * z), amp * (0.1 - 0.04 * z)
        d.ellipse((x - r1, y1 - r1, x + r1, y1 + r1), fill=(120, 170, 255, 255))
        d.ellipse((x - r2, y2 - r2, x + r2, y2 + r2), fill=(255, 130, 140, 255))
    if e.get("text"):
        s = self.fs(0.04)
        tw = text_w(str(e["text"]), s)
        _panel(d, (cx - tw / 2 - s * 0.6, cy - amp * 1.9 - s * 0.7, cx + tw / 2 + s * 0.6, cy - amp * 1.9 + s * 0.7), s * 0.3, (245, 200, 70, 255))
        d.text((cx, cy - amp * 1.9), str(e["text"]), font=font(s), fill=(30, 26, 10, 255), anchor="mm")


def el_wave(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.5, 0.88]), W, H)
    wd = W * 0.92 * ease_out(lt / 0.5)
    amp = self.fs(0.05 * float(e.get("size", 1.0)))
    col = hex2rgb(e.get("color", "#E8403C")) + (255,)
    pts = []
    n = 160
    for i in range(n + 1):
        x = cx - wd / 2 + wd * i / n
        u = (i / float(n)) * 6.0 - t * 1.6
        if e.get("kind", "ecg") == "ecg":
            f = u % 1.0
            y = (-1.0 if 0.40 < f < 0.43 else (1.4 if 0.43 <= f < 0.47 else (-0.5 if 0.47 <= f < 0.5 else (0.25 if 0.62 < f < 0.76 else 0)))) * amp
            if e.get("flat"):
                y = math.sin(u * 5) * amp * 0.12
        else:
            y = math.sin(u * 6.28) * amp
        pts.append((x, cy + y))
    d.line(pts, fill=col, width=max(2, int(H * 0.005)), joint="curve")


def el_agetag(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.5, 0.2]), W, H)
    s = self.fs(0.04 * float(e.get("size", 1.0)))
    txt = str(e.get("text", "54 YEARS"))
    cy += math.sin(t * 2.4 + cx) * s * 0.18 - (1 - ease_out(lt / 0.3)) * s
    tw = text_w(txt, s)
    c = hex2rgb(e.get("color", "#2E8F60")) if e.get("color") else (46, 143, 96)
    _panel(d, (cx - tw / 2 - s * 0.6, cy - s * 0.8, cx + tw / 2 + s * 0.6, cy + s * 0.8), s * 0.25, c + (240,), (255, 255, 255, 120), 2)
    d.text((cx, cy), txt, font=font(s), fill=WHITE, anchor="mm")


def el_bubble(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.7, 0.28]), W, H)
    s = self.fs(0.2 * float(e.get("size", 1.0))) * _pop(lt)
    tw, th = s * 1.1, s * 0.75
    d.ellipse((cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2), fill=(246, 246, 252, 245), outline=(40, 44, 70, 255), width=max(2, int(s * 0.02)))
    tx, ty = pos_xy(e.get("tail", [0.58, 0.45]), W, H)
    for i, f in enumerate((0.25, 0.5, 0.75)):
        r = s * (0.07 - 0.02 * i)
        x, y = cx + (tx - cx) * (0.5 + f * 0.5), cy + (ty - cy) * (0.5 + f * 0.5)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(246, 246, 252, 245), outline=(40, 44, 70, 255), width=2)
    if e.get("kind") in ICONS:
        key = ("icon", e["kind"], int(s * 0.5), 0.0)
        im = SPRITES.get(key)
        if im is None:
            im = icon_sprite(e["kind"], int(s * 0.5), 0.0)
            SPRITES.put(key, im)
        ov.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))
    elif e.get("text"):
        d.text((cx, cy), str(e["text"]), font=font(int(s * 0.3)), fill=(30, 32, 50, 255), anchor="mm")


def el_burst(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.75, 0.3]), W, H)
    r = self.fs(0.13 * float(e.get("size", 1.0))) * _pop(lt, 0.3)
    pts = []
    for i in range(24):
        a = i / 24.0 * 2 * math.pi + 0.15 * math.sin(t * 3)
        rr = r if i % 2 == 0 else r * 0.68
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    col = hex2rgb(e.get("color", "#E0463C"))
    d.polygon(pts, fill=col + (255,), outline=(255, 235, 200, 255))
    d.text((cx, cy), str(e.get("text", "POP!")), font=font(max(8, int(r * 0.34))), fill=WHITE, anchor="mm", stroke_width=2, stroke_fill=(70, 20, 20, 255))


def el_bolt(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.3 * float(e.get("size", 1.0)))
    pts = [(cx + s * 0.1, cy - s * 0.5), (cx - s * 0.22, cy + s * 0.04), (cx - s * 0.02, cy + s * 0.04), (cx - s * 0.12, cy + s * 0.52),
           (cx + s * 0.24, cy - s * 0.08), (cx + s * 0.03, cy - s * 0.08)]
    on = (lt < 0.25) or (math.sin(t * 17) > -0.3)
    if on:
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(g).polygon(pts, fill=(120, 190, 255, 255))
        ov.alpha_composite(g.filter(ImageFilter.GaussianBlur(s * 0.08)))
        d.polygon(pts, fill=(255, 244, 150, 255), outline=(255, 255, 255, 255))
    if e.get("text"):
        d.text((cx + s * 0.5, cy), str(e["text"]), font=font(int(s * 0.2)), fill=WHITE, anchor="lm", stroke_width=2, stroke_fill=(10, 20, 60, 255))


def _iso(cx, cy, w):
    return [(cx, cy - w * 0.5), (cx + w * 0.87, cy), (cx, cy + w * 0.5), (cx - w * 0.87, cy)]


def _cube_iso(d, cx, cy, w, col):
    top = [(cx, cy - w * 0.5), (cx + w * 0.5, cy - w * 0.25), (cx, cy), (cx - w * 0.5, cy - w * 0.25)]
    left = [(cx - w * 0.5, cy - w * 0.25), (cx, cy), (cx, cy + w * 0.5), (cx - w * 0.5, cy + w * 0.25)]
    right = [(cx, cy), (cx + w * 0.5, cy - w * 0.25), (cx + w * 0.5, cy + w * 0.25), (cx, cy + w * 0.5)]
    d.polygon(top, fill=shade(col, 1.15) + (255,), outline=shade(col, 0.6) + (255,))
    d.polygon(left, fill=shade(col, 0.82) + (255,), outline=shade(col, 0.6) + (255,))
    d.polygon(right, fill=shade(col, 0.62) + (255,), outline=shade(col, 0.5) + (255,))


def el_cubes(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.68, 0.74]), W, H)
    w = self.fs(0.09 * float(e.get("size", 1.0)))
    n = int(clamp(float(e.get("n", 4)), 2, 6))
    rnd = random.Random(self.seed + 5)
    items = []
    for gx in range(n):
        for gy in range(n):
            hgt = 1 + (rnd.random() < 0.35)
            items.append((gx + gy, gx, gy, hgt, rnd.choice(CPAL)))
    items.sort()
    for k, (_, gx, gy, hgt, col) in enumerate(items):
        fall = clamp((lt - k * 0.03) / 0.35)
        if fall <= 0:
            continue
        for hh in range(hgt):
            x = cx + (gx - gy) * w * 0.5
            y = cy + (gx + gy) * w * 0.25 - hh * w * 0.5 - (1 - ease_out(fall)) * H * 0.6
            _cube_iso(d, x, y, w, col)


def el_cube3d(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.17 * float(e.get("size", 1.0))) * _pop(lt)
    ay, ax = t * 1.1, 0.55 + 0.25 * math.sin(t * 0.8)
    vs = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]

    def rot(v):
        x, y, z = v
        x, z = x * math.cos(ay) + z * math.sin(ay), -x * math.sin(ay) + z * math.cos(ay)
        y, z = y * math.cos(ax) - z * math.sin(ax), y * math.sin(ax) + z * math.cos(ax)
        return x, y, z
    rv = [rot(v) for v in vs]
    faces = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    fcol = [CPAL[0], CPAL[1], CPAL[2], CPAL[3], CPAL[4], CPAL[5]]
    order = sorted(range(6), key=lambda i: -sum(rv[j][2] for j in faces[i]) / 4.0)
    for i in order:
        pts = [(cx + rv[j][0] * s * (1 + 0.12 * rv[j][2] / 2), cy + rv[j][1] * s * (1 + 0.12 * rv[j][2] / 2)) for j in faces[i]]
        zc = sum(rv[j][2] for j in faces[i]) / 4.0
        d.polygon(pts, fill=shade(fcol[i], 0.7 + 0.22 * (1 - zc / 1.7)) + (255,), outline=(255, 255, 255, 200))
    if e.get("text"):
        d.text((cx, cy + s * 1.7), str(e["text"]), font=font(int(s * 0.3)), fill=WHITE, anchor="mm")


def el_thermo(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.28 * float(e.get("size", 1.0))) * _pop(lt)
    v = clamp(float(e.get("value", 0.7)) * ease_io(lt / 1.6))
    tw = s * 0.12
    d.rounded_rectangle((cx - tw, cy - s * 0.5, cx + tw, cy + s * 0.3), radius=tw, fill=(236, 236, 242, 255), outline=(90, 94, 120, 255), width=3)
    d.ellipse((cx - tw * 1.8, cy + s * 0.2, cx + tw * 1.8, cy + s * 0.2 + tw * 3.6), fill=(226, 52, 52, 255), outline=(90, 94, 120, 255), width=3)
    top = cy + s * 0.25 - s * 0.7 * v
    d.rounded_rectangle((cx - tw * 0.5, top, cx + tw * 0.5, cy + s * 0.3), radius=tw * 0.4, fill=(226, 52, 52, 255))
    if e.get("text"):
        d.text((cx + tw * 3, cy - s * 0.1), str(e["text"]), font=font(int(s * 0.2)), fill=WHITE, anchor="lm", stroke_width=2, stroke_fill=(10, 10, 30, 255))


def el_tree(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    levels = e.get("levels") or [1, 2, 4]
    try:
        levels = [int(clamp(float(x), 1, 8)) for x in levels][:4]
    except (TypeError, ValueError):
        levels = [1, 2, 4]
    gap = self.fs(0.17)
    wd = W * 0.7
    r = self.fs(0.022)
    pos = []
    for li, n in enumerate(levels):
        row = [(cx - wd / 2 + wd * (i + 0.5) / n, cy - gap * (len(levels) - 1) / 2 + li * gap) for i in range(n)]
        pos.append(row)
    for li in range(1, len(levels)):
        for i, (x, y) in enumerate(pos[li]):
            px_, py_ = pos[li - 1][int(i * len(pos[li - 1]) / len(pos[li]))]
            p = ease_out((lt - li * 0.4) / 0.4)
            if p > 0:
                d.line([(px_, py_), (px_ + (x - px_) * p, py_ + (y - py_) * p)], fill=(190, 200, 235, 255), width=max(2, int(r * 0.25)))
    for li, row in enumerate(pos):
        for i, (x, y) in enumerate(row):
            p = ease_back((lt - li * 0.4) / 0.35)
            if p <= 0:
                continue
            rr = r * clamp(p, 0.05, 1.2)
            hl = e.get("hl") is not None and int(e.get("hl")) == li * 10 + i
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(10, 10, 14, 255), outline=(255, 120, 120, 255) if hl else (245, 166, 35, 255), width=max(2, int(r * 0.25)))
            d.rounded_rectangle((x - rr * 0.9, y + rr * 1.1, x + rr * 0.9, y + rr * 2.6), radius=rr * 0.4, fill=(245, 166, 35, 255))


def el_phone(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.4 * float(e.get("size", 1.0))) * _pop(lt)
    cy += math.sin(t * 2) * s * 0.02
    w, h = s * 0.5, s * 0.95
    d.rounded_rectangle((cx - w / 2 + 6, cy - h / 2 + 8, cx + w / 2 + 6, cy + h / 2 + 8), radius=w * 0.14, fill=(0, 0, 0, 90))
    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=w * 0.14, fill=(12, 12, 16, 255), outline=(60, 62, 80, 255), width=3)
    d.rounded_rectangle((cx - w * 0.44, cy - h * 0.46, cx + w * 0.44, cy + h * 0.46), radius=w * 0.1, fill=(40, 50, 90, 255))
    d.text((cx, cy - h * 0.1), str(e.get("text", "7:00")), font=font(int(w * 0.3)), fill=WHITE, anchor="mm")
    if e.get("sub"):
        d.text((cx, cy + h * 0.06), str(e["sub"]), font=font(max(8, int(w * 0.09))), fill=(210, 218, 240, 255), anchor="mm")


def el_cards(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    items = [x for x in (e.get("items") or []) if isinstance(x, dict)][:4] or [{"label": "A"}, {"label": "B"}, {"label": "C"}]
    n = len(items)
    cw = min(W * 0.26, W * 0.9 / n)
    ch = H * (0.7 if H <= W else 0.4)
    cy = H * 0.5
    pastel = [(250, 214, 224), (210, 214, 224), (198, 214, 244), (214, 240, 214)]
    for i, it in enumerate(items):
        p = ease_back((lt - i * 0.25) / 0.4)
        if p <= 0:
            continue
        x = W * 0.5 + (i - (n - 1) / 2.0) * (cw * 1.1)
        y = cy + (1 - clamp(p, 0, 1)) * H * 0.3
        d.rounded_rectangle((x - cw / 2, y - ch / 2, x + cw / 2, y + ch / 2), radius=cw * 0.06, fill=pastel[i % 4] + (255,))
        col = hex2rgb(it["color"]) if it.get("color") else PALETTE_RGB[i % len(PALETTE_RGB)]
        hr = cw * 0.17
        d.rounded_rectangle((x - cw * 0.26, y - ch * 0.02, x + cw * 0.26, y + ch * 0.4), radius=cw * 0.1, fill=col + (255,))
        d.ellipse((x - hr, y - ch * 0.3, x + hr, y - ch * 0.3 + hr * 2), fill=(10, 10, 14, 255))
        for sg in (-1, 1):
            d.ellipse((x + sg * hr * 0.4 - hr * 0.13, y - ch * 0.3 + hr * 0.8, x + sg * hr * 0.4 + hr * 0.13, y - ch * 0.3 + hr * 1.2), fill=WHITE + (255,))
        d.rectangle((x - cw / 2, y + ch / 2 - ch * 0.1, x + cw / 2, y + ch / 2), fill=(30, 32, 50, 255))
        d.text((x, y + ch / 2 - ch * 0.05), str(it.get("label", "")).upper()[:12], font=font(max(8, int(cw * 0.09))), fill=WHITE, anchor="mm")


PALETTE_RGB = [hex2rgb(c) for c in PALETTE]


def el_stamp(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.5, 0.78]), W, H)
    txt = str(e.get("text", "CONFIRMED"))
    s = self.fs(0.06 * float(e.get("size", 1.0)))
    tw = text_w(txt, s)
    sc = 1.0 + 1.6 * (1 - ease_out(lt / 0.22)) if lt < 0.22 else 1.0
    layer = Image.new("RGBA", (int(tw + s * 2), int(s * 2.4)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    col = (214, 60, 56, int(255 * clamp(lt / 0.12)))
    ld.rounded_rectangle((3, 3, layer.width - 4, layer.height - 4), radius=s * 0.2, outline=col, width=max(3, int(s * 0.1)))
    ld.text((layer.width / 2, layer.height / 2), txt, font=font(s), fill=col, anchor="mm")
    layer = layer.rotate(float(e.get("angle", 8)), expand=True, resample=Image.BICUBIC)
    if sc != 1.0:
        layer = layer.resize((int(layer.width * sc), int(layer.height * sc)), Image.BILINEAR)
    ov.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def el_paper(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.5 * float(e.get("size", 1.0)))
    w, h = int(s * 0.7), int(s * 0.9)
    layer = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rectangle((14, 14, w + 6, h + 6), fill=(0, 0, 0, 70))
    ld.rectangle((6, 6, w, h), fill=(248, 246, 238, 255))
    ld.text((w * 0.1, h * 0.09), str(e.get("title", "TEST")), font=font(max(8, int(s * 0.055))), fill=(40, 40, 50, 255), anchor="lm")
    for i, ln in enumerate((e.get("lines") or ["1. 3x + 7 = 22", "2. -144 + 7 = ?", "3. 15% of 80"])[:6]):
        y = h * (0.22 + i * 0.1)
        ld.text((w * 0.1, y), str(ln), font=font(max(8, int(s * 0.04))), fill=(70, 70, 86, 255), anchor="lm")
        if e.get("marks", True):
            ld.text((w * 0.86, y), "X", font=font(max(8, int(s * 0.05))), fill=(214, 50, 50, 255), anchor="mm")
    if e.get("grade"):
        r = w * 0.14
        ld.ellipse((w * 0.74 - r, h * 0.1 - r, w * 0.74 + r, h * 0.1 + r), outline=(214, 50, 50, 255), width=max(3, int(r * 0.12)))
        ld.text((w * 0.74, h * 0.1), str(e["grade"]), font=font(int(r * 1.3)), fill=(214, 50, 50, 255), anchor="mm")
    p = _pop(lt)
    layer = layer.rotate(-6 + 2 * math.sin(t), expand=True, resample=Image.BICUBIC)
    layer = layer.resize((max(2, int(layer.width * p)), max(2, int(layer.height * p))), Image.BILINEAR)
    ov.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def el_eye(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", "center"), W, H)
    s = self.fs(0.12 * float(e.get("size", 1.0))) * _pop(lt)
    bl = 1.0 - 0.9 * max(0.0, 1 - abs((t % 3.4) - 3.2) / 0.08) if (t % 3.4) > 3.1 else 1.0
    col = hex2rgb(e.get("color", "#5ED0FF")) + (255,)
    top = [(cx - s * 1.2 + s * 2.4 * i / 24.0, cy - math.sin(math.pi * i / 24.0) * s * 0.55 * bl) for i in range(25)]
    bot = [(cx - s * 1.2 + s * 2.4 * i / 24.0, cy + math.sin(math.pi * i / 24.0) * s * 0.55 * bl) for i in range(25)]
    d.line(top + bot[::-1], fill=col, width=max(3, int(s * 0.07)))
    d.ellipse((cx - s * 0.36 + math.sin(t) * s * 0.1, cy - s * 0.36 * bl, cx + s * 0.36 + math.sin(t) * s * 0.1, cy + s * 0.36 * bl), outline=col, width=max(3, int(s * 0.07)))
    d.ellipse((cx - s * 0.14 + math.sin(t) * s * 0.1, cy - s * 0.14 * bl, cx + s * 0.14 + math.sin(t) * s * 0.1, cy + s * 0.14 * bl), fill=col)


for _n in ("battery", "calendar", "clock", "gauge", "stop", "heart", "dna", "wave", "agetag", "bubble", "burst", "bolt", "cubes", "cube3d",
           "thermo", "tree", "phone", "cards", "stamp", "paper", "eye"):
    setattr(Scene, "el_" + _n, globals()["el_" + _n])


# ---------------------------------------------------------------- эффекты на весь кадр
def draw_fx(self, base, t):
    fx = self.spec.get("fx") or []
    if not fx:
        return base
    W, H = self.W, self.H
    d = ImageDraw.Draw(base, "RGBA")
    rnd = random.Random(self.seed + 77)
    if "rain" in fx:
        for _ in range(90):
            x, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.9, 1.6)
            y = (y0 + t * H * 1.4 * sp) % H
            d.line([(x, y), (x - H * 0.012, y + H * 0.045)], fill=(200, 220, 255, 150), width=max(1, int(H * 0.002)))
    if "snow" in fx:
        for _ in range(70):
            x, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.05, 0.14)
            y, x2 = (y0 + t * H * sp) % H, x + math.sin(t + y0) * 20
            r = max(1, int(H * rnd.uniform(0.003, 0.007)))
            d.ellipse((x2 - r, y - r, x2 + r, y + r), fill=(250, 252, 255, 220))
    if "confetti" in fx:
        for i in range(60):
            x, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.12, 0.3)
            y, ph = (y0 + t * H * sp) % H, rnd.random() * 6.28
            w_ = H * 0.012 * (0.4 + abs(math.sin(t * 4 + ph)))
            d.rectangle((x + math.sin(t * 2 + ph) * 18, y, x + math.sin(t * 2 + ph) * 18 + w_, y + H * 0.02), fill=CPAL[i % 6] + (235,))
    if "sparks" in fx:
        for _ in range(40):
            x, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.1, 0.35)
            y = (y0 - t * H * sp) % H
            r = max(1, int(H * 0.004))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 220, 120, 230))
    if "dust" in fx:
        for _ in range(40):
            x, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.01, 0.04)
            y, x2 = (y0 - t * H * sp) % H, x + math.sin(t * 0.5 + y0) * 14
            r = max(1, int(H * 0.0025))
            d.ellipse((x2 - r, y - r, x2 + r, y + r), fill=(255, 250, 235, 120))
    return base


Scene.draw_fx = draw_fx
_frame_v1 = Scene.frame


def _frame_v2(self, t):
    sh = self.spec.get("shake")
    base = _frame_v1(self, t)
    if self.spec.get("fx"):
        base = self.draw_fx(base, t)
    tilt = self.spec.get("tilt")
    if tilt:
        a = tilt[0] + (tilt[1] - tilt[0]) * ease_io(t / max(0.5, self.dur))
        if abs(a) > 0.05:
            W, H = base.size
            base = base.rotate(a, resample=Image.BILINEAR, center=(W / 2, H / 2)).resize((W, H))
            z = 1 + abs(math.radians(a)) * 1.4
            cw, ch = W / z, H / z
            base = base.resize((W, H), Image.BILINEAR, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
    if isinstance(sh, dict):
        lt = t - float(sh.get("at", 0))
        if 0 <= lt < float(sh.get("dur", 0.5)):
            amp = H_AMP = self.H * 0.012 * (1 - lt / float(sh.get("dur", 0.5)))
            dx, dy = int(math.sin(lt * 53) * amp), int(math.cos(lt * 41) * amp)
            base = ImageChops.offset(base, dx, dy)
    return base


Scene.frame = _frame_v2


# ---------------------------------------------------------------- нарезка кадров: несколько планов в одной сцене
class _OffEnv(object):
    def __init__(self, env, off):
        self.env, self.off = env, off

    def level(self, t):
        return self.env.level(t + self.off) if self.env else 1 + int(abs(math.sin((t + self.off) * 9.0)) * 2)


class CutScene(object):
    """Сцена из нескольких планов (как в роликах: смена кадра каждые 3-5 секунд)."""

    def __init__(self, spec, W, H, dur, env=None, seed=1):
        cuts = spec["cuts"]
        self.W, self.H, self.dur = W, H, dur
        starts = [clamp(float(c.get("t", i / float(len(cuts)))), 0, 0.92) for i, c in enumerate(cuts)]
        starts[0] = 0.0
        for i in range(1, len(starts)):
            starts[i] = max(starts[i], starts[i - 1] + 0.12)
        self.t0 = [s * dur for s in starts]
        self.t1 = self.t0[1:] + [dur]
        self.trans = [c.get("trans", "cut") for c in cuts]
        self.sc = []
        for i, c in enumerate(cuts):
            seg = max(0.6, self.t1[i] - self.t0[i])
            if spec.get("talkwin") is not None:
                c["talkwin"] = spec["talkwin"]
            sc_ = Scene(c, W, H, seg + 0.05, _OffEnv(env, self.t0[i]) if (env is not None or any(ch.get("talk") for ch in c.get("chars", []))) else None, seed + i * 13)
            sc_.toff = self.t0[i]
            sc_.prev_names = set(str(ch.get("who", "")).lower() for cc in cuts[:i] for ch in cc.get("chars", []))
            self.sc.append(sc_)

    def frame(self, t):
        i = 0
        for k in range(len(self.t0)):
            if t >= self.t0[k] - 1e-6:
                i = k
        lt = t - self.t0[i]
        im = self.sc[i].frame(lt)
        tr = self.trans[i]
        TD = 0.22
        if i > 0 and tr != "cut" and lt < TD:
            k = lt / TD
            W, H = self.W, self.H
            if tr == "flash":
                fl = Image.new("RGB", (W, H), (255, 255, 255))
                im = Image.blend(fl, im, ease_out(k)) if k > 0 else fl
            elif tr == "fade":
                pv = self.sc[i - 1].frame(self.t1[i - 1] - self.t0[i - 1] + lt)
                im = Image.blend(pv, im, ease_io(k))
            elif tr == "whip":
                pv = self.sc[i - 1].frame(self.t1[i - 1] - self.t0[i - 1] + lt)
                off = int(W * ease_io(k))
                out = Image.new("RGB", (W, H))
                out.paste(pv, (-off, 0))
                out.paste(im, (W - off, 0))
                im = out.filter(ImageFilter.GaussianBlur(W * 0.004 * math.sin(math.pi * k) * 3))
        return im


def build_scene(spec, W, H, dur, env=None, seed=1):
    if spec.get("cuts") and len(spec["cuts"]) > 1:
        return CutScene(spec, W, H, dur, env, seed)
    return Scene(spec, W, H, dur, env, seed)


def _any_talk(spec):
    if spec.get("talkwin"):
        return True
    if any(c.get("talk") for c in spec.get("chars", [])):
        return True
    return any(any(c.get("talk") for c in cut.get("chars", [])) for cut in (spec.get("cuts") or []))


# ---------------------------------------------------------------- нормализация v2
_norm_spec_v1 = norm_spec


def _norm_one(spec, heroes, text, idx, vertical):
    spec = dict(spec or {})
    raw_chars = [c for c in (spec.get("chars") or []) if isinstance(c, dict)]
    bg = spec.get("bg")
    big = [c for c in raw_chars if c.get("shot") != "tiny"][:3]
    tiny = [c for c in raw_chars if c.get("shot") == "tiny"][:6]
    spec["chars"] = big
    spec["bg"] = bg if bg in BGS else BGS[idx % len(BGS)]
    out = _norm_spec_v1(dict(spec, chars=big, bg=spec["bg"], elements=[]), heroes, text, idx, vertical)
    base_i = len(out["chars"])
    for j, c in enumerate(tiny):
        c = dict(c, shot="tiny")
        col = c.get("color") or PALETTE[(base_i + j + 2) % len(PALETTE)]
        try:
            x = clamp(float(c.get("x", 0.1 + 0.15 * j)), 0.05, 0.95)
        except (TypeError, ValueError):
            x = 0.5
        out["chars"].append({"who": str(c.get("who", "")), "rgb": hex2rgb(col), "x": x, "shot": "tiny", "flip": bool(c.get("flip")),
                             "exprs": [e for e in (c.get("expr") if isinstance(c.get("expr"), list) else [c.get("expr")]) if e in EXPRS] or ["neutral"],
                             "gest": [g for g in (c.get("gesture") if isinstance(c.get("gesture"), list) else [c.get("gesture")]) if g in GESTURES] or ["idle"],
                             "talk": False, "move": None, "enter": "pop", "at": 0.0, "look": None})
    # шапки, призрак, прозрачность: переносим из исходных данных (порядок big сохраняется)
    for oc, rc in zip(out["chars"][:len(big)], big):
        if rc.get("hat") in HATS:
            oc["hat"] = rc["hat"]
            try:
                oc["hatrgb"] = hex2rgb(rc.get("hatcolor") or "#F2C230")
            except Exception:
                oc["hatrgb"] = (242, 194, 48)
        if rc.get("ghost"):
            oc["ghost"] = True
        al = rc.get("alpha")
        if isinstance(al, list) and len(al) == 2:
            try:
                oc["alpha"] = [clamp(float(al[0])), clamp(float(al[1]))]
            except (TypeError, ValueError):
                pass
    els = []
    for e in (spec.get("elements") or [])[:6]:
        if isinstance(e, dict) and e.get("type") in ELEMENTS:
            e = dict(e)
            try:
                e["at"] = clamp(float(e.get("at", 0.2) or 0.2), 0, 30)
            except (TypeError, ValueError):
                e["at"] = 0.2
            els.append(e)
    out["elements"] = els
    try:
        out["zoom"] = clamp(float(spec.get("zoom", 0.045)), 0, 0.3)
    except (TypeError, ValueError):
        out["zoom"] = 0.045
    fx = spec.get("fx")
    fx = [fx] if isinstance(fx, str) else fx
    out["fx"] = [x for x in (fx or []) if x in FXS][:2]
    tl = spec.get("tilt")
    if isinstance(tl, list) and len(tl) == 2:
        try:
            out["tilt"] = [clamp(float(tl[0]), -12, 12), clamp(float(tl[1]), -12, 12)]
        except (TypeError, ValueError):
            pass
    if isinstance(spec.get("shake"), dict):
        out["shake"] = spec["shake"]
    return out


def norm_spec(spec, heroes, text="", idx=0, vertical=False):
    spec = dict(spec or {})
    cuts = [c for c in (spec.get("cuts") or []) if isinstance(c, dict)][:4]
    out = _norm_one(spec, heroes, text, idx, vertical)
    if len(cuts) >= 2:
        cc = []
        for j, c in enumerate(cuts):
            n = _norm_one(c, heroes, text, idx + j, vertical)
            try:
                n["t"] = clamp(float(c.get("t", j / float(len(cuts)))), 0, 0.92)
            except (TypeError, ValueError):
                n["t"] = j / float(len(cuts))
            n["trans"] = c.get("trans") if c.get("trans") in TRANS else "cut"
            cc.append(n)
        out["cuts"] = cc
        if not out["chars"]:
            out["chars"], out["elements"] = cc[0]["chars"], cc[0]["elements"]
    return out


def _words(text):
    return len(re.findall(r"\w+", text or ""))


_auto_spec_v1 = auto_spec


def auto_spec(text, heroes, idx=0):
    """Без ИИ: несколько планов с разным фоном, крупностью и эмоциями + счётчик года."""
    base = _auto_spec_v1(text, heroes, idx)
    n = _words(text)
    if n < 14:
        return base
    hero = heroes[idx % len(heroes)]["name"] if heroes else "Hero"
    bgs = ["street", "kitchen", "night", "gym", "classroom", "citynight", "lilac", "bedroom"]
    cuts = []
    shots = ["medium", "close", "full", "medium"]
    ex = [["neutral", "thinking"], ["shocked", "worried"], ["happy", "smirk"], ["sad", "neutral"]]
    ng = [["idle", "think"], ["idle", "shrug"], ["wave", "point"], ["idle", "raise"]]
    k = 2 if n < 26 else (3 if n < 44 else 4)
    for j in range(k):
        c = {"bg": bgs[(idx * 2 + j * 3) % len(bgs)], "t": j / float(k), "trans": ["cut", "flash", "whip", "fade"][(idx + j) % 4],
             "chars": [{"who": hero, "x": 0.5 if shots[j % 4] != "full" else [0.3, 0.5, 0.7][j % 3], "shot": shots[(idx + j) % 4], "expr": ex[(idx + j) % 4], "gesture": ng[(idx + j) % 4]}],
             "elements": [e for e in base.get("elements", [])] if j == 0 else []}
        cuts.append(c)
    base["cuts"] = cuts
    return base


# ---------------------------------------------------------------- промпт планировщика v2
SPEC_HELP = """Return ONLY valid JSON: {"scenes": [ <spec>, ... ]} with exactly one spec per numbered narration, same order.
Make a dynamic 2D explainer video in the style of popular "What if..." channels: flat vector world, black round-head characters with colored hoodies,
big expressive faces, blurred shop-street and room backgrounds, dark navy infographic cards, quick cuts every 3-4 seconds.
A <spec> is: {"bg":..., "chars":[...], "elements":[...], "fx":[...], "zoom":0.03-0.25, "tilt":[deg0,deg1], "cuts":[...]}
bg: one of %(bg)s
  street/cafe=blurred shops, kitchen, bedroom(night window), gym(crowd, hoop), party, citynight, lab(3D floor), classroom(board), skyline, wall,
  yellow/lilac/mint=flat colour, grid/night/space/dark=infographic or dramatic, room, paper, ocean, sunset, map, white.
chars (up to 3 big + up to 6 small crowd with shot "tiny"): {"who": hero name from list or any name, "x":0.15-0.85, "shot":"full"|"medium"|"close"|"tiny",
  "expr":[1-3 of %(expr)s changing along the line], "gesture":[1-2 of %(gest)s], "talk":true ONLY if the hero speaks a quoted line "Name: ...",
  "flip":true to face left, "move":[x_from,x_to] to walk, "enter":"pop"|"slide", "color":"#hex" for non-heroes,
  "hat":"cap|beanie|bucket|hair" with "hatcolor":"#hex", "ghost":true (invisible person: only eyes), "alpha":[1,0] fade out/in}
elements (up to 4 per cut; "at" = seconds from the start of the cut, "pos" = name or [x,y] 0-1):
  title{text,hl} tag{text,pos} counter{label,from,to,pos} chart{title,xlabel,lines[{label,color,kind,dashed}]} icon{kind in %(icon)s,label,pos,size}
  ring{value,label} comment{text,button} map{places[]} chalk{title,lines[]} bars{items[{label,value}]} arrow{pos}
  battery{from,to,label} calendar{weekday,day,month} clock{from:"11:59:50"|text,red} gauge{from,to,label} stop{text} heart{kind:"neon"|"solid",text,sub}
  dna{text} wave{kind:"ecg"|"sine",flat,color} agetag{text:"54 YEARS",pos:[x,y]} bubble{kind|text,pos,tail} burst{text,pos} bolt{text} cubes{n,pos}
  cube3d{text} thermo{value 0-1,text} tree{levels:[1,2,4]} phone{text,sub} cards{items[{label,color}]} stamp{text,angle} paper{title,lines[],grade} eye{}
fx: up to 2 of %(fx)s.
cuts: for narrations longer than ~14 words give 2-4 "cuts": [{"t":0,"bg":..,"chars":[..],"elements":[..],"trans":"cut"|"flash"|"whip"|"fade"}, {"t":0.35,...}, ...]
  (t = fraction of the narration where this shot starts; each cut is a complete spec; change bg, shot size, pose or infographic between cuts;
  alternate between a character shot, a close-up face reaction, and a dark infographic card).
Rules: all visible text in %(lang)s and SHORT (max 5 words). Match emotion to the narration. Use infographics for numbers, time, places, definitions.
Never combine a full-screen element (chart, map, chalk, bars, cards, paper, tree, comment, dna) with characters in the same cut. Max 2 big characters in a vertical video. Keep the middle of the frame free for faces: put text cards, tags and panels away from the characters.
Use hats/colors to tell side characters apart. Dialogue lines "Name: words" mean that character is on screen with talk:true.
Hooks and key statements: a title card (no chars) on grid/night bg. Never repeat the same look twice in a row. Keep every text field plain, no emojis."""


def plan_prompt(lang_name):
    return SPEC_HELP % {"bg": "|".join(BGS), "expr": "|".join(EXPRS), "gest": "|".join(GESTURES), "icon": "|".join(ICONS), "fx": "|".join(FXS), "lang": lang_name}


_plan_specs_v1 = plan_specs


def plan_specs(call, scenes, heroes, lang_name="English", style="", batch=5, log=None):
    return _plan_specs_v1(call, scenes, heroes, lang_name, style, batch, log)


# ---------------------------------------------------------------- вывод: сцены с нарезкой
def render_scene(spec, out_path, dur, audio=None, vertical=False, seed=1, ffmpeg="ffmpeg", fps=FPS, progress=None, cancel=None, scale=1.0):
    W, H = frame_size(vertical, scale)
    env = Envelope(audio, ffmpeg) if (audio and _any_talk(spec)) else None
    sc = build_scene(spec, W, H, dur, env, seed)
    n = int(round(dur * fps))
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", str(out_path)]
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = 0x08000000
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    try:
        for i in range(n):
            if cancel is not None and cancel():
                raise RuntimeError("остановлено")
            try:
                p.stdin.write(sc.frame(i / float(fps)).tobytes())
            except (BrokenPipeError, OSError):
                raise RuntimeError("FFmpeg остановился: " + p.stderr.read().decode("utf-8", "ignore")[-300:])
            if progress and i % 20 == 0:
                progress(i / float(n))
        p.stdin.close()
        err = p.stderr.read().decode("utf-8", "ignore")
        if p.wait() != 0:
            raise RuntimeError(err[-400:] or "ffmpeg завершился с ошибкой")
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
        raise
    return out_path


def render_still(spec, path, t=1.2, dur=4.0, vertical=False, seed=1, scale=1.0):
    W, H = frame_size(vertical, scale)
    build_scene(spec, W, H, dur, None, seed).frame(t).save(str(path))
    return path


def line_windows(lines, total):
    """lines: [(имя_героя_или_"", текст)] -> {имя: [[с, по], ...]} пропорционально длине реплик."""
    tot = sum(max(1, len(t)) for _, t in lines) or 1
    pos, out = 0.0, {}
    for who, txt in lines:
        w = total * max(1, len(txt)) / float(tot)
        if who:
            out.setdefault(str(who).strip().lower(), []).append([pos, pos + w])
        pos += w
    return out


# =====================================================================================================
# ВЁРСТКА: текст не вылезает, элементы не закрывают лица, герои не слипаются
# =====================================================================================================
class _FitDraw(object):
    """Рисует как ImageDraw, но сжимает и сдвигает текст, если он не влезает в кадр."""

    def __init__(self, d, W, H):
        self.d, self.W, self.H = d, W, H

    def __getattr__(self, name):
        return getattr(self.d, name)

    def text(self, xy, text, fill=None, font=None, anchor=None, **kw):
        text = str(text)
        f = font
        try:
            size = f.size
        except Exception:
            size = None
        if f is not None and size and text:
            x = xy[0]
            a = (anchor or "la")[0]
            tw = f.getlength(text)
            lo_, hi_ = self.W * 0.03, self.W * 0.97
            lo, hi = (x - tw / 2, x + tw / 2) if a == "m" else ((x, x + tw) if a == "l" else (x - tw, x))
            if lo < lo_ or hi > hi_:
                avail = 2 * min(x - lo_, hi_ - x) if a == "m" else ((hi_ - x) if a == "l" else (x - lo_))
                if tw > hi_ - lo_ or avail < tw * 0.6:
                    k = min(1.0, (hi_ - lo_) / tw)
                    size2 = max(8, int(size * max(k, 0.5)))
                    f = globals()["font"](size2)
                    tw = f.getlength(text)
                    lo, hi = (x - tw / 2, x + tw / 2) if a == "m" else ((x, x + tw) if a == "l" else (x - tw, x))
                if lo < lo_:
                    x += lo_ - lo
                elif hi > hi_:
                    x -= hi - hi_
                xy = (x, xy[1])
        return self.d.text(xy, text, fill=fill, font=f, anchor=anchor, **kw)


AVOID = {"burst": (0.75, 0.3, 0.13), "bubble": (0.7, 0.28, 0.16), "agetag": (0.5, 0.2, 0.05), "bolt": (0.5, 0.5, 0.15),
         "thermo": (0.5, 0.5, 0.16), "stop": (0.5, 0.5, 0.2), "heart": (0.5, 0.5, 0.16), "phone": (0.5, 0.5, 0.2),
         "calendar": (0.5, 0.5, 0.17), "paper": (0.5, 0.5, 0.28), "cubes": (0.68, 0.74, 0.18), "cube3d": (0.5, 0.5, 0.17),
         "gauge": (0.5, 0.5, 0.13), "eye": (0.5, 0.5, 0.12), "ring": (0.5, 0.5, 0.17), "icon": (0.5, 0.5, 0.15), "clock": (0.5, 0.5, 0.12)}


def _faces(self, t):
    W, H = self.W, self.H
    out = []
    for ch in self.spec.get("chars", []):
        if ch.get("ghost"):
            continue
        cfg = SHOT_CFG.get(ch.get("shot", "full"), SHOT_CFG["full"])
        u = cfg["u"] * H
        x_f = ch["x"]
        mv = ch.get("move")
        if mv:
            x_f = mv[0] + (mv[1] - mv[0]) * ease_io(t / max(0.5, self.dur - 0.3))
        cy = (cfg["yv"] * H - 9.9 * u) if cfg["ref"] == "feet" else cfg["yv"] * H
        out.append((x_f * W, cy, u * (1.45 if ch.get("hat") else 1.3)))
        out.append((x_f * W, cy + 2.7 * u, u * 1.25))        # грудь: панели не лежат на худи
    return out


def _place(self, e, faces):
    typ = e.get("type")
    if typ not in AVOID or not faces:
        return e
    W, H = self.W, self.H
    dx, dy, rf = AVOID[typ]
    if typ == "icon":
        rf = 0.5 * float(e.get("size", 0.28))
    if typ in ("heart", "stop", "phone", "calendar", "paper", "thermo", "cube3d", "gauge", "eye", "clock") and e.get("size"):
        try:
            rf *= float(e["size"])
        except (TypeError, ValueError):
            pass
    px_, py_ = pos_xy(e.get("pos"), W, H, (dx, dy))
    rad = rf * H
    if typ == "agetag":
        rad = max(rad, text_w(str(e.get("text", "")), self.fs(0.04 * float(e.get("size", 1.0)))) / 2.0 + self.fs(0.03))
    if typ == "heart" and e.get("text"):
        rad *= 1.7
    if typ == "thermo" and e.get("text"):
        rad *= 1.5

    def clear(x, y, r):
        if x - r < W * 0.02 or x + r > W * 0.98 or y - r < H * 0.02 or y + r > H * 0.98:
            return -1e9
        return min(math.hypot(x - fx, y - fy) - (r + fr * 0.85) for fx, fy, fr in faces)
    sz0 = float(e.get("size", 1.0) or 1.0) if typ not in ("burst", "bubble", "agetag", "bolt", "cubes") else float(e.get("size", 1.0) or 1.0)
    if clear(px_, py_, rad) > 0:
        return e
    best, bd, bscale, fb = None, 1e18, 1.0, (-1e18, None, 1.0)
    for scale in (1.0, 0.78, 0.6):
        r_ = rad * scale
        for gx in range(1, 25):
            for gy in range(1, 21):
                x, y = W * gx / 24.0, H * gy / 20.0
                c = clear(x, y, r_)
                if c > 0:
                    dd = math.hypot(x - px_, y - py_) + (1 - scale) * H * 0.4
                    if dd < bd:
                        best, bd, bscale = (x, y), dd, scale
                elif c > fb[0]:
                    fb = (c, (x, y), scale)
        if best is not None:
            break
    if best is None:
        if fb[1] is None:
            return e
        best, bscale = fb[1], fb[2]
    e2 = dict(e)
    e2["pos"] = [best[0] / float(W), best[1] / float(H)]
    if bscale < 1.0:
        e2["size"] = sz0 * bscale
    if typ == "bubble" and not e.get("tail"):
        fx, fy, _ = min(faces, key=lambda f: math.hypot(f[0] - best[0], f[1] - best[1]))
        e2["tail"] = [(best[0] + fx) / 2.0 / W, (best[1] + fy) / 2.0 / H]
    return e2


def _draw_elements_v2(self, t):
    W, H = self.W, self.H
    els = [e for e in self.spec.get("elements", []) if t >= e.get("at", 0.0)]
    if not els:
        return None
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = _FitDraw(ImageDraw.Draw(ov), W, H)
    faces = _faces(self, t)
    for e in els:
        try:
            e = _place(self, e, faces)
            getattr(self, "el_" + e["type"])(ov, d, e, t - e.get("at", 0.0), t)
        except Exception:
            pass
    return ov


Scene.draw_elements = _draw_elements_v2


def el_bubble2(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.7, 0.28]), W, H)
    s = self.fs(0.2 * float(e.get("size", 1.0)))
    p = _pop(lt)
    txt = str(e.get("text", "")) if e.get("kind") not in ICONS else ""
    lines = []
    fz = max(10, int(s * 0.24))
    if txt:
        maxw = min(W * 0.62, s * 1.9)
        while True:
            lines = [" ".join(l) for l in wrap_words(txt.split(), fz, maxw)]
            if len(lines) <= 3 or fz <= 10:
                break
            fz -= 2
        tw = max(text_w(l, fz) for l in lines)
        bw, bh = max(s * 0.9, tw * 1.22 + fz * 1.6), max(s * 0.6, len(lines) * fz * 1.3 * 1.25 + fz * 1.4)
    else:
        bw, bh = s * 1.1, s * 0.75
    bw, bh = bw * p, bh * p
    cx = clamp(cx, bw / 2 + W * 0.03, W - bw / 2 - W * 0.03)
    cy = clamp(cy, bh / 2 + H * 0.03, H - bh / 2 - H * 0.03)
    d.ellipse((cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2), fill=(248, 248, 253, 245), outline=(40, 44, 70, 255), width=max(2, int(s * 0.02)))
    tx, ty = pos_xy(e.get("tail", [0.58, 0.45]), W, H)
    for i, f in enumerate((0.3, 0.55, 0.78)):
        r = s * (0.07 - 0.02 * i) * p
        x, y = cx + (tx - cx) * f, cy + (ty - cy) * f
        if math.hypot(x - cx, y - cy) > max(bw, bh) * 0.5:
            d.ellipse((x - r, y - r, x + r, y + r), fill=(248, 248, 253, 245), outline=(40, 44, 70, 255), width=2)
    if p < 0.9:
        return
    if e.get("kind") in ICONS:
        key = ("icon", e["kind"], int(s * 0.5), 0.0)
        im = SPRITES.get(key)
        if im is None:
            im = icon_sprite(e["kind"], int(s * 0.5), 0.0)
            SPRITES.put(key, im)
        ov.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))
    else:
        y0 = cy - (len(lines) - 1) * fz * 0.62
        for i, l in enumerate(lines):
            d.text((cx, y0 + i * fz * 1.25), l, font=font(fz), fill=(30, 32, 50, 255), anchor="mm")


Scene.el_bubble = el_bubble2


def el_burst2(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    cx, cy = pos_xy(e.get("pos", [0.75, 0.3]), W, H)
    r = self.fs(0.13 * float(e.get("size", 1.0))) * _pop(lt, 0.3)
    pts = []
    for i in range(24):
        a = i / 24.0 * 2 * math.pi + 0.15 * math.sin(t * 3)
        rr = r if i % 2 == 0 else r * 0.68
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    d.polygon(pts, fill=hex2rgb(e.get("color", "#E0463C")) + (255,), outline=(255, 235, 200, 255))
    txt = str(e.get("text", "POP!"))
    fz = max(8, int(r * 0.4))
    while fz > 8 and text_w(txt, fz) > r * 1.25:
        fz -= 1
    d.text((cx, cy), txt, font=font(fz), fill=WHITE, anchor="mm", stroke_width=2, stroke_fill=(70, 20, 20, 255))


Scene.el_burst = el_burst2


# ---------------------------------------------------------------- герои не слипаются, цвета и шапки из списка персонажей
_norm_one_v2 = _norm_one


def _spread(chars, vertical):
    big = [c for c in chars if c["shot"] != "tiny"]
    n = len(big)
    if n < 2:
        return
    if vertical and n >= 3 or (vertical and any(c["shot"] != "full" for c in big) and n >= 2 and False):
        for c in big:
            c["shot"] = "full"
    if vertical and n == 2 and any(c["shot"] == "medium" for c in big):
        for c in big:
            c["shot"] = "full"
    if any(c["shot"] == "close" for c in big) and n >= 2:
        for c in big:
            if c["shot"] == "close":
                c["shot"] = "medium"
    if not any(c.get("move") for c in big):
        lo, hi = (0.27, 0.73) if n == 2 else (0.2, 0.8)
        big.sort(key=lambda c: c["x"])
        for i, c in enumerate(big):
            c["x"] = lo + (hi - lo) * (i / float(n - 1))
    if not vertical and n == 3 and any(c["shot"] == "medium" for c in big):
        for c in big:
            c["shot"] = "full"


def _norm_one(spec, heroes, text, idx, vertical):
    out = _norm_one_v2(spec, heroes, text, idx, vertical)
    by = {str(h.get("name", "")).strip().lower(): h for h in heroes or []}
    for c in out["chars"]:
        h = by.get(str(c.get("who", "")).strip().lower())
        if h:
            if h.get("color2d"):
                try:
                    c["rgb"] = hex2rgb(h["color2d"])
                except Exception:
                    pass
            if h.get("skin2d"):
                try:
                    c["skin"] = hex2rgb(h["skin2d"])
                except Exception:
                    pass
            if h.get("acc2d") in ("glasses", "scarf"):
                c["acc"] = h["acc2d"]
            if h.get("hat2d") in HATS and not c.get("hat"):
                c["hat"] = h["hat2d"]
                try:
                    c["hatrgb"] = hex2rgb(h.get("hatcolor2d") or "#F2C230")
                except Exception:
                    c["hatrgb"] = (242, 194, 48)
    for c in out["chars"]:
        h = by.get(str(c.get("who", "")).strip().lower()) or {}
        st = h.get("style2d") or _CHARSTYLE["default"]
        if st in STYLE_FUNCS:
            c["style"] = st
    _spread(out["chars"], vertical)
    return out


# =====================================================================================================
# ИИ-фоны: картинка места под действие (рисуется отдельно), под героями и панелями
# =====================================================================================================
_AIBG = {"on": False}
_scene_init_v1 = Scene.__init__


def _scene_init_v2(self, spec, W, H, dur, env=None, seed=1):
    _scene_init_v1(self, spec, W, H, dur, env, seed)
    bf = spec.get("bgfile")
    if bf and os.path.exists(str(bf)):
        try:
            im = Image.open(str(bf)).convert("RGB")
            BW, BH = self.bg.size
            k = max(BW / float(im.width), BH / float(im.height))
            im = im.resize((int(im.width * k) + 1, int(im.height * k) + 1), Image.LANCZOS)
            l, t = (im.width - BW) // 2, (im.height - BH) // 2
            self.bg = im.crop((l, t, l + BW, t + BH)).filter(ImageFilter.GaussianBlur(BH * 0.003))
            self.stars = []
        except Exception:
            pass


Scene.__init__ = _scene_init_v2

_norm_one_v3 = _norm_one


def _norm_one(spec, heroes, text, idx, vertical):
    out = _norm_one_v3(spec, heroes, text, idx, vertical)
    bp = str((spec or {}).get("bgprompt") or "").strip()
    if bp:
        out["bgprompt"] = bp[:300]
    if (spec or {}).get("bgfile"):
        out["bgfile"] = spec["bgfile"]
    return out


_plan_prompt_v2 = plan_prompt


def plan_prompt(lang_name, aibg=None):
    p = _plan_prompt_v2(lang_name)
    if aibg is None:
        aibg = _AIBG["on"]
    if aibg:
        p += ("\nAI BACKGROUNDS ARE ON: every cut that shows characters or a real place MUST also have \"bgprompt\": an English description (8-20 words) of the "
              "empty location and mood that matches the story and the action right now (e.g. \"dark apartment stairwell at night, emergency lights, "
              "dusty concrete steps\"). No people, no text. Pure infographic cards (no characters) need no bgprompt and keep a dark bg.")
    return p


def has_bgprompt(raw):
    if not isinstance(raw, dict):
        return False
    return bool(raw.get("bgprompt")) or any(isinstance(c, dict) and c.get("bgprompt") for c in (raw.get("cuts") or []))


def bg_prompts(spec):
    """Все описания фонов в сцене (основной кадр и нарезка)."""
    out = []
    for c in [spec] + list(spec.get("cuts") or []):
        if c.get("bgprompt"):
            out.append(c)
    return out


# =====================================================================================================
# Референс-ролик: Claude смотрит чужое видео и описывает монтаж/анимации нашим словарём, планировщик повторяет приём
# =====================================================================================================
_REF = {"text": ""}
_plan_prompt_v3 = plan_prompt


def plan_prompt(lang_name, aibg=None):
    p = _plan_prompt_v3(lang_name, aibg)
    t = (_REF.get("text") or "").strip()
    if t:
        p += ("\nREFERENCE VIDEO DIRECTION: the author wants animation like a specific reference video. Imitate its editing rhythm, how it stages heroes, "
              "which gestures/emotions/elements/fx/camera tricks it uses and when, but ONLY with the vocabulary above. Follow these notes on every scene "
              "(not just some) and vary cuts like the reference:\n" + t[:2500] + "\n")
    return p


# =====================================================================================================
# V3 (по новым роликам): имена над героями, выбор А/Б, панель показателей, сравнение с ценниками, доска улик, весы,
# отсчёт, песочные часы, выноски, шкала, газета, финальный экран, прожекторы, виньетка, глитч, метель, туман
# =====================================================================================================
_NAMES = {"on": True, "seen": set()}


def reset_names():
    _NAMES["seen"] = set()


def _S(self):
    return float(min(self.W, self.H))


def _lines(text, size, maxw):
    ws = str(text).split()
    if not ws:
        return []
    return [" ".join(l) for l in wrap_words(ws, size, maxw)]


def _fit_size(text, size, maxw, lo=9):
    size = int(size)
    while size > lo and text_w(text, size) > maxw:
        size -= 1
    return size


def _shadow(d, xy, text, f, fill, anchor="mm", off=2, sa=110):
    d.text((xy[0] + off, xy[1] + off), text, font=f, fill=(0, 0, 0, sa), anchor=anchor)
    d.text(xy, text, font=f, fill=fill, anchor=anchor)


def _fmt_num(v, unit="", post=False):
    s = "{:,}".format(int(round(v))).replace(",", " ")
    return (s + unit) if post else (unit + s)


def _sprite_paste(ov, sp, cx, cy, ang=0.0, alpha=1.0):
    if ang:
        sp = sp.rotate(ang, resample=Image.BICUBIC, expand=True)
    if alpha < 1.0:
        al = sp.getchannel("A").point(lambda v: int(v * alpha))
        sp = sp.copy()
        sp.putalpha(al)
    ov.paste(sp, (int(cx - sp.width / 2), int(cy - sp.height / 2)), sp)


# ------------------------------------------------------------------ имена над героями
def _heads(self, t):
    W, H = self.W, self.H
    out = []
    for ch in self.spec.get("chars", []):
        if ch.get("ghost") or ch.get("shot") == "tiny":
            continue
        who = str(ch.get("who") or "").strip()
        if not who:
            continue
        cfg = SHOT_CFG.get(ch.get("shot", "full"), SHOT_CFG["full"])
        u = cfg["u"] * H
        x_f = ch["x"]
        mv = ch.get("move")
        if mv:
            x_f = mv[0] + (mv[1] - mv[0]) * ease_io(t / max(0.5, self.dur - 0.3))
        cy = (cfg["yv"] * H - 9.9 * u) if cfg["ref"] == "feet" else cfg["yv"] * H
        out.append((ch, who, x_f * W, cy, u * (1.45 if ch.get("hat") else 1.3), u))
    return out


def _draw_names(self, ov, t):
    nm = self.spec.get("names", None)
    if nm is False or (nm is None and not _NAMES["on"]):
        return
    W, H = self.W, self.H
    S = _S(self)
    always = (nm == "always")
    life = 2.0
    for ch, who, hx, hy, hr, u in _heads(self, t):
        if not always and who.lower() in _NAMES["seen"] and nm is not True:
            continue
        if who.lower() in (set(getattr(self, "prev_names", ())) | set(self.spec.get("_hide_names") or [])) and nm is not True and not always:
            continue
        lt = t - float(ch.get("at", 0.0)) - 0.12
        if lt < 0 or (not always and lt > life):
            continue
        p = ease_back(lt / 0.32)
        a = 1.0 if always else clamp((life - lt) / 0.35)
        label = who.upper()
        size = int(S * 0.052)
        size = _fit_size(label, size, W * 0.6)
        f = font(max(8, int(size * clamp(p, 0.1, 1.1))))
        tw = text_w(label, size)
        ph = size * 1.55
        pw = tw + size * 1.5
        col = tuple(ch.get("rgb") or GOLD)
        x = clamp(hx, pw / 2 + W * 0.03, W - pw / 2 - W * 0.03)
        y = hy - hr * 0.88 - ph * 0.55
        if y - ph / 2 < H * 0.03:
            y = min(H * 0.9, hy + hr * 2.0 + ph)
        y += (1 - clamp(p, 0, 1)) * -size
        sh = Image.new("RGBA", (int(pw + size * 0.8), int(ph + size * 0.8)), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        bx = (size * 0.4, size * 0.4, size * 0.4 + pw, size * 0.4 + ph)
        sd.rounded_rectangle((bx[0] + 2, bx[1] + 4, bx[2] + 2, bx[3] + 4), radius=ph / 2, fill=(0, 0, 0, 110))
        sd.rounded_rectangle(bx, radius=ph / 2, fill=shade(col, 0.55) + (235,), outline=mix(col, (255, 255, 255), 0.35) + (255,), width=max(2, int(size * 0.09)))
        sd.text(((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2), label, font=font(size), fill=(255, 255, 255, 255), anchor="mm")
        sc = clamp(p, 0.1, 1.08)
        if abs(sc - 1.0) > 0.01:
            sh = sh.resize((max(2, int(sh.width * sc)), max(2, int(sh.height * sc))), Image.BILINEAR)
        _sprite_paste(ov, sh, x, y, 0.0, a)


_draw_elements_v3_prev = Scene.draw_elements


def _draw_elements_v3(self, t):
    ov = _draw_elements_v3_prev(self, t)
    nm = self.spec.get("names", None)
    if nm is False or not self.spec.get("chars"):
        return ov
    if ov is None:
        ov = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
    try:
        _draw_names(self, ov, t)
    except Exception:
        pass
    return ov


Scene.draw_elements = _draw_elements_v3


# ------------------------------------------------------------------ выбор А / Б
def el_choice(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    p0 = ease_out(lt / 0.3)
    d.rectangle((0, 0, W, H), fill=(6, 8, 16, int(222 * p0)))
    title = str(e.get("title", ""))
    hl = set(re.sub(r"[^\w]", "", w).lower() for w in str(e.get("hl", "")).split())
    size = int(S * 0.075)
    lines = _lines(title, size, W * 0.86)
    while len(lines) > 3 and size > 18:
        size = int(size * 0.88)
        lines = _lines(title, size, W * 0.86)
    y = H * 0.12
    for li, ln in enumerate(lines):
        ws = ln.split()
        x = W / 2 - text_w(ln, size) / 2
        for w in ws:
            ww = text_w(w, size)
            col = (232, 52, 52) if re.sub(r"[^\w]", "", w).lower() in hl else WHITE
            d.text((x + ww / 2, y + li * size * 1.2), w, font=font(size), fill=col + (int(255 * p0),), anchor="mm")
            x += ww + text_w(" ", size)
    cards = [("A", e.get("a", ""), (214, 40, 40)), ("B", e.get("b", ""), (245, 196, 40))]
    cw, ch_ = W * 0.88, S * 0.34
    y0 = max(y + len(lines) * size * 1.2 + S * 0.05, H * 0.24)
    pick = str(e.get("pick") or "").upper()
    for i, (k, txt, col) in enumerate(cards):
        if not str(txt).strip():
            continue
        p = ease_back((lt - 0.35 - 0.35 * i) / 0.4)
        if p <= 0.02:
            continue
        sc = clamp(p, 0.05, 1.06)
        cx, cy = W / 2, y0 + ch_ / 2 + i * (ch_ + S * 0.05)
        w2, h2 = cw * sc, ch_ * sc
        chosen = pick == k
        dim = pick and not chosen
        al = 255 if not dim else 120
        if chosen:
            d.rounded_rectangle((cx - w2 / 2 - 8, cy - h2 / 2 - 8, cx + w2 / 2 + 8, cy + h2 / 2 + 8), radius=S * 0.05, fill=col + (70,))
        d.rounded_rectangle((cx - w2 / 2, cy - h2 / 2, cx + w2 / 2, cy + h2 / 2), radius=S * 0.04, fill=(22, 24, 34, 240 if not dim else 150),
                            outline=col + (al,), width=max(3, int(S * (0.012 if chosen else 0.007))))
        br = h2 * 0.2
        bx = cx - w2 / 2 + h2 * 0.32
        d.ellipse((bx - br, cy - br, bx + br, cy + br), fill=col + (al,))
        d.text((bx, cy), k, font=font(max(8, int(br * 1.25))), fill=(255, 255, 255, 255) if k == "A" else (30, 26, 10, 255), anchor="mm")
        tx0 = bx + br + h2 * 0.18
        tw_ = cx + w2 / 2 - h2 * 0.1 - tx0
        fs_ = int(S * 0.05)
        ls = _lines(txt, fs_, tw_)
        while len(ls) > 3 and fs_ > 12:
            fs_ = int(fs_ * 0.9)
            ls = _lines(txt, fs_, tw_)
        for j, ln in enumerate(ls):
            d.text((tx0, cy + (j - (len(ls) - 1) / 2.0) * fs_ * 1.22), ln, font=font(fs_), fill=(255, 255, 255, al), anchor="lm")
    hint = str(e.get("hint", ""))
    if hint:
        p = ease_out((lt - 1.1) / 0.4)
        if p > 0.02:
            fs_ = _fit_size(hint, S * 0.04, W * 0.82)
            tw_ = text_w(hint, fs_)
            by = H * 0.9
            d.rounded_rectangle((W / 2 - tw_ / 2 - fs_, by - fs_ * 1.0, W / 2 + tw_ / 2 + fs_, by + fs_ * 1.0), radius=fs_, fill=(245, 196, 40, int(240 * p)))
            d.text((W / 2, by), hint, font=font(fs_), fill=(26, 20, 6, int(255 * p)), anchor="mm")


# ------------------------------------------------------------------ панель показателей
def el_hud(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    items = [i for i in (e.get("items") or []) if isinstance(i, dict)][:4]
    if not items:
        return
    n = len(items)
    gap = S * 0.02
    cw = (W * 0.94 - gap * (n - 1)) / n
    chh = S * 0.115
    y0 = H * float(e.get("y", 0.045))
    for i, it in enumerate(items):
        p = _pop(lt - i * 0.08)
        x0 = W * 0.03 + i * (cw + gap)
        d.rounded_rectangle((x0, y0, x0 + cw, y0 + chh * p), radius=S * 0.02, fill=(14, 16, 24, 225), outline=(70, 76, 96, 200), width=2)
        if p < 0.9:
            continue
        try:
            a = float(it.get("from", it.get("value", 0)))
            b = float(it.get("to", it.get("value", a)))
        except (TypeError, ValueError):
            a = b = 0
        v = a + (b - a) * ease_io((lt - 0.4) / max(0.5, float(it.get("span", 1.4))))
        unit = str(it.get("unit", ""))
        post = bool(it.get("post")) or unit == "%"
        col = hex2rgb(it["color"]) if it.get("color") else ((232, 60, 90) if b > a and it.get("danger") else WHITE)
        lab = str(it.get("label", "")).upper()
        d.text((x0 + cw / 2, y0 + chh * 0.25), lab, font=font(_fit_size(lab, S * 0.026, cw * 0.88)), fill=(150, 158, 178, 255), anchor="mm")
        vs = _fmt_num(v, unit, post)
        d.text((x0 + cw / 2, y0 + chh * 0.66), vs, font=font(_fit_size(vs, S * 0.05, cw * 0.9)), fill=col + (255,), anchor="mm")


# ------------------------------------------------------------------ сравнение БЕДНЫЙ / БОГАТЫЙ
def el_vs(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    unit = str(e.get("unit", ""))
    for side in (0, 1):
        lab = str(e.get("left" if side == 0 else "right", "")).upper()
        raw = e.get("lval" if side == 0 else "rval")
        cx = W * (0.25 if side == 0 else 0.75)
        p = _pop(lt - 0.1 * side)
        y = H * 0.065 - (1 - clamp(p, 0, 1)) * S * 0.1
        a = int(255 * clamp(p))
        _shadow(d, (cx, y), lab, font(_fit_size(lab, S * 0.085, W * 0.44)), WHITE + (a,))
        if raw is not None:
            try:
                v = float(raw) * ease_io((lt - 0.2) / max(0.5, float(e.get("span", 1.6))))
            except (TypeError, ValueError):
                v = 0
            col = (226, 48, 60) if (side == 0 and e.get("red", True)) else WHITE
            vs = _fmt_num(v, unit, unit == "%")
            d.text((cx, y + S * 0.085), vs, font=font(_fit_size(vs, S * 0.06, W * 0.44)), fill=col + (a,), anchor="mm")
    d.line([(W / 2, 0), (W / 2, H)], fill=(255, 255, 255, int(70 * ease_out(lt / 0.4))), width=max(2, int(S * 0.004)))


# ------------------------------------------------------------------ ценники, которые налетают на героя
def el_pricetags(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    n = max(1, min(14, int(e.get("n", 8))))
    vals = e.get("values") or ["$250", "$900", "$1,100", "$280", "$450", "$2,200", "$60", "$350"]
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.66))
    rnd = random.Random(self.seed + 5)
    for i in range(n):
        dl = i * 0.11
        p = ease_out((lt - dl) / 0.35)
        if p <= 0:
            continue
        ang0 = rnd.uniform(0, 6.283)
        rr = rnd.uniform(0.1, 1.0)
        tx = cx + math.cos(ang0) * S * 0.28 * rr
        ty = cy + math.sin(ang0) * S * 0.36 * rr
        ox, oy = math.cos(ang0) * W * 0.6, math.sin(ang0) * H * 0.3
        x, y = tx + ox * (1 - p), ty + oy * (1 - p)
        txt = str(vals[i % len(vals)])
        fs_ = int(S * 0.034)
        w_, h_ = int(text_w(txt, fs_) + fs_ * 1.8), int(fs_ * 1.9)
        sp = Image.new("RGBA", (w_ + 6, h_ + 6), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sp)
        sd.polygon([(3 + fs_ * 0.9, 3), (3 + w_, 3), (3 + w_, 3 + h_), (3 + fs_ * 0.9, 3 + h_), (3, 3 + h_ / 2)], fill=(206, 30, 48, 255), outline=(255, 255, 255, 255))
        sd.ellipse((3 + fs_ * 0.55, 3 + h_ / 2 - 3, 3 + fs_ * 0.55 + 6, 3 + h_ / 2 + 3), fill=(255, 255, 255, 255))
        sd.text((3 + w_ * 0.58, 3 + h_ / 2), txt, font=font(fs_), fill=(255, 255, 255, 255), anchor="mm")
        _sprite_paste(ov, sp, x, y, rnd.uniform(-35, 35) + (1 - p) * 200)


# ------------------------------------------------------------------ доска улик
def el_board(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    p0 = ease_out(lt / 0.35)
    d.rectangle((0, 0, W, H), fill=(32, 24, 20, int(240 * p0)))
    for gx in range(0, W, max(20, int(S * 0.06))):
        d.line([(gx, 0), (gx, H)], fill=(255, 255, 255, int(10 * p0)), width=1)
    for gy in range(0, H, max(20, int(S * 0.06))):
        d.line([(0, gy), (W, gy)], fill=(255, 255, 255, int(10 * p0)), width=1)
    notes = [(n if isinstance(n, dict) else {"text": str(n)}) for n in (e.get("notes") or [])][:5]
    if not notes:
        return
    portrait = H > W
    slots = [(0.3, 0.13), (0.68, 0.3), (0.32, 0.5), (0.68, 0.7), (0.3, 0.86)] if portrait else [(0.2, 0.3), (0.5, 0.65), (0.78, 0.3), (0.2, 0.75), (0.8, 0.75)]
    nw, nh = (W * 0.5, S * 0.26) if portrait else (W * 0.26, H * 0.28)
    pins = []
    for i in range(len(notes)):
        sx, sy = slots[i]
        pins.append((W * sx, H * sy - nh * 0.46, 0.3 + i * 0.55 + 0.3))
    for i in range(len(pins) - 1):
        x0, y0, t0 = pins[i]
        x1, y1, t1 = pins[i + 1]
        q = ease_io((lt - t1 + 0.25) / 0.5)
        if q > 0:
            d.line([(x0, y0), (x0 + (x1 - x0) * q, y0 + (y1 - y0) * q)], fill=(214, 40, 48, 255), width=max(3, int(S * 0.006)))
    for i, nt in enumerate(notes):
        dl = 0.3 + i * 0.55
        p = ease_back((lt - dl) / 0.4)
        sx, sy = slots[i]
        cx, cy = W * sx, H * sy
        if p <= 0.02:
            continue
        sp = Image.new("RGBA", (int(nw) + 16, int(nh) + 16), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sp)
        sd.rectangle((12, 12, nw + 12, nh + 12), fill=(0, 0, 0, 90))
        sd.rectangle((6, 6, nw + 6, nh + 6), fill=(244, 236, 214, 255))
        fs_ = int(S * 0.042)
        txt = str(nt.get("text", ""))
        ls = _lines(txt, fs_, nw * 0.86)
        while len(ls) > 3 and fs_ > 10:
            fs_ = int(fs_ * 0.9)
            ls = _lines(txt, fs_, nw * 0.86)
        sub = str(nt.get("sub", ""))
        yy = 6 + nh * (0.34 if sub else 0.5)
        for j, ln in enumerate(ls):
            sd.text((6 + nw / 2, yy + (j - (len(ls) - 1) / 2.0) * fs_ * 1.2), ln, font=font(fs_), fill=(34, 28, 24, 255), anchor="mm")
        if sub:
            sd.text((6 + nw / 2, 6 + nh * 0.82), sub, font=font(_fit_size(sub, S * 0.03, nw * 0.86)), fill=(196, 40, 40, 255), anchor="mm")
        _sprite_paste(ov, sp, cx, cy, (-2.5 if i % 2 == 0 else 2.2) * (1 + (1 - clamp(p, 0, 1)) * 3), clamp(p))
    for x, y, t0 in pins:
        if lt > t0:
            r = S * 0.014
            d.ellipse((x - r, y - r, x + r, y + r), fill=(214, 40, 48, 255), outline=(255, 255, 255, 220), width=2)


# ------------------------------------------------------------------ весы
def el_scales(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.42))
    p = _pop(lt)
    try:
        lean = clamp(float(e.get("lean", 0.0)), -1, 1)
    except (TypeError, ValueError):
        lean = 0.0
    k = ease_back((lt - 0.5) / 0.9, 1.4)
    ang = math.radians(lean * 13 * k)
    L = S * 0.62 * p
    ex, ey = math.cos(ang) * L / 2, math.sin(ang) * L / 2
    col = (240, 230, 220, 255)
    d.line([(cx, 0), (cx, cy)], fill=col, width=max(2, int(S * 0.004)))
    d.line([(cx - ex, cy - ey), (cx + ex, cy + ey)], fill=col, width=max(4, int(S * 0.009)))
    d.ellipse((cx - S * 0.016, cy - S * 0.016, cx + S * 0.016, cy + S * 0.016), fill=(236, 96, 150, 255))
    for side, key, cnt in ((-1, "left", e.get("lw", 1)), (1, "right", e.get("rw", 1))):
        px_, py_ = cx + side * ex, cy + side * ey
        drop = S * 0.16
        d.line([(px_, py_), (px_ - S * 0.1, py_ + drop)], fill=col, width=2)
        d.line([(px_, py_), (px_ + S * 0.1, py_ + drop)], fill=col, width=2)
        d.pieslice((px_ - S * 0.11, py_ + drop - S * 0.05, px_ + S * 0.11, py_ + drop + S * 0.05), 0, 180, fill=(120, 40, 120, 255), outline=col, width=2)
        try:
            cn = max(0, min(6, int(cnt)))
        except (TypeError, ValueError):
            cn = 1
        for j in range(cn):
            bw_ = S * 0.05
            d.rounded_rectangle((px_ - bw_ * 1.1 + (j % 3) * bw_ * 0.75, py_ + drop - S * 0.04 - (j // 3 + 1) * S * 0.035,
                                 px_ - bw_ * 1.1 + (j % 3) * bw_ * 0.75 + bw_, py_ + drop - S * 0.04 - (j // 3) * S * 0.035),
                                radius=3, fill=(250, 214, 150, 255), outline=(120, 80, 40, 255))
        lab = str(e.get(key, ""))
        if lab:
            d.text((px_, py_ + drop + S * 0.085), lab, font=font(_fit_size(lab, S * 0.04, S * 0.3)), fill=WHITE + (255,), anchor="mm")


# ------------------------------------------------------------------ отсчёт 1-2-3
def el_countdown(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.2))
    n = max(1, min(9, int(e.get("n", 3))))
    step = float(e.get("step", 1.0))
    k = min(n - 1, int(lt / step))
    num = (k + 1) if e.get("up", True) else (n - k)
    fr = (lt - k * step) / step
    col = hex2rgb(e.get("color", "#E8503A")) + (255,)
    s = S * 0.2 * float(e.get("size", 1.0)) * (0.9 + 0.2 * ease_out(fr * 3))
    d.ellipse((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), outline=col[:3] + (90,), width=max(3, int(S * 0.008)))
    d.arc((cx - s / 2, cy - s / 2, cx + s / 2, cy + s / 2), -90, -90 + 360 * clamp(fr), fill=col, width=max(4, int(S * 0.012)))
    d.text((cx, cy), str(num), font=font(int(s * 0.62)), fill=col, anchor="mm")


# ------------------------------------------------------------------ песочные часы
def el_hourglass(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.45))
    p = _pop(lt)
    s = S * 0.34 * float(e.get("size", 1.0)) * p
    w, h = s * 0.5, s
    prog = clamp(lt / max(1.0, float(e.get("span", 3.0))))
    glass = (225, 232, 245, 255)
    sand = (238, 176, 40, 255)
    d.polygon([(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w * 0.04, cy), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2), (cx - w * 0.04, cy)],
              fill=(180, 200, 230, 60), outline=glass)
    top_h = (h / 2 - h * 0.04) * (1 - prog)
    if top_h > 2:
        tw_ = w * (top_h / (h / 2))
        d.polygon([(cx - tw_ / 2, cy - h * 0.04 - top_h), (cx + tw_ / 2, cy - h * 0.04 - top_h), (cx + w * 0.03, cy - h * 0.04), (cx - w * 0.03, cy - h * 0.04)], fill=sand)
    bh = (h / 2 - h * 0.04) * prog
    if bh > 2:
        bw_ = w * 0.8
        d.polygon([(cx - bw_ / 2, cy + h / 2 - h * 0.02), (cx + bw_ / 2, cy + h / 2 - h * 0.02), (cx, cy + h / 2 - h * 0.02 - bh)], fill=sand)
    if prog < 0.98:
        d.line([(cx, cy), (cx, cy + h / 2 - bh)], fill=sand, width=max(2, int(s * 0.015)))
    d.rectangle((cx - w * 0.6, cy - h / 2 - s * 0.05, cx + w * 0.6, cy - h / 2), fill=(120, 70, 30, 255))
    d.rectangle((cx - w * 0.6, cy + h / 2, cx + w * 0.6, cy + h / 2 + s * 0.05), fill=(120, 70, 30, 255))
    sub = str(e.get("text", e.get("sub", "")))
    if sub and lt > 1.0:
        q = _pop(lt - 1.0)
        bx, by = cx + w * 0.95, cy - h * 0.1
        fs_ = int(S * 0.04)
        tw_ = text_w(sub, fs_)
        d.rounded_rectangle((bx - tw_ / 2 - fs_ * 0.7, by - fs_ * 0.8 * q, bx + tw_ / 2 + fs_ * 0.7, by + fs_ * 0.8 * q), radius=fs_, fill=(30, 170, 140, 240))
        if q > 0.9:
            d.text((bx, by), sub, font=font(fs_), fill=WHITE + (255,), anchor="mm")


# ------------------------------------------------------------------ выноска со стрелкой и статус-плашка
def el_callout(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    text = str(e.get("text", ""))
    if not text:
        return
    px_, py_ = pos_xy(e.get("pos"), W, H, (0.3, 0.3))
    col = hex2rgb(e.get("color", "#FFC83C")) + (255,)
    fs_ = _fit_size(text, S * 0.038, W * 0.5)
    tw_ = text_w(text, fs_)
    p = _pop(lt)
    if e.get("to"):
        qx, qy = pos_xy(e.get("to"), W, H, (0.5, 0.6))
        q = ease_io((lt - 0.15) / 0.4)
        d.line([(px_, py_), (px_ + (qx - px_) * q, py_ + (qy - py_) * q)], fill=col, width=max(2, int(S * 0.005)))
        if q > 0.95:
            r = S * 0.01
            d.ellipse((qx - r, qy - r, qx + r, qy + r), fill=col)
    d.text((px_, py_ - fs_ * 0.15 * (1 - clamp(p, 0, 1))), text, font=font(max(8, int(fs_ * clamp(p, 0.1, 1.1)))), fill=col, anchor="mm")


def el_pill(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    text = str(e.get("text", ""))
    if not text:
        return
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.06))
    red = bool(e.get("red"))
    col = (232, 52, 52) if red else hex2rgb(e.get("color", "#FFC83C"))
    fs_ = _fit_size(text, S * 0.032, W * 0.8)
    tw_ = text_w(text, fs_)
    p = _pop(lt)
    pw, ph = (tw_ + fs_ * 2.6) * p, fs_ * 1.9 * p
    d.rounded_rectangle((cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2), radius=ph / 2, fill=(14, 16, 24, 230), outline=col + (255,) if red else (60, 66, 84, 255), width=2)
    if p > 0.9:
        mark = "x " if red else "● "
        d.text((cx - tw_ / 2 - fs_ * 0.2, cy), mark, font=font(fs_), fill=col + (255,), anchor="rm")
        d.text((cx - tw_ / 2 - fs_ * 0.2, cy), text, font=font(fs_), fill=col + (255,) if red else WHITE + (255,), anchor="lm")


# ------------------------------------------------------------------ шкала (воздух, заряд, терпение)
def el_meter(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.3, 0.125))
    try:
        a = float(e.get("from", e.get("value", 100)))
        b = float(e.get("to", e.get("value", a)))
    except (TypeError, ValueError):
        a = b = 100
    v = a + (b - a) * ease_io((lt - 0.3) / max(0.5, float(e.get("span", 3.0))))
    p = _pop(lt)
    w, h = W * 0.4 * p, S * 0.026
    lab = str(e.get("label", "")).upper()
    if p > 0.9 and lab:
        d.text((cx - w / 2, cy - h * 1.6), lab, font=font(_fit_size(lab, S * 0.026, W * 0.4)), fill=(190, 198, 215, 255), anchor="lm")
    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=h / 2, fill=(20, 24, 34, 235), outline=(150, 158, 178, 255), width=2)
    col = (72, 200, 112) if v > 50 else ((240, 190, 52) if v > 22 else (232, 64, 64))
    fw = (w - 6) * clamp(v / 100.0)
    if e.get("pulse", True) and v < 22:
        col = mix(col, (255, 255, 255), 0.25 * (0.5 + 0.5 * math.sin(t * 9)))
    if fw > 4:
        d.rounded_rectangle((cx - w / 2 + 3, cy - h / 2 + 3, cx - w / 2 + 3 + fw, cy + h / 2 - 3), radius=max(2, h / 2 - 3), fill=col + (255,))


# ------------------------------------------------------------------ большое число (день 34, удар 101)
def el_bignum(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.2))
    try:
        a = float(e.get("from", e.get("num", 0)))
        b = float(e.get("to", e.get("num", a)))
    except (TypeError, ValueError):
        a = b = 0
    v = a + (b - a) * ease_io(lt / max(0.4, float(e.get("span", 1.2))))
    p = _pop(lt)
    red = bool(e.get("red"))
    col = (226, 40, 52, 255) if red else (255, 255, 255, 255)
    txt = _fmt_num(v)
    s = S * 0.26 * float(e.get("size", 1.0)) * p
    s = _fit_size(txt, s, W * 0.9)
    lab = str(e.get("label", "")).upper()
    if lab:
        d.text((cx, cy - s * 0.82), lab, font=font(_fit_size(lab, S * 0.038, W * 0.8)), fill=(190, 196, 214, 255), anchor="mm")
    _shadow(d, (cx, cy), txt, font(s), col, off=max(2, int(s * 0.03)))
    sub = str(e.get("sub", ""))
    if sub:
        d.text((cx, cy + s * 0.78), sub, font=font(_fit_size(sub, S * 0.04, W * 0.84)), fill=(210, 214, 228, 255), anchor="mm")


# ------------------------------------------------------------------ переписка
def el_chat(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    lines = [str(x) for x in (e.get("lines") or []) if str(x).strip()][:4]
    if not lines:
        return
    fs_ = int(S * 0.04)
    y = H * float(e.get("y", 0.7))
    x0 = W * 0.06
    maxw = W * 0.78
    who = str(e.get("who", "")).upper()
    if who:
        d.text((x0, y - fs_ * 1.6), who, font=font(int(fs_ * 0.7)), fill=(150, 158, 178, 255), anchor="lm")
    for i, ln in enumerate(lines):
        p = _pop(lt - i * 0.9, 0.3)
        if p <= 0.03:
            continue
        ls = _lines(ln, fs_, maxw - fs_ * 2)
        bw = max(text_w(x_, fs_) for x_ in ls) + fs_ * 1.6
        bh = len(ls) * fs_ * 1.25 + fs_ * 0.9
        yy = y + i * (bh + fs_ * 0.35) - (1 - clamp(p, 0, 1)) * fs_
        d.rounded_rectangle((x0, yy, x0 + bw * clamp(p, 0.1, 1), yy + bh), radius=fs_ * 0.8, fill=(20, 24, 40, 225), outline=(90, 100, 130, 200), width=2)
        if p > 0.85:
            for j, l2 in enumerate(ls):
                d.text((x0 + fs_ * 0.8, yy + fs_ * 0.45 + (j + 0.5) * fs_ * 1.25), l2, font=font(fs_), fill=WHITE + (255,), anchor="lm")


# ------------------------------------------------------------------ газетная вырезка
def el_news(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    cx, cy = pos_xy(e.get("pos"), W, H, (0.5, 0.5))
    p = ease_back(lt / 0.5)
    pw, ph = int(W * 0.84), int(S * 0.95 if H > W else H * 0.8)
    sp = Image.new("RGBA", (pw + 30, ph + 30), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sp)
    sd.rectangle((20, 22, pw + 14, ph + 22), fill=(0, 0, 0, 100))
    sd.rectangle((10, 10, pw + 6, ph + 6), fill=(236, 228, 208, 255))
    src = str(e.get("source", "")).upper()
    if src:
        sd.rectangle((10, 10, pw + 6, 10 + ph * 0.1), fill=(30, 30, 36, 255))
        sd.text((10 + pw / 2, 10 + ph * 0.05), src, font=font(_fit_size(src, ph * 0.06, pw * 0.8)), fill=(240, 240, 240, 255), anchor="mm")
    head = str(e.get("head", ""))
    fs_ = int(ph * 0.075)
    ls = _lines(head, fs_, pw * 0.88)
    while len(ls) > 5 and fs_ > 12:
        fs_ = int(fs_ * 0.9)
        ls = _lines(head, fs_, pw * 0.88)
    y = 10 + ph * 0.2
    for j, ln in enumerate(ls):
        yy = y + j * fs_ * 1.25
        wd = text_w(ln, fs_)
        if j < 2 or e.get("hlall"):
            sd.rectangle((10 + pw / 2 - wd / 2 - 6, yy - fs_ * 0.6, 10 + pw / 2 + wd / 2 + 6, yy + fs_ * 0.6), fill=(255, 232, 40, 255))
        sd.text((10 + pw / 2, yy), ln, font=font(fs_), fill=(20, 20, 24, 255), anchor="mm")
    sub = str(e.get("sub", ""))
    if sub:
        ls2 = _lines(sub, int(ph * 0.04), pw * 0.84)[:4]
        for j, ln in enumerate(ls2):
            sd.text((10 + pw / 2, 10 + ph * 0.66 + j * ph * 0.05), ln, font=font(int(ph * 0.04)), fill=(60, 60, 66, 255), anchor="mm")
    sway = math.sin(t * 1.3) * 0.8
    _sprite_paste(ov, sp, cx, cy + (1 - clamp(p, 0, 1)) * H * 0.2, -2.5 + sway + (1 - clamp(p, 0, 1)) * 12, clamp(p * 1.5))


# ------------------------------------------------------------------ финальный экран: лайк / подписка / поделиться
def el_cta(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    S = _S(self)
    ph_ = (math.sin(t * 0.8) + 1) / 2
    bgc = mix((150, 0, 255), (50, 64, 255), ph_)
    d.rectangle((0, 0, W, H), fill=bgc + (int(255 * ease_out(lt / 0.3)),))
    title = str(e.get("title", ""))
    if title:
        fs_ = _fit_size(title, S * 0.075, W * 0.86)
        d.text((W / 2, H * 0.2), title, font=font(fs_), fill=WHITE + (255,), anchor="mm")
    btns = [str(b) for b in (e.get("buttons") or ["ЛАЙК", "ПОДПИСКА", "ПОДЕЛИТЬСЯ"])][:3]
    styles = [((232, 28, 56), WHITE), (WHITE, (60, 40, 170)), ((252, 232, 0), (40, 36, 10))]
    bw, bh = W * 0.62, S * 0.14
    for i, b in enumerate(btns):
        p = ease_back((lt - 0.3 - 0.25 * i) / 0.4)
        if p <= 0.02:
            continue
        sc = clamp(p, 0.05, 1.07)
        cy = H * 0.38 + i * (bh + S * 0.045)
        fill, tc = styles[i % 3]
        d.rounded_rectangle((W / 2 - bw * sc / 2, cy - bh * sc / 2, W / 2 + bw * sc / 2, cy + bh * sc / 2), radius=S * 0.012, fill=fill + (255,))
        if sc > 0.9:
            d.text((W / 2, cy), b, font=font(_fit_size(b, S * 0.07, bw * 0.86)), fill=tc + (255,), anchor="mm")
    brand = str(e.get("brand", ""))
    if brand and lt > 1.0:
        a = int(255 * ease_out((lt - 1.0) / 0.4))
        d.text((W / 2, H * 0.78), brand, font=font(_fit_size(brand, S * 0.08, W * 0.9)), fill=WHITE + (a,), anchor="mm")


NEW_ELEMENTS = ["choice", "hud", "vs", "pricetags", "board", "scales", "countdown", "hourglass", "callout", "pill", "meter", "bignum", "chat", "news", "cta"]
for _n in NEW_ELEMENTS:
    setattr(Scene, "el_" + _n, globals()["el_" + _n])
    if _n not in ELEMENTS:
        ELEMENTS.append(_n)
AVOID.update({"hourglass": (0.5, 0.5, 0.18), "scales": (0.5, 0.42, 0.22), "countdown": (0.5, 0.2, 0.12), "pricetags": (0.5, 0.66, 0.0)})
AVOID.pop("pricetags", None)
AVOID["callout"] = (0.3, 0.3, 0.1)

# ------------------------------------------------------------------ новые эффекты на весь кадр
FXS += ["spot", "vignette", "glitch", "blizzard", "fog"]
_draw_fx_v2 = Scene.draw_fx
_FXC = {}


def _fx_cache(self, key, make):
    k = (key, self.W, self.H)
    if k not in _FXC:
        if len(_FXC) > 12:
            _FXC.clear()
        _FXC[k] = make()
    return _FXC[k]


def _draw_fx_v3(self, base, t):
    base = _draw_fx_v2(self, base, t)
    fx = self.spec.get("fx") or []
    W, H = self.W, self.H
    if "vignette" in fx:
        def mk():
            g = Image.radial_gradient("L").resize((W, H), Image.BILINEAR)
            al = g.point(lambda v: int(max(0, v - 90) * 1.35))
            im = Image.new("RGBA", (W, H), (0, 0, 0, 255))
            im.putalpha(al)
            return im
        base = Image.alpha_composite(base.convert("RGBA"), _fx_cache(self, "vig", mk)).convert("RGB")
    if "spot" in fx:
        def mk2():
            im = Image.new("RGBA", (int(W * 0.7), H), (0, 0, 0, 0))
            dd = ImageDraw.Draw(im)
            dd.polygon([(im.width * 0.42, 0), (im.width * 0.58, 0), (im.width * 0.95, H), (im.width * 0.05, H)], fill=(255, 252, 230, 30))
            return im.filter(ImageFilter.GaussianBlur(H * 0.01))
        cone = _fx_cache(self, "cone", mk2)
        b = base.convert("RGBA")
        for k, xc in enumerate((0.3, 0.72)):
            sx = int(W * xc + math.sin(t * 0.7 + k * 2) * W * 0.04 - cone.width / 2)
            if sx >= 0:
                b.alpha_composite(cone, (min(sx, W - 1), 0))
            else:
                b.alpha_composite(cone.crop((-sx, 0, cone.width, H)), (0, 0))
        base = b.convert("RGB")
    if "fog" in fx:
        def mk3():
            im = Image.new("RGBA", (W * 2, H), (0, 0, 0, 0))
            dd = ImageDraw.Draw(im)
            rnd = random.Random(7)
            for _ in range(9):
                x, y, rx, ry = rnd.random() * W * 2, H * (0.45 + rnd.random() * 0.5), W * (0.25 + rnd.random() * 0.3), H * (0.05 + rnd.random() * 0.08)
                dd.ellipse((x - rx, y - ry, x + rx, y + ry), fill=(210, 220, 235, 24))
            return im.filter(ImageFilter.GaussianBlur(H * 0.03))
        fog = _fx_cache(self, "fog", mk3)
        off = int((t * W * 0.04) % W)
        b = base.convert("RGBA")
        b.alpha_composite(fog.crop((off, 0, off + W, H)))
        base = b.convert("RGB")
    d = None
    if "blizzard" in fx:
        d = ImageDraw.Draw(base, "RGBA")
        rnd = random.Random(self.seed + 31)
        for _ in range(130):
            x0, y0, sp = rnd.random() * W * 1.4, rnd.random() * H, rnd.uniform(0.7, 1.5)
            y = (y0 + t * H * 0.9 * sp) % H
            x = (x0 - t * W * 0.7 * sp) % (W * 1.4) - W * 0.2
            ln = H * rnd.uniform(0.01, 0.03)
            d.line([(x, y), (x - ln * 1.8, y + ln)], fill=(240, 246, 255, int(rnd.uniform(90, 200))), width=max(1, int(H * rnd.uniform(0.0015, 0.004))))
    if "glitch" in fx and (t % 1.9) < 0.16:
        rnd = random.Random(int(t * 30) + self.seed)
        arr = base.copy()
        for _ in range(5):
            y0 = rnd.randint(0, H - 4)
            hh = rnd.randint(int(H * 0.01), int(H * 0.06))
            dx = rnd.randint(-int(W * 0.06), int(W * 0.06))
            strip = base.crop((0, y0, W, min(H, y0 + hh)))
            arr.paste(ImageChops.offset(strip, dx, 0), (0, y0))
        r, g, bl = arr.split()
        base = Image.merge("RGB", (ImageChops.offset(r, int(W * 0.008), 0), g, ImageChops.offset(bl, -int(W * 0.008), 0)))
    return base


Scene.draw_fx = _draw_fx_v3

# ------------------------------------------------------------------ имена по умолчанию + учёт «уже показанных»
_norm_one_v4 = _norm_one


def _norm_one(spec, heroes, text, idx, vertical):
    out = _norm_one_v4(spec, heroes, text, idx, vertical)
    nm = (spec or {}).get("names", None)
    if nm is not None:
        out["names"] = nm
    return out


_render_scene_v3 = render_scene


def render_scene(spec, out_path, dur, audio=None, vertical=False, seed=1, ffmpeg="ffmpeg", fps=FPS, progress=None, cancel=None, scale=1.0):
    r = _render_scene_v3(spec, out_path, dur, audio, vertical, seed, ffmpeg, fps, progress, cancel, scale)
    try:
        for c in [spec] + list(spec.get("cuts") or []):
            for ch in c.get("chars", []):
                if ch.get("who") and ch.get("shot") != "tiny":
                    _NAMES["seen"].add(str(ch["who"]).lower())
    except Exception:
        pass
    return r


NEW_HELP = """
NEW ELEMENTS (use when the story calls for them; full-screen ones never share a cut with characters):
  choice{title,hl,a,b,pick:"A"|"B",hint}  full-screen A/B decision card, e.g. title "What should Ivan do?", hint "Write A or B in the comments" (use as the LAST cut of a story or hook)
  hud{items:[{label,from,to,unit:"$"|"%",color,danger}]}  top stat bar with 2-4 changing numbers (cash, risk, suspicion, days)
  vs{left,right,lval,rval,unit,span}  split-screen headers for a compare scene (POOR $8780 vs RICH $135): put 2 chars at x 0.25 and 0.75
  pricetags{n,values[],pos}  red price tags fly onto the character (spending, cost, debt)
  board{notes:[{text,sub}]}  evidence/corkboard with pinned notes and red string (investigation, connections), 3-5 notes
  scales{left,right,lean:-1..1,lw,rw,pos}  balance scales (words vs actions); lean>0 means right side heavier
  countdown{n,up,step,pos}  circle counter 1-2-3   hourglass{text,span,pos}  sand timer with a bubble ("1 sec")
  callout{text,pos,to,color}  label with a leader line to a point;  pill{text,pos,red}  small status pill ("SEARCH STOPPED", "VIEW FROM ABOVE")
  meter{label,from,to,pos}  bar that drains/fills (AIR, BATTERY, PATIENCE)   bignum{num|from,to,label,sub,red}  huge number (DAY 34 / 101)
  chat{lines[],who,y}  message bubbles popping one after another   news{head,sub,source}  newspaper clipping with highlighted headline
  cta{title,buttons[],brand}  final call-to-action screen (like / subscribe / share), only as the last cut of the last scene
fx also: spot (stage spotlights), vignette (dark corners), glitch (flicker bursts), blizzard (heavy wind snow), fog.
NAME TAGS: heroes get a name plate above their head when they first appear (automatic). Set "names":false on a cut to hide, "names":"always" to keep it.
Prefer these pieces to make each scene feel like a real edited video: hook = bignum/title, middle = characters + hud/callout/meter, decision = choice."""

_plan_prompt_v4 = plan_prompt


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v4(lang_name, aibg) + "\n" + NEW_HELP


def claim_names(spec):
    """Для сборки целого ролика: имя героя показывается только в первой сцене, где он появился."""
    sp = dict(spec)
    seen = set(_NAMES["seen"])
    names = set()
    for c in [sp] + list(sp.get("cuts") or []):
        for ch in c.get("chars", []):
            if ch.get("who") and ch.get("shot") != "tiny":
                names.add(str(ch["who"]).lower())
    hide = sorted(seen & names)
    sp["_hide_names"] = hide
    if sp.get("cuts"):
        sp["cuts"] = [dict(c, _hide_names=hide) for c in sp["cuts"]]
    _NAMES["seen"] |= names
    return sp


# =====================================================================================================
# РИСОВКИ ГЕРОЕВ: stick (палочный), bighead (большая голова), blocky (блочный), flat (плоский человек), whitehead (белая голова)
# Все рисуются на том же скелете (поза, руки, ноги, рот под озвучку), поэтому работают со всем остальным без изменений.
# =====================================================================================================
CHAR_STYLES = {"hoodie": "Чёрная голова, худи", "whitehead": "Белая голова, худи", "stick": "Палочный человечек",
               "bighead": "Большая голова, мультяшный", "blocky": "Блочный (кубики)", "flat": "Плоский человек"}
SKINS = {"светлая": (248, 214, 186), "тёплая": (236, 190, 150), "смуглая": (198, 140, 100), "тёмная": (130, 88, 62), "зеленоватая": (170, 210, 150)}


def _bar(d, p0, p1, w, col):
    """Прямоугольная «кость» без круглых концов (для блочного стиля)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    n = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / n * w / 2, dx / n * w / 2
    d.polygon([(p0[0] + nx, p0[1] + ny), (p1[0] + nx, p1[1] + ny), (p1[0] - nx, p1[1] - ny), (p0[0] - nx, p0[1] - ny)], fill=col)


def _limb(d, pts, w, col, ol=None, olw=0.0):
    if ol is not None:
        thick_line(d, pts, w + olw, ol)
    thick_line(d, pts, w, col)


def _legs_xy(cx, hy, u, pose, spread=0.55, ln=5.2):
    out = []
    for sgn, ang in ((-1, pose["leg"][0]), (1, pose["leg"][1])):
        hx = cx + sgn * spread * u
        out.append(((hx, hy), (hx + math.sin(math.radians(ang)) * ln * u, hy + math.cos(math.radians(ang)) * ln * u), sgn))
    return out


def _arms_xy(cx, body_y, u, pose, sx=1.12, sy=0.55):
    return [arm_pts(cx + side * sx * u, body_y + sy * u, u, side, *pose[key]) for side, key in ((-1, "la"), (1, "ra"))]


def _fig_stick(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    tone = mix(color, (255, 255, 255), 0.82)
    ink = shade(color, 0.28)
    w = 0.3 * u
    hip = cy + 4.7 * u
    if shot == "full":
        for p0, p1, sgn in _legs_xy(cx, hip, u, pose, 0.12, 5.0):
            thick_line(d, [(cx, hip), p1], w, tone)
            d.ellipse((p1[0] - 0.3 * u + sgn * 0.1 * u, p1[1] - 0.18 * u, p1[0] + 0.3 * u + sgn * 0.1 * u, p1[1] + 0.2 * u), fill=tone)
    thick_line(d, [(cx, cy + 0.9 * u), (cx, hip)], w, tone)
    for (s_, e_, h_) in [arm_pts(cx, cy + 1.7 * u, u, side, *pose[key]) for side, key in ((-1, "la"), (1, "ra"))]:
        if shot == "close" and h_[1] > cy + 4.6 * u:
            continue
        thick_line(d, [s_, e_, h_], w * 0.92, tone)
        r_ = 0.26 * u
        d.ellipse((h_[0] - r_, h_[1] - r_, h_[0] + r_, h_[1] + r_), fill=tone)
    d.ellipse((cx - 1.0 * u, cy - 1.0 * u, cx + 1.0 * u, cy + 1.0 * u), fill=tone)
    draw_face(d, k, cx, cy, u * 0.95, face, fg=ink, bg=ink)


def _fig_bighead(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    skin = tuple(face.get("skin") or SKINS["светлая"])
    ol = (58, 38, 40)
    ow = max(1.0, 0.07 * u)
    body_y = cy + 1.15 * u
    dark = shade(color, 0.6)
    if shot == "full":
        for p0, p1, sgn in _legs_xy(cx, cy + 4.4 * u, u, pose, 0.5, 5.0):
            _limb(d, [p0, p1], 0.52 * u, (58, 62, 78), ol, ow * 1.6)
            d.ellipse((p1[0] - 0.5 * u + sgn * 0.12 * u, p1[1] - 0.2 * u, p1[0] + 0.5 * u + sgn * 0.12 * u, p1[1] + 0.3 * u), fill=(36, 34, 40), outline=ol, width=int(ow))
    arms = _arms_xy(cx, body_y, u, pose, 1.05, 0.6)
    down = [pose["la"][0] < 60, pose["ra"][0] < 60]

    def arm(p):
        s_, e_, h_ = p
        _limb(d, [s_, e_, h_], 0.6 * u, color, dark, ow * 1.8)
        r_ = 0.3 * u
        d.ellipse((h_[0] - r_, h_[1] - r_, h_[0] + r_, h_[1] + r_), fill=skin, outline=ol, width=int(ow))
    if shot != "close":
        for i in (0, 1):
            if down[i]:
                arm(arms[i])
    d.rounded_rectangle((cx - 1.2 * u, body_y - 0.1 * u, cx + 1.2 * u, cy + 4.75 * u), radius=0.8 * u, fill=color, outline=dark, width=int(ow * 1.4))
    d.line([(cx, body_y + 0.5 * u), (cx, cy + 4.6 * u)], fill=dark, width=max(1, int(ow)))
    for yy in (2.4, 3.2):
        d.ellipse((cx + 0.2 * u, cy + yy * u, cx + 0.46 * u, cy + (yy + 0.26) * u), fill=dark)
    if shot == "close":
        for i in (0, 1):
            if not down[i] and arms[i][2][1] < cy + 5.2 * u:
                arm(arms[i])
    else:
        for i in (0, 1):
            if not down[i]:
                arm(arms[i])
    sc = (206, 52, 52)
    d.rounded_rectangle((cx - 1.0 * u, cy + 0.95 * u, cx + 1.0 * u, cy + 1.7 * u), radius=0.35 * u, fill=sc, outline=shade(sc, 0.6), width=int(ow))
    R = 1.12 * u
    for sgn in (-1, 1):
        d.ellipse((cx + sgn * R * 0.96 - 0.24 * u, cy - 0.2 * u, cx + sgn * R * 0.96 + 0.24 * u, cy + 0.38 * u), fill=skin, outline=ol, width=int(ow))
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=skin, outline=ol, width=int(ow * 1.3))
    for sgn in (-1, 1):
        d.ellipse((cx + sgn * 0.62 * R - 0.2 * R, cy + 0.22 * R, cx + sgn * 0.62 * R + 0.2 * R, cy + 0.5 * R), fill=(240, 140, 140))
    draw_face(d, k, cx, cy, R, face, fg=ol, bg=ol, balls=True)


def _fig_blocky(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    skin = tuple(face.get("skin") or SKINS["тёплая"])
    hair = (74, 48, 32)
    pants = (52, 62, 140)
    dark = shade(color, 0.72)
    body_y = cy + 1.15 * u
    if shot == "full":
        for p0, p1, sgn in _legs_xy(cx, cy + 4.5 * u, u, pose, 0.5, 5.2):
            _bar(d, p0, p1, 0.9 * u, pants)
            _bar(d, (p1[0], p1[1] - 0.15 * u), (p1[0] + sgn * 0.0, p1[1] + 0.25 * u), 1.0 * u, (40, 40, 48))
    arms = _arms_xy(cx, body_y, u, pose, 1.3, 0.55)
    down = [pose["la"][0] < 60, pose["ra"][0] < 60]

    def arm(p):
        s_, e_, h_ = p
        _bar(d, s_, e_, 0.85 * u, color)
        _bar(d, e_, h_, 0.8 * u, skin)
    if shot != "close":
        for i in (0, 1):
            if down[i]:
                arm(arms[i])
    d.rectangle((cx - 1.45 * u, body_y - 0.1 * u, cx + 1.45 * u, cy + 4.75 * u), fill=color)
    d.rectangle((cx + 0.9 * u, body_y - 0.1 * u, cx + 1.45 * u, cy + 4.75 * u), fill=dark)
    d.rectangle((cx - 1.45 * u, cy + 4.1 * u, cx + 1.45 * u, cy + 4.3 * u), fill=dark)
    d.rectangle((cx - 0.35 * u, cy + 0.9 * u, cx + 0.35 * u, body_y + 0.2 * u), fill=skin)
    if shot == "close":
        for i in (0, 1):
            if not down[i] and arms[i][2][1] < cy + 5.2 * u:
                arm(arms[i])
    else:
        for i in (0, 1):
            if not down[i]:
                arm(arms[i])
    h = 1.0 * u
    d.rectangle((cx - h, cy - h, cx + h, cy + h), fill=skin)
    d.rectangle((cx + h * 0.72, cy - h, cx + h, cy + h), fill=shade(skin, 0.86))
    d.rectangle((cx - h, cy - h, cx + h, cy - h * 0.45), fill=hair)
    d.rectangle((cx - h, cy - h, cx - h * 0.7, cy - h * 0.1), fill=hair)
    d.rectangle((cx + h * 0.7, cy - h, cx + h, cy - h * 0.1), fill=hair)
    ex = EXPR_DEF.get(face["expr"], EXPR_DEF["neutral"])
    eye, tilt, lift, mouth = ex
    blink = face.get("blink") and eye in ("dot", "wide", "dot_narrow", "dot_half")
    ink = (36, 30, 38)
    lx = face.get("look", (0, 0))[0]
    for sgn in (-1, 1):
        ex_ = cx + sgn * 0.42 * h
        ey_ = cy + 0.04 * h
        if blink or eye in ("closed", "arch_up", "arch_down"):
            d.rectangle((ex_ - 0.2 * h, ey_ - 0.04 * h, ex_ + 0.2 * h, ey_ + 0.05 * h), fill=ink)
        else:
            wd, ht = (0.2, 0.2) if eye != "wide" else (0.25, 0.3)
            d.rectangle((ex_ - wd * h, ey_ - ht * h, ex_ + wd * h, ey_ + ht * h), fill=(255, 255, 255))
            d.rectangle((ex_ - 0.1 * h + lx * 0.05 * h, ey_ - 0.12 * h, ex_ + 0.1 * h + lx * 0.05 * h, ey_ + 0.12 * h), fill=(50, 70, 190))
        if face["expr"] not in ("neutral", "sleepy"):
            by_ = ey_ - 0.42 * h - lift * h * 0.6
            d.rectangle((ex_ - 0.22 * h, by_ - 0.04 * h - sgn * tilt * 0.05 * h, ex_ + 0.22 * h, by_ + 0.07 * h - sgn * tilt * 0.05 * h), fill=hair)
    my = cy + 0.55 * h
    ml = face.get("mouth", 0)
    if ml > 0:
        hh = (0.1 + ml * 0.2) * h
        d.rectangle((cx - 0.3 * h, my - hh * 0.3, cx + 0.3 * h, my + hh), fill=(110, 36, 46))
    elif mouth in ("smile", "laugh"):
        d.rectangle((cx - 0.34 * h, my, cx + 0.34 * h, my + 0.1 * h), fill=ink)
        d.rectangle((cx - 0.44 * h, my - 0.1 * h, cx - 0.34 * h, my + 0.1 * h), fill=ink)
        d.rectangle((cx + 0.34 * h, my - 0.1 * h, cx + 0.44 * h, my + 0.1 * h), fill=ink)
    elif mouth in ("frown", "wave", "owave"):
        d.rectangle((cx - 0.3 * h, my + 0.05 * h, cx + 0.3 * h, my + 0.15 * h), fill=ink)
        d.rectangle((cx - 0.4 * h, my + 0.15 * h, cx - 0.3 * h, my + 0.3 * h), fill=ink)
        d.rectangle((cx + 0.3 * h, my + 0.15 * h, cx + 0.4 * h, my + 0.3 * h), fill=ink)
    elif mouth == "O":
        d.rectangle((cx - 0.14 * h, my - 0.05 * h, cx + 0.14 * h, my + 0.3 * h), fill=(110, 36, 46))
    else:
        d.rectangle((cx - 0.26 * h, my, cx + 0.26 * h, my + 0.1 * h), fill=ink)
    if face.get("sweat"):
        d.rectangle((cx + 0.8 * h, cy - 0.5 * h, cx + 0.95 * h, cy - 0.15 * h), fill=(150, 215, 255))


def _fig_flat(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    skin = tuple(face.get("skin") or SKINS["тёплая"])
    hair = (62, 44, 38)
    ol = shade(color, 0.55)
    trousers = shade(mix(color, (60, 66, 90), 0.7), 0.7)
    body_y = cy + 1.15 * u
    if shot == "full":
        for p0, p1, sgn in _legs_xy(cx, cy + 4.5 * u, u, pose, 0.5, 5.2):
            thick_line(d, [p0, p1], 0.66 * u, trousers)
            d.ellipse((p1[0] - 0.5 * u + sgn * 0.18 * u, p1[1] - 0.18 * u, p1[0] + 0.5 * u + sgn * 0.18 * u, p1[1] + 0.3 * u), fill=(232, 232, 236), outline=(60, 60, 70), width=max(1, int(0.05 * u)))
    arms = _arms_xy(cx, body_y, u, pose, 1.3, 0.55)
    down = [pose["la"][0] < 60, pose["ra"][0] < 60]

    def arm(p):
        s_, e_, h_ = p
        thick_line(d, [s_, e_], 0.72 * u, color)
        thick_line(d, [e_, h_], 0.62 * u, color)
        r_ = 0.3 * u
        d.ellipse((h_[0] - r_, h_[1] - r_, h_[0] + r_, h_[1] + r_), fill=skin)
    if shot != "close":
        for i in (0, 1):
            if down[i]:
                arm(arms[i])
    d.polygon([(cx - 1.55 * u, body_y + 0.1 * u), (cx + 1.55 * u, body_y + 0.1 * u), (cx + 1.25 * u, cy + 4.75 * u), (cx - 1.25 * u, cy + 4.75 * u)], fill=color, outline=ol)
    d.polygon([(cx - 0.55 * u, body_y - 0.15 * u), (cx + 0.55 * u, body_y - 0.15 * u), (cx, body_y + 1.0 * u)], fill=skin)
    d.line([(cx, body_y + 1.0 * u), (cx, cy + 4.75 * u)], fill=ol, width=max(1, int(0.07 * u)))
    d.rectangle((cx - 0.28 * u, cy + 0.8 * u, cx + 0.28 * u, body_y + 0.1 * u), fill=shade(skin, 0.92))
    if shot == "close":
        for i in (0, 1):
            if not down[i] and arms[i][2][1] < cy + 5.2 * u:
                arm(arms[i])
    else:
        for i in (0, 1):
            if not down[i]:
                arm(arms[i])
    rx, ry = 0.92 * u, 1.08 * u
    for sgn in (-1, 1):
        d.ellipse((cx + sgn * rx - 0.16 * u, cy - 0.12 * u, cx + sgn * rx + 0.16 * u, cy + 0.34 * u), fill=shade(skin, 0.94))
    d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=skin)
    d.pieslice((cx - rx * 1.06, cy - ry * 1.08, cx + rx * 1.06, cy + ry * 0.75), 180, 360, fill=hair)
    d.ellipse((cx - rx * 1.06, cy - ry * 0.55, cx - rx * 0.78, cy + ry * 0.1), fill=hair)
    d.ellipse((cx + rx * 0.78, cy - ry * 0.55, cx + rx * 1.06, cy + ry * 0.1), fill=hair)
    draw_face(d, k, cx, cy + 0.12 * u, u * 0.86, face, fg=(40, 30, 32), bg=(40, 30, 32), balls=True)
    d.line([(cx, cy + 0.12 * u), (cx - 0.07 * u, cy + 0.34 * u), (cx + 0.05 * u, cy + 0.36 * u)], fill=shade(skin, 0.72), width=max(1, int(0.05 * u)))


def _fig_whitehead(d, k, o, u, color, rim, face, pose, shot):
    _draw_figure_v1(d, k, o, u, color, rim, face, pose, shot)
    cx, cy = o
    d.ellipse((cx - u * 1.0, cy - u * 1.0, cx + u * 1.0, cy + u * 1.0), fill=(250, 250, 252))
    d.arc((cx - u * 1.0, cy - u * 1.0, cx + u * 1.0, cy + u * 1.0), 20, 160, fill=(205, 208, 220), width=max(1, int(0.08 * u)))
    draw_face(d, k, cx, cy, u, face, fg=(14, 14, 20), bg=(14, 14, 20))


STYLE_FUNCS = {"stick": _fig_stick, "bighead": _fig_bighead, "blocky": _fig_blocky, "flat": _fig_flat, "whitehead": _fig_whitehead}
_draw_figure_v3 = draw_figure


def _acc_glasses(d, cx, cy, u, dark_head):
    col = (235, 238, 245) if dark_head else (34, 34, 44)
    w = max(2, int(0.09 * u))
    for sgn in (-1, 1):
        ex_ = cx + sgn * 0.40 * u
        d.ellipse((ex_ - 0.3 * u, cy - 0.3 * u, ex_ + 0.3 * u, cy + 0.26 * u), outline=col, width=w)
    d.line([(cx - 0.1 * u, cy - 0.06 * u), (cx + 0.1 * u, cy - 0.06 * u)], fill=col, width=w)


def draw_figure(d, k, o, u, color, rim, face, pose, shot):
    st = face.get("style")
    fn = STYLE_FUNCS.get(st)
    if fn is not None:
        fn(d, k, o, u, color, rim, face, pose, shot)
        if face.get("hat"):
            draw_hat(d, o[0], o[1], u, face["hat"])
    else:
        _draw_figure_v3(d, k, o, u, color, rim, face, pose, shot)
    acc = face.get("acc")
    if acc == "scarf" and st != "bighead":
        sc = (206, 52, 52)
        d.rounded_rectangle((o[0] - 1.0 * u, o[1] + 0.98 * u, o[0] + 1.0 * u, o[1] + 1.65 * u), radius=0.3 * u, fill=sc, outline=shade(sc, 0.6), width=max(1, int(0.05 * u)))
        d.rounded_rectangle((o[0] + 0.3 * u, o[1] + 1.4 * u, o[0] + 0.85 * u, o[1] + 2.6 * u), radius=0.2 * u, fill=sc, outline=shade(sc, 0.6), width=max(1, int(0.05 * u)))
    elif acc == "glasses":
        _acc_glasses(d, o[0], o[1] - 0.02 * u, u, st in (None, "hoodie"))


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 1. «ЛУКИ»: фильтры поверх готовых спрайтов (3D-пластилин, мульт-кукла, low-poly, стикер,
# неон, пиксели, бумага, скетч, нуар) и новые типы героев (селфи, силуэт, жук, зомби, робот, скелет, пришелец).
# Любой фильтр применяется и к героям, и к предметам, поэтому каждый предмет есть во всех стилях.
# =====================================================================================================
from PIL import ImageChops, ImageOps


def _rgba_over(base, top):
    out = base.copy()
    out.alpha_composite(top)
    return out


def _dilate(a, n):
    for _ in range(max(0, int(n))):
        a = a.filter(ImageFilter.MaxFilter(3))
    return a


def _erode(a, n):
    for _ in range(max(0, int(n))):
        a = a.filter(ImageFilter.MinFilter(3))
    return a


def _solid(size, col, alpha=None):
    im = Image.new("RGBA", size, tuple(col[:3]) + (255,))
    if alpha is not None:
        im.putalpha(alpha)
    return im


def lk_outline(im, w, col=(18, 16, 26)):
    """Контур снаружи фигуры."""
    a = im.getchannel("A")
    n = max(1, int(round(w)))
    big = _dilate(a, n)
    out = _solid(im.size, col, big)
    out.alpha_composite(im)
    return out


def lk_sticker(im, w=None):
    """Белая наклейка: толстая белая кромка и мягкая тень."""
    h = im.height
    n = max(2, int(round(w if w is not None else h * 0.014)))
    a = im.getchannel("A")
    ring = _dilate(a, n)
    sh = ring.filter(ImageFilter.GaussianBlur(max(2, n * 0.9))).point(lambda v: int(v * 0.5))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow = _solid(im.size, (0, 0, 0), sh)
    out.alpha_composite(ImageChops.offset(shadow, int(n * 0.6), int(n * 1.2)))
    out.alpha_composite(_solid(im.size, (252, 252, 250), ring))
    out.alpha_composite(lk_outline(im, max(1, n * 0.2), (60, 50, 60)) if n > 3 else im)
    return out


def _light_map(a, r, gain):
    """Карта освещения по альфе (свет слева-сверху). 128 — нейтраль."""
    hm = a.filter(ImageFilter.GaussianBlur(max(1.0, r)))
    dx = max(1, int(r * 0.8))
    gx = ImageChops.subtract(ImageChops.offset(hm, -dx, 0), ImageChops.offset(hm, dx, 0), 1.0, 128)
    gy = ImageChops.subtract(ImageChops.offset(hm, 0, -dx), ImageChops.offset(hm, 0, dx), 1.0, 128)
    lm = ImageChops.add(gx, gy, 2.0, 0)
    return lm.point(lambda v: int(max(0, min(255, 128 + (v - 128) * gain))))


def _apply_light(im, lm, dark=0.55, bright=0.32, steps=0, ambient=0.20, spec=0.0):
    a = im.getchannel("A")
    rgb = im.convert("RGB")
    if steps:
        q = 256.0 / steps
        lm = lm.point(lambda v: int(min(255, (int(v / q) + 0.5) * q)))
    t_dark = lm.point(lambda v: int(255 * (1.0 + min(0.0, (v - 128) / 128.0) * dark)))
    t_hi = lm.point(lambda v: int(255 * max(0.0, (v - 128) / 128.0) * bright))
    out = ImageChops.multiply(rgb, Image.merge("RGB", (t_dark, t_dark, t_dark)))
    out = ImageChops.screen(out, Image.merge("RGB", (t_hi, t_hi, t_hi)))
    if ambient:
        g = Image.linear_gradient("L").resize(im.size)
        amb = g.point(lambda v: int(255 * (1.0 - ambient * v / 255.0)))
        out = ImageChops.multiply(out, Image.merge("RGB", (amb, amb, amb)))
    if spec:
        sp = lm.point(lambda v: 255 if v > 222 else 0).filter(ImageFilter.GaussianBlur(max(1.0, im.height * 0.004)))
        sp = ImageChops.multiply(sp, a).point(lambda v: int(v * spec))
        out = ImageChops.screen(out, Image.merge("RGB", (sp, sp, sp)))
    res = out.convert("RGBA")
    res.putalpha(a)
    return res


_FACET = {}


def _facets(size, seed=5):
    key = (size, seed)
    f = _FACET.get(key)
    if f is None:
        if len(_FACET) > 24:
            _FACET.clear()
        w, h = size
        cell = max(10, int(h / 26))
        rnd = random.Random(seed)
        im = Image.new("L", (w, h), 200)
        dd = ImageDraw.Draw(im)
        cols = w // cell + 2
        rows = h // cell + 2
        pts = [[(c * cell + rnd.randint(-cell // 3, cell // 3), r * cell + rnd.randint(-cell // 3, cell // 3)) for c in range(cols)] for r in range(rows)]
        for r in range(rows - 1):
            for c in range(cols - 1):
                p00, p10, p01, p11 = pts[r][c], pts[r][c + 1], pts[r + 1][c], pts[r + 1][c + 1]
                dd.polygon([p00, p10, p01], fill=rnd.randint(168, 236))
                dd.polygon([p10, p11, p01], fill=rnd.randint(168, 236))
        f = im
        _FACET[key] = f
    return f


def lk_lowpoly(im, ring=None):
    """Низкополигональная 3D: грани разной яркости + ступенчатый свет."""
    a = im.getchannel("A")
    lm = _light_map(a, im.height * 0.018, 1.7)
    out = _apply_light(im, lm, dark=0.62, bright=0.2, steps=5, ambient=0.18)
    fc = _facets(im.size)
    rgb = ImageChops.multiply(out.convert("RGB"), Image.merge("RGB", (fc, fc, fc)).point(lambda v: min(255, int(v * 1.28))))
    res = rgb.convert("RGBA")
    res.putalpha(a)
    if ring:
        rr = _dilate(a, max(1, int(im.height * 0.003)))
        rr = ImageChops.subtract(rr, a)
        o = _solid(im.size, ring, rr.point(lambda v: int(v * 0.9)))
        res.alpha_composite(o)
    return res


def lk_clay(im):
    """3D-пластилин: мягкий объём, без жёсткого контура, лёгкая шероховатость."""
    a = im.getchannel("A")
    lm = _light_map(a, im.height * 0.040, 2.1)
    out = _apply_light(im, lm, dark=0.50, bright=0.16, ambient=0.26, spec=0.10)
    rnd = random.Random(3)
    nz = Image.effect_noise(im.size, 14).point(lambda v: int(236 + (v - 128) * 0.12))
    rgb = ImageChops.multiply(out.convert("RGB"), Image.merge("RGB", (nz, nz, nz)))
    res = rgb.convert("RGBA")
    res.putalpha(a.filter(ImageFilter.GaussianBlur(0.8)))
    return res


def lk_plastic(im):
    """Глянцевая игрушка: сильные блики."""
    a = im.getchannel("A")
    lm = _light_map(a, im.height * 0.026, 2.4)
    out = _apply_light(im, lm, dark=0.58, bright=0.22, ambient=0.2, spec=0.55)
    return out


def lk_toon3d(im):
    """3D мульт-кукла: 3 ступени света + тёмный контур."""
    a = im.getchannel("A")
    lm = _light_map(a, im.height * 0.016, 1.9)
    out = _apply_light(im, lm, dark=0.55, bright=0.16, steps=3, ambient=0.10)
    return lk_outline(out, max(1, im.height * 0.0045), (22, 20, 34))


def lk_neon(im, col=None):
    a = im.getchannel("A")
    rgb = im.convert("RGB")
    if col:
        cc = col
    else:
        m = ImageChops.multiply(rgb, Image.merge("RGB", (a, a, a))).resize((1, 1), Image.BOX).getpixel((0, 0))
        am = max(1, a.resize((1, 1), Image.BOX).getpixel(0))
        cc = tuple(max(120, min(255, int(v * 255.0 / am * 1.0) + 90)) for v in m)
    edge = ImageChops.subtract(a, _erode(a, max(1, int(im.height * 0.004))))
    edge = _dilate(edge, 1)
    glow = edge.filter(ImageFilter.GaussianBlur(max(2, im.height * 0.012)))
    base = _solid(im.size, (10, 12, 26), a.point(lambda v: int(v * 0.9)))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(_solid(im.size, cc, glow.point(lambda v: min(255, int(v * 1.6)))))
    out.alpha_composite(base)
    out.alpha_composite(_solid(im.size, tuple(min(255, c + 70) for c in cc), edge))
    return out


def lk_noir(im, keep_red=True):
    a = im.getchannel("A")
    rgb = im.convert("RGB")
    g = ImageOps.autocontrast(ImageOps.grayscale(rgb), cutoff=2).point(lambda v: int(255 * (v / 255.0) ** 1.25))
    gray = Image.merge("RGB", (g, g, g))
    if keep_red:
        r, gg, b = rgb.split()
        red = ImageChops.subtract(r, ImageChops.lighter(gg, b)).point(lambda v: 255 if v > 55 else 0).filter(ImageFilter.GaussianBlur(1))
        gray = Image.composite(rgb, gray, red)
    out = gray.convert("RGBA")
    out.putalpha(a)
    return lk_outline(out, max(1, im.height * 0.003), (8, 8, 10))


def lk_pixel(im, cell=None):
    h = im.height
    c = cell or max(3, int(h / 70))
    sw, sh = max(2, im.width // c), max(2, im.height // c)
    small = im.resize((sw, sh), Image.BOX)
    a = small.getchannel("A").point(lambda v: 255 if v > 110 else 0)
    rgb = ImageOps.posterize(small.convert("RGB"), 4)
    rgb = rgb.convert("P", palette=Image.ADAPTIVE, colors=20).convert("RGB")
    sm = rgb.convert("RGBA")
    sm.putalpha(a)
    ol = _solid((sw, sh), (20, 18, 30), _dilate(a, 1))
    ol.alpha_composite(sm)
    return ol.resize(im.size, Image.NEAREST)


def lk_paper(im):
    """Бумажная аппликация: белая кромка, небольшая тень, плоский цвет."""
    a = im.getchannel("A")
    n = max(2, int(im.height * 0.008))
    ring = _dilate(a, n)
    sh = ring.filter(ImageFilter.GaussianBlur(n * 1.4)).point(lambda v: int(v * 0.55))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(ImageChops.offset(_solid(im.size, (30, 20, 10), sh), n, int(n * 1.6)))
    out.alpha_composite(_solid(im.size, (250, 246, 236), ring))
    flat = ImageOps.posterize(im.convert("RGB"), 5).convert("RGBA")
    flat.putalpha(a)
    out.alpha_composite(flat)
    return out


def lk_sketch(im):
    """Карандашный скетч: светлая заливка и тёмные штрихи по краям деталей."""
    a = im.getchannel("A")
    g = ImageOps.grayscale(im.convert("RGB"))
    ed = g.filter(ImageFilter.FIND_EDGES).point(lambda v: min(255, v * 4))
    ed = ed.filter(ImageFilter.MaxFilter(3))
    tone = g.point(lambda v: int(205 + v * 0.18))
    out = ImageChops.multiply(tone, ed.point(lambda v: 255 - min(235, v))).convert("RGB")
    res = out.convert("RGBA")
    res.putalpha(a)
    return lk_outline(res, max(1, im.height * 0.0035), (50, 48, 56))


def lk_cartoon(im):
    """Мультяшка с чёрным толстым контуром."""
    return lk_outline(im, max(2, im.height * 0.007), (18, 14, 22))


def lk_glass(im):
    a = im.getchannel("A")
    lm = _light_map(a, im.height * 0.02, 2.0)
    out = _apply_light(im, lm, dark=0.35, bright=0.3, ambient=0.0, spec=0.7)
    out.putalpha(a.point(lambda v: int(v * 0.82)))
    return out


LOOK_FUNCS = {
    "flat": lambda im: im,
    "cartoon": lk_cartoon,
    "sticker": lk_sticker,
    "clay": lk_clay,
    "plastic": lk_plastic,
    "toon3d": lk_toon3d,
    "lowpoly": lambda im: lk_lowpoly(im),
    "cctv": lambda im: lk_lowpoly(im, ring=(222, 70, 80)),
    "neon": lk_neon,
    "noir": lk_noir,
    "pixel": lk_pixel,
    "paper": lk_paper,
    "sketch": lk_sketch,
    "glass": lk_glass,
}
LOOK_LABELS = {"flat": "Плоский", "cartoon": "Мультяшный контур", "sticker": "Наклейка", "clay": "3D пластилин", "plastic": "3D глянец",
               "toon3d": "3D мульт-кукла", "lowpoly": "3D low-poly", "cctv": "Low-poly с красным контуром", "neon": "Неон", "noir": "Нуар",
               "pixel": "Пиксель-арт", "paper": "Бумажная аппликация", "sketch": "Карандашный скетч", "glass": "Стекло"}


def apply_look(im, look):
    fn = LOOK_FUNCS.get(look)
    if fn is None or look == "flat":
        return im
    try:
        return fn(im)
    except Exception:
        return im


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 2. НОВЫЕ ГЕРОИ. Те же позы, руки-ноги и рот под озвучку, что у старых рисовок.
# =====================================================================================================
_hood_fig = _draw_figure_v3        # исходная рисовка по умолчанию (чёрная голова, худи)


def _skel(d, o, u, pose, shot, P):
    """Общий каркас героя: ноги, руки, туловище, голова. P — набор функций рисовки частей."""
    cx, cy = o
    body_y = cy + 1.15 * u
    if shot == "full":
        for p0, p1, sgn in _legs_xy(cx, cy + 4.5 * u, u, pose, P.get("spread", 0.5), 5.2):
            P["leg"](d, p0, p1, sgn)
    arms = _arms_xy(cx, body_y, u, pose, P.get("sx", 1.3), 0.55)
    down = [pose["la"][0] < 60, pose["ra"][0] < 60]
    if shot != "close":
        for i in (0, 1):
            if down[i]:
                P["arm"](d, arms[i], i)
    P["torso"](d, cx, cy, body_y)
    for i in (0, 1):
        if shot == "close":
            if not down[i] and arms[i][2][1] < cy + 5.2 * u:
                P["arm"](d, arms[i], i)
        elif not down[i]:
            P["arm"](d, arms[i], i)
    P["head"](d, cx, cy)


def _hand(d, h_, r_, col, ol=None, ow=1):
    d.ellipse((h_[0] - r_, h_[1] - r_, h_[0] + r_, h_[1] + r_), fill=col, outline=ol, width=int(ow) if ol else 0)


def _blush(d, cx, cy, u, skin, k=1.0):
    pc = mix(skin, (236, 92, 112), 0.55)
    for sgn in (-1, 1):
        d.ellipse((cx + sgn * 0.58 * u - 0.24 * u, cy + 0.3 * u, cx + sgn * 0.58 * u + 0.24 * u, cy + 0.66 * u), fill=pc)


def _fig_selfie(d, k, o, u, color, rim, face, pose, shot):
    """Вектор-селфи как в ролике про маму: румянец, ушки, чёлка, красная худи со шнурками."""
    cx, cy = o
    skin = tuple(face.get("skin") or SKINS["тёплая"])
    hair = (46, 32, 30)
    hood = color
    dk = shade(hood, 0.62)
    ow = max(1, int(0.05 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.62 * u, (44, 50, 78))
        d.ellipse((p1[0] - 0.55 * u + sgn * 0.15 * u, p1[1] - 0.2 * u, p1[0] + 0.55 * u + sgn * 0.15 * u, p1[1] + 0.34 * u), fill=(238, 238, 240), outline=(70, 70, 84), width=ow)

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_], 0.74 * u, hood)
        thick_line(d, [e_, h_], 0.64 * u, hood)
        d.line([s_, e_], fill=dk, width=max(1, int(0.05 * u)))
        _hand(d, h_, 0.3 * u, skin, shade(skin, 0.7), ow)

    def torso(d, cx, cy, by):
        d.polygon([(cx - 1.6 * u, by + 0.05 * u), (cx + 1.6 * u, by + 0.05 * u), (cx + 1.38 * u, cy + 4.78 * u), (cx - 1.38 * u, cy + 4.78 * u)], fill=hood, outline=dk)
        d.rounded_rectangle((cx - 0.95 * u, by - 0.28 * u, cx + 0.95 * u, by + 0.62 * u), radius=0.4 * u, fill=shade(hood, 0.78))
        d.polygon([(cx - 0.5 * u, by - 0.1 * u), (cx + 0.5 * u, by - 0.1 * u), (cx, by + 0.85 * u)], fill=shade(skin, 0.88))
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.3 * u, by + 0.45 * u), (cx + sgn * 0.34 * u, by + 1.45 * u)], fill=(244, 244, 246), width=max(2, int(0.1 * u)))
            d.ellipse((cx + sgn * 0.34 * u - 0.07 * u, by + 1.42 * u, cx + sgn * 0.34 * u + 0.07 * u, by + 1.6 * u), fill=(244, 244, 246))
        d.rounded_rectangle((cx - 0.9 * u, cy + 3.3 * u, cx + 0.9 * u, cy + 4.1 * u), radius=0.25 * u, outline=dk, width=ow)

    def head(d, cx, cy):
        rx, ry = 0.92 * u, 1.1 * u
        d.rectangle((cx - 0.3 * u, cy + 0.7 * u, cx + 0.3 * u, cy + 1.3 * u), fill=shade(skin, 0.9))
        for sgn in (-1, 1):
            d.ellipse((cx + sgn * rx - 0.2 * u, cy - 0.15 * u, cx + sgn * rx + 0.2 * u, cy + 0.4 * u), fill=shade(skin, 0.95))
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=skin)
        d.pieslice((cx - rx * 1.05, cy - ry * 1.06, cx + rx * 1.05, cy + ry * 0.6), 180, 360, fill=hair)
        for i in range(7):
            xx = cx - rx * 0.95 + i * rx * 0.3
            hh = (0.5 if i % 2 else 0.78) * u
            d.polygon([(xx - 0.16 * u, cy - ry * 0.85), (xx + 0.16 * u, cy - ry * 0.85), (xx + 0.03 * u * (i - 3), cy - ry - hh * 0.55)], fill=hair)
        _blush(d, cx, cy, u, skin)
        draw_face(d, k, cx, cy + 0.12 * u, u * 0.84, face, fg=(40, 28, 30), bg=(40, 28, 30), balls=True)
        d.line([(cx, cy + 0.15 * u), (cx - 0.08 * u, cy + 0.38 * u), (cx + 0.06 * u, cy + 0.4 * u)], fill=shade(skin, 0.7), width=max(1, int(0.045 * u)))
        for sgn in (-1, 1):
            for j in range(2):
                d.ellipse((cx + sgn * (0.5 + j * 0.16) * u, cy + 0.34 * u + j * 0.1 * u, cx + sgn * (0.5 + j * 0.16) * u + 0.045 * u, cy + 0.34 * u + j * 0.1 * u + 0.045 * u), fill=shade(skin, 0.8))

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head, sx=1.35))


def _fig_ghost(d, k, o, u, color, rim, face, pose, shot):
    """Тёмный силуэт с горящими глазами (хоррор, как в ночном такси)."""
    cx, cy = o
    sil = (14, 16, 24)
    edge = (46, 52, 70)
    ow = max(1, int(0.05 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.62 * u, sil)

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_], 0.7 * u, sil)
        thick_line(d, [e_, h_], 0.6 * u, sil)
        _hand(d, h_, 0.3 * u, sil)

    def torso(d, cx, cy, by):
        d.polygon([(cx - 1.6 * u, by + 0.05 * u), (cx + 1.6 * u, by + 0.05 * u), (cx + 1.3 * u, cy + 4.78 * u), (cx - 1.3 * u, cy + 4.78 * u)], fill=sil, outline=edge)
        d.rectangle((cx - 0.3 * u, cy + 0.8 * u, cx + 0.3 * u, by + 0.2 * u), fill=sil)

    def head(d, cx, cy):
        d.ellipse((cx - 1.0 * u, cy - 1.05 * u, cx + 1.0 * u, cy + 1.05 * u), fill=sil, outline=edge, width=ow)
        sc = face.get("expr") in ("scared", "shocked", "surprised")
        ew, eh = (0.2, 0.26) if sc else (0.15, 0.2)
        for sgn in (-1, 1):
            ex_, ey_ = cx + sgn * 0.38 * u, cy - 0.02 * u
            d.ellipse((ex_ - ew * 2.1 * u, ey_ - eh * 2.1 * u, ex_ + ew * 2.1 * u, ey_ + eh * 2.1 * u), fill=(34, 44, 66))
            if face.get("blink"):
                d.rectangle((ex_ - ew * u, ey_ - 0.03 * u, ex_ + ew * u, ey_ + 0.03 * u), fill=(250, 250, 255))
            else:
                d.ellipse((ex_ - ew * u, ey_ - eh * u, ex_ + ew * u, ey_ + eh * u), fill=(252, 252, 255))
        ml = face.get("mouth", 0)
        if ml > 0:
            d.ellipse((cx - 0.26 * u, cy + 0.42 * u, cx + 0.26 * u, cy + (0.5 + 0.18 * ml) * u), fill=(240, 240, 248))

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head))


def _fig_bug(d, k, o, u, color, rim, face, pose, shot):
    """Жук/муравей-наклейка: большие глаза, усики, румяные щёки, шарфик цвета героя."""
    cx, cy = o
    body = (186, 88, 46)
    bd = (86, 40, 28)
    belly = (238, 168, 112)
    ow = max(1, int(0.06 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.5 * u, shade(body, 0.8))
        d.ellipse((p1[0] - 0.5 * u + sgn * 0.12 * u, p1[1] - 0.2 * u, p1[0] + 0.5 * u + sgn * 0.12 * u, p1[1] + 0.3 * u), fill=bd)

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_, h_], 0.46 * u, body)
        _hand(d, h_, 0.26 * u, shade(body, 0.8), bd, ow)

    def torso(d, cx, cy, by):
        d.ellipse((cx - 1.55 * u, by + 0.2 * u, cx + 1.55 * u, cy + 4.85 * u), fill=body, outline=bd, width=int(ow * 1.4))
        d.ellipse((cx - 0.95 * u, by + 1.1 * u, cx + 0.95 * u, cy + 4.5 * u), fill=belly)
        for yy in (2.7, 3.3, 3.9):
            d.arc((cx - 0.95 * u, cy + (yy - 0.5) * u, cx + 0.95 * u, cy + (yy + 0.5) * u), 20, 160, fill=shade(belly, 0.8), width=ow)
        sc = tuple(color)
        d.rounded_rectangle((cx - 0.85 * u, cy + 1.0 * u, cx + 0.85 * u, cy + 1.62 * u), radius=0.3 * u, fill=sc, outline=shade(sc, 0.6), width=ow)

    def head(d, cx, cy):
        R = 1.12 * u
        for sgn in (-1, 1):
            tip = (cx + sgn * 1.3 * u, cy - 1.55 * u)
            d.line([(cx + sgn * 0.4 * u, cy - 0.9 * u), (cx + sgn * 0.9 * u, cy - 1.7 * u), tip], fill=bd, width=max(2, int(0.1 * u)), joint="curve")
            d.ellipse((tip[0] - 0.14 * u, tip[1] - 0.14 * u, tip[0] + 0.14 * u, tip[1] + 0.14 * u), fill=bd)
        d.ellipse((cx - R, cy - R * 0.95, cx + R, cy + R * 0.98), fill=body, outline=bd, width=int(ow * 1.4))
        for sgn in (-1, 1):
            d.ellipse((cx + sgn * 0.55 * u - 0.24 * u, cy + 0.38 * u, cx + sgn * 0.55 * u + 0.24 * u, cy + 0.7 * u), fill=(228, 120, 96))
        draw_face(d, k, cx, cy, u * 0.95, face, fg=(30, 20, 20), bg=(30, 20, 20), balls=True)

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head, sx=1.15))


def _fig_zombie(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    skin = (140, 182, 104)
    sd = shade(skin, 0.66)
    cloth = shade(color, 0.7)
    ow = max(1, int(0.055 * u))
    pants = (58, 62, 82)

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.64 * u, pants)
        d.polygon([(p1[0] - 0.4 * u, p1[1] - 0.4 * u), (p1[0] - 0.1 * u, p1[1] - 0.15 * u), (p1[0] + 0.15 * u, p1[1] - 0.45 * u), (p1[0] + 0.4 * u, p1[1] - 0.1 * u), (p1[0] + 0.4 * u, p1[1] + 0.05 * u), (p1[0] - 0.4 * u, p1[1] + 0.05 * u)], fill=shade(skin, 0.9))
        d.ellipse((p1[0] - 0.5 * u + sgn * 0.14 * u, p1[1] - 0.05 * u, p1[0] + 0.5 * u + sgn * 0.14 * u, p1[1] + 0.34 * u), fill=(60, 46, 40))

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_], 0.7 * u, cloth)
        thick_line(d, [e_, h_], 0.5 * u, skin)
        _hand(d, h_, 0.3 * u, skin, sd, ow)

    def torso(d, cx, cy, by):
        d.polygon([(cx - 1.55 * u, by + 0.1 * u), (cx + 1.55 * u, by + 0.1 * u), (cx + 1.25 * u, cy + 4.78 * u), (cx - 1.25 * u, cy + 4.78 * u)], fill=cloth, outline=shade(cloth, 0.6))
        zz = [(cx - 1.25 * u, cy + 3.7 * u), (cx - 0.8 * u, cy + 4.1 * u), (cx - 0.4 * u, cy + 3.75 * u), (cx, cy + 4.2 * u), (cx + 0.45 * u, cy + 3.8 * u), (cx + 0.9 * u, cy + 4.15 * u), (cx + 1.25 * u, cy + 3.7 * u)]
        d.polygon(zz + [(cx + 1.25 * u, cy + 4.78 * u), (cx - 1.25 * u, cy + 4.78 * u)], fill=skin)
        d.line([(cx - 0.3 * u, by + 0.5 * u), (cx + 0.4 * u, by + 1.4 * u)], fill=(120, 40, 44), width=max(2, int(0.1 * u)))
        d.rectangle((cx - 0.3 * u, cy + 0.8 * u, cx + 0.3 * u, by + 0.2 * u), fill=shade(skin, 0.9))

    def head(d, cx, cy):
        rx, ry = 0.98 * u, 1.08 * u
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=skin, outline=sd, width=ow)
        d.pieslice((cx - rx * 1.04, cy - ry * 1.06, cx + rx * 0.4, cy - ry * 0.1), 180, 360, fill=(52, 66, 46))
        for sgn in (-1, 1):
            d.ellipse((cx + sgn * 0.42 * u - 0.3 * u, cy - 0.28 * u, cx + sgn * 0.42 * u + 0.3 * u, cy + 0.3 * u), fill=(70, 96, 72))
        draw_face(d, k, cx, cy, u * 0.9, face, fg=(40, 20, 20), bg=(40, 20, 20), balls=True)
        d.line([(cx - 0.65 * u, cy - 0.7 * u), (cx - 0.15 * u, cy - 0.45 * u)], fill=(100, 40, 44), width=max(1, int(0.07 * u)))
        for t_ in range(3):
            xx = cx - 0.55 * u + t_ * 0.17 * u
            d.line([(xx, cy - 0.78 * u + t_ * 0.08 * u), (xx + 0.02 * u, cy - 0.5 * u + t_ * 0.08 * u)], fill=(100, 40, 44), width=max(1, int(0.045 * u)))
        d.rectangle((cx + 0.15 * u, cy + 0.56 * u, cx + 0.3 * u, cy + 0.74 * u), fill=(236, 232, 200))

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head))


def _fig_robot(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    steel = (176, 186, 202)
    sd = shade(steel, 0.58)
    ow = max(1, int(0.055 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.62 * u, steel)
        d.ellipse((p1[0] - 0.32 * u, p0[1] + (p1[1] - p0[1]) * 0.5 - 0.3 * u, p1[0] + 0.32 * u, p0[1] + (p1[1] - p0[1]) * 0.5 + 0.3 * u), fill=sd)
        d.rounded_rectangle((p1[0] - 0.55 * u + sgn * 0.12 * u, p1[1] - 0.2 * u, p1[0] + 0.55 * u + sgn * 0.12 * u, p1[1] + 0.32 * u), radius=0.15 * u, fill=sd)

    def arm(d, p, i):
        s_, e_, h_ = p
        d.ellipse((s_[0] - 0.4 * u, s_[1] - 0.4 * u, s_[0] + 0.4 * u, s_[1] + 0.4 * u), fill=sd)
        thick_line(d, [s_, e_, h_], 0.5 * u, steel)
        d.ellipse((e_[0] - 0.26 * u, e_[1] - 0.26 * u, e_[0] + 0.26 * u, e_[1] + 0.26 * u), fill=sd)
        d.rounded_rectangle((h_[0] - 0.3 * u, h_[1] - 0.3 * u, h_[0] + 0.3 * u, h_[1] + 0.3 * u), radius=0.1 * u, fill=sd)

    def torso(d, cx, cy, by):
        d.rounded_rectangle((cx - 1.5 * u, by + 0.15 * u, cx + 1.5 * u, cy + 4.8 * u), radius=0.35 * u, fill=steel, outline=sd, width=ow)
        d.rounded_rectangle((cx - 0.9 * u, by + 0.7 * u, cx + 0.9 * u, by + 1.9 * u), radius=0.2 * u, fill=(40, 52, 76), outline=sd, width=ow)
        for j in range(3):
            c = ((90, 240, 160), (255, 214, 80), (255, 100, 100))[j]
            d.ellipse((cx - 0.6 * u + j * 0.52 * u, by + 1.0 * u, cx - 0.36 * u + j * 0.52 * u, by + 1.24 * u), fill=c)
        sc = tuple(color)
        d.rectangle((cx - 1.5 * u, cy + 3.7 * u, cx + 1.5 * u, cy + 4.1 * u), fill=sc)
        d.rectangle((cx - 0.3 * u, cy + 0.8 * u, cx + 0.3 * u, by + 0.3 * u), fill=sd)

    def head(d, cx, cy):
        d.line([(cx, cy - 1.0 * u), (cx, cy - 1.55 * u)], fill=sd, width=max(2, int(0.08 * u)))
        d.ellipse((cx - 0.17 * u, cy - 1.75 * u, cx + 0.17 * u, cy - 1.42 * u), fill=(255, 90, 90))
        d.rounded_rectangle((cx - 1.08 * u, cy - 1.0 * u, cx + 1.08 * u, cy + 1.0 * u), radius=0.45 * u, fill=steel, outline=sd, width=ow)
        d.rounded_rectangle((cx - 0.84 * u, cy - 0.6 * u, cx + 0.84 * u, cy + 0.72 * u), radius=0.3 * u, fill=(24, 32, 52))
        lit = (110, 236, 255)
        ml = face.get("mouth", 0)
        for sgn in (-1, 1):
            ex_, ey_ = cx + sgn * 0.4 * u, cy - 0.14 * u
            if face.get("blink"):
                d.rectangle((ex_ - 0.22 * u, ey_ - 0.03 * u, ex_ + 0.22 * u, ey_ + 0.04 * u), fill=lit)
            else:
                hh = 0.26 * u if face.get("expr") in ("shocked", "surprised", "scared") else 0.17 * u
                d.rounded_rectangle((ex_ - 0.2 * u, ey_ - hh, ex_ + 0.2 * u, ey_ + hh), radius=0.07 * u, fill=lit)
        d.rounded_rectangle((cx - 0.4 * u, cy + 0.34 * u, cx + 0.4 * u, cy + (0.4 + 0.1 * ml) * u + 0.06 * u), radius=0.05 * u, fill=lit)

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head))


def _fig_skeleton(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    bone = (240, 236, 220)
    bd = (84, 78, 70)
    ow = max(1, int(0.05 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.3 * u, bone)
        d.ellipse((p1[0] - 0.42 * u + sgn * 0.14 * u, p1[1] - 0.14 * u, p1[0] + 0.42 * u + sgn * 0.14 * u, p1[1] + 0.26 * u), fill=bone, outline=bd, width=ow)

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_, h_], 0.28 * u, bone)
        _hand(d, e_, 0.17 * u, bone)
        _hand(d, h_, 0.22 * u, bone, bd, ow)

    def torso(d, cx, cy, by):
        d.line([(cx, by - 0.1 * u), (cx, cy + 4.6 * u)], fill=bone, width=max(2, int(0.2 * u)))
        for j in range(5):
            yy = by + (0.35 + j * 0.5) * u
            w = (1.25 - j * 0.1) * u
            d.arc((cx - w, yy - 0.55 * u, cx + w, yy + 0.55 * u), 0, 180, fill=bone, width=max(2, int(0.17 * u)))
        d.ellipse((cx - 0.95 * u, cy + 4.0 * u, cx + 0.95 * u, cy + 4.85 * u), fill=bone, outline=bd, width=ow)
        d.rectangle((cx - 0.15 * u, cy + 0.9 * u, cx + 0.15 * u, by + 0.2 * u), fill=bone)

    def head(d, cx, cy):
        d.ellipse((cx - 0.98 * u, cy - 1.05 * u, cx + 0.98 * u, cy + 0.82 * u), fill=bone, outline=bd, width=ow)
        d.rounded_rectangle((cx - 0.62 * u, cy + 0.45 * u, cx + 0.62 * u, cy + 1.08 * u), radius=0.2 * u, fill=bone, outline=bd, width=ow)
        for sgn in (-1, 1):
            d.ellipse((cx + sgn * 0.4 * u - 0.3 * u, cy - 0.35 * u, cx + sgn * 0.4 * u + 0.3 * u, cy + 0.25 * u), fill=(24, 22, 26))
            if not face.get("blink"):
                ex_, ey_ = cx + sgn * 0.4 * u + face.get("look", (0, 0))[0] * 0.06 * u, cy - 0.05 * u
                d.ellipse((ex_ - 0.07 * u, ey_ - 0.07 * u, ex_ + 0.07 * u, ey_ + 0.07 * u), fill=(255, 255, 255))
        d.polygon([(cx, cy + 0.12 * u), (cx - 0.12 * u, cy + 0.4 * u), (cx + 0.12 * u, cy + 0.4 * u)], fill=(40, 36, 40))
        ml = face.get("mouth", 0)
        for j in range(5):
            xx = cx - 0.5 * u + j * 0.25 * u
            d.line([(xx, cy + 0.58 * u + ml * 0.05 * u), (xx, cy + 1.0 * u + ml * 0.12 * u)], fill=bd, width=max(1, int(0.04 * u)))

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head))


def _fig_alien(d, k, o, u, color, rim, face, pose, shot):
    cx, cy = o
    sk = (118, 206, 142)
    sd = shade(sk, 0.62)
    suit = shade(color, 0.7)
    ow = max(1, int(0.05 * u))

    def leg(d, p0, p1, sgn):
        thick_line(d, [p0, p1], 0.5 * u, suit)
        d.ellipse((p1[0] - 0.45 * u + sgn * 0.12 * u, p1[1] - 0.16 * u, p1[0] + 0.45 * u + sgn * 0.12 * u, p1[1] + 0.3 * u), fill=sd)

    def arm(d, p, i):
        s_, e_, h_ = p
        thick_line(d, [s_, e_, h_], 0.4 * u, sk)
        _hand(d, h_, 0.24 * u, sk, sd, ow)

    def torso(d, cx, cy, by):
        d.polygon([(cx - 1.3 * u, by + 0.15 * u), (cx + 1.3 * u, by + 0.15 * u), (cx + 1.1 * u, cy + 4.78 * u), (cx - 1.1 * u, cy + 4.78 * u)], fill=suit, outline=shade(suit, 0.6))
        d.rectangle((cx - 0.2 * u, cy + 0.9 * u, cx + 0.2 * u, by + 0.3 * u), fill=sk)
        d.ellipse((cx - 0.4 * u, by + 0.7 * u, cx + 0.4 * u, by + 1.5 * u), outline=(255, 255, 255), width=ow)

    def head(d, cx, cy):
        rx, ry = 1.0 * u, 1.22 * u
        d.line([(cx - 0.3 * u, cy - ry * 0.9), (cx - 0.55 * u, cy - ry - 0.55 * u)], fill=sd, width=max(2, int(0.07 * u)))
        d.ellipse((cx - 0.7 * u, cy - ry - 0.75 * u, cx - 0.4 * u, cy - ry - 0.45 * u), fill=(255, 220, 90))
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry * 0.92), fill=sk, outline=sd, width=ow)
        for sgn in (-1, 1):
            ex_, ey_ = cx + sgn * 0.48 * u, cy - 0.02 * u
            d.polygon([(ex_ - sgn * 0.4 * u, ey_ - 0.12 * u), (ex_ + sgn * 0.4 * u, ey_ - 0.32 * u), (ex_ + sgn * 0.34 * u, ey_ + 0.34 * u), (ex_ - sgn * 0.25 * u, ey_ + 0.46 * u)], fill=(16, 20, 28))
            if not face.get("blink"):
                d.ellipse((ex_ - 0.12 * u, ey_ - 0.2 * u, ex_ + 0.02 * u, ey_ - 0.06 * u), fill=(255, 255, 255))
        ml = face.get("mouth", 0)
        d.ellipse((cx - 0.14 * u, cy + 0.55 * u, cx + 0.14 * u, cy + (0.62 + 0.09 * ml) * u), fill=sd)

    _skel(d, o, u, pose, shot, dict(leg=leg, arm=arm, torso=torso, head=head))


# ---- реестр: ключ -> (подпись, база (None = худи), лук)
PACK_CHARS = {
    # из роликов
    "selfie":   ("Вектор-селфи: румянец, худи (как ролик про маму)", "selfie", None),
    "ghost":    ("Тёмный силуэт с горящими глазами (хоррор)", "ghost", None),
    "sticker":  ("Мультяшка-наклейка с белой кромкой", "bighead", "sticker"),
    "bug":      ("Жук / муравей-наклейка (подземный мультфильм)", "bug", "sticker"),
    "bugflat":  ("Жук / муравей без наклейки", "bug", None),
    "lowpoly":  ("3D low-poly (бар, камера наблюдения)", "flat", "lowpoly"),
    "cctv":     ("3D low-poly с красным контуром (камера)", "flat", "cctv"),
    # другие 2D
    "cartoon":  ("2D мультяшка с чёрным контуром", "flat", "cartoon"),
    "paper":    ("2D бумажная аппликация", "bighead", "paper"),
    "sketch":   ("2D карандашный скетч", "flat", "sketch"),
    "pixel":    ("2D пиксель-арт", "bighead", "pixel"),
    "neon":     ("2D неон на тёмном", "stick", "neon"),
    "noir":     ("2D нуар: серый и красный", "flat", "noir"),
    "inkstick": ("2D палочный с контуром", "stick", "cartoon"),
    # 3D
    "clay":     ("3D пластилин", "bighead", "clay"),
    "claycar":  ("3D пластилин: худи", None, "clay"),
    "toon3d":   ("3D мульт-кукла (cel-shade)", "flat", "toon3d"),
    "plastic":  ("3D глянцевая игрушка", "bighead", "plastic"),
    "toyblock": ("3D игрушка из кубиков", "blocky", "plastic"),
    "glass":    ("3D стеклянный (глянец)", "bighead", "glass"),
    # монстры и фантастика (во всех лучших стилях)
    "zombie":   ("Зомби", "zombie", None),
    "zombie3d": ("Зомби 3D пластилин", "zombie", "clay"),
    "zombielp": ("Зомби low-poly", "zombie", "lowpoly"),
    "zombiepx": ("Зомби пиксель-арт", "zombie", "pixel"),
    "robot":    ("Робот", "robot", None),
    "robot3d":  ("Робот 3D глянец", "robot", "plastic"),
    "skeleton": ("Скелет", "skeleton", None),
    "skel3d":   ("Скелет 3D пластилин", "skeleton", "clay"),
    "alien":    ("Пришелец", "alien", None),
    "alien3d":  ("Пришелец 3D глянец", "alien", "plastic"),
}
_BASE_FN = {"selfie": _fig_selfie, "ghost": _fig_ghost, "bug": _fig_bug, "zombie": _fig_zombie, "robot": _fig_robot,
            "skeleton": _fig_skeleton, "alien": _fig_alien}


def _mk_hood(d, k, o, u, color, rim, face, pose, shot):
    _hood_fig(d, k, o, u, color, rim, face, dict(pose), shot)


def _base_fn(name):
    if name is None:
        return _mk_hood
    return _BASE_FN.get(name) or STYLE_FUNCS.get(name)


for _k, (_lab, _base, _lk) in PACK_CHARS.items():
    _fn = _base_fn(_base)
    if _fn is not None:
        STYLE_FUNCS[_k] = _fn
        CHAR_STYLES[_k] = _lab

_get_figure_v5 = get_figure
_LKOFF = {}


def get_figure(shot, W, H, color, rim, face, pose, flip):
    st = face.get("style")
    spec = PACK_CHARS.get(st)
    im, off = _get_figure_v5(shot, W, H, color, rim, face, pose, flip)
    if not spec or not spec[2]:
        return im, off
    u = int(SHOT_CFG[shot]["u"] * H)
    key = ("lk", spec[2], st, shot, u, color, rim, flip, face["expr"], bool(face.get("blink")), face.get("mouth", 0), face.get("look", (0, 0)),
           face.get("tear"), bool(face.get("sweat")), pose["la"], pose["ra"], pose.get("leg", (0, 0)), face.get("hat"), face.get("acc"),
           tuple(face.get("skin") or ()), bool(face.get("brows")))
    got = SPRITES.get(key)
    if got is None:
        got = apply_look(im, spec[2])
        SPRITES.put(key, got)
    return got, off


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 3. НОВЫЕ ФОНЫ (локации): такси ночью, подземелье муравьёв, бар, вид сверху, закат над городом, степь и др.
# =====================================================================================================
BGS_NEW = ["taxi", "underground", "meadow", "bar", "topdown", "dusk", "hospital", "forest", "desert", "mountain", "cave", "castle",
           "battlefield", "graveyard", "apocalypse", "office", "subway", "stadium", "farm", "jungle", "arctic", "reef", "steppe", "aul",
           "cityday", "highway", "basement", "neoncity", "bunker", "snowvillage"]
BGS += [b for b in BGS_NEW if b not in BGS]


def _g(W, H, stops):
    """Вертикальный градиент по нескольким остановкам [(0..1, (r,g,b)), ...]."""
    col = Image.new("RGB", (1, 256))
    px = col.load()
    for y in range(256):
        f = y / 255.0
        for i in range(len(stops) - 1):
            a, b = stops[i], stops[i + 1]
            if a[0] <= f <= b[0]:
                t = (f - a[0]) / max(1e-6, b[0] - a[0])
                px[0, y] = tuple(int(a[1][j] + (b[1][j] - a[1][j]) * t) for j in range(3))
                break
        else:
            px[0, y] = stops[-1][1]
    return col.resize((W, H), Image.BILINEAR)


def _glow(im, cx, cy, r, col, a=1.0):
    W, H = im.size
    m = Image.radial_gradient("L").resize((max(2, int(r * 2)), max(2, int(r * 2))), Image.BILINEAR).point(lambda v: int(max(0.0, 255 - v * 1.4143) * a))
    lay = Image.new("RGB", m.size, col)
    im.paste(lay, (int(cx - r), int(cy - r)), m)


def _ridge(im, base, amp, col, rnd, freq=1.0, step=14, rough=0.5):
    W, H = im.size
    d = ImageDraw.Draw(im)
    pts = [(0, H)]
    ph = [rnd.uniform(0, 6.28) for _ in range(4)]
    x = 0
    while x <= W + step:
        y = base
        for i, f in enumerate((1.0, 2.3, 4.7, 9.1)):
            y += math.sin(x / W * 6.28 * f * freq + ph[i]) * amp * (rough ** i)
        pts.append((x, y))
        x += step
    pts.append((W, H))
    d.polygon(pts, fill=col)


def _blds(im, base, wmin, wmax, hmin, hmax, col, rnd, win=None, wprob=0.35, roof=False):
    W, H = im.size
    d = ImageDraw.Draw(im)
    x = -wmin
    while x < W:
        w = rnd.randint(wmin, wmax)
        h = rnd.randint(hmin, hmax)
        d.rectangle((x, base - h, x + w, H), fill=col)
        if roof and rnd.random() < 0.4:
            d.polygon([(x, base - h), (x + w / 2, base - h - w * 0.35), (x + w, base - h)], fill=col)
        if win:
            ww, wh = max(3, w // 7), max(4, w // 6)
            for yy in range(int(base - h + wh), int(base - wh), wh * 2):
                for xx in range(int(x + ww), int(x + w - ww), ww * 2):
                    if rnd.random() < wprob:
                        d.rectangle((xx, yy, xx + ww, yy + wh), fill=win if not isinstance(win, list) else rnd.choice(win))
        x += w + rnd.randint(0, wmin // 3)


def _pines(im, base, size, col, rnd, gap=0.7):
    W, H = im.size
    d = ImageDraw.Draw(im)
    x = -size
    while x < W + size:
        s = size * rnd.uniform(0.7, 1.3)
        for i in range(4):
            y0 = base - s * (1.9 - i * 0.42)
            d.polygon([(x, y0), (x - s * (0.35 + i * 0.12), y0 + s * 0.7), (x + s * (0.35 + i * 0.12), y0 + s * 0.7)], fill=col)
        d.rectangle((x - s * 0.06, base - s * 0.2, x + s * 0.06, H), fill=col)
        x += s * gap * rnd.uniform(0.6, 1.4)


def _noise_tex(im, amt=10, seed=3):
    W, H = im.size
    nz = Image.effect_noise((W // 3 + 1, H // 3 + 1), 64).resize((W, H), Image.BILINEAR)
    nz = nz.point(lambda v: int(255 - amt + (v - 128) * amt / 128.0 if v > 0 else 255))
    return ImageChops.multiply(im, Image.merge("RGB", (nz, nz, nz)))


def _vig(im, k=0.55):
    W, H = im.size
    m = Image.radial_gradient("L").resize((W, H), Image.BILINEAR).point(lambda v: int(255 - max(0, v - 120) * k))
    return ImageChops.multiply(im, Image.merge("RGB", (m, m, m)))


def _stars_dots(im, rnd, n, ymax, col=(255, 255, 255)):
    W, H = im.size
    d = ImageDraw.Draw(im)
    for _ in range(n):
        x, y, r = rnd.random() * W, rnd.random() * H * ymax, rnd.choice((1, 1, 2))
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)


def _bg_taxi(W, H, rnd):
    im = _g(W, H, [(0, (6, 10, 26)), (0.48, (14, 22, 54)), (0.5, (8, 12, 30)), (1, (4, 6, 16))])
    d = ImageDraw.Draw(im)
    hy = int(H * 0.46)
    _stars_dots(im, rnd, 60, 0.4)
    _glow(im, W * 0.78, H * 0.12, W * 0.28, (70, 84, 140), 0.6)
    d.ellipse((W * 0.78 - 26, H * 0.12 - 26, W * 0.78 + 26, H * 0.12 + 26), fill=(238, 240, 255))
    _ridge(im, hy - 4, H * 0.012, (8, 12, 26), rnd, 1.4)
    d.polygon([(W * 0.47, hy), (W * 0.53, hy), (W * 1.12, H), (-W * 0.12, H)], fill=(18, 22, 38))
    for i in range(12):
        t0, t1 = (i / 12.0) ** 2, ((i + 0.45) / 12.0) ** 2
        y0, y1 = hy + (H - hy) * t0, hy + (H - hy) * t1
        w0, w1 = 1 + 7 * t0 * W / 540.0 * 2, 1 + 7 * t1 * W / 540.0 * 2
        d.polygon([(W / 2 - w0, y0), (W / 2 + w0, y0), (W / 2 + w1, y1), (W / 2 - w1, y1)], fill=(206, 190, 120))
    for side in (-1, 1):
        for i in range(7):
            t = ((i + 1) / 8.0) ** 2
            y = hy + (H - hy) * t
            x = W / 2 + side * (W * 0.05 + W * 0.58 * t)
            hgt = H * 0.16 * t
            d.line([(x, y), (x, y - hgt)], fill=(10, 12, 24), width=max(1, int(2 + 5 * t)))
            _glow(im, x, y - hgt, W * (0.02 + 0.06 * t), (255, 200, 110), 0.6)
    d.polygon([(0, H * 0.84), (W, H * 0.84), (W, H), (0, H)], fill=(6, 8, 14))
    d.ellipse((W * 0.1, H * 0.82, W * 0.9, H * 1.2), outline=(18, 24, 40), width=int(W * 0.03))
    for cx_ in (0.3, 0.7):
        _glow(im, W * cx_, H * 0.9, W * 0.08, (40, 70, 90), 0.5)
    return im


def _bg_underground(W, H, rnd):
    im = _g(W, H, [(0, (112, 78, 56)), (0.5, (96, 64, 46)), (1, (58, 36, 28))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.5, H * 0.45, W * 0.75, (150, 108, 80), 0.55)
    for _ in range(int(W * H / 5200)):
        x, y = rnd.random() * W, rnd.random() * H
        r = rnd.uniform(3, 10) * W / 540.0
        c = rnd.randint(118, 170)
        d.ellipse((x - r, y - r * 0.8, x + r, y + r * 0.8), fill=(c, int(c * 0.86), int(c * 0.72)), outline=(70, 50, 40))
    for _ in range(6):
        x = rnd.random() * W
        pts = [(x, 0)]
        for j in range(5):
            pts.append((pts[-1][0] + rnd.uniform(-18, 18) * W / 540.0, pts[-1][1] + rnd.uniform(18, 46) * H / 960.0))
        d.line(pts, fill=(52, 34, 24), width=max(1, int(W * 0.004)), joint="curve")
    d.rectangle((0, H * 0.86, W, H), fill=(60, 40, 30))
    for _ in range(int(W / 14)):
        x = rnd.random() * W
        r = rnd.uniform(5, 14) * W / 540.0
        c = rnd.randint(110, 150)
        d.ellipse((x - r, H * 0.86 - r * 0.7, x + r, H * 0.86 + r * 0.7), fill=(c, int(c * 0.82), int(c * 0.66)), outline=(54, 38, 30))
    d.ellipse((W * 0.04, H * 0.5, W * 0.2, H * 0.6), fill=(20, 12, 10), outline=(70, 48, 36), width=3)
    return im


def _bg_meadow(W, H, rnd):
    im = _g(W, H, [(0, (120, 190, 236)), (0.55, (200, 232, 248)), (0.56, (118, 178, 70)), (1, (60, 120, 44))])
    d = ImageDraw.Draw(im)
    for _ in range(5):
        x, y, s = rnd.random() * W, rnd.random() * H * 0.3 + H * 0.05, rnd.uniform(0.6, 1.2) * W * 0.12
        for dx, dy, rr in ((0, 0, 1), (-0.9, 0.3, 0.7), (0.9, 0.25, 0.8), (0.3, -0.35, 0.7)):
            d.ellipse((x + dx * s - s * rr, y + dy * s - s * rr * 0.7, x + dx * s + s * rr, y + dy * s + s * rr * 0.7), fill=(252, 252, 255))
    _ridge(im, H * 0.55, H * 0.02, (96, 160, 64), rnd, 0.8)
    for _ in range(int(W / 3)):
        x = rnd.random() * W
        y = H * 0.56 + rnd.random() ** 0.6 * H * 0.44
        hgt = (y - H * 0.5) * 0.12
        g = rnd.randint(70, 150)
        d.line([(x, y), (x + rnd.uniform(-5, 5), y - hgt)], fill=(40 + g // 4, g + 40, 30), width=max(1, int(1 + (y - H * 0.5) / H * 4)))
    return im


def _bg_bar(W, H, rnd):
    im = _g(W, H, [(0, (14, 14, 20)), (0.5, (24, 22, 28)), (1, (10, 10, 14))])
    d = ImageDraw.Draw(im)
    d.rectangle((0, H * 0.18, W, H * 0.5), fill=(22, 20, 26))
    for r in range(3):
        y = H * (0.2 + r * 0.1)
        d.rectangle((W * 0.02, y + H * 0.065, W * 0.98, y + H * 0.075), fill=(70, 50, 36))
        x = W * 0.04
        while x < W * 0.96:
            bw, bh = rnd.randint(8, 16) * W / 540.0, rnd.randint(40, 62) * H / 960.0
            c = rnd.choice([(90, 150, 90), (160, 110, 60), (90, 110, 170), (190, 190, 150), (170, 70, 70)])
            d.rectangle((x, y + H * 0.065 - bh, x + bw, y + H * 0.065), fill=tuple(int(v * 0.55) for v in c))
            d.rectangle((x + bw * 0.3, y + H * 0.065 - bh - bh * 0.2, x + bw * 0.7, y + H * 0.065 - bh), fill=tuple(int(v * 0.55) for v in c))
            x += bw + rnd.randint(2, 8)
    d.polygon([(0, H * 0.62), (W, H * 0.62), (W, H * 0.7), (0, H * 0.7)], fill=(46, 32, 26))
    d.rectangle((0, H * 0.7, W, H * 0.76), fill=(30, 22, 20))
    for lx in (0.2, 0.5, 0.8):
        d.line([(W * lx, 0), (W * lx, H * 0.12)], fill=(60, 50, 40), width=2)
        d.pieslice((W * lx - W * 0.06, H * 0.1, W * lx + W * 0.06, H * 0.16), 180, 360, fill=(230, 150, 50))
        _glow(im, W * lx, H * 0.17, W * 0.2, (255, 160, 60), 0.45)
    for sx in (0.15, 0.4, 0.65, 0.88):
        d.ellipse((W * sx - W * 0.05, H * 0.84, W * sx + W * 0.05, H * 0.87), fill=(60, 44, 36))
        d.line([(W * sx, H * 0.86), (W * sx, H * 0.95)], fill=(50, 38, 32), width=int(W * 0.012))
    return im


def _bg_topdown(W, H, rnd):
    im = Image.new("RGB", (W, H), (40, 44, 56))
    d = ImageDraw.Draw(im)
    rw = W * 0.34
    d.rectangle((W / 2 - rw / 2, 0, W / 2 + rw / 2, H), fill=(58, 62, 76))
    for y in range(0, H, int(H * 0.07)):
        d.rectangle((W / 2 - 3, y, W / 2 + 3, y + H * 0.035), fill=(180, 170, 120))
    for side in (-1, 1):
        x0 = W / 2 + side * rw / 2
        d.rectangle((min(x0, x0 + side * W * 0.05), 0, max(x0, x0 + side * W * 0.05), H), fill=(86, 90, 106))
        y = rnd.randint(0, 40)
        while y < H:
            bh = rnd.randint(int(H * 0.12), int(H * 0.22))
            bx = x0 + side * W * 0.06
            ex = bx + side * W * rnd.uniform(0.3, 0.46)
            d.rectangle((min(bx, ex), y, max(bx, ex), y + bh - 8), fill=(46, 50, 64), outline=(110, 116, 140), width=3)
            for _ in range(rnd.randint(1, 4)):
                wx = min(bx, ex) + rnd.random() * abs(ex - bx) * 0.8
                d.rectangle((wx, y + rnd.random() * bh * 0.7, wx + W * 0.03, y + rnd.random() * bh * 0.7 + H * 0.02), fill=(230, 150, 60))
            y += bh
    _glow(im, W * 0.35, H * 0.4, W * 0.3, (255, 160, 70), 0.35)
    return im


def _bg_dusk(W, H, rnd):
    im = _g(W, H, [(0, (58, 44, 112)), (0.25, (122, 76, 138)), (0.42, (236, 136, 108)), (0.5, (250, 190, 130)), (0.52, (30, 38, 84)), (1, (20, 24, 56))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.5, H * 0.46, W * 0.6, (255, 190, 120), 0.45)
    _blds(im, H * 0.55, int(W * 0.08), int(W * 0.16), int(H * 0.1), int(H * 0.2), (34, 42, 92), rnd, win=[(252, 214, 110), (255, 232, 160)], wprob=0.4)
    d.rectangle((0, H * 0.58, W, H), fill=(44, 52, 102))
    for i in range(0, W, int(W * 0.1)):
        d.rectangle((i, H * 0.58, i + W * 0.095, H * 0.84), fill=(84, 66, 62))
        for j in range(5):
            d.line([(i + W * 0.01, H * (0.6 + j * 0.045)), (i + W * 0.085, H * (0.6 + j * 0.045))], fill=(70, 54, 52), width=2)
    d.rectangle((0, H * 0.84, W, H), fill=(26, 30, 64))
    for lx in (0.12, 0.9):
        d.line([(W * lx, H * 0.4), (W * lx, H * 0.84)], fill=(18, 20, 40), width=int(W * 0.012))
        _glow(im, W * lx, H * 0.4, W * 0.1, (255, 220, 150), 0.7)
    return im


def _bg_hospital(W, H, rnd):
    im = _g(W, H, [(0, (226, 240, 244)), (1, (186, 214, 222))])
    d = ImageDraw.Draw(im)
    d.rectangle((0, H * 0.7, W, H), fill=(150, 184, 190))
    for x in range(0, W, int(W * 0.18)):
        d.rectangle((x + W * 0.02, H * 0.22, x + W * 0.14, H * 0.6), fill=(250, 252, 252), outline=(120, 160, 170), width=3)
        d.line([(x + W * 0.08, H * 0.22), (x + W * 0.08, H * 0.6)], fill=(120, 160, 170), width=2)
    d.rectangle((0, H * 0.18, W, H * 0.2), fill=(90, 180, 190))
    for x in range(0, W, int(W * 0.3)):
        d.rectangle((x + W * 0.06, 0, x + W * 0.24, H * 0.04), fill=(255, 255, 255))
    d.rectangle((W * 0.44, H * 0.26, W * 0.56, H * 0.34), fill=(220, 60, 60))
    d.rectangle((W * 0.495, H * 0.24, W * 0.505, H * 0.36), fill=(255, 255, 255))
    d.rectangle((W * 0.42, H * 0.285, W * 0.58, H * 0.315), fill=(255, 255, 255))
    return im


def _bg_forest(W, H, rnd):
    im = _g(W, H, [(0, (22, 40, 52)), (0.5, (52, 84, 82)), (1, (14, 28, 26))])
    _glow(im, W * 0.7, H * 0.2, W * 0.4, (150, 200, 180), 0.35)
    _pines(im, H * 0.55, W * 0.09, (30, 62, 60), rnd, 0.6)
    _pines(im, H * 0.68, W * 0.13, (18, 44, 42), rnd, 0.7)
    _pines(im, H * 0.86, W * 0.2, (8, 26, 24), rnd, 0.9)
    return im


def _bg_desert(W, H, rnd):
    im = _g(W, H, [(0, (250, 190, 120)), (0.45, (254, 226, 170)), (0.46, (226, 170, 100)), (1, (180, 120, 70))])
    d = ImageDraw.Draw(im)
    d.ellipse((W * 0.7, H * 0.1, W * 0.7 + W * 0.2, H * 0.1 + W * 0.2), fill=(255, 244, 210))
    _ridge(im, H * 0.55, H * 0.04, (214, 150, 86), rnd, 0.9)
    _ridge(im, H * 0.7, H * 0.05, (196, 130, 74), rnd, 1.2)
    _ridge(im, H * 0.88, H * 0.04, (170, 108, 60), rnd, 1.5)
    return im


def _bg_mountain(W, H, rnd):
    im = _g(W, H, [(0, (92, 140, 206)), (0.6, (214, 230, 246)), (1, (232, 242, 250))])
    d = ImageDraw.Draw(im)
    for i, (b, c) in enumerate(((0.55, (150, 176, 214)), (0.66, (110, 140, 188)), (0.78, (72, 104, 150)))):
        _ridge(im, H * b, H * 0.1, c, rnd, 1.1 + i * 0.4, rough=0.65)
    _ridge(im, H * 0.92, H * 0.03, (240, 246, 252), rnd, 1.3)
    return im


def _bg_cave(W, H, rnd):
    im = _g(W, H, [(0, (20, 16, 30)), (1, (36, 26, 40))])
    d = ImageDraw.Draw(im)
    for i in range(9):
        x = rnd.random() * W
        w = rnd.uniform(0.04, 0.1) * W
        d.polygon([(x - w, 0), (x + w, 0), (x, rnd.uniform(0.1, 0.35) * H)], fill=(44, 34, 56))
    for i in range(7):
        x = rnd.random() * W
        w = rnd.uniform(0.05, 0.1) * W
        d.polygon([(x - w, H), (x + w, H), (x, H - rnd.uniform(0.08, 0.25) * H)], fill=(40, 30, 50))
    for _ in range(9):
        x, y = rnd.random() * W, H * (0.5 + rnd.random() * 0.45)
        s = rnd.uniform(0.02, 0.05) * W
        c = rnd.choice([(90, 220, 255), (200, 120, 255), (90, 255, 190)])
        _glow(im, x, y - s, s * 3, c, 0.5)
        d.polygon([(x - s * 0.5, y), (x, y - s * 2.2), (x + s * 0.5, y)], fill=c)
    return im


def _bg_castle(W, H, rnd):
    im = _g(W, H, [(0, (44, 38, 96)), (0.5, (190, 110, 120)), (0.62, (250, 180, 120)), (0.63, (28, 24, 44)), (1, (16, 14, 28))])
    d = ImageDraw.Draw(im)
    _ridge(im, H * 0.66, H * 0.03, (46, 40, 72), rnd, 1.0)
    bx, by = W * 0.5, H * 0.64
    d.rectangle((bx - W * 0.28, by - H * 0.1, bx + W * 0.28, by + H * 0.4), fill=(24, 20, 38))
    for k in range(-2, 3):
        d.rectangle((bx + k * W * 0.11 - W * 0.04, by - H * 0.15, bx + k * W * 0.11 + W * 0.04, by - H * 0.1), fill=(24, 20, 38))
    for sx in (-0.3, 0.3):
        d.rectangle((bx + sx * W - W * 0.05, by - H * 0.28, bx + sx * W + W * 0.05, by + H * 0.4), fill=(20, 16, 32))
        d.polygon([(bx + sx * W - W * 0.07, by - H * 0.28), (bx + sx * W + W * 0.07, by - H * 0.28), (bx + sx * W, by - H * 0.38)], fill=(70, 30, 60))
    for wx in (-0.15, 0, 0.15):
        d.rectangle((bx + wx * W - 6, by + H * 0.02, bx + wx * W + 6, by + H * 0.06), fill=(255, 210, 110))
    _stars_dots(im, rnd, 30, 0.35)
    return im


def _bg_battlefield(W, H, rnd):
    im = _g(W, H, [(0, (52, 46, 52)), (0.45, (170, 106, 70)), (0.55, (230, 150, 90)), (0.56, (46, 40, 36)), (1, (22, 20, 18))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.3, H * 0.5, W * 0.4, (255, 150, 60), 0.6)
    for _ in range(4):
        x, y, s = rnd.random() * W, rnd.random() * H * 0.3, rnd.uniform(0.1, 0.2) * W
        _glow(im, x, y, s, (30, 26, 28), 0.7)
    _ridge(im, H * 0.58, H * 0.015, (36, 30, 28), rnd, 2.0, rough=0.8)
    for x in range(0, W, int(W * 0.11)):
        d.line([(x, H * 0.57), (x + W * 0.02, H * 0.5)], fill=(30, 26, 24), width=3)
    for _ in range(9):
        x, y = rnd.random() * W, H * (0.65 + rnd.random() * 0.3)
        r = rnd.uniform(0.05, 0.12) * W
        d.ellipse((x - r, y - r * 0.28, x + r, y + r * 0.28), fill=(16, 14, 12))
    d.line([(W * 0.55, H * 0.58), (W * 0.62, H * 0.7), (W * 0.58, H * 0.9)], fill=(14, 12, 10), width=6)
    return im


def _bg_graveyard(W, H, rnd):
    im = _g(W, H, [(0, (26, 18, 52)), (0.5, (70, 50, 100)), (0.62, (40, 34, 66)), (1, (14, 12, 28))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.72, H * 0.17, W * 0.4, (200, 190, 255), 0.5)
    d.ellipse((W * 0.72 - W * 0.09, H * 0.17 - W * 0.09, W * 0.72 + W * 0.09, H * 0.17 + W * 0.09), fill=(246, 244, 255))
    _ridge(im, H * 0.6, H * 0.02, (24, 20, 44), rnd, 1.0)
    for tx in (0.08, 0.92):
        d.line([(W * tx, H * 0.62), (W * tx, H * 0.34)], fill=(12, 10, 22), width=int(W * 0.02))
        for j in range(4):
            d.line([(W * tx, H * (0.5 - j * 0.03)), (W * tx + (-1) ** j * W * 0.1, H * (0.42 - j * 0.04))], fill=(12, 10, 22), width=int(W * 0.012))
    for i in range(9):
        x, y = W * (0.06 + i * 0.11) + rnd.randint(-10, 10), H * (0.66 + (i % 3) * 0.08)
        w, h = W * 0.07, H * 0.075
        d.rounded_rectangle((x - w / 2, y - h, x + w / 2, y), radius=int(w * 0.5), fill=(70, 66, 94), outline=(30, 28, 52), width=3)
        d.line([(x, y - h * 0.8), (x, y - h * 0.4)], fill=(36, 34, 58), width=3)
        d.line([(x - w * 0.2, y - h * 0.62), (x + w * 0.2, y - h * 0.62)], fill=(36, 34, 58), width=3)
    d.rectangle((0, H * 0.9, W, H), fill=(12, 10, 22))
    return im


def _bg_apocalypse(W, H, rnd):
    im = _g(W, H, [(0, (40, 20, 24)), (0.4, (150, 56, 40)), (0.6, (230, 120, 60)), (0.61, (24, 18, 18)), (1, (12, 10, 10))])
    for _ in range(5):
        x, y, s = rnd.random() * W, rnd.random() * H * 0.35, rnd.uniform(0.12, 0.22) * W
        _glow(im, x, y, s, (26, 18, 18), 0.75)
    _blds(im, H * 0.62, int(W * 0.06), int(W * 0.14), int(H * 0.08), int(H * 0.3), (28, 20, 20), rnd, win=(255, 150, 60), wprob=0.06)
    d = ImageDraw.Draw(im)
    for _ in range(10):
        x = rnd.random() * W
        d.polygon([(x, H * 0.64), (x + rnd.uniform(10, 40), H * 0.6 - rnd.uniform(0, H * 0.12)), (x + rnd.uniform(40, 90), H * 0.64)], fill=(18, 14, 14))
    d.rectangle((0, H * 0.78, W, H), fill=(18, 14, 14))
    return im


def _bg_office(W, H, rnd):
    im = _g(W, H, [(0, (236, 232, 222)), (1, (212, 206, 194))])
    d = ImageDraw.Draw(im)
    d.rectangle((W * 0.08, H * 0.16, W * 0.5, H * 0.5), fill=(150, 200, 236), outline=(120, 120, 130), width=6)
    d.line([(W * 0.29, H * 0.16), (W * 0.29, H * 0.5)], fill=(120, 120, 130), width=4)
    d.rectangle((0, H * 0.72, W, H), fill=(120, 96, 78))
    d.rectangle((W * 0.1, H * 0.62, W * 0.9, H * 0.68), fill=(160, 126, 98))
    d.rectangle((W * 0.58, H * 0.2, W * 0.9, H * 0.46), fill=(250, 250, 250), outline=(140, 140, 150), width=4)
    for r in range(4):
        d.line([(W * 0.62, H * (0.25 + r * 0.045)), (W * (0.78 - r * 0.02), H * (0.25 + r * 0.045))], fill=(120, 150, 190), width=3)
    return im


def _bg_subway(W, H, rnd):
    im = _g(W, H, [(0, (196, 210, 200)), (1, (150, 164, 160))])
    d = ImageDraw.Draw(im)
    for x in range(0, W, int(W * 0.08)):
        d.line([(x, 0), (x, H * 0.7)], fill=(174, 188, 182), width=2)
    for y in range(0, int(H * 0.7), int(H * 0.04)):
        d.line([(0, y), (W, y)], fill=(174, 188, 182), width=2)
    d.rectangle((0, H * 0.36, W, H * 0.4), fill=(46, 120, 170))
    d.rectangle((0, H * 0.7, W, H), fill=(84, 90, 94))
    d.rectangle((0, H * 0.7, W, H * 0.73), fill=(230, 200, 60))
    d.rectangle((0, H * 0.9, W, H), fill=(36, 38, 42))
    for x in range(0, W, int(W * 0.35)):
        d.rectangle((x + W * 0.05, H * 0.03, x + W * 0.28, H * 0.06), fill=(255, 255, 240))
        _glow(im, x + W * 0.165, H * 0.05, W * 0.25, (255, 255, 230), 0.25)
    return im


def _bg_stadium(W, H, rnd):
    im = _g(W, H, [(0, (14, 22, 60)), (0.42, (40, 60, 120)), (0.43, (30, 120, 56)), (1, (22, 90, 40))])
    d = ImageDraw.Draw(im)
    d.rectangle((0, H * 0.3, W, H * 0.43), fill=(64, 70, 100))
    for _ in range(int(W / 4)):
        x, y = rnd.random() * W, H * (0.3 + rnd.random() * 0.13)
        d.ellipse((x, y, x + 4, y + 4), fill=rnd.choice([(230, 80, 80), (240, 220, 90), (240, 240, 250), (90, 170, 240)]))
    for i in range(8):
        d.polygon([(0, H * (0.44 + i * 0.07)), (W, H * (0.44 + i * 0.07)), (W, H * (0.475 + i * 0.07)), (0, H * (0.475 + i * 0.07))], fill=(32, 104, 48))
    d.ellipse((W * 0.3, H * 0.62, W * 0.7, H * 0.78), outline=(240, 248, 240), width=4)
    for lx in (0.1, 0.9):
        _glow(im, W * lx, H * 0.12, W * 0.25, (255, 255, 230), 0.7)
    return im


def _bg_farm(W, H, rnd):
    im = _g(W, H, [(0, (130, 196, 240)), (0.5, (218, 238, 250)), (0.51, (138, 190, 84)), (1, (92, 150, 56))])
    d = ImageDraw.Draw(im)
    _ridge(im, H * 0.53, H * 0.02, (112, 170, 70), rnd, 0.8)
    bx, by = W * 0.65, H * 0.56
    d.rectangle((bx - W * 0.18, by - H * 0.14, bx + W * 0.18, by + H * 0.04), fill=(176, 56, 48))
    d.polygon([(bx - W * 0.2, by - H * 0.14), (bx, by - H * 0.24), (bx + W * 0.2, by - H * 0.14)], fill=(120, 40, 36))
    d.rectangle((bx - W * 0.05, by - H * 0.06, bx + W * 0.05, by + H * 0.04), fill=(236, 226, 206))
    for y in range(int(H * 0.68), H, int(H * 0.06)):
        d.line([(0, y), (W, y + H * 0.02)], fill=(78, 130, 46), width=3)
    return im


def _bg_jungle(W, H, rnd):
    im = _g(W, H, [(0, (20, 70, 52)), (0.5, (44, 128, 70)), (1, (12, 48, 30))])
    d = ImageDraw.Draw(im)
    for _ in range(26):
        x, y = rnd.random() * W, rnd.random() * H
        s = rnd.uniform(0.08, 0.2) * W
        a = rnd.uniform(0, 6.28)
        c = rnd.choice([(30, 110, 60), (60, 150, 70), (18, 80, 46)])
        pts = [(x, y), (x + math.cos(a - 0.35) * s, y + math.sin(a - 0.35) * s * 0.6), (x + math.cos(a) * s * 1.5, y + math.sin(a) * s * 0.9), (x + math.cos(a + 0.35) * s, y + math.sin(a + 0.35) * s * 0.6)]
        d.polygon(pts, fill=c)
    for lx in (0.15, 0.85):
        d.rectangle((W * lx - W * 0.03, 0, W * lx + W * 0.03, H), fill=(52, 36, 28))
    _glow(im, W * 0.5, H * 0.1, W * 0.4, (200, 255, 160), 0.3)
    return im


def _bg_arctic(W, H, rnd):
    im = _g(W, H, [(0, (10, 24, 60)), (0.35, (30, 110, 120)), (0.55, (150, 210, 230)), (0.56, (226, 240, 250)), (1, (186, 214, 236))])
    for i in range(3):
        _glow(im, W * (0.25 + i * 0.25), H * 0.2, W * 0.3, (90, 255, 190), 0.3)
    _stars_dots(im, rnd, 40, 0.3)
    _ridge(im, H * 0.58, H * 0.02, (216, 232, 246), rnd, 1.0)
    d = ImageDraw.Draw(im)
    for _ in range(5):
        x, y = rnd.random() * W, H * (0.66 + rnd.random() * 0.3)
        s = W * rnd.uniform(0.05, 0.12)
        d.polygon([(x - s, y), (x - s * 0.3, y - s * 1.2), (x + s * 0.4, y - s * 0.9), (x + s, y)], fill=(236, 246, 252))
    return im


def _bg_reef(W, H, rnd):
    im = _g(W, H, [(0, (20, 150, 200)), (0.6, (10, 90, 150)), (1, (6, 50, 100))])
    d = ImageDraw.Draw(im)
    for i in range(5):
        x = W * (0.1 + i * 0.2)
        d.polygon([(x - W * 0.04, 0), (x + W * 0.04, 0), (x + W * 0.16, H * 0.8), (x - W * 0.1, H * 0.8)], fill=(40, 170, 210))
    d.rectangle((0, H * 0.84, W, H), fill=(214, 190, 130))
    for _ in range(14):
        x, y = rnd.random() * W, H * (0.78 + rnd.random() * 0.12)
        c = rnd.choice([(240, 110, 130), (250, 170, 70), (170, 90, 200)])
        for j in range(5):
            d.line([(x, y), (x + (j - 2) * W * 0.02, y - H * rnd.uniform(0.04, 0.1))], fill=c, width=max(3, int(W * 0.012)))
    return im


def _bg_steppe(W, H, rnd):
    im = _g(W, H, [(0, (70, 140, 220)), (0.38, (190, 224, 246)), (0.39, (150, 180, 200)), (0.41, (214, 186, 100)), (1, (166, 130, 60))])
    d = ImageDraw.Draw(im)
    for _ in range(4):
        x, y, s = rnd.random() * W, rnd.random() * H * 0.25 + H * 0.04, rnd.uniform(0.6, 1.2) * W * 0.12
        for dx, dy, rr in ((0, 0, 1), (-0.9, 0.3, 0.7), (0.9, 0.25, 0.8)):
            d.ellipse((x + dx * s - s * rr, y + dy * s - s * rr * 0.6, x + dx * s + s * rr, y + dy * s + s * rr * 0.6), fill=(252, 252, 255))
    _ridge(im, H * 0.4, H * 0.025, (130, 160, 190), rnd, 1.6, rough=0.7)
    _ridge(im, H * 0.46, H * 0.012, (190, 160, 84), rnd, 0.9)
    yx, yy, s = W * 0.7, H * 0.52, W * 0.11
    d.rectangle((yx - s, yy - s * 0.55, yx + s, yy), fill=(244, 238, 224), outline=(150, 130, 100), width=2)
    d.pieslice((yx - s * 1.15, yy - s * 1.35, yx + s * 1.15, yy + s * 0.2), 180, 360, fill=(246, 240, 228), outline=(150, 130, 100), width=2)
    d.rectangle((yx - s * 0.22, yy - s * 0.45, yx + s * 0.22, yy), fill=(120, 60, 40))
    d.line([(yx - s, yy - s * 0.3), (yx + s, yy - s * 0.3)], fill=(60, 120, 170), width=int(s * 0.12))
    for _ in range(int(W / 3)):
        x = rnd.random() * W
        y = H * 0.48 + rnd.random() ** 0.7 * H * 0.52
        g = rnd.randint(130, 190)
        d.line([(x, y), (x + rnd.uniform(-4, 4), y - (y - H * 0.45) * 0.06)], fill=(g, int(g * 0.84), 70), width=max(1, int(1 + (y - H * 0.45) / H * 4)))
    return im


def _bg_aul(W, H, rnd):
    im = _g(W, H, [(0, (250, 160, 100)), (0.35, (250, 214, 150)), (0.5, (120, 150, 190)), (0.51, (60, 66, 70)), (1, (40, 42, 46))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.5, H * 0.45, W * 0.5, (255, 220, 160), 0.5)
    _ridge(im, H * 0.48, H * 0.03, (104, 120, 150), rnd, 1.5, rough=0.7)
    base = H * 0.64
    d.rectangle((0, base, W, H), fill=(52, 52, 50))
    x = W * 0.05
    while x < W:
        w = rnd.uniform(0.14, 0.24) * W
        d.rectangle((x, base - H * 0.1, x + w, base), fill=rnd.choice([(228, 214, 190), (210, 196, 172), (190, 170, 150)]))
        d.polygon([(x - 6, base - H * 0.1), (x + w / 2, base - H * 0.16), (x + w + 6, base - H * 0.1)], fill=(116, 66, 54))
        d.rectangle((x + w * 0.2, base - H * 0.07, x + w * 0.4, base - H * 0.03), fill=(255, 214, 120))
        x += w + rnd.uniform(0.03, 0.08) * W
    for y in range(int(H * 0.7), H, int(H * 0.05)):
        d.line([(0, y), (W, y)], fill=(46, 46, 44), width=2)
    return im


def _bg_cityday(W, H, rnd):
    im = _g(W, H, [(0, (92, 168, 240)), (0.6, (214, 236, 250)), (1, (230, 240, 248))])
    _blds(im, H * 0.7, int(W * 0.08), int(W * 0.16), int(H * 0.16), int(H * 0.46), (136, 168, 206), rnd, win=(204, 230, 250), wprob=0.7)
    _blds(im, H * 0.8, int(W * 0.1), int(W * 0.2), int(H * 0.1), int(H * 0.3), (88, 120, 168), rnd, win=(180, 214, 244), wprob=0.55)
    d = ImageDraw.Draw(im)
    d.rectangle((0, H * 0.8, W, H), fill=(66, 70, 82))
    d.rectangle((0, H * 0.8, W, H * 0.82), fill=(190, 192, 200))
    for x in range(0, W, int(W * 0.12)):
        d.rectangle((x, H * 0.9, x + W * 0.06, H * 0.915), fill=(240, 240, 240))
    return im


def _bg_highway(W, H, rnd):
    im = _g(W, H, [(0, (110, 176, 238)), (0.4, (230, 240, 250)), (0.41, (120, 170, 90)), (0.43, (70, 74, 84)), (1, (44, 48, 56))])
    d = ImageDraw.Draw(im)
    hy = H * 0.42
    _ridge(im, hy, H * 0.015, (96, 140, 84), rnd, 1.4)
    d.polygon([(W * 0.46, hy), (W * 0.54, hy), (W * 1.3, H), (-W * 0.3, H)], fill=(58, 62, 72))
    for i in range(12):
        t0, t1 = (i / 12.0) ** 2, ((i + 0.5) / 12.0) ** 2
        y0, y1 = hy + (H - hy) * t0, hy + (H - hy) * t1
        w0, w1 = 1 + 8 * t0 * W / 540.0 * 2, 1 + 8 * t1 * W / 540.0 * 2
        d.polygon([(W / 2 - w0, y0), (W / 2 + w0, y0), (W / 2 + w1, y1), (W / 2 - w1, y1)], fill=(236, 226, 170))
    return im


def _bg_basement(W, H, rnd):
    im = _g(W, H, [(0, (54, 56, 62)), (1, (30, 32, 36))])
    d = ImageDraw.Draw(im)
    for y in range(0, int(H * 0.7), int(H * 0.05)):
        d.line([(0, y), (W, y)], fill=(46, 48, 54), width=2)
    for x in (0.12, 0.3, 0.7):
        d.line([(W * x, 0), (W * x, H * 0.7)], fill=(86, 88, 94), width=int(W * 0.022))
    d.line([(0, H * 0.1), (W, H * 0.1)], fill=(96, 98, 104), width=int(W * 0.02))
    d.rectangle((0, H * 0.7, W, H), fill=(40, 42, 46))
    d.rectangle((W * 0.78, H * 0.3, W * 0.92, H * 0.7), fill=(78, 74, 66), outline=(40, 38, 36), width=4)
    _glow(im, W * 0.5, 0, W * 0.4, (255, 240, 190), 0.4)
    return im


def _bg_neoncity(W, H, rnd):
    im = _g(W, H, [(0, (14, 6, 40)), (0.5, (60, 14, 90)), (0.7, (14, 10, 36)), (1, (8, 6, 20))])
    d = ImageDraw.Draw(im)
    _glow(im, W * 0.5, H * 0.5, W * 0.6, (255, 60, 160), 0.35)
    _blds(im, H * 0.74, int(W * 0.07), int(W * 0.15), int(H * 0.14), int(H * 0.5), (22, 14, 48), rnd, win=[(80, 240, 255), (255, 70, 180), (255, 230, 90)], wprob=0.3)
    for _ in range(7):
        x, y = rnd.random() * W, H * (0.2 + rnd.random() * 0.4)
        c = rnd.choice([(80, 240, 255), (255, 70, 180)])
        d.rectangle((x, y, x + W * 0.05, y + H * 0.03), outline=c, width=3)
        _glow(im, x + W * 0.025, y + H * 0.015, W * 0.07, c, 0.5)
    d.rectangle((0, H * 0.82, W, H), fill=(20, 14, 40))
    for yy in (0.86, 0.92, 0.98):
        d.line([(0, H * yy), (W, H * yy)], fill=(120, 40, 200), width=2)
    return im


def _bg_bunker(W, H, rnd):
    im = _g(W, H, [(0, (52, 62, 54)), (1, (30, 38, 32))])
    d = ImageDraw.Draw(im)
    for x in range(0, W, int(W * 0.2)):
        d.rectangle((x, 0, x + int(W * 0.2), H * 0.82), outline=(70, 82, 72), width=3)
        for r in (0.1, 0.9):
            d.ellipse((x + W * 0.2 * r - 4, H * 0.04, x + W * 0.2 * r + 4, H * 0.04 + 8), fill=(90, 100, 90))
    d.rectangle((0, H * 0.82, W, H), fill=(36, 40, 36))
    d.ellipse((W * 0.34, H * 0.32, W * 0.66, H * 0.32 + W * 0.32), fill=(60, 70, 62), outline=(100, 110, 100), width=6)
    d.line([(W * 0.5, H * 0.32), (W * 0.5, H * 0.32 + W * 0.32)], fill=(100, 110, 100), width=4)
    _glow(im, W * 0.5, H * 0.04, W * 0.35, (240, 210, 120), 0.4)
    return im


def _bg_snowvillage(W, H, rnd):
    im = _g(W, H, [(0, (34, 52, 110)), (0.5, (120, 150, 200)), (0.6, (226, 236, 248)), (1, (200, 216, 238))])
    d = ImageDraw.Draw(im)
    _stars_dots(im, rnd, 30, 0.3)
    _pines(im, H * 0.62, W * 0.07, (40, 70, 90), rnd, 0.8)
    base = H * 0.66
    x = W * 0.04
    while x < W:
        w = rnd.uniform(0.18, 0.28) * W
        d.rectangle((x, base - H * 0.08, x + w, base), fill=(130, 84, 60))
        d.polygon([(x - 8, base - H * 0.08), (x + w / 2, base - H * 0.15), (x + w + 8, base - H * 0.08)], fill=(244, 248, 252))
        d.rectangle((x + w * 0.35, base - H * 0.055, x + w * 0.6, base - H * 0.02), fill=(255, 214, 120))
        x += w + rnd.uniform(0.04, 0.1) * W
    return im


_BG_FUNCS = {n: globals()["_bg_" + n] for n in BGS_NEW}
_make_bg_v5 = make_bg


def make_bg(kind, W, H, seed=1):
    fn = _BG_FUNCS.get(kind)
    if fn is None:
        return _make_bg_v5(kind, W, H, seed)
    BW, BH = int(W * 1.12), int(H * 1.12)
    try:
        im = fn(BW, BH, random.Random(seed))
        im = _vig(_noise_tex(im, 6), 0.35)
        return im.convert("RGB")
    except Exception:
        return _make_bg_v5("dark", W, H, seed)


# ---- частицы для новых фонов: снег-боке, искры, светлячки, пыль
_PART = {"dusk": "snow", "snowvillage": "snow", "arctic": "snow", "battlefield": "ember", "apocalypse": "ember", "graveyard": "fire",
         "forest": "fire", "cave": "fire", "taxi": "none", "neoncity": "rainneon", "meadow": "dust", "steppe": "dust", "desert": "dust"}
_make_stars_v5 = make_stars


def make_stars(kind, W, H, seed=2):
    p = _PART.get(kind)
    if p is None:
        return _make_stars_v5(kind, W, H, seed)
    if p == "none":
        return []
    rnd = random.Random(seed)
    n = {"snow": 60, "ember": 34, "fire": 18, "rainneon": 40, "dust": 18}[p]
    return [(rnd.random() * W, rnd.random() * H, rnd.uniform(0, 6.28), rnd.uniform(0.6, 1.5), rnd.uniform(0.25, 0.9)) for _ in range(n)]


_draw_particles_v5 = draw_particles


def draw_particles(d, kind, stars, t, W, H):
    p = _PART.get(kind)
    if p is None:
        return _draw_particles_v5(d, kind, stars, t, W, H)
    for (x, y, ph, sp, sz) in stars:
        if p == "snow":
            yy = (y + t * H * 0.07 * sp) % H
            xx = (x + math.sin(t * 0.8 * sp + ph) * W * 0.03) % W
            r = max(2, int(H * 0.0045 * (0.5 + sz * 1.3)))
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=(244, 246, 255))
        elif p == "ember":
            yy = (y - t * H * 0.09 * sp) % H
            xx = (x + math.sin(t * 1.4 * sp + ph) * W * 0.02) % W
            r = max(1, int(H * 0.003 * (0.5 + sz)))
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=(255, int(130 + 80 * sz), 50))
        elif p == "fire":
            b = 0.5 + 0.5 * math.sin(t * 2.0 * sp + ph)
            xx, yy = x + math.sin(t * 0.5 + ph) * W * 0.02, y + math.cos(t * 0.4 + ph) * H * 0.01
            r = max(1, int(H * 0.004 * (0.5 + sz)))
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=(int(150 + 90 * b), int(255 * (0.6 + 0.4 * b)), 120))
        elif p == "rainneon":
            yy = (y + t * H * 0.8 * sp) % H
            d.line([(x, yy), (x - 2, yy + H * 0.025)], fill=(180, 160, 255), width=max(1, int(H * 0.0015)))
        else:
            yy = (y - t * H * 0.02 * sp) % H
            xx = (x + math.sin(t * 0.4 + ph) * W * 0.04) % W
            r = max(1, int(H * 0.002 * (0.6 + sz)))
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=(255, 244, 210))


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 4. БИБЛИОТЕКА ПРЕДМЕТОВ: машины, телефон, техника, мебель, еда, ЖИВОТНЫЕ, монстры.
# Всё рисуется кодом, и любой предмет можно показать в любом «луке» (плоский, 3D-пластилин, low-poly, наклейка, неон...).
# =====================================================================================================
_OL = (38, 30, 40)


class _Pen(object):
    """Рисует в «единицах» (холст w×h единиц) на слое im с масштабом s (px на единицу). Полупрозрачные цвета смешиваются."""

    def __init__(self, im, s, ol=_OL):
        self.im, self.d, self.s, self.ol = im, ImageDraw.Draw(im), s, ol

    def _p(self, pts):
        return [(x * self.s, y * self.s) for x, y in pts]

    def _w(self, w):
        return max(1, int(round(w * self.s)))

    def _tr(self, c):
        return isinstance(c, tuple) and len(c) == 4 and 0 < c[3] < 255

    def _do(self, c, fn):
        if self._tr(c):
            tmp = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
            fn(ImageDraw.Draw(tmp))
            self.im.alpha_composite(tmp)
        else:
            fn(self.d)

    def rect(self, x0, y0, x1, y1, c, r=0, o=True, ow=1.3):
        s_ = self.s
        self._do(c, lambda d: d.rounded_rectangle((x0 * s_, y0 * s_, x1 * s_, y1 * s_), radius=r * s_, fill=c,
                                                  outline=self.ol if o else None, width=self._w(ow) if o else 0))

    def ell(self, cx, cy, rx, ry, c, o=True, ow=1.3):
        s_ = self.s
        self._do(c, lambda d: d.ellipse(((cx - rx) * s_, (cy - ry) * s_, (cx + rx) * s_, (cy + ry) * s_), fill=c,
                                        outline=self.ol if o else None, width=self._w(ow) if o else 0))

    def poly(self, pts, c, o=True, ow=1.3):
        pp = self._p(pts)
        self._do(c, lambda d: d.polygon(pp, fill=c))
        if o:
            self.d.line(pp + [pp[0]], fill=self.ol, width=self._w(ow), joint="curve")

    def line(self, pts, w, c):
        pp = self._p(pts)
        self._do(c, lambda d: thick_line(d, pp, w * self.s, c))

    def arc(self, box, a0, a1, c, w=1.3):
        x0, y0, x1, y1 = box
        self.d.arc((x0 * self.s, y0 * self.s, x1 * self.s, y1 * self.s), a0, a1, fill=c, width=self._w(w))

    def pie(self, box, a0, a1, c, o=True):
        x0, y0, x1, y1 = box
        self.d.pieslice((x0 * self.s, y0 * self.s, x1 * self.s, y1 * self.s), a0, a1, fill=c, outline=self.ol if o else None)

    def text(self, x, y, s, size, c, anchor="mm"):
        self.d.text((x * self.s, y * self.s), s, font=font(size * self.s), fill=c, anchor=anchor)


def _sh(c, f):
    return shade(c, f)


PROP_DEF = {}   # kind -> (w, h, fn(p, c, v), default_color, русское имя)


def prop(kind, w, h, col, ru):
    def deco(fn):
        PROP_DEF[kind] = (w, h, fn, col, ru)
        return fn
    return deco


def _wheel(p, x, y, r=11):
    p.ell(x, y, r, r, (30, 30, 36))
    p.ell(x, y, r * 0.5, r * 0.5, (170, 176, 188))
    p.ell(x, y, r * 0.15, r * 0.15, (60, 60, 70), o=False)


# ------------------------------------------------------------ транспорт
def _carbody(p, c, taxi=False, police=False, amb=False, h=0):
    p.rect(8, 40, 152, 68, c, r=8)
    p.poly([(38, 40), (54, 16), (108, 16), (128, 40)], _sh(c, 0.92))
    p.poly([(44, 38), (57, 20), (78, 20), (78, 38)], (170, 214, 240), ow=1.0)
    p.poly([(82, 38), (82, 20), (106, 20), (120, 38)], (170, 214, 240), ow=1.0)
    p.rect(146, 46, 156, 54, (255, 232, 130), r=3, o=False)
    p.rect(4, 48, 12, 56, (230, 70, 70), r=3, o=False)
    p.rect(10, 62, 150, 68, _sh(c, 0.7), r=3, o=False)
    p.rect(64, 48, 72, 51, _sh(c, 0.6), r=1, o=False)
    p.rect(100, 48, 108, 51, _sh(c, 0.6), r=1, o=False)
    if taxi:
        p.rect(66, 8, 96, 17, (250, 250, 250), r=2)
        p.text(81, 12.5, "TAXI", 7, (30, 30, 30))
        for i in range(9):
            p.rect(14 + i * 8, 55, 18 + i * 8, 59, (30, 30, 30) if i % 2 else (250, 250, 250), o=False)
    if police:
        p.rect(70, 9, 80, 17, (230, 60, 60), r=2)
        p.rect(82, 9, 92, 17, (70, 120, 240), r=2)
        p.rect(8, 52, 152, 60, (250, 250, 250), r=0, o=False)
    if amb:
        p.rect(75, 44, 90, 62, (255, 255, 255), o=False)
        p.rect(80, 46, 85, 60, (225, 50, 50), o=False)
        p.rect(77, 51, 88, 56, (225, 50, 50), o=False)
        p.rect(72, 9, 90, 17, (230, 60, 60), r=2)
    _wheel(p, 42, 70)
    _wheel(p, 118, 70)


@prop("car", 160, 84, (210, 60, 60), "машина")
def _pr_car(p, c, v):
    _carbody(p, c)


@prop("taxi", 160, 84, (250, 200, 40), "такси")
def _pr_taxi(p, c, v):
    _carbody(p, c, taxi=True)


@prop("police", 160, 84, (60, 90, 190), "полиция")
def _pr_police(p, c, v):
    _carbody(p, c, police=True)


@prop("ambulance", 160, 84, (246, 246, 250), "скорая")
def _pr_amb(p, c, v):
    _carbody(p, c, amb=True)


@prop("bus", 200, 90, (240, 190, 50), "автобус")
def _pr_bus(p, c, v):
    p.rect(4, 12, 196, 70, c, r=9)
    for i in range(6):
        p.rect(14 + i * 27, 22, 36 + i * 27, 42, (170, 214, 240), r=3, ow=1.0)
    p.rect(160, 22, 188, 62, (150, 200, 230), r=3, ow=1.0)
    p.rect(4, 52, 196, 60, _sh(c, 0.75), o=False)
    p.rect(190, 52, 198, 58, (255, 232, 130), o=False)
    _wheel(p, 44, 72, 12)
    _wheel(p, 150, 72, 12)


@prop("truck", 200, 90, (70, 120, 200), "грузовик")
def _pr_truck(p, c, v):
    p.rect(4, 14, 130, 66, (232, 232, 238), r=4)
    p.rect(4, 56, 130, 66, (160, 164, 176), o=False)
    p.poly([(134, 66), (134, 30), (166, 30), (190, 48), (196, 52), (196, 66)], c)
    p.poly([(140, 34), (140, 48), (178, 48), (164, 34)], (170, 214, 240), ow=1.0)
    p.rect(188, 54, 198, 60, (255, 232, 130), o=False)
    _wheel(p, 32, 72, 12)
    _wheel(p, 100, 72, 12)
    _wheel(p, 160, 72, 12)


@prop("moto", 130, 90, (40, 150, 220), "мотоцикл")
def _pr_moto(p, c, v):
    _wheel(p, 26, 70, 18)
    _wheel(p, 104, 70, 18)
    p.line([(26, 70), (50, 46), (84, 46), (104, 70)], 3, (60, 60, 72))
    p.poly([(40, 44), (82, 40), (88, 52), (52, 58)], c)
    p.rect(40, 36, 64, 44, (50, 50, 60), r=3)
    p.line([(84, 46), (92, 28), (102, 28)], 3, (60, 60, 72))
    p.ell(108, 38, 5, 5, (255, 232, 130))


@prop("bike", 130, 90, (230, 70, 70), "велосипед")
def _pr_bike(p, c, v):
    for x in (24, 106):
        p.ell(x, 66, 20, 20, (0, 0, 0, 0), ow=3)
        p.ell(x, 66, 3, 3, (60, 60, 72), o=False)
    p.line([(24, 66), (52, 66), (64, 36), (92, 36), (106, 66)], 3.5, c)
    p.line([(52, 66), (92, 36)], 3, c)
    p.line([(64, 36), (60, 28)], 3, (60, 60, 72))
    p.rect(50, 24, 70, 28, (50, 50, 60), r=2)
    p.line([(92, 36), (88, 22), (100, 22)], 3, (60, 60, 72))


@prop("plane", 170, 80, (240, 244, 250), "самолёт")
def _pr_plane(p, c, v):
    p.ell(86, 40, 70, 13, c)
    p.poly([(16, 34), (4, 14), (22, 14), (40, 32)], (220, 60, 60))
    p.poly([(70, 42), (110, 42), (88, 76), (62, 76)], _sh(c, 0.85))
    p.poly([(70, 34), (110, 34), (96, 10), (82, 10)], _sh(c, 0.92))
    for i in range(7):
        p.ell(54 + i * 14, 36, 3.2, 3.2, (130, 190, 230), o=False)
    p.ell(150, 40, 8, 6, (130, 190, 230), o=False)


@prop("helicopter", 160, 90, (70, 130, 90), "вертолёт")
def _pr_heli(p, c, v):
    p.ell(70, 52, 40, 20, c)
    p.rect(100, 46, 150, 56, c, r=4)
    p.poly([(140, 46), (148, 30), (154, 30), (150, 50)], _sh(c, 0.8))
    p.ell(48, 50, 16, 12, (170, 214, 240))
    p.line([(70, 32), (70, 24)], 3, _OL)
    p.line([(14, 24), (126, 24)], 3.5, (70, 70, 80))
    p.line([(40, 78), (100, 78)], 3, _OL)
    p.line([(54, 70), (50, 78)], 2.5, _OL)
    p.line([(86, 70), (90, 78)], 2.5, _OL)


@prop("tank", 170, 90, (96, 120, 70), "танк")
def _pr_tank(p, c, v):
    p.rect(8, 50, 160, 80, (60, 66, 56), r=14)
    for x in range(26, 150, 22):
        p.ell(x, 66, 8, 8, (96, 104, 90))
    p.rect(30, 34, 130, 54, c, r=6)
    p.rect(54, 16, 110, 38, _sh(c, 0.92), r=8)
    p.rect(106, 22, 170, 30, _sh(c, 0.7), r=3)
    p.ell(78, 26, 6, 6, _sh(c, 0.6))


@prop("ship", 180, 90, (60, 100, 170), "корабль")
def _pr_ship(p, c, v):
    p.poly([(10, 50), (170, 50), (150, 80), (34, 80)], c)
    p.rect(50, 28, 124, 50, (240, 240, 246), r=3)
    for i in range(5):
        p.ell(62 + i * 14, 38, 4, 4, (130, 190, 230), o=False)
    p.rect(84, 8, 104, 28, (220, 60, 60), r=2)
    p.line([(100, 8), (100, 2)], 3, _OL)
    p.line([(10, 86), (170, 86)], 3, (110, 170, 230))


@prop("train", 200, 80, (200, 70, 70), "поезд")
def _pr_train(p, c, v):
    p.rect(4, 18, 120, 64, c, r=5)
    p.poly([(120, 18), (150, 18), (192, 64), (120, 64)], _sh(c, 0.9))
    for i in range(5):
        p.rect(14 + i * 20, 26, 28 + i * 20, 42, (170, 214, 240), r=2, ow=1.0)
    p.poly([(130, 24), (146, 24), (166, 48), (130, 48)], (170, 214, 240), ow=1.0)
    p.rect(4, 52, 190, 58, _sh(c, 0.7), o=False)
    for x in (30, 60, 92, 146):
        _wheel(p, x, 68, 8)


@prop("rocket", 70, 130, (240, 244, 250), "ракета")
def _pr_rocket(p, c, v):
    p.poly([(35, 4), (54, 40), (54, 96), (16, 96), (16, 40)], c)
    p.poly([(35, 4), (47, 28), (23, 28)], (225, 60, 60))
    p.ell(35, 52, 9, 9, (130, 190, 230))
    p.poly([(16, 72), (2, 100), (16, 96)], (225, 60, 60))
    p.poly([(54, 72), (68, 100), (54, 96)], (225, 60, 60))
    p.poly([(24, 98), (46, 98), (35, 124)], (255, 170, 50), o=False)
    p.poly([(29, 98), (41, 98), (35, 114)], (255, 232, 120), o=False)


@prop("ufo", 150, 90, (150, 156, 176), "НЛО")
def _pr_ufo(p, c, v):
    p.ell(75, 32, 26, 22, (150, 230, 255))
    p.ell(75, 50, 68, 16, c)
    for i in range(5):
        p.ell(28 + i * 24, 52, 4.5, 4.5, (255, 232, 100), o=False)
    p.poly([(52, 64), (98, 64), (120, 88), (30, 88)], (255, 244, 170, 120), o=False)


# ------------------------------------------------------------ техника и вещи
@prop("phone", 64, 110, (36, 38, 50), "телефон")
def _pr_phone(p, c, v):
    p.rect(4, 4, 60, 106, c, r=10)
    mode = v or "chat"
    if mode == "call":
        p.rect(9, 12, 55, 98, (30, 40, 70), r=5, o=False)
        p.ell(32, 40, 10, 10, (150, 160, 190), o=False)
        p.ell(20, 82, 7, 7, (230, 70, 70), o=False)
        p.ell(44, 82, 7, 7, (70, 210, 110), o=False)
    elif mode == "map":
        p.rect(9, 12, 55, 98, (206, 226, 214), r=5, o=False)
        p.line([(12, 70), (30, 50), (52, 60)], 3, (250, 200, 60))
        p.ell(30, 50, 3.5, 3.5, (225, 60, 60), o=False)
    elif mode == "dark":
        p.rect(9, 12, 55, 98, (14, 16, 24), r=5, o=False)
    else:
        p.rect(9, 12, 55, 98, (226, 240, 252), r=5, o=False)
        p.rect(12, 20, 40, 32, (255, 255, 255), r=5)
        p.rect(24, 40, 52, 52, (80, 160, 250), r=5, o=False)
        p.rect(12, 60, 36, 72, (255, 255, 255), r=5)
        p.rect(26, 80, 52, 92, (80, 160, 250), r=5, o=False)
    p.rect(24, 6, 40, 9, (70, 72, 86), r=1, o=False)


@prop("laptop", 140, 90, (120, 126, 142), "ноутбук")
def _pr_laptop(p, c, v):
    p.rect(22, 8, 118, 62, (40, 44, 56), r=5)
    p.rect(27, 13, 113, 57, (70, 150, 240), r=2, o=False)
    p.line([(36, 24), (74, 24)], 2.5, (255, 255, 255))
    p.line([(36, 32), (96, 32)], 2.5, (200, 226, 255))
    p.line([(36, 40), (84, 40)], 2.5, (200, 226, 255))
    p.poly([(8, 66), (132, 66), (140, 80), (0, 80)], c)
    p.rect(52, 70, 88, 74, _sh(c, 0.7), r=2, o=False)


@prop("tv", 130, 100, (50, 54, 66), "телевизор")
def _pr_tv(p, c, v):
    p.rect(6, 6, 124, 78, c, r=7)
    p.rect(12, 12, 112, 72, (100, 180, 250), r=3, o=False)
    p.poly([(12, 72), (50, 12), (70, 12), (32, 72)], (255, 255, 255, 60), o=False)
    p.rect(40, 80, 90, 88, _sh(c, 0.8), r=2)
    p.rect(30, 88, 100, 94, _sh(c, 0.6), r=2)


@prop("cctv", 120, 90, (210, 214, 224), "камера наблюдения")
def _pr_cctv(p, c, v):
    p.rect(6, 6, 22, 70, _sh(c, 0.8), r=2)
    p.rect(18, 22, 100, 50, c, r=8)
    p.ell(98, 36, 12, 12, (40, 44, 56))
    p.ell(98, 36, 6, 6, (80, 150, 240), o=False)
    p.ell(30, 30, 3, 3, (240, 60, 60), o=False)
    p.line([(60, 50), (40, 66)], 3.5, (90, 94, 108))


@prop("camera", 110, 80, (46, 48, 60), "фотоаппарат")
def _pr_camera(p, c, v):
    p.rect(6, 22, 104, 72, c, r=8)
    p.rect(30, 12, 60, 24, c, r=3)
    p.ell(56, 48, 20, 20, (190, 196, 210))
    p.ell(56, 48, 13, 13, (30, 40, 70))
    p.ell(52, 44, 4, 4, (255, 255, 255), o=False)
    p.rect(84, 28, 98, 36, (250, 220, 90), r=2, o=False)


@prop("mic", 50, 110, (80, 84, 98), "микрофон")
def _pr_mic(p, c, v):
    p.ell(25, 26, 17, 21, (190, 196, 210))
    p.rect(14, 38, 36, 100, c, r=8)
    p.rect(12, 56, 38, 62, (230, 70, 70), o=False)


@prop("headphones", 100, 90, (60, 64, 80), "наушники")
def _pr_headphones(p, c, v):
    p.arc((12, 8, 88, 84), 180, 360, c, 7)
    p.rect(6, 44, 26, 82, (230, 70, 70), r=8)
    p.rect(74, 44, 94, 82, (230, 70, 70), r=8)


@prop("key", 100, 50, (240, 200, 50), "ключ")
def _pr_key(p, c, v):
    p.ell(22, 25, 17, 17, c)
    p.ell(22, 25, 6, 6, (0, 0, 0, 0))
    p.rect(36, 21, 94, 30, c, r=3)
    p.rect(72, 28, 80, 42, c, r=2)
    p.rect(84, 28, 92, 38, c, r=2)


@prop("lamp", 80, 120, (250, 214, 90), "лампа")
def _pr_lamp(p, c, v):
    p.poly([(14, 8), (66, 8), (80, 56), (0, 56)], c)
    p.rect(36, 56, 44, 104, (80, 84, 98), r=2)
    p.ell(40, 108, 24, 7, (60, 64, 76))


@prop("flashlight", 110, 50, (60, 64, 76), "фонарик")
def _pr_flash(p, c, v):
    p.rect(4, 14, 66, 36, c, r=5)
    p.poly([(66, 8), (92, 4), (92, 46), (66, 42)], (150, 156, 170))
    p.poly([(94, 4), (130, -4), (130, 54), (94, 46)], (255, 244, 170, 110), o=False)
    p.rect(20, 18, 30, 24, (230, 70, 70), o=False)


@prop("envelope", 100, 70, (252, 248, 236), "письмо")
def _pr_env(p, c, v):
    p.rect(4, 8, 96, 64, c, r=4)
    p.line([(6, 10), (50, 40), (94, 10)], 2, _OL)
    p.ell(50, 40, 6, 6, (225, 70, 70), o=False)


@prop("book", 90, 100, (70, 110, 200), "книга")
def _pr_book(p, c, v):
    p.rect(8, 6, 82, 94, c, r=4)
    p.rect(8, 6, 20, 94, _sh(c, 0.7), r=3)
    p.rect(30, 20, 72, 38, (252, 248, 236), r=2)
    p.line([(32, 56), (70, 56)], 2.5, (255, 255, 255))
    p.line([(32, 66), (62, 66)], 2.5, (255, 255, 255))


@prop("bag", 90, 100, (200, 120, 60), "сумка")
def _pr_bag(p, c, v):
    p.arc((24, 4, 66, 50), 180, 360, _OL, 3.5)
    p.rect(8, 28, 82, 94, c, r=10)
    p.rect(8, 42, 82, 50, _sh(c, 0.75), o=False)
    p.rect(38, 44, 52, 58, (240, 210, 90), r=2)


@prop("money", 120, 80, (90, 190, 100), "деньги")
def _pr_money(p, c, v):
    for i in range(3):
        p.rect(10 + i * 4, 40 - i * 12, 100 + i * 4, 76 - i * 12, _sh(c, 0.9 + i * 0.05), r=3)
    p.ell(60, 32, 14, 14, (250, 230, 130))
    p.text(60, 32, "$", 16, (130, 100, 20))


@prop("gift", 90, 100, (225, 70, 90), "подарок")
def _pr_gift(p, c, v):
    p.rect(8, 40, 82, 94, c, r=3)
    p.rect(4, 26, 86, 44, _sh(c, 1.1), r=3)
    p.rect(38, 26, 52, 94, (250, 222, 90), o=False)
    p.ell(30, 18, 14, 10, (250, 222, 90))
    p.ell(60, 18, 14, 10, (250, 222, 90))


@prop("cake", 100, 100, (250, 190, 210), "торт")
def _pr_cake(p, c, v):
    p.rect(8, 50, 92, 92, (240, 200, 150), r=6)
    p.rect(4, 38, 96, 58, c, r=8)
    for x in (24, 50, 76):
        p.rect(x - 3, 16, x + 3, 38, (110, 190, 240), r=1)
        p.poly([(x, 4), (x - 4, 14), (x + 4, 14)], (255, 190, 50), o=False)
    p.ell(30, 62, 6, 6, (225, 60, 80), o=False)
    p.ell(70, 62, 6, 6, (225, 60, 80), o=False)


@prop("trophy", 90, 110, (250, 210, 70), "кубок")
def _pr_trophy(p, c, v):
    p.poly([(14, 8), (76, 8), (68, 50), (22, 50)], c)
    p.arc((-4, 10, 26, 40), 90, 270, c, 5)
    p.arc((64, 10, 94, 40), 270, 90, c, 5)
    p.rect(40, 50, 50, 78, _sh(c, 0.85), o=True)
    p.rect(20, 78, 70, 100, (120, 80, 50), r=3)
    p.rect(26, 84, 64, 94, c, r=1, o=False)


@prop("cup", 80, 80, (250, 250, 250), "чашка")
def _pr_cup(p, c, v):
    p.rect(8, 16, 56, 66, c, r=8)
    p.arc((46, 24, 74, 56), 270, 90, _OL, 3.5)
    p.rect(10, 18, 54, 28, (120, 80, 50), r=5, o=False)
    p.line([(24, 8), (28, 2)], 2, (200, 200, 210))


@prop("beer", 70, 100, (250, 190, 50), "пиво")
def _pr_beer(p, c, v):
    p.rect(8, 10, 52, 92, (250, 190, 50), r=5)
    p.rect(8, 6, 52, 26, (252, 252, 248), r=7)
    p.arc((46, 28, 70, 70), 270, 90, _OL, 4)
    p.line([(20, 38), (20, 80)], 2, (255, 226, 140))


@prop("bottle", 50, 110, (80, 160, 90), "бутылка")
def _pr_bottle(p, c, v):
    p.rect(18, 4, 32, 34, c, r=4)
    p.rect(6, 30, 44, 104, c, r=10)
    p.rect(10, 56, 40, 82, (252, 248, 236), r=2, o=False)
    p.rect(17, 2, 33, 8, (210, 180, 70), r=2)


@prop("burger", 100, 90, (230, 170, 80), "бургер")
def _pr_burger(p, c, v):
    p.pie((6, 10, 94, 66), 180, 360, c)
    p.rect(4, 42, 96, 52, (110, 190, 70), r=5)
    p.rect(8, 50, 92, 62, (120, 70, 44), r=5)
    p.rect(4, 62, 96, 70, (255, 214, 80), r=4)
    p.rect(8, 68, 92, 82, c, r=7)


@prop("pizza", 100, 100, (250, 200, 80), "пицца")
def _pr_pizza(p, c, v):
    p.poly([(10, 14), (90, 14), (50, 94)], (230, 170, 90))
    p.poly([(16, 20), (84, 20), (50, 84)], c)
    for x, y in ((40, 34), (60, 38), (50, 56), (46, 70)):
        p.ell(x, y, 6, 6, (210, 70, 60))


@prop("apple", 80, 90, (225, 60, 60), "яблоко")
def _pr_apple(p, c, v):
    p.ell(28, 52, 24, 28, c)
    p.ell(52, 52, 24, 28, c)
    p.line([(40, 26), (44, 8)], 3, (110, 70, 40))
    p.poly([(44, 14), (62, 6), (58, 22)], (90, 190, 80))
    p.ell(26, 44, 5, 8, (255, 255, 255, 110), o=False)


@prop("house", 130, 120, (230, 200, 150), "дом")
def _pr_house(p, c, v):
    p.rect(14, 50, 116, 112, c, r=3)
    p.poly([(4, 52), (65, 6), (126, 52)], (200, 80, 70))
    p.rect(54, 70, 78, 112, (130, 84, 56), r=3)
    p.rect(24, 62, 46, 84, (170, 214, 240), r=2)
    p.rect(88, 62, 108, 84, (170, 214, 240), r=2)
    p.rect(88, 14, 100, 34, (150, 90, 70), r=1)


@prop("building", 100, 150, (130, 160, 200), "здание")
def _pr_building(p, c, v):
    p.rect(8, 6, 92, 146, c, r=3)
    for r_ in range(8):
        for c_ in range(4):
            lit = (r_ * 3 + c_ * 5) % 4 != 0
            p.rect(16 + c_ * 19, 14 + r_ * 16, 28 + c_ * 19, 24 + r_ * 16, (255, 226, 130) if lit else (80, 100, 140), o=False)
    p.rect(38, 124, 62, 146, (70, 80, 100), r=1)


@prop("door", 70, 120, (150, 96, 60), "дверь")
def _pr_door(p, c, v):
    p.rect(6, 4, 64, 116, c, r=4)
    p.rect(14, 14, 56, 54, _sh(c, 0.85), r=2)
    p.rect(14, 62, 56, 104, _sh(c, 0.85), r=2)
    p.ell(54, 64, 4, 4, (250, 214, 90))


@prop("window", 90, 100, (170, 214, 240), "окно")
def _pr_window(p, c, v):
    p.rect(6, 6, 84, 94, (250, 250, 250), r=4)
    p.rect(12, 12, 78, 88, c, r=2)
    p.line([(45, 12), (45, 88)], 3, (250, 250, 250))
    p.line([(12, 50), (78, 50)], 3, (250, 250, 250))


@prop("chair", 80, 110, (170, 110, 70), "стул")
def _pr_chair(p, c, v):
    p.rect(14, 4, 62, 54, c, r=4)
    p.rect(8, 50, 72, 64, _sh(c, 0.9), r=3)
    for x in (12, 62):
        p.rect(x, 62, x + 8, 106, _sh(c, 0.7), r=1)


@prop("table", 130, 90, (170, 116, 72), "стол")
def _pr_table(p, c, v):
    p.rect(6, 10, 124, 26, c, r=4)
    for x in (16, 106):
        p.rect(x, 24, x + 8, 84, _sh(c, 0.75), r=1)


@prop("bed", 150, 90, (90, 130, 220), "кровать")
def _pr_bed(p, c, v):
    p.rect(4, 30, 146, 70, (150, 100, 66), r=4)
    p.rect(8, 8, 22, 80, (130, 86, 56), r=3)
    p.rect(12, 34, 142, 62, c, r=6)
    p.rect(16, 26, 54, 42, (252, 252, 250), r=7)
    p.rect(138, 30, 146, 80, (130, 86, 56), r=2)


@prop("sofa", 150, 90, (200, 90, 100), "диван")
def _pr_sofa(p, c, v):
    p.rect(14, 12, 136, 54, _sh(c, 0.85), r=12)
    p.rect(4, 34, 40, 74, c, r=9)
    p.rect(110, 34, 146, 74, c, r=9)
    p.rect(30, 38, 120, 66, c, r=8)
    p.rect(14, 74, 24, 84, (100, 70, 50), r=1)
    p.rect(126, 74, 136, 84, (100, 70, 50), r=1)


@prop("tree", 100, 140, (70, 160, 80), "дерево")
def _pr_tree(p, c, v):
    p.rect(42, 70, 58, 134, (120, 80, 50), r=3)
    p.ell(50, 40, 38, 32, c)
    p.ell(30, 60, 24, 22, _sh(c, 0.92))
    p.ell(70, 60, 24, 22, _sh(c, 1.08))


@prop("flag", 100, 130, (225, 60, 60), "флаг")
def _pr_flag(p, c, v):
    p.rect(14, 6, 20, 124, (190, 190, 200), r=2)
    p.poly([(20, 10), (88, 20), (80, 44), (88, 68), (20, 58)], c)


@prop("gravestone", 80, 110, (170, 176, 190), "надгробие")
def _pr_grave(p, c, v):
    p.rect(8, 22, 72, 104, c, r=4)
    p.pie((8, 4, 72, 44), 180, 360, c)
    p.rect(36, 34, 44, 66, _sh(c, 0.6), o=False)
    p.rect(28, 44, 52, 52, _sh(c, 0.6), o=False)
    p.ell(40, 106, 38, 6, (70, 110, 70), o=False)


@prop("coffin", 70, 130, (120, 76, 50), "гроб")
def _pr_coffin(p, c, v):
    p.poly([(22, 4), (48, 4), (66, 38), (52, 124), (18, 124), (4, 38)], c)
    p.line([(35, 20), (35, 90)], 3, _sh(c, 0.6))
    p.line([(22, 40), (48, 40)], 3, _sh(c, 0.6))


@prop("pumpkin", 100, 90, (250, 140, 40), "тыква")
def _pr_pumpkin(p, c, v):
    p.ell(30, 54, 28, 32, _sh(c, 0.92))
    p.ell(70, 54, 28, 32, _sh(c, 0.92))
    p.ell(50, 54, 28, 34, c)
    p.rect(46, 12, 54, 26, (90, 150, 60), r=2)
    p.poly([(34, 46), (42, 46), (38, 38)], (60, 30, 10), o=False)
    p.poly([(58, 46), (66, 46), (62, 38)], (60, 30, 10), o=False)
    p.poly([(36, 62), (64, 62), (58, 72), (50, 66), (42, 72)], (60, 30, 10), o=False)


@prop("campfire", 100, 100, (255, 150, 40), "костёр")
def _pr_fire(p, c, v):
    p.line([(14, 86), (86, 70)], 9, (110, 70, 44))
    p.line([(14, 70), (86, 86)], 9, (130, 86, 54))
    p.poly([(50, 8), (74, 50), (68, 76), (32, 76), (26, 50)], c)
    p.poly([(50, 30), (64, 58), (60, 74), (40, 74), (36, 58)], (255, 214, 80), o=False)


@prop("tent", 130, 90, (230, 150, 60), "палатка")
def _pr_tent(p, c, v):
    p.poly([(6, 82), (65, 6), (124, 82)], c)
    p.poly([(50, 82), (65, 38), (80, 82)], (60, 50, 44))
    p.line([(65, 6), (65, 38)], 2, _OL)


@prop("yurt", 140, 100, (246, 240, 228), "юрта")
def _pr_yurt(p, c, v):
    p.rect(14, 46, 126, 90, c, r=2)
    p.pie((4, 4, 136, 100), 180, 360, c)
    p.rect(14, 40, 126, 50, (60, 120, 180), o=False)
    p.rect(56, 56, 84, 90, (130, 70, 46), r=2)
    p.ell(70, 6, 14, 5, (180, 150, 110))
    for i in range(1, 6):
        p.line([(70, 6), (14 + i * 22, 46)], 1.2, (190, 176, 150))


@prop("shield", 80, 100, (70, 110, 200), "щит")
def _pr_shield(p, c, v):
    p.poly([(6, 8), (74, 8), (74, 50), (40, 96), (6, 50)], c)
    p.poly([(14, 16), (66, 16), (66, 48), (40, 84), (14, 48)], _sh(c, 1.2))
    p.ell(40, 40, 10, 10, (250, 214, 90), o=False)


@prop("crown", 100, 80, (250, 210, 70), "корона")
def _pr_crown(p, c, v):
    p.poly([(6, 70), (6, 20), (28, 44), (50, 10), (72, 44), (94, 20), (94, 70)], c)
    p.rect(6, 62, 94, 74, _sh(c, 0.85), r=2)
    for x, col in ((28, (225, 60, 60)), (50, (80, 160, 240)), (72, (90, 200, 110))):
        p.ell(x, 66, 4, 4, col, o=False)


@prop("skull", 90, 100, (240, 236, 220), "череп")
def _pr_skull(p, c, v):
    p.ell(45, 42, 36, 34, c)
    p.rect(26, 62, 64, 92, c, r=6)
    for x in (32, 58):
        p.ell(x, 44, 9, 11, (30, 26, 32), o=False)
    p.poly([(45, 54), (40, 64), (50, 64)], (60, 52, 56), o=False)
    for x in (32, 40, 48, 56):
        p.line([(x, 76), (x, 90)], 1.6, _OL)


@prop("bomb", 90, 100, (50, 52, 64), "бомба")
def _pr_bomb(p, c, v):
    p.ell(44, 60, 34, 34, c)
    p.rect(36, 18, 52, 32, (130, 134, 150), r=3)
    p.line([(46, 18), (58, 6), (70, 10)], 3, (200, 170, 100))
    p.ell(72, 8, 6, 6, (255, 190, 60), o=False)
    p.ell(34, 48, 7, 10, (255, 255, 255, 90), o=False)


@prop("heart3d", 100, 90, (235, 60, 90), "сердце")
def _pr_heart(p, c, v):
    p.ell(32, 30, 24, 24, c)
    p.ell(68, 30, 24, 24, c)
    p.poly([(10, 42), (90, 42), (50, 86)], c, o=False)
    p.line([(10, 42), (50, 86), (90, 42)], 1.3, _OL)
    p.ell(26, 24, 6, 8, (255, 255, 255, 120), o=False)


# ------------------------------------------------------------ животные
QUAD = {
    "dog": dict(c=(196, 136, 84), belly=(238, 208, 172), ear="flop", tail="up", snout=1.0, ru="собака"),
    "cat": dict(c=(238, 152, 72), ear="point", tail="curl", snout=0.45, stripes=True, small=True, ru="кошка"),
    "horse": dict(c=(150, 94, 58), neck=1.0, ear="point", mane=(40, 28, 24), tail="long", snout=1.2, legs=1.3, ru="лошадь"),
    "cow": dict(c=(246, 246, 246), spots=(44, 44, 50), ear="side", horn=True, snout=1.0, ru="корова"),
    "sheep": dict(c=(248, 246, 240), wool=True, face=(66, 56, 54), ear="side", snout=0.8, ru="овца"),
    "pig": dict(c=(246, 172, 182), ear="point", snout=1.0, tail="curl", short=True, ru="свинья"),
    "camel": dict(c=(216, 172, 104), neck=1.15, hump=2, ear="small", tail="small", snout=1.0, legs=1.3, ru="верблюд"),
    "wolf": dict(c=(132, 138, 152), belly=(214, 218, 226), ear="point", tail="long", snout=1.35, ru="волк"),
    "bear": dict(c=(114, 74, 48), ear="round", tail="small", snout=0.8, big=True, ru="медведь"),
    "lion": dict(c=(224, 172, 82), mane=(150, 86, 42), ear="round", tail="tuft", snout=0.8, ru="лев"),
    "elephant": dict(c=(154, 162, 178), ear="big", trunk=True, big=True, tail="small", ru="слон"),
    "fox": dict(c=(238, 128, 50), belly=(255, 244, 230), ear="point", tail="fluffy", snout=1.25, ru="лиса"),
    "deer": dict(c=(186, 132, 82), neck=0.9, ear="point", antler=True, legs=1.3, spots=(255, 240, 220), snout=1.0, ru="олень"),
    "rabbit": dict(c=(240, 234, 228), ear="long", tail="pom", small=True, snout=0.5, ru="заяц"),
    "goat": dict(c=(238, 232, 222), ear="side", horn=True, beard=True, snout=0.9, ru="коза"),
    "mouse": dict(c=(172, 172, 184), ear="biground", tail="whip", small=True, snout=0.8, ru="мышь"),
}


def _quad(p, q, c):
    big = 1.18 if q.get("big") else (0.8 if q.get("small") else 1.0)
    legs = q.get("legs", 1.0) * (0.78 if q.get("short") else 1.0)
    ly = 92
    by = ly - 30 * legs - 14 * big * 0.4
    bx = 60
    belly = q.get("belly", _sh(c, 0.9))
    cdk = _sh(c, 0.78)
    neck = q.get("neck", 0)
    hx, hy = 98 + neck * 4, by - 14 - neck * 24
    # хвост
    tl = q.get("tail")
    if tl == "up":
        p.line([(30, by - 4), (16, by - 28)], 5, c)
    elif tl == "curl":
        p.arc((12, by - 30, 40, by - 4), 180, 360, c, 4)
    elif tl == "long":
        p.line([(28, by), (14, by + 30)], 6, q.get("mane", cdk))
    elif tl == "fluffy":
        p.ell(18, by - 6, 14, 8, c)
        p.ell(10, by - 6, 6, 5, (255, 255, 255))
    elif tl == "tuft":
        p.line([(28, by), (12, by + 16)], 3, c)
        p.ell(12, by + 18, 5, 6, q.get("mane", cdk))
    elif tl == "small":
        p.ell(26, by - 2, 5, 5, cdk)
    elif tl == "pom":
        p.ell(26, by - 2, 7, 7, (255, 255, 255))
    elif tl == "whip":
        p.line([(28, by), (12, by + 14), (4, by + 10)], 2.2, cdk)
    # задние ноги
    for x in (38, 50):
        p.rect(x - 5, by + 4, x + 5, ly, cdk, r=3)
    # тело
    if q.get("wool"):
        for dx, dy in ((-24, 0), (-8, -8), (10, -8), (26, 0), (-14, 10), (10, 10), (0, 0)):
            p.ell(bx + dx, by + dy, 20, 18, c)
    else:
        p.ell(bx, by, 36 * big, 22 * big, c)
        p.ell(bx, by + 8 * big, 28 * big, 12 * big, belly, o=False)
    if q.get("hump"):
        for i in range(int(q["hump"])):
            p.ell(bx - 10 + i * 30, by - 22, 12, 14, c)
    if q.get("spots"):
        p.ell(bx - 12, by - 6, 9, 7, q["spots"], o=False)
        p.ell(bx + 14, by + 2, 8, 6, q["spots"], o=False)
    if q.get("stripes"):
        for i in range(4):
            p.line([(bx - 20 + i * 12, by - 18), (bx - 18 + i * 12, by - 6)], 2.6, _sh(c, 0.6))
    # передние ноги
    for x in (72, 84):
        p.rect(x - 5, by + 4, x + 5, ly, c, r=3)
        p.rect(x - 6, ly - 5, x + 6, ly, cdk, r=2, o=False)
    # шея и голова
    if neck:
        p.poly([(80, by - 6), (92, by - 10), (hx + 2, hy + 6), (hx - 14, hy + 10)], c)
    hr = 13 * big
    if q.get("mane") and q.get("tail") != "long":
        p.ell(hx - 4, hy + 2, hr + 8, hr + 8, q["mane"])
    elif q.get("mane"):
        p.poly([(hx - 14, hy - 10), (hx - 2, hy - 14), (hx - 6, hy + 20), (hx - 24, hy + 24)], q["mane"])
    p.ell(hx, hy, hr, hr * 0.92, c)
    sn = q.get("snout", 1.0)
    if q.get("trunk"):
        p.line([(hx + 8, hy + 4), (hx + 22, hy + 22), (hx + 14, hy + 38)], 9, c)
        p.ell(hx - 6, hy + 4, 18, 22, _sh(c, 0.88))
        p.ell(hx, hy, hr, hr * 0.92, c)
    else:
        p.ell(hx + hr * 0.7, hy + 4, hr * 0.7 * sn, hr * 0.5 * (1 if sn < 1.1 else 0.8), q.get("face", _sh(c, 1.06)))
        p.ell(hx + hr * 0.7 + hr * 0.55 * sn, hy + 2, 3.2, 2.6, (40, 30, 34), o=False)
    if q.get("face"):
        p.ell(hx, hy, hr * 0.95, hr * 0.85, q["face"])
    p.ell(hx + 3, hy - 4, 3.0, 3.4, (255, 255, 255), o=False)
    p.ell(hx + 4, hy - 4, 1.6, 2, (20, 20, 28), o=False)
    ear = q.get("ear")
    if ear == "flop":
        p.ell(hx - 8, hy - 2, 6, 11, cdk)
    elif ear == "point":
        p.poly([(hx - 8, hy - 10), (hx - 5, hy - 26), (hx + 3, hy - 12)], c)
    elif ear == "side":
        p.ell(hx - 12, hy - 6, 11, 5, c)
    elif ear == "round":
        p.ell(hx - 7, hy - 12, 6, 6, c)
    elif ear == "biground":
        p.ell(hx - 6, hy - 14, 11, 11, _sh(c, 1.08))
    elif ear == "long":
        p.ell(hx - 4, hy - 26, 5, 18, c)
        p.ell(hx + 7, hy - 26, 5, 17, c)
    elif ear == "small":
        p.ell(hx - 6, hy - 12, 4, 6, c)
    elif ear == "big":
        p.ell(hx - 14, hy - 2, 16, 20, _sh(c, 0.9))
    if q.get("horn"):
        for dx in (-5, 5):
            p.poly([(hx + dx - 3, hy - 12), (hx + dx + 6, hy - 26), (hx + dx + 2, hy - 10)], (246, 236, 200))
    if q.get("antler"):
        for dx in (-5, 4):
            p.line([(hx + dx, hy - 12), (hx + dx - 2, hy - 28), (hx + dx - 10, hy - 36)], 2.4, (130, 90, 60))
            p.line([(hx + dx - 2, hy - 28), (hx + dx + 8, hy - 36)], 2.4, (130, 90, 60))
    if q.get("beard"):
        p.poly([(hx + 8, hy + 12), (hx + 14, hy + 12), (hx + 11, hy + 24)], (240, 236, 226))


def _mk_quad(name):
    q = QUAD[name]

    def fn(p, c, v):
        _quad(p, q, c)
    return fn


for _n, _q in QUAD.items():
    PROP_DEF[_n] = (140, 100, _mk_quad(_n), _q["c"], _q["ru"])

BIRDS = {
    "bird": dict(c=(90, 170, 240), belly=(240, 244, 252), beak=(250, 180, 60), ru="птица"),
    "eagle": dict(c=(130, 90, 56), head=(250, 250, 250), beak=(250, 200, 50), big=True, ru="орёл"),
    "chicken": dict(c=(250, 250, 250), comb=(225, 50, 50), beak=(250, 180, 60), ru="курица"),
    "penguin": dict(c=(40, 44, 60), belly=(250, 250, 252), beak=(250, 160, 50), up=True, ru="пингвин"),
    "owl": dict(c=(150, 110, 76), belly=(230, 206, 170), beak=(250, 190, 60), eyes=True, tufts=True, ru="сова"),
    "duck": dict(c=(250, 214, 70), beak=(250, 140, 50), flat=True, ru="утка"),
}


def _mk_bird(name):
    b = BIRDS[name]

    def fn(p, c, v):
        belly = b.get("belly", _sh(c, 1.1))
        ty = 90
        up = b.get("up") or b.get("tufts")
        if up:
            p.ell(50, 62, 30, 34, c)
            p.ell(50, 68, 20, 26, belly, o=False)
            hx, hy = 50, 26
            p.poly([(32, 90), (50, 96), (68, 90), (60, 98), (40, 98)], b["beak"])
        else:
            p.poly([(10, 54), (-2, 44), (4, 66)], _sh(c, 0.8))
            p.ell(46, 58, 32, 24, c)
            p.ell(46, 66, 22, 14, belly, o=False)
            p.line([(42, 80), (42, ty)], 3, (230, 150, 60))
            p.line([(56, 80), (56, ty)], 3, (230, 150, 60))
            hx, hy = 72, 34
        if b.get("tufts"):
            p.poly([(hx - 20, hy - 10), (hx - 16, hy - 26), (hx - 6, hy - 14)], c)
            p.poly([(hx + 20, hy - 10), (hx + 16, hy - 26), (hx + 6, hy - 14)], c)
        hc = b.get("head", c)
        p.ell(hx, hy, 19 if up else 17, 19 if up else 17, hc)
        if b.get("comb"):
            for dx in (-6, 0, 6):
                p.ell(hx + dx, hy - 18, 5, 6, b["comb"])
        if b.get("eyes"):
            for dx in (-9, 9):
                p.ell(hx + dx, hy - 2, 9, 9, (255, 246, 210))
                p.ell(hx + dx, hy - 2, 4, 4, (30, 26, 30), o=False)
        else:
            p.ell(hx + (2 if not up else -7), hy - 3, 3.2, 3.6, (255, 255, 255), o=False)
            p.ell(hx + (3 if not up else -6), hy - 3, 1.8, 2.2, (20, 20, 28), o=False)
            if up:
                p.ell(hx + 7, hy - 3, 3.2, 3.6, (255, 255, 255), o=False)
                p.ell(hx + 8, hy - 3, 1.8, 2.2, (20, 20, 28), o=False)
        if up:
            p.poly([(hx - 6, hy + 4), (hx + 6, hy + 4), (hx, hy + 14)], b["beak"])
        else:
            p.poly([(hx + 14, hy), (hx + 30, hy + 4), (hx + 14, hy + 10)], b["beak"])
        wing = _sh(c, 0.8) if not b.get("big") else _sh(c, 0.7)
        p.ell(42 if not up else 26, 58, 18 if not b.get("big") else 24, 12 if not up else 20, wing)
    return fn


for _n, _b in BIRDS.items():
    PROP_DEF[_n] = (100, 100, _mk_bird(_n), _b["c"], _b["ru"])


@prop("fish", 110, 70, (250, 150, 60), "рыба")
def _pr_fish(p, c, v):
    p.poly([(8, 34), (-4, 10), (-4, 58)], _sh(c, 0.85))
    p.ell(54, 34, 44, 24, c)
    p.ell(54, 40, 32, 12, _sh(c, 1.15), o=False)
    p.ell(78, 28, 5, 5, (255, 255, 255))
    p.ell(79, 28, 2.4, 2.4, (20, 20, 28), o=False)
    p.arc((38, 20, 62, 46), 280, 80, _OL, 1.4)
    p.poly([(44, 14), (60, 14), (54, 4)], _sh(c, 0.8))


@prop("shark", 150, 80, (120, 140, 170), "акула")
def _pr_shark(p, c, v):
    p.poly([(8, 40), (-2, 14), (24, 38)], _sh(c, 0.85))
    p.ell(78, 44, 66, 22, c)
    p.ell(84, 54, 52, 12, (240, 246, 250), o=False)
    p.poly([(66, 26), (90, 26), (76, 2)], _sh(c, 0.85))
    p.ell(124, 40, 4, 4, (255, 255, 255))
    p.ell(125, 40, 2, 2, (20, 20, 28), o=False)
    for x in range(110, 140, 6):
        p.poly([(x, 54), (x + 3, 54), (x + 1.5, 60)], (255, 255, 255), o=False)


@prop("snake", 120, 80, (90, 180, 90), "змея")
def _pr_snake(p, c, v):
    pts = [(10, 66), (30, 46), (50, 70), (70, 46), (92, 62), (104, 40)]
    p.line(pts, 14, _OL)
    p.line(pts, 11, c)
    p.ell(106, 34, 11, 9, c)
    p.ell(109, 31, 3, 3, (255, 255, 255), o=False)
    p.line([(114, 36), (124, 38), (128, 34)], 1.6, (230, 50, 70))


@prop("spider", 110, 90, (50, 44, 60), "паук")
def _pr_spider(p, c, v):
    for s in (-1, 1):
        for i in range(4):
            y0 = 44 + i * 4
            p.line([(55 + s * 10, y0), (55 + s * 34, 14 + i * 14), (55 + s * 50, 60 + i * 8 - 8)], 3, c)
    p.ell(55, 56, 24, 22, c)
    p.ell(55, 34, 13, 12, _sh(c, 1.2))
    for dx in (-5, 5):
        p.ell(55 + dx, 32, 3.6, 4.2, (255, 255, 255), o=False)
        p.ell(55 + dx, 33, 1.8, 2.2, (200, 30, 30), o=False)


@prop("ant", 120, 80, (176, 80, 44), "муравей")
def _pr_ant(p, c, v):
    for i in range(3):
        x = 44 + i * 14
        p.line([(x, 46), (x - 8, 70)], 2.6, _sh(c, 0.7))
        p.line([(x, 46), (x + 6, 72)], 2.6, _sh(c, 0.7))
    p.ell(30, 44, 24, 17, c)
    p.ell(60, 42, 11, 10, c)
    p.ell(86, 36, 16, 15, c)
    p.line([(92, 24), (104, 10), (110, 12)], 2.4, _sh(c, 0.7))
    p.line([(84, 24), (88, 8), (96, 6)], 2.4, _sh(c, 0.7))
    p.ell(92, 34, 5, 6, (255, 255, 255))
    p.ell(93, 35, 2.4, 3, (20, 20, 28), o=False)
    p.arc((88, 38, 100, 50), 20, 150, _OL, 1.4)


@prop("bee", 100, 90, (250, 210, 50), "пчела")
def _pr_bee(p, c, v):
    p.ell(34, 22, 18, 12, (200, 230, 255, 200))
    p.ell(58, 18, 18, 12, (200, 230, 255, 200))
    p.ell(46, 56, 30, 22, c)
    for x in (34, 46, 58):
        p.rect(x - 3, 38, x + 3, 74, (40, 36, 40), o=False)
    p.ell(80, 52, 13, 12, c)
    p.ell(84, 49, 3, 3.4, (255, 255, 255), o=False)
    p.poly([(14, 56), (2, 58), (14, 62)], (40, 36, 40))


@prop("frog", 110, 80, (90, 190, 80), "лягушка")
def _pr_frog(p, c, v):
    p.ell(55, 52, 40, 26, c)
    p.ell(55, 62, 26, 12, (230, 240, 190), o=False)
    for dx in (-22, 22):
        p.ell(55 + dx, 24, 12, 12, c)
        p.ell(55 + dx, 24, 6, 7, (255, 255, 255), o=False)
        p.ell(55 + dx, 25, 3, 4, (20, 20, 28), o=False)
    p.arc((36, 40, 74, 64), 20, 160, _OL, 1.6)
    p.ell(16, 70, 14, 7, _sh(c, 0.85))
    p.ell(94, 70, 14, 7, _sh(c, 0.85))


@prop("bat", 130, 70, (80, 70, 100), "летучая мышь")
def _pr_bat(p, c, v):
    p.poly([(60, 34), (30, 8), (8, 24), (20, 28), (14, 44), (32, 38), (44, 52)], _sh(c, 0.85))
    p.poly([(70, 34), (100, 8), (122, 24), (110, 28), (116, 44), (98, 38), (86, 52)], _sh(c, 0.85))
    p.ell(65, 40, 12, 16, c)
    p.poly([(56, 28), (58, 14), (64, 26)], c)
    p.poly([(74, 28), (72, 14), (66, 26)], c)
    for dx in (-4, 4):
        p.ell(65 + dx, 38, 2.6, 3, (255, 90, 90), o=False)


@prop("dragon", 170, 110, (90, 190, 110), "дракон")
def _pr_dragon(p, c, v):
    p.poly([(60, 46), (36, 4), (100, 36)], (230, 90, 90))
    p.poly([(64, 54), (110, 8), (110, 56)], (240, 120, 100))
    p.line([(26, 78), (4, 92), (-4, 80)], 9, c)
    p.ell(66, 70, 40, 24, c)
    p.ell(70, 80, 28, 12, (246, 226, 150), o=False)
    p.line([(96, 56), (116, 36)], 17, c)
    p.ell(122, 32, 17, 13, c)
    p.ell(138, 36, 11, 7, _sh(c, 1.1))
    p.ell(124, 26, 3.4, 4, (255, 240, 120), o=False)
    p.poly([(116, 18), (120, 6), (126, 18)], (250, 230, 190))
    for x in (46, 84):
        p.rect(x - 6, 82, x + 6, 104, _sh(c, 0.85), r=3)
    p.poly([(142, 40), (162, 30), (152, 44)], (255, 170, 50), o=False)


@prop("dino", 160, 100, (110, 190, 120), "динозавр")
def _pr_dino(p, c, v):
    p.poly([(26, 66), (-2, 84), (30, 80)], c)
    p.ell(66, 62, 38, 26, c)
    p.poly([(90, 50), (120, 12), (136, 20), (116, 60)], c)
    p.ell(130, 22, 18, 13, c)
    p.ell(124, 16, 3.6, 4, (255, 255, 255), o=False)
    p.ell(125, 17, 1.8, 2, (20, 20, 28), o=False)
    for i in range(5):
        p.poly([(44 + i * 12, 40 - i * 2), (50 + i * 12, 26 - i * 2), (56 + i * 12, 40 - i * 2)], (250, 170, 70))
    for x in (52, 78):
        p.rect(x - 7, 76, x + 7, 98, _sh(c, 0.85), r=3)
    p.ell(98, 66, 8, 3, c, o=False)


@prop("monkey", 100, 120, (150, 100, 66), "обезьяна")
def _pr_monkey(p, c, v):
    p.arc((60, 70, 110, 116), 270, 90, c, 5)
    p.ell(48, 80, 26, 30, c)
    p.ell(48, 86, 16, 20, (232, 200, 160), o=False)
    p.ell(48, 34, 22, 21, c)
    p.ell(28, 34, 9, 9, c)
    p.ell(68, 34, 9, 9, c)
    p.ell(48, 40, 15, 13, (232, 200, 160))
    for dx in (-6, 6):
        p.ell(48 + dx, 33, 2.6, 3, (20, 20, 28), o=False)
    p.arc((40, 40, 56, 52), 20, 160, _OL, 1.4)
    p.line([(26, 70), (12, 92)], 7, c)
    p.line([(70, 70), (86, 92)], 7, c)


@prop("turtle", 120, 80, (90, 170, 90), "черепаха")
def _pr_turtle(p, c, v):
    p.ell(104, 46, 12, 10, c)
    p.ell(108, 43, 2.6, 3, (20, 20, 28), o=False)
    for x in (34, 78):
        p.ell(x, 68, 9, 8, c)
    p.pie((18, 12, 98, 78), 180, 360, _sh(c, 0.7))
    p.line([(30, 46), (86, 46)], 1.6, _OL)
    p.line([(58, 18), (58, 46)], 1.6, _OL)
    p.ell(58, 38, 8, 6, _sh(c, 0.85), o=False)


@prop("butterfly", 100, 80, (240, 120, 200), "бабочка")
def _pr_butterfly(p, c, v):
    p.ell(30, 28, 24, 20, c)
    p.ell(70, 28, 24, 20, c)
    p.ell(34, 54, 17, 15, _sh(c, 0.85))
    p.ell(66, 54, 17, 15, _sh(c, 0.85))
    p.ell(30, 28, 8, 7, (255, 255, 255, 160), o=False)
    p.ell(70, 28, 8, 7, (255, 255, 255, 160), o=False)
    p.ell(50, 40, 5, 24, (50, 40, 50))
    p.line([(48, 18), (40, 6)], 1.6, (50, 40, 50))
    p.line([(52, 18), (60, 6)], 1.6, (50, 40, 50))


@prop("crocodile", 170, 70, (90, 150, 80), "крокодил")
def _pr_croc(p, c, v):
    p.poly([(4, 34), (30, 26), (30, 50)], c)
    p.rect(24, 20, 118, 52, c, r=10)
    p.rect(112, 26, 166, 44, c, r=6)
    p.rect(112, 40, 166, 48, (240, 236, 200), r=3, o=False)
    for x in range(118, 162, 8):
        p.poly([(x, 40), (x + 3, 40), (x + 1.5, 46)], (255, 255, 255), o=False)
    p.ell(112, 22, 6, 6, (255, 240, 120))
    p.ell(112, 22, 2.4, 3.2, (20, 20, 28), o=False)
    for x in (44, 92):
        p.rect(x, 48, x + 14, 64, _sh(c, 0.8), r=3)
    for x in range(34, 110, 14):
        p.poly([(x, 20), (x + 5, 12), (x + 10, 20)], _sh(c, 0.7))


@prop("ghostsheet", 90, 110, (246, 246, 252), "привидение")
def _pr_ghost(p, c, v):
    p.pie((8, 6, 82, 80), 180, 360, c)
    p.poly([(8, 44), (82, 44), (82, 100), (70, 88), (58, 100), (46, 88), (34, 100), (22, 88), (8, 100)], c)
    for x in (32, 58):
        p.ell(x, 40, 6, 9, (30, 30, 44), o=False)
    p.ell(45, 62, 6, 8, (30, 30, 44), o=False)


# ---- «герои-монстры» как предметы: рисуются фигурой в нужном размере
def _fig_prop_fn(style, ru):
    def fn(p, c, v):
        pose = dict(la=(14, 4), ra=(14, 4), leg=(0, 0), bob=0.0)
        if v == "walk":
            pose = dict(la=(60, 40), ra=(80, 60), leg=(20, -20), bob=0.0)
        face = dict(expr="neutral", blink=False, look=(0, 0), mouth=0, tear=None, sweat=False, style=style)
        u = 10.9 * p.s
        draw_figure(p.d, 2, (50 * p.s, 12.4 * p.s), u, tuple(c), tuple(c), face, pose, "full")
    return fn


for _n, _st, _ru, _c in (("zombie", "zombie", "зомби", (150, 60, 60)), ("skeleton", "skeleton", "скелет", (200, 200, 200)),
                         ("robot", "robot", "робот", (60, 140, 220)), ("alien", "alien", "пришелец", (60, 160, 120)),
                         ("bugman", "bug", "жук-человек", (60, 160, 160))):
    PROP_DEF[_n] = (100, 135, _fig_prop_fn(_st, _ru), _c, _ru)

PROP_KINDS = sorted(PROP_DEF.keys())
PROP_RU = {k: v[4] for k, v in PROP_DEF.items()}


def prop_sprite(kind, S, look="flat", color=None, variant=None):
    """Картинка предмета шириной ~S пикселей в выбранном «луке»."""
    key = ("prop", kind, int(S), look, tuple(color) if color else None, variant)
    im = SPRITES.get(key)
    if im is not None:
        return im
    w, h, fn, dc, _ru = PROP_DEF[kind]
    c = tuple(color) if color else tuple(dc)
    k = 2
    sc = float(S) / max(w, h)
    pad = int(max(w, h) * sc * 0.06) + 3
    cw, ch = int(w * sc) + pad * 2, int(h * sc) + pad * 2
    lay = Image.new("RGBA", (int(w * sc * k) + 6, int(h * sc * k) + 6), (0, 0, 0, 0))
    try:
        fn(_Pen(lay, sc * k), c, variant)
    except Exception:
        pass
    base = Image.new("RGBA", (cw * k, ch * k), (0, 0, 0, 0))
    base.alpha_composite(lay, (pad * k, pad * k))
    im = base.resize((cw, ch), Image.LANCZOS)
    im = apply_look(im, look)
    SPRITES.put(key, im)
    return im


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 5. ЭЛЕМЕНТЫ ИЗ РОЛИКОВ: предмет с анимацией (prop), таксометр, карточка заказа, рейтинг, карта маршрута, чек-лист,
# камера наблюдения, бумажный протокол, штамп, лента-плашка, указатель, фотокарточка, уведомление.
# =====================================================================================================
_PROP_ALIAS = {"cars": "car", "automobile": "car", "cab": "taxi", "smartphone": "phone", "mobile": "phone", "cellphone": "phone", "computer": "laptop",
               "television": "tv", "camera_cctv": "cctv", "surveillance": "cctv", "puppy": "dog", "kitten": "cat", "cattle": "cow", "wolfpack": "wolf",
               "rat": "mouse", "hare": "rabbit", "bunny": "rabbit", "hen": "chicken", "insect": "ant", "wasp": "bee", "heli": "helicopter",
               "motorcycle": "moto", "bicycle": "bike", "airplane": "plane", "aeroplane": "plane", "spaceship": "ufo", "undead": "zombie", "walker": "zombie",
               "ghost": "ghostsheet", "grave": "gravestone", "tomb": "gravestone", "bed_": "bed", "heart": "heart3d", "money_": "money", "cash": "money",
               "beer_": "beer", "drink": "beer", "sheepdog": "dog", "horsey": "horse", "lorry": "truck", "ambulance_": "ambulance", "cop": "police",
               "dinosaur": "dino", "trex": "dino", "cow_": "cow", "kazakh_house": "yurt", "kiiz": "yurt"}
_ANIMALS = set(list(QUAD.keys()) + list(BIRDS.keys()) + ["fish", "shark", "snake", "spider", "ant", "bee", "frog", "bat", "dragon", "dino", "monkey", "turtle", "butterfly", "crocodile"])
_VEHICLES = {"car", "taxi", "police", "ambulance", "bus", "truck", "moto", "bike", "plane", "helicopter", "tank", "ship", "train", "rocket", "ufo"}
_MONSTERS = {"zombie", "skeleton", "robot", "alien", "bugman", "ghostsheet"}
PROP_ANIMS = ["none", "bounce", "float", "shake", "drive", "walk", "run", "chase", "fly", "spin", "sway", "pulse", "wobble", "fall", "zoom", "swim", "crawl", "hop", "horde"]


def _scene_look(self):
    lk = self.spec.get("look")
    if lk in LOOK_FUNCS:
        return lk
    for ch in self.spec.get("chars", []):
        sp = PACK_CHARS.get(ch.get("style"))
        if sp and sp[2]:
            return sp[2]
    sp = PACK_CHARS.get(_CHARSTYLE.get("default"))
    return sp[2] if (sp and sp[2]) else "flat"


def _prop_motion(self, e, kind, lt, i, n):
    """Возвращает (x, y, scale, rotation_deg, alpha, flip) для предмета i из n."""
    W, H = self.W, self.H
    anim = e.get("anim") or ("drive" if kind in _VEHICLES else ("walk" if kind in _ANIMALS or kind in _MONSTERS else "float"))
    if anim == "horde":
        anim = "run"
    pos = e.get("pos", "center")
    fx0, fy0 = pos_xy(pos, W, H)
    frm, to = e.get("from"), e.get("to")
    flip = bool(e.get("flip"))
    x, y = fx0, fy0
    lt = lt - i * float(e.get("stagger", 0.08))
    if lt < 0:
        return None
    if frm is not None and to is not None:
        x0, y0 = pos_xy(frm, W, H)
        x1, y1 = pos_xy(to, W, H)
        dur = float(e.get("dur") or max(1.2, self.dur - float(e.get("at", 0.0)) - 0.4))
        p = clamp(lt / dur)
        pe = p if anim in ("drive", "walk", "swim", "crawl", "fly", "run", "chase") else ease_io(p)
        x, y = x0 + (x1 - x0) * pe, y0 + (y1 - y0) * pe
        if "flip" not in e:
            flip = x1 < x0
        if anim == "fly":
            y -= math.sin(math.pi * p) * H * 0.06
    if n > 1:
        spread = float(e.get("spread", 0.5)) * W
        x += (i - (n - 1) / 2.0) * spread / max(1, n - 1)
        y += math.sin(i * 12.9898) * H * 0.012 * (1 if n > 3 else 0.4)
    sc, rot, al = 1.0, 0.0, 1.0
    s_in = ease_back(lt / 0.45)
    if anim in ("bounce", "hop"):
        y -= abs(math.sin(lt * (5.0 if anim == "bounce" else 3.4))) * H * (0.05 if anim == "bounce" else 0.08)
        sc *= 1.0 + 0.04 * math.sin(lt * 10)
    elif anim == "float":
        y += math.sin(lt * 1.7 + i) * H * 0.012
        rot = math.sin(lt * 1.2 + i) * 3
    elif anim == "shake":
        x += math.sin(lt * 42 + i) * W * 0.006
        rot = math.sin(lt * 37) * 2.5
    elif anim == "drive":
        y += math.sin(lt * 22 + i) * H * 0.0018
        rot = math.sin(lt * 9) * 0.6
    elif anim == "walk":
        y -= abs(math.sin(lt * 7 + i)) * H * 0.012
        rot = math.sin(lt * 7 + i) * 4
    elif anim in ("run", "chase"):
        y -= abs(math.sin(lt * 11 + i * 1.7)) * H * 0.02
        rot = (-9 if not flip else 9) + math.sin(lt * 11 + i) * 3
    elif anim == "crawl":
        y -= abs(math.sin(lt * 10 + i)) * H * 0.004
        rot = math.sin(lt * 10 + i) * 2.5
    elif anim == "swim":
        y += math.sin(lt * 2.2 + i) * H * 0.02
        rot = math.sin(lt * 2.2 + i + 1) * 6
    elif anim == "fly":
        rot = math.sin(lt * 5 + i) * 6
        y += math.sin(lt * 6 + i) * H * 0.008
    elif anim == "spin":
        rot = lt * 200
    elif anim == "sway":
        rot = math.sin(lt * 2 + i) * 9
    elif anim == "pulse":
        sc *= 1.0 + 0.07 * math.sin(lt * 6 + i)
    elif anim == "wobble":
        rot = math.sin(lt * 10) * 8 * max(0.0, 1.0 - lt * 0.5)
    elif anim == "fall":
        pf = clamp(lt / 0.7)
        yy = (1 - pf) ** 2
        y -= yy * H * 0.7
        if pf >= 1.0:
            q_ = lt - 0.7
            y -= abs(math.sin(q_ * 9)) * H * 0.05 * max(0.0, 1.0 - q_ * 1.8)
        s_in = 1.0
    elif anim == "zoom":
        sc *= 0.15 + 0.85 * ease_back(lt / 0.6)
        s_in = 1.0
    if anim != "fall" and anim != "zoom":
        sc *= clamp(s_in, 0.02, 1.35)
    out = e.get("out")
    if out is not None:
        try:
            tt = float(out)
            if lt > tt:
                al = clamp(1.0 - (lt - tt) / 0.35)
        except (TypeError, ValueError):
            pass
    return x, y, sc, rot, al, flip, anim


def el_prop(self, ov, d, e, lt, t):
    back = getattr(self, "_back_pass", False)
    if (e.get("layer") == "back") != back:
        return
    kind = str(e.get("kind", "car")).strip().lower()
    kind = _PROP_ALIAS.get(kind, kind)
    if kind not in PROP_DEF:
        kind = "gift"
    W, H = self.W, self.H
    n = int(clamp(float(e.get("n", 1) or 1), 1, 12))
    look = e.get("look") if e.get("look") in LOOK_FUNCS else _scene_look(self)
    col = None
    if e.get("color"):
        try:
            col = hex2rgb(e["color"])
        except Exception:
            col = None
    size = float(e.get("size", 0.3))
    if n > 1:
        size *= max(0.45, 1.0 - 0.07 * n)
    Sx = max(24, int(size * min(W, H * 0.62) * (1.0 if W <= H else 1.2)) // 6 * 6)
    base = prop_sprite(kind, Sx, look, col, e.get("variant") or e.get("screen"))
    ground = kind in _ANIMALS or kind in _VEHICLES or kind in _MONSTERS
    order = list(range(n))
    order.sort(key=lambda i: math.sin(i * 12.9898))
    for i in order:
        m = _prop_motion(self, e, kind, lt, i, n)
        if m is None:
            continue
        x, y, sc, rot, al, flip, anim = m
        im = base
        if n > 1:
            vs = 0.85 + 0.22 * ((math.sin(i * 7.77) + 1) / 2)
            sc *= vs
        if flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        if abs(sc - 1.0) > 0.01:
            im = im.resize((max(2, int(im.width * sc)), max(2, int(im.height * sc))), Image.BILINEAR)
        if abs(rot) > 0.3:
            im = im.rotate(rot, resample=Image.BILINEAR, expand=True)
        if al < 0.99:
            a_ = im.getchannel("A").point(lambda v: int(v * al))
            im = im.copy()
            im.putalpha(a_)
        if ground and e.get("shadow", True):
            sw = int(base.width * 0.8 * sc)
            sh = Image.new("RGBA", (sw, max(2, int(sw * 0.14))), (0, 0, 0, 0))
            ImageDraw.Draw(sh).ellipse((0, 0, sh.width - 1, sh.height - 1), fill=(0, 0, 0, int(80 * al)))
            _put(ov, sh, x - sw / 2, y + im.height * 0.42 - sh.height / 2)
        _put(ov, im, x - im.width / 2, y - im.height / 2)
    if e.get("label"):
        x, y = pos_xy(e.get("pos", "center"), W, H)
        size_ = self.fs(0.032)
        tw = text_w(str(e["label"]), size_)
        ly = y + base.height * 0.62
        pp = ease_out((lt - 0.3) / 0.3)
        d.rounded_rectangle((x - tw / 2 - size_ * 0.5, ly - size_ * 0.7, x + tw / 2 + size_ * 0.5, ly + size_ * 0.7), radius=size_ * 0.35, fill=(8, 12, 40, int(205 * pp)))
        d.text((x, ly), str(e["label"]), font=font(size_), fill=WHITE + (int(255 * pp),), anchor="mm")


# ---- общие мелочи для карточек
def _T(d, xy, s, size, fill, anchor="mm"):
    d.text(xy, str(s), font=font(size), fill=fill, anchor=anchor)


def _card(d, box, fill=(14, 20, 36, 235), outline=(60, 74, 100, 255), r=18, w=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=w)


def _check(d, cx, cy, s, col, w=4):
    d.line([(cx - s * 0.5, cy), (cx - s * 0.12, cy + s * 0.4), (cx + s * 0.55, cy - s * 0.42)], fill=col, width=w, joint="curve")


def _cross(d, cx, cy, s, col, w=4):
    d.line([(cx - s * 0.4, cy - s * 0.4), (cx + s * 0.4, cy + s * 0.4)], fill=col, width=w)
    d.line([(cx - s * 0.4, cy + s * 0.4), (cx + s * 0.4, cy - s * 0.4)], fill=col, width=w)


def _hms(sec):
    sec = int(sec) % 86400
    return "%02d:%02d:%02d" % (sec // 3600, (sec // 60) % 60, sec % 60)


def _parse_hms(s, default=0):
    try:
        p = [int(x) for x in str(s).split(":")]
        while len(p) < 3:
            p.append(0)
        return p[0] * 3600 + p[1] * 60 + p[2]
    except Exception:
        return default


def el_statusbar(self, ov, d, e, lt, t):
    """Верхняя строка приборной панели: время слева, «таксометр» справа с бегущей цифрой."""
    W, H = self.W, self.H
    a = int(255 * clamp(lt / 0.3))
    y = H * float(e.get("y", 0.045))
    sz = self.fs(0.0155)
    col = hex2rgb(e.get("color", "#F5C518"))
    base = _parse_hms(e.get("clock"), -1)
    left = str(e.get("left", ""))
    if base >= 0:
        left = _hms(base + lt * float(e.get("rate", 24)))
    dot = hex2rgb(e.get("dot", "#F5C518"))
    d.ellipse((W * 0.055, y - sz * 0.25, W * 0.055 + sz * 0.5, y + sz * 0.25), fill=dot + (a,))
    _T(d, (W * 0.055 + sz * 0.9, y), left, sz, (170, 182, 204, a), "lm")
    right = str(e.get("right", ""))
    if e.get("to") is not None:
        v = float(e.get("from", 0)) + (float(e["to"]) - float(e.get("from", 0))) * clamp(lt / float(e.get("span", 6.0)))
        right = "%s %d %s" % (e.get("label", ""), int(v), e.get("unit", "₽"))
    _T(d, (W * 0.945, y), right.strip(), sz, col + (a,), "rm")
    if e.get("line", True):
        d.line([(W * 0.055, y + sz * 1.1), (W * 0.945, y + sz * 1.1)], fill=(60, 72, 98, int(a * 0.6)), width=1)


def el_ordercard(self, ov, d, e, lt, t):
    """Карточка нового заказа: метка, адрес, жёлтая кнопка «ПРИНЯТЬ», нажатие."""
    W, H = self.W, self.H
    p = ease_out(lt / 0.5)
    x0, x1 = W * 0.08, W * 0.92
    y0 = H * float(e.get("y", 0.62)) + (1 - p) * H * 0.06
    rows = e.get("rows") or []
    hh = H * (0.12 + 0.045 * len(rows) + 0.08)
    a = int(255 * p)
    _card(d, (x0, y0, x1, y0 + hh), (16, 22, 40, int(238 * p)), (56, 68, 96, a), int(H * 0.012))
    _T(d, (x0 + W * 0.04, y0 + hh * 0.1), e.get("tag", "НОВЫЙ ЗАКАЗ"), self.fs(0.0175), (245, 197, 24, a), "lm")
    yy = y0 + hh * 0.2
    for r_ in rows[:4]:
        _T(d, (x0 + W * 0.04, yy + H * 0.012), str(r_.get("k", "")).upper(), self.fs(0.0125), (130, 142, 168, a), "lm")
        _T(d, (x0 + W * 0.04, yy + H * 0.034), r_.get("v", ""), self.fs(0.0215), (240, 244, 252, a), "lm")
        yy += H * 0.056
    pr = float(e.get("press", 1.9))
    pressed = lt > pr
    k = 0.95 if pr < lt < pr + 0.18 else 1.0
    bx0, bx1, by0, by1 = x0 + W * 0.04, x1 - W * 0.04, y0 + hh - H * 0.07, y0 + hh - H * 0.02
    cx_, cy_ = (bx0 + bx1) / 2, (by0 + by1) / 2
    bw, bh = (bx1 - bx0) / 2 * k, (by1 - by0) / 2 * k
    d.rounded_rectangle((cx_ - bw, cy_ - bh, cx_ + bw, cy_ + bh), radius=int(H * 0.008), fill=(235, 168, 20, a) if pressed else (250, 205, 30, a))
    _T(d, (cx_, cy_), e.get("button", "ПРИНЯТЬ") if not pressed else "ПРИНЯТО", self.fs(0.0185), (30, 24, 8, a))
    d.rectangle((x0 + W * 0.04, y0 + hh + H * 0.004, x0 + W * 0.04 + (x1 - x0 - W * 0.08) * clamp(lt / 3.0), y0 + hh + H * 0.007), fill=(245, 197, 24, int(a * 0.9)))


def el_ratingcard(self, ov, d, e, lt, t):
    """Профиль пассажира: силуэт, имя, звёзды, рейтинг и поездки."""
    W, H = self.W, self.H
    p = ease_out(lt / 0.5)
    a = int(255 * p)
    x0, x1, y0 = W * 0.1, W * 0.9, H * float(e.get("y", 0.2))
    _card(d, (x0, y0, x1, y0 + H * 0.5), (14, 20, 36, int(235 * p)), (50, 62, 90, a), int(H * 0.012))
    cx = W / 2
    cy = y0 + H * 0.08
    r = W * 0.09
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(44, 52, 72, a))
    d.ellipse((cx - r * 0.38, cy - r * 0.62, cx + r * 0.38, cy + r * 0.14), fill=(104, 114, 138, a))
    d.pieslice((cx - r * 0.72, cy + r * 0.1, cx + r * 0.72, cy + r * 1.5), 180, 360, fill=(104, 114, 138, a))
    _T(d, (cx, y0 + H * 0.19), e.get("name", "Без имени"), self.fs(0.027), (240, 244, 252, a))
    rating = float(e.get("rating", 1.0))
    for i in range(5):
        sx = cx + (i - 2) * W * 0.085
        sy = y0 + H * 0.255
        col = (250, 200, 40, a) if i < int(round(rating)) else (60, 68, 88, a)
        pts = []
        for j in range(10):
            ang = -math.pi / 2 + j * math.pi / 5
            rr = W * 0.034 * (1 if j % 2 == 0 else 0.45)
            pts.append((sx + math.cos(ang) * rr, sy + math.sin(ang) * rr))
        d.polygon(pts, fill=col)
    val = rating * clamp(lt / 1.0)
    _T(d, (cx - W * 0.2, y0 + H * 0.36), "%.1f" % val, self.fs(0.05), (245, 197, 24, a))
    _T(d, (cx - W * 0.2, y0 + H * 0.41), "РЕЙТИНГ", self.fs(0.0125), (130, 142, 168, a))
    _T(d, (cx + W * 0.2, y0 + H * 0.36), str(int(float(e.get("trips", 0)) * clamp(lt / 1.0))), self.fs(0.05), (240, 244, 252, a))
    _T(d, (cx + W * 0.2, y0 + H * 0.41), "ПОЕЗДОК", self.fs(0.0125), (130, 142, 168, a))


_MAPC = {}


def _map_base(W, H, seed):
    key = (W, H, seed)
    if key in _MAPC:
        return _MAPC[key]
    if len(_MAPC) > 4:
        _MAPC.clear()
    rnd = random.Random(seed)
    im = Image.new("RGB", (W, H), (22, 34, 62))
    dd = ImageDraw.Draw(im)
    for _ in range(5):
        x, y = rnd.random() * W, rnd.random() * H
        dd.ellipse((x - W * 0.12, y - H * 0.05, x + W * 0.12, y + H * 0.05), fill=(26, 56, 52))
    dd.polygon([(0, H * 0.7), (W * 0.4, H * 0.55), (W, H * 0.62), (W, H * 0.78), (W * 0.4, H * 0.7), (0, H * 0.86)], fill=(30, 66, 120))
    for _ in range(11):
        x = rnd.random() * W
        dd.line([(x, 0), (x + rnd.uniform(-W * 0.2, W * 0.2), H)], fill=(52, 66, 98), width=rnd.choice((2, 3, 5)))
    for _ in range(9):
        y = rnd.random() * H
        dd.line([(0, y), (W, y + rnd.uniform(-H * 0.12, H * 0.12))], fill=(52, 66, 98), width=rnd.choice((2, 3, 5)))
    _MAPC[key] = im
    return im


def el_routemap(self, ov, d, e, lt, t):
    """Карта маршрута: жёлтая линия рисуется, маркер дома, плашка «ИЗБРАННОЕ»."""
    W, H = self.W, self.H
    p = ease_out(lt / 0.5)
    x0, y0, x1, y1 = int(W * 0.06), int(H * float(e.get("y", 0.1))), int(W * 0.94), int(H * float(e.get("y2", 0.56)))
    mw, mh = x1 - x0, y1 - y0
    mp = _map_base(mw, mh, int(e.get("seed", 5))).convert("RGBA")
    md = ImageDraw.Draw(mp)
    pts = [(mw * 0.12, mh * 0.12), (mw * 0.3, mh * 0.2), (mw * 0.42, mh * 0.5), (mw * 0.6, mh * 0.58), (mw * 0.74, mh * 0.86)]
    prog = clamp((lt - 0.4) / float(e.get("span", 2.2)))
    tot = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
    run, cur, line = tot * prog, 0.0, [pts[0]]
    for i in range(len(pts) - 1):
        sl = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if cur + sl <= run:
            line.append(pts[i + 1])
            cur += sl
        else:
            f = (run - cur) / max(1e-6, sl)
            line.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f))
            break
    if len(line) > 1:
        thick_line(md, line, mh * 0.016, (245, 197, 24, 255))
    md.ellipse((pts[0][0] - mh * 0.016, pts[0][1] - mh * 0.016, pts[0][0] + mh * 0.016, pts[0][1] + mh * 0.016), fill=(240, 60, 60, 255))
    hx, hy = pts[-1]
    if prog > 0.98 or e.get("home", True):
        s = mh * 0.045
        md.polygon([(hx - s, hy), (hx, hy - s * 0.9), (hx + s, hy), (hx + s * 0.7, hy), (hx + s * 0.7, hy + s * 0.8), (hx - s * 0.7, hy + s * 0.8), (hx - s * 0.7, hy)], fill=(240, 60, 60, 255))
    lab = e.get("label")
    if lab:
        md.rounded_rectangle((mw * 0.04, mh * 0.8, mw * 0.96, mh * 0.97), radius=int(mh * 0.02), fill=(40, 14, 20, 240), outline=(220, 60, 60, 255), width=2)
        _T(md, (mw * 0.08, mh * 0.835), lab, self.fs(0.0155), (240, 90, 90, 255), "lm")
        _T(md, (mw * 0.08, mh * 0.915), e.get("dest", ""), self.fs(0.025), (250, 244, 244, 255), "lm")
    if e.get("eta"):
        _T(md, (mw * 0.96, mh * 0.06), e["eta"], self.fs(0.0165), (245, 197, 24, 255), "rm")
    al = mp.getchannel("A").point(lambda v: int(v * p))
    mp.putalpha(al)
    ov.paste(mp, (x0, int(y0 + (1 - p) * H * 0.03)), mp)


def el_checklist(self, ov, d, e, lt, t):
    """Список проверок: зелёные пункты с галочками или красные с крестами, появляются по очереди."""
    W, H = self.W, self.H
    items = (e.get("items") or [])[:6]
    y = H * float(e.get("y", 0.3))
    if e.get("title"):
        tone = (110, 240, 150) if e.get("tone", "green") == "green" else (240, 80, 80)
        _T(d, (W / 2, y - H * 0.06), e["title"], self.fs(0.032), tone + (int(255 * clamp(lt / 0.3)),))
    for i, it in enumerate(items):
        p = ease_out((lt - 0.4 - i * 0.45) / 0.35)
        if p <= 0:
            continue
        ok = it.get("ok", True)
        col = (60, 220, 120) if ok else (235, 70, 70)
        a = int(255 * p)
        bx0, bx1 = W * 0.08 - (1 - p) * W * 0.1, W * 0.92 - (1 - p) * W * 0.1
        by0 = y + i * H * 0.075
        d.rounded_rectangle((bx0, by0, bx1, by0 + H * 0.06), radius=int(H * 0.008), fill=(12, 22, 24, int(220 * p)), outline=col + (a,), width=2)
        _T(d, (bx0 + W * 0.05, by0 + H * 0.03), str(it.get("text", "")).upper(), self.fs(0.0175), (240, 246, 244, a), "lm")
        cx_, cy_ = bx1 - W * 0.06, by0 + H * 0.03
        (_check if ok else _cross)(d, cx_, cy_, H * 0.026, col + (a,), max(2, int(H * 0.004)))


def el_cctv(self, ov, d, e, lt, t):
    """Рамка камеры наблюдения: CAM/время, REC, уголки, рамки слежения за людьми."""
    W, H = self.W, self.H
    a = int(255 * clamp(lt / 0.25))
    sz = self.fs(0.0155)
    m = W * 0.04
    cl = W * 0.07
    wcol = (230, 236, 244, a)
    for (px, py, sx_, sy_) in ((m, m * 1.8, 1, 1), (W - m, m * 1.8, -1, 1), (m, H - m * 1.8, 1, -1), (W - m, H - m * 1.8, -1, -1)):
        d.line([(px, py + sy_ * cl), (px, py), (px + sx_ * cl, py)], fill=wcol, width=max(2, int(W * 0.004)))
    base = _parse_hms(e.get("time", "22:14:30"), 0)
    _T(d, (m * 1.4, m * 2.6), "%s · %s" % (e.get("cam", "CAM 1"), _hms(base + lt * float(e.get("rate", 1)))), sz, wcol, "lm")
    if int(lt * 2) % 2 == 0 or e.get("rec", True) is False:
        d.ellipse((W - m * 1.4 - sz * 3.6, m * 2.6 - sz * 0.3, W - m * 1.4 - sz * 3.0, m * 2.6 + sz * 0.3), fill=(235, 50, 50, a))
    if e.get("rec", True):
        _T(d, (W - m * 1.4, m * 2.6), "REC", sz, wcol, "rm")
    if e.get("speed"):
        _T(d, (m * 1.4, m * 4.0), "▶▶ x%s" % e["speed"], sz * 0.85, (230, 236, 244, int(a * 0.8)), "lm")
    for j, b in enumerate((e.get("boxes") or [])[:4]):
        bx, by = float(b.get("x", 0.5)), float(b.get("y", 0.5))
        bw, bh = float(b.get("w", 0.1)), float(b.get("h", 0.15))
        mv = b.get("move")
        if mv:
            k = clamp(lt / float(b.get("span", 4.0)))
            bx, by = bx + (mv[0] - bx) * k, by + (mv[1] - by) * k
        col = hex2rgb(b.get("color", "#FF9A2E")) + (a,)
        x0, y0, x1, y1 = (bx - bw / 2) * W, (by - bh / 2) * H, (bx + bw / 2) * W, (by + bh / 2) * H
        pulse = 0.5 + 0.5 * math.sin(lt * 6 + j)
        cl2 = min(x1 - x0, y1 - y0) * 0.25
        w_ = max(2, int(W * 0.004))
        for (px, py, sx_, sy_) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
            d.line([(px, py + sy_ * cl2), (px, py), (px + sx_ * cl2, py)], fill=col, width=w_)
        if b.get("label"):
            tw = text_w(str(b["label"]), sz * 0.85)
            d.rectangle((x0, y0 - sz * 1.5, x0 + tw + sz * 0.8, y0 - sz * 0.2), fill=col)
            _T(d, (x0 + sz * 0.4, y0 - sz * 0.85), str(b["label"]), sz * 0.85, (20, 14, 6, 255), "lm")
        if b.get("path"):
            d.line([((bx - 0.12) * W, (by + 0.2) * H), (bx * W, by * H)], fill=col[:3] + (int(a * 0.6),), width=max(1, w_ // 2))


def _wrapc(d, cx, y, text, size, fill, maxw, lead=1.25):
    for ln in _lines(text, size, maxw):
        _T(d, (cx, y), ln, size, fill)
        y += size * lead
    return y


def el_protocol(self, ov, d, e, lt, t):
    """Бумажный лист: протокол с галочками или «решение» в две графы со штампами."""
    W, H = self.W, self.H
    p = ease_back(lt / 0.55)
    pw, ph = W * 0.82, H * float(e.get("h", 0.34))
    cx, cy = W / 2, H * float(e.get("y", 0.4))
    tilt = float(e.get("tilt", -2.0))
    sheet = Image.new("RGBA", (int(pw + 40), int(ph + 40)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheet)
    sd.rounded_rectangle((22, 26, pw + 22, ph + 26), radius=6, fill=(0, 0, 0, 90))
    sd.rounded_rectangle((16, 16, pw + 16, ph + 16), radius=6, fill=(250, 246, 234, 255), outline=(200, 194, 178, 255), width=2)
    ink = (30, 30, 34, 255)
    _T(sd, (pw * 0.07 + 16, 16 + ph * 0.09), str(e.get("title", "ПРОТОКОЛ")).upper(), self.fs(0.021), ink, "lm")
    if e.get("sub"):
        _T(sd, (pw * 0.07 + 16, 16 + ph * 0.17), e["sub"], self.fs(0.0125), (110, 106, 98, 255), "lm")
    sd.line([(pw * 0.05 + 16, 16 + ph * 0.23), (pw * 0.95 + 16, 16 + ph * 0.23)], fill=(150, 144, 130, 255), width=2)
    rows = e.get("rows") or []
    for i, r_ in enumerate(rows[:5]):
        yy = 16 + ph * (0.34 + i * 0.16)
        _T(sd, (pw * 0.1 + 16, yy), str(r_.get("text", "")).upper(), self.fs(0.0155), ink, "lm")
        bx = pw * 0.88 + 16
        sd.rectangle((bx - 14, yy - 14, bx + 14, yy + 14), outline=ink, width=3)
        if r_.get("check") and lt > 0.8 + i * 0.5:
            _check(sd, bx, yy, 28, (20, 140, 70, 255), 5)
        sd.line([(pw * 0.1 + 16, yy + 24), (pw * 0.78 + 16, yy + 24)], fill=(190, 184, 170, 255), width=1)
    cols = e.get("cols") or []
    if cols:
        n = len(cols)
        sd.line([(pw / 2 + 16, 16 + ph * 0.27), (pw / 2 + 16, 16 + ph * 0.93)], fill=(150, 144, 130, 255), width=2)
        for i, c in enumerate(cols[:2]):
            x0 = 16 + pw * (0.07 + i * 0.47)
            _T(sd, (x0 + pw * 0.2, 16 + ph * 0.32), c.get("head", ""), self.fs(0.0135), (90, 86, 80, 255))
            bx0, by0, bx1, by1 = x0 + pw * 0.04, 16 + ph * 0.4, x0 + pw * 0.36, 16 + ph * 0.9
            for xx in range(int(bx0), int(bx1), 12):
                sd.line([(xx, by0), (min(xx + 6, bx1), by0)], fill=(150, 144, 130, 255), width=2)
                sd.line([(xx, by1), (min(xx + 6, bx1), by1)], fill=(150, 144, 130, 255), width=2)
            if c.get("stamp") and lt > float(c.get("at", 1.2 + i * 0.6)):
                kk = clamp((lt - float(c.get("at", 1.2 + i * 0.6))) / 0.2)
                sc_ = 1.8 - 0.8 * ease_out(kk)
                _slam(sheet, ((bx0 + bx1) / 2, (by0 + by1) / 2), str(c["stamp"]), self.fs(0.04) * sc_, (200, 40, 50, int(255 * kk)), -6 + 8 * i, sub=c.get("sub"))
    st = e.get("stamp")
    if st and lt > float(e.get("stamp_at", 1.4)):
        kk = clamp((lt - float(e.get("stamp_at", 1.4))) / 0.2)
        _slam(sheet, (pw * 0.5 + 16, 16 + ph * 0.8), str(st), self.fs(0.026) * (1.8 - 0.8 * ease_out(kk)), (200, 40, 50, int(255 * kk)), -4)
    sheet = sheet.rotate(tilt, resample=Image.BILINEAR, expand=True)
    if abs(p - 1.0) > 0.01:
        sheet = sheet.resize((max(2, int(sheet.width * p)), max(2, int(sheet.height * p))), Image.BILINEAR)
    _put(ov, sheet, cx - sheet.width / 2, cy - sheet.height / 2)


def _put(ov, im, x, y):
    x, y = int(x), int(y)
    if x >= 0 and y >= 0:
        ov.alpha_composite(im, (x, y))
    else:
        ov.paste(im, (x, y), im)


def _slam(img, c, text, size, col, ang, sub=None):
    """Штамп: двойная рамка и текст (рисуется в слой, поворачивается)."""
    size = max(8, size)
    tw = text_w(text, size)
    pad = size * 0.5
    lay = Image.new("RGBA", (int(tw + pad * 5), int(size * 3.2)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    cx, cy = lay.width / 2, lay.height / 2
    ld.rounded_rectangle((cx - tw / 2 - pad, cy - size * 0.9, cx + tw / 2 + pad, cy + size * 0.9), radius=int(size * 0.2), outline=col, width=max(2, int(size * 0.1)))
    ld.rounded_rectangle((cx - tw / 2 - pad * 0.6, cy - size * 0.72, cx + tw / 2 + pad * 0.6, cy + size * 0.72), radius=int(size * 0.14), outline=col, width=max(1, int(size * 0.05)))
    ld.text((cx, cy), text, font=font(size), fill=col, anchor="mm")
    if sub:
        ld.text((cx, cy + size * 1.2), str(sub).upper(), font=font(size * 0.38), fill=col, anchor="mm")
    lay = lay.rotate(ang, resample=Image.BILINEAR, expand=True)
    _put(img, lay, c[0] - lay.width / 2, c[1] - lay.height / 2)


def el_slam(self, ov, d, e, lt, t):
    """Штамп на весь кадр: падает сверху с ударом и лёгкой встряской."""
    W, H = self.W, self.H
    k = clamp(lt / 0.22)
    if lt < 0:
        return
    x, y = pos_xy(e.get("pos", "center"), W, H)
    sc = 2.4 - 1.4 * ease_out(k)
    col = hex2rgb(e.get("color", "#D93636")) + (int(255 * min(1.0, k * 1.5)),)
    if 0.22 < lt < 0.5:
        x += math.sin(lt * 80) * W * 0.008 * (0.5 - lt) * 4
    _slam(ov, (x, y), str(e.get("text", "ОДОБРЕНО")).upper(), self.fs(float(e.get("size", 0.06))) * sc, col, float(e.get("angle", -8)), sub=e.get("sub"))


def el_ribbon(self, ov, d, e, lt, t):
    """Цветная плашка-лента над героем: «МАМА-КОРОЛЕВА», «НЯНЬКА», «ПОВЫШЕНИЕ!»."""
    W, H = self.W, self.H
    p = ease_back(lt / 0.45)
    if p <= 0.01:
        return
    x, y = pos_xy(e.get("pos", [0.5, 0.2]), W, H)
    text = str(e.get("text", "")).upper()
    size = self.fs(float(e.get("size", 0.026)))
    tw = text_w(text, size)
    col = hex2rgb(e.get("color", "#F5A3C7"))
    tcol = hex2rgb(e.get("tcolor", "#3A1030"))
    ang = math.sin(lt * 2.0) * 1.8 + float(e.get("angle", 0))
    bw, bh = tw + size * 1.6, size * 1.9
    lay = Image.new("RGBA", (int(bw + 20), int(bh + 20)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rounded_rectangle((10, 12, bw + 10, bh + 12), radius=int(size * 0.35), fill=(0, 0, 0, 90))
    ld.rounded_rectangle((10, 10, bw + 10, bh + 10), radius=int(size * 0.35), fill=col + (255,), outline=shade(col, 0.55) + (255,), width=max(2, int(size * 0.1)))
    ld.text((bw / 2 + 10, bh / 2 + 10), text, font=font(size), fill=tcol + (255,), anchor="mm")
    lay = lay.rotate(ang, resample=Image.BILINEAR, expand=True)
    if abs(p - 1) > 0.01:
        lay = lay.resize((max(2, int(lay.width * p)), max(2, int(lay.height * p))), Image.BILINEAR)
    ov.alpha_composite(lay, (int(max(0, min(W - lay.width, x - lay.width / 2))), int(max(0, min(H - lay.height, y - lay.height / 2)))))


def el_signpost(self, ov, d, e, lt, t):
    """Деревянный указатель с надписью («МУСОРКА» / «КЛАДБИЩЕ»)."""
    W, H = self.W, self.H
    p = ease_back(lt / 0.5)
    x, y = pos_xy(e.get("pos", [0.2, 0.7]), W, H)
    text = str(e.get("text", "")).upper()
    size = self.fs(float(e.get("size", 0.016)))
    tw = text_w(text, size)
    bw, bh = tw + size * 1.6, size * 2.0
    lay = Image.new("RGBA", (int(bw + 30), int(bh * 2 + 60)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    cx = lay.width / 2
    ld.rectangle((cx - size * 0.2, bh + 8, cx + size * 0.2, lay.height - 4), fill=(108, 72, 46, 255))
    ld.rounded_rectangle((cx - bw / 2, 8, cx + bw / 2, 8 + bh), radius=int(size * 0.2), fill=(176, 126, 80, 255), outline=(80, 52, 34, 255), width=2)
    ld.text((cx, 8 + bh / 2), text, font=font(size), fill=(50, 30, 20, 255), anchor="mm")
    if abs(p - 1) > 0.01:
        lay = lay.resize((max(2, int(lay.width * p)), max(2, int(lay.height * p))), Image.BILINEAR)
    ov.alpha_composite(lay, (int(max(0, min(W - lay.width, x - lay.width / 2))), int(max(0, min(H - lay.height, y - lay.height)))))


def el_polaroid(self, ov, d, e, lt, t):
    """Приклеенная фотокарточка с двумя героями и подписью (как на холодильнике)."""
    W, H = self.W, self.H
    p = ease_back(lt / 0.5)
    x, y = pos_xy(e.get("pos", [0.8, 0.3]), W, H)
    s = W * float(e.get("size", 0.2))
    lay = Image.new("RGBA", (int(s * 1.3), int(s * 1.5)), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    ld.rectangle((8, 8, s * 1.2 + 8, s * 1.4 + 8), fill=(0, 0, 0, 70))
    ld.rectangle((4, 4, s * 1.2 + 4, s * 1.4 + 4), fill=(248, 246, 240, 255))
    ld.rectangle((s * 0.1 + 4, s * 0.1 + 4, s * 1.1 + 4, s * 1.1 + 4), fill=(120, 170, 210, 255))
    for i, c in enumerate(((210, 60, 60), (60, 110, 200))):
        cx = s * (0.38 + i * 0.4) + 4
        ld.ellipse((cx - s * 0.12, s * 0.5, cx + s * 0.12, s * 0.74), fill=(240, 200, 170, 255))
        ld.pieslice((cx - s * 0.2, s * 0.72, cx + s * 0.2, s * 1.2), 180, 360, fill=c + (255,))
        ld.pieslice((cx - s * 0.13, s * 0.46, cx + s * 0.13, s * 0.68), 180, 360, fill=(40, 120, 60, 255) if i else (220, 50, 50, 255))
    ld.text((s * 0.6 + 4, s * 1.26 + 4), str(e.get("caption", "")), font=font(max(8, s * 0.1)), fill=(40, 40, 50, 255), anchor="mm")
    lay = lay.rotate(float(e.get("tilt", -5)), resample=Image.BILINEAR, expand=True)
    if abs(p - 1) > 0.01:
        lay = lay.resize((max(2, int(lay.width * p)), max(2, int(lay.height * p))), Image.BILINEAR)
    ov.alpha_composite(lay, (int(max(0, min(W - lay.width, x - lay.width / 2))), int(max(0, min(H - lay.height, y - lay.height / 2)))))


def el_notif(self, ov, d, e, lt, t):
    """Всплывающее уведомление: синий кружок-самолётик (как мессенджер) и текст."""
    W, H = self.W, self.H
    p = ease_back(lt / 0.45)
    if p <= 0.01:
        return
    x, y = pos_xy(e.get("pos", [0.88, 0.07]), W, H)
    r = W * 0.05 * p
    col = hex2rgb(e.get("color", "#2F80D8"))
    d.ellipse((x - r, y - r, x + r, y + r), fill=col + (255,))
    d.polygon([(x - r * 0.5, y + r * 0.05), (x + r * 0.55, y - r * 0.5), (x + r * 0.2, y + r * 0.55), (x - r * 0.05, y + r * 0.15)], fill=(255, 255, 255, 255))
    if e.get("text"):
        size = self.fs(0.017)
        tw = text_w(str(e["text"]), size)
        bx1 = x - r * 1.3
        d.rounded_rectangle((bx1 - tw - size, y - size * 1.1, bx1, y + size * 1.1), radius=int(size * 0.5), fill=(255, 255, 255, int(245 * p)))
        _T(d, (bx1 - tw / 2 - size * 0.5, y), str(e["text"]), size, (30, 36, 50, int(255 * p)))


_NEW_EL5 = ["prop", "statusbar", "ordercard", "ratingcard", "routemap", "checklist", "cctv", "protocol", "slam", "ribbon", "signpost", "polaroid", "notif"]
for _n in _NEW_EL5:
    setattr(Scene, "el_" + _n, globals()["el_" + _n])
    if _n not in ELEMENTS:
        ELEMENTS.append(_n)
AVOID.update({"routemap": (0.5, 0.33, 0.45), "checklist": (0.5, 0.5, 0.4), "protocol": (0.5, 0.4, 0.4), "ratingcard": (0.5, 0.45, 0.4), "ordercard": (0.5, 0.72, 0.3)})
for _a in ("prop", "statusbar", "cctv", "slam", "ribbon", "signpost", "polaroid", "notif"):
    AVOID.pop(_a, None)

# ---- предметы «позади героев»
_chars_rgba_v5 = Scene.draw_chars_rgba


def _chars_rgba_v6(self, base, t):
    bk = [e for e in self.spec.get("elements", []) if e.get("type") in ("prop", "crowd") and e.get("layer") == "back" and t >= e.get("at", 0.0)]
    if bk:
        ov = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(ov)
        self._back_pass = True
        try:
            for e in bk:
                try:
                    getattr(self, "el_" + e["type"])(ov, dd, e, t - e.get("at", 0.0), t)
                except Exception:
                    pass
        finally:
            self._back_pass = False
        base.paste(ov, (0, 0), ov)
    _chars_rgba_v5(self, base, t)


Scene.draw_chars_rgba = _chars_rgba_v6


# =====================================================================================================
# ПАКЕТ v4 · ЧАСТЬ 6. МОЩНАЯ ПОДАЧА: камера (наезд-удар, дрожь, облёт), цветокоррекция, новые эффекты, новые переходы, планировщик.
# =====================================================================================================
FXS += ["scan", "grain", "bokeh", "lightning", "shake", "vhs", "embers", "smoke", "rec", "flare"]
CAMS = ["push", "pull", "punch", "drift", "panl", "panr", "tiltup", "tiltdown", "handheld", "whip", "orbit", "dolly", "snap"]
GRADES = ["teal", "noir", "warm", "cold", "sepia", "dream", "horror", "cctv", "neon", "dusk", "toxic", "gold"]
TRANS += [x for x in ("zoom", "glitch", "slide", "spin", "blur") if x not in TRANS]

_FXL = {}


def _fxlayer(self, key, make):
    k = (key, self.W, self.H)
    v = _FXL.get(k)
    if v is None:
        if len(_FXL) > 14:
            _FXL.clear()
        v = make()
        _FXL[k] = v
    return v


_draw_fx_v4 = Scene.draw_fx


def _draw_fx_v5(self, base, t):
    base = _draw_fx_v4(self, base, t)
    fx = self.spec.get("fx") or []
    W, H = self.W, self.H
    if not any(f in fx for f in ("scan", "grain", "bokeh", "lightning", "shake", "vhs", "embers", "smoke", "rec", "flare")):
        return base
    if "shake" in fx:
        rnd = random.Random(int(t * 24) + self.seed)
        dx, dy = int(rnd.uniform(-1, 1) * W * 0.008), int(rnd.uniform(-1, 1) * H * 0.006)
        base = ImageChops.offset(base, dx, dy)
    if "scan" in fx or "vhs" in fx:
        def mk():
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dd = ImageDraw.Draw(lay)
            for y in range(0, H, 3):
                dd.line([(0, y), (W, y)], fill=(0, 0, 0, 46))
            return lay
        b = base.convert("RGBA")
        b.alpha_composite(_fxlayer(self, "scan", mk))
        by = int((t * H * 0.25) % (H * 1.3) - H * 0.15)
        band = Image.new("RGBA", (W, int(H * 0.1)), (255, 255, 255, 14))
        if -band.height + 1 < by < H - 2:
            b.alpha_composite(band.crop((0, max(0, -by), W, band.height)) if by < 0 else band, (0, max(0, by)))
        base = b.convert("RGB")
    if "vhs" in fx:
        r, g, bl = base.split()
        sh = int(W * 0.006 * (1 + math.sin(t * 7)))
        base = Image.merge("RGB", (ImageChops.offset(r, sh, 0), g, ImageChops.offset(bl, -sh, 0)))
        if (t % 2.3) < 0.25:
            rnd = random.Random(int(t * 40))
            y0 = rnd.randint(0, H - 40)
            strip = base.crop((0, y0, W, y0 + int(H * 0.03)))
            base.paste(ImageChops.offset(strip, int(W * 0.05), 0), (0, y0))
    if "grain" in fx:
        def mk2():
            return [Image.effect_noise((W // 2 + 1, H // 2 + 1), 40).resize((W, H), Image.BILINEAR) for _ in range(5)]
        nz = _fxlayer(self, "grain", mk2)[int(t * 24) % 5]
        nzm = nz.point(lambda v: int(max(0, min(255, 128 + (v - 128) * 0.9))))
        g_ = Image.merge("RGB", (nzm, nzm, nzm))
        base = ImageChops.add(base, g_.point(lambda v: max(0, v - 118) // 2))
        base = ImageChops.subtract(base, g_.point(lambda v: max(0, 138 - v) // 3))
    if "bokeh" in fx:
        def mk3():
            lay = Image.new("RGBA", (W, int(H * 1.3)), (0, 0, 0, 0))
            dd = ImageDraw.Draw(lay)
            rnd = random.Random(11)
            for _ in range(28):
                x, y, r = rnd.random() * W, rnd.random() * H * 1.3, rnd.uniform(0.012, 0.05) * H
                dd.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(40, 90)))
            return lay.filter(ImageFilter.GaussianBlur(H * 0.004))
        lay = _fxlayer(self, "bokeh", mk3)
        off = int((t * H * 0.05) % (H * 0.3))
        b = base.convert("RGBA")
        b.alpha_composite(lay.crop((0, off, W, off + H)))
        base = b.convert("RGB")
    if "lightning" in fx:
        ph = (t * 0.55 + self.seed * 0.13) % 1.0
        if ph < 0.05 or 0.09 < ph < 0.12:
            k = 0.55 if ph < 0.05 else 0.3
            base = Image.blend(base, Image.new("RGB", (W, H), (230, 236, 255)), k)
    if "flare" in fx:
        def mk4():
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            m = Image.radial_gradient("L").resize((int(W * 1.2), int(W * 1.2)), Image.BILINEAR).point(lambda v: int(max(0, 255 - v * 1.4143) * 0.5))
            col = Image.new("RGBA", m.size, (255, 200, 120, 255))
            col.putalpha(m)
            lay.alpha_composite(col, (int(W * 0.55), int(-W * 0.4)))
            return lay
        b = base.convert("RGBA")
        b.alpha_composite(_fxlayer(self, "flare", mk4))
        base = b.convert("RGB")
    if "embers" in fx or "smoke" in fx or "rec" in fx:
        b = base.convert("RGBA")
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(ov)
        rnd = random.Random(self.seed + 5)
        if "embers" in fx:
            for _ in range(46):
                x0, y0, sp = rnd.random() * W, rnd.random() * H, rnd.uniform(0.5, 1.6)
                y = (y0 - t * H * 0.13 * sp) % H
                x = (x0 + math.sin(t * 1.5 * sp + y0) * W * 0.02) % W
                r = max(1, int(H * 0.0032 * rnd.uniform(0.6, 1.5)))
                dd.ellipse((x - r, y - r, x + r, y + r), fill=(255, int(120 + 100 * rnd.random()), 40, 230))
        if "smoke" in fx:
            def mk5():
                lay = Image.new("RGBA", (W, int(H * 1.4)), (0, 0, 0, 0))
                d3 = ImageDraw.Draw(lay)
                r2 = random.Random(21)
                for _ in range(10):
                    x, y, rx = r2.random() * W, r2.random() * H * 1.4, r2.uniform(0.1, 0.25) * W
                    d3.ellipse((x - rx, y - rx * 0.7, x + rx, y + rx * 0.7), fill=(30, 28, 32, 80))
                return lay.filter(ImageFilter.GaussianBlur(H * 0.03))
            lay = _fxlayer(self, "smoke", mk5)
            off = int((H * 0.4 - (t * H * 0.04) % (H * 0.4)))
            ov.alpha_composite(lay.crop((0, off, W, off + H)))
        if "rec" in fx:
            if int(t * 2) % 2 == 0:
                r = H * 0.007
                dd.ellipse((W * 0.88 - r, H * 0.045 - r, W * 0.88 + r, H * 0.045 + r), fill=(235, 50, 50, 255))
            dd.text((W * 0.91, H * 0.045), "REC", font=font(H * 0.014), fill=(240, 240, 244, 230), anchor="lm")
        b.alpha_composite(ov)
        base = b.convert("RGB")
    return base


Scene.draw_fx = _draw_fx_v5


# ---- камера и цвет: поверх готового кадра
def _affine(im, z, rot, tx, ty):
    W, H = im.size
    th = math.radians(rot)
    c_, s_ = math.cos(th), math.sin(th)
    cx, cy = W / 2.0, H / 2.0
    a, b = c_ / z, s_ / z
    d_, e_ = -s_ / z, c_ / z
    c0 = (c_ * (-cx - tx) + s_ * (-cy - ty)) / z + cx
    f0 = (-s_ * (-cx - tx) + c_ * (-cy - ty)) / z + cy
    return im.transform((W, H), Image.AFFINE, (a, b, c0, d_, e_, f0), resample=Image.BILINEAR)


def _apply_cam(self, im, t, cam):
    W, H = self.W, self.H
    p = clamp(t / max(0.5, self.dur))
    z, rot, tx, ty = 1.0, 0.0, 0.0, 0.0
    if cam == "push":
        z = 1.02 + 0.22 * ease_io(p)
    elif cam == "pull":
        z = 1.24 - 0.22 * ease_io(p)
    elif cam == "punch":
        z = 1.02 + 0.3 * max(0.0, 1 - t / 0.45) ** 2 + 0.05 * p
    elif cam == "drift":
        z = 1.08
        tx, ty = math.sin(t * 0.6) * W * 0.025, math.cos(t * 0.45) * H * 0.012
    elif cam == "panl":
        z = 1.14
        tx = (0.5 - p) * W * 0.1
    elif cam == "panr":
        z = 1.14
        tx = (p - 0.5) * W * 0.1
    elif cam == "tiltup":
        z = 1.14
        ty = (0.5 - p) * H * 0.07
    elif cam == "tiltdown":
        z = 1.14
        ty = (p - 0.5) * H * 0.07
    elif cam == "handheld":
        z = 1.05
        tx = (math.sin(t * 7.1) * 0.004 + math.sin(t * 12.7) * 0.003) * W
        ty = (math.sin(t * 8.3 + 1) * 0.004 + math.sin(t * 15.1) * 0.003) * H
        rot = math.sin(t * 5.3) * 0.35
    elif cam == "orbit":
        z = 1.12
        rot = math.sin(p * math.pi * 2) * 2.2
        tx = math.sin(p * math.pi * 2) * W * 0.02
    elif cam == "dolly":
        z = 1.0 + 0.3 * ease_io(p)
        rot = (p - 0.5) * 1.6
    elif cam == "snap":
        z = 1.0 + 0.12 * (1 if (t % 1.6) < 0.1 else 0.0) + 0.04 * p
    elif cam == "whip":
        k = max(0.0, 1 - t / 0.3)
        z = 1.05
        tx = k * k * W * 0.45
        if k > 0.05:
            im = im.filter(ImageFilter.GaussianBlur(W * 0.012 * k))
    if abs(z - 1) < 1e-3 and abs(rot) < 1e-3 and abs(tx) < 0.5 and abs(ty) < 0.5:
        return im
    return _affine(im, max(1.0, z), rot, tx, ty)


def _mulc(im, rgb):
    return ImageChops.multiply(im, Image.new("RGB", im.size, rgb))


def _apply_grade(im, g):
    from PIL import ImageEnhance
    if g == "noir":
        im = ImageEnhance.Contrast(ImageOps.grayscale(im).convert("RGB")).enhance(1.25)
    elif g == "warm":
        im = _mulc(ImageEnhance.Color(im).enhance(1.12), (255, 236, 205))
    elif g == "cold":
        im = _mulc(ImageEnhance.Color(im).enhance(0.9), (205, 226, 255))
    elif g == "sepia":
        gr = ImageOps.grayscale(im)
        im = ImageOps.colorize(gr, (28, 16, 8), (252, 232, 190))
    elif g == "teal":
        gr = ImageOps.grayscale(im)
        sh = ImageOps.colorize(gr, (6, 30, 44), (255, 214, 168))
        im = Image.blend(ImageEnhance.Contrast(im).enhance(1.12), sh, 0.45)
    elif g == "dream":
        bl = im.filter(ImageFilter.GaussianBlur(im.width * 0.012))
        im = ImageChops.screen(im, bl.point(lambda v: int(v * 0.35)))
        im = ImageEnhance.Color(im).enhance(1.1)
    elif g == "horror":
        im = ImageEnhance.Brightness(_mulc(ImageEnhance.Color(im).enhance(0.45), (200, 230, 210))).enhance(0.82)
        im = ImageEnhance.Contrast(im).enhance(1.2)
    elif g == "cctv":
        gr = ImageOps.grayscale(im)
        im = ImageOps.colorize(ImageEnhance.Contrast(gr).enhance(1.15), (6, 12, 10), (200, 226, 214))
    elif g == "neon":
        im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.2)).enhance(1.5)
    elif g == "dusk":
        im = _mulc(im, (255, 214, 232))
        im = ImageEnhance.Contrast(im).enhance(1.1)
    elif g == "toxic":
        im = _mulc(ImageEnhance.Color(im).enhance(1.2), (214, 255, 200))
    elif g == "gold":
        im = _mulc(ImageEnhance.Contrast(im).enhance(1.1), (255, 228, 170))
    return im


_frame_v4 = Scene.frame


def _frame_v5(self, t):
    im = _frame_v4(self, t)
    cam = self.spec.get("cam")
    if cam in CAMS:
        try:
            im = _apply_cam(self, im, t, cam)
        except Exception:
            pass
    gr = self.spec.get("grade")
    if gr in GRADES:
        try:
            im = _apply_grade(im, gr)
        except Exception:
            pass
    return im


Scene.frame = _frame_v5

# ---- новые переходы между планами
_cut_frame_v4 = CutScene.frame


def _cut_frame_v5(self, t):
    im = _cut_frame_v4(self, t)
    i = 0
    for k in range(len(self.t0)):
        if t >= self.t0[k] - 1e-6:
            i = k
    lt = t - self.t0[i]
    tr = self.trans[i]
    TD = 0.3
    if i > 0 and lt < TD and tr in ("zoom", "glitch", "slide", "spin", "blur"):
        k = lt / TD
        W, H = self.W, self.H
        try:
            if tr == "zoom":
                im = _affine(im, 1.0 + 0.35 * (1 - ease_out(k)) ** 2, 0, 0, 0)
            elif tr == "spin":
                im = _affine(im, 1.0 + 0.3 * (1 - k), 14 * (1 - ease_out(k)), 0, 0)
            elif tr == "blur":
                im = im.filter(ImageFilter.GaussianBlur(W * 0.02 * (1 - k)))
            elif tr == "slide":
                pv = self.sc[i - 1].frame(self.t1[i - 1] - self.t0[i - 1] + lt)
                off = int(W * ease_io(k))
                out = Image.new("RGB", (W, H))
                out.paste(pv, (-off, 0))
                out.paste(im, (W - off, 0))
                im = out
            elif tr == "glitch":
                rnd = random.Random(int(lt * 60) + 3)
                arr = im.copy()
                for _ in range(7):
                    y0 = rnd.randint(0, H - 4)
                    hh = rnd.randint(int(H * 0.01), int(H * 0.07))
                    arr.paste(ImageChops.offset(im.crop((0, y0, W, min(H, y0 + hh))), rnd.randint(-int(W * 0.1), int(W * 0.1)), 0), (0, y0))
                r, g, bl = arr.split()
                sh = int(W * 0.02 * (1 - k))
                im = Image.merge("RGB", (ImageChops.offset(r, sh, 0), g, ImageChops.offset(bl, -sh, 0)))
        except Exception:
            pass
    return im


CutScene.frame = _cut_frame_v5

# ---- нормализация: новые поля сцены (cam, grade, look), больше элементов, проверка предметов
_norm_one_v6 = _norm_one


def _norm_one(spec, heroes, text, idx, vertical):
    out = _norm_one_v6(spec, heroes, text, idx, vertical)
    sp = spec or {}
    if sp.get("cam") in CAMS:
        out["cam"] = sp["cam"]
    if sp.get("grade") in GRADES:
        out["grade"] = sp["grade"]
    if sp.get("look") in LOOK_FUNCS:
        out["look"] = sp["look"]
    els = []
    for e in (sp.get("elements") or [])[:9]:
        if isinstance(e, dict) and e.get("type") in ELEMENTS:
            e = dict(e)
            try:
                e["at"] = clamp(float(e.get("at", 0.2) or 0.2), 0, 60)
            except (TypeError, ValueError):
                e["at"] = 0.2
            if e["type"] == "prop":
                kd = _PROP_ALIAS.get(str(e.get("kind", "")).strip().lower(), str(e.get("kind", "")).strip().lower())
                e["kind"] = kd if kd in PROP_DEF else "gift"
            els.append(e)
    if els:
        out["elements"] = els
    fx = sp.get("fx")
    fx = [fx] if isinstance(fx, str) else fx
    out["fx"] = [x for x in (fx or []) if x in FXS][:3]
    return out


_plan_prompt_v5 = plan_prompt

NEW_HELP2 = """
V4 PACK (use these to make every scene look like a premium viral short):
LOCATIONS (bg): taxi(night road, dashcam), underground(soil, ant tunnels), meadow, bar, topdown(night street from above), dusk(violet sunset city),
  hospital, forest, desert, mountain, cave, castle, battlefield, graveyard, apocalypse, office, subway, stadium, farm, jungle, arctic, reef,
  steppe(Kazakh steppe with a yurt), aul(Kazakh village), cityday, highway, basement, neoncity, bunker, snowvillage.
PROPS: element {"type":"prop","kind":K,"pos":[x,y]|"from":[x,y],"to":[x,y],"size":0.1-0.7,"anim":A,"n":1-12,"spread":0.2-0.9,"layer":"back"|"front","look":L,"screen":"call|chat|map|dark"}
  kinds: vehicles car taxi police ambulance bus truck moto bike plane helicopter tank ship train rocket ufo;
  things phone laptop tv cctv camera mic headphones key lamp flashlight envelope book bag money gift cake trophy cup beer bottle burger pizza apple house building door window chair table bed sofa tree flag gravestone coffin pumpkin campfire tent yurt shield crown skull bomb heart3d;
  animals dog cat horse cow sheep pig camel wolf bear lion elephant fox deer rabbit goat mouse bird eagle chicken penguin owl duck fish shark snake spider ant bee frog bat dragon dino monkey turtle butterfly crocodile;
  monsters zombie skeleton robot alien bugman ghostsheet.  anim: drive walk fly swim crawl hop bounce float shake spin sway pulse wobble fall zoom (use from/to to move across the screen; n with spread makes a crowd, swarm or zombie horde).
  Use layer "back" for props that stand behind the heroes (cars, houses, animals). Props can be a whole scene by themselves.
SCREENS (elements): statusbar{clock:"03:12:39",right|label,from,to,unit} ordercard{tag,rows[{k,v}],button,press} ratingcard{name,rating,trips}
  routemap{label,dest,eta,span} checklist{title,tone:"green"|"red",items[{text,ok}]} cctv{cam,time,speed,boxes[{x,y,w,h,label,move}]}
  protocol{title,sub,rows[{text,check}],cols[{head,stamp,sub}],stamp} slam{text,color,angle} ribbon{text,pos,color:"#F5A3C7"} signpost{text,pos} polaroid{caption,pos} notif{text,pos}
HERO LOOKS (style2d for a hero): selfie, ghost, sticker, bug, lowpoly, cctv, cartoon, paper, sketch, pixel, neon, noir, clay, toon3d, plastic, glass, zombie, robot, skeleton, alien, and 3D/stylised variants.
SCENE LOOK: "look": flat|cartoon|sticker|clay|plastic|toon3d|lowpoly|cctv|neon|noir|pixel|paper|sketch|glass makes all props match the heroes.
CAMERA: "cam": push|pull|punch|drift|panl|panr|tiltup|tiltdown|handheld|whip|orbit|dolly|snap.  COLOR: "grade": teal|noir|warm|cold|sepia|dream|horror|cctv|neon|dusk|toxic|gold.
fx also: scan, grain, bokeh, lightning, shake, vhs, embers, smoke, rec, flare. Cut transitions also: zoom, glitch, slide, spin, blur.
Hooks: cam "punch" + a bignum/title; tension: cam "push" + fx grain + grade horror; surveillance: bg bar/topdown + cctv element + grade cctv.
"""


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v5(lang_name, aibg) + "\n" + NEW_HELP2


# ===== Казахские шрифты: папка fonts рядом с программой =====
def _kk_fonts_dir():
    import os as _os
    cands = []
    if getattr(sys, "_MEIPASS", None):
        cands.append(_os.path.join(sys._MEIPASS, "fonts"))
    cands.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "fonts"))
    for c in cands:
        if _os.path.isdir(c):
            return c
    return None


_KKD = _kk_fonts_dir()
if _KKD:
    import os as _os2
    _extra = [_os2.path.join(_KKD, n) for n in ("Inter-Bold.otf", "DejaVuSans-Bold.ttf",
                                                "LiberationSans-Bold.ttf", "Carlito-Bold.ttf")]
    for _p in _extra:
        if _p not in _FONT_NAMES:
            _FONT_NAMES.append(_p)
    _FONTS.clear()


# =====================================================================================================
# ОДЕЖДА ПО СИТУАЦИИ: герой переодевается (солдат, медик, раненый, зимний камуфляж, офицер, гражданская ...)
# spec: {"chars":[{"who":"Азат","outfit":"soldier"}]}  или  {"outfit":"medic"} для всех;  герой: "outfit2d"
# =====================================================================================================
# ключ: (подпись, цвет формы или None, цвет головного убора)
OUTFITS = {
    "civil":   ("Гражданская (своя)", None, None),
    "soldier": ("Солдат: бронежилет и каска", (78, 92, 56), (84, 98, 62)),
    "camo":    ("Камуфляж: форма и кепи", (98, 108, 70), (92, 100, 66)),
    "winter":  ("Зимний камуфляж: ушанка", (206, 212, 220), (232, 234, 238)),
    "desert":  ("Пустынная форма: панама", (186, 156, 104), (196, 170, 118)),
    "medic":   ("Медик: красный крест", (232, 234, 238), (244, 244, 246)),
    "officer": ("Офицер: фуражка и награды", (52, 70, 54), (46, 62, 48)),
    "wounded": ("Раненый: бинты", (112, 104, 84), (240, 240, 238)),
    "pilot":   ("Лётчик: шлем и очки", (92, 102, 116), (120, 84, 54)),
    "tanker":  ("Танкист: шлемофон", (38, 40, 46), (30, 32, 38)),
    "special": ("Спецназ: чёрная экипировка", (30, 32, 38), (34, 36, 42)),
    "sniper":  ("Снайпер: маскировка", (72, 88, 54), (66, 82, 48)),
    "police":  ("Полиция: синяя форма", (44, 64, 116), (36, 52, 96)),
    "refugee": ("Беженец: тёплая куртка", (124, 116, 106), (96, 98, 110)),
    "suit":    ("Костюм и галстук", (38, 44, 68), None),
    "hospital": ("Больничная одежда", (170, 204, 224), None),
}
OUTFIT_ORDER = list(OUTFITS)
HATS += ["o:" + _k for _k in OUTFITS if _k != "civil" and _k not in HATS]


def _o_poly(d, pts, fill, ol=None, w=1):
    d.polygon(pts, fill=fill, outline=ol)


def _o_torso(d, cx, cy, u, key):
    by = cy + 1.15 * u
    bot = cy + 4.75 * u
    lw = max(1, int(0.06 * u))
    dk = (24, 26, 22)
    if key in ("soldier", "special", "sniper", "tanker"):
        vc = {"soldier": (54, 64, 42), "special": (52, 54, 60), "sniper": (50, 62, 38), "tanker": (60, 60, 66)}[key]
        d.polygon([(cx - 0.98 * u, by + 0.12 * u), (cx + 0.98 * u, by + 0.12 * u), (cx + 0.9 * u, cy + 4.0 * u), (cx - 0.9 * u, cy + 4.0 * u)], fill=vc, outline=dk)
        for sgn in (-1, 1):
            d.rectangle((cx + sgn * 0.45 * u - 0.32 * u, cy + 3.0 * u, cx + sgn * 0.45 * u + 0.32 * u, cy + 3.75 * u), fill=shade(vc, 1.25), outline=dk)
            d.line([(cx + sgn * 0.5 * u, by + 0.1 * u), (cx + sgn * 0.5 * u, cy + 2.9 * u)], fill=shade(vc, 0.7), width=lw)
        d.line([(cx, by + 0.15 * u), (cx, cy + 3.95 * u)], fill=shade(vc, 0.6), width=lw)
        d.rectangle((cx - 0.3 * u, cy + 1.9 * u, cx + 0.3 * u, cy + 2.3 * u), fill=shade(vc, 1.3), outline=dk)
        if key == "soldier":
            d.polygon([(cx - 1.25 * u, cy + 4.0 * u), (cx + 1.25 * u, cy + 4.0 * u), (cx + 1.2 * u, cy + 4.2 * u), (cx - 1.2 * u, cy + 4.2 * u)], fill=(40, 36, 28))
        if key == "sniper":
            rnd = random.Random(7)
            for _ in range(26):
                x0 = cx + rnd.uniform(-1.3, 1.3) * u
                y0 = by + rnd.uniform(0.0, 3.4) * u
                d.line([(x0, y0), (x0 + rnd.uniform(-0.2, 0.2) * u, y0 + rnd.uniform(0.2, 0.5) * u)], fill=rnd.choice([(86, 104, 58), (52, 64, 36), (110, 112, 70)]), width=max(2, int(0.1 * u)))
    elif key in ("camo", "winter", "desert"):
        cols = {"camo": [(66, 74, 46), (132, 128, 86), (48, 46, 34)], "winter": [(150, 158, 170), (230, 232, 238), (120, 128, 142)],
                "desert": [(150, 122, 78), (214, 188, 140), (120, 96, 60)]}[key]
        rnd = random.Random(11)
        for _ in range(9):
            x0 = cx + rnd.uniform(-1.05, 0.7) * u
            y0 = by + rnd.uniform(0.2, 3.1) * u
            d.ellipse((x0, y0, x0 + rnd.uniform(0.5, 0.9) * u, y0 + rnd.uniform(0.35, 0.7) * u), fill=rnd.choice(cols))
        d.line([(cx - 1.28 * u, cy + 4.0 * u), (cx + 1.28 * u, cy + 4.0 * u)], fill=(60, 50, 38), width=max(2, int(0.2 * u)))
    elif key == "medic":
        d.ellipse((cx - 0.5 * u, by + 0.9 * u, cx + 0.5 * u, by + 1.9 * u), fill=(250, 250, 250), outline=(190, 190, 196), width=lw)
        d.rectangle((cx - 0.34 * u, by + 1.28 * u, cx + 0.34 * u, by + 1.52 * u), fill=(214, 40, 40))
        d.rectangle((cx - 0.12 * u, by + 0.98 * u, cx + 0.12 * u, by + 1.82 * u), fill=(214, 40, 40))
        d.line([(cx - 1.1 * u, by + 0.1 * u), (cx + 0.9 * u, cy + 4.3 * u)], fill=(86, 104, 66), width=max(2, int(0.22 * u)))
        d.rounded_rectangle((cx + 0.6 * u, cy + 3.5 * u, cx + 1.4 * u, cy + 4.4 * u), radius=0.15 * u, fill=(86, 104, 66), outline=dk)
    elif key == "officer":
        d.polygon([(cx - 0.5 * u, by + 0.05 * u), (cx - 0.05 * u, by + 0.05 * u), (cx - 0.12 * u, by + 1.4 * u)], fill=(238, 238, 236))
        d.polygon([(cx + 0.5 * u, by + 0.05 * u), (cx + 0.05 * u, by + 0.05 * u), (cx + 0.12 * u, by + 1.4 * u)], fill=(238, 238, 236))
        d.polygon([(cx - 0.12 * u, by + 0.15 * u), (cx + 0.12 * u, by + 0.15 * u), (cx + 0.16 * u, by + 1.6 * u), (cx - 0.16 * u, by + 1.6 * u)], fill=(170, 40, 40))
        for sgn in (-1, 1):
            d.rectangle((cx + sgn * 1.22 * u - 0.3 * u, by + 0.0 * u, cx + sgn * 1.22 * u + 0.3 * u, by + 0.3 * u), fill=(224, 184, 64), outline=(120, 90, 20))
        for i_, mc in enumerate(((224, 184, 64), (200, 50, 50), (224, 184, 64))):
            mx = cx - 0.85 * u + i_ * 0.3 * u
            d.ellipse((mx - 0.12 * u, by + 1.2 * u, mx + 0.12 * u, by + 1.44 * u), fill=mc, outline=(120, 90, 20))
        d.rectangle((cx - 1.3 * u, cy + 3.8 * u, cx + 1.3 * u, cy + 4.1 * u), fill=(110, 70, 36))
        d.rectangle((cx - 0.22 * u, cy + 3.76 * u, cx + 0.22 * u, cy + 4.14 * u), fill=(230, 190, 70), outline=(120, 90, 20))
    elif key == "wounded":
        d.polygon([(cx - 1.0 * u, by + 0.2 * u), (cx - 0.5 * u, by + 0.1 * u), (cx + 1.0 * u, by + 2.4 * u), (cx + 0.5 * u, by + 2.6 * u)], fill=(244, 244, 240), outline=(176, 176, 170))
        d.ellipse((cx + 0.1 * u, by + 1.2 * u, cx + 0.55 * u, by + 1.65 * u), fill=(190, 40, 40))
        zz = [(cx - 1.3 * u, cy + 4.3 * u)]
        for i_ in range(1, 9):
            zz.append((cx - 1.3 * u + i_ * 0.325 * u, cy + (4.75 if i_ % 2 else 4.4) * u))
        d.line(zz, fill=(70, 64, 50), width=max(2, int(0.1 * u)))
        d.rectangle((cx - 1.3 * u - 0.1 * u, by + 2.9 * u, cx - 0.7 * u, by + 3.5 * u), fill=(244, 244, 240), outline=(176, 176, 170))
    elif key == "pilot":
        d.rounded_rectangle((cx - 0.9 * u, by + 0.0 * u, cx + 0.9 * u, by + 0.6 * u), radius=0.25 * u, fill=(238, 238, 236))
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.8 * u, by + 0.3 * u), (cx + sgn * 0.2 * u, cy + 3.7 * u)], fill=(96, 64, 40), width=max(2, int(0.16 * u)))
        d.rectangle((cx - 0.25 * u, cy + 2.7 * u, cx + 0.25 * u, cy + 3.1 * u), fill=(220, 196, 90), outline=dk)
    elif key == "police":
        d.polygon([(cx - 0.9 * u, by + 0.9 * u), (cx - 0.5 * u, by + 0.8 * u), (cx - 0.5 * u, by + 1.4 * u), (cx - 0.7 * u, by + 1.65 * u), (cx - 0.9 * u, by + 1.4 * u)], fill=(232, 196, 70), outline=(120, 90, 20))
        d.rectangle((cx - 1.3 * u, cy + 3.8 * u, cx + 1.3 * u, cy + 4.1 * u), fill=(26, 28, 34))
        d.rectangle((cx - 0.2 * u, cy + 3.76 * u, cx + 0.2 * u, cy + 4.14 * u), fill=(200, 200, 206))
        d.rectangle((cx - 0.3 * u, by + 0.15 * u, cx + 0.3 * u, by + 0.5 * u), fill=(26, 40, 80))
    elif key == "refugee":
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.75 * u, by + 0.1 * u), (cx + sgn * 0.6 * u, cy + 3.7 * u)], fill=(70, 56, 44), width=max(2, int(0.2 * u)))
        d.rectangle((cx - 0.9 * u, cy + 3.4 * u, cx + 0.9 * u, cy + 3.7 * u), fill=(70, 56, 44))
        d.rectangle((cx - 0.5 * u, by + 0.2 * u, cx + 0.5 * u, by + 0.6 * u), fill=(150, 56, 56))
    elif key == "suit":
        d.polygon([(cx - 0.55 * u, by + 0.05 * u), (cx + 0.55 * u, by + 0.05 * u), (cx, by + 2.3 * u)], fill=(246, 246, 248))
        d.polygon([(cx - 0.12 * u, by + 0.3 * u), (cx + 0.12 * u, by + 0.3 * u), (cx + 0.2 * u, by + 1.8 * u), (cx, by + 2.1 * u), (cx - 0.2 * u, by + 1.8 * u)], fill=(176, 36, 48))
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.55 * u, by + 0.05 * u), (cx + sgn * 0.12 * u, by + 2.3 * u), (cx + sgn * 0.3 * u, cy + 4.7 * u)], fill=(20, 24, 40), width=max(2, int(0.07 * u)))
    elif key == "hospital":
        d.polygon([(cx - 0.6 * u, by + 0.05 * u), (cx + 0.6 * u, by + 0.05 * u), (cx, by + 0.9 * u)], fill=(244, 248, 250))
        for yy in (1.6, 2.5, 3.4):
            d.ellipse((cx + 0.5 * u, by + yy * u, cx + 0.62 * u, by + (yy + 0.12) * u), fill=(120, 150, 170))


def _o_gear(d, cx, cy, u, key, col):
    dark = shade(col, 0.66)
    lw = max(1, int(0.06 * u))
    if key in ("soldier", "medic", "special"):
        d.pieslice((cx - 1.12 * u, cy - 1.5 * u, cx + 1.12 * u, cy + 0.6 * u), 180, 360, fill=col, outline=dark)
        d.rounded_rectangle((cx - 1.22 * u, cy - 0.62 * u, cx + 1.22 * u, cy - 0.4 * u), radius=0.1 * u, fill=dark)
        for sgn in (-1, 1):
            d.line([(cx + sgn * 1.05 * u, cy - 0.4 * u), (cx + sgn * 0.95 * u, cy + 0.55 * u)], fill=dark, width=lw)
        if key == "soldier":
            rnd = random.Random(3)
            for _ in range(5):
                x0 = cx + rnd.uniform(-0.8, 0.5) * u
                d.ellipse((x0, cy - 1.3 * u + rnd.uniform(0, 0.4) * u, x0 + 0.5 * u, cy - 0.85 * u), fill=shade(col, rnd.choice((0.8, 1.2))))
        if key == "medic":
            d.ellipse((cx - 0.3 * u, cy - 1.18 * u, cx + 0.3 * u, cy - 0.74 * u), fill=(250, 250, 250))
            d.rectangle((cx - 0.2 * u, cy - 1.02 * u, cx + 0.2 * u, cy - 0.9 * u), fill=(214, 40, 40))
            d.rectangle((cx - 0.06 * u, cy - 1.14 * u, cx + 0.06 * u, cy - 0.78 * u), fill=(214, 40, 40))
        if key == "special":
            for sgn in (-1, 1):
                d.ellipse((cx + sgn * 0.46 * u - 0.36 * u, cy - 0.95 * u, cx + sgn * 0.46 * u + 0.36 * u, cy - 0.5 * u), fill=(120, 190, 220), outline=(20, 20, 26), width=lw)
            d.line([(cx - 1.1 * u, cy - 0.72 * u), (cx + 1.1 * u, cy - 0.72 * u)], fill=(20, 20, 26), width=lw)
    elif key in ("officer", "police"):
        d.ellipse((cx - 1.28 * u, cy - 1.5 * u, cx + 1.28 * u, cy - 0.85 * u), fill=col, outline=dark)
        d.rounded_rectangle((cx - 1.06 * u, cy - 0.95 * u, cx + 1.06 * u, cy - 0.4 * u), radius=0.12 * u, fill=col, outline=dark)
        d.rectangle((cx - 1.06 * u, cy - 0.62 * u, cx + 1.06 * u, cy - 0.46 * u), fill=(176, 36, 48) if key == "officer" else (20, 24, 40))
        d.ellipse((cx - 0.95 * u, cy - 0.48 * u, cx + 1.4 * u, cy - 0.2 * u), fill=(20, 20, 24))
        d.ellipse((cx - 0.17 * u, cy - 0.9 * u, cx + 0.17 * u, cy - 0.56 * u), fill=(230, 190, 70), outline=(120, 90, 20))
    elif key == "winter":
        d.pieslice((cx - 1.12 * u, cy - 1.5 * u, cx + 1.12 * u, cy + 0.5 * u), 180, 360, fill=col, outline=(170, 176, 186))
        d.rounded_rectangle((cx - 1.2 * u, cy - 0.7 * u, cx + 1.2 * u, cy - 0.3 * u), radius=0.18 * u, fill=(246, 246, 248), outline=(170, 176, 186))
        for sgn in (-1, 1):
            d.rounded_rectangle((cx + sgn * 1.02 * u - 0.24 * u, cy - 0.5 * u, cx + sgn * 1.02 * u + 0.24 * u, cy + 0.75 * u), radius=0.2 * u, fill=col, outline=(170, 176, 186))
        d.ellipse((cx - 0.18 * u, cy - 1.12 * u, cx + 0.18 * u, cy - 0.78 * u), fill=(214, 176, 70), outline=(120, 90, 20))
    elif key == "wounded":
        d.rounded_rectangle((cx - 1.04 * u, cy - 0.86 * u, cx + 1.04 * u, cy - 0.42 * u), radius=0.14 * u, fill=col, outline=(176, 176, 170))
        d.line([(cx - 0.9 * u, cy - 0.86 * u), (cx + 0.3 * u, cy - 0.42 * u)], fill=(214, 214, 210), width=lw)
        d.ellipse((cx + 0.35 * u, cy - 0.78 * u, cx + 0.72 * u, cy - 0.46 * u), fill=(190, 40, 40))
        d.polygon([(cx - 1.0 * u, cy - 0.55 * u), (cx - 1.5 * u, cy - 0.3 * u), (cx - 1.4 * u, cy - 0.05 * u), (cx - 0.95 * u, cy - 0.4 * u)], fill=col, outline=(176, 176, 170))
    elif key == "pilot":
        d.pieslice((cx - 1.1 * u, cy - 1.48 * u, cx + 1.1 * u, cy + 0.7 * u), 180, 360, fill=col, outline=dark)
        for sgn in (-1, 1):
            d.rounded_rectangle((cx + sgn * 1.0 * u - 0.22 * u, cy - 0.5 * u, cx + sgn * 1.0 * u + 0.22 * u, cy + 0.6 * u), radius=0.18 * u, fill=col, outline=dark)
            d.ellipse((cx + sgn * 0.45 * u - 0.38 * u, cy - 1.05 * u, cx + sgn * 0.45 * u + 0.38 * u, cy - 0.5 * u), fill=(150, 210, 236), outline=(30, 30, 36), width=lw + 1)
        d.line([(cx - 1.1 * u, cy - 0.78 * u), (cx + 1.1 * u, cy - 0.78 * u)], fill=(30, 30, 36), width=lw + 1)
    elif key == "tanker":
        d.pieslice((cx - 1.12 * u, cy - 1.45 * u, cx + 1.12 * u, cy + 0.6 * u), 180, 360, fill=col, outline=(70, 70, 78))
        for sgn in (-1, 1):
            d.rounded_rectangle((cx + sgn * 1.02 * u - 0.25 * u, cy - 0.55 * u, cx + sgn * 1.02 * u + 0.25 * u, cy + 0.7 * u), radius=0.2 * u, fill=col, outline=(70, 70, 78))
        for x_ in (-0.5, 0.0, 0.5):
            d.line([(cx + x_ * u, cy - 1.35 * u), (cx + x_ * u, cy - 0.5 * u)], fill=(70, 70, 78), width=lw)
        d.rectangle((cx - 1.15 * u, cy - 0.66 * u, cx + 1.15 * u, cy - 0.5 * u), fill=(70, 70, 78))
    elif key == "sniper":
        d.pieslice((cx - 1.25 * u, cy - 1.6 * u, cx + 1.25 * u, cy + 1.0 * u), 180, 360, fill=col)
        for sgn in (-1, 1):
            d.rounded_rectangle((cx + sgn * 1.05 * u - 0.28 * u, cy - 0.8 * u, cx + sgn * 1.05 * u + 0.28 * u, cy + 1.0 * u), radius=0.2 * u, fill=col)
        rnd = random.Random(5)
        for _ in range(22):
            x0 = cx + rnd.choice((-1, 1)) * rnd.uniform(0.85, 1.25) * u if rnd.random() < 0.5 else cx + rnd.uniform(-1.0, 1.0) * u
            y0 = cy + (rnd.uniform(-1.45, -0.85) if abs(x0 - cx) < 0.85 * u else rnd.uniform(-1.2, 0.7)) * u
            d.line([(x0, y0), (x0 + rnd.uniform(-0.2, 0.2) * u, y0 + 0.3 * u)], fill=rnd.choice([(96, 116, 62), (46, 58, 34), (120, 120, 74)]), width=max(2, int(0.09 * u)))
    elif key == "desert":
        d.polygon([(cx - 0.8 * u, cy - 0.2 * u), (cx - 0.62 * u, cy - 1.12 * u), (cx + 0.62 * u, cy - 1.12 * u), (cx + 0.8 * u, cy - 0.2 * u)], fill=col, outline=dark)
        d.ellipse((cx - 1.3 * u, cy - 0.5 * u, cx + 1.3 * u, cy - 0.02 * u), fill=shade(col, 0.82), outline=dark)
        d.polygon([(cx - 0.8 * u, cy - 0.2 * u), (cx - 0.62 * u, cy - 1.12 * u), (cx + 0.62 * u, cy - 1.12 * u), (cx + 0.8 * u, cy - 0.2 * u)], fill=col)
        d.line([(cx - 0.76 * u, cy - 0.45 * u), (cx + 0.76 * u, cy - 0.45 * u)], fill=dark, width=lw + 1)
    elif key == "camo":
        d.pieslice((cx - 1.04 * u, cy - 1.3 * u, cx + 1.04 * u, cy + 0.62 * u), 180, 360, fill=col)
        rnd = random.Random(9)
        for _ in range(4):
            x0 = cx + rnd.uniform(-0.9, 0.3) * u
            d.ellipse((x0, cy - 1.15 * u + rnd.uniform(0, 0.4) * u, x0 + 0.55 * u, cy - 0.75 * u), fill=rnd.choice([(60, 68, 42), (132, 128, 86)]))
        d.rounded_rectangle((cx - 0.05 * u, cy - 0.5 * u, cx + 1.45 * u, cy - 0.32 * u), radius=0.09 * u, fill=shade(col, 0.7))
    elif key == "refugee":
        d.pieslice((cx - 1.04 * u, cy - 1.34 * u, cx + 1.04 * u, cy + 0.7 * u), 180, 360, fill=col)
        d.rounded_rectangle((cx - 1.04 * u, cy - 0.56 * u, cx + 1.04 * u, cy - 0.3 * u), radius=0.1 * u, fill=dark)


_draw_hat_v8 = draw_hat


def draw_hat(d, cx, cy, r, hat):
    kind = hat[0]
    if isinstance(kind, str) and kind.startswith("o:"):
        key = kind[2:]
        o = OUTFITS.get(key)
        if o:
            _o_torso(d, cx, cy, r, key)
            if o[2] is not None:
                _o_gear(d, cx, cy, r, key, tuple(o[2]))
        return
    _draw_hat_v8(d, cx, cy, r, hat)


_norm_spec_v8 = norm_spec


def _dress(out_chars, raw, scope, parent, by):
    """Одежда и поза героев. Приоритет: выбор на сцену (кнопка) > «держать наряд» у героя > решение Claude > наряд сцены > наряд героя."""
    raw = raw if isinstance(raw, list) else []
    force = str(scope.get("outfit_force") or parent.get("outfit_force") or "").strip().lower()
    scene_o = str(scope.get("outfit") or parent.get("outfit") or "").strip().lower()
    pforce = str(scope.get("pose_force") or parent.get("pose_force") or "").strip().lower()
    sforce = str(scope.get("seat_force") or parent.get("seat_force") or "").strip().lower()
    per = {}
    for rc in raw:
        if isinstance(rc, dict) and rc.get("who"):
            per.setdefault(str(rc["who"]).strip().lower(), rc)
    for c in out_chars:
        who = str(c.get("who", "")).strip().lower()
        rc = per.get(who) or {}
        h = by.get(who) or {}
        hero_o = str(h.get("outfit2d") or "")
        lock = bool(h.get("outfit_lock")) and hero_o in OUTFITS
        key = force or (hero_o if lock else "") or str(rc.get("outfit") or "").strip().lower() or scene_o or hero_o
        if key in OUTFITS and key != "civil":
            body, hatc = OUTFITS[key][1], OUTFITS[key][2]
            if body:
                c["rgb"] = body
            c["hat"] = "o:" + key
            c["hatrgb"] = tuple(hatc or body or (200, 200, 200))
            c["outfit"] = key
        elif key == "civil":
            c.pop("outfit", None)
        pz = pforce or str(rc.get("pose") or scope.get("pose") or "").strip().lower()
        if pz in ("sit", "lie", "drive"):
            c["pose"] = pz
            sz = sforce or str(rc.get("seat") or scope.get("seat") or "").strip().lower()
            if sz:
                c["seat"] = sz
        elif pz == "stand":
            c.pop("pose", None)


def norm_spec(spec, heroes, text="", idx=0, vertical=False):
    out = _norm_spec_v8(spec, heroes, text, idx, vertical)
    if not isinstance(spec, dict):
        return out
    by = {str(h.get("name", "")).strip().lower(): h for h in heroes or [] if isinstance(h, dict)}
    _dress(out.get("chars", []), spec.get("chars"), spec, {}, by)
    raw_cuts = [c for c in (spec.get("cuts") or []) if isinstance(c, dict)][:4]
    for oc, rc in zip(out.get("cuts") or [], raw_cuts):
        _dress(oc.get("chars", []), rc.get("chars"), rc, spec, by)
    if spec.get("pov") and isinstance(out.get("elements"), list):
        out["elements"].append({"type": "pov", "kind": str(spec["pov"])})
    return out


_plan_prompt_v8 = plan_prompt

NEW_HELP3 = """
OUTFITS (clothes change with the situation): on any hero in "chars" add "outfit":K. K = civil | soldier | camo | winter | desert | medic | officer | wounded | pilot | tanker | special | sniper | police | refugee | suit | hospital.
  A hero may change outfit from scene to scene. For stories about war, army, rescue or any changing situation ALWAYS dress heroes to match the moment:
  peaceful home/street = civil (or suit at work); call-up / battle = soldier or camo; snow/winter front = winter; hot front = desert; hit or injured = wounded; hospital / helping the injured = medic or hospital;
  HQ, orders, ceremony = officer; flight = pilot; tank = tanker; assault = special; hiding / watching = sniper; escape from war = refugee; return to peace = civil again.
  Never leave a war story with everyone in the same clothes. Optional whole-scene default: top-level "outfit":K.
"""


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v8(lang_name, aibg) + "\n" + NEW_HELP3


# =====================================================================================================
# МИР: марки/классы машин, больше предметов, ПОЗЫ (сидит, лежит, за рулём) и ВИД ОТ ПЕРВОГО ЛИЦА (pov)
# =====================================================================================================
_WIN = (170, 214, 240)


def _car_gen(p, c, body=None, poly=None, cabin=None, wins=(), wheels=((40, 70, 11), (122, 70, 11)), extra=None, lights=True):
    if poly:
        p.poly(poly, c)
    elif body:
        p.rect(body[0], body[1], body[2], body[3], c, r=body[4] if len(body) > 4 else 8)
    if cabin:
        p.poly(cabin, _sh(c, 0.92))
    for w in wins:
        p.poly(w, _WIN, ow=1.0)
    if lights:
        p.rect(148, 46, 158, 54, (255, 232, 130), r=3, o=False)
        p.rect(2, 48, 10, 56, (230, 70, 70), r=3, o=False)
    if extra:
        extra(p, c)
    for x, y, r in wheels:
        _wheel(p, x, y, r)


def _ex_line(p, c):
    p.rect(10, 62, 150, 68, _sh(c, 0.7), r=3, o=False)


@prop("sedan", 160, 84, (36, 70, 150), "седан")
def _pr_sedan(p, c, v):
    _car_gen(p, c, body=(6, 42, 154, 68, 9), cabin=[(34, 42), (54, 19), (108, 19), (134, 42)],
             wins=[[(40, 40), (57, 22), (80, 22), (80, 40)], [(84, 40), (84, 22), (106, 22), (124, 40)]], extra=_ex_line)


@prop("coupe", 160, 84, (236, 200, 40), "купе")
def _pr_coupe(p, c, v):
    _car_gen(p, c, body=(6, 44, 154, 68, 9), cabin=[(44, 44), (68, 22), (104, 22), (138, 44)],
             wins=[[(50, 42), (70, 25), (84, 25), (84, 42)], [(88, 42), (88, 25), (102, 25), (126, 42)]], extra=_ex_line)


def _ex_spoiler(p, c):
    p.rect(2, 36, 28, 40, _sh(c, 0.6), r=1)
    p.rect(8, 40, 11, 50, _sh(c, 0.6), r=0, o=False)
    p.rect(8, 56, 150, 64, _sh(c, 0.72), r=2, o=False)


@prop("sport", 160, 84, (210, 40, 50), "спорткар")
def _pr_sport(p, c, v):
    _car_gen(p, c, poly=[(4, 66), (8, 54), (40, 46), (74, 30), (112, 30), (148, 46), (158, 58), (158, 66)],
             wins=[[(78, 44), (90, 33), (108, 33), (128, 44)]], wheels=((38, 68, 11), (124, 68, 11)), extra=_ex_spoiler)


@prop("supercar", 160, 84, (250, 200, 20), "суперкар")
def _pr_super(p, c, v):
    def ex(p, c):
        _ex_spoiler(p, c)
        p.poly([(70, 56), (92, 52), (92, 62), (70, 64)], (20, 20, 26), o=False)
    _car_gen(p, c, poly=[(2, 64), (8, 54), (60, 44), (92, 28), (118, 30), (150, 50), (158, 62), (156, 67), (2, 67)],
             wins=[[(96, 42), (102, 32), (114, 33), (132, 47)]], wheels=((36, 66, 11), (124, 66, 11)), extra=ex)


@prop("suv", 160, 84, (30, 34, 40), "внедорожник")
def _pr_suv(p, c, v):
    def ex(p, c):
        p.line([(26, 11), (120, 11)], 1.6, (150, 154, 164))
        p.rect(10, 60, 152, 68, _sh(c, 0.7), r=3, o=False)
    _car_gen(p, c, body=(6, 32, 154, 68, 8), cabin=[(20, 32), (28, 10), (122, 10), (146, 32)],
             wins=[[(26, 30), (32, 14), (60, 14), (60, 30)], [(64, 30), (64, 14), (90, 14), (90, 30)], [(94, 30), (94, 14), (120, 14), (136, 30)]],
             wheels=((40, 70, 13), (122, 70, 13)), extra=ex)


@prop("pickup", 170, 84, (190, 70, 40), "пикап")
def _pr_pickup(p, c, v):
    def ex(p, c):
        p.rect(8, 36, 88, 46, _sh(c, 0.6), r=2)
        p.rect(10, 62, 160, 68, _sh(c, 0.7), r=3, o=False)
    _car_gen(p, c, body=(6, 44, 164, 68, 6), cabin=[(92, 44), (102, 18), (136, 18), (160, 44)],
             wins=[[(98, 42), (106, 22), (132, 22), (148, 42)]], wheels=((40, 70, 12), (130, 70, 12)), extra=ex)


@prop("hatch", 150, 84, (80, 170, 120), "хэтчбек")
def _pr_hatch(p, c, v):
    _car_gen(p, c, body=(8, 42, 148, 68, 9), cabin=[(24, 42), (40, 18), (100, 18), (130, 42)],
             wins=[[(30, 40), (43, 21), (64, 21), (64, 40)], [(68, 40), (68, 21), (98, 21), (120, 40)]], extra=_ex_line)


@prop("minivan", 160, 84, (110, 130, 200), "минивэн")
def _pr_minivan(p, c, v):
    _car_gen(p, c, poly=[(6, 68), (6, 36), (34, 14), (118, 14), (152, 38), (154, 68)],
             wins=[[(14, 36), (36, 18), (56, 18), (56, 36)], [(60, 36), (60, 18), (86, 18), (86, 36)], [(90, 36), (90, 18), (116, 18), (140, 36)]],
             extra=_ex_line)


@prop("limo", 230, 84, (24, 24, 30), "лимузин")
def _pr_limo(p, c, v):
    _car_gen(p, c, body=(6, 44, 224, 68, 9), cabin=[(40, 44), (60, 22), (170, 22), (206, 44)],
             wins=[[(46, 42), (63, 25), (88, 25), (88, 42)], [(92, 42), (92, 25), (124, 25), (124, 42)],
                   [(128, 42), (128, 25), (160, 25), (160, 42)], [(164, 42), (170, 25), (176, 25), (196, 42)]],
             wheels=((44, 70, 11), (110, 70, 11), (192, 70, 11)), extra=lambda p, c: p.rect(8, 62, 222, 68, _sh(c, 0.7), r=3, o=False))
    p.rect(218, 46, 228, 54, (255, 232, 130), r=3, o=False)


@prop("muscle", 160, 84, (200, 40, 40), "мускул-кар")
def _pr_muscle(p, c, v):
    def ex(p, c):
        p.rect(60, 38, 100, 46, (250, 250, 250), r=1, o=False)
        p.poly([(110, 40), (128, 42), (130, 46), (110, 46)], (20, 20, 26))
        p.rect(10, 62, 150, 68, _sh(c, 0.7), r=3, o=False)
    _car_gen(p, c, body=(6, 42, 154, 68, 8), cabin=[(52, 42), (70, 22), (100, 22), (132, 42)],
             wins=[[(56, 40), (72, 25), (84, 25), (84, 40)], [(88, 40), (88, 25), (100, 25), (122, 40)]], wheels=((40, 70, 12), (120, 70, 13)), extra=ex)


@prop("retro", 160, 84, (236, 232, 218), "ретро-седан")
def _pr_retro(p, c, v):
    def ex(p, c):
        p.rect(0, 58, 10, 64, (190, 194, 204), r=1)
        p.rect(150, 58, 160, 64, (190, 194, 204), r=1)
        p.ell(150, 50, 4, 4, (255, 240, 170))
    _car_gen(p, c, body=(8, 40, 152, 68, 4), cabin=[(28, 40), (36, 16), (108, 16), (122, 40)],
             wins=[[(32, 38), (39, 19), (66, 19), (66, 38)], [(70, 38), (70, 19), (104, 19), (116, 38)]], extra=ex, lights=False)


@prop("jeep", 150, 84, (90, 116, 70), "джип")
def _pr_jeep(p, c, v):
    def ex(p, c):
        p.ell(6, 52, 10, 10, (30, 30, 36))
        p.ell(6, 52, 5, 5, (150, 154, 166))
        p.line([(40, 34), (40, 10), (100, 10), (100, 34)], 2.2, (50, 54, 64))
        p.poly([(104, 34), (110, 16), (120, 16), (128, 34)], _WIN, ow=1.0)
    _car_gen(p, c, body=(14, 34, 146, 68, 5), wheels=((42, 70, 13), (118, 70, 13)), extra=ex)


@prop("cabrio", 160, 84, (230, 90, 140), "кабриолет")
def _pr_cabrio(p, c, v):
    def ex(p, c):
        p.poly([(84, 46), (98, 26), (106, 26), (102, 46)], _WIN, ow=1.0)
        p.rect(36, 36, 60, 46, (60, 40, 40), r=3)
        p.rect(62, 36, 84, 46, (60, 40, 40), r=3)
        p.rect(10, 62, 150, 68, _sh(c, 0.7), r=3, o=False)
    _car_gen(p, c, body=(6, 46, 154, 68, 9), extra=ex)


# ---- бренды и классы по названию (логотипы не рисуем: форма и цвет кузова)
_BRAND = {
    "bmw": ("sedan", (36, 70, 150)), "бмв": ("sedan", (36, 70, 150)), "бэха": ("sedan", (24, 26, 34)), "бэшка": ("sedan", (24, 26, 34)),
    "bmw_m": ("coupe", (30, 90, 200)), "m5": ("sedan", (30, 30, 36)), "m3": ("coupe", (36, 90, 190)),
    "mercedes": ("sedan", (200, 204, 214)), "мерседес": ("sedan", (200, 204, 214)), "мерс": ("sedan", (22, 24, 30)), "mers": ("sedan", (22, 24, 30)),
    "amg": ("sport", (40, 44, 52)), "gelik": ("suv", (24, 26, 30)), "гелик": ("suv", (24, 26, 30)), "g_class": ("suv", (24, 26, 30)),
    "audi": ("sedan", (180, 30, 40)), "ауди": ("sedan", (180, 30, 40)), "rs7": ("sport", (90, 96, 110)),
    "toyota": ("sedan", (224, 224, 230)), "тойота": ("sedan", (224, 224, 230)), "camry": ("sedan", (224, 224, 230)), "камри": ("sedan", (224, 224, 230)),
    "land_cruiser": ("suv", (236, 236, 240)), "крузак": ("suv", (236, 236, 240)), "prado": ("suv", (226, 226, 232)), "прадо": ("suv", (226, 226, 232)),
    "lexus": ("suv", (60, 64, 76)), "лексус": ("suv", (60, 64, 76)), "kia": ("hatch", (200, 50, 60)), "киа": ("hatch", (200, 50, 60)),
    "hyundai": ("sedan", (60, 100, 170)), "хёндай": ("sedan", (60, 100, 170)), "хендай": ("sedan", (60, 100, 170)),
    "lada": ("retro", (238, 234, 222)), "лада": ("retro", (238, 234, 222)), "vaz": ("retro", (238, 234, 222)), "жигули": ("retro", (230, 200, 120)),
    "volga": ("retro", (20, 20, 24)), "волга": ("retro", (20, 20, 24)), "niva": ("jeep", (200, 190, 120)), "нива": ("jeep", (200, 190, 120)),
    "uaz": ("jeep", (96, 120, 70)), "уаз": ("jeep", (96, 120, 70)), "tesla": ("sport", (236, 238, 244)), "тесла": ("sport", (236, 238, 244)),
    "porsche": ("coupe", (236, 200, 40)), "порше": ("coupe", (236, 200, 40)), "ferrari": ("supercar", (214, 30, 30)), "феррари": ("supercar", (214, 30, 30)),
    "lamborghini": ("supercar", (250, 200, 20)), "ламборгини": ("supercar", (250, 200, 20)), "ламба": ("supercar", (250, 200, 20)),
    "bugatti": ("supercar", (40, 70, 170)), "бугатти": ("supercar", (40, 70, 170)), "mclaren": ("supercar", (250, 130, 20)),
    "mustang": ("muscle", (210, 40, 40)), "мустанг": ("muscle", (210, 40, 40)), "camaro": ("muscle", (250, 200, 30)), "камаро": ("muscle", (250, 200, 30)),
    "charger": ("muscle", (30, 30, 36)), "ford": ("pickup", (60, 90, 170)), "форд": ("pickup", (60, 90, 170)), "pickup": ("pickup", (190, 70, 40)), "пикап": ("pickup", (190, 70, 40)),
    "rolls_royce": ("limo", (30, 30, 36)), "bentley": ("limo", (20, 60, 40)), "limousine": ("limo", (24, 24, 30)), "лимузин": ("limo", (24, 24, 30)),
    "sedan": ("sedan", (36, 70, 150)), "седан": ("sedan", (36, 70, 150)), "coupe": ("coupe", (236, 200, 40)), "купе": ("coupe", (236, 200, 40)),
    "sportcar": ("sport", (210, 40, 50)), "спорткар": ("sport", (210, 40, 50)), "supercar": ("supercar", (250, 200, 20)), "суперкар": ("supercar", (250, 200, 20)),
    "crossover": ("suv", (80, 90, 100)), "кроссовер": ("suv", (80, 90, 100)), "внедорожник": ("suv", (30, 34, 40)), "suv_": ("suv", (30, 34, 40)),
    "hatchback": ("hatch", (80, 170, 120)), "хэтчбек": ("hatch", (80, 170, 120)), "van": ("minivan", (110, 130, 200)), "минивэн": ("minivan", (110, 130, 200)),
    "convertible": ("cabrio", (230, 90, 140)), "кабриолет": ("cabrio", (230, 90, 140)), "джип": ("jeep", (90, 116, 70)),
    "lowrider": ("muscle", (120, 40, 160)), "retro_car": ("retro", (236, 232, 218)),
}
for _bn, (_bk, _bc) in _BRAND.items():
    _PROP_ALIAS[_bn] = _bk
_NEWCARS = ["sedan", "coupe", "sport", "supercar", "suv", "pickup", "hatch", "minivan", "limo", "muscle", "retro", "jeep", "cabrio"]
_VEHICLES.update(_NEWCARS)
_BRAND_COL = {k: v[1] for k, v in _BRAND.items()}


# ---- больше предметов
@prop("desk", 150, 90, (150, 104, 70), "письменный стол")
def _pr_desk(p, c, v):
    p.rect(4, 30, 146, 40, c, r=3)
    p.rect(12, 40, 24, 88, _sh(c, 0.8), r=1)
    p.rect(126, 40, 138, 88, _sh(c, 0.8), r=1)
    p.rect(88, 40, 124, 70, _sh(c, 0.9), r=2)
    p.rect(100, 52, 112, 56, (230, 210, 160), r=1, o=False)


@prop("armchair", 100, 100, (190, 80, 90), "кресло")
def _pr_armchair(p, c, v):
    p.rect(14, 10, 86, 60, c, r=14)
    p.rect(2, 40, 26, 88, _sh(c, 0.85), r=10)
    p.rect(74, 40, 98, 88, _sh(c, 0.85), r=10)
    p.rect(22, 50, 78, 84, _sh(c, 1.1), r=8)
    p.rect(10, 88, 18, 98, (60, 40, 30), r=1)
    p.rect(82, 88, 90, 98, (60, 40, 30), r=1)


@prop("bench", 140, 80, (150, 110, 70), "скамейка")
def _pr_bench(p, c, v):
    p.rect(6, 28, 134, 40, c, r=2)
    p.rect(6, 44, 134, 54, _sh(c, 0.9), r=2)
    p.rect(14, 54, 22, 76, (50, 50, 58), r=1)
    p.rect(118, 54, 126, 76, (50, 50, 58), r=1)


@prop("shelf", 100, 130, (160, 110, 70), "книжный шкаф")
def _pr_shelf(p, c, v):
    p.rect(4, 4, 96, 126, c, r=3)
    for i in range(4):
        y = 12 + i * 28
        p.rect(10, y + 18, 90, y + 22, _sh(c, 0.7), o=False)
        for j in range(5):
            p.rect(12 + j * 15, y + 2, 12 + j * 15 + 11, y + 18, [(200, 70, 70), (70, 120, 200), (230, 200, 80), (90, 170, 110), (170, 110, 200)][(i + j) % 5], r=1, ow=0.8)


@prop("fridge", 80, 130, (220, 226, 236), "холодильник")
def _pr_fridge(p, c, v):
    p.rect(6, 4, 74, 126, c, r=6)
    p.rect(6, 46, 74, 50, _sh(c, 0.7), o=False)
    p.rect(60, 16, 64, 36, (150, 154, 166), r=1, o=False)
    p.rect(60, 60, 64, 90, (150, 154, 166), r=1, o=False)


@prop("guitar", 70, 130, (200, 120, 60), "гитара")
def _pr_guitar(p, c, v):
    p.rect(31, 4, 39, 70, (90, 60, 40), r=2)
    p.ell(35, 84, 24, 28, c)
    p.ell(35, 70, 16, 16, c)
    p.ell(35, 84, 7, 7, (40, 30, 30))
    p.line([(35, 8), (35, 100)], 0.8, (240, 240, 240))


@prop("football", 80, 80, (250, 250, 250), "футбольный мяч")
def _pr_football(p, c, v):
    p.ell(40, 40, 34, 34, c)
    p.poly([(40, 26), (52, 35), (47, 49), (33, 49), (28, 35)], (30, 30, 36))
    for a in range(5):
        ang = math.radians(a * 72 - 90)
        p.line([(40 + 14 * math.cos(ang), 40 + 14 * math.sin(ang)), (40 + 33 * math.cos(ang), 40 + 33 * math.sin(ang))], 1.2, (30, 30, 36))


@prop("basketball", 80, 80, (240, 130, 40), "баскетбольный мяч")
def _pr_basket(p, c, v):
    p.ell(40, 40, 34, 34, c)
    p.line([(6, 40), (74, 40)], 1.4, (60, 30, 20))
    p.line([(40, 6), (40, 74)], 1.4, (60, 30, 20))
    p.arc((-10, 8, 30, 72), -70, 70, (60, 30, 20), 1.4)
    p.arc((50, 8, 90, 72), 110, 250, (60, 30, 20), 1.4)


@prop("backpack", 80, 100, (70, 120, 200), "рюкзак")
def _pr_backpack(p, c, v):
    p.rect(10, 14, 70, 94, c, r=18)
    p.rect(18, 50, 62, 82, _sh(c, 0.85), r=6)
    p.rect(30, 62, 50, 66, (220, 220, 230), r=1, o=False)
    p.arc((26, 0, 54, 30), 180, 360, (40, 40, 50), 3)


@prop("umbrella", 100, 110, (220, 60, 70), "зонт")
def _pr_umbrella(p, c, v):
    p.line([(50, 40), (50, 100)], 2.4, (70, 60, 60))
    p.arc((46, 92, 62, 108), 0, 180, (70, 60, 60), 2.4)
    p.pie((4, 8, 96, 76), 180, 360, c)
    for x in (27, 50, 73):
        p.arc((x - 23, 36, x + 23, 60), 0, 180, _sh(c, 0.7), 1.2)


@prop("suitcase", 100, 90, (180, 90, 60), "чемодан")
def _pr_suitcase(p, c, v):
    p.rect(8, 22, 92, 82, c, r=8)
    p.rect(36, 10, 64, 24, (60, 50, 50), r=4, o=True)
    p.rect(8, 44, 92, 48, _sh(c, 0.7), o=False)
    p.rect(44, 38, 56, 54, (230, 200, 90), r=2)


@prop("drone", 120, 70, (60, 64, 76), "дрон")
def _pr_drone(p, c, v):
    p.rect(36, 30, 84, 48, c, r=8)
    p.ell(60, 52, 8, 8, (20, 20, 26))
    for x in (14, 106):
        p.line([(60, 38), (x, 20)], 3, (40, 40, 48))
        p.ell(x, 18, 16, 3.5, (150, 156, 170))


@prop("sword", 50, 130, (200, 206, 220), "меч")
def _pr_sword(p, c, v):
    p.poly([(25, 4), (31, 80), (19, 80)], c)
    p.rect(10, 80, 40, 88, (220, 180, 60), r=2)
    p.rect(21, 88, 29, 118, (110, 70, 40), r=2)
    p.ell(25, 122, 6, 6, (220, 180, 60))


@prop("dumbbell", 110, 50, (60, 64, 76), "гантель")
def _pr_dumbbell(p, c, v):
    p.rect(30, 22, 80, 30, (170, 176, 188), r=2)
    for x in (6, 22, 82, 94):
        p.rect(x, 8 if x in (22, 82) else 14, x + 10, 44 if x in (22, 82) else 38, c, r=3)


@prop("sneakers", 110, 70, (240, 240, 244), "кроссовки")
def _pr_sneakers(p, c, v):
    p.poly([(8, 56), (8, 30), (40, 26), (62, 42), (100, 48), (104, 60), (8, 60)], c)
    p.rect(8, 58, 104, 66, (230, 70, 70), r=3)
    p.line([(26, 30), (50, 44)], 1.4, (90, 90, 100))
    p.line([(32, 28), (56, 42)], 1.4, (90, 90, 100))


for _k in ["desk", "armchair", "bench", "shelf", "fridge", "guitar", "football", "basketball", "backpack", "umbrella", "suitcase", "drone", "sword",
           "dumbbell", "sneakers"] + _NEWCARS:
    _PROP_ALIAS.setdefault(_k, _k)
PROP_KINDS[:] = sorted(PROP_DEF.keys())
PROP_RU.update({k: v[4] for k, v in PROP_DEF.items()})

_el_prop_v9 = Scene.el_prop


def _el_prop_brand(self, ov, d, e, lt, t):
    raw = str(e.get("kind", "")).strip().lower()
    if raw in _BRAND_COL and not e.get("color"):
        e = dict(e, color="#%02x%02x%02x" % _BRAND_COL[raw])
    return _el_prop_v9(self, ov, d, e, lt, t)


Scene.el_prop = _el_prop_brand


# =====================================================================================================
# ПОЗЫ: сидит (диван, кресло, стул, стол, скамья, кровать), ЛЕЖИТ на кровати, ЗА РУЛЁМ / пассажир
# и ВИД ОТ ПЕРВОГО ЛИЦА (element "pov": drive | bed | phone | bike)
# char: {"who":"Азат","pose":"sit|lie|drive|stand","seat":"sofa|armchair|chair|desk|bench|bed|floor|passenger","outfit":"soldier"}
# =====================================================================================================
POSES_OK = ("sit", "lie", "drive")
SEATS = {"sofa": "диван", "armchair": "кресло", "chair": "стул", "desk": "за столом (ноутбук)", "bench": "скамейка",
         "bed": "на кровати (сидит)", "floor": "на полу", "passenger": "пассажир в машине"}
_SKIN_DEF = (236, 190, 150)


def _rr(d, box, r, fill, ol=None, w=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=ol, width=w)


def _seat_back(d, kind, cx, cy, u, col):
    dk = shade(col, 0.7)
    w = max(2, int(u * 0.07))
    if kind == "sofa":
        _rr(d, (cx - 3.7 * u, cy + 0.3 * u, cx + 3.7 * u, cy + 6.5 * u), u * 0.9, col, dk, w)
    elif kind == "armchair":
        _rr(d, (cx - 2.9 * u, cy + 0.1 * u, cx + 2.9 * u, cy + 6.5 * u), u * 0.9, col, dk, w)
    elif kind == "chair":
        _rr(d, (cx - 1.9 * u, cy + 1.0 * u, cx + 1.9 * u, cy + 4.6 * u), u * 0.3, shade(col, 0.85), dk, w)
    elif kind == "bench":
        _rr(d, (cx - 3.2 * u, cy + 1.2 * u, cx + 3.2 * u, cy + 4.6 * u), u * 0.2, shade(col, 0.9), dk, w)
    elif kind == "bed":
        _rr(d, (cx - 4.4 * u, cy - 0.6 * u, cx + 4.4 * u, cy + 6.5 * u), u * 0.5, (120, 82, 54), (70, 44, 28), w)
        d.ellipse((cx - 2.4 * u, cy + 0.5 * u, cx + 2.4 * u, cy + 3.3 * u), fill=(244, 244, 248), outline=(190, 192, 204), width=w)
    elif kind == "passenger":
        _rr(d, (cx - 2.4 * u, cy + 0.4 * u, cx + 2.4 * u, cy + 6.5 * u), u * 0.9, (58, 58, 66), (30, 30, 36), w)
        _rr(d, (cx - 1.2 * u, cy - 0.9 * u, cx + 1.2 * u, cy + 0.6 * u), u * 0.4, (58, 58, 66), (30, 30, 36), w)


def _seat_front(d, kind, cx, cy, u, col, W, H, rgb):
    dk = shade(col, 0.7)
    w = max(2, int(u * 0.07))
    if kind in ("sofa", "armchair"):
        hw = 3.5 if kind == "sofa" else 2.7
        _rr(d, (cx - hw * u, cy + 4.0 * u, cx + hw * u, cy + 9.5 * u), u * 0.5, shade(col, 1.1), dk, w)
        for sgn in (-1, 1):
            _rr(d, (cx + sgn * (hw + 0.5) * u - 0.55 * u, cy + 2.6 * u, cx + sgn * (hw + 0.5) * u + 0.55 * u, cy + 9.5 * u), u * 0.45, shade(col, 0.88), dk, w)
    elif kind == "chair":
        _rr(d, (cx - 2.2 * u, cy + 4.5 * u, cx + 2.2 * u, cy + 5.2 * u), u * 0.2, shade(col, 1.05), dk, w)
        for sgn in (-1, 1):
            d.rectangle((cx + sgn * 1.9 * u - 0.15 * u, cy + 5.2 * u, cx + sgn * 1.9 * u + 0.15 * u, cy + 9.5 * u), fill=dk)
    elif kind == "bench":
        _rr(d, (cx - 3.4 * u, cy + 4.5 * u, cx + 3.4 * u, cy + 5.2 * u), u * 0.2, shade(col, 1.05), dk, w)
        for sgn in (-1, 1):
            d.rectangle((cx + sgn * 3.0 * u - 0.15 * u, cy + 5.2 * u, cx + sgn * 3.0 * u + 0.15 * u, cy + 9.5 * u), fill=(50, 50, 58))
    elif kind == "desk":
        _rr(d, (cx - 4.2 * u, cy + 3.5 * u, cx + 4.2 * u, cy + 4.2 * u), u * 0.2, shade(col, 1.1), dk, w)
        d.rectangle((cx - 4.0 * u, cy + 4.2 * u, cx + 4.0 * u, cy + 9.5 * u), fill=shade(col, 0.9), outline=dk, width=w)
        _rr(d, (cx - 1.7 * u, cy + 1.7 * u, cx + 1.7 * u, cy + 3.5 * u), u * 0.15, (150, 156, 170), (80, 84, 96), w)
        d.ellipse((cx - 0.2 * u, cy + 2.3 * u, cx + 0.2 * u, cy + 2.7 * u), fill=(190, 194, 204))
        d.rectangle((cx + 2.4 * u, cy + 2.9 * u, cx + 3.0 * u, cy + 3.5 * u), fill=(250, 250, 250), outline=(150, 150, 160))
    elif kind == "bed":
        _rr(d, (cx - 4.6 * u, cy + 3.9 * u, cx + 4.6 * u, cy + 9.5 * u), u * 0.6, col, dk, w)
        d.line([(cx - 4.4 * u, cy + 4.9 * u), (cx + 4.4 * u, cy + 4.9 * u)], fill=shade(col, 0.75), width=w)
    elif kind == "passenger":
        _rr(d, (cx - 4.6 * u, cy + 4.6 * u, cx + 4.6 * u, cy + 9.5 * u), u * 0.4, (44, 46, 54), (24, 24, 30), w)
        d.line([(cx - 1.9 * u, cy + 1.2 * u), (cx + 1.5 * u, cy + 4.8 * u)], fill=(24, 24, 28), width=max(3, int(u * 0.28)))
        d.polygon([(cx - 4.6 * u, cy - 3.0 * u), (cx - 3.5 * u, cy - 3.0 * u), (cx - 3.5 * u, cy + 4.6 * u), (cx - 4.6 * u, cy + 4.6 * u)], fill=(34, 36, 44))


def _drive_front(d, cx, cy, u, rgb, skin, t):
    """Интерьер машины перед героем: руль, приборная панель, ремень, рамка окна, зеркало."""
    W = d.im.size[0] if hasattr(d, "im") else 0
    ol = (14, 14, 18)
    # панель
    d.polygon([(cx - 9 * u, cy + 4.9 * u), (cx - 4 * u, cy + 4.3 * u), (cx + 4 * u, cy + 4.3 * u), (cx + 9 * u, cy + 4.9 * u),
               (cx + 9 * u, cy + 12 * u), (cx - 9 * u, cy + 12 * u)], fill=(30, 32, 40))
    d.line([(cx - 9 * u, cy + 4.9 * u), (cx - 4 * u, cy + 4.3 * u), (cx + 4 * u, cy + 4.3 * u), (cx + 9 * u, cy + 4.9 * u)], fill=(80, 84, 98), width=max(2, int(u * 0.08)))
    # приборы
    for sx in (-1.6, 1.6):
        gx, gy = cx + sx * u * 1.0 - sx * 0.0, cy + 5.6 * u
        d.ellipse((gx - 0.9 * u, gy - 0.9 * u, gx + 0.9 * u, gy + 0.9 * u), fill=(12, 14, 20), outline=(120, 126, 140), width=max(2, int(u * 0.05)))
        a = math.radians(-210 + 240 * (0.5 + 0.3 * math.sin(t * (0.8 if sx < 0 else 1.3))))
        d.line([(gx, gy), (gx + 0.75 * u * math.cos(a), gy + 0.75 * u * math.sin(a))], fill=(255, 80, 60), width=max(2, int(u * 0.06)))
    # руль
    wx, wy = cx + math.sin(t * 0.7) * 0.08 * u, cy + 5.2 * u
    rw, rh = 3.0 * u, 1.9 * u
    d.ellipse((wx - rw, wy - rh, wx + rw, wy + rh), outline=ol, width=max(4, int(u * 0.38)))
    d.line([(wx - rw * 0.9, wy), (wx + rw * 0.9, wy)], fill=ol, width=max(3, int(u * 0.25)))
    d.line([(wx, wy), (wx, wy + rh)], fill=ol, width=max(3, int(u * 0.25)))
    d.ellipse((wx - 0.45 * u, wy - 0.3 * u, wx + 0.45 * u, wy + 0.3 * u), fill=(60, 62, 72), outline=ol)
    # руки на руле
    for sgn in (-1, 1):
        sx0, sy0 = cx + sgn * 1.12 * u, cy + 2.2 * u
        hx, hy = wx + sgn * rw * 0.92, wy - rh * 0.28
        thick_line(d, [(sx0, sy0), (cx + sgn * 2.3 * u, cy + 3.6 * u), (hx, hy)], 0.62 * u, rgb)
        d.ellipse((hx - 0.34 * u, hy - 0.34 * u, hx + 0.34 * u, hy + 0.34 * u), fill=skin)
    # ремень
    d.line([(cx - 1.9 * u, cy + 1.2 * u), (cx + 1.3 * u, cy + 4.5 * u)], fill=(22, 22, 26), width=max(3, int(u * 0.26)))
    # рамка окна, стойка и зеркало
    d.polygon([(cx - 9 * u, cy - 5 * u), (cx - 5.2 * u, cy - 5 * u), (cx - 5.9 * u, cy + 4.9 * u), (cx - 9 * u, cy + 4.9 * u)], fill=(24, 26, 32))
    d.polygon([(cx + 9 * u, cy - 5 * u), (cx + 5.2 * u, cy - 5 * u), (cx + 5.9 * u, cy + 4.9 * u), (cx + 9 * u, cy + 4.9 * u)], fill=(24, 26, 32))
    _rr(d, (cx - 1.6 * u, cy - 4.6 * u, cx + 1.6 * u, cy - 3.6 * u), u * 0.3, (30, 34, 44), (80, 84, 98), max(2, int(u * 0.05)))
    d.rectangle((cx - 1.4 * u, cy - 4.5 * u, cx + 0.2 * u, cy - 3.7 * u), fill=(70, 86, 110))


def _hex_rgb(h, dflt):
    if not h:
        return dflt
    try:
        return hex2rgb(h)
    except Exception:
        return dflt


def _posed_char(self, base, t, ch, k):
    W, H = self.W, self.H
    pose = ch.get("pose")
    cfg = SHOT_CFG["medium"]
    u = cfg["u"] * H
    px = clamp(float(ch.get("x", 0.5)), 0.05, 0.95) * W
    spec0 = self.spec
    seat = str(ch.get("seat") or ("passenger" if pose == "drive" and False else "")).strip().lower()
    if pose == "sit" and seat not in SEATS:
        seat = "chair"
    scol = _hex_rgb(ch.get("seatcolor") or self.spec.get("seatcolor"), (92, 120, 196) if seat in ("bed",) else ((176, 96, 106) if seat in ("sofa", "armchair") else (160, 112, 72)))
    sub = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    chm = dict(ch, shot="medium", x=0.5 if pose == "lie" else px / W, move=None)
    self.spec = dict(spec0, chars=[chm])
    try:
        _chars_rgba_v5(self, sub, t)
    finally:
        self.spec = spec0
    hcx, hcy = (W / 2.0 if pose == "lie" else px), cfg["yv"] * H
    skin = tuple(ch.get("skin") or (_SKIN_DEF if ch.get("style") else (34, 34, 44)))
    rgb = tuple(ch.get("rgb") or (200, 60, 60))
    lay_b = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lay_f = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    db, df = ImageDraw.Draw(lay_b), ImageDraw.Draw(lay_f)
    if pose == "sit":
        _seat_back(db, seat, hcx, hcy, u, scol)
        base.alpha_composite(lay_b) if base.mode == "RGBA" else base.paste(lay_b, (0, 0), lay_b)
        base.paste(sub, (0, 0), sub)
        _seat_front(df, seat, hcx, hcy, u, scol, W, H, rgb)
        base.paste(lay_f, (0, 0), lay_f)
    elif pose == "drive":
        _seat_back(db, "passenger", hcx, hcy, u, scol)
        base.paste(lay_b, (0, 0), lay_b)
        base.paste(sub, (0, 0), sub)
        _drive_front(df, hcx, hcy, u, rgb, skin, t)
        base.paste(lay_f, (0, 0), lay_f)
    else:       # lie
        bw = (0.94 if W <= H else 0.6) * W
        ys = (0.62 if W <= H else 0.66) * H
        bx0 = clamp(float(ch.get("x", 0.5)), 0.05, 0.95) * W - bw / 2
        bx0 = max(W * 0.02, min(W * 0.98 - bw, bx0))
        # кровать
        _rr(db, (bx0 - 0.02 * W, ys - 0.20 * H, bx0 + 0.05 * W, ys + 0.20 * H), 10, (120, 82, 54), (70, 44, 28), 3)
        _rr(db, (bx0, ys - 0.03 * H, bx0 + bw, ys + 0.12 * H), 18, (236, 236, 242), (170, 172, 186), 3)
        s = min(1.0, bw * 0.56 / (5.7 * u))
        hxt, hyt = bx0 + 0.12 * W + 1.2 * u * s, ys - 0.03 * H - 0.9 * u * s
        db.ellipse((hxt - 2.6 * u * s, hyt - 0.9 * u * s, hxt + 2.2 * u * s, hyt + 1.9 * u * s), fill=(250, 250, 252), outline=(190, 192, 204), width=3)
        base.paste(lay_b, (0, 0), lay_b)
        box = (int(hcx - 5.6 * u), int(hcy - 1.7 * u), int(hcx + 5.6 * u), int(hcy + 7.2 * u))
        crop = sub.crop(box)
        cw_, ch_ = crop.size
        ang = 82
        rot = crop.rotate(ang, resample=Image.BILINEAR, expand=True)
        th = math.radians(ang)
        ox, oy = hcx - box[0] - cw_ / 2.0, hcy - box[1] - ch_ / 2.0
        hx_r = rot.width / 2.0 + ox * math.cos(th) + oy * math.sin(th)
        hy_r = rot.height / 2.0 - ox * math.sin(th) + oy * math.cos(th)
        if s < 0.999:
            rot = rot.resize((max(2, int(rot.width * s)), max(2, int(rot.height * s))), Image.BILINEAR)
            hx_r, hy_r = hx_r * s, hy_r * s
        base.paste(rot, (int(hxt - hx_r), int(hyt - hy_r)), rot)
        # одеяло поверх тела
        bc = _hex_rgb(ch.get("seatcolor") or self.spec.get("seatcolor"), (92, 120, 196))
        x_b0 = hxt + 1.7 * u * s
        wav = 0.012 * H
        top = [(x_b0 + i * (bx0 + bw - x_b0) / 12.0, hyt - 0.05 * H + wav * math.sin(i * 1.1 + 0.5)) for i in range(13)]
        top[0] = (x_b0, hyt + 0.5 * u * s)
        pts = top + [(bx0 + bw, ys + 0.11 * H), (x_b0 - 0.02 * W, ys + 0.11 * H)]
        df.polygon(pts, fill=bc, outline=shade(bc, 0.7))
        df.line([(x_b0 + 0.04 * W, hyt + 0.3 * u * s), (x_b0 + 0.04 * W, ys + 0.1 * H)], fill=shade(bc, 0.82), width=3)
        df.line([(x_b0 + 0.3 * W, hyt + 0.1 * u * s), (x_b0 + 0.3 * W, ys + 0.1 * H)], fill=shade(bc, 0.85), width=3)
        base.paste(lay_f, (0, 0), lay_f)


_chars_rgba_v7 = Scene.draw_chars_rgba


def _chars_rgba_v8(self, base, t):
    chars = self.spec.get("chars", [])
    pz = [c for c in chars if c.get("pose") in POSES_OK and t >= c.get("at", 0.0)]
    if not pz:
        return _chars_rgba_v7(self, base, t)
    spec0 = self.spec
    self.spec = dict(spec0, chars=[c for c in chars if c.get("pose") not in POSES_OK])
    try:
        _chars_rgba_v7(self, base, t)
    finally:
        self.spec = spec0
    for k, c in enumerate(pz):
        try:
            _posed_char(self, base, t, c, k)
        except Exception:
            pass


Scene.draw_chars_rgba = _chars_rgba_v8


# ---------------------------------------------------------------- вид от первого лица
def _hands(d, cx, y, W, H, skin, sleeve, r=0.05):
    for sgn in (-1, 1):
        hx = cx + sgn * 0.26 * W
        thick_line(d, [(cx + sgn * 0.48 * W, H * 1.02), (hx, y)], 0.1 * W, sleeve)
        d.ellipse((hx - r * W, y - r * W * 0.8, hx + r * W, y + r * W * 0.8), fill=skin)


def el_pov(self, ov, d, e, lt, t):
    W, H = self.W, self.H
    kind = str(e.get("kind", "drive")).lower()
    skin = _hex_rgb(e.get("skin"), _SKIN_DEF)
    sleeve = _hex_rgb(e.get("color"), (52, 62, 98))
    if kind == "drive":
        hor, dtop = 0.46 * H, 0.70 * H
        if e.get("road", True):
            d.polygon([(0.49 * W, hor), (0.51 * W, hor), (1.15 * W, dtop), (-0.15 * W, dtop)], fill=(52, 54, 62, 255))
            d.polygon([(0.49 * W, hor), (0.495 * W, hor), (0.0 * W, dtop), (-0.1 * W, dtop)], fill=(230, 230, 236, 255))
            d.polygon([(0.505 * W, hor), (0.51 * W, hor), (1.1 * W, dtop), (1.0 * W, dtop)], fill=(230, 230, 236, 255))
            ph = (t * 1.4) % 1.0
            for kk in range(9):
                f = ((kk + ph) / 9.0) ** 2.0
                y0 = hor + (dtop - hor) * f
                y1 = hor + (dtop - hor) * min(1.0, f + 0.07 * (0.3 + f))
                w0, w1 = 0.002 * W + 0.012 * W * f, 0.002 * W + 0.012 * W * min(1.0, f + 0.07)
                d.polygon([(0.5 * W - w0, y0), (0.5 * W + w0, y0), (0.5 * W + w1, y1), (0.5 * W - w1, y1)], fill=(246, 246, 250, 255))
        # затемнение верха лобового
        g = Image.new("L", (1, 64))
        for yy in range(64):
            g.putpixel((0, yy), int(150 * max(0.0, 1 - yy / 22.0)))
        ov.paste(Image.new("RGBA", (W, int(0.16 * H)), (0, 0, 0, 255)), (0, 0), g.resize((W, int(0.16 * H))))
        d.polygon([(0, 0), (0.18 * W, 0), (0.07 * W, 0.62 * H), (0, 0.66 * H)], fill=(22, 24, 30, 255))
        d.polygon([(W, 0), (0.82 * W, 0), (0.93 * W, 0.62 * H), (W, 0.66 * H)], fill=(22, 24, 30, 255))
        _rr(d, (0.4 * W, 0.035 * H, 0.6 * W, 0.095 * H), 10, (28, 32, 42, 255), (90, 96, 110, 255), 2)
        d.rectangle((0.42 * W, 0.045 * H, 0.52 * W, 0.085 * H), fill=(66, 84, 112, 255))
        d.polygon([(0, 0.72 * H), (0.5 * W, 0.67 * H), (W, 0.72 * H), (W, H), (0, H)], fill=(28, 30, 38, 255))
        d.line([(0, 0.72 * H), (0.5 * W, 0.67 * H), (W, 0.72 * H)], fill=(92, 98, 112, 255), width=3)
        for sx in (-1, 1):
            gx, gy, gr = 0.5 * W + sx * 0.16 * W, 0.8 * H, 0.075 * W
            d.ellipse((gx - gr, gy - gr, gx + gr, gy + gr), fill=(10, 12, 18, 255), outline=(130, 136, 150, 255), width=3)
            a = math.radians(-210 + 240 * (0.5 + 0.3 * math.sin(t * (0.8 if sx < 0 else 1.3))))
            d.line([(gx, gy), (gx + gr * 0.85 * math.cos(a), gy + gr * 0.85 * math.sin(a))], fill=(255, 80, 60, 255), width=3)
        sw = math.sin(t * 0.7) * 0.012 * W
        wx, wy = 0.5 * W + sw, 1.03 * H
        d.ellipse((wx - 0.36 * W, wy - 0.3 * H, wx + 0.36 * W, wy + 0.3 * H), outline=(14, 14, 18, 255), width=int(0.04 * W))
        d.line([(wx - 0.3 * W, wy), (wx + 0.3 * W, wy)], fill=(14, 14, 18, 255), width=int(0.025 * W))
        for sgn in (-1, 1):
            hx, hy = wx + sgn * 0.3 * W, 0.8 * H + abs(sw) * 0.2
            thick_line(d, [(0.5 * W + sgn * 0.52 * W, 1.02 * H), (hx, hy)], 0.09 * W, sleeve + (255,))
            d.ellipse((hx - 0.045 * W, hy - 0.04 * W, hx + 0.045 * W, hy + 0.04 * W), fill=skin + (255,))
    elif kind in ("bed", "phone"):
        a = 255
        if kind == "bed":
            # взгляд в потолок: тёмные края, лампа, одеяло
            for i in range(18):
                al = int(150 * (1 - i / 18.0))
                d.rectangle((i * 0.012 * W, i * 0.012 * H, W - i * 0.012 * W, H - i * 0.012 * H), outline=(0, 0, 0, al), width=int(0.014 * W) + 1)
            d.ellipse((0.42 * W, 0.05 * H, 0.58 * W, 0.12 * H), fill=(255, 238, 190, 230))
            pts = [(0, 0.86 * H)] + [(i * W / 12.0, 0.84 * H + 0.015 * H * math.sin(i * 1.3)) for i in range(13)] + [(W, H), (0, H)]
            d.polygon(pts, fill=(92, 120, 196, 255))
        px0, py0, pw, ph = 0.5 * W, 0.56 * H + math.sin(t * 1.3) * 0.004 * H, 0.34 * W, 0.34 * W * 1.9
        for i in range(8):
            d.rounded_rectangle((px0 - pw / 2 - i * 0.012 * W, py0 - ph / 2 - i * 0.012 * W, px0 + pw / 2 + i * 0.012 * W, py0 + ph / 2 + i * 0.012 * W), radius=int(0.04 * W), outline=(160, 200, 255, int(26 - i * 3)), width=2)
        d.rounded_rectangle((px0 - pw / 2, py0 - ph / 2, px0 + pw / 2, py0 + ph / 2), radius=int(0.04 * W), fill=(24, 26, 32, 255))
        d.rounded_rectangle((px0 - pw / 2 + 5, py0 - ph / 2 + 5, px0 + pw / 2 - 5, py0 + ph / 2 - 5), radius=int(0.035 * W), fill=(190, 220, 255, 255))
        for i in range(5):
            bw_ = pw * (0.5 + 0.3 * ((i * 37) % 3) / 3.0)
            xx = px0 - pw / 2 + 0.1 * pw + (0.35 * pw if i % 2 else 0)
            d.rounded_rectangle((xx, py0 - ph / 2 + 0.12 * ph + i * 0.14 * ph, min(xx + bw_ * 0.6, px0 + pw / 2 - 0.08 * pw), py0 - ph / 2 + 0.12 * ph + i * 0.14 * ph + 0.09 * ph), radius=8,
                                fill=(255, 255, 255, 255) if i % 2 else (90, 140, 240, 255))
        for sgn in (-1, 1):
            hx, hy = px0 + sgn * pw * 0.52, py0 + ph * 0.22
            thick_line(d, [(px0 + sgn * 0.5 * W, 1.04 * H), (hx, hy)], 0.1 * W, sleeve + (255,))
            d.ellipse((hx - 0.04 * W, hy - 0.06 * W, hx + 0.04 * W, hy + 0.06 * W), fill=skin + (255,))
    elif kind == "bike":
        hor = 0.5 * H
        d.polygon([(0.49 * W, hor), (0.51 * W, hor), (0.9 * W, H), (0.1 * W, H)], fill=(64, 66, 72, 255))
        ph = (t * 1.6) % 1.0
        for kk in range(8):
            f = ((kk + ph) / 8.0) ** 2.0
            y0 = hor + (H - hor) * f
            d.rectangle((0.5 * W - 0.004 * W * (1 + 3 * f), y0, 0.5 * W + 0.004 * W * (1 + 3 * f), y0 + 0.05 * H * (0.3 + f)), fill=(240, 240, 244, 255))
        sway = math.sin(t * 2.0) * 0.01 * W
        d.line([(0.12 * W + sway, 0.9 * H), (0.88 * W + sway, 0.9 * H)], fill=(30, 30, 36, 255), width=int(0.025 * W))
        d.ellipse((0.47 * W + sway, 0.86 * H, 0.53 * W + sway, 0.93 * H), fill=(60, 64, 76, 255))
        for sgn in (-1, 1):
            hx = 0.5 * W + sgn * 0.34 * W + sway
            thick_line(d, [(0.5 * W + sgn * 0.55 * W, 1.05 * H), (hx, 0.9 * H)], 0.1 * W, sleeve + (255,))
            d.ellipse((hx - 0.05 * W, 0.87 * H, hx + 0.05 * W, 0.93 * H), fill=skin + (255,))


setattr(Scene, "el_pov", el_pov)
if "pov" not in ELEMENTS:
    ELEMENTS.append("pov")
AVOID.pop("pov", None)


# ---- подсказка для Claude
_plan_prompt_v10 = plan_prompt

NEW_HELP4 = """
POSES and FIRST PERSON: a hero can SIT, LIE or DRIVE. On a char add "pose":"sit"|"lie"|"drive"|"stand" and for sitting "seat":"sofa|armchair|chair|desk|bench|bed|floor|passenger".
  sit+desk = hero works at a laptop; lie = hero lies in bed under a blanket (night, sleep, illness; optional "seatcolor":"#hex" for the blanket); drive = hero behind the steering wheel of a car (use bg highway/taxi/topdown/neoncity + cam handheld);
  passenger = sit with seat "passenger". Posed heroes are shown from the waist up, so use them for close, tense or calm moments.
FIRST PERSON (POV): element {"type":"pov","kind":"drive"|"bed"|"phone"|"bike"} - the viewer sees what the hero sees: drive = road, dashboard, steering wheel and hands;
  bed = looking up from bed at the ceiling lamp while holding a glowing phone; phone = hands holding a phone; bike = handlebars. Use POV with chars:[] and a fitting bg (highway, taxi, bedroom/room).
CARS (prop kind): sedan, coupe, sport, supercar, suv, pickup, hatch, minivan, limo, muscle, retro, jeep, cabrio, taxi, police, ambulance, bus, truck. Brands are accepted as kind and set body shape and colour (no logos):
  bmw, mercedes, audi, toyota, camry, land_cruiser, lexus, kia, hyundai, lada, volga, niva, uaz, tesla, porsche, ferrari, lamborghini, bugatti, mclaren, mustang, camaro, charger, ford, rolls_royce, bentley, gelik, amg.
  More things: desk armchair bench shelf fridge guitar football basketball backpack umbrella suitcase drone sword dumbbell sneakers.
"""


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v10(lang_name, aibg) + "\n" + NEW_HELP4


# =====================================================================================================
# ЕЩЁ ОДЕЖДА: профессии, спорт, сказочные и казахский национальный костюм
# =====================================================================================================
OUTFITS.update({
    "sport":     ("Спортивный костюм и повязка", (40, 90, 200), (240, 240, 244)),
    "football":  ("Футболист: майка с номером", (220, 50, 50), None),
    "boxer":     ("Боксёр: майка и повязка", (60, 60, 70), (200, 40, 40)),
    "chef":      ("Повар: китель и колпак", (246, 246, 248), (250, 250, 252)),
    "doctor":    ("Врач: халат и стетоскоп", (244, 246, 250), (170, 210, 230)),
    "worker":    ("Строитель: жилет и каска", (232, 120, 30), (250, 200, 40)),
    "firefighter": ("Пожарный: куртка и каска", (190, 50, 40), (200, 40, 30)),
    "astronaut": ("Космонавт: скафандр", (236, 238, 244), (250, 250, 252)),
    "pirate":    ("Пират: бандана и жилет", (130, 50, 40), (200, 40, 40)),
    "cowboy":    ("Ковбой: шляпа и жилет", (150, 100, 60), (130, 84, 50)),
    "king":      ("Король: мантия и корона", (170, 30, 50), (240, 200, 70)),
    "wizard":    ("Волшебник: мантия и колпак", (70, 50, 150), (80, 60, 170)),
    "ninja":     ("Ниндзя: чёрная форма", (30, 30, 36), (24, 24, 30)),
    "courier":   ("Курьер: оранжевая куртка", (240, 130, 30), (240, 130, 30)),
    "driver":    ("Водитель: куртка и кепка", (60, 70, 90), (40, 46, 60)),
    "shapan":    ("Казахский шапан и тақия", (40, 90, 150), (200, 150, 60)),
    "kazakh_bi": ("Казахский бий: шапан и борик", (120, 40, 40), (60, 40, 30)),
    "student":   ("Школьник: форма и рюкзак", (40, 52, 96), None),
    "hoodie":    ("Чёрное худи с капюшоном", (30, 30, 36), (30, 30, 36)),
    "winter_coat": ("Зимняя куртка и шапка", (60, 80, 130), (200, 60, 60)),
})
HATS += ["o:" + _k for _k in OUTFITS if _k != "civil" and ("o:" + _k) not in HATS]

_o_torso_v8 = _o_torso
_o_gear_v8 = _o_gear


def _orn(d, x0, y0, x1, y1, col, n=6):
    """Казахский орнамент: ряд «бараньих рогов» (қошқар мүйіз)."""
    w = (x1 - x0) / float(n)
    for i in range(n):
        cx = x0 + (i + 0.5) * w
        d.arc((cx - w * 0.45, y0, cx + w * 0.05, y1), 90, 330, fill=col, width=max(1, int((y1 - y0) * 0.16)))
        d.arc((cx - w * 0.05, y0, cx + w * 0.45, y1), 210, 450, fill=col, width=max(1, int((y1 - y0) * 0.16)))


def _o_torso(d, cx, cy, u, key):
    by = cy + 1.15 * u
    lw = max(1, int(0.06 * u))
    dk = (24, 26, 34)
    if key == "sport":
        for sgn in (-1, 1):
            d.line([(cx + sgn * 1.15 * u, by + 0.2 * u), (cx + sgn * 1.2 * u, cy + 4.6 * u)], fill=(250, 250, 252), width=max(2, int(0.18 * u)))
        d.line([(cx, by + 0.3 * u), (cx, cy + 4.6 * u)], fill=(24, 40, 90), width=lw)
        d.rectangle((cx - 0.5 * u, by + 0.0 * u, cx + 0.5 * u, by + 0.25 * u), fill=(250, 250, 252))
    elif key == "football":
        d.rectangle((cx - 0.9 * u, by + 0.02 * u, cx + 0.9 * u, by + 0.3 * u), fill=(250, 250, 252))
        d.text((cx, by + 1.7 * u), "10", font=font(1.7 * u), fill=(250, 250, 252), anchor="mm")
        d.line([(cx - 1.25 * u, by + 0.4 * u), (cx + 1.25 * u, by + 0.4 * u)], fill=(250, 250, 252), width=lw)
    elif key == "boxer":
        d.polygon([(cx - 1.0 * u, by + 0.1 * u), (cx - 0.5 * u, by + 0.1 * u), (cx - 0.5 * u, cy + 4.7 * u), (cx - 1.0 * u, cy + 4.7 * u)], fill=(40, 40, 48))
        d.rectangle((cx - 1.3 * u, cy + 4.0 * u, cx + 1.3 * u, cy + 4.7 * u), fill=(200, 40, 40))
        d.rectangle((cx - 1.3 * u, cy + 4.0 * u, cx + 1.3 * u, cy + 4.15 * u), fill=(250, 250, 252))
    elif key == "chef":
        for sgn in (-1, 1):
            for yy in (1.2, 2.2, 3.2):
                d.ellipse((cx + sgn * 0.45 * u - 0.12 * u, by + yy * u, cx + sgn * 0.45 * u + 0.12 * u, by + (yy + 0.24) * u), fill=(120, 126, 140))
        d.line([(cx, by + 0.3 * u), (cx, cy + 4.7 * u)], fill=(190, 194, 204), width=lw)
        d.polygon([(cx - 0.6 * u, by + 0.1 * u), (cx + 0.6 * u, by + 0.1 * u), (cx + 0.5 * u, by + 0.5 * u), (cx - 0.5 * u, by + 0.5 * u)], fill=(210, 40, 50))
    elif key == "doctor":
        d.polygon([(cx - 0.55 * u, by + 0.05 * u), (cx + 0.55 * u, by + 0.05 * u), (cx, by + 1.6 * u)], fill=(120, 190, 210))
        d.arc((cx - 0.8 * u, by + 0.2 * u, cx + 0.8 * u, by + 2.4 * u), 20, 160, fill=(50, 54, 66), width=max(2, int(0.1 * u)))
        d.ellipse((cx - 0.15 * u, by + 2.3 * u, cx + 0.15 * u, by + 2.6 * u), fill=(150, 156, 170), outline=(50, 54, 66))
        d.rectangle((cx + 0.6 * u, by + 1.4 * u, cx + 1.0 * u, by + 1.9 * u), outline=(160, 166, 180), width=lw)
    elif key == "worker":
        for sgn in (-1, 1):
            d.rectangle((cx + sgn * 0.6 * u - 0.18 * u, by + 0.1 * u, cx + sgn * 0.6 * u + 0.18 * u, cy + 4.7 * u), fill=(250, 250, 160))
        d.rectangle((cx - 1.3 * u, cy + 3.2 * u, cx + 1.3 * u, cy + 3.45 * u), fill=(250, 250, 160))
    elif key == "firefighter":
        for yy in (2.4, 3.4):
            d.rectangle((cx - 1.3 * u, cy + yy * u, cx + 1.3 * u, cy + (yy + 0.28) * u), fill=(240, 220, 90))
        d.line([(cx, by + 0.1 * u), (cx, cy + 4.7 * u)], fill=(120, 30, 24), width=lw)
        for yy in (1.7, 2.3, 2.9):
            d.rectangle((cx - 0.12 * u, by + (yy - 0.9) * u, cx + 0.12 * u, by + (yy - 0.7) * u), fill=(230, 200, 80))
    elif key == "astronaut":
        d.rounded_rectangle((cx - 0.8 * u, by + 0.9 * u, cx + 0.8 * u, by + 2.0 * u), radius=0.15 * u, fill=(70, 78, 96), outline=dk)
        for i_, cc in enumerate(((220, 60, 60), (90, 200, 120), (240, 200, 70))):
            d.ellipse((cx - 0.55 * u + i_ * 0.4 * u, by + 1.15 * u, cx - 0.3 * u + i_ * 0.4 * u, by + 1.4 * u), fill=cc)
        d.rectangle((cx - 1.3 * u, by + 0.0 * u, cx + 1.3 * u, by + 0.3 * u), fill=(210, 214, 224))
        d.rectangle((cx - 1.3 * u, cy + 3.9 * u, cx + 1.3 * u, cy + 4.1 * u), fill=(210, 214, 224))
    elif key == "pirate":
        d.polygon([(cx - 0.9 * u, by + 0.1 * u), (cx + 0.9 * u, by + 0.1 * u), (cx + 0.7 * u, cy + 4.0 * u), (cx - 0.7 * u, cy + 4.0 * u)], fill=(40, 30, 28), outline=dk)
        d.rectangle((cx - 1.3 * u, cy + 3.7 * u, cx + 1.3 * u, cy + 4.0 * u), fill=(110, 70, 36))
        d.rectangle((cx - 0.2 * u, cy + 3.66 * u, cx + 0.2 * u, cy + 4.04 * u), fill=(230, 190, 70))
        for i_ in range(4):
            d.rectangle((cx - 1.3 * u, by + 0.6 * u + i_ * 0.7 * u, cx - 0.9 * u, by + 0.8 * u + i_ * 0.7 * u), fill=(240, 240, 240))
    elif key == "cowboy":
        d.polygon([(cx - 0.9 * u, by + 0.1 * u), (cx + 0.9 * u, by + 0.1 * u), (cx + 0.8 * u, cy + 4.1 * u), (cx - 0.8 * u, cy + 4.1 * u)], fill=(110, 70, 40), outline=dk)
        d.polygon([(cx, cy + 3.7 * u), (cx - 0.3 * u, cy + 4.1 * u), (cx + 0.3 * u, cy + 4.1 * u)], fill=(240, 240, 240))
        d.rectangle((cx - 1.3 * u, cy + 4.1 * u, cx + 1.3 * u, cy + 4.4 * u), fill=(60, 40, 28))
        d.polygon([(cx, by + 0.6 * u), (cx - 0.25 * u, by + 1.2 * u), (cx + 0.25 * u, by + 1.2 * u)], fill=(240, 200, 70))
    elif key == "king":
        d.polygon([(cx - 1.4 * u, by + 0.1 * u), (cx + 1.4 * u, by + 0.1 * u), (cx + 1.35 * u, cy + 4.7 * u), (cx - 1.35 * u, cy + 4.7 * u)], fill=(170, 30, 50))
        d.rectangle((cx - 1.4 * u, by + 0.1 * u, cx - 0.6 * u, cy + 4.7 * u), fill=(246, 244, 240))
        d.rectangle((cx + 0.6 * u, by + 0.1 * u, cx + 1.4 * u, cy + 4.7 * u), fill=(246, 244, 240))
        for i_ in range(6):
            d.ellipse((cx - 1.3 * u + (i_ % 2) * 0.4 * u, by + 0.4 * u + i_ * 0.7 * u, cx - 1.1 * u + (i_ % 2) * 0.4 * u, by + 0.6 * u + i_ * 0.7 * u), fill=(60, 60, 70))
        d.ellipse((cx - 0.2 * u, by + 1.2 * u, cx + 0.2 * u, by + 1.6 * u), fill=(240, 200, 70), outline=(120, 90, 20))
    elif key == "wizard":
        d.polygon([(cx - 1.4 * u, by + 0.1 * u), (cx + 1.4 * u, by + 0.1 * u), (cx + 1.3 * u, cy + 4.7 * u), (cx - 1.3 * u, cy + 4.7 * u)], fill=(70, 50, 150))
        for (sx, sy, r_) in ((-0.7, 1.4, 0.14), (0.6, 2.4, 0.18), (-0.3, 3.4, 0.14), (0.8, 3.7, 0.12)):
            d.polygon([(cx + sx * u, by + (sy - r_ * 2) * u), (cx + (sx + r_) * u, by + sy * u), (cx + sx * u, by + (sy + r_ * 2) * u), (cx + (sx - r_) * u, by + sy * u)], fill=(250, 230, 120))
    elif key == "ninja":
        d.rectangle((cx - 1.3 * u, cy + 3.7 * u, cx + 1.3 * u, cy + 4.0 * u), fill=(200, 40, 40))
        d.line([(cx - 1.2 * u, by + 0.2 * u), (cx + 1.2 * u, cy + 3.6 * u)], fill=(70, 70, 80), width=max(2, int(0.14 * u)))
    elif key == "courier":
        d.rectangle((cx - 1.3 * u, by + 0.1 * u, cx + 1.3 * u, by + 0.5 * u), fill=(250, 250, 250))
        d.line([(cx - 1.1 * u, by + 0.2 * u), (cx + 0.8 * u, cy + 4.4 * u)], fill=(40, 40, 48), width=max(2, int(0.2 * u)))
        d.rectangle((cx - 0.9 * u, by + 1.6 * u, cx + 0.2 * u, by + 2.4 * u), fill=(250, 250, 250), outline=dk)
    elif key == "driver":
        d.polygon([(cx - 0.5 * u, by + 0.05 * u), (cx + 0.5 * u, by + 0.05 * u), (cx, by + 1.2 * u)], fill=(240, 240, 244))
        d.rectangle((cx - 1.3 * u, cy + 3.9 * u, cx + 1.3 * u, cy + 4.1 * u), fill=(30, 34, 44))
        d.rectangle((cx + 0.5 * u, by + 1.2 * u, cx + 1.0 * u, by + 1.55 * u), fill=(240, 200, 70))
    elif key in ("shapan", "kazakh_bi"):
        col = OUTFITS[key][1]
        d.polygon([(cx - 1.4 * u, by + 0.1 * u), (cx + 1.4 * u, by + 0.1 * u), (cx + 1.3 * u, cy + 4.75 * u), (cx - 1.3 * u, cy + 4.75 * u)], fill=col)
        d.line([(cx, by + 0.1 * u), (cx, cy + 4.75 * u)], fill=(230, 190, 80), width=max(2, int(0.14 * u)))
        _orn(d, cx - 1.3 * u, by + 0.05 * u, cx - 0.1 * u, by + 0.55 * u, (240, 200, 90), 4)
        _orn(d, cx + 0.1 * u, by + 0.05 * u, cx + 1.3 * u, by + 0.55 * u, (240, 200, 90), 4)
        _orn(d, cx - 1.3 * u, cy + 4.0 * u, cx + 1.3 * u, cy + 4.65 * u, (240, 200, 90), 8)
        d.rectangle((cx - 1.3 * u, cy + 3.8 * u, cx + 1.3 * u, cy + 3.95 * u), fill=(230, 190, 80))
    elif key == "student":
        d.polygon([(cx - 0.55 * u, by + 0.05 * u), (cx + 0.55 * u, by + 0.05 * u), (cx, by + 1.0 * u)], fill=(246, 246, 250))
        d.polygon([(cx - 0.12 * u, by + 0.3 * u), (cx + 0.12 * u, by + 0.3 * u), (cx + 0.16 * u, by + 1.8 * u), (cx - 0.16 * u, by + 1.8 * u)], fill=(200, 50, 60))
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.8 * u, by + 0.1 * u), (cx + sgn * 0.7 * u, cy + 3.8 * u)], fill=(200, 160, 50), width=max(2, int(0.16 * u)))
    elif key == "hoodie":
        d.arc((cx - 0.95 * u, by - 0.35 * u, cx + 0.95 * u, by + 0.65 * u), 0, 180, fill=(70, 72, 84), width=max(2, int(0.1 * u)))
        for sgn in (-1, 1):
            d.line([(cx + sgn * 0.3 * u, by + 0.3 * u), (cx + sgn * 0.34 * u, by + 1.5 * u)], fill=(220, 220, 226), width=lw)
        d.rounded_rectangle((cx - 0.9 * u, cy + 3.3 * u, cx + 0.9 * u, cy + 4.1 * u), radius=0.25 * u, outline=(70, 72, 84), width=lw)
    elif key == "winter_coat":
        d.rectangle((cx - 1.3 * u, by + 0.0 * u, cx + 1.3 * u, by + 0.5 * u), fill=(244, 244, 248))
        for yy in (1.2, 2.4, 3.6):
            d.line([(cx - 1.3 * u, by + yy * u), (cx + 1.3 * u, by + yy * u)], fill=(40, 56, 100), width=lw)
        d.line([(cx, by + 0.1 * u), (cx, cy + 4.7 * u)], fill=(40, 56, 100), width=lw)
    else:
        _o_torso_v8(d, cx, cy, u, key)


def _o_gear(d, cx, cy, u, key, col):
    dark = shade(col, 0.66)
    lw = max(1, int(0.06 * u))
    if key == "sport":
        d.pieslice((cx - 1.04 * u, cy - 1.3 * u, cx + 1.04 * u, cy + 0.62 * u), 180, 360, fill=(240, 240, 244))
        d.rounded_rectangle((cx - 1.06 * u, cy - 0.78 * u, cx + 1.06 * u, cy - 0.5 * u), radius=0.1 * u, fill=(40, 90, 200))
    elif key == "boxer":
        d.rounded_rectangle((cx - 1.04 * u, cy - 0.86 * u, cx + 1.04 * u, cy - 0.5 * u), radius=0.12 * u, fill=col)
    elif key == "chef":
        d.rounded_rectangle((cx - 0.95 * u, cy - 0.85 * u, cx + 0.95 * u, cy - 0.35 * u), radius=0.1 * u, fill=col, outline=(200, 204, 214))
        for dx_ in (-0.7, 0.0, 0.7):
            d.ellipse((cx + dx_ * u - 0.62 * u, cy - 1.8 * u, cx + dx_ * u + 0.62 * u, cy - 0.7 * u), fill=col, outline=(200, 204, 214))
    elif key == "doctor":
        d.rounded_rectangle((cx - 0.95 * u, cy - 0.8 * u, cx + 0.95 * u, cy - 0.5 * u), radius=0.08 * u, fill=(246, 246, 250), outline=(180, 186, 200))
        d.ellipse((cx - 0.34 * u, cy - 1.2 * u, cx + 0.34 * u, cy - 0.6 * u), fill=(250, 250, 252), outline=(180, 186, 200))
        d.ellipse((cx - 0.17 * u, cy - 1.04 * u, cx + 0.17 * u, cy - 0.76 * u), fill=(190, 200, 216))
    elif key == "worker":
        d.pieslice((cx - 1.1 * u, cy - 1.5 * u, cx + 1.1 * u, cy + 0.6 * u), 180, 360, fill=col, outline=dark)
        d.rounded_rectangle((cx - 1.25 * u, cy - 0.62 * u, cx + 1.25 * u, cy - 0.4 * u), radius=0.1 * u, fill=dark)
        d.rectangle((cx - 0.15 * u, cy - 1.45 * u, cx + 0.15 * u, cy - 0.7 * u), fill=dark)
    elif key == "firefighter":
        d.pieslice((cx - 1.15 * u, cy - 1.55 * u, cx + 1.15 * u, cy + 0.6 * u), 180, 360, fill=col, outline=dark)
        d.rounded_rectangle((cx - 1.4 * u, cy - 0.62 * u, cx + 1.4 * u, cy - 0.35 * u), radius=0.1 * u, fill=dark)
        d.ellipse((cx - 0.3 * u, cy - 1.25 * u, cx + 0.3 * u, cy - 0.8 * u), fill=(240, 220, 90), outline=dark)
    elif key == "astronaut":
        d.pieslice((cx - 1.2 * u, cy - 1.6 * u, cx + 1.2 * u, cy + 0.7 * u), 180, 360, fill=col, outline=(180, 186, 200))
        d.rounded_rectangle((cx - 1.2 * u, cy - 0.75 * u, cx + 1.2 * u, cy - 0.45 * u), radius=0.14 * u, fill=(60, 74, 110))
        for sgn in (-1, 1):
            d.rounded_rectangle((cx + sgn * 1.12 * u - 0.2 * u, cy - 0.5 * u, cx + sgn * 1.12 * u + 0.2 * u, cy + 0.7 * u), radius=0.15 * u, fill=col, outline=(180, 186, 200))
    elif key == "pirate":
        d.pieslice((cx - 1.04 * u, cy - 1.3 * u, cx + 1.04 * u, cy + 0.62 * u), 180, 360, fill=col)
        for i_ in range(5):
            d.ellipse((cx - 0.8 * u + i_ * 0.4 * u, cy - 1.1 * u + (i_ % 2) * 0.3 * u, cx - 0.65 * u + i_ * 0.4 * u, cy - 0.95 * u + (i_ % 2) * 0.3 * u), fill=(250, 250, 250))
        d.polygon([(cx + 0.9 * u, cy - 0.6 * u), (cx + 1.6 * u, cy - 0.3 * u), (cx + 1.3 * u, cy + 0.2 * u), (cx + 0.8 * u, cy - 0.3 * u)], fill=col)
    elif key == "cowboy":
        d.ellipse((cx - 1.6 * u, cy - 0.78 * u, cx + 1.6 * u, cy - 0.3 * u), fill=col, outline=dark)
        d.polygon([(cx - 0.85 * u, cy - 0.55 * u), (cx - 0.7 * u, cy - 1.4 * u), (cx - 0.1 * u, cy - 1.2 * u), (cx + 0.1 * u, cy - 1.2 * u), (cx + 0.7 * u, cy - 1.4 * u), (cx + 0.85 * u, cy - 0.55 * u)], fill=col, outline=dark)
        d.rectangle((cx - 0.85 * u, cy - 0.75 * u, cx + 0.85 * u, cy - 0.58 * u), fill=dark)
    elif key == "king":
        d.polygon([(cx - 0.9 * u, cy - 0.55 * u), (cx - 0.95 * u, cy - 1.5 * u), (cx - 0.5 * u, cy - 1.1 * u), (cx, cy - 1.7 * u), (cx + 0.5 * u, cy - 1.1 * u), (cx + 0.95 * u, cy - 1.5 * u), (cx + 0.9 * u, cy - 0.55 * u)], fill=col, outline=(150, 110, 20))
        for dx_, cc in ((-0.5, (210, 40, 60)), (0.0, (60, 120, 220)), (0.5, (210, 40, 60))):
            d.ellipse((cx + dx_ * u - 0.12 * u, cy - 0.95 * u, cx + dx_ * u + 0.12 * u, cy - 0.72 * u), fill=cc)
    elif key == "wizard":
        d.ellipse((cx - 1.5 * u, cy - 0.8 * u, cx + 1.5 * u, cy - 0.3 * u), fill=col, outline=dark)
        d.polygon([(cx - 0.9 * u, cy - 0.55 * u), (cx + 0.2 * u, cy - 2.7 * u), (cx + 0.9 * u, cy - 0.55 * u)], fill=col, outline=dark)
        d.polygon([(cx, cy - 1.1 * u), (cx + 0.1 * u, cy - 0.85 * u), (cx + 0.35 * u, cy - 0.85 * u), (cx + 0.15 * u, cy - 0.7 * u), (cx + 0.22 * u, cy - 0.45 * u), (cx, cy - 0.6 * u), (cx - 0.22 * u, cy - 0.45 * u), (cx - 0.15 * u, cy - 0.7 * u), (cx - 0.35 * u, cy - 0.85 * u), (cx - 0.1 * u, cy - 0.85 * u)], fill=(250, 230, 120))
    elif key == "ninja":
        d.pieslice((cx - 1.06 * u, cy - 1.3 * u, cx + 1.06 * u, cy + 0.62 * u), 180, 360, fill=col)
        d.rectangle((cx - 1.06 * u, cy - 0.78 * u, cx + 1.06 * u, cy - 0.5 * u), fill=(200, 40, 40))
        d.polygon([(cx + 1.0 * u, cy - 0.7 * u), (cx + 1.7 * u, cy - 0.4 * u), (cx + 1.0 * u, cy - 0.55 * u)], fill=(200, 40, 40))
    elif key in ("courier", "driver"):
        d.pieslice((cx - 1.02 * u, cy - 1.3 * u, cx + 1.02 * u, cy + 0.62 * u), 180, 360, fill=col)
        d.rounded_rectangle((cx - 0.05 * u, cy - 0.5 * u, cx + 1.45 * u, cy - 0.32 * u), radius=0.09 * u, fill=dark)
    elif key in ("shapan", "kazakh_bi"):
        # тақия / борик: вышитая круглая шапочка с орнаментом
        d.pieslice((cx - 1.02 * u, cy - 1.15 * u, cx + 1.02 * u, cy + 0.6 * u), 180, 360, fill=col if key == "kazakh_bi" else (236, 232, 220), outline=(120, 80, 30))
        d.rounded_rectangle((cx - 1.04 * u, cy - 0.7 * u, cx + 1.04 * u, cy - 0.4 * u), radius=0.1 * u, fill=(200, 60, 60))
        _orn(d, cx - 0.9 * u, cy - 0.68 * u, cx + 0.9 * u, cy - 0.42 * u, (250, 220, 120), 6)
        if key == "kazakh_bi":
            d.rectangle((cx - 1.04 * u, cy - 0.45 * u, cx + 1.04 * u, cy - 0.38 * u), fill=(250, 220, 120))
    elif key == "student":
        pass
    elif key == "hoodie":
        d.pieslice((cx - 1.08 * u, cy - 1.35 * u, cx + 1.08 * u, cy + 0.9 * u), 170, 370, fill=col, outline=dark)
    elif key == "winter_coat":
        d.pieslice((cx - 1.04 * u, cy - 1.34 * u, cx + 1.04 * u, cy + 0.7 * u), 180, 360, fill=col)
        d.rounded_rectangle((cx - 1.06 * u, cy - 0.56 * u, cx + 1.06 * u, cy - 0.3 * u), radius=0.1 * u, fill=(244, 244, 248))
        d.ellipse((cx - 0.2 * u, cy - 1.58 * u, cx + 0.2 * u, cy - 1.18 * u), fill=(244, 244, 248))
    else:
        _o_gear_v8(d, cx, cy, u, key, col)


# =====================================================================================================
# КИНО: массовка (толпа людей, звери, зомби-орда), бег, КАМЕРА ЗА ГЕРОЕМ (follow/chase/treadmill/orbit3d),
# параллакс фона, 3D-МИР (герои, фоны, предметы) и «мир по умолчанию» для проекта
# =====================================================================================================
_WORLD = {"mode": "2d", "look3d": "toon3d", "look": "", "grade": "", "cam": "", "scroll": 0.0}
_W3D = {"on": False}


# ---------------------------------------------------------------- люди для массовки
def _person(p, c, v, kind):
    skin = {"m": (236, 190, 150), "f": (244, 206, 176), "k": (240, 200, 160)}.get(kind, (236, 190, 150))
    hair = {"m": (50, 36, 30), "f": (92, 52, 34), "k": (30, 26, 28)}.get(kind, (50, 36, 30))
    pants = (44, 52, 84) if kind != "f" else c
    top = c
    k = 0.78 if kind == "k" else 1.0
    y0 = 130 * (1 - k)
    if kind == "run":
        p.line([(30, 74), (14, 100), (6, 122)], 9, (44, 52, 84))
        p.line([(32, 76), (48, 96), (58, 118)], 9, (44, 52, 84))
        p.ell(8, 124, 8, 4, (30, 30, 36), o=False)
        p.ell(60, 120, 8, 4, (30, 30, 36), o=False)
        p.line([(30, 52), (44, 62), (52, 52)], 7, _sh(c, 0.85))
        p.line([(28, 52), (16, 66), (10, 56)], 7, _sh(c, 0.85))
        p.poly([(22, 44), (44, 40), (46, 78), (24, 82)], top)
        p.ell(36, 28, 13, 13, skin)
        p.pie((22, 14, 50, 40), 180, 360, hair)
        return
    p.rect(22, y0 + 76 * k, 31, y0 + 122 * k, pants, r=3)
    p.rect(36, y0 + 76 * k, 45, y0 + 122 * k, _sh(pants, 0.85), r=3)
    p.rect(19, y0 + 119 * k, 33, y0 + 127 * k, (30, 30, 36), r=3, o=False)
    p.rect(34, y0 + 119 * k, 48, y0 + 127 * k, (30, 30, 36), r=3, o=False)
    if kind == "f":
        p.poly([(24, y0 + 44 * k), (44, y0 + 44 * k), (52, y0 + 96 * k), (16, y0 + 96 * k)], top)
    else:
        p.rect(20, y0 + 42 * k, 46, y0 + 82 * k, top, r=7)
    p.line([(20, y0 + 48 * k), (13, y0 + 76 * k)], 6.5, _sh(top, 0.85))
    p.line([(46, y0 + 48 * k), (53, y0 + 76 * k)], 6.5, _sh(top, 0.85))
    p.ell(13, y0 + 78 * k, 3.6, 3.6, skin, o=False)
    p.ell(53, y0 + 78 * k, 3.6, 3.6, skin, o=False)
    p.ell(33, y0 + 28 * k, 12.5 * (1.1 if kind == "k" else 1.0), 12.5 * (1.1 if kind == "k" else 1.0), skin)
    p.pie((20, y0 + 14 * k, 46, y0 + 38 * k), 180, 360, hair)
    if kind == "f":
        p.rect(19, y0 + 26 * k, 25, y0 + 52 * k, hair, r=3, o=False)


@prop("person", 66, 130, (200, 70, 70), "человек")
def _pr_person(p, c, v):
    _person(p, c, v, "m")


@prop("woman", 66, 130, (90, 140, 210), "женщина")
def _pr_woman(p, c, v):
    _person(p, c, v, "f")


@prop("kid", 66, 130, (240, 190, 60), "ребёнок")
def _pr_kid(p, c, v):
    _person(p, c, v, "k")


@prop("runner", 70, 130, (80, 170, 110), "бегущий человек")
def _pr_runner(p, c, v):
    _person(p, c, v, "run")


_PEOPLE = {"person", "woman", "kid", "runner"}
_MONSTERS.update(_PEOPLE)
for _k in _PEOPLE:
    _PROP_ALIAS.setdefault(_k, _k)
_PROP_ALIAS.update({"man": "person", "human": "person", "guy": "person", "girl": "woman", "lady": "woman", "child": "kid", "boy": "kid", "sprinter": "runner",
                    "pedestrian": "person", "citizen": "person", "civilian": "person"})
PROP_KINDS[:] = sorted(PROP_DEF.keys())
PROP_RU.update({k: v[4] for k, v in PROP_DEF.items()})

_CROWD_COLORS = [(200, 70, 70), (90, 140, 210), (240, 190, 60), (80, 170, 110), (170, 100, 200), (240, 130, 60), (60, 60, 76), (230, 230, 236), (190, 90, 130)]
_CROWD_DEF = {"person": ["person", "woman", "kid", "person", "woman"], "people": ["person", "woman", "kid", "person", "woman"],
              "zombies": ["zombie"], "zombie": ["zombie"], "city": ["person", "woman", "kid", "dog", "person", "cat"],
              "runners": ["runner"], "panic": ["runner", "person", "woman", "kid", "runner"], "animals": ["dog", "cat", "horse", "sheep", "goat"],
              "soldiers": ["person"], "birds": ["bird", "eagle"], "ants": ["ant"], "fish": ["fish"], "monsters": ["zombie", "skeleton", "alien"]}


def el_crowd(self, ov, d, e, lt, t):
    """Массовка: {"type":"crowd","kinds":"people|zombies|panic|city|animals" или список видов,"n":3-40,"pos":[x,y],"spread":0.2-1.4,"anim":"walk|run|idle","dir":"left|right|both",
    "from":[x,y],"to":[x,y],"size":0.1-0.4,"depth":0-1,"layer":"back"|"front","look":L,"color":"#hex"}"""
    W, H = self.W, self.H
    kinds = e.get("kinds") or e.get("kind") or "people"
    if isinstance(kinds, str):
        kinds = _CROWD_DEF.get(kinds.strip().lower(), [_PROP_ALIAS.get(kinds.strip().lower(), kinds.strip().lower())])
    kinds = [_PROP_ALIAS.get(str(k).strip().lower(), str(k).strip().lower()) for k in kinds if _PROP_ALIAS.get(str(k).strip().lower(), str(k).strip().lower()) in PROP_DEF] or ["person"]
    n = int(clamp(float(e.get("n", 10) or 10), 2, 40))
    rnd = random.Random(int(e.get("seed", 7)) + n * 13)
    px, py = pos_xy(e.get("pos", [0.5, 0.78]), W, H)
    fx, fy = px / W, py / H
    spread = float(e.get("spread", 0.8))
    depth = clamp(float(e.get("depth", 0.35) or 0.35), 0, 1)
    size = float(e.get("size", 0.2))
    anim = e.get("anim") or "walk"
    dr = str(e.get("dir", "right")).lower()
    frm, to = e.get("from"), e.get("to")
    run_like = anim in ("run", "chase", "horde")
    members = []
    for i in range(n):
        k = kinds[i % len(kinds)]
        mx = fx + (rnd.random() - 0.5) * spread
        my = fy + (rnd.random() - 0.3) * depth * 0.16
        sc = 0.72 + 0.5 * ((my - (fy - depth * 0.08)) / max(0.02, depth * 0.16 + 0.001)) if depth > 0 else 1.0
        sc = clamp(sc, 0.6, 1.25)
        if dr == "both":
            right = (i % 2 == 0)
        else:
            right = (dr != "left")
        members.append((my, i, k, mx, sc, right))
    members.sort()
    for my, i, k, mx, sc, right in members:
        sub = {"type": "prop", "kind": k, "size": size * sc * (1.0 if k in _PEOPLE else 1.15), "anim": ("hop" if (anim == "idle" and k in _ANIMALS) else ("none" if anim == "idle" else anim)),
               "layer": e.get("layer"), "at": 0.0, "stagger": 0.0, "shadow": True, "look": e.get("look")}
        if k in _PEOPLE and not e.get("color"):
            sub["color"] = "#%02x%02x%02x" % _CROWD_COLORS[(i * 5 + 3) % len(_CROWD_COLORS)]
        elif e.get("color"):
            sub["color"] = e["color"]
        if k in ("person", "woman", "kid") and run_like:
            sub["kind"] = "runner" if (i % 2 == 0 or k == "kid") else k
        if anim != "idle" and (frm is not None and to is not None or dr in ("left", "right", "both") and run_like):
            if frm is not None and to is not None:
                f0, t0 = pos_xy(frm, W, H)[0] / W, pos_xy(to, W, H)[0] / W
            else:
                f0, t0 = (-0.15, 1.15) if right else (1.15, -0.15)
            off = mx - fx
            sub["from"] = [f0 + off, my]
            sub["to"] = [t0 + off, my]
            sub["dur"] = float(e.get("dur") or max(1.5, self.dur - 0.5)) * (0.85 + 0.3 * rnd.random())
            sub["flip"] = (t0 < f0)
        else:
            sub["pos"] = [mx, my]
            sub["flip"] = (not right)
        if frm is None and anim == "walk" and dr in ("left", "right"):
            sub["from"] = [mx - (0.08 if right else -0.08), my]
            sub["to"] = [mx + (0.08 if right else -0.08), my]
            sub["flip"] = (not right)
        try:
            self.el_prop(ov, d, sub, lt, t)
        except Exception:
            pass


setattr(Scene, "el_crowd", el_crowd)
if "crowd" not in ELEMENTS:
    ELEMENTS.append("crowd")
AVOID.pop("crowd", None)


# ---------------------------------------------------------------- камера за героем
NEWCAMS = ["follow", "chase", "treadmill", "orbit3d", "lead"]
for _c in NEWCAMS:
    if _c not in CAMS:
        CAMS.append(_c)


def _hero_x(self, t):
    for ch in self.spec.get("chars", []):
        mv = ch.get("move")
        if mv:
            p = ease_io(t / max(0.5, self.dur - 0.3))
            return mv[0] + (mv[1] - mv[0]) * p
    xs = [float(c.get("x", 0.5)) for c in self.spec.get("chars", [])]
    return sum(xs) / len(xs) if xs else 0.5


def _cam_params(self, t, cam):
    W, H = self.W, self.H
    p = clamp(t / max(0.5, self.dur))
    hx = _hero_x(self, t)
    z, rot, tx, ty = 1.0, 0.0, 0.0, 0.0
    if cam in ("follow", "chase", "lead"):
        z = {"follow": 1.22, "chase": 1.32, "lead": 1.24}[cam]
        look = 0.0
        if cam == "lead":
            h2 = _hero_x(self, min(self.dur, t + 0.6))
            look = (h2 - hx) * 1.6
        tx = -(hx + look - 0.5) * W * z
        lim = (z - 1) / 2.0 * W * 0.98
        tx = clamp(tx, -lim, lim)
        ty = -H * 0.01 * ease_io(p)
        if cam == "chase":
            tx += (math.sin(t * 6.3) * 0.004 + math.sin(t * 11.0) * 0.002) * W
            ty += (math.sin(t * 7.7 + 1) * 0.005 + math.sin(t * 13.0) * 0.002) * H
            rot = math.sin(t * 4.1) * 0.5
    elif cam == "treadmill":
        z = 1.14 + 0.04 * ease_io(p)
        ty = math.sin(t * 9.0) * H * 0.006
        tx = math.sin(t * 4.5) * W * 0.004
        rot = math.sin(t * 4.5) * 0.25
    elif cam == "orbit3d":
        z = 1.12 + 0.04 * math.sin(p * math.pi)
        tx = math.sin(p * math.pi * 2) * W * 0.03
        rot = math.sin(p * math.pi * 2) * 1.2
        ty = math.cos(p * math.pi * 2) * H * 0.008
    return z, rot, tx, ty


_apply_cam_v9 = _apply_cam


def _apply_cam(self, im, t, cam):
    if cam in NEWCAMS:
        z, rot, tx, ty = _cam_params(self, t, cam)
        return _affine(im, max(1.0, z), rot, tx, ty)
    return _apply_cam_v9(self, im, t, cam)


def _mirror_wide(bg):
    w, h = bg.size
    wide = Image.new(bg.mode, (w * 2, h))
    wide.paste(bg, (0, 0))
    wide.paste(bg.transpose(Image.FLIP_LEFT_RIGHT), (w, 0))
    return wide


def _shift_bg(self, bg0, dx, mirror):
    BW, BH = bg0.size
    if mirror:
        wide = getattr(self, "_bgw", None)
        if wide is None:
            wide = self._bgw = _mirror_wide(bg0)
        o = int(dx) % (BW * 2)
        if o + BW <= BW * 2:
            return wide.crop((o, 0, o + BW, BH))
        out = Image.new(bg0.mode, (BW, BH))
        a = BW * 2 - o
        out.paste(wide.crop((o, 0, BW * 2, BH)), (0, 0))
        out.paste(wide.crop((0, 0, BW - a, BH)), (a, 0))
        return out
    return ImageChops.offset(bg0, int(dx), 0)


_frame_v9 = Scene.frame


def _frame_v10(self, t):
    cam = self.spec.get("cam")
    sc = self.spec.get("scroll")
    if cam in NEWCAMS or sc:
        bg0 = getattr(self, "_bg0", None) or self.bg
        self._bg0 = bg0
        W = self.W
        mirror, dx = False, 0.0
        try:
            if sc or cam == "treadmill":
                sp = float(sc) if sc else 0.35
                dx, mirror = t * sp * W * (-1 if sp >= 0 else 1) * (1 if sp >= 0 else -1), True
                dx = -t * abs(sp) * W * (1 if sp >= 0 else -1)
            elif cam in ("follow", "chase", "lead", "orbit3d"):
                z, rot, tx, ty = _cam_params(self, t, cam)
                dx = -0.6 * tx / max(1.0, z)
            self.bg = _shift_bg(self, bg0, dx, mirror)
        except Exception:
            self.bg = bg0
        try:
            return _frame_v9(self, t)
        finally:
            self.bg = bg0
    return _frame_v9(self, t)


Scene.frame = _frame_v10


# ---------------------------------------------------------------- 3D-мир
def _bg3d(im):
    """Объём для фона: размытие дальнего плана (tilt-shift), свет сверху-слева, затемнение у пола, лёгкий блум и насыщенность."""
    from PIL import ImageEnhance
    W, H = im.size
    rgb = im.convert("RGB")
    bl = rgb.filter(ImageFilter.GaussianBlur(max(1.5, H * 0.006)))
    m = Image.new("L", (1, 64))
    for y in range(64):
        f = y / 63.0
        m.putpixel((0, y), int(255 * max(0.0, 1 - f / 0.55) ** 1.5 * 0.85 + 255 * max(0.0, (f - 0.9) / 0.1) * 0.4))
    out = Image.composite(bl, rgb, m.resize((W, H)))
    out = ImageEnhance.Color(out).enhance(1.14)
    out = ImageEnhance.Contrast(out).enhance(1.06)
    lg = Image.new("L", (W // 8 + 1, H // 8 + 1))
    px = lg.load()
    for yy in range(lg.size[1]):
        for xx in range(lg.size[0]):
            dxx, dyy = xx / float(lg.size[0]) - 0.25, yy / float(lg.size[1]) - 0.1
            px[xx, yy] = int(max(0.0, 1 - math.sqrt(dxx * dxx + dyy * dyy) * 1.5) * 70)
    glow = Image.new("RGB", (W, H), (255, 244, 220))
    out = Image.composite(ImageChops.screen(out, glow.point(lambda v: int(v * 0.16))), out, lg.resize((W, H), Image.BILINEAR))
    gm = Image.new("L", (1, 64))
    for y in range(64):
        f = y / 63.0
        gm.putpixel((0, y), int(110 * max(0.0, (f - 0.62) / 0.38) ** 1.4))
    out = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), out, gm.resize((W, H)))
    return out


_make_bg_v9 = make_bg


def make_bg(kind, W, H, seed=1):
    im = _make_bg_v9(kind, W, H, seed)
    if _W3D["on"]:
        try:
            im = _bg3d(im)
        except Exception:
            pass
    return im


_scene_init_v9 = Scene.__init__


def _scene_init_v10(self, spec, W, H, dur, env=None, seed=1):
    w = (spec or {}).get("world") or _WORLD.get("mode", "2d")
    _W3D["on"] = (w == "3d")
    try:
        _scene_init_v9(self, spec, W, H, dur, env, seed)
    finally:
        _W3D["on"] = False


Scene.__init__ = _scene_init_v10

_norm_spec_v9 = norm_spec


def norm_spec(spec, heroes, text="", idx=0, vertical=False):
    out = _norm_spec_v9(spec, heroes, text, idx, vertical)
    sp = spec if isinstance(spec, dict) else {}
    w = _WORLD
    world = sp.get("world") if sp.get("world") in ("2d", "3d") else w.get("mode", "2d")
    raw_cuts = [c for c in (sp.get("cuts") or []) if isinstance(c, dict)][:4]
    scopes = [(out, sp)] + list(zip(out.get("cuts") or [], raw_cuts))
    for o, r in scopes:
        o["world"] = world
        try:
            sc = float(r.get("scroll") or sp.get("scroll") or w.get("scroll") or 0)
        except (TypeError, ValueError):
            sc = 0.0
        if sc:
            o["scroll"] = clamp(sc, -1.5, 1.5)
        if not o.get("look") and w.get("look") in LOOK_FUNCS:
            o["look"] = w["look"]
        if not o.get("grade") and w.get("grade") in GRADES:
            o["grade"] = w["grade"]
        if not o.get("cam"):
            dc = w.get("cam")
            if world == "3d" and dc not in CAMS:
                dc = "orbit3d"
            if dc in CAMS:
                o["cam"] = dc
        if world == "3d":
            l3 = w.get("look3d") if w.get("look3d") in LOOK_FUNCS else "toon3d"
            if not r.get("look") and not sp.get("look"):
                o["look"] = l3
            for c in o.get("chars", []):
                if not c.get("style") and l3 in STYLE_FUNCS:
                    c["style"] = l3
    return out


_plan_prompt_v11 = plan_prompt

NEW_HELP5 = """
DIRECTOR MODE - make it feel like a movie, not a slideshow:
CROWDS and AMBIENT LIFE: element {"type":"crowd","kinds":"people|panic|zombies|city|animals|runners" (or a list like ["person","dog","cat"]),"n":3-40,"pos":[x,y],"spread":0.2-1.4,"anim":"walk|run|idle",
  "dir":"left|right|both","from":[x,y],"to":[x,y],"size":0.1-0.4,"depth":0-1,"layer":"back"}. Use layer "back" so the crowd stays behind the heroes. Examples: zombie horde chasing the hero =
  {"type":"crowd","kinds":"zombies","n":14,"anim":"run","dir":"right","spread":1.0,"layer":"back"}; busy street = {"type":"crowd","kinds":"city","n":10,"anim":"walk","dir":"both"};
  panic = kinds "panic" anim run; a dog and a cat in the background = kinds ["dog","cat"] anim idle n 2. New prop kinds: person woman kid runner.
RUNNING / CHASE: hero gesture "run" with "move":[x0,x1]; use camera "follow" (keeps the hero in frame as he moves), "chase" (follow + handheld shake, for escapes) or "lead" (camera leads the hero);
  "treadmill" or "scroll":0.2-1.0 (the world scrolls past behind a running hero who stays in place). Add fx dust/smoke, a crowd behind him, grade by mood.
3D WORLD: top-level "world":"3d" gives 3D-looking heroes, props and soft-lit depth backgrounds with parallax camera "orbit3d". Default is the project's world. Use "world":"2d" for flat scenes.
EVERY scene needs atmosphere: a bg that matches, 1-3 fx, a camera move (never static), a grade for the mood, ambient crowd or props when the place is busy, and poses/outfits that fit the moment.
"""


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v11(lang_name, aibg) + "\n" + NEW_HELP5


# ---------------------------------------------------------------- чистая картинка: эффекты «старой камеры» только там, где они к месту
_RETRO_FX = {"vhs", "scan", "rec", "grain", "glitch"}
_RETRO_OK_GRADES = {"horror", "cctv", "vhs", "noir", "sepia"}
_WORLD.setdefault("retro", False)
_norm_spec_v10 = norm_spec


def norm_spec(spec, heroes, text="", idx=0, vertical=False):
    out = _norm_spec_v10(spec, heroes, text, idx, vertical)
    if _WORLD.get("retro"):
        return out
    scopes = [out] + list(out.get("cuts") or [])
    ok = (out.get("grade") in _RETRO_OK_GRADES) or (out.get("look") in ("vhs", "cctv", "camcorder", "vintage"))
    for o in scopes:
        if not ok and o.get("fx"):
            o["fx"] = [f for f in o["fx"] if f not in _RETRO_FX]
        if o.get("trans") == "glitch" and not ok:
            o["trans"] = "flash"
    return out


_plan_prompt_v12 = plan_prompt


def plan_prompt(lang_name, aibg=None):
    return _plan_prompt_v12(lang_name, aibg) + (
        "\nCLEAN PICTURE RULE: do NOT use fx vhs, scan, rec, grain, glitch or the glitch transition, and no cctv/vhs grade, unless the story is horror, found-footage or surveillance. "
        "For comedy, daily life, explainers and stories use clean fx only (dust, smoke, rain, bokeh, flare) and at most one fx per scene.\n")
