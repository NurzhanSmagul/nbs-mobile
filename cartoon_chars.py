# -*- coding: utf-8 -*-
"""cartoon_chars.py - NBS PREMIUM v4.7: parametric 2D cartoon characters.

Public API
    LOOK_DEFAULT, PRESET_LOOKS, OUTFITS, EXPRESSIONS, POSES, PROPS
    draw_character(look, pose, size_px, facing=1, light=None) -> PIL.Image RGBA (size_px x size_px)
    character_anchors(look, pose, size_px, facing=1)           -> dict of px points (head, mouth, hand_l, hand_r, feet)
    blink_at(t, seed)                                           -> 0 / .5 / 1
    character_sheet(out_png, looks)
    list_options()

Conventions: the image is square (size_px x size_px), feet at bottom-centre, transparent background.
The body (feet..top of head) fills about 78 % of the height, the rest is head-room for hats / raised arms.
Only PIL + numpy + stdlib. Python 3.8+.
"""
import os
import math
import json
import random
from collections import OrderedDict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageFont

PLUM = (36, 23, 38)

# --------------------------------------------------------------------------------------
# look dictionary
# --------------------------------------------------------------------------------------
LOOK_DEFAULT = {
    "skin": "#f5c9a0",
    "hair": {"style": "short", "color": "#4a3224"},
    "top": "#4a7bc8",
    "top_stripes": False,
    "pants": "#2d3b6e",
    "shoes": "#4a3424",          # None = barefoot
    "hat": "none",               # none|shako|shako_tall|cap|tophat|bonnet|helmet|beret
    "mustache": "none",          # none|plain|handlebar|walrus
    "beard": "none",             # none|goatee|full|white
    "glasses": False,
    "cane": False,
    "build": "adult",            # adult|stout|kid
    "age": "adult",              # young|adult|old
    "outfit": "civilian",        # civilian|soldier|officer|pajama|hoodie|dress|frock|coat|kidcoat
    "extra": {},
}

HAIR_STYLES = ["short", "bangs", "bald", "messy", "long", "bun", "curly", "none"]
HATS = ["none", "shako", "shako_tall", "cap", "tophat", "bonnet", "helmet", "beret"]
MUSTACHES = ["none", "plain", "handlebar", "walrus"]
BEARDS = ["none", "goatee", "full", "white"]
BUILDS = ["adult", "stout", "kid"]
AGES = ["young", "adult", "old"]

# outfit presets: they sit UNDER the explicit look keys (explicit keys win)
OUTFITS = {
    "civilian": {"top": "#4a7bc8", "pants": "#2d3b6e", "shoes": "#4a3424",
                 "extra": {"collar": "#f1efe6", "legs": "pants"}},
    "soldier": {"top": "#357650", "pants": "#dcd7c6", "shoes": "#2a2628", "hat": "shako",
                "extra": {"belts": True, "collar": "#c0353a", "epaulette": "#d3c677", "buttons": "#d3c677",
                          "plume": "#4f9a3c", "legs": "line", "hat_col": "#3a3d47"}},
    "officer": {"top": "#2f6b4a", "pants": "#dcd7c6", "shoes": "#2a2628", "hat": "shako_tall", "build": "stout",
                "mustache": "handlebar",
                "extra": {"sash": "#c0353a", "collar": "#e0b44a", "epaulette": "#e0b44a", "buttons": "#e0b44a",
                          "plume": "#d24646", "legs": "line", "hat_col": "#3a3d47", "medals": True, "epaulette_big": True}},
    "pajama": {"top": "#9db7e8", "pants": "#9db7e8", "shoes": None,
               "extra": {"legs": "pants", "pj_dots": "#f4e7a0", "collar": "#dfe7f8"}},
    "hoodie": {"top": "#d8453f", "pants": "#3b4a78", "shoes": "#e8e0ee",
               "extra": {"hood": True, "pocket": True, "legs": "pants", "strings": True}},
    "dress": {"top": "#d4533f", "pants": "#2d3b6e", "shoes": "#2a2628",
              "extra": {"flare": 0.9, "belt": "#5560c0", "legs": "line", "bow": "#5560c0"}},
    "frock": {"top": "#3a4a9a", "pants": "#3a4a9a", "shoes": "#2a2628", "hat": "tophat", "mustache": "plain",
              "extra": {"vest": "#e3c66a", "flare": 0.35, "arm": "sleeve", "legs": "line", "hat_col": "#2a2630",
                        "hat_band": "#c0353a", "collar": "#f1efe6"}},
    "coat": {"top": "#6a3f94", "pants": "#3a2a4a", "shoes": "#2a2628",
             "extra": {"flare": 0.4, "scarf": "#e3b84a", "legs": "line", "buttons": "#d3c677"}},
    "kidcoat": {"top": "#f0a02e", "pants": "#3a4a9a", "shoes": "#2a2628", "build": "kid", "hat": "beret",
                "extra": {"legs": "line", "stripe_col": "#fff2c9", "hat_col": "#93c6f9", "buttons": "#b5651b"}},
}

# ready looks for every character used in the finished clips + a few extra
PRESET_LOOKS = {
    "soldier": {"outfit": "soldier", "skin": "#ffe2c2", "hair": {"style": "short", "color": "#4a3224"},
                "mustache": "none"},
    "soldier_mustache": {"outfit": "soldier", "skin": "#f5c9a0", "hair": {"style": "short", "color": "#2b2020"},
                         "mustache": "plain"},
    "soldier_dark": {"outfit": "soldier", "skin": "#c99067", "hair": {"style": "short", "color": "#1c1416"}},
    "officer": {"outfit": "officer", "skin": "#f5c9a0", "hair": {"style": "short", "color": "#2b2020"}},
    "friend_hoodie": {"outfit": "hoodie", "skin": "#f5c9a0", "hair": {"style": "bangs", "color": "#b98a5c"},
                      "top": "#d8453f"},
    "hero_guy": {"outfit": "civilian", "skin": "#e8b98a", "hair": {"style": "messy", "color": "#1a1420"},
                 "top": "#e6e2d4", "top_stripes": True, "pants": "#242f5c", "shoes": "#3a2a30", "age": "young",
                 "extra": {"stripe_col": "#8a8e9a", "arm": "skin", "legs": "pants"}},
    "hero_old": {"outfit": "civilian", "skin": "#e8c6a4", "hair": {"style": "messy", "color": "#e4e4e6"},
                 "top": "#e6e2d4", "top_stripes": True, "pants": "#242f5c", "shoes": "#3a2a30", "age": "old",
                 "beard": "white", "glasses": True, "cane": True, "mustache": "none",
                 "extra": {"stripe_col": "#8a8e9a", "arm": "skin", "legs": "pants"}},
    "kid": {"outfit": "kidcoat", "skin": "#f3dcc4", "hair": {"style": "short", "color": "#6a4a2a"}},
    "kid_pajama": {"outfit": "pajama", "build": "kid", "skin": "#f3dcc4", "hair": {"style": "messy", "color": "#6a4a2a"}},
    "tourist_man": {"outfit": "frock", "skin": "#f8d3ae", "hair": {"style": "short", "color": "#4a3020"},
                    "mustache": "plain", "cane": True},
    "tourist_woman": {"outfit": "dress", "skin": "#ffe2c2", "hair": {"style": "long", "color": "#e8cf8a"},
                      "hat": "bonnet"},
    "tourist_parent": {"outfit": "coat", "skin": "#efc096", "hair": {"style": "bun", "color": "#5a3a2a"}},
    "sleepy_pajama": {"outfit": "pajama", "skin": "#e8b98a", "hair": {"style": "messy", "color": "#1a1420"}},
}

# --------------------------------------------------------------------------------------
# expressions
# --------------------------------------------------------------------------------------
# lid: eye openness 0..1 (.55 = the house "half-closed" look), kind: open|arc_up|arc_down|dazed|squint
# brow: (angle, raise, asym)   angle>0 inner ends DOWN (stern), <0 inner ends UP (worried)
EXPR = {
    "neutral":      dict(kind="open", lid=0.55, brow=(0.0, 0.0, 0.0), mouth="flat"),
    "stern":        dict(kind="open", lid=0.45, brow=(0.9, -0.02, 0.0), mouth="flat_down"),
    "smirk":        dict(kind="open", lid=0.5, brow=(0.2, 0.02, 0.5), mouth="smirk"),
    "grin":         dict(kind="open", lid=0.72, brow=(-0.1, 0.05, 0.0), mouth="grin"),
    "laugh":        dict(kind="arc_up", lid=0.0, brow=(-0.2, 0.07, 0.0), mouth="laugh"),
    "nervous":      dict(kind="open", lid=0.95, brow=(-0.6, 0.04, 0.0), mouth="wavy", pup=0.7, sweat=True),
    "shock":        dict(kind="open", lid=1.0, brow=(-0.2, 0.12, 0.0), mouth="o_big", pup=0.55, big=1.3),
    "relief":       dict(kind="arc_down", lid=0.0, brow=(-0.35, 0.05, 0.0), mouth="smile"),
    "sleepy":       dict(kind="open", lid=0.2, brow=(-0.15, -0.03, 0.0), mouth="flat", bags=0.6),
    "red_eyes":     dict(kind="open", lid=0.82, brow=(-0.2, -0.0, 0.0), mouth="flat", red=True, bags=1.0),
    "yawn":         dict(kind="squint", lid=0.0, brow=(-0.3, 0.06, 0.0), mouth="yawn"),
    "whistle":      dict(kind="open", lid=0.5, brow=(-0.1, 0.07, 0.3), mouth="whistle"),
    "smile_closed": dict(kind="open", lid=0.6, brow=(-0.1, 0.03, 0.0), mouth="smile"),
    "dazed":        dict(kind="dazed", lid=1.0, brow=(-0.4, 0.0, 0.2), mouth="wavy"),
    "pained":       dict(kind="squint", lid=0.0, brow=(-0.8, 0.0, 0.0), mouth="grimace", sweat=True),
    "worried":      dict(kind="open", lid=0.85, brow=(-0.9, 0.03, 0.0), mouth="frown_small", pup=0.85),
    "surprised_ok": dict(kind="open", lid=1.0, brow=(-0.1, 0.1, 0.0), mouth="o_small", pup=0.8),
    "sad":          dict(kind="open", lid=0.5, brow=(-1.0, 0.0, 0.0), mouth="frown"),
    "angry":        dict(kind="open", lid=0.6, brow=(1.2, -0.04, 0.0), mouth="grimace"),
    "wink":         dict(kind="open", lid=0.7, brow=(0.0, 0.04, 0.0), mouth="grin", wink=True),
}
EXPRESSIONS = list(EXPR.keys())

POSES = ["stand", "walk", "march", "run", "sit", "lie_phone", "hold_phone", "point", "hammer",
         "yawn_stretch", "shuffle_old", "wave", "shrug", "think", "bed_sit", "hands_up", "cheer"]
PROPS = ["phone", "hammer", "cane", "rifle"]
MOUTHS = ["auto", "flat", "flat_down", "smile", "smirk", "grin", "laugh", "o_small", "o_big", "yawn", "whistle",
          "wavy", "grimace", "frown", "frown_small"]

BUILD = {
    "adult": dict(leg=1.50, TL=0.92, bw=0.64, sw=0.52, arm=1.14, hs=1.0, pw=0.15),
    "stout": dict(leg=1.20, TL=0.98, bw=0.86, sw=0.60, arm=1.10, hs=1.04, pw=0.19),
    "kid":   dict(leg=0.80, TL=0.62, bw=0.50, sw=0.40, arm=0.82, hs=1.14, pw=0.12),
}


def _hexc(h):
    if h is None:
        return None
    if isinstance(h, (tuple, list)):
        return tuple(int(v) for v in h[:3])
    h = str(h).lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except Exception:
        return (128, 128, 128)


def _mul(c, k):
    if not isinstance(k, (tuple, list)):
        k = (k, k, k)
    return tuple(max(0, min(255, int(c[i] * k[i]))) for i in range(3))


def _mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _ss(a, b, x):
    t = max(0.0, min(1.0, (x - a) / float(b - a))) if b != a else 1.0
    return t * t * (3 - 2 * t)


def _lerp(a, b, t):
    return a + (b - a) * t


