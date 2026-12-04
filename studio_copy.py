# -*- coding: utf-8 -*-
"""NBS PREMIUM v5.2: «Копия по образцу». Несколько агентов разбирают ваше видео-образец и собирают сценарий нового ролика:
  Разведчик  - смотрит кадр каждого плана (нужен ключ Claude или Google) и описывает, что происходит, кто и где;
  Стенографист - расшифровывает речь образца с таймкодами (Whisper через ключ OpenAI или Gemini через ключ Google);
  Пересказчик - переписывает речь СВОИМИ словами с тем же смыслом и порядком мыслей (не дословно) под длину каждой фразы;
  Стилист    - снимает цвет и контраст каждого плана и подбирает фоны, настроение, камеру и стиль (мультфильм или инфографика);
  Сборщик    - ставит сцены ровно по планам образца: длительность образца копируется полностью;
  Режиссёры и Контролёр - рисуют и проверяют сцены (общий конвейер «Студии»).
Картинки, голос и музыка образца НЕ берутся: ролик рисуется встроенным движком, поэтому рисовка остаётся рисовкой программы,
а цвет и контраст приближаются к образцу. Без ключей копируются длительность, резки, движение и цвета."""
import base64
import copy
import json
import os
import re
import subprocess
import tempfile
import threading

import numpy as np

try:
    import ref_video as RV
except Exception:
    RV = None


def _flags():
    return 0x08000000 if os.name == "nt" else 0


def _run(cmd, timeout=900):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, creationflags=_flags())


def _json_find(raw, kind="[{"):
    """достаёт первый JSON-массив или объект из ответа модели"""
    raw = raw or ""
    for open_c, close_c in (("[", "]"), ("{", "}")):
        if open_c not in kind:
            continue
        i = raw.find(open_c)
        j = raw.rfind(close_c)
        if i >= 0 and j > i:
            try:
                return json.loads(raw[i:j + 1])
            except Exception:
                try:
                    return json.loads(re.sub(r",\s*([\]}])", r"\1", raw[i:j + 1]))
                except Exception:
                    pass
    return None


# ------------------------------------------------------------------ доступ к моделям

def _img_b64(p, maxside=1280):
    """любая картинка (png/jpg/webp) -> base64 настоящего JPEG, не больше maxside: API отклоняет файл, если тип не совпадает с содержимым"""
    import io
    from PIL import Image
    im = Image.open(p)
    im.load()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        im = bg
    else:
        im = im.convert("RGB")
    if max(im.size) > maxside:
        k = maxside / float(max(im.size))
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return base64.b64encode(b.getvalue()).decode()


class LLM:
    """Claude (приоритет) или Gemini: текст и картинки. Параметры берутся из globals() приложения (G)."""

    def __init__(self, G, akey="", gkey="", okey="", gemini_model="gemini-2.5-flash"):
        self.G, self.akey, self.gkey, self.okey, self.gm = G or {}, (akey or "").strip(), (gkey or "").strip(), (okey or "").strip(), gemini_model

    @property
    def kind(self):
        return "claude" if self.akey else ("gemini" if self.gkey else ("openai" if self.okey else ""))

    def ask(self, system, user, images=None, max_tokens=4000, what="образец"):
        images = images or []
        if self.akey:
            import anthropic
            client = anthropic.Anthropic(api_key=self.akey)
            content = []
            for p in images:
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _img_b64(p)}})
            content.append({"type": "text", "text": user})
            msg = client.messages.create(model=self.G.get("CLAUDE_MODEL", "claude-sonnet-5-5"), max_tokens=max_tokens, system=system,
                                         messages=[{"role": "user", "content": content}])
            try:
                u = msg.usage
                self.G["spend"](u.input_tokens * self.G["CLAUDE_IN_PER_TOKEN"] + u.output_tokens * self.G["CLAUDE_OUT_PER_TOKEN"], what)
            except Exception:
                pass
            return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
        if self.gkey:
            parts = [{"inline_data": {"mime_type": "image/jpeg", "data": _img_b64(p)}} for p in images]
            parts.append({"text": user})
            body = {"system_instruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"maxOutputTokens": max_tokens}}
            return self._gemini(body)
        if self.okey:
            from openai import OpenAI
            content = [{"type": "text", "text": user}]
            for p in images:
                content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _img_b64(p)}})
            r = OpenAI(api_key=self.okey).chat.completions.create(
                model="gpt-4o", max_tokens=max_tokens, messages=[{"role": "system", "content": system}, {"role": "user", "content": content}])
            try:
                u = r.usage
                self.G["spend"](u.prompt_tokens * 2.5 / 1e6 + u.completion_tokens * 10 / 1e6, what)
            except Exception:
                pass
            return (r.choices[0].message.content or "").strip()
        raise RuntimeError("Нужен ключ Claude, OpenAI или Google (Gemini).")

    def _gemini(self, body):
        st, raw = self.G["_gemini_http"]("%s/models/%s:generateContent" % (self.G["GEMINI_API"], self.gm), self.gkey, body, 240)
        if st != 200:
            raise RuntimeError("Google (Gemini): %s" % self.G["_gemini_err"](raw))
        j = json.loads(raw.decode("utf-8", "replace"))
        txt = []
        for c in j.get("candidates", []):
            for p in (c.get("content") or {}).get("parts", []):
                if "text" in p:
                    txt.append(p["text"])
        return "".join(txt).strip()


