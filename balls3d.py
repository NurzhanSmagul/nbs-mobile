# -*- coding: utf-8 -*-
"""3D Шарики: ролики «как игра» — шарики с лицами, режимы (яма, рука давит, падающие плитки, бомба, коробка).
Сцена считается в браузере (WebGL2: Edge или Chrome, как 3D PRO), кадры идут в FFmpeg, звук — balls3d_audio.
render(cfg, out_mp4)   — снять ролик;  preview(cfg) — окно просмотра (плей, перемотка, своя камера)."""
import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDIO = HERE / "ballstudio" / "studio.html"
NOWIN = 0x08000000 if sys.platform == "win32" else 0

MODES = [("pit", "Яма: кто перепрыгнет"), ("hand", "Рука давит"), ("tiles", "Падающие плитки"),
         ("bomb", "Горячая бомба"), ("box", "Таинственная коробка")]
LOOP_MODES = ("pit", "hand", "tiles")


class Unavailable(RuntimeError):
    pass


def _pw():
    try:
        import ai_gl
        return ai_gl._import_pw()
    except Exception as e:
        try:
            from playwright.sync_api import sync_playwright
            return sync_playwright
        except Exception:
            raise Unavailable("нужен пакет playwright (как для 3D PRO): %s" % str(e)[:160])


def _args(extra=()):
    a = ["--allow-file-access-from-files", "--ignore-gpu-blocklist", "--enable-gpu-rasterization",
         "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"]
    env = os.environ.get("NBS_BALLS_ARGS")
    a += env.split() if env else ["--use-angle=default"]
    return a + list(extra)


def _launch(pw, headless, extra=()):
    err = ""
    for ch in (os.environ.get("NBS_GL_CHANNEL") or None, "msedge", "chrome", None):
        try:
            kw = {"headless": headless, "args": _args(extra)}
            if ch:
                kw["channel"] = ch
            return pw.chromium.launch(**kw)
        except Exception as e:
            err = str(e).splitlines()[0][:200]
    raise Unavailable("не нашёл браузер Edge/Chrome (%s)" % err)


def url_for(cfg, w, h, preview=False):
    if not STUDIO.exists():
        raise Unavailable("нет файла студии %s (переустановите программу)" % STUDIO)
    b = base64.b64encode(json.dumps(cfg, ensure_ascii=False).encode("utf-8")).decode("ascii")
    return STUDIO.resolve().as_uri() + "?w=%d&h=%d%s#%s" % (w, h, "&preview=1" if preview else "", b)


def clean_cfg(cfg):
    """Проверка и значения по умолчанию (то же самое делает и сама студия)."""
    c = dict(cfg or {})
    c["mode"] = c.get("mode") if c.get("mode") in dict(MODES) else "pit"
    ch = [dict(x) for x in (c.get("chars") or []) if isinstance(x, dict)][:8]
    if len(ch) < 2:
        raise ValueError("нужно хотя бы 2 персонажа")
    c["chars"] = ch
    c["lang"] = c.get("lang") if c.get("lang") in ("en", "ru", "kk") else "en"
    c["seed"] = int(c.get("seed") or 7)
    if c["mode"] not in LOOP_MODES:
        c["loop"] = False
    return c


