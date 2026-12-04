# -*- coding: utf-8 -*-
"""Инструменты озвучки для вкладки «Студия» (NBS PREMIUM v4.7).
Только stdlib + numpy; ffmpeg вызывается как внешняя команда.

analyze_voice(path)          -> dict: duration, rms_db, peak_db, segments [[a,b],...], wav
phrases(path)                -> просто список фраз [[a,b],...]
split_text_to_segments(...)  -> список текстов по числу фраз
convert_to_wav(src,dst,ffmpeg)
mix_voice_over(video_in, voice, out, ffmpeg)
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np

SR_ANALYSIS = 16000       # частота для анализа
HOP = 0.010               # огибающая 10 мс
TAG = "nbs_voice=1"       # метка «уже озвучено» (защита от двойного микса)


def _flags():
    if sys.platform.startswith("win"):
        return getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return 0


def _run(cmd, timeout=900):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_flags(), timeout=timeout)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")


# ------------------------------------------------------------------ конвертация
def convert_to_wav(src, dst, ffmpeg="ffmpeg"):
    """любой аудио/видео файл -> wav 44.1 кГц моно 16 бит. Возвращает dst."""
    if not os.path.isfile(src):
        raise IOError("Файл озвучки не найден: %s" % src)
    d = os.path.dirname(os.path.abspath(dst))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = dst + ".tmp.wav"
    rc, _, err = _run([ffmpeg, "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", tmp])
    if rc != 0 or not os.path.isfile(tmp):
        raise RuntimeError("ffmpeg не смог прочитать озвучку: %s" % err[-300:])
    os.replace(tmp, dst)
    return dst


def _decode(path, ffmpeg="ffmpeg", sr=SR_ANALYSIS):
    """-> float32 моно массив при частоте sr"""
    try:
        rc, out, err = _run([ffmpeg, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"])
        if rc == 0 and len(out) > 2:
            return np.frombuffer(out, dtype="<i2").astype(np.float32) / 32768.0, sr
        ferr = err
    except OSError as e:
        ferr = str(e)
    # запасной путь: чистый wav без ffmpeg
    try:
        w = wave.open(path, "rb")
        n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
        w.close()
        if sw == 2:
            a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        elif sw == 1:
            a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128.0
        else:
            raise ValueError("sampwidth %d" % sw)
        if ch > 1:
            a = a[:len(a) // ch * ch].reshape(-1, ch).mean(axis=1)
        return a, fr
    except Exception:
        raise RuntimeError("Не удалось прочитать озвучку (нужен ffmpeg): %s" % str(ferr)[-200:])


# ------------------------------------------------------------------ анализ
def _db(x):
    return 20.0 * np.log10(np.maximum(x, 1e-6))


def analyze_voice(path, ffmpeg="ffmpeg", min_pause=0.18, min_phrase=0.45):
    """Возвращает dict:
      duration, rms_db (по речи), peak_db, segments [[a,b],...] (секунды речи), wav (None).
    Пауза = тишина >= min_pause; слишком короткие фразы (< min_phrase) сливаются с соседом."""
    x, sr = _decode(path, ffmpeg)
    dur = len(x) / float(sr)
    res = {"path": path, "duration": round(dur, 3), "rms_db": -90.0, "peak_db": -90.0, "segments": [], "wav": None}
    if len(x) < sr * 0.2:
        return res
    peak = float(np.abs(x).max())
    res["peak_db"] = round(float(_db(peak)), 1)
    hop = int(sr * HOP)
    n = len(x) // hop
    fr = x[:n * hop].reshape(n, hop)
    rms_env = np.sqrt((fr ** 2).mean(axis=1))                  # RMS на 10 мс (для громкости)
    env = np.abs(fr).max(axis=1)                               # пик на 10 мс: щелчки и вдохи в паузе не прячутся (как silencedetect)
    e_db = _db(env)
    floor = float(np.percentile(e_db, 8))
    top = float(np.percentile(e_db, 92))
    if top - floor < 8:                                          # почти нет динамики: тишина или ровный шум
        if top > -50:
            res["segments"] = [[0.0, round(dur, 2)]]
        return res
    thr = floor + 0.50 * (top - floor)        # порог ПАУЗЫ: середина между шумом и речью (адаптивно)
    thr = max(thr, floor + 8.0)
    thr_lo = floor + 0.20 * (top - floor)     # мягкий порог для уточнения краёв слов
    active = e_db > thr
    # закрыть короткие провалы внутри слова (< min_pause) и убрать одиночные щелчки
    runs = []
    i = 0
    while i < n:
        if active[i]:
            j = i
            while j < n and active[j]:
                j += 1
            runs.append([i, j])
            i = j
        else:
            i += 1
    gap_min = int(round(min_pause / HOP))
    strong_min = int(round(0.40 / HOP))
    weak_thr = floor + 0.15 * (top - floor)   # короткая пауза (0.18-0.40 с) должна быть по-настоящему тихой
    merged = []
    for r in runs:
        if merged:
            g0, g1 = merged[-1][1], r[0]
            gl = g1 - g0
            join = gl < gap_min
            if not join and gl < strong_min:
                inner = e_db[g0 + 3:max(g0 + 4, g1 - 3)]
                join = float(np.median(inner)) > weak_thr
            if join:
                merged[-1][1] = r[1]
                continue
        merged.append(r)
    # края фраз: расширяем до мягкого порога (хвосты слов), но не дальше 0.15 с и не за середину паузы
    ext = int(0.15 / HOP)
    low = e_db > thr_lo
    refined = []
    for k, (a, b) in enumerate(merged):
        lim_a = (merged[k - 1][1] + a) // 2 if k else 0
        lim_b = (b + merged[k + 1][0]) // 2 if k + 1 < len(merged) else n
        while a > lim_a and a > b - 10 ** 6 and (a - 1) >= 0 and low[a - 1] and (merged[k][0] - a) < ext:
            a -= 1
        while b < lim_b and b < n and low[b] and (b - merged[k][1]) < ext:
            b += 1
        refined.append([a, b])
    merged = refined
    seg = [[a * HOP, b * HOP] for a, b in merged if (b - a) * HOP >= 0.08]
    # слияние слишком коротких фраз с ближайшим соседом
    changed = True
    while changed and len(seg) > 1:
        changed = False
        for i, (a, b) in enumerate(seg):
            if b - a < min_phrase:
                if i == 0:
                    j = 1
                elif i == len(seg) - 1:
                    j = i - 1
                else:
                    j = i - 1 if (a - seg[i - 1][1]) <= (seg[i + 1][0] - b) else i + 1
                lo, hi = min(i, j), max(i, j)
                seg[lo] = [seg[lo][0], seg[hi][1]]
                del seg[hi]
                changed = True
                break
    segs = [[round(max(0.0, a), 2), round(min(dur, b), 2)] for a, b in seg]
    res["segments"] = segs
    # громкость речи
    mask = np.repeat(rms_env > 10 ** (thr_lo / 20.0) * 0.5, hop)
    sp = x[:len(mask)][mask] if mask.any() else x
    res["rms_db"] = round(float(_db(float(np.sqrt((sp ** 2).mean())))), 1)
    return res


def phrases(path, ffmpeg="ffmpeg", **kw):
    return analyze_voice(path, ffmpeg, **kw)["segments"]


def fmt_time(t):
    t = max(0.0, float(t))
    return "%d:%04.1f" % (int(t // 60), t - 60 * int(t // 60))


# ------------------------------------------------------------------ текст -> фразы
_SENT = re.compile(r"(?<=[.!?…])\s+|\n+")


def _sentences(text):
    parts = [p.strip() for p in _SENT.split(text.strip()) if p.strip()]
    return parts


def _pieces(text):
    """мелкие куски текста: предложения -> запятые/тире -> слова"""
    out = []
    for s in _sentences(text):
        out.append(s)
    return out


def _split_longest(parts):
    """разрезает самый длинный кусок пополам (по запятой/точке с запятой/двоеточию/тире, иначе по середине слов)"""
    i = max(range(len(parts)), key=lambda k: len(parts[k]))
    s = parts[i]
    words = s.split()
    if len(words) < 2:
        return False
    cand = [m.end() for m in re.finditer(r"[,;:—–-]\s+", s)]
    half = len(s) / 2.0
    if cand:
        cut = min(cand, key=lambda c: abs(c - half))
        a, b = s[:cut].strip(), s[cut:].strip()
    else:
        k = len(words) // 2
        a, b = " ".join(words[:k]), " ".join(words[k:])
    if not a or not b:
        return False
    parts[i:i + 1] = [a, b]
    return True


def split_text_to_segments(text, segments):
    """Делит текст на len(segments) фраз.
    Если абзацев (разделённых пустой строкой) ровно столько, сколько фраз, берём абзацы как есть.
    Иначе режем по предложениям, распределяя пропорционально длительности фраз озвучки.
    Всегда возвращает список длиной len(segments) (при пустом тексте - пустые строки)."""
    n = len(segments or [])
    text = (text or "").strip()
    if n == 0:
        return []
    if not text:
        return [""] * n
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) == n:
        return [re.sub(r"\s*\n\s*", " ", p) for p in paras]
    lines = [p.strip() for p in text.split("\n") if p.strip()]
    if len(lines) == n:
        return lines
    parts = _pieces(text)
    while len(parts) < n:                     # предложений меньше, чем фраз: дробим самое длинное
        if not _split_longest(parts):
            break
    if len(parts) < n:                        # слов меньше фраз: остаток пустой
        return parts + [""] * (n - len(parts))
    durs = [max(0.2, b - a) for a, b in segments]
    tot_d = float(sum(durs))
    lens = [max(1, len(p)) for p in parts]
    tot_l = float(sum(lens))
    # жадное распределение: граница после куска, ближайшая к накопленной доле времени
    out = []
    idx = 0
    acc_l = 0.0
    acc_d = 0.0
    for k in range(n):
        acc_d += durs[k]
        target = acc_d / tot_d * tot_l
        left = n - k - 1                      # сколько фраз ещё надо заполнить
        grp = []
        while idx < len(parts):
            remaining = len(parts) - idx
            if grp and remaining <= left:     # оставить по куску на каждую следующую фразу
                break
            if not grp:
                grp.append(parts[idx])
                acc_l += lens[idx]
                idx += 1
                continue
            if k == n - 1:
                grp.append(parts[idx])
                acc_l += lens[idx]
                idx += 1
                continue
            # берём ещё кусок, если от этого накопленная длина ближе к цели
            if abs(acc_l + lens[idx] - target) < abs(acc_l - target):
                grp.append(parts[idx])
                acc_l += lens[idx]
                idx += 1
            else:
                break
        out.append(" ".join(grp))
    return out


# ------------------------------------------------------------------ микс озвучки в готовое видео
def _has_audio(video, ffmpeg):
    rc, _, err = _run([ffmpeg, "-hide_banner", "-i", video])
    return bool(re.search(r"Stream #\d+:\d+.*Audio:", err))


def _already_voiced(video, ffmpeg):
    rc, _, err = _run([ffmpeg, "-hide_banner", "-i", video])
    return TAG in err


def _vid_dur(video, ffmpeg):
    rc, _, err = _run([ffmpeg, "-hide_banner", "-i", video])
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def mix_voice_over(video_in, voice, out, ffmpeg="ffmpeg"):
    """Подмешивает готовую озвучку в видео: музыка/звуки видео приглушаются на речи (sidechain), голос чистый,
    итог нормализуется (~ -14 LUFS, пик <= -1.5 дБ), видео не перекодируется.
    Дубль-безопасно: если в видео уже есть метка nbs_voice, оно просто копируется (двойного голоса не будет);
    video_in и out могут совпадать."""
    if not os.path.isfile(video_in):
        raise IOError("Нет видео: %s" % video_in)
    if not os.path.isfile(voice):
        raise IOError("Нет озвучки: %s" % voice)
    same = os.path.abspath(video_in) == os.path.abspath(out)
    if _already_voiced(video_in, ffmpeg):
        if not same:
            shutil.copyfile(video_in, out)
        return out
    tmpdir = tempfile.mkdtemp(prefix="nbs_mix_")
    try:
        vdur = _vid_dur(video_in, ffmpeg)
        tmp_out = os.path.join(tmpdir, "mixed.mp4")
        norm = "loudnorm=I=-14:TP=-1.5:LRA=11"
        # голос: ровный уровень, слегка подтянуть; padded до длины видео
        vchain = "[1:a]aformat=sample_rates=44100:channel_layouts=stereo,highpass=f=70,acompressor=threshold=0.1:ratio=2.5:attack=8:release=120,apad[v0]"
        if _has_audio(video_in, ffmpeg):
            fc = (vchain + ";[v0]asplit=2[vm][vs];"
                  "[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.85[bed];"
                  "[bed][vs]sidechaincompress=threshold=0.02:ratio=9:attack=15:release=350:makeup=1[duck];"
                  "[duck][vm]amix=inputs=2:duration=first:normalize=0:weights=1 1.15[mx];"
                  "[mx]" + norm + ",alimiter=limit=0.89[aout]")
        else:
            fc = vchain + ";[v0]" + norm + ",alimiter=limit=0.89[aout]"
        cmd = [ffmpeg, "-y", "-v", "error", "-i", video_in, "-i", voice, "-filter_complex", fc,
               "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
               "-metadata", "comment=" + TAG]
        if vdur > 0:
            cmd += ["-t", "%.3f" % vdur]
        cmd += [tmp_out]
        rc, _, err = _run(cmd)
        if rc != 0 or not os.path.isfile(tmp_out):
            raise RuntimeError("Не удалось подмешать озвучку: %s" % err[-400:])
        os.replace(tmp_out, out) if same else shutil.move(tmp_out, out)
        return out
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    p = sys.argv[1] if len(sys.argv) > 1 else ""
    if p:
        r = analyze_voice(p)
        print(r["duration"], r["rms_db"], r["peak_db"], len(r["segments"]))
        for s in r["segments"]:
            print(s)
