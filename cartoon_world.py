# -*- coding: utf-8 -*-
"""cartoon_world.py - мультяшные 2D-фоны NBS PREMIUM v4.7 (агент B).

Публичный API
    BG_NAMES                      список имён фонов
    PALS                          палитры: day | golden | warm | night | gray
    make_bg(name, size=(720,1280), opt=None, t=0.0) -> PIL.Image RGB
    bg_layers(name, size=(720,1280), opt=None)      -> [(PIL RGBA, depth 0..1), ...]
    bg_info(name)                 -> dict (описание, палитра по умолчанию, опции)
    clear_cache()

opt (все необязательны):
    pal / tod   night | day | warm | golden | gray (синонимы: dawn, morning, dusk, sunset, evening ...)
    parallax    -1..1  сдвиг слоёв: dx = parallax*depth*14*t px (на ширине 720), не дальше 5 % ширины
    sway        px     дрожь моста/цепей (слои bridge/chain/rail), синус по t
    cloud_speed px/с   скорость облаков (по умолчанию 7)
    view        'side' | 'along'   вид моста (bridge_day: side, bridge_golden: along)
    broken      True   разрыв пролёта (bridge_day, river_day)
    chains      False  убрать цепи (bridge_deck_close)
    tree        False  убрать дерево (park_golden)
    lit         True/False   включённая лампа (спальни; по умолчанию: warm - да)
    boats       False  убрать лодки (aerial_town_day)
    seed        int    вариация случайных деталей
    c0, c1, angle        цвета и угол для plain_gradient (hex, градусы)
Всё тяжёлое (слои) рисуется один раз в 2x и кэшируется (<=12 записей), t влияет только
на лёгкую анимацию: облака, рябь воды, мерцание звёзд/огней/ламп, дрожь моста, параллакс.
Только PIL + numpy + stdlib, Python 3.8+. Без текста в кадре.
"""
import math
import random
import collections

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

INK = (11, 10, 12)
PLUM = (36, 23, 38)

BG_NAMES = [
    "bedroom_night", "bedroom_morning", "bedroom_warm", "room_dark",
    "bridge_day", "bridge_golden", "bridge_deck_close",
    "street_cobble_day", "river_day", "park_golden", "aerial_town_day",
    "sky_clouds", "infographic_navy", "infographic_dark_red",
    "infographic_warm", "plain_gradient",
]

DEFAULT_PAL = {
    "bedroom_night": "night", "bedroom_morning": "gray", "bedroom_warm": "warm",
    "room_dark": "night", "bridge_day": "day", "bridge_golden": "golden",
    "bridge_deck_close": "day", "street_cobble_day": "day", "river_day": "day",
    "park_golden": "golden", "aerial_town_day": "day", "sky_clouds": "day",
    "infographic_navy": "night", "infographic_dark_red": "night",
    "infographic_warm": "warm", "plain_gradient": "night",
}

INFO = {
    "bedroom_night": "спальня ночью: синяя, окно с луной, кровать, тумбочка",
    "bedroom_morning": "спальня серым унылым утром (будильник на тумбочке рисует cartoon_fx)",
    "bedroom_warm": "тёплая светлая спальня с лампой (после Night Shift / вечер)",
    "room_dark": "тёмная комната друга: окно с огнями города, постер ДНК, полка, пуф",
    "bridge_day": "настил моста сбоку: башня, цепи, река, городок, небо",
    "bridge_golden": "мост вдоль настила в закат: башня-ворота в солнце, длинные тени",
    "bridge_deck_close": "настил и цепи крупно (размытая река внизу)",
    "street_cobble_day": "булыжная мостовая, каменный парапет с аркой, старый город",
    "river_day": "река днём: берега, лес, мост вдали, камыш, рябь",
    "park_golden": "парк на закате: большое дерево, трава, цветы, озеро вдали",
    "aerial_town_day": "вид сверху: городок, река, мост, парк, лодки",
    "sky_clouds": "чистое небо с облаками (три плана)",
    "infographic_navy": "тёмно-синий фон для инфографики (звёзды, свечение)",
    "infographic_dark_red": "тёмно-красный фон тревоги/дефицита",
    "infographic_warm": "тёплый кремово-янтарный фон для инфографики",
    "plain_gradient": "простой градиент (opt c0, c1, angle)",
}

# --------------------------------------------------------------------------- цвет


def hx(s):
    s = s.lstrip('#')
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def clampi(v):
    return max(0, min(255, int(round(v))))


def mix(a, b, t):
    return tuple(clampi(a[i] * (1 - t) + b[i] * t) for i in range(3))


def mul(c, m):
    if isinstance(m, (tuple, list)):
        return tuple(clampi(c[i] * m[i]) for i in range(3))
    return tuple(clampi(c[i] * m) for i in range(3))


def lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


PALS = {
    "day": dict(sky=[(0, '#5997e2'), (1, '#a9bfe8')], tint=(1, 1, 1), sat=1.0,
                shade=(0.66, 0.72, 0.86), water=('#8cc4ee', '#3a82c6'),
                cloud=('#f8faff', '#cdd8f4'), hor='#b4c8ec', k=1.0, stars=False,
                glow=0.0, win=('#79aee8', '#cfe3f7'), itint=(1.03, 1.03, 1.02), isat=1.0),
    "golden": dict(sky=[(0, '#4a3a7c'), (0.5, '#a65a92'), (1, '#ffc77a')], tint=(1.08, 0.9, 0.78),
                   sat=1.05, shade=(0.52, 0.48, 0.72), water=('#f2b494', '#5a4580'),
                   cloud=('#ffd5b4', '#9c6aa6'), hor='#ffc07a', k=1.0, stars=False,
                   glow=1.0, win=('#6b4a8c', '#f0925a'), itint=(1.06, 0.93, 0.82), isat=1.0),
    "warm": dict(sky=[(0, '#6f9ee0'), (0.6, '#f3cba0'), (1, '#ffe6b4')], tint=(1.06, 0.97, 0.86),
                 sat=1.0, shade=(0.6, 0.55, 0.72), water=('#a8d0e8', '#4a8fb8'),
                 cloud=('#fff4e0', '#e8c9a8'), hor='#ffe0a8', k=1.0, stars=False,
                 glow=0.5, win=('#6b4a8c', '#f0925a'), itint=(1.0, 1.0, 1.0), isat=1.0),
    "night": dict(sky=[(0, '#070b24'), (1, '#2a3a7a')], tint=(0.42, 0.5, 0.86), sat=0.9,
                  shade=(0.5, 0.55, 0.9), water=('#1d2f6e', '#0a1136'),
                  cloud=('#3a4a8a', '#222c66'), hor='#2f3f86', k=0.0, stars=True,
                  glow=0.0, win=('#0d1b52', '#1c3a86'), itint=(1, 1, 1), isat=1.0),
    "gray": dict(sky=[(0, '#8d99ab'), (1, '#d4d4cc')], tint=(0.93, 0.93, 0.9), sat=0.5,
                 shade=(0.7, 0.72, 0.78), water=('#a6b4bf', '#6b8091'),
                 cloud=('#eef0f0', '#c0c6ca'), hor='#d0d2cc', k=0.7, stars=False,
                 glow=0.0, win=('#a9b2c2', '#dcdacb'), itint=(0.95, 0.95, 0.92), isat=0.55),
}
PAL_ALIAS = {
    "dawn": "warm", "morning": "gray", "dull": "gray", "overcast": "gray", "dusk": "golden",
    "sunset": "golden", "evening": "golden", "sunrise": "warm", "noon": "day", "midday": "day",
    "light": "day", "dark": "night", "cold": "night", "cold_blue": "night",
}


class Pal(object):
    def __init__(s, name):
        s.name = name
        d = PALS[name]
        for k_, v in d.items():
            setattr(s, k_, v)
        s.cl0 = hx(s.cloud[0])
        s.cl1 = hx(s.cloud[1])
        s.horc = hx(s.hor)

    def c(s, h):
        """внешний материал: насыщенность + тон палитры."""
        c = hx(h) if isinstance(h, str) else tuple(h)
        l = lum(c)
        c = tuple(l + (c[i] - l) * s.sat for i in range(3))
        return tuple(clampi(c[i] * s.tint[i]) for i in range(3))

    def hz(s, col, t):
        return mix(col, s.horc, t)

    def sh(s, col, amt=1.0):
        m = tuple(1 - (1 - s.shade[i]) * amt for i in range(3))
        return mul(col, m)

    def r(s, night, warm):
        """внутренний цвет: ночь -> тёплый по палитре комнаты."""
        a = hx(night) if isinstance(night, str) else night
        b = hx(warm) if isinstance(warm, str) else warm
        c = mix(a, b, s.k)
        l = lum(c)
        c = tuple(l + (c[i] - l) * s.isat for i in range(3))
        return tuple(clampi(c[i] * s.itint[i]) for i in range(3))


def norm_pal(opt, default):
    p = None
    if opt:
        p = opt.get("pal") or opt.get("tod") or opt.get("time")
    if not p:
        return default
    p = str(p).lower()
    p = PAL_ALIAS.get(p, p)
    return p if p in PALS else default


# --------------------------------------------------------------------------- холст


