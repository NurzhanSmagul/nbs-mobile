"""CITY CHASE 3D - a getaway car is chased by police through a procedurally generated city: drifts around corners,
police cars that miss a turn and crash, and a finale that is either a jump over the river (ESCAPED) or a
roadblock (BUSTED). Viewers guess the ending in the comments."""
import math
import numpy as np

from nbs3d.math3d import normalize, rot_y, rot_x, rot_z, ease_in_out
from nbs3d.mesh import Mesh, merge, box, box_bottom, cylinder, wedge
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Sprite, Light
from nbs3d.game import Game, sfx
from nbs3d.vehicles import Car
from nbs3d.physics import Burst
from nbs3d import props3d

FPS = 30
HOOK = 2.6
OUTRO = 3.6
PERIOD = 46.0          # street grid period (m)
STREET = 14.0          # street width
RC = 9.0               # corner radius of the driven line
VMAX, A_LAT, ACC, DEC = 29.0, 17.0, 7.0, 11.0
STEP = 0.5
SLOW = 0.3
G = 9.81


# ---------------------------------------------------------------------- route
def _route(rng, n_seg=7):
    """random walk on the street grid (no revisits) -> list of nodes (i, j)"""
    for attempt in range(200):
        nodes = [(0, 0)]
        d = (1, 0)
        seen = {(0, 0)}
        ok = True
        for k in range(n_seg):
            if k > 0:
                d = (-d[1], d[0]) if rng.random() < 0.5 else (d[1], -d[0])
            L = int(rng.integers(1, 3)) if k > 0 else 2
            for _ in range(L):
                nxt = (nodes[-1][0] + d[0], nodes[-1][1] + d[1])
                if nxt in seen:
                    ok = False
                    break
                nodes.append(nxt)
                seen.add(nxt)
            if not ok:
                break
        if ok:
            return nodes
    return [(i, 0) for i in range(8)]


def _polyline(nodes, tail):
    """dense driven line through the node centres with rounded corners; `tail` metres continue straight at the end"""
    pts = [np.array([n[0] * PERIOD, n[1] * PERIOD], float) for n in nodes]
    out = [pts[0] - (pts[1] - pts[0]) / np.linalg.norm(pts[1] - pts[0]) * 30.0]
    corners = []
    for k in range(1, len(pts) - 1):
        a, b, c = pts[k - 1], pts[k], pts[k + 1]
        d1 = (b - a) / np.linalg.norm(b - a)
        d2 = (c - b) / np.linalg.norm(c - b)
        if abs(d1 @ d2) > 0.99:
            continue
        p1, p2 = b - d1 * RC, b + d2 * RC
        out.append(p1)
        cen = p1 + np.array([-d1[1], d1[0]]) * RC * np.sign(d1[0] * d2[1] - d1[1] * d2[0])
        a0 = math.atan2(p1[1] - cen[1], p1[0] - cen[0])
        a1 = math.atan2(p2[1] - cen[1], p2[0] - cen[0])
        da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        for j in range(1, 16):
            aa = a0 + da * j / 16
            out.append(cen + RC * np.array([math.cos(aa), math.sin(aa)]))
        out.append(p2)
        corners.append({'node': b, 'd_in': d1, 'd_out': d2, 'turn': float(np.sign(d1[0] * d2[1] - d1[1] * d2[0]))})
    dl = (pts[-1] - pts[-2]) / np.linalg.norm(pts[-1] - pts[-2])
    out.append(pts[-1])
    out.append(pts[-1] + dl * tail)
    # resample every STEP metres
    P = [out[0]]
    for q in out[1:]:
        seg = q - P[-1]
        L = np.linalg.norm(seg)
        n = int(L / STEP)
        for j in range(1, n + 1):
            P.append(P[-1] + seg / L * STEP) if j == 1 else P.append(P[-1] + seg / L * STEP)
        if L - n * STEP > 1e-6:
            pass
    P = np.array(P)
    seg = np.diff(P, axis=0)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(seg, axis=1))])
    tang = np.vstack([seg, seg[-1:]])
    tang = tang / np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)
    yaw = np.arctan2(tang[:, 0], tang[:, 1])           # car faces +Z -> yaw so that rot_y(yaw) @ (0,0,1) = tangent
    curv = np.zeros(len(P))
    dy = np.diff(np.unwrap(yaw))
    curv[1:] = np.abs(dy) / STEP
    curv = np.convolve(curv, np.ones(5) / 5, mode='same')
    return P, s, yaw, curv, corners, dl


def _speed_profile(s, curv, v_end_cap=None, cap_from=None):
    v = np.minimum(VMAX, np.sqrt(A_LAT / np.maximum(curv, 1e-4)))
    if v_end_cap is not None:
        v[cap_from:] = np.minimum(v[cap_from:], v_end_cap)
    v[0] = 9.0
    for i in range(1, len(v)):           # accelerate
        v[i] = min(v[i], math.sqrt(v[i - 1] ** 2 + 2 * ACC * (s[i] - s[i - 1])))
    for i in range(len(v) - 2, -1, -1):  # brake in time
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * DEC * (s[i + 1] - s[i])))
    dt = np.diff(s) / np.maximum((v[1:] + v[:-1]) / 2, 0.5)
    tt = np.concatenate([[0], np.cumsum(dt)])
    return v, tt



