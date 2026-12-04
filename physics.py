"""Lightweight deterministic physics (numpy only).

SphereWorld  - balls/marbles rolling on static triangle meshes (+ moving 'kinematic' meshes), ball-ball collisions,
               contact events for sound. Use for marble races, bowling, plinko, pinball...
BoxWorld     - box rigid bodies (tower blocks, crates, debris) with ground + static AABB obstacles + rough box-box
               separation, sleeping, impulses/explosions. Use for Angry-Birds / destruction scenes.
Burst        - analytic particle bursts (sparks, confetti, debris, smoke) evaluated at any time t - no state.

Simulate everything inside Game.simulate() at a fixed step (e.g. 1/240 s), RECORD positions/rotations per video frame,
and draw from the recording in Game.frame(t). Rendering workers never re-simulate.
"""
import math
import numpy as np

from .math3d import normalize, rot_axis, orthonormalize

G = np.array([0.0, -9.81, 0.0])


# ---------------------------------------------------------------------- geometry helpers
def closest_points_on_triangles(P, A, B, C):
    """Closest point to P (3,) on each triangle (A,B,C each (m,3)). Vectorised (Ericson)."""
    ab = B - A
    ac = C - A
    ap = P[None, :] - A
    d1 = np.einsum('ij,ij->i', ab, ap)
    d2 = np.einsum('ij,ij->i', ac, ap)
    bp = P[None, :] - B
    d3 = np.einsum('ij,ij->i', ab, bp)
    d4 = np.einsum('ij,ij->i', ac, bp)
    cp = P[None, :] - C
    d5 = np.einsum('ij,ij->i', ab, cp)
    d6 = np.einsum('ij,ij->i', ac, cp)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4
    denom = 1.0 / np.maximum(va + vb + vc, 1e-18)
    v = vb * denom
    w = vc * denom
    Q = A + ab * v[:, None] + ac * w[:, None]          # interior
    # edge regions
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    t = d1 / np.where(np.abs(d1 - d3) < 1e-18, 1, d1 - d3)
    Q = np.where(m[:, None], A + ab * t[:, None], Q)
    m2 = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    t2 = d2 / np.where(np.abs(d2 - d6) < 1e-18, 1, d2 - d6)
    Q = np.where(m2[:, None], A + ac * t2[:, None], Q)
    m3 = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    t3 = (d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) < 1e-18, 1, (d4 - d3) + (d5 - d6))
    Q = np.where(m3[:, None], B + (C - B) * t3[:, None], Q)
    # vertex regions
    Q = np.where(((d1 <= 0) & (d2 <= 0))[:, None], A, Q)
    Q = np.where(((d3 >= 0) & (d4 <= d3))[:, None], B, Q)
    Q = np.where(((d6 >= 0) & (d5 <= d6))[:, None], C, Q)
    return Q


class _TriGrid:
    """Uniform spatial hash of triangles for fast sphere queries."""
    def __init__(self, A, B, C, cell=1.0):
        self.A, self.B, self.C = A, B, C
        self.cell = cell
        lo = np.minimum(np.minimum(A, B), C)
        hi = np.maximum(np.maximum(A, B), C)
        self.grid = {}
        ilo = np.floor(lo / cell).astype(int)
        ihi = np.floor(hi / cell).astype(int)
        for t in range(len(A)):
            for x in range(ilo[t, 0], ihi[t, 0] + 1):
                for y in range(ilo[t, 1], ihi[t, 1] + 1):
                    for z in range(ilo[t, 2], ihi[t, 2] + 1):
                        self.grid.setdefault((x, y, z), []).append(t)
        self._q = {}

    def query(self, p, r):
        c = self.cell
        lo = np.floor((p - r) / c).astype(int)
        hi = np.floor((p + r) / c).astype(int)
        key = (tuple(lo), tuple(hi))
        hit = self._q.get(key)
        if hit is not None:
            return hit
        s = set()
        for x in range(lo[0], hi[0] + 1):
            for y in range(lo[1], hi[1] + 1):
                for z in range(lo[2], hi[2] + 1):
                    l = self.grid.get((x, y, z))
                    if l:
                        s.update(l)
        hit = np.fromiter(s, dtype=np.int64) if s else np.zeros(0, np.int64)
        if len(self._q) > 200000:
            self._q.clear()
        self._q[key] = hit
        return hit