class Cv(object):
    """холст в дизайн-координатах (720 x 1280), рисует в k раз крупнее."""

    def __init__(s, w, h, k, opaque=False):
        s.k = k
        s.w = w
        s.h = h
        s.im = Image.new('RGBA', (int(round(w * k)), int(round(h * k))),
                         (0, 0, 0, 255) if opaque else (0, 0, 0, 0))
        s.d = ImageDraw.Draw(s.im)

    def _p(s, pts):
        k = s.k
        return [(x * k, y * k) for x, y in pts]

    def _w(s, w):
        return max(1, int(round(w * s.k)))

    @staticmethod
    def _f(c):
        return (int(c[0]), int(c[1]), int(c[2]), 255)

    def poly(s, pts, fill=None, ink=0, col=INK):
        p = s._p(pts)
        if fill is not None:
            s.d.polygon(p, fill=s._f(fill))
        if ink:
            s.d.line(p + [p[0]], fill=s._f(col), width=s._w(ink), joint='curve')

    def rect(s, x0, y0, x1, y1, fill=None, ink=0, col=INK):
        s.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill, ink, col)

    def ell(s, cx, cy, rx, ry, fill=None, ink=0, col=INK):
        k = s.k
        box = [(cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k]
        if fill is not None:
            s.d.ellipse(box, fill=s._f(fill))
        if ink:
            s.d.ellipse(box, outline=s._f(col), width=s._w(ink))

    def line(s, pts, w, col=INK, caps=True):
        p = s._p(pts)
        wd = s._w(w)
        s.d.line(p, fill=s._f(col), width=wd, joint='curve')
        if caps and wd > 3:
            r = wd / 2.0
            for q in (p[0], p[-1]):
                s.d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], fill=s._f(col))

    def rrect_pts(s, x0, y0, x1, y1, r, n=7):
        r = min(r, (x1 - x0) / 2.0, (y1 - y0) / 2.0)
        pts = []
        for (cx, cy, a0) in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
            for i in range(n + 1):
                a = math.radians(a0 + 90.0 * i / n)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return pts

    def rrect(s, x0, y0, x1, y1, r, fill=None, ink=0, col=INK):
        s.poly(s.rrect_pts(x0, y0, x1, y1, r), fill, ink, col)

    def _bbox(s, p, pad=0):
        xs = [q[0] for q in p]
        ys = [q[1] for q in p]
        x0 = max(0, int(min(xs)) - pad)
        y0 = max(0, int(min(ys)) - pad)
        x1 = min(s.im.width, int(max(xs)) + pad + 1)
        y1 = min(s.im.height, int(max(ys)) + pad + 1)
        return x0, y0, x1, y1

    def tpoly(s, pts, rgba, blur=0):
        """полупрозрачный многоугольник (тени, свет); blur в дизайн-единицах."""
        p = s._p(pts)
        pad = int(blur * s.k * 3) + 2
        x0, y0, x1, y1 = s._bbox(p, pad)
        if x1 <= x0 or y1 <= y0:
            return
        m = Image.new('L', (x1 - x0, y1 - y0), 0)
        ImageDraw.Draw(m).polygon([(a - x0, b - y0) for a, b in p], fill=int(rgba[3]))
        if blur:
            m = m.filter(ImageFilter.GaussianBlur(blur * s.k))
        lay = Image.new('RGBA', m.size, (int(rgba[0]), int(rgba[1]), int(rgba[2]), 0))
        lay.putalpha(m)
        s.im.alpha_composite(lay, dest=(x0, y0))

    def tell(s, cx, cy, rx, ry, rgba, blur=0):
        pts = [(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 48, endpoint=False)]
        s.tpoly(pts, rgba, blur)

    def glow(s, cx, cy, r, col, alpha=1.0, power=2.0, sy=1.0):
        k = s.k
        x0 = max(0, int((cx - r) * k))
        y0 = max(0, int((cy - r * sy) * k))
        x1 = min(s.im.width, int((cx + r) * k))
        y1 = min(s.im.height, int((cy + r * sy) * k))
        if x1 <= x0 or y1 <= y0:
            return
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        d = np.sqrt(((xx / k - cx) / r) ** 2 + ((yy / k - cy) / (r * sy)) ** 2)
        a = np.clip(1 - d, 0, 1) ** power * alpha
        arr = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
        arr[..., 0], arr[..., 1], arr[..., 2] = col[0], col[1], col[2]
        arr[..., 3] = np.clip(a * 255, 0, 255).astype(np.uint8)
        s.im.alpha_composite(Image.fromarray(arr, 'RGBA'), dest=(x0, y0))

    def gradpoly(s, pts, c0, c1, y0=None, y1=None):
        """вертикальный градиент c0->c1 внутри многоугольника."""
        p = s._p(pts)
        bx0, by0, bx1, by1 = s._bbox(p)
        if bx1 <= bx0 or by1 <= by0:
            return
        ya = by0 if y0 is None else y0 * s.k
        yb = by1 if y1 is None else y1 * s.k
        t = np.clip((np.arange(by0, by1, dtype=np.float32) - ya) / max(1.0, yb - ya), 0, 1)
        arr = np.zeros((by1 - by0, bx1 - bx0, 3), np.float32)
        for i in range(3):
            arr[..., i] = (c0[i] + (c1[i] - c0[i]) * t)[:, None]
        g = Image.fromarray(arr.astype(np.uint8), 'RGB')
        m = Image.new('L', g.size, 0)
        ImageDraw.Draw(m).polygon([(a - bx0, b - by0) for a, b in p], fill=255)
        s.im.paste(g, (bx0, by0), m)

    def vgrad(s, stops, y0=0, y1=None, x0=0, x1=None):
        """вертикальный градиент в прямоугольнике; stops [(t, rgb)]."""
        y1 = s.h if y1 is None else y1
        x1 = s.w if x1 is None else x1
        a0, a1 = int(y0 * s.k), int(y1 * s.k)
        b0, b1 = int(x0 * s.k), int(x1 * s.k)
        a0, a1 = max(0, a0), min(s.im.height, a1)
        b0, b1 = max(0, b0), min(s.im.width, b1)
        if a1 <= a0 or b1 <= b0:
            return
        t = np.linspace(0, 1, a1 - a0, dtype=np.float32)
        pos = [q[0] for q in stops]
        cols = np.array([q[1] for q in stops], np.float32)
        col = np.stack([np.interp(t, pos, cols[:, i]) for i in range(3)], -1)
        arr = np.broadcast_to(col[:, None, :], (a1 - a0, b1 - b0, 3)).astype(np.uint8)
        s.im.paste(Image.fromarray(np.ascontiguousarray(arr), 'RGB'), (b0, a0))


class Layer(object):
    def __init__(s, img, ox, oy, depth, anim=None, name='', **meta):
        s.img = img
        s.ox = ox
        s.oy = oy
        s.depth = depth
        s.anim = anim
        s.name = name
        s.meta = meta


class Builder(object):
    def __init__(s, name, size, opt, palname):
        s.name = name
        s.w, s.h = int(size[0]), int(size[1])
        s.opt = opt or {}
        s.pal = Pal(palname)
        s.k = 2.0 * max(s.w / 720.0, s.h / 1280.0)
        s.m = max(s.w / 720.0, s.h / 1280.0)         # дизайн-единиц -> финальных px
        s.layers = []
        s.twinkles = []     # (x,y,r,phase,speed,(r,g,b),min_a,cross) в финальных px
        s.glows = []        # (sprite RGBA, x, y, base, amp, speed)
        s.rng = random.Random(int(s.opt.get("seed", 0)) * 7919 + sum(ord(c) for c in name))

    def cv(s, opaque=False, wide=1.0):
        return Cv(720 * wide, 1280, s.k, opaque)

    def _fit(s, im, wide=1.0):
        rw, rh = int(round(720 * wide * s.m)), int(round(1280 * s.m))
        im = im.resize((rw, rh), Image.LANCZOS)
        if wide == 1.0:
            ox = (rw - s.w) // 2
            oy = int((rh - s.h) * 0.5)
            im = im.crop((ox, oy, ox + s.w, oy + s.h))
        return im

    def off(s):
        """смещение дизайн->финал (для cover-кропа)."""
        rw, rh = int(round(720 * s.m)), int(round(1280 * s.m))
        return (rw - s.w) // 2, int((rh - s.h) * 0.5)

    def px(s, x, y):
        ox, oy = s.off()
        return x * s.m - ox, y * s.m - oy

    def add(s, cv, depth, anim=None, name='', opaque=False, wide=1.0, **meta):
        im = s._fit(cv.im, wide)
        if opaque:
            s.layers.append(Layer(im.convert('RGB'), 0, 0, depth, anim, name, **meta))
            return
        if wide != 1.0:
            s.layers.append(Layer(im, 0, 0, depth, anim, name, **meta))
            return
        bb = im.getchannel('A').getbbox()
        if bb is None:
            return
        s.layers.append(Layer(im.crop(bb), bb[0], bb[1], depth, anim, name, **meta))

    def twinkle(s, x, y, r, col=(255, 255, 255), min_a=0.35, cross=False, speed=None):
        px, py = s.px(x, y)
        s.twinkles.append((px, py, max(0.6, r * s.m), s.rng.uniform(0, 6.28),
                           speed or s.rng.uniform(1.2, 3.2), col, min_a, cross))

    def glow_sprite(s, x, y, r, col, base=0.8, amp=0.0, speed=1.0, sy=1.0, power=2.0):
        c = Cv(720, 1280, s.k)
        c.glow(x, y, r, col, 1.0, power, sy)
        im = s._fit(c.im)
        bb = im.getchannel('A').getbbox()
        if bb:
            s.glows.append((im.crop(bb), bb[0], bb[1], base, amp, speed))


# --------------------------------------------------------------------------- общие элементы


def cloud_shape(cv, cx, cy, sc, P):
    parts = [(0, 0, 70, 26), (-48, 8, 45, 20), (52, 6, 50, 22), (-12, -16, 40, 26), (24, -10, 36, 22)]
    for (dx, dy, rx, ry) in parts:
        cv.ell(cx + dx * sc, cy + dy * sc, rx * sc, ry * sc, fill=P.cl1)
    for (dx, dy, rx, ry) in parts:
        cv.ell(cx + dx * sc - 3 * sc, cy + dy * sc - 8 * sc, rx * sc * 0.93, ry * sc * 0.78, fill=P.cl0)


def streak_cloud(cv, cx, cy, sc, P):
    for i, (dx, dy, rx, ry) in enumerate([(0, 0, 240, 11), (60, 15, 170, 8), (-80, -14, 150, 7)]):
        col = mix(P.cl0, P.cl1, 0.2 + 0.25 * i)
        cv.ell(cx + dx * sc, cy + dy * sc, rx * sc, ry * sc, fill=col)


def sky_layer(B, yh=470, sun=None, moon=None, stars=True):
    """непрозрачное небо: градиент до горизонта yh + свечение солнца / луна / звёзды."""
    P = B.pal
    cv = B.cv(opaque=True)
    H = cv.im.height
    ys = np.arange(H, dtype=np.float32) / B.k
    t = np.clip(ys / float(yh), 0, 1)
    pos = [q[0] for q in P.sky]
    cols = np.array([hx(q[1]) for q in P.sky], np.float32)
    col = np.stack([np.interp(t, pos, cols[:, i]) for i in range(3)], -1)
    arr = np.broadcast_to(col[:, None, :], (H, cv.im.width, 3)).astype(np.uint8)
    cv.im.paste(Image.fromarray(np.ascontiguousarray(arr), 'RGB'))
    if sun and P.glow > 0:
        sx, sy = sun
        cv.glow(sx, sy, 520, mix(P.horc, (255, 235, 190), 0.5), 0.85 * P.glow, 1.7, 0.9)
        cv.glow(sx, sy, 190, (255, 240, 200), 0.9 * P.glow, 1.6)
        cv.ell(sx, sy, 38, 38, fill=(255, 245, 210))
    if P.stars and stars:
        rng = B.rng
        for i in range(70):
            x, y = rng.uniform(0, 720), rng.uniform(0, yh * 0.95)
            r = rng.uniform(0.8, 2.0)
            cv.ell(x, y, r, r, fill=(230, 236, 255))
            if i % 3 == 0:
                B.twinkle(x, y, r + 0.4, (255, 255, 255), 0.25, r > 1.6)
    if moon and P.stars:
        mx, my, mr = moon
        cv.glow(mx, my, mr * 3.2, (150, 175, 255), 0.5, 2.0)
        cv.ell(mx, my, mr, mr, fill=(246, 241, 214))
        cv.ell(mx + mr * 0.38, my - mr * 0.18, mr * 0.88, mr * 0.88, fill=P.sky and mix(hx(P.sky[0][1]), hx(P.sky[-1][1]), min(1, my / float(yh))))
    B.add(cv, 0.0, name='sky', opaque=True)


def clouds_layer(B, specs, depth=0.08, style='puff', speed=None):
    P = B.pal
    cv = B.cv(wide=2.0)
    for (cx, cy, sc) in specs:
        for off in (0, 720):
            if style == 'streak':
                streak_cloud(cv, cx + off, cy, sc, P)
            else:
                cloud_shape(cv, cx + off, cy, sc, P)
    B.add(cv, depth, anim='clouds', name='clouds', wide=2.0,
          speed=(B.opt.get("cloud_speed", 7.0) if speed is None else speed) * (0.6 + depth))


def ridge(cv, base, amp, col, seed, freq, ybot, ink=0):
    r = random.Random(seed)
    ph = [r.random() * 6 for _ in range(4)]
    pts = []
    for x in range(-10, 740, 6):
        y = base - amp * (0.5 * math.sin(x * freq + ph[0]) + 0.3 * math.sin(x * freq * 2.3 + ph[1]) + 0.2 * math.sin(x * freq * 4.1 + ph[2]))
        pts.append((x, y))
    cv.poly(pts + [(740, ybot), (-10, ybot)], fill=col)
    if ink:
        cv.line(pts, ink, INK, caps=False)


def tree_round(cv, P, x, y, r, haze=0.0, ink=1.6, seed=0):
    rng = random.Random(seed + int(x))
    dk = P.hz(P.c('#4b8f4a' if rng.random() < 0.6 else '#5ea052'), haze)
    hi = P.hz(P.c('#7fbc4e'), haze)
    cv.rect(x - r * 0.1, y - r * 0.2, x + r * 0.1, y + r * 0.6, fill=P.hz(P.c('#7a5236'), haze))
    cv.ell(x, y - r * 0.5, r, r * 0.92, fill=dk, ink=ink)
    cv.ell(x - r * 0.18, y - r * 0.72, r * 0.62, r * 0.55, fill=hi)
    cv.tell(x + r * 0.35, y - r * 0.2, r * 0.7, r * 0.6, (0, 0, 40, 40))


