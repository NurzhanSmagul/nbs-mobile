# -*- coding: utf-8 -*-
"""Вкладка «Тренд ниши»: ниши из присланных роликов-образцов. У каждой ниши — паспорт (разбор образцов, формула ролика,
палитра, музыка) и 100 сценариев. Ниши лежат в trend_niches/*.json (встроенные) и в ~/StoryVideoAI/trend_niches/*.json
(добавленные пользователем). Ниши с движком "stick_parable" программа снимает сама: stick_parable.py, без ключей."""
import io
import json
import os
import re
import shutil
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

HERE = Path(os.path.dirname(os.path.abspath(__file__)))
BUILTIN = HERE / "trend_niches"
RES = [("720p (быстрее)", "720p"), ("1080p (Shorts)", "1080p"), ("1440p", "1440p")]
FPS = [("30 кадров/с", 30), ("60 кадров/с (как в образцах, дольше)", 60)]
MUSIC = [("Фонк (встроенный)", "phonk"), ("Кино (встроенная)", "cinema"), ("Свой файл…", "file"), ("Без музыки", "none")]
BEATS = (("0–3 с", "Хук", "hook"), ("3–11 с", "Боль", "pain"), ("12,5 с", "Дроп", "drop"), ("21–30 с", "Финал", "win"))


def load_niches(user_dir, log=None):
    out, seen = [], set()
    for d in (BUILTIN, user_dir):
        try:
            files = sorted(Path(d).glob("*.json"))
        except Exception:
            files = []
        for f in files:
            try:
                n = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(n, dict) or not n.get("scripts"):
                    continue
                nid = n.get("id") or f.stem
                if nid in seen:
                    continue
                seen.add(nid)
                n["id"] = nid
                n["_dir"] = str(f.parent)
                out.append(n)
            except Exception as ex:
                if log:
                    log("Тренд ниши: не прочитал %s (%s)" % (f.name, ex))
    out.sort(key=lambda n: n.get("added", ""), reverse=True)
    return out


def slug(s):
    s = re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_")
    return (s or "video")[:40]


def script_text(niche, s):
    r = s.get("render", {})
    tpl = (niche.get("templates") or {}).get(r.get("tpl"), r.get("tpl", ""))
    lines = ["№%d · %s" % (s["n"], s.get("label", "")), "Название: %s" % s.get("title", ""),
             "Тема: %s · Шаблон съёмки: %s" % (s.get("cat", ""), tpl), ""]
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
    for k, cap in (("hero", "Подпись героя"), ("hero_after", "Подпись после дропа"), ("obj", "Подпись предмета"),
                   ("sign_l", "Левая табличка"), ("sign_r", "Правая табличка"), ("gold", "Золото"), ("flame", "Огонь"),
                   ("reveal", "Кем оказалась тень")):
        if r.get(k):
            lines.append("%s: %s" % (cap, r[k]))
    for k, cap in (("rivals", "Соперники"), ("weights", "Гири"), ("stones", "Камни"), ("pullers", "Тянут вниз")):
        if r.get(k):
            lines.append("%s: %s" % (cap, ", ".join(r[k])))
    if r.get("end"):
        lines.append("Финальная надпись: " + r["end"])
    if niche.get("hashtags"):
        lines.append("Хэштеги: " + niche["hashtags"])
    return "\n".join(lines)


