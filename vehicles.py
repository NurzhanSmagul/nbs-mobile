"""Low-poly cars that can be dented, lose parts and flash police lights.

car = Car(kind='sedan', color=(220, 40, 40))
objs = car.objs(pos, R, wheel_spin=angle, steer=0.2, t=time)    # list of Obj to add to the scene
car.dent(point_world, dir_world, radius=0.8, depth=0.35, pos=pos, R=R)   # crumple the body where it hit
part = car.detach('door_l')   # -> (mesh, local_offset) to simulate as flying debris, removed from the car
Car faces +Z, wheels on y=0 (ground), centre between the axles at the origin.
"""
import math
import numpy as np

from .math3d import rot_x, rot_y, rot_z, normalize
from .mesh import Mesh, merge, box, cylinder, extrude, subdivide, weld, icosphere, extrude_regions
from .scene import Obj

GLASS = (60, 80, 110)
TIRE = (32, 32, 36)
RIM = (190, 192, 200)

GLASS_SEGS = {   # (i, j, t0, t1): windscreen / rear window on body-profile segment i->j
    'sedan': [(3, 4, 0.1, 0.9), (5, 6, 0.08, 0.92)], 'sports': [(2, 3, 0.1, 0.9), (4, 5, 0.08, 0.92)],
    'suv': [(0, 1, 0.6, 0.92), (3, 4, 0.08, 0.92)], 'truck': [(4, 5, 0.05, 0.6)], 'bus': [(3, 4, 0.05, 0.45), (0, 1, 0.62, 0.9)],
    'van': [(2, 3, 0.08, 0.9), (0, 1, 0.62, 0.92)], 'kart': []}

PROFILES = {
    #        length, width, height, wheel r, axle offset, body profile (x along length, y up), window profile
    'sedan': (4.4, 1.85, 1.45, 0.36, 1.35,
              [(-2.2, 0.32), (-2.2, 0.92), (-1.75, 1.0), (-1.15, 1.04), (-0.7, 1.45), (0.5, 1.45), (1.1, 1.06), (2.0, 0.96), (2.25, 0.8), (2.25, 0.32)],
              [(-1.08, 1.06), (-0.66, 1.4), (0.46, 1.4), (1.02, 1.08)]),
    'sports': (4.3, 1.95, 1.2, 0.36, 1.4,
               [(-2.15, 0.3), (-2.15, 0.85), (-1.6, 0.92), (-0.75, 1.2), (0.3, 1.2), (1.1, 0.88), (2.15, 0.7), (2.2, 0.3)],
               [(-1.5, 0.93), (-0.72, 1.16), (0.28, 1.16), (1.02, 0.9)]),
    'suv': (4.7, 2.0, 1.85, 0.42, 1.5,
            [(-2.35, 0.4), (-2.35, 1.75), (-2.2, 1.85), (0.9, 1.85), (1.5, 1.25), (2.35, 1.15), (2.4, 0.4)],
            [(-2.15, 1.25), (-2.1, 1.78), (0.85, 1.78), (1.4, 1.27)]),
    'truck': (6.4, 2.3, 2.9, 0.5, 2.2,
              [(-3.2, 0.5), (-3.2, 2.9), (1.4, 2.9), (1.4, 2.6), (2.3, 2.55), (3.2, 1.6), (3.2, 0.5)],
              [(1.5, 1.7), (1.5, 2.45), (2.25, 2.45), (2.95, 1.7)]),
    'bus': (9.0, 2.5, 3.0, 0.5, 3.3,
            [(-4.5, 0.45), (-4.5, 3.0), (4.3, 3.0), (4.5, 2.6), (4.5, 0.45)],
            [(-4.3, 1.6), (-4.3, 2.6), (4.35, 2.6), (4.45, 1.6)]),
    'van': (4.9, 1.95, 2.0, 0.4, 1.6,
            [(-2.45, 0.38), (-2.45, 2.0), (1.2, 2.0), (2.1, 1.2), (2.45, 1.0), (2.45, 0.38)],
            [(0.2, 1.3), (0.2, 1.9), (1.15, 1.9), (1.95, 1.25)]),
    'kart': (2.0, 1.3, 0.55, 0.22, 0.75,
             [(-1.0, 0.12), (-1.0, 0.4), (0.6, 0.45), (1.0, 0.3), (1.0, 0.12)],
             None),
}