def mesh_world_tris(mesh, pos=(0, 0, 0), R=None, scale=1.0):
    R = np.eye(3) if R is None else np.asarray(R)
    V = (mesh.V * np.asarray(scale, np.float64)) @ R.T + np.asarray(pos, np.float64)
    return V[mesh.F[:, 0]], V[mesh.F[:, 1]], V[mesh.F[:, 2]]


# ---------------------------------------------------------------------- spheres
class SphereWorld:
    def __init__(self, gravity=G, restitution=0.35, friction=0.25, rolling_drag=0.08, air_drag=0.03, ball_restitution=0.6):
        """rolling_drag / air_drag are per-second velocity loss rates (0.08 = lose ~8%/s while rolling)."""
        self.g = np.asarray(gravity, np.float64)
        self.e = restitution
        self.mu = friction
        self.roll = rolling_drag
        self.air = air_drag
        self.eb = ball_restitution
        self.static = []          # list of _TriGrid
        self.kinematic = []       # list of dict(A, B, C (local), pose_fn(t)->(R, p), cell grid)
        self.pos = np.zeros((0, 3))
        self.vel = np.zeros((0, 3))
        self.rad = np.zeros(0)
        self.rot = []             # 3x3 per ball (visual rolling)
        self.active = np.zeros(0, bool)
        self.t = 0.0
        self.events = []          # (t, 'hit'|'ball', strength 0..1, position, ball index)
        self.boosts = []          # (box_lo, box_hi, accel vector) zones

    def add_static_mesh(self, mesh, pos=(0, 0, 0), R=None, scale=1.0, cell=1.0):
        A, B, C = mesh_world_tris(mesh, pos, R, scale)
        self.static.append(_TriGrid(A, B, C, cell))

    def add_kinematic_mesh(self, mesh, pose_fn, cell=1.0):
        """pose_fn(t) -> (R 3x3, p (3,)) - e.g. a spinning bar. Collisions include the surface velocity."""
        A, B, C = mesh_world_tris(mesh)
        rad = float(np.max(np.linalg.norm(np.concatenate([A, B, C]), axis=1))) if len(A) else 0.0
        self.kinematic.append({'grid': _TriGrid(A, B, C, cell), 'pose': pose_fn, 'rad': rad})

    def add_boost(self, lo, hi, accel):
        self.boosts.append((np.asarray(lo, float), np.asarray(hi, float), np.asarray(accel, float)))

    def add_ball(self, p, r=0.3, v=(0, 0, 0)):
        self.pos = np.vstack([self.pos, np.asarray(p, np.float64)[None]])
        self.vel = np.vstack([self.vel, np.asarray(v, np.float64)[None]])
        self.rad = np.append(self.rad, r)
        self.rot.append(np.eye(3))
        self.active = np.append(self.active, True)
        return len(self.rad) - 1

    def _collide_tris(self, i, A, B, C, cand, surf_vel=None):
        p, r = self.pos[i], self.rad[i]
        if len(cand) == 0:
            return None
        Q = closest_points_on_triangles(p, A[cand], B[cand], C[cand])
        d = p[None, :] - Q
        dist = np.linalg.norm(d, axis=1)
        hit = dist < r
        if not hit.any():
            return None
        best_n = None
        for k in np.where(hit)[0][np.argsort(dist[hit])][:3]:
            dd = dist[k]
            n = d[k] / dd if dd > 1e-9 else np.array([0, 1.0, 0])
            pen = r - dd
            self.pos[i] += n * pen
            vrel = self.vel[i] - (surf_vel(Q[k]) if surf_vel else 0)
            vn = float(vrel @ n)
            if vn < 0:
                imp = -(1 + self.e) * vn
                vt = vrel - vn * n
                vtl = np.linalg.norm(vt)
                fr = min(vtl, self.mu * imp * 0.3) if vtl > 1e-9 else 0.0
                newrel = vrel + imp * n - (vt / vtl * fr if vtl > 1e-9 else 0)
                self.vel[i] = newrel + (surf_vel(Q[k]) if surf_vel else 0)
                if -vn > 0.6:
                    self.events.append((self.t, 'hit', min(1.0, -vn / 8.0), p.copy(), i))
            best_n = n
        return best_n

    def step(self, dt):
        n = len(self.rad)
        if n == 0:
            self.t += dt
            return
        act = self.active
        self.vel[act] += self.g * dt
        for lo, hi, acc in self.boosts:
            inside = act & np.all((self.pos >= lo) & (self.pos <= hi), axis=1)
            self.vel[inside] += acc * dt
        self.vel[act] *= math.exp(-self.air * dt)
        self.pos[act] += self.vel[act] * dt
        contact_n = [None] * n
        poses = [(kin,) + tuple(kin['pose'](self.t)) + tuple(kin['pose'](self.t + 1e-3)) for kin in self.kinematic]
        for i in np.where(act)[0]:
            for grid in self.static:
                cand = grid.query(self.pos[i], self.rad[i])
                nn = self._collide_tris(i, grid.A, grid.B, grid.C, cand)
                if nn is not None:
                    contact_n[i] = nn
            for kin, R, pp, R2, pp2 in poses:
                # far from this moving object -> skip (cheap bounding-sphere test)
                if np.sum((self.pos[i] - pp) ** 2) > (kin['rad'] + self.rad[i] + 0.05) ** 2:
                    continue
                # query in local space
                grid = kin['grid']
                pl = (self.pos[i] - pp) @ R
                cand = grid.query(pl, self.rad[i])
                if len(cand) == 0:
                    continue
                A = grid.A[cand] @ R.T + pp
                B = grid.B[cand] @ R.T + pp
                C = grid.C[cand] @ R.T + pp

                def sv(q, R=R, pp=pp, R2=R2, pp2=pp2):
                    ql = (q - pp) @ R
                    return ((ql @ R2.T + pp2) - q) / 1e-3
                nn = self._collide_tris(i, A, B, C, np.arange(len(cand)), sv)
                if nn is not None:
                    contact_n[i] = nn
        # ball-ball
        idx = np.where(act)[0]
        if len(idx) > 1:
            P = self.pos[idx]
            D = P[:, None, :] - P[None, :, :]
            dist = np.linalg.norm(D, axis=2)
            rr = self.rad[idx][:, None] + self.rad[idx][None, :]
            ii, jj = np.where(np.triu(dist < rr, 1))
            for a, b in zip(ii, jj):
                ia, ib = idx[a], idx[b]
                dd = max(dist[a, b], 1e-9)
                nrm = D[a, b] / dd
                pen = rr[a, b] - dd
                self.pos[ia] += nrm * pen / 2
                self.pos[ib] -= nrm * pen / 2
                vr = float((self.vel[ia] - self.vel[ib]) @ nrm)
                if vr < 0:
                    j = -(1 + self.eb) * vr / 2
                    self.vel[ia] += j * nrm
                    self.vel[ib] -= j * nrm
                    if -vr > 0.8:
                        self.events.append((self.t, 'ball', min(1.0, -vr / 6.0), self.pos[ia].copy(), ia))
        # rolling spin + rolling resistance
        for i in idx:
            nn = contact_n[i]
            v = self.vel[i]
            if nn is not None:
                w = np.cross(nn, v) / self.rad[i]
                self.vel[i] = v * math.exp(-self.roll * dt)
            else:
                w = np.zeros(3)
            wl = np.linalg.norm(w)
            if wl > 1e-6:
                self.rot[i] = rot_axis(w / wl, wl * dt) @ self.rot[i]
        self.t += dt

    def run(self, duration, dt=1 / 240, record_fps=30, on_step=None):
        """Simulate and return recordings: pos (frames, n, 3), rot (frames, n, 3, 3)."""
        frames = int(round(duration * record_fps))
        sub = max(1, int(round(1 / (dt * record_fps))))
        P = np.zeros((frames, len(self.rad), 3))
        Rr = np.zeros((frames, len(self.rad), 3, 3))
        for f in range(frames):
            for _ in range(sub):
                if on_step:
                    on_step(self)
                self.step(1 / (record_fps * sub))
            P[f] = self.pos
            for i in range(len(self.rad)):
                if f % 15 == 0:
                    self.rot[i] = orthonormalize(self.rot[i])
                Rr[f, i] = self.rot[i]
        return P, Rr


