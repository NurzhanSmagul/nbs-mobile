"""Triangle meshes with per-face colours + primitive generators.

Convention: faces are counter-clockwise seen from outside, so normal = (v1-v0) x (v2-v0) points outward.
Colours are given as 0-255 RGB tuples and stored as float 0..1 per face.
"""
import math
import numpy as np
from .math3d import normalize, rot_x, rot_y, rot_z, look_rot


def _col(c):
    c = np.asarray(c, dtype=np.float32).reshape(-1)[:3]
    return c / 255.0 if c.max() > 1.0 else c


class Mesh:
    __slots__ = ('V', 'F', 'C', 'E', 'N', 'B', 'center', 'radius')

    def __init__(self, V, F, C=(200, 200, 200), E=None, B=None):
        self.V = np.asarray(V, dtype=np.float64).reshape(-1, 3)
        self.F = np.asarray(F, dtype=np.int32).reshape(-1, 3)
        m = len(self.F)
        C = np.asarray(C, dtype=np.float32)
        if C.ndim == 1:
            C = np.tile(_col(C), (m, 1))
        elif C.max() > 1.0:
            C = C / 255.0
        self.C = C.astype(np.float32).reshape(m, 3)
        self.E = np.zeros(m, dtype=bool) if E is None else np.asarray(E, dtype=bool).reshape(m)
        self.B = np.zeros(m, dtype=np.float32) if B is None else np.asarray(B, dtype=np.float32).reshape(m)
        self._finish()

    def _finish(self):
        V, F = self.V, self.F
        if len(F):
            n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
            self.N = normalize(n)
        else:
            self.N = np.zeros((0, 3))
        if len(V):
            lo, hi = V.min(0), V.max(0)
            self.center = (lo + hi) / 2
            self.radius = float(np.linalg.norm(V - self.center, axis=1).max())
        else:
            self.center, self.radius = np.zeros(3), 0.0

    # ------------------------------------------------------------ edits (return new meshes)
    def copy(self):
        return Mesh(self.V.copy(), self.F.copy(), self.C.copy(), self.E.copy(), self.B.copy())

    def decal(self, bias=-0.04):
        """Mark as a decal/attachment drawn on top of the surface it sits on (eyes, mouths, hats, stripes, logos).
        bias is in metres towards the camera (painter's sorting), keep it small (0.01-0.08)."""
        m = self.copy()
        m.B[:] = bias
        return m

    def transformed(self, R=None, t=(0, 0, 0), s=1.0):
        V = self.V * np.asarray(s, dtype=np.float64)
        if R is not None:
            V = V @ np.asarray(R).T
        V = V + np.asarray(t, dtype=np.float64)
        F = self.F
        sv = np.asarray(s, dtype=np.float64).reshape(-1)
        if np.prod(np.sign(sv)) < 0:   # mirrored -> keep outward winding
            F = F[:, ::-1]
        return Mesh(V, F.copy(), self.C.copy(), self.E.copy(), self.B.copy())

    def moved(self, x=0, y=0, z=0):
        return self.transformed(t=(x, y, z))

    def rotated(self, yaw=0.0, pitch=0.0, roll=0.0):
        return self.transformed(R=rot_y(yaw) @ rot_x(pitch) @ rot_z(roll))

    def scaled(self, sx, sy=None, sz=None):
        sy = sx if sy is None else sy
        sz = sx if sz is None else sz
        return self.transformed(s=(sx, sy, sz))

    def colored(self, col, emissive=None):
        m = self.copy()
        m.C[:] = _col(col)
        if emissive is not None:
            m.E[:] = bool(emissive)
        return m

    def shaded(self, f):
        """multiply colours (e.g. 0.8 to darken)"""
        m = self.copy()
        m.C = np.clip(m.C * f, 0, 1).astype(np.float32)
        return m

    def emissive(self, on=True):
        m = self.copy()
        m.E[:] = on
        return m

    def paint(self, fn):
        """fn(face_centers (m,3), face_normals (m,3)) -> colours (m,3) in 0..255 or 0..1"""
        m = self.copy()
        cen = self.V[self.F].mean(1)
        c = np.asarray(fn(cen, self.N), dtype=np.float32)
        if c.max() > 1.0:
            c = c / 255.0
        m.C = c.reshape(-1, 3).astype(np.float32)
        return m

    def flipped(self):
        return Mesh(self.V.copy(), self.F[:, ::-1].copy(), self.C.copy(), self.E.copy(), self.B.copy())

    def double_sided(self):
        return merge([self, self.flipped()])

    @property
    def tri_count(self):
        return len(self.F)


