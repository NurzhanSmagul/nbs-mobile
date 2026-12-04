# -*- coding: utf-8 -*-
"""NBS PREMIUM v4.8: анализ видео-образца (файл, который пользователь скачал сам).
Берёт ТОЛЬКО ритм и динамику: где резки, как быстро идут планы, сколько движения, какая яркость и цвет, где паузы в речи.
Картинку, героев, текст и голос образца программа не копирует: ролик рисуется движком своими героями.
Зависимости: numpy + внешний ffmpeg."""
import os
import re
import subprocess

import numpy as np

SAMPLE_FPS = 8
SW, SH = 40, 72
MAX_SEC = 600


def _flags():
    return 0x08000000 if os.name == "nt" else 0


def _run(cmd, timeout=900):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, creationflags=_flags())


def probe(path, ffmpeg="ffmpeg"):
    """-> {"dur","w","h","audio"}"""
    r = _run([ffmpeg, "-hide_banner", "-i", path], 60)
    t = (r.stderr or b"").decode("utf-8", "ignore")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", t)
    dur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) if m else 0.0
    w = h = 0
    mv = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", t)
    if mv:
        w, h = int(mv.group(1)), int(mv.group(2))
    return {"dur": dur, "w": w, "h": h, "audio": "Audio:" in t, "video": "Video:" in t}


