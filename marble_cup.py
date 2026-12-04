"""MARBLE CUP 3D - viral marble race of countries / names from the comments / colours on a procedurally generated
toy track (banked curves, drops, zig-zags, peg fields, spinning paddles, boost pads, spirals, jumps).
Every seed builds a different track, so every video is different."""
import math
import numpy as np

from nbs3d.math3d import normalize, rot_y, damp, orthonormalize
from nbs3d.mesh import Mesh, merge, box, cylinder, icosphere, paint_sphere_image, checker_paint, subdivide
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Light
from nbs3d.game import Game, sfx, interp_frames
from nbs3d.physics import SphereWorld, Burst
from nbs3d import props3d

W_TRACK = 3.6        # inner width of the channel (m)
H_WALL = 0.8         # visible wall height
H_COL = 1.9          # invisible collision wall height (keeps marbles inside)
THICK = 0.22
R_BALL = 0.33
PEG_R = 0.13
PADDLE_L = W_TRACK * 0.84
STEP = 0.5           # path resolution (m)
FPS = 30
INTRO = 3.0          # countdown before GO
PODIUM = 5.5
ROLL_DRAG = 0.18
FRICTION = 0.03
VMAX = 11.0          # speed limit (m/s) - keeps the race readable
SUBSTEPS = 3
BOOST = 4.5
SPEED_GUESS = 7.0    # m/s, first guess of the average speed (track length is then corrected)
CP_FRACS = (0.2, 0.35, 0.5, 0.65, 0.8)

FEATURE_LINES = {
    'drop': ('Huge drop!', 'Огромный обрыв!', 'Үлкен құлама!'),
    'pegs': ('Pinball zone!', 'Зона пинбола!', 'Пинбол аймағы!'),
    'paddle': ('Watch out for the spinner!', 'Осторожно, вертушка!', 'Абайла, айналғыш!'),
    'boost': ('Speed boost!', 'Ускорение!', 'Үдеу!'),
    'spiral': ('Into the spiral!', 'Входим в спираль!', 'Спиральға кірдік!'),
    'zigzag': ('Zig-zag time!', 'Зигзаги!', 'Зигзагтар!'),
    'jump': ('Jump!', 'Трамплин!', 'Секіріс!'),
}


def _smooth(a, k):
    a = np.asarray(a, np.float64)
    if k <= 0 or len(a) < 3:
        return a
    ker = np.ones(2 * k + 1) / (2 * k + 1)
    return np.convolve(np.pad(a, (k, k), mode='edge'), ker, mode='valid')


def _basis_up(u):
    """rotation whose Y column is u (for pegs standing on a tilted floor)"""
    u = normalize(np.asarray(u, np.float64))
    a = np.array([0, 0, 1.0]) if abs(u[2]) < 0.9 else np.array([1.0, 0, 0])
    x = normalize(np.cross(u, a))
    z = np.cross(x, u)
    return np.stack([x, u, z], 1)


def _frame(path, i):
    """local track frame at index i: x = right, y = up, z = backwards (right-handed)"""
    return np.stack([path['R'][i], path['U'][i], -path['F'][i]], 1)


# ---------------------------------------------------------------------- track generation
def _plan(rng, target_len):
    D, SL, BK, KIND, MOD = [], [], [], [], []
    feats = {'pegs': [], 'paddles': [], 'boosts': [], 'drops': [], 'modules': []}
    st = {'yaw': 0.0, 'mod': 0}

    def run(n, dyaw=0.0, slope=0.15, bank=0.0, kind='track'):
        for _ in range(int(max(1, round(n)))):
            D.append(dyaw)
            SL.append(slope)
            BK.append(bank)
            KIND.append(kind)
            MOD.append(st['mod'])
            st['yaw'] += dyaw
        st['yaw'] = math.atan2(math.sin(st['yaw']), math.cos(st['yaw']))

    def module(kind):
        st['mod'] += 1
        feats['modules'].append((len(D), kind))

    def turn(ang, R, slope, kind='track'):
        if abs(st['yaw'] + ang) > 1.9:
            ang = -ang
        n = max(2, int(abs(ang) * R / STEP))
        run(n, ang / n, slope, 0.3 * np.sign(ang), kind)

    module('start')
    run(28, 0.0, 0.2, 0.0, 'start')
    budget = {'spiral': 1 + int(target_len > 260), 'paddle': 2, 'pegs': 2, 'boost': 2, 'jump': 1, 'drop': 3}
    choices = ['curve', 'curve', 'scurve', 'drop', 'zigzag', 'pegs', 'paddle', 'boost', 'spiral', 'jump']
    last = 'start'
    while len(D) * STEP < target_len - 18:
        opts = [c for c in choices if c != last and budget.get(c, 99) > 0]
        if last == 'start':
            opts = [c for c in opts if c in ('curve', 'scurve', 'drop', 'zigzag')]
        m = str(rng.choice(opts))
        if m in budget:
            budget[m] -= 1
        last = m
        if m == 'curve':
            module('curve')
            turn(rng.uniform(0.7, 1.5) * (1 if rng.random() < 0.5 else -1), rng.uniform(9, 15), rng.uniform(0.13, 0.2))
        elif m == 'scurve':
            module('curve')
            s0 = 1 if rng.random() < 0.5 else -1
            turn(0.8 * s0, 10, 0.17)
            turn(-0.8 * s0, 10, 0.17)
        elif m == 'drop':
            module('drop')
            feats['drops'].append(len(D))
            run(rng.uniform(10, 16) / STEP, 0.0, rng.uniform(0.42, 0.58), 0.0, 'drop')
            run(10, 0.0, 0.1)
        elif m == 'zigzag':
            module('zigzag')
            k = int(rng.integers(3, 6))
            sg = 1 if rng.random() < 0.5 else -1
            for i in range(k):
                a = 0.75 * sg * (1 if i % 2 == 0 else -1) * (0.5 if i in (0, k - 1) else 1.0)
                turn(a, 6.5, 0.2, 'zigzag')
        elif m == 'pegs':
            module('pegs')
            run(12, 0.0, 0.18)
            a = len(D)
            run(16 / STEP, 0.0, 0.25, 0.0, 'pegs')
            feats['pegs'].append((a, len(D)))
        elif m == 'paddle':
            module('paddle')
            run(12, 0.0, 0.16)
            a = len(D)
            run(14 / STEP, 0.0, 0.14, 0.0, 'paddle')
            feats['paddles'].append(a + int(7 / STEP))
        elif m == 'boost':
            module('boost')
            run(12, 0.0, 0.12)
            a = len(D)
            run(12 / STEP, 0.0, 0.05, 0.0, 'boost')
            feats['boosts'].append((a, len(D)))
        elif m == 'spiral':
            module('spiral')
            ang = rng.uniform(3.6, 5.2) * (1 if rng.random() < 0.5 else -1)
            n = int(abs(ang) * 7.5 / STEP)
            run(n, ang / n, 0.21, 0.36 * np.sign(ang), 'spiral')
            if abs(st['yaw']) > 1.5:      # leave the spiral heading roughly forward again
                y = st['yaw']
                n2 = max(2, int(abs(y) * 9 / STEP))
                run(n2, -y / n2, 0.16, -0.3 * np.sign(y))
        elif m == 'jump':
            module('jump')
            run(8, 0.0, 0.35)
            run(6, 0.0, -0.16, 0.0, 'jump')
            run(10, 0.0, 0.45, 0.0, 'jump')
            run(8, 0.0, 0.15)
    module('final')
    run(18 / STEP, 0.0, 0.07, 0.0, 'final')
    finish_i = len(D)
    run(14 / STEP, 0.0, 0.0, 0.0, 'runout')
    run(6 / STEP, 0.0, -0.35, 0.0, 'runout')
    return D, SL, BK, KIND, MOD, feats, finish_i


