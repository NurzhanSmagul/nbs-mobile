"""Procedural sound effects, procedural background music and the final mixer (numpy only)."""
import math, wave, struct
import numpy as np

SR = 44100
_cache = {}


# ---------------------------------------------------------------------- building blocks
def _t(dur):
    return np.arange(int(dur * SR)) / SR


def _rng(seed, salt=0):
    return np.random.default_rng((int(seed) * 7919 + salt * 104729) & 0xFFFFFFFF)


def _noise(n, rng):
    return rng.standard_normal(n).astype(np.float64)


def _env_exp(n, decay, attack=0.002):
    t = np.arange(n) / SR
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-t / max(decay, 1e-4))


def _adsr(n, a=0.01, d=0.1, s=0.7, r=0.1):
    t = np.arange(n) / SR
    dur = n / SR
    e = np.where(t < a, t / max(a, 1e-4), np.where(t < a + d, 1 - (1 - s) * (t - a) / max(d, 1e-4), s))
    rel = np.clip((dur - t) / max(r, 1e-4), 0, 1)
    return e * rel


def _band(x, lo=None, hi=None, slope=4.0):
    """Static FFT band-pass with soft edges (lo/hi in Hz)."""
    n = len(x)
    if n < 8:
        return x
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = np.ones_like(f)
    if lo:
        g *= 1 / (1 + (lo / np.maximum(f, 1)) ** slope)
    if hi:
        g *= 1 / (1 + (f / hi) ** slope)
    return np.fft.irfft(X * g, n)


def _sweep(f0, f1, dur, curve='exp', phase=0.0):
    t = _t(dur)
    if curve == 'exp' and f0 > 0 and f1 > 0:
        f = f0 * (f1 / f0) ** (t / dur)
    else:
        f = f0 + (f1 - f0) * t / dur
    return np.sin(2 * np.pi * np.cumsum(f) / SR + phase), f


def _fm_freq(freqs):
    return np.sin(2 * np.pi * np.cumsum(freqs) / SR)


def _square(f, n, harm=9):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k in range(1, harm + 1, 2):
        if f * k > SR / 2.2:
            break
        out += np.sin(2 * np.pi * f * k * t) / k
    return out * 0.9


def _saw(f, n, harm=12):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for k in range(1, harm + 1):
        if f * k > SR / 2.2:
            break
        out += np.sin(2 * np.pi * f * k * t) / k
    return out * 0.6


