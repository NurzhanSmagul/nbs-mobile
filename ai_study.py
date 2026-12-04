# -*- coding: utf-8 -*-
"""Полный разбор ролика для «AI-сценариста» (без интернета, только FFmpeg + numpy):
каждый кадр — склейки (сцены), движение, яркость; цвета каждой сцены; кадры для ИИ (2 в секунду + начало каждой
сцены) листами по 12; звук — громкость, удары, темп (BPM). Результат: словарь + картинки в папке."""
import json
import math
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

NO_WIN = 0x08000000 if sys.platform == "win32" else 0
HERE = Path(__file__).resolve().parent


def _run(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WIN, **kw)


def probe(path):
    r = _run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
              "-of", "json", str(path)])
    j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    out = {"dur": float(j.get("format", {}).get("duration") or 0), "audio": False}
    for s in j.get("streams", []):
        if s.get("codec_type") == "video" and "w" not in out:
            out["w"], out["h"] = int(s.get("width") or 0), int(s.get("height") or 0)
            try:
                a, b = s.get("r_frame_rate", "30/1").split("/")
                out["fps"] = float(a) / float(b or 1)
            except Exception:
                out["fps"] = 30.0
        if s.get("codec_type") == "audio":
            out["audio"] = True
    return out


def _font(sz):
    for f in ("Inter-Bold.otf", "DejaVuSans-Bold.ttf"):
        p = HERE / "fonts" / f
        if p.exists():
            try:
                return ImageFont.truetype(str(p), sz)
            except Exception:
                pass
    return ImageFont.load_default()