# --------------------------------------------------------------------------------------
# look resolution
# --------------------------------------------------------------------------------------
def resolve_look(look):
    """LOOK_DEFAULT <- outfit preset <- explicit look (explicit keys win). Returns a fresh dict."""
    look = dict(look or {})
    outfit = look.get("outfit", LOOK_DEFAULT["outfit"])
    if outfit not in OUTFITS:
        outfit = "civilian"
    res = json.loads(json.dumps(LOOK_DEFAULT))
    pre = json.loads(json.dumps(OUTFITS[outfit]))
    for k, v in pre.items():
        if k == "extra":
            res["extra"].update(v)
        else:
            res[k] = v
    for k, v in look.items():
        if k == "extra":
            res["extra"].update(v or {})
        elif k == "hair":
            if isinstance(v, str):
                v = {"style": v}
            h = dict(res["hair"])
            h.update(v or {})
            res["hair"] = h
        else:
            res[k] = v
    res["outfit"] = outfit
    if res["build"] not in BUILD:
        res["build"] = "adult"
    if res["hat"] not in HATS:
        res["hat"] = "none"
    if res["hair"].get("style") not in HAIR_STYLES:
        res["hair"]["style"] = "short"
    if res["mustache"] not in MUSTACHES:
        res["mustache"] = "none"
    if res["beard"] not in BEARDS:
        res["beard"] = "none"
    return res


# --------------------------------------------------------------------------------------
# drawing tile
# --------------------------------------------------------------------------------------
class Tile(object):
    """RGBA canvas; coordinates are in 'u' (head widths), origin at (ox, oy) px, k px per u."""

    def __init__(self, w, h, k, ox, oy):
        self.w, self.h, self.k, self.ox, self.oy = int(w), int(h), float(k), float(ox), float(oy)
        self.im = Image.new("RGBA", (self.w, self.h), PLUM + (0,))

    def P(self, x, y):
        return (self.ox + x * self.k, self.oy + y * self.k)

    def PP(self, pts):
        return [(self.ox + x * self.k, self.oy + y * self.k) for x, y in pts]

    def _box(self, pp, pad):
        xs = [p[0] for p in pp]
        ys = [p[1] for p in pp]
        x0 = max(0, int(min(xs) - pad))
        y0 = max(0, int(min(ys) - pad))
        x1 = min(self.w, int(max(xs) + pad) + 1)
        y1 = min(self.h, int(max(ys) + pad) + 1)
        return x0, y0, x1, y1

    def _put(self, mask, col, x0, y0, alpha=1.0):
        if isinstance(col, Image.Image):
            lay = col.convert("RGBA")
        else:
            lay = Image.new("RGBA", mask.size, tuple(col[:3]) + (255,))
        if alpha < 1.0:
            mask = mask.point(lambda v: int(v * alpha))
        lay.putalpha(mask)
        self.im.alpha_composite(lay, (x0, y0))

    # ---- filled polygon with plum outline (thick at the bottom), optional gradient / crescent / details
    def blob(self, pts, fill, ow=0.05, thin=0.55, shift=(0.3, 0.8), ink=PLUM, outline=True,
             grad=None, cres=None, detail=None, alpha=1.0):
        if len(pts) < 3:
            return None
        pp = self.PP(pts)
        owp = ow * self.k
        pad = owp * 2.5 + 3
        x0, y0, x1, y1 = self._box(pp, pad)
        w, h = x1 - x0, y1 - y0
        if w < 2 or h < 2:
            return None
        loc = [(x - x0, y - y0) for x, y in pp]
        fm = Image.new("L", (w, h), 0)
        ImageDraw.Draw(fm).polygon(loc, fill=255)
        if outline and ow > 0:
            im_ = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(im_)
            d.polygon([(x + shift[0] * owp, y + shift[1] * owp) for x, y in loc], fill=255)
            d.line(loc + [loc[0]], fill=255, width=max(1, int(round(owp * thin * 2))), joint="curve")
            self._put(im_, ink, x0, y0, alpha)
        if grad is not None or detail is not None:
            patch = Image.new("RGB", (w, h), tuple(fill[:3]))
            if detail is not None:
                detail(ImageDraw.Draw(patch), x0, y0)
            arr = np.asarray(patch, np.float32)
            if grad is not None:
                lo, dvec, ex = grad
                gx0, gy0, gx1, gy1 = [v for v in ex]
                yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                xx += x0
                yy += y0
                span = max(1.0, (gx1 - gx0) * abs(dvec[0]) + (gy1 - gy0) * abs(dvec[1]))
                t = ((xx - gx0) * dvec[0] + (yy - gy0) * dvec[1]) / span
                if dvec[0] < 0:
                    t = ((xx - gx1) * dvec[0] + (yy - gy0) * dvec[1]) / span
                t = np.clip(t, 0, 1)
                arr = arr * (1 - t * (1 - lo))[..., None]
            col_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        else:
            col_img = tuple(fill[:3])
        self._put(fm, col_img, x0, y0, alpha)
        if cres is not None:
            dx, dy, mulc, blur = cres
            m2 = Image.new("L", (w, h), 0)
            ImageDraw.Draw(m2).polygon([(x + dx * self.k, y + dy * self.k) for x, y in loc], fill=255)
            cm = ImageChops.subtract(fm, m2)
            cm = cm.filter(ImageFilter.GaussianBlur(max(0.5, blur * self.k)))
            cm = ImageChops.multiply(cm, fm)
            self._put(cm, _mul(tuple(fill[:3]), mulc), x0, y0, alpha)
        return (x0, y0, w, h, fm)

    def ell_pts(self, cx, cy, rx, ry, n=36, rot=0.0):
        cr, sr = math.cos(rot), math.sin(rot)
        out = []
        for i in range(n):
            t = 2 * math.pi * i / n
            x, y = rx * math.cos(t), ry * math.sin(t)
            out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
        return out

    def ell(self, cx, cy, rx, ry, fill, ow=0.03, rot=0.0, **kw):
        return self.blob(self.ell_pts(cx, cy, rx, ry, 36, rot), fill, ow=ow, **kw)

    # ---- thick polyline (round joints)
    def stroke(self, pts, w, col, alpha=1.0):
        if len(pts) < 2:
            return
        pp = self.PP(pts)
        wp = max(1.0, w * self.k)
        x0, y0, x1, y1 = self._box(pp, wp + 2)
        ww, hh = x1 - x0, y1 - y0
        if ww < 2 or hh < 2:
            return
        loc = [(x - x0, y - y0) for x, y in pp]
        m = Image.new("L", (ww, hh), 0)
        d = ImageDraw.Draw(m)
        d.line(loc, fill=255, width=int(round(wp)), joint="curve")
        r = wp / 2.0
        for (x, y) in (loc if wp > 4 else [loc[0], loc[-1]]):
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        self._put(m, col, x0, y0, alpha)

    def tube(self, pts, w, col, ow=0.03, ink=PLUM):
        self.stroke(pts, w + 2 * ow, ink)
        self.stroke(pts, w, col)

    def dot(self, x, y, r, col=PLUM, ring=None):
        self.blob(self.ell_pts(x, y, r, r, 20), col, ow=0.0, outline=False)
        if ring:
            self.stroke(self.ell_pts(x, y, r, r, 20) + [self.ell_pts(x, y, r, r, 20)[0]], ring[0], ring[1])


def _bez(p0, p1, p2, n=14):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in np.linspace(0, 1, n)]


def _rot(pts, ang, c=(0.0, 0.0)):
    ca, sa = math.cos(ang), math.sin(ang)
    return [(c[0] + (x - c[0]) * ca - (y - c[1]) * sa, c[1] + (x - c[0]) * sa + (y - c[1]) * ca) for x, y in pts]


def _head_pts(g=0.0, scale=(1.0, 1.0), off=(0.0, 0.0), n=96, t0=0.0, t1=2 * math.pi):
    pts = []
    for i in range(n):
        t = t0 + (t1 - t0) * i / float(n - 1 if t1 - t0 < 6.2 else n)
        x = 0.5 * math.sin(t) * (1 + 0.12 * math.cos(t))
        c = math.cos(t)
        y = -0.47 * c * (1 + (0.05 * c ** 7 if c > 0 else 0))
        if x * g > 0:
            x *= 1 + 0.08 * abs(g)
        pts.append((x * scale[0] + off[0], y * scale[1] + off[1]))
    return pts


# --------------------------------------------------------------------------------------
# pose solving
# --------------------------------------------------------------------------------------
def _ik(a, b, c, l1, l2, bias):
    """2-bone IK. a=root, c=target (tuples). Returns (elbow, end). bias=(bx,by): prefer elbow in this direction."""
    dx, dy = c[0] - a[0], c[1] - a[1]
    d = math.hypot(dx, dy)
    d = max(1e-4, d)
    reach = (l1 + l2) * 0.998
    if d > reach:
        k = reach / d
        dx, dy, d = dx * k, dy * k, reach
    x = (d * d + l1 * l1 - l2 * l2) / (2 * d)
    hh = math.sqrt(max(0.0, l1 * l1 - x * x))
    ux, uy = dx / d, dy / d
    mx, my = a[0] + ux * x, a[1] + uy * x
    c1 = (mx - uy * hh, my + ux * hh)
    c2 = (mx + uy * hh, my - ux * hh)
    s1 = (c1[0] - mx) * bias[0] + (c1[1] - my) * bias[1]
    s2 = (c2[0] - mx) * bias[0] + (c2[1] - my) * bias[1]
    el = c1 if s1 >= s2 else c2
    return el, (a[0] + dx, a[1] + dy)


