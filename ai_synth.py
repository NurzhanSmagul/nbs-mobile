# -*- coding: utf-8 -*-
"""Синтез звуков и музыки для «AI-сценариста» (numpy, без интернета).
sfx(name, pitch=1, dur=1) -> моно float32 44.1 кГц;  music(style, seconds, bpm=None, seed=1) -> моно float32."""
import math

import numpy as np

SR = 44100
SFX_NAMES = ("boom", "impact", "punch", "slap", "bonk", "whoosh", "swoosh", "rise", "pop", "ding", "coin", "jump", "fall",
             "magic", "laugh", "giggle", "scream", "ouch", "wow", "cheer", "drumroll", "splash", "beep", "alarm", "click",
             "typing", "glitch", "squeak", "tick", "success", "fail")
MUSIC_STYLES = ("trap", "phonk", "afro", "lofi", "epic", "happy", "funny", "horror", "tension", "chill")


def _t(n):
    return np.arange(n, dtype=np.float32) / SR


def _n(sec):
    return max(1, int(sec * SR))


def _env(n, a=0.005, d=None, curve=4.0):
    """Атака a сек, затем экспоненциальный спад до конца."""
    t = _t(n)
    e = np.minimum(1.0, t / max(a, 1e-4))
    L = n / SR
    return e * np.exp(-curve * np.clip(t - a, 0, None) / max(d or L, 1e-3))


def _fft(a, k):
    n = len(a) + len(k) - 1
    m = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(a, m) * np.fft.rfft(k, m), m)[:n].astype(np.float32)


def _lp(x, fc, taps=63):
    fc = min(fc, SR * 0.45) / SR
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * fc * n) * np.hamming(taps)
    h /= h.sum()
    return np.convolve(x, h.astype(np.float32), "same")


def _hp(x, fc, taps=63):
    return x - _lp(x, fc, taps)


def _bp(x, lo, hi):
    return _lp(_hp(x, lo), hi)


def _noise(n, seed=0):
    return np.random.RandomState(seed).uniform(-1, 1, n).astype(np.float32)


def _sweep(f0, f1, n, kind="sine", curve="exp"):
    t = _t(n)
    L = max(n / SR, 1e-4)
    if curve == "exp" and f0 > 0 and f1 > 0:
        f = f0 * (f1 / f0) ** (t / L)
    else:
        f = f0 + (f1 - f0) * t / L
    ph = 2 * np.pi * np.cumsum(f) / SR
    if kind == "square":
        return np.sign(np.sin(ph)).astype(np.float32) * 0.6
    if kind == "saw":
        return (2 * ((ph / (2 * np.pi)) % 1) - 1).astype(np.float32) * 0.6
    if kind == "tri":
        return (2 * np.abs(2 * ((ph / (2 * np.pi)) % 1) - 1) - 1).astype(np.float32)
    return np.sin(ph).astype(np.float32)


def _tone(f, sec, kind="sine"):
    return _sweep(f, f, _n(sec), kind, "lin")


# ---------------------------------------------------------------- голосоподобные звуки (формантный синтез)
VOWELS = {"a": (800, 1150, 2900), "o": (500, 900, 2600), "u": (350, 700, 2500), "e": (550, 1800, 2600),
          "i": (300, 2300, 3000), "ah": (750, 1250, 2700)}


def _voice(f0_curve, vowel="a", breath=0.08, seed=1):
    """Голос: пульсы связок с частотой f0_curve (массив Гц) через резонаторы гласной."""
    n = len(f0_curve)
    ph = np.cumsum(f0_curve) / SR
    src = ((ph % 1.0) < 0.12).astype(np.float32) - 0.12        # узкие импульсы ~ связки
    src += _noise(n, seed) * breath
    out = np.zeros(n, np.float32)
    kt = _t(int(0.03 * SR))
    for i, (f, g) in enumerate(zip(VOWELS.get(vowel, VOWELS["a"]), (1.0, 0.55, 0.25))):
        bw = 60 + 40 * i
        k = (np.exp(-np.pi * bw * kt) * np.sin(2 * np.pi * f * kt)).astype(np.float32)
        out += _fft(src, k)[:n] * g
    return out / (np.abs(out).max() + 1e-6)


