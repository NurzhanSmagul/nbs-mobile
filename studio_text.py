# -*- coding: utf-8 -*-
"""NBS PREMIUM v5.1: текст озвучки под нужную длительность, язык (авто или вручную), название, описание, теги и обложки.
ИИ-код не выполняется: Claude отдаёт только текст/JSON. Без ключа Claude работают простые шаблоны (слабее, их надо править)."""
import copy
import json
import math
import os
import re

# слов в минуту при озвучке (с паузами)
WPM = {"ru": 135, "kk": 110, "en": 145, "es": 150, "de": 130, "fr": 150, "pt": 150, "uk": 130, "tr": 125, "it": 150, "pl": 120, "id": 140}
NAMES = {"ru": "Russian", "kk": "Kazakh", "en": "English", "es": "Spanish", "de": "German", "fr": "French", "pt": "Brazilian Portuguese",
         "uk": "Ukrainian", "tr": "Turkish", "it": "Italian", "pl": "Polish", "id": "Indonesian"}
RU_NAMES = {"ru": "Русский", "kk": "Казахский", "en": "Английский (США)", "es": "Испанский", "de": "Немецкий", "fr": "Французский",
            "pt": "Португальский (Бразилия)", "uk": "Украинский", "tr": "Турецкий", "it": "Итальянский", "pl": "Польский", "id": "Индонезийский"}
_STOP = {
    "en": "the and that with this from have what when your you are for not but was they their will about".split(),
    "es": "que los las con una para por del como pero esto este más sus ser son está tiene".split(),
    "de": "und der die das nicht ist ein eine mit auf für sich den dem auch wie wir sie".split(),
    "fr": "les des est une pour dans que qui pas sur avec vous nous mais plus ce sont cette".split(),
    "pt": "que não uma para com por mais como mas dos das está são seu sua você isso nos".split(),
    "it": "che non una per con sono come più ma del della questo questa gli nel anche suo".split(),
    "id": "yang dan untuk dengan tidak ini itu dari pada akan adalah anda kita ke juga".split(),
    "tr": "ve bir bu için ile değil daha çok ama gibi olan var mı ne de da en".split(),
    "pl": "nie się jest na że to jak ale dla przez tego tym czy już jego oraz".split(),
}


def lang_name_ru(code):
    return RU_NAMES.get(code, "Русский")


def code_from_ru(name):
    for c, n in RU_NAMES.items():
        if n == name:
            return c
    return None


def detect_lang(text, default="ru"):
    """язык по буквам и частым словам: казахский, украинский, русский и латиница (en, es, de, fr, pt, it, id, tr, pl)"""
    t = (text or "").lower()
    letters = [c for c in t if c.isalpha()]
    if not letters:
        return default
    cyr = sum(1 for c in letters if "Ѐ" <= c <= "ӿ")
    if cyr >= len(letters) * 0.5:
        kk = sum(t.count(c) for c in "әғқңөұһ")
        uk = sum(t.count(c) for c in "їєґ")
        if kk >= 1 and kk >= uk:
            return "kk"
        if uk >= 1:
            return "uk"
        return "ru"
    if any(c in t for c in "ąęłńśźż"):
        return "pl"
    if any(c in t for c in "ğışİ") or ("ç" in t and "ö" in t):
        return "tr"
    words = re.findall(r"[a-zà-ÿçğıöşü]+", t)
    best, bs = "en", 0
    for code, sw in _STOP.items():
        sc = sum(1 for w in words if w in sw)
        if sc > bs:
            best, bs = code, sc
    en = sum(1 for w in words if w in _STOP["en"])
    if bs <= en:
        return "en"
    return best


def words_for(duration, lang):
    return max(8, int(round(float(duration) * WPM.get(lang, 135) / 60.0)))


def count_words(text):
    return len(re.findall(r"\w+", text or "", re.U))