# ---------------------------------------------------------------------- boxes
class BoxWorld:
    """Box rigid bodies with a ground plane, static axis-aligned walls and simple box-box separation.
    Good enough for toppling towers, flying crates and debris piles - not an engineering simulator."""

    def __init__(self, gravity=G, ground_y=0.0, restitution=0.25, friction=0.6):
        self.g = np.asarray(gravity, np.float64)
        self.ground_y = ground_y
        self.e = restitution
        self.mu = friction
        self.pos, self.vel, self.R, self.w, self.size, self.mass, self.asleep = [], [], [], [], [], [], []
        self.walls = []        # (lo, hi) static AABBs
        self.t = 0.0
        self.events = []

    def add_box(self, p, size=(1, 1, 1), v=(0, 0, 0), R=None, w=(0, 0, 0), mass=None, asleep=False):
        s = np.asarray(size, np.float64)
        self.pos.append(np.asarray(p, np.float64))
        self.vel.append(np.asarray(v, np.float64))
        self.R.append(np.eye(3) if R is None else np.asarray(R, np.float64))
        self.w.append(np.asarray(w, np.float64))
        self.size.append(s)
        self.mass.append(mass if mass is not None else float(np.prod(s)) * 500)
        self.asleep.append(asleep)
        return len(self.pos) - 1

    def add_wall(self, lo, hi):
        self.walls.append((np.asarray(lo, float), np.asarray(hi, float)))

    def impulse(self, i, J, at=None):
        self.asleep[i] = False
        self.vel[i] = self.vel[i] + np.asarray(J) / self.mass[i]
        if at is not None:
            r = np.asarray(at) - self.pos[i]
            I = self.mass[i] * (self.size[i] ** 2).sum() / 12
            self.w[i] = self.w[i] + np.cross(r, J) / I

    def explode(self, center, strength=20.0, radius=5.0, up=0.4):
        c = np.asarray(center, np.float64)
        for i in range(len(self.pos)):
            d = self.pos[i] - c
            L = np.linalg.norm(d)
            if L < radius:
                f = strength * (1 - L / radius)
                dirn = normalize(d + np.array([0, up * max(L, 0.5), 0]))
                self.asleep[i] = False
                self.vel[i] = self.vel[i] + dirn * f
                self.w[i] = self.w[i] + np.random.default_rng(i).normal(0, f * 0.4, 3)

    def _corners(self, i):
        h = self.size[i] / 2
        c = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]) * h
        return c @ self.R[i].T + self.pos[i]

    def step(self, dt):
        n = len(self.pos)
        for i in range(n):
            if self.asleep[i]:
                continue
            self.vel[i] = self.vel[i] + self.g * dt
            self.pos[i] = self.pos[i] + self.vel[i] * dt
            wl = np.linalg.norm(self.w[i])
            if wl > 1e-9:
                self.R[i] = rot_axis(self.w[i] / wl, wl * dt) @ self.R[i]
            # ground contact via corners
            C = self._corners(i)
            low = C[:, 1] < self.ground_y
            if low.any():
                depth = self.ground_y - C[:, 1].min()
                self.pos[i][1] += depth
                if self.vel[i][1] < -1.5:
                    self.events.append((self.t, 'hit', min(1.0, -self.vel[i][1] / 10), self.pos[i].copy(), i))
                if self.vel[i][1] < 0:
                    self.vel[i][1] = -self.vel[i][1] * self.e
                self.vel[i][0] *= (1 - self.mu * dt * 8)
                self.vel[i][2] *= (1 - self.mu * dt * 8)
                # torque towards resting flat: rotate about the lowest contact
                cp = C[low].mean(0)
                r = cp - self.pos[i]
                torque = np.cross(r, np.array([0, 1.0, 0])) * 9.0
                self.w[i] = self.w[i] * (1 - 6 * dt) + torque * dt
            for lo, hi in self.walls:
                p = self.pos[i]
                hs = self.size[i].max() / 2
                if np.all(p + hs > lo) and np.all(p - hs < hi):
                    # push out along the smallest penetration axis
                    pen_lo = (p + hs) - lo
                    pen_hi = hi - (p - hs)
                    pen = np.minimum(pen_lo, pen_hi)
                    ax = int(np.argmin(pen))
                    s = -1 if pen_lo[ax] < pen_hi[ax] else 1
                    self.pos[i][ax] += s * pen[ax]
                    if self.vel[i][ax] * s < 0:
                        self.vel[i][ax] = -self.vel[i][ax] * self.e
        # box-box: sphere-ish separation using the smallest half extent (keeps stacks stable-ish)
        P = np.array(self.pos) if n else np.zeros((0, 3))
        if n > 1:
            rad = np.array([s.min() / 2 * 0.98 for s in self.size])
            D = P[:, None, :] - P[None, :, :]
            dist = np.linalg.norm(D, axis=2)
            rr = rad[:, None] + rad[None, :]
            ii, jj = np.where(np.triu(dist < rr, 1))
            for a, b in zip(ii, jj):
                if self.asleep[a] and self.asleep[b]:
                    continue
                dd = max(dist[a, b], 1e-9)
                nrm = D[a, b] / dd
                pen = rr[a, b] - dd
                ma, mb = self.mass[a], self.mass[b]
                wa = 0.0 if self.asleep[a] else mb / (ma + mb)
                wb = 0.0 if self.asleep[b] else ma / (ma + mb)
                if wa + wb == 0:
                    continue
                k = 1.0 / (wa + wb)
                self.pos[a] = self.pos[a] + nrm * pen * wa * k
                self.pos[b] = self.pos[b] - nrm * pen * wb * k
                vr = float((self.vel[a] - self.vel[b]) @ nrm)
                if vr < 0:
                    j = -(1 + self.e) * vr
                    if self.asleep[b] and j > 2.0:
                        self.asleep[b] = False
                    if self.asleep[a] and j > 2.0:
                        self.asleep[a] = False
                    self.vel[a] = self.vel[a] + nrm * j * wa
                    self.vel[b] = self.vel[b] - nrm * j * wb
                    if j > 3:
                        self.events.append((self.t, 'hit', min(1.0, j / 15), self.pos[a].copy(), a))
        # sleep slow boxes resting on something
        for i in range(n):
            if not self.asleep[i] and np.linalg.norm(self.vel[i]) < 0.05 and np.linalg.norm(self.w[i]) < 0.08 and self.t > 0.5:
                self.asleep[i] = True
                self.vel[i] = np.zeros(3)
                self.w[i] = np.zeros(3)
        self.t += dt

    def run(self, duration, record_fps=30, sub=8, on_step=None):
        frames = int(round(duration * record_fps))
        n = len(self.pos)
        P = np.zeros((frames, n, 3))
        Rr = np.zeros((frames, n, 3, 3))
        for f in range(frames):
            for _ in range(sub):
                if on_step:
                    on_step(self)
                self.step(1 / (record_fps * sub))
            P[f] = np.array(self.pos)
            Rr[f] = np.array(self.R)
        return P, Rr


