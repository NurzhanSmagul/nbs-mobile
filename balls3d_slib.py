# -*- coding: utf-8 -*-
"""3D Шарики: синтез инструментов и звуков (numpy; scipy — если установлен), 44.1 кГц, моно-массивы float64."""
import numpy as np
from functools import lru_cache
try:
    from scipy import signal as _sig
except Exception:          # scipy нет — фильтры через БПФ (звучит почти так же)
    _sig = None

SR = 44100
TAU = 2 * np.pi


def _fft_mag(x, mag):
    n = len(x)
    if n == 0:
        return np.asarray(x, float)
    N = 1 << int(np.ceil(np.log2(n + 4096)))
    f = np.fft.rfftfreq(N, 1.0 / SR)
    return np.fft.irfft(np.fft.rfft(x, N) * mag(f), N)[:n]


def _m_lp(fc, order):
    return lambda f: 1.0 / np.sqrt(1.0 + (f / fc) ** (2 * order))


def _m_hp(fc, order):
    return lambda f: 1.0 / np.sqrt(1.0 + (fc / np.maximum(f, 1e-6)) ** (2 * order))


def _m_bp(lo, hi, order):
    f0, B = lo * hi, max(1.0, hi - lo)
    return lambda f: 1.0 / np.sqrt(1.0 + ((f * f - f0) / (np.maximum(f, 1e-6) * B)) ** (2 * order))


def sawtooth(ph):
    if _sig is not None:
        return _sig.sawtooth(ph)
    return 2.0 * ((ph / TAU) % 1.0) - 1.0


def fftconvolve(a, b):
    if _sig is not None:
        return _sig.fftconvolve(a, b)
    n = len(a) + len(b) - 1
    N = 1 << int(np.ceil(np.log2(n)))
    return np.fft.irfft(np.fft.rfft(a, N) * np.fft.rfft(b, N), N)[:n]


def onepole(x, b0, a1):
    """y[n] = b0*x[n] - a1*y[n-1] (как lfilter([b0], [1, a1]))."""
    if _sig is not None:
        return _sig.lfilter([b0], [1, a1], x)
    y = np.empty(len(x)); acc = 0.0
    for i, v in enumerate(x):
        acc = b0 * v - a1 * acc
        y[i] = acc
    return y


def T(d):
    return np.arange(max(1, int(SR * d))) / SR


def rng(seed):
    return np.random.default_rng(seed)


def noise(n, seed=0):
    return rng(seed).standard_normal(n)


def norm(x, peak=1.0):
    m = np.max(np.abs(x)) if len(x) else 0
    return x * (peak / m) if m > 0 else x


def fade(x, a=0.002, r=0.01):
    x = x.copy(); na, nr = min(len(x), int(SR * a)), min(len(x), int(SR * r))
    if na > 0: x[:na] *= np.linspace(0, 1, na)
    if nr > 0: x[len(x) - nr:] *= np.linspace(1, 0, nr)
    return x


def bp(x, lo, hi, order=2):
    hi = min(hi, SR / 2 * 0.95); lo = max(10, min(lo, hi * 0.9))
    if _sig is None:
        return _fft_mag(x, _m_bp(lo, hi, order))
    return _sig.sosfilt(_sig.butter(order, [lo, hi], btype="band", fs=SR, output="sos"), x)


def lp(x, fc, order=2):
    fc = min(fc, SR / 2 * 0.95)
    if _sig is None:
        return _fft_mag(x, _m_lp(fc, order))
    return _sig.sosfilt(_sig.butter(order, fc, btype="low", fs=SR, output="sos"), x)


def hp(x, fc, order=2):
    fc = max(10, fc)
    if _sig is None:
        return _fft_mag(x, _m_hp(fc, order))
    return _sig.sosfilt(_sig.butter(order, fc, btype="high", fs=SR, output="sos"), x)


