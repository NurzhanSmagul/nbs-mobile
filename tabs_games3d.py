# -*- coding: utf-8 -*-
"""Вкладка «3D Игры» (NBS GAMES 3D внутри программы): 3D-игры, которые сами играются и снимают Shorts 1080×1920.
С версии 8.9.0 сверху стоит библиотека 100 концепций (lib3d.py, lib3d_ui.py): карточки, поиск, избранное, окно предпросмотра.
Движок и игры — в папке games3d. Каждая задача идёт отдельным процессом (games3d/run_job.py), окно не зависает.
Подключается из app.py: tabs_games3d.build(app, page, globals())"""
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog

HERE = Path(__file__).resolve().parent
GDIR = HERE / "games3d"
RUNNER = GDIR / "run_job.py"
NOWIN = 0x08000000 if sys.platform == "win32" else 0
LANGS = [("Русский", "ru"), ("English", "en"), ("Қазақша", "kk")]
MODES = [("Страны (флаги)", "countries"), ("Имена (из комментариев)", "names"), ("Цвета", "colors")]
REGIONS = [("Весь мир", None), ("СНГ", "cis"), ("Европа", "europe"), ("Азия", "asia"), ("Америка", "americas"), ("Африка", "africa")]
QUALITY = [("Full HD 1080×1920 (лучшее)", (1080, 1920, 2)), ("Full HD быстрее", (1080, 1920, 1)), ("Черновик 540×960", (540, 960, 1))]
VOICES = [("Без голоса (субтитры, звуки, музыка)", "none"), ("Google AI Studio (ключ из «Ключи API»)", "google"), ("ElevenLabs (ключ из «Ключи API»)", "elevenlabs")]


def _python():
    exe = sys.executable or "python"
    if sys.platform == "win32" and exe.lower().endswith("pythonw.exe"):
        alt = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(alt):
            exe = alt
    return exe


