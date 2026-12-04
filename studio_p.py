# -*- coding: utf-8 -*-
"""Вкладка «Студия» для NBS PREMIUM v5.1: озвучка из файла + пошаговый сценарий + агенты + рендер.
Подключается из app.py: studio_p.build(app, page, globals())"""
import json
import os
import queue
import tempfile
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import voice_tools as VT
except Exception as _e:
    VT, _VERR = None, _e
try:
    import studio_pipeline as SP
except Exception as _e2:
    SP, _SERR = None, _e2
try:
    import ref_video as RV
    import studio_edit as SE
except Exception as _e3:
    RV = SE = None
    _EERR = _e3
try:
    import studio_text as TX
except Exception as _e4:
    TX = None
    _TERR = _e4
try:
    import studio_copy as SC
    import studio_img as SI
    _CERR = None
except Exception as _e5:
    SC = SI = None
    _CERR = _e5
AUTO_LANG = "Авто (определить по тексту)"

AGENT_ROWS = [("writer", "Сценарист"), ("directors", "Режиссёры сцен"), ("controller", "Контролёр"), ("sound", "Звуковик")]
STYLE_LIST = ["Мир животных", "Мультфильм-история", "Инфографика-ролик", "Стикмен-хроника"]
FORMATS = ["9:16 вертикальный (Shorts, TikTok)", "16:9 горизонтальный (YouTube)"]
AUDIO_TYPES = [("Озвучка", "*.mp3 *.wav *.m4a *.ogg *.aac *.flac *.mp4 *.mov"), ("Все файлы", "*.*")]


def _bar(f, n=14):
    k = int(round(max(0.0, min(1.0, f)) * n))
    return "█" * k + "░" * (n - k) + " %d%%" % int(round(f * 100))


