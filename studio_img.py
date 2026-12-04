# -*- coding: utf-8 -*-
"""NBS PREMIUM v5.3: «Рисовка как у образца» через ИИ-картинки (OpenAI). Агенты:
  Стилист-описатель - смотрит кадры образца и пишет словесное описание рисовки (материал, линия, цвет, свет, герои), без названий франшиз и авторов;
  Художник - рисует картинку на каждую сцену по этому описанию и пожеланиям сцены; первая картинка становится эталоном стиля, остальные рисуются с опорой на неё;
  Проверяющий - ищет дефекты (пустой/однотонный кадр, слишком тёмный/светлый, не открывается, не тот формат) и перерисовывает.
Кадры образца в ИИ не отправляются как «рисуй то же»: уходит только словесное описание стиля, а на картинку образца опоры нет."""
import copy
import hashlib
import json
import os
import threading
import time

import numpy as np

try:
    import studio_copy as SC
except Exception:
    SC = None

STYLE_SYS = ("Ты арт-директор. По кадрам видео опиши ВИЗУАЛЬНУЮ РИСОВКУ так, чтобы художник мог нарисовать новые кадры в той же манере. "
             "Верни только JSON-объект: {\"style_en\":\"описание по-английски, 60-90 слов: техника (2D flat, 3D render, paper cut-out, watercolor, живые люди...), линия и контур, "
             "формы, палитра, свет и тени, фактура, композиция и план\",\"characters_en\":\"общий вид героев по-английски: возраст, пропорции, одежда, лица, 30-50 слов, придуманные оригинальные герои\","
             "\"palette\":[\"#hex\",\"#hex\",\"#hex\",\"#hex\"],\"style_ru\":\"то же коротко по-русски, 1-2 фразы\"}. "
             "Не называй известные франшизы, студии, персонажей и художников: опиши только свойства рисовки.")

SAFE = ("Original characters and scenes only, not any existing franchise or character. No text, no captions, no letters, no logos, no watermark, no frame or border. "
        "Single coherent image, anatomically correct hands and faces, no extra limbs, no duplicated characters.")