def run_job(job, on_line, stop_file=None):
    """Запускает задание движка. on_line(tag, text) для каждой строки. Возвращает (ok, данные DONE или текст ошибки)."""
    jf = Path(job["tmp_dir"]) / ("job_%d.json" % int(time.time() * 1000))
    jf.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    p = subprocess.Popen([_python(), str(RUNNER), str(jf)], cwd=str(GDIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         creationflags=NOWIN, env=env)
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
        jf.unlink()
    except Exception:
        pass
    if done is not None:
        return True, done
    return False, err or ("процесс завершился с кодом %s" % p.returncode)


def youtube_comment_names(url_or_id, api_key, use="text", limit=100):
    """Имена для роликов «напиши своё имя»: YouTube Data API v3 (commentThreads.list)."""
    import urllib.request, urllib.parse, html
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", url_or_id)
    vid = m.group(1) if m else url_or_id.strip()
    names, token = [], None
    while len(names) < limit:
        q = {"part": "snippet", "videoId": vid, "maxResults": 100, "order": "time", "textFormat": "plainText", "key": api_key}
        if token:
            q["pageToken"] = token
        with urllib.request.urlopen("https://www.googleapis.com/youtube/v3/commentThreads?" + urllib.parse.urlencode(q), timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        for it in data.get("items", []):
            sn = it["snippet"]["topLevelComment"]["snippet"]
            s = sn.get("authorDisplayName", "").lstrip("@") if use == "author" else " ".join(html.unescape(sn.get("textDisplay", "")).strip().split()[:2])
            s = re.sub(r"[^\w\s\-\.]", "", s, flags=re.UNICODE).strip()[:16]
            if s and s not in names:
                names.append(s)
        token = data.get("nextPageToken")
        if not token:
            break
    return names[:limit]


def build(app, page, G):
    lbl, px, FN = G["lbl"], G["px"], G["FN"]
    RBtn, make_entry, make_text = G["RBtn"], G["make_entry"], G["make_text"]
    MUTED, TEXT, CARD, FIELD, ACCENT, BORDER = G["MUTED"], G["TEXT"], G["CARD"], G["FIELD"], G["ACCENT"], G["BORDER"]
    Stepper = G.get("Stepper")
    inner = app.page_scroll(page)
    root = G["OUT_ROOT"] / "games3d"
    tmp = root / "_tmp"
    for d in (root, tmp):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    sfile = root / "settings.json"
    try:
        ST = json.loads(sfile.read_text(encoding="utf-8"))
    except Exception:
        ST = {}
    lg = app.log
    S = {"games": [], "sel": None, "busy": False, "prog": None, "status": "", "thumbs": [], "stop_file": str(tmp / "STOP"), "last": None, "ui": []}

    def save():
        try:
            sfile.write_text(json.dumps(ST, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def combo(parent, var, values, w):
        return ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=w)

    def btn(parent, text, cmd, var="secondary"):
        b = RBtn(parent, text, cmd, variant=var, height=38, pad=16)
        b.pack(side="left", padx=(0, px(8)))
        return b

    # ---------------- библиотека: 100 концепций (игры, 3D-истории, симуляции, макеты)
    LIB = {}
    try:
        import lib3d_ui

        def lib_pick(part):
            g = next((x for x in S["games"] if part.lower() in (x.get("name_ru") or "").lower()), None)
            if not g:
                return False
            pick(g["id"])
            try:      # прокрутить к настройкам игры
                inner.update_idletasks()
                cvs = inner.master
                cvs.yview_moveto(max(0.0, (c2.winfo_rooty() - inner.winfo_rooty() - px(20)) / max(1, inner.winfo_height())))
            except Exception:
                pass
            return True
        LIB["games100"] = lib3d_ui.build_games(app, inner, G, {"out_root": G["OUT_ROOT"] / "lib3d"})      # 8.10.0: 100 игр · 1000 режимов
        LIB.update(lib3d_ui.build(app, inner, G, {"pick_game": lib_pick, "out_root": G["OUT_ROOT"] / "lib3d"}))
    except Exception as ex:
        lg("3D-библиотека не загрузилась: %s" % str(ex)[:200])

    # ---------------- 1. игры
    c1 = app.section(inner, "7 игр: ролики, которые сами играются",
                     "Выберите игру — программа сама «играет» в 3D и снимает готовый вертикальный ролик 1080×1920 для Shorts / TikTok / Reels: "
                     "хук в начале, таблица мест, имена и флаги участников, подписи комментатора, звуки и музыка, призыв в конце. "
                     "Видеокарта не нужна. Голос комментатора — по ключу Google AI Studio или ElevenLabs из «Ключи API».")
    lbl(c1, "1. Игра", FN.bold).pack(anchor="w")
    grid = tk.Frame(c1, bg=CARD)
    grid.pack(fill="x", pady=(px(6), 0))
    load_lbl = lbl(grid, "Загружаю список игр…", FN.small, MUTED)
    load_lbl.pack(anchor="w")
    cards = {}

    def pick(gid):
        S["sel"] = gid
        for k, (fr, b) in cards.items():
            on = k == gid
            fr.configure(highlightbackground=ACCENT if on else BORDER, highlightthickness=2 if on else 1)
            b.configure(variant="primary" if on else "secondary", text="Выбрано ✓" if on else "Выбрать")
        g = next((x for x in S["games"] if x["id"] == gid), None)
        if not g:
            return
        fmts = [f[1] for f in g["formats"]] or ["—"]
        fmt_cb.configure(values=fmts)
        app.g3_fmt.set(ST.get("fmt_" + gid) if ST.get("fmt_" + gid) in fmts else fmts[0])
        app.g3_dur.set(int(g.get("duration") or 45))
        on_format()
        sel_lbl.configure(text="Выбрана игра: %s  ·  %s" % (g["name_ru"], g["name"]))
        ST["game"] = gid

    def fill_games(lst):
        for w in grid.winfo_children():
            w.destroy()
        S["games"] = lst
        if not lst:
            lbl(grid, "Игры не найдены.", FN.small, MUTED).grid(row=0, column=0, sticky="w")
            return
        for i, g in enumerate(lst):
            fr = tk.Frame(grid, bg=FIELD, highlightthickness=1, highlightbackground=BORDER)
            fr.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0, px(10)), pady=(0, px(10)))
            fi = tk.Frame(fr, bg=FIELD)
            fi.pack(fill="both", expand=True, padx=px(14), pady=px(12))
            t = lbl(fi, g["name_ru"], FN.h3)
            t.configure(bg=FIELD)
            t.pack(anchor="w")
            d = lbl(fi, g.get("desc_ru") or "", FN.small, MUTED, wraplength=px(300), justify="left")
            d.configure(bg=FIELD)
            d.pack(anchor="w", pady=(px(4), px(6)))
            f2 = lbl(fi, "Форматы: " + ", ".join(f[1] for f in g["formats"]), FN.tiny, MUTED, wraplength=px(300), justify="left")
            f2.configure(bg=FIELD)
            f2.pack(anchor="w", pady=(0, px(8)))
            b = RBtn(fi, "Выбрать", lambda k=g["id"]: pick(k), variant="secondary", height=34, pad=14)
            b.pack(anchor="w")
            cards[g["id"]] = (fr, b)
        for c in range(3):
            grid.columnconfigure(c, weight=1, uniform="g3")
        pick(ST.get("game") if any(x["id"] == ST.get("game") for x in lst) else lst[0]["id"])

    # ---------------- 2. настройки ролика
    c2 = app.section(inner, "2. Настройки ролика")
    sel_lbl = lbl(c2, "Сначала выберите игру", FN.bold)
    sel_lbl.pack(anchor="w", pady=(0, px(8)))
    app.g3_fmt = tk.StringVar()
    app.g3_lang = tk.StringVar(value=ST.get("lang", LANGS[0][0]))
    app.g3_mode = tk.StringVar(value=MODES[0][0])
    app.g3_region = tk.StringVar(value=ST.get("region", REGIONS[0][0]))
    app.g3_count = tk.IntVar(value=12)
    app.g3_dur = tk.IntVar(value=45)
    app.g3_seed = tk.StringVar(value=str(random.randint(1, 99999)))
    app.g3_q = tk.StringVar(value=ST.get("quality", QUALITY[0][0]))
    app.g3_voice = tk.StringVar(value=ST.get("voice", VOICES[0][0]))
    app.g3_music = tk.StringVar(value="")

    def row(parent):
        r_ = tk.Frame(parent, bg=CARD)
        r_.pack(fill="x", pady=(0, px(8)))
        return r_

    def field(r_, text):
        lbl(r_, text, FN.small, MUTED).pack(side="left", padx=(0, px(6)))

    r = row(c2)
    field(r, "Формат")
    fmt_cb = combo(r, app.g3_fmt, [], 34)
    fmt_cb.pack(side="left", padx=(0, px(16)))
    fmt_cb.bind("<<ComboboxSelected>>", lambda e: on_format())
    field(r, "Язык ролика")
    combo(r, app.g3_lang, [x[0] for x in LANGS], 10).pack(side="left")
    r = row(c2)
    field(r, "Участники")
    combo(r, app.g3_mode, [x[0] for x in MODES], 24).pack(side="left", padx=(0, px(16)))
    field(r, "Регион стран")
    combo(r, app.g3_region, [x[0] for x in REGIONS], 10).pack(side="left")
    r = row(c2)
    field(r, "Количество")
    if Stepper:
        Stepper(r, app.g3_count, 2, 40).pack(side="left", padx=(0, px(16)))
    else:
        ttk.Spinbox(r, from_=2, to=40, textvariable=app.g3_count, width=5).pack(side="left", padx=(0, px(16)))
    field(r, "Длительность, с")
    if Stepper:
        Stepper(r, app.g3_dur, 15, 180, step=5).pack(side="left")
    else:
        ttk.Spinbox(r, from_=15, to=180, increment=5, textvariable=app.g3_dur, width=5).pack(side="left")
    r = row(c2)
    field(r, "Сюжет №")
    e = make_entry(r)
    e.configure(textvariable=app.g3_seed, width=9)
    e.pack(side="left", ipady=px(3), padx=(0, px(8)))
    btn(r, "Другой сюжет", lambda: app.g3_seed.set(str(random.randint(1, 99999))), "ghost")
    field(r, "Качество")
    combo(r, app.g3_q, [x[0] for x in QUALITY], 26).pack(side="left")
    r = row(c2)
    field(r, "Голос комментатора")
    combo(r, app.g3_voice, [x[0] for x in VOICES], 40).pack(side="left")
    r = row(c2)
    field(r, "Своя музыка (необязательно)")
    e = make_entry(r)
    e.configure(textvariable=app.g3_music, width=44)
    e.pack(side="left", ipady=px(3), padx=(0, px(8)))

    def pick_music():
        p_ = filedialog.askopenfilename(filetypes=[("Аудио", "*.mp3 *.wav *.m4a *.ogg"), ("Все файлы", "*.*")])
        if p_:
            app.g3_music.set(p_)
    btn(r, "Выбрать…", pick_music, "ghost")

    def on_format():
        g = next((x for x in S["games"] if x["id"] == S["sel"]), None)
        if not g:
            return
        fc = next((f[2] for f in g["formats"] if f[1] == app.g3_fmt.get()), {})
        inv = {b_: a_ for a_, b_ in MODES}
        if fc.get("participant_mode") in inv:
            app.g3_mode.set(inv[fc["participant_mode"]])
        if fc.get("count"):
            app.g3_count.set(int(fc["count"]))
        d_ = fc.get("duration") or g.get("duration")
        if d_:
            app.g3_dur.set(int(d_))

    # ---------------- 3. участники вручную / из комментариев
    c3 = app.section(inner, "3. Участники вручную или из комментариев (необязательно)",
                     "Через запятую или с новой строки. Страны — кодами: KZ, TR, US… Пусто — программа выберет сама. "
                     "Имена из комментариев: вставьте ссылку на свой ролик и ключ YouTube Data API.")
    names_txt = make_text(c3, 3)
    names_txt.pack(fill="x", pady=(0, px(8)))
    r = row(c3)
    field(r, "Ссылка на ролик")
    app.g3_yt = tk.StringVar(value=ST.get("yt_url", ""))
    e = make_entry(r)
    e.configure(textvariable=app.g3_yt, width=40)
    e.pack(side="left", ipady=px(3), padx=(0, px(10)))
    field(r, "Ключ YouTube Data API")
    app.g3_ytkey = tk.StringVar(value=ST.get("yt_key", ""))
    e = make_entry(r, show="•")
    e.configure(textvariable=app.g3_ytkey, width=22)
    e.pack(side="left", ipady=px(3))
    r = row(c3)
    app.g3_ytuse = tk.StringVar(value="text")
    for t_, v_ in (("текст комментария", "text"), ("ник автора", "author")):
        tk.Radiobutton(r, text=t_, variable=app.g3_ytuse, value=v_, bg=CARD, fg=TEXT, selectcolor=FIELD, activebackground=CARD,
                       activeforeground=TEXT, font=FN.small).pack(side="left", padx=(0, px(10)))

    def fetch_names():
        key, url = app.g3_ytkey.get().strip(), app.g3_yt.get().strip()
        if not key or not url:
            return messagebox.showinfo("3D Игры", "Нужны ссылка на ролик и ключ YouTube Data API.")
        ST.update(yt_key=key, yt_url=url)
        save()
        n_ = int(app.g3_count.get())

        def work():
            try:
                return youtube_comment_names(url, key, app.g3_ytuse.get(), limit=n_ * 3)
            except Exception as ex:
                return "ERR:" + str(ex)

        def done(names):
            if isinstance(names, str):
                return messagebox.showerror("3D Игры", "Не получилось взять комментарии: " + names[4:][:300])
            if not names:
                return messagebox.showinfo("3D Игры", "Комментарии не найдены.")
            names_txt.delete("1.0", "end")
            names_txt.insert("1.0", "\n".join(names[:n_]))
            app.g3_mode.set(MODES[1][0])
            lg("3D Игры: имён из комментариев — %d" % len(names))
        app.bg(work, done)
    btn(r, "Взять имена из комментариев", fetch_names, "secondary")

    # ---------------- 4. превью и съёмка
    c4 = app.section(inner, "4. Превью и съёмка",
                     "«Превью» — 6 кадров за несколько секунд (не нравится — «Другой сюжет»). «Снять ролик» — готовый MP4 в папке 3D Игры; "
                     "на обычном компьютере 2–6 минут. «Пакет» — сразу несколько роликов с разными сюжетами.")
    r = row(c4)
    app.g3_batch = tk.IntVar(value=5)
    prog = lbl(c4, "", FN.small, MUTED)
    thumbs = tk.Frame(c4, bg=CARD)

    def cfg_now():
        if not S["sel"]:
            raise RuntimeError("Сначала выберите игру.")
        g = next(x for x in S["games"] if x["id"] == S["sel"])
        fmt = next((f[0] for f in g["formats"] if f[1] == app.g3_fmt.get()), None)
        try:
            seed = int(app.g3_seed.get().strip() or 1)
        except ValueError:
            seed = abs(hash(app.g3_seed.get())) % 99999
        cfg = {"format": fmt, "lang": dict(LANGS).get(app.g3_lang.get(), "ru"), "seed": seed, "duration": float(app.g3_dur.get()),
               "count": int(app.g3_count.get()), "participant_mode": dict(MODES).get(app.g3_mode.get(), "countries"),
               "region": dict(REGIONS).get(app.g3_region.get())}
        raw = names_txt.get("1.0", "end").strip()
        if raw:
            items = [x.strip() for x in re.split(r"[,\n;]+", raw) if x.strip()]
            cfg["participants"] = [x.upper() if (len(x) == 2 and x.isalpha() and cfg["participant_mode"] == "countries") else x for x in items]
        ST.update(lang=app.g3_lang.get(), region=app.g3_region.get(), quality=app.g3_q.get(), voice=app.g3_voice.get())
        ST["fmt_" + S["sel"]] = app.g3_fmt.get()
        save()
        return S["sel"], cfg

    def voice_cfg():
        prov = dict(VOICES).get(app.g3_voice.get(), "none")
        key = ""
        try:
            key = (app.gkey.get() if prov == "google" else app.ekey.get() if prov == "elevenlabs" else "").strip()
        except Exception:
            pass
        if prov != "none" and not key:
            lg("3D Игры: для голоса нет ключа в «Ключи API» — ролик будет без голоса")
            prov = "none"
        return {"provider": prov, "api_key": key}

    def set_busy(b):
        S["busy"] = b
        for w in S["ui"]:
            try:
                w.configure(state="disabled" if b else "normal")
            except Exception:
                pass

    def poll():
        p_ = S["prog"]
        if p_ is not None:
            prog.configure(text=p_)
        if S["busy"]:
            app.after(400, poll)

    def start(job_list, label):
        if S["busy"]:
            return
        try:
            os.remove(S["stop_file"])
        except Exception:
            pass
        set_busy(True)
        S["prog"] = label
        poll()

        def work():
            results = []
            for i, (kind, gid, cfg, extra) in enumerate(job_list):
                if os.path.exists(S["stop_file"]):
                    break
                pre = ("ролик %d из %d: " % (i + 1, len(job_list))) if len(job_list) > 1 else ""
                job = dict(extra, kind=kind, game=gid, cfg=cfg, tmp_dir=str(tmp), stop_file=S["stop_file"])

                def on_line(tag, text, pre=pre):
                    if tag == "PROG":
                        try:
                            S["prog"] = "%sснимаю: %d%%" % (pre, int(float(text) * 100))
                        except Exception:
                            pass
                    else:
                        lg("3D Игры: " + text)
                        S["prog"] = pre + text[:120]
                ok, data = run_job(job, on_line, S["stop_file"])
                results.append((kind, ok, data, extra))
                if not ok:
                    break
            return results

        def done(results):
            set_busy(False)
            S["prog"] = None
            if not results:
                prog.configure(text="Остановлено.")
                return
            kind, ok, data, extra = results[-1]
            if not ok:
                prog.configure(text="Не получилось: %s" % str(data)[:200])
                lg("ОШИБКА: 3D Игры: %s" % data)
                return
            if kind == "preview":
                show_thumbs(data.get("paths") or [])
                prog.configure(text="Превью готово (%.0f с ролика). Нажмите на кадр, чтобы открыть крупно." % data.get("duration", 0))
                return
            vids = [d for k_, o_, d, e_ in results if o_ and k_ == "video" and not d.get("stopped")]
            if not vids:
                prog.configure(text="Остановлено.")
                return
            last = vids[-1]
            S["last"] = last.get("path")
            probs = last.get("problems") or []
            msg = "Готово: %d ролик(ов). Последний: %s (%.0f с)" % (len(vids), Path(last["path"]).name, last.get("duration", 0))
            if probs:
                msg += "  ·  автопроверка: " + ", ".join("%s %.1f с" % (p_[0], p_[1]) for p_ in probs)
            prog.configure(text=msg)
            for v in vids:
                lg("ГОТОВО: 3D Игры — %s" % v["path"])
            G["open_path"](root)
        app.bg(work, done)

    def show_thumbs(paths):
        from PIL import Image, ImageTk
        for w in thumbs.winfo_children():
            w.destroy()
        S["thumbs"] = []
        for p_ in paths:
            try:
                im = Image.open(p_)
                im.thumbnail((px(130), px(232)))
                ph = ImageTk.PhotoImage(im)
            except Exception:
                continue
            S["thumbs"].append(ph)
            b = tk.Label(thumbs, image=ph, bg=CARD, cursor="hand2", bd=0)
            b.bind("<Button-1>", lambda e, pp=p_: G["open_path"](pp))
            b.pack(side="left", padx=(0, px(6)))

    def do_preview():
        try:
            gid, cfg = cfg_now()
        except Exception as ex:
            return messagebox.showinfo("3D Игры", str(ex))
        start([("preview", gid, cfg, {"out_dir": str(root / "_preview"), "scale": 0.34})], "готовлю превью…")

    def video_job(gid, cfg):
        W, H, ss = dict(QUALITY).get(app.g3_q.get(), (1080, 1920, 2))
        name = "%s_%s_%s_%d.mp4" % (gid, cfg.get("format") or "video", cfg["lang"], cfg["seed"])
        return ("video", gid, cfg, {"out": str(root / name), "W": W, "H": H, "ssaa": ss, "voice": voice_cfg(),
                                    "music": app.g3_music.get().strip() or None})

    def do_video():
        try:
            gid, cfg = cfg_now()
        except Exception as ex:
            return messagebox.showinfo("3D Игры", str(ex))
        start([video_job(gid, cfg)], "запуск…")

    def do_batch():
        try:
            gid, cfg = cfg_now()
        except Exception as ex:
            return messagebox.showinfo("3D Игры", str(ex))
        g = next(x for x in S["games"] if x["id"] == gid)
        fmts = [f[0] for f in g["formats"]] or [cfg.get("format")]
        jobs = []
        for i in range(max(1, int(app.g3_batch.get()))):
            c = dict(cfg, seed=random.randint(1, 999999), format=fmts[i % len(fmts)])
            fc = next((f[2] for f in g["formats"] if f[0] == c["format"]), {})
            for k in ("participant_mode", "count", "duration"):
                if fc.get(k) and not cfg.get("participants"):
                    c[k] = fc[k]
            jobs.append(video_job(gid, c))
        start(jobs, "пакет: %d роликов…" % len(jobs))

    def do_stop():
        if S["busy"]:
            try:
                Path(S["stop_file"]).write_text("stop", encoding="utf-8")
            except Exception:
                pass
            prog.configure(text="Останавливаю… (текущий кусок дорисуется)")
    S["ui"] = [btn(r, "Превью кадров", do_preview, "secondary"), btn(r, "Снять ролик", do_video, "primary")]
    btn(r, "Стоп", do_stop, "ghost")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
    r = row(c4)
    field(r, "Пакет: сколько роликов")
    if Stepper:
        Stepper(r, app.g3_batch, 1, 50).pack(side="left", padx=(0, px(12)))
    else:
        ttk.Spinbox(r, from_=1, to=50, textvariable=app.g3_batch, width=5).pack(side="left", padx=(0, px(12)))
    S["ui"].append(btn(r, "Снять пакет (форматы по очереди)", do_batch, "secondary"))
    prog.pack(anchor="w", pady=(px(4), px(8)))
    thumbs.pack(fill="x")

    # ---------------- список игр — в фоне (заодно проверяется, что движок запускается)
    def load_list():
        def work():
            try:
                return run_job({"kind": "list", "tmp_dir": str(tmp)}, lambda t_, x_: lg("3D Игры: " + x_))
            except Exception as ex:
                return False, str(ex)

        def done(res):
            ok, data = res
            if ok and isinstance(data, list):
                fill_games(data)
            else:
                load_lbl.configure(text="Движок 3D Игр не запустился: %s\nПереустановите программу (нужны numpy, Pillow, opencv-python-headless)." % str(data)[:300])
                lg("ОШИБКА: 3D Игры: %s" % data)
        app.bg(work, done)
    app.after(1500, load_list)
