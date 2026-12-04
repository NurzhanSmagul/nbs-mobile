# -*- coding: utf-8 -*-
"""3D Шарики: музыка + звуки + голоса по событиям ролика (рот на экране двигается по тем же слогам).
make(events, dur, style, out_wav) — style: edm | bouncy | funk | none."""
import os
import subprocess
import sys
import wave

import numpy as np

import balls3d_slib as S

_NOWIN = 0x08000000 if sys.platform == "win32" else 0


def _wav(path, x):
    x = np.asarray(x)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    d = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(S.SR); w.writeframes(d.tobytes())


def _smooth_gain(g):
    """Сглаживание усиления лимитера (как lfilter([0.02], [1, -0.98])), считаем по блокам — быстро и без scipy."""
    if S._sig is not None:
        return S.onepole(g, 0.02, -0.98)
    B = 64; n = len(g); m = (n + B - 1) // B
    gb = np.array([g[i * B:(i + 1) * B].mean() for i in range(m)])
    a = 0.98 ** B; out = np.empty(m); acc = gb[0] if m else 1.0
    for i in range(m):
        acc = a * acc + (1 - a) * gb[i]; out[i] = acc
    return np.repeat(out, B)[:n]


def make(events, dur, style, out_wav, ffmpeg="ffmpeg"):
    STYLE = style
    SR = S.SR
    DUR = float(dur); EV = list(events); N = int(SR * (DUR + 0.3))
    music = np.zeros((N, 2)); sfx = np.zeros((N, 2)); vox = np.zeros((N, 2))
    T_ = {e["name"]: e["t"] for e in reversed(EV)}          # первое время каждого события


    def add(bus, t, x, g=1.0, pan=0.0):
        i = int(round(t * SR)); x = np.asarray(x, float) * g
        if i >= N or len(x) == 0: return
        if i < 0: x = x[-i:]; i = 0
        x = x[:N - i]; a = (pan + 1) * np.pi / 4
        bus[i:i + len(x), 0] += x * np.cos(a) * 1.414; bus[i:i + len(x), 1] += x * np.sin(a) * 1.414
    def tt(d): return np.arange(max(1, int(SR * d))) / SR
    def saw(f, d, det=0.0):
        t = tt(d); ph = 2 * np.pi * np.cumsum(np.full(len(t), f) if np.isscalar(f) else f) / SR
        return S.sawtooth(ph + det)
    def env(d, a=0.005, dec=0.2, sus=0.0, rel=0.05):
        t = tt(d); e = np.minimum(1, t / a) * (sus + (1 - sus) * np.exp(-t / dec)); e *= np.clip((d - t) / rel, 0, 1); return e
    hz = S.hz

    # ---------------------------------------------------------------- инструменты
    def kick(): t = tt(0.32); f = 45 + 110 * np.exp(-t / 0.035); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12); return np.tanh(x * 2.2) * 0.9
    def k808(f, d): t = tt(d); fr = f * (1 + 1.5 * np.exp(-t / 0.03)); x = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / max(0.2, d * 0.6)); return np.tanh(x * 1.8) * 0.8
    def clap():
        x = np.zeros(int(SR * 0.25))
        for k, dl in enumerate([0, 0.009, 0.018]): i = int(dl * SR); n = S.bp(S.noise(int(SR * 0.2), 30 + k), 900, 5000) * np.exp(-tt(0.2) / (0.012 if k < 2 else 0.06)); x[i:i + len(n)] += n[:len(x) - i]
        return x * 0.8
    def hat(open_=False): d = 0.22 if open_ else 0.05; return S.hp(S.noise(int(SR * d), 7), 7000) * np.exp(-tt(d) / (0.07 if open_ else 0.012)) * 0.6
    def bass(f, d): x = saw(f, d) + 0.5 * saw(f * 0.5, d); return S.lp(x, 380) * env(d, 0.004, 0.18, 0.55, 0.03) * 0.9
    def pluck(f, d=0.22):
        x = saw(f, d) + saw(f * 1.006, d, 1.0) * 0.7; t = tt(d)
        y = S.lp(x, 4200) * np.exp(-t / 0.05) + S.lp(x, 1400) * np.exp(-t / 0.15) * 0.6
        return y * env(d, 0.002, 0.12, 0.0, 0.02) * 0.55
    def supersaw(fs, d, cut=2600):
        x = np.zeros(int(SR * d))
        for f in fs:
            for k, dt in enumerate((-0.012, -0.004, 0.0, 0.005, 0.011)): x += saw(f * (1 + dt), d, k * 0.7)[:len(x)]
        return S.lp(x / (5 * len(fs)), cut) * env(d, 0.02, 9, 1.0, 0.15)
    def riser(d): t = tt(d); k = t / d; return S.sweep_bp(S.noise(len(t), 3), 300, 9000, q=1.4) * k ** 2 * 0.8 + 0.25 * np.sin(2 * np.pi * np.cumsum(200 * (1 + 5 * k ** 2)) / SR) * k ** 2
    def beep(f, d): return np.sin(2 * np.pi * f * tt(d)) * env(d, 0.003, 9, 1, 0.02)
    PUMP = np.ones(N)

    def groove_edm(t0, t1, gain=1.0):
        B = 60 / 128.0; CH = [("A1", ["A3", "C4", "E4"]), ("F1", ["F3", "A3", "C4"]), ("C2", ["G3", "C4", "E4"]), ("G1", ["G3", "B3", "D4"])]
        ARP = [["A4", "C5", "E5", "A5", "E5", "C5", "E5", "C5"], ["F4", "A4", "C5", "F5", "C5", "A4", "C5", "A4"], ["G4", "C5", "E5", "G5", "E5", "C5", "E5", "G5"], ["G4", "B4", "D5", "G5", "D5", "B4", "D5", "B4"]]
        bar = 0; t = t0
        while t < t1 - 0.02:
            root, ch = CH[bar % 4]
            for k in range(4):
                tb = t + k * B
                if tb >= t1: break
                add(music, tb, kick(), 0.85 * gain); i = int(tb * SR); n = int(0.28 * SR); PUMP[i:i + n] = np.minimum(PUMP[i:i + n], 0.35 + 0.65 * (np.arange(n) / n) ** 0.6)
                add(music, tb + B / 2, hat(True), 0.26 * gain, 0.15); add(music, tb + B / 4, hat(), 0.1 * gain, -0.2); add(music, tb + 3 * B / 4, hat(), 0.1 * gain, -0.2)
                if k % 2: add(music, tb, clap(), 0.5 * gain)
                add(music, tb + B / 2, bass(hz(root) * 2, B / 2 * 0.95), 0.6 * gain)
            for j, nt in enumerate(ARP[bar % 4] * 2):
                tb = t + j * B / 4
                if tb < t1: add(music, tb, pluck(hz(nt)), 0.2 * gain, 0.3 if j % 2 else -0.3)
            add(music, t, supersaw([hz(x) for x in ch], min(4 * B, t1 - t)), 0.3 * gain)
            t += 4 * B; bar += 1

    def groove_bouncy(t0, t1, gain=1.0):
        B = 60 / 112.0; CH = [("C2", ["C5", "E5", "G5", "E5"]), ("A1", ["A4", "C5", "E5", "C5"]), ("F1", ["F4", "A4", "C5", "A4"]), ("G1", ["G4", "B4", "D5", "B4"])]
        MEL = [["E5", None, "G5", "E5", "D5", None, "C5", None], ["A5", None, "G5", "E5", "C5", None, "D5", None], ["F5", None, "E5", "C5", "A4", None, "C5", "D5"], ["D5", None, "B4", "G4", "B4", None, "D5", None]]
        bar = 0; t = t0
        while t < t1 - 0.02:
            root, arp = CH[bar % 4]
            for k in range(4):
                tb = t + k * B
                if tb >= t1: break
                add(music, tb, S.kick(0.8), 0.6 * gain)
                if k % 2: add(music, tb, S.snap(), 0.45 * gain)
                add(music, tb, S.shaker(k), 0.18 * gain, 0.3); add(music, tb + B / 2, S.shaker(k + 5), 0.12 * gain, 0.3)
                add(music, tb, S.bass_pizz(hz(root) * 2, B * 0.9), 0.55 * gain)
            for j in range(8):
                tb = t + j * B / 2
                if tb < t1: add(music, tb, S.marimba(hz(arp[j % 4]), 0.5), 0.22 * gain, -0.25 if j % 2 else 0.25)
                nt = MEL[bar % 4][j]
                if nt and tb < t1: add(music, tb, S.glock(hz(nt), 0.8), 0.13 * gain, 0.1)
            t += 4 * B; bar += 1

    def groove_funk(t0, t1, gain=1.0):
        B = 60 / 92.0; CH = [("E1", ["E3", "G3", "B3", "D4"]), ("C1", ["C3", "E3", "G3", "B3"]), ("A0", ["A2", "C3", "E3", "G3"]), ("B0", ["B2", "D3", "F#3", "A3"])]
        bar = 0; t = t0
        while t < t1 - 0.02:
            root, ch = CH[bar % 4]
            for k in range(4):
                tb = t + k * B
                if tb >= t1: break
                if k in (0, 2): add(music, tb, k808(hz(root) * 2, B * 1.6), 0.7 * gain)
                if k == 2 and bar % 2: add(music, tb + B * 0.75, k808(hz(root) * 2, B * 0.6), 0.5 * gain)
                if k in (1, 3): add(music, tb, clap(), 0.5 * gain)
                for h in range(4 if bar % 2 else 2):
                    add(music, tb + h * B / (4 if bar % 2 else 2), hat(), 0.13 * gain, 0.2)
            for j, f in enumerate(ch):
                add(music, t + j * 0.02, S.lp(saw(hz(f) * 2, 4 * B), 1500) * env(4 * B, 0.05, 9, 1, 0.3), 0.06 * gain, -0.2 + j * 0.13)
            t += 4 * B; bar += 1

    GROOVE = {"edm": groove_edm, "bouncy": groove_bouncy, "funk": groove_funk}.get(STYLE, groove_bouncy)
    def sadpad(t0, d):
        for f in ("A3", "C4", "E4"): add(music, t0, S.lp(saw(hz(f), d) + saw(hz(f) * 1.005, d, 1.3), 900) * env(d, 0.4, 9, 1, 0.8), 0.07)
        for k, nt in enumerate(["E5", "D5", "C5", "A4", "C5", "B4", "A4"]): add(music, t0 + 0.3 + k * 0.55, S.celesta(hz(nt), 1.2), 0.15)

    # ---------------------------------------------------------------- музыка по сюжету
    ST = T_.get("start", 0.0); END = T_.get("end", DUR - 2.5); WIN = T_.get("win", END - 2.5)
    SLOWS = [(e["t"], e["t"] + e.get("d", 0)) for e in EV if e["name"] == "slowmo"]
    if STYLE == "none":
        pass
    elif STYLE == "edm":
        GO = T_.get("drop", 3.0)
        add(music, 0.0, riser(GO), 0.4); add(music, 0.0, S.lp(supersaw([hz("A3"), hz("C4"), hz("E4")], GO), 900), 0.22)
        for k in range(int(GO / 0.25)): add(music, k * 0.25, S.lp(kick(), 300), 0.2 + k * 0.02)
        add(music, GO, S.crash(2.6), 0.45); GROOVE(GO, WIN - 0.05); add(music, WIN, S.crash(2.8), 0.5)
        for b, nt, d in [(0, "A4", 0.5), (0.5, "C5", 0.5), (1, "E5", 0.5), (1.5, "A5", 2.0)]: add(music, WIN + b * 0.47, supersaw([hz(nt), hz(nt) * 1.5], d * 0.47 + 0.3, 4000), 0.35)
        GROOVE(WIN + 1.9, DUR, 0.8)
    elif STYLE == "bouncy":
        GROOVE(0.0, DUR)
    elif STYLE == "funk":
        SAD = T_.get("sad", WIN + 2.5)
        add(music, 0.0, S.lp(riser(2.4), 3000), 0.25); GROOVE(0.0, SAD - 0.05); add(music, WIN, S.crash(2.4), 0.4)
        sadpad(SAD, END - SAD + 0.3); GROOVE(END, DUR, 0.75)

    # ---------------------------------------------------------------- звуки
    def whistle_down(d=1.2): t = tt(d); f = 1400 * (1 - 0.8 * t / d); return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / d) ** 0.5 * 0.5
    def clank(): return S.partials(420, 0.9, [(1, 1, 0.5), (2.7, 0.7, 0.35), (5.1, 0.5, 0.2), (7.3, 0.3, 0.12)], seed=4)
    def airhorn(d=1.0):
        x = sum(saw(f * (1 + 0.01 * np.sin(2 * np.pi * 5 * tt(d))), d) for f in (466, 587, 698)); return S.lp(x / 3, 3500) * env(d, 0.02, 9, 1, 0.1)
    def cheer(d=3.0):
        t = tt(d); x = S.bp(S.noise(len(t), 12), 500, 3500) * (0.6 + 0.4 * np.sin(2 * np.pi * 1.3 * t)) * np.minimum(1, t / 0.3) * np.exp(-t / 2.2)
        r = np.random.default_rng(3)
        for i in range(40): k = int(r.uniform(0, d - 0.3) * SR); w = S.bp(S.noise(int(0.25 * SR), i), r.uniform(800, 2000), 4000) * np.exp(-tt(0.25) / 0.08); x[k:k + len(w)] += w[:len(x) - k] * 0.5
        return x
    def rumble(d, seed=5): t = tt(d); return S.lp(S.noise(len(t), seed), 120) * (0.7 + 0.3 * np.sin(2 * np.pi * 9 * t)) * np.minimum(1, t / 0.08) * np.exp(-t / (d * 0.5)) * 2.5
    for e in EV:
        n, t = e["name"], e["t"]
        if n == "start": add(sfx, t, S.popper(), 0.25)
        elif n == "go": add(sfx, t, S.whoosh(0.5, True, 2), 0.3)
        elif n == "rumble": add(sfx, t, rumble(e.get("d", 0.9)), 0.55)
        elif n == "crack": add(sfx, t, S.snap(), 0.45); add(sfx, t, S.rock_thud(1), 0.35); add(sfx, t + 0.05, S.stone_click(2), 0.3, 0.3)
        elif n == "fall": add(sfx, t, whistle_down(1.3), 0.38, 0.2 if hash(e.get("who", "")) % 2 else -0.2); add(sfx, t + 0.15, S.stamp(), 0.25)
        elif n == "bump": add(sfx, t, S.boing(260), 0.35); add(sfx, t, kick(), 0.25)
        elif n == "coin": add(sfx, t, S.ding(1976, 0.5), 0.3); add(sfx, t + 0.08, S.ding(2637, 0.8), 0.3)
        elif n == "jump": add(sfx, t, S.whoosh(0.7, True, 4), 0.45)
        elif n == "plip": add(sfx, t, S.plip(2400), 0.35)
        elif n == "thunk": add(sfx, t, S.log_knock(150), 0.5); add(sfx, t, kick(), 0.3)
        elif n == "boing": add(sfx, t, S.boing(210), 0.45)
        elif n == "rockroll": add(sfx, t, rumble(e.get("d", 4.0), 9) * np.linspace(0.6, 1, int(SR * e.get("d", 4.0))), 0.4)
        elif n == "bigthud": add(sfx, t, kick(), 0.7); add(sfx, t, S.rock_thud(3), 0.6); add(sfx, t, S.lp(S.crash(2.0), 900), 0.4)
        elif n == "thud": add(sfx, t, S.kick(0.7), 0.45); add(sfx, t, S.squish_step(1), 0.25)
        elif n == "squish": add(sfx, t, S.squish_step(2), 0.55); add(sfx, t, S.boing(160), 0.3)
        elif n == "whoosh": add(sfx, t, S.whoosh(0.8, True, 6), 0.45)
        elif n == "clank": add(sfx, t, clank(), 0.45); add(sfx, t, S.log_knock(110), 0.4)
        elif n == "win": add(sfx, t, airhorn(0.9), 0.32); add(sfx, t + 0.15, cheer(3.0), 0.45); [add(sfx, t + k * 0.08, S.snap(), 0.2, (-1) ** k * 0.6) for k in range(8)]
        elif n == "end": add(sfx, t, S.ding(1568, 1.2), 0.25)
        elif n == "ding": add(sfx, t, S.ding(1568, 0.8), 0.3); add(sfx, t + 0.1, S.ding(2093, 0.9), 0.25)
        elif n == "tick": add(sfx, t, S.stone_click(1), 0.35); add(sfx, t, np.sin(2 * np.pi * 1760 * tt(0.05)) * np.exp(-tt(0.05) / 0.015), 0.15)
        elif n == "strike":
            add(sfx, t, kick(), 0.6); add(sfx, t, clank(), 0.35)
            for k in range(7): add(sfx, t + 0.02 + k * 0.035, S.stone_click(k + 3), 0.3, (-1) ** k * 0.5)
        elif n == "found": add(sfx, t, S.ding(1319, 0.6), 0.3); add(sfx, t + 0.12, S.ding(1760, 0.8), 0.3); add(sfx, t + 0.05, S.stamp(), 0.2)
        elif n == "achoo": x = S.bp(S.noise(int(0.45 * SR), 7), 900, 5000) * np.concatenate([np.linspace(0, 0.3, int(0.15 * SR)), np.exp(-tt(0.3) / 0.08)])[:int(0.45 * SR)]; add(sfx, t, x, 0.6)
        elif n == "poof": add(sfx, t, S.whoosh(0.5, False, 9), 0.35); add(sfx, t, S.lp(S.noise(int(0.4 * SR), 5), 1500) * np.exp(-tt(0.4) / 0.1), 0.35)
        elif n == "boo": add(sfx, t, kick(), 0.4); add(sfx, t, S.crash(1.0), 0.2)
        elif n == "whistle":
            d = 1.6; tw = tt(d); f = 600 + 1800 * (tw / d); add(sfx, t, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * tw / d) * 0.4, 0.3)

    # ---------------------------------------------------------------- голоса (рот на экране открывается по тем же слогам)
    PITCH = {"red": 0.8, "yellow": 1.3, "green": 1.45, "blue": 1.1, "orange": 1.15, "pink": 1.35, "rock": 0.55}
    def formant(x, p): return S.lp(S.bp(x, 500 * p, 1300 * p) + S.bp(x, 1500 * p, 3200 * p) * 0.6, 5000)
    def syl(f0, f1, d, p, vib=0.0, rough=0.0):
        t = tt(d); f = (f0 + (f1 - f0) * (t / d)) * p * (1 + vib * np.sin(2 * np.pi * 6.5 * t))
        if rough: f *= 1 + rough * np.sin(2 * np.pi * 31 * t)
        return formant(saw(f, d) * env(d, 0.012, 9, 1, min(0.06, d * 0.4)), p)
    for e in EV:
        if e["name"] != "vox": continue
        w, d, k, n = e["who"], e["dur"], e["kind"], e.get("n", 1); p = e.get("p") or PITCH.get(w, 1.0)
        if k == "aaa": x = syl(900, 300, d, p, 0.05)
        elif k == "gasp": x = syl(500, 900, d, p) * 0.8
        elif k == "yay": x = syl(420, 950, d, p, 0.02)
        elif k == "nooo": x = syl(700, 280, d, p, 0.06)
        elif k == "hup": x = syl(520, 760, d, p)
        elif k == "laugh":
            x = np.zeros(int(SR * d)); m = n * 2; sd = d / m
            for i in range(m): s_ = syl(700 - i * 15, 560, sd * 0.6, p, 0, 0.1); j = int(i * sd * SR); x[j:j + len(s_)] += s_[:len(x) - j]
        else:
            x = np.zeros(int(SR * d)); sd = d / n
            for i in range(n): a, b = [(600, 820), (820, 900), (900, 600), (700, 760)][i % 4]; s_ = syl(a, b, sd * 0.84, p, 0.02); j = int((i * sd + sd * 0.08) * SR); x[j:j + len(s_)] += s_[:len(x) - j]
        add(vox, e["t"], S.fade(x / (np.abs(x).max() + 1e-9), 0.003, 0.03), 0.5)

    # ---------------------------------------------------------------- сведение
    if STYLE == "edm": music *= PUMP[:, None] * 0.6 + 0.4
    def env_of(x, ms=60): e_ = np.abs(x).max(axis=1); k = int(SR * ms / 1000); return np.convolve(e_, np.ones(k) / k, mode="same")
    ev_ = np.clip(env_of(vox) * 6, 0, 1)
    mix = music * 0.85 * (1 - 0.35 * ev_[:, None]) + sfx + vox * 1.25
    fo = int(SR * 0.4); mix[-fo:] *= np.linspace(1, 0, fo)[:, None]
    mix /= np.abs(mix).max() + 1e-9
    _wav(out_wav + ".pre.wav", mix * 0.7)
    try:
        o = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", out_wav + ".pre.wav", "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, creationflags=_NOWIN).stderr
        I = float(o.split("Integrated loudness:")[1].split("I:")[1].split("LUFS")[0])
    except Exception:
        I = 20 * np.log10(np.sqrt(np.mean((mix * 0.7) ** 2)) + 1e-9) - 0.7
    try:
        os.remove(out_wav + ".pre.wav")
    except Exception:
        pass
    g = 10 ** ((-13.0 - I) / 20)
    y = mix * 0.7 * g
    lim = 10 ** (-1.2 / 20); a = np.abs(y).max(axis=1); la = int(SR * 0.004)
    need = np.minimum(1, lim / np.maximum(a, 1e-9))
    gmin = np.array([need[max(0, i - la):i + la + 1].min() for i in range(0, len(need), 64)]).repeat(64)[:len(need)]
    gs = _smooth_gain(gmin); gs = np.minimum(gs, gmin)
    y = y * gs[:, None]
    _wav(out_wav, np.clip(y, -1, 1))
    return out_wav
