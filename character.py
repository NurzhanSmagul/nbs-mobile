"""Rigged low-poly characters with faces, expressions and procedural animations.

Styles
  'stick'  - NBS brand style: big round white head with a cartoon face, small clothed torso, thin dark limbs
  'bean'   - jelly-bean body with a face (party / elimination games)
  'blocky' - cube head + box body/limbs (voxel games)

Character faces +Z, up +Y. Its LEFT side is +X, its RIGHT side is -X.
Pose = dict of joint -> (pitch, yaw, roll) radians (missing joints = 0):
  root   : whole-body tilt; extra keys 'y' (vertical offset, m)
  spine, head
  arm_l, arm_r     shoulder: pitch<0 swings the arm FORWARD, roll>0 raises the LEFT arm sideways, roll<0 raises the RIGHT arm
  fore_l, fore_r   elbow: pitch<0 bends the forearm forward
  leg_l, leg_r     hip: pitch<0 swings the leg FORWARD
  shin_l, shin_r   knee: pitch>0 bends the knee (shin goes back)
Use the ready animations in ANIM (anim(name, t, **kw)) - they return pose dicts you can blend with blend_pose().
"""
import math
import numpy as np

from .math3d import rot_x, rot_y, rot_z, normalize
from .mesh import Mesh, merge, icosphere, cylinder, capsule, box, cone, torus, uv_sphere, paint_sphere_image
from .scene import Obj

BLACK = (34, 32, 38)
WHITE = (250, 250, 246)

PART_GROUPS = {'pelvis': 2, 'torso': 2, 'head': 1, 'face': 1, 'arm_l': 3, 'arm_r': 4, 'fore_l': 3, 'fore_r': 4,
               'leg_l': 5, 'leg_r': 6, 'shin_l': 5, 'shin_r': 6, 'acc': 7, 'hand_item': 8}


def _R(p=0.0, y=0.0, r=0.0):
    return rot_y(y) @ rot_x(p) @ rot_z(r)