def sweep_bp(x, fc0, fc1, q=1.6, block=256, curve="exp"):
    """Полосовой фильтр с плавно меняющейся центральной частотой."""
    n = len(x)
    fcs = lambda k: fc0 * (fc1 / fc0) ** k if curve == "exp" else fc0 + (fc1 - fc0) * k
    if _sig is not None:
        out = np.zeros(n); zi = None
        for b in range(max(1, n // block + 1)):
            s, e = b * block, min(n, (b + 1) * block)
            if s >= n: break
            fc = fcs((s + e) / 2 / max(1, n)); lo, hi = fc / q, min(fc * q, SR * 0.45)
            sos = _sig.butter(2, [lo, hi], btype="band", fs=SR, output="sos")
            if zi is None: zi = np.zeros((sos.shape[0], 2))
            out[s:e], zi = _sig.sosfilt(sos, x[s:e], zi=zi)
        return out
    # без scipy: кратковременное БПФ с окнами Ханна
    F, H = 1024, 256
    w = np.hanning(F); pad = np.concatenate([np.zeros(F), x, np.zeros(F)]); out = np.zeros(len(pad)); wsum = np.zeros(len(pad))
    f = np.fft.rfftfreq(F, 1.0 / SR)
    for s in range(0, len(pad) - F, H):
        k = min(1.0, max(0.0, (s + F / 2 - F) / max(1, n))); fc = fcs(k); lo, hi = fc / q, min(fc * q, SR * 0.45)
        seg_ = np.fft.irfft(np.fft.rfft(pad[s:s + F] * w) * _m_bp(lo, hi, 2)(f), F) * w
        out[s:s + F] += seg_; wsum[s:s + F] += w * w
    return (out / np.maximum(wsum, 1e-3))[F:F + n]


def env_exp(n, a, dec):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / max(dec, 1e-4))


def midi(name):
    names = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    s = name.strip(); n = names[s[0]]; i = 1
    while i < len(s) and s[i] in "#b":
        n += 1 if s[i] == "#" else -1; i += 1
    return n + 12 * (int(s[i:]) + 1)


def hz(name):
    return 440.0 * 2 ** ((midi(name) - 69) / 12) if isinstance(name, str) else float(name)


def partials(f, dur, parts, attack=0.002, seed=0):
    """parts: [(ratio, amp, decay_per_sec)]"""
    t = T(dur); x = np.zeros_like(t); r = rng(seed)
    for ratio, amp, dec in parts:
        fr = f * ratio
        if fr >= SR * 0.45: continue
        x += amp * np.sin(TAU * fr * t + r.uniform(0, TAU)) * np.exp(-t * dec)
    return fade(x * np.minimum(1, t / attack), 0, 0.01)


# ------------------------------------------------------------------ инструменты
@lru_cache(maxsize=None)
def pizz(f, dur=0.55, bright=1.0):
    t = T(dur); x = np.zeros_like(t)
    for k in range(1, 16):
        fk = f * k * (1 + 0.0003 * k * k)
        if fk > 15000: break
        x += (1 / k ** 1.25) * np.sin(TAU * fk * t) * np.exp(-t * (5.0 + 2.1 * k / bright))
    att = bp(noise(len(t), 3), 1800, 5200) * np.exp(-t / 0.006) * 0.25
    body = bp(x, f * 0.8, 3500, 1) * 0.3
    return norm(fade(x + att + body, 0.0015, 0.02))


@lru_cache(maxsize=None)
def bass_pizz(f, dur=0.7):
    t = T(dur); x = np.zeros_like(t)
    for k in range(1, 9):
        x += (1 / k ** 1.7) * np.sin(TAU * f * k * t) * np.exp(-t * (3.6 + 1.4 * k))
    x += bp(noise(len(t), 5), 300, 1500) * np.exp(-t / 0.008) * 0.12
    return norm(fade(lp(x, 1800), 0.002, 0.03))


@lru_cache(maxsize=None)
def marimba(f, dur=0.9):
    x = partials(f, dur, [(1, 1, 5.5), (3.93, 0.32, 15), (9.2, 0.10, 34), (2.0, 0.05, 9)], attack=0.0025, seed=int(f))
    t = T(dur); x += lp(noise(len(t), 7), 3000) * np.exp(-t / 0.004) * 0.08
    return norm(x)


@lru_cache(maxsize=None)
def glock(f, dur=1.6):
    x = partials(f, dur, [(1, 1, 2.0), (2.756, 0.42, 3.8), (5.404, 0.22, 7), (8.933, 0.10, 11)], attack=0.001, seed=int(f) + 1)
    t = T(dur); x += hp(noise(len(t), 9), 4000) * np.exp(-t / 0.002) * 0.05
    return norm(x)


@lru_cache(maxsize=None)
def celesta(f, dur=1.3):
    return norm(partials(f, dur, [(1, 1, 2.8), (2, 0.22, 5), (3, 0.08, 8), (4.07, 0.05, 13)], attack=0.003, seed=int(f) + 2))


@lru_cache(maxsize=None)
def uke(f, dur=0.6):
    t = T(dur); x = np.zeros_like(t)
    for k in range(1, 12):
        x += (1 / k ** 1.05) * np.sin(TAU * f * k * t + k) * np.exp(-t * (4.5 + 2.6 * k))
    x += bp(noise(len(t), 11), 2000, 6000) * np.exp(-t / 0.004) * 0.15
    return norm(fade(bp(x, 180, 7000, 1), 0.001, 0.02))


def strum(freqs, dur=0.55, up=False, spread=0.011):
    n = int(SR * (dur + spread * len(freqs))); x = np.zeros(n)
    order = list(freqs)[::-1] if up else list(freqs)
    for i, f in enumerate(order):
        s = uke(f, dur); o = int(i * spread * SR); x[o:o + len(s)] += s * (0.85 + 0.15 * (i % 2))
    return norm(x)


@lru_cache(maxsize=None)
def clar(f, dur):
    t = T(dur); vib = 1 + 0.004 * np.sin(TAU * 5.2 * t) * np.minimum(1, t / 0.25)
    ph = TAU * np.cumsum(f * vib) / SR; x = np.zeros_like(t)
    for k, a in [(1, 1), (2, 0.05), (3, 0.45), (4, 0.03), (5, 0.25), (7, 0.12), (9, 0.06), (11, 0.03)]:
        x += a * np.sin(k * ph)
    x += lp(noise(len(t), 13), 2500) * 0.02
    e = np.minimum(1, t / 0.03) * np.minimum(1, (dur - t) / 0.07)
    return norm(lp(x * e, 3500))


@lru_cache(maxsize=None)
def brass_note(f, dur):
    t = T(dur); x = np.zeros_like(t)
    bright = 0.16 + 0.25 * np.exp(-t / 0.06)
    for det in (-0.003, 0.003):
        ph = TAU * f * (1 + det) * t
        for k in range(1, 14):
            if f * k > 12000: break
            x += (1 / k) * np.exp(-(k - 1) * bright * 1.0) * np.sin(k * ph)
    e = np.minimum(1, t / 0.025) * np.minimum(1, (dur - t) / 0.12) * (1 + 0.25 * np.exp(-t / 0.05))
    return norm(lp(x * e, 5000))


def chord(fn, freqs, *a):
    xs = [fn(hz(f), *a) for f in freqs]; n = max(len(s) for s in xs); x = np.zeros(n)
    for s in xs: x[:len(s)] += s
    return norm(x)


@lru_cache(maxsize=None)
def pad_note(f, dur):
    t = T(dur); x = np.zeros_like(t)
    for det in (-0.006, 0.0, 0.0065):
        ph = (f * (1 + det) * t) % 1.0
        x += 2 * ph - 1
    x = lp(x, 1300, 2)
    e = np.minimum(1, t / 0.35) * np.minimum(1, (dur - t) / 0.5)
    return norm(x * e)


@lru_cache(maxsize=None)
def kick(soft=1.0):
    t = T(0.35); f = 48 + 95 * np.exp(-t / 0.035); ph = TAU * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-t / 0.13) + lp(noise(len(t), 17), 2000) * np.exp(-t / 0.003) * 0.15 * soft
    return norm(fade(x, 0.0005, 0.02))


