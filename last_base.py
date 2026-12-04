"""LAST BASE 3D - survival show. Bases of countries / comment names stand on a round island and are hit by waves
of disasters (meteor shower, lightning storm, tornado, tsunami, missile strike). Blocks fly off, shields flash,
bases collapse - the last base standing wins. The elimination order is planned for suspense (near misses,
shield saves, a final duel) and then realised with deterministic debris physics."""
import math
import numpy as np

from nbs3d.math3d import normalize, rot_y, rot_x, rot_z, rot_axis, ease_in_out
from nbs3d.mesh import Mesh, merge, box, cylinder, icosphere, lathe, cone, tube
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Sprite
from nbs3d.game import Game, sfx
from nbs3d.physics import Burst
from nbs3d import props3d

FPS = 30
HOOK = 3.0
WAVE = 5.0
WARN = 1.1
WIN = 5.5
B = 0.72                # block size (m)
ISLAND_R = 21.0
RING_R = 12.0
DEBRIS_T = 4.5          # seconds of simulated debris flight
ALIVE_MIN = 0.36        # below this share of blocks a base collapses

DIS = {'meteor': ('METEOR SHOWER', 'МЕТЕОРИТНЫЙ ДОЖДЬ', 'МЕТЕОРИТ ЖАҢБЫРЫ'),
       'lightning': ('LIGHTNING STORM', 'ГРОЗА', 'НАЙЗАҒАЙ'),
       'tornado': ('TORNADO', 'ТОРНАДО', 'ТОРНАДО'),
       'tsunami': ('TSUNAMI', 'ЦУНАМИ', 'ЦУНАМИ'),
       'missile': ('MISSILE STRIKE', 'РАКЕТНЫЙ УДАР', 'ЗЫМЫРАН СОҚҚЫСЫ')}
DIS_LINE = {'meteor': ('Wave %d: meteors!', 'Волна %d: метеориты!', '%d-толқын: метеориттер!'),
            'lightning': ('Wave %d: lightning!', 'Волна %d: молнии!', '%d-толқын: найзағай!'),
            'tornado': ('Wave %d: a tornado!', 'Волна %d: торнадо!', '%d-толқын: торнадо!'),
            'tsunami': ('Wave %d: tsunami!', 'Волна %d: цунами!', '%d-толқын: цунами!'),
            'missile': ('Wave %d: missiles!', 'Волна %d: ракеты!', '%d-толқын: зымырандар!')}
SKY = {'meteor': 'sunset', 'lightning': 'overcast', 'tornado': 'overcast', 'tsunami': 'overcast', 'missile': 'day'}


def _mix(a, b, k):
    return tuple(int(a[i] * (1 - k) + b[i] * k) for i in range(3))


def base_blocks(style):
    """[(x, y, z, colour_id)] block centres of one base, top height. colour ids: 0 wall 1 accent 2 roof 3 door"""
    out = []
    if style == 0:
        for lv in range(4):
            for i in range(3):
                for j in range(3):
                    if i in (0, 2) or j in (0, 2) or lv == 3:
                        cid = 3 if (lv == 0 and i == 1 and j == 2) else (1 if lv == 3 else 0)
                        out.append(((i - 1) * B, (lv + 0.5) * B, (j - 1) * B, cid))
        for (i, j) in ((0, 0), (0, 2), (2, 0), (2, 2)):
            out.append(((i - 1) * B, 4.5 * B, (j - 1) * B, 2))
        top = 4 * B
    elif style == 1:
        for lv in range(3):
            for i in range(4):
                for j in range(4):
                    if i in (0, 3) or j in (0, 3) or lv == 2:
                        cid = 3 if (lv == 0 and i in (1, 2) and j == 3) else (1 if lv == 2 else 0)
                        out.append(((i - 1.5) * B, (lv + 0.5) * B, (j - 1.5) * B, cid))
        for (i, j) in ((0, 0), (0, 3), (3, 0), (3, 3)):
            for lv in (3, 4):
                out.append(((i - 1.5) * B, (lv + 0.5) * B, (j - 1.5) * B, 2 if lv == 4 else 1))
        top = 3 * B
    else:
        for lv, n in enumerate([4, 3, 2, 1]):
            for i in range(n):
                for j in range(n):
                    cid = 2 if lv == 3 else (1 if lv == 2 else (3 if (lv == 0 and j == n - 1 and i in (1, 2)) else 0))
                    out.append(((i - (n - 1) / 2) * B, (lv + 0.5) * B, (j - (n - 1) / 2) * B, cid))
        top = 4 * B
    return out, top


def _cubes(P, A, S, C):
    """merged cubes: centres P (n,3), rotation axis-angle A (n,4), sizes S (n,), colours C (n,3) 0..255"""
    cube = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)])
    cf = np.array([[4, 5, 7], [4, 7, 6], [1, 0, 2], [1, 2, 3], [5, 1, 3], [5, 3, 7], [0, 4, 6], [0, 6, 2], [6, 7, 3], [6, 3, 2],
                   [0, 1, 5], [0, 5, 4]])
    n = len(P)
    V = np.zeros((n * 8, 3))
    F = np.zeros((n * 12, 3), np.int64)
    Cc = np.zeros((n * 12, 3), np.float32)
    for k in range(n):
        ax = A[k, :3]
        ang = A[k, 3]
        Rk = rot_axis(normalize(ax), ang) if abs(ang) > 1e-5 else np.eye(3)
        V[k * 8:(k + 1) * 8] = (cube * S[k]) @ Rk.T + P[k]
        F[k * 12:(k + 1) * 12] = cf + k * 8
        Cc[k * 12:(k + 1) * 12] = C[k] / 255.0
    return Mesh(V, F, Cc)


