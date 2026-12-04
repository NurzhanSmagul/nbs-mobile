"""Obby Run kinematic runner simulation.

Every runner owns a lane, so runners are simulated independently: walking through the course modules each runner
appends timed ACTIONS (run, stand, jump, fall, climb, mantle, trip, slide, ladderfall, hidden, respawn). Obstacles
decide success / fail / close call from the runner's skill + luck. sample() turns the actions into per-frame
recordings (root position, yaw, packed pose, expression, visibility, progress...) with pose blending between actions
and ground snapping (soles exactly on the surface)."""
import math
import numpy as np

from . import _obby_run_poses as PZ
from ._obby_run_course import G, LW, ferry_z, ferry_windows, lift_y, lift_windows, bar_dist, surface_below

FPS = 30
EXPR = ['happy', 'determined', 'shock', 'scared', 'scream', 'laugh', 'cheer', 'neutral', 'dead', 'happy_closed', 'angry']
EX = {n: i for i, n in enumerate(EXPR)}
# state codes recorded per frame (camera / HUD / sound use them)
ST_RUN, ST_STAND, ST_AIR, ST_FALL, ST_HIDDEN, ST_CLIMB, ST_DONE, ST_ZAP = 0, 1, 2, 3, 4, 5, 6, 7


def jump_time(y0, y1, apex):
    H = max(y0, y1) + apex
    vy = math.sqrt(2 * G * (H - y0))
    return vy, vy / G + math.sqrt(2 * max(0.0, H - y1) / G)