def _syllables(n_syl, sec, f0, vowel, gap=0.35, jitter=0.0, fall=0.0, seed=2):
    n = _n(sec)
    t = _t(n)
    per = sec / n_syl
    env = np.zeros(n, np.float32)
    rnd = np.random.RandomState(seed)
    for k in range(n_syl):
        a = k * per
        on = (t >= a) & (t < a + per * (1 - gap))
        loc = np.clip((t - a) / max(per * (1 - gap), 1e-3), 0, 1)
        env += on * np.clip(np.sin(np.pi * loc), 0, 1) ** 0.6 * (1 - 0.15 * k / max(1, n_syl))
    f = f0 * (1 + jitter * np.sin(2 * np.pi * 5.5 * t)) * (1 - fall * t / sec)
    f = f * (1 + 0.04 * rnd.randn() * 0)
    return _voice(f.astype(np.float32), vowel, seed=seed) * env


# ---------------------------------------------------------------- эффекты
def sfx(name, pitch=1.0, dur=1.0, seed=1):
    p, d = float(pitch), max(0.2, float(dur))
    nm = str(name).lower()
    if nm in ("boom", "impact"):
        n = _n(1.6 * d)
        x = _sweep(70 * p, 32 * p, n) * _env(n, 0.002, 0.9 * d, 5)
        x += _lp(_noise(n, seed), 900) * _env(n, 0.001, 0.25 * d, 6) * 0.9
        if nm == "impact":
            x += _hp(_noise(n, seed + 3), 3000) * _env(n, 0.001, 0.06, 8) * 0.5
            x += _sweep(160 * p, 60 * p, n) * _env(n, 0.001, 0.3, 6) * 0.6
        return np.tanh(x * 1.6)
    if nm in ("punch", "slap", "bonk"):
        n = _n(0.35 * d)
        if nm == "slap":
            x = _bp(_noise(n, seed), 1200, 7000) * _env(n, 0.0005, 0.05, 6) * 1.3
            x += _sweep(400 * p, 150 * p, n) * _env(n, 0.001, 0.06, 6) * 0.4
        elif nm == "bonk":
            x = _sweep(700 * p, 420 * p, n, "tri") * _env(n, 0.001, 0.2, 5) + _sweep(1400 * p, 900 * p, n) * _env(n, 0.001, 0.08) * 0.3
        else:
            x = _sweep(180 * p, 55 * p, n) * _env(n, 0.001, 0.15, 5) + _lp(_noise(n, seed), 2500) * _env(n, 0.0005, 0.04, 6) * 0.8
        return np.tanh(x * 1.4)
    if nm in ("whoosh", "swoosh", "rise"):
        n = _n((0.7 if nm != "rise" else 2.5) * d)
        t = _t(n)
        L = n / SR
        nz = _noise(n, seed)
        lo, hi = _lp(nz, 600 * p), _lp(nz, 4000 * p)
        k = np.sin(np.pi * np.clip(t / L, 0, 1)) if nm != "rise" else (t / L) ** 2
        x = (lo * (1 - k) + hi * k) * (k if nm != "rise" else k) * 1.4
        if nm == "rise":
            x += _sweep(200 * p, 1600 * p, n, "saw") * (t / L) ** 3 * 0.25
        return x
    if nm == "pop":
        n = _n(0.09 * d)
        return _sweep(1100 * p, 280 * p, n) * _env(n, 0.001, 0.05, 5)
    if nm in ("ding", "success"):
        n = _n(1.6 * d)
        x = sum(_tone(f * p, n / SR) * g for f, g in ((1320, 1.0), (1320 * 2.76, 0.4), (1320 * 5.4, 0.15))) * _env(n, 0.002, 1.2, 4)
        if nm == "success":
            n2 = _n(0.12)
            a = _tone(988 * p, 0.12) * _env(n2, 0.002, 0.1)
            x = np.concatenate([a, a * 0, x[: _n(1.0)] * 0.9])
        return x * 0.7
    if nm == "coin":
        a = _tone(988 * p, 0.08, "square") * _env(_n(0.08), 0.001, 0.2, 1)
        b = _tone(1319 * p, 0.35, "square") * _env(_n(0.35), 0.001, 0.3, 4)
        return np.concatenate([a, b]) * 0.5
    if nm == "jump":
        n = _n(0.25 * d)
        return _sweep(260 * p, 820 * p, n, "square") * _env(n, 0.002, 0.25, 2) * 0.5
    if nm == "fall":
        n = _n(1.3 * d)
        t = _t(n)
        return _sweep(1500 * p, 180 * p, n) * (0.4 + 0.1 * np.sin(2 * np.pi * 7 * t)) * _env(n, 0.01, 1.3 * d, 1.5)
    if nm == "magic":
        notes = [1046, 1318, 1568, 2093, 2637, 3136]
        out = np.zeros(_n(1.5), np.float32)
        for i, f in enumerate(notes):
            s = int(i * 0.07 * SR)
            n = _n(0.7)
            seg = (_tone(f * p, 0.7) + _tone(f * 2.01 * p, 0.7) * 0.3) * _env(n, 0.002, 0.5, 4)
            out[s:s + n] += seg[: len(out) - s]
        return out * 0.35
    if nm in ("laugh", "giggle"):
        k = 5 if nm == "laugh" else 7
        return _syllables(k, (1.1 if nm == "laugh" else 0.9) * d, (210 if nm == "laugh" else 330) * p, "ah", 0.45, 0.03, 0.15, seed)
    if nm == "scream":
        n = _n(1.3 * d)
        t = _t(n)
        f = (420 + 180 * np.clip(t / 0.25, 0, 1)) * p * (1 + 0.05 * np.sin(2 * np.pi * 7 * t))
        return _voice(f.astype(np.float32), "a", 0.25, seed) * _env(n, 0.05, 1.3 * d, 1.2)
    if nm == "ouch":
        n = _n(0.55 * d)
        t = _t(n)
        f = (380 - 160 * t / (n / SR)) * p
        v = _voice(f.astype(np.float32), "a", 0.12, seed)
        u = _voice(f.astype(np.float32), "u", 0.12, seed)
        k = np.clip(t / (n / SR) * 1.6 - 0.4, 0, 1)
        return (v * (1 - k) + u * k) * np.sin(np.pi * np.clip(t / (n / SR), 0, 1)) ** 0.5
    if nm == "wow":
        n = _n(0.9 * d)
        t = _t(n)
        L = n / SR
        f = (180 + 140 * np.sin(np.pi * t / L)) * p
        k = np.clip(t / L, 0, 1)
        v = _voice(f.astype(np.float32), "u", 0.1, seed) * (1 - k) + _voice(f.astype(np.float32), "a", 0.1, seed) * k
        return v * np.sin(np.pi * k) ** 0.5
    if nm == "cheer":
        n = _n(2.2 * d)
        out = np.zeros(n, np.float32)
        rnd = np.random.RandomState(seed)
        for i in range(14):
            f0 = rnd.uniform(180, 420) * p
            s = int(rnd.uniform(0, 0.4) * SR)
            m = n - s
            tt = _t(m)
            f = f0 * (1 + 0.08 * np.sin(2 * np.pi * rnd.uniform(3, 7) * tt))
            out[s:] += _voice(f.astype(np.float32), rnd.choice(list("aoe")), 0.3, i) * 0.12 * _env(m, 0.15, m / SR, 1.5)
        out += _bp(_noise(n, seed), 800, 6000) * _env(n, 0.2, n / SR, 2) * 0.25
        return out
    if nm == "drumroll":
        n = _n(1.6 * d)
        out = np.zeros(n, np.float32)
        step = int(SR / 28)
        for i in range(0, n - step, step):
            m = min(step * 3, n - i)
            out[i:i + m] += _bp(_noise(m, i), 200, 3000) * _env(m, 0.001, 0.05, 6) * (0.4 + 0.6 * i / n)
        return out
    if nm == "splash":
        n = _n(1.0 * d)
        return _lp(_noise(n, seed), 3500) * _env(n, 0.005, 0.6, 3) * 0.9
    if nm in ("beep", "alarm", "tick", "click", "fail"):
        if nm == "beep":
            return _tone(1000 * p, 0.18 * d, "square") * _env(_n(0.18 * d), 0.002, 1, 0.5) * 0.4
        if nm == "alarm":
            n = _n(1.6 * d)
            t = _t(n)
            f = np.where((t * 3) % 1 < 0.5, 880, 660) * p
            return np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)).astype(np.float32) * 0.3
        if nm == "fail":
            a = _tone(392 * p, 0.25, "saw") * _env(_n(0.25), 0.005, 0.3, 1)
            b = _tone(330 * p, 0.25, "saw") * _env(_n(0.25), 0.005, 0.3, 1)
            c = _tone(262 * p, 0.6, "saw") * _env(_n(0.6), 0.005, 0.6, 2)
            return _lp(np.concatenate([a, b, c]), 2500) * 0.6
        n = _n(0.03)
        return _hp(_noise(n, seed), 2000) * _env(n, 0.0003, 0.01, 6) * (0.8 if nm == "click" else 0.5)
    if nm == "typing":
        n = _n(1.5 * d)
        out = np.zeros(n, np.float32)
        rnd = np.random.RandomState(seed)
        i = 0
        while i < n - 2000:
            m = 1200
            out[i:i + m] += _hp(_noise(m, i), 1500) * _env(m, 0.0003, 0.01, 6) * rnd.uniform(0.3, 0.7)
            i += int(rnd.uniform(0.06, 0.16) * SR)
        return out
    if nm == "glitch":
        n = _n(0.5 * d)
        rnd = np.random.RandomState(seed)
        out = np.zeros(n, np.float32)
        i = 0
        while i < n:
            m = int(rnd.uniform(0.01, 0.05) * SR)
            out[i:i + m] = _tone(rnd.uniform(200, 3000) * p, m / SR, "square")[: n - i] * 0.35
            i += m
        return out
    if nm == "squeak":
        n = _n(0.25 * d)
        return _sweep(1800 * p, 2600 * p, n) * np.sin(np.pi * np.clip(_t(n) / (n / SR), 0, 1)) * 0.4
    raise KeyError(name)