# ------------------------------------------------------------------ Разведчик: кадры и описание

def extract_keyframes(video, ref, out_dir, ffmpeg="ffmpeg", width=512):
    """по кадру из середины каждого плана -> список путей jpg"""
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for i, sh in enumerate(ref["shots"]):
        p = os.path.join(out_dir, "shot_%03d.jpg" % (i + 1))
        t = (sh["a"] + sh["b"]) / 2.0
        _run([ffmpeg, "-v", "error", "-y", "-ss", "%.3f" % t, "-i", video, "-frames:v", "1", "-vf", "scale=%d:-2" % width, "-q:v", "3", p], 120)
        out.append(p if os.path.isfile(p) else None)
    return out


_SYS_SCOUT = ("Ты видео-аналитик. Тебе дают кадры подряд из одного видео (по одному на каждый план). Для КАЖДОГО кадра верни объект JSON и верни только JSON-массив: "
              "{\"i\":номер кадра,\"what\":\"что происходит, одной фразой\",\"who\":\"кто в кадре: возраст, одежда, эмоция (или пусто)\",\"where\":\"место действия\","
              "\"objects\":\"важные предметы через запятую\",\"camera\":\"план: общий, средний или крупный; движение камеры\",\"mood\":\"настроение\",\"text_on_screen\":\"надпись в кадре или пусто\"}. "
              "Пиши по-русски, коротко, без выдумок: описывай только то, что видно.")


def describe_shots(llm, ref, frames, log=print, batch=6, workers=3):
    """Разведчик: описывает планы партиями по 6 кадров (партии идут параллельно), потом определяет тему и стиль. -> {"shots":[...], "topic","genre","art_style"}"""
    idx = [i for i, p in enumerate(frames) if p]
    batches = [idx[k:k + batch] for k in range(0, len(idx), batch)]
    res = {}
    lock = threading.Lock()

    def work(b):
        ids = ", ".join(str(i + 1) for i in b)
        user = "Кадры по порядку, их номера: %s. Время каждого плана (с): %s. Верни JSON-массив из %d объектов." % (
            ids, "; ".join("%d: %.1f-%.1f" % (i + 1, ref["shots"][i]["a"], ref["shots"][i]["b"]) for i in b), len(b))
        raw = llm.ask(_SYS_SCOUT, user, [frames[i] for i in b], 3000, "образец: кадры")
        arr = _json_find(raw, "[") or []
        with lock:
            for k, o in enumerate(arr):
                if isinstance(o, dict):
                    j = int(o.get("i", b[k] + 1) or (b[k] + 1)) - 1
                    res[j if 0 <= j < len(ref["shots"]) else b[min(k, len(b) - 1)]] = o

    ths = []
    sem = threading.Semaphore(workers)

    def guarded(b):
        with sem:
            try:
                work(b)
            except Exception as ex:
                log("Разведчик: партия кадров %s не разобрана: %s" % (b[:1], str(ex)[:80]))
    for b in batches:
        t = threading.Thread(target=guarded, args=(b,), daemon=True)
        t.start()
        ths.append(t)
    for t in ths:
        t.join()
    shots = [res.get(i, {}) for i in range(len(ref["shots"]))]
    info = {"shots": shots, "topic": "", "genre": "", "art_style": "", "onscreen": ""}
    have = [(i, o) for i, o in enumerate(shots) if o.get("what")]
    if have:
        summ = "\n".join("%d. %s | %s | %s" % (i + 1, o.get("what", ""), o.get("where", ""), o.get("text_on_screen", "")) for i, o in have[:80])
        try:
            raw = llm.ask("Ты видео-аналитик. По описаниям кадров определи и верни только JSON-объект: "
                          "{\"topic\":\"о чём ролик, одна ёмкая фраза\",\"genre\":\"жанр: история, факты, обучение, юмор...\","
                          "\"art_style\":\"как сделано: 2D-мультфильм, 3D, живые люди, инфографика, скринкаст, слайды...\"}", summ, None, 600, "образец: тема")
            o = _json_find(raw, "{") or {}
            info["topic"], info["genre"], info["art_style"] = str(o.get("topic", "")), str(o.get("genre", "")), str(o.get("art_style", ""))
        except Exception as ex:
            log("Разведчик: тему определить не удалось: %s" % str(ex)[:80])
    return info


