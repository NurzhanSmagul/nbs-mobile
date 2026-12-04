"""Software renderer: painter's algorithm with OpenCV polygon fills, supersampling, toon lighting,
ID-buffer outlines, textured infinite floor, sky with sun/clouds/stars, planar shadows, sprites, bloom, vignette."""
import math
import numpy as np
import cv2

from .math3d import normalize
from .scene import Obj, Sprite

_SHIFT = 4
_FS = float(1 << _SHIFT)


class Renderer:
    def __init__(self, W=1080, H=1920, ssaa=2):
        assert ssaa in (1, 2), 'ssaa must be 1 or 2'
        self.W, self.H, self.ss = W, H, ssaa
        self._vig = None
        self._vig_key = None
        self._sky_cache = {}
        self._cloud_pano = {}
        self._soft = {}
        self.stats = {}

    # ------------------------------------------------------------------ camera projection
    def _cam(self, cam):
        r, u, f = cam.basis()
        fy = (self.H / 2) / math.tan(math.radians(cam.fov) / 2)
        return r, u, f, fy

    def project(self, cam, pts):
        """World points (n,3) -> (screen xy at output resolution (n,2), depth (n,), in_front mask)."""
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
        r, u, f, fy = self._cam(cam)
        d = pts - cam.pos
        x, y, z = d @ r, d @ u, d @ f
        zz = np.maximum(z, 1e-6)
        sx = self.W / 2 + x * fy / zz
        sy = self.H / 2 - y * fy / zz
        return np.stack([sx, sy], 1), z, z > cam.near

    # ------------------------------------------------------------------ sky
    def _cloud_tex(self, sky):
        key = (sky.seed, sky.clouds, tuple(sky.cloud_color), sky.stars)
        if key in self._cloud_pano:
            return self._cloud_pano[key]
        from .textures import tile_noise
        n = 512
        a = tile_noise(n, 40, sky.seed + 11, 5)
        b = tile_noise(n, 10, sky.seed + 13, 3)
        c = a * 0.7 + b * 0.3
        thr = 0.78 - 0.3 * sky.clouds
        alpha = np.clip((c - thr) / 0.05, 0, 1) * (sky.clouds > 0)
        # darker cloud bottoms (row index grows with elevation in the panorama)
        grad = np.clip((c - thr) / 0.18, 0, 1)
        shade = np.clip(0.8 + 0.25 * grad, 0.75, 1.05)
        stars = None
        if sky.stars > 0:
            rng = np.random.default_rng(sky.seed + 5)
            stars = (rng.random((n, n)) < 0.0018 * sky.stars).astype(np.float32)
            stars = cv2.GaussianBlur(stars, (3, 3), 0.6) * 3
        self._cloud_pano[key] = (alpha.astype(np.float32), shade.astype(np.float32), stars)
        return self._cloud_pano[key]

    def _sky(self, scene, cam, w, h):
        """sky image (h, w, 3) float32 0..1 at a given (small) resolution"""
        sky = scene.sky
        r, u, f, fy = self._cam(cam)
        r, u, f = r.astype(np.float32), u.astype(np.float32), f.astype(np.float32)
        k = w / self.W
        ys = (np.arange(h, dtype=np.float32) + 0.5) / k
        xs = (np.arange(w, dtype=np.float32) + 0.5) / k
        X = ((xs - self.W / 2) / fy).astype(np.float32)
        Y = ((self.H / 2 - ys) / fy).astype(np.float32)
        # ray directions
        dx = f[0] + X[None, :] * r[0] + Y[:, None] * u[0]
        dy = f[1] + X[None, :] * r[1] + Y[:, None] * u[1]
        dz = f[2] + X[None, :] * r[2] + Y[:, None] * u[2]
        inv = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz)
        dx, dy, dz = dx * inv, dy * inv, dz * inv
        el = np.arcsin(np.clip(dy, -1, 1))
        top = np.asarray(sky.top, np.float32) / 255
        hor = np.asarray(sky.horizon, np.float32) / 255
        bel = np.asarray(sky.below, np.float32) / 255
        t = np.clip(el / 0.75, 0, 1) ** 0.7
        img = hor[None, None, :] * (1 - t[..., None]) + top[None, None, :] * t[..., None]
        below = el < 0
        tb = np.clip(-el / 0.25, 0, 1)[..., None]
        img = np.where(below[..., None], hor * (1 - tb) + bel * tb, img)
        if sky.clouds > 0 or sky.stars > 0:
            alpha, shade, stars = self._cloud_tex(sky)
            n = alpha.shape[0]
            az = np.arctan2(dx, dz)
            u_ = ((az / (2 * np.pi)) % 1.0) * n * 2
            v_ = np.clip(el / 0.55, 0, 1) * n * 0.999
            mu = (u_ % n).astype(np.float32)
            mv = (v_ % n).astype(np.float32)
            if sky.clouds > 0:
                a = cv2.remap(alpha, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
                s = cv2.remap(shade, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
                fade = np.clip(el / 0.05, 0, 1) * np.clip(1 - el / 0.6, 0.0, 1)
                a = a * fade
                cc = np.asarray(sky.cloud_color, np.float32) / 255
                img = img * (1 - a[..., None]) + (cc[None, None, :] * s[..., None]) * a[..., None]
            if stars is not None:
                st = cv2.remap(stars, mu, mv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
                st = st * np.clip(el / 0.1, 0, 1)
                img = img + st[..., None]
        if sky.sun:
            L = scene.light.dir
            cosang = dx * L[0] + dy * L[1] + dz * L[2]
            sc = np.asarray(sky.sun_color, np.float32) / 255
            glow = np.clip(cosang, 0, 1) ** 60 * 0.6 + np.clip(cosang, 0, 1) ** 8 * 0.18
            disc = np.clip((cosang - 0.9993) / 0.0003, 0, 1)
            img = img + (glow + disc * 1.2)[..., None] * sc[None, None, :]
        return np.clip(img, 0, 1.2).astype(np.float32)

    # ------------------------------------------------------------------ floor
    def _floor(self, scene, cam, light_mul, fogc, fog):
        """Quarter-res floor maps: (U, V, mip blend, fog, valid, lit texture, blurred texture) or None."""
        W, H = self.W, self.H
        g = scene.ground
        r, u, f, fy = self._cam(cam)
        r, u, f = r.astype(np.float32), u.astype(np.float32), f.astype(np.float32)
        hgt = np.float32(cam.pos[1] - g.y)
        if hgt <= 0.001:
            return None
        w, h = W // 4, H // 4
        k = w / W
        ys = (np.arange(h, dtype=np.float32) + 0.5) / k
        xs = (np.arange(w, dtype=np.float32) + 0.5) / k
        X = ((xs - W / 2) / fy).astype(np.float32)
        Y = ((H / 2 - ys) / fy).astype(np.float32)
        dy = f[1] + X[None, :] * r[1] + Y[:, None] * u[1]
        valid = dy < -1e-4
        if not valid.any():
            return None
        dx = f[0] + X[None, :] * r[0] + Y[:, None] * u[0]
        dz = f[2] + X[None, :] * r[2] + Y[:, None] * u[2]
        t = hgt / np.maximum(-dy, 1e-4)
        t = np.minimum(t, 5000.0)
        tex = g.texture
        th, tw = tex.shape[:2]
        U = ((np.float32(cam.pos[0] + g.scroll[0]) + t * dx) * np.float32(tw / g.tile)).astype(np.float32)
        V = ((np.float32(cam.pos[2] + g.scroll[1]) + t * dz) * np.float32(th / g.tile)).astype(np.float32)
        dist = t * np.sqrt(dx * dx + dy * dy + dz * dz)
        pxm = dist / fy * (tw / g.tile)
        bl = np.clip((pxm - 0.7) / 1.6, 0, 1).astype(np.float32)
        if fogc is not None:
            ft = np.clip((dist - fog.start) / max(1e-3, fog.end - fog.start), 0, 1) * fog.strength
        else:
            ft = np.clip((dist - 250) / 400, 0, 1)
        ft = np.where(valid, ft, 1.0).astype(np.float32)
        wv = valid.astype(np.float32)
        U[~valid] = 0
        V[~valid] = 0
        U = np.mod(U, tw * 64).astype(np.float32)
        V = np.mod(V, th * 64).astype(np.float32)
        key = (id(tex), tuple(np.round(light_mul, 3)))
        if key not in self._soft:
            lit = np.clip(tex.astype(np.float32) * light_mul[None, None, :], 0, 255).astype(np.uint8)
            blur = cv2.GaussianBlur(lit, (0, 0), 5)
            if len(self._soft) > 40:
                self._soft.clear()
            self._soft[key] = (lit, blur)
        t0, t1 = self._soft[key]
        return U, V, bl, ft, wv, t0, t1

    def _const(self, col):
        key = ('const', tuple(int(c) for c in col))
        if key not in self._soft:
            self._soft[key] = np.full((self.H, self.W, 3), np.asarray(col, np.uint8), np.uint8)
        return self._soft[key]

    # ------------------------------------------------------------------ main render
    def render(self, scene, cam):
        W, H, ss = self.W, self.H, self.ss
        w2, h2 = W * ss, H * ss
        r, u, f, fy = self._cam(cam)
        light = scene.light
        fog = scene.fog
        fogc = None
        if fog is not None:
            fogc = np.asarray(fog.color if fog.color is not None else scene.sky.horizon, np.float32) / 255

        # ---------- background (sky + floor) at output res
        qw, qh = W // 4, H // 4
        skykey = (tuple(np.round(f, 4)), tuple(np.round(u, 4)), cam.fov, id(scene.sky), tuple(np.round(light.dir, 3)))
        sky_q = self._sky_cache.get(skykey)
        if sky_q is None:
            sky_q = self._sky(scene, cam, qw, qh)
            if len(self._sky_cache) > 6:
                self._sky_cache.clear()
            self._sky_cache[skykey] = sky_q
        floor_y = None
        vm = None
        res = None
        if scene.ground is not None:
            g = scene.ground
            floor_y = g.y
            L = light.dir
            amb = light.ambient * (light.sky * 0.6 + 0.4)
            dif = max(0.0, L[1]) * light.strength
            light_mul = (amb + light.color * dif) * scene.exposure
            res = self._floor(scene, cam, light_mul, fogc, fog)
        if res is None:
            bg = cv2.resize(np.clip(sky_q * 255, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)
        else:
            U, V, bl, ft, wv, t0, t1 = res
            far = cv2.remap(t1, U, V, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32) / 255
            fc = np.asarray(fogc if fogc is not None else np.asarray(scene.sky.horizon) / 255.0, np.float32)
            a_near = (1 - bl) * (1 - ft) * wv                       # weight of the sharp full-res texture
            rest = far * (bl * (1 - ft) * wv)[..., None] + fc[None, None, :] * (ft * wv)[..., None] + sky_q * (1 - wv)[..., None]
            Xq = rest / np.maximum(1 - a_near, 1e-4)[..., None]
            Uf = cv2.resize(U, (W, H), interpolation=cv2.INTER_LINEAR)
            Vf = cv2.resize(V, (W, H), interpolation=cv2.INTER_LINEAR)
            near = cv2.remap(t0, Uf, Vf, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
            Xf = cv2.resize(np.clip(Xq * 255, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR)
            af = cv2.resize(a_near.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
            bg = cv2.blendLinear(near, Xf, af, 1.0 - af)
            vm = cv2.resize(wv, (W, H), interpolation=cv2.INTER_LINEAR)

        # ---------- gather geometry
        objs = [o for o in scene.objects if o.visible and o.mesh is not None and len(o.mesh.F)]
        Vs, Fs, Cs, Es, IDs, DBL, BIAS, UNL = [], [], [], [], [], [], [], []
        shadow_floor = []
        shadow_plane = []
        outline_lut = [False]
        voff = 0
        nid = 0
        for oi, o in enumerate(objs):
            m = o.mesh
            # bounding-sphere culling
            sc = o.scale if isinstance(o.scale, (int, float)) else max(abs(np.asarray(o.scale, np.float64)))
            cen = (m.center * (o.scale if isinstance(o.scale, (int, float)) else np.asarray(o.scale))) @ o.rot.T + o.pos
            rad = m.radius * sc * (1.6 if o.verts is not None else 1.0) + 0.01
            dcen = cen - cam.pos
            zc = dcen @ f
            if zc < -rad:
                continue
            if zc > rad:
                xc, yc = dcen @ r, dcen @ u
                lim_y = (H / 2) / fy * zc + rad * 1.2
                lim_x = (W / 2) / fy * zc + rad * 1.2
                if abs(xc) > lim_x or abs(yc) > lim_y:
                    if o.shadow:
                        pass
                    else:
                        continue
                    inview = False
                else:
                    inview = True
            else:
                inview = True
            Vw = o.world_verts()
            if o.shadow:
                pts = o.shadow_pts if o.shadow_pts is not None else Vw
                if len(pts) > 96:
                    pts = pts[:: max(1, len(pts) // 96)]
                if o.shadow_plane is None:
                    if floor_y is not None:
                        shadow_floor.append(pts)
                else:
                    shadow_plane.append((pts, o.shadow_plane))
            if not inview:
                continue
            nid += 1
            base_id = nid * 16
            if base_id + 15 >= 65535:
                base_id = 65520
            Vs.append(Vw)
            Fs.append(m.F + voff)
            voff += len(Vw)
            C = m.C
            if o.tint is not None:
                t = np.asarray(o.tint, np.float32)
                if t.max() > 1.0:
                    t = t / 255.0
                C = np.clip(C * t[None, :], 0, 1)
            Cs.append(C)
            E = m.E if not o.emissive else np.ones(len(m.F), bool)
            Es.append(E)
            if o.outline:
                gid = base_id + (np.asarray(o.groups, np.int32) % 16 if o.groups is not None else np.zeros(len(m.F), np.int32))
            else:
                gid = np.zeros(len(m.F), np.int32)
            IDs.append(gid.astype(np.int32))
            DBL.append(np.full(len(m.F), o.double, bool))
            BIAS.append(m.B + np.float32(o.bias))
            UNL.append(np.full(len(m.F), o.unlit, bool))
            while len(outline_lut) <= base_id + 16:
                outline_lut.extend([False] * 16)
            for k in range(16):
                outline_lut[base_id + k] = bool(o.outline)

        # ---------- floor shadows (onto the background at output res)
        if shadow_floor and scene.shadow_strength > 0:
            L = light.dir
            if L[1] > 0.05:
                mask = np.zeros((H, W), np.uint8)
                any_ = False
                for pts in shadow_floor:
                    hgt = pts[:, 1] - floor_y
                    P = pts - L[None, :] * (np.maximum(hgt, 0) / L[1])[:, None]
                    P[:, 1] = floor_y
                    xy, z, ok = self.project(cam, P)
                    if ok.sum() < 3:
                        continue
                    xy = xy[ok]
                    if np.all(xy[:, 0] < -50) or np.all(xy[:, 0] > W + 50) or np.all(xy[:, 1] < -50) or np.all(xy[:, 1] > H + 50):
                        continue
                    hull = cv2.convexHull(np.round(xy * 16).astype(np.int32))
                    # fade shadows of objects high above the floor
                    hmin = max(0.0, float(hgt.min()))
                    val = int(255 * max(0.0, 1 - hmin / 12.0))
                    if val > 8:
                        cv2.fillConvexPoly(mask, hull, val, cv2.LINE_AA, 4)
                        any_ = True
                if any_:
                    bs = max(1, int(3 * scene.shadow_blur * W / 1080)) * 2 + 1
                    m = cv2.GaussianBlur(mask, (bs, bs), 0).astype(np.float32) * (scene.shadow_strength / 255.0)
                    if vm is not None:
                        m = m * vm
                    dark = cv2.multiply(bg, self._const((70, 74, 105)), scale=1 / 255.0)
                    bg = cv2.blendLinear(bg, dark, 1.0 - m, m)

        img = cv2.resize(bg, (w2, h2), interpolation=cv2.INTER_LINEAR) if ss > 1 else bg.copy()
        idb = np.zeros((H, W), np.uint16)

        items = []    # translucent things sorted with triangles: (depth, kind, payload)
        # plane shadows -> translucent polygons
        if shadow_plane and scene.shadow_strength > 0:
            L = light.dir
            for pts, (Q, N) in shadow_plane:
                Q = np.asarray(Q, np.float64)
                N = normalize(np.asarray(N, np.float64))
                ln = float(L @ N)
                if ln < 0.05:
                    continue
                dist = (pts - Q) @ N
                P = pts - L[None, :] * (np.maximum(dist, 0) / ln)[:, None]
                P = P + N * 0.01
                xy, z, ok = self.project(cam, P)
                if ok.sum() < 3:
                    continue
                hull = cv2.convexHull(np.round(xy[ok] * ss * _FS).astype(np.int32))
                dQ = float((Q - cam.pos) @ f)
                hmin = max(0.0, float(dist.min()))
                a = scene.shadow_strength * max(0.0, 1 - hmin / 8.0)
                if a > 0.02:
                    items.append((float(np.median(z[ok])) - 0.05, 'shadow', (hull, a)))
        for sp in scene.sprites:
            xy, z, ok = self.project(cam, sp.pos[None, :])
            if not ok[0]:
                continue
            rad = sp.radius * fy / max(z[0], 1e-3)
            if rad < 0.5:
                continue
            items.append((float(z[0]), 'sprite', (xy[0] * ss, rad * ss, sp)))

        ntri = 0
        if Vs:
            V = np.concatenate(Vs)
            F = np.concatenate(Fs)
            C = np.concatenate(Cs)
            E = np.concatenate(Es)
            ID = np.concatenate(IDs)
            DB = np.concatenate(DBL)
            BI = np.concatenate(BIAS)
            UL = np.concatenate(UNL)
            v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
            N = np.cross(v1 - v0, v2 - v0)
            nl = np.linalg.norm(N, axis=1)
            good = nl > 1e-12
            N = N / np.maximum(nl, 1e-12)[:, None]
            cen = (v0 + v1 + v2) / 3
            tocam = cam.pos[None, :] - cen
            facing = np.einsum('ij,ij->i', N, tocam) > 0
            keep = good & (facing | DB)
            N = np.where((~facing & DB)[:, None], -N, N)
            # camera space
            d = V - cam.pos
            Xv, Yv, Zv = d @ r, d @ u, d @ f
            z3 = np.stack([Zv[F[:, 0]], Zv[F[:, 1]], Zv[F[:, 2]]], 1)
            near = cam.near
            allbehind = (z3 < near).all(1)
            keep &= ~allbehind
            some = (z3 < near).any(1) & keep
            Zs = np.maximum(Zv, near)
            sx = W / 2 + Xv * fy / Zs
            sy = H / 2 - Yv * fy / Zs
            x3 = np.stack([sx[F[:, 0]], sx[F[:, 1]], sx[F[:, 2]]], 1)
            y3 = np.stack([sy[F[:, 0]], sy[F[:, 1]], sy[F[:, 2]]], 1)
            off = ((x3 < 0).all(1) | (x3 > W).all(1) | (y3 < 0).all(1) | (y3 > H).all(1)) & ~some
            keep &= ~off
            idx = np.where(keep)[0]
            # ---------- lighting
            Nk = N[idx]
            Ck = C[idx]
            L = light.dir
            ndl = Nk @ L
            if light.toon:
                dd = np.clip(ndl, 0, 1)
                band = np.clip((dd - 0.02) / 0.3, 0, 1) * 0.5 + np.clip((dd - 0.4) / 0.3, 0, 1) * 0.5
                tn = band * 0.55 + dd * 0.45
            else:
                tn = np.clip(ndl, 0, 1)
            hy = (Nk[:, 1] * 0.5 + 0.5)[:, None]
            amb = light.ambient * (light.sky[None, :] * hy + light.ground[None, :] * (1 - hy))
            vd = normalize(tocam[idx])
            rim = (1 - np.abs(np.einsum('ij,ij->i', Nk, vd))) ** 3 * light.rim
            col = Ck * (amb + light.color[None, :] * (tn * light.strength)[:, None]) + rim[:, None] * light.rim_color[None, :] * 0.6
            em = E[idx] | UL[idx]
            col = np.where(em[:, None], Ck, col)
            zf = z3[idx].mean(1)
            if fogc is not None:
                ft = (np.clip((zf - fog.start) / max(1e-3, fog.end - fog.start), 0, 1) * fog.strength)[:, None]
                col = col * (1 - ft) + fogc[None, :] * ft
            col8 = np.clip(col * 255 * scene.exposure, 0, 255).astype(np.uint8)
            depth = zf + BI[idx]
            # ---------- clip triangles crossing the near plane (few)
            tri_pts = np.stack([x3[idx], y3[idx]], 2) * ss * _FS  # (k,3,2)
            somek = some[idx]
            extra_pts, extra_col, extra_id, extra_depth = [], [], [], []
            if somek.any():
                for j in np.where(somek)[0]:
                    fi = idx[j]
                    poly = []
                    vids = F[fi]
                    for a in range(3):
                        pa, pb = vids[a], vids[(a + 1) % 3]
                        za, zb = Zv[pa], Zv[pb]
                        if za >= near:
                            poly.append((Xv[pa], Yv[pa], za))
                        if (za >= near) != (zb >= near):
                            tt = (near - za) / (zb - za)
                            poly.append((Xv[pa] + (Xv[pb] - Xv[pa]) * tt, Yv[pa] + (Yv[pb] - Yv[pa]) * tt, near))
                    if len(poly) >= 3:
                        P = np.array(poly)
                        pxy = np.stack([W / 2 + P[:, 0] * fy / P[:, 2], H / 2 - P[:, 1] * fy / P[:, 2]], 1) * ss * _FS
                        extra_pts.append(pxy)
                        extra_col.append(col8[j])
                        extra_id.append(ID[fi])
                        extra_depth.append(depth[j])
                keepj = ~somek
                tri_pts = tri_pts[keepj]
                col8 = col8[keepj]
                depth = depth[keepj]
                ids = ID[idx][keepj]
            else:
                ids = ID[idx]
            tri_pts = np.clip(tri_pts, -60000 * _FS, 60000 * _FS).astype(np.int32)
            ntri = len(tri_pts)
            all_depth = np.concatenate([depth, np.array(extra_depth, np.float64), np.array([it[0] for it in items], np.float64)])
            order = np.argsort(-all_depth, kind='stable')
            tl = list(tri_pts)
            cl = col8.tolist()
            il = ids.tolist()
            ne = len(extra_pts)
            id_shift = _SHIFT + (1 if ss == 2 else 0)
            fill = cv2.fillConvexPoly
            for oi in order:
                if oi < ntri:
                    fill(img, tl[oi], cl[oi], cv2.LINE_8, _SHIFT)
                    fill(idb, tl[oi], il[oi], cv2.LINE_8, id_shift)
                elif oi < ntri + ne:
                    k = oi - ntri
                    p = np.round(extra_pts[k]).astype(np.int32)
                    fill(img, p, extra_col[k].tolist(), cv2.LINE_8, _SHIFT)
                    fill(idb, p, int(extra_id[k]), cv2.LINE_8, id_shift)
                else:
                    self._draw_item(img, items[oi - ntri - ne])
            self.stats = {'tris': ntri + ne, 'objs': len(objs)}
        else:
            for it in sorted(items, key=lambda it: -it[0]):
                self._draw_item(img, it)
            self.stats = {'tris': 0, 'objs': 0}

        # ---------- resolve
        out = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA) if ss > 1 else img
        out = self._post(scene, out, idb, np.array(outline_lut, bool))
        return out

    # ------------------------------------------------------------------ translucent items
    def _soft_disc(self, n):
        key = ('disc', n)
        if key not in self._soft:
            yy, xx = np.mgrid[0:n, 0:n]
            d = np.sqrt((xx - n / 2 + 0.5) ** 2 + (yy - n / 2 + 0.5) ** 2) / (n / 2)
            self._soft[key] = (np.clip(1 - d, 0, 1) ** 1.5).astype(np.float32)
        return self._soft[key]

    def _draw_item(self, img, it):
        _, kind, p = it
        H2, W2 = img.shape[:2]
        if kind == 'shadow':
            hull, a = p
            x, y, w, h = cv2.boundingRect(hull >> _SHIFT) if hull.size else (0, 0, 0, 0)
            pad = 6
            x0, y0 = max(0, x - pad), max(0, y - pad)
            x1, y1 = min(W2, x + w + pad), min(H2, y + h + pad)
            if x1 <= x0 or y1 <= y0:
                return
            m = np.zeros((y1 - y0, x1 - x0), np.uint8)
            hh = hull.copy()
            hh[..., 0] -= x0 << _SHIFT
            hh[..., 1] -= y0 << _SHIFT
            cv2.fillConvexPoly(m, hh, 255, cv2.LINE_AA, _SHIFT)
            m = cv2.GaussianBlur(m, (7, 7), 0).astype(np.float32) / 255 * a
            roi = img[y0:y1, x0:x1].astype(np.float32)
            img[y0:y1, x0:x1] = (roi * (1 - m[..., None]) + np.array([30, 34, 60], np.float32) * m[..., None] * 0.4).astype(np.uint8)
        elif kind == 'sprite':
            c, rad, sp = p
            R = int(max(1, rad))
            x0, y0 = int(c[0]) - R, int(c[1]) - R
            x1, y1 = x0 + 2 * R, y0 + 2 * R
            cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(W2, x1), min(H2, y1)
            if cx1 <= cx0 or cy1 <= cy0:
                return
            n = 2 * R
            if sp.kind == 'disc':
                m = np.zeros((n, n), np.float32)
                cv2.circle(m, (R, R), R, 1.0, -1, cv2.LINE_AA)
            else:
                base = self._soft_disc(64)
                m = cv2.resize(base, (n, n), interpolation=cv2.INTER_LINEAR)
            m = m[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] * float(sp.alpha)
            col = np.asarray(sp.color, np.float32)
            roi = img[cy0:cy1, cx0:cx1].astype(np.float32)
            if sp.kind == 'glow':
                roi = roi + col[None, None, :] * m[..., None]
            else:
                roi = roi * (1 - m[..., None]) + col[None, None, :] * m[..., None]
            img[cy0:cy1, cx0:cx1] = np.clip(roi, 0, 255).astype(np.uint8)

    # ------------------------------------------------------------------ post
    def _post(self, scene, out, idb, lut):
        W, H = self.W, self.H
        if scene.outline_px > 0:
            e = np.zeros((H, W), np.uint8)
            dh = idb[:, 1:] != idb[:, :-1]
            e[:, 1:][dh] = 255
            e[:, :-1][dh] = 255
            dv = idb[1:, :] != idb[:-1, :]
            e[1:, :][dv] = 255
            e[:-1, :][dv] = 255
            px = scene.outline_px * W / 1080
            if px > 2.2:
                k = int(round(px - 1))
                e = cv2.dilate(e, np.ones((k, k), np.uint8))
            m = cv2.GaussianBlur(e, (3, 3), 0.7).astype(np.float32) * (0.92 / 255.0)
            out = cv2.blendLinear(out, self._const(scene.outline_color), 1.0 - m, m)
        if scene.bloom > 0:
            sm = cv2.resize(out, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
            lum = sm.max(2).astype(np.float32)
            br = (np.clip((lum - 215) / 40, 0, 1)[..., None] * sm * scene.bloom).astype(np.uint8)
            br = cv2.GaussianBlur(br, (0, 0), 6)
            out = cv2.add(out, cv2.resize(br, (W, H), interpolation=cv2.INTER_LINEAR))
        if scene.vignette > 0:
            key = (W, H, scene.vignette)
            if self._vig_key != key:
                yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
                d = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 1.414
                v = (1 - scene.vignette * np.clip(d, 0, 1) ** 2.4)
                self._vig = np.repeat((v * 255).astype(np.uint8)[..., None], 3, 2)
                self._vig_key = key
            out = cv2.multiply(out, self._vig, scale=1 / 255.0)
        return out