def _fade(x, ms=3):
    n = min(len(x) // 2, int(SR * ms / 1000))
    if n > 0:
        r = np.linspace(0, 1, n)
        if x.ndim == 2:
            r = r[:, None]
        x[:n] *= r
        x[-n:] *= r[::-1]
    return x


def _norm(x, peak=0.9):
    m = np.max(np.abs(x)) if len(x) else 0
    return x * (peak / m) if m > 1e-9 else x


def _st(m, width=0.0, rng=None, pan=0.0):
    """mono -> stereo with optional decorrelated width"""
    m = np.asarray(m, np.float64)
    if width > 0 and rng is not None:
        d = int(SR * 0.011)
        l = m.copy()
        r = np.concatenate([np.zeros(d), m[:-d]]) if len(m) > d else m.copy()
        l = m * (1 - width * 0.5) + r * width * 0.5
        r2 = m * (1 - width * 0.5) + np.concatenate([m[d // 2:], np.zeros(d // 2)]) * width * 0.5
        st = np.stack([l, r2], 1)
    else:
        st = np.stack([m, m], 1)
    if pan:
        a = (pan + 1) * math.pi / 4
        st[:, 0] *= math.cos(a) * 1.414
        st[:, 1] *= math.sin(a) * 1.414
    return st


def _out(m, peak=0.85, width=0.0, rng=None):
    x = _fade(_norm(np.asarray(m, np.float64), peak))
    return _st(x, width, rng).astype(np.float32)


def _param_curve(v, n, dur):
    """constant or list of (t, value) -> per-sample array"""
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple)):
        ts = np.array([p[0] for p in v], float)
        vs = np.array([p[1] for p in v], float)
        return np.interp(np.arange(n) / SR, ts, vs)
    return np.full(n, float(v))


# ---------------------------------------------------------------------- effects
def _crowd(n, rng, lo=300, hi=3000, am=4.0, voices=6):
    out = np.zeros(n)
    for v in range(voices):
        x = _band(_noise(n, rng), lo * rng.uniform(0.8, 1.2), hi * rng.uniform(0.8, 1.2), 3)
        mod = 0.6 + 0.4 * np.sin(2 * np.pi * rng.uniform(am * 0.5, am * 1.5) * np.arange(n) / SR + rng.uniform(0, 6))
        out += x * mod
    # vowel-ish formants
    out = out + 0.6 * _band(out, 600, 1300, 6)
    return out


def _inharm(n, rng, fmin, fmax, k=8, decay=(0.05, 0.4)):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for _ in range(k):
        f = rng.uniform(fmin, fmax)
        out += np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-t / rng.uniform(*decay)) * rng.uniform(0.4, 1)
    return out


def _sfx(name, seed=0, **p):
    rng = _rng(seed, hash(name) % 1000)
    s = float(p.get('strength', 0.7))
    if name == 'pop':
        x, _ = _sweep(900 * rng.uniform(0.9, 1.1), 280, 0.07)
        return _out(x * _env_exp(len(x), 0.03))
    if name in ('click', 'tick'):
        n = int(SR * (0.012 if name == 'click' else 0.008))
        x = _band(_noise(n, rng), 1500 + 2500 * s, 9000) * _env_exp(n, 0.003)
        x += np.sin(2 * np.pi * rng.uniform(2200, 3400) * np.arange(n) / SR) * _env_exp(n, 0.004) * 0.6
        return _out(x, 0.35 + 0.5 * s)
    if name == 'bounce':
        x, _ = _sweep(260 * rng.uniform(0.9, 1.15), 110, 0.14)
        x = x * _env_exp(len(x), 0.05) + _band(_noise(len(x), rng), 200, 1500) * _env_exp(len(x), 0.01) * 0.3
        return _out(x, 0.4 + 0.5 * s)
    if name in ('thud', 'land'):
        d = 0.25 if name == 'thud' else 0.16
        x, _ = _sweep(95, 45, d)
        x = x * _env_exp(len(x), d / 3) + _band(_noise(len(x), rng), None, 600) * _env_exp(len(x), 0.02) * 0.5
        return _out(x, 0.6 + 0.3 * s)
    if name == 'impact':
        n = int(SR * 0.35)
        x = _band(_noise(n, rng), 150, 3500) * _env_exp(n, 0.05) * 0.8
        b, _ = _sweep(120, 50, 0.35)
        x += b * _env_exp(n, 0.08)
        return _out(x, 0.5 + 0.45 * s)
    if name == 'heavy_impact':
        n = int(SR * 1.0)
        b, _ = _sweep(70, 28, 1.0)
        x = b * _env_exp(n, 0.25) * 1.2 + _band(_noise(n, rng), 60, 2500) * _env_exp(n, 0.08)
        x += _band(_noise(n, rng), None, 200) * _env_exp(n, 0.4) * 0.6
        return _out(x, 0.95, 0.3, rng)
    if name in ('whoosh', 'swoosh'):
        d = 0.55 if name == 'whoosh' else 0.32
        n = int(SR * d)
        t = np.arange(n) / n
        env = np.sin(np.pi * t) ** 2
        lo = _band(_noise(n, rng), 300, 1400, 2)
        hi = _band(_noise(n, rng), 1400, 6000, 2)
        x = lo * (1 - t) + hi * t
        st = np.stack([x * env * (1 - 0.6 * t), x * env * (0.4 + 0.6 * t)], 1)
        return (_fade(st / (np.abs(st).max() + 1e-9)) * 0.7).astype(np.float32)
    if name in ('explosion', 'big_explosion', 'cannon'):
        d = {'explosion': 1.6, 'big_explosion': 3.0, 'cannon': 1.1}[name]
        n = int(SR * d)
        crack = _band(_noise(n, rng), 800, 8000) * _env_exp(n, 0.02)
        body = _band(_noise(n, rng), None, 900, 2) * _env_exp(n, d / 4, 0.004)
        boom, _ = _sweep(65 if name != 'cannon' else 90, 26, d)
        x = crack * 0.6 + body * 1.2 + boom * _env_exp(n, d / 3) * 1.3
        x += _band(_noise(n, rng), None, 120) * _env_exp(n, d / 2) * 0.8
        return _out(np.tanh(x * 1.5), 0.98, 0.6, rng)
    if name == 'metal_crash':
        n = int(SR * 1.4)
        x = _inharm(n, rng, 300, 4200, 14, (0.08, 0.6)) * 0.5
        x += _band(_noise(n, rng), 400, 7000) * _env_exp(n, 0.15)
        for _ in range(6):
            o = int(rng.uniform(0.05, 0.9) * SR)
            m = int(SR * 0.06)
            if o + m < n:
                x[o:o + m] += _band(_noise(m, rng), 1500, 8000) * _env_exp(m, 0.012) * rng.uniform(0.3, 0.8)
        b, _ = _sweep(90, 40, 1.4)
        x += b * _env_exp(n, 0.15) * 0.7
        return _out(x, 0.95, 0.5, rng)
    if name == 'glass_break':
        n = int(SR * 1.0)
        x = _inharm(n, rng, 2500, 9000, 18, (0.02, 0.25)) * 0.5
        for _ in range(14):
            o = int(rng.uniform(0, 0.7) * SR)
            m = int(SR * 0.03)
            if o + m < n:
                x[o:o + m] += _band(_noise(m, rng), 3000, 12000) * _env_exp(m, 0.008) * rng.uniform(0.2, 0.7)
        x += _band(_noise(n, rng), 2000, 10000) * _env_exp(n, 0.05)
        return _out(x, 0.8, 0.5, rng)
    if name in ('wood_break', 'block_break'):
        d = 0.7 if name == 'wood_break' else 0.3
        n = int(SR * d)
        x = _band(_noise(n, rng), 400, 2500) * _env_exp(n, 0.03) * 1.2
        k, _ = _sweep(170, 90, d)
        x += k * _env_exp(n, 0.06)
        for _ in range(5 if name == 'wood_break' else 3):
            o = int(rng.uniform(0.02, d * 0.8) * SR)
            m = int(SR * 0.04)
            if o + m < n:
                x[o:o + m] += _band(_noise(m, rng), 800, 4000) * _env_exp(m, 0.01) * rng.uniform(0.2, 0.6)
        return _out(x, 0.75)
    if name == 'block_place':
        n = int(SR * 0.09)
        x = np.sin(2 * np.pi * rng.uniform(260, 340) * np.arange(n) / SR) * _env_exp(n, 0.02)
        x += _band(_noise(n, rng), 1000, 5000) * _env_exp(n, 0.004) * 0.5
        return _out(x, 0.6)
    if name == 'coin':
        a = _square(988, int(SR * 0.08), 5) * _env_exp(int(SR * 0.08), 0.2)
        b = _square(1319, int(SR * 0.32), 5) * _env_exp(int(SR * 0.32), 0.12)
        return _out(np.concatenate([a, b]), 0.5)
    if name == 'ding':
        n = int(SR * 1.3)
        t = np.arange(n) / SR
        f = 1046 * rng.uniform(0.98, 1.02)
        x = sum(np.sin(2 * np.pi * f * m * t) * np.exp(-t / d) * a for m, d, a in ((1, 0.6, 1), (2.76, 0.3, 0.5), (5.4, 0.12, 0.3)))
        return _out(x, 0.55)
    if name == 'powerup':
        notes = [523, 659, 784, 1046, 659, 784, 1046, 1318]
        seg = int(SR * 0.06)
        x = np.concatenate([_square(f, seg, 7) * _adsr(seg, 0.002, 0.02, 0.6, 0.01) for f in notes])
        return _out(x, 0.5)
    if name == 'countdown_beep':
        n = int(SR * 0.16)
        x = np.sin(2 * np.pi * 880 * np.arange(n) / SR) * _adsr(n, 0.003, 0.03, 0.8, 0.04)
        return _out(x, 0.55)
    if name in ('go_horn', 'fanfare', 'victory'):
        if name == 'go_horn':
            chords = [([440, 554, 659], 0.75)]
        elif name == 'fanfare':
            chords = [([523, 659, 784], 0.18), ([523, 659, 784], 0.18), ([659, 784, 1046], 0.7)]
        else:
            chords = [([392, 494, 587], 0.16), ([523, 659, 784], 0.16), ([587, 740, 880], 0.16), ([784, 988, 1175], 1.1)]
        parts = []
        for fs, d in chords:
            n = int(SR * d)
            t = np.arange(n) / SR
            vib = 1 + 0.006 * np.sin(2 * np.pi * 5.5 * t)
            x = sum(_fm_freq(np.full(n, f) * vib) * 0.6 + _fm_freq(np.full(n, f * 2) * vib) * 0.25 + _fm_freq(np.full(n, f * 3) * vib) * 0.12
                    for f in fs)
            parts.append(x * _adsr(n, 0.02, 0.1, 0.8, min(0.25, d * 0.4)))
        return _out(np.concatenate(parts), 0.75, 0.4, rng)
    if name == 'fail':
        notes = [(392, 0.3), (370, 0.3), (349, 0.3), (330, 1.0)]
        parts = []
        for f, d in notes:
            n = int(SR * d)
            t = np.arange(n) / SR
            vib = 1 + (0.02 * np.sin(2 * np.pi * 6 * t) if d > 0.5 else 0)
            x = _fm_freq(np.full(n, f) * vib) + 0.5 * _fm_freq(np.full(n, 2 * f) * vib) + 0.3 * _fm_freq(np.full(n, 3 * f) * vib)
            parts.append(_band(x, None, 1800) * _adsr(n, 0.02, 0.05, 0.8, 0.08))
        return _out(np.concatenate(parts), 0.6)
    if name in ('cheer', 'crowd_aah'):
        n = int(SR * (2.6 if name == 'cheer' else 1.8))
        t = np.arange(n) / n
        x = _crowd(n, rng, 350 if name == 'cheer' else 250, 3500 if name == 'cheer' else 1800, 5 if name == 'cheer' else 2.5)
        env = np.clip(t / 0.12, 0, 1) * np.clip((1 - t) / 0.45, 0, 1)
        if name == 'crowd_aah':
            x = _band(x, 200, 1500)
        return _out(x * env, 0.7, 0.8, rng)
    if name == 'boing':
        n = int(SR * 0.6)
        t = np.arange(n) / SR
        f = 220 + 260 * np.exp(-t / 0.25) * (1 + 0.5 * np.sin(2 * np.pi * 14 * t))
        return _out(_fm_freq(f) * _env_exp(n, 0.25), 0.6)
    if name == 'splash':
        n = int(SR * 0.9)
        x = _band(_noise(n, rng), 200, 5000) * _env_exp(n, 0.15, 0.01)
        for _ in range(10):
            o = int(rng.uniform(0.05, 0.7) * SR)
            b, _ = _sweep(rng.uniform(300, 600), rng.uniform(900, 1500), 0.05)
            if o + len(b) < n:
                x[o:o + len(b)] += b * _env_exp(len(b), 0.02) * 0.3
        return _out(x, 0.75, 0.5, rng)
    if name == 'sizzle':
        n = int(SR * 1.2)
        x = _band(_noise(n, rng), 3000, 12000) * _env_exp(n, 0.5, 0.02) * 0.5
        for _ in range(40):
            o = int(rng.uniform(0, 1.1) * SR)
            m = int(SR * 0.004)
            if o + m < n:
                x[o:o + m] += _noise(m, rng) * rng.uniform(0.3, 1)
        return _out(x, 0.6, 0.5, rng)
    if name in ('zap', 'laser'):
        d = 0.25 if name == 'zap' else 0.32
        n = int(SR * d)
        t = np.arange(n) / SR
        f = (1400 if name == 'zap' else 2200) * np.exp(-t / (d / 2.2)) + 180
        x = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.4 if name == 'zap' else _fm_freq(f)
        return _out(x * _env_exp(n, d / 2), 0.5)
    if name == 'sword_clash':
        n = int(SR * 0.7)
        x = _inharm(n, rng, 1800, 7000, 10, (0.05, 0.35)) + _band(_noise(n, rng), 2000, 10000) * _env_exp(n, 0.01) * 2
        return _out(x, 0.6, 0.3, rng)
    if name == 'arrow':
        n = int(SR * 0.45)
        t = np.arange(n) / n
        x = _band(_noise(n, rng), 1500, 4500, 6) * np.sin(np.pi * t) ** 2
        k = int(SR * 0.06)
        x[-k:] += np.sin(2 * np.pi * 180 * np.arange(k) / SR) * _env_exp(k, 0.02) * 0.8
        return _out(x, 0.5)
    if name == 'magic':
        n = int(SR * 1.1)
        t = np.arange(n) / SR
        x = np.zeros(n)
        for i, f in enumerate([1046, 1318, 1568, 2093, 2637]):
            o = int(i * 0.07 * SR)
            m = n - o
            x[o:] += np.sin(2 * np.pi * f * np.arange(m) / SR) * _env_exp(m, 0.3) * 0.4
        x += _band(_noise(n, rng), 5000, 14000) * _env_exp(n, 0.4) * 0.2
        return _out(x, 0.5, 0.7, rng)
    if name == 'drumroll':
        d = float(p.get('duration', 2.0))
        n = int(SR * d)
        x = np.zeros(n)
        step = int(SR / 18)
        for i, o in enumerate(range(0, n - step, step)):
            amp = 0.25 + 0.75 * (o / n) ** 1.5
            x[o:o + step] += _band(_noise(step, rng), 300, 6000) * _env_exp(step, 0.02) * amp * rng.uniform(0.8, 1.1)
        return _out(x, 0.6)
    if name in ('rumble', 'wind', 'crowd_ambience', 'fire', 'water_ambience', 'marble_roll'):
        d = float(p.get('duration', 3.0))
        n = int(SR * d)
        t = np.arange(n) / SR
        if name == 'rumble':
            x = _band(_noise(n, rng), None, 110, 3) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.7 * t))
        elif name == 'wind':
            x = _band(_noise(n, rng), 200, 1200, 2) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.15 * t + 1) ** 2)
        elif name == 'crowd_ambience':
            x = _crowd(n, rng, 250, 2500, 2.0, 8) * 0.6
        elif name == 'fire':
            x = _band(_noise(n, rng), None, 500) * 0.5
            for _ in range(int(d * 25)):
                o = int(rng.uniform(0, d - 0.01) * SR)
                m = int(SR * 0.005)
                x[o:o + m] += _band(_noise(m, rng), 2000, 9000) * rng.uniform(0.2, 1.0)
        elif name == 'water_ambience':
            x = _band(_noise(n, rng), 300, 3000, 2) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * t) ** 2)
        else:   # marble_roll
            sp = _param_curve(p.get('speed', 0.6), n, d)
            base = _band(_noise(n, rng), 60, 700, 2)
            hiss = _band(_noise(n, rng), 1500, 6000, 2)
            x = base * (0.5 + 0.5 * sp) + hiss * 0.15 * sp
            x *= 1 + 0.25 * np.sin(2 * np.pi * (6 + 10 * sp) * t)
        env = np.clip(t / 0.3, 0, 1) * np.clip((d - t) / 0.5, 0, 1)
        return _out(x * env, 0.6, 0.7, rng)
    if name == 'engine':
        d = float(p.get('duration', 3.0))
        n = int(SR * d)
        rpm = _param_curve(p.get('rpm', 3000), n, d)
        f = rpm / 60.0 * 2.0
        ph = np.cumsum(f) / SR
        x = np.sin(2 * np.pi * ph) + 0.6 * np.sin(4 * np.pi * ph) + 0.4 * np.sin(6 * np.pi * ph + 0.5) + 0.25 * np.sign(np.sin(2 * np.pi * ph * 0.5))
        x = _band(x, 30, 2500) + _band(_noise(n, rng), 100, 1500) * 0.15 * (rpm / 6000.0)
        t = np.arange(n) / SR
        env = np.clip(t / 0.2, 0, 1) * np.clip((d - t) / 0.3, 0, 1)
        return _out(x * env, 0.55, 0.3, rng)
    if name == 'siren':
        d = float(p.get('duration', 3.0))
        n = int(SR * d)
        t = np.arange(n) / SR
        f = 900 + 350 * np.sin(2 * np.pi * 0.45 * t)
        x = _fm_freq(f) + 0.35 * _fm_freq(2 * f)
        env = np.clip(t / 0.2, 0, 1) * np.clip((d - t) / 0.3, 0, 1)
        return _out(x * env, 0.4)
    if name == 'tire_screech':
        n = int(SR * 0.9)
        t = np.arange(n) / SR
        x = _band(_noise(n, rng), 1800, 3600, 8) * (0.7 + 0.3 * np.sin(2 * np.pi * 37 * t))
        x += _fm_freq(np.full(n, 2400) * (1 + 0.01 * np.sin(2 * np.pi * 9 * t))) * 0.25
        return _out(x * _adsr(n, 0.03, 0.1, 0.8, 0.3), 0.55)
    if name == 'jump':
        x, _ = _sweep(320, 760, 0.16)
        return _out(x * _env_exp(len(x), 0.09), 0.45)
    if name == 'footsteps':
        d = float(p.get('duration', 2.0))
        rate = float(p.get('rate', 4.0))
        n = int(SR * d)
        x = np.zeros(n)
        k = int(SR * 0.07)
        for i, o in enumerate(np.arange(0, d - 0.08, 1.0 / rate)):
            o = int(o * SR)
            x[o:o + k] += (_band(_noise(k, rng), 100, 1800) * 0.6 + np.sin(2 * np.pi * 90 * np.arange(k) / SR)) * _env_exp(k, 0.015) * rng.uniform(0.6, 1)
        return _out(x, 0.5)
    if name == 'slide':
        n = int(SR * 0.45)
        x = _band(_noise(n, rng), 400, 3000) * _adsr(n, 0.02, 0.1, 0.7, 0.2)
        return _out(x, 0.45)
    if name in ('button', 'notification'):
        fs = [660, 990] if name == 'button' else [880, 1320]
        seg = int(SR * (0.05 if name == 'button' else 0.12))
        x = np.concatenate([np.sin(2 * np.pi * f * np.arange(seg) / SR) * _env_exp(seg, 0.05) for f in fs])
        return _out(x, 0.45)
    if name == 'elimination':
        parts = []
        for f, d in ((392, 0.18), (330, 0.18), (262, 0.6)):
            n = int(SR * d)
            parts.append(_square(f, n, 7) * _adsr(n, 0.005, 0.05, 0.7, 0.08))
        return _out(np.concatenate(parts), 0.5)
    if name == 'buzzer':
        n = int(SR * 0.6)
        x = _saw(150, n, 20) + _saw(155, n, 20)
        return _out(x * _adsr(n, 0.01, 0.05, 0.9, 0.05), 0.5)
    if name in ('heartbeat', 'clock_ticking'):
        d = float(p.get('duration', 3.0))
        n = int(SR * d)
        x = np.zeros(n)
        if name == 'heartbeat':
            bpm = float(p.get('bpm', 80))
            for o in np.arange(0, d - 0.4, 60 / bpm):
                for dt, a in ((0, 1.0), (0.22, 0.7)):
                    k = int(SR * 0.12)
                    s0 = int((o + dt) * SR)
                    if s0 + k < n:
                        b, _ = _sweep(70, 40, 0.12)
                        x[s0:s0 + k] += b * _env_exp(k, 0.04) * a
        else:
            for i, o in enumerate(np.arange(0, d - 0.05, 0.5)):
                k = int(SR * 0.03)
                s0 = int(o * SR)
                f = 2400 if i % 2 == 0 else 1800
                x[s0:s0 + k] += np.sin(2 * np.pi * f * np.arange(k) / SR) * _env_exp(k, 0.006)
        return _out(x, 0.6)
    if name == 'thunder':
        n = int(SR * 3.5)
        x = _band(_noise(n, rng), None, 300) * _env_exp(n, 1.2, 0.05) + _band(_noise(n, rng), 500, 5000) * _env_exp(n, 0.08) * 0.8
        return _out(x, 0.9, 0.7, rng)
    if name == 'punch':
        n = int(SR * 0.18)
        b, _ = _sweep(140, 60, 0.18)
        x = b * _env_exp(n, 0.05) + _band(_noise(n, rng), 800, 5000) * _env_exp(n, 0.01) * 0.8
        return _out(x, 0.7)
    if name == 'slingshot':
        n = int(SR * 0.45)
        b, _ = _sweep(500, 140, 0.45)
        x = b * _env_exp(n, 0.12) * 0.7 + _band(_noise(n, rng), 1000, 4000) * np.sin(np.pi * np.arange(n) / n) * 0.4
        return _out(x, 0.6)
    raise ValueError('unknown sfx %r; valid: %s' % (name, ', '.join(SFX_NAMES)))


