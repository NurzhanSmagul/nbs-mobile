# -*- coding: utf-8 -*-
"""Привязка текста озвучки к файлу голоса без интернета: паузы в голосе + число слогов в каждой фразе.
Работает для казахского, русского и английского. Возвращает [(начало, конец, текст), ...] в секундах."""
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

NO_WIN = 0x08000000 if sys.platform == "win32" else 0
VOW = "аәеиоөуұүыіэюяё"


def syl(w):
    core = re.sub(r"[^0-9a-zа-яёәғқңөұүһі-]", "", w.lower())
    n = 0
    for part in core.split("-"):
        if not part:
            continue
        if re.fullmatch(r"[0-9]+", part):
            n += 2 * len(part)
        elif re.fullmatch(r"[a-z]+", part):
            n += max(1, len(re.findall(r"[aeiouy]+", part)))
        else:
            n += max(1, sum(ch in VOW for ch in part))
    return max(1, n)


def _wav(src, work):
    dst = Path(work) / "_align16k.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(dst)],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN)
    with wave.open(str(dst), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    return sr, x


def align(audio, phrases, work):
    """phrases — список строк по порядку. Пробуем несколько порогов тишины и берём самую согласованную разметку."""
    phrases = [p.strip() for p in phrases if p and p.strip()]
    if not phrases:
        return []
    sr, x = _wav(audio, work)
    runs = [r[1] for r in (_align_k(sr, x, phrases, k) for k in (22, 24, 26, 28, 30)) if r and r[0] < 1e5]
    if not runs:
        r = _align_k(sr, x, phrases, 28)
        return r[1] if r else []
    out, last = [], 0.0
    for i, p in enumerate(phrases):             # медиана границ по нескольким порогам — устойчивее одного
        a = float(np.median([r[i][0] for r in runs]))
        b = float(np.median([r[i][1] for r in runs]))
        a = max(a, last)
        b = max(b, a + 0.2)
        out.append((round(a, 2), round(b, 2), p))
        last = b
    return out


def _align_k(sr, x, phrases, K):
    hop = sr // 100                                   # 10 мс
    n = len(x) // hop
    if n < 10:
        return None
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    db = 20 * np.log10(e)
    thr = max(np.percentile(db, 95) - K, -60)        # порог тишины от громкости записи
    voiced = db > thr
    nz = np.where(voiced)[0]
    if not len(nz):
        return None
    t0, t1 = nz[0] / 100.0, (nz[-1] + 1) / 100.0
    gaps, i = [], nz[0]
    while i < nz[-1]:
        if not voiced[i]:
            j = i
            while j < n and not voiced[j]:
                j += 1
            if j - i >= 10:                           # пауза от 0,1 с
                gaps.append(((i + j) / 200.0, (j - i) / 100.0, i / 100.0, j / 100.0))
            i = j
        else:
            i += 1
    S = np.array([sum(syl(w) for w in p.split()) for p in phrases], float)
    ns = len(S)
    if len(gaps) > ns * 4:                            # оставляем самые длинные паузы
        gaps = sorted(sorted(gaps, key=lambda g: -g[1])[:ns * 4])
    G = [(t0, 0, t0, t0)] + gaps + [(t1, 0, t1, t1)]
    ng = len(G)
    out = []
    if ng - 1 >= ns:
        spk = (t1 - t0) - sum(g[1] for g in gaps)
        rate = spk / S.sum()
        INF = 1e18
        cost = np.full((ns + 1, ng), INF)
        back = np.zeros((ns + 1, ng), int)
        cost[0, 0] = 0
        for k in range(1, ns + 1):
            exp = S[k - 1] * rate
            for g in range(k, ng - (ns - k)):
                if (k == ns) != (g == ng - 1):
                    continue
                best, arg = INF, 0
                for gp in range(k - 1, g):
                    c0 = cost[k - 1, gp]
                    if c0 >= INF:
                        continue
                    dur = G[g][2] - G[gp][3]
                    c = c0 + float(np.log(max(dur, 0.05) / exp)) ** 2 * 4 - 0.8 * min(G[g][1], 0.5)
                    if c < best:
                        best, arg = c, gp
                cost[k, g], back[k, g] = best, arg
        if cost[ns, ng - 1] < INF:
            g, idx = ng - 1, []
            for k in range(ns, 0, -1):
                idx.append(g)
                g = back[k, g]
            idx.reverse()
            prev, err = 0, 0.0
            for k, p in enumerate(phrases):
                a, b = G[prev][3], G[idx[k]][2]
                prev = idx[k]
                err += float(np.log(max(b - a, 0.05) / (S[k] * rate))) ** 2
                out.append((round(a, 2), round(max(b, a + 0.2), 2), p))
            return err / ns, out
    # мало пауз: пропорционально слогам
    tot, acc = S.sum(), t0
    for p, s in zip(phrases, S):
        d = (t1 - t0) * s / tot
        out.append((round(acc, 2), round(acc + d, 2), p))
        acc += d
    return 1e6, out


VO_LINE = re.compile(r"^\s*\[?\s*(\d+(?:[.,]\d+)?)\s*(?:с|s)?\s*[–—-]\s*(\d+(?:[.,]\d+)?)\s*(?:с|s)?\s*\]?\s*"
                     r"([^:()\[\]]{1,40}?)\s*(?:\(([^)]{0,60})\))?\s*:\s*(.+?)\s*$")


def parse_script(text):
    """Строки «[0.0–3.2] Имя (эмоция): текст» -> [{"t0", "t1", "who", "emo", "text"}]."""
    m = re.search(r"```(?:voiceover|озвучка|vo)\s*\n(.*?)```", text, re.S | re.I)
    body = m.group(1) if m else text
    out = []
    for ln in body.splitlines():
        mm = VO_LINE.match(ln)
        if mm:
            a, b, who, emo, tx = mm.groups()
            tx = tx.strip().strip('"«»').strip()
            if tx:
                out.append({"t0": float(a.replace(",", ".")), "t1": float(b.replace(",", ".")), "who": who.strip(),
                            "emo": (emo or "").strip(), "text": tx})
    return out