def _integrate(D, SL, BK):
    n = len(D) + 1
    yaw = np.concatenate([[0.0], np.cumsum(D)])
    sl = _smooth(np.concatenate([SL, SL[-1:]]), 3)
    bk = _smooth(np.concatenate([BK, BK[-1:]]), 8)
    P = np.zeros((n, 3))
    for k in range(n - 1):
        a = math.atan(sl[k])
        d = np.array([math.sin(yaw[k] + D[k] * 0.5), 0.0, -math.cos(yaw[k] + D[k] * 0.5)])
        P[k + 1] = P[k] + d * STEP * math.cos(a) + np.array([0.0, -STEP * math.sin(a), 0.0])
    F = np.zeros_like(P)
    F[1:-1] = P[2:] - P[:-2]
    F[0] = P[1] - P[0]
    F[-1] = P[-1] - P[-2]
    F = normalize(F)
    R = normalize(np.cross(F, np.array([0, 1.0, 0])))
    U = normalize(np.cross(R, F))
    c, s = np.cos(bk)[:, None], np.sin(bk)[:, None]
    Ub = normalize(U * c + R * s)
    Rb = normalize(np.cross(F, Ub))
    return P, F, Ub, Rb


def _self_conflict(P):
    """True if two parts of the track (>= 15 m apart along it) come too close to each other."""
    n = len(P)
    idx = np.arange(0, n, 2)
    Q = P[idx]
    dh = np.linalg.norm(Q[:, None, [0, 2]] - Q[None, :, [0, 2]], axis=2)
    dv = np.abs(Q[:, None, 1] - Q[None, :, 1])
    far = np.abs(idx[:, None] - idx[None, :]) > int(15 / STEP)
    bad = far & (dh < W_TRACK + 1.2) & (dv < H_COL + 1.4)
    return bool(bad.any())


def build_path(seed, target_len):
    for attempt in range(40):
        rng = np.random.default_rng(seed * 1009 + attempt)
        D, SL, BK, KIND, MOD, feats, finish_i = _plan(rng, target_len)
        P, F, U, R = _integrate(D, SL, BK)
        if not _self_conflict(P):
            break
    KIND = KIND + KIND[-1:]
    MOD = MOD + MOD[-1:]
    P[:, 1] += -P[:, 1].min() + 1.0
    s = np.arange(len(P)) * STEP
    feats['checkpoints'] = [int(finish_i * x) for x in CP_FRACS]
    return {'P': P, 'F': F, 'U': U, 'R': R, 's': s, 'kind': KIND, 'mod': np.array(MOD), 'finish_i': finish_i,
            'feats': feats, 'L': float(s[-1])}


def _profile_vis():
    w, h, t = W_TRACK / 2, H_WALL, THICK
    pts = [(-w, h), (-w, h * 0.5), (-w, 0.0), (-w * 0.5, 0.0), (0.0, 0.0), (w * 0.5, 0.0), (w, 0.0), (w, h * 0.5), (w, h),
           (w + t, h), (w + t, -t), (-w - t, -t), (-w - t, h)]
    kinds = ['wall', 'wall', 'floor', 'floor', 'floor', 'floor', 'wall', 'wall', 'rim', 'outer', 'under', 'outer', 'rim']
    return pts, kinds


def _profile_col():
    w = W_TRACK / 2
    return [(-w, H_COL), (-w, 0.0), (-w * 0.5, 0.0), (0.0, 0.0), (w * 0.5, 0.0), (w, 0.0), (w, H_COL)]


def sweep_track(path, i0, i1, profile, closed, colors_fn=None, group_fn=None):
    P, U, R = path['P'], path['U'], path['R']
    prof = np.asarray(profile, np.float64)
    k = len(prof)
    idx = np.arange(i0, i1 + 1)
    V = (P[idx][:, None, :] + R[idx][:, None, :] * prof[None, :, 0:1] + U[idx][:, None, :] * prof[None, :, 1:2]).reshape(-1, 3)
    F, C, G = [], [], []
    segs = k if closed else k - 1
    for ii in range(i1 - i0):
        for j in range(segs):
            a = ii * k + j
            b = ii * k + (j + 1) % k
            c = (ii + 1) * k + j
            d = (ii + 1) * k + (j + 1) % k
            F += [[a, b, d], [a, d, c]]
            if colors_fn:
                col = colors_fn(i0 + ii, j)
                C += [col, col]
            if group_fn:
                g = group_fn(i0 + ii)
                G += [g, g]
    m = Mesh(V, F, np.array(C, np.float32) if C else (200, 200, 200))
    return m, (np.array(G, np.int32) if G else None)


def _peg_positions(path):
    """(position, track index) of every peg: rows of 2 and 1 alternating, 2 m apart (gaps >= 0.77 m > marble 0.66 m,
    open enough that 16 marbles never jam)"""
    out = []
    for (a, b) in path['feats']['pegs']:
        for ri, i in enumerate(range(a + 3, b - 2, 4)):
            xs = (-0.9, 0.9) if ri % 2 == 0 else (0.0,)
            for x in xs:
                out.append((path['P'][i] + path['R'][i] * x, i))
    return out


def _peg_mesh(path, p, i, color=(200, 200, 200)):
    # hexagonal post with a vertical EDGE facing uphill -> marbles are always deflected sideways, never parked on a flat face
    return cylinder(PEG_R, 0.9, 6, color, base_y=0.0).transformed(R=_frame(path, i), t=p)


class _Occluder:
    """Line-of-sight tests against the visible track (keeps cameras from looking through walls)."""
    def __init__(self, path):
        m, _ = sweep_track(path, 0, len(path['P']) - 1, _profile_vis()[0], True)
        T = m.V[m.F]
        self.A, self.B, self.C = T[:, 0], T[:, 1], T[:, 2]
        self.lo, self.hi = T.min(1), T.max(1)
        self.P, self.R, self.U = path['P'], path['R'], path['U']

    def blocked(self, o, p, margin=0.35):
        o = np.asarray(o, np.float64)
        d = np.asarray(p, np.float64) - o
        L = float(np.linalg.norm(d))
        if L < 1e-6:
            return False
        lo = np.minimum(o, o + d) - 0.05
        hi = np.maximum(o, o + d) + 0.05
        sel = np.where(np.all((self.hi >= lo) & (self.lo <= hi), axis=1))[0]
        if not len(sel):
            return False
        A = self.A[sel]
        e1, e2 = self.B[sel] - A, self.C[sel] - A
        h = np.cross(d, e2)
        a = np.einsum('ij,ij->i', e1, h)
        ok = np.abs(a) > 1e-12
        fa = 1.0 / np.where(ok, a, 1.0)
        sv = o - A
        u = fa * np.einsum('ij,ij->i', sv, h)
        q = np.cross(sv, e1)
        v = fa * (q @ d)
        t = fa * np.einsum('ij,ij->i', e2, q)
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-3) & (t < 1 - margin / L)
        return bool(hit.any())

    def inside(self, c, clearance=0.6):
        j = int(np.argmin(np.sum((self.P - c) ** 2, axis=1)))
        d = np.asarray(c) - self.P[j]
        x, y = d @ self.R[j], d @ self.U[j]
        return abs(x) < W_TRACK / 2 + THICK + clearance and -THICK - clearance < y < H_WALL + clearance

    def sees(self, cam, pts):
        b = sum(1 for p in pts if self.blocked(cam, p))
        return b <= (len(pts) - 1) // 2


