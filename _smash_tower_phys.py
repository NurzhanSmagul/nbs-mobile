"""Rigid box / sphere physics for Tower Smash 3D (local helper of games/smash_tower.py, numpy only).

Why not nbs3d.physics.BoxWorld: its box-box contact is sphere based (blocks sink into each other at the corners) and a
sleeping block never notices that the block under it was blasted away (the upper half of a tower keeps floating).
This module gives:
  * exact OBB-OBB contact manifolds (SAT + reference/incident face clipping, edge-edge contacts), OBB-sphere, ground
  * a vectorised projected-Jacobi impulse solver with mass splitting (stable stacking without Python loops over contacts),
    warm starting, Coulomb friction, restitution and speculative contacts (the fast cannonball never tunnels)
  * bottom-up sleeping + support tracking: a sleeping block wakes up as soon as a block it rests on moves away,
    and fast impacts wake sleeping blocks before the solver runs (so a hit block reacts in the same step)
Deterministic (no random state), Python 3.8+.
"""
import math
import numpy as np

GROUND = -1
_EYE = np.eye(3)


def _cross(a, b):
    return np.stack([a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1],
                     a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2],
                     a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]], -1)


def _dot(a, b):
    return np.einsum('ij,ij->i', a, b)


def mat_to_quat(R):
    """(n,3,3) rotation matrices -> (n,4) quaternions (w, x, y, z), w >= 0"""
    R = np.asarray(R, np.float64).reshape(-1, 3, 3)
    n = len(R)
    q = np.zeros((n, 4))
    tr = R[:, 0, 0] + R[:, 1, 1] + R[:, 2, 2]
    # four branches (numerically stable)
    a = tr > 0
    s = np.sqrt(np.maximum(tr + 1.0, 1e-12)) * 2
    q[a, 0] = 0.25 * s[a]
    q[a, 1] = (R[a, 2, 1] - R[a, 1, 2]) / s[a]
    q[a, 2] = (R[a, 0, 2] - R[a, 2, 0]) / s[a]
    q[a, 3] = (R[a, 1, 0] - R[a, 0, 1]) / s[a]
    b = ~a & (R[:, 0, 0] > R[:, 1, 1]) & (R[:, 0, 0] > R[:, 2, 2])
    s = np.sqrt(np.maximum(1.0 + R[:, 0, 0] - R[:, 1, 1] - R[:, 2, 2], 1e-12)) * 2
    q[b, 0] = (R[b, 2, 1] - R[b, 1, 2]) / s[b]
    q[b, 1] = 0.25 * s[b]
    q[b, 2] = (R[b, 0, 1] + R[b, 1, 0]) / s[b]
    q[b, 3] = (R[b, 0, 2] + R[b, 2, 0]) / s[b]
    c = ~a & ~b & (R[:, 1, 1] > R[:, 2, 2])
    s = np.sqrt(np.maximum(1.0 + R[:, 1, 1] - R[:, 0, 0] - R[:, 2, 2], 1e-12)) * 2
    q[c, 0] = (R[c, 0, 2] - R[c, 2, 0]) / s[c]
    q[c, 1] = (R[c, 0, 1] + R[c, 1, 0]) / s[c]
    q[c, 2] = 0.25 * s[c]
    q[c, 3] = (R[c, 1, 2] + R[c, 2, 1]) / s[c]
    d = ~a & ~b & ~c
    s = np.sqrt(np.maximum(1.0 + R[:, 2, 2] - R[:, 0, 0] - R[:, 1, 1], 1e-12)) * 2
    q[d, 0] = (R[d, 1, 0] - R[d, 0, 1]) / s[d]
    q[d, 1] = (R[d, 0, 2] + R[d, 2, 0]) / s[d]
    q[d, 2] = (R[d, 1, 2] + R[d, 2, 1]) / s[d]
    q[d, 3] = 0.25 * s[d]
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    q[q[:, 0] < 0] *= -1
    return q


def quat_to_mat(q):
    q = np.asarray(q, np.float64).reshape(-1, 4)
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    R = np.empty((len(q), 3, 3))
    R[:, 0, 0] = 1 - 2 * (y * y + z * z)
    R[:, 0, 1] = 2 * (x * y - z * w)
    R[:, 0, 2] = 2 * (x * z + y * w)
    R[:, 1, 0] = 2 * (x * y + z * w)
    R[:, 1, 1] = 1 - 2 * (x * x + z * z)
    R[:, 1, 2] = 2 * (y * z - x * w)
    R[:, 2, 0] = 2 * (x * z - y * w)
    R[:, 2, 1] = 2 * (y * z + x * w)
    R[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return R


def quat_slerp_lin(q0, q1, k):
    """cheap nlerp of quaternion arrays (n,4) (shortest path)"""
    q1 = np.where((np.sum(q0 * q1, axis=1) < 0)[:, None], -q1, q1)
    q = q0 * (1 - k) + q1 * k
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)


# ---------------------------------------------------------------------- narrow phase
_QS = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]], np.float64)      # quad corner signs, in order around the quad


