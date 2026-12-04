"""CRASH LAB 3D - car crash tests with crumpling bodies.
Formats: speed ladder against a concrete wall (30 -> 250 km/h), car vs obstacles (tyres, crates, pole, truck,
wall) and head-on duels between two participants' cars. Every crash is shown at full speed, then in slow motion
from the side lab camera, then a damage reveal; the video ends with a damage chart."""
import math
import numpy as np

from nbs3d.math3d import normalize, rot_x, rot_y, rot_z, ease_in_out
from nbs3d.mesh import Mesh, merge, box, box_bottom, cylinder, torus
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Sprite
from nbs3d.game import Game, sfx
from nbs3d.vehicles import Car
from nbs3d.physics import Burst
from nbs3d import props3d

FPS = 30
HOOK = 2.4
END = 4.0
TITLE = 0.7          # per run: "TEST 3 · 100 KM/H" while the car waits
APPROACH = 1.9       # full-speed run-up (video seconds)
SLOW_PRE, SLOW_POST, SLOW_RATE = 0.12, 0.5, 0.2       # slow motion window around the impact (sim seconds)
REVEAL = 1.9
G = 9.81

MASS = {'kart': 0.25, 'sports': 1.35, 'sedan': 1.5, 'suv': 2.2, 'van': 2.5, 'truck': 7.5, 'bus': 11.0}
KIND_NAMES = {'sedan': ('Sedan', 'Седан', 'Седан'), 'sports': ('Sports car', 'Спорткар', 'Спорткар'),
              'suv': ('SUV', 'Внедорожник', 'Жол талғамайтын көлік'), 'van': ('Van', 'Фургон', 'Фургон'),
              'truck': ('Truck', 'Грузовик', 'Жүк көлігі'), 'bus': ('Bus', 'Автобус', 'Автобус'), 'kart': ('Kart', 'Карт', 'Карт')}
OBSTACLES = {'tyres': ('Wall of tyres', 'Стена из шин', 'Шина қабырғасы'),
             'crates': ('Wooden crates', 'Деревянные ящики', 'Ағаш жәшіктер'),
             'pole': ('Lamp post', 'Фонарный столб', 'Шам бағаны'),
             'truck': ('Parked truck', 'Грузовик', 'Тұрған жүк көлігі'),
             'wall': ('Concrete wall', 'Бетонная стена', 'Бетон қабырға')}
CAR_COLORS = [(220, 40, 40), (40, 110, 220), (250, 200, 40), (40, 160, 90), (245, 120, 30), (150, 70, 200), (235, 235, 240)]


def kmh(v):
    return v / 3.6


def crush_depth(v_kmh):
    """frontal crush (m) of a car that loses v_kmh against a rigid barrier"""
    v = max(0.0, float(v_kmh))
    return float(min(2.3, 0.0019 * v ** 1.4 * (1 - 0.2 * max(0.0, (v - 100) / 150.0))))


def damage_pct(c, profile='flat'):
    k = 1.25 if profile == 'pole' else 1.0
    return int(round(100 * min(1.0, k * c / 2.3) ** 0.8))


def crush_vertices(V0, L, c, profile='flat', seed=0, side=1):
    """Deform a car (local +Z = front) as if its front (side=1) or rear (side=-1) was pushed in by c metres.
    profile: 'flat' (wall / car / truck), 'pole' (narrow centre impact), 'soft' (tyres). Stateless - always from
    the rest vertices, so any frame can be rendered independently."""
    V = np.array(V0, np.float64)
    if c <= 1e-4:
        return V, np.zeros(len(V))
    u = V[:, 2] * side
    front = L / 2 + 0.05
    if profile == 'pole':
        cx = c * (0.25 + 0.95 * np.exp(-(V[:, 0] / 0.42) ** 2))
    elif profile == 'soft':
        cx = c * (0.75 + 0.25 * np.cos(np.clip(V[:, 0] / 1.2, -1.5, 1.5)))
    else:
        cx = np.full(len(V), c)
    limit = front - cx
    over = u > limit
    amt = np.where(over, np.clip((u - limit) / np.maximum(cx, 1e-3), 0, 1), 0.0)
    u2 = np.where(over, limit + (u - limit) * 0.13, u)
    rng = np.random.default_rng(seed)
    nz = rng.normal(0, 1, V.shape)
    s = min(1.0, c / 0.45)
    V[:, 2] = u2 * side
    V[:, 0] += nz[:, 0] * 0.05 * amt * s
    V[:, 1] += nz[:, 1] * 0.06 * amt * s - 0.1 * amt * min(1.0, c)
    near = np.clip(1 - np.abs(u - limit) / 0.7, 0, 1) * (~over)
    V[:, 1] += 0.14 * near * min(1.0, c / 0.9) * (V[:, 1] > 0.75)       # hood / roof buckles up behind the crush
    V[:, 0] *= 1.0 + 0.06 * amt * s                                       # crumpled zone bulges sideways
    V[:, 1] = np.maximum(V[:, 1], 0.1)
    return V, amt


class _CarState:
    """One car in one crash: rest geometry + analytic motion along world X."""
    def __init__(self, kind, color, x0, v, direction, crush, profile, seed, flag_img=None):
        self.kind, self.color, self.dir = kind, color, direction
        self.car = Car(kind=kind, color=color)
        self.L, self.W, self.H = self.car.L, self.car.W, self.car.Hh
        self.V0 = self.car.body_rest.copy()
        self.C0 = self.car.body.C.copy()
        self.parts0 = {k: m.V.copy() for k, m in self.car.parts.items()}
        self.wheels0 = {k: p.copy() for k, p in self.car.wheel_pos.items()}
        self.x0, self.v, self.crush, self.profile, self.seed = x0, v, crush, profile, seed
        self.flag = None
        if flag_img is not None:
            self.flag = _roof_flag(flag_img, self.W * 0.55)
        self.c_now = -1.0

    def set_crush(self, c):
        if abs(c - self.c_now) < 1e-4:
            return
        self.c_now = c
        V, amt = crush_vertices(self.V0, self.L, c, self.profile, self.seed)
        body = self.car.body
        F = body.F
        fa = amt[F].mean(1)
        C = self.C0 * (1 - 0.45 * fa[:, None]) + np.array([0.35, 0.35, 0.36], np.float32) * (0.3 * fa[:, None])
        self.car.body = Mesh(V, F, np.clip(C, 0, 1).astype(np.float32), body.E, body.B)
        for k, m in self.car.parts.items():
            pv, _ = crush_vertices(self.parts0[k], self.L, c, self.profile, self.seed + 7)
            self.car.parts[k] = Mesh(pv, m.F, m.C, m.E, m.B)
        r = self.car.wheel_r if hasattr(self.car, 'wheel_r') else 0.36
        for k, p in self.wheels0.items():
            q = p.copy()
            if k in ('wheel_fl', 'wheel_fr'):
                lim = self.L / 2 + 0.05 - c
                if q[2] + r * 0.6 > lim:
                    q[2] = lim - r * 0.6
                    q[1] = max(r * 0.8, q[1] - 0.06 * min(1.0, c))
            self.car.wheel_pos[k] = q