# ---------------------------------------------------------------- музыка
STYLE = {   # bpm, лад (0 = минор, 1 = мажор), прогрессия (ступени), инструменты
    "trap": (140, 0, [0, 5, 3, 4]), "phonk": (130, 0, [0, 0, 5, 4]), "afro": (108, 1, [0, 4, 5, 3]),
    "lofi": (80, 1, [1, 4, 0, 5]), "epic": (90, 0, [0, 5, 2, 6]), "happy": (122, 1, [0, 4, 5, 3]),
    "funny": (128, 1, [0, 3, 4, 0]), "horror": (70, 0, [0, 1, 0, 6]), "tension": (110, 0, [0, 0, 5, 6]),
    "chill": (92, 1, [0, 5, 3, 4]),
}
SCALE = {0: [0, 2, 3, 5, 7, 8, 10], 1: [0, 2, 4, 5, 7, 9, 11]}


def _mf(midi):
    return 440.0 * 2 ** ((midi - 69) / 12.0)


def _kick(long=False):
    n = _n(0.9 if long else 0.35)
    x = _sweep(150, 42, n) * _env(n, 0.001, 0.8 if long else 0.22, 4 if long else 5)
    return np.tanh(x * (2.2 if long else 1.6)) * 0.95


def _snare():
    n = _n(0.25)
    return _bp(_noise(n, 7), 900, 8000) * _env(n, 0.001, 0.12, 5) * 0.6 + _sweep(260, 180, n) * _env(n, 0.001, 0.05, 5) * 0.35