def _act_spec(act, p, B, A, pose):
    """Returns the rig description for an action. Left/right = screen sides when facing=+1."""
    s = math.sin(2 * math.pi * p)
    c = math.cos(2 * math.pi * p)
    sw = B["sw"]
    arm = B["arm"]
    d = dict(hipx=0.0, lift_hip=0.0, lean=0.0, hd=(0.0, 0.0), headrot=None, tilt=0.0,
             feet=[(-0.34, 0.0), (0.34, 0.0)], hands=[(-0.12, arm * 0.96), (0.12, arm * 0.96)],
             prop=None, sit=False, hipy=None, expr=None, bendhint=[(-1, 0.7), (1, 0.7)], root=(0.0, 0.0),
             shrug=0.0, phone_at=None)
    st = 1.0 - 0.5 * A
    if act == "stand":
        br = 0.012 * s
        d["lift_hip"] = br
        d["hands"] = [(-0.14, arm * 0.97 + br), (0.14, arm * 0.97 + br)]
    elif act in ("walk", "march", "run"):
        ph = 2 * math.pi * p
        if act == "walk":
            S_, L_, AR, ln = 0.40 * st, 0.28, 0.30, 3.0
        elif act == "march":
            S_, L_, AR, ln = 0.36 * st, 0.50, 0.26, 1.0
        else:
            S_, L_, AR, ln = 0.85, 0.75, 0.55, 14.0
        feet = []
        for k, sg in enumerate((-1, 1)):
            phk = ph + (0 if k == 0 else math.pi)
            fx = sg * 0.30 + S_ * math.sin(phk)
            lift = L_ * max(0.0, math.cos(phk)) ** (1.0 if act != "run" else 0.8)
            feet.append((fx, lift))
        d["feet"] = feet
        d["lean"] = ln + 10 * A
        hands = []
        for k, sg in enumerate((-1, 1)):
            phk = ph + (math.pi if k == 0 else 0)
            sx = AR * math.sin(phk)
            if act == "run":
                hands.append((sg * 0.20 + sx * 1.3, arm * 0.62 - 0.25 * max(0, math.cos(phk)) - 0.15))
            else:
                hands.append((sg * 0.12 + sx, arm * 0.95 - 0.1 * abs(sx)))
        d["hands"] = hands
        d["lift_hip"] = -0.03 * abs(math.cos(ph)) * (1 if act != "run" else 2.5)
        if act == "run":
            d["lift_hip"] = -0.12 * abs(math.sin(ph)) - 0.05
            d["bendhint"] = [(-0.3, 1.0), (0.3, 1.0)]
        if act == "march":
            d["hands"][1] = (0.20, arm * 0.35)
            d["hands"][0] = (-0.10 + 0.1 * math.sin(ph), arm * 0.95)
            d["bendhint"][1] = (1, 0.2)
    elif act == "sit":
        d["sit"] = True
        d["hipy"] = -B["leg"] * 0.47
        d["feet"] = [(-0.12 + 0.95, 0.0), (0.18 + 0.95, 0.0)]
        d["hands"] = [(-0.05, arm * 0.78), (0.10, arm * 0.78)]
        d["lean"] = 2.0
    elif act == "bed_sit":
        d["sit"] = True
        d["hipy"] = -B["leg"] * 0.5
        d["feet"] = [(0.55, 0.0), (0.85, -0.04)]
        d["lean"] = 7.0 + 10 * A + 1.5 * s
        d["hd"] = (0.05, 0.06)
        d["tilt"] = 4.0
        d["hands"] = [(0.20, arm * 0.72), (0.40, arm * 0.78)]
        d["bendhint"] = [(-1, 0.6), (1, 0.6)]
    elif act == "lie_phone":
        # lying on the side, head to the right; the phone is held in front of the face (below it, toward viewer)
        d["root"] = (0.55, 0.0)
        d["hipy"] = -0.70
        d["hipx"] = -1.05
        d["lean"] = 90.0
        d["headrot"] = 90.0
        d["feet"] = [(-2.55, -0.55), (-2.35, -0.40)]
        d["hands"] = [(0.95, 0.35), (1.15, 0.5)]
        d["bendhint"] = [(0, 1.0), (0, 1.0)]
        d["phone_at"] = "hands"
        d["hd"] = (0.0, 0.0)
        d["lie"] = True
    elif act == "hold_phone":
        d["hands"] = [(0.44, arm * 0.64), (-0.40, arm * 0.64)]
        d["tilt"] = 4.0
        d["hd"] = (0.06, 0.07)
        d["lean"] = 2.0
        d["prop"] = "phone"
        d["phone_at"] = "hands"
        d["bendhint"] = [(-1, 0.9), (1, 0.9)]
        d["lift_hip"] = 0.01 * s
    elif act == "point":
        d["hands"] = [(-0.16, arm * 0.97), (arm * 0.99, -0.10 + 0.03 * s)]
        d["lean"] = 3.0
        d["bendhint"] = [(-1, 0.7), (0.1, 1.0)]
        d["tilt"] = -3.0
    elif act == "hammer":
        k = 0.5 - 0.5 * math.cos(2 * math.pi * p)           # 0 up .. 1 strike
        k2 = k ** 2.2
        d["hands"] = [(-0.16, arm * 0.9), (_lerp(0.45, 0.95, k2), _lerp(-0.95, 0.55, k2))]
        d["lean"] = _lerp(-2, 14, k2)
        d["hd"] = (_lerp(0.0, 0.14, k2), _lerp(0, 0.04, k2))
        d["prop"] = "hammer"
        d["bendhint"] = [(-1, 0.7), (0.2, 1.0)]
        d["hipy_extra"] = 0.05 * k2
    elif act == "yawn_stretch":
        k = 0.5 - 0.5 * math.cos(2 * math.pi * p)
        d["hands"] = [(_lerp(-0.2, -0.60, k), _lerp(arm * 0.9, -arm * 0.95, k)),
                      (_lerp(0.2, 0.60, k), _lerp(arm * 0.9, -arm * 0.95, k))]
        d["lean"] = -5.0 * k
        d["hd"] = (-0.03 * k, -0.03 * k)
        d["tilt"] = -7.0 * k
        d["bendhint"] = [(-1, 0.3), (1, 0.3)]
        d["expr"] = "yawn"
        d["lift_hip"] = -0.02 * k
    elif act == "shuffle_old":
        ph = 2 * math.pi * p
        feet = []
        for k, sg in enumerate((-1, 1)):
            phk = ph + (0 if k == 0 else math.pi)
            feet.append((sg * 0.16 + 0.22 * math.sin(phk), 0.08 * max(0.0, math.cos(phk))))
        d["feet"] = feet
        d["lean"] = 17.0 + 8 * A
        d["hd"] = (0.22, 0.10)
        d["tilt"] = 6.0
        d["hands"] = [(-0.50, arm * 0.45), (0.28 + 0.05 * s, arm * 0.97)]
        d["bendhint"] = [(-1, -0.2), (1, 0.4)]
        d["lift_hip"] = -0.03 * abs(math.cos(ph))
        d["shrink"] = 0.07
    elif act == "wave":
        d["hands"] = [(-0.14, arm * 0.97), (0.55 + 0.22 * math.sin(2 * math.pi * p * 2), -0.62 - 0.04 * c)]
        d["bendhint"] = [(-1, 0.7), (0.9, 0.5)]
        d["tilt"] = 4.0
        d["lean"] = 1.0
    elif act == "shrug":
        k = 0.5 - 0.5 * math.cos(2 * math.pi * min(1.0, p * 2.0)) if p < 0.5 else 1.0 - (p - 0.5) * 0.4
        k = max(0.0, min(1.0, k))
        d["hands"] = [(_lerp(-0.14, -0.95, k), _lerp(arm * 0.97, 0.30, k)),
                      (_lerp(0.14, 0.95, k), _lerp(arm * 0.97, 0.30, k))]
        d["shrug"] = 0.09 * k
        d["tilt"] = 7.0 * k
        d["hd"] = (0.0, 0.07 * k)
        d["bendhint"] = [(-1, 0.4), (1, 0.4)]
    elif act == "think":
        d["hands"] = [(0.20, arm * 0.50), (0.18, -0.30)]
        d["bendhint"] = [(-0.2, 1.0), (0.8, 0.9)]
        d["tilt"] = 7.0
        d["hd"] = (0.04, 0.03)
        d["lean"] = 1.0
    elif act == "hands_up":
        d["hands"] = [(-0.55, -arm * 0.97 + 0.1 * s), (0.55, -arm * 0.97 - 0.1 * s)]
        d["bendhint"] = [(-1, 0.3), (1, 0.3)]
        d["lean"] = -2.0
        d["lift_hip"] = 0.0
    elif act == "cheer":
        ph = 2 * math.pi * p * 2
        d["hands"] = [(-0.65, -arm * 0.85 + 0.15 * math.sin(ph)), (0.65, -arm * 0.85 - 0.15 * math.sin(ph))]
        d["bendhint"] = [(-1, 0.3), (1, 0.3)]
        d["lift_hip"] = -0.08 * abs(math.sin(ph / 2.0))
        d["tilt"] = 5 * math.sin(ph / 2.0)
        d["feet"] = [(-0.42, 0.0), (0.42, 0.0)]
    else:
        return _act_spec("stand", p, B, A, pose)
    return d


# --------------------------------------------------------------------------------------
# face
# --------------------------------------------------------------------------------------
def _mouth_geom(shape, openv, wide):
    return shape, openv, wide


def _draw_mouth(T, shape, cx, cy, talk, wide, col_ink=PLUM):
    inner = (92, 26, 40)
    tongue = (222, 104, 112)
    sw_ = 0.024

    def poly_mouth(pts, teeth=False, tg=False):
        T.blob(pts, inner, ow=0.02, thin=0.9, shift=(0, 0))
        if teeth:
            top = [p for p in pts if p[1] <= cy + 0.005]
            xs = [p[0] for p in pts]
            tp = [(min(xs) + 0.012, cy + 0.003), (max(xs) - 0.012, cy + 0.003),
                  (max(xs) - 0.02, cy + 0.03), (min(xs) + 0.02, cy + 0.03)]
            T.blob(tp, (248, 244, 236), ow=0.0, outline=False)
        if tg:
            ys = [p[1] for p in pts]
            xs = [p[0] for p in pts]
            T.blob(T.ell_pts(cx, max(ys) - 0.025, (max(xs) - min(xs)) * 0.28, 0.03, 16), tongue, ow=0.0, outline=False)

    # talking overrides closed mouths (lip-sync)
    closed = ("flat", "flat_down", "smile", "smirk", "frown", "frown_small", "whistle", "wavy")
    if talk > 0.04 and shape in closed:
        shape = "talk_wide" if shape in ("smile", "smirk") else "talk"
    if shape in ("grin", "laugh", "o_small", "o_big", "yawn", "grimace") and talk >= 0.0:
        pass
    if shape == "talk" or shape == "talk_wide":
        rx = (0.055 if shape == "talk" else 0.075) + 0.02 * talk
        ry = 0.012 + 0.075 * talk
        if shape == "talk_wide":
            pts = [(cx - rx, cy)]
            pts += [(cx + rx * math.cos(a), cy + ry * 1.2 * math.sin(a)) for a in np.linspace(0, math.pi, 12)][::-1]
            pts = [(cx - rx, cy - 0.01), (cx + rx, cy - 0.01)] + \
                  [(cx + rx * math.cos(a) * 0.95, cy - 0.01 + ry * 1.25 * math.sin(a)) for a in np.linspace(0, math.pi, 14)]
            poly_mouth(pts, teeth=talk > 0.4, tg=talk > 0.55)
        else:
            poly_mouth(T.ell_pts(cx, cy + ry * 0.4, rx, ry, 20), teeth=False, tg=talk > 0.6)
        return
    if shape == "flat":
        T.stroke(_bez((cx - 0.06, cy), (cx, cy + 0.008), (cx + 0.06, cy), 8), sw_, col_ink)
    elif shape == "flat_down":
        T.stroke(_bez((cx - 0.06, cy + 0.014), (cx, cy - 0.012), (cx + 0.06, cy + 0.014), 8), sw_, col_ink)
    elif shape == "frown":
        T.stroke(_bez((cx - 0.07, cy + 0.025), (cx, cy - 0.025), (cx + 0.07, cy + 0.025), 8), sw_, col_ink)
    elif shape == "frown_small":
        T.stroke(_bez((cx - 0.045, cy + 0.015), (cx, cy - 0.012), (cx + 0.045, cy + 0.015), 8), sw_, col_ink)
    elif shape == "smile":
        T.stroke(_bez((cx - 0.075, cy - 0.01), (cx, cy + 0.05), (cx + 0.075, cy - 0.01), 10), sw_, col_ink)
    elif shape == "smirk":
        pts = _bez((cx - 0.06, cy + 0.006), (cx + 0.01, cy + 0.02), (cx + 0.085, cy - 0.03), 10)
        T.stroke(pts, sw_, col_ink)
        T.stroke([(cx + 0.085, cy - 0.03), (cx + 0.10, cy - 0.045)], sw_ * 0.8, col_ink)
    elif shape == "grin":
        pts = [(cx - 0.11, cy - 0.015), (cx + 0.11, cy - 0.015)] + \
              [(cx + 0.11 * math.cos(a), cy - 0.015 + 0.085 * math.sin(a)) for a in np.linspace(0, math.pi, 14)]
        poly_mouth(pts, teeth=True, tg=False)
    elif shape == "laugh":
        pts = [(cx - 0.125, cy - 0.02), (cx + 0.125, cy - 0.02)] + \
              [(cx + 0.125 * math.cos(a), cy - 0.02 + 0.15 * math.sin(a)) for a in np.linspace(0, math.pi, 16)]
        poly_mouth(pts, teeth=True, tg=True)
    elif shape == "o_small":
        poly_mouth(T.ell_pts(cx, cy + 0.01, 0.034, 0.042, 20))
    elif shape == "o_big":
        poly_mouth(T.ell_pts(cx, cy + 0.03, 0.058, 0.082, 24), tg=True)
    elif shape == "yawn":
        poly_mouth(T.ell_pts(cx, cy + 0.045, 0.085, 0.125, 28), tg=True)
    elif shape == "whistle":
        poly_mouth(T.ell_pts(cx + 0.02, cy + 0.005, 0.028, 0.032, 16))
        T.stroke([(cx - 0.03, cy - 0.025), (cx - 0.012, cy - 0.015)], 0.016, col_ink)
        T.stroke([(cx - 0.03, cy + 0.035), (cx - 0.012, cy + 0.025)], 0.016, col_ink)
    elif shape == "wavy":
        pts = [(cx - 0.075 + 0.15 * i / 12.0, cy + 0.014 * math.sin(i * 1.5)) for i in range(13)]
        T.stroke(pts, sw_, col_ink)
    elif shape == "grimace":
        pts = [(cx - 0.085, cy - 0.015), (cx + 0.085, cy - 0.015), (cx + 0.07, cy + 0.04), (cx - 0.07, cy + 0.04)]
        T.blob(pts, (248, 244, 236), ow=0.02, thin=0.9, shift=(0, 0))
        for i in range(1, 4):
            x = cx - 0.085 + 0.17 * i / 4.0
            T.stroke([(x, cy - 0.012), (x, cy + 0.038)], 0.012, col_ink)
        T.stroke([(cx - 0.075, cy + 0.012), (cx + 0.075, cy + 0.012)], 0.012, col_ink)


