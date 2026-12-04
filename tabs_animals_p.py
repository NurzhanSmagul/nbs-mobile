# -*- coding: utf-8 -*-
"""Вкладка «Мир животных» для StoryVideo AI PREMIUM: вертикальные ролики про животных и эволюцию (предки волка и т. п.).
Подключается из app.py: tabs_animals_p.build(app, page, globals())"""
import json
import time
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import animal2d as A
except Exception as _e:
    A, _AERR = None, _e


def build(app, page, G):
    lbl, px, FN = G["lbl"], G["px"], G["FN"]
    RBtn, make_entry, make_text = G["RBtn"], G["make_entry"], G["make_text"]
    MUTED, TEXT, CARD = G["MUTED"], G["TEXT"], G["CARD"]
    root = G["OUT_ROOT"] / "animal_world"
    inner = app.page_scroll(page)
    if A is None:
        app.section(inner, "Мир животных", "Модуль animal2d не загрузился: %s" % _AERR)
        return
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    lib = root / "animals_library.json"
    st = {"cfg": None, "opts": {}}
    app.aw_topic = tk.StringVar(value="Предки волка")
    app.aw_lang = tk.StringVar(value="Русский")
    app.aw_voice = tk.StringVar()
    app.aw_size = tk.StringVar(value="720x1280")
    app.aw_fps = tk.StringVar(value="30")
    app.aw_voice_on = tk.BooleanVar(value=True)
    app.aw_part = tk.StringVar(value="")
    lg = app.log

    def save_lib():
        try:
            lib.write_text(json.dumps((st["cfg"] or {}).get("animals", {}), ensure_ascii=False, indent=1, default=list), encoding="utf-8")
        except Exception:
            pass

    def combo(parent, var, values, w):
        return ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=w)

    def btn(parent, text, cmd, var="secondary"):
        b = RBtn(parent, text, cmd, variant=var, height=38, pad=16)
        b.pack(side="left", padx=(0, px(8)))
        return b

    # 1 тема и сценарий
    c1 = app.section(inner, "Мир животных: вертикальные ролики 9:16",
                     "Как в вашем примере: разрез грунта с норой, счётчик лет с прокруткой цифр, плашки с названием, слова-субтитры по одному (ключевое жёлтым), смена палитры по эпохам, плавные наезды камеры, вспышка при скачке во времени, звуки и голос. "
                     "Всё рисуется само. Готовые темы без ключа: «Предки волка», «Предки кошки», «Предки лошади», «Тринаксодон и брумистега», «Малыш тираннозавр» (жизнь с яйца, ролик для Shorts). Для любой другой темы нужен ключ Anthropic, иначе сцены собираются по вашему тексту грубее.")
    lbl(c1, "1. Тема и текст", FN.bold).pack(anchor="w")
    r = tk.Frame(c1, bg=CARD)
    r.pack(fill="x", pady=(px(6), px(4)))
    lbl(r, "Тема", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.aw_topic, width=34)
    e.pack(side="left", ipady=px(3))
    lbl(r, "Язык", FN.small, MUTED).pack(side="left", padx=(px(14), px(6)))
    cb = combo(r, app.aw_lang, list(G["LANGS"]), 22)
    cb.pack(side="left")
    lbl(c1, "Свой текст (необязательно: абзац = сцена, ключевое слово между звёздочками *так*; пусто = тему напишет шаблон или Claude)", FN.small, MUTED).pack(anchor="w")
    app.aw_text = make_text(c1, 7)
    app.aw_text.pack(fill="x", pady=(px(4), px(6)))

    def make():
        topic = app.aw_topic.get().strip()
        txt = app.aw_text.get("1.0", "end").strip()
        if not topic and not txt:
            return messagebox.showinfo("Тема", "Напишите тему или текст.")
        key = app.akey.get().strip()

        def work():
            if key:
                try:
                    return A.plan_with_claude(topic, txt, lambda sy, u: G["claude_text"](key, sy, u, 8000, "animal world"), log=lg), "Claude"
                except Exception as ex:
                    lg("Claude не справился (%s), собираю без него" % str(ex)[:80])
            return A.plan_offline(txt, topic), "без ключа"

        def done(res):
            cfg, how = res
            if not cfg["scenes"]:
                return messagebox.showinfo("Тема", "Для этой темы нет шаблона. Вставьте свой текст или введите ключ Anthropic.")
            st["cfg"] = cfg
            A.autofix(cfg, A.analyze(cfg))
            fill_animals()
            fill_voice()
            show_plan()
            save_lib()
            lg("ГОТОВО: сценарий готов (%s): сцен %d, около %.0f с" % (how, len(cfg["scenes"]), sum(x["dur"] for x in cfg["scenes"])))
        app.bg(work, done)
    r = tk.Frame(c1, bg=CARD)
    r.pack(fill="x")
    btn(r, "Создать сценарий", make, "primary")

    # 2 животные
    c2 = app.section(inner, "2. Животные", "Недостающих животных программа рисует сама и запоминает. Лист показывает всех героев ролика.")
    app.aw_list = tk.Listbox(c2, height=7, bg="#1A1A1F", fg=TEXT, bd=0, highlightthickness=1, font=FN.base, activestyle="none")
    app.aw_list.pack(fill="x", pady=(0, px(6)))

    def fill_animals():
        app.aw_list.delete(0, "end")
        if not st["cfg"]:
            return
        seen = []
        for s in st["cfg"]["scenes"]:
            for a in s["animals"]:
                if a["species"] not in seen:
                    seen.append(a["species"])
        for k in seen:
            app.aw_list.insert("end", "%s  —  %s" % (k, A.spec_of(st["cfg"], k).get("name", k)))

    def sheet():
        if not st["cfg"]:
            return messagebox.showinfo("Животные", "Сначала создайте сценарий.")
        from PIL import Image
        cfg = st["cfg"]
        keys = []
        for s in cfg["scenes"]:
            for a in s["animals"]:
                if a["species"] not in keys:
                    keys.append(a["species"])
        p = root / "animals.png"

        def work():
            sh = Image.new("RGB", (1440, 300 * ((len(keys) + 2) // 3) + 20), (236, 224, 200))
            from PIL import ImageDraw
            dd = ImageDraw.Draw(sh)
            for i, k in enumerate(keys):
                im, (cx, fy) = A.sprite(A.spec_of(cfg, k), 400, 0, "stand", False)
                x, y = (i % 3) * 480 + 20, (i // 3) * 300 + 10
                sh.paste(im, (x, y), im)
                dd.text((x + 10, y + 255), A.spec_of(cfg, k).get("name", k), font=A.F.font(24), fill=(50, 40, 36))
            sh.save(str(p))
            return p

        def done(_):
            lg("ГОТОВО: лист животных")
            G["open_path"](root)
        app.bg(work, done)
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x")
    btn(r, "Нарисовать лист животных", sheet)

    # 3 озвучка
    c3 = app.section(inner, "3. Озвучка", "Один голос диктора. Подходящие голоса стоят сверху. Слова на экране ложатся на реальную речь.")
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x")
    app.aw_vbox = combo(r, app.aw_voice, [], 60)
    app.aw_vbox.pack(side="left")

    def fill_voice():
        opts = dict(G["voices_for"](app.aw_lang.get()))
        st["opts"] = opts
        names = list(opts)
        male = [k for k in names if "муж" in k.lower()] or names
        app.aw_vbox.configure(values=male + [k for k in names if k not in male])
        if not app.aw_voice.get() or app.aw_voice.get() not in names:
            app.aw_voice.set(male[0] if male else "")
    cb.bind("<<ComboboxSelected>>", lambda e: fill_voice())
    fill_voice()

    def test_voice():
        vid = st["opts"].get(app.aw_voice.get())
        out = str(root / "voice_test.mp3")
        okey = app.okey.get().strip() or None

        def work():
            G["make_voice"]("Миллионы лет назад всё было иначе.", vid, out, okey, lg)
            return out
        app.bg(work, lambda p: (lg("ГОТОВО: проба голоса"), G["open_path"](p)))
    btn(r, "Послушать", test_voice, "ghost")

    # 4 сцены
    c4 = app.section(inner, "4. Сцены, движение и звуки", "Создаются по сценарию: дата-счётчик, название, зверь идёт или спит в норе, камера, шаги, фон эпохи, музыка. Чтобы пересоздать — «Создать сценарий».")
    app.aw_plan = make_text(c4, 10)
    app.aw_plan.pack(fill="x")

    def show_plan():
        app.aw_plan.delete("1.0", "end")
        cfg = st["cfg"]
        if not cfg:
            return
        out = []
        for i, sc in enumerate(cfg["scenes"], 1):
            era = ("; %s лет назад" % sc["era"]["value"]) if sc.get("era") else ""
            an = ", ".join("%s (%s)" % (a["species"], a["act"]) for a in sc["animals"]) or "—"
            out.append("%d. [%s, %s, %.0f с, камера %s%s] %s | %s" % (i, sc["view"], sc["pal"], sc["dur"], sc["cam"].get("type"), era, an, sc["text"][:70]))
        app.aw_plan.insert("1.0", "\n".join(out))

    # 5 предпросмотр
    c5 = app.section(inner, "5. Предпросмотр и дефекты", "Контактный лист кадров и список замечаний: слишком длинные названия, текст не успевает, нет норы, статичные сцены. Часть исправляется кнопкой.")
    app.aw_rep = make_text(c5, 8)
    app.aw_rep.pack(fill="x", pady=(0, px(6)))

    def check_now():
        if not st["cfg"]:
            return messagebox.showinfo("Предпросмотр", "Сначала создайте сценарий.")
        cfg = st["cfg"]
        out = root / "preview.png"

        def work():
            iss = A.analyze(cfg)
            A.preview(cfg, str(out))
            return iss

        def done(iss):
            app.aw_rep.delete("1.0", "end")
            if not iss:
                app.aw_rep.insert("1.0", "Дефектов в сценарии не найдено. Контактный лист: %s" % out)
            else:
                app.aw_rep.insert("1.0", "Найдено замечаний: %d\n\n" % len(iss) + "\n".join("• сцена %d: %s%s" % (x["scene"], x["msg"], "" if x["fixable"] else "  [решить вручную]") for x in iss))
            lg("ГОТОВО: предпросмотр, замечаний: %d" % len(iss))
            G["open_path"](root)
        app.bg(work, done)

    def fix_now():
        if not st["cfg"]:
            return
        d_ = A.autofix(st["cfg"], A.analyze(st["cfg"]))
        app.aw_rep.delete("1.0", "end")
        app.aw_rep.insert("1.0", "Исправлено:\n" + ("\n".join("• " + x for x in d_) or "нечего исправлять"))
        show_plan()
        fill_animals()
        save_lib()
    r = tk.Frame(c5, bg=CARD)
    r.pack(fill="x")
    btn(r, "Предпросмотр + найти дефекты", check_now, "primary")
    btn(r, "Исправить автоматически", fix_now, "secondary")

    # 6 рендер
    c6 = app.section(inner, "6. Рендер", "Видео 9:16 для Shorts, Reels и TikTok. Перед рендером программа сама исправляет найденные дефекты, после рендера проверяет видео. Для начала нарисуйте 1–2 сцены («Только сцены»).")
    r = tk.Frame(c6, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Размер", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    combo(r, app.aw_size, ["540x960", "720x1280", "1080x1920"], 10).pack(side="left")
    lbl(r, "Кадров/с", FN.small, MUTED).pack(side="left", padx=(px(12), px(6)))
    combo(r, app.aw_fps, ["24", "30", "60"], 4).pack(side="left")
    tk.Checkbutton(r, text="Озвучка голосом", variable=app.aw_voice_on, bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD, activeforeground=TEXT, font=FN.small).pack(side="left", padx=px(12))
    lbl(r, "Только сцены (1-3)", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.aw_part, width=8)
    e.pack(side="left", ipady=px(3))
    app.aw_final = make_text(c6, 6)
    app.aw_final.pack(fill="x", pady=(px(8), px(6)))

    def render():
        if not st["cfg"]:
            return messagebox.showinfo("Рендер", "Сначала создайте сценарий.")
        cfg = st["cfg"]
        A.autofix(cfg, A.analyze(cfg))
        w_, h_ = [int(x) for x in app.aw_size.get().split("x")]
        fps = int(app.aw_fps.get())
        only = None
        pt = app.aw_part.get().strip()
        if pt:
            try:
                a, _, b_ = pt.partition("-")
                only = list(range(int(a) - 1, int(b_ or a)))
            except Exception:
                return messagebox.showerror("Сцены", "Формат: 1-3")
        voice = vfn = None
        if app.aw_voice_on.get():
            voice = st["opts"].get(app.aw_voice.get())
            okey = app.okey.get().strip() or None
            vfn = lambda t, vid, path: G["make_voice"](t, vid, path, okey, lg)
        folder = root / time.strftime("%Y%m%d_%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        out = str(folder / "animal_video.mp4")
        save_lib()
        (folder / "scenario_data.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1, default=list), encoding="utf-8")

        def work():
            res = A.render(cfg, out, w_, h_, fps, ffmpeg="ffmpeg", voice=voice, voice_fn=vfn, log=lg, only=only)
            return res, A.post_check(out, "ffmpeg", cfg, expect_voice=bool(voice))

        def done(x):
            res, rep = x
            app.aw_final.delete("1.0", "end")
            app.aw_final.insert("1.0", "Готово: %s\nДлина: %.0f с\n\n%s" % (out, res["dur"], ("Проверка видео, замечания:\n" + "\n".join("• " + y for y in rep)) if rep else "Проверка видео: замечаний нет."))
            lg("ГОТОВО: ролик %s" % out)
            G["open_path"](folder)
        app.bg(work, done)
    r = tk.Frame(c6, bg=CARD)
    r.pack(fill="x")
    btn(r, "Нарисовать ролик", render, "primary")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