def box_box(xa, Ra, ha, xb, Rb, hb, margin):
    """Contacts between boxes A[p] and B[p]. All inputs (P, ...); margin (P,) speculative distance.
    Returns n (P,3) unit normal pointing from A to B, pts (P,4,3), depth (P,4) (>0 = overlap), valid (P,4), feat (P,4)."""
    P = len(xa)
    T = xb - xa
    C = np.einsum('pki,pkj->pij', Ra, Rb)                 # C[i, j] = A_i . B_j
    AC = np.abs(C) + 1e-7
    ta = np.einsum('pki,pk->pi', Ra, T)
    tb = np.einsum('pkj,pk->pj', Rb, T)
    sA = np.abs(ta) - ha - np.einsum('pij,pj->pi', AC, hb)
    sB = np.abs(tb) - hb - np.einsum('pij,pi->pj', AC, ha)
    sE = np.empty((P, 9))
    for i in range(3):
        i1, i2 = (i + 1) % 3, (i + 2) % 3
        for j in range(3):
            j1, j2 = (j + 1) % 3, (j + 2) % 3
            ra = ha[:, i1] * AC[:, i2, j] + ha[:, i2] * AC[:, i1, j]
            rb = hb[:, j1] * AC[:, i, j2] + hb[:, j2] * AC[:, i, j1]
            dist = np.abs(ta[:, i2] * C[:, i1, j] - ta[:, i1] * C[:, i2, j])
            L = np.sqrt(np.maximum(1.0 - C[:, i, j] ** 2, 0.0))
            sE[:, i * 3 + j] = np.where(L > 0.02, (dist - ra - rb) / np.maximum(L, 0.02), -1e9)
    sF = np.concatenate([sA, sB], 1)
    fbest = np.argmax(sF, 1)
    fs = sF[np.arange(P), fbest]
    ebest = np.argmax(sE, 1)
    es = sE[np.arange(P), ebest]
    use_edge = es > fs + 0.012 + 0.05 * np.abs(fs)
    sep = np.where(use_edge, es, fs)
    hit = sep < margin
    ar = np.arange(P)
    # ---------------------------------------------------------------- face contacts
    refA = fbest < 3
    k = fbest % 3
    xr = np.where(refA[:, None], xa, xb)
    Rr = np.where(refA[:, None, None], Ra, Rb)
    hr = np.where(refA[:, None], ha, hb)
    xi = np.where(refA[:, None], xb, xa)
    Ri = np.where(refA[:, None, None], Rb, Ra)
    hi = np.where(refA[:, None], hb, ha)
    Tri = xi - xr
    axk = Rr[ar, :, k]                                    # (P,3) reference axis
    sg = np.where(_dot(axk, Tri) >= 0, 1.0, -1.0)
    nr = axk * sg[:, None]                                # ref face normal, towards the incident box
    k1, k2 = (k + 1) % 3, (k + 2) % 3
    U, V = Rr[ar, :, k1], Rr[ar, :, k2]
    hu, hv = hr[ar, k1], hr[ar, k2]
    cr = xr + nr * hr[ar, k][:, None]
    di = np.einsum('pki,pk->pi', Ri, nr)                  # incident axes . nr
    m = np.argmax(np.abs(di), 1)
    sm = np.where(di[ar, m] > 0, -1.0, 1.0)
    ni = Ri[ar, :, m] * sm[:, None]                       # incident face normal (points against nr)
    ci = xi + ni * hi[ar, m][:, None]
    m1, m2 = (m + 1) % 3, (m + 2) % 3
    E1 = Ri[ar, :, m1] * hi[ar, m1][:, None]
    E2 = Ri[ar, :, m2] * hi[ar, m2][:, None]
    IV = ci[:, None, :] + _QS[None, :, 0:1] * E1[:, None, :] + _QS[None, :, 1:2] * E2[:, None, :]   # (P,4,3)
    D = IV - cr[:, None, :]
    iu = np.einsum('pqk,pk->pq', D, U)
    iv = np.einsum('pqk,pk->pq', D, V)
    iz = np.einsum('pqk,pk->pq', D, nr)
    # candidate points in the ref 2D frame: 4 incident verts, 4 ref corners, 16 edge intersections
    cu = np.zeros((P, 24))
    cv = np.zeros((P, 24))
    ok = np.zeros((P, 24), bool)
    eps = 1e-6
    cu[:, 0:4], cv[:, 0:4] = iu, iv
    ok[:, 0:4] = (np.abs(iu) <= hu[:, None] + eps) & (np.abs(iv) <= hv[:, None] + eps)
    RC = _QS[None, :, :] * np.stack([hu, hv], 1)[:, None, :]          # (P,4,2) ref corners
    cu[:, 4:8], cv[:, 4:8] = RC[:, :, 0], RC[:, :, 1]
    # ref corners inside the projected incident quad
    qx, qy = iu, iv
    ex = np.roll(qx, -1, 1) - qx
    ey = np.roll(qy, -1, 1) - qy
    crs = ex[:, None, :] * (RC[:, :, 1][:, :, None] - qy[:, None, :]) - ey[:, None, :] * (RC[:, :, 0][:, :, None] - qx[:, None, :])
    area = np.sum(qx * np.roll(qy, -1, 1) - np.roll(qx, -1, 1) * qy, 1)
    orient = np.where(area >= 0, 1.0, -1.0)
    ok[:, 4:8] = np.all(crs * orient[:, None, None] >= -1e-9, 2) & (np.abs(area) > 1e-9)[:, None]
    # edge intersections: ref edge r (from corner r to r+1) x incident edge q
    rx0, ry0 = RC[:, :, 0], RC[:, :, 1]
    rdx = np.roll(rx0, -1, 1) - rx0
    rdy = np.roll(ry0, -1, 1) - ry0
    den = rdx[:, :, None] * ey[:, None, :] - rdy[:, :, None] * ex[:, None, :]          # (P,4r,4q)
    wx = qx[:, None, :] - rx0[:, :, None]
    wy = qy[:, None, :] - ry0[:, :, None]
    good = np.abs(den) > 1e-12
    dd = np.where(good, den, 1.0)
    s1 = (wx * ey[:, None, :] - wy * ex[:, None, :]) / dd
    s2 = (wx * rdy[:, :, None] - wy * rdx[:, :, None]) / dd
    okE = good & (s1 >= -1e-9) & (s1 <= 1 + 1e-9) & (s2 >= -1e-9) & (s2 <= 1 + 1e-9)
    cu[:, 8:24] = (rx0[:, :, None] + s1 * rdx[:, :, None]).reshape(P, 16)
    cv[:, 8:24] = (ry0[:, :, None] + s1 * rdy[:, :, None]).reshape(P, 16)
    ok[:, 8:24] = okE.reshape(P, 16)
    # depth of the incident surface under every candidate point
    nn = _dot(nr, ni)
    nn = np.where(np.abs(nn) < 0.2, -0.2, nn)
    X = cr[:, None, :] + cu[:, :, None] * U[:, None, :] + cv[:, :, None] * V[:, None, :]
    s = np.einsum('pqk,pk->pq', ci[:, None, :] - X, ni) / nn[:, None]
    dep = -s
    dep[:, 0:4] = -iz
    ok &= dep > -margin[:, None]
    # reduce to <= 4 well spread points: deepest, farthest from it, then the two extremes across that segment
    big = -1e18
    d0 = np.where(ok, dep, big)
    i0 = np.argmax(d0, 1)
    p0u, p0v = cu[ar, i0], cv[ar, i0]
    dist = (cu - p0u[:, None]) ** 2 + (cv - p0v[:, None]) ** 2
    i1 = np.argmax(np.where(ok, dist, -1.0), 1)
    v1ok = dist[ar, i1] > 1e-6
    p1u, p1v = cu[ar, i1], cv[ar, i1]
    ar2 = (p1u - p0u)[:, None] * (cv - p0v[:, None]) - (p1v - p0v)[:, None] * (cu - p0u[:, None])
    i2 = np.argmax(np.where(ok, ar2, big), 1)
    i3 = np.argmin(np.where(ok, ar2, -big), 1)
    v2ok = ar2[ar, i2] > 1e-6
    v3ok = ar2[ar, i3] < -1e-6
    sel = np.stack([i0, i1, i2, i3], 1)
    selok = np.stack([ok[ar, i0], v1ok & ok[ar, i1], v2ok & ok[ar, i2], v3ok & ok[ar, i3]], 1)
    su = np.take_along_axis(cu, sel, 1)
    sv = np.take_along_axis(cv, sel, 1)
    sd = np.take_along_axis(dep, sel, 1)
    pts = cr[:, None, :] + su[:, :, None] * U[:, None, :] + sv[:, :, None] * V[:, None, :] - nr[:, None, :] * (sd[:, :, None] * 0.5)
    n_ab = np.where(refA[:, None], nr, -nr)
    feat = sel + np.where(refA, 0, 32)[:, None]
    # ---------------------------------------------------------------- edge-edge contacts
    if use_edge.any():
        ie = np.where(use_edge)[0]
        ia, jb = ebest[ie] // 3, ebest[ie] % 3
        Ai = Ra[ie, :, ia]
        Bj = Rb[ie, :, jb]
        ne = _cross(Ai, Bj)
        ne /= np.maximum(np.linalg.norm(ne, axis=1, keepdims=True), 1e-9)
        ne *= np.where(_dot(ne, T[ie]) >= 0, 1.0, -1.0)[:, None]
        sa = np.sign(np.einsum('pki,pk->pi', Ra[ie], ne))
        sa[sa == 0] = 1
        sb = np.sign(np.einsum('pkj,pk->pj', Rb[ie], ne))
        sb[sb == 0] = 1
        ea = sa * ha[ie]
        eb = sb * hb[ie]
        ea[np.arange(len(ie)), ia] = 0
        eb[np.arange(len(ie)), jb] = 0
        pA = xa[ie] + np.einsum('pki,pi->pk', Ra[ie], ea)
        pB = xb[ie] - np.einsum('pkj,pj->pk', Rb[ie], eb)
        r = pA - pB
        bb = _dot(Ai, Bj)
        c = _dot(Ai, r)
        f = _dot(Bj, r)
        dn = np.maximum(1 - bb * bb, 1e-9)
        la = ha[ie, ia]
        lb = hb[ie, jb]
        s_ = np.clip((bb * f - c) / dn, -la, la)
        t_ = np.clip(bb * s_ + f, -lb, lb)
        s_ = np.clip(bb * t_ - c, -la, la)
        cA = pA + Ai * s_[:, None]
        cB = pB + Bj * t_[:, None]
        mid = (cA + cB) * 0.5
        n_ab[ie] = ne
        pts[ie, 0] = mid
        sd[ie, 0] = -es[ie]
        selok[ie] = False
        selok[ie, 0] = True
        feat[ie, 0] = 64 + ebest[ie]
    selok &= hit[:, None]
    return n_ab, pts, sd, selok, feat


