"""Procedural seamless textures (512x512 RGB uint8) for floors and surfaces."""
import numpy as np
import cv2

_cache = {}


def tile_noise(n=512, scale=32.0, seed=1, octaves=4):
    """Seamless fractal noise in 0..1 (periodic, FFT based)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((n, n))
    amp, total = 1.0, 0.0
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(n)[None, :]
    f = np.sqrt(fx ** 2 + fy ** 2)
    for o in range(octaves):
        s = scale / (2 ** o)
        filt = np.exp(-((f * s) ** 2) * 8.0)
        wn = rng.standard_normal((n, n))
        layer = np.real(np.fft.ifft2(np.fft.fft2(wn) * filt))
        layer = (layer - layer.mean()) / (layer.std() + 1e-9)
        out += layer * amp
        total += amp
        amp *= 0.5
    out /= total
    out = (out - out.min()) / (out.max() - out.min() + 1e-9)
    return out


def _mix(c1, c2, t):
    c1 = np.asarray(c1, np.float64)
    c2 = np.asarray(c2, np.float64)
    return c1[None, None, :] * (1 - t[..., None]) + c2[None, None, :] * t[..., None]


def make(kind='grass', seed=1, color=None, n=512):
    key = (kind, seed, tuple(color) if color is not None else None, n)
    if key in _cache:
        return _cache[key]
    rng = np.random.default_rng(seed)
    nz = tile_noise(n, 60, seed)
    fine = tile_noise(n, 6, seed + 7, 2)
    if kind == 'grass':
        base = np.asarray(color or (104, 168, 74), np.float64)
        img = _mix(base * 0.82, base * 1.12, nz * 0.8 + fine * 0.2)
        blades = rng.random((n, n)) < 0.012
        img[blades] = np.clip(base * 1.35, 0, 255)
        dark = rng.random((n, n)) < 0.01
        img[dark] = base * 0.65
    elif kind == 'sand':
        base = np.asarray(color or (232, 206, 150), np.float64)
        yy, xx = np.mgrid[0:n, 0:n]
        rip = 0.5 + 0.5 * np.sin((yy / n * 2 * np.pi * 9) + nz * 6)
        img = _mix(base * 0.9, base * 1.05, rip * 0.5 + nz * 0.5)
    elif kind == 'dirt':
        base = np.asarray(color or (150, 110, 72), np.float64)
        img = _mix(base * 0.78, base * 1.12, nz * 0.7 + fine * 0.3)
        peb = rng.random((n, n)) < 0.006
        img[peb] = base * 1.35
    elif kind == 'asphalt':
        base = np.asarray(color or (78, 80, 86), np.float64)
        img = _mix(base * 0.9, base * 1.1, nz * 0.5 + fine * 0.5)
        sp = rng.random((n, n)) < 0.03
        img[sp] = base * 1.4
    elif kind == 'road':     # asphalt with a dashed centre line along Z (u axis = X)
        img = make('asphalt', seed, color, n).astype(np.float64)
        w = n // 64
        img[:, n // 2 - w:n // 2 + w][: n // 2] = (240, 210, 80)
        img[:, :w * 2] = (230, 230, 230)
        img[:, -w * 2:] = (230, 230, 230)
    elif kind == 'snow':
        base = np.asarray(color or (236, 244, 252), np.float64)
        img = _mix(base * 0.9, base, nz)
    elif kind == 'water':
        base = np.asarray(color or (40, 130, 200), np.float64)
        c = tile_noise(n, 30, seed + 3)
        caust = np.abs(np.sin(c * 14.0))
        img = _mix(base * 0.85, base * 1.25 + 20, (caust ** 6) * 0.7 + nz * 0.3)
    elif kind == 'lava':
        base = np.asarray(color or (200, 60, 20), np.float64)
        c = tile_noise(n, 40, seed + 5)
        cracks = np.clip(1 - np.abs(c - 0.5) * 14, 0, 1)
        img = _mix((70, 18, 10), base, nz * 0.6)
        img = img * (1 - cracks[..., None]) + np.array([255, 210, 70])[None, None, :] * cracks[..., None]
    elif kind == 'checker':
        c1 = np.asarray(color or (235, 235, 235), np.float64)
        c2 = c1 * 0.6
        yy, xx = np.mgrid[0:n, 0:n]
        k = ((xx // (n // 2)) + (yy // (n // 2))) % 2
        img = np.where(k[..., None] > 0, c1, c2).astype(np.float64)
    elif kind == 'tiles':
        base = np.asarray(color or (210, 210, 220), np.float64)
        img = _mix(base * 0.95, base * 1.02, nz)
        g = n // 4
        img[::g, :] = base * 0.6
        img[:, ::g] = base * 0.6
        img[1::g, :] = base * 0.75
        img[:, 1::g] = base * 0.75
    elif kind == 'wood':
        base = np.asarray(color or (176, 120, 70), np.float64)
        yy, xx = np.mgrid[0:n, 0:n]
        grain = 0.5 + 0.5 * np.sin(xx / n * 2 * np.pi * 24 + nz * 10)
        img = _mix(base * 0.8, base * 1.1, grain * 0.6 + fine * 0.4)
        img[:, ::n // 4] = base * 0.5
        for k in range(4):
            off = (k * 97 + 50) % n
            img[off, k * n // 4:(k + 1) * n // 4] = base * 0.5
    elif kind == 'metal':
        base = np.asarray(color or (150, 156, 166), np.float64)
        img = _mix(base * 0.85, base * 1.08, fine)
        g = n // 2
        img[::g, :] = base * 0.55
        img[:, ::g] = base * 0.55
    elif kind == 'stone':
        base = np.asarray(color or (140, 136, 130), np.float64)
        img = _mix(base * 0.8, base * 1.1, nz * 0.6 + fine * 0.4)
        bh, bw = n // 8, n // 4
        for r in range(8):
            img[r * bh, :] = base * 0.55
            off = (r % 2) * bw // 2
            for c in range(5):
                x = (off + c * bw) % n
                img[r * bh:(r + 1) * bh, x] = base * 0.55
    elif kind == 'space':
        img = np.zeros((n, n, 3)) + np.array([10, 10, 24])
        st = rng.random((n, n)) < 0.004
        img[st] = (255, 255, 255)
    else:
        base = np.asarray(color or (180, 180, 180), np.float64)
        img = _mix(base * 0.9, base * 1.05, nz)
    img = np.clip(img, 0, 255).astype(np.uint8)
    _cache[key] = img
    return img


def solid(color, n=64):
    return np.full((n, n, 3), np.asarray(color, np.uint8), np.uint8)