@lru_cache(maxsize=None)
def snap():
    t = T(0.12); x = bp(noise(len(t), 19), 1700, 5200) * np.exp(-t / 0.022) + np.sin(TAU * 2100 * t) * np.exp(-t / 0.01) * 0.2
    return norm(x)


@lru_cache(maxsize=None)
def shaker(seed=0):
    t = T(0.09); x = hp(noise(len(t), 21 + seed), 5500) * np.minimum(1, t / 0.008) * np.exp(-t / 0.035)
    return norm(x)


@lru_cache(maxsize=None)
def woodblock(f=900.0):
    return norm(partials(f, 0.18, [(1, 1, 30), (2.62, 0.35, 48), (4.1, 0.1, 70)], attack=0.0005, seed=5))


@lru_cache(maxsize=None)
def crash(dur=2.4):
    t = T(dur); r = rng(23); x = hp(noise(len(t), 23), 3000) * np.exp(-t / 0.65) * 0.8
    for _ in range(40):
        f = r.uniform(3000, 11000); x += 0.03 * np.sin(TAU * f * t + r.uniform(0, TAU)) * np.exp(-t * r.uniform(1.2, 3.5))
    return norm(fade(x * np.minimum(1, t / 0.001), 0, 0.05))


@lru_cache(maxsize=None)
def timp(f=98.0):
    t = T(1.0); ff = f * (1 + 0.06 * np.exp(-t / 0.05)); ph = TAU * np.cumsum(ff) / SR
    x = np.sin(ph) * np.exp(-t / 0.4) + 0.35 * np.sin(2.0 * ph * 1.5) * np.exp(-t / 0.25) + lp(noise(len(t), 29), 900) * np.exp(-t / 0.02) * 0.3
    return norm(x)


