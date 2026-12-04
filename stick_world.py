# -*- coding: utf-8 -*-
"""NBS PREMIUM v6.0: стиль «Стикмен-хроника» (рисованные стикмены, толпа зомби, закатные фоны, карточки-инфографика, подписи по одному слову).
Весь рисунок делается кодом: герои, зомби и массовка ВСЕГДА выглядят одинаково (меняются только одежда и позы).
Подключается к cartoon2d: фон (BG_NAMES), сцена s["stick"] (cast, crowd, items, card, events), подписи (cfg["captions"])."""
import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops
import os

HERE = os.path.dirname(os.path.abspath(__file__))
INK = (43, 33, 30)
CREAM = (253, 232, 200)
SKIN = (240, 214, 186)
ZSKIN = (166, 172, 160)
CLOTH_POOL = ["#d9b53a", "#8a98a6", "#5d7fa8", "#8c7aa8", "#7f9a5a", "#b5655a", "#c98e4a", "#6aa0a0", "#a89f90", "#d7c36a", "#7c8c9c", "#9c6f8a"]
HAT_POOL = [None, None, None, None, "#4f6b8a", "#8a5a3c", "#59606b", "#7a8a4a", "#c9743a"]


def _hex(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def _clamp(v, a, b):
    return a if v < a else (b if v > b else v)


def _font(sz, bold=True):
    for n in (("Inter-Black.otf", "Inter-Bold.otf") if bold else ("Inter-Regular.otf",)):
        p = os.path.join(HERE, "fonts", n)
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, int(sz))
            except Exception:
                pass
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", int(sz))
    except Exception:
        return ImageFont.load_default()


# ------------------------------------------------------------------ рукописная линия

def _wob(pts, rng, amp, step=14.0):
    out = []
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(L / step))
        nx, ny = (-(y1 - y0) / (L + 1e-6), (x1 - x0) / (L + 1e-6))
        for i in range(n):
            u = i / float(n)
            j = (rng.random() - .5) * 2 * amp if i else 0.0
            out.append((x0 + (x1 - x0) * u + nx * j, y0 + (y1 - y0) * u + ny * j))
    out.append(pts[-1])
    return out


def line(d, pts, w, col=INK, rng=None, amp=0.0, closed=False):
    rng = rng or random.Random(1)
    p = list(pts) + ([pts[0]] if closed else [])
    if amp > 0:
        p = _wob(p, rng, amp)
    d.line(p, fill=col, width=max(1, int(round(w))), joint="curve")
    r = w / 2.0
    for q in (p[0], p[-1]):
        d.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=col)


def blob(d, bbox, fill, w, rng, amp=0.0, outline=INK, n=40):
    """неровный эллипс с обводкой"""
    x0, y0, x1, y1 = bbox
    cx, cy, rx, ry = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (x1 - x0) / 2.0, (y1 - y0) / 2.0
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        k = 1 + (rng.random() - .5) * amp
        pts.append((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k))
    if fill is not None:
        d.polygon(pts, fill=fill)
    if outline is not None and w > 0:
        line(d, pts, w, outline, rng, 0, closed=True)


def rect(d, bbox, fill, w, rng, amp=1.2, outline=INK):
    x0, y0, x1, y1 = bbox
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if fill is not None:
        d.polygon(pts, fill=fill)
    if outline is not None and w > 0:
        line(d, pts, w, outline, rng, amp, closed=True)


# ------------------------------------------------------------------ фигура (спрайт)

_SPR = {}