def build(app, page, G):
    lbl, px, FN = G["lbl"], G["px"], G["FN"]
    RBtn, make_entry, make_text = G["RBtn"], G["make_entry"], G["make_text"]
    MUTED, TEXT, CARD = G["MUTED"], G["TEXT"], G["CARD"]
    FIELD = G.get("FIELD", "#1F1F24")
    ACCENT = G.get("ACCENT", "#E8B931")
    root = G["OUT_ROOT"] / "studio"
    inner = app.page_scroll(page)
    if VT is None or SP is None:
        app.section(inner, "Студия", "Модули студии не загрузились: %s" % (_VERR if VT is None else _SERR))
        return
    try:
        root.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    lg = app.log
    st = {"voice_src": None, "wav": None, "ana": None, "segs": [], "cfg": None, "style": "cartoon", "steps": [], "busy": False}
    app.sp_topic = tk.StringVar(value="Телефон перед сном")
    app.sp_lang = tk.StringVar(value=AUTO_LANG)
    app.sp_style = tk.StringVar(value=STYLE_LIST[1])
    app.sp_voice = tk.StringVar(value="Файл не выбран")
    app.sp_minp = tk.StringVar(value="0.18")
    app.sp_size = tk.StringVar(value="720x1280")
    app.sp_fmt = tk.StringVar(value=FORMATS[0])
    app.sp_q = tk.StringVar(value="720p")
    app.sp_dur = tk.StringVar(value="")
    app.sp_total = tk.StringVar(value="")
    app.sp_nbg = tk.StringVar(value="")
    app.sp_lang_info = tk.StringVar(value="")
    app.sp_txt_info = tk.StringVar(value="")
    app.sp_title = tk.StringVar(value="")
    app.sp_tags = tk.StringVar(value="")
    app.sp_bg_rep = tk.StringVar(value="")
    app.sp_bg_sum = tk.StringVar(value="Фоны появятся после создания сценария.")
    app.sp_fps = tk.StringVar(value="30")
    app.sp_part = tk.StringVar(value="")
    roles_var = dict((k, tk.BooleanVar(value=True)) for k, _ in AGENT_ROWS)
    pq = queue.Queue()
    st["ref"] = None
    st["undo"] = []
    app.sp_ref = tk.StringVar(value="Образец не выбран")
    app.sp_dyn_on = tk.BooleanVar(value=True)
    app.sp_ref_on = tk.BooleanVar(value=True)
    app.sp_dyn = tk.StringVar(value="Средне")

    ttk_style = ttk.Style()
    try:
        ttk_style.configure("Studio.Treeview", background=FIELD, fieldbackground=FIELD, foreground=TEXT, rowheight=px(26), borderwidth=0, font=FN.small)
        ttk_style.configure("Studio.Treeview.Heading", background="#25252A", foreground=MUTED, font=FN.small, relief="flat")
        ttk_style.map("Studio.Treeview", background=[("selected", "#3A3320")], foreground=[("selected", TEXT)])
    except Exception:
        pass

    def combo(parent, var, values, w, state="readonly"):
        return ttk.Combobox(parent, textvariable=var, values=values, state=state, width=w)

    def btn(parent, text, cmd, var="secondary"):
        b = RBtn(parent, text, cmd, variant=var, height=38, pad=16)
        b.pack(side="left", padx=(0, px(8)))
        return b

    def tree(parent, cols, heads, widths, height):
        fr = tk.Frame(parent, bg=CARD)
        tv = ttk.Treeview(fr, columns=cols, show="headings", height=height, style="Studio.Treeview", selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            tv.heading(c, text=h)
            tv.column(c, width=px(w), anchor="w", stretch=(c in ("frame", "text")))
        sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return fr, tv

    def claude_fn():
        key = app.akey.get().strip()
        if not key:
            return "", None
        return key, (lambda sy, u: G["claude_text"](key, sy, u, 8000, "студия"))

    def style_key():
        return SP.style_key(app.sp_style.get())

    # ================================================= 1. озвучка
    c1 = app.section(inner, "1. Озвучка из файла",
                     "Выберите готовую озвучку (mp3, wav, m4a, ogg). Программа переведёт её в wav 44,1 кГц, измерит громкость и сама найдёт фразы по паузам. "
                     "Каждая фраза станет сценой: рты героев и смена кадра совпадут с голосом. Озвучка без файла тоже возможна: тогда голос делает сама программа в шаге рендера выбранного стиля.")
    r = tk.Frame(c1, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Выбрать файл озвучки", lambda: pick_voice(), "primary")
    btn(r, "Прослушать", lambda: play_voice(), "ghost")
    lbl(r, "мин. пауза, с", FN.small, MUTED).pack(side="left", padx=(px(8), px(4)))
    e = make_entry(r)
    e.configure(textvariable=app.sp_minp, width=5)
    e.pack(side="left", ipady=px(3))
    btn(r, "Найти фразы заново", lambda: reanalyze(), "secondary")
    vl = tk.Label(c1, textvariable=app.sp_voice, font=FN.small, fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=px(900))
    vl.pack(fill="x", pady=(0, px(4)))
    f_ph, tv_ph = tree(c1, ("n", "a", "b", "d"), ("№", "Начало, с", "Конец, с", "Длина, с"), (50, 110, 110, 110), 6)
    f_ph.pack(fill="x")

    def fill_phrases():
        tv_ph.delete(*tv_ph.get_children())
        for i, (a, b) in enumerate(st["segs"], 1):
            tv_ph.insert("", "end", values=(i, "%.2f" % a, "%.2f" % b, "%.2f" % (b - a)))

    def analyze_now(path_wav, minp):
        ana = VT.analyze_voice(path_wav, "ffmpeg", min_pause=minp)
        return ana

    def show_analysis(ana):
        st["ana"] = ana
        st["segs"] = ana["segments"]
        fill_phrases()
        short = [i + 1 for i, (a, b) in enumerate(st["segs"]) if b - a < 0.8]
        msg = "%s\nДлина %.2f с, громкость речи %.1f дБ, пик %.1f дБ, фраз: %d." % (
            os.path.basename(st["voice_src"] or ""), ana["duration"], ana["rms_db"], ana["peak_db"], len(st["segs"]))
        if ana["peak_db"] < -12:
            msg += "\nТихая запись: итоговая громкость будет подтянута автоматически."
        if ana["peak_db"] > -0.5:
            msg += "\nЕсть риск клиппинга (пик у предела): лучше перезаписать тише."
        if len(st["segs"]) <= 1:
            msg += "\nПауз почти нет: уменьшите «мин. пауза» (например 0.12) и нажмите «Найти фразы заново». Либо вставьте текст абзацами ниже, сцены сделаются по тексту."
        if short:
            msg += "\nОчень короткие фразы: %s (они склеятся со сценами)." % ", ".join(str(x) for x in short[:8])
        app.sp_voice.set(msg)
        lg("ГОТОВО: озвучка разобрана, фраз %d" % len(st["segs"]))

    def pick_voice():
        p = filedialog.askopenfilename(title="Озвучка", filetypes=AUDIO_TYPES)
        if not p:
            return
        st["voice_src"] = p
        out = str(root / ("voice_%s.wav" % time.strftime("%Y%m%d_%H%M%S")))
        try:
            minp = float(app.sp_minp.get().replace(",", "."))
        except Exception:
            minp = 0.18

        def work():
            VT.convert_to_wav(p, out, "ffmpeg")
            return VT.analyze_voice(out, "ffmpeg", min_pause=minp), out

        def done(res):
            ana, w = res
            st["wav"] = w
            show_analysis(ana)
        app.sp_voice.set("Обрабатываю %s…" % os.path.basename(p))
        app.bg(work, done)

    def reanalyze():
        if not st["wav"]:
            return messagebox.showinfo("Озвучка", "Сначала выберите файл озвучки.")
        try:
            minp = max(0.05, float(app.sp_minp.get().replace(",", ".")))
        except Exception:
            return messagebox.showerror("Пауза", "Введите число, например 0.18")
        app.bg(lambda: analyze_now(st["wav"], minp), show_analysis)

    def play_voice():
        p = st["wav"] or st["voice_src"]
        if not p:
            return messagebox.showinfo("Озвучка", "Сначала выберите файл озвучки.")
        G["open_path"](p)

    # ================================================= 1б. видео-образец и динамика
    c1b = app.section(inner, "2. Видео-образец и динамика кадров",
                      "Выберите видео, которое вы скачали сами (например с YouTube): программа измерит его ритм, то есть где резки, как быстро идут планы, сколько движения и какое настроение цвета, "
                      "и сделает так же в вашем ролике. Картинку, героев, текст и голос образца программа не берёт: всё рисуется заново своими героями. "
                      "Галочка «Динамичные кадры» добавляет резки между общим, средним и крупным планом, дрожь на ударе и звук «вжух» даже без образца.")
    r = tk.Frame(c1b, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Выбрать видео-образец", lambda: pick_ref(), "primary")
    btn(r, "Убрать образец", lambda: clear_ref(), "ghost")
    tk.Checkbutton(r, text="Брать ритм образца", variable=app.sp_ref_on, bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD,
                   activeforeground=TEXT, font=FN.small).pack(side="left", padx=(px(8), px(8)))
    tk.Checkbutton(r, text="Динамичные кадры", variable=app.sp_dyn_on, bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD,
                   activeforeground=TEXT, font=FN.small).pack(side="left", padx=(0, px(8)))
    lbl(r, "Темп", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
    combo(r, app.sp_dyn, list(SE.LEVELS) if SE else ["Средне"], 10).pack(side="left")
    tk.Label(c1b, textvariable=app.sp_ref, font=FN.small, fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=px(900)).pack(fill="x", pady=(0, px(4)))
    f_rf, tv_rf = tree(c1b, ("n", "a", "d", "mv", "mood"), ("№", "Начало, с", "Длина, с", "Движение", "Настроение"), (50, 110, 110, 150, 150), 5)
    f_rf.pack(fill="x")

    def out_wh():
        q = int(app.sp_q.get().rstrip("p"))
        long_ = int(round(q * 16 / 9.0 / 2.0)) * 2
        return (long_, q) if app.sp_fmt.get().startswith("16") else (q, long_)

    def apply_fmt(cfg):
        """внутренний размер композиции по выбранному формату (только для мультфильма и инфографики)"""
        if cfg and SE and st["style"] in ("cartoon", "infographic", "stick"):
            w_, h_ = out_wh()
            return SE.set_format(cfg, w_, h_)
        return cfg

    def parse_nbg():
        t = app.sp_nbg.get().strip()
        if not t:
            return None
        try:
            v = int(t)
            if not (1 <= v <= 40):
                raise ValueError
            return v
        except Exception:
            lg("«Фонов нужно»: введите целое число от 1 до 40 или оставьте пусто.")
            return None

    def resolve_code():
        """код языка: выбранный вручную или определённый по теме и тексту"""
        v = app.sp_lang.get()
        if v and v != AUTO_LANG and TX:
            return TX.code_from_ru(v) or "ru"
        sample = (app.sp_topic.get() + " " + app.sp_text.get("1.0", "end")).strip()
        code = TX.detect_lang(sample) if TX else "ru"
        app.sp_lang_info.set("Язык определён: %s" % (TX.lang_name_ru(code) if TX else "Русский"))
        return code

    def resolve_lang():
        """русское имя языка для сценариста (ключ LANGS)"""
        v = app.sp_lang.get()
        if v and v != AUTO_LANG:
            return v
        return TX.lang_name_ru(resolve_code()) if TX else "Русский"

    def parse_dur():
        t = app.sp_dur.get().strip().replace(",", ".")
        if not t:
            return None
        try:
            v = float(t)
            if not (3 <= v <= 900):
                raise ValueError
            return v
        except Exception:
            messagebox.showerror("Длительность", "Введите число секунд от 3 до 900, например 30. Или оставьте пусто.")
            return False

    MOODS = {"night": "ночь", "warm": "тёплый", "golden": "золотой", "cold_blue": "холодный", "gray": "серый", "day": "дневной", "red_alert": "тревога"}
    EN = {"calm": "спокойное", "mid": "среднее", "high": "резкое"}

    def fill_ref():
        tv_rf.delete(*tv_rf.get_children())
        a = st["ref"]
        if not a:
            return
        for i, sh in enumerate(a["shots"], 1):
            tv_rf.insert("", "end", values=(i, "%.2f" % sh["a"], "%.2f" % sh["d"], EN.get(sh["energy"], ""), MOODS.get(RV.grade_for(sh), "")))

    def pick_ref():
        if RV is None:
            return messagebox.showerror("Образец", "Модуль анализа не загрузился: %s" % _EERR)
        p = filedialog.askopenfilename(title="Видео-образец", filetypes=[("Видео", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v"), ("Все файлы", "*.*")])
        if not p:
            return
        app.sp_ref.set("Анализирую %s…" % os.path.basename(p))

        def work():
            return RV.analyze(p, "ffmpeg", log=lg)

        def done(a):
            st["ref"] = a
            st["ref_name"] = os.path.basename(p)
            st["ref_path"] = p
            app.sp_ref.set("%s\n%s" % (st["ref_name"], RV.summary(a)))
            fill_ref()
            lg("ГОТОВО: образец разобран. Создайте сценарий (шаг 5): сцены и резки встанут в его ритме.")
        app.bg(work, done)

    def clear_ref():
        st["ref"] = None
        st["ref_path"] = None
        app.sp_ref.set("Образец не выбран")
        fill_ref()

    def auto_dyn(cfg, grades=False):
        """динамика кадров: резки и камера (повторный вызов безопасен: уже расписанные сцены не трогаем)"""
        if not cfg or SE is None or not app.sp_dyn_on.get():
            return cfg
        ref = st["ref"] if app.sp_ref_on.get() else None
        try:
            c, _n = SE.dynamize(cfg, SE.LEVELS.get(app.sp_dyn.get(), "mid"), ref=ref)
            if ref and grades:
                c = SE.grade_from_ref(c, ref)
            return c
        except Exception as ex:
            lg("Динамика кадров не применилась: %s" % ex)
            return cfg

    # ================================================= 2б. копия по образцу (агенты)
    cpy = app.section(inner, "2б. Скопировать видео по образцу (агенты)",
                      "Одна кнопка: агенты разбирают ваш образец и собирают ролик ровно по нему. Длительность и число сцен = планы образца; тема и жанр определяются по кадрам; "
                      "речь образца расшифровывается и ПЕРЕПИСЫВАЕТСЯ своими словами (не дословно); цвет и контраст каждой сцены подтягиваются к образцу; камера идёт по движению образца; фоны выбираются по тому, где происходит действие. "
                      "Нужны ключи: Claude или Google (смотреть кадры), OpenAI или Google (слушать речь). Без ключей копируются только длительность, ритм и цвета. "
                      "Кадры, голос и музыку образца программа не берёт: рисует своей графикой.")
    app.cp_text = tk.BooleanVar(value=True)
    app.cp_style = tk.BooleanVar(value=True)
    app.cp_str = tk.StringVar(value="0.7")
    r = tk.Frame(cpy, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    for v_, t_ in ((app.cp_text, "Текст озвучки (пересказ своими словами)"), (app.cp_style, "Цвет и контраст как у образца")):
        tk.Checkbutton(r, text=t_, variable=v_, bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD, activeforeground=TEXT,
                       font=FN.small).pack(side="left", padx=(0, px(12)))
    lbl(r, "сила цвета 0-1", FN.small, MUTED).pack(side="left", padx=(0, px(4)))
    e = make_entry(r)
    e.configure(textvariable=app.cp_str, width=5)
    e.pack(side="left")
    COPY_ROWS = [("scout", "Разведчик кадров"), ("scribe", "Стенографист"), ("rewriter", "Пересказчик"), ("stylist", "Стилист"), ("builder", "Сборщик")]
    f_cp, tv_cp = tree(cpy, ("agent", "state", "bar"), ("Агент", "Что делает", "Прогресс"), (170, 480, 230), 5)
    f_cp.pack(fill="x", pady=(0, px(6)))
    cp_q = queue.Queue()

    def cp_reset():
        tv_cp.delete(*tv_cp.get_children())
        for k, n in COPY_ROWS:
            tv_cp.insert("", "end", iid=k, values=(n, "ждёт", _bar(0)))
    cp_reset()

    def cp_pump():
        try:
            while True:
                role, f, msg = cp_q.get_nowait()
                if tv_cp.exists(role):
                    tv_cp.item(role, values=(dict(COPY_ROWS)[role], msg, _bar(f)))
        except queue.Empty:
            pass
        try:
            inner.after(300, cp_pump)
        except Exception:
            pass
    cp_pump()

    def copy_now():
        if SC is None:
            return messagebox.showerror("Копия", "Модуль не загрузился: %s" % _CERR)
        if not st.get("ref") or not st.get("ref_path"):
            return messagebox.showinfo("Копия", "Сначала выберите видео-образец (кнопка выше).")
        try:
            strength = max(0.0, min(1.0, float(app.cp_str.get().replace(",", "."))))
        except Exception:
            strength = 0.7
        gk = ""
        try:
            gk = (G["GEMINI"].get("key") or "").strip()
        except Exception:
            pass
        llm = SC.LLM(G, app.akey.get().strip(), gk, app.okey.get().strip() if hasattr(app, "okey") else "")
        lang_name = None if app.sp_lang.get() == AUTO_LANG else app.sp_lang.get()
        opts = {"copy_text": app.cp_text.get(), "copy_style": app.cp_style.get(), "strength": strength, "lang_name": lang_name}
        ref, path = st["ref"], st["ref_path"]
        cp_reset()
        tmpd = tempfile.mkdtemp(prefix="nbs_copy_")
        lg("Копия по образцу: запускаю агентов. Ключ Claude/Google: %s; ключ для речи: %s." % (llm.kind or "нет", "OpenAI" if llm.okey else ("Google" if llm.gkey else "нет")))

        def work():
            return SC.run_copy(path, ref, llm, opts, tmpd, "ffmpeg", lambda *a: cp_q.put(a), lg)

        def done(res):
            for line in res["report"]:
                lg(line)
            cfg = res["cfg"]
            if res["topic"]:
                app.sp_topic.set(res["topic"])
            if res["text"]:
                app.sp_text.delete("1.0", "end")
                app.sp_text.insert("1.0", res["text"])
            app.sp_dur.set(str(int(round(ref["dur"]))))
            app.sp_fmt.set(FORMATS[0] if res["vertical"] else FORMATS[1])
            st["style"] = res["style"]
            for i_, st_ in enumerate(STYLE_LIST):
                if SP.style_key(st_) == res["style"]:
                    app.sp_style.set(st_)
            sk = res["style"]
            try:
                cfg = apply_fmt(cfg)
            except Exception:
                pass
            st["cfg"] = cfg
            st["steps"] = SP.describe_steps(cfg, sk)
            fill_steps()
            fill_agents(reset=True)
            try:
                st["undo"] = []
                ed_fill(False)
            except Exception:
                pass
            tot = sum(SE._timing(cfg)[1]) if SE else 0
            lg("ГОТОВО: сценарий по образцу: %d сцен, %.1f с (образец %.1f с). Дальше: «Агенты» (рисовка), «Редактор», «Сборка»." % (len(cfg["scenes"]), tot, ref["dur"]))
        app.bg(work, done)

    r = tk.Frame(cpy, bg=CARD)
    r.pack(fill="x")
    btn(r, "Скопировать видео по образцу", lambda: copy_now(), "primary")


    # ================================================= 2в. рисовка как у образца (ИИ-картинки)
    cai = app.section(inner, "2в. Рисовка как у образца (ИИ-картинки, ключ OpenAI)",
                      "Копирует МАНЕРУ рисовки, а не сами кадры: Описатель смотрит кадры образца и пишет словесное описание стиля (техника, линия, палитра, свет, вид героев), "
                      "Художник рисует по нему картинку для каждой сцены вашего сценария (первая картинка становится эталоном стиля для остальных), Проверяющий ищет пустые, тёмные и битые кадры и перерисовывает. "
                      "Это платно: цена за картинку показывается перед запуском. Сначала создайте сценарий (шаг 5) или нажмите «Скопировать видео по образцу». Описание стиля можно поправить вручную. "
                      "Герои на картинках могут немного отличаться от кадра к кадру: смотрите редактор и перерисовывайте. Картинки заменяют героев сцены, камера и озвучка остаются.")
    app.ai_style = make_text(cai, 4)
    app.ai_style.pack(fill="x", pady=(0, px(6)))
    app.ai_note = tk.StringVar(value="Описание стиля пусто: нажмите «Описать стиль по образцу» или впишите своё по-английски.")
    tk.Label(cai, textvariable=app.ai_note, font=FN.small, fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=px(900)).pack(fill="x", pady=(0, px(4)))
    # --- герои: видно, сохраняются вместе со стилем
    lbl(cai, "Герои ролика (по одному в строке: «Имя: внешность по-английски»). Их картинки видны ниже и используются во всех сценах:", FN.small, MUTED).pack(anchor="w")
    app.ai_chars = make_text(cai, 4)
    app.ai_chars.pack(fill="x", pady=(px(2), px(6)))
    chf = tk.Frame(cai, bg=CARD)
    chf.pack(fill="x", pady=(0, px(6)))
    chimgs = []
    st["chars"] = []

    def chars_parse():
        old = dict((c["name"], c) for c in st["chars"])
        new = []
        for ln in app.ai_chars.get("1.0", "end").splitlines():
            if ":" not in ln:
                continue
            nm, lk = ln.split(":", 1)
            nm, lk = nm.strip(), lk.strip()
            if not nm or not lk:
                continue
            o = old.get(nm)
            new.append({"name": nm, "look": lk, "path": (o["path"] if o and o["look"] == lk else None)})
        st["chars"] = new
        return new

    def chars_fill():
        app.ai_chars.delete("1.0", "end")
        app.ai_chars.insert("1.0", "\n".join("%s: %s" % (c["name"], c["look"]) for c in st["chars"]))

    def chars_show():
        for w_ in chf.winfo_children():
            w_.destroy()
        del chimgs[:]
        try:
            from PIL import Image, ImageTk
        except Exception:
            return
        for c in st["chars"]:
            fr_ = tk.Frame(chf, bg=CARD)
            fr_.pack(side="left", padx=(0, px(10)))
            if c.get("path") and os.path.isfile(c["path"]):
                try:
                    im = Image.open(c["path"]).convert("RGB")
                    im.thumbnail((px(150), px(190)))
                    ph = ImageTk.PhotoImage(im)
                    chimgs.append(ph)
                    tk.Label(fr_, image=ph, bg=CARD).pack()
                except Exception:
                    tk.Label(fr_, text="(не открылась)", font=FN.small, fg=MUTED, bg=CARD).pack()
            else:
                tk.Label(fr_, text="ещё не нарисован", font=FN.small, fg=MUTED, bg=CARD, width=16, height=6).pack()
            tk.Label(fr_, text=c["name"], font=FN.small, fg=TEXT, bg=CARD).pack()

    def chars_propose():
        if SI is None:
            return
        llm_ = ai_llm()
        if not llm_.kind:
            return messagebox.showinfo("Герои", "Нужен ключ OpenAI, Claude или Google.")
        style_txt = app.ai_style.get("1.0", "end").strip()
        topic = app.sp_topic.get().strip()
        txt = app.sp_text.get("1.0", "end").strip() or " ".join(str(s_.get("note_frame", "")) for s_ in (st["cfg"] or {}).get("scenes", []))

        def work():
            return SI.propose_characters(llm_, topic, txt, style_txt, lg)

        def done(rows):
            if not rows:
                return messagebox.showinfo("Герои", "Героев не придумал (или они не нужны). Впишите вручную в формате «Имя: внешность».")
            st["chars"] = [{"name": r_["name"], "look": r_["look"], "path": None} for r_ in rows]
            chars_fill()
            chars_show()
            lg("ГОТОВО: герои придуманы: %d. Поправьте при желании и нажмите «Нарисовать героев»." % len(rows))
        app.bg(work, done)

    def chars_draw():
        if SI is None:
            return
        rows = chars_parse()
        todo = [c for c in rows if not c.get("path")]
        if not rows:
            return messagebox.showinfo("Герои", "Сначала впишите героев или нажмите «Придумать героев».")
        if not todo:
            return messagebox.showinfo("Герои", "Все герои уже нарисованы. Чтобы перерисовать, измените описание героя.")
        ok_ = app.okey.get().strip()
        style_txt = app.ai_style.get("1.0", "end").strip()
        if not ok_ or not style_txt:
            return messagebox.showinfo("Герои", "Нужны ключ OpenAI и описание стиля (кнопка «Описать стиль по образцу» или впишите вручную).")
        if not messagebox.askyesno("Герои", "Будет нарисовано героев: %d (примерно $%.2f). Продолжить?" % (len(todo), SI.estimate(G, len(todo)))):
            return
        d = str(root / "characters")
        from openai import OpenAI

        def work():
            client = OpenAI(api_key=ok_)
            got = {}
            for c in todo:
                pth = SI.draw_character(G, client, c, style_txt, d, lg)
                if not pth:
                    break               # ошибка: остальных не рисуем
                got[c["name"]] = pth
            return got

        def done(got):
            for c in st["chars"]:
                if c["name"] in got:
                    c["path"] = got[c["name"]]
            chars_show()
            lg("ГОТОВО: героев нарисовано %d из %d. Посмотрите их ниже; если не нравятся, измените описание и нарисуйте снова." % (len(got), len(todo)))
        app.bg(work, done)

    def style_save():
        if SI is None:
            return
        chars_parse()
        b = dict(st.get("ai_brief") or {})
        b["style_en"] = app.ai_style.get("1.0", "end").strip()
        if not b["style_en"]:
            return messagebox.showinfo("Стиль", "Нечего сохранять: описание стиля пусто.")
        from tkinter import simpledialog
        nm = simpledialog.askstring("Сохранить стиль", "Название стиля и героев:", initialvalue=app.sp_topic.get().strip()[:30] or "Мой стиль")
        if not nm:
            return
        anc = st.get("ai_anchor")
        for s_ in (st["cfg"] or {}).get("scenes", []):
            if str(s_.get("bg", "")).startswith("file:") and "ai_frames_" in str(s_.get("bg", "")):
                anc = str(s_["bg"])[5:]
                break
        d = SI.save_style(root / "styles", nm, b, st["chars"], anc)
        lg("ГОТОВО: стиль и герои сохранены в папку %s. Загрузить можно кнопкой «Загрузить стиль»." % d)
        G["open_path"](d)

    def style_load():
        if SI is None:
            return
        sd = root / "styles"
        sd.mkdir(parents=True, exist_ok=True)
        d = filedialog.askdirectory(title="Папка сохранённого стиля", initialdir=str(sd))
        if not d:
            return
        try:
            b, chars, anc = SI.load_style(d)
        except Exception as ex:
            return messagebox.showerror("Стиль", "Не удалось загрузить: %s" % ex)
        st["ai_brief"] = b
        st["ai_anchor"] = anc
        st["chars"] = chars
        app.ai_style.delete("1.0", "end")
        app.ai_style.insert("1.0", b["style_en"])
        app.ai_note.set("Загружен стиль: %s" % (b.get("style_ru") or os.path.basename(d)))
        chars_fill()
        chars_show()
        lg("ГОТОВО: стиль загружен: героев %d. Картинки сцен будут рисоваться по ним." % len(chars))

    r = tk.Frame(cai, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Придумать героев", lambda: chars_propose(), "secondary")
    btn(r, "Нарисовать героев", lambda: chars_draw(), "secondary")
    btn(r, "Сохранить стиль и героев", lambda: style_save(), "secondary")
    btn(r, "Загрузить стиль", lambda: style_load(), "ghost")
    app.ai_probe = tk.BooleanVar(value=True)
    tk.Checkbutton(cai, text="Проба: сначала нарисовать только ОДНУ картинку (дёшево). Понравилось: снимите галочку и нарисуйте остальные",
                   variable=app.ai_probe, bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD, activeforeground=TEXT,
                   font=FN.small).pack(anchor="w", pady=(0, px(6)))
    ai_q = queue.Queue()
    f_ai, tv_ai = tree(cai, ("agent", "state", "bar"), ("Агент", "Что делает", "Прогресс"), (170, 480, 230), 3)
    f_ai.pack(fill="x", pady=(0, px(6)))
    AI_ROWS = [("describer", "Описатель стиля"), ("painter", "Художник"), ("checker", "Проверяющий")]
    for k_, n_ in AI_ROWS:
        tv_ai.insert("", "end", iid=k_, values=(n_, "ждёт", _bar(0)))

    def ai_pump():
        try:
            while True:
                role, f, msg = ai_q.get_nowait()
                if tv_ai.exists(role):
                    tv_ai.item(role, values=(dict(AI_ROWS)[role], msg, _bar(f)))
        except queue.Empty:
            pass
        try:
            inner.after(300, ai_pump)
        except Exception:
            pass
    ai_pump()

    def ai_llm():
        gk = ""
        try:
            gk = (G["GEMINI"].get("key") or "").strip()
        except Exception:
            pass
        return SC.LLM(G, app.akey.get().strip(), gk, app.okey.get().strip())

    def ai_frames(llm_):
        fr = st.get("ref_frames")
        if fr and all((p is None) or os.path.isfile(p) for p in fr):
            return fr
        d = tempfile.mkdtemp(prefix="nbs_frames_")
        fr = SC.extract_keyframes(st["ref_path"], st["ref"], d, "ffmpeg")
        st["ref_frames"] = fr
        return fr

    def ai_describe():
        if SI is None:
            return messagebox.showerror("Рисовка", "Модуль не загрузился: %s" % _CERR)
        if not st.get("ref") or not st.get("ref_path"):
            return messagebox.showinfo("Рисовка", "Выберите видео-образец (шаг 2) или впишите описание стиля вручную.")
        llm_ = ai_llm()
        if not llm_.kind:
            return messagebox.showinfo("Рисовка", "Для описания кадров нужен ключ OpenAI, Claude или Google (окно «Ключи API»).")
        ai_q.put(("describer", 0.1, "смотрю кадры"))

        def work():
            return SI.style_brief(llm_, ai_frames(llm_), lg)

        def done(b):
            if not b:
                ai_q.put(("describer", 1.0, "не удалось описать"))
                return messagebox.showerror("Рисовка", "Описать стиль не удалось (подробности в журнале). Впишите описание вручную.")
            st["ai_brief"] = b
            app.ai_style.delete("1.0", "end")
            app.ai_style.insert("1.0", b["style_en"])
            app.ai_note.set("Стиль образца: %s\nГерои: %s" % (b.get("style_ru", ""), b.get("characters_en", "")))
            ai_q.put(("describer", 1.0, "стиль описан"))
            lg("ГОТОВО: рисовка описана. Поправьте описание при желании и нажмите «Нарисовать кадры».")
        app.bg(work, done)

    def ai_paint():
        if SI is None:
            return messagebox.showerror("Рисовка", "Модуль не загрузился: %s" % _CERR)
        if not st["cfg"]:
            return messagebox.showinfo("Рисовка", "Сначала создайте сценарий (шаг 5) или нажмите «Скопировать видео по образцу».")
        ok_ = app.okey.get().strip()
        if not ok_:
            return messagebox.showinfo("Рисовка", "Нужен ключ OpenAI (окно «Ключи API»).")
        style_txt = app.ai_style.get("1.0", "end").strip()
        if not style_txt:
            return messagebox.showinfo("Рисовка", "Сначала опишите стиль: кнопка «Описать стиль по образцу» или впишите вручную.")
        scs_ = st["cfg"]["scenes"]
        done_ = [i for i, s_ in enumerate(scs_) if str(s_.get("bg", "")).startswith("file:") and "ai_frames_" in str(s_.get("bg", ""))]
        todo = [i for i in range(len(scs_)) if i not in done_]
        if not todo:
            return messagebox.showinfo("Рисовка", "Все сцены уже с нарисованными картинками. Чтобы перерисовать, верните в сцене обычный фон (шаг 7).")
        if app.ai_probe.get():
            todo = todo[:1]
        n = len(todo)
        cost = SI.estimate(G, n)
        if not messagebox.askyesno("Рисовка", "Будет нарисовано картинок: %d (примерно $%.2f с запасом на перерисовку). Продолжить?" % (n, cost)):
            return
        brief = dict(st.get("ai_brief") or {})
        brief["style_en"] = style_txt
        brief.setdefault("characters_en", "")
        vertical = not app.sp_fmt.get().startswith("16")
        cfg0 = st["cfg"]
        anchor_p = next((str(scs_[i]["bg"])[5:] for i in done_), None) or st.get("ai_anchor")
        chars_parse()
        crefs = [c["path"] for c in st["chars"] if c.get("path") and os.path.isfile(c["path"])]
        d = str(root / ("ai_frames_%d" % int(time.time())))
        ed_push()
        ai_q.put(("painter", 0.0, "начинаю"))
        ai_q.put(("checker", 0.0, "проверяет каждую картинку"))
        lg("Рисовка по образцу: рисую %d картинок, это займёт несколько минут." % n)

        llm_gen = ai_llm()

        def work():
            return SI.generate(cfg0, brief, d, G, ok_, vertical, lambda *a: ai_q.put(a), lg, only=todo, anchor_path=anchor_p, llm=llm_gen, char_refs=crefs)

        def done(res):
            cfg1, rep = res
            for line in rep:
                lg(line)
            ai_q.put(("checker", 1.0, rep[1] if len(rep) > 2 else "дефектов не найдено"))
            ok_n = sum(1 for s_ in cfg1["scenes"] if "ai_frames_" in str(s_.get("bg", ""))) - len(done_)
            if ok_n:
                tail = (" Это была проба: если нравится, снимите галочку «Проба» и нажмите «Нарисовать кадры» ещё раз." if app.ai_probe.get() else "")
                ed_commit(cfg1, "ГОТОВО: картинок нарисовано: %d. Проверьте в редакторе (шаг 8).%s" % (ok_n, tail))
            else:
                lg("Картинки не нарисованы (причина в журнале выше). Сценарий не изменён.")
        app.bg(work, done)

    r = tk.Frame(cai, bg=CARD)
    r.pack(fill="x")
    btn(r, "Описать стиль по образцу", lambda: ai_describe(), "secondary")
    btn(r, "Нарисовать кадры", lambda: ai_paint(), "primary")

    def ai_restore():
        if SI is None or not st["cfg"]:
            return messagebox.showinfo("Рисовка", "Сначала должен быть сценарий (шаг 5 или 2б).")
        ed_push()
        c_, n_ = SI.restore(st["cfg"], root)
        if not n_:
            st["undo"].pop()
            return messagebox.showinfo("Рисовка", "Нарисованных картинок не нашёл (папки ai_frames_... в папке студии).")
        ed_commit(c_, "Картинки возвращены без оплаты: сцен %d (берутся самые свежие картинки по номеру сцены). Проверьте в редакторе." % n_)
    btn(r, "Вернуть нарисованные картинки (бесплатно)", lambda: ai_restore(), "ghost")


    # ================================================= 2. тема и текст
    c2 = app.section(inner, "3. Тема, язык, длительность и формат",
                     "Стиль определяет, чем рисуется ролик: «Мир животных» (разрез грунта, счётчик лет), «Мультфильм-история» (персонажи, мост, спальня) или «Инфографика-ролик» (колбы, часы, мозг, числа). "
                     "Текст озвучки можно вставить: если абзацев ровно столько же, сколько фраз в озвучке, каждый абзац встанет на свою фразу; иначе текст делится по длине фраз. Пусто = тему напишет Claude (если есть ключ) или шаблон.")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(4)))
    lbl(r, "Тема", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.sp_topic, width=34)
    e.pack(side="left", ipady=px(3))
    lbl(r, "Язык", FN.small, MUTED).pack(side="left", padx=(px(14), px(6)))
    combo(r, app.sp_lang, [AUTO_LANG] + list(G["LANGS"]), 26).pack(side="left")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(4)))
    lbl(r, "Стиль", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    combo(r, app.sp_style, STYLE_LIST, 24).pack(side="left")
    lbl(r, "Формат", FN.small, MUTED).pack(side="left", padx=(px(14), px(6)))
    combo(r, app.sp_fmt, FORMATS, 30).pack(side="left")
    r = tk.Frame(c2, bg=CARD)
    r.pack(fill="x", pady=(0, px(4)))
    lbl(r, "Длительность ролика, с", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.sp_dur, width=6)
    e.pack(side="left", ipady=px(3))
    lbl(r, "Фонов нужно", FN.small, MUTED).pack(side="left", padx=(px(14), px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.sp_nbg, width=4)
    e.pack(side="left", ipady=px(3))
    lbl(c2, "Длительность: пусто = по озвучке или по сценарию (с озвучкой длину задаёт файл голоса, без неё сцены строятся под это число, например 30). "
            "Фонов: пусто = сколько нужно сценарию; число = программа подгонит выбор фонов под него (меньше или больше разных мест и палитр).", FN.small, MUTED).pack(anchor="w", pady=(0, px(4)))
    lbl(c2, "Текст озвучки (необязательно)", FN.small, MUTED).pack(anchor="w")
    app.sp_text = make_text(c2, 7)
    app.sp_text.pack(fill="x", pady=(px(4), px(6)))

    # ================================================= 4. текст озвучки
    ct = app.section(inner, "4. Текст озвучки",
                     "Программа пишет текст озвучки под нужную длительность: 30 секунд, 3 минуты или 10 минут (длинный текст пишется частями по плану, чтобы не повторялся). "
                     "Язык определяется сам по теме и заметкам или выбирается вручную в шаге 3. Если выбран видео-образец, текст пишется в его ритме. Результат попадёт в поле «Текст озвучки» из шага 3, его можно править.")
    r = tk.Frame(ct, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    lbl(r, "Длительность", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    for txt_, val_ in (("30 с", "30"), ("1 мин", "60"), ("3 мин", "180"), ("5 мин", "300"), ("10 мин", "600")):
        b_ = RBtn(r, txt_, (lambda v=val_: app.sp_dur.set(v)), variant="chip", height=30, pad=12)
        b_.pack(side="left", padx=(0, px(6)))
    lbl(r, "или своё число секунд в шаге 3", FN.small, MUTED).pack(side="left", padx=(px(6), 0))
    r = tk.Frame(ct, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Создать текст озвучки", lambda: create_text(), "primary")
    btn(r, "Определить язык", lambda: (resolve_code(), None), "ghost")
    btn(r, "Посчитать длину", lambda: count_text(), "ghost")
    tk.Label(ct, textvariable=app.sp_lang_info, font=FN.small, fg=ACCENT, bg=CARD, anchor="w").pack(fill="x")
    tk.Label(ct, textvariable=app.sp_txt_info, font=FN.small, fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=px(900)).pack(fill="x")

    def count_text():
        if TX is None:
            return
        t = app.sp_text.get("1.0", "end").strip()
        code = resolve_code()
        n = TX.count_words(t)
        app.sp_txt_info.set("Слов: %d, это около %s при озвучке на %s." % (n, TX.minutes_label(n * 60.0 / TX.WPM.get(code, 135)), TX.lang_name_ru(code)))

    def create_text():
        if TX is None:
            return messagebox.showerror("Текст", "Модуль текста не загрузился: %s" % _TERR)
        topic = app.sp_topic.get().strip()
        hint = app.sp_text.get("1.0", "end").strip()
        if not topic and not hint:
            return messagebox.showinfo("Текст", "Напишите тему в шаге 3.")
        d = parse_dur()
        if d is False:
            return
        if d is None:
            d = float(st["ana"]["duration"]) if st.get("ana") else 30.0
            lg("Длительность не указана: беру %s." % TX.minutes_label(d))
        code = resolve_code()
        key, cl = claude_fn()
        ref = st["ref"] if app.sp_ref_on.get() else None
        if not key and d > 120:
            lg("Без ключа Claude длинный текст получится шаблонным. Для качественного сценария на %s добавьте ключ Anthropic." % TX.minutes_label(d))

        def work():
            return TX.write_voice_text(topic, d, code, cl, ref, hint if len(hint) < 4000 else hint[:4000], lg)

        def done(res):
            txt, rep_ = res
            app.sp_text.delete("1.0", "end")
            app.sp_text.insert("1.0", txt)
            app.sp_txt_info.set(" ".join(rep_))
            lg("ГОТОВО: текст озвучки создан. Дальше: «Создать сценарий» (шаг 5).")
        app.bg(work, done)

    # ================================================= 3. пошаговый сценарий
    c3 = app.section(inner, "5. Пошаговый сценарий",
                     "Таблица шагов: время, что в кадре, камера, звуки. Двойной щелчок по ячейке: править. Ваши правки «кадр/камера/звуки» режиссёры сцен учитывают как пожелания, текст озвучки меняется сразу.")
    r = tk.Frame(c3, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Создать сценарий", lambda: make_script_now(), "primary")
    btn(r, "Сохранить правки", lambda: commit_edits(True), "secondary")
    f_st, tv_st = tree(c3, ("n", "time", "frame", "camera", "sound", "text"),
                       ("№", "Время", "Что в кадре", "Камера", "Звуки", "Озвучка"), (36, 90, 330, 150, 190, 260), 10)
    f_st.pack(fill="x")
    edit = {"w": None}

    def fill_steps():
        tv_st.delete(*tv_st.get_children())
        for s in st["steps"]:
            tv_st.insert("", "end", iid=str(s["n"]), values=(s["n"], s["time"], s["frame"], s["camera"], s["sound"], s["text"]))

    def on_edit(ev):
        if edit["w"]:
            edit["w"].destroy()
            edit["w"] = None
        rid = tv_st.identify_row(ev.y)
        col = tv_st.identify_column(ev.x)
        if not rid or col in ("#1", "#2"):
            return
        ci = int(col[1:]) - 1
        fld = ("n", "time", "frame", "camera", "sound", "text")[ci]
        step = [s for s in st["steps"] if str(s["n"]) == rid][0]
        bx = tv_st.bbox(rid, col)
        if not bx:
            return
        en = tk.Entry(tv_st, bg=FIELD, fg=TEXT, insertbackground=ACCENT, relief="flat", font=FN.small)
        en.insert(0, str(step.get(fld, "")))
        en.place(x=bx[0], y=bx[1], width=max(bx[2], px(240)), height=bx[3])
        en.focus_set()
        en.select_range(0, "end")
        edit["w"] = en

        def ok(_e=None):
            if edit["w"] is not en:
                return
            step[fld] = en.get()
            en.destroy()
            edit["w"] = None
            tv_st.set(rid, col, step[fld])

        def cancel(_e=None):
            en.destroy()
            edit["w"] = None
        en.bind("<Return>", ok)
        en.bind("<Escape>", cancel)
        en.bind("<FocusOut>", ok)
    tv_st.bind("<Double-1>", on_edit)

    def commit_edits(say=False):
        if not st["cfg"]:
            return
        SP.apply_steps(st["cfg"], st["steps"], st["style"])
        if say:
            lg("ГОТОВО: правки сценария сохранены, их учтут режиссёры сцен")

    def make_script_now():
        topic = app.sp_topic.get().strip()
        txt = app.sp_text.get("1.0", "end").strip()
        if not topic and not txt:
            return messagebox.showinfo("Тема", "Напишите тему или вставьте текст.")
        sk = style_key()
        key, cl = claude_fn()
        segs = [list(x) for x in st["segs"]]
        dsec = parse_dur()
        if dsec is False:
            return
        if not segs and SE:
            if st["ref"] and app.sp_ref_on.get():
                segs = SE.segments_from_ref(st["ref"])
                if dsec:
                    k = dsec / float(max(1e-6, st["ref"]["dur"]))
                    segs = SE.split_long([[a_ * k, b_ * k] for a_, b_ in segs])
                lg("Озвучки нет: сцены сделаны по ритму образца (%d). Голос добавьте в шаге 1." % len(segs))
            elif dsec:
                segs = SE.even_segments(dsec)
        lang = resolve_lang()
        st["style"] = sk
        voiced = bool(st["wav"])

        def work():
            return SP.make_script(topic, txt, segs or None, sk, key, cl, lg, lang=lang)

        def done(res):
            steps, cfg = res
            if not voiced:
                for s_ in cfg.get("scenes", []):
                    for k_ in ("voice_a", "voice_b", "fixed"):
                        s_.pop(k_, None)
            if sk in ("cartoon", "infographic", "stick"):
                cfg = apply_fmt(cfg)
                cfg = auto_dyn(cfg, grades=True)
                cfg, bmsg = SE.suggest_backgrounds(cfg, sk, parse_nbg())
                lg(bmsg)
                steps = SP.describe_steps(cfg, sk)
            st["steps"], st["cfg"] = steps, cfg
            fill_steps()
            fill_agents(reset=True)
            lg("ГОТОВО: сценарий создан, шагов %d. Дальше: «Агенты»." % len(steps))
        app.bg(work, done)

    # ================================================= 4. агенты
    c4 = app.section(inner, "6. Агенты",
                     "Сценарист раскадровывает, режиссёры сцен рисуют каждый свою сцену параллельно (до 4 потоков), контролёр дважды проверяет и сам чинит дефекты, звуковик расставляет звуки и музыку. "
                     "Без ключа Claude все роли работают по правилам на вашем компьютере.")
    r = tk.Frame(c4, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    for k, name in AGENT_ROWS:
        tk.Checkbutton(r, text=name, variable=roles_var[k], bg=CARD, fg=TEXT, selectcolor="#1A1A1F", activebackground=CARD,
                       activeforeground=TEXT, font=FN.small).pack(side="left", padx=(0, px(12)))
    f_ag, tv_ag = tree(c4, ("agent", "state", "bar"), ("Агент", "Что делает", "Прогресс"), (170, 480, 230), 4)
    f_ag.pack(fill="x", pady=(0, px(6)))

    def fill_agents(reset=False):
        tv_ag.delete(*tv_ag.get_children())
        for k, name in AGENT_ROWS:
            tv_ag.insert("", "end", iid=k, values=(name, "ждёт", _bar(0)))

    fill_agents()

    def pump():
        try:
            while True:
                role, f, msg = pq.get_nowait()
                if tv_ag.exists(role):
                    tv_ag.item(role, values=(dict(AGENT_ROWS)[role], msg, _bar(f)))
        except queue.Empty:
            pass
        if st["busy"] or not pq.empty():
            inner.after(150, pump)

    def run_now():
        if not st["cfg"]:
            return messagebox.showinfo("Агенты", "Сначала создайте сценарий (шаг 5).")
        commit_edits()
        roles = [k for k, _ in AGENT_ROWS if roles_var[k].get()]
        if not roles:
            return messagebox.showinfo("Агенты", "Отметьте хотя бы одну роль.")
        key, cl = claude_fn()
        cfg, sk = st["cfg"], st["style"]
        topic, lang = app.sp_topic.get().strip(), resolve_lang()
        segs = [list(x) for x in st["segs"]]
        fill_agents(reset=True)
        st["busy"] = True
        inner.after(150, pump)

        def progress(role, f, msg):
            pq.put((role, f, msg))

        def work():
            return SP.run_agents(cfg, roles, key, cl, lg, progress, style=sk, topic=topic, segments=segs or None, workers=4, lang=lang)

        def done(res):
            st["busy"] = False
            c2_, rep = res
            if sk in ("cartoon", "infographic", "stick"):
                c2_ = auto_dyn(c2_)
            st["cfg"] = c2_
            st["steps"] = SP.describe_steps(c2_, sk)
            fill_steps()
            for role, msg in rep["status"].items():
                pq.put((role, 1.0, msg))
            pump()
            if rep["issues"]:
                lg("Замечания, которые остались: " + "; ".join(rep["issues"][:6]))
            lg("ГОТОВО: агенты закончили работу%s" % ("" if key else " (без ключа Claude, по правилам)"))
        app.bg(work, lambda r_: done(r_))
    r = tk.Frame(c4, bg=CARD)
    r.pack(fill="x")
    btn(r, "Запустить агентов", run_now, "primary")

    # ================================================= 5. рендер
    c5 = app.section(inner, "11. Сборка видео",
                     "Контактный лист показывает по два кадра каждой сцены. Перед сборкой контролёр ещё раз проверяет и исправляет сценарий, после сборки проверяется само видео: чёрные и застывшие кадры, длина, звук, громкость. "
                     "Готовый ролик: папка StoryVideoAI/studio. Для пробы нарисуйте 1-2 сцены («Только сцены»).")
    r = tk.Frame(c5, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    lbl(r, "Формат", FN.small, MUTED).pack(side="left", padx=(0, px(6)))
    combo(r, app.sp_fmt, FORMATS, 30).pack(side="left")
    lbl(r, "Качество", FN.small, MUTED).pack(side="left", padx=(px(12), px(6)))
    combo(r, app.sp_q, ["540p", "720p", "1080p"], 6).pack(side="left")
    lbl(r, "Кадров/с", FN.small, MUTED).pack(side="left", padx=(px(12), px(6)))
    combo(r, app.sp_fps, ["24", "30", "60"], 4).pack(side="left")
    lbl(r, "Только сцены (1-3)", FN.small, MUTED).pack(side="left", padx=(px(12), px(6)))
    e = make_entry(r)
    e.configure(textvariable=app.sp_part, width=8)
    e.pack(side="left", ipady=px(3))
    app.sp_rep = make_text(c5, 7)
    app.sp_rep.pack(fill="x", pady=(0, px(6)))
    sheet_lbl = tk.Label(c5, bg=CARD, bd=0)
    sheet_lbl.pack(anchor="w", pady=(0, px(6)))
    keep = {}

    def say(text):
        app.sp_rep.delete("1.0", "end")
        app.sp_rep.insert("1.0", text)

    def need_cfg():
        if not st["cfg"]:
            messagebox.showinfo("Студия", "Сначала создайте сценарий (шаг 5) или загрузите образец.")
            return False
        return True

    def preview_now():
        if not need_cfg():
            return
        commit_edits()
        cfg, sk = st["cfg"], st["style"]
        out = str(root / "preview.png")

        def work():
            SP.preview_sheet(cfg, sk, out)
            return out

        def done(p):
            try:
                from PIL import Image, ImageTk
                im = Image.open(p)
                w = min(px(900), im.width)
                im = im.resize((w, max(1, int(im.height * w / float(im.width)))))
                keep["img"] = ImageTk.PhotoImage(im)
                sheet_lbl.configure(image=keep["img"])
            except Exception:
                G["open_path"](p)
            lg("ГОТОВО: предпросмотр %s" % p)
        app.bg(work, done)

    def fit_now():
        if not need_cfg():
            return
        d = parse_dur()
        if d is None:
            return messagebox.showinfo("Длительность", "Впишите длительность в шаге 3 (секунды).")
        if d is False:
            return
        c_, ok, msg = SE.fit_duration(st["cfg"], d)
        if ok:
            st["cfg"] = c_
            st["steps"] = SP.describe_steps(c_, st["style"])
            fill_steps()
        lg(("ГОТОВО: " if ok else "Не получилось: ") + msg)
        app.sp_total.set(msg)

    def parse_only():
        pt = app.sp_part.get().strip()
        if not pt:
            return None
        a, _, b_ = pt.partition("-")
        return list(range(int(a) - 1, int(b_ or a)))

    def render_now(cfg=None, sk=None, voice=None, tag="studio_video"):
        cfg = cfg or st["cfg"]
        sk = sk or st["style"]
        if not cfg:
            return messagebox.showinfo("Студия", "Сначала создайте сценарий (шаг 5).")
        commit_edits()
        try:
            w_, h_ = out_wh()
            fps = int(app.sp_fps.get())
            only = parse_only()
        except Exception:
            return messagebox.showerror("Рендер", "Проверьте размер, кадры/с и формат «Только сцены»: 1-3")
        if sk == "animal" and w_ > h_:
            messagebox.showinfo("Формат", "«Мир животных» рисуется только вертикально 9:16. Собираю вертикальный ролик.")
            w_, h_ = h_, w_
        if sk in ("cartoon", "infographic", "stick") and SE:
            cfg = SE.set_format(cfg, w_, h_)
            st["cfg"] = cfg
        voice = voice if voice is not None else st["wav"]
        folder = root / time.strftime("%Y%m%d_%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        out = str(folder / (tag + ".mp4"))
        try:
            (folder / "scenario_data.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1, default=list), encoding="utf-8")
        except Exception:
            pass

        def work():
            # контролёр сам чинит дефекты перед рендером (правило: проверки находят и исправляют на месте)
            SP.run_agents(cfg, ["controller"], "", None, lg, None, style=sk)
            return SP.render_video(cfg, sk, out, voice, "ffmpeg", w_, h_, fps, lg, only)

        def done(res):
            probs = res["problems"]
            say("Готово: %s\nДлина: %.0f с\n\n%s" % (out, res["dur"], ("Проверка видео, замечания:\n" + "\n".join("• " + x for x in probs)) if probs else "Проверка видео: замечаний нет."))
            lg("ГОТОВО: ролик %s" % out)
            G["open_path"](folder)
        app.bg(work, done)

    def load_sample(name):
        try:
            cfg, sk, vf = SP.sample_cfg(name)
        except Exception as ex:
            return messagebox.showerror("Образец", "Образец недоступен: %s" % ex)
        st["cfg"], st["style"] = cfg, sk
        st["steps"] = SP.describe_steps(cfg, sk)
        fill_steps()
        app.sp_topic.set(cfg.get("title", app.sp_topic.get()))
        lg("Образец загружен: %s, сцен %d. Нажмите «Собрать видео» (озвучка образца: %s)." % (cfg.get("title", name), len(cfg.get("scenes", [])), "есть" if vf else "нет"))
        st["sample_voice"] = vf

    r = tk.Frame(c5, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Предпросмотр-лист", preview_now, "secondary")
    btn(r, "Подогнать длительность", lambda: fit_now(), "secondary")
    btn(r, "Собрать видео", lambda: render_now(), "primary")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
    r = tk.Frame(c5, bg=CARD)
    r.pack(fill="x")
    lbl(r, "Образцы (готовые ролики, собранные тем же движком):", FN.small, MUTED).pack(side="left", padx=(0, px(8)))
    btn(r, "Образец: Телефон перед сном", lambda: (load_sample("phone"), render_now(voice=st.get("sample_voice") or "", tag="sample_phone")), "ghost")
    btn(r, "Образец: Мост", lambda: (load_sample("bridge"), render_now(voice=st.get("sample_voice") or "", tag="sample_bridge")), "ghost")

    # ================================================= 6. редактор кадров и предпросмотр
    def fmt_changed(*_a):
        if st["cfg"] and SE and st["style"] in ("cartoon", "infographic", "stick"):
            st["cfg"] = apply_fmt(st["cfg"])
            ed_fill(True)
    app.sp_fmt.trace_add("write", lambda *a: fmt_changed()) if hasattr(app.sp_fmt, "trace_add") else None
    c6 = app.section(inner, "8. Редактор и предпросмотр",
                     "Выберите сцену слева, двигайте ползунок времени: справа живой кадр. Можно сменить фон, цвет (грейд), камеру, переход и выражение героя, "
                     "нажать «Динамичнее» (резки и дрожь на ударе) и посмотреть сцену в движении. «Быстрый ролик» собирает всё видео в малом размере 360x640 для проверки. "
                     "Работает для стилей «Мультфильм-история» и «Инфографика-ролик».")
    ed = {"fi": None, "play": 0, "img": None, "sel": 0, "frames": None}
    app.sp_e_bg = tk.StringVar(value="")
    app.sp_e_grade = tk.StringVar(value="")
    app.sp_e_cam = tk.StringVar(value=SE.CAM_PRESETS[0] if SE else "")
    app.sp_e_trn = tk.StringVar(value="")
    app.sp_e_expr = tk.StringVar(value="")
    app.sp_e_t = tk.DoubleVar(value=0.0)
    app.sp_e_tl = tk.StringVar(value="0.0 / 0.0 с")
    body = tk.Frame(c6, bg=CARD)
    body.pack(fill="x")
    left = tk.Frame(body, bg=CARD)
    left.pack(side="left", fill="both", expand=True, padx=(0, px(12)))
    right = tk.Frame(body, bg=CARD)
    right.pack(side="left", anchor="n")
    f_ed, tv_ed = tree(left, ("n", "a", "d", "cam", "bg", "gr"), ("№", "Начало", "Длина", "Камера", "Фон", "Цвет"), (36, 70, 70, 110, 170, 90), 10)
    f_ed.pack(fill="x", pady=(0, px(6)))
    frame_ = tk.Frame(right, bg="#0C0C0E", highlightthickness=2, highlightbackground=ACCENT, highlightcolor=ACCENT, bd=0)
    frame_.pack(anchor="n")
    prev_lbl = tk.Label(frame_, bg="#0C0C0E", bd=0, width=34, height=15, fg=MUTED, text="Выберите сцену слева", font=FN.small)
    prev_lbl.pack(padx=px(3), pady=px(3))
    sc = ttk.Scale(right, from_=0.0, to=1.0, variable=app.sp_e_t, orient="horizontal", length=px(300), command=lambda v: ed_slide())
    sc.pack(fill="x", pady=(px(4), 0))
    tk.Label(right, textvariable=app.sp_e_tl, font=FN.small, fg=MUTED, bg=CARD).pack(anchor="w")
    tk.Label(right, textvariable=app.sp_total, font=FN.small, fg=MUTED, bg=CARD, justify="left", wraplength=px(300)).pack(anchor="w")


    # плёнка сцен: миниатюры всех сцен, щелчок выбирает сцену
    film_wrap = tk.Frame(c6, bg=CARD)
    film_wrap.pack(fill="x", pady=(px(8), 0))
    film = tk.Canvas(film_wrap, bg="#0C0C0E", height=px(128), highlightthickness=1, highlightbackground="#2C2C33", bd=0)
    film_sb = ttk.Scrollbar(film_wrap, orient="horizontal", command=film.xview)
    film.configure(xscrollcommand=film_sb.set)
    film.pack(fill="x")
    film_sb.pack(fill="x")
    fl = {"sig": None, "q": queue.Queue(), "imgs": [], "rects": [], "busy": False}

    def film_build():
        if SE is None or not st["cfg"] or st["style"] not in ("cartoon", "infographic", "stick"):
            return
        try:
            sig = hash(json.dumps(st["cfg"], sort_keys=True, default=str))
        except Exception:
            sig = id(st["cfg"])
        if sig == fl["sig"] or fl["busy"]:
            return
        fl["sig"], fl["busy"] = sig, True
        cfg = st["cfg"]

        def job():
            res = []
            try:
                starts, durs = SE._timing(cfg)
                for i in range(len(cfg["scenes"])):
                    try:
                        res.append((i, durs[i], SE.frame(cfg, i, durs[i] * 0.45, 96).copy()))
                    except Exception:
                        pass
            finally:
                fl["q"].put(res)
        import threading
        threading.Thread(target=job, daemon=True).start()

    def film_draw(res):
        from PIL import ImageTk
        fl["busy"] = False
        film.delete("all")
        fl["imgs"], fl["rects"] = [], []
        x = px(6)
        hh = px(128)
        for i, d, im in res:
            w0, h0 = im.size
            k = (hh - px(30)) / float(h0)
            im = im.resize((max(8, int(w0 * k)), max(8, int(h0 * k))))
            ph = ImageTk.PhotoImage(im)
            fl["imgs"].append(ph)
            rc = film.create_rectangle(x - 3, 3, x + im.width + 3, hh - 4, outline="#2C2C33", width=2, fill="#1A1A1F")
            film.create_image(x, 8, anchor="nw", image=ph)
            film.create_text(x + im.width // 2, hh - 14, text="%d · %.1f с" % (i + 1, d), fill=MUTED, font=FN.small)
            fl["rects"].append((rc, i))
            for item in (rc,):
                film.tag_bind(item, "<Button-1>", (lambda _e, k_=i: film_pick(k_)))
            x += im.width + px(14)
        film.configure(scrollregion=(0, 0, x, hh))
        film.bind("<Button-1>", film_click)
        film_mark()

    def film_click(ev):
        x = film.canvasx(ev.x)
        for rc, i in fl["rects"]:
            a = film.coords(rc)
            if a and a[0] <= x <= a[2]:
                return film_pick(i)

    def film_pick(i):
        if st["cfg"] and 0 <= i < len(st["cfg"].get("scenes", [])):
            tv_ed.selection_set(str(i))
            tv_ed.see(str(i))

    def film_mark():
        for rc, i in fl["rects"]:
            film.itemconfigure(rc, outline=(ACCENT if i == ed["sel"] else "#2C2C33"), width=(3 if i == ed["sel"] else 2))

    def ed_ok():
        if SE is None:
            messagebox.showerror("Редактор", "Модуль редактора не загрузился: %s" % _EERR)
            return False
        if not st["cfg"]:
            messagebox.showinfo("Редактор", "Сначала создайте сценарий (шаг 5) или загрузите образец.")
            return False
        if st["style"] not in ("cartoon", "infographic", "stick"):
            messagebox.showinfo("Редактор", "Редактор кадров работает для стилей «Мультфильм-история» и «Инфографика-ролик».")
            return False
        return True

    def ed_sel():
        sel = tv_ed.selection()
        return (int(sel[0]) if sel else ed["sel"])

    def ed_fill(keep_sel=True):
        i0 = ed["sel"]
        tv_ed.delete(*tv_ed.get_children())
        if not st["cfg"] or SE is None:
            return
        for row in SE.scene_rows(st["cfg"]):
            tv_ed.insert("", "end", iid=str(row[0] - 1), values=row)
        n = len(st["cfg"].get("scenes", []))
        ed["sig"] = (id(st["cfg"]), n)
        try:
            bg_fill()
        except Exception:
            pass
        try:
            tt = sum(SE._timing(st["cfg"])[1])
            app.sp_total.set("Длина ролика: %.1f с, сцен %d, формат %s" % (tt, n, "16:9" if st["cfg"]["size"][0] > st["cfg"]["size"][1] else "9:16"))
        except Exception:
            pass
        if n:
            i0 = min(i0, n - 1) if keep_sel else 0
            tv_ed.selection_set(str(i0))
            ed["sel"] = i0
            ed_load_fields()

    def ed_load_fields():
        if not st["cfg"]:
            return
        s = st["cfg"]["scenes"][ed["sel"]]
        app.sp_e_bg.set(s.get("bg", ""))
        app.sp_e_grade.set(s.get("grade", ""))
        app.sp_e_trn.set(s.get("transition", "cut"))
        a = (s.get("actors") or [None])[0]
        ex = ""
        try:
            ex = a["expr"][0][1] if a and a.get("expr") else ""
        except Exception:
            ex = ""
        app.sp_e_expr.set(ex)
        d = SE._dur(st["cfg"], ed["sel"])
        sc.configure(to=max(0.1, d - 0.05))
        app.sp_e_t.set(min(app.sp_e_t.get(), d - 0.05))
        ed_show()

    def ed_show():
        if not st["cfg"] or SE is None or st["style"] not in ("cartoon", "infographic", "stick"):
            return
        i, t = ed["sel"], float(app.sp_e_t.get())
        try:
            d = SE._dur(st["cfg"], i)
            app.sp_e_tl.set("%.1f / %.1f с" % (t, d))
            im = SE.frame(st["cfg"], i, t, 330)
            from PIL import ImageTk
            ed["img"] = ImageTk.PhotoImage(im)
            prev_lbl.configure(image=ed["img"], width=im.width, height=im.height, text="")
        except Exception as ex:
            prev_lbl.configure(image="", text="Кадр не нарисован: %s" % ex)

    ed["job"] = None

    def ed_slide():
        if ed["job"]:
            try:
                inner.after_cancel(ed["job"])
            except Exception:
                pass
        ed["job"] = inner.after(120, ed_show)

    def ed_pick(_e=None):
        sel = tv_ed.selection()
        if sel:
            ed["play"] += 1
            ed["sel"] = int(sel[0])
            app.sp_e_t.set(0.0)
            ed_load_fields()
            film_mark()
    tv_ed.bind("<<TreeviewSelect>>", ed_pick)

    def ed_push():
        st["undo"].append(__import__("copy").deepcopy(st["cfg"]))
        del st["undo"][:-12]

    def ed_commit(new_cfg=None, say=None):
        if new_cfg is not None:
            st["cfg"] = new_cfg
        st["steps"] = SP.describe_steps(st["cfg"], st["style"])
        fill_steps()
        ed_fill()
        if say:
            lg(say)

    def combo_row(parent, label, var, values, w):
        lbl(parent, label, FN.small, MUTED).pack(side="left", padx=(0, px(4)))
        combo(parent, var, values, w, state="readonly").pack(side="left", padx=(0, px(10)))

    ctl = tk.Frame(c6, bg=CARD)
    ctl.pack(fill="x", pady=(px(8), px(4)))
    try:
        import cartoon2d as _C2
        bgs, grs, exs = list(_C2.bg_names()), list(_C2.grade_names()), list(_C2.expressions())
    except Exception:
        bgs, grs, exs = [], [], []
    combo_row(ctl, "Фон", app.sp_e_bg, bgs, 20)
    combo_row(ctl, "Цвет", app.sp_e_grade, grs, 10)
    combo_row(ctl, "Переход", app.sp_e_trn, ["cut", "flash", "swipe", "dissolve", "iris"], 9)
    ctl2 = tk.Frame(c6, bg=CARD)
    ctl2.pack(fill="x", pady=(0, px(6)))
    combo_row(ctl2, "Герой", app.sp_e_expr, [""] + exs, 12)
    combo_row(ctl2, "Камера", app.sp_e_cam, SE.CAM_PRESETS if SE else [], 20)

    def ed_apply():
        if not ed_ok():
            return
        ed_push()
        i = ed["sel"]
        SE.set_fields(st["cfg"], i, bg=app.sp_e_bg.get() or None, grade=app.sp_e_grade.get() or None,
                      transition=app.sp_e_trn.get() or None, expr=app.sp_e_expr.get() or None)
        cam = app.sp_e_cam.get()
        if cam == "Динамика (резки)":
            ref = st["ref"] if app.sp_ref_on.get() else None
            st["cfg"], _n = SE.dynamize(st["cfg"], SE.LEVELS.get(app.sp_dyn.get(), "mid"), ref=ref, scenes=[i], force=True)
        elif cam and cam != "Не менять":
            SE.apply_preset(st["cfg"], i, cam)
        app.sp_e_cam.set("Не менять")
        ed_commit(say="Сцена %d изменена." % (i + 1))

    def ed_dyn(all_scenes):
        if not ed_ok():
            return
        ed_push()
        ref = st["ref"] if app.sp_ref_on.get() else None
        scenes = None if all_scenes else [ed["sel"]]
        st["cfg"], n = SE.dynamize(st["cfg"], SE.LEVELS.get(app.sp_dyn.get(), "mid"), ref=ref, scenes=scenes, force=not all_scenes)
        ed_commit(say="Динамичнее: изменено сцен %d%s." % (n, " (ритм образца)" if ref else ""))

    def ed_undo():
        if not st["undo"]:
            return messagebox.showinfo("Редактор", "Нечего отменять.")
        st["cfg"] = st["undo"].pop()
        ed_commit(say="Правка отменена.")

    def ed_stop():
        ed["play"] += 1

    def ed_play():
        if not ed_ok():
            return
        ed["play"] += 1
        token, i, cfg = ed["play"], ed["sel"], st["cfg"]
        lg("Готовлю кадры сцены %d для просмотра…" % (i + 1))

        def work():
            return SE.frames(cfg, i, fps=10, width=300)

        def done(res):
            from PIL import ImageTk
            frs, fps = res
            ed["frames"] = [ImageTk.PhotoImage(f) for f in frs]
            n = len(ed["frames"])

            def step(k=0):
                if ed["play"] != token or k >= n:
                    return
                prev_lbl.configure(image=ed["frames"][k], width=frs[k].width, height=frs[k].height, text="")
                app.sp_e_tl.set("%.1f / %.1f с" % (k / float(fps), n / float(fps)))
                inner.after(int(1000 / fps), lambda: step(k + 1))
            step(0)
        app.bg(work, done)

    def ed_quick():
        if not ed_ok():
            return
        cfg, sk = st["cfg"], st["style"]
        voice = st["wav"]
        folder = root / "quick"
        folder.mkdir(parents=True, exist_ok=True)
        land = app.sp_fmt.get().startswith("16") and sk != "animal"
        qw, qh = (640, 360) if land else (360, 640)
        cfg = SE.set_format(cfg, qw, qh) if sk in ("cartoon", "infographic", "stick") else cfg
        out = str(folder / ("quick_%dx%d.mp4" % (qw, qh)))

        def work():
            return SP.render_video(cfg, sk, out, voice, "ffmpeg", qw, qh, 15, lg, None)

        def done(res):
            lg("ГОТОВО: быстрый ролик %s (%.0f с)" % (out, res["dur"]))
            G["open_path"](out)
        app.bg(work, done)

    r = tk.Frame(c6, bg=CARD)
    r.pack(fill="x", pady=(0, px(4)))
    btn(r, "Применить к сцене", ed_apply, "primary")
    btn(r, "Динамичнее: сцена", lambda: ed_dyn(False), "secondary")
    btn(r, "Динамичнее: все сцены", lambda: ed_dyn(True), "secondary")
    btn(r, "Отменить", ed_undo, "ghost")
    r = tk.Frame(c6, bg=CARD)
    r.pack(fill="x")
    btn(r, "▶ Играть сцену", ed_play, "secondary")
    btn(r, "■ Стоп", ed_stop, "ghost")
    btn(r, "Обновить список", lambda: ed_fill(True), "ghost")
    btn(r, "Быстрый ролик (малый размер)", ed_quick, "secondary")
    btn(r, "Собрать видео", lambda: render_now(), "primary")

    # список сцен обновляется, когда сценарий создан, изменён агентами или загружен образец
    ed["sig"] = None

    def ed_watch():
        try:
            sig = (id(st["cfg"]), len(st["cfg"]["scenes"]) if st["cfg"] else 0)
            if sig != ed["sig"] and st["cfg"]:
                ed["sig"] = sig
                if st["style"] in ("cartoon", "infographic", "stick") and SE is not None:
                    ed_fill(False)
        except Exception:
            pass
        try:
            film_build()
            while True:
                film_draw(fl["q"].get_nowait())
        except queue.Empty:
            pass
        except Exception:
            fl["busy"] = False
        inner.after(1500, ed_watch)
    inner.after(1500, ed_watch)


    # ================================================= 7. фоны сцен
    c7 = app.section(inner, "7. Фоны сцен",
                     "Программа сама подбирает фон каждой сцены по тексту и предметам и говорит, сколько разных фонов нужно. Если нужно иное число, впишите его в шаге 3 («Фонов нужно») "
                     "и нажмите «Подобрать фоны». Любой фон можно заменить сразу во всех сценах или взять свою картинку (jpg, png): она растянется на весь кадр.")
    tk.Label(c7, textvariable=app.sp_bg_sum, font=FN.small, fg=TEXT, bg=CARD, anchor="w", justify="left", wraplength=px(900)).pack(fill="x", pady=(0, px(4)))
    f_bg, tv_bg = tree(c7, ("bg", "sc", "n"), ("Фон", "Сцены", "Сколько"), (330, 380, 90), 6)
    f_bg.pack(fill="x", pady=(0, px(6)))
    bgmap = {}

    def bg_fill():
        tv_bg.delete(*tv_bg.get_children())
        bgmap.clear()
        if not st["cfg"] or SE is None:
            return
        for i, (k, nums) in enumerate(SE.bg_plan(st["cfg"])):
            bgmap[str(i)] = k
            tv_bg.insert("", "end", iid=str(i), values=(SE.bg_label(k), ", ".join(str(x) for x in nums), len(nums)))
        app.sp_bg_sum.set(SE.bg_report(st["cfg"]) + " Выберите строку, чтобы заменить фон.")

    r = tk.Frame(c7, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    combo_row(r, "Заменить на", app.sp_bg_rep, bgs, 22)

    def bg_sel():
        sel = tv_bg.selection()
        return bgmap.get(sel[0]) if sel else None

    def bg_suggest():
        if not ed_ok():
            return
        c_, msg = SE.suggest_backgrounds(st["cfg"], st["style"], parse_nbg())
        ref = st["ref"] if app.sp_ref_on.get() else None
        n_col = 0
        if ref:
            c_, n_col = SE.bg_from_ref(c_, ref)
        text = SE.bg_proposal_text(st["cfg"], c_)
        if ref:
            text += "\n\nЦвета фонов (день, закат, тепло, ночь) взяты по кадрам видео-образца: перекрашено сцен %d." % n_col
        if not messagebox.askyesno("Фоны: подтвердите", text + "\n\nПодтвердить и нарисовать?"):
            return lg("Фоны не изменены.")
        ed_push()
        ed_commit(c_, msg + (" Цвета по видео-образцу." if ref else ""))

    def bg_colors_ref():
        if not ed_ok():
            return
        if not st["ref"]:
            return messagebox.showinfo("Фоны", "Сначала выберите видео-образец (шаг 2).")
        c_, n_ = SE.bg_from_ref(st["cfg"], st["ref"])
        if not messagebox.askyesno("Цвета по видео", "Перекрасить фоны %d сцен по цветам кадров образца?" % n_):
            return
        ed_push()
        ed_commit(c_, "Фоны перекрашены по образцу: сцен %d." % n_)

    def bg_replace():
        if not ed_ok():
            return
        k = bg_sel()
        if not k:
            return messagebox.showinfo("Фоны", "Выберите строку в таблице фонов.")
        new = app.sp_bg_rep.get()
        if not new:
            return messagebox.showinfo("Фоны", "Выберите, на какой фон заменить.")
        ed_push()
        c_, n = SE.replace_bg(st["cfg"], k, new)
        ed_commit(c_, "Фон заменён в %d сценах." % n)

    def bg_own():
        if not ed_ok():
            return
        k = bg_sel()
        if not k:
            return messagebox.showinfo("Фоны", "Выберите строку в таблице фонов: свою картинку поставлю вместо неё.")
        p = filedialog.askopenfilename(title="Своя картинка для фона", filetypes=[("Картинки", "*.jpg *.jpeg *.png *.webp *.bmp"), ("Все файлы", "*.*")])
        if not p:
            return
        ed_push()
        c_, n = SE.replace_bg(st["cfg"], k, "file:" + p)
        ed_commit(c_, "Своя картинка поставлена в %d сценах." % n)

    btn(r, "Заменить везде", bg_replace, "secondary")
    btn(r, "Свой фон из картинки", bg_own, "secondary")
    btn(r, "Цвета по видео-образцу", bg_colors_ref, "secondary")
    btn(r, "Подобрать фоны", bg_suggest, "primary")
    bg_fill()


    # ================================================= 9. название, описание, теги
    cm = app.section(inner, "9. Название, описание и теги",
                     "По тексту озвучки и теме программа пишет название (до 70 знаков), описание и теги на языке ролика. С ключом Claude текст сильнее, без ключа это простой шаблон, его нужно отредактировать. "
                     "Кнопки копируют текст для вставки в YouTube Studio.")
    r = tk.Frame(cm, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Создать название, описание и теги", lambda: meta_make(), "primary")
    btn(r, "Копировать название", lambda: meta_copy("title"), "secondary")
    btn(r, "Копировать описание", lambda: meta_copy("desc"), "secondary")
    btn(r, "Копировать теги", lambda: meta_copy("tags"), "secondary")
    btn(r, "Сохранить в файл", lambda: meta_save(), "ghost")
    lbl(cm, "Название", FN.small, MUTED).pack(anchor="w")
    e = make_entry(cm)
    e.configure(textvariable=app.sp_title)
    e.pack(fill="x", ipady=px(4), pady=(px(2), px(2)))
    title_cnt = tk.StringVar(value="")
    tk.Label(cm, textvariable=title_cnt, font=FN.small, fg=MUTED, bg=CARD, anchor="w").pack(fill="x", pady=(0, px(6)))
    lbl(cm, "Описание", FN.small, MUTED).pack(anchor="w")
    app.sp_desc = make_text(cm, 8)
    app.sp_desc.pack(fill="x", pady=(px(2), px(6)))
    lbl(cm, "Теги (через запятую)", FN.small, MUTED).pack(anchor="w")
    e = make_entry(cm)
    e.configure(textvariable=app.sp_tags)
    e.pack(fill="x", ipady=px(4), pady=(px(2), 0))

    def _title_cnt(*_a):
        n = len(app.sp_title.get())
        title_cnt.set("%d знаков%s" % (n, "" if n <= 70 else ": длинновато, YouTube обрежет после ~70"))
    app.sp_title.trace_add("write", _title_cnt) if hasattr(app.sp_title, "trace_add") else None

    def script_text():
        t = app.sp_text.get("1.0", "end").strip()
        if t:
            return t
        if st["cfg"]:
            return "\n\n".join(str(sc.get("text", "")) for sc in st["cfg"].get("scenes", []) if sc.get("text"))
        return ""

    def meta_make():
        if TX is None:
            return messagebox.showerror("Название", "Модуль текста не загрузился: %s" % _TERR)
        topic = app.sp_topic.get().strip()
        txt = script_text()
        if not topic and not txt:
            return messagebox.showinfo("Название", "Нужна тема (шаг 3) или текст озвучки.")
        code = resolve_code()
        key, cl = claude_fn()

        def work():
            return TX.make_meta(topic, txt, code, cl)

        def done(m):
            app.sp_title.set(m["title"])
            app.sp_desc.delete("1.0", "end")
            app.sp_desc.insert("1.0", m["description"])
            app.sp_tags.set(", ".join(m["tags"]))
            lg("ГОТОВО: название, описание и теги (%s)." % m.get("note", ""))
        app.bg(work, done)

    def meta_copy(what):
        v = app.sp_title.get() if what == "title" else (app.sp_desc.get("1.0", "end").strip() if what == "desc" else app.sp_tags.get())
        try:
            app.clipboard_clear()
            app.clipboard_append(v)
            lg("Скопировано: %s" % {"title": "название", "desc": "описание", "tags": "теги"}[what])
        except Exception:
            pass

    def meta_save():
        t = "НАЗВАНИЕ\n%s\n\nОПИСАНИЕ\n%s\n\nТЕГИ\n%s\n" % (app.sp_title.get(), app.sp_desc.get("1.0", "end").strip(), app.sp_tags.get())
        p = root / ("meta_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
        try:
            p.write_text(t, encoding="utf-8")
            lg("ГОТОВО: сохранено %s" % p)
            G["open_path"](root)
        except Exception as ex:
            messagebox.showerror("Сохранение", str(ex))

    # ================================================= 10. обложка
    cc = app.section(inner, "10. Обложка",
                     "Программа рисует 4 варианта обложки из самых выразительных кадров вашего ролика и ставит крупное название. Можно добавить свой пример обложки: "
                     "его главный цвет станет акцентом, а сама картинка будет пятым вариантом. Размер зависит от формата ролика (16:9 или 9:16).")
    cov = {"paths": [], "sel": 0, "example": None, "imgs": [], "labels": []}
    app.sp_cov_info = tk.StringVar(value="Вариантов пока нет.")
    r = tk.Frame(cc, bg=CARD)
    r.pack(fill="x", pady=(0, px(6)))
    btn(r, "Создать варианты обложки", lambda: cov_make(), "primary")
    btn(r, "Свой пример обложки", lambda: cov_example(), "secondary")
    btn(r, "Сохранить выбранную", lambda: cov_save(), "secondary")
    btn(r, "Папка", lambda: G["open_path"](root), "ghost")
    tk.Label(cc, textvariable=app.sp_cov_info, font=FN.small, fg=MUTED, bg=CARD, anchor="w", justify="left", wraplength=px(900)).pack(fill="x", pady=(0, px(6)))
    gal = tk.Frame(cc, bg=CARD)
    gal.pack(fill="x")

    def cov_example():
        p = filedialog.askopenfilename(title="Пример обложки", filetypes=[("Картинки", "*.jpg *.jpeg *.png *.webp *.bmp"), ("Все файлы", "*.*")])
        if p:
            cov["example"] = p
            app.sp_cov_info.set("Пример: %s. Нажмите «Создать варианты обложки»." % os.path.basename(p))

    def cov_show():
        from PIL import Image, ImageTk
        for w in gal.winfo_children():
            w.destroy()
        cov["imgs"], cov["labels"] = [], []
        for i, p in enumerate(cov["paths"]):
            im = Image.open(p)
            wv = px(420) if im.width >= im.height else px(210)
            im = im.resize((wv, max(1, int(im.height * wv / float(im.width)))))
            ph = ImageTk.PhotoImage(im)
            cov["imgs"].append(ph)
            lb = tk.Label(gal, image=ph, bd=0, bg="#0C0C0E", highlightthickness=3, highlightbackground=(ACCENT if i == cov["sel"] else "#2C2C33"))
            lb.grid(row=i // 2, column=i % 2, padx=px(6), pady=px(6))
            lb.bind("<Button-1>", (lambda _e, k=i: cov_pick(k)))
            cov["labels"].append(lb)

    def cov_pick(i):
        cov["sel"] = i
        for k, lb in enumerate(cov["labels"]):
            lb.configure(highlightbackground=(ACCENT if k == i else "#2C2C33"))
        app.sp_cov_info.set("Выбран вариант %d. «Сохранить выбранную» сохранит его в файл." % (i + 1))

    def cov_make():
        if TX is None or SE is None:
            return messagebox.showerror("Обложка", "Модуль не загрузился.")
        if not st["cfg"]:
            return messagebox.showinfo("Обложка", "Сначала создайте сценарий (шаг 5): обложка рисуется из его кадров.")
        if st["style"] not in ("cartoon", "infographic", "stick"):
            return messagebox.showinfo("Обложка", "Обложка сейчас рисуется для стилей «Мультфильм-история» и «Инфографика-ролик».")
        title = app.sp_title.get().strip() or app.sp_topic.get().strip()
        if not title:
            return messagebox.showinfo("Обложка", "Впишите название (шаг 9) или тему (шаг 3).")
        cfg = st["cfg"]
        land = app.sp_fmt.get().startswith("16")
        size = (1280, 720) if land else (720, 1280)
        folder = str(root / ("cover_%s" % time.strftime("%Y%m%d_%H%M%S")))
        app.sp_cov_info.set("Рисую варианты…")

        def work():
            return TX.cover_variants(cfg, title, folder, size, 4, cov["example"], lg)

        def done(paths):
            cov["paths"], cov["sel"] = paths, 0
            cov_show()
            app.sp_cov_info.set("Готово: %d вариантов. Щёлкните по нужному, затем «Сохранить выбранную»." % len(paths))
            lg("ГОТОВО: обложки в папке %s" % folder)
        app.bg(work, done)

    def cov_save():
        if not cov["paths"]:
            return messagebox.showinfo("Обложка", "Сначала создайте варианты.")
        dst = filedialog.asksaveasfilename(title="Сохранить обложку", defaultextension=".png", initialfile="cover.png", filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
        if not dst:
            return
        try:
            from PIL import Image
            im = Image.open(cov["paths"][cov["sel"]]).convert("RGB")
            im.save(dst, quality=95)
            lg("ГОТОВО: обложка сохранена %s" % dst)
        except Exception as ex:
            messagebox.showerror("Обложка", str(ex))

    # ================================================= шапка: состояние и переход по шагам, порядок разделов
    ORDER = [(c1, "1 Озвучка"), (c1b, "2 Образец"), (cpy, "2б Копия"), (cai, "2в Рисовка"), (c2, "3 Тема"), (ct, "4 Текст"), (c3, "5 Сценарий"), (c4, "6 Агенты"),
             (c7, "7 Фоны"), (c6, "8 Редактор"), (cm, "9 Название"), (cc, "10 Обложка"), (c5, "11 Сборка")]
    top = tk.Frame(inner, bg=G.get("BG", "#0C0C0E"))
    chips = tk.Frame(top, bg=G.get("BG", "#0C0C0E"))
    chips.pack(fill="x", pady=(0, px(8)))
    stat_vars = dict((k, tk.StringVar(value="")) for k in ("voice", "ref", "scen", "fmt", "lang"))
    for k in ("voice", "ref", "scen", "fmt", "lang"):
        tk.Label(chips, textvariable=stat_vars[k], font=FN.small, fg=TEXT, bg="#1F1F24", padx=px(12), pady=px(5)).pack(side="left", padx=(0, px(8)))
    steps_row = tk.Frame(top, bg=G.get("BG", "#0C0C0E"))
    steps_row.pack(fill="x", pady=(0, px(6)))
    canvas_ = inner.master

    def goto(card):
        try:
            inner.update_idletasks()
            tot = max(1, inner.winfo_height())
            canvas_.yview_moveto(max(0.0, min(1.0, (card.master.winfo_y() - px(6)) / float(tot))))
        except Exception:
            pass
    for card_, name_ in ORDER:
        RBtn(steps_row, name_, (lambda c_=card_: goto(c_)), variant="chip", height=30, pad=10).pack(side="left", padx=(0, px(5)), pady=(0, px(4)))

    def status_tick():
        try:
            a = st.get("ana")
            stat_vars["voice"].set("Озвучка: %s" % (("%.0f с, фраз %d" % (a["duration"], len(st["segs"]))) if a else "нет"))
            r_ = st.get("ref")
            stat_vars["ref"].set("Образец: %s" % (("%d планов" % len(r_["shots"])) if r_ else "нет"))
            if st["cfg"] and SE:
                tt = sum(SE._timing(st["cfg"])[1])
                stat_vars["scen"].set("Сценарий: %d сцен, %.0f с" % (len(st["cfg"]["scenes"]), tt))
            else:
                stat_vars["scen"].set("Сценарий: нет")
            stat_vars["fmt"].set("Формат: %s, %s" % ("16:9" if app.sp_fmt.get().startswith("16") else "9:16", app.sp_q.get()))
            lv = app.sp_lang.get()
            stat_vars["lang"].set("Язык: %s" % ("авто" if lv == AUTO_LANG else lv))
        except Exception:
            pass
        inner.after(1200, status_tick)

    for w_ in [top] + [c_.master for c_, _n in ORDER]:
        w_.pack_forget()
    top.pack(fill="x", pady=(0, px(6)))
    for c_, _n in ORDER:
        c_.master.pack(fill="x", pady=(0, px(16)))
    status_tick()
