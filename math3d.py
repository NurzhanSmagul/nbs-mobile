"""3D math helpers. Right-handed, Y is up, units are metres. Rotations are 3x3 numpy matrices."""
import math
import numpy as np


def v3(x, y=None, z=None):
    if y is None:
        return np.asarray(x, dtype=np.float64).reshape(3)
    return np.array([x, y, z], dtype=np.float64)


def normalize(v, axis=-1):
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v, axis=axis, keepdims=True)
    return v / np.maximum(n, 1e-12)


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)


def rot_axis(axis, a):
    """Rodrigues rotation about an arbitrary axis."""
    k = normalize(np.asarray(axis, dtype=np.float64))
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * (K @ K)


def euler(yaw=0.0, pitch=0.0, roll=0.0):
    """yaw about Y, then pitch about X, then roll about Z (radians)."""
    return rot_y(yaw) @ rot_x(pitch) @ rot_z(roll)


def look_rot(forward, up=(0, 1, 0)):
    """Rotation whose local +Z axis points along `forward` (local +Y stays as close to `up` as possible)."""
    f = normalize(np.asarray(forward, dtype=np.float64))
    u = np.asarray(up, dtype=np.float64)
    r = np.cross(u, f)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(np.array([0, 0, 1.0]) if abs(f[1]) > 0.9 else np.array([0, 1.0, 0]), f)
    r = normalize(r)
    u2 = np.cross(f, r)
    return np.stack([r, u2, f], axis=1)


def yaw_to(dx, dz):
    """Yaw angle that turns local +Z towards direction (dx, dz)."""
    return math.atan2(dx, dz)


def orthonormalize(R):
    u, _, vt = np.linalg.svd(R)
    return u @ vt


def integrate_rot(R, omega, dt):
    """Rotate R by angular velocity omega (world, rad/s) during dt."""
    w = np.linalg.norm(omega)
    if w < 1e-9:
        return R
    return rot_axis(omega / w, w * dt) @ R


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smoothstep(a, b, x):
    t = clamp((x - a) / (b - a) if b != a else 0.0)
    return t * t * (3 - 2 * t)


def ease_in_out(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.70158):
    t = clamp(t) - 1
    return t * t * ((s + 1) * t + s) + 1


def damp(current, target, k, dt):
    """Frame-rate independent exponential smoothing (works on floats and numpy arrays)."""
    a = 1 - math.exp(-k * dt)
    return current + (target - current) * a


class Rng:
    """Deterministic random helper (seeded); use one per game so videos are reproducible."""
    def __init__(self, seed):
        self.r = np.random.default_rng(int(seed) & 0xFFFFFFFF)

    def uniform(self, a=0.0, b=1.0, size=None):
        return self.r.uniform(a, b, size)

    def normal(self, m=0.0, s=1.0, size=None):
        return self.r.normal(m, s, size)

    def integer(self, a, b):
        """integer in [a, b] inclusive"""
        return int(self.r.integers(a, b + 1))

    def choice(self, seq):
        return seq[int(self.r.integers(0, len(seq)))]

    def shuffle(self, seq):
        seq = list(seq)
        self.r.shuffle(seq)
        return seq

    def chance(self, p):
        return self.r.uniform() < p