def town_row(cv, P, ybase, x0, x1, hmin, hmax, haze, seed, ink=1.2, church=None):
    rng = random.Random(seed)
    walls = ['#f3dcae', '#e9b78e', '#cfd9ea', '#efe6cf', '#e8c1a8']
    roofs = ['#d9503f', '#c24a36', '#b5593d', '#a44a3a']
    x = x0
    while x < x1:
        w = rng.uniform(26, 48)
        h = rng.uniform(hmin, hmax)
        rh = h * rng.uniform(0.35, 0.6)
        wall = P.hz(P.c(rng.choice(walls)), haze)
        roof = P.hz(P.c(rng.choice(roofs)), haze)
        cv.poly([(x, ybase), (x, ybase - h), (x + w, ybase - h), (x + w, ybase)], fill=wall, ink=ink)
        cv.poly([(x - 3, ybase - h), (x + w / 2.0, ybase - h - rh), (x + w + 3, ybase - h)], fill=roof, ink=ink)
        win = mul(wall, 0.45)
        for wy in (ybase - h * 0.75, ybase - h * 0.38):
            for wx in (x + w * 0.25, x + w * 0.65):
                cv.rect(wx, wy, wx + 5, wy + 7, fill=win)
        x += w + rng.uniform(-2, 5)
    if church:
        cx, hh = church
        body = P.hz(P.c('#eadcc0'), haze)
        cv.rect(cx - 17, ybase - hh, cx + 17, ybase, fill=body, ink=ink)
        cv.poly([(cx - 20, ybase - hh), (cx, ybase - hh * 1.75), (cx + 20, ybase - hh)], fill=P.hz(P.c('#b5593d'), haze), ink=ink)
        cv.ell(cx, ybase - hh * 0.62, 6, 6, fill=P.hz(P.c('#fff4d0'), haze), ink=ink)
        cv.line([(cx, ybase - hh * 1.75), (cx, ybase - hh * 1.95)], 1.5, INK)


def stone_tower(cv, P, x0, x1, ytop, ybase, ink=2.6, haze=0.0, arch=True, crenel=True, light=1.0):
    base = P.hz(P.c('#d3b98c'), haze)
    base = mul(base, light)
    mortar = mix(base, (70, 50, 40), 0.45)
    cv.rect(x0, ytop, x1, ybase, fill=base)
    cv.rect(x1 - (x1 - x0) * 0.24, ytop, x1, ybase, fill=P.sh(base, 0.55))
    y = ytop
    r = 0
    while y < ybase:
        cv.line([(x0, y), (x1, y)], 1.2, mortar, caps=False)
        x = x0 + (0 if r % 2 == 0 else 15)
        while x < x1:
            cv.line([(x, y), (x, min(y + 15, ybase))], 1.2, mortar, caps=False)
            x += 30
        y += 15
        r += 1
    if crenel:
        x = x0
        while x < x1 - 8:
            cv.rect(x, ytop - 14, x + 15, ytop, fill=base, ink=2.2)
            x += 26
    if arch:
        gx = (x0 + x1) / 2.0
        gw = (x1 - x0) * 0.2
        ah = min(120, (ybase - ytop) * 0.4)
        pts = [(gx - gw, ybase), (gx - gw, ybase - ah)]
        pts += [(gx + gw * math.cos(t), ybase - ah - gw * math.sin(t)) for t in np.linspace(math.pi, 0, 14)]
        pts += [(gx + gw, ybase)]
        cv.poly(pts, fill=mul(P.c('#4a3f45'), 0.9), ink=2.4)
    cv.rect(x0, ytop, x1, ybase, ink=ink)


def swag(cv, p0, p1, sag, w, col=INK, n=40, inner=None):
    pts = []
    for i in range(n + 1):
        t = i / float(n)
        pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t + sag * 4 * t * (1 - t)))
    cv.line(pts, w, col)
    if inner is not None:
        cv.line(pts, w * 0.4, inner, caps=False)
    return pts


def boards_h(cv, P, x0, x1, y0, y1, n, rng, ratio=1.1, base='#e3b684', ink_seam=2.4, nails=True, joints=True):
    hs = [ratio ** i for i in range(n)]
    tot = sum(hs)
    y = y0
    for i, h in enumerate(hs):
        hh = (y1 - y0) * h / tot
        col = mul(P.c(base), rng.uniform(0.9, 1.07))
        cv.rect(x0, y, x1, y + hh, fill=col)
        cv.rect(x0, y + hh * 0.78, x1, y + hh, fill=mul(col, 0.86))
        cv.rect(x0, y, x1, y + hh * 0.08, fill=mul(col, 1.08))
        for g in range(rng.randint(2, 4)):
            gx = rng.uniform(x0, x1)
            gl = rng.uniform(60, 220)
            gy = y + hh * rng.uniform(0.25, 0.7)
            cv.line([(gx, gy), (gx + gl, gy + rng.uniform(-1.5, 1.5))], 1.0 + 0.02 * hh, mul(col, 0.84), caps=False)
        if joints:
            jx = rng.uniform(x0 + 60, x1 - 60)
            cv.line([(jx, y), (jx, y + hh)], 2.2, mul(col, 0.4), caps=False)
            if nails:
                for dx in (-13, 13):
                    cv.ell(jx + dx, y + hh * 0.5, 2.0 + hh * 0.02, 2.0 + hh * 0.02, fill=mul(col, 0.45))
        cv.line([(x0, y + hh), (x1, y + hh)], ink_seam * (1 + i * 0.03), mul(col, 0.36), caps=False)
        y += hh


def water_layer(B, y0, y1, depth=0.4, sun_x=None, sparkle=14, anim=True, ripple=3.0):
    P = B.pal
    cv = B.cv()
    c0, c1 = hx(P.water[0]), hx(P.water[1])
    cv.vgrad([(0, c0), (1, c1)], y0, y1)
    rng = B.rng
    for i in range(46):
        y = rng.uniform(y0 + 6, y1 - 4)
        t = (y - y0) / float(y1 - y0)
        x = rng.uniform(-20, 740)
        ln = rng.uniform(26, 90) * (0.5 + t)
        col = mix(c0, (255, 255, 255), 0.3 if P.name != 'night' else 0.12)
        cv.line([(x, y), (x + ln, y)], 1.2 + 2.2 * t, col, caps=True)
    if sun_x is not None and P.glow > 0:
        for i in range(34):
            t = i / 34.0
            y = y0 + (y1 - y0) * t ** 1.5
            wd = 10 + 70 * t
            cv.line([(sun_x - wd, y), (sun_x + wd, y)], 1.4 + 4 * t, mix(P.horc, (255, 246, 214), 0.5), caps=True)
    for i in range(sparkle):
        x, y = rng.uniform(30, 690), rng.uniform(y0 + 10, y1 - 10)
        B.twinkle(x, y, 1.8, mix(hx(P.water[0]), (255, 255, 255), 0.7), 0.0, True, 2.2)
    B.add(cv, depth, anim='ripple' if anim else None, name='water', amp=ripple, y0=y0, y1=y1)


# --------------------------------------------------------------------------- мосты


def far_bridge(B, cv, P, deck_y, x_l, x_r, broken=False, haze=0.25, scale=1.0):
    """далёкий мост: две башни, настил, цепи (река днём)."""
    th = 100 * scale
    stone_tower(cv, P, x_l[0], x_l[1], deck_y - th, deck_y + 10, ink=2.2, haze=haze)
    stone_tower(cv, P, x_r[0], x_r[1], deck_y - th, deck_y + 10, ink=2.2, haze=haze)
    wood = P.hz(P.c('#e3b684'), haze * 0.6)
    gap = None
    if broken:
        gap = ((x_l[1] + x_r[0]) * 0.5 - 40, (x_l[1] + x_r[0]) * 0.5 + 40)
    spans = [(x_l[1], x_r[0])] if gap is None else [(x_l[1], gap[0]), (gap[1], x_r[0])]
    for (a, b) in spans:
        cv.rect(a, deck_y, b, deck_y + 9, fill=wood, ink=2.2)
        x = a
        while x < b:
            cv.line([(x, deck_y), (x, deck_y + 9)], 1.4, mul(wood, 0.4), caps=False)
            x += 14
    ctop = deck_y - th + 20
    for (a, b, side) in [(x_l[1], x_r[0], 0)]:
        if gap is None:
            swag(cv, (a, ctop), (b, ctop), 40 * scale, 2.6, INK)
            for hxp in np.linspace(a + 14, b - 14, 12):
                t = (hxp - a) / float(b - a)
                yy = ctop + 40 * scale * 4 * t * (1 - t)
                cv.line([(hxp, yy), (hxp, deck_y)], 1.3, INK, caps=False)
        else:
            m1 = gap[0]
            m2 = gap[1]
            swag(cv, (a, ctop), (m1, deck_y - 8), 14 * scale, 2.6, INK)
            swag(cv, (m2, deck_y - 8), (b, ctop), 14 * scale, 2.6, INK)
            cv.line([(m1, deck_y + 9), (m1 + 14, deck_y + 34)], 3, wood)
            cv.line([(m2, deck_y + 9), (m2 - 10, deck_y + 30)], 3, wood)


def bridge_side(B):
    """настил моста сбоку, башня справа, цепи слева, река и городок."""
    P = B.pal
    opt = B.opt
    rng = B.rng
    YH = 470
    sun = (500, 470) if P.glow > 0 else None
    sky_layer(B, YH, sun=sun, moon=(120, 170, 40) if P.stars else None)
    clouds_layer(B, [(150, 120, 1.0), (520, 210, 1.2), (650, 70, 0.8), (330, 300, 0.9)], 0.08,
                 style='streak' if P.name == 'golden' else 'puff')
    # далёкий берег
    cv = B.cv()
    ridge(cv, 440, 30, P.hz(P.c('#9fc2c6'), 0.45), 1, 0.012, 500)
    ridge(cv, 462, 22, P.hz(P.c('#86b98e'), 0.38), 2, 0.017, 500)
    for i in range(18):
        x = rng.uniform(-10, 730)
        tree_round(cv, P, x, 478 + rng.uniform(-3, 4), rng.uniform(18, 30), 0.3, 1.4, i)
    cv.rect(-10, 478, 730, 520, fill=P.hz(P.c('#7fbc4e'), 0.25))
    town_row(cv, P, 500, -10, 730, 26, 50, 0.3, 11 + int(opt.get("seed", 0)), church=(330, 70))
    B.add(cv, 0.25, name='far')
    water_layer(B, 498, 800, 0.4, sun_x=500)
    # башня и цепи (дрожат)
    cv = B.cv()
    tx0, tx1 = 556, 742
    ytop, ybase = 262, 800
    stone_tower(cv, P, tx0, tx1, ytop, ybase, ink=3.0, light=1.0)
    # тень башни на настиле
    if opt.get("chains", True):
        top = (tx0 + 6, ytop + 40)
        pts = swag(cv, top, (-30, 742), 70, 4.2, INK, inner=mul(P.c('#6b6670'), 1.0))
        for hxp in range(30, int(tx0) - 10, 56):
            t = (hxp + 30) / float(top[0] + 30)
            yy = top[1] + (742 - top[1]) * t + 70 * 4 * t * (1 - t)
            cv.line([(hxp, yy), (hxp, 742)], 2.0, INK, caps=False)
    B.add(cv, 0.62, anim='sway', name='chain')
    # перила
    cv = B.cv()
    rail = P.c('#a8673f')
    cv.rect(-10, 738, 556, 756, fill=rail, ink=2.4)
    for x in range(-4, 556, 74):
        cv.rect(x, 738, x + 14, 804, fill=mul(rail, 0.95), ink=2.2)
    cv.rect(-10, 782, 556, 794, fill=mul(rail, 0.85), ink=1.8)
    B.add(cv, 0.8, anim='sway', name='rail')
    # настил
    cv = B.cv()
    boards_h(cv, P, -10, 730, 804, 1290, 11, rng, ratio=1.13)
    cv.tpoly([(556, 804), (742, 804), (500, 1290), (200, 1290)], (30, 20, 50, 46), blur=10)
    cv.line([(-10, 804), (730, 804)], 3.2, INK, caps=False)
    B.add(cv, 0.95, name='deck')