def riser(dur):
    t = T(dur); k = t / dur
    x = sweep_bp(noise(len(t), 31), 300, 7000, q=1.5) * k ** 2.2
    f = 220 * (1 + 4 * k ** 1.6); x += 0.18 * np.sin(TAU * np.cumsum(f) / SR) * k ** 2
    return norm(fade(x, 0.05, 0.005))


# ------------------------------------------------------------------ звуковые эффекты
def rain(dur, seed=1):
    t = T(dur); r = rng(seed); x = hp(noise(len(t), seed), 1200) * 0.12 + lp(noise(len(t), seed + 1), 500) * 0.08
    for _ in range(int(dur * 70)):
        i = r.integers(0, max(1, len(t) - 800)); f = r.uniform(2500, 7000); d = np.arange(600) / SR
        x[i:i + 600] += r.uniform(0.05, 0.25) * np.sin(TAU * f * d) * np.exp(-d / 0.0025)
    return norm(x)


def squish_step(seed=0):
    t = T(0.22); f = 95 * np.exp(-t / 0.08) + 50
    x = np.sin(TAU * np.cumsum(f) / SR) * np.exp(-t / 0.05)
    x += sweep_bp(noise(len(t), 40 + seed), 1800, 500, q=1.4) * np.exp(-t / 0.05) * 0.6
    return norm(fade(x, 0.001, 0.02))


def spray(dur=0.45, seed=2):
    t = T(dur); am = 0.5 + 0.5 * np.sin(TAU * 22 * t) ** 2
    return norm(fade(bp(noise(len(t), seed), 2000, 9000) * am * np.sin(np.pi * t / dur), 0.005, 0.03))


def chatter(dur=0.6, seed=3):
    x = np.zeros(int(SR * dur)); r = rng(seed); tt = 0.0
    while tt < dur - 0.05:
        c = woodblock(float(r.uniform(1800, 2600))) * r.uniform(0.5, 1.0) * (1 - tt / dur * 0.5)
        i = int(tt * SR); c = c[: len(x) - i]; x[i:i + len(c)] += c; tt += r.uniform(0.045, 0.065)
    return norm(x)


