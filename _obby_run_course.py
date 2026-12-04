"""Obby Run course: seeded procedural obstacle course made of modules laid along +Z, one lane per runner
(so runners never overlap). Everything here is plain dicts/lists/numpy (picklable for the render workers).

Module kinds: start, pad (cp = checkpoint pad), gap, stones, ferry (platform moving along the course), elevator
(up-down lift), spinner (rotating bar to jump over), beams, tiles (blink then drop), drop (falling slabs),
trampoline, conveyor, stairs, ladder, zigzag (staggered wall-hop ledges), killbricks, final, finish."""
import math
import numpy as np

from nbs3d.mesh import Mesh, merge, cylinder

LW = 0.85          # lane width (one runner per lane)
TH = 0.55          # pad thickness
G = 16.0           # gravity of the game (snappy jumps)

SLOW = ('beams', 'ferry', 'elevator', 'conveyor', 'ladder', 'zigzag')
UP_KINDS = ('ladder', 'stairs', 'zigzag', 'elevator', 'trampoline', 'stones', 'drop')
EST = {'gap': 0.8, 'stones': 2.4, 'ferry': 3.4, 'elevator': 3.2, 'spinner': 1.9, 'beams': 3.5, 'tiles': 1.5,
       'drop': 2.2, 'trampoline': 2.1, 'conveyor': 3.4, 'stairs': 2.0, 'ladder': 2.6, 'zigzag': 3.0, 'killbricks': 2.1}


# ---------------------------------------------------------------------- moving parts (pure functions of time)
def ferry_z(m, t):
    """centre z of the ferry platform at time t"""
    zA, zB, dA, dB, tr = m['zA'], m['zB'], m['dA'], m['dB'], m['tr']
    P = dA + dB + 2 * tr
    u = (t + m['ph']) % P
    if u < dA:
        return zA
    u -= dA
    if u < tr:
        k = u / tr
        return zA + (zB - zA) * (k * k * (3 - 2 * k))
    u -= tr
    if u < dB:
        return zB
    u -= dB
    k = u / tr
    return zB + (zA - zB) * (k * k * (3 - 2 * k))


def ferry_windows(m, t0, t1, end='A'):
    """dwell windows [a, b] at end A or B overlapping [t0, t1]"""
    dA, dB, tr = m['dA'], m['dB'], m['tr']
    P = dA + dB + 2 * tr
    off = 0.0 if end == 'A' else dA + tr
    dur = dA if end == 'A' else dB
    k0 = int(math.floor((t0 + m['ph'] - off) / P)) - 1
    out = []
    for k in range(k0, k0 + 4 + int((t1 - t0) / P)):
        a = k * P + off - m['ph']
        b = a + dur
        if b >= t0 and a <= t1:
            out.append((a, b))
    return out


def lift_y(m, t):
    """top surface height of the elevator platform at time t"""
    y0, y1, d, tr = m['ylo'], m['yhi'], m['dw'], m['tr']
    P = 2 * d + 2 * tr
    u = (t + m['ph']) % P
    if u < d:
        return y0
    u -= d
    if u < tr:
        k = u / tr
        return y0 + (y1 - y0) * (k * k * (3 - 2 * k))
    u -= tr
    if u < d:
        return y1
    u -= d
    k = u / tr
    return y1 + (y0 - y1) * (k * k * (3 - 2 * k))


def lift_windows(m, t0, t1, end='lo'):
    d, tr = m['dw'], m['tr']
    P = 2 * d + 2 * tr
    off = 0.0 if end == 'lo' else d + tr
    k0 = int(math.floor((t0 + m['ph'] - off) / P)) - 1
    out = []
    for k in range(k0, k0 + 4 + int((t1 - t0) / P)):
        a = k * P + off - m['ph']
        if a + d >= t0 and a <= t1:
            out.append((a, a + d))
    return out


def spin_angle(m, t):
    return m['th0'] + m['om'] * t