SFX_NAMES = ['pop', 'click', 'tick', 'bounce', 'thud', 'impact', 'heavy_impact', 'whoosh', 'swoosh', 'explosion', 'big_explosion',
             'metal_crash', 'glass_break', 'wood_break', 'coin', 'ding', 'powerup', 'countdown_beep', 'go_horn', 'cheer',
             'crowd_aah', 'boing', 'splash', 'sizzle', 'zap', 'laser', 'sword_clash', 'arrow', 'magic', 'victory', 'fail',
             'drumroll', 'rumble', 'engine', 'siren', 'tire_screech', 'jump', 'land', 'footsteps', 'slide', 'button',
             'notification', 'elimination', 'buzzer', 'fanfare', 'heartbeat', 'clock_ticking', 'wind', 'crowd_ambience',
             'fire', 'water_ambience', 'thunder', 'punch', 'block_place', 'block_break', 'cannon', 'slingshot', 'marble_roll']


def sfx(name, seed=0, **params):
    key = (name, int(seed), tuple(sorted((k, str(v)) for k, v in params.items())))
    if key not in _cache:
        if len(_cache) > 600:
            _cache.clear()
        _cache[key] = _sfx(name, seed, **params)
    return _cache[key]


# ---------------------------------------------------------------------- music
STYLES = {
    #          bpm, key root (midi), minor, progression (scale degrees), lead wave, swing, drum pattern
    'race':     (140, 57, False, [0, 5, 3, 4], 'square', 0.0, 'four'),
    'battle':   (118, 50, True, [0, 5, 6, 4], 'saw', 0.0, 'epic'),
    'funny':    (124, 60, False, [0, 3, 4, 0], 'pluck', 0.12, 'bounce'),
    'chase':    (152, 52, True, [0, 0, 5, 6], 'saw', 0.0, 'drive'),
    'chill':    (86, 55, False, [0, 5, 3, 4], 'keys', 0.08, 'soft'),
    'build':    (112, 60, False, [0, 4, 5, 3], 'pluck', 0.05, 'four'),
    'suspense': (92, 50, True, [0, 1, 0, 6], 'pad', 0.0, 'pulse'),
    'arcade':   (136, 60, False, [0, 5, 3, 4], 'chip', 0.0, 'four'),
}
MUSIC_STYLES = list(STYLES)
MAJ = [0, 2, 4, 5, 7, 9, 11]
MIN = [0, 2, 3, 5, 7, 8, 10]