def ignite():
    t = T(0.9); x = sweep_bp(noise(len(t), 50), 250, 2600, q=2.0) * np.minimum(1, t / 0.04) * np.exp(-t / 0.28)
    x += np.sin(TAU * np.cumsum(70 + 60 * np.exp(-t / 0.05)) / SR) * np.exp(-t / 0.12) * 0.5
    return norm(fade(x, 0.002, 0.05))


def crackle(dur, rate=22, seed=4):
    n = int(SR * dur); x = lp(noise(n, seed), 700) * 0.06; r = rng(seed)
    for _ in range(int(dur * rate)):
        i = r.integers(0, max(1, n - 900)); lo = r.uniform(900, 3000)
        c = bp(noise(900, int(r.integers(1, 10 ** 6))), lo, lo * r.uniform(1.6, 3.0)) * np.exp(-np.arange(900) / SR / r.uniform(0.0015, 0.006))
        x[i:i + 900] += c * r.lognormal(-1.2, 0.6)
    e = np.minimum(1, np.arange(n) / (0.2 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.3 * SR))
    return norm(x * e)


def fsss(dur=0.9, seed=5):
    t = T(dur); return norm(fade(hp(noise(len(t), seed), 2500) * np.minimum(1, t / 0.02) * np.exp(-t / (dur * 0.35)), 0.002, 0.05))


def sizzle(dur=0.7, seed=6):
    return norm(fsss(dur, seed) * 0.6 + crackle(dur, 120, seed) * 0.7)


def gulp():
    t = T(0.22); f = 300 * np.exp(-t / 0.09) + 110
    x = np.sin(TAU * np.cumsum(f) / SR) * np.sin(np.pi * np.minimum(1, t / 0.2)) ** 0.7
    x = bp(x + 0.3 * np.sign(np.sin(TAU * np.cumsum(f) / SR)), 150, 1400)
    x += bp(noise(len(t), 60), 800, 3000) * np.exp(-t / 0.006) * 0.4
    return norm(fade(x, 0.002, 0.02))


def smoke(dur=1.4, seed=7):
    t = T(dur); return norm(fade(lp(noise(len(t), seed), 420) * np.sin(np.pi * t / dur) ** 1.5 + bp(noise(len(t), seed + 1), 400, 1500) * 0.15 * np.sin(np.pi * t / dur), 0.01, 0.05))


def cough(pitch=1.0, seed=8):
    def one(sd):
        t = T(0.24); f0 = 170 * pitch * (1 - 0.25 * t / 0.24)
        g = np.sign(np.sin(TAU * np.cumsum(f0) / SR)) * 0.4
        n = noise(len(t), sd)
        x = bp(n, 350, 1100) + 0.7 * bp(n, 1300, 2600) + 0.4 * bp(g, 200, 2500)
        return x * np.minimum(1, t / 0.006) * np.exp(-t / 0.07)
    a, b = one(seed), one(seed + 1); x = np.zeros(int(SR * 0.55))
    x[:len(a)] += a; o = int(0.24 * SR); x[o:o + len(b)] += b * 0.8
    return norm(fade(x, 0.001, 0.02))


def scrape(dur=0.8, seed=9):
    t = T(dur); g = np.abs(lp(noise(len(t), seed + 1), 30)); g = g / g.max()
    return norm(fade(bp(noise(len(t), seed), 700, 3800) * (0.3 + g) * np.sin(np.pi * t / dur) ** 0.5, 0.01, 0.05))


def wind(dur, seed=10):
    t = T(dur); n = noise(len(t), seed)
    x = sweep_bp(n, 450, 1100, q=1.25, curve="lin") * 0.8 + lp(n, 250) * 0.6
    whistle = 0.12 * np.sin(TAU * np.cumsum(820 + 140 * np.sin(TAU * 0.5 * t)) / SR) * (0.5 + 0.5 * np.sin(TAU * 0.7 * t))
    e = np.sin(np.pi * t / dur) ** 0.8
    return norm(fade((x + whistle) * e, 0.05, 0.1))


