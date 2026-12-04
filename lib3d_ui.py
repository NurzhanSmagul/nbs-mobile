# -*- coding: utf-8 -*-
"""Интерфейс библиотеки вкладки «3D Игры»: карточки 100 концепций (поиск, категории, избранное, недавние) и окно концепции
с предпросмотром (кадры считает 3D-движок программы в фоне: пауза, шкала времени, сцены, поворот/зум/высота камеры, скорость, качество, полный экран)."""
import base64
import io
import os
import random
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import lib3d as L

HERE = os.path.dirname(os.path.abspath(__file__))
PREV = os.path.join(HERE, "lib3d_previews")
QUAL = [("Черновик (быстро)", 0.25), ("Среднее", 0.4), ("Высокое (медленно)", 0.6)]
SPEEDS = [("0.25×", 0.25), ("0.5×", 0.5), ("1×", 1.0), ("2×", 2.0)]
FMTS = [("Вертикально 9:16 (Shorts)", "9x16"), ("Горизонтально 16:9", "16x9")]
VOICES = [("Без голоса: субтитры + музыка", "none"), ("Голос компьютера (бесплатно)", "system"), ("Google AI Studio (ключ из «Ключи API»)", "google"), ("ElevenLabs (ключ из «Ключи API»)", "eleven")]
OK_COL, SOON_COL = "#4CC38A", "#9A9AA5"


class Previewer:
    """Один невидимый браузер с 3D-сценой в своём потоке. Окно просит кадр (время и камера), поток отдаёт JPEG. Лишние запросы пропускаются."""

    def __init__(self, mode, data, fmt, k):
        self.mode, self.data, self.fmt, self.k = mode, data, fmt, k
        self.lock = threading.Lock()
        self.ev = threading.Event()
        self.req = self.res = self.err = None
        self.alive, self.ready, self.dur, self.cuts = True, False, 0.0, []
        threading.Thread(target=self._run, daemon=True).start()

    def ask(self, t, yaw, zoom, pitch):
        with self.lock:
            self.req = (float(t), float(yaw), float(zoom), float(pitch))
        self.ev.set()

    def take(self):
        with self.lock:
            r, self.res = self.res, None
        return r

    def close(self):
        self.alive = False
        self.ev.set()

    def _run(self):
        try:
            from playwright.sync_api import sync_playwright
            w, h = L.SIZES.get(self.fmt, L.SIZES["9x16"])
            with sync_playwright() as pw:
                if self.mode == "story":
                    import toon_engine as TE
                    b, page, _e = TE._page(pw, self.data, self.k)
                    self.dur = float(self.data["dur"])
                    self.cuts = [s["t0"] for s in self.data["shots"]]
                    js = "a => { setCam(a[1], a[2], a[3]); return frame(a[0]); }"
                else:
                    b, page, _e = L.gl_page(pw, w * self.k, h * self.k)
                    if self.mode == "sim":
                        self.dur = float(page.evaluate("a => simInit(a[0], a[1], a[2])", list(self.data)) or 0)
                        js = "a => { setCam(a[1], a[2], a[3]); return simFrame(a[0]); }"
                    else:
                        self.dur = 12.0
                        page.evaluate("s => { window.SPEC = s; }", self.data)
                        js = "a => { setCam(a[1] + a[0] * 0.5236, a[2], a[3] * 0.4); return thumb3d(window.SPEC, a[0]); }"
                try:
                    self.ready = True
                    while self.alive:
                        self.ev.wait(0.5)
                        with self.lock:
                            r, self.req = self.req, None
                            self.ev.clear()
                        if not r or not self.alive:
                            continue
                        d = page.evaluate(js, list(r))
                        with self.lock:
                            self.res = (r[0], base64.b64decode(d.split(",", 1)[1]))
                finally:
                    b.close()
        except Exception as e:
            self.err = str(e).splitlines()[0][:220] if str(e) else "неизвестная ошибка"


def _thumb(num, size):
    from PIL import Image, ImageTk
    im = Image.open(os.path.join(PREV, "%03d.jpg" % num))
    im.thumbnail(size)
    return ImageTk.PhotoImage(im)