def _clap():
    n = _n(0.25)
    out = np.zeros(n, np.float32)
    for k in range(3):
        s = int(k * 0.012 * SR)
        m = n - s
        out[s:] += _bp(_noise(m, 9 + k), 1000, 6000) * _env(m, 0.0005, 0.06 if k < 2 else 0.15, 5) * 0.4
    return out


def _hat(open_=False):
    n = _n(0.25 if open_ else 0.05)
    return _hp(_noise(n, 11), 7000) * _env(n, 0.0005, 0.2 if open_ else 0.03, 4) * 0.35


def _pluck(f, sec, bright=3000):
    n = _n(sec)
    x = _tone(f, sec, "saw") + _tone(f * 2, sec) * 0.3
    return _lp(x, bright) * _env(n, 0.002, sec * 0.5, 5)


def _pad(fs, sec, cut=1800):
    n = _n(sec)
    x = np.zeros(n, np.float32)
    for f in fs:
        for det in (0.997, 1.0, 1.004):
            x += _tone(f * det, sec, "saw") * 0.12
    t = _t(n)
    env = np.minimum(1, t / 0.3) * np.minimum(1, (sec - t) / 0.3).clip(0, 1)
    return _lp(x, cut) * env


def _keys(fs, sec):
    n = _n(sec)
    t = _t(n)
    x = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) for f in fs).astype(np.float32) * 0.15
    return x * (1 + 0.15 * np.sin(2 * np.pi * 5 * t)) * _env(n, 0.01, sec, 2.5)


