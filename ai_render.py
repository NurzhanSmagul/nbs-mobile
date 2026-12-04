# -*- coding: utf-8 -*-
"""Движок «AI-сценариста»: превращает код сцены, который написал ИИ, в видео mp4.

Код сцены (его пишет Claude) задаёт:
    DURATION = 12.0                  # секунды
    MUSIC = "epic"                   # calm | epic | mystery | sad | tension | none
    VOICE = [ {"t": 0.5, "text": "Привет!", "voice": "ru-male", "who": "hero"} , ...]
    SFX = [ (3.0, "thunder"), ... ]  # звуки из папки sfx
    def frame(t, c): ...             # рисует кадр в момент t через холст c
W, H, FPS задаёт программа. Запуск отдельным процессом: python ai_render.py job.json
(вывод: строки JSON с прогрессом). В собранной .exe вызывается run_job() в потоке."""
import ast
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
import wave as _wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
NO_WIN = 0x08000000 if sys.platform == "win32" else 0

VOICES = {
    "ru-male": "ru-RU-DmitryNeural", "ru-female": "ru-RU-SvetlanaNeural",
    "kk-male": "kk-KZ-DauletNeural", "kk-female": "kk-KZ-AigulNeural",
    "en-male": "en-US-GuyNeural", "en-female": "en-US-JennyNeural",
    "en-child": "en-US-AnaNeural", "en-male2": "en-US-ChristopherNeural",
    "en-female2": "en-US-AriaNeural", "uk-male": "uk-UA-OstapNeural",
}

# ================================================================ проверка кода
ALLOWED_IMPORTS = {"math", "random", "colorsys", "itertools", "functools", "numpy", "cmath", "statistics"}
BANNED_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "input",
                "breakpoint", "exit", "quit", "help", "memoryview", "getattr", "setattr", "delattr",
                "os", "sys", "subprocess", "socket", "shutil", "pathlib", "importlib", "builtins"}


class CodeError(Exception):
    pass


def check_code(src):
    """Не даёт коду сцены трогать файлы, сеть и систему. Бросает CodeError с понятным текстом."""
    try:
        tree = ast.parse(src, "<сцена>")
    except SyntaxError as e:
        raise CodeError("синтаксическая ошибка в строке %s: %s" % (e.lineno, e.msg))
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
            for m in mods:
                if m.split(".")[0] not in ALLOWED_IMPORTS:
                    raise CodeError("строка %d: импорт «%s» запрещён (можно: %s)"
                                    % (n.lineno, m, ", ".join(sorted(ALLOWED_IMPORTS))))
        elif isinstance(n, ast.Name) and n.id in BANNED_NAMES:
            raise CodeError("строка %d: «%s» использовать нельзя" % (n.lineno, n.id))
        elif isinstance(n, ast.Attribute) and n.attr.startswith("__"):
            raise CodeError("строка %d: служебные атрибуты «%s» использовать нельзя" % (n.lineno, n.attr))
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and False:
            pass
    if not any(isinstance(n, ast.FunctionDef) and n.name == "frame" for n in tree.body):
        raise CodeError("в коде нет функции frame(t, c)")
    return tree


def extract_code(text):
    """Достаёт код сцены из ответа ИИ (блок ```nbsvideo``` или ```python``` с def frame)."""
    blocks = re.findall(r"```[ \t]*([A-Za-z0-9_+-]*)[^\n]*\n(.*?)```", text or "", flags=re.S)
    best = None
    for lang, body in blocks:
        if lang.lower() == "nbsvideo":
            best = body
        elif best is None and "def frame" in body:
            best = body
    if best is None:
        m = re.search(r"```[ \t]*nbsvideo[^\n]*\n(.*)$", text or "", flags=re.S)  # оборванный блок
        if m and "def frame" in m.group(1):
            best = m.group(1)
    return best.strip("\n") + "\n" if best else None


# ================================================================ помощники для кода сцены
def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, k):
    if isinstance(a, (tuple, list)):
        return tuple(int(round(x + (y - x) * k)) if isinstance(x, int) else x + (y - x) * k for x, y in zip(a, b))
    return a + (b - a) * k


def ease_in(k):
    k = clamp(k)
    return k * k * k


def ease_out(k):
    k = clamp(k)
    return 1 - (1 - k) ** 3


def ease_in_out(k):
    k = clamp(k)
    return 4 * k ** 3 if k < 0.5 else 1 - (-2 * k + 2) ** 3 / 2


def back_out(k, s=1.70158):
    k = clamp(k) - 1
    return k * k * ((s + 1) * k + s) + 1


def elastic_out(k):
    k = clamp(k)
    if k in (0, 1):
        return k
    return 2 ** (-10 * k) * math.sin((k * 10 - 0.75) * (2 * math.pi) / 3) + 1


def bounce_out(k):
    k = clamp(k)
    n, d = 7.5625, 2.75
    if k < 1 / d:
        return n * k * k
    if k < 2 / d:
        k -= 1.5 / d
        return n * k * k + 0.75
    if k < 2.5 / d:
        k -= 2.25 / d
        return n * k * k + 0.9375
    k -= 2.625 / d
    return n * k * k + 0.984375


def seg(t, t0, t1, ease=None):
    """Прогресс 0..1 между t0 и t1 (с плавностью)."""
    k = clamp((t - t0) / max(1e-6, t1 - t0))
    return (ease or ease_in_out)(k)


def wave(t, freq=1.0, amp=1.0, phase=0.0):
    return math.sin((t * freq + phase) * 2 * math.pi) * amp


def hexc(s, a=None):
    s = s.lstrip("#")
    c = tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    return c + (a,) if a is not None else c


def _col(c, a=None):
    if c is None:
        return None
    if isinstance(c, str):
        c = hexc(c) if c.startswith("#") else c
        if isinstance(c, str):
            return c
    c = tuple(int(v) for v in c)
    if a is not None:
        c = c[:3] + (int(clamp(a) * 255),)
    return c