def sphere_box(xs, r, xb, Rb, hb, margin):
    """Sphere s vs box b. Returns n (P,3) pointing from the box to the sphere, point (P,3), depth (P,), valid (P,)"""
    c = np.einsum('pki,pk->pi', Rb, xs - xb)
    q = np.clip(c, -hb, hb)
    d = c - q
    dist = np.linalg.norm(d, axis=1)
    inside = dist < 1e-7
    pen = hb - np.abs(c)
    ax = np.argmin(pen, 1)
    nl = d / np.maximum(dist, 1e-9)[:, None]
    if inside.any():
        ii = np.where(inside)[0]
        e = np.zeros((len(ii), 3))
        e[np.arange(len(ii)), ax[ii]] = np.where(c[ii, ax[ii]] >= 0, 1.0, -1.0)
        nl[ii] = e
        q[ii] = c[ii]
        q[ii, ax[ii]] = hb[ii, ax[ii]] * e[np.arange(len(ii)), ax[ii]]
    depth = np.where(inside, r + pen[np.arange(len(c)), ax], r - dist)
    n = np.einsum('pij,pj->pi', Rb, nl)
    surf = xb + np.einsum('pij,pj->pi', Rb, q)
    pt = (surf + (xs - n * r[:, None])) * 0.5
    return n, pt, depth, depth > -margin


