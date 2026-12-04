# -*- coding: utf-8 -*-
"""Мир животных: вертикальные ролики 9:16 в плоской мультяшной рисовке с толстым контуром.
Навыки монтажа, снятые с примера: разрез грунта с норой, счётчик лет с «прокруткой» цифр, плашка с названием и подписью,
слова-субтитры по одному (ключевое слово жёлтым, «выскакивает»), смена палитры по эпохам (жара → вечер → дождь → холод),
плавные наезды камеры, вспышка при перескоке во времени, термометр, солнце, дождь, Z-z-z, пунктирная рамка, закадровый голос.
Всё рисуется кодом. ИИ отдаёт только JSON (данные), он проверяется validate(); чужой код не выполняется."""
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import flat2d as F          # шрифты, звуки, чтение wav

W, H = 720, 1280
OL = (52, 34, 28)
SPEC_KEYS = ("bl", "bh", "ll", "th", "nl", "hl", "hh", "sn", "ears", "eh", "tl", "tt", "tail_up", "color", "belly", "stripe", "sail", "hooves", "teeth", "sprawl", "mane", "spots")

# ------------------------------------------------------------------ виды (оригинальные упрощённые рисунки)
SPECIES = {
    "dimetrodon": dict(name="Диметродон", bl=.55, bh=.15, ll=.09, th=.055, nl=.04, hl=.17, hh=.10, sn=.09, ears="none", tl=.45, tt=.05, tail_up=.1, color=(120, 150, 84), belly=(196, 190, 120), sail=True, sprawl=1, teeth=False),
    "thrinaxodon": dict(name="Тринаксодон", bl=.46, bh=.13, ll=.08, th=.05, nl=.04, hl=.15, hh=.09, sn=.08, ears="none", tl=.22, tt=.04, tail_up=.1, color=(190, 120, 70), belly=(230, 190, 130), sprawl=1),
    "lizard": dict(name="Ящер", bl=.5, bh=.12, ll=.08, th=.045, nl=.04, hl=.14, hh=.08, sn=.07, ears="none", tl=.55, tt=.045, tail_up=.05, color=(104, 156, 84), belly=(216, 220, 150), sprawl=1),
    "miacis": dict(name="Миацис", bl=.52, bh=.13, ll=.12, th=.045, nl=.06, hl=.14, hh=.09, sn=.07, ears="round", eh=.05, tl=.42, tt=.045, tail_up=.2, color=(140, 98, 64), belly=(214, 176, 130)),
    "hesperocyon": dict(name="Гесперофион", bl=.56, bh=.13, ll=.13, th=.045, nl=.07, hl=.16, hh=.09, sn=.10, ears="point", eh=.06, tl=.40, tt=.05, tail_up=.15, color=(176, 134, 86), belly=(236, 214, 170), stripe=(110, 80, 54)),
    "cynodesmus": dict(name="Киноддесмус", bl=.52, bh=.14, ll=.20, th=.045, nl=.08, hl=.17, hh=.09, sn=.11, ears="point", eh=.07, tl=.38, tt=.055, tail_up=.1, color=(164, 138, 104), belly=(226, 208, 176)),
    "eucyon": dict(name="Эуцион", bl=.5, bh=.15, ll=.26, th=.048, nl=.09, hl=.18, hh=.095, sn=.12, ears="point", eh=.08, tl=.36, tt=.06, tail_up=.05, color=(150, 140, 120), belly=(222, 214, 196)),
    "wolf": dict(name="Волк", bl=.52, bh=.18, ll=.30, th=.055, nl=.10, hl=.20, hh=.12, sn=.10, ears="point", eh=.085, tl=.34, tt=.075, tail_up=0, color=(132, 132, 136), belly=(212, 210, 206), mane=True),
    "dog": dict(name="Собака", bl=.46, bh=.17, ll=.26, th=.055, nl=.09, hl=.18, hh=.11, sn=.11, ears="round", eh=.09, tl=.30, tt=.05, tail_up=.6, color=(196, 148, 90), belly=(240, 222, 190), spots=(120, 84, 50)),
    "proailurus": dict(name="Проэлюрус", bl=.5, bh=.14, ll=.15, th=.045, nl=.06, hl=.13, hh=.10, sn=.05, ears="round", eh=.055, tl=.46, tt=.045, tail_up=.25, color=(170, 130, 84), belly=(232, 208, 168), stripe=(96, 70, 46)),
    "smilodon": dict(name="Смилодон", bl=.5, bh=.2, ll=.22, th=.075, nl=.08, hl=.19, hh=.13, sn=.08, ears="round", eh=.06, tl=.13, tt=.06, tail_up=0, color=(196, 150, 84), belly=(236, 216, 170), teeth=True, stripe=(120, 84, 48)),
    "cat": dict(name="Кошка", bl=.46, bh=.14, ll=.2, th=.045, nl=.06, hl=.13, hh=.11, sn=.05, ears="point", eh=.075, tl=.45, tt=.045, tail_up=.7, color=(214, 150, 80), belly=(250, 230, 200), stripe=(150, 94, 44)),
    "eohippus": dict(name="Эогиппус", bl=.46, bh=.14, ll=.2, th=.04, nl=.09, hl=.17, hh=.085, sn=.09, ears="point", eh=.05, tl=.24, tt=.035, tail_up=.2, color=(150, 108, 72), belly=(214, 184, 140), hooves=True, spots=(110, 76, 50)),
    "mesohippus": dict(name="Мезогиппус", bl=.5, bh=.15, ll=.27, th=.04, nl=.12, hl=.2, hh=.09, sn=.11, ears="point", eh=.055, tl=.26, tt=.04, tail_up=.1, color=(160, 116, 76), belly=(220, 190, 146), hooves=True),
    "horse": dict(name="Лошадь", bl=.54, bh=.19, ll=.36, th=.05, nl=.16, hl=.24, hh=.1, sn=.12, ears="point", eh=.06, tl=.34, tt=.05, tail_up=0, color=(150, 94, 60), belly=(190, 130, 90), hooves=True, mane=True),
    "mammoth": dict(name="Мамонт", bl=.56, bh=.3, ll=.26, th=.1, nl=.1, hl=.2, hh=.2, sn=.16, ears="round", eh=.1, tl=.12, tt=.04, tail_up=0, color=(112, 78, 54), belly=(150, 108, 76), mane=True),
    "brumistega": dict(name="Брумистега", bl=.5, bh=.14, ll=.07, th=.05, nl=.03, hl=.22, hh=.12, sn=.08, ears="none", tl=.42, tt=.05, tail_up=.05, color=(112, 154, 86), belly=(214, 222, 150), spots=(70, 110, 60), sprawl=1),
    "gorgonopsid": dict(name="Горгонопс", bl=.62, bh=.22, ll=.15, th=.075, nl=.06, hl=.27, hh=.15, sn=.14, ears="none", tl=.3, tt=.06, tail_up=.05, color=(104, 58, 54), belly=(150, 100, 84), teeth=True, sprawl=1),
    "generic": dict(name="Зверь", bl=.5, bh=.16, ll=.22, th=.05, nl=.08, hl=.17, hh=.1, sn=.1, ears="round", eh=.065, tl=.32, tt=.05, tail_up=.2, color=(160, 120, 84), belly=(226, 200, 160)),
}
ALIASES = {"волк": "wolf", "волка": "wolf", "собак": "dog", "пёс": "dog", "пес": "dog", "кошк": "cat", "кот ": "cat", "лошад": "horse", "конь": "horse", "лев": "cat", "тигр": "cat", "саблезуб": "smilodon",
           "мамонт": "mammoth", "ящер": "lizard", "рептил": "lizard", "динозавр": "lizard", "диметродон": "dimetrodon", "тринакс": "thrinaxodon"}

PALETTES = {   # sky_top, sky_bot, ground_top, ground_mid, ground_dark, tint(rgba)
    "hot": ((246, 170, 78), (252, 214, 140), (206, 118, 66), (160, 90, 56), (110, 62, 42), None),
    "dusk": ((120, 86, 122), (236, 150, 104), (150, 92, 70), (112, 70, 54), (72, 46, 38), (70, 20, 60, 40)),
    "rain": ((96, 104, 126), (150, 156, 172), (136, 104, 84), (104, 78, 62), (70, 52, 44), (30, 40, 70, 60)),
    "cold": ((138, 150, 164), (200, 206, 212), (150, 148, 144), (120, 118, 116), (84, 82, 82), (60, 80, 110, 50)),
    "night": ((14, 18, 44), (40, 44, 84), (74, 60, 66), (54, 44, 52), (34, 28, 36), (10, 14, 50, 70)),
    "forest": ((140, 196, 220), (214, 236, 214), (110, 148, 80), (122, 92, 64), (84, 62, 46), None),
    "snow": ((176, 200, 224), (236, 242, 248), (226, 232, 240), (160, 170, 186), (110, 120, 136), (80, 110, 160, 30)),
    "savanna": ((120, 196, 230), (252, 228, 170), (204, 170, 90), (164, 120, 72), (112, 80, 52), None),
}
VIEWS = ("surface", "cutaway", "dark")
ACTS = ("stand", "walk", "run", "sleep", "eat", "roar", "curl")


# ------------------------------------------------------------------ рисование зверя
def _cap(d, a, b, w, col, ol):
    for width, c in ((w + 2 * ol, OL), (w, col)):
        d.line([a, b], fill=c, width=int(max(1, width)))
        for p in (a, b):
            d.ellipse((p[0] - width / 2, p[1] - width / 2, p[0] + width / 2, p[1] + width / 2), fill=c)


