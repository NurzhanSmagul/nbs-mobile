# -*- coding: utf-8 -*-
"""NBS PREMIUM Mobile: сервер телефонной версии. Те же движки, что в программе для ПК (папка выше),
телефон открывает сайт (PWA), видео снимает сервер.

Запуск:  python mobile/server.py            (порт 8080 или переменная PORT)
Переменные окружения:
  NBS_DATA       папка для роликов пользователей (по умолчанию ./mobile_data)
  NBS_CODES      коды доступа через запятую; если пусто — вход свободный
  NBS_KEEP_DAYS  сколько дней хранить ролики (по умолчанию 3)
  NBS_WORKERS    сколько роликов снимать одновременно (по умолчанию 1)
Ключи API (Google AI Studio, ElevenLabs) приходят с телефона вместе с заданием и на диск не пишутся."""
import base64
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))


# ------------------------------------------------------------------ ресурсы контейнера
# На хостинге os.cpu_count() показывает ВСЕ ядра физического сервера (десятки), а памяти у тарифа 2 ГБ.
# Движки, FFmpeg и numpy по умолчанию запускают по процессу/потоку на ядро — и память кончается.
# Поэтому берём реальные лимиты контейнера (cgroup) и ограничиваем всё до запуска движков.
def _read(p):
    try:
        return Path(p).read_text().strip()
    except Exception:
        return ""


def container_mem_mb():
    for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        v = _read(p)
        if v.isdigit() and int(v) < (1 << 50):
            return int(v) // (1 << 20)
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1 << 20)
    except Exception:
        return 2048