def _building(w, h, color, lit, seed):
    """cheap city block: body + roof + one quad per window segment (2 triangles each)."""
    rng = np.random.default_rng(seed)
    parts = [box_bottom(w, h, w, color), box(w * 1.03, 0.45, w * 1.03, (95, 95, 105)).moved(0, h + 0.22, 0)]
    V, F, C, E = [], [], [], []
    glass, warm = (70, 105, 150), (255, 214, 120)
    segs = 3
    for fl in range(int((h - 1.0) / 3.2)):
        y0, y1 = 1.0 + fl * 3.2, 2.4 + fl * 3.2
        for side in range(4):
            a = side * math.pi / 2
            n = np.array([math.sin(a), 0, math.cos(a)])
            tng = np.array([math.cos(a), 0, -math.sin(a)])
            for k in range(segs):
                u0 = -w * 0.42 + k * w * 0.84 / segs + 0.25
                u1 = u0 + w * 0.84 / segs - 0.5
                base = n * (w / 2 + 0.03)
                i0 = len(V)
                V += [base + tng * u0 + [0, y0, 0], base + tng * u1 + [0, y0, 0], base + tng * u1 + [0, y1, 0], base + tng * u0 + [0, y1, 0]]
                F += [[i0, i0 + 1, i0 + 2], [i0, i0 + 2, i0 + 3]]
                on = rng.random() < lit
                c = warm if on else glass
                C += [c, c]
                E += [on, on]
    body = merge(parts)
    win = Mesh(np.array(V, float), F, np.array(C, np.float32)) if V else None
    if win is None:
        return body
    m = merge([body, win.decal(-0.03)])
    m.E[len(body.F):] = np.array(E, bool)
    return m