def _place(buf, x, at, gain=1.0):
    s = int(at * SR)
    if s >= len(buf) or s < 0:
        return
    m = min(len(x), len(buf) - s)
    buf[s:s + m] += x[:m] * gain


def music(style="happy", seconds=30.0, bpm=None, seed=1, root=None):
    st = str(style).lower().replace("synth:", "")
    if st not in STYLE:
        st = "happy"
    bpm0, mode, prog = STYLE[st]
    bpm = float(bpm or bpm0)
    rnd = np.random.RandomState(seed)
    root = 57 if root is None else int(root)           # A3
    if st in ("happy", "funny", "afro", "chill"):
        root = 60 if root == 57 else root               # C
    beat = 60.0 / bpm
    bar = beat * 4
    nb = int(math.ceil(seconds / bar)) + 1
    total = _n(nb * bar)
    out = np.zeros(total, np.float32)
    sc = SCALE[mode]
    K, S, C, H, HO = _kick(st in ("trap", "phonk")), _snare(), _clap(), _hat(), _hat(True)
    for b in range(nb):
        t0 = b * bar
        deg = prog[b % len(prog)]
        chord = [root + sc[(deg + i) % 7] + 12 * ((deg + i) // 7) for i in (0, 2, 4)]
        fs = [_mf(m) for m in chord]
        intro = b < 2 and st not in ("horror", "tension")
        fill = (b % 8 == 7)
        # гармония
        if st in ("epic", "horror", "tension", "chill", "lofi"):
            _place(out, _pad(fs if st != "horror" else [fs[0], fs[0] * 1.06], bar, 1200 if st != "chill" else 2200), t0, 0.7)
        if st in ("lofi", "chill"):
            _place(out, _keys(fs, bar * 0.95), t0, 0.8)
        if st in ("happy", "funny", "afro"):
            for k in range(8 if st != "afro" else 6):
                if st == "afro" and k in (1, 4):
                    continue
                _place(out, _pluck(fs[k % 3] * (2 if st == "funny" else 1), beat * 0.45, 3500), t0 + k * beat / 2, 0.45)
        if st in ("trap", "phonk"):
            _place(out, _pad(fs, bar, 900), t0, 0.35)
            for k in range(8):
                note = fs[(k * 2 + b) % 3] * 2
                _place(out, _tone(note, beat * 0.4) * _env(_n(beat * 0.4), 0.002, beat * 0.3, 4) * 0.25, t0 + k * beat / 2)
        if st == "epic":
            for k in (0, 1.5, 2, 3.5):
                _place(out, _pluck(fs[0] / 2, beat * 0.9, 900) * 1.3, t0 + k * beat, 0.6)
        if st == "tension":
            for k in range(8):
                _place(out, _pluck(fs[0] / 2 * (1 + (b % 4) * 0.06), beat * 0.4, 1500), t0 + k * beat / 2, 0.6)
        # бас
        if st in ("trap", "phonk"):
            _place(out, _tone(fs[0] / 2, bar * 0.48) * _env(_n(bar * 0.48), 0.005, bar * 0.5, 2) * 0.7, t0)
            _place(out, _tone(fs[0] / 2 * (1.5 if b % 2 else 1), bar * 0.45) * _env(_n(bar * 0.45), 0.005, bar * 0.45, 2) * 0.6, t0 + bar * 0.5)
        elif st not in ("horror",):
            for k in (0, 2):
                _place(out, _lp(_tone(fs[0] / 2, beat * 1.8, "saw"), 400) * _env(_n(beat * 1.8), 0.01, beat * 1.8, 2.5), t0 + k * beat, 0.6)
        # ударные
        if intro or st == "horror":
            if st == "horror" and b % 2 == 1:
                _place(out, sfx("boom", 0.8) * 0.4, t0 + beat * rnd.uniform(0, 3))
            continue
        if st in ("trap", "phonk"):
            for k in (0, 1.75, 2.5) if b % 2 == 0 else (0, 2.25, 3.25):
                _place(out, K, t0 + k * beat, 0.9)
            _place(out, C if st == "trap" else S, t0 + 2 * beat, 0.8)
            for k in range(16):
                roll = fill and k >= 12
                _place(out, H, t0 + k * beat / 4, 0.55 if k % 2 == 0 else 0.35)
                if roll:
                    _place(out, H, t0 + k * beat / 4 + beat / 8, 0.4)
            if st == "phonk":
                cow = (_tone(540, 0.25, "square") + _tone(800, 0.25, "square")) * _env(_n(0.25), 0.001, 0.15, 4) * 0.2
                for k in (0, 0.75, 1.5, 2.5, 3.25):
                    _place(out, _bp(cow, 400, 4000), t0 + k * beat, 0.8)
        elif st == "afro":
            for k in (0, 1.5, 2, 3.5):
                _place(out, K, t0 + k * beat, 0.8)
            for k in (1, 3):
                _place(out, C, t0 + k * beat + beat * 0.5 * (k == 3), 0.5)
            for k in range(16):
                _place(out, _hat() * (1.2 if k % 4 == 2 else 0.6), t0 + k * beat / 4, 0.6)
        elif st == "lofi":
            sw = beat * 0.08
            for k in (0, 2.5):
                _place(out, _lp(K, 2000), t0 + k * beat, 0.7)
            for k in (1, 3):
                _place(out, _lp(S, 3000), t0 + k * beat, 0.5)
            for k in range(8):
                _place(out, H, t0 + k * beat / 2 + (sw if k % 2 else 0), 0.3)
        elif st == "epic":
            for k in (0, 0.75, 1.5, 2, 2.75, 3.5):
                _place(out, _sweep(110, 60, _n(0.5)) * _env(_n(0.5), 0.001, 0.35, 4) * 0.9, t0 + k * beat)
            _place(out, S, t0 + 2 * beat, 0.6)
        else:
            for k in (0, 1, 2, 3) if st in ("happy", "funny", "tension") else (0, 2.5):
                _place(out, K, t0 + k * beat, 0.75)
            for k in (1, 3):
                _place(out, C if st != "tension" else S, t0 + k * beat, 0.5)
            for k in range(8):
                _place(out, H if k % 2 else HO * 0.5, t0 + k * beat / 2, 0.4)
        if fill:
            for k in range(4):
                _place(out, S, t0 + 3 * beat + k * beat / 4, 0.3 + 0.1 * k)
    if st in ("lofi", "chill"):
        out += _lp(_noise(len(out), 5), 5000) * 0.015
    out = out[: _n(seconds)]
    pk = np.abs(out).max() or 1.0
    return (np.tanh(out / pk * 1.3) * 0.8).astype(np.float32)


def write_wav(path, x, sr=SR):
    import wave
    x = np.clip(np.asarray(x, np.float32), -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32000).astype(np.int16).tobytes())
