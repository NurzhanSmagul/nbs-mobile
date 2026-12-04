"""Ready-made low-poly environment models. Every function returns a Mesh standing on y=0 (unless noted).
Combine them, colour them, and place them with Obj(...)."""
import math
import numpy as np

from .mesh import Mesh, merge, box, box_bottom, icosphere, cylinder, cone, torus, extrude, lathe, jitter_colors, plane
from .math3d import rot_x, rot_y, rot_z


def tree_round(h=4.0, color=(70, 160, 70), trunk=(120, 80, 45), seed=0):
    rng = np.random.default_rng(seed)
    t = cylinder(0.12 * h, 0.45 * h, 7, trunk, r_top=0.08 * h, base_y=0)
    blobs = [icosphere(0.32 * h * s, 1, color).moved(dx * h, (0.62 + dy) * h, dz * h)
             for s, dx, dy, dz in ((1.0, 0, 0.05, 0), (0.75, 0.18, -0.05, 0.08), (0.7, -0.16, -0.03, -0.1), (0.6, 0.02, 0.22, 0.05))]
    return jitter_colors(merge([t] + blobs), 0.08, seed)


def tree_pine(h=5.0, color=(40, 120, 70), trunk=(110, 75, 45), seed=0):
    t = cylinder(0.08 * h, 0.25 * h, 6, trunk, base_y=0)
    layers = [cone(r * h, 0.4 * h, 8, color, base_y=y * h) for r, y in ((0.32, 0.18), (0.25, 0.42), (0.17, 0.64))]
    return jitter_colors(merge([t] + layers), 0.08, seed)


def rock(size=1.0, color=(130, 128, 125), seed=0):
    rng = np.random.default_rng(seed)
    m = icosphere(size, 1, color)
    V = m.V * rng.uniform(0.75, 1.2, (len(m.V), 1)) * np.array([1.0, 0.65, 1.0])
    V[:, 1] = np.maximum(V[:, 1], -0.1 * size) + 0.1 * size
    return jitter_colors(Mesh(V, m.F, m.C), 0.08, seed)


def crate(s=1.0, color=(190, 140, 80)):
    b = box_bottom(s, s, s, color)
    dark = tuple(int(c * 0.7) for c in color)
    bands = merge([box(s * 1.01, s * 0.12, s * 1.01, dark).moved(0, y * s, 0) for y in (0.08, 0.92)]).decal(-0.01)
    return merge([b, bands])


def barrel(h=1.2, color=(170, 60, 40)):
    b = cylinder(0.4 * h, h, 12, color, r_top=0.4 * h, base_y=0)
    rings = merge([cylinder(0.41 * h, 0.06 * h, 12, (60, 60, 66), base_y=y * h) for y in (0.12, 0.82)]).decal(-0.01)
    return merge([b, rings])


def tnt(s=1.0):
    b = box_bottom(s, s, s, (210, 40, 40))
    band = box(s * 1.01, s * 0.3, s * 1.01, (245, 245, 235)).moved(0, 0.5 * s, 0).decal(-0.01)
    return merge([b, band])


def building(w=8, d=8, h=20, color=(170, 175, 190), window=(70, 110, 160), lit=0.0, seed=0, roof=(90, 90, 100)):
    rng = np.random.default_rng(seed)
    parts = [box_bottom(w, h, d, color), box(w * 1.02, 0.4, d * 1.02, roof).moved(0, h + 0.2, 0)]
    floors = max(1, int(h / 3.2))
    cols = max(1, int(w / 2.6))
    wins = []
    for fl in range(floors):
        y = 1.6 + fl * 3.2
        if y > h - 1:
            break
        for c in range(cols):
            x = -w / 2 + (c + 0.5) * w / cols
            on = rng.random() < lit
            col = (255, 220, 120) if on else window
            for z, rz in ((d / 2 + 0.02, 0), (-d / 2 - 0.02, math.pi)):
                wins.append(box(1.1, 1.5, 0.05, col).transformed(R=rot_y(rz)).moved(x, y, z))
            for xx, rz in ((w / 2 + 0.02, math.pi / 2), (-w / 2 - 0.02, -math.pi / 2)):
                zz = -d / 2 + (c + 0.5) * d / cols
                wins.append(box(1.1, 1.5, 0.05, col).transformed(R=rot_y(rz)).moved(xx, y, zz))
    wm = merge(wins).decal(-0.03)
    if lit > 0:
        wm.E[:] = np.all(wm.C > np.array([0.9, 0.8, 0.4]), axis=1)
    return merge(parts + [wm])


def house(w=6, d=6, h=3.2, wall=(240, 225, 200), roof=(190, 70, 50), door=(120, 80, 50)):
    body = box_bottom(w, h, d, wall)
    r = extrude([(-w / 2 - 0.4, 0), (w / 2 + 0.4, 0), (0, 2.2)], d + 0.6, roof).moved(0, h, 0)
    dr = box(1.0, 2.0, 0.08, door).moved(0, 1.0, d / 2 + 0.03).decal(-0.02)
    wins = merge([box(1.0, 1.0, 0.08, (120, 170, 220)).moved(s * w * 0.28, h * 0.55, d / 2 + 0.03) for s in (-1, 1)]).decal(-0.02)
    return merge([body, r, dr, wins])


def fence(length=4.0, color=(200, 170, 120)):
    posts = [box_bottom(0.12, 1.0, 0.12, color).moved(x, 0, 0) for x in np.linspace(-length / 2, length / 2, 4)]
    rails = [box(length, 0.1, 0.06, color).moved(0, y, 0) for y in (0.4, 0.8)]
    return merge(posts + rails)