class Runner:
    def __init__(self, idx, lane, course, skill, seed, rising, force=None):
        self.i, self.lane, self.c = idx, lane, course
        self.x = course['lanes'][lane]
        self.rng = np.random.default_rng(int(seed) & 0x7FFFFFFF)
        self.skill = skill
        self.rising = rising
        self.v0 = 4.2 + 1.2 * skill + float(self.rng.normal(0, 0.1))
        self.vcur = self.v0
        self.t = 0.0
        st = course['mods'][0]
        self.p = np.array([self.x, st['y0'], -0.9])
        self.acts, self.ev = [], []
        self.soff = 0.0
        self.cp_mi, self.cp_pos, self.cp_soff, self.cp_k = 0, self.p.copy(), 0.0, 0
        self.fails = 0
        self.out = False
        self.finish_t = None
        self.tiles, self.slabs, self.bounces = {}, {}, []
        self.mod_fail = {}
        self.mi = 0
        self.ndec = 0
        self.force = dict(force or {})
        self.final_jump = None

    # ------------------------------------------------------------------ helpers
    def U(self, a, b):
        return float(self.rng.uniform(a, b))

    def s(self):
        return float(self.p[2] + self.soff)

    def decide(self, base, close_p=0.1):
        self.ndec += 1
        key = (self.mi, self.mod_fail.get(self.mi, 0), self.ndec)
        f = self.force.get((self.mi, self.mod_fail.get(self.mi, 0)))
        if f is not None and self.ndec == 1:
            return f
        retry = self.mod_fail.get(self.mi, 0)
        p = base * (1.3 - self.skill) * 2.0 * (0.35 if retry else 1.0) * (0.45 if self.rising else 1.0)
        if self.fails >= 2:
            p *= 0.3
        r = self.rng.random()
        if r < p:
            return 'fail'
        if r < p + close_p * (1.25 - self.skill) * 1.6:
            return 'close'
        return 'ok'

    def _act(self, k, dur, **kw):
        a = {'k': k, 't0': self.t, 't1': self.t + max(1e-3, dur), 'soff': self.soff}
        a.update(kw)
        self.acts.append(a)
        self.t = a['t1']
        return a

    def _move(self, p1, v, gait='run', vrel=None):
        p1 = np.asarray(p1, np.float64)
        d = float(np.linalg.norm(p1 - self.p))
        if d < 1e-4:
            return
        self._act('run', d / max(0.2, v), p0=self.p.copy(), p1=p1.copy(), gait=gait, vrel=(vrel if vrel else v))
        self.p = p1.copy()

    def run_to(self, z, x=None, y=None, v=None, gait='run'):
        x = self.x if x is None else x
        y = self.p[1] if y is None else y
        p1 = np.array([x, y, z], np.float64)
        d = float(np.linalg.norm(p1 - self.p))
        if d < 1e-3:
            return
        v = v or self.vcur
        prev = self.acts[-1]['k'] if self.acts else 'stand'
        prev_g = self.acts[-1].get('gait') if self.acts else None
        if gait == 'run' and d > 0.9 and (prev not in ('run', 'jump') or prev_g in ('bal', 'walk')):
            self._move(self.p + (p1 - self.p) * (0.6 / d), v * 0.55, gait)
        self._move(p1, v, gait)

    def stand(self, dur, pose='idle', ride=None, **kw):
        if dur <= 1e-3:
            return None
        a = self._act('stand', dur, p=self.p.copy(), pose=pose, ride=ride, **kw)
        if ride is not None:
            self.p = ride_pos(self.c, ride, self.t, self.p)
        return a

    def jump(self, p1, apex=0.55, air='air', crouch=0.07, land=0.1, depth=1.0):
        if crouch > 0:
            self.stand(crouch, 'crouch')
        p0 = self.p.copy()
        p1 = np.asarray(p1, np.float64)
        vy, T = jump_time(p0[1], p1[1], apex)
        a = self._act('jump', T, p0=p0, p1=p1.copy(), vy=vy, air=air)
        self.p = p1.copy()
        self.ev.append((a['t0'], 'jump', p0.copy(), air))
        self.ev.append((a['t1'], 'land', p1.copy(), air))
        if land > 0:
            self.stand(land, 'land', depth=depth)
        return a

    def jump_short(self, z_edge, y_top, apex=0.55, air='air', crouch=0.06):
        """misjudged jump: reaches the target's height 0.42 m short of its edge, then drops into the lava"""
        dz = 1.0 if z_edge >= self.p[2] else -1.0
        tgt = np.array([self.p[0], y_top, z_edge - dz * 0.42])
        if crouch > 0:
            self.stand(crouch, 'crouch')
        p0 = self.p.copy()
        vy, T = jump_time(p0[1], tgt[1], apex)
        a = self._act('jump', T, p0=p0, p1=tgt.copy(), vy=vy, air=air)
        self.p = tgt.copy()
        self.ev.append((a['t0'], 'jump', p0.copy(), air))
        self.fall(np.array([0.0, -1.2, -0.45 * dz]))
        return 'fell'

    def fall(self, v0, pose='fall', why='lava'):
        p0 = self.p.copy()
        v0 = np.asarray(v0, np.float64)
        yl = -0.2
        T = (v0[1] + math.sqrt(v0[1] ** 2 + 2 * G * max(0.05, p0[1] - yl))) / G
        a = self._act('fall', T, p0=p0, v0=v0, pose=pose, sfix=self.s())
        self.p = p0 + v0 * T + np.array([0.0, -0.5 * G * T * T, 0.0])
        self.ev.append((a['t0'], 'fall', p0.copy(), why))
        self.ev.append((a['t1'], 'splash', self.p.copy(), why))
        self.fails += 1
        self.mod_fail[self.mi] = self.mod_fail.get(self.mi, 0) + 1
        return 'fell'

    def zap(self):
        a = self.stand(0.62, 'zap')
        self.ev.append((a['t0'], 'zap', self.p.copy(), None))
        self.ev.append((a['t1'], 'poof', self.p.copy(), None))
        self.fails += 1
        self.mod_fail[self.mi] = self.mod_fail.get(self.mi, 0) + 1
        return 'zapped'

    def respawn(self, zapped=False):
        s_hold = self.s()
        self._act('hidden', 0.55 if zapped else 0.75, p=self.p.copy(), sfix=s_hold)
        self.p = self.cp_pos.copy()
        self.soff = self.cp_soff
        a = self._act('respawn', 0.45, p=self.p.copy())
        self.ev.append((a['t0'], 'respawn', self.p.copy(), self.cp_k))

    def windmill(self, dur=0.55):
        a = self.stand(dur, 'windmill')
        self.ev.append((a['t0'], 'close', self.p.copy(), 'edge'))

    # ------------------------------------------------------------------ modules
    def m_start(self, mi, m):
        return self.m_pad(mi, m)

    def m_pad(self, mi, m):
        zc = (m['z0'] + m['z1']) / 2
        if m.get('cp') and self.cp_mi != mi and self.p[2] < zc:
            self.run_to(zc)
            self.cp_mi, self.cp_pos, self.cp_soff, self.cp_k = mi, np.array([self.x, m['y0'], zc]), self.soff, m['cp']
            self.ev.append((self.t, 'checkpoint', self.p.copy(), m['cp']))
        self.run_to(m['z1'] - 0.3)
        return 'ok'

    def _landing(self, out, z_edge, y_top, z_far, apex=0.55, air='air', crouch=0.06, land=0.1, depth=1.0):
        """jump onto a platform whose near edge is z_edge: ok -> z_far, close -> on the edge + windmill, fail -> lava"""
        if out == 'fail':
            return self.jump_short(z_edge, y_top, apex, air, crouch)
        if out == 'close':
            self.jump(np.array([self.x, y_top, z_edge + 0.12]), apex, air, crouch, 0.04, depth)
            self.windmill(self.U(0.5, 0.65))
            return 'ok'
        self.jump(np.array([self.x, y_top, z_far]), apex, air, crouch, land, depth)
        return 'ok'

    def m_gap(self, mi, m):
        out = self.decide(0.06, 0.1)
        return self._landing(out, m['z1'], m['y1'], m['z1'] + self.U(0.5, 0.8), apex=self.U(0.5, 0.65))

    def m_stones(self, mi, m):
        for r, st in enumerate(m['lane_st'][self.lane]):
            zc, lz, top = st
            out = self.decide(0.045, 0.06)
            res = self._landing(out, zc - lz / 2, top, zc + self.U(-0.14, 0.14) * lz, apex=self.U(0.45, 0.6),
                                crouch=0.05 if r == 0 else 0.03, land=0.07)
            if res == 'fell':
                return res
            if self.rng.random() < 0.5:
                self.stand(self.U(0.0, 0.12) * (1.3 - self.skill) * 2, 'idle')
        out = self.decide(0.03, 0.05)
        return self._landing(out, m['z1'], m['y1'], m['z1'] + self.U(0.45, 0.7), apex=0.5, crouch=0.03, land=0.08)

    def m_ferry(self, mi, m):
        y = m['y0']
        hop_vy, hop_T = jump_time(y, y, 0.3)
        t = self.t
        # just missed it? bold runners try a long jump onto the departing ferry
        u = None
        for (a, b) in ferry_windows(m, t - 2.0, t + 0.1, 'A'):
            if b <= t <= b + 0.55:
                u = t - b
        if u is not None and self.rng.random() < 0.35 + 0.4 * self.skill:
            vy, T = jump_time(y, y, 0.55)
            t_land = t + 0.06 + T
            back = ferry_z(m, t_land) - m['FD'] / 2
            if back - self.p[2] < 2.7:
                out = self.decide(0.33, 0.45)
                self.ev.append((self.t, 'risky', self.p.copy(), None))
                if out == 'fail':
                    return self.jump_short(back, y, 0.55)
                offz = (-m['FD'] / 2 + 0.14) if out == 'close' else (-m['FD'] / 2 + 0.42)
                self.jump(np.array([self.x, y, ferry_z(m, t_land) + offz]), 0.55, 'air', 0.06, 0.0)
                if out == 'close':
                    self.stand(0.5, 'windmill', ride=('ferry', mi, offz))
                    self.ev.append((self.t - 0.5, 'close', self.p.copy(), 'ferry'))
                return self._ride_ferry(mi, m, offz)
        go = None
        for (a, b) in ferry_windows(m, t - 1.0, t + 40.0, 'A'):
            tg = max(t, a - hop_T - 0.07 + 0.05)
            if tg + 0.07 + hop_T <= b - 0.05:
                go = tg
                break
        if go is None:
            go = t
        if go > self.t + 1e-3:
            self.stand(go - self.t, 'wait')
        offz = self.U(-0.6, -0.15)
        t_land = self.t + 0.07 + hop_T
        self.jump(np.array([self.x, y, ferry_z(m, t_land) + offz]), 0.3, 'air', 0.07, 0.06)
        return self._ride_ferry(mi, m, offz)

    def _ride_ferry(self, mi, m, offz):
        wins = [w for w in ferry_windows(m, self.t - 0.5, self.t + 40.0, 'B') if w[1] > self.t + 0.25]
        a, b = wins[0]
        t_off = max(self.t + 0.05, a + self.U(0.05, 0.25))
        self.stand(t_off - self.t, 'ride', ride=('ferry', mi, offz))
        self.p = np.array([self.x, m['y0'], m['zB'] + offz])
        self.jump(np.array([self.x, m['y1'], m['z1'] + self.U(0.45, 0.8)]), 0.35, 'air', 0.06, 0.08)
        return 'ok'

    def m_elevator(self, mi, m):
        y = m['ylo']
        hop_vy, hop_T = jump_time(y, y, 0.3)
        go = None
        for (a, b) in lift_windows(m, self.t - 1.0, self.t + 40.0, 'lo'):
            tg = max(self.t, a - hop_T - 0.07 + 0.05)
            if tg + 0.07 + hop_T <= b - 0.08:
                go = tg
                break
        if go is None:
            go = self.t
        if go > self.t + 1e-3:
            self.stand(go - self.t, 'wait')
        offz = m['LD'] * self.U(0.35, 0.62)
        self.jump(np.array([self.x, y, m['zl0'] + offz]), 0.3, 'air', 0.07, 0.06)
        wins = [w for w in lift_windows(m, self.t - 0.5, self.t + 40.0, 'hi') if w[1] > self.t + 0.25]
        a, b = wins[0]
        t_off = max(self.t + 0.05, a + self.U(0.05, 0.3))
        self.stand(t_off - self.t, 'ride', ride=('lift', mi, offz), yref=m['ylo'])
        self.p = np.array([self.x, m['yhi'], m['zl0'] + offz])
        H = m['yhi'] - m['ylo']
        self.soff += H
        self.acts[-1]['soff_end'] = self.soff
        self.jump(np.array([self.x, m['y1'], m['z1'] + self.U(0.45, 0.8)]), 0.3, 'air', 0.06, 0.08)
        return 'ok'

    def m_spinner(self, mi, m):
        """run across the platform; jumps are planned over every sweep of the bar and then VERIFIED: any moment the
        feet are below the bar top inside its sweep becomes a hit (knocked off into the lava)"""
        v = self.vcur * self.U(0.9, 1.0)
        y = m['y0']
        bar_top = m['bar_y'] + 0.13
        z_s, z_end, t_s = self.p[2], m['z1'] - 0.3, self.t
        dur = max(0.05, (z_end - z_s) / v)
        ts = t_s + np.arange(0.0, dur, 1 / 240.0)
        th = m['th0'] + m['om'] * ts
        dx, dz = self.x - m['px'], (z_s + v * (ts - t_s)) - m['pz']
        d = dx * np.cos(th) - dz * np.sin(th)
        danger = (np.abs(d) < 0.33) & (np.hypot(dx, dz) < m['R'])
        ivs = []
        i = 0
        while i < len(ts):
            if danger[i]:
                j = i
                while j + 1 < len(ts) and danger[j + 1]:
                    j += 1
                if ivs and ts[i] - ivs[-1][1] < 0.75:
                    ivs[-1][1] = ts[j]
                else:
                    ivs.append([ts[i], ts[j]])
                i = j + 1
            else:
                i += 1
        plan = []
        last_land = t_s
        for (ta, tb) in ivs:
            L = tb - ta
            apex = min(1.45, max(0.85, 0.58 + G * ((L + 0.16) / 2) ** 2 / 2))
            T = 2 * math.sqrt(2 * apex / G)
            to = (ta + tb) / 2 - T / 2
            out = self.decide(0.07, 0.12)
            if out == 'fail':
                to += self.U(0.26, 0.36) * (1 if self.rng.random() < 0.5 else -1)
            elif out == 'close':
                to += self.U(0.07, 0.11) * (1 if self.rng.random() < 0.5 else -1)
            to = max(to, last_land + 0.04)
            plan.append([to, T, apex, out])
            last_land = to + T

        def feet(tt):
            for (to, T, apex, out) in plan:
                if to <= tt <= to + T:
                    k = tt - to
                    return math.sqrt(2 * G * apex) * k - 0.5 * G * k * k
            return 0.0
        t_hit = None
        for idx in np.where(danger)[0]:
            if feet(ts[idx]) < bar_top:
                t_hit = float(ts[idx])
                break

        def zat(tt):
            return z_s + v * (tt - t_s)
        for (to, T, apex, out) in plan:
            if t_hit is not None and to >= t_hit:
                break
            if to > self.t + 1e-3:
                self._move(np.array([self.x, y, zat(to)]), v)
            vy = math.sqrt(2 * G * apex)
            if t_hit is not None and to + T > t_hit:
                k = t_hit - self.t
                yy = y + max(0.0, vy * k - 0.5 * G * k * k)
                self._act('jump', max(0.02, k), p0=self.p.copy(), p1=np.array([self.x, y, zat(t_hit)]), vy=vy, air='air', cut=True)
                self.ev.append((self.t - k, 'jump', self.p.copy(), 'air'))
                self.p = np.array([self.x, yy, zat(t_hit)])
                break
            a = self._act('jump', T, p0=self.p.copy(), p1=np.array([self.x, y, zat(self.t + T)]), vy=vy, air='air')
            self.ev.append((a['t0'], 'jump', a['p0'].copy(), 'air'))
            self.ev.append((a['t1'], 'land', a['p1'].copy(), 'air'))
            if out == 'close':
                self.ev.append((a['t0'] + T / 2, 'close', a['p0'].copy(), 'spinner'))
            self.p = a['p1'].copy()
        if t_hit is not None:
            if self.t < t_hit - 1e-3:
                self._move(np.array([self.x, y, zat(t_hit)]), v)
            sx = 1.0 if self.x > m['px'] else -1.0
            dist = self.c['HW'] + 0.6 - abs(self.x)
            self.ev.append((self.t, 'hit', self.p.copy(), None))
            return self.fall(np.array([max(4.5, dist / 0.68) * sx, 6.0, self.U(-0.6, 0.6)]), pose='tumble', why='bar')
        if self.p[2] < z_end:
            self._move(np.array([self.x, y, z_end]), v)
        return 'ok'

    def m_beams(self, mi, m):
        vb = (1.75 + 0.65 * self.skill) * self.U(0.9, 1.08)
        L = m['z1'] - m['z0']
        out = self.decide(0.1, 0.13)
        if out == 'fail':
            self.run_to(m['z0'] + self.U(0.25, 0.75) * L, v=vb, gait='bal')
            self.stand(0.42, 'windmill')
            lanes = self.c['lanes']
            side = 1.0 if self.lane == len(lanes) - 1 else (-1.0 if self.lane == 0 else (1.0 if self.rng.random() < 0.5 else -1.0))
            return self.fall(np.array([side * 1.55, 1.3, 0.3]))
        if out == 'close':
            self.run_to(m['z0'] + self.U(0.3, 0.7) * L, v=vb, gait='bal')
            self.windmill(self.U(0.55, 0.7))
        self.run_to(m['z1'] + 0.25, v=vb, gait='bal')
        return 'ok'

    def m_tiles(self, mi, m):
        kt, tl, z0 = m['kt'], m['tl'], m['z0']
        trig = self.tiles.setdefault(mi, {})
        back = max([max(v) + 3.65 for v in trig.values() if v] + [0.0])
        if back > self.t:
            self.stand(back - self.t, 'wait')
        v = self.vcur
        out = self.decide(0.06, 0.1)
        hes = int(self.rng.integers(1, kt - 1)) if out in ('fail', 'close') else None
        for j in range(kt):
            zj = z0 + j * tl
            if j == hes:
                self.run_to(zj + tl * 0.5, v=v)
                ts = self.t - (tl * 0.5 - 0.05) / v
                trig.setdefault(j, []).append(ts)
                if out == 'fail':
                    self.stand(ts + 0.52 - self.t, 'look')
                    self.ev.append((ts, 'tile', self.p.copy(), j))
                    return self.fall(np.array([0.0, -0.4, 0.0]), why='tile')
                self.stand(max(0.05, ts + 0.36 - self.t), 'look')
                self.ev.append((self.t, 'close', self.p.copy(), 'tile'))
                continue
            t_reach = self.t + max(0.0, (zj + 0.05 - self.p[2])) / v
            trig.setdefault(j, []).append(t_reach)
        self.run_to(m['z1'] - 0.3, v=v)
        return 'ok'

    def m_drop(self, mi, m):
        SL, GP, rise = m['SL'], m['GP'], m['rise']
        trig = self.slabs.setdefault(mi, {})
        back = max([max(v) + 3.65 for v in trig.values() if v] + [0.0])
        if back > self.t:
            self.stand(back - self.t, 'wait')
        for j in range(3):
            za = m['z0'] + GP + j * (SL + GP)
            top = m['y0'] + rise * (j + 1)
            out = self.decide(0.05, 0.08)
            self.jump(np.array([self.x, top, za + SL * self.U(0.38, 0.62)]), self.U(0.42, 0.55), 'air',
                      0.05 if j == 0 else 0.0, 0.0)
            ts = self.t
            trig.setdefault(j, []).append(ts)
            if out == 'fail':
                self.stand(ts + 0.58 - self.t, 'look')
                return self.fall(np.array([0.0, -0.4, 0.0]), why='slab')
            stay = self.U(0.42, 0.48) if out == 'close' else self.U(0.08, 0.2)
            self.stand(stay, 'land')
            if out == 'close':
                self.ev.append((self.t, 'close', self.p.copy(), 'slab'))
        out = self.decide(0.03, 0.04)
        return self._landing(out, m['z1'], m['y1'], m['z1'] + self.U(0.45, 0.7), apex=0.45, crouch=0.0, land=0.08)

    def _tramp(self, mi, m, final=False):
        self.jump(np.array([self.x, m['ty'], m['zt'] + self.U(-0.05, 0.05)]), 0.32, 'air', 0.05, 0.0)
        self.bounces.append((self.t, mi))
        self.ev.append((self.t, 'boing', self.p.copy(), mi))
        self.stand(0.09, 'crouch', ck=0.75)
        out = self.decide(0.1 if final else 0.09, 0.12)
        apex = self.U(1.6, 2.1) if final else self.U(1.4, 1.9)
        a0 = len(self.acts)
        res = self._landing(out, m['z1'], m['y1'], m['z1'] + self.U(0.7, 1.2), apex=apex, air='star', crouch=0.0,
                            land=0.16, depth=1.25)
        if final:
            ja = [a for a in self.acts[a0:] if a['k'] == 'jump']
            if ja:
                self.final_jump = (ja[0]['t0'], ja[0]['t1'], out)
        return res

    def m_trampoline(self, mi, m):
        return self._tramp(mi, m)

    def m_conveyor(self, mi, m):
        zb0, vb, y = m['zb0'], m['vb'], m['y0']
        out = self.decide(0.025, 0.04)
        res = self._landing(out, zb0, y, zb0 + self.U(0.6, 0.9), apex=0.5, crouch=0.05, land=0.06)
        if res == 'fell':
            return res
        v = self.vcur
        z_end = m['z1'] - 0.3
        out = self.decide(0.07, 0.0)
        if out == 'fail':
            z_trip = self.p[2] + self.U(0.3, 0.7) * (z_end - self.p[2])
            self._move(np.array([self.x, y, z_trip]), v - vb, 'run', vrel=v)
            p0 = self.p.copy()
            p1 = p0 + np.array([0.0, 0.0, -vb * 0.4])
            self._act('trip', 0.4, p0=p0, p1=p1)
            self.p = p1
            self.ev.append((self.t - 0.4, 'trip', p0, None))
            p2 = np.array([self.x, y, zb0 + 0.15])
            self._act('slide', max(0.05, (self.p[2] - p2[2]) / vb), p0=self.p.copy(), p1=p2.copy())
            self.p = p2
            return self.fall(np.array([0.0, -0.3, -vb]), why='belt')
        self._move(np.array([self.x, y, z_end]), v - vb, 'run', vrel=v)
        return 'ok'

    def m_stairs(self, mi, m):
        for s in range(m['K']):
            self.jump(np.array([self.x, m['y0'] + (s + 1) * 0.5, m['z0'] + s + 0.5 + self.U(-0.08, 0.08)]), 0.26, 'air',
                      0.04 if s == 0 else 0.0, 0.05)
        self.run_to(m['z1'] - 0.3)
        return 'ok'

    def m_ladder(self, mi, m):
        zw, H, y = m['zw'], m['H'], m['y0']
        self.run_to(zw - 0.33)
        vcl = (1.7 + 0.8 * self.skill) * self.U(0.9, 1.1)
        top_feet = y + H - 0.98
        out = self.decide(0.09, 0.0)
        if out == 'fail':
            hs = y + self.U(0.6, max(0.7, H - 1.3))
            self._act('climb', (hs - y) / vcl, p0=self.p.copy(), p1=np.array([self.x, hs, zw - 0.33]), yref=y, vcl=vcl)
            self.p = np.array([self.x, hs, zw - 0.33])
            v0 = np.array([0.0, 0.8, -1.25])
            T = (v0[1] + math.sqrt(v0[1] ** 2 + 2 * G * (hs - y))) / G
            p1 = self.p + v0 * T + np.array([0.0, -0.5 * G * T * T, 0.0])
            p1[1] = y
            self.ev.append((self.t, 'slip', self.p.copy(), None))
            self._act('ladderfall', T, p0=self.p.copy(), v0=v0, p1=p1.copy(), yref=y)
            self.p = p1
            self.ev.append((self.t, 'thud', self.p.copy(), None))
            self.stand(0.45, 'lie')
            self.stand(0.55, 'getup')
            self.run_to(zw - 0.33, v=1.6, gait='walk')
            self.mod_fail[mi] = self.mod_fail.get(mi, 0) + 1
        y_now = self.p[1]
        self._act('climb', (top_feet - y_now) / vcl, p0=self.p.copy(), p1=np.array([self.x, top_feet, zw - 0.33]), yref=y, vcl=vcl)
        self.p = np.array([self.x, top_feet, zw - 0.33])
        self._act('mantle', 0.5, p0=self.p.copy(), p1=np.array([self.x, y + H, zw + 0.35]), yref=y)
        self.p = np.array([self.x, y + H, zw + 0.35])
        self.soff += H
        self.stand(0.08, 'land', depth=0.6)
        self.run_to(m['z1'] - 0.3)
        return 'ok'

    def m_zigzag(self, mi, m):
        for j, (ox, zc, top) in enumerate(m['led']):
            out = self.decide(0.05, 0.07)
            if out == 'fail':
                return self.jump_short(zc - 0.38, top, 0.36, crouch=0.04)
            if out == 'close':
                self.jump(np.array([self.x + ox, top, zc - 0.38 + 0.12]), 0.34, 'air', 0.04, 0.03)
                self.windmill(self.U(0.45, 0.55))
                continue
            self.jump(np.array([self.x + ox, top, zc + self.U(-0.08, 0.08)]), 0.34, 'air', 0.04, 0.06)
        self.jump(np.array([self.x, m['y1'], m['z1'] + self.U(0.45, 0.65)]), 0.32, 'air', 0.04, 0.08)
        return 'ok'

    def m_killbricks(self, mi, m):
        y = m['y0']
        for (bz, bl) in m['bricks'][self.lane]:
            out = self.decide(0.05, 0.08)
            self.run_to(bz - self.U(0.55, 0.75))
            if out == 'fail':
                self.jump(np.array([self.x, y, bz - 0.3]), 0.2, 'air', 0.0, 0.0)
                self.zap()
                return 'zapped'
            apex = 0.4 + (0.2 if out == 'close' else self.U(0.42, 0.58))
            a = self.jump(np.array([self.x, y, bz + bl + self.U(0.45, 0.65)]), apex, 'air', 0.0, 0.06)
            if out == 'close':
                self.ev.append(((a['t0'] + a['t1']) / 2, 'close', a['p0'].copy(), 'brick'))
        self.run_to(m['z1'] - 0.3)
        return 'ok'

    def m_final(self, mi, m):
        if m.get('tramp'):
            return self._tramp(mi, m, final=True)
        self.run_to(m['z0'] - 0.3, v=self.vcur * 1.05)
        out = self.decide(0.09, 0.14)
        a0 = len(self.acts)
        res = self._landing(out, m['z1'], m['y1'], m['z1'] + self.U(0.8, 1.25), apex=self.U(1.1, 1.4), crouch=0.08,
                            land=0.16, depth=1.25)
        ja = [a for a in self.acts[a0:] if a['k'] == 'jump']
        if ja:
            self.final_jump = (ja[0]['t0'], ja[0]['t1'], out)
        return res

    def m_finish(self, mi, m):
        self.run_to(m['zl'])
        self.finish_t = self.t
        self.ev.append((self.t, 'finish', self.p.copy(), None))
        self.run_to(m['zl'] + self.U(2.4, 3.4), v=2.6)
        return 'done'

    # ------------------------------------------------------------------ main loop
    def run(self, t_max=75.0):
        mods = self.c['mods']
        mi = 0
        while mi < len(mods) and self.t < t_max:
            m = mods[mi]
            self.mi = mi
            self.ndec = 0
            self.vcur = self.v0 * self.U(0.93, 1.05)
            res = getattr(self, 'm_' + m['kind'])(mi, m)
            if res in ('fell', 'zapped'):
                if self.rising:
                    self.out = True
                    self.out_t = self.t
                    break
                self.respawn(zapped=(res == 'zapped'))
                mi = self.cp_mi
                continue
            if res == 'done':
                break
            mi += 1
        if self.t < t_max + 5:
            if self.finish_t is not None:
                self.stand(t_max + 5 - self.t, 'celebrate')
            elif self.out:
                self._act('hidden', t_max + 5 - self.t, p=self.p.copy(), sfix=self.s())
            else:
                self.stand(t_max + 5 - self.t, 'idle')
        return self