def merge(meshes):
    meshes = [m for m in meshes if m is not None and len(m.F)]
    if not meshes:
        return Mesh(np.zeros((0, 3)), np.zeros((0, 3), np.int32), np.zeros((0, 3)))
    V, F, C, E, B = [], [], [], [], []
    off = 0
    for m in meshes:
        V.append(m.V)
        F.append(m.F + off)
        C.append(m.C)
        E.append(m.E)
        B.append(m.B)
        off += len(m.V)
    return Mesh(np.concatenate(V), np.concatenate(F), np.concatenate(C), np.concatenate(E), np.concatenate(B))


# ------------------------------------------------------------------ primitives
def box(sx=1.0, sy=1.0, sz=1.0, color=(200, 200, 200), center=(0, 0, 0)):
    x, y, z = sx / 2, sy / 2, sz / 2
    V = np.array([[-x, -y, -z], [x, -y, -z], [x, y, -z], [-x, y, -z],
                  [-x, -y, z], [x, -y, z], [x, y, z], [-x, y, z]], dtype=np.float64) + np.asarray(center, dtype=np.float64)
    F = [[4, 5, 6], [4, 6, 7],   # +z
         [1, 0, 3], [1, 3, 2],   # -z
         [5, 1, 2], [5, 2, 6],   # +x
         [0, 4, 7], [0, 7, 3],   # -x
         [7, 6, 2], [7, 2, 3],   # +y
         [0, 1, 5], [0, 5, 4]]   # -y
    return Mesh(V, F, color)


def box_bottom(sx=1.0, sy=1.0, sz=1.0, color=(200, 200, 200)):
    """box standing on y=0"""
    return box(sx, sy, sz, color, center=(0, sy / 2, 0))


def icosphere(r=1.0, subdiv=2, color=(200, 200, 200)):
    t = (1 + 5 ** 0.5) / 2
    V = [[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
         [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]]
    F = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6],
         [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]]
    V = [list(normalize(np.array(v, dtype=np.float64))) for v in V]
    for _ in range(subdiv):
        cache = {}
        newF = []

        def mid(a, b):
            k = (a, b) if a < b else (b, a)
            if k not in cache:
                m = normalize((np.array(V[a]) + np.array(V[b])) / 2)
                V.append(list(m))
                cache[k] = len(V) - 1
            return cache[k]
        for a, b, c in F:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            newF += [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]]
        F = newF
    return Mesh(np.array(V) * r, F, color)


def uv_sphere(r=1.0, seg=16, rings=10, color=(200, 200, 200)):
    V = [[0, r, 0]]
    for i in range(1, rings):
        th = math.pi * i / rings
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            V.append([r * math.sin(th) * math.sin(ph), r * math.cos(th), r * math.sin(th) * math.cos(ph)])
    V.append([0, -r, 0])
    F = []
    for j in range(seg):
        F.append([0, 1 + j, 1 + (j + 1) % seg])
    for i in range(rings - 2):
        a0 = 1 + i * seg
        b0 = a0 + seg
        for j in range(seg):
            a, a1 = a0 + j, a0 + (j + 1) % seg
            b, b1 = b0 + j, b0 + (j + 1) % seg
            F += [[a, b, b1], [a, b1, a1]]
    last = len(V) - 1
    a0 = 1 + (rings - 2) * seg
    for j in range(seg):
        F.append([a0 + j, last, a0 + (j + 1) % seg])
    return Mesh(V, F, color)