# ------------------------------------------------------------------ Стенографист

def extract_audio(video, out_path, ffmpeg="ffmpeg"):
    r = _run([ffmpeg, "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", out_path], 600)
    return os.path.isfile(out_path) and os.path.getsize(out_path) > 2000


def transcribe(video, llm, ffmpeg="ffmpeg", log=print):
    """-> {"segments":[{"a","b","text"}],"text"} или None, если речи нет/нет ключа. OpenAI Whisper (ключ OpenAI) либо Gemini (ключ Google)."""
    if not (llm.okey or llm.gkey):
        return None
    tmp = os.path.join(tempfile.gettempdir(), "nbs_ref_speech.mp3")
    if not extract_audio(video, tmp, ffmpeg):
        log("Стенографист: в образце нет звука.")
        return None
    try:
        if llm.okey:
            from openai import OpenAI
            client = OpenAI(api_key=llm.okey)
            with open(tmp, "rb") as f:
                r = client.audio.transcriptions.create(model="whisper-1", file=f, response_format="verbose_json", timestamp_granularities=["segment"])
            segs = []
            for s in (getattr(r, "segments", None) or []):
                g = (lambda k: s.get(k) if isinstance(s, dict) else getattr(s, k, None))
                segs.append({"a": float(g("start")), "b": float(g("end")), "text": str(g("text") or "").strip()})
        else:
            raw64 = base64.b64encode(open(tmp, "rb").read()).decode()
            body = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "audio/mp3", "data": raw64}},
                                                           {"text": "Расшифруй речь дословно. Верни только JSON-массив объектов {\"a\":начало в секундах,\"b\":конец в секундах,\"text\":\"фраза\"}, "
                                                                    "фразы по 3-12 секунд, на языке оригинала. Если речи нет, верни []."}]}],
                    "generationConfig": {"maxOutputTokens": 8000}}
            txt = llm._gemini(body)
            arr = _json_find(txt, "[") or []
            segs = [{"a": float(o["a"]), "b": float(o["b"]), "text": str(o["text"]).strip()} for o in arr if isinstance(o, dict) and o.get("text")]
        segs = [s for s in segs if s["text"]]
        if not segs:
            return None
        return {"segments": segs, "text": " ".join(s["text"] for s in segs)}
    except Exception as ex:
        log("Стенографист: речь не расшифрована: %s" % str(ex)[:120])
        return None
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


# ------------------------------------------------------------------ Пересказчик

def paraphrase(llm, segments, topic, lang_name, log=print):
    """Переписывает каждую реплику своими словами (тот же смысл и факты, другие слова), длина реплики сохраняется. -> список строк той же длины или None"""
    n = len(segments)
    items = [{"i": i + 1, "seconds": round(s["b"] - s["a"], 1), "words": max(2, len(re.findall(r"\w+", s["text"], re.U))), "text": s["text"]} for i, s in enumerate(segments)]
    sysm = ("Ты сценарист. Тебе дают реплики диктора ролика. Перепиши КАЖДУЮ реплику СВОИМИ словами: тот же смысл, факты, цифры и порядок мыслей, но другие слова и обороты, "
            "ничего не копируй дословно. Крючок в начале и призыв в конце сохрани по смыслу. Язык: %s. Длина каждой реплики близка к числу слов в поле words. "
            "Верни только JSON-массив из %d строк в том же порядке." % (lang_name, n))
    user = "Тема: %s\n%s" % (topic or "", json.dumps(items, ensure_ascii=False))
    for _try in range(2):
        try:
            arr = _json_find(llm.ask(sysm, user, None, 6000, "образец: пересказ"), "[")
            if isinstance(arr, list) and len(arr) == n and all(isinstance(x, str) for x in arr):
                return [x.strip() for x in arr]
            log("Пересказчик: вернул %s реплик вместо %d, повторяю." % (len(arr) if isinstance(arr, list) else "?", n))
        except Exception as ex:
            log("Пересказчик: %s" % str(ex)[:100])
    return None