def _roof_flag(img, w):
    h = w * img.shape[0] / img.shape[1]
    nx, ny = 12, 8
    V, F, C = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            V.append([w * (i / nx - 0.5), 0.0, h * (j / ny - 0.5)])
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            col = img[min(img.shape[0] - 1, int((j + 0.5) / ny * img.shape[0])), min(img.shape[1] - 1, int((i + 0.5) / nx * img.shape[1]))]
            F += [[a, a + nx + 1, a + nx + 2], [a, a + nx + 2, a + 1]]
            C += [col, col]
    return Mesh(V, F, np.array(C, np.float32))


def _motion(x0, v, xc, tc, T_c, v_f, decel, tt):
    """centre position along X for a car that starts at x0 with velocity v, meets the obstacle at time tc,
    changes its velocity to v_f during T_c (linear), then slides to a stop with |decel|."""
    if tt <= tc:
        return x0 + v * tt, v
    tau = tt - tc
    if tau <= T_c:
        return xc + v * tau + (v_f - v) * tau * tau / (2 * T_c), v + (v_f - v) * tau / T_c
    x1 = xc + v * T_c + (v_f - v) * T_c / 2
    tau -= T_c
    if abs(v_f) < 1e-6:
        return x1, 0.0
    ts = abs(v_f) / decel
    tau = min(tau, ts)
    sgn = 1 if v_f > 0 else -1
    return x1 + v_f * tau - sgn * 0.5 * decel * tau * tau, v_f - sgn * decel * tau


