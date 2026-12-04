# -*- coding: utf-8 -*-
"""Конвейер вкладки «Студия» (NBS PREMIUM v4.7): сценарий по озвучке и многоагентная сборка.

Публичный API:
  STYLE_LABELS, style_key(label)
  make_script(topic, text, segments, style, key, claude, log, lang="Русский") -> (steps, cfg)
  describe_steps(cfg, style) -> steps ;  apply_steps(cfg, steps, style) -> cfg   (правки таблицы -> пожелания режиссёрам)
  run_agents(cfg, roles, key, claude, log, progress, style=None, topic="", segments=None, workers=4) -> (cfg, report)
  render_video(cfg, style, out_mp4, voice_file, ffmpeg, w, h, fps, log, only, check) -> {"out","dur","problems"}
  preview_sheet(cfg, style, out_png)
  AGENT_ROLES
Движки (cartoon2d, animal2d) подключаются лениво; для тестов их можно подставить set_engine(name, module).
Все обращения к ИИ идут через переданную функцию claude(system, user) -> str; ИИ отдаёт только JSON,
который проходит validate() движка. Код от ИИ не выполняется."""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

try:
    import voice_tools as VT
except Exception:                                        # pragma: no cover
    VT = None

STYLE_LABELS = {"animal": "Мир животных", "cartoon": "Мультфильм-история", "infographic": "Инфографика-ролик", "stick": "Стикмен-хроника"}
AGENT_ROLES = [("writer", "Сценарист"), ("directors", "Режиссёры сцен"), ("controller", "Контролёр"), ("sound", "Звуковик")]
SFX_DEFAULT = ["step", "thud", "whoosh", "ding", "click", "buzz", "crack", "ping", "riser", "drain", "yawn", "alarm",
               "hammer", "sparkle", "tick", "pop", "boing", "heart", "swipe"]
MOODS = ["calm", "tense", "bright", "sad", "funny", "warm"]
TAIL = 0.65

_ENG = {}


def style_key(label):
    for k, v in STYLE_LABELS.items():
        if label == v or label == k:
            return k
    return "cartoon"


def set_engine(name, module):
    _ENG[name] = module


def engine(name):
    """name: 'cartoon2d' | 'animal2d'. None, если модуль не загрузился."""
    if name in _ENG:
        return _ENG[name]
    try:
        m = __import__(name)
    except Exception:
        m = None
    _ENG[name] = m
    return m


def _eng_for(style):
    return engine("animal2d") if style == "animal" else engine("cartoon2d")


def detect_style(cfg):
    if not isinstance(cfg, dict):
        return "cartoon"
    st = cfg.get("style")
    if st in ("cartoon", "infographic", "stick"):
        return st
    sc = (cfg.get("scenes") or [{}])[0]
    if "animals" in cfg or "view" in sc or "pal" in sc:
        return "animal"
    return "cartoon"


def _log(log, m):
    try:
        (log or print)(m)
    except Exception:
        pass