def write_from_descriptions(llm, shots_desc, spans, topic, lang_name, wpm=135, log=print):
    """нет речи в образце: текст для каждой сцены пишется по описанию кадра и длительности"""
    items = [{"i": i + 1, "seconds": round(b - a, 1), "words": max(0, int((b - a) * wpm / 60.0 * 0.9)), "frame": (shots_desc[i] or {}).get("what", "")} for i, (a, b) in enumerate(spans)]
    sysm = ("Ты сценарист. По описаниям кадров напиши слова диктора для каждой сцены, на языке %s, живо и по делу, короткими фразами; крючок в первой сцене, призыв в последней. "
            "Для очень коротких сцен (words меньше 3) верни пустую строку. Верни только JSON-массив из %d строк." % (lang_name, len(items)))
    try:
        arr = _json_find(llm.ask(sysm, "Тема: %s\n%s" % (topic, json.dumps(items, ensure_ascii=False)), None, 6000, "образец: текст"), "[")
        if isinstance(arr, list) and len(arr) == len(items):
            return [str(x).strip() for x in arr]
    except Exception as ex:
        log("Сценарист по кадрам: %s" % str(ex)[:100])
    return None


def texts_for_spans(segments, new_texts, spans):
    """реплики (в порядке сегментов) раскладываются по сценам по времени: сцена получает фразы, середина которых попала в неё"""
    out = [[] for _ in spans]
    for seg, txt in zip(segments, new_texts):
        mid = (seg["a"] + seg["b"]) / 2.0
        for i, (a, b) in enumerate(spans):
            if a <= mid < b or (i == len(spans) - 1 and mid >= a):
                out[i].append(txt)
                break
    return [" ".join(x).strip() for x in out]


# ------------------------------------------------------------------ Стилист

def shot_color_stats(frames, ref):
    """по каждому плану: среднее и разброс Y, Cb, Cr (цвет и контраст образца)"""
    from PIL import Image
    stats = []
    for i, p in enumerate(frames):
        if not p:
            stats.append(None)
            continue
        a = np.asarray(Image.open(p).convert("YCbCr").resize((96, 170)), np.float32)
        stats.append({"y": [float(a[..., 0].mean()), float(a[..., 0].std())], "cb": [float(a[..., 1].mean()), float(a[..., 1].std())],
                      "cr": [float(a[..., 2].mean()), float(a[..., 2].std())]})
    return stats


def pick_style(info, ref):
    """мультфильм или инфографика по описанию стиля образца"""
    t = ((info or {}).get("art_style", "") + " " + (info or {}).get("genre", "")).lower()
    if any(w in t for w in ("стик", "stick", "палочк", "hand-drawn", "hand drawn", "рисованн", "whiteboard", "doodle")):
        return "stick"
    if any(w in t for w in ("инфограф", "скринкаст", "слайд", "график", "схем", "диаграмм", "презентац", "infograph")):
        return "infographic"
    return "cartoon"


# ------------------------------------------------------------------ Сборщик