# ---------------------------------------------------------------------- world
class World:
    def __init__(self, dt=1.0 / 60, iters=12, gravity=9.81, beta=0.22, slop=0.004, cap=600):
        self.dt = dt
        self.iters = iters
        self.g = gravity
        self.beta = beta
        self.slop = slop
        self.n = 0
        self.x = np.zeros((cap, 3))
        self.R = np.tile(_EYE, (cap, 1, 1))
        self.v = np.zeros((cap, 3))
        self.w = np.zeros((cap, 3))
        self.h = np.zeros((cap, 3))
        self.r = np.zeros(cap)
        self.sph = np.zeros(cap, bool)
        self.im = np.zeros(cap)
        self.iI = np.zeros((cap, 3))
        self.mu = np.full(cap, 0.65)
        self.rest = np.full(cap, 0.12)
        self.awake = np.zeros(cap, bool)
        self.on = np.zeros(cap, bool)
        self.sleep_t = np.zeros(cap)
        self.awake_t = np.zeros(cap)
        self.brad = np.zeros(cap)
        self.tag = np.full(cap, -1, int)
        self.t = 0.0
        self.nstep = 0
        self.ck = np.zeros(0, np.int64)          # warm start cache keys (sorted)
        self.cl = np.zeros((0, 3))               # cached (ln, lt1, lt2)
        self.supports = {}                       # sleeper -> [(supporter, x snapshot, R snapshot)]
        self.dependents = {}                     # supporter -> set of sleepers
        self.no_pair = {}                        # body -> (set of bodies it must not collide with, until t)
        self.events = []                         # (t, a, b, approach speed, point) for new hard contacts
        self.new_hits = []                       # contacts of this step with sleeping/new bodies (game callbacks)
        self.watch = set()                       # bodies whose first contacts are reported in new_hits
        self.max_v = 45.0
        self.roll_damp = 1.6
        self.shock = True
        self.sleep_quiet = 0.15
        self.max_w = 22.0

    # ------------------------------------------------------------------ bodies
    def add_box(self, pos, half, R=None, density=1.0, awake=False, tag=-1, mu=0.65):
        i = self.n
        self.n += 1
        h = np.asarray(half, np.float64)
        mass = density * 8.0 * float(np.prod(h))
        self.x[i] = pos
        self.R[i] = _EYE if R is None else R
        self.v[i] = 0
        self.w[i] = 0
        self.h[i] = h
        self.r[i] = 0.0
        self.sph[i] = False
        self.im[i] = 1.0 / mass
        I = mass / 3.0 * np.array([h[1] ** 2 + h[2] ** 2, h[0] ** 2 + h[2] ** 2, h[0] ** 2 + h[1] ** 2]) * 1.35
        self.iI[i] = 1.0 / I
        self.awake[i] = awake
        self.on[i] = True
        self.brad[i] = float(np.linalg.norm(h))
        self.tag[i] = tag
        self.mu[i] = mu
        self.rest[i] = 0.1
        return i

    def add_sphere(self, pos, r, density=8.0, vel=(0, 0, 0), awake=True, tag=-1, enabled=True):
        i = self.n
        self.n += 1
        mass = density * 4.0 / 3.0 * math.pi * r ** 3
        self.x[i] = pos
        self.R[i] = _EYE
        self.v[i] = vel
        self.w[i] = 0
        self.h[i] = r
        self.r[i] = r
        self.sph[i] = True
        self.im[i] = 1.0 / mass
        self.iI[i] = 1.0 / (0.4 * mass * r * r)
        self.awake[i] = awake
        self.on[i] = enabled
        self.brad[i] = r
        self.tag[i] = tag
        self.mu[i] = 0.5
        self.rest[i] = 0.25
        return i

    def mass(self, i):
        return 1.0 / self.im[i]

    # ------------------------------------------------------------------ state
    _ARR = ('x', 'R', 'v', 'w', 'h', 'r', 'sph', 'im', 'iI', 'mu', 'rest', 'awake', 'on', 'sleep_t', 'awake_t', 'brad', 'tag')

    def snapshot(self):
        d = {k: getattr(self, k).copy() for k in self._ARR}
        d.update(n=self.n, t=self.t, nstep=self.nstep, ck=self.ck.copy(), cl=self.cl.copy(),
                 supports={k: list(v) for k, v in self.supports.items()},
                 dependents={k: set(v) for k, v in self.dependents.items()},
                 no_pair={k: (set(v[0]), v[1]) for k, v in self.no_pair.items()},
                 nev=len(self.events), watch=set(self.watch))
        return d

    def restore(self, d):
        for k in self._ARR:
            getattr(self, k)[:] = d[k]
        self.n, self.t, self.nstep = d['n'], d['t'], d['nstep']
        self.ck, self.cl = d['ck'].copy(), d['cl'].copy()
        self.supports = {k: list(v) for k, v in d['supports'].items()}
        self.dependents = {k: set(v) for k, v in d['dependents'].items()}
        self.no_pair = {k: (set(v[0]), v[1]) for k, v in d['no_pair'].items()}
        del self.events[d['nev']:]
        self.watch = set(d['watch'])

    # ------------------------------------------------------------------ sleeping / waking
    def wake(self, i):
        if not self.awake[i] and self.on[i]:
            self.awake[i] = True
            self.sleep_t[i] = 0.0
            self.awake_t[i] = 0.0
            for (s, xs, Rs) in self.supports.pop(i, []):
                dep = self.dependents.get(s)
                if dep is not None:
                    dep.discard(i)

    def put_to_sleep(self, i, supporters):
        self.awake[i] = False
        self.v[i] = 0
        self.w[i] = 0
        self.sleep_t[i] = 0
        lst = []
        for s in supporters:
            if s >= 0:
                lst.append((s, self.x[s].copy(), self.R[s].copy()))
                self.dependents.setdefault(s, set()).add(i)
        self.supports[i] = lst

    def init_supports(self, tol=0.012):
        """For blocks created asleep: find which blocks each one rests on (geometric test)."""
        idx = np.where(self.on[:self.n] & ~self.sph[:self.n])[0]
        if len(idx) < 2:
            return
        X = self.x[idx]
        D = np.linalg.norm(X[:, None, :] - X[None, :, :], axis=2)
        BR = self.brad[idx]
        ii, jj = np.where((D < BR[:, None] + BR[None, :] + tol) & (np.arange(len(idx))[:, None] != np.arange(len(idx))[None, :]))
        sup = {int(i): [] for i in idx}
        if len(ii):
            a, b = idx[ii], idx[jj]
            n, pts, dep, ok, feat = box_box(self.x[a], self.R[a], self.h[a], self.x[b], self.R[b], self.h[b], np.full(len(a), tol))
            for k in range(len(a)):
                if ok[k].any() and n[k, 1] < -0.7:      # normal from a to b points down -> b supports a
                    sup[int(a[k])].append(int(b[k]))
        for i in idx:
            if not self.awake[i]:
                self.put_to_sleep(int(i), sup[int(i)])

    def _check_supports(self):
        woke = []
        for s in list(self.dependents.keys()):
            if not self.awake[s]:
                continue
            deps = self.dependents.get(s)
            if not deps:
                continue
            for i in list(deps):
                if self.awake[i]:
                    deps.discard(i)
                    continue
                for (ss, xs, Rs) in self.supports.get(i, []):
                    if ss != s:
                        continue
                    moved = float(np.sum((self.x[s] - xs) ** 2)) > 0.004 ** 2
                    if not moved:
                        tr = float(np.trace(self.R[s] @ Rs.T))
                        moved = tr < 3.0 - 0.0006         # ~1.1 degrees
                    if moved:
                        woke.append(i)
                    break
        for i in woke:
            self.wake(i)
        return woke

    # ------------------------------------------------------------------ impulses
    def explode(self, center, radius, strength, up=0.35, push_dir=None, push=0.0, spin=4.0, seed=0, only=None):
        """Velocity kick (m/s at the centre, falling off to 0 at radius) for boxes around center. Returns woken ids."""
        c = np.asarray(center, np.float64)
        idx = np.where(self.on[:self.n] & ~self.sph[:self.n])[0]
        if only is not None:
            idx = np.array([i for i in idx if i in only], int)
        if not len(idx):
            return []
        d = self.x[idx] - c
        L = np.linalg.norm(d, axis=1)
        sel = L < radius
        out = []
        rng = np.random.default_rng(seed)
        for k in np.where(sel)[0]:
            i = int(idx[k])
            f = strength * (1.0 - L[k] / radius) ** 1.3
            dirn = d[k] / max(L[k], 0.3) + np.array([0, up, 0])
            if push_dir is not None:
                dirn = dirn + np.asarray(push_dir) * push
            dirn /= max(np.linalg.norm(dirn), 1e-6)
            self.wake(i)
            self.v[i] += dirn * f
            self.w[i] += rng.normal(0, spin * (0.4 + f / max(strength, 1e-6)), 3)
            out.append(i)
        return out

    def ignore_pair(self, a, bodies, until):
        self.no_pair[a] = (set(bodies), until)

    # ------------------------------------------------------------------ contacts
    def _contacts(self, aw, dt):
        """Contacts for all pairs where at least one body is awake. Returns dict of arrays (a, b, n (b->a), p, d, key, mu, e)."""
        n = self.n
        on = np.where(self.on[:n])[0]
        A, B, N, Pp, Dd, K = [], [], [], [], [], []
        if not len(aw):
            return None
        sp = np.linalg.norm(self.v[aw], axis=1)
        # ---- ground
        bx = aw[~self.sph[aw]]
        if len(bx):
            Cn = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], np.float64)
            corners = np.einsum('bij,bcj->bci', self.R[bx], Cn[None, :, :] * self.h[bx][:, None, :]) + self.x[bx][:, None, :]
            vy = self.v[bx, 1]
            mg = np.maximum(0.01, -np.minimum(vy, 0) * dt * 1.2 + 0.01)
            low = corners[:, :, 1] < mg[:, None]
            bi, ci = np.where(low)
            if len(bi):
                A.append(bx[bi])
                B.append(np.full(len(bi), GROUND))
                N.append(np.tile([0.0, 1.0, 0.0], (len(bi), 1)))
                p = corners[bi, ci].copy()
                Dd.append(-p[:, 1])
                p[:, 1] *= 0.5
                Pp.append(p)
                K.append((bx[bi].astype(np.int64) * 1024 + 1023) * 128 + ci)
        sb = aw[self.sph[aw]]
        if len(sb):
            y = self.x[sb, 1] - self.r[sb]
            mg = np.maximum(0.01, -np.minimum(self.v[sb, 1], 0) * dt * 1.2 + 0.01)
            g = y < mg
            if g.any():
                s = sb[g]
                A.append(s)
                B.append(np.full(len(s), GROUND))
                N.append(np.tile([0.0, 1.0, 0.0], (len(s), 1)))
                p = self.x[s].copy()
                p[:, 1] = y[g] * 0.5
                Pp.append(p)
                Dd.append(-y[g])
                K.append((s.astype(np.int64) * 1024 + 1023) * 128 + 81)
        # ---- broad phase: awake vs all enabled bodies
        X = self.x[aw]
        Y = self.x[on]
        Dm = np.sqrt(np.sum((X[:, None, :] - Y[None, :, :]) ** 2, axis=2))
        vrel = sp[:, None] + np.linalg.norm(self.v[on], axis=1)[None, :]
        lim = self.brad[aw][:, None] + self.brad[on][None, :] + vrel * dt * 1.2 + 0.02
        ii, jj = np.where(Dm < lim)
        a = aw[ii]
        b = on[jj]
        keep = a != b
        both = self.awake[b]
        keep &= ~both | (a < b)
        a, b = a[keep], b[keep]
        if self.no_pair:
            m = np.ones(len(a), bool)
            for k in range(len(a)):
                for (p_, q_) in ((a[k], b[k]), (b[k], a[k])):
                    e = self.no_pair.get(int(p_))
                    if e is not None and self.t < e[1] and int(q_) in e[0]:
                        m[k] = False
            a, b = a[m], b[m]
        if len(a):
            marg = (np.linalg.norm(self.v[a] - self.v[b], axis=1)) * dt * 1.2 + 0.012
            sa, sbb = self.sph[a], self.sph[b]
            # box-box
            bb = ~sa & ~sbb
            if bb.any():
                pa, pb = a[bb], b[bb]
                nab, pts, dep, ok, feat = box_box(self.x[pa], self.R[pa], self.h[pa], self.x[pb], self.R[pb], self.h[pb], marg[bb])
                pi, ki = np.where(ok)
                if len(pi):
                    # solver convention: normal from b to a -> a = B side, b = A side
                    A.append(pb[pi])
                    B.append(pa[pi])
                    N.append(nab[pi])
                    Pp.append(pts[pi, ki])
                    Dd.append(dep[pi, ki])
                    lo = np.minimum(pa[pi], pb[pi]).astype(np.int64)
                    hi_ = np.maximum(pa[pi], pb[pi]).astype(np.int64)
                    swap = (pa[pi] > pb[pi]).astype(np.int64)
                    K.append((lo * 1024 + hi_) * 128 + (feat[pi, ki] + 74 * swap) % 128)
            # sphere-box (sphere may be a or b)
            for sph_first in (True, False):
                msk = (sa & ~sbb) if sph_first else (~sa & sbb)
                if not msk.any():
                    continue
                s_ = a[msk] if sph_first else b[msk]
                b_ = b[msk] if sph_first else a[msk]
                nrm, pt, dep, ok = sphere_box(self.x[s_], self.r[s_], self.x[b_], self.R[b_], self.h[b_], marg[msk])
                if ok.any():
                    A.append(s_[ok])
                    B.append(b_[ok])
                    N.append(nrm[ok])
                    Pp.append(pt[ok])
                    Dd.append(dep[ok])
                    K.append((s_[ok].astype(np.int64) * 1024 + b_[ok]) * 128 + 80)
            ss = sa & sbb
            if ss.any():
                s1, s2 = a[ss], b[ss]
                d = self.x[s1] - self.x[s2]
                L = np.linalg.norm(d, axis=1)
                dep = self.r[s1] + self.r[s2] - L
                ok = dep > -marg[ss]
                if ok.any():
                    nrm = d[ok] / np.maximum(L[ok], 1e-9)[:, None]
                    A.append(s1[ok])
                    B.append(s2[ok])
                    N.append(nrm)
                    Pp.append(self.x[s2[ok]] + nrm * self.r[s2[ok]][:, None])
                    Dd.append(dep[ok])
                    K.append((s1[ok].astype(np.int64) * 1024 + s2[ok]) * 128 + 82)
        if not A:
            return None
        c = {'a': np.concatenate(A).astype(int), 'b': np.concatenate(B).astype(int), 'n': np.concatenate(N),
             'p': np.concatenate(Pp), 'd': np.concatenate(Dd)}
        # warm-start key = (body pair, contact point quantised to 4 cm in the frame of the first body of the pair):
        # stable even when the reference face or the clipping candidate changes from step to step
        a, b = c['a'], c['b']
        bb = np.where(b >= 0, b, 1023)
        lo = np.minimum(a, bb)
        hi = np.maximum(a, bb)
        lo_r = np.where(lo == 1023, a, lo)
        loc = np.einsum('mki,mk->mi', self.R[lo_r], c['p'] - self.x[lo_r])
        q = np.clip(np.round(loc / 0.04).astype(np.int64) + 512, 0, 1023)
        c['key'] = ((lo.astype(np.int64) * 1024 + hi) << 30) + (q[:, 0] << 20) + (q[:, 1] << 10) + q[:, 2]
        return c

    # ------------------------------------------------------------------ step
    def step(self):
        dt = self.dt
        n = self.n
        self._check_supports()
        aw = np.where(self.awake[:n] & self.on[:n])[0]
        if not len(aw):
            self.t += dt
            self.nstep += 1
            self.new_hits = []
            return
        self.v[aw, 1] -= self.g * dt
        C = self._contacts(aw, dt)
        # fast impacts on sleeping bodies wake them up before solving (so they react in this very step)
        for _ in range(2):
            if C is None:
                break
            a, b = C['a'], C['b']
            sl = (b >= 0)
            sl &= ~self.awake[np.maximum(b, 0)] | ~self.awake[a]
            if not sl.any():
                break
            idx = np.where(sl)[0]
            aa, bb_ = a[idx], b[idx]
            va = self.v[aa] + _cross(self.w[aa], C['p'][idx] - self.x[aa])
            vb = self.v[bb_] + _cross(self.w[bb_], C['p'][idx] - self.x[bb_])
            vn = _dot(va - vb, C['n'][idx])
            hard = (vn < -1.2) & (C['d'][idx] - vn * dt > 0)
            wk = set()
            for k in np.where(hard)[0]:
                for q in (aa[k], bb_[k]):
                    if not self.awake[q]:
                        wk.add(int(q))
            if not wk:
                break
            for q in sorted(wk):
                self.wake(q)
            aw = np.where(self.awake[:n] & self.on[:n])[0]
            C = self._contacts(aw, dt)
        self.new_hits = []
        if C is not None:
            self._solve(C, aw, dt)
        # integrate
        aw = np.where(self.awake[:n] & self.on[:n])[0]
        v = self.v[aw]
        sp = np.linalg.norm(v, axis=1)
        f = np.minimum(1.0, self.max_v / np.maximum(sp, 1e-9))
        self.v[aw] = v * f[:, None]
        w = self.w[aw]
        wl = np.linalg.norm(w, axis=1)
        f = np.minimum(1.0, self.max_w / np.maximum(wl, 1e-9))
        w = w * f[:, None] * math.exp(-0.25 * dt)
        self.w[aw] = w
        self.v[aw] *= math.exp(-0.02 * dt)
        # rolling resistance of balls lying on the ground
        rl = aw[self.sph[aw] & (self.x[aw, 1] - self.r[aw] < 0.03)]
        if len(rl):
            k = math.exp(-self.roll_damp * dt)
            self.v[rl, 0] *= k
            self.v[rl, 2] *= k
            self.w[rl] *= k
        self.x[aw] += self.v[aw] * dt
        th = np.linalg.norm(w, axis=1) * dt
        rot = th > 1e-9
        if rot.any():
            ids = aw[rot]
            k = w[rot] / (th[rot] / dt)[:, None]
            K = np.zeros((len(ids), 3, 3))
            K[:, 0, 1], K[:, 0, 2] = -k[:, 2], k[:, 1]
            K[:, 1, 0], K[:, 1, 2] = k[:, 2], -k[:, 0]
            K[:, 2, 0], K[:, 2, 1] = -k[:, 1], k[:, 0]
            s = np.sin(th[rot])[:, None, None]
            c = (1 - np.cos(th[rot]))[:, None, None]
            Rm = _EYE[None] + s * K + c * np.einsum('nij,njk->nik', K, K)
            self.R[ids] = np.einsum('nij,njk->nik', Rm, self.R[ids])
        if self.nstep % 20 == 0 and len(aw):
            u, _, vt = np.linalg.svd(self.R[aw])
            self.R[aw] = np.einsum('nij,njk->nik', u, vt)
        # far away / fallen through -> disable
        bad = (np.abs(self.x[aw, 0]) > 80) | (np.abs(self.x[aw, 2]) > 80) | (self.x[aw, 1] < -3)
        if bad.any():
            for i in aw[bad]:
                self.on[i] = False
                self.awake[i] = False
        self._sleep(aw, C, dt)
        self.t += dt
        self.nstep += 1

    def _solve(self, C, aw, dt):
        n = self.n
        a, b, nrm, p, d, key = C['a'], C['b'], C['n'], C['p'], C['d'], C['key']
        M = len(a)
        dyn = np.zeros(n + 1, bool)
        dyn[aw] = True
        bi = np.where(b >= 0, b, n)
        da = dyn[a]
        db = dyn[bi]
        # compact body index: dynamic bodies 0..Nd-1, static -> Nd
        cmap = np.full(n + 1, len(aw), int)
        cmap[aw] = np.arange(len(aw))
        ca = cmap[a]
        cb = cmap[bi]
        Nd = len(aw)
        im = np.zeros(Nd + 1)
        im[:Nd] = self.im[aw]
        Rw = self.R[aw]
        Iw = np.zeros((Nd + 1, 3, 3))
        Iw[:Nd] = np.einsum('nij,nj,nkj->nik', Rw, self.iI[aw], Rw)
        vel = np.zeros((Nd + 1, 3))
        ang = np.zeros((Nd + 1, 3))
        vel[:Nd] = self.v[aw]
        ang[:Nd] = self.w[aw]
        xa = self.x[a]
        xb = np.where((b >= 0)[:, None], self.x[np.maximum(b, 0)], p)
        ra = p - xa
        rb = p - xb
        # tangent basis (deterministic from the normal)
        ref = np.where((np.abs(nrm[:, 0]) < 0.6)[:, None], np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
        t1 = _cross(nrm, ref)
        t1 /= np.maximum(np.linalg.norm(t1, axis=1, keepdims=True), 1e-9)
        t2 = _cross(nrm, t1)
        # mass splitting: number of contacts per dynamic body
        cnt = np.bincount(np.concatenate([ca, cb]), minlength=Nd + 1).astype(np.float64)
        cnt[Nd] = 1.0
        ka, kb = cnt[ca], cnt[cb]
        IA, IB = Iw[ca], Iw[cb]
        resp = []
        keff = []
        for t in (nrm, t1, t2):
            rxa = _cross(ra, t)
            rxb = _cross(rb, t)
            ua = np.einsum('mij,mj->mi', IA, rxa)
            ub = np.einsum('mij,mj->mi', IB, rxb)
            kk = im[ca] * ka + im[cb] * kb + ka * _dot(rxa, ua) + kb * _dot(rxb, ub)
            resp.append((ua, ub))
            keff.append(np.maximum(kk, 1e-9))
        mu = np.sqrt(self.mu[a] * np.where(b >= 0, self.mu[np.maximum(b, 0)], 0.75))
        e = np.maximum(self.rest[a], np.where(b >= 0, self.rest[np.maximum(b, 0)], 0.1))
        # initial relative normal velocity -> restitution + bias
        dv0 = (vel[ca] + _cross(ang[ca], ra)) - (vel[cb] + _cross(ang[cb], rb))
        vn0 = _dot(dv0, nrm)
        target = np.where(d > self.slop, np.minimum((d - self.slop) * self.beta / dt, 2.5), np.where(d < 0, d / dt, 0.0))
        bounce = (vn0 < -2.0) & (d > -0.02)
        target = np.where(bounce, np.maximum(target, -e * vn0), target)
        # warm start
        L = np.zeros((M, 3))
        if len(self.ck):
            pos = np.searchsorted(self.ck, key)
            pos = np.minimum(pos, len(self.ck) - 1)
            hitk = self.ck[pos] == key
            L[hitk] = self.cl[pos[hitk]] * 0.95
            L[:, 0] = np.where(d < -0.002, 0.0, L[:, 0])
        L[:, 1:] = np.clip(L[:, 1:], -mu[:, None] * L[:, 0:1], mu[:, None] * L[:, 0:1])

        def apply(dl):
            J = nrm * dl[:, 0:1] + t1 * dl[:, 1:2] + t2 * dl[:, 2:3]
            wa = resp[0][0] * dl[:, 0:1] + resp[1][0] * dl[:, 1:2] + resp[2][0] * dl[:, 2:3]
            wb = resp[0][1] * dl[:, 0:1] + resp[1][1] * dl[:, 1:2] + resp[2][1] * dl[:, 2:3]
            JA = J * im[ca][:, None]
            JB = J * im[cb][:, None]
            for c in range(3):
                vel[:, c] += np.bincount(ca, JA[:, c], Nd + 1) - np.bincount(cb, JB[:, c], Nd + 1)
                ang[:, c] += np.bincount(ca, wa[:, c], Nd + 1) - np.bincount(cb, wb[:, c], Nd + 1)
            vel[Nd] = 0
            ang[Nd] = 0
        if np.any(L):
            apply(L.copy())
        kn, kt1, kt2 = keff
        for it in range(self.iters):
            dv = (vel[ca] + _cross(ang[ca], ra)) - (vel[cb] + _cross(ang[cb], rb))
            vn = _dot(dv, nrm)
            ln = np.maximum(L[:, 0] + (target - vn) / kn, 0.0)
            dl = np.empty((M, 3))
            dl[:, 0] = ln - L[:, 0]
            lim = mu * ln
            l1 = np.clip(L[:, 1] - _dot(dv, t1) / kt1, -lim, lim)
            l2 = np.clip(L[:, 2] - _dot(dv, t2) / kt2, -lim, lim)
            dl[:, 1] = l1 - L[:, 1]
            dl[:, 2] = l2 - L[:, 2]
            L[:, 0], L[:, 1], L[:, 2] = ln, l1, l2
            apply(dl)
        # shock propagation: levels from the ground up (contact graph); contacts of level k are solved again with the
        # supporting lower body frozen, so a stack can not sag through its own base (tall towers stay rigid)
        if self.shock and M:
            up_a = nrm[:, 1] > 0.5               # a rests on b
            up_b = nrm[:, 1] < -0.5              # b rests on a
            lvl = np.full(Nd + 1, -1)
            lvl[Nd] = 0
            g = np.zeros(Nd + 1, bool)
            g[ca[(b < 0) & up_a]] = True
            st = ~dyn[bi] & up_a
            g[ca[st]] = True
            st2 = ~da & up_b
            g[cb[st2]] = True
            g[Nd] = False
            lvl[:Nd][g[:Nd]] = 1
            for L_ in range(2, 40):
                prev = lvl == L_ - 1
                nxt = np.zeros(Nd + 1, bool)
                m1 = up_a & prev[cb] & (lvl[ca] < 0)
                nxt[ca[m1]] = True
                m2 = up_b & prev[ca] & (lvl[cb] < 0)
                nxt[cb[m2]] = True
                nxt[Nd] = False
                if not nxt.any():
                    break
                lvl[nxt] = L_
            top = int(lvl.max())
            for L_ in range(1, top + 1):
                # contacts where the upper body is at level L_ and the other one is lower (or static)
                ma = up_a & (lvl[ca] == L_) & ((lvl[cb] < L_) | (cb == Nd))
                mb = up_b & (lvl[cb] == L_) & ((lvl[ca] < L_) | (ca == Nd))
                sel = np.where(ma | mb)[0]
                if not len(sel):
                    continue
                upper = np.where(ma[sel], ca[sel], cb[sel])
                sgn = np.where(ma[sel], 1.0, -1.0)
                rr = np.where(ma[sel][:, None], ra[sel], rb[sel])
                cnt2 = np.bincount(upper, minlength=Nd + 1).astype(np.float64)
                k2 = cnt2[upper]
                Iu = Iw[upper]
                nn_ = nrm[sel] * sgn[:, None]
                rxn = _cross(rr, nn_)
                un = np.einsum('mij,mj->mi', Iu, rxn)
                kn2 = np.maximum(im[upper] * k2 + k2 * _dot(rxn, un), 1e-9)
                tg = target[sel]
                for it in range(3):
                    # velocity of the upper body at the contact relative to the (frozen) lower body
                    lower = np.where(ma[sel], cb[sel], ca[sel])
                    rl = np.where(ma[sel][:, None], rb[sel], ra[sel])
                    vu = vel[upper] + _cross(ang[upper], rr)
                    vl = vel[lower] + _cross(ang[lower], rl)
                    vn_ = _dot(vu - vl, nn_)
                    dl = np.maximum((tg - vn_) / kn2, 0.0)
                    if not np.any(dl > 1e-7):
                        break
                    J = nn_ * dl[:, None]
                    for c in range(3):
                        vel[:, c] += np.bincount(upper, J[:, c] * im[upper], Nd + 1)
                        ang[:, c] += np.bincount(upper, un[:, c] * dl, Nd + 1)
                    vel[Nd] = 0
                    ang[Nd] = 0
        # write back
        self.v[aw] = vel[:Nd]
        self.w[aw] = ang[:Nd]
        order = np.argsort(key)
        self.ck = key[order]
        self.cl = L[order]
        # events: new hard contacts (for sounds / dust)
        hard = (vn0 < -2.0) & (d > -0.03)
        for k in np.where(hard)[0]:
            self.events.append((self.t, int(a[k]), int(b[k]), float(-vn0[k]), p[k].copy()))
        # sleeping bodies pushed hard -> wake (they act as static during this step)
        sl = (b >= 0) & ~self.awake[np.maximum(b, 0)]
        if sl.any():
            imb = self.im[b[sl]]
            push = L[sl, 0] * imb
            for k, q in zip(np.where(push > 0.35)[0], b[sl][push > 0.35]):
                self.wake(int(q))
        sl = ~self.awake[a]
        if sl.any():
            push = L[sl, 0] * self.im[a[sl]]
            for q in a[sl][push > 0.35]:
                self.wake(int(q))
        if self.watch:
            for k in range(M):
                ia, ib = int(a[k]), int(b[k])
                if ia in self.watch or ib in self.watch:
                    if d[k] > -0.03:
                        self.new_hits.append((ia, ib, p[k].copy(), float(-vn0[k])))
        self._last = C
        self._lastL = L

    def _sleep(self, aw, C, dt):
        v2 = np.sum(self.v[aw] ** 2, axis=1)
        w2 = np.sum(self.w[aw] ** 2, axis=1)
        quiet = (v2 < 0.1 ** 2) & (w2 < 0.25 ** 2)
        self.sleep_t[aw] = np.where(quiet, self.sleep_t[aw] + dt, 0.0)
        self.awake_t[aw] += dt
        cand = set(int(i) for i in aw[self.sleep_t[aw] > self.sleep_quiet])
        if not cand:
            return
        sup = {i: set() for i in cand}
        if C is not None:
            a, b, nn = C['a'], C['b'], C['n']
            for k in range(len(a)):
                ia, ib = int(a[k]), int(b[k])
                if ia in sup and nn[k, 1] > 0.3:
                    sup[ia].add(ib)
                if ib in sup and nn[k, 1] < -0.3:
                    sup[ib].add(ia)
        changed = True
        slept = set()
        while changed:
            changed = False
            for i in sorted(cand):
                if i in slept:
                    continue
                ok = True
                for s in sup[i]:
                    if s >= 0 and self.awake[s] and s not in slept:
                        ok = False
                        break
                if ok:
                    if not sup[i]:
                        # resting on nothing (e.g. apex of a flight) -> do not sleep
                        continue
                    slept.add(i)
                    changed = True
        for i in sorted(slept):
            self.put_to_sleep(i, [s for s in sup[i] if s >= 0])

    def settle(self, k=0.85):
        """Extra damping for slow awake bodies (end of a round: everything comes to rest quickly)."""
        aw = np.where(self.awake[:self.n] & self.on[:self.n])[0]
        if not len(aw):
            return
        sp = np.linalg.norm(self.v[aw], axis=1)
        slow = sp < 0.8
        self.v[aw[slow]] *= k
        self.w[aw[slow]] *= k

    def poses(self, ids):
        return self.x[ids].copy(), self.R[ids].copy()