def container_cpus():
    v = _read("/sys/fs/cgroup/cpu.max").split()
    if len(v) == 2 and v[0].isdigit():
        return max(1, -(-int(v[0]) // int(v[1])))
    q, per = _read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us"), _read("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
    if q.lstrip("-").isdigit() and int(q) > 0 and per.isdigit():
        return max(1, -(-int(q) // int(per)))
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except Exception:
        return max(1, os.cpu_count() or 1)


MEM_MB = int(os.environ.get("NBS_MEM_MB") or container_mem_mb())
CPUS = min(container_cpus(), 8)
# FFmpeg, x264, графика Chrome (SwiftShader) и numpy считают ядра через привязку процесса к ядрам;
# дочерние процессы её наследуют. Привязываем сервер к числу ядер тарифа (не меньше 2), и все движки
# видят столько же ядер, а не все ядра физической машины.
try:
    _aff = sorted(os.sched_getaffinity(0))
    _want = max(2, CPUS)
    if len(_aff) > _want:
        os.sched_setaffinity(0, set(_aff[:_want]))
except Exception:
    pass
# процесс движка 3D Игр в 1080p занимает ~730 МБ (замер), запас ~600 МБ на сервер, браузер и FFmpeg
GAME_WORKERS = int(os.environ.get("NBS_GAME_WORKERS") or max(1, min(CPUS, (MEM_MB - 600) // 800)))
_T = str(max(1, min(CPUS, 4)))
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "OPENCV_FOR_THREADS_NUM"):
    os.environ.setdefault(_k, _T)
os.environ.setdefault("NBS_FF_THREADS", _T)       # читает обёртка mobile/ffmpeg (см. Dockerfile)

from flask import Flask, jsonify, request, send_from_directory, abort, Response  # noqa: E402

VERSION = "1.0.0"
PC_VERSION = "8.13.0"
DATA = Path(os.environ.get("NBS_DATA") or (ROOT / "mobile_data")).resolve()
USERS = DATA / "users"
USERS.mkdir(parents=True, exist_ok=True)
CODES = [c.strip() for c in (os.environ.get("NBS_CODES") or "").split(",") if c.strip()]
KEEP_DAYS = float(os.environ.get("NBS_KEEP_DAYS") or 3)
WORKERS = max(1, int(os.environ.get("NBS_WORKERS") or 1))
MAX_UPLOAD = 60 * 1024 * 1024

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD


def log(msg):
    try:
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
        sys.stderr.flush()
    except Exception:
        pass


# ------------------------------------------------------------------ движки (каждый может не загрузиться — вкладка скажет почему)
ENG, ENG_ERR = {}, {}


def _load(name, fn):
    try:
        ENG[name] = fn()
    except Exception as e:
        ENG_ERR[name] = "%s: %s" % (type(e).__name__, str(e)[:200])
        log("движок %s не загрузился: %s" % (name, ENG_ERR[name]))


def _imp(mod):
    return lambda: __import__(mod)


for _n, _m in (("SP", "stick_parable"), ("TE", "toon_engine"), ("B", "balls3d"), ("A", "animal2d"), ("L", "lib3d"), ("G100", "games100"),
               ("TN", "toon_niches"), ("TT", "toon_texts"), ("TU", "toon_universe")):
    _load(_n, _imp(_m))

GDIR = ROOT / "games3d"
RUNNER = GDIR / "run_job.py"
TREND_DIR = ROOT / "trend_niches"
BEATS = (("0–3 с", "Хук", "hook"), ("3–11 с", "Боль", "pain"), ("12,5 с", "Дроп", "drop"), ("21–30 с", "Финал", "win"))


def trend_niches():
    out = []
    for f in sorted(TREND_DIR.glob("*.json")):
        try:
            n = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(n, dict) and n.get("scripts"):
                n["id"] = n.get("id") or f.stem
                out.append(n)
        except Exception as e:
            log("тренд-ниша %s не прочиталась: %s" % (f.name, e))
    out.sort(key=lambda n: n.get("added", ""), reverse=True)
    return out


TREND = trend_niches()


def trend_script_text(niche, s):
    """Тот же текст сценария, что кладёт рядом с роликом программа для ПК (tabs_trend.script_text)."""
    r = s.get("render", {})
    tpl = (niche.get("templates") or {}).get(r.get("tpl"), r.get("tpl", ""))
    lines = ["№%d · %s" % (s["n"], s.get("label", "")), "Название: %s" % s.get("title", ""), "Тема: %s · Шаблон съёмки: %s" % (s.get("cat", ""), tpl), ""]
    for tm, name, key in BEATS:
        if s.get(key):
            lines.append("%s, %s: %s" % (tm, name.lower(), s[key]))
    lines.append("")
    if r.get("words"):
        lines.append("Насмешки в кадре: " + " / ".join(r["words"]))
    if r.get("after"):
        lines.append("После победы: " + " / ".join(r["after"]))
    c = r.get("counter")
    if c and len(c) >= 3:
        lines.append("Табло: %s %s → %s" % (c[0], c[1], c[2]))
    if r.get("end"):
        lines.append("Финальная надпись: " + r["end"])
    if niche.get("hashtags"):
        lines.append("Хэштеги: " + niche["hashtags"])
    return "\n".join(lines)


def slug(s):
    s = re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")
    return (s or "video")[:40]


# ------------------------------------------------------------------ задание движка 3D Игр (отдельный процесс, как на ПК)
def run_game_job(job, on_line, tmp_dir):
    jf = Path(tmp_dir) / ("job_%d_%s.json" % (int(time.time() * 1000), uuid.uuid4().hex[:6]))
    jf.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    p = subprocess.Popen([sys.executable, str(RUNNER), str(jf)], cwd=str(GDIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    done, err = None, None
    for raw in p.stdout:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        tag, _, text = line.partition(" ")
        if tag == "DONE":
            try:
                done = json.loads(text)
            except Exception:
                done = {}
        elif tag == "ERR":
            err = text
        elif tag in ("LOG", "PROG"):
            on_line(tag, text)
        elif line.strip():
            on_line("LOG", line[:300])
    p.wait()
    try:
        jf.unlink()          # в задании могут быть ключи голоса — на диске не оставляем
    except Exception:
        pass
    if done is not None:
        return True, done
    return False, err or "движок завершился с кодом %s" % p.returncode


_GAMES = {"list": None, "err": ""}
_GLOCK = threading.Lock()


def games_list():
    with _GLOCK:
        if _GAMES["list"] is None:
            tmp = DATA / "_tmp"
            tmp.mkdir(parents=True, exist_ok=True)
            try:
                ok, data = run_game_job({"kind": "list"}, lambda t, x: None, tmp)
                _GAMES["list"] = data if ok else []
                _GAMES["err"] = "" if ok else str(data)[:200]
            except Exception as e:
                _GAMES["list"], _GAMES["err"] = [], str(e)[:200]
        return _GAMES["list"]


# ------------------------------------------------------------------ пользователи и файлы
UID_RE = re.compile(r"^[a-z0-9]{20,48}$")


def uid_of():
    u = (request.headers.get("X-NBS-User") or request.args.get("u") or "").strip().lower()
    if not UID_RE.match(u):
        abort(400, "нет идентификатора устройства")
    return u


def check_code():
    if CODES and (request.headers.get("X-NBS-Code") or "").strip() not in CODES:
        abort(401, "нужен код доступа")


def udir(uid, *parts):
    d = USERS / uid
    for p in parts:
        d = d / p
    d.mkdir(parents=True, exist_ok=True)
    return d


def furl(uid, path):
    rel = Path(path).resolve().relative_to((USERS / uid).resolve())
    return "/f/%s/%s" % (uid, "/".join(rel.parts))


def user_file(uid, rel):
    """Путь к файлу пользователя по относительному имени (без выхода из его папки)."""
    base = (USERS / uid).resolve()
    p = (base / rel).resolve()
    if base not in p.parents or not p.is_file():
        raise ValueError("файл не найден: %s" % rel)
    return p


def cleanup():
    lim = time.time() - KEEP_DAYS * 86400
    for f in USERS.rglob("*"):
        try:
            if f.is_file() and f.stat().st_mtime < lim:
                f.unlink()
        except Exception:
            pass


# ------------------------------------------------------------------ очередь заданий
JOBS, QUEUE, JLOCK = {}, [], threading.Condition()


class Job:
    def __init__(self, uid, tab, action, params, secrets):
        self.id = uuid.uuid4().hex[:16]
        self.uid, self.tab, self.action, self.params = uid, tab, action, params
        self.secrets = secrets            # ключи API: только в памяти
        self.state, self.prog, self.text = "queued", 0.0, "в очереди"
        self.result, self.error, self.stop = None, "", False
        self.created, self.started, self.finished = time.time(), 0, 0
        self.title = ""
        self.trial = False                # пробный ролик с сайта nbs-try: ждёт, пока у покупателей нет заданий

    def progress(self, k, txt=""):
        try:
            self.prog = max(0.0, min(1.0, float(k)))
        except Exception:
            pass
        if txt:
            self.text = str(txt)[:200]

    def log(self, m):
        m = str(m)
        if self.state == "running":
            self.text = m[:200]

    def pub(self):
        pos = 0
        if self.state == "queued":
            with JLOCK:
                pos = queue_pos(self)
        return {"id": self.id, "tab": self.tab, "action": self.action, "title": self.title, "state": self.state, "prog": round(self.prog, 3), "text": self.text,
                "pos": pos, "result": self.result, "error": self.error, "created": self.created, "secs": int((self.finished or time.time()) - (self.started or time.time()))}


def next_job():
    """Сначала задания покупателей (по порядку), пробные — только когда покупателей в очереди нет. Вызывать под JLOCK."""
    for i, j in enumerate(QUEUE):
        if not j.trial:
            return QUEUE.pop(i)
    return QUEUE.pop(0)


def queue_pos(job):
    """Место в очереди с учётом приоритета: перед пробным роликом стоят все покупатели и пробные, пришедшие раньше."""
    if job not in QUEUE:
        return 0
    if job.trial:
        return sum(1 for j in QUEUE if not j.trial) + [j for j in QUEUE if j.trial].index(job) + 1
    return [j for j in QUEUE if not j.trial].index(job) + 1


class Stopped(Exception):
    pass


def worker():
    while True:
        with JLOCK:
            while not QUEUE:
                JLOCK.wait()
            job = next_job()
        if job.stop:
            job.state, job.text, job.finished = "stopped", "остановлено", time.time()
            continue
        job.state, job.started, job.text = "running", time.time(), "запуск"
        try:
            fn = HANDLERS[(job.tab, job.action)]
            job.result = fn(job)
            job.state, job.prog = ("stopped" if job.stop and not job.result else "done"), 1.0
            job.text = "остановлено" if job.state == "stopped" else "готово"
        except Stopped:
            job.state, job.text = "stopped", "остановлено"
        except Exception as e:
            if job.stop:
                job.state, job.text = "stopped", "остановлено"
            else:
                job.state, job.error = "error", str(e)[:400]
                job.text = "не получилось"
                log("ОШИБКА %s/%s: %s\n%s" % (job.tab, job.action, e, traceback.format_exc()[-1500:]))
        job.finished = time.time()
        job.secrets = {}
        try:
            cleanup()
            old = [j for j in JOBS.values() if j.finished and j.finished < time.time() - 6 * 3600]
            for j in old:
                JOBS.pop(j.id, None)
        except Exception:
            pass


# ------------------------------------------------------------------ обработчики вкладок
def need(name):
    if name not in ENG:
        raise RuntimeError("движок не загрузился на сервере: %s" % ENG_ERR.get(name, name))
    return ENG[name]


def ival(v, d, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except Exception:
        return d


def report_note(rep):
    if not isinstance(rep, dict):
        return ""
    if rep.get("ok") is False or rep.get("black") or rep.get("frozen"):
        return "проверка кадров: чёрные %s, застывшие %s" % (rep.get("black"), rep.get("frozen"))
    return "проверка кадров: чисто"


def vid(job, path, note="", extra=None):
    d = {"name": Path(path).name, "url": furl(job.uid, path), "note": note, "size": Path(path).stat().st_size}
    if extra:
        d.update(extra)
    return d


# ---- Тренд ниши
def _trend_get(p):
    n = next((x for x in TREND if x["id"] == p.get("niche")), None)
    if not n:
        raise ValueError("ниша не найдена")
    if n.get("engine") != "stick_parable":
        raise ValueError("для этой ниши съёмка пока не встроена — сценарии можно копировать")
    return n


def _trend_opts(job):
    p = job.params
    mus = p.get("music") if p.get("music") in ("phonk", "cinema", "none", "file") else "phonk"
    mf = None
    if mus == "file":
        mf = str(user_file(job.uid, p.get("music_file") or ""))
        mus = "phonk"
    return dict(res=p.get("res") if p.get("res") in ("720p", "1080p", "1440p") else "1080p", fps=60 if str(p.get("fps")) == "60" else 30, music=mus, music_file=mf,
                sfx=bool(p.get("sfx", True)), seed=ival(p.get("seed"), 1, 1, 999))


def h_trend_preview(job):
    SP = need("SP")
    n = _trend_get(job.params)
    s = next(x for x in n["scripts"] if x["n"] == int(job.params["n"]))
    job.progress(0.3, "рисую 4 кадра: хук, боль, дроп, финал")
    imgs = SP.preview(dict(s.get("render", {}), label=s.get("label", "")), (1.6, 7.6, 15.0, 27.8), width=360, seed=ival(job.params.get("seed"), 1, 1, 999))
    d = udir(job.uid, "_preview")
    out = []
    for i, b in enumerate(imgs):
        f = d / ("trend_%s_%d.png" % (job.id, i))
        f.write_bytes(b)
        out.append(furl(job.uid, f))
    return {"images": out, "captions": ["Хук", "Боль", "Дроп", "Финал"]}


def h_trend_render(job):
    SP = need("SP")
    n = _trend_get(job.params)
    o = _trend_opts(job)
    nums = [int(x) for x in job.params.get("nums") or []][:20]
    items = [s for s in n["scripts"] if s["n"] in nums]
    if not items:
        raise ValueError("выберите сценарий")
    d = udir(job.uid, "trend", n["id"])
    vids, errs = [], []
    for k, s in enumerate(items):
        if job.stop:
            break
        f = d / ("%03d_%s.mp4" % (s["n"], slug(s.get("title") or s.get("label"))))

        def pr(x, txt="", k=k, s=s):
            job.progress((k + x) / len(items), "ролик %d из %d · №%d %s · %s" % (k + 1, len(items), s["n"], s.get("label", ""), txt))
        try:
            rep = SP.render(dict(s.get("render", {}), label=s.get("label", "")), f, fps=o["fps"], res=o["res"], music=o["music"], music_file=o["music_file"], sfx=o["sfx"],
                            seed=o["seed"], log=job.log, progress=pr, stop=lambda: job.stop)
            desc = "%s\n\n%s\n\n%s" % (s.get("title", ""), n.get("hashtags", ""), trend_script_text(n, s))
            f.with_suffix(".txt").write_text(desc, encoding="utf-8")
            vids.append(vid(job, f, report_note(rep), {"desc": desc}))
        except Exception as e:
            if job.stop:
                break
            errs.append("№%d: %s" % (s["n"], str(e)[:160]))
    if not vids and errs:
        raise RuntimeError("; ".join(errs[:3]))
    return {"videos": vids, "errors": errs}


# ---- Мультики без расхода
def _toon_plan(job):
    TE = need("TE")
    p = job.params
    text = (p.get("text") or "").strip()
    if not text:
        raise ValueError("Напишите историю (или нажмите «Вставить пример»).")
    if len(text) > 12000:
        raise ValueError("Текст слишком длинный для сервера: до 12 000 знаков.")
    styles = {d[0] for d in TE.DRAWS}
    voice = p.get("voice") if p.get("voice") in ("none", "file", "google", "eleven") else "none"
    plan = TE.direct(text, fmt=p.get("fmt") if p.get("fmt") in ("9x16", "16x9", "1x1") else "9x16", seed=ival(p.get("seed"), 1, 0, 999999), title=(p.get("title") or "").strip()[:120],
                     captions=bool(p.get("caps", True)), sync=voice in ("none", "file"), style=p.get("style") if p.get("style") in styles else "classic_ink",
                     color=p.get("color") or None)
    v = {"mode": voice, "name": (p.get("vname") or "").strip()[:60]}
    if voice == "file":
        v["path"] = str(user_file(job.uid, p.get("voice_file") or ""))
    elif voice == "google":
        v["key"] = (job.secrets.get("gkey") or "").strip()
        if not v["key"]:
            raise ValueError("Нет ключа Google AI Studio (раздел «Ключи»). Или выберите голос без ключа.")
    elif voice == "eleven":
        v["key"] = (job.secrets.get("ekey") or "").strip()
        if not v["key"]:
            raise ValueError("Нет ключа ElevenLabs (раздел «Ключи»). Или выберите голос без ключа.")
    return TE, plan, v


def h_toon_board(job):
    TE, plan, _v = _toon_plan(job)
    job.progress(0.2, "рисую раскадровку: %d сцен" % len(plan["shots"]))
    only = None
    if len(plan["shots"]) > 24:          # длинная история: показываем каждую n-ю сцену
        step = len(plan["shots"]) / 24.0
        only = sorted({int(i * step) for i in range(24)})
    imgs = TE.storyboard(plan, 0.3 if plan.get("fmt", "9x16") == "9x16" else 0.26, log=job.log, only=only)
    d = udir(job.uid, "_preview")
    out = []
    for i, b in enumerate(imgs):
        f = d / ("toon_%s_%02d.jpg" % (job.id, i))
        f.write_bytes(b)
        out.append(furl(job.uid, f))
    return {"images": out, "shots": len(plan["shots"]), "dur": plan.get("dur")}


def h_toon_render(job):
    TE, plan, v = _toon_plan(job)
    mus = job.params.get("music") if job.params.get("music") in ("auto", "calm", "epic", "mystery", "sad", "tension", "none") else "auto"
    out = udir(job.uid, "toon") / ("toon_%s.mp4" % time.strftime("%Y%m%d_%H%M%S"))
    job.progress(0, "запуск браузера")
    rep = TE.render(plan, out, voice=v, music=mus, log=job.log, progress=job.progress, stop=lambda: job.stop)
    if job.stop or not out.exists():
        raise Stopped()
    return {"videos": [vid(job, out, "%.0f с, %d сцен · %s" % (rep.get("dur", 0), rep.get("shots", 0), report_note(rep)))]}


def h_toon_text(job):
    """Бесплатный текст: вариант из библиотеки ниши или офлайн-сценарий категории."""
    p = job.params
    if p.get("kind") == "variant":
        TT = need("TT")
        num = ival(p.get("num"), 1, 1, 100)
        return {"script": TT.variant(num, ival(p.get("k"), 1, 1, TT.count(num)))}
    TU = need("TU")
    n = next((x for x in TU.all_niches() if x["name"] == p.get("cat")), TU.all_niches()[0])
    return {"script": TU.offline_script(n, ival(p.get("k"), 1, 1, 9999))}


# ---- 3D Шарики
def h_balls_render(job):
    B = need("B")
    p = job.params
    c = B.clean_cfg(p.get("cfg") or {})
    w_, h_ = (720, 1280) if p.get("size") == "720x1280" else (1080, 1920)
    music = p.get("music") if p.get("music") in ("bouncy", "edm", "funk", "none") else "bouncy"
    out = udir(job.uid, "balls3d") / ("%s_%s.mp4" % (c["mode"], time.strftime("%Y%m%d_%H%M%S")))
    job.progress(0, "запуск браузера")
    res = B.render(c, out, w_, h_, 30, music=music, log=job.log, progress=job.progress, stop=lambda: job.stop)
    if job.stop or not out.exists():
        raise Stopped()
    notes = B.check_video(out)
    return {"videos": [vid(job, out, "%.0f с%s" % (res.get("dur", 0), ("  ·  замечания: " + ", ".join(notes)) if notes else " · проверка кадров: чисто"))]}


# ---- 3D Игры (NBS GAMES 3D)
QUALITY = {"best": (1080, 1920, 2), "fast": (1080, 1920, 1), "draft": (540, 960, 1)}


def _game_cfg(p):
    g = next((x for x in games_list() if x["id"] == p.get("game")), None)
    if not g:
        raise ValueError("игра не найдена")
    cfg = {"format": p.get("format") or (g["formats"][0][0] if g["formats"] else None), "lang": p.get("lang") if p.get("lang") in ("ru", "en", "kk") else "ru",
           "seed": ival(p.get("seed"), 1, 1, 999999), "duration": float(ival(p.get("duration"), int(g.get("duration") or 45), 10, 180)), "count": ival(p.get("count"), 12, 2, 64),
           "participant_mode": p.get("pmode") if p.get("pmode") in ("countries", "names", "colors") else "countries",
           "region": p.get("region") if p.get("region") in ("cis", "europe", "asia", "americas", "africa") else None}
    raw = (p.get("names") or "").strip()
    if raw:
        items = [x.strip() for x in re.split(r"[,\n;]+", raw) if x.strip()][:64]
        cfg["participants"] = [x.upper() if (len(x) == 2 and x.isalpha() and cfg["participant_mode"] == "countries") else x for x in items]
    return g, cfg


def _game_run(job, kind, gid, cfg, extra, pre=""):
    tmp = udir(job.uid, "_tmp")
    stop_file = tmp / ("stop_%s" % job.id)

    def on_line(tag, text):
        if job.stop and not stop_file.exists():
            stop_file.write_text("1")
        if tag == "PROG":
            try:
                job.progress(float(text), pre + "снимаю: %d%%" % int(float(text) * 100))
            except Exception:
                pass
        else:
            job.text = (pre + text)[:200]
    ok, data = run_game_job(dict(extra, kind=kind, game=gid, cfg=cfg, tmp_dir=str(tmp), stop_file=str(stop_file)), on_line, tmp)
    try:
        stop_file.unlink()
    except Exception:
        pass
    if not ok:
        raise RuntimeError(str(data)[:300])
    return data


def h_games_preview(job):
    g, cfg = _game_cfg(job.params)
    d = udir(job.uid, "_preview", "g_" + job.id)
    job.progress(0.2, "готовлю превью…")
    data = _game_run(job, "preview", g["id"], cfg, {"out_dir": str(d), "scale": 0.34})
    return {"images": [furl(job.uid, x) for x in data.get("paths") or []], "dur": data.get("duration")}


def h_games_video(job):
    p = job.params
    g, cfg = _game_cfg(p)
    W, H, ss = QUALITY.get(p.get("quality"), QUALITY["fast"])
    prov = p.get("voice") if p.get("voice") in ("google", "elevenlabs") else "none"
    key = (job.secrets.get("gkey") if prov == "google" else job.secrets.get("ekey") if prov == "elevenlabs" else "") or ""
    if prov != "none" and not key:
        prov = "none"
    voice = {"provider": prov, "api_key": key}
    music = str(user_file(job.uid, p["music_file"])) if p.get("music_file") else None
    count = ival(p.get("batch"), 1, 1, 10)
    fmts = [f[0] for f in g["formats"]] or [cfg.get("format")]
    root = udir(job.uid, "games3d")
    vids = []
    for i in range(count):
        if job.stop:
            break
        c = dict(cfg)
        if count > 1:
            c.update(seed=random.randint(1, 999999), format=fmts[i % len(fmts)])
            fc = next((f[2] for f in g["formats"] if f[0] == c["format"]), {})
            for k in ("participant_mode", "count", "duration"):
                if fc.get(k) and not cfg.get("participants"):
                    c[k] = fc[k]
        name = "%s_%s_%s_%d.mp4" % (g["id"], c.get("format") or "video", c["lang"], c["seed"])
        pre = ("ролик %d из %d: " % (i + 1, count)) if count > 1 else ""
        data = _game_run(job, "video", g["id"], c, {"out": str(root / name), "W": W, "H": H, "ssaa": ss, "workers": GAME_WORKERS, "voice": voice, "music": music}, pre)
        if data.get("stopped"):
            break
        probs = data.get("problems") or []
        note = "%.0f с" % data.get("duration", 0) + (("  ·  автопроверка: " + ", ".join("%s %.1f с" % (x[0], x[1]) for x in probs)) if probs else " · автопроверка: чисто")
        vids.append(vid(job, data.get("path") or (root / name), note))
    if not vids:
        raise Stopped()
    return {"videos": vids}


# ---- 100 игр · 1000 режимов и библиотека 100 концепций (симуляции и 3D-истории)
def _sim_common(p):
    L = need("L")
    fmt = "16x9" if p.get("fmt") == "16x9" else "9x16"
    k = dict(L.RES).get(p.get("res"), 1.0)
    return L, fmt, k, (60 if str(p.get("fps")) == "60" else 30), ival(p.get("seed"), 1, 1, 999999)


def h_g100_render(job):
    G = need("G100")
    p = job.params
    num = ival(p.get("num"), 1, 1, 100)
    c = G.concept(num)
    if not c:
        raise ValueError("эта игра ещё в работе")
    L, fmt, k, fps, seed = _sim_common(p)
    mode = ival(p.get("mode"), 0, 0, 9)
    out = udir(job.uid, "lib3d") / ("game_%03d_m%02d_%s.mp4" % (num, mode + 1, time.strftime("%Y%m%d_%H%M%S")))
    job.progress(0, "запуск 3D-движка")
    rep = L.render_sim(c["sim"], seed, {"mode": mode}, out, fmt=fmt, k=k, fps=fps, log=job.log, progress=job.progress, stop=lambda: job.stop)
    if job.stop or not out.exists():
        raise Stopped()
    return {"videos": [vid(job, out, "%s · режим %d: %s · %s" % (c["name"], mode + 1, c["modes"][mode], report_note(rep)))]}


def h_lib_render(job):
    p = job.params
    L, fmt, k, fps, seed = _sim_common(p)
    c = next((x for x in L.LIB if x["num"] == ival(p.get("num"), 0, 1, 100)), None)
    if not c or c["kind"] not in ("sim", "story"):
        raise ValueError("эта концепция ещё в разработке или снимается как игра")
    out = udir(job.uid, "lib3d") / ("lib3d_%03d_%s.mp4" % (c["num"], time.strftime("%Y%m%d_%H%M%S")))
    job.progress(0, "запуск 3D-движка")
    if c["kind"] == "sim":
        so = {}
        for key, _name, dv, lo, hi in L.SIM_OPTS.get(c["sim"], []):
            so[key] = ival((p.get("opts") or {}).get(key), dv, lo, hi)
        rep = L.render_sim(c["sim"], seed, so, out, fmt=fmt, k=k, fps=fps, log=job.log, progress=job.progress, stop=lambda: job.stop)
    else:
        TE = need("TE")
        text = (p.get("text") or "").strip()
        if not text:
            raise ValueError("Текст пустой. Нажмите «Следующий текст» или напишите свой.")
        st3 = {d[0] for d in TE.DRAWS if d[2] == "3d"}
        vm = p.get("voice") if p.get("voice") in ("none", "google", "eleven") else "none"
        plan = TE.direct(text, fmt=fmt, seed=seed, title=(p.get("title") or "").strip()[:120], captions=True, sync=vm == "none", style=p.get("style") if p.get("style") in st3 else "3d_toon")
        plan["fps"], plan["k"] = fps, k
        voice = {"mode": vm, "name": ""}
        if vm in ("google", "eleven"):
            voice["key"] = (job.secrets.get("gkey" if vm == "google" else "ekey") or "").strip()
            if not voice["key"]:
                raise ValueError("Нет ключа для этого голоса (раздел «Ключи»). Или выберите голос без ключа.")
        rep = TE.render(plan, out, voice=voice, music="auto", log=job.log, progress=job.progress, stop=lambda: job.stop)
    if job.stop or not out.exists():
        raise Stopped()
    return {"videos": [vid(job, out, "%s · %s" % (c["name"], report_note(rep)))]}


def h_lib_text(job):
    L = need("L")
    c = next((x for x in L.LIB if x["num"] == ival(job.params.get("num"), 0, 1, 100)), None)
    if not c or c["kind"] != "story":
        raise ValueError("у этой концепции нет текстов")
    return {"script": L.script_for(c, ival(job.params.get("k"), 1, 1, 9999))}


# ---- Мир животных
def _animal_cfg(job):
    A = need("A")
    p = job.params
    cfg = p.get("cfg")
    if not isinstance(cfg, dict) or not cfg:
        cfg = A.plan_offline((p.get("text") or "").strip(), (p.get("topic") or "").strip())
    if not cfg.get("scenes"):
        raise ValueError("Для этой темы нет готового шаблона. Вставьте свой текст: каждый абзац станет сценой.")
    A.autofix(cfg, A.analyze(cfg))
    return A, cfg


def _animal_summary(A, cfg):
    scenes = cfg.get("scenes") or cfg.get("stages") or []
    rows = []
    for i, s in enumerate(scenes):
        if isinstance(s, dict):
            tag, era = s.get("tag") or {}, s.get("era") or {}
            ttl = " · ".join(x for x in (str(tag.get("title") or s.get("title") or ""), ("%s %s" % (era.get("value", ""), era.get("unit", ""))).strip()) if x)
            rows.append({"n": i + 1, "title": ttl, "text": str(s.get("text") or "").replace("*", "")[:400]})
    return {"title": cfg.get("title", ""), "scenes": rows}


def h_animals_plan(job):
    A, cfg = _animal_cfg(job)
    d = udir(job.uid, "_preview")
    png = d / ("animals_%s.png" % job.id)
    job.progress(0.5, "рисую раскадровку")
    img = None
    try:
        A.preview(cfg, str(png))
        img = furl(job.uid, png)
    except Exception as e:
        log("animals preview: %s" % e)
    issues = []
    try:
        issues = [str(x)[:200] for x in A.analyze(cfg)][:12]
    except Exception:
        pass
    return {"cfg": json.loads(json.dumps(cfg, ensure_ascii=False, default=list)), "summary": _animal_summary(A, cfg), "image": img, "issues": issues}


def h_animals_render(job):
    A, cfg = _animal_cfg(job)
    p = job.params
    w_, h_ = {"540x960": (540, 960), "720x1280": (720, 1280)}.get(p.get("size"), (1080, 1920))
    fps = ival(p.get("fps"), 30, 24, 60)
    folder = udir(job.uid, "animals", time.strftime("%Y%m%d_%H%M%S"))
    out = folder / "animal_video.mp4"
    job.progress(0.05, "снимаю сцены")
    res = A.render(cfg, str(out), w_, h_, fps, ffmpeg="ffmpeg", voice=None, voice_fn=None, log=job.log)
    note = ""
    try:
        chk = A.post_check(str(out), "ffmpeg", cfg, expect_voice=False)
        note = "проверка видео: чисто" if not chk else "проверка видео: " + "; ".join(str(x)[:80] for x in (chk if isinstance(chk, (list, tuple)) else [chk]))[:240]
    except Exception:
        pass
    if not out.exists():
        raise RuntimeError("ролик не создался: %s" % str(res)[:200])
    return {"videos": [vid(job, out, note)]}


HANDLERS = {("trend", "preview"): h_trend_preview, ("trend", "render"): h_trend_render,
            ("toon", "board"): h_toon_board, ("toon", "render"): h_toon_render, ("toon", "text"): h_toon_text,
            ("balls3d", "render"): h_balls_render,
            ("games3d", "preview"): h_games_preview, ("games3d", "video"): h_games_video, ("games3d", "g100"): h_g100_render, ("games3d", "lib"): h_lib_render,
            ("games3d", "libtext"): h_lib_text,
            ("animals", "plan"): h_animals_plan, ("animals", "render"): h_animals_render}
QUICK = {("toon", "text"), ("games3d", "libtext")}          # мгновенные: без очереди
TITLES = {"trend": "Тренд ниши", "toon": "Мультики без расхода", "balls3d": "3D Шарики", "games3d": "3D Игры", "animals": "Мир животных"}
ACT = {"preview": "предпросмотр", "board": "раскадровка", "render": "ролик", "video": "ролик", "g100": "ролик", "lib": "ролик", "plan": "сценарий"}


# ------------------------------------------------------------------ каталог для телефона
TABS = [("aiw", "AI-сценарист", False), ("trend", "Тренд ниши", True), ("premium", "Премиум", False), ("animals", "Мир животных", True), ("balls3d", "3D Шарики", True),
        ("games3d", "3D Игры", True), ("toon", "Мультики без расхода", True), ("studio_p", "Студия", False), ("infop", "Инфо премиум", False), ("create", "1. Создание", False),
        ("character", "2. Персонаж", False), ("editor", "3. Монтаж", False), ("studio", "4. Редактор", False), ("publish", "5. Выпуск", False), ("shorts", "6. Shorts", False),
        ("info", "Инфо", False), ("chars", "Персонажи", False), ("upload", "Загрузка", False), ("channel", "Канал", False), ("schedule", "План", False), ("music", "Музыка", False)]
_META = {}


def meta():
    if _META:
        return _META
    m = {"version": VERSION, "pc_version": PC_VERSION, "need_code": bool(CODES), "keep_days": KEEP_DAYS,
         "tabs": [{"id": a, "name": b, "ready": c and True} for a, b, c in TABS], "errors": ENG_ERR}
    # тренд ниши
    m["trend"] = [{"id": n["id"], "name": n.get("name", n["id"]), "about": n.get("about", ""), "engine": n.get("engine", ""), "formula": n.get("formula", []), "music": n.get("music", ""),
                   "why": n.get("why", []), "hashtags": n.get("hashtags", ""), "templates": n.get("templates", {}),
                   "scripts": [{k: s.get(k) for k in ("n", "cat", "label", "title", "hook", "pain", "drop", "win")} | {"tpl": (s.get("render") or {}).get("tpl", ""),
                                                                                                                     "end": (s.get("render") or {}).get("end", "")} for s in n["scripts"]]}
                  for n in TREND]
    # мультики
    if "TE" in ENG:
        TE = ENG["TE"]
        prev = ROOT / "toon_previews"
        m["toon"] = {"styles": [{"id": d[0], "name": "%d. %s" % (i + 1, d[1]), "base": d[2], "prev": (prev / (d[0] + ".jpg")).exists()} for i, d in enumerate(TE.DRAWS)],
                     "colors": [{"id": "", "name": "Без фильтра"}] + [{"id": l[0], "name": l[1]} for l in TE.LOOKS if l[3]],
                     "niches": [{"name": n["name"], "style": n.get("style", ""), "title": n.get("title", ""), "text": n.get("text", ""), "note": n.get("note", "")} for n in getattr(ENG.get("TN"), "NICHES", [])],
                     "cats": [n["name"] for n in ENG["TU"].all_niches()] if "TU" in ENG else []}
    # шарики
    if "B" in ENG:
        m["balls"] = {"modes": [list(x) for x in ENG["B"].MODES], "loop": list(ENG["B"].LOOP_MODES)}
    # игры
    m["games"] = games_list()
    if "G100" in ENG:
        G = ENG["G100"]
        m["g100"] = {"blocks": G.BLOCKS, "summary": G.summary(), "games": [{"num": g["num"], "name": g["name"], "modes": g["modes"], "block": g["block"], "ready": g["ready"],
                                                                         "desc": G.READY.get(g["num"], {}).get("desc", "")} for g in G.GAMES]}
    if "L" in ENG:
        L = ENG["L"]
        m["lib"] = {"cats": L.CATS, "status": L.STATUS, "res": [x[0] for x in L.RES], "opts": {k: [list(o) for o in v] for k, v in L.SIM_OPTS.items()},
                    "items": [{k: c[k] for k in ("num", "cat", "name", "desc", "mech", "kind", "sim", "game")} for c in L.LIB],
                    "styles3d": [{"id": d[0], "name": d[1]} for d in ENG["TE"].DRAWS if d[2] == "3d"] if "TE" in ENG else []}
    _META.update(m)
    return _META


# ------------------------------------------------------------------ HTTP
# Пробный сайт живёт на отдельном адресе (статичный сайт) и обращается сюда — разрешаем ему эти запросы (CORS).
CORS_PATHS = ("/api/trial/", "/api/job/", "/trial/", "/f/")


@app.after_request
def _cors(resp):
    if request.path.startswith(CORS_PATHS):
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "X-NBS-User, Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Max-Age"] = "86400"
    return resp


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(403)
@app.errorhandler(429)
@app.errorhandler(503)
def _err(e):
    return jsonify({"error": getattr(e, "description", str(e))}), getattr(e, "code", 500)


@app.get("/api/meta")
def api_meta():
    m = meta()
    if CODES and (request.headers.get("X-NBS-Code") or "").strip() not in CODES:
        return jsonify({"version": VERSION, "need_code": True, "locked": True})
    return jsonify(m)


@app.post("/api/job")
def api_job():
    check_code()
    uid = uid_of()
    d = request.get_json(force=True, silent=True) or {}
    key = (d.get("tab"), d.get("action"))
    if key not in HANDLERS:
        abort(400, "неизвестное задание")
    job = Job(uid, key[0], key[1], d.get("params") or {}, {k: str(v)[:300] for k, v in (d.get("secrets") or {}).items() if k in ("gkey", "ekey")})
    job.title = "%s · %s" % (TITLES.get(job.tab, job.tab), ACT.get(job.action, job.action))
    if key in QUICK:
        try:
            return jsonify({"result": HANDLERS[key](job)})
        except Exception as e:
            abort(400, str(e)[:300])
    with JLOCK:
        mine = [j for j in QUEUE if j.uid == uid]
        if len(mine) >= 3:
            abort(400, "у вас уже 3 задания в очереди — дождитесь их")
        JOBS[job.id] = job
        QUEUE.append(job)
        JLOCK.notify()
    return jsonify(job.pub())


@app.get("/api/job/<jid>")
def api_job_get(jid):
    j = JOBS.get(jid)
    if not j or j.uid != uid_of():
        abort(404, "задание не найдено (сервер мог перезапуститься)")
    return jsonify(j.pub())


@app.post("/api/job/<jid>/stop")
def api_job_stop(jid):
    j = JOBS.get(jid)
    if not j or j.uid != uid_of():
        abort(404, "задание не найдено")
    j.stop = True
    with JLOCK:
        if j in QUEUE:
            QUEUE.remove(j)
            j.state, j.text, j.finished = "stopped", "остановлено", time.time()
    return jsonify(j.pub())


@app.get("/api/jobs")
def api_jobs():
    uid = uid_of()
    js = sorted((j for j in JOBS.values() if j.uid == uid), key=lambda j: -j.created)[:30]
    return jsonify([j.pub() for j in js])


@app.get("/api/files")
def api_files():
    check_code()
    uid = uid_of()
    base = udir(uid)
    out = []
    for f in base.rglob("*.mp4"):
        if any(p.startswith("_") for p in f.relative_to(base).parts):
            continue
        st = f.stat()
        desc = ""
        t = f.with_suffix(".txt")
        if t.exists():
            try:
                desc = t.read_text(encoding="utf-8")[:4000]
            except Exception:
                pass
        out.append({"name": f.name, "url": furl(uid, f), "size": st.st_size, "time": st.st_mtime, "tab": f.relative_to(base).parts[0], "desc": desc})
    out.sort(key=lambda x: -x["time"])
    return jsonify({"files": out[:200], "keep_days": KEEP_DAYS})


@app.post("/api/delete")
def api_delete():
    check_code()
    uid = uid_of()
    rel = (request.get_json(force=True, silent=True) or {}).get("url", "")
    pre = "/f/%s/" % uid
    if not rel.startswith(pre):
        abort(400, "не ваш файл")
    try:
        p = user_file(uid, rel[len(pre):])
        p.unlink()
        t = p.with_suffix(".txt")
        if t.exists():
            t.unlink()
    except Exception as e:
        abort(400, str(e))
    return jsonify({"ok": True})


@app.post("/api/upload")
def api_upload():
    """Свой файл музыки или голоса. Возвращает имя для параметров задания."""
    check_code()
    uid = uid_of()
    f = request.files.get("file")
    if not f:
        abort(400, "нет файла")
    ext = os.path.splitext(f.filename or "")[1].lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac", ".opus"):
        abort(400, "нужен звуковой файл: mp3, wav, m4a, ogg, aac, flac")
    d = udir(uid, "_upload")
    name = "%s%s" % (uuid.uuid4().hex[:12], ext)
    f.save(str(d / name))
    return jsonify({"file": "_upload/" + name, "name": f.filename})


@app.get("/f/<uid>/<path:rel>")
def files(uid, rel):
    if not UID_RE.match(uid):
        abort(404)
    resp = send_from_directory(str(USERS / uid), rel, conditional=True)
    if request.args.get("dl"):
        resp.headers["Content-Disposition"] = "attachment; filename=\"%s\"" % os.path.basename(rel).replace('"', "")
    return resp


ENGINE_OK = ("ballstudio", "fonts", "toon_previews", "lib3d_previews", "games_previews")


@app.get("/engine/<path:rel>")
def engine_files(rel):
    """Картинки-превью стилей и живая студия 3D Шариков (та же страница, что открывает программа на ПК)."""
    if rel.split("/")[0] not in ENGINE_OK:
        abort(404)
    return send_from_directory(str(ROOT), rel, conditional=True, max_age=86400)


# ------------------------------------------------------------------ ПРОБНЫЙ РЕЖИМ: /try — один бесплатный ролик «Тренд ниши»
# Без кода доступа. Лимит: 1 ролик на устройство и не больше TRIAL_PER_IP роликов в сутки с одного IP
# (у мобильных операторов один IP на много абонентов, поэтому не 1). Неудачный ролик лимит не тратит.
TRIAL_FILE = DATA / "trial.json"
TRIAL_PER_IP = int(os.environ.get("NBS_TRIAL_PER_IP") or 3)
TRIAL_QUEUE_MAX = int(os.environ.get("NBS_TRIAL_QUEUE") or 6)
TRIAL_CONTACT = os.environ.get("NBS_CONTACT") or "https://t.me/ntrade111"
TLOCK = threading.Lock()
THUMBS = DATA / "_thumbs"


def trial_load():
    try:
        return json.loads(TRIAL_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"uids": {}, "prev": {}}


def trial_save(d):
    tmp = TRIAL_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    tmp.replace(TRIAL_FILE)


def client_ip():
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return xff or request.remote_addr or "?"


def trial_niche():
    return next((n for n in TREND if n.get("engine") == "stick_parable"), None)


def _trial_refresh(d):
    """Обновляет записи по состоянию заданий; неудачные/потерянные снимает (лимит возвращается)."""
    now = time.time()
    for uid, r in list(d["uids"].items()):
        if r.get("video"):
            continue
        j = JOBS.get(r.get("job"))
        if j is None:
            if now - r.get("t", 0) > 1800:          # сервер перезапускался во время съёмки
                d["uids"].pop(uid)
            continue
        if j.state == "done" and j.result and j.result.get("videos"):
            r["video"] = j.result["videos"][0]
        elif j.state in ("error", "stopped"):
            d["uids"].pop(uid)
    return d


@app.get("/try")
def trial_page():
    r = send_from_directory(str(HERE / "static"), "try.html")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/api/trial/meta")
def trial_meta():
    n = trial_niche()
    if not n:
        abort(404, "тренд-ниша не найдена")
    return jsonify({"contact": TRIAL_CONTACT, "niche": {"id": n["id"], "name": n.get("name", ""), "about": n.get("about", ""), "why": n.get("why", []),
                    "hashtags": n.get("hashtags", ""),
                    "scripts": [{k: s.get(k) for k in ("n", "cat", "label", "title", "hook", "pain", "drop", "win")} for s in n["scripts"]]}})


@app.get("/api/trial/state")
def trial_state():
    uid = uid_of()
    with TLOCK:
        d = _trial_refresh(trial_load())
        trial_save(d)
        r = d["uids"].get(uid)
    if not r:
        return jsonify({"used": False})
    j = JOBS.get(r.get("job"))
    return jsonify({"used": True, "n": r.get("n"), "video": r.get("video"), "job": j.pub() if j and not r.get("video") else None})


@app.post("/api/trial/job")
def trial_job():
    uid = uid_of()
    ip = client_ip()
    b = request.get_json(force=True, silent=True) or {}
    n = trial_niche()
    if not n:
        abort(404, "тренд-ниша не найдена")
    try:
        num = int(b.get("n"))
    except Exception:
        abort(400, "выберите сценарий")
    if not any(s["n"] == num for s in n["scripts"]):
        abort(400, "сценарий не найден")
    now = time.time()
    day = time.strftime("%Y%m%d")
    with TLOCK:
        d = _trial_refresh(trial_load())
        if b.get("action") == "preview":
            k = "%s|%s" % (day, ip)
            d["prev"] = {kk: v for kk, v in d.get("prev", {}).items() if kk.startswith(day)}
            if d["prev"].get(k, 0) >= 40:
                abort(429, "limit_preview")
            d["prev"][k] = d["prev"].get(k, 0) + 1
            trial_save(d)
            job = Job(uid, "trend", "preview", {"niche": n["id"], "n": num, "seed": 1}, {})
            job.title = "Пробный режим · предпросмотр"
            try:
                return jsonify({"result": h_trend_preview(job)})
            except Exception as e:
                abort(400, str(e)[:200])
        if uid in d["uids"]:
            abort(403, "used")
        same_ip = [r for r in d["uids"].values() if r.get("ip") == ip and now - r.get("t", 0) < 86400]
        if len(same_ip) >= TRIAL_PER_IP:
            abort(403, "used_ip")
        with JLOCK:
            if sum(1 for j in QUEUE if j.trial) >= TRIAL_QUEUE_MAX:
                abort(503, "busy")
            job = Job(uid, "trend", "render", {"niche": n["id"], "nums": [num], "res": "1080p", "fps": 30, "music": "phonk", "sfx": True, "seed": 1}, {})
            job.title = "Пробный ролик"
            job.trial = True
            JOBS[job.id] = job
            QUEUE.append(job)
            JLOCK.notify()
        d["uids"][uid] = {"ip": ip, "t": now, "job": job.id, "n": num}
        trial_save(d)
    log("пробный ролик: №%d, устройство %s…, IP %s" % (num, uid[:6], ip))
    return jsonify(job.pub())


@app.get("/trial/thumb/<int:num>/<ab>.jpg")
def trial_thumb(num, ab):
    """Обложки сценариев: рисуются движком при первом запросе и кэшируются (a — «боль», b — финал)."""
    if ab not in ("a", "b"):
        abort(404)
    THUMBS.mkdir(parents=True, exist_ok=True)
    f = THUMBS / ("%03d%s.jpg" % (num, ab))
    if not f.exists():
        n = trial_niche()
        s = next((x for x in (n or {}).get("scripts", []) if x["n"] == num), None)
        if not s or "SP" not in ENG:
            abort(404)
        try:
            from io import BytesIO
            from PIL import Image
            ims = ENG["SP"].preview(dict(s.get("render", {}), label=s.get("label", "")), (7.6, 27.8), width=270, seed=1)
            for k, bts in zip(("a", "b"), ims):
                Image.open(BytesIO(bts)).convert("RGB").save(str(THUMBS / ("%03d%s.jpg" % (num, k))), quality=80, optimize=True)
        except Exception as e:
            log("обложка %d: %s" % (num, e))
            abort(404)
    return send_from_directory(str(THUMBS), f.name, max_age=7 * 86400)


@app.get("/logo.png")
def logo():
    return send_from_directory(str(ROOT), "emblem.png", max_age=86400)


@app.get("/")
def index():
    r = send_from_directory(str(HERE / "static"), "index.html")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/<path:rel>")
def static_files(rel):
    r = send_from_directory(str(HERE / "static"), rel)
    if rel in ("sw.js", "manifest.webmanifest"):
        r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/healthz")
def healthz():
    return Response("ok", mimetype="text/plain")


def warm_thumbs():
    """Заранее рисует обложки 100 сценариев пробной страницы (около 15 секунд, один раз — дальше из кэша)."""
    try:
        n = trial_niche()
        if not n or "SP" not in ENG:
            return
        from io import BytesIO
        from PIL import Image
        THUMBS.mkdir(parents=True, exist_ok=True)
        for s in n["scripts"]:
            if (THUMBS / ("%03db.jpg" % s["n"])).exists():
                continue
            ims = ENG["SP"].preview(dict(s.get("render", {}), label=s.get("label", "")), (7.6, 27.8), width=270, seed=1)
            for k, bts in zip(("a", "b"), ims):
                Image.open(BytesIO(bts)).convert("RGB").save(str(THUMBS / ("%03d%s.jpg" % (s["n"], k))), quality=80, optimize=True)
            time.sleep(0.05)
    except Exception as e:
        log("обложки: %s" % e)


def start_workers():
    for _ in range(WORKERS):
        threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=warm_thumbs, daemon=True).start()


start_workers()

if __name__ == "__main__":
    port = int(os.environ.get("PORT") or 8080)
    log("NBS PREMIUM Mobile %s · движки %s · порт %d · данные %s" % (VERSION, PC_VERSION, port, DATA))
    log("ресурсы: память %d МБ, ядер %d, процессов 3D Игр %d, потоков %s" % (MEM_MB, CPUS, GAME_WORKERS, _T))
    try:
        from waitress import serve
        serve(app, host="0.0.0.0", port=port, threads=16)
    except ImportError:
        app.run(host="0.0.0.0", port=port, threaded=True)