def _mf(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _note(wave, f, dur, vel=1.0, rng=None):
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    if wave == 'square' or wave == 'chip':
        x = _square(f, n, 7 if wave == 'square' else 15)
        if wave == 'chip':
            x = np.sign(np.sin(2 * np.pi * f * t)) * 0.35 + x * 0.3
        env = _adsr(n, 0.004, 0.08, 0.55, min(0.06, dur * 0.3))
    elif wave == 'saw':
        x = _saw(f, n, 10) + _saw(f * 1.006, n, 10) * 0.7
        env = _adsr(n, 0.01, 0.12, 0.6, min(0.08, dur * 0.3))
    elif wave == 'pluck':
        x = np.sin(2 * np.pi * f * t) + 0.5 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.05)
        env = np.exp(-t / max(0.08, dur * 0.4)) * np.clip(t / 0.003, 0, 1)
    elif wave == 'keys':
        x = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(6 * np.pi * f * t) * np.exp(-t / 0.3)
        env = np.exp(-t / max(0.3, dur)) * np.clip(t / 0.005, 0, 1)
    else:  # pad
        x = _saw(f, n, 6) + _saw(f * 1.01, n, 6) + _saw(f * 0.99, n, 6)
        x = _band(x, None, 1500)
        env = _adsr(n, min(0.3, dur * 0.3), 0.2, 0.8, min(0.4, dur * 0.4))
    return x * env * vel


