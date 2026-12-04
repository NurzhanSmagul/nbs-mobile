"""TOWER SMASH 3D - "last flag standing". Every participant (country / name from the comments / colour) owns a tower
of physics blocks with its flag on top. A giant cannon on a turntable in the middle of the field turns, charges and
fires heavy cannonballs at the towers: blocks tumble, dust flies. A tower whose flag falls is OUT. Last flag wins.

Every seed builds a different arena (tower designs, arc layout, sky), a different shot story (direct hits, misses,
damage-only hits, ricochets, double shots) and different cameras.  Physics: local rigid-body solver in
games/_smash_tower_phys.py (the engine BoxWorld leaves blocks floating when their support is blasted away)."""
import math
import os
import numpy as np

from nbs3d.math3d import normalize, rot_y, rot_x, rot_z, damp
from nbs3d.mesh import Mesh, merge, box, cylinder, icosphere, lathe, cone
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Light, Sprite
from nbs3d.game import Game, sfx
from nbs3d.physics import Burst
from nbs3d import props3d

try:
    from ._smash_tower_phys import World, mat_to_quat, quat_to_mat, quat_slerp_lin
except ImportError:                       # imported as a top-level module
    from games._smash_tower_phys import World, mat_to_quat, quat_to_mat, quat_slerp_lin

_DEBUG = bool(os.environ.get('SMASH_TOWER_DEBUG'))
FPS = 30
SUB = 2                      # physics steps per video frame (60 Hz)
DT = 1.0 / (FPS * SUB)
INTRO = 2.4                  # hook + countdown, then the first aim starts
T_CHARGE = 0.65
PIVOT = np.array([0.0, 2.15, 0.0])
MUZZLE = 3.05                # pivot -> muzzle along the barrel
BALL_R = 0.48
POST_H = 2.2
POST_HW = 0.08
CROWN = 0.62
REPLAY_RATE = 1.0 / 3.0
REPLAY_PRE, REPLAY_POST = 0.4, 0.85
WIN_T = 5.2
G = np.array([0.0, -9.81, 0.0])
MATS = ['main', 'alt', 'stone', 'wood', 'crown', 'post', 'ball']
MAT = {m: i for i, m in enumerate(MATS)}


# ---------------------------------------------------------------------- tower designs (local frame: +Z faces the cannon)
def _crown_post(out, top_y, x=0.0, z=0.0):
    out.append(((x, top_y + CROWN / 2, z), (CROWN / 2, CROWN / 2, CROWN / 2), 'crown'))
    out.append(((x, top_y + CROWN + POST_H / 2, z), (POST_HW, POST_H / 2, POST_HW), 'post'))


