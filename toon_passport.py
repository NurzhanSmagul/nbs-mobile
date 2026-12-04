# -*- coding: utf-8 -*-
"""Паспорт ниши и галерея рисовок — окна внутри программы (без проводника и TXT)."""
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import toon_universe as U

FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")
FONT_H = ("Segoe UI", 13, "bold")
FILTERS = ["Все идеи", "Избранное", "Свои идеи", "Shorts 9:16", "Длинное 16:9"]
SORTS = ["По порядку", "По теме", "По заголовку"]
FIELDS = [("title", "Заголовок", 1), ("topic", "Тема", 1), ("hook", "Хук первых секунд", 2), ("plot", "Краткий сюжет", 7), ("thumb", "Идея обложки", 3),
          ("aud", "Аудитория", 1), ("dur", "Длительность", 1), ("fmt", "Формат", 1)]


def _btn(parent, text, cmd, bg="#2b2f3a", fg="#ffffff"):
    b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=bg, activeforeground=fg, relief="flat", bd=0, padx=10, pady=5, font=FONT, cursor="hand2")
    b.pack(side="left", padx=(0, 6))
    return b


def open_gallery(parent, styles, prev_dir, on_pick, bg="#ffffff", fg="#111111"):
    """Все рисовки на одном и том же герое. Щелчок по картинке выбирает рисовку."""
    from PIL import Image, ImageTk
    win = tk.Toplevel(parent)
    win.title("Все рисовки: один герой во всех стилях")
    win.geometry("1180x720")
    win.configure(bg=bg)
    tk.Label(win, text="Один и тот же герой в %d рисовках. Щёлкните по картинке, чтобы выбрать." % len(styles), bg=bg, fg=fg, font=FONT_B).pack(anchor="w", padx=12, pady=(10, 6))
    wrap = tk.Frame(win, bg=bg)
    wrap.pack(fill="both", expand=True)
    cv = tk.Canvas(wrap, bg=bg, highlightthickness=0)
    sb = tk.Scrollbar(wrap, orient="vertical", command=cv.yview)
    cv.configure(yscrollcommand=sb.set)
    sb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(cv, bg=bg)
    cv.create_window((0, 0), window=inner, anchor="nw")
    win._imgs = []
    cols = 7

    def pick(label):
        on_pick(label)
        win.destroy()
    for i, (label, did) in enumerate(styles):
        cell = tk.Frame(inner, bg=bg)
        cell.grid(row=i // cols, column=i % cols, padx=5, pady=5)
        p = os.path.join(prev_dir, "%s.jpg" % did)
        try:
            im = Image.open(p)
            im.thumbnail((150, 176))
            ph = ImageTk.PhotoImage(im)
            win._imgs.append(ph)
            w = tk.Label(cell, image=ph, bg=bg, cursor="hand2")
        except Exception:
            w = tk.Label(cell, text="нет картинки", width=18, height=8, bg="#dddddd", fg="#555555", cursor="hand2")
        w.pack()
        w.bind("<Button-1>", lambda _e, a=label: pick(a))
        tk.Label(cell, text=label, bg=bg, fg=fg, font=("Segoe UI", 8), wraplength=150).pack()
    inner.update_idletasks()
    cv.configure(scrollregion=cv.bbox("all"))
    cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
    win.bind("<Destroy>", lambda _e: cv.unbind_all("<MouseWheel>"))
    return win


def open_passport(parent, n, hooks, bg="#ffffff", fg="#111111", muted="#666666"):
    """hooks: put_script(dict), make_video(), get_key() -> str, bg_run(work, done), styles [(label, id)], prev_dir, set_style(label), out_dir."""
    win = tk.Toplevel(parent)
    win.title("Паспорт ниши: %s" % n["ru"])
    win.geometry("1160x740")
    win.configure(bg=bg)
    st = {"ideas": [], "shown": [], "cur": None, "imgs": []}
    tk.Label(win, text="Паспорт ниши: %s · %s" % (n["ru"], n["en"]), bg=bg, fg=fg, font=FONT_H).pack(anchor="w", padx=12, pady=(10, 4))
    status = tk.Label(win, text="", bg=bg, fg=muted, font=FONT, anchor="w", justify="left")
    nb = ttk.Notebook(win)
    nb.pack(fill="both", expand=True, padx=10, pady=6)
    status.pack(fill="x", padx=12, pady=(0, 8))

    def say(t):
        status.configure(text=t)

    # ------------------------------------------------------------ вкладка «Идеи»
    t1 = tk.Frame(nb, bg=bg)
    nb.add(t1, text="  Идеи  ")
    left = tk.Frame(t1, bg=bg)
    left.pack(side="left", fill="y", padx=(8, 6), pady=8)
    right = tk.Frame(t1, bg=bg)
    right.pack(side="left", fill="both", expand=True, padx=(6, 8), pady=8)
    q = tk.StringVar(value="")
    flt = tk.StringVar(value=FILTERS[0])
    srt = tk.StringVar(value=SORTS[0])
    row = tk.Frame(left, bg=bg)
    row.pack(fill="x")
    tk.Label(row, text="Поиск", bg=bg, fg=muted, font=FONT).pack(side="left")
    tk.Entry(row, textvariable=q, width=26, font=FONT).pack(side="left", padx=6)
    row = tk.Frame(left, bg=bg)
    row.pack(fill="x", pady=(6, 6))
    ttk.Combobox(row, textvariable=flt, values=FILTERS, state="readonly", width=15).pack(side="left")
    ttk.Combobox(row, textvariable=srt, values=SORTS, state="readonly", width=15).pack(side="left", padx=6)
    count = tk.Label(left, text="", bg=bg, fg=muted, font=FONT, anchor="w")
    count.pack(fill="x")
    lwrap = tk.Frame(left, bg=bg)
    lwrap.pack(fill="both", expand=True)
    lb = tk.Listbox(lwrap, width=52, height=26, font=FONT, activestyle="none", exportselection=False)
    lsb = tk.Scrollbar(lwrap, orient="vertical", command=lb.yview)
    lb.configure(yscrollcommand=lsb.set)
    lb.pack(side="left", fill="both", expand=True)
    lsb.pack(side="left", fill="y")

    idl = tk.Label(right, text="", bg=bg, fg=muted, font=FONT, anchor="w")
    idl.pack(fill="x")
    wid = {}
    for key, cap, h in FIELDS:
        tk.Label(right, text=cap, bg=bg, fg=muted, font=FONT, anchor="w").pack(fill="x", pady=(4, 0))
        w = tk.Text(right, height=h, wrap="word", font=FONT, relief="solid", bd=1)
        w.pack(fill="x")
        wid[key] = w
    tk.Label(right, text="Рисовка", bg=bg, fg=muted, font=FONT, anchor="w").pack(fill="x", pady=(4, 0))
    draw = tk.StringVar(value="")
    labels = [a for a, _b in hooks["styles"]]
    by_id = {b: a for a, b in hooks["styles"]}
    ttk.Combobox(right, textvariable=draw, values=labels, state="readonly", width=44).pack(anchor="w")

    def refill(keep=None):
        st["ideas"] = U.idea_list(n)
        text = q.get().strip().lower()
        f = flt.get()
        items = []
        for d in st["ideas"]:
            if text and text not in (d["title"] + " " + d["topic"] + " " + d["hook"] + " " + d["plot"]).lower():
                continue
            if (f == FILTERS[1] and not d["fav"]) or (f == FILTERS[2] and not d["own"]) or (f in FILTERS[3:] and d["fmt"] != f):
                continue
            items.append(d)
        if srt.get() == SORTS[1]:
            items.sort(key=lambda d: d["topic"].lower())
        elif srt.get() == SORTS[2]:
            items.sort(key=lambda d: d["title"].lower())
        st["shown"] = items
        lb.delete(0, "end")
        for d in items:
            lb.insert("end", ("★ " if d["fav"] else "") + d["title"])
        count.configure(text="Показано %d из %d. Избранных: %d." % (len(items), len(st["ideas"]), sum(1 for d in st["ideas"] if d["fav"])))
        if items:
            i = next((k for k, d in enumerate(items) if d["id"] == keep), 0)
            lb.selection_clear(0, "end")
            lb.selection_set(i)
            lb.see(i)
            show(items[i])
        else:
            st["cur"] = None

    def show(d):
        st["cur"] = d
        idl.configure(text="ID %s%s%s" % (d["id"], " · своя идея" if d["own"] else "", " · ★ в избранном" if d["fav"] else ""))
        for key, _cap, _h in FIELDS:
            wid[key].delete("1.0", "end")
            wid[key].insert("1.0", str(d.get(key, "")))
        draw.set(by_id.get(d.get("draw"), labels[0] if labels else ""))

    def on_select(_e=None):
        sel = lb.curselection()
        if sel and sel[0] < len(st["shown"]):
            show(st["shown"][sel[0]])

    def collect():
        d = st["cur"]
        if not d:
            return None
        d = dict(d)
        for key, _cap, _h in FIELDS:
            d[key] = wid[key].get("1.0", "end").strip()
        d["draw"] = dict(hooks["styles"]).get(draw.get(), d.get("draw"))
        return d

    def save_idea():
        d = collect()
        if not d:
            return
        U.idea_save(n, d)
        refill(d["id"])
        say("Идея %s сохранена." % d["id"])

    def fav_idea():
        d = st["cur"]
        if d:
            on = U.idea_fav(n, d["id"])
            refill(d["id"])
            say("Идея %s: %s." % (d["id"], "добавлена в избранное" if on else "убрана из избранного"))

    def del_idea():
        d = st["cur"]
        if d and messagebox.askyesno("Удалить идею", "Удалить идею «%s»?" % d["title"], parent=win):
            U.idea_delete(n, d["id"])
            refill()
            if not st["shown"]:      # под фильтром ничего не осталось — показать все идеи
                flt.set(FILTERS[0])
                refill()
            say("Идея удалена.")

    def new_idea():
        d = U.idea_new(n)
        q.set("")
        flt.set(FILTERS[2])
        refill(d["id"])
        say("Новая идея %s: заполните поля и нажмите «Сохранить»." % d["id"])

    def to_script(video=False):
        d = collect()
        if not d:
            return
        if not d.get("plot", "").strip():
            messagebox.showinfo("Сценарий", "У идеи пустой сюжет. Напишите 4–6 коротких предложений в поле «Краткий сюжет».", parent=win)
            return
        U.idea_save(n, d)
        hooks["put_script"](U.idea_script(d))
        say("Сценарий по идее %s передан в редактор." % d["id"])
        if video:
            win.destroy()
            hooks["make_video"]()

    def ai_new():
        key = hooks["get_key"]()
        if not key:
            messagebox.showinfo("Новые идеи ИИ", "Нужен ключ Google AI Studio (вкладка «Настройки»).", parent=win)
            return
        say("ИИ придумывает 20 новых идей…")

        def work():
            try:
                return U.ai_ideas(key, n, 20), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            made, err = x if x else (None, "неизвестная ошибка")
            try:
                if made is None:
                    say("ИИ не ответил: %s" % err[:160])
                    return
                flt.set(FILTERS[2])
                refill(made[0]["id"] if made else None)
                say("Добавлено идей от ИИ: %d (фильтр «Свои идеи»)." % len(made))
            except tk.TclError:
                pass
        hooks["bg_run"](work, done)

    bar = tk.Frame(right, bg=bg)
    bar.pack(fill="x", pady=(10, 0))
    _btn(bar, "Сохранить", save_idea)
    _btn(bar, "★ Избранное", fav_idea)
    _btn(bar, "Удалить", del_idea)
    _btn(bar, "＋ Своя идея", new_idea)
    _btn(bar, "Новые идеи ИИ", ai_new)
    bar = tk.Frame(right, bg=bg)
    bar.pack(fill="x", pady=(8, 0))
    _btn(bar, "Создать сценарий", lambda: to_script(False), bg="#c9a227", fg="#111111")
    _btn(bar, "Создать видео", lambda: to_script(True), bg="#c9a227", fg="#111111")
    tk.Label(right, text="Стандартные идеи собраны по 10 подачам на 10 тем. Сценарий из идеи — заготовка: хук, сюжет и вопрос; факты допишите сами или нажмите «Сценарий ИИ» во вкладке.",
             bg=bg, fg=muted, font=("Segoe UI", 9), wraplength=560, justify="left", anchor="w").pack(fill="x", pady=(8, 0))
    lb.bind("<<ListboxSelect>>", on_select)
    for v in (q, flt, srt):
        v.trace_add("write", lambda *_a: refill(st["cur"]["id"] if st["cur"] else None))

    # ------------------------------------------------------------ вкладка «Паспорт»
    t2 = tk.Frame(nb, bg=bg)
    nb.add(t2, text="  Паспорт  ")
    sec = U.sections(n)
    swrap = tk.Frame(t2, bg=bg)
    swrap.pack(fill="both", expand=True, padx=8, pady=8)
    cv = tk.Canvas(swrap, bg=bg, highlightthickness=0)
    ssb = tk.Scrollbar(swrap, orient="vertical", command=cv.yview)
    cv.configure(yscrollcommand=ssb.set)
    ssb.pack(side="right", fill="y")
    cv.pack(side="left", fill="both", expand=True)
    inner = tk.Frame(cv, bg=bg)
    cv.create_window((0, 0), window=inner, anchor="nw")
    swid = {}
    for key, name in U.SECTION_NAMES:
        tk.Label(inner, text=name, bg=bg, fg=fg, font=FONT_B, anchor="w").pack(fill="x", pady=(8, 2))
        w = tk.Text(inner, height=max(2, min(7, sec.get(key, "").count("\n") + 1 + len(sec.get(key, "")) // 130)), width=128, wrap="word", font=FONT, relief="solid", bd=1)
        w.insert("1.0", sec.get(key, ""))
        w.pack(fill="x")
        swid[key] = w
    inner.update_idletasks()
    cv.configure(scrollregion=cv.bbox("all"))

    def save_sec():
        U.save_sections(n, {k: w.get("1.0", "end").strip() for k, w in swid.items()})
        say("Паспорт сохранён.")

    def export_txt():
        p = filedialog.asksaveasfilename(parent=win, title="Экспорт паспорта", defaultextension=".txt", initialfile="pasport_%03d.txt" % n["num"], filetypes=[("Текст", "*.txt")])
        if p:
            save_sec()
            with open(p, "w", encoding="utf-8") as f:
                f.write(U.passport(n))
            say("Паспорт сохранён в файл: %s" % p)
    bar = tk.Frame(t2, bg=bg)
    bar.pack(fill="x", padx=8, pady=(0, 8))
    _btn(bar, "Сохранить паспорт", save_sec)
    _btn(bar, "Экспорт в TXT…", export_txt)

    # ------------------------------------------------------------ вкладка «Рисовки»
    t3 = tk.Frame(nb, bg=bg)
    nb.add(t3, text="  Рисовки  ")
    tk.Label(t3, text="Рисовки, которые подходят этой нише. Щёлкните, чтобы выбрать для ролика.", bg=bg, fg=fg, font=FONT_B, anchor="w").pack(fill="x", padx=10, pady=(10, 6))
    grid = tk.Frame(t3, bg=bg)
    grid.pack(anchor="w", padx=10)

    def pick_style(label):
        hooks["set_style"](label)
        say("Выбрана рисовка: %s" % label)
    try:
        from PIL import Image, ImageTk
        for i, did in enumerate(U.GROUPS[n["group"]]["draws"]):
            cell = tk.Frame(grid, bg=bg)
            cell.grid(row=0, column=i, padx=6, pady=6)
            try:
                ph = ImageTk.PhotoImage(Image.open(os.path.join(hooks["prev_dir"], "%s.jpg" % did)))
                st["imgs"].append(ph)
                w = tk.Label(cell, image=ph, bg=bg, cursor="hand2")
            except Exception:
                w = tk.Label(cell, text="нет картинки", width=22, height=10, bg="#dddddd", cursor="hand2")
            w.pack()
            w.bind("<Button-1>", lambda _e, a=by_id.get(did, ""): pick_style(a))
            tk.Label(cell, text=by_id.get(did, did), bg=bg, fg=fg, font=("Segoe UI", 9), wraplength=230).pack()
    except Exception as ex:
        tk.Label(grid, text="Картинки не показались: %s" % ex, bg=bg, fg=muted, font=FONT).pack()
    bar = tk.Frame(t3, bg=bg)
    bar.pack(fill="x", padx=10, pady=10)
    _btn(bar, "Все %d рисовок на одном герое" % len(hooks["styles"]), lambda: open_gallery(win, hooks["styles"], hooks["prev_dir"], pick_style, bg, fg))
    refill()
    return win