# ================================================================ холст
class Canvas:
    """Рисование кадра. Координаты в пикселях кадра (W×H); всё сглажено (рисуем в 2× и уменьшаем)."""

    def __init__(self, W, H, fonts_dir, images=None, ss=2):
        self.W, self.H, self.ss = W, H, ss
        self.fonts_dir = Path(fonts_dir)
        self._fonts = {}
        self._images = images or {}
        self._imgcache = {}
        self._grad = {}
        self._voice = {}
        self._lines = []
        self._clips = {}
        self._fps = 30
        self._s3d_scale = 0.75
        self._gl_scale = 1.0
        self._check = False          # автопроверка кадра (превью): запоминаем текст, голоса, персонажей
        self.t = 0.0
        self.new()

    # ---- кадр и камера
    def new(self):
        self.img = Image.new("RGB", (self.W * self.ss, self.H * self.ss), (0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self._cx, self._cy, self._zoom, self._ox, self._oy = self.W / 2, self.H / 2, 1.0, 0.0, 0.0
        self._texts, self._vcalls, self._gl_heroes = [], set(), []

    def cam(self, x=None, y=None, zoom=1.0):
        """Камера: точка (x, y) мира будет в центре кадра, zoom > 1 — наезд."""
        self._cx = self.W / 2 if x is None else x
        self._cy = self.H / 2 if y is None else y
        self._zoom = max(0.05, float(zoom))

    def shake(self, amount, t=None, speed=31.0):
        t = self.t if t is None else t
        self._ox = math.sin(t * speed) * amount + math.sin(t * speed * 1.7 + 1.3) * amount * 0.5
        self._oy = math.cos(t * speed * 1.3) * amount + math.sin(t * speed * 2.1) * amount * 0.4

    def _p(self, x, y, ui=False):
        if ui:
            return x * self.ss, y * self.ss
        z = self._zoom
        return (((x - self._cx) * z + self.W / 2 + self._ox) * self.ss,
                ((y - self._cy) * z + self.H / 2 + self._oy) * self.ss)

    def _s(self, v, ui=False):
        return v * self.ss * (1.0 if ui else self._zoom)

    # ---- фон
    def bg(self, color):
        self.d.rectangle((0, 0, self.img.width, self.img.height), fill=_col(color))

    def gradient(self, top, bottom, angle=90):
        key = (tuple(_col(top)), tuple(_col(bottom)), angle)
        g = self._grad.get(key)
        if g is None:
            a, b = np.array(_col(top)[:3], float), np.array(_col(bottom)[:3], float)
            h, w = self.img.height, self.img.width
            if angle == 90:
                k = np.linspace(0, 1, h)[:, None, None]
                arr = np.broadcast_to(a + (b - a) * k, (h, w, 3))
            else:
                k = np.linspace(0, 1, w)[None, :, None]
                arr = np.broadcast_to(a + (b - a) * k, (h, w, 3))
            g = Image.fromarray(arr.astype(np.uint8), "RGB")
            self._grad[key] = g
        self.img.paste(g, (0, 0))

    def stars(self, n=80, seed=1, color=(255, 255, 255), twinkle=True, ui=True):
        rnd = random.Random(seed)
        for i in range(n):
            x, y = rnd.random() * self.W, rnd.random() * self.H
            r = rnd.uniform(0.6, 2.0)
            a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self.t * rnd.uniform(1, 3) + i)) if twinkle else 1
            self.circle(x, y, r, _col(color, a), ui=ui)

    def vignette(self, strength=0.5):
        key = ("vig", round(strength, 2))
        v = self._grad.get(key)
        if v is None:
            h, w = self.img.height, self.img.width
            yy, xx = np.mgrid[0:h, 0:w]
            r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
            a = (np.clip(r - 0.55, 0, 1) / 0.6) ** 1.5 * 255 * strength
            arr = np.zeros((h, w, 4), np.uint8)
            arr[..., 3] = np.clip(a, 0, 255).astype(np.uint8)
            v = Image.fromarray(arr, "RGBA")
            self._grad[key] = v
        self.img.paste((0, 0, 0), (0, 0), v.getchannel("A"))

    def flash(self, alpha, color=(255, 255, 255)):
        if alpha > 0.002:
            self.d.rectangle((0, 0, self.img.width, self.img.height), fill=_col(color, alpha))

    # ---- фигуры
    def rect(self, x, y, w, h, fill=None, radius=0, outline=None, width=0, ui=False, a=None):
        x0, y0 = self._p(x, y, ui)
        x1, y1 = self._p(x + w, y + h, ui)
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        r = self._s(radius, ui)
        wd = max(0, int(round(self._s(width, ui)))) if outline else 0
        if r > 0:
            self.d.rounded_rectangle(box, r, fill=_col(fill, a), outline=_col(outline), width=wd)
        else:
            self.d.rectangle(box, fill=_col(fill, a), outline=_col(outline), width=wd)

    def circle(self, x, y, r, fill=None, outline=None, width=0, ui=False, a=None):
        self.ellipse(x, y, r, r, fill, outline, width, ui, a)

    def ellipse(self, x, y, rx, ry, fill=None, outline=None, width=0, ui=False, a=None):
        cx, cy = self._p(x, y, ui)
        rx, ry = self._s(rx, ui), self._s(ry, ui)
        wd = max(0, int(round(self._s(width, ui)))) if outline else 0
        self.d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=_col(fill, a), outline=_col(outline), width=wd)

    def line(self, pts, color=(255, 255, 255), width=4, ui=False, a=None):
        """Ломаная со скруглёнными концами: pts = [(x, y), ...]."""
        if len(pts) < 2:
            return
        P = [self._p(x, y, ui) for x, y in pts]
        wd = max(1, int(round(self._s(width, ui))))
        col = _col(color, a)
        self.d.line(P, fill=col, width=wd, joint="curve")
        rr = wd / 2.0
        for (x, y) in (P[0], P[-1]):
            self.d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=col)

    def poly(self, pts, fill=None, outline=None, width=0, ui=False, a=None):
        P = [self._p(x, y, ui) for x, y in pts]
        self.d.polygon(P, fill=_col(fill, a), outline=_col(outline),
                       width=max(0, int(round(self._s(width, ui)))) if outline else 0)

    def arc(self, x, y, r, start, end, color=(255, 255, 255), width=4, ui=False, a=None):
        cx, cy = self._p(x, y, ui)
        rr = self._s(r, ui)
        self.d.arc((cx - rr, cy - rr, cx + rr, cy + rr), start, end, fill=_col(color, a),
                   width=max(1, int(round(self._s(width, ui)))))

    def glow(self, x, y, r, color=(255, 220, 120), strength=0.6, ui=False):
        """Мягкое свечение (несколько полупрозрачных кругов)."""
        for i in range(8, 0, -1):
            k = i / 8.0
            self.circle(x, y, r * k, _col(color, strength * (1 - k) * 0.35 + 0.02), ui=ui)

    def shadow(self, x, y, rx, ry=None, a=0.35, ui=False):
        self.ellipse(x, y, rx, ry if ry is not None else rx * 0.25, (0, 0, 0), a=a, ui=ui)

    # ---- текст
    def font(self, size, font="bold"):
        names = {"bold": "Inter-Bold.otf", "black": "Inter-Black.otf", "regular": "Inter-Regular.otf",
                 "dejavu": "DejaVuSans-Bold.ttf", "serif": "Lora-Variable.ttf", "sans": "LiberationSans-Bold.ttf"}
        key = (font, int(size))
        f = self._fonts.get(key)
        if f is None:
            p = self.fonts_dir / names.get(font, "Inter-Bold.otf")
            try:
                f = ImageFont.truetype(str(p), max(4, int(size)))
            except Exception:
                f = ImageFont.load_default()
            self._fonts[key] = f
        return f

    def _wrap(self, s, f, maxw):
        out = []
        for para in str(s).split("\n"):
            cur = ""
            for w in para.split(" "):
                tst = (cur + " " + w).strip()
                if cur and f.getlength(tst) > maxw:
                    out.append(cur)
                    cur = w
                else:
                    cur = tst
            out.append(cur)
        return "\n".join(out)

    def text(self, s, x, y, size=48, color=(255, 255, 255), font="bold", anchor="mm", stroke=0,
             stroke_color=(0, 0, 0), max_width=None, align="center", ui=True, a=None, spacing=0.15):
        """Текст. anchor: mm — центр, lt — левый верх, ms — низ по центру и т. д. По умолчанию в экранных координатах."""
        sz = self._s(size, ui)
        f = self.font(sz, font)
        if max_width:
            s = self._wrap(s, f, self._s(max_width, ui))
        px_, py_ = self._p(x, y, ui)
        kw = dict(font=f, fill=_col(color, a), anchor=anchor if "\n" not in s else anchor.replace("s", "d"),
                  align=align, spacing=int(sz * spacing))
        if stroke:
            kw.update(stroke_width=max(1, int(round(self._s(stroke, ui)))), stroke_fill=_col(stroke_color, a))
        if "\n" in s:
            self.d.multiline_text((px_, py_), s, **kw)
        else:
            self.d.text((px_, py_), s, **kw)
        if self._check and str(s).strip() and (a is None or a > 0.5):
            try:
                kb = {k: v for k, v in kw.items() if k != "fill" and k != "stroke_fill"}
                bb = (self.d.multiline_textbbox if "\n" in s else self.d.textbbox)((px_, py_), s, **kb)
                self._texts.append((str(s).replace("\n", " ")[:40], [v / self.ss for v in bb], getattr(self, "_insub", False)))
            except Exception:
                pass

    def text_width(self, s, size=48, font="bold"):
        return self.font(size * self.ss, font).getlength(str(s)) / self.ss

    # ---- картинки (прикреплённые пользователем кадры и фото)
    def image(self, name, x, y, w=None, h=None, anchor="mm", a=1.0, ui=False, cover=False):
        """name: имя из IMAGES (например "ref1", "img1"). w/h — размер в пикселях кадра."""
        src = self._images.get(name)
        if src is None:
            if w or h:
                ww, hh = (w or h), (h or w)
                x0 = x - {"l": 0, "m": ww / 2, "r": ww}[anchor[0]]
                y0 = y - {"t": 0, "m": hh / 2, "b": hh}[anchor[1]]
                self.rect(x0, y0, ww, hh, (60, 60, 70), outline=(120, 120, 130), width=2, ui=ui)
                self.text("[%s]" % name, x0 + ww / 2, y0 + hh / 2, max(14, min(ww, hh) * 0.08), (200, 200, 210), ui=True)
            return
        im = self._imgcache.get(name)
        if im is None:
            im = Image.open(src).convert("RGBA")
            self._imgcache[name] = im
        iw, ih = im.size
        if w is None and h is None:
            w, h = iw, ih
        elif w is None:
            w = h * iw / ih
        elif h is None:
            h = w * ih / iw
        W2, H2 = max(1, int(self._s(w, ui))), max(1, int(self._s(h, ui)))
        key = (name, W2, H2, cover)
        r = self._imgcache.get(key)
        if r is None:
            if cover:
                k = max(W2 / iw, H2 / ih)
                t = im.resize((max(1, int(iw * k)), max(1, int(ih * k))), Image.LANCZOS)
                l, tp = (t.width - W2) // 2, (t.height - H2) // 2
                r = t.crop((l, tp, l + W2, tp + H2))
            else:
                r = im.resize((W2, H2), Image.LANCZOS)
            self._imgcache[key] = r
        if a < 1:
            r = r.copy()
            r.putalpha(r.getchannel("A").point(lambda v: int(v * clamp(a))))
        px_, py_ = self._p(x, y, ui)
        ox = {"l": 0, "m": W2 / 2, "r": W2}[anchor[0]]
        oy = {"t": 0, "m": H2 / 2, "b": H2}[anchor[1]]
        self.img.paste(r, (int(px_ - ox), int(py_ - oy)), r)


    # ---- живые клипы и фото с движением камеры
    def video(self, name, t, x=None, y=None, w=None, h=None, anchor="mm", a=1.0, loop=True, speed=1.0, ui=False, cover=True):
        """Кадр клипа name (созданного ИИ или прикреплённого) в момент t секунд от его начала. Без x/y — на весь кадр."""
        fr = self._clips.get(name)
        if not fr:
            return self.image(name, x if x is not None else self.W / 2, y if y is not None else self.H / 2,
                              w or self.W, h or self.H, anchor, a, ui, cover)
        k = int(max(0.0, t) * speed * self._fps)
        k = k % len(fr) if loop else min(k, len(fr) - 1)
        key = "__clip_%s" % name
        self._images[key] = fr[k]
        if self._imgcache.get(key + "_src") != fr[k]:
            for kk in [q for q in self._imgcache if (isinstance(q, tuple) and q[0] == key) or q == key]:
                self._imgcache.pop(kk, None)
            self._imgcache[key + "_src"] = fr[k]
        self.image(key, self.W / 2 if x is None else x, self.H / 2 if y is None else y, w or (self.W if x is None else None),
                   h or (self.H if x is None else None), anchor, a, ui or x is None, cover)

    def kenburns(self, name, t, t0=0.0, t1=6.0, zoom=(1.0, 1.15), pan=((0, 0), (0, 0)), a=1.0):
        """Фото на весь кадр с медленным наездом/панорамой (pan в долях кадра, например ((0,0),(0.05,-0.03)))."""
        src = self._images.get(name)
        k = ease_in_out(clamp((t - t0) / max(1e-3, t1 - t0)))
        z = zoom[0] + (zoom[1] - zoom[0]) * k
        px_ = pan[0][0] + (pan[1][0] - pan[0][0]) * k
        py_ = pan[0][1] + (pan[1][1] - pan[0][1]) * k
        if src is None:
            return self.image(name, self.W / 2, self.H / 2, self.W, self.H, ui=True)
        im = self._imgcache.get(name)
        if im is None:
            im = Image.open(src).convert("RGBA")
            self._imgcache[name] = im
        TW, TH = self.img.width, self.img.height
        base = max(TW / im.width, TH / im.height) * z
        cw, ch = TW / base, TH / base
        cx = im.width / 2 + px_ * im.width
        cy = im.height / 2 + py_ * im.height
        l = clamp(cx - cw / 2, 0, max(0, im.width - cw))
        tp = clamp(cy - ch / 2, 0, max(0, im.height - ch))
        crop = im.crop((int(l), int(tp), int(l + cw), int(tp + ch))).resize((TW, TH), Image.BILINEAR)
        if a < 1:
            crop.putalpha(crop.getchannel("A").point(lambda v: int(v * clamp(a))))
        self.img.paste(crop, (0, 0), crop)

    # ---- частицы и текстовые анимации
    def particles(self, t, x, y, t0=0.0, n=40, seed=1, life=1.2, speed=420, spread=360, angle=-90, gravity=900,
                  size=None, colors=((255, 214, 64), (255, 120, 80), (120, 200, 255)), shape="circle", fade=True, ui=False):
        """Взрыв частиц из (x, y) в момент t0: конфетти, искры, брызги, дым (shape: circle|square|confetti|smoke)."""
        dt = t - t0
        if dt < 0 or dt > life * 1.3:
            return
        if size is None:
            m = min(self.W, self.H) / 720.0
            size = (9 * m, 18 * m)
        rnd = random.Random(seed)
        for i in range(n):
            ang = math.radians(angle + rnd.uniform(-spread / 2, spread / 2))
            v = speed * rnd.uniform(0.35, 1.0)
            lf = life * rnd.uniform(0.6, 1.0)
            if dt > lf:
                continue
            px_ = x + math.cos(ang) * v * dt
            py_ = y + math.sin(ang) * v * dt + 0.5 * gravity * dt * dt
            sz = rnd.uniform(*size) * (1 + (dt / lf) * (2.5 if shape == "smoke" else 0))
            al = (1 - dt / lf) if fade else 1.0
            col = colors[i % len(colors)]
            if shape == "smoke":
                self.circle(px_, py_, sz, col, ui=ui, a=al * 0.35)
            elif shape == "square":
                self.rect(px_ - sz / 2, py_ - sz / 2, sz, sz, col, ui=ui, a=al)
            elif shape == "confetti":
                sp = rnd.uniform(4, 9)
                w2 = sz * abs(math.cos(dt * sp + i))
                self.rect(px_ - w2 / 2, py_ - sz * 0.3, max(1.0, w2), sz * 0.6, col, ui=ui, a=al)
            else:
                self.circle(px_, py_, sz / 2, col, ui=ui, a=al)

    def typewriter(self, s, t, t0, x, y, cps=18, size=44, color=(255, 255, 255), cursor=True, **kw):
        """Печатающийся текст: cps — символов в секунду."""
        if t < t0:
            return
        k = int((t - t0) * cps)
        shown = str(s)[:k]
        if cursor and k < len(str(s)) and int(t * 3) % 2 == 0:
            shown += "|"
        if shown:
            self.text(shown, x, y, size, color, **kw)

    def pop_text(self, s, t, t0, x, y, size=72, color=(255, 214, 64), dur=None, stroke=6, **kw):
        """Текст «выпрыгивает» с пружинкой в t0 и (если задан dur) исчезает."""
        if t < t0:
            return
        k = back_out(clamp((t - t0) / 0.35))
        a = 1.0
        if dur is not None:
            if t > t0 + dur + 0.3:
                return
            a = 1 - clamp((t - t0 - dur) / 0.3)
        self.text(s, x, y, max(1.0, size * k), color, stroke=stroke, a=a, **kw)

    # ---- мультяшные люди и животные
    def toon(self, x, y, h=300, pose="stand", phase=None, skin=(245, 205, 170), shirt=(60, 130, 230), pants=(50, 50, 70),
             hair=(60, 40, 30), hair_style="short", mood="happy", mouth=0.0, facing=1, shoes=(30, 30, 30), ui=False):
        """Мультяшный человек с одеждой. hair_style: short | long | bun | none. Позы — как у stickman."""
        W_ = max(4.0, h * 0.085)
        j = self.stickman(x, y, h, pose, phase, facing=facing, ui=ui, draw=False)
        hip, neck, hc = j["hip"], j["neck"], j["head"]
        for leg in j["legs"]:
            self.line(leg, pants, W_ * 1.15, ui=ui)
            ft = leg[2]
            self.ellipse(ft[0] + facing * W_ * 0.35, ft[1] - W_ * 0.2, W_ * 0.75, W_ * 0.42, shoes, ui=ui)
        tx = (neck[0] + hip[0]) / 2
        self.rect(min(neck[0], hip[0]) - W_ * 1.3, neck[1] - W_ * 0.2, abs(neck[0] - hip[0]) + W_ * 2.6, hip[1] - neck[1] + W_ * 0.6,
                  shirt, radius=W_ * 0.9, ui=ui)
        for arm in j["arms"]:
            sh_, el, hand = arm
            self.line([sh_, el], shirt, W_, ui=ui)
            self.line([el, hand], skin, W_ * 0.8, ui=ui)
            self.circle(hand[0], hand[1], W_ * 0.55, skin, ui=ui)
        hr = h * 0.12
        if hair_style == "long":
            self.ellipse(hc[0], hc[1] + hr * 0.35, hr * 1.12, hr * 1.25, hair, ui=ui)
        self.face(hc[0], hc[1], hr, skin, mood=mood, mouth=mouth, look=(0.6 * facing, 0), outline=(70, 40, 30), ui=ui)
        if hair_style in ("short", "long", "bun"):
            self.arc(hc[0], hc[1], hr * 1.02, 195, 345, hair, hr * 0.42, ui=ui)
        if hair_style == "bun":
            self.circle(hc[0], hc[1] - hr * 1.1, hr * 0.42, hair, ui=ui)
        return j

    def creature(self, x, y, r=90, kind="cat", color=(240, 160, 80), belly=(255, 230, 200), mood="happy", mouth=0.0,
                 phase=None, walk=False, facing=1, ui=False):
        """Мультяшное животное: cat | dog | bear | bunny | fox | pig | frog | chick | monkey. (x, y) — точка на земле."""
        t = self.t if phase is None else phase
        if kind == "monkey" and tuple(color[:3]) == (240, 160, 80):
            color, belly = (128, 82, 48), (238, 204, 162)
        bob = abs(math.sin(t * 8)) * r * 0.08 if walk else math.sin(t * 2) * r * 0.02
        by = y - r * 0.75 - bob
        out = (40, 25, 20)
        for k in (-1, 1):
            lx = x + k * r * 0.4 + (math.sin(t * 8 + (0 if k < 0 else math.pi)) * r * 0.15 if walk else 0)
            self.ellipse(lx, y - r * 0.08, r * 0.22, r * 0.14, color, outline=out, width=r * 0.04, ui=ui)
        if kind in ("cat", "fox", "dog"):
            tw = math.sin(t * 3) * r * 0.2
            self.line([(x - facing * r * 0.8, by), (x - facing * r * 1.25, by - r * 0.4 + tw), (x - facing * r * 1.1, by - r * 0.9)],
                      color, r * 0.18, ui=ui)
        if kind == "monkey":            # длинный закрученный хвост
            sw = math.sin(t * 2.5) * 0.25
            pts = [(x - facing * r * (0.7 + 0.5 * u), by + r * 0.3 - r * 1.3 * u * u + math.sin(u * 3 + sw) * r * 0.1)
                   for u in [i / 10 for i in range(11)]]
            cx_, cy_ = pts[-1]
            pts += [(cx_ + facing * r * 0.22 * (1 - math.cos(a)) , cy_ - r * 0.22 * math.sin(a)) for a in [i * 0.6 for i in range(1, 9)]]
            self.line(pts, out, r * 0.2, ui=ui)
            self.line(pts, color, r * 0.13, ui=ui)
        self.ellipse(x, by, r * 0.85, r * 0.7, color, outline=out, width=r * 0.05, ui=ui)
        self.ellipse(x, by + r * 0.12, r * 0.5, r * 0.45, belly, ui=ui)
        hx, hy = x + facing * r * 0.25, by - r * 0.85
        hr = r * 0.62
        ears = {"cat": "tri", "fox": "tri", "dog": "flop", "bear": "round", "bunny": "long", "pig": "tri", "frog": None, "chick": None,
                "monkey": "side"}.get(kind, "tri")
        for k in (-1, 1):
            ex = hx + k * hr * 0.62
            if ears == "tri":
                self.poly([(ex - hr * 0.3, hy - hr * 0.55), (ex + k * hr * 0.12, hy - hr * 1.25), (ex + hr * 0.3, hy - hr * 0.65)], color, outline=out, width=r * 0.04, ui=ui)
            elif ears == "round":
                self.circle(ex, hy - hr * 0.8, hr * 0.32, color, outline=out, width=r * 0.04, ui=ui)
            elif ears == "long":
                self.ellipse(ex - k * hr * 0.15, hy - hr * 1.35, hr * 0.2, hr * 0.65, color, outline=out, width=r * 0.04, ui=ui)
            elif ears == "side":
                self.circle(hx + k * hr * 0.98, hy - hr * 0.05, hr * 0.34, color, outline=out, width=r * 0.04, ui=ui)
                self.circle(hx + k * hr * 0.98, hy - hr * 0.05, hr * 0.19, belly, ui=ui)
            elif ears == "flop":
                self.ellipse(hx + k * hr * 0.95, hy - hr * 0.1, hr * 0.25, hr * 0.55, tuple(max(0, v - 50) for v in color[:3]), outline=out, width=r * 0.04, ui=ui)
        if kind == "monkey":            # светлая «маска» обезьянки: вокруг глаз и мордочка
            self.circle(hx, hy, hr, color, outline=out, width=max(1.5, hr * 0.06), ui=ui)
            for k in (-1, 1):
                self.circle(hx + k * hr * 0.3, hy - hr * 0.12, hr * 0.36, belly, ui=ui)
            self.ellipse(hx, hy + hr * 0.3, hr * 0.62, hr * 0.42, belly, ui=ui)
            self.face(hx, hy, hr / 0.78 * 0.92, color, mood=mood, mouth=mouth, look=(0.5 * facing, 0), outline=out, ui=ui, body=False)
            for k in (-1, 1):
                self.circle(hx + k * hr * 0.07, hy + hr * 0.03, hr * 0.032, (70, 40, 30), ui=ui)
        else:
            self.face(hx, hy, hr, color, mood=mood, mouth=mouth, look=(0.5 * facing, 0), outline=out, ui=ui)
        if kind in ("cat", "dog", "fox", "bear", "bunny"):
            self.ellipse(hx, hy + hr * 0.15, hr * 0.13, hr * 0.09, (60, 30, 30), ui=ui)
        if kind == "cat":
            for k in (-1, 1):
                for dy in (-0.05, 0.08):
                    self.line([(hx + k * hr * 0.3, hy + hr * (0.18 + dy)), (hx + k * hr * 0.9, hy + hr * (0.12 + dy * 2))], out, r * 0.02, ui=ui)
        if kind == "pig":
            self.ellipse(hx, hy + hr * 0.2, hr * 0.3, hr * 0.2, (240, 150, 160), outline=out, width=r * 0.03, ui=ui)
        if kind == "chick":
            self.poly([(hx + facing * hr * 0.1, hy + hr * 0.05), (hx + facing * hr * 0.55, hy + hr * 0.18), (hx + facing * hr * 0.1, hy + hr * 0.3)], (255, 150, 40), ui=ui)
        return {"head": (hx, hy, hr), "body": (x, by)}

    # ---- сцены с переходами (для длинных роликов)
    def scenes(self, t, items, fade=0.35, kind="fade"):
        """items = [(длительность, функция(lt, c)), ...]. Вызывает нужную сцену с локальным временем lt;
        на стыках плавный переход (kind: fade | slide | zoom | flash). Возвращает номер сцены."""
        acc = 0.0
        for i, (d, fn) in enumerate(items):
            if t < acc + d or i == len(items) - 1:
                lt = t - acc
                if i > 0 and lt < fade and kind != "cut":
                    pd, pfn = items[i - 1]
                    pfn(pd - fade + lt, self)
                    prev = self.img.copy()
                    self._ox = self._oy = 0.0
                    self.cam()
                    fn(lt, self)
                    k = ease_in_out(lt / fade)
                    if kind == "slide":
                        cur = self.img.copy()
                        self.img.paste(prev, (int(-k * self.img.width), 0))
                        self.img.paste(cur, (int((1 - k) * self.img.width), 0))
                    elif kind == "zoom":
                        z = 1 + 0.25 * (1 - k)
                        cur = self.img.resize((int(self.img.width * z), int(self.img.height * z)), Image.BILINEAR)
                        l, tp = (cur.width - self.img.width) // 2, (cur.height - self.img.height) // 2
                        cur = cur.crop((l, tp, l + self.img.width, tp + self.img.height))
                        self.img.paste(Image.blend(prev, cur, k))
                    elif kind == "flash":
                        self.img.paste(Image.blend(prev, self.img, k))
                        self.flash(1 - abs(k * 2 - 1))
                    else:
                        self.img.paste(Image.blend(prev, self.img, k))
                    self.d = ImageDraw.Draw(self.img, "RGBA")
                else:
                    fn(lt, self)
                return i
            acc += d
        return len(items) - 1

    # ---- эффекты кадра
    def blur(self, radius=6):
        self.img = self.img.filter(ImageFilter.GaussianBlur(radius * self.ss))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def pixelate(self, size=12):
        w, h = self.img.size
        k = max(1, int(size * self.ss))
        self.img = self.img.resize((max(1, w // k), max(1, h // k)), Image.BILINEAR).resize((w, h), Image.NEAREST)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def grain(self, amount=0.08, seed=None):
        a = np.asarray(self.img, np.int16)
        rnd = np.random.RandomState(int(self.t * 1000) % 100000 if seed is None else seed)
        nz = rnd.randint(-int(255 * amount), int(255 * amount) + 1, a.shape[:2], dtype=np.int16)[..., None]
        self.put(np.clip(a + nz, 0, 255).astype(np.uint8))

    def chroma(self, shift=4):
        a = np.asarray(self.img).copy()
        k = int(shift * self.ss)
        a[:, :, 0] = np.roll(a[:, :, 0], k, 1)
        a[:, :, 2] = np.roll(a[:, :, 2], -k, 1)
        self.put(a)

    def glitch(self, amount=0.5, seed=None):
        a = np.asarray(self.img).copy()
        rnd = np.random.RandomState(int(self.t * 30) if seed is None else seed)
        h = a.shape[0]
        for _ in range(int(4 + 10 * amount)):
            y0 = rnd.randint(0, h - 2)
            hh = rnd.randint(2, max(3, int(h * 0.06 * amount) + 3))
            a[y0:y0 + hh] = np.roll(a[y0:y0 + hh], rnd.randint(-int(60 * amount * self.ss) - 1, int(60 * amount * self.ss) + 1), 1)
        self.put(a)
        self.chroma(3 * amount)

    def array(self):
        """Кадр как numpy-массив (высота×ширина×3, uint8) для своих эффектов; верните его через c.put(a)."""
        return np.asarray(self.img).copy()

    def put(self, a):
        self.img = Image.fromarray(np.asarray(a, np.uint8)[..., :3], "RGB")
        self.d = ImageDraw.Draw(self.img, "RGBA")

    # ---- 3D
    def gl3d(self, **kw):
        """3D PRO (WebGL, как в мультфильме): g = c.gl3d(cam=(0,1.6,6), look=(0,1,0), sky="day"); g.ground(); g.hero(...); g.render()."""
        import ai_gl
        return ai_gl.GL3D(self, **kw)

    def scene3d(self, **kw):
        """3D-сцена (трассировка лучей): s = c.scene3d(cam=(0,2,8), look=(0,1,0)); s.sphere(...); s.render()."""
        import ai_3d
        kw.setdefault("scale", self._s3d_scale)
        return ai_3d.Scene3D(self, **kw)

    # ---- персонажи
    def face(self, x, y, r, color=(255, 214, 90), mood="happy", mouth=0.0, look=(0.0, 0.0), blink=True,
             outline=(30, 20, 10), ui=False, eyes=True, body=True):
        """Круглый мультяшный персонаж-лицо. mouth 0..1 — насколько открыт рот (для речи: c.voice(t, who))."""
        o = max(1.5, r * 0.06)
        if body:
            self.circle(x, y, r, color, outline=outline, width=o, ui=ui)
            self.ellipse(x - r * 0.25, y - r * 0.35, r * 0.35, r * 0.2, (255, 255, 255), a=0.25, ui=ui)
        else:                       # только глаза и рот (для 3D-персонажа: лицо поверх объёмного тела)
            r *= 0.78
        bl = 1.0
        if blink:
            ph = (self.t + (x * 0.013) % 3.7) % 3.7
            bl = 0.12 if ph < 0.12 else 1.0
        ex, ey = r * 0.36, -r * 0.18
        lx, ly = look[0] * r * 0.08, look[1] * r * 0.08
        if eyes:
            for sx in (-1, 1):
                ecx, ecy = x + sx * ex, y + ey
                if mood == "angry":
                    self.line([(ecx - r * 0.2, ecy - r * 0.32 - sx * 0), (ecx + r * 0.2, ecy - r * 0.22 + (0.1 * r if sx < 0 else -0.1 * r))],
                              outline, o * 1.6, ui=ui)
                if mood in ("sad", "scared"):
                    self.line([(ecx - r * 0.18, ecy - r * 0.26 + (-0.08 * r if sx > 0 else 0.08 * r)),
                               (ecx + r * 0.18, ecy - r * 0.26 + (0.08 * r if sx > 0 else -0.08 * r))], outline, o * 1.3, ui=ui)
                er = r * (0.2 if mood in ("surprised", "scared") else 0.16)
                self.ellipse(ecx, ecy, er, er * bl, (255, 255, 255), outline=outline, width=o * 0.7, ui=ui)
                if bl > 0.5:
                    self.circle(ecx + lx, ecy + ly, er * 0.5, (25, 20, 20), ui=ui)
                    self.circle(ecx + lx - er * 0.18, ecy + ly - er * 0.2, er * 0.16, (255, 255, 255), ui=ui)
        my = y + r * 0.38
        m = clamp(mouth)
        if m > 0.05 or mood in ("surprised", "scared"):
            mh = r * (0.05 + 0.32 * m) if mood not in ("surprised", "scared") else r * (0.16 + 0.2 * m)
            mw = r * (0.36 - 0.08 * m) if mood != "surprised" else r * 0.18
            self.ellipse(x, my, mw, mh, (90, 20, 30), outline=outline, width=o * 0.7, ui=ui)
            if mh > r * 0.12:
                self.ellipse(x, my + mh * 0.45, mw * 0.55, mh * 0.35, (230, 90, 100), ui=ui)
        else:
            if mood == "sad":
                self.arc(x, my + r * 0.22, r * 0.3, 205, 335, outline, o * 1.1, ui=ui)
            elif mood == "angry":
                self.line([(x - r * 0.22, my + r * 0.04), (x + r * 0.22, my + r * 0.04)], outline, o * 1.2, ui=ui)
            else:
                self.arc(x, my - r * 0.12, r * 0.3, 25, 155, outline, o * 1.2, ui=ui)

    def stickman(self, x, y, h=220, pose="stand", phase=None, color=(245, 245, 245), width=None,
                 mood="happy", mouth=0.0, face=True, facing=1, head_color=None, ui=False, draw=True):
        """Человечек-стикмен. (x, y) — точка между ступнями на земле, h — рост.
        pose: stand | walk | run | jump | wave | dance | sit | fall | cheer | point | dict углов."""
        t = self.t if phase is None else phase
        w = width or max(3.0, h * 0.045)
        hr = h * 0.12
        hip = (x, y - h * 0.47)
        neck = (x, y - h * 0.80)
        A = dict(lth=8, lsh=0, rth=-8, rsh=0, lua=20, lfa=10, rua=-20, rfa=-10, torso=0, bob=0.0)
        s = math.sin
        if isinstance(pose, dict):
            A.update(pose)
        elif pose in ("walk", "run"):
            k = 7.0 if pose == "run" else 4.2
            sw = 38 if pose == "run" else 26
            ph = t * k
            A.update(lth=sw * s(ph), rth=-sw * s(ph), lsh=max(0, 45 * s(ph + 1.6)) if pose == "run" else max(0, 30 * s(ph - 1.2)),
                     rsh=max(0, 45 * s(ph + 1.6 + math.pi)) if pose == "run" else max(0, 30 * s(ph - 1.2 + math.pi)),
                     lua=-sw * 1.1 * s(ph), rua=sw * 1.1 * s(ph), lfa=-35 if pose == "run" else -10, rfa=-35 if pose == "run" else -10,
                     torso=10 if pose == "run" else 3, bob=abs(s(ph)) * h * (0.04 if pose == "run" else 0.02))
        elif pose == "jump":
            k = clamp(abs(s(t * 3.0)))
            A.update(lth=30, lsh=60, rth=-10, rsh=70, lua=150, lfa=10, rua=-150, rfa=-10, bob=k * h * 0.35)
        elif pose == "wave":
            A.update(rua=150, rfa=-25 + 35 * s(t * 9))
        elif pose == "cheer":
            A.update(lua=155 + 10 * s(t * 8), rua=-155 - 10 * s(t * 8), lfa=10, rfa=-10, bob=abs(s(t * 8)) * h * 0.04)
        elif pose == "point":
            A.update(rua=90, rfa=0)
        elif pose == "dance":
            A.update(lth=20 * s(t * 6), rth=-20 * s(t * 6 + 1), lua=120 + 40 * s(t * 6), rua=-60 + 50 * s(t * 6 + 2),
                     lfa=40 * s(t * 6), rfa=-40, torso=8 * s(t * 3), bob=abs(s(t * 6)) * h * 0.05)
        elif pose == "sit":
            A.update(lth=85, lsh=-85, rth=80, rsh=-80, lua=30, rua=-30, lfa=40, rfa=-40, bob=-h * 0.2)
        elif pose == "fall":
            A.update(torso=70, lua=120, rua=60, lth=40, rth=-30, lsh=30, rsh=20)
        fc = facing
        by = A["bob"]
        hip = (x, hip[1] - by)
        tr = math.radians(A["torso"] * fc)
        L = h * 0.33
        neck = (hip[0] + math.sin(tr) * L, hip[1] - math.cos(tr) * L)

        def limb(o, a1, a2, l1, l2, down=True):
            a1r = math.radians(a1 * fc) + (0 if down else 0)
            p1 = (o[0] + math.sin(a1r) * l1, o[1] + math.cos(a1r) * l1)
            a2r = a1r + math.radians(a2 * fc)
            p2 = (p1[0] + math.sin(a2r) * l2, p1[1] + math.cos(a2r) * l2)
            return [o, p1, p2]
        thigh, shin = h * 0.25, h * 0.24
        ua, fa = h * 0.17, h * 0.16
        legs = [limb(hip, A["lth"], A["lsh"], thigh, shin), limb(hip, A["rth"], A["rsh"], thigh, shin)]
        sh = (neck[0] + (hip[0] - neck[0]) * 0.12, neck[1] + (hip[1] - neck[1]) * 0.12)
        arms = [limb(sh, A["lua"] + A["torso"], A["lfa"], ua, fa), limb(sh, A["rua"] + A["torso"], A["rfa"], ua, fa)]
        hc = (neck[0] + math.sin(tr) * hr * 1.05, neck[1] - math.cos(tr) * hr * 1.05)
        res = {"head": hc, "hip": hip, "neck": neck, "hands": [arms[0][2], arms[1][2]], "feet": [legs[0][2], legs[1][2]],
               "legs": legs, "arms": arms, "head_r": hr}
        if not draw:
            return res
        for pts in legs + arms:
            self.line(pts, color, w, ui=ui)
        self.line([hip, neck], color, w * 1.05, ui=ui)
        if face:
            self.face(hc[0], hc[1], hr, head_color or color, mood=mood, mouth=mouth, look=(0.6 * fc, 0),
                      outline=(25, 25, 30), ui=ui)
        else:
            self.circle(hc[0], hc[1], hr, head_color or color, ui=ui)
        return res

    # ---- речь и субтитры
    def voice(self, t=None, who=None):
        """Насколько открыт рот 0..1 по громкости озвучки в момент t (who — имя говорящего из VOICE)."""
        t = self.t if t is None else t
        self._vcalls.add(who)
        best = 0.0
        for ln in self._lines:
            if who is not None and ln.get("who") != who:
                continue
            env = ln.get("env")
            k = int((t - ln["t"]) * ln.get("rate", 100))
            if env is not None and 0 <= k < len(env):
                best = max(best, float(env[k]))
            elif env is None and ln["t"] <= t <= ln["t"] + ln["dur"]:
                best = max(best, 0.35 + 0.35 * abs(math.sin((t - ln["t"]) * 17)))
        return best

    def speaking(self, t=None, who=None):
        t = self.t if t is None else t
        return any(ln["t"] <= t <= ln["t"] + ln["dur"] and (who is None or ln.get("who") == who) for ln in self._lines)

    def line_at(self, t=None):
        t = self.t if t is None else t
        for ln in self._lines:
            for a, b, txt in ln.get("subs") or ():
                if a <= t <= b + 0.1:
                    return {"t": a, "dur": max(0.3, b - a), "text": txt, "who": ln.get("who")}
            if not ln.get("subs") and ln["text"] and ln["t"] <= t <= ln["t"] + ln["dur"] + 0.15:
                return ln
        return None

    def subtitles(self, *a, **kw):
        self._insub = True
        try:
            return self._subtitles(*a, **kw)
        finally:
            self._insub = False

    def _subtitles(self, t=None, y=None, size=None, color=(255, 255, 255), hi=(255, 214, 64), box=True, max_width=None):
        """Субтитры текущей реплики: слова появляются по очереди, текущее слово подсвечено."""
        t = self.t if t is None else t
        ln = self.line_at(t)
        if not ln:
            return
        words = ln["text"].split()
        if not words:
            return
        size = size or max(26, int(min(self.W, self.H) * 0.055))
        y = self.H * 0.80 if y is None else y
        mw = max_width or self.W * 0.86
        lens = [len(w) + 1 for w in words]
        tot = float(sum(lens))
        k = clamp((t - ln["t"]) / max(0.2, ln["dur"]))
        acc, cur = 0.0, 0
        for i, L in enumerate(lens):
            if k * tot >= acc:
                cur = i
            acc += L
        lines, row = [], []
        for i, w in enumerate(words):
            tst = " ".join(words[j] for j in row + [i])
            if row and self.text_width(tst, size) > mw:
                lines.append(row)
                row = [i]
            else:
                row.append(i)
        lines.append(row)
        lh = size * 1.25
        y0 = y - (len(lines) - 1) * lh / 2
        for li, row in enumerate(lines):
            if row[0] > cur:            # строка ещё не началась — без пустой плашки
                continue
            full = " ".join(words[i] for i in row)
            wfull = self.text_width(full, size)
            xx = self.W / 2 - wfull / 2
            yy = y0 + li * lh
            if box:
                self.rect(xx - size * 0.35, yy - lh * 0.5, wfull + size * 0.7, lh, (0, 0, 0), radius=size * 0.25, ui=True, a=0.45)
            for i in row:
                w = words[i]
                ww = self.text_width(w + " ", size)
                if i <= cur:
                    pop = 1.0 + (0.12 * (1 - seg(t, ln["t"] + ln["dur"] * (sum(lens[:i]) / tot), ln["t"] + ln["dur"] * (sum(lens[:i]) / tot) + 0.12)) if i == cur else 0)
                    self.text(w, xx, yy, size * pop, hi if i == cur else color, anchor="lm", stroke=max(2, size * 0.08))
                xx += ww

    # ---- итог кадра
    def result(self):
        return self.img.reduce(self.ss) if self.ss > 1 else self.img.copy()


# ================================================================ звук
def run(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN, **kw)


def wav_env(path, fps=100):
    """Огибающая громкости 0..1 (fps значений в секунду) для движения губ."""
    try:
        with _wave.open(str(path), "rb") as w:
            sr, n = w.getframerate(), w.getnframes()
            a = np.frombuffer(w.readframes(n), np.int16).astype(np.float32)
            if w.getnchannels() > 1:
                a = a.reshape(-1, w.getnchannels()).mean(1)
    except Exception:
        return None, 0.0
    hop = max(1, sr // fps)
    m = len(a) // hop
    if m == 0:
        return None, 0.0
    rms = np.sqrt((a[:m * hop].reshape(m, hop) ** 2).mean(1))
    ref = np.percentile(rms, 95) or 1.0
    e = np.clip(rms / ref, 0, 1) ** 0.7
    e[e < 0.12] = 0
    sm = np.convolve(e, np.ones(3) / 3, mode="same")
    return sm.astype(np.float32), len(a) / float(sr)


def tts(text, voice, path, rate=None, pitch=None):
    import asyncio
    import edge_tts
    kw = {}
    if rate:
        kw["rate"] = rate
    if pitch:
        kw["pitch"] = pitch

    async def go():
        await asyncio.wait_for(edge_tts.Communicate(text, voice, **kw).save(str(path)), 40)
    asyncio.run(go())
    if not Path(path).exists() or Path(path).stat().st_size < 400:
        raise RuntimeError("пустой звук")


def norm_voice(v):
    out = []
    for i, it in enumerate(v or []):
        if isinstance(it, dict):
            d = dict(it)
        else:
            it = list(it)
            d = {"t": it[0], "text": it[1] if len(it) > 1 else "", "voice": it[2] if len(it) > 2 else "ru-male",
                 "who": it[3] if len(it) > 3 else None}
        d["t"] = float(d.get("t", 0))
        d["text"] = str(d.get("text", "") or "").strip()
        d.setdefault("voice", "ru-male")
        d["i"] = i
        if d["text"] or d.get("audio"):
            out.append(d)
    return out


def _to_wav(src, dst, start=None, end=None, mono=True):
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if start:
        cmd += ["-ss", "%.3f" % float(start)]
    cmd += ["-i", str(src)]
    if end:
        cmd += ["-t", "%.3f" % max(0.05, float(end) - float(start or 0))]
    cmd += ["-vn", "-ac", "1" if mono else "2", "-ar", "24000" if mono else "44100", str(dst)]
    r = run(cmd)
    if r.returncode or not Path(dst).exists():
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-200:] or "нет звука")


def build_audio(lines, sfx, music, dur, app_dir, work, emit, audio_files=None, bpm=None, mvol=None):
    """Озвучка (edge-tts или ваши файлы), эффекты (файлы sfx или синтез), музыка (файл, ваш трек или синтез) -> mix.wav."""
    import ai_synth
    work = Path(work)
    audio_files = audio_files or {}
    inputs, filt = [], []
    for ln in lines:
        wav = work / ("v%02d.wav" % ln["i"])
        try:
            if ln.get("audio"):
                af = audio_files.get(ln["audio"])
                if not af:
                    raise RuntimeError("нет файла «%s»" % ln["audio"])
                _to_wav(af["path"], wav, ln.get("from"), ln.get("to"))
                off = float(ln.get("from") or 0)
                if not ln["text"]:
                    ln["subs"] = [(ln["t"] + a - off, ln["t"] + b - off, tx) for a, b, tx in af.get("segments") or []
                                  if b > off and (not ln.get("to") or a < float(ln["to"]))]
            elif not wav.exists():
                mp3 = work / ("v%02d.mp3" % ln["i"])
                tts(ln["text"], VOICES.get(ln["voice"], ln["voice"]), mp3, ln.get("rate"), ln.get("pitch"))
                _to_wav(mp3, wav)
            env, d = wav_env(wav)
            ln["env"], ln["dur"], ln["rate"] = env, d, 100
            inputs.append(str(wav))
            filt.append(("voice", ln["t"], float(ln.get("vol", 1.0))))
        except Exception as e:
            ln["env"], ln["dur"] = None, max(0.8, len(ln["text"]) / 14.0)
            emit({"msg": "голос для «%s…» не получен (%s): реплика без звука, рот двигается по таймингу"
                  % ((ln["text"] or ln.get("audio") or "")[:30], str(e)[:80])})
    for k, it in enumerate(sfx or []):
        try:
            if isinstance(it, dict):
                tt, name = float(it.get("t", 0)), str(it.get("name", ""))
                vol, pit, dd = float(it.get("vol", 0.8)), float(it.get("pitch", 1.0)), float(it.get("dur", 1.0))
            else:
                tt, name = float(it[0]), str(it[1])
                vol = float(it[2]) if len(it) > 2 else 0.8
                pit, dd = (float(it[3]) if len(it) > 3 else 1.0), 1.0
        except Exception:
            continue
        p = Path(app_dir) / "sfx" / (name if name.endswith(".mp3") else name + ".mp3")
        if name in audio_files:
            p = Path(audio_files[name]["path"])
        if not p.exists():
            try:
                x = ai_synth.sfx(name, pit, dd, seed=k + 1)
                p = work / ("s%02d_%s.wav" % (k, re.sub(r"\W+", "_", name)))
                ai_synth.write_wav(p, x)
            except KeyError:
                emit({"msg": "звук «%s» не найден" % name})
                continue
        inputs.append(str(p))
        filt.append(("sfx", tt, vol))
    mp = None
    mus = str(music or "").strip()
    if mus.lower() not in ("none", "no", "нет", ""):
        if mus in audio_files:
            mp = Path(audio_files[mus]["path"])
        elif mus.lower().startswith("synth:") or mus.lower() in ai_synth.MUSIC_STYLES:
            try:
                x = ai_synth.music(mus, dur + 0.5, bpm=bpm, seed=7)
                mp = work / "music_synth.wav"
                ai_synth.write_wav(mp, x)
            except Exception as e:
                emit({"msg": "музыка не синтезировалась: %s" % e})
        else:
            cand = Path(app_dir) / "music" / (mus if mus.endswith(".mp3") else mus + ".mp3")
            if cand.exists():
                mp = cand
    if not inputs and not mp:
        return None
    args = ["ffmpeg", "-y", "-v", "error"]
    parts, labels = [], []
    for i, (src, f) in enumerate(zip(inputs, filt)):
        args += ["-i", src]
        ms = int(max(0.0, f[1]) * 1000)
        parts.append("[%d:a]aresample=44100,aformat=channel_layouts=stereo,volume=%.2f,adelay=%d|%d[a%d]" % (i, f[2], ms, ms, i))
        labels.append("[a%d]" % i)
    if mp:
        j = len(inputs)
        args += ["-stream_loop", "-1", "-i", str(mp)]
        mv = float(mvol) if mvol is not None else (0.16 if lines else 0.45)
        parts.append("[%d:a]aresample=44100,aformat=channel_layouts=stereo,volume=%.2f,afade=t=out:st=%.2f:d=1.2[m]"
                     % (j, mv, max(0.0, dur - 1.2)))
        labels.append("[m]")
    parts.append("%samix=inputs=%d:normalize=0:duration=longest,alimiter=limit=0.95,atrim=0:%.3f[out]"
                 % ("".join(labels), len(labels), dur))
    out = work / "mix.wav"
    args += ["-filter_complex", ";".join(parts), "-map", "[out]", "-ar", "44100", str(out)]
    r = run(args)
    if r.returncode:
        emit({"msg": "звук не собрался: " + r.stderr.decode("utf-8", "replace")[-300:]})
        return None
    return out


def prep_clips(clips, out, FPS, emit, cache=None):
    """Кадры видеоклипов (ИИ-клипы и видео пользователя) в JPEG для c.video(); общий кэш, до 5 минут на клип."""
    import hashlib
    res = {}
    for name, path in (clips or {}).items():
        try:
            st = os.stat(path)
            h = hashlib.sha1(("%s|%s|%s|%d" % (path, st.st_size, st.st_mtime, FPS)).encode("utf-8")).hexdigest()[:16]
        except OSError:
            emit({"msg": "клип «%s» не найден" % name})
            continue
        d = (Path(cache) if cache else Path(out) / "_clips") / h
        fr = sorted(d.glob("*.jpg")) if (d / "done").exists() else []
        if not fr:
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
            d.mkdir(parents=True, exist_ok=True)
            emit({"msg": "Готовлю кадры клипа «%s»…" % name})
            r = run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-t", "300", "-vf", "fps=%d,scale='min(960,iw)':-2" % FPS,
                     "-q:v", "4", str(d / "%05d.jpg")])
            fr = sorted(d.glob("*.jpg"))
            if not fr:
                emit({"msg": "клип «%s» не прочитался" % name})
                continue
            (d / "done").write_text("ok")
        res[name] = [str(f) for f in fr]
    return res