def build(app, parent, G, hooks):
    """Раздел «Библиотека». hooks: pick_game(часть названия) -> bool, out_root (Path)."""
    lbl, px, FN, RBtn, make_entry = G["lbl"], G["px"], G["FN"], G["RBtn"], G["make_entry"]
    MUTED, TEXT, CARD, FIELD, ACCENT, BORDER = G["MUTED"], G["TEXT"], G["CARD"], G["FIELD"], G["ACCENT"], G["BORDER"]
    n_ready = sum(1 for c in L.LIB if c["kind"] != "soon")
    sec = app.section(parent, "Библиотека: 100 концепций 3D-роликов",
                      "10 категорий по 10 концепций, у каждой своя 3D-сцена. Сейчас снимают ролики %d из 100: игры, 3D-истории и симуляции. "
                      "Остальные помечены «В разработке» — у них пока работает только 3D-макет сцены (его можно вращать), ролик они не снимают." % n_ready)
    st = {"cat": None, "page": 0, "imgs": [], "chips": {}}
    app.lb_q = tk.StringVar()
    app.lb_flt = tk.StringVar(value="Все")
    app.lb_sort = tk.StringVar(value="По порядку")
    r = tk.Frame(sec, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Поиск", FN.small, MUTED).pack(side="left")
    e = make_entry(r)
    e.configure(textvariable=app.lb_q, width=26)
    e.pack(side="left", padx=(px(6), px(12)), ipady=px(5))
    lbl(r, "Показать", FN.small, MUTED).pack(side="left")
    c1 = ttk.Combobox(r, textvariable=app.lb_flt, values=["Все", "Готовые", "Избранное", "Недавние"], state="readonly", width=12)
    c1.pack(side="left", padx=(px(6), px(12)))
    lbl(r, "Порядок", FN.small, MUTED).pack(side="left")
    c2 = ttk.Combobox(r, textvariable=app.lb_sort, values=["По порядку", "Сначала готовые", "Часто используемые", "Недавние"], state="readonly", width=20)
    c2.pack(side="left", padx=(px(6), px(12)))
    count = lbl(r, "", FN.small, MUTED)
    count.pack(side="left")
    chips = tk.Frame(sec, bg=CARD)
    chips.pack(fill="x", pady=(px(10), px(4)))
    grid = tk.Frame(sec, bg=CARD)
    grid.pack(fill="x", pady=(px(6), 0))
    pager = tk.Frame(sec, bg=CARD)
    pager.pack(fill="x", pady=(px(4), 0))
    note = lbl(sec, "", FN.small, MUTED, wraplength=px(900), justify="left")
    note.pack(anchor="w", pady=(px(6), 0))
    PER, COLS = 10, 5

    def set_cat(ci):
        st["cat"], st["page"] = ci, 0
        for k, b in st["chips"].items():
            b.configure(variant="primary" if k == ci else "chip")
        refill()

    rows = [tk.Frame(chips, bg=CARD), tk.Frame(chips, bg=CARD)]
    for rw in rows:
        rw.pack(fill="x", pady=(0, px(6)))
    for i, (ci, name) in enumerate([(None, "Все 100")] + list(enumerate(L.CATS))):
        b = RBtn(rows[0 if i < 6 else 1], name, lambda k=ci: set_cat(k), variant="primary" if ci is None else "chip", height=32, pad=12)
        b.pack(side="left", padx=(0, px(6)))
        st["chips"][ci] = b

    def open_c(c):
        if c["kind"] == "game":
            L.used(c["id"])
            ok = hooks["pick_game"](c["game"])
            note.configure(text=("Выбрана игра «%s». Настройки и съёмка — ниже, разделы 2–4." % c["name"]) if ok else "Игра «%s» не найдена в списке игр (список ещё загружается?)." % c["name"])
            return
        if c["kind"] != "soon":
            L.used(c["id"])
        old = st.get("studio")
        if old and not old["state"]["closed"]:
            if old["state"]["busy"]:
                note.configure(text="Сначала дождитесь конца съёмки в открытом окне концепции (или нажмите там «Стоп»).")
                return
            old["close"]()      # одно окно концепции за раз: у каждого свой 3D-движок в фоне
        st["studio"] = open_studio(app, G, c, hooks)

    def fav(c, b):
        on = L.toggle_fav(c["id"])
        b.configure(text="★" if on else "☆")
        if app.lb_flt.get() == "Избранное":
            refill()

    def refill(*_a):
        for w in grid.winfo_children():
            w.destroy()
        for w in pager.winfo_children():
            w.destroy()
        st["imgs"] = []
        lst = L.search(app.lb_q.get(), st["cat"], app.lb_flt.get(), app.lb_sort.get())
        pages = max(1, (len(lst) + PER - 1) // PER)
        st["page"] = min(st["page"], pages - 1)
        fv = L.favs()
        count.configure(text="Найдено: %d  ·  готовых: %d" % (len(lst), sum(1 for c in lst if c["kind"] != "soon")))
        if not lst:
            lbl(grid, "Ничего не найдено. Измените поиск или фильтр.", FN.small, MUTED).grid(row=0, column=0, sticky="w")
        for i, c in enumerate(lst[st["page"] * PER:(st["page"] + 1) * PER]):
            fr = tk.Frame(grid, bg=FIELD, highlightthickness=1, highlightbackground=BORDER)
            fr.grid(row=i // COLS, column=i % COLS, sticky="nsew", padx=(0, px(8)), pady=(0, px(8)))
            try:
                ph = _thumb(c["num"], (px(190), px(127)))
                st["imgs"].append(ph)
                im = tk.Label(fr, image=ph, bg=FIELD, cursor="hand2")
            except Exception:
                im = tk.Label(fr, text="нет картинки", bg=FIELD, fg=MUTED, height=6, cursor="hand2")
            im.pack(padx=px(6), pady=(px(6), 0))
            im.bind("<Button-1>", lambda _e, cc=c: open_c(cc))
            fi = tk.Frame(fr, bg=FIELD)
            fi.pack(fill="both", expand=True, padx=px(8), pady=px(6))
            t = lbl(fi, "%d · %s" % (c["num"], c["name"]), FN.bold, wraplength=px(185), justify="left")
            t.pack(anchor="w")
            s = lbl(fi, L.STATUS[c["kind"]], FN.tiny, SOON_COL if c["kind"] == "soon" else OK_COL)
            s.pack(anchor="w")
            d = lbl(fi, c["desc"] + " " + c["mech"], FN.tiny, MUTED, wraplength=px(185), justify="left")
            d.pack(anchor="w", pady=(px(2), px(4)))
            f2 = lbl(fi, "Форматы: " + L.FORMATS[c["kind"]], FN.tiny, MUTED, wraplength=px(185), justify="left")
            f2.pack(anchor="w", pady=(0, px(6)))
            br = tk.Frame(fi, bg=FIELD)
            br.pack(anchor="w")
            RBtn(br, {"game": "Выбрать игру", "story": "Открыть", "sim": "Открыть", "soon": "3D-макет"}[c["kind"]], lambda cc=c: open_c(cc),
                 variant="secondary" if c["kind"] == "soon" else "primary", height=30, pad=12).pack(side="left")
            fb = RBtn(br, "★" if c["id"] in fv else "☆", None, variant="ghost", height=30, pad=8)
            fb.configure(command=lambda cc=c, bb=fb: fav(cc, bb))
            fb.pack(side="left", padx=(px(4), 0))
        for k in range(COLS):
            grid.columnconfigure(k, weight=1, uniform="lb3")
        if pages > 1:
            def go(dp):
                st["page"] = max(0, min(pages - 1, st["page"] + dp))
                refill()
            RBtn(pager, "◀ Назад", lambda: go(-1), variant="ghost", height=30, pad=10).pack(side="left")
            lbl(pager, "Страница %d из %d" % (st["page"] + 1, pages), FN.small, MUTED).pack(side="left", padx=px(8))
            RBtn(pager, "Дальше ▶", lambda: go(1), variant="ghost", height=30, pad=10).pack(side="left")

    def on_filter(*_a):
        st["page"] = 0
        refill()
    app.lb_q.trace_add("write", on_filter)
    c1.bind("<<ComboboxSelected>>", on_filter)
    c2.bind("<<ComboboxSelected>>", on_filter)
    refill()
    return {"refill": refill, "open": open_c, "set_cat": set_cat, "state": st}


def open_studio(app, G, c, hooks):
    """Окно концепции: предпросмотр слева, настройки и съёмка справа."""
    lbl, px, FN, RBtn, make_entry, make_text = G["lbl"], G["px"], G["FN"], G["RBtn"], G["make_entry"], G["make_text"]
    MUTED, TEXT, CARD, FIELD, ACCENT, BORDER = G["MUTED"], G["TEXT"], G["CARD"], G["FIELD"], G["ACCENT"], G["BORDER"]
    kind = c["kind"]
    root = hooks["out_root"]
    win = tk.Toplevel(app)
    win.title("%d · %s — %s" % (c["num"], c["name"], L.STATUS[kind]))
    try:
        win.geometry("%dx%d" % (min(1240, win.winfo_screenwidth() - 40), min(860, win.winfo_screenheight() - 90)))
    except Exception:
        win.geometry("1240x860")
    win.configure(bg=CARD)
    st = {"pv": None, "t": 0.0, "play": False, "last": time.time(), "dirty": True, "wait": False, "img": None, "full": False, "busy": False, "stop": False,
          "prog": None, "var": 1, "closed": False, "seed": random.randint(1, 9999), "box": (px(405), px(720))}
    left = tk.Frame(win, bg=CARD)
    left.pack(side="left", fill="both", expand=True, padx=(px(14), px(8)), pady=px(12))
    right = tk.Frame(win, bg=CARD, width=px(470))
    right.pack(side="right", fill="y", padx=(px(8), px(14)), pady=px(12))
    right.pack_propagate(False)

    # ------------------------------------------------------------ предпросмотр
    ctrl = tk.Frame(left, bg=CARD)      # панель управления прижата к низу и видна на любом экране
    ctrl.pack(side="bottom", fill="x")
    view = tk.Label(left, bg="#000000", fg=MUTED, text="Запускаю 3D-движок…", font=FN.small)
    view.pack(side="top", fill="both", expand=True)
    info = lbl(ctrl, "", FN.tiny, MUTED, wraplength=px(700), justify="left")
    info.pack(anchor="w", pady=(px(4), 0))
    v_t, v_yaw, v_zoom, v_pit = tk.DoubleVar(value=0.0), tk.DoubleVar(value=0.0), tk.DoubleVar(value=1.0), tk.DoubleVar(value=0.0)
    v_speed, v_qual = tk.StringVar(value="1×"), tk.StringVar(value=QUAL[0][0])
    v_fmt = tk.StringVar(value=FMTS[0][0])

    def scale(parent, var, a, b, res, cmd, length=240):
        s = tk.Scale(parent, variable=var, from_=a, to=b, resolution=res, orient="horizontal", showvalue=False, length=px(length), command=cmd,
                     bg=CARD, fg=TEXT, troughcolor=FIELD, highlightthickness=0, bd=0, sliderrelief="flat", activebackground=ACCENT)
        return s

    def touch(*_a):
        st["dirty"] = True

    def seek(v=None):
        st["t"] = float(v_t.get())
        st["dirty"] = True
    r1 = tk.Frame(ctrl, bg=CARD)
    r1.pack(fill="x", pady=(px(6), 0))
    tl = scale(r1, v_t, 0, 12, 0.05, seek, 520)
    tl.pack(side="left", fill="x", expand=True)
    tlab = lbl(r1, "0.0 / 0.0 с", FN.small, MUTED)
    tlab.pack(side="left", padx=(px(8), 0))
    r2 = tk.Frame(ctrl, bg=CARD)
    r2.pack(fill="x", pady=(px(6), 0))

    def play():
        st["play"] = not st["play"]
        st["last"] = time.time()
        if st["play"] and st["pv"] and st["t"] >= st["pv"].dur - 0.05:
            st["t"] = 0.0
        bplay.configure(text="Пауза" if st["play"] else "▶ Играть")
        st["dirty"] = True

    def restart():
        st["t"] = 0.0
        v_t.set(0.0)
        st["dirty"] = True

    def scene(d):
        pv = st["pv"]
        cuts = (pv.cuts if pv else None) or [0.0]
        cur = max([i for i, x in enumerate(cuts) if x <= st["t"] + 0.02] or [0])
        st["t"] = cuts[max(0, min(len(cuts) - 1, cur + d))] + 0.01
        v_t.set(st["t"])
        st["dirty"] = True

    def full():
        st["full"] = not st["full"]
        try:
            win.attributes("-fullscreen", st["full"])
        except Exception:
            pass
        if st["full"]:
            right.pack_forget()
        else:
            right.pack(side="right", fill="y", padx=(px(8), px(14)), pady=px(12))
        st["dirty"] = True

    def cam_reset():
        v_yaw.set(0.0); v_zoom.set(1.0); v_pit.set(0.0)
        st["dirty"] = True
    bplay = RBtn(r2, "▶ Играть", play, variant="primary", height=34, pad=14)
    bplay.pack(side="left", padx=(0, px(6)))
    RBtn(r2, "Сначала", restart, variant="secondary", height=34, pad=12).pack(side="left", padx=(0, px(6)))
    if kind == "story":
        RBtn(r2, "◀ Сцена", lambda: scene(-1), variant="secondary", height=34, pad=12).pack(side="left", padx=(0, px(6)))
        RBtn(r2, "Сцена ▶", lambda: scene(1), variant="secondary", height=34, pad=12).pack(side="left", padx=(0, px(6)))
    RBtn(r2, "Весь экран", full, variant="secondary", height=34, pad=12).pack(side="left", padx=(0, px(6)))
    lbl(r2, "Скорость", FN.tiny, MUTED).pack(side="left", padx=(px(6), px(4)))
    ttk.Combobox(r2, textvariable=v_speed, values=[s[0] for s in SPEEDS], state="readonly", width=6).pack(side="left")
    lbl(r2, "Качество", FN.tiny, MUTED).pack(side="left", padx=(px(8), px(4)))
    cq = ttk.Combobox(r2, textvariable=v_qual, values=[q[0] for q in QUAL], state="readonly", width=18)
    cq.pack(side="left")
    r3 = tk.Frame(ctrl, bg=CARD)
    r3.pack(fill="x", pady=(px(6), 0))
    lbl(r3, "Камера: поворот", FN.tiny, MUTED).pack(side="left")
    scale(r3, v_yaw, -3.14, 3.14, 0.02, touch, 170).pack(side="left", padx=(px(4), px(8)))
    lbl(r3, "зум", FN.tiny, MUTED).pack(side="left")
    scale(r3, v_zoom, 0.5, 2.5, 0.02, touch, 120).pack(side="left", padx=(px(4), px(8)))
    lbl(r3, "высота", FN.tiny, MUTED).pack(side="left")
    scale(r3, v_pit, -0.3, 0.8, 0.01, touch, 120).pack(side="left", padx=(px(4), px(8)))
    RBtn(r3, "Сброс", cam_reset, variant="ghost", height=30, pad=10).pack(side="left")

    def drag0(e):
        st["drag"] = (e.x, e.y, v_yaw.get(), v_pit.get())

    def drag(e):
        if st.get("drag"):
            x0, y0, a0, p0 = st["drag"]
            v_yaw.set(max(-3.14, min(3.14, a0 - (e.x - x0) * 0.01)))
            v_pit.set(max(-0.3, min(0.8, p0 + (e.y - y0) * 0.004)))
            st["dirty"] = True

    def wheel(e):
        try:      # зум только когда мышь над картинкой (в Windows колесо приходит окну с фокусом)
            if win.winfo_containing(e.x_root, e.y_root) is not view:
                return
        except Exception:
            pass
        d = e.delta if getattr(e, "delta", 0) else (120 if getattr(e, "num", 0) == 4 else -120)
        v_zoom.set(max(0.5, min(2.5, v_zoom.get() * (1.1 if d > 0 else 0.91))))
        st["dirty"] = True
    view.bind("<Button-1>", drag0)
    view.bind("<B1-Motion>", drag)
    win.bind("<MouseWheel>", wheel)
    win.bind("<Button-4>", wheel)
    win.bind("<Button-5>", wheel)

    # ------------------------------------------------------------ настройки
    lbl(right, "%d · %s" % (c["num"], c["name"]), FN.h2, wraplength=px(450), justify="left").pack(anchor="w")
    lbl(right, "%s  ·  %s" % (c.get("cat_name") or L.CATS[c["cat"]], L.STATUS[kind]), FN.small, SOON_COL if kind == "soon" else OK_COL).pack(anchor="w")
    lbl(right, c["desc"] + " " + c["mech"], FN.small, MUTED, wraplength=px(450), justify="left").pack(anchor="w", pady=(px(4), px(10)))
    v_style, v_res, v_fps, v_voice, v_title, v_lang = tk.StringVar(), tk.StringVar(value="1080p"), tk.StringVar(value="30"), tk.StringVar(value=VOICES[0][0]), tk.StringVar(), tk.StringVar(value="Русский")
    opts = {}
    modes = c.get("modes") or []
    v_mode = tk.StringVar(value=modes[0] if modes else "")
    txt = None
    styles = []

    def row(text):
        r = tk.Frame(right, bg=CARD)
        r.pack(fill="x", pady=(0, px(8)))
        lbl(r, text, FN.small, MUTED, width=14, anchor="w").pack(side="left")
        return r

    def combo(r, var, values, w=30):
        cb = ttk.Combobox(r, textvariable=var, values=values, state="readonly", width=w)
        cb.pack(side="left")
        return cb
    if kind == "story":
        import toon_engine as TE
        styles = [(d[1], d[0]) for d in TE.DRAWS if d[2] == "3d"]
        v_style.set(styles[0][0])
        r = row("Текст")
        vlab = lbl(r, "", FN.small, MUTED)

        def put(k):
            st["var"] = max(1, k)
            d = L.script_for(c, st["var"])
            txt.delete("1.0", "end")
            txt.insert("1.0", (d or {}).get("text") or "")
            v_title.set((d or {}).get("title") or "")
            vlab.configure(text="вариант %d" % st["var"])
        RBtn(r, "Следующий текст ▶", lambda: put(st["var"] + 1), variant="secondary", height=30, pad=12).pack(side="left", padx=(0, px(8)))
        vlab.pack(side="left")
        txt = make_text(right, 8)
        txt.pack(fill="x", pady=(0, px(8)))
        put(1)
        combo(row("Стиль 3D"), v_style, [s[0] for s in styles])
        e = make_entry(row("Заголовок"))
        e.configure(textvariable=v_title, width=32)
        e.pack(side="left", ipady=px(4))
        combo(row("Голос"), v_voice, [v[0] for v in VOICES], 38)
    elif kind == "sim":
        if modes:
            r = row("Режим")
            combo(r, v_mode, ["%d. %s" % (i + 1, m) for i, m in enumerate(modes)], 28).bind("<<ComboboxSelected>>", lambda _e: rebuild())
            v_mode.set("1. %s" % modes[0])
            lbl(r, "10 режимов", FN.tiny, MUTED).pack(side="left", padx=(px(8), 0))
        for key, name, dv, lo, hi in L.SIM_OPTS.get(c["sim"], []):
            r = row(name)
            v = tk.StringVar(value=str(dv))
            e = make_entry(r)
            e.configure(textvariable=v, width=8)
            e.pack(side="left", ipady=px(4))
            lbl(r, "от %d до %d" % (lo, hi), FN.tiny, MUTED).pack(side="left", padx=(px(8), 0))
            opts[key] = (v, dv, lo, hi)
        r = row("Вариант")
        slab = lbl(r, "№ %d" % st["seed"], FN.small, MUTED)

        def reseed():
            st["seed"] = random.randint(1, 9999)
            slab.configure(text="№ %d" % st["seed"])
            rebuild()
        RBtn(r, "Другой вариант", reseed, variant="secondary", height=30, pad=12).pack(side="left", padx=(0, px(8)))
        slab.pack(side="left")
        combo(row("Подписи"), v_lang, ["Русский", "English"], 14)
        e = make_entry(row("Заголовок"))
        e.configure(textvariable=v_title, width=32)
        e.pack(side="left", ipady=px(4))
    else:
        lbl(right, "Генератор этой концепции ещё не сделан: ролик она не снимает. Слева — её 3D-макет: кнопка «Играть» крутит камеру вокруг сцены, "
                   "мышью можно вращать и приближать. Готовые концепции в библиотеке помечены зелёным.", FN.small, TEXT, wraplength=px(450), justify="left").pack(anchor="w")
    if kind != "soon":
        combo(row("Формат"), v_fmt, [f[0] for f in FMTS]).bind("<<ComboboxSelected>>", lambda _e: rebuild())
        r = row("Разрешение")
        combo(r, v_res, [x[0] for x in L.RES], 8)
        lbl(r, "кадров/с", FN.small, MUTED).pack(side="left", padx=(px(10), px(6)))
        combo(r, v_fps, ["30", "60"], 5)
    prog = lbl(right, "", FN.small, MUTED, wraplength=px(450), justify="left")

    def sim_opts():
        o = {"lang": "en" if v_lang.get() == "English" else "ru"}
        if modes:
            try:
                o["mode"] = max(0, min(len(modes) - 1, int(str(v_mode.get()).split(".")[0]) - 1))
            except ValueError:
                o["mode"] = 0
        for key, (v, dv, lo, hi) in opts.items():
            try:
                o[key] = max(lo, min(hi, int(float(v.get()))))
            except ValueError:
                o[key] = dv
            v.set(str(o[key]))
        if (v_title.get() or "").strip():
            o["title"] = (v_title.get() or "").strip()
        return o

    def make_plan():
        import toon_engine as TE
        text = txt.get("1.0", "end").strip()
        if not text:
            raise ValueError("Текст пустой. Нажмите «Следующий текст» или напишите свой.")
        vm = dict(VOICES).get(v_voice.get(), "none")
        plan = TE.direct(text, fmt=dict(FMTS).get(v_fmt.get(), "9x16"), seed=st["seed"], title=(v_title.get() or "").strip(), captions=True, sync=vm == "none",
                         style=dict(styles).get(v_style.get(), "3d_toon"))
        return plan, vm

    def rebuild(*_a):
        """Пересоздаёт предпросмотр под текущие настройки."""
        if st["closed"]:
            return
        if st["pv"]:
            st["pv"].close()
            st["pv"] = None
        fmt = dict(FMTS).get(v_fmt.get(), "9x16")
        k = dict(QUAL).get(v_qual.get(), 0.25)
        try:
            if kind == "story":
                plan, _vm = make_plan()
                st["pv"] = Previewer("story", plan, fmt, k)
            elif kind == "sim":
                st["pv"] = Previewer("sim", (c["sim"], st["seed"], sim_opts()), fmt, k)
            else:
                st["pv"] = Previewer("mock", c["scene"], "16x9", k * 1.4)
        except Exception as ex:
            view.configure(image="", text="Предпросмотр не запустился: %s" % str(ex)[:200])
            return
        st.update(t=0.0, dirty=True, wait=False, play=kind == "soon")
        st["last"] = time.time()
        v_t.set(0.0)
        bplay.configure(text="Пауза" if st["play"] else "▶ Играть")
        view.configure(image="", text="Запускаю 3D-движок…")
    cq.bind("<<ComboboxSelected>>", rebuild)

    def show(data):
        from PIL import Image, ImageTk
        im = Image.open(io.BytesIO(data))
        bw, bh = max(200, view.winfo_width()), max(200, view.winfo_height())
        if bw < 210 or bh < 210:
            bw, bh = st["box"][1], st["box"][1]
        k = min(bw / im.width, bh / im.height)
        im = im.resize((max(2, int(im.width * k)), max(2, int(im.height * k))))
        st["img"] = ImageTk.PhotoImage(im)
        view.configure(image=st["img"], text="")

    def tick():
        if st["closed"]:
            return
        pv = st["pv"]
        if pv:
            if pv.err:
                view.configure(image="", text="Предпросмотр не работает: %s" % pv.err)
                info.configure(text="")
                st["pv"] = None
            elif pv.ready:
                got = pv.take()
                if got:
                    st["wait"] = False
                    try:
                        show(got[1])
                    except Exception as ex:
                        view.configure(image="", text="Кадр не показан: %s" % str(ex)[:120])
                dur = max(0.1, pv.dur)
                if abs(float(tl.cget("to")) - dur) > 0.01:
                    tl.configure(to=dur)
                now = time.time()
                if st["play"] and not st["wait"]:
                    st["t"] += min(0.5, now - st["last"]) * dict(SPEEDS).get(v_speed.get(), 1.0)
                    if st["t"] >= dur:
                        if kind == "soon":
                            st["t"] = 0.0
                        else:
                            st["t"] = dur
                            st["play"] = False
                            bplay.configure(text="▶ Играть")
                    v_t.set(st["t"])
                    st["dirty"] = True
                if st["play"]:
                    st["last"] = now if not st["wait"] else st["last"]
                if st["dirty"] and not st["wait"]:
                    pv.ask(min(st["t"], dur - 0.02), v_yaw.get(), v_zoom.get(), v_pit.get())
                    st["dirty"], st["wait"], st["last"] = False, True, now
                tlab.configure(text="%.1f / %.1f с" % (st["t"], dur))
                info.configure(text="Предпросмотр без звука; кадры считает 3D-движок, скорость зависит от видеокарты. Мышь по картинке: тянуть — поворот и высота, колесо — зум."
                               + ("" if kind != "soon" else " Это только макет сцены, не ролик."))
        if st["busy"] and st["prog"]:
            prog.configure(text="%d%%  —  %s" % (int(st["prog"][0] * 100), st["prog"][1]))
        win.after(40, tick)

    # ------------------------------------------------------------ съёмка
    def do_render():
        if st["busy"]:
            return
        fmt = dict(FMTS).get(v_fmt.get(), "9x16")
        k = dict(L.RES).get(v_res.get(), 1.0)
        fps = 60 if v_fps.get() == "60" else 30
        try:
            root.mkdir(parents=True, exist_ok=True)
            out = root / ("lib3d_%03d_%s.mp4" % (c["num"], time.strftime("%Y%m%d_%H%M%S")))
            if kind == "story":
                plan, vm = make_plan()
                plan["fps"], plan["k"] = fps, k
                voice = {"mode": vm, "name": ""}
                if vm == "google":
                    voice["key"] = app.gkey.get().strip()
                elif vm == "eleven":
                    voice["key"] = app.ekey.get().strip()
                if vm in ("google", "eleven") and not voice.get("key"):
                    raise ValueError("Нет ключа для этого голоса (кнопка «Ключи API»). Или выберите голос без ключа.")
            else:
                so = sim_opts()
        except Exception as ex:
            messagebox.showerror("Съёмка", str(ex), parent=win)
            return
        if st["pv"]:
            st["pv"].close()
            st["pv"] = None
            view.configure(image="", text="Идёт съёмка. Предпросмотр вернётся после неё.")
        st.update(busy=True, stop=False, prog=(0, "запуск"))

        def work():
            try:
                pr = lambda a, b: st.update(prog=(a, b))
                if kind == "story":
                    import toon_engine as TE
                    return TE.render(plan, out, voice=voice, music="auto", log=app.log, progress=pr, stop=lambda: st["stop"]), None
                return L.render_sim(c["sim"], st["seed"], so, out, fmt=fmt, k=k, fps=fps, log=app.log, progress=pr, stop=lambda: st["stop"]), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            rep, err = x if x else (None, "неизвестная ошибка")
            if st["closed"]:
                return
            if rep is None:
                prog.configure(text="Не получилось: %s" % err[:220])
                app.log("ОШИБКА: 3D-библиотека: %s" % err)
            else:
                chk = "проверка кадров: чисто" if rep.get("ok") else "проверка кадров: чёрные %s, застывшие %s" % (rep.get("black"), rep.get("frozen"))
                prog.configure(text="Готово: %s  (%.0f с)  ·  %s%s" % (out.name, rep.get("dur") or 0, chk, "" if rep.get("sound", True) else "  ·  без звука"))
                app.log("ГОТОВО: 3D-библиотека — %s" % out)
                G["open_path"](root)
            rebuild()
        app.bg(work, done)

    def do_stop():
        if st["busy"]:
            st["stop"] = True
            prog.configure(text="Останавливаю…")
    if kind != "soon":
        br = tk.Frame(right, bg=CARD)
        br.pack(fill="x", pady=(px(4), px(8)))
        RBtn(br, "Обновить предпросмотр", rebuild, variant="secondary", height=36, pad=12).pack(side="left", padx=(0, px(6)))
        RBtn(br, "Снять ролик", do_render, variant="primary", height=36, pad=14).pack(side="left", padx=(0, px(6)))
        RBtn(br, "Стоп", do_stop, variant="ghost", height=36, pad=10).pack(side="left", padx=(0, px(6)))
        RBtn(br, "Папка", lambda: G["open_path"](root), variant="ghost", height=36, pad=10).pack(side="left")
        prog.pack(anchor="w")
        lbl(right, "1440p и 4K снимаются в 2–4 раза дольше, 60 кадров/с — ещё вдвое. Предпросмотр показывает ту же сцену, что попадёт в ролик, но без звука.",
            FN.tiny, MUTED, wraplength=px(450), justify="left").pack(anchor="w", pady=(px(8), 0))

    def close():
        st["closed"] = True
        st["stop"] = True
        if st["pv"]:
            st["pv"].close()
        win.destroy()
    win.protocol("WM_DELETE_WINDOW", close)
    win.bind("<Escape>", lambda _e: full() if st["full"] else None)
    rebuild()
    win.after(60, tick)
    return {"win": win, "state": st, "rebuild": rebuild, "render": do_render, "play": play, "scene": scene, "close": close, "vars": {"t": v_t, "yaw": v_yaw, "zoom": v_zoom, "fmt": v_fmt, "res": v_res, "fps": v_fps, "qual": v_qual, "mode": v_mode}}


def build_games(app, parent, G, hooks):
    """Раздел «100 игр · 1000 режимов»: список игр по блокам с честной готовностью. Кнопка есть только у готовых игр."""
    import games100 as GM
    lbl, px, FN, RBtn = G["lbl"], G["px"], G["FN"], G["RBtn"]
    MUTED, TEXT, CARD, FIELD, BORDER = G["MUTED"], G["TEXT"], G["CARD"], G["FIELD"], G["BORDER"]
    sm = GM.summary()
    sec = app.section(parent, "100 игр · 1000 режимов",
                      "Готово и проверено: игр %d из 100, режимов %d из 1000. Игра считается готовой, только когда все её 10 режимов сняты и проверены. "
                      "У остальных кнопки нет — они в работе, пустых кнопок здесь не будет." % (sm["ready"], sm["modes_ready"]))
    st = {"imgs": [], "studio": None}
    names = ["%d–%d · %s" % (i * 10 + 1, i * 10 + 10, b) for i, b in enumerate(GM.BLOCKS)]
    app.g100_block = tk.StringVar(value=names[0])
    r = tk.Frame(sec, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Блок игр", FN.small, MUTED).pack(side="left")
    cb = ttk.Combobox(r, textvariable=app.g100_block, values=names, state="readonly", width=34)
    cb.pack(side="left", padx=(px(6), px(12)))
    note = lbl(r, "", FN.small, MUTED)
    note.pack(side="left")
    box = tk.Frame(sec, bg=CARD)
    box.pack(fill="x", pady=(px(8), 0))

    def open_g(num):
        c = GM.concept(num)
        if not c:
            return
        old = st["studio"]
        if old and not old["state"]["closed"]:
            if old["state"]["busy"]:
                note.configure(text="Сначала дождитесь конца съёмки в открытом окне игры (или нажмите там «Стоп»).")
                return
            old["close"]()
        st["studio"] = open_studio(app, G, c, hooks)

    def refill(*_a):
        for w in box.winfo_children():
            w.destroy()
        st["imgs"] = []
        try:
            bi = names.index(app.g100_block.get())
        except ValueError:
            bi = 0
        games = [g for g in GM.GAMES if g["block"] == bi]
        note.configure(text="в блоке готово: %d из 10" % sum(1 for g in games if g["ready"]))
        for g in games:
            fr = tk.Frame(box, bg=FIELD, highlightthickness=1, highlightbackground=BORDER)
            fr.pack(fill="x", pady=(0, px(6)))
            if g["ready"]:
                try:
                    from PIL import Image, ImageTk
                    im = Image.open(os.path.join(HERE, "games_previews", "g%03d.jpg" % g["num"]))
                    im.thumbnail((px(132), px(88)))
                    ph = ImageTk.PhotoImage(im)
                    st["imgs"].append(ph)
                    tk.Label(fr, image=ph, bg=FIELD).pack(side="left", padx=px(6), pady=px(6))
                except Exception:
                    pass
            fi = tk.Frame(fr, bg=FIELD)
            fi.pack(side="left", fill="x", expand=True, padx=px(8), pady=px(6))
            top = tk.Frame(fi, bg=FIELD)
            top.pack(fill="x")
            lbl(top, "%d. %s" % (g["num"], g["name"]), FN.bold).pack(side="left")
            lbl(top, "   готово · 10 режимов" if g["ready"] else "   в работе", FN.tiny, OK_COL if g["ready"] else SOON_COL).pack(side="left")
            lbl(fi, "Режимы: " + " · ".join(g["modes"]), FN.tiny, MUTED, wraplength=px(760), justify="left").pack(anchor="w")
            if g["ready"]:
                ck = GM.readiness(g["num"])
                lbl(fi, "Проверено: " + ", ".join(p for p in GM.PARTS if ck.get(p)) + ". Не нужны этой игре: " + ", ".join(p for p in GM.PARTS if ck.get(p) is None) + ".",
                    FN.tiny, MUTED, wraplength=px(760), justify="left").pack(anchor="w")
                RBtn(fr, "Открыть игру", lambda n=g["num"]: open_g(n), variant="primary", height=34, pad=14).pack(side="right", padx=px(8))
    cb.bind("<<ComboboxSelected>>", refill)
    refill()
    return {"refill": refill, "open": open_g, "state": st}