def bridge_along(B):
    """вид вдоль настила на башню-ворота в закат (перспектива)."""
    P = B.pal
    opt = B.opt
    rng = B.rng
    VX, VY = 360, 470
    A = 810.0
    SXW = 330.0

    def pj(X, z):
        return (VX + X * SXW / z, VY + A / z)
    sun = (VX, VY - 28)
    sky_layer(B, VY, sun=sun if P.glow > 0 else None, moon=(560, 170, 36) if P.stars else None)
    clouds_layer(B, [(120, 150, 1.0), (560, 260, 1.1), (360, 80, 0.9), (650, 120, 0.7)], 0.08, style='streak')
    # дальние горы/берег
    cv = B.cv()
    ridge(cv, 470, 26, P.hz(P.sh(P.c('#8070a8'), 0.5), 0.35), 4, 0.011, 480)
    ridge(cv, 478, 14, P.hz(P.sh(P.c('#6a5a90'), 0.6), 0.2), 5, 0.02, 490)
    B.add(cv, 0.15, name='far')
    water_layer(B, VY + 2, 1290, 0.35, sun_x=VX)
    # настил + башня
    cv = B.cv()
    z_end = 5.0
    near = pj(-1, 1.0)
    quad = [pj(-1, 1.0), pj(1, 1.0), pj(1, z_end), pj(-1, z_end)]
    wood = P.c('#e3b684')
    cv.poly([(near[0], 1290), (720 - near[0], 1290)] + [pj(1, 1.0), pj(1, z_end), pj(-1, z_end), pj(-1, 1.0)][1:] + [], fill=wood)
    cv.poly([pj(-1, 1.0), pj(1, 1.0), pj(1, z_end), pj(-1, z_end)], fill=wood)
    cv.poly([pj(-1, 0.7), pj(1, 0.7), pj(1, 1.0), pj(-1, 1.0)], fill=wood)
    # доски поперёк
    z = 0.7
    i = 0
    while z < z_end:
        dz = 0.085 * z
        col = mul(wood, 1.0 + 0.07 * (1 if i % 2 else -1) * rng.uniform(0.4, 1))
        a, b = pj(-1, z), pj(1, z)
        c2, d2 = pj(1, z + dz), pj(-1, z + dz)
        cv.poly([a, b, c2, d2], fill=col)
        cv.line([a, b], max(0.8, 2.6 / z), mul(wood, 0.38), caps=False)
        z += dz
        i += 1
    for X in (-0.62, -0.2, 0.2, 0.62):
        cv.line([pj(X, 0.7), pj(X, z_end)], 1.4, mul(wood, 0.6), caps=False)
    # свет от закатного солнца: блик к горизонту
    if P.glow > 0:
        cv.tpoly([pj(-0.5, 2.5), pj(0.5, 2.5), pj(0.5, z_end), pj(-0.5, z_end)], (255, 226, 160, 80), blur=14)
    # башня-ворота
    tw = 1.55
    top_y = VY + A / z_end - 1000.0 / z_end * 1.05
    bl, br = pj(-tw, z_end), pj(tw, z_end)
    tcol = P.sh(P.c('#d3b98c'), 0.9) if P.glow > 0 else P.c('#d3b98c')
    cv.rect(bl[0], top_y, br[0], bl[1], fill=tcol, ink=2.6)
    cv.rect(br[0] - (br[0] - bl[0]) * 0.2, top_y, br[0], bl[1], fill=P.sh(tcol, 0.5))
    x = bl[0]
    while x < br[0] - 8:
        cv.rect(x, top_y - 14, x + 16, top_y, fill=tcol, ink=2.0)
        x += 26
    gx = VX
    gw = (br[0] - bl[0]) * 0.22
    gh = (bl[1] - top_y) * 0.55
    ap = [(gx - gw, bl[1]), (gx - gw, bl[1] - gh)] + [(gx + gw * math.cos(t), bl[1] - gh - gw * math.sin(t)) for t in np.linspace(math.pi, 0, 14)] + [(gx + gw, bl[1])]
    gcol = mix(P.horc, (255, 240, 200), 0.6) if P.glow > 0 else mul(P.c('#4a3f45'), 0.8)
    cv.poly(ap, fill=gcol, ink=2.4)
    y = top_y
    while y < bl[1]:
        cv.line([(bl[0], y), (br[0], y)], 1.0, mix(tcol, (60, 40, 50), 0.5), caps=False)
        y += 18
    B.add(cv, 0.55, name='tower')
    # длинные тени от стоек
    cv = B.cv()
    posts = [0.8 + 0.55 * i for i in range(8)]
    for z in posts:
        for sgn in (-1, 1):
            if z < z_end - 0.2:
                p = pj(sgn * 1.12, z)
                if P.glow > 0:
                    q = pj(sgn * 1.12 - sgn * 0.0 + 0.0, z)
                    cv.tpoly([(p[0] - 5, p[1]), (p[0] + 5, p[1]), (p[0] - sgn * 6 + 160 * (-sgn), p[1] + 300 / z), (p[0] - 7 - sgn * 6 + 160 * (-sgn), p[1] + 300 / z)], (52, 36, 88, 70), blur=3)
    B.add(cv, 0.8, name='shadows')
    # перила + цепи
    cv = B.cv()
    rail = P.c('#a8673f')
    for sgn in (-1, 1):
        zs = [z for z in posts if z < z_end - 0.15]
        for z in zs[::-1]:
            p = pj(sgn * 1.12, z)
            h = 150.0 / z
            cv.line([p, (p[0], p[1] - h)], max(2.0, 9.0 / z), rail if P.glow == 0 else P.sh(rail, 0.7), caps=True)
        a, b = pj(sgn * 1.12, 0.75), pj(sgn * 1.12, z_end)
        h0, h1 = 150.0 / 0.75, 150.0 / z_end
        cv.line([(a[0], a[1] - h0), (b[0], b[1] - h1)], 3.2, INK)
        for z1, z2 in zip(zs[:-1], zs[1:]):
            p1, p2 = pj(sgn * 1.12, z1), pj(sgn * 1.12, z2)
            q1 = (p1[0], p1[1] - 110.0 / z1)
            q2 = (p2[0], p2[1] - 110.0 / z2)
            swag(cv, q1, q2, 18.0 / z1, max(1.4, 4.2 / z1), INK)
    B.add(cv, 0.92, anim='sway', name='rail')
    # цепь-обрамление снизу кадра (ближняя стойка)
    cv = B.cv()
    pn = pj(-1.12, 0.7)
    cv.line([(pn[0] - 10, 1290), (pn[0] - 10, pn[1] - 215)], 22, P.sh(rail, 0.6), caps=False)
    pn = pj(1.12, 0.7)
    cv.line([(pn[0] + 10, 1290), (pn[0] + 10, pn[1] - 215)], 22, P.sh(rail, 0.6), caps=False)
    B.add(cv, 1.0, anim='sway', name='near')


def link(cv, cx, cy, ang, L, Wd, bar, col, hi, ink=3.4):
    """звено цепи в плане: кольцо-стадион, нарисованное толстой замкнутой линией."""
    half = (L - Wd) / 2.0
    r = Wd / 2.0 - bar / 2.0
    path = []
    for t in np.linspace(-math.pi / 2, math.pi / 2, 16):
        path.append((half + r * math.cos(t), r * math.sin(t)))
    for t in np.linspace(math.pi / 2, 3 * math.pi / 2, 16):
        path.append((-half + r * math.cos(t), r * math.sin(t)))
    path.append(path[0])
    ca, sa = math.cos(ang), math.sin(ang)
    pts = [(cx + p[0] * ca - p[1] * sa, cy + p[0] * sa + p[1] * ca) for p in path]
    cv.line(pts, bar + ink * 2, INK, caps=False)
    cv.line(pts, bar, col, caps=False)
    cv.line(pts, bar * 0.35, hi, caps=False)


def bridge_deck_close(B):
    """настил крупно сверху, обрыв, цепи вниз над размытой рекой."""
    P = B.pal
    opt = B.opt
    rng = B.rng
    YE = 700
    sky_layer(B, 760, sun=(360, 800) if P.glow > 0 else None, moon=(200, 900, 40) if P.stars else None, stars=True)
    # река/дали внизу, размыто
    cv = B.cv()
    c0, c1 = hx(P.water[0]), hx(P.water[1])
    cv.vgrad([(0, mix(P.horc, c0, 0.5)), (1, c1)], 740, 1290)
    for i in range(30):
        y = rng.uniform(780, 1270)
        x = rng.uniform(-30, 700)
        cv.line([(x, y), (x + rng.uniform(40, 160), y)], 3 + (y - 780) * 0.01, mix(c0, (255, 255, 255), 0.28))
    ridge(cv, 760, 24, P.hz(P.c('#6a7a9a'), 0.4), 8, 0.012, 800)
    im = cv.im.filter(ImageFilter.GaussianBlur(10 * B.k))
    cv.im = im
    B.layers_blur = True
    B.add(cv, 0.2, name='water', anim='ripple', amp=2.0, y0=740, y1=1280)
    # настил
    cv = B.cv()
    boards_h(cv, P, -10, 730, -20, YE, 7, rng, ratio=1.12, ink_seam=3.4)
    # болты крупно
    for yy in (180, 420, 640):
        for xx in (60, 660):
            cv.ell(xx, yy, 11, 11, fill=mul(P.c('#6b5a50'), 1.0), ink=2.6)
            cv.ell(xx - 3, yy - 3, 4, 4, fill=mul(P.c('#a89888'), 1.0))
    # торец досок + балка снизу
    beam = P.c('#7a5236')
    cv.poly([(-10, YE), (730, YE), (730, YE + 78), (-10, YE + 78)], fill=beam, ink=3.2)
    cv.poly([(-10, YE + 56), (730, YE + 56), (730, YE + 78), (-10, YE + 78)], fill=mul(beam, 0.74))
    for xx in range(30, 720, 90):
        cv.line([(xx, YE + 4), (xx + rng.uniform(-6, 6), YE + 70)], 1.6, mul(beam, 0.55), caps=False)
    cv.rect(-10, YE - 14, 730, YE, fill=mul(P.c('#e3b684'), 0.85), ink=0)
    cv.line([(-10, YE), (730, YE)], 3.4, INK, caps=False)
    cv.tpoly([(-10, YE + 78), (730, YE + 78), (730, YE + 170), (-10, YE + 170)], (20, 10, 40, 90), blur=22)
    B.add(cv, 0.7, name='deck')
    if opt.get("chains", True):
        cv = B.cv()
        rust = P.c('#8a5a3c')
        hi = P.c('#c08258')
        for (x0, ang0, n) in ((300, -0.12, 5), (480, 0.1, 4)):
            x, y = x0, YE + 20
            for i in range(n):
                a = ang0 + 0.03 * i
                cy2 = y + 95
                cx2 = x + math.sin(a) * 95
                if i % 2 == 0:
                    link(cv, cx2, cy2, math.pi / 2 + a, 190, 92, 26, rust, hi)
                else:
                    cv.line([(cx2, cy2 - 78), (cx2, cy2 + 78)], 36, INK, caps=True)
                    cv.line([(cx2, cy2 - 78), (cx2, cy2 + 78)], 28, rust, caps=True)
                    cv.line([(cx2 - 7, cy2 - 70), (cx2 - 7, cy2 + 70)], 7, hi, caps=False)
                x, y = cx2, cy2 + 70
        B.add(cv, 0.95, anim='sway', name='chain')


# --------------------------------------------------------------------------- улица, река, парк, вид сверху, небо