def _kick(rng):
    b, _ = _sweep(150, 45, 0.28)
    return b * _env_exp(len(b), 0.09) * 1.1


def _snare(rng):
    n = int(SR * 0.2)
    return _band(_noise(n, rng), 1200, 9000) * _env_exp(n, 0.05) * 0.7 + np.sin(2 * np.pi * 190 * np.arange(n) / SR) * _env_exp(n, 0.03) * 0.5


def _hat(rng, open_=False):
    n = int(SR * (0.18 if open_ else 0.045))
    return _band(_noise(n, rng), 7000, 16000) * _env_exp(n, 0.06 if open_ else 0.012) * 0.35


def _reverb(x, rng, decay=0.9, mix=0.18):
    n_ir = int(SR * decay)
    ir = rng.standard_normal(n_ir) * np.exp(-np.arange(n_ir) / SR / (decay / 4))
    ir = _band(ir, 300, 7000)
    ir /= np.sqrt((ir ** 2).sum()) + 1e-9
    N = 1
    while N < len(x) + n_ir:
        N *= 2
    out = np.zeros_like(x)
    for c in range(x.shape[1]):
        irc = np.roll(ir, int(c * SR * 0.007))
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c], N) * np.fft.rfft(irc, N), N)[:len(x)]
    return x * (1 - mix) + out * mix * 2.2