# ---------------------------------------------------------------------- analytic particles
class Burst:
    """Particles emitted at t0 from `pos`. Evaluate with .state(t) -> (positions (n,3), alive mask, age).
    Bounce on floor_y once (lose energy). Deterministic by seed."""

    def __init__(self, t0, pos, n=40, speed=6.0, spread=1.0, up=0.6, gravity=9.81, life=1.6, seed=0, floor_y=0.0,
                 colors=((255, 200, 60), (255, 120, 40), (255, 240, 200)), size=0.12, kind='cube', drag=0.6):
        rng = np.random.default_rng(seed)
        self.t0, self.n, self.life, self.g, self.floor = t0, n, life, gravity, floor_y
        self.p0 = np.asarray(pos, np.float64)
        d = rng.normal(0, 1, (n, 3))
        d = normalize(d)
        d[:, 1] = np.abs(d[:, 1]) * up + d[:, 1] * (1 - up)
        d = normalize(d * np.array([spread, 1.0, spread]))
        self.v0 = d * speed * rng.uniform(0.5, 1.0, (n, 1))
        self.colors = np.asarray(colors, np.float64)[rng.integers(0, len(colors), n)]
        self.size = size * rng.uniform(0.6, 1.3, n)
        self.spin = rng.normal(0, 8, (n, 3))
        self.lifes = life * rng.uniform(0.6, 1.0, n)
        self.kind = kind
        self.drag = drag

    def state(self, t):
        a = t - self.t0
        if a < 0:
            return None, None, a
        k = self.drag
        # exponential drag on velocity: x = v0 (1-e^{-kt})/k ; gravity term approximated
        f = (1 - math.exp(-k * a)) / k if k > 0 else a
        P = self.p0 + self.v0 * f
        P[:, 1] -= 0.5 * self.g * a * a * (0.85 if k > 0 else 1.0)
        below = P[:, 1] < self.floor + self.size / 2
        P[below, 1] = self.floor + self.size[below] / 2
        alive = a < self.lifes
        return P, alive, a

    def mesh_obj(self, t, unlit=True):
        """All alive particles as one Obj made of small cubes (or flat quads for kind='confetti')."""
        from .mesh import Mesh
        from .scene import Obj
        P, alive, a = self.state(t)
        if P is None or not alive.any():
            return None
        idx = np.where(alive)[0]
        fade = np.clip(1 - a / self.lifes[idx], 0, 1)
        s = self.size[idx] * (0.4 + 0.6 * fade)
        cube = np.array([[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)])
        cf = np.array([[4, 5, 7], [4, 7, 6], [1, 0, 2], [1, 2, 3], [5, 1, 3], [5, 3, 7], [0, 4, 6], [0, 6, 2], [6, 7, 3], [6, 3, 2], [0, 1, 5], [0, 5, 4]])
        if self.kind == 'confetti':
            cube = np.array([[-.5, 0, -.5], [.5, 0, -.5], [.5, 0, .5], [-.5, 0, .5]])
            cf = np.array([[0, 2, 1], [0, 3, 2]])
        nv, nf = len(cube), len(cf)
        V = np.zeros((len(idx) * nv, 3))
        F = np.zeros((len(idx) * nf, 3), np.int32)
        C = np.zeros((len(idx) * nf, 3), np.float32)
        for k, i in enumerate(idx):
            ang = self.spin[i] * a
            Rk = rot_axis(normalize(self.spin[i]), np.linalg.norm(ang)) if np.linalg.norm(ang) > 1e-6 else np.eye(3)
            V[k * nv:(k + 1) * nv] = (cube * s[k]) @ Rk.T + P[i]
            F[k * nf:(k + 1) * nf] = cf + k * nv
            C[k * nf:(k + 1) * nf] = self.colors[i] / 255.0
        m = Mesh(V, F, C, E=np.full(len(F), unlit))
        return Obj(m, outline=False, shadow=False, double=self.kind == 'confetti')

    def sprites(self, t, color=(120, 120, 120), alpha=0.5, grow=2.0, kind='soft'):
        """Same particles drawn as soft translucent sprites (smoke, dust, magic)."""
        from .scene import Sprite
        P, alive, a = self.state(t)
        if P is None:
            return []
        out = []
        for i in np.where(alive)[0]:
            fade = max(0.0, 1 - a / self.lifes[i])
            out.append(Sprite(P[i], radius=self.size[i] * (1 + grow * a), color=color, alpha=alpha * fade, kind=kind))
        return out