def stone_click(seed=0):
    r = rng(seed); f = r.uniform(1000, 1500)
    return partials(f, 0.12, [(1, 1, 60), (1.87, 0.6, 80), (3.1, 0.4, 110)], attack=0.0003, seed=seed)


def rock_thud(seed=0):
    t = T(0.35); f = 70 + 60 * np.exp(-t / 0.04)
    x = np.sin(TAU * np.cumsum(f) / SR) * np.exp(-t / 0.09)
    sc = stone_click(seed); x[:len(sc)] += sc * 0.5
    x += lp(noise(len(t), seed + 70), 2500) * np.exp(-t / 0.05) * 0.4
    return norm(fade(x, 0.0005, 0.03))


def creak_small(dur=0.4, seed=11):
    t = T(dur); f = 950 + 350 * np.sin(np.pi * t / dur) + 60 * noise(len(t), seed).cumsum() / np.sqrt(len(t))
    pulse = (np.sin(TAU * np.cumsum(f) / SR) > 0.6).astype(float)
    x = bp(pulse * (0.6 + 0.4 * np.sin(TAU * 31 * t)), 600, 4000)
    return norm(fade(x * np.sin(np.pi * t / dur), 0.005, 0.03))


def ding(f=1568.0, dur=1.4):
    return partials(f, dur, [(1, 1, 2.5), (2.0, 0.35, 4), (3.0, 0.18, 6), (4.2, 0.1, 9), (5.4, 0.06, 12)], attack=0.0008, seed=3)


def stamp():
    t = T(0.25); x = np.sin(TAU * np.cumsum(90 + 80 * np.exp(-t / 0.02)) / SR) * np.exp(-t / 0.06)
    x += bp(noise(len(t), 80), 1000, 4500) * np.exp(-t / 0.015) * 0.8
    return norm(x)


def whoosh(dur=0.7, up=True, seed=12):
    t = T(dur); x = sweep_bp(noise(len(t), seed), 300 if up else 3500, 3500 if up else 300, q=1.7) * np.sin(np.pi * t / dur) ** 1.4
    return norm(fade(x, 0.01, 0.03))


def plip(f=2000.0):
    t = T(0.16); ff = f * (0.55 + 0.45 * np.minimum(1, t / 0.012)) * (1 + 0.15 * np.minimum(1, t / 0.05))
    x = np.sin(TAU * np.cumsum(ff) / SR) * np.exp(-t / 0.035) + bp(noise(len(t), int(f)), 3000, 8000) * np.exp(-t / 0.002) * 0.2
    return norm(fade(x, 0.0005, 0.01))


def plop():
    t = T(0.3); ff = 450 * (1 + 1.2 * np.minimum(1, t / 0.03))
    x = np.sin(TAU * np.cumsum(ff) / SR) * np.exp(-t / 0.05) + bp(noise(len(t), 90), 700, 4000) * np.exp(-t / 0.04) * 0.5
    return norm(fade(x, 0.0005, 0.02))


def pfft():
    t = T(0.14); return norm(fade(bp(noise(len(t), 91), 900, 5500) * np.minimum(1, t / 0.004) * np.exp(-t / 0.035), 0.0005, 0.01))


def shovel(seed=0):
    a = scrape(0.22, 100 + seed); t = T(0.45); b = lp(noise(len(t), 120 + seed), 1500) * np.exp(-np.abs(t - 0.28) / 0.05) * 0.6
    x = np.zeros(len(t)); x[:len(a)] += a; x += b
    return norm(fade(x, 0.001, 0.03))


def trickle(dur=1.2, seed=13):
    n = int(SR * dur); x = bp(noise(n, seed), 900, 3500) * 0.08; r = rng(seed)
    for _ in range(int(dur * 18)):
        p = plip(float(r.uniform(1300, 3200))) * r.uniform(0.2, 0.6); i = r.integers(0, n - len(p)); x[i:i + len(p)] += p
    e = np.sin(np.pi * np.arange(n) / n) ** 0.6
    return norm(x * e)


