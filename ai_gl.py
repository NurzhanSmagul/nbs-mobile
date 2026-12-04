# -*- coding: utf-8 -*-
"""3D PRO: объёмные сцены через WebGL2 (Microsoft Edge / Google Chrome без окна).
Код сцены строит её так же, как c.scene3d, но картинка — как в мультфильме: свет, мягкие тени, блики, туман,
огонь и частицы, персонажи с лицами (рот двигается по голосу). Если браузера нет — c.gl3d() падает понятной ошибкой,
а ИИ переделывает сцену на c.scene3d."""
import base64
import io
import math
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "gl3d" / "engine.html"


class GLUnavailable(RuntimeError):
    pass


def _import_pw():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except Exception:
        pass
    if getattr(sys, "frozen", False):
        raise GLUnavailable("в этой сборке нет пакета playwright для 3D PRO")
    # один раз пробуем доустановить сами (браузер не скачиваем: используем Edge/Chrome, который уже есть в системе)
    import subprocess
    flags = 0x08000000 if sys.platform == "win32" else 0
    for extra in ([], ["--user"]):
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q"] + extra + ["playwright"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600, creationflags=flags)
            import importlib
            importlib.invalidate_caches()
            from playwright.sync_api import sync_playwright
            return sync_playwright
        except Exception:
            continue
    raise GLUnavailable("для 3D PRO нужен пакет playwright: откройте командную строку и выполните  pip install playwright")


class _Bridge:
    """Один браузер на весь процесс рендера. Размер кадра задаётся при запуске."""
    inst = None

    def __init__(self, W, H):
        if not ENGINE.exists():
            raise GLUnavailable("нет файла движка 3D PRO: %s (переустановите программу)" % ENGINE)
        sync_playwright = _import_pw()
        self.W, self.H = W, H
        self.pw = sync_playwright().start()
        args = ["--ignore-gpu-blocklist", "--enable-gpu-rasterization", "--enable-unsafe-swiftshader", "--use-angle=default"]
        self.browser, err = None, ""
        for ch in (os.environ.get("NBS_GL_CHANNEL") or None, "msedge", "chrome", None):
            try:
                kw = {"headless": True, "args": args}
                if ch:
                    kw["channel"] = ch
                self.browser = self.pw.chromium.launch(**kw)
                break
            except Exception as e:
                err = str(e).splitlines()[0][:200]
        if self.browser is None:
            self.pw.stop()
            raise GLUnavailable("нет браузера Edge/Chrome для 3D PRO (%s)" % err)
        self.page = self.browser.new_page(viewport={"width": W, "height": H})
        url = ENGINE.resolve().as_uri() + "?w=%d&h=%d" % (W, H)
        self.page.goto(url)
        try:
            self.page.wait_for_function("window.ready === true", timeout=60000)
        except Exception:
            raise GLUnavailable("WebGL2 недоступен в браузере (видеокарта/драйвер)")

    @classmethod
    def get(cls, W, H):
        if cls.inst is None or (cls.inst.W, cls.inst.H) != (W, H):
            cls.close()
            cls.inst = _Bridge(W, H)
        return cls.inst

    @classmethod
    def close(cls):
        if cls.inst is not None:
            try:
                cls.inst.browser.close()
                cls.inst.pw.stop()
            except Exception:
                pass
            cls.inst = None

    def render(self, scene):
        d = self.page.evaluate("s => renderScene(s)", scene)
        return Image.open(io.BytesIO(base64.b64decode(d.split(",", 1)[1]))).convert("RGB")


def _blank(im):
    sm = im.resize((32, 18))
    return max(sm.getextrema()[i][1] for i in range(3)) < 12


def _v(p, n=3):
    p = list(p) if isinstance(p, (list, tuple)) else [p] * n
    return [float(x) for x in p[:n]]


def _c(c):
    if c is None:
        return None
    if isinstance(c, str):
        return c if c.startswith("#") else "#" + c
    return [float(x) for x in c[:3]]