def _fmt(t):
    t = int(round(max(0.0, float(t))))
    return "%d:%02d" % (t // 60, t % 60)


def _jparse(raw):
    """устойчивый разбор JSON из ответа ИИ (``` блоки, текст вокруг, хвостовые запятые)"""
    raw = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if m:
        raw = m.group(1)
    a, b = raw.find("{"), raw.rfind("}")
    if a < 0 or b <= a:
        return None
    t = raw[a:b + 1]
    for cand in (t, re.sub(r",\s*([}\]])", r"\1", t)):
        try:
            return json.loads(cand)
        except Exception:
            pass
    return None


# ------------------------------------------------------------------ тайминг: фразы озвучки -> сцены
def group_phrases(segments, min_dur):
    """склеивает соседние фразы так, чтобы каждая группа была >= min_dur секунд. -> [(i0,i1),...] (включительно)"""
    groups = []
    cur = None
    for i, (a, b) in enumerate(segments):
        if cur is None:
            cur = [i, i]
        else:
            cur[1] = i
        if segments[cur[1]][1] - segments[cur[0]][0] >= min_dur:
            groups.append(tuple(cur))
            cur = None
    if cur is not None:
        if groups:
            g = groups.pop()
            groups.append((g[0], cur[1]))
        else:
            groups.append(tuple(cur))
    return groups


def fit_to_voice(cfg, segments, total, phrase_texts=None, style="cartoon", min_dur=1.4):
    """Привязывает сцены cfg к фразам озвучки. Сцен не обязательно столько же, сколько фраз:
    лишние фразы склеиваются, лишние сцены сливаются (их текст дописывается). Ставит voice_a/voice_b/dur/text.
    total — длина файла озвучки, сек. Первая сцена начинается с 0, последняя заканчивается через TAIL после конца."""
    sc = cfg.get("scenes") or []
    P = len(segments)
    if not sc or not P:
        return cfg
    phrase_texts = phrase_texts or [""] * P
    # слишком мало сцен для длины озвучки (одна сцена не должна тянуться дольше ~14 с): дублируем кадры по кругу
    need = int(total / 14.0) + 1
    orig = list(sc)
    while len(sc) < min(need, P) and orig:
        c = copy.deepcopy(orig[len(sc) % len(orig)])
        c.pop("era", None)
        sc.append(c)
    S = len(sc)
    # 1) группы фраз (минимальная длина сцены)
    groups = group_phrases(segments, min_dur)
    G = len(groups)
    # 2) соответствие сцен группам
    if S > G:                                   # слить лишние сцены
        keep = []
        per = S / float(G)
        for g in range(G):
            keep.append(sc[min(S - 1, int(g * per))])
        dropped = [s for s in sc if not any(s is k for k in keep)]
        for s in dropped:                       # текст потерянных сцен не теряем в паузе озвучки (в кадре его не будет)
            pass
        new = keep
    elif S < G:                                 # слить лишние группы
        durs = [max(0.5, s.get("dur", 4.0)) for s in sc]
        tot = float(sum(durs))
        gd = [segments[b][1] - segments[a][0] for a, b in groups]
        gt = float(sum(gd))
        ng = []
        gi = 0
        acc_t = 0.0
        acc_g = 0.0
        for si in range(S):
            acc_t += durs[si]
            target = acc_t / tot * gt
            first = gi
            while gi < G:
                left_scenes = S - si - 1
                if gi > first and (G - gi) <= left_scenes:
                    break
                if gi == first:
                    acc_g += gd[gi]
                    gi += 1
                    continue
                if si == S - 1 or abs(acc_g + gd[gi] - target) < abs(acc_g - target):
                    acc_g += gd[gi]
                    gi += 1
                else:
                    break
            ng.append((groups[first][0], groups[gi - 1][1]))
        groups = ng
        new = sc
    else:
        new = sc
    cfg["scenes"] = new
    n = len(new)
    # 3) границы сцен: середина паузы между группами
    starts = []
    for i, (a, b) in enumerate(groups):
        if i == 0:
            starts.append(0.0)
        else:
            prev_end = segments[groups[i - 1][1]][1]
            this_start = segments[a][0]
            starts.append(max(prev_end, this_start - 0.12) if this_start - prev_end > 0.24 else (prev_end + this_start) / 2.0)
    ends = starts[1:] + [total + TAIL]
    for i, s in enumerate(new):
        a, b = groups[i]
        s["id"] = i + 1
        s["voice_a"] = round(segments[a][0], 3)
        s["voice_b"] = round(segments[b][1], 3)
        s["dur"] = round(max(1.0, ends[i] - starts[i]), 3)
        txt = " ".join(t for t in phrase_texts[a:b + 1] if t).strip()
        if txt:
            s["text"] = txt
        if style == "animal":
            s["fixed"] = True
    return cfg


# ------------------------------------------------------------------ тексты без текста пользователя
def generic_phrases(topic, n, lang="Русский"):
    t = (topic or "эта тема").strip()
    ru = [
        "Сегодня коротко расскажу про «%s»." % t,
        "Это знают далеко не все.",
        "Сначала главное: с чего всё начинается.",
        "Дальше становится интереснее.",
        "Вот почему это важно для каждого.",
        "Запомните это правило.",
        "А теперь самое неожиданное.",
        "Проверьте это сами.",
        "Подпишитесь, чтобы не пропустить продолжение.",
    ]
    en = [
        "Today, a quick look at %s." % t, "Most people never notice this.", "First, the key idea.", "Then it gets interesting.",
        "Here is why it matters.", "Remember this rule.", "Now the surprising part.", "Try it yourself.", "Follow for more.",
    ]
    base = en if str(lang).lower().startswith(("англ", "en")) else ru
    out = []
    for i in range(n):
        out.append(base[i % len(base)] if i < len(base) else base[(i - 1) % (len(base) - 1) + 1])
    return out


# ------------------------------------------------------------------ допустимые значения (для подсказок ИИ)
def _allowed():
    d = {}
    try:
        import cartoon_chars as CC
        d["expressions"] = list(CC.EXPRESSIONS)
        d["poses"] = list(CC.POSES)
        try:
            d["look_options"] = CC.list_options()
        except Exception:
            pass
    except Exception:
        d["expressions"] = ["neutral", "stern", "smirk", "grin", "laugh", "nervous", "shock", "relief", "sleepy", "yawn", "smile_closed", "worried", "surprised_ok"]
        d["poses"] = ["stand", "walk", "march", "run", "sit", "lie_phone", "hold_phone", "point", "hammer", "yawn_stretch", "wave", "shrug", "think", "bed_sit", "hands_up"]
    try:
        import cartoon_world as CW
        d["bgs"] = list(CW.BG_NAMES)
    except Exception:
        d["bgs"] = ["bedroom_night", "bedroom_morning", "bridge_day", "bridge_golden", "street_cobble_day", "park_golden", "sky_clouds", "infographic_navy", "plain_gradient"]
    try:
        import cartoon_fx as CF
        d["props"] = list(CF.PROP_KINDS)
        d["fx"] = list(CF.FX_KINDS)
        d["grades"] = list(CF.GRADES)
    except Exception:
        d["props"] = ["phone", "alarm_clock", "wall_clock", "battery_flask", "brain", "eye", "moon", "sign", "hammer", "chain", "bolt", "thought_bubble", "arrow"]
        d["fx"] = ["sparks", "dust", "stars", "rings", "flash", "confetti", "shake_lines"]
        d["grades"] = ["night", "day", "warm", "golden", "gray", "cold_blue", "red_alert"]
    C2 = engine("cartoon2d")
    d["sfx"] = list(getattr(C2, "SFX_TAGS", SFX_DEFAULT)) if C2 else list(SFX_DEFAULT)
    return d


CARTOON_SCENE_HELP = (
    'Сцена (JSON, координаты 0..1): {"bg":имя,"bg_opt":{},"grade":имя,"mood":"calm|tense|bright|sad|funny|warm",'
    '"actors":[{"char":ключ,"x0":.5,"y0":.95,"x1":.5,"y1":.95,"size":900,"act":поза,"expr":[[0,"neutral"],[2.1,"shock"]],"look":0,"facing":1,"talk":true,"rate":2.0}],'
    '"props":[{"kind":имя,"x":.5,"y":.6,"size":500,"opt":{},"keys":[[t,{"x":..,"y":..,"size":..}]],"z":0}],'
    '"fx":[{"kind":имя,"t":3.6,"dur":1,"x":.5,"y":.5,"amp":1}],'
    '"cam":{"zoom":[1.0,1.06],"cx":.5,"cy":.5,"kicks":[{"t":3.6,"amp":1}],"punch":[{"t":4.9,"amp":.08}]},'
    '"events":[{"t":3.6,"sfx":тег}],"transition":"cut|flash|swipe|dissolve|iris"}. '
    'Если нужен новый персонаж, верни его в "chars": {ключ: look-словарь}. '
    'Верни ТОЛЬКО JSON {"scene":{...},"chars":{...}}. Время t внутри сцены в секундах от её начала. Рты персонажей двигаются по talk.'
)


def _cartoon_system(style, topic, lang):
    C2 = engine("cartoon2d")
    notes = ""
    try:
        notes = C2.STYLES[style]["director_notes"]
    except Exception:
        pass
    a = _allowed()
    lines = ["Ты режиссёр одной сцены вертикального 2D-ролика (%s). Язык озвучки: %s. Тема ролика: %s." % (STYLE_LABELS.get(style, style), lang, topic),
             notes,
             "Допустимые значения (других не используй): фоны: %s; позы: %s; выражения: %s; реквизит: %s; эффекты: %s; грейды: %s; звуки: %s." % (
                 ", ".join(a["bgs"]), ", ".join(a["poses"]), ", ".join(a["expressions"]), ", ".join(a["props"]), ", ".join(a["fx"]), ", ".join(a["grades"]), ", ".join(a["sfx"])),
             "Правила: в кадре нет субтитров речи; каждая сцена даёт смену кадра или движение камеры; когда персонаж говорит, ставь talk=true; не выходи за пределы 0..1 без причины; "
             "соблюдай непрерывность с соседними сценами (тот же герой, тот же фон/время суток, если мысль продолжается).",
             CARTOON_SCENE_HELP]
    return "\n".join(x for x in lines if x)


STICK_SCENE_HELP = (
    'Ты режиссёр ОДНОЙ сцены 16:9 ролика в стиле «Стикмен-хроника»: рисованные стикмены, закатные/ночные фоны, толпа зомби, карточки-инфографика на кремовом фоне, подпись по одному слову (её рисует движок, текст озвучки на экране не показывай). '
    'Герои ВСЕГДА одинаковые: главный герой id "hero" (красная кепка, бирюзовый фартук) - его вид не меняй. Зомби одинаковые, различается только одежда (cloth) и шапка; массовку задавай через crowd, а не поштучно. '
    'Фоны (bg): %s. bg_opt: для sm_exterior_dusk {"shutter_open":0..1,"glow":0..1}, для store_aisle {"freezer":1,"label":"FROZEN"}, для staff_corridor {"dark":0..1}. '
    'Формат сцены (JSON, координаты 0..1, y фигуры = ноги): {"bg":имя,"bg_opt":{},"stick":{'
    '"cast":[{"id":"hero","kind":"hero|zombie|npc","x":.4,"y":.9,"h":.45,"face":1,"pose":"stand|walk|shamble|point|sit|carry|panic","talk":true,"x1":.6,"y1":.9,"tm0":0,"tm1":3,"cloth":"#hex","hat":"#hex","item":"lantern|crowbar|basket","t0":0,"t1":9}],'
    '"crowd":{"n":40,"x0":.1,"x1":.9,"y0":.6,"y1":.95,"h0":.2,"h1":.5,"seed":3,"pose":"shamble|stand","speed":0.02,"face":-1},'
    '"items":[{"kind":"lantern|alarm_clock|note|keys|crowbar|basket|car|sign|dot","x":.5,"y":.5,"size":.3,"text":"...","n":6,"h":11,"m":55,"rate":0.2,"ring":true,"t0":0.4}],'
    '"card":{"type":"title|keys|grid|compare|problem|number","title":"...","sub":"...","n":6,"label":"...","value":"6","cols":52,"rows":7,"total":365,"hilite":358,"left":{"icon":"bbq|stick|crowbar|crowd","label":"..."},"right":{"icon":"stick|crowd","label":"..."},"note":"...","kicker":"PROBLEM 2","num":"40"},'
    '"events":[{"t":1.2,"kind":"look","x":.5},{"t":1.2,"kind":"startle","x":.5}],"light":{"vignette":0.5,"glow":[.5,.5,.3,.6]}},'
    '"cam":{"zoom":[1.0,1.05],"cx":.5,"cy":.5,"kicks":[{"t":1.2,"amp":1}]},"events":[{"t":1.2,"sfx":тег}],"transition":"cut"}. '
    'Правила: карточка (card) только на bg "cream_card" и без героев; одна мысль = один кадр; на звук (события sfx/шум в тексте) вся толпа поворачивается к источнику событием look с тем же t; '
    'массовку делай плотной у входа (маленькие фигуры h 0.12-0.2) и крупной на улице (h 0.3-0.6); не больше 3 фигур в cast. Верни ТОЛЬКО JSON {"scene":{...}}.')


def _stick_system(topic, lang):
    try:
        import stick_world as SWm
        bgs = ", ".join("%s (%s)" % (k, v) for k, v in SWm.BG_LABELS.items())
    except Exception:
        bgs = "sm_exterior_dusk, staff_corridor, store_aisle, cream_card"
    return "Язык озвучки: %s. Тема ролика: %s.\n%s" % (lang, topic, STICK_SCENE_HELP % bgs)


def _animal_system(topic, lang):
    A = engine("animal2d")
    try:
        sp = ", ".join(A.SPECIES)
        sh = A.SCHEMA_HELP
    except Exception:
        sp, sh = "wolf, cat, horse", ""
    return ("Ты режиссёр ОДНОЙ сцены познавательного вертикального ролика про животных и эволюцию. Язык: %s. Тема ролика: %s. "
            "Факты только достоверные. Не меняй текст озвучки. Разные эпохи - разные pal; для норы view=cutaway и act=curl. Доступные животные: %s.\n%s\n"
            'Верни ТОЛЬКО JSON одной сцены (без поля dur) либо {"scene":{...},"animals":{...}}.') % (lang, topic, sp, sh)


def _scene_brief(s):
    """короткая сводка сцены для соседей (непрерывность)"""
    if not s:
        return "нет"
    bits = [str(s.get("bg") or s.get("view") or "")]
    for a in (s.get("actors") or []):
        bits.append("%s:%s" % (a.get("char"), a.get("act")))
    for a in (s.get("animals") or []):
        bits.append("%s:%s" % (a.get("species"), a.get("act")))
    if s.get("pal"):
        bits.append(str(s["pal"]))
    return "%s | «%s»" % (", ".join(x for x in bits if x), (s.get("text") or "")[:80])


# ------------------------------------------------------------------ описание сцен (пошаговый сценарий)
def _last_expr(a):
    e = a.get("expr")
    if isinstance(e, list) and e:
        last = e[-1]
        return last[1] if isinstance(last, (list, tuple)) and len(last) > 1 else str(last)
    return str(e or "")


def describe_scene(cfg, i, style=None):
    style = style or detect_style(cfg)
    s = cfg["scenes"][i]
    if style == "animal":
        fr = ["вид: %s, палитра: %s" % (s.get("view", ""), s.get("pal", ""))]
        for a in s.get("animals", []):
            fr.append("%s (%s)" % (a.get("species"), a.get("act")))
        if s.get("era"):
            fr.append("дата: %s %s" % (s["era"].get("value", ""), s["era"].get("unit", "")))
        if s.get("tag"):
            fr.append("плашка «%s»" % s["tag"].get("title", ""))
        for p in s.get("props", []):
            fr.append(str(p))
        cam = s.get("cam") or {}
        camera = "%s %s-%s" % (cam.get("type", "push"), cam.get("z0", 1.0), cam.get("z1", 1.1)) if cam else "—"
        sound = ", ".join("%s@%.1f" % (x.get("tag"), x.get("t", 0)) for x in s.get("sfx", [])) or "музыка и шаги"
        if s.get("transition"):
            sound += "; переход: %s" % s["transition"]
    else:
        fr = ["фон: %s" % s.get("bg", "")]
        for a in s.get("actors", []):
            fr.append("%s (%s, %s)" % (a.get("char"), a.get("act"), _last_expr(a)))
        for p in s.get("props", []):
            fr.append(str(p.get("kind")))
        for f in s.get("fx", []):
            fr.append("эффект " + str(f.get("kind")))
        cam = s.get("cam") or {}
        z = cam.get("zoom") or [1.0, 1.0]
        camera = "зум %s-%s" % (z[0], z[-1]) if isinstance(z, (list, tuple)) and z else "—"
        if cam.get("kicks"):
            camera += ", толчки: %d" % len(cam["kicks"])
        if cam.get("punch"):
            camera += ", удар-зум: %d" % len(cam["punch"])
        sound = ", ".join("%s@%.1f" % (e.get("sfx"), e.get("t", 0)) for e in s.get("events", [])) or "голос"
        if s.get("mood"):
            sound += "; музыка: %s" % s["mood"]
        if s.get("transition"):
            sound += "; переход: %s" % s["transition"]
    return {"frame": "; ".join(x for x in fr if x), "camera": camera, "sound": sound}


def describe_steps(cfg, style=None):
    """cfg -> список шагов для таблицы: n, time, frame, camera, sound, text, a, b"""
    style = style or detect_style(cfg)
    steps = []
    t = 0.0
    for i, s in enumerate(cfg.get("scenes", [])):
        a = s.get("voice_a")
        b = s.get("voice_b")
        if a is None:
            a, b = t, t + float(s.get("dur", 4.0))
        d = describe_scene(cfg, i, style)
        steps.append({"n": i + 1, "time": "%s-%s" % (_fmt(a), _fmt(b)), "frame": s.get("note_frame") or d["frame"],
                      "camera": s.get("note_camera") or d["camera"], "sound": s.get("note_sound") or d["sound"],
                      "text": s.get("text", ""), "a": a, "b": b})
        t += float(s.get("dur", 4.0))
    return steps


def apply_steps(cfg, steps, style=None):
    """Правки таблицы -> cfg: текст сцены меняется сразу, а «кадр/камера/звук» становятся пожеланиями (note_*) для режиссёров.
    Если пользователь не менял поле (совпадает с описанием), пожелание не записывается."""
    style = style or detect_style(cfg)
    for st in steps:
        i = int(st["n"]) - 1
        if not (0 <= i < len(cfg.get("scenes", []))):
            continue
        s = cfg["scenes"][i]
        d = describe_scene(cfg, i, style)
        for fld, key in (("frame", "note_frame"), ("camera", "note_camera"), ("sound", "note_sound")):
            v = str(st.get(fld, "")).strip()
            if v and v != d[fld]:
                s[key] = v
            elif v == d[fld]:
                s.pop(key, None)
        if str(st.get("text", "")).strip():
            s["text"] = str(st["text"]).strip()
    return cfg


def _note_of(s):
    parts = [s.get("note_frame"), s.get("note_camera"), s.get("note_sound")]
    return "; ".join(p for p in parts if p)


# ------------------------------------------------------------------ make_script
def _plan_cartoon(topic, texts, segments, style, claude, log, lang):
    C2 = engine("cartoon2d")
    if C2 is None:
        raise RuntimeError("Модуль cartoon2d не загрузился")
    joined = "\n\n".join(t for t in texts if t) if any(texts) else ""
    if claude is not None:
        try:
            cfg = C2.plan_with_claude(topic, joined, segments, style, claude, log)
            if cfg and cfg.get("scenes"):
                return cfg, "Claude"
        except Exception as ex:
            _log(log, "Claude не справился со сценарием (%s), собираю без него" % str(ex)[:80])
    return C2.plan_offline(topic, joined, segments, style), "без ключа"


def _plan_animal(topic, texts, groups, claude, log, lang):
    A = engine("animal2d")
    if A is None:
        raise RuntimeError("Модуль animal2d не загрузился")
    gtexts = []
    for a, b in groups:
        gtexts.append(" ".join(t for t in texts[a:b + 1] if t).strip())
    joined = "\n\n".join(t for t in gtexts if t) if any(gtexts) else ""
    if claude is not None:
        try:
            cfg = A.plan_with_claude(topic, joined, claude, log=log)
            if cfg and cfg.get("scenes"):
                return cfg, "Claude"
        except Exception as ex:
            _log(log, "Claude не справился со сценарием (%s), собираю без него" % str(ex)[:80])
    cfg = A.plan_offline(joined, topic)
    return cfg, "без ключа"


def make_script(topic, text, segments, style, key, claude, log=print, lang="Русский"):
    """Создаёт сценарий. segments - фразы озвучки [[a,b],...] или None (озвучки нет).
    Возвращает (steps, cfg). Без key или claude работает оффлайн по правилам."""
    style = style_key(style)
    topic = (topic or "").strip()
    text = (text or "").strip()
    cl = claude if (key and claude) else None
    segments = [list(map(float, s)) for s in (segments or [])]
    total = segments[-1][1] if segments else 0.0
    if VT:
        texts = VT.split_text_to_segments(text, segments) if segments else []
    else:
        texts = [""] * len(segments)
    if segments and not any(texts):
        if cl is not None:                       # сценарист пишет текст под длительность фраз
            try:
                texts = _write_texts(topic, segments, cl, lang, style)
            except Exception as ex:
                _log(log, "Сценарист: %s, беру шаблон" % str(ex)[:80])
        if not any(texts):
            texts = generic_phrases(topic, len(segments), lang)
            _log(log, "Текст не задан: взят общий шаблон фраз. Лучше вставьте свой текст озвучки.")
    if style == "animal":
        if segments:
            groups = group_phrases(segments, 2.4)
            cfg, how = _plan_animal(topic, texts, groups, cl, log, lang)
            if not cfg.get("scenes"):                      # нет шаблона для темы
                tx = texts if any(texts) else generic_phrases(topic, len(segments), lang)
                cfg, how = _plan_animal(topic, tx, groups, None, log, lang)
            fit_to_voice(cfg, segments, total, texts, "animal", min_dur=2.2)
        else:
            cfg, how = _plan_animal(topic, [text] if text else [], [(0, 0)], cl, log, lang)
            if not cfg.get("scenes"):
                cfg, how = _plan_animal(topic, generic_phrases(topic, 5, lang), [(i, i) for i in range(5)], None, log, lang)
    else:
        if segments:
            cfg, how = _plan_cartoon(topic, texts, segments, style, cl, log, lang)
            fit_to_voice(cfg, segments, total, texts, style, min_dur=1.2)
        else:
            cfg, how = _plan_cartoon(topic, [text] if text else generic_phrases(topic, 5, lang), None, style, cl, log, lang)
        cfg["style"] = style
    cfg.setdefault("title", topic or "Ролик")
    cfg["studio"] = {"style": style, "topic": topic, "lang": lang}
    _fix_validate(cfg, style, log)
    _log(log, "Сценарий готов (%s): сцен %d" % (how, len(cfg.get("scenes", []))))
    return describe_steps(cfg, style), cfg


def _write_texts(topic, segments, claude, lang, style):
    n = len(segments)
    spec = "\n".join("%d: %.1f с (до %d слов)" % (i + 1, b - a, max(2, int((b - a) * 2.5))) for i, (a, b) in enumerate(segments))
    sysm = ("Ты сценарист коротких вертикальных роликов (Shorts). Пиши живо, с цепляющим началом, одна фраза = одна реплика диктора. "
            "Язык: %s. Верни ТОЛЬКО JSON {\"phrases\":[\"...\", ...]} ровно из %d строк." % (lang, n))
    usr = "Тема: %s\nСтиль: %s\nДлительности фраз озвучки (слов не больше указанного):\n%s" % (topic, STYLE_LABELS.get(style, style), spec)
    js = _jparse(claude(sysm, usr))
    ph = (js or {}).get("phrases") or []
    ph = [str(x).strip() for x in ph]
    if len(ph) != n:
        raise RuntimeError("ответ сценариста: %d фраз вместо %d" % (len(ph), n))
    return ph


# ------------------------------------------------------------------ валидатор/контролёр
def _iss_text(it):
    if isinstance(it, dict):
        return "сцена %s: %s" % (it.get("scene", "?"), it.get("msg", it.get("kind", "")))
    return str(it)


def _fix_validate(cfg, style, log=None):
    E = _eng_for(style)
    if E is None:
        return cfg, []
    try:
        res = E.validate(cfg)
    except Exception as ex:
        _log(log, "validate: %s" % str(ex)[:100])
        return cfg, []
    if isinstance(res, tuple):
        c2, rep = res
        if c2 is not cfg and isinstance(c2, dict):
            cfg.clear()
            cfg.update(c2)
        return cfg, list(rep or [])
    return cfg, []


def check_timing(cfg, style, total=None):
    """свои проверки привязки к голосу; возвращает (исправлено:list[str], осталось:list[str])"""
    fixed, left = [], []
    sc = cfg.get("scenes", [])
    prev_b = None
    for i, s in enumerate(sc):
        a, b = s.get("voice_a"), s.get("voice_b")
        if a is None or b is None:
            continue
        if b < a:
            s["voice_a"], s["voice_b"] = b, a
            fixed.append("сцена %d: перепутаны начало и конец фразы" % (i + 1))
            a, b = s["voice_a"], s["voice_b"]
        if prev_b is not None and a < prev_b - 0.05:
            s["voice_a"] = prev_b
            fixed.append("сцена %d: фразы пересекались, начало сдвинуто" % (i + 1))
        prev_b = s["voice_b"]
        if float(s.get("dur", 0)) < (b - a) - 0.05:
            s["dur"] = round(b - a + 0.15, 3)
            fixed.append("сцена %d: сцена была короче фразы, удлинена" % (i + 1))
    return fixed, left


def _controller(cfg, style, log, progress):
    E = _eng_for(style)
    report = []
    if E is None:
        return ["нет движка"]
    for ps in (1, 2):
        _fix_validate(cfg, style, log)
        try:
            iss = E.analyze(cfg)
        except Exception as ex:
            iss = []
            _log(log, "analyze: %s" % str(ex)[:100])
        f1, _ = check_timing(cfg, style)
        n_before = len(iss) + len(f1)
        done = []
        try:
            done = E.autofix(cfg, iss) or []
        except Exception as ex:
            _log(log, "autofix: %s" % str(ex)[:100])
        if progress:
            progress("controller", 0.5 * ps, "проход %d: замечаний %d, исправлено %d" % (ps, n_before, len(done) + len(f1)))
        if not iss and not f1:
            break
    _fix_validate(cfg, style, log)
    try:
        left = E.analyze(cfg)
    except Exception:
        left = []
    return [_iss_text(x) for x in left]


# ------------------------------------------------------------------ агенты
def _writer(cfg, style, topic, claude, lang, log):
    """Сценарист: раскадровка. Заполняет пожелания (note_*), а пустые тексты пишет сам. Тексты пользователя не меняет."""
    sc = cfg.get("scenes", [])
    if claude is None or not sc:
        return "оффлайн: описания по правилам"
    spec = []
    for i, s in enumerate(sc):
        spec.append("%d | %.1f с | текст: %s" % (i + 1, float(s.get("dur", 4)), s.get("text", "") or "(пусто, напиши сам)"))
    sysm = ("Ты сценарист-раскадровщик вертикального ролика (%s). Для каждой сцены коротко опиши: frame (что в кадре: персонаж, действие, фон, реквизит), "
            "camera (зум/толчок/удар), sound (звуки и музыка). Если текст пуст, напиши фразу (text) на языке %s по длине сцены (~2.5 слова в секунду). "
            'Верни ТОЛЬКО JSON {"scenes":[{"i":1,"frame":"","camera":"","sound":"","text":""}]}.') % (STYLE_LABELS.get(style, style), lang)
    js = _jparse(claude(sysm, "Тема: %s\n%s" % (topic, "\n".join(spec))))
    got = 0
    for it in (js or {}).get("scenes", []):
        try:
            i = int(it.get("i")) - 1
        except Exception:
            continue
        if not (0 <= i < len(sc)):
            continue
        s = sc[i]
        for fld in ("frame", "camera", "sound"):
            v = str(it.get(fld, "")).strip()
            if v and not s.get("note_" + fld):
                s["note_" + fld] = v
        if not (s.get("text") or "").strip() and str(it.get("text", "")).strip():
            s["text"] = str(it["text"]).strip()
        got += 1
    if not got:
        raise RuntimeError("пустой ответ")
    return "раскадровка: %d сцен" % got


def _director_call(style, topic, lang, cfg, i, claude, note):
    """в потоке: только обращение к ИИ и разбор JSON (без изменения cfg)"""
    sc = cfg["scenes"]
    s = sc[i]
    if style == "animal":
        sysm = _animal_system(topic, lang)
    elif style == "stick":
        sysm = _stick_system(topic, lang)
    else:
        sysm = _cartoon_system(style, topic, lang)
    base = {k: v for k, v in s.items() if not k.startswith("note_")}
    usr = ("Сцена %d из %d, длительность %.1f с.\nТекст озвучки (не показывать на экране): %s\nПожелания: %s\n"
           "Предыдущая сцена: %s\nСледующая сцена: %s\nПерсонажи ролика: %s\nТекущий черновик сцены (улучши, не копируй слепо): %s") % (
        i + 1, len(sc), float(s.get("dur", 4)), s.get("text", ""), note or "нет",
        _scene_brief(sc[i - 1] if i > 0 else None), _scene_brief(sc[i + 1] if i + 1 < len(sc) else None),
        json.dumps(cfg.get("chars", cfg.get("animals", {})), ensure_ascii=False)[:1500], json.dumps(base, ensure_ascii=False, default=list)[:3500])
    last = None
    for attempt in (1, 2):                               # одна повторная попытка
        try:
            js = _jparse(claude(sysm, usr))
            if isinstance(js, dict):
                scn = js.get("scene") if isinstance(js.get("scene"), dict) else js
                if scn and (scn.get("actors") is not None or scn.get("stick") is not None or scn.get("bg") or scn.get("animals") is not None or scn.get("view")):
                    return {"scene": scn, "chars": js.get("chars") or {}, "animals": js.get("animals") or {}}
            last = RuntimeError("ответ не похож на сцену")
        except Exception as ex:
            last = ex
    raise last or RuntimeError("нет ответа")


KEEP_KEYS = ("id", "dur", "text", "voice_a", "voice_b", "fixed", "note_frame", "note_camera", "note_sound")


def _merge_scene(cfg, style, i, res):
    E = _eng_for(style)
    old = cfg["scenes"][i]
    new = dict(res["scene"])
    for k in KEEP_KEYS:
        if k in old:
            new[k] = old[k]
    wrap = {"title": cfg.get("title", ""), "scenes": [new]}
    if style == "animal":
        wrap["animals"] = dict(cfg.get("animals", {}))
        wrap["animals"].update(res.get("animals") or {})
    else:
        wrap["style"] = style
        wrap["size"] = cfg.get("size", [720, 1280])
        wrap["fps"] = cfg.get("fps", 30)
        wrap["chars"] = dict(cfg.get("chars", {}))
        wrap["chars"].update(res.get("chars") or {})
    c2, rep = E.validate(wrap)
    if not c2.get("scenes"):
        raise RuntimeError("после проверки сцена пуста")
    sn = c2["scenes"][0]
    for k in KEEP_KEYS:
        if k in old:
            sn[k] = old[k]
    cfg["scenes"][i] = sn
    if style == "animal":
        cfg.setdefault("animals", {}).update(c2.get("animals", {}))
    else:
        cfg.setdefault("chars", {}).update(c2.get("chars", {}))
    return rep


def _offline_director(cfg, style, topic, i, note):
    """оффлайн-режиссёр: перерисовывает сцену только если есть пожелание пользователя; иначе оставляет план как есть"""
    if not note:
        return False
    s = cfg["scenes"][i]
    E = _eng_for(style)
    txt = (note + " " + s.get("text", "")).strip()
    if style == "animal":
        c2 = E.plan_offline(txt, topic)
    else:
        c2 = E.plan_offline(topic, txt, [[0.0, float(s.get("dur", 4))]], style)
    if not c2 or not c2.get("scenes"):
        return False
    sn = c2["scenes"][0]
    for k in KEEP_KEYS:
        if k in s:
            sn[k] = s[k]
    cfg["scenes"][i] = sn
    return True


def _sound(cfg, style, claude, log, lang):
    """Звуковик: настроение музыки и события. Только допустимые теги, времена внутри сцены."""
    a = _allowed()
    tags = a["sfx"]
    sc = cfg.get("scenes", [])
    src = "claude" if claude is not None else "правила"
    plan = {}
    if claude is not None and sc and style != "animal":
        try:
            spec = "\n".join("%d | %.1f с | %s | %s" % (i + 1, float(s.get("dur", 4)), s.get("text", "")[:100], describe_scene(cfg, i, style)["frame"][:120]) for i, s in enumerate(sc))
            sysm = ("Ты звукорежиссёр. Для каждой сцены выбери mood (%s) и 0-4 звуковых события {t, sfx} из списка: %s. t в секундах от начала сцены, внутри длительности. "
                    'Верни ТОЛЬКО JSON {"scenes":[{"i":1,"mood":"calm","events":[{"t":0.2,"sfx":"whoosh"}]}]}.') % (", ".join(MOODS), ", ".join(tags))
            js = _jparse(claude(sysm, spec))
            for it in (js or {}).get("scenes", []):
                plan[int(it["i"]) - 1] = it
        except Exception as ex:
            _log(log, "Звуковик: Claude не ответил (%s), работаю по правилам" % str(ex)[:60])
            src = "правила"
    KW = [("телефон|phone|уведом|сообщен", "ping"), ("молот|удар|гвозд", "hammer"), ("будильник|alarm", "alarm"), ("часы|время|tick", "tick"),
          ("треск|лома|crack", "crack"), ("сердц", "heart"), ("зева|сон|спит", "yawn"), ("шаг|иду|идёт|марш", "step"), ("ура|успех|получилось", "sparkle")]
    MOOD_KW = [("опас|страх|тревож|ночь|ночью|проблем|вред|ломае", "tense"), ("груст|одинок|потер", "sad"), ("смешн|шутк|ха-ха", "funny"),
               ("утро|солнц|радост|успех|отлично", "bright"), ("тепл|дом|семь|уют", "warm")]
    for i, s in enumerate(sc):
        dur = float(s.get("dur", 4))
        p = plan.get(i) or {}
        txt = (s.get("text", "") + " " + _note_of(s)).lower()
        mood = p.get("mood") if p.get("mood") in MOODS else None
        if not mood:
            mood = s.get("mood") if s.get("mood") in MOODS else None
        if not mood:
            mood = "calm"
            for pat, m in MOOD_KW:
                if re.search(pat, txt):
                    mood = m
                    break
        evs = []
        for e in (p.get("events") or []):
            try:
                t = float(e.get("t", 0))
                tag = e.get("sfx") or e.get("tag")
            except Exception:
                continue
            if tag in tags and 0 <= t <= dur - 0.05:
                evs.append({"t": round(t, 2), "sfx": tag})
        if style == "animal":
            s["mood"] = mood
            s.setdefault("sfx", [])
            if i and not s.get("transition"):
                s["transition"] = "flash"
            continue
        have = [e for e in (s.get("events") or []) if isinstance(e, dict) and e.get("sfx") in tags and 0 <= float(e.get("t", 0)) <= dur - 0.05]
        if not evs and not have:
            if i > 0:
                evs.append({"t": 0.05, "sfx": "whoosh" if "whoosh" in tags else tags[0]})
            for pat, tg in KW:
                if tg in tags and re.search(pat, txt):
                    evs.append({"t": round(min(dur * 0.4, dur - 0.2), 2), "sfx": tg})
                    break
        merged = have + [e for e in evs if not any(abs(e["t"] - h["t"]) < 0.08 and e["sfx"] == h["sfx"] for h in have)]
        s["events"] = sorted(merged, key=lambda e: e["t"])[:6]
        s["mood"] = mood
    return "звуки и музыка расставлены (%s)" % src


def run_agents(cfg, roles, key, claude, log=print, progress=None, style=None, topic="", segments=None, workers=4, lang=None):
    """Многоагентный конвейер. roles: подмножество {'writer','directors','controller','sound'}.
    progress(role, frac 0..1, text). Возвращает (cfg, report) где report = {"status":{role:text}, "issues":[...]}.
    Без key (или без claude) все роли работают оффлайн."""
    style = style or (cfg.get("studio") or {}).get("style") or detect_style(cfg)
    topic = topic or (cfg.get("studio") or {}).get("topic") or cfg.get("title", "")
    lang = lang or (cfg.get("studio") or {}).get("lang") or "Русский"
    cl = claude if (key and claude) else None
    roles = set(roles or [])
    rep = {"status": {}, "issues": []}

    def pr(role, f, msg):
        try:
            if progress:
                progress(role, f, msg)
        except Exception:
            pass
        _log(log, "[%s] %s" % (dict(AGENT_ROLES).get(role, role), msg))

    _fix_validate(cfg, style, log)
    if "writer" in roles:
        pr("writer", 0.05, "пишу раскадровку" + ("" if cl else " (оффлайн)"))
        try:
            msg = _writer(cfg, style, topic, cl, lang, log)
        except Exception as ex:
            msg = "оффлайн (%s)" % str(ex)[:60]
        rep["status"]["writer"] = msg
        pr("writer", 1.0, msg)
    if "directors" in roles:
        n = len(cfg.get("scenes", []))
        pr("directors", 0.0, "режиссёров: %d сцен, потоков: %d" % (n, min(workers, max(1, n))) + ("" if cl else " (оффлайн)"))
        done = [0]
        lock = threading.Lock()
        snap = copy.deepcopy(cfg)                       # потоки читают снимок, cfg меняется только в основном потоке
        failed = []

        def job(i):
            note = _note_of(snap["scenes"][i])
            if cl is None:
                return i, None, note
            try:
                return i, _director_call(style, topic, lang, snap, i, cl, note), note
            except Exception as ex:
                return i, ex, note

        results = {}
        with ThreadPoolExecutor(max_workers=max(1, min(int(workers), 4, max(1, n)))) as ex:
            futs = [ex.submit(job, i) for i in range(n)]
            for f in futs:
                i, res, note = f.result()
                results[i] = (res, note)
                with lock:
                    done[0] += 1
                pr("directors", done[0] / float(max(1, n)), "сцена %d из %d" % (i + 1, n))
        for i in range(n):
            res, note = results[i]
            ok = False
            if isinstance(res, dict):
                try:
                    _merge_scene(cfg, style, i, res)
                    ok = True
                except Exception as e2:
                    _log(log, "режиссёр сцены %d: ответ не прошёл проверку (%s)" % (i + 1, str(e2)[:60]))
            if not ok:
                if cl is not None:
                    failed.append(i + 1)
                try:
                    _offline_director(cfg, style, topic, i, note)
                except Exception as e3:
                    _log(log, "оффлайн-режиссёр сцены %d: %s" % (i + 1, str(e3)[:60]))
        for i in range(n):          # сцены с ИИ-картинкой (шаг 2в): картинка и пустая сцена без героев остаются как были
            o = snap["scenes"][i]
            if str(o.get("bg", "")).startswith("file:") and "ai_frames_" in str(o.get("bg", "")):
                for k in ("bg", "bg_opt", "grade_amount"):
                    if k in o:
                        cfg["scenes"][i][k] = o[k]
                cfg["scenes"][i]["actors"], cfg["scenes"][i]["props"] = [], []
        rep["status"]["directors"] = "готово: %d сцен%s" % (n, ("; оффлайн-замена в сценах %s" % failed) if failed else "")
        pr("directors", 1.0, rep["status"]["directors"])
    if "sound" in roles:
        pr("sound", 0.1, "подбираю звуки и музыку")
        try:
            msg = _sound(cfg, style, cl, log, lang)
        except Exception as ex:
            msg = "ошибка: %s" % str(ex)[:80]
        rep["status"]["sound"] = msg
        pr("sound", 1.0, msg)
    if "controller" in roles or roles:
        # контролёр всегда замыкает цепочку, если выбрана хоть какая-то роль (сам сценарий не должен ломаться)
        if "controller" in roles:
            pr("controller", 0.0, "проверяю сцены")
        left = _controller(cfg, style, log, progress if "controller" in roles else None)
        rep["issues"] = left
        if "controller" in roles:
            rep["status"]["controller"] = "осталось замечаний: %d" % len(left) if left else "дефектов не найдено"
            pr("controller", 1.0, rep["status"]["controller"])
    return cfg, rep


# ------------------------------------------------------------------ предпросмотр и рендер
def preview_sheet(cfg, style, out_png, per=2, cols=6, size=(180, 320)):
    E = _eng_for(style)
    if E is None:
        raise RuntimeError("Движок не загрузился")
    d = os.path.dirname(os.path.abspath(out_png))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    E.preview(cfg, out_png, per=per, cols=cols, size=size)
    return out_png


def _cut_voice(src, dst, t0, dur, ffmpeg):
    cmd = [ffmpeg, "-y", "-v", "error", "-ss", "%.3f" % t0, "-t", "%.3f" % dur, "-i", src, "-ac", "1", "-ar", "44100", dst]
    fl = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=fl)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode("utf-8", "replace")[-200:])
    return dst