def simulate_debris(P0, V0, W0, t_end=DEBRIS_T, r_island=ISLAND_R):
    """vectorised flight of n blocks: gravity, bounces on the island (y=0) or sinking in the sea. -> (T,n,3), (T,n)"""
    n = len(P0)
    steps = int(t_end * FPS) + 1
    sub = 4
    dt = 1.0 / (FPS * sub)
    p = np.array(P0, np.float64)
    v = np.array(V0, np.float64)
    w = np.array(W0, np.float64)
    ang = np.zeros(n)
    out_p = np.zeros((steps, n, 3))
    out_a = np.zeros((steps, n))
    for f in range(steps):
        out_p[f] = p
        out_a[f] = ang
        for _ in range(sub):
            v[:, 1] -= 9.81 * dt
            p += v * dt
            ang += w * dt
            on_island = np.hypot(p[:, 0], p[:, 2]) < r_island - 0.6
            floor = np.where(on_island, B * 0.5, -40.0)
            hit = p[:, 1] < floor
            if hit.any():
                p[hit, 1] = floor[hit]
                v[hit, 1] = np.where(v[hit, 1] < -1.2, -v[hit, 1] * 0.28, 0.0)
                v[hit, 0] *= 0.75
                v[hit, 2] *= 0.75
                w[hit] *= 0.6
            sea = ~on_island & (p[:, 1] < -0.4)
            v[sea] *= 0.85            # sinking slowly in the water
    return out_p.astype(np.float32), out_a.astype(np.float32)


