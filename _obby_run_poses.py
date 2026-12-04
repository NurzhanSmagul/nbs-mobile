"""Obby Run pose library (local to the game, the engine is not modified).

* planted-foot run / walk / beam-balance cycles: the feet follow a stance/swing path and the legs are solved with a
  2-bone IK, so the stance foot stays fixed on the ground when the gait phase advances at freq(speed) - no sliding
* jump: anticipation crouch, air (tuck / star jump for trampolines), landing squash
* ladder climb + mantle, edge windmill (close call), lava fall, knock-back tumble, trip, lying, zap, panic, cheer...
Poses are nbs3d.character pose dicts (joint -> (pitch, yaw, roll) + 'y'); pack()/unpack() turn them into flat float
arrays that simulate() records per frame (frame() only reads them back).
lowest(pose, mode) returns the lowest point of the posed body (shoe soles / whole body) for ground snapping."""
import math
import numpy as np

from nbs3d.character import Character

JOINTS = ('root', 'pelvis', 'torso', 'head', 'arm_l', 'arm_r', 'fore_l', 'fore_r', 'leg_l', 'leg_r', 'shin_l', 'shin_r')
NPOSE = len(JOINTS) * 3 + 1
HIP = 0.82          # pelvis height of the stick character (height 1.8)
L1 = L2 = 0.41      # thigh / shin
ANK = 0.035         # shoe sole below the ankle
TWO_PI = 2.0 * math.pi
REACH = L1 + L2 - 2e-4

_SK = []


def skeleton():
    if not _SK:
        _SK.append(Character('stick', lod=1))
    return _SK[0]


def clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def sstep(a, b, x):
    k = clamp((x - a) / (b - a)) if b != a else 0.0
    return k * k * (3 - 2 * k)


# ---------------------------------------------------------------------- packing
def pack(p):
    a = np.zeros(NPOSE, np.float32)
    for i, j in enumerate(JOINTS):
        v = p.get(j)
        if v is not None:
            a[3 * i:3 * i + 3] = v
    a[-1] = p.get('y', 0.0)
    return a


def unpack(a):
    d = {}
    for i, j in enumerate(JOINTS):
        d[j] = (float(a[3 * i]), float(a[3 * i + 1]), float(a[3 * i + 2]))
    d['y'] = float(a[-1])
    return d


def blend(a, b, k):
    """blend two pose dicts"""
    out = {}
    for key in set(a) | set(b):
        if key == 'y':
            va, vb = a.get('y', 0.0), b.get('y', 0.0)
            out['y'] = va + (vb - va) * k
        else:
            va, vb = a.get(key, (0.0, 0.0, 0.0)), b.get(key, (0.0, 0.0, 0.0))
            out[key] = (va[0] + (vb[0] - va[0]) * k, va[1] + (vb[1] - va[1]) * k, va[2] + (vb[2] - va[2]) * k)
    return out


# ---------------------------------------------------------------------- IK + gaits
def leg_ik(hip_y, fz, fy):
    """thigh pitch, knee pitch so that the ankle reaches (fz, fy) below a hip at height hip_y (sagittal plane)"""
    dz, dy = fz, fy - hip_y
    L = math.hypot(dz, dy)
    L = min(max(L, 0.22), REACH)
    alpha = math.atan2(dz, -dy)
    cg = (L1 * L1 + L2 * L2 - L * L) / (2 * L1 * L2)
    q = math.pi - math.acos(clamp(cg, -1.0, 1.0))
    cb = (L1 * L1 + L * L - L2 * L2) / (2 * L1 * L)
    beta = math.acos(clamp(cb, -1.0, 1.0))
    return -(alpha + beta), q


def sole_drop(a):
    """how far below the ankle the lowest shoe corner sits when the shin has absolute pitch a"""
    c, s = math.cos(a), math.sin(a)
    return -min(-0.035 * c - z * s for z in (-0.06, 0.14))


def ik_planted(hip_y, fz, fy):
    """leg IK that keeps the lowest shoe corner at (or above) the ground: the ankle is raised by the toe/heel dip"""
    lp, kp = leg_ik(hip_y, fz, fy)
    for _ in range(2):
        need = sole_drop(lp + kp)
        if fy >= need - 1e-4:
            break
        fy = need
        lp, kp = leg_ik(hip_y, fz, fy)
    return lp, kp