class GL3D:
    """g = c.gl3d(cam=(0,1.6,6), look=(0,1,0), fov=45, sky="day"); g.ground("grass"); g.hero(...); g.render()"""

    def __init__(self, c, cam=(0, 1.6, 6), look=(0, 1, 0), fov=45, sky="day", sun=(-0.45, 0.85, 0.55), ambient=None,
                 sun_k=None, light=None, bg=None, up=(0, 1, 0), shadows=True, rim=None, quality=0.92):
        self.c = c
        self.S = {"t": float(getattr(c, "t", 0.0)), "cam": {"e": _v(cam), "c": _v(look), "fov": float(fov), "up": _v(up)},
                  "sky": sky if isinstance(sky, str) else _c(sky), "sun": _v(sun), "objs": [], "heroes": [], "fx": [],
                  "shadows": bool(shadows), "q": float(quality)}
        if ambient is not None:
            self.S["ambient"] = _c(ambient)
        if sun_k is not None:
            self.S["sunK"] = float(sun_k)
        if light is not None:
            p, col, k = (list(light) + [None, None, None])[:3]
            self.S["light"] = {"p": _v(p), "col": _c(col or (255, 150, 70)), "k": float(k if k is not None else 2.0)}
        if bg is not None:
            self.S["bg"] = _c(bg)
        if rim is not None:
            self.S["rim"] = _c(rim)

    # ---- мир
    def ground(self, kind="grass", y=0.0, color=None, size=60):
        self.S["objs"].append({"t": "ground", "kind": kind, "y": float(y), "col": _c(color), "size": float(size)}); return self

    def box(self, p, size=(1, 1, 1), color=(200, 200, 200), rot=(0, 0, 0), mat="plain", shadow=True):
        self.S["objs"].append({"t": "box", "p": _v(p), "size": _v(size), "col": _c(color), "rot": _v(rot), "mat": mat, "shadow": shadow}); return self

    def ball(self, p, r=0.5, color=(200, 200, 200), rot=(0, 0, 0), mat="plain", low=False, shadow=True):
        self.S["objs"].append({"t": "ball", "p": _v(p), "r": _v(r), "col": _c(color), "rot": _v(rot), "mat": mat, "low": bool(low), "shadow": shadow}); return self

    def cylinder(self, p, r=0.3, h=1.0, color=(200, 200, 200), rot=(0, 0, 0), mat="plain"):
        self.S["objs"].append({"t": "cyl", "p": _v(p), "r": float(r), "h": float(h) / 2, "col": _c(color), "rot": _v(rot), "mat": mat}); return self

    def rock(self, p, s=0.5, color=None, seed=1):
        self.S["objs"].append({"t": "rock", "p": _v(p), "s": _v(s), "col": _c(color), "seed": seed}); return self

    def tree(self, p, s=1.0, kind="round", color=None):
        self.S["objs"].append({"t": "tree", "p": _v(p), "s": float(s), "kind": kind, "col": _c(color)}); return self

    def cloud(self, p, s=1.0, color=None):
        self.S["objs"].append({"t": "cloud", "p": _v(p), "s": float(s), "col": _c(color)}); return self

    def fire(self, p, s=1.0, seed=4):
        self.S["objs"].append({"t": "fire", "p": _v(p), "s": float(s), "seed": seed}); return self

    def fx(self, kind="snow", p=(0, 0, 0), area=(8, 5, 8), n=150, seed=9):
        self.S["fx"].append({"kind": kind, "p": _v(p), "area": _v(area), "n": int(min(n, 2000)), "seed": seed}); return self

    # ---- персонажи
    def hero(self, p, kind="ball", color=None, color2=None, size=1.0, yaw=None, eyes="open", mouth="smile",
             m=None, brow=0.0, look=(0, 0), blush=0, sweat=0, tears=0, glasses=0, blink=0.0, big=1.0, arms=False,
             arm_l=None, arm_r=None, leg_l=0.0, leg_r=0.0, squash=1.0, lean=0.0, hat=None, hat_color=None,
             toast=0.0, hold=None, seed=None, name=None, who=None, skin=None):
        """kind: ball (шар любого цвета с ножками) | mallow (зефирка с ручками) | bat (летучая мышь) | monkey (обезьянка).
        p — точка у ног (для bat — центр). who="имя из VOICE" — рот сам двигается по голосу (m можно не задавать)."""
        name = who or name
        if m is None:
            m = self.c.voice(self.c.t, who) if who else 0.0
            if who and mouth in ("smile", "flat", "smirk", "wavy"):
                mouth = "open" if m > 0.08 else mouth
        f = {"eyes": eyes, "mouth": mouth, "m": float(m), "brow": float(brow), "look": _v(look, 2), "blush": blush,
             "sweat": sweat, "tears": tears, "glasses": glasses, "blink": float(blink), "big": float(big)}
        h = {"kind": kind, "p": _v(p), "col": _c(color), "col2": _c(color2), "size": float(size), "face": f,
             "arms": bool(arms) or kind == "mallow", "legL": float(leg_l), "legR": float(leg_r), "squash": float(squash),
             "lean": float(lean), "hat": hat, "hatCol": _c(hat_color), "toast": float(toast), "hold": hold,
             "skin": _c(skin), "id": name or "%s%d" % (kind, len(self.S["heroes"])), "seed": seed or (len(self.S["heroes"]) * 7 + 3)}
        if yaw is not None:
            h["yaw"] = float(yaw)
        if arm_l is not None:
            h["armL"] = float(arm_l)
        if arm_r is not None:
            h["armR"] = float(arm_r)
        self.S["heroes"].append(h)
        return self

    def rig(self, p=(0, 0, 0), yaw=None, scale=1.0, shadow=0.45, name=None):
        """Свой персонаж из деталей (любой: человек, животное, робот, монстр). Координаты деталей — относительно точки
        у ног p, в метрах, «вперёд» (лицо) = +z. yaw=None — повернуть к камере. Возвращает Rig."""
        p = _v(p)
        if yaw is None:
            e = self.S["cam"]["e"]
            yaw = math.atan2(e[0] - p[0], e[2] - p[2]) * 0.85
        if shadow:
            self.S.setdefault("shadowsAt", []).append([p[0], p[2], float(shadow) * float(scale) * 1.4, 0.55])
        return Rig(self, p, float(yaw), float(scale), name)

    # ---- проекция (для текста/подписей поверх 3D)
    def project(self, p):
        W, H = self.c.W, self.c.H
        e, l, up = self.S["cam"]["e"], self.S["cam"]["c"], self.S["cam"]["up"]
        f = [l[i] - e[i] for i in range(3)]
        n = math.sqrt(sum(x * x for x in f)) or 1
        f = [x / n for x in f]
        s = [f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0]]
        n = math.sqrt(sum(x * x for x in s)) or 1
        s = [x / n for x in s]
        u = [s[1] * f[2] - s[2] * f[1], s[2] * f[0] - s[0] * f[2], s[0] * f[1] - s[1] * f[0]]
        d = [p[i] - e[i] for i in range(3)]
        x, y, z = sum(d[i] * s[i] for i in range(3)), sum(d[i] * u[i] for i in range(3)), sum(d[i] * f[i] for i in range(3))
        if z <= 0.05:
            return None
        k = 1 / math.tan(math.radians(self.S["cam"]["fov"]) / 2)
        sx = W / 2 + x / z * k * H / 2
        sy = H / 2 - y / z * k * H / 2
        return (sx, sy, k * H / 2 / z, z)

    def render(self):
        c = self.c
        k = float(getattr(c, "_gl_scale", 1.0) or 1.0)
        w, h = max(64, int(c.W * k) // 2 * 2), max(64, int(c.H * k) // 2 * 2)
        br = _Bridge.get(w, h)
        im = br.render(self.S)
        if _blank(im) and not self.S.get("bg"):
            # браузер иногда отдаёт пустой кадр (сбой WebGL) — перерисовываем, при повторе перезапускаем браузер
            im = br.render(self.S)
            if _blank(im):
                _Bridge.close()
                im = _Bridge.get(w, h).render(self.S)
        if im.size != c.img.size:
            im = im.resize(c.img.size, Image.BICUBIC)
        c.img.paste(im, (0, 0))
        # для автопроверки кадра: где персонажи на экране, говорят ли они
        if getattr(c, "_check", False):
            for hh in self.S["heroes"]:
                sz = hh["size"]
                top = [hh["p"][0], hh["p"][1] + (1.0 if hh["kind"] != "bat" else 0.3) * sz, hh["p"][2]]
                ctr = [hh["p"][0], hh["p"][1] + (0.5 if hh["kind"] != "bat" else 0.0) * sz, hh["p"][2]]
                pc, pt = self.project(ctr), self.project(top)
                rad = abs(pc[1] - pt[1]) if (pc and pt) else 0
                c._gl_heroes.append({"name": hh["id"], "p": pc, "r": rad, "m": hh["face"]["m"]})
        return self


class Rig:
    """r = g.rig((x,0,z)); r.head((0,1.45,0), 0.32, skin, who="boy", eyes=..., mouth=...); r.ball(...); r.box(...);
    r.limb(a, b, 0.07, color) — рука/нога/хвост/шея от точки a к точке b (можно согнуть: a -> локоть -> кисть)."""

    def __init__(self, g, p, yaw, k, name):
        self.g, self.p, self.yaw, self.k, self.name = g, p, yaw, k, name
        self._c, self._s = math.cos(yaw), math.sin(yaw)

    def w(self, q):
        """Локальная точка детали -> мировая."""
        x, y, z = (float(v) * self.k for v in _v(q))
        return [self.p[0] + x * self._c + z * self._s, self.p[1] + y, self.p[2] - x * self._s + z * self._c]

    def _r(self, rot):
        r = _v(rot)
        return [r[0] + self.yaw, r[1], r[2]]

    def head(self, c, r=0.3, color=(255, 214, 170), color2=None, **face):
        """Голова с лицом (глаза, рот, брови, эмоции как у g.hero; who= — рот по голосу)."""
        q = self.w(c)
        rr = float(r) * self.k
        face.setdefault("name", self.name)
        self.g.hero([q[0], q[1] - rr, q[2]], kind="head", color=color, color2=color2 or color, size=2 * rr,
                    yaw=self.yaw + float(face.pop("turn", 0.0)), **face)
        h = self.g.S["heroes"][-1]
        h["feet"] = False
        return self

    def ball(self, c, r=0.2, color=(200, 200, 200), rot=(0, 0, 0), mat="plain", low=False):
        rr = [float(v) * self.k for v in _v(r)]
        self.g.ball(self.w(c), rr, color, rot=self._r(rot), mat=mat, low=low, shadow=False)
        return self

    def box(self, c, size=(0.3, 0.3, 0.3), color=(200, 200, 200), rot=(0, 0, 0), mat="plain"):
        self.g.box(self.w(c), [float(v) * self.k for v in _v(size)], color, rot=self._r(rot), mat=mat, shadow=False)
        return self

    def limb(self, *pts, r=0.07, color=(200, 200, 200), r_end=None, mat="plain"):
        """Гладкая «колбаска» через точки (2 и больше): руки, ноги, шея, хвост, щупальца, рога."""
        if len(pts) >= 2 and not isinstance(pts[-1], (list, tuple)):
            r, pts = pts[-1], pts[:-1]
        P = [self.w(q) for q in pts]
        r0 = float(r) * self.k
        r1 = float(r_end) * self.k if r_end is not None else r0
        self.g.S["objs"].append({"t": "limb", "pts": P, "r0": r0, "r1": r1, "col": _c(color), "mat": mat})
        return self


def build_engine(src_dir, out):
    """Собирает engine.html из частей движка (вызывается при сборке программы)."""
    parts = [Path(src_dir) / n for n in ("engine.js", "chars.js", "gl3d.js")]
    Path(out).write_text("".join(p.read_text(encoding="utf-8") for p in parts), encoding="utf-8")