def log_knock(f=200.0, seed=0):
    x = partials(f, 0.25, [(1, 1, 18), (2.3, 0.6, 26), (4.1, 0.25, 40), (6.4, 0.1, 60)], attack=0.0005, seed=seed)
    t = T(0.25); x += lp(noise(len(t), 130 + seed), 3000) * np.exp(-t / 0.004) * 0.3
    return norm(x)


def pour(dur=0.45, seed=14):
    t = T(dur); g = (rng(seed).random(len(t)) < 0.02).astype(float)
    return norm(fade(lp(g * noise(len(t), seed) + noise(len(t), seed + 1) * 0.15, 1400) * np.sin(np.pi * t / dur), 0.005, 0.03))


def rustle(dur=0.45, seed=15):
    t = T(dur); am = np.abs(lp(noise(len(t), seed + 1), 25)); am /= am.max()
    return norm(fade(hp(noise(len(t), seed), 2500) * am * np.sin(np.pi * t / dur), 0.005, 0.03))


def boing(f=210.0):
    t = T(0.6); ff = f * (1 + 0.55 * np.exp(-t / 0.1)) * (1 + 0.07 * np.sin(TAU * 14 * t) * np.exp(-t / 0.3))
    return norm(fade(np.sin(TAU * np.cumsum(ff) / SR) * np.exp(-t / 0.18), 0.001, 0.03))


def crickets(dur, seed=16):
    n = int(SR * dur); x = np.zeros(n); r = rng(seed); tt = 0.1
    while tt < dur - 0.2:
        for p in range(3):
            d = np.arange(int(0.018 * SR)) / SR; c = np.sin(TAU * 4600 * d) * np.sin(np.pi * d / d[-1])
            i = int((tt + p * 0.033) * SR); x[i:i + len(c)] += c[: max(0, n - i)]
        tt += r.uniform(0.55, 0.85)
    return norm(x)


def howl(dur=1.3, f0=520.0, seed=17):
    t = T(dur); k = t / dur
    f = f0 * np.where(k < 0.22, 0.72 + 0.28 * (k / 0.22) ** 0.6, 1.0 - 0.38 * np.clip((k - 0.62) / 0.38, 0, 1) ** 1.3)
    f = f * (1 + 0.012 * np.sin(TAU * 5.5 * t) * np.minimum(1, t / 0.3))
    ph = TAU * np.cumsum(f) / SR; x = np.zeros_like(t)
    for h, a in [(1, 1), (2, 0.35), (3, 0.12), (4, 0.05)]:
        x += a * np.sin(h * ph)
    x = bp(x, 250, 2200) + bp(noise(len(t), seed), 300, 1500) * 0.06
    e = np.minimum(1, t / 0.12) * np.minimum(1, (dur - t) / 0.35)
    return norm(x * e)


def sniff(seed=18):
    x = np.zeros(int(SR * 0.42))
    for i, o in enumerate([0.0, 0.13, 0.26]):
        t = T(0.08); s = sweep_bp(noise(len(t), seed + i), 1800, 4200, q=1.5) * np.sin(np.pi * t / 0.08)
        j = int(o * SR); x[j:j + len(s)] += s
    return norm(x)


def rope_creak(seed=19):
    t = T(0.3); f = 180 + 70 * np.sin(np.pi * t / 0.3) + 15 * np.sin(TAU * 23 * t)
    x = bp(np.sign(np.sin(TAU * np.cumsum(f) / SR)) * (0.5 + 0.5 * (np.sin(TAU * 41 * t) > 0)), 400, 2500)
    return norm(fade(x * np.sin(np.pi * t / 0.3), 0.005, 0.02))


def door_slam():
    t = T(0.6); x = np.sin(TAU * np.cumsum(55 + 50 * np.exp(-t / 0.03)) / SR) * np.exp(-t / 0.15)
    k = log_knock(160.0, 3); x[:len(k)] += k * 0.6
    r = rng(20)
    for _ in range(6):
        c = stone_click(int(r.integers(1, 999))) * 0.15; i = int(r.uniform(0.02, 0.18) * SR); x[i:i + len(c)] += c[: len(x) - i]
    return norm(fade(x, 0.0005, 0.05))