def minutes_label(sec):
    sec = int(round(sec))
    return ("%d мин %d с" % (sec // 60, sec % 60)) if sec >= 60 else ("%d с" % sec)


# ------------------------------------------------------------------ текст озвучки

_SYS = ("Ты сильный сценарист коротких и длинных видео для YouTube, Shorts и TikTok. Пишешь ТОЛЬКО текст для диктора на языке {lang}. "
        "Правила: крючок в первых двух фразах (вопрос, неожиданный факт или обещание), дальше конкретные факты и примеры без воды, короткие фразы, "
        "которые легко читать вслух, ни одной ремарки, ни одного заголовка, без markdown, цифры и сокращения пиши так, как их произносят. "
        "Каждый абзац отделяй пустой строкой: один абзац равен одной сцене (одной-двум фразам диктора). В конце короткий призыв (вопрос зрителю или подписка). "
        "Не выдумывай ложные факты: если не уверен, говори осторожнее. Объём: примерно {words} слов (допустимо от {lo} до {hi}).")


def _clean(t):
    t = re.sub(r"```.*?```", "", t or "", flags=re.S)
    t = re.sub(r"^\s*[#*>\-]+\s*", "", t, flags=re.M)
    t = t.replace("**", "").strip()
    return re.sub(r"\n{3,}", "\n\n", t)


def _rhythm_hint(ref):
    if not ref:
        return ""
    ph = ref.get("phrases") or []
    if len(ph) >= 4:
        avg = sum(b - a for a, b in ph) / float(len(ph))
        return ("Ритм образца: фразы по %.1f с, паузы между ними короткие, подача динамичная. Пиши так же: короткие энергичные фразы одного ритма. " % avg)
    if ref.get("avg_shot"):
        return "Образец динамичный: смена плана каждые %.1f с, так что пиши короткие энергичные фразы. " % ref["avg_shot"]
    return ""


def write_voice_text(topic, duration, lang, claude=None, ref=None, hint="", log=print):
    """-> (текст, отчёт). claude(system, user) -> str. Для длинных роликов (больше 3 минут) сначала план, потом части."""
    words = words_for(duration, lang)
    lo, hi = int(words * 0.85), int(words * 1.15)
    langn = NAMES.get(lang, "Russian")
    rep = ["Язык: %s, длительность %s, цель около %d слов (%d слов/мин)" % (lang_name_ru(lang), minutes_label(duration), words, WPM.get(lang, 135))]
    if claude is None:
        txt = _offline_text(topic, words, lang)
        rep.append("Ключа Claude нет: текст собран по простому шаблону. Его нужно отредактировать вручную или добавить ключ для качественного сценария.")
        return txt, rep
    base_user = "Тема: %s\n%s%s" % (topic, _rhythm_hint(ref), ("Исходные заметки/материал от автора, опирайся на них:\n" + hint + "\n") if hint.strip() else "")
    if duration <= 180:
        out = _clean(claude(_SYS.format(lang=langn, words=words, lo=lo, hi=hi), base_user + "Напиши полный текст озвучки."))
        n = count_words(out)
        for _try in range(2):
            if lo * 0.88 <= n <= hi * 1.12:
                break
            log("Объём %d слов, нужно %d: уточняю." % (n, words))
            fix = ("Текст получился слишком %s: сейчас %d слов, нужно примерно %d (от %d до %d). Перепиши целиком, сохрани лучшее, "
                   "%s. Верни только текст.") % ("короткий" if n < lo else "длинный", n, words, lo, hi, "добавь факты и примеры" if n < lo else "убери воду")
            out = _clean(claude(_SYS.format(lang=langn, words=words, lo=lo, hi=hi), base_user + "Вот твой черновик:\n" + out + "\n\n" + fix))
            n = count_words(out)
        rep.append("Готово: %d слов (≈ %s)." % (n, minutes_label(n * 60.0 / WPM.get(lang, 135))))
        return out, rep
    # длинный ролик: план из частей, каждая часть отдельным запросом (так текст не обрывается и не повторяется)
    parts = max(3, int(round(duration / 75.0)))
    plan_raw = claude("Ты редактор. Верни ТОЛЬКО JSON-массив из %d объектов {\"title\":\"...\",\"points\":[\"...\",\"...\",\"...\"]}: "
                      "логичный план ролика на языке %s без повторов, от крючка к развязке." % (parts, langn), base_user + "Составь план из %d частей." % parts)
    plan = _parse_plan(plan_raw, parts)
    each = max(60, words // len(plan))
    chunks, prev = [], ""
    for i, sec in enumerate(plan):
        log("Часть %d из %d: %s" % (i + 1, len(plan), sec["title"]))
        role = "ЭТО НАЧАЛО: начни с сильного крючка. " if i == 0 else ("ЭТО КОНЕЦ: подведи итог и закончи призывом. " if i == len(plan) - 1 else "Это середина: не здоровайся и не подводи итог. ")
        user = (base_user + "Часть %d из %d: «%s». Ключевые мысли: %s.\n%sПредыдущая часть заканчивалась так: «%s». Продолжи плавно, не повторяйся.\nОбъём этой части около %d слов. Верни только текст части."
                % (i + 1, len(plan), sec["title"], "; ".join(sec["points"]), role, prev[-220:], each))
        t = _clean(claude(_SYS.format(lang=langn, words=each, lo=int(each * .85), hi=int(each * 1.15)), user))
        chunks.append(t)
        prev = t
    out = "\n\n".join(chunks)
    n = count_words(out)
    rep.append("Готово: %d частей, %d слов (≈ %s)." % (len(plan), n, minutes_label(n * 60.0 / WPM.get(lang, 135))))
    return out, rep


def _parse_plan(raw, parts):
    try:
        m = re.search(r"\[.*\]", raw or "", re.S)
        arr = json.loads(m.group(0))
        out = [{"title": str(a.get("title", "Часть")), "points": [str(p) for p in (a.get("points") or [])][:5] or ["главная мысль"]} for a in arr if isinstance(a, dict)]
        if len(out) >= 2:
            return out
    except Exception:
        pass
    return [{"title": "Часть %d" % (i + 1), "points": ["главная мысль части %d" % (i + 1)]} for i in range(parts)]


_OFF = {
    "ru": ("Знаешь, что случится, если {t}? Сейчас расскажу.", "Многие даже не подозревают, что за этим стоит.", "Вот главное, что нужно знать.",
           "Сначала посмотри на факты.", "Дальше становится интереснее.", "И вот что с этим делать.", "Попробуй сегодня, и результат тебя удивит.",
           "А как у тебя? Напиши в комментариях.", "Подпишись, чтобы не пропустить следующее видео."),
    "en": ("Do you know what happens when {t}? Let me show you.", "Most people have no idea what is behind it.", "Here is the main thing you need to know.",
           "First, look at the facts.", "Then it gets even more interesting.", "And here is what to do about it.", "Try it today and the result will surprise you.",
           "What about you? Tell me in the comments.", "Subscribe so you do not miss the next video."),
    "kk": ("Біледі ме, егер {t} болса не болады? Қазір айтып беремін.", "Көпшілік мұның артында не тұрғанын білмейді.", "Міне, білуге тиіс басты нәрсе.",
           "Алдымен деректерге қарайық.", "Одан әрі қызықты болады.", "Ал енді не істеу керек.", "Бүгін байқап көр, нәтиже таңғалдырады.",
           "Ал сенде қалай? Пікірге жаз.", "Келесі бейнені жібермеу үшін жазыл."),
}


def _offline_text(topic, words, lang):
    pool = _OFF.get(lang) or _OFF["en"]
    t = (topic or "").strip().rstrip("?.!") or "..."
    sents = [pool[0].format(t=t)] + list(pool[1:])
    out, n, i = [], 0, 0
    while n < words and i < 60:
        s = sents[min(i, len(sents) - 1)] if i < len(sents) - 2 else sents[3 + (i % 4)]
        out.append(s)
        n += count_words(s)
        i += 1
    out.append(pool[-2])
    out.append(pool[-1])
    return "\n\n".join(out)


# ------------------------------------------------------------------ название, описание, теги

def make_meta(topic, text, lang, claude=None, kind="youtube"):
    """-> {"title","description","tags":[...],"hashtags":[...],"note"}"""
    langn = NAMES.get(lang, "Russian")
    if claude:
        sysm = ("Ты опытный YouTube-продюсер. Верни ТОЛЬКО JSON без пояснений: "
                "{\"title\":\"до 70 символов, крючок, без кликбейтной лжи\",\"description\":\"3 абзаца: суть и польза, о чём видео по пунктам, призыв подписаться; в конце 3-5 хэштегов\","
                "\"tags\":[\"до 15 коротких тегов\"],\"hashtags\":[\"3-5 хэштегов с #\"]}. Всё на языке %s." % langn)
        usr = "Тема: %s\n\nТекст озвучки:\n%s" % (topic, (text or "")[:6000])
        try:
            raw = claude(sysm, usr)
            m = re.search(r"\{.*\}", raw, re.S)
            d = json.loads(m.group(0))
            tags = [str(x).strip().lstrip("#") for x in (d.get("tags") or []) if str(x).strip()][:15]
            return {"title": str(d.get("title", topic))[:100], "description": str(d.get("description", "")).strip(), "tags": tags,
                    "hashtags": [("#" + str(h).lstrip("#")) for h in (d.get("hashtags") or [])][:5], "note": "Claude"}
        except Exception as ex:
            note = "Claude не вернул разбираемый ответ (%s): взят простой шаблон." % str(ex)[:60]
    else:
        note = "Ключа Claude нет: простой шаблон, отредактируйте вручную."
    return _offline_meta(topic, text, lang, note)


def _offline_meta(topic, text, lang, note):
    topic = (topic or "").strip() or "Новое видео"
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]
    title = topic[:70]
    desc = " ".join(sents[:3])[:400]
    cta = {"ru": "Подпишись, чтобы не пропустить новые видео.", "kk": "Жаңа бейнелерді жібермеу үшін жазыл.", "en": "Subscribe so you do not miss new videos."}.get(lang, "Subscribe.")
    words = [w.lower() for w in re.findall(r"\w{5,}", (topic + " " + (text or "")), re.U)]
    cnt = {}
    for w in words:
        cnt[w] = cnt.get(w, 0) + 1
    tags = [w for w, _n in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))][:12]
    hashtags = ["#" + t for t in tags[:4]]
    return {"title": title, "description": (desc + "\n\n" + cta + "\n\n" + " ".join(hashtags)).strip(), "tags": tags, "hashtags": hashtags, "note": note}


