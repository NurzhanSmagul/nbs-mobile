"""OBBY RUN 3D - parkour obstacle-course race of stick runners high above glowing lava.
Countries / names from the comments / colours run, jump and climb through a seeded procedural course (stepping
stones, moving ferries, lifts, spinning bars, narrow beams, vanishing tiles, falling slabs, trampolines, conveyor
belts, giant stairs, ladder walls, zig-zag wall hops, red kill bricks) with checkpoints, lava falls + respawns, a
slow-motion final jump and a podium. Format 'lava_rising': the lava rises and swallows the slowest runners.
Helpers (local to this game): _obby_run_poses (IK gait + new poses), _obby_run_course, _obby_run_sim."""
import math
import numpy as np

from nbs3d.math3d import rot_y, rot_x, rot_z, damp, normalize
from nbs3d.mesh import Mesh, merge, box, cylinder, icosphere, cone, torus, checker_paint
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Light, Sky, Sprite
from nbs3d.game import Game, sfx, interp_frames
from nbs3d.physics import Burst
from nbs3d.character import Character
from nbs3d import props3d

from . import _obby_run_poses as PZ
from ._obby_run_course import (build_course, Occ, dyn_boxes, ferry_z, lift_y, spin_angle, slab, LW, TH, G)
from ._obby_run_sim import (Runner, sample, progress_at, FPS, EXPR, ST_RUN, ST_STAND, ST_AIR, ST_FALL, ST_HIDDEN,
                            ST_CLIMB, ST_DONE, ST_ZAP)

INTRO = 3.0
PODIUM = 5.6
SLOW_K = 0.36
T_MAX = 70.0

FEATURE_LINES = {
    'stones': ('Stepping stones over lava!', 'Камни над лавой!', 'Лава үстіндегі тастар!'),
    'ferry': ('Wait for the moving platform!', 'Ждём движущуюся платформу!', 'Қозғалмалы платформаны күтеміз!'),
    'elevator': ('Going up!', 'Лифт наверх!', 'Жоғары көтерілеміз!'),
    'spinner': ('Jump the spinning bar!', 'Прыжок через вертушку!', 'Айналғыштан секір!'),
    'beams': ('Narrow beams, careful!', 'Узкие балки, осторожно!', 'Тар арқалықтар, абайла!'),
    'tiles': ('The tiles are vanishing!', 'Плитки исчезают!', 'Плиталар жоғалып жатыр!'),
    'drop': ('Falling platforms!', 'Падающие платформы!', 'Құлайтын платформалар!'),
    'trampoline': ('Trampoline! Big jump!', 'Батут! Большой прыжок!', 'Батут! Үлкен секіріс!'),
    'conveyor': ('Conveyor belt!', 'Беговая лента!', 'Жүгіру таспасы!'),
    'stairs': ('Giant stairs!', 'Гигантская лестница!', 'Алып баспалдақ!'),
    'ladder': ('Climb the wall!', 'Лезем на стену!', 'Қабырғаға өрмелейміз!'),
    'zigzag': ('Zig-zag wall hops!', 'Прыжки зигзагом!', 'Зигзаг секірістер!'),
    'killbricks': ('Avoid the red blocks!', 'Не трогай красные блоки!', 'Қызыл блоктарға тиме!'),
    'gap': ('Big jump!', 'Большой прыжок!', 'Үлкен секіріс!'),
}
SHOT_PREF = {'stones': ['top', 'chase', 'side'], 'ferry': ['side', 'wide', 'chase'], 'elevator': ['side', 'low', 'chase'],
             'spinner': ['top', 'chase', 'side'], 'beams': ['chase', 'side', 'top'], 'tiles': ['top', 'chase', 'side'],
             'drop': ['side', 'top', 'chase'], 'trampoline': ['side', 'low', 'chase'], 'conveyor': ['side', 'chase', 'top'],
             'stairs': ['side', 'chase', 'low'], 'ladder': ['side', 'chase', 'top'], 'zigzag': ['side', 'chase', 'top'],
             'killbricks': ['chase', 'top', 'side'], 'gap': ['low', 'side', 'chase'], 'final': ['side', 'chase'],
             'pad': ['chase', 'side', 'front'], 'start': ['chase', 'top'], 'finish': ['chase']}
STYLE_SKY = {
    'sunset': Sky(top=(64, 58, 140), horizon=(255, 160, 100), below=(150, 60, 40), sun=True, sun_color=(255, 210, 150),
                  clouds=0.45, cloud_color=(255, 190, 170)),
    'night': Sky(top=(10, 12, 40), horizon=(70, 48, 110), below=(90, 30, 30), sun=False, clouds=0.18, stars=1.0,
                 cloud_color=(120, 80, 130)),
    'dusk': Sky(top=(36, 22, 70), horizon=(240, 105, 70), below=(130, 40, 25), sun=False, clouds=0.32, stars=0.5,
                cloud_color=(150, 80, 90)),
}


def _ease(k):
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