def run_freq(v):
    """gait cycles per second for running at v m/s (stride = v / freq)"""
    return max(1.15, 0.42 * v + 0.05)


def walk_freq(v):
    return max(0.85, 0.95 * v + 0.1)


def _legs(p, phase, v, freq, duty, dmax, h0, bob, lift, bob_sign=-1.0):
    D = min(dmax, v * duty / freq)
    hip = h0 + bob_sign * bob * math.cos(2 * TWO_PI * (phase - duty / 2))
    p['y'] = hip - HIP
    fz = {}
    for side, off in (('l', 0.0), ('r', 0.5)):
        psi = (phase + off) % 1.0
        if psi < duty:
            u = psi / duty
            z, y = D / 2 - D * u, ANK
        else:
            u = (psi - duty) / (1 - duty)
            z = -D / 2 + D * (0.5 - 0.5 * math.cos(math.pi * u))
            y = ANK + lift * math.sin(math.pi * u) ** 0.8
        lp, kp = ik_planted(hip, z, y)
        p['leg_' + side] = (lp, 0.0, 0.0)
        p['shin_' + side] = (kp, 0.0, 0.0)
        fz[side] = z / (D / 2 + 1e-6)
    return fz


def p_run(phase, v, amp=1.0):
    v = max(0.4, v)
    p = {}
    fz = _legs(p, phase, v, run_freq(v), 0.3, 0.72, 0.745, 0.028, 0.2 + 0.045 * min(v, 6.0))
    sw = 0.85 * amp
    p['arm_l'] = (sw * clamp(fz['l'], -1, 1) - 0.05, 0.0, 0.15)
    p['arm_r'] = (sw * clamp(fz['r'], -1, 1) - 0.05, 0.0, -0.15)
    p['fore_l'] = (-1.35, 0.0, 0.0)
    p['fore_r'] = (-1.35, 0.0, 0.0)
    p['torso'] = (0.2 * amp, 0.1 * clamp(fz['l'], -1, 1), 0.0)
    p['head'] = (-0.17, -0.05 * clamp(fz['l'], -1, 1), 0.0)
    return p


def p_walk(phase, v, balance=0.0, t=0.0):
    v = max(0.3, v)
    p = {}
    fz = _legs(p, phase, v, walk_freq(v), 0.62, 0.6, 0.805, 0.012, 0.11, bob_sign=1.0)
    sw = 0.35 * (1 - balance)
    wob = math.sin(t * 2.3) * 0.18 + math.sin(t * 3.7 + 1.0) * 0.08
    p['arm_l'] = (sw * clamp(fz['l'], -1, 1), 0.0, 0.12 + balance * (1.0 + wob))
    p['arm_r'] = (sw * clamp(fz['r'], -1, 1), 0.0, -0.12 - balance * (1.0 - wob))
    p['fore_l'] = (-0.3 * (1 - balance), 0.0, 0.55 * balance)
    p['fore_r'] = (-0.3 * (1 - balance), 0.0, -0.55 * balance)
    p['torso'] = (0.06 + 0.08 * balance, 0.0, balance * 0.07 * math.sin(t * 1.9))
    p['head'] = (-0.05 + 0.25 * balance, 0.0, -balance * 0.05 * math.sin(t * 1.9))
    return p


# ---------------------------------------------------------------------- standing poses
def _stand_legs(p, drop=0.0, zl=0.0, zr=0.0):
    hip = HIP + ANK - drop
    a, b = ik_planted(hip, zl, ANK)
    c, d = ik_planted(hip, zr, ANK)
    p['y'] = hip - HIP
    p['leg_l'], p['shin_l'] = (a, 0.0, 0.0), (b, 0.0, 0.0)
    p['leg_r'], p['shin_r'] = (c, 0.0, 0.0), (d, 0.0, 0.0)
    return p


def p_idle(t, seed=0.0):
    b = math.sin(t * 2.3 + seed) * 0.03
    p = {'torso': (0.03 + b, 0.0, 0.0), 'head': (-b, 0.28 * math.sin(t * 0.8 + seed), 0.0),
         'arm_l': (0.05, 0.0, 0.16 + b), 'arm_r': (0.05, 0.0, -0.16 - b), 'fore_l': (-0.25, 0.0, 0.0), 'fore_r': (-0.25, 0.0, 0.0)}
    return _stand_legs(p, 0.012 + abs(b) * 0.2, 0.03, -0.02)