def figure(spec, h=300, phase=0.0, pose="stand", look=0.0, mouth=0.0, tilt=0.0):
    """спрайт стикмена RGBA высотой h, ноги на нижней кромке, лицом вправо.
    spec: kind(hero|zombie|npc), cloth, hat, seed; pose: stand|walk|shamble|point|sit|carry|panic;
    phase 0..1 цикл шага; look -1..1 (куда смотрят глаза); mouth 0..1; tilt - наклон корпуса"""
    key = (tuple(sorted((k, str(v)) for k, v in spec.items())), int(h), round(phase * 12) % 12, pose, round(look * 2), round(mouth * 3), round(tilt * 4))
    im = _SPR.get(key)
    if im is not None:
        return im
    S = 3
    H = int(h * S)
    Wd = int(h * 0.95 * S)
    base = Image.new("RGBA", (Wd, H + 4 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    rng = random.Random(int(spec.get("seed", 1)) * 7919 + 13)
    kind = spec.get("kind", "zombie")
    z = kind == "zombie"
    lw = max(2.0, h * 0.011 * S)                       # толщина линий
    cx = Wd * 0.5
    head_r = H * 0.1
    leg_h, body_h = H * 0.40, H * 0.335
    foot_y = H - 2 * S
    hip_y = foot_y - leg_h
    sh_y = hip_y - body_h
    ang = tilt * 0.12 + (0.07 if z and pose in ("shamble", "walk") else 0.0)
    # корпус наклонён вокруг бёдер
    sa, ca = math.sin(ang), math.cos(ang)

    def tr(x, y):      # поворот точки вокруг бёдер
        dx, dy = x - cx, y - hip_y
        return cx + dx * ca + dy * sa, hip_y - dx * sa + dy * ca

    sw = math.sin(phase * 2 * math.pi)
    amp = {"walk": 0.55, "shamble": 0.28, "panic": 0.8}.get(pose, 0.0) if pose != "sit" else 0.0
    # ноги
    step = amp * leg_h * 0.5
    if pose == "sit":
        lg = [((cx - H * 0.03, hip_y), (cx + leg_h * 0.8, hip_y + leg_h * 0.12), (cx + leg_h * 0.9, hip_y + leg_h * 0.8)),
              ((cx + H * 0.03, hip_y), (cx + leg_h * 0.95, hip_y + leg_h * 0.2), (cx + leg_h * 1.05, hip_y + leg_h * 0.85))]
        lg = [[(a[0], a[1] + leg_h * 0.1), (b[0], b[1] + leg_h * 0.1), (c[0], c[1] + leg_h * 0.1)] for a, b, c in lg]
        hip_y += leg_h * 0.1
    else:
        lg = []
        for sgn in (-1, 1):
            fx = cx + sgn * H * 0.025 + sgn * sw * step
            lift = max(0.0, -sgn * sw) * leg_h * 0.08 * (1 if amp else 0)
            lg.append([(cx + sgn * H * 0.02, hip_y), (fx - sgn * step * 0.1, hip_y + leg_h * 0.55 - lift * .5), (fx, foot_y - lift)])
    for pts in lg:
        line(d, pts, lw, INK, rng, 0.8)
        fx_, fy_ = pts[-1]
        line(d, [(fx_ - H * 0.012, fy_), (fx_ + H * 0.045, fy_)], lw * 1.1, INK, rng, 0.4)
    # корпус
    bw = H * (0.115 if z else 0.10)
    cloth = _hex(spec.get("cloth", "#8a98a6"))
    top = [tr(cx - bw, sh_y), tr(cx + bw, sh_y), tr(cx + bw * 0.92, hip_y + H * 0.02), tr(cx - bw * 0.92, hip_y + H * 0.02)]
    d.polygon(top, fill=cloth)
    line(d, top, lw, INK, rng, 1.0, closed=True)
    if z:   # у зомби пальто с воротником и тёмной полосой (галстук / застёжка)
        a, b = tr(cx, sh_y), tr(cx, hip_y)
        line(d, [a, b], lw * 0.9, (110, 50, 50, 255) if spec.get("tie") else tuple(max(0, c - 55) for c in cloth[:3]) + (255,), rng, 0.5)
    elif kind == "hero":
        ap = _hex(spec.get("apron", "#3a9a8a"))
        poly = [tr(cx - bw * 0.78, sh_y + body_h * 0.12), tr(cx + bw * 0.78, sh_y + body_h * 0.12), tr(cx + bw * 0.88, hip_y + H * 0.02), tr(cx - bw * 0.88, hip_y + H * 0.02)]
        d.polygon(poly, fill=ap)
        line(d, poly, lw, INK, rng, 0.8, closed=True)
        line(d, [tr(cx - bw * 0.78, sh_y + body_h * 0.12), tr(cx - bw * 0.25, sh_y)], lw * 0.8, INK, rng, 0)
        line(d, [tr(cx + bw * 0.78, sh_y + body_h * 0.12), tr(cx + bw * 0.25, sh_y)], lw * 0.8, INK, rng, 0)
    # руки: плечи по бокам корпуса, рука идёт вниз и вперёд (вправо) на угол a от вертикали
    arm_len = body_h * 0.92
    for sgn in (-1, 1):
        sx0, sy0 = tr(cx + sgn * bw * 0.97, sh_y + body_h * 0.06)
        if pose == "shamble":
            a_ang = math.radians(30 + sgn * 4 + sw * 5 * sgn)
        elif pose in ("walk", "panic"):
            a_ang = math.radians(4 + (-sgn) * sw * 26 + (55 if pose == "panic" else 0))
        elif pose == "point":
            a_ang = math.radians(84 if sgn > 0 else 6)
        elif pose == "carry":
            a_ang = math.radians(50 if sgn > 0 else 8)
        elif pose == "sit":
            a_ang = math.radians(38)
        else:
            a_ang = math.radians(5 + sw * 2)
        ex = sx0 + math.sin(a_ang) * arm_len * 0.5 + sgn * H * 0.006
        ey = sy0 + math.cos(a_ang) * arm_len * 0.5
        hx = sx0 + math.sin(a_ang) * arm_len + sgn * H * 0.004
        hy = sy0 + math.cos(a_ang) * arm_len
        line(d, [(sx0, sy0), (ex, ey), (hx, hy)], lw, INK, rng, 0.8)
        d.ellipse((hx - lw * .8, hy - lw * .8, hx + lw * .8, hy + lw * .8), fill=INK)
    # голова
    hx0, hy0 = tr(cx, sh_y - head_r * 0.82)
    bob = (math.sin(phase * 4 * math.pi) * head_r * 0.06) if pose in ("walk", "shamble") else 0.0
    hy0 += bob
    skin = ZSKIN + (255,) if z else _hex(spec.get("skin", "#f0d6ba"))
    blob(d, (hx0 - head_r, hy0 - head_r, hx0 + head_r, hy0 + head_r), skin, lw, rng, 0.03)
    # шапка / кепка
    hat = spec.get("hat")
    if hat:
        hc = _hex(hat)
        if kind == "hero":
            d.pieslice((hx0 - head_r, hy0 - head_r * 1.02, hx0 + head_r, hy0 + head_r * 1.0), 180, 360, fill=hc, outline=INK, width=int(lw))
            brim = [(hx0 + head_r * 0.1, hy0 - head_r * 0.35), (hx0 + head_r * 1.35, hy0 - head_r * 0.28), (hx0 + head_r * 1.3, hy0 - head_r * 0.12), (hx0 + head_r * 0.1, hy0 - head_r * 0.18)]
            d.polygon(brim, fill=hc)
            line(d, brim, lw * 0.9, INK, rng, 0.4, closed=True)
        else:
            d.pieslice((hx0 - head_r, hy0 - head_r * 1.05, hx0 + head_r, hy0 + head_r * 0.95), 190, 350, fill=hc, outline=INK, width=int(lw))
            line(d, [(hx0 - head_r * 0.95, hy0 - head_r * 0.25), (hx0 + head_r * 0.95, hy0 - head_r * 0.25)], lw * 0.9, INK, rng, 0.3)
    # лицо
    er = head_r * (0.34 if z else 0.2)
    ey_ = hy0 + head_r * (0.12 if not hat else 0.18)
    off = look * head_r * 0.28
    for sx_ in (-1, 1):
        ex_ = hx0 + sx_ * head_r * 0.42 + look * head_r * 0.2
        if z:
            d.ellipse((ex_ - er, ey_ - er, ex_ + er, ey_ + er), fill=(236, 236, 226, 255), outline=INK, width=max(1, int(lw * 0.7)))
            pr_ = er * 0.5
            d.ellipse((ex_ + off * 0.8 - pr_, ey_ - pr_, ex_ + off * 0.8 + pr_, ey_ + pr_), fill=INK)
        else:
            pr_ = er * 0.9
            d.ellipse((ex_ + off * 0.4 - pr_, ey_ - pr_, ex_ + off * 0.4 + pr_, ey_ + pr_), fill=INK)
    my = hy0 + head_r * 0.62
    mo = mouth
    if z:
        mw, mh = head_r * (0.18 + 0.12 * mo), head_r * (0.12 + 0.28 * mo)
        d.ellipse((hx0 + off * 0.3 - mw, my - mh * .4, hx0 + off * 0.3 + mw, my + mh), fill=(70, 30, 30, 255), outline=INK, width=max(1, int(lw * 0.6)))
    else:
        if mo > 0.15:
            mw = head_r * 0.22
            d.ellipse((hx0 + off * 0.3 - mw, my - mw * 0.3, hx0 + off * 0.3 + mw, my + mw * (0.5 + mo)), fill=(90, 40, 40, 255), outline=INK, width=max(1, int(lw * 0.6)))
        else:
            line(d, [(hx0 + off * 0.3 - head_r * 0.2, my), (hx0 + off * 0.3 + head_r * 0.2, my - head_r * 0.03)], lw * 0.7, INK, rng, 0)
    im = base.resize((Wd // S, (H + 4 * S) // S), Image.LANCZOS)
    if len(_SPR) > 900:
        _SPR.clear()
    _SPR[key] = im
    return im


def paste_fig(img, spr, x, y, facing=1):
    """ставит спрайт ногами в точку (x, y); facing -1 зеркалит"""
    if facing < 0:
        spr = spr.transpose(Image.FLIP_LEFT_RIGHT)
    img.paste(spr, (int(x - spr.width / 2), int(y - spr.height + 2)), spr)


# ------------------------------------------------------------------ фоны

BG_NAMES = ["sm_exterior_dusk", "sm_entrance_night", "staff_corridor", "loading_bay_night", "store_aisle", "street_gray", "parking_dusk",
            "cream_card", "night_room", "sky_dusk"]
BG_LABELS = {"sm_exterior_dusk": "Магазин снаружи, закат", "sm_entrance_night": "Вход в магазин, ночь", "staff_corridor": "Служебный коридор",
             "loading_bay_night": "Задний двор, ночь", "store_aisle": "Торговый зал / полки", "street_gray": "Серая улица, дымка",
             "parking_dusk": "Парковка, закат", "cream_card": "Кремовая карточка", "night_room": "Тёмная комната", "sky_dusk": "Закатное небо и город"}


def _vgrad(W, H, top, bot):
    col = Image.new("RGB", (1, 2))
    col.putpixel((0, 0), tuple(top))
    col.putpixel((0, 1), tuple(bot))
    return col.resize((W, H), Image.BILINEAR)


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _skyline(d, W, horizon, seed, col, n=18, maxh=0.28, H=720, lw=3, windows=False):
    rng = random.Random(seed)
    x = -20
    while x < W:
        bw = int(W * rng.uniform(0.04, 0.1))
        bh = int(H * rng.uniform(0.06, maxh))
        c = tuple(max(0, min(255, v + rng.randint(-10, 10))) for v in col)
        rect(d, (x, horizon - bh, x + bw, horizon + 4), c, lw, rng, 1.0)
        if windows:
            for wx in range(x + 8, x + bw - 8, 14):
                for wy in range(horizon - bh + 10, horizon - 8, 18):
                    if rng.random() < .25:
                        d.rectangle((wx, wy, wx + 6, wy + 8), fill=(235, 205, 120))
        x += bw + rng.randint(-4, 14)


def _lamp(d, x, y, h, rng, lw, glow=None):
    line(d, [(x, y), (x, y - h)], lw * 1.3, INK, rng, 0.6)
    line(d, [(x - h * 0.12, y - h), (x + h * 0.12, y - h)], lw * 1.3, INK, rng, 0.4)
    d.ellipse((x - h * 0.16, y - h - 5, x - h * 0.08, y - h + 3), fill=glow or (250, 232, 170))
    d.ellipse((x + h * 0.08, y - h - 5, x + h * 0.16, y - h + 3), fill=glow or (250, 232, 170))


def _text_c(d, xy, txt, font, col, anchor="mm", stroke=0, stroke_col=None):
    d.text(xy, txt, font=font, fill=col, anchor=anchor, stroke_width=stroke, stroke_fill=stroke_col)


def make_bg(name, size, opt=None, t=0.0):
    W, H = size
    opt = opt or {}
    rng = random.Random(abs(hash(name)) % 9999)
    lw = max(2, int(H * 0.0045))
    fn = {"sm_exterior_dusk": _bg_exterior, "sm_entrance_night": _bg_entrance, "staff_corridor": _bg_corridor, "loading_bay_night": _bg_bay,
          "store_aisle": _bg_aisle, "street_gray": _bg_street, "parking_dusk": _bg_parking, "cream_card": _bg_cream, "night_room": _bg_room,
          "sky_dusk": _bg_sky}.get(name, _bg_cream)
    return fn(W, H, opt, rng, lw, t)


def _bg_cream(W, H, opt, rng, lw, t):
    return Image.new("RGB", (W, H), tuple(opt.get("color", CREAM)) if isinstance(opt.get("color"), (list, tuple)) else CREAM)


def _bg_room(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (38, 36, 52), (82, 62, 52))
    d = ImageDraw.Draw(img)
    d.rectangle((0, int(H * 0.8), W, H), fill=(92, 66, 50))
    line(d, [(0, int(H * 0.8)), (W, int(H * 0.8))], lw, INK, rng, 1)
    return img


def _sky(W, H, top, bot, hz):
    return _vgrad(W, hz, top, bot).crop((0, 0, W, hz))


def _bg_sky(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (88, 68, 110), (196, 150, 150))
    d = ImageDraw.Draw(img)
    hz = int(H * 0.78)
    d.ellipse((W * 0.78, H * 0.12, W * 0.78 + H * 0.1, H * 0.12 + H * 0.1), fill=(236, 190, 130))
    _skyline(d, W, hz, 5, (96, 82, 128), H=H, lw=lw, maxh=0.36)
    d.rectangle((0, hz, W, H), fill=(110, 98, 128))
    return img


def _bg_street(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (150, 146, 146), (206, 198, 190))
    d = ImageDraw.Draw(img)
    hz = int(H * 0.62)
    _skyline(d, W, hz, 9, (178, 176, 176), H=H, lw=max(1, lw - 1), maxh=0.4)
    d.rectangle((0, hz, W, H), fill=(190, 184, 178))
    line(d, [(0, hz), (W, hz)], lw, INK, rng, 1.2)
    fog = Image.new("RGB", (W, H), (200, 196, 190))
    return Image.blend(img, fog, 0.18)


def _bg_exterior(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (96, 76, 122), (196, 150, 160))
    d = ImageDraw.Draw(img)
    hz = int(H * 0.28)
    d.ellipse((W * 0.78, H * 0.07, W * 0.78 + H * 0.09, H * 0.07 + H * 0.09), fill=(236, 186, 120))
    for i in range(3):
        cx = W * (0.2 + i * 0.3)
        d.ellipse((cx - W * 0.1, H * 0.14 + i * 8, cx + W * 0.1, H * 0.19 + i * 8), fill=(206, 170, 176))
    _skyline(d, W, hz + 10, 21, (62, 66, 120), H=H, lw=lw, maxh=0.2)
    fy0, fy1 = int(H * 0.3), int(H * 0.66)
    rect(d, (0, fy0, W, fy1), (208, 186, 154), lw, rng, 1.2)
    line(d, [(0, fy0 + 8), (W, fy0 + 8)], lw, INK, rng, 1)
    sx0, sx1, sy0, sy1 = int(W * 0.09), int(W * 0.91), int(H * 0.34), int(H * 0.49)
    rect(d, (sx0, sy0, sx1, sy1), (62, 154, 140), lw + 1, rng, 1.2)
    _text_c(d, ((sx0 + sx1) // 2 - W * 0.06, (sy0 + sy1) // 2), "SUPERMARKET", _font(H * 0.085), (240, 236, 226))
    rect(d, (sx1 - W * 0.17, sy0 + H * 0.025, sx1 - W * 0.015, sy1 - H * 0.025), (206, 84, 66), lw, rng, 1)
    _text_c(d, (sx1 - W * 0.092, (sy0 + sy1) // 2 - H * 0.012), "OPEN", _font(H * 0.032), (250, 240, 230))
    _text_c(d, (sx1 - W * 0.092, (sy0 + sy1) // 2 + H * 0.022), "24 HOURS", _font(H * 0.026), (250, 240, 230))
    # шторка
    k = float(opt.get("shutter_open", 0.0))
    shx0, shx1, shy0, shy1 = int(W * 0.18), int(W * 0.82), int(H * 0.5), int(H * 0.64)
    rect(d, (shx0, shy0, shx1, shy1), (190, 188, 184), lw, rng, 1)
    if k < 1:
        ybot = int(shy0 + (shy1 - shy0) * (1 - k))
        d.rectangle((shx0 + 4, shy0 + 4, shx1 - 4, ybot), fill=(196, 194, 190))
        for yy in range(shy0 + 10, ybot, 9):
            d.line((shx0 + 4, yy, shx1 - 4, yy), fill=(176, 174, 170), width=1)
    glow = float(opt.get("glow", 0.0))
    if glow > 0:
        gl = Image.new("RGB", (W, H), (255, 250, 230))
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse((W * 0.3, H * 0.44, W * 0.7, H * 0.72), fill=int(255 * glow))
        m = m.filter(ImageFilter.GaussianBlur(H * 0.05))
        img.paste(gl, (0, 0), m)
        d = ImageDraw.Draw(img)
    # парковка
    d.rectangle((0, fy1, W, H), fill=(112, 100, 128))
    line(d, [(0, fy1), (W, fy1)], lw, INK, rng, 1.2)
    for i in range(7):
        x0 = W * (0.08 + i * 0.14)
        d.line((x0, fy1 + 6, x0 - (x0 - W * 0.5) * 0.9, H), fill=(232, 224, 236), width=max(1, lw - 1))
    _lamp(d, W * 0.1, fy1 + 4, H * 0.42, rng, lw)
    _lamp(d, W * 0.9, fy1 + 4, H * 0.42, rng, lw)
    return img


def _bg_entrance(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (70, 60, 100), (110, 96, 130))
    d = ImageDraw.Draw(img)
    rect(d, (0, 0, W, int(H * 0.08)), (62, 154, 140), lw, rng, 1)
    _text_c(d, (W // 2, int(H * 0.04)), "THANK YOU FOR SHOPPING WITH US", _font(H * 0.03), (226, 238, 232))
    hz = int(H * 0.62)
    d.ellipse((W * 0.52, H * 0.14, W * 0.52 + H * 0.06, H * 0.14 + H * 0.06), fill=(240, 232, 200))
    _skyline(d, W, hz, 17, (60, 62, 110), H=H, lw=lw, maxh=0.3, windows=True)
    d.rectangle((0, hz, W, H), fill=(120, 104, 128))
    for xs in (W * 0.1, W * 0.52):
        rect(d, (xs, H * 0.17, xs + W * 0.38, H * 0.85), None, lw + 1, rng, 1.2)
        line(d, [(xs + W * 0.19, H * 0.17), (xs + W * 0.19, H * 0.85)], lw, INK, rng, 1)
    d.rectangle((0, int(H * 0.85), W, H), fill=(196, 176, 140))
    d.polygon([(W * 0.22, H * 0.9), (W * 0.78, H * 0.9), (W * 0.7, H * 0.96), (W * 0.3, H * 0.96)], fill=(84, 68, 78))
    return img


def _shelves(d, x0, y0, x1, y1, rng, lw, rows=4, freezer=False):
    rect(d, (x0, y0, x1, y1), (232, 236, 238) if freezer else (214, 190, 150), lw, rng, 1)
    rh = (y1 - y0) / float(rows)
    cols = [(200, 90, 80), (222, 186, 90), (110, 160, 120), (120, 150, 190), (214, 150, 150), (180, 180, 170)]
    for r in range(rows):
        yy = y0 + r * rh
        x = x0 + 6
        while x < x1 - 14:
            w_ = rng.randint(10, 22)
            hh = rh * rng.uniform(0.5, 0.78)
            rect(d, (x, yy + rh - hh - 4, x + w_, yy + rh - 4), rng.choice(cols), max(1, lw - 1), rng, 0.6)
            x += w_ + rng.randint(1, 5)
        line(d, [(x0, yy + rh), (x1, yy + rh)], lw, INK, rng, 0.6)


def _bg_aisle(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (212, 204, 190), (190, 178, 160))
    d = ImageDraw.Draw(img)
    fz = bool(opt.get("freezer"))
    if fz:
        rect(d, (W * 0.03, H * 0.05, W * 0.97, H * 0.1), (62, 154, 140), lw, rng, 1)
        _text_c(d, (W // 2, H * 0.075), str(opt.get("label", "FROZEN")), _font(H * 0.05), (230, 240, 236))
        n = 5
        for i in range(n):
            xs = W * (0.03 + i * 0.19)
            _shelves(d, xs, H * 0.12, xs + W * 0.18, H * 0.86, rng, lw, 4, True)
    else:
        for i in range(3):
            xs = W * (0.03 + i * 0.33)
            _shelves(d, xs, H * 0.12, xs + W * 0.3, H * 0.78, rng, lw, 4)
    d.rectangle((0, int(H * 0.86), W, H), fill=(184, 172, 156))
    line(d, [(0, int(H * 0.86)), (W, int(H * 0.86))], lw, INK, rng, 1)
    return img


def _bg_corridor(W, H, opt, rng, lw, t):
    dark = float(opt.get("dark", 0.0))
    img = _vgrad(W, H, (206, 190, 164), (186, 170, 146))
    d = ImageDraw.Draw(img)
    fl = int(H * 0.84)
    d.rectangle((0, fl, W, H), fill=(178, 164, 146))
    line(d, [(0, fl), (W, fl)], lw, INK, rng, 1.2)
    for x in (W * 0.06, W * 0.26):
        line(d, [(x, H * 0.12), (x, fl)], lw * 2, (70, 96, 150), rng, 0.5)
    line(d, [(0, H * 0.34), (W * 0.36, H * 0.34)], lw * 2, (222, 150, 90), rng, 0.5)
    for i, c in enumerate([(206, 160, 100), (200, 150, 96), (190, 146, 100)]):
        rect(d, (W * 0.02 + i * W * 0.06, H * 0.24 + (i % 2) * 8, W * 0.07 + i * W * 0.06, H * 0.34), c, lw, rng, 0.8)
    # вешалка
    line(d, [(W * 0.3, H * 0.3), (W * 0.46, H * 0.3)], lw * 1.2, INK, rng, 0.5)
    rect(d, (W * 0.31, H * 0.31, W * 0.345, H * 0.5), (150, 70, 100), lw, rng, 0.8)
    rect(d, (W * 0.36, H * 0.31, W * 0.39, H * 0.46), (214, 120, 60), lw, rng, 0.8)
    # дверь
    rect(d, (W * 0.51, H * 0.28, W * 0.6, fl), (40, 40, 50), lw + 1, rng, 1)
    rect(d, (W * 0.64, H * 0.3, W * 0.68, H * 0.38), (110, 110, 118), lw, rng, 0.8)
    rect(d, (W * 0.71, H * 0.27, W * 0.78, H * 0.38), (236, 232, 222), lw, rng, 0.8)
    _text_c(d, (W * 0.745, H * 0.285), "ROTA", _font(H * 0.016), INK)
    for i in range(4):
        rect(d, (W * 0.81 + i * W * 0.045, H * 0.4, W * 0.85 + i * W * 0.045, fl), (66, 110, 190), lw, rng, 0.6)
    if dark > 0:
        img = Image.blend(img, Image.new("RGB", (W, H), (30, 30, 46)), dark)
    return img


def _bg_bay(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (36, 44, 80), (46, 56, 96))
    d = ImageDraw.Draw(img)
    d.ellipse((W * 0.06, H * 0.05, W * 0.06 + H * 0.05, H * 0.05 + H * 0.05), fill=(200, 210, 230))
    wl = int(H * 0.8)
    d.rectangle((0, int(H * 0.2), W, wl), fill=(120, 116, 118))
    line(d, [(0, int(H * 0.2)), (W, int(H * 0.2))], lw, INK, rng, 1.2)
    d.rectangle((0, wl, W, H), fill=(34, 40, 70))
    rect(d, (W * 0.03, H * 0.38, W * 0.27, wl), (90, 96, 130), lw, rng, 1)
    _text_c(d, (W * 0.15, H * 0.36), "DELIVERIES", _font(H * 0.018), (186, 192, 214))
    rect(d, (W * 0.4, H * 0.64, W * 0.5, wl), (60, 140, 100), lw, rng, 1)
    rect(d, (W * 0.64, H * 0.46, W * 0.7, wl), (82, 100, 140), lw, rng, 1)
    rect(d, (W * 0.655, H * 0.42, W * 0.69, H * 0.46), (236, 232, 222), lw, rng, 0.6)
    rect(d, (W * 0.76, H * 0.56, W * 0.8, wl), (80, 150, 120), lw, rng, 0.8)
    return img


def _bg_parking(W, H, opt, rng, lw, t):
    img = _vgrad(W, H, (150, 124, 150), (200, 170, 178))
    d = ImageDraw.Draw(img)
    hz = int(H * 0.5)
    _skyline(d, W, hz, 4, (118, 104, 140), H=H, lw=lw, maxh=0.22)
    d.rectangle((0, hz, W, H), fill=(150, 138, 156))
    line(d, [(0, hz), (W, hz)], lw, INK, rng, 1.2)
    rect(d, (W * 0.78, H * 0.28, W * 0.86, hz), (116, 128, 150), lw, rng, 1)
    rect(d, (W * 0.795, H * 0.24, W * 0.845, H * 0.28), (236, 232, 222), lw, rng, 0.6)
    for i in range(6):
        x0 = W * (0.05 + i * 0.18)
        d.line((x0, hz + 8, x0 - (x0 - W * 0.5) * 0.8, H), fill=(236, 230, 238), width=max(1, lw - 1))
    return img


# ------------------------------------------------------------------ реквизит

def _glow(img, x, y, r, col, k):
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse((x - r, y - r, x + r, y + r), fill=int(255 * max(0.0, min(1.0, k))))
    m = m.filter(ImageFilter.GaussianBlur(r * 0.45))
    img.paste(Image.new("RGB", img.size, tuple(col)), (0, 0), m)


def _item(img, it, t, W, H):
    kind = it.get("kind", "")
    t0, t1 = it.get("t0"), it.get("t1")
    if (t0 is not None and t < t0) or (t1 is not None and t > t1):
        return
    k = 1.0
    if t0 is not None and t - t0 < 0.18:
        k = 0.6 + 0.4 * ((t - t0) / 0.18)
    x, y = it.get("x", .5) * W, it.get("y", .5) * H
    sz = it.get("size", .2) * H * k
    rng = random.Random(7)
    lw = max(2, int(H * 0.0045))
    d = ImageDraw.Draw(img)
    if kind == "lantern":
        _glow(img, x, y - sz * 0.2, sz * 1.4, (255, 224, 150), 0.55 + 0.05 * math.sin(t * 5))
        d = ImageDraw.Draw(img)
        rect(d, (x - sz * 0.16, y - sz * 0.55, x + sz * 0.16, y), (206, 214, 206), lw, rng, 0.8)
        rect(d, (x - sz * 0.1, y - sz * 0.45, x + sz * 0.1, y - sz * 0.1), (255, 236, 170), lw, rng, 0.5)
        d.pieslice((x - sz * 0.2, y - sz * 0.72, x + sz * 0.2, y - sz * 0.4), 180, 360, fill=(120, 150, 130), outline=INK, width=lw)
    elif kind == "alarm_clock":
        shake = (math.sin(t * 60) * sz * 0.02) if it.get("ring") else 0.0
        x += shake
        r = sz * 0.5
        for sgn in (-1, 1):
            d.ellipse((x + sgn * r * 0.78 - r * 0.28, y - r * 1.12, x + sgn * r * 0.78 + r * 0.28, y - r * 0.6), fill=(214, 190, 120), outline=INK, width=lw)
        blob(d, (x - r, y - r, x + r, y + r), (206, 84, 66), lw + 1, rng, 0.02)
        blob(d, (x - r * 0.82, y - r * 0.82, x + r * 0.82, y + r * 0.82), (246, 240, 228), lw, rng, 0.02)
        hh, mm = float(it.get("h", 11)), float(it.get("m", 55)) + t * float(it.get("rate", 0))
        for ang, ln, w_ in ((((hh % 12) + mm / 60.0) / 12.0 * 2 * math.pi, 0.45, lw * 1.6), (mm / 60.0 * 2 * math.pi, 0.68, lw * 1.2)):
            line(d, [(x, y), (x + math.sin(ang) * r * ln, y - math.cos(ang) * r * ln)], w_, INK, rng, 0)
        for i in range(12):
            a = i / 12.0 * 2 * math.pi
            d.line((x + math.sin(a) * r * 0.7, y - math.cos(a) * r * 0.7, x + math.sin(a) * r * 0.78, y - math.cos(a) * r * 0.78), fill=INK, width=max(1, lw - 1))
    elif kind == "note":
        w_, h_ = sz * 1.3, sz * 1.5
        rect(d, (x - w_ / 2, y - h_ / 2, x + w_ / 2, y + h_ / 2), (244, 240, 230), lw, rng, 0.8)
        for i in range(1, 7):
            d.line((x - w_ / 2 + 3, y - h_ / 2 + i * h_ / 7, x + w_ / 2 - 3, y - h_ / 2 + i * h_ / 7), fill=(176, 190, 214), width=1)
        d.line((x - w_ * 0.32, y - h_ / 2, x - w_ * 0.32, y + h_ / 2), fill=(214, 140, 140), width=1)
        f = _font(sz * 0.12, False)
        yy = y - h_ / 2 + h_ / 7 * 0.75
        for ln in str(it.get("text", "")).split("\n"):
            d.text((x - w_ * 0.28, yy), ln, font=f, fill=(60, 60, 80))
            yy += h_ / 7
    elif kind == "keys":
        n = int(it.get("n", 6))
        for i in range(n):
            kx = x + (i - (n - 1) / 2.0) * sz * 0.34
            d.ellipse((kx - sz * 0.08, y - sz * 0.2, kx + sz * 0.08, y - sz * 0.04), fill=(214, 170, 60), outline=INK, width=lw)
            d.ellipse((kx - sz * 0.03, y - sz * 0.15, kx + sz * 0.03, y - sz * 0.09), fill=(255, 250, 235))
            line(d, [(kx, y - sz * 0.04), (kx, y + sz * 0.22)], lw, INK, rng, 0.3)
            line(d, [(kx, y + sz * 0.16), (kx + sz * 0.05, y + sz * 0.16)], lw, INK, rng, 0)
    elif kind == "crowbar":
        line(d, [(x, y), (x + sz * 0.9, y - sz * 0.3), (x + sz * 0.98, y - sz * 0.42)], lw * 2.2, INK, rng, 0.6)
    elif kind == "basket":
        rect(d, (x - sz * 0.25, y - sz * 0.18, x + sz * 0.25, y + sz * 0.1), (206, 70, 60), lw, rng, 0.6)
        line(d, [(x - sz * 0.25, y - sz * 0.18), (x - sz * 0.15, y - sz * 0.34), (x + sz * 0.15, y - sz * 0.34), (x + sz * 0.25, y - sz * 0.18)], lw, INK, rng, 0.3)
    elif kind == "car":
        rect(d, (x - sz * 0.6, y - sz * 0.25, x + sz * 0.6, y + sz * 0.28), (222, 118, 98), lw + 1, rng, 1)
        rect(d, (x - sz * 0.46, y - sz * 0.62, x + sz * 0.46, y - sz * 0.25), (212, 224, 232), lw, rng, 1)
        for sx in (-1, 1):
            d.ellipse((x + sx * sz * 0.42 - sz * 0.12, y - sz * 0.05, x + sx * sz * 0.42 + sz * 0.12, y + sz * 0.1), fill=(255, 244, 214), outline=INK, width=lw)
        rect(d, (x - sz * 0.22, y + sz * 0.04, x + sz * 0.22, y + sz * 0.16), (60, 50, 56), lw, rng, 0.5)
    elif kind == "sign":
        f = _font(sz * 0.32)
        txt = str(it.get("text", "STAFF ONLY"))
        tw = d.textlength(txt, font=f)
        rect(d, (x - tw / 2 - 12, y - sz * 0.25, x + tw / 2 + 12, y + sz * 0.25), (236, 232, 222), lw, rng, 0.6)
        d.text((x, y), txt, font=f, fill=INK, anchor="mm")
    elif kind == "dot":
        d.ellipse((x - sz * 0.1, y - sz * 0.1, x + sz * 0.1, y + sz * 0.1), fill=tuple(it.get("color", (206, 84, 66))))


# ------------------------------------------------------------------ карточки-инфографика

def _stick_icon(d, x, y, h, rng, lw, col=INK):
    r = h * 0.14
    d.ellipse((x - r, y - h * 0.5, x + r, y - h * 0.5 + 2 * r), fill=(246, 240, 228), outline=col, width=lw)
    line(d, [(x, y - h * 0.5 + 2 * r), (x, y + h * 0.1)], lw, col, rng, 0)
    line(d, [(x - h * 0.2, y - h * 0.18), (x, y - h * 0.3), (x + h * 0.2, y - h * 0.18)], lw, col, rng, 0)
    line(d, [(x - h * 0.17, y + h * 0.5), (x, y + h * 0.1), (x + h * 0.17, y + h * 0.5)], lw, col, rng, 0)


def _bbq(d, x, y, s, rng, lw):
    d.pieslice((x - s * 0.5, y - s * 0.3, x + s * 0.5, y + s * 0.5), 0, 180, fill=INK)
    line(d, [(x - s * 0.5, y + s * 0.1), (x + s * 0.5, y + s * 0.1)], lw, INK, rng, 0)
    for i in (-1, 0, 1):
        line(d, [(x + i * s * 0.18, y - s * 0.4), (x + i * s * 0.18 + s * 0.04, y - s * 0.62)], lw, INK, rng, 0)
    line(d, [(x - s * 0.3, y + s * 0.4), (x - s * 0.4, y + s * 0.65)], lw, INK, rng, 0)
    line(d, [(x + s * 0.3, y + s * 0.4), (x + s * 0.4, y + s * 0.65)], lw, INK, rng, 0)


def _bug(d, x, y, s, rng, lw):
    d.ellipse((x - s * 0.5, y - s * 0.45, x + s * 0.5, y + s * 0.5), fill=(130, 150, 70), outline=INK, width=lw)
    for sx in (-1, 1):
        line(d, [(x + sx * s * 0.2, y - s * 0.45), (x + sx * s * 0.3, y - s * 0.7)], lw, INK, rng, 0)
        d.ellipse((x + sx * s * 0.3 - 4, y - s * 0.7 - 4, x + sx * s * 0.3 + 4, y - s * 0.7 + 4), fill=INK)
        d.ellipse((x + sx * s * 0.17 - 5, y - s * 0.1 - 5, x + sx * s * 0.17 + 5, y - s * 0.1 + 5), fill=INK)
    line(d, [(x - s * 0.15, y + s * 0.2), (x, y + s * 0.26), (x + s * 0.15, y + s * 0.2)], lw, INK, rng, 0)


def _pop(t, t0, dur=0.22):
    if t < t0:
        return 0.0
    return min(1.0, (t - t0) / dur)


def card(img, c, t, W, H):
    d = ImageDraw.Draw(img)
    rng = random.Random(3)
    lw = max(2, int(H * 0.005))
    kind = c.get("type", "title")
    title = str(c.get("title", ""))
    ft = _font(H * 0.065)
    if kind in ("title", "keys", "grid", "compare"):
        d.text((W / 2, H * 0.19), title, font=ft, fill=INK, anchor="mm")
    if kind == "keys":
        n = int(c.get("n", 6))
        d.text((W * 0.1, H * 0.46), str(c.get("label", "Keyholders")), font=_font(H * 0.032, False), fill=(110, 100, 94), anchor="lm")
        for i in range(n):
            a = _pop(t, 0.4 + i * 0.18)
            if a <= 0:
                continue
            kx, ky = W * 0.3 + i * W * 0.055, H * 0.46
            sc = H * 0.14 * a
            _item(img, {"kind": "keys", "n": 1, "x": kx / W, "y": ky / H, "size": sc / H * 1.4}, t, W, H)
        a = _pop(t, 0.4 + n * 0.18)
        if a > 0:
            d.text((W * 0.83, H * 0.46), str(c.get("value", n)), font=_font(H * 0.07), fill=INK, anchor="mm")
    elif kind == "grid":
        cols, rows = int(c.get("cols", 52)), int(c.get("rows", 7))
        total = int(c.get("total", cols * rows))
        cw = W * 0.84 / cols
        x0, y0 = W * 0.08, H * 0.3
        hi = int(c.get("hilite", -1))
        shown = int(total * min(1.0, t / max(0.3, float(c.get("reveal", 1.2)))))
        for i in range(min(shown, total)):
            gx, gy = x0 + (i % cols) * cw, y0 + (i // cols) * cw
            fillc = (206, 84, 66) if (i == hi and t > float(c.get("reveal", 1.2))) else None
            d.rectangle((gx + 1, gy + 1, gx + cw - 2, gy + cw - 2), fill=fillc, outline=(120, 100, 90), width=1)
        if c.get("sub") and t > float(c.get("reveal", 1.2)):
            d.text((W / 2, H * 0.62), str(c["sub"]), font=_font(H * 0.04), fill=(140, 120, 104), anchor="mm")
    elif kind == "compare":
        L, R = c.get("left", {}), c.get("right", {})
        for side, sx in ((L, W * 0.25), (R, W * 0.75)):
            a = _pop(t, 0.4 if side is L else 0.9)
            if a <= 0:
                continue
            ic = side.get("icon", "stick")
            if ic == "bbq":
                _bbq(d, sx, H * 0.44, H * 0.2 * a, rng, lw)
            elif ic == "crowbar":
                line(d, [(sx - H * 0.08, H * 0.52), (sx + H * 0.08, H * 0.34)], lw * 3, INK, rng, 0.5)
            elif ic == "crowd":
                for i in range(48):
                    _stick_icon(d, sx - W * 0.1 + (i % 12) * W * 0.018, H * 0.38 + (i // 12) * H * 0.055, H * 0.08, rng, 2)
            else:
                _stick_icon(d, sx, H * 0.43, H * 0.22 * a, rng, lw)
            d.text((sx, H * 0.62), str(side.get("label", "")), font=_font(H * 0.034), fill=INK, anchor="mm")
        d.text((W / 2, H * 0.44), "VS", font=_font(H * 0.05), fill=(130, 120, 110), anchor="mm")
        if c.get("note") and t > 1.4:
            d.text((W / 2, H * 0.72), str(c["note"]), font=_font(H * 0.032), fill=(130, 120, 110), anchor="mm")
    elif kind == "problem":
        a = _pop(t, 0.1)
        _bug(d, W / 2, H * 0.22, H * 0.11 * a, rng, lw)
        d.text((W / 2, H * 0.36), str(c.get("kicker", "")), font=_font(H * 0.035), fill=(120, 108, 100), anchor="mm")
        d.text((W / 2, H * 0.46), title, font=_font(H * 0.075), fill=INK, anchor="mm")
    elif kind == "number":
        d.text((W / 2, H * 0.42), str(c.get("num", "")), font=_font(H * 0.26), fill=INK, anchor="mm")
        d.text((W / 2, H * 0.68), str(c.get("label", "")), font=_font(H * 0.05), fill=(120, 108, 100), anchor="mm")
    elif kind == "title" and c.get("sub"):
        d.text((W / 2, H * 0.4), str(c["sub"]), font=_font(H * 0.045, False), fill=(120, 108, 100), anchor="mm")


# ------------------------------------------------------------------ сцена: герои, толпа, события

def _ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def _hero_spec(cfg, cid):
    chars = (cfg.get("stick_chars") or {})
    sp = dict(chars.get(cid) or {})
    sp.setdefault("kind", "hero")
    if sp["kind"] == "hero":
        sp.setdefault("cloth", "#f0eee6")
        sp.setdefault("apron", "#3a9a8a")
        sp.setdefault("hat", "#c0392b")
    sp.setdefault("seed", abs(hash(cid)) % 997)
    return sp


def _look_state(ev, t, x_fig):
    """события look/startle: -> (face 0|±1, look, hop)"""
    face, look, hop = 0, 0.0, 0.0
    for e in ev or []:
        if t < e["t"]:
            continue
        if e.get("kind") == "look":
            delay = abs(e["x"] - x_fig) * 0.5 * float(e.get("spread", 1.0))
            if t >= e["t"] + delay:
                face = 1 if e["x"] >= x_fig else -1
                look = 1.0
        elif e.get("kind") == "startle":
            u = t - e["t"] - abs(e.get("x", .5) - x_fig) * 0.25
            if 0 <= u < 0.35:
                hop = math.sin(u / 0.35 * math.pi)
    return face, look, hop


def draw_scene(img, cfg, s, t, dur, talk=0.0):
    """рисует героев, толпу, реквизит и карточку поверх фона. s["stick"] - словарь сцены"""
    W, H = img.size
    k = s.get("stick") or {}
    ev = k.get("events") or []
    if k.get("card"):
        card(img, k["card"], t, W, H)
    for it in k.get("items") or []:
        if it.get("z", 5) < 5:
            _item(img, it, t, W, H)
    figs = []     # (y, callable)
    cr = k.get("crowd")
    if cr:
        rng = random.Random(int(cr.get("seed", 1)))
        n = int(cr.get("n", 30))
        for i in range(n):
            u, v = rng.random(), rng.random()
            x = cr.get("x0", .1) + (cr.get("x1", .9) - cr.get("x0", .1)) * u
            y = cr.get("y0", .6) + (cr.get("y1", .9) - cr.get("y0", .6)) * v
            hh = cr.get("h0", .2) + (cr.get("h1", .4) - cr.get("h0", .2)) * v
            spec = {"kind": cr.get("kind", "zombie"), "cloth": CLOTH_POOL[rng.randrange(len(CLOTH_POOL))], "hat": HAT_POOL[rng.randrange(len(HAT_POOL))],
                    "tie": rng.random() < .25, "seed": rng.randrange(1, 9999)}
            ph = rng.random()
            sp = float(cr.get("speed", 0.0))
            face = int(cr.get("face", -1))
            figs.append((y, x, hh, spec, ph, sp, face, cr.get("pose", "shamble"), "crowd"))
    for c in k.get("cast") or []:
        spec = _hero_spec(cfg, c.get("id", "hero")) if c.get("kind", "hero") == "hero" else {"kind": c.get("kind", "zombie"), "cloth": c.get("cloth", "#8a98a6"), "hat": c.get("hat"), "seed": c.get("seed", 5)}
        figs.append((c.get("y", .86), c.get("x", .5), c.get("h", .4), spec, c.get("phase", 0.0), 0.0, c.get("face", 1), c.get("pose", "stand"), c))
    figs.sort(key=lambda f: f[0])
    for y, x, hh, spec, ph, sp, face, pose, ref in figs:
        c = ref if isinstance(ref, dict) else {}
        t0, t1 = c.get("t0"), c.get("t1")
        if (t0 is not None and t < t0) or (t1 is not None and t > t1):
            continue
        xx, yy = x, y
        if c.get("x1") is not None and dur > 0:
            u = _ease((t - float(c.get("tm0", 0.0))) / max(0.2, float(c.get("tm1", dur)) - float(c.get("tm0", 0.0))))
            xx = x + (c["x1"] - x) * u
            yy = y + (c.get("y1", y) - y) * u
        if sp:
            xx = x + (-sp * t) * (1 if face < 0 else -1) * 0.5
        fz, lk, hop = _look_state(ev, t, xx)
        f = fz or face
        walking = pose in ("walk", "shamble", "panic") or (c.get("x1") is not None and abs(c["x1"] - x) > 0.01)
        if c.get("x1") is not None and abs(c["x1"] - x) > 0.01 and pose == "stand":
            pose = "walk"
        phase = (ph + t * (0.9 if pose != "shamble" else 0.45)) % 1.0 if walking else 0.0
        if fz and ref == "crowd" or (fz and isinstance(ref, str)):
            phase = (ph + t * 0.2) % 1.0
        mouth = 0.0
        if spec.get("kind") == "hero" and c.get("talk", True):
            mouth = max(0.0, min(1.0, talk))
        elif spec.get("kind") == "zombie":
            mouth = 0.5 + 0.5 * math.sin(t * 4 + ph * 6) if lk or pose == "shamble" else 0.2
        hpx = int(round(hh * H / 6.0)) * 6
        spr = figure(spec, max(24, hpx), phase, pose, lk * 0.6, mouth, 0.0)
        px_, py_ = xx * W, yy * H - hop * H * 0.03
        paste_fig(img, spr, px_, py_, f)
        if isinstance(c, dict) and c.get("item"):
            _item(img, {"kind": c["item"], "x": xx + (0.05 * f), "y": yy - hh * 0.35, "size": hh * 0.4}, t, W, H)
    for it in k.get("items") or []:
        if it.get("z", 5) >= 5:
            _item(img, it, t, W, H)
    lt = k.get("light") or {}
    if lt.get("vignette"):
        vg = Image.new("L", (W, H), 0)
        ImageDraw.Draw(vg).ellipse((-W * 0.25, -H * 0.3, W * 1.25, H * 1.3), fill=255)
        vg = vg.filter(ImageFilter.GaussianBlur(H * 0.25))
        dark = Image.new("RGB", (W, H), (10, 10, 20))
        inv = ImageChops.invert(vg).point(lambda p: int(p * float(lt["vignette"])))
        img.paste(dark, (0, 0), inv)
    if lt.get("glow"):
        gx, gy, gr, gk = lt["glow"]
        _glow(img, gx * W, gy * H, gr * H, (255, 226, 160), gk)
    return img


# ------------------------------------------------------------------ подписи по одному слову

def caption_at(img, text, ta, tb, t, size=0.075, y=0.82):
    """одно слово в такт озвучке: слова делят окно [ta, tb] пропорционально длине"""
    words = [w for w in str(text).replace("\n", " ").split(" ") if w]
    if not words or tb <= ta or not (ta <= t <= tb):
        return img
    wts = [max(2, len(w)) for w in words]
    u = (t - ta) / float(tb - ta) * sum(wts)
    acc, cur = 0.0, words[-1]
    for w, wt in zip(words, wts):
        if u < acc + wt:
            cur = w
            break
        acc += wt
    W, H = img.size
    f = _font(H * size)
    d = ImageDraw.Draw(img)
    d.text((W / 2, H * y), cur.upper().strip(".,!?;:…—-"), font=f, fill=(30, 22, 24), anchor="mm", stroke_width=max(2, int(H * 0.008)), stroke_fill=(255, 222, 228))
    return img


# ------------------------------------------------------------------ план без ИИ: сцены по ключевым словам

import re as _re

_KW = {
    "zombie": ("zombie", "dead", "undead", "horde", "crowd", "зомби", "мертв", "мёртв", "орда", "толп", "өлі", "топ "),
    "door": ("door", "key", "lock", "staff", "дверь", "двер", "ключ", "замок", "есік", "кілт"),
    "clock": ("clock", "alarm", "hour", "minute", "time", "час", "будильник", "минут", "время", "сағат"),
    "store": ("supermarket", "store", "shop", "market", "магазин", "супермаркет", "дүкен"),
    "night": ("night", "dark", "midnight", "ночь", "ночью", "темно", "тёмн", "түн"),
    "shelf": ("shelf", "shelves", "freezer", "aisle", "food", "полк", "морозил", "еда", "продукт", "тамақ"),
    "sound": ("sound", "noise", "knock", "bang", "alarm", "scream", "звук", "шум", "стук", "грохот", "дыбыс"),
    "vs": (" vs ", " versus ", " против ", " қарсы "),
    "note": ("note", "letter", "message", "записк", "письм", "хат"),
    "car": ("car", "truck", "van", "машин", "грузовик"),
}


def _has(txt, key):
    t = " " + txt.lower() + " "
    return any(w in t for w in _KW[key])


def stickify(cfg, topic=""):
    """превращает общий план (фразы и тайминги) в стикмен-сцены по смыслу фраз; ИИ-режиссёры потом улучшают каждую сцену"""
    cfg = dict(cfg)
    cfg["style"] = "stick"
    cfg["size"] = [1280, 720]
    cfg["captions"] = True
    cfg["chars"] = {}
    cfg["stick_chars"] = {"hero": {"kind": "hero", "cloth": "#f0eee6", "apron": "#3a9a8a", "hat": "#c0392b", "seed": 11}}
    n = len(cfg.get("scenes", []))
    flip = 1
    for i, s in enumerate(cfg["scenes"]):
        shown = str(s.get("text", ""))
        txt = (shown + " " + str(s.get("note_frame", ""))).strip()
        nums = _re.findall(r"\d+(?:[.,]\d+)?%?", txt)
        k = {"cast": [], "items": [], "events": []}
        bg, opt = "staff_corridor", {}
        z = _has(txt, "zombie")
        if _has(txt, "vs") and len(txt) > 8:
            bg = "cream_card"
            parts = _re.split(r"\s+(?:vs|versus|против|қарсы)\s+", shown or txt, flags=_re.I)
            k["card"] = {"type": "compare", "title": (topic or "")[:30].upper(), "left": {"icon": "stick", "label": parts[0][:28]}, "right": {"icon": "crowd", "label": (parts[1] if len(parts) > 1 else "")[:28]}}
        elif nums and len(txt) < 90 and not z and i % 3 == 1:
            bg = "cream_card"
            k["card"] = {"type": "number", "num": nums[0], "label": _re.sub(r"\d+(?:[.,]\d+)?%?", "", shown).strip()[:40]}
        elif z:
            big = _has(txt, "store") or i % 2 == 0
            bg, opt = ("sm_exterior_dusk", {"shutter_open": 0, "glow": .5}) if big else ("street_gray", {})
            k["crowd"] = ({"n": 46, "x0": .3, "x1": .7, "y0": .66, "y1": .82, "h0": .12, "h1": .2, "seed": 3 + i, "pose": "stand"} if big else
                          {"n": 22, "x0": .05, "x1": .95, "y0": .6, "y1": .98, "h0": .3, "h1": .6, "seed": 3 + i, "speed": .02})
            if _has(txt, "sound"):
                k["events"].append({"t": 0.5, "kind": "look", "x": .5})
        elif _has(txt, "clock"):
            bg = "night_room"
            k["items"].append({"kind": "alarm_clock", "x": .5, "y": .5, "size": .55, "h": 11, "m": 55, "rate": .2})
        elif _has(txt, "door"):
            bg = "staff_corridor"
            k["cast"].append({"id": "hero", "x": .34, "y": .9, "h": .45, "face": 1, "pose": "carry", "talk": True})
            k["items"].append({"kind": "keys", "x": .62, "y": .5, "size": .3, "n": 6, "t0": .4})
        elif _has(txt, "shelf"):
            bg, opt = "store_aisle", ({"freezer": 1} if "freez" in txt.lower() or "морозил" in txt.lower() else {})
            k["cast"].append({"id": "hero", "x": .3 if flip > 0 else .7, "y": .92, "h": .5, "face": flip, "pose": "stand", "talk": True})
        elif _has(txt, "store"):
            bg, opt = "sm_exterior_dusk", {"shutter_open": 0, "glow": .3}
            k["cast"].append({"id": "hero", "x": .25, "y": .9, "h": .3, "face": 1, "pose": "walk", "x1": .45, "tm0": 0.0, "tm1": float(s.get("dur", 3))})
        elif _has(txt, "note"):
            bg = "night_room"
            k["items"].append({"kind": "note", "x": .5, "y": .48, "size": .45, "text": _re.sub(r"\s+", " ", shown)[:40]})
        elif _has(txt, "night"):
            bg = "loading_bay_night"
            k["cast"].append({"id": "hero", "x": .5, "y": .9, "h": .36, "face": flip, "pose": "stand", "talk": True})
        else:
            bg = ["staff_corridor", "store_aisle", "loading_bay_night", "parking_dusk"][i % 4]
            k["cast"].append({"id": "hero", "x": .35 if flip > 0 else .65, "y": .92, "h": .48, "face": flip, "pose": "stand", "talk": True})
        flip = -flip
        s["bg"], s["bg_opt"], s["stick"] = bg, opt, k
        s["actors"], s["props"] = [], []
        s["grade"], s["grade_amount"] = "day", 0.0
        s["transition"] = "cut"
        s["cam"] = {"zoom": [1.0, 1.04] if i % 2 == 0 else [1.05, 1.0], "cx": .5, "cy": .5}
    return cfg
