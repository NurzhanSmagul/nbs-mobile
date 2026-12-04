# -*- coding: utf-8 -*-
"""Вкладка «Мульт-истории»: любой текст -> мультфильм на своём движке NBS TOON. Без ключей и без интернета
(голос через API — только если пользователь сам выберет). Движок: toon_engine.py + toonfilm/ + toon_words.py."""
import io
import json
import os
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    import toon_engine as TE
    _ERR = ""
except Exception as _e:      # numpy/playwright могут отсутствовать
    TE = None
    _ERR = str(_e)

FORMATS = [("Вертикаль 9:16 (Shorts, TikTok, Reels)", "9x16"), ("Горизонталь 16:9 (YouTube)", "16x9"), ("Квадрат 1:1", "1x1")]
MUSIC = [("Авто по сюжету", "auto"), ("Спокойная", "calm"), ("Эпическая", "epic"), ("Тайна", "mystery"), ("Грустная", "sad"), ("Напряжение", "tension"), ("Без музыки", "none")]
VOICES = [("Без голоса: субтитры + музыка (бесплатно)", "none"), ("Свой голос: файл записи (бесплатно)", "file"), ("Голос компьютера (бесплатно, без интернета)", "system"),
          ("Google AI Studio (нужен ключ в настройках)", "google"), ("ElevenLabs (нужен ключ в настройках)", "eleven")]
try:
    import toon_texts as _TT
except Exception:
    _TT = None
try:
    import toon_universe as _TU
except Exception:
    _TU = None
PREV_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "toon_previews")
try:
    from toon_niches import NICHES
except Exception:
    NICHES = [{"name": "Своя история (без шаблона)", "style": "toon", "title": "", "text": ""}]
try:
    import toon_engine as _TE0
    STYLES = [("%d. %s" % (i + 1, d[1]), d[0]) for i, d in enumerate(_TE0.DRAWS)]
    BASE_OF = {d[0]: d[2] for d in _TE0.DRAWS}
    COLORS = [("Без фильтра", "")] + [(l[1], l[0]) for l in _TE0.LOOKS if l[3]]
    LOOK_BASE = {l[0]: l[2] for l in _TE0.LOOKS}
except Exception:
    STYLES = [("Мультфильм (цветной)", "toon"), ("Кино «Что если» (силуэты, свет, счётчик)", "cine")]
    BASE_OF = {"toon": "toon", "cine": "cine"}
    COLORS = [("Без фильтра", "")]
    LOOK_BASE = {}
EXAMPLE_CINE = """Ты просыпаешься дома и смотришь на часы.
День 1. Ты щёлкаешь пальцами — и время останавливается на 10 секунд.
Ты идёшь по улице. Машины замерли. Птицы висят в небе.
День 2. Теперь у тебя 20 секунд. В магазине ты берёшь яблоко и кладёшь деньги на кассу.
День 5. 50 секунд. В школе учитель замер у доски. Ты смеёшься.
День 10. 100 секунд. В парке мальчик падает с велосипеда. Ты ловишь его.
Мама мальчика плачет от радости. Она не понимает, как ты успел.
День 30. 300 секунд. В банке вор хватает мешок с деньгами.
Ты останавливаешь время и забираешь мешок. Полицейский арестует вора.
День 100. Ночью ты сидишь один на крыше. Город замер.
Ты понимаешь: пока мир стоит, ты стареешь один.
Ты щёлкаешь пальцами в последний раз. Время идёт. Ты улыбаешься.
А ты бы остановил время?"""
EXAMPLE_CINE_TITLE = "Что если ты мог останавливать время?"
EXAMPLE = """Жил в степи жадный хан Жанибек. У него был сундук, полный золота.
Однажды ночью к юрте подкрался хитрый вор.
— Отдай мне золото! — закричал вор.
Хан испугался и задрожал.
Но тут прискакал батыр Ерлан на коне.
Батыр ударил вора мечом.
Вор упал и заплакал.
— Спасибо тебе, батыр! — сказал хан и подарил ему кольцо.
Утром в ауле был большой праздник. Все танцевали и смеялись."""
HELP = ("Пишите историю обычными предложениями — на русском, казахском или английском. Движок сам находит героев, места, действия, эмоции и предметы "
        "и ставит сцены. Подсказки (не озвучиваются): [лес, ночь, дождь] — место, время, погода;  [Айдар: батыр] — кто такой герой;  «Хан: текст» — реплика героя. "
        "Предметы появляются в кадре на своём слове, фон меняется на слове с названием места. Чего движок не узнал — покажет проще (герой и субтитры).")


