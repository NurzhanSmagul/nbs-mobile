# -*- coding: utf-8 -*-
"""NBS STICK — движок роликов ниши «Стикмен-притчи» (вкладка «Тренд ниши»).

Белый светящийся стикмен на тёмном фоне проживает короткую притчу по одному из 12 шаблонов:
башня, забег, стена, весы, цепи, две дороги, удары, росток, тень, яма, песочные часы, свет.
Всё рисуется кодом (numpy + OpenCV + Pillow), музыка и звуки синтезируются здесь же.
Ключи, интернет и видеокарта не нужны. Кадры уходят в FFmpeg (ffmpeg_bin/ или PATH).

Сценарий = словарь render из trend_niches/*.json:
  {"tpl": "tower", "label": "ONE BRICK A DAY.", "words": [...], "after": [...], "counter": ["DAY", 1, 1000], "end": "..."}
"""
import math
import os
import random
import shutil
import subprocess
import tempfile
import wave

import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")
DW, DH = 1080, 1920          # кадр в «дизайн-пикселях», дальше масштаб S
GY = 1240                    # линия земли
DUR = 30.0
PAIN, PAUSE, DROP, WIN = 3.0, 11.0, 12.5, 21.5
BPM = 140.0
BEAT = 60.0 / BPM

HERO = (244, 238, 226)
GREY = (150, 141, 131)
GREY2 = (106, 99, 92)
FAR = (62, 57, 52)
GOLD = (206, 166, 104)
GOLDB = (255, 214, 140)
RED = (226, 54, 46)
LABC = (196, 188, 176)
BRICK = (66, 54, 42)
BRICKL = (104, 86, 64)
GROUNDC = (13, 11, 9)

TEMPLATES_RU = {
    "tower": "Башня", "race": "Забег", "wall": "Стена", "scales": "Весы", "chains": "Цепи", "paths": "Две дороги",
    "hits": "Удары", "seed": "Росток", "shadow": "Тень", "crowd": "Яма", "clock": "Песочные часы", "light": "Свет",
}


# ================================================================ мелочи
def clamp(v, a=0.0, b=1.0):
    return a if v < a else b if v > b else v