def street_cobble(B):
    P = B.pal
    rng = B.rng
    YH = 330
    sky_layer(B, YH, sun=(480, 360) if P.glow > 0 else None, moon=(120, 140, 36) if P.stars else None)
    clouds_layer(B, [(150, 110, 1.0), (500, 190, 1.2), (640, 60, 0.7)], 0.08, style='streak' if P.name == 'golden' else 'puff')
    cv = B.cv()
    ridge(cv, 380, 22, P.hz(P.c('#9fc2c6'), 0.45), 3, 0.012, 460)
    town_row(cv, P, 470, -10, 730, 40, 90, 0.35, 21 + int(B.opt.get("seed", 0)), church=(400, 120))
    town_row(cv, P, 486, -20, 740, 26, 62, 0.15, 33)
    B.add(cv, 0.28, name='town')
    cv = B.cv()
    # парапет из камня с аркой над водой
    wall0 = P.c('#c9b08a')
    cv.rect(-10, 470, 730, 640, fill=wall0)
    y = 470
    r = 0
    mortar = mix(wall0, (60, 40, 40), 0.5)
    while y < 640:
        cv.line([(-10, y), (730, y)], 1.8, mortar, caps=False)
        x = -10 + (0 if r % 2 == 0 else 24)
        while x < 730:
            cv.line([(x, y), (x, y + 17)], 1.8, mortar, caps=False)
            x += 48
        y += 17
        r += 1
    # проём арки с видом на воду
    ax, aw, ay = 360, 150, 640
    arch = [(ax - aw, ay)] + [(ax + aw * math.cos(t), ay - 70 - 90 * math.sin(t)) for t in np.linspace(math.pi, 0, 20)] + [(ax + aw, ay)]
    cv.poly(arch, fill=hx(P.water[0]), ink=3.4)
    cv.vgrad([(0, hx(P.water[0])), (1, hx(P.water[1]))], ay - 70, ay)
    cv.poly(arch, ink=3.4)
    cv.rect(-10, 470, 730, 498, fill=mul(wall0, 1.08), ink=2.8)
    cv.rect(-10, 470, 730, 640, ink=3.0)
    cv.tpoly([(-10, 640), (730, 640), (730, 700), (-10, 700)], (30, 20, 40, 70), blur=12)
    B.add(cv, 0.55, name='wall')
    # булыжник
    cv = B.cv()
    gy = 636
    cv.rect(-10, gy, 730, 1290, fill=mul(P.c('#a08a78'), 0.7))
    y = gy
    row = 0
    base_cols = ['#c9a98a', '#b79a82', '#d4b494', '#a88f7c', '#c2a58e']
    h = 14.0
    while y < 1290:
        x = -rng.uniform(0, 40)
        wscale = h / 14.0
        w0 = 46 * wscale
        while x < 730:
            w = w0 * rng.uniform(0.85, 1.15)
            col = mul(P.c(rng.choice(base_cols)), rng.uniform(0.9, 1.08))
            pts = cv.rrect_pts(x + 1.5, y + 1.5, x + w - 1.5, y + h - 1.5, min(w, h) * 0.32, 4)
            cv.poly(pts, fill=col)
            cv.rrect(x + 4, y + 2, x + w - 6, y + h * 0.45, min(w, h) * 0.22, fill=mul(col, 1.1))
            cv.line([(x + 3, y + h - 3), (x + w - 3, y + h - 3)], max(1.0, h * 0.06), mul(col, 0.74), caps=False)
            x += w
        y += h
        h *= 1.075
        row += 1
    cv.tpoly([(-10, gy), (730, gy), (730, gy + 40), (-10, gy + 40)], (30, 20, 40, 60), blur=8)
    B.add(cv, 0.92, name='ground')


def river_day(B):
    P = B.pal
    opt = B.opt
    rng = B.rng
    YH = 440
    sky_layer(B, YH, sun=(520, 450) if P.glow > 0 else None, moon=(560, 150, 40) if P.stars else None)
    clouds_layer(B, [(150, 120, 1.0), (520, 210, 1.3), (640, 70, 0.8), (330, 300, 0.9)], 0.08,
                 style='streak' if P.name == 'golden' else 'puff')
    cv = B.cv()
    ridge(cv, 395, 30, P.hz(P.c('#9fc2c6'), 0.45), 1, 0.012, 480)
    ridge(cv, 418, 22, P.hz(P.c('#86b98e'), 0.38), 2, 0.017, 484)
    for i in range(30):
        x = rng.uniform(-20, 740)
        tree_round(cv, P, x, 452 + rng.uniform(-6, 6), rng.uniform(22, 38), 0.2, 1.8, i)
    cv.poly([(-10, 470)] + [(x, 466 + 3 * math.sin(x * 0.03)) for x in range(0, 730, 20)] + [(730, 482), (-10, 482)], fill=P.c('#7fbc4e'))
    cv.rect(-10, 478, 730, 490, fill=P.c('#b98a55'))
    cv.line([(-10, 490), (730, 490)], 2.4, INK, caps=False)
    for x in range(10, 720, 38):
        y = 466 + 3 * math.sin(x * 0.03) + rng.uniform(-2, 3)
        for k in range(3):
            tip = (x + (k - 1) * 7 + rng.uniform(-2, 2), y - rng.uniform(10, 17))
            cv.poly([(x + (k - 1) * 5 - 3, y + 3), tip, (x + (k - 1) * 5 + 3, y + 3)], fill=P.c('#5ea052'))
    B.add(cv, 0.2, name='far')
    water_layer(B, 490, 1290, 0.4, sun_x=520)
    cv = B.cv()
    far_bridge(B, cv, P, 600, (-40, 130), (590, 760), broken=bool(opt.get("broken", False)), haze=0.05, scale=1.9)
    B.add(cv, 0.55, anim='sway', name='bridge')
    # камыш по краям (передний план)
    cv = B.cv()
    for side in (-1, 1):
        for i in range(14):
            x = (rng.uniform(-10, 100) if side < 0 else rng.uniform(620, 730))
            y0 = 1290
            hgt = rng.uniform(240, 520)
            lean = rng.uniform(-20, 20) + side * -12
            col = P.c('#5ea052') if i % 2 else P.c('#4b8f4a')
            cv.poly([(x - 7, y0), (x + lean, y0 - hgt), (x + 7, y0)], fill=col, ink=1.8)
            if i % 4 == 0:
                cv.ell(x + lean, y0 - hgt, 6, 22, fill=P.c('#7a5236'), ink=1.6)
    B.add(cv, 1.0, name='reeds')


def park_golden(B):
    P = B.pal
    opt = B.opt
    rng = B.rng
    YH = 560
    sky_layer(B, YH, sun=(250, 590) if P.glow > 0 else None, moon=(500, 160, 40) if P.stars else None)
    clouds_layer(B, [(560, 130, 1.0), (180, 250, 0.9), (400, 380, 0.8)], 0.08, style='streak' if P.glow > 0 else 'puff')
    cv = B.cv()
    ridge(cv, 560, 40, P.hz(P.sh(P.c('#7a6aa8'), 0.5), 0.35), 6, 0.009, 640)
    ridge(cv, 590, 22, P.hz(P.sh(P.c('#6a5a98'), 0.55), 0.2), 7, 0.016, 640)
    cv.rect(-10, 600, 730, 700, fill=hx(P.water[0]))
    cv.vgrad([(0, mix(P.horc, hx(P.water[0]), 0.4)), (1, hx(P.water[1]))], 600, 700)
    for i in range(16):
        y = rng.uniform(604, 690)
        x = rng.uniform(0, 700)
        cv.line([(x, y), (x + rng.uniform(30, 90), y)], 1.8, mix(P.horc, (255, 255, 255), 0.4))
    for i in range(9):
        tree_round(cv, P, rng.uniform(-10, 730), 612, rng.uniform(20, 34), 0.35, 1.4, i)
    B.add(cv, 0.3, name='lake')
    # трава
    cv = B.cv()
    g0 = P.c('#8fc24e')
    cv.poly([(-10, 700)] + [(x, 696 + 10 * math.sin(x * 0.012)) for x in range(0, 730, 20)] + [(730, 1290), (-10, 1290)], fill=g0)
    cv.line([(x, 696 + 10 * math.sin(x * 0.012)) for x in range(-10, 740, 20)], 2.4, INK, caps=False)
    cv.vgrad([(0, mul(g0, 1.05)), (1, mul(g0, 0.72))], 700, 1290)
    # тропа
    cv.poly([(330, 1290), (500, 1290), (420, 880), (300, 790), (260, 790), (390, 900)], fill=mix(P.c('#d9a96a'), g0, 0.15))
    for x in range(0, 720, 30):
        y = rng.uniform(760, 1280)
        tw = rng.uniform(8, 14)
        cv.poly([(x - 3, y + 4), (x + rng.uniform(-3, 3), y - tw), (x + 3, y + 4)], fill=mul(g0, 0.82))
    for i in range(36):
        x, y = rng.uniform(10, 710), rng.uniform(900, 1270)
        c1 = rng.choice(['#ffd34d', '#ff7a8a', '#ffffff', '#c9a8ff'])
        cv.line([(x, y), (x, y + 10)], 1.4, P.c('#5ea052'), caps=False)
        for a in range(0, 360, 72):
            cv.ell(x + 4.5 * math.cos(math.radians(a)), y + 4.5 * math.sin(math.radians(a)), 3.2, 3.2, fill=P.c(c1))
        cv.ell(x, y, 2.4, 2.4, fill=P.c('#ffb000'))
    # длинная закатная тень
    cv.tpoly([(120, 1290), (300, 1290), (700, 1000), (470, 960)], (60, 30, 90, 70), blur=16)
    B.add(cv, 0.8, name='grass')
    if opt.get("tree", True):
        cv = B.cv()
        trunk = P.c('#8a5a3a')
        cv.poly([(-20, 1290), (-20, 200), (80, 200), (96, 560), (140, 1290)], fill=trunk, ink=3.2)
        cv.poly([(62, 300), (80, 200), (100, 380), (96, 560)], fill=P.sh(trunk, 0.8))
        for (yy, a) in ((420, 30), (640, 70), (880, 110)):
            cv.line([(30, yy + 30), (30 + a, yy)], 2.0, mul(trunk, 0.6), caps=False)
        green = [P.c('#4b8f4a'), P.c('#5ea052'), P.c('#7fbc4e'), P.c('#a2d35a')]
        spots = [(-30, 80, 130), (110, 60, 120), (240, 90, 100), (330, 30, 95), (60, 190, 110), (180, 200, 95), (-10, 280, 90), (420, 70, 70), (500, 20, 60)]
        for lvl, gcol in enumerate(green[:3]):
            for (x, y, r) in spots:
                cv.ell(x, y - lvl * 8, r - lvl * 10, (r - lvl * 10) * 0.85, fill=gcol, ink=2.6 if lvl == 0 else 0)
        for (x, y, r) in spots[:6]:
            cv.ell(x - r * 0.2, y - r * 0.35, r * 0.42, r * 0.3, fill=green[3])
        # свисающая ветка
        cv.line([(130, 200), (190, 150), (300, 160)], 12, trunk)
        B.add(cv, 1.0, name='tree')