def style_brief(llm, frames, log=print):
    fr = [p for p in frames if p]
    if not fr:
        return None
    step = max(1, len(fr) // 6)
    pick = fr[::step][:6]
    try:
        o = SC._json_find(llm.ask(STYLE_SYS, "Вот кадры видео подряд. Опиши рисовку.", pick, 1200, "образец: рисовка"), "{")
    except Exception as ex:
        log("Описатель рисовки: %s" % str(ex)[:100])
        return None
    if not isinstance(o, dict) or not o.get("style_en"):
        return None
    return {"style_en": str(o.get("style_en")), "characters_en": str(o.get("characters_en") or ""), "palette": o.get("palette") or [], "style_ru": str(o.get("style_ru") or "")}


LOCK_SYS = ("Ты арт-директор. Тебе дают ОДНУ готовую картинку, это эталон для всего ролика. Опиши по-английски ТОЧНО то, что на ней нарисовано, чтобы другой художник "
            "смог нарисовать новые сцены в точно такой же манере и с теми же героями. Верни только JSON: {\"style_en\":\"техника, толщина и цвет контура, формы, палитра с названиями цветов, "
            "свет, фактура, 50-80 слов\",\"characters_en\":\"каждый герой отдельно: возраст, рост, пропорции, причёска и цвет волос, цвет кожи, одежда по цветам, обувь, аксессуары, 60-100 слов; "
            "если героев нет, напиши 'no recurring characters'\"}. Оригинальные герои, без названий франшиз.")


def lock_brief(llm, anchor_path, brief, log=print):
    """по первой НАРИСОВАННОЙ картинке уточняет описание стиля и героев: все следующие сцены рисуются по фактическому виду эталона"""
    try:
        o = SC._json_find(llm.ask(LOCK_SYS, "Вот эталонная картинка. Опиши её.", [anchor_path], 1200, "рисовка: эталон"), "{")
        if isinstance(o, dict) and o.get("style_en"):
            b = dict(brief)
            b["style_en"] = str(o["style_en"])
            b["characters_en"] = str(o.get("characters_en") or brief.get("characters_en", ""))
            return b
    except Exception as ex:
        log("Закрепление эталона: %s (рисую по исходному описанию)" % str(ex)[:400])
    return brief


def scene_prompt(brief, s, vertical, ref=False):
    what = (s.get("note_frame") or s.get("text") or "").strip()[:400]
    cam = (s.get("note_camera") or "").strip()[:80]
    p = ("Keep EXACTLY the same art style, line weight, color palette and the SAME recurring characters (same faces, hair, clothes, proportions) as the reference image. " if ref else "") + \
        "Art style: %s. Characters: %s. Scene: %s." % (brief["style_en"], brief.get("characters_en", ""), what or "an establishing shot")
    if cam:
        p += " Shot: %s." % cam
    p += " %s composition, leave the lower fifth of the frame calm." % ("Vertical" if vertical else "Horizontal")
    return p + " " + SAFE


def check_image(path, vertical):
    """Проверяющий: -> (ok, причина)"""
    from PIL import Image
    try:
        im = Image.open(path).convert("RGB")
        im.load()
    except Exception as ex:
        return False, "файл не открывается"
    if min(im.size) < 400:
        return False, "слишком маленькая картинка"
    a = np.asarray(im.resize((128, 128)), np.float32)
    lum = a.mean(axis=2)
    if lum.std() < 9:
        return False, "кадр однотонный или пустой"
    m = lum.mean()
    if m < 14:
        return False, "кадр почти чёрный"
    if m > 243:
        return False, "кадр почти белый"
    if (im.height > im.width) != bool(vertical) and abs(im.height - im.width) > 8 and im.width != im.height:
        return False, "не тот формат"
    return True, ""


def estimate(G, n, quality=None):
    q = quality or G.get("IMAGE_QUALITY", "medium")
    price = G.get("IMAGE_PRICES", {}).get((G.get("IMAGE_MODEL", "gpt-image-1-mini"), q), 0.02)
    return n * price * 1.3


def generate(cfg, brief, out_dir, G, okey, vertical, progress=None, log=print, workers=3, only=None, anchor_path=None, llm=None, char_refs=None):
    """Рисует картинку для каждой сцены (только=список номеров) и ставит её фоном. -> (cfg, report)"""
    from openai import OpenAI
    P = progress or (lambda *a: None)
    cfg = copy.deepcopy(cfg)
    os.makedirs(out_dir, exist_ok=True)
    client = OpenAI(api_key=okey)
    size = "1024x1536" if vertical else "1536x1024"
    scs = cfg["scenes"]
    idx = [i for i in (only if only is not None else range(len(scs)))]
    state = {"done": 0, "bad": [], "retries": 0, "fails": 0, "stop": False, "why": ""}
    lock = threading.Lock()
    anchor = {"path": anchor_path if (anchor_path and os.path.isfile(anchor_path)) else None}
    paths = {}
    cur = {"brief": brief}

    def draw(i, ref):
        pr = scene_prompt(cur["brief"], scs[i], vertical, bool(ref or char_refs))
        key = hashlib.md5((pr + size).encode("utf-8")).hexdigest()[:12]
        p = os.path.join(out_dir, "scene_%03d_%s.png" % (i + 1, key))
        reason = ""
        for att in range(2):
            if state["stop"]:
                return None
            try:
                pp = pr if att == 0 else pr + " Previous attempt was rejected: %s. Make a clear, well-lit, richly detailed image." % reason
                if os.path.isfile(p):
                    os.remove(p)
                rf = ([x for x in ([ref] if ref else []) if x] + list(char_refs or []))[:4] or None
                if rf:
                    pp += (" Reference images are given: the first is the art-style reference%s. Copy their art style and the exact look of the characters "
                           "(face, hair, clothes, colors, proportions), but compose a NEW scene." % (" and the next ones are character sheets" if len(rf) > 1 else ""))
                from pathlib import Path
                G["make_image"](client, pp, Path(p), [Path(x) for x in rf] if rf else None, log, size)
                ok, reason = check_image(p, vertical)
                if ok:
                    return p
                if att == 1 and reason not in ("файл не открывается", "кадр однотонный или пустой"):
                    log("Проверяющий: сцена %d: замечание «%s», но картинка оставлена (уже оплачена)." % (i + 1, reason))
                    return p
                with lock:
                    state["retries"] += 1
                log("Проверяющий: сцена %d: %s, перерисовываю." % (i + 1, reason))
            except Exception as ex:
                reason = "%s: %s" % (type(ex).__name__, str(ex)[:100])
                log("Художник: сцена %d: %s" % (i + 1, reason))
                with lock:
                    state["fails"] += 1
                    # страховка денег: при ошибке (особенно при ошибке сохранения) запросы сразу прекращаются
                    if not isinstance(ex, (ConnectionError, TimeoutError)) or state["fails"] >= 3:
                        state["stop"] = True
                        state["why"] = reason
                        log("СТОП: рисование остановлено, чтобы не тратить деньги зря. Причина: %s" % reason)
                return None
        return None

    # эталон стиля: первая сцена рисуется отдельно
    if idx and not anchor["path"]:
        P("painter", 0.02, "рисую эталонный кадр")
        p0 = draw(idx[0], None)
        if p0:
            anchor["path"] = p0
            paths[idx[0]] = p0
            state["done"] += 1
        else:
            state["bad"].append(idx[0] + 1)
        rest = idx[1:] if not state["stop"] else []
    else:
        rest = idx if not state["stop"] else []
    if anchor["path"] and llm is not None and getattr(llm, "kind", ""):
        P("painter", 0.05, "закрепляю вид героев по эталону")
        cur["brief"] = lock_brief(llm, anchor["path"], brief, log)
    sem = threading.Semaphore(workers)

    def job(i):
        with sem:
            p = draw(i, anchor["path"])
        with lock:
            if p:
                paths[i] = p
            else:
                state["bad"].append(i + 1)
            state["done"] += 1
            P("painter", state["done"] / float(max(1, len(idx))), "готово %d из %d" % (state["done"], len(idx)))
    ths = [threading.Thread(target=job, args=(i,), daemon=True) for i in rest]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    for i, p in paths.items():
        s = scs[i]
        s["bg"] = "file:" + p
        s.pop("bg_opt", None)
        s["actors"], s["props"] = [], []
        s.pop("color_match", None)
        s["grade_amount"] = 0.0
    rep = ["Художник: нарисовано %d из %d сцен." % (len(paths), len(idx))]
    if state["retries"]:
        rep.append("Проверяющий: перерисовано кадров с дефектами: %d." % state["retries"])
    if state["stop"]:
        rep.append("РИСОВАНИЕ ОСТАНОВЛЕНО: %s. Остальные сцены не рисовались, лишних запросов нет." % state["why"])
    if state["bad"]:
        rep.append("Не удалось нарисовать сцены: %s (там остался обычный фон)." % ", ".join(str(x) for x in sorted(state["bad"])))
    P("painter", 1.0, "готово")
    return cfg, rep


def restore(cfg, root):
    """Ставит уже нарисованные картинки обратно (без оплаты): из папок ai_frames_* берётся самая свежая картинка каждой сцены по номеру в имени файла. -> (cfg, сколько сцен)"""
    import glob
    cfg = copy.deepcopy(cfg)
    folders = sorted(glob.glob(os.path.join(str(root), "ai_frames_*")), key=lambda p: os.path.getmtime(p), reverse=True)
    n = 0
    for i, s in enumerate(cfg.get("scenes", [])):
        found = None
        for d in folders:
            fs = sorted(glob.glob(os.path.join(d, "scene_%03d_*.png" % (i + 1))), key=os.path.getmtime, reverse=True)
            if fs:
                found = fs[0]
                break
        if found:
            s["bg"] = "file:" + found
            s.pop("bg_opt", None)
            s["actors"], s["props"] = [], []
            s.pop("color_match", None)
            s["grade_amount"] = 0.0
            n += 1
    return cfg, n


# ------------------------------------------------------------------ персонажи и сохранение стиля

def propose_characters(llm, topic, scenes_text, style_en, log=print):
    """Придумывает 1-4 повторяющихся героев ролика. -> [{"name","look"}]"""
    sysm = ("Ты арт-директор. По теме и тексту ролика определи повторяющихся героев (1-4, только если они нужны; для ролика без героев верни []). "
            "Верни только JSON-массив {\"name\":\"короткое имя по-русски\",\"look\":\"внешность по-английски, 40-70 слов: возраст, рост, причёска и цвет волос, цвет кожи, одежда по цветам, обувь, аксессуары, выражение лица\"}. "
            "Герои оригинальные, без названий франшиз и реальных людей.")
    try:
        arr = SC._json_find(llm.ask(sysm, "Тема: %s\nСтиль рисовки: %s\nТекст ролика:\n%s" % (topic, style_en, scenes_text[:5000]), None, 1500, "рисовка: герои"), "[") or []
    except Exception as ex:
        log("Герои: %s" % str(ex)[:100])
        return []
    return [{"name": str(o.get("name", "Герой")).strip()[:30], "look": str(o.get("look", "")).strip()} for o in arr if isinstance(o, dict) and o.get("look")][:4]


def draw_character(G, client, ch, style_en, out_dir, log=print):
    """одна картинка героя (в полный рост, спереди, нейтральный фон). -> путь или None"""
    from pathlib import Path
    os.makedirs(out_dir, exist_ok=True)
    key = hashlib.md5((ch["name"] + ch["look"] + style_en).encode("utf-8")).hexdigest()[:10]
    p = os.path.join(out_dir, "char_%s.png" % key)
    pr = ("Character reference sheet. Art style: %s. Character: %s. Full body, front view, standing, centered, plain light neutral background, "
          "clear readable face and clothes. %s" % (style_en, ch["look"], SAFE))
    last = ""
    for att in range(2):
        try:
            G["make_image"](client, pr, Path(p), None, log, "1024x1024")
            ok, why = check_image(p, True)
            if ok:
                return p
            last = why
        except Exception as ex:
            log("Герой «%s»: %s: %s" % (ch["name"], type(ex).__name__, str(ex)[:100]))
            return None            # при ошибке повторов нет: деньги не тратим
    log("Герой «%s»: картинка с дефектом (%s)" % (ch["name"], last))
    return None


def save_style(base_dir, name, brief, chars, anchor_path=None):
    """сохраняет стиль и героев в папку: style.json + картинки"""
    import shutil
    safe = "".join(c for c in name if c.isalnum() or c in " _-").strip() or "style"
    d = os.path.join(str(base_dir), safe)
    os.makedirs(d, exist_ok=True)
    out = {"name": name, "style_en": brief.get("style_en", ""), "characters_en": brief.get("characters_en", ""), "style_ru": brief.get("style_ru", ""), "chars": []}
    for k, c in enumerate(chars):
        row = {"name": c["name"], "look": c["look"], "file": ""}
        if c.get("path") and os.path.isfile(c["path"]):
            row["file"] = "char_%d.png" % (k + 1)
            shutil.copyfile(c["path"], os.path.join(d, row["file"]))
        out["chars"].append(row)
    if anchor_path and os.path.isfile(anchor_path):
        shutil.copyfile(anchor_path, os.path.join(d, "anchor.png"))
        out["anchor"] = "anchor.png"
    with open(os.path.join(d, "style.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return d


def load_style(d):
    with open(os.path.join(d, "style.json"), encoding="utf-8") as f:
        o = json.load(f)
    chars = []
    for c in o.get("chars", []):
        p = os.path.join(d, c.get("file", "")) if c.get("file") else ""
        chars.append({"name": c.get("name", ""), "look": c.get("look", ""), "path": p if p and os.path.isfile(p) else None})
    anchor = os.path.join(d, o["anchor"]) if o.get("anchor") and os.path.isfile(os.path.join(d, o["anchor"])) else None
    return {"style_en": o.get("style_en", ""), "characters_en": o.get("characters_en", ""), "style_ru": o.get("style_ru", "")}, chars, anchor