def cylinder(r=0.5, h=1.0, seg=12, color=(200, 200, 200), r_top=None, caps=True, base_y=None):
    """Along Y, from -h/2 to h/2 (or from base_y to base_y+h). r_top != r gives a frustum/cone."""
    rt = r if r_top is None else r_top
    y0 = -h / 2 if base_y is None else base_y
    y1 = y0 + h
    V, F = [], []
    for j in range(seg):
        a = 2 * math.pi * j / seg
        s, c = math.sin(a), math.cos(a)
        V.append([r * s, y0, r * c])
        V.append([rt * s, y1, rt * c])
    for j in range(seg):
        b0, t0 = 2 * j, 2 * j + 1
        b1, t1 = 2 * ((j + 1) % seg), 2 * ((j + 1) % seg) + 1
        if rt > 1e-9:
            F += [[b0, b1, t1], [b0, t1, t0]]
        else:
            F += [[b0, b1, t0]]
    if caps:
        cb = len(V)
        V.append([0, y0, 0])
        for j in range(seg):
            F.append([cb, 2 * ((j + 1) % seg), 2 * j])
        if rt > 1e-9:
            ct = len(V)
            V.append([0, y1, 0])
            for j in range(seg):
                F.append([ct, 2 * j + 1, 2 * ((j + 1) % seg) + 1])
    return Mesh(V, F, color)


def cone(r=0.5, h=1.0, seg=12, color=(200, 200, 200), base_y=0.0):
    return cylinder(r, h, seg, color, r_top=0.0, base_y=base_y)


def capsule(r=0.3, h=1.0, seg=12, rings=4, color=(200, 200, 200)):
    """Capsule along Y, total height h (>= 2r), centred at origin."""
    body = max(0.0, h - 2 * r)
    V = []
    prof = []
    for i in range(rings + 1):             # top hemisphere
        th = (math.pi / 2) * i / rings
        prof.append((r * math.sin(th), body / 2 + r * math.cos(th)))
    for i in range(rings + 1):             # bottom hemisphere
        th = math.pi / 2 + (math.pi / 2) * i / rings
        prof.append((r * math.sin(th), -body / 2 + r * math.cos(th)))
    return lathe(prof, seg, color)


def lathe(profile, seg=12, color=(200, 200, 200)):
    """Revolve a list of (radius, y) points (top to bottom) around the Y axis."""
    V, F = [], []
    n = len(profile)
    for (rr, y) in profile:
        for j in range(seg):
            a = 2 * math.pi * j / seg
            V.append([rr * math.sin(a), y, rr * math.cos(a)])
    for i in range(n - 1):
        for j in range(seg):
            a = i * seg + j
            a1 = i * seg + (j + 1) % seg
            b = (i + 1) * seg + j
            b1 = (i + 1) * seg + (j + 1) % seg
            F += [[a, b, b1], [a, b1, a1]]
    m = Mesh(V, F, color)
    keep = np.linalg.norm(np.cross(m.V[m.F[:, 1]] - m.V[m.F[:, 0]], m.V[m.F[:, 2]] - m.V[m.F[:, 0]]), axis=1) > 1e-12
    return Mesh(m.V, m.F[keep], m.C[keep], m.E[keep], m.B[keep])


def plane(w=1.0, d=1.0, color=(200, 200, 200), nx=1, nz=1):
    """Flat quad grid on y=0 facing +Y."""
    V, F = [], []
    for i in range(nz + 1):
        for j in range(nx + 1):
            V.append([-w / 2 + w * j / nx, 0.0, -d / 2 + d * i / nz])
    for i in range(nz):
        for j in range(nx):
            a = i * (nx + 1) + j
            b, c, e = a + 1, a + nx + 1, a + nx + 2
            F += [[a, c, e], [a, e, b]]
    return Mesh(V, F, color)


def torus(R=1.0, r=0.25, seg=16, seg2=8, color=(200, 200, 200)):
    V, F = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for j in range(seg2):
            b = 2 * math.pi * j / seg2
            V.append([(R + r * math.cos(b)) * math.sin(a), r * math.sin(b), (R + r * math.cos(b)) * math.cos(a)])
    for i in range(seg):
        for j in range(seg2):
            a = i * seg2 + j
            a1 = i * seg2 + (j + 1) % seg2
            b = ((i + 1) % seg) * seg2 + j
            b1 = ((i + 1) % seg) * seg2 + (j + 1) % seg2
            F += [[a, a1, b1], [a, b1, b]]
    return Mesh(V, F, color)