def aerial_town(B):
    P = B.pal
    opt = B.opt
    rng = B.rng
    # --- река
    ctr = [(560, -60), (520, 200), (420, 480), (300, 800), (230, 1100), (190, 1350)]
    # плавная интерполяция центра и ширины
    ys = np.linspace(-60, 1350, 90)
    cxs = np.interp(ys, [p[1] for p in ctr], [p[0] for p in ctr])
    cxs = cxs + 14 * np.sin(ys / 140.0)
    wds = 56 + 20 * (ys + 60) / 1400.0
    left = [(cxs[i] - wds[i], ys[i]) for i in range(len(ys))]
    right = [(cxs[i] + wds[i], ys[i]) for i in range(len(ys))]

    def river_x(y):
        return float(np.interp(y, ys, cxs)), float(np.interp(y, ys, wds))
    cv = B.cv(opaque=True)
    ground = P.c('#c8d99a')
    cv.rect(0, 0, 720, 1280, fill=ground)
    # улицы: тёплый асфальт
    street = P.c('#d6c7a4')
    GX, GY = 96, 92
    for gx in range(-40, 760, GX):
        cv.rect(gx - 7, -10, gx + 7, 1290, fill=street)
    for gy in range(-30, 1300, GY):
        cv.rect(-10, gy - 7, 730, gy + 7, fill=street)
    # берега и река
    bank = left[0:1]
    cv.poly([(x - 14, y) for x, y in left] + [(x + 14, y) for x, y in reversed(right)], fill=P.c('#e8d6a8'))
    cv.poly(left + list(reversed(right)), fill=hx(P.water[0]))
    cv.poly([(x + 2, y) for x, y in left] + [(x - 2, y) for x, y in reversed(right)], fill=hx(P.water[0]))
    cv.line(left, 2.0, mix(hx(P.water[1]), INK, 0.4), caps=False)
    cv.line(right, 2.0, mix(hx(P.water[1]), INK, 0.4), caps=False)
    for i in range(70):
        y = rng.uniform(0, 1280)
        cx, w = river_x(y)
        x = cx + rng.uniform(-w * 0.7, w * 0.7)
        cv.line([(x, y), (x + rng.uniform(10, 28), y + rng.uniform(-2, 2))], 1.6, mix(hx(P.water[0]), (255, 255, 255), 0.45))
    # парк (низ справа)
    park = (540, 1060, 190, 170)
    cv.ell(park[0], park[1], park[2], park[3], fill=P.c('#8fc24e'), ink=2.0)
    cv.ell(park[0] + 60, park[1] + 70, 55, 34, fill=hx(P.water[0]), ink=1.8)
    # мост
    by = 560
    bx, bw = river_x(by)
    ang = 0.16
    bpts = [(bx - bw - 36, by - 24 - 6), (bx + bw + 36, by + 24 - 6), (bx + bw + 36, by + 24 + 12), (bx - bw - 36, by - 24 + 12)]
    cv.poly(bpts, fill=P.c('#e3b684'), ink=2.2)
    for i in range(22):
        t = i / 21.0
        x = bpts[0][0] + (bpts[1][0] - bpts[0][0]) * t
        y = bpts[0][1] + (bpts[1][1] - bpts[0][1]) * t
        cv.line([(x, y), (x, y + 18)], 1.2, mul(P.c('#e3b684'), 0.5), caps=False)
    B.add(cv, 0.1, name='ground', opaque=True)
    # --- дома
    walls = ['#f0e6d0', '#e9d3b0', '#d9dcea', '#f3cdb0']
    roofs = ['#d9503f', '#c24a36', '#e0663f', '#b5493a', '#a84b45', '#d97a3f', '#7a8fb8', '#8c5a44']
    houses = []
    for gx in range(-40, 740, GX):
        for gy in range(-30, 1300, GY):
            x0, y0 = gx + 12, gy + 12
            x1, y1 = gx + GX - 12, gy + GY - 12
            cxm, cym = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            rx, rw = river_x(cym)
            if abs(cxm - rx) < rw + 52:
                continue
            if ((cxm - park[0]) / (park[2] + 24)) ** 2 + ((cym - park[1]) / (park[3] + 24)) ** 2 < 1:
                continue
            nx, ny = rng.choice([(2, 2), (3, 2), (2, 3), (3, 3)])
            cw, ch = (x1 - x0) / nx, (y1 - y0) / ny
            for i in range(nx):
                for j in range(ny):
                    houses.append((x0 + i * cw + 1.5, y0 + j * ch + 1.5, cw - 3, ch - 3))
    cvs = B.cv()
    cvb = B.cv()
    rr = random.Random(77)
    for (x, y, w, h) in houses:
        cvs.tpoly([(x + 3, y + h), (x + w + 7, y + h - 1), (x + w + 12, y + h + 9), (x + 6, y + h + 10)], (40, 30, 40, 75))
    for (x, y, w, h) in houses:
        wall = P.c(rr.choice(walls))
        roof = P.c(rr.choice(roofs))
        hh = 6.0
        cvb.rect(x, y + h - hh, x + w, y + h + 4, fill=mul(wall, 0.9))
        cvb.poly([(x - 1, y + h - hh), (x + w + 1, y + h - hh), (x + w - 3, y + 4), (x + 3, y + 4)], fill=roof, ink=0)
        cvb.rect(x, y + 3, x + w, y + h - hh, fill=roof, ink=0.0)
        cvb.rect(x + w * 0.5, y + 3, x + w, y + h - hh, fill=mul(roof, 0.86))
        cvb.line([(x + w * 0.5, y + 3), (x + w * 0.5, y + h - hh)], 1.0, mul(roof, 0.65), caps=False)
        cvb.rect(x, y + 3, x + w, y + h + 4, ink=1.0, col=mix(INK, roof, 0.1))
    # церковь с площадью
    px_, py_ = 290, 420
    cvb.rect(px_ - 60, py_ - 60, px_ + 60, py_ + 60, fill=P.c('#e6dcc0'), ink=1.6)
    cvb.rect(px_ - 22, py_ - 34, px_ + 22, py_ + 34, fill=P.c('#d9503f'), ink=2.0)
    cvb.rect(px_ - 8, py_ - 8, px_ + 8, py_ + 40, fill=mul(P.c('#d9503f'), 0.8), ink=1.6)
    cvb.rect(px_ - 24, py_ - 12, px_ + 24, py_ + 4, fill=mul(P.c('#d9503f'), 0.9), ink=1.6)
    B.add(cvs, 0.35, name='shadows')
    B.add(cvb, 0.5, name='houses')
    # деревья
    cvt = B.cv()
    for (x, y, w, h) in houses[::4]:
        pass
    for gx in range(-40, 740, GX):
        for gy in range(-30, 1300, GY):
            y = gy + 7
            for k in range(2):
                x = gx + 20 + k * 40 + rr.uniform(-4, 4)
                rx, rw = river_x(y)
                if abs(x - rx) > rw + 30 and rr.random() < 0.55:
                    r = rr.uniform(5, 8)
                    cvt.tell(x + 3, y + r + 3, r, r * 0.8, (30, 40, 30, 80))
                    cvt.ell(x, y, r, r, fill=P.c('#4b8f4a'), ink=1.0)
                    cvt.ell(x - r * 0.25, y - r * 0.3, r * 0.6, r * 0.55, fill=P.c('#7fbc4e'))
    for i in range(140):
        a = rr.uniform(0, 6.28)
        d = rr.uniform(0, 1) ** 0.5
        x, y = park[0] + math.cos(a) * park[2] * d * 0.95, park[1] + math.sin(a) * park[3] * d * 0.95
        if ((x - park[0] - 60) / 62.0) ** 2 + ((y - park[1] - 70) / 40.0) ** 2 < 1.1:
            continue
        r = rr.uniform(8, 15)
        cvt.tell(x + 4, y + r * 0.9, r, r * 0.8, (20, 40, 30, 90))
        cvt.ell(x, y, r, r, fill=P.c('#4b8f4a' if i % 2 else '#5ea052'), ink=1.2)
        cvt.ell(x - r * 0.25, y - r * 0.3, r * 0.6, r * 0.55, fill=P.c('#8fc24e'))
    B.add(cvt, 0.7, name='trees')
    B.river = (ys, cxs, wds)
    B.meta_river = (ys.tolist(), cxs.tolist(), wds.tolist())


def sky_clouds(B):
    P = B.pal
    rng = B.rng
    cv = B.cv(opaque=True)
    cv.vgrad([(0, hx(P.sky[0][1])), (0.7, mix(hx(P.sky[0][1]), hx(P.sky[-1][1]), 0.75)), (1, hx(P.sky[-1][1]))], 0, 1280)
    if P.glow > 0:
        cv.glow(500, 900, 520, mix(P.horc, (255, 235, 190), 0.5), 0.8 * P.glow, 1.6, 0.9)
    if P.stars:
        for i in range(80):
            x, y = rng.uniform(0, 720), rng.uniform(0, 1000)
            r = rng.uniform(0.8, 2.0)
            cv.ell(x, y, r, r, fill=(230, 236, 255))
            if i % 3 == 0:
                B.twinkle(x, y, r + 0.4, (255, 255, 255), 0.25, r > 1.6)
    B.add(cv, 0.0, name='sky', opaque=True)
    style = 'streak' if P.name == 'golden' else 'puff'
    clouds_layer(B, [(120, 160, 1.1), (560, 120, 0.9), (360, 300, 0.7), (640, 420, 1.0)], 0.15, style, 4.0)
    clouds_layer(B, [(200, 620, 1.6), (600, 560, 1.4), (400, 800, 1.8), (60, 880, 1.5)], 0.5, style, 9.0)
    clouds_layer(B, [(150, 1060, 2.4), (560, 1000, 2.2), (380, 1230, 2.6), (700, 1180, 2.0), (0, 1220, 2.4)], 0.9, style, 16.0)


# --------------------------------------------------------------------------- комнаты


def window_sky(cv, B, x0, y0, x1, y1, moon=True):
    P = B.pal
    c0, c1 = hx(P.win[0]), hx(P.win[1])
    cv.vgrad([(0, c0), (1, c1)], y0, y1, x0, x1)
    if P.name == 'night' or (P.k < 0.2):
        for (sx, sy, r) in ((520, 120, 2), (560, 190, 2.4), (660, 240, 2), (530, 262, 2.4), (600, 100, 2.2), (650, 130, 2)):
            cv.ell(sx, sy, r, r, fill=(240, 244, 255))
            B.twinkle(sx, sy, r + 0.5, (255, 255, 255), 0.2, True)
        if moon:
            cv.ell(620, 150, 26, 26, fill=(214, 228, 255))
            cv.ell(632, 142, 24, 24, fill=mix(c0, c1, 0.3))
    elif P.name == 'gray':
        cv.ell(590, 150, 54, 24, fill=mix(c1, (255, 255, 255), 0.4))
        cv.ell(640, 130, 40, 18, fill=mix(c1, (255, 255, 255), 0.55))
        cv.ell(540, 250, 60, 20, fill=mix(c1, (255, 255, 255), 0.3))
    else:
        cv.glow(600, 250, 100, (255, 230, 170), 0.8, 1.5)
        cv.ell(600, 250, 24, 24, fill=(255, 240, 200))
        cv.ell(520, 150, 40, 14, fill=mix(c1, (255, 255, 255), 0.4))


