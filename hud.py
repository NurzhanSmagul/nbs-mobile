"""2D overlay for game videos (Pillow). Everything scales with u = img.width / 1080.
Style: big bold white text with thick dark stroke + soft shadow, rounded dark translucent panels, gold accents."""
import math
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .ff import asset

GOLD = (255, 200, 61)
SILVER = (215, 220, 232)
BRONZE = (222, 140, 80)
PINK = (255, 70, 150)
CYAN = (60, 220, 255)
DARK = (20, 18, 24)

_fonts = {}
_spr = {}


def font(size, weight=800):
    key = (int(size), int(weight))
    if key not in _fonts:
        f = ImageFont.truetype(asset('fonts', 'Montserrat.ttf'), max(6, int(size)))
        try:
            f.set_variation_by_axes([weight])
        except Exception:
            pass
        _fonts[key] = f
    return _fonts[key]


def _u(img):
    return img.width / 1080.0


def _ease_back(k):
    k = max(0.0, min(1.0, k)) - 1
    return k * k * (2.7 * k + 1.7) + 1


def _sprite(s, size, color, stroke, stroke_color, weight, shadow):
    key = (s, int(size), tuple(color), int(stroke), tuple(stroke_color), weight, shadow)
    sp = _spr.get(key)
    if sp is not None:
        return sp
    f = font(size, weight)
    d = ImageDraw.Draw(Image.new('L', (4, 4)))
    bb = d.textbbox((0, 0), s, font=f, stroke_width=stroke)
    pad = int(stroke + size * 0.25) + 4
    w, h = bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2
    im = Image.new('RGBA', (max(1, w), max(1, h)), (0, 0, 0, 0))
    ox, oy = pad - bb[0], pad - bb[1]
    if shadow:
        sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((ox + size * 0.04, oy + size * 0.07), s, font=f, fill=(0, 0, 0, 150), stroke_width=stroke,
                                stroke_fill=(0, 0, 0, 150))
        im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(max(1, size * 0.05))))
    ImageDraw.Draw(im).text((ox, oy), s, font=f, fill=tuple(color) + ((255,) if len(color) == 3 else ()),
                            stroke_width=stroke, stroke_fill=tuple(stroke_color))
    # remember where the text box sits inside the sprite (for anchoring)
    sp = (im, ox + bb[0], oy + bb[1], bb[2] - bb[0], bb[3] - bb[1])
    if len(_spr) > 3000:
        _spr.clear()
    _spr[key] = sp
    return sp


def text_size(s, size, weight=800, stroke=0):
    f = font(size, weight)
    bb = ImageDraw.Draw(Image.new('L', (4, 4))).textbbox((0, 0), s, font=f, stroke_width=stroke)
    return bb[2] - bb[0], bb[3] - bb[1]


def text(img, xy, s, size=60, color=(255, 255, 255), stroke=None, stroke_color=DARK, anchor='mm', shadow=True, weight=800,
         max_width=None, scale=1.0):
    """Draw text. size is in 1080-wide units (scaled automatically). Returns the drawn box."""
    if not s:
        return None
    u = _u(img)
    sz = size * u * scale
    st = int(round((stroke if stroke is not None else size * 0.12) * u * scale))
    if max_width:
        tw, _ = text_size(s, sz, weight, st)
        mw = max_width * u
        if tw > mw:
            sz = sz * mw / tw
            st = max(1, int(st * mw / tw))
    sz = max(6, int(sz))
    im, tx, ty, tw, th = _sprite(s, sz, color, st, stroke_color, weight, shadow)
    x, y = xy
    ax, ay = anchor[0], anchor[1]
    bx = x - (tw / 2 if ax == 'm' else (tw if ax == 'r' else 0))
    by = y - (th / 2 if ay == 'm' else (th if ay in ('b', 'd') else 0))
    img.paste(im, (int(bx - tx), int(by - ty)), im)
    return (bx, by, bx + tw, by + th)