def wedge(sx=1.0, sy=1.0, sz=1.0, color=(200, 200, 200)):
    """Ramp: bottom on y=0, high side at z=-sz/2, slope down to z=+sz/2."""
    x, z = sx / 2, sz / 2
    V = [[-x, 0, -z], [x, 0, -z], [x, 0, z], [-x, 0, z], [-x, sy, -z], [x, sy, -z]]
    F = [[0, 2, 1], [0, 3, 2],           # bottom
         [0, 1, 5], [0, 5, 4],           # back
         [3, 4, 5], [3, 5, 2],           # slope
         [0, 4, 3], [1, 2, 5]]           # sides
    return Mesh(V, F, color)


def _triangulate(poly):
    """Ear clipping for a simple (or weakly simple, e.g. bridged holes) polygon -> index triples (CCW)."""
    pts = [tuple(float(c) for c in p) for p in poly]
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    idx = list(range(n)) if area > 0 else list(range(n))[::-1]
    tris = []
    eps = 1e-12

    def strictly_inside(p, a, b, c):
        if p == a or p == b or p == c:
            return False
        d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
        d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
        return d1 > eps and d2 > eps and d3 > eps
    guard = 0
    while len(idx) > 3 and guard < 20000:
        guard += 1
        found = False
        m_ = len(idx)
        for k in range(m_):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m_]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= eps:
                continue
            if any(strictly_inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            found = True
            break
        if not found:
            # degenerate leftovers (collinear bridge points): drop a zero-area vertex or fan the rest
            for k in range(len(idx)):
                i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
                a, b, c = pts[i0], pts[i1], pts[i2]
                cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
                if abs(cross) <= eps:
                    idx.pop(k)
                    found = True
                    break
            if not found:
                break
    if len(idx) == 3:
        a, b, c = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > eps:
            tris.append(tuple(idx))
    return tris


def extrude(poly, depth=1.0, color=(200, 200, 200), side_color=None):
    """Extrude a 2D polygon given in the XY plane along Z (centred). Great for car bodies, signs, letters."""
    pts = [tuple(p) for p in poly]
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    if area < 0:
        pts = pts[::-1]
    tris = _triangulate(pts)
    z0, z1 = -depth / 2, depth / 2
    V = [[x, y, z1] for x, y in pts] + [[x, y, z0] for x, y in pts]
    F = [[a, b, c] for a, b, c in tris] + [[c + n, b + n, a + n] for a, b, c in tris]
    cols = [color] * len(F)
    sc = side_color or color
    for i in range(n):
        j = (i + 1) % n
        F += [[i, i + n, j + n], [i, j + n, j]]
        cols += [sc, sc]
    return Mesh(V, F, np.array([_col(c) for c in cols]))


def sweep(profile, path, ups=None, color=(200, 200, 200), closed_profile=False, cap=False):
    """Sweep a 2D cross-section (list of (x, y) in the plane perpendicular to the path; y = up) along a 3D path.
    profile is ordered left->right for an open channel (e.g. U-shaped track) - faces point to the inside/up side."""
    path = np.asarray(path, dtype=np.float64)
    prof = np.asarray(profile, dtype=np.float64)
    n, k = len(path), len(prof)
    tang = np.gradient(path, axis=0)
    tang = normalize(tang)
    if ups is None:
        ups = np.tile([0, 1.0, 0], (n, 1))
    ups = np.asarray(ups, dtype=np.float64)
    V = []
    for i in range(n):
        f = tang[i]
        r = normalize(np.cross(f, ups[i]))
        u = np.cross(r, f)
        for (px, py) in prof:
            V.append(path[i] + r * px + u * py)
    F = []
    segs = k if closed_profile else k - 1
    for i in range(n - 1):
        for j in range(segs):
            a = i * k + j
            b = i * k + (j + 1) % k
            c = (i + 1) * k + j
            d = (i + 1) * k + (j + 1) % k
            F += [[a, b, d], [a, d, c]]
    m = Mesh(V, F, color)
    return m


def tube(path, r=0.1, seg=8, color=(200, 200, 200)):
    prof = [(r * math.cos(2 * math.pi * j / seg), r * math.sin(2 * math.pi * j / seg)) for j in range(seg)][::-1]
    return sweep(prof, path, color=color, closed_profile=True)


def paint_sphere_image(mesh, img, twice=True):
    """Colour a sphere-like mesh (centred at origin) with an RGB image (H,W,3 uint8) using its face directions.
    The image is mapped onto the front and (mirrored) back halves so a flag is readable from every side."""
    h, w = img.shape[:2]

    def fn(cen, nrm):
        d = normalize(cen)
        lon = np.arctan2(d[:, 0], d[:, 2])
        lat = np.arcsin(np.clip(d[:, 1], -1, 1))
        if twice:
            u = (lon / np.pi + 1) / 2
            u = np.where(u > 0.5, (u - 0.5) * 2, u * 2)
        else:
            u = (lon / np.pi + 1) / 2
        v = np.clip(0.5 - lat / (np.pi * 0.62), 0, 1)
        x = np.clip((u * (w - 1)).astype(int), 0, w - 1)
        y = np.clip((v * (h - 1)).astype(int), 0, h - 1)
        return img[y, x].astype(np.float32)
    return mesh.paint(fn)


def checker_paint(mesh, c1, c2, size=1.0):
    def fn(cen, nrm):
        k = (np.floor(cen[:, 0] / size) + np.floor(cen[:, 2] / size) + np.floor(cen[:, 1] / size)) % 2
        return np.where(k[:, None] > 0, np.array(c1, np.float32), np.array(c2, np.float32))
    return mesh.paint(fn)


def jitter_colors(mesh, amount=0.06, seed=1):
    """Slight per-face colour variation - gives the hand-made low-poly look."""
    rng = np.random.default_rng(seed)
    m = mesh.copy()
    m.C = np.clip(m.C * (1 + rng.uniform(-amount, amount, (len(m.C), 1))), 0, 1).astype(np.float32)
    return m


def subdivide(mesh, times=1):
    """Midpoint subdivision (no smoothing): every triangle -> 4. Keeps colours/emissive/bias per face.
    Use before denting/deforming meshes that have few vertices (car bodies, walls)."""
    m = mesh
    for _ in range(times):
        V = [tuple(v) for v in m.V]
        cache = {}
        F, C, E, B = [], [], [], []

        def mid(a, b):
            k = (a, b) if a < b else (b, a)
            if k not in cache:
                V.append(tuple((np.asarray(V[a]) + np.asarray(V[b])) / 2))
                cache[k] = len(V) - 1
            return cache[k]
        for fi, (a, b, c) in enumerate(m.F):
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            F += [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]]
            C += [m.C[fi]] * 4
            E += [m.E[fi]] * 4
            B += [m.B[fi]] * 4
        m = Mesh(np.array(V), np.array(F), np.array(C), np.array(E), np.array(B))
    return m