def build(app, page, G):
    lbl, px, FN = G["lbl"], G["px"], G["FN"]
    RBtn, make_entry, make_text = G["RBtn"], G["make_entry"], G["make_text"]
    MUTED, CARD = G["MUTED"], G["CARD"]
    inner = app.page_scroll(page)
    if TE is None:
        app.section(inner, "Мульт-истории", "Движок не загрузился: %s" % _ERR)
        return
    root = G["OUT_ROOT"] / "toon"
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    last = root / "last_settings.json"
    TE.USER_SHAPES = str(root / "my_objects.json")
    TE.lex(reload=True)
    lg = app.log
    st = {"busy": False, "stop": False, "prog": None, "thumbs": [], "voice_file": ""}

    def combo(parent, var, values, w):
        return ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=w)

    def btn(parent, text, cmd, var="secondary"):
        b = RBtn(parent, text, cmd, variant=var, height=38, pad=16)
        b.pack(side="left", padx=(0, px(8)))
        return b

    # ---------------- 1. история
    c1 = app.section(inner, "Мультики без расхода: любой текст → мультфильм",
                     "Свой движок NBS TOON: персонажи, места, анимация, камера, субтитры и звук делаются кодом на вашем компьютере. "
                     "Ключи и интернет не нужны. Нужен браузер Edge или Chrome (как для 3D Шариков).")
    lbl(c1, "1. История", FN.bold).pack(anchor="w")
    txt = make_text(c1, 12)
    txt.pack(fill="x", pady=(px(6), px(4)))
    lbl(c1, HELP, FN.small, MUTED, wraplength=px(880), justify="left").pack(anchor="w")
    r = tk.Frame(c1, bg=CARD)
    r.pack(fill="x", pady=(px(8), 0))

    app.tn_niche = tk.StringVar(value=NICHES[0]["name"])
    lbl(r, "Ниша", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_niche, [n["name"] for n in NICHES], 36).pack(side="left", padx=(px(6), px(10)))

    def put_example():
        n = next((x for x in NICHES if x["name"] == app.tn_niche.get()), NICHES[0])
        if n.get("note"):
            messagebox.showinfo("Ниша", n["note"])
            return
        num = next((i for i, x in enumerate(NICHES) if x["name"] == n["name"]), 0)
        try:
            k = max(1, min(100, int(app.tn_var.get().strip() or 1)))
        except ValueError:
            k = 1
        app.tn_var.set(str(k))
        v = _TT.variant(num, k) if (_TT and num) else None
        if v:      # один из 100 готовых текстов ниши
            n = dict(n, title=v["title"], text=v["text"])
        if not n["text"]:      # «Своя история»: пример под выбранный стиль
            cine = BASE_OF.get(dict(STYLES).get(app.tn_style.get()), "toon") == "cine"
            n = {"style": dict(STYLES).get(app.tn_style.get(), "toon"), "title": EXAMPLE_CINE_TITLE if cine else "", "text": EXAMPLE_CINE if cine else EXAMPLE}
        txt.delete("1.0", "end")
        txt.insert("1.0", EXAMPLE if n["text"] == "__EXAMPLE__" else n["text"])
        want = "sil" if LOOK_BASE.get(n["style"], BASE_OF.get(n["style"], "toon")) == "cine" else None
        cur = dict(STYLES).get(app.tn_style.get(), "classic_ink")
        if n["style"] in BASE_OF:
            want = n["style"]
        elif want is None and BASE_OF.get(cur) == "cine":
            want = "classic_ink"
        if want:
            app.tn_style.set(next((a for a, b in STYLES if b == want), STYLES[0][0]))
        app.tn_color.set(next((a for a, b in COLORS if b == n["style"]), COLORS[0][0]))
        app.tn_title.set(n["title"])
    app.tn_var = tk.StringVar(value="1")
    lbl(r, "Текст №", FN.small, MUTED).pack(side="left")
    e = make_entry(r)
    e.configure(textvariable=app.tn_var, width=4)
    e.pack(side="left", padx=(px(6), px(10)))
    btn(r, "Вставить пример ниши", put_example, "ghost")

    def next_text():
        try:
            k = int(app.tn_var.get().strip() or 0)
        except ValueError:
            k = 0
        app.tn_var.set(str(k % 100 + 1))
        put_example()
    btn(r, "Следующий текст ▶", next_text, "ghost")

    if _TU:
        UNI = _TU.all_niches()
        r2 = tk.Frame(c1, bg=CARD)
        r2.pack(fill="x", pady=(px(8), 0))
        app.tu_cat = tk.StringVar(value=UNI[0]["name"])
        app.tu_topic = tk.StringVar(value="")
        app.tu_own = tk.StringVar(value="")
        app.tu_len = tk.StringVar(value=_TU.LENGTHS[1][0])
        app.tu_lang = tk.StringVar(value=_TU.LANGS[0][0])
        app.tu_tone = tk.StringVar(value=_TU.TONES[0])
        app.tu_heroes = tk.StringVar(value="2")
        st["tu_k"] = 0
        lbl(r2, "Категория YouTube", FN.small, MUTED).pack(side="left")
        cat_box = combo(r2, app.tu_cat, [n["name"] for n in UNI], 34)
        cat_box.pack(side="left", padx=(px(6), px(10)))
        lbl(r2, "Тема", FN.small, MUTED).pack(side="left")
        topic_box = combo(r2, app.tu_topic, [], 44)
        topic_box.pack(side="left", padx=(px(6), px(10)))
        r3 = tk.Frame(c1, bg=CARD)
        r3.pack(fill="x", pady=(px(6), 0))
        lbl(r3, "Своя тема", FN.small, MUTED).pack(side="left")
        e = make_entry(r3)
        e.configure(textvariable=app.tu_own, width=22)
        e.pack(side="left", padx=(px(6), px(10)))
        for cap, var, vals, w in (("Длина", app.tu_len, [x[0] for x in _TU.LENGTHS], 11), ("Язык", app.tu_lang, [x[0] for x in _TU.LANGS], 9),
                                  ("Тон", app.tu_tone, _TU.TONES, 18), ("Героев", app.tu_heroes, ["1", "2", "3", "4"], 3)):
            lbl(r3, cap, FN.small, MUTED).pack(side="left")
            combo(r3, var, vals, w).pack(side="left", padx=(px(6), px(10)))
        r4 = tk.Frame(c1, bg=CARD)
        r4.pack(fill="x", pady=(px(6), 0))

        def cur_cat():
            return next((n for n in _TU.all_niches() if n["name"] == app.tu_cat.get()), UNI[0])

        def fill_topics(*_a):
            n = cur_cat()
            vals = ["%d. %s" % (i + 1, d["title"]) for i, d in enumerate(_TU.ideas(n))]
            try:
                topic_box.configure(values=vals)
            except Exception:
                pass
            app.tu_topic.set(vals[0])
        try:
            app.tu_cat.trace_add("write", fill_topics)
        except Exception:
            pass
        fill_topics()

        def cur_topic():
            own = app.tu_own.get().strip()
            if own:
                return own, own
            n = cur_cat()
            ids = _TU.ideas(n)
            try:
                d = ids[int(app.tu_topic.get().split(".", 1)[0]) - 1]
            except Exception:
                d = ids[0]
            return d["title"], d["topic"]

        def put_script(d, note):
            txt.delete("1.0", "end")
            txt.insert("1.0", d["text"])
            app.tn_title.set(d.get("title") or "")
            if d.get("draw"):
                app.tn_style.set(next((a for a, b in STYLES if b == d["draw"]), STYLES[0][0]))
                app.tn_color.set(COLORS[0][0])
            prog.configure(text=note)

        def script_free():
            n = cur_cat()
            st["tu_k"] += 1
            d = _TU.offline_script(n, st["tu_k"])
            if not d:
                messagebox.showinfo("Сценарий без ключа", "Для категории «%s» готовых текстов нет: её темы требуют фактов.\n\nНажмите «Сценарий ИИ» — нужен ключ Google AI Studio (вкладка «Настройки»)." % n["ru"])
                return
            put_script(d, "Вставлен готовый текст категории «%s» (№%d). Жмите ещё раз — будет следующий." % (n["ru"], st["tu_k"]))

        def script_ai():
            if st["busy"]:
                return
            key = app.gkey.get().strip()
            if not key:
                messagebox.showinfo("Сценарий ИИ", "Нужен ключ Google AI Studio (вкладка «Настройки»). У ключа есть бесплатный дневной лимит.")
                return
            n = cur_cat()
            title, topic = cur_topic()
            words = dict(_TU.LENGTHS).get(app.tu_len.get(), 140)
            cine = BASE_OF.get(dict(STYLES).get(app.tn_style.get()), "toon") == "cine"
            st.update(busy=True, prog=(0.3, "ИИ пишет сценарий: %s" % title[:60]))
            poll()

            def work():
                try:
                    return _TU.ai_script(key, n, title if title != topic else topic, words, app.tu_lang.get(), app.tu_tone.get(), app.tu_heroes.get(), cine), None
                except Exception as ex:
                    return None, str(ex)

            def done(x):
                st["busy"] = False
                d, err = x if x else (None, "неизвестная ошибка")
                if d is None:
                    prog.configure(text="ИИ не ответил: %s" % err[:200])
                    lg("ОШИБКА: сценарий ИИ: %s" % err)
                    return
                if cine:
                    d["draw"] = None
                put_script(d, "Сценарий ИИ готов: %d слов. Карточка (заголовки, обложка, звуки) сохранена в папке." % len(d["text"].split()))
                try:
                    p = root / ("scenario_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
                    p.write_text(_TU.card(d), encoding="utf-8")
                    lg("Сценарий ИИ: карточка — %s" % p)
                except Exception as ex:
                    lg("Сценарий ИИ: не сохранил карточку: %s" % ex)
            app.bg(work, done)

        def save_passport():      # паспорт открывается внутри программы
            n = cur_cat()
            try:
                import toon_passport as TP
                TP.open_passport(page, n, {"put_script": lambda d: put_script(d, "Сценарий из идеи вставлен. Допишите факты и жмите «Предпросмотр» или «Снять ролик»."),
                                           "make_video": lambda: do_render(), "get_key": lambda: app.gkey.get().strip(), "bg_run": app.bg, "styles": STYLES, "prev_dir": PREV_DIR,
                                           "set_style": lambda a: app.tn_style.set(a) if a else None})
            except Exception as ex:
                lg("ОШИБКА: паспорт ниши: %s" % ex)
                messagebox.showerror("Паспорт ниши", "Окно паспорта не открылось: %s" % ex)

        def add_cat():
            try:
                from tkinter import simpledialog
                name = simpledialog.askstring("Своя категория", "Название категории:")
                if not name:
                    return
                subj = simpledialog.askstring("Своя категория", "Темы через точку с запятой (до 10):")
                if not subj:
                    return
                _TU.add_niche(name, subj)
                allc = _TU.all_niches()
                cat_box.configure(values=[x["name"] for x in allc])
                app.tu_cat.set(allc[-1]["name"])
            except Exception as ex:
                messagebox.showerror("Своя категория", str(ex))
        btn(r4, "Сценарий без ключа", script_free, "ghost")
        btn(r4, "Сценарий ИИ", script_ai, "ghost")
        btn(r4, "Паспорт ниши: 100 идей", save_passport, "ghost")
        btn(r4, "＋ Своя категория", add_cat, "ghost")

    def do_learn():
        if st["busy"]:
            return
        text = txt.get("1.0", "end").strip()
        key = app.gkey.get().strip()
        words = TE.unknown_words(text) if text else []
        if not words:
            messagebox.showinfo("Новые предметы", "В тексте нет незнакомых слов — движок уже знает всё, что нашёл.")
            return
        if not key:
            messagebox.showinfo("Новые предметы", "Движок не знает слова: %s.\n\nЧтобы ИИ нарисовал их кодом, нужен ключ Google AI Studio (вкладка ключей). Рецепт сохраняется в my_objects.json — дальше предмет рисуется бесплатно." % ", ".join(words[:20]))
            return
        st.update(busy=True, prog=(0.3, "ИИ пишет рецепты рисунков…"))
        poll()

        def work():
            try:
                return TE.learn_objects(text, key, log=lg), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            got, err = x if x else (None, "неизвестная ошибка")
            prog.configure(text=("Не получилось: %s" % err[:200]) if got is None else ("Выучено новых предметов: %d (%s). Теперь нажмите «Раскадровка»." % (len(got), ", ".join(got)) if got else "ИИ не нашёл в тексте новых предметов для рисования."))
        app.bg(work, done)
    btn(r, "Научить новым предметам (ИИ)", do_learn, "ghost")

    # ---------------- 2. настройки
    c2 = app.section(inner, "2. Настройки", "")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    app.tn_fmt = tk.StringVar(value=FORMATS[0][0])
    app.tn_style = tk.StringVar(value=STYLES[0][0])
    app.tn_color = tk.StringVar(value=COLORS[0][0])
    lbl(r, "Рисовка", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_style, [x[0] for x in STYLES], 34).pack(side="left", padx=(px(6), px(12)))
    lbl(r, "Цвет и фактура", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_color, [x[0] for x in COLORS], 24).pack(side="left", padx=(px(6), px(12)))
    def all_draws():
        try:
            import toon_passport as TP
            TP.open_gallery(page, STYLES, PREV_DIR, lambda a: app.tn_style.set(a))
        except Exception as ex:
            lg("ОШИБКА: галерея рисовок: %s" % ex)
            messagebox.showerror("Все рисовки", str(ex))
    btn(r, "Все рисовки", all_draws, "ghost")
    pv = tk.Label(c2, bg=CARD, bd=0)      # предпросмотр выбранной рисовки
    pv.pack(anchor="w", pady=(0, px(6)))

    def show_draw(*_a):
        try:
            from PIL import Image, ImageTk
            p = os.path.join(PREV_DIR, "%s.jpg" % dict(STYLES).get(app.tn_style.get(), "classic_ink"))
            if not os.path.exists(p):
                pv.configure(image="", text="")
                return
            ph = ImageTk.PhotoImage(Image.open(p))
            st["pv"] = ph
            pv.configure(image=ph)
        except Exception as ex:
            lg("Мульт-истории: нет предпросмотра рисовки: %s" % ex)
    try:
        app.tn_style.trace_add("write", show_draw)
    except Exception:
        pass
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    app.tn_music = tk.StringVar(value=MUSIC[0][0])
    app.tn_caps = tk.BooleanVar(value=True)
    app.tn_seed = tk.StringVar(value="1")
    app.tn_title = tk.StringVar(value="")
    app.tn_voice = tk.StringVar(value=VOICES[0][0])
    app.tn_vname = tk.StringVar(value="")
    lbl(r, "Формат", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_fmt, [f[0] for f in FORMATS], 36).pack(side="left", padx=(px(6), px(16)))
    lbl(r, "Музыка", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_music, [m[0] for m in MUSIC], 18).pack(side="left", padx=(px(6), px(16)))
    tk.Checkbutton(r, text="Субтитры", variable=app.tn_caps, bg=CARD, fg=G["TEXT"], selectcolor=G["FIELD"], activebackground=CARD, activeforeground=G["TEXT"]).pack(side="left")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    lbl(r, "Заголовок в начале (можно пусто)", FN.small, MUTED).pack(side="left")
    e = make_entry(r)
    e.configure(textvariable=app.tn_title, width=28)
    e.pack(side="left", padx=(px(6), px(16)))
    lbl(r, "Вариант №", FN.small, MUTED).pack(side="left")
    e = make_entry(r)
    e.configure(textvariable=app.tn_seed, width=6)
    e.pack(side="left", padx=(px(6), px(8)))

    def next_seed():
        try:
            app.tn_seed.set(str(int(app.tn_seed.get() or 1) + 1))
        except ValueError:
            app.tn_seed.set("1")
    btn(r, "Другой вариант", next_seed, "ghost")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(4)))
    lbl(r, "Голос", FN.small, MUTED).pack(side="left")
    combo(r, app.tn_voice, [v[0] for v in VOICES], 46).pack(side="left", padx=(px(6), px(10)))
    vfile = lbl(r, "", FN.small, MUTED)

    def pick_voice():
        p = filedialog.askopenfilename(title="Запись голоса", filetypes=[("Звук", "*.wav *.mp3 *.m4a *.ogg *.aac *.flac"), ("Все файлы", "*.*")])
        if p:
            st["voice_file"] = p
            vfile.configure(text=p[-46:])
            app.tn_voice.set(VOICES[1][0])
    btn(r, "Файл голоса…", pick_voice, "ghost")
    vfile.pack(side="left")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Имя голоса для Google / ID для ElevenLabs (можно пусто)", FN.small, MUTED).pack(side="left")
    e = make_entry(r)
    e.configure(textvariable=app.tn_vname, width=22)
    e.pack(side="left", padx=(px(6), 0))
    lbl(c2, "Когда персонаж говорит, рот двигается по громкости голоса. Свой файл: прочитайте весь текст подряд, строки расставятся по паузам.",
        FN.small, MUTED, wraplength=px(880), justify="left").pack(anchor="w", pady=(px(6), 0))

    # ---------------- 3. съёмка
    c3 = app.section(inner, "3. Раскадровка и съёмка", "Сначала посмотрите раскадровку (кадр на каждую сцену), потом снимайте.")
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x")
    prog = lbl(c3, "", FN.small, MUTED, wraplength=px(880), justify="left")
    board = tk.Frame(c3, bg=CARD)

    def settings():
        try:
            seed = int(app.tn_seed.get().strip() or 1)
        except ValueError:
            seed = 1
        return {"text": txt.get("1.0", "end").strip(), "fmt": dict(FORMATS).get(app.tn_fmt.get(), "9x16"), "music": dict(MUSIC).get(app.tn_music.get(), "auto"), "caps": bool(app.tn_caps.get()),
                "seed": seed, "title": app.tn_title.get().strip(), "style": dict(STYLES).get(app.tn_style.get(), "classic_ink"), "color": dict(COLORS).get(app.tn_color.get(), ""), "voice": dict(VOICES).get(app.tn_voice.get(), "none"), "vname": app.tn_vname.get().strip()}

    def save_settings():
        try:
            last.write_text(json.dumps(settings(), ensure_ascii=False, indent=1), encoding="utf-8")     # ключи сюда не попадают
        except Exception:
            pass

    def make_plan(s):
        if not s["text"]:
            raise ValueError("Напишите историю (или нажмите «Вставить пример»).")
        return TE.direct(s["text"], fmt=s["fmt"], seed=s["seed"], title=s["title"], captions=s["caps"], sync=s["voice"] in ("none", "file"), style=s.get("style", "classic_ink"), color=s.get("color") or None)

    def voice_cfg(s):
        v = {"mode": s["voice"], "name": s["vname"]}
        if s["voice"] == "file":
            if not st["voice_file"]:
                raise ValueError("Выберите файл с записью голоса.")
            v["path"] = st["voice_file"]
        elif s["voice"] == "google":
            v["key"] = app.gkey.get().strip()
            if not v["key"]:
                raise ValueError("Нет ключа Google AI Studio (вкладка настроек). Или выберите голос без ключа.")
        elif s["voice"] == "eleven":
            v["key"] = app.ekey.get().strip()
            if not v["key"]:
                raise ValueError("Нет ключа ElevenLabs (вкладка настроек). Или выберите голос без ключа.")
        return v

    def poll():
        p = st["prog"]
        if p:
            prog.configure(text="%d%%  —  %s" % (int(p[0] * 100), p[1]))
        if st["busy"]:
            app.after(400, poll)

    def do_board():
        if st["busy"]:
            return
        try:
            s = settings(); save_settings(); plan = make_plan(s)
        except Exception as ex:
            messagebox.showerror("Раскадровка", str(ex))
            return
        st.update(busy=True, stop=False, prog=(0.1, "рисую раскадровку: %d сцен" % len(plan["shots"])))
        poll()

        def work():
            try:
                return TE.storyboard(plan, 0.2 if s["fmt"] == "9x16" else 0.16, log=lg), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            imgs, err = x if x else (None, "неизвестная ошибка")
            if imgs is None:
                prog.configure(text="Не получилось: %s" % err[:200])
                lg("ОШИБКА: Мульт-истории: %s" % err)
                return
            for w in board.winfo_children():
                w.destroy()
            st["thumbs"] = []
            try:
                from PIL import Image, ImageTk
                cols = 6 if s["fmt"] == "9x16" else 4
                for i, b in enumerate(imgs):
                    ph = ImageTk.PhotoImage(Image.open(io.BytesIO(b)))
                    st["thumbs"].append(ph)
                    tk.Label(board, image=ph, bg=CARD, bd=0).grid(row=i // cols, column=i % cols, padx=px(3), pady=px(3))
            except Exception as ex:
                lg("Мульт-истории: не показал раскадровку: %s" % ex)
            prog.configure(text="Раскадровка: %d сцен, %d героев, примерно %.0f с. Не то место или герой? Добавьте подсказку в [скобках]." % (len(plan["shots"]), len(plan["actors"]), plan["dur"]))
        app.bg(work, done)

    def do_preview():
        if st["busy"]:
            return
        try:
            s = settings(); save_settings(); plan = make_plan(s)
        except Exception as ex:
            messagebox.showerror("Предпросмотр", str(ex))
            return
        n = len(plan["shots"])
        withc = [i for i, sh in enumerate(plan["shots"]) if sh.get("cast")] or list(range(n))
        pick = sorted({withc[0], withc[len(withc) // 2], withc[-1]})
        st.update(busy=True, stop=False, prog=(0.2, "рисую предпросмотр: %d кадра" % len(pick)))
        poll()

        def work():
            try:
                return TE.storyboard(plan, 0.36 if s["fmt"] == "9x16" else 0.3, log=lg, only=pick), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            imgs, err = x if x else (None, "неизвестная ошибка")
            if imgs is None:
                prog.configure(text="Не получилось: %s" % err[:200])
                lg("ОШИБКА: Мульт-истории: %s" % err)
                return
            for w in board.winfo_children():
                w.destroy()
            st["thumbs"] = []
            try:
                from PIL import Image, ImageTk
                for i, b in enumerate(imgs):
                    ph = ImageTk.PhotoImage(Image.open(io.BytesIO(b)))
                    st["thumbs"].append(ph)
                    tk.Label(board, image=ph, bg=CARD, bd=0).grid(row=0, column=i, padx=px(4), pady=px(3))
            except Exception as ex:
                lg("Мульт-истории: не показал предпросмотр: %s" % ex)
            prog.configure(text="Предпросмотр: начало, середина и конец. Всего %d сцен, примерно %.0f с. Нравится — жмите «Снять ролик»." % (n, plan["dur"]))
        app.bg(work, done)

    def do_render():
        if st["busy"]:
            return
        try:
            s = settings(); save_settings(); plan = make_plan(s); v = voice_cfg(s)
        except Exception as ex:
            messagebox.showerror("Съёмка", str(ex))
            return
        out = root / ("toon_%s.mp4" % time.strftime("%Y%m%d_%H%M%S"))
        st.update(busy=True, stop=False, prog=(0, "запуск браузера"))
        poll()

        def work():
            try:
                return TE.render(plan, out, voice=v, music=s["music"], log=lg, progress=lambda k, t: st.update(prog=(k, t)), stop=lambda: st["stop"]), None
            except Exception as ex:
                return None, str(ex)

        def done(x):
            st["busy"] = False
            rep, err = x if x else (None, "неизвестная ошибка")
            if rep is None:
                prog.configure(text="Не получилось: %s" % err[:200])
                lg("ОШИБКА: Мульт-истории: %s" % err)
                return
            note = "проверка кадров: чисто" if rep.get("ok") else "проверка кадров: чёрные %s, застывшие %s" % (rep.get("black"), rep.get("frozen"))
            prog.configure(text="Готово: %s  (%.0f с, %d сцен)  ·  %s" % (out.name, rep["dur"], rep["shots"], note))
            lg("ГОТОВО: Мульт-истории — %s" % out)
            G["open_path"](root)
        app.bg(work, done)

    def do_stop():
        if st["busy"]:
            st["stop"] = True
            prog.configure(text="Останавливаю…")
    btn(r, "Предпросмотр", do_preview, "secondary")
    btn(r, "Раскадровка", do_board, "secondary")
    btn(r, "Снять ролик", do_render, "primary")
    btn(r, "Стоп", do_stop, "ghost")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
    prog.pack(anchor="w", pady=(px(8), 0))
    board.pack(anchor="w", pady=(px(8), 0))
    show_draw()

    # ---------------- последние настройки
    try:
        d = json.loads(last.read_text(encoding="utf-8")) if last.exists() else None
    except Exception:
        d = None
    if d:
        txt.insert("1.0", d.get("text", ""))
        app.tn_fmt.set(next((a for a, b in FORMATS if b == d.get("fmt")), FORMATS[0][0]))
        app.tn_style.set(next((a for a, b in STYLES if b == d.get("style")), STYLES[0][0]))
        app.tn_color.set(next((a for a, b in COLORS if b == d.get("color")), COLORS[0][0]))
        app.tn_music.set(next((a for a, b in MUSIC if b == d.get("music")), MUSIC[0][0]))
        app.tn_caps.set(bool(d.get("caps", True)))
        app.tn_seed.set(str(d.get("seed", 1)))
        app.tn_title.set(d.get("title", ""))
        app.tn_vname.set(d.get("vname", ""))
        v = d.get("voice", "none")
        app.tn_voice.set(next((a for a, b in VOICES if b == (v if v != "file" else "none")), VOICES[0][0]))
    else:
        txt.insert("1.0", EXAMPLE)