def lamp(h=5.0):
    pole = cylinder(0.08, h, 6, (60, 62, 70), base_y=0)
    arm = box(0.9, 0.08, 0.08, (60, 62, 70)).moved(0.4, h, 0)
    bulb = box(0.4, 0.12, 0.3, (255, 240, 190)).moved(0.8, h - 0.08, 0).emissive()
    return merge([pole, arm, bulb])


def traffic_cone(h=0.7):
    c = cone(0.22 * h / 0.7, h, 10, (250, 120, 30), base_y=0.04)
    stripe = cylinder(0.15 * h / 0.7, 0.1, 10, (250, 250, 250), r_top=0.11 * h / 0.7, base_y=0.38 * h).decal(-0.01)
    base = box_bottom(0.5 * h / 0.7, 0.04, 0.5 * h / 0.7, (250, 120, 30))
    return merge([c, stripe, base])


def coin(r=0.4, color=(255, 205, 50)):
    c = cylinder(r, 0.08, 16, color).transformed(R=rot_x(math.pi / 2))
    star = cylinder(r * 0.55, 0.1, 5, (255, 235, 120)).transformed(R=rot_x(math.pi / 2)).decal(-0.01)
    return merge([c, star]).emissive()


def trophy(h=1.0, color=(250, 200, 50)):
    prof = [(0.0, h), (0.32 * h, h), (0.3 * h, 0.78 * h), (0.18 * h, 0.55 * h), (0.06 * h, 0.45 * h), (0.06 * h, 0.25 * h),
            (0.2 * h, 0.15 * h), (0.22 * h, 0.0), (0.0, 0.0)]
    cup = lathe(prof, 14, color)
    handles = merge([torus(0.12 * h, 0.025 * h, 10, 5, color).transformed(R=rot_y(math.pi / 2)).moved(s * 0.32 * h, 0.75 * h, 0) for s in (-1, 1)])
    return merge([cup, handles])


def podium(colors=((250, 200, 50), (200, 200, 210), (205, 130, 70))):
    p1 = box_bottom(1.6, 1.4, 1.6, colors[0])
    p2 = box_bottom(1.6, 1.0, 1.6, colors[1]).moved(-1.65, 0, 0)
    p3 = box_bottom(1.6, 0.7, 1.6, colors[2]).moved(1.65, 0, 0)
    return merge([p1, p2, p3])


def flag_pole(img, h=4.0, w=1.5):
    """img: HxWx3 uint8 flag picture -> a waving-ish flag on a pole (quad grid coloured from the image)."""
    pole = cylinder(0.05, h, 6, (220, 220, 225), base_y=0)
    nx, ny = 12, 8
    hh = w * img.shape[0] / img.shape[1]
    V, F, C = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = w * i / nx
            V.append([x, h - hh * j / ny, 0.12 * math.sin(i / nx * math.pi * 1.5) * (i / nx)])
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 1, a + nx + 2
            col = img[min(img.shape[0] - 1, int((j + 0.5) / ny * img.shape[0])), min(img.shape[1] - 1, int((i + 0.5) / nx * img.shape[1]))]
            F += [[a, c, d], [a, d, b]]
            C += [col, col]
    flag = Mesh(V, F, np.array(C, np.float32))
    return pole, flag      # draw the flag with Obj(..., double=True)


def mountain(r=30, h=25, color=(120, 130, 120), snow=(240, 245, 250), seed=0):
    m = cone(r, h, 9, color, base_y=0)
    rng = np.random.default_rng(seed)
    V = m.V.copy()
    V[:, :2] += 0
    V[:, 0] *= rng.uniform(0.85, 1.15, len(V))
    V[:, 2] *= rng.uniform(0.85, 1.15, len(V))
    m = Mesh(V, m.F, m.C)
    m = m.paint(lambda c, n: np.where((c[:, 1] > h * 0.62)[:, None], np.array(snow, np.float64), np.array(color, np.float64)))
    return jitter_colors(m, 0.06, seed)


def cloud(s=3.0):
    return merge([icosphere(s * k, 1, (255, 255, 255)).moved(dx * s, dy * s, 0) for k, dx, dy in ((0.6, 0, 0), (0.45, 0.6, -0.1), (0.42, -0.6, -0.12), (0.35, 0.25, 0.3))])


def arrow_sign(color=(250, 200, 40)):
    return extrude([(-0.5, -0.2), (0.1, -0.2), (0.1, -0.45), (0.6, 0), (0.1, 0.45), (0.1, 0.2), (-0.5, 0.2)], 0.1, color)


def cannon(color=(60, 60, 66), wood=(130, 85, 50)):
    barrel_ = cylinder(0.3, 2.0, 12, color, r_top=0.24).transformed(R=rot_x(-math.pi / 2 + 0.35)).moved(0, 0.9, 0.3)
    base = box_bottom(1.0, 0.5, 1.4, wood)
    wheels = merge([cylinder(0.45, 0.15, 12, wood).transformed(R=rot_z(math.pi / 2)).moved(s * 0.6, 0.45, 0) for s in (-1, 1)])
    return merge([barrel_, base, wheels])


def slingshot(h=3.0, wood=(140, 90, 50), band=(120, 60, 40)):
    stem = cylinder(0.14, h * 0.55, 7, wood, base_y=0)
    arms = merge([cylinder(0.11, h * 0.5, 7, wood, base_y=0).transformed(R=rot_z(s * 0.45)).moved(0, h * 0.5, 0) for s in (-1, 1)])
    return merge([stem, arms])


def ring_gate(r=2.0, color=(250, 80, 160)):
    return torus(r, 0.18, 24, 8, color).transformed(R=rot_x(math.pi / 2)).moved(0, r + 0.2, 0)