def weld(mesh, tol=1e-6):
    """Merge duplicate vertices (so deformations keep surfaces closed)."""
    key = np.round(mesh.V / tol).astype(np.int64)
    _, idx, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    return Mesh(mesh.V[idx], inv[mesh.F], mesh.C.copy(), mesh.E.copy(), mesh.B.copy())


def _seg_intersect(p1, p2, p3, p4):
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = ccw(p3, p4, p1), ccw(p3, p4, p2)
    d3, d4 = ccw(p1, p2, p3), ccw(p1, p2, p4)
    return (d1 * d2 < -1e-12) and (d3 * d4 < -1e-12)


def _area(poly):
    n = len(poly)
    return sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n)) / 2


def triangulate_with_holes(outer, holes):
    """Triangulate a polygon with holes (lists of (x, y)). Returns (points, triangles) - CCW triangles."""
    outer = [tuple(p) for p in outer]
    if _area(outer) < 0:
        outer = outer[::-1]
    poly = list(outer)
    for hole in sorted(holes, key=lambda h: -max(p[0] for p in h)):
        h = [tuple(p) for p in hole]
        if _area(h) > 0:
            h = h[::-1]          # holes clockwise
        hi = max(range(len(h)), key=lambda i: h[i][0])
        hp = h[hi]
        best, bd = None, 1e18
        for oi, op in enumerate(poly):
            d = (op[0] - hp[0]) ** 2 + (op[1] - hp[1]) ** 2
            if d >= bd:
                continue
            ok = True
            for k in range(len(poly)):
                a, b = poly[k], poly[(k + 1) % len(poly)]
                if a == op or b == op:
                    continue
                if _seg_intersect(hp, op, a, b):
                    ok = False
                    break
            if ok:
                for k in range(len(h)):
                    a, b = h[k], h[(k + 1) % len(h)]
                    if a == hp or b == hp:
                        continue
                    if _seg_intersect(hp, op, a, b):
                        ok = False
                        break
            if ok:
                best, bd = oi, d
        if best is None:
            best = 0
        ring = h[hi:] + h[:hi + 1]
        poly = poly[:best + 1] + ring + [poly[best]] + poly[best + 1:]
    tris = _triangulate(poly)
    return poly, tris