def meta_text(m):
    return "НАЗВАНИЕ\n%s\n\nОПИСАНИЕ\n%s\n\nТЕГИ\n%s" % (m["title"], m["description"], ", ".join(m["tags"]))


# ------------------------------------------------------------------ обложки

def _font(size, text=""):
    from PIL import ImageFont
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("Inter-Black.otf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        p = os.path.join(here, "fonts", name)
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap(draw, text, font, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit_text(draw, text, box, max_lines=3, start=220):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    for size in range(start, 24, -6):
        f = _font(size)
        lines = _wrap(draw, text, f, w)
        lh = int(size * 1.08)
        if len(lines) <= max_lines and lh * len(lines) <= h and all(draw.textlength(l, font=f) <= w for l in lines):
            return f, lines, lh
    f = _font(28)
    return f, _wrap(draw, text, f, w)[:max_lines], 30


def _draw_text(img, text, box, fill, stroke, align="left", max_lines=3, start=220, accent=None, shadow=True):
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    f, lines, lh = _fit_text(d, text, box, max_lines, start)
    x0, y0, x1, y1 = box
    total = lh * len(lines)
    y = y0 + (y1 - y0 - total) // 2
    sw = max(3, int(f.size * 0.07))
    for i, l in enumerate(lines):
        tw = d.textlength(l, font=f)
        x = x0 if align == "left" else (x0 + (x1 - x0 - tw) / 2.0)
        col = accent if (accent and i == len(lines) - 1 and len(lines) > 1) else fill
        if shadow:
            d.text((x + sw, y + sw), l, font=f, fill=(0, 0, 0), stroke_width=sw, stroke_fill=(0, 0, 0))
        d.text((x, y), l, font=f, fill=col, stroke_width=sw, stroke_fill=stroke)
        y += lh
    return img


def palette_of(path):
    """акцентный цвет и яркость примера: самый насыщенный заметный цвет картинки"""
    from PIL import Image
    im = Image.open(path).convert("RGB").resize((48, 48))
    px_ = list(im.getdata())
    best, bs = (255, 200, 40), -1
    for r, g, b in px_:
        mx, mn = max(r, g, b), min(r, g, b)
        s = (mx - mn) * (mx / 255.0)
        if s > bs:
            best, bs = (r, g, b), s
    return best


def _cover_fit(im, W, H, zoom=1.0, cx=.5, cy=.5):
    from PIL import Image
    k = max(W / float(im.width), H / float(im.height)) * zoom
    nw, nh = int(im.width * k), int(im.height * k)
    im = im.resize((nw, nh), Image.LANCZOS)
    x = int(max(0, min(nw - W, cx * nw - W / 2.0)))
    y = int(max(0, min(nh - H, cy * nh - H / 2.0)))
    return im.crop((x, y, x + W, y + H))


def _boost(im, sat=1.35, con=1.12):
    from PIL import ImageEnhance
    im = ImageEnhance.Color(im).enhance(sat)
    return ImageEnhance.Contrast(im).enhance(con)


def _grad_band(W, H, y0, y1, a0, a1, color=(0, 0, 0)):
    from PIL import Image
    import numpy as np
    arr = np.zeros((H, W, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = color
    for y in range(max(0, y0), min(H, y1)):
        t = (y - y0) / float(max(1, y1 - y0))
        arr[y, :, 3] = int(a0 + (a1 - a0) * t)
    arr[min(H, y1):, :, 3] = a1
    return Image.fromarray(arr, "RGBA")


def _variant(src, title, kind, W, H, accent, light=False):
    from PIL import Image, ImageDraw
    img = _boost(_cover_fit(src, W, H, 1.0 if kind != "close" else 1.35, .5, .45)).convert("RGBA")
    ac = accent
    if kind == "bottom":
        img = Image.alpha_composite(img, _grad_band(W, H, int(H * .45), H, 0, 215))
        _draw_text(img, title.upper(), (int(W * .05), int(H * .56), int(W * .95), int(H * .95)), (255, 255, 255), (0, 0, 0), "left", 3, 200, accent=ac)
    elif kind == "top":
        img = Image.alpha_composite(img, _grad_band(W, H, 0, int(H * .5), 200, 0))
        _draw_text(img, title.upper(), (int(W * .05), int(H * .04), int(W * .95), int(H * .46)), (255, 235, 70), (20, 20, 20), "center", 2, 210)
    elif kind == "left":
        band = Image.new("RGBA", (int(W * .56), H), ac + (235,))
        img.alpha_composite(band, (0, 0))
        ImageDraw.Draw(img).rectangle((int(W * .56) - 10, 0, int(W * .56), H), fill=(255, 255, 255, 255))
        lum = 0.299 * ac[0] + 0.587 * ac[1] + 0.114 * ac[2]
        tc = (20, 20, 24) if lum > 150 else (255, 255, 255)
        _draw_text(img, title.upper(), (int(W * .04), int(H * .08), int(W * .53), int(H * .92)), tc, (0, 0, 0) if tc[0] > 128 else (255, 255, 255), "left", 4, 190, shadow=False)
    else:  # close: крупный план + плашка внизу
        img = Image.alpha_composite(img, _grad_band(W, H, int(H * .62), H, 0, 235, (10, 10, 20)))
        d = ImageDraw.Draw(img)
        d.rectangle((0, int(H * .62), int(W * .018), H), fill=ac + (255,))
        _draw_text(img, title, (int(W * .045), int(H * .66), int(W * .96), int(H * .97)), (255, 255, 255), (0, 0, 0), "left", 2, 170, accent=ac, shadow=False)
    return img.convert("RGB")


def _scene_score(im):
    import numpy as np
    a = np.asarray(im.convert("L"), np.float32)
    return float(a.std()) + 0.3 * float(np.abs(np.diff(a, axis=1)).mean())


def cover_variants(cfg, title, out_dir, size=(1280, 720), n=4, example=None, log=print):
    """Рисует варианты обложки по сценам ролика: выбирает самые выразительные кадры, добавляет крупное название.
    example: путь к вашему примеру обложки: его цвета берутся как акцент, а сама картинка идёт отдельным вариантом.
    -> [пути png]"""
    import cartoon2d as C
    import studio_edit as SE
    from PIL import Image
    os.makedirs(out_dir, exist_ok=True)
    W, H = size
    cfg = SE.set_format(cfg, W, H)
    cfg, _ = C.validate(cfg)
    cfg["size"] = [W, H]
    cfg, _ = C.validate(cfg)
    starts, durs = C.scene_timing(cfg)
    cands = []
    for i in range(len(cfg["scenes"])):
        for k in (0.35, 0.7):
            t = durs[i] * k
            try:
                im = C.render_frame(cfg, i, t, durs[i]).convert("RGB")
            except Exception as ex:
                log("кадр %d не нарисован: %s" % (i + 1, ex))
                continue
            cands.append((_scene_score(im), i, im))
    cands.sort(key=lambda x: -x[0])
    chosen, used = [], set()
    for sc, i, im in cands:
        if i in used:
            continue
        used.add(i)
        chosen.append(im)
        if len(chosen) >= n:
            break
    if not chosen:
        raise RuntimeError("Не удалось нарисовать кадры для обложки.")
    accent = (255, 200, 40)
    if example and os.path.isfile(example):
        try:
            accent = palette_of(example)
        except Exception:
            pass
    accents = [accent, (255, 80, 60), (60, 190, 255), (255, 200, 40)]
    kinds = ["bottom", "left", "top", "close"]
    out = []
    for j in range(max(n, 1)):
        src = chosen[j % len(chosen)]
        p = os.path.join(out_dir, "cover_%d.png" % (j + 1))
        _variant(src, title, kinds[j % 4], W, H, accents[j % 4]).save(p)
        out.append(p)
    if example and os.path.isfile(example):
        ex = Image.open(example).convert("RGB")
        p = os.path.join(out_dir, "cover_example.png")
        _variant(ex, title, "bottom", W, H, accent).save(p)
        out.append(p)
    return out