def render_video(cfg, style, out_mp4, voice_file=None, ffmpeg="ffmpeg", w=720, h=1280, fps=30, log=print, only=None, check=None):
    """Рендер в mp4. Возвращает {"out","dur","problems":[...]}.
    Мультфильм/инфографика: cartoon2d.render(voice_file=...).
    Мир животных: animal2d.render без своей озвучки (сцены fixed по фразам), затем voice_tools.mix_voice_over."""
    style = style_key(style) if style in STYLE_LABELS or style in STYLE_LABELS.values() else detect_style(cfg)
    E = _eng_for(style)
    if E is None:
        raise RuntimeError("Движок стиля «%s» не загрузился" % STYLE_LABELS.get(style, style))
    d = os.path.dirname(os.path.abspath(out_mp4))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    vf = voice_file if (voice_file and os.path.isfile(voice_file)) else None
    if style == "animal":
        res = E.render(cfg, out_mp4, w, h, fps, ffmpeg=ffmpeg, voice=None, voice_fn=None, log=log, check=check, only=only)
        if vf and VT:
            tmpd = tempfile.mkdtemp(prefix="nbs_studio_")
            try:
                src = vf
                if only:
                    durs = res.get("durs") or []
                    allc = [float(s.get("dur", 0)) for s in cfg.get("scenes", [])]
                    t0 = sum(allc[:min(only)]) if allc else 0.0
                    src = _cut_voice(vf, os.path.join(tmpd, "part.wav"), t0, sum(durs) + 0.2, ffmpeg)
                VT.mix_voice_over(out_mp4, src, out_mp4, ffmpeg)
                _log(log, "озвучка подмешана в ролик")
            finally:
                shutil.rmtree(tmpd, ignore_errors=True)
        try:
            problems = list(E.post_check(out_mp4, ffmpeg, cfg, expect_voice=bool(vf)) or [])
        except Exception as ex:
            problems = ["проверка видео не удалась: %s" % str(ex)[:80]]
    else:
        res = E.render(cfg, out_mp4, W_out=w, H_out=h, fps=fps, ffmpeg=ffmpeg, voice_file=vf, log=log, check=check, only=only)
        try:
            problems = list(E.post_check(out_mp4, ffmpeg, cfg) or [])
        except Exception as ex:
            problems = ["проверка видео не удалась: %s" % str(ex)[:80]]
    return {"out": out_mp4, "dur": (res or {}).get("dur", 0.0), "problems": [str(x) for x in problems]}


def sample_cfg(name):
    """name: 'phone' | 'bridge' -> (cfg, style, voice_file or None) из cartoon2d.sample_*"""
    C2 = engine("cartoon2d")
    if C2 is None:
        raise RuntimeError("Модуль cartoon2d не загрузился")
    fn = getattr(C2, "sample_phone_sleep" if name == "phone" else "sample_bridge")
    cfg = fn()
    vf = cfg.get("voice_file")
    return cfg, cfg.get("style", "cartoon"), (vf if vf and os.path.isfile(str(vf)) else None)