def _draw_eye(T, ex, ey, kind, op, skin, g, pup, red, big, blink, side, wink=False, aged=0.0):
    rx = 0.098 * big
    ry = 0.100 * big
    if wink and side > 0:
        kind, blink = "arc_up", 0.0
    if blink >= 0.95 and kind in ("open", "dazed"):
        T.stroke(_bez((ex - rx, ey - 0.005), (ex, ey + 0.05), (ex + rx, ey - 0.005), 10), 0.03, PLUM)
        return
    if kind == "arc_up":
        T.stroke(_bez((ex - rx * 1.05, ey + 0.025), (ex, ey - 0.07), (ex + rx * 1.05, ey + 0.025), 10), 0.034, PLUM)
        return
    if kind == "arc_down":
        T.stroke(_bez((ex - rx * 1.05, ey - 0.005), (ex, ey + 0.06), (ex + rx * 1.05, ey - 0.005), 10), 0.034, PLUM)
        return
    if kind == "squint":
        T.stroke([(ex - rx * 1.0, ey - 0.05), (ex + rx * 0.2, ey + 0.0), (ex - rx * 1.0, ey + 0.045)]
                 if side < 0 else [(ex + rx * 1.0, ey - 0.05), (ex - rx * 0.2, ey + 0.0), (ex + rx * 1.0, ey + 0.045)],
                 0.03, PLUM)
        return
    white = (250, 248, 244) if not red else (244, 184, 176)
    T.blob(T.ell_pts(ex, ey, rx, ry, 28), white, ow=0.02, thin=0.7, shift=(0, 0.3))
    if red:
        for a in (-0.7, 0.2, 0.9):
            T.stroke([(ex + rx * 0.95 * math.cos(a + math.pi), ey + ry * 0.95 * math.sin(a + math.pi)),
                      (ex + rx * 0.45 * math.cos(a + math.pi), ey + ry * 0.45 * math.sin(a + math.pi))], 0.008, (206, 70, 70))
    if kind == "dazed":
        pts = []
        for i in range(40):
            tt = i / 39.0 * 3.2 * math.pi
            r = rx * 0.9 * i / 39.0
            pts.append((ex + r * math.cos(tt), ey + r * math.sin(tt)))
        T.stroke(pts, 0.016, PLUM)
        return
    pr = 0.046 * pup * big
    px = ex + g * 0.034 + 0.0
    py = ey + 0.012 + 0.012 * (1 - op)
    T.blob(T.ell_pts(px, py, pr, pr * 1.05, 16), PLUM, ow=0.0, outline=False)
    if op < 0.97:
        ycut = ey - ry + 2 * ry * op
        pts = []
        for i in range(25):
            t = math.pi + math.pi * i / 24.0
            x = ex + (rx + 0.014) * math.cos(t)
            y = ey + (ry + 0.014) * math.sin(t)
            pts.append((x, min(y, ycut)))
        pts2 = [(ex + (rx + 0.016), ycut), (ex - (rx + 0.016), ycut)]
        lid = [(ex - rx - 0.016, ycut)] + [(ex + (rx + 0.014) * math.cos(math.pi + math.pi * i / 24.0),
                                              ey + (ry + 0.014) * math.sin(math.pi + math.pi * i / 24.0)) for i in range(25)] \
              + [(ex + rx + 0.016, ycut)]
        lid = [(x, min(y, ycut)) for x, y in lid]
        lid = lid + [(ex + rx + 0.016, ycut - 0.08), (ex - rx - 0.016, ycut - 0.08)]
        T.blob(lid, skin, ow=0.0, outline=False)
        T.stroke([(ex - rx - 0.004, ycut), (ex + rx + 0.004, ycut)], 0.026, PLUM)
    else:
        T.stroke(T.ell_pts(ex, ey, rx, ry, 28) + [T.ell_pts(ex, ey, rx, ry, 28)[0]], 0.016, PLUM)


def _brow(T, x_in, x_out, y_in, y_out, col, thick=0.052):
    dx, dy = x_out - x_in, y_out - y_in
    L = math.hypot(dx, dy) or 1e-4
    nx, ny = -dy / L, dx / L
    w0, w1 = thick, thick * 0.38
    pts = [(x_in + nx * w0 / 2, y_in + ny * w0 / 2), (x_out + nx * w1 / 2, y_out + ny * w1 / 2),
           (x_out - nx * w1 / 2, y_out - ny * w1 / 2), (x_in - nx * w0 / 2, y_in - ny * w0 / 2)]
    # slightly curved
    mid = ((x_in + x_out) / 2 + nx * 0.012, (y_in + y_out) / 2 + ny * 0.012 - 0.01)
    pts = [pts[0], mid, pts[1], pts[2], (mid[0], mid[1] + w0 * 0.55), pts[3]]
    T.blob(pts, col, ow=0.012, thin=0.6, shift=(0, 0), ink=_mul(col, 0.35) if sum(col) > 150 else PLUM)


# --------------------------------------------------------------------------------------
# hair / hats / beards (head-local coordinates)
# --------------------------------------------------------------------------------------
def _hair_back(T, L, g, hc):
    st = L["hair"]["style"]
    if st == "long":
        pts = [(-0.52, -0.10), (-0.60, 0.30), (-0.66, 0.85), (-0.40, 1.05), (0.40, 1.05), (0.66, 0.85),
               (0.60, 0.30), (0.52, -0.10), (0.0, -0.40)]
        T.blob(pts, hc, ow=0.05, grad=None, cres=None)
    elif st == "bun":
        T.blob(T.ell_pts(0.02, -0.55, 0.19, 0.17, 24), hc, ow=0.045)
    elif st == "messy":
        pass


def _hair_front(T, L, g, hc, aged):
    st = L["hair"]["style"]
    if st in ("none", "bald"):
        return
    ink = PLUM
    t0 = math.radians(78)
    if st in ("short", "bun", "long"):
        hl_y = -0.11 if st != "long" else -0.14
        arc = _head_pts(g, (1.05, 1.07), (0.0, -0.012), 40, -t0, t0)
        # hairline from right to left, with a small part for long hair
        hair = arc + [(-0.50, -0.10), (-0.40, hl_y + 0.03), (-0.2, hl_y - 0.03), (0.0, hl_y - 0.07 if st == "long" else hl_y - 0.04),
                      (0.22, hl_y - 0.01), (0.42, hl_y + 0.04), (0.50, -0.10)][::-1][::-1]
        # build properly: arc goes left->right (t from -t0 to t0), then hairline right->left
        hair = arc + [(0.505, -0.06), (0.43, hl_y + 0.04), (0.22, hl_y - 0.0), (0.0, hl_y - 0.04),
                      (-0.22, hl_y - 0.0), (-0.43, hl_y + 0.04), (-0.505, -0.06)]
        if st == "short":
            # sideburns
            hair = arc + [(0.50, 0.04), (0.44, -0.02), (0.30, hl_y + 0.02), (0.0, hl_y - 0.03), (-0.30, hl_y + 0.02),
                          (-0.44, -0.02), (-0.50, 0.04)]
        T.blob(hair, hc, ow=0.05, cres=(-0.06, -0.05, 0.8, 0.02))
    elif st == "bangs":
        arc = _head_pts(g, (1.06, 1.08), (0.0, -0.012), 40, -math.radians(84), math.radians(84))
        fr = [(0.52, 0.02), (0.46, -0.04)]
        n = 7
        for i in range(n + 1):
            x = 0.45 - 0.90 * i / float(n)
            y = -0.045 + 0.065 * (0.5 - abs(i / float(n) - 0.5)) * 2 * 0.0 + (0.045 if i % 2 else -0.03) - 0.02 * math.cos(i / float(n) * math.pi)
            fr.append((x, y))
        fr += [(-0.46, -0.04), (-0.52, 0.02)]
        T.blob(arc + fr, hc, ow=0.05, cres=(-0.06, -0.05, 0.8, 0.02))
    elif st == "messy":
        pts = [(0.505, 0.0)]
        n = 11
        base = _head_pts(g, (1.03, 1.05), (0.0, -0.01), n * 2 + 1, -math.radians(80), math.radians(80))
        out = [(-0.505, 0.0)]
        for i, (x, y) in enumerate(base):
            if i % 2 == 1:
                ang = math.atan2(y + 0.05, x)
                r = 0.27 + 0.05 * math.sin(i * 1.9)
                out.append((x * 1.12 + r * 0.5 * math.cos(ang) * 0.7, y - r * 0.65 + 0.02 * abs(x)))
            else:
                out.append((x, y))
        out.append((0.505, 0.0))
        hl = [(0.46, -0.07), (0.30, -0.14), (0.14, -0.08), (0.0, -0.16), (-0.14, -0.08), (-0.30, -0.14), (-0.46, -0.07)]
        T.blob(out + hl, hc, ow=0.05, cres=(-0.06, -0.05, 0.8, 0.02))
    elif st == "curly":
        circles = []
        for i in range(11):
            t = -math.radians(86) + math.radians(172) * i / 10.0
            x = 0.5 * math.sin(t) * 1.04
            y = -0.47 * math.cos(t) * 1.02
            circles.append((x, y, 0.115))
        circles.append((0.0, -0.40, 0.2))
        for cx, cy, r in circles:
            T.blob(T.ell_pts(cx, cy, r, r, 18), hc, ow=0.04)
        for cx, cy, r in circles:
            T.blob(T.ell_pts(cx, cy, r - 0.02, r - 0.02, 18), hc, ow=0.0, outline=False)
        T.blob(_head_pts(g, (1.0, 0.45), (0.0, -0.23), 30, -math.radians(80), math.radians(80)) +
               [(0.45, -0.1), (-0.45, -0.1)], hc, ow=0.0, outline=False)


def _hat(T, L, g, hat, hc_hex):
    col = _hexc(L["extra"].get("hat_col")) or {"shako": (58, 61, 71), "shako_tall": (58, 61, 71), "tophat": (42, 38, 48),
                                                "cap": (200, 70, 60), "bonnet": (240, 226, 186), "helmet": (138, 144, 156),
                                                "beret": (147, 198, 249)}.get(hat, (90, 90, 100))
    brass = _hexc(L["extra"].get("badge", "#d3c677"))
    plume = _hexc(L["extra"].get("plume", "#4f9a3c"))
    if hat in ("shako", "shako_tall"):
        tall = hat == "shako_tall"
        top = -1.08 if not tall else -1.32
        y_rim = -0.27
        body = [(-0.43, y_rim), (0.43, y_rim), (0.50, top), (-0.50, top)]
        T.blob(body, col, ow=0.05, grad=None, cres=None)
        # shade the right side
        T.blob([(0.18, y_rim), (0.43, y_rim), (0.50, top), (0.26, top)], _mul(col, 0.82), ow=0.0, outline=False)
        # top band
        T.blob([(-0.50, top), (0.50, top), (0.505, top + 0.06), (-0.505, top + 0.06)], _mul(col, 1.25), ow=0.0, outline=False)
        if tall:
            T.stroke([(-0.45, top + 0.20), (0.46, top + 0.20)], 0.03, brass)
        # visor
        vis = [(-0.50, y_rim - 0.02), (0.50, y_rim - 0.02), (0.55, y_rim + 0.07), (0.0, y_rim + 0.11), (-0.55, y_rim + 0.07)]
        T.blob(vis, _mul(col, 0.7), ow=0.04)
        # badge
        by = (top + y_rim) / 2.0 + 0.04
        T.blob(T.ell_pts(0.0, by, 0.085, 0.085, 20), brass, ow=0.03)
        T.blob(T.ell_pts(0.0, by, 0.03, 0.03, 12), _mul(brass, 0.7), ow=0.0, outline=False)
        # plume
        if tall:
            T.stroke([(0.0, top), (0.0, top - 0.12)], 0.045, (240, 236, 224))
            T.blob(T.ell_pts(0.0, top - 0.24, 0.085, 0.17, 20), plume, ow=0.035)
        else:
            T.blob(T.ell_pts(0.0, top - 0.02, 0.115, 0.095, 20), plume, ow=0.035, cres=(-0.03, -0.03, 0.8, 0.01))
    elif hat == "tophat":
        yb = -0.30
        T.blob([(-0.40, yb), (0.40, yb), (0.38, -1.12), (-0.38, -1.12)], col, ow=0.05)
        T.blob([(0.12, yb), (0.40, yb), (0.38, -1.12), (0.16, -1.12)], _mul(col, 1.35), ow=0.0, outline=False)
        T.blob(T.ell_pts(0.0, -1.12, 0.38, 0.07, 24), _mul(col, 1.25), ow=0.035)
        band = _hexc(L["extra"].get("hat_band", "#c0353a"))
        T.blob([(-0.40, yb - 0.02), (0.40, yb - 0.02), (0.398, yb - 0.14), (-0.398, yb - 0.14)], band, ow=0.0, outline=False)
        T.blob(T.ell_pts(0.0, yb, 0.65, 0.085, 28), col, ow=0.045)
        T.blob([(-0.40, yb - 0.02), (0.40, yb - 0.02), (0.398, yb - 0.14), (-0.398, yb - 0.14)], band, ow=0.0, outline=False)
    elif hat == "cap":
        dome = _head_pts(g, (1.05, 1.0), (0.0, -0.02), 30, -math.radians(88), math.radians(88))
        T.blob(dome + [(0.5, -0.17), (-0.5, -0.17)], col, ow=0.05, cres=(-0.05, -0.04, 0.8, 0.02))
        T.blob([(0.05, -0.20), (0.74, -0.16), (0.70, -0.10), (0.05, -0.12)], _mul(col, 0.8), ow=0.04)
        T.blob(T.ell_pts(0.0, -0.46, 0.04, 0.04, 10), _mul(col, 0.7), ow=0.0, outline=False)
    elif hat == "bonnet":
        arc = _head_pts(g, (1.12, 1.12), (0.0, -0.025), 40, -math.radians(100), math.radians(100))
        T.blob(arc + [(0.50, 0.10), (0.38, -0.02), (0.0, -0.13), (-0.38, -0.02), (-0.50, 0.10)], col, ow=0.05,
               cres=(-0.05, -0.04, 0.88, 0.02))
        rib = _hexc(L["extra"].get("bow", "#5560c0"))
        T.blob([(-0.44, -0.22), (0.44, -0.22), (0.45, -0.16), (-0.45, -0.16)], rib, ow=0.0, outline=False)
        T.blob(T.ell_pts(0.40, -0.19, 0.07, 0.05, 14), (255, 140, 160), ow=0.025)
    elif hat == "helmet":
        arc = _head_pts(g, (1.08, 1.06), (0.0, -0.03), 40, -math.radians(92), math.radians(92))
        T.blob(arc + [(0.55, -0.12), (-0.55, -0.12)], col, ow=0.05, cres=(-0.06, -0.05, 0.8, 0.02))
        T.blob([(-0.56, -0.14), (0.56, -0.14), (0.58, -0.07), (-0.58, -0.07)], _mul(col, 0.7), ow=0.035)
        T.blob(T.ell_pts(0.0, -0.58, 0.05, 0.07, 10), _mul(col, 1.3), ow=0.03)
    elif hat == "beret":
        T.blob(T.ell_pts(0.03, -0.40, 0.58, 0.20, 32, -0.08), col, ow=0.045, cres=(-0.05, -0.04, 0.82, 0.02))
        T.blob(T.ell_pts(0.03, -0.62, 0.05, 0.05, 10), col, ow=0.03)