class CityChase(Game):
    ID = 'city_chase'
    NAME = 'City Chase 3D'
    NAME_RU = 'Погоня в городе 3D'
    DESC_RU = 'Беглец на машине уходит от полиции по городу: дрифт на поворотах, полицейские вылетают с трассы, ' \
              'а в финале — прыжок через реку или блокпост. Зрители угадывают концовку.'
    ICON = '🚓'
    MUSIC = 'chase'
    FORMATS = {
        'chase': {'name_ru': 'Уйдёт или нет? (день)', 'name_en': 'Will he escape? (day)', 'config': {'night': False}},
        'night': {'name_ru': 'Ночная погоня', 'name_en': 'Night chase', 'config': {'night': True}},
        'names': {'name_ru': 'Беглец — имя из комментариев', 'name_en': 'Driver from the comments',
                  'config': {'night': False, 'participant_mode': 'names', 'count': 1}},
        'country': {'name_ru': 'Беглец — страна', 'name_en': 'Country driver',
                    'config': {'night': False, 'participant_mode': 'countries', 'count': 1}},
    }
    DEFAULTS = {'duration': 40.0}

    # ------------------------------------------------------------------ plan
    def simulate(self):
        cfg = self.cfg
        seed = int(cfg.get('seed', 1))
        rng = np.random.default_rng(seed * 5021 + 11)
        escape = bool(cfg.get('outcome', 'random') == 'escape' or (cfg.get('outcome', 'random') == 'random' and rng.random() < 0.55))
        players = self.participants(1) if cfg.get('participant_mode') in ('names', 'countries') else []
        nodes = _route(rng, 6)
        tail = 75.0 if escape else 52.0
        P, s, yaw, curv, corners, dl = _polyline(nodes, tail)
        n = len(P)
        end_node_i = int(np.argmin(np.linalg.norm(P - np.array(nodes[-1]) * PERIOD, axis=1)))
        if escape:
            ramp_s = s[end_node_i] + 30.0
            v, tt = _speed_profile(s, curv)
            v_jump = 24.0
        else:
            ramp_s = s[end_node_i] + 34.0           # roadblock position
            v, tt = _speed_profile(s, curv)
        # the getaway car stops following the line at the finale; everything after is scripted
        i_fin = int(np.searchsorted(s, ramp_s))
        t_fin = float(tt[i_fin])
        # police: following with a lag; two of them miss a turn and crash
        n_pol = 4
        lags = [0.75 + 0.55 * k for k in range(n_pol)]
        crash = {}
        cands = [c for c in corners[1:-1]]
        rng.shuffle(cands)
        for k, c in enumerate(cands[:2]):
            who = 1 + k * 2 if 1 + k * 2 < n_pol else n_pol - 1
            ci = int(np.argmin(np.linalg.norm(P - c['node'], axis=1)))
            crash[who] = {'node': c['node'].tolist(), 'd_in': c['d_in'].tolist(), 'turn': c['turn'], 'i': ci}
        # timeline: race -> finale (both use sim time with slow motion parts mapped in _time)
        events = []
        for who, c in crash.items():
            ti = float(np.interp(s[c['i']] - RC, s, tt)) + lags[who]
            c['t_leave'] = ti
            c['t_hit'] = ti + 0.9
            events.append(('crash', c['t_hit'], who))
        events.sort(key=lambda e: e[1])
        fin_len = 4.0 if escape else 3.0
        T_race = t_fin + fin_len
        # video-time segments: (v0, v1, s0, s1)
        segs = []
        vt, st_ = HOOK, 0.0
        slow_marks = [e[1] for e in events] + [t_fin + (0.35 if escape else 1.0)]
        for m in slow_marks:
            a, b = m - 0.25, m + 0.65
            if a <= st_:
                continue
            segs.append((vt, vt + (a - st_), st_, a, 1.0))
            vt += a - st_
            segs.append((vt, vt + (b - a) / SLOW, a, b, SLOW))
            vt += (b - a) / SLOW
            st_ = b
        segs.append((vt, vt + (T_race - st_), st_, T_race, 1.0))
        vt += T_race - st_
        duration = vt + OUTRO
        sim = {'P': P, 's': s, 'yaw': yaw, 'v': v, 'tt': tt, 'nodes': nodes, 'corners': [{k: (v_.tolist() if isinstance(v_, np.ndarray) else v_) for k, v_ in c.items()} for c in corners],
               'escape': escape, 'ramp_s': ramp_s, 'i_fin': i_fin, 't_fin': t_fin, 'T_race': T_race, 'lags': lags,
               'crash': crash, 'segs': segs, 'duration': duration, 'dl': dl.tolist(), 'players': players, 'n_pol': n_pol,
               'v_jump': 24.0, 'night': bool(cfg.get('night'))}
        ev, lines = self._sound_and_lines(sim)
        sim['events'], sim['lines'] = ev, lines
        sim['intensity'] = [(0, 0.6), (HOOK, 0.9), (self._v_of_s(sim, t_fin) - 2, 1.0), (duration - OUTRO, 0.8), (duration, 0.6)]
        return sim

    @staticmethod
    def _v_of_s(sim, st):
        """video time for a sim time"""
        for (v0, v1, s0, s1, r) in sim['segs']:
            if st <= s1:
                return v0 + (st - s0) / r
        return sim['segs'][-1][1]

    def _sound_and_lines(self, sim):
        tr = self.tr
        ev, lines = [], []
        vs = lambda st: self._v_of_s(sim, st)
        who = sim['players'][0]['name'] if sim['players'] else None
        if who:
            lines.append((0.2, tr('Will %s escape the police?' % who, 'Уйдёт ли %s от полиции?' % who, '%s полициядан құтыла ма?' % who), 3))
        else:
            lines.append((0.2, tr('Will he escape the police?', 'Уйдёт ли он от полиции?', 'Ол полициядан құтыла ма?'), 3))
        dur = sim['duration']
        ev.append(sfx(0.0, 'siren', gain_db=-12, duration=round(dur - OUTRO + 1.0, 2)))
        T = sim['T_race']
        rpm = [(vs(t), 1800 + 160 * float(np.interp(t, sim['tt'], sim['v']))) for t in np.arange(0, T, 0.5)]
        rpm = [(a - HOOK, b) for a, b in rpm if a >= HOOK]
        ev.append(sfx(HOOK, 'engine', gain_db=-10, duration=round(vs(T) - HOOK, 2), rpm=rpm or 3000))
        lines.append((HOOK + 0.2, tr('The chase begins!', 'Погоня началась!', 'Қуғын басталды!'), 3))
        drift_said = 0
        for c in sim['corners']:
            i = int(np.argmin(np.linalg.norm(sim['P'] - np.array(c['node']), axis=1)))
            t = float(sim['tt'][i]) - 0.4
            if t < sim['t_fin'] - 1:
                ev.append(sfx(vs(t), 'tire_screech', gain_db=-9))
                if drift_said < 2 and t > 3:
                    lines.append((vs(t) + 0.1, tr('What a drift!', 'Какой дрифт!', 'Керемет дрифт!'), 1))
                    drift_said += 1
        for who_i, c in sim['crash'].items():
            th = c['t_hit']
            ev.append(sfx(vs(c['t_leave']), 'tire_screech', gain_db=-7, pitch=0.8))
            ev.append(sfx(vs(th), 'metal_crash', gain_db=-3, pitch=0.75))
            ev.append(sfx(vs(th) + 0.05, 'glass_break', gain_db=-8, pitch=0.8))
            lines.append((vs(th) + 0.2, tr('Police car down!', 'Минус одна полицейская машина!', 'Бір полиция көлігі істен шықты!'), 3))
        mid = sim['T_race'] * 0.5
        lines.append((vs(mid), tr("They're right behind him!", 'Они прямо за ним!', 'Олар дәл артында!'), 2))
        tf = sim['t_fin']
        if sim['escape']:
            lines.append((vs(tf - 2.6), tr("He's going for the jump!", 'Он идёт на прыжок!', 'Ол секіруге барады!'), 3))
            ev.append(sfx(vs(tf), 'whoosh', gain_db=-5, pitch=0.7))
            ev.append(sfx(vs(tf + 1.15), 'heavy_impact', gain_db=-4, pitch=0.8))
            ev.append(sfx(vs(tf + 2.1), 'splash', gain_db=-3))
            ev.append(sfx(vs(tf + 2.2), 'victory', gain_db=-6))
            ev.append(sfx(vs(tf + 2.3), 'cheer', gain_db=-9))
            lines.append((vs(tf + 1.5), tr('He escaped!', 'Ушёл!', 'Қашып құтылды!'), 3))
        else:
            lines.append((vs(tf - 2.4), tr('Roadblock ahead!', 'Впереди блокпост!', 'Алда тосқауыл!'), 3))
            ev.append(sfx(vs(tf - 0.4), 'tire_screech', gain_db=-4, duration=1.5))
            ev.append(sfx(vs(tf + 0.75), 'metal_crash', gain_db=-3, pitch=0.75))
            ev.append(sfx(vs(tf + 0.75), 'glass_break', gain_db=-8))
            ev.append(sfx(vs(tf + 2.0), 'fail', gain_db=-7))
            lines.append((vs(tf + 1.4), tr('Busted!', 'Попался!', 'Ұсталды!'), 3))
        lines.append((dur - OUTRO + 0.3, tr('Escape or busted? Comment!', 'Ушёл бы ты? Пиши в комментариях!',
                                          'Сен қашып құтылар ма едің? Жаз!'), 2))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    def title_text(self):
        who = self.sim['players'][0]['name'] if self.sim and self.sim['players'] else None
        if who:
            return (self.tr('WILL %s ESCAPE?' % who.upper(), 'УЙДЁТ ЛИ %s?' % who.upper(), '%s ҚҰТЫЛА МА?' % who.upper()),
                    self.tr('Police chase · watch till the end', 'Погоня · смотри до конца', 'Қуғын · соңына дейін көр'))
        return (self.tr('WILL HE ESCAPE?', 'УЙДЁТ ИЛИ НЕТ?', 'ҚҰТЫЛА МА?'),
                self.tr('Police chase · watch till the end', 'Погоня · смотри до конца', 'Қуғын · соңына дейін көр'))

    def cta_text(self):
        return self.tr('Guess the ending next time — comment now!', 'Угадай концовку следующей погони — пиши!',
                       'Келесі қуғынның соңын тап — жаз!')

    # ------------------------------------------------------------------ setup
    def setup(self):
        sim = self.sim
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 9)
        night = sim['night']
        pl = sim['players'][0] if sim['players'] else None
        col = tuple(pl['color']) if pl else [(235, 45, 45), (40, 120, 235), (250, 200, 30), (30, 30, 34)][int(rng.integers(0, 4))]
        self.car = Car(kind=str(rng.choice(['sports', 'sedan', 'sports'])), color=col)
        self.flag = None
        if pl and pl.get('flag'):
            from nbs3d import assets
            img = assets.flag_rect(pl['flag'])
            w = self.car.W * 0.5
            h = w * img.shape[0] / img.shape[1]
            V, F, C = [], [], []
            nx, ny = 12, 8
            for j in range(ny + 1):
                for i in range(nx + 1):
                    V.append([w * (i / nx - 0.5), 0, h * (j / ny - 0.5)])
            for j in range(ny):
                for i in range(nx):
                    a = j * (nx + 1) + i
                    cc = img[min(img.shape[0] - 1, int((j + .5) / ny * img.shape[0])), min(img.shape[1] - 1, int((i + .5) / nx * img.shape[1]))]
                    F += [[a, a + nx + 1, a + nx + 2], [a, a + nx + 2, a + 1]]
                    C += [cc, cc]
            self.flag = Mesh(V, F, np.array(C, np.float32))
        self.police = [Car(kind='sedan', color=(245, 245, 248), police=True, detail=2 if k < 2 else 1) for k in range(sim['n_pol'])]
        self.crash_dented = {}
        # city: buildings on every lot near the route
        nodes = np.array(sim['nodes'])
        lo, hi = nodes.min(0) - 2, nodes.max(0) + 2
        blds = []
        for i in range(int(lo[0]), int(hi[0])):
            for j in range(int(lo[1]), int(hi[1])):
                cx, cz = (i + 0.5) * PERIOD, (j + 0.5) * PERIOD
                for qx in (-1, 1):
                    for qz in (-1, 1):
                        h = float(rng.choice([10, 14, 18, 24, 30, 38]))
                        w = PERIOD / 2 - STREET / 2 - 2.0
                        c = [(215, 160, 120), (150, 175, 215), (230, 205, 150), (170, 120, 140), (205, 210, 200), (120, 165, 150),
                             (235, 185, 175), (160, 160, 185)][int(rng.integers(0, 8))]
                        pos = (cx + qx * (w / 2 + 1.0), 0, cz + qz * (w / 2 + 1.0))
                        full = _building(w, h, c, 0.45 if night else 0.0, int(rng.integers(0, 9999)))
                        simple = merge([box_bottom(w, h, w, c), box(w * 1.02, 0.4, w * 1.02, (90, 90, 100)).moved(0, h + 0.2, 0)])
                        blds.append((np.array(pos), full, simple, h))
        self.blds = blds
        # sidewalks around every block
        sw = []
        for i in range(int(lo[0]), int(hi[0])):
            for j in range(int(lo[1]), int(hi[1])):
                cx, cz = (i + 0.5) * PERIOD, (j + 0.5) * PERIOD
                sw.append(box_bottom(PERIOD - STREET, 0.18, PERIOD - STREET, (175, 175, 180)).moved(cx, 0, cz))
        self.sidewalks = Obj(merge(sw), outline=True, shadow=False)
        # lane markings along all streets in the area
        mk = []
        for i in range(int(lo[0]), int(hi[0]) + 1):
            for zz in np.arange(lo[1] * PERIOD, hi[1] * PERIOD, 6.0):
                mk.append(box(0.18, 0.02, 3.0, (245, 245, 235)).moved(i * PERIOD, 0.01, zz))
        for j in range(int(lo[1]), int(hi[1]) + 1):
            for xx in np.arange(lo[0] * PERIOD, hi[0] * PERIOD, 6.0):
                mk.append(box(3.0, 0.02, 0.18, (245, 245, 235)).moved(xx, 0.01, j * PERIOD))
        self.marks = Obj(merge(mk).decal(-0.05), outline=False, shadow=False)
        # lamps
        lamps = []
        for c in sim['corners']:
            nd = np.array(c['node'])
            for qx in (-1, 1):
                for qz in (-1, 1):
                    lamps.append(np.array([nd[0] + qx * (STREET / 2 + 0.8), 0, nd[1] + qz * (STREET / 2 + 0.8)]))
        self.lamps = lamps
        self.lamp_m = props3d.lamp(6.0)
        trees = []
        for c in sim['corners']:
            nd = np.array(c['node'])
            for dd in (np.array([1, 0]), np.array([0, 1])):
                for sgn in (-1, 1):
                    for o in (1, -1):
                        q = nd + dd * sgn * 20.0 + np.array([-dd[1], dd[0]]) * o * (STREET / 2 + 1.6)
                        trees.append(Obj(props3d.tree_round(3.6, seed=int(abs(q[0] * 7 + q[1] * 3)) % 97), pos=(q[0], 0.18, q[1]), outline=True))
        self.trees = trees
        # crash obstacles: trucks / barriers blocking the straight continuation at the crash corners
        self.obst = []
        for who, c in sim['crash'].items():
            nd = np.array(c['node'])
            d = np.array(c['d_in'])
            p = nd + d * (STREET / 2 + 3.2)
            yaw = math.atan2(d[1], -d[0])
            tr = Car(kind='truck', color=(240, 160, 40), detail=1)
            barr = merge([box(0.5, 1.0, 2.6, (250, 250, 250)).moved(0, 0.5, z) for z in (-3, 0, 3)] +
                         [box(0.52, 0.25, 2.62, (230, 40, 40)).moved(0, 0.55, z) for z in (-3, 0, 3)])
            self.obst.append({'truck': tr, 'pos': np.array([p[0], 0, p[1]]), 'yaw': yaw, 'who': who,
                              'barr': barr, 'bpos': np.array([nd[0] + d[0] * (STREET / 2 - 0.5), 0, nd[1] + d[1] * (STREET / 2 - 0.5)]),
                              'byaw': math.atan2(d[0], d[1])})
        # finale props
        fin = int(sim['i_fin'])
        self.fin_p = np.array([sim['P'][fin][0], 0, sim['P'][fin][1]])
        dl = np.array(sim['dl'])
        self.dl = np.array([dl[0], 0, dl[1]])
        self.fin_yaw = math.atan2(dl[0], dl[1])
        if sim['escape']:
            self.ramp = wedge(6.0, 1.4, 7.0, (230, 200, 40)).rotated(self.fin_yaw + math.pi)
            self.river_c = self.fin_p + self.dl * 15.0
        else:
            self.block = [Car(kind='sedan', color=(245, 245, 248), police=True, detail=1) for _ in range(2)]

    # ------------------------------------------------------------------ state
    def _time(self, t):
        sim = self.sim
        if t < HOOK:      # flash-forward: the middle of the chase from the helicopter
            return 'hook', sim['T_race'] * 0.45 + t * 0.8
        for (v0, v1, s0, s1, r) in sim['segs']:
            if t < v1:
                return ('slow' if r < 1 else 'race'), s0 + (t - v0) * r
        return 'outro', sim['T_race'] + (t - sim['segs'][-1][1]) * 0.25

    def _car_at(self, st):
        """getaway car pose at sim time st -> pos (3,), yaw, pitch, roll, speed"""
        sim = self.sim
        tt, s, P = sim['tt'], sim['s'], sim['P']
        tf = sim['t_fin']
        if st <= tf:
            sv = float(np.interp(st, tt, s))
            i = min(len(P) - 1, int(sv / STEP))
            p = np.array([np.interp(sv, s, P[:, 0]), 0.0, np.interp(sv, s, P[:, 1])])
            yaw = float(np.interp(sv, s, np.unwrap(sim['yaw'])))
            vel = float(np.interp(st, tt, sim['v']))
            # drift: heading leads the path in corners
            k = 0.0
            for c in sim['corners']:
                nd = np.array(c['node'])
                dd = np.linalg.norm(p[[0, 2]] - nd)
                if dd < RC * 1.9:
                    k = c['turn'] * 0.42 * (1 - dd / (RC * 1.9))
            return p, yaw + k, 0.0, -k * 0.15, vel
        a = st - tf
        pf = np.array([sim['P'][sim['i_fin']][0], 0, sim['P'][sim['i_fin']][1]])
        if sim['escape']:
            return self._jump(pf, a, sim['v_jump'])
        # busted: brake hard, slide sideways into the roadblock
        v0 = float(np.interp(tf, sim['tt'], sim['v']))
        dec = 14.0
        xi = 13.0
        disc = max(0.0, v0 * v0 - 2 * dec * xi)
        ai = (v0 - math.sqrt(disc)) / dec if disc > 0 else v0 / dec
        if a < ai:
            x = v0 * a - 0.5 * dec * a * a
            spin = math.radians(75) * (a / ai) ** 2
            return pf + self.dl * x, self.fin_yaw + spin, 0.0, 0.0, max(0.0, v0 - dec * a)
        b = a - ai
        x = xi + 0.7 * (1 - math.exp(-b * 9))
        spin = math.radians(75) + math.radians(20) * (1 - math.exp(-b * 5))
        return pf + self.dl * x, self.fin_yaw + spin, 0.0, 0.0, 0.0

    def _jump(self, pf, a, v, river=False):
        """ramp (7 m, 1.4 m high) then a ballistic flight; slow cars land in the river and sink"""
        d = self.dl
        th = math.atan2(1.4, 7.0)
        tr = 7.0 / v
        if a < tr:
            x = v * a
            return pf + d * x + np.array([0, 1.4 * x / 7.0, 0]), self.fin_yaw, -th, 0.0, v
        b = a - tr
        vx, vy = v * math.cos(th), v * math.sin(th)
        t_land = (vy + math.sqrt(vy * vy + 2 * G * 1.4)) / G
        if b < t_land:
            x = 7.0 + vx * b
            y = 1.4 + vy * b - 0.5 * G * b * b
            pitch = -math.atan2(vy - G * b, vx) * 0.8
            return pf + d * x + np.array([0, y, 0]), self.fin_yaw, pitch, 0.0, v
        xl = 7.0 + vx * t_land
        c = b - t_land
        if 8.0 < xl < 22.0:          # in the river: sink nose first
            y = -min(1.6, c * 1.3)
            return pf + d * (xl + min(1.5, c * 2.0)) + np.array([0, y, 0]), self.fin_yaw, math.radians(min(35, c * 40)), 0.0, 0.0
        stop = vx / 9.0
        c = min(c, stop)
        x = xl + vx * c - 0.5 * 9.0 * c * c
        pitch = math.radians(-4) * math.exp(-c * 6) * math.cos(c * 20)
        return pf + d * x, self.fin_yaw, pitch, 0.0, max(0.0, vx - 9.0 * c)

    def _police_at(self, k, st):
        sim = self.sim
        lag = sim['lags'][k] * (1.0 - 0.25 * min(1.0, st / sim['T_race']))
        c = sim['crash'].get(k)
        if c is not None and st > c['t_leave']:
            # missed the turn: straight on, decelerating, spinning into the obstacle
            p0, yaw0, _, _, v0 = self._car_at(c['t_leave'] - lag)
            d = np.array([c['d_in'][0], 0, c['d_in'][1]])
            a = st - c['t_leave']
            dist_to = np.linalg.norm(np.array(c['node']) - p0[[0, 2]]) + STREET / 2 + 0.6
            tl = c['t_hit'] - c['t_leave']
            if a < tl:
                x = dist_to * (a / tl) * (1.2 - 0.2 * a / tl)
                spin = 0.6 * c['turn'] * (a / tl) ** 2
            else:
                b = a - tl
                x = dist_to - 1.4 * (1 - math.exp(-b * 4))
                spin = 0.6 * c['turn'] + 0.5 * c['turn'] * (1 - math.exp(-b * 3))
            yaw = math.atan2(d[0], d[2]) + spin
            return np.array([p0[0], 0, p0[2]]) + d * x, yaw, 0.0, 0.0, 0.0, True
        if st - lag > sim['t_fin']:
            pf = np.array([sim['P'][sim['i_fin']][0], 0, sim['P'][sim['i_fin']][1]])
            if sim['escape'] and k == 0:          # the first police car tries the jump - too slow, into the river
                p, y_, pi_, r_, v_ = self._jump(pf, st - lag - sim['t_fin'], 13.0)
                return p, y_, pi_, r_, v_, False
            gap = 9.0 + 6.5 * k
            p = pf - self.dl * gap + np.cross(self.dl, [0, 1, 0]) * (1.6 if k % 2 else -1.6)
            return p, self.fin_yaw + (0.25 if k % 2 else -0.25), 0.0, 0.0, 0.0, False
        sp, yaw, pitch, roll, vel = self._car_at(max(0.0, st - lag))
        side = np.cross([math.sin(yaw), 0, math.cos(yaw)], [0, 1, 0])
        return sp + side * (1.2 if k % 2 else -1.2), yaw, pitch, roll, vel, False

    # ------------------------------------------------------------------ frames
    def frame(self, t):
        sim = self.sim
        ph, st = self._time(t)
        self._ph = (ph, st)
        night = sim['night']
        sc = Scene(sky='night' if night else 'day', ground=Ground(kind='asphalt', tile=6), fog=Fog(70, 260 if not night else 170),
                   outline_px=2.0, bloom=0.55 if night else 0.25, exposure=0.95 if night else 1.0,
                   light=Light(ambient=0.3, strength=0.38) if night else None)
        cp, cyaw, cpitch, croll, cv = self._car_at(st)
        cam = self._camera(ph, st, t, cp, cyaw, cv)
        self._cam = cam
        cpos = np.asarray(cam.pos)
        sc.add(self.sidewalks, self.marks)
        for (p, full, simple, h) in self.blds:
            d = np.linalg.norm(p - cpos)
            if d > 230:
                continue
            sc.add(Obj(full if d < 120 else simple, pos=p, outline=True, shadow=False))
        for tr_ in self.trees:
            if np.linalg.norm(tr_.pos - cpos) < 75:
                sc.add(tr_)
        for lp in self.lamps:
            if np.linalg.norm(lp - cpos) < 120:
                sc.add(Obj(self.lamp_m, pos=lp, outline=True, shadow=False))
                if night:
                    sc.add_sprite(Sprite(lp + np.array([0, 6.0, 0]), radius=1.6, color=(255, 220, 150), alpha=0.6, kind='glow'))
        for ob in self.obst:
            for o in ob['truck'].objs(pos=ob['pos'], R=rot_y(ob['yaw'])):
                sc.add(o)
            sc.add(Obj(ob['barr'], pos=ob['bpos'], rot=rot_y(ob['byaw']), outline=True, shadow=False))
        # getaway car
        R = rot_y(cyaw) @ rot_x(cpitch) @ rot_z(croll)
        spin = -float(np.interp(min(st, sim['t_fin']), sim['tt'], sim['s'])) / 0.36
        for o in self.car.objs(pos=cp, R=R, wheel_spin=spin, t=st):
            sc.add(o)
        if self.flag is not None:
            sc.add(Obj(self.flag, pos=cp + R @ np.array([0, self.car.Hh + 0.03, -0.3]), rot=R, outline=False, shadow=False, bias=-0.05))
        if night:
            for lp in self.car.light_points(cp, R):
                sc.add_sprite(Sprite(lp, radius=0.9, color=(255, 245, 210), alpha=0.7, kind='glow'))
        # drift smoke
        if cv > 8 and ph != 'hook':
            for c in sim['corners']:
                if np.linalg.norm(cp[[0, 2]] - np.array(c['node'])) < RC * 1.6:
                    for j in range(6):
                        back = cp - R @ np.array([0, 0, 1.6]) + np.array([math.sin(j * 1.9) * 0.6, 0.3 + 0.1 * j, math.cos(j * 2.7) * 0.6])
                        sc.add_sprite(Sprite(back, radius=0.5 + 0.12 * j, color=(225, 225, 230), alpha=0.35, kind='soft'))
        # police
        for k, car in enumerate(self.police):
            pp, pyaw, ppitch, proll, pv, crashed = self._police_at(k, st)
            if np.linalg.norm(pp - cpos) > 160:
                continue
            Rp = rot_y(pyaw)
            if crashed and k not in self.crash_dented and st >= sim['crash'][k]['t_hit']:
                car.dent(pp + Rp @ np.array([0, 0.7, car.L / 2]), Rp @ np.array([0, 0, -1.0]), radius=1.3, depth=0.55, pos=pp, R=Rp)
                car.dent(pp + Rp @ np.array([0.6, 0.9, car.L / 2 - 0.3]), Rp @ np.array([0, -0.4, -1.0]), radius=0.9, depth=0.3, pos=pp, R=Rp)
                self.crash_dented[k] = True
            for o in car.objs(pos=pp, R=Rp, wheel_spin=-st * pv / 0.36, t=st):
                sc.add(o)
            if not crashed or st < sim['crash'][k]['t_hit'] + 3:
                on = int(st * 6 + k) % 2
                top = pp + np.array([0, car.Hh + 0.3, 0])
                sc.add_sprite(Sprite(top + Rp @ np.array([0.25, 0, -0.15]), radius=0.9 if night else 0.55,
                                     color=(255, 50, 50) if on else (60, 110, 255), alpha=0.7 if night else 0.45, kind='glow'))
            if crashed and st >= sim['crash'][k]['t_hit']:
                a = st - sim['crash'][k]['t_hit']
                for j in range(6):
                    phs = (a * 0.8 + j / 6) % 1.0
                    sc.add_sprite(Sprite(pp + np.array([0, 1.2 + phs * 2.6, 0]) + Rp @ np.array([0, 0, 1.4]),
                                         radius=0.4 + 0.8 * phs, color=(110, 110, 115), alpha=0.4 * (1 - phs), kind='soft'))
                if a < 1.2:
                    sp_ = Burst(sim['crash'][k]['t_hit'], pp + Rp @ np.array([0, 0.7, car.L / 2]), n=30, speed=7, spread=1.5, up=0.5,
                                life=0.9, seed=k, floor_y=0.03, colors=((255, 230, 120), (255, 160, 40)), size=0.06, kind='cube', drag=1.2)
                    o = sp_.mesh_obj(st)
                    if o is not None:
                        sc.add(o)
        self._finale(sc, st)
        return sc, cam

    def _finale(self, sc, st):
        sim = self.sim
        fp, d, yaw = self.fin_p, self.dl, self.fin_yaw
        side = np.cross(d, [0, 1, 0])
        if sim['escape']:
            sc.add(Obj(self.ramp, pos=fp + d * 4.0, outline=True))
            # river: dark water channel across the street + far bank road
            rv = merge([box_bottom(120.0, 0.03, 14.0, (30, 80, 130)).rotated(yaw).moved(*self.river_c),
                        box_bottom(120.0, 0.6, 1.0, (120, 120, 125)).rotated(yaw).moved(*(self.river_c - d * 7.5)),
                        box_bottom(120.0, 0.6, 1.0, (120, 120, 125)).rotated(yaw).moved(*(self.river_c + d * 7.5))])
            sc.add(Obj(rv, outline=True, shadow=False))
            tf = sim['t_fin']
            ts = tf + sim['lags'][0] * (1.0 - 0.25 * min(1.0, st / sim['T_race'])) + 7.0 / 13.0 + 0.85
            if ts <= st < ts + 1.6:
                sp = Burst(ts, fp + d * 18.0 + side * 1.2, n=40, speed=6, spread=1.2, up=0.9, life=1.4, seed=7, floor_y=-0.2,
                           colors=((220, 240, 255), (160, 200, 240), (255, 255, 255)), size=0.25, kind='cube', drag=1.0)
                o = sp.mesh_obj(st)
                if o is not None:
                    sc.add(o)
        else:
            for k, car in enumerate(self.block):
                p = fp + d * 16.0 + side * (2.4 if k == 0 else -2.4)
                for o in car.objs(pos=p, R=rot_y(yaw + math.pi / 2 + (0.2 if k else -0.2)), t=st):
                    sc.add(o)
                on = int(st * 6 + k) % 2
                sc.add_sprite(Sprite(p + np.array([0, 1.8, 0]), radius=0.8, color=(255, 50, 50) if on else (60, 110, 255), alpha=0.6, kind='glow'))
            tf = sim['t_fin']
            if st > tf + 0.75 and not getattr(self, '_dented', False):
                p, cy, _, _, _ = self._car_at(tf + 0.75)
                Rr = rot_y(cy)
                self.car.dent(p + Rr @ np.array([0.9, 0.7, 0.5]), Rr @ np.array([-1.0, 0, 0]), radius=1.2, depth=0.45, pos=p, R=Rr)
                self._dented = True
            if tf - 0.4 < st < tf + 2.5:
                p, cy, _, _, v = self._car_at(st)
                for j in range(8):
                    sc.add_sprite(Sprite(p + np.array([math.sin(j * 2.2), 0.3 + 0.1 * j, math.cos(j * 1.6)]) * 0.9,
                                         radius=0.6 + 0.15 * j, color=(225, 225, 230), alpha=0.35 * min(1.0, v / 10 + 0.3), kind='soft'))

    def _camera(self, ph, st, t, cp, cyaw, cv):
        sim = self.sim
        fwd = np.array([math.sin(cyaw), 0, math.cos(cyaw)])
        if ph == 'hook':
            return Camera(pos=cp - fwd * 14 + np.array([0, 24, 0]), target=cp + fwd * 6, fov=55)
        tf = sim['t_fin']
        if st > tf - 1.2:              # finale: camera at the side of the ramp / roadblock, slowly pushing in
            fp, d = self.fin_p, self.dl
            side = np.cross(d, [0, 1, 0])
            if ph == 'outro' or st > tf + 1.8:
                a = min(1.0, max(0.0, (st - tf - 1.8) / 4.0))
                p_, y_, _, _, _ = self._car_at(st)
                tgt = p_ + np.array([0, 0.8, 0])
                cam0 = fp + d * (3.0 if sim['escape'] else -3.0) + side * 4.8 + np.array([0, 5.0, 0])
                return Camera(pos=cam0 * (1 - a * 0.45) + (tgt + side * 3.0 + np.array([0, 2.4, 0])) * a * 0.45, target=tgt, fov=54)
            if sim['escape']:
                return Camera(pos=fp + d * 3.0 + side * 5.0 + np.array([0, 4.5, 0]), target=fp + d * 16.0 + np.array([0, 1.5, 0]), fov=56)
            return Camera(pos=fp - d * 3.0 + side * 4.5 + np.array([0, 5.2, 0]), target=fp + d * 13.0 + np.array([0, 0.6, 0]), fov=54)
        for who, c in sim['crash'].items():      # police crash: corner camera
            if c['t_leave'] - 0.8 < st < c['t_hit'] + 1.4:
                nd = np.array(c['node'])
                din = np.array(c['d_in'])
                outer = nd + din * 3.0 - np.array([-din[1], din[0]]) * c['turn'] * 10.0
                return Camera(pos=(outer[0], 5.5, outer[1]), target=(nd[0] + din[0] * 5, 0.8, nd[1] + din[1] * 5), fov=58)
        # cycle: front (ahead, looking back at the car and the police), heli (over the police), chase (short)
        sv = float(np.interp(st, sim['tt'], sim['s']))
        P = sim['P']
        k = int((st + 1.0) / 4.2) % 4
        ys = float(np.interp(sv, sim['s'], np.unwrap(sim['yaw'])))
        if k in (0, 2):
            ahead = sv + 15.0
            ya = float(np.interp(ahead, sim['s'], np.unwrap(sim['yaw'])))
            if abs(ya - ys) < 0.2 and ahead < sim['s'][-1]:
                q = np.array([np.interp(ahead, sim['s'], P[:, 0]), 3.0, np.interp(ahead, sim['s'], P[:, 1])])
                side = np.array([math.cos(ys), 0, -math.sin(ys)])
                return Camera(pos=q + side * 2.2, target=cp + np.array([0, 0.9, 0]) - fwd * 5.0, fov=52)
            k = 1
        if k == 1:      # helicopter over the last police car, looking at the whole chase
            last = sim['n_pol'] - 1
            while last > 0 and last in sim['crash'] and st > sim['crash'][last]['t_leave']:
                last -= 1
            pp = self._police_at(last, st)[0]
            return Camera(pos=pp - fwd * 8 + np.array([0, 21, 0]), target=(cp + pp) / 2 + fwd * 4, fov=55)
        back = max(0.0, sv - 9.0)
        q = np.array([np.interp(back, sim['s'], P[:, 0]), 3.0, np.interp(back, sim['s'], P[:, 1])])
        return Camera(pos=q, target=cp + fwd * 6 + np.array([0, 0.6, 0]), fov=56)

    # ------------------------------------------------------------------ HUD
    def hud(self, img, t):
        from nbs3d import hud
        from PIL import ImageDraw
        sim = self.sim
        ph, st = self._ph
        u = img.width / 1080.0
        if ph == 'hook':
            return
        tf = sim['t_fin']
        if ph == 'outro' or st > tf + 1.6:
            if sim['escape']:
                hud.banner(img, self.tr('ESCAPED!', 'УШЁЛ!', 'ҚҰТЫЛДЫ!'), y=820, k=1.0, size=140, color=(90, 230, 120))
            else:
                hud.banner(img, self.tr('BUSTED!', 'ПОПАЛСЯ!', 'ҰСТАЛДЫ!'), y=820, k=1.0, size=140, color=(255, 70, 70))
            return
        # distance to the finale
        sv = float(np.interp(min(st, tf), sim['tt'], sim['s']))
        left = max(0.0, sim['ramp_s'] - sv)
        lab = '%s: %d %s' % (self.tr('SAFE ZONE', 'ДО СПАСЕНИЯ', 'ҚҰТЫЛУҒА'), int(left), self.tr('m', 'м', 'м'))
        w = hud.text_size(lab, 42 * u)[0] / u + 80
        hud.panel(img, ((540 - w / 2) * u, 160 * u, (540 + w / 2) * u, 228 * u), (12, 12, 22, 210), 32, border=(255, 200, 61), border_w=4)
        hud.text(img, (540 * u, 194 * u), lab, 42, (255, 200, 61), anchor='mm', stroke=4, shadow=False)
        hud.progress(img, (190, 250), 700, 1.0 - left / max(1.0, sim['ramp_s']), color=(90, 220, 120), h=22)
        # wanted stars
        stars = 3 + int(2 * min(1.0, st / max(1.0, tf)))
        dr = ImageDraw.Draw(img)
        for i in range(5):
            cx, cy, r = (785 + i * 56) * u, 330 * u, 24 * u
            pts = []
            for j in range(10):
                a = -math.pi / 2 + j * math.pi / 5
                rr = r if j % 2 == 0 else r * 0.45
                pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
            dr.polygon(pts, fill=(255, 205, 60) if i < stars else (60, 60, 70), outline=(20, 18, 24))
        # speed + police count
        hud.text(img, (60 * u, 330 * u), '%d %s' % (int(float(np.interp(min(st, tf), sim['tt'], sim['v'])) * 3.6), self.tr('KM/H', 'КМ/Ч', 'КМ/САҒ')),
                 52, (255, 255, 255), anchor='lm', stroke=6)
        downs = sum(1 for k, c in sim['crash'].items() if st >= c['t_hit'])
        hud.text(img, (60 * u, 395 * u), '%s: %d' % (self.tr('POLICE', 'ПОЛИЦИЯ', 'ПОЛИЦИЯ'), sim['n_pol'] - downs), 40,
                 (150, 190, 255), anchor='lm', stroke=5)
        for k, c in sim['crash'].items():
            if c['t_hit'] <= st < c['t_hit'] + 1.6:
                hud.banner(img, self.tr('POLICE DOWN!', 'ПОЛИЦИЯ В АУТЕ!', 'ПОЛИЦИЯ ІСТЕН ШЫҚТЫ!'), y=1040, k=min(1.0, (st - c['t_hit']) / 0.25),
                           size=80, color=(255, 200, 61))
        if not sim['escape'] and tf - 2.6 < st < tf:
            hud.banner(img, self.tr('ROADBLOCK!', 'БЛОКПОСТ!', 'ТОСҚАУЫЛ!'), y=1040, k=min(1.0, (st - tf + 2.6) / 0.3), size=88, color=(255, 70, 70))
        if sim['escape'] and tf - 2.4 < st < tf + 0.6:
            hud.banner(img, self.tr('JUMP!', 'ПРЫЖОК!', 'СЕКІРІС!'), y=1040, k=min(1.0, (st - tf + 2.4) / 0.3), size=88, color=(90, 220, 255))