def bedroom(B, variant):
    P = B.pal
    opt = B.opt
    rng = B.rng
    r = P.r
    lit = opt.get("lit", P.k >= 0.95 and variant == "warm")
    cv = B.cv(opaque=True)
    top = r('#0a0e26', '#eaa456')
    bot = r('#16204a', '#f8cb86')
    cv.vgrad([(0, top), (1, bot)], 0, 1280)
    # обои
    sc = r('#12193a', '#e39a4c')
    for i in range(-2, 12):
        x = i * 90 + 30
        cv.tpoly([(x, -50), (x + 34, -50), (x + 34, 1400), (x, 1400)], (sc[0], sc[1], sc[2], 90))
    # окно
    fr = r('#0a0d22', '#8a4b25')
    cv.rect(476, 60, 696, 338, fill=fr, ink=2.0)
    window_sky(cv, B, 488, 74, 684, 324)
    cv.line([(586, 74), (586, 324)], 5, fr, caps=False)
    cv.line([(488, 199), (684, 199)], 5, fr, caps=False)
    cv.rect(466, 338, 706, 356, fill=r('#1a2250', '#b97b45'), ink=1.8)
    # световой пучок от окна (утро/день/закат)
    if P.k > 0.5:
        cv.tpoly([(488, 356), (684, 356), (560, 900), (160, 900)], (255, 235, 190, 30 if P.name != 'gray' else 20), blur=6)
    # штора
    cur = r('#2a2358', '#d95a45')
    cv.poly([(468, 48), (532, 48), (520, 346), (462, 342)], fill=cur, ink=1.8)
    cv.poly([(660, 48), (704, 48), (708, 346), (650, 342)], fill=cur, ink=1.8)
    for x in (486, 504):
        cv.line([(x, 56), (x - 4, 336)], 1.6, INK, caps=False)
    cv.line([(460, 46), (712, 46)], 5, r('#222a58', '#7a4a2a'), caps=True)
    # картина
    cv.rect(60, 236, 186, 414, fill=r('#241d4a', '#9c5a30'), ink=2.0)
    cv.rect(72, 248, 174, 402, fill=r('#173064', '#ffd9a0'), ink=1.4)
    cv.poly([(72, 402), (72, 350), (110, 322), (146, 352), (174, 338), (174, 402)], fill=r('#16405a', '#7fbc4e'))
    cv.ell(138, 290, 14, 14, fill=r('#cfe0ff', '#ff7a45'))
    # полка с книгами и растением
    cv.rect(16, 548, 250, 562, fill=r('#2a2250', '#a8673f'), ink=1.8)
    for (bx, bw, bh, c1) in ((30, 20, 60, '#e85648'), (52, 16, 70, '#ffd34d'), (70, 22, 56, '#4fa3e8'), (95, 14, 66, '#7fbc4e')):
        cc = r(mul(hx(c1), 0.45), hx(c1))
        cv.rect(bx, 548 - bh, bx + bw, 548, fill=cc, ink=1.4)
    cv.poly([(172, 520), (214, 520), (208, 548), (178, 548)], fill=r('#3a2a50', '#c8663f'), ink=1.4)
    for (lx, ly, a) in ((193, 470, 0), (176, 480, -20), (210, 480, 20), (185, 495, -40), (202, 497, 40)):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        pts = []
        for (px, py) in [(lx, ly), (lx - 7, ly + 24), (lx + 7, ly + 24)]:
            dx, dy = px - lx, py - (ly + 24)
            pts.append((lx + dx * ca - dy * sa, ly + 24 + dx * sa + dy * ca))
        cv.poly(pts, fill=r('#1c5a50', '#59b04a'))
    # звёзды на стене (светятся ночью)
    if P.k < 0.3:
        for (sx, sy, rr_) in ((60, 636, 7), (160, 612, 6), (208, 668, 5), (24, 676, 5)):
            cv.ell(sx, sy, rr_, rr_, fill=(190, 226, 150))
            B.twinkle(sx, sy, rr_ * 0.7, (220, 250, 170), 0.5)
    # плинтус
    cv.rect(-10, 1180, 730, 1290, fill=r('#20182c', '#8d5a3c'))
    for x in range(-10, 720, 60):
        cv.line([(x, 1180), (x - 8, 1290)], 1.4, r('#120d1c', '#5a3524'), caps=False)
    B.add(cv, 0.2, name='wall', opaque=True)
    # мебель: кровать + тумбочка
    cv = B.cv()
    head = r('#11163a', '#a35e34')
    cv.rrect(250, 480, 780, 1040, 88, fill=head, ink=2.2)
    cv.rrect(276, 520, 760, 1040, 70, fill=mul(head, 0.84), ink=0)
    for x in (320, 420, 520, 620, 720):
        cv.line([(x, 560), (x, 1040)], 1.6, r('#0b0f2a', '#7a4222'), caps=False)
    pil = r('#222e6a', '#ffc79a')
    cv.rrect(262, 540, 588, 760, 70, fill=pil, ink=2.2)
    cv.tpoly([(300, 700), (560, 700), (570, 750), (290, 750)], (0, 0, 40, 36), blur=5)
    cv.line([(290, 580), (300, 670), (292, 740)], 1.4, mul(pil, 0.8), caps=False)
    # одеяло
    bl = r('#4f63b8', '#e0584a')
    top_pts = []
    for i in range(41):
        x = 200 + (800 - 200) * i / 40.0
        y = 905 - 14 * math.sin(math.pi * (x - 200) / 300.0) * math.exp(-(x - 200) / 400.0) + 6 * math.sin(x / 70.0)
        top_pts.append((x, y))
    cv.poly(top_pts + [(800, 1300), (200, 1300)], fill=bl, ink=2.4)
    band = top_pts + [(x, y + 36 + 5 * math.sin(x / 55.0)) for x, y in reversed(top_pts)]
    cv.poly(band, fill=mul(bl, 1.28), ink=2.0)
    cv.line([(x, y + 18) for x, y in top_pts], 1.4, mul(bl, 1.1), caps=False)
    for (x0, y0, x1, y1) in ((300, 970, 270, 1290), (420, 985, 450, 1290), (560, 975, 540, 1290), (670, 970, 700, 1290)):
        cv.line([(x0, y0), ((x0 + x1) / 2 + 8, (y0 + y1) / 2), (x1, y1)], 1.8, mul(bl, 0.72), caps=False)
    for (sx, sy) in ((250, 1040), (360, 1100), (480, 1050), (600, 1110), (330, 1200), (520, 1220), (660, 1190), (250, 1260)):
        pts = []
        for i in range(10):
            rr_ = 12 if i % 2 == 0 else 5
            a = math.radians(-90 + i * 36)
            pts.append((sx + rr_ * math.cos(a), sy + rr_ * math.sin(a)))
        cv.poly(pts, fill=mul(bl, 1.35))
    # тумбочка
    ns = r('#141b3c', '#b5703c')
    cv.rect(-60, 842, 254, 1320, fill=ns, ink=2.2)
    cv.rect(-70, 826, 266, 850, fill=r('#222c60', '#d78d4b'), ink=2.2)
    for (y0, y1) in ((870, 1030), (1048, 1200)):
        cv.rect(-30, y0, 226, y1, fill=r('#1a2350', '#c27d42'), ink=1.8)
        cv.ell(98, (y0 + y1) / 2.0 - 20, 12, 12, fill=r('#3c4a8c', '#7a431e'), ink=1.4)
    # лампа
    cv.ell(178, 826, 36, 9, fill=r('#1c2554', '#7a4a2a'))
    cv.rect(171, 744, 185, 824, fill=r('#1c2554', '#7a4a2a'), ink=1.6)
    shade_on = (255, 214, 120) if lit else None
    sh_col = r('#27316a', '#ffd37a')
    if lit:
        sh_col = mix(sh_col, (255, 230, 150), 0.7)
    cv.poly([(126, 664), (230, 664), (252, 746), (104, 746)], fill=sh_col, ink=2.0)
    if lit:
        cv.poly([(142, 676), (214, 676), (224, 702), (132, 702)], fill=(255, 244, 190))
    B.add(cv, 0.7, name='furn')
    if lit:
        B.glow_sprite(178, 710, 330, (255, 200, 110), 0.75, 0.08, 1.3, 1.0, 1.6)
    if P.k < 0.3:
        B.glow_sprite(586, 200, 300, (110, 150, 255), 0.32, 0.05, 0.8, 1.0, 1.6)
    if P.name == 'gray':
        B.glow_sprite(586, 200, 330, (255, 246, 210), 0.22, 0.03, 0.5, 1.0, 1.6)