def panel(img, box, color=(15, 15, 25, 170), radius=24, border=None, border_w=3):
    u = _u(img)
    x0, y0, x1, y1 = [int(v) for v in box]
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    key = ('panel', w, h, tuple(color), int(radius * u), tuple(border) if border else None)
    pim = _spr.get(key)
    if pim is None:
        pim = Image.new('RGBA', (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(pim)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(radius * u), fill=tuple(color),
                            outline=tuple(border) if border else None, width=max(1, int(border_w * u)) if border else 0)
        _spr[key] = pim
    img.paste(pim, (x0, y0), pim)


def flag(img, code, xy, height=60, anchor='mm', shadow=True):
    from .assets import flag_rgba
    u = _u(img)
    h = max(8, int(height * u))
    im = flag_rgba(code, h)
    x, y = xy
    bx = x - (im.width / 2 if anchor[0] == 'm' else (im.width if anchor[0] == 'r' else 0))
    by = y - (im.height / 2 if anchor[1] == 'm' else (im.height if anchor[1] == 'b' else 0))
    if shadow:
        key = ('fshadow', code, h)
        sh = _spr.get(key)
        if sh is None:
            a = im.split()[3].point(lambda v: int(v * 0.45))
            sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
            sh.putalpha(a)
            sh = sh.filter(ImageFilter.GaussianBlur(max(1, h * 0.06)))
            _spr[key] = sh
        img.paste(sh, (int(bx + h * 0.05), int(by + h * 0.08)), sh)
    img.paste(im, (int(bx), int(by)), im)
    return im.width


def _dot(img, center, r, color):
    d = ImageDraw.Draw(img)
    x, y = center
    d.ellipse([x - r - 2, y - r - 2, x + r + 2, y + r + 2], fill=DARK)
    d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(color))


def leaderboard(img, rows, xy=(40, 260), width=420, title=None, max_rows=8, k=1.0, highlight=None, lang='en', row_h=58):
    """rows: dicts {'name','flag','color','value','out'}; ordered best first."""
    u = _u(img)
    x0, y0 = xy[0] * u, xy[1] * u
    rows = rows[:max_rows]
    slide = (1 - _ease_back(k)) * -(width + 60) * u
    x0 += slide
    rh = row_h * u
    top = y0
    hh = 0
    if title:
        hh = 56 * u
    panel(img, (x0, top, x0 + width * u, top + hh + rh * len(rows) + 14 * u), (12, 12, 22, 175), 22)
    if title:
        text(img, (x0 + width * u / 2, top + 30 * u), title, 34, GOLD, anchor='mm', max_width=width - 30, shadow=False)
    for i, r in enumerate(rows):
        y = top + hh + 8 * u + i * rh + rh / 2
        out = r.get('out')
        place_col = [GOLD, SILVER, BRONZE][i] if (i < 3 and not out) else (200, 200, 210)
        if highlight is not None and (highlight == i or highlight == r.get('name')):
            panel(img, (x0 + 6 * u, y - rh / 2 + 3 * u, x0 + width * u - 6 * u, y + rh / 2 - 3 * u), (255, 200, 61, 70), 14)
        text(img, (x0 + 30 * u, y), str(i + 1), 34, place_col if not out else (120, 120, 130), anchor='mm', stroke=4)
        cx = x0 + 78 * u
        if r.get('flag'):
            flag(img, r['flag'], (cx, y), 36, anchor='mm', shadow=False)
        elif r.get('color'):
            _dot(img, (cx, y), 15 * u, r['color'])
        val = r.get('value')
        vw = 0
        if val:
            b = text(img, (x0 + width * u - 18 * u, y), str(val), 28, (230, 230, 240) if not out else (120, 120, 130), anchor='rm', stroke=3)
            vw = (b[2] - b[0]) / u + 14 if b else 0
        name_col = (255, 255, 255) if not out else (130, 130, 140)
        b = text(img, (x0 + 112 * u, y), r.get('name', ''), 32, name_col, anchor='lm', stroke=4, max_width=width - 112 - 18 - vw)
        if out and b:
            ImageDraw.Draw(img).line([(b[0], y), (b[2], y)], fill=(230, 60, 60), width=max(2, int(4 * u)))


def banner(img, s, y=330, k=1.0, color=GOLD, size=110, sub=None, sub_color=(255, 255, 255)):
    u = _u(img)
    sc = max(0.05, _ease_back(k))
    alpha_ok = k > 0.02
    if not alpha_ok:
        return
    text(img, (img.width / 2, y * u), s, size, color, anchor='mm', max_width=1000, scale=sc, stroke=size * 0.14)
    if sub:
        text(img, (img.width / 2, (y + size * 0.85) * u), sub, size * 0.42, sub_color, anchor='mm', max_width=980, scale=sc)