# ================================================================ запуск кода сцены
def load_scene(src, W, H, FPS):
    check_code(src)
    G = {"__builtins__": SAFE_BUILTINS, "__name__": "scene",
         "W": W, "H": H, "FPS": FPS, "math": math, "random": random, "np": np,
         "clamp": clamp, "lerp": lerp, "seg": seg, "wave": wave, "hexc": hexc,
         "ease_in": ease_in, "ease_out": ease_out, "ease_in_out": ease_in_out, "back_out": back_out,
         "elastic_out": elastic_out, "bounce_out": bounce_out, "pi": math.pi, "sin": math.sin, "cos": math.cos}
    exec(compile(src, "<сцена>", "exec"), G)
    G["W"], G["H"], G["FPS"] = W, H, FPS
    return G


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name.split(".")[0] not in ALLOWED_IMPORTS:
        raise ImportError("импорт «%s» запрещён" % name)
    return __import__(name, globals, locals, fromlist, level)


import builtins as _b
SAFE_BUILTINS = {k: getattr(_b, k) for k in (
    "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int", "isinstance", "len", "list",
    "map", "max", "min", "pow", "range", "reversed", "round", "set", "sorted", "str", "sum", "tuple", "zip",
    "print", "divmod", "frozenset", "hash", "iter", "next", "slice", "chr", "ord", "Exception", "ValueError",
    "IndexError", "KeyError", "ZeroDivisionError", "TypeError", "object", "property", "staticmethod",
    "classmethod", "super", "type", "callable", "hasattr", "format", "complex", "bytes", "repr", "True", "False", "None")
    if hasattr(_b, k)}