def build_cfg(ref, spans, texts, topic, style, desc, stats, size, strength=0.7, title=""):
    """cfg ровно по планам образца (длительность копируется полностью), с цветом и описаниями кадров как пожеланиями режиссёрам"""
    import cartoon2d as C
    import studio_edit as SE
    cfg = C.plan_offline(topic or "Ролик", "", [list(x) for x in spans], "cartoon" if style == "stick" else style)
    sc = cfg.get("scenes", [])
    # план мог дать другое число сцен: приводим к числу планов
    while len(sc) < len(spans):
        sc.append(copy.deepcopy(sc[-1]) if sc else {"dur": 3, "bg": "street_cobble_day"})
    del sc[len(spans):]
    cfg["scenes"] = sc
    cfg["title"] = title or topic or cfg.get("title", "Ролик")
    cfg["style"] = style
    cfg["size"] = list(size)
    shots = ref["shots"]
    notes = []
    for i, s in enumerate(sc):
        a, b = spans[i]
        s["dur"] = round(b - a, 3)
        for k in ("voice_a", "voice_b", "fixed"):
            s.pop(k, None)
        s["text"] = texts[i] if i < len(texts) else ""
        d = desc[i] if i < len(desc) and desc[i] else {}
        if d:
            frame = "; ".join(x for x in (d.get("what"), ("в кадре: %s" % d["who"]) if d.get("who") else "", ("место: %s" % d["where"]) if d.get("where") else "",
                                           ("предметы: %s" % d["objects"]) if d.get("objects") else "") if x)
            notes.append((i, frame, str(d.get("camera") or ""), str(d.get("where") or "")))
        # план образца, который покрывает середину сцены
        mid = (a + b) / 2.0
        sh = next((x for x in shots if x["a"] <= mid < x["b"]), shots[-1])
        s["grade"] = RV.grade_for(sh)
        if stats and i < len(stats) and stats[i]:
            cm = dict(stats[i])
            cm["amt"] = float(strength)
            s["color_match"] = cm
            s["grade_amount"] = 0.45
        s["transition"] = "cut"
        s["_energy"] = sh.get("energy", "mid")
    if style == "stick":
        # стикмен-хроника: сцены собираются по тексту и описаниям кадров, цвет задаёт сам стиль
        import stick_world as SWm
        for i, fr, cam, wh in notes:
            if i < len(cfg["scenes"]):
                cfg["scenes"][i]["note_frame"] = fr
        cfg = SWm.stickify(cfg, topic or "")
        cfg["size"] = list(size)
        cfg, _iss = C.validate(cfg)
        return cfg
    cfg, _iss = C.validate(cfg)
    for i, fr, cam, wh in notes:
        if i < len(cfg["scenes"]):
            cfg["scenes"][i]["note_where"] = wh
            cfg["scenes"][i]["note_frame"] = fr
            if cam:
                cfg["scenes"][i]["note_camera"] = cam
    # камера по движению образца и фоны по описанию места (фон сбрасывается, чтобы выбор шёл по кадрам образца)
    for s in cfg["scenes"]:
        if not str(s.get("bg", "")).startswith("file:"):
            s["bg"] = "infographic_navy" if style == "infographic" else "street_cobble_day"
            s.pop("bg_opt", None)
    cfg, _m = SE.suggest_backgrounds(cfg, style, None)
    for i, s in enumerate(cfg["scenes"]):
        en = spans and shots and next((x for x in shots if x["a"] <= (spans[i][0] + spans[i][1]) / 2.0 < x["b"]), shots[-1]).get("energy", "mid")
        SE.apply_preset(cfg, i, "Тряска" if en == "high" else ("Резкий наезд (удар)" if en == "mid" and i % 3 == 0 else ("Медленный наезд" if i % 2 == 0 else "Отъезд")))
    cfg, bn = SE.bg_from_ref(cfg, ref)
    return cfg


# ------------------------------------------------------------------ весь конвейер