# ---------------------------------------------------------------------- the game
class CrashLab(Game):
    ID = 'crash_lab'
    NAME = 'Crash Lab 3D'
    NAME_RU = 'Краш-тест 3D'
    DESC_RU = 'Краш-тесты с мнущимися кузовами: удар о стену на 30–250 км/ч, машина против препятствий, лобовые ' \
              'столкновения двух машин. Замедленный повтор, разбор повреждений и график в конце.'
    ICON = '💥'
    MUSIC = 'chase'
    FORMATS = {
        'speed_test': {'name_ru': 'Удар о стену: 30–250 км/ч', 'name_en': 'Car vs wall: 30–250 km/h', 'config': {'mode': 'speed'}},
        'obstacles': {'name_ru': 'Машина против препятствий', 'name_en': 'Car vs obstacles', 'config': {'mode': 'obstacles'}},
        'head_on': {'name_ru': 'Лобовое: страна против страны', 'name_en': 'Head-on: country vs country',
                    'config': {'mode': 'head_on', 'participant_mode': 'countries', 'count': 2}},
        'head_on_names': {'name_ru': 'Лобовое: имена из комментариев', 'name_en': 'Head-on: comment names',
                          'config': {'mode': 'head_on', 'participant_mode': 'names', 'count': 2}},
    }
    DEFAULTS = {'duration': 42.0}

    # ------------------------------------------------------------------ plan
    def simulate(self):
        cfg = self.cfg
        seed = int(cfg.get('seed', 1))
        rng = np.random.default_rng(seed * 4241 + 9)
        mode = cfg.get('mode', 'speed')
        runs = []
        players = []
        if mode == 'head_on':
            players = self.participants(2)
            kinds_pool = [('sedan', 'sedan'), ('sports', 'suv'), ('sedan', 'van'), ('suv', 'truck'), ('sports', 'sedan'),
                          ('sedan', 'truck'), ('van', 'bus'), ('suv', 'van')]
            picks = [kinds_pool[int(i)] for i in rng.choice(len(kinds_pool), 4, replace=False)]
            speeds = [50, 90, 130, 180]
            for k, (ka, kb) in enumerate(picks):
                if rng.random() < 0.5:
                    ka, kb = kb, ka
                runs.append({'type': 'head_on', 'kinds': (ka, kb), 'speed': speeds[k]})
        elif mode == 'obstacles':
            kind = str(rng.choice(['sedan', 'sports', 'suv']))
            col = CAR_COLORS[int(rng.integers(0, len(CAR_COLORS)))]
            for ob in ['tyres', 'crates', 'pole', 'truck', 'wall']:
                runs.append({'type': 'obstacle', 'obstacle': ob, 'kind': kind, 'color': col, 'speed': 100})
        else:
            kind = str(rng.choice(['sedan', 'sedan', 'sports', 'suv']))
            col = CAR_COLORS[int(rng.integers(0, len(CAR_COLORS)))]
            for v in [30, 60, 100, 150, 250]:
                runs.append({'type': 'wall', 'kind': kind, 'color': col, 'speed': v})
        t = HOOK
        for k, r in enumerate(runs):
            r['no'] = k + 1
            self._plan_run(r, rng)
            r['t0'] = t
            r['t_go'] = t + TITLE
            # sim time 0 = start of the run-up; impact happens at sim time r['tc']
            r['v_pre'] = r['t_go'] + r['tc'] - SLOW_PRE                       # video time when slow-mo starts
            r['v_slow_end'] = r['v_pre'] + (SLOW_PRE + SLOW_POST) / SLOW_RATE
            r['t1'] = r['v_slow_end'] + REVEAL
            t = r['t1']
            r['seed'] = int(rng.integers(0, 10 ** 6))
        duration = t + END
        ev, lines = self._sound_and_lines(runs, players, duration)
        return {'duration': duration, 'runs': runs, 'players': players, 'mode': mode, 'events': ev, 'lines': lines,
                'intensity': [(0, 0.5), (HOOK, 0.8), (duration - END, 1.0), (duration, 0.7)]}

    def _plan_run(self, r, rng):
        """analytic crash: who hits what, crush depths, timings"""
        v_kmh = r['speed']
        tc = APPROACH                         # sim time of the impact
        r['tc'] = tc
        if r['type'] == 'head_on':
            ka, kb = r['kinds']
            ma, mb = MASS[ka], MASS[kb]
            va, vb = kmh(v_kmh), -kmh(v_kmh)
            vf = (ma * va + mb * vb) / (ma + mb)
            dva, dvb = abs(va - vf) * 3.6, abs(vb - vf) * 3.6
            Ta = Car(kind=ka).L
            Tb = Car(kind=kb).L
            ca, cb = min(0.55 * Ta, crush_depth(dva * 0.85)), min(0.55 * Tb, crush_depth(dvb * 0.85))
            xa0, xb0 = -va * tc - Ta / 2, -vb * tc + Tb / 2       # fronts meet at x = 0 at time tc
            Tcr = 2 * (ca + cb) / (va - vb)
            r.update(ca=ca, cb=cb, vf=vf, xa0=xa0, xb0=xb0, Tcr=Tcr, La=Ta, Lb=Tb, dmg=(damage_pct(ca), damage_pct(cb)),
                     dva=dva, dvb=dvb)
            return
        v = kmh(v_kmh)
        kind = r['kind']
        L = Car(kind=kind).L
        ob = r.get('obstacle', 'wall')
        prof, k_crush, e, vf_k = 'flat', 1.0, 0.08, 0.0
        if r['type'] == 'obstacle':
            if ob == 'tyres':
                prof, k_crush, e = 'soft', 0.28, 0.3
            elif ob == 'crates':
                prof, k_crush, vf_k = 'flat', 0.22, 0.55
            elif ob == 'pole':
                prof, k_crush = 'pole', 0.95
            elif ob == 'truck':
                prof, k_crush, vf_k = 'flat', 0.85, MASS[kind] / (MASS[kind] + MASS['truck'])
        c = crush_depth(v_kmh) * k_crush
        x_face = 0.0                          # obstacle face at x = 0
        x0 = x_face - L / 2 - v * tc
        vf = v * vf_k if vf_k > 0 else -e * v
        Tcr = max(0.03, 2 * c / max(1e-3, v - vf)) if c > 0 else 0.05
        r.update(c=c, profile=prof, vf=vf, x0=x0, Tcr=Tcr, L=L, dmg=damage_pct(c, prof),
                 pitch=math.radians(min(42.0, max(0.0, (v_kmh * k_crush - 60) * 0.24))) if ob not in ('crates', 'tyres') else 0.0)

    def _sound_and_lines(self, runs, players, duration):
        tr = self.tr
        ev, lines = [], []
        mode = self.cfg.get('mode', 'speed')
        ev.append(sfx(0.2, 'whoosh', gain_db=-7))
        ev.append(sfx(0.6, 'heavy_impact', gain_db=-4, pitch=0.6))
        ev.append(sfx(0.65, 'metal_crash', gain_db=-4, pitch=0.68))
        if mode == 'head_on':
            a, b = players[0]['name'], players[1]['name']
            lines.append((0.2, tr('%s vs %s. Whose car is stronger?' % (a, b), '%s vs %s. Чья машина крепче?' % (a, b),
                                  '%s vs %s. Кімнің көлігі мықты?' % (a, b)), 3))
        elif mode == 'obstacles':
            lines.append((0.2, tr('100 km/h into five obstacles!', '100 км/ч в пять препятствий!', '100 км/сағ, бес кедергі!'), 3))
        else:
            lines.append((0.2, tr('Five crash tests. Watch the damage grow!', 'Пять краш-тестов. Смотри на повреждения!',
                                  'Бес краш-тест. Зақымды көр!'), 3))
        for r in runs:
            v = r['speed']
            ev.append(sfx(r['t0'] + 0.05, 'swoosh', gain_db=-8))
            if r['type'] == 'head_on':
                ka, kb = r['kinds']
                line = tr('Round %d: %s vs %s, %d km/h!' % (r['no'], KIND_NAMES[ka][0], KIND_NAMES[kb][0], v),
                          'Раунд %d: %s vs %s, %d км/ч!' % (r['no'], KIND_NAMES[ka][1], KIND_NAMES[kb][1], v),
                          '%d-раунд: %s vs %s, %d км/сағ!' % (r['no'], KIND_NAMES[ka][2], KIND_NAMES[kb][2], v))
            elif r['type'] == 'obstacle':
                o = OBSTACLES[r['obstacle']]
                line = tr('Test %d: %s!' % (r['no'], o[0]), 'Тест %d: %s!' % (r['no'], o[1].lower()), '%d-тест: %s!' % (r['no'], o[2]))
            else:
                line = tr('Test %d: %d km/h!' % (r['no'], v), 'Тест %d: %d км/ч!' % (r['no'], v), '%d-тест: %d км/сағ!' % (r['no'], v))
            lines.append((r['t0'] + 0.05, line, 3))
            # engine rising during the run-up
            d_run = r['v_pre'] - r['t_go'] + 0.2
            rpm = [(0.0, 1500), (d_run * 0.6, 3500 + v * 14), (d_run, 4200 + v * 16)]
            ev.append(sfx(r['t_go'] - 0.15, 'engine', gain_db=-9, duration=round(d_run, 2), rpm=rpm))
            if r['type'] == 'head_on':
                ev.append(sfx(r['t_go'] - 0.15, 'engine', gain_db=-11, duration=round(d_run, 2), rpm=[(0, 1300), (d_run, 3900 + v * 15)], pitch=0.85))
            imp = r['v_pre'] + SLOW_PRE / SLOW_RATE           # video time of the impact (inside slow motion)
            ev.append(sfx(r['v_pre'] - 0.05, 'whoosh', gain_db=-6, pitch=0.7))
            big = r['dmg'] if not isinstance(r['dmg'], tuple) else max(r['dmg'])
            ev.append(sfx(imp, 'heavy_impact', gain_db=-3, pitch=0.62))
            ev.append(sfx(imp + 0.05, 'metal_crash', gain_db=-4 + 4 * big / 100.0, pitch=0.7))
            if big > 35:
                ev.append(sfx(imp + 0.3, 'glass_break', gain_db=-7, pitch=0.75))
            if r.get('obstacle') == 'crates':
                ev.append(sfx(imp + 0.05, 'wood_break', gain_db=-3, pitch=0.8))
            if r.get('obstacle') == 'tyres':
                ev.append(sfx(imp + 0.05, 'thud', gain_db=-3, pitch=0.7))
                ev.append(sfx(imp + 0.6, 'bounce', gain_db=-8, pitch=0.7))
            ev.append(sfx(r['v_slow_end'] + 0.1, 'crowd_aah', gain_db=-11))
            if big >= 80:
                ev.append(sfx(r['v_slow_end'] + 0.2, 'fire', gain_db=-14, duration=REVEAL))
            # verdict
            if r['type'] == 'head_on':
                da, db = r['dmg']
                if abs(da - db) < 6:
                    vl = tr('Both cars are wrecked!', 'Обе машины разбиты!', 'Екі көлік те қирады!')
                else:
                    w = players[0]['name'] if da < db else players[1]['name']
                    vl = tr('%s held up better!' % w, 'Крепче оказалась машина: %s!' % w, '%s мықтырақ болды!' % w)
            else:
                d = r['dmg']
                if d < 22:
                    vl = tr('Barely a scratch!', 'Почти без царапин!', 'Сызат та жоқ дерлік!')
                elif d < 48:
                    vl = tr('Serious damage!', 'Серьёзные повреждения!', 'Қатты зақымданды!')
                elif d < 78:
                    vl = tr('The whole front is gone!', 'Передка больше нет!', 'Алдыңғы жағы түгел жоқ!')
                else:
                    vl = tr('Total destruction!', 'Полное уничтожение!', 'Толық қирады!')
            lines.append((r['v_slow_end'] + 0.1, vl, 3))
            lines.append((r['v_pre'] - 0.9, tr('Here it comes...', 'Вот сейчас...', 'Міне, қазір...'), 1))
        te = duration - END
        ev.append(sfx(te + 0.1, 'fanfare', gain_db=-9))
        if mode == 'head_on':
            tot = [sum(r['dmg'][0] for r in runs), sum(r['dmg'][1] for r in runs)]
            w = players[0]['name'] if tot[0] < tot[1] else players[1]['name']
            lines.append((te + 0.2, tr('Winner — %s! Agree?' % w, 'Победитель — %s! Согласен?' % w, 'Жеңімпаз — %s! Келісесің бе?' % w), 3))
            ev.append(sfx(te + 0.3, 'cheer', gain_db=-9))
        elif mode == 'obstacles':
            lines.append((te + 0.2, tr('Which hit was the worst? Comment!', 'Какой удар страшнее? Пиши!', 'Қай соққы қорқынышты? Жаз!'), 3))
        else:
            lines.append((te + 0.2, tr('Which speed would you survive?', 'На какой скорости ты бы выжил?',
                                       'Қай жылдамдықта аман қалар едің?'), 3))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    def title_text(self):
        m = self.cfg.get('mode', 'speed')
        if m == 'head_on' and self.sim:
            a, b = self.sim['players'][0]['name'], self.sim['players'][1]['name']
            return (self.tr('HEAD-ON CRASH!', 'ЛОБОВОЕ СТОЛКНОВЕНИЕ!', 'МАҢДАЙМА-МАҢДАЙ!'), '%s  vs  %s' % (a, b))
        if m == 'obstacles':
            return (self.tr('CAR VS OBSTACLES', 'МАШИНА ПРОТИВ ПРЕПЯТСТВИЙ', 'КӨЛІК ПЕН КЕДЕРГІЛЕР'),
                    self.tr('100 km/h · 5 tests', '100 км/ч · 5 тестов', '100 км/сағ · 5 тест'))
        return (self.tr('CRASH TEST: 30 → 250 KM/H', 'КРАШ-ТЕСТ: 30 → 250 КМ/Ч', 'КРАШ-ТЕСТ: 30 → 250 КМ/САҒ'),
                self.tr('Watch the damage grow', 'Смотри, как растут повреждения', 'Зақымның өсуін көр'))

    def cta_text(self):
        if self.cfg.get('mode') == 'head_on':
            return self.tr('Which car next? Write in the comments!', 'Какие машины столкнуть дальше? Пиши!',
                           'Келесі қай көліктер? Пікірге жаз!')
        return self.tr('Which car should we crash next? Comment!', 'Какую машину разбить следующей? Пиши!',
                       'Келесі қай көлікті соғамыз? Жаз!')

    # ------------------------------------------------------------------ setup
    def setup(self):
        from nbs3d import assets
        sim = self.sim
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 77)
        self.sky = str(rng.choice(['day', 'day', 'sunset']))
        self.cars = []
        for r in sim['runs']:
            if r['type'] == 'head_on':
                pa, pb = sim['players'][0], sim['players'][1]
                fa = assets.flag_rect(pa['flag']) if pa.get('flag') else None
                fb = assets.flag_rect(pb['flag']) if pb.get('flag') else None
                a = _CarState(r['kinds'][0], pa['color'], r['xa0'], kmh(r['speed']), 1, r['ca'], 'flat', r['seed'], fa)
                b = _CarState(r['kinds'][1], pb['color'], r['xb0'], -kmh(r['speed']), -1, r['cb'], 'flat', r['seed'] + 1, fb)
                self.cars.append((a, b))
            else:
                self.cars.append((_CarState(r['kind'], r['color'], r['x0'], kmh(r['speed']), 1, r['c'], r['profile'], r['seed']), None))
        # static scenery
        st = []
        for x in np.arange(-260, 40, 6.0):                       # dashed centre line
            st.append(box(3.0, 0.02, 0.15, (245, 245, 245)).moved(x, 0.01, 0))
        for zz in (-3.6, 3.6):
            st.append(box(300, 0.02, 0.16, (250, 210, 60)).moved(-110, 0.01, zz))
        self.lines = Obj(merge(st).decal(-0.05), outline=False, shadow=False)
        deco = []
        for x in np.arange(-240, 20, 24.0):
            for zz in (-7.5, 7.5):
                deco.append(Obj(props3d.lamp(6.0), pos=(x, 0, zz), outline=True))
        stand = []
        for k in range(5):
            stand.append(box_bottom(60, 1.0 + k * 0.9, 2.2, (60 + 25 * (k % 2), 70, 110)).moved(-30, 0, -24 - k * 2.2))
        for k in range(160):
            cx = -58 + (k % 40) * 1.45
            row = k // 40
            col = CAR_COLORS[(k * 7) % len(CAR_COLORS)]
            stand.append(box(0.6, 0.7, 0.5, col).moved(cx, 1.0 + row * 0.9 + 0.35 + 0.02, -24 - row * 2.2 - 0.5))
        deco.append(Obj(merge(stand), outline=True, shadow=False))
        for k in range(6):
            deco.append(Obj(props3d.building(14, 10, 18 + 9 * k % 22, seed=k), pos=(-200 + 45 * k, 0, -70 - 15 * (k % 2)), outline=True))
        self.deco = deco
        self.wall = self._wall_mesh()
        self.tyres = merge([torus(0.42, 0.16, 12, 6, (30, 30, 34)).rotated(0).moved(0, 0.16 + 0.32 * j, z)
                            for j in range(4) for z in np.arange(-2.4, 2.5, 0.9)])
        self.crate = props3d.crate(0.9)
        self.pole = merge([cylinder(0.14, 6.5, 10, (150, 152, 160), base_y=0.0), box(1.6, 0.12, 0.25, (150, 152, 160)).moved(-0.7, 6.4, 0),
                           box(0.5, 0.18, 0.35, (255, 240, 200)).moved(-1.4, 6.3, 0).emissive()])
        self.truck = Car(kind='truck', color=(240, 240, 245))
        self.wheel_m = self.cars[0][0].car.wheel

    def _wall_mesh(self):
        parts = [box_bottom(2.2, 2.6, 7.0, (170, 172, 176)).moved(1.1, 0, 0)]
        for k, z in enumerate(np.arange(-3.25, 3.3, 0.5)):
            parts.append(box(0.04, 0.9, 0.5, (250, 200, 30) if k % 2 == 0 else (25, 25, 28)).moved(-0.02, 1.25, z))
        for zz in (-3.6, 3.6):
            parts.append(box_bottom(2.2, 3.2, 0.3, (120, 122, 128)).moved(1.1, 0, zz))
        return Obj(merge(parts).decal(-0.02), outline=True)

    # ------------------------------------------------------------------ time mapping
    def _where(self, t):
        runs = self.sim['runs']
        if t < HOOK:            # flash-forward: the last (biggest) crash in slow motion behind the title
            r = runs[-1]
            return 'hook', len(runs) - 1, r['tc'] - 0.08 + t * 0.13, t
        for k, r in enumerate(runs):
            if t < r['t_go']:
                return 'title', k, 0.0, t - r['t0']
            if t < r['v_pre']:
                return 'run', k, t - r['t_go'], t - r['t_go']
            if t < r['v_slow_end']:
                return 'slow', k, r['tc'] - SLOW_PRE + (t - r['v_pre']) * SLOW_RATE, t - r['v_pre']
            if t < r['t1']:
                return 'reveal', k, r['tc'] + SLOW_POST + (t - r['v_slow_end']), t - r['v_slow_end']
        r = runs[-1]
        return 'end', len(runs) - 1, r['tc'] + SLOW_POST + REVEAL + (t - r['t1']), t - r['t1']

    def _state(self, k, s):
        """world transforms + crush amounts of run k at sim time s"""
        r = self.sim['runs'][k]
        tc = r['tc']
        out = []
        if r['type'] == 'head_on':
            A, B = self.cars[k]
            for cs, x0, v, c, L, sgn in ((A, r['xa0'], kmh(r['speed']), r['ca'], r['La'], 1), (B, r['xb0'], -kmh(r['speed']), r['cb'], r['Lb'], -1)):
                xc = x0 + v * tc
                x, vel = _motion(x0, v, xc, tc, r['Tcr'], r['vf'], 7.0, s)
                prog = 0.0 if s <= tc else min(1.0, (s - tc) / r['Tcr'])
                cc = c * (1 - (1 - prog) ** 2)
                dvk = r['dva'] if sgn > 0 else r['dvb']
                th = math.radians(min(30.0, max(0.0, dvk - 70) * 0.2))
                pitch = th * math.sin(math.pi * min(1.0, max(0.0, s - tc) / (0.45 + 0.003 * dvk))) if s > tc else 0.0
                out.append((cs, x, vel, cc, pitch, sgn))
            return out
        A = self.cars[k][0]
        v = kmh(r['speed'])
        xc = r['x0'] + v * tc
        x, vel = _motion(r['x0'], v, xc, tc, r['Tcr'], r['vf'], 7.5, s)
        prog = 0.0 if s <= tc else min(1.0, (s - tc) / r['Tcr'])
        cc = r['c'] * (1 - (1 - prog) ** 2)
        pitch = 0.0
        if s > tc and r.get('pitch', 0) > 0:
            tp = 0.5 + 0.004 * r['speed']
            pitch = r['pitch'] * math.sin(math.pi * min(1.0, (s - tc) / tp))
        out.append((A, x, vel, cc, pitch, 1))
        return out

    def _car_objs(self, cs, x, vel, cc, pitch, sgn, s, sc):
        cs.set_crush(cc)
        yaw = math.pi / 2 if sgn > 0 else -math.pi / 2
        Ry = rot_y(yaw)
        R = Ry @ rot_x(pitch)
        # keep the crushed front-bottom edge where it is while the car pitches (rear lifts)
        pivot_l = np.array([0.0, 0.0, cs.L / 2 - cc])
        base = np.array([x, 0.0, 0.0])
        pos = base + Ry @ pivot_l - R @ pivot_l
        spin = -(x - cs.x0) / 0.36 * sgn
        for o in cs.car.objs(pos=pos, R=R, wheel_spin=spin, t=s):
            sc.add(o)
        if cs.flag is not None:
            sc.add(Obj(cs.flag, pos=pos + R @ np.array([0, cs.H + 0.03, -0.3]), rot=R, outline=False, shadow=False, bias=-0.05))
        return pos, R

    # ------------------------------------------------------------------ frames
    def frame(self, t):
        ph, k, s, lt = self._where(t)
        self._ph = (ph, k, s, lt)
        r = self.sim['runs'][k]
        sc = Scene(sky=self.sky, ground=Ground(kind='asphalt', tile=5), fog=Fog(90, 420), outline_px=2.0)
        sc.add(self.lines, self.deco)
        tc = r['tc']
        imp_x = 0.0
        if r['type'] in ('wall',) or r.get('obstacle') == 'wall':
            sc.add(self.wall)
        ob = r.get('obstacle')
        if ob == 'tyres':
            if s < tc:
                sc.add(Obj(self.tyres, pos=(0.45, 0, 0), outline=True))
            else:
                for j, b in enumerate(self._tyre_debris(r)):
                    p, R = b(s - tc)
                    sc.add(Obj(torus(0.42, 0.16, 12, 6, (30, 30, 34)), pos=p, rot=R, outline=True, shadow=True))
        elif ob == 'crates':
            for p, R in self._crate_debris(r, s):
                sc.add(Obj(self.crate, pos=p, rot=R, outline=True))
        elif ob == 'pole':
            tilt = 0.0 if s < tc else math.radians(24) * min(1.0, (s - tc) / 0.35)
            sc.add(Obj(self.pole, pos=(0.14, 0, 0), rot=rot_z(-tilt), outline=True))
        elif ob == 'truck':
            st = self._state(k, s)[0]
            dx = 0.0 if s < tc else max(0.0, st[1] - (r['x0'] + kmh(r['speed']) * tc)) * 0.9
            for o in self.truck.objs(pos=(self.truck.W / 2 + 0.03 + dx, 0, 0), R=np.eye(3)):
                sc.add(o)
        states = self._state(k, s)
        if ph in ('reveal', 'end') and r['type'] != 'head_on' and r.get('obstacle') != 'crates':
            cs0, x0_, v0_, cc0, p0_, sg0 = states[0]
            states = [(cs0, -4.6 - cs0.L / 2 + cc0, 0.0, cc0, 0.0, sg0)]
        poses = []
        for cs, x, vel, cc, pitch, sgn in states:
            poses.append(self._car_objs(cs, x, vel, cc, pitch, sgn, s, sc))
        if s >= tc:
            self._effects(sc, r, k, s, states, poses)
        cam = self._camera(ph, k, s, lt, states, poses)
        self._cam = cam
        return sc, cam

    def _tyre_debris(self, r):
        rng = np.random.default_rng(r['seed'] + 3)
        fns = []
        for j in range(10):
            p0 = np.array([0.45, 0.2 + 0.3 * (j % 4), -2.0 + 0.45 * j])
            v0 = np.array([rng.uniform(4, 9), rng.uniform(2, 6), (p0[2]) * rng.uniform(0.8, 2.0)])
            w = rng.normal(0, 6, 3)

            def f(a, p0=p0, v0=v0, w=w):
                p = p0 + v0 * a
                p[1] = p0[1] + v0[1] * a - 0.5 * G * a * a
                if p[1] < 0.16:      # land and roll out
                    p[1] = 0.16 + abs(math.sin(a * 6)) * 0.3 * math.exp(-a * 2)
                return p, rot_x(w[0] * a) @ rot_z(w[2] * a * 0.5)
            fns.append(f)
        return fns

    def _crate_debris(self, r, s):
        rng = np.random.default_rng(r['seed'] + 5)
        out = []
        tc = r['tc']
        k = 0
        for j in range(3):
            for i in range(4):
                p0 = np.array([0.5 + 0.95 * (j % 2), 0.45 + 0.92 * (j // 2 if j < 2 else 1), -1.4 + 0.95 * i])
                if j == 2:
                    p0 = np.array([0.5, 1.37, -1.4 + 0.95 * i])
                if s < tc:
                    out.append((p0, np.eye(3)))
                    continue
                a = s - tc - 0.02 * k
                k += 1
                if a < 0:
                    out.append((p0, np.eye(3)))
                    continue
                v0 = np.array([rng.uniform(9, 18), rng.uniform(3, 9), (p0[2] + rng.uniform(-0.5, 0.5)) * rng.uniform(1.5, 3.5)])
                w = rng.normal(0, 7, 3)
                drag = math.exp(-0.6 * a)
                p = p0 + v0 * (1 - drag) / 0.6
                p[1] = max(0.45, p0[1] + v0[1] * a - 0.5 * G * a * a)
                spin = min(a, 1.4)
                out.append((p, rot_x(w[0] * spin) @ rot_y(w[1] * spin) @ rot_z(w[2] * spin)))
        return out

    def _effects(self, sc, r, k, s, states, poses):
        tc = r['tc']
        cs, x, vel, cc, pitch, sgn = states[0]
        front = np.array([0.0 if r['type'] != 'head_on' else poses[0][0][0] + cs.L / 2 - cc, 0.6, 0.0])
        if r['type'] != 'head_on':
            front = np.array([0.0, 0.6, 0.0])
        big = r['dmg'] if not isinstance(r['dmg'], tuple) else max(r['dmg'])
        seed = r['seed']
        col = r.get('color', (200, 200, 200))
        sparks = Burst(tc, front, n=30 + int(big * 0.5), speed=6 + big * 0.08, spread=1.6, up=0.5, life=0.9, seed=seed, floor_y=0.03,
                       colors=((255, 230, 120), (255, 160, 40), (255, 255, 220)), size=0.06, kind='cube', drag=1.2)
        o = sparks.mesh_obj(s)
        if o is not None:
            sc.add(o)
        if big > 30:
            glass = Burst(tc + 0.02, front + np.array([-0.9 * sgn, 0.55, 0]), n=int(20 + big * 0.6), speed=4 + big * 0.05, spread=1.3,
                          up=0.6, life=3.0, seed=seed + 1, floor_y=0.02, colors=((170, 210, 235), (220, 240, 250), (120, 160, 200)),
                          size=0.07, kind='cube', drag=0.9)
            o = glass.mesh_obj(s, unlit=False)
            if o is not None:
                sc.add(o)
            bits = Burst(tc, front, n=int(10 + big * 0.3), speed=5, spread=1.4, up=0.5, life=3.5, seed=seed + 2, floor_y=0.03,
                         colors=(col, (90, 90, 95), (40, 40, 44)), size=0.13, kind='cube', drag=0.8)
            o = bits.mesh_obj(s, unlit=False)
            if o is not None:
                sc.add(o)
        dust = Burst(tc, front + np.array([0, -0.3, 0]), n=18, speed=2.0, spread=1.5, up=0.4, life=2.6, seed=seed + 3, floor_y=-1e9,
                     size=0.45, drag=1.5)
        sc.add_sprite(*dust.sprites(s, color=(200, 196, 188), alpha=0.5, grow=1.6))
        if big >= 45 and s > tc + 0.15:      # steam / smoke from the broken engine
            pos, R = poses[0]
            src = pos + R @ np.array([0, 0.9, cs.L / 2 - cc - 0.4])
            a = s - tc
            for j in range(9):
                ph = (a * 0.9 + j / 9.0) % 1.0
                p = src + np.array([math.sin(j * 2.1) * 0.25 * ph, ph * 2.4, math.cos(j * 1.3) * 0.25 * ph])
                g = 170 if big < 80 else 90
                sc.add_sprite(Sprite(p, radius=0.3 + 0.7 * ph, color=(g, g, g + 5), alpha=0.42 * (1 - ph), kind='soft'))
        if big >= 80 and s > tc + 0.2:        # fire
            pos, R = poses[0]
            src = pos + R @ np.array([0, 0.7, cs.L / 2 - cc - 0.1])
            for j in range(6):
                ph = ((s - tc) * 1.8 + j / 6.0) % 1.0
                p = src + np.array([math.sin(j * 1.7) * 0.3, ph * 1.1, math.cos(j * 2.3) * 0.3])
                sc.add_sprite(Sprite(p, radius=0.35 * (1 - ph) + 0.1, color=(255, 150 - int(90 * ph), 40), alpha=0.75 * (1 - ph), kind='glow'))
        if r['type'] == 'wall' and r['speed'] >= 150:
            chunks = Burst(tc, np.array([0.1, 1.0, 0.0]), n=26, speed=5, spread=1.4, up=0.6, life=4.0, seed=seed + 4, floor_y=0.02,
                           colors=((170, 172, 176), (140, 142, 146)), size=0.2, kind='cube', drag=0.7)
            o = chunks.mesh_obj(s, unlit=False)
            if o is not None:
                sc.add(o)

    def _camera(self, ph, k, s, lt, states, poses):
        r = self.sim['runs'][k]
        cs, x, vel, cc, pitch, sgn = states[0]
        car_p = np.array([x, 0.8, 0.0])
        big_car = max(c[0].L for c in states) > 6
        if ph in ('hook', 'slow'):
            if r['type'] == 'head_on':
                d = 17.0 if big_car else 14.0
                return Camera(pos=(0.0, 1.9, d), target=(0.0, 0.9, 0.0), fov=46)
            return Camera(pos=(-2.0, 1.6, 12.0), target=(-1.8, 0.95, 0.0), fov=46)
        if ph in ('title', 'run'):
            if r['type'] == 'head_on':      # behind car A, the opponent rushes in from the distance
                return Camera(pos=car_p + np.array([-8.5, 2.6, 1.6]), target=car_p + np.array([10.0, -0.2, 0.0]), fov=50)
            if r['no'] % 2 == 1:      # chase from behind
                return Camera(pos=car_p + np.array([-7.5, 1.6, 2.2]), target=car_p + np.array([6.0, -0.1, 0.0]), fov=52)
            # low camera near the obstacle, the car rushes towards it
            return Camera(pos=(-5.0, 0.7, 5.2), target=car_p * 0.5 + np.array([-3.0, 0.45, 0.0]), fov=48)
        # reveal / end: slow orbit around the damaged front
        if r['type'] == 'head_on':
            a = 0.25 + 0.4 * min(1.0, lt / REVEAL)
            A_, B_ = states[0], states[1]
            c = np.array([A_[1] + A_[0].L / 2 - A_[3], 0.7, 0.0])        # the contact point (crushed fronts)
            dd = 12.5 if big_car else 10.5
            return Camera(pos=c + np.array([math.sin(a) * dd, 5.2, math.cos(a) * dd]), target=c, fov=46)
        pos, R = poses[0]
        fr = pos + R @ np.array([0, 0.6, cs.L / 2 - cc])
        a = math.radians(38) + math.radians(26) * min(1.0, lt / REVEAL)
        cam = fr + np.array([math.cos(a) * 6.6, 2.7, math.sin(a) * 6.6])
        return Camera(pos=cam, target=fr + np.array([-1.1, -0.35, 0.0]), fov=46)

    # ------------------------------------------------------------------ HUD
    def hud(self, img, t):
        from nbs3d import hud
        ph, k, s, lt = self._ph
        if ph == 'hook':
            return
        u = img.width / 1080.0
        sim = self.sim
        r = sim['runs'][k]
        n = len(sim['runs'])
        if ph == 'end':
            self._chart(img, lt)
            return
        # pill
        if r['type'] == 'head_on':
            label = '%s %d/%d · %d %s' % (self.tr('ROUND', 'РАУНД', 'РАУНД'), r['no'], n, r['speed'], self.tr('KM/H', 'КМ/Ч', 'КМ/САҒ'))
        elif r['type'] == 'obstacle':
            label = '%s %d/%d · %s' % (self.tr('TEST', 'ТЕСТ', 'ТЕСТ'), r['no'], n, self.tr(*OBSTACLES[r['obstacle']]).upper())
        else:
            label = '%s %d/%d' % (self.tr('TEST', 'ТЕСТ', 'ТЕСТ'), r['no'], n)
        w = hud.text_size(label, 44 * u)[0] / u + 80
        hud.panel(img, ((540 - w / 2) * u, 165 * u, (540 + w / 2) * u, 237 * u), (12, 12, 22, 210), 34, border=(255, 200, 61), border_w=4)
        hud.text(img, (540 * u, 201 * u), label, 44, (255, 200, 61), anchor='mm', stroke=4, shadow=False)
        if ph == 'title':
            kk = min(1.0, lt / 0.25)
            if r['type'] == 'head_on':
                P = sim['players']
                hud.versus(img, {'name': P[0]['name'], 'flag': P[0].get('flag'), 'color': P[0]['color'],
                                 'sub': self.tr(*KIND_NAMES[r['kinds'][0]])},
                           {'name': P[1]['name'], 'flag': P[1].get('flag'), 'color': P[1]['color'],
                            'sub': self.tr(*KIND_NAMES[r['kinds'][1]])}, k=kk, y=880)
            else:
                hud.banner(img, '%d %s' % (r['speed'], self.tr('KM/H', 'КМ/Ч', 'КМ/САҒ')), y=880, k=kk, size=150, color=(255, 255, 255),
                           sub=self.tr(*KIND_NAMES[r['kind']]))
            return
        if ph == 'run':
            v = min(r['speed'], r['speed'] * (0.75 + 0.25 * min(1.0, lt / 1.0)))
            hud.text(img, (540 * u, 330 * u), '%d %s' % (int(v), self.tr('KM/H', 'КМ/Ч', 'КМ/САҒ')), 96, (255, 255, 255), anchor='mm', stroke=10)
            return
        if ph == 'slow':
            hud.text(img, (540 * u, 300 * u), self.tr('SLOW MOTION', 'ЗАМЕДЛЕННЫЙ ПОВТОР', 'БАЯУ ҚАЙТАЛАУ'), 46, (120, 220, 255), anchor='mm', stroke=6)
            return
        # reveal: damage meter(s)
        kk = min(1.0, lt / 0.4)
        if r['type'] == 'head_on':
            P = sim['players']
            for j in range(2):
                y = 320 + j * 115
                d = r['dmg'][j]
                hud.panel(img, (110 * u, (y - 48) * u, 970 * u, (y + 48) * u), (12, 12, 22, 200), 26)
                if P[j].get('flag'):
                    hud.flag(img, P[j]['flag'], (165 * u, y * u), height=46, anchor='mm')
                hud.text(img, (205 * u, y * u), P[j]['name'], 40, (255, 255, 255), anchor='lm', stroke=4, shadow=False, max_width=330)
                hud.progress(img, (560, y - 14), 290, kk * d / 100.0, color=(255, 70, 70), h=28)
                hud.text(img, (935 * u, y * u), '%d%%' % int(d * kk), 40, (255, 120, 120), anchor='rm', stroke=4, shadow=False)
            return
        d = r['dmg']
        y0 = 270
        hud.panel(img, (190 * u, y0 * u, 890 * u, (y0 + 150) * u), (12, 12, 22, 205), 30)
        hud.text(img, (540 * u, (y0 + 45) * u), self.tr('DAMAGE', 'ПОВРЕЖДЕНИЯ', 'ЗАҚЫМ'), 44, (255, 255, 255), anchor='mm', stroke=4, shadow=False)
        col = (90, 220, 120) if d < 25 else ((255, 200, 61) if d < 55 else (255, 70, 70))
        hud.progress(img, (230, y0 + 85), 470, kk * d / 100.0, color=col, h=34)
        hud.text(img, (850 * u, (y0 + 103) * u), '%d%%' % int(d * kk), 52, col, anchor='rm', stroke=5, shadow=False)

    def _chart(self, img, lt):
        """final damage chart: one bar per test"""
        from nbs3d import hud
        u = img.width / 1080.0
        sim = self.sim
        runs = sim['runs']
        kk = min(1.0, lt / 0.6)
        top = 520
        hh = 110 + 100 * len(runs)
        hud.panel(img, (70 * u, top * u, 1010 * u, (top + hh) * u), (12, 12, 22, 225), 36, border=(255, 200, 61), border_w=4)
        if sim['mode'] == 'head_on':
            P = sim['players']
            tot = [sum(r['dmg'][0] for r in runs), sum(r['dmg'][1] for r in runs)]
            hud.text(img, (540 * u, (top + 60) * u), self.tr('TOTAL DAMAGE', 'ОБЩИЕ ПОВРЕЖДЕНИЯ', 'ЖАЛПЫ ЗАҚЫМ'), 52, (255, 200, 61),
                     anchor='mm', stroke=5, shadow=False)
            for j in range(2):
                y = top + 160 + j * 110
                if P[j].get('flag'):
                    hud.flag(img, P[j]['flag'], (140 * u, y * u), height=50, anchor='mm')
                hud.text(img, (185 * u, y * u), P[j]['name'], 40, (255, 255, 255), anchor='lm', stroke=4, shadow=False, max_width=300)
                hud.progress(img, (520, y - 16), 330, kk * min(1.0, tot[j] / 300.0), color=(255, 70, 70), h=32)
                hud.text(img, (975 * u, y * u), '%d' % int(tot[j] * kk), 44, (255, 120, 120), anchor='rm', stroke=4, shadow=False)
            return
        hud.text(img, (540 * u, (top + 60) * u), self.tr('DAMAGE BY TEST', 'ПОВРЕЖДЕНИЯ ПО ТЕСТАМ', 'ТЕСТ БОЙЫНША ЗАҚЫМ'), 50,
                 (255, 200, 61), anchor='mm', stroke=5, shadow=False)
        for j, r in enumerate(runs):
            y = top + 150 + j * 100
            if r['type'] == 'obstacle':
                lab = self.tr(*OBSTACLES[r['obstacle']])
            else:
                lab = '%d %s' % (r['speed'], self.tr('km/h', 'км/ч', 'км/сағ'))
            hud.text(img, (110 * u, y * u), lab, 38, (255, 255, 255), anchor='lm', stroke=4, shadow=False, max_width=330)
            d = r['dmg']
            col = (90, 220, 120) if d < 25 else ((255, 200, 61) if d < 55 else (255, 70, 70))
            hud.progress(img, (470, y - 15), 380, kk * d / 100.0, color=col, h=30)
            hud.text(img, (975 * u, y * u), '%d%%' % int(d * kk), 42, col, anchor='rm', stroke=4, shadow=False)