SAFE_BUILTINS["__import__"] = _safe_import
SAFE_BUILTINS["__build_class__"] = _b.__build_class__


def scene_trace(e):
    """Текст ошибки с номером строки в коде сцены."""
    tb = traceback.extract_tb(e.__traceback__)
    rows = [f for f in tb if f.filename == "<сцена>"]
    where = ("строка %d (%s)" % (rows[-1].lineno, rows[-1].name)) if rows else ""
    return ("%s: %s %s" % (type(e).__name__, e, where)).strip()


NARRATOR = {"narrator", "диктор", "автор", "рассказчик", "voice", "voiceover", "vo", "дауыс", "диктор_kk", "off"}


def auto_check(c, t, im):
    """Автопроверка кадра превью: находит типичные дефекты, чтобы ИИ сразу их исправил."""
    W, H, out = c.W, c.H, []
    a = np.asarray(im.convert("L"), np.float32)
    if a.mean() < 16:
        out.append("кадр почти чёрный (средняя яркость %d из 255) — добавь свет/фон" % a.mean())
    elif a.std() < 5:
        out.append("кадр пустой/однотонный — ничего не видно")
    # текст
    subs = [b for s_, b, sb in c._texts if sb]
    boxes = [(s_, b) for s_, b, sb in c._texts if not sb]
    if subs:
        boxes.append(("субтитры", [min(b[0] for b in subs), min(b[1] for b in subs), max(b[2] for b in subs), max(b[3] for b in subs)]))
    for s_, b in boxes:
        if b[0] < -3 or b[1] < -3 or b[2] > W + 3 or b[3] > H + 3:
            out.append("текст «%s» вылезает за край кадра" % s_)
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            (s1, b1), (s2, b2) = boxes[i], boxes[j]
            if s1 == s2:
                continue
            iw = min(b1[2], b2[2]) - max(b1[0], b2[0])
            ih = min(b1[3], b2[3]) - max(b1[1], b2[1])
            ar = min((b1[2] - b1[0]) * (b1[3] - b1[1]), (b2[2] - b2[0]) * (b2[3] - b2[1]))
            if iw > 0 and ih > 0 and ar > 0 and iw * ih > 0.2 * ar:
                out.append("тексты «%s» и «%s» налезают друг на друга" % (s1, s2))
    # 3D-персонажи
    hs = c._gl_heroes
    for h in hs:
        p = h["p"]
        if p is None:
            out.append("3D-персонаж «%s» за камерой (не виден)" % h["name"])
            continue
        if not (-0.02 * W < p[0] < 1.02 * W and -0.02 * H < p[1] < 1.02 * H):
            out.append("3D-персонаж «%s» за краем кадра" % h["name"])
        elif p[0] < 0.06 * W or p[0] > 0.94 * W:
            out.append("3D-персонаж «%s» обрезан краем кадра" % h["name"])
        if 0 < h["r"] < 0.022 * min(W, H):
            out.append("3D-персонаж «%s» слишком мелкий — придвинь камеру" % h["name"])
    for s_, b in boxes:                       # текст поверх лица 3D-персонажа
        for h in hs:
            p = h["p"]
            if p and h["r"] > 0:
                fx, fy, fr = p[0], p[1], h["r"] * 0.7
                nx, ny = min(max(fx, b[0]), b[2]), min(max(fy, b[1]), b[3])
                if math.hypot(fx - nx, fy - ny) < fr:
                    out.append("текст «%s» закрывает лицо персонажа «%s»" % (s_, h["name"]))
    for i in range(len(hs)):
        for j in range(i + 1, len(hs)):
            p1, p2 = hs[i]["p"], hs[j]["p"]
            if p1 and p2 and math.hypot(p1[0] - p2[0], p1[1] - p2[1]) < 0.55 * (hs[i]["r"] + hs[j]["r"]):
                out.append("3D-персонажи «%s» и «%s» загораживают друг друга" % (hs[i]["name"], hs[j]["name"]))
    # губы: кто говорит в эту секунду и связан ли рот с голосом
    for ln in c._lines:
        who = ln.get("who")
        if not who or str(who).lower() in NARRATOR or not (ln["t"] + 0.05 <= t <= ln["t"] + ln["dur"] - 0.05):
            continue
        if who not in c._vcalls and not any(h["name"] == who for h in hs):
            out.append("говорит «%s», но рот персонажа не связан с голосом (mouth=c.voice(t, \"%s\") или g.hero(..., who=\"%s\")); "
                       "если «%s» — закадровый голос, назови его who=\"narrator\"" % (who, who, who, who))
    seen, res = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res[:8]