def _beard(T, L, g, aged, col, growth):
    b = L["beard"]
    if b == "none":
        return
    if b == "goatee":
        T.blob(T.ell_pts(g * 0.03, 0.385, 0.125, 0.125, 20), col, ow=0.035)
        return
    if b == "full":
        jaw = _head_pts(g, (1.03, 1.05), (0.0, 0.01), 30, math.radians(70), math.radians(290))[::-1]
        pts = [(-0.50, 0.04), (-0.46, 0.20)] + [(x, y + 0.02) for x, y in jaw[3:-3]] + [(0.46, 0.20), (0.50, 0.04)]
        pts = [(0.50, 0.04), (0.47, 0.30), (0.30, 0.50), (0.0, 0.58), (-0.30, 0.50), (-0.47, 0.30), (-0.50, 0.04),
               (-0.36, 0.14), (-0.2, 0.17), (0.0, 0.14), (0.2, 0.17), (0.36, 0.14)]
        T.blob(pts, col, ow=0.045, cres=(-0.05, -0.04, 0.85, 0.02))
        return
    if b == "white":
        ln = 0.18 + 0.85 * growth
        pts = [(0.50, 0.03), (0.49, 0.30), (0.40, 0.52), (0.26, 0.47 + ln * 0.55), (0.10, 0.50 + ln * 0.9), (0.0, 0.52 + ln),
               (-0.10, 0.50 + ln * 0.9), (-0.26, 0.47 + ln * 0.55), (-0.40, 0.52), (-0.49, 0.30), (-0.50, 0.03),
               (-0.36, 0.14), (-0.2, 0.17), (0.0, 0.14), (0.2, 0.17), (0.36, 0.14)]
        T.blob(pts, col, ow=0.05, cres=(-0.06, -0.04, 0.86, 0.025))
        # wisps
        T.stroke([(0.0, 0.62), (0.0, 0.42 + ln * 0.8)], 0.012, _mul(col, 0.7))
        T.stroke([(-0.14, 0.58), (-0.15, 0.40 + ln * 0.6)], 0.01, _mul(col, 0.75))
        T.stroke([(0.14, 0.58), (0.15, 0.40 + ln * 0.6)], 0.01, _mul(col, 0.75))


def _mustache(T, L, g, col):
    m = L["mustache"]
    if m == "none":
        return
    cx = g * 0.03
    y = 0.185
    if m == "plain":
        pts = [(cx - 0.15, y + 0.03), (cx - 0.07, y - 0.035), (cx, y - 0.015), (cx + 0.07, y - 0.035), (cx + 0.15, y + 0.03),
               (cx + 0.07, y + 0.015), (cx, y + 0.0), (cx - 0.07, y + 0.015)]
        T.blob(pts, col, ow=0.03, thin=0.8, shift=(0, 0.4))
    elif m == "handlebar":
        for sg in (-1, 1):
            pts = [(cx, y - 0.01), (cx + sg * 0.08, y - 0.04), (cx + sg * 0.17, y - 0.01), (cx + sg * 0.25, y - 0.07),
                   (cx + sg * 0.23, y - 0.115), (cx + sg * 0.20, y - 0.06), (cx + sg * 0.15, y + 0.035),
                   (cx + sg * 0.07, y + 0.03), (cx, y + 0.018)]
            T.blob(pts, col, ow=0.028, thin=0.8, shift=(0, 0.4))
    elif m == "walrus":
        pts = [(cx - 0.20, y + 0.12), (cx - 0.19, y - 0.01), (cx - 0.08, y - 0.06), (cx, y - 0.03), (cx + 0.08, y - 0.06),
               (cx + 0.19, y - 0.01), (cx + 0.20, y + 0.12), (cx + 0.12, y + 0.06), (cx, y + 0.04), (cx - 0.12, y + 0.06)]
        T.blob(pts, col, ow=0.035, thin=0.8, shift=(0, 0.4))


def _glasses(T, g, ey, esep, col=PLUM):
    for sg in (-1, 1):
        ex = g * 0.04 + sg * esep
        pts = T.ell_pts(ex, ey, 0.125, 0.115, 28)
        T.stroke(pts + [pts[0]], 0.022, col)
        # lens highlight-free tint
    T.stroke([(g * 0.04 - esep + 0.125, ey - 0.01), (g * 0.04 + esep - 0.125, ey - 0.01)], 0.02, col)
    T.stroke([(g * 0.04 - esep - 0.125, ey - 0.01), (-0.51, ey - 0.03)], 0.018, col)
    T.stroke([(g * 0.04 + esep + 0.125, ey - 0.01), (0.51, ey - 0.03)], 0.018, col)


# --------------------------------------------------------------------------------------
# head group (drawn unrotated on its own tile, then rotated)
# --------------------------------------------------------------------------------------
def _draw_head(L, E, pose, A, ss, k, skin, hair_col, aged_feats):
    hs = BUILD[L["build"]]["hs"]
    TS = 3.4
    sz = int(TS * k)
    T = Tile(sz, sz, k * hs, sz / 2.0, sz / 2.0 + 0.30 * k * hs)   # head centre slightly low: more room above (hats)
    g = max(-1.0, min(1.0, float(pose.get("look", 0.0)))) * 0.9 + 0.35   # 3/4 view: face is turned toward +x
    gx = g * 0.115
    gaze = max(-1.0, min(1.0, float(pose.get("look", 0.0))))
    # --- back stuff
    ex = L["extra"]
    if ex.get("hood"):
        red = _hexc(L["top"])
        hoodp = [(-0.62, 0.30), (-0.64, -0.10), (-0.52, -0.46), (0.0, -0.60), (0.52, -0.46), (0.64, -0.10), (0.62, 0.30),
                 (0.50, 0.62), (-0.50, 0.62)]
        T.blob(hoodp, _mul(red, 0.74), ow=0.05)
    _hair_back(T, L, g, hair_col)
    # --- ears
    for sg in (-1, 1):
        T.ell(sg * 0.49, 0.06, 0.075, 0.105, _mul(skin, 0.94), ow=0.03, rot=sg * 0.1)
    # --- head
    hp = _head_pts(g)
    T.blob(hp, skin, ow=0.05, cres=(-0.095, -0.065, (0.96, 0.86, 0.84), 0.018))
    sk_dark = _mul(skin, (0.8, 0.62, 0.62))
    # age lines + bags
    ag = aged_feats
    bags = max(E.get("bags", 0.0), ag * 0.9)
    eye_y = 0.035 + E.get("eyedy", 0.0)
    esep = 0.135
    if bags > 0.05:
        for sg in (-1, 1):
            exx = gx + sg * esep
            T.stroke(_bez((exx - 0.09, eye_y + 0.085), (exx, eye_y + 0.085 + 0.045 * bags + 0.02), (exx + 0.09, eye_y + 0.085), 8),
                     0.014 + 0.006 * bags, _mix(skin, (96, 52, 112), 0.5 * min(1, bags + 0.2)))
    if ag > 0.3:
        a2 = (ag - 0.3) / 0.7
        wr = _mix(skin, PLUM, 0.35)
        for i in range(2):
            T.stroke(_bez((-0.2 + gx * 0.5, -0.215 + i * 0.05), (gx * 0.5, -0.235 + i * 0.05), (0.2 + gx * 0.5, -0.215 + i * 0.05), 8),
                     0.012, wr, alpha=min(1.0, a2 * 1.2))
        for sg in (-1, 1):
            T.stroke([(gx + sg * 0.27, eye_y - 0.0), (gx + sg * 0.33, eye_y + 0.01)], 0.01, wr, alpha=a2)
            T.stroke([(gx + sg * 0.27, eye_y + 0.04), (gx + sg * 0.32, eye_y + 0.07)], 0.01, wr, alpha=a2)
            T.stroke(_bez((gx + sg * 0.11, 0.12), (gx + sg * 0.17, 0.20), (gx + sg * 0.14, 0.30), 6), 0.01, wr, alpha=a2)
    # --- eyes
    blink = float(pose.get("blink", 0.0))
    lid = E["lid"]
    op = lid * (1.0 - blink)
    if "lid" in pose:
        op = max(0.0, min(1.0, float(pose["lid"]))) * (1.0 - blink)
    for sg in (-1, 1):
        _draw_eye(T, gx + sg * esep, eye_y, E["kind"], op, skin, gaze, E.get("pup", 1.0), E.get("red", False),
                  E.get("big", 1.0), blink, sg, E.get("wink", False))
    # --- sweat
    if pose.get("sweat") or E.get("sweat"):
        dp = [(0.42, -0.20), (0.46, -0.10), (0.48, -0.04), (0.42, 0.0), (0.36, -0.04), (0.38, -0.10)]
        T.blob(dp, (150, 214, 246), ow=0.025, thin=0.8)
    # --- brows
    ang, raise_, asym = E["brow"]
    if "brow" in pose and pose["brow"] is not None:
        raise_ += 0.10 * float(pose["brow"])
        ang += -0.8 * float(pose["brow"]) if float(pose["brow"]) < 0 else 0
    bcol = hair_col if L["hair"]["style"] not in ("none", "bald") or L["beard"] != "none" else _mul(skin, 0.55)
    if ag > 0.4:
        bcol = _mix(bcol, (225, 225, 228), min(1.0, (ag - 0.3) * 1.4))
    if sum(bcol) > 600:
        bcol = (220, 220, 222)
    big = E.get("big", 1.0)
    for sg in (-1, 1):
        exx = gx + sg * esep
        by = eye_y - 0.145 - raise_ * 0.9 - (0.02 if big > 1.0 else 0)
        a_ = ang * 0.055
        up = asym if sg < 0 else 0.0
        yi = by + a_ * 1.0 - up * 0.03
        yo = by - a_ * 0.9 - up * 0.03
        _brow(T, exx - sg * 0.04, exx + sg * 0.15, yi, yo + 0.01, bcol, 0.056 if ag < 0.5 else 0.07)
    # --- nose
    nx = gx * 1.25 + 0.01
    T.stroke(_bez((nx - 0.006, 0.075), (nx + 0.02, 0.13), (nx - 0.012, 0.15), 6), 0.016, _mix(skin, PLUM, 0.55))
    # --- beard (below mouth layer) / mouth / mustache
    growth = ag if L["beard"] == "white" else 0.0
    if "beard_len" in L["extra"]:
        growth = float(L["extra"]["beard_len"])
    beard_cols = hair_col if L["beard"] != "white" else (236, 236, 238)
    _beard(T, L, g, ag, beard_cols, growth)
    mouth_shape = pose.get("mouth", "auto")
    if mouth_shape in (None, "auto"):
        mouth_shape = E["mouth"]
    if mouth_shape == "o":
        mouth_shape = "o_small"
    talk = max(0.0, min(1.0, float(pose.get("talk", 0.0))))
    mcx = gx * 0.9 + 0.0
    mcy = 0.285
    # open mouths shrink while "talking" (lip sync wobble)
    _draw_mouth(T, mouth_shape, mcx, mcy, talk, 1.0)
    if L["mustache"] != "none":
        mcol = hair_col if ag < 0.4 else _mix(hair_col, (230, 230, 232), min(1, (ag - 0.3) * 1.6))
        if L["beard"] == "white":
            mcol = (236, 236, 238)
        _mustache(T, L, g, mcol)
    elif L["beard"] == "white":
        _mustache(T, dict(L, mustache="plain"), g, (236, 236, 238))
    # --- glasses
    if L["glasses"]:
        _glasses(T, g, eye_y, esep)
    # --- hair front / hat
    _hair_front(T, L, g, hair_col, ag)
    if L["hat"] != "none":
        _hat(T, L, g, L["hat"], hair_col)
    anchors = {"mouth": (0.0, mcy)}
    return T, anchors