def bolt():
    x = np.zeros(int(SR * 0.35))
    for o, s in [(0.0, 1), (0.12, 2)]:
        c = partials(2100.0, 0.18, [(1, 1, 40), (1.57, 0.7, 55), (2.48, 0.5, 70), (3.38, 0.3, 90)], attack=0.0002, seed=s)
        i = int(o * SR); x[i:i + len(c)] += c
    return norm(x)


def whimper():
    t = T(0.45); f = 950 + 380 * np.sin(np.pi * t / 0.45) - 250 * (t / 0.45)
    f *= 1 + 0.02 * np.sin(TAU * 9 * t)
    x = np.sin(TAU * np.cumsum(f) / SR) + 0.3 * np.sin(2 * TAU * np.cumsum(f) / SR)
    return norm(fade(bp(x, 600, 4000) * np.sin(np.pi * t / 0.45), 0.005, 0.02))


def brush(seed=21):
    t = T(0.2); return norm(fade(sweep_bp(noise(len(t), seed), 1500, 5000, q=1.6) * np.sin(np.pi * t / 0.2), 0.002, 0.01))


def bat_squeak(n=2, seed=22):
    x = np.zeros(int(SR * (0.09 * n + 0.05))); r = rng(seed)
    for i in range(n):
        t = T(0.045); f = r.uniform(3800, 5200) * (1 + 0.25 * np.sin(np.pi * t / 0.045))
        s = np.sin(TAU * np.cumsum(f) / SR) * np.sin(np.pi * t / 0.045); j = int(i * 0.09 * SR); x[j:j + len(s)] += s
    return norm(x)


def popper():
    t = T(0.9); x = np.zeros(len(t))
    x[:int(0.05 * SR)] += bp(noise(int(0.05 * SR), 140), 800, 6000) * np.exp(-np.arange(int(0.05 * SR)) / SR / 0.008)
    x += np.sin(TAU * np.cumsum(120 + 90 * np.exp(-t / 0.02)) / SR) * np.exp(-t / 0.05) * 0.5
    x += hp(noise(len(t), 141), 4000) * np.exp(-t / 0.35) * (rng(5).random(len(t)) < 0.15) * 0.8
    return norm(fade(x, 0.0005, 0.05))


def toaster():
    t = T(0.5); sp = np.sin(TAU * np.cumsum(380 * (1 + 0.3 * np.sin(TAU * 32 * t) * np.exp(-t / 0.12))) / SR) * np.exp(-t / 0.14)
    d = ding(2093.0, 1.3); x = np.zeros(int(SR * 1.4)); x[:len(sp)] += sp * 0.6; o = int(0.12 * SR); x[o:o + len(d)] += d[: len(x) - o]
    return norm(x)


def room_tone(dur, seed=23):
    t = T(dur); return norm(lp(noise(len(t), seed), 140) + 0.15 * bp(noise(len(t), seed + 1), 200, 800))


# ------------------------------------------------------------------ реверберация
@lru_cache(maxsize=None)
def ir(seconds=1.4, seed=1, damp=4000.0, pre=0.012):
    n = int(SR * seconds); t = np.arange(n) / SR; out = []
    for ch in range(2):
        x = noise(n, seed + ch) * np.exp(-t * 6.9 / seconds)
        x = lp(x, damp) ; x[: int(pre * SR)] = 0
        r = rng(seed + 10 + ch)
        for _ in range(10):
            i = int(r.uniform(0.005, 0.06) * SR); x[i] += r.uniform(0.3, 0.8) * (1 if r.random() < 0.5 else -1)
        out.append(x / np.sqrt(np.sum(x ** 2)))
    return np.stack(out, 1)


def reverb(st, seconds=1.4, wet=0.15, seed=1, damp=4000.0):
    h = ir(seconds, seed, damp); n = len(st)
    w = np.stack([fftconvolve(st[:, c], h[:, c])[:n] for c in range(2)], 1)
    return st * (1 - wet) + w * wet * 2.2