def seg(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def sm(k):
    k = clamp(k)
    return k * k * (3 - 2 * k)


def eo(k):
    k = clamp(k)
    return 1 - (1 - k) ** 3


def lerp(a, b, k):
    return a + (b - a) * k


def lc(c1, c2, k):
    return tuple(int(round(lerp(a, b, k))) for a, b in zip(c1, c2))


def dim(c, k):
    return tuple(int(clamp(v * k, 0, 255)) for v in c)


def bump(t, a, b, edge=0.3):
    """1 внутри [a, b], плавно спадает по краям."""
    return sm(seg(t, a - edge, a)) * (1 - sm(seg(t, b, b + edge)))


def ffmpeg_bin():
    for p in (os.path.join(HERE, "ffmpeg_bin", "ffmpeg.exe"), os.path.join(HERE, "ffmpeg_bin", "ffmpeg")):
        if os.path.exists(p):
            return p
    return shutil.which("ffmpeg") or "ffmpeg"


# ================================================================ текст
_FONTS = {}
_TX = {}


def _font(kind, size):
    key = (kind, size)
    f = _FONTS.get(key)
    if f is None:
        name = {"reg": "Inter-Regular.otf", "bold": "Inter-Bold.otf", "black": "Inter-Black.otf",
                "mono": "DejaVuSans-Bold.ttf"}.get(kind, "Inter-Bold.otf")
        try:
            f = ImageFont.truetype(os.path.join(FONT_DIR, name), size)
        except Exception:
            try:
                f = ImageFont.truetype("arial.ttf", size)
            except Exception:
                f = ImageFont.load_default()
        _FONTS[key] = f
    return f


def text_sprite(parts, size, kind="bold", track=0.0):
    """parts: [(текст, (r,g,b)), ...] -> RGBA-массив. track — разрядка в долях кегля."""
    size = max(6, int(size))
    key = (tuple(parts), size, kind, round(track, 3))
    spr = _TX.get(key)
    if spr is not None:
        return spr
    f = _font(kind, size)
    chars = [(ch, col) for txt, col in parts for ch in txt]
    tr = track * size
    widths = [f.getlength(ch) for ch, _ in chars]
    w = int(sum(widths) + tr * max(0, len(chars) - 1)) + 6
    asc, desc = f.getmetrics()
    h = asc + desc + 6
    im = Image.new("RGBA", (max(2, w), max(2, h)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 3.0
    for (ch, col), cw in zip(chars, widths):
        d.text((x, 3), ch, font=f, fill=tuple(col) + (255,))
        x += cw + tr
    spr = np.array(im)
    if len(_TX) > 3000:
        _TX.clear()
    _TX[key] = spr
    return spr


def wrap_words(text, n=22):
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > n:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out


# ================================================================ холст
class Cv:
    def __init__(self, scale=1.0):
        self.S = scale
        self.W = max(2, int(round(DW * scale / 2)) * 2)
        self.H = max(2, int(round(DH * scale / 2)) * 2)
        self.img = np.zeros((self.H, self.W, 3), np.uint8)
        self.gl = np.zeros_like(self.img)
        self.cam = (DW / 2, DH / 2, 1.0)
        self.zk = 1.0               # общий медленный наезд камеры (финал не стоит на месте)
        self._sky = {}
        self._far = {}
        self._vig = None
        self.glow_gain = 1.0

    # -------- координаты
    def P(self, x, y):
        cx, cy, z = self.cam
        z *= self.zk
        return ((x - cx) * z + DW / 2) * self.S, ((y - cy) * z + DH / 2) * self.S

    def L(self, v):
        return v * self.cam[2] * self.zk * self.S

    def _q(self, x, y):
        a, b = self.P(x, y)
        return (int(round(a * 16)), int(round(b * 16)))

    # -------- примитивы (мировые координаты)
    def line(self, a, b, col, th, glow=False):
        w = max(1, int(round(self.L(th))))
        pa, pb = self._q(*a), self._q(*b)
        cv2.line(self.img, pa, pb, col, w, cv2.LINE_AA, 4)
        if glow:
            cv2.line(self.gl, pa, pb, col, w, cv2.LINE_AA, 4)

    def poly_line(self, pts, col, th, glow=False, closed=False):
        if len(pts) < 2:
            return
        w = max(1, int(round(self.L(th))))
        arr = np.array([self._q(*p) for p in pts], np.int32).reshape(-1, 1, 2)
        cv2.polylines(self.img, [arr], closed, col, w, cv2.LINE_AA, 4)
        if glow:
            cv2.polylines(self.gl, [arr], closed, col, w, cv2.LINE_AA, 4)

    def circle(self, c, r, col, th=-1, glow=False):
        rr = max(1, int(round(self.L(r) * 16)))
        w = -1 if th < 0 else max(1, int(round(self.L(th))))
        q = self._q(*c)
        cv2.circle(self.img, q, rr, col, w, cv2.LINE_AA, 4)
        if glow:
            cv2.circle(self.gl, q, rr, col, w, cv2.LINE_AA, 4)

    def ellipse(self, c, ax, ay, ang, a0, a1, col, th=-1, glow=False):
        q = self._q(*c)
        axes = (max(1, int(round(self.L(ax) * 16))), max(1, int(round(self.L(ay) * 16))))
        w = -1 if th < 0 else max(1, int(round(self.L(th))))
        cv2.ellipse(self.img, q, axes, ang, a0, a1, col, w, cv2.LINE_AA, 4)
        if glow:
            cv2.ellipse(self.gl, q, axes, ang, a0, a1, col, w, cv2.LINE_AA, 4)

    def poly(self, pts, col, glow=False):
        if len(pts) < 3:
            return
        arr = np.array([self._q(*p) for p in pts], np.int32).reshape(-1, 1, 2)
        cv2.fillPoly(self.img, [arr], col, cv2.LINE_AA, 4)
        if glow:
            cv2.fillPoly(self.gl, [arr], col, cv2.LINE_AA, 4)

    def rect(self, x0, y0, x1, y1, col, th=-1, glow=False):
        if th < 0:
            self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, glow)
        else:
            self.poly_line([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col, th, glow, closed=True)

    def glow_only(self, fn):
        """Рисует только в слой свечения (мягкий свет без жёсткой формы)."""
        keep = self.img
        self.img = self.gl
        try:
            fn()
        finally:
            self.img = keep

    # -------- спрайты
    def blit(self, spr, x, y, alpha=1.0, anchor="c", screen=False, glow=False):
        if alpha <= 0.01 or spr is None:
            return
        if screen:
            sx, sy = x * self.S, y * self.S
        else:
            sx, sy = self.P(x, y)
        h, w = spr.shape[:2]
        if anchor == "c":
            x0, y0 = int(round(sx - w / 2)), int(round(sy - h / 2))
        elif anchor == "b":
            x0, y0 = int(round(sx - w / 2)), int(round(sy - h))
        elif anchor == "l":
            x0, y0 = int(round(sx)), int(round(sy - h / 2))
        else:
            x0, y0 = int(round(sx)), int(round(sy))
        X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(self.W, x0 + w), min(self.H, y0 + h)
        if X1 <= X0 or Y1 <= Y0:
            return
        s = spr[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0]
        a = s[..., 3:4].astype(np.float32) * (alpha / 255.0)
        for tgt in ((self.img, self.gl) if glow else (self.img,)):
            reg = tgt[Y0:Y1, X0:X1].astype(np.float32)
            reg += (s[..., :3].astype(np.float32) - reg) * a
            tgt[Y0:Y1, X0:X1] = reg.astype(np.uint8)

    def text(self, x, y, parts, size, kind="bold", track=0.0, alpha=1.0, anchor="c", screen=False, glow=False,
             reveal=1.0, scale_zoom=False):
        if isinstance(parts, str):
            parts = [(parts, LABC)]
        if reveal < 1.0:
            total = sum(len(t) for t, _ in parts)
            n = int(math.ceil(total * clamp(reveal)))
            cut, left = [], n
            for t, c in parts:
                if left <= 0:
                    break
                cut.append((t[:left], c))
                left -= len(t)
            parts = cut
            if not parts:
                return
        z = self.cam[2] if (scale_zoom and not screen) else 1.0
        spr = text_sprite(parts, size * self.S * z, kind, track)
        self.blit(spr, x, y, alpha, anchor, screen, glow)

    # -------- фон
    def sky(self, kind):
        im = self._sky.get(kind)
        if im is None:
            im = make_sky(kind, self.W, self.H, self.S)
            self._sky[kind] = im
        self.img[:] = im

    def sky_mix(self, k1, k2, k):
        if k <= 0.01:
            return self.sky(k1)
        if k >= 0.99:
            return self.sky(k2)
        self.sky(k1)
        b = self._sky.get(k2)
        if b is None:
            b = make_sky(k2, self.W, self.H, self.S)
            self._sky[k2] = b
        cv2.addWeighted(self.img, 1 - k, b, k, 0, self.img)

    def far(self, kind, ground_y=GY, scroll=0.0, alpha=1.0):
        if kind in (None, "none"):
            return
        z = round(self.cam[2], 2)
        key = (kind, z)
        lay = self._far.get(key)
        if lay is None:
            base = self._far.get((kind, 1.0))
            if base is None:
                base = make_far(kind, self.W, self.S)
                self._far[(kind, 1.0)] = base
            if z == 1.0:
                lay = base
            else:
                rgb, a = base
                h, w = rgb.shape[:2]
                nw, nh = max(2, int(w * z)), max(2, int(h * z))
                lay = (cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA),
                       cv2.resize(a, (nw, nh), interpolation=cv2.INTER_AREA))
                if len(self._far) > 40:
                    self._far.clear()
                self._far[key] = lay
        rgb, a = lay
        h, w = rgb.shape[:2]
        _, gy = self.P(0, ground_y)
        y1 = int(round(gy))
        y0 = y1 - h
        ox = int(scroll * self.S * z * 0.35) % max(1, (w - self.W)) if w > self.W else 0
        Y0, Y1 = max(0, y0), min(self.H, y1)
        if Y1 <= Y0:
            return
        ww = min(self.W, w - ox)
        src = rgb[Y0 - y0:Y1 - y0, ox:ox + ww].astype(np.float32)
        al = a[Y0 - y0:Y1 - y0, ox:ox + ww, None] * alpha
        reg = self.img[Y0:Y1, :ww].astype(np.float32)
        reg += (src - reg) * al
        self.img[Y0:Y1, :ww] = reg.astype(np.uint8)

    def ground(self, gy=GY, col=GROUNDC, scroll=0.0, streaks=True, wet=True):
        _, sy = self.P(0, gy)
        y0 = int(round(sy))
        if y0 >= self.H:
            return
        Y0 = max(0, y0)
        self.img[Y0:] = col
        if streaks:
            for k, (dy, ln, gap, c) in enumerate(((22, 90, 260, (54, 44, 32)), (70, 160, 420, (40, 33, 25)),
                                                  (170, 240, 620, (30, 25, 19)), (320, 320, 900, (24, 20, 16)))):
                off = (scroll * (0.8 + 0.2 * k)) % gap
                x = -off - gap + self.cam[0] - DW / 2 / self.cam[2]
                xe = self.cam[0] + DW / 2 / self.cam[2] + gap
                while x < xe:
                    self.line((x, gy + dy), (x + ln, gy + dy), c, 2 + k)
                    x += gap
        self._gy = y0 if wet else None

    def reflect(self, gy=GY, k=0.24):
        _, sy = self.P(0, gy)
        y0 = int(round(sy))
        if y0 <= 0 or y0 >= self.H:
            return
        R = min(y0, self.H - y0, int(560 * self.S))
        if R < 4:
            return
        src = self.img[y0 - R:y0][::-1].astype(np.float32)
        fade = np.linspace(k, 0.0, R, dtype=np.float32)[:, None, None]
        reg = self.img[y0:y0 + R].astype(np.float32)
        reg += src * fade
        np.clip(reg, 0, 255, out=reg)
        self.img[y0:y0 + R] = reg.astype(np.uint8)

    # -------- кадр
    def begin(self):
        self.gl.fill(0)
        self.cam = (DW / 2, DH / 2, 1.0)
        self.glow_gain = 1.0

    def compose_glow(self):
        if not self.gl.any():
            return
        h4, w4 = max(2, self.H // 4), max(2, self.W // 4)
        small = cv2.resize(self.gl, (w4, h4), interpolation=cv2.INTER_AREA)
        g1 = cv2.GaussianBlur(small, (0, 0), max(1.0, 5 * self.S))
        g2 = cv2.GaussianBlur(small, (0, 0), max(2.0, 18 * self.S))
        g = cv2.addWeighted(g1, 0.9 * self.glow_gain, g2, 0.8 * self.glow_gain, 0)
        big = cv2.resize(g, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        cv2.add(self.img, big, self.img)

    def vignette(self, strength=0.55):
        if self._vig is None or self._vig[0] != strength:
            yy, xx = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
            dx = (xx / self.W - 0.5) * 1.25
            dy = (yy / self.H - 0.5)
            d = np.sqrt(dx * dx + dy * dy) / 0.72
            m = 1.0 - strength * np.clip(d, 0, 1) ** 2.2
            self._vig = (strength, (m * 256).astype(np.uint16)[..., None])
        self.img[:] = ((self.img.astype(np.uint16) * self._vig[1]) >> 8).astype(np.uint8)

    def mul(self, k):
        if k < 0.995:
            cv2.convertScaleAbs(self.img, self.img, alpha=max(0.0, k))

    def flash(self, k, col=(255, 236, 200)):
        if k > 0.01:
            over = np.empty_like(self.img)
            over[:] = col
            cv2.addWeighted(self.img, 1 - k, over, k, 0, self.img)


# ================================================================ небо и дальний план
SKIES = {
    "city": ((6, 6, 6), (40, 30, 21)),
    "night": ((5, 6, 9), (30, 27, 30)),
    "rain": ((8, 8, 9), (34, 31, 29)),
    "autumn": ((10, 7, 5), (62, 38, 20)),
    "snow": ((14, 15, 17), (58, 57, 58)),
    "sunset": ((22, 12, 9), (150, 74, 34)),
    "dawn": ((24, 18, 16), (196, 132, 70)),
    "void": ((4, 4, 4), (22, 14, 9)),
    "cave": ((4, 4, 4), (30, 20, 13)),
}


def make_sky(kind, W, H, S):
    top, hor = SKIES.get(kind, SKIES["city"])
    r = random.Random(sum(map(ord, kind)) * 31)
    hy = int(GY * S)
    k = np.clip(np.arange(H, dtype=np.float32) / max(1, hy), 0, 1) ** 1.7
    col = np.array(top, np.float32)[None, :] + (np.array(hor, np.float32) - np.array(top, np.float32))[None, :] * k[:, None]
    img = np.repeat(col[:, None, :], W, axis=1)
    if kind in ("city", "night", "void", "rain", "snow"):
        for _ in range(int(160 * (0.4 if kind == "rain" else 1.0))):
            x, y = r.randrange(W), r.randrange(int(hy * 0.75))
            b = r.uniform(40, 150) * (0.6 if kind == "rain" else 1.0)
            img[y, x] = np.maximum(img[y, x], (b, b * 0.97, b * 0.9))
    gl = np.zeros_like(img)
    if kind in ("city", "night"):
        c = (int(W * 0.76), int(H * 0.15))
        cv2.circle(img, c, int(28 * S), (232, 224, 206), -1, cv2.LINE_AA)
        cv2.circle(gl, c, int(40 * S), (120, 110, 90), -1, cv2.LINE_AA)
    if kind == "sunset":
        c = (int(W * 0.34), int(hy - 70 * S))
        cv2.circle(img, c, int(120 * S), (255, 182, 104), -1, cv2.LINE_AA)
        cv2.circle(gl, c, int(220 * S), (160, 80, 30), -1, cv2.LINE_AA)
    if kind == "dawn":
        c = (int(W * 0.78), int(hy - 150 * S))
        cv2.circle(img, c, int(80 * S), (255, 214, 150), -1, cv2.LINE_AA)
        cv2.circle(gl, c, int(150 * S), (130, 70, 26), -1, cv2.LINE_AA)
    if gl.any():
        gl = cv2.GaussianBlur(gl, (0, 0), 60 * S)
        img += gl
    # тёплая дымка у горизонта
    band = np.exp(-((np.arange(H, dtype=np.float32) - hy) / (180 * S)) ** 2)[:, None, None]
    img += band * np.array(hor, np.float32)[None, None, :] * 0.35
    return np.clip(img, 0, 255).astype(np.uint8)


def make_far(kind, W, S):
    """Силуэты дальнего плана: RGB + альфа, низ слоя стоит на земле. Ширина 2W для прокрутки."""
    r = random.Random(sum(map(ord, kind)) * 17)
    w = W * 2
    h = int(820 * S)
    rgb = np.zeros((h, w, 3), np.uint8)
    al = np.zeros((h, w), np.float32)
    if kind == "city":
        x = 0
        while x < w:
            bw = int(r.uniform(40, 120) * S)
            bh = int(r.uniform(180, 760) * S)
            c = r.randint(17, 26)
            col = (c + 2, c, c - 3)
            cv2.rectangle(rgb, (x, h - bh), (x + bw, h), col, -1)
            cv2.rectangle(al, (x, h - bh), (x + bw, h), 1.0, -1)
            if r.random() < 0.55:
                cv2.line(rgb, (x + 2, h - bh), (x + bw - 2, h - bh), (120, 96, 62), max(1, int(3 * S)))
            for wy in range(h - bh + int(30 * S), h - int(20 * S), int(r.uniform(22, 40) * S)):
                if r.random() < 0.35:
                    xx = x + int(r.uniform(4, max(5, bw - 8)))
                    cv2.line(rgb, (xx, wy), (xx + int(6 * S), wy), (92, 74, 48), max(1, int(2 * S)))
            if r.random() < 0.3:
                lx = x + bw // 2
                cv2.line(rgb, (lx, h - bh), (lx, h - bh - int(r.uniform(40, 140) * S)), (60, 50, 38), max(1, int(2 * S)))
                cv2.line(al, (lx, h - bh), (lx, h - bh - int(140 * S)), 1.0, max(1, int(2 * S)))
            x += bw + int(r.uniform(2, 14) * S)
        al *= 0.95
    elif kind == "pines":
        for layer, (cnt, hmin, hmax, col) in enumerate(((26, 260, 520, (40, 42, 46)), (16, 360, 640, (70, 72, 76)))):
            for _ in range(cnt):
                cx = r.randrange(w)
                th = int(r.uniform(hmin, hmax) * S)
                bw = int(th * 0.42)
                for k in range(5):
                    yy = h - int(th * k / 5)
                    ww = int(bw * (1 - k / 6))
                    pts = np.array([[cx - ww // 2, yy], [cx + ww // 2, yy], [cx, yy - int(th * 0.34)]], np.int32)
                    cv2.fillPoly(rgb, [pts], col, cv2.LINE_AA)
                    cv2.fillPoly(al, [pts], 1.0, cv2.LINE_AA)
    elif kind in ("mount", "mount_warm"):
        warm = kind == "mount_warm"
        for layer, (amp, base, col) in enumerate(((520, 160, (44, 30, 24) if warm else (26, 24, 26)),
                                                  (300, 60, (24, 16, 12) if warm else (14, 13, 14)))):
            pts = [[0, h]]
            ph = r.uniform(0, 6)
            for x in range(0, w + 40, 40):
                v = (math.sin(x / (210 * S) + ph) * 0.5 + math.sin(x / (93 * S) + ph * 2) * 0.3 + math.sin(x / (37 * S)) * 0.08 + 0.9) / 1.8
                pts.append([x, h - int((base + amp * v) * S)])
            pts.append([w, h])
            arr = np.array(pts, np.int32)
            cv2.fillPoly(rgb, [arr], col, cv2.LINE_AA)
            cv2.fillPoly(al, [arr], 1.0, cv2.LINE_AA)
    elif kind == "rail":    # трибуны: перила, фонари, тёмная толпа
        for i in range(int(w / (26 * S))):
            x = int(i * 26 * S + r.uniform(-6, 6) * S)
            s = r.uniform(0.55, 0.8)
            c = r.randint(42, 64)
            col = (c, c - 3, c - 7)
            hip = h - int(95 * S)
            top = hip - int(95 * s * S)
            cv2.line(rgb, (x, hip), (x, top), col, max(1, int(5 * S)))
            cv2.line(al, (x, hip), (x, top), 1.0, max(1, int(5 * S)))
            cv2.circle(rgb, (x, top - int(20 * s * S)), int(16 * s * S), col, -1, cv2.LINE_AA)
            cv2.circle(al, (x, top - int(20 * s * S)), int(16 * s * S), 1.0, -1, cv2.LINE_AA)
            if r.random() < 0.45:
                for sd in (-1, 1):
                    ex = x + sd * int(r.uniform(14, 26) * S)
                    ey = top - int(r.uniform(36, 70) * S)
                    cv2.line(rgb, (x, top + int(6 * S)), (ex, ey), col, max(1, int(4 * S)))
                    cv2.line(al, (x, top + int(6 * S)), (ex, ey), 1.0, max(1, int(4 * S)))
        rail_y = h - int(70 * S)
        cv2.line(rgb, (0, rail_y), (w, rail_y), (120, 98, 66), max(1, int(3 * S)))
        cv2.line(al, (0, rail_y), (w, rail_y), 1.0, max(1, int(3 * S)))
        cv2.line(rgb, (0, h - int(10 * S)), (w, h - int(10 * S)), (70, 58, 42), max(1, int(2 * S)))
        cv2.line(al, (0, h - int(10 * S)), (w, h - int(10 * S)), 1.0, max(1, int(2 * S)))
        for x in range(0, w, int(34 * S)):
            cv2.line(rgb, (x, rail_y), (x, h - int(10 * S)), (60, 50, 38), max(1, int(2 * S)))
            cv2.line(al, (x, rail_y), (x, h - int(10 * S)), 1.0, max(1, int(2 * S)))
        for x in range(int(120 * S), w, int(360 * S)):
            cv2.line(rgb, (x, rail_y), (x, h - int(780 * S)), (54, 46, 36), max(1, int(4 * S)))
            cv2.line(al, (x, rail_y), (x, h - int(780 * S)), 1.0, max(1, int(4 * S)))
            pts = np.array([[x - int(10 * S), h - int(775 * S)], [x + int(10 * S), h - int(775 * S)],
                            [x + int(150 * S), rail_y], [x - int(150 * S), rail_y]], np.int32)
            cone = np.zeros_like(al)
            cv2.fillPoly(cone, [pts], 0.10, cv2.LINE_AA)
            cone = cv2.GaussianBlur(cone, (0, 0), 14 * S)
            rgb[:] = np.maximum(rgb, (cone[..., None] * np.array([255, 220, 160])).astype(np.uint8))
            al[:] = np.maximum(al, cone * 2.5)
    return rgb, np.clip(al, 0, 1).astype(np.float32)


# ================================================================ стикмен
TH_, SH_, TOR_, UA_, FA_, HEAD_, NECK_ = 64, 62, 92, 50, 48, 25, 9


def P_(**k):
    b = dict(lt=3, lk=4, rt=-3, rk=4, la=-8, le=12, ra=8, re=12, lean=2, ht=0, air=0, hg=0)
    b.update(k)
    return b


def mix(a, b, k):
    k = clamp(k)
    return {key: lerp(a.get(key, 0), b.get(key, 0), k) for key in set(a) | set(b)}


def p_stand(p=0.0):
    b = math.sin(p * 2 * math.pi) * 1.5
    return P_(la=-8 + b, ra=8 - b)


def p_walk(p, a=24):
    s, c = math.sin(2 * math.pi * p), math.cos(2 * math.pi * p)
    return P_(lt=a * s, rt=-a * s, lk=6 + 30 * max(0, c), rk=6 + 30 * max(0, -c), la=-a * 0.8 * s, ra=a * 0.8 * s,
              le=18, re=18, lean=4, air=2 * abs(c))


def p_run(p, a=42):
    s, c = math.sin(2 * math.pi * p), math.cos(2 * math.pi * p)
    return P_(lt=a * s + 10, rt=-a * s + 10, lk=14 + 82 * max(0, c), rk=14 + 82 * max(0, -c), la=-55 * s + 8,
              ra=55 * s + 8, le=95, re=95, lean=16, air=12 * abs(s), ht=4)


P_TIRED = P_(lean=52, lt=22, lk=38, rt=4, rk=22, la=36, le=-10, ra=46, re=-16, ht=18)
P_KNEEL = P_(lean=8, lt=85, lk=85, rt=-15, rk=75, la=8, le=16, ra=-4, re=12, ht=14)
P_KNEEL_DOWN = P_(lean=34, lt=85, lk=85, rt=-15, rk=75, la=22, le=4, ra=14, re=6, ht=32)
P_COLLAPSE = P_(lean=74, lt=95, lk=100, rt=82, rk=96, la=4, le=0, ra=-6, re=0, ht=34, hg=1)
P_SITG = P_(lean=-8, lt=125, lk=150, rt=118, rk=145, la=106, le=40, ra=98, re=46, ht=16)
P_VICTORY = P_(la=158, le=8, ra=-158, re=8, lean=-4, ht=-12)
P_FLAME = P_(la=150, le=14, ra=12, re=18, lean=-2, ht=-10)
P_TREMBLE = P_(lean=-14, la=128, le=105, ra=120, re=112, ht=-8, lt=8, rt=-10)
P_REACH = P_(lean=40, lt=85, lk=85, rt=-15, rk=75, la=30, le=-4, ra=14, re=24, ht=34)
P_SITREST = P_(lean=-14, lt=92, lk=90, rt=84, rk=96, la=-42, le=6, ra=-50, re=4, ht=6, hg=1)
P_SLOUCH = P_(lean=26, lt=98, lk=104, rt=90, rk=100, la=34, le=116, ra=27, re=122, ht=30)
P_WATCH = P_(la=60, le=118, ra=54, re=124, ht=-6)
P_LOOKUP = P_(ht=-34, lean=-8, la=-12, ra=10)


def p_climb(p):
    s = math.sin(2 * math.pi * p)
    return P_(lean=-4, la=150 + 28 * s, le=18, ra=150 - 28 * s, re=18, lt=44 + 30 * max(0, s), lk=78,
              rt=44 + 30 * max(0, -s), rk=78, ht=-10)


def p_swing(p):
    if p < 0.5:
        k = sm(p / 0.5)
        a, lean = lerp(42, 206, k), lerp(10, -12, k)
    elif p < 0.68:
        k = eo((p - 0.5) / 0.18)
        a, lean = lerp(206, 56, k), lerp(-12, 26, k)
    else:
        k = sm((p - 0.68) / 0.32)
        a, lean = lerp(56, 42, k), lerp(26, 10, k)
    return P_(lt=24, lk=14, rt=-22, rk=16, la=a, le=8, ra=a - 6, re=10, lean=lean, ht=lean * 0.4)


def p_place(p):
    k = math.sin(math.pi * clamp(p))
    return P_(lean=lerp(6, 56, k), lt=lerp(3, 40, k), lk=lerp(4, 72, k), rt=lerp(-3, 12, k), rk=lerp(4, 46, k),
              la=lerp(62, 22, k), le=lerp(56, 2, k), ra=lerp(56, 18, k), re=lerp(60, 4, k), ht=lerp(4, 24, k))


def p_laugh(p):
    s = math.sin(4 * math.pi * p)
    return P_(lean=18 + 8 * s, la=30, le=124, ra=22, re=130, ht=15 + 6 * s, air=3 * abs(s))


def p_point(p):
    s = math.sin(4 * math.pi * p)
    return P_(lean=-6 + 3 * s, ra=92, re=0, la=28, le=120, ht=-5, air=2 * abs(s))


def p_cheer(p):
    s = math.sin(4 * math.pi * p)
    return P_(la=150 + 12 * s, ra=-150 + 12 * s, le=10, re=10, air=10 * abs(s))


def p_push(p):
    b = p_walk(p, 16)
    b.update(lean=38, la=82, le=0, ra=70, re=6, ht=-14)
    return b


def joints(x, y, p, sc=1.0, face=1, hip=False, rot=0.0):
    def d(a, l):
        r = math.radians(a)
        return math.sin(r) * face * l * sc, math.cos(r) * l * sc

    def add(a, b):
        return a[0] + b[0], a[1] + b[1]
    lean = p.get("lean", 0)
    kL = d(p["lt"], TH_)
    fL = add(kL, d(p["lt"] - p["lk"], SH_))
    kR = d(p["rt"], TH_)
    fR = add(kR, d(p["rt"] - p["rk"], SH_))
    sh = d(180 - lean, TOR_)
    hd = add(sh, d(180 - lean - p.get("ht", 0), NECK_ + HEAD_))
    eL = add(sh, d(p["la"], UA_))
    hL = add(eL, d(p["la"] + p["le"], FA_))
    eR = add(sh, d(p["ra"], UA_))
    hR = add(eR, d(p["ra"] + p["re"], FA_))
    J = dict(hip=(0.0, 0.0), kL=kL, fL=fL, kR=kR, fR=fR, sh=sh, hd=hd, eL=eL, hL=hL, eR=eR, hR=hR)
    if hip:
        ox, oy = x, y
        low = 0.0
    else:
        low = max(fL[1], fR[1])
        if p.get("hg", 0) > 0.5:
            low = max(low, hL[1], hR[1])
        ox, oy = x, y - low - p.get("air", 0) * sc
    if rot:
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)
        piv = (0.0, low)
        for k, (u, v) in J.items():
            u2, v2 = u - piv[0], v - piv[1]
            J[k] = (piv[0] + u2 * ca - v2 * sa, piv[1] + u2 * sa + v2 * ca)
    return {k: (ox + u, oy + v) for k, (u, v) in J.items()}


def figure(cv, x, y, p, col=HERO, sc=1.0, face=1, glow=False, hip=False, rot=0.0, th=13.0, label=None,
           lab_alpha=1.0, alpha=1.0, lab_dy=0.0):
    if alpha < 1.0:
        col = dim(col, alpha)
    J = joints(x, y, p, sc, face, hip, rot)
    w = th * sc
    far = dim(col, 0.7)
    for a, b in (("hip", "kR"), ("kR", "fR"), ("sh", "eR"), ("eR", "hR")):
        cv.line(J[a], J[b], far, w, glow)
    for a, b in (("hip", "kL"), ("kL", "fL"), ("hip", "sh"), ("sh", "eL"), ("eL", "hL")):
        cv.line(J[a], J[b], col, w, glow)
    cv.circle(J["hd"], HEAD_ * sc, col, -1, glow)
    if label and lab_alpha > 0.02:
        hx, hy = J["hd"]
        cv.text(hx, hy - HEAD_ * sc - 26 - lab_dy, label, 20 if len(label) < 14 else 16, "reg", 0.32,
                alpha=lab_alpha * alpha)
    return J


# ================================================================ частицы и погода (без состояния)
def _rng_arr(seed, n, k):
    return np.random.default_rng(seed).random((n, k))


_RA = {}


def rnd_arr(seed, n, k=4):
    key = (seed, n, k)
    a = _RA.get(key)
    if a is None:
        a = _rng_arr(seed, n, k)
        _RA[key] = a
    return a


def rain(cv, t, amount=1.0):
    if amount <= 0.02:
        return
    n = int(150 * amount)
    R = rnd_arr(11, 150)
    for i in range(n):
        x = (R[i, 0] * 1400 + t * 260) % 1400 - 160
        y = (R[i, 1] * 2200 + t * (1900 + 700 * R[i, 2])) % 2200 - 150
        L_ = 34 + 30 * R[i, 3]
        c = int(70 + 60 * R[i, 3])
        a, b = (x * cv.S, y * cv.S), ((x - L_ * 0.18) * cv.S, (y - L_) * cv.S)
        cv2.line(cv.img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (c, c, c + 6), max(1, int(2 * cv.S)), cv2.LINE_AA)


def snow(cv, t, amount=1.0):
    if amount <= 0.02:
        return
    n = int(130 * amount)
    R = rnd_arr(12, 130)
    for i in range(n):
        x = (R[i, 0] * 1200 + math.sin(t * (0.6 + R[i, 2]) + i) * 30) % 1200 - 60
        y = (R[i, 1] * 2100 + t * (90 + 120 * R[i, 2])) % 2100 - 90
        r_ = (2 + 4 * R[i, 3]) * cv.S
        c = int(150 + 90 * R[i, 3])
        cv2.circle(cv.img, (int(x * cv.S), int(y * cv.S)), max(1, int(r_)), (c, c, c), -1, cv2.LINE_AA)


def leaves(cv, t, amount=1.0):
    if amount <= 0.02:
        return
    n = int(40 * amount)
    R = rnd_arr(13, 40)
    for i in range(n):
        x = (R[i, 0] * 1200 + t * 120 + math.sin(t * 1.3 + i) * 50) % 1200 - 60
        y = (R[i, 1] * 2100 + t * (140 + 90 * R[i, 2])) % 2100 - 90
        ang = (t * 160 * (R[i, 3] - 0.5) + i * 40) % 360
        col = (int(150 + 60 * R[i, 2]), int(80 + 40 * R[i, 3]), 34)
        cv2.ellipse(cv.img, (int(x * cv.S), int(y * cv.S)), (max(1, int(9 * cv.S)), max(1, int(4 * cv.S))), ang, 0, 360,
                    col, -1, cv2.LINE_AA)


def burst(cv, x, y, dt, n=18, seed=1, speed=420, grav=900, life=0.7, col=GOLDB, size=5, glow=True, up=False):
    if dt < 0 or dt > life:
        return
    R = rnd_arr(1000 + seed, n)
    k = 1 - dt / life
    for i in range(n):
        ang = R[i, 0] * math.pi * 2
        if up:
            ang = -math.pi / 2 + (R[i, 0] - 0.5) * 2.2
        v = speed * (0.3 + 0.7 * R[i, 1])
        px_ = x + math.cos(ang) * v * dt
        py_ = y + math.sin(ang) * v * dt + 0.5 * grav * dt * dt
        cv.circle((px_, py_), size * (0.4 + 0.6 * R[i, 2]) * (0.4 + 0.6 * k), dim(col, 0.4 + 0.6 * k), -1, glow)


def dust(cv, x, y, dt, n=14, seed=2, spread=160, life=1.2, col=(70, 62, 54)):
    if dt < 0 or dt > life:
        return
    R = rnd_arr(2000 + seed, n)
    k = dt / life
    for i in range(n):
        px_ = x + (R[i, 0] - 0.5) * 2 * spread * eo(k)
        py_ = y - R[i, 1] * 90 * eo(k)
        cv.circle((px_, py_), (16 + 30 * R[i, 2]) * (0.5 + k), dim(col, (1 - k) * 0.9), -1)


def flag(cv, x, y, t, h=170, k=1.0):
    if k <= 0.01:
        return
    top = y - h * k
    cv.line((x, y), (x, top), (200, 190, 176), 5)
    pts = [(x, top)]
    for i in range(1, 9):
        u = i / 8
        pts.append((x + 92 * u * k, top + 4 + math.sin(t * 7 - u * 4) * 7 * u + 22 * u))
    for i in range(8, -1, -1):
        u = i / 8
        pts.append((x + 92 * u * k, top + 58 - 14 * u + math.sin(t * 7 - u * 4) * 7 * u))
    cv.poly(pts, (196, 44, 40), glow=False)


def flame(cv, x, y, t, s=1.0, k=1.0, seed=0):
    if k <= 0.02:
        return
    s *= k
    fl = 0.85 + 0.15 * math.sin(t * 23 + seed) + 0.08 * math.sin(t * 41 + seed * 3)
    for (w, h, col) in ((22, 62, (226, 132, 48)), (15, 46, GOLDB), (8, 28, (255, 246, 220))):
        pts = []
        for i in range(18):
            a = i / 17 * math.pi * 2
            r = 1 - 0.55 * max(0, -math.cos(a))
            px_ = x + math.sin(a) * w * s * r
            py_ = y - 6 * s + math.cos(a) * h * 0.4 * s * (1 if math.cos(a) > 0 else fl * 1.6)
            pts.append((px_ + math.sin(t * 9 + i) * 1.5 * s, py_))
        cv.poly(pts, col, glow=True)


def summit(cv, t, t0, label, rnd_seed=3):
    """Общая финальная сцена: вершина над облаками на рассвете, герой с поднятыми руками."""
    cv.cam = (DW / 2, DH / 2 - 40 * seg(t, t0, t0 + 8), 1.0 + 0.05 * seg(t, t0, t0 + 8))
    cv.sky("dawn")
    cv.far("mount_warm", GY + 120)
    R = rnd_arr(77, 12)
    for i in range(12):        # море облаков
        x = (R[i, 0] * 1500 - 210 + t * (8 + 10 * R[i, 1])) % 1500 - 210
        y = GY + 40 + R[i, 1] * 220
        cv.ellipse((x, y), 200 + 120 * R[i, 2], 50 + 30 * R[i, 3], 0, 0, 360,
                   (70 + int(30 * R[i, 3]), 56 + int(20 * R[i, 3]), 46 + int(14 * R[i, 3])))
    top = GY - 60
    cv.poly([(140, DH + 200), (330, GY + 120), (450, top + 10), (540, top - 4), (640, top + 14), (760, GY + 150),
             (960, DH + 200)], (26, 20, 16))
    cv.poly_line([(330, GY + 120), (450, top + 10), (540, top - 4), (640, top + 14)], (120, 86, 52), 4)
    k = seg(t, t0, t0 + 0.8)
    pose = mix(p_walk(t * 1.2), P_VICTORY, sm(seg(t, t0 + 0.7, t0 + 1.3)))
    figure(cv, lerp(470, 540, eo(k)), top + 2, pose, HERO, 1.0, 1, True, label=label)


def season_of(t):
    seq = ("rain", "autumn", "snow", "sunset", "night")
    i = int(max(0.0, t - DROP) / (4 * BEAT))
    return seq[i % len(seq)]


FAR_OF = {"rain": "city", "autumn": "city", "snow": "pines", "sunset": "mount_warm", "night": "mount", "city": "city",
          "dawn": "mount_warm"}


def season_fx(cv, kind, t):
    if kind == "rain":
        rain(cv, t, 1.0)
    elif kind == "snow":
        snow(cv, t, 1.0)
    elif kind == "autumn":
        leaves(cv, t, 1.0)


# ================================================================ базовый шаблон
class Base:
    SKY = "city"
    FAR = "city"

    def __init__(self, spec, seed=1):
        self.sp = spec
        self.seed = seed
        self.r = random.Random(seed * 7919 + 13)
        self.label = (spec.get("label") or "").strip()
        self.end = (spec.get("end") or "").strip()
        self.words = [w for w in (spec.get("words") or []) if w][:5]
        self.after = [w for w in (spec.get("after") or []) if w][:3]
        self.kind = spec.get("words_kind", "mock")
        self.hlab = spec.get("hero", "") or ""
        self.hlab2 = spec.get("hero_after") or self.hlab
        c = spec.get("counter")
        self.cnt = None
        if c and len(c) >= 3:
            fmt = c[3] if len(c) > 3 and isinstance(c[3], str) else ""
            self.cnt = (str(c[0]), float(c[1]), float(c[2]), fmt)
        self.ev = [(DROP, "impact"), (DROP - 1.7, "riser")]
        self.wsched, self.asched = [], []
        self.setup()
        for w, a, b, _ in self.wsched + self.asched:
            self.ev.append((a, "tick"))
        self.ev.sort()

    def setup(self):
        pass

    def sched(self, words, t0, t1, spots):
        out = []
        n = len(words)
        if not n:
            return out
        gap = (t1 - t0) / n
        for i, w in enumerate(words):
            a = t0 + i * gap
            b = min(t1 + 0.5, a + max(1.7, gap * 1.4))
            out.append((w, a, b, spots[i % len(spots)]))
        return out

    def hero_label(self, t):
        return self.hlab2 if t >= DROP else self.hlab

    def cval(self, t):
        """Текст табло или None."""
        if not self.cnt:
            return None
        cap, a, b, fmt = self.cnt
        k = self.cprog(t)
        v = lerp(a, b, k)
        return cap, (("%.2f" % v) if fmt == "f2" else "{:,}".format(int(round(v))).replace(",", " "))

    def cprog(self, t):
        if t < DROP:
            return 0.12 * sm(seg(t, 0.6, PAUSE))
        return lerp(0.12, 1.0, seg(t, DROP, WIN) ** 1.35)

    # ---------------- надписи поверх
    def hud(self, cv, t):
        S = cv.S
        if self.label:
            cv.text(DW / 2, 330, [(self.label, LABC)], 30, "reg", 0.34, alpha=sm(seg(t, 0.1, 0.7)), screen=True)
        cvv = self.cval(t)
        if cvv:
            cap, num = cvv
            a = sm(seg(t, 0.3, 0.9))
            spr_n = text_sprite([(num, GOLDB)], 46 * S, "mono", 0.02)
            spr_c = text_sprite([(cap, LABC)], 17 * S, "reg", 0.3)
            w = max(spr_n.shape[1], spr_c.shape[1]) / S + 44
            cx, cy = 790, 470
            x0, x1 = cx - w / 2, cx + w / 2
            keep = cv.cam
            cv.cam = (DW / 2, DH / 2, 1.0)
            cv.rect(x0, cy - 50, x1, cy + 44, dim((18, 15, 11), a))
            cv.rect(x0, cy - 50, x1, cy + 44, dim(GOLD, a), th=3, glow=True)
            cv.cam = keep
            cv.blit(spr_c, cx, cy - 28, a, screen=True)
            cv.blit(spr_n, cx, cy + 10, a, screen=True)
        for sch in (self.wsched, self.asched):
            for w, a, b, (x, y) in sch:
                if a <= t < b:
                    rev = clamp((t - a) / 0.32)
                    al = 1 - sm(seg(t, b - 0.25, b))
                    sx, sy = cv.P(x, y)
                    if self.kind == "kind":
                        parts = [(w, GOLDB)]
                    else:
                        ws = w.split(" ")
                        parts = ([(" ".join(ws[:-1]) + " ", (236, 232, 224))] if len(ws) > 1 else []) + [(ws[-1], RED)]
                    cv.text(sx / S, sy / S, parts, 34, "black", 0.06, alpha=al, screen=True, reveal=rev)
        if self.end:
            a = sm(seg(t, DUR - 3.4, DUR - 2.6))
            if a > 0:
                lines = wrap_words(self.end, 24)
                for i, ln in enumerate(lines):
                    cv.text(DW / 2, 1470 + i * 58 - (len(lines) - 1) * 29, [(ln, (240, 234, 222))], 40, "bold", 0.12,
                            alpha=a, screen=True)

    PAUSE_DIM = 0.42

    def post(self, cv, t):
        cv.vignette(0.55)
        k = 1.0 - self.PAUSE_DIM * bump(t, PAUSE + 0.2, DROP - 0.05, 0.4)
        k *= sm(seg(t, 0.0, 0.35))
        cv.mul(k)
        cv.flash(0.55 * (1 - seg(t, DROP, DROP + 0.28)) if t >= DROP else 0.0)

    def frame(self, cv, t):
        raise NotImplementedError


# ================================================================ 1. Башня
class Tower(Base):
    def setup(self):
        self.bw, self.bh, self.tx = 84, 34, 650
        self.rmax = 44
        self.rival = self.sp.get("rival")
        self.bwords = bool(self.sp.get("brick_words"))
        r = self.r
        self.crowd = [(90 + i * 82 + r.uniform(-8, 8), r.random(), r.uniform(0.86, 0.95)) for i in range(4)]
        spots = [(260, GY - 430), (330, GY - 540), (210, GY - 640), (340, GY - 360), (240, GY - 500)]
        self.wsched = self.sched(self.words, 3.3, 10.3, spots)
        self.asched = self.sched(self.after, 25.0, 29.6, [(300, GY - 360), (330, GY - 480)])
        self.place_t = [1.2 + 1.45 * k for k in range(6)]
        self.ev += [(x + 0.55, "brick") for x in self.place_t]
        if self.rival:
            self.ev += [(DROP + 0.05, "crash")]

    def rows(self, t):
        if t < DROP:
            n = sum(1 for x in self.place_t if t >= x + 0.55)
            return 0.34 + n * (3.66 / len(self.place_t))
        return lerp(4.0, self.rmax, seg(t, DROP, WIN - 0.6) ** 1.2)

    def top(self, t):
        return GY - math.ceil(self.rows(t) - 1e-6) * self.bh

    def draw_tower(self, cv, x, rows, col=BRICK, edge=BRICKL, wob=0.0, t=0.0):
        n = int(rows * 3 + 1e-6)
        frac = rows * 3 - n
        for i in range(n + (1 if frac > 0.05 else 0)):
            row, c = divmod(i, 3)
            y1 = GY - row * self.bh
            off = wob * row * row * 0.06
            if row % 2 == 0:
                x0 = x - 1.5 * self.bw + c * self.bw
                w = self.bw
            else:
                x0 = x - 1.5 * self.bw + (0 if c == 0 else self.bw * (c - 0.5))
                w = self.bw * (0.5 if c in (0, 2) else 1.0)
                if c == 2:
                    w = self.bw * 1.5
            dy = 0.0
            al = 1.0
            if i == n:
                dy = -(1 - frac) * 40
                al = frac
            cv.rect(x0 + 2 + off, y1 - self.bh + 2 + dy, x0 + w - 2 + off, y1 - 2 + dy, dim(col, al))
            cv.line((x0 + 3 + off, y1 - self.bh + 3 + dy), (x0 + w - 3 + off, y1 - self.bh + 3 + dy), dim(edge, al), 2)

    def frame(self, cv, t):
        rows = self.rows(t)
        top = GY - rows * self.bh
        cy = 960
        if t >= DROP:
            cy = min(960.0, top + 60)
        z, cx = 1.0, DW / 2
        if t >= WIN:
            k = sm(seg(t, WIN + 0.8, WIN + 4.0))
            z = lerp(1.0, 0.42, k)
            cy = lerp(cy, (top + GY) / 2 + 60, k)
            cx = lerp(DW / 2, self.tx - 80, k)
        cv.cam = (cx, cy, z)
        sky = season_of(t) if DROP <= t < WIN else ("rain" if 8.5 <= t < DROP else "city")
        cv.sky(sky)
        cv.far(FAR_OF.get(sky, "city"), GY)
        # облака на высоте (видны, когда башня уже выросла)
        if t >= DROP:
            for i, (ox, oy, w) in enumerate(((120, -1250, 420), (820, -1330, 520), (430, -1440, 380))):
                cv.glow_only(lambda ox=ox, oy=oy, w=w: cv.ellipse((ox + (t * 12) % 60, GY + oy), w, 54, 0, 0, 360,
                                                                (40, 34, 30)))
        cv.ground(GY, scroll=0)
        # соперник-башня
        if self.rival:
            if t < DROP:
                rr = lerp(0, 18, sm(seg(t, 0.8, 8.0)))
                wob = math.sin(t * 9) * 2.2 * seg(t, 9.5, DROP)
                self.draw_tower(cv, 260, rr, (44, 42, 40), (70, 66, 62), wob)
                cv.text(260, GY - rr * self.bh - 40, self.rival, 20, "reg", 0.3, alpha=0.9)
            else:
                dt = t - DROP
                R = rnd_arr(31, 54)
                for i in range(54):
                    row, c = divmod(i, 3)
                    x0 = 260 - 1.5 * self.bw + c * self.bw
                    y0 = GY - row * self.bh
                    vx = (R[i, 0] - 0.5) * 420
                    vy = -R[i, 1] * 200
                    x = x0 + vx * dt
                    y = min(GY - 12, y0 + vy * dt + 0.5 * 1500 * dt * dt * (0.4 + row / 18))
                    a = 1 - seg(dt, 1.6, 2.6)
                    if a > 0:
                        cv.rect(x, y - self.bh, x + self.bw - 6, y - 4, dim((44, 42, 40), a))
                dust(cv, 260, GY - 20, dt, 16, 5, 260, 1.8)
        self.draw_tower(cv, self.tx, rows)
        # толпа
        if t < 10.6:
            for i, (x, ph, sc) in enumerate(self.crowd):
                wk = seg(t, 8.0 + i * 0.25, 10.6)
                face = -1 if wk > 0 else 1
                if self.kind == "kind":
                    pose, face, xx = (p_cheer(t * 0.5 + ph) if i % 2 else P_WATCH), 1, x
                    if i > 1:
                        continue
                else:
                    pose = p_walk(t * 1.1 + ph) if wk > 0 else (p_point(t * 0.7 + ph) if i % 2 else p_laugh(t * 0.6 + ph))
                    xx = x - wk * 320
                figure(cv, xx, GY, pose, GREY, sc, face, alpha=1 - seg(t, 9.8, 10.6) if self.kind != "kind" else 1.0)
        elif self.kind == "kind" and t < DROP:
            pass
        if t >= WIN + 1.5:
            for i, (x, ph, sc) in enumerate(self.crowd):
                figure(cv, x + 60, GY, P_LOOKUP if self.kind != "kind" else p_cheer(t * 0.5 + ph), GREY, sc * 0.95, 1,
                       alpha=sm(seg(t, WIN + 1.5, WIN + 2.5)))
        # слова-кирпичи
        if self.bwords and t < DROP:
            for w, a, b, (x, y) in self.wsched:
                k = seg(t, b - 0.6, b + 0.4)
                if 0 < k < 1:
                    tx_, ty_ = self.tx, top - 20
                    px_, py_ = lerp(x, tx_, k), lerp(y, ty_, k) - math.sin(k * math.pi) * 120
                    cv.rect(px_ - 30, py_ - 12, px_ + 30, py_ + 12, dim(BRICKL, 1 - k * 0.3))
        # герой
        if t < DROP:
            hx = self.tx - 190
            if t < 8.6:
                ph = 0.0
                for x in self.place_t:
                    if x <= t < x + 1.1:
                        ph = (t - x) / 1.1
                pose = p_place(ph) if ph > 0 else p_stand(t * 0.3)
            elif t < 12.1:
                pose = mix(p_stand(), P_SITG, sm(seg(t, 8.6, 9.2)))
            else:
                pose = mix(P_SITG, p_stand(), sm(seg(t, 12.1, 12.5)))
            figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=self.hero_label(t))
        else:
            tp = GY - math.floor(rows + 1e-6) * self.bh
            if t < WIN:
                pose = p_place((t - DROP) / (2 * BEAT) % 1.0)
            elif t < WIN + 3.5:
                pose = mix(p_place(0), P_VICTORY, sm(seg(t, WIN, WIN + 0.5)))
            else:
                pose = mix(P_VICTORY, P_SITG, sm(seg(t, WIN + 3.5, WIN + 4.3)))
            figure(cv, self.tx - 30, tp, pose, HERO, 1.0, 1, True, label=self.hero_label(t))
        if t < DROP:
            cv.reflect(GY)
        if 8.5 <= t < DROP:
            rain(cv, t, sm(seg(t, 8.5, 9.3)))
        elif DROP <= t < WIN:
            season_fx(cv, season_of(t), t)


# ================================================================ 2. Забег
class Race(Base):
    def setup(self):
        sp = self.sp
        self.mode = sp.get("mode", "comeback")
        self.rivals = (sp.get("rivals") or ["TALENT"])[:3]
        c = sp.get("counter") or ["KM", 0, 42, 30]
        self.cap = str(c[0])
        self.c0, self.c1 = float(c[1]), float(c[2])
        self.fail = float(c[3]) if len(c) > 3 and not isinstance(c[3], str) else (self.c0 + self.c1) * 0.7
        self.cnt = None
        # прокрутка: интеграл скорости
        dt = 1 / 120
        n = int(DUR / dt) + 2
        sc = np.zeros(n)
        s = 0.0
        for i in range(n):
            sc[i] = s
            s += self.speed(i * dt) * dt
        self.scr = sc
        self.dt = dt
        if self.mode == "comeback":
            spots = [(250, GY - 560), (300, GY - 430), (200, GY - 660)]
            self.ev += [(6.5, "thud"), (7.0, "whoosh"), (PAUSE, "whoosh"), (WIN, "whoosh"), (26.0, "cheer")]
        else:
            spots = [(300, GY - 520), (520, GY - 600), (260, GY - 680)]
            self.ev += [(26.0, "cheer")]
        self.wsched = self.sched(self.words, 7.3 if self.mode == "comeback" else 4.2, 10.6, spots)
        self.asched = self.sched(self.after, 26.8, 29.6, [(330, GY - 520), (520, GY - 600)])

    def speed(self, t):
        if self.mode == "comeback":
            if t < 3.2:
                return 900
            if t < 6.2:
                return lerp(900, 0, sm(seg(t, 3.2, 6.2)))
            if t < DROP:
                return 0
            if t < WIN:
                return 1000
            if t < 26.4:
                return 950
            return lerp(950, 0, sm(seg(t, 26.4, 27.6)))
        if t < PAUSE:
            return 640
        if t < DROP:
            return 300
        if t < WIN:
            return 900
        if t < 25.3:
            return 700
        return lerp(700, 0, sm(seg(t, 25.3, 26.4)))

    def scroll(self, t):
        i = min(len(self.scr) - 1, max(0, int(t / self.dt)))
        return float(self.scr[i])

    def cval(self, t):
        if self.mode == "comeback":
            if t < 7.0:
                v = lerp(self.c0, self.fail, sm(seg(t, 0.3, 5.6)))
                return self.cap, "%d" % round(v)
            if t >= WIN:
                return (self.cap, "%d" % round(lerp(self.c0 + (self.c1 - self.c0) * 0.75, self.c1, seg(t, WIN, 26.2)))) \
                    if t < 26.2 else ("FINISH", "1ST")
            return None
        if t < DROP:
            v = lerp(self.c0, self.c0 + (self.c1 - self.c0) * 0.25, seg(t, 0.3, DROP))
        elif t < 25.0:
            v = lerp(self.c0 + (self.c1 - self.c0) * 0.25, self.c1, seg(t, DROP, 25.0))
        else:
            return "FINISH", "1ST"
        return self.cap, "%d" % round(v)

    def road(self, cv, t, sky="city", rail=True):
        s = self.scroll(t)
        cv.sky(sky)
        cv.far(FAR_OF.get(sky, "city"), GY - 40, scroll=s * 0.4)
        if rail:
            cv.far("rail", GY - 30, scroll=s * 1.6)
        cv.ground(GY, scroll=s)
        return s

    def gantry(self, cv, x, t):
        cv.line((x, GY), (x, GY - 520), (90, 78, 60), 8)
        cv.line((x - 40, GY - 520), (x + 260, GY - 520), (90, 78, 60), 8)
        cv.rect(x + 20, GY - 600, x + 230, GY - 528, (20, 16, 12))
        cv.rect(x + 20, GY - 600, x + 230, GY - 528, GOLD, th=3, glow=True)
        cv.text(x + 125, GY - 566, [("FINISH", GOLDB)], 30, "bold", 0.1, scale_zoom=True)
        cv.line((x, GY), (x, GY + 70), (240, 240, 240), 6)

    def podium(self, cv, t):
        cv.sky("void")
        cv.far("rail", GY - 260, scroll=0)
        cv.ground(GY, (16, 13, 10), streaks=False)
        cv.poly([(470, DH + 100), (610, DH + 100), (575, GY), (505, GY)], (64, 22, 18))
        cv.line((505, GY), (470, DH + 100), (150, 120, 70), 3)
        cv.line((575, GY), (610, DH + 100), (150, 120, 70), 3)
        blocks = ((540, 170, "1"), (365, 120, "2"), (715, 86, "3"))
        for x, h, num in blocks:
            cv.rect(x - 88, GY - h, x + 88, GY, (30, 25, 20))
            cv.line((x - 88, GY - h), (x + 88, GY - h), (150, 120, 76), 3)
            cv.text(x, GY - h / 2 + 6, [(num, (170, 150, 120))], 56, "reg", 0.0)
        # ферма и свет
        cv.line((240, GY - 170), (240, GY - 760), (70, 60, 48), 6)
        cv.line((840, GY - 170), (840, GY - 760), (70, 60, 48), 6)
        cv.line((240, GY - 760), (840, GY - 760), (70, 60, 48), 6)
        cv.rect(430, GY - 860, 650, GY - 770, (20, 16, 12))
        cv.rect(430, GY - 860, 650, GY - 770, GOLD, th=3, glow=True)
        cv.text(540, GY - 828, [("FINISH", GOLDB)], 30, "bold", 0.1)
        cv.text(540, GY - 792, [("WINNER", LABC)], 14, "reg", 0.3)
        for x, h, _ in blocks:
            cv.glow_only(lambda x=x, h=h: cv.poly([(x - 14, GY - 750), (x + 14, GY - 750), (x + 110, GY - h), (x - 110, GY - h)],
                                                (46, 38, 26)))
        meds = ((240, 200, 120), (200, 200, 205), (196, 130, 80))
        order = (0, 1, 2)
        for j, (x, h, _) in zip(order, blocks):
            if j >= len(self.rivals):
                continue
            J = figure(cv, x, GY - h, p_stand(t * 0.3 + j) if j else mix(p_stand(), P_VICTORY, 0.5 + 0.5 * math.sin(t * 2)),
                       (200, 192, 182) if j == 0 else GREY, 0.92, 1, j == 0, label=self.rivals[j])
            sx, sy = J["sh"]
            cv.circle((sx + 2, sy + 24), 9, meds[j], -1, glow=True)
        # герой в толпе на переднем плане
        figure(cv, 170, GY + 260, P_WATCH, HERO, 1.35, 1, True, label=self.hero_label(t))

    def frame(self, cv, t):
        if self.mode == "comeback":
            return self.frame_cb(cv, t)
        return self.frame_tt(cv, t)

    def runners(self, cv, t, offs, phase_spd=1.9):
        for j, dx in sorted(offs, key=lambda q: q[1]):
            if j < 0 or j >= len(self.rivals):
                continue
            figure(cv, DW / 2 + dx, GY, p_run(t * phase_spd + j * 0.31), GREY if j else (178, 170, 160), 0.96, 1,
                   label=self.rivals[j])

    def frame_cb(self, cv, t):
        if 7.0 <= t < PAUSE:
            return self.podium(cv, t)
        if t < PAUSE:
            self.road(cv, t, "city")
            k = sm(seg(t, 3.2, 6.0))
            offs = [(j, (60 + 90 * j) + k * 700) for j in range(len(self.rivals))]
            self.runners(cv, t, offs)
            hx = DW / 2 - 40 - 220 * k
            if t < 5.6:
                pose = mix(p_run(t * 1.9), P_TIRED, sm(seg(t, 4.9, 5.6)))
            else:
                pose = mix(P_TIRED, P_KNEEL_DOWN, sm(seg(t, 6.0, 6.6)))
            figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=self.hero_label(t))
            cv.reflect(GY)
            return
        if t < DROP:
            self.road(cv, t, "rain")
            pose = mix(P_KNEEL_DOWN, p_stand(), sm(seg(t, 12.0, 12.5)))
            figure(cv, DW / 2 - 60, GY, pose, HERO, 1.0, 1, True, label=self.hero_label(t))
            cv.reflect(GY)
            rain(cv, t, 1.0)
            return
        if t < WIN:
            sk = season_of(t)
            self.road(cv, t, sk, rail=False)
            figure(cv, DW / 2, GY, p_run((t - DROP) / (2 * BEAT)), HERO, 1.0, 1, True, label=self.hero_label(t))
            cv.reflect(GY)
            season_fx(cv, sk, t)
            return
        s = self.road(cv, t, "city")
        k = sm(seg(t, WIN, 25.2))
        hx = lerp(-460, 230, k)
        slow = sm(seg(t, 26.6, 28.0))
        offs = [(j, lerp(-120 + 110 * j, -380 + 100 * j - 260 * slow, k)) for j in range(len(self.rivals))]
        self.runners(cv, t, offs)
        fin_x = DW / 2 + 4790 - (s - self.scroll(WIN))
        if -400 < fin_x < 1400:
            self.gantry(cv, fin_x, t)
        stop = sm(seg(t, 26.4, 27.4))
        pose = mix(p_run(t * 2.1), P_VICTORY, stop)
        figure(cv, DW / 2 + hx, GY, pose, HERO, 1.0, 1, True, label=self.hero_label(t))
        if t > 27.0:
            burst(cv, DW / 2 + hx, GY - 330, t - 27.0, 30, 4, 520, 500, 1.4)
        cv.reflect(GY)

    def frame_tt(self, cv, t):
        sk = season_of(t) if DROP <= t < WIN else ("rain" if PAUSE <= t < DROP else "city")
        s = self.road(cv, t, sk, rail=not (DROP <= t < WIN))
        # соперник
        rx = None
        if t < 4.0:
            rx = DW / 2 + lerp(-20, 820, sm(seg(t, 0.2, 3.8)) ** 1.4)
            figure(cv, rx, GY, p_run(t * 2.8, 50), GREY, 0.96, 1, label=self.rivals[0])
        elif t < 16.0:
            wx = self.scroll(PAUSE) + DW / 2 + 140
            rx = wx - s + DW / 2 - DW / 2
            sx = DW / 2 + (wx - s)
            if -200 < sx < 1300:
                figure(cv, sx, GY, P_SITREST, GREY, 0.96, 1, label=self.rivals[0])
        hx = DW / 2 - 60
        if t < WIN:
            figure(cv, hx, GY, p_run(t * 1.55, 34), HERO, 1.0, 1, True, label=self.hero_label(t))
        else:
            fin_x = DW / 2 + 2510 - (s - self.scroll(WIN))
            if -400 < fin_x < 1400:
                self.gantry(cv, fin_x, t)
            stop = sm(seg(t, 25.3, 26.3))
            figure(cv, hx + 120 * seg(t, WIN, 25.0), GY, mix(p_run(t * 1.6, 34), P_VICTORY, stop), HERO, 1.0, 1, True,
                   label=self.hero_label(t))
            if t > 26.0:
                burst(cv, hx + 120, GY - 330, t - 26.0, 30, 4, 520, 500, 1.4)
        cv.reflect(GY)
        if DROP <= t < WIN:
            season_fx(cv, sk, t)
        elif PAUSE <= t < DROP:
            rain(cv, t, 1.0)


# ================================================================ 3. Стена
class Wall(Base):
    TOP = GY - 1560

    def setup(self):
        self.wx0, self.wx1 = 650, 1050
        self.obj = self.sp.get("obj", "")
        self.quit = list(self.sp.get("quitters") or [])[:3]
        self.reach = bool(self.sp.get("reach"))
        r = self.r
        self.crowd = [(70 + i * 70 + r.uniform(-8, 8), r.random(), r.uniform(0.85, 0.95)) for i in range(4)]
        spots = [(250, GY - 470), (300, GY - 600), (210, GY - 360), (330, GY - 700)]
        if self.quit:
            spots = [(420, GY - 300 - 120 * i) for i in range(3)]
        self.wsched = self.sched(self.words, 3.6, 10.6, spots)
        self.asched = self.sched(self.after, 25.6, 29.6, [(250, GY - 420), (300, GY - 560)])
        if not self.quit:
            self.ev += [(5.25, "thud"), (8.85, "thud")]
        self.ev += [(23.0, "whoosh")]

    def hip(self, t):
        base = GY - 124
        if self.quit:
            if t < DROP:
                return lerp(base, base - 300, sm(seg(t, 3.0, 10.8)))
            return lerp(base - 300, self.TOP + 20, sm(seg(t, DROP, 21.0)))
        if t < 3.1:
            return base
        if t < 5.0:
            return lerp(base, base - 170, sm(seg(t, 3.1, 5.0)))
        if t < 5.3:
            return lerp(base - 170, base, seg(t, 5.0, 5.3) ** 2)
        if t < 6.8:
            return base
        if t < 8.6:
            return lerp(base, base - 250, sm(seg(t, 6.8, 8.6)))
        if t < 8.9:
            return lerp(base - 250, base, seg(t, 8.6, 8.9) ** 2)
        if t < DROP:
            return base
        return lerp(base, self.TOP + 20, sm(seg(t, DROP, 21.0)))

    def draw_wall(self, cv, t):
        y0, y1 = self.TOP, GY
        cv.rect(self.wx0, y0, self.wx1, y1, (30, 26, 22))
        cv.line((self.wx0, y0), (self.wx0, y1), (70, 60, 48), 3)
        cv.line((self.wx0, y0), (self.wx1, y0), (120, 100, 70), 4)
        cy_ = cv.cam[1]
        vis0 = cy_ - 1000 / cv.cam[2]
        vis1 = cy_ + 1000 / cv.cam[2]
        row = 0
        y = y1
        while y > y0:
            if vis0 - 60 < y < vis1 + 60:
                cv.line((self.wx0, y), (self.wx1, y), (40, 35, 30), 2)
                off = 0 if row % 2 else 50
                for x in range(int(self.wx0 + off), int(self.wx1), 100):
                    cv.line((x, y), (x, y - 40), (40, 35, 30), 2)
            y -= 40
            row += 1
        if self.obj:
            cv.text((self.wx0 + self.wx1) / 2, GY - 420, [(self.obj, (150, 140, 128))], 26, "bold", 0.22, scale_zoom=True)
        # золотые зацепки по пути наверх
        hy = self.hip(t)
        if t >= DROP:
            for i in range(40):
                yy = GY - 200 - i * 34
                if yy > hy - 120 and yy > self.TOP:
                    cv.rect(self.wx0 - 3, yy, self.wx0 + 7, yy + 12, GOLD, glow=True)

    def frame(self, cv, t):
        hy = self.hip(t)
        cy = 960.0
        if t >= DROP:
            cy = min(960.0, hy + 150)
        z, cx = 1.0, DW / 2
        if t >= WIN:
            cy = self.TOP + 300
            k = sm(seg(t, WIN + 2.6, WIN + 5.2))
            z = lerp(1.0, 0.42, k)
            cy = lerp(cy, (self.TOP + GY) / 2 + 80, k)
            cx = lerp(DW / 2, 600, k)
        cv.cam = (cx, cy, z)
        sky = season_of(t) if DROP <= t < WIN else ("rain" if 9.0 <= t < DROP else "city")
        cv.sky(sky)
        cv.far(FAR_OF.get(sky, "city"), GY)
        cv.ground(GY)
        self.draw_wall(cv, t)
        # толпа внизу
        if not self.quit or t >= WIN:
            for i, (x, ph, sc) in enumerate(self.crowd):
                if t < WIN:
                    pose = p_point(t * 0.7 + ph) if i % 2 else p_laugh(t * 0.6 + ph)
                else:
                    pose = P_LOOKUP
                figure(cv, x, GY, pose, GREY, sc, 1)
        # уходящие попутчики
        for i, q in enumerate(self.quit):
            tq = 4.4 + i * 2.2
            if t < tq + 2.6:
                hq = lerp(GY - 124, GY - 124 - 300 - 150 * i, sm(seg(t, 0.2, 3.0)))
                if t < tq:
                    figure(cv, self.wx0 - 40 - 30 * (i + 1), hq, p_climb(t * 0.9 + i * 0.3), GREY, 0.92, 1, hip=True, label=q)
                else:
                    k = seg(t, tq, tq + 0.4)
                    yy = lerp(hq, GY - 124, k ** 2)
                    if k < 1:
                        figure(cv, self.wx0 - 40 - 30 * (i + 1), yy, P_SITG, GREY, 0.92, 1, hip=True, label=q)
                    else:
                        figure(cv, self.wx0 - 70 - 30 * i - (t - tq - 0.4) * 160, GY, p_walk(t), GREY, 0.92, -1,
                               alpha=1 - seg(t, tq + 1.6, tq + 2.6), label=q)
        # герой
        hl = self.hero_label(t)
        hx = self.wx0 - 40
        if t < WIN - 0.6:
            if t < 3.1 and not self.quit:
                k = seg(t, 0.2, 2.2)
                figure(cv, lerp(330, hx, k), GY, mix(p_walk(t * 1.2), P_LOOKUP, sm(seg(t, 2.2, 2.8))), HERO, 1.0, 1, True,
                       label=hl)
            else:
                falling = (not self.quit) and ((5.0 <= t < 6.8) or (8.6 <= t < 10.3))
                sitting = (not self.quit) and (10.3 <= t < DROP)
                if falling:
                    t0 = 5.0 if t < 6.8 else 8.6
                    if t < t0 + 0.3:
                        figure(cv, hx, hy, P_SITG, HERO, 1.0, 1, True, hip=True, label=hl)
                    else:
                        k = seg(t, t0 + 0.3, t0 + 0.6) * (1 - seg(t, t0 + 1.3, t0 + 1.8))
                        figure(cv, hx - 30, GY, p_stand(), HERO, 1.0, -1, True, rot=-82 * k, label=hl)
                elif sitting:
                    figure(cv, hx - 40, GY, mix(P_SITG, p_stand(), sm(seg(t, 12.0, DROP))), HERO, 1.0, 1, True, label=hl)
                elif self.quit or t >= DROP or hy < GY - 130:
                    spd = 0.8 if t < DROP else 2.2
                    figure(cv, hx, hy, p_climb(t * spd), HERO, 1.0, 1, True, hip=True, label=hl)
                else:
                    figure(cv, hx, GY, P_LOOKUP, HERO, 1.0, 1, True, label=hl)
        else:
            k = sm(seg(t, WIN - 0.6, WIN + 0.2))
            if k < 1:
                figure(cv, lerp(hx, 720, k), lerp(self.TOP + 20, self.TOP - 124, k), mix(p_climb(0.25), p_stand(), k),
                       HERO, 1.0, 1, True, hip=True, label=hl)
            else:
                if self.reach and t > WIN + 4.0:
                    pose = mix(P_VICTORY, P_REACH, sm(seg(t, WIN + 4.0, WIN + 4.8)))
                    figure(cv, lerp(720, 690, seg(t, WIN + 4, WIN + 4.8)), self.TOP, pose, HERO, 1.0, -1, True, label=hl)
                    yy = lerp(self.TOP + 420, self.TOP + 190, sm(seg(t, WIN + 4.2, WIN + 7.5)))
                    figure(cv, self.wx0 - 40, yy, p_climb(t * 0.8), GREY, 0.92, 1, hip=True)
                else:
                    figure(cv, 720, self.TOP, mix(p_stand(), P_VICTORY, sm(seg(t, WIN + 1.6, WIN + 2.2))), HERO, 1.0, 1,
                           True, label=hl)
            flag(cv, 900, self.TOP, t, 180, sm(seg(t, WIN + 0.9, WIN + 1.6)))
        cv.reflect(GY)
        if 9.0 <= t < DROP:
            rain(cv, t, sm(seg(t, 9.0, 9.6)))
        elif DROP <= t < WIN:
            season_fx(cv, season_of(t), t)


# ================================================================ 4. Весы
class Scales(Base):
    SKY = "void"

    def setup(self):
        self.pv = (540, 560)
        self.arm, self.strl = 360, 250
        self.sl = self.sp.get("side_l", "WORDS")
        self.sr = self.sp.get("side_r", "ACTIONS")
        self.stones = list(self.sp.get("stones") or ["WORDS"])[:4]
        self.gold = self.sp.get("gold", "ACTION")
        r = self.r
        n = 7
        self.st = []
        for i in range(n):
            ta = 0.6 + i * 0.6 if i < 3 else 3.6 + (i - 3) * 1.4
            big = len(self.stones) == 1 and i == 0
            w = (150 if big else r.uniform(50, 78))
            pts = [(math.cos(a) * w * r.uniform(0.75, 1.0), math.sin(a) * w * 0.62 * r.uniform(0.75, 1.0))
                   for a in np.linspace(0, 2 * math.pi, 9)[:-1]]
            lab = self.stones[i] if i < len(self.stones) else None
            ox = (-70 + (i % 3) * 70 + r.uniform(-10, 10)) if not big else 0
            oy = -26 - (i // 3) * 48 - (40 if big else 0)
            self.st.append(dict(t=ta, pts=pts, lab=lab, ox=ox, oy=oy, big=big, fall=r.uniform(0, 0.8)))
            if big:
                break
        self.ev += [(s["t"] + 0.35, "thud") for s in self.st]
        self.gt = [6.1] + [DROP + 0.3 + k * BEAT for k in range(int((WIN - DROP - 0.6) / BEAT))]
        self.ev += [(x, "ding") for x in self.gt[:1]] + [(x, "tick") for x in self.gt[1::2]]
        self.ev += [(20.4, "thud")]
        spots = [(330, 1110), (330, 1030), (330, 1180)]
        self.wsched = self.sched(self.words, 6.6, 10.6, spots)
        self.asched = self.sched(self.after, 25.0, 29.4, [(330, 1110)])

    def theta(self, t):
        a = -16 * sm(seg(t, 0.4, 2.4))
        if t >= DROP:
            k = seg(t, DROP + 0.6, 20.4)
            a = lerp(-16, 17, sm(k))
            if t > 20.4:
                a = 17 + 3 * math.sin((t - 20.4) * 9) * math.exp(-(t - 20.4) * 3)
        return a

    def cval(self, t):
        if t < DROP:
            return None
        n = int(lerp(1, 365, seg(t, DROP, WIN)))
        return "DAY", "%d" % n

    def frame(self, cv, t):
        cv.sky("void")
        cv.ground(GY, (12, 10, 8))
        th = math.radians(self.theta(t))
        px_, py_ = self.pv
        ca, sa = math.cos(th), math.sin(th)
        L = (px_ - self.arm * ca, py_ - self.arm * sa)
        R = (px_ + self.arm * ca, py_ + self.arm * sa)
        gc = (150, 120, 76)
        cv.line((px_, py_), (px_, GY), gc, 8)
        cv.poly([(px_ - 70, GY), (px_ + 70, GY), (px_ + 20, GY - 30), (px_ - 20, GY - 30)], gc)
        cv.line((px_, py_ - 60), (px_, py_), gc, 5)
        cv.line(L, R, gc, 9, glow=True)
        cv.circle((px_, py_), 12, GOLD, -1, True)
        cv.text(250, 380, [(self.sl, LABC)], 22, "bold", 0.3)
        cv.text(830, 380, [(self.sr, LABC)], 22, "bold", 0.3)
        pans = {}
        for name, E in (("l", L), ("r", R)):
            c = (E[0], E[1] + self.strl)
            pans[name] = c
            for dx in (-115, 0, 115):
                cv.line(E, (c[0] + dx, c[1]), (120, 100, 70), 2)
            cv.ellipse(c, 118, 34, 0, 0, 180, gc, -1, True)
        # камни
        tilt_off = self.theta(t) > 6
        for i, s_ in enumerate(self.st):
            if t < s_["t"]:
                continue
            c = pans["l"]
            k = seg(t, s_["t"], s_["t"] + 0.35)
            x = c[0] + s_["ox"]
            y = c[1] + s_["oy"] - (1 - k ** 2) * 500
            if tilt_off:
                tf = 18.0 + s_["fall"]
                dt = max(0.0, t - tf)
                x -= 160 * dt
                y = min(GY - 30, y + 0.5 * 1800 * dt * dt)
            pts = [(x + u, y + v) for u, v in s_["pts"]]
            cv.poly(pts, (84, 78, 72))
            cv.poly_line(pts, (110, 104, 96), 2, closed=True)
            if s_["lab"]:
                cv.text(x, y, [(s_["lab"], (196, 188, 176))], 15 if not s_["big"] else 22, "bold", 0.12)
        # золото
        c = pans["r"]
        ng = sum(1 for x in self.gt if t >= x)
        for i in range(ng):
            k = seg(t, self.gt[i], self.gt[i] + 0.25)
            row, col = divmod(i, 7)
            x = c[0] - 66 + col * 22 + (row % 2) * 11
            y = c[1] - 10 - row * 13 - (1 - k) * 160
            cv.ellipse((x, y), 13, 8, 0, 0, 360, GOLDB, -1, True)
        if ng:
            cv.text(c[0], c[1] - 70 - (ng // 7) * 13, [(self.gold, GOLDB)], 17, "bold", 0.16, glow=True)
        # серый носильщик
        gx = 140
        if t < 9.5:
            ph = (t * 0.9) % 1.0
            figure(cv, gx, GY, p_place(ph) if t < 8 else p_laugh(t * 0.6), GREY, 0.95, 1)
        elif t < WIN:
            figure(cv, gx, GY, p_laugh(t * 0.6) if t < DROP else P_WATCH, GREY, 0.95, 1)
        else:
            figure(cv, gx, GY, mix(P_WATCH, P_KNEEL_DOWN, sm(seg(t, WIN + 1, WIN + 2))), GREY, 0.95, 1)
        # герой
        hl = self.hero_label(t)
        if t < 4.0:
            pass
        elif t < 5.6:
            figure(cv, lerp(1160, 930, sm(seg(t, 4.0, 5.6))), GY, p_walk(t * 1.2), HERO, 1.0, -1, True, label=hl)
        elif t < 9.6:
            ph = seg(t, 5.6, 6.6)
            figure(cv, 930, GY, p_place(ph) if ph < 1 else p_stand(t * 0.3), HERO, 1.0, -1, True, label=hl)
        elif t < DROP:
            figure(cv, 930, GY, mix(P_KNEEL_DOWN, p_stand(), sm(seg(t, 12.0, DROP))) if t > 10.0 else P_KNEEL_DOWN,
                   HERO, 1.0, -1, True, label=hl)
        elif t < WIN:
            figure(cv, 930, GY, p_place(((t - DROP) / BEAT) % 1.0), HERO, 1.0, -1, True, label=hl)
        else:
            figure(cv, 930, GY, mix(p_stand(), P_VICTORY, sm(seg(t, WIN + 0.3, WIN + 0.9))), HERO, 1.0, -1, True, label=hl)
        cv.reflect(GY, 0.18)


# ================================================================ 5. Цепи
class Chains(Base):
    def setup(self):
        self.wts = list(self.sp.get("weights") or ["PAST"])[:4]
        self.goal = self.sp.get("goal", "")
        n = len(self.wts)
        self.wx = [70 + i * (360 / max(1, n - 1)) if n > 1 else 220 for i in range(n)]
        self.snap = [DROP + 0.45 + i * 2 * BEAT for i in range(n)]
        self.ev += [(x, "chain") for x in self.snap] + [(7.0, "thud"), (WIN, "whoosh")]
        spots = [(x, GY - 260 - 60 * (i % 2)) for i, x in enumerate(self.wx)]
        self.wsched = self.sched(self.words, 3.6, 10.6, spots)
        self.run_t = self.snap[-1] + 0.5

    def hx(self, t):
        if t < 7.0:
            return 560 + 28 * math.sin(t * 1.4) + 30 * seg(t, 0, 2)
        if t < self.run_t:
            return 545
        return 545 + (t - self.run_t) * 520

    def frame(self, cv, t):
        if t >= WIN:
            return summit(cv, t, WIN, self.hero_label(t))
        cx = DW / 2
        hx = self.hx(t)
        if t >= self.run_t:
            cx = max(DW / 2, hx - 60)
        cv.cam = (cx, DH / 2, 1.0)
        sky = "night" if t < DROP else ("dawn" if t > self.run_t + 1.5 else "night")
        cv.sky(sky)
        cv.far("mount", GY, scroll=(cx - DW / 2) * 0.6)
        # цель: свет на дальней вершине
        gx, gy = DW / 2 + 330 + (cx - DW / 2) * 0.82, GY - 520
        cv.glow_only(lambda: cv.circle((gx, gy), 70, (120, 90, 50)))
        cv.circle((gx, gy), 14, GOLDB, -1, True)
        if self.goal:
            cv.text(gx, gy - 70, [(self.goal, GOLDB)], 20, "bold", 0.3, glow=True)
        cv.ground(GY, scroll=cx - DW / 2)
        # гири и цепи
        pose_r = None
        hl = self.hero_label(t)
        if t < 7.0:
            pose = p_push(t * 0.55)
        elif t < DROP - 0.3:
            pose = mix(p_push(0.2), P_KNEEL_DOWN, sm(seg(t, 7.0, 7.5)))
            pose["lean"] += 4 * math.sin(t * 2.6)          # тяжёлое дыхание
            pose["ht"] += 5 * math.sin(t * 2.6 + 0.6)
        elif t < self.run_t:
            pose = mix(P_KNEEL_DOWN, mix(p_stand(), p_push(t * 0.5), 0.6), sm(seg(t, DROP - 0.3, DROP + 0.4)))
        else:
            pose = p_run((t - self.run_t) * 2.2)
        J = joints(hx, GY, pose, 1.0, 1)
        anchor = J["hip"]
        for i, (x, w) in enumerate(zip(self.wx, self.wts)):
            snapped = t >= self.snap[i]
            fl = 1.0 if snapped else 0.0
            col = lc((90, 32, 28), (40, 37, 34), seg(t, self.snap[i], self.snap[i] + 0.8)) if snapped else (46, 42, 38)
            cv.rect(x - 50, GY - 80, x + 50, GY, col)
            cv.rect(x - 50, GY - 80, x + 50, GY, (86, 78, 70), th=2)
            fs = 16 if len(w) < 7 else 13 if len(w) < 10 else 10
            cv.text(x, GY - 40, [(w, (196, 188, 176) if not snapped else (120, 112, 104))], fs, "bold", 0.08)
            a = (x + 30, GY - 80)
            if not snapped:
                sag = 26 + 18 * math.sin(t * 2 + i)
                pts = [(lerp(a[0], anchor[0], u), lerp(a[1], anchor[1], u) + sag * math.sin(math.pi * u)) for u in
                       np.linspace(0, 1, 26)]
                for j, p in enumerate(pts):
                    cv.ellipse(p, 9, 5, 90 * (j % 2), 0, 360, (124, 116, 106), 2)
            else:
                dt = t - self.snap[i]
                mid = (lerp(a[0], anchor[0], 0.5), lerp(a[1], anchor[1], 0.5))
                end = (mid[0] - 40 * min(dt, 0.5), min(GY - 6, mid[1] + 0.5 * 2200 * dt * dt))
                pts = [(lerp(a[0], end[0], u), lerp(a[1], end[1], u) + 20 * math.sin(math.pi * u)) for u in
                       np.linspace(0, 1, 13)]
                for j, p in enumerate(pts):
                    cv.ellipse(p, 9, 5, 90 * (j % 2), 0, 360, (100, 94, 86), 2)
                burst(cv, mid[0], mid[1], dt, 26, 7 + i, 520, 900, 0.8)
        figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=hl)
        cv.reflect(GY, 0.18)
        if 8.4 <= t < DROP:
            rain(cv, t, sm(seg(t, 8.4, 9.0)))


# ================================================================ 6. Две дороги
class Paths(Base):
    def setup(self):
        self.sl = self.sp.get("sign_l", "EASY")
        self.sr = self.sp.get("sign_r", "HARD")
        r = self.r
        self.crowd = [(300 + i * 72, r.random(), r.uniform(0.85, 0.95)) for i in range(4)]
        self.wsched = self.sched(self.words, 3.4, 10.4, [(260, GY - 440), (200, GY - 560), (300, GY - 320)])
        self.ev += [(DROP + 0.1, "crash"), (WIN, "whoosh")]

    def stair_y(self, x):
        if x < 620:
            return GY
        return GY - (x - 620) / 46.0 * 34.0

    def hero_x(self, t):
        if t < 2.0:
            return lerp(700, 560, seg(t, 0.0, 2.0))
        if t < 9.6:
            return lerp(560, 820, sm(seg(t, 2.2, 9.6)))
        if t < DROP:
            return 820
        return 820 + (t - DROP) * 125

    def frame(self, cv, t):
        if t >= WIN:
            return summit(cv, t, WIN, self.hero_label(t))
        hx = self.hero_x(t)
        hy = self.stair_y(hx)
        cx, cy = DW / 2, 960.0
        if t >= DROP:
            cx = max(DW / 2, hx - 120)
            cy = min(960.0, hy - 20 + 60)
        cv.cam = (cx, cy, 1.0)
        sky = season_of(t) if t >= DROP else "city"
        cv.sky(sky)
        cv.far(FAR_OF.get(sky, "city"), GY, scroll=cx - DW / 2)
        cv.ground(GY, streaks=False)
        # лёгкая дорога налево: тёплый свет, потом обрыв
        if t < DROP:
            cv.glow_only(lambda: cv.poly([(-200, GY), (520, GY), (520, GY + 30), (-200, GY + 30)], (40, 30, 18)))
            fog = seg(t, PAUSE - 1.0, DROP)
            if fog > 0:
                cv.glow_only(lambda: cv.ellipse((60, GY - 60), 260, 160, 0, 0, 360, dim((70, 66, 62), fog)))
        else:
            dt = t - DROP
            R = rnd_arr(41, 10)
            for i in range(10):
                x0 = -200 + i * 70
                y = GY + 0.5 * 1600 * max(0, dt - R[i, 0] * 0.4) ** 2
                if y < GY + 900:
                    cv.rect(x0, y, x0 + 66, y + 30, (30, 25, 20))
            cv.rect(-400, GY, 470, DH + 400, (4, 4, 4))
            dust(cv, 150, GY, dt, 18, 9, 300, 2.0)
        # указатель
        cv.line((540, GY), (540, GY - 290), (80, 64, 46), 9)
        cv.poly([(540, GY - 270), (300, GY - 270), (270, GY - 245), (300, GY - 220), (540, GY - 220)], (66, 52, 38))
        cv.text(410, GY - 245, [(self.sl, (210, 200, 186))], 18, "bold", 0.16)
        cv.poly([(540, GY - 205), (780, GY - 205), (810, GY - 180), (780, GY - 155), (540, GY - 155)], (66, 52, 38))
        cv.text(670, GY - 180, [(self.sr, GOLDB)], 18, "bold", 0.16, glow=True)
        # лестница
        x = 620
        pts = [(600, GY)]
        y = GY
        while x < cx + 900:
            pts += [(x, y), (x, y - 34)]
            y -= 34
            x += 46
        cv.poly_line(pts, (120, 104, 80), 4)
        cv.poly(pts + [(x, GY + 600), (600, GY + 600)], (22, 19, 16))
        cv.poly_line(pts, (120, 104, 80), 4)
        # толпа уходит налево
        if t < DROP:
            for i, (x0, ph, sc) in enumerate(self.crowd):
                xx = x0 - (t - 0.6) * 42 if t > 0.6 else x0
                look = (int(t * 0.8 + i) % 3 == 0) and t > 3
                pose = p_point(t * 0.6 + ph) if look else p_walk(t * 1.0 + ph)
                al = 1 - sm(seg(xx, 220, 40)) * 0 - seg(t, PAUSE - 0.6, DROP)
                figure(cv, xx, GY, pose, GREY, sc, 1 if look else -1, alpha=clamp(al))
        # герой
        hl = self.hero_label(t)
        if t < 2.2:
            pose, face = p_walk(t * 1.1), -1
        elif t < 9.6:
            pose, face = p_walk(t * 0.7, 18), 1
            pose["lean"] = 14
        elif t < DROP:
            pose, face = mix(P_SITG, p_stand(), sm(seg(t, 12.0, DROP))), 1
        else:
            pose, face = p_walk((t - DROP) / (2 * BEAT), 26), 1
            pose["lean"] = 16
        figure(cv, hx, hy, pose, HERO, 1.0, face, True, label=hl)
        if t < DROP:
            cv.reflect(GY, 0.16)
        if t >= DROP:
            season_fx(cv, sky, t)


# ================================================================ 7. Удары
class Hits(Base):
    def setup(self):
        r = self.r
        self.obj = self.sp.get("obj", "")
        self.tool = self.sp.get("tool", "hammer")
        self.rc = (720, GY - 330)
        pts = []
        for i in range(16):
            a = math.pi + i / 15 * math.pi
            rad = r.uniform(0.85, 1.0)
            pts.append((self.rc[0] + math.cos(a) * 300 * rad, self.rc[1] + 330 + math.sin(a) * 640 * rad))
        self.rock = [(self.rc[0] - 300, GY)] + pts[1:-1] + [(self.rc[0] + 300, GY)]
        self.imp = (self.rc[0] - 255, GY - 250)
        # трещины: ветвящиеся отрезки от точки удара
        segs = []
        stack = [(self.imp[0], self.imp[1], 0.0, 0, 120.0)]
        while stack and len(segs) < 90:
            x, y, ang, d, ln = stack.pop(0)
            for _ in range(2 if d < 4 else 1):
                a2 = ang + r.uniform(-0.8, 0.8)
                x2, y2 = x + math.cos(a2) * ln, y + math.sin(a2) * ln * 0.9
                segs.append((x, y, x2, y2, d))
                if d < 6:
                    stack.append((x2, y2, a2, d + 1, ln * 0.82))
        self.cracks = sorted(segs, key=lambda s_: s_[4])
        self.hit_t = [0.6 + k * 1.1 for k in range(8)] + [DROP + 0.1 + k * BEAT for k in range(int((WIN - DROP - 0.2) / BEAT))]
        self.ev += [(x + 0.68 * (1.1 if x < DROP else BEAT), "hit") for x in self.hit_t] + [(WIN, "crash")]
        spots = [(200, GY - 480), (150, GY - 600), (250, GY - 380)]
        self.wsched = self.sched(self.words, 3.4, 9.6, spots)
        self.asched = self.sched(self.after, 25.0, 29.4, [(250, GY - 480)])

    def cprog(self, t):
        if t < DROP:
            return 0.08 * seg(t, 0.6, 9.4)
        return lerp(0.08, 1.0, seg(t, DROP, WIN) ** 1.6)

    def phase(self, t):
        for x in reversed(self.hit_t):
            if t >= x:
                per = 1.1 if x < DROP else BEAT
                if t < x + per:
                    return (t - x) / per, x
                break
        return None, None

    def frame(self, cv, t):
        win = t >= WIN
        sky = "dawn" if win and t > WIN + 0.2 else (season_of(t) if DROP <= t < WIN else ("rain" if 7.0 <= t < DROP else "city"))
        cv.sky(sky)
        cv.far(FAR_OF.get(sky, "city"), GY)
        cv.ground(GY)
        ph, tx = self.phase(t)
        shake = 0.0
        if ph is not None and ph > 0.68:
            shake = 6 * math.exp(-(ph - 0.68) * 20) * math.sin(t * 90)
        if not win:
            pts = [(x + shake, y) for x, y in self.rock]
            cv.poly(pts, (50, 46, 42))
            cv.poly_line(pts, (82, 76, 68), 3)
            if self.obj:
                cv.text(self.rc[0] + 20 + shake, self.rc[1], [(self.obj, (176, 166, 154))], 30, "bold", 0.2)
            frac = 0.03 * seg(t, 1, 9) if t < DROP else lerp(0.05, 1.0, seg(t, DROP, WIN - 0.3) ** 1.1)
            n = int(len(self.cracks) * frac)
            for x1, y1, x2, y2, d in self.cracks[:n]:
                g = t >= DROP
                cv.line((x1 + shake, y1), (x2 + shake, y2), GOLDB if g else (24, 22, 20), max(2, 6 - d), glow=g)
        else:
            dt = t - WIN
            cv.glow_only(lambda: cv.circle(self.rc, 300 * eo(seg(dt, 0, 1.2)), (64, 48, 28)))
            R = rnd_arr(51, 26)
            for i in range(26):
                ax = self.rc[0] + (R[i, 0] - 0.5) * 560
                ay = self.rc[1] + (R[i, 1] - 0.4) * 560
                vx = (ax - self.imp[0]) * 1.6 + (R[i, 2] - 0.5) * 300
                vy = -400 * R[i, 3]
                x = ax + vx * dt
                y = min(GY - 10, ay + vy * dt + 0.5 * 1700 * dt * dt)
                s_ = 26 + 50 * R[i, 2]
                a = 1 - seg(dt, 1.2, 2.2)
                if a > 0:
                    ang = dt * 4 * (R[i, 0] - 0.5)
                    pts = [(x + math.cos(ang + k * 2.1) * s_, y + math.sin(ang + k * 2.1) * s_ * 0.8) for k in range(3)]
                    cv.poly(pts, dim((60, 55, 50), a))
            dust(cv, self.rc[0], GY - 40, dt, 22, 3, 420, 2.2)
            burst(cv, self.imp[0], self.imp[1], dt, 40, 9, 700, 600, 1.2)
        # толпа
        if t < 10.0:
            for i in range(3):
                figure(cv, 60 + i * 80, GY, p_laugh(t * 0.6 + i * 0.3) if i % 2 else p_point(t * 0.7 + i), GREY, 0.9, 1,
                       alpha=1 - seg(t, 9.2, 10.0))
        # герой
        hl = self.hero_label(t)
        hx = 330
        if win:
            k = seg(t, WIN + 1.0, WIN + 4.0)
            pose = p_walk(t) if k < 1 else mix(p_stand(), P_VICTORY, sm(seg(t, WIN + 4.0, WIN + 4.6)))
            figure(cv, lerp(hx, 700, sm(k)), GY, pose, HERO, 1.0, 1, True, label=hl)
        elif 9.4 <= t < DROP:
            figure(cv, hx, GY, mix(P_KNEEL_DOWN, p_stand(), sm(seg(t, 12.0, DROP))), HERO, 1.0, 1, True, label=hl)
        else:
            pose = p_swing(ph) if ph is not None else p_stand(t * 0.3)
            J = figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=hl)
            hxx, hyy = J["hL"]
            ex, ey = J["eL"]
            ang = math.atan2(hyy - ey, hxx - ex)
            tip = (hxx + math.cos(ang) * 120, hyy + math.sin(ang) * 120)
            cv.line((hxx, hyy), tip, (150, 120, 90), 7)
            nx, ny = -math.sin(ang), math.cos(ang)
            if self.tool == "pickaxe":
                cv.poly_line([(tip[0] - nx * 50 - math.cos(ang) * 14, tip[1] - ny * 50 - math.sin(ang) * 14), tip,
                              (tip[0] + nx * 50 - math.cos(ang) * 14, tip[1] + ny * 50 - math.sin(ang) * 14)],
                             (180, 176, 168), 8)
            else:
                cv.line((tip[0] - nx * 26, tip[1] - ny * 26), (tip[0] + nx * 26, tip[1] + ny * 26), (176, 170, 160), 20)
            if ph is not None and 0.68 <= ph:
                per = 1.1 if tx < DROP else BEAT
                burst(cv, self.imp[0] + 10, self.imp[1], (ph - 0.68) * per, 14, int(tx * 10) % 50, 380, 900, 0.45)
        cv.reflect(GY)
        if 7.0 <= t < DROP:
            rain(cv, t, sm(seg(t, 7.0, 7.8)))
        elif DROP <= t < WIN:
            season_fx(cv, season_of(t), t)


# ================================================================ 8. Росток
class Seed(Base):
    def setup(self):
        r = self.r
        self.seed_lab = self.sp.get("seed", "SEED")
        self.quick = self.sp.get("quick", "QUICK WINS")
        self.shelter = bool(self.sp.get("shelter"))
        self.tx = 620
        br = []

        def grow(x, y, ang, ln, d, t0):
            x2, y2 = x + math.cos(ang) * ln, y + math.sin(ang) * ln
            br.append((x, y, x2, y2, d, t0))
            if d < 7:
                for s_ in (-1, 1):
                    grow(x2, y2, ang + s_ * r.uniform(0.25, 0.6), ln * r.uniform(0.68, 0.8), d + 1, t0 + 0.1)
        grow(self.tx, GY, -math.pi / 2, 300, 0, 0.0)
        self.br = br
        self.leaf = [(b[2], b[3]) for b in br if b[4] >= 6]
        self.ev += [(DROP + 0.1, "grow"), (1.2, "tick")]
        self.wsched = self.sched(self.words, 3.6, 10.4, [(230, GY - 420), (330, GY - 540), (180, GY - 330)])
        self.asched = self.sched(self.after, 24.6, 29.4, [(250, GY - 500)])

    def cprog(self, t):
        if t < DROP:
            return (self.cnt[2] - self.cnt[1] - 1) / max(1.0, self.cnt[2] - self.cnt[1]) * sm(seg(t, 1.0, 10.5))
        return lerp((self.cnt[2] - self.cnt[1] - 1) / max(1.0, self.cnt[2] - self.cnt[1]), 1.0, seg(t, DROP, 18))

    def season(self, t):
        if t < 4.5:
            return "city"
        if t < 7.0:
            return "autumn"
        if t < DROP:
            return "snow"
        if t < WIN:
            return "dawn" if t > 18 else "night"
        return "dawn"

    def frame(self, cv, t):
        g = sm(seg(t, DROP, 19.5))
        z = lerp(1.0, 0.58, sm(seg(t, DROP + 1.0, 19.0)))
        cy = lerp(960.0, GY - 560, sm(seg(t, DROP + 1.0, 19.0)))
        cv.cam = (lerp(DW / 2, self.tx - 40, sm(seg(t, DROP + 1, 19))), cy, z)
        sk = self.season(t)
        cv.sky(sk)
        cv.far(FAR_OF.get(sk, "city"), GY)
        cv.ground(GY, (16, 13, 10) if sk != "snow" else (52, 52, 54), streaks=False)
        cv.ellipse((self.tx, GY), 90, 22, 0, 180, 360, (40, 30, 22))
        # клумба соседей
        wither = sm(seg(t, DROP + 1.0, DROP + 4.0))
        for i in range(7):
            fx = 150 + i * 30
            hgt = 90 * sm(seg(t, 0.4 + i * 0.1, 2.2 + i * 0.1)) * (1 - 0.5 * wither)
            if hgt > 2:
                bend = wither * 50
                top = (fx + bend, GY - hgt + bend * 0.3)
                cv.line((fx, GY), top, lc((70, 110, 60), (60, 56, 50), wither), 4)
                cv.circle(top, 13, lc((210, 130, 120), (70, 66, 60), wither), -1)
        if t < DROP + 3:
            cv.text(240, GY - 330, [(self.quick, (170, 150, 140))], 16, "reg", 0.3, alpha=1 - seg(t, DROP, DROP + 3))
        # дерево
        if g > 0:
            for x1, y1, x2, y2, d, t0 in self.br:
                k = clamp((g - d / 8.0) * 8.0 / 1.0)
                if k <= 0:
                    continue
                xe, ye = lerp(x1, x2, k), lerp(y1, y2, k)
                cv.line((x1, y1), (xe, ye), lc((90, 70, 50), GOLD, 0.25 * (d / 7)), max(2, 26 - d * 3.4), glow=(g > 0.9))
            lk = sm(seg(g, 0.82, 1.0))
            if lk > 0:
                for i, (lx, ly) in enumerate(self.leaf):
                    cv.circle((lx, ly), 14 * lk, GOLDB if i % 3 else GOLD, -1, True)
            if t > 19.0:
                R = rnd_arr(61, 24)
                for i in range(24):
                    lx, ly = self.leaf[int(R[i, 0] * len(self.leaf))]
                    dt = (t - 19.0 + R[i, 1] * 6) % 6
                    cv.circle((lx + math.sin(dt * 2 + i) * 30, ly + dt * 120), 6, GOLD, -1, True)
        elif t >= 0.5:
            cv.text(self.tx, GY - 60, [(self.seed_lab, (150, 140, 128))], 16, "reg", 0.3, alpha=1 - seg(t, 3.0, 4.0))
        # соседи
        for i, x in enumerate((110, 290)):
            if self.shelter and t > WIN + 1.0:
                k = sm(seg(t, WIN + 1.0, WIN + 3.5))
                xx = lerp(x, self.tx - 260 + i * 520 - (90 if i else 0), k)
                pose = p_walk(t) if k < 1 else P_SITG
                figure(cv, xx, GY, pose, GREY, 0.92, 1 if i == 0 else -1)
            else:
                pose = (p_laugh(t * 0.6 + i) if i else p_point(t * 0.7)) if t < DROP else (P_LOOKUP if t > DROP + 2 else P_WATCH)
                figure(cv, x, GY, pose, GREY, 0.92, 1)
        # герой
        hl = self.hero_label(t)
        hx = self.tx - 130
        if t < 2.2:
            pose = p_place(seg(t, 0.6, 1.8))
        elif t < 9.8:
            pose = P_KNEEL
        elif t < DROP:
            pose = mix(P_KNEEL_DOWN, p_stand(), sm(seg(t, 12.0, DROP)))
        elif t < WIN + 0.5:
            pose = P_LOOKUP
        else:
            pose = mix(P_LOOKUP, P_VICTORY, sm(seg(t, WIN + 0.5, WIN + 1.2)))
        J = figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=hl)
        if 2.2 <= t < 9.8 and int((t - 2.2) / 2.0) % 1 == 0:
            hxx, hyy = J["hL"]
            cv.rect(hxx - 4, hyy - 22, hxx + 34, hyy + 10, (120, 110, 96))
            cv.line((hxx + 34, hyy - 14), (hxx + 70, hyy - 34), (120, 110, 96), 5)
            for k in range(5):
                yy = hyy - 34 + ((t * 300 + k * 30) % 150)
                cv.line((hxx + 70 + k * 2, yy), (hxx + 70 + k * 2, yy + 10), (120, 140, 170), 2)
        if sk == "snow":
            snow(cv, t, 1.0)
        elif sk == "autumn":
            leaves(cv, t, 1.0)


# ================================================================ 9. Тень
class Shadow(Base):
    def setup(self):
        self.obj = self.sp.get("obj", "FEAR")
        self.rev = self.sp.get("reveal", "")
        self.tiny = (800, GY)
        self.steps = [DROP + 0.2 + k * 2 * BEAT for k in range(10)]
        self.ev += [(x, "step") for x in self.steps] + [(20.4, "ding")]
        spots = [(560, GY - 900), (700, GY - 760), (480, GY - 1040)]
        self.wsched = self.sched(self.words, 3.4, 10.4, spots)

    def k(self, t):
        if t < DROP:
            return 0.0
        n = sum(1 for x in self.steps if t >= x)
        frac = 0.0
        for x in self.steps:
            if x <= t < x + 0.3:
                frac = sm((t - x) / 0.3)
                n -= 1
        return clamp((n + frac) / len(self.steps))

    def hx(self, t):
        if t < DROP:
            return 300 - 110 * sm(seg(t, 4.0, 9.0))
        return lerp(190, 690, self.k(t)) if t < WIN + 1.0 else lerp(690, 1000, sm(seg(t, WIN + 1.8, WIN + 6.0)))

    def frame(self, cv, t):
        cv.sky_mix("void", "dawn", seg(t, WIN + 1, WIN + 4))
        # стена с тёплым светом лампы
        cv.rect(-50, -200, DW + 50, GY, dim((18, 15, 12), 1 - 0.6 * seg(t, WIN + 1, WIN + 4)))
        cv.glow_only(lambda: cv.circle((900, GY - 40), 420, (60, 44, 26)))
        cv.ground(GY, (12, 10, 8), streaks=False)
        cv.circle((905, GY - 22), 16, GOLDB, -1, True)
        cv.rect(890, GY - 8, 920, GY, (90, 80, 66))
        R = rnd_arr(71, 40)
        for i in range(40):          # пылинки в луче лампы
            px_ = 900 - (R[i, 0] * 760 + t * (8 + 14 * R[i, 1])) % 760
            py_ = GY - 40 - (R[i, 2] * 700 + t * (6 + 10 * R[i, 3])) % 700
            fade = clamp(1 - math.hypot(px_ - 900, py_ - GY) / 760)
            if fade > 0.05:
                cv.circle((px_ + 8 * math.sin(t * 0.7 + i), py_), 2.2 + 2 * R[i, 3], dim((200, 160, 110), fade), -1, True)
        k = self.k(t)
        grow = 1 + 0.12 * sm(seg(t, 3.0, 10.0))
        sc = lerp(2.6 * grow, 0.42, sm(k))
        a = 1 - seg(k, 0.9, 1.0)
        if a > 0:
            sway = math.sin(t * 1.3) * 6
            pose = P_(la=118 + sway, le=40, ra=-108 + sway, re=-30, lean=10 + 6 * math.sin(t * 0.9), ht=8, lt=10, rt=-10)
            sx = lerp(600, self.tiny[0], sm(k))
            col = dim((6, 5, 5), 1.0)
            J = figure(cv, sx, GY, pose, col, sc, -1, th=14, alpha=1.0)
            hx_, hy_ = J["hd"]
            for dx in (-0.3, 0.3):
                cv.circle((hx_ + dx * 25 * sc - 6 * sc, hy_ - 2 * sc), 3.2 * sc, dim(RED, a), -1, True)
            mx, my = J["sh"]
            hpx, hpy = J["hip"]
            cv.text((mx + hpx) / 2 + 70 * sc, (my + hpy) / 2, [(self.obj, dim((220, 74, 62), a))],
                    20 + 8 * sc, "bold", 0.28, glow=True)
        # маленькая фигурка
        ta = sm(seg(k, 0.85, 1.0))
        if ta > 0:
            figure(cv, self.tiny[0], GY, P_WATCH, GREY, 0.42, -1, alpha=ta)
            if self.rev:
                cv.text(self.tiny[0], GY - 150, [(self.rev, LABC)], 18, "reg", 0.3, alpha=ta)
        # герой
        hl = self.hero_label(t)
        hx = self.hx(t)
        if t < 3.0:
            pose = P_LOOKUP
        elif t < 9.4:
            pose = P_TREMBLE
            hx += math.sin(t * 40) * 2
        elif t < DROP:
            pose = mix(P_SITG, p_stand(), sm(seg(t, 12.0, DROP)))
        elif t < WIN + 1:
            st = any(x <= t < x + 0.5 for x in self.steps)
            pose = p_walk((t - DROP) / (2 * BEAT) * 0.5) if st else p_stand()
        elif t < WIN + 1.8:
            pose = P_(ht=30, lean=8)
        elif t < WIN + 6:
            pose = p_walk(t * 1.1)
        else:
            pose = P_VICTORY
        figure(cv, hx, GY, pose, HERO, 1.0, 1, True, label=hl)
        cv.reflect(GY, 0.14)


# ================================================================ 10. Яма
class Crowd(Base):
    YS = GY - 560

    def setup(self):
        self.pul = list(self.sp.get("pullers") or ["DOUBT"])[:3]
        self.reach = bool(self.sp.get("reach"))
        self.px = [330, 540, 750][-len(self.pul):]
        spots = [(x, GY - 470 - 50 * (i % 2)) for i, x in enumerate(self.px)]
        self.wsched = self.sched(self.words, 3.6, 10.4, spots)
        self.ev += [(5.2, "thud"), (8.2, "thud"), (19.6, "whoosh")]

    def hip(self, t):
        b = GY - 124
        if t < 3.2:
            return b
        if t < 5.0:
            return lerp(b, b - 200, sm(seg(t, 3.2, 5.0)))
        if t < 5.5:
            return lerp(b - 200, b, sm(seg(t, 5.0, 5.5)))
        if t < 6.2:
            return b
        if t < 8.0:
            return lerp(b, b - 260, sm(seg(t, 6.2, 8.0)))
        if t < 8.5:
            return lerp(b - 260, b, sm(seg(t, 8.0, 8.5)))
        if t < DROP:
            return b
        return lerp(b, self.YS + 30, sm(seg(t, DROP, 19.4)))

    def frame(self, cv, t):
        hy = self.hip(t)
        cy = 960.0
        if t >= DROP:
            cy = min(960.0, hy + 160)
        if t >= 19.4:
            cy = lerp(min(960.0, self.YS + 30 + 160), self.YS + 300, sm(seg(t, 19.4, 21)))
        cv.cam = (DW / 2, cy, 1.0)
        sk = "dawn" if t > 19.4 else "city"
        cv.sky_mix("city", "dawn", seg(t, 19.0, 21.0))
        cv.far("mount_warm" if t > 19.4 else "city", self.YS)
        # поверхность и стены ямы
        cv.rect(-60, self.YS, 200, DH + 600, (34, 27, 21))
        cv.rect(900, self.YS, DW + 60, DH + 600, (34, 27, 21))
        cv.line((-60, self.YS), (200, self.YS), (120, 96, 66), 4)
        cv.line((900, self.YS), (DW + 60, self.YS), (120, 96, 66), 4)
        cv.rect(200, self.YS, 900, GY, (9, 8, 7))
        cv.rect(200, GY, 900, DH + 600, (16, 13, 10))
        for i in range(10):
            yy = self.YS + 40 + i * 52
            cv.line((200, yy), (214, yy + 20), (24, 20, 16), 3)
            cv.line((900, yy + 18), (886, yy + 36), (24, 20, 16), 3)
        hl = self.hero_label(t)
        hx = 860
        grab = (3.6 <= t < 5.5) or (6.6 <= t < 8.5) or (DROP + 0.6 <= t < DROP + 1.6)
        for i, (x, lab) in enumerate(zip(self.px, self.pul)):
            near = i == len(self.px) - 1
            if grab and near:
                pose = P_(la=150, le=10, ra=140, re=14, lean=-8, ht=-20)
            else:
                pose = p_laugh(t * 0.6 + i * 0.3) if t < DROP else P_LOOKUP
            J = figure(cv, x, GY, pose, GREY, 0.95, 1, label=lab, lab_dy=34 * (i % 2))
            if grab and near:
                JH = joints(hx, hy, p_climb(t * 0.8), 1.0, 1, hip=True)
                if not (DROP <= t) or t < DROP + 1.2:
                    cv.line(J["hL"], JH["fR"], (140, 132, 122), 4)
        # герой
        if t < 3.2:
            figure(cv, hx, GY, P_LOOKUP, HERO, 1.0, 1, True, label=hl)
        elif 8.5 <= t < DROP:
            figure(cv, hx - 40, GY, mix(P_SITG, p_stand(), sm(seg(t, 12.0, DROP))), HERO, 1.0, 1, True, label=hl)
        elif t < 19.4:
            figure(cv, hx, hy, p_climb(t * (0.8 if t < DROP else 2.2)), HERO, 1.0, 1, True, hip=True, label=hl)
        else:
            k = sm(seg(t, 19.4, 20.2))
            if k < 1:
                figure(cv, lerp(hx, 960, k), lerp(self.YS + 30, self.YS - 124, k), mix(p_climb(0.2), p_stand(), k), HERO,
                       1.0, 1, True, hip=True, label=hl)
            elif self.reach and t > WIN + 2.0:
                figure(cv, 940, self.YS, mix(P_VICTORY, P_REACH, sm(seg(t, WIN + 2.0, WIN + 2.8))), HERO, 1.0, -1, True,
                       label=hl)
            else:
                figure(cv, 960, self.YS, mix(p_stand(), P_VICTORY, sm(seg(t, 20.4, 21.0))), HERO, 1.0, 1, True, label=hl)


# ================================================================ 11. Песочные часы
class Clock(Base):
    def setup(self):
        self.c = (700, GY - 420)
        self.h2, self.w2 = 300, 170
        self.reset = self.sp.get("reset", "DAY 1")
        self.wsched = self.sched(self.words, 2.8, 10.4, [(300, GY - 360), (220, GY - 470), (360, GY - 560)])
        self.ev += [(DROP + 0.1, "whoosh"), (DROP + 0.7, "thud"), (WIN, "whoosh")]

    def cval(self, t):
        if t < DROP:
            cap, a, b, fmt = self.cnt
            return cap, "%d" % round(lerp(a, b, sm(seg(t, 0.4, PAUSE))))
        if t < WIN:
            n = int(lerp(1, 365, seg(t, DROP + 0.8, WIN)))
            return "DAY", "%d" % max(1, n)
        return "DAY", "365"

    def outline(self, top=True):
        pts = []
        for i in range(13):
            k = i / 12
            hw = 12 + (self.w2 - 12) * math.sin(math.pi / 2 * (1 - k)) ** 0.7
            y = -self.h2 * (1 - k) if top else self.h2 * (1 - k)
            pts.append((hw, y))
        return pts

    def frame(self, cv, t):
        if t >= WIN:
            return summit(cv, t, WIN, self.hero_label(t))
        sk = season_of(t) if t >= DROP + 0.8 else "city"
        cv.sky(sk)
        run = t >= DROP + 0.8
        cv.far(FAR_OF.get(sk, "city"), GY, scroll=(t - DROP) * 600 if run else 0)
        cv.ground(GY, scroll=(t - DROP) * 900 if run else 0)
        # часы
        phi = math.pi * sm(seg(t, DROP, DROP + 0.6))
        cx_, cy_ = self.c
        ca, sa = math.cos(phi), math.sin(phi)

        def T(p):
            return cx_ + p[0] * ca - p[1] * sa, cy_ + p[0] * sa + p[1] * ca
        if t < DROP + 0.6:
            f = 1 - sm(seg(t, 0.2, PAUSE + 0.8))
        else:
            f = 1 - seg(t, DROP + 0.8, WIN + 6)
        # песок сверху
        top = self.outline(True)
        lvl = -self.h2 * 0.92 * f
        sand_t = [(-hw, y) for hw, y in top if y >= lvl] + [(hw, y) for hw, y in reversed(top) if y >= lvl]
        if f > 0.02 and len(sand_t) >= 3:
            cv.poly([T(p) for p in sand_t], (176, 136, 80), glow=False)
        # снизу горка
        bot = self.outline(False)
        hb = self.h2 * 0.8 * (1 - f)
        if hb > 4:
            pts = [(-self.w2 + 10, self.h2), (-self.w2 * 0.6, self.h2 - hb * 0.4), (0, self.h2 - hb),
                   (self.w2 * 0.6, self.h2 - hb * 0.4), (self.w2 - 10, self.h2)]
            cv.poly([T(p) for p in pts], (176, 136, 80))
        if 0.02 < f < 0.99 and seg(t, DROP, DROP + 0.6) in (0.0, 1.0):
            cv.line(T((0, -6)), T((0, self.h2 - hb)), (200, 160, 100), 3, glow=True)
        for side in (1, -1):
            cv.poly_line([T((side * hw, y)) for hw, y in top] + [T((side * hw, y)) for hw, y in reversed(bot)],
                         (150, 140, 128), 4)
        for y in (-self.h2 - 14, self.h2 + 14):
            pts = [(-self.w2 - 40, y - 14), (self.w2 + 40, y - 14), (self.w2 + 40, y + 14), (-self.w2 - 40, y + 14)]
            cv.poly([T(p) for p in pts], (120, 96, 62))
        for x in (-self.w2 - 30, self.w2 + 30):
            cv.line(T((x, -self.h2)), T((x, self.h2)), (100, 80, 54), 6)
        # герой
        hl = self.hero_label(t)
        grey = 0.55 * sm(seg(t, 2.0, PAUSE))
        col = lc(HERO, GREY2, grey) if t < DROP else HERO
        if t < PAUSE:
            cv.rect(250, GY - 52, 400, GY, (40, 34, 28))
            J = figure(cv, 300, GY - 46, P_SLOUCH, col, 1.0, 1, t >= DROP, label=hl)
            px_, py_ = J["hL"]
            cv.rect(px_ - 6, py_ - 30, px_ + 14, py_ + 4, (200, 214, 230), glow=True)
        elif t < DROP:
            cv.rect(250, GY - 52, 400, GY, (40, 34, 28))
            pose = mix(P_SLOUCH, P_(lt=98, lk=104, rt=90, rk=100, la=-10, le=10, ra=12, re=10, lean=0, ht=-28),
                       sm(seg(t, PAUSE, PAUSE + 0.6)))
            figure(cv, 300, GY - 46, pose, col, 1.0, 1, False, label=hl)
        elif t < DROP + 0.8:
            figure(cv, 470, GY, mix(p_stand(), p_push(0.2), sm(seg(t, DROP, DROP + 0.3))), HERO, 1.0, 1, True, label=hl)
            dt = t - DROP
            cv.rect(250 - dt * 500, GY - 300 + 0.5 * 2000 * dt * dt - 600 * dt, 270 - dt * 500,
                    GY - 270 + 0.5 * 2000 * dt * dt - 600 * dt, dim((200, 214, 230), 1 - seg(dt, 0.4, 0.8)))
        else:
            figure(cv, 360, GY, p_run((t - DROP) / (2 * BEAT)), HERO, 1.0, 1, True, label=hl)
        cv.reflect(GY, 0.18)
        if run:
            season_fx(cv, sk, t)


# ================================================================ 12. Свет
class Light(Base):
    PAUSE_DIM = 0.12

    def setup(self):
        self.fl = self.sp.get("flame", "")
        r = self.r
        self.wan = [(r.uniform(80, 1000), r.uniform(-1, 1) * 50, r.random(), r.uniform(0.72, 0.9)) for _ in range(5)]
        self.ring = [540 - 300, 540 + 300, 540 - 170, 540 + 170, 540 + 430]
        self.spk = [0.9, 2.1, 3.4, 4.6, 5.9, 7.1, 8.4, 9.4]
        self.light_t = [DROP + 2.0 + i * 0.9 for i in range(5)]
        self.ev += [(x, "spark") for x in self.spk] + [(DROP + 0.05, "ignite")] + [(x, "ignite_s") for x in self.light_t]
        self.wsched = self.sched(self.words, 3.2, 10.4, [(260, GY - 620), (800, GY - 560), (220, GY - 460), (840, GY - 700)])

    def wpos(self, i, t):
        x0, vx, ph, sc = self.wan[i]
        if t < DROP + 0.5:
            x = x0 + vx * t
            x = 80 + abs((x - 80) % 1840 - 920)
            face = 1 if math.sin(t * 0.2 + ph * 6) > 0 else -1
            return x, face, False
        xs = x0 + vx * (DROP + 0.5)
        xs = 80 + abs((xs - 80) % 1840 - 920)
        k = sm(seg(t, DROP + 0.5, self.light_t[i] - 0.1))
        x = lerp(xs, self.ring[i], k)
        face = 1 if self.ring[i] > xs else -1
        if k >= 1:
            face = 1 if self.ring[i] < 540 else -1
        return x, face, k < 1

    def frame(self, cv, t):
        win_k = seg(t, WIN, WIN + 5)
        cv.sky_mix("cave", "dawn", win_k * 0.85)
        cv.ground(GY, (10, 9, 8), streaks=False)
        # бродящие в темноте
        lights = []
        for i, (x0, vx, ph, sc) in enumerate(self.wan):
            x, face, walking = self.wpos(i, t)
            lit = t >= self.light_t[i]
            pose = p_walk(t * 0.6 + ph, 18) if walking or t < DROP else (P_FLAME if lit else P_WATCH)
            J = figure(cv, x, GY, pose, (120, 112, 104) if lit else (64, 60, 56), sc, face)
            if lit:
                hx_, hy_ = J["hL"]
                flame(cv, hx_, hy_ - 8, t, 0.6 * sc, sm(seg(t, self.light_t[i], self.light_t[i] + 0.4)), i)
                lights.append((hx_, hy_, 380, 0.75))
        # свет-маска
        amb = 0.45 + 0.4 * win_k
        h4, w4 = max(2, cv.H // 4), max(2, cv.W // 4)
        lm = np.full((h4, w4), amb, np.float32)
        hl = self.hero_label(t)
        hx = 540
        ign = sm(seg(t, DROP, DROP + 0.5))
        for st in self.spk:
            if st <= t < st + 0.35:
                lights.append((hx + 40, GY - 90, 160, 0.6 * (1 - (t - st) / 0.35)))
        if t >= DROP:
            lights.append((hx, GY - 330, 900 * ign, 1.0))
        for x, y, rad, inten in lights:
            if rad <= 1:
                continue
            tmp = np.zeros_like(lm)
            sx, sy = cv.P(x, y)
            cv2.circle(tmp, (int(sx / 4), int(sy / 4)), max(1, int(cv.L(rad) / 4)), inten, -1, cv2.LINE_AA)
            tmp = cv2.GaussianBlur(tmp, (0, 0), max(1.0, cv.L(rad) / 10))
            lm = np.maximum(lm, tmp + amb)
        lm = np.clip(lm, 0, 1.25)
        big = cv2.resize(lm, (cv.W, cv.H), interpolation=cv2.INTER_LINEAR)
        cv.img[:] = np.clip(cv.img.astype(np.float32) * big[..., None], 0, 255).astype(np.uint8)
        # герой и огонь (светятся сами)
        if t < 9.6:
            pose = P_KNEEL
        elif t < DROP:
            pose = mix(P_KNEEL_DOWN, P_KNEEL, sm(seg(t, 11.8, DROP)))
        else:
            pose = mix(P_KNEEL, P_FLAME, sm(seg(t, DROP + 0.3, DROP + 1.0)))
        col = HERO if t >= DROP else (170, 164, 156)
        J = figure(cv, hx, GY, pose, col, 1.0, 1, t >= DROP, label=hl)
        hx_, hy_ = J["hL"]
        for i, st in enumerate(self.spk):
            burst(cv, hx_ + 6, hy_, t - st, 16, 20 + i, 300, 700, 0.4)
        if t >= DROP:
            flame(cv, hx_, hy_ - 10, t, 1.0, ign, 9)
            if self.fl:
                cv.text(hx_, hy_ - 120, [(self.fl, GOLDB)], 24, "bold", 0.3, alpha=sm(seg(t, DROP + 0.4, DROP + 1.2)), glow=True)
        cv.reflect(GY, 0.2)


TEMPLATES = {"tower": Tower, "race": Race, "wall": Wall, "scales": Scales, "chains": Chains, "paths": Paths,
             "hits": Hits, "seed": Seed, "shadow": Shadow, "crowd": Crowd, "clock": Clock, "light": Light}


def make(spec, seed=1):
    tpl = TEMPLATES.get((spec or {}).get("tpl"), Tower)
    return tpl(spec, seed)


def embers(cv, t, k):
    """Золотые искры, медленно поднимаются в финале (экранные координаты)."""
    if k <= 0.02:
        return
    R = rnd_arr(91, 34)
    S = cv.S
    for i in range(34):
        x = (R[i, 0] * DW + math.sin(t * (0.5 + R[i, 1]) + i) * 40) % DW
        y = DH - (R[i, 2] * DH * 1.2 + t * (40 + 70 * R[i, 3])) % (DH * 1.2)
        tw = 0.55 + 0.45 * math.sin(t * (3 + 4 * R[i, 1]) + i * 1.7)
        c = dim(GOLDB, k * tw * (0.5 + 0.5 * R[i, 3]))
        r = max(1, int((2.5 + 3.5 * R[i, 1]) * S))
        p = (int(x * S), int(y * S))
        cv2.circle(cv.img, p, r, c, -1, cv2.LINE_AA)
        cv2.circle(cv.gl, p, r + 1, c, -1, cv2.LINE_AA)


def render_frame(tpl, cv, t):
    cv.begin()
    cv.zk = 1.0 + 0.035 * sm(seg(t, DUR - 5.0, DUR))
    tpl.frame(cv, t)
    embers(cv, t, 0.9 * sm(seg(t, WIN - 2.0, WIN + 1.5)))
    cv.compose_glow()
    tpl.hud(cv, t)
    tpl.post(cv, t)
    return cv.img


# ================================================================ звук
SR = 44100


def _kick(f0=150.0, f1=44.0, dur=0.42, amp=1.0, click=True):
    n = int(dur * SR)
    x = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-x * 28)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-x * 7.5)
    if click:
        s[:int(0.004 * SR)] += np.random.default_rng(1).uniform(-0.5, 0.5, int(0.004 * SR))
    return (s * amp).astype(np.float32)


def _noise(dur, seed=0):
    return np.random.default_rng(seed).uniform(-1, 1, int(dur * SR)).astype(np.float32)


def _hp(x):
    y = np.empty_like(x)
    y[0] = x[0]
    y[1:] = x[1:] - x[:-1]
    return y


def _lp(x, k=0.1):
    # однополюсный фильтр через свёртку с экспонентой (быстро)
    n = min(len(x), int(4 / k) + 1)
    ker = (k * (1 - k) ** np.arange(n)).astype(np.float32)
    return np.convolve(x, ker)[:len(x)].astype(np.float32)


def _env(n, atk, dec):
    x = np.arange(n) / SR
    return (np.minimum(1, x / max(1e-4, atk)) * np.exp(-x * dec)).astype(np.float32)


def sfx_bank():
    b = {}
    b["impact"] = (_kick(90, 30, 1.8, 1.0) * 1.2 + _lp(_noise(1.8, 3), 0.03) * _env(int(1.8 * SR), 0.002, 2.6) * 1.4)
    b["thud"] = _kick(110, 40, 0.45, 0.8) + _lp(_noise(0.45, 4), 0.08) * _env(int(0.45 * SR), 0.001, 14) * 0.5
    b["brick"] = _kick(180, 70, 0.22, 0.5) + _lp(_noise(0.22, 5), 0.2) * _env(int(0.22 * SR), 0.001, 30) * 0.4
    n = int(0.5 * SR)
    wsh = _lp(_noise(0.5, 6), 0.05) * np.sin(np.linspace(0, np.pi, n)) ** 2 * 1.6
    b["whoosh"] = wsh.astype(np.float32)
    b["step"] = _kick(140, 60, 0.2, 0.45)
    hit = _kick(200, 70, 0.25, 0.7) + _hp(_noise(0.25, 7)) * _env(int(0.25 * SR), 0.001, 35) * 0.35
    b["hit"] = hit.astype(np.float32)
    n = int(1.4 * SR)
    crack = _hp(_noise(1.4, 8)) * _env(n, 0.001, 3.5) * 0.6
    rnd = np.random.default_rng(9)
    for _ in range(60):
        i = rnd.integers(0, n - 200)
        crack[i:i + 120] += rnd.uniform(-0.8, 0.8)
    b["crash"] = (crack + _kick(80, 30, 1.4, 0.9)).astype(np.float32)
    n = int(0.5 * SR)
    x = np.arange(n) / SR
    chain = sum(np.sin(2 * np.pi * f * x) * a for f, a in ((1180, 0.5), (1730, 0.35), (2470, 0.25), (3310, 0.15)))
    b["chain"] = (chain * np.exp(-x * 9) + _hp(_noise(0.5, 10)) * _env(n, 0.001, 40) * 0.5).astype(np.float32)
    n = int(0.45 * SR)
    b["spark"] = (_hp(_noise(0.45, 11)) * _env(n, 0.002, 14) * 0.5).astype(np.float32)
    n = int(1.3 * SR)
    x = np.arange(n) / SR
    b["ignite"] = (_lp(_noise(1.3, 12), 0.08) * np.minimum(1, x / 0.08) * np.exp(-x * 1.6) * 1.4 +
                   _kick(70, 35, 1.3, 0.6)).astype(np.float32)
    b["ignite_s"] = (b["ignite"][:int(0.6 * SR)] * 0.4).astype(np.float32)
    n = int(0.12 * SR)
    x = np.arange(n) / SR
    b["tick"] = (np.sin(2 * np.pi * 1800 * x) * np.exp(-x * 60) * 0.18).astype(np.float32)
    n = int(1.2 * SR)
    x = np.arange(n) / SR
    b["ding"] = (sum(np.sin(2 * np.pi * f * x) * a for f, a in ((880, 0.4), (1320, 0.25), (1760, 0.12))) * np.exp(-x * 3.2)).astype(np.float32)
    n = int(1.6 * SR)
    x = np.arange(n) / SR
    b["grow"] = (_lp(_noise(1.6, 13), 0.06) * np.minimum(1, x / 0.6) * np.exp(-x * 1.2) * 0.8).astype(np.float32)
    n = int(1.8 * SR)
    x = np.arange(n) / SR
    ch = _lp(_noise(1.8, 14), 0.25) * (0.6 + 0.4 * np.sin(2 * np.pi * 7 * x)) * np.minimum(1, x / 0.2) * np.exp(-x * 1.5)
    b["cheer"] = (ch * 0.5).astype(np.float32)
    n = int(1.7 * SR)
    x = np.arange(n) / SR
    rs = _hp(_noise(1.7, 15)) * (x / 1.7) ** 2.5 * 0.6 + np.sin(2 * np.pi * np.cumsum(200 + 900 * (x / 1.7) ** 2) / SR) * (x / 1.7) ** 2 * 0.15
    b["riser"] = rs.astype(np.float32)
    return b


def _add(out, sig, at, gain=1.0, pan=0.0):
    i = int(at * SR)
    if i >= len(out) or i + len(sig) <= 0:
        return
    j = min(len(out), i + len(sig))
    s = sig[:j - i] * gain
    out[i:j, 0] += s * min(1.0, 1 - pan)
    out[i:j, 1] += s * min(1.0, 1 + pan)


def synth_music(dur=DUR, drop=DROP, style="phonk", seed=1):
    n = int(dur * SR)
    out = np.zeros((n, 2), np.float32)
    if style == "none":
        return out
    t = np.arange(n) / SR
    # ---- до дропа: пэд, ветер, сердце
    pa = int((drop - 0.22) * SR)
    tt = t[:pa]
    pad = np.zeros(pa, np.float32)
    for f, d in ((73.42, 0.0), (110.0, 0.4), (146.83, 0.9), (174.61, 1.7)):
        pad += np.sin(2 * np.pi * f * tt + 0.4 * np.sin(2 * np.pi * 0.17 * tt + d)) * 0.25
    pad *= np.minimum(1, tt / 2.5) * (0.65 + 0.35 * np.sin(2 * np.pi * 0.11 * tt)) * 0.16
    wind = _lp(_noise(drop, seed + 21)[:pa], 0.02) * 0.9
    out[:pa, 0] += pad + wind * 0.5
    out[:pa, 1] += pad + wind * 0.45
    hb = _kick(70, 38, 0.3, 0.55, click=False)
    x = 1.0
    while x < drop - 0.6:
        _add(out, hb, x, 1.0)
        _add(out, hb, x + 0.19, 0.6)
        x += 0.92 - 0.12 * (x / drop)
    # ---- после дропа
    beat = BEAT
    bar = 4 * beat
    kick = _kick(160, 42, 0.45, 1.0)
    nclap = int(0.2 * SR)
    clap = (_hp(_noise(0.2, 31)) * _env(nclap, 0.001, 22) * 0.7 + np.sin(2 * np.pi * 190 * np.arange(nclap) / SR) *
            _env(nclap, 0.001, 30) * 0.3).astype(np.float32)
    nh = int(0.06 * SR)
    hat = (_hp(_hp(_noise(0.06, 32))) * _env(nh, 0.0005, 70) * 0.35).astype(np.float32)
    scale = [293.66, 349.23, 392.0, 440.0, 523.25, 587.33]

    def bell(f, d=0.28):
        m = int(d * SR)
        x_ = np.arange(m) / SR
        s = sum(np.sin(2 * np.pi * f * h * x_) * a for h, a in ((1, 0.6), (1.48, 0.45), (2.9, 0.12), (4.2, 0.06)))
        return (np.tanh(s * 1.6) * np.exp(-x_ * 14) * 0.5).astype(np.float32)

    def pluck(f, d=0.6):
        m = int(d * SR)
        x_ = np.arange(m) / SR
        s = np.sin(2 * np.pi * f * x_) + 0.4 * np.sin(4 * np.pi * f * x_) + 0.15 * np.sin(6 * np.pi * f * x_)
        return (s * np.exp(-x_ * 6) * 0.35).astype(np.float32)
    rng = random.Random(seed)
    mel = [rng.choice([0, 2, 3, 4, 5, None]) for _ in range(16)]
    mel[0], mel[8] = 4, 3
    bass_notes = [36.71, 36.71, 43.65, 32.70]
    tb = drop
    bi = 0
    end = dur - 0.6
    while tb < end:
        if style == "phonk":
            for k_ in (0.0, 2.0, 2.75):
                _add(out, kick, tb + k_ * beat, 0.95)
            for k_ in (1.0, 3.0):
                _add(out, clap, tb + k_ * beat, 0.8)
            for k_ in range(8):
                _add(out, hat, tb + k_ * beat / 2, 1.0 if k_ % 2 else 0.6, pan=0.3 if k_ % 2 else -0.3)
            for k_, m in enumerate(mel):
                if m is not None:
                    _add(out, bell(scale[m] * (1 if k_ < 8 else 1.0)), tb + k_ * beat / 4, 0.55, pan=-0.2 + 0.4 * (k_ % 2))
        else:
            _add(out, _kick(90, 36, 0.9, 1.0), tb, 1.0)
            _add(out, _kick(90, 36, 0.9, 0.7), tb + 2 * beat, 1.0)
            _add(out, clap, tb + 3 * beat, 0.5)
            for k_ in range(8):
                f = scale[[0, 2, 4, 2, 5, 4, 2, 3][k_]] / 2
                _add(out, pluck(f), tb + k_ * beat / 2, 0.6, pan=-0.3 + 0.6 * (k_ % 2))
        # 808 бас
        f = bass_notes[bi % 4] * 2
        m = int(bar * SR)
        x_ = np.arange(m) / SR
        glide = f * (1 + 0.5 * np.exp(-x_ * 30))
        bs = np.tanh(np.sin(2 * np.pi * np.cumsum(glide) / SR) * 2.2) * np.exp(-x_ * 1.2) * 0.42
        _add(out, bs.astype(np.float32), tb, 1.0)
        tb += bar
        bi += 1
    # пэд после дропа (тише)
    i0 = int(drop * SR)
    t2 = t[i0:]
    pad2 = sum(np.sin(2 * np.pi * f * t2) for f in (146.83, 174.61, 220.0)) * 0.03
    out[i0:, 0] += pad2
    out[i0:, 1] += pad2
    return out


def build_audio(tpl, music="phonk", music_file=None, sfx=True, seed=1, log=None):
    if music_file:
        out = load_audio(music_file, DUR, log)
        if out is None:
            out = synth_music(DUR, DROP, "phonk", seed)
    else:
        out = synth_music(DUR, DROP, music, seed)
    if sfx:
        bank = sfx_bank()
        gains = {"impact": 0.9, "riser": 0.7, "thud": 0.8, "brick": 0.6, "whoosh": 0.6, "step": 0.5, "hit": 0.7,
                 "crash": 0.9, "chain": 0.7, "spark": 0.5, "ignite": 0.8, "ignite_s": 0.6, "tick": 0.6, "ding": 0.5,
                 "grow": 0.7, "cheer": 0.6}
        for at, name in tpl.ev:
            s = bank.get(name)
            if s is not None:
                _add(out, s, at, gains.get(name, 0.6))
    out = np.tanh(out * 1.1)
    pk = float(np.max(np.abs(out))) or 1.0
    out *= 0.89 / pk
    fade = int(0.8 * SR)
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
    fi = int(0.05 * SR)
    out[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    return out


def load_audio(path, dur, log=None):
    try:
        cmd = [ffmpeg_bin(), "-v", "error", "-i", path, "-f", "s16le", "-ac", "2", "-ar", str(SR), "-t", str(dur), "-"]
        raw = subprocess.run(cmd, capture_output=True, timeout=120, creationflags=_NOWIN).stdout
        a = np.frombuffer(raw, np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
        n = int(dur * SR)
        if len(a) < SR:
            return None
        if len(a) < n:
            a = np.tile(a, (n // len(a) + 1, 1))
        return a[:n].copy() * 0.8
    except Exception as ex:
        if log:
            log("Своя музыка не прочиталась (%s) — играет встроенная." % ex)
        return None


def write_wav(path, a):
    d = (np.clip(a, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(d.tobytes())


_NOWIN = 0x08000000 if os.name == "nt" else 0


# ================================================================ съёмка
RES = {"720p": 720 / 1080, "1080p": 1.0, "1440p": 1440 / 1080}


def preview(spec, times=(1.6, 7.6, 15.0, 27.8), width=300, seed=1):
    """Несколько кадров для предпросмотра: список PNG-байтов."""
    import io
    tpl = make(spec, seed)
    cv = Cv(width / DW)
    out = []
    for t in times:
        img = render_frame(tpl, cv, t)
        b = io.BytesIO()
        Image.fromarray(img).save(b, "PNG")
        out.append(b.getvalue())
    return out


def render(spec, out_path, fps=30, res="1080p", music="phonk", music_file=None, sfx=True, seed=1, log=None,
           progress=None, stop=None):
    log = log or (lambda m: None)
    tpl = make(spec, seed)
    S = RES.get(res, 1.0)
    cv = Cv(S)
    tmp = tempfile.mkdtemp(prefix="nbs_stick_")
    wav = os.path.join(tmp, "a.wav")
    if progress:
        progress(0.01, "музыка и звуки")
    write_wav(wav, build_audio(tpl, music, music_file, sfx, seed, log))
    nfr = int(DUR * fps)
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (cv.W, cv.H),
           "-r", str(fps), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium", "-crf", "18",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NOWIN)
    black = frozen = run = 0
    prev = None
    stopped = False
    try:
        for i in range(nfr):
            if stop and stop():
                stopped = True
                break
            t = i / fps
            img = render_frame(tpl, cv, t)
            small = img[::16, ::16]
            m = float(small.mean())
            if m < 3.0 and t > 0.5:
                black += 1
            if prev is not None:
                d = float(np.abs(small.astype(np.int16) - prev).mean())
                run = run + 1 if d < 0.05 else 0
                if run == int(1.5 * fps):
                    frozen += 1
            prev = small.astype(np.int16)
            proc.stdin.write(img.tobytes())
            if progress and i % max(1, fps // 2) == 0:
                progress(0.03 + 0.95 * i / nfr, "кадр %d из %d" % (i, nfr))
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "ignore")
        proc.wait()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if stopped:
        try:
            os.remove(out_path)
        except Exception:
            pass
        raise RuntimeError("съёмка остановлена")
    if proc.returncode != 0:
        raise RuntimeError("FFmpeg: " + (err.strip()[-400:] or "ошибка кодирования"))
    if progress:
        progress(1.0, "готово")
    return {"dur": DUR, "frames": nfr, "black": black, "frozen": frozen, "ok": black == 0 and frozen == 0,
            "tpl": spec.get("tpl")}