def ride_pos(course, ride, t, p):
    kind, mi, off = ride
    m = course['mods'][mi]
    if kind == 'ferry':
        return np.array([p[0], m['y0'], ferry_z(m, t) + off])
    return np.array([p[0], lift_y(m, t), m['zl0'] + off])


# ---------------------------------------------------------------------- progress (coarse, for the director)
def progress_at(r, ts):
    """progress s and 'finished' flag of runner r at times ts (array)"""
    acts = r.acts
    t0 = np.array([a['t0'] for a in acts])
    out = np.zeros(len(ts))
    for n, t in enumerate(ts):
        i = max(0, int(np.searchsorted(t0, t, side='right')) - 1)
        a = acts[i]
        out[n] = act_s(a, t, act_pos(a, t, r.c)[0])
    return out


def act_pos(a, t, course):
    """position (and an 'airborne' flag) of action a at time t"""
    k = a['k']
    u = min(1.0, max(0.0, (t - a['t0']) / max(1e-6, a['t1'] - a['t0'])))
    if k in ('run', 'trip', 'slide', 'climb'):
        return a['p0'] + (a['p1'] - a['p0']) * u, False
    if k == 'jump':
        tau = t - a['t0']
        if a.get('cut'):
            tau = min(tau, a['t1'] - a['t0'])
        p = a['p0'] + (a['p1'] - a['p0']) * u
        p = p.copy()
        y = a['p0'][1] + a['vy'] * tau - 0.5 * G * tau * tau
        if not a.get('cut'):
            # exact end point (the parabola ends on p1)
            y = y + (a['p1'][1] - (a['p0'][1] + a['vy'] * (a['t1'] - a['t0']) - 0.5 * G * (a['t1'] - a['t0']) ** 2)) * u
        p[1] = y
        return p, True
    if k in ('fall', 'ladderfall'):
        tau = min(t, a['t1']) - a['t0']
        p = a['p0'] + a['v0'] * tau + np.array([0.0, -0.5 * G * tau * tau, 0.0])
        if k == 'ladderfall':
            p[1] = max(p[1], a['p1'][1])
        return p, True
    if k == 'mantle':
        e = u * u * (3 - 2 * u)
        p = a['p0'] + (a['p1'] - a['p0']) * np.array([1.0, 1.0, 1.0]) * e
        p = p.copy()
        p[1] = a['p0'][1] + (a['p1'][1] - a['p0'][1]) * min(1.0, u * 1.6)
        p[2] = a['p0'][2] + (a['p1'][2] - a['p0'][2]) * max(0.0, (u - 0.35) / 0.65)
        return p, False
    if k == 'stand' and a.get('ride') is not None:
        return ride_pos(course, a['ride'], t, a['p']), False
    return a['p'], False