def p_wait(t, seed=0.0):
    """impatient waiting at an edge (timing a moving platform): bouncy knees, arms ready, looking ahead"""
    b = 0.5 + 0.5 * math.sin(t * 7.0 + seed)
    p = {'torso': (0.16, 0.0, 0.0), 'head': (-0.22, 0.1 * math.sin(t * 1.3 + seed), 0.0),
         'arm_l': (0.35 + 0.1 * b, 0.0, 0.25), 'arm_r': (0.35 + 0.1 * b, 0.0, -0.25), 'fore_l': (-0.9, 0.0, 0.0), 'fore_r': (-0.9, 0.0, 0.0)}
    return _stand_legs(p, 0.06 + 0.05 * b, 0.07, -0.08)


def p_ride(t, seed=0.0):
    """standing on a moving platform: knees soft, arms slightly out for balance"""
    w = math.sin(t * 2.1 + seed)
    p = {'torso': (0.08, 0.0, 0.05 * w), 'head': (-0.1, 0.25 * math.sin(t * 0.9 + seed), 0.0),
         'arm_l': (0.1, 0.0, 0.55 + 0.12 * w), 'arm_r': (0.1, 0.0, -0.55 + 0.12 * w), 'fore_l': (-0.2, 0.0, 0.2), 'fore_r': (-0.2, 0.0, -0.2)}
    return _stand_legs(p, 0.08, 0.1, -0.12)


def p_look_down(t):
    """hesitating on a blinking tile"""
    s = math.sin(t * 9.0) * 0.05
    p = {'torso': (0.25, 0.0, s), 'head': (0.55, 0.0, 0.0), 'arm_l': (-0.4, 0.0, 0.55), 'arm_r': (-0.4, 0.0, -0.55),
         'fore_l': (-0.8, 0.0, 0.0), 'fore_r': (-0.8, 0.0, 0.0)}
    return _stand_legs(p, 0.05, 0.02, -0.02)


def p_crouch(k):
    k = clamp(k)
    p = {'torso': (0.38 * k, 0.0, 0.0), 'head': (-0.3 * k, 0.0, 0.0),
         'arm_l': (0.95 * k, 0.0, 0.15), 'arm_r': (0.95 * k, 0.0, -0.15), 'fore_l': (-0.2 - 0.3 * k, 0.0, 0.0),
         'fore_r': (-0.2 - 0.3 * k, 0.0, 0.0)}
    return _stand_legs(p, 0.3 * k, 0.06, -0.05)


def p_land(k, depth=1.0):
    q = (1 - clamp(k)) ** 1.4 * depth
    p = {'torso': (0.35 * q + 0.05, 0.0, 0.0), 'head': (-0.2 * q, 0.0, 0.0),
         'arm_l': (-0.65 * q, 0.0, 0.2 + 0.55 * q), 'arm_r': (-0.65 * q, 0.0, -0.2 - 0.55 * q),
         'fore_l': (-0.3, 0.0, 0.0), 'fore_r': (-0.3, 0.0, 0.0)}
    return _stand_legs(p, 0.05 + 0.3 * q, 0.1, -0.03)


def p_air(k, star=False):
    """in the air; k 0..1 from take-off to landing (feet extend for the landing at the end)"""
    k = clamp(k)
    tuck = math.sin(math.pi * k)
    ext = sstep(0.62, 1.0, k)
    if star:
        sp = math.sin(math.pi * clamp(k * 1.15))
        p = {'arm_l': (-0.25, 0.0, 0.45 + 2.0 * sp), 'arm_r': (-0.25, 0.0, -0.45 - 2.0 * sp),
             'fore_l': (-0.1, 0.0, 0.2), 'fore_r': (-0.1, 0.0, -0.2),
             'leg_l': (-0.15 * sp - 0.2 * ext, 0.0, 0.5 * sp), 'leg_r': (-0.15 * sp - 0.2 * ext, 0.0, -0.5 * sp),
             'shin_l': (0.15 + 0.3 * ext, 0.0, 0.0), 'shin_r': (0.15 + 0.3 * ext, 0.0, 0.0),
             'torso': (0.05, 0.0, 0.0), 'head': (-0.25 * sp, 0.0, 0.0), 'y': 0.0}
        return p
    leg = -(0.35 + 0.75 * tuck)
    shin = 0.35 + 1.35 * tuck
    leg = leg * (1 - ext) - 0.32 * ext
    shin = shin * (1 - ext) + 0.42 * ext
    return {'leg_l': (leg - 0.12, 0.0, 0.06), 'leg_r': (leg + 0.16, 0.0, -0.06), 'shin_l': (shin, 0.0, 0.0),
            'shin_r': (shin * 0.85, 0.0, 0.0),
            'arm_l': (-0.9 - 1.5 * tuck, 0.0, 0.35 + 0.35 * tuck), 'arm_r': (-0.9 - 1.5 * tuck, 0.0, -0.35 - 0.35 * tuck),
            'fore_l': (-0.5, 0.0, 0.0), 'fore_r': (-0.5, 0.0, 0.0), 'torso': (0.12 + 0.12 * tuck, 0.0, 0.0),
            'head': (-0.15, 0.0, 0.0), 'y': 0.0}