def render(cfg, out_mp4, w=1080, h=1920, fps=30, music="bouncy", log=print, progress=None, stop=None, ffmpeg="ffmpeg"):
    """Снимает ролик. progress(доля 0..1, текст). stop() -> True — прервать. Возвращает {"path", "dur", "frames"}."""
    cfg = clean_cfg(cfg)
    sp = _pw()
    out_mp4 = str(out_mp4)
    tmpdir = tempfile.mkdtemp(prefix="balls3d_")
    vid = os.path.join(tmpdir, "video.mp4")
    wav = os.path.join(tmpdir, "audio.wav")
    pw = sp().start()
    browser = None
    try:
        browser = _launch(pw, True)
        page = browser.new_page(viewport={"width": w, "height": h})
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(url_for(cfg, w, h))
        try:
            page.wait_for_function("window.ready === true", timeout=90000)
        except Exception:
            raise Unavailable("сцена не загрузилась%s" % ((": " + errs[0][:200]) if errs else " (WebGL2 недоступен?)"))
        dur = float(page.evaluate("window.DUR"))
        events = page.evaluate("window.EV")
        n = int(round(dur * fps))
        log("3D Шарики: %s, %d персонажей, %.1f с, %d кадров" % (cfg["mode"], len(cfg["chars"]), dur, n))
        cmd = [ffmpeg, "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", vid]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
        t0 = time.time()
        try:
            for i in range(n):
                if stop and stop():
                    raise RuntimeError("остановлено")
                d = page.evaluate("t => frame(t)", i / fps)
                ff.stdin.write(base64.b64decode(d.split(",", 1)[1]))
                if progress and (i % 15 == 0 or i == n - 1):
                    el = time.time() - t0
                    left = el / (i + 1) * (n - i - 1)
                    progress((i + 1) / n * 0.92, "кадр %d / %d, осталось ~%d с" % (i + 1, n, left))
        finally:
            try:
                ff.stdin.close()
            except Exception:
                pass
            ff.wait()
        if ff.returncode != 0 or not os.path.exists(vid):
            raise RuntimeError("FFmpeg не собрал видео: %s" % (ff.stderr.read().decode("utf-8", "ignore")[-300:] if ff.stderr else ""))
        if errs:
            log("3D Шарики: замечание сцены: %s" % errs[0][:200])
    finally:
        try:
            if browser:
                browser.close()
            pw.stop()
        except Exception:
            pass
    if progress:
        progress(0.94, "звук и музыка")
    import balls3d_audio
    balls3d_audio.make(events, dur, music, wav, ffmpeg=ffmpeg)
    if progress:
        progress(0.98, "склейка")
    r = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", vid, "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out_mp4],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError("FFmpeg не добавил звук: %s" % r.stderr.decode("utf-8", "ignore")[-300:])
    try:
        os.remove(vid); os.remove(wav); os.rmdir(tmpdir)
    except Exception:
        pass
    if progress:
        progress(1.0, "готово")
    return {"path": out_mp4, "dur": dur, "frames": n}


def check_video(path, ffmpeg="ffmpeg"):
    """Быстрая проверка готового файла: есть картинка и звук, длина > 3 с."""
    notes = []
    probe = ffmpeg.replace("ffmpeg", "ffprobe") if "ffmpeg" in os.path.basename(ffmpeg) else "ffprobe"
    try:
        r = subprocess.run([probe, "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN, timeout=60)
        d = json.loads(r.stdout.decode("utf-8", "ignore") or "{}")
        kinds = [s.get("codec_type") for s in d.get("streams", [])]
        if "video" not in kinds:
            notes.append("нет видеодорожки")
        if "audio" not in kinds:
            notes.append("нет звука")
        if float(d.get("format", {}).get("duration", 0)) < 3:
            notes.append("ролик слишком короткий")
    except Exception as e:
        notes.append("не удалось проверить файл: %s" % str(e)[:80])
    return notes


_PREVIEW = {"thread": None}


def preview(cfg, log=print):
    """Отдельное окно браузера: ролик играет сразу, можно перематывать и крутить камеру мышкой."""
    cfg = dict(clean_cfg(cfg), preview=True)
    sp = _pw()
    url = url_for(cfg, 540, 960, preview=True)

    def run():
        try:
            with sp() as pw:
                br = _launch(pw, False, ["--window-size=560,1040"])
                ctx = br.new_context(no_viewport=True)
                page = ctx.new_page()
                page.goto(url)
                page.wait_for_event("close", timeout=0)
                br.close()
        except Exception as e:
            log("3D Шарики: окно просмотра: %s" % str(e)[:200])
    th = threading.Thread(target=run, daemon=True)
    th.start()
    _PREVIEW["thread"] = th
    return th