def scan_frames(path, info, max_seconds=900, log=print):
    """Каждый кадр (до 30 к/с) в маленьком размере: разница соседних кадров -> склейки, движение, яркость."""
    fps = min(30.0, info.get("fps") or 30.0)
    dur = min(info.get("dur") or 0, max_seconds)
    if dur > 180:
        fps = min(fps, 12.0)
    w = 64
    h = max(16, int(round(w * (info.get("h") or 9) / max(1, info.get("w") or 16) / 2)) * 2)
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-t", "%.2f" % dur, "-vf", "fps=%g,scale=%d:%d" % (fps, w, h),
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = _run(cmd)
    raw = np.frombuffer(r.stdout, np.uint8)
    n = len(raw) // (w * h * 3)
    if n < 2:
        return {"fps": fps, "n": n, "cuts": [], "motion": [], "bright": [], "small": None}
    fr = raw[: n * w * h * 3].reshape(n, h, w, 3).astype(np.float32)
    gray = fr.mean(3)
    d = np.abs(np.diff(gray, axis=0)).mean((1, 2)) / 255.0            # изменение между кадрами
    # гистограммы цвета для надёжной склейки (не путать с быстрым движением)
    q = (fr // 64).astype(np.int32)
    idx = q[..., 0] * 16 + q[..., 1] * 4 + q[..., 2]
    hist = np.stack([np.bincount(i.ravel(), minlength=64) for i in idx]).astype(np.float32)
    hist /= hist.sum(1, keepdims=True)
    hd = np.abs(np.diff(hist, axis=0)).sum(1) / 2
    score = 0.6 * hd + 0.4 * np.clip(d * 4, 0, 1)
    med = np.median(score)
    mad = np.median(np.abs(score - med)) + 1e-4
    thr = max(0.28, med + 8 * mad)
    cuts = []
    last = -1e9
    for i, sc in enumerate(score):
        t = (i + 1) / fps
        if sc > thr and t - last > 0.35:
            cuts.append(round(t, 2))
            last = t
    secs = int(math.ceil(n / fps))
    motion = [round(float(d[int(s * fps): int((s + 1) * fps)].mean()) if len(d[int(s * fps): int((s + 1) * fps)]) else 0.0, 4)
              for s in range(secs)]
    bright = [round(float(gray[int(s * fps): int((s + 1) * fps)].mean() / 255.0), 3) for s in range(secs)]
    return {"fps": fps, "n": int(n), "cuts": cuts, "motion": motion, "bright": bright, "small": fr, "w": w, "h": h}


def palette(frames, k=5):
    """Главные цвета (hex) набора маленьких кадров: простое k-средних."""
    px_ = frames.reshape(-1, 3)
    if len(px_) > 6000:
        px_ = px_[np.random.RandomState(1).choice(len(px_), 6000, replace=False)]
    cen = px_[np.linspace(0, len(px_) - 1, k).astype(int)].copy()
    for _ in range(8):
        dd = ((px_[:, None, :] - cen[None]) ** 2).sum(2)
        lab = dd.argmin(1)
        for j in range(k):
            m = lab == j
            if m.any():
                cen[j] = px_[m].mean(0)
    cnt = np.bincount(lab, minlength=k)
    order = np.argsort(-cnt)
    return ["#%02x%02x%02x" % tuple(int(v) for v in cen[j]) for j in order if cnt[j] > 0]


def audio_info(path, outdir, dur):
    """Громкость по 0,1 с, сильные удары, темп (BPM) и доли."""
    wav = Path(outdir) / "audio16k.wav"
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-t", "%.2f" % min(dur, 900), "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    if not wav.exists():
        return {}
    with wave.open(str(wav), "rb") as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    if len(a) < 16000:
        return {"wav": str(wav)}
    sr, hop, nfft = 16000, 512, 1024
    m = (len(a) - nfft) // hop
    win = np.hanning(nfft).astype(np.float32)
    idx = np.arange(nfft)[None, :] + hop * np.arange(m)[:, None]
    spec = np.abs(np.fft.rfft(a[idx] * win, axis=1))
    flux = np.maximum(0, np.diff(np.log1p(spec), axis=0)).sum(1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-6)
    hop_s = hop / sr
    # темп: автокорреляция огибающей ударов в диапазоне 60–180 BPM
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    lo, hi = int(60 / 180 / hop_s), int(60 / 60 / hop_s)
    bpm = None
    if hi < len(ac):
        lag = lo + int(np.argmax(ac[lo:hi]))
        bpm = round(60.0 / (lag * hop_s), 1)
        while bpm < 75:
            bpm *= 2
        while bpm > 170:
            bpm /= 2
    hits = []
    last = -1
    for i in np.argsort(-flux)[:400]:
        t = (i + 1) * hop_s
        if flux[i] > 3.0 and all(abs(t - h) > 0.25 for h in hits):
            hits.append(round(t, 2))
        if len(hits) >= 60:
            break
    hits.sort()
    rms = [round(float(np.sqrt((a[i:i + 1600] ** 2).mean())), 4) for i in range(0, len(a), 1600)]
    loud = float(np.percentile(rms, 90)) if rms else 0
    quiet = [round(i / 10.0, 1) for i, v in enumerate(rms) if v < loud * 0.08]
    silent = []
    for t in quiet:                       # паузы длиннее 0,4 с
        if silent and t - silent[-1][1] <= 0.11:
            silent[-1][1] = t
        else:
            silent.append([t, t])
    silent = [(a_, b_) for a_, b_ in silent if b_ - a_ >= 0.4]
    return {"wav": str(wav), "bpm": bpm, "hits": hits, "rms10": rms, "silences": silent[:40]}


def study(path, outdir, log=print, max_frames=160, per_sheet=12):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    info = probe(path)
    dur = info.get("dur") or 0
    log("Разбор: читаю каждый кадр (склейки, движение, цвета)…")
    sc = scan_frames(path, info)
    cuts = sc["cuts"]
    shots = []
    starts = [0.0] + cuts
    for i, t0 in enumerate(starts):
        t1 = starts[i + 1] if i + 1 < len(starts) else dur
        if t1 - t0 < 0.05:
            continue
        shots.append({"n": len(shots) + 1, "t0": round(t0, 2), "t1": round(t1, 2)})
    if sc.get("small") is not None:
        fps = sc["fps"]
        for s in shots:
            a, b = int(s["t0"] * fps), max(int(s["t0"] * fps) + 1, int(s["t1"] * fps))
            seg = sc["small"][a:b]
            if len(seg):
                s["colors"] = palette(seg[:: max(1, len(seg) // 8)])
                s["motion"] = round(float(np.abs(np.diff(seg.mean(3), axis=0)).mean() / 255.0) if len(seg) > 1 else 0.0, 4)
                s["bright"] = round(float(seg.mean() / 255.0), 3)
    # кадры для ИИ: начало каждой сцены + равномерно (до max_frames)
    want = [min(dur - 0.05, s["t0"] + min(0.25, (s["t1"] - s["t0"]) / 3)) for s in shots]
    if len(want) > max_frames * 0.6:
        k = len(want) / (max_frames * 0.6)
        want = [want[int(i * k)] for i in range(int(max_frames * 0.6))]
    room = max(0, max_frames - len(want))
    step = max(0.5, dur / max(1, room)) if room else dur + 1
    t = step / 2
    while t < dur and room > 0:
        if all(abs(t - w) > step * 0.35 for w in want):
            want.append(t)
            room -= 1
        t += step
    want = sorted(set(round(x, 2) for x in want if x >= 0))
    shot_start = {round(min(dur - 0.05, s["t0"] + min(0.25, (s["t1"] - s["t0"]) / 3)), 2): s["n"] for s in shots}
    log("Разбор: беру %d кадров для ИИ…" % len(want))
    fdir = out / "frames"
    fdir.mkdir(exist_ok=True)
    frames = []
    for i, tt in enumerate(want):
        fp = fdir / ("f%04d.jpg" % i)
        _run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % tt, "-i", str(path), "-frames:v", "1",
              "-vf", "scale='min(420,iw)':-2", "-q:v", "4", str(fp)])
        if fp.exists():
            frames.append({"t": tt, "path": str(fp), "shot": shot_start.get(tt)})
    # листы по 12 кадров с подписями
    sheets = []
    vertical = (info.get("h") or 1) >= (info.get("w") or 1)
    cols = 4 if vertical else 3
    tw = 260 if vertical else 340
    f1, f2 = _font(20), _font(16)
    for k in range(0, len(frames), per_sheet):
        part = frames[k:k + per_sheet]
        ims = [Image.open(f["path"]).convert("RGB") for f in part]
        th = int(tw * ims[0].height / ims[0].width)
        rows = (len(part) + cols - 1) // cols
        sh = Image.new("RGB", (cols * tw + (cols + 1) * 8, rows * (th + 32) + 8), (18, 18, 22))
        d = ImageDraw.Draw(sh)
        for j, (f, im) in enumerate(zip(part, ims)):
            x = 8 + (j % cols) * (tw + 8)
            y = 8 + (j // cols) * (th + 32)
            sh.paste(im.resize((tw, th), Image.LANCZOS), (x, y + 28))
            d.text((x, y + 4), "t=%.2f с" % f["t"], font=f1, fill=(240, 240, 240))
            if f["shot"]:
                d.text((x + tw - 4, y + 6), "СЦЕНА %d" % f["shot"], font=f2, fill=(255, 200, 60), anchor="ra")
                d.rectangle((x - 2, y + 26, x + tw + 1, y + 28 + th + 1), outline=(255, 200, 60), width=2)
        sp = out / ("sheet_%02d.jpg" % (k // per_sheet + 1))
        sh.save(sp, quality=86)
        sheets.append({"path": str(sp), "t0": part[0]["t"], "t1": part[-1]["t"]})
    au = audio_info(path, out, dur) if info.get("audio") else {}
    res = {"info": info, "dur": dur, "fps_scan": sc["fps"], "frames_scanned": sc["n"], "shots": shots,
           "motion_per_sec": sc["motion"], "bright_per_sec": sc["bright"], "frames": frames, "sheets": sheets,
           "audio": {k: v for k, v in au.items() if k != "rms10"}, "rms10": au.get("rms10")}
    try:
        (out / "study.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    log("Разбор: %d кадров изучено, %d сцен, %d листов для ИИ%s." % (sc["n"], len(shots), len(sheets),
        (", темп ~%s BPM" % au["bpm"]) if au.get("bpm") else ""))
    return res


def summary_text(st, segments=None):
    """Технические данные разбора текстом для ИИ."""
    info = st["info"]
    L = ["ТЕХНИЧЕСКИЙ РАЗБОР (программа изучила каждый кадр: %d кадров по %.0f к/с)" % (st["frames_scanned"], st["fps_scan"]),
         "Ролик: %.2f с, %sx%s, %.0f к/с." % (st["dur"], info.get("w"), info.get("h"), info.get("fps") or 0),
         "Сцен (по склейкам): %d. Средняя длина сцены %.2f с." % (len(st["shots"]), st["dur"] / max(1, len(st["shots"])))]
    for s in st["shots"][:200]:
        L.append("  Сцена %d: %.2f–%.2f с (%.2f с), движение %s, яркость %s, цвета %s" % (
            s["n"], s["t0"], s["t1"], s["t1"] - s["t0"], s.get("motion"), s.get("bright"), " ".join(s.get("colors", [])[:5])))
    mot = st.get("motion_per_sec") or []
    if mot:
        L.append("Движение по секундам (0 — статично, 0.05+ — очень динамично): " + " ".join("%.3f" % m for m in mot[:300]))
    au = st.get("audio") or {}
    if au.get("bpm"):
        L.append("Звук: темп ~%s BPM." % au["bpm"])
    if au.get("hits"):
        L.append("Сильные удары/акценты звука (с): " + ", ".join(str(h) for h in au["hits"][:60]))
    if au.get("silences"):
        L.append("Паузы в звуке (с): " + ", ".join("%.1f–%.1f" % tuple(x) for x in au["silences"][:30]))
    if segments:
        L.append("Речь по фразам (с): " + " ".join("[%.1f–%.1f] %s" % (a, b, t) for a, b, t in segments)[:8000])
    return "\n".join(L)


def compare_sheet(pairs, out_path, label_left="ОРИГИНАЛ", label_right="КОПИЯ"):
    """Лист сравнения: слева кадр оригинала, справа кадр копии в то же время."""
    if not pairs:
        return None
    tw = 300
    rows = []
    for t, a, b in pairs:
        ia, ib = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
        th = int(tw * ia.height / ia.width)
        rows.append((t, ia.resize((tw, th), Image.LANCZOS), ib.resize((tw, int(tw * ib.height / ib.width)), Image.LANCZOS)))
    th = max(max(r[1].height, r[2].height) for r in rows)
    per_row = 3 if th > tw else 2
    nrow = (len(rows) + per_row - 1) // per_row
    cw = 2 * tw + 24
    sheet = Image.new("RGB", (per_row * cw + 8, nrow * (th + 34) + 8), (18, 18, 22))
    d = ImageDraw.Draw(sheet)
    f = _font(17)
    for k, (t, ia, ib) in enumerate(rows):
        x = 8 + (k % per_row) * cw
        y = 8 + (k // per_row) * (th + 34)
        d.text((x, y + 4), "t=%.1f с  %s" % (t, label_left), font=f, fill=(150, 220, 150))
        d.text((x + tw + 8, y + 4), label_right, font=f, fill=(255, 200, 60))
        sheet.paste(ia, (x, y + 28))
        sheet.paste(ib, (x + tw + 8, y + 28))
    sheet.save(out_path, quality=86)
    return str(out_path)
