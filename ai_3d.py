# -*- coding: utf-8 -*-
"""3D для «AI-сценариста»: трассировка лучей на numpy (шары, эллипсоиды, коробки, цилиндры, земля),
солнце с тенями, мягкий свет неба, блики, контур как в мультфильме, туман и размытие фона (глубина резкости).
Используется из кода сцены:  s = c.scene3d(cam=(0, 2, 8), look=(0, 1, 0)); s.sphere(...); s.render()"""
import math

import numpy as np
from PIL import Image, ImageFilter

EPS = 1e-3


def _v(p):
    return np.asarray(p, dtype=np.float32)


def _norm(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-9)


def _rgb(c):
    if isinstance(c, str):
        s = c.lstrip("#")
        c = tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    return np.asarray(c[:3], dtype=np.float32) / 255.0


class Scene3D:
    def __init__(self, canvas, cam=(0.0, 2.5, 8.0), look=(0.0, 1.0, 0.0), fov=50.0,
                 sky=((120, 170, 255), (235, 228, 255)), sun=(-0.5, -1.0, -0.45), sun_color=(255, 246, 232),
                 sun_power=1.0, ambient=0.42, fog=0.0, fog_color=None, shadows=True, scale=0.75, outline=0.0,
                 rim=0.25, exposure=1.0, roll=0.0):
        self.c = canvas
        self.cam, self.look = _v(cam), _v(look)
        self.fov, self.roll = float(fov), float(roll)
        self.sky_top, self.sky_bot = _rgb(sky[0]), _rgb(sky[1])
        self.sun = _norm(_v(sun))
        self.sun_col = _rgb(sun_color) * float(sun_power)
        self.ambient, self.fog = float(ambient), float(fog)
        self.fog_col = _rgb(fog_color) if fog_color is not None else (self.sky_top + self.sky_bot) / 2
        self.shadows, self.outline, self.rim, self.exposure = shadows, float(outline), float(rim), float(exposure)
        self.scale = max(0.2, min(1.5, float(scale)))
        self.objs = []
        self.ground = None
        self._basis()

    # ---- объекты
    def _mat(self, color, spec, gloss, glow):
        return {"col": _rgb(color), "spec": float(spec), "gloss": float(gloss), "glow": float(glow)}

    def sphere(self, p, r, color=(220, 220, 220), spec=0.35, gloss=40, glow=0.0):
        self.objs.append(("e", _v(p), _v((r, r, r)), 0.0, self._mat(color, spec, gloss, glow)))
        return len(self.objs) - 1

    def ellipsoid(self, p, radii, color=(220, 220, 220), spec=0.3, gloss=30, glow=0.0):
        self.objs.append(("e", _v(p), _v(radii), 0.0, self._mat(color, spec, gloss, glow)))
        return len(self.objs) - 1

    def box(self, p, size, color=(200, 200, 200), rot=0.0, spec=0.15, gloss=20, glow=0.0):
        """p — центр коробки, size — (ширина, высота, глубина), rot — поворот вокруг вертикали (градусы)."""
        self.objs.append(("b", _v(p), _v(size) / 2, math.radians(rot), self._mat(color, spec, gloss, glow)))
        return len(self.objs) - 1

    def cylinder(self, p, r, h, color=(200, 200, 200), spec=0.2, gloss=25, glow=0.0):
        """p — центр нижнего основания, вертикальный цилиндр радиуса r и высоты h."""
        self.objs.append(("c", _v(p), _v((r, h, 0)), 0.0, self._mat(color, spec, gloss, glow)))
        return len(self.objs) - 1

    def plane(self, y=0.0, color=(90, 150, 90), color2=None, tile=1.0, spec=0.05):
        """Земля на высоте y. color2 — шахматка с размером клетки tile."""
        self.ground = {"y": float(y), "col": _rgb(color), "col2": _rgb(color2) if color2 is not None else None,
                       "tile": max(0.05, float(tile)), "spec": float(spec)}

    # ---- камера
    def _basis(self):
        f = _norm(self.look - self.cam)
        up = np.array([0, 1, 0], np.float32)
        if abs(float(f[1])) > 0.999:
            up = np.array([0, 0, 1], np.float32)
        r = _norm(np.cross(f, up))
        u = np.cross(r, f)
        if self.roll:
            a = math.radians(self.roll)
            r, u = r * math.cos(a) + u * math.sin(a), u * math.cos(a) - r * math.sin(a)
        self.f, self.r, self.u = f, r, u
        self.th = math.tan(math.radians(self.fov) / 2)

    def project(self, p):
        """Точка мира -> (x, y, масштаб пикс/ед., глубина) в координатах кадра; None, если за камерой."""
        d = _v(p) - self.cam
        z = float(np.dot(d, self.f))
        if z <= 1e-3:
            return None
        W, H = self.c.W, self.c.H
        asp = W / float(H)
        x = float(np.dot(d, self.r)) / (z * self.th * asp)
        y = float(np.dot(d, self.u)) / (z * self.th)
        return ((x + 1) / 2 * W, (1 - y) / 2 * H, H / (2 * z * self.th), z)

    # ---- пересечения
    def _hit(self, O, D, k):
        typ, p, s, rot, m = self.objs[k]
        if typ == "e":
            o = (O - p) / s
            d = D / s
            a = np.einsum("ij,ij->i", d, d) if d.ndim == 2 else None
            b = d @ o if O.ndim == 1 else np.einsum("ij,ij->i", o, d)
            cc = (float(o @ o) - 1.0) if O.ndim == 1 else (np.einsum("ij,ij->i", o, o) - 1.0)
            disc = b * b - a * cc
            ok = disc > 0
            sq = np.sqrt(np.where(ok, disc, 0))
            t0 = (-b - sq) / a
            t1 = (-b + sq) / a
            t = np.where(t0 > EPS, t0, t1)
            return np.where(ok & (t > EPS), t, np.inf)
        if typ == "b":
            cs, sn = math.cos(-rot), math.sin(-rot)
            o = O - p
            if o.ndim == 1:
                o = np.broadcast_to(o, D.shape)
            ox = o[:, 0] * cs - o[:, 2] * sn
            oz = o[:, 0] * sn + o[:, 2] * cs
            dx = D[:, 0] * cs - D[:, 2] * sn
            dz = D[:, 0] * sn + D[:, 2] * cs
            lo = np.stack([ox, o[:, 1], oz], 1)
            ld = np.stack([dx, D[:, 1], dz], 1)
            ld = np.where(np.abs(ld) < 1e-9, 1e-9, ld)
            t1 = (-s - lo) / ld
            t2 = (s - lo) / ld
            tmin = np.max(np.minimum(t1, t2), 1)
            tmax = np.min(np.maximum(t1, t2), 1)
            ok = tmax >= np.maximum(tmin, EPS)
            t = np.where(tmin > EPS, tmin, tmax)
            return np.where(ok, t, np.inf)
        if typ == "c":
            r, h = float(s[0]), float(s[1])
            o = O - p
            if o.ndim == 1:
                o = np.broadcast_to(o, D.shape)
            a = D[:, 0] ** 2 + D[:, 2] ** 2
            b = o[:, 0] * D[:, 0] + o[:, 2] * D[:, 2]
            cc = o[:, 0] ** 2 + o[:, 2] ** 2 - r * r
            disc = b * b - a * cc
            ok = (disc > 0) & (a > 1e-9)
            sq = np.sqrt(np.where(ok, disc, 0))
            aa = np.where(a > 1e-9, a, 1)
            ts = (-b - sq) / aa
            ys = o[:, 1] + ts * D[:, 1]
            side = np.where(ok & (ts > EPS) & (ys >= 0) & (ys <= h), ts, np.inf)
            dy = np.where(np.abs(D[:, 1]) < 1e-9, 1e-9, D[:, 1])
            best = side
            for yc in (0.0, h):
                tc = (yc - o[:, 1]) / dy
                xx = o[:, 0] + tc * D[:, 0]
                zz = o[:, 2] + tc * D[:, 2]
                cap = np.where((tc > EPS) & (xx * xx + zz * zz <= r * r), tc, np.inf)
                best = np.minimum(best, cap)
            return best
        return np.full(D.shape[0], np.inf, np.float32)

    def _normal(self, P, k):
        typ, p, s, rot, m = self.objs[k]
        if typ == "e":
            return _norm((P - p) / (s * s))
        if typ == "b":
            cs, sn = math.cos(-rot), math.sin(-rot)
            q = P - p
            lx = q[:, 0] * cs - q[:, 2] * sn
            lz = q[:, 0] * sn + q[:, 2] * cs
            L = np.stack([lx / s[0], q[:, 1] / s[1], lz / s[2]], 1)
            ax = np.argmax(np.abs(L), 1)
            n = np.zeros_like(L)
            n[np.arange(len(L)), ax] = np.sign(L[np.arange(len(L)), ax])
            c2, s2 = math.cos(rot), math.sin(rot)
            return np.stack([n[:, 0] * c2 - n[:, 2] * s2, n[:, 1], n[:, 0] * s2 + n[:, 2] * c2], 1)
        if typ == "c":
            r, h = float(s[0]), float(s[1])
            q = P - p
            n = np.stack([q[:, 0], np.zeros(len(q), np.float32), q[:, 2]], 1) / max(r, 1e-6)
            top = q[:, 1] >= h - 1e-3
            bot = q[:, 1] <= 1e-3
            n[top] = (0, 1, 0)
            n[bot] = (0, -1, 0)
            return _norm(n)
        return np.tile(np.array([0, 1, 0], np.float32), (len(P), 1))

    # ---- отрисовка
    def render(self, dof=0.0, focus=None, ui=False):
        """Рисует сцену на весь кадр. dof > 0 — размытие того, что не в фокусе (focus — расстояние или точка)."""
        c = self.c
        self._basis()
        rw, rh = max(16, int(c.W * self.scale)), max(16, int(c.H * self.scale))
        asp = c.W / float(c.H)
        jj = (np.arange(rw, dtype=np.float32) + 0.5) / rw * 2 - 1
        ii = 1 - (np.arange(rh, dtype=np.float32) + 0.5) / rh * 2
        X, Y = np.meshgrid(jj * self.th * asp, ii * self.th)
        D = _norm(self.f[None, None, :] + X[..., None] * self.r + Y[..., None] * self.u).reshape(-1, 3)
        N = D.shape[0]
        O = self.cam
        T = np.full(N, np.inf, np.float32)
        ID = np.full(N, -1, np.int32)
        for k in range(len(self.objs)):
            t = self._hit(O, D, k)
            m = t < T
            T[m] = t[m]
            ID[m] = k
        g = self.ground
        if g is not None:
            dy = np.where(np.abs(D[:, 1]) < 1e-9, -1e-9, D[:, 1])
            tg = (g["y"] - O[1]) / dy
            m = (tg > EPS) & (tg < T)
            T[m] = tg[m]
            ID[m] = -2
        hit = ID != -1
        col = np.zeros((N, 3), np.float32)
        # небо
        sk = np.clip(D[:, 1] * 0.5 + 0.5, 0, 1)[:, None] ** 0.8
        col[~hit] = (self.sky_bot + (self.sky_top - self.sky_bot) * sk[~hit])
        if hit.any():
            idx = np.nonzero(hit)[0]
            P = O + D[idx] * T[idx, None]
            Nn = np.zeros((len(idx), 3), np.float32)
            base = np.zeros((len(idx), 3), np.float32)
            spec = np.zeros(len(idx), np.float32)
            gloss = np.ones(len(idx), np.float32) * 20
            glow = np.zeros(len(idx), np.float32)
            ids = ID[idx]
            for k in range(len(self.objs)):
                mk = ids == k
                if not mk.any():
                    continue
                Nn[mk] = self._normal(P[mk], k)
                mat = self.objs[k][4]
                base[mk] = mat["col"]
                spec[mk], gloss[mk], glow[mk] = mat["spec"], mat["gloss"], mat["glow"]
            mg = ids == -2
            ao = np.ones(len(idx), np.float32)
            if mg.any():
                Nn[mg] = (0, 1, 0)
                Pg = P[mg]
                if g["col2"] is not None:
                    chk = (np.floor(Pg[:, 0] / g["tile"]) + np.floor(Pg[:, 2] / g["tile"])) % 2
                    base[mg] = np.where(chk[:, None] > 0, g["col2"], g["col"])
                else:
                    nz = (np.sin(Pg[:, 0] * 1.7) * np.sin(Pg[:, 2] * 1.3) * 0.04 + np.sin(Pg[:, 0] * 7.1 + Pg[:, 2] * 5.3) * 0.02)
                    base[mg] = g["col"] * (1 + nz[:, None])
                spec[mg] = g["spec"]
                # мягкое затенение под предметами (персонажи «стоят» на земле)
                a = np.ones(len(Pg), np.float32)
                for typ, p, s, rot, mat in self.objs:
                    rad = float(max(s[0], s[2])) if typ != "c" else float(s[0])
                    bottom = float(p[1] - (s[1] if typ in ("e", "b") else 0))
                    lift = bottom - g["y"]
                    if lift > rad * 1.5:
                        continue
                    dd = np.sqrt((Pg[:, 0] - p[0]) ** 2 + (Pg[:, 2] - p[2]) ** 2)
                    k = 0.55 * math.exp(-max(0.0, lift) / max(rad, 1e-3) * 1.5)
                    a *= 1 - k * np.exp(-(dd / (rad * 1.15)) ** 2)
                ao[mg] = a
            L = -self.sun
            ndl = np.clip(Nn @ L, 0, 1)
            sh = np.ones(len(idx), np.float32)
            if self.shadows and self.objs:
                lit = np.nonzero(ndl > 0)[0]
                if len(lit):
                    Po = P[lit] + Nn[lit] * 2e-3
                    Ld = np.broadcast_to(L, (len(lit), 3)).astype(np.float32)
                    blocked = np.zeros(len(lit), bool)
                    for k in range(len(self.objs)):
                        if self.objs[k][4]["glow"] >= 0.99:
                            continue
                        tt = self._hit(Po, Ld, k)
                        blocked |= np.isfinite(tt)
                    sh[lit[blocked]] = 0.0
            up = np.clip(Nn[:, 1] * 0.5 + 0.5, 0, 1)[:, None]
            amb = self.ambient * (self.sky_bot * 0.55 + (self.sky_top * 0.9 - self.sky_bot * 0.55) * up + 0.25)
            diff = (ndl * sh)[:, None] * self.sun_col
            Vv = -D[idx]
            Hh = _norm(L + Vv)
            sp = (np.clip(np.einsum("ij,ij->i", Nn, Hh), 0, 1) ** gloss) * spec * sh
            rim = (1 - np.clip(np.einsum("ij,ij->i", Nn, Vv), 0, 1)) ** 3 * self.rim
            shade = base * (amb * ao[:, None] + diff * 0.85) + sp[:, None] * self.sun_col + rim[:, None] * self.sky_top * 0.6
            shade = shade * (1 - glow[:, None]) + base * glow[:, None] * 1.25
            if self.fog > 0:
                fk = 1 - np.exp(-self.fog * T[idx])
                shade = shade + (self.fog_col - shade) * fk[:, None]
            col[idx] = shade
        img = np.clip(col * self.exposure, 0, 1).reshape(rh, rw, 3)
        img = 1 - np.exp(-img * 1.6) if self.exposure > 1.2 else img
        if self.outline > 0:
            idg = ID.reshape(rh, rw)
            dep = np.where(np.isfinite(T), T, 1e4).reshape(rh, rw)
            e = np.zeros((rh, rw), bool)
            e[:, 1:] |= idg[:, 1:] != idg[:, :-1]
            e[1:, :] |= idg[1:, :] != idg[:-1, :]
            e[:, 1:] |= np.abs(dep[:, 1:] - dep[:, :-1]) > 0.08 * dep[:, 1:]
            e &= idg != -1
            img[e] *= (1 - self.outline)
        out = Image.fromarray((img * 255).astype(np.uint8), "RGB")
        if dof > 0:
            if focus is None:
                fz = float(np.median(T[np.isfinite(T)])) if np.isfinite(T).any() else 5.0
            elif isinstance(focus, (int, float)):
                fz = float(focus)
            else:
                pr = self.project(focus)
                fz = pr[3] if pr else 5.0
            dep = np.where(np.isfinite(T), T, 1e4).reshape(rh, rw)
            coc = np.clip(np.abs(dep - fz) / max(fz, 1e-3) * float(dof) * 1.4, 0, 1)
            b1 = out.filter(ImageFilter.GaussianBlur(max(1.0, rw / 360 * 2.5)))
            b2 = out.filter(ImageFilter.GaussianBlur(max(2.0, rw / 360 * 7)))
            a0 = np.asarray(out, np.float32)
            k1 = np.clip(coc * 2, 0, 1)[..., None]
            k2 = np.clip(coc * 2 - 1, 0, 1)[..., None]
            mixd = a0 * (1 - k1) + np.asarray(b1, np.float32) * k1
            mixd = mixd * (1 - k2) + np.asarray(b2, np.float32) * k2
            out = Image.fromarray(np.clip(mixd, 0, 255).astype(np.uint8), "RGB")
        self.depth = np.where(np.isfinite(T), T, np.inf).reshape(rh, rw)
        big = out.resize((c.img.width, c.img.height), Image.BICUBIC)
        c.img.paste(big, (0, 0))
        return self