# --------------------------------------------------------------------------------------
# body
# --------------------------------------------------------------------------------------
def _torso_profile(B, fl, TL):
    sw, bw = B["sw"], B["bw"]
    key = [(TL, 0.22), (TL - 0.10, 0.36), (TL - 0.22, sw), (TL * 0.65, sw + 0.06), (0.30, bw), (0.05, bw * 1.0)]
    if fl > 0:
        key = [(TL, 0.22), (TL - 0.10, 0.36), (TL - 0.22, sw), (TL * 0.60, sw + 0.10), (0.20, bw + 0.28 * fl),
               (-0.20, bw + 0.52 * fl)]
    a_bot = key[-1][0]
    keys = np.array(key)
    aa = np.linspace(keys[0, 0], keys[-1, 0], 22)
    ww = np.interp(aa[::-1], keys[::-1, 0], keys[::-1, 1])[::-1]
    # smooth
    for _ in range(2):
        ww[1:-1] = (ww[:-2] + 2 * ww[1:-1] + ww[2:]) / 4.0
    right = [(ww[i], aa[i]) for i in range(len(aa))]                # (b, a) top -> bottom
    hw = ww[-1]
    rb = 0.30 if fl <= 0 else 0.16
    arc = [(hw * math.cos(t), a_bot - rb * math.sin(t)) for t in np.linspace(0, math.pi, 14)[1:-1]]
    left = [(-b, a) for b, a in right[::-1]]
    return right + arc + left, a_bot


def _build_rig(L, pose, size):
    B = BUILD[L["build"]]
    act = pose.get("act", "stand")
    if act not in POSES:
        act = "stand"
    ph = float(pose.get("phase", 0.0)) % 1.0
    base_age = {"young": 0.0, "adult": 0.0, "old": 1.0}.get(L["age"], 0.0)
    A = float(pose["age_t"]) if pose.get("age_t") is not None else base_age
    A = max(0.0, min(1.0, A))
    sp = _act_spec(act, ph, B, A, pose)
    return B, act, ph, A, sp


class _Rig(object):
    pass


def _compute(L, pose):
    """Pure geometry (u units, y down, ground y=0). Returns dict with all joints."""
    B, act, ph, A, sp = _build_rig(L, pose, 1)
    leg = B["leg"]
    seg = (leg * 0.98 - 0.07) / 2.0 * 1.004
    lean_deg = sp["lean"] + float(pose.get("lean", 0.0)) + 20.0 * A * (1.0 if act in ("stand", "walk", "hold_phone", "think", "wave", "point", "shrug") else 0.0)
    th = math.radians(lean_deg)
    root_x, root_y = sp["root"]
    # foot positions (relative to hip x)
    foot_y = -0.065
    feet = []
    for (fx, lift) in sp["feet"]:
        feet.append((fx + root_x + sp["hipx"] * 0.0, foot_y - lift))
    hipx = root_x + sp["hipx"]
    # hip height
    if sp["hipy"] is not None:
        hip_h = -sp["hipy"]
    else:
        hip_h = leg * 0.98 * (1.0 - 0.07 * A * (1.0 if act not in ("sit", "bed_sit") else 0.0) - sp.get("shrink", 0.0))
        hip_h += -sp["lift_hip"]
        # lower the hip when a leg would overstretch
        for (fx, fy) in feet:
            for sgn, jx in ((-1, -0.26), (1, 0.26)):
                pass
        need = hip_h
        for k, (fx, fy) in enumerate(feet):
            jx = hipx + (-0.24 if k == 0 else 0.24)
            dx = fx - jx
            lim = seg * 2 * 0.996
            if abs(dx) < lim:
                h_need = -fy + math.sqrt(lim * lim - dx * dx)
                need = min(need, h_need)
        hip_h = need
    hip_h += sp.get("hipy_extra", 0.0) * -1.0
    H = (hipx, -hip_h + root_y)
    e = (math.sin(th), -math.cos(th))
    pv = (math.cos(th), math.sin(th))
    TL = B["TL"]
    N = (H[0] + e[0] * TL, H[1] + e[1] * TL)
    sh_a = TL - 0.22 - sp["shrug"]
    shoulders = [(H[0] + e[0] * sh_a - pv[0] * B["sw"] * 0.92, H[1] + e[1] * sh_a - pv[1] * B["sw"] * 0.92),
                 (H[0] + e[0] * sh_a + pv[0] * B["sw"] * 0.92, H[1] + e[1] * sh_a + pv[1] * B["sw"] * 0.92)]
    hs = B["hs"]
    hd = sp["hd"]
    hd = (hd[0] + 0.2 * A * (1 if act in ("stand", "walk", "hold_phone") else 0), hd[1] + 0.07 * A)
    hcen = (N[0] + e[0] * 0.38 * hs + hd[0], N[1] + e[1] * 0.38 * hs + hd[1])
    hip_j = [(H[0] - pv[0] * 0.24 - e[0] * 0.0, H[1] - pv[1] * 0.24), (H[0] + pv[0] * 0.24, H[1] + pv[1] * 0.24)]
    # legs
    legs = []
    for k in range(2):
        ftgt = feet[k]
        bias = (0.9, 0.0) if not sp["sit"] else (0.2, -1.0)
        if sp.get("lie"):
            bias = (0.0, -1.0)
        kn, ank = _ik(hip_j[k], None, ftgt, seg, seg, bias)
        legs.append((hip_j[k], kn, ank))
    # arms
    arms = []
    arm_len = B["arm"]
    # explicit overrides arm_l / arm_r (deg from straight down, + outward)
    hands = list(sp["hands"])
    for k, key in ((0, "arm_l"), (1, "arm_r")):
        if pose.get(key) is not None:
            a = math.radians(float(pose[key]))
            sgn = -1 if k == 0 else 1
            hands[k] = (sgn * math.sin(a) * arm_len * 0.97, math.cos(a) * arm_len * 0.97)
    for k in range(2):
        sh = shoulders[k]
        tgt = (sh[0] + hands[k][0], sh[1] + hands[k][1])
        bh = sp["bendhint"][k]
        el, hand = _ik(sh, None, tgt, arm_len / 2.0, arm_len / 2.0, bh)
        arms.append((sh, el, hand))
    return dict(B=B, act=act, A=A, sp=sp, H=H, e=e, pv=pv, th=th, N=N, shoulders=shoulders, hcen=hcen, legs=legs,
                arms=arms, lean_deg=lean_deg, seg=seg, TL=TL)


# --------------------------------------------------------------------------------------
# props
# --------------------------------------------------------------------------------------
def _draw_prop_rifle(T, rig, hand_r, hand_l, act):
    wood = (201, 143, 90)
    steel = (125, 130, 145)
    brass = (211, 198, 119)
    if act == "march":
        dirv = (0.30, -1.0)
        n = math.hypot(*dirv)
        dirv = (dirv[0] / n, dirv[1] / n)
        top = (hand_r[0] + dirv[0] * 2.0, hand_r[1] + dirv[1] * 2.0)
        bot = (hand_r[0] - dirv[0] * 1.15, hand_r[1] - dirv[1] * 1.15)
    else:
        bx = hand_r[0] + 0.12
        bot = (bx, -0.04)
        d = (hand_r[0] - bx, hand_r[1] - bot[1])
        n = math.hypot(*d) or 1
        top = (bot[0] + d[0] / n * 3.5, bot[1] + d[1] / n * 3.5)
        top = (bot[0] + (hand_r[0] - bot[0]) * (3.5 / n), bot[1] + (hand_r[1] - bot[1]) * (3.5 / n))

    def at(t):
        return (top[0] + (bot[0] - top[0]) * t, top[1] + (bot[1] - top[1]) * t)
    s0 = 0.52
    T.stroke([at(0), at(s0)], 0.115, PLUM)
    T.stroke([at(0), at(s0)], 0.075, steel)
    T.stroke([at(s0), at(1)], 0.19, PLUM)
    T.stroke([at(s0), at(1)], 0.14, wood)
    T.stroke([at(s0 - 0.005), at(s0 + 0.015)], 0.15, brass)
    for tb in (0.28, 0.40):
        T.stroke([at(tb), at(tb + 0.012)], 0.1, brass)


def _draw_prop_hammer(T, elbow, hand):
    dx, dy = hand[0] - elbow[0], hand[1] - elbow[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    base = (hand[0] - ux * 0.25, hand[1] - uy * 0.25)
    tip = (hand[0] + ux * 0.95, hand[1] + uy * 0.95)
    T.stroke([base, tip], 0.15, PLUM)
    T.stroke([base, tip], 0.095, (175, 120, 70))
    px, py = -uy, ux
    c = (tip[0] + ux * 0.03, tip[1] + uy * 0.03)
    hd = [(c[0] + px * 0.34 - ux * 0.13, c[1] + py * 0.34 - uy * 0.13), (c[0] + px * 0.34 + ux * 0.13, c[1] + py * 0.34 + uy * 0.13),
          (c[0] - px * 0.34 + ux * 0.13, c[1] - py * 0.34 + uy * 0.13), (c[0] - px * 0.34 - ux * 0.13, c[1] - py * 0.34 - uy * 0.13)]
    T.blob(hd, (130, 136, 150), ow=0.04, cres=(-0.03, -0.03, 0.8, 0.01))


def _draw_prop_cane(T, hand):
    top = (hand[0], hand[1] - 0.10)
    bot = (hand[0] + 0.03, -0.03)
    T.stroke([top, bot], 0.115, PLUM)
    T.stroke([top, bot], 0.07, (150, 98, 52))
    crook = _bez((hand[0] - 0.14, hand[1] - 0.06), (hand[0] - 0.12, hand[1] - 0.2), (hand[0] + 0.04, hand[1] - 0.1), 8)
    T.stroke(crook, 0.115, PLUM)
    T.stroke(crook, 0.07, (150, 98, 52))


def _draw_prop_phone(T, c, tilt, glow, size=1.0):
    w, h = 0.40 * size, 0.70 * size
    a = math.radians(tilt)
    body = _rot([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)], a)
    body = [(c[0] + x, c[1] + y) for x, y in body]
    # halo
    gc = glow
    halo = Tile  # no-op, keep simple: soft glow ellipse behind screen
    T.blob(body, (27, 33, 64), ow=0.04)
    sc = _rot([(-w / 2 + 0.035, -h / 2 + 0.05), (w / 2 - 0.035, -h / 2 + 0.05), (w / 2 - 0.035, h / 2 - 0.05), (-w / 2 + 0.035, h / 2 - 0.05)], a)
    sc = [(c[0] + x, c[1] + y) for x, y in sc]
    T.blob(sc, gc, ow=0.0, outline=False)
    T.blob(_rot([(-w / 2 + 0.035, -h / 2 + 0.05), (w / 2 - 0.035, -h / 2 + 0.05), (w / 2 - 0.035, -h / 2 + 0.05 + h * 0.3),
                 (-w / 2 + 0.035, -h / 2 + 0.05 + h * 0.2)], a) and
           [(c[0] + x, c[1] + y) for x, y in _rot([(-w / 2 + 0.035, -h / 2 + 0.05), (w / 2 - 0.035, -h / 2 + 0.05),
                                                    (w / 2 - 0.035, -h / 2 + 0.05 + h * 0.3), (-w / 2 + 0.035, -h / 2 + 0.05 + h * 0.2)], a)],
           _mix(gc, (255, 255, 255), 0.35), ow=0.0, outline=False)