def p_windmill(t):
    """landed on the very edge: leaning over the drop, arms windmilling"""
    a = t * 13.0
    p = {'torso': (0.42 + 0.2 * math.sin(t * 8.0), 0.0, 0.06 * math.sin(t * 5.0)), 'head': (-0.45, 0.0, 0.0),
         'arm_l': (-a, 0.0, 0.35), 'arm_r': (-a - math.pi, 0.0, -0.35), 'fore_l': (0.0, 0.0, 0.0), 'fore_r': (0.0, 0.0, 0.0)}
    return _stand_legs(p, 0.07, 0.06, -0.14)


def p_climb(phase):
    s = math.sin(TWO_PI * phase)
    return {'y': 0.0, 'torso': (0.06, 0.0, 0.0), 'head': (-0.4, 0.0, 0.0),
            'arm_l': (-2.55 - 0.42 * s, 0.0, 0.16), 'arm_r': (-2.55 + 0.42 * s, 0.0, -0.16),
            'fore_l': (-0.55 - 0.35 * max(0.0, -s), 0.0, 0.0), 'fore_r': (-0.55 - 0.35 * max(0.0, s), 0.0, 0.0),
            'leg_l': (-0.5 - 0.55 * max(0.0, s), 0.0, 0.08), 'leg_r': (-0.5 - 0.55 * max(0.0, -s), 0.0, -0.08),
            'shin_l': (0.85 + 0.65 * max(0.0, s), 0.0, 0.0), 'shin_r': (0.85 + 0.65 * max(0.0, -s), 0.0, 0.0)}


def p_mantle(k):
    """pulling over the top of a wall (k 0..1) - blends from the climb pose into a crouch"""
    k = clamp(k)
    a = p_climb(0.25)
    b = p_crouch(0.8)
    p = blend(a, b, sstep(0.0, 1.0, k))
    lean = math.sin(math.pi * k) * 0.55
    p['torso'] = (p['torso'][0] + lean, 0.0, 0.0)
    p['arm_l'] = (p['arm_l'][0] * (1 - k) + 0.3 * k, 0.0, 0.3)
    p['arm_r'] = (p['arm_r'][0] * (1 - k) + 0.3 * k, 0.0, -0.3)
    return p


def p_fall(t):
    s = math.sin(t * 17.0)
    c = math.cos(t * 13.0)
    return {'root': (-0.3 - 0.55 * min(t, 1.3), 0.0, 0.18 * math.sin(t * 3.0)),
            'arm_l': (-2.7 + s * 0.5, 0.0, 0.7), 'arm_r': (-2.7 - s * 0.5, 0.0, -0.7),
            'fore_l': (-0.3, 0.0, 0.0), 'fore_r': (-0.3, 0.0, 0.0),
            'leg_l': (c * 0.7 - 0.35, 0.0, 0.25), 'leg_r': (-c * 0.7 - 0.35, 0.0, -0.25),
            'shin_l': (0.7 + 0.3 * s, 0.0, 0.0), 'shin_r': (0.7 - 0.3 * s, 0.0, 0.0), 'head': (0.25, 0.0, 0.0), 'y': 0.0}


def p_tumble(t, spin=1.0):
    return {'root': (t * 8.5 * spin, 0.0, t * 3.0 * spin), 'arm_l': (-1.2, 0.0, 1.6), 'arm_r': (-1.2, 0.0, -1.6),
            'fore_l': (-0.4, 0.0, 0.0), 'fore_r': (-0.4, 0.0, 0.0),
            'leg_l': (-0.6, 0.0, 0.5), 'leg_r': (0.4, 0.0, -0.5), 'shin_l': (0.8, 0.0, 0.0), 'shin_r': (0.3, 0.0, 0.0),
            'head': (0.2, 0.0, 0.0), 'y': 0.0}