def act_s(a, t, p):
    if 'sfix' in a:
        return a['sfix']
    s = float(p[2] + a['soff'])
    if a.get('yref') is not None:
        s += float(p[1] - a['yref'])
    return s


# ---------------------------------------------------------------------- per-frame sampling
BLEND = {('stand', 'jump'): 0.05, ('run', 'jump'): 0.07, ('jump', 'stand'): 0.03, ('jump', 'run'): 0.1,
         ('climb', 'mantle'): 0.05, ('stand', 'run'): 0.14}


def _pose_of(a, t, phase, v, seed, celebrate):
    """pose dict, snap mode, expression name, state code for action a at time t"""
    k = a['k']
    tl = t - a['t0']
    D = max(1e-6, a['t1'] - a['t0'])
    u = min(1.0, max(0.0, tl / D))
    if k == 'run':
        g = a.get('gait', 'run')
        if g == 'run':
            return PZ.p_run(phase, v), 'nosink', ('determined' if seed % 3 else 'happy'), ST_RUN
        if g == 'bal':
            return PZ.p_walk(phase, v, 1.0, t + seed), 'nosink', 'shock' if (seed % 2) else 'determined', ST_RUN
        return PZ.p_walk(phase, v, 0.0, t), 'nosink', 'neutral', ST_RUN
    if k == 'jump':
        star = a.get('air') == 'star'
        kk = u if not a.get('cut') else u * 0.5
        return PZ.p_air(kk, star), 'feet', ('laugh' if star else 'happy'), ST_AIR
    if k == 'fall':
        if a.get('pose') == 'tumble':
            return PZ.p_tumble(tl, 1.0 if seed % 2 else -1.0), 'pivot', 'scream', ST_FALL
        return PZ.p_fall(tl), 'pivot', ('scream' if seed % 2 else 'scared'), ST_FALL
    if k == 'climb':
        return PZ.p_climb(tl * a.get('vcl', 2.0) / 0.75 + 0.25), 'none', 'determined', ST_CLIMB
    if k == 'mantle':
        return PZ.p_mantle(u), 'none', 'determined', ST_CLIMB
    if k == 'trip':
        return PZ.p_trip(u), 'all', 'shock', ST_FALL
    if k == 'slide':
        return PZ.p_lie_front(tl), 'all', 'scream', ST_FALL
    if k == 'ladderfall':
        return PZ.p_lie_back(min(1.0, u * 1.4)), 'all', 'scared', ST_FALL
    if k == 'hidden':
        return PZ.p_idle(t), 'feet', 'happy', ST_HIDDEN
    if k == 'respawn':
        return PZ.p_idle(t, seed), 'feet', 'happy_closed', ST_STAND
    pose = a.get('pose', 'idle')
    if pose == 'idle':
        return PZ.p_idle(t, seed), 'feet', 'happy', ST_STAND
    if pose == 'wait':
        return PZ.p_wait(t, seed), 'feet', 'determined', ST_STAND
    if pose == 'ride':
        return PZ.p_ride(t, seed), 'feet', 'happy', ST_STAND
    if pose == 'look':
        return PZ.p_look_down(tl), 'feet', 'shock', ST_STAND
    if pose == 'crouch':
        kk = a.get('ck', 1.0)
        return PZ.p_crouch(min(1.0, u * 1.6) * kk), 'feet', 'determined', ST_STAND
    if pose == 'land':
        return PZ.p_land(u, a.get('depth', 1.0)), 'feet', 'happy', ST_STAND
    if pose == 'windmill':
        return PZ.p_windmill(tl), 'feet', 'shock', ST_STAND
    if pose == 'zap':
        return PZ.p_zap(tl), 'feet', 'shock', ST_ZAP
    if pose == 'lie':
        return PZ.p_lie_back(1.0), 'all', 'dead', ST_FALL
    if pose == 'getup':
        return PZ.p_getup(u), 'all' if u < 0.4 else 'feet', 'sad' if False else 'neutral', ST_STAND
    if pose == 'panic':
        return PZ.p_panic(tl), 'nosink', 'scream', ST_ZAP
    if pose == 'celebrate':
        c = celebrate
        if c == 1:
            return PZ.p_dance(tl + seed), 'feet', 'laugh', ST_DONE
        if c in (2, 3):
            return PZ.p_cheer(tl, seed), 'feet', 'cheer', ST_DONE
        return (PZ.p_wave(tl) if seed % 2 else PZ.p_cheer(tl, seed)), 'feet', 'happy', ST_DONE
    return PZ.p_idle(t, seed), 'feet', 'happy', ST_STAND