class Character:
    """Build once, then call .obj(pos, yaw, pose, expression) every frame."""

    def __init__(self, style='stick', color=(60, 120, 225), skin=WHITE, limb=BLACK, height=1.8, lod=0, hat=None,
                 item=None, item_color=None, pattern_img=None, cape=None, name='', shoes=None, belt=None, seed=0):
        self.style = style
        self.color = color
        self.skin = skin
        self.limb = limb
        self.height = height
        self.lod = lod
        self.hat = hat
        self.item = item
        self.item_color = item_color
        self.pattern_img = pattern_img
        self.cape = cape
        self.name = name
        self.shoes = shoes or (60, 52, 50)
        self.belt = belt
        self._cache = {}
        self._build_skeleton()

    # ------------------------------------------------------------------ skeleton
    def _build_skeleton(self):
        h = self.height
        s = h / 1.8
        st = self.style
        if st == 'stick':
            hip = 0.82 * s
            self.J = {   # joint: (parent, offset from parent joint)
                'pelvis': (None, (0, hip, 0)),
                'torso': ('pelvis', (0, 0.0, 0)),
                'head': ('torso', (0, 0.42 * s, 0)),
                'arm_l': ('torso', (0.2 * s, 0.36 * s, 0)), 'arm_r': ('torso', (-0.2 * s, 0.36 * s, 0)),
                'fore_l': ('arm_l', (0, -0.3 * s, 0)), 'fore_r': ('arm_r', (0, -0.3 * s, 0)),
                'leg_l': ('pelvis', (0.09 * s, 0, 0)), 'leg_r': ('pelvis', (-0.09 * s, 0, 0)),
                'shin_l': ('leg_l', (0, -0.41 * s, 0)), 'shin_r': ('leg_r', (0, -0.41 * s, 0)),
            }
        elif st == 'bean':
            hip = 0.32 * s
            self.J = {
                'pelvis': (None, (0, hip, 0)),
                'torso': ('pelvis', (0, 0.0, 0)),
                'head': ('torso', (0, 0.0, 0)),
                'arm_l': ('torso', (0.36 * s, 0.62 * s, 0)), 'arm_r': ('torso', (-0.36 * s, 0.62 * s, 0)),
                'fore_l': ('arm_l', (0, -0.2 * s, 0)), 'fore_r': ('arm_r', (0, -0.2 * s, 0)),
                'leg_l': ('pelvis', (0.15 * s, 0.05 * s, 0)), 'leg_r': ('pelvis', (-0.15 * s, 0.05 * s, 0)),
                'shin_l': ('leg_l', (0, -0.16 * s, 0)), 'shin_r': ('leg_r', (0, -0.16 * s, 0)),
            }
        else:  # blocky
            hip = 0.75 * s
            self.J = {
                'pelvis': (None, (0, hip, 0)),
                'torso': ('pelvis', (0, 0.0, 0)),
                'head': ('torso', (0, 0.62 * s, 0)),
                'arm_l': ('torso', (0.3 * s, 0.6 * s, 0)), 'arm_r': ('torso', (-0.3 * s, 0.6 * s, 0)),
                'fore_l': ('arm_l', (0, -0.35 * s, 0)), 'fore_r': ('arm_r', (0, -0.35 * s, 0)),
                'leg_l': ('pelvis', (0.1 * s, 0, 0)), 'leg_r': ('pelvis', (-0.1 * s, 0, 0)),
                'shin_l': ('leg_l', (0, -0.4 * s, 0)), 'shin_r': ('leg_r', (0, -0.4 * s, 0)),
            }
        self.order = ['pelvis', 'torso', 'head', 'arm_l', 'arm_r', 'fore_l', 'fore_r', 'leg_l', 'leg_r', 'shin_l', 'shin_r']

    # ------------------------------------------------------------------ meshes per part (in joint space)
    def _face(self, expression, R):
        """face meshes attached to the head, head centre at origin, radius R, facing +Z"""
        parts = []
        lod = self.lod
        sub = 1 if lod == 0 else 0

        def on_head(yaw, pitch, depth=0.0):
            d = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)])
            return d * (R + depth)

        def orient(m, yaw, pitch):
            return m.transformed(R=rot_y(yaw) @ rot_x(-pitch))
        e = expression
        ex, ey = 0.36, 0.16
        for side in (-1, 1):
            yaw = side * ex
            if e in ('dead',):
                for a in (0.7, -0.7):
                    b = box(0.05 * R, 0.3 * R, 0.04 * R, BLACK).transformed(R=rot_z(a))
                    parts.append(orient(b, yaw, ey).transformed(t=on_head(yaw, ey, -0.01 * R)))
                continue
            if e in ('happy_closed', 'laugh'):
                arc = torus(0.1 * R, 0.025 * R, 8, 4, BLACK).transformed(R=rot_x(math.pi / 2))
                keep = arc.V[arc.F].mean(1)[:, 1] > 0
                arc = Mesh(arc.V, arc.F[keep], arc.C[keep])
                parts.append(orient(arc, yaw, ey).transformed(t=on_head(yaw, ey, -0.02 * R)))
                continue
            big = e in ('shock', 'scared')
            sx, sy = (0.13, 0.19) if not big else (0.17, 0.22)
            eye = icosphere(1.0, sub, BLACK).scaled(sx * R, sy * R, 0.07 * R)
            parts.append(orient(eye, yaw, ey).transformed(t=on_head(yaw, ey, -0.03 * R)))
            hl = icosphere(1.0, 0, WHITE).scaled(0.045 * R, 0.05 * R, 0.03 * R)
            parts.append(orient(hl, yaw + 0.05, ey + 0.08).transformed(t=on_head(yaw + 0.05, ey + 0.08, 0.035 * R)))
            if e in ('angry', 'determined'):
                br = box(0.3 * R, 0.06 * R, 0.05 * R, BLACK).transformed(R=rot_z(-side * 0.45))
                parts.append(orient(br, yaw, ey + 0.32).transformed(t=on_head(yaw, ey + 0.32, 0.0)))
            if e == 'sad':
                br = box(0.26 * R, 0.05 * R, 0.05 * R, BLACK).transformed(R=rot_z(side * 0.4))
                parts.append(orient(br, yaw, ey + 0.32).transformed(t=on_head(yaw, ey + 0.32, 0.0)))
        my = -0.3
        mouth_col = (120, 28, 40)
        if e in ('happy', 'happy_closed', 'cheer', 'laugh'):
            half = icosphere(1.0, sub + 1, mouth_col).scaled(0.3 * R, 0.2 * R if e != 'happy' else 0.14 * R, 0.08 * R)
            keep = half.V[half.F].mean(1)[:, 1] < 0.01 * R
            half = Mesh(half.V, half.F[keep], half.C[keep])
            parts.append(orient(half, 0, my + 0.08).transformed(t=on_head(0, my + 0.08, -0.04 * R)))
        elif e in ('shock', 'scared', 'scream'):
            o = icosphere(1.0, sub, mouth_col).scaled(0.13 * R, 0.17 * R, 0.07 * R)
            parts.append(orient(o, 0, my).transformed(t=on_head(0, my, -0.03 * R)))
        elif e in ('angry', 'determined'):
            m = box(0.32 * R, 0.08 * R, 0.06 * R, BLACK).transformed(R=rot_z(0.0))
            parts.append(orient(m, 0, my).transformed(t=on_head(0, my, -0.01 * R)))
        elif e == 'sad':
            arc = torus(0.13 * R, 0.03 * R, 8, 4, BLACK).transformed(R=rot_x(math.pi / 2))
            keep = arc.V[arc.F].mean(1)[:, 1] > 0
            arc = Mesh(arc.V, arc.F[keep], arc.C[keep])
            parts.append(orient(arc, 0, my - 0.05).transformed(t=on_head(0, my - 0.05, -0.02 * R)))
        elif e == 'dead':
            m = box(0.25 * R, 0.05 * R, 0.05 * R, BLACK)
            parts.append(orient(m, 0, my).transformed(t=on_head(0, my, -0.01 * R)))
        else:   # neutral / smile
            arc = torus(0.16 * R, 0.03 * R, 10, 4, BLACK).transformed(R=rot_x(math.pi / 2))
            keep = arc.V[arc.F].mean(1)[:, 1] < -0.02 * R
            arc = Mesh(arc.V, arc.F[keep], arc.C[keep])
            parts.append(orient(arc, 0, my + 0.15).transformed(t=on_head(0, my + 0.15, -0.02 * R)))
        return merge(parts).decal(-0.035 * R / 0.3)

    def _hat(self, R):
        m = self._hat_mesh(R)
        return None if m is None else m.decal(-0.03)

    def _hat_mesh(self, R):
        h = self.hat
        if not h:
            return None
        if isinstance(h, tuple):
            kind, col = h
        else:
            kind, col = h, (220, 50, 50)
        if kind == 'cap':
            dome = icosphere(R * 1.08, 1, col)
            keep = dome.V[dome.F].mean(1)[:, 1] > 0.25 * R
            dome = Mesh(dome.V, dome.F[keep], dome.C[keep])
            brim = cylinder(R * 0.55, 0.05 * R, 10, col, base_y=0.25 * R).scaled(1, 1, 1.4).moved(0, 0, 0.55 * R)
            return merge([dome, brim])
        if kind == 'party':
            return cone(0.42 * R, 0.9 * R, 10, col, base_y=0.75 * R)
        if kind == 'crown':
            ring = cylinder(0.62 * R, 0.35 * R, 10, (246, 196, 50), base_y=0.7 * R, caps=False).double_sided()
            spikes = merge([cone(0.12 * R, 0.3 * R, 5, (246, 196, 50), base_y=1.0 * R).moved(0.55 * R * math.sin(a), 0, 0.55 * R * math.cos(a))
                            for a in np.linspace(0, 2 * math.pi, 7)[:-1]])
            return merge([ring, spikes])
        if kind == 'helmet':
            dome = icosphere(R * 1.08, 1, col)
            keep = dome.V[dome.F].mean(1)[:, 1] > 0.05 * R
            dome = Mesh(dome.V, dome.F[keep], dome.C[keep])
            crest = box(0.1 * R, 0.35 * R, 1.3 * R, (200, 40, 40)).moved(0, 1.15 * R, -0.05 * R)
            return merge([dome.double_sided(), crest])
        if kind == 'horns':
            return merge([cone(0.12 * R, 0.5 * R, 6, (240, 230, 210)).transformed(R=rot_z(-s * 0.6), t=(s * 0.6 * R, 0.6 * R, 0)) for s in (-1, 1)])
        if kind == 'hard_hat':
            dome = icosphere(R * 1.06, 1, (250, 200, 40))
            keep = dome.V[dome.F].mean(1)[:, 1] > 0.2 * R
            dome = Mesh(dome.V, dome.F[keep], dome.C[keep])
            brim = cylinder(R * 1.2, 0.05 * R, 12, (250, 200, 40), base_y=0.2 * R)
            return merge([dome, brim])
        if kind == 'tophat':
            return merge([cylinder(R * 0.9, 0.05 * R, 12, (30, 30, 34), base_y=0.75 * R),
                          cylinder(R * 0.55, 0.75 * R, 12, (30, 30, 34), base_y=0.78 * R)])
        return None

    def _item_mesh(self, s):
        it = self.item
        col = self.item_color
        if not it:
            return None
        if it == 'sword':
            return merge([box(0.05 * s, 0.75 * s, 0.02 * s, col or (225, 230, 240)).moved(0, -0.45 * s, 0.0),
                          box(0.2 * s, 0.04 * s, 0.05 * s, (200, 160, 60)).moved(0, -0.08 * s, 0),
                          box(0.04 * s, 0.16 * s, 0.04 * s, (90, 60, 40)).moved(0, 0.02 * s, 0)]).transformed(R=rot_x(math.pi / 2 + 0.6))
        if it == 'axe':
            return merge([box(0.04 * s, 0.7 * s, 0.04 * s, (110, 70, 40)).moved(0, -0.25 * s, 0),
                          box(0.04 * s, 0.2 * s, 0.22 * s, col or (190, 195, 205)).moved(0, -0.55 * s, 0.1 * s)]).transformed(R=rot_x(math.pi / 2 + 0.6))
        if it == 'spear':
            return merge([cylinder(0.02 * s, 1.5 * s, 6, (120, 80, 45)), cone(0.05 * s, 0.2 * s, 6, (210, 215, 225), base_y=0.75 * s)]).transformed(R=rot_x(math.pi / 2 + 0.3))
        if it == 'shield':
            return cylinder(0.28 * s, 0.05 * s, 12, col or (60, 100, 210)).transformed(R=rot_z(math.pi / 2)).moved(0.06 * s, 0, 0)
        if it == 'bow':
            arc = torus(0.35 * s, 0.02 * s, 12, 4, (120, 80, 45))
            keep = arc.V[arc.F].mean(1)[:, 2] > 0.05 * s
            return Mesh(arc.V, arc.F[keep], arc.C[keep]).transformed(R=rot_z(math.pi / 2))
        if it == 'hammer':
            return merge([box(0.04 * s, 0.5 * s, 0.04 * s, (110, 70, 40)).moved(0, -0.15 * s, 0),
                          box(0.12 * s, 0.12 * s, 0.25 * s, col or (150, 150, 160)).moved(0, -0.4 * s, 0)]).transformed(R=rot_x(math.pi / 2 + 0.6))
        if it == 'flag':
            return merge([cylinder(0.015 * s, 1.2 * s, 6, (200, 200, 200)).moved(0, 0.3 * s, 0),
                          box(0.02 * s, 0.3 * s, 0.45 * s, col or (220, 40, 40)).moved(0, 0.75 * s, 0.24 * s)])
        if it == 'torch':
            return merge([cylinder(0.03 * s, 0.5 * s, 6, (110, 70, 40)).moved(0, 0.1 * s, 0),
                          cone(0.08 * s, 0.25 * s, 6, (255, 170, 40), base_y=0.35 * s).emissive()])
        return None

    def _parts(self, expression):
        s = self.height / 1.8
        lod = self.lod
        seg = 8 if lod == 0 else 5
        st = self.style
        P = {}
        col = self.color
        if st == 'stick':
            R = 0.3 * s
            sub = 2 if lod == 0 else 1
            head = icosphere(R, sub, self.skin).moved(0, R * 0.95, 0)
            P['head'] = merge([head, self._face(expression, R).moved(0, R * 0.95, 0), (self._hat(R) or None) and self._hat(R).moved(0, R * 0.95, 0)])
            torso = capsule(0.17 * s, 0.5 * s, seg, 3, col).moved(0, 0.2 * s, 0)
            extra = []
            if self.belt:
                extra.append(cylinder(0.175 * s, 0.05 * s, seg, self.belt).moved(0, 0.06 * s, 0))
            if self.pattern_img is not None:
                torso = paint_sphere_image(torso.moved(0, -0.2 * s, 0), self.pattern_img).moved(0, 0.2 * s, 0)
            if self.cape:
                cp = box(0.36 * s, 0.6 * s, 0.03 * s, self.cape).moved(0, 0.1 * s, -0.17 * s).transformed(R=rot_x(-0.12))
                extra.append(cp)
            P['torso'] = merge([torso] + extra)
            limb_r = 0.045 * s
            for sd in ('l', 'r'):
                P['arm_' + sd] = cylinder(limb_r, 0.3 * s, 5 if lod else 6, self.limb).moved(0, -0.15 * s, 0)
                hand = icosphere(0.06 * s, 0 if lod else 1, self.limb).moved(0, -0.31 * s, 0)
                fore = [cylinder(limb_r, 0.3 * s, 5 if lod else 6, self.limb).moved(0, -0.15 * s, 0), hand]
                if sd == 'r':
                    im = self._item_mesh(s)
                    if im is not None:
                        fore.append(im.moved(0, -0.31 * s, 0))
                P['fore_' + sd] = merge(fore)
                P['leg_' + sd] = cylinder(limb_r * 1.1, 0.41 * s, 5 if lod else 6, self.limb).moved(0, -0.205 * s, 0)
                shoe = box(0.11 * s, 0.07 * s, 0.2 * s, self.shoes).moved(0, -0.41 * s, 0.04 * s)
                P['shin_' + sd] = merge([cylinder(limb_r * 1.1, 0.41 * s, 5 if lod else 6, self.limb).moved(0, -0.205 * s, 0), shoe])
        elif st == 'bean':
            body = capsule(0.36 * s, 1.15 * s, 10 if lod == 0 else 7, 4 if lod == 0 else 3, col).moved(0, 0.55 * s, 0)
            if self.pattern_img is not None:
                body = paint_sphere_image(body.moved(0, -0.6 * s, 0), self.pattern_img).moved(0, 0.6 * s, 0)
            visor = icosphere(1.0, 1 if lod == 0 else 0, WHITE).scaled(0.3 * s, 0.22 * s, 0.12 * s).moved(0, 0.82 * s, 0.27 * s).decal(-0.02)
            face = self._face(expression, 0.36 * s).moved(0, 0.84 * s, 0.0).decal(-0.05)
            P['torso'] = merge([body, visor, face, (self._hat(0.36 * s) or None) and self._hat(0.36 * s).moved(0, 1.0 * s, 0)])
            P['head'] = None
            for sd in ('l', 'r'):
                P['arm_' + sd] = capsule(0.07 * s, 0.24 * s, 6, 2, col).moved(0, -0.1 * s, 0)
                fore = [icosphere(0.08 * s, 0, col).moved(0, -0.05 * s, 0)]
                if sd == 'r':
                    im = self._item_mesh(s)
                    if im is not None:
                        fore.append(im.moved(0, -0.08 * s, 0))
                P['fore_' + sd] = merge(fore)
                P['leg_' + sd] = capsule(0.085 * s, 0.22 * s, 6, 2, col).moved(0, -0.08 * s, 0)
                P['shin_' + sd] = box(0.15 * s, 0.08 * s, 0.22 * s, self.shoes).moved(0, -0.06 * s, 0.03 * s)
        else:  # blocky
            hs = 0.42 * s
            head = box(hs, hs, hs, self.skin).moved(0, hs / 2, 0)
            face = self._face(expression, hs * 0.55).scaled(1, 1, 0.6).moved(0, hs / 2, hs * 0.2)
            P['head'] = merge([head, face, (self._hat(hs * 0.55) or None) and self._hat(hs * 0.55).moved(0, hs / 2, 0)])
            P['torso'] = box(0.45 * s, 0.6 * s, 0.24 * s, col).moved(0, 0.3 * s, 0)
            for sd in ('l', 'r'):
                P['arm_' + sd] = box(0.15 * s, 0.35 * s, 0.15 * s, col).moved(0, -0.175 * s, 0)
                fore = [box(0.14 * s, 0.35 * s, 0.14 * s, self.skin).moved(0, -0.175 * s, 0)]
                if sd == 'r':
                    im = self._item_mesh(s)
                    if im is not None:
                        fore.append(im.moved(0, -0.33 * s, 0))
                P['fore_' + sd] = merge(fore)
                P['leg_' + sd] = box(0.18 * s, 0.4 * s, 0.18 * s, self.limb).moved(0, -0.2 * s, 0)
                P['shin_' + sd] = box(0.18 * s, 0.4 * s, 0.2 * s, self.shoes).moved(0, -0.2 * s, 0.01 * s)
        P['pelvis'] = None
        return P

    def _rig(self, expression):
        if expression in self._cache:
            return self._cache[expression]
        P = self._parts(expression)
        meshes, pidx, groups = [], [], []
        for i, name in enumerate(self.order):
            m = P.get(name)
            if m is None or len(m.F) == 0:
                continue
            meshes.append(m)
            pidx.append(np.full(len(m.V), i, np.int32))
            groups.append(np.full(len(m.F), PART_GROUPS.get(name, 0), np.int32))
        mesh = merge(meshes)
        rig = (mesh, np.concatenate(pidx), np.concatenate(groups))
        self._cache[expression] = rig
        return rig

    # ------------------------------------------------------------------ posing
    def joint_transforms(self, pose=None):
        pose = pose or {}
        Rs, Ts = {}, {}
        for name in self.order:
            parent, off = self.J[name]
            p, y, r = pose.get(name, (0.0, 0.0, 0.0))
            Rl = _R(p, y, r)
            if parent is None:
                rp, yp, rr = pose.get('root', (0.0, 0.0, 0.0))
                Rr = _R(rp, yp, rr)
                Rs[name] = Rr @ Rl
                Ts[name] = Rr @ np.asarray(off, np.float64) + np.array([0, pose.get('y', 0.0), 0])
            else:
                Rs[name] = Rs[parent] @ Rl
                Ts[name] = Ts[parent] + Rs[parent] @ np.asarray(off, np.float64)
        return Rs, Ts

    def posed(self, pose=None, expression='happy'):
        mesh, pidx, groups = self._rig(expression)
        Rs, Ts = self.joint_transforms(pose)
        Rarr = np.stack([Rs[n] for n in self.order])
        Tarr = np.stack([Ts[n] for n in self.order])
        V = np.einsum('nij,nj->ni', Rarr[pidx], mesh.V) + Tarr[pidx]
        return mesh, V, groups

    def obj(self, pos=(0, 0, 0), yaw=0.0, pose=None, expression='happy', scale=1.0, tint=None, outline=True, shadow=True,
            shadow_plane=None, rot=None):
        mesh, V, groups = self.posed(pose, expression)
        R = rot if rot is not None else rot_y(yaw)
        sub = V[:: max(1, len(V) // 120)]
        sp = (sub * scale) @ R.T + np.asarray(pos, np.float64)
        return Obj(mesh, pos=pos, rot=R, scale=scale, verts=V, groups=groups, outline=outline, shadow=shadow,
                   shadow_plane=shadow_plane, tint=tint, shadow_pts=sp)

    def hand_pos(self, side='r', pos=(0, 0, 0), yaw=0.0, pose=None, scale=1.0):
        """World position of a hand (for attaching projectiles, held objects...)."""
        Rs, Ts = self.joint_transforms(pose)
        s = self.height / 1.8
        j = 'fore_' + side
        local = Ts[j] + Rs[j] @ np.array([0, -0.31 * s, 0])
        return rot_y(yaw) @ (local * scale) + np.asarray(pos, np.float64)

    def head_top(self, pos=(0, 0, 0), scale=1.0):
        return np.asarray(pos, np.float64) + np.array([0, self.height * 1.05 * scale, 0])


# ---------------------------------------------------------------------- animations
def blend_pose(a, b, k):
    """Blend two pose dicts (k=0 -> a, k=1 -> b)."""
    out = {}
    for key in set(a) | set(b):
        va, vb = a.get(key, 0.0 if key == 'y' else (0.0, 0.0, 0.0)), b.get(key, 0.0 if key == 'y' else (0.0, 0.0, 0.0))
        if key == 'y':
            out[key] = va + (vb - va) * k
        else:
            out[key] = tuple(x + (y - x) * k for x, y in zip(va, vb))
    return out


def anim(name, t, speed=1.0, **kw):
    """Procedural animation library. t = seconds (or phase for cycles). Returns a pose dict."""
    f = ANIM.get(name)
    if f is None:
        raise ValueError('unknown animation %r, choose from %s' % (name, sorted(ANIM)))
    return f(t * speed, **kw)


def _idle(t, **kw):
    b = math.sin(t * 2.2) * 0.03
    return {'spine': (b, 0, 0), 'head': (-b, math.sin(t * 0.7) * 0.15, 0), 'arm_l': (0, 0, 0.12 + b), 'arm_r': (0, 0, -0.12 - b),
            'fore_l': (-0.15, 0, 0), 'fore_r': (-0.15, 0, 0), 'y': -abs(b) * 0.05}


def _run(t, amp=1.0, **kw):
    p = t * 2 * math.pi * 1.6
    s = math.sin(p)
    c = math.cos(p)
    return {'root': (0.18 * amp, 0, 0), 'y': abs(c) * 0.06 * amp,
            'arm_l': (s * 0.9 * amp, 0, 0.12), 'arm_r': (-s * 0.9 * amp, 0, -0.12),
            'fore_l': (-0.9, 0, 0), 'fore_r': (-0.9, 0, 0),
            'leg_l': (-s * 0.85 * amp, 0, 0), 'leg_r': (s * 0.85 * amp, 0, 0),
            'shin_l': (max(0, c) * 1.2 * amp + 0.15, 0, 0), 'shin_r': (max(0, -c) * 1.2 * amp + 0.15, 0, 0),
            'head': (-0.12, 0, 0)}


def _walk(t, **kw):
    p = t * 2 * math.pi * 1.0
    s = math.sin(p)
    c = math.cos(p)
    return {'y': abs(c) * 0.03, 'arm_l': (s * 0.45, 0, 0.1), 'arm_r': (-s * 0.45, 0, -0.1),
            'fore_l': (-0.3, 0, 0), 'fore_r': (-0.3, 0, 0),
            'leg_l': (-s * 0.45, 0, 0), 'leg_r': (s * 0.45, 0, 0),
            'shin_l': (max(0, c) * 0.6, 0, 0), 'shin_r': (max(0, -c) * 0.6, 0, 0)}


def _jump(k, **kw):
    """k: 0..1 through the jump (0 crouch, 0.2 take-off, 0.5 apex, 1 land)"""
    if k < 0.15:
        q = k / 0.15
        return {'y': -0.18 * q, 'leg_l': (-0.6 * q, 0, 0), 'leg_r': (-0.6 * q, 0, 0), 'shin_l': (1.2 * q, 0, 0),
                'shin_r': (1.2 * q, 0, 0), 'arm_l': (0.6 * q, 0, 0.2), 'arm_r': (0.6 * q, 0, -0.2), 'root': (0.2 * q, 0, 0)}
    q = min(1.0, (k - 0.15) / 0.85)
    tuck = math.sin(q * math.pi)
    return {'leg_l': (-0.9 * tuck, 0, 0.1), 'leg_r': (-0.9 * tuck, 0, -0.1), 'shin_l': (1.5 * tuck, 0, 0), 'shin_r': (1.5 * tuck, 0, 0),
            'arm_l': (-2.4 * tuck, 0, 0.4), 'arm_r': (-2.4 * tuck, 0, -0.4), 'fore_l': (-0.3, 0, 0), 'fore_r': (-0.3, 0, 0)}


def _fall(t, **kw):
    s = math.sin(t * 18)
    c = math.cos(t * 15)
    return {'arm_l': (-2.6 + s * 0.4, 0, 0.6), 'arm_r': (-2.6 - s * 0.4, 0, -0.6), 'leg_l': (c * 0.7, 0, 0.2), 'leg_r': (-c * 0.7, 0, -0.2),
            'shin_l': (0.6, 0, 0), 'shin_r': (0.6, 0, 0), 'head': (0.3, 0, 0)}


def _cheer(t, **kw):
    s = math.sin(t * 12)
    return {'y': abs(math.sin(t * 6)) * 0.25, 'arm_l': (-0.3, 0, 2.6 + s * 0.25), 'arm_r': (-0.3, 0, -2.6 - s * 0.25),
            'fore_l': (-0.4, 0, 0), 'fore_r': (-0.4, 0, 0), 'head': (-0.25, 0, 0),
            'leg_l': (0, 0, 0.08), 'leg_r': (0, 0, -0.08)}


def _wave(t, **kw):
    s = math.sin(t * 9)
    return {'arm_r': (0, 0, -2.5), 'fore_r': (0, 0, -0.4 + s * 0.5), 'arm_l': (0, 0, 0.12), 'head': (0, 0, 0.1)}


def _point(t, **kw):
    return {'arm_r': (-1.5, 0, -0.1), 'fore_r': (0, 0, 0), 'head': (0.05, 0, 0), 'arm_l': (0, 0, 0.2)}


def _punch(t, **kw):
    q = (t * 3) % 1.0
    k = math.sin(min(q / 0.35, 1) * math.pi / 2) if q < 0.35 else max(0.0, 1 - (q - 0.35) / 0.65)
    return {'spine': (0, 0.4 - 0.8 * k, 0), 'arm_r': (-1.5 * k, 0, -0.2), 'fore_r': (-1.4 * (1 - k), 0, 0),
            'arm_l': (-1.0, 0, 0.3), 'fore_l': (-1.6, 0, 0), 'leg_l': (-0.3, 0, 0), 'leg_r': (0.3, 0, 0)}


def _attack(t, **kw):
    """sword/axe overhead swing, period 0.6 s"""
    q = (t / 0.6) % 1.0
    if q < 0.4:
        k = q / 0.4
        a = -2.8 * k
    else:
        k = (q - 0.4) / 0.6
        a = -2.8 + 3.6 * min(1.0, k * 2.2)
    return {'arm_r': (a, 0, -0.2), 'fore_r': (-0.4, 0, 0), 'spine': (0.15 if q > 0.4 else -0.05, 0.2, 0),
            'arm_l': (-0.5, 0, 0.4), 'fore_l': (-1.0, 0, 0), 'leg_l': (-0.35, 0, 0), 'leg_r': (0.25, 0, 0), 'shin_r': (0.3, 0, 0)}


def _shoot(t, **kw):
    return {'arm_l': (-1.55, 0, 0), 'arm_r': (-1.5, 0.0, -0.2), 'fore_r': (-1.7, 0, 0), 'spine': (0, -0.4, 0), 'head': (0, 0.4, 0)}


def _throw(k, **kw):
    """k 0..1 wind-up then release at 0.5"""
    if k < 0.5:
        q = k / 0.5
        return {'arm_r': (2.2 * q, 0, -0.2), 'spine': (-0.15 * q, -0.4 * q, 0), 'arm_l': (-0.8 * q, 0, 0.3)}
    q = (k - 0.5) / 0.5
    return {'arm_r': (2.2 - 4.0 * min(1, q * 2), 0, -0.2), 'spine': (0.3 * q, 0.4 * q, 0), 'arm_l': (-0.8, 0, 0.3)}


def _die(k, **kw):
    """k 0..1 falling backwards; stays down at 1"""
    q = min(1.0, max(0.0, k))
    e = q * q * (3 - 2 * q)
    return {'root': (-1.5 * e, 0, 0), 'y': -0.62 * e, 'arm_l': (-0.5 * e, 0, 1.2 * e), 'arm_r': (-0.5 * e, 0, -1.2 * e),
            'leg_l': (-0.3 * e, 0, 0.2 * e), 'leg_r': (-0.1 * e, 0, -0.2 * e), 'head': (0.2 * e, 0, 0)}


def _hit(k, **kw):
    q = math.sin(min(1.0, max(0.0, k)) * math.pi)
    return {'spine': (-0.5 * q, 0, 0), 'head': (-0.4 * q, 0, 0), 'arm_l': (0.6 * q, 0, 0.6 * q), 'arm_r': (0.6 * q, 0, -0.6 * q)}


def _dance(t, **kw):
    s = math.sin(t * 8)
    c = math.cos(t * 8)
    return {'y': abs(s) * 0.12, 'root': (0, 0, s * 0.15), 'arm_l': (-1.0 + c * 0.6, 0, 1.0), 'arm_r': (-1.0 - c * 0.6, 0, -1.0),
            'fore_l': (-1.2, 0, 0), 'fore_r': (-1.2, 0, 0), 'leg_l': (-0.3 * max(0, s), 0, 0.15), 'leg_r': (-0.3 * max(0, -s), 0, -0.15),
            'shin_l': (0.6 * max(0, s), 0, 0), 'shin_r': (0.6 * max(0, -s), 0, 0), 'head': (0, 0, -s * 0.2)}


def _push(t, **kw):
    s = math.sin(t * 6) * 0.1
    return {'root': (0.45, 0, 0), 'arm_l': (-1.4 + s, 0, 0.15), 'arm_r': (-1.4 - s, 0, -0.15), 'fore_l': (-0.2, 0, 0), 'fore_r': (-0.2, 0, 0),
            'leg_l': (-0.6, 0, 0), 'leg_r': (0.4, 0, 0), 'shin_l': (0.4, 0, 0), 'y': -0.05}


def _sit(t, **kw):
    return {'y': -0.4, 'leg_l': (-1.5, 0, 0.1), 'leg_r': (-1.5, 0, -0.1), 'shin_l': (1.5, 0, 0), 'shin_r': (1.5, 0, 0),
            'arm_l': (-0.3, 0, 0.1), 'arm_r': (-0.3, 0, -0.1), 'fore_l': (-0.6, 0, 0), 'fore_r': (-0.6, 0, 0)}


def _scared(t, **kw):
    s = math.sin(t * 30) * 0.05
    return {'root': (-0.1, 0, s), 'arm_l': (-1.2, 0, 0.6), 'arm_r': (-1.2, 0, -0.6), 'fore_l': (-1.8, 0, 0), 'fore_r': (-1.8, 0, 0),
            'leg_l': (0, 0, 0.12), 'leg_r': (0, 0, -0.12), 'head': (0.1, 0, 0)}


def _tpose(t, **kw):
    return {'arm_l': (0, 0, math.pi / 2), 'arm_r': (0, 0, -math.pi / 2)}


ANIM = {'idle': _idle, 'run': _run, 'walk': _walk, 'jump': _jump, 'fall': _fall, 'cheer': _cheer, 'wave': _wave,
        'point': _point, 'punch': _punch, 'attack': _attack, 'shoot': _shoot, 'throw': _throw, 'die': _die, 'hit': _hit,
        'dance': _dance, 'push': _push, 'sit': _sit, 'scared': _scared, 'tpose': _tpose}