def p_trip(k):
    """tripping forward onto the face (k 0..1), stays down at 1"""
    q = sstep(0.0, 1.0, k)
    return {'root': (1.5 * q, 0.0, 0.0), 'arm_l': (-2.9 * q, 0.0, 0.35), 'arm_r': (-2.9 * q, 0.0, -0.35),
            'fore_l': (-0.2, 0.0, 0.0), 'fore_r': (-0.2, 0.0, 0.0), 'leg_l': (0.2 * q, 0.0, 0.08), 'leg_r': (0.05, 0.0, -0.08),
            'shin_l': (0.4 * q, 0.0, 0.0), 'shin_r': (0.2 * q, 0.0, 0.0), 'head': (-0.6 * q, 0.0, 0.0), 'y': 0.0}


def p_lie_front(t):
    s = math.sin(t * 9.0)
    p = p_trip(1.0)
    p['leg_l'] = (0.2 + 0.25 * s, 0.0, 0.08)
    p['leg_r'] = (0.2 - 0.25 * s, 0.0, -0.08)
    p['shin_l'] = (0.9 + 0.4 * s, 0.0, 0.0)
    p['shin_r'] = (0.9 - 0.4 * s, 0.0, 0.0)
    p['arm_l'] = (-2.9, 0.0, 0.5 + 0.2 * s)
    p['arm_r'] = (-2.9, 0.0, -0.5 + 0.2 * s)
    return p


def p_lie_back(k=1.0):
    q = sstep(0.0, 1.0, k)
    return {'root': (-1.5 * q, 0.0, 0.0), 'arm_l': (-0.5 * q, 0.0, 1.3 * q), 'arm_r': (-0.5 * q, 0.0, -1.3 * q),
            'fore_l': (-0.3, 0.0, 0.0), 'fore_r': (-0.3, 0.0, 0.0), 'leg_l': (-0.35 * q, 0.0, 0.2 * q), 'leg_r': (-0.1 * q, 0.0, -0.2 * q),
            'shin_l': (0.5 * q, 0.0, 0.0), 'shin_r': (0.2 * q, 0.0, 0.0), 'head': (0.25 * q, 0.0, 0.0), 'y': 0.0}


def p_getup(k):
    k = clamp(k)
    if k < 0.5:
        return blend(p_lie_back(1.0), p_crouch(1.0), sstep(0.0, 0.5, k))
    return blend(p_crouch(1.0), p_idle(0.0), sstep(0.5, 1.0, k))


def p_zap(t):
    j = math.sin(t * 61.0) * 0.07
    j2 = math.cos(t * 47.0) * 0.07
    p = {'root': (j, 0.0, j2), 'arm_l': (-0.2, 0.0, 1.9 + j * 3), 'arm_r': (-0.2, 0.0, -1.9 - j2 * 3),
         'fore_l': (0.0, 0.0, 0.45), 'fore_r': (0.0, 0.0, -0.45), 'leg_l': (0.0, 0.0, 0.32), 'leg_r': (0.0, 0.0, -0.32),
         'shin_l': (0.0, 0.0, 0.0), 'shin_r': (0.0, 0.0, 0.0), 'head': (-0.25, 0.0, j * 2), 'torso': (0.0, 0.0, 0.0), 'y': 0.0}
    return p


def p_panic(t):
    """caught by the rising lava: running on the spot, arms flailing"""
    p = p_run(t * 3.2, 4.0, 1.1)
    s = math.sin(t * 19.0)
    p['arm_l'] = (-2.6 + 0.6 * s, 0.0, 0.6)
    p['arm_r'] = (-2.6 - 0.6 * s, 0.0, -0.6)
    p['fore_l'] = (-0.2, 0.0, 0.0)
    p['fore_r'] = (-0.2, 0.0, 0.0)
    p['torso'] = (-0.15, 0.0, 0.0)
    p['head'] = (-0.3, 0.0, 0.0)
    return p


def p_cheer(t, seed=0.0):
    s = math.sin(t * 12.0 + seed)
    p = {'arm_l': (-0.3, 0.0, 2.6 + s * 0.25), 'arm_r': (-0.3, 0.0, -2.6 - s * 0.25),
         'fore_l': (-0.4, 0.0, 0.0), 'fore_r': (-0.4, 0.0, 0.0), 'head': (-0.3, 0.0, 0.0), 'torso': (-0.08, 0.0, 0.0)}
    return _stand_legs(p, 0.02, 0.03, -0.03)