def extrude_regions(outer, regions, depth=1.0, color=(200, 200, 200), seg_regions=None):
    """Extrude a 2D outline (XY plane) along Z with coloured regions cut into both caps (windows, doors...)
    WITHOUT overlapping geometry. regions: list of (polygon, colour) lying inside `outer`.
    seg_regions: {edge_index: [(t0, t1, w_frac, colour)]} paints a centred strip on the side band of
    outer edge i -> i+1 (e.g. a windscreen on the slanted front edge). Returns a Mesh."""
    pts = [tuple(p) for p in outer]
    if _area(pts) < 0:
        pts = pts[::-1]
        if seg_regions:
            n0 = len(pts)
            seg_regions = {(n0 - 2 - k) % n0: v for k, v in seg_regions.items()}
    n = len(pts)
    z0, z1 = -depth / 2, depth / 2
    V, F, C = [], [], []

    def add_cap(poly2d, tris, z, col, flip):
        base = len(V)
        for x, y in poly2d:
            V.append([x, y, z])
        for a, b, c in tris:
            F.append([base + c, base + b, base + a] if flip else [base + a, base + b, base + c])
            C.append(col)
    holes = [r[0] for r in regions]
    poly, tris = triangulate_with_holes(pts, holes)
    add_cap(poly, tris, z1, color, False)
    add_cap(poly, tris, z0, color, True)
    for rp, rc in regions:
        rp = [tuple(p) for p in rp]
        if _area(rp) < 0:
            rp = rp[::-1]
        rt = _triangulate(rp)
        add_cap(rp, rt, z1, rc, False)
        add_cap(rp, rt, z0, rc, True)
    seg_regions = seg_regions or {}
    for i in range(n):
        j = (i + 1) % n
        p0, p1 = np.array(pts[i]), np.array(pts[j])
        cuts = seg_regions.get(i)
        if not cuts:
            b = len(V)
            V += [[p0[0], p0[1], z1], [p0[0], p0[1], z0], [p1[0], p1[1], z0], [p1[0], p1[1], z1]]
            F += [[b, b + 1, b + 2], [b, b + 2, b + 3]]
            C += [color, color]
            continue
        t0, t1, wf, rc = cuts[0]
        ts = [0.0, t0, t1, 1.0]
        zs = [z1, depth / 2 * wf, -depth / 2 * wf, z0]
        for a in range(3):
            for c in range(3):
                q0 = p0 + (p1 - p0) * ts[a]
                q1 = p0 + (p1 - p0) * ts[a + 1]
                za, zb = zs[c], zs[c + 1]
                b = len(V)
                V += [[q0[0], q0[1], za], [q0[0], q0[1], zb], [q1[0], q1[1], zb], [q1[0], q1[1], za]]
                F += [[b, b + 1, b + 2], [b, b + 2, b + 3]]
                col = rc if (a == 1 and c == 1) else color
                C += [col, col]
    return Mesh(np.array(V, np.float64), np.array(F), np.array([_col(c) for c in C]))