def counter(img, label, value, xy, color=(255, 255, 255), icon=None, size=40):
    u = _u(img)
    s = '%s  %s' % (label, value)
    w, h = text_size(s, size * u, 800, int(size * 0.12 * u))
    x, y = xy[0] * u, xy[1] * u
    pad = 22 * u
    panel(img, (x, y - h / 2 - pad * 0.6, x + w + pad * 2 + (40 * u if icon else 0), y + h / 2 + pad * 0.6), (12, 12, 22, 175), 30)
    tx = x + pad
    if icon:
        _dot(img, (x + pad + 14 * u, y), 13 * u, icon)
        tx += 40 * u
    text(img, (tx, y), s, size, color, anchor='lm', stroke=size * 0.1, shadow=False)


def versus(img, left, right, k=1.0, y=250):
    """left/right: dicts {name, flag, color, value}"""
    u = _u(img)
    sc = max(0.05, _ease_back(k))
    W = img.width
    cy = y * u
    panel(img, (30 * u, cy - 95 * u, W - 30 * u, cy + 95 * u), (12, 12, 22, 175), 30)
    for side, d in ((-1, left), (1, right)):
        cx = W / 2 + side * 270 * u
        if d.get('flag'):
            flag(img, d['flag'], (cx, cy - 30 * u), 70 * sc)
        elif d.get('color'):
            _dot(img, (cx, cy - 30 * u), 30 * u * sc, d['color'])
        text(img, (cx, cy + 32 * u), d.get('name', ''), 36, (255, 255, 255), anchor='mm', max_width=380, scale=sc)
        if d.get('value') is not None:
            text(img, (W / 2 + side * 105 * u, cy), str(d['value']), 64, d.get('color') or (255, 255, 255), anchor='mm', scale=sc, stroke=8)
    text(img, (W / 2, cy), 'VS', 50, GOLD, anchor='mm', scale=sc, stroke=6)


def countdown(img, n, k):
    """n: 3/2/1 or 'GO!'; k 0..1 progress within this second"""
    s = str(n)
    sc = 1.6 - 0.6 * _ease_back(min(1.0, k * 2.5))
    col = GOLD if s not in ('GO!', 'GO', 'СТАРТ!', 'СТАРТ') else (90, 255, 120)
    if k > 0.85:
        sc *= 1 + (k - 0.85) * 2
    text(img, (img.width / 2, img.height * 0.40), s, 240, col, anchor='mm', scale=sc, stroke=26)


def rich_text(img, xy, parts, size=60, stroke=None, stroke_color=DARK, anchor='mm', shadow=True, weight=800, max_width=None):
    """One line made of differently coloured parts [(text, colour), ...] on a common baseline. Returns the drawn box."""
    parts = [(str(t), tuple(c)) for t, c in parts if t]
    if not parts:
        return None
    full = ''.join(t for t, _ in parts)
    u = _u(img)
    sz = size * u
    st = int(round((stroke if stroke is not None else size * 0.12) * u))
    if max_width:
        tw, _ = text_size(full, sz, weight, st)
        if tw > max_width * u:
            k = max_width * u / tw
            sz, st = sz * k, max(1, int(st * k))
    sz = max(6, int(sz))
    key = ('rich', tuple(parts), sz, st, tuple(stroke_color), weight, shadow)
    sp = _spr.get(key)
    if sp is None:
        f = font(sz, weight)
        d = ImageDraw.Draw(Image.new('L', (4, 4)))
        bb = d.textbbox((0, 0), full, font=f, stroke_width=st)
        pad = int(st + sz * 0.25) + 4
        im = Image.new('RGBA', (bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2), (0, 0, 0, 0))
        ox, oy = pad - bb[0], pad - bb[1]
        xs, acc = [], ''
        for t, _ in parts:
            xs.append(d.textlength(acc, font=f))
            acc += t
        if shadow:
            sh = Image.new('RGBA', im.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((ox + sz * 0.04, oy + sz * 0.07), full, font=f, fill=(0, 0, 0, 150), stroke_width=st,
                                    stroke_fill=(0, 0, 0, 150))
            im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(max(1, sz * 0.05))))
        di = ImageDraw.Draw(im)
        for (t, c), x in zip(parts, xs):        # all strokes first, then all fills
            di.text((ox + x, oy), t, font=f, fill=tuple(stroke_color), stroke_width=st, stroke_fill=tuple(stroke_color))
        for (t, c), x in zip(parts, xs):
            di.text((ox + x, oy), t, font=f, fill=c + ((255,) if len(c) == 3 else ()))
        sp = (im, ox + bb[0], oy + bb[1], bb[2] - bb[0], bb[3] - bb[1])
        if len(_spr) > 3000:
            _spr.clear()
        _spr[key] = sp
    im, tx, ty, tw, th = sp
    x, y = xy
    bx = x - (tw / 2 if anchor[0] == 'm' else (tw if anchor[0] == 'r' else 0))
    by = y - (th / 2 if anchor[1] == 'm' else (th if anchor[1] in ('b', 'd') else 0))
    img.paste(im, (int(bx - tx), int(by - ty)), im)
    return (bx, by, bx + tw, by + th)