class ObbyRun(Game):
    ID = 'obby_run'
    NAME = 'Obby Run 3D'
    NAME_RU = 'Паркур-забег 3D'
    DESC_RU = ('Человечки стран или зрителей бегут паркур над лавой: камни, вертушки, батуты, лестницы, '
               'исчезающие плитки. Падения, чекпоинты и финальный прыжок в замедлении. Кто первый?')
    ICON = '🏃'
    MUSIC = 'arcade'
    FORMATS = {
        'countries': {'name_ru': 'Какая страна финиширует первой?', 'name_en': 'Which country finishes first?',
                      'config': {'participant_mode': 'countries', 'count': 10, 'rising': False}},
        'names': {'name_ru': 'Имена из комментариев', 'name_en': 'Names from the comments',
                  'config': {'participant_mode': 'names', 'count': 10, 'rising': False}},
        'lava_rising': {'name_ru': 'Лава поднимается (на выбывание)', 'name_en': 'The lava is rising (elimination)',
                        'config': {'participant_mode': 'countries', 'count': 10, 'rising': True}},
        'colors': {'name_ru': 'Цвета', 'name_en': 'Colours',
                   'config': {'participant_mode': 'colors', 'count': 8, 'rising': False}},
    }
    DEFAULTS = {'duration': 42.0}

    # ================================================================== simulation
    def simulate(self):
        cfg = self.cfg
        players = self.participants()
        n = len(players)
        seed = int(cfg.get('seed', 1))
        rising = bool(cfg.get('rising'))
        D = float(cfg.get('duration', 42.0))
        target = max(14.0, D - INTRO - PODIUM - 3.3 - 2.9)
        rng = np.random.default_rng(seed * 31 + 7)
        lanes = [int(x) for x in rng.permutation(n)]
        skills = [float(x) for x in 0.72 + 0.28 * rng.random(n)]
        est_target = target
        best = None
        for attempt in range(6):
            layout = attempt // 2          # the same layout is first re-sized, then a new layout is tried
            if attempt % 2 == 0 and attempt:
                est_target = target
            course = build_course(seed, n, rising, est_target, layout)
            res = self._candidates(course, lanes, skills, seed + layout * 977, target, rising)
            tw = res['tw']
            err = abs(tw - target) / target if tw else 9.0
            if best is None or err < best[0]:
                best = (err, course, res)
            if err < 0.07:
                break
            est_target = est_target * min(1.3, max(0.75, target / max(6.0, tw or target * 1.6)))
        _, course, res = best
        return self._direct(course, res['runners'], players, rising)

    def _candidates(self, course, lanes, skills, seed, target, rising):
        n = len(lanes)
        best = None
        K = 10
        for c in range(K):
            runners = [Runner(i, lanes[i], course, skills[i], seed * 1000 + c * 37 + i * 101 + 5, rising).run(T_MAX)
                       for i in range(n)]
            sc, tw = self._score(runners, course, target, rising)
            if best is None or sc > best[0]:
                best = (sc, runners, tw)
        return {'runners': best[1], 'tw': best[2], 'score': best[0]}

    def _score(self, runners, course, target, rising):
        n = len(runners)
        fin = sorted([r.finish_t for r in runners if r.finish_t is not None])
        if not fin:
            return -999.0, None
        tw = fin[0]
        sc = -abs(tw - target) * 0.9
        keep = 3
        if rising:
            outs = sum(1 for r in runners if r.out)
            if n - outs < keep + 1:
                sc -= 30
            sc += 2.0 if 1 <= outs <= max(1, n - keep - 3) else -3.0
        else:
            sc += 0 if len(fin) >= 3 and fin[2] - tw < 5.0 else -6
        ts = np.arange(2.0, tw, 0.1)
        S = np.stack([progress_at(r, ts) for r in runners], 1)
        for i, r in enumerate(runners):
            if r.finish_t is not None:
                S[ts >= r.finish_t, i] = 1e6 - r.finish_t
        lead = np.argmax(S, 1)
        changes, last, hold = 0, lead[0], 0
        cur = lead[0]
        for k in range(1, len(lead)):
            if lead[k] != cur:
                cur = lead[k]
                hold = 0
            else:
                hold += 1
                if hold == 10 and cur != last:
                    changes += 1
                    last = cur
        sc += min(changes, 4) * 2.2 - max(0, changes - 5) * 1.0
        falls = [(t, r.i) for r in runners for (t, k, p, x) in r.ev if k in ('fall', 'zap') and t < tw]
        sc += min(len(falls), 9) * 0.55 - max(0, len(falls) - 12) * 0.5
        zs = np.array([m['z0'] for m in course['mods']])
        per_mod = {}
        for r in runners:
            for (t, k, p, x) in r.ev:
                if k in ('fall', 'zap') and t < tw:
                    mi = int(np.searchsorted(zs, p[2], side='right'))
                    per_mod[mi] = per_mod.get(mi, 0) + 1
        sc -= sum(max(0, v - 2) for v in per_mod.values()) * 1.6
        top_falls = 0
        for (t, i) in falls:
            k = int(np.clip(np.searchsorted(ts, t), 0, len(ts) - 1))
            order = list(np.argsort(-S[k]))
            if order.index(i) < 3:
                top_falls += 1
        sc += min(top_falls, 2) * 1.6
        if len(fin) >= 2:
            m = fin[1] - fin[0]
            sc += 2.5 if 0.25 < m < 1.8 else (1.0 if m < 3.0 else -1.0)
        win = [r for r in runners if r.finish_t == tw][0]
        if win.fails:
            sc += 1.5
        closes = sum(1 for r in runners for (t, k, p, x) in r.ev if k == 'close' and t < tw)
        sc += min(closes, 4) * 0.4
        if win.final_jump and win.final_jump[2] == 'close':
            sc += 1.5
        return sc, tw

    # ------------------------------------------------------------------ rising lava schedule
    def _lava_plan(self, course, runners, tw):
        """lava height knots + catches (victim, time). The lava only ever rises and never touches a runner who is
        not the planned victim."""
        n = len(runners)
        keep = 3
        ts = np.arange(0.0, tw + 6.0, 1.0 / FPS)

        def surf_h(r):
            """height of the surface the runner stands on (or took off from) over time; inf once finished/out"""
            h = np.full(len(ts), np.inf)
            acts = r.acts
            j = 0
            last = acts[0].get('p', acts[0].get('p0'))[1]
            for f, t in enumerate(ts):
                while j < len(acts) - 1 and t >= acts[j]['t1']:
                    j += 1
                a = acts[j]
                if r.finish_t is not None and t >= r.finish_t:
                    break
                if a['k'] in ('fall', 'hidden'):
                    break
                if a['k'] == 'jump':
                    y = min(a['p0'][1], a['p1'][1])
                elif a['k'] == 'stand' and a.get('ride') is not None:
                    m = course['mods'][a['ride'][1]]
                    y = m['y0'] if a['ride'][0] == 'ferry' else lift_y(m, t)
                elif a['k'] in ('climb', 'mantle'):
                    y = a['yref']
                else:
                    p = a.get('p', a.get('p0'))
                    y = p[1]
                last = y
                h[f] = y
            return h
        H = np.stack([surf_h(r) for r in runners], 1)
        out_t = {r.i: (r.out_t if r.out else None) for r in runners}
        n_nat = sum(1 for r in runners if r.out)
        need = max(0, n - keep - n_nat)
        catches = []
        if need > 0:
            t0, t1 = 5.5, max(8.0, tw - 3.5)
            plan_t = list(np.linspace(t0, t1, need)) if need > 1 else [0.5 * (t0 + t1)]
            alive = set(range(n)) - set(i for i in range(n) if out_t[i] is not None and out_t[i] < 1e9)
            for te in plan_t:
                f = int(min(len(ts) - 1, te * FPS))
                cand = [i for i in range(n) if out_t[i] is None and i not in [c[1] for c in catches]
                        and np.isfinite(H[f, i])]
                if len(cand) <= keep:
                    break
                # victim: the lowest runner who is standing (not mid-jump) a moment around te
                v = min(cand, key=lambda i: H[f, i])
                for df in range(0, 20):
                    ff = min(len(ts) - 1, f + df)
                    a_ok = True
                    for a in runners[v].acts:
                        if a['t0'] <= ts[ff] < a['t1'] and a['k'] in ('jump', 'fall'):
                            a_ok = False
                    if a_ok:
                        f = ff
                        break
                catches.append((float(ts[f]), v, float(H[f, v])))
        # knots: monotone, below every other alive runner
        knots = [(0.0, 0.0)]
        prev_t, prev_y = 0.0, 0.0
        caught = set()
        for (te, v, hv) in catches:
            y_target = hv + 0.06
            fa = int(prev_t * FPS)
            fb = int(te * FPS)
            others = [i for i in range(n) if i != v and i not in caught]
            for f in range(fa, fb + 1):
                tt = ts[min(f, len(ts) - 1)]
                lin = prev_y + (y_target - prev_y) * (tt - prev_t) / max(1e-6, te - prev_t)
                lim = min([H[min(f2, len(ts) - 1), i] for i in others for f2 in range(f, fb + 1, 6)] + [1e9]) - 0.45
                knots.append((float(tt), float(max(prev_y, min(lin, lim)))))
            knots.append((te, y_target))
            prev_t, prev_y = te, y_target
            caught.add(v)
        # after the last catch: slow rise that stays well below the survivors
        others = [i for i in range(n) if i not in caught and out_t[i] is None]
        lim = min([np.nanmin(np.where(np.isfinite(H[int(prev_t * FPS):, i]), H[int(prev_t * FPS):, i], np.nan))
                   for i in others if np.isfinite(H[int(prev_t * FPS):, i]).any()] + [prev_y + 3.0])
        knots.append((prev_t + 8.0, max(prev_y, min(prev_y + 1.2, lim - 0.8))))
        knots.append((T_MAX + 10, max(prev_y, min(prev_y + 1.6, lim - 0.8))))
        kt = np.array([k[0] for k in knots])
        ky = np.maximum.accumulate(np.array([k[1] for k in knots]))
        return kt, ky, catches

    def _apply_catches(self, runners, catches, lava):
        kt, ky = lava
        for (te, v, hv) in catches:
            r = runners[v]
            acts = [a for a in r.acts if a['t0'] < te]
            last = acts[-1]
            last['t1'] = te
            from ._obby_run_sim import act_pos
            p, _ = act_pos(last, te, r.c)
            if last['k'] == 'stand' and last.get('ride') is not None:
                pass
            r.acts = acts
            r.t = te
            r.p = np.array(p, np.float64)
            r.p[1] = hv
            r.ev = [e for e in r.ev if e[0] < te]
            a = r._act('stand', 0.9, p=r.p.copy(), pose='panic', sfix=r.s())
            r.ev.append((te, 'caught', r.p.copy(), None))
            r.ev.append((te + 0.9, 'poof', r.p.copy(), 'lava'))
            r._act('hidden', T_MAX + 5 - r.t, p=r.p.copy(), sfix=a['sfix'])
            r.out, r.out_t, r.finish_t = True, te + 0.9, None
        # natural falls end where the (risen) lava surface is
        for r in runners:
            for k, a in enumerate(r.acts):
                if a['k'] != 'fall':
                    continue
                tau = np.arange(0.0, a['t1'] - a['t0'] + 1e-6, 1.0 / 120)
                y = a['p0'][1] + a['v0'][1] * tau - 0.5 * G * tau * tau
                ly = np.interp(a['t0'] + tau, kt, ky)
                hit = np.where(y <= ly - 0.15)[0]
                if len(hit):
                    t_new = a['t0'] + tau[hit[0]]
                    dt = a['t1'] - t_new
                    if dt > 1e-3:
                        a['t1'] = t_new
                        for b in r.acts[k + 1:]:
                            b['t0'] -= dt
                            b['t1'] -= dt
                        r.ev = [((e[0] - dt) if e[0] > t_new + 1e-6 else e[0],) + tuple(e[1:]) for e in r.ev]
                        if r.out_t is not None and r.out_t > t_new:
                            r.out_t -= dt
                        for i, e in enumerate(r.ev):
                            if e[1] == 'splash' and abs(e[0] - t_new) < 0.05:
                                tt = a['t1'] - a['t0']
                                r.ev[i] = (e[0], 'splash', a['p0'] + a['v0'] * tt + np.array([0, -0.5 * G * tt * tt, 0]), e[3])
                    if r.acts[-1]['t1'] < T_MAX + 5:
                        r.acts[-1]['t1'] = T_MAX + 5

    # ------------------------------------------------------------------ direction
    def _direct(self, course, runners, players, rising):
        n = len(runners)
        fin0 = sorted([r.finish_t for r in runners if r.finish_t is not None])
        tw0 = fin0[0] if fin0 else 30.0
        lava = None
        catches = []
        if rising:
            kt, ky, catches = self._lava_plan(course, runners, tw0)
            lava = (kt, ky)
            self._apply_catches(runners, catches, lava)
        fin = sorted([(r.finish_t, r.i) for r in runners if r.finish_t is not None])
        finishers = [i for (t, i) in fin]
        winner = finishers[0] if finishers else 0
        tw = fin[0][0] if fin else T_MAX
        t3 = fin[2][0] if len(fin) >= 3 else 1e9
        T = min(max(tw + 3.0, t3 + 0.8), tw + 5.0)
        F = int(T * FPS) + 3
        order_fin = {i: k + 1 for k, i in enumerate(finishers)}
        recs = [sample(r, F, order_fin.get(r.i, 0)) for r in runners]
        rec = {}
        for key in recs[0]:
            rec[key] = np.stack([q[key] for q in recs], 1)
        # ranking per frame
        ft = [r.finish_t for r in runners]
        outt = [r.out_t if r.out else None for r in runners]
        rank = np.zeros((F, n), np.int16)
        alive = np.ones((F, n), bool)
        for f in range(F):
            t = f / FPS
            done = sorted([i for i in range(n) if ft[i] is not None and ft[i] <= t + 1e-6], key=lambda i: ft[i])
            gone = sorted([i for i in range(n) if outt[i] is not None and outt[i] <= t + 1e-6 and i not in done],
                          key=lambda i: -outt[i])
            act = sorted([i for i in range(n) if i not in done and i not in gone], key=lambda i: -rec['prog'][f, i])
            rank[f] = done + act + gone
            for i in gone:
                alive[f, i] = False
        # slow motion on the winner's final jump
        seg = [(0.0, INTRO, 0.0, 0.0, 'intro')]
        vt = INTRO
        slow = None
        wr = runners[winner]
        if wr.final_jump and wr.final_jump[1] < T:
            a, b = wr.final_jump[0] - 0.3, wr.final_jump[1] + 0.22
            slow = (a, b)
        if slow:
            seg.append((vt, vt + slow[0], 0.0, slow[0], 'race'))
            vt += slow[0]
            dur = (slow[1] - slow[0]) / SLOW_K
            seg.append((vt, vt + dur, slow[0], slow[1], 'slow'))
            vt += dur
            seg.append((vt, vt + (T - slow[1]), slow[1], T, 'race'))
            vt += T - slow[1]
        else:
            seg.append((vt, vt + T, 0.0, T, 'race'))
            vt += T
        seg.append((vt, vt + PODIUM, T, T, 'podium'))
        duration = vt + PODIUM
        # events gathered from all runners
        evs = sorted([(e[0], e[1], np.asarray(e[2], np.float64), e[3], r.i) for r in runners for e in r.ev if e[0] <= T + 0.5],
                     key=lambda e: e[0])
        cams, featured = self._cameras(course, rec, rank, alive, T, evs, runners, winner, slow, lava, catches)
        vis_data = self._visual_data(course, runners, evs, T)
        events, lines = self._sound_and_lines(course, rec, rank, alive, T, evs, runners, players, winner, finishers, seg,
                                              cams, featured, catches, rising)
        tf = self._v_of_s(seg, tw)
        inten = [(0.0, 0.35), (INTRO - 0.1, 0.45), (INTRO, 0.8), (max(INTRO + 1, tf - 7), 0.85), (tf, 1.0),
                 (tf + 1.5, 0.75), (duration, 0.7)]
        return {'duration': duration, 'events': events, 'lines': lines, 'players': players, 'seg': seg,
                'course': course, 'rec': rec, 'rank': rank, 'alive': alive, 'finish_t': ft, 'out_t': outt,
                'winner': winner, 'finishers': finishers, 'T': T, 'cams': cams, 'vis': vis_data,
                'lava': (None if lava is None else (lava[0].astype(np.float32), lava[1].astype(np.float32))),
                'catches': catches, 'rising': rising, 'intensity': inten, 'slow': slow,
                'lanes': [r.lane for r in runners]}

    @staticmethod
    def _v_of_s(seg, s):
        """video time of sim time s (race / slow-motion segments)"""
        for (v0, v1, s0, s1, mode) in seg:
            if mode in ('race', 'slow') and s0 - 1e-6 <= s <= s1 + 1e-6:
                return v0 + (s - s0) * (v1 - v0) / max(1e-6, s1 - s0)
        last = [x for x in seg if x[4] in ('race', 'slow')][-1]
        return last[1] + (s - last[3])

    # ------------------------------------------------------------------ visuals that depend on the race
    def _visual_data(self, course, runners, evs, T):
        tiles, slabs, bounces = {}, {}, []
        for r in runners:
            for mi, d in r.tiles.items():
                tiles[(mi, r.lane)] = {j: sorted(v) for j, v in d.items()}
            for mi, d in r.slabs.items():
                slabs[(mi, r.lane)] = {j: sorted(v) for j, v in d.items()}
            for (t, mi) in r.bounces:
                bounces.append((t, mi, r.lane))
        cp_on = {}
        for (t, k, p, x, i) in evs:
            if k == 'checkpoint' and x not in cp_on:
                cp_on[x] = t
        fx = [(t, k, p, i) for (t, k, p, x, i) in evs if k in ('splash', 'respawn', 'zap', 'poof', 'caught', 'finish', 'hit', 'thud')]
        return {'tiles': tiles, 'slabs': slabs, 'bounces': bounces, 'cp_on': cp_on, 'fx': fx}

    # ------------------------------------------------------------------ cameras
    def _cameras(self, course, rec, rank, alive, T, evs, runners, winner, slow, lava, catches):
        occ = Occ(course['occ'])
        F = rec['pos'].shape[0]
        n = rec['pos'].shape[1]
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 5)
        mods = course['mods']
        zs = np.array([m['z0'] for m in mods])
        out_p, out_t, out_f = np.zeros((F, 3)), np.zeros((F, 3)), np.zeros(F)
        lava_y = (lambda t: float(np.interp(t, lava[0], lava[1]))) if lava else (lambda t: 0.0)
        ft = [r.finish_t for r in runners]

        def mod_at(z):
            return mods[int(np.clip(np.searchsorted(zs, z, side='right') - 1, 0, len(mods) - 1))]

        def too_close(cp, f, lim=3.3, skip=None):
            vis_i = np.where(rec['vis'][f])[0]
            if skip is not None:
                vis_i = vis_i[vis_i != skip]
            if not len(vis_i):
                return False
            q = rec['pos'][f, vis_i].astype(np.float64) + np.array([0.0, 1.2, 0.0])
            return bool((np.linalg.norm(q - cp, axis=1) < lim).any())

        def frame_ok(cp, ct, fov, pts, t, strict=True):
            f = int(min(F - 1, t * FPS))
            if cp[1] < lava_y(t) + 1.3:
                return False
            if too_close(cp, f, 3.8):
                return False
            dyn = dyn_boxes(course, t)
            if occ.inside(cp, 0.5, extra=dyn):
                return False
            if not occ.sees(cp, pts, extra=dyn):
                return False
            if strict:
                cam = Camera(cp, ct, fov)
                r_, u_, f_ = cam.basis()
                fy = 960.0 / math.tan(math.radians(fov) / 2)
                for q in pts[:2]:
                    d = q - cp
                    z = d @ f_
                    if z < 0.8:
                        return False
                    x = 540 + (d @ r_) * fy / z
                    y = 960 - (d @ u_) * fy / z
                    if not (80 < x < 1000 and 330 < y < 1330):
                        return False
            return True

        def want(name, pc, lp, sd, anc):
            if name == 'chase':
                return (np.array([pc[0] * 0.6 + 0.7 * sd, pc[1] + 4.6, pc[2] - 7.2]),
                        np.array([pc[0] * 0.85, pc[1] + 0.4, pc[2] + 3.4]), 58.0, 4.0)
            if name == 'side':
                return (np.array([pc[0] - 7.4 * sd, pc[1] + 2.5, pc[2] - 2.2]),
                        np.array([pc[0], pc[1] + 0.9, pc[2] + 1.4]), 54.0, 3.5)
            if name == 'top':
                return (np.array([pc[0] + 1.1 * sd, pc[1] + 8.6, pc[2] - 4.4]),
                        np.array([pc[0], pc[1] + 0.3, pc[2] + 2.4]), 56.0, 3.0)
            if name == 'low':
                return (np.array([pc[0] - 4.3 * sd, pc[1] + 0.55, pc[2] + 3.4]),
                        np.array([pc[0], pc[1] + 1.35, pc[2] - 0.6]), 60.0, 4.0)
            if name == 'wide':
                return (np.array([pc[0] - 11.5 * sd, pc[1] + 8.0, pc[2] - 8.5]),
                        np.array([pc[0], pc[1] + 0.2, pc[2] + 2.5]), 50.0, 2.0)
            if name == 'front':
                return anc, np.array([pc[0], pc[1] + 1.0, pc[2]]), 52.0, 9.0
            if name == 'finish':
                return anc, np.array([pc[0] * 0.25, course['y_fin'] + 0.9, course['z_line'] + 0.5]), 52.0, 9.0
            return None

        def focus(f):
            t = f / FPS
            al = [int(i) for i in rank[f] if alive[f, i] and (ft[i] is None or ft[i] > t) and rec['vis'][f, i]]
            if not al:
                al = [int(rank[f][0])]
            L = al[0]
            lp = rec['pos'][f, L].astype(np.float64)
            fut = rec['pos'][f:min(F, f + 18), L, 1]
            lp[1] = 0.45 * lp[1] + 0.55 * float(fut.max())
            grp = [i for i in al[:4] if abs(rec['prog'][f, i] - rec['prog'][f, L]) < 5.0 and
                   abs(rec['pos'][f, i, 1] - lp[1]) < 2.5]
            pts = rec['pos'][f, grp].astype(np.float64)
            pc = pts.mean(0) * 0.3 + lp * 0.7
            dense = sum(1 for i in al if abs(rec['prog'][f, i] - rec['prog'][f, L]) < 4.0) >= 4
            return L, lp, pc, pts + np.array([0.0, 1.0, 0.0]), dense

        def special_cam(kind, i, f0, t_ev, w_end):
            """fixed anchor for a special window; returns (anchor, fov) or None"""
            t0 = f0 / FPS
            p0 = rec['pos'][f0, i].astype(np.float64)
            if kind == 'final':
                fe = min(F - 1, int(w_end * FPS))
                path = rec['pos'][f0:fe + 1:3, i].astype(np.float64)
                for sd in (1.0, -1.0):
                    ok = True
                    for f in range(f0, fe + 1, 3):
                        q = rec['pos'][f, i].astype(np.float64)
                        c = q + np.array([-7.2 * sd, 1.1, -1.8])
                        tt = f / FPS
                        if occ.inside(c, 0.5, extra=dyn_boxes(course, tt)) or too_close(c, f, 2.6, skip=i) or \
                                occ.blocked(c, q + np.array([0, 1.0, 0]), extra=dyn_boxes(course, tt)):
                            ok = False
                            break
                    if ok:
                        return ('track', np.array([-7.2 * sd, 1.1, -1.8]), None), 50.0
                B = path[-1]
                cands = [B + np.array([0.9, 1.6, 6.5]), B + np.array([-0.9, 1.6, 6.5])]
                look = [path[0] + np.array([0, 1.0, 0]), path[len(path) // 2] + np.array([0, 1.0, 0]), B + np.array([0, 1.0, 0])]
                fov = 52.0
            elif kind == 'finish':
                zl, yf = course['z_line'], course['y_fin']
                cands = [np.array([1.8, yf + 3.6, zl + 10.6]), np.array([-1.8, yf + 3.6, zl + 10.6]),
                         np.array([2.6, yf + 4.6, zl + 12.0])]
                look = [np.array([0, yf + 1.0, zl - 1.0]), np.array([0, yf + 1.0, zl + 2.5])]
                fov = 52.0
            else:
                fe = min(F - 1, int(w_end * FPS) - 3)
                if kind == 'fall' and t_ev is not None:
                    fs = int(min(F - 1, t_ev * FPS))
                    p0 = rec['pos'][fs, i].astype(np.float64)
                    sp = [e for e in evs if e[1] == 'splash' and e[4] == i and e[0] >= t_ev - 1e-6]
                    p1 = np.asarray(sp[0][2], np.float64) if sp else rec['pos'][fe, i].astype(np.float64)
                else:
                    p1 = rec['pos'][min(F - 1, f0 + int(0.5 * FPS)), i].astype(np.float64)
                    p0 = p1.copy()
                mid = (p0 + p1) / 2
                look = [p0 + np.array([0, 1.0, 0]), mid + np.array([0, 0.6, 0]), p1 + np.array([0, 0.4, 0])]
                cen = (look[0] + look[2]) / 2
                drop = max(0.0, p0[1] - p1[1])
                HWc = course['HW']
                sgn = 1.0 if p0[0] > 0 else -1.0
                side_d = 4.6 + 0.3 * drop
                cands = [p0 + np.array([sgn * side_d, 1.6 + 0.15 * drop, -2.2]),
                         p0 + np.array([sgn * 1.4, 2.4 + 0.1 * drop, 6.0 + 0.3 * drop]),
                         p0 + np.array([sgn * 1.2, 3.4 + 0.1 * drop, -6.2 - 0.3 * drop]),
                         p0 + np.array([-sgn * side_d, 1.6 + 0.15 * drop, -2.2]),
                         p0 + np.array([0.8 * sgn, 7.0, -3.0])]
                if abs(p0[0]) < HWc - 1.5:
                    cands = [cands[1], cands[2], cands[0], cands[3], cands[4]]
                fov = 58.0
                for c in cands:
                    if c[1] < lava_y(t0) + 1.3 or occ.inside(c, 0.5, extra=dyn_boxes(course, t0)) or too_close(c, f0, 2.6, skip=i):
                        continue
                    if any(occ.blocked(c, q, extra=dyn_boxes(course, t0)) for q in look[:2]):
                        continue
                    cam = Camera(c, cen, fov)
                    r_, u_, f_ = cam.basis()
                    fy = 960.0 / math.tan(math.radians(fov) / 2)
                    okp = True
                    for q in look:
                        d = q - c
                        z = d @ f_
                        x, y = 540 + (d @ r_) * fy / max(z, 1e-3), 960 - (d @ u_) * fy / max(z, 1e-3)
                        if z < 1.0 or not (90 < x < 990 and 380 < y < 1500):
                            okp = False
                    if okp:
                        return ('static', c, cen), fov
                return None
            for c in cands:
                if c[1] < lava_y(t0) + 1.3 or occ.inside(c, 0.5, extra=dyn_boxes(course, t0)):
                    continue
                if kind != 'finish' and too_close(c, f0, 2.6, skip=i):
                    continue
                if occ.sees(c, look, extra=dyn_boxes(course, t0)):
                    return ('anchor', c, None), fov
            return None

        # ---------------- special windows (sim time): featured falls, lava catches, final slow-mo, finish
        windows = []

        def add_win(w0, w1, kind, i, t_ev):
            wc = special_cam(kind, i, int(min(F - 1, max(0, w0 * FPS))), t_ev, w1)
            if wc is None:
                return False
            windows.append((w0, w1, kind, i, t_ev, wc))
            return True
        if slow:
            add_win(slow[0], slow[1], 'final', winner, None)
        tw = ft[winner] if ft[winner] is not None else T
        t_fin_cam = (slow[1] if slow else tw - 0.3)
        add_win(t_fin_cam, T + 1, 'finish', winner, None)
        for (te, v, hv) in catches:
            add_win(te - 1.3, te + 0.9, 'victim', v, None)
        slow_start = slow[0] if slow else t_fin_cam
        cand = []
        for (t, k, p, x, i) in evs:
            if k not in ('fall', 'zap') or t > slow_start - 0.6 or t < 3.0:
                continue
            f = int(t * FPS)
            if f >= F:
                continue
            rk = list(rank[f]).index(i)
            if rk > 2 and abs(rec['prog'][f, i] - rec['prog'][f, rank[f][0]]) > 3.0:
                continue
            if k == 'fall':
                sp = [e for e in evs if e[1] == 'splash' and e[4] == i and e[0] >= t]
                t_end = (sp[0][0] if sp else t + 1.0) + 0.3
            else:
                t_end = t + 0.95
            cand.append((rk, t, k, i, t_end))
        featured = []
        for (rk, t, k, i, t_end) in sorted(cand):
            w0 = t - 0.45
            w1 = min(t_end + 0.35, slow_start - 0.05)
            if w1 < t_end - 0.15:
                continue
            if any(not (w1 + 2.5 < a or w0 > b + 2.5) for (a, b, kk, _, _, _) in windows if kk in ('fall', 'zap')):
                continue
            if any(not (w1 < a or w0 > b) for (a, b, _, _, _, _) in windows):
                continue
            if add_win(w0, w1, 'fall' if k == 'fall' else 'zap', i, t):
                featured.append((t, i, k))
        featured.sort()
        windows.sort()

        base = ['side', 'chase', 'top', 'side', 'front', 'chase', 'low', 'top', 'wide']
        off = int(rng.integers(0, 5))
        order = base[off:] + base[:off]
        side = 1.0 if rng.random() < 0.75 else -1.0
        st = {'shot': None, 'end': 0.0, 'anchor': None, 'bad': 0, 'side': side, 'cool': 0.0, 'win': None, 'last': None}
        k_shot = -1
        cp = ct = None
        shake = np.zeros(F)
        for f in range(F):
            t = f / FPS
            L, lp, pc, look_pts, dense = focus(f)
            w = next((wd for wd in windows if wd[0] <= t < wd[1]), None)
            if w is not None:
                kind, i = w[2], w[3]
                if st['win'] is not w:
                    st['win'] = w
                    st['wcam'] = w[5]
                    cp = None
                if st['wcam'] is not None:
                    (mode_, a1, a2), fov = st['wcam']
                    q = rec['pos'][f, i].astype(np.float64)
                    if mode_ == 'track':
                        anc = q + a1
                        look = q + np.array([0.0, 0.9, 0.6])
                        kk = 12.0
                    elif mode_ == 'static':
                        anc = a1
                        look = a2 * 0.75 + (q + np.array([0.0, 0.7, 0.0])) * 0.25
                        kk = 6.0
                    else:
                        anc = a1
                        if kind == 'finish':
                            wx = rec['pos'][f, i, 0]
                            anc = np.array([wx * 0.75, a1[1], a1[2]])
                            look = np.array([wx * 0.85, course['y_fin'] + 1.0, course['z_line'] + 1.0])
                        else:
                            look = q + np.array([0.0, 0.9, 0.0])
                        kk = 3.0 if kind == 'finish' else 10.0
                    if cp is None:
                        cp, ct = anc.copy(), look.copy()
                    else:
                        cp = anc.copy() if mode_ != 'track' else damp(cp, anc, 10.0, 1.0 / FPS)
                        ct = damp(ct, look, kk, 1.0 / FPS)
                    out_p[f], out_t[f], out_f[f] = cp, ct, fov
                    st['shot'] = 'special'
                    continue
            if st['shot'] == 'special':
                st['shot'], st['end'] = None, t
            req = None
            mk = mod_at(lp[2] + 2.0)['kind']
            if st['shot'] is None:
                req = SHOT_PREF.get(mk, ['chase']) + ['chase', 'side', 'top', 'wide']
            elif t >= st['end']:
                k_shot += 1
                pref = [s for s in SHOT_PREF.get(mk, []) if s != st['shot']]
                first = order[k_shot % len(order)]
                req = ([first] if first in pref or rng.random() < 0.35 else []) + pref + [x for x in ('chase', 'side', 'top', 'wide') if x != st['shot']]
            elif f % 5 == 0 and t >= st['cool'] and cp is not None:
                if not frame_ok(cp, ct, out_f[f - 1] if f else 56.0, look_pts, t, strict=False):
                    st['bad'] += 1
                    if st['bad'] >= 2:
                        req = [x for x in ('chase', 'side', 'top', 'wide') if x != st['shot']]
                else:
                    st['bad'] = 0
            cut = False
            if req:
                chosen = None
                seen = set()
                if dense:
                    req = [x for x in req if x not in ('side', 'low', 'front')] or ['chase', 'top']
                for cand in req:
                    for sd in (st['side'], -st['side']) if cand in ('side', 'low', 'wide') else (st['side'],):
                        key = (cand, sd)
                        if key in seen:
                            continue
                        seen.add(key)
                        anc = None
                        if cand == 'front':
                            za = lp[2] + 11.0
                            ma = mod_at(za)
                            if ma['kind'] in ('ladder', 'elevator', 'finish', 'final') or mod_at(lp[2] + 5)['kind'] in ('ladder', 'elevator'):
                                continue
                            anc = np.array([pc[0] * 0.5 + 1.0 * sd, max(ma['y0'], ma['y1']) + 2.3, za])
                        wv = want(cand, pc, lp, sd, anc)
                        if wv is None:
                            continue
                        if frame_ok(wv[0], wv[1], wv[2], look_pts, t):
                            chosen = (cand, anc, sd)
                            break
                    if chosen:
                        break
                if chosen is None:
                    for cand in ('wide', 'top', 'chase', 'side'):
                        for sd in (st['side'], -st['side']):
                            wv = want(cand, pc, lp, sd, None)
                            if frame_ok(wv[0], wv[1], wv[2], look_pts, t, strict=False):
                                chosen = (cand, None, sd)
                                break
                        if chosen:
                            break
                if chosen is None:
                    hi = want('wide', pc, lp, st['side'], None)
                    chosen = ('wide', None, st['side'])
                    st['cool'] = t + 0.5
                name, anc, sd = chosen
                st.update(shot=name, anchor=anc, side=sd, bad=0)
                st['end'] = t + (rng.uniform(2.2, 2.8) if name == 'wide' else rng.uniform(3.0, 4.4))
                cut = True
            wv = want(st['shot'], pc, lp, st['side'], st['anchor'])
            wpos, wtgt, fov, kp = wv
            if st['shot'] == 'front' and lp[2] > st['anchor'][2] - 3.5:
                st['end'] = min(st['end'], t)
            if cut or cp is None:
                cp, ct = wpos.copy(), wtgt.copy()
            else:
                cp = damp(cp, wpos, kp, 1.0 / FPS)
                ct = damp(ct, wtgt, 6.0, 1.0 / FPS)
            cp[1] = max(cp[1], lava_y(t) + 1.3)
            out_p[f], out_t[f], out_f[f] = cp, ct, fov
        # ---------------- automatic QA of the plan: frames where the leader is hidden or off-frame get re-shot
        def in_win(f):
            t = f / FPS
            return any(w[0] <= t < w[1] for w in windows)

        def bad_for(f, cp, ct, fov):
            t = f / FPS
            al = [i for i in rank[f] if alive[f, i] and rec['vis'][f, i] and (ft[i] is None or ft[i] > t)]
            if not al:
                return False
            q = rec['pos'][f, al[0]].astype(np.float64) + np.array([0.0, 1.0, 0.0])
            if occ.blocked(cp, q, extra=dyn_boxes(course, t)):
                return True
            cam = Camera(cp, ct, fov)
            r_, u_, f_ = cam.basis()
            fy = 960.0 / math.tan(math.radians(fov) / 2)
            d = q - cp
            z = d @ f_
            if z < 0.5:
                return True
            x, y = 540 + (d @ r_) * fy / z, 960 - (d @ u_) * fy / z
            return not (30 < x < 1050 and 170 < y < 1600)
        f = 0
        fixes = 0
        while f < F:
            if in_win(f) or not bad_for(f, out_p[f], out_t[f], float(out_f[f])):
                f += 1
                continue
            g = f
            while g < F and not in_win(g) and bad_for(g, out_p[g], out_t[g], float(out_f[g])):
                g += 1
            a0, a1 = max(0, f - 8), min(F, g + 8)
            while a0 > 0 and in_win(a0):
                a0 += 1
            while a1 > a0 and in_win(a1 - 1):
                a1 -= 1
            best = None
            for cand, sd in (('wide', 1.0), ('wide', -1.0), ('top', 1.0), ('top', -1.0), ('chase', 1.0)):
                P, Tg, Fv = [], [], []
                cpp = ctt = None
                nbad = 0
                for h in range(a0, a1):
                    _, lp_, pc_, _, _ = focus(h)
                    wv = want(cand, pc_, lp_, sd, None)
                    if cpp is None:
                        cpp, ctt = wv[0].copy(), wv[1].copy()
                    else:
                        cpp = damp(cpp, wv[0], wv[3], 1.0 / FPS)
                        ctt = damp(ctt, wv[1], 6.0, 1.0 / FPS)
                    cpp[1] = max(cpp[1], lava_y(h / FPS) + 1.3)
                    P.append(cpp.copy())
                    Tg.append(ctt.copy())
                    Fv.append(wv[2])
                    if h % 2 == 0 and (bad_for(h, cpp, ctt, wv[2]) or occ.inside(cpp, 0.4)):
                        nbad += 1
                if best is None or nbad < best[0]:
                    best = (nbad, P, Tg, Fv)
                if nbad == 0:
                    break
            if best is not None and best[0] < sum(1 for h in range(a0, a1, 2) if bad_for(h, out_p[h], out_t[h], float(out_f[h]))):
                out_p[a0:a1], out_t[a0:a1], out_f[a0:a1] = np.array(best[1]), np.array(best[2]), np.array(best[3])
                fixes += 1
            f = max(g, f + 1)
        self._cam_fixes = fixes
        # camera shake on big moments near the camera (landings of the final jump, splashes in close-ups, bounces)
        for (t, k, p, x, i) in evs:
            if k not in ('splash', 'boing', 'land', 'hit', 'thud'):
                continue
            f = int(t * FPS)
            if f >= F:
                continue
            d = float(np.linalg.norm(out_p[f] - p))
            amp = {'splash': 0.16, 'boing': 0.1, 'land': 0.07, 'hit': 0.14, 'thud': 0.1}[k] * max(0.0, 1 - d / 10.0)
            if k == 'land' and x != 'star' and not (slow and slow[0] <= t <= slow[1] + 0.4):
                amp *= 0.0
            for j in range(int(0.45 * FPS)):
                if f + j < F:
                    shake[f + j] = max(shake[f + j], amp * (1 - j / (0.45 * FPS)))
        return ({'pos': out_p.astype(np.float32), 'tgt': out_t.astype(np.float32), 'fov': out_f.astype(np.float32),
                 'shake': shake.astype(np.float32), 'windows': [(a, b, k, i) for (a, b, k, i, _, _) in windows]}, featured)

    # ------------------------------------------------------------------ sound + commentary
    def _sound_and_lines(self, course, rec, rank, alive, T, evs, runners, players, winner, finishers, seg, cams, featured,
                         catches, rising):
        tr = self.tr
        nm = lambda i: players[i]['name']
        V = lambda s: self._v_of_s(seg, s)
        ev, lines = [], []
        n = len(players)
        F = rec['pos'].shape[0]
        duration = seg[-1][1]

        def cam_rel(t, p):
            f = int(min(F - 1, max(0, t * FPS)))
            cp, ct = cams['pos'][f].astype(np.float64), cams['tgt'][f].astype(np.float64)
            fw = normalize(ct - cp)
            rt = normalize(np.cross(fw, np.array([0.0, 1.0, 0.0])))
            d = np.asarray(p, np.float64) - cp
            dist = float(np.linalg.norm(d))
            z = float(d @ fw)
            pan = float(np.clip((d @ rt) / max(1.0, abs(z)) * 1.6, -0.8, 0.8))
            return dist, pan, z > 0.5

        for k in range(3):
            ev.append(sfx(0.05 + k, 'countdown_beep', gain_db=-5))
        ev.append(sfx(INTRO, 'go_horn', gain_db=-4))
        ev.append(sfx(0.0, 'fire', gain_db=-22, duration=round(duration, 2)))
        if rising:
            ev.append(sfx(INTRO, 'rumble', gain_db=-15, duration=round(duration - INTRO - PODIUM + 0.5, 2)))
        # footsteps of the runners the camera follows (0.5 s chunks, rate from the gait)
        for f in range(0, F - 15, 15):
            t = f / FPS
            L = int(rank[f][0])
            if rec['state'][f, L] != ST_RUN:
                continue
            p0, p1 = rec['pos'][f, L], rec['pos'][min(F - 1, f + 15), L]
            v = float(np.linalg.norm((p1 - p0)[[0, 2]])) * 2.0
            if v < 0.8:
                continue
            dist, pan, vis_ = cam_rel(t, p0)
            rate = 2.0 * PZ.run_freq(v)
            ev.append(sfx(V(t), 'footsteps', gain_db=-13 - min(8.0, dist * 0.5), pan=pan, duration=0.5, rate=round(rate, 1)))
        ev.append(sfx(INTRO + 0.05, 'footsteps', gain_db=-10, duration=1.6, rate=9.0))
        last = {}

        def thr(key, t, gap):
            if t - last.get(key, -9) < gap:
                return False
            last[key] = t
            return True
        cp_said = set()
        for (t, k, p, x, i) in evs:
            if t > T:
                continue
            dist, pan, front = cam_rel(t, p)
            near = front and dist < 16.0
            g = -min(14.0, dist * 0.6)
            vt = V(t)
            if k == 'jump' and near and thr('jump', t, 0.09):
                ev.append(sfx(vt, 'jump', gain_db=-9 + g, pan=pan, pitch=0.9 + 0.25 * ((i * 37 + int(t * 10)) % 10) / 10))
            elif k == 'land' and near and thr('land', t, 0.09):
                ev.append(sfx(vt, 'land', gain_db=-8 + g, pan=pan))
            elif k == 'boing' and (near or dist < 24) and thr('boing', t, 0.12):
                ev.append(sfx(vt, 'boing', gain_db=-4 + g, pan=pan, pitch=0.9 + 0.2 * (i % 3) / 2))
            elif k == 'splash':
                ev.append(sfx(vt, 'splash', gain_db=-5 + max(-12.0, g), pan=pan))
                ev.append(sfx(vt + 0.06, 'sizzle', gain_db=-8 + max(-12.0, g), pan=pan))
            elif k == 'respawn' and (near or rank_of(rank, t, i) < 4):
                ev.append(sfx(vt, 'pop', gain_db=-8 + g * 0.5, pan=pan))
                ev.append(sfx(vt + 0.03, 'magic', gain_db=-11 + g * 0.5, pan=pan))
            elif k == 'checkpoint' and x not in cp_said:
                cp_said.add(x)
                ev.append(sfx(vt, 'ding', gain_db=-5))
                ev.append(sfx(vt + 0.05, 'powerup', gain_db=-13))
            elif k == 'zap':
                ev.append(sfx(vt, 'zap', gain_db=-4 + g * 0.5, pan=pan))
                ev.append(sfx(vt + 0.1, 'sizzle', gain_db=-10 + g * 0.5, pan=pan))
            elif k == 'poof':
                ev.append(sfx(vt, 'pop', gain_db=-6 + g * 0.5, pan=pan, pitch=0.7))
            elif k == 'hit':
                ev.append(sfx(vt, 'punch', gain_db=-3 + g * 0.5, pan=pan))
                ev.append(sfx(vt + 0.02, 'whoosh', gain_db=-8, pan=pan))
            elif k in ('slip', 'trip') and near:
                ev.append(sfx(vt, 'slide', gain_db=-8 + g, pan=pan))
            elif k == 'thud':
                ev.append(sfx(vt, 'thud', gain_db=-4 + g * 0.5, pan=pan))
            elif k == 'risky' and near:
                ev.append(sfx(vt, 'whoosh', gain_db=-8 + g, pan=pan))
            elif k == 'finish':
                if i == winner:
                    ev.append(sfx(vt, 'cheer', gain_db=-4))
                    ev.append(sfx(vt + 0.05, 'victory', gain_db=-6))
                else:
                    ev.append(sfx(vt, 'coin', gain_db=-9, pan=pan))
            elif k == 'caught':
                ev.append(sfx(vt, 'sizzle', gain_db=-4))
                ev.append(sfx(vt + 0.4, 'elimination', gain_db=-5))
            elif k == 'fall' and rank_of(rank, t, i) < 3:
                ev.append(sfx(vt + 0.1, 'crowd_aah', gain_db=-11))
        # spinner whooshes near the camera
        for m in course['mods']:
            if m['kind'] != 'spinner':
                continue
            for f in range(0, F, 3):
                t = f / FPS
                c = cams['pos'][f].astype(np.float64)
                if abs(c[2] - m['pz']) > 9 or abs(c[1] - m['y0']) > 9:
                    continue
                th = spin_angle(m, t)
                if int(th / math.pi) != int(spin_angle(m, t + 0.1) / math.pi) and thr('spin', t, 0.5):
                    ev.append(sfx(V(t), 'whoosh', gain_db=-12, pan=float(np.clip((m['px'] - c[0]) * 0.1, -0.5, 0.5))))
        # ---------------- commentary
        cnt = n
        if rising:
            lines.append((0.2, tr('The lava is rising! Who survives?', 'Лава поднимается! Кто выживет?',
                                  'Лава көтерілуде! Кім аман қалады?'), 3))
        else:
            lines.append((0.2, tr('%d runners. One finish line!' % cnt, '%d бегунов. Финиш один!' % cnt,
                                  '%d жүгіруші. Мәре біреу!' % cnt), 3))
        lines.append((INTRO + 0.1, tr('Go go go!', 'Старт! Погнали!', 'Старт! Алға!'), 3))
        wr = runners[winner]
        t_final = wr.final_jump[0] if wr.final_jump else T
        # leader reaching a new module type -> hype line
        lead_z = np.array([rec['pos'][f, rank[f][0], 2] for f in range(F)])
        said = set()
        for m in course['mods']:
            k = m['kind']
            if k not in FEATURE_LINES or k in said:
                continue
            f = int(np.searchsorted(lead_z, m['z0'] - 1.5))
            tt = f / FPS
            if 2 * FPS < f < F - 4 * FPS and tt < t_final - 2.5 and all(abs(tt - ft_) > 2.5 for (ft_, _, _) in featured):
                said.add(k)
                lines.append((V(tt), tr(*FEATURE_LINES[k]), 1))
        last_leader, last_t = int(rank[0][0]), -10.0
        led_before = set()
        feat_t = [t for (t, i, k) in featured]
        slow_s = seg[2][2] if len(seg) > 2 and seg[2][4] == 'slow' else T
        for f in range(0, F, 3):
            t = f / FPS
            ld = int(rank[f][0])
            if ld != last_leader:
                stable = all(int(rank[min(F - 1, f + j)][0]) == ld for j in range(0, 66, 3))
                quiet = all(abs(t - ft_) > 2.2 for ft_ in feat_t) and t < slow_s - 2.0
                if stable and quiet and f > FPS * 2.5 and t - last_t > 2.8 and (runners[winner].finish_t or T) - t > 1.5:
                    if ld in led_before:
                        txt = tr('%s is back in front!' % nm(ld), '%s снова впереди!' % nm(ld), '%s қайтадан алда!' % nm(ld))
                    else:
                        txt = tr('%s takes the lead!' % nm(ld), 'Лидер — %s!' % nm(ld), '%s алға шықты!' % nm(ld))
                    lines.append((V(t), txt, 2))
                    last_t = t
                if stable:
                    led_before.add(last_leader)
                    last_leader = ld
        wr = runners[winner]
        t_final = wr.final_jump[0] if wr.final_jump else T
        for (t, i, k) in featured:
            if k == 'fall':
                lines.append((V(t + 0.25), tr('Ouch! %s is in the lava!' % nm(i), 'Ой! %s в лаве!' % nm(i),
                                              'Ой! %s лаваға құлады!' % nm(i)), 3 if t > t_final - 4.0 else 2))
            else:
                lines.append((V(t + 0.1), tr('Zapped by the red block!', 'Красный блок жжётся!', 'Қызыл блок күйдірді!'), 2))
        if not rising:
            feat_i = set(i for (t, i, k) in featured)
            back_said = 0
            for (t, k, p, x, i) in evs:
                if k == 'respawn' and i in feat_i and back_said < 2 and t < t_final - 2.5:
                    lines.append((V(t + 0.1), tr('%s is back!' % nm(i), '%s снова в игре!' % nm(i), '%s қайта оралды!' % nm(i)), 1))
                    back_said += 1
        cps_done = set()
        for (t, k, p, x, i) in evs:
            if k == 'checkpoint' and x not in cps_done and t > 2.0:
                cps_done.add(x)
                lines.append((V(t), tr('Checkpoint %d!' % x, 'Чекпоинт %d!' % x, '%d-бақылау нүктесі!' % x), 2 if x == 1 else 1))
        closes = [(t, i, x) for (t, k, p, x, i) in evs if k == 'close' and t < T - 2 and rank_of(rank, t, i) < 3]
        lastc = -9
        for (t, i, x) in closes:
            if t - lastc > 5.0:
                lines.append((V(t), tr('So close!', 'На волоске!', 'Қыл үстінде!'), 2))
                lastc = t
        wr = runners[winner]
        if wr.final_jump:
            tj = wr.final_jump[0]
            lines.append((V(tj) - 0.35, tr('Final jump!', 'Финальный прыжок!', 'Соңғы секіріс!'), 3))
            ev.append(sfx(V(tj) - 2.0, 'drumroll', gain_db=-11, duration=2.0))
        for (v0, v1, s0, s1, mode) in seg:
            if mode == 'slow':
                ev.append(sfx(v0, 'whoosh', gain_db=-7))
                ev.append(sfx(v0 + 0.2, 'heartbeat', gain_db=-9, duration=round(v1 - v0 - 0.3, 2), bpm=70))
            if mode == 'podium':
                ev.append(sfx(v0 + 0.15, 'fanfare', gain_db=-7))
                ev.append(sfx(v0 + 0.3, 'cheer', gain_db=-10))
                top = finishers[:3] if len(finishers) >= 3 else [int(i) for i in rank[-1][:3]]
                a = tuple(nm(i) for i in top)
                lines.append((v0 + 0.5, tr('Top three: %s, %s, %s!' % a, 'Тройка лидеров: %s, %s, %s!' % a,
                                           'Үздік үштік: %s, %s, %s!' % a), 2))
        if wr.finish_t is not None:
            lines.append((V(wr.finish_t) + 0.1, tr('%s WINS!' % nm(winner), 'Победитель — %s!' % nm(winner), '%s жеңді!' % nm(winner)), 3))
        if rising:
            left = n
            for (te, v, hv) in sorted(catches):
                left -= 1
                lines.append((V(te) - 1.2, tr('The lava is coming!', 'Лава догоняет!', 'Лава қуып жетті!'), 1))
                lines.append((V(te + 0.3), tr('%s is OUT!' % nm(v), 'Вылет: %s!' % nm(v), '%s ойыннан шықты!' % nm(v)), 3))
            natural = sorted([(r.out_t, r.i) for r in runners if r.out and r.i not in [c[1] for c in catches]])
            for (to, i) in natural:
                if to < T:
                    lines.append((V(to), tr('%s is OUT!' % nm(i), 'Вылет: %s!' % nm(i), '%s ойыннан шықты!' % nm(i)), 3))
            outs = sorted([r.out_t for r in runners if r.out and r.out_t is not None])
            if len(outs) >= n - 3:
                t3 = outs[n - 4]
                if t3 < (runners[winner].finish_t or T) - 2.5:
                    lines.append((V(t3) + 1.6, tr('Only 3 left!', 'Осталось трое!', 'Үшеуі ғана қалды!'), 2))
        else:
            mid = int(F * 0.45)
            lastp = [i for i in rank[mid] if alive[mid, i]][-1]
            lines.append((V(mid / FPS), tr('%s is in last place!' % nm(lastp), 'Последнее место — %s!' % nm(lastp),
                                           '%s соңғы орында!' % nm(lastp)), 1))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    # ================================================================== texts
    def title_text(self):
        n = len(self.sim['players']) if self.sim else int(self.cfg.get('count', 10))
        mode = self.cfg.get('participant_mode')
        if self.cfg.get('title'):
            return (self.cfg['title'], None)
        if self.cfg.get('rising'):
            return (self.tr('THE LAVA IS RISING!', 'ЛАВА ПОДНИМАЕТСЯ!', 'ЛАВА КӨТЕРІЛУДЕ!'),
                    self.tr('Who survives?', 'Кто выживет?', 'Кім аман қалады?'))
        if mode == 'names':
            return (self.tr('WHO FINISHES FIRST?', 'КТО ПЕРВЫМ ДО ФИНИША?', 'МӘРЕГЕ КІМ БІРІНШІ?'),
                    self.tr('Names from your comments', 'Имена из ваших комментариев', 'Пікірлеріңіздегі есімдер'))
        if mode == 'colors':
            return (self.tr('WHICH COLOR WINS?', 'КАКОЙ ЦВЕТ ПОБЕДИТ?', 'ҚАЙ ТҮС ЖЕҢЕДІ?'),
                    self.tr('Parkour over lava', 'Паркур над лавой', 'Лава үстіндегі паркур'))
        return (self.tr('WHICH COUNTRY FINISHES FIRST?', 'КАКАЯ СТРАНА ФИНИШИРУЕТ ПЕРВОЙ?', 'ҚАЙ ЕЛ БІРІНШІ ЖЕТЕДІ?'),
                self.tr('%d countries · 1 winner' % n, '%d стран · 1 победитель' % n, '%d ел · 1 жеңімпаз' % n))

    def cta_text(self):
        if self.cfg.get('cta'):
            return self.cfg['cta']
        if self.cfg.get('participant_mode') == 'names':
            return self.tr('Comment your name to join the next run!', 'Напиши своё имя — попадёшь в следующий забег!',
                           'Есіміңді жаз — келесі жарысқа қосыласың!')
        if self.cfg.get('participant_mode') == 'colors':
            return self.tr('Which color is next? Comment!', 'Какой цвет следующий? Пиши в комментариях!',
                           'Келесі қай түс? Пікірге жаз!')
        return self.tr('Comment your country for the next run!', 'Напиши свою страну для следующего забега!',
                       'Келесі жарысқа еліңді жаз!')

    # ================================================================== render setup
    def setup(self):
        sim = self.sim
        c = sim['course']
        self.c = c
        rng = np.random.default_rng(int(self.cfg.get('seed', 1)) + 99)
        self.style = ['sunset', 'night', 'dusk'][int(rng.integers(0, 3))]
        sky = STYLE_SKY[self.style]
        self.sky = sky
        if self.style == 'night':
            self.light = Light(direction=(-0.35, 0.85, 0.3), color=(225, 225, 255), ambient=0.5, sky=(120, 130, 220),
                               ground=(255, 120, 60), rim=0.45, rim_color=(255, 140, 80), strength=0.55)
        else:
            self.light = Light(direction=(-0.45, 0.8, 0.35), color=(255, 236, 215), ambient=0.55, sky=(200, 190, 255),
                               ground=(255, 130, 70), rim=0.38, rim_color=(255, 160, 90), strength=0.68)
        L = self.light
        amb = L.ambient * (L.sky * 0.6 + 0.4)
        dif = max(0.0, L.dir[1]) * L.strength
        mul = np.maximum(0.2, amb + L.color * dif)
        from nbs3d import textures
        tex = textures.make('lava', seed=int(self.cfg.get('seed', 1)) % 5 + 3).astype(np.float32)
        tex = tex * np.array([1.08, 1.0, 0.95], np.float32)
        self.lava_tex = np.clip(tex / mul[None, None, :].astype(np.float32), 0, 255).astype(np.uint8)
        self.fog_col = {'sunset': (230, 120, 90), 'night': (70, 40, 80), 'dusk': (170, 70, 60)}[self.style]
        HW = c['HW']
        pal = c['pal']
        pad_top = (238, 242, 250) if self.style != 'night' else (200, 210, 240)
        pad_side = (120, 130, 170)
        cp_top = (170, 245, 190)
        self.mod_objs = []
        self.mod_meta = []
        for mi, m in enumerate(c['mods']):
            parts, groups = [], []
            col = m.get('col') or (120, 200, 255)
            band = tuple(int(min(255, x * 0.4 + 155)) for x in col)
            for k, b in enumerate(m['boxes']):
                mesh = self._box_mesh(b, m, col, band, pad_top, pad_side, cp_top)
                if mesh is None:
                    continue
                parts.append(mesh)
                groups.append(np.full(len(mesh.F), k % 15 + 1, np.int32))
            dec = self._decals(m, mi, col)
            for d in dec:
                parts.append(d)
                groups.append(np.full(len(d.F), 0, np.int32))
            if parts:
                mm = merge(parts)
                self.mod_objs.append(Obj(mm, groups=np.concatenate(groups), outline=True, shadow=False))
                self.mod_meta.append((mi, min(b[1] for b in m['boxes']) if m['boxes'] else m['y0'] - 1,
                                      max(b[4] for b in m['boxes']) if m['boxes'] else m['y0']))
            else:
                self.mod_objs.append(None)
                self.mod_meta.append((mi, 0, 0))
        # pillars + arches
        piece = []
        for b in c['pillars']:
            piece.append(slab(b[0], b[1], b[2], b[3], b[4], b[5], (70, 60, 90), (70, 60, 90), (255, 130, 60), cell=1.2, band_h=0.12))
        self.pillars = Obj(merge(piece), outline=True, shadow=False) if piece else None
        self.arches = []
        for a in c['arches']:
            parts = []
            for b in a['boxes']:
                if b[6] == 'post':
                    parts.append(slab(b[0], b[1], b[2], b[3], b[4], b[5], (60, 60, 80), (60, 60, 80), (255, 210, 80), cell=1.0))
                elif b[6] == 'arch_finish':
                    m_ = slab(b[0], b[1], b[2], b[3], b[4], b[5], (250, 250, 250), (250, 250, 250), None, cell=0.45)
                    parts.append(checker_paint(m_, (250, 250, 250), (30, 30, 36), 0.45))
                else:
                    parts.append(slab(b[0], b[1], b[2], b[3], b[4], b[5], pal[0], pal[0], _bright(pal[0]), cell=0.7))
            self.arches.append(Obj(merge(parts), outline=True, shadow=False))
        # moving parts
        self.dyn = {}
        for mi, m in enumerate(c['mods']):
            k = m['kind']
            col = m.get('col') or (120, 200, 255)
            if k == 'ferry':
                self.dyn[mi] = slab(-HW, -0.4, -m['FD'] / 2, HW, 0.0, m['FD'] / 2, col, _dark(col), _bright(col), cell=0.75)
            elif k == 'elevator':
                self.dyn[mi] = slab(-HW, -0.4, 0.0, HW, 0.0, m['LD'], col, _dark(col), _bright(col), cell=0.75)
            elif k == 'spinner':
                R = m['R']
                segs = []
                ns = 12
                for j in range(ns):
                    z0 = -R + 2 * R * j / ns
                    z1 = -R + 2 * R * (j + 1) / ns
                    cc = (250, 60, 70) if j % 2 == 0 else (250, 245, 240)
                    segs.append(box(0.22, 0.22, z1 - z0, cc, center=(0, 0, (z0 + z1) / 2)))
                bar = merge(segs)
                hub = cylinder(0.24, 0.3, 12, (60, 60, 80), base_y=-0.15)
                self.dyn[mi] = (bar, hub, merge([cylinder(0.12, m['bar_y'] + 0.1, 10, (70, 70, 90), base_y=0.0),
                                                 cylinder(0.34, 0.08, 14, (255, 210, 70), base_y=0.0).emissive()]))
            elif k == 'tiles':
                w = LW - 0.1
                L_ = m['tl'] - 0.07
                self.dyn[mi] = (slab(-w / 2, -0.22, -L_ / 2, w / 2, 0.0, L_ / 2, col, _dark(col), _bright(col), cell=0.6),
                                slab(-w / 2, -0.22, -L_ / 2, w / 2, 0.0, L_ / 2, (255, 255, 255), (255, 240, 200), (255, 255, 255), cell=0.6, top_em=True))
            elif k == 'drop':
                w = LW - 0.1
                SL = m['SL']
                warm = (255, 150, 60)
                self.dyn[mi] = (slab(-w / 2, -0.35, -SL / 2, w / 2, 0.0, SL / 2, col, _dark(col), _bright(col), cell=0.6),
                                slab(-w / 2, -0.35, -SL / 2, w / 2, 0.0, SL / 2, warm, _dark(warm), (255, 230, 120), cell=0.6, top_em=False))
            elif k in ('trampoline', 'final') and (k == 'trampoline' or m.get('tramp')):
                pad = merge([cylinder(0.36, 0.1, 14, (40, 40, 52), base_y=-0.1),
                             cylinder(0.31, 0.03, 14, (255, 80, 190), base_y=0.0).emissive()])
                self.dyn[mi] = pad
            elif k == 'conveyor':
                w = HW - 0.15
                ch = []
                for sx in (-1, 1):
                    V = np.array([[sx * w, 0, 0.0], [sx * w, 0, 0.32], [0, 0, -0.32 + 0.32], [0, 0, -0.32]], np.float64)
                for sx in (-1, 1):
                    xs = np.linspace(0, sx * w, 5)
                    for j in range(4):
                        xa, xb = xs[j], xs[j + 1]
                        za, zb = -abs(xa) * 0.18, -abs(xb) * 0.18
                        quad = Mesh(np.array([[xa, 0, za], [xb, 0, zb], [xb, 0, zb + 0.3], [xa, 0, za + 0.3]]),
                                    [[0, 2, 1], [0, 3, 2]] if sx > 0 else [[0, 1, 2], [0, 2, 3]], (255, 215, 60))
                        ch.append(quad)
                self.dyn[mi] = merge(ch).emissive().decal(-0.03)
        # checkpoint flags (off / on)
        self.flag_pole = merge([cylinder(0.05, 2.7, 6, (230, 230, 235), base_y=0.0), icosphere(0.09, 1, (255, 220, 80)).moved(0, 2.75, 0)])
        tri = Mesh(np.array([[0, 2.6, 0], [0, 1.9, 0], [0.0, 2.25, 0.9]], np.float64), [[0, 1, 2]], (200, 200, 210))
        self.flag_off = tri.double_sided()
        self.flag_on = tri.colored((70, 255, 120)).emissive().double_sided()
        self.start_bar = slab(-HW, 0.75, -0.12, HW, 0.95, 0.12, (255, 205, 60), (255, 205, 60), (255, 255, 200), cell=0.8)
        # podium, trophy, confetti
        self.pod_c = np.array([0.0, c['y_fin'], c['mods'][-1]['pod_z']])
        self.podium = Obj(props3d.podium().rotated(math.pi), pos=self.pod_c, outline=True, shadow=False)
        self.trophy = props3d.trophy(0.7)
        conf = ((255, 200, 60), (255, 70, 150), (60, 220, 255), (120, 255, 120), (255, 255, 255))
        self.confetti = [Burst(0.1, self.pod_c + np.array([0, 6.0, 0]), n=140, speed=6.5, spread=1.4, up=0.9, life=5.0, seed=3,
                               floor_y=c['y_fin'], colors=conf, size=0.2, kind='confetti', drag=0.9),
                         Burst(1.5, self.pod_c + np.array([0, 6.5, 0]), n=100, speed=5.5, spread=1.4, up=0.9, life=4.0, seed=4,
                               floor_y=c['y_fin'], colors=conf, size=0.2, kind='confetti', drag=0.9)]
        tw = sim['finish_t'][sim['winner']]
        zl = c['z_line']
        self.fin_conf = [] if tw is None else [
            Burst(tw, np.array([sx * (HW + 0.9), c['y_fin'] + 4.6, zl]), n=70, speed=6.0, spread=1.2, up=0.85, life=3.2,
                  seed=11 + k, floor_y=c['y_fin'], colors=conf, size=0.18, kind='confetti', drag=0.9) for k, sx in enumerate((-1, 1))]
        # volcano mountains far away
        deco = []
        lo_z, hi_z = -30.0, c['mods'][-1]['z1'] + 40
        for k in range(10):
            sx = -1 if k % 2 == 0 else 1
            zz = lo_z + (hi_z - lo_z) * (k / 9.0) + rng.uniform(-6, 6)
            xx = sx * rng.uniform(95, 135)
            m_ = props3d.mountain(rng.uniform(30, 44), rng.uniform(42, 60), color=(70, 48, 56), snow=(255, 120, 50), seed=k)
            m_.E[:] = np.all(m_.C > np.array([0.9, 0.4, 0.15]), axis=1)
            deco.append(Obj(m_, pos=(xx, -6.0, zz), outline=False, shadow=False))
        self.deco = deco
        # characters
        from nbs3d import assets
        self.chars = []
        for i, p in enumerate(sim['players']):
            kw = {}
            if p.get('flag'):
                try:
                    kw['pattern_img'] = assets.flag_rect(p['flag'])
                except Exception:
                    pass
            hat = None
            if self.cfg.get('participant_mode') == 'names':
                hat = (['cap', 'party', 'cap', 'helmet', None][i % 5], tuple(int(x * 0.8) for x in p['color']))
                if hat[0] is None:
                    hat = None
            self.chars.append([Character('stick', color=p['color'], lod=0, hat=hat, **kw),
                               Character('stick', color=p['color'], lod=1, hat=hat, **kw)])
        w = sim['winner']
        pw = sim['players'][w]
        kw = {}
        if pw.get('flag'):
            try:
                kw['pattern_img'] = assets.flag_rect(pw['flag'])
            except Exception:
                pass
        self.win_char = Character('stick', color=pw['color'], lod=0, hat='crown', **kw)
        self._mode, self._st, self._lt = 'intro', 0.0, 0.0
        self._clip_cache = {}

    def _box_mesh(self, b, m, col, band, pad_top, pad_side, cp_top):
        x0, y0, z0, x1, y1, z1, sty = b
        if sty in ('pad', 'start'):
            return slab(x0, y0, z0, x1, y1, z1, pad_top, pad_side, (120, 220, 255) if sty == 'pad' else (255, 215, 90), cell=0.8)
        if sty == 'cp':
            return slab(x0, y0, z0, x1, y1, z1, cp_top, (80, 150, 110), (90, 255, 140), cell=0.8)
        if sty == 'finish':
            return slab(x0, y0, z0, x1, y1, z1, (255, 236, 170), (150, 120, 70), (255, 215, 80), cell=0.85)
        if sty == 'kill':
            return slab(x0, y0, z0, x1, y1, z1, (255, 50, 60), (220, 30, 40), (255, 160, 160), cell=0.5, checker=0.85, top_em=True)
        if sty == 'belt':
            return slab(x0, y0, z0, x1, y1, z1, (60, 62, 76), (50, 52, 64), (255, 200, 70), cell=0.7, checker=0.8)
        if sty == 'rail':
            return slab(x0, y0, z0, x1, y1, z1, (200, 205, 220), (170, 175, 190), None, cell=1.0)
        if sty == 'tbase':
            return slab(x0, y0, z0, x1, y1, z1, (60, 60, 76), (60, 60, 76), None, cell=0.5)
        if sty == 'wall':
            return slab(x0, y0, z0, x1, y1, z1, col, _dark(col), band, cell=0.75)
        if sty in ('stone', 'ledge'):
            return slab(x0, y0, z0, x1, y1, z1, col, _dark(col), band, cell=0.6, band_h=0.07)
        if sty == 'beam':
            return slab(x0, y0, z0, x1, y1, z1, col, _dark(col), band, cell=0.6, band_h=0.06)
        return slab(x0, y0, z0, x1, y1, z1, col, _dark(col), band, cell=0.8)

    def _decals(self, m, mi, col):
        c = self.c
        HW = c['HW']
        out = []
        k = m['kind']
        if k == 'ladder':
            zw, H, y = m['zw'], m['H'], m['y0']
            for lx in c['lanes']:
                parts = []
                for sx in (-1, 1):
                    parts.append(box(0.06, H + 0.2, 0.07, (255, 220, 60), center=(lx + sx * 0.24, y + (H + 0.2) / 2 + 0.05, zw - 0.045)))
                yy = y + 0.3
                while yy < y + H - 0.1:
                    parts.append(box(0.46, 0.055, 0.06, (255, 235, 140), center=(lx, yy, zw - 0.04)))
                    yy += 0.34
                out.append(merge(parts).decal(-0.04))
        if m.get('cp'):
            zc = (m['z0'] + m['z1']) / 2
            out.append(slab(-HW + 0.05, m['y0'], zc - 0.32, HW - 0.05, m['y0'] + 0.02, zc + 0.32, (90, 255, 150), (90, 255, 150),
                            None, cell=0.8, checker=0.85, top_em=True).decal(-0.02))
        if k == 'start':
            out.append(slab(-HW + 0.05, m['y0'], -0.12, HW - 0.05, m['y0'] + 0.02, 0.12, (255, 255, 255), (255, 255, 255), None,
                            cell=0.8, checker=1.0, top_em=True).decal(-0.02))
        if k == 'finish':
            zl = m['zl']
            s_ = slab(-HW - 0.55, m['y0'], zl - 0.4, HW + 0.55, m['y0'] + 0.02, zl + 0.4, (255, 255, 255), (255, 255, 255), None, cell=0.4)
            out.append(checker_paint(s_, (250, 250, 250), (25, 25, 30), 0.4).decal(-0.02))
        if k == 'conveyor':
            for zz in (m['zb0'], m['z1']):
                out.append(cylinder(0.24, 2 * HW + 0.2, 10, (90, 92, 110)).transformed(R=rot_z(math.pi / 2)).moved(0, m['y0'] - 0.24, zz))
        return out

    # ================================================================== frames
    def _map(self, t):
        for (v0, v1, s0, s1, mode) in self.sim['seg']:
            if t < v1 or mode == 'podium':
                if mode in ('intro', 'podium'):
                    return mode, s0, max(0.0, t - v0)
                k = (t - v0) / max(1e-6, v1 - v0)
                return mode, s0 + (s1 - s0) * k, t - v0
        return 'podium', self.sim['T'], 0.0

    def lava_y(self, st):
        lv = self.sim.get('lava')
        if not lv:
            return 0.0
        return float(np.interp(st, lv[0], lv[1]))

    def frame(self, t):
        sim = self.sim
        c = self.c
        mode, st, lt = self._map(t)
        self._mode, self._st, self._lt = mode, st, lt
        ly = self.lava_y(st)
        sc = Scene(sky=self.sky, ground=Ground(texture=self.lava_tex, tile=9.0, y=ly, scroll=(0.07 * t, 0.2 * t)),
                   fog=Fog(40, 150, color=self.fog_col), light=self.light, outline_px=2.2, bloom=0.32, vignette=0.3,
                   shadow_strength=0.42)
        self._add_course(sc, st, ly)
        sc.add(self.deco)
        if mode == 'podium':
            cam = self._podium(sc, lt)
            self._cam = cam
            return sc, cam
        rec = sim['rec']
        fidx = min(rec['pos'].shape[0] - 1, int(st * FPS + 1e-6))
        self._fidx = fidx
        if mode == 'intro':
            cam = self._intro_cam(lt)
        else:
            cams = sim['cams']
            cp = interp_frames(cams['pos'], st, FPS).astype(np.float64)
            ct = interp_frames(cams['tgt'], st, FPS).astype(np.float64)
            fov = float(cams['fov'][fidx])
            sh = float(cams['shake'][fidx])
            if sh > 0:
                cp = cp + np.array([math.sin(t * 61.0), math.sin(t * 47.0 + 1.0) * 0.7, math.cos(t * 53.0)]) * sh
            cam = Camera(pos=cp, target=ct, fov=fov)
        self._cam = cam
        self._add_runners(sc, st, mode, lt, cam)
        self._add_fx(sc, st, ly, cam)
        return sc, cam

    def _intro_cam(self, lt):
        c = self.c
        y = c['Y0']
        a = _ease(lt / INTRO)
        p0 = np.array([5.5, y + 6.8, 10.5])
        p1 = np.array([3.4, y + 2.3, 5.4])
        t0 = np.array([0.0, y + 0.6, -1.0])
        t1 = np.array([-0.4, y + 1.05, -0.9])
        return Camera(pos=p0 + (p1 - p0) * a, target=t0 + (t1 - t0) * a, fov=54.0)

    def _add_course(self, sc, st, ly):
        c = self.c
        rising = self.sim['rising']
        for (mi, lo, hi), o in zip(self.mod_meta, self.mod_objs):
            if o is None:
                continue
            if rising and lo < ly:
                if hi < ly + 0.02:
                    continue
                key = (mi, round(ly, 2))
                mesh = self._clip_cache.get(key)
                if mesh is None:
                    m = c['mods'][mi]
                    col = m.get('col') or (120, 200, 255)
                    band = tuple(int(min(255, x * 0.4 + 155)) for x in col)
                    parts = []
                    for b in m['boxes']:
                        if b[4] <= ly + 0.02:
                            continue
                        bb = (b[0], max(b[1], ly), b[2], b[3], b[4], b[5], b[6])
                        mm = self._box_mesh(bb, m, col, band, (238, 242, 250), (120, 130, 170), (170, 245, 190))
                        if mm is not None:
                            parts.append(mm)
                    mesh = merge(parts) if parts else None
                    if len(self._clip_cache) > 8:
                        self._clip_cache.clear()
                    self._clip_cache[key] = mesh
                if mesh is not None:
                    sc.add(Obj(mesh, outline=True, shadow=False))
                continue
            sc.add(o)
        if self.pillars is not None:
            sc.add(self.pillars)
        sc.add(self.arches)
        HW = c['HW']
        vis = self.sim['vis']
        for mi, m in enumerate(c['mods']):
            k = m['kind']
            if mi not in self.dyn and not m.get('cp') and k != 'start':
                continue
            if rising and max(m['y0'], m['y1']) + 0.5 < ly:
                continue
            if k == 'ferry':
                sc.add(Obj(self.dyn[mi], pos=(0, m['y0'], ferry_z(m, st)), outline=True, shadow=False))
            elif k == 'elevator':
                sc.add(Obj(self.dyn[mi], pos=(0, lift_y(m, st), m['zl0']), outline=True, shadow=False))
            elif k == 'spinner':
                bar, hub, pole = self.dyn[mi]
                R = rot_y(spin_angle(m, st))
                pv = np.array([m['px'], m['y0'] + m['bar_y'], m['pz']])
                sc.add(Obj(bar, pos=pv, rot=R, outline=True, shadow=False),
                       Obj(hub, pos=pv, rot=R, outline=True, shadow=False),
                       Obj(pole, pos=(m['px'], m['y0'], m['pz']), outline=True, shadow=False))
            elif k == 'tiles':
                norm, blink = self.dyn[mi]
                for li, lx in enumerate(c['lanes']):
                    trig = vis['tiles'].get((mi, li), {})
                    for j in range(m['kt']):
                        zc = m['z0'] + (j + 0.5) * m['tl']
                        o = _temp_obj(norm, blink, trig.get(j, []), st, (lx, m['y0'], zc), 0.5)
                        if o is not None:
                            sc.add(o)
            elif k == 'drop':
                norm, warn = self.dyn[mi]
                for li, lx in enumerate(c['lanes']):
                    trig = vis['slabs'].get((mi, li), {})
                    for j in range(3):
                        za = m['z0'] + m['GP'] + j * (m['SL'] + m['GP'])
                        o = _temp_obj(norm, warn, trig.get(j, []), st, (lx, m['y0'] + m['rise'] * (j + 1), za + m['SL'] / 2), 0.55, shake=True)
                        if o is not None:
                            sc.add(o)
            elif k in ('trampoline', 'final') and mi in self.dyn:
                for li, lx in enumerate(c['lanes']):
                    sq = 0.0
                    for (tb, bmi, bl) in vis['bounces']:
                        if bmi == mi and bl == li and 0 <= st - tb < 0.5:
                            u = st - tb
                            sq = max(sq, math.exp(-u * 7.0) * math.cos(u * 26.0))
                    s = (1 + 0.18 * sq, 1 - 0.45 * sq, 1 + 0.18 * sq)
                    sc.add(Obj(self.dyn[mi], pos=(lx, m['ty'], m['zt']), scale=s, outline=True, shadow=False))
            elif k == 'conveyor':
                BL = m['z1'] - m['zb0']
                for j in range(int(BL / 1.2)):
                    zz = m['zb0'] + ((j * 1.2 - m['vb'] * st) % BL)
                    if zz < m['zb0'] + 0.2 or zz > m['z1'] - 0.4:
                        continue
                    sc.add(Obj(self.dyn[mi], pos=(0, m['y0'] + 0.012, zz), outline=False, shadow=False))
            if m.get('cp'):
                zc = (m['z0'] + m['z1']) / 2
                on = vis['cp_on'].get(m['cp'], 1e9) <= st
                for sx in (-1, 1):
                    base = np.array([sx * (HW - 0.15), m['y0'], zc])
                    sc.add(Obj(self.flag_pole, pos=base, outline=True, shadow=False))
                    R = rot_y(-math.pi / 2 if sx < 0 else math.pi / 2) @ rot_y(math.sin(st * 3.0 + sx) * 0.15)
                    sc.add(Obj(self.flag_on if on else self.flag_off, pos=base, rot=R, outline=True, shadow=False, double=True))
            if k == 'start' and st < 0.8:
                lift = 0.0 if self._mode == 'intro' else min(3.5, st * 7.0)
                sc.add(Obj(self.start_bar, pos=(0, m['y0'] + lift, 0.35), outline=True, shadow=False))

    def _add_runners(self, sc, st, mode, lt, cam):
        sim = self.sim
        rec = sim['rec']
        fidx = self._fidx
        n = len(self.chars)
        root = interp_frames(rec['root'], st, FPS)
        yaw = interp_frames(rec['yaw'], st, FPS)
        pose = interp_frames(rec['pose'], st, FPS)
        f2 = min(rec['pos'].shape[0] - 1, int(round(st * FPS)))
        self._pos = interp_frames(rec['pos'], st, FPS)
        for i in range(n):
            if not rec['vis'][f2, i]:
                continue
            p = root[i].astype(np.float64)
            pz = PZ.unpack(pose[i])
            ex = EXPR[int(rec['expr'][f2, i])]
            yw = float(yaw[i])
            if mode == 'intro':
                k = i % 4
                tt = lt + i * 0.37
                pz = [PZ.p_idle(tt, i), PZ.p_wave(tt), PZ.p_stretch(tt), PZ.p_hop(tt)][k]
                ex = ['happy', 'laugh', 'happy_closed', 'determined'][k]
                base = rec['pos'][0, i].astype(np.float64)
                p = base + np.array([0.0, -PZ.lowest(pz, 'feet'), 0.0])
                if k == 3:
                    p[1] += abs(math.sin(tt * 6.0)) * 0.22
                yw = 0.0
            d = float(np.linalg.norm(p - cam.pos))
            ch = self.chars[i][0 if d < 9.5 else 1]
            sh = rec['shadow'][f2, i]
            plane = None
            if np.isfinite(sh):
                plane = ((p[0], float(sh) + 0.012, p[2]), (0.0, 1.0, 0.0))
            tint = None
            tk = float(rec['tint'][f2, i])
            if tk > 0:
                tint = (1 - 0.8 * tk, 1 - 0.8 * tk, 1 - 0.75 * tk)
            o = ch.obj(pos=p, yaw=yw, pose=pz, expression=ex, scale=float(rec['scale'][f2, i]), tint=tint,
                       shadow=plane is not None, shadow_plane=plane)
            o.bias = -0.35
            sc.add(o)

    def _add_fx(self, sc, st, ly, cam):
        sim = self.sim
        c = self.c
        fx = sim['vis']['fx']
        players = sim['players']
        lava_cols = ((255, 200, 60), (255, 120, 30), (255, 240, 160), (230, 70, 20))
        for (t0, k, p, i) in fx:
            a = st - t0
            if a < 0 or a > 1.8:
                continue
            p = np.asarray(p, np.float64)
            if k == 'splash':
                q = np.array([p[0], ly + 0.05, p[2]])
                b = Burst(t0, q, n=26, speed=5.2, spread=0.75, up=0.95, life=1.2, seed=i * 13 + int(t0 * 10), floor_y=ly - 0.6,
                          colors=lava_cols, size=0.17, kind='cube', drag=0.8)
                o = b.mesh_obj(st)
                if o is not None:
                    sc.add(o)
                sm = Burst(t0, q + np.array([0, 0.3, 0]), n=12, speed=1.6, spread=1.0, up=0.9, life=1.6, seed=i + 7, floor_y=-1e9,
                           size=0.5, drag=1.5)
                sc.add_sprite(*sm.sprites(st, color=(90, 80, 85), alpha=0.55, grow=2.4))
                if a < 0.6:
                    sc.add_sprite(Sprite(q + np.array([0, 0.4, 0]), radius=1.6 * (1 - a), color=(255, 150, 60), alpha=0.8 * (1 - a / 0.6), kind='glow'))
            elif k == 'respawn' and a < 0.9:
                for j in range(10):
                    ang = j / 10 * 2 * math.pi + a * 7.0
                    h = a * 2.4 - (j % 3) * 0.25
                    if h < 0:
                        continue
                    sc.add_sprite(Sprite(p + np.array([math.cos(ang) * 0.55, h, math.sin(ang) * 0.55]), radius=0.13,
                                         color=(255, 230, 140), alpha=0.9 * (1 - a / 0.9), kind='glow'))
                if a < 0.3:
                    sc.add_sprite(Sprite(p + np.array([0, 1.0, 0]), radius=1.2 * (0.3 + a), color=(255, 255, 220), alpha=0.6 * (1 - a / 0.3), kind='glow'))
            elif k == 'zap' and a < 0.65:
                for j in range(6):
                    ang = j * 1.7 + a * 23.0
                    hh = 0.3 + (j * 0.29 + a * 3.0) % 1.6
                    sc.add_sprite(Sprite(p + np.array([math.cos(ang) * 0.4, hh, math.sin(ang) * 0.4]), radius=0.16,
                                         color=(120, 200, 255), alpha=0.9, kind='glow'))
            elif k == 'poof' and a < 1.3:
                sm = Burst(t0, p + np.array([0, 0.8, 0]), n=16, speed=2.6, spread=1.0, up=0.6, life=1.3, seed=i + 3, floor_y=-1e9,
                           size=0.45, drag=2.4)
                sc.add_sprite(*sm.sprites(st, color=(235, 235, 240), alpha=0.85, grow=2.2))
                col = players[i]['color']
                d = Burst(t0, p + np.array([0, 0.9, 0]), n=18, speed=4.5, spread=1.0, up=0.8, life=1.1, seed=i + 50, floor_y=p[1],
                          colors=(col, tuple(min(255, int(x * 0.6 + 100)) for x in col), (255, 255, 255)), size=0.12, kind='cube', drag=1.2)
                o = d.mesh_obj(st)
                if o is not None:
                    sc.add(o)
            elif k == 'caught' and a < 0.9:
                for j in range(5):
                    hh = (a * 2.0 + j * 0.3) % 1.4
                    sc.add_sprite(Sprite(p + np.array([math.sin(j * 2.1) * 0.4, hh, math.cos(j * 1.3) * 0.4]), radius=0.35 + hh * 0.3,
                                         color=(70, 60, 60), alpha=0.5 * (1 - hh / 1.4), kind='soft'))
        # checkpoint sparkle
        for (kcp, tcp) in sim['vis']['cp_on'].items():
            a = st - tcp
            if 0 <= a < 1.2:
                m = [mm for mm in c['mods'] if mm.get('cp') == kcp][0]
                zc = (m['z0'] + m['z1']) / 2
                for sx in (-1, 1):
                    q = np.array([sx * (c['HW'] - 0.15), m['y0'] + 2.4, zc])
                    sc.add_sprite(Sprite(q, radius=0.9 * (1 - a / 1.2) + 0.2, color=(90, 255, 140), alpha=0.8 * (1 - a / 1.2), kind='glow'))
                    b = Burst(tcp, q, n=24, speed=4.0, spread=1.2, up=0.7, life=1.1, seed=kcp * 3 + (sx > 0), floor_y=m['y0'],
                              colors=((90, 255, 140), (255, 255, 255), (255, 220, 80)), size=0.12, kind='confetti', drag=1.0)
                    o = b.mesh_obj(st)
                    if o is not None:
                        sc.add(o)
        for b in self.fin_conf:
            o = b.mesh_obj(st)
            if o is not None:
                sc.add(o)
        # lava bubbles + rising embers near the camera's view (world-fixed cells)
        tgt = cam.target
        fwd = normalize(cam.target - cam.pos)
        cx = cam.pos[0] + fwd[0] * 12
        cz = cam.pos[2] + fwd[2] * 12
        gx0, gz0 = int(math.floor(cx / 5.0)) - 3, int(math.floor(cz / 5.0)) - 3
        for gx in range(gx0, gx0 + 7):
            for gz in range(gz0, gz0 + 7):
                h = (gx * 73856093) ^ (gz * 19349663)
                ph = (h % 997) / 997.0
                per = 1.6 + (h % 7) * 0.25
                u = (st / per + ph) % 1.0
                bx = gx * 5.0 + (h % 31) / 31.0 * 4.0
                bz = gz * 5.0 + ((h >> 5) % 29) / 29.0 * 4.0
                if abs(bx) < c['HW'] + 0.5 and (h % 3):
                    continue
                if u < 0.5:
                    r = 0.25 + 0.6 * u
                    sc.add_sprite(Sprite((bx, ly + 0.05, bz), radius=r, color=(255, 170, 60), alpha=0.65 * (1 - u * 2) + 0.2, kind='glow'))
                e = (st * 0.35 / per + ph * 3.1) % 1.0
                if h % 2:
                    sc.add_sprite(Sprite((bx + math.sin(st + h) * 0.6, ly + 0.5 + e * 9.0, bz), radius=0.08, color=(255, 170, 70),
                                         alpha=0.85 * (1 - e), kind='glow'))

    def _podium(self, sc, lt):
        sim = self.sim
        rec = sim['rec']
        top = self._podium_top()
        R = rot_y(math.pi)
        spots = [np.array([0, 1.4, 0]), np.array([-1.65, 1.0, 0]), np.array([1.65, 0.7, 0])]
        sc.add(self.podium)
        self._pod = []
        for k, i in enumerate(top):
            p = self.pod_c + R @ spots[k]
            tt = lt + k * 0.5
            if k == 0:
                pz = PZ.p_dance(tt) if (lt % 3.0) < 1.6 else PZ.p_cheer(tt)
                ch = self.win_char
                ex = 'laugh'
            else:
                pz = PZ.p_cheer(tt, k) if k == 1 else PZ.p_wave(tt)
                ch = self.chars[i][0]
                ex = 'happy'
            q = p + np.array([0.0, -PZ.lowest(pz, 'feet'), 0.0])
            if k == 0:
                q[1] += abs(math.sin(lt * 4.0)) * 0.18
            sc.add(ch.obj(pos=q, yaw=math.pi, pose=pz, expression=ex, shadow=True,
                          shadow_plane=((p[0], p[1] + 0.01, p[2]), (0.0, 1.0, 0.0))))
            self._pod.append((i, q))
        sc.add(Obj(self.trophy, pos=self.pod_c + R @ np.array([0.62, 1.4, 0.45]), rot=rot_y(lt * 0.8), outline=True))
        for b in self.confetti:
            o = b.mesh_obj(lt)
            if o is not None:
                sc.add(o)
        s = 0.35 * math.sin(lt * 0.45)
        cpos = self.pod_c + rot_y(math.pi + s) @ np.array([0.0, 3.4, 9.2])
        return Camera(pos=cpos, target=self.pod_c + np.array([0, 2.6, 0]), fov=50.0)

    def _podium_top(self):
        sim = self.sim
        fin = list(sim['finishers'])
        rank = [int(i) for i in sim['rank'][-1]]
        return (fin + [i for i in rank if i not in fin])[:3]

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
        u = img.width / 1080.0
        if mode == 'intro':
            hud.countdown(img, 3 - int(lt), lt - int(lt))
            return
        if mode == 'podium':
            w = sim['winner']
            hud.winner(img, P[w]['name'], flag=P[w].get('flag'), color=P[w]['color'], k=min(1.0, lt / 0.45), lang=self.lang(), y=410)
            if lt > 0.5:
                pts = np.array([q + np.array([0, 2.35, 0]) for (i, q) in self._pod])
                xy, z = self._project(pts, img)
                for k, (i, q) in enumerate(self._pod):
                    if k > 0 and z[k] > 0.5:
                        hud.name_tag(img, (xy[k][0], xy[k][1]), '%d. %s' % (k + 1, P[i]['name']), size=30)
            return
        if mode == 'race' and st < 0.7:
            hud.countdown(img, self.tr('GO!', 'СТАРТ!', 'СТАРТ!'), st / 0.7)
        fidx = self._fidx
        rank = sim['rank'][fidx]
        alive = sim['alive'][fidx]
        ft = sim['finish_t']
        rows = []
        for i in rank[:6]:
            done = ft[i] is not None and ft[i] <= st + 1e-6
            rows.append({'name': P[i]['name'], 'flag': P[i].get('flag'), 'color': P[i]['color'],
                         'value': (self.tr('FIN', 'ФИН', 'МӘРЕ') if done else None), 'out': (not alive[i]) and not done})
        kin = min(1.0, st / 0.5) if mode == 'race' and st < 1.0 else 1.0
        hud.leaderboard(img, rows, xy=(28, 220), width=410, title=self.tr('LIVE RANKING', 'ПОЗИЦИИ', 'ОРЫНДАР'),
                        max_rows=6, k=kin, highlight=0, lang=self.lang(), row_h=54)
        # checkpoint progress of the leader
        c = self.c
        cps = [m for m in c['mods'] if m.get('cp')]
        L = int(rank[0])
        lead_s = float(sim['rec']['prog'][fidx, L])
        s_fin = c['z_line'] + sum(m['H'] for m in c['mods'] if m['kind'] == 'ladder') + \
            sum(m['yhi'] - m['ylo'] for m in c['mods'] if m['kind'] == 'elevator')
        kdone = sum(1 for kk, tt in sim['vis']['cp_on'].items() if tt <= st)
        if sim['rising']:
            label = self.tr('TO THE TOP', 'ДО ВЕРШИНЫ', 'ШЫҢҒА ДЕЙІН')
        else:
            label = self.tr('CHECKPOINT %d/%d' % (kdone, len(cps)), 'ЧЕКПОИНТ %d/%d' % (kdone, len(cps)),
                            'БАҚЫЛАУ %d/%d' % (kdone, len(cps)))
        kk = 1.0 if (ft[L] is not None and ft[L] <= st) else max(0.0, min(1.0, lead_s / max(1.0, s_fin)))
        hud.progress(img, (28, 690), 410, kk, color=(90, 255, 140), label=label)
        from PIL import ImageDraw
        dr = ImageDraw.Draw(img)
        for m in cps:
            fr = ((m['z0'] + m['z1']) / 2) / max(1.0, s_fin)
            x = (28 + 4 + (410 - 8) * fr) * u
            dr.rectangle([x - 2 * u, 692 * u, x + 2 * u, 714 * u], fill=(255, 255, 255))
        if self._mode == 'slow':
            hud.text(img, (img.width - 40 * u, 230 * u), self.tr('SLOW MOTION', 'ЗАМЕДЛЕНИЕ', 'БАЯУ КАДР'), 34, (255, 230, 120),
                     anchor='rm', stroke=5)
        # name tags over the leading runners (no overlaps)
        rec = sim['rec']
        top = [int(i) for i in rank[:3] if alive[i] and rec['vis'][fidx, i]]
        if top:
            xy, z = self._project(self._pos[top] + np.array([0, 2.35, 0]), img)
            placed = []
            for k, i in enumerate(top):
                x, y = float(xy[k][0]), float(xy[k][1])
                if z[k] < 0.8 or z[k] > 32 or not (70 * u < x < img.width - 70 * u) or not (330 * u < y < 1230 * u):
                    continue
                if x < 470 * u and y < 760 * u:
                    continue
                for _ in range(4):
                    if any(abs(x - px) < 200 * u and abs(y - py) < 46 * u for px, py in placed):
                        y -= 50 * u
                placed.append((x, y))
                hud.name_tag(img, (x, y), P[i]['name'], flag=P[i].get('flag'), size=28)
        # rising lava: OUT banners
        if sim['rising']:
            outs = sorted([(tt, i) for i, tt in enumerate(sim['out_t']) if tt is not None])
            twin = sim['finish_t'][sim['winner']]
            for (tt, i) in outs:
                vt = self._v_of_s(sim['seg'], tt)
                if twin is not None and tt > twin - 0.5:
                    continue
                if 0 <= t - vt < 1.8:
                    hud.banner(img, self.tr('OUT!', 'ВЫЛЕТ!', 'ШЫҚТЫ!'), y=1040, k=min(1.0, (t - vt) / 0.3), size=96,
                               color=(255, 90, 90), sub=P[i]['name'])
                    break
            n_alive = int(sum(1 for i in range(len(P)) if alive[i]))
            hud.counter(img, self.tr('ALIVE', 'В ИГРЕ', 'ОЙЫНДА'), str(n_alive), (28, 790), color=(255, 255, 255), size=38)


def rank_of(rank, t, i):
    f = int(min(len(rank) - 1, max(0, t * FPS)))
    return list(rank[f]).index(i)


def _dark(c):
    return tuple(int(x * 0.62) for x in c)


def _bright(c):
    return tuple(int(min(255, x * 0.45 + 150)) for x in c)


def _temp_obj(norm, warn, trig, st, pos, delay, shake=False):
    """vanishing tile / falling slab: blink (warn) after a trigger, drop + fade, come back 3.5 s later"""
    last = None
    for ts in trig:
        if ts <= st:
            last = ts
    if last is None:
        return Obj(norm, pos=pos, outline=True, shadow=False)
    a = st - last
    if a < delay:
        on = int(a / 0.08) % 2 == 0
        p = np.array(pos, np.float64)
        if shake:
            p[0] += math.sin(a * 70.0) * 0.035
        return Obj(warn if on else norm, pos=p, outline=True, shadow=False)
    if a < delay + 0.7:
        d = a - delay
        p = np.array(pos, np.float64) + np.array([0.0, -0.5 * G * d * d, 0.0])
        s = max(0.05, 1.0 - d / 0.7)
        return Obj(warn, pos=p, scale=s, outline=True, shadow=False)
    if a < 3.5:
        return None
    if a < 3.8:
        k = (a - 3.5) / 0.3
        return Obj(norm, pos=pos, scale=max(0.05, k), outline=True, shadow=False)
    return Obj(norm, pos=pos, outline=True, shadow=False)