def room_dark(B):
    P = B.pal
    rng = B.rng
    r = P.r
    cv = B.cv(opaque=True)
    cv.vgrad([(0, r('#070a1c', '#2a2438')), (1, r('#101530', '#3a3048'))], 0, 1280)
    # окно с огнями города
    cv.rect(500, 90, 700, 380, fill=r('#05071a', '#6a5a80'), ink=2.2)
    cv.vgrad([(0, r('#0a1034', '#8a7aa8')), (1, r('#1a2552', '#c9a8b8'))], 102, 368, 512, 688)
    rr_ = random.Random(5)
    for i in range(48):
        x = 516 + (i % 12) * 14 + rr_.uniform(-2, 2)
        y = 270 + (i // 12) * 22 + rr_.uniform(-3, 6)
        w, h = rr_.uniform(8, 13), rr_.uniform(26, 60)
        cv.rect(x, 368 - h, x + w, 368, fill=r('#0a1130', '#5a4a74'))
        for j in range(int(h // 10)):
            if rr_.random() < 0.45:
                cv.rect(x + 2, 368 - h + 4 + j * 10, x + w - 2, 368 - h + 8 + j * 10, fill=(255, 214, 110) if P.k < 0.3 else (255, 240, 200))
                if rr_.random() < 0.2:
                    B.twinkle(x + w / 2.0, 368 - h + 6 + j * 10, 1.8, (255, 220, 130), 0.4)
    cv.line([(600, 102), (600, 368)], 5, r('#05071a', '#6a5a80'), caps=False)
    cv.line([(512, 235), (688, 235)], 5, r('#05071a', '#6a5a80'), caps=False)
    cv.rect(490, 380, 710, 396, fill=r('#10163a', '#8a7a9a'), ink=1.8)
    # постер ДНК
    cv.rect(46, 210, 186, 420, fill=r('#10163a', '#d0c8d8'), ink=1.8)
    cv.rect(56, 220, 176, 410, fill=r('#0c1a40', '#243a60'))
    for i in range(14):
        t = i / 13.0
        y = 236 + t * 160
        x1 = 116 + 38 * math.sin(t * 7.0)
        x2 = 116 - 38 * math.sin(t * 7.0)
        cv.line([(x1, y), (x2, y)], 1.2, r('#2a3a6a', '#6a88b8'), caps=False)
        cv.ell(x1, y, 4, 4, fill=r('#d0386a', '#ff7a8a'))
        cv.ell(x2, y, 4, 4, fill=r('#38c8d0', '#7fe0e8'))
    # полка с банками
    cv.rect(30, 560, 270, 574, fill=r('#1a2250', '#a8673f'), ink=1.8)
    for i, c1 in enumerate(['#e85648', '#7fbc4e', '#ffd34d', '#4fa3e8']):
        x = 50 + i * 50
        cv.rrect(x, 520, x + 30, 560, 7, fill=r(mul(hx(c1), 0.4), hx(c1)), ink=1.4)
    # стол + экран
    cv.rect(-10, 1000, 730, 1290, fill=r('#0a0c20', '#3a2a38'))
    cv.line([(-10, 1000), (730, 1000)], 3, r('#050610', '#241828'), caps=False)
    for x in range(-10, 720, 70):
        cv.line([(x, 1000), (x - 20, 1290)], 1.6, r('#05060f', '#241828'), caps=False)
    B.add(cv, 0.2, name='wall', opaque=True)
    cv = B.cv()
    # пуф
    cv.ell(240, 1060, 250, 150, fill=r('#1b2352', '#7a4a5a'), ink=2.4)
    cv.ell(240, 1030, 210, 110, fill=r('#252f6a', '#9a6070'))
    cv.tell(360, 1090, 160, 60, (0, 0, 20, 60), blur=10)
    # банки на полу
    for (x, y, c1) in ((560, 1190, '#4fc9ff'), (610, 1215, '#4fc9ff')):
        cv.rrect(x, y, x + 20, y + 34, 5, fill=r(mul(hx(c1), 0.5), hx(c1)), ink=1.4)
    B.add(cv, 0.7, name='furn')
    if P.k < 0.3:
        B.glow_sprite(600, 260, 300, (255, 200, 110), 0.18, 0.03, 0.6, 1.0, 1.6)


# --------------------------------------------------------------------------- инфографика


def infographic(B, kind):
    opt = B.opt
    rng = B.rng
    cv = B.cv(opaque=True)
    if kind == "navy":
        top, bot, gl, dot = '#141a40', '#2a2f6e', (74, 91, 208), (190, 200, 255)
        gy = 540
    elif kind == "red":
        top, bot, gl, dot = '#1a0710', '#4a0f1c', (208, 49, 74), (255, 150, 150)
        gy = 600
    else:
        top, bot, gl, dot = '#fff0cf', '#f6a85a', (255, 255, 235), (255, 255, 255)
        gy = 540
    cv.vgrad([(0, hx(top)), (1, hx(bot))], 0, 1280)
    cv.glow(360, gy, 520, gl, 0.55 if kind != "warm" else 0.8, 1.6, 1.15)
    if kind == "red":
        for i in range(-6, 14):
            x = i * 110
            cv.tpoly([(x, -20), (x + 40, -20), (x + 40 + 380, 1300), (x + 380, 1300)], (255, 60, 80, 9))
    for rr_ in (230, 330, 430, 540):
        for a in np.linspace(0, 2 * math.pi, 1, endpoint=False):
            pass
        pts = [(360 + rr_ * math.cos(t), gy + rr_ * 1.05 * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 90)]
        col = mix(hx(bot), gl, 0.28) if kind != "warm" else mix(hx(bot), (255, 255, 255), 0.4)
        cv.line(pts, 2.0, col, caps=False)
    if kind == "warm":
        for i in range(18):
            x, y, r = rng.uniform(0, 720), rng.uniform(0, 1280), rng.uniform(16, 70)
            cv.tell(x, y, r, r, (255, 255, 255, 36), blur=4)
    else:
        for i in range(90):
            x, y = rng.uniform(0, 720), rng.uniform(0, 1280)
            r = rng.uniform(0.8, 2.2)
            cv.ell(x, y, r, r, fill=mix(hx(bot), dot, rng.uniform(0.45, 0.9)))
            if i % 4 == 0:
                B.twinkle(x, y, r + 0.5, dot, 0.15, r > 1.6)
    B.add(cv, 0.0, name='bg', opaque=True)
    # дальние частицы-боке (всплывают)
    B.particles = (kind, dot)
    cv = B.cv()
    n = 16
    for i in range(n):
        x, y, r = rng.uniform(0, 720), rng.uniform(0, 1280), rng.uniform(6, 26)
        col = dot if kind != "warm" else (255, 255, 255)
        cv.tell(x, y, r, r, (col[0], col[1], col[2], 22 if kind != "warm" else 46), blur=2)
    B.add(cv, 0.45, name='bokeh')


def plain_gradient(B):
    opt = B.opt
    c0 = hx(str(opt.get("c0", '#2b3a67')))
    c1 = hx(str(opt.get("c1", '#8a6fd1')))
    ang = float(opt.get("angle", 0.0))
    cv = B.cv(opaque=True)
    W, H = cv.im.width, cv.im.height
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = math.radians(ang)
    u = (xx / W - 0.5) * math.sin(a) + (yy / H - 0.5) * math.cos(a)
    u = np.clip(u / (abs(math.sin(a)) * 0.5 * W / max(W, H) * 0 + 1.0) + 0.5, 0, 1)
    arr = np.zeros((H, W, 3), np.uint8)
    for i in range(3):
        arr[..., i] = np.clip(c0[i] + (c1[i] - c0[i]) * u, 0, 255).astype(np.uint8)
    cv.im.paste(Image.fromarray(arr, 'RGB'))
    B.add(cv, 0.0, name='bg', opaque=True)


# --------------------------------------------------------------------------- сборка, кэш, анимация

BUILDERS = {
    "bedroom_night": lambda B: bedroom(B, "night"),
    "bedroom_morning": lambda B: bedroom(B, "morning"),
    "bedroom_warm": lambda B: bedroom(B, "warm"),
    "room_dark": room_dark,
    "bridge_day": lambda B: (bridge_along if B.opt.get("view") == "along" else bridge_side)(B),
    "bridge_golden": lambda B: (bridge_side if B.opt.get("view") == "side" else bridge_along)(B),
    "bridge_deck_close": bridge_deck_close,
    "street_cobble_day": street_cobble,
    "river_day": river_day,
    "park_golden": park_golden,
    "aerial_town_day": aerial_town,
    "sky_clouds": sky_clouds,
    "infographic_navy": lambda B: infographic(B, "navy"),
    "infographic_dark_red": lambda B: infographic(B, "red"),
    "infographic_warm": lambda B: infographic(B, "warm"),
    "plain_gradient": plain_gradient,
}

BUILD_KEYS = ("pal", "tod", "time", "view", "broken", "chains", "tree", "lit", "seed", "c0", "c1", "angle", "boats")
_CACHE = collections.OrderedDict()
CACHE_MAX = 12


def clear_cache():
    _CACHE.clear()


def _norm_name(name):
    n = str(name)
    if n in BUILDERS:
        return n
    n2 = n.lower().replace('-', '_').replace(' ', '_')
    if n2 in BUILDERS:
        return n2
    for k in BG_NAMES:
        if k.startswith(n2):
            return k
    return "plain_gradient"


def _get(name, size, opt):
    name = _norm_name(name)
    size = (int(size[0]), int(size[1]))
    opt = dict(opt or {})
    pal = norm_pal(opt, DEFAULT_PAL[name])
    key = (name, size, pal) + tuple((k, str(opt.get(k))) for k in BUILD_KEYS if k in opt and k not in ('pal', 'tod', 'time'))
    ent = _CACHE.get(key)
    if ent is not None:
        _CACHE.move_to_end(key)
        return ent
    B = Builder(name, size, opt, pal)
    BUILDERS[name](B)
    _CACHE[key] = B
    while len(_CACHE) > CACHE_MAX:
        _CACHE.popitem(last=False)
    return B


def _clouds_view(L, t, speed_mul, size, B, parallax):
    w, h = size
    sp = L.meta.get('speed', 7.0) * B.m
    off = int((sp * t) % w) if w else 0
    sx = (w - off) % w
    cropped = L.img.crop((sx, 0, sx + w, h)) if L.img.height == h else L.img.crop((sx, 0, sx + w, L.img.height))
    return cropped


def _ripple(L, t, B):
    im = L.img
    arr = np.asarray(im)
    h = arr.shape[0]
    wd = arr.shape[1]
    y0 = L.meta.get('y0', 0) * B.m
    amp = L.meta.get('amp', 3.0) * B.m
    rows = np.arange(h, dtype=np.float32) + L.oy
    dx = amp * np.sin(rows * 0.045 + t * 2.0) * np.clip((rows - y0) / (120.0 * B.m), 0.15, 1.0)
    idx = (np.arange(wd)[None, :] + np.round(dx)[:, None].astype(np.int64)) % wd
    out = np.take_along_axis(arr, idx[:, :, None].repeat(arr.shape[2], 2), axis=1)
    return Image.fromarray(np.ascontiguousarray(out), im.mode)


def _compose(B, t, opt):
    w, h = B.w, B.h
    acc = None
    par = float(opt.get("parallax", 0.0) or 0.0)
    sway = float(opt.get("sway", 0.0) or 0.0)
    for L in B.layers:
        dx = dy = 0
        if par:
            lim = 0.05 * w * max(0.2, L.depth)
            dx += int(round(max(-lim, min(lim, par * L.depth * 14.0 * t * B.m))))
        if sway and L.anim == 'sway':
            dx += int(round(sway * B.m * L.depth * math.sin(2 * math.pi * 1.15 * t + L.depth * 3)))
            dy += int(round(0.45 * sway * B.m * L.depth * math.sin(2 * math.pi * 1.7 * t + 1.0)))
        im = L.img
        if L.anim == 'clouds':
            im = _clouds_view(L, t, 1.0, (w, h), B, par)
            ox, oy = 0, 0
        else:
            if L.anim == 'ripple' and t != 0:
                im = _ripple(L, t, B)
            ox, oy = L.ox, L.oy
        if acc is None:
            acc = Image.new('RGBA', (w, h), (0, 0, 0, 255))
            if im.mode == 'RGB':
                acc.paste(im, (0, 0))
                continue
        if im.mode == 'RGB':
            base = acc.copy() if (dx or dy) and L is B.layers[0] else None
            acc.paste(im, (ox + dx, oy + dy))
        else:
            acc.alpha_composite(im, dest=(max(0, ox + dx), max(0, oy + dy)) if (ox + dx >= 0 and oy + dy >= 0) else (ox + dx, oy + dy))
    if acc is None:
        acc = Image.new('RGBA', (w, h), (0, 0, 0, 255))
    # свечения (лампы, лунный свет)
    for (spr, gx, gy, base, amp, speed) in B.glows:
        f = base + amp * math.sin(t * speed * 2.0)
        f = max(0.0, min(1.0, f))
        a = spr.getchannel('A').point([int(i * f) for i in range(256)])
        s2 = spr.copy()
        s2.putalpha(a)
        acc.alpha_composite(s2, dest=(gx, gy))
    # мерцание
    if B.twinkles:
        ov = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for (x, y, r, ph, sp, col, min_a, cross) in B.twinkles:
            k = min_a + (1 - min_a) * 0.5 * (1 + math.sin(t * sp + ph))
            al = int(255 * k)
            c = (col[0], col[1], col[2], al)
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
            if cross:
                ln = r * (2.2 + 1.4 * k)
                d.line([(x - ln, y), (x + ln, y)], fill=c, width=max(1, int(r * 0.45)))
                d.line([(x, y - ln), (x, y + ln)], fill=c, width=max(1, int(r * 0.45)))
        acc.alpha_composite(ov)
    # частицы инфографики и лодки
    extra = _runtime_extras(B, t, opt)
    if extra is not None:
        acc.alpha_composite(extra)
    return acc.convert('RGB')


def _runtime_extras(B, t, opt):
    w, h = B.w, B.h
    if B.name.startswith("infographic"):
        kind, col = B.particles
        ov = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        r0 = random.Random(31)
        for i in range(26):
            x0, y0 = r0.uniform(0, 1), r0.uniform(0, 1)
            sp = r0.uniform(0.012, 0.035)
            rad = r0.uniform(1.2, 3.4) * B.m
            y = (y0 - sp * t) % 1.0
            x = x0 + 0.015 * math.sin(t * 0.8 + i)
            a = int(110 * (0.5 + 0.5 * math.sin(t * 1.3 + i * 1.7)))
            c = (col[0], col[1], col[2], a) if kind != "warm" else (255, 255, 255, a)
            d.ellipse([x * w - rad, y * h - rad, x * w + rad, y * h + rad], fill=c)
        return ov
    if B.name == "aerial_town_day" and opt.get("boats", True):
        ys, cxs, wds = B.river
        ov = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        cols = [(240, 240, 240), (230, 80, 70), (250, 200, 60), (255, 255, 255), (80, 150, 230)]
        for i in range(6):
            sp = 18.0 + 7 * (i % 3)
            yy = (i * 241 + (t * sp * (1 if i % 2 else -1))) % 1300 - 10
            cx = float(np.interp(yy, ys, cxs)) + (i % 3 - 1) * 14
            col = cols[i % len(cols)]
            X, Y = B.px(cx, yy)
            L, Wd = 11 * B.m, 4 * B.m
            d.ellipse([X - Wd, Y - L, X + Wd, Y + L], fill=col + (255,), outline=INK + (255,))
            d.line([(X, Y + L * 0.8), (X, Y + L * 3.0)], fill=(255, 255, 255, 120), width=max(1, int(1.5 * B.m)))
        return ov
    return None


def make_bg(name, size=(720, 1280), opt=None, t=0.0):
    """фон как PIL.Image RGB. t - секунды сцены (облака, рябь, мерцание, дрожь, параллакс)."""
    opt = dict(opt or {})
    B = _get(name, size, opt)
    return _compose(B, float(t), opt)


def bg_layers(name, size=(720, 1280), opt=None):
    """слои для параллакса камеры: [(RGBA размером size, depth 0..1)], от дальнего к ближнему.
    Дальний слой (небо) непрозрачный. Анимация (облака/рябь) в нулевой момент."""
    opt = dict(opt or {})
    B = _get(name, size, opt)
    out = []
    w, h = B.w, B.h
    for L in B.layers:
        if L.anim == 'clouds':
            im = _clouds_view(L, 0.0, 1.0, (w, h), B, 0)
            if im.size != (w, h):
                im = im.crop((0, 0, w, h))
            out.append((im.convert('RGBA'), L.depth))
            continue
        full = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        src = L.img.convert('RGBA') if L.img.mode != 'RGBA' else L.img
        full.alpha_composite(src, dest=(L.ox, L.oy))
        out.append((full, L.depth))
    return out


def bg_info(name):
    n = _norm_name(name)
    return {"name": n, "pal": DEFAULT_PAL[n], "text": INFO.get(n, "")}


# --------------------------------------------------------------------------- самотест


def _selftest():
    import os
    import time
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "_tests")
    if not os.path.isdir(out):
        os.makedirs(out)
    tw, th = 270, 480
    cols = 8
    rows = 2
    sheet = Image.new('RGB', (tw * cols, th * rows), (20, 20, 20))
    for i, n in enumerate(BG_NAMES):
        t0 = time.time()
        im = make_bg(n, (720, 1280), None, 1.3)
        t1 = time.time()
        make_bg(n, (720, 1280), None, 2.1)
        t2 = time.time()
        print("%-22s build+frame %.2fs  frame %.3fs" % (n, t1 - t0, t2 - t1))
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
        im.save(os.path.join(out, "bg_%s.png" % n))
    sheet.save(os.path.join(out, "bg_sheet.png"))
    # варианты палитр
    var = [("bridge_day", "golden"), ("bridge_day", "night"), ("river_day", "golden"), ("street_cobble_day", "golden"),
           ("park_golden", "day"), ("sky_clouds", "night"), ("bedroom_warm", "night"), ("bedroom_night", "gray")]
    s2 = Image.new('RGB', (tw * len(var), th), (20, 20, 20))
    for i, (n, p) in enumerate(var):
        s2.paste(make_bg(n, (720, 1280), {"pal": p}, 0.5).resize((tw, th), Image.LANCZOS), (i * tw, 0))
    s2.save(os.path.join(out, "bg_variants.png"))
    # другой размер и слои
    im = make_bg("bridge_golden", (1080, 1920), {"parallax": 1.0, "sway": 3}, 2.0)
    print("1080x1920 ok", im.size)
    im = make_bg("river_day", (1280, 720), None, 0.0)
    print("1280x720 ok", im.size)
    ls = bg_layers("bridge_day", (720, 1280))
    print("layers", [(round(d, 2), l.size) for l, d in ls])
    print("cache entries", len(_CACHE))


if __name__ == "__main__":
    _selftest()