def music(style, duration, seed=0, bpm=None, intensity=None):
    if style not in STYLES:
        style = 'race'
    key = ('music', style, round(duration, 2), seed, bpm, str(intensity))
    if key in _cache:
        return _cache[key]
    sbpm, root, minor, prog, lead_wave, swing, drums = STYLES[style]
    bpm = bpm or sbpm
    rng = _rng(seed, 77)
    beat = 60.0 / bpm
    bar = beat * 4
    n = int(duration * SR)
    scale = MIN if minor else MAJ
    root = root + int(rng.integers(-2, 3))
    layers = {k: np.zeros((n, 2)) for k in ('drums', 'bass', 'chords', 'lead')}

    def add(layer, x, t0, pan=0.0):
        s0 = int(t0 * SR)
        if s0 >= n or len(x) == 0:
            return
        x = x[:n - s0]
        a = (pan + 1) * math.pi / 4
        layers[layer][s0:s0 + len(x), 0] += x * math.cos(a) * 1.414
        layers[layer][s0:s0 + len(x), 1] += x * math.sin(a) * 1.414

    def deg(d, octave=0):
        o, i = divmod(d, 7)
        return root + scale[i] + 12 * (o + octave)
    # lead motif: 8 eighth-note steps (scale degrees or rests)
    motif = [int(rng.integers(0, 8)) if rng.random() > 0.25 else None for _ in range(8)]
    motif[0] = 0 if motif[0] is None else motif[0]
    motif2 = [m if (m is None or rng.random() > 0.35) else int(rng.integers(0, 8)) for m in motif]
    kick, snare, hat, ohat = _kick(rng), _snare(rng), _hat(rng), _hat(rng, True)
    nbars = int(math.ceil(duration / bar)) + 1
    for b in range(nbars):
        t0 = b * bar
        if t0 >= duration:
            break
        ch = prog[b % len(prog)]
        intro = b == 0
        # drums
        for s in range(8):
            ts = t0 + s * beat / 2 + (swing * beat / 2 if s % 2 else 0)
            if drums in ('four', 'drive', 'bounce'):
                if s % 2 == 0 and not intro:
                    add('drums', kick, ts)
                if s in (2, 6) and not intro:
                    add('drums', snare, ts, 0.05)
                add('drums', hat * (0.7 if s % 2 else 1.0), ts, 0.3)
                if drums == 'drive':
                    add('drums', hat * 0.5, ts + beat / 4, -0.3)
            elif drums == 'epic':
                if s in (0, 3, 4) and not intro:
                    add('drums', kick * 1.2, ts)
                if s in (2, 6):
                    add('drums', snare * 1.1, ts)
                if s % 2 == 0:
                    add('drums', ohat * 0.6, ts, 0.3)
            elif drums == 'soft':
                if s in (0, 5) and not intro:
                    add('drums', kick * 0.7, ts)
                if s in (2, 6):
                    add('drums', snare * 0.4, ts)
                add('drums', hat * 0.5, ts, 0.25)
            else:  # pulse
                if s % 2 == 0:
                    add('drums', kick * 0.8, ts)
                if s == 6:
                    add('drums', hat * 0.8, ts, 0.3)
        # bass
        bw = 'saw' if style in ('battle', 'chase', 'race') else ('square' if style == 'arcade' else 'pluck')
        pattern = [0, 0, 7, 0, 0, 0, 7, 5] if drums in ('four', 'drive') else [0, None, 0, None, 0, None, 7, None]
        for s, iv in enumerate(pattern):
            if iv is None:
                continue
            f = _mf(deg(ch, -2) + (iv if iv != 7 else 7))
            x = _note(bw, f, beat / 2 * 0.9, 0.55)
            x = _band(x, None, 900)
            add('bass', x, t0 + s * beat / 2)
        # chords (pad or stabs)
        tones = [_mf(deg(ch + k, 0)) for k in (0, 2, 4)]
        if style in ('suspense', 'chill', 'battle'):
            for f in tones:
                add('chords', _note('pad', f, bar * 0.98, 0.22), t0, float(rng.uniform(-0.4, 0.4)))
        else:
            for s in (0, 3, 6) if style != 'funny' else (1, 3, 5, 7):
                for f in tones:
                    add('chords', _note('keys' if style != 'arcade' else 'chip', f, beat * 0.7, 0.16), t0 + s * beat / 2, float(rng.uniform(-0.5, 0.5)))
        # lead (from bar 2, every other 2-bar phrase varies)
        if b >= 1 and not (style == 'suspense' and b % 4 != 1):
            mot = motif if (b // 2) % 2 == 0 else motif2
            for s, d in enumerate(mot):
                if d is None:
                    continue
                f = _mf(deg(ch + d, 1))
                add('lead', _note(lead_wave if lead_wave != 'pad' else 'keys', f, beat / 2 * 0.85, 0.32), t0 + s * beat / 2, 0.15)
    t = np.arange(n) / SR
    if intensity:
        k = _param_curve(intensity, n, duration)
    else:
        k = np.ones(n)
    gd = np.clip((k - 0.15) / 0.5, 0, 1)
    gl = np.clip((k - 0.35) / 0.4, 0, 1)
    mix = layers['drums'] * gd[:, None] * 0.9 + layers['bass'] * 0.8 + layers['chords'] * 0.7 + layers['lead'] * (0.4 + 0.6 * gl)[:, None]
    mix = _reverb(mix, rng, 1.1, 0.16)
    fade = np.clip((duration - t) / 1.5, 0, 1) * np.clip(t / 0.05, 0, 1)
    mix *= fade[:, None]
    rms = np.sqrt(np.mean(mix ** 2)) + 1e-9
    mix *= (10 ** (-16 / 20)) / rms
    mix = np.tanh(mix * 1.1) / 1.1
    out = mix.astype(np.float32)
    if len(_cache) > 600:
        _cache.clear()
    _cache[key] = out
    return out


# ---------------------------------------------------------------------- mixer & io
def _resample(x, ratio):
    """ratio > 1 -> higher pitch / shorter"""
    n = len(x)
    m = max(1, int(n / ratio))
    src = np.linspace(0, n - 1, m)
    if x.ndim == 1:
        return np.interp(src, np.arange(n), x).astype(np.float32)
    return np.stack([np.interp(src, np.arange(n), x[:, c]) for c in range(x.shape[1])], 1).astype(np.float32)


def _movavg(x, k):
    k = max(1, int(k))
    c = np.cumsum(np.concatenate([np.zeros(k // 2 + 1), x, np.zeros(k)]))
    return ((c[k:k + len(x)] - c[:len(x)]) / k).astype(np.float32)


def mix(duration, events, music_style=None, music_gain_db=-15.0, voice=None, seed=0, music_intensity=None):
    n = int(round(duration * SR))
    out = np.zeros((n, 2), np.float32)
    for i, ev in enumerate(events or []):
        try:
            x = sfx(ev['name'], seed=ev.get('seed', i % 8), **(ev.get('params') or {}))
        except ValueError:
            continue
        p = float(ev.get('pitch', 1.0) or 1.0)
        if abs(p - 1) > 0.01:
            x = _resample(x, p)
        g = 10 ** (float(ev.get('gain_db', 0.0)) / 20)
        pan = float(np.clip(ev.get('pan', 0.0), -1, 1))
        a = (pan + 1) * math.pi / 4
        s0 = int(float(ev['t']) * SR)
        if s0 >= n or s0 + len(x) <= 0:
            continue
        if s0 < 0:
            x = x[-s0:]
            s0 = 0
        x = x[:n - s0]
        out[s0:s0 + len(x), 0] += x[:, 0] * g * math.cos(a) * 1.414
        out[s0:s0 + len(x), 1] += x[:, 1] * g * math.sin(a) * 1.414
    vtrack = np.zeros(n, np.float32)
    for t0, clip in (voice or []):
        if clip is None:
            continue
        s0 = int(t0 * SR)
        if s0 >= n:
            continue
        c = np.asarray(clip, np.float32)[:n - s0]
        vtrack[s0:s0 + len(c)] += c
    if music_style:
        m = music(music_style, duration, seed=seed, intensity=music_intensity) * (10 ** (music_gain_db / 20))
        if len(m) != n:                       # rounding of duration*SR can differ by a sample
            m = np.pad(m, ((0, max(0, n - len(m))), (0, 0)))[:n]
        if np.any(vtrack):
            env = _movavg(np.abs(vtrack), int(SR * 0.05))
            duck = np.clip(env / 0.05, 0, 1)
            duck = _movavg(duck, int(SR * 0.4))      # smooth attack/release
            gain = 1 - 0.6 * np.clip(duck * 3, 0, 1)
            m = m * gain[:, None]
        out += m
    out += vtrack[:, None]
    peak = float(np.max(np.abs(out))) if n else 0
    if peak > 0.89:
        out = out * (0.89 / peak) * 1.15
        out = np.tanh(out) * 0.89 / np.tanh(1.15)
    return out.astype(np.float32)


def write_wav(path, audio):
    a = np.clip(np.asarray(audio, np.float32), -1, 1)
    if a.ndim == 1:
        a = np.stack([a, a], 1)
    pcm = (a * 32767).astype('<i2')
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def load_audio(path):
    from .ff import ffmpeg_path, run
    p = run([ffmpeg_path(), '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'])
    return np.frombuffer(p.stdout, np.float32).reshape(-1, 2).copy()