def _norm_word(w):
    return w.lower().strip('!?.,:;«»"\'()')


def caption(img, s, y=1350, size=84, highlight_words=None):
    """Commentator subtitle: big bold words, names of participants highlighted in gold, max 2 balanced lines.
    y in output pixels."""
    if not s:
        return
    u = _u(img)
    words = []
    for w in s.split():                 # a lone dash / punctuation never starts a new line
        if words and not any(ch.isalnum() for ch in w):
            words[-1] = words[-1] + '\u00a0' + w
        else:
            words.append(w)
    lines = [words]
    if text_size(s, size * u)[0] > 960 * u and len(words) > 1:
        best = None
        for k in range(1, len(words)):
            a, b = ' '.join(words[:k]), ' '.join(words[k:])
            m = max(text_size(a, size * u)[0], text_size(b, size * u)[0])
            if best is None or m < best[0]:
                best = (m, k)
        lines = [words[:best[1]], words[best[1]:]]
    hl = set(_norm_word(w) for w in (highlight_words or []) if w)
    for i, ws in enumerate(lines):
        yy = y + (i - (len(lines) - 1) / 2) * size * 1.12 * u
        parts = []
        for j, w in enumerate(ws):
            col = GOLD if _norm_word(w) in hl else (255, 255, 255)
            parts.append((w + (' ' if j < len(ws) - 1 else ''), col))
        rich_text(img, (img.width / 2, yy), parts, size, stroke=size * 0.16, anchor='mm', max_width=1010)


def name_tag(img, xy, s, color=(255, 255, 255), bg=(0, 0, 0, 150), size=34, flag_code=None, flag=None):
    u = _u(img)
    code = flag_code or flag
    w, h = text_size(s, size * u, 800, 0)
    fw = (size * 1.6 * u) if code else 0
    x, y = xy
    pad = 12 * u
    x0, y0 = x - (w + fw) / 2 - pad, y - h / 2 - pad * 0.7
    panel(img, (x0, y0, x0 + w + fw + pad * 2, y + h / 2 + pad * 0.7), bg, 16)
    if code:
        globals()['flag'](img, code, (x0 + pad + fw / 2 - 4 * u, y), size * 0.9, shadow=False)
    text(img, (x0 + pad + fw, y), s, size, color, anchor='lm', stroke=0, shadow=False)
    ImageDraw.Draw(img).polygon([(x - 9 * u, y + h / 2 + pad * 0.7), (x + 9 * u, y + h / 2 + pad * 0.7), (x, y + h / 2 + pad * 0.7 + 12 * u)],
                                fill=(0, 0, 0))


def progress(img, xy, w, k, color=GOLD, label=None, h=26):
    u = _u(img)
    x, y = xy[0] * u, xy[1] * u
    W, H = w * u, h * u
    panel(img, (x, y, x + W, y + H), (12, 12, 22, 190), H / u / 2)
    if k > 0:
        panel(img, (x + 4 * u, y + 4 * u, x + 4 * u + (W - 8 * u) * min(1.0, k), y + H - 4 * u), tuple(color) + (255,), (H - 8 * u) / u / 2)
    if label:
        text(img, (x + W / 2, y - 26 * u), label, 30, (255, 255, 255), anchor='mm', stroke=4)