# --------------------------------------------------------------------------------------
# main render
# --------------------------------------------------------------------------------------
def _render(look, pose, size_px, facing, light):
    L = resolve_look(look)
    pose = dict(pose or {})
    size_px = int(max(48, size_px))
    ss = 3 if size_px <= 520 else 2
    W = H = size_px * ss
    rig = _compute(L, pose)
    B, A, act, sp = rig["B"], rig["A"], rig["act"], rig["sp"]
    ex = L["extra"]
    Ht = B["leg"] * 0.98 + B["TL"] + 0.85 * B["hs"]
    ppu = size_px / (Ht + 0.85)          # px per head-width at output scale
    k = ppu * ss
    gy = H - 0.012 * H
    T = Tile(W, H, k, W / 2.0, gy)

    skin0 = _hexc(L["skin"])
    skin = _mix(skin0, (222, 200, 178), 0.30 * A) if A > 0 else skin0
    top = _hexc(L["top"])
    pants = _hexc(L["pants"])
    shoes = _hexc(L["shoes"]) if L["shoes"] else None
    hair_col = _hexc(L["hair"].get("color", "#4a3224"))
    if A > 0.15:
        hair_col = _mix(hair_col, (228, 228, 232), _ss(0.15, 0.85, A))

    # --- expression
    ename = pose.get("expr") or sp.get("expr") or "neutral"
    if ename not in EXPR:
        ename = "neutral"
    E = dict(EXPR[ename])
    if A > 0.5 and ename in ("neutral", "stern") and "lid" not in pose:
        pass
    rig_age_feats = _ss(0.15, 0.95, A)

    # --- age morph additions
    morph = pose.get("age_t") is not None
    if morph:
        if A > 0.62 and not L["glasses"]:
            L["glasses"] = True
        if A > 0.35 and L["beard"] == "none":
            L["beard"] = "white"
            ex["beard_len"] = _ss(0.35, 1.0, A)
        if A > 0.55 and not L["cane"]:
            L["cane"] = True
    prop = pose.get("prop") or sp.get("prop")
    if prop in (None, "none", "") and L["cane"] and act not in ("hold_phone", "hammer", "lie_phone", "yawn_stretch", "hands_up", "cheer", "wave", "point", "think"):
        prop = "cane"
    if prop in ("none", ""):
        prop = None
    if act == "lie_phone":
        prop = "phone"

    # shadow (optional)
    if pose.get("shadow"):
        sh = Tile(W, H, k, W / 2.0, gy)
        sh.blob(sh.ell_pts(rig["H"][0] * 0.4, 0.0, 1.0 * B["bw"] + 0.5, 0.17, 30), (20, 14, 30), ow=0, outline=False, alpha=0.28)
        T.im = Image.alpha_composite(T.im, sh.im.filter(ImageFilter.GaussianBlur(k * 0.06)))

    legs_style = ex.get("legs", "line")
    flare = float(ex.get("flare", 0.0))
    arm_style = ex.get("arm", "line")
    pw = B["pw"]
    foot_dir = 1.0
    hands_pts = [rig["arms"][0][2], rig["arms"][1][2]]

    # --- rifle behind body when resting
    if prop == "rifle" or (L["outfit"] in ("soldier", "officer") and prop is None and act in ("stand", "march", "walk") and act != "walk"
                           and L["outfit"] == "soldier" and not pose.get("no_rifle")):
        if L["outfit"] == "soldier" and prop is None:
            prop = "rifle"
    if prop == "rifle" and act != "march":
        _draw_prop_rifle(T, rig, hands_pts[1], hands_pts[0], act)

    # --- legs
    for k_ in (0, 1):
        hj, kn, an = rig["legs"][k_]
        pts = [hj, kn, an]
        if legs_style == "pants":
            T.tube(pts, pw, pants, ow=0.032)
        else:
            T.stroke(pts, 0.066, PLUM)
        # foot
        fx, fy = an
        if shoes is not None:
            toe = (fx + 0.30, fy + 0.04)
            if legs_style == "pants":
                sh = [(fx - 0.10, fy - 0.08), (fx + 0.10, fy - 0.08), (fx + 0.32, fy + 0.0), (fx + 0.30, fy + 0.075), (fx - 0.12, fy + 0.075)]
                T.blob(sh, shoes, ow=0.035, cres=(-0.02, -0.03, 0.8, 0.01))
            else:
                T.stroke([(fx - 0.02, fy), (fx + 0.22, fy + 0.04)], 0.075, PLUM)
                T.stroke([(fx - 0.02, fy), (fx + 0.22, fy + 0.04)], 0.045, shoes)
        else:
            T.stroke([(fx - 0.02, fy), (fx + 0.20, fy + 0.04)], 0.1, PLUM)
            T.stroke([(fx - 0.02, fy), (fx + 0.20, fy + 0.04)], 0.062, skin)
    # soldier gaiters / pj etc skipped

    # --- torso
    H0, e, pv, th = rig["H"], rig["e"], rig["pv"], rig["th"]
    prof, a_bot = _torso_profile(B, flare, B["TL"])

    def W2(b, a):
        return (H0[0] + pv[0] * b + e[0] * a, H0[1] + pv[1] * b + e[1] * a)
    tpts = [W2(b, a) for b, a in prof]
    xs = [p[0] for p in tpts]
    ys = [p[1] for p in tpts]
    ex_box = (T.P(min(xs), min(ys))[0], T.P(min(xs), min(ys))[1], T.P(max(xs), max(ys))[0], T.P(max(xs), max(ys))[1])
    stripes = bool(L["top_stripes"])
    stripe_col = _hexc(ex.get("stripe_col", "#8a8e9a"))
    pj_dots = ex.get("pj_dots")

    def torso_detail(d, x0, y0):
        def lp(b, a):
            p = T.P(*W2(b, a))
            return (p[0] - x0, p[1] - y0)
        if stripes:
            n = 13
            for i in range(-1, n):
                a = -0.4 + i * (B["TL"] + 0.6) / float(n - 1)
                d.line([lp(-1.4, a), lp(1.4, a)], fill=stripe_col, width=max(1, int(0.058 * T.k)))
        if pj_dots:
            for i in range(14):
                b = ((i * 37) % 11 - 5) * 0.11
                a = ((i * 53) % 9) * 0.1 - 0.1
                p = lp(b, a)
                r = 0.03 * T.k
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=_hexc(pj_dots))
        if ex.get("belts"):
            for sgn in (1, -1):
                a0 = (sgn * 0.32, B["TL"] - 0.12)
                b0 = (-sgn * 0.42, 0.05)
                nx = 0.075
                poly = [lp(a0[0] - nx, a0[1]), lp(a0[0] + nx, a0[1]), lp(b0[0] + nx, b0[1]), lp(b0[0] - nx, b0[1])]
                d.polygon(poly, fill=(241, 239, 230))
                d.line([poly[0], poly[3]], fill=(141, 154, 134), width=max(1, int(0.012 * T.k)))
                d.line([poly[1], poly[2]], fill=(141, 154, 134), width=max(1, int(0.012 * T.k)))
        if ex.get("vest"):
            vc = _hexc(ex["vest"])
            d.polygon([lp(-0.28, B["TL"] - 0.1), lp(0.28, B["TL"] - 0.1), lp(0.34, 0.15), lp(0.0, -0.2), lp(-0.34, 0.15)], fill=vc)
            for a in (B["TL"] * 0.55, B["TL"] * 0.25, 0.0):
                p = lp(0.0, a)
                r = 0.03 * T.k
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(176, 132, 40))
        if ex.get("sash"):
            sc = _hexc(ex["sash"])
            d.polygon([lp(-1.3, 0.34), lp(1.3, 0.34), lp(1.3, 0.04), lp(-1.3, 0.04)], fill=sc)
        if ex.get("belt"):
            bc = _hexc(ex["belt"])
            d.polygon([lp(-1.3, 0.50), lp(1.3, 0.50), lp(1.3, 0.38), lp(-1.3, 0.38)], fill=bc)
        if ex.get("pocket"):
            d.polygon([lp(-0.38, 0.45), lp(0.38, 0.45), lp(0.30, 0.02), lp(-0.30, 0.02)], fill=_mul(top, 0.86))
            d.line([lp(-0.14, B["TL"] - 0.12), lp(-0.16, B["TL"] - 0.55)], fill=(240, 230, 224), width=max(1, int(0.03 * T.k)))
            d.line([lp(0.14, B["TL"] - 0.12), lp(0.16, B["TL"] - 0.55)], fill=(240, 230, 224), width=max(1, int(0.03 * T.k)))
        if ex.get("stripe_col") and L["outfit"] == "kidcoat":
            for a in (0.55, 0.30):
                d.line([lp(-0.6, a), lp(0.6, a)], fill=_hexc(ex["stripe_col"]), width=max(1, int(0.04 * T.k)))
        if ex.get("buttons") and not ex.get("belts") and not ex.get("vest"):
            for a in (B["TL"] * 0.62, B["TL"] * 0.32, 0.05):
                p = lp(0.0, a)
                r = 0.03 * T.k
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=_hexc(ex["buttons"]))
        if ex.get("medals"):
            for i in range(3):
                p = lp(-0.30 + i * 0.08, B["TL"] * 0.55 - i * 0.02)
                r = 0.035 * T.k
                d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=(235, 200, 90))
        if L["outfit"] == "dress" and flare:
            for i in range(-3, 4):
                d.line([lp(i * 0.12, 0.25), lp(i * 0.22, -0.2)], fill=_mul(top, 0.88), width=max(1, int(0.014 * T.k)))

    shade_dir = (0.35, 0.65)
    T.blob(tpts, top, ow=0.055, shift=(0.45, 1.0), grad=(0.58, shade_dir, ex_box), detail=torso_detail,
           cres=(-0.08, -0.05, 0.9, 0.03))
    # collar / epaulettes / scarf / bow
    if ex.get("collar") and not ex.get("hood"):
        cc = _hexc(ex["collar"])
        cm = [W2(-0.25, B["TL"] + 0.0), W2(0.25, B["TL"] + 0.0), W2(0.21, B["TL"] - 0.22), W2(0.0, B["TL"] - 0.30), W2(-0.21, B["TL"] - 0.22)]
        T.blob(cm, cc, ow=0.032, shift=(0, 0.6))
    if ex.get("scarf"):
        sc = _hexc(ex["scarf"])
        T.blob([W2(-0.33, B["TL"] + 0.02), W2(0.33, B["TL"] + 0.02), W2(0.40, B["TL"] - 0.18), W2(0.16, B["TL"] - 0.30),
                W2(-0.16, B["TL"] - 0.30), W2(-0.40, B["TL"] - 0.18)], sc, ow=0.04)
        T.blob([W2(0.10, B["TL"] - 0.2), W2(0.30, B["TL"] - 0.2), W2(0.32, B["TL"] - 0.7), W2(0.14, B["TL"] - 0.7)], _mul(sc, 0.9), ow=0.035)
    if ex.get("bow"):
        bc = _hexc(ex["bow"])
        c = W2(0.0, B["TL"] - 0.18)
        T.blob([c, (c[0] - 0.20, c[1] - 0.10), (c[0] - 0.20, c[1] + 0.10)], bc, ow=0.03)
        T.blob([c, (c[0] + 0.20, c[1] - 0.10), (c[0] + 0.20, c[1] + 0.10)], bc, ow=0.03)
        T.blob(T.ell_pts(c[0], c[1], 0.045, 0.045, 10), _mul(bc, 0.8), ow=0.02)
    if ex.get("epaulette"):
        ec = _hexc(ex["epaulette"])
        big = 1.35 if ex.get("epaulette_big") else 1.0
        for sgn in (-1, 1):
            c = W2(sgn * (B["sw"] + 0.03), B["TL"] - 0.26)
            T.blob(T.ell_pts(c[0], c[1], 0.15 * big, 0.075 * big, 18, sgn * 0.5 + th), ec, ow=0.03)
            if ex.get("epaulette_big"):
                for i in range(4):
                    T.stroke([(c[0] + sgn * 0.02 * i, c[1] + 0.07), (c[0] + sgn * 0.02 * i, c[1] + 0.20)], 0.015, ec)
    if ex.get("hood"):
        red = top
        # hood rim in front of the neck + strings
        c0 = W2(0.0, B["TL"] - 0.05)
        T.blob([W2(-0.34, B["TL"] + 0.0), W2(0.34, B["TL"] + 0.0), W2(0.22, B["TL"] - 0.18), W2(0.0, B["TL"] - 0.26),
                W2(-0.22, B["TL"] - 0.18)], _mul(red, 0.8), ow=0.04)

    # --- neck + head
    hc = rig["hcen"]
    neck_top = (hc[0] - e[0] * 0.2, hc[1] - e[1] * 0.2)
    nb = W2(0.0, B["TL"] - 0.05)
    T.tube([nb, hc], 0.17, _mul(skin, 0.9), ow=0.03)
    # --- arms (after torso, before head for correct layering w/ chin)
    arm_col = {"line": None, "skin": skin, "sleeve": top}.get(arm_style)
    for k_ in (0, 1):
        sh_, el, ha = rig["arms"][k_]
        pts = [sh_, el, ha]
        if arm_style == "skin":
            T.tube(pts, 0.085, _mul(skin, 0.92 if k_ == 0 else 1.0), ow=0.03)
        elif arm_style == "sleeve":
            T.tube(pts, 0.13, top, ow=0.035)
            T.stroke([el, ha], 0.07, skin) if False else None
        else:
            T.stroke(pts, 0.066, PLUM)
    # props between arms and head
    if prop == "rifle" and act == "march":
        _draw_prop_rifle(T, rig, hands_pts[1], hands_pts[0], act)
    # head
    tilt = float(pose.get("tilt", 0.0)) + sp["tilt"]
    hr = sp["headrot"] if sp["headrot"] is not None else (rig["lean_deg"] * 0.35 + tilt)
    if sp["headrot"] is not None:
        hr = sp["headrot"] + tilt
    HT, hanch = _draw_head(L, E, pose, A, ss, k, skin, hair_col, rig_age_feats)
    hs = B["hs"]
    himg = HT.im
    if abs(hr) > 0.05:
        himg = himg.rotate(-hr, resample=Image.BICUBIC, center=(HT.ox, HT.oy))
    hx_, hy_ = T.P(hc[0], hc[1])
    T.im.alpha_composite(himg, (int(round(hx_ - HT.ox)), int(round(hy_ - HT.oy))))
    # --- props in front
    if prop == "hammer":
        _draw_prop_hammer(T, rig["arms"][1][1], hands_pts[1])
    elif prop == "cane":
        _draw_prop_cane(T, hands_pts[1])
    elif prop == "phone":
        c = ((hands_pts[0][0] + hands_pts[1][0]) / 2.0, (hands_pts[0][1] + hands_pts[1][1]) / 2.0 - 0.05)
        if act == "lie_phone":
            c = ((hands_pts[0][0] + hands_pts[1][0]) / 2.0 + 0.02, (hands_pts[0][1] + hands_pts[1][1]) / 2.0)
        glow = _hexc(pose.get("phone_glow", "#7fb6ff"))
        _draw_prop_phone(T, c, float(pose.get("phone_tilt", 90.0 if act == "lie_phone" else 0.0)), glow)
    # hands (dots)
    for k_ in (0, 1):
        ha = hands_pts[k_]
        if arm_style == "skin" and prop not in ("phone",):
            T.dot(ha[0], ha[1], 0.065, PLUM)
            T.dot(ha[0], ha[1], 0.045, skin)
        else:
            T.dot(ha[0], ha[1], 0.07, PLUM)
    # --- emit
    img = T.im
    if ss > 1:
        img = img.resize((size_px, size_px), Image.LANCZOS)
    anchors = {}

    def to_px(p):
        return (p[0] * k / ss + size_px / 2.0, p[1] * k / ss + gy / ss)
    anchors["head"] = to_px(hc)
    anchors["mouth"] = to_px((hc[0], hc[1] + 0.285 * hs))
    anchors["hand_l"] = to_px(hands_pts[0])
    anchors["hand_r"] = to_px(hands_pts[1])
    anchors["feet"] = (size_px / 2.0, size_px * (1 - 0.012))
    anchors["hip"] = to_px(rig["H"])
    anchors["px_per_u"] = k / ss
    if facing < 0:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
        for kk in ("head", "mouth", "hand_l", "hand_r", "hip", "feet"):
            anchors[kk] = (size_px - anchors[kk][0], anchors[kk][1])
    if light:
        img = _apply_light(img, light, facing)
    return img, anchors