# ---------------------------------------------------------------------- the game
class LastBase(Game):
    ID = 'last_base'
    NAME = 'Last Base 3D'
    NAME_RU = 'Последняя база 3D'
    DESC_RU = 'Шоу на выживание: базы стран или зрителей на острове, волны катастроф — метеориты, молнии, торнадо, ' \
              'цунами, ракеты. Блоки разлетаются, щиты спасают, базы рушатся. Побеждает последняя.'
    ICON = '🛡️'
    MUSIC = 'suspense'
    FORMATS = {
        'countries': {'name_ru': 'Какая страна выживет?', 'name_en': 'Which country survives?',
                      'config': {'participant_mode': 'countries', 'count': 8}},
        'names': {'name_ru': 'Имена из комментариев', 'name_en': 'Comment names', 'config': {'participant_mode': 'names', 'count': 8}},
        'colors': {'name_ru': 'Цвета', 'name_en': 'Colours', 'config': {'participant_mode': 'colors', 'count': 6}},
        'apocalypse': {'name_ru': 'Апокалипсис: 10 баз', 'name_en': 'Apocalypse: 10 bases',
                       'config': {'participant_mode': 'countries', 'count': 10, 'apocalypse': True}},
    }
    DEFAULTS = {'duration': 42.0}

    # ------------------------------------------------------------------ plan
    def simulate(self):
        cfg = self.cfg
        seed = int(cfg.get('seed', 1))
        rng = np.random.default_rng(seed * 7717 + 3)
        players = self.participants()
        N = len(players)
        n_waves = 6 if N <= 8 else 7
        if cfg.get('apocalypse'):
            n_waves = 6
        off = float(rng.uniform(0, 2 * math.pi))
        bases = []
        for i in range(N):
            a = off + 2 * math.pi * i / N
            pos = np.array([math.cos(a) * RING_R, 0.0, math.sin(a) * RING_R])
            style = int(rng.integers(0, 2))
            blk, top = base_blocks(style)
            bases.append({'pos': pos, 'ang': a, 'style': style, 'blocks': blk, 'top': top, 'yaw': -a + math.pi / 2})
        winner = int(rng.integers(0, N))
        order = [int(i) for i in rng.permutation(N) if i != winner]
        # eliminations per wave: mild start, one at a time, the final duel in the last wave
        counts = [0] * n_waves
        left = N - 1
        w = n_waves - 1
        while left > 0:
            counts[w] += 1
            left -= 1
            w = w - 1 if w > 1 else n_waves - 1
        kinds = []
        pool = ['meteor', 'lightning', 'tornado', 'tsunami', 'missile']
        while len(kinds) < n_waves:
            k = str(rng.choice(pool))
            if not kinds or kinds[-1] != k:
                kinds.append(k)
        if kinds[-1] in ('tornado', 'tsunami'):
            kinds[-1] = 'missile' if kinds[-2] != 'missile' else 'meteor'
        hp = np.ones(N)
        alive = [True] * N
        shield_used = [False] * N
        waves, hits = [], []
        oi = 0
        for wi in range(n_waves):
            t0 = HOOK + wi * WAVE
            kind = kinds[wi]
            lethal = order[oi:oi + counts[wi]]
            oi += counts[wi]
            surv = [i for i in range(N) if alive[i] and i not in lethal]
            extra = list(rng.permutation(surv))[:(1 if len(surv) <= 2 else 2)]
            targets = [int(i) for i in list(lethal) + [int(e) for e in extra]]
            rng.shuffle(targets)
            if lethal and targets[-1] not in lethal:          # a lethal hit comes last in the wave (climax)
                j = max(k for k in range(len(targets)) if targets[k] in lethal)
                targets[j], targets[-1] = targets[-1], targets[j]
            wave = {'t0': t0, 'kind': kind, 'no': wi + 1, 'targets': targets}
            span = WAVE - WARN - 0.9
            # impact times (the tornado / tsunami timings come from their motion)
            if kind == 'tsunami':
                d = normalize(np.array([math.cos(rng.uniform(0, 6.3)), 0.0, 0.0]) + np.array([0, 0, rng.uniform(-1, 1)]))
                d = normalize(np.array([d[0], 0.0, d[2]]))
                s0, speed = -ISLAND_R - 8.0, (2 * ISLAND_R + 10.0) / (span + 0.6)
                wave.update(dir=d, s0=s0, speed=speed, t_start=t0 + WARN - 0.4)
                times = {}
                for i in range(N):
                    if alive[i]:
                        times[i] = wave['t_start'] + (float(bases[i]['pos'] @ d) - s0) / speed
                hit_list = [(times[i], i, i in targets) for i in times]
            elif kind == 'tornado':
                pts = [bases[i]['pos'] for i in targets]
                first = pts[0]
                start = first + normalize(first) * 14.0
                path = [start] + pts + [pts[-1] + normalize(pts[-1] - (pts[-2] if len(pts) > 1 else start)) * 14.0]
                seg = [float(np.linalg.norm(path[k + 1] - path[k])) for k in range(len(path) - 1)]
                speed = sum(seg) / (span + 0.9)
                wave.update(path=[p.tolist() for p in path], speed=speed, t_start=t0 + WARN - 0.5)
                acc, times = 0.0, []
                for k in range(len(targets)):
                    acc += seg[k]
                    times.append((wave['t_start'] + acc / speed, targets[k], True))
                hit_list = times
            else:
                n_t = len(targets)
                hit_list = [(t0 + WARN + 0.35 + span * (k + 0.5) / n_t, targets[k], True) for k in range(n_t)]
            for (th, i, targeted) in sorted(hit_list):
                if not alive[i]:
                    continue
                lethal_i = i in lethal
                shield = False
                if not lethal_i and targeted and not shield_used[i] and rng.random() < 0.45:
                    shield, shield_used[i] = True, True
                if lethal_i:
                    frac = hp[i] - ALIVE_MIN + 0.02 + (0.05 if kind != 'tsunami' else 0.0)
                elif shield:
                    frac = 0.0
                elif targeted:
                    frac = float(min(rng.uniform(0.12, 0.22), max(0.0, hp[i] - 0.5)))
                    if i == winner:            # the winner gets scratched, never wrecked
                        frac = float(min(frac, max(0.0, hp[i] - 0.84)))
                else:
                    frac = float(min(rng.uniform(0.04, 0.09), max(0.0, hp[i] - (0.84 if i == winner else 0.5))))
                if frac <= 0 and not shield:
                    continue
                hp[i] -= frac
                hits.append({'t': float(th), 'base': int(i), 'frac': float(frac), 'kind': kind, 'shield': shield,
                             'collapse': bool(lethal_i), 'wave': wi})
                if lethal_i:
                    alive[i] = False
            waves.append(wave)
        duration = HOOK + n_waves * WAVE + WIN
        self._realise(bases, hits, rng)
        ev, lines = self._sound_and_lines(players, bases, waves, hits, winner, duration)
        return {'duration': duration, 'players': players, 'bases': bases, 'waves': waves, 'hits': hits, 'winner': winner,
                'events': ev, 'lines': lines, 'n_waves': n_waves, 'debris': self._debris,
                'intensity': [(0, 0.45), (HOOK, 0.7), (duration - WIN - 6, 1.0), (duration - WIN, 0.9), (duration, 0.7)]}

    def _realise(self, bases, hits, rng):
        """turn the planned damage into concrete blocks flying off (deterministic debris flights)"""
        rem = [np.full(len(b['blocks']), 1e9) for b in bases]     # removal time per block
        dP, dV, dW, dT, dC = [], [], [], [], []
        for h in hits:
            b = bases[h['base']]
            Rb = rot_y(b['yaw'])
            loc = np.array([blk[:3] for blk in b['blocks']])
            wpos = loc @ Rb.T + b['pos']
            inside = np.where(rem[h['base']] > h['t'])[0]
            # where the hit lands: top for meteors / lightning / missiles, outer side for tsunami / tornado
            out = normalize(b['pos'] * np.array([1, 0, 1]))
            if h['kind'] in ('tsunami', 'tornado'):
                imp = b['pos'] + out * 1.5 + np.array([0, 0.6, 0])
            else:
                ang = rng.uniform(0, 6.28)
                imp = b['pos'] + np.array([math.cos(ang) * 0.8, b['top'] + 0.6, math.sin(ang) * 0.8])
            h['point'] = imp.tolist()
            if h['shield']:
                h['point'] = (b['pos'] + normalize(imp - b['pos']) * 2.8 + np.array([0, 0.6, 0])).tolist()
                continue
            n0 = len(b['blocks'])
            k = int(round(h['frac'] * n0))
            if h['collapse']:
                k = len(inside)
            if k <= 0 or not len(inside):
                continue
            dist = np.linalg.norm(wpos[inside] - imp, axis=1) + rng.uniform(0, 0.4, len(inside))
            take = inside[np.argsort(dist)[:k]]
            for j in take:
                rem[h['base']][j] = h['t']
                p0 = wpos[j]
                if h['collapse']:
                    # collapse: blocks tumble down and outwards, upper ones later
                    v0 = normalize(p0 - b['pos'] + rng.normal(0, 0.4, 3)) * rng.uniform(1.0, 3.0)
                    v0[1] = rng.uniform(-0.5, 2.5)
                    tt = h['t'] + 0.04 * (p0[1] / B) + (0.0 if np.linalg.norm(p0 - imp) < 1.5 else rng.uniform(0.05, 0.35))
                    if np.linalg.norm(p0 - imp) < 1.6:
                        v0 = v0 + normalize(p0 - imp) * rng.uniform(2, 4.5)
                else:
                    push = normalize(p0 - imp + rng.normal(0, 0.3, 3))
                    if h['kind'] == 'tsunami':
                        push = normalize(-out + rng.normal(0, 0.3, 3)) * 0.6 + np.array([0, 0.3, 0])
                    v0 = push * rng.uniform(2.5, 5.5) + np.array([0, rng.uniform(2, 4.5), 0])
                    tt = h['t']
                rem[h['base']][j] = tt
                dP.append(p0)
                dV.append(v0)
                dW.append(rng.normal(0, 7))
                dT.append(tt)
                dC.append((h['base'], j))
        for i, b in enumerate(bases):
            b['rem'] = rem[i].tolist()
        if dP:
            ax = rng.normal(0, 1, (len(dP), 3))
            P, Aa = simulate_debris(np.array(dP), np.array(dV), np.array(dW))
            self._debris = {'P': P, 'A': Aa, 'axis': ax.astype(np.float32), 't0': np.array(dT, np.float32), 'who': dC}
        else:
            self._debris = None

    def _sound_and_lines(self, players, bases, waves, hits, winner, duration):
        tr = self.tr
        nm = lambda i: players[i]['name']
        ev, lines = [], []
        N = len(players)
        lines.append((0.25, tr('%d bases. Only one survives!' % N, '%d баз. Выживет только одна!' % N,
                               '%d база. Тек біреуі аман қалады!' % N), 3))
        ev.append(sfx(0.2, 'wind', gain_db=-16, duration=2.8))
        for w in waves:
            t0 = w['t0']
            ev.append(sfx(t0 + 0.05, 'siren', gain_db=-13, duration=1.3))
            lines.append((t0 + 0.05, tr(*[s % w['no'] for s in DIS_LINE[w['kind']]]), 3))
            if w['kind'] == 'tornado':
                ev.append(sfx(t0 + 0.4, 'wind', gain_db=-6, duration=WAVE - 0.6))
                ev.append(sfx(t0 + 0.6, 'rumble', gain_db=-12, duration=WAVE - 1.0))
            if w['kind'] == 'tsunami':
                ev.append(sfx(t0 + 0.6, 'water_ambience', gain_db=-6, duration=WAVE - 0.8))
                ev.append(sfx(t0 + 0.7, 'rumble', gain_db=-10, duration=WAVE - 1.2))
            if w['kind'] == 'lightning':
                ev.append(sfx(t0 + 0.4, 'rumble', gain_db=-14, duration=WAVE - 0.8))
        left = N
        for h in hits:
            t = h['t']
            k = h['kind']
            if k == 'meteor':
                ev.append(sfx(t - 1.0, 'whoosh', gain_db=-9, pitch=0.7))
                ev.append(sfx(t, 'explosion', gain_db=-4))
            elif k == 'missile':
                ev.append(sfx(t - 1.4, 'whoosh', gain_db=-10, pitch=1.3))
                ev.append(sfx(t, 'big_explosion', gain_db=-4))
            elif k == 'lightning':
                ev.append(sfx(t, 'thunder', gain_db=-3))
                ev.append(sfx(t, 'zap', gain_db=-8))
            elif k == 'tsunami':
                ev.append(sfx(t, 'splash', gain_db=-5))
            else:
                ev.append(sfx(t, 'impact', gain_db=-6))
            if h['shield']:
                ev.append(sfx(t + 0.02, 'magic', gain_db=-6))
                lines.append((t + 0.1, tr('Shield saved %s!' % nm(h['base']), 'Щит спас: %s!' % nm(h['base']),
                                          'Қалқан құтқарды: %s!' % nm(h['base'])), 2))
                continue
            ev.append(sfx(t + 0.05, 'block_break', gain_db=-6))
            if h['collapse']:
                left -= 1
                ev.append(sfx(t + 0.15, 'rumble', gain_db=-6, duration=1.6))
                ev.append(sfx(t + 0.3, 'elimination', gain_db=-6))
                ev.append(sfx(t + 0.4, 'crowd_aah', gain_db=-11))
                lines.append((t + 0.3, tr('%s is OUT!' % nm(h['base']), 'Вылет: %s!' % nm(h['base']),
                                          '%s ойыннан шықты!' % nm(h['base'])), 3))
                if left == 2:
                    lines.append((t + 1.6, tr('Only two bases left!', 'Осталось две базы!', 'Екі база қалды!'), 2))
            elif h['frac'] >= 0.1:
                lines.append((t + 0.1, tr('Direct hit on %s!' % nm(h['base']), 'Прямое попадание: %s!' % nm(h['base']),
                                          'Тікелей соққы: %s!' % nm(h['base'])), 1))
        tw = duration - WIN
        ev.append(sfx(tw + 0.1, 'fanfare', gain_db=-7))
        ev.append(sfx(tw + 0.2, 'cheer', gain_db=-8))
        ev.append(sfx(tw + 0.6, 'victory', gain_db=-9))
        lines.append((tw + 0.2, tr('Winner — %s!' % nm(winner), 'Победитель — %s!' % nm(winner), 'Жеңімпаз — %s!' % nm(winner)), 3))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    def title_text(self):
        n = len(self.sim['players']) if self.sim else int(self.cfg.get('count', 8))
        return (self.tr('WHICH BASE SURVIVES?', 'КАКАЯ БАЗА ВЫЖИВЕТ?', 'ҚАЙ БАЗА АМАН ҚАЛАДЫ?'),
                self.tr('%d bases · 1 survivor' % n, '%d баз · выживет одна' % n, '%d база · біреуі қалады' % n))

    def cta_text(self):
        if self.cfg.get('participant_mode') == 'names':
            return self.tr('Comment your name to get a base!', 'Напиши имя — получишь свою базу!', 'Есіміңді жаз — база аласың!')
        return self.tr('Comment your country for the next round!', 'Напиши свою страну для следующего раунда!',
                       'Келесі раундқа еліңді жаз!')

    # ------------------------------------------------------------------ setup
    def setup(self):
        from nbs3d import assets
        sim = self.sim
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 31)
        self.island = self._island(rng)
        self.decor = self._decor(rng)
        self.base_cache = {}
        self.flags = []
        pal = assets.team_colors(len(sim['bases']), seed=int(self.cfg.get('seed', 1)))
        order = np.random.default_rng(int(self.cfg.get('seed', 1)) + 5).permutation(len(pal))
        for i, b in enumerate(sim['bases']):
            p = sim['players'][i]
            col = p['color'] if self.cfg.get('participant_mode') == 'colors' else pal[int(order[i])]   # distinct castles
            b['cols'] = [_mix((158, 152, 144), col, 0.42), _mix(col, (255, 255, 255), 0.25), col, (62, 46, 36)]
            img = assets.flag_rect(p['flag']) if p.get('flag') else np.array(np.full((40, 60, 3), col), np.uint8)
            pole, flag = props3d.flag_pole(img, 2.4, 1.3)
            self.flags.append((pole, flag))
        self.deb = sim.get('debris')
        wb = sim['bases'][sim['winner']]
        conf = ((255, 200, 60), (255, 70, 150), (60, 220, 255), (120, 255, 120), (255, 255, 255))
        self.confetti = [Burst(0.15 + 1.2 * j, wb['pos'] + np.array([0, wb['top'] + 4.5, 0]), n=120, speed=6.0, spread=1.4, up=0.9,
                               life=4.5, seed=11 + j, floor_y=0.0, colors=conf, size=0.22, kind='confetti', drag=0.9) for j in range(3)]

    def _island(self, rng):
        prof = [(0.0, 0.0), (ISLAND_R - 3.0, 0.0), (ISLAND_R - 1.2, -0.22), (ISLAND_R, -0.65), (ISLAND_R + 1.2, -1.6), (0.0, -1.6)]
        m = lathe(prof, seg=56, color=(90, 170, 80))

        def fn(cen, nrm):
            r = np.hypot(cen[:, 0], cen[:, 2])
            grass = np.array([90, 170, 80], np.float32) + (np.sin(cen[:, 0] * 0.9) * np.cos(cen[:, 2] * 0.7))[:, None] * 8
            sand = np.array([228, 208, 150], np.float32)
            return np.where((r > ISLAND_R - 2.6)[:, None], sand, grass)
        return Obj(m.paint(fn), outline=True, shadow=False)

    def _decor(self, rng):
        out = []
        bp = [b['pos'] for b in self.sim['bases']]
        for k in range(16):
            for _ in range(20):
                a, r = rng.uniform(0, 6.28), rng.uniform(2.0, ISLAND_R - 3.5)
                p = np.array([math.cos(a) * r, 0, math.sin(a) * r])
                if min(np.linalg.norm(p - q) for q in bp) > 3.4:
                    break
            if k % 3 == 0:
                out.append(Obj(props3d.rock(rng.uniform(0.6, 1.2), seed=k), pos=p, outline=True))
            else:
                h = rng.uniform(2.0, 3.0)
                m = props3d.tree_round(h, seed=k) if k % 2 else props3d.tree_pine(h, seed=k)
                out.append(Obj(m, pos=p, outline=True))
        return out

    # ------------------------------------------------------------------ frames
    def _phase(self, t):
        sim = self.sim
        if t < HOOK:
            return 'hook', -1
        for w in sim['waves']:
            if t < w['t0'] + WAVE:
                return 'wave', w['no'] - 1
        return 'win', -1

    def _base_mesh(self, i, t):
        b = self.sim['bases'][i]
        rem = np.array(b['rem'])
        mask = rem > t
        key = (i, int(mask.sum()), int(np.argmin(mask)) if not mask.all() else -1)
        m = self.base_cache.get(key)
        if m is None:
            idx = np.where(mask)[0]
            if not len(idx):
                m = None
            else:
                P = np.array([b['blocks'][j][:3] for j in idx])
                C = np.array([b['cols'][b['blocks'][j][3]] for j in idx], np.float64)
                m = _cubes(P, np.zeros((len(idx), 4)), np.full(len(idx), B * 0.98), C)
            if len(self.base_cache) > 400:
                self.base_cache.clear()
            self.base_cache[key] = m
        return m, mask

    def frame(self, t):
        sim = self.sim
        ph, wi = self._phase(t)
        self._ph = (ph, wi)
        wave = sim['waves'][wi] if wi >= 0 else None
        sky = SKY[wave['kind']] if wave else 'day'
        sc = Scene(sky=sky, ground=Ground(kind='water', y=-0.55, tile=7, scroll=(t * 0.35, t * 0.2)), fog=Fog(70, 330), outline_px=2.0)
        sc.add(self.island, self.decor)
        # bases + flags
        for i, b in enumerate(sim['bases']):
            Rb = rot_y(b['yaw'])
            m, mask = self._base_mesh(i, t)
            if m is not None:
                sc.add(Obj(m, pos=b['pos'], rot=Rb, outline=True))
            pole, flag = self.flags[i]
            col = [h for h in sim['hits'] if h['base'] == i and h['collapse']]
            fall = 0.0
            if col and t >= col[0]['t']:
                fall = min(1.0, (t - col[0]['t']) / 0.9) * math.radians(88)
            base_y = b['top'] if fall == 0 else b['top'] * max(0.0, 1 - (t - col[0]['t']) * 1.6)
            Rf = Rb @ rot_z(fall)
            fp = b['pos'] + np.array([0, base_y, 0])
            sc.add(Obj(pole, pos=fp, rot=Rf, outline=True, shadow=False))
            sc.add(Obj(flag, pos=fp, rot=Rf @ rot_y(0.08 * math.sin(t * 2.3 + i)), outline=True, shadow=False, double=True))
            hp = mask.mean()
            if 0 < hp < 0.72 and not col:          # burning base
                top = b['pos'] + np.array([0, b['top'] * 0.8, 0])
                for j in range(5):
                    phs = (t * 1.6 + j / 5.0) % 1.0
                    p = top + np.array([math.sin(j * 2.3 + i) * 0.5, phs * 1.6, math.cos(j * 1.7 + i) * 0.5])
                    sc.add_sprite(Sprite(p, radius=0.45 * (1 - phs) + 0.15, color=(255, 150 - int(80 * phs), 40), alpha=0.8 * (1 - phs), kind='glow'))
                    sc.add_sprite(Sprite(p + np.array([0, 1.4, 0]), radius=0.5 + 0.9 * phs, color=(70, 70, 75), alpha=0.35 * (1 - phs), kind='soft'))
        self._debris_objs(sc, t)
        self._disasters(sc, t)
        if ph == 'win':
            lt = t - (sim['duration'] - WIN)
            for j, cf in enumerate(self.confetti):
                o = cf.mesh_obj(lt)
                if o is not None:
                    sc.add(o)
        cam = self._camera(t, ph, wi)
        self._cam = cam
        return sc, cam

    def _debris_objs(self, sc, t):
        d = self.deb
        if d is None:
            return
        act = np.where(d['t0'] <= t)[0]
        if not len(act):
            return
        a = t - d['t0'][act]
        fi = np.clip((a * FPS).astype(int), 0, d['P'].shape[0] - 1)
        P = d['P'][fi, act]
        vis = P[:, 1] > -1.2
        if not vis.any():
            return
        act, P, fi = act[vis], P[vis], fi[vis]
        A = np.concatenate([d['axis'][act], d['A'][fi, act][:, None]], 1)
        C = []
        for k in act:
            bi, j = d['who'][k]
            b = self.sim['bases'][bi]
            C.append(b['cols'][b['blocks'][j][3]])
        sc.add(Obj(_cubes(P, A, np.full(len(act), B * 0.96), np.array(C, np.float64)), outline=True, shadow=False))

    def _disasters(self, sc, t):
        sim = self.sim
        for h in sim['hits']:
            th = h['t']
            p = np.array(h['point'])
            k = h['kind']
            if k == 'meteor' and th - 1.0 <= t < th:
                a = (t - (th - 1.0)) / 1.0
                start = p + np.array([-14, 30, 9]) * (1 if h['base'] % 2 else -1) * np.array([1, 1, 1]) * np.array([1, 1, 1])
                start[1] = p[1] + 30
                q = start + (p - start) * a
                sc.add(Obj(icosphere(0.9, 1, (255, 120, 40)).emissive(), pos=q, rot=rot_y(t * 3), outline=False, shadow=False))
                sc.add_sprite(Sprite(q, radius=2.2, color=(255, 170, 60), alpha=0.6, kind='glow'))
                for j in range(1, 9):
                    qq = start + (p - start) * max(0.0, a - j * 0.04)
                    sc.add_sprite(Sprite(qq, radius=0.7 + j * 0.25, color=(120, 110, 100), alpha=0.5 * (1 - j / 9), kind='soft'))
            if k == 'missile' and th - 1.5 <= t < th:
                a = (t - (th - 1.5)) / 1.5
                start = normalize(p * np.array([1, 0, 1])) * 75 + np.array([0, 4, 0])
                q = start + (p - start) * a + np.array([0, 18 * math.sin(math.pi * a), 0])
                q2 = start + (p - start) * min(1, a + 0.02) + np.array([0, 18 * math.sin(math.pi * min(1, a + 0.02)), 0])
                dirv = normalize(q2 - q)
                R = np.stack([normalize(np.cross(dirv, [0, 1, 0])), dirv, np.cross(normalize(np.cross(dirv, [0, 1, 0])), dirv)], 1)
                mis = merge([cylinder(0.22, 2.0, 8, (235, 235, 240), base_y=-1.0), cone(0.22, 0.6, 8, (220, 40, 40), base_y=1.0)])
                sc.add(Obj(mis, pos=q, rot=R, outline=True, shadow=False))
                for j in range(1, 10):
                    aa = max(0.0, a - j * 0.03)
                    qq = start + (p - start) * aa + np.array([0, 18 * math.sin(math.pi * aa), 0])
                    sc.add_sprite(Sprite(qq, radius=0.5 + j * 0.2, color=(230, 230, 235), alpha=0.45 * (1 - j / 10), kind='soft'))
            if k == 'lightning' and th - 0.05 <= t < th + 0.28:
                rr = np.random.default_rng(int(th * 1000))
                pts = [p + np.array([0, 32, 0])]
                for j in range(1, 12):
                    a = j / 11
                    pts.append(p + np.array([rr.normal(0, 1.2) * (1 - a), 32 * (1 - a), rr.normal(0, 1.2) * (1 - a)]))
                bolt = tube(np.array(pts), r=0.12, seg=5, color=(220, 235, 255)).emissive()
                sc.add(Obj(bolt, outline=False, shadow=False))
                sc.add_sprite(Sprite(p + np.array([0, 2, 0]), radius=7.0, color=(210, 225, 255), alpha=0.55, kind='glow'))
            if th <= t < th + 1.3:      # explosion / splash / shield
                a = t - th
                if h['shield']:
                    b = sim['bases'][h['base']]
                    sc.add_sprite(Sprite(b['pos'] + np.array([0, 1.4, 0]), radius=3.4, color=(80, 220, 255), alpha=0.55 * (1 - a / 1.3), kind='glow'))
                    ring = merge([cylinder(2.9, 0.05, 32, (120, 240, 255), base_y=0.0)]).emissive()
                    sc.add(Obj(ring, pos=b['pos'] + np.array([0, 0.05, 0]), outline=False, shadow=False))
                if k in ('meteor', 'missile') or (k == 'lightning' and not h['shield']):
                    if a < 0.35:
                        sc.add_sprite(Sprite(p, radius=3.0 + a * 10, color=(255, 210, 120), alpha=0.8 * (1 - a / 0.35), kind='glow'))
                    fire = Burst(th, p, n=36, speed=8, spread=1.2, up=0.6, life=1.0, seed=int(th * 100), floor_y=0.1,
                                 colors=((255, 200, 60), (255, 120, 40), (255, 240, 200)), size=0.2, kind='cube', drag=1.0)
                    o = fire.mesh_obj(t)
                    if o is not None:
                        sc.add(o)
                    sm = Burst(th, p, n=14, speed=2.5, spread=1.3, up=0.8, life=1.3, seed=int(th * 100) + 1, floor_y=-1e9, size=0.8, drag=1.2)
                    sc.add_sprite(*sm.sprites(t, color=(80, 78, 76), alpha=0.55, grow=1.8))
        # tornado / tsunami bodies
        for w in sim['waves']:
            if w['kind'] == 'tornado' and w['t_start'] - 0.6 <= t < w['t0'] + WAVE:
                self._tornado(sc, w, t)
            if w['kind'] == 'tsunami' and w['t_start'] - 0.3 <= t < w['t0'] + WAVE:
                self._tsunami(sc, w, t)

    def _tornado_pos(self, w, t):
        path = [np.array(p) for p in w['path']]
        s = max(0.0, (t - w['t_start']) * w['speed'])
        for k in range(len(path) - 1):
            L = float(np.linalg.norm(path[k + 1] - path[k]))
            if s <= L:
                return path[k] + (path[k + 1] - path[k]) * (s / max(L, 1e-6))
            s -= L
        return path[-1]

    def _tornado(self, sc, w, t):
        c = self._tornado_pos(w, t)
        grow = min(1.0, (t - (w['t_start'] - 0.6)) / 0.8)
        fade = min(1.0, (w['t0'] + WAVE - t) / 0.6)
        k = grow * fade
        for lv in range(15):
            h = lv * 1.25
            r = (0.5 + 0.32 * lv) * k
            for j in range(6):
                a = t * (5.0 - lv * 0.18) + j * 1.047 + lv * 0.5
                p = c + np.array([math.cos(a) * r, h + 0.3, math.sin(a) * r])
                g = 95 + lv * 4
                sc.add_sprite(Sprite(p, radius=(0.9 + 0.12 * lv) * k, color=(g, g, g + 6), alpha=0.5 * k, kind='soft'))
        rr = np.random.default_rng(3)
        for j in range(14):
            a = t * 4.0 + j * 0.45
            h = (j * 0.9 + t * 2.0) % 12
            r = 0.8 + h * 0.3
            p = c + np.array([math.cos(a) * r, h, math.sin(a) * r])
            sc.add(Obj(box(0.3, 0.3, 0.3, (110, 90, 70)), pos=p, rot=rot_y(a) @ rot_x(a * 1.3), outline=False, shadow=False))

    def _tsunami(self, sc, w, t):
        d = np.array(w['dir'])
        s = w['s0'] + (t - w['t_start']) * w['speed']
        side = normalize(np.cross(d, [0, 1, 0]))
        rise = min(1.0, max(0.0, (t - (w['t_start'] - 0.3)) / 0.7))
        fall = min(1.0, max(0.0, (w['t0'] + WAVE - t) / 0.8))
        H = 5.6 * rise * fall
        if H < 0.05:
            return
        prof = [(-7.0, -0.6), (-4.0, H * 0.35), (-1.5, H * 0.85), (0.0, H), (0.7, H * 0.8), (0.9, H * 0.45), (0.6, -0.6)]
        nseg = 18
        V, F, C = [], [], []
        width = 60.0
        for i in range(nseg + 1):
            u = (i / nseg - 0.5) * width
            for (x, y) in prof:
                V.append(d * (s + x) + side * u + np.array([0, y - 0.55, 0]))
        m = len(prof)
        for i in range(nseg):
            for j in range(m - 1):
                a = i * m + j
                b2, c2, d2 = a + 1, a + m, a + m + 1
                F += [[a, c2, d2], [a, d2, b2]]
                col = (245, 250, 255) if j in (3, 4) else ((40, 110, 170) if j < 2 else (60, 150, 200))
                C += [col, col]
        sc.add(Obj(Mesh(np.array(V), F, np.array(C, np.float32)), outline=True, shadow=False, double=True))
        for j in range(12):
            u = (j / 11 - 0.5) * width * 0.9
            p = d * (s + 0.3) + side * u + np.array([0, H - 0.3, 0])
            sc.add_sprite(Sprite(p, radius=2.2, color=(250, 252, 255), alpha=0.75, kind='soft'))
            sc.add_sprite(Sprite(p + d * 1.2 + np.array([0, -1.6, 0]), radius=1.8, color=(235, 245, 255), alpha=0.55, kind='soft'))

    # ------------------------------------------------------------------ cameras
    def _camera(self, t, ph, wi):
        sim = self.sim
        if ph == 'hook':
            a = 0.6 + t * 0.18
            return Camera(pos=(math.cos(a) * 40, 25 - 3 * t / HOOK, math.sin(a) * 40), target=(0, 0, 0), fov=52)
        if ph == 'win':
            b = sim['bases'][sim['winner']]
            lt = t - (sim['duration'] - WIN)
            a = b['ang'] + 0.5 * math.sin(lt * 0.35)
            out = np.array([math.cos(a), 0, math.sin(a)])
            return Camera(pos=b['pos'] + out * 13.5 + np.array([0, 6.4, 0]), target=b['pos'] + np.array([0, 3.7, 0]), fov=50)
        w = sim['waves'][wi]
        lt = t - w['t0']
        if lt < WARN - 0.35:            # warning: wide shot of the whole island and the coming disaster
            a = 0.4 + wi * 1.3
            return Camera(pos=(math.cos(a) * 34, 19, math.sin(a) * 34), target=(0, 2.0, 0), fov=54)
        if w['kind'] == 'tornado':
            c = self._tornado_pos(w, max(t, w['t_start']))
            dirc = normalize(c * np.array([1, 0, 1]) + np.array([0.01, 0, 0]))
            return Camera(pos=c + dirc * 14 + np.array([0, 9, 0]) + np.cross(dirc, [0, 1, 0]) * 6, target=c + np.array([0, 3, 0]), fov=55)
        if w['kind'] == 'tsunami':
            d = np.array(w['dir'])
            s = w['s0'] + (t - w['t_start']) * w['speed']
            side = normalize(np.cross(d, [0, 1, 0]))
            front = d * s
            return Camera(pos=front - d * 16 + side * 14 + np.array([0, 13, 0]), target=front + d * 4, fov=56)
        # meteor / lightning / missile: cut to the next target ~1 s before its impact
        hs = [h for h in sim['hits'] if h['wave'] == wi]
        cur = None
        for h in hs:
            if t >= h['t'] - 1.1:
                cur = h
        if cur is None:
            cur = hs[0] if hs else None
        if cur is None:
            return Camera(pos=(30, 18, 30), target=(0, 1, 0), fov=54)
        b = sim['bases'][cur['base']]
        out = normalize(b['pos'] * np.array([1, 0, 1]))
        tan = np.cross(out, [0, 1, 0])
        sgn = 1 if cur['base'] % 2 else -1
        drift = (t - (cur['t'] - 1.1)) * 0.35
        return Camera(pos=b['pos'] + out * 10.5 + tan * (3.5 + drift) * sgn + np.array([0, 6.0, 0]),
                      target=b['pos'] + np.array([0, 1.7, 0]), fov=52)

    # ------------------------------------------------------------------ HUD
    def hud(self, img, t):
        from nbs3d import hud
        sim = self.sim
        ph, wi = self._ph
        P = sim['players']
        u = img.width / 1080.0
        if ph == 'hook':
            return
        if ph == 'win':
            w = sim['winner']
            lt = t - (sim['duration'] - WIN)
            hud.winner(img, P[w]['name'], flag=P[w].get('flag'), color=P[w]['color'], k=min(1.0, lt / 0.45), lang=self.lang(), y=430)
            return
        # health of every base
        N = len(P)
        rows = []
        state = []
        for i, b in enumerate(sim['bases']):
            rem = np.array(b['rem'])
            hp = float((rem > t).mean())
            out = any(h['collapse'] and h['base'] == i and t >= h['t'] for h in sim['hits'])
            state.append((out, -hp, i))
        for out, nhp, i in sorted(state):
            hp = int(round(-nhp * 100))
            rows.append({'name': P[i]['name'], 'flag': P[i].get('flag'), 'color': P[i]['color'],
                         'value': None if out else '%d%%' % hp, 'out': out})
        hud.leaderboard(img, rows, xy=(28, 250), width=420, title=self.tr('BASES', 'БАЗЫ', 'БАЗАЛАР'), max_rows=N,
                        highlight=None, lang=self.lang(), row_h=50)
        left = sum(1 for s in state if not s[0])
        lab = '%s: %d' % (self.tr('BASES LEFT', 'ОСТАЛОСЬ БАЗ', 'ҚАЛҒАН БАЗА'), left)
        wdt = hud.text_size(lab, 42 * u)[0] / u + 70
        hud.panel(img, ((540 - wdt / 2) * u, 160 * u, (540 + wdt / 2) * u, 228 * u), (12, 12, 22, 210), 32, border=(255, 200, 61), border_w=4)
        hud.text(img, (540 * u, 194 * u), lab, 42, (255, 200, 61), anchor='mm', stroke=4, shadow=False)
        w = sim['waves'][wi]
        lt = t - w['t0']
        if lt < 1.4:
            hud.banner(img, self.tr('WAVE %d' % w['no'], 'ВОЛНА %d' % w['no'], '%d-ТОЛҚЫН' % w['no']), y=1010,
                       k=min(1.0, lt / 0.25), size=96, color=(255, 90, 90), sub=self.tr(*DIS[w['kind']]))
            return
        for h in sim['hits']:
            if h['collapse'] and 0.25 <= t - h['t'] < 2.0:
                hud.banner(img, self.tr('OUT!', 'ВЫЛЕТ!', 'ШЫҚТЫ!'), y=1040, k=min(1.0, (t - h['t'] - 0.25) / 0.3), size=96,
                           color=(255, 90, 90), sub=P[h['base']]['name'])
                break
            if h['shield'] and 0.0 <= t - h['t'] < 1.3:
                hud.banner(img, self.tr('SHIELD!', 'ЩИТ!', 'ҚАЛҚАН!'), y=1040, k=min(1.0, (t - h['t']) / 0.25), size=86,
                           color=(90, 220, 255), sub=P[h['base']]['name'])
                break
