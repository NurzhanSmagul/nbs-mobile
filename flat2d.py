# -*- coding: utf-8 -*-
"""NBS LONG VIDEO: плоская векторная 2D-рисовка для длинных роликов (подъезд, квартира, улица, толпа зомби).
Всё рисуется кодом: персонажи (герои, зомби, массовка), фоны, камера, HUD, звуки, озвучка со ртами в такт.
Данные сцен — обычный JSON (см. SCHEMA ниже); код, пришедший от ИИ, никогда не выполняется: ИИ отдаёт только JSON, он проверяется validate()."""
import colorsys
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 720
S = 3                     # суперсэмплинг персонажей
_FONT = None


def _fontfile():
    global _FONT
    if _FONT is None:
        for p in (os.path.join(os.path.dirname(HERE), "fonts", "DejaVuSans-Bold.ttf"), os.path.join(HERE, "fonts", "DejaVuSans-Bold.ttf"),
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf",
                  "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
            if os.path.exists(p):
                _FONT = p
                break
        else:
            _FONT = ""
    return _FONT


_FC = {}


def font(size):
    if size not in _FC:
        f = _fontfile()
        _FC[size] = ImageFont.truetype(f, size) if f else ImageFont.load_default()
    return _FC[size]


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


# =====================================================================  ПЕРСОНАЖИ
SKIN = (240, 200, 160)
SKIN_Z = (160, 184, 140)
LOOK_KEYS = {"top", "legs", "hat", "hatc", "hair", "bun", "beard", "skirt", "pack", "wide", "head", "skin", "cane", "tie", "zombie", "blood", "scale", "gender", "kind", "note"}

ROSTER = {   # герои и зомби по умолчанию (оригинальные, в стиле референса)
    "Арман": dict(kind="hero", gender="m", top=(200, 150, 60), legs=(70, 100, 150), hat="beanie", hatc=(190, 70, 60), pack=(70, 90, 60), note="главный герой"),
    "Дана": dict(kind="hero", gender="f", top=(60, 130, 130), legs=(60, 60, 80), hair=(40, 30, 35), bun=True, scale=.95, note="соседка, медик"),
    "Бауржан": dict(kind="hero", gender="m", top=(130, 130, 140), legs=(60, 70, 60), hair=(50, 40, 40), beard=(60, 44, 38), wide=1.25, head=1.05, scale=1.05, note="сосед, строитель"),
    "Роза апай": dict(kind="hero", gender="f", top=(150, 100, 160), legs=(60, 60, 60), skirt=(110, 80, 120), hair=(200, 200, 205), bun=True, cane=True, scale=.87, note="бабушка с 5 этажа"),
    "Ержан": dict(kind="hero", gender="m", top=(225, 190, 70), legs=(80, 90, 120), hat="hood", hatc=(225, 190, 70), pack=(190, 80, 70), scale=.7, note="мальчик, 10 лет"),
    "Офисный": dict(kind="zombie", gender="m", zombie=True, top=(225, 225, 225), tie=(70, 70, 90), legs=(60, 60, 70), hair=(60, 50, 45), blood=True, note="медленный зомби"),
    "Бегун": dict(kind="zombie", gender="m", zombie=True, top=(120, 80, 70), legs=(60, 70, 100), hat="hood", hatc=(120, 80, 70), blood=True, note="быстрый зомби"),
    "Толстяк": dict(kind="zombie", gender="m", zombie=True, top=(90, 120, 90), legs=(70, 70, 60), wide=1.6, head=1.1, scale=1.05, blood=True, note="тяжёлый зомби"),
    "Военный": dict(kind="zombie", gender="m", zombie=True, top=(100, 112, 80), legs=(80, 90, 70), hat="cap", hatc=(70, 82, 60), blood=True, note="зомби в каске"),
    "Повар": dict(kind="zombie", gender="m", zombie=True, top=(240, 240, 235), legs=(50, 50, 55), hat="cap", hatc=(245, 245, 240), blood=True, note="зомби из кафе"),
}
_PAL_TOP = [(190, 90, 80), (80, 110, 160), (200, 170, 70), (90, 140, 120), (210, 130, 80), (120, 120, 125), (70, 90, 100), (170, 70, 90), (150, 100, 150)]
_PAL_LEG = [(60, 70, 100), (70, 70, 70), (90, 80, 60), (60, 70, 60)]
_PAL_HAIR = [None, (50, 40, 35), (110, 80, 50), (190, 190, 195), (30, 26, 30)]


def _rr(d, b, r, f):
    d.rounded_rectangle(b, r, fill=f)


def _limb(d, a, b, w, col):
    d.line([a, b], fill=col, width=int(w))
    for p in (a, b):
        d.ellipse((p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=col)


def draw_person(P, Hh=300):
    """человечек на прозрачном слое (смотрит вправо). P: look + поза (arms, gait, mouth, open, rot, face_dx, lean_head)"""
    Wd = int(Hh * 1.6)
    L = Image.new("RGBA", (Wd * S, int(Hh * 1.15) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    k = Hh * S
    cx = Wd * S / 2
    fy = Hh * 1.1 * S
    z = P.get("zombie")
    skin = SKIN_Z if z else tuple(P.get("skin") or SKIN)
    r = .105 * k * P.get("head", 1.0)
    hipy = fy - .44 * k
    shy = fy - k + 2 * r + .02 * k
    wide = P.get("wide", 1.0)
    tw = .17 * k * wide
    lc, sc = tuple(P["legs"]), tuple(P["top"])
    shoe = (50, 42, 40)
    sp = .05 * k
    for sx in (-1, 1):
        top = (cx + sx * .035 * k * wide, hipy)
        foot = (cx + sx * sp, fy - .02 * k)
        if P.get("gait"):
            ph, am = P["gait"]
            q = ph + (0 if sx < 0 else math.pi)
            foot = (cx + math.sin(q) * .11 * k * am, fy - .02 * k - max(0.0, math.cos(q)) * .04 * k * am)
        if P.get("skirt"):
            foot = (foot[0] * .5 + (cx + sx * .04 * k) * .5, foot[1])
        _limb(d, top, foot, .05 * k, lc)
        d.ellipse((foot[0] - .05 * k + sx * .01 * k, foot[1] - .015 * k, foot[0] + .06 * k + sx * .01 * k, foot[1] + .03 * k), fill=shoe)
    if P.get("skirt"):
        d.polygon([(cx - tw / 2, hipy - .06 * k), (cx + tw / 2, hipy - .06 * k), (cx + tw * .9, fy - .1 * k), (cx - tw * .9, fy - .1 * k)], fill=tuple(P["skirt"]))
    if P.get("pack"):
        _rr(d, (cx - tw / 2 - .06 * k, shy + .02 * k, cx - tw / 2 + .02 * k, hipy - .03 * k), 18, tuple(P["pack"]))
    _rr(d, (cx - tw / 2, shy, cx + tw / 2, hipy + .02 * k), int(.05 * k), sc)
    if P.get("tie"):
        d.polygon([(cx - .012 * k, shy + .005 * k), (cx + .012 * k, shy + .005 * k), (cx + .02 * k, shy + .12 * k), (cx, shy + .14 * k), (cx - .02 * k, shy + .12 * k)], fill=tuple(P["tie"]))
    sh_l = (cx - tw / 2 + .012 * k, shy + .03 * k)
    sh_r = (cx + tw / 2 - .012 * k, shy + .03 * k)
    al = P.get("arms", (-12, 12))
    ln = .21 * k
    for sh_, ang in ((sh_l, al[0]), (sh_r, al[1])):
        a = math.radians(ang)
        end = (sh_[0] + math.sin(a) * ln, sh_[1] + math.cos(a) * ln)
        _limb(d, sh_, end, .038 * k, sc)
        d.ellipse((end[0] - .022 * k, end[1] - .022 * k, end[0] + .022 * k, end[1] + .022 * k), fill=skin)
    if P.get("cane"):
        d.line([(cx + tw * .6, shy + .22 * k), (cx + tw * .7, fy)], fill=(110, 80, 50), width=int(.016 * k))
    hy = fy - k + r
    cxh = cx + P.get("lean_head", 0) * k
    d.ellipse((cxh - r, hy - r, cxh + r, hy + r), fill=skin)
    hair = P.get("hair")
    if hair:
        d.pieslice((cxh - r * 1.02, hy - r * 1.02, cxh + r * 1.02, hy + r * 1.02), 180, 360, fill=tuple(hair))
    if P.get("bun") and hair:
        d.ellipse((cxh - r * .35, hy - r * 1.35, cxh + r * .35, hy - r * .75), fill=tuple(hair))
    hat, hc = P.get("hat"), tuple(P.get("hatc") or (150, 60, 60))
    if hat == "beanie":
        d.pieslice((cxh - r * 1.06, hy - r * 1.12, cxh + r * 1.06, hy + r * .85), 180, 360, fill=hc)
        _rr(d, (cxh - r * 1.08, hy - r * .35, cxh + r * 1.08, hy - r * .12), 8, hc)
    elif hat == "cap":
        d.pieslice((cxh - r * 1.04, hy - r * 1.1, cxh + r * 1.04, hy + r * .8), 180, 360, fill=hc)
        _rr(d, (cxh - r * .1, hy - r * .35, cxh + r * 1.5, hy - r * .15), 8, hc)
    elif hat == "hood":
        d.ellipse((cxh - r * 1.18, hy - r * 1.18, cxh + r * 1.18, hy + r * 1.18), fill=hc)
        d.ellipse((cxh - r * .86, hy - r * .8, cxh + r * .86, hy + r * .95), fill=skin)
    ink = (40, 34, 36)
    ey = hy - r * .05
    fx = cxh + P.get("face_dx", 0) * r
    op = P.get("open")
    if z:
        for sx in (-1, 1):
            d.ellipse((fx + sx * r * .38 - r * .17, ey - r * .17, fx + sx * r * .38 + r * .17, ey + r * .17), fill=(235, 238, 225))
            d.ellipse((fx + sx * r * .38 - r * .07 + sx * r * .04, ey - r * .07, fx + sx * r * .38 + r * .07 + sx * r * .04, ey + r * .07), fill=ink)
        mo = .4 if op is None else .15 + .6 * op
        d.ellipse((fx - r * .25, ey + r * .38, fx + r * .25, ey + r * (.38 + mo)), fill=(70, 28, 30))
        if P.get("blood"):
            d.polygon([(fx - r * .1, ey + r * .72), (fx + r * .1, ey + r * .72), (fx + r * .16, ey + r * 1.9), (fx - r * .05, ey + r * 2.1)], fill=(170, 40, 40))
            d.ellipse((cx - tw * .3, shy + .08 * k, cx - tw * .05, shy + .16 * k), fill=(150, 36, 38))
        d.line([(fx - r * .65, ey - r * .42), (fx - r * .2, ey - r * .3)], fill=ink, width=int(r * .09))
        d.line([(fx + r * .65, ey - r * .42), (fx + r * .2, ey - r * .3)], fill=ink, width=int(r * .09))
    else:
        for sx in (-1, 1):
            d.ellipse((fx + sx * r * .4 - r * .09, ey - r * .09, fx + sx * r * .4 + r * .09, ey + r * .09), fill=ink)
        m = P.get("mouth", "flat")
        if op is not None:
            h_ = r * (.06 + .42 * op)
            d.ellipse((fx - r * .17, ey + r * .42, fx + r * .17, ey + r * .42 + h_ + 2), fill=ink)
        elif m == "smile":
            d.arc((fx - r * .25, ey + r * .15, fx + r * .25, ey + r * .6), 20, 160, fill=ink, width=int(r * .07))
        elif m == "scared":
            d.ellipse((fx - r * .13, ey + r * .35, fx + r * .13, ey + r * .7), fill=ink)
        else:
            d.line([(fx - r * .22, ey + r * .45), (fx + r * .22, ey + r * .45)], fill=ink, width=int(r * .07))
        up = .5 if m == "scared" else .4
        d.line([(fx - r * .62, ey - r * .3), (fx - r * .2, ey - r * up)], fill=ink, width=int(r * .06))
        d.line([(fx + r * .62, ey - r * .3), (fx + r * .2, ey - r * up)], fill=ink, width=int(r * .06))
    if P.get("beard"):
        d.chord((fx - r * .85, hy - r * .1, fx + r * .85, hy + r * 1.15), 10, 170, fill=tuple(P["beard"]))
    L = L.resize((L.width // S, L.height // S), Image.LANCZOS)
    if P.get("rot"):
        L = L.rotate(P["rot"], resample=Image.BICUBIC, center=(L.width // 2, int(Hh * 1.1)))
    return L, (L.width // 2, int(Hh * 1.1))


_SPR = {}


def sprite(P, Hh, flip=False):
    key = (json.dumps(P, sort_keys=True, default=list), int(Hh), flip)
    s = _SPR.get(key)
    if s is None:
        if len(_SPR) > 1500:
            _SPR.clear()
        L, c = draw_person(P, int(Hh))
        if flip:
            L = L.transpose(Image.FLIP_LEFT_RIGHT)
            c = (L.width - c[0], c[1])
        s = (L, c)
        _SPR[key] = s
    return s


def paste_person(img, P, x, feet, Hh, flip=False, shadow=True):
    L, (cx, fy) = sprite(P, Hh, flip)
    if shadow:
        sh = Image.new("RGBA", (max(8, int(Hh * .5)), max(4, int(Hh * .08))), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse((0, 0, sh.width - 1, sh.height - 1), fill=(0, 0, 0, 55))
        img.alpha_composite(sh, (int(x - sh.width / 2), int(feet - sh.height / 2)))
    img.alpha_composite(L, (int(x - cx), int(feet - fy))) if -L.width < x < W + L.width else None


# ----------------------------------------------------------- действия (позы)
ACTS = {"stand", "walk", "run", "reach", "scared", "point", "wave", "knock", "shamble", "lunge", "hands_up", "talk", "peek", "sit", "fall"}


def pose(look, act, tt, u, mood=None, talk=0.0):
    """tt — секунды сцены, u — доля сегмента 0..1. возвращает словарь позы поверх look"""
    P = {k: v for k, v in look.items() if k in LOOK_KEYS}
    z = bool(look.get("zombie"))
    P["arms"] = (-8, 10)
    if act == "walk" or (act == "run"):
        f = 1.9 if act == "walk" else 3.0
        ph = tt * 2 * math.pi * f
        am = 1.0 if act == "walk" else 1.5
        P["gait"] = (round(ph * 4 / (2 * math.pi)) * (2 * math.pi) / 4, am)       # 4 шага на цикл: кэшируется
        sw = 28 if act == "walk" else 50
        P["arms"] = (round(-math.sin(ph) * sw), round(math.sin(ph) * sw))
        if act == "run":
            P["rot"] = -8
    elif act == "reach":
        P["arms"] = (-8, round(10 + 60 * ease(u * 2)))
    elif act == "scared":
        P["arms"] = (-40, 80)
        mood = mood or "scared"
    elif act == "point":
        P["arms"] = (-8, 95)
    elif act == "wave":
        P["arms"] = (-8, round(150 + 20 * math.sin(tt * 9)))
    elif act == "knock":
        P["arms"] = (-8, round(80 + 12 * math.sin(tt * 14)))
    elif act == "hands_up":
        P["arms"] = (-150, 150)
        mood = mood or "scared"
    elif act == "shamble":
        ph = tt * 2 * math.pi * .8
        P["gait"] = (round(ph * 4 / (2 * math.pi)) * (2 * math.pi) / 4, .6)
        P["arms"] = (78, 94)
        P["rot"] = -6
        P["face_dx"] = .35
    elif act == "lunge":
        ph = tt * 2 * math.pi * 2.6
        P["gait"] = (round(ph * 4 / (2 * math.pi)) * (2 * math.pi) / 4, 1.3)
        P["arms"] = (84, 96)
        P["rot"] = -13
        P["face_dx"] = .35
    elif act == "peek":
        P["arms"] = (-8, 40)
        P["lean_head"] = .03
    if z and act in ("stand", "talk", "scared", "walk", "run", "peek", "point", "reach", "knock", "wave", "hands_up"):
        P.setdefault("face_dx", .35)
        if act in ("stand", "talk"):
            P["arms"] = (70, 88)
    elif not z:
        P["face_dx"] = .3
    if mood and not z:
        P["mouth"] = mood
    if talk > 0.02:
        P["open"] = round(min(1, talk) * 4) / 4
    return P


def random_look(name, kind="hero", gender=None, seed=None):
    """новый персонаж по имени (данные); пол/возраст угадываются по словам в имени"""
    rnd = random.Random(seed or int(hashlib.md5(name.encode("utf-8")).hexdigest()[:8], 16))
    n = name.lower()
    g = gender or ("f" if re.search(r"(а|я|ия)$|баб|мама|дочь|девоч|женщин|апай|тётя|девушк|медсестр|учительниц", n) and "дядя" not in n else "m")
    look = dict(kind=kind, gender=g, top=rnd.choice(_PAL_TOP), legs=rnd.choice(_PAL_LEG), hair=rnd.choice(_PAL_HAIR), note="создан автоматически")
    if re.search(r"зомби|мертвец|infected|ходячий|бегун", n):
        look.update(kind="zombie", zombie=True, blood=rnd.random() < .7)
    if re.search(r"баб|апай|старик|дед|пожил", n):
        look.update(hair=(200, 200, 205), scale=.9, cane=True)
        if g == "f":
            look.update(skirt=tuple(max(0, c - 30) for c in look["top"]), bun=True)
    if re.search(r"мальчик|ребёнок|ребенок|дети|сын|девочка|дочь|школьн", n):
        look.update(scale=.7, hat=rnd.choice(["hood", "beanie"]), hatc=look["top"], pack=rnd.choice(_PAL_TOP))
    if g == "f" and not look.get("bun") and look.get("hair") is None:
        look["hair"] = (40, 30, 35)
        look["bun"] = rnd.random() < .5
    if re.search(r"полиц|милиц|охран|солдат|военн|спас", n):
        look.update(hat="cap", hatc=(60, 76, 100), top=(70, 86, 112))
    if re.search(r"врач|доктор|медик|фельдшер", n):
        look.update(top=(235, 238, 240), legs=(80, 110, 130))
    if re.search(r"повар", n):
        look.update(top=(240, 240, 235), hat="cap", hatc=(245, 245, 240))
    if g == "m" and rnd.random() < .25:
        look["beard"] = (60, 44, 38)
    return look


def default_chars():
    return json.loads(json.dumps(ROSTER, default=list))


def clean_look(d):
    """проверка данных персонажа (из JSON ИИ или из файла): только известные поля, цвета RGB 0..255"""
    out = {}
    for k, v in (d or {}).items():
        if k not in LOOK_KEYS:
            continue
        if k in ("top", "legs", "hatc", "hair", "beard", "skirt", "pack", "tie", "skin"):
            if v is None:
                continue
            try:
                v = tuple(max(0, min(255, int(c))) for c in v)
                assert len(v) == 3
            except Exception:
                continue
        elif k in ("wide", "head", "scale"):
            try:
                v = max(.5, min(1.8, float(v)))
            except Exception:
                continue
        elif k == "hat":
            if v not in ("beanie", "cap", "hood", None):
                continue
        elif k in ("zombie", "blood", "bun", "cane"):
            v = bool(v)
        elif k == "gender":
            v = "f" if v == "f" else "m"
        elif k == "kind":
            v = v if v in ("hero", "zombie", "crowd") else "hero"
        elif k == "note":
            v = str(v)[:80]
        out[k] = v
    out.setdefault("top", (120, 120, 125))
    out.setdefault("legs", (60, 70, 100))
    return out


def character_sheet(chars, path, title="ПЕРСОНАЖИ"):
    """картинка-лист: герои, зомби и массовка"""
    names = list(chars)
    heroes = [n for n in names if not chars[n].get("zombie")]
    zoms = [n for n in names if chars[n].get("zombie")]
    rows = [("ГЕРОИ", heroes), ("ЗОМБИ", zoms)]
    per = 5
    parts = []
    for t, lst in rows:
        for i in range(0, max(len(lst), 1), per):
            parts.append((t if i == 0 else "", lst[i:i + per]))
    rh = 520
    img = Image.new("RGBA", (1920, rh * len(parts) + 520), (234, 220, 196, 255))
    d = ImageDraw.Draw(img)
    for ri, (t, lst) in enumerate(parts):
        y0 = ri * rh
        d.rectangle((0, y0 + rh - 70, 1920, y0 + rh), fill=(196, 170, 140))
        d.text((60, y0 + 24), t, font=font(50), fill=(70, 56, 48))
        gap = 1800 / per
        for i, n in enumerate(lst):
            x = 60 + gap * (i + .5)
            look = {k: v for k, v in chars[n].items() if k in LOOK_KEYS}
            P = pose(look, "stand", 0, 0)
            if look.get("zombie"):
                P["arms"] = (78, 94)
                P["rot"] = -6
            paste_person(img, P, x, y0 + 410, int(300 * look.get("scale", 1) * .95))
            d = ImageDraw.Draw(img)
            d.text((x - d.textlength(n, font=font(30)) / 2, y0 + 424), n, font=font(30), fill=(60, 48, 42))
            nt = str(chars[n].get("note", ""))[:28]
            d.text((x - d.textlength(nt, font=font(21)) / 2, y0 + 462), nt, font=font(21), fill=(110, 94, 84))
    y0 = rh * len(parts)
    d.rectangle((0, y0, 1920, y0 + 520), fill=(190, 166, 138))
    d.text((60, y0 + 24), "МАССОВКА: живые и зомби", font=font(50), fill=(70, 56, 48))
    rnd = random.Random(3)
    items = [(rnd.uniform(70, 1850), y0 + 400 + rnd.uniform(-30, 30), rnd.uniform(.9, 1.1), rnd.random() < .45) for _ in range(70)]
    for x, f, sz, zb in sorted(items, key=lambda t: t[1]):
        look = dict(top=rnd.choice(_PAL_TOP), legs=rnd.choice(_PAL_LEG), hair=rnd.choice(_PAL_HAIR), zombie=zb)
        P = pose(look, "stand", 0, 0)
        paste_person(img, P, x, f, int(150 * sz), flip=zb and rnd.random() < .5)
    img.convert("RGB").save(path)
    return path


# =====================================================================  ФОНЫ
def _grad(w, h, c1, c2):
    a = np.linspace(0, 1, h)[:, None, None]
    return Image.fromarray((np.array(c1)[None, None, :] * (1 - a) + np.array(c2)[None, None, :] * a).repeat(w, 1).astype(np.uint8))


def _vignette(im, strength=.65, dark=(60, 48, 56)):
    vg = Image.new("L", im.size, 0)
    ImageDraw.Draw(vg).ellipse((-im.width * .2, -im.height * .28, im.width * 1.2, im.height * 1.36), fill=255)
    vg = vg.filter(ImageFilter.GaussianBlur(150))
    return Image.composite(im, Image.new("RGB", im.size, dark), vg.point(lambda v: int(90 + v * strength)))


def _night(im, k=.45):
    ov = Image.new("RGB", im.size, (16, 20, 44))
    return Image.blend(im, ov, k)


def _windows(d, x0, y0, x1, y1, cols, rows, lit=.35, seed=1, day=True):
    rnd = random.Random(seed)
    cw, rh = (x1 - x0) / cols, (y1 - y0) / rows
    for r_ in range(rows):
        for c in range(cols):
            on = rnd.random() < lit
            col = (246, 224, 150) if on else ((200, 212, 224) if day else (36, 42, 64))
            d.rectangle((x0 + c * cw + cw * .18, y0 + r_ * rh + rh * .16, x0 + c * cw + cw * .82, y0 + r_ * rh + rh * .84), fill=col)


def _car(d, x, y, w, col, flip=False):
    h = w * .38
    d.rounded_rectangle((x, y - h * .62, x + w, y - h * .12), int(h * .15), fill=col)
    d.polygon([(x + w * .2, y - h * .62), (x + w * .32, y - h), (x + w * .7, y - h), (x + w * .84, y - h * .62)], fill=col)
    d.polygon([(x + w * .28, y - h * .64), (x + w * .36, y - h * .94), (x + w * .5, y - h * .94), (x + w * .5, y - h * .64)], fill=(190, 212, 222))
    d.polygon([(x + w * .53, y - h * .64), (x + w * .53, y - h * .94), (x + w * .68, y - h * .94), (x + w * .79, y - h * .64)], fill=(190, 212, 222))
    for cx_ in (x + w * .22, x + w * .78):
        d.ellipse((cx_ - h * .22, y - h * .34, cx_ + h * .22, y + h * .1), fill=(36, 34, 38))
        d.ellipse((cx_ - h * .09, y - h * .21, cx_ + h * .09, y - h * .03), fill=(150, 150, 150))


def _tree(d, x, y, r, col=(98, 140, 84)):
    d.rectangle((x - r * .12, y - r * .9, x + r * .12, y), fill=(96, 72, 52))
    d.ellipse((x - r, y - r * 2.1, x + r, y - r * .1), fill=col)


BG_NAMES = ("hall", "room", "street", "building", "shop", "stairs", "peephole", "black", "map")
BG_ALIASES = {"подъезд": "hall", "коридор": "hall", "прихожая": "hall", "дверь": "hall", "квартира": "room", "комната": "room", "кухня": "room", "ванная": "room",
              "улица": "street", "двор": "street", "город": "street", "дорога": "street", "дом": "building", "этаж": "building", "лифт": "building", "здание": "building",
              "магазин": "shop", "аптека": "shop", "склад": "shop", "лестница": "stairs", "лестничная": "stairs", "глазок": "peephole", "карта": "map", "чёрный": "black"}
_BGC = {}


def _floor_y(bg):
    return {"hall": 640, "room": 628, "street": 612, "shop": 640, "stairs": 640, "building": 640}.get(bg, 640)


def make_bg(name, night=False, opt=None):
    key = (name, night, json.dumps(opt or {}, sort_keys=True))
    if key in _BGC:
        return _BGC[key]
    im = _make_bg(name, night, opt or {})
    if len(_BGC) > 40:
        _BGC.clear()
    _BGC[key] = im
    return im


def _make_bg(name, night, opt):
    if name == "black":
        return Image.new("RGB", (W, H), (8, 8, 10))
    if name == "hall":
        im = Image.new("RGB", (W, H), (226, 208, 178))
        d = ImageDraw.Draw(im)
        for x in range(0, W, 160):
            d.rectangle((x, 0, x + 3, 640), fill=(216, 197, 166))
        d.rectangle((0, 560, W, 572), fill=(196, 172, 140))
        d.rectangle((0, 640, W, H), fill=(160, 128, 100))
        d.rectangle((0, 640, W, 648), fill=(132, 104, 80))
        for x in range(0, W, 120):
            d.line((x, 648, x - 60, H), fill=(146, 116, 90), width=2)
        d.rectangle((70, 150, 330, 162), fill=(110, 80, 56))
        for cx_, col in ((110, (120, 56, 54)), (190, (60, 96, 120)), (270, (96, 112, 70))):
            d.polygon([(cx_ - 36, 190), (cx_ + 36, 190), (cx_ + 46, 470), (cx_ - 46, 470)], fill=col)
            d.ellipse((cx_ - 8, 160, cx_ + 8, 178), fill=(80, 60, 44))
        d.ellipse((90, 612, 190, 640), fill=(70, 56, 50))
        d.ellipse((210, 616, 300, 640), fill=(52, 46, 46))
        d.ellipse((470, 190, 590, 380), fill=(190, 210, 214), outline=(110, 90, 70), width=8)
        d.line((500, 260, 540, 230), fill=(226, 240, 242), width=6)
        d.ellipse((1140, 70, 1230, 160), fill=(240, 236, 224), outline=(90, 72, 58), width=6)
        d.line((1185, 115, 1185, 85), fill=(60, 50, 44), width=4)
        d.line((1185, 115, 1208, 122), fill=(60, 50, 44), width=4)
        im = _vignette(im)
    elif name == "room":
        im = Image.new("RGB", (W, H), (214, 190, 150))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, W, 330), fill=(168, 200, 196))
        d.rectangle((0, 330, W, 628), fill=(222, 198, 156))
        d.rectangle((0, 628, W, H), fill=(150, 118, 92))
        # окно с городом
        d.rectangle((420, 90, 860, 440), fill=(160, 196, 226) if not night else (30, 38, 70))
        rnd = random.Random(4)
        for i in range(14):
            bx = 430 + i * 31
            bh = rnd.randint(60, 190)
            d.rectangle((bx, 440 - bh, bx + 27, 440), fill=(120, 140, 160) if not night else (22, 28, 52))
            if night:
                for yy in range(440 - bh + 10, 436, 22):
                    if rnd.random() < .5:
                        d.rectangle((bx + 6, yy, bx + 12, yy + 8), fill=(246, 224, 150))
        d.rectangle((420, 90, 860, 440), outline=(236, 228, 214), width=10)
        d.line((640, 90, 640, 440), fill=(236, 228, 214), width=8)
        d.line((420, 265, 860, 265), fill=(236, 228, 214), width=8)
        d.rectangle((380, 80, 420, 470), fill=(156, 92, 84))
        d.rectangle((860, 80, 900, 470), fill=(156, 92, 84))
        d.rectangle((430, 470, 850, 540), fill=(236, 232, 224))
        for x in range(440, 850, 28):
            d.line((x, 474, x, 536), fill=(210, 204, 196), width=3)
        d.rectangle((980, 330, 1260, 346), fill=(134, 98, 70))                        # стол
        d.rectangle((990, 346, 1000, 628), fill=(120, 88, 62))
        d.rectangle((1240, 346, 1250, 628), fill=(120, 88, 62))
        for i, c in enumerate(((220, 188, 90), (176, 80, 70), (96, 140, 110))):
            d.rectangle((1020 + i * 44, 270, 1054 + i * 44, 330), fill=c)
        d.ellipse((120, 70, 210, 160), fill=(240, 236, 224), outline=(90, 72, 58), width=6)
        d.line((165, 115, 165, 88), fill=(60, 50, 44), width=4)
        d.line((165, 115, 186, 122), fill=(60, 50, 44), width=4)
        d.rectangle((60, 340, 330, 560), fill=(110, 150, 150))                        # кухонный шкаф
        d.rectangle((60, 340, 330, 356), fill=(90, 126, 126))
        im = _vignette(im, .5)
    elif name == "street":
        im = _grad(W, 640, (162, 196, 226), (234, 222, 196)) if not night else _grad(W, 640, (24, 30, 58), (62, 58, 84))
        im = im.convert("RGB")
        im2 = Image.new("RGB", (W, H), (120, 120, 124))
        im2.paste(im, (0, 0))
        d = ImageDraw.Draw(im2)
        rnd = random.Random(int(opt.get("seed", 5)))
        x = -40
        while x < W:                                                       # дома
            w = rnd.randint(170, 280)
            h = rnd.randint(260, 440)
            col = rnd.choice([(212, 184, 150), (188, 168, 150), (176, 190, 176), (200, 160, 140), (166, 170, 188)])
            if night:
                col = tuple(int(c * .35) for c in col)
            d.rectangle((x, 560 - h, x + w, 560), fill=col)
            _windows(d, x + 12, 560 - h + 20, x + w - 12, 540, max(2, w // 46), max(2, h // 56), lit=.35 if night else .12, seed=x, day=not night)
            d.rectangle((x, 560 - h, x + w, 560 - h + 10), fill=tuple(max(0, c - 40) for c in col))
            x += w + rnd.randint(0, 20)
        d.rectangle((0, 560, W, 600), fill=(176, 168, 152) if not night else (60, 58, 66))      # тротуар
        d.rectangle((0, 600, W, H), fill=(112, 112, 118) if not night else (40, 42, 52))        # дорога
        d.rectangle((0, 596, W, 604), fill=(140, 134, 124) if not night else (50, 50, 60))
        for xx in range(40, W, 180):
            d.rectangle((xx, 668, xx + 90, 676), fill=(220, 214, 190) if not night else (120, 120, 112))
        for xx, c in ((120, (98, 140, 84)), (560, (110, 150, 90)), (1010, (92, 130, 80))):
            _tree(d, xx, 560, 58, c if not night else tuple(int(v * .35) for v in c))
        for xx, c in ((60, (84, 110, 150)), (330, (190, 76, 70)), (740, (200, 196, 180)), (1030, (72, 120, 96))):
            _car(d, xx, 590, 190, c if not night else tuple(int(v * .45) for v in c))
        im = im2
        if night:
            im = _night(im, .25)
        im = _vignette(im, .75, (40, 40, 50))
    elif name == "building":
        im = Image.new("RGB", (W, H), (200, 186, 160))
        d = ImageDraw.Draw(im)
        floors = int(opt.get("floors", 9))
        fh = (H - 80) / floors
        d.rectangle((560, 30, 1220, H - 40), fill=(226, 208, 170))
        d.rectangle((560, 30, 760, H - 40), fill=(60, 46, 40))
        for f_ in range(floors):
            y = 30 + f_ * fh
            pts = [(570, y + fh), (750, y + fh * .5), (570, y)]
            d.line(pts, fill=(176, 90, 60), width=6)                       # лестничные зигзаги
            _windows(d, 780, y + 8, 1210, y + fh - 8, 4, 1, lit=.5, seed=f_ + 3)
            d.line((560, y + fh, 1220, y + fh), fill=(176, 160, 130), width=3)
            d.text((520, y + fh * .3), str(floors - f_), font=font(26), fill=(120, 96, 80))
        d.rectangle((650, 30, 676, H - 40), fill=(40, 34, 32))              # шахта лифта
        im = _vignette(im, .8)
    elif name == "shop":
        im = Image.new("RGB", (W, H), (200, 196, 190))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 640, W, H), fill=(150, 146, 140))
        rnd = random.Random(8)
        for sx in (40, 440, 840):
            d.rectangle((sx, 120, sx + 380, 640), fill=(120, 110, 100))
            for r_ in range(4):
                yy = 150 + r_ * 120
                d.rectangle((sx + 10, yy + 90, sx + 370, yy + 100), fill=(90, 80, 70))
                bx = sx + 18
                while bx < sx + 350:
                    bw = rnd.randint(26, 48)
                    bh = rnd.randint(50, 86)
                    d.rectangle((bx, yy + 90 - bh, bx + bw, yy + 90), fill=rnd.choice([(190, 80, 70), (80, 110, 170), (210, 180, 80), (100, 160, 120), (160, 110, 170)]))
                    bx += bw + 4
        d.rounded_rectangle((560, 40, 720, 90), 8, fill=(70, 160, 90))
        d.text((590, 52), "ВЫХОД", font=font(26), fill=(255, 255, 255))
        im = _vignette(im, .75, (30, 30, 36))
    elif name == "stairs":
        im = Image.new("RGB", (W, H), (150, 154, 160))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 640, W, H), fill=(110, 112, 118))
        d.rectangle((0, 636, W, 648), fill=(90, 92, 98))
        for i in range(14):
            d.polygon([(700 + i * 40, 640 - i * 30), (740 + i * 40, 640 - i * 30), (740 + i * 40, 640), (700 + i * 40, 640)], fill=(130 + i * 2, 134 + i * 2, 140 + i * 2))
        d.line((700, 560, 1240, 140), fill=(70, 70, 76), width=8)
        d.rectangle((120, 150, 300, 640), fill=(120, 80, 60))
        d.rectangle((136, 168, 284, 620), outline=(100, 66, 50), width=6)
        d.rectangle((420, 150, 600, 640), fill=(120, 80, 60))
        d.rectangle((436, 168, 584, 620), outline=(100, 66, 50), width=6)
        d.rectangle((0, 0, W, 110), fill=(126, 130, 136))
        im = _vignette(im, .7, (40, 42, 50))
    elif name == "map":
        im = Image.new("RGB", (W, H), (30, 34, 40))
        d = ImageDraw.Draw(im)
        rnd = random.Random(11)
        for i in range(60):
            x, y = rnd.randint(0, W), rnd.randint(0, H)
            d.rectangle((x, y, x + rnd.randint(40, 140), y + rnd.randint(30, 100)), fill=(40 + rnd.randint(0, 14), 46 + rnd.randint(0, 14), 54 + rnd.randint(0, 14)))
        for pts in opt.get("route", [[.1, .8], [.4, .6], [.6, .5], [.85, .2]]):
            pass
        route = [(p[0] * W, p[1] * H) for p in opt.get("route", [[.1, .8], [.4, .6], [.6, .5], [.85, .2]])]
        d.line(route, fill=(230, 170, 60), width=6)
        for p in route:
            d.ellipse((p[0] - 10, p[1] - 10, p[0] + 10, p[1] + 10), fill=(230, 80, 60))
        return im
    else:
        im = Image.new("RGB", (W, H), (90, 90, 96))
    if night and name not in ("street",):
        im = _night(im, .5)
    return im


def _door_layer(shake=0.0, latch=False, x=790):
    L = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(L)
    x0, y0 = x + shake, 150
    d.rectangle((x0 - 18, y0 - 18, x0 + 238, 640), fill=(104, 74, 52))
    d.rectangle((x0, y0, x0 + 220, 640), fill=(142, 98, 66))
    d.rectangle((x0 + 24, y0 + 28, x0 + 196, y0 + 190), outline=(120, 82, 54), width=6)
    d.rectangle((x0 + 24, y0 + 230, x0 + 196, y0 + 440), outline=(120, 82, 54), width=6)
    d.ellipse((x0 + 100, y0 + 4, x0 + 120, y0 + 24), fill=(200, 196, 188), outline=(70, 60, 50), width=3)
    d.rounded_rectangle((x0 + 170, y0 + 250, x0 + 206, y0 + 262), 5, fill=(210, 206, 196))
    d.ellipse((x0 + 166, y0 + 242, x0 + 186, y0 + 272), fill=(190, 186, 176))
    d.rounded_rectangle((x0 + 150, y0 + 210, x0 + 170, y0 + 234), 4, fill=(120, 190, 120) if latch else (200, 70, 60))
    return L


# =====================================================================  ЭЛЕМЕНТЫ HUD
def _stroke_text(d, xy, txt, f, fill=(255, 255, 255), w=5):
    d.text(xy, txt, font=f, fill=fill, stroke_width=w, stroke_fill=(0, 0, 0))


def _wrap(d, txt, f, maxw):
    out, cur = [], ""
    for wd in txt.split():
        t = (cur + " " + wd).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            if cur:
                out.append(cur)
            cur = wd
    if cur:
        out.append(cur)
    return out[:3]


def hud_chip(img, clock, place):
    d = ImageDraw.Draw(img, "RGBA")
    w = max(d.textlength(clock, font=font(24)) + 150, d.textlength(place, font=font(18)) + 80)
    d.rounded_rectangle((30, 28, 30 + w, 86), 12, fill=(24, 22, 26, 215))
    d.ellipse((44, 46, 66, 68), outline=(230, 80, 70), width=3)
    d.line((55, 57, 55, 50), fill=(230, 80, 70), width=3)
    d.text((80, 36), clock, font=font(24), fill=(255, 255, 255))
    d.text((80, 64), place, font=font(18), fill=(190, 186, 180))


def hud_card(img, title, text, k):
    if k <= 0:
        return
    d = ImageDraw.Draw(img, "RGBA")
    w = max(620, int(d.textlength(text, font=font(46))) + 60)
    h = 130
    x = (W - w) // 2
    y = int(lerp(-160, 70, ease(k)))
    d.rounded_rectangle((x, y, x + w, y + h), 10, fill=(246, 244, 238, 245))
    d.rectangle((x, y, x + w, y + 30), fill=(190, 52, 46))
    d.text((x + 16, y + 3), title, font=font(18), fill=(255, 255, 255))
    d.text((x + (w - d.textlength(text, font=font(46))) / 2, y + 52), text, font=font(46), fill=(36, 32, 34))


def hud_label(img, x, y, text, k, color=(190, 52, 46)):
    if k <= 0:
        return
    d = ImageDraw.Draw(img, "RGBA")
    w = d.textlength(text, font=font(24)) + 36
    d.rounded_rectangle((x, y, x + w, y + 50), 10, fill=color + (int(235 * min(1, k * 3)),))
    d.text((x + 18, y + 10), text, font=font(24), fill=(255, 255, 255))


def hud_phone(img, lines, k):
    if k <= 0:
        return
    d = ImageDraw.Draw(img, "RGBA")
    x0, y0 = W // 2 - 190, int(lerp(H, 70, ease(k)))
    d.rounded_rectangle((x0, y0, x0 + 380, y0 + 640), 40, fill=(20, 22, 28, 250), outline=(60, 62, 70), width=6)
    d.rounded_rectangle((x0 + 18, y0 + 40, x0 + 362, y0 + 610), 24, fill=(36, 42, 56, 255))
    y = y0 + 60
    for i, (who, msg) in enumerate(lines[:5]):
        mine = who.lower() in ("я", "арман")
        w = min(300, d.textlength(msg, font=font(20)) + 30)
        bx = x0 + 340 - w if mine else x0 + 38
        d.rounded_rectangle((bx, y, bx + w, y + 52), 16, fill=(60, 120, 220, 255) if mine else (70, 76, 92, 255))
        d.text((bx + 15, y + 14), msg[:26], font=font(20), fill=(255, 255, 255))
        y += 68


def draw_peephole(look, tt, approach=0.0):
    im = Image.new("RGB", (W, H), (8, 8, 10))
    R = 300
    cx, cy = W // 2, H // 2
    inner = Image.new("RGB", (2 * R, 2 * R), (88, 84, 82))
    idr = ImageDraw.Draw(inner)
    idr.rectangle((0, 2 * R - 160, 2 * R, 2 * R), fill=(64, 58, 56))
    idr.rectangle((40, 0, 80, 2 * R), fill=(76, 72, 70))
    idr.ellipse((2 * R - 150, 20, 2 * R - 70, 90), fill=(210, 196, 120))
    sway = math.sin(tt * 2.2) * 4
    P = pose(look, "stand", tt, 0)
    P["rot"] = -5 + sway
    P["face_dx"] = 0
    zi, (zcx, zfy) = draw_person(P, int(470 + 80 * approach))
    zx = R + 30 + math.sin(tt * 2.2) * 22 + lerp(50, -20, ease(approach))
    inner.paste(zi, (int(zx - zcx), int(2 * R - 40 - zfy)), zi)
    m = Image.new("L", (2 * R, 2 * R), 0)
    ImageDraw.Draw(m).ellipse((0, 0, 2 * R - 1, 2 * R - 1), fill=255)
    vg = Image.new("L", (2 * R, 2 * R), 0)
    ImageDraw.Draw(vg).ellipse((40, 40, 2 * R - 40, 2 * R - 40), fill=255)
    vg = vg.filter(ImageFilter.GaussianBlur(60))
    inner = Image.composite(inner, Image.new("RGB", inner.size, (0, 0, 0)), vg)
    im.paste(inner, (cx - R, cy - R), m)
    ImageDraw.Draw(im).ellipse((cx - R - 10, cy - R - 10, cx + R + 10, cy + R + 10), outline=(30, 28, 30), width=14)
    return im


# =====================================================================  СЦЕНАРИЙ → ДАННЫЕ
SCHEMA_HELP = """Формат сцены (JSON). Все x, y, fx, fy — доли кадра 0..1. Время t — секунды от начала сцены.
{"title": "...", "characters": {"Имя": {"kind":"hero|zombie", "gender":"m|f", "top":[r,g,b], "legs":[r,g,b], "hat":"beanie|cap|hood", "hatc":[r,g,b], "hair":[r,g,b], "scale":0.7-1.1, "note":"..."}},
 "scenes": [{"bg":"hall|room|street|building|shop|stairs|peephole|map|black", "night":false, "dur":8, "clock":"08:14", "place":"день 1 · подъезд", "mood":"calm|tense|action|sad",
   "actors":[{"who":"Имя", "dir":1, "track":[{"t0":0,"t1":3,"x0":-0.1,"x1":0.5,"act":"walk"}, {"t0":3,"t1":8,"x":0.5,"act":"stand|talk|reach|scared|point|wave|knock|hands_up|run|shamble|lunge|peek", "mood":"flat|smile|scared"}]}],
   "crowd":{"n":40,"x0":0,"x1":1,"y":0.9,"zr":0.6,"dir":-1,"speed":0.05},
   "cam":{"type":"push|pull|pan_left|pan_right|follow|static|shake","z0":1.0,"z1":1.15,"fx":0.5,"fy":0.5,"follow":"Имя"},
   "voice":[{"who":"Диктор|Имя", "text":"..."}], "caps":[{"t0":0,"t1":3,"text":"..."}],
   "events":[{"t":4.5,"tag":"bang|knock|lock|crash|scream|groan|phone|whoosh|door|glass|radio"}],
   "card":{"t":6,"title":"ПРАВИЛО №1","text":"НЕ ОТКРЫВАЙ ДВЕРЬ"}, "labels":[{"t0":1,"t1":4,"x":0.7,"y":0.1,"text":"ЛИФТ ВСТАЛ"}],
   "phone":{"t0":1,"t1":5,"lines":[["Мама","Ты где?"],["Я","Дома"]]}, "floors":9}]}"""
BG_KEYS = [("подъезд", "hall"), ("коридор", "hall"), ("прихож", "hall"), ("дверь", "hall"), ("двер", "hall"), ("кухн", "room"), ("квартир", "room"), ("комнат", "room"), ("ванн", "room"),
           ("лифт", "building"), ("этаж", "building"), ("дом ", "building"), ("магазин", "shop"), ("аптек", "shop"), ("склад", "shop"), ("лестниц", "stairs"),
           ("улиц", "street"), ("двор", "street"), ("город", "street"), ("дорог", "street"), ("машин", "street"), ("толп", "street"), ("карт", "map"), ("глазок", "peephole")]
ACT_KEYS = [("стуч", "knock"), ("бежит", "run"), ("бегут", "run"), ("бежал", "run"), ("убег", "run"), ("идёт", "walk"), ("идет", "walk"), ("шагает", "walk"), ("входит", "walk"), ("выходит", "walk"), ("спускается", "walk"), ("поднимается", "walk"),
            ("тянется", "reach"), ("открывает", "reach"), ("берёт", "reach"), ("берет", "reach"), ("указывает", "point"), ("показывает", "point"), ("машет", "wave"), ("кричит", "scared"), ("испуг", "scared"), ("страш", "scared"), ("замирает", "stand"),
            ("прячется", "peek"), ("подглядывает", "peek"), ("смотрит в глазок", "peek"), ("поднимает руки", "hands_up")]
SFX_KEYS = [("стук", "knock"), ("удар", "bang"), ("бах", "bang"), ("грохот", "crash"), ("крик", "scream"), ("стон", "groan"), ("рык", "groan"), ("замок", "lock"), ("щелч", "lock"),
            ("телефон", "phone"), ("звонок", "phone"), ("стекл", "glass"), ("разбил", "glass"), ("радио", "radio"), ("скрип", "door")]


def _norm_name(n):
    return re.sub(r"\s+", " ", str(n or "").strip())


def fix_bg(name):
    name = str(name or "").lower().strip()
    if name in BG_NAMES:
        return name
    for k, v in BG_ALIASES.items():
        if k in name:
            return v
    return "room"


def plan_offline(text, chars=None, title="Ролик"):
    """сценарий → сцены без ключа ИИ: абзац = сцена; фон, герои, действия, звуки берутся по словам. Грубее, чем с Claude, но работает всегда.
    Реплики записываются как «Имя: текст». Остальное — голос диктора."""
    chars = chars if chars is not None else default_chars()
    cfg = {"title": title, "characters": chars, "scenes": []}
    names = {n.lower(): n for n in chars}
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    day, last_bg = 1, "room"
    for bi, b in enumerate(blocks):
        low = b.lower()
        voice, narr = [], []
        for ln in b.splitlines():
            m = re.match(r"^\s*([А-Яа-яЁёA-Za-z][^:\n]{1,24}):\s*(.+)$", ln)
            if m and not m.group(1).lower().startswith(("день", "место", "время", "фон", "сцена", "звук", "камера")):
                who = _norm_name(m.group(1))
                if who.lower() not in names:
                    chars[who] = random_look(who)
                    names[who.lower()] = who
                voice.append({"who": names[who.lower()], "text": m.group(2).strip()})
            else:
                narr.append(ln.strip())
        ntext = " ".join(x for x in narr if x)
        if ntext:
            voice.insert(0, {"who": "Диктор", "text": ntext})
        bg = last_bg
        mb = re.search(r"(?:фон|место):\s*(\S+)", low)
        if mb:
            bg = fix_bg(mb.group(1))
        else:
            for k, v in BG_KEYS:
                if k in low:
                    bg = v
                    break
        last_bg = bg
        md = re.search(r"день\s*(\d+)", low)
        if md:
            day = int(md.group(1))
        night = any(w in low for w in ("ночь", "ночью", "темно", "тёмн", "вечер"))
        present = []
        for ln_, n in names.items():
            stem = ln_[:max(4, len(ln_) - 2)]
            if stem in low and n not in present:
                present.append(n)
        for v in voice:
            if v["who"] != "Диктор" and v["who"] not in present:
                present.append(v["who"])
        zr = any(w in low for w in ("зомби", "толп", "орд", "мертвец"))
        if not present and bg not in ("map", "black", "building") and not zr:
            present = [n for n in chars if not chars[n].get("zombie")][:3]
        words = len(" ".join(v["text"] for v in voice).split())
        dur = max(5.0, min(16.0, words * .42 + 2.0))
        sc = {"bg": bg, "night": night, "dur": round(dur, 1), "clock": "%02d:%02d" % ((8 + bi // 6) % 24, (bi * 7) % 60), "place": "день %d" % day,
              "mood": "tense" if (night or zr) else "calm", "actors": [], "voice": voice, "events": []}
        sc["_src"] = b[:80]
        heroes = [n for n in present if not chars[n].get("zombie")][:3]
        zombs = [n for n in present if chars[n].get("zombie")][:2]
        slots = [.34, .6, .8]
        act = "stand"
        for k, a in ACT_KEYS:
            if k in low:
                act = a
                break
        for i, n in enumerate(heroes):
            xs = slots[i % 3] if len(heroes) > 1 else .5
            tr = [{"t0": 0, "t1": dur, "x": xs, "act": "talk" if any(v["who"] == n for v in voice) else "stand"}]
            if i == 0 and act in ("walk", "run"):
                tr = [{"t0": 0, "t1": dur * .45, "x0": -.1, "x1": xs, "act": act}, {"t0": dur * .45, "t1": dur, "x": xs, "act": "talk" if any(v["who"] == n for v in voice) else "stand"}]
            elif i == 0 and act in ("knock", "reach", "scared", "point", "wave", "hands_up", "peek"):
                tr = [{"t0": 0, "t1": dur * .4, "x": xs, "act": "stand"}, {"t0": dur * .4, "t1": dur, "x": xs, "act": act}]
            sc["actors"].append({"who": n, "dir": 1, "track": tr})
        for i, n in enumerate(zombs):
            sc["actors"].append({"who": n, "dir": -1, "track": [{"t0": 0, "t1": dur, "x0": 1.15, "x1": .75 - i * .12, "act": "shamble"}]})
        if zr and bg in ("street", "stairs", "hall"):
            sc["crowd"] = {"n": 36, "x0": 0, "x1": 1, "y": .93, "zr": .6, "dir": -1, "speed": .04}
        if bg == "building":
            sc["floors"] = 9
        for k, tag in SFX_KEYS:
            if k in low:
                sc["events"].append({"t": round(dur * .45, 1), "tag": tag})
                break
        sc["cam"] = {"type": ["push", "pan_right", "pull", "pan_left"][bi % 4], "z0": 1.0, "z1": 1.12, "fx": .5, "fy": .5}
        mr = re.search(r"правило\s*[№#]?\s*(\d+)[:.\s—-]+(.+)", b, re.I)
        if mr:
            sc["card"] = {"t": round(dur * .55, 1), "title": "ПРАВИЛО №%s" % mr.group(1), "text": mr.group(2).strip().upper()[:34]}
        cfg["scenes"].append(sc)
    return validate(cfg)[0]


def plan_with_claude(text, claude, chars=None, title="Ролик", log=print, chunk=5200):
    """сценарий → сцены через Claude (функция claude(system, user) -> text). Ответ — только JSON, проверяется validate()."""
    chars = chars if chars is not None else default_chars()
    system = ("Ты режиссёр плоской 2D-анимации. По сценарию верни ТОЛЬКО JSON без пояснений, строго по схеме. Не придумывай поля вне схемы. "
              "Каждая сцена 4–14 секунд. Все персонажи, у которых есть реплики или действия, должны быть в characters (можно новые, с цветами). "
              "Диктор — это закадровый голос (who: Диктор). Для каждой сцены расписывай движение: кто куда идёт, что делает, где камера, какие звуки.\n" + SCHEMA_HELP)
    cfg = {"title": title, "characters": dict(chars), "scenes": []}
    parts, cur = [], ""
    for para in re.split(r"\n\s*\n", text.strip()):
        if len(cur) + len(para) > chunk and cur:
            parts.append(cur)
            cur = ""
        cur += para + "\n\n"
    if cur.strip():
        parts.append(cur)
    for i, p in enumerate(parts):
        log("Claude раскладывает сценарий: часть %d из %d" % (i + 1, len(parts)))
        user = "Имеющиеся персонажи: %s\n\nСценарий (часть %d из %d):\n%s" % (", ".join(cfg["characters"]), i + 1, len(parts), p)
        raw = claude(system, user)
        js = _extract_json(raw)
        if not js:
            raise RuntimeError("Claude вернул не JSON (часть %d)" % (i + 1))
        for n, lk in (js.get("characters") or {}).items():
            n = _norm_name(n)
            if n and n not in cfg["characters"]:
                cfg["characters"][n] = clean_look(lk)
        cfg["scenes"] += js.get("scenes") or []
    return validate(cfg)[0]


def _extract_json(raw):
    raw = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if m:
        raw = m.group(1)
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(raw[a:b + 1])
    except Exception:
        return None


def validate(cfg):
    """приводит сцены к допустимым значениям; неизвестное чинит и записывает в отчёт. Возвращает (cfg, список_замечаний)"""
    rep = []
    cfg.setdefault("characters", {})
    cfg.setdefault("scenes", [])
    chars = cfg["characters"]
    for n in list(chars):
        chars[n] = clean_look(chars[n]) if "top" not in chars[n] or not isinstance(chars[n].get("top"), tuple) else chars[n]
        chars[n].setdefault("kind", "zombie" if chars[n].get("zombie") else "hero")
    for i, s in enumerate(cfg["scenes"], 1):
        bg = fix_bg(s.get("bg"))
        if bg != s.get("bg"):
            rep.append("сцена %d: фон «%s» заменён на «%s»" % (i, s.get("bg"), bg))
        s["bg"] = bg
        try:
            s["dur"] = max(2.0, min(40.0, float(s.get("dur", 8))))
        except Exception:
            s["dur"] = 8.0
        s.setdefault("actors", [])
        s.setdefault("events", [])
        s.setdefault("voice", [])
        if isinstance(s["voice"], dict):
            s["voice"] = [s["voice"]]
        if isinstance(s["voice"], str):
            s["voice"] = [{"who": "Диктор", "text": s["voice"]}]
        for a in s["actors"]:
            n = _norm_name(a.get("who"))
            a["who"] = n
            if n not in chars:
                chars[n] = random_look(n)
                rep.append("персонаж «%s» не был описан: создан автоматически" % n)
            a.setdefault("dir", -1 if chars[n].get("zombie") else 1)
            tr = a.get("track") or [{"t0": 0, "t1": s["dur"], "x": .5, "act": "stand"}]
            for sg in tr:
                if sg.get("act") not in ACTS:
                    rep.append("сцена %d: действие «%s» неизвестно, заменено на stand" % (i, sg.get("act")))
                    sg["act"] = "stand"
                sg["t0"] = float(sg.get("t0", 0))
                sg["t1"] = float(sg.get("t1", s["dur"]))
                if "x" in sg:
                    sg["x0"] = sg["x1"] = float(sg["x"])
                sg.setdefault("x0", .5)
                sg.setdefault("x1", sg["x0"])
            a["track"] = tr
        for v in s["voice"]:
            v["who"] = _norm_name(v.get("who") or "Диктор")
            v["text"] = str(v.get("text", "")).strip()
            if v["who"] != "Диктор" and v["who"] not in chars:
                chars[v["who"]] = random_look(v["who"])
                rep.append("говорящий «%s» не был описан: создан автоматически" % v["who"])
        s["voice"] = [v for v in s["voice"] if v["text"]]
        s.setdefault("cam", {"type": "push", "z0": 1.0, "z1": 1.1})
        if s["cam"].get("type") not in ("push", "pull", "pan_left", "pan_right", "follow", "static", "shake"):
            s["cam"]["type"] = "push"
    return cfg, rep


# =====================================================================  ЗВУК
SR = 44100
_SFX = {}


def _rng(tag):
    return np.random.default_rng(abs(hash(tag)) % (2 ** 31) if False else int(hashlib.md5(tag.encode()).hexdigest()[:8], 16))


def _noise(n, lp, rng):
    return np.convolve(rng.standard_normal(n), np.ones(lp) / lp, "same")


def sfx_sample(tag):
    if tag in _SFX:
        return _SFX[tag]
    r = _rng(tag)

    def env(n, dec):
        return np.exp(-np.arange(n) / SR * dec)

    def tone(dur, f0, f1, dec):
        n = int(dur * SR)
        t = np.arange(n) / SR
        f = f0 + (f1 - f0) * t / dur
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, dec)
    if tag == "step":
        n = int(.12 * SR)
        a = (_noise(n, 30, r) * env(n, 40) * .9 + tone(.12, 90, 50, 28) * .6)
    elif tag == "step_z":
        n = int(.2 * SR)
        a = _noise(n, 60, r) * env(n, 22) * .8 + tone(.2, 70, 40, 16) * .5
    elif tag in ("knock", "bang"):
        n = int(.5 * SR)
        a = _noise(n, 20, r) * env(n, 12) * 1.2 + tone(.5, 62, 38, 9) * 1.0
        if tag == "knock":
            a = a * .7
    elif tag == "crash":
        n = int(1.1 * SR)
        a = _noise(n, 6, r) * env(n, 4) * 1.0 + _noise(n, 40, r) * env(n, 6) * .8
    elif tag == "glass":
        n = int(.9 * SR)
        a = _noise(n, 3, r) * env(n, 9) * .8
    elif tag == "lock":
        n = int(.2 * SR)
        a = _noise(n, 4, r) * env(n, 60) * .9 + tone(.2, 320, 220, 40) * .4
    elif tag == "scream":
        n = int(1.2 * SR)
        t = np.arange(n) / SR
        a = np.sin(2 * np.pi * np.cumsum(620 + 380 * np.sin(2 * np.pi * 6 * t) + 260 * t) / SR) * np.minimum(1, t * 8) * env(n, 1.8) * .5
    elif tag == "groan":
        n = int(1.4 * SR)
        t = np.arange(n) / SR
        a = (np.sin(2 * np.pi * np.cumsum(95 + 30 * np.sin(2 * np.pi * 2 * t) - 20 * t) / SR) + .5 * _noise(n, 30, r)) * np.minimum(1, t * 6) * env(n, 1.4) * .5
    elif tag == "phone":
        n = int(1.0 * SR)
        t = np.arange(n) / SR
        a = (np.sin(2 * np.pi * 880 * t) * (np.sin(2 * np.pi * 8 * t) > 0)) * .4
    elif tag == "radio":
        n = int(1.5 * SR)
        a = _noise(n, 5, r) * .35 * (0.6 + .4 * np.sin(np.arange(n) / SR * 11))
    elif tag == "door":
        n = int(1.0 * SR)
        t = np.arange(n) / SR
        a = np.sin(2 * np.pi * np.cumsum(140 + 90 * np.sin(2 * np.pi * 3 * t)) / SR) * env(n, 3) * .3
    elif tag == "whoosh":
        n = int(.6 * SR)
        t = np.arange(n) / SR
        a = _noise(n, 40, r) * np.sin(np.pi * t / .6) * .6
    elif tag == "heart":
        n = int(.4 * SR)
        a = tone(.4, 58, 44, 14) * .7
        a[int(.14 * SR):] += tone(.4, 52, 40, 16)[:n - int(.14 * SR)] * .5
    else:
        a = np.zeros(int(.1 * SR))
    _SFX[tag] = a.astype(np.float32)
    return _SFX[tag]


def ambience(bg, night, n):
    r = np.random.default_rng(7)
    t = np.arange(n) / SR
    base = np.sin(2 * np.pi * 52 * t) * .035 * (0.6 + .4 * np.sin(2 * np.pi * .3 * t))
    if bg == "street":
        base += _noise(n, 300, r) * .06 * (0.7 + .3 * np.sin(2 * np.pi * .2 * t)) + _noise(n, 30, r) * .008
    elif bg == "room":
        tk = (np.sin(2 * np.pi * 1 * t) > .995).astype(float)
        base += np.convolve(tk, np.hanning(300), "same") * .15 + _noise(n, 400, r) * .02
    elif bg in ("shop", "building"):
        base += np.sin(2 * np.pi * 100 * t) * .012 + _noise(n, 200, r) * .02
    else:
        base += _noise(n, 500, r) * .02
    if night:
        base *= 1.2
    return base.astype(np.float32)


def music_pad(mood, n):
    t = np.arange(n) / SR
    ch = {"calm": [196, 247, 294], "tense": [82.4, 123.5, 130.8], "action": [110, 165, 220], "sad": [174.6, 207.7, 261.6]}.get(mood, [196, 247, 294])
    m = sum(np.sin(2 * np.pi * f * t) for f in ch) / len(ch) * .04 * (0.7 + .3 * np.sin(2 * np.pi * .15 * t))
    if mood in ("tense", "action"):
        per = .9 if mood == "tense" else .45
        pulse = (np.sin(2 * np.pi * t / per) > .97).astype(float)
        m += np.convolve(pulse, np.hanning(int(.12 * SR)), "same") * (.04 if mood == "tense" else .07) * np.sin(2 * np.pi * 55 * t)
    fi = np.minimum(1, t / 1.0) * np.minimum(1, (n / SR - t) / 1.0)
    return (m * fi).astype(np.float32)


def read_wav(path):
    """любой звук → float32 моно 44.1 кГц (через ffmpeg)"""
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768


def mouth_env(wav, fps, dur):
    """огибающая громкости → открытие рта 0..1 на каждый кадр"""
    n = int(dur * fps) + 1
    e = np.zeros(n, dtype=np.float32)
    hop = SR / fps
    for i in range(n):
        seg = wav[int(i * hop):int((i + 1) * hop)]
        if len(seg):
            e[i] = float(np.sqrt(np.mean(seg ** 2)))
    if e.max() > 0:
        e = np.clip(e / (np.percentile(e, 95) + 1e-6), 0, 1)
    sm = np.convolve(e, np.ones(2) / 2, "same")
    return sm


def write_wav(path, mono):
    st = np.stack([mono, mono * .98], 1)
    st = np.clip(st, -1, 1)
    with wave.open(path, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((st * 32767).astype(np.int16).tobytes())


# =====================================================================  ГОЛОСА
def suggest_voices(cfg, options):
    """options: {подпись: id} (из приложения). Для каждого говорящего — список подходящих голосов, лучший первым.
    Мужской/женский берётся из персонажа; диктору — самый «ровный» мужской голос."""
    speakers = []
    for s in cfg.get("scenes", []):
        for v in s.get("voice", []):
            if v["who"] not in speakers:
                speakers.append(v["who"])
    out = {}
    male = [k for k in options if re.search(r"муж|male|guy|dmitry|daulet|даулет|дмитр|kore|puck|charon|fenrir|onyx|echo|alloy|ash", k + options[k], re.I) and not re.search(r"жен|female", k, re.I)]
    fem = [k for k in options if re.search(r"жен|female|jenny|svetlana|aigul|светлан|айгуль|aoede|kore|nova|shimmer|sage", k + options[k], re.I) and k not in male]
    rest = [k for k in options if k not in male and k not in fem]
    used = {}
    for sp in speakers:
        look = cfg["characters"].get(sp, {})
        g = look.get("gender", "m")
        pool = (fem if g == "f" else male) + rest + (male if g == "f" else fem)
        if sp == "Диктор":
            pool = male + rest + fem
        if look.get("zombie"):
            pool = male + rest
        i = used.get(g, 0)
        ranked = pool[i % max(1, len(pool)):] + pool[:i % max(1, len(pool))] if pool else []
        if sp != "Диктор":
            used[g] = i + 1
        out[sp] = ranked[:5]
    return out


# =====================================================================  ПРОВЕРКА ДЕФЕКТОВ
def _seg_at(track, t):
    for sg in track:
        if sg["t0"] <= t < sg["t1"]:
            return sg
    return track[-1] if t >= track[-1]["t1"] else track[0]


def actor_state(a, t, dur_scale=1.0):
    tt = t / dur_scale
    sg = _seg_at(a["track"], tt)
    span = max(.001, sg["t1"] - sg["t0"])
    u = max(0, min(1, (tt - sg["t0"]) / span))
    x = lerp(sg["x0"], sg["x1"], ease(u) * .5 + u * .5)
    return sg, u, x


def cam_state(s, t, dur, actors_x=None):
    c = s.get("cam") or {}
    u = max(0, min(1, t / max(.1, dur)))
    ty = c.get("type", "static")
    z0, z1 = float(c.get("z0", 1.0)), float(c.get("z1", 1.1))
    fx, fy = float(c.get("fx", .5)), float(c.get("fy", .5))
    z = 1.0
    cx_, cy_ = fx, fy
    if ty == "push":
        z = lerp(z0, z1, ease(u))
    elif ty == "pull":
        z = lerp(max(z1, 1.08), 1.0, ease(u))
    elif ty == "pan_right":
        z = max(1.12, z0)
        cx_ = lerp(.42, .58, ease(u))
    elif ty == "pan_left":
        z = max(1.12, z0)
        cx_ = lerp(.58, .42, ease(u))
    elif ty == "follow" and actors_x is not None:
        z = max(1.12, z0)
        cx_ = actors_x
    elif ty == "shake":
        z = 1.05
    return z, cx_, cy_


def analyze(cfg, voices_ready=None):
    """анализ сценария до рендера: что обрезано, пусто, статично, чего не хватает. Возвращает список {scene, kind, msg, fixable}"""
    iss = []
    chars = cfg.get("characters", {})
    for i, s in enumerate(cfg.get("scenes", []), 1):
        dur = s["dur"]
        vtext = " ".join(v["text"] for v in s.get("voice", []))
        if not s.get("actors") and not s.get("crowd") and s["bg"] not in ("building", "map", "black") and not s.get("phone"):
            iss.append({"scene": i, "kind": "empty", "msg": "сцена пустая: нет ни героев, ни массовки", "fixable": False})
        for a in s["actors"]:
            if a["who"] not in chars:
                iss.append({"scene": i, "kind": "missing_char", "msg": "нет персонажа «%s»" % a["who"], "fixable": True})
            for sg in a["track"]:
                for xx in (sg["x0"], sg["x1"]):
                    if (xx < -.2 or xx > 1.2):
                        iss.append({"scene": i, "kind": "offscreen", "msg": "«%s» уходит слишком далеко за кадр (x=%.2f)" % (a["who"], xx), "fixable": True})
                if sg["t1"] > dur + .15:
                    iss.append({"scene": i, "kind": "track_long", "msg": "действие «%s» дольше сцены" % a["who"], "fixable": True})
        for t in (0, dur / 2, dur * .98):
            ax = None
            z, cx_, cy_ = cam_state(s, t, dur, ax)
            if z > 1.001:
                half = .5 / z
                for a in s["actors"]:
                    sg, u, x = actor_state(a, t)
                    sc = chars.get(a["who"], {}).get("scale", 1.0)
                    hx = x
                    # голова (по высоте 0.55 кадра от пола) должна попадать в окно камеры
                    if sg["act"] in ("walk", "run", "shamble", "lunge") and (x < -.05 or x > 1.05):
                        continue
                    if hx < cx_ - half - .02 or hx > cx_ + half + .02:
                        iss.append({"scene": i, "kind": "cam_crop", "msg": "камера отрезает «%s» (t=%.1f с)" % (a["who"], t), "fixable": True})
                        break
        if not any(s.get(k) for k in ("actors", "crowd")) and s["cam"].get("type") == "static" and dur > 6 and s["bg"] not in ("map", "black"):
            iss.append({"scene": i, "kind": "static", "msg": "статичная сцена %.0f с без движения" % dur, "fixable": True})
        elif s["actors"] and all(len({round(sg["x0"], 2) for sg in a["track"]} | {round(sg["x1"], 2) for sg in a["track"]}) == 1 and len({sg["act"] for sg in a["track"]}) == 1 for a in s["actors"]) and s["cam"].get("type") == "static" and dur > 7:
            iss.append({"scene": i, "kind": "static", "msg": "герои стоят и камера статична %.0f с" % dur, "fixable": True})
        if len(vtext) > 0 and voices_ready is not None and i not in voices_ready:
            iss.append({"scene": i, "kind": "no_voice", "msg": "озвучка сцены не создана", "fixable": False})
        words = len(vtext.split())
        if words and words / max(dur, 1) > 3.4:
            iss.append({"scene": i, "kind": "voice_long", "msg": "текст не успевает за сценой (%d слов за %.0f с): сцена будет растянута под голос" % (words, dur), "fixable": True})
        for v in s.get("voice", []):
            if v["who"] != "Диктор" and not any(a["who"] == v["who"] for a in s["actors"]):
                iss.append({"scene": i, "kind": "speaker_absent", "msg": "говорит «%s», но его нет в кадре (рот двигаться не будет)" % v["who"], "fixable": True})
        for ev in s.get("events", []):
            if ev.get("tag") not in ("bang", "knock", "lock", "crash", "scream", "groan", "phone", "whoosh", "door", "glass", "radio", "heart"):
                iss.append({"scene": i, "kind": "bad_sfx", "msg": "неизвестный звук «%s»" % ev.get("tag"), "fixable": True})
    return iss


def autofix(cfg, issues):
    """исправляет то, что умеет. Возвращает список сделанных исправлений"""
    done = []
    chars = cfg["characters"]
    for it in issues:
        if not it.get("fixable"):
            continue
        s = cfg["scenes"][it["scene"] - 1]
        k = it["kind"]
        if k == "missing_char":
            n = it["msg"].split("«")[1].split("»")[0]
            chars[n] = random_look(n)
            done.append("сцена %d: создан персонаж «%s»" % (it["scene"], n))
        elif k == "offscreen":
            for a in s["actors"]:
                for sg in a["track"]:
                    sg["x0"] = max(-.15, min(1.15, sg["x0"]))
                    sg["x1"] = max(-.15, min(1.15, sg["x1"]))
            done.append("сцена %d: герои возвращены к краю кадра" % it["scene"])
        elif k == "track_long":
            for a in s["actors"]:
                for sg in a["track"]:
                    sg["t1"] = min(sg["t1"], s["dur"])
            done.append("сцена %d: действия подрезаны под длину сцены" % it["scene"])
        elif k == "cam_crop":
            s["cam"] = {"type": "static"}
            done.append("сцена %d: камера выставлена общим планом, чтобы герой не обрезался" % it["scene"])
        elif k == "static":
            s["cam"] = {"type": "push", "z0": 1.0, "z1": 1.1}
            done.append("сцена %d: добавлен плавный наезд камеры" % it["scene"])
        elif k == "speaker_absent":
            n = it["msg"].split("«")[1].split("»")[0]
            s["actors"].append({"who": n, "dir": 1, "track": [{"t0": 0, "t1": s["dur"], "x0": .5, "x1": .5, "act": "talk"}]})
            done.append("сцена %d: «%s» добавлен в кадр, рот будет двигаться в такт" % (it["scene"], n))
        elif k == "bad_sfx":
            s["events"] = [e for e in s["events"] if e.get("tag") in ("bang", "knock", "lock", "crash", "scream", "groan", "phone", "whoosh", "door", "glass", "radio", "heart")]
            done.append("сцена %d: убраны неизвестные звуки" % it["scene"])
        elif k == "voice_long":
            done.append("сцена %d: сцену растянет озвучка" % it["scene"])
    return done


# =====================================================================  КАДР
def _crowd_members(c, dur, chars_keys, seed):
    rnd = random.Random(seed)
    out = []
    for i in range(int(c.get("n", 30))):
        z = rnd.random() < float(c.get("zr", .5))
        out.append(dict(x=rnd.uniform(float(c.get("x0", 0)), float(c.get("x1", 1))), dy=rnd.uniform(-.035, .02), sz=rnd.uniform(.85, 1.1), z=z,
                        look=dict(top=rnd.choice(_PAL_TOP), legs=rnd.choice(_PAL_LEG), hair=rnd.choice(_PAL_HAIR), zombie=z), ph=rnd.uniform(0, 6.28), flip=(c.get("dir", -1) < 0) != z and False or False))
    return sorted(out, key=lambda m: m["dy"])


def render_frame(cfg, si, t, dur, W2=None, mouths=None, speaker_now=None, cache=None):
    """кадр сцены si в момент t (сек от начала сцены); dur — реальная длина сцены; планируемая — s['dur']"""
    s = cfg["scenes"][si]
    chars = cfg["characters"]
    pdur = s["dur"]
    k = dur / pdur
    tp = t / k                 # время в «плановых» секундах
    u = max(0, min(1, t / dur))
    bgname = s["bg"]
    if bgname == "peephole":
        who = next((a["who"] for a in s["actors"] if chars.get(a["who"], {}).get("zombie")), None)
        look = chars.get(who) or ROSTER["Офисный"]
        img = draw_peephole(look, t, ease(u))
        if t < .15:
            img = Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), .5 * (1 - t / .15))
        d = ImageDraw.Draw(img, "RGBA")
        d.rounded_rectangle((60, 60, 420, 130), 10, fill=(24, 22, 26, 215))
        d.text((78, 72), s.get("place") or "ГЛАЗОК", font=font(18), fill=(255, 255, 255))
    else:
        bgopt = {k_: s[k_] for k_ in ("floors", "route", "seed") if k_ in s}
        if bgname == "building" and s.get("marker"):
            bgopt["floors"] = s.get("floors", 9)
        bgim = make_bg(bgname, bool(s.get("night")), bgopt)
        img = bgim.copy().convert("RGBA")
        fl = _floor_y(bgname)
        shake = 0.0
        flash = 0.0
        for ev in s.get("events", []):
            if ev.get("tag") in ("bang", "crash"):
                te = ev["t"] * k
                if te <= t < te + .9:
                    shake = math.sin((t - te) * 60) * 7 * (1 - (t - te) / .9)
                if te <= t < te + .25:
                    flash = .3 * (1 - (t - te) / .25)
        if bgname == "hall":
            door = _door_layer(shake if any(e.get("tag") == "bang" for e in s["events"]) else 0, latch=any(e.get("tag") == "lock" and e["t"] * k <= t for e in s["events"]))
            img.alpha_composite(door)
        if s.get("crowd"):
            c = s["crowd"]
            if "_m" not in c:
                c["_m"] = None
            members = _crowd_members(c, dur, None, si * 17 + 3)
            by = float(c.get("y", .9)) * H
            sp = float(c.get("speed", .04))
            for m in members:
                x = m["x"] + (sp * t * (1 if c.get("dir", -1) > 0 else -1)) * (1.0 if m["z"] else .5)
                x = (x % 1.3) - .15
                ph = t * 2 * math.pi * (.8 if m["z"] else 1.6) + m["ph"]
                act = "shamble" if m["z"] else "walk"
                P = pose(m["look"], act, ph / (2 * math.pi * (.8 if m["z"] else 1.9)), 0)
                Hm = int(150 * m["sz"] * (.7 + .5 * (by / H)))
                paste_person(img, P, x * W, by + m["dy"] * H, Hm, flip=(c.get("dir", -1) < 0) != bool(m["z"]) if m["z"] else (c.get("dir", -1) < 0))
        # актёры (по порядку; зомби сзади)
        order = sorted(s["actors"], key=lambda a: (0 if chars.get(a["who"], {}).get("zombie") else 1))
        ax_follow = None
        for a in order:
            look = chars.get(a["who"]) or random_look(a["who"])
            sg, uu, x = actor_state(a, tp)
            act = sg["act"]
            mood = sg.get("mood")
            if sg.get("t1", 0) < tp and act in ("walk", "run"):
                act = "stand"
            talk = 0.0
            if speaker_now == a["who"] and mouths is not None:
                fi = int(t * cfg.get("_fps", 24))
                talk = float(mouths[min(fi, len(mouths) - 1)])
                if act == "stand":
                    act = "talk"
            elif act == "talk":
                act = "stand"
            P = pose(look, act, tp, uu, mood, talk)
            sc = float(look.get("scale", 1.0))
            Hh = int(410 * sc * (fl / 640.0 if bgname != "street" else .8))
            fy = float(a.get("y", 0)) * H if a.get("y") else fl + 6
            facing = a.get("dir", 1)
            if sg["x1"] != sg["x0"] and act in ("walk", "run", "shamble", "lunge"):
                facing = 1 if sg["x1"] > sg["x0"] else -1
            paste_person(img, P, x * W, fy, Hh, flip=(facing < 0))
            ax_follow = x
        if bgname == "building" and s.get("marker"):
            mk = s["marker"]
            floors = int(s.get("floors", 9))
            fh = (H - 80) / floors
            yy = 30 + (floors - int(mk.get("floor", 1))) * fh + fh / 2
            d0 = ImageDraw.Draw(img, "RGBA")
            d0.ellipse((690, yy - 16, 722, yy + 16), fill=(230, 80, 60, 255))
            hud_label(img, 740, yy - 25, str(mk.get("label", "")), 1.0, (176, 120, 50))
        img = img.convert("RGB")
        if bgname == "shop" and s.get("night"):
            pass
        # камера
        z, cx_, cy_ = cam_state(s, t, dur, ax_follow)
        if s["cam"].get("type") == "follow" and s["cam"].get("follow"):
            for a in s["actors"]:
                if a["who"] == s["cam"]["follow"]:
                    cx_ = max(.2, min(.8, actor_state(a, tp)[2]))
        if z > 1.001:
            cw, ch = W / z, H / z
            x0 = max(0, min(W - cw, cx_ * W - cw / 2))
            y0 = max(0, min(H - ch, cy_ * H - ch / 2 + (H * .04)))
            img = img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)
        if flash > 0:
            img = Image.blend(img, Image.new("RGB", (W, H), (200, 40, 40)), flash)
    # HUD
    if s.get("clock") or s.get("place"):
        if bgname != "peephole":
            hud_chip(img, s.get("clock", ""), s.get("place", ""))
    for lb in s.get("labels", []):
        if lb["t0"] * k <= t < lb["t1"] * k:
            hud_label(img, int(lb.get("x", .7) * W), int(lb.get("y", .1) * H), lb["text"], min(1, (t - lb["t0"] * k) / .3))
    for ev in s.get("events", []):
        if ev.get("tag") == "bang" and ev["t"] * k <= t < ev["t"] * k + 1.1 and bgname != "peephole":
            hud_label(img, W - 330, 110, "ШУМ  •  БАХ!", 1.0)
    if s.get("phone"):
        ph = s["phone"]
        if ph["t0"] * k <= t < ph["t1"] * k:
            hud_phone(img, ph["lines"], min(1, (t - ph["t0"] * k) / .35))
    if s.get("card") and t >= s["card"]["t"] * k:
        hud_card(img, s["card"].get("title", "ПРАВИЛО"), s["card"].get("text", ""), (t - s["card"]["t"] * k) / .35)
    # субтитры
    cap = _caption_at(s, t, dur)
    if cap:
        d = ImageDraw.Draw(img)
        f = font(30)
        ls = _wrap(d, cap, f, 1100)
        y = 668 - len(ls) * 40
        for ln in ls:
            _stroke_text(d, ((W - d.textlength(ln, font=f)) / 2, y), ln, f)
            y += 40
    return img


def _caption_at(s, t, dur):
    if s.get("caps"):
        k = dur / s["dur"]
        for c in s["caps"]:
            if c["t0"] * k <= t < c["t1"] * k:
                return c["text"]
        return None
    vs = s.get("_vspans") or []
    for a, b, txt in vs:
        if a <= t < b:
            return txt
    return None


def _spans_from_voice(s, starts):
    """титры из реплик: каждое предложение показывается, пока звучит его реплика"""
    out = []
    for v, (a, b) in zip(s.get("voice", []), starts):
        sents = [x.strip() for x in re.split(r"(?<=[.!?…])\s+", v["text"]) if x.strip()]
        tot = sum(len(x) for x in sents) or 1
        cur = a
        for x in sents:
            d_ = (b - a) * len(x) / tot
            out.append((cur, cur + d_, x))
            cur += d_
    return out


# =====================================================================  РЕНДЕР
def preview(cfg, out_png, per_scene=3, max_scenes=60, size=(320, 180), cols=6):
    """контактный лист: ключевые кадры каждой сцены, подпись — номер и фон"""
    cfg, _ = validate(cfg)
    sc = cfg["scenes"][:max_scenes]
    rows = (len(sc) * per_scene + cols - 1) // cols
    sh = Image.new("RGB", (cols * size[0], rows * (size[1] + 18)), (20, 20, 24))
    d = ImageDraw.Draw(sh)
    n = 0
    for si, s in enumerate(sc):
        for j in range(per_scene):
            t = s["dur"] * (.08 + .42 * j)
            im = render_frame(cfg, si, min(t, s["dur"] - .05), s["dur"]).resize(size)
            x, y = (n % cols) * size[0], (n // cols) * (size[1] + 18)
            sh.paste(im, (x, y + 18))
            d.text((x + 4, y + 1), "сцена %d · %s" % (si + 1, s["bg"]), font=font(14), fill=(220, 220, 220))
            n += 1
    sh.save(out_png)
    return out_png


def make_audio_track(cfg, starts, durs, voice_wavs, log=print, sfx_on=True, music_on=True):
    total = starts[-1] + durs[-1] if starts else 1
    n = int(total * SR) + SR
    mix = np.zeros(n, dtype=np.float32)
    voice_mask = np.zeros(n, dtype=np.float32)
    chars = cfg["characters"]
    for si, s in enumerate(cfg["scenes"]):
        t0 = starts[si]
        d = durs[si]
        k = d / s["dur"]
        a0 = int(t0 * SR)
        ln = int(d * SR)
        if sfx_on:
            amb = ambience(s["bg"], s.get("night"), ln)
            if s.get("crowd"):
                amb = amb + sfx_sample("groan")[:1] .repeat(1)[0] * 0
            mix[a0:a0 + ln] += amb[:min(ln, n - a0)]
            # шаги по движению героев
            for a in s["actors"]:
                z = chars.get(a["who"], {}).get("zombie")
                for sg in a["track"]:
                    if sg["act"] in ("walk", "run", "shamble", "lunge") and sg["x0"] != sg["x1"] or sg["act"] in ("walk", "run") :
                        step = {"walk": .263, "run": .17, "shamble": .62, "lunge": .2}[sg["act"]]
                        tt = sg["t0"] * k
                        while tt < min(sg["t1"] * k, d):
                            sm = sfx_sample("step_z" if z else "step")
                            p = a0 + int(tt * SR)
                            mix[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * .5
                            tt += step
            if s.get("crowd"):
                tt = .3
                while tt < d:
                    sm = sfx_sample("groan")
                    p = a0 + int(tt * SR)
                    mix[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * .25
                    tt += 2.3
            for ev in s.get("events", []):
                tag = ev.get("tag")
                sm = sfx_sample(tag if tag != "bang" else "bang")
                p = a0 + int(ev["t"] * k * SR)
                mix[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * .9
                if tag == "bang":
                    for j in range(7):
                        hs = sfx_sample("heart")
                        q = a0 + int((ev["t"] * k + .9 + j * .4) * SR)
                        if q + len(hs) < n and ev["t"] * k + .9 + j * .4 < d:
                            mix[q:q + len(hs)] += hs * .5
        if music_on:
            mp = music_pad(s.get("mood", "calm"), ln)
            mix[a0:a0 + ln] += mp[:min(ln, n - a0)] * .8
        # голос
        cur = t0 + .2
        for vi, v in enumerate(s.get("voice", [])):
            w = voice_wavs.get((si, vi))
            if w is None:
                continue
            p = int(cur * SR)
            mix[p:p + len(w)] += w[:max(0, min(len(w), n - p))]
            voice_mask[p:p + len(w)] = 1
            cur += len(w) / SR + .25
    # лёгкое прижатие фона под голосом
    sm = np.convolve(voice_mask, np.ones(int(.2 * SR)) / int(.2 * SR), "same")
    # (голос уже в mix; фоны тише по умолчанию, поэтому только нормализация)
    m = mix / max(1e-6, np.percentile(np.abs(mix), 99.7)) * .8
    return np.clip(m, -1, 1)[:int(total * SR)]


def render(cfg, out_mp4, W_out=1280, H_out=720, fps=24, ffmpeg="ffmpeg", voices=None, voice_fn=None, log=print, check=None, sfx_on=True, music_on=True,
           only_scenes=None, keep_audio=None):
    """voices: {говорящий: id голоса}; voice_fn(text, voice_id, wav_path) создаёт озвучку (в приложении — через make_voice).
    Сцена растягивается под длину озвучки; рты героев двигаются по громкости голоса."""
    cfg, _ = validate(cfg)
    cfg["_fps"] = fps
    work = tempfile.mkdtemp(prefix="long2d_")
    try:
        scenes = cfg["scenes"]
        idx = list(range(len(scenes))) if not only_scenes else [i for i in only_scenes if 0 <= i < len(scenes)]
        sub = dict(cfg)
        sub["scenes"] = [scenes[i] for i in idx]
        voice_wavs, mouths, durs, spans_all = {}, {}, [], []
        for si, s in enumerate(sub["scenes"]):
            if check:
                check()
            total = 0.2
            cur_spans = []
            for vi, v in enumerate(s.get("voice", [])):
                vid = (voices or {}).get(v["who"]) or (voices or {}).get("Диктор")
                wav = None
                if voice_fn and vid:
                    p = os.path.join(work, "v_%d_%d.wav" % (si, vi))
                    try:
                        voice_fn(v["text"], vid, p)
                        wav = read_wav(p)
                    except Exception as e:
                        log("голос не получился в сцене %d: %s" % (si + 1, str(e)[:100]))
                if wav is None:
                    wav_len = max(1.5, len(v["text"].split()) * .38)      # без голоса: время на чтение титров
                    cur_spans.append((total, total + wav_len, v))
                    total += wav_len + .25
                else:
                    voice_wavs[(si, vi)] = wav
                    ln = len(wav) / SR
                    cur_spans.append((total, total + ln, v))
                    mouths[(si, vi)] = mouth_env(wav, fps, ln)
                    total += ln + .25
            d = max(s["dur"], total + .4)
            durs.append(round(d, 3))
            spans_all.append(cur_spans)
            s["_vspans"] = _spans_from_voice(s, [(a, b) for a, b, _ in cur_spans])
            s["_vint"] = [(a, b, v["who"], (si, vi)) for vi, (a, b, v) in enumerate(cur_spans)]
        starts = [0.0]
        for d in durs[:-1]:
            starts.append(starts[-1] + d)
        total_frames = int(sum(durs) * fps)
        log("сцен: %d, длина видео %.0f с" % (len(durs), sum(durs)))
        wav_all = make_audio_track(sub, starts, durs, {k: v for k, v in voice_wavs.items()}, log, sfx_on, music_on)
        apath = os.path.join(work, "audio.wav")
        write_wav(apath, wav_all)
        if keep_audio:
            shutil.copy(apath, keep_audio)
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(fps), "-i", "-", "-i", apath,
               "-vf", ("scale=%d:%d:flags=lanczos" % (W_out, H_out)) if (W_out, H_out) != (W, H) else "null",
               "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4]
        os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        fcount = 0
        for si, s in enumerate(sub["scenes"]):
            nf = int(durs[si] * fps)
            vint = s["_vint"]
            for fi in range(nf):
                if check:
                    check()
                t = fi / fps
                sp, mo = None, None
                for a, b, who, key in vint:
                    if a <= t < b and who != "Диктор" and key in mouths:
                        sp, mo = who, mouths[key]
                        t_in = t - a
                        break
                if sp:
                    # сдвиг огибающей к началу реплики
                    arr = np.zeros(int(durs[si] * fps) + 2, dtype=np.float32)
                    off = int(a * fps)
                    arr[off:off + len(mo)] = mo[:max(0, len(arr) - off)]
                    mo = arr
                im = render_frame(sub, si, t, durs[si], mouths=mo, speaker_now=sp)
                pr.stdin.write(im.convert("RGB").tobytes())
                fcount += 1
                if fcount % (fps * 20) == 0:
                    log("рендер: %d из %d кадров (%.0f%%)" % (fcount, total_frames, 100 * fcount / max(1, total_frames)))
        pr.stdin.close()
        pr.wait()
        log("готово: %s" % out_mp4)
        return {"out": out_mp4, "durs": durs, "starts": starts, "dur": sum(durs)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def post_check(video, ffmpeg, cfg, expect_voice=True, log=print):
    """проверка готового видео: общие дефекты (qa2d) + что не хватало в сценарии"""
    rep = []
    try:
        import qa2d as QA
        for i in QA.check_video(video, ffmpeg, expect_voice=expect_voice, expect_dur=None):
            rep.append(i["msg"])
    except ImportError:
        rep += _basic_video_check(video, ffmpeg, expect_voice)
    except Exception as e:
        rep.append("общая проверка видео не выполнена: %s" % str(e)[:100])
    for it in analyze(cfg):
        if it["kind"] in ("empty", "static", "cam_crop", "offscreen", "speaker_absent", "missing_char"):
            rep.append("сцена %d: %s" % (it["scene"], it["msg"]))
    return rep


def _basic_video_check(video, ffmpeg, expect_voice):
    """простая проверка без qa2d: файл есть, звук есть и не тихий, нет чёрных/замёрзших кадров целиком"""
    out = []
    if not os.path.exists(video) or os.path.getsize(video) < 10000:
        return ["видео не создалось или пустое"]
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", video, "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    if not m:
        out.append("в видео нет звука")
    elif expect_voice and float(m.group(1)) < -45:
        out.append("звук почти не слышен (%.0f дБ)" % float(m.group(1)))
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", video, "-vf", "blackdetect=d=3:pix_th=0.05", "-an", "-f", "null", "-"], capture_output=True, text=True)
    if "black_start" in r.stderr:
        out.append("в видео есть чёрные куски дольше 3 секунд")
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", video, "-vf", "freezedetect=n=0.003:d=8", "-an", "-f", "null", "-"], capture_output=True, text=True)
    if "freeze_start" in r.stderr:
        out.append("есть замершие куски картинки дольше 8 секунд")
    return out