def _yaw_target(a, cur, t):
    k = a['k']
    if k in ('run', 'jump'):
        d = a['p1'] - a['p0']
        if math.hypot(d[0], d[2]) > 0.05 and not (k == 'run' and a.get('vrel', 0) > 0 and d[2] < 0):
            return math.atan2(d[0], d[2])
        return 0.0
    if k in ('climb', 'mantle', 'respawn'):
        return 0.0
    if k == 'stand' and a.get('pose') == 'celebrate':
        return 0.0
    return cur


def sample(r, F, celebrate_rank=0, lava_fn=None):
    """per-frame recording of runner r (F frames at 30 fps)"""
    c = r.c
    pos = np.zeros((F, 3), np.float32)
    root = np.zeros((F, 3), np.float32)
    yaw = np.zeros(F, np.float32)
    poses = np.zeros((F, PZ.NPOSE), np.float32)
    expr = np.zeros(F, np.int8)
    vis = np.ones(F, bool)
    scale = np.ones(F, np.float32)
    tint = np.zeros(F, np.float32)
    prog = np.zeros(F, np.float32)
    state = np.zeros(F, np.int8)
    shadow = np.full(F, np.nan, np.float32)
    acts = r.acts
    ai = 0
    phase = 0.0
    yaw_cur = 0.0
    prev_end = None
    prev_off = np.zeros(3)
    off_from = None
    seed = r.i * 7 + 3
    dt = 1.0 / FPS
    for f in range(F):
        t = f * dt
        changed = False
        while ai < len(acts) - 1 and t >= acts[ai]['t1']:
            pa = acts[ai]
            pp, pm, _, _ = _pose_of(pa, pa['t1'], phase, pa.get('vrel', 1.0), seed, celebrate_rank)
            prev_end = (pa['k'], pa.get('gait'), pp)
            ai += 1
            changed = True
        a = acts[ai]
        if changed:
            off_from = prev_off.copy()
        p, air = act_pos(a, t, c)
        v = 0.0
        if a['k'] == 'run':
            v = a['vrel']
            fr = PZ.run_freq(v) if a.get('gait', 'run') == 'run' else PZ.walk_freq(v)
            phase += fr * dt
        pose, mode, ex, st = _pose_of(a, t, phase, v, seed, celebrate_rank)
        tl = t - a['t0']
        if prev_end is not None and ai > 0:
            pk, pg, pp = prev_end
            if a['k'] == 'run' and pk == 'run' and pg == a.get('gait', 'run'):
                b = 0.0
            elif a['k'] in ('hidden', 'respawn') or pk in ('hidden',):
                b = 0.0
            elif a['k'] == 'fall':
                b = 0.14
            else:
                b = BLEND.get((pk, a['k']), 0.1)
            if b > 0 and tl < b:
                pose = PZ.blend(pp, pose, tl / b)
        # root offset (ground snap / pivot)
        Ryaw = np.array([[math.cos(yaw_cur), 0, math.sin(yaw_cur)], [0, 1, 0], [-math.sin(yaw_cur), 0, math.cos(yaw_cur)]])
        if mode == 'feet':
            off = np.array([0.0, -PZ.lowest(pose, 'feet'), 0.0])
        elif mode == 'all':
            off = np.array([0.0, -PZ.lowest(pose, 'all'), 0.0])
        elif mode == 'nosink':
            off = np.array([0.0, max(0.0, -PZ.lowest(pose, 'feet')), 0.0])
        elif mode == 'pivot':
            c0 = np.array([0.0, 0.95, 0.0])
            rp = pose.get('root', (0.0, 0.0, 0.0))
            Rr = PZ.skeleton().joint_transforms({'root': rp})[0]['pelvis']
            off = Ryaw @ (c0 - Rr @ c0)
        else:
            off = np.zeros(3)
        if off_from is not None and tl < 0.12 and a['k'] not in ('respawn',):
            off = off_from + (off - off_from) * (tl / 0.12)
        prev_off = off
        # yaw
        tgt = _yaw_target(a, yaw_cur, t)
        dy = (tgt - yaw_cur + math.pi) % (2 * math.pi) - math.pi
        rate = 5.0 if (a['k'] == 'stand' and a.get('pose') == 'celebrate') else 12.0
        yaw_cur += dy * (1 - math.exp(-rate * dt))
        pos[f] = p
        root[f] = p + off
        yaw[f] = yaw_cur
        poses[f] = PZ.pack(pose)
        expr[f] = EX.get(ex, 0)
        state[f] = st
        prog[f] = act_s(a, t, p)
        if a['k'] == 'hidden':
            vis[f] = False
        if a['k'] == 'respawn':
            k = min(1.0, tl / 0.3)
            s = k - 1
            scale[f] = max(0.05, s * s * (2.7 * s + 1.7) + 1)
        if a['k'] == 'stand' and a.get('pose') == 'zap':
            tint[f] = min(1.0, tl / 0.35)
        if a['k'] in ('stand', 'run', 'respawn', 'mantle') and not (a['k'] == 'stand' and a.get('pose') in ('lie',)):
            shadow[f] = p[1]
        elif a['k'] == 'jump':
            sb = surface_below(c, float(p[0]), float(p[1]), float(p[2]), t)
            if sb is not None:
                shadow[f] = sb
        elif a['k'] in ('trip', 'slide', 'ladderfall') or (a['k'] == 'stand' and a.get('pose') == 'lie'):
            shadow[f] = a['p1'][1] if 'p1' in a else p[1]
    return {'pos': pos, 'root': root, 'yaw': yaw, 'pose': poses, 'expr': expr, 'vis': vis, 'scale': scale, 'tint': tint,
            'prog': prog, 'state': state, 'shadow': shadow}