# ---------------------------------------------------------------------- the game
class MarbleCup(Game):
    ID = 'marble_cup'
    NAME = 'Marble Cup 3D'
    NAME_RU = 'Гонка шаров 3D'
    DESC_RU = 'Шары с флагами стран или именами зрителей мчатся по огромной трассе: виражи, обрывы, вертушки, спираль. Кто победит?'
    ICON = '🔵'
    MUSIC = 'race'
    FORMATS = {
        'countries': {'name_ru': 'Какая страна победит?', 'name_en': 'Which country wins?',
                      'config': {'participant_mode': 'countries', 'count': 16, 'elimination': False}},
        'elimination': {'name_ru': 'На выбывание', 'name_en': 'Elimination race',
                        'config': {'participant_mode': 'countries', 'count': 16, 'elimination': True}},
        'names': {'name_ru': 'Имена из комментариев', 'name_en': 'Comment your name',
                  'config': {'participant_mode': 'names', 'count': 14, 'elimination': False}},
        'colors': {'name_ru': 'Цвета', 'name_en': 'Colours',
                   'config': {'participant_mode': 'colors', 'count': 10, 'elimination': False}},
    }
    DEFAULTS = {'duration': 42.0}

    # ------------------------------------------------------------------ simulation
    def simulate(self, log=None):
        cfg = self.cfg
        players = self.participants()
        seed = int(cfg.get('seed', 1))
        D = float(cfg.get('duration', 42.0))
        race_target = max(12.0, D - INTRO - PODIUM - 2.5)
        length = SPEED_GUESS * race_target
        best = None
        for attempt in range(3):
            path = build_path(seed, length)
            race = self._race(path, players, seed, race_target * 2.0 + 8, race_target)
            tw = race['winner_time']
            if tw is None:
                length *= 0.75
                best = best or (path, race)
                continue
            err = abs(tw - race_target) / race_target
            if best is None or best[1]['winner_time'] is None or err < abs(best[1]['winner_time'] - race_target) / race_target:
                best = (path, race)
            if err < 0.12:
                break
            length = path['s'][path['finish_i']] * race_target / tw
        path, race = best
        return self._direct(race, path, players)

    def _race(self, path, players, seed, max_t, race_target=30.0):
        n = len(players)
        elim = bool(self.cfg.get('elimination'))
        rng = np.random.default_rng(seed * 7 + 3)
        P, Fw, Up, Rt, S = path['P'], path['F'], path['U'], path['R'], path['s']
        fi = path['finish_i']
        e = len(P) - 1
        w = SphereWorld(restitution=0.3, friction=FRICTION, rolling_drag=ROLL_DRAG, air_drag=0.02, ball_restitution=0.55)
        kick = np.random.default_rng(seed * 13 + 1)
        col, _ = sweep_track(path, 0, e, _profile_col(), False)
        statics = [col, box(W_TRACK + 1, 2.6, 0.4).transformed(R=_frame(path, e), t=P[e] + Up[e] * 1.0),
                   box(W_TRACK + 1, 2.6, 0.4).transformed(R=_frame(path, 0), t=P[0] + Up[0] * 1.0)]
        pegs = _peg_positions(path)
        for p, i in pegs:
            statics.append(_peg_mesh(path, p, i))
        w.add_static_mesh(merge(statics), cell=1.5)
        paddles = []
        for k, i in enumerate(path['feats']['paddles']):
            c = P[i] + Up[i] * 0.3
            Rf = _frame(path, i)
            om = float((1.5 + 0.6 * rng.random()) * (1 if k % 2 == 0 else -1))
            paddles.append((c, Rf, om))
            w.add_kinematic_mesh(box(PADDLE_L, 0.3, 0.22), (lambda t, c=c, Rf=Rf, om=om: (Rf @ rot_y(om * t), c)))
        for (a, b) in path['feats']['boosts']:
            for i in range(a, b, 2):
                w.add_boost(P[i] - 1.9, P[i] + 1.9, Fw[i] * BOOST)
        order = list(rng.permutation(n))
        for k, pi in enumerate(order):
            row, cm = divmod(k, 4)
            i = max(2, 22 - row * 2)
            x = (cm - 1.5) * 0.82 + rng.uniform(-0.04, 0.04)
            w.add_ball(P[i] + Rt[i] * x + Up[i] * (R_BALL + 0.02), R_BALL)
        # balls were added in grid order -> map grid slot -> player
        slot_of_player = np.zeros(n, int)
        for k, pi in enumerate(order):
            slot_of_player[pi] = k
        sub = SUBSTEPS
        dt = 1.0 / (FPS * sub)
        Fmax = int(max_t * FPS)
        finish_s = S[fi]
        # elimination format: at regular moments the LAST marble(s) are out (2 at a time while the field is big)
        el_plan = []
        if elim:
            keep = max(4, min(6, n // 3 + 1))
            alive_n, counts = n, []
            while alive_n > keep:
                k = 2 if alive_n >= 12 else 1
                counts.append(k)
                alive_n -= k
            if counts:
                t0, t1 = 6.0, max(8.0, race_target - 6.0)
                step = (t1 - t0) / max(1, len(counts) - 1)
                el_plan = [[t0 + j * step, c] for j, c in enumerate(counts)]
        nearest = np.full(n, 20, int)
        hist = []                      # progress history for stall detection
        finish_t = [None] * n
        elims = []
        winner_t = None
        rec_pos, rec_rot, rec_prog, rec_alive = [], [], [], []
        f = 0
        while True:
            t = f / FPS
            for i in np.where(w.active)[0]:
                lo = max(0, nearest[i] - 12)
                hi = min(len(P), nearest[i] + 30)
                d = np.linalg.norm(P[lo:hi] - w.pos[i], axis=1)
                j = lo + int(np.argmin(d))
                nearest[i] = j
                if d.min() > 5.0:      # escaped the channel (very rare) -> back onto the centre line
                    w.pos[i] = P[j] + Up[j] * (R_BALL + 0.25)
                    w.vel[i] = Fw[j] * 3.0
            prog = S[nearest] + np.einsum('ij,ij->i', w.pos - P[nearest], Fw[nearest])
            for i in range(n):
                if not w.active[i] or finish_t[i] is not None:
                    continue
                if prog[i] >= finish_s:
                    finish_t[i] = t
                    if winner_t is None:
                        winner_t = t
                    continue
                # stuck (less than 0.6 m in the last 1.5 s)? -> nudge forward + sideways
                if len(hist) >= int(FPS * 1.5) and prog[i] - hist[-int(FPS * 1.5)][i] < 0.6 and f % 15 == 0:
                    j = nearest[i]
                    w.vel[i] = w.vel[i] + Fw[j] * 2.5 + Up[j] * 1.0 + Rt[j] * kick.uniform(-2.5, 2.5)
            hist.append(prog.copy())
            if len(hist) > FPS * 2:
                hist.pop(0)
            if el_plan and t >= el_plan[0][0]:
                te, cnt = el_plan.pop(0)
                act = [i for i in range(n) if w.active[i] and finish_t[i] is None]
                if winner_t is None and prog.max() < finish_s - 30 and len(act) > cnt + 1:
                    ev_no = len(set(e[3] for e in elims))
                    for i in sorted(act, key=lambda i: prog[i])[:cnt]:
                        elims.append((t, int(i), w.pos[i].copy(), ev_no))
                        w.active[i] = False
                        w.vel[i] = np.zeros(3)
                else:
                    el_plan = []
            if f % 10 == 0:
                for i in range(n):
                    w.rot[i] = orthonormalize(w.rot[i])
            rec_pos.append(w.pos.copy())
            rec_rot.append(np.array(w.rot))
            rec_prog.append(prog.copy())
            rec_alive.append(w.active.copy())
            if winner_t is not None:
                nfin = sum(1 for x in finish_t if x is not None)
                nact = int(w.active.sum())
                if (t >= winner_t + 1.6 and nfin >= min(3, nact)) or t >= winner_t + 6.0:
                    break
            if f >= Fmax:
                break
            for _ in range(sub):
                w.step(dt)
            sp = np.linalg.norm(w.vel, axis=1)
            fast = sp > VMAX
            if fast.any():
                w.vel[fast] *= (VMAX / sp[fast])[:, None]
            f += 1
        # physics ball index == grid slot; convert everything to player order
        sl = slot_of_player
        pos = np.array(rec_pos, np.float32)[:, sl]
        rot = np.array(rec_rot, np.float32)[:, sl]
        prog_a = np.array(rec_prog, np.float32)[:, sl]
        alive = np.array(rec_alive)[:, sl]
        inv = {int(s): p for p, s in enumerate(sl)}
        ft = [finish_t[sl[p]] for p in range(n)]
        el = [(t, inv[i], pp, ci) for (t, i, pp, ci) in elims]
        ev = [(t, k, s, pp, inv.get(int(i), 0)) for (t, k, s, pp, i) in w.events]
        return {'pos': pos, 'rot': rot, 'prog': prog_a, 'alive': alive, 'finish_t': ft,
                'winner_time': (min([x for x in ft if x is not None]) if any(x is not None for x in ft) else None),
                'elims': el, 'events_raw': ev, 'pegs': pegs, 'paddles': paddles, 'race_len': f / FPS}

    # ------------------------------------------------------------------ direction: timeline, cameras, sound, commentary
    def _direct(self, race, path, players):
        n = len(players)
        T = race['race_len']
        ft = race['finish_t']
        finishers = sorted([i for i in range(n) if ft[i] is not None], key=lambda i: ft[i])
        winner = finishers[0] if finishers else int(np.argmax(race['prog'][-1]))
        tw = ft[winner] if ft[winner] is not None else T
        photo = len(finishers) >= 2 and (ft[finishers[1]] - ft[finishers[0]]) < 0.3
        seg = [(0.0, INTRO, 0.0, 0.0, 'intro'), (INTRO, INTRO + T, 0.0, T, 'race')]
        vt = INTRO + T
        if photo:
            a, b = max(0.0, tw - 0.8), min(T, ft[finishers[1]] + 0.45)
            dur = (b - a) / 0.3
            seg.append((vt, vt + dur, a, b, 'replay'))
            vt += dur
        seg.append((vt, vt + PODIUM, T, T, 'podium'))
        duration = vt + PODIUM
        F = race['pos'].shape[0]
        el_t = {i: t for (t, i, p, c) in race['elims']}
        rank = np.zeros((F, n), np.int32)
        for f in range(F):
            t = f / FPS
            fin = sorted([i for i in range(n) if ft[i] is not None and ft[i] <= t + 1e-6], key=lambda i: ft[i])
            act = sorted([i for i in range(n) if race['alive'][f][i] and i not in fin], key=lambda i: -race['prog'][f][i])
            out = sorted([i for i in range(n) if not race['alive'][f][i] and i not in fin], key=lambda i: -el_t.get(i, 0))
            rank[f] = fin + act + out
        cams = self._cameras(race, path, rank)
        events, lines = self._sound_and_lines(race, path, players, rank, seg, winner, finishers)
        tf = INTRO + tw
        inten = [(0.0, 0.35), (INTRO - 0.1, 0.45), (INTRO, 0.8), (max(INTRO + 1, tf - 6), 0.85), (tf, 1.0), (tf + 1.5, 0.75),
                 (duration, 0.7)]
        return {'duration': duration, 'events': events, 'lines': lines, 'players': players, 'seg': seg,
                'pos': race['pos'], 'rot': race['rot'], 'prog': race['prog'], 'alive': race['alive'], 'rank': rank,
                'finish_t': ft, 'elims': race['elims'], 'cams': cams, 'winner': winner, 'finishers': finishers,
                'photo': photo, 'path': path, 'pegs': race['pegs'], 'paddles': race['paddles'], 'race_len': T,
                'intensity': inten}

    def _cameras(self, race, path, rank):
        """Per-frame camera plan. Every shot is validated: the camera must not sit inside the track and must actually
        SEE the leading marbles (ray tests against the track) - otherwise another shot is chosen."""
        P, Fw, Up, Rt, S = path['P'], path['F'], path['U'], path['R'], path['s']
        occ = _Occluder(path)
        Fr = race['pos'].shape[0]
        out_p, out_t, out_f = np.zeros((Fr, 3)), np.zeros((Fr, 3)), np.zeros(Fr)
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 5)
        fi = path['finish_i']
        finish_s = S[fi]
        base = ['side', 'top', 'chase', 'front', 'wide', 'chase', 'side', 'top', 'front', 'chase']
        off = int(rng.integers(0, 4))
        order = base[off:] + base[:off]
        side = 1 if rng.random() < 0.5 else -1
        st = {'shot': None, 'end': 0.0, 'anchor': None, 'bad': 0, 'side': side, 'cool': 0.0}
        k_shot = -1
        cp = ct = None
        # elimination moments: show the marble(s) that are about to drop out
        groups = {}
        for (te, i, p, ci) in race['elims']:
            groups.setdefault(ci, [te, []])[1].append(i)
        windows = [(te - 1.3, te + 0.7, vs) for te, vs in groups.values()]

        def anchor_for(shot, li, sd):
            if shot == 'side':
                j = min(fi, li + int(16 / STEP))
                return P[j] + Rt[j] * 7.5 * sd + Up[j] * 4.5
            if shot == 'front':
                j = min(fi, li + int(20 / STEP))
                if np.dot(Fw[li], Fw[j]) < 0.9 or np.dot(Fw[(li + j) // 2], Fw[j]) < 0.95:
                    return None          # only on (nearly) straight stretches
                return P[j] + Up[j] * 3.0 + Fw[j] * 0.5
            if shot == 'finish':      # above the run-out looking back at the line: marbles race TOWARDS the camera
                return P[fi] + Rt[fi] * 0.8 * sd + Up[fi] * 4.2 + Fw[fi] * 9.0
            return None

        def want_for(shot, anc, pc, li, sd):
            if shot == 'chase':
                return pc - Fw[li] * 6.5 + Up[li] * 4.2, pc + Fw[li] * 3.0, 60.0, 3.0
            if shot == 'top':
                return pc + np.array([0, 9.5, 0]) - Fw[li] * 3.0, pc + Fw[li] * 1.5, 56.0, 3.0
            if shot == 'wide':
                dirh = normalize(np.array([Rt[li][0] * sd, 0.0, Rt[li][2] * sd]) - np.array([Fw[li][0], 0.0, Fw[li][2]]) * 0.6)
                return pc + dirh * 24.0 + np.array([0, 14.0, 0]), pc, 46.0, 2.0
            if shot == 'finish':
                return anc, (P[fi] + Up[fi] * 0.4) * 0.65 + pc * 0.35, 52.0, 9.0
            return anc, pc, (56.0 if shot == 'front' else 50.0), 9.0

        for f in range(Fr):
            t = f / FPS
            alive_rank = [i for i in rank[f] if race['alive'][f][i]] or [int(rank[f][0])]
            lp_ = race['pos'][f][alive_rank[0]]
            # focus = the leader + whoever of the top 3 is close to it (a spread-out group would put the
            # camera's aim into empty space, e.g. the middle of a spiral)
            top = [i for i in alive_rank[:3] if np.linalg.norm(race['pos'][f][i] - lp_) < 6.0]
            pts = race['pos'][f][top].astype(np.float64)
            pc = pts.mean(0)
            li = int(np.clip(np.searchsorted(S, float(np.median(race['prog'][f][top]))), 0, len(P) - 1))
            lead = float(race['prog'][f][alive_rank[0]])
            look_pts = pts + Up[li] * 0.2
            req = None
            vw = next((wd for wd in windows if wd[0] <= t < wd[1]), None)
            if vw is not None:
                vs = list(vw[2])
                if len(vs) > 1 and np.linalg.norm(race['pos'][f][vs[0]] - race['pos'][f][vs[1]]) > 6.0:
                    vs = [min(vs, key=lambda i: race['prog'][f][i])]
                vpts = race['pos'][f][vs].astype(np.float64)
                vpc = vpts.mean(0)
                vli = int(np.clip(np.searchsorted(S, float(np.median(race['prog'][f][vs]))), 0, len(P) - 1))
                if st['shot'] != 'victim' or st.get('vw') is not vw:
                    vk = 'chase'
                    for cand in ('chase', 'top', 'side', 'side-'):
                        name, sd = (cand[:-1], -side) if cand.endswith('-') else (cand, side)
                        anc = anchor_for(name, vli, sd)
                        if name == 'side' and anc is None:
                            continue
                        want = want_for(name, anc, vpc, vli, sd)[0]
                        if want[1] > 0.9 and not occ.inside(want) and occ.sees(want, vpts + Up[vli] * 0.2):
                            vk = cand
                            break
                    name, sd = (vk[:-1], -side) if vk.endswith('-') else (vk, side)
                    st.update(shot='victim', vw=vw, vkind=name, anchor=anchor_for(name, vli, sd), side=sd, bad=0)
                    cp = None
                want, look, fov, kp = want_for(st['vkind'], st['anchor'], vpc, vli, st['side'])
                if st['vkind'] == 'chase':
                    want = vpc - Fw[vli] * 5.0 + Up[vli] * 3.2
                if cp is None:
                    cp, ct = np.array(want, np.float64), np.array(look, np.float64)
                else:
                    cp = damp(cp, want, kp, 1.0 / FPS)
                    ct = damp(ct, look, 6.0, 1.0 / FPS)
                cp[1] = max(cp[1], 0.9)
                out_p[f], out_t[f], out_f[f] = cp, ct, fov
                continue
            if st['shot'] == 'victim':
                st['shot'], st['end'] = 'chase', t       # back to the race: pick a new shot now
            if st['shot'] is None:
                req = ['chase', 'top', 'wide']
            elif st['shot'] != 'finish' and lead > finish_s - 15:
                req = ['finish', 'finish-', 'chase', 'top']
            elif st['shot'] != 'finish' and t >= st['end']:
                k_shot += 1
                first = order[k_shot % len(order)]
                req = [first] + [x for x in ('chase', 'top', 'side', 'side-', 'wide') if x != first]
            elif f % 5 == 0 and t >= st['cool']:
                if not occ.sees(cp, look_pts):
                    st['bad'] += 1
                    if st['bad'] >= 2:
                        req = [x for x in ('chase', 'top', 'side', 'side-', 'wide') if x != st['shot']]
                else:
                    st['bad'] = 0
            cut = False
            if req:
                chosen = None
                for cand in req:
                    name, sd = (cand[:-1], -side) if cand.endswith('-') else (cand, side)
                    anc = anchor_for(name, li, sd)
                    if name in ('side', 'front', 'finish') and anc is None:
                        continue
                    want = want_for(name, anc, pc, li, sd)[0]
                    if want[1] > 0.9 and not occ.inside(want) and occ.sees(want, look_pts):
                        chosen = (name, anc, sd)
                        break
                if chosen is None:       # nothing sees the marbles right now: keep a safe chase and wait a moment
                    chosen = ('chase', None, side)
                    st['cool'] = t + 1.5
                name, anc, sd = chosen
                st.update(shot=name, anchor=anc, side=sd, bad=0)
                st['end'] = 1e9 if name == 'finish' else t + (rng.uniform(2.4, 3.0) if name == 'wide' else rng.uniform(3.3, 4.6))
                side = -sd
                cut = True
            want, look, fov, kp = want_for(st['shot'], st['anchor'], pc, li, st['side'])
            if st['shot'] in ('side', 'front') and np.dot(pc - st['anchor'], Fw[li]) > 4.0:
                st['end'] = min(st['end'], t)
            if cut or cp is None:
                cp, ct = np.array(want, np.float64), np.array(look, np.float64)
            else:
                cp = damp(cp, want, kp, 1.0 / FPS)
                ct = damp(ct, look, 6.0, 1.0 / FPS)
            cp[1] = max(cp[1], 0.9)
            out_p[f], out_t[f], out_f[f] = cp, ct, fov
        return {'pos': out_p.astype(np.float32), 'tgt': out_t.astype(np.float32), 'fov': out_f.astype(np.float32)}

    def _sound_and_lines(self, race, path, players, rank, seg, winner, finishers):
        ev, lines = [], []
        tr = self.tr
        nm = lambda i: players[i]['name']
        n = len(players)
        T = race['race_len']
        F = race['pos'].shape[0]
        S = path['s']
        for k in range(3):
            ev.append(sfx(0.05 + k, 'countdown_beep', gain_db=-5))
        ev.append(sfx(INTRO, 'go_horn', gain_db=-4))
        # rolling noise following the average speed
        v = np.linalg.norm(np.diff(race['pos'], axis=0), axis=2) * FPS
        v = np.where(race['alive'][1:], v, np.nan)
        vm = np.nan_to_num(np.nanmean(v, axis=1)) if len(v) else np.zeros(1)
        curve = [(i / FPS, float(np.clip(vm[i] / 11.0, 0.05, 1))) for i in range(0, len(vm), 10)] or [(0, 0.5)]
        ev.append(sfx(INTRO, 'marble_roll', gain_db=-13, duration=round(T, 2), speed=curve))
        # collision clicks: strongest per 1/14 s
        bins = {}
        for (t, kind, s, p, i) in race['events_raw']:
            b = int(t * 9)
            if t <= T and (b not in bins or bins[b][2] < s):
                bins[b] = (t, kind, s)
        for b, (t, kind, s) in sorted(bins.items()):
            name = 'click' if (kind == 'ball' or s < 0.45) else 'bounce'
            ev.append(sfx(INTRO + t, name, gain_db=-19 + 10 * s, pan=float(np.sin(t * 3.1)) * 0.5,
                          pitch=0.85 + 0.3 * ((b * 37) % 10) / 10.0))
        # commentary + feature sounds
        cnt = n
        lines.append((0.2, tr('%d racers. Only one wins!' % cnt, '%d участников. Победит только один!' % cnt,
                              '%d қатысушы. Тек біреуі жеңеді!' % cnt), 3))
        lines.append((INTRO + 0.15, tr("And they're off!", 'Старт! Погнали!', 'Старт! Кеттік!'), 3))
        lead_s = np.array([race['prog'][f][rank[f][0]] for f in range(F)])
        mods = path['feats']['modules']
        said = set()
        for (i0, kind) in mods:
            if kind not in FEATURE_LINES or kind in said:
                continue
            f = int(np.searchsorted(lead_s, S[min(i0, len(S) - 1)]))
            if 2 * FPS < f < F - 3 * FPS:
                said.add(kind)
                lines.append((INTRO + f / FPS, tr(*FEATURE_LINES[kind]), 1))
                if kind in ('drop', 'jump'):
                    ev.append(sfx(INTRO + f / FPS + 0.2, 'whoosh', gain_db=-7))
                elif kind == 'boost':
                    ev.append(sfx(INTRO + f / FPS + 0.2, 'powerup', gain_db=-9))
        last_leader, last_t = int(rank[0][0]), -10.0
        for f in range(0, F, 3):
            t = INTRO + f / FPS
            ld = int(rank[f][0])
            if ld != last_leader:
                if f > FPS * 2.5 and t - last_t > 3.0 and t < INTRO + (race['finish_t'][winner] or T) - 2.0:
                    lines.append((t, tr('%s takes the lead!' % nm(ld), 'Лидер — %s!' % nm(ld), '%s алға шықты!' % nm(ld)), 2))
                    last_t = t
                last_leader = ld
        mid = int(F * 0.45)
        if not self.cfg.get('elimination') and mid > 0:
            lastp = [i for i in rank[mid] if race['alive'][mid][i]][-1]
            lines.append((INTRO + mid / FPS, tr('%s is in last place!' % nm(lastp), 'Последнее место — %s!' % nm(lastp),
                                                '%s соңғы орында!' % nm(lastp)), 1))
        egroups = {}
        for (t, i, p, ci) in race['elims']:
            egroups.setdefault(ci, [t, []])[1].append(i)
        for ci, (t, vs) in sorted(egroups.items(), key=lambda kv: kv[1][0]):
            if len(vs) == 1:
                a = nm(vs[0])
                line = tr('%s is OUT!' % a, 'Вылет: %s!' % a, '%s ойыннан шықты!' % a)
            else:
                a, b = nm(vs[0]), nm(vs[1])
                line = tr('%s and %s are OUT!' % (a, b), 'Вылет: %s и %s!' % (a, b), '%s пен %s шықты!' % (a, b))
            lines.append((INTRO + t - 1.5, tr('Who is last?', 'Кто последний?', 'Соңғысы кім?'), 1))
            lines.append((INTRO + t + 0.05, line, 3))
            ev.append(sfx(INTRO + t, 'elimination', gain_db=-5))
            ev.append(sfx(INTRO + t + 0.02, 'pop', gain_db=-6))
            ev.append(sfx(INTRO + t + 0.1, 'crowd_aah', gain_db=-12))
        fin_mod = [i0 for (i0, k) in mods if k == 'final']
        fs = S[fin_mod[0]] - 10.0 if fin_mod else S[path['finish_i']] - 30.0
        for f in range(F):
            if lead_s[f] > fs:
                lines.append((INTRO + f / FPS, tr('Final stretch!', 'Финишная прямая!', 'Мәреге аз қалды!'), 2))
                ev.append(sfx(INTRO + f / FPS, 'drumroll', gain_db=-11, duration=2.2))
                break
        if finishers:
            tw = race['finish_t'][winner]
            ev.append(sfx(INTRO + tw, 'cheer', gain_db=-5))
            ev.append(sfx(INTRO + tw + 0.05, 'victory', gain_db=-6))
            lines.append((INTRO + tw + 0.1, tr('%s WINS!' % nm(winner), 'Победитель — %s!' % nm(winner), '%s жеңді!' % nm(winner)), 3))
        for (v0, v1, s0, s1, mode) in seg:
            if mode == 'replay':
                lines.append((v0 + 0.1, tr('Photo finish! Watch again...', 'Фотофиниш! Смотрим повтор...',
                                           'Фотофиниш! Қайта көрейік...'), 3))
                ev.append(sfx(v0, 'swoosh', gain_db=-7))
            if mode == 'podium':
                ev.append(sfx(v0 + 0.15, 'fanfare', gain_db=-7))
                ev.append(sfx(v0 + 0.3, 'cheer', gain_db=-10))
                if len(finishers) >= 3:
                    a = tuple(nm(i) for i in finishers[:3])
                    lines.append((v0 + 0.5, tr('Top three: %s, %s, %s!' % a, 'Тройка лидеров: %s, %s, %s!' % a,
                                               'Үздік үштік: %s, %s, %s!' % a), 2))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    # ------------------------------------------------------------------ texts
    def title_text(self):
        n = len(self.sim['players']) if self.sim else int(self.cfg.get('count', 16))
        mode = self.cfg.get('participant_mode')
        if self.cfg.get('title'):
            return (self.cfg['title'], None)
        if self.cfg.get('elimination'):
            return (self.tr('LAST ONE IS OUT!', 'ПОСЛЕДНИЙ ВЫЛЕТАЕТ!', 'СОҢҒЫСЫ ШЫҒАДЫ!'),
                    self.tr('%d racers · elimination' % n, '%d участников · на выбывание' % n, '%d қатысушы · шығу ойыны' % n))
        if mode == 'names':
            return (self.tr('WHO WINS THE RACE?', 'КТО ПОБЕДИТ В ГОНКЕ?', 'ЖАРЫСТА КІМ ЖЕҢЕДІ?'),
                    self.tr('Names from your comments', 'Имена из ваших комментариев', 'Пікірлеріңіздегі есімдер'))
        if mode == 'colors':
            return (self.tr('WHICH COLOR WINS?', 'КАКОЙ ЦВЕТ ПОБЕДИТ?', 'ҚАЙ ТҮС ЖЕҢЕДІ?'), None)
        return (self.tr('WHICH COUNTRY WINS?', 'КАКАЯ СТРАНА ПОБЕДИТ?', 'ҚАЙ ЕЛ ЖЕҢЕДІ?'),
                self.tr('%d countries · 1 winner' % n, '%d стран · 1 победитель' % n, '%d ел · 1 жеңімпаз' % n))

    def cta_text(self):
        if self.cfg.get('cta'):
            return self.cfg['cta']
        if self.cfg.get('participant_mode') == 'names':
            return self.tr('Comment your name to join the next race!', 'Напиши своё имя — попадёшь в следующую гонку!',
                           'Есіміңді жаз — келесі жарысқа қосыласың!')
        if self.cfg.get('participant_mode') == 'colors':
            return self.tr('Which color is next? Comment!', 'Какой цвет следующий? Пиши в комментариях!',
                           'Келесі қай түс? Пікірге жаз!')
        return self.tr('Comment your country for the next race!', 'Напиши свою страну для следующей гонки!',
                       'Келесі жарысқа еліңді жаз!')

    # ------------------------------------------------------------------ render setup (runs in every worker)
    def setup(self):
        sim = self.sim
        path = sim['path']
        self.path = path
        P, Fw, Up, Rt = path['P'], path['F'], path['U'], path['R']
        n = len(P)
        fi = path['finish_i']
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 99)
        self.sky = str(rng.choice(['day', 'day', 'sunset']))
        pal = [((235, 70, 90), (255, 236, 240)), ((60, 140, 240), (232, 242, 255)), ((250, 175, 40), (255, 246, 226)),
               ((150, 90, 230), (243, 236, 255)), ((40, 185, 140), (232, 252, 245))]
        c_a, c_b = pal[int(rng.integers(0, len(pal)))]
        wall_a, wall_b = (238, 240, 247), (214, 219, 232)
        rim = (255, 205, 60)
        outer = tuple(int(x * 0.8) for x in c_a)
        under = (86, 92, 118)
        pts, kinds = _profile_vis()
        kind = path['kind']

        def colors(i, j):
            k = kinds[j]
            if k == 'floor':
                if abs(i - fi) <= 1:
                    return (25, 25, 30) if ((j + i) % 2 == 0) else (250, 250, 250)
                if kind[i] == 'boost':
                    return (70, 235, 255) if (i // 2) % 2 else (40, 110, 255)
                return c_a if (i // 8) % 2 == 0 else c_b
            if k == 'wall':
                return wall_a if (i // 8) % 2 == 0 else wall_b
            if k == 'rim':
                return rim
            if k == 'outer':
                return outer
            return under
        mod = path['mod']
        track, groups = sweep_track(path, 0, n - 1, pts, True, colors, lambda i: int(mod[i]) % 15 + 1)
        self.track = Obj(track, groups=groups, outline=True, shadow=False)
        # supports (skip where another part of the track is underneath)
        sup = []
        for i in range(12, n - 4, 30):
            top = P[i] - Up[i] * (THICK + 0.05)
            hgt = top[1]
            below = np.where((np.abs(np.arange(n) - i) > 30) & (np.linalg.norm(P[:, [0, 2]] - top[[0, 2]], axis=1) < 2.6)
                             & (P[:, 1] < top[1]))[0]
            if len(below) or hgt < 0.4:
                continue
            ys = list(np.arange(0.0, hgt, 4.0))
            segs = [cylinder(0.3, min(4.0, hgt - y0), 6, (200, 204, 216), base_y=y0) for y0 in ys]
            segs.append(box(1.0, 0.25, 1.0, (150, 155, 170)).moved(0, 0.12, 0))
            sup.append(Obj(merge(segs).moved(top[0], 0, top[2]), outline=True, shadow=False))
        self.supports = sup
        # pegs (one object, inner outlines between pegs)
        pm, pg = [], []
        for k, (p, i) in enumerate(sim['pegs']):
            m = _peg_mesh(path, p, i, (255, 210, 60))
            pm.append(m)
            pg.append(np.full(len(m.F), k % 16, np.int32))
        self.pegs = Obj(merge(pm), groups=np.concatenate(pg), outline=True, shadow=False) if pm else None
        self.paddle_mesh = merge([box(PADDLE_L, 0.3, 0.22, (255, 80, 125)), cylinder(0.22, 0.5, 10, (60, 60, 72))])
        # start gate, finish arch, checkpoint arches
        g = 26
        self.gate = (box(W_TRACK + 0.5, 0.26, 0.26, (255, 200, 40)), _frame(path, g), P[g] + Up[g] * 0.45)
        self.back_wall = Obj(box(W_TRACK + 2 * THICK, H_WALL + THICK, 0.3, (214, 219, 232)).transformed(
            R=_frame(path, 0), t=P[0] + Up[0] * ((H_WALL - THICK) / 2) + Fw[0] * 0.15), outline=True, shadow=False)

        def arch(i, top_col, checker=False):
            Rf = _frame(path, i)
            posts = [box(0.35, 4.2, 0.35, (40, 40, 50)).moved(sx * (W_TRACK / 2 + 0.55), 2.1, 0) for sx in (-1, 1)]
            beam = subdivide(box(W_TRACK + 1.5, 0.9, 0.3, top_col).moved(0, 4.4, 0), 2)
            if checker:
                beam = checker_paint(beam, (250, 250, 250), (25, 25, 30), 0.45)
            return Obj(merge(posts + [beam]).transformed(R=Rf, t=P[i]), outline=True, shadow=False)
        self.arches = [arch(fi, (250, 250, 250), True)]
        # flags of the participants on poles around the start
        self.poles = []
        if any(p.get('flag') for p in sim['players']):
            from nbs3d import assets
            fl = [p for p in sim['players'] if p.get('flag')][:6]
            for k, p in enumerate(fl):
                i = 6 + (k // 2) * 7
                sx = -1 if k % 2 == 0 else 1
                base = P[i] + Rt[i] * sx * (W_TRACK / 2 + 0.75) - Up[i] * 0.25
                try:
                    pole_m, flag_m = props3d.flag_pole(assets.flag_rect(p['flag']), 3.0, 1.35)
                except Exception:
                    continue
                xa = normalize(np.array([Rt[i][0], 0.0, Rt[i][2]]) * sx)       # flag waves outwards, away from the track
                ya = np.array([0, 1.0, 0])
                Rm = np.stack([xa, ya, np.cross(xa, ya)], 1)
                self.poles.append(Obj(pole_m, pos=base, rot=Rm, outline=True, shadow=False))
                self.poles.append(Obj(flag_m, pos=base, rot=Rm, outline=True, shadow=False, double=True))
        # podium area beyond the end of the track, on the ground, facing away from the track
        e = n - 1
        fflat = normalize(np.array([Fw[e][0], 0.0, Fw[e][2]]))
        self.pod_c = np.array([P[e][0], 0.0, P[e][2]]) + fflat * 9.0
        self.pod_yaw = math.atan2(fflat[0], fflat[2])
        self.podium = Obj(props3d.podium().rotated(self.pod_yaw), pos=self.pod_c, outline=True)
        self.trophy_mesh = props3d.trophy(0.75)
        # scenery
        deco = []
        lo = P[:, [0, 2]].min(0) - 35
        hi = P[:, [0, 2]].max(0) + 35
        tries = 0
        while len(deco) < 60 and tries < 400:
            tries += 1
            x, z = rng.uniform(lo[0], hi[0]), rng.uniform(lo[1], hi[1])
            if np.min(np.linalg.norm(P[:, [0, 2]] - [x, z], axis=1)) < 7.0:
                continue
            if np.linalg.norm(self.pod_c[[0, 2]] - [x, z]) < 14.0:
                continue
            k = len(deco)
            m = props3d.tree_round(rng.uniform(4, 7), seed=k) if k % 3 else props3d.tree_pine(rng.uniform(5, 9), seed=k)
            deco.append(Obj(m, pos=(x, 0, z), outline=True))
        cen = (lo + hi) / 2
        rad = float(max(hi - lo)) * 0.5 + 150
        for k in range(9):
            a = k / 9 * 2 * math.pi + rng.uniform(-0.2, 0.2)
            deco.append(Obj(props3d.mountain(rng.uniform(55, 85), rng.uniform(40, 70), seed=k),
                            pos=(cen[0] + math.cos(a) * rad, 0, cen[1] + math.sin(a) * rad), outline=False, shadow=False))
        self.deco = deco
        # marbles
        from nbs3d import assets
        self.balls = []          # per player: [subdiv 3, 2, 1] meshes (level of detail by camera distance)
        for p in sim['players']:
            lods = []
            for sd in (3, 2, 1):
                m = icosphere(R_BALL, sd, p['color'])
                if p.get('flag'):
                    m = paint_sphere_image(m, assets.flag_rect(p['flag']))
                else:
                    stripe = tuple(min(255, int(c * 0.45 + 140)) for c in p['color'])

                    def fn(c, nn, col=p['color'], st=stripe):
                        band = np.abs(c[:, 1]) < R_BALL * 0.22
                        return np.where(band[:, None], np.array(st, np.float32), np.array(col, np.float32))
                    m = m.paint(fn)
                lods.append(m)
            self.balls.append(lods)
        conf = ((255, 200, 60), (255, 70, 150), (60, 220, 255), (120, 255, 120), (255, 255, 255))
        self.confetti = [Burst(0.1, self.pod_c + np.array([0, 6.0, 0]), n=150, speed=6.5, spread=1.4, up=0.9, life=5.0, seed=3,
                               floor_y=0.0, colors=conf, size=0.2, kind='confetti', drag=0.9),
                         Burst(1.6, self.pod_c + np.array([0, 6.5, 0]), n=110, speed=5.5, spread=1.4, up=0.9, life=4.0, seed=4,
                               floor_y=0.0, colors=conf, size=0.2, kind='confetti', drag=0.9)]
        self._mode, self._st, self._lt = 'intro', 0.0, 0.0

    # ------------------------------------------------------------------ frames
    def _map(self, t):
        for (v0, v1, s0, s1, mode) in self.sim['seg']:
            if t < v1 or mode == 'podium':
                if mode in ('intro', 'podium'):
                    return mode, s0, max(0.0, t - v0)
                k = (t - v0) / max(1e-6, v1 - v0)
                return mode, s0 + (s1 - s0) * k, t - v0
        return 'podium', self.sim['race_len'], 0.0

    def frame(self, t):
        sim = self.sim
        mode, st, lt = self._map(t)
        self._mode, self._st, self._lt = mode, st, lt
        sc = Scene(sky=self.sky, ground=Ground(kind='grass', tile=6), fog=Fog(80, 430), outline_px=2.2)
        sc.add(self.track, self.back_wall, self.supports, self.deco, self.arches, self.poles)
        if self.pegs is not None:
            sc.add(self.pegs)
        for (c, Rf, om) in sim['paddles']:
            sc.add(Obj(self.paddle_mesh, pos=c, rot=np.asarray(Rf) @ rot_y(om * st), outline=True, shadow=False))
        gm, Rg, gp = self.gate
        if mode == 'intro' or t - INTRO < 0.7:     # the gate flips up at GO and is gone before the camera moves
            lift = 0.0 if mode == 'intro' else min(3.0, (t - INTRO) * 8.0)
            sc.add(Obj(gm, pos=gp + Rg[:, 1] * lift, rot=Rg, outline=True, shadow=False))
        fidx = min(len(sim['rot']) - 1, int(st * FPS + 1e-6))
        self._fidx = fidx
        if mode == 'podium':
            cam = self._podium(sc, lt)
            self._cam = cam
            return sc, cam
        pos = interp_frames(sim['pos'], st, FPS)
        rot = sim['rot'][fidx]
        alive = sim['alive'][fidx]
        P = self.path
        if mode == 'intro':
            a = lt / INTRO
            i = int(round(36 - 5 * a))                    # slow push-in towards the start grid
            cpos = P['P'][i] + P['U'][i] * (2.9 - 0.4 * a) + P['R'][i] * (1.3 - 0.7 * a)
            ctgt = P['P'][19] + P['U'][19] * 0.55
            fov = 50.0
        elif mode == 'replay':
            fi = P['finish_i']
            # повтор: камера по центру, выше и впереди финиша, смотрит назад на линию
            # (раньше стояла сбоку прямо за тёмной стойкой арки — повтор был почти чёрным)
            cpos = P['P'][fi] + P['U'][fi] * 4.8 + P['F'][fi] * 5.0
            ctgt = P['P'][fi] + P['U'][fi] * 0.2 - P['F'][fi] * 1.2
            fov = 50.0
        else:
            cams = sim['cams']
            cpos = interp_frames(cams['pos'], st, FPS)
            ctgt = interp_frames(cams['tgt'], st, FPS)
            fov = float(cams['fov'][fidx])
        cam = Camera(pos=cpos, target=ctgt, fov=fov)
        nearest = np.clip(np.searchsorted(P['s'], sim['prog'][fidx]), 0, len(P['P']) - 1)
        for i in range(len(self.balls)):
            if not alive[i]:
                continue
            d = float(np.linalg.norm(pos[i] - cpos))
            m = self.balls[i][0 if d < 9 else (1 if d < 24 else 2)]
            j = int(nearest[i])
            sc.add(Obj(m, pos=pos[i], rot=rot[i], outline=True, shadow=True, bias=-0.3,
                       shadow_plane=(P['P'][j] + P['U'][j] * 0.02, P['U'][j])))
        for (et, i, p, ci) in sim['elims']:
            if 0 <= st - et < 1.4:
                p = np.asarray(p)
                b = Burst(et, p, n=30, speed=3.2, spread=1.0, up=0.7, life=1.4, seed=i, floor_y=-1e9, size=0.55, drag=2.5)
                sc.add_sprite(*b.sprites(st, color=(240, 240, 248), alpha=0.85, grow=2.2))
                col = sim['players'][i]['color']
                d = Burst(et, p, n=22, speed=5.0, spread=1.0, up=0.8, life=1.2, seed=i + 50, floor_y=p[1] - R_BALL,
                          colors=(col, tuple(min(255, int(c * 0.6 + 100)) for c in col), (255, 255, 255)), size=0.13, kind='cube', drag=1.2)
                o = d.mesh_obj(st)
                if o is not None:
                    sc.add(o)
        self._cam = cam
        self._pos = pos
        return sc, cam

    def _podium_top(self):
        sim = self.sim
        fin = list(sim['finishers'])
        rank = [int(i) for i in sim['rank'][-1]]
        return (fin + [i for i in rank if i not in fin])[:3]

    def _podium(self, sc, lt):
        R = rot_y(self.pod_yaw)
        sc.add(self.podium)
        spots = [np.array([0, 1.4, 0]), np.array([-1.65, 1.0, 0]), np.array([1.65, 0.7, 0])]
        self._pod_balls = []
        for k, i in enumerate(self._podium_top()):
            hop = abs(math.sin(lt * 4.5)) * 0.3 if k == 0 else 0.0
            p = self.pod_c + R @ spots[k] + np.array([0, R_BALL * 1.6 + hop, 0])
            sc.add(Obj(self.balls[i][0], pos=p, rot=rot_y(lt * 1.4 + k * 2.0) @ rot_y(self.pod_yaw), scale=1.6, outline=True))
            self._pod_balls.append((i, p))
        sc.add(Obj(self.trophy_mesh, pos=self.pod_c + R @ np.array([0.56, 1.4, 0.5]), rot=rot_y(lt * 0.8), outline=True))
        for b in self.confetti:
            o = b.mesh_obj(lt)
            if o is not None:
                sc.add(o)
        s = 0.38 * math.sin(lt * 0.45)
        c = self.pod_c + rot_y(self.pod_yaw + s) @ np.array([0.0, 3.0, 10.0])
        return Camera(pos=c, target=self.pod_c + np.array([0, 1.55, 0]), fov=48.0)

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
        u = img.width / 1080.0
        if mode == 'intro':
            hud.countdown(img, 3 - int(lt), lt - int(lt))
            return
        if mode == 'podium':
            w = sim['winner']
            hud.winner(img, P[w]['name'], flag=P[w].get('flag'), color=P[w]['color'], k=min(1.0, lt / 0.45), lang=self.lang(), y=410)
            if lt > 0.5:
                pts = np.array([p + np.array([0, R_BALL * 1.6 + 0.75, 0]) for (i, p) in self._pod_balls])
                xy, z = self._project(pts, img)
                for k, (i, p) in enumerate(self._pod_balls):
                    if k > 0 and z[k] > 0.5:          # the winner is already named in the big panel
                        hud.name_tag(img, (xy[k][0], xy[k][1]), '%d. %s' % (k + 1, P[i]['name']), size=30)
            return
        if mode == 'race' and lt < 0.7:
            hud.countdown(img, self.tr('GO!', 'СТАРТ!', 'СТАРТ!'), lt / 0.7)
        fidx = self._fidx
        rank = sim['rank'][fidx]
        alive = sim['alive'][fidx]
        ft = sim['finish_t']
        rows = []
        for i in rank[:6]:
            done = ft[i] is not None and ft[i] <= st + 1e-6
            rows.append({'name': P[i]['name'], 'flag': P[i].get('flag'), 'color': P[i]['color'],
                         'value': (self.tr('FIN', 'ФИН', 'МӘРЕ') if done else None), 'out': (not alive[i]) and not done})
        hud.leaderboard(img, rows, xy=(28, 220), width=410, title=self.tr('LIVE RANKING', 'ПОЗИЦИИ', 'ОРЫНДАР'),
                        max_rows=6, k=min(1.0, (t - INTRO) / 0.5) if mode == 'race' else 1.0, highlight=0, lang=self.lang(), row_h=54)
        # red warning tags over the marbles that are about to be eliminated
        danger = [int(i) for (te, i, p, ci) in sim['elims'] if -1.3 <= st - te < 0 and alive[i]]
        if danger and mode == 'race':
            xy, z = self._project(self._pos[danger] + np.array([0, R_BALL + 0.62, 0]), img)
            for k, i in enumerate(danger):
                if z[k] > 0.8 and 0 < xy[k][0] < img.width and 0 < xy[k][1] < img.height:
                    hud.name_tag(img, (xy[k][0], xy[k][1]), P[i]['name'], color=(255, 255, 255), bg=(220, 40, 50, 230),
                                 flag=P[i].get('flag'), size=30)
        # name tags over the leading marbles (no overlaps)
        top = [int(i) for i in rank[:3] if alive[i] and i not in danger]
        if top and mode == 'race':
            xy, z = self._project(self._pos[top] + np.array([0, R_BALL + 0.62, 0]), img)
            placed = []
            for k, i in enumerate(top):
                x, y = float(xy[k][0]), float(xy[k][1])
                if z[k] < 0.8 or z[k] > 40 or not (60 * u < x < img.width - 60 * u) or not (650 * u < y < img.height * 0.66):
                    continue
                for _ in range(4):
                    if any(abs(x - px) < 190 * u and abs(y - py) < 46 * u for px, py in placed):
                        y -= 50 * u
                placed.append((x, y))
                hud.name_tag(img, (x, y), P[i]['name'], flag=P[i].get('flag'), size=28)
        if sim['elims']:
            ev_t = sorted(set(e[0] for e in sim['elims']))
            for te in ev_t:
                if 0 <= st - te < 2.0:
                    names = [P[i]['name'] for (t2, i, p, ci) in sim['elims'] if t2 == te]
                    hud.banner(img, self.tr('OUT!', 'ВЫЛЕТ!', 'ШЫҚТЫ!'), y=1040, k=min(1.0, (st - te) / 0.3), size=96,
                               color=(255, 90, 90), sub=' + '.join(names))
                    break
            if mode == 'race' and st < ev_t[-1]:
                nxt = next(x for x in ev_t if x > st)
                prv = max([0.0] + [x for x in ev_t if x <= st])
                hud.progress(img, (28, 686), 410, (st - prv) / max(0.1, nxt - prv), color=(255, 90, 90),
                             label=self.tr('NEXT ELIMINATION', 'ДО ВЫЛЕТА', 'КЕЛЕСІ ШЫҒУ'))
        if mode == 'replay':
            hud.banner(img, self.tr('PHOTO FINISH', 'ФОТОФИНИШ', 'ФОТОФИНИШ'), y=1060, k=min(1.0, lt / 0.3), size=84, color=(120, 220, 255))