def _chain(d, pts, ws, col, ol):
    """цепочка капсул: сначала весь контур, потом заливка, чтобы не было швов между звеньями"""
    for width, c in ((None, OL), (0, col)):
        for i in range(len(pts) - 1):
            w = (ws[i] + ws[i + 1]) / 2 + (2 * ol if width is None else 0)
            d.line([pts[i], pts[i + 1]], fill=c, width=int(max(1, w)))
            for p in (pts[i], pts[i + 1]):
                d.ellipse((p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=c)


def draw_animal(sp, size, phase=0.0, act="stand"):
    """зверь смотрит вправо. size — длина тела в пикселях ≈ size*bl. Возвращает (RGBA, (ось x, линия земли y))"""
    if sp.get("biped"):
        return draw_theropod(sp, size, phase, act, blink=(round(phase * 4) % 4 == 3 and act in ("stand", "roar")))
    S2 = 2
    s = size * S2
    Wc, Hc = int(s * 1.7), int(s * 1.15)
    im = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fy = Hc * .93
    ol = max(2.0, s * .013)
    g = lambda k, dv=0: sp.get(k, dv)
    col, belly = tuple(g("color", (150, 120, 90))), tuple(g("belly", (220, 200, 170)))
    dark = tuple(int(c * .74) for c in col)
    bl, bh, ll, th = g("bl", .5) * s, g("bh", .16) * s, g("ll", .2) * s, g("th", .05) * s
    sleeping = act in ("sleep", "curl")
    if sleeping:
        ll *= .3
    cx = Wc * .46
    by = fy - ll - bh * .42
    sprawl = bool(g("sprawl"))
    q = phase * 2 * math.pi
    walking = act in ("walk", "run")
    stride = (.12 if act == "walk" else .2) * s * (.7 if sprawl else 1)
    # хвост (сзади)
    tl, tt = g("tl", .3) * s, g("tt", .05) * s
    up = g("tail_up", 0.1)
    wag = math.sin(q * 1.0 + 1) * (.04 if walking else .015) * s
    if sleeping:
        up, wag = -.1, 0
    pts = []
    for i in range(7):
        u = i / 6
        x = cx - bl * .5 - tl * u * .95
        y = by - bh * .1 - up * tl * math.sin(u * 1.5) * 1.0 + (wag * u * u) + (tl * .12 * u * u if up < .3 else 0)
        pts.append((x, y, tt * (1 - .65 * u) + 2))
    _chain(d, [p[:2] for p in pts], [p[2] for p in pts], col, ol)
    # парус
    if g("sail"):
        poly = [(cx - bl * .3, by - bh * .45)]
        for i in range(8):
            u = i / 7
            poly.append((cx - bl * .3 + bl * .6 * u, by - bh * .45 - bh * 1.5 * math.sin(math.pi * u) ** .8))
        poly.append((cx + bl * .3, by - bh * .45))
        d.polygon(poly, fill=(200, 100, 70), outline=OL, width=int(ol))
        for i in range(1, 7):
            u = i / 7
            x = cx - bl * .3 + bl * .6 * u
            d.line((x, by - bh * .45, x, by - bh * .45 - bh * 1.5 * math.sin(math.pi * u) ** .8 * .9), fill=OL, width=max(1, int(ol * .7)))

    def leg(hx, hy, off, far):
        c = tuple(int(v * (.8 if far else 1)) for v in col)
        if sleeping:
            foot = (hx + bl * .05, fy - th * .4)
        else:
            sw = math.sin(q + off) if walking else 0
            lift = max(0.0, math.cos(q + off)) * (.05 * s if walking else 0)
            foot = (hx + sw * stride, fy - th * .3 - lift)
        if sprawl:
            knee = (hx + (foot[0] - hx) * .4 + bl * .07, (hy + foot[1]) / 2 + th * .2)
        else:
            knee = ((hx + foot[0]) / 2 + bl * .06 * (1 if hx > cx else -1) * .5 + (foot[0] - hx) * .1, (hy + foot[1]) / 2)
        _chain(d, [(hx, hy), knee, foot], [th * 1.1, th * .95, th * .85], c, ol)
        fx, fyy = foot
        if g("hooves"):
            d.rounded_rectangle((fx - th * .5, fyy - th * .3, fx + th * .6, fyy + th * .35), 3, fill=(60, 44, 40), outline=OL, width=int(ol * .6))
        else:
            d.ellipse((fx - th * .45, fyy - th * .35, fx + th * .8, fyy + th * .35), fill=c, outline=OL, width=int(ol * .8))
    hipx, shx = cx - bl * .32, cx + bl * .32
    ly = by + bh * .25
    leg(hipx + bl * .05, ly, math.pi, True)
    leg(shx + bl * .05, ly, 0, True)
    # тело
    d.ellipse((cx - bl / 2, by - bh / 2, cx + bl / 2, by + bh / 2), fill=col, outline=OL, width=int(ol))
    d.chord((cx - bl / 2 + ol, by - bh * .05, cx + bl / 2 - ol, by + bh / 2 - ol), 0, 180, fill=belly)
    d.ellipse((cx - bl / 2, by - bh / 2, cx + bl / 2, by + bh / 2), outline=OL, width=int(ol))
    if g("stripe"):
        sc = tuple(g("stripe"))
        for i in range(5):
            x = cx - bl * .3 + i * bl * .15
            d.line((x, by - bh * .46, x + bl * .03, by - bh * .12), fill=sc, width=int(max(2, ol * 1.6)))
    if g("spots"):
        sc = tuple(g("spots"))
        for (u, v, r_) in ((-.2, -.15, .09), (.1, -.2, .07), (.25, .02, .06)):
            d.ellipse((cx + bl * u - bh * r_, by + bh * v - bh * r_, cx + bl * u + bh * r_, by + bh * v + bh * r_), fill=sc)
    if g("mane"):
        d.polygon([(cx + bl * .15, by - bh * .5), (cx + bl * .42, by - bh * .6), (cx + bl * .52, by - bh * .15), (cx + bl * .3, by - bh * .1)], fill=dark, outline=OL, width=int(ol * .7))
    leg(hipx - bl * .05, ly, 0, False)
    leg(shx - bl * .05, ly, math.pi, False)
    # шея и голова
    nl, hl, hh, sn = g("nl", .08) * s, g("hl", .17) * s, g("hh", .1) * s, g("sn", .1) * s
    bob = math.sin(q * 2) * .012 * s if walking else (math.sin(q + 3) * .006 * s)
    sx0, sy0 = cx + bl * .42, by - bh * .15
    if act == "eat":
        hx, hy = sx0 + nl * .9 + hl * .2, fy - hh * .7
    elif sleeping:
        hx, hy = sx0 + nl * .6, by + bh * .2
    else:
        hx, hy = sx0 + nl * .9 + hl * .3, sy0 - nl * (.5 + g("tail_up", 0) * .0) - hh * .2 + bob
    _cap(d, (sx0, sy0 + bh * .05), (hx - hl * .2, hy + hh * .1), hh * .9 + bh * .15, col, ol)
    # уши
    ears, eh = g("ears", "none"), g("eh", .06) * s
    ex, ey = hx - hl * .12, hy - hh * .38
    if ears == "point":
        d.polygon([(ex - eh * .6, ey), (ex + eh * .5, ey), (ex - eh * .1, ey - eh * 1.5)], fill=col, outline=OL, width=int(ol))
    elif ears == "round":
        d.ellipse((ex - eh * .6, ey - eh * .9, ex + eh * .5, ey + eh * .2), fill=col, outline=OL, width=int(ol))
    d.ellipse((hx - hl * .5, hy - hh / 2, hx + hl * .38, hy + hh / 2), fill=col, outline=OL, width=int(ol))
    d.rounded_rectangle((hx + hl * .1, hy - hh * .3, hx + hl * .3 + sn, hy + hh * .36), int(hh * .3), fill=col, outline=OL, width=int(ol))
    d.ellipse((hx + hl * .3 + sn - hh * .14, hy - hh * .28, hx + hl * .3 + sn + hh * .06, hy - hh * .08), fill=OL)           # нос
    mx = hx + hl * .3 + sn
    if act == "roar":
        d.polygon([(hx + hl * .1, hy + hh * .2), (mx, hy + hh * .1), (mx - sn * .3, hy + hh * .6)], fill=(120, 40, 44), outline=OL)
    else:
        d.line((hx + hl * .1, hy + hh * .2, mx - hh * .1, hy + hh * .2), fill=OL, width=max(1, int(ol * .8)))
    if g("teeth"):
        d.polygon([(mx - sn * .6, hy + hh * .2), (mx - sn * .45, hy + hh * .2), (mx - sn * .55, hy + hh * .9)], fill=(250, 248, 240), outline=OL)
    # глаз
    ex2, ey2 = hx + hl * .08, hy - hh * .1
    if sleeping:
        d.arc((ex2 - hh * .14, ey2 - hh * .08, ex2 + hh * .14, ey2 + hh * .12), 10, 170, fill=OL, width=max(1, int(ol * .9)))
    else:
        d.ellipse((ex2 - hh * .14, ey2 - hh * .16, ex2 + hh * .14, ey2 + hh * .16), fill=(250, 250, 245), outline=OL, width=max(1, int(ol * .6)))
        d.ellipse((ex2 - hh * .05, ey2 - hh * .07, ex2 + hh * .09, ey2 + hh * .08), fill=OL)
    im = im.resize((Wc // S2, Hc // S2), Image.LANCZOS)
    return im, (int(cx / S2), int(fy / S2))



# ------------------------------------------------------------------ двуногий хищник (тираннозавр) и яйцо
SPECIES.update({
    "trex_baby": dict(name="Малыш тираннозавра", biped=True, hs=1.5, lg=.25, tl=.9, arm=1.5, fuzz=True, teeth=True, color=(214, 146, 70), belly=(246, 222, 168), stripe=(148, 90, 46)),
    "trex_kid": dict(name="Тираннозавр-малыш", biped=True, hs=1.28, lg=.27, tl=.95, arm=1.25, fuzz=True, teeth=True, color=(198, 142, 74), belly=(240, 214, 160), stripe=(138, 90, 50)),
    "trex_teen": dict(name="Подросток", biped=True, hs=1.06, lg=.32, tl=1.0, arm=1.0, fuzz=False, teeth=True, color=(150, 132, 72), belly=(222, 206, 150), stripe=(100, 88, 50)),
    "trex_adult": dict(name="Тираннозавр", biped=True, hs=1.0, lg=.285, tl=1.0, arm=.8, fuzz=False, teeth=True, color=(112, 128, 72), belly=(206, 198, 142), stripe=(70, 84, 48)),
    "trex_shadow": dict(name="Тень", biped=True, hs=1.0, lg=.285, tl=1.0, arm=.8, fuzz=False, teeth=False, color=(18, 14, 20), belly=(18, 14, 20), stripe=(18, 14, 20)),
})
SPEC_KEYS = SPEC_KEYS + ("biped", "hs", "lg", "fuzz", "arm")
ALIASES.update({"тираннозавр": "trex_adult", "рекс": "trex_adult", "t-rex": "trex_adult"})


def _shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def _shapes(d, shapes, col, ol):
    """объединение фигур с общим контуром: сначала все чуть больше цветом контура, потом основная заливка"""
    for ex, c in ((ol, OL), (0, col)):
        for kind, a in shapes:
            if kind == "e":
                d.ellipse((a[0] - ex, a[1] - ex, a[2] + ex, a[3] + ex), fill=c)
            elif kind == "r":
                d.rounded_rectangle((a[0] - ex, a[1] - ex, a[2] + ex, a[3] + ex), a[4] + ex, fill=c)
            elif kind == "p":
                d.polygon(a, fill=c)
                if ex:
                    d.line(list(a) + [a[0]], fill=c, width=int(ex * 2), joint="curve")


def _rot(px, py, ox, oy, ang):
    dx, dy = px - ox, py - oy
    return ox + dx * math.cos(ang) - dy * math.sin(ang), oy + dx * math.sin(ang) + dy * math.cos(ang)


def _head(d, hx, hy, hl, hh, col, ol, jaw=0.0, blink=False, teeth=True, baby=False):
    """голова хищника, смотрит вправо; (hx, hy) — центр черепа; jaw — раскрытие пасти в радианах"""
    belly = _shade(col, 1.18)
    hinge = (hx - hl * .12, hy + hh * .22)
    jp = [(-.14, .06), (.50, .2), (.5, .42), (-.04, .44)]
    jaw_pts = [_rot(hx + a * hl, hy + b * hh, hinge[0], hinge[1], jaw) for a, b in jp]
    if jaw > .05:                                           # внутренность пасти
        tip = (hx + .5 * hl, hy + .2 * hh)
        d.polygon([(hinge[0], hinge[1] - hh * .05), tip, jaw_pts[1], jaw_pts[0]], fill=(122, 36, 46), outline=OL)
        tg = _rot(hx + .3 * hl, hy + .3 * hh, hinge[0], hinge[1], jaw * .8)
        d.ellipse((tg[0] - hl * .12, tg[1] - hh * .06, tg[0] + hl * .12, tg[1] + hh * .06), fill=(232, 110, 120))
    _shapes(d, [("p", jaw_pts)], _shade(col, .92), ol)
    sk = [("e", (hx - hl * .5, hy - hh * .5, hx + hl * .28, hy + hh * .42)), ("r", (hx - hl * .02, hy - hh * .44, hx + hl * .52, hy + hh * .22, hh * .22))]
    _shapes(d, sk, col, ol)
    d.polygon([(hx - hl * .05, hy + hh * .12), (hx + hl * .5, hy + hh * .12), (hx + hl * .5, hy + hh * .22), (hx - hl * .05, hy + hh * .22)], fill=_shade(col, .86))
    if teeth:
        n = 5 if baby else 7
        tw, th_ = hl * (.045 if baby else .04), hh * (.15 if baby else .17)
        for i in range(n):
            x = hx + hl * (.08 + .42 * i / (n - 1))
            d.polygon([(x - tw, hy + hh * .21), (x + tw, hy + hh * .21), (x + tw * .1, hy + hh * .21 + th_)], fill=(252, 250, 240), outline=OL)
        if jaw > .05:
            for i in range(n - 1):
                x0_, y0_ = _rot(hx + hl * (.1 + .38 * i / (n - 2)), hy + hh * .2, hinge[0], hinge[1], jaw)
                d.polygon([(x0_ - tw, y0_), (x0_ + tw, y0_), (x0_ + tw * .1, y0_ - th_ * .9)], fill=(252, 250, 240), outline=OL)
    d.ellipse((hx + hl * .43, hy - hh * .34, hx + hl * .5, hy - hh * .24), fill=OL)                 # ноздря
    er = hh * (.17 if baby else .12)
    ex, ey = hx + hl * .1, hy - hh * .14
    if blink:
        d.arc((ex - er, ey - er * .6, ex + er, ey + er * .8), 200, 340, fill=OL, width=max(2, int(ol * .9)))
    else:
        d.ellipse((ex - er, ey - er * 1.1, ex + er, ey + er * 1.1), fill=(255, 252, 238) if not baby else (255, 255, 250), outline=OL, width=max(1, int(ol * .7)))
        d.ellipse((ex - er * .1, ey - er * .55, ex + er * .85, ey + er * .6), fill=(30, 20, 18))
        d.ellipse((ex + er * .3, ey - er * .45, ex + er * .6, ey - er * .15), fill=(255, 255, 255))
        if not baby:
            d.polygon([(ex - er * 1.3, ey - er * 1.3), (ex + er * 1.2, ey - er * .75), (ex + er * 1.2, ey - er * 1.5), (ex - er * 1.3, ey - er * 1.9)], fill=_shade(col, .6), outline=OL)
        else:
            d.arc((ex - er * 1.1, ey - er * 1.7, ex + er * 1.1, ey - er * .4), 200, 340, fill=OL, width=max(2, int(ol * .7)))


def _TG(sp, act="stand"):
    """опорные точки двуногого хищника в долях size относительно (оси бёдер x, земли y): возвращает словарь"""
    g = lambda k, dv=0: sp.get(k, dv)
    hs, lg, tl = g("hs", 1.0), g("lg", .285), g("tl", 1.0)
    rise = -.03 if act == "roar" else 0.0
    lean = -.015 if act == "roar" else 0.0
    P = (0.0, -.03)
    B = (.11, -.065)
    C = (.205, -.085 + lean)
    N1 = (.265, -.145 + rise)
    N2 = (.30, -.205 + rise * 1.3)
    hl, hh = .2 * hs, .118 * hs
    Hd = (.30 + hl * .25 + .045, -.21 + rise * 1.5 - (hh - .118) * .25)
    T = [(-.10, -.045), (-.2 * tl, -.02), (-.30 * tl, 0.0), (-.40 * tl, .02), (-.47 * tl, .045)]
    return dict(P=P, B=B, C=C, N1=N1, N2=N2, Hd=Hd, hl=hl, hh=hh, T=T, lg=lg)


def draw_theropod(sp, size, phase=0.0, act="stand", blink=False):
    S2 = 2
    s = size * S2
    Wc, Hc = int(s * 1.3), int(s * .84)
    im = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fy = Hc * .94
    hx0 = Wc * .5
    ol = max(2.0, s * .012)
    col, belly = tuple(sp.get("color", (120, 130, 80))), tuple(sp.get("belly", (210, 200, 150)))
    baby = sp.get("hs", 1) > 1.2
    G = _TG(sp, act)
    hy0 = fy - G["lg"] * s
    pt = lambda p: (hx0 + p[0] * s, hy0 + p[1] * s)
    q = phase * 2 * math.pi
    walking = act in ("walk", "run")
    breath = math.sin(q) if act in ("stand", "roar") else 0.0
    bob = (math.sin(q * 2) * .006 * s) if walking else 0.0
    wag = math.sin(q + 1) * (.012 if walking else .005) * s
    k_w = .85 if baby else 1.0                                              # малыш стройнее
    # ---- ноги: дальняя
    l1 = l2 = G["lg"] * .52 * s

    def leg(off, far):
        c = _shade(col, .78 if far else 1.0)
        hip = (hx0 + (-.012 if far else .016) * s, hy0 + .0 * s + bob)
        if walking:
            sw = math.sin(q + off)
            stride = (.07 if act == "walk" else .115) * s
            lift = max(0.0, math.cos(q + off)) * (.055 if act == "walk" else .085) * s
            ank = (hx0 + sw * stride + (.0 if far else .012) * s, fy - .03 * s - lift)
        else:
            ank = (hx0 + (.03 if far else -.012) * s, fy - .03 * s)
        dx, dy = ank[0] - hip[0], ank[1] - hip[1]
        dist = max(1.0, min(math.hypot(dx, dy), l1 + l2 - 2))
        a_ = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
        h_ = math.sqrt(max(0.0, l1 * l1 - a_ * a_))
        ux, uy = dx / max(1e-6, math.hypot(dx, dy)), dy / max(1e-6, math.hypot(dx, dy))
        mx, my = hip[0] + ux * a_, hip[1] + uy * a_
        knee = (mx + uy * h_, my - ux * h_)
        if knee[0] < mx:
            knee = (mx - uy * h_, my + ux * h_)
        ank = (hip[0] + ux * min(math.hypot(dx, dy), l1 + l2 - 2), hip[1] + uy * min(math.hypot(dx, dy), l1 + l2 - 2))
        tw = (.1 if not baby else .082) * s
        _chain(d, [hip, knee, ank], [tw, tw * .62, tw * .42], c, ol)
        tip = (ank[0] + .085 * s, min(fy - .004 * s, ank[1] + .035 * s + (0 if not walking else 0)))
        toe_w = .038 * s
        _chain(d, [(ank[0] - .01 * s, ank[1] + .004 * s), tip], [toe_w, toe_w * .8], c, ol)
        for k_ in (0, 1):
            cx_ = tip[0] - .002 * s + k_ * .004 * s
            d.polygon([(cx_ - .006 * s, tip[1] - .01 * s), (cx_ + .018 * s, tip[1] + .004 * s + k_ * .01 * s), (cx_ - .006 * s, tip[1] + .014 * s + k_ * .008 * s)], fill=(238, 232, 214), outline=OL)
    leg(math.pi, True)
    # ---- тело: хвост → таз → грудь → шея одной цепочкой
    tail = [(hx0 + (p[0]) * s, hy0 + p[1] * s + wag * (i / 4.0) ** 1.5 * (1 if i else 0)) for i, p in enumerate(G["T"])]
    tail.reverse()
    P, B, C, N1, N2 = (pt(G[k]) for k in ("P", "B", "C", "N1", "N2"))
    chain = tail + [P, (B[0], B[1] + bob), (C[0], C[1] + bob), (N1[0], N1[1] + bob), (N2[0], N2[1] + bob)]
    wd = [.012, .026, .05, .082, .122, .172, .212 + .008 * breath, .2 + .012 * breath, .115, .085]
    wd = [w * s * (k_w if 3 <= i <= 7 else 1) for i, w in enumerate(wd)]
    _chain(d, chain, wd, col, ol)
    # брюхо
    for i in range(5, 9):
        a_, b_ = chain[i], chain[i + 1]
        w_ = (wd[i] + wd[i + 1]) / 2 * .5
        d.line([(a_[0], a_[1] + w_ * .62), (b_[0], b_[1] + w_ * .62)], fill=belly, width=int(w_ * 1.05))
    if sp.get("stripe") and not sp.get("fuzz"):
        sc = tuple(sp["stripe"])
        for i in range(3, 9):
            p_ = chain[i]
            d.line((p_[0] - wd[i] * .1, p_[1] - wd[i] * .5, p_[0] + wd[i] * .1, p_[1] - wd[i] * .1), fill=sc, width=int(max(2, ol * 1.6)))
    # пух малыша
    if sp.get("fuzz"):
        rnd = random.Random(4)
        fz = (255, 230, 150)
        for i in range(2, len(chain) - 1):
            a_ = chain[i]
            for j in range(3):
                bx = a_[0] + rnd.uniform(-.5, .5) * wd[i]
                by = a_[1] - wd[i] * .45 + rnd.uniform(-2, 2)
                ln = s * (.013 + rnd.random() * .008)
                ang = -math.pi / 2 - .5 + rnd.uniform(-.25, .25) + math.sin(q + i) * .06
                ex_, ey_ = bx + math.cos(ang) * ln, by + math.sin(ang) * ln
                nx_, ny_ = -math.sin(ang) * ol * 1.6, math.cos(ang) * ol * 1.6
                d.polygon([(bx + nx_, by + ny_), (bx - nx_, by - ny_), (ex_, ey_)], fill=fz)
    # ручки
    am = sp.get("arm", .8)
    ax, ay = C[0] + .035 * s, C[1] + .05 * s + bob
    aw = .02 * s * am
    hand = (ax + .035 * s * am + math.sin(q * 2) * .004 * s, ay + .04 * s * am)
    _chain(d, [(ax, ay), (ax + .02 * s * am, ay + .035 * s * am), hand], [aw * 1.4, aw * 1.1, aw * .9], _shade(col, 1.0), ol)
    for k_ in (0, 1):
        d.line((hand[0], hand[1], hand[0] + .017 * s * am, hand[1] + (.012 + k_ * .01) * s * am), fill=(240, 234, 216), width=int(max(2, aw * .5)))
    leg(0.0, False)
    # голова
    Hd = pt(G["Hd"])
    hl, hh = G["hl"] * s, G["hh"] * s
    jaw = .5 if act == "roar" else (.06 + .03 * math.sin(q * 2) if walking else .02)
    if act == "roar":
        jaw += .08 * math.sin(q * 6)
    _head(d, Hd[0], Hd[1] + bob, hl, hh, col, ol, jaw=jaw, blink=blink, teeth=sp.get("teeth", True), baby=baby)
    if sp.get("fuzz"):
        for j in range(4):
            a_ = (Hd[0] - hl * (.25 - .12 * j), Hd[1] + bob - hh * (.5 - .03 * j))
            ang = -math.pi / 2 - .5 + j * .12
            e_ = (a_[0] + math.cos(ang) * s * .03, a_[1] + math.sin(ang) * s * .03)
            nx_, ny_ = -math.sin(ang) * ol * 1.8, math.cos(ang) * ol * 1.8
            d.polygon([(a_[0] + nx_, a_[1] + ny_), (a_[0] - nx_, a_[1] - ny_), e_], fill=(255, 230, 150))
    im = im.resize((Wc // S2, Hc // S2), Image.LANCZOS)
    return im, (int(hx0 / S2), int(fy / S2))


def part_off(sp, size, part, flip=False, act="stand"):
    """экранное смещение части тела от (оси, земли y): для камеры и стрелок-подписей"""
    if sp.get("biped"):
        G = _TG(sp, act)
        lg = G["lg"]
        hd = G["Hd"]
        m = {"head": (hd[0], -lg + hd[1]), "eye": (hd[0] + G["hl"] * .1, -lg + hd[1] - G["hh"] * .14), "jaw": (hd[0] + G["hl"] * .3, -lg + hd[1] + G["hh"] * .3),
             "body": (G["B"][0], -lg + G["B"][1]), "chest": (G["C"][0], -lg + G["C"][1]), "tail": (G["T"][3][0], -lg + G["T"][3][1]), "foot": (.05, -.02),
             "arm": (G["C"][0] + .06, -lg + G["C"][1] + .09), "leg": (.02, -lg * .5), "teeth": (hd[0] + G["hl"] * .3, -lg + hd[1] + G["hh"] * .22)}
        dx, dy = m.get(part, m["body"])
        dx, dy = dx * size, dy * size
    else:
        hx, hy = head_off(sp, size, False)
        g = lambda k, dv=0: sp.get(k, dv)
        m = {"head": (hx, hy), "eye": (hx, hy), "jaw": (hx, hy), "teeth": (hx, hy), "body": (0, -size * (g("ll", .2) + g("bh", .16) * .4)), "chest": (size * .15, -size * (g("ll", .2) + g("bh", .16) * .4)),
             "tail": (-size * (g("bl", .5) * .5 + g("tl", .3) * .6), -size * (g("ll", .2) + g("bh", .16) * .5)), "foot": (size * .1, -size * .02), "arm": (size * .1, -size * .15), "leg": (size * .1, -size * g("ll", .2) * .5)}
        dx, dy = m.get(part, m["body"])
    return (-dx if flip else dx), dy


def _egg_pts(w, h, n=90):
    out = []
    for i in range(n):
        th = 2 * math.pi * i / n
        out.append((w / 2 * math.sin(th) * (1 - .15 * math.cos(th)), -h / 2 * math.cos(th)))
    return out


_EGG = {}


def _egg_base(size):
    """целое яйцо без трещин: RGBA, центр картинки = центр яйца"""
    v = _EGG.get(size)
    if v:
        return v
    S2 = 2
    h = size * S2
    w = h * .76
    pad = 12
    im = Image.new("RGBA", (int(w) + pad * 2, int(h) + pad * 2), (0, 0, 0, 0))
    ow, oh = im.size
    d = ImageDraw.Draw(im)
    pts = [(ow / 2 + x, oh / 2 + y) for x, y in _egg_pts(w, h)]
    d.polygon(pts, fill=(238, 226, 196))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.polygon([(ow / 2 + x + w * .13, oh / 2 + y + h * .02) for x, y in _egg_pts(w * .96, h * .98)], fill=(176, 148, 112, 150))
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    sh2 = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh2.paste(sh, (0, 0), m)
    inner = Image.new("L", im.size, 0)
    ImageDraw.Draw(inner).polygon([(ow / 2 + x - w * .05, oh / 2 + y - h * .02) for x, y in _egg_pts(w * .9, h * .96)], fill=255)
    sh2.putalpha(Image.fromarray((np.array(sh2.split()[3], dtype=np.float32) * (1 - np.array(inner, dtype=np.float32) / 255)).astype(np.uint8)))
    im.alpha_composite(sh2)
    d = ImageDraw.Draw(im)
    rnd = random.Random(11)
    for i in range(30):
        u, v_ = rnd.uniform(-.38, .38), rnd.uniform(-.42, .42)
        r = rnd.uniform(.012, .03) * h
        if abs(u) * 2 < .8 and (u / .5) ** 2 + (v_ / .5) ** 2 < .9:
            c_ = (150, 112, 74) if rnd.random() < .6 else (190, 160, 114)
            d.ellipse((ow / 2 + u * w - r, oh / 2 + v_ * h - r * .8, ow / 2 + u * w + r, oh / 2 + v_ * h + r * .8), fill=c_)
    d.line(pts + [pts[0]], fill=OL, width=int(h * .018), joint="curve")
    hi = [(ow / 2 - w * .28 + math.cos(a) * w * .06, oh / 2 - h * .22 + math.sin(a) * h * .1) for a in np.linspace(0, 2 * math.pi, 18)]
    d.polygon(hi, fill=(255, 252, 238, 170))
    v = _EGG[size] = im
    if len(_EGG) > 30:
        _EGG.pop(next(iter(_EGG)))
    return v


def _zig(x0, x1, y, amp, n, seed=3):
    rnd = random.Random(seed)
    return [(x0 + (x1 - x0) * i / n, y + (amp if i % 2 else -amp) * (0.5 + rnd.random() * .8)) for i in range(n + 1)]


def draw_egg(size, p=0.0, t=0.0, hatched=False, baby_sp=None, blink=False):
    """яйцо высотой size. p: 0 цело, .15–.55 трещины растут, .55–1 крышка слетает и выглядывает малыш; hatched — пустая нижняя половина.
    Возвращает (RGBA, (x центра, y низа))"""
    S2 = 2
    base = _egg_base(size)
    ow, oh = base.size
    h = size * S2
    w = h * .76
    wob = 0.0
    if not hatched and p < .55:
        amp = min(1.0, p * 2.5) * .06
        wob = math.sin(t * 17) * amp * max(0.0, math.sin(t * 2.3)) * 1.0
    pad = int(h * .75)
    Wc, Hc = ow + pad * 2, oh + pad * 2
    out = Image.new("RGBA", (Wc, Hc), (0, 0, 0, 0))
    cx, cy = Wc / 2, Hc / 2 + pad * .3
    cut_y = oh * (.5 - .17)
    zig = _zig(-10, ow + 10, cut_y, h * .028, 12)
    if hatched or p >= .5:
        lowm = Image.new("L", base.size, 0)
        ImageDraw.Draw(lowm).polygon(zig + [(ow + 10, oh + 10), (-10, oh + 10)], fill=255)
        upm = Image.new("L", base.size, 0)
        ImageDraw.Draw(upm).polygon([(-10, -10), (ow + 10, -10)] + list(reversed(zig)), fill=255)
        low = Image.new("RGBA", base.size, (0, 0, 0, 0))
        low.paste(base, (0, 0), lowm)
        ImageDraw.Draw(low).line(zig, fill=OL, width=int(h * .016), joint="curve")
        up = Image.new("RGBA", base.size, (0, 0, 0, 0))
        up.paste(base, (0, 0), upm)
        ImageDraw.Draw(up).line(zig, fill=OL, width=int(h * .016), joint="curve")
        # внутренность
        o = Image.new("RGBA", base.size, (0, 0, 0, 0))
        od = ImageDraw.Draw(o)
        od.ellipse((ow / 2 - w * .44, cut_y - h * .05, ow / 2 + w * .44, cut_y + h * .07), fill=(70, 44, 34, 255), outline=OL, width=int(h * .012))
        out.alpha_composite(o, (int(cx - ow / 2), int(cy - oh / 2)))
        # малыш выглядывает
        if baby_sp is not None and not hatched:
            u = max(0.0, min(1.0, (p - .58) / .36))
            u = u * u * (3 - 2 * u)
            hd = Image.new("RGBA", (int(h * 1.0), int(h * 1.3)), (0, 0, 0, 0))
            hdd = ImageDraw.Draw(hd)
            hl_, hh_ = h * .5, h * .34
            _shapes(hdd, [("e", (hd.width * .5 - h * .2, hd.height * .55, hd.width * .5 + h * .12, hd.height * 1.0 + h * .3))], tuple(baby_sp["color"]), max(2.0, h * .012))
            _head(hdd, hd.width * .5, hd.height * .45, hl_, hh_, tuple(baby_sp["color"]), max(2.0, h * .012), jaw=.12 + .18 * max(0, math.sin(t * 7)) * (u > .8), blink=blink, teeth=True, baby=True)
            if u > .05:
                rise = h * (.0 + .3 * u)
                wob_x = math.sin(t * 5) * h * .008
                head_cy = cy - oh / 2 + cut_y + h * .06 - rise
                out.alpha_composite(hd, (int(cx - hd.width * .5 + wob_x), int(head_cy - hd.height * .45)))
        out.alpha_composite(low, (int(cx - ow / 2), int(cy - oh / 2)))
        if not hatched:
            k = max(0.0, (p - .5) / .5)
            k = k * k * (3 - 2 * k)
            ang = 38 * k
            P_ = int(h * .6)
            padd = Image.new("RGBA", (ow + 2 * P_, oh + 2 * P_), (0, 0, 0, 0))
            padd.alpha_composite(up, (P_, P_))
            capw = padd.rotate(ang, resample=Image.BICUBIC, center=(P_ + ow * .15, P_ + cut_y))
            out.alpha_composite(capw, (int(cx - ow / 2 - P_ - k * w * .75), int(cy - oh / 2 - P_ - k * h * .12)))
    else:
        egg = base.copy()
        if p > .08:
            ed = ImageDraw.Draw(egg)
            rnd = random.Random(5)
            paths = []
            x, y = ow / 2 + w * .05, oh / 2 - h * .46
            main = [(x, y)]
            for i in range(9):
                x += rnd.uniform(-w * .09, w * .09)
                y += h * .06 + rnd.uniform(0, h * .02)
                main.append((x, y))
            paths.append((main, 0.0))
            for bi in (2, 4, 6):
                bx, by = main[bi]
                br = [(bx, by)]
                dr = rnd.choice([-1, 1])
                for j in range(4):
                    bx += dr * w * rnd.uniform(.04, .09)
                    by += h * rnd.uniform(.015, .035)
                    br.append((bx, by))
                paths.append((br, .12 * bi / 6))
            um = min(1.0, p / .5 * 1.6)
            for n_, (pts, delay) in enumerate(paths):
                if n_ == 0:
                    u = um
                else:
                    u = max(0.0, min(1.0, (um - (3 * n_ - 1) / 9.0) * 4))
                m_ = max(2, int(len(pts) * u)) if u > .02 else 0
                seg = pts[:m_]
                if len(seg) >= 2:
                    ed.line(seg, fill=OL, width=int(h * .022), joint="curve")
                    ed.line(seg, fill=(252, 246, 228), width=max(1, int(h * .007)), joint="curve")
        if wob:
            egg = egg.rotate(math.degrees(wob), resample=Image.BICUBIC, center=(ow / 2, oh * .92))
        out.alpha_composite(egg, (int(cx - ow / 2), int(cy - oh / 2)))
    bb = out.getbbox()
    bottom = int(cy + oh / 2 - 12)
    im = out.resize((Wc // S2, Hc // S2), Image.LANCZOS)
    return im, (int(cx / S2), int(bottom / S2))


_SC = {}
_SCB = [0]


def sprite(sp, size, phase, act, flip):
    key = (json.dumps({k: sp[k] for k in sp if k in SPEC_KEYS}, sort_keys=True, default=list), int(size), round(phase * 12) % 12 if act in ("walk", "run") else round(phase * 4) % 4, act, flip)
    v = _SC.get(key)
    if v is None:
        if len(_SC) > 120 or _SCB[0] > 3.0e8:
            _SC.clear()
            _SCB[0] = 0
        ph = (key[2] / (12 if act in ("walk", "run") else 4))
        im, c = draw_animal(sp, int(size), ph, act)
        if flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
            c = (im.width - c[0], c[1])
        v = _SC[key] = (im, c)
        _SCB[0] += im.width * im.height * 4
    return v


def clean_spec(d, name="Зверь"):
    """данные нового животного от ИИ или из файла: только известные поля, числа в допустимых пределах"""
    base = dict(SPECIES["generic"])
    out = {"name": str(d.get("name", name))[:24]}
    rng = dict(bl=(.3, .7), bh=(.08, .34), ll=(.05, .42), th=(.03, .11), nl=(.02, .2), hl=(.1, .28), hh=(.06, .22), sn=(.03, .18), eh=(.02, .12), tl=(.05, .6), tt=(.02, .09), tail_up=(-.2, .9))
    for k, (a, b) in rng.items():
        try:
            out[k] = max(a, min(b, float(d.get(k, base.get(k, a)))))
        except Exception:
            out[k] = base.get(k, a)
    for k in ("color", "belly", "stripe", "spots"):
        v = d.get(k)
        try:
            v = tuple(max(0, min(255, int(c))) for c in v)
            assert len(v) == 3
            out[k] = v
        except Exception:
            if k in ("color", "belly"):
                out[k] = base[k]
    out["ears"] = d.get("ears") if d.get("ears") in ("point", "round", "none") else "round"
    for k in ("sail", "hooves", "teeth", "sprawl", "mane"):
        out[k] = bool(d.get(k, False))
    return out


def find_species(text):
    t = (text or "").lower()
    for k in SPECIES:
        if k in t:
            return k
    for k, v in ALIASES.items():
        if k in t:
            return v
    return None


# ------------------------------------------------------------------ фоны
def _grad(h, c1, c2):
    a = np.linspace(0, 1, h)[:, None, None]
    return Image.fromarray((np.array(c1)[None, None, :] * (1 - a) + np.array(c2)[None, None, :] * a).repeat(W, 1).astype(np.uint8)).convert("RGB")


_BG = {}


def make_bg(view, pal, seed=1, burrow=None):
    key = (view, pal, seed, json.dumps(burrow))
    if key in _BG:
        return _BG[key]
    sk1, sk2, g1, g2, g3, tint = PALETTES.get(pal, PALETTES["hot"])
    rnd = random.Random(seed)
    if view == "dark":
        im = Image.new("RGB", (W, H), (6, 6, 8))
        _BG[key] = im
        return im
    hz = int(H * (.22 if view == "cutaway" else .6))
    im = _grad(hz + 6, sk1, sk2)
    full = Image.new("RGB", (W, H), g2)
    full.paste(im, (0, 0))
    d = ImageDraw.Draw(full)
    # дальний план: плато и скалы
    if view == "surface":
        for i in range(4):
            x = rnd.randint(-40, W - 160)
            w = rnd.randint(200, 340)
            h = rnd.randint(60, 150)
            c = tuple(max(0, int(v * (.9 - .08 * i))) for v in g1)
            d.polygon([(x, hz), (x + w * .15, hz - h), (x + w * .85, hz - h), (x + w, hz)], fill=c, outline=OL)
            d.line((x + w * .15, hz - h, x + w * .85, hz - h), fill=tuple(min(255, v + 30) for v in c), width=5)
        if pal in ("forest", "savanna"):
            for i in range(7):
                x = rnd.randint(0, W)
                d.rectangle((x - 6, hz - 90, x + 6, hz), fill=(96, 70, 50), outline=OL)
                d.ellipse((x - 55, hz - 200, x + 55, hz - 60), fill=(90, 140, 74), outline=OL, width=3)
    # земля
    gt = hz if view == "cutaway" else hz
    d.rectangle((0, gt, W, H), fill=g2)
    d.rectangle((0, gt, W, gt + 34), fill=g1)
    d.line((0, gt, W, gt), fill=OL, width=5)
    # слои и камни
    for i in range(1, 6):
        y = gt + 34 + i * (H - gt) / 6.5
        c = tuple(max(0, int(v * (1 - .07 * i))) for v in g2)
        d.rectangle((0, y, W, H), fill=c)
    for i in range(46 if view == "cutaway" else 18):
        x, y = rnd.randint(0, W), rnd.randint(gt + 50, H)
        r = rnd.randint(4, 12)
        d.ellipse((x - r, y - r * .7, x + r, y + r * .7), fill=tuple(max(0, v - 28) for v in g3), outline=None)
    for i in range(14):                               # корни
        x = rnd.randint(0, W)
        pts = [(x, gt + 10)]
        for j in range(1, 6):
            pts.append((pts[-1][0] + rnd.randint(-18, 18), pts[-1][1] + rnd.randint(14, 40)))
        d.line(pts, fill=tuple(max(0, v - 50) for v in g3), width=3)
    if burrow:
        bx, by_, bw = burrow.get("x", .75) * W, burrow.get("y", .75) * H, burrow.get("w", 190)
        d.line([(bx + bw * .55, gt - 6), (bx + bw * .55, by_ - bw * .15), (bx + bw * .3, by_ - bw * .05)], fill=(40, 26, 24), width=int(bw * .15), joint="curve")
        d.ellipse((bx - bw * .62, by_ - bw * .42, bx + bw * .62, by_ + bw * .42), fill=(46, 30, 26), outline=OL, width=4)
    if tint:
        ov = Image.new("RGB", (W, H), tint[:3])
        full = Image.blend(full, ov, tint[3] / 255)
    _BG[key] = full
    return full


def _vignette(im, k=.35):
    vg = Image.new("L", im.size, 255)
    ImageDraw.Draw(vg).ellipse((-W * .25, -H * .1, W * 1.25, H * 1.1), fill=255)
    return im


# ------------------------------------------------------------------ HUD
def _txt_img(text, size, fill, stroke=7):
    f = F.font(size)
    d0 = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    w = int(d0.textlength(text, font=f)) + stroke * 4
    im = Image.new("RGBA", (w, size * 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((stroke * 2, size * .3), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=(10, 8, 8))
    return im.crop(im.getbbox()) if im.getbbox() else im


def hud_year(img, value, unit, t, frm=None):
    """плашка «250 000 000 / ЛЕТ НАЗАД»; первые ~1 с цифры «крутятся» и по одной встают на место"""
    d = ImageDraw.Draw(img, "RGBA")
    f = F.font(54)
    shown = value
    if frm and t < 1.1:
        lock = int(len(value) * min(1, t / .9))
        rnd = random.Random(int(t * 24))
        shown = "".join(c if (i < lock or not c.isdigit()) else str(rnd.randint(0, 9)) for i, c in enumerate(value))
    pop = F.ease(t / .25)
    w = max(d.textlength(shown, font=f), d.textlength(unit, font=F.font(26))) + 70
    cx, y = W // 2, 70
    h = 132
    x0, x1 = cx - w / 2 * pop, cx + w / 2 * pop
    d.rounded_rectangle((x0 + 5, y + 6, x1 + 5, y + h + 6), 14, fill=(0, 0, 0, 90))
    d.rounded_rectangle((x0, y, x1, y + h), 14, fill=(250, 246, 238, 255), outline=OL, width=5)
    if pop > .9:
        red = (196, 52, 44) if (frm and t < 1.1) else (176, 40, 36)
        d.text((cx - d.textlength(shown, font=f) / 2, y + 12), shown, font=f, fill=red)
        d.text((cx - d.textlength(unit, font=F.font(26)) / 2, y + 86), unit, font=F.font(26), fill=(50, 40, 40))


def hud_tag(img, title, sub, t, y=70):
    d = ImageDraw.Draw(img, "RGBA")
    pop = F.ease(t / .25)
    size = 44 if len(title) <= 14 else (36 if len(title) <= 20 else 30)
    f = F.font(size)
    w = d.textlength(title, font=f) + 60
    cx = W // 2
    x0, x1 = cx - w / 2 * pop, cx + w / 2 * pop
    d.rounded_rectangle((x0 + 4, y + 5, x1 + 4, y + 70), 12, fill=(0, 0, 0, 90))
    d.rounded_rectangle((x0, y, x1, y + 66), 12, fill=(250, 246, 238, 255), outline=OL, width=4)
    if pop > .9:
        d.text((cx - d.textlength(title, font=f) / 2, y + 66 / 2 - size * .62), title, font=f, fill=(40, 34, 34))
        if sub:
            f2 = F.font(20 if len(sub) < 26 else 16)
            w2 = d.textlength(sub, font=f2) + 36
            d.rounded_rectangle((cx - w2 / 2, y + 76, cx + w2 / 2, y + 110), 9, fill=(250, 246, 238, 255), outline=OL, width=3)
            d.text((cx - d.textlength(sub, font=f2) / 2, y + 82), sub, font=f2, fill=(50, 40, 40))


def hud_word(img, word, t, key=False, y=.76):
    pop = 1.0 + .18 * max(0, 1 - t / .12)
    size = 92 if len(word) <= 8 else (76 if len(word) <= 12 else (60 if len(word) <= 16 else 46))
    wi = _txt_img(word.upper(), size, (255, 214, 40) if key else (255, 255, 255))
    if pop > 1.01:
        wi = wi.resize((int(wi.width * pop), int(wi.height * pop)), Image.LANCZOS)
    if wi.width > W - 30:
        k = (W - 30) / wi.width
        wi = wi.resize((int(wi.width * k), int(wi.height * k)), Image.LANCZOS)
    img.alpha_composite(wi, (int((W - wi.width) / 2), int(H * y - wi.height / 2)))


def p_sun(d, x, y, r=34):
    d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 244, 190), outline=OL, width=4)


def p_thermo(d, x, y, level, hot=True):
    d.rounded_rectangle((x - 9, y, x + 9, y + 150), 9, fill=(250, 246, 238), outline=OL, width=4)
    d.ellipse((x - 20, y + 130, x + 20, y + 172), fill=(220, 60, 50) if hot else (80, 140, 220), outline=OL, width=4)
    top = y + 150 - 140 * level
    d.rectangle((x - 5, top, x + 5, y + 150), fill=(220, 60, 50) if hot else (80, 140, 220))


def p_rain(img, t, n=90):
    d = ImageDraw.Draw(img, "RGBA")
    rnd = random.Random(5)
    for i in range(n):
        x = rnd.uniform(0, W)
        y = (rnd.uniform(0, H) + t * 900) % H
        d.line((x, y, x - 8, y + 34), fill=(210, 220, 240, 150), width=2)


def p_zzz(img, x, y, t):
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(3):
        u = ((t * .6 + i / 3) % 1)
        d.text((x + u * 30, y - u * 90), "z", font=F.font(30 + i * 8), fill=(250, 250, 250, int(255 * (1 - u))), stroke_width=3, stroke_fill=(20, 14, 14, int(255 * (1 - u))))


def p_dash(img, box, t):
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0, x1, y1 = box
    on = 18
    for x in range(int(x0 + (t * 40) % (2 * on)), int(x1), 2 * on):
        d.line((x, y0, min(x + on, x1), y0), fill=(255, 255, 255, 230), width=5)
        d.line((x, y1, min(x + on, x1), y1), fill=(255, 255, 255, 230), width=5)
    for y in range(int(y0), int(y1), 2 * on):
        d.line((x0, y, x0, min(y + on, y1)), fill=(255, 255, 255, 230), width=5)
        d.line((x1, y, x1, min(y + on, y1)), fill=(255, 255, 255, 230), width=5)



# ------------------------------------------------------------------ новые навыки кадра: стрелки-подписи, возраст, шкала времени, REC, опасность, зерно, виньетка, следы, пыль, тень, гнездо
def _ru_plural(n, a, b, c):
    n = abs(int(n)) % 100
    if 11 <= n <= 19:
        return c
    n %= 10
    return a if n == 1 else (b if 2 <= n <= 4 else c)


def hud_arrow(img, ax, ay, text, t, side=1, dx=190, dy=-170, ylim=(300, 800)):
    """подпись со стрелкой к части тела, «выскакивает»: (ax, ay) — куда указывает"""
    k = F.ease(t / .22)
    if k <= 0.02:
        return
    d = ImageDraw.Draw(img, "RGBA")
    size = 34 if len(text) <= 14 else (28 if len(text) <= 20 else 24)
    f = F.font(size)
    cw = d.textlength(text, font=f) + 44
    ch = size + 30
    lx = ax + side * dx
    ly = ay + dy
    lx = max(cw / 2 + 18, min(W - cw / 2 - 18, lx))
    ly = max(ylim[0], min(ylim[1], ly))
    # линия от края плашки к точке
    ex = lx + (-cw / 2 if ax < lx else cw / 2) * .85
    ey = ly + (ch / 2 if ay > ly else -ch / 2)
    sx_, sy_ = ex + (ax - ex) * k, ey + (ay - ey) * k
    d.line((ex, ey, sx_, sy_), fill=OL + (255,), width=11)
    d.line((ex, ey, sx_, sy_), fill=(255, 255, 255, 255), width=5)
    ang = math.atan2(sy_ - ey, sx_ - ex)
    if k > .6:
        hx, hy = sx_, sy_
        pts = [(hx, hy), (hx - 26 * math.cos(ang - .45), hy - 26 * math.sin(ang - .45)), (hx - 26 * math.cos(ang + .45), hy - 26 * math.sin(ang + .45))]
        d.polygon(pts, fill=(255, 255, 255, 255), outline=OL + (255,))
    pop = 1.0 + .2 * max(0, 1 - t / .14)
    w2, h2 = cw * k * pop, ch * k * pop
    d.rounded_rectangle((lx - w2 / 2 + 4, ly - h2 / 2 + 5, lx + w2 / 2 + 4, ly + h2 / 2 + 5), 12, fill=(0, 0, 0, 90))
    d.rounded_rectangle((lx - w2 / 2, ly - h2 / 2, lx + w2 / 2, ly + h2 / 2), 12, fill=(255, 250, 238, 255), outline=OL + (255,), width=4)
    if k > .45:
        d.text((lx - d.textlength(text, font=f) / 2, ly - size * .62), text, font=f, fill=(176, 40, 36, 255))


def hud_burst(img, text, cx, cy, t, size=70, fill=(255, 214, 40), tcol=(200, 30, 30)):
    """комикс-взрыв со словом («ПИИИ!», «РРРР!»): выскакивает и дрожит"""
    f = F.font(size)
    d0 = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    tw = d0.textlength(text, font=f)
    R = max(tw * .62 + 30, size * 1.7)
    pop = 1.0 + .35 * max(0, 1 - t / .16)
    S = int(R * 2.4)
    lay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lay)
    n = 14
    pts = []
    for i in range(n * 2):
        a = math.pi * i / n + .1
        r = R * (1.0 if i % 2 == 0 else .72)
        pts.append((S / 2 + math.cos(a) * r, S / 2 + math.sin(a) * r * .82))
    ld.polygon(pts, fill=fill + (255,), outline=OL + (255,), width=6)
    ld.text((S / 2 - tw / 2, S / 2 - size * .62), text, font=f, fill=tcol + (255,), stroke_width=4, stroke_fill=(255, 255, 255, 255))
    lay = lay.rotate(-8 + 3 * math.sin(t * 14), resample=Image.BICUBIC)
    if abs(pop - 1) > .01:
        lay = lay.resize((int(S * pop), int(S * pop)), Image.BICUBIC)
    fade = min(1.0, max(0.0, 1 - max(0, t - 1.1) / .3))
    if fade < 1:
        a_ = lay.split()[3].point(lambda v: int(v * fade))
        lay.putalpha(a_)
    img.alpha_composite(lay, (int(cx - lay.width / 2), int(cy - lay.height / 2)))


def hud_age(img, v0, v1, unit, t, dur, y=196):
    """плашка «ВОЗРАСТ 14 ЛЕТ»: число плавно растёт"""
    d = ImageDraw.Draw(img, "RGBA")
    u = F.ease(min(1.0, t / max(.1, dur * .85)))
    v = v0 + (v1 - v0) * u
    n = int(round(v))
    if unit == "days":
        val = "%d %s" % (n, _ru_plural(n, "ДЕНЬ", "ДНЯ", "ДНЕЙ"))
    elif unit == "months":
        val = "%d %s" % (n, _ru_plural(n, "МЕСЯЦ", "МЕСЯЦА", "МЕСЯЦЕВ"))
    else:
        val = "%d %s" % (n, _ru_plural(n, "ГОД", "ГОДА", "ЛЕТ"))
    pop = F.ease(t / .25)
    f1, f2 = F.font(38), F.font(20)
    w = max(d.textlength(val, font=f1), d.textlength("ВОЗРАСТ", font=f2)) + 56
    cx = W // 2
    x0, x1 = cx - w / 2 * pop, cx + w / 2 * pop
    d.rounded_rectangle((x0 + 4, y + 5, x1 + 4, y + 78 + 5), 12, fill=(0, 0, 0, 90))
    d.rounded_rectangle((x0, y, x1, y + 78), 12, fill=(250, 246, 238, 255), outline=OL, width=4)
    if pop > .9:
        d.text((cx - d.textlength("ВОЗРАСТ", font=f2) / 2, y + 7), "ВОЗРАСТ", font=f2, fill=(90, 76, 70))
        d.text((cx - d.textlength(val, font=f1) / 2, y + 30), val, font=f1, fill=(176, 40, 36))


def hud_timeline(img, tl, t, dur, y=440):
    """шкала жизни: полоска с отметками и бегунком"""
    d = ImageDraw.Draw(img, "RGBA")
    pop = F.ease(t / .3)
    if pop <= .02:
        return
    x0, x1 = 70, W - 70
    pos = tl.get("pos", [0, 1])
    u = pos[0] + (pos[1] - pos[0]) * F.ease(min(1.0, t / max(.1, dur * .85)))
    d.rounded_rectangle((x0 - 18, y - 46, x1 + 18, y + 54), 16, fill=(10, 14, 30, int(170 * pop)))
    d.line((x0, y, x0 + (x1 - x0) * pop, y), fill=(230, 236, 250, 255), width=6)
    f = F.font(20)
    for m, lab in tl.get("marks", []):
        xm = x0 + (x1 - x0) * m
        d.line((xm, y - 12, xm, y + 12), fill=(230, 236, 250, 255), width=4)
        d.text((xm - d.textlength(lab, font=f) / 2, y + 18), lab, font=f, fill=(230, 236, 250, 255))
    xp = x0 + (x1 - x0) * u
    for r, a in ((22, 60), (15, 120)):
        d.ellipse((xp - r, y - r, xp + r, y + r), fill=(255, 200, 40, a))
    d.ellipse((xp - 9, y - 9, xp + 9, y + 9), fill=(255, 214, 40, 255), outline=OL, width=3)


def hud_rec(img, t, t0=0):
    """рамка «объектива»: уголки, мигающая красная точка REC и таймкод"""
    d = ImageDraw.Draw(img, "RGBA")
    m, L = 26, 54
    for (x, y, sx, sy) in ((m, m, 1, 1), (W - m, m, -1, 1), (m, H - m, 1, -1), (W - m, H - m, -1, -1)):
        d.line((x, y, x + sx * L, y), fill=(255, 255, 255, 235), width=5)
        d.line((x, y, x, y + sy * L), fill=(255, 255, 255, 235), width=5)
    if int(t * 2) % 2 == 0:
        d.ellipse((46, 44, 66, 64), fill=(230, 30, 30, 255))
    f = F.font(24)
    sec = int(t + t0)
    d.text((76, 40), "REC  00:%02d:%02d" % (sec // 60 % 60, sec % 60), font=f, fill=(255, 255, 255, 240), stroke_width=2, stroke_fill=(0, 0, 0, 200))


_VG = {}


def _mask(kind):
    m = _VG.get(kind)
    if m is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        u = np.clip((r - .55) / .85, 0, 1)
        u = u * u * (3 - 2 * u)
        m = _VG[kind] = u.astype(np.float32)[..., None]
    return m


_GR = []


def _grain(i):
    if not _GR:
        rng = np.random.default_rng(7)
        for _ in range(6):
            _GR.append(rng.normal(0, 5.0, (H, W, 1)).astype(np.float32))
    return _GR[i % 6]


def _post(img, s, t, fi, look):
    """финиш: цветокоррекция настроения, виньетка, красная рамка опасности, зерно"""
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    gr = s.get("grade")
    if gr:
        tint, k = {"warm": ((255, 160, 70), .10), "cool": ((70, 110, 210), .16), "red": ((220, 40, 40), .12), "gold": ((255, 210, 90), .08)}.get(gr, ((255, 255, 255), 0))
        a = a * (1 - k) + np.array(tint, dtype=np.float32) * k
    vk = look.get("vignette", .38)
    if vk:
        a = a * (1 - vk * _mask("v"))
    dg = s.get("danger")
    if dg:
        on = True
        if isinstance(dg, (list, tuple)):
            on = dg[0] <= t < dg[1]
        if on:
            pul = .45 + .35 * math.sin(t * 9)
            m = _mask("v")
            a = a * (1 - m * pul * .55) + np.array((235, 30, 30), dtype=np.float32) * m * pul * .55
    gk = look.get("grain", 1.0)
    if gk:
        a = a + _grain(fi) * gk
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def p_motes(img, t, n=26, seed=2):
    """светящиеся пылинки/пыльца в воздухе"""
    d = ImageDraw.Draw(img, "RGBA")
    rnd = random.Random(seed)
    for i in range(n):
        x0, y0 = rnd.uniform(0, W), rnd.uniform(H * .2, H * .9)
        sp_ = rnd.uniform(8, 26)
        x = (x0 + math.sin(t * .6 + i) * 22 + t * sp_) % W
        y = y0 - (t * sp_ * .6) % (H * .7) + math.cos(t * .5 + i) * 10
        r = rnd.uniform(2, 4.5)
        a = int(120 + 90 * math.sin(t * 2 + i))
        d.ellipse((x - r * 2, y - r * 2, x + r * 2, y + r * 2), fill=(255, 236, 170, max(0, a // 4)))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 244, 200, max(0, a)))


def _paw(d, x, y, r, a):
    c = (86, 58, 42, a)
    d.ellipse((x - r * .6, y - r * .3, x + r * .6, y + r * .5), fill=c)
    for k_ in (-1, 0, 1):
        d.polygon([(x + k_ * r * .75 - r * .22, y - r * .1), (x + k_ * r * .75 + r * .22, y - r * .1), (x + k_ * r * 1.0, y - r * 1.15)], fill=c)


def p_prints(img, a, t, toS, dur_, step=.5, z=1.0):
    """следы лап по земле: появляются там, где прошёл зверь"""
    if abs(a["x1"] - a["x0"]) < .02:
        return
    d = ImageDraw.Draw(img, "RGBA")
    n = int(t / step)
    for k_ in range(max(0, n - 14), n + 1):
        tk = k_ * step
        stt = _actor_state(a, tk, dur_)
        if not stt or stt[1] not in ("walk", "run"):
            continue
        age = t - tk
        al = int(120 * max(0, 1 - age / 6))
        px_, py_ = toS(stt[0] * W - a["size"] * .02, a["y"] * H + (10 if k_ % 2 else -2))
        _paw(d, px_, py_, a["size"] * .05 * z, al)


def p_dust(img, a, t, toS, z, dur_, speed=0.0, step=.3, life=.75):
    """пыль из-под лап: клубы остаются позади и тают"""
    d = ImageDraw.Draw(img, "RGBA")
    n = int(t / step)
    for k_ in range(max(0, n - 4), n + 1):
        tk = k_ * step
        age = t - tk
        if age < 0 or age > life:
            continue
        stt = _actor_state(a, tk, dur_)
        if not stt or stt[1] not in ("walk", "run"):
            continue
        rnd = random.Random(k_ * 7 + 1)
        u = age / life
        for j in range(4):
            wx = stt[0] * W - a["size"] * (.02 + .02 * j) - speed * age
            wy = a["y"] * H - u * a["size"] * .1 * (.5 + j * .3) + rnd.uniform(-4, 4)
            px_, py_ = toS(wx, wy)
            r = a["size"] * z * (.02 + .045 * u) * (1 + j * .25)
            d.ellipse((px_ - r, py_ - r * .8, px_ + r, py_ + r * .8), fill=(214, 184, 140, int(150 * (1 - u))))


def p_nest(img, cfg, s, t, toS, z, ta, k, dur):
    """гнездо с яйцами: рисуется в два слоя (задняя куча, яйца, передний край из веток)"""
    ns = s.get("nest")
    if not ns:
        return None
    nx, ny = toS(ns["x"] * W, ns["y"] * H)
    d = ImageDraw.Draw(img, "RGBA")
    rw, rh = 330 * z * ns.get("w", 1.0), 70 * z * ns.get("w", 1.0)
    d.ellipse((nx - rw, ny - rh * .9, nx + rw, ny + rh * 1.1), fill=(92, 62, 42, 255), outline=OL, width=max(2, int(4 * z)))
    hero_pos = None
    for e in sorted(ns["eggs"], key=lambda q: q.get("dy", 0)):
        ex, ey = nx + e.get("dx", 0) * W * z, ny + (e.get("dy", 0) - .01) * H * z
        size = e["size"] * z
        if e.get("state") == "hatched":
            im, (cx_, by_) = draw_egg(max(40, int(size)), hatched=True)
        else:
            p = e.get("p", 0.0)
            pk = e.get("pk")
            if pk:
                tt_ = ta / max(.1, dur) * s["dur"]
                p = pk[-1][1]
                for (ta_, pa), (tb_, pb) in zip(pk, pk[1:]):
                    if ta_ <= tt_ <= tb_:
                        p = pa + (pb - pa) * F.ease((tt_ - ta_) / max(1e-6, tb_ - ta_))
                        break
                else:
                    if tt_ < pk[0][0]:
                        p = pk[0][1]
            blink = (ta % 2.6) < .13
            im, (cx_, by_) = draw_egg(max(40, int(round(size / 20.0) * 20)), p, ta + e.get("dx", 0) * 9, baby_sp=SPECIES["trex_baby"], blink=blink)
            if e.get("hero"):
                hero_pos = (ex, ey, size, p)
        sh_w, sh_h = int(size * .7), int(size * .12)
        shw = Image.new("RGBA", (max(8, sh_w), max(4, sh_h)), (0, 0, 0, 0))
        ImageDraw.Draw(shw).ellipse((0, 0, shw.width - 1, shw.height - 1), fill=(0, 0, 0, 70))
        img.alpha_composite(shw, (int(ex - shw.width / 2), int(ey - shw.height / 2)))
        img.alpha_composite(im, (int(ex - cx_), int(ey - by_)))
    # передний край: ветки и листья
    d = ImageDraw.Draw(img, "RGBA")
    d.pieslice((nx - rw, ny - rh * .9, nx + rw, ny + rh * 1.1), 0, 180, fill=(126, 90, 58, 255), outline=OL, width=max(2, int(4 * z)))
    rnd = random.Random(8)
    for i in range(34):
        ang = rnd.uniform(.05, math.pi - .05)
        r0 = rnd.uniform(.55, 1.0)
        x = nx + math.cos(ang) * rw * r0
        y = ny + rh * .1 + math.sin(ang) * rh * r0 * .95
        ln = rnd.uniform(40, 110) * z
        a2 = rnd.uniform(-.35, .35)
        d.line((x, y, x + math.cos(a2) * ln, y + math.sin(a2) * ln * .35), fill=(70, 46, 32, 255), width=max(3, int(8 * z)))
        d.line((x, y, x + math.cos(a2) * ln, y + math.sin(a2) * ln * .35), fill=(150, 108, 70, 255), width=max(2, int(5 * z)))
    for i in range(10):
        x = nx + rnd.uniform(-rw * .9, rw * .9)
        y = ny + rh * (.25 + rnd.random() * .7)
        d.ellipse((x - 22 * z, y - 9 * z, x + 22 * z, y + 9 * z), fill=(104, 144, 74, 255), outline=OL, width=max(2, int(3 * z)))
    return hero_pos


# ------------------------------------------------------------------ звуки (синтез, без внешних файлов)
_SX = {}


def _lp(x, n):
    return np.convolve(x, np.ones(n) / n, "same")


def sx(tag):
    """короткие звуки: heart, tick, ding, boom, riser, crack, squeak, roar, thud, rumble"""
    if tag in _SX:
        return _SX[tag]
    SR = F.SR
    r = np.random.default_rng(abs(sum(ord(c) * (i + 3) for i, c in enumerate(tag))))
    ev = lambda n, dec: np.exp(-np.arange(n) / SR * dec)
    if tag == "heart":
        n = int(.55 * SR)
        t = np.arange(n) / SR
        a = np.zeros(n, dtype=np.float32)
        for t0, g in ((0.0, 1.0), (.2, .7)):
            i0 = int(t0 * SR)
            m = n - i0
            tt = np.arange(m) / SR
            a[i0:] += (np.sin(2 * np.pi * (58 - 18 * tt * 6) * tt) * np.exp(-tt * 26) * g).astype(np.float32)
    elif tag == "tick":
        n = int(.03 * SR)
        a = (r.standard_normal(n) * ev(n, 160) * .5 + np.sin(2 * np.pi * 1900 * np.arange(n) / SR) * ev(n, 200) * .5)
    elif tag == "ding":
        n = int(.6 * SR)
        t = np.arange(n) / SR
        a = (np.sin(2 * np.pi * 1318 * t) + .35 * np.sin(2 * np.pi * 2637 * t) + .12 * np.sin(2 * np.pi * 3951 * t)) * ev(n, 6.5) * .5
    elif tag == "boom":
        n = int(1.1 * SR)
        t = np.arange(n) / SR
        f = 34 + 70 * np.exp(-t * 9)
        a = np.sin(2 * np.pi * np.cumsum(f) / SR) * ev(n, 3.2) * 1.0 + _lp(r.standard_normal(n), 40) * ev(n, 9) * 2.2
    elif tag == "thud":
        n = int(.35 * SR)
        t = np.arange(n) / SR
        a = np.sin(2 * np.pi * np.cumsum(46 + 44 * np.exp(-t * 18)) / SR) * ev(n, 12) * .9 + _lp(r.standard_normal(n), 30) * ev(n, 22) * 1.4
    elif tag == "riser":
        n = int(1.0 * SR)
        t = np.arange(n) / SR
        up = (t / 1.0) ** 2
        a = (np.sin(2 * np.pi * np.cumsum(180 + 1500 * t * t) / SR) * .35 + (r.standard_normal(n) - _lp(r.standard_normal(n), 30)) * .35) * up
    elif tag == "crack":
        n = int(.18 * SR)
        a = np.zeros(n)
        for i0, g in ((0, 1.0), (int(.05 * SR), .6), (int(.11 * SR), .4)):
            m = n - i0
            a[i0:] += (r.standard_normal(m) - _lp(r.standard_normal(m), 12)) * ev(m, 90) * g * .8
    elif tag == "squeak":
        n = int(.42 * SR)
        t = np.arange(n) / SR
        f = 1500 + 900 * np.sin(np.pi * np.minimum(1, t / .3)) + 40 * np.sin(2 * np.pi * 30 * t)
        a = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * np.minimum(1, t / .4)) ** .6 * .5
        a += np.sin(2 * np.pi * np.cumsum(f * 2.01) / SR) * .12 * np.sin(np.pi * np.minimum(1, t / .4))
    elif tag == "roar":
        n = int(1.7 * SR)
        t = np.arange(n) / SR
        f0 = 72 - 14 * t + 7 * np.sin(2 * np.pi * 6 * t)
        ph = np.cumsum(f0) / SR
        saw = 2 * (ph % 1) - 1
        pulse = np.where((ph * 2) % 1 < .3, 1.0, -.4)
        nz = _lp(r.standard_normal(n), 6)
        am = .55 + .45 * np.sin(2 * np.pi * 22 * t)
        a = np.tanh(2.8 * (saw * .7 + pulse * .3) * am + nz * .8)
        a = a - _lp(a, 400)
        a = a * np.minimum(1, t / .09) * np.exp(-np.maximum(0, t - .9) * 2.4) * .8
    elif tag == "rumble":
        n = int(1.0 * SR)
        t = np.arange(n) / SR
        a = _lp(r.standard_normal(n), 60) * 5 * (t) ** 1.5
    else:
        return F.sfx_sample(tag)
    a = np.nan_to_num(np.asarray(a, dtype=np.float32))
    pk = float(np.abs(a).max())
    if pk > 0:
        a = a / pk * .9
    _SX[tag] = a
    return a



# ------------------------------------------------------------------ сценарий → данные
def validate(cfg):
    rep = []
    cfg.setdefault("title", "Мир животных")
    cfg.setdefault("animals", {})
    cfg.setdefault("scenes", [])
    for k, v in list(cfg["animals"].items()):
        if k in SPECIES and not v:
            continue
        cfg["animals"][k] = clean_spec(v or {}, k)
    for i, s in enumerate(cfg["scenes"], 1):
        s["text"] = str(s.get("text", "")).strip()
        if s.get("view") not in VIEWS:
            s["view"] = "surface"
        if s.get("pal") not in PALETTES:
            rep.append("сцена %d: палитра «%s» заменена на hot" % (i, s.get("pal")))
            s["pal"] = "hot"
        try:
            s["dur"] = max(2.0, min(30.0, float(s.get("dur", 6))))
        except Exception:
            s["dur"] = 6.0
        s.setdefault("animals", [])
        s.setdefault("props", [])
        s.setdefault("sfx", [])
        s.setdefault("cam", {"type": "push", "z0": 1.0, "z1": 1.12})
        for a in s["animals"]:
            sp = a.get("species")
            if sp not in SPECIES and sp not in cfg["animals"]:
                f_ = find_species(str(sp) + " " + str(a.get("name", "")))
                if f_:
                    a["species"] = f_
                else:
                    cfg["animals"][str(sp)] = dict(SPECIES["generic"], name=str(a.get("name", sp)))
                    rep.append("сцена %d: животное «%s» не описано, создано автоматически" % (i, sp))
            if a.get("act") not in ACTS:
                a["act"] = "stand"
            for k, dv in (("x0", .5), ("x1", None), ("y", .66), ("size", 300)):
                try:
                    a[k] = float(a.get(k, dv if dv is not None else a.get("x0", .5)))
                except Exception:
                    a[k] = dv if dv is not None else .5
    return cfg, rep


def spec_of(cfg, key):
    if key in cfg.get("animals", {}) and cfg["animals"][key]:
        return cfg["animals"][key]
    return SPECIES.get(key, SPECIES["generic"])


def _stage(years, title, sub, species, view, pal, text, **kw):
    return dict(years=years, title=title, sub=sub, species=species, view=view, pal=pal, text=text, **kw)


TEMPLATES = {
    "волк": ("Предки волка", [
        _stage("320 000 000", "Ранний синапсид", "ОБЩИЙ ПРЕДОК ЗВЕРЕЙ", "lizard", "surface", "forest", "Всё началось *320 миллионов лет назад*. Маленький ящерообразный синапсид ползал по болотам и стал предком всех зверей."),
        _stage("280 000 000", "Диметродон", "РОДСТВЕННИК ПРЕДКОВ ЗВЕРЕЙ", "dimetrodon", "surface", "hot", "Потом пришёл *Диметродон* с огромным парусом на спине. Парус помогал греться и остывать. Он ещё не волк, но уже из нашей ветви."),
        _stage("250 000 000", "Тринаксодон", "ПРЕДОК МЛЕКОПИТАЮЩИХ", "thrinaxodon", "cutaway", "hot", "После великого вымирания выжил *Тринаксодон*. Он прятался глубоко в норе и, возможно, уже был покрыт шерстью."),
        _stage("55 000 000", "Миацис", "ПЕРВЫЙ ХИЩНИК", "miacis", "surface", "forest", "Через двести миллионов лет появились *миациды*. Небольшие древесные хищники с острыми зубами: предки и волков, и кошек."),
        _stage("37 000 000", "Гесперофион", "ПЕРВАЯ СОБАКА", "hesperocyon", "surface", "savanna", "*Гесперофион* уже похож на лису: длинное тело, короткие лапы. Это самые ранние предки всех псовых."),
        _stage("6 000 000", "Эуцион", "ПРЕДОК РОДА CANIS", "eucyon", "surface", "savanna", "*Эуцион* бегал по степям и уже был похож на волка. Лапы стали длиннее, он научился догонять добычу."),
        _stage("1 000 000", "Волк", "CANIS LUPUS", "wolf", "surface", "snow", "И, наконец, *волк*. Стая, вой, выносливость, всё осталось с нами. А потом человек приручил его и появилась собака."),
    ]),
    "кошка": ("Предки кошки", [
        _stage("55 000 000", "Миацис", "ПРЕДОК ХИЩНИКОВ", "miacis", "surface", "forest", "Сначала был *Миацис*, маленький хищник, лазавший по деревьям. Это общий предок кошек, собак и медведей."),
        _stage("25 000 000", "Проэлюрус", "ПЕРВАЯ КОШКА", "proailurus", "surface", "forest", "Позже появился *Проэлюрус*: гибкий, с длинным хвостом, уже настоящая кошка."),
        _stage("3 000 000", "Смилодон", "САБЛЕЗУБЫЙ ТИГР", "smilodon", "surface", "savanna", "Одни ветви стали гигантами. *Смилодон* имел клыки до двадцати сантиметров, но вымер."),
        _stage("10 000", "Дикая кошка", "ПРЕДОК ДОМАШНЕЙ", "cat", "surface", "hot", "А мелкая *дикая кошка* пришла к людям сама: ловила мышей рядом с зернохранилищами."),
        _stage("0", "Домашняя кошка", "СЕГОДНЯ", "cat", "surface", "dusk", "Так *домашняя кошка* оказалась на вашем диване. Но внутри она всё тот же охотник."),
    ]),
    "лошадь": ("Предки лошади", [
        _stage("55 000 000", "Эогиппус", "РАССВЕТНАЯ ЛОШАДЬ", "eohippus", "surface", "forest", "*Эогиппус* был размером с собаку, жил в лесу и ходил на пальцах."),
        _stage("35 000 000", "Мезогиппус", "ТРЁХПАЛЫЙ", "mesohippus", "surface", "forest", "Потом *Мезогиппус* подрос. Лес редел, а ноги становились длиннее для бега."),
        _stage("1 000 000", "Конь", "EQUUS", "horse", "surface", "savanna", "И наконец *настоящая лошадь*: один палец-копыто, скорость и выносливость."),
    ]),
}


def sample_trinaxodon():
    """ролик «Тринаксодон и брумистега» (44 с) по сценарию пользователя: засуха, нора, раненая амфибия, паводок, окаменелость"""
    B = {"x": .4, "y": .6, "w": 340}
    cur = lambda x=.4, size=480, species="thrinaxodon": dict(species=species, act="curl", x0=x, x1=x, y=.6, size=size)
    sc = []
    sc.append(dict(dur=5, fixed=True, view="surface", pal="hot", text="*250 миллионов* лет назад на Земле стояла *смертоносная* засуха. Спастись можно было только *глубоко под землёй*.",
                   era={"value": "250 000 000", "unit": "ЛЕТ НАЗАД", "from": True}, animals=[], props=["sun"], cam={"type": "push"}, shots=[{"t": 0, "z": 1.0, "f": "wide"}, {"t": 1, "z": 1.25, "f": "wide", "fx": .5, "fy": .62}]))
    sc.append(dict(dur=8, fixed=True, view="cutaway", pal="hot", text="В своей норе крепко спал *тринаксодон*, мохнатый предок млекопитающих. Чтобы переждать адскую жару, он впал в *глубокую спячку*.",
                   tag={"title": "ТРИНАКСОДОН", "sub": "ПРЕДОК МЛЕКОПИТАЮЩИХ"}, burrow=B, animals=[cur()], props=["zzz", "thermo"], transition="zoom",
                   shots=[{"t": 0, "z": 1.0, "f": "wide"}, {"t": .4, "z": 1.7, "f": "burrow"}, {"t": 1, "z": 2.1, "f": "animal"}]))
    sc.append(dict(dur=5, fixed=True, view="surface", pal="hot", text="А снаружи *погибала* амфибия брумистега, хищник *сломал* ей рёбра, силы были на исходе.", tag={"title": "БРУМИСТЕГА", "sub": "АМФИБИЯ"}, props=["sun"],
                   animals=[dict(species="gorgonopsid", act="stand", x0=.2, x1=.2, y=.7, size=620), dict(species="brumistega", act="walk", x0=.25, x1=.78, y=.8, size=420)], transition="flash",
                   shots=[{"t": 0, "z": 1.0, "f": "wide"}, {"t": .5, "z": 1.9, "f": "head"}, {"t": 1, "z": 1.3, "f": "wide"}]))
    sc.append(dict(dur=4, fixed=True, view="cutaway", pal="hot", text="Почуяв *прохладу*, она из последних сил вползла в *чужой дом*.", burrow=B, transition="dissolve",
                   animals=[cur(.36, 440), dict(species="brumistega", act="walk", x0=.7, x1=.52, y=.64, size=330)],
                   shots=[{"t": 0, "z": 1.3, "f": "burrow"}, {"t": 1, "z": 1.9, "f": "burrow"}]))
    sc.append(dict(dur=7, fixed=True, view="cutaway", pal="hot", text="В любой другой день хищный зверёк *разорвал бы* её на части, но он *спал*, а раненая беглянка просто *прижалась* к его тёплому боку.", burrow=B, props=["zzz"],
                   animals=[cur(.36, 440), dict(species="brumistega", act="sleep", x0=.5, x1=.5, y=.66, size=330)], transition="cut",
                   shots=[{"t": 0, "z": 1.5, "f": "burrow"}, {"t": .5, "z": 2.4, "f": "animal"}, {"t": 1, "z": 1.7, "f": "burrow"}]))
    sc.append(dict(dur=7, fixed=True, view="cutaway", pal="rain", text="Спастись им было *не суждено*, внезапный *паводок* мгновенно залил нору жидкой грязью, *запечатав* их навсегда.", burrow=B, props=["rain"], mud=[1.2, 6.2], transition="flash",
                   animals=[cur(.36, 440), dict(species="brumistega", act="sleep", x0=.5, x1=.5, y=.66, size=330)], cam={"type": "shake"},
                   shots=[{"t": 0, "z": 1.0, "f": "wide"}, {"t": .6, "z": 1.5, "f": "burrow"}, {"t": 1, "z": 1.2, "f": "wide"}]))
    sc.append(dict(dur=8, fixed=True, view="cutaway", pal="cold", text="Спустя *четверть миллиарда* лет учёные нашли эту нору в камне и увидели, как два совершенно разных существа так и остались *спать в объятиях* друг друга.", burrow=B,
                   era={"value": "250 000 000", "unit": "ЛЕТ СПУСТЯ", "from": True}, fossil=[0, 2.5], xray=[5.2, 8], transition="dissolve",
                   animals=[cur(.36, 440), dict(species="brumistega", act="sleep", x0=.5, x1=.5, y=.66, size=330)],
                   shots=[{"t": 0, "z": 1.0, "f": "wide"}, {"t": .6, "z": 1.6, "f": "burrow"}, {"t": 1, "z": 2.0, "f": "animal"}]))
    return validate({"title": "Тринаксодон и брумистега", "animals": {}, "scenes": sc})[0]


TEMPLATE_FUNCS = {"тринаксодон": sample_trinaxodon, "брумистег": sample_trinaxodon, "спячк": sample_trinaxodon, "тираннозавр": lambda: sample_trex(), "t-rex": lambda: sample_trex(), "тирекс": lambda: sample_trex()}


def plan_template(topic):
    t = (topic or "").lower()
    for k, fn in TEMPLATE_FUNCS.items():
        if k in t:
            return fn()
    for k, (title, st) in TEMPLATES.items():
        if k in t or (k == "волк" and ("собак" in t or "пёс" in t or "пес" in t)):
            return stages_to_cfg(title, st)
    return None


def stages_to_cfg(title, stages):
    cfg = {"title": title, "animals": {}, "scenes": []}
    first = True
    for st in stages:
        base = dict(view=st["view"], pal=st["pal"], text=st["text"])
        if st["view"] == "cutaway":
            parts = re.split(r"(?<=[.!?])\s+", st["text"], 1)
            first_s, rest = parts[0], (parts[1] if len(parts) > 1 else "")
            sc1 = dict(base, view="surface", text=first_s, dur=max(4.5, len(first_s.split()) * .38 + 1.2), era={"value": st["years"], "unit": "ЛЕТ НАЗАД", "from": True}, animals=[], props=["sun"],
                       cam={"type": "push", "z0": 1.0, "z1": 1.1}, sfx=[{"t": .1, "tag": "whoosh"}], transition="flash")
            cfg["scenes"].append(sc1)
            cfg["scenes"].append(dict(base, text=rest, dur=max(5.0, len(rest.split()) * .38 + 1.2), tag={"title": st["title"].upper(), "sub": st["sub"]}, burrow={"x": .4, "y": .6, "w": 340},
                                      animals=[dict(species=st["species"], act="curl", x0=.4, x1=.4, y=.6, size=480)], props=["zzz"], cam={"type": "push", "z0": 1.0, "z1": 1.12, "fx": .45, "fy": .5}))
        else:
            sc = dict(base, dur=max(6.0, len(st["text"].split()) * .38), tag={"title": st["title"].upper(), "sub": st["sub"]},
                      era={"value": st["years"], "unit": "ЛЕТ НАЗАД", "from": first or True}, transition="flash",
                      animals=[dict(species=st["species"], act="walk", x0=-.2, x1=.5, y=.62 if st["pal"] != "snow" else .66, size=360), dict(species=st["species"], act="stand", x0=.5, x1=.5, y=.62, size=360, start=.5)],
                      props=["sun"] if st["pal"] in ("hot", "savanna") else (["rain"] if st["pal"] == "rain" else []), cam={"type": "push", "z0": 1.0, "z1": 1.1}, sfx=[{"t": .1, "tag": "whoosh"}])
            sc["animals"] = [dict(species=st["species"], act="walk", x0=-.4, x1=.4, y=.7, size=560, until=.55), dict(species=st["species"], act="stand", x0=.4, x1=.4, y=.7, size=560, start=.55)]
            cfg["scenes"].append(sc)
        first = False
    EX = {"wolf": dict(lens={"t0": 2.2, "t1": 6.5}, scale={"label": "1,5 М"}, badge="ВЕС ~40 КГ"), "dimetrodon": dict(scale={"label": "3 М"}, badge="ПАРУС ~1 МЕТР"),
          "miacis": dict(badge="ВЕС ~1 КГ", lens={"t0": 2.0, "t1": 5.5}), "hesperocyon": dict(badge="ВЕС ~3 КГ"), "eucyon": dict(lens={"t0": 2.0, "t1": 5.5}, badge="ВЕС ~15 КГ"),
          "thrinaxodon": dict(), "lizard": dict(badge="РАЗМЕР ~30 СМ")}
    trs = ["flash", "whip", "dissolve"]
    for i, sc in enumerate(cfg["scenes"]):
        if sc["animals"]:
            sp = sc["animals"][0]["species"]
            if sc["view"] == "cutaway":
                sc["xray"] = [.55, .95]
                sc["transition"] = "zoom"
            else:
                for k, v in EX.get(sp, {}).items():
                    sc[k] = v
        if sc["view"] == "surface" and not sc["animals"]:
            sc["transition"] = "flash"
        elif sc["view"] == "surface":
            sc["transition"] = trs[i % 3] if i else "cut"
    return validate(cfg)[0]


def plan_offline(text, topic=""):
    """без ключа ИИ: если тема похожа на шаблон (волк, кошка, лошадь) — берётся шаблон; иначе абзац = сцена, зверь и палитра по ключевым словам"""
    if not text.strip():
        c = plan_template(topic)
        if c:
            return c
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    if not blocks:
        c = plan_template(topic)
        return c or validate({"title": topic or "Мир животных", "scenes": []})[0]
    cfg = {"title": topic or "Мир животных", "animals": {}, "scenes": []}
    pal_keys = (("дожд", "rain"), ("снег", "snow"), ("холод", "cold"), ("ледник", "snow"), ("ночь", "night"), ("ночью", "night"), ("вечер", "dusk"), ("закат", "dusk"), ("жар", "hot"), ("пустын", "hot"), ("лес", "forest"), ("степ", "savanna"), ("саванн", "savanna"))
    for b in blocks:
        low = b.lower()
        pal = next((v for k, v in pal_keys if k in low), "forest")
        sp = find_species(low) or "generic"
        view = "cutaway" if re.search(r"нор[аеуы]|под землёй|под землей|пещер", low) else "surface"
        my = re.search(r"(\d[\d\s]{2,15}\d)\s*(?:лет|года)?\s*назад", low)
        mm = re.search(r"(\d+)\s*(миллион|млн)", low)
        era = None
        if my:
            era = {"value": re.sub(r"\s+", " ", my.group(1)).strip(), "unit": "ЛЕТ НАЗАД"}
        elif mm:
            era = {"value": "{:,}".format(int(mm.group(1)) * 1000000).replace(",", " "), "unit": "ЛЕТ НАЗАД"}
        name = (SPECIES.get(sp, {}).get("name") or "Зверь").upper()
        dur = max(5.0, len(b.split()) * .38)
        sc = dict(text=b, view=view, pal=pal, dur=dur, tag={"title": name, "sub": ""}, transition="flash" if era else "cut",
                  animals=[dict(species=sp, act="curl" if view == "cutaway" else "walk", x0=.4 if view == "cutaway" else -.4, x1=.4 if view == "cutaway" else .5, y=.6 if view == "cutaway" else .7, size=560 if view == "cutaway" else 640)],
                  props=["rain"] if pal == "rain" else (["sun"] if pal in ("hot", "savanna") else []), cam={"type": "push", "z0": 1.0, "z1": 1.1})
        if view == "cutaway":
            sc["burrow"] = {"x": .4, "y": .6, "w": 340}
            sc["props"].append("zzz")
        if era:
            sc["era"] = dict(era, **{"from": True})
        cfg["scenes"].append(sc)
    return validate(cfg)[0]


SCHEMA_HELP = """Верни ТОЛЬКО JSON. Сцена: {"text":"закадровый текст (ключевые слова между звёздочками *так*)", "view":"surface|cutaway|dark", "pal":"hot|dusk|rain|cold|night|forest|snow|savanna",
 "dur":6, "era":{"value":"250 000 000","unit":"ЛЕТ НАЗАД","from":true}, "tag":{"title":"НАЗВАНИЕ ЖИВОТНОГО","sub":"КЕМ БЫЛ"}, "burrow":{"x":0.4,"y":0.6,"w":340} (только для view=cutaway),
 "animals":[{"species":"ключ из списка","act":"stand|walk|run|sleep|eat|roar|curl","x0":-0.4,"x1":0.5,"y":0.7,"size":640}],
 "props":["sun","rain","zzz","thermo"], "cam":{"type":"push|pull|pan|shake","z0":1.0,"z1":1.12}, "transition":"flash|cut", "sfx":[{"t":0.2,"tag":"whoosh|bang|groan|heart"}]}
Если нужного животного нет в списке, добавь его в "animals" верхнего уровня: {"ключ":{"name":"...","bl":0.5,"bh":0.16,"ll":0.22,"th":0.05,"nl":0.08,"hl":0.17,"hh":0.1,"sn":0.1,"ears":"point|round|none","eh":0.06,"tl":0.3,"tt":0.05,"tail_up":0.2,"color":[r,g,b],"belly":[r,g,b]}}.
Формат: {"title":"...","animals":{...},"scenes":[...]}"""


def plan_with_claude(topic, text, claude, log=print):
    system = ("Ты автор познавательных вертикальных роликов про животных и эволюцию (как «предки волка»). Факты только достоверные, с «около» где нужно. "
              "Каждая сцена 4-9 секунд, короткие фразы. Сначала дата-счётчик (era), потом название животного (tag). Разные эпохи: меняй pal. Для норы используй view=cutaway и act=curl. "
              "Доступные животные: " + ", ".join(SPECIES) + ".\n" + SCHEMA_HELP)
    user = "Тема: %s\n%s" % (topic, ("Мой текст/сценарий:\n" + text) if text.strip() else "Сделай ролик на 40-60 секунд.")
    log("Claude пишет ролик «%s»…" % topic)
    js = F._extract_json(claude(system, user))
    if not js:
        raise RuntimeError("Claude вернул не JSON")
    return validate(js)[0]


# ------------------------------------------------------------------ анализ / автоисправление
def analyze(cfg):
    iss = []
    for i, s in enumerate(cfg.get("scenes", []), 1):
        words = len(s["text"].split())
        if words and words / max(s["dur"], 1) > 3.6:
            iss.append({"scene": i, "kind": "fast", "msg": "текст не успевает (%d слов за %.0f с): сцена будет растянута под голос" % (words, s["dur"]), "fixable": True})
        t = s.get("tag") or {}
        if len(t.get("title", "")) > 22:
            iss.append({"scene": i, "kind": "tag_long", "msg": "название «%s» слишком длинное для плашки" % t["title"], "fixable": True})
        if not s["animals"] and not s.get("era") and not s.get("nest") and s["view"] != "dark":
            iss.append({"scene": i, "kind": "empty", "msg": "в сцене нет ни зверя, ни даты", "fixable": False})
        for a in s["animals"]:
            if a["species"] not in SPECIES and a["species"] not in cfg.get("animals", {}):
                iss.append({"scene": i, "kind": "no_species", "msg": "нет рисунка животного «%s»" % a["species"], "fixable": True})
            if min(a["x0"], a["x1"]) < -.6 or max(a["x0"], a["x1"]) > 1.6:
                iss.append({"scene": i, "kind": "off", "msg": "зверь уходит слишком далеко за кадр", "fixable": True})
        if s["view"] == "cutaway" and not s.get("burrow"):
            iss.append({"scene": i, "kind": "no_burrow", "msg": "разрез без норы", "fixable": True})
        if s["dur"] > 8 and s["cam"].get("type") in (None, "none") and all(a["act"] in ("stand", "sleep", "curl") for a in s["animals"]):
            iss.append({"scene": i, "kind": "static", "msg": "статичная сцена %.0f с" % s["dur"], "fixable": True})
        if s.get("era") and not re.fullmatch(r"[\d\s]+", str(s["era"].get("value", ""))):
            iss.append({"scene": i, "kind": "era", "msg": "в дате должны быть только цифры", "fixable": True})
        for k in ("view", "pal"):
            pass
    return iss


def autofix(cfg, issues):
    done = []
    for it in issues:
        if not it.get("fixable"):
            continue
        s = cfg["scenes"][it["scene"] - 1]
        k = it["kind"]
        if k == "tag_long":
            s["tag"]["title"] = s["tag"]["title"][:22].rstrip()
            done.append("сцена %d: название сокращено" % it["scene"])
        elif k == "no_species":
            for a in s["animals"]:
                if a["species"] not in SPECIES and a["species"] not in cfg["animals"]:
                    cfg["animals"][a["species"]] = dict(SPECIES["generic"], name=str(a["species"]))
            done.append("сцена %d: нарисован недостающий зверь" % it["scene"])
        elif k == "off":
            for a in s["animals"]:
                a["x0"] = max(-.5, min(1.5, a["x0"]))
                a["x1"] = max(-.5, min(1.5, a["x1"]))
            done.append("сцена %d: зверь возвращён ближе к кадру" % it["scene"])
        elif k == "no_burrow":
            s["burrow"] = {"x": .4, "y": .6, "w": 340}
            done.append("сцена %d: добавлена нора" % it["scene"])
        elif k == "static":
            s["cam"] = {"type": "push", "z0": 1.0, "z1": 1.12}
            done.append("сцена %d: добавлен плавный наезд камеры" % it["scene"])
        elif k == "era":
            s["era"]["value"] = re.sub(r"[^\d ]", "", str(s["era"]["value"])) or "0"
            done.append("сцена %d: дата очищена от лишних знаков" % it["scene"])
        elif k == "fast":
            done.append("сцена %d: сцену растянет озвучка" % it["scene"])
    return done


# ------------------------------------------------------------------ кадр
def _words(text):
    out = []
    for w in re.findall(r"\*[^*]+\*\S*|\S+", text):
        key = w.startswith("*")
        w = w.replace("*", "")
        for p in w.split():
            p2 = p.strip(".,;:!…«»\"()—-")
            if p2:
                out.append((p2 + ("," if p[-1:] in ",;:" else ""), key))
    return out


def word_times(text, dur, lead=.15, tail=.25):
    ws = _words(text)
    if not ws:
        return []
    wt = [max(2, len(re.sub(r"\W", "", w))) + (4 if re.search(r"[.,!?…:;]$", w) else 0) for w, _ in ws]
    span = max(.5, dur - lead - tail)
    tot = sum(wt)
    out, cur = [], lead
    for (w, k), x in zip(ws, wt):
        d = span * x / tot
        out.append((cur, cur + d, w, k))
        cur += d
    return out


def head_off(sp, size, flip=False):
    """где голова относительно (оси x, земли y) при росте size: пригодится для крупных планов"""
    g = lambda k, dv=0: sp.get(k, dv)
    s = size
    ll, bh, bl, nl, hl, hh = g("ll", .2) * s, g("bh", .16) * s, g("bl", .5) * s, g("nl", .08) * s, g("hl", .17) * s, g("hh", .1) * s
    dx = bl * .42 + nl * .9 + hl * .3 - bl * .04
    dy = -(ll + bh * .42 + bh * .15 + nl * .5 + hh * .2 + hh * .0)
    return (-dx if flip else dx), dy


def auto_shots(s):
    """план камеры по сцене, если не задан: общий → голова крупно → тело/средний (как в примерах, смена плана ~ каждые 2–3 с)"""
    dur = s["dur"]
    if s["view"] == "dark" or not s["animals"]:
        return [{"t": 0, "z": 1.0, "f": "wide"}, {"t": 1, "z": 1.12, "f": "wide"}]
    if s["view"] == "cutaway" and s.get("burrow"):
        return [{"t": 0, "z": 1.0, "f": "wide"}, {"t": .3, "z": 1.7, "f": "burrow"}, {"t": .62, "z": 2.3, "f": "animal"}, {"t": 1, "z": 1.6, "f": "burrow"}]
    n = max(3, int(dur / 2.4))
    cycle = [("wide", 1.0), ("head", 2.2), ("animal", 1.5), ("head", 2.6), ("wide", 1.15), ("body", 1.8)]
    return [{"t": i / (n - 1), "z": cycle[i % len(cycle)][1], "f": cycle[i % len(cycle)][0]} for i in range(n)]


_BG2 = {}


def _bg2(view, pal, seed, burrow):
    key = (view, pal, seed, json.dumps(burrow))
    v = _BG2.get(key)
    if v is None:
        if len(_BG2) > 8:
            _BG2.clear()
        v = _BG2[key] = make_bg(view, pal, seed, burrow).resize((W * 2, H * 2), Image.LANCZOS)
    return v


def _actor_state(a, t, dur):
    uu = t / max(.1, dur)
    u0, u1 = a.get("start", 0.0), a.get("until", 1.0)
    if uu < u0 or uu > u1:
        return None
    loc = (uu - u0) / max(.01, u1 - u0)
    x = F.lerp(a["x0"], a["x1"], F.ease(loc) * .35 + loc * .65)
    act = a["act"]
    if act in ("walk", "run") and abs(a["x1"] - a["x0"]) < .02 and not a.get("tread"):
        act = "stand"
    return x, act


PARTS = ("head", "animal", "body", "eye", "jaw", "chest", "tail", "foot", "arm", "teeth")


def _cur_size(a, u):
    m = a.get("morph")
    if not m:
        return a["size"]
    ts, ss = [st["t"] for st in m], [st["size"] for st in m]
    if u <= ts[0]:
        return ss[0]
    if u >= ts[-1]:
        return ss[-1]
    for j in range(len(m) - 1):
        if ts[j] <= u <= ts[j + 1]:
            x = (u - ts[j]) / max(1e-6, ts[j + 1] - ts[j])
            return ss[j] + (ss[j + 1] - ss[j]) * F.ease(x)
    return ss[-1]


def _layers(a, u):
    """что рисовать у актёра: обычный зверь или «рост» — плавное перетекание одного вида в другой: [(вид, размер, прозрачность)]"""
    m = a.get("morph")
    sz = _cur_size(a, u)
    if not m:
        return [(a["species"], sz, 1.0)]
    w = .04
    for j in range(len(m) - 1):
        b = m[j + 1]["t"]
        if abs(u - b) < w:
            x = F.ease((u - (b - w)) / (2 * w))
            return [(m[j]["species"], sz, 1.0), (m[j + 1]["species"], sz, x)]
    i = max((j for j, st in enumerate(m) if st["t"] <= u), default=0)
    return [(m[i]["species"], sz, 1.0)]


def _cur_species(a, u):
    return _layers(a, u)[-1][0]


def _ta(s, t, k):
    """время анимации с замедлением (слоу-мо) на отрезке s['slomo']=[с, по, коэффициент]"""
    sl = s.get("slomo")
    if not sl:
        return t
    t0, t1, f = sl[0] * k, sl[1] * k, sl[2]
    if t <= t0:
        return t
    if t <= t1:
        return t0 + (t - t0) * f
    return t0 + (t1 - t0) * f + (t - t1)


def _drops(s):
    return list(s.get("drops", []))


def _camera(cfg, s, t, dur, spans=None, ta=None, k=1.0):
    """плавная камера по ключевым кадрам; возвращает (cx, cy, z) в мировых пикселях. Плюс: дрожание «из рук», тряска при ударах, мини-наезд на ключевое слово"""
    ta = t if ta is None else ta
    shots = s.get("shots") or auto_shots(s)
    u = t / max(.1, dur)
    tg = s.get("cam", {})
    ua = ta / max(.1, dur)

    def pick(sh):
        if "who" in sh and 0 <= sh["who"] < len(s["animals"]):
            return s["animals"][sh["who"]]
        return s["animals"][-1] if len(s["animals"]) == 1 else max(s["animals"], key=lambda q: _cur_size(q, ua))

    def target(sh):
        z = float(sh.get("z", 1.0))
        f = sh.get("f", "wide")
        cx, cy = W / 2, H / 2
        if f == "egg" and s.get("nest"):
            ns = s["nest"]
            hero = next((e for e in ns["eggs"] if e.get("hero")), ns["eggs"][0])
            cx = ns["x"] * W + hero.get("dx", 0) * W
            cy = ns["y"] * H + hero.get("dy", 0) * H - hero["size"] * .55
        elif f in PARTS and s["animals"]:
            a = pick(sh)
            st = _actor_state(a, ta, dur) or (a["x1"], a["act"])
            sz = _cur_size(a, ua)
            sp = spec_of(cfg, _cur_species(a, ua))
            flip = a["x1"] < a["x0"]
            if a["act"] == "curl":
                cx, cy = st[0] * W, a["y"] * H - 20
            else:
                fy = a["y"] * H
                if sp.get("biped"):
                    part = {"animal": "chest", "body": "body"}.get(f, f)
                    ox, oy = part_off(sp, sz, part, flip, st[1])
                    cx, cy = st[0] * W + ox, fy + oy
                else:
                    hx, hy = head_off(sp, sz, flip)
                    if f == "head":
                        cx, cy = st[0] * W + hx, fy + hy
                    elif f == "animal":
                        cx, cy = st[0] * W + hx * .25, fy - sz * .22
                    elif f == "body":
                        cx, cy = st[0] * W - hx * .1, fy - sz * .18
                    else:
                        ox, oy = part_off(sp, sz, f, flip, st[1])
                        cx, cy = st[0] * W + ox, fy + oy
        elif f == "burrow" and s.get("burrow"):
            cx, cy = s["burrow"]["x"] * W, s["burrow"]["y"] * H - 40
        elif "fx" in sh:
            cx, cy = sh["fx"] * W, sh.get("fy", .5) * H
        return cx, cy, z
    if u <= shots[0]["t"] or len(shots) == 1:
        c = target(shots[0])
    elif u >= shots[-1]["t"]:
        c = target(shots[-1])
    else:
        c = target(shots[-1])
        for a_, b_ in zip(shots, shots[1:]):
            if a_["t"] <= u <= b_["t"]:
                kk = F.ease((u - a_["t"]) / max(1e-6, b_["t"] - a_["t"]))
                ca, cb = target(a_), target(b_)
                c = tuple(F.lerp(x, y, kk) for x, y in zip(ca, cb))
                break
    z = c[2] * (1 + .012 * math.sin(t * 1.3))
    cx, cy = c[0], c[1]
    if tg.get("type") == "shake":
        cx += math.sin(t * 47) * 5
        cy += math.cos(t * 53) * 5
    hand = float(s.get("hand", 0))
    if hand:
        cx += hand * (math.sin(t * 2.3) + .5 * math.sin(t * 5.7 + 1))
        cy += hand * (math.sin(t * 1.9 + 2) + .5 * math.sin(t * 4.7))
    for ti in list(s.get("impacts", [])) + _drops(s):
        dt = t - ti * k
        if 0 <= dt < .7:
            amp = 22 * math.exp(-dt * 6.5)
            cx += math.sin(dt * 61) * amp
            cy += math.cos(dt * 47) * amp * 1.2
            z *= 1 + .05 * math.exp(-dt * 8)
    if tg.get("punch") and spans:
        for (a0, b0, w_, key) in spans:
            if key and 0 <= t - a0 < .6:
                z *= 1 + .08 * math.exp(-(t - a0) * 7)
    half_w, half_h = W / 2 / z, H / 2 / z
    cx = max(half_w, min(W - half_w, cx))
    cy = max(half_h, min(H - half_h, cy))
    return cx, cy, z


def _xray(img):
    """рентген: тёмный сине-бирюзовый фон, светящиеся контуры"""
    g = img.convert("L")
    edges = g.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(3))
    e = edges.point(lambda v: min(255, v * 4))
    base = Image.new("RGB", img.size, (6, 22, 44))
    glow = Image.merge("RGB", (e.point(lambda v: v // 6), e.point(lambda v: min(255, int(v * .95))), e.point(lambda v: min(255, v))))
    out = Image.blend(base, g.convert("RGB").point(lambda v: v // 7), .5)
    from PIL import ImageChops
    out = ImageChops.add(out, glow)
    return out.filter(ImageFilter.GaussianBlur(.6))


def _lens(img, cx, cy, r, zoom=2.2, ring=(236, 178, 40)):
    """круглая лупа с золотым кольцом: увеличенный кусок кадра"""
    w, h = img.size
    sz = int(r * 2 / zoom)
    x0, y0 = int(max(0, min(w - sz, cx - sz / 2))), int(max(0, min(h - sz, cy - sz / 2)))
    crop = img.crop((x0, y0, x0 + sz, y0 + sz)).resize((int(r * 2), int(r * 2)), Image.LANCZOS)
    m = Image.new("L", crop.size, 0)
    ImageDraw.Draw(m).ellipse((2, 2, crop.width - 3, crop.height - 3), fill=255)
    return crop, m


def hud_badge(img, text, x=30, y=372, color=(18, 28, 56)):
    d = ImageDraw.Draw(img, "RGBA")
    f = F.font(30)
    w = d.textlength(text, font=f) + 40
    d.rounded_rectangle((x, y, x + w, y + 54), 10, fill=color + (235,), outline=(110, 190, 255, 255), width=3)
    d.text((x + 20, y + 8), text, font=f, fill=(190, 230, 255))


def hud_mark(img, kind, t):
    d = ImageDraw.Draw(img, "RGBA")
    k = F.ease(t / .2)
    cx, cy, r = 120, 330, 60 * k
    if kind == "x":
        for dx in (-1, 1):
            d.line((cx - r, cy - dx * r, cx + r, cy + dx * r), fill=(220, 40, 40, 255), width=18)
    else:
        d.line((cx - r, cy, cx - r * .25, cy + r * .75), fill=(60, 200, 90, 255), width=18)
        d.line((cx - r * .25, cy + r * .75, cx + r, cy - r * .7), fill=(60, 200, 90, 255), width=18)


def hud_scale(img, cfg, s, cam, t):
    """сравнение по размеру: человек рядом со зверем и стрелка с подписью (как «11 М»)"""
    sc = s.get("scale")
    if not sc or cam[2] > 1.35:
        return
    cx, cy, z = cam
    ua = t / max(.1, s["dur"])
    a = max(s["animals"], key=lambda q: _cur_size(q, ua))
    st = _actor_state(a, t, s["dur"]) or (a["x1"], a["act"])
    sp = spec_of(cfg, _cur_species(a, ua))
    sz = _cur_size(a, ua)
    d = ImageDraw.Draw(img, "RGBA")
    fy = a["y"] * H
    if sp.get("biped"):
        bx0, bx1 = st[0] * W - sz * .47, st[0] * W + sz * .5
        top = sp.get("lg", .285) + .26
    else:
        bx0, bx1 = st[0] * W - sz * .46, st[0] * W + sz * .42
        top = sp.get("ll", .2) + sp.get("bh", .16) + sp.get("nl", .08) + .3
    sx0, sx1 = (bx0 - cx) * z + W / 2, (bx1 - cx) * z + W / 2
    sy = (fy - sz * top - cy) * z + H / 2
    sy = max(160, min(H - 420, sy))
    d.line((sx0, sy, sx1, sy), fill=(255, 255, 255, 235), width=6)
    for x in (sx0, sx1):
        d.line((x, sy - 14, x, sy + 14), fill=(255, 255, 255, 235), width=6)
    f = F.font(46)
    lab = str(sc.get("label", ""))
    d.text(((sx0 + sx1) / 2 - d.textlength(lab, font=f) / 2, sy - 62), lab, font=f, fill=(255, 255, 255, 255), stroke_width=5, stroke_fill=(20, 12, 10, 255))
    if sc.get("human", True):
        look = dict(top=(220, 90, 70), legs=(60, 80, 130), hair=(60, 44, 36), hat="cap", hatc=(236, 200, 80))
        Hh = int(sz * sc.get("hk", .62) * z)
        pim, (pcx, pfy) = F.draw_person(F.pose(look, "stand", 0, 0), Hh)
        px_ = ((bx1 - cx) * z + W / 2 + Hh * .45) if sc.get("human_side") == "right" else ((bx0 - cx) * z + W / 2 - Hh * .35 - (sz * .04 * z if sp.get("biped") else 0))
        py_ = (fy - cy) * z + H / 2 + 6
        img.alpha_composite(pim.convert("RGBA"), (int(px_ - pcx), int(py_ - pfy)))
        if sc.get("hlabel"):
            f2 = F.font(26)
            d.text((px_ - d.textlength(sc["hlabel"], font=f2) / 2, py_ + 10), sc["hlabel"], font=f2, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(20, 12, 10, 255))


_SCR = {}


def _scroll_bg(big, key, off_top, off_bot, hz=.6):
    """бесконечная лента фона для бега: небо и холмы ползут медленнее земли (параллакс). big — мир 2x"""
    v = _SCR.get(key)
    if v is None:
        a = np.asarray(big)
        tile = np.concatenate([a, a[:, ::-1]], axis=1)
        v = np.concatenate([tile, tile], axis=1)
        _SCR.clear()
        _SCR[key] = v
    tw = v.shape[1] // 2
    w2 = big.width
    h2 = int(big.height * hz)
    ot, ob = int(off_top) % tw, int(off_bot) % tw
    out = np.concatenate([v[:h2, ot:ot + w2], v[h2:, ob:ob + w2]], axis=0)
    return Image.fromarray(out)


def _paste_a(img, im, pos, alpha=1.0):
    if alpha >= .99:
        img.alpha_composite(im, pos)
        return
    a_ = im.split()[3].point(lambda v: int(v * alpha))
    im2 = im.copy()
    im2.putalpha(a_)
    img.alpha_composite(im2, pos)


def p_grass(img, off):
    """передний план: пучки травы мимо камеры быстрее земли"""
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(9):
        x = (i * 113 - off) % (W + 160) - 80
        y = H - 40 - (i % 3) * 16
        h = 60 + (i % 4) * 14
        for j in (-1, 0, 1):
            d.polygon([(x + j * 16 - 9, y), (x + j * 16 + 9, y), (x + j * 22 + j * 6, y - h + (j == 0) * 14)], fill=(64, 112, 52, 255), outline=OL)


def render_frame(cfg, si, t, dur, spans=None, no_tr=False, fi=0):
    s = cfg["scenes"][si]
    k = dur / s["dur"]
    ta = _ta(s, t, k)
    ua = ta / max(.1, dur)
    pal = s["pal"]
    look = cfg.get("look", {"vignette": .32, "grain": .8})
    seed = 3 + si % 5 if s["view"] != "cutaway" else 7
    big = _bg2(s["view"], pal, seed, s.get("burrow") if s["view"] == "cutaway" else None)
    cx, cy, z = _camera(cfg, s, t, dur, spans, ta, k)
    sc = s.get("scroll")
    if sc:
        big = _scroll_bg(big, (s["view"], pal, seed), sc * .22 * t * 2, sc * t * 2)
    bcx = W / 2 + (cx - W / 2) * float(s.get("parallax", 1.0))
    x0, y0 = (bcx - W / 2 / z) * 2, (cy - H / 2 / z) * 2
    img = big.crop((int(x0), int(y0), int(x0 + W * 2 / z), int(y0 + H * 2 / z))).resize((W, H), Image.BICUBIC).convert("RGBA")
    if s.get("dof") and z > 1.35:
        img = img.filter(ImageFilter.GaussianBlur(min(9.0, (z - 1.35) * 7 + 2)))
    toS = lambda x, y: ((x - cx) * z + W / 2, (y - cy) * z + H / 2)
    d = ImageDraw.Draw(img, "RGBA")
    zpos = None
    if "sun" in s["props"]:
        sx, sy = toS(W * .84, H * (.3 + .008 * math.sin(t)))
        p_sun(d, sx, sy, 36 * z)
    if "thermo" in s["props"]:
        p_thermo(d, 90, 330, .3 + .6 * F.ease(t / max(.1, dur)))
    p_nest(img, cfg, s, t, toS, z, ta, k, dur)
    # тень хищника на заднем плане
    shd = s.get("shadow")
    if shd:
        u2 = max(0.0, min(1.0, (ta - shd["t0"] * k) / max(.1, (shd["t1"] - shd["t0"]) * k)))
        xs = F.lerp(shd["x0"], shd["x1"], F.ease(u2))
        fl = shd["x1"] < shd["x0"]
        szs = shd["size"] * z
        szq_ = min(1500, max(40, int(round(szs / 40.0) * 40)))
        spx, spy = toS(xs * W, shd["y"] * H)
        if -szs < spx < W + szs:
            im, (c_, f_) = sprite(SPECIES["trex_shadow"], szq_, (ta * 2.2) % 1.0, "walk", fl)
            fs_ = szs / szq_
            if abs(fs_ - 1) > .004:
                im = im.resize((max(2, int(im.width * fs_)), max(2, int(im.height * fs_))), Image.BILINEAR)
                c_, f_ = c_ * fs_, f_ * fs_
            _paste_a(img, im, (int(spx - c_), int(spy - f_)), .72 * min(1.0, u2 * 4))
            ox, oy = part_off(SPECIES["trex_shadow"], shd["size"], "eye", fl, "walk")
            ex_, ey_ = toS(xs * W + ox, shd["y"] * H + oy)
            dg = ImageDraw.Draw(img, "RGBA")
            for r_, a_ in ((30, 50), (18, 110), (9, 255)):
                rr = r_ * z * .6
                dg.ellipse((ex_ - rr, ey_ - rr, ex_ + rr, ey_ + rr), fill=(255, 40, 30, a_))
    for a in s["animals"]:
        if s.get("prints") and not s.get("scroll"):
            p_prints(img, a, ta, toS, dur, z=z)
        if s.get("dust"):
            p_dust(img, a, ta, toS, z, dur, speed=(sc or 0), step=.17 if sc else .3)
    for a in sorted(s["animals"], key=lambda q: q["y"]):
        stt = _actor_state(a, ta, dur)
        if not stt:
            continue
        x, act = stt
        flip = a["x1"] < a["x0"]
        for spk, size_, alpha in _layers(a, ua):
            sp = spec_of(cfg, spk)
            sz = size_ * z
            px_, py_ = toS(x * W, a["y"] * H)
            if px_ < -sz * 1.5 or px_ > W + sz * 1.5:
                continue
            if act == "curl":
                im, _ = sprite(sp, size_ * z, 0, "sleep", False)
                im = im.crop(im.getbbox())
                bw_ = s.get("burrow", {}).get("w", 340) * z
                k_ = (bw_ * 1.15) / max(1, im.width)
                im = im.resize((max(8, int(im.width * k_)), max(8, int(im.height * k_))), Image.LANCZOS)
                zx, zy = int(px_ - im.width / 2), int(py_ - im.height / 2 + 4 * z * math.sin(t * 2.2))
                img.alpha_composite(im, (zx, zy))
                zpos = (zx + im.width * .7, zy)
                continue
            if sp.get("biped"):
                rate = a.get("rate", 1.0)
                if act in ("walk", "run"):
                    ph = (ta * (2.2 if act == "walk" else 3.0) * rate) % 1.0
                elif act == "roar":
                    ph = (ta * 2.6) % 1.0
                else:
                    blink = (ta + a["x0"] * 3) % 3.1 < .12
                    ph = .75 if blink else ((ta * .5) % 1.0) * .55
            else:
                ph = (ta * (1.6 if act == "walk" else 2.6)) % 1.0
            szq = min(1500, max(40, int(round(sz / 40.0) * 40)))
            im, (cx_, fy_) = sprite(sp, szq, ph, act, flip)
            f_ = sz / szq
            if abs(f_ - 1) > .004:
                im = im.resize((max(2, int(im.width * f_)), max(2, int(im.height * f_))), Image.BILINEAR)
                cx_, fy_ = cx_ * f_, fy_ * f_
            shw = Image.new("RGBA", (max(8, int(sz * (.55 if sp.get("biped") else .7))), max(4, int(sz * .08))), (0, 0, 0, 0))
            ImageDraw.Draw(shw).ellipse((0, 0, shw.width - 1, shw.height - 1), fill=(0, 0, 0, int(60 * alpha)))
            img.alpha_composite(shw, (int(px_ - shw.width / 2), int(py_ - shw.height / 2)))
            if -im.width < px_ < W + im.width:
                _paste_a(img, im, (int(px_ - cx_), int(py_ - fy_)), alpha)
            if act == "sleep":
                zpos = (px_ + szq * .2, py_ - szq * .4)
    if "zzz" in s["props"] and zpos:
        p_zzz(img, zpos[0], zpos[1], t)
    if "motes" in s["props"]:
        p_motes(img, t)
    hud_scale(img, cfg, s, (cx, cy, z), ta)
    if "rain" in s["props"] or pal == "rain":
        p_rain(img, t)
    md = s.get("mud")
    if md and t >= md[0] * k:
        u = F.ease((t - md[0] * k) / max(.1, (md[1] - md[0]) * k))
        top = H * (1 - 1.02 * u)
        dm = ImageDraw.Draw(img, "RGBA")
        pts = [(0, H)] + [(x, top + 14 * math.sin(x / 55 + t * 3)) for x in range(0, W + 40, 40)] + [(W, H)]
        dm.polygon(pts, fill=(122, 86, 56, 238))
        rr = random.Random(9)
        for i in range(26):
            bx_ = rr.uniform(0, W)
            by_ = top + 30 + ((rr.uniform(0, H) - t * 90) % max(30, H - top))
            if by_ < H:
                dm.ellipse((bx_ - 6, by_ - 6, bx_ + 6, by_ + 6), outline=(200, 160, 110, 200), width=2)
    if sc:
        p_grass(img, sc * 1.5 * t)
    fs = s.get("fossil")
    if fs and t >= fs[0] * k:
        from PIL import ImageOps
        u = F.ease((t - fs[0] * k) / max(.1, (fs[1] - fs[0]) * k))
        g_ = ImageOps.colorize(ImageOps.autocontrast(img.convert("L")), (34, 30, 28), (222, 212, 196)).convert("RGBA")
        img = Image.blend(img, g_, u)
    xr = s.get("xray")
    if xr and xr[0] * k <= t < xr[1] * k:
        img = _xray(img.convert("RGB")).convert("RGBA")
    ln = s.get("lens")
    if ln and ln["t0"] * k <= t < ln["t1"] * k:
        pop = F.ease((t - ln["t0"] * k) / .3)
        r = int(190 * pop)
        if r > 10:
            tgt = s["animals"][0] if s["animals"] else None
            fx_, fy2 = W / 2, H / 2
            if tgt:
                stt = _actor_state(tgt, ta, dur) or (tgt["x1"], tgt["act"])
                hx, hy = part_off(spec_of(cfg, _cur_species(tgt, ua)), _cur_size(tgt, ua), "head", tgt["x1"] < tgt["x0"], stt[1])
                fx_, fy2 = toS(stt[0] * W + hx, tgt["y"] * H + hy)
            crop, m = _lens(img.convert("RGB"), fx_, fy2, r, 2.4)
            bx, by = W - 60 - r, 470 + r
            img.paste(crop, (bx - r, by - r), m)
            d = ImageDraw.Draw(img, "RGBA")
            d.ellipse((bx - r, by - r, bx + r, by + r), outline=(236, 178, 40, 255), width=12)
            d.ellipse((bx - r - 6, by - r - 6, bx + r + 6, by + r + 6), outline=(80, 50, 10, 255), width=3)
    # финиш кадра: цвет настроения, виньетка, красная рамка, зерно
    img = _post(img, s, t, fi, look).convert("RGBA")
    era = s.get("era")
    if era:
        hud_year(img, str(era["value"]), era.get("unit", "ЛЕТ НАЗАД"), t, frm=era.get("from"))
    tg = s.get("tag")
    if tg and tg.get("title"):
        if not era:
            hud_tag(img, tg["title"], tg.get("sub", ""), t)
        elif t > 1.2:
            hud_tag(img, tg["title"], tg.get("sub", ""), t - 1.2, y=232)
    ag = s.get("age")
    if ag and t > .2:
        hud_age(img, ag["v0"], ag["v1"], ag.get("unit", "years"), t - .2, dur - .2, y=ag.get("y", 196))
    if s.get("badge"):
        hud_badge(img, str(s["badge"]))
    if s.get("mark"):
        hud_mark(img, s["mark"], t)
    if s.get("dash"):
        p_dash(img, [v * (W if i % 2 == 0 else H) for i, v in enumerate(s["dash"])], t)
    tl = s.get("timeline")
    if tl and t > .3:
        hud_timeline(img, tl, t - .3, dur - .3, y=tl.get("y", 440))
    for ar in s.get("arrows", []):
        if ar["t0"] * k <= t < ar["t1"] * k and s["animals"]:
            a = s["animals"][min(len(s["animals"]) - 1, ar.get("who", 0))]
            stt = _actor_state(a, ta, dur)
            if stt:
                sp = spec_of(cfg, _cur_species(a, ua))
                ox, oy = part_off(sp, _cur_size(a, ua), ar.get("part", "body"), a["x1"] < a["x0"], stt[1])
                ax, ay = toS(stt[0] * W + ox, a["y"] * H + oy)
                if -50 < ax < W + 50 and -50 < ay < H + 50:
                    hud_arrow(img, ax, ay, ar["text"], t - ar["t0"] * k, side=ar.get("side", 1), dx=ar.get("dx", 190), dy=ar.get("dy", -170))
    for b in s.get("bursts", []):
        if b["t0"] * k <= t < b["t1"] * k:
            hud_burst(img, b["text"], b.get("x", .5) * W, b.get("y", .4) * H, t - b["t0"] * k, size=b.get("size", 70))
    if s.get("rec"):
        hud_rec(img, t, s.get("rec_t0", 0))
    for a, b, w, key in (spans or []):
        if a <= t < b:
            hud_word(img, w, t - a, key, y=s.get("word_y", .76))
            break
    out = img.convert("RGB")
    tr = s.get("transition")
    if not no_tr:
        if tr == "flash" and t < .22:
            out = Image.blend(out, Image.new("RGB", (W, H), (255, 255, 255)), .7 * (1 - t / .22))
        elif tr == "zoom" and t < .3:
            u = t / .3
            zz = 1 + (1 - F.ease(u)) * .5
            c_ = out.resize((int(W * zz), int(H * zz)), Image.BICUBIC)
            out = c_.crop((int((c_.width - W) / 2), int((c_.height - H) / 2), int((c_.width + W) / 2), int((c_.height + H) / 2)))
        elif tr in (None, "cut") and t < .08:
            out = Image.blend(out, Image.new("RGB", (W, H), (0, 0, 0)), 1 - t / .08)
        if si == len(cfg["scenes"]) - 1 and dur - t < .35:
            out = Image.blend(out, Image.new("RGB", (W, H), (0, 0, 0)), 1 - (dur - t) / .35)
    return out


def preview(cfg, out_png, per=2, cols=6, size=(180, 320)):
    cfg, _ = validate(cfg)
    sc = cfg["scenes"]
    rows = (len(sc) * per + cols - 1) // cols
    sh = Image.new("RGB", (cols * size[0], rows * (size[1] + 16)), (20, 20, 24))
    d = ImageDraw.Draw(sh)
    n = 0
    for si, s in enumerate(sc):
        sp = word_times(s["text"], s["dur"])
        for j in range(per):
            t = s["dur"] * (.3 + .45 * j)
            im = render_frame(cfg, si, min(t, s["dur"] - .05), s["dur"], sp).resize(size)
            x, y = (n % cols) * size[0], (n // cols) * (size[1] + 16)
            sh.paste(im, (x, y + 16))
            d.text((x + 3, y + 1), "сцена %d" % (si + 1), font=F.font(13), fill=(220, 220, 220))
            n += 1
    sh.save(out_png)
    return out_png


# ------------------------------------------------------------------ рендер
def _trim(wav):
    a = np.abs(wav)
    idx = np.where(a > max(.01, a.max() * .05))[0]
    if not len(idx):
        return 0.0, len(wav) / F.SR
    return idx[0] / F.SR, idx[-1] / F.SR


def _transition(prev, im, trn, u, fi):
    """переходы между сценами по первым кадрам новой: u от 0 до 1"""
    if trn == "dissolve":
        return Image.blend(prev, im, u)
    if trn == "whip":
        off = int(H * (1 - u))
        cv = Image.new("RGB", (W, H))
        cv.paste(prev, (0, -(H - off)))
        cv.paste(im, (0, off))
        return cv
    if trn == "swipe":
        cv = Image.new("RGB", (W, H))
        cv.paste(prev, (-int(W * u), 0))
        cv.paste(im, (int(W * (1 - u)), 0))
        a = np.asarray(cv, dtype=np.float32)
        sh = int(46 * math.sin(math.pi * u))
        if sh > 1:
            a = sum(np.roll(a, int(j), axis=1) for j in np.linspace(-sh, sh, 7)) / 7
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if trn == "iris":
        r = (u ** .85) * math.hypot(W, H) * .58
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse((W / 2 - r, H * .55 - r, W / 2 + r, H * .55 + r), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(3))
        out = Image.composite(im, prev, m)
        if 0 < u < 1:
            ImageDraw.Draw(out).ellipse((W / 2 - r, H * .55 - r, W / 2 + r, H * .55 + r), outline=(255, 244, 200), width=8)
        return out
    if trn == "glitch":
        rnd = random.Random(fi)
        a = np.array(im if u > .5 else prev)
        for _ in range(9):
            y0 = rnd.randint(0, H - 50)
            hh = rnd.randint(8, 90)
            a[y0:y0 + hh] = np.roll(a[y0:y0 + hh], rnd.randint(-80, 80), axis=1)
        sh = int(16 * (1 - u))
        a[..., 0] = np.roll(a[..., 0], sh, axis=1)
        a[..., 2] = np.roll(a[..., 2], -sh, axis=1)
        return Image.fromarray(a)
    return im


_TRN_LEN = {"dissolve": .35, "whip": .35, "swipe": .35, "iris": .5, "glitch": .4}


def _duck(wav, n):
    """автоприжатие музыки под голос: 1 — полная громкость, ниже, когда говорит диктор"""
    hop = int(F.SR * .02)
    m = len(wav) // hop
    if m < 2:
        return np.ones(n, dtype=np.float32)
    rms = np.sqrt(np.mean(wav[:m * hop].reshape(m, hop) ** 2, axis=1))
    rms = rms / (np.percentile(rms, 90) + 1e-6)
    e = np.clip(rms, 0, 1)
    e = np.convolve(e, np.ones(8) / 8, "same")
    env = 1 - .6 * np.repeat(e, hop)
    out = np.ones(n, dtype=np.float32)
    out[:min(n, len(env))] = env[:n]
    return out


def _scene_events(s, k, dur):
    """звуковые события сцены (сек от начала сцены): [(t, тег, громкость)] и окна тишины [(t0, t1)]"""
    ev, quiet = [], []
    for e in s.get("sfx", []):
        ev.append((e.get("t", 0) * k, e.get("tag", "whoosh"), e.get("g", .8)))
    for h in ([s["heart"]] if s.get("heart") and not isinstance(s["heart"][0], (list, tuple)) else (s.get("heart") or [])):
        tt, per = h[0], 60.0 / max(30, h[2])
        while tt < h[1]:
            ev.append((tt * k, "heart", .8))
            tt += per
    for c in s.get("cracks", []):
        ev.append((c * k, "crack", .7))
    for c in s.get("squeaks", []):
        ev.append((c * k, "squeak", .6))
    for c in s.get("roars", []):
        ev.append((c * k, "roar", .9))
    for c in s.get("impacts", []):
        ev.append((c * k, "thud", .8))
    for c in _drops(s):
        quiet.append((max(0.0, c * k - .3), c * k))
        ev.append((max(0.0, c * k - 1.3), "riser", .75))
        ev.append((c * k, "boom", 1.0))
    era = s.get("era")
    if era and era.get("from"):
        for i in range(14):
            ev.append((.04 + i * .07, "tick", .3))
        ev.append((1.1, "ding", .4))
    elif s.get("tag"):
        ev.append((.25, "ding", .35))
    for ar in s.get("arrows", []):
        ev.append((ar["t0"] * k + .05, "ding", .35))
    if s.get("age"):
        ev.append((.45, "ding", .3))
    return ev, quiet


def render(cfg, out_mp4, W_out=720, H_out=1280, fps=30, ffmpeg="ffmpeg", voice=None, voice_fn=None, log=print, check=None, music=True, only=None):
    """voice — id голоса; voice_fn(text, voice_id, wav_path). Слова-субтитры по одному ложатся на реальную речь."""
    cfg, _ = validate(cfg)
    work = tempfile.mkdtemp(prefix="animal2d_")
    try:
        idx = list(range(len(cfg["scenes"]))) if not only else [i for i in only if 0 <= i < len(cfg["scenes"])]
        sub = dict(cfg)
        sub["scenes"] = [cfg["scenes"][i] for i in idx]
        durs, spans, wavs = [], [], {}
        for si, s in enumerate(sub["scenes"]):
            if check:
                check()
            txt = re.sub(r"\*", "", s["text"])
            wav = None
            if txt and voice_fn and voice:
                p = os.path.join(work, "v%d.wav" % si)
                try:
                    voice_fn(txt, voice, p)
                    wav = F.read_wav(p)
                except Exception as e:
                    log("голос не получился в сцене %d: %s" % (si + 1, str(e)[:100]))
            lead = 1.0 if (s.get("era") or s.get("tag")) else .3
            if wav is not None:
                a0, a1 = _trim(wav)
                d = max(2.0, lead + len(wav) / F.SR + .5)
                wavs[si] = (wav, lead)
                ws = word_times(s["text"], (a1 - a0) + .4, 0, .2)
                spans.append([(lead + a0 + a, lead + a0 + b, w, k) for a, b, w, k in ws])
            else:
                if s.get("fixed"):
                    d = s["dur"]
                    lead = min(lead, .4)
                else:
                    d = max(s["dur"], lead + len(txt.split()) * .36 + .6) if txt else s["dur"]
                spans.append([(lead + a, lead + b, w, k) for a, b, w, k in word_times(s["text"], d - lead, 0, .3)])
            durs.append(round(d, 3))
        starts = [0.0]
        for d in durs[:-1]:
            starts.append(starts[-1] + d)
        total = sum(durs)
        n = int(total * F.SR) + F.SR
        mix = np.zeros(n, dtype=np.float32)
        for si, s in enumerate(sub["scenes"]):
            a0 = int(starts[si] * F.SR)
            ln = int(durs[si] * F.SR)
            k = durs[si] / s["dur"]
            ev, quiet = _scene_events(s, k, durs[si])
            amb = {"hot": "wind", "rain": "rain", "cold": "wind", "night": "night"}.get(s["pal"], "wind")
            bgm = F.ambience("street" if amb in ("wind", "rain") else "room", s["pal"] == "night", ln)
            if s["pal"] == "rain":
                rr = np.random.default_rng(3)
                bgm = bgm + (np.convolve(rr.standard_normal(ln), np.ones(6) / 6, "same") * .05).astype(np.float32)
            bed = bgm.astype(np.float32).copy()
            if music:
                mood = s.get("mood") or {"hot": "calm", "forest": "calm", "savanna": "calm", "dusk": "sad", "rain": "sad", "cold": "tense", "snow": "tense", "night": "tense"}.get(s["pal"], "calm")
                mp_ = F.music_pad(mood, ln)
                pk_ = float(np.abs(mp_).max())
                bed += mp_ / pk_ * .05 if pk_ > 0 else mp_
            env = np.ones(ln, dtype=np.float32)
            for q0, q1 in quiet:
                i0, i1 = int(q0 * F.SR), min(ln, int(q1 * F.SR))
                env[i0:i1] = 0
                r_ = int(.02 * F.SR)
                if i0 - r_ > 0:
                    env[i0 - r_:i0] = np.linspace(1, 0, r_)
            if si in wavs:
                w, lead = wavs[si]
                env *= _duck(w, ln) if len(w) else 1
            bed = bed * env[:len(bed)] * 2.2
            mix[a0:a0 + ln] += bed[:max(0, min(ln, n - a0))]
            if s.get("transition") in ("flash", "whip", "swipe", "zoom") or s.get("era"):
                sm = F.sfx_sample("whoosh")
                mix[a0:a0 + len(sm)] += sm[:max(0, min(len(sm), n - a0))] * .8
            for (te, tag, g) in ev:
                sm = sx(tag)
                p = a0 + int(max(0, te) * F.SR)
                if p >= n:
                    continue
                mix[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * g
            for a in s["animals"]:
                moving = a["act"] in ("walk", "run") and (abs(a["x1"] - a["x0"]) > .02 or a.get("tread"))
                if not moving:
                    continue
                spk = a.get("morph", [{"species": a["species"]}])[0]["species"] if a.get("morph") else a["species"]
                sp = spec_of(cfg, spk)
                rate = a.get("rate", 1.0)
                if sp.get("biped"):
                    step = (.227 if a["act"] == "walk" else .167) / rate
                    big_ = sp.get("hs", 1) <= 1.1 and a["size"] >= 450 or a.get("heavy")
                else:
                    step = .45 if a["act"] == "walk" else .25
                    big_ = False
                tt = 0.0
                t_end = durs[si] * a.get("until", 1.0)
                tt = durs[si] * a.get("start", 0.0)
                while tt < t_end:
                    sm = sx("thud") if big_ else F.sfx_sample("step")
                    p = a0 + int(tt * F.SR)
                    mix[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * (.3 if big_ else .3)
                    tt += step
            if si in wavs:
                w, lead = wavs[si]
                p = a0 + int(lead * F.SR)
                mix[p:p + len(w)] += w[:max(0, min(len(w), n - p))] * 1.5
        body = mix[:int(total * F.SR)]
        rms = float(np.sqrt(np.mean(body ** 2))) + 1e-9
        mix = np.tanh(mix * (.13 / rms) * 1.0) * .95          # громкость по среднему + мягкий ограничитель пиков
        apath = os.path.join(work, "a.wav")
        F.write_wav(apath, np.clip(mix, -1, 1)[:int(total * F.SR)])
        log("сцен: %d, длина %.0f с" % (len(durs), total))
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-i", apath,
               "-vf", ("scale=%d:%d:flags=lanczos" % (W_out, H_out)) if (W_out, H_out) != (W, H) else "null", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4]
        os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        cnt = 0
        prev_last = None
        tf = int(total * fps)
        for si, s in enumerate(sub["scenes"]):
            nf = int(durs[si] * fps)
            for fi in range(nf):
                if check:
                    check()
                tt = fi / fps
                im = render_frame(sub, si, tt, durs[si], spans[si], fi=cnt)
                trn = s.get("transition")
                win = _TRN_LEN.get(trn, 0)
                if prev_last is not None and win and tt < win:
                    im = _transition(prev_last, im, trn, F.ease(tt / win), cnt)
                if fi == nf - 1:
                    prev_last = im
                pr.stdin.write(im.tobytes())
                cnt += 1
                if cnt % (fps * 10) == 0:
                    log("рендер: %d%%" % (100 * cnt / max(1, tf)))
        pr.stdin.close()
        pr.wait()
        return {"out": out_mp4, "dur": total, "durs": durs}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def sample_trex():
    """ролик «Малыш тираннозавр: жизнь с яйца» для Shorts (~48 с): яйцо, вылупление, опасность, рост, взрослый, финал-вопрос"""
    EGGS = [dict(dx=0, dy=0, size=340, hero=True, pk=[[0, .06], [5.5, .3]]), dict(dx=-.25, dy=-.012, size=270, p=0.0), dict(dx=.26, dy=-.01, size=255, p=0.0)]
    NEST = {"x": .5, "y": .8}
    sc = []
    # 1. Крючок: сильный кадр + вопрос, отъезд от яйца
    sc.append(dict(dur=5.5, fixed=True, view="surface", pal="dusk", grade="warm", text="А вы знали, что самый страшный хищник начинал с *яйца*?", word_y=.70,
                   era={"value": "68 000 000", "unit": "ЛЕТ НАЗАД", "from": True}, nest=dict(NEST, eggs=EGGS), props=["motes"], hand=.8, heart=[.3, 5.3, 70],
                   sfx=[{"t": 3.6, "tag": "crack", "g": .5}], animals=[], dof=True, cam={"type": "push", "punch": True}, transition="cut",
                   shots=[{"t": 0, "z": 2.3, "f": "egg"}, {"t": .5, "z": 1.7, "f": "egg"}, {"t": 1, "z": 1.12, "f": "wide", "fx": .5, "fy": .62}]))
    # 2. Вылупление: тишина перед ударом, слоу-мо, писк
    e2 = [dict(EGGS[0], pk=[[0, .3], [2.2, .47], [2.5, .56], [3.4, .78], [4.5, 1.0], [6.5, 1.0]]), EGGS[1], EGGS[2]]
    sc.append(dict(dur=6.5, fixed=True, view="surface", pal="dusk", grade="warm", text="Примерно через *80 дней* скорлупа треснула, и на свет появился *малыш*.", word_y=.70,
                   nest=dict(NEST, eggs=e2), props=["motes"], hand=.9, slomo=[2.3, 3.4, .4], drops=[2.35], cracks=[.5, 1.2, 1.75], squeaks=[4.3],
                   bursts=[{"t0": 4.3, "t1": 5.7, "text": "ПИИ!", "x": .8, "y": .21, "size": 56}],
                   heart=[[0, 2.0, 95], [2.8, 6.4, 125]], animals=[], dof=True, cam={"type": "push", "punch": True}, transition="join",
                   shots=[{"t": 0, "z": 2.3, "f": "egg"}, {"t": .34, "z": 2.9, "f": "egg"}, {"t": .56, "z": 1.9, "f": "egg"}, {"t": 1, "z": 1.5, "f": "egg"}]))
    # 3. Малыш: пух, зубки, следы
    nest3 = {"x": .26, "y": .84, "w": .8, "eggs": [dict(dx=0, dy=0, size=250, state="hatched"), dict(dx=.2, dy=-.01, size=225, p=.03)]}
    sc.append(dict(dur=6.0, fixed=True, view="surface", pal="forest", grade="warm", text="Малыш был размером *с индюка* и, возможно, покрыт *пухом*.", word_y=.70,
                   tag={"title": "ТИРАННОЗАВР", "sub": "МАЛЫШ"}, age={"v0": 1, "v1": 1, "unit": "days"}, nest=nest3, props=["motes"], hand=1.0, prints=True, squeaks=[.5],
                   animals=[dict(species="trex_baby", act="walk", x0=.44, x1=.6, y=.82, size=430, until=.45, rate=1.25), dict(species="trex_baby", act="stand", x0=.6, x1=.6, y=.82, size=430, start=.45)],
                   arrows=[{"t0": 2.0, "t1": 3.9, "part": "body", "text": "ПУШОК", "side": -1, "who": 1}, {"t0": 3.4, "t1": 5.6, "part": "teeth", "text": "ОСТРЫЕ ЗУБКИ", "side": -1, "who": 1, "dx": 150, "dy": -150}],
                   cam={"type": "push", "punch": True}, transition="iris", parallax=.8,
                   dof=True, shots=[{"t": 0, "z": 1.1, "f": "wide", "fx": .5, "fy": .62}, {"t": .4, "z": 1.45, "f": "animal", "who": 0}, {"t": .72, "z": 1.9, "f": "head", "who": 1}, {"t": 1, "z": 1.35, "f": "animal", "who": 1}]))
    # 4. Опасность: тень хищника, REC, красная рамка
    sc.append(dict(dur=6.0, fixed=True, view="surface", pal="dusk", grade="cool", text="Но мир был *опасен*, и выживал далеко *не каждый* малыш.", word_y=.70,
                   rec=True, danger=[3.0, 6.0], hand=3.5, drops=[3.4], shadow={"x0": 1.45, "x1": .8, "y": .8, "size": 760, "t0": .3, "t1": 3.4}, props=["motes"],
                   animals=[dict(species="trex_baby", act="stand", x0=.3, x1=.3, y=.8, size=430, until=.58), dict(species="trex_baby", act="run", x0=.3, x1=-.45, y=.8, size=430, start=.58, rate=1.4)],
                   cam={"type": "push"}, transition="glitch", parallax=.8,
                   shots=[{"t": 0, "z": 1.1, "f": "wide", "fx": .5, "fy": .62}, {"t": .5, "z": 1.5, "f": "animal", "who": 0}, {"t": 1, "z": 1.15, "f": "wide", "fx": .42, "fy": .62}]))
    # 5. Рост: перетекание малыш → подросток на бегу, лента фона, пыль
    sc.append(dict(dur=6.5, fixed=True, view="surface", pal="savanna", grade="gold", text="Росли они *стремительно*: подросток набирал *до 2 килограммов* в день.", word_y=.70,
                   age={"v0": 1, "v1": 14, "unit": "years"}, scroll=560, dust=True, hand=2.0,
                   animals=[dict(species="trex_baby", act="run", x0=.4, x1=.4, y=.8, size=400, tread=True, rate=.9,
                                 morph=[{"species": "trex_baby", "size": 400, "t": 0.0}, {"species": "trex_kid", "size": 480, "t": .34}, {"species": "trex_teen", "size": 580, "t": .68}])],
                   arrows=[{"t0": 3.6, "t1": 5.8, "part": "body", "text": "+2 КГ В ДЕНЬ", "side": 1, "dx": 150, "dy": -230}],
                   cam={"type": "push"}, transition="swipe", mood="action",
                   shots=[{"t": 0, "z": 1.15, "f": "body"}, {"t": 1, "z": 1.4, "f": "chest"}]))
    # 6. Взрослый: размер, рык, зум в глаз
    sc.append(dict(dur=6.0, fixed=True, view="surface", pal="savanna", grade="warm", text="К двадцати годам он вырос до *12 метров* и *8 тонн*.", word_y=.70,
                   tag={"title": "ТИРАННОЗАВР РЕКС", "sub": "ВЗРОСЛЫЙ"}, age={"v0": 14, "v1": 20, "unit": "years"}, scale={"label": "12 М", "human": True, "hk": .15, "hlabel": "ЧЕЛОВЕК", "human_side": "right"},
                   drops=[3.4], roars=[3.5], bursts=[{"t0": 3.5, "t1": 5.0, "text": "РРРРР!", "x": .27, "y": .4, "size": 64}], hand=1.2, props=["motes"], dof=True,
                   animals=[dict(species="trex_adult", act="stand", x0=.45, x1=.45, y=.8, size=560, until=.55), dict(species="trex_adult", act="roar", x0=.45, x1=.45, y=.8, size=560, start=.55)],
                   cam={"type": "push"}, transition="zoom", parallax=.8,
                   shots=[{"t": 0, "z": 1.0, "f": "wide", "fx": .5, "fy": .55}, {"t": .48, "z": 1.05, "f": "wide", "fx": .5, "fy": .55}, {"t": .66, "z": 1.7, "f": "head", "who": 1}, {"t": .86, "z": 1.9, "f": "head", "who": 1}, {"t": 1, "z": 2.6, "f": "eye", "who": 1}]))
    # 7. Укус: крупный план пасти, подпись, рентген
    sc.append(dict(dur=6.0, fixed=True, view="surface", pal="hot", grade="warm", text="Его укус *дробил кости*, а зубы были размером *с банан*.", word_y=.70,
                   roars=[.4], xray=[3.9, 5.5], hand=1.4, props=["motes"], dof=True,
                   animals=[dict(species="trex_adult", act="roar", x0=.4, x1=.4, y=.84, size=760)],
                   arrows=[{"t0": 1.4, "t1": 3.8, "part": "teeth", "text": "ЗУБЫ С БАНАН", "side": -1, "dx": 190, "dy": -230}],
                   cam={"type": "push", "punch": True}, transition="flash",
                   shots=[{"t": 0, "z": 1.6, "f": "head"}, {"t": .5, "z": 2.0, "f": "teeth"}, {"t": 1, "z": 1.5, "f": "head"}]))
    # 8. Финал: шкала жизни, окаменение, вопрос в конце
    sc.append(dict(dur=6.0, fixed=True, view="surface", pal="dusk", grade="warm", text="Он прожил около *28 лет*. А что было дальше? *Продолжение* следует…", word_y=.70,
                   timeline={"marks": [[0, "ЯЙЦО"], [.18, "5"], [.45, "14"], [.7, "20"], [1, "28 ЛЕТ"]], "pos": [0, 1], "y": 440}, fossil=[3.8, 5.6], hand=1.0, props=["motes"],
                   bursts=[{"t0": 4.0, "t1": 6.0, "text": "ЧТО ДАЛЬШЕ?", "x": .5, "y": .5, "size": 40}],
                   animals=[dict(species="trex_adult", act="walk", x0=.25, x1=.7, y=.82, size=470, rate=.7, heavy=True)], prints=True,
                   cam={"type": "push"}, transition="dissolve", parallax=.8,
                   shots=[{"t": 0, "z": 1.35, "f": "animal"}, {"t": 1, "z": 1.0, "f": "wide", "fx": .5, "fy": .6}]))
    cfg = {"title": "Малыш тираннозавр: жизнь с яйца", "animals": {}, "scenes": sc}
    return validate(cfg)[0]


def post_check(video, ffmpeg, cfg, expect_voice=True):
    return F._basic_video_check(video, ffmpeg, expect_voice) + ["сцена %d: %s" % (x["scene"], x["msg"]) for x in analyze(cfg) if x["kind"] in ("empty", "no_species", "off", "static")]
