# -*- coding: utf-8 -*-
"""Вкладка «3D Шарики»: ролики как игра — выбираете персонажей и режим, смотрите и снимаете MP4.
Подключается из app.py: tabs_balls3d.build(app, page, globals())"""
import json
import random
import time
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import balls3d as B
except Exception as _e:
    B, _BERR = None, _e

MODE_INFO = {
    "pit": "Шарики по очереди прыгают через яму. Кто не допрыгнул — падает, кто-то «почти» удерживается на краю. Победитель перелетает в замедлении.",
    "hand": "С неба опускается огромная перчатка. Тень показывает, кого раздавит; кто-то успевает увернуться. Раздавленные становятся лепёшками.",
    "tiles": "Шарики стоят на плитках над ямой. Плитка краснеет — и падает. Прыгают на соседние, последний на плитке побеждает.",
    "bomb": "Бомба падает на голову, большой таймер считает до нуля, бомбу перекидывают друг другу. На нуле — взрыв. Раунды всё быстрее.",
    "box": "Каждый прыгает в коробку и выходит другим: кроха, гигант, золотой, каменный, плоский, другого цвета. Победитель выходит шестью копиями, а кроха возвращается мегой.",
}
COLORS = ["#ff3b4a", "#2f9bff", "#ffd23a", "#3fcf5f", "#ff6ec7", "#ff8a1c", "#9b5cff", "#1fd1c1"]
SIZES = [("Кроха", 0.75), ("Обычный", 1.0), ("Большой", 1.3)]
MATS = [("Обычный", "normal"), ("Золото", "gold"), ("Камень", "stone")]
LANGS = [("Английский", "en"), ("Русский", "ru"), ("Қазақша", "kk")]
MUSIC = [("Весёлая", "bouncy"), ("Энергичная (EDM)", "edm"), ("Фанк", "funk"), ("Без музыки", "none")]
PACES = [("Быстро", 0.85), ("Обычно", 1.0), ("Медленно", 1.2)]