def _apply_light(img, light, facing):
    """light: {"mul": hex|(r,g,b) multiply tint, "amt": 0..1, "side": -1..1 (-1 light from left), "rim": hex, "rim_amt": 0..1}"""
    a = np.asarray(img, np.float32).copy()
    rgb = a[..., :3]
    h, w = rgb.shape[:2]
    mulc = light.get("mul")
    amt = float(light.get("amt", 1.0))
    if mulc is not None:
        m = np.array(_hexc(mulc) if not isinstance(mulc, (int, float)) else (mulc,) * 3, np.float32) / 255.0
        m = 1.0 + (m - 1.0) * amt
        rgb *= m[None, None, :]
    side = float(light.get("side", 0.0))
    if abs(side) > 1e-3:
        xs = np.linspace(-1, 1, w, dtype=np.float32)[None, :, None]
        g = 1.0 + 0.22 * side * xs * float(light.get("contrast", 1.0))
        rgb *= g
    rim = light.get("rim")
    if rim:
        rc = np.array(_hexc(rim), np.float32)
        ra = float(light.get("rim_amt", 0.5))
        alpha = a[..., 3] / 255.0
        sd = side if abs(side) > 1e-3 else -1.0
        sh = max(1, int(w * 0.012))
        shifted = np.roll(alpha, int(-sd * sh * 1), axis=1)
        edge = np.clip(alpha - shifted, 0, 1) if sd < 0 else np.clip(alpha - np.roll(alpha, sh, axis=1), 0, 1)
        edge = np.clip(np.roll(alpha, int(sd * sh), axis=1) * 0 + (alpha - np.roll(alpha, int(sd * -sh), axis=1)), 0, 1)
        rgb = rgb * (1 - edge[..., None] * ra) + rc[None, None, :] * edge[..., None] * ra
    a[..., :3] = np.clip(rgb, 0, 255)
    return Image.fromarray(a.astype(np.uint8), "RGBA")


_CACHE = OrderedDict()


def _key(look, pose, size_px, facing, light):
    try:
        return json.dumps([look, pose, int(size_px), int(facing), light], sort_keys=True, default=str)
    except Exception:
        return repr((look, pose, size_px, facing, light))


def _cached(look, pose, size_px, facing, light):
    kk = _key(look, pose, size_px, facing, light)
    if kk in _CACHE:
        _CACHE.move_to_end(kk)
        return _CACHE[kk]
    res = _render(look, pose, size_px, 1 if facing >= 0 else -1, light)
    _CACHE[kk] = res
    while len(_CACHE) > 100:
        _CACHE.popitem(last=False)
    return res


def draw_character(look, pose=None, size_px=600, facing=1, light=None):
    """Whole body, feet at bottom-centre, transparent RGBA square size_px x size_px."""
    img, _ = _cached(look, pose or {}, size_px, facing, light)
    return img.copy()


def character_anchors(look, pose=None, size_px=600, facing=1):
    """Pixel anchors inside the image returned by draw_character: head, mouth, hand_l, hand_r, hip, feet."""
    _, an = _cached(look, pose or {}, size_px, facing, None)
    return dict(an)


# --------------------------------------------------------------------------------------
# blink
# --------------------------------------------------------------------------------------
_BLINK = {}


def _blink_starts(seed, upto):
    rec = _BLINK.get(seed)
    if rec is None:
        rec = {"rng": random.Random(int(seed) * 7919 + 13), "t": [], "last": 0.0}
        rec["last"] = rec["rng"].uniform(0.4, 1.6)
        rec["t"].append(rec["last"])
        _BLINK[seed] = rec
    while rec["last"] < upto:
        rec["last"] += 4.0 / 30.0 + rec["rng"].uniform(0.5, 2.3)
        rec["t"].append(rec["last"])
    return rec["t"]


def blink_at(t, seed=0):
    """0 open, .5 half, 1 shut. 4 frames (30 fps): half, shut, shut, half; interval .5-2.3 s; deterministic."""
    if t < 0:
        return 0.0
    starts = _blink_starts(seed, t + 3.0)
    for s in starts:
        if s > t + 1e-9:
            break
        f = int((t - s) * 30.0 + 1e-6)
        if 0 <= f < 4:
            return 0.5 if f in (0, 3) else 1.0
    return 0.0


# --------------------------------------------------------------------------------------
# sheet / options
# --------------------------------------------------------------------------------------
def _font(sz):
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "fonts", "DejaVuSans-Bold.ttf"), "DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf", "/Library/Fonts/Arial Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(p, sz)
        except Exception:
            pass
    return ImageFont.load_default()


def character_sheet(out_png, looks, pose=None, cell=(300, 420), cols=5, bg=(120, 150, 200)):
    """looks: {name: look-dict or (look-dict, pose-dict)}"""
    names = list(looks.keys())
    rows = (len(names) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell[0], rows * cell[1]), bg)
    d = ImageDraw.Draw(sheet)
    f = _font(15)
    for i, n in enumerate(names):
        v = looks[n]
        lk, ps = (v if isinstance(v, (tuple, list)) else (v, {}))
        im = draw_character(lk, ps, cell[1] - 20)
        x = (i % cols) * cell[0] + (cell[0] - im.width) // 2
        y = (i // cols) * cell[1] + 18
        sheet.paste(im, (x, y), im)
        d.text(((i % cols) * cell[0] + 6, (i // cols) * cell[1] + 2), str(n), fill=(255, 255, 255), font=f)
    d_ = os.path.dirname(os.path.abspath(out_png))
    if d_ and not os.path.isdir(d_):
        os.makedirs(d_)
    sheet.save(out_png)
    return out_png


def list_options():
    return {
        "hair_style": list(HAIR_STYLES), "hair_color": "hex", "skin": "hex", "top": "hex", "pants": "hex",
        "shoes": "hex|None", "hat": list(HATS), "mustache": list(MUSTACHES), "beard": list(BEARDS),
        "glasses": [True, False], "cane": [True, False], "top_stripes": [True, False],
        "build": list(BUILDS), "age": list(AGES), "outfit": list(OUTFITS.keys()),
        "preset_looks": list(PRESET_LOOKS.keys()),
        "expressions": list(EXPRESSIONS), "poses": list(POSES), "props": list(PROPS), "mouths": list(MOUTHS),
        "extra_keys": ["belts", "collar", "epaulette", "buttons", "plume", "hat_col", "hat_band", "sash", "vest", "scarf",
                       "bow", "hood", "pocket", "flare", "legs(line|pants)", "arm(line|skin|sleeve)", "stripe_col", "pj_dots",
                       "medals", "beard_len"],
        "pose_keys": ["act", "phase", "lean", "arm_l", "arm_r", "prop", "expr", "blink", "look", "talk", "brow", "sweat",
                      "tilt", "age_t", "mouth", "phone_glow", "phone_tilt", "shadow", "lid"],
    }


# --------------------------------------------------------------------------------------
# self-test
# --------------------------------------------------------------------------------------
def _selftest():
    import time
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "_tests")
    if not os.path.isdir(out):
        os.makedirs(out)
    items = OrderedDict()
    P = PRESET_LOOKS
    items["soldier / march"] = (P["soldier"], {"act": "march", "phase": 0.15, "expr": "stern", "prop": "rifle"})
    items["officer / point"] = (P["officer"], {"act": "point", "expr": "smirk"})
    items["soldier_mustache / shock"] = (P["soldier_mustache"], {"act": "hands_up", "expr": "shock", "sweat": True})
    items["friend / hold_phone"] = (P["friend_hoodie"], {"act": "hold_phone", "expr": "sleepy", "phone_glow": "#7fb6ff"})
    items["friend / yawn"] = (P["friend_hoodie"], {"act": "yawn_stretch", "phase": 0.5, "talk": 0.0})
    items["hero / stand red_eyes"] = (P["hero_guy"], {"act": "stand", "expr": "red_eyes"})
    items["hero / hammer"] = (P["hero_guy"], {"act": "hammer", "phase": 0.55, "expr": "grin", "talk": 0.8})
    items["hero age_t .55"] = (P["hero_guy"], {"act": "stand", "age_t": 0.55, "expr": "shock"})
    items["hero age_t 1.0"] = (P["hero_guy"], {"act": "shuffle_old", "age_t": 1.0, "expr": "neutral"})
    items["old / shuffle"] = (P["hero_old"], {"act": "shuffle_old", "phase": 0.3, "expr": "yawn"})
    items["kid / wave"] = (P["kid"], {"act": "wave", "expr": "laugh"})
    items["tourist man / walk"] = (P["tourist_man"], {"act": "walk", "phase": 0.2, "expr": "smirk"})
    items["tourist woman / cheer"] = (P["tourist_woman"], {"act": "cheer", "expr": "grin", "phase": 0.3})
    items["tourist parent / think"] = (P["tourist_parent"], {"act": "think", "expr": "worried"})
    items["pajama / lie_phone"] = (P["sleepy_pajama"], {"act": "lie_phone", "expr": "sleepy", "phone_glow": "#8fc0ff"})
    t0 = time.time()
    character_sheet(os.path.join(out, "chars_sheet.png"), items, cell=(340, 440), cols=5)
    print("sheet in %.1fs" % (time.time() - t0))
    # age strip
    strip = OrderedDict()
    for i, a in enumerate((0.0, 0.25, 0.5, 0.75, 1.0)):
        strip["age_t %.2f" % a] = (P["hero_guy"], {"act": "stand", "age_t": a, "expr": "neutral"})
    character_sheet(os.path.join(out, "age_strip.png"), strip, cell=(340, 440), cols=5)
    # expressions sheet
    ex = OrderedDict()
    for n in EXPRESSIONS:
        ex[n] = (P["hero_guy"], {"act": "stand", "expr": n})
    character_sheet(os.path.join(out, "expr_sheet.png"), ex, cell=(260, 340), cols=7)
    pz = OrderedDict()
    for n in POSES:
        pz[n] = (P["friend_hoodie"] if n in ("hold_phone", "lie_phone", "bed_sit") else P["hero_guy"], {"act": n, "phase": 0.3})
    character_sheet(os.path.join(out, "poses_sheet.png"), pz, cell=(260, 340), cols=6)
    t0 = time.time()
    for i in range(5):
        draw_character(P["soldier"], {"act": "march", "phase": i / 5.0 + 0.01}, 900)
    print("900px frame: %.2fs avg" % ((time.time() - t0) / 5))
    print("ok ->", out)


if __name__ == "__main__":
    _selftest()