def _crown(img, cx, cy, s):
    d = ImageDraw.Draw(img)
    pts = [(cx - s, cy + s * 0.5), (cx - s, cy - s * 0.3), (cx - s * 0.5, cy + s * 0.05), (cx, cy - s * 0.6),
           (cx + s * 0.5, cy + s * 0.05), (cx + s, cy - s * 0.3), (cx + s, cy + s * 0.5)]
    d.polygon(pts, fill=GOLD, outline=DARK)
    d.line(pts + [pts[0]], fill=DARK, width=max(2, int(s * 0.08)))
    for px in (-s * 0.5, 0, s * 0.5):
        d.ellipse([cx + px - s * 0.1, cy + s * 0.2 - s * 0.1, cx + px + s * 0.1, cy + s * 0.2 + s * 0.1], fill=(230, 50, 70))


def winner(img, name, flag=None, color=None, k=1.0, title=None, lang='en', y=560):
    u = _u(img)
    sc = max(0.05, _ease_back(k))
    W = img.width
    cy = y * u
    if title is None:
        title = {'ru': 'ПОБЕДИТЕЛЬ!', 'kk': 'ЖЕҢІМПАЗ!'}.get(lang, 'WINNER!')
    panel(img, (W / 2 - 400 * u * sc, cy - 200 * u * sc, W / 2 + 400 * u * sc, cy + 230 * u * sc), (12, 12, 22, 190), 40, border=GOLD)
    _crown(img, W / 2, cy - 200 * u * sc, 55 * u * sc)
    text(img, (W / 2, cy - 105 * u * sc), title, 78, GOLD, anchor='mm', scale=sc, stroke=10)
    if flag:
        globals()['flag'](img, flag, (W / 2, cy + 20 * u * sc), 130 * sc)
    elif color:
        _dot(img, (W / 2, cy + 20 * u * sc), 60 * u * sc, color)
    text(img, (W / 2, cy + 160 * u * sc), name, 70, (255, 255, 255), anchor='mm', scale=sc, max_width=760, stroke=9)
    # confetti
    if k > 0.3:
        import random
        rnd = random.Random(7)
        d = ImageDraw.Draw(img)
        t = (k - 0.3) * 3
        for i in range(60):
            x = rnd.uniform(0, W)
            yy = (rnd.uniform(-300, 200) + t * rnd.uniform(200, 500)) * u
            c = rnd.choice([GOLD, PINK, CYAN, (120, 255, 120), (255, 255, 255)])
            s = rnd.uniform(8, 16) * u
            a = rnd.uniform(0, 6.28) + t * 3
            pts = [(x + math.cos(a + q) * s, yy + math.sin(a + q) * s * 0.5) for q in (0, 1.6, 3.14, 4.7)]
            d.polygon(pts, fill=c)


def cta(img, s, k=1.0, y=1560):
    u = _u(img)
    sc = max(0.05, _ease_back(k))
    W = img.width
    cy = y * u
    w, h = text_size(s, 50 * u * sc, 800)
    w = min(w, 940 * u)
    panel(img, (W / 2 - w / 2 - 40 * u, cy - 55 * u * sc, W / 2 + w / 2 + 40 * u, cy + 55 * u * sc), (255, 200, 61, 235), 34)
    text(img, (W / 2, cy), s, 50, DARK, anchor='mm', scale=sc, stroke=0, shadow=False, max_width=940)
    # bouncing arrow pointing down (to the comments)
    import time as _t
    bob = math.sin(k * 12) * 8 * u
    d = ImageDraw.Draw(img)
    ax, ay = W / 2, cy + 80 * u + bob
    d.polygon([(ax - 26 * u, ay), (ax + 26 * u, ay), (ax, ay + 30 * u)], fill=GOLD, outline=DARK)


def title_card(img, top, bottom=None, k=1.0, y=420):
    u = _u(img)
    sc = max(0.05, _ease_back(k))
    text(img, (img.width / 2, y * u), top, 96, (255, 255, 255), anchor='mm', scale=sc, max_width=1010, stroke=13)
    if bottom:
        text(img, (img.width / 2, (y + 110) * u), bottom, 62, GOLD, anchor='mm', scale=sc, max_width=1000, stroke=9)


def apply_on_array(arr, fn):
    import numpy as np
    pil = Image.fromarray(arr)
    fn(pil)
    return np.asarray(pil)