def build(app, page, G):
    lbl, px, FN = G["lbl"], G["px"], G["FN"]
    RBtn, make_entry = G["RBtn"], G["make_entry"]
    MUTED, TEXT, CARD, FIELD, ACCENT = G["MUTED"], G["TEXT"], G["CARD"], G["FIELD"], G["ACCENT"]
    Toggle = G.get("Toggle")
    inner = app.page_scroll(page)
    if B is None:
        app.section(inner, "3D Шарики", "Модуль balls3d не загрузился: %s" % _BERR)
        return
    root = G["OUT_ROOT"] / "balls3d"
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    last = root / "last_settings.json"
    lg = app.log
    st = {"rows": [], "busy": False, "stop": False, "prog": None}

    def combo(parent, var, values, w):
        return ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=w)

    def btn(parent, text, cmd, var="secondary"):
        b = RBtn(parent, text, cmd, variant=var, height=38, pad=16)
        b.pack(side="left", padx=(0, px(8)))
        return b

    # ---------------- 1. режим
    c1 = app.section(inner, "3D Шарики: ролики как игра",
                     "Шарики с лицами в 3D: выбираете персонажей и режим, смотрите в окне просмотра и снимаете вертикальный MP4 1080×1920 со звуком и музыкой. "
                     "Ключи не нужны. Нужен браузер Edge или Chrome (как для 3D PRO). Сюжет каждый раз немного другой — кнопка «Другой сюжет».")
    lbl(c1, "1. Режим", FN.bold).pack(anchor="w")
    r = tk.Frame(c1, bg=CARD)
    r.pack(fill="x", pady=(px(6), px(4)))
    app.b3_mode = tk.StringVar(value=B.MODES[0][1])
    combo(r, app.b3_mode, [m[1] for m in B.MODES], 30).pack(side="left")
    mode_info = lbl(c1, "", FN.small, MUTED, wraplength=px(860), justify="left")
    mode_info.pack(anchor="w", pady=(px(4), 0))

    def mode_key():
        for k, v in B.MODES:
            if v == app.b3_mode.get():
                return k
        return "pit"

    def on_mode(*a):
        k = mode_key()
        mode_info.configure(text=MODE_INFO.get(k, ""))
        try:
            loop_row_state()
        except Exception:
            pass
    app.b3_mode.trace_add("write", on_mode)

    # ---------------- 2. персонажи
    c2 = app.section(inner, "2. Персонажи (от 2 до 8)",
                     "Цвет — нажмите на кружок. Имя можно не писать: тогда подпишется по цвету на языке ролика. Отметьте, кто победит, или оставьте «случайно».")
    app.b3_win = tk.IntVar(value=-1)
    head = tk.Frame(c2, bg=CARD)
    head.pack(fill="x")
    tk.Radiobutton(head, text="Победитель случайно", variable=app.b3_win, value=-1, bg=CARD, fg=TEXT, selectcolor=FIELD,
                   activebackground=CARD, activeforeground=TEXT, font=FN.small).pack(side="left")
    box = tk.Frame(c2, bg=CARD)
    box.pack(fill="x", pady=(px(6), px(6)))

    def pick_color(row):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=row["color"], title="Цвет шарика")
        if c and c[1]:
            row["color"] = c[1]
            row["sw"].configure(bg=c[1])

    def redraw():
        for w in box.winfo_children():
            w.destroy()
        for i, row in enumerate(st["rows"]):
            f = tk.Frame(box, bg=CARD)
            f.pack(fill="x", pady=px(2))
            lbl(f, "%d." % (i + 1), FN.small, MUTED).pack(side="left", padx=(0, px(6)))
            sw = tk.Label(f, text="   ", bg=row["color"], width=3, cursor="hand2", relief="flat", bd=0)
            sw.pack(side="left", ipady=px(4))
            sw.bind("<Button-1>", lambda e, rw=row: pick_color(rw))
            row["sw"] = sw
            e = make_entry(f)
            e.configure(textvariable=row["name"], width=16)
            e.pack(side="left", padx=(px(8), px(8)), ipady=px(3))
            combo(f, row["size"], [s[0] for s in SIZES], 9).pack(side="left", padx=(0, px(6)))
            combo(f, row["mat"], [m[0] for m in MATS], 9).pack(side="left", padx=(0, px(8)))
            tk.Radiobutton(f, text="победит", variable=app.b3_win, value=i, bg=CARD, fg=TEXT, selectcolor=FIELD,
                           activebackground=CARD, activeforeground=TEXT, font=FN.small).pack(side="left")
            if len(st["rows"]) > 2:
                RBtn(f, "×", lambda k=i: remove(k), variant="ghost", height=30, pad=10).pack(side="left", padx=(px(6), 0))

    def add_row(color=None, name="", size="Обычный", mat="Обычный", redraw_now=True):
        if len(st["rows"]) >= 8:
            return messagebox.showinfo("Персонажи", "Не больше 8 персонажей.")
        used = [r_["color"] for r_ in st["rows"]]
        color = color or next((c for c in COLORS if c not in used), "#%06x" % random.randint(0, 0xFFFFFF))
        st["rows"].append({"color": color, "name": tk.StringVar(value=name), "size": tk.StringVar(value=size), "mat": tk.StringVar(value=mat)})
        if redraw_now:
            redraw()

    def remove(k):
        if len(st["rows"]) <= 2:
            return
        st["rows"].pop(k)
        if app.b3_win.get() == k:
            app.b3_win.set(-1)
        elif app.b3_win.get() > k:
            app.b3_win.set(app.b3_win.get() - 1)
        redraw()
    r2 = tk.Frame(c2, bg=CARD)
    r2.pack(fill="x")
    btn(r2, "+ Персонаж", lambda: add_row())

    # ---------------- 3. настройки
    c3 = app.section(inner, "3. Настройки ролика")
    app.b3_lang = tk.StringVar(value=LANGS[0][0])
    app.b3_music = tk.StringVar(value=MUSIC[0][0])
    app.b3_pace = tk.StringVar(value=PACES[1][0])
    app.b3_size = tk.StringVar(value="1080x1920")
    app.b3_loop = tk.BooleanVar(value=False)
    app.b3_seed = tk.StringVar(value=str(random.randint(1, 99999)))
    app.b3_t1 = tk.StringVar(value="")
    app.b3_t2 = tk.StringVar(value="")
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    for text, var, vals, w in (("Язык надписей", app.b3_lang, [x[0] for x in LANGS], 12), ("Музыка", app.b3_music, [x[0] for x in MUSIC], 18),
                               ("Темп", app.b3_pace, [x[0] for x in PACES], 10), ("Размер", app.b3_size, ["1080x1920", "720x1280"], 10)):
        lbl(r, text, FN.small, MUTED).pack(side="left", padx=(0, px(6)))
        combo(r, var, vals, w).pack(side="left", padx=(0, px(14)))
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    loop_lbl = lbl(r, "Петля: конец переходит в начало (люди пересматривают)", FN.small, MUTED)
    if Toggle:
        Toggle(r, app.b3_loop).pack(side="left", padx=(0, px(8)))
    else:
        tk.Checkbutton(r, variable=app.b3_loop, bg=CARD, selectcolor=FIELD, activebackground=CARD).pack(side="left")
    loop_lbl.pack(side="left")

    def loop_row_state():
        ok = mode_key() in B.LOOP_MODES
        loop_lbl.configure(text="Петля: конец переходит в начало (люди пересматривают)" if ok else "Петля: в этом режиме нет (свой финал)")
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    lbl(r, "Своя надпись в начале (необязательно)", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    for v in (app.b3_t1, app.b3_t2):
        e = make_entry(r)
        e.configure(textvariable=v, width=20)
        e.pack(side="left", padx=(0, px(6)), ipady=px(3))
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Сюжет №", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.b3_seed, width=8)
    e.pack(side="left", ipady=px(3), padx=(0, px(8)))
    btn(r, "Другой сюжет", lambda: app.b3_seed.set(str(random.randint(1, 99999))), "ghost")

    # ---------------- 4. просмотр и съёмка
    c4 = app.section(inner, "4. Просмотр и съёмка",
                     "«Просмотр» открывает окно, где ролик сразу играет: пробел — пауза, ползунок — перемотка, «Своя камера» — крутите мышкой. "
                     "«Снять ролик» сохраняет MP4 в папку 3D Шарики. На компьютере с видеокартой ролик снимается примерно за 1–3 минуты.")
    r = tk.Frame(c4, bg=CARD)
    r.pack(fill="x")
    prog = lbl(c4, "", FN.small, MUTED)

    def cfg_now():
        rows = st["rows"]
        chars = []
        for rw in rows:
            chars.append({"color": rw["color"], "name": rw["name"].get().strip(), "size": dict(SIZES).get(rw["size"].get(), 1.0),
                          "mat": dict(MATS).get(rw["mat"].get(), "normal")})
        try:
            seed = int(app.b3_seed.get().strip() or 7)
        except ValueError:
            seed = abs(hash(app.b3_seed.get())) % 99999
        return {"mode": mode_key(), "chars": chars, "winner": app.b3_win.get(), "lang": dict(LANGS).get(app.b3_lang.get(), "en"),
                "pace": dict(PACES).get(app.b3_pace.get(), 1.0), "loop": bool(app.b3_loop.get()), "seed": seed,
                "title1": app.b3_t1.get().strip(), "title2": app.b3_t2.get().strip()}

    def save_settings():
        try:
            c = cfg_now()
            c["ui"] = {"music": app.b3_music.get(), "size": app.b3_size.get(), "sizes": [rw["size"].get() for rw in st["rows"]], "mats": [rw["mat"].get() for rw in st["rows"]]}
            last.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    def do_preview():
        try:
            c = cfg_now()
            save_settings()
            B.preview(c, log=lg)
            lg("3D Шарики: открываю окно просмотра (%s)" % app.b3_mode.get())
        except Exception as ex:
            messagebox.showerror("Просмотр", str(ex))

    def poll_prog():
        p = st["prog"]
        if p:
            prog.configure(text="Снимаю: %d%%  —  %s" % (int(p[0] * 100), p[1]))
        if st["busy"]:
            app.after(400, poll_prog)

    def do_render():
        if st["busy"]:
            return
        c = cfg_now()
        save_settings()
        w_, h_ = [int(x) for x in app.b3_size.get().split("x")]
        music = dict(MUSIC).get(app.b3_music.get(), "bouncy")
        out = root / ("%s_%s.mp4" % (c["mode"], time.strftime("%Y%m%d_%H%M%S")))
        st.update(busy=True, stop=False, prog=(0, "запуск браузера"))
        poll_prog()

        def work():
            try:
                res = B.render(c, out, w_, h_, 30, music=music, log=lg, progress=lambda k, s: st.update(prog=(k, s)), stop=lambda: st["stop"])
                return res, B.check_video(out)
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            res, notes = x if x else (None, "неизвестная ошибка")
            if res is None:
                prog.configure(text="Не получилось: %s" % notes[:160])
                lg("ОШИБКА: 3D Шарики: %s" % notes)
                return
            prog.configure(text="Готово: %s  (%.0f с)%s" % (out.name, res["dur"], ("  ·  замечания: " + ", ".join(notes)) if notes else ""))
            lg("ГОТОВО: 3D Шарики — %s" % out)
            G["open_path"](root)
        app.bg(work, done)

    def do_stop():
        if st["busy"]:
            st["stop"] = True
            prog.configure(text="Останавливаю…")
    btn(r, "▶  Просмотр", do_preview, "secondary")
    btn(r, "Снять ролик", do_render, "primary")
    btn(r, "Стоп", do_stop, "ghost")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
    prog.pack(anchor="w", pady=(px(8), 0))

    # ---------------- начальные значения (последние настройки, если есть)
    try:
        d = json.loads(last.read_text(encoding="utf-8")) if last.exists() else None
    except Exception:
        d = None
    if d and isinstance(d.get("chars"), list) and len(d["chars"]) >= 2:
        ui = d.get("ui", {})
        for i, ch in enumerate(d["chars"][:8]):
            add_row(ch.get("color"), ch.get("name", ""), (ui.get("sizes") or [])[i] if i < len(ui.get("sizes") or []) else "Обычный",
                    (ui.get("mats") or [])[i] if i < len(ui.get("mats") or []) else "Обычный", redraw_now=False)
        app.b3_mode.set(dict(B.MODES).get(d.get("mode"), B.MODES[0][1]))
        app.b3_win.set(d.get("winner", -1) if isinstance(d.get("winner"), int) and d.get("winner", -1) < len(st["rows"]) else -1)
        app.b3_lang.set(next((a for a, b_ in LANGS if b_ == d.get("lang")), LANGS[0][0]))
        app.b3_pace.set(next((a for a, b_ in PACES if b_ == d.get("pace")), PACES[1][0]))
        app.b3_loop.set(bool(d.get("loop")))
        app.b3_t1.set(d.get("title1", "")); app.b3_t2.set(d.get("title2", ""))
        if ui.get("music") in [m[0] for m in MUSIC]:
            app.b3_music.set(ui["music"])
        if ui.get("size") in ("1080x1920", "720x1280"):
            app.b3_size.set(ui["size"])
    else:
        for c in COLORS[:5]:
            add_row(c, redraw_now=False)
    redraw()
    on_mode()