def _samples(path, ffmpeg, fps=SAMPLE_FPS, limit=MAX_SEC):
    """кадры 40x72 RGB с частотой fps -> массив (n, SH, SW, 3) uint8"""
    cmd = [ffmpeg, "-v", "error", "-t", str(limit), "-i", path, "-an", "-vf", "fps=%d,scale=%d:%d:flags=area" % (fps, SW, SH),
           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    r = _run(cmd, 1200)
    buf = r.stdout or b""
    n = len(buf) // (SW * SH * 3)
    if n < 2:
        return np.zeros((0, SH, SW, 3), np.uint8)
    return np.frombuffer(buf[:n * SW * SH * 3], np.uint8).reshape(n, SH, SW, 3)


def _scene_cuts(path, ffmpeg, thr=0.28, limit=MAX_SEC):
    cmd = [ffmpeg, "-hide_banner", "-t", str(limit), "-i", path, "-an", "-vf", "scale=160:-2,select='gt(scene,%.2f)',showinfo" % thr, "-f", "null", "-"]
    r = _run(cmd, 1200)
    t = (r.stderr or b"").decode("utf-8", "ignore")
    return sorted(set(round(float(x), 3) for x in re.findall(r"pts_time:([0-9.]+)", t)))


def _spike_cuts(arr, fps=SAMPLE_FPS):
    """запасной поиск резок по скачку разницы соседних кадров"""
    if len(arr) < 3:
        return []
    d = np.abs(arr[1:].astype(np.int16) - arr[:-1].astype(np.int16)).mean(axis=(1, 2, 3))
    med = float(np.median(d)) + 1e-6
    out = []
    for i, v in enumerate(d):
        if v > max(22.0, 4.0 * med) and (not out or (i + 1) / float(fps) - out[-1] > 0.4):
            out.append(round((i + 1) / float(fps), 3))
    return out


def _energy(m):
    return "high" if m >= 9.0 else ("mid" if m >= 3.5 else "calm")


def analyze(path, ffmpeg="ffmpeg", min_shot=0.7, max_shot=4.0, log=print):
    """-> {"dur","w","h","vertical","shots":[{"a","b","d","motion","energy","bright","rgb","cut"}],"cuts","avg_shot","phrases","has_audio"}"""
    info = probe(path, ffmpeg)
    if not info["video"] or info["dur"] <= 0.5:
        raise ValueError("В файле нет видео или оно слишком короткое.")
    dur = min(info["dur"], float(MAX_SEC))
    log("Образец: %.1f с, %dx%d" % (info["dur"], info["w"], info["h"]))
    arr = _samples(path, ffmpeg)
    if len(arr) < 3:
        raise ValueError("Не удалось прочитать кадры образца (проверьте, что ffmpeg установлен и файл целый).")
    n = len(arr)
    dur = min(dur, n / float(SAMPLE_FPS))
    cuts = _scene_cuts(path, ffmpeg)
    if not cuts:
        cuts = _spike_cuts(arr)
    cuts = [c for c in cuts if 0.3 < c < dur - 0.3]
    # границы планов: склеиваем слишком короткие, режем слишком длинные
    b = [0.0] + cuts + [dur]
    merged = [b[0]]
    for x in b[1:-1]:
        if x - merged[-1] >= min_shot:
            merged.append(x)
    if dur - merged[-1] < min_shot and len(merged) > 1:
        merged.pop()
    merged.append(dur)
    bounds = [merged[0]]
    cutset = set(round(c, 2) for c in cuts)
    for x in merged[1:]:
        a = bounds[-1]
        k = int((x - a) // max_shot)
        if x - a > max_shot * 1.5 and k >= 1:
            parts = int(round((x - a) / (max_shot * 0.8)))
            for j in range(1, parts):
                bounds.append(round(a + (x - a) * j / float(parts), 3))
        bounds.append(x)
    diffs = np.abs(arr[1:].astype(np.int16) - arr[:-1].astype(np.int16)).mean(axis=(1, 2, 3))
    shots = []
    for i in range(len(bounds) - 1):
        a, bb = bounds[i], bounds[i + 1]
        i0, i1 = int(a * SAMPLE_FPS), max(int(a * SAMPLE_FPS) + 1, int(bb * SAMPLE_FPS))
        seg = arr[i0:min(i1, n)]
        if len(seg) == 0:
            seg = arr[min(i0, n - 1):min(i0, n - 1) + 1]
        dd = diffs[i0:max(i0, min(i1 - 1, len(diffs)))]
        # внутри плана резку не считаем движением: берём медиану, а не среднее
        motion = float(np.median(dd)) if len(dd) else 0.0
        mean_rgb = seg.reshape(-1, 3).mean(axis=0)
        bright = float(mean_rgb.mean()) / 255.0
        top = seg[:, :SH // 3].reshape(-1, 3).mean(axis=0)
        bot = seg[:, 2 * SH // 3:].reshape(-1, 3).mean(axis=0)
        shots.append({"a": round(a, 3), "b": round(bb, 3), "d": round(bb - a, 3), "motion": round(motion, 2), "energy": _energy(motion),
                      "bright": round(bright, 3), "rgb": [int(x) for x in mean_rgb], "cut": round(a, 2) in cutset or i == 0,
                      "top": "#%02x%02x%02x" % tuple(int(x) for x in top), "bot": "#%02x%02x%02x" % tuple(int(x) for x in bot)})
    res = {"dur": round(dur, 3), "w": info["w"], "h": info["h"], "vertical": info["h"] > info["w"], "shots": shots, "cuts": len(shots) - 1,
           "avg_shot": round(dur / max(1, len(shots)), 2), "has_audio": info["audio"], "phrases": []}
    if info["audio"]:
        try:
            import voice_tools as VT
            import tempfile
            tmp = os.path.join(tempfile.gettempdir(), "nbs_ref_audio.wav")
            VT.convert_to_wav(path, tmp, ffmpeg)
            res["phrases"] = [list(p) for p in VT.phrases(tmp, ffmpeg)]
            try:
                os.remove(tmp)
            except Exception:
                pass
        except Exception as ex:  # анализ речи необязателен
            log("Речь в образце не разобрана: %s" % ex)
    log("Планов: %d, средняя длина %.2f с, фраз в речи: %d" % (len(shots), res["avg_shot"], len(res["phrases"])))
    return res


def summary(a):
    sh = a["shots"]
    cnt = dict((k, sum(1 for s in sh if s["energy"] == k)) for k in ("calm", "mid", "high"))
    return ("Длина %.1f с, %s. Планов: %d, средний план %.1f с. Движение: спокойных %d, средних %d, резких %d. Фраз в речи: %d." %
            (a["dur"], "вертикальное" if a["vertical"] else "горизонтальное", len(sh), a["avg_shot"], cnt["calm"], cnt["mid"], cnt["high"], len(a["phrases"])))


def grade_for(shot):
    """настроение плана -> имя грейда cartoon_fx"""
    r, g, b = shot["rgb"]
    br = shot["bright"]
    if br < 0.28:
        return "night"
    if r > b + 25 and r > g + 5:
        return "warm" if br > 0.45 else "golden"
    if b > r + 20:
        return "cold_blue"
    if br > 0.75 and abs(r - g) < 12 and abs(g - b) < 12:
        return "gray"
    return "day"


def groups(a, target=(2.5, 5.5)):
    """группы планов для сцен: [(t0,t1,[индексы планов]), ...] - сцена 2.5-5.5 с, чтобы у каждой было несколько резок внутри"""
    out, cur, t0 = [], [], 0.0
    for i, s in enumerate(a["shots"]):
        if not cur:
            t0 = s["a"]
        cur.append(i)
        if s["b"] - t0 >= target[0]:
            out.append([t0, s["b"], cur])
            cur = []
    if cur:
        if out and a["shots"][cur[-1]]["b"] - t0 < 1.2:
            out[-1][1] = a["shots"][cur[-1]]["b"]
            out[-1][2] += cur
        else:
            out.append([t0, a["shots"][cur[-1]]["b"], cur])
    return out


def pal_for(shot):
    """цвет плана образца -> палитра фона cartoon_world (day / golden / warm / night)"""
    g = grade_for(shot)
    return {"night": "night", "golden": "golden", "warm": "warm", "cold_blue": "day", "gray": "day", "day": "day"}.get(g, "day")


def infographic_bg_for(shot):
    r, g, b = shot["rgb"]
    if shot["bright"] < 0.30:
        return "infographic_dark_red" if r > b + 30 else "infographic_navy"
    if r > b + 25:
        return "infographic_warm"
    return "infographic_navy"