def bar_dist(m, x, z, t):
    """signed distance of point (x, z) from the spinner bar line + distance from the pivot"""
    th = spin_angle(m, t)
    dx, dz = x - m['px'], z - m['pz']
    return dx * math.cos(th) - dz * math.sin(th), math.hypot(dx, dz)


# ---------------------------------------------------------------------- mesh builders
def _grid(o, U, V, nu, nv):
    i = np.arange(nu + 1, dtype=np.float64)[:, None] / nu
    j = np.arange(nv + 1, dtype=np.float64)[None, :] / nv
    P = o[None, None, :] + U[None, None, :] * i[..., None] + V[None, None, :] * j[..., None]
    idx = np.arange((nu + 1) * (nv + 1)).reshape(nu + 1, nv + 1)
    a, b, c, d = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
    F = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    ci = np.concatenate([np.indices((nu, nv)).reshape(2, -1).T] * 2)
    return P.reshape(-1, 3), F, ci


def slab(x0, y0, z0, x1, y1, z1, top, side, band=None, cell=0.8, band_h=0.09, checker=0.9, under=None, top_em=False):
    """Box with subdivided faces (painter-safe), checker top, emissive neon band around the top edge."""
    Vs, Fs, Cs, Es = [], [], [], []
    off = [0]
    top = np.asarray(top, np.float32) / 255.0
    side = np.asarray(side, np.float32) / 255.0
    bandc = None if band is None else np.asarray(band, np.float32) / 255.0
    underc = side * 0.55 if under is None else np.asarray(under, np.float32) / 255.0

    def add(o, U, V, nu, nv, colf, em):
        P, F, ci = _grid(np.asarray(o, np.float64), np.asarray(U, np.float64), np.asarray(V, np.float64), nu, nv)
        Vs.append(P)
        Fs.append(F + off[0])
        off[0] += len(P)
        C = colf(ci)
        Cs.append(C)
        Es.append(np.full(len(F), em, bool))
    sx, sy, sz = x1 - x0, y1 - y0, z1 - z0
    nx, nz = max(1, int(math.ceil(sx / cell - 1e-6))), max(1, int(math.ceil(sz / cell - 1e-6)))

    def chk(ci):
        k = ((ci[:, 0] + ci[:, 1]) % 2)[:, None].astype(np.float32)
        return top[None, :] * (1 - k) + top[None, :] * checker * k
    add((x0, y1, z0), (0, 0, sz), (sx, 0, 0), nz, nx, chk, top_em)
    add((x0, y0, z0), (sx, 0, 0), (0, 0, sz), max(1, nx // 3), max(1, nz // 3), lambda ci: np.tile(underc, (len(ci), 1)), False)
    bh = band_h if (bandc is not None and sy > band_h * 1.6) else (sy if bandc is not None else 0.0)
    lo_h = sy - bh
    flat = lambda c: (lambda ci: np.tile(c, (len(ci), 1)))
    for (o, U, n_len, V_dir) in (
            ((x1, y0, z0), (0, 0, sz), nz, '+x'), ((x0, y0, z0), (0, 0, sz), nz, '-x'),
            ((x0, y0, z1), (sx, 0, 0), nx, '+z'), ((x0, y0, z0), (sx, 0, 0), nx, '-z')):
        for (h0, h, col, em) in ((0.0, lo_h, side, False), (lo_h, bh, bandc, True)):
            if h <= 1e-6 or col is None:
                continue
            oo = np.asarray(o, np.float64) + np.array([0.0, h0, 0.0])
            Vv = np.array([0.0, h, 0.0])
            Uv = np.asarray(U, np.float64)
            if V_dir in ('+x', '-z'):        # u = up, v = along
                add(oo, Vv, Uv, 1, n_len, flat(col), em)
            else:                            # u = along, v = up
                add(oo, Uv, Vv, n_len, 1, flat(col), em)
    V = np.concatenate(Vs)
    F = np.concatenate(Fs)
    return Mesh(V, F, np.concatenate(Cs), np.concatenate(Es))


def box_plain(x0, y0, z0, x1, y1, z1, col, em=False, cell=0.8):
    return slab(x0, y0, z0, x1, y1, z1, col, tuple(int(c * 0.8) for c in col), None, cell=cell, checker=1.0, top_em=em)


def colored_em(m, em=True):
    m = m.copy()
    m.E[:] = em
    return m


# ---------------------------------------------------------------------- course generation
PALETTES = [
    [(70, 205, 255), (255, 90, 200), (150, 235, 70), (255, 205, 60), (175, 115, 255), (255, 145, 60)],
    [(255, 110, 160), (90, 225, 210), (255, 200, 80), (130, 150, 255), (120, 240, 140), (255, 130, 90)],
    [(110, 180, 255), (255, 170, 60), (200, 120, 255), (90, 230, 160), (255, 95, 120), (240, 240, 120)],
]


def _band_of(c):
    return tuple(int(min(255, x * 0.45 + 150)) for x in c)


def build_course(seed, n, rising, target, attempt=0):
    rng = np.random.default_rng(int(seed) * 7919 + 17 + attempt * 101)
    HW = n * LW / 2 + 0.4
    lanes = [(i - (n - 1) / 2.0) * LW for i in range(n)]
    pal = PALETTES[int(rng.integers(0, len(PALETTES)))]
    Y0 = 3.0 if rising else 6.0
    mods = []
    cur = {'z': 3.0, 'y': Y0}

    def pad_boxes(z0, z1, y, style):
        return [(-HW, y - TH, z0, HW, y, z1, style)]
    mods.append({'kind': 'start', 'z0': -5.5, 'z1': 3.0, 'y0': Y0, 'y1': Y0, 'cp': 0,
                 'boxes': pad_boxes(-5.5, 3.0, Y0, 'start'), 'col': (235, 240, 250)})

    def add_pad(L, cp=None):
        z, y = cur['z'], cur['y']
        mods.append({'kind': 'pad', 'z0': z, 'z1': z + L, 'y0': y, 'y1': y, 'cp': cp,
                     'boxes': pad_boxes(z, z + L, y, 'cp' if cp else 'pad'), 'col': None})
        cur['z'] = z + L

    def U(a, b):
        return float(rng.uniform(a, b))
    est = [1.4]
    kinds_used = {}
    last = 'start'
    n_obst = 0
    since_cp = 0
    cp_count = 0
    pool = ['stones', 'ferry', 'spinner', 'beams', 'tiles', 'drop', 'trampoline', 'conveyor', 'stairs', 'ladder', 'zigzag',
            'killbricks', 'elevator', 'gap']
    weights = {'stones': 1.0, 'ferry': 0.9, 'spinner': 1.1, 'beams': 0.85, 'tiles': 0.9, 'drop': 0.8, 'trampoline': 1.0,
               'conveyor': 0.8, 'stairs': 0.6, 'ladder': 0.8, 'zigzag': 0.8, 'killbricks': 1.0, 'elevator': 0.6, 'gap': 0.45}
    while sum(est) < target - 2.6:
        z, y = cur['z'], cur['y']
        opts = []
        for k in pool:
            if kinds_used.get(k, 0) >= (2 if k == 'gap' else 1):
                continue
            if k == last or (k in SLOW and last in SLOW):
                continue
            if n_obst == 0 and k not in ('stones', 'gap', 'killbricks', 'tiles', 'spinner', 'trampoline'):
                continue
            if rising:
                if last in UP_KINDS and k in UP_KINDS and rng.random() < 0.5:
                    continue
                if last not in UP_KINDS and k not in UP_KINDS:
                    continue
            else:
                if y > 8.6 and k in ('ladder', 'stairs', 'zigzag', 'elevator', 'trampoline'):
                    continue
            opts.append(k)
        if not opts:
            opts = ['gap']
        w = np.array([weights[k] for k in opts])
        k = opts[int(rng.choice(len(opts), p=w / w.sum()))]
        kinds_used[k] = kinds_used.get(k, 0) + 1
        last = k
        m = {'kind': k, 'z0': z, 'y0': y, 'cp': None, 'boxes': [], 'col': pal[n_obst % len(pal)]}
        col = m['col']
        if k == 'gap':
            Gp = U(1.8, 2.5)
            if rising:
                dy = U(0.4, 0.8)
            elif y > 8.0:
                dy = -U(0.9, 1.7)
            elif y < 4.8:
                dy = U(0.3, 0.8)
            else:
                dy = U(-0.6, 0.6)
            m.update(z1=z + Gp, y1=y + dy)
        elif k == 'stones':
            R = int(rng.integers(3, 5))
            d = U(2.1, 2.45)
            rise = U(0.28, 0.4) if rising else 0.0
            rows, lane_st = [], [[None] * R for _ in range(n)]
            for r in range(R):
                rz = z + 1.35 + r * d
                i = 0
                row = []
                while i < n:
                    w_ = int(rng.choice([1, 1, 2, 2, 3]))
                    a, b = i, min(n, i + w_) - 1
                    zc = rz + U(-0.26, 0.26)
                    lz = U(0.95, 1.2)
                    top = y + rise * (r + 1) + (0.0 if rising else U(-0.18, 0.18))
                    x0, x1 = lanes[a] - LW / 2 + 0.07, lanes[b] + LW / 2 - 0.07
                    row.append((x0, x1, zc, lz, top))
                    m['boxes'].append((x0, top - 0.42, zc - lz / 2, x1, top, zc + lz / 2, 'stone'))
                    for li in range(a, b + 1):
                        lane_st[li][r] = (zc, lz, top)
                    i = b + 1
                rows.append(row)
            z1 = z + 1.35 + (R - 1) * d + 1.35
            m.update(z1=z1, y1=y + rise * (R + 1) if rising else y + U(-0.25, 0.25), lane_st=lane_st)
        elif k == 'ferry':
            Gp = U(6.6, 8.2)
            FD = 2.3
            zA, zB = z + FD / 2 + 0.12, z + Gp - FD / 2 - 0.12
            tr = (zB - zA) / U(2.7, 3.4)
            m.update(z1=z + Gp, y1=y, FD=FD, zA=zA, zB=zB, dA=U(0.75, 0.95), dB=0.8, tr=tr, ph=U(0, 8.0))
        elif k == 'elevator':
            LD = 2.2
            H = U(2.0, 2.7)
            tr = H / U(1.5, 1.9)
            zl0 = z + 0.12
            m.update(z1=z + LD + 0.24, y1=y + H, LD=LD, zl0=zl0, ylo=y, yhi=y + H, dw=0.9, tr=tr, ph=U(0, 6.0))
            for sx in (-1, 1):
                for zz in (zl0 - 0.1, zl0 + LD + 0.1):
                    xx = sx * (HW + 0.2)
                    m['boxes'].append((xx - 0.09, y - 1.6, zz - 0.09, xx + 0.09, y + H + 0.9, zz + 0.09, 'rail'))
        elif k == 'spinner':
            PL = U(7.0, 8.2)
            px = 0.0 if n % 2 == 0 else LW / 2
            m.update(z1=z + PL, y1=y, px=px, pz=z + PL / 2, R=math.hypot(HW + 0.15, PL / 2), om=U(1.5, 2.0) * (1 if rng.random() < 0.5 else -1),
                     th0=U(0, 2 * math.pi), bar_y=0.42)
            m['boxes'].append((-HW, y - TH, z, HW, y, z + PL, 'plat'))
        elif k == 'beams':
            BL = U(6.0, 7.4)
            for lx in lanes:
                m['boxes'].append((lx - 0.16, y - 0.3, z, lx + 0.16, y, z + BL, 'beam'))
            m.update(z1=z + BL, y1=y)
        elif k == 'tiles':
            TL = U(6.0, 7.2)
            kt = int(round(TL / 1.05))
            m.update(z1=z + TL, y1=y, kt=kt, tl=TL / kt)
        elif k == 'drop':
            SL, GP = U(1.2, 1.45), U(0.8, 1.0)
            rise = 0.3 if rising else 0.0
            m.update(SL=SL, GP=GP, rise=rise, z1=z + GP + 3 * (SL + GP), y1=y + rise * 4)
        elif k == 'trampoline':
            Gp = U(5.2, 6.4)
            dy = U(1.8, 2.5) if rising else U(1.2, 2.1)
            zt = z + 0.75 + 0.34
            m.update(zt=zt, ty=y + 0.24, z1=zt + 0.34 + Gp, y1=y + dy)
            for lx in lanes:
                m['boxes'].append((lx - 0.2, y - 0.5, zt - 0.2, lx + 0.2, y + 0.02, zt + 0.2, 'tbase'))
        elif k == 'conveyor':
            BL = U(7.0, 8.4)
            m.update(zb0=z + 1.6, z1=z + 1.6 + BL, y1=y, vb=U(1.7, 2.2))
            m['boxes'].append((-HW, y - 0.45, z + 1.6, HW, y - 0.02, z + 1.6 + BL, 'belt'))
        elif k == 'stairs':
            K = int(rng.integers(3, 5))
            for s in range(K):
                m['boxes'].append((-HW, y - TH, z + s, HW, y + (s + 1) * 0.5, z + s + 1.0, 'step'))
            m.update(z1=z + K, y1=y + K * 0.5, K=K)
        elif k == 'ladder':
            H = U(2.4, 2.9)
            zw = z + 1.2
            UL = 2.2
            m['boxes'].append((-HW, y - TH, z, HW, y, zw, 'plat'))
            m['boxes'].append((-HW, y - TH, zw, HW, y + H, zw + UL, 'wall'))
            m.update(z1=zw + UL, y1=y + H, zw=zw, H=H)
        elif k == 'zigzag':
            K = int(rng.integers(4, 6))
            r_ = U(0.45, 0.56)
            dz = U(1.4, 1.6)
            sg = 1 if rng.random() < 0.5 else -1
            led = []
            for j in range(K):
                zc = z + 0.95 + j * dz
                top = y + (j + 1) * r_
                ox = 0.2 * sg * (1 if j % 2 == 0 else -1)
                led.append((ox, zc, top))
                for lx in lanes:
                    m['boxes'].append((lx + ox - 0.3, top - 0.32, zc - 0.38, lx + ox + 0.3, top, zc + 0.38, 'ledge'))
            m.update(z1=z + 0.95 + (K - 1) * dz + 0.95, y1=y + (K + 1) * r_, led=led)
        elif k == 'killbricks':
            KL = U(7.0, 8.2)
            m['boxes'].append((-HW, y - TH, z, HW, y, z + KL, 'plat'))
            bricks = []
            prev = None
            for li, lx in enumerate(lanes):
                if prev is not None and rng.random() < 0.45:
                    zs = prev
                else:
                    zs = []
                    zz = z + U(1.5, 2.6)
                    while zz < z + KL - 1.6 and len(zs) < 2:
                        zs.append((zz, U(0.55, 0.75)))
                        zz += U(2.6, 3.4)
                bricks.append(zs)
                prev = zs
                for (bz, bl) in zs:
                    m['boxes'].append((lx - LW / 2 + 0.05, y, bz, lx + LW / 2 - 0.05, y + 0.4, bz + bl, 'kill'))
            m.update(z1=z + KL, y1=y, bricks=bricks)
        mods.append(m)
        est.append(EST.get(k, 2.0) + (0.5 if k == 'gap' else 0.0))
        cur['z'], cur['y'] = m['z1'], m['y1']
        n_obst += 1
        since_cp += 1
        need_cp = since_cp >= (2 if rng.random() < 0.5 else 3) and sum(est) < target - 7.0
        if need_cp:
            cp_count += 1
            add_pad(3.4, cp_count)
            since_cp = 0
            est.append(0.75)
        else:
            add_pad(U(2.4, 3.2))
            est.append(0.6)
    # final jump to the finish
    z, y = cur['z'], cur['y']
    add_len = 1.5
    mods[-1]['z1'] += add_len
    mods[-1]['boxes'] = [(b[0], b[1], b[2], b[3], b[4], b[5] + add_len if abs(b[5] - z) < 1e-6 else b[5], b[6]) for b in mods[-1]['boxes']]
    cur['z'] = z + add_len
    z = cur['z']
    tramp = rising or rng.random() < 0.4
    if tramp:
        zt = z + 0.75 + 0.34
        Gp = U(5.4, 6.2)
        yf = y + (U(1.8, 2.4) if rising else U(0.6, 1.2))
        m = {'kind': 'final', 'z0': z, 'y0': y, 'cp': None, 'boxes': [], 'tramp': True, 'zt': zt, 'ty': y + 0.24,
             'z1': zt + 0.34 + Gp, 'y1': yf, 'col': pal[n_obst % len(pal)]}
        for lx in lanes:
            m['boxes'].append((lx - 0.2, y - 0.5, zt - 0.2, lx + 0.2, y + 0.02, zt + 0.2, 'tbase'))
    else:
        Gp = U(4.4, 5.2)
        yf = y - U(0.3, 1.0)
        m = {'kind': 'final', 'z0': z, 'y0': y, 'cp': None, 'boxes': [], 'tramp': False, 'z1': z + Gp, 'y1': yf,
             'col': pal[n_obst % len(pal)]}
    mods.append(m)
    zf0 = m['z1']
    FL = 15.0
    fin = {'kind': 'finish', 'z0': zf0, 'z1': zf0 + FL, 'y0': yf, 'y1': yf, 'cp': None, 'col': None,
           'boxes': [(-HW - 0.6, yf - TH, zf0, HW + 0.6, yf, zf0 + FL, 'finish')], 'zl': zf0 + 2.3, 'pod_z': zf0 + 10.2}
    mods.append(fin)
    # arches (start line, finish line) - posts and beams are occluders too
    arches = []
    for (za, ya, kind) in ((0.0, Y0, 'start'), (fin['zl'], yf, 'finish')):
        w = HW + (0.35 if kind == 'start' else 0.95)
        hh = 6.4 if kind == 'start' else 4.4
        arches.append({'z': za, 'y': ya, 'kind': kind, 'w': w,
                       'boxes': [(-w - 0.22, ya, za - 0.22, -w + 0.22, ya + hh, za + 0.22, 'post'),
                                 (w - 0.22, ya, za - 0.22, w + 0.22, ya + hh, za + 0.22, 'post'),
                                 (-w - 0.22, ya + hh, za - 0.35, w + 0.22, ya + hh + 0.9, za + 0.35, 'arch_' + kind)]})
    cps = [i for i, mm in enumerate(mods) if mm.get('cp')]
    course = {'n': n, 'HW': HW, 'lanes': lanes, 'mods': mods, 'pal': pal, 'Y0': Y0, 'rising': bool(rising),
              'finish_i': len(mods) - 1, 'cps': cps, 'arches': arches, 'z_line': fin['zl'], 'y_fin': yf,
              'est': float(sum(est) + 1.6)}
    # pillars under start / checkpoints / finish (not in the rising-lava format: they would stand in the lava)
    pillars = []
    if not rising:
        for mm in mods:
            if mm['kind'] in ('start', 'finish') or mm.get('cp'):
                zc = (mm['z0'] + mm['z1']) / 2
                for sx in (-1, 1):
                    xx = sx * (HW - 1.1)
                    pillars.append((xx - 0.55, -2.0, zc - 0.55, xx + 0.55, mm['y0'] - TH, zc + 0.55, 'pillar'))
    course['pillars'] = pillars
    allb = []
    for mm in mods:
        allb += [b[:6] for b in mm['boxes']]
    for a in arches:
        allb += [b[:6] for b in a['boxes']]
    allb += [b[:6] for b in pillars]
    for mm in mods:
        if mm.get('cp'):
            zc = (mm['z0'] + mm['z1']) / 2
            for sx in (-1, 1):
                xx = sx * (HW - 0.15)
                allb.append((xx - 0.08, mm['y0'], zc - 0.08, xx + 0.08, mm['y0'] + 2.85, zc + 0.08))
    course['occ'] = np.array(allb, np.float64)
    return course


# ---------------------------------------------------------------------- queries
class Occ:
    """Line of sight / inside tests against the course boxes (all axis aligned)."""
    def __init__(self, boxes):
        b = np.asarray(boxes, np.float64).reshape(-1, 6)
        self.lo, self.hi = b[:, :3], b[:, 3:]

    def inside(self, p, clr=0.45, extra=None):
        p = np.asarray(p, np.float64)
        lo, hi = self.lo, self.hi
        if extra is not None and len(extra):
            e = np.asarray(extra, np.float64).reshape(-1, 6)
            lo, hi = np.concatenate([lo, e[:, :3]]), np.concatenate([hi, e[:, 3:]])
        return bool(np.any(np.all((p > lo - clr) & (p < hi + clr), axis=1)))

    def blocked(self, o, p, margin=0.3, extra=None):
        o = np.asarray(o, np.float64)
        d = np.asarray(p, np.float64) - o
        L = float(np.linalg.norm(d))
        if L < 1e-6:
            return False
        lo, hi = self.lo, self.hi
        if extra is not None and len(extra):
            e = np.asarray(extra, np.float64).reshape(-1, 6)
            lo, hi = np.concatenate([lo, e[:, :3]]), np.concatenate([hi, e[:, 3:]])
        dd = np.where(np.abs(d) < 1e-9, 1e-9, d)
        inv = 1.0 / dd
        t1 = (lo - o) * inv
        t2 = (hi - o) * inv
        tmin = np.max(np.minimum(t1, t2), axis=1)
        tmax = np.min(np.maximum(t1, t2), axis=1)
        hit = (tmax >= np.maximum(tmin, 1e-3)) & (tmin < 1.0 - margin / L)
        return bool(hit.any())

    def sees(self, cam, pts, extra=None):
        b = sum(1 for q in pts if self.blocked(cam, q, extra=extra))
        return b <= (len(pts) - 1) // 2


def dyn_boxes(course, t):
    """moving platforms as boxes at time t (for line of sight + shadows)"""
    out = []
    HW = course['HW']
    for m in course['mods']:
        if m['kind'] == 'ferry':
            zc = ferry_z(m, t)
            out.append((-HW, m['y0'] - 0.4, zc - m['FD'] / 2, HW, m['y0'], zc + m['FD'] / 2))
        elif m['kind'] == 'elevator':
            y = lift_y(m, t)
            out.append((-HW, y - 0.4, m['zl0'], HW, y, m['zl0'] + m['LD']))
    return out


def surface_below(course, x, y, z, t):
    """height of the highest walkable surface under (x, z) not above y + 0.05 (None over the lava)"""
    b = course['occ']
    sel = (b[:, 0] <= x) & (b[:, 3] >= x) & (b[:, 2] <= z) & (b[:, 5] >= z) & (b[:, 4] <= y + 0.05)
    best = float(b[sel, 4].max()) if sel.any() else None
    for (x0, y0, z0, x1, y1, z1) in dyn_boxes(course, t):
        if x0 <= x <= x1 and z0 <= z <= z1 and y1 <= y + 0.05 and (best is None or y1 > best):
            best = y1
    return best