def _d_sky(rng, small):
    s = float(rng.uniform(0.7, 0.78))
    L = int(rng.integers(4, 6)) if small else int(rng.integers(7, 10))
    out = []
    pl = int(rng.integers(0, 3))
    for lv in range(L):
        y = s / 2 + lv * s
        mat = 'stone' if lv == 0 else ('alt' if lv % 2 else 'main')
        if lv > 0 and lv % 3 == pl and lv < L - 1:
            if (lv // 3) % 2 == 0:
                for z in (-s / 2, s / 2):
                    out.append(((0.0, y, z), (s, s / 2, s / 2), 'wood'))
            else:
                for x in (-s / 2, s / 2):
                    out.append(((x, y, 0.0), (s / 2, s / 2, s), 'wood'))
        else:
            for dx in (-0.5, 0.5):
                for dz in (-0.5, 0.5):
                    out.append(((dx * s, y, dz * s), (s / 2, s / 2, s / 2), mat))
    _crown_post(out, L * s)
    return out, L * s, 2 * s


def _d_pyramid(rng, small):
    out = []
    if small or rng.random() < 0.5:
        s = float(rng.uniform(0.74, 0.82))
        hc = 4 if small else int(rng.integers(5, 7))
        H = [[2, 3, 2], [3, hc, 3], [2, 3, 2]] if not small else [[1, 2, 1], [2, hc, 2], [1, 2, 1]]
        for i in range(3):
            for j in range(3):
                for lv in range(H[i][j]):
                    mat = 'stone' if lv == 0 else ('main' if (i + j + lv) % 2 == 0 else 'alt')
                    out.append((((i - 1) * s, s / 2 + lv * s, (j - 1) * s), (s / 2, s / 2, s / 2), mat))
        _crown_post(out, hc * s)
        return out, hc * s, 3 * s
    s = float(rng.uniform(0.7, 0.76))
    H = [[1, 2, 2, 1], [2, 4, 4, 2], [2, 4, 4, 2], [1, 2, 2, 1]]
    for i in range(4):
        for j in range(4):
            for lv in range(H[i][j]):
                mat = 'stone' if lv == 0 else ('main' if (i + j + lv) % 2 == 0 else 'alt')
                out.append((((i - 1.5) * s, s / 2 + lv * s, (j - 1.5) * s), (s / 2, s / 2, s / 2), mat))
    # wooden cap on the 2x2 centre
    out.append(((0.0, 4 * s + 0.15, 0.0), (s * 0.9, 0.15, s * 0.9), 'wood'))
    _crown_post(out, 4 * s + 0.3)
    return out, 4 * s + 0.3, 4 * s


def _d_castle(rng, small):
    s = float(rng.uniform(0.72, 0.8))
    out = []
    keep = rng.random() < 0.5
    if small:
        cols = [3, 2, 2, 3] if not keep else [2, 3, 3, 2]
    else:
        cols = [4, 5, 5, 4] if keep else [5, 3, 3, 5]
    for ci, hgt in enumerate(cols):
        x = (ci - 1.5) * s
        for zz in (-0.5, 0.5):
            for lv in range(hgt):
                mat = 'stone' if lv == 0 else ('alt' if (ci in (0, 3)) else 'main')
                out.append(((x, s / 2 + lv * s, zz * s), (s / 2, s / 2, s / 2), mat))
    c = 0.36 * s
    if keep:
        for ci in (0, 3):
            out.append((((ci - 1.5) * s, cols[ci] * s + c / 2, 0.5 * s), (c / 2, c / 2, c / 2), 'stone'))
            out.append((((ci - 1.5) * s, cols[ci] * s + c / 2, -0.5 * s), (c / 2, c / 2, c / 2), 'stone'))
        _crown_post(out, cols[1] * s)
        return out, cols[1] * s, 4 * s
    for ci in (1, 2):
        out.append((((ci - 1.5) * s, cols[ci] * s + c / 2, 0.5 * s), (c / 2, c / 2, c / 2), 'stone'))
    out.append(((1.5 * s, cols[3] * s + c / 2, 0.5 * s), (c / 2, c / 2, c / 2), 'stone'))
    out.append(((1.5 * s, cols[3] * s + c / 2, -0.5 * s), (c / 2, c / 2, c / 2), 'stone'))
    _crown_post(out, cols[0] * s, x=-1.5 * s)
    return out, cols[0] * s, 4 * s


def _d_wall(rng, small):
    bl, bh, bd = float(rng.uniform(1.0, 1.15)), 0.55, 0.72
    rows = 5 if small else int(rng.integers(7, 9))
    nb = 3 if small else 4
    out = []
    for r in range(rows):
        y = bh / 2 + r * bh
        mat = 'stone' if r == 0 else ('main' if r % 2 == 0 else 'alt')
        if r % 2 == 0:
            for k in range(nb):
                out.append((((k - (nb - 1) / 2) * bl, y, 0.0), (bl / 2, bh / 2, bd / 2), mat))
        else:
            for k in range(nb - 1):
                out.append((((k - (nb - 2) / 2) * bl, y, 0.0), (bl / 2, bh / 2, bd / 2), mat))
            for sgn in (-1, 1):
                out.append(((sgn * (nb * bl / 2 - bl / 4), y, 0.0), (bl / 4, bh / 2, bd / 2), mat))
    top = rows * bh
    xs = 0.0 if (rows - 1) % 2 == 1 or nb % 2 == 1 else bl / 2
    _crown_post(out, top, x=xs if (rows - 1) % 2 == 0 and nb % 2 == 0 else 0.0)
    return out, top, nb * bl


def _d_arch(rng, small):
    s = float(rng.uniform(0.74, 0.82))
    out = []
    p1 = 2 if small else 3
    for sgn in (-1, 1):
        for zz in (-0.5, 0.5):
            for lv in range(p1):
                out.append(((sgn * 1.5 * s, s / 2 + lv * s, zz * s), (s / 2, s / 2, s / 2), 'stone' if lv == 0 else 'main'))
    y = p1 * s
    for zz in (-0.5, 0.5):
        out.append(((0.0, y + 0.2, zz * s), (2.0 * s, 0.2, s / 2), 'wood'))
    y += 0.4
    if not small:
        for sgn in (-1, 1):
            for zz in (-0.5, 0.5):
                for lv in range(2):
                    out.append(((sgn * 1.1 * s, y + s / 2 + lv * s, zz * s), (s / 2, s / 2, s / 2), 'alt'))
        y += 2 * s
        for zz in (-0.5, 0.5):
            out.append(((0.0, y + 0.2, zz * s), (1.6 * s, 0.2, s / 2), 'wood'))
        y += 0.4
    for zz in (-0.5, 0.5):
        out.append(((0.0, y + s / 2, zz * s), (s / 2, s / 2, s / 2), 'main'))
    y += s
    _crown_post(out, y)
    return out, y, 4 * s


def _d_cabin(rng, small):
    L = float(rng.uniform(2.1, 2.4))
    t = 0.4
    layers = 8 if small else int(rng.integers(12, 15))
    off = L / 2 - t / 2
    out = []
    for k in range(layers):
        y = t / 2 + k * t
        mat = 'wood' if k % 4 in (1, 2) else ('main' if k % 2 == 0 else 'alt')
        if k == 0:
            mat = 'stone'
        if k % 2 == 0:
            for zz in (-off, off):
                out.append(((0.0, y, zz), (L / 2, t / 2, t / 2), mat))
        else:
            for xx in (-off, off):
                out.append(((xx, y, 0.0), (t / 2, t / 2, L / 2), mat))
    top = layers * t
    out.append(((0.0, top + 0.12, 0.0), (L / 2, 0.12, L / 2), 'wood'))
    _crown_post(out, top + 0.24)
    return out, top + 0.24, L


def _d_fortress(rng):
    s = 0.9
    out = []
    H = [[4, 3, 3, 3, 3, 4], [4, 3, 3, 3, 3, 4], [4, 3, 3, 3, 3, 4]]
    for zi in range(3):
        for xi in range(6):
            hgt = H[zi][xi] + (3 if (zi == 1 and xi in (2, 3)) else 0)
            for lv in range(hgt):
                mat = 'stone' if lv == 0 else ('alt' if (xi in (0, 5) or lv >= 3) else 'main')
                out.append((((xi - 2.5) * s, s / 2 + lv * s, (zi - 1) * s), (s / 2, s / 2, s / 2), mat))
    c = 0.4
    for xi in (0, 5):
        for zi in (0, 2):
            out.append((((xi - 2.5) * s, 4 * s + c / 2, (zi - 1) * s), (c / 2, c / 2, c / 2), 'stone'))
    for xi in (1, 4):
        out.append((((xi - 2.5) * s, 3 * s + c / 2, 1 * s), (c / 2, c / 2, c / 2), 'stone'))
    _crown_post(out, 6 * s)
    return out, 6 * s, 6 * s


DESIGNS = {'sky': _d_sky, 'pyramid': _d_pyramid, 'castle': _d_castle, 'wall': _d_wall, 'arch': _d_arch, 'cabin': _d_cabin}


# ---------------------------------------------------------------------- meshes
def _block_mesh(h, color, cell=0.8):
    """Box with faces split into ~cell sized quads (long planks sort correctly with the painter's algorithm)."""
    h = np.asarray(h, np.float64)
    n = [max(1, int(math.ceil(2 * h[k] / cell))) for k in range(3)]
    V, F = [], []

    def face(o, a, b, na, nb):
        base = len(V)
        for j in range(nb + 1):
            for i in range(na + 1):
                V.append(o + a * (i / na) + b * (j / nb))
        for j in range(nb):
            for i in range(na):
                p = base + j * (na + 1) + i
                F.append([p, p + 1, p + na + 2])
                F.append([p, p + na + 2, p + na + 1])
    x, y, z = h
    E = np.eye(3)
    # each face: origin corner, two edge vectors (counter-clockwise seen from outside)
    face(np.array([-x, -y, z]), E[0] * 2 * x, E[1] * 2 * y, n[0], n[1])          # +z
    face(np.array([x, -y, -z]), -E[0] * 2 * x, E[1] * 2 * y, n[0], n[1])         # -z
    face(np.array([x, -y, z]), -E[2] * 2 * z, E[1] * 2 * y, n[2], n[1])          # +x
    face(np.array([-x, -y, -z]), E[2] * 2 * z, E[1] * 2 * y, n[2], n[1])         # -x
    face(np.array([-x, y, z]), E[0] * 2 * x, -E[2] * 2 * z, n[0], n[2])          # +y
    face(np.array([-x, -y, -z]), E[0] * 2 * x, E[2] * 2 * z, n[0], n[2])         # -y
    return Mesh(np.array(V), np.array(F), color)


def _cloth(img, color, w, hgt, pennant, nx=10, ny=6):
    """flag cloth hanging from the top of a pole along +X (rest pose), per-face colours from the flag picture"""
    V, F, C = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = w * i / nx
            hh = hgt * (1 - 0.85 * i / nx) if pennant else hgt
            y = -(hgt - hh) / 2 - hh * j / ny
            V.append([x + 0.05, y, 0.0])
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            F += [[a, a + nx + 1, a + nx + 2], [a, a + nx + 2, a + 1]]
            if img is not None:
                col = img[min(img.shape[0] - 1, int((j + 0.5) / ny * img.shape[0])), min(img.shape[1] - 1, int((i + 0.5) / nx * img.shape[1]))]
            else:
                edge = j in (0, ny - 1) and pennant
                col = tuple(min(255, int(c * 0.35 + 170)) for c in color) if edge else color
            C += [col, col]
    return Mesh(np.array(V), np.array(F), np.array(C, np.float32))


def _mix(a, b, k):
    return tuple(int(round(a[i] * (1 - k) + b[i] * k)) for i in range(3))


def _tower_palette(color):
    c = tuple(int(v) for v in color)
    lum = 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    alt = _mix(c, (255, 255, 255), 0.3) if lum < 170 else _mix(c, (40, 40, 50), 0.22)
    return {'main': c, 'alt': alt, 'stone': _mix((150, 152, 162), c, 0.2), 'wood': _mix((178, 122, 68), c, 0.08),
            'crown': (255, 208, 64), 'post': (236, 236, 242), 'ball': (48, 50, 58)}


def _cannon_meshes():
    """turntable base (rotates), carriage (rotates with yaw), barrel (yaw + pitch, recoil), charge ring"""
    prof = [(0.0, 0.46), (0.9, 0.46), (1.7, 0.46), (2.45, 0.46), (2.6, 0.43), (2.95, 0.36), (3.05, 0.22), (3.05, 0.0), (0.0, 0.0)]
    tt = lathe(prof, 24, (120, 124, 136))

    def tt_paint(cen, nrm):
        r = np.hypot(cen[:, 0], cen[:, 2])
        ang = np.arctan2(cen[:, 0], cen[:, 2])
        stripe = (np.floor((ang + np.pi) / (2 * np.pi / 12)) % 2) > 0
        top = cen[:, 1] > 0.44
        col = np.where(top[:, None], np.where(stripe[:, None], np.array([150, 154, 166.0]), np.array([128, 132, 145.0])),
                       np.array([96, 100, 112.0]))
        rim = (r > 2.5) & (cen[:, 1] > 0.3)
        col = np.where(rim[:, None], np.array([250, 196, 60.0]), col)
        return col
    tt = tt.paint(tt_paint)
    wood = (150, 96, 54)
    dark = (70, 72, 82)
    car = [box(2.0, 0.7, 2.6, wood).moved(0, 0.46 + 0.35, 0.0)]
    for sx in (-1, 1):
        cheek = Mesh(np.array([[0, 0, -1.25], [0, 0, 1.05], [0, 1.35, 0.35], [0, 1.35, -0.45]], np.float64), [[0, 1, 2], [0, 2, 3]], wood)
        car.append(merge([cheek.moved(sx * 0.85 + 0.0, 0, 0)]).moved(0, 1.16, 0))
        car.append(box(0.26, 1.35, 2.3, wood).moved(sx * 0.85, 1.16 + 0.5, -0.1))
        wh = cylinder(0.85, 0.26, 14, (120, 76, 42)).transformed(R=rot_z(math.pi / 2)).moved(sx * 1.16, 1.31, -0.55)
        hub = cylinder(0.28, 0.3, 10, dark).transformed(R=rot_z(math.pi / 2)).moved(sx * 1.2, 1.31, -0.55)
        car += [wh, hub.decal(-0.03)]
        car.append(box(0.3, 0.3, 0.3, dark).moved(sx * 0.85, PIVOT[1], 0.0).decal(-0.02))
    carriage = merge(car)
    # barrel along +Z, pivot at origin
    bprof = [(0.0, 2.75), (0.34, 2.75), (0.34, 3.05), (0.64, 3.05), (0.64, 2.86), (0.55, 2.78), (0.52, 2.55), (0.585, 2.52),
             (0.585, 2.28), (0.53, 2.25), (0.56, 1.05), (0.64, 1.0), (0.64, 0.8), (0.6, 0.76), (0.66, -0.9), (0.72, -0.95),
             (0.72, -1.12), (0.55, -1.32), (0.3, -1.45), (0.22, -1.6), (0.26, -1.72), (0.0, -1.82)]
    bar = lathe(bprof, 16, (58, 60, 70))
    cen = bar.V[bar.F].mean(1)
    rr = np.hypot(cen[:, 0], cen[:, 2])
    bore = (cen[:, 1] > 2.7) & (rr < 0.37)
    ring = (cen[:, 1] > 2.26) & (cen[:, 1] < 2.54) & ~bore
    gold = ((cen[:, 1] > 2.78) & ~bore) | ((cen[:, 1] > 0.77) & (cen[:, 1] < 1.04)) | ((cen[:, 1] < -0.92) & (cen[:, 1] > -1.14)) | (cen[:, 1] < -1.4)
    C = bar.C.copy()
    C[gold] = np.array([235, 180, 60]) / 255.0
    C[bore] = np.array([22, 20, 26]) / 255.0
    Rb = rot_x(math.pi / 2)
    body = Mesh(bar.V, bar.F[~ring], C[~ring]).transformed(R=Rb)
    ringm = Mesh(bar.V, bar.F[ring], np.ones((ring.sum(), 3)) * 0.95).transformed(R=Rb)
    return tt, carriage, body, ringm


def _ease(k):
    k = min(1.0, max(0.0, k))
    return k * k * (3 - 2 * k)


def _wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


# ---------------------------------------------------------------------- line of sight vs boxes
def _ray_obbs(o, p, X, R, H, pad=0.0):
    """True for every box hit by the segment o->p (slab test in each box frame)."""
    if not len(X):
        return np.zeros(0, bool)
    d = np.asarray(p, np.float64) - o
    lo = np.einsum('nki,nk->ni', R, np.asarray(o, np.float64)[None, :] - X)
    dl = np.einsum('nki,k->ni', R, d)
    h = H + pad
    with np.errstate(divide='ignore', invalid='ignore'):
        inv = 1.0 / np.where(np.abs(dl) < 1e-12, 1e-12, dl)
        t1 = (-h - lo) * inv
        t2 = (h - lo) * inv
    tmin = np.max(np.minimum(t1, t2), 1)
    tmax = np.min(np.maximum(t1, t2), 1)
    return (tmax >= np.maximum(tmin, 0.0)) & (tmin <= 0.97)


def _inside_obbs(c, X, R, H, pad):
    if not len(X):
        return False
    lo = np.abs(np.einsum('nki,nk->ni', R, np.asarray(c, np.float64)[None, :] - X))
    return bool(np.any(np.all(lo < H + pad, 1)))


# ---------------------------------------------------------------------- the game
class SmashTower(Game):
    ID = 'smash_tower'
    NAME = 'Tower Smash 3D'
    NAME_RU = 'Разрушь башню 3D'
    DESC_RU = 'У каждого участника своя башня из блоков с флагом. Гигантская пушка стреляет ядрами: чей флаг упадёт — тот вылетает. Последняя башня побеждает!'
    ICON = '🏰'
    MUSIC = 'battle'
    FORMATS = {
        'countries': {'name_ru': 'Чья башня устоит? (страны)', 'name_en': 'Which tower survives? (countries)',
                      'config': {'participant_mode': 'countries', 'count': 8, 'giant': False}},
        'names': {'name_ru': 'Имена из комментариев', 'name_en': 'Comment names',
                  'config': {'participant_mode': 'names', 'count': 8, 'giant': False}},
        'colors': {'name_ru': 'Цвета', 'name_en': 'Colours',
                   'config': {'participant_mode': 'colors', 'count': 6, 'giant': False}},
        'giant': {'name_ru': 'Устоит ли крепость?', 'name_en': 'Can the fortress survive?',
                  'config': {'participant_mode': 'countries', 'count': 7, 'giant': True}},
    }
    DEFAULTS = {'duration': 42.0}

    # colour participants: name and RGB always match (the engine pairs COLOR_NAMES with assets._PAL by index,
    # which swaps Green/Yellow and mislabels Gold/Navy/Teal/Silver)
    _COLORS = [((230, 57, 70), 'Red'), ((29, 120, 230), 'Blue'), ((46, 190, 100), 'Green'), ((255, 196, 30), 'Yellow'),
               ((150, 80, 220), 'Purple'), ((255, 128, 30), 'Orange'), ((240, 90, 170), 'Pink'), ((30, 200, 220), 'Cyan'),
               ((150, 215, 40), 'Lime'), ((245, 245, 245), 'White'), ((60, 60, 72), 'Black'), ((160, 100, 60), 'Brown'),
               ((230, 180, 60), 'Gold'), ((20, 60, 160), 'Navy'), ((20, 160, 140), 'Teal'), ((190, 195, 205), 'Silver')]

    def participants(self, n=None):
        out = Game.participants(self, n)
        if self.cfg.get('participant_mode') == 'colors' and not self.cfg.get('participants'):
            from nbs3d.game import COLOR_NAMES
            names = COLOR_NAMES.get(self.lang(), COLOR_NAMES['en'])
            en = COLOR_NAMES['en']
            for i, p in enumerate(out):
                rgb, nm_en = self._COLORS[i % len(self._COLORS)]
                j = en.index(nm_en) if nm_en in en else i
                p['color'] = rgb
                p['name'] = names[j % len(names)]
        return out

    # ================================================================== simulation
    def simulate(self, log=None):
        cfg = self.cfg
        seed = int(cfg.get('seed', 1))
        n = int(max(3, min(10, int(cfg.get('count', 8)))))
        players = self.participants(n)[:n]
        n = len(players)
        rng = np.random.default_rng(seed * 7919 + 17)
        giant = bool(cfg.get('giant'))
        arena = self._arena(players, rng, giant)
        story = self._run_story(arena, players, rng, giant)
        return self._direct(arena, story, players, rng, giant)

    # ------------------------------------------------------------------ arena layout + tower blocks
    def _arena(self, players, rng, giant):
        n = len(players)
        names = list(DESIGNS)
        order = list(rng.permutation(names))
        designs = []
        for i in range(n):
            d = order[i % len(order)]
            if i > 0 and d == designs[-1]:
                d = order[(i + 1) % len(order)]
            designs.append(d)
        fort = None
        if giant:
            fort = int(rng.integers(0, n))
        built = []
        for i in range(n):
            if fort == i:
                blocks, top, width = _d_fortress(rng)
                designs[i] = 'fortress'
            else:
                blocks, top, width = DESIGNS[designs[i]](rng, giant)
            built.append((blocks, top, width))
        # arc around the cannon (the open side of the arc is behind the cannon, -Z)
        span = math.radians(float(rng.uniform(150, 196)) if n > 5 else float(rng.uniform(120, 150)))
        widths = [b[2] for b in built]
        need = (sum(widths) + 3.4 * n) / max(span * (n - 1) / n, 0.5)
        Rarc = float(max(13.5 if n <= 6 else 14.5, need, 12.0))
        slot = list(range(n))
        if fort is not None:            # the fortress stands in the middle of the arc
            mid = (n - 1) // 2
            slot = [x for x in range(n) if x != mid]
            rng.shuffle(slot)
            slot.insert(fort, mid)
        else:
            slot = list(rng.permutation(n))
        towers = []
        world = World(dt=DT, iters=12)
        for i in range(n):
            k = slot[i]
            a = -span / 2 + span * k / max(1, n - 1) + float(rng.uniform(-0.04, 0.04))
            rad = Rarc + (2.2 if fort == i else float(rng.uniform(-0.7, 0.9)))
            pos = np.array([math.sin(a) * rad, 0.0, math.cos(a) * rad])
            yaw = math.atan2(-pos[0], -pos[2])            # local +Z looks at the cannon
            Ry = rot_y(yaw)
            blocks, top, width = built[i]
            ids = []
            post = crown = None
            mats = []
            for (c, h, mat) in blocks:
                p = pos + Ry @ np.asarray(c, np.float64)
                bid = world.add_box(p, h, R=Ry, density=(0.7 if mat == 'post' else 1.0), tag=i,
                                    mu=(0.75 if mat != 'post' else 0.6))
                ids.append(bid)
                mats.append(mat)
                if mat == 'post':
                    post = bid
                if mat == 'crown':
                    crown = bid
            towers.append({'i': i, 'pos': pos, 'yaw': yaw, 'design': str(designs[i]), 'ids': ids, 'mats': mats, 'post': post,
                           'crown': crown, 'top': top, 'width': width, 'post_y0': float(world.x[post][1]),
                           'height': top + CROWN + POST_H, 'angle': a, 'fort': fort == i})
        world.init_supports()
        nb = world.n
        mat_arr = np.zeros(nb, np.int8)
        col_arr = np.zeros((nb, 3), np.uint8)
        for tw in towers:
            pal = _tower_palette(players[tw['i']]['color'])
            for bid, mat in zip(tw['ids'], tw['mats']):
                mat_arr[bid] = MAT[mat]
                j = float(rng.uniform(-0.07, 0.07)) if mat in ('main', 'alt', 'stone', 'wood') else 0.0
                col_arr[bid] = np.clip(np.array(pal[mat], np.float64) * (1 + j), 0, 255).astype(np.uint8)
        return {'world': world, 'towers': towers, 'mat': mat_arr, 'col': col_arr, 'Rarc': Rarc, 'span': span,
                'fort': fort, 'x0': world.x[:nb].copy(), 'R0': world.R[:nb].copy()}

    # ------------------------------------------------------------------ story: rounds, shots, physics with retries
    def _plan(self, n, rng, giant, fort):
        """round types for n participants (n-1 eliminations) fitted to the duration (~4.2 s per round):
        double shots / ricochets keep the pace with many towers, misses and damage-only hits add suspense"""
        D = float(self.cfg.get('duration', 42.0))
        R = int(max(4, min(10, round((D - 11.0) / 4.2))))
        need = n - 1
        d = max(0, need - (R - 1))
        if n >= 8 and d < 2 and rng.random() < 0.5:
            d += 1
        if giant and n >= 7:
            d = max(d, 1)
        d = min(d, need // 2)
        E = need - d
        s = max(0, R - E)
        body = ['elim'] * (E - d) + ['double'] * d
        first = body.pop(0)
        last = body.pop(body.index('elim')) if 'elim' in body else None
        rng.shuffle(body)
        mids = ['save_fort' if giant else ('miss' if rng.random() < 0.5 else 'save') for _ in range(max(0, s - 1))]
        for m in mids:                                  # suspense rounds land in the middle of the battle
            pos = int(rng.integers(0, max(1, len(body)) + 1))
            body.insert(min(pos, len(body)), m)
        rounds = [first] + body + ([last] if last else [])
        self._duel_planned = s >= 1
        return rounds

    def _aim_solution(self, target, K):
        """yaw, pitch, muzzle, v0 so that the ball reaches `target` after K physics steps (exact for the integrator)"""
        yaw = math.atan2(target[0], target[2])
        pitch = 0.3
        for _ in range(4):
            dirv = rot_y(yaw) @ rot_x(-pitch) @ np.array([0, 0, 1.0])
            M = PIVOT + dirv * MUZZLE
            v0 = (target - M - G * DT * DT * K * (K + 1) / 2) / (K * DT)
            yaw = math.atan2(v0[0], v0[2])
            pitch = math.atan2(v0[1], math.hypot(v0[0], v0[2]))
        dirv = rot_y(yaw) @ rot_x(-pitch) @ np.array([0, 0, 1.0])
        M = PIVOT + dirv * MUZZLE
        v0 = (target - M - G * DT * DT * K * (K + 1) / 2) / (K * DT)
        return yaw, pitch, M, v0

    def _shot_target(self, tw, kind, attempt, rng, world):
        """aim point + explosion parameters for a shot of `kind` at tower tw (adjusted on every retry)"""
        R = rot_y(tw['yaw'])
        H = tw['top']
        Wd = tw['width']
        front = R @ np.array([0, 0, 1.0])
        right = R @ np.array([1.0, 0, 0])
        base = tw['pos']
        lat = float(rng.uniform(-0.25, 0.25))
        if kind in ('elim', 'final', 'ricochet_a', 'ricochet_b', 'double'):
            hk = [0.62, 0.78, 0.9, 1.0][min(attempt, 3)]
            p = base + np.array([0, H * hk + (0.3 if attempt >= 3 else 0.0), 0]) + right * lat * (0.5 if attempt < 2 else 0.1)
            if attempt >= 3:
                p = world.x[tw['crown']].copy()
            strength = [7.0, 8.5, 10.0, 12.0][min(attempt, 3)]
            radius = [1.9, 2.1, 2.4, 2.8][min(attempt, 3)] * (1.15 if tw['fort'] else 1.0)
            return {'aim': p, 'radius': radius, 'strength': strength, 'keep': 0.6}
        if kind in ('save', 'duel_save', 'save_fort'):
            side = 1 if rng.random() < 0.5 else -1
            if tw['fort']:
                hk = [0.45, 0.35, 0.25, 0.2][min(attempt, 3)]
                off = [0.25, 0.32, 0.4, 0.45][min(attempt, 3)]
                p = base + np.array([0, H * hk, 0]) + right * side * Wd * off
                return {'aim': p, 'radius': [1.7, 1.5, 1.3, 1.1][min(attempt, 3)], 'strength': [6.5, 5.5, 4.5, 3.5][min(attempt, 3)], 'keep': 0.45}
            hk = [0.45, 0.3, 0.55, 0.2][min(attempt, 3)]
            off = [0.42, 0.5, 0.55, 0.6][min(attempt, 3)]
            p = base + np.array([0, max(0.45, H * hk), 0]) + right * side * Wd * off
            return {'aim': p, 'radius': [0.95, 0.85, 0.8, 0.7][min(attempt, 3)], 'strength': [3.2, 2.7, 2.4, 2.0][min(attempt, 3)],
                    'keep': [0.15, 0.1, 0.1, 0.08][min(attempt, 3)]}
        # miss: lands beside / behind the tower
        side = 1 if rng.random() < 0.5 else -1
        p = base + right * side * (Wd / 2 + 1.7 + 0.4 * attempt) - front * float(rng.uniform(0.8, 2.0))
        p[1] = 0.0
        return {'aim': p, 'radius': 1.0, 'strength': 2.5, 'keep': 0.5}

    def _eliminated(self, world, tw):
        p = tw['post']
        if not world.on[p]:
            return True
        return bool(world.R[p][1, 1] < 0.766 or world.x[p][1] < 0.5 * tw['post_y0'])

    def _run_story(self, arena, players, rng, giant):
        world = arena['world']
        towers = arena['towers']
        n = len(players)
        D = float(self.cfg.get('duration', 42.0))
        rounds_plan = self._plan(n, rng, giant, arena['fort'])
        nb0 = world.n
        # recording (sparse): a body pose is stored only when it changed since its last record
        rec = {'f': [], 'i': [], 'x': [], 'q': []}
        last_x = world.x[:nb0].copy()
        last_q = mat_to_quat(world.R[:nb0])
        rec['f'].append(np.zeros(nb0, np.int32))
        rec['i'].append(np.arange(nb0, dtype=np.int32))
        rec['x'].append(last_x.astype(np.float32))
        rec['q'].append(last_q.astype(np.float32))
        state = {'f': 0, 'last_x': last_x, 'last_q': last_q, 'nrec': 1}
        integ = []                 # per frame integrity per tower (uint8 %)
        elim_t = {}                # tower -> time
        fx = []                    # (t, kind, pos, extra)
        shots_live = []            # active shot effects handled per physics step
        x0, R0 = arena['x0'], arena['R0']
        tower_blocks = [np.array([b for b, m in zip(tw['ids'], tw['mats']) if m not in ('post', 'crown')]) for tw in towers]

        def record_frame():
            nbn = world.n
            if nbn > len(state['last_x']):
                extra = nbn - len(state['last_x'])
                state['last_x'] = np.vstack([state['last_x'], np.full((extra, 3), 1e9)])
                state['last_q'] = np.vstack([state['last_q'], np.zeros((extra, 4))])
            aw = np.where(world.on[:nbn] & (world.awake[:nbn] | (np.abs(world.x[:nbn] - state['last_x']).max(1) > 1e-4)))[0]
            f = state['f']
            if len(aw):
                q = mat_to_quat(world.R[aw])
                dx = np.abs(world.x[aw] - state['last_x'][aw]).max(1)
                dq = np.abs(q - state['last_q'][aw]).max(1)
                ch = (dx > 4e-4) | (dq > 4e-4)
                if ch.any():
                    ids = aw[ch]
                    rec['f'].append(np.full(len(ids), f, np.int32))
                    rec['i'].append(ids.astype(np.int32))
                    rec['x'].append(world.x[ids].astype(np.float32))
                    rec['q'].append(q[ch].astype(np.float32))
                    state['last_x'][ids] = world.x[ids]
                    state['last_q'][ids] = q[ch]
            # integrity + eliminations
            row = np.zeros(n, np.uint8)
            for k, tw in enumerate(towers):
                ids = tower_blocks[k]
                dd = np.linalg.norm(world.x[ids] - x0[ids], axis=1)
                row[k] = int(round(100.0 * np.mean(dd < 0.3)))
                if k not in elim_t and self._eliminated(world, tw):
                    elim_t[k] = f / FPS
            integ.append(row)

        def step_frame():
            for _ in range(SUB):
                world.step()
                handle_hits()
            state['f'] += 1
            # end-of-round calm: slow bodies that have been awake a long time come to rest
            aw = np.where(world.awake[:world.n] & world.on[:world.n])[0]
            if len(aw):
                old = aw[world.awake_t[aw] > 3.2]
                if len(old):
                    sp = np.linalg.norm(world.v[old], axis=1)
                    slow = old[sp < 0.9]
                    world.v[slow] *= 0.8
                    world.w[slow] *= 0.8
            record_frame()

        def handle_hits():
            if not world.new_hits:
                return
            for sh in shots_live:
                if sh['done']:
                    continue
                b = sh['ball']
                for (ia, ib, p, sp) in world.new_hits:
                    if b not in (ia, ib):
                        continue
                    other = ib if ia == b else ia
                    if other >= 0 and other < nb0 and sh.get('ignore_tag') is not None and world.tag[other] == sh['ignore_tag'] \
                            and world.t < sh.get('ignore_until', 0):
                        continue
                    t = world.t
                    vdir = normalize(world.v[b]) if np.linalg.norm(world.v[b]) > 1e-6 else np.array([0, 0, 1.0])
                    if other == -1 or other >= nb0:
                        kind = 'dirt'
                        world.explode(p, sh['radius'] * 0.8, sh['strength'] * 0.6, up=0.6, seed=int(sh['seed']))
                        world.v[b] *= 0.45
                    else:
                        kind = 'blast'
                        world.explode(p, sh['radius'], sh['strength'], up=0.35, push_dir=vdir, push=0.7, spin=4.5,
                                      seed=int(sh['seed']))
                        world.v[b] *= sh['keep']
                    tag = int(world.tag[other]) if 0 <= other < nb0 else -1
                    fx.append((t, kind, p.copy(), {'tag': tag, 'speed': float(sp), 'big': sh['strength'] > 6.0, 'shot': sh['sid']}))
                    sh['hits'].append((t, tag, p.copy()))
                    if sh.get('ricochet') is not None and kind == 'blast':
                        tb = sh['ricochet']
                        tgt = self._shot_target(towers[tb], 'ricochet_b', sh['attempt'], sh['rng'], world)['aim']
                        K2 = 44
                        x = world.x[b]
                        v = (tgt - x - G * DT * DT * K2 * (K2 + 1) / 2) / (K2 * DT)
                        world.v[b] = v
                        world.ignore_pair(b, [int(q) for q in towers[tag]['ids']], world.t + 0.35)
                        sh['ignore_tag'] = tag
                        sh['ignore_until'] = world.t + 0.35
                        nxt = dict(sh)
                        nxt.update(done=False, ricochet=None, hits=sh['hits'], radius=sh['radius'], strength=sh['strength'] * 0.95)
                        sh['done'] = True
                        sh['chain'] = nxt
                        shots_live.append(nxt)
                        fx.append((t, 'ricochet', p.copy(), {'tag': tag}))
                    else:
                        sh['done'] = True
                    break

        def run_until(t_end):
            while state['f'] < int(round(t_end * FPS)):
                step_frame()

        def settle_until(tks, t_max):
            """keep simulating until the given towers are completely at rest (a damaged tower may still collapse)"""
            while state['f'] < int(round(t_max * FPS)):
                busy = False
                for k in tks:
                    ids = np.array(towers[k]['ids'])
                    if np.any(world.awake[ids] & world.on[ids]):
                        busy = True
                        break
                if not busy:
                    return True
                step_frame()
            return False

        def snapshot():
            return {'w': world.snapshot(), 'f': state['f'], 'last_x': state['last_x'].copy(), 'last_q': state['last_q'].copy(),
                    'nrec': len(rec['f']), 'ninteg': len(integ), 'elim': dict(elim_t), 'nfx': len(fx), 'nlive': len(shots_live)}

        def restore(s):
            world.restore(s['w'])
            state['f'] = s['f']
            state['last_x'] = s['last_x'].copy()
            state['last_q'] = s['last_q'].copy()
            for k in rec:
                del rec[k][s['nrec']:]
            del integ[s['ninteg']:]
            elim_t.clear()
            elim_t.update(s['elim'])
            del fx[s['nfx']:]
            del shots_live[s['nlive']:]

        # ------------------------------------------------------------ the rounds
        alive = list(range(n))
        yaw_keys = [(0.0, 0.0, 0.22)]          # (t, yaw, pitch) cannon keyframes
        fires = []                             # (t_fire, ball id, target tower, shot id)
        charges = []                           # (t0, t1)
        rounds = []
        t_aim = INTRO
        cur_yaw = 0.0
        cur_pitch = 0.22
        last_target = None
        sid = 0
        hold = 1.05
        extra_rounds = 0
        plan = list(rounds_plan)
        ri = 0
        duel_done = False
        while len(alive) > 1 and ri < 14:
            if ri < len(plan):
                kind = plan[ri]
            else:
                kind = 'elim'
            ri += 1
            late = [k for k in alive if k in elim_t]
            if late:                       # a damaged tower collapsed after its round -> belongs to that round
                for k in late:
                    alive.remove(k)
                    if rounds and k not in rounds[-1]['outs']:
                        rounds[-1]['outs'].append(k)
                if len(alive) <= 1:
                    break
            nal = len(alive)
            if nal == 2:                               # final duel: one suspense shot (if planned), then the final shot
                kind = 'duel_save' if (self._duel_planned and not duel_done) else 'final'
                duel_done = True
            elif nal == 3 and kind == 'double':
                kind = 'elim'
            if kind == 'save_fort' and last_target is not None and last_target == arena['fort']:
                kind = 'elim'
            if kind == 'double' and nal < 3:
                kind = 'elim'
            if kind == 'save_fort':
                ft = arena['fort']
                if ft is None or ft not in alive:
                    kind = 'save'
            # running late (retries, unplanned survivors)? -> skip suspense, use double shots
            end_est = t_aim + 4.2 * max(0, (nal - 1) - (1 if nal > 3 else 0)) + 9.6
            if kind in ('miss', 'save', 'save_fort', 'duel_save') and end_est + 4.2 > D + 1.5:
                kind = 'final' if nal == 2 else 'elim'
            if kind == 'elim' and nal >= 4 and end_est > D + 3.0:
                kind = 'double'
            if nal == 2 and kind not in ('duel_save', 'final'):
                kind = 'final'
            # ---- targets
            cand = [k for k in alive if k != last_target] or list(alive)
            if kind == 'save_fort':
                targets = [arena['fort']]
            elif kind == 'double':
                # two neighbours on the arc (ricochet) or any two (double shot)
                order = sorted(alive, key=lambda k: towers[k]['angle'])
                pairs = [(order[j], order[j + 1]) for j in range(len(order) - 1)]
                if arena['fort'] is not None:
                    pairs = [p for p in pairs if arena['fort'] not in p] or pairs
                a, b = pairs[int(rng.integers(0, len(pairs)))]
                targets = [a, b] if rng.random() < 0.5 else [b, a]
            else:
                pool = cand
                if arena['fort'] is not None and kind in ('elim',) and len(alive) > 2:
                    pool = [k for k in cand if k != arena['fort']] or cand
                targets = [int(pool[int(rng.integers(0, len(pool)))])]
            ricochet = kind == 'double' and abs(towers[targets[0]]['angle'] - towers[targets[1]]['angle']) < 0.75 and rng.random() < 0.55
            sub_kind = 'ricochet' if ricochet else kind
            # ---- cannon timing
            tw0 = towers[targets[0]]
            dist = float(np.linalg.norm(tw0['pos']))
            K = int(round((0.62 + dist / 32.0) * FPS * SUB))
            pre = self._shot_target(tw0, 'elim' if kind not in ('miss', 'save', 'duel_save', 'save_fort') else kind, 0, np.random.default_rng(0), world)
            yaw_goal = self._aim_solution(pre['aim'], K)[0]
            dyaw = abs(_wrap(yaw_goal - cur_yaw))
            t_turn = min(1.35, max(0.6, 0.42 + dyaw * 0.55))
            if kind == 'final':
                t_turn = max(t_turn, 1.0)
            t_fire = t_aim + t_turn + (T_CHARGE + (0.5 if kind == 'final' else 0.0))
            if t_fire < state['f'] / FPS + 0.05:         # physics already ran past this moment (long settle)
                t_aim += state['f'] / FPS + 0.05 - t_fire
                t_fire = state['f'] / FPS + 0.05
            f_fire = int(math.ceil(t_fire * FPS))
            t_fire = f_fire / FPS
            run_until(t_fire)
            snap = snapshot()
            best = None
            shot_kinds = []
            if kind == 'double' and not ricochet:
                shot_kinds = [('double', targets[0]), ('double', targets[1])]
            elif ricochet:
                shot_kinds = [('ricochet_a', targets[0])]
            else:
                shot_kinds = [(kind, targets[0])]
            for attempt in range(5):
                if attempt:
                    restore(snap)
                arng = np.random.default_rng(int(self.cfg.get('seed', 1)) * 101 + sid * 7 + attempt)
                plan_shots = []
                tf = t_fire
                for si, (sk, tk) in enumerate(shot_kinds):
                    tw = towers[tk]
                    eff = 'miss' if sk == 'miss' else ('save' if sk in ('save', 'duel_save', 'save_fort') else 'elim')
                    prm = self._shot_target(tw, sk if eff != 'elim' else 'elim', attempt, arng, world)
                    Kk = int(round((0.62 + float(np.linalg.norm(tw['pos'])) / 32.0) * FPS * SUB))
                    yw, pt, M, v0 = self._aim_solution(prm['aim'], Kk)
                    plan_shots.append({'t': tf, 'tk': tk, 'kind': sk, 'prm': prm, 'yaw': yw, 'pitch': pt, 'M': M, 'v0': v0, 'K': Kk})
                    tf += 0.8
                # fire (second shot of a double waits for its frame)
                live_now = []
                t_last_impact = 0.0
                for ps in plan_shots:
                    run_until(ps['t'])
                    bid = world.add_sphere(ps['M'], BALL_R, density=10.0, vel=ps['v0'], awake=True, tag=-2)
                    world.watch.add(bid)
                    sh = {'ball': bid, 'radius': ps['prm']['radius'], 'strength': ps['prm']['strength'], 'keep': ps['prm']['keep'],
                          'seed': sid * 13 + attempt, 'sid': sid, 'done': False, 'hits': [], 'attempt': attempt, 'rng': arng,
                          'ricochet': (targets[1] if ricochet else None), 'kind': ps['kind'], 'tk': ps['tk']}
                    shots_live.append(sh)
                    live_now.append((sh, ps))
                    fx.append((ps['t'], 'muzzle', ps['M'].copy(), {'dir': normalize(ps['v0']), 'shot': sid}))
                    t_last_impact = max(t_last_impact, ps['t'] + ps['K'] * DT)
                t_eval = t_last_impact + (0.5 if ricochet else 0.0) + 2.0
                run_until(t_eval)
                calm = True
                if kind in ('save', 'duel_save', 'save_fort', 'miss'):
                    calm = settle_until([targets[0]], t_eval + 3.0)
                # evaluate
                want_out = set()
                if kind in ('elim', 'final'):
                    want_out = {targets[0]}
                elif kind == 'double':
                    want_out = set(targets)
                got_out = set(k for k in alive if k in elim_t)
                score = len(want_out & got_out) * 2 - len(got_out - want_out) * 3 - len(want_out - got_out) * 2
                hit_target = any(h[1] in targets for (sh, ps) in live_now for h in sh['hits'])
                if kind in ('save', 'duel_save', 'save_fort'):
                    moved = 100 - int(integ[-1][targets[0]])
                    if moved >= 6 and hit_target:
                        score += 1
                    else:
                        score -= 1
                if kind == 'miss' and hit_target:
                    score -= 1
                if not calm:
                    score -= 2
                if _DEBUG:
                    print('   round %d %s attempt %d want %s got %s score %d calm %s moved %s hit %s' % (
                        len(rounds) + 1, kind, attempt, sorted(want_out), sorted(got_out), score, calm,
                        [100 - int(integ[-1][q]) for q in targets], hit_target))
                ok = calm and (got_out == want_out) and (score >= (1 if kind in ('save', 'duel_save', 'save_fort') else 0))
                if best is None or score > best[0]:
                    best = (score, attempt, [dict(ps) for ps in plan_shots], [dict(sh) for sh, ps in live_now])
                if ok:
                    best = (score, attempt, [dict(ps) for ps in plan_shots], [dict(sh) for sh, ps in live_now])
                    break
                if attempt == 4:
                    # replay the best attempt for real
                    if best[1] != attempt:
                        restore(snap)
                        plan_shots = best[2]
                        live_now = []
                        for ps in plan_shots:
                            run_until(ps['t'])
                            bid = world.add_sphere(ps['M'], BALL_R, density=10.0, vel=ps['v0'], awake=True, tag=-2)
                            world.watch.add(bid)
                            prm = ps['prm']
                            sh = {'ball': bid, 'radius': prm['radius'], 'strength': prm['strength'], 'keep': prm['keep'],
                                  'seed': sid * 13 + best[1], 'sid': sid, 'done': False, 'hits': [], 'attempt': best[1],
                                  'rng': np.random.default_rng(int(self.cfg.get('seed', 1)) * 101 + sid * 7 + best[1]),
                                  'ricochet': (targets[1] if ricochet else None), 'kind': ps['kind'], 'tk': ps['tk']}
                            shots_live.append(sh)
                            live_now.append((sh, ps))
                            fx.append((ps['t'], 'muzzle', ps['M'].copy(), {'dir': normalize(ps['v0']), 'shot': sid}))
                        run_until(t_eval)
                        if kind in ('save', 'duel_save', 'save_fort', 'miss'):
                            settle_until([targets[0]], t_eval + 3.0)
            # bookkeeping for this round
            ball_ids = [sh['ball'] for sh, ps in live_now]
            hits = []
            for sh, ps in live_now:
                hits += sh['hits']
            outs = sorted([k for k in alive if k in elim_t], key=lambda k: elim_t[k])
            imp_t = [h[0] for h in hits]
            t_imp = min(imp_t) if imp_t else plan_shots[0]['t'] + plan_shots[0]['K'] * DT
            # cannon keyframes: turn during [t_aim, t_aim + t_turn], hold while charging, recoil at fire
            ps0 = plan_shots[0]
            yaw_keys.append((t_aim, cur_yaw, cur_pitch))
            y_goal = cur_yaw + _wrap(ps0['yaw'] - cur_yaw)
            yaw_keys.append((t_aim + t_turn, y_goal, ps0['pitch']))
            cur_yaw, cur_pitch = y_goal, ps0['pitch']
            charges.append((t_aim + t_turn, ps0['t']))
            fires.append((ps0['t'], ball_ids[0], ps0['tk'], sid))
            if len(plan_shots) > 1:
                ps1 = plan_shots[1]
                yaw_keys.append((ps0['t'] + 0.12, cur_yaw, cur_pitch))
                y2 = cur_yaw + _wrap(ps1['yaw'] - cur_yaw)
                yaw_keys.append((ps1['t'] - 0.22, y2, ps1['pitch']))
                cur_yaw, cur_pitch = y2, ps1['pitch']
                charges.append((ps1['t'] - 0.22, ps1['t']))
                fires.append((ps1['t'], ball_ids[1], ps1['tk'], sid))
            rounds.append({'k': len(rounds) + 1, 'kind': kind, 'sub': sub_kind, 't_aim': t_aim, 't_turn': t_turn,
                           't_fire': [ps['t'] for ps in plan_shots], 't_impact': t_imp, 'impacts': imp_t,
                           'targets': list(targets), 'outs': outs, 'balls': ball_ids, 'hits': [(h[0], h[1]) for h in hits],
                           'K': [ps['K'] for ps in plan_shots], 'aims': [ps['prm']['aim'] for ps in plan_shots],
                           'v0': [ps['v0'] for ps in plan_shots], 'M': [ps['M'] for ps in plan_shots], 'attempt': best[1] if best else 0,
                           'want': kind})
            for k in outs:
                alive.remove(k)
            last_target = targets[0]
            sid += 1
            # next round starts while the debris settles
            t_aim = t_imp + hold + (0.45 if outs else 0.0) + (0.75 if (kind in ('save', 'duel_save', 'save_fort', 'miss') and not outs) else 0.0)
            if len(alive) <= 1:
                break
        # finish: let the last collapse play out
        t_end_live = rounds[-1]['t_impact'] + 2.2 if rounds else INTRO + 3
        run_until(t_end_live)
        F = state['f']
        rf = np.concatenate(rec['f'])
        ri_ = np.concatenate(rec['i'])
        rx = np.concatenate(rec['x'])
        rq = np.concatenate(rec['q'])
        order = np.lexsort((rf, ri_))
        nbody = world.n
        return {'F': F, 'T': F / FPS, 'rec_f': rf[order], 'rec_i': ri_[order], 'rec_x': rx[order], 'rec_q': rq[order],
                'nbody': nbody, 'half': world.h[:nbody].astype(np.float32).copy(), 'sph': world.sph[:nbody].copy(),
                'integ': np.array(integ, np.uint8), 'elim_t': dict(elim_t), 'fx': fx, 'rounds': rounds, 'yaw_keys': yaw_keys,
                'fires': fires, 'charges': charges, 'events_raw': list(world.events), 'alive_end': alive}

    # ================================================================== direction: segments, cameras, sound, commentary
    def _direct(self, arena, story, players, rng, giant):
        n = len(players)
        towers = arena['towers']
        T = story['T']
        rounds = story['rounds']
        elim_t = story['elim_t']
        alive_end = story['alive_end']
        if len(alive_end) == 1:
            winner = alive_end[0]
        else:
            winner = max(range(n), key=lambda k: elim_t.get(k, 1e9))
        final_round = rounds[-1]
        t_fin = final_round['t_impact']
        seg = [(0.0, T, 0.0, T, 'live')]
        r0, r1 = max(0.0, t_fin - REPLAY_PRE), min(T, t_fin + REPLAY_POST)
        rep_len = (r1 - r0) / REPLAY_RATE
        seg.append((T, T + rep_len, r0, r1, 'replay'))
        seg.append((T + rep_len, T + rep_len + WIN_T, T, T, 'win'))
        duration = T + rep_len + WIN_T
        tw_info = [{'pos': tw['pos'], 'yaw': tw['yaw'], 'top': tw['top'], 'width': tw['width'], 'height': tw['height'],
                    'post': tw['post'], 'crown': tw['crown'], 'ids': np.array(tw['ids'], np.int32), 'design': tw['design'],
                    'fort': tw['fort'], 'angle': tw['angle'], 'post_y0': tw['post_y0']} for tw in towers]
        sim = {'duration': duration, 'players': players, 'towers': tw_info, 'seg': seg, 'T': T, 'F': story['F'],
               'rec_f': story['rec_f'], 'rec_i': story['rec_i'], 'rec_x': story['rec_x'], 'rec_q': story['rec_q'],
               'nbody': story['nbody'], 'half': story['half'], 'sph': story['sph'], 'mat': arena['mat'], 'col': arena['col'],
               'integ': story['integ'], 'elim_t': elim_t, 'fx': story['fx'], 'rounds': rounds, 'yaw_keys': story['yaw_keys'],
               'fires': story['fires'], 'charges': story['charges'], 'winner': int(winner), 't_fin': t_fin,
               'Rarc': arena['Rarc'], 'giant': giant, 'fort': arena['fort'],
               'sky': str(rng.choice(['day', 'day', 'sunset'])), 'scenery_seed': int(rng.integers(0, 10 ** 6))}
        sim['trees'] = self._scenery_layout(sim['scenery_seed'], arena['Rarc'])
        self.sim = sim
        self._prep_tracks()
        sim['cam'] = self._cameras(sim, rng)
        ev, lines = self._sound_and_lines(sim, story)
        sim['events'] = ev
        sim['lines'] = lines
        inten = [(0.0, 0.4), (INTRO, 0.6)]
        for r in rounds:
            k = min(1.0, 0.6 + 0.4 * r['k'] / max(1, len(rounds)))
            inten.append((r['t_fire'][0], k))
        inten += [(t_fin, 1.0), (T + 0.2, 0.75), (T + rep_len, 0.95), (duration, 0.8)]
        sim['intensity'] = inten
        return sim

    def _scenery_layout(self, seed, Rarc):
        """trees (x, z, height, pine?) and rocks (x, z, size) around the arena"""
        rs = np.random.default_rng(seed)
        trees, rocks = [], []
        tries = 0
        while len(trees) < 46 and tries < 600:
            tries += 1
            a = rs.uniform(-math.pi, math.pi)
            rr = rs.uniform(Rarc + 13, Rarc + 40)
            k = len(trees)
            h = rs.uniform(4, 7) if k % 3 else rs.uniform(5, 9)
            trees.append((math.sin(a) * rr, math.cos(a) * rr, float(h), k % 3 == 0))
        for k in range(14):
            a = rs.uniform(-math.pi, math.pi)
            rr = rs.uniform(Rarc + 5, Rarc + 11)
            rocks.append((math.sin(a) * rr, math.cos(a) * rr, float(rs.uniform(0.5, 1.1))))
        return {'trees': trees, 'rocks': rocks}

    # ------------------------------------------------------------------ pose tracks (used by cameras and rendering)
    def _prep_tracks(self):
        sim = self.sim
        rf, ri = sim['rec_f'], sim['rec_i']
        nb = sim['nbody']
        starts = np.searchsorted(ri, np.arange(nb), 'left')
        ends = np.searchsorted(ri, np.arange(nb), 'right')
        self._tr = (starts, ends)
        self._first_move = np.full(nb, 10 ** 9, np.int64)
        for b in range(nb):
            s, e = starts[b], ends[b]
            if e - s > 1 and rf[s] == 0:
                self._first_move[b] = int(rf[s + 1])
            elif e > s and rf[s] > 0:
                self._first_move[b] = int(rf[s])
        self._born = np.array([int(rf[starts[b]]) if ends[b] > starts[b] else 10 ** 9 for b in range(nb)], np.int64)
        self._last_rec = np.array([int(rf[ends[b] - 1]) if ends[b] > starts[b] else 0 for b in range(nb)], np.int64)

    def _poses(self, st):
        """positions (nb,3), rotations (nb,3,3), exists mask at sim time st (interpolated between frames)"""
        sim = self.sim
        rf, rx, rq = sim['rec_f'], sim['rec_x'], sim['rec_q']
        starts, ends = self._tr
        nb = sim['nbody']
        fs = st * FPS
        f0 = int(math.floor(fs + 1e-6))
        k = fs - f0
        X = np.zeros((nb, 3))
        Q = np.zeros((nb, 4))
        Q[:, 0] = 1
        ex = np.zeros(nb, bool)
        idx0 = np.zeros(nb, np.int64)
        idx1 = np.zeros(nb, np.int64)
        kk = np.zeros(nb)
        for b in range(nb):
            s, e = starts[b], ends[b]
            if e <= s or rf[s] > f0:
                continue
            j = s + int(np.searchsorted(rf[s:e], f0, 'right')) - 1
            ex[b] = True
            idx0[b] = j
            if k > 1e-6 and j + 1 < e and rf[j + 1] == f0 + 1:
                idx1[b] = j + 1
                kk[b] = k
            else:
                idx1[b] = j
        X = rx[idx0] * (1 - kk[:, None]) + rx[idx1] * kk[:, None]
        Q = quat_slerp_lin(rq[idx0].astype(np.float64), rq[idx1].astype(np.float64), kk[:, None])
        return X, quat_to_mat(Q), ex

    # ------------------------------------------------------------------ cameras
    def _cannon_state(self, t):
        """yaw, pitch, recoil (m), charge (0..1) of the cannon at sim time t"""
        sim = self.sim
        keys = sim['yaw_keys']
        yaw, pitch = keys[0][1], keys[0][2]
        for j in range(len(keys) - 1):
            ta, ya, pa = keys[j]
            tb, yb, pb = keys[j + 1]
            if t >= tb:
                yaw, pitch = yb, pb
                continue
            if t >= ta:
                k = _ease((t - ta) / max(1e-6, tb - ta))
                yaw, pitch = ya + (yb - ya) * k, pa + (pb - pa) * k
            break
        rec = 0.0
        for (tf, b, tk, sid) in sim['fires']:
            a = t - tf
            if 0 <= a < 0.7:
                rec = max(rec, 0.65 * (1 - a / 0.7) ** 2 if a > 0.05 else 0.65 * a / 0.05)
        ch = 0.0
        for (c0, c1) in sim['charges']:
            if c0 <= t < c1:
                ch = (t - c0) / max(1e-6, c1 - c0)
        return yaw, pitch, rec, ch

    def _cameras(self, sim, rng):
        """Per video frame camera (pos, target, fov). Every shot is validated against the block boxes: the camera
        must not sit inside a tower and must SEE its subject (otherwise the next candidate is taken)."""
        towers = sim['towers']
        rounds = sim['rounds']
        duration = sim['duration']
        Fv = int(round(duration * FPS)) + 2
        out_p = np.zeros((Fv, 3))
        out_t = np.zeros((Fv, 3))
        out_f = np.zeros(Fv)
        half = sim['half'].astype(np.float64)
        T = sim['T']
        Rarc = sim['Rarc']
        center = np.array([0.0, 0.0, Rarc * 0.42])
        shake = np.zeros(Fv)
        side0 = 1 if rng.random() < 0.5 else -1
        # shot list on the sim timeline: (t0, kind, data)
        shots = [(0.0, 'intro', {'a0': math.pi + side0 * float(rng.uniform(0.3, 0.5)), 'dir': -side0})]
        styles = ['chase', 'behind', 'chase', 'chase', 'behind']
        rng.shuffle(styles)
        for j, r in enumerate(rounds):
            tk = r['targets'][0]
            aim_kind = 'aim' if (j % 3 != 1) else 'aim_front'
            sd_ = 1 if (j + (side0 > 0)) % 2 else -1
            if r['kind'] == 'final':
                shots.append((r['t_aim'], 'aim', {'r': j, 'side': sd_}))
                shots.append((r['t_aim'] + r['t_turn'] + 0.15, 'aim_front', {'r': j, 'side': -sd_}))
            else:
                shots.append((r['t_aim'], aim_kind, {'r': j, 'side': sd_}))
            fl = styles[j % len(styles)]
            if len(r['t_fire']) > 1 or r['sub'] == 'ricochet':
                fl = 'pair'
            if r['kind'] == 'miss':
                fl = 'behind'
            t_fire = r['t_fire'][0]
            shots.append((t_fire + (1.0 / FPS if fl == 'chase' else 0.0), 'flight_' + fl, {'r': j}))
            t_imp = r['t_impact']
            if fl != 'pair':
                shots.append((max(t_fire + 0.45, t_imp - 0.32), 'impact', {'r': j, 'low': (j % 2 == 1) or r['kind'] == 'final'}))
            for (ti, tag) in r['hits']:
                fsh = int(ti * FPS)
                big = 0.22 if tag >= 0 else 0.12
                for q in range(18):
                    if 0 <= fsh + q < Fv:
                        shake[fsh + q] = max(shake[fsh + q], big * (1 - q / 18.0) ** 2)
        shots.sort(key=lambda s: s[0])
        # replay + win
        segs = sim['seg']
        v_rep0, v_rep1, s_rep0, s_rep1, _ = segs[1]
        v_win0 = segs[2][0]
        # occluder (blocks) state per sim frame, updated incrementally
        rf, ri_, rx, rq = sim['rec_f'], sim['rec_i'], sim['rec_x'], sim['rec_q']
        nb = sim['nbody']
        cur_x = np.zeros((nb, 3))
        cur_R = np.tile(np.eye(3), (nb, 1, 1))
        exists = np.zeros(nb, bool)
        order_f = np.argsort(rf, kind='stable')
        ptr = [0]
        sph = sim['sph']

        def advance(fr):
            while ptr[0] < len(order_f) and rf[order_f[ptr[0]]] <= fr:
                j = order_f[ptr[0]]
                b = ri_[j]
                cur_x[b] = rx[j]
                cur_R[b] = quat_to_mat(rq[j:j + 1].astype(np.float64))[0]
                exists[b] = True
                ptr[0] += 1

        lay = sim['trees']
        tX = np.array([[x, h * 0.5, z] for (x, z, h, pine) in lay['trees']] + [[x, sz * 0.5, z] for (x, z, sz) in lay['rocks']])
        tH = np.array([[0.36 * h, 0.5 * h, 0.36 * h] for (x, z, h, pine) in lay['trees']] + [[sz, sz * 0.6, sz] for (x, z, sz) in lay['rocks']])
        tR = np.tile(np.eye(3), (len(tX), 1, 1))

        def boxes(exclude_tag=None):
            m = exists & ~sph
            if exclude_tag is not None:
                ids = towers[exclude_tag]['ids']
                m = m.copy()
                m[ids] = False
            idx = np.where(m)[0]
            return (np.concatenate([cur_x[idx], tX]), np.concatenate([cur_R[idx], tR]), np.concatenate([half[idx], tH]))

        def ok_cam(c, look_pts, exclude_tag=None, need=0.67):
            if c[1] < 0.45:
                return False
            Xo, Ro, Ho = boxes(exclude_tag)
            if _inside_obbs(c, Xo, Ro, Ho, 2.8):
                return False
            X, R, H = boxes(None)
            if _inside_obbs(c, X, R, H, 1.2):
                return False
            if np.linalg.norm(c[[0, 2]]) < 3.6 and c[1] < 4.2:       # inside the cannon
                return False
            Xe, Re, He = boxes(exclude_tag)
            vis = 0
            for p in look_pts:
                if not _ray_obbs(c, p, Xe, Re, He, 0.02).any():
                    vis += 1
            return vis >= need * len(look_pts)

        def tower_pts(k, frac=(0.35, 0.7, 1.0)):
            tw = towers[k]
            return [tw['pos'] + np.array([0, tw['height'] * f_, 0]) for f_ in frac]

        def ball_pos(b):
            if exists[b]:
                return cur_x[b].copy()
            return None

        state = {'shot': None, 'data': None, 'pos': None, 'tgt': None, 'fix': None}
        si = 0
        cp = ct = None
        for vf in range(Fv):
            vt = vf / FPS
            if vt < T:
                mode, st = 'live', vt
            elif vt < v_rep1:
                mode, st = 'replay', s_rep0 + (vt - v_rep0) * REPLAY_RATE
            else:
                mode, st = 'win', T
            fr = min(int(st * FPS + 1e-6), sim['F'] - 1)
            advance(fr)
            if mode == 'live':
                cut = False
                while si < len(shots) and shots[si][0] <= st + 1e-6:
                    state['shot'], state['data'] = shots[si][1], shots[si][2]
                    state['fix'] = None
                    si += 1
                    cut = True
                kind, data = state['shot'], state['data']
                want, look, fov, kpos = None, None, 52.0, 0.0
                if kind == 'intro':
                    a = data['a0'] + data['dir'] * 0.55 * (st / INTRO)
                    rr = 9.5 - 1.2 * (st / INTRO)
                    want = np.array([math.sin(a) * rr, 2.3 + 0.5 * (st / INTRO), math.cos(a) * rr])
                    look = np.array([0.0, 3.4, Rarc * 0.5])
                    fov = 58.0
                elif kind in ('aim', 'aim_front'):
                    r = rounds[data['r']]
                    tk = r['targets'][0]
                    yaw, pitch, rec_, ch = self._cannon_state(st)
                    d = np.array([math.sin(yaw), 0.0, math.cos(yaw)])
                    rgt = np.array([d[2], 0.0, -d[0]])
                    tt = towers[tk]
                    tpt = tt['pos'] + np.array([0, tt['height'] * 0.55, 0])
                    if state['fix'] is None:
                        cands = []
                        for sd in (data['side'], -data['side']):
                            if kind == 'aim':
                                cands.append(('aim', sd))
                            else:
                                cands.append(('aim_front', sd))
                        cands += [('aim', data['side']), ('aim', -data['side'])]
                        chosen = None
                        for (kd, sd) in cands:
                            c, lk = self._aim_cam(kd, sd, d, rgt, tpt)
                            pts = [tpt, PIVOT + d * 2.0] if kd == 'aim' else [PIVOT + np.array([0, 0.5, 0]), PIVOT + d * 2.8]
                            if ok_cam(c, pts, exclude_tag=(tk if kd == 'aim' else None), need=0.99):
                                chosen = (kd, sd)
                                break
                        state['fix'] = chosen or ('aim', data['side'])
                    kd, sd = state['fix']
                    want, look = self._aim_cam(kd, sd, d, rgt, tpt)
                    fov = 50.0 if kd == 'aim' else 50.0
                    kpos = 5.0
                elif kind and kind.startswith('flight_'):
                    r = rounds[data['r']]
                    fl = kind[7:]
                    b = r['balls'][0]
                    bp = ball_pos(b)
                    tk = r['targets'][0]
                    tt = towers[tk]
                    tpt = tt['pos'] + np.array([0, tt['height'] * 0.5, 0])
                    if fl == 'chase' and bp is None:
                        bp = np.array(r['M'][0], np.float64)
                    if fl == 'chase' and bp is not None:
                        v0 = r['v0'][0]
                        vd = normalize(np.array([v0[0], 0.0, v0[2]]))
                        rgt = np.array([vd[2], 0.0, -vd[0]])
                        tf = st - r['t_fire'][0]
                        lead = min(1.0, max(0.0, tf / max(0.3, r['t_impact'] - r['t_fire'][0])))
                        want = bp - vd * (4.6 + 0.8 * lead) + np.array([0, 1.5, 0]) + rgt * 0.9
                        look = bp * (1 - 0.45 * lead) + tpt * (0.45 * lead) + vd * 2.0
                        fov = 60.0
                        if state['fix'] is None:
                            state['fix'] = 'chase' if ok_cam(want, [tpt], exclude_tag=tk, need=1.0) else 'side'
                        if state['fix'] == 'chase':
                            kpos = 14.0
                        else:
                            fl = 'side'
                    if fl in ('side', 'behind', 'pair') or want is None:
                        tks = r['targets']
                        if state['fix'] is None or isinstance(state['fix'], str):
                            # high behind the cannon, looking down the line of fire (portrait friendly: the shot goes
                            # away from the camera, cannon at the bottom, target(s) in the middle)
                            tp = np.mean([towers[q]['pos'] + np.array([0, towers[q]['height'] * 0.5, 0]) for q in tks], 0)
                            dirv = normalize(np.array([tp[0], 0.0, tp[2]]))
                            perp = np.array([dirv[2], 0, -dirv[0]])
                            chosen = None
                            b0 = 8.5
                            if len(tks) > 1:
                                pa, pb = towers[tks[0]]['pos'], towers[tks[1]]['pos']
                                chord = float(np.linalg.norm(pa - pb)) + 3.0
                                depth = float(np.dot((pa + pb) / 2, dirv))
                                b0 = max(8.5, chord / 0.42 - depth)
                            for (back, up, sd) in ((b0, 5.2 + 0.12 * b0, 1), (b0, 5.2 + 0.12 * b0, -1), (b0 * 0.8, 7.5, 1), (b0 + 2, 4.0, -1)):
                                c = PIVOT - dirv * back + np.array([0, up, 0]) + perp * sd * 1.2
                                pts = [towers[q]['pos'] + np.array([0, towers[q]['height'] * 0.6, 0]) for q in tks]
                                if ok_cam(c, pts, exclude_tag=None, need=0.99):
                                    chosen = (c, PIVOT + (tp - PIVOT) * 0.62 + np.array([0, 0.6, 0]))
                                    break
                            if chosen is None:
                                c = PIVOT - dirv * 9.0 + np.array([0, 9.0, 0])
                                chosen = (c, PIVOT + (tp - PIVOT) * 0.6)
                            state['fix'] = chosen
                        want, look = state['fix']
                        fov = 54.0
                        kpos = 0.0
                elif kind == 'impact':
                    r = rounds[data['r']]
                    tk = r['targets'][0]
                    tt = towers[tk]
                    aim = np.array(r['aims'][0], np.float64)
                    if state['fix'] is None:
                        state['fix'] = self._impact_cam(tt, aim, r['M'][0], data['low'], tk, ok_cam, rng)
                    c0, lk, fv = state['fix']
                    if r['kind'] == 'miss':
                        lk = (tt['pos'] + aim) / 2 + np.array([0, 1.4, 0])
                    a = st - r['t_impact'] + 0.32
                    want = c0 + (lk - c0) * min(0.12, 0.03 * a)
                    look = lk
                    fov = fv
                    kpos = 0.0
                if want is None:
                    want, look = center + np.array([0, 14.0, -Rarc * 1.6]), center
                if cut or cp is None or kpos <= 0:
                    cp, ct = np.array(want, np.float64), np.array(look, np.float64)
                else:
                    cp = damp(cp, want, kpos, 1.0 / FPS)
                    ct = damp(ct, look, kpos * 1.3, 1.0 / FPS)
                sh = shake[vf] if vf < len(shake) else 0.0
                jit = np.array([math.sin(vt * 47.0), math.sin(vt * 59.0 + 1.3), math.sin(vt * 53.0 + 2.1)]) * sh
                out_p[vf], out_t[vf], out_f[vf] = cp + jit, ct + jit * 0.6, fov
            elif mode == 'replay':
                r = rounds[-1]
                tk = r['targets'][0]
                tt = towers[tk]
                if state.get('rep') is None:
                    aim = np.array(r['aims'][0], np.float64)
                    c0, lk, fv = self._impact_cam(tt, aim, r['M'][0], False, tk, ok_cam, rng, prefer_other=True, far=1.25)
                    state['rep'] = (c0, lk, fv)
                c0, lk, fv = state['rep']
                a = (vt - v_rep0) / max(0.1, v_rep1 - v_rep0)
                ctr = tt['pos'] + np.array([0, 0, 0])
                off = c0 - ctr
                ang = 0.25 * a
                off2 = rot_y(ang) @ off
                out_p[vf], out_t[vf], out_f[vf] = ctr + off2, lk, fv - 4 * a
            else:
                w = sim['winner']
                tt = towers[w]
                if state.get('win') is None:
                    top = self._win_top(tt)
                    base_d = normalize(np.array([-tt['pos'][0], 0.0, -tt['pos'][2]]))
                    chosen = None
                    for da in (0.0, 0.5, -0.5, 1.0, -1.0, 1.6, -1.6):
                        dd = rot_y(da) @ base_d
                        c = top + dd * 7.6 + np.array([0, -2.4, 0])
                        c[1] = max(c[1], 1.0)
                        if ok_cam(c, [top, tt['pos'] + np.array([0, tt['top'] * 0.5, 0])], exclude_tag=w, need=1.0):
                            chosen = da
                            break
                    state['win'] = (top, base_d, 0.0 if chosen is None else chosen)
                top, base_d, da = state['win']
                a = (vt - v_win0) / WIN_T
                dd = rot_y(da + 0.5 * a - 0.25) @ base_d
                c = top + dd * (7.8 - 0.8 * a) + np.array([0, -2.4 + 0.3 * a, 0])
                c[1] = max(c[1], 1.0)
                out_p[vf], out_t[vf], out_f[vf] = c, top + np.array([0, 0.3, 0]), 54.0
        return {'pos': out_p.astype(np.float32), 'tgt': out_t.astype(np.float32), 'fov': out_f.astype(np.float32)}

    def _win_top(self, tt):
        """centre of the winner's flag cloth (top of the post) at the end of the battle"""
        X, R, ex = self._poses(self.sim['T'])
        p = X[tt['post']] + R[tt['post']] @ np.array([0.6, POST_H / 2 - 0.45, 0])
        return np.array([p[0], max(1.6, p[1]), p[2]])

    def _aim_cam(self, kind, sd, d, rgt, tpt):
        if kind == 'aim':
            c = PIVOT - d * 7.2 + np.array([0, 2.6, 0]) + rgt * 1.9 * sd
            look = PIVOT + (tpt - PIVOT) * 0.62 + np.array([0, 0.4, 0])
        else:
            c = PIVOT + d * 8.6 + rgt * 5.2 * sd + np.array([0, -0.85, 0])
            look = PIVOT + d * 1.2 + np.array([0, 0.9, 0])
        return c, look

    def _impact_cam(self, tt, aim, muzzle, low, tk, ok_cam, rng, prefer_other=False, far=1.0):
        """fixed camera beside the target tower (perpendicular to the shot), validated"""
        base = tt['pos']
        H = tt['height']
        far = far * max(1.0, tt['width'] / 3.4)
        shot = normalize(np.array([aim[0] - muzzle[0], 0.0, aim[2] - muzzle[2]]))
        perp = np.array([shot[2], 0.0, -shot[0]])
        outward = normalize(np.array([base[0], 0.0, base[2]]))
        sides = [1, -1]
        if prefer_other:
            sides = [-1, 1]
        cands = []
        for ang in (0.0, 0.35, -0.35, 0.7, -0.7):
            for sd in sides:
                dirv = rot_y(ang * sd) @ (perp * sd)
                dirv = normalize(dirv - shot * 0.55)
                if low:
                    cands.append((base + dirv * (7.0 + 0.2 * H) * far + np.array([0, 0.9, 0]), base + np.array([0, H * 0.52, 0]), 60.0))
                cands.append((base + dirv * (8.8 + 0.25 * H) * far + np.array([0, 2.4 + 0.15 * H, 0]), base + np.array([0, H * 0.42, 0]), 52.0))
        look_pts = [base + np.array([0, H * 0.3, 0]), base + np.array([0, H * 0.8, 0]), aim - shot * 2.5]
        for (c, lk, fv) in cands:
            if ok_cam(c, look_pts, exclude_tag=tk, need=0.67):
                return c, lk, fv
        c, lk, fv = cands[0]
        return c + np.array([0, 2.0, 0]), lk, fv

    # ------------------------------------------------------------------ sound + commentary
    def _sound_and_lines(self, sim, story):
        tr = self.tr
        P = sim['players']
        nm = lambda k: P[k]['name']
        towers = sim['towers']
        rounds = sim['rounds']
        T = sim['T']
        ev, lines = [], []
        n = len(P)
        # intro + countdown
        lines.append((0.15, tr('%d towers. One cannon!' % n, '%d башен. Одна пушка!' % n, '%d мұнара. Бір зеңбірек!' % n), 3))
        for k in range(3):
            ev.append(sfx(0.9 + 0.5 * k, 'countdown_beep', gain_db=-6))
        ev.append(sfx(INTRO, 'go_horn', gain_db=-6))
        ev.append(sfx(0.0, 'wind', gain_db=-22, duration=round(sim['duration'], 2)))
        fx_by_shot = {}
        for (t, kind, p, ex) in sim['fx']:
            fx_by_shot.setdefault(ex.get('shot'), []).append((t, kind, p, ex))
        n_alive = n
        said_out = set()
        for j, r in enumerate(rounds):
            ta = r['t_aim']
            tk = r['targets'][0]
            kind = r['kind']
            # turning ticks
            t_turn_end = ta + r['t_turn']
            tt = ta + 0.05
            while tt < t_turn_end - 0.05:
                ev.append(sfx(tt, 'tick', gain_db=-17, pitch=1.15 + 0.1 * math.sin(tt * 9)))
                tt += 0.085
            # charge whine + fire
            for i_f, tf in enumerate(r['t_fire']):
                c0 = t_turn_end if i_f == 0 else tf - 0.22
                dur = max(0.25, tf - c0)
                ev.append(sfx(c0, 'engine', gain_db=-15, duration=round(dur + 0.05, 2), rpm=[(0, 1200), (dur, 7800)]))
                ev.append(sfx(tf, 'cannon', gain_db=-1))
                ev.append(sfx(tf + 0.01, 'explosion', gain_db=-9, pitch=1.2))
                ev.append(sfx(tf + 0.12, 'whoosh', gain_db=-6))
            if kind == 'final':
                ev.append(sfx(ta + 0.1, 'drumroll', gain_db=-9, duration=round(r['t_fire'][0] - ta - 0.1, 2)))
            # commentary for the round
            if kind == 'final':
                lines.append((ta + 0.05, tr('Final shot! Target: %s!' % nm(tk), 'Последний выстрел! Цель — %s!' % nm(tk),
                                            'Соңғы ату! Нысана — %s!' % nm(tk)), 3))
            elif kind == 'double':
                a, b = r['targets'][0], r['targets'][1]
                if r['sub'] == 'ricochet':
                    lines.append((ta + 0.05, tr('Round %d! Target: %s!' % (r['k'], nm(a)), 'Раунд %d! Цель — %s!' % (r['k'], nm(a)),
                                                '%d-раунд! Нысана — %s!' % (r['k'], nm(a))), 3))
                else:
                    lines.append((ta + 0.05, tr('Double shot! %s and %s!' % (nm(a), nm(b)), 'Двойной выстрел! %s и %s!' % (nm(a), nm(b)),
                                                'Қос ату! %s пен %s!' % (nm(a), nm(b))), 3))
            elif kind == 'duel_save':
                lines.append((ta + 0.05, tr('Final duel! Target: %s!' % nm(tk), 'Финальная дуэль! Цель — %s!' % nm(tk),
                                            'Финалдық жекпе-жек! Нысана — %s!' % nm(tk)), 3))
            else:
                lines.append((ta + 0.05, tr('Round %d! Target: %s!' % (r['k'], nm(tk)), 'Раунд %d! Цель — %s!' % (r['k'], nm(tk)),
                                            '%d-раунд! Нысана — %s!' % (r['k'], nm(tk))), 3))
            # impacts
            for (t, fk, p, ex) in fx_by_shot.get(j, []):
                if fk == 'blast':
                    ev.append(sfx(t, 'heavy_impact', gain_db=-2, pan=float(np.clip(p[0] / 15, -0.8, 0.8))))
                    ev.append(sfx(t + 0.01, 'explosion' if ex.get('big') else 'impact', gain_db=-5))
                    ev.append(sfx(t + 0.05, 'wood_break', gain_db=-6, pitch=0.9))
                    ev.append(sfx(t + 0.1, 'rumble', gain_db=-10, duration=1.6))
                elif fk == 'dirt':
                    ev.append(sfx(t, 'thud', gain_db=-2))
                    ev.append(sfx(t + 0.01, 'impact', gain_db=-6, pitch=0.8))
                elif fk == 'ricochet':
                    ev.append(sfx(t + 0.02, 'boing', gain_db=-10, pitch=0.7))
                    ev.append(sfx(t + 0.05, 'swoosh', gain_db=-6))
            hits = r['hits']
            hit_targets = set(tag for (t, tag) in hits)
            t_imp = r['t_impact']
            outs = [k for k in r['outs']]
            if r['sub'] == 'ricochet' and len(set(r['targets']) & hit_targets) == 2:
                lines.append((t_imp + 0.05, tr('Ricochet! Two towers hit!', 'Рикошет! Две башни!', 'Рикошет! Екі мұнара!'), 3))
            elif kind == 'miss' or not (set(r['targets']) & hit_targets):
                lines.append((t_imp + 0.05, tr('Missed!', 'Мимо!', 'Тимей кетті!'), 2))
                ev.append(sfx(t_imp + 0.15, 'crowd_aah', gain_db=-11))
            elif outs or kind not in ('save', 'duel_save', 'save_fort'):
                lines.append((t_imp + 0.05, tr('Direct hit!', 'Прямое попадание!', 'Дәл тиді!'), 1 if outs else 2))
            # eliminations of this round
            for k in outs:
                te = sim['elim_t'][k]
                said_out.add(k)
                n_alive -= 1
                lines.append((te + 0.05, tr('%s is OUT!' % nm(k), 'Вылет: %s!' % nm(k), '%s ойыннан шықты!' % nm(k)), 3))
                ev.append(sfx(te, 'elimination', gain_db=-7))
                ev.append(sfx(te + 0.08, 'crowd_aah', gain_db=-9))
            if not outs and kind in ('save', 'duel_save', 'save_fort') and tk in hit_targets:
                if towers[tk]['fort']:
                    lines.append((t_imp + 0.75, tr('The fortress holds!', 'Крепость держит удар!', 'Қамал төтеп берді!'), 3))
                else:
                    lines.append((t_imp + 0.75, tr('%s is still standing!' % nm(tk), '%s — башня ещё стоит!' % nm(tk),
                                                  '%s мұнарасы әлі тұр!' % nm(tk)), 3))
                ev.append(sfx(t_imp + 0.7, 'cheer', gain_db=-13))
            if outs and 2 <= n_alive <= 3 and j < len(rounds) - 1:
                te = max(sim['elim_t'][k] for k in outs)
                lines.append((te + 1.4, tr('Only %d left!' % n_alive, 'Осталось всего %d!' % n_alive, 'Тек %d қалды!' % n_alive), 2))
        # falling blocks: crunchy sounds (throttled), dust thuds
        bins = {}
        mat = sim['mat']
        for (t, a, b, sp, p) in story['events_raw']:
            if t > T or sp < 2.6:
                continue
            key = int(t * 6)
            if key not in bins or bins[key][1] < sp:
                bins[key] = (t, sp, a, p)
        for key, (t, sp, a, p) in sorted(bins.items()):
            if a < len(mat) and a >= 0:
                name = 'wood_break' if mat[a] == MAT['wood'] else ('block_break' if sp > 3.5 else 'thud')
            else:
                name = 'thud'
            ev.append(sfx(t, name, gain_db=-20 + min(9.0, sp * 1.3), pan=float(np.clip(p[0] / 18, -0.8, 0.8)),
                          pitch=0.85 + 0.3 * ((key * 37) % 10) / 10.0))
        # replay + winner
        seg = sim['seg']
        v0, v1, s0, s1, _ = seg[1]
        w = sim['winner']
        lines.append((v0 + 0.1, tr('Slow motion replay!', 'Повтор в замедлении!', 'Баяу қайталау!'), 2))
        ev.append(sfx(v0, 'swoosh', gain_db=-6, pitch=0.7))
        t_rep_imp = v0 + (sim['t_fin'] - s0) / REPLAY_RATE
        ev.append(sfx(t_rep_imp, 'heavy_impact', gain_db=-2, pitch=0.6))
        ev.append(sfx(t_rep_imp + 0.02, 'explosion', gain_db=-6, pitch=0.55))
        ev.append(sfx(t_rep_imp + 0.1, 'rumble', gain_db=-9, duration=2.0))
        vw = seg[2][0]
        ev.append(sfx(vw + 0.05, 'victory', gain_db=-5))
        ev.append(sfx(vw + 0.1, 'cheer', gain_db=-7))
        ev.append(sfx(vw + 0.6, 'fanfare', gain_db=-9))
        lines.append((vw + 0.15, tr('%s WINS!' % nm(w), 'Победитель — %s!' % nm(w), '%s жеңді!' % nm(w)), 3))
        ev.sort(key=lambda e: e['t'])
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    # ------------------------------------------------------------------ texts
    def title_text(self):
        n = len(self.sim['players']) if self.sim else int(self.cfg.get('count', 8))
        if self.cfg.get('title'):
            return (self.cfg['title'], None)
        if self.cfg.get('giant'):
            return (self.tr('CAN THE FORTRESS SURVIVE?', 'УСТОИТ ЛИ КРЕПОСТЬ?', 'ҚАМАЛ ТӨТЕП БЕРЕ МЕ?'),
                    self.tr('%d towers · 1 giant cannon' % n, '%d башен · 1 гигантская пушка' % n, '%d мұнара · 1 алып зеңбірек' % n))
        mode = self.cfg.get('participant_mode')
        top = self.tr('WHICH TOWER SURVIVES?', 'ЧЬЯ БАШНЯ УСТОИТ?', 'ҚАЙ МҰНАРА АМАН ҚАЛАДЫ?')
        if mode == 'names':
            return (top, self.tr('Names from your comments', 'Имена из ваших комментариев', 'Пікірлеріңіздегі есімдер'))
        if mode == 'colors':
            return (self.tr('WHICH COLOR SURVIVES?', 'КАКОЙ ЦВЕТ УСТОИТ?', 'ҚАЙ ТҮС АМАН ҚАЛАДЫ?'),
                    self.tr('%d towers · 1 cannon' % n, '%d башен · 1 пушка' % n, '%d мұнара · 1 зеңбірек' % n))
        return (top, self.tr('%d countries · 1 cannon' % n, '%d стран · 1 пушка' % n, '%d ел · 1 зеңбірек' % n))

    def cta_text(self):
        if self.cfg.get('cta'):
            return self.cfg['cta']
        mode = self.cfg.get('participant_mode')
        if mode == 'names':
            return self.tr('Comment your name to get a tower!', 'Напиши своё имя — получишь башню!', 'Есіміңді жаз — мұнара аласың!')
        if mode == 'colors':
            return self.tr('Which color next? Comment!', 'Какой цвет следующий? Пиши!', 'Келесі қай түс? Пікірге жаз!')
        return self.tr('Comment your country for the next battle!', 'Напиши свою страну для следующей битвы!',
                       'Келесі шайқасқа еліңді жаз!')

    # ================================================================== render setup (every worker)
    def setup(self):
        sim = self.sim
        self._prep_tracks()
        from nbs3d import assets
        nb = sim['nbody']
        half = sim['half']
        col = sim['col']
        mat = sim['mat']
        self.block_mesh = []
        self._bverts = []
        for b in range(nb):
            if sim['sph'][b]:
                self.block_mesh.append(None)
                continue
            if mat[b] == MAT['post']:
                pole = cylinder(0.065, 2 * half[b][1], 8, (236, 236, 242))
                knob = icosphere(0.13, 1, (255, 205, 60)).moved(0, half[b][1] + 0.08, 0)
                self.block_mesh.append(merge([pole, knob]))
            else:
                self.block_mesh.append(_block_mesh(half[b], tuple(int(c) for c in col[b])))
        self.ball_mesh = [icosphere(BALL_R, 2, (46, 48, 56)), icosphere(BALL_R, 1, (46, 48, 56))]
        # flags
        self.cloth = []
        for k, p in enumerate(sim['players']):
            img = None
            if p.get('flag'):
                try:
                    img = assets.flag_rect(p['flag'])
                except Exception:
                    img = None
            w, h = (1.25, 0.84) if img is not None else (1.35, 0.8)
            m = _cloth(img, tuple(int(c) for c in p['color']), w, h, img is None)
            self.cloth.append((m, m.V.copy(), w))
        tt, car, bar, ring = _cannon_meshes()
        self.can_tt, self.can_car, self.can_bar, self.can_ring = tt, car, bar, ring
        # scenery
        rs = np.random.default_rng(sim['scenery_seed'])
        deco = []
        lay = sim['trees']
        for k, (x, z, h, pine) in enumerate(lay['trees']):
            m = props3d.tree_pine(h, seed=k) if pine else props3d.tree_round(h, seed=k)
            deco.append(Obj(m, pos=(x, 0, z), outline=True))
        for k, (x, z, sz) in enumerate(lay['rocks']):
            deco.append(Obj(props3d.rock(sz, seed=k), pos=(x, 0, z), outline=True))
        for k in range(9):
            a = k / 9 * 2 * math.pi + rs.uniform(-0.2, 0.2)
            rad = 190 + rs.uniform(-20, 20)
            deco.append(Obj(props3d.mountain(rs.uniform(55, 85), rs.uniform(40, 70), seed=k),
                            pos=(math.cos(a) * rad, 0, math.sin(a) * rad), outline=False, shadow=False))
        self.deco = deco
        # explosion / dust bursts rebuilt from the fx log
        self.bursts = []
        P = sim['players']
        for (t, kind, p, ex) in sim['fx']:
            p = np.asarray(p, np.float64)
            if kind == 'blast':
                tag = ex.get('tag', -1)
                cc = tuple(int(c) for c in P[tag]['color']) if 0 <= tag < len(P) else (200, 200, 200)
                cols = (cc, _mix(cc, (255, 255, 255), 0.4), (150, 120, 90), (230, 230, 230))
                self.bursts.append(('cubes', Burst(t, p, n=26, speed=8.0, spread=1.2, up=0.55, life=1.6, seed=int(t * 100) % 9973,
                                                   floor_y=0.0, colors=cols, size=0.2, kind='cube', drag=0.8), t, 1.6))
                self.bursts.append(('dust', Burst(t, p, n=10, speed=3.2, spread=1.4, up=0.5, life=1.8, seed=int(t * 100) % 9973 + 1,
                                                  floor_y=0.2, size=0.6, drag=2.2), t, 1.8, (226, 214, 196), 0.6, 1.4))
                self.bursts.append(('fire', Burst(t, p, n=5, speed=2.2, spread=1.0, up=0.4, life=0.38, seed=int(t * 100) % 9973 + 2,
                                                  floor_y=0.0, size=0.7, drag=3.0), t, 0.4, (255, 170, 60), 0.85, 1.4))
            elif kind == 'dirt':
                self.bursts.append(('cubes', Burst(t, p, n=18, speed=6.0, spread=0.8, up=0.85, life=1.4, seed=int(t * 100) % 9973,
                                                   floor_y=0.0, colors=((120, 86, 52), (90, 140, 60), (150, 110, 70)), size=0.17,
                                                   kind='cube', drag=0.8), t, 1.4))
                self.bursts.append(('dust', Burst(t, p, n=12, speed=2.8, spread=1.5, up=0.7, life=1.7, seed=int(t * 100) % 9973 + 1,
                                                  floor_y=0.2, size=0.6, drag=2.2), t, 1.7, (190, 160, 120), 0.6, 1.8))
            elif kind == 'muzzle':
                d = np.asarray(ex.get('dir', (0, 0, 1)), np.float64)
                self.bursts.append(('dust', Burst(t, p + d * 0.4, n=12, speed=3.0, spread=1.0, up=0.3, life=1.5,
                                                  seed=int(t * 100) % 9973 + 3, floor_y=0.3, size=0.55, drag=2.5), t, 1.5,
                                    (235, 235, 238), 0.55, 2.2))
                self.bursts.append(('fire', Burst(t, p + d * 0.5, n=7, speed=3.5, spread=0.6, up=0.1, life=0.22,
                                                  seed=int(t * 100) % 9973 + 4, floor_y=0.0, size=0.6, drag=4.0), t, 0.25,
                                    (255, 190, 80), 0.95, 1.2))
        # landing dust of heavy blocks (from the raw contact events of the simulation is not kept -> use fx only)
        w = sim['winner']
        conf = ((255, 200, 60), (255, 70, 150), (60, 220, 255), (120, 255, 120), (255, 255, 255))
        self.win_top = None
        self._merged = {}
        self._mode, self._st, self._lt = 'live', 0.0, 0.0

    # ------------------------------------------------------------------ frame
    def _map(self, t):
        for (v0, v1, s0, s1, mode) in self.sim['seg']:
            if t < v1 or mode == 'win':
                if mode == 'live':
                    return mode, t, t
                if mode == 'win':
                    return mode, s0, max(0.0, t - v0)
                return mode, s0 + (t - v0) * REPLAY_RATE, t - v0
        return 'win', self.sim['T'], 0.0

    def frame(self, t):
        sim = self.sim
        mode, st, lt = self._map(t)
        self._mode, self._st, self._lt = mode, st, lt
        sky = sim['sky']
        light = Light(direction=(-0.45, 0.8, 0.35)) if sky == 'day' else Light(direction=(-0.6, 0.55, 0.5), color=(255, 225, 190),
                                                                                sky=(210, 200, 235), ambient=0.5)
        sc = Scene(sky=sky, ground=Ground(kind='grass', tile=6), fog=Fog(70, 260), light=light, outline_px=2.2)
        cams = sim['cam']
        fi = min(len(cams['pos']) - 1, int(t * FPS + 1e-6))
        k = t * FPS - int(t * FPS + 1e-6)
        j1 = min(len(cams['pos']) - 1, fi + 1)
        cut = np.linalg.norm(cams['pos'][j1] - cams['pos'][fi]) > 2.5
        kk = 0.0 if cut else k
        cpos = cams['pos'][fi] * (1 - kk) + cams['pos'][j1] * kk
        ctgt = cams['tgt'][fi] * (1 - kk) + cams['tgt'][j1] * kk
        cam = Camera(pos=cpos, target=ctgt, fov=float(cams['fov'][fi]))
        self._cam_now = cam
        self._nspr = 0
        sc.add(self.deco)
        self._add_cannon(sc, st)
        X, R, ex = self._poses(min(st, sim['T']))
        self._X, self._R, self._ex = X, R, ex
        self._add_blocks(sc, st, X, R, ex)
        self._add_fx(sc, st)
        if mode == 'win':
            self._add_confetti(sc, lt)
        self._cam = cam
        return sc, cam

    def _add_cannon(self, sc, st):
        yaw, pitch, rec, ch = self._cannon_state(st)
        Ry = rot_y(yaw)
        sc.add(Obj(self.can_tt, rot=Ry, outline=True, shadow=False, bias=0.8))
        sc.add(Obj(self.can_car, rot=Ry, outline=True, shadow=True))
        Rb = Ry @ rot_x(-pitch)
        bpos = PIVOT + Rb @ np.array([0, 0, -rec])
        sc.add(Obj(self.can_bar, pos=bpos, rot=Rb, outline=True, shadow=True))
        glow = ch ** 1.5
        tint = (0.35 + 0.65 * glow, 0.2 + 0.7 * glow ** 2, 0.15 + 0.3 * glow ** 3)
        sc.add(Obj(self.can_ring, pos=bpos, rot=Rb, outline=True, shadow=False, emissive=ch > 0.02, tint=tint if ch > 0.02 else (0.75, 0.62, 0.3)))
        if ch > 0.05:
            mz = bpos + Rb @ np.array([0, 0, MUZZLE - 0.05])
            self._sprite(sc, Sprite(mz, radius=0.3 + 0.45 * glow, color=(255, 140, 40), alpha=0.2 + 0.35 * glow, kind='glow'), 90.0)
        self._muzzle = bpos + Rb @ np.array([0, 0, MUZZLE])

    def _add_blocks(self, sc, st, X, R, ex):
        sim = self.sim
        fs = st * FPS
        towers = sim['towers']
        moved = self._first_move <= fs + 1.5
        mat = sim['mat']
        for k, tw in enumerate(towers):
            ids = tw['ids']
            still = ids[~moved[ids]]
            key = (k, len(still), int(still.sum()))
            o = self._merged.get(key)
            if o is None:
                if len(self._merged) > 160:
                    self._merged.clear()
                ms, gs = [], []
                pts = []
                for j, b in enumerate(still):
                    m = self.block_mesh[b]
                    ms.append(m.transformed(R=R[b], t=X[b]))
                    gs.append(np.full(len(m.F), (j * 7) % 15 + 1, np.int32))
                    if mat[b] != MAT['post']:
                        h = sim['half'][b]
                        c = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]) * h
                        pts.append(c @ R[b].T + X[b])
                if ms:
                    o = Obj(merge(ms), groups=np.concatenate(gs), outline=True, shadow=True,
                            shadow_pts=np.concatenate(pts) if pts else None)
                else:
                    o = False
                self._merged[key] = o
            if o:
                sc.add(o)
            mv = ids[moved[ids]]
            settled = mv[self._last_rec[mv] < fs - 1.5]
            if len(settled):
                near = np.linalg.norm(X[settled][:, [0, 2]] - tw['pos'][[0, 2]], axis=1) < tw['width'] * 0.5 + 2.6
                pile = settled[near]
            else:
                pile = settled
            if len(pile) > 1:
                key = ('pile', k, len(pile), int(pile.sum()), int(self._last_rec[pile].sum()))
                o = self._merged.get(key)
                if o is None:
                    ms, gs, pts = [], [], []
                    for j, b in enumerate(pile):
                        m = self.block_mesh[b]
                        ms.append(m.transformed(R=R[b], t=X[b]))
                        gs.append(np.full(len(m.F), (j * 7) % 15 + 1, np.int32))
                        if mat[b] != MAT['post']:
                            h = sim['half'][b]
                            c = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]) * h
                            pts.append(c @ R[b].T + X[b])
                    o = Obj(merge(ms), groups=np.concatenate(gs), outline=True, shadow=bool(pts),
                            shadow_pts=np.concatenate(pts) if pts else None)
                    self._merged[key] = o
                sc.add(o)
                single = np.setdiff1d(mv, pile)
            else:
                single = mv
            for b in single:
                if not ex[b]:
                    continue
                sc.add(Obj(self.block_mesh[b], pos=X[b], rot=R[b], outline=True, shadow=True))
            # flag cloth on the post
            p = tw['post']
            if ex[p]:
                self._add_cloth(sc, k, X[p], R[p], st, sim['half'][p][1])
        # balls
        for b in np.where(sim['sph'] & ex)[0]:
            d = float(np.linalg.norm(X[b] - self._cam_now.pos))
            sc.add(Obj(self.ball_mesh[0 if d < 18 else 1], pos=X[b], rot=R[b], outline=True, shadow=True, bias=-0.05))
            self._trail(sc, b, st)

    def _add_cloth(self, sc, k, p, Rp, st, hy):
        m, V0, w = self.cloth[k]
        V = V0.copy()
        xr = V[:, 0] / w
        ph = 7.5 * st + k * 1.7
        V[:, 2] = 0.11 * xr * np.sin(V[:, 0] * 3.4 - ph) + 0.03 * np.sin(V[:, 1] * 5.0 + ph * 0.7)
        V[:, 1] += -0.04 * xr * (1 + np.sin(ph * 0.5 + V[:, 0] * 2.0))
        V[:, 1] += hy - 0.06
        W = V @ Rp.T + p
        W[:, 1] = np.maximum(W[:, 1], 0.03)
        sc.add(Obj(m, verts=W - p, pos=p, rot=np.eye(3), outline=True, shadow=True, double=True))

    def _trail(self, sc, b, st):
        """smoke trail sprites behind a flying ball (positions read back from the recording)"""
        sim = self.sim
        s, e = self._tr[0][b], self._tr[1][b]
        rf = sim['rec_f']
        f0 = int(st * FPS)
        pts = []
        for q in range(1, 9):
            fq = f0 - q
            j = s + int(np.searchsorted(rf[s:e], fq, 'right')) - 1
            if j < s or j + 1 >= e or rf[j] != fq:
                break
            pts.append((q, sim['rec_x'][j].astype(np.float64)))
        if len(pts) < 2:
            return
        sp = float(np.linalg.norm(pts[0][1] - pts[-1][1]) / (len(pts) * 1.0 / FPS))
        if sp < 4.0:
            return
        bp = self._X[b]
        cam = getattr(self, '_cam_now', None)
        for q, p in pts:
            if np.linalg.norm(p - bp) < BALL_R * 2.2:
                continue
            if cam is not None:
                # puffs between the camera and the ball would veil it
                dc, db = np.linalg.norm(p - cam.pos), np.linalg.norm(bp - cam.pos)
                if dc < db:
                    continue
            a = 0.4 * (1 - q / 9.0)
            self._sprite(sc, Sprite(p, radius=0.26 + 0.05 * q, color=(240, 240, 240), alpha=a, kind='soft'), 70.0)

    def _sprite(self, sc, sp, maxpx=105.0):
        """add a sprite with its on-screen radius capped (big soft discs near the camera cost ~10 ms each at 2x SSAA)"""
        cam = self._cam_now
        d = sp.pos - cam.pos
        r_, u_, f_ = cam.basis()
        z = float(d @ f_)
        if z < 0.3:
            return False
        fy = 960.0 / math.tan(math.radians(cam.fov) / 2)
        px = sp.radius * fy / z
        if px > maxpx * 2.2:
            return False
        if px > maxpx:
            sp.radius *= maxpx / px
        if self._nspr >= 22:
            return False
        self._nspr += 1
        sc.add_sprite(sp)
        return True

    def _add_fx(self, sc, st):
        for item in sorted(self.bursts, key=lambda it: it[0] != 'fire'):
            kind, bu, t0, life = item[0], item[1], item[2], item[3]
            a = st - t0
            if a < 0 or a > life:
                continue
            if kind == 'cubes':
                o = bu.mesh_obj(st)
                if o is not None:
                    sc.add(o)
            else:
                color, alpha, grow = item[4], item[5], item[6]
                for sp in bu.sprites(st, color=color, alpha=alpha, grow=grow, kind='glow' if kind == 'fire' else 'soft'):
                    self._sprite(sc, sp)

    def _add_confetti(self, sc, lt):
        sim = self.sim
        if not hasattr(self, '_conf'):
            tt = sim['towers'][sim['winner']]
            X, R, ex = self._poses(sim['T'])
            top = X[tt['post']] + np.array([0, 1.4, 0])
            top[1] = max(top[1], 3.0)
            conf = ((255, 200, 60), (255, 70, 150), (60, 220, 255), (120, 255, 120), (255, 255, 255))
            self._conf = [Burst(0.05, top, n=140, speed=6.5, spread=1.4, up=0.9, life=4.5, seed=3, floor_y=0.0, colors=conf,
                                size=0.2, kind='confetti', drag=0.9),
                          Burst(1.5, top + np.array([0, 0.5, 0]), n=110, speed=5.5, spread=1.4, up=0.9, life=3.6, seed=4,
                                floor_y=0.0, colors=conf, size=0.2, kind='confetti', drag=0.9)]
        for b in self._conf:
            o = b.mesh_obj(lt)
            if o is not None:
                sc.add(o)

    # ================================================================== HUD
    def _project(self, pts, img):
        cam = self._cam
        r, u, f = cam.basis()
        fy = (img.height / 2) / math.tan(math.radians(cam.fov) / 2)
        d = np.asarray(pts, np.float64) - cam.pos
        z = d @ f
        x = img.width / 2 + (d @ r) * fy / np.maximum(z, 1e-3)
        y = img.height / 2 - (d @ u) * fy / np.maximum(z, 1e-3)
        return np.stack([x, y], 1), z

    def hud(self, img, t):
        from nbs3d import hud
        sim = self.sim
        mode, st, lt = self._mode, self._st, self._lt
        P = sim['players']
        n = len(P)
        u = img.width / 1080.0
        towers = sim['towers']
        elim_t = sim['elim_t']
        if mode == 'win':
            w = sim['winner']
            hud.winner(img, P[w]['name'], flag=P[w].get('flag'), color=P[w]['color'], k=min(1.0, lt / 0.45), lang=self.lang(), y=410)
            return
        if mode == 'live' and 0.9 <= st < INTRO:
            c = int((st - 0.9) / 0.5)
            hud.countdown(img, 3 - c, (st - 0.9 - 0.5 * c) / 0.5)
        fidx = min(len(sim['integ']) - 1, int(st * FPS))
        integ = sim['integ'][fidx]
        out_now = {k for k, te in elim_t.items() if te <= st + 1e-6}
        if mode == 'replay':
            hud.banner(img, self.tr('REPLAY', 'ПОВТОР', 'ҚАЙТАЛАУ'), y=250, k=min(1.0, lt / 0.3), size=80, color=(255, 90, 90),
                       sub=self.tr('slow motion', 'замедленно', 'баяу'))
            return
        if st >= INTRO + 0.2:
            # leaderboard: alive towers first (by integrity), then the eliminated ones (latest first)
            alive = sorted([k for k in range(n) if k not in out_now], key=lambda k: (-int(integ[k]), k))
            outs = sorted([k for k in out_now], key=lambda k: -elim_t[k])
            rows = []
            for k in alive + outs:
                o = k in out_now
                rows.append({'name': P[k]['name'], 'flag': P[k].get('flag'), 'color': P[k]['color'],
                             'value': (self.tr('OUT', 'ВЫЛЕТ', 'ШЫҚТЫ') if o else '%d%%' % int(integ[k])), 'out': o})
            kk = min(1.0, (st - INTRO - 0.2) / 0.5)
            hud.leaderboard(img, rows, xy=(28, 214), width=420, title=self.tr('TOWERS', 'БАШНИ', 'МҰНАРАЛАР'), max_rows=n,
                            k=kk, highlight=None, lang=self.lang(), row_h=48 if n > 7 else 52)
            left = n - len(out_now)
            hud.counter(img, self.tr('TOWERS LEFT', 'ОСТАЛОСЬ', 'ҚАЛДЫ'), left, (620 if self.lang() == 'en' else 700, 248),
                        color=(255, 255, 255), size=40)
        # round banner + target tag
        cur = None
        for r in sim['rounds']:
            if r['t_aim'] <= st < r['t_impact'] + 0.2:
                cur = r
        last_out = max([te for te in elim_t.values() if te <= st + 1e-6] + [-10.0])
        b0 = max(cur['t_aim'], last_out + 1.8) if cur is not None else 0.0
        if cur is not None and 0 <= st - b0 < 1.0 and st < cur['t_fire'][0]:
            kb = min(1.0, (st - b0) / 0.25)
            if cur['kind'] == 'final':
                hud.banner(img, self.tr('FINAL SHOT!', 'ПОСЛЕДНИЙ ВЫСТРЕЛ!', 'СОҢҒЫ АТУ!'), y=1010, k=kb, size=92, color=(255, 90, 90))
            elif cur['kind'] == 'duel_save':
                hud.banner(img, self.tr('FINAL DUEL', 'ФИНАЛЬНАЯ ДУЭЛЬ', 'ФИНАЛ ЖЕКПЕ-ЖЕГІ'), y=1010, k=kb, size=88)
            else:
                hud.banner(img, self.tr('ROUND %d' % cur['k'], 'РАУНД %d' % cur['k'], '%d-РАУНД' % cur['k']), y=1010, k=kb, size=96)
        if cur is not None and st < cur['t_impact'] + 0.1:
            tg = [k for k in cur['targets'] if k not in out_now]
            for k in tg:
                pp = self._X[towers[k]['post']] + np.array([0, towers[k]['post_y0'] * 0 + 1.4, 0])
                xy, z = self._project(pp[None], img)
                x, y = float(xy[0][0]), float(xy[0][1])
                if z[0] > 0.8 and -60 * u < x < img.width + 60 * u and 120 * u < y < img.height * 0.66:
                    x = min(max(x, 170 * u), img.width - 170 * u)
                    tw_ = hud.text_size(P[k]['name'], 32 * u)[0] / 2 + 50 * u
                    y = max(y, 400 * u)
                    if y < 720 * u and x - tw_ < 460 * u:
                        if x > 330 * u:
                            x = 460 * u + tw_
                        else:
                            y = 790 * u
                    hud.text(img, (x, y - 64 * u), self.tr('TARGET', 'ЦЕЛЬ', 'НЫСАНА'), 30, (255, 80, 80), anchor='mm', stroke=5)
                    hud.name_tag(img, (x, y), P[k]['name'], color=(255, 255, 255), bg=(215, 40, 50, 235), flag=P[k].get('flag'), size=32)
        # name tags over all standing towers during the intro / wide shots
        if mode == 'live' and st < INTRO + 0.4:
            placed = []
            for k in range(n):
                if k in out_now:
                    continue
                pp = self._X[towers[k]['post']] + np.array([0, 1.4, 0])
                xy, z = self._project(pp[None], img)
                x, y = float(xy[0][0]), float(xy[0][1])
                if z[0] < 1.0 or not (70 * u < x < img.width - 70 * u) or not (560 * u < y < img.height * 0.66):
                    continue
                for _ in range(4):
                    if any(abs(x - px) < 200 * u and abs(y - py) < 48 * u for px, py in placed):
                        y -= 52 * u
                placed.append((x, y))
                hud.name_tag(img, (x, y), P[k]['name'], flag=P[k].get('flag'), size=26)
        # OUT banners
        for k, te in sorted(elim_t.items(), key=lambda kv: kv[1]):
            if 0 <= st - te < 1.75:
                hud.banner(img, self.tr('OUT!', 'ВЫЛЕТ!', 'ШЫҚТЫ!'), y=980, k=min(1.0, (st - te) / 0.3), size=100,
                           color=(255, 80, 80), sub=P[k]['name'])
                break