def build(app, page, G):
    lbl, px, FN, RBtn = G["lbl"], G["px"], G["FN"], G["RBtn"]
    make_entry = G["make_entry"]
    CARD, MUTED, TEXT, FIELD, BORDER = G["CARD"], G["MUTED"], G["TEXT"], G["FIELD"], G["BORDER"]
    ACCENT, GOLD_TXT, DIM = G["ACCENT"], G["GOLD_TXT"], G.get("DIM", "#64646D")
    inner = app.page_scroll(page)
    try:
        import stick_parable as SP
        sp_err = ""
    except Exception as _e:       # numpy / opencv не установлены
        SP = None
        sp_err = str(_e)
    out_root = G["OUT_ROOT"] / "trend"
    user_dir = G["OUT_ROOT"] / "trend_niches"
    for d in (out_root, user_dir):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    cfg_file = out_root / "settings.json"
    try:
        cfg = json.loads(cfg_file.read_text(encoding="utf-8")) if cfg_file.exists() else {}
    except Exception:
        cfg = {}
    lg = app.log
    st = {"niches": [], "niche": None, "sel": None, "busy": False, "stop": False, "prog": None, "imgs": [],
          "board": [], "music_file": cfg.get("music_file", ""), "rows": []}

    def save_cfg():
        try:
            d = {"res": dict(RES).get(v_res.get(), "1080p"), "fps": dict(FPS).get(v_fps.get(), 30),
                 "music": dict(MUSIC).get(v_music.get(), "phonk"), "music_file": st["music_file"], "sfx": bool(v_sfx.get()),
                 "seed": v_seed.get(), "niche": st["niche"]["id"] if st["niche"] else "", "n": st["sel"] or 1}
            cfg_file.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    sf = inner.master.master        # ScrollFrame страницы

    def page_wheel(e):
        try:
            sf._wheel(e)
        except Exception:
            pass
        return "break"

    def combo(parent, var, values, w):
        c = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=w)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):     # колёсико листает страницу, а не меняет выбор
            c.bind(seq, page_wheel)
        return c

    def btn(parent, text, cmd, var="secondary", side="left"):
        b = RBtn(parent, text, cmd, variant=var, height=36, pad=14)
        b.pack(side=side, padx=(0, px(8)))
        return b

    def copy(text, what):
        try:
            app.clipboard_clear()
            app.clipboard_append(text)
            lg("Скопировано: %s" % what)
        except Exception as ex:
            messagebox.showerror("Копирование", str(ex))

    # ================================================================ 1. ниши
    c1 = app.section(inner, "Тренд ниши",
                     "Ниши из роликов-образцов, которые вы присылаете. У каждой ниши есть разбор образцов, формула ролика, "
                     "стиль, музыка и 100 готовых сценариев. Ролики ниши «Стикмен-притчи» программа снимает сама: "
                     "без ключей и интернета.")
    chips = tk.Frame(c1, bg=CARD)
    chips.pack(fill="x")
    pas = tk.Frame(c1, bg=CARD)
    pas.pack(fill="x", pady=(px(12), 0))

    def import_niche():
        fs = filedialog.askopenfilenames(title="Файл ниши (.json)", filetypes=[("Ниша NBS", "*.json")])
        added = 0
        for f in fs or ():
            try:
                n = json.loads(Path(f).read_text(encoding="utf-8"))
                if not n.get("scripts"):
                    raise ValueError("в файле нет списка scripts")
                shutil.copy2(f, user_dir / Path(f).name)
                added += 1
            except Exception as ex:
                messagebox.showerror("Добавить нишу", "%s:\n%s" % (Path(f).name, ex))
        if added:
            reload()

    def reload():
        st["niches"] = load_niches(user_dir, lg)
        keep = st["niche"]["id"] if st["niche"] else cfg.get("niche")
        n = next((x for x in st["niches"] if x["id"] == keep), st["niches"][0] if st["niches"] else None)
        draw_chips()
        set_niche(n)

    def draw_chips():
        for w in chips.winfo_children():
            w.destroy()
        if not st["niches"]:
            lbl(chips, "Ниш пока нет. Пришлите ролик-образец — ниша и 100 сценариев появятся здесь.", FN.base, MUTED).pack(
                anchor="w")
        for n in st["niches"]:
            on = st["niche"] is not None and n["id"] == st["niche"]["id"]
            b = RBtn(chips, "%s  · %d" % (n.get("name", n["id"]), len(n["scripts"])), lambda n=n: set_niche(n),
                     variant="seg_on" if on else "seg_off", height=34, pad=14)
            b.pack(side="left", padx=(0, px(8)), pady=(0, px(4)))
        RBtn(chips, "＋ Нишу из файла", import_niche, variant="ghost", height=34, pad=12).pack(side="left", padx=(px(6), 0))
        RBtn(chips, "Папка ниш", lambda: G["open_path"](user_dir), variant="ghost", height=34, pad=12).pack(side="left")

    def draw_passport(n):
        for w in pas.winfo_children():
            w.destroy()
        st["imgs"] = []
        if not n:
            return
        wl = px(900)
        lbl(pas, n.get("name", ""), FN.h3, GOLD_TXT).pack(anchor="w")
        if n.get("name_en"):
            lbl(pas, n["name_en"] + ("  ·  добавлена " + n["added"] if n.get("added") else ""), FN.small, MUTED).pack(anchor="w")
        lbl(pas, n.get("about", ""), FN.base, TEXT, wraplength=wl, justify="left").pack(anchor="w", pady=(px(6), px(10)))
        # образцы
        refs = n.get("refs") or []
        if refs:
            lbl(pas, "Разбор образцов", FN.bold).pack(anchor="w", pady=(0, px(4)))
            for r in refs:
                row = tk.Frame(pas, bg=CARD)
                row.pack(fill="x", pady=(0, px(8)))
                try:
                    from PIL import Image, ImageTk
                    p = Path(n["_dir"]) / r.get("img", "")
                    if r.get("img") and p.exists():
                        im = Image.open(p)
                        im.thumbnail((px(84), px(150)))
                        ph = ImageTk.PhotoImage(im)
                        st["imgs"].append(ph)
                        tk.Label(row, image=ph, bg=CARD, bd=0).pack(side="left", anchor="n", padx=(0, px(12)))
                except Exception:
                    pass
                col = tk.Frame(row, bg=CARD)
                col.pack(side="left", fill="x", expand=True)
                lbl(col, "%s  ·  %s" % (r.get("title", ""), r.get("dur", "")), FN.small_b, TEXT).pack(anchor="w")
                lbl(col, r.get("story", ""), FN.small, MUTED, wraplength=px(780), justify="left").pack(anchor="w")
        # формула
        if n.get("formula"):
            lbl(pas, "Формула ролика", FN.bold).pack(anchor="w", pady=(px(4), px(4)))
            for tm, name, txt in n["formula"]:
                row = tk.Frame(pas, bg=CARD)
                row.pack(fill="x", pady=(0, px(3)))
                lbl(row, tm, FN.small_b, GOLD_TXT, width=11, anchor="w").pack(side="left")
                lbl(row, name, FN.small_b, TEXT, width=14, anchor="w").pack(side="left")
                lbl(row, txt, FN.small, MUTED, wraplength=px(700), justify="left").pack(side="left", fill="x")
        stl = n.get("style") or {}
        if stl.get("palette"):
            lbl(pas, "Стиль", FN.bold).pack(anchor="w", pady=(px(10), px(4)))
            row = tk.Frame(pas, bg=CARD)
            row.pack(fill="x")
            for name, hx in stl["palette"]:
                cell = tk.Frame(row, bg=CARD)
                cell.pack(side="left", padx=(0, px(12)))
                tk.Frame(cell, bg=hx, width=px(34), height=px(22), highlightthickness=1,
                         highlightbackground=BORDER).pack(anchor="w")
                lbl(cell, "%s\n%s" % (name, hx), FN.tiny, MUTED, justify="left").pack(anchor="w")
            for s in stl.get("notes") or []:
                lbl(pas, "•  " + s, FN.small, MUTED, wraplength=wl, justify="left").pack(anchor="w")
        if n.get("music"):
            lbl(pas, "Музыка", FN.bold).pack(anchor="w", pady=(px(10), px(2)))
            lbl(pas, n["music"], FN.small, MUTED, wraplength=wl, justify="left").pack(anchor="w")
        if n.get("why"):
            lbl(pas, "Почему заходит", FN.bold).pack(anchor="w", pady=(px(10), px(2)))
            for s in n["why"]:
                lbl(pas, "•  " + s, FN.small, MUTED, wraplength=wl, justify="left").pack(anchor="w")
        if n.get("hashtags"):
            row = tk.Frame(pas, bg=CARD)
            row.pack(fill="x", pady=(px(10), 0))
            lbl(row, n["hashtags"], FN.small, GOLD_TXT).pack(side="left")
            RBtn(row, "Скопировать хэштеги", lambda: copy(n["hashtags"], "хэштеги"), variant="ghost", height=30,
                 pad=10).pack(side="left", padx=(px(10), 0))

    # ================================================================ 2. список сценариев
    c2 = app.section(inner, "100 сценариев", "Щёлкните сценарий — ниже откроется карточка и съёмка. "
                                             "Поиск ищет по меткам, названиям и тексту.")
    fr = tk.Frame(c2, bg=CARD)
    fr.pack(fill="x", pady=(0, px(8)))
    v_q, v_cat, v_tpl = tk.StringVar(), tk.StringVar(value="Все темы"), tk.StringVar(value="Все шаблоны")
    lbl(fr, "Поиск", FN.small, MUTED).pack(side="left")
    e_q = make_entry(fr)
    e_q.configure(textvariable=v_q, width=26)
    e_q.pack(side="left", padx=(px(6), px(12)), ipady=px(3))
    lbl(fr, "Тема", FN.small, MUTED).pack(side="left")
    cb_cat = combo(fr, v_cat, ["Все темы"], 18)
    cb_cat.pack(side="left", padx=(px(6), px(12)))
    lbl(fr, "Шаблон", FN.small, MUTED).pack(side="left")
    cb_tpl = combo(fr, v_tpl, ["Все шаблоны"], 30)
    cb_tpl.pack(side="left", padx=(px(6), px(12)))
    cnt_lbl = lbl(fr, "", FN.small, MUTED)
    cnt_lbl.pack(side="left")
    tw = tk.Frame(c2, bg=CARD)
    tw.pack(fill="x")
    cols = (("n", "№", 46), ("cat", "Тема", 120), ("label", "Метка в кадре", 260), ("title", "Название", 280),
            ("tpl", "Шаблон", 150))
    tree = ttk.Treeview(tw, columns=[c[0] for c in cols], show="headings", height=12, selectmode="browse")
    for k, cap, w in cols:
        tree.heading(k, text=cap)
        tree.column(k, width=px(w), anchor="w", stretch=k in ("label", "title"))
    sb = ttk.Scrollbar(tw, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="x", expand=True)
    sb.pack(side="left", fill="y")

    def tree_wheel(e):
        d = -1 if getattr(e, "num", 0) == 4 else 1 if getattr(e, "num", 0) == 5 else (-1 if e.delta > 0 else 1)
        tree.yview_scroll(d * 3, "units")
        return "break"
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        tree.bind(seq, tree_wheel)

    def tpl_name(n, key):
        return (n.get("templates") or {}).get(key, key)

    def fill_list(*_a):
        n = st["niche"]
        tree.delete(*tree.get_children())
        st["rows"] = []
        if not n:
            cnt_lbl.configure(text="")
            return
        q = v_q.get().strip().lower()
        cat, tp = v_cat.get(), v_tpl.get()
        for s in n["scripts"]:
            r = s.get("render", {})
            if cat != "Все темы" and s.get("cat") != cat:
                continue
            if tp != "Все шаблоны" and tpl_name(n, r.get("tpl", "")) != tp:
                continue
            if q and q not in json.dumps(s, ensure_ascii=False).lower():
                continue
            tree.insert("", "end", iid=str(s["n"]), values=(s["n"], s.get("cat", ""), s.get("label", ""),
                                                             s.get("title", ""), tpl_name(n, r.get("tpl", "")).split(":")[0]))
            st["rows"].append(s["n"])
        cnt_lbl.configure(text="показано %d из %d" % (len(st["rows"]), len(n["scripts"])))
        if st["sel"] and str(st["sel"]) in tree.get_children():
            tree.selection_set(str(st["sel"]))
            tree.see(str(st["sel"]))

    v_q.trace_add("write", fill_list)
    cb_cat.bind("<<ComboboxSelected>>", fill_list)
    cb_tpl.bind("<<ComboboxSelected>>", fill_list)

    def on_pick(_e=None):
        s_ = tree.selection()
        if s_:
            select(int(s_[0]))
    tree.bind("<<TreeviewSelect>>", on_pick)

    # ================================================================ 3. карточка и съёмка
    c3 = app.section(inner, "Сценарий и съёмка", "")
    det = tk.Frame(c3, bg=CARD)
    det.pack(fill="x")
    nav = tk.Frame(c3, bg=CARD)
    nav.pack(fill="x", pady=(px(10), 0))

    def cur():
        n = st["niche"]
        if not n or not st["sel"]:
            return None
        return next((s for s in n["scripts"] if s["n"] == st["sel"]), None)

    def step(d):
        rows = st["rows"] or [s["n"] for s in (st["niche"] or {}).get("scripts", [])]
        if not rows:
            return
        i = rows.index(st["sel"]) if st["sel"] in rows else -1
        select(rows[(i + d) % len(rows)])
        try:
            tree.selection_set(str(st["sel"]))
            tree.see(str(st["sel"]))
        except Exception:
            pass

    btn(nav, "◀ Пред.", lambda: step(-1), "ghost")
    btn(nav, "След. ▶", lambda: step(1), "ghost")
    btn(nav, "Скопировать сценарий", lambda: cur() and copy(script_text(st["niche"], cur()), "сценарий №%d" % st["sel"]))
    btn(nav, "Скопировать название и хэштеги",
        lambda: cur() and copy("%s %s" % (cur().get("title", ""), st["niche"].get("hashtags", "")), "название и хэштеги"))

    shoot = tk.Frame(c3, bg=CARD)
    shoot.pack(fill="x", pady=(px(14), 0))
    lbl(shoot, "Съёмка ролика", FN.bold).pack(anchor="w")
    note = lbl(shoot, "", FN.small, MUTED, wraplength=px(900), justify="left")
    note.pack(anchor="w", pady=(px(2), px(6)))
    r1 = tk.Frame(shoot, bg=CARD)
    r1.pack(fill="x")
    v_res = tk.StringVar(value=next((a for a, b in RES if b == cfg.get("res")), RES[1][0]))
    v_fps = tk.StringVar(value=next((a for a, b in FPS if b == cfg.get("fps")), FPS[0][0]))
    v_music = tk.StringVar(value=next((a for a, b in MUSIC if b == cfg.get("music")), MUSIC[0][0]))
    v_sfx = tk.BooleanVar(value=bool(cfg.get("sfx", True)))
    v_seed = tk.StringVar(value=str(cfg.get("seed", "1")))
    for cap, var, vals, w in (("Качество", v_res, [a for a, _ in RES], 15), ("Кадры", v_fps, [a for a, _ in FPS], 30),
                              ("Музыка", v_music, [a for a, _ in MUSIC], 18)):
        lbl(r1, cap, FN.small, MUTED).pack(side="left")
        c_ = combo(r1, var, vals, w)
        c_.pack(side="left", padx=(px(6), px(12)))
        if var is v_music:
            cb_music = c_
    tk.Checkbutton(r1, text="Звуки", variable=v_sfx, bg=CARD, fg=TEXT, selectcolor=FIELD, activebackground=CARD,
                   activeforeground=TEXT, font=FN.small, bd=0, highlightthickness=0).pack(side="left", padx=(0, px(12)))
    lbl(r1, "Вариант", FN.small, MUTED).pack(side="left")
    e_seed = make_entry(r1)
    e_seed.configure(textvariable=v_seed, width=4)
    e_seed.pack(side="left", padx=(px(6), 0), ipady=px(3))
    mus_lbl = lbl(shoot, "", FN.small, MUTED)
    mus_lbl.pack(anchor="w", pady=(px(4), 0))

    def on_music(_e=None):
        if dict(MUSIC).get(v_music.get()) == "file":
            f = filedialog.askopenfilename(title="Своя музыка", filetypes=[("Аудио", "*.mp3 *.wav *.m4a *.ogg *.flac"),
                                                                           ("Все файлы", "*.*")])
            if f:
                st["music_file"] = f
            elif not st["music_file"]:
                v_music.set(MUSIC[0][0])
        show_music()
        save_cfg()

    def show_music():
        if dict(MUSIC).get(v_music.get()) == "file" and st["music_file"]:
            mus_lbl.configure(text="Своя музыка: %s (дроп ролика на 12,5 с — подберите трек с ударом около этого места)"
                                   % Path(st["music_file"]).name)
        else:
            mus_lbl.configure(text="")
    cb_music.bind("<<ComboboxSelected>>", on_music)

    r2 = tk.Frame(shoot, bg=CARD)
    r2.pack(fill="x", pady=(px(10), 0))
    prog = lbl(shoot, "", FN.small, MUTED, wraplength=px(900), justify="left")
    board = tk.Frame(shoot, bg=CARD)

    def settings():
        try:
            seed = max(1, min(999, int(v_seed.get().strip() or 1)))
        except ValueError:
            seed = 1
        mus = dict(MUSIC).get(v_music.get(), "phonk")
        mf = st["music_file"] if mus == "file" and st["music_file"] else None
        return dict(res=dict(RES).get(v_res.get(), "1080p"), fps=dict(FPS).get(v_fps.get(), 30),
                    music="phonk" if mus == "file" else mus, music_file=mf, sfx=bool(v_sfx.get()), seed=seed)

    def spec_of(s):
        return dict(s.get("render", {}), label=s.get("label", ""))

    def poll():
        if not st["busy"]:
            return
        if st["prog"]:
            k, txt = st["prog"]
            prog.configure(text="%d%%  ·  %s" % (int(k * 100), txt))
        app.after(300, poll)

    def can_shoot():
        if SP is None:
            messagebox.showerror("Съёмка", "Движок роликов не загрузился: %s\n\nНужны numpy, opencv-python-headless и Pillow "
                                           "(ставит установщик)." % sp_err)
            return False
        if (st["niche"] or {}).get("engine") != "stick_parable":
            messagebox.showinfo("Съёмка", "Для этой ниши съёмка в программе пока не встроена — сценарии можно копировать "
                                          "и снимать вручную.")
            return False
        if st["busy"]:
            return False
        return True

    def out_file(s):
        d = out_root / st["niche"]["id"]
        d.mkdir(parents=True, exist_ok=True)
        return d / ("%03d_%s.mp4" % (s["n"], slug(s.get("title") or s.get("label"))))

    def do_preview():
        s = cur()
        if not s or not can_shoot():
            return
        st.update(busy=True, prog=(0.3, "рисую 4 кадра: хук, боль, дроп, финал"))
        poll()
        seed = settings()["seed"]

        def work():
            try:
                return SP.preview(spec_of(s), (1.6, 7.6, 15.0, 27.8), width=px(170), seed=seed)
            except Exception as ex:
                lg("ОШИБКА: Тренд ниши, предпросмотр: %s" % ex)
                return None

        def done(imgs):
            st.update(busy=False, prog=None)
            for w in board.winfo_children():
                w.destroy()
            st["board"] = []
            if not imgs:
                prog.configure(text="Предпросмотр не получился — подробности в журнале.")
                return
            from PIL import Image, ImageTk
            for i, b in enumerate(imgs):
                ph = ImageTk.PhotoImage(Image.open(io.BytesIO(b)))
                st["board"].append(ph)
                tk.Label(board, image=ph, bg=CARD, bd=0).grid(row=0, column=i, padx=px(4))
            prog.configure(text="Предпросмотр №%d: хук, боль, дроп, финал. Нравится — жмите «Снять ролик»." % s["n"])
        app.bg(work, done)

    def run_batch(items):
        if not items or not can_shoot():
            return
        save_cfg()
        o = settings()
        n = st["niche"]
        st.update(busy=True, stop=False, prog=(0.0, "запуск"))
        poll()

        def work():
            made, errs = [], []
            try:
                return _work(made, errs)
            except Exception as ex:          # чтобы вкладка не осталась «занятой»
                errs.append(str(ex))
                return made, errs

        def _work(made, errs):
            for k, s in enumerate(items):
                if st["stop"]:
                    break
                f = out_file(s)

                def pr(x, txt, k=k, s=s):
                    st["prog"] = ((k + x) / len(items), "ролик %d из %d · №%d %s · %s" % (k + 1, len(items), s["n"],
                                                                                        s.get("label", ""), txt))
                try:
                    rep = SP.render(spec_of(s), f, fps=o["fps"], res=o["res"], music=o["music"],
                                    music_file=o["music_file"], sfx=o["sfx"], seed=o["seed"], log=lg, progress=pr,
                                    stop=lambda: st["stop"])
                    desc = "%s\n\n%s\n\n%s" % (s.get("title", ""), n.get("hashtags", ""), script_text(n, s))
                    f.with_suffix(".txt").write_text(desc, encoding="utf-8")
                    made.append((f, rep))
                    lg("ГОТОВО: Тренд ниши — %s" % f)
                except Exception as ex:
                    if st["stop"]:
                        break
                    errs.append("№%d: %s" % (s["n"], ex))
                    lg("ОШИБКА: Тренд ниши №%d: %s" % (s["n"], ex))
            return made, errs

        def done(res):
            st.update(busy=False, prog=None)
            made, errs = res or ([], ["неизвестная ошибка"])
            bad = [f.name for f, r in made if not r.get("ok")]
            txt = "Готово роликов: %d" % len(made)
            if made:
                txt += " · %s" % made[-1][0].name
            if bad:
                txt += " · проверьте кадры: " + ", ".join(bad[:5])
            if errs:
                txt += " · ошибки: " + "; ".join(errs[:3])
            if st["stop"]:
                txt = "Остановлено. " + txt
            prog.configure(text=txt)
            if made:
                G["open_path"](made[-1][0].parent)
        app.bg(work, done)

    def do_one():
        s = cur()
        if s:
            run_batch([s])

    def do_batch():
        n = st["niche"]
        if not n:
            return
        try:
            a, b = int(v_from.get()), int(v_to.get())
        except ValueError:
            messagebox.showerror("Пачка", "Укажите номера сценариев цифрами, например 1 и 10.")
            return
        a, b = min(a, b), max(a, b)
        items = [s for s in n["scripts"] if a <= s["n"] <= b]
        if not items:
            messagebox.showinfo("Пачка", "В этом диапазоне нет сценариев.")
            return
        o = settings()
        per = {30: 1.8, 60: 3.6}.get(o["fps"], 2) * {"720p": 0.5, "1080p": 1.0, "1440p": 1.8}.get(o["res"], 1)
        if len(items) > 3 and not messagebox.askyesno(
                "Пачка", "Снять %d роликов (№%d–%d)?\nПримерно %d мин на этом компьютере. Остановить можно кнопкой «Стоп»."
                         % (len(items), a, b, int(len(items) * per + 0.5))):
            return
        run_batch(items)

    def do_stop():
        if st["busy"]:
            st["stop"] = True
            prog.configure(text="Останавливаю…")

    btn(r2, "Предпросмотр", do_preview)
    btn(r2, "Снять ролик", do_one, "primary")
    lbl(r2, "Пачка №", FN.small, MUTED).pack(side="left", padx=(px(8), 0))
    v_from, v_to = tk.StringVar(value="1"), tk.StringVar(value="10")
    for v in (v_from, v_to):
        e = make_entry(r2)
        e.configure(textvariable=v, width=4)
        e.pack(side="left", padx=(px(6), px(2)), ipady=px(3))
    btn(r2, "Снять пачку", do_batch)
    btn(r2, "Стоп", do_stop, "ghost")
    btn(r2, "Папка роликов", lambda: G["open_path"](out_root / st["niche"]["id"] if st["niche"] else out_root), "ghost")
    prog.pack(anchor="w", pady=(px(8), 0))
    board.pack(anchor="w", pady=(px(8), 0))

    def select(num):
        st["sel"] = num
        for w in det.winfo_children():
            w.destroy()
        s = cur()
        if not s:
            lbl(det, "Выберите сценарий в списке выше.", FN.base, MUTED).pack(anchor="w")
            return
        n = st["niche"]
        r = s.get("render", {})
        top = tk.Frame(det, bg=CARD)
        top.pack(fill="x")
        lbl(top, "№%d" % s["n"], FN.h2, GOLD_TXT).pack(side="left")
        lbl(top, "  " + s.get("label", ""), FN.h2, TEXT).pack(side="left")
        lbl(det, "%s  ·  %s  ·  шаблон: %s" % (s.get("title", ""), s.get("cat", ""), tpl_name(n, r.get("tpl", ""))),
            FN.small, MUTED).pack(anchor="w", pady=(px(2), px(8)))
        for tm, name, key in BEATS:
            if not s.get(key):
                continue
            row = tk.Frame(det, bg=CARD)
            row.pack(fill="x", pady=(0, px(4)))
            lbl(row, tm, FN.small_b, GOLD_TXT, width=9, anchor="w").pack(side="left", anchor="n")
            lbl(row, name, FN.small_b, TEXT, width=8, anchor="w").pack(side="left", anchor="n")
            lbl(row, s[key], FN.base, TEXT, wraplength=px(760), justify="left").pack(side="left", fill="x")
        extra = []
        if r.get("words"):
            extra.append("Насмешки: " + "  /  ".join(r["words"]))
        if r.get("after"):
            extra.append("После победы: " + "  /  ".join(r["after"]))
        if r.get("end"):
            extra.append("Финальная надпись: " + r["end"])
        for x in extra:
            lbl(det, x, FN.small, MUTED, wraplength=px(900), justify="left").pack(anchor="w")
        save_cfg()

    def set_niche(n):
        st["niche"] = n
        draw_chips()
        draw_passport(n)
        if n:
            cats = ["Все темы"] + sorted({s.get("cat", "") for s in n["scripts"] if s.get("cat")},
                                        key=lambda c: min(x["n"] for x in n["scripts"] if x.get("cat") == c))
            cb_cat.configure(values=cats)
            tps = ["Все шаблоны"] + sorted({tpl_name(n, s.get("render", {}).get("tpl", "")) for s in n["scripts"]})
            cb_tpl.configure(values=tps)
        v_cat.set("Все темы")
        v_tpl.set("Все шаблоны")
        want = cfg.get("n") if (n and n["id"] == cfg.get("niche")) else 1
        st["sel"] = want if n and any(s["n"] == want for s in n["scripts"]) else (n["scripts"][0]["n"] if n else None)
        fill_list()
        if n and n.get("engine") == "stick_parable":
            note.configure(text=("Ролик 9:16 на 30 секунд со своей музыкой и звуками (дроп на 12,5 с), надписи на английском, "
                                 "как в образцах. Сцена берётся из шаблона сценария, подписи, насмешки и табло — из сценария. "
                                 "Ролики и описание к ним (.txt) сохраняются в папку «Папка роликов». "
                                 "Поле «Вариант» меняет мелодию и мелкие детали.") +
                           ("" if SP else "  Движок не загрузился: %s" % sp_err))
        else:
            note.configure(text="Для этой ниши съёмка в программе пока не встроена: копируйте сценарии и снимайте вручную.")
        if st["sel"]:
            select(st["sel"])
        else:
            for w in det.winfo_children():
                w.destroy()

    show_music()
    reload()