def run_job(job, emit=lambda d: print(json.dumps(d, ensure_ascii=False), flush=True)):
    """job: code_path, out_dir, mode (preview|full), W, H, FPS, app_dir, images {имя: путь}, max_seconds."""
    try:
        return _run_job(job, emit)
    finally:
        if "ai_gl" in sys.modules:
            sys.modules["ai_gl"]._Bridge.close()


def _run_job(job, emit):
    t_start = time.time()
    src = Path(job["code_path"]).read_text(encoding="utf-8")
    out = Path(job["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    W, H, FPS = int(job.get("W", 720)), int(job.get("H", 1280)), int(job.get("FPS", 30))
    W, H = max(160, min(W, 3840)) // 2 * 2, max(160, min(H, 3840)) // 2 * 2
    FPS = max(10, min(FPS, 60))
    app_dir = Path(job.get("app_dir") or HERE)
    try:
        G = load_scene(src, W, H, FPS)
    except CodeError as e:
        return emit({"ok": False, "stage": "check", "error": str(e)})
    except Exception as e:
        return emit({"ok": False, "stage": "load", "error": scene_trace(e)})
    frame = G.get("frame")
    if not callable(frame):
        return emit({"ok": False, "stage": "load", "error": "нет функции frame(t, c)"})
    dur = float(G.get("DURATION", 10) or 10)
    lines = norm_voice(G.get("VOICE"))
    c = Canvas(W, H, app_dir / "fonts", job.get("images") or {}, ss=int(job.get("ss", 2)))
    c._fps = FPS
    c._s3d_scale = float(job.get("s3d_scale") or (0.5 if job.get("mode") == "preview" else 0.75))
    c._gl_scale = float(job.get("gl_scale") or (0.75 if job.get("mode") == "preview" else 1.0))
    c._check = job.get("mode") == "preview"
    # кадры готовим только для клипов, которые упомянуты в коде (длинный ролик-пример не режем зря)
    used = {k: v for k, v in (job.get("clips") or {}).items() if k in src or re.sub(r"\d+$", "", k) + "%" in src}
    c._clips = prep_clips(used, out, FPS, emit, job.get("clip_cache"))
    afiles = job.get("audio_files") or {}
    bpm, mvol = G.get("MUSIC_BPM"), G.get("MUSIC_VOLUME")
    work = out / "_audio"
    work.mkdir(exist_ok=True)
    mode = job.get("mode", "full")
    audio = None
    # голос нужен и для превью (тайминги губ и субтитров), но без сети превью не должно падать
    if mode == "full":
        audio = build_audio(lines, G.get("SFX"), G.get("MUSIC"), dur, app_dir, work, emit, afiles, bpm, mvol)
        end = max([ln["t"] + ln["dur"] for ln in lines] or [0]) + 0.6
        if end > dur:
            dur = min(end, float(job.get("max_seconds", 900)))
            emit({"msg": "длительность увеличена до %.1f с, чтобы реплика не обрезалась" % dur})
            audio = build_audio(lines, G.get("SFX"), G.get("MUSIC"), dur, app_dir, work, emit, afiles, bpm, mvol)
    else:
        for ln in lines:
            wav = work / ("v%02d.wav" % ln["i"])
            if ln.get("audio") and ln["audio"] in afiles:      # кусок вашей озвучки режем заново (код мог поменять from/to)
                try:
                    _to_wav(afiles[ln["audio"]]["path"], wav, ln.get("from"), ln.get("to"))
                except Exception:
                    pass
            env, d = wav_env(wav) if wav.exists() else (None, 0)
            ln["env"], ln["dur"], ln["rate"] = env, (d or max(0.8, len(ln["text"]) / 14.0)), 100
            if ln.get("audio") and not ln["text"] and ln["audio"] in afiles:
                off = float(ln.get("from") or 0)
                ln["subs"] = [(ln["t"] + a - off, ln["t"] + b - off, tx) for a, b, tx in afiles[ln["audio"]].get("segments") or [] if b > off]
    dur = max(0.5, min(dur, float(job.get("max_seconds", 900))))
    c._lines = lines

    def draw(t):
        c.t = t
        c.new()
        frame(t, c)
        return c.result()

    if mode == "preview":
        times = job.get("times") or [0.15, dur * 0.2, dur * 0.4, dur * 0.6, dur * 0.8, max(0.0, dur - 0.1)]
        times = [min(max(0.0, float(t_)), max(0.0, dur - 0.05)) for t_ in times][:12]
        shots, checks = [], []
        for i, t in enumerate(times):
            try:
                im = draw(t)
                shots.append((t, im))
                checks += ["t=%.1f с: %s" % (t, x) for x in auto_check(c, t, im)]
            except Exception as e:
                return emit({"ok": False, "stage": "frame", "t": round(t, 2), "error": scene_trace(e)})
        sheet = contact_sheet(shots, c)
        sp = out / "preview.jpg"
        sheet.save(sp, quality=88)
        singles = []
        for i, (t, im) in enumerate(shots):
            pth = out / ("pv_%02d.jpg" % i)
            im.save(pth, quality=86)
            singles.append([round(t, 2), str(pth)])
        return emit({"ok": True, "preview": str(sp), "frames": singles, "duration": dur, "checks": checks[:16],
                     "secs": round(time.time() - t_start, 1)})

    n = int(round(dur * FPS))
    vid = out / "video.mp4"
    tmp = out / "video_tmp.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-map", "0:v"] + (["-map", "1:a", "-c:a", "aac", "-b:a", "192k"] if audio else []) + \
           ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-t", "%.3f" % dur, str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
    first = None
    try:
        for i in range(n):
            t = i / float(FPS)
            try:
                im = draw(t)
            except Exception as e:
                p.stdin.close()
                p.kill()
                return emit({"ok": False, "stage": "frame", "t": round(t, 2), "error": scene_trace(e)})
            if first is None and t >= min(1.0, dur / 3):
                first = im.copy()
            p.stdin.write(im.tobytes())
            if i % max(1, FPS // 2) == 0:
                emit({"p": 0.05 + 0.93 * i / n, "msg": "кадр %d из %d" % (i, n)})
        p.stdin.close()
        err = p.stderr.read().decode("utf-8", "replace")
        if p.wait() != 0:
            return emit({"ok": False, "stage": "encode", "error": "FFmpeg: " + err[-400:]})
    except BrokenPipeError:
        return emit({"ok": False, "stage": "encode", "error": "FFmpeg: " + p.stderr.read().decode("utf-8", "replace")[-400:]})
    if vid.exists():
        vid.unlink()
    tmp.rename(vid)
    thumb = out / "thumb.jpg"
    (first or draw(0.0)).save(thumb, quality=88)
    emit({"ok": True, "video": str(vid), "thumb": str(thumb), "duration": round(dur, 2), "W": W, "H": H,
          "secs": round(time.time() - t_start, 1), "p": 1.0})


def contact_sheet(shots, c):
    """Лист 3×2 кадров с подписью времени (для проверки ИИ и для превью в программе)."""
    tw = 360 if c.H >= c.W else 480
    th = int(tw * c.H / c.W)
    cols = 3
    rows = (len(shots) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * 8, rows * (th + 30) + 8), (20, 20, 24))
    d = ImageDraw.Draw(sheet)
    f = c.font(20, "bold")
    for k, (t, im) in enumerate(shots):
        x = 8 + (k % cols) * (tw + 8)
        y = 8 + (k // cols) * (th + 30)
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y + 26))
        d.text((x, y + 2), "t = %.1f с" % t, font=f, fill=(232, 185, 49))
    return sheet


def main():
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    try:
        import ffmpeg_fix
        ffmpeg_fix.ensure_path(job.get("home"))
    except Exception:
        pass
    try:
        run_job(job)
    except Exception as e:
        print(json.dumps({"ok": False, "stage": "engine", "error": "%s: %s" % (type(e).__name__, e),
                          "trace": traceback.format_exc()[-1500:]}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