def run_copy(video, ref, llm, opts, out_dir, ffmpeg="ffmpeg", progress=None, log=print):
    """Запускает агентов по очереди. opts: copy_text (пересказать речь), copy_style (цвет как у образца), strength 0..1, lang_name (None = язык речи образца).
    progress(role, fraction, message). -> dict(topic, text, spans, texts, cfg, style, info, transcript, report[])"""
    P = progress or (lambda *a: None)
    rep = []
    spans = [[s["a"], s["b"]] for s in ref["shots"]]
    spans[-1][1] = round(ref["dur"], 3)
    # 1. Разведчик
    info = {"shots": [{} for _ in spans], "topic": "", "genre": "", "art_style": ""}
    frames = []
    P("scout", 0.05, "достаю кадры")
    try:
        frames = extract_keyframes(video, ref, os.path.join(out_dir, "frames"), ffmpeg)
    except Exception as ex:
        rep.append("Кадры образца не извлеклись: %s" % str(ex)[:80])
    if llm.kind and any(frames):
        P("scout", 0.15, "описываю кадры (%s)" % {"claude": "Claude", "gemini": "Gemini", "openai": "OpenAI"}[llm.kind])
        info = describe_shots(llm, ref, frames, log)
        got = sum(1 for o in info["shots"] if o.get("what"))
        P("scout", 1.0, "описано планов: %d из %d" % (got, len(spans)))
        rep.append("Разведчик: описано планов %d из %d. Тема: %s. Стиль образца: %s." % (got, len(spans), info.get("topic") or "не определена", info.get("art_style") or "не определён"))
    else:
        P("scout", 1.0, "нет ключа Claude/OpenAI/Google: пропущено")
        rep.append("Разведчик пропущен: нужен ключ Claude или Google, чтобы описать кадры.")
    # 2. Стенографист
    tr = None
    P("scribe", 0.1, "слушаю речь")
    if opts.get("copy_text", True):
        tr = transcribe(video, llm, ffmpeg, log)
    if tr:
        P("scribe", 1.0, "фраз: %d" % len(tr["segments"]))
        rep.append("Стенографист: расшифровано фраз %d." % len(tr["segments"]))
    else:
        P("scribe", 1.0, "речь не расшифрована (нужен ключ OpenAI или Google)")
        rep.append("Стенографист: речь не расшифрована (нужен ключ OpenAI для Whisper или ключ Google, либо в образце нет речи).")
    # 3. Пересказчик
    import studio_text as TX
    lang_code = TX.detect_lang(tr["text"]) if tr else TX.detect_lang(info.get("topic", "") or "")
    lang_name = opts.get("lang_name") or TX.lang_name_ru(lang_code)
    topic = info.get("topic") or ""
    texts = [""] * len(spans)
    P("rewriter", 0.1, "пишу текст своими словами")
    new = None
    if tr and llm.kind:
        new = paraphrase(llm, tr["segments"], topic, lang_name, log)
        if new:
            texts = texts_for_spans(tr["segments"], new, spans)
            rep.append("Пересказчик: текст переписан своими словами (%d фраз), язык: %s." % (len(new), lang_name))
    if new is None and llm.kind and any(o.get("what") for o in info["shots"]):
        nt = write_from_descriptions(llm, info["shots"], spans, topic, lang_name, TX.WPM.get(lang_code, 135), log)
        if nt:
            texts = nt
            rep.append("Сценарист по кадрам: текст написан по описаниям планов (речи в образце нет или она не расшифрована).")
    P("rewriter", 1.0, "готово" if any(texts) else "текст не создан")
    if not any(texts):
        rep.append("Текст озвучки не создан: нужен ключ, чтобы переписать речь образца или написать по кадрам. Можно написать вручную в шаге «Текст».")
    # 4. Стилист
    P("stylist", 0.2, "снимаю цвет и контраст")
    stats = shot_color_stats(frames, ref) if (opts.get("copy_style", True) and any(frames)) else None
    style = pick_style(info, ref)
    P("stylist", 1.0, "стиль: %s%s" % ({"infographic": "инфографика", "stick": "стикмен-хроника"}.get(style, "мультфильм"), ", цвет как у образца" if stats else ""))
    rep.append("Стилист: стиль «%s»%s." % ({"infographic": "Инфографика", "stick": "Стикмен-хроника"}.get(style, "Мультфильм"), ", цвет и контраст каждого плана подтянуты к образцу" if stats else ""))
    # 5. Сборщик
    P("builder", 0.3, "собираю сцены по планам образца")
    vert = ref.get("vertical", True)
    size = (720, 1280) if vert else (1280, 720)
    spans_ = [[round(a, 3), round(b, 3)] for a, b in spans]
    stats_by_scene = []
    for a, b in spans_:
        mid = (a + b) / 2.0
        k = next((i for i, sh in enumerate(ref["shots"]) if sh["a"] <= mid < sh["b"]), len(ref["shots"]) - 1)
        stats_by_scene.append(stats[k] if stats else None)
    cfg = build_cfg(ref, spans_, texts, topic or "Ролик по образцу", style, info["shots"], stats_by_scene, size, float(opts.get("strength", 0.7)))
    total = sum(float(s["dur"]) for s in cfg["scenes"])
    P("builder", 1.0, "сцен %d, длительность %.1f с" % (len(cfg["scenes"]), total))
    rep.append("Сборщик: %d сцен ровно по планам образца, длительность %.1f с (у образца %.1f с)." % (len(cfg["scenes"]), total, ref["dur"]))
    text_all = "\n\n".join(t for t in texts if t)
    return {"topic": topic, "text": text_all, "texts": texts, "spans": spans_, "cfg": cfg, "style": style, "info": info, "transcript": tr,
            "lang_code": lang_code, "lang_name": lang_name, "report": rep, "vertical": vert}