class Car:
    def __init__(self, kind='sedan', color=(220, 40, 40), police=False, taxi=False, number=None, seed=0, detail=2):
        if police:
            kind = kind if kind in PROFILES else 'sedan'
        L, Wd, Hh, wr, ax, prof, win = PROFILES[kind]
        self.kind, self.color, self.police, self.taxi = kind, color, police, taxi
        self.L, self.W, self.Hh, self.wr, self.ax = L, Wd, Hh, wr, ax
        rot = rot_y(-math.pi / 2)        # profile x (length) -> world +Z
        body_col = (245, 245, 245) if police else ((250, 200, 40) if taxi else color)
        regions = []
        dz0, dz1 = -0.6, 0.9
        self.door_poly = None
        if win is not None:
            regions.append((win, GLASS))
            if kind in ('sedan', 'sports', 'suv', 'van'):
                wy = min(p[1] for p in win) - 0.06
                self.door_poly = [(dz0 + 0.05, 0.42), (dz1 - 0.05, 0.42), (dz1 - 0.05, wy), (dz0 + 0.05, wy)]
                dcol = tuple(int(c * 0.9) for c in body_col)
                regions.append((self.door_poly, dcol))
        segs = {}
        for (i, j, t0, t1) in GLASS_SEGS.get(kind, []):
            segs[i] = [(t0, t1, 0.82, GLASS)]
        body = extrude_regions(prof, regions, Wd * 0.94, body_col, seg_regions=segs).transformed(R=rot)
        if police:   # black lower half
            body = body.paint(lambda c, n: np.where(((c[:, 1] < Hh * 0.45) & (np.abs(body.C - np.array(GLASS) / 255).sum(1) > 0.05))[:, None],
                                                    np.array([30, 30, 34.0]), body.C * 255))
        body = weld(subdivide(body, detail))
        self.body = body
        self.body_rest = body.V.copy()
        self.body_col = body_col
        parts = {}
        # lights
        fz, bz = L / 2, -L / 2
        hl = merge([box(0.34, 0.14, 0.06, (255, 250, 220)).moved(s * Wd * 0.33, prof[-2][1] * 0.82 if kind != 'bus' else 0.9, fz + 0.03) for s in (-1, 1)]).emissive().decal(-0.05)
        tl = merge([box(0.3, 0.14, 0.06, (230, 30, 30)).moved(s * Wd * 0.34, 0.75 if kind != 'kart' else 0.3, bz - 0.03) for s in (-1, 1)]).emissive().decal(-0.05)
        parts['lights'] = merge([hl, tl])
        bump = merge([box(Wd * 0.96, 0.16, 0.16, (40, 40, 44)).moved(0, 0.36 if kind != 'kart' else 0.15, fz + 0.02),
                      box(Wd * 0.96, 0.16, 0.16, (40, 40, 44)).moved(0, 0.36 if kind != 'kart' else 0.15, bz - 0.02)])
        parts['bumpers'] = bump
        if police:
            parts['siren_base'] = box(0.9, 0.08, 0.32, (40, 40, 44)).moved(0, Hh + 0.04, -0.15)
        if taxi:
            parts['taxi_sign'] = box(0.6, 0.18, 0.25, (250, 250, 240)).moved(0, Hh + 0.09, -0.15)
        if kind == 'kart':
            parts['seat'] = box(0.5, 0.5, 0.15, (40, 40, 44)).moved(0, 0.55, -0.35)
            parts['wheel_s'] = cylinder(0.16, 0.04, 10, (40, 40, 44)).transformed(R=rot_x(1.1)).moved(0, 0.62, 0.25)
        self.parts = parts
        wheel = merge([cylinder(wr, 0.26 * (wr / 0.36), 12, TIRE).transformed(R=rot_z(math.pi / 2)),
                       cylinder(wr * 0.55, 0.28 * (wr / 0.36), 8, RIM).transformed(R=rot_z(math.pi / 2)).decal(-0.01)])
        self.wheel = wheel
        wx = Wd * 0.47 + 0.11 * (wr / 0.36)
        self.wheel_pos = {'wheel_fl': np.array([wx, wr, ax]), 'wheel_fr': np.array([-wx, wr, ax]),
                          'wheel_rl': np.array([wx, wr, -ax]), 'wheel_rr': np.array([-wx, wr, -ax])}
        if kind in ('truck', 'bus'):
            self.wheel_pos['wheel_rl'][2] = -ax * 0.85
            self.wheel_pos['wheel_rr'][2] = -ax * 0.85
        self.missing = set()
        self.smoke = 0.0        # 0..1 damage smoke amount (game can read it)
        self.damage = 0.0

    # ------------------------------------------------------------------ damage
    def dent(self, point, direction, radius=0.8, depth=0.35, pos=(0, 0, 0), R=None, seed=0):
        """Crumple the body. point/direction are WORLD (direction = the way the impact pushes INTO the car).
        pos/R = the car transform at impact time."""
        R = np.eye(3) if R is None else np.asarray(R)
        p = (np.asarray(point, np.float64) - np.asarray(pos, np.float64)) @ R
        d = normalize(np.asarray(direction, np.float64) @ R)
        V = self.body.V
        dist = np.linalg.norm(V - p, axis=1)
        w = np.clip(1 - dist / radius, 0, 1)
        w = w * w * (3 - 2 * w)
        rng = np.random.default_rng(seed + int(self.damage * 1000))
        noise = rng.normal(0, 0.18, (len(V), 3)) * w[:, None] * depth
        V = V + d[None, :] * (w * depth)[:, None] + noise
        # never push below the floor of the car
        V[:, 1] = np.maximum(V[:, 1], 0.12)
        self.body = Mesh(V, self.body.F, self.body.C, self.body.E, self.body.B)
        self.damage = min(1.0, self.damage + depth * 0.6)
        self.smoke = min(1.0, self.damage)
        # scratches: darken the dented faces a little
        cen = V[self.body.F].mean(1)
        fw = np.clip(1 - np.linalg.norm(cen - p, axis=1) / radius, 0, 1)
        self.body.C = np.clip(self.body.C * (1 - 0.35 * fw[:, None]), 0, 1).astype(np.float32)

    def detach(self, name):
        """Remove a part ('door_l', 'door_r', 'bumpers', 'wheel_fl'...). Returns (mesh_in_car_space, centre) for debris physics."""
        if name in self.missing:
            return None
        if name.startswith('wheel'):
            if name not in self.wheel_pos:
                return None
            self.missing.add(name)
            c = self.wheel_pos[name].copy()
            return self.wheel, c
        if name in ('door_l', 'door_r') and self.door_poly is not None:
            s = 1 if name == 'door_l' else -1
            xs = [p[0] for p in self.door_poly]
            ys = [p[1] for p in self.door_poly]
            cz, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            cx = s * (self.W * 0.47)
            cen = self.body.V[self.body.F].mean(1)
            inside = (np.abs(cen[:, 0] - cx) < 0.03) & (cen[:, 2] > min(xs)) & (cen[:, 2] < max(xs)) & (cen[:, 1] > min(ys)) & (cen[:, 1] < max(ys))
            self.body.C[inside] = np.array([0.12, 0.12, 0.14], np.float32)
            self.missing.add(name)
            panel = box(0.06, max(ys) - min(ys), max(xs) - min(xs), tuple(int(c * 0.9) for c in self.body_col))
            return panel, np.array([cx, cy, cz])
        m = self.parts.get(name)
        if m is None:
            return None
        self.missing.add(name)
        c = m.center.copy()
        return m.moved(*(-c)), c

    def reset(self):
        self.body = Mesh(self.body_rest.copy(), self.body.F, self.body.C, self.body.E, self.body.B)
        self.missing = set()
        self.damage = self.smoke = 0.0

    # ------------------------------------------------------------------ drawing
    def objs(self, pos=(0, 0, 0), R=None, wheel_spin=0.0, steer=0.0, t=0.0, shadow=True, outline=True):
        R = np.eye(3) if R is None else np.asarray(R)
        pos = np.asarray(pos, np.float64)
        out = [Obj(self.body, pos=pos, rot=R, outline=outline, shadow=shadow,
                   shadow_pts=(np.array([[x, y, z] for x in (-self.W / 2, self.W / 2) for y in (0.2, self.Hh) for z in (-self.L / 2, self.L / 2)]) @ R.T + pos))]
        for nm, m in self.parts.items():
            if nm in self.missing:
                continue
            out.append(Obj(m, pos=pos, rot=R, outline=outline and nm not in ('lights',), shadow=False))
        if self.police and 'siren_base' not in self.missing:
            on = int(t * 6) % 2
            lb = merge([box(0.36, 0.14, 0.26, (255, 40, 40) if on else (90, 20, 20)).moved(0.22, self.Hh + 0.15, -0.15),
                        box(0.36, 0.14, 0.26, (40, 90, 255) if not on else (20, 30, 90)).moved(-0.22, self.Hh + 0.15, -0.15)]).emissive()
            out.append(Obj(lb, pos=pos, rot=R, outline=False, shadow=False))
        for nm, wp in self.wheel_pos.items():
            if nm in self.missing:
                continue
            Rw = rot_x(wheel_spin)
            if nm in ('wheel_fl', 'wheel_fr'):
                Rw = rot_y(steer) @ Rw
            out.append(Obj(self.wheel, pos=pos + R @ wp, rot=R @ Rw, outline=outline, shadow=False, bias=-0.12))
        return out

    def light_points(self, pos=(0, 0, 0), R=None):
        """World positions of the head- and tail-lights (for glow sprites)."""
        R = np.eye(3) if R is None else np.asarray(R)
        pts = [np.array([s * self.W * 0.33, 0.8, self.L / 2 + 0.05]) for s in (-1, 1)]
        return [np.asarray(pos) + R @ p for p in pts]