def p_dance(t):
    s = math.sin(t * 8.0)
    c = math.cos(t * 8.0)
    p = {'root': (0.0, 0.0, s * 0.12), 'arm_l': (-1.0 + c * 0.6, 0.0, 1.0), 'arm_r': (-1.0 - c * 0.6, 0.0, -1.0),
         'fore_l': (-1.2, 0.0, 0.0), 'fore_r': (-1.2, 0.0, 0.0), 'head': (0.0, 0.0, -s * 0.2), 'torso': (0.0, s * 0.25, 0.0)}
    hip = HIP + ANK - 0.06 - 0.05 * abs(s)
    a, b = ik_planted(hip, 0.05 * s, ANK + 0.12 * max(0.0, s))
    c2, d = ik_planted(hip, -0.05 * s, ANK + 0.12 * max(0.0, -s))
    p['y'] = hip - HIP
    p['leg_l'], p['shin_l'] = (a, 0.0, 0.12), (b, 0.0, 0.0)
    p['leg_r'], p['shin_r'] = (c2, 0.0, -0.12), (d, 0.0, 0.0)
    return p


def p_wave(t):
    s = math.sin(t * 9.0)
    p = {'arm_r': (0.0, 0.0, -2.5), 'fore_r': (0.0, 0.0, -0.4 + s * 0.5), 'arm_l': (0.05, 0.0, 0.14), 'fore_l': (-0.3, 0.0, 0.0),
         'head': (-0.1, 0.0, 0.1), 'torso': (0.0, -0.1, 0.0)}
    return _stand_legs(p, 0.01, 0.03, -0.02)


def p_stretch(t):
    """warm-up before the start: side bends with the arms up"""
    s = math.sin(t * 2.6)
    p = {'arm_l': (-0.2, 0.0, 2.7), 'arm_r': (-0.2, 0.0, -2.7), 'fore_l': (0.0, 0.0, 0.3), 'fore_r': (0.0, 0.0, -0.3),
         'torso': (0.0, 0.0, 0.32 * s), 'head': (0.0, 0.0, 0.15 * s)}
    return _stand_legs(p, 0.01, 0.0, 0.0)


def p_hop(t):
    """warm-up hopping on the spot (feet leave the ground; height is added by the caller)"""
    q = abs(math.sin(t * 6.0))
    p = p_crouch(0.35 * (1 - q))
    p['arm_l'] = (0.2 - 0.6 * q, 0.0, 0.3 + 0.4 * q)
    p['arm_r'] = (0.2 - 0.6 * q, 0.0, -0.3 - 0.4 * q)
    return p


# ---------------------------------------------------------------------- body points (ground snapping)
_SOLE = np.array([[x, -0.445, z] for x in (-0.055, 0.055) for z in (-0.06, 0.14)], np.float64)
_HAND = np.array([0.0, -0.31, 0.0])
_HEAD = np.array([0.0, 0.285, 0.0])


def lowest(pose, mode='feet'):
    """lowest y of the posed body in character space: 'feet' = shoe soles, 'all' = whole body (lying poses)"""
    Rs, Ts = skeleton().joint_transforms(pose)
    ys = []
    for j in ('shin_l', 'shin_r'):
        P = Ts[j][None, :] + _SOLE @ Rs[j].T
        ys.append(float(P[:, 1].min()))
    if mode == 'all':
        for j in ('fore_l', 'fore_r'):
            ys.append(float((Ts[j] + Rs[j] @ _HAND)[1]) - 0.06)
        ys.append(float((Ts['head'] + Rs['head'] @ _HEAD)[1]) - 0.3)
        for dy in (0.12, 0.28):
            ys.append(float((Ts['torso'] + Rs['torso'] @ np.array([0.0, dy, 0.0]))[1]) - 0.17)
        for j in ('shin_l', 'shin_r'):
            ys.append(float(Ts[j][1]) - 0.05)
    return min(ys)


def body_center_local(pose):
    """centre of the torso in character space (used to spin tumbling bodies around their middle)"""
    Rs, Ts = skeleton().joint_transforms(pose)
    return Ts['torso'] + Rs['torso'] @ np.array([0.0, 0.2, 0.0])
