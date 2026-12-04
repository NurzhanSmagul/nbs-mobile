# -*- coding: utf-8 -*-
"""NBS PREMIUM v4.7: ядро мультяшного 2D-движка «cartoon» (стили «cartoon» и «infographic»).
Данные ролика - обычный JSON (cfg); код от ИИ никогда не выполняется: ИИ отдаёт только JSON, он проходит validate().
Зависит от модулей: cartoon_chars (персонажи), cartoon_world (фоны), cartoon_fx (реквизит/эффекты/грейд).
Если какого-то модуля нет - работают простые запасные рисовалки, чтобы движок не падал (качество ниже).
Python 3.8+, только PIL / numpy / stdlib; ffmpeg - внешняя команда."""
import copy
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import flat2d as F          # звуковые помощники, шрифты, чтение wav  # noqa: E402

try:
    import animal2d as _AN  # sx(tag) - короткие звуки
except Exception:           # pragma: no cover
    _AN = None

SR = F.SR

# =====================================================================  ПОДКЛЮЧЕНИЕ МОДУЛЕЙ A/B/C (лениво, с повтором)
_M = {}
_MODS = {"CH": "cartoon_chars", "WO": "cartoon_world", "FX": "cartoon_fx", "SW": "stick_world"}


def _mod(key):
    m = _M.get(key)
    if m is None:
        try:
            m = __import__(_MODS[key])
            _M[key] = m
        except Exception:
            m = False       # повторим при следующем обращении, только если файл появился
            if not os.path.exists(os.path.join(HERE, _MODS[key] + ".py")) and _MODS[key] not in sys.modules:
                return None
            return None
    return m or None


def modules_status():
    """{'cartoon_chars': True/False, ...} - какие модули подключены"""
    return dict((v, bool(_mod(k))) for k, v in _MODS.items())


_DEF_BG = ["bedroom_night", "bedroom_morning", "bedroom_warm", "room_dark", "bridge_day", "bridge_golden", "bridge_deck_close", "street_cobble_day",
           "river_day", "park_golden", "aerial_town_day", "sky_clouds", "infographic_navy", "infographic_dark_red", "infographic_warm", "plain_gradient"]
_DEF_PROPS = ["phone", "alarm_clock", "wall_clock", "clock_face", "battery_flask", "brain", "eye", "moon", "sun_burst", "blue_waves", "toggle", "send_plane",
              "notification_card", "sign", "hammer", "chain", "bolt", "planks", "boots", "thought_bubble", "icon_zzz", "arrow", "question_mark", "stars_row", "tooltip_icon"]
_DEF_FX = ["sparks", "dust", "stars", "rings", "splash", "rust_crumbs", "rays", "zzz", "flash", "confetti", "sweat", "shake_lines", "glow_pulse"]
_DEF_GRADES = ["night", "day", "warm", "golden", "gray", "cold_blue", "red_alert"]
_DEF_EXPR = ["neutral", "stern", "smirk", "grin", "laugh", "nervous", "shock", "relief", "sleepy", "red_eyes", "yawn", "whistle", "smile_closed", "dazed",
             "pained", "worried", "surprised_ok"]
_DEF_POSES = ["stand", "walk", "march", "run", "sit", "lie_phone", "hold_phone", "point", "hammer", "yawn_stretch", "shuffle_old", "wave", "shrug", "think",
              "bed_sit", "hands_up"]

SFX_TAGS = ["step", "thud", "whoosh", "ding", "click", "buzz", "crack", "ping", "riser", "drain", "yawn", "alarm", "hammer", "sparkle", "tick", "pop",
            "boing", "heart", "swipe"]
MOODS = ["calm", "tense", "bright", "sad", "funny", "warm"]
TRANSITIONS = ["cut", "flash", "swipe", "dissolve", "iris"]
_TRN_LEN = {"flash": .3, "swipe": .3, "dissolve": .4, "iris": .45}
STEP_ACTS = ("walk", "march", "run", "shuffle_old")
BASE_H = 1280.0


def bg_names():
    m = _mod("WO")
    v = getattr(m, "BG_NAMES", None) if m else None
    r = list(v) if v else list(_DEF_BG)
    sw = _mod("SW")
    if sw:
        r += [n for n in sw.BG_NAMES if n not in r]
    return r


def _clean_stick(k):
    """стикмен-сцена: только безопасные JSON-значения, лимиты на число фигур"""
    import json as _j
    try:
        k = _j.loads(_j.dumps(k, default=str))
    except Exception:
        return {}
    out = {}
    if isinstance(k.get("cast"), list):
        out["cast"] = [c for c in k["cast"] if isinstance(c, dict)][:12]
    if isinstance(k.get("crowd"), dict):
        cr = dict(k["crowd"])
        cr["n"] = int(max(0, min(140, _f(cr.get("n"), 30))))
        out["crowd"] = cr
    if isinstance(k.get("items"), list):
        out["items"] = [c for c in k["items"] if isinstance(c, dict)][:14]
    if isinstance(k.get("card"), dict):
        out["card"] = k["card"]
    if isinstance(k.get("events"), list):
        out["events"] = [e for e in k["events"] if isinstance(e, dict) and "t" in e][:14]
    if isinstance(k.get("light"), dict):
        out["light"] = k["light"]
    return out


def prop_kinds():
    m = _mod("FX")
    v = getattr(m, "PROP_KINDS", None) if m else None
    return list(v) if v else list(_DEF_PROPS)


def fx_kinds():
    m = _mod("FX")
    v = getattr(m, "FX_KINDS", None) if m else None
    return list(v) if v else list(_DEF_FX)


def grade_names():
    m = _mod("FX")
    v = getattr(m, "GRADES", None) if m else None
    return list(v) if v else list(_DEF_GRADES)


def expressions():
    m = _mod("CH")
    v = getattr(m, "EXPRESSIONS", None) if m else None
    return list(v) if v else list(_DEF_EXPR)


def poses():
    m = _mod("CH")
    v = getattr(m, "POSES", None) if m else None
    return list(v) if v else list(_DEF_POSES)


def char_options():
    m = _mod("CH")
    try:
        return dict(m.list_options()) if m else {}
    except Exception:
        return {}


_SYN = {
    "expr": {"angry": "stern", "happy": "grin", "sad": "pained", "scared": "shock", "afraid": "nervous", "tired": "sleepy", "smile": "smile_closed",
             "surprise": "surprised_ok", "surprised": "surprised_ok", "laughing": "laugh", "calm": "neutral", "serious": "stern", "worry": "worried",
             "sweat": "nervous", "evil": "smirk", "proud": "smile_closed", "joy": "grin", "bored": "sleepy", "ok": "smile_closed", "pain": "pained"},
    "pose": {"walking": "walk", "running": "run", "sitting": "sit", "idle": "stand", "standing": "stand", "talk": "stand", "speak": "stand", "lying": "lie_phone",
             "sleep": "lie_phone", "bed": "bed_sit", "phone": "hold_phone", "hit": "hammer", "hammering": "hammer", "stretch": "yawn_stretch", "old": "shuffle_old",
             "greet": "wave", "hello": "wave", "thinking": "think", "raise": "hands_up", "marching": "march", "yawning": "yawn_stretch"},
    "prop": {"clock": "wall_clock", "watch": "clock_face", "smartphone": "phone", "mobile": "phone", "battery": "battery_flask", "flask": "battery_flask",
             "alarm": "alarm_clock", "eyeball": "eye", "sunburst": "sun_burst", "sun": "sun_burst", "wifi": "blue_waves", "waves": "blue_waves",
             "plane": "send_plane", "message": "notification_card", "notification": "notification_card", "zzz": "icon_zzz", "sleep": "icon_zzz",
             "board": "sign", "tablet": "sign", "plaque": "sign", "nail": "bolt", "screw": "bolt", "boot": "boots", "shoes": "boots", "bubble": "thought_bubble",
             "star": "stars_row", "stars": "stars_row", "question": "question_mark", "?": "question_mark", "melatonin": "battery_flask", "bridge_chain": "chain"},
    "fx": {"spark": "sparks", "sparkle": "stars", "smoke": "dust", "explosion": "flash", "white": "flash", "blue_light": "glow_pulse", "crumbs": "rust_crumbs",
           "snow": "confetti", "sleep": "zzz", "star": "stars", "ring": "rings", "sweatdrop": "sweat", "shake": "shake_lines"},
    "bg": {"bedroom": "bedroom_night", "bridge": "bridge_day", "street": "street_cobble_day", "river": "river_day", "park": "park_golden", "sky": "sky_clouds",
           "town": "aerial_town_day", "night": "bedroom_night", "info": "infographic_navy", "infographic": "infographic_navy", "gradient": "plain_gradient",
           "room": "room_dark", "morning": "bedroom_morning", "sunset": "bridge_golden", "city": "aerial_town_day", "plain": "plain_gradient"},
    "grade": {"blue": "cold_blue", "cold": "cold_blue", "red": "red_alert", "sunset": "golden", "gold": "golden", "grey": "gray", "dark": "night", "sun": "day",
              "none": "day", "neutral": "day"},
    "sfx": {"clack": "click", "knock": "thud", "bang": "thud", "boom": "thud", "bell": "ding", "beep": "ping", "swoosh": "whoosh", "wind": "whoosh", "bolt": "crack",
            "snap": "crack", "hit": "hammer", "yawning": "yawn", "chime": "sparkle", "boing": "boing", "creak": "riser", "heartbeat": "heart", "footstep": "step",
            "ring": "alarm", "tickle": "tick", "click": "click"},
}


def _near(v, names, kind, default=None):
    """ближайшее допустимое имя; (имя, точно?)"""
    if isinstance(v, str):
        low = v.strip().lower().replace(" ", "_").replace("-", "_")
    else:
        return default, False
    if v in names:
        return v, True
    if low in names:
        return low, False
    syn = _SYN.get(kind, {})
    if low in syn and syn[low] in names:
        return syn[low], False
    for key, tgt in syn.items():
        if key in low and tgt in names:
            return tgt, False
    cand = difflib.get_close_matches(low, names, n=1, cutoff=.55)
    if cand:
        return cand[0], False
    for n in names:
        if low and (low in n or n in low):
            return n, False
    return default, False


# =====================================================================  СТИЛИ
_NOTES_COMMON = (
    "ПРАВИЛА (уроки роликов «Мост, который сломали шагом» и «Телефон перед сном»):\n"
    "1. Формат 720x1280, вертикаль, все координаты 0..1 (x слева направо, y сверху вниз; y актёра = ноги). Субтитров и текста речи в кадре НЕТ - только инфографика/интерфейс/числа.\n"
    "2. Одна сцена = одна мысль = одна фраза/группа фраз озвучки. Резать на границах фраз (там тайминг точный). Сцена не короче 1.2 с; новая картинка/ракурс минимум раз в 6-8 секунд.\n"
    "3. Хук 0-3 с: самый сильный кадр, сразу действие или вопрос; камера на хуке - быстрый наезд или удар (punch).\n"
    "4. Каждый герой в кадре имеет мимику: expr = список смен [[t,'имя'],...], смена приходит за 1-3 кадра ДО слова/звука (движок сам вставляет моргание 4 кадра на смене). Моргание само: 0.5-2.3 с.\n"
    "5. Удары и события: событие = точная секунда (events) + эффект (fx) + кик камеры (cam.kicks) + при необходимости белая вспышка 3 кадра (fx flash). Перед сильным ударом - 0.2-0.4 с тишины и почти-замирания.\n"
    "6. Камера всегда живая: zoom [1.0, 1.05..1.08] за сцену (наезд к точке интереса cx,cy); на акценте punch 0.06-0.10; крупно -> отъезд на смене мысли.\n"
    "7. Цветовая драматургия: ночь/тревога - холодный синий, контраст; утро после бессонницы - серо-жёлтое; решение/облегчение - тёплый янтарь; финал - мягкий ночной синий с тёплой лампой. Смена настроения = смена grade/bg (shift).\n"
    "8. Герои, которые не говорят в кадре, не открывают рот (только эмоции: зевок, 'о', улыбка). Если talk=true - рот движется от огибающей голоса.\n"
    "9. Звуки (events.sfx): step, thud, whoosh, ding, click, buzz, crack, ping, riser, drain, yawn, alarm, hammer, sparkle, tick, pop, boing, heart, swipe. Шаги колонны движок ставит сам по rate.\n"
    "10. Не перегружай кадр: не больше 3 актёров, 4 реквизитов и 3 эффектов одновременно. Последний кадр ролика не чёрный и не белый.\n"
    "ФОРМАТ ОТВЕТА: ТОЛЬКО JSON без пояснений. Сцена: {\"id\":1,\"dur\":4.0,\"text\":\"...\",\"voice_a\":0.0,\"voice_b\":3.9,\"bg\":\"имя\",\"bg_opt\":{},\"grade\":\"имя\",\"mood\":\"calm|tense|bright|sad|funny|warm\","
    "\"actors\":[{\"char\":\"ключ\",\"x0\":.5,\"y0\":.95,\"x1\":.5,\"y1\":.95,\"size\":900,\"act\":\"stand\",\"expr\":[[0,\"neutral\"],[2.1,\"shock\"]],\"look\":0,\"facing\":1,\"talk\":false,\"rate\":2.0}],"
    "\"props\":[{\"kind\":\"phone\",\"x\":.5,\"y\":.6,\"size\":500,\"opt\":{},\"keys\":[[t,{\"x\":.5,\"size\":600,\"opt\":{}}]],\"z\":5}],"
    "\"fx\":[{\"kind\":\"sparks\",\"t\":3.6,\"dur\":1,\"x\":.5,\"y\":.5,\"amp\":1}],"
    "\"cam\":{\"zoom\":[1.0,1.06],\"cx\":.5,\"cy\":.5,\"keys\":[[t,zoom,cx,cy]],\"kicks\":[{\"t\":3.6,\"amp\":1}],\"punch\":[{\"t\":4.9,\"amp\":.08}],\"dutch\":0,\"blur_bg\":0},"
    "\"events\":[{\"t\":3.6,\"sfx\":\"crack\"}],\"transition\":\"cut|flash|swipe|dissolve|iris\"}. Верхний уровень: {\"title\":\"\",\"style\":\"\",\"chars\":{ключ:look},\"scenes\":[...]}."
)

STYLES = {
    "cartoon": {
        "title": "Мультфильм-история",
        "grade": "day", "default_bg": "street_cobble_day", "ink": "#241726", "transition": "cut",
        "camera": {"zoom": [1.0, 1.06], "kick_px": 3, "punch": .08},
        "chars_default": ["hero"],
        "director_notes": (
            "Ты режиссёр мультяшных 2D-историй для Shorts: плоские персонажи (голова-яйцо, сливовая обводка, руки-точки) в тун-мире. Тебе дают тему, текст озвучки по фразам с таймингами и списки допустимых имён.\n"
            "Сцена в этом стиле: фон (bg) + 1-3 персонажа с мимикой + 1-3 реквизита по смыслу + эффекты на ударах. Характер = look (кожа, волосы, одежда, шапка, усы, борода, очки, трость, build, age).\n"
            "Примеры эталонов. «Мост»: S1 колонна солдат идёт (march, rate 2.0, шаги каждые 0.5 с, мост дрожит с 4.4 с, у офицера nervous с 5.0 с); S2 солдат свистит (expr whistle только на нотах, между нотами smirk, к концу nervous); "
            "S3 крупный болт: нарастание скрипа, ТИШИНА 3.3-3.6, щелчок на 3.6 (flash 3 кадра, sparks, кик камеры, цепь рвётся, доска падает); S4 офицер с молотком: удары на 1.8/2.7/3.6 (sparks + hammer + кик), поворот к зрителю и довольная улыбка. "
            "«Телефон перед сном»: S1 ночь, крупно часы 00:07->00:08, синий свет телефона (glow), героя 'зависшего' (red_eyes) на словах-вопросе отъезд камеры, на призыве вздрагивает; S2 инфографика (глаз, волны света, мозг, колба с процентами 100->0 и красная вспышка); "
            "S3 серое утро, будильник, герой стареет (age 0->1, трость, борода) и зевает; S4 решение: крупно телефон, переключатель ON, комната меняет палитру на тёплую (shift) и герой расслабляется; S5 призыв: самолётик к другу, часы с вопросом.\n"
            "Выбор позы: stand/walk/march/run/sit/lie_phone/hold_phone/point/hammer/yawn_stretch/shuffle_old/wave/shrug/think/bed_sit/hands_up. Герой крупно size 800-1000, второй план 500-650.\n"
            + _NOTES_COMMON)},
    "stick": {
        "title": "Стикмен-хроника",
        "grade": "day", "default_bg": "staff_corridor", "ink": "#2b211e", "transition": "cut",
        "camera": {"zoom": [1.0, 1.04], "kick_px": 3, "punch": .05},
        "chars_default": [],
        "director_notes": "Стиль «Стикмен-хроника»: рисованные стикмены (круглая голова, тонкие линии), закатные и ночные фоны, толпа зомби, карточки-инфографика на кремовом фоне, подписи по одному слову. Сцена описывается полем stick (см. формат)."},
    "infographic": {
        "title": "Инфографика-ролик",
        "grade": "night", "default_bg": "infographic_navy", "ink": "#241726", "transition": "swipe",
        "camera": {"zoom": [1.0, 1.05], "kick_px": 3, "punch": .06},
        "chars_default": [],
        "director_notes": (
            "Ты режиссёр инфографических роликов: тёмный фон (infographic_navy / infographic_dark_red / infographic_warm), крупный реквизит-символ в центре (brain, eye, battery_flask, wall_clock, clock_face, phone, moon, sun_burst, toggle, arrow, question_mark) "
            "и анимация через keys: цифры (opt.pct, opt.time), заполнение колбы, волны к цели, вспышка при событии. Персонаж - по желанию, маленький, сбоку.\n"
            "Одна сцена - один символ и одно число/событие. Крупный план -> следующий символ, смена на границах фраз (transition swipe/flash). Цвет: синий = спокойно/ночь, красный = опасность/потеря, янтарный = решение/польза.\n"
            "Из «Телефона перед сном» S2: глаз крупно -> волны света к мозгу -> мозг 'просыпается' (sun_burst + alarm_clock) -> колба 'Мелатонин' pct 100->0 за 4 секунды (keys по opt.pct) -> красная вспышка + кик камеры 7 кадров.\n"
            + _NOTES_COMMON)},
}


# =====================================================================  ВСПОМОГАТЕЛЬНОЕ
def _f(v, default=0.0, lo=None, hi=None):
    try:
        x = float(v)
        if x != x or x in (float("inf"), float("-inf")):
            x = default
    except Exception:
        x = default
    if lo is not None:
        x = max(lo, x)
    if hi is not None:
        x = min(hi, x)
    return x


def _ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _lerp(a, b, k):
    return a + (b - a) * k


def _isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_keys(v):
    return isinstance(v, (list, tuple)) and len(v) > 0 and all(isinstance(p, (list, tuple)) and len(p) >= 2 and _isnum(p[0]) for p in v)


def _track(v, t, dur, default=None):
    """число | [a,b] (линейно за сцену) | [[t,val],...] (плавно для чисел, ступеньки для остального)"""
    if v is None:
        return default
    if _isnum(v) or isinstance(v, (str, bool)):
        return v
    if _is_keys(v):
        ks = sorted(((float(p[0]), p[1]) for p in v), key=lambda p: p[0])
        if t <= ks[0][0]:
            return ks[0][1]
        for i in range(1, len(ks)):
            if t < ks[i][0]:
                a, b = ks[i - 1], ks[i]
                if _isnum(a[1]) and _isnum(b[1]):
                    return _lerp(a[1], b[1], _ease((t - a[0]) / max(1e-6, b[0] - a[0])))
                return a[1]
        return ks[-1][1]
    if isinstance(v, (list, tuple)) and len(v) == 2 and _isnum(v[0]) and _isnum(v[1]):
        return _lerp(v[0], v[1], max(0.0, min(1.0, t / max(1e-6, dur))))
    return default


def _step_track(keys, t, default=None):
    """ступенчатое значение по ключам [[t,val],...]"""
    if not _is_keys(keys):
        return keys if keys is not None else default
    cur = default
    for p in sorted(keys, key=lambda p: p[0]):
        if p[0] <= t + 1e-9:
            cur = p[1]
    return cur if cur is not None else keys[0][1]


def _merge_state(base, keys, t, smooth=True):
    """base - dict (x,y,size,rot,alpha,opt{...}); keys - [[t,{поля}],...]; возвращает состояние в момент t"""
    st = copy.deepcopy(base)
    if not keys:
        return st
    ks = sorted([(float(k[0]), k[1]) for k in keys if isinstance(k, (list, tuple)) and len(k) >= 2 and isinstance(k[1], dict)], key=lambda k: k[0])
    if not ks:
        return st

    def at(i):
        d = copy.deepcopy(base)
        for kk, vv in ks[:i + 1]:
            for f_, x_ in vv.items():
                if f_ == "opt" and isinstance(x_, dict):
                    d.setdefault("opt", {}).update(x_)
                else:
                    d[f_] = x_
        return d
    if t <= ks[0][0]:
        prev = copy.deepcopy(base)
        nxt = at(0)
        t0 = 0.0
        t1 = ks[0][0]
        if t1 <= 1e-6:
            return nxt
    elif t >= ks[-1][0]:
        return at(len(ks) - 1)
    else:
        i = 1
        while i < len(ks) and ks[i][0] <= t:
            i += 1
        prev = at(i - 1)
        nxt = at(i)
        t0, t1 = ks[i - 1][0], ks[i][0]
    k = max(0.0, min(1.0, (t - t0) / max(1e-6, t1 - t0)))
    if smooth:
        k = _ease(k)

    def mix(a, b):
        out = {}
        for key in set(list(a.keys()) + list(b.keys())):
            va, vb = a.get(key), b.get(key)
            if key == "opt":
                out[key] = mix(va or {}, vb or {})
            elif _isnum(va) and _isnum(vb):
                out[key] = _lerp(va, vb, k)
            else:
                out[key] = vb if (k >= 1.0 or (va is None)) else va
        return out
    return mix(prev, nxt)


def _seed(*parts):
    return int(hashlib.md5("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:7], 16)


def _hex(c, default=(35, 19, 20)):
    try:
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def _extract_json(raw):
    """устойчивый разбор JSON из ответа ИИ: ```json``` блоки, текст вокруг, лишние запятые, одинарные кавычки не чиним"""
    raw = (raw or "").strip()
    if not raw:
        return None
    cands = []
    for m in re.finditer(r"```(?:json|JSON)?\s*(.*?)```", raw, re.S):
        cands.append(m.group(1))
    cands.append(raw)
    for c in cands:
        a = c.find("{")
        if a < 0:
            continue
        depth, ins, esc, end = 0, False, False, -1
        for i in range(a, len(c)):
            ch = c[i]
            if ins:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    ins = False
                continue
            if ch == '"':
                ins = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        chunk = c[a:end + 1] if end > 0 else c[a:c.rfind("}") + 1]
        for fix in (lambda s: s, lambda s: re.sub(r",\s*([}\]])", r"\1", s),
                    lambda s: re.sub(r",\s*([}\]])", r"\1", s.replace("\u201c", '"').replace("\u201d", '"'))):
            try:
                d = json.loads(fix(chunk))
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
    return None


# =====================================================================  ЗАПАСНЫЕ РИСОВАЛКИ (если модуль A/B/C ещё не готов)
def _fb_char(look, pose, size_px, facing=1, light=None):
    w = max(8, int(size_px * .4))
    im = Image.new("RGBA", (w, int(size_px)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    skin = _hex(look.get("skin", "#d9a77a") if isinstance(look, dict) else "#d9a77a", (217, 167, 122))
    top = _hex(look.get("top", "#8899aa") if isinstance(look, dict) else "#8899aa", (136, 153, 170))
    pants = _hex(look.get("pants", "#2a3550") if isinstance(look, dict) else "#2a3550", (42, 53, 80))
    hh = int(size_px * .27)
    d.rectangle((w * .3, size_px * .6, w * .7, size_px), fill=pants + (255,))
    d.rounded_rectangle((w * .2, size_px * .3, w * .8, size_px * .65), 12, fill=top + (255,), outline=(36, 23, 38, 255), width=3)
    d.ellipse((w * .5 - hh * .45, size_px * .04, w * .5 + hh * .45, size_px * .04 + hh), fill=skin + (255,), outline=(36, 23, 38, 255), width=3)
    return im


def _fb_bg(name, size=(720, 1280), opt=None, t=0.0):
    w, h = size
    pal = {"night": ((16, 21, 46), (29, 42, 90)), "warm": ((250, 200, 130), (230, 140, 90)), "golden": ((240, 170, 90), (120, 80, 120))}
    low = name or ""
    k = "night" if ("night" in low or "navy" in low or "dark" in low) else ("warm" if ("warm" in low or "morning" in low) else ("golden" if "golden" in low else None))
    c1, c2 = pal.get(k, ((120, 170, 230), (200, 220, 240)))
    a = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(c1)[None, None, :] * (1 - a) + np.array(c2)[None, None, :] * a) * np.ones((1, w, 1))
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def _fb_prop(kind, opt, size_px, t=0.0):
    s = max(8, int(size_px))
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((s * .1, s * .1, s * .9, s * .9), s // 8, fill=(240, 240, 250, 230), outline=(36, 23, 38, 255), width=3)
    d.text((s * .15, s * .4), str(kind)[:8], font=F.font(max(10, s // 6)), fill=(36, 23, 38, 255))
    return im


def _call_char(look, pose, size_px, facing, light):
    m = _mod("CH")
    if m and hasattr(m, "draw_character"):
        return m.draw_character(look, pose, size_px, facing, light)
    return _fb_char(look, pose, size_px, facing, light)


_FILE_BG = {}


def _file_bg(path, size):
    """своя картинка как фон: заполняет кадр по центру (cover), результат кэшируется"""
    key = (path, tuple(size))
    im = _FILE_BG.get(key)
    if im is None:
        src = Image.open(path).convert("RGB")
        W, H = size
        k = max(W / float(src.width), H / float(src.height))
        src = src.resize((max(W, int(round(src.width * k))), max(H, int(round(src.height * k)))), Image.LANCZOS)
        x, y = (src.width - W) // 2, (src.height - H) // 2
        im = src.crop((x, y, x + W, y + H))
        if len(_FILE_BG) > 8:
            _FILE_BG.clear()
        _FILE_BG[key] = im
    return im.copy()


def _call_bg(name, size, opt, t):
    if isinstance(name, str) and name.startswith("file:"):
        try:
            return _file_bg(name[5:], size)
        except Exception:
            name = "plain_gradient"
    sw = _mod("SW")
    if sw and name in sw.BG_NAMES:
        return sw.make_bg(name, size, opt or {}, t)
    m = _mod("WO")
    if m and hasattr(m, "make_bg"):
        return m.make_bg(name, size, opt, t)
    return _fb_bg(name, size, opt, t)


def _call_prop(kind, opt, size_px, t):
    m = _mod("FX")
    if m and hasattr(m, "draw_prop"):
        return m.draw_prop(kind, opt, size_px, t)
    return _fb_prop(kind, opt, size_px, t)


def _call_fx(kind, t, params, size):
    m = _mod("FX")
    if m and hasattr(m, "draw_fx"):
        return m.draw_fx(kind, t, params, size)
    return None


def _call_grade(img, name, amount=1.0, vignette=True):
    m = _mod("FX")
    if m and hasattr(m, "grade"):
        return m.grade(img, name, amount, vignette)
    return img


def _blink(t, seed):
    m = _mod("CH")
    if m and hasattr(m, "blink_at"):
        try:
            return m.blink_at(t, seed)
        except Exception:
            pass
    # свой детерминированный: интервал 0.5-2.3 с, 4 кадра half/shut/shut/half
    fr = 1.0 / 30
    tt = 0.0
    r = np.random.default_rng(seed & 0xffffff)
    for _ in range(400):
        tt += .5 + 1.8 * float(r.random())
        if tt > t + 1:
            break
        u = (t - tt) / fr
        if 0 <= u < 4:
            return (.5, 1.0, 1.0, .5)[int(u)]
    return 0.0


# =====================================================================  ВАЛИДАЦИЯ
def default_look():
    m = _mod("CH")
    d = getattr(m, "LOOK_DEFAULT", None) if m else None
    return copy.deepcopy(d) if isinstance(d, dict) else {"skin": "#d9a77a", "top": "#8899aa", "pants": "#2a3550", "build": "adult", "age": "young"}


def mk_look(**kw):
    """собрать look с учётом формата LOOK_DEFAULT модуля A (hair: dict или строка + hair_color и т.п.)"""
    base = default_look()
    hair_style = kw.pop("hair", None)
    hair_color = kw.pop("hair_color", None)
    for k, v in kw.items():
        base[k] = v
    if hair_style is not None or hair_color is not None:
        cur = base.get("hair")
        if isinstance(cur, dict) or cur is None and "hair_color" not in base:
            h = dict(cur) if isinstance(cur, dict) else {}
            if hair_style is not None:
                h["style"] = hair_style
            if hair_color is not None:
                h["color"] = hair_color
            base["hair"] = h
        else:
            if hair_style is not None:
                base["hair"] = hair_style
            if hair_color is not None:
                base["hair_color"] = hair_color
    return base


def _clean_look(look, issues, key):
    base = default_look()
    if isinstance(look, str):
        look = {"outfit": look}
    if not isinstance(look, dict):
        look = {}
    out = copy.deepcopy(base)
    opts = char_options()
    for k, v in look.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    for k, v in list(out.items()):
        allowed = opts.get(k)
        if isinstance(allowed, (list, tuple, set)) and allowed and isinstance(v, str) and v not in allowed:
            alst = list(allowed)
            nv, _ex = _near(v, alst, "look", None)
            if nv is None:
                nv = base.get(k) if base.get(k) in alst else alst[0]
            issues.append({"scene": 0, "kind": "look", "msg": "персонаж %s: %s=%r заменено на %r" % (key, k, v, nv)})
            out[k] = nv
    return out


def validate(cfg):
    """чинит/обрезает значения, неизвестные имена заменяет ближайшими допустимыми. -> (cfg2, issues)"""
    issues = []
    cfg = copy.deepcopy(cfg) if isinstance(cfg, dict) else {}

    def note(i, kind, msg):
        issues.append({"scene": i, "kind": kind, "msg": msg})
    c = {}
    c["title"] = str(cfg.get("title") or "Ролик")[:120]
    st = cfg.get("style") if cfg.get("style") in STYLES else "cartoon"
    if cfg.get("style") not in STYLES and cfg.get("style"):
        note(0, "style", "стиль %r неизвестен -> cartoon" % cfg.get("style"))
    c["style"] = st
    sz = cfg.get("size") or [720, 1280]
    try:
        w, h = int(sz[0]), int(sz[1])
    except Exception:
        w, h = 720, 1280
    w = int(max(160, min(2160, w))) // 2 * 2
    h = int(max(160, min(3840, h))) // 2 * 2
    c["size"] = [w, h]
    c["fps"] = int(_f(cfg.get("fps"), 30, 10, 60))
    vf = cfg.get("voice_file")
    c["voice_file"] = vf if isinstance(vf, str) and vf else None
    for k in ("voice_id", "lang"):
        if cfg.get(k):
            c[k] = cfg[k]
    if isinstance(cfg.get("stick_chars"), dict):
        c["stick_chars"] = dict(cfg["stick_chars"])
    if cfg.get("captions") or st == "stick":
        c["captions"] = bool(cfg.get("captions", True))
    chars = cfg.get("chars") if isinstance(cfg.get("chars"), dict) else {}
    c["chars"] = {}
    for k, v in chars.items():
        c["chars"][str(k)] = _clean_look(v, issues, k)
    sc_in = cfg.get("scenes") if isinstance(cfg.get("scenes"), list) else []
    sc_in = [s for s in sc_in if isinstance(s, dict)]
    if not sc_in:
        note(0, "scenes", "нет сцен - добавлена пустая")
        sc_in = [{"dur": 3, "bg": STYLES[st]["default_bg"]}]
    BG, PR, FXK, GR, EX, PO = bg_names(), prop_kinds(), fx_kinds(), grade_names(), expressions(), poses()
    scenes = []
    for i, s in enumerate(sc_in):
        n = i + 1
        o = {"id": n}
        o["dur"] = _f(s.get("dur"), 4.0, .5, 90)
        o["text"] = str(s.get("text") or "")
        va, vb = s.get("voice_a"), s.get("voice_b")
        if va is not None and vb is not None and _isnum(va) and _isnum(vb) and vb > va >= 0:
            o["voice_a"], o["voice_b"] = float(va), float(vb)
        else:
            if va is not None or vb is not None:
                note(n, "voice_range", "voice_a/voice_b неверные - убраны")
            o["voice_a"], o["voice_b"] = None, None
        _rb = s.get("bg")
        if isinstance(_rb, str) and _rb.startswith("file:") and os.path.isfile(_rb[5:]):
            bg, ex = _rb, True            # свой фон: картинка пользователя
        else:
            bg, ex = _near(_rb, BG, "bg", STYLES[st]["default_bg"] if STYLES[st]["default_bg"] in BG else BG[0])
        if not ex and s.get("bg"):
            note(n, "bg", "фон %r -> %r" % (s.get("bg"), bg))
        o["bg"] = bg
        o["bg_opt"] = s.get("bg_opt") if isinstance(s.get("bg_opt"), dict) else {}
        if isinstance(s.get("stick"), dict):
            o["stick"] = _clean_stick(s["stick"])
        if s.get("bg_keys") and _is_keys(s.get("bg_keys")):
            o["bg_keys"] = [[float(k[0]), dict(k[1])] for k in s["bg_keys"] if isinstance(k[1], dict)]
        g, ex = _near(s.get("grade"), GR, "grade", STYLES[st]["grade"] if STYLES[st]["grade"] in GR else GR[0])
        if not ex and s.get("grade"):
            note(n, "grade", "грейд %r -> %r" % (s.get("grade"), g))
        o["grade"] = g
        o["grade_amount"] = _f(s.get("grade_amount"), 1.0, 0, 1.5)
        mood = s.get("mood")
        o["mood"] = mood if mood in MOODS else "calm"
        if s.get("light") and isinstance(s["light"], dict):
            o["light"] = s["light"]
        cmx = s.get("color_match")
        if isinstance(cmx, dict) and all(k in cmx for k in ("y", "cb", "cr")):
            try:
                o["color_match"] = {k: [float(cmx[k][0]), max(1.0, float(cmx[k][1]))] for k in ("y", "cb", "cr")}
                o["color_match"]["amt"] = _f(cmx.get("amt"), .7, 0.0, 1.0)
            except Exception:
                pass
        if isinstance(s.get("shift"), dict):
            sh = s["shift"]
            sbg, _e = ((sh.get("bg"), True) if (isinstance(sh.get("bg"), str) and sh["bg"].startswith("file:") and os.path.isfile(sh["bg"][5:]))
                       else _near(sh.get("bg"), BG, "bg", o["bg"]))
            sg, _e = _near(sh.get("grade"), GR, "grade", o["grade"])
            o["shift"] = {"t": _f(sh.get("t"), 0, 0, 90), "dur": _f(sh.get("dur"), .33, .03, 5), "bg": sbg, "bg_opt": sh.get("bg_opt") if isinstance(sh.get("bg_opt"), dict) else {},
                          "grade": sg}
        # актёры
        acts = []
        for a in (s.get("actors") if isinstance(s.get("actors"), list) else []):
            if not isinstance(a, dict):
                continue
            ck = a.get("char")
            if ck not in c["chars"]:
                if c["chars"]:
                    nk = next(iter(c["chars"]))
                    note(n, "actor", "персонаж %r неизвестен -> %r" % (ck, nk))
                    ck = nk
                else:
                    ck = str(ck or "hero")
                    c["chars"][ck] = _clean_look({}, issues, ck)
            b = {"char": ck}
            b["x0"] = _f(a.get("x0", a.get("x")), .5, -1.0, 2.0)
            b["y0"] = _f(a.get("y0", a.get("y")), .95, .2, 1.8)
            b["x1"] = _f(a.get("x1", b["x0"]), b["x0"], -1.0, 2.0)
            b["y1"] = _f(a.get("y1", b["y0"]), b["y0"], .2, 1.8)
            b["size"] = _f(a.get("size"), 800, 80, 2600)
            act, ex = _near(a.get("act", "stand"), PO, "pose", "stand")
            if not ex and a.get("act"):
                note(n, "pose", "поза %r -> %r" % (a.get("act"), act))
            b["act"] = act
            exv = a.get("expr")
            if isinstance(exv, str):
                exv = [[0, exv]]
            ex_out = []
            if _is_keys(exv):
                for p in sorted(exv, key=lambda p: p[0]):
                    nm, ex = _near(p[1], EX, "expr", "neutral")
                    if not ex:
                        note(n, "expr", "выражение %r -> %r" % (p[1], nm))
                    ex_out.append([_f(p[0], 0, 0, 120), nm])
            b["expr"] = ex_out
            for k in ("look", "lean", "tilt", "brow", "arm_l", "arm_r", "phase", "bob", "mouth", "age", "sweat", "blink_off"):
                if k in a and a[k] is not None:
                    b[k] = a[k]
            fc = a.get("facing")
            b["facing"] = (1 if _f(fc, 1) >= 0 else -1) if fc is not None else None
            b["talk"] = bool(a.get("talk"))
            b["rate"] = _f(a.get("rate"), 2.0, .2, 8)
            for k in ("t0", "t1", "step_t0"):
                if k in a and a[k] is not None:
                    b[k] = _f(a[k], 0, 0, 120)
            if a.get("mute"):
                b["mute"] = True
            pr = a.get("prop")
            b["prop"] = pr if pr in ("phone", "hammer", "cane", "rifle") else (None if not pr else None)
            if pr and b["prop"] is None:
                note(n, "prop", "реквизит в руке %r неизвестен - убран" % pr)
            acts.append(b)
        o["actors"] = acts
        # реквизит
        props = []
        for p in (s.get("props") if isinstance(s.get("props"), list) else []):
            if not isinstance(p, dict):
                continue
            kind, ex = _near(p.get("kind"), PR, "prop", None)
            if kind is None:
                note(n, "prop", "реквизит %r неизвестен - убран" % p.get("kind"))
                continue
            if not ex:
                note(n, "prop", "реквизит %r -> %r" % (p.get("kind"), kind))
            q = {"kind": kind, "x": _f(p.get("x"), .5, -1, 2), "y": _f(p.get("y"), .5, -1, 2), "size": _f(p.get("size"), 400, 16, 3000),
                 "opt": p.get("opt") if isinstance(p.get("opt"), dict) else {}, "z": int(_f(p.get("z"), 5, 0, 9))}
            for k in ("rot", "alpha", "t0", "t1"):
                if p.get(k) is not None:
                    q[k] = p[k] if k in ("rot", "alpha") else _f(p[k], 0, 0, 120)
            ks = []
            for k in (p.get("keys") if isinstance(p.get("keys"), list) else []):
                if isinstance(k, (list, tuple)) and len(k) >= 2 and _isnum(k[0]) and isinstance(k[1], dict):
                    ks.append([_f(k[0], 0, 0, 120), k[1]])
            ks.sort(key=lambda k: k[0])
            q["keys"] = ks
            props.append(q)
        o["props"] = props
        fxs = []
        for e in (s.get("fx") if isinstance(s.get("fx"), list) else []):
            if not isinstance(e, dict):
                continue
            kind, ex = _near(e.get("kind"), FXK, "fx", None)
            if kind is None:
                note(n, "fx", "эффект %r неизвестен - убран" % e.get("kind"))
                continue
            if not ex:
                note(n, "fx", "эффект %r -> %r" % (e.get("kind"), kind))
            q = {"kind": kind, "t": _f(e.get("t"), 0, 0, 120), "dur": _f(e.get("dur"), 1.0, .05, 20), "x": _f(e.get("x"), .5, -.5, 1.5),
                 "y": _f(e.get("y"), .5, -.5, 1.5), "amp": _f(e.get("amp"), 1.0, 0, 5)}
            for k in ("seed", "color", "size", "n"):
                if k in e:
                    q[k] = e[k]
            if e.get("top"):
                q["top"] = True
            fxs.append(q)
        o["fx"] = fxs
        cm = s.get("cam") if isinstance(s.get("cam"), dict) else {}
        cam = {}
        zm = cm.get("zoom", [1.0, 1.0])
        if _isnum(zm):
            zm = [zm, zm]
        elif not (isinstance(zm, (list, tuple)) and len(zm) == 2 and _isnum(zm[0]) and _isnum(zm[1])):
            zm = [1.0, 1.0]
        cam["zoom"] = [_f(zm[0], 1, 1.0, 6), _f(zm[1], 1, 1.0, 6)]
        for k in ("cx", "cy"):
            v = cm.get(k, .5)
            if _is_keys(v):
                cam[k] = [[_f(p[0], 0, 0, 120), _f(p[1], .5, 0, 1)] for p in v]
            elif isinstance(v, (list, tuple)) and len(v) == 2 and _isnum(v[0]) and _isnum(v[1]):
                cam[k] = [_f(v[0], .5, 0, 1), _f(v[1], .5, 0, 1)]
            else:
                cam[k] = _f(v, .5, 0, 1)
        cam["keys"] = []
        for k in (cm.get("keys") if isinstance(cm.get("keys"), list) else []):
            if isinstance(k, (list, tuple)) and len(k) >= 2 and _isnum(k[0]):
                cam["keys"].append([_f(k[0], 0, 0, 120), _f(k[1], 1, 1.0, 6), _f(k[2] if len(k) > 2 else .5, .5, 0, 1), _f(k[3] if len(k) > 3 else .5, .5, 0, 1)])
        cam["keys"].sort(key=lambda k: k[0])
        cam["kicks"] = [{"t": _f(k.get("t"), 0, 0, 120), "amp": _f(k.get("amp"), 1, 0, 5)} for k in (cm.get("kicks") or []) if isinstance(k, dict)]
        cam["punch"] = [{"t": _f(k.get("t"), 0, 0, 120), "amp": _f(k.get("amp"), .06, 0, .4)} for k in (cm.get("punch") or []) if isinstance(k, dict)]
        cam["dutch"] = _f(cm.get("dutch"), 0, -15, 15)
        cam["blur_bg"] = _f(cm.get("blur_bg"), 0, 0, 8)
        o["cam"] = cam
        evs = []
        for e in (s.get("events") if isinstance(s.get("events"), list) else []):
            if not isinstance(e, dict) or "sfx" not in e:
                continue
            tag, ex = _near(e.get("sfx"), SFX_TAGS, "sfx", None)
            if tag is None:
                note(n, "sfx", "звук %r неизвестен - убран" % e.get("sfx"))
                continue
            if not ex:
                note(n, "sfx", "звук %r -> %r" % (e.get("sfx"), tag))
            evs.append({"t": _f(e.get("t"), 0, 0, 120), "sfx": tag, "g": _f(e.get("g"), 1.0, 0, 3)})
        evs.sort(key=lambda e: e["t"])
        o["events"] = evs
        tr = s.get("transition")
        o["transition"] = tr if tr in TRANSITIONS else ("cut" if not tr else _near(tr, TRANSITIONS, "tr", "cut")[0])
        o["hold_last"] = _f(s.get("hold_last"), 0, 0, 5)
        scenes.append(o)
    c["scenes"] = scenes
    return c, issues


# =====================================================================  ТАЙМИНГ
def _mid_bounds(spans):
    """spans [(a,b),...] -> границы сцен по серединам пауз: [0, m1, m2, ...]"""
    bs = [0.0]
    for i in range(1, len(spans)):
        bs.append(round((spans[i - 1][1] + spans[i][0]) / 2.0, 3))
    return bs


def scene_timing(cfg):
    """(starts, durs) в секундах: по voice_a/voice_b, если они есть у всех сцен, иначе по dur (+hold_last)"""
    sc = cfg["scenes"]
    n = len(sc)
    if n and all(s.get("voice_a") is not None and s.get("voice_b") is not None for s in sc):
        spans = [(s["voice_a"], s["voice_b"]) for s in sc]
        st = _mid_bounds(spans)
        durs = []
        for i in range(n):
            if sc[i].get("_dur"):
                durs.append(float(sc[i]["_dur"]))
            elif i + 1 < n:
                durs.append(round(st[i + 1] - st[i], 3))
            else:
                durs.append(round(max(sc[i]["dur"], spans[i][1] + .65 - st[i]), 3))
        # границы по длинам (если у последней _dur): нужны накопленные
        starts = [0.0]
        for d in durs[:-1]:
            starts.append(round(starts[-1] + d, 3))
        return starts, durs
    durs = [float(s.get("_dur") or (s["dur"] + s.get("hold_last", 0))) for s in sc]
    starts = [0.0]
    for d in durs[:-1]:
        starts.append(round(starts[-1] + d, 3))
    return starts, durs


# =====================================================================  АНАЛИЗ И АВТОПОЧИНКА
_MOOD_EXPR = {"calm": "neutral", "tense": "nervous", "bright": "grin", "sad": "pained", "funny": "smirk", "warm": "smile_closed"}


def analyze(cfg):
    """проверки: пустой кадр, актёр вне кадра, события за сценой, короткие сцены, нет смены >8 с, герой без экспрессии, перегруз слоёв"""
    iss = []
    scs = cfg.get("scenes") or []

    def add(i, kind, msg, **kw):
        d = {"scene": i + 1, "kind": kind, "msg": msg}
        d.update(kw)
        iss.append(d)
    for i, s in enumerate(scs):
        dur = s.get("dur", 4) + s.get("hold_last", 0)
        if s.get("_dur"):
            dur = s["_dur"]
        acts, props, fxs = s.get("actors") or [], s.get("props") or [], s.get("fx") or []
        stk = s.get("stick") or {}
        has_stick = bool(stk.get("cast") or stk.get("crowd") or stk.get("items") or stk.get("card"))
        _bg = s.get("bg")
        has_pic = isinstance(_bg, str) and _bg.startswith("file:")  # нарисованная ИИ или своя картинка: кадр уже полный
        if has_pic and any(p.get("kind") == "question_mark" for p in props):
            add(i, "qmark_pic", "лишний знак «?» поверх картинки (дорисован старой версией Контролёра)")
        if not acts and not props and not has_stick and not has_pic:
            add(i, "empty", "пустой кадр: нет ни персонажей, ни реквизита")
        for ai, a in enumerate(acts):
            xs = (a.get("x0", .5), a.get("x1", .5))
            moving = abs(xs[1] - xs[0]) > .05
            if (min(xs) < -.05 or max(xs) > 1.05) and not moving:
                add(i, "off", "актёр %d вне кадра по X" % (ai + 1), actor=ai)
            elif moving and (max(xs) < -.2 or min(xs) > 1.2):
                add(i, "off", "актёр %d за пределами кадра весь путь" % (ai + 1), actor=ai)
            if a.get("y0", .95) > 1.25 or a.get("size", 800) > 2000:
                add(i, "off", "актёр %d слишком крупный/низко" % (ai + 1), actor=ai)
            if not a.get("expr"):
                add(i, "no_expr", "актёр %d без экспрессии (expr пуст)" % (ai + 1), actor=ai)
        for pi, p in enumerate(props):
            if p.get("x", .5) < -.4 or p.get("x", .5) > 1.4 or p.get("y", .5) < -.4 or p.get("y", .5) > 1.4:
                add(i, "off", "реквизит %d вне кадра" % (pi + 1), prop=pi)
        for ei, e in enumerate(s.get("events") or []):
            if e.get("t", 0) > dur + .01:
                add(i, "event_out", "звук %r на %.2f с за пределами сцены (%.2f с)" % (e.get("sfx"), e.get("t", 0), dur), event=ei)
        for ei, e in enumerate(fxs):
            if e.get("t", 0) > dur:
                add(i, "event_out", "эффект %r на %.2f с за пределами сцены" % (e.get("kind"), e.get("t", 0)), fxi=ei)
        if dur < 1.2:
            add(i, "short", "сцена короче 1.2 с (%.2f)" % dur)
        peak = 0
        for tt in [x * .1 for x in range(int(dur * 10) + 1)]:
            live = sum(1 for e in fxs if e.get("t", 0) <= tt <= e.get("t", 0) + e.get("dur", 1)) + sum(
                1 for pp in props if (pp.get("t0") is None or tt >= pp["t0"]) and (pp.get("t1") is None or tt <= pp["t1"]))
            peak = max(peak, live + len(acts))
        if peak > 11:
            add(i, "overload", "перегруз: %d слоёв одновременно" % peak)
        if len(acts) > 4:
            add(i, "overload", "больше 4 актёров в кадре")
        # сколько секунд без смены кадра: камера, смены выражений, ключи реквизита, эффекты
        cam = s.get("cam") or {}
        moves = (abs(cam.get("zoom", [1, 1])[1] - cam.get("zoom", [1, 1])[0]) > .02) or bool(cam.get("keys")) or bool(cam.get("punch")) or bool(cam.get("kicks"))
        changes = sum(1 for a in acts if len(a.get("expr") or []) > 1) + sum(1 for p in props if p.get("keys")) + len(fxs) + (1 if s.get("shift") else 0)
        walk = any(abs(a.get("x1", .5) - a.get("x0", .5)) > .05 for a in acts)
        if dur > 8 and not (moves and (changes or walk)):
            add(i, "static", "более 8 с без смены кадра/движения (%.1f с)" % dur)
        elif dur > 4 and not moves and not changes and not walk and not s.get("bg_keys"):
            add(i, "static_soft", "статичная сцена %.1f с: нет движения камеры" % dur)
    return iss


def autofix(cfg, issues):
    """чинит найденное сам; возвращает исправленный cfg (проверенный validate)"""
    cfg = copy.deepcopy(cfg)
    scs = cfg.get("scenes") or []
    st = cfg.get("style", "cartoon")
    for it in issues:
        i = it.get("scene", 0) - 1
        if i < 0 or i >= len(scs):
            continue
        s = scs[i]
        k = it.get("kind")
        dur = s.get("_dur") or (s.get("dur", 4) + s.get("hold_last", 0))
        if k == "qmark_pic":
            s["props"] = [p for p in (s.get("props") or []) if p.get("kind") != "question_mark"]
            continue
        if k == "empty":
            if isinstance(s.get("bg"), str) and s["bg"].startswith("file:"):
                continue  # на готовую картинку героев не дорисовываем
            if st == "infographic":
                s.setdefault("props", []).append({"kind": "question_mark", "x": .5, "y": .5, "size": 520, "z": 5, "opt": {}})
            else:
                if not cfg.get("chars"):
                    cfg["chars"] = {"hero": default_look()}
                s.setdefault("actors", []).append({"char": next(iter(cfg["chars"])), "x0": .5, "y0": .95, "x1": .5, "y1": .95, "size": 900, "act": "stand",
                                                   "expr": [[0, _MOOD_EXPR.get(s.get("mood"), "neutral")]]})
        elif k == "off":
            if "actor" in it and it["actor"] < len(s.get("actors", [])):
                a = s["actors"][it["actor"]]
                for kk in ("x0", "x1"):
                    a[kk] = max(.12, min(.88, a.get(kk, .5)))
                a["y0"] = min(1.05, a.get("y0", .95))
                a["y1"] = min(1.05, a.get("y1", .95))
                a["size"] = min(1500, a.get("size", 800))
            if "prop" in it and it["prop"] < len(s.get("props", [])):
                p = s["props"][it["prop"]]
                p["x"] = max(.1, min(.9, p.get("x", .5)))
                p["y"] = max(.1, min(.9, p.get("y", .5)))
        elif k == "event_out":
            if "event" in it and it["event"] < len(s.get("events", [])):
                s["events"][it["event"]]["t"] = max(0, dur - .05)
            if "fxi" in it and it["fxi"] < len(s.get("fx", [])):
                s["fx"][it["fxi"]]["t"] = max(0, dur - s["fx"][it["fxi"]].get("dur", 1))
        elif k == "short":
            if s.get("voice_a") is None:
                s["dur"] = max(1.2, s.get("dur", 1.2))
        elif k == "no_expr":
            a = s["actors"][it["actor"]] if "actor" in it and it["actor"] < len(s.get("actors", [])) else None
            if a is not None:
                a["expr"] = [[0, _MOOD_EXPR.get(s.get("mood"), "neutral")]]
                if dur > 3:
                    a["expr"].append([round(dur * .6, 2), {"tense": "worried", "bright": "smile_closed", "sad": "pained", "funny": "grin"}.get(s.get("mood"), "smile_closed")])
        elif k in ("static", "static_soft"):
            cam = s.setdefault("cam", {})
            z = cam.get("zoom", [1.0, 1.0])
            if abs(z[1] - z[0]) < .02:
                cam["zoom"] = [1.0, 1.08 if k == "static" else 1.05]
            if k == "static" and dur > 8:
                cam["keys"] = [[0, 1.0, .5, .5], [round(dur * .5, 2), 1.08, .45, .45], [round(dur - .01, 2), 1.02, .55, .5]]
        elif k == "overload":
            props = sorted(s.get("props", []), key=lambda p: -p.get("z", 5))
            fxs = s.get("fx", [])
            while len(s.get("actors", [])) + len(props) + min(len(fxs), 6) > 10 and (fxs or props):
                if len(fxs) > 3:
                    fxs.pop()
                elif props:
                    props.pop()
                else:
                    fxs.pop()
            s["props"] = sorted(props, key=lambda p: p.get("z", 5))
            s["fx"] = fxs
            if len(s.get("actors", [])) > 4:
                s["actors"] = s["actors"][:4]
        elif k == "voice_range":
            s["voice_a"] = s["voice_b"] = None
    return validate(cfg)[0]


def check_and_fix(cfg, passes=2, log=None):
    """validate + analyze + autofix до чистоты (макс passes) -> (cfg, остаток замечаний)"""
    cfg, vi = validate(cfg)
    if log:
        for x in vi[:6]:
            log("исправлено: " + x["msg"])
    left = []
    for _ in range(passes):
        left = [x for x in analyze(cfg)]
        if not left:
            break
        if log:
            for x in left[:6]:
                log("сцена %d: %s" % (x["scene"], x["msg"]))
        cfg = autofix(cfg, left)
    return cfg, [x for x in analyze(cfg) if x["kind"] not in ("static_soft",)]


# =====================================================================  ОФЛАЙН-ПЛАНИРОВЩИК
_KW = [
    ("phone", r"телефон|смартфон|экран|ленту|scroll|phone|screen|смартфон|шұқыл|гаджет|соцсет"),
    ("sleep", r"\bсон\b|сна\b|спать|спит|уснуть|засып|ұйқы|ұйықта|sleep|\bbed\b|кроват|подушк"),
    ("night", r"ноч|полночь|түн|night|dark|темн|қараңғы|вечер|кеш"),
    ("brain", r"мозг|\bми\b|brain|гормон|hormone|нейрон"),
    ("melatonin", r"мелатонин|melatonin"),
    ("eye", r"глаз|взгляд|көз|\beye|свет|жарық|light|blue"),
    ("clock", r"час[аыов]?\b|время|сағат|минут|clock|\bhour|\btime\b|секунд|\d{1,2}:\d{2}"),
    ("morning", r"утр|таң|morning|будильник|alarm|рассвет|проснул"),
    ("bridge", r"мост|көпір|bridge|цепь|цепи"),
    ("soldier", r"солдат|войск|арми|сарбаз|soldier|army|марш|колонн|строй"),
    ("officer", r"офицер|командир|капитан|officer|captain|генерал"),
    ("send", r"отправ|жібер|send|share|друг|дос[қтыа]|friend|поделись|перешли"),
    ("question", r"\?|вопрос|сұрақ|question|как думаешь|а ты"),
    ("hammer", r"молот|гвозд|табличк|hammer|sign\b|прибил|запрет"),
    ("break", r"сломал|рухнул|обрушил|ломает|рвёт|рвет|broke|crack|трещ|болт|bolt|лопнул|упал"),
    ("old", r"старик|стар[ыйоа]|100 лет|шал|\bold\b|столет|борода"),
    ("setting", r"night shift|түнгі|ночной режим|настройк|settings|баптау|режим"),
    ("percent", r"%|процент"),
    ("sun", r"солнц|рассвет|жарко|sun|күн"),
    ("danger", r"опасн|тревог|страх|ужас|danger|жутк|смерт|вред|убива|тоқтайды|теряет|потер"),
    ("joke", r"смешн|шутк|прикол|юмор|күлкі|funny|joke"),
]


def _cats(text):
    low = (text or "").lower()
    return set(k for k, rx in _KW if re.search(rx, low))


def _split_sentences(text):
    text = (text or "").strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    if len(paras) > 1:
        return paras
    parts = re.split(r"(?<=[.!?…])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def _distribute(text, n, segments=None):
    """текст -> ровно n фраз: абзацы, иначе предложения; лишние склеиваем, недостающие делим по словам (пропорционально длине фраз озвучки)"""
    parts = _split_sentences(text)
    if n <= 0:
        return parts
    if not parts:
        return [""] * n
    if len(parts) == n:
        return parts
    weights = None
    if segments and len(segments) == n:
        weights = [max(.1, b - a) for a, b in segments]
    if len(parts) > n:
        # склеиваем соседние предложения так, чтобы длины были близки к весам
        words = [len(p.split()) for p in parts]
        tot = float(sum(words))
        w = weights or [1.0] * n
        sw = float(sum(w))
        out, cur, acc, k = [], [], 0.0, 0
        goal = [x / sw * tot for x in w]
        cum = 0.0
        for i, p in enumerate(parts):
            cur.append(p)
            acc += words[i]
            left_parts = len(parts) - i - 1
            left_slots = n - len(out) - 1
            if len(out) < n - 1 and (acc >= goal[len(out)] * .8 or left_parts <= left_slots):
                out.append(" ".join(cur))
                cur, acc = [], 0.0
        if cur:
            out.append(" ".join(cur))
        while len(out) < n:
            out.append("")
        return out[:n]
    # parts < n: делим слова
    ws = text.split()
    w = weights or [1.0] * n
    sw = float(sum(w))
    out, pos = [], 0
    for i in range(n):
        cnt = int(round(len(ws) * w[i] / sw)) if i < n - 1 else len(ws) - pos
        out.append(" ".join(ws[pos:pos + max(0, cnt)]))
        pos += max(0, cnt)
    return out


def _est_dur(txt):
    return max(2.4, len(txt.split()) * .38 + .5)


def _hero_look():
    return mk_look(skin="#d9a77a", hair="bangs", hair_color="#14121a", top="#c9ccd3", top_stripes=True, pants="#1d2a4a", shoes=None, outfit="pajama", age="young",
                   build="adult")


def _std_chars():
    return {
        "hero": _hero_look(),
        "soldier": mk_look(skin="#e3b48a", hair="short", hair_color="#3a2a22", top="#2c4a8c", pants="#e8e8ee", shoes="#1b1a1f", hat="shako_tall", outfit="soldier"),
        "officer": mk_look(skin="#e8b98f", hair="short", hair_color="#4a3a30", top="#8c1f2a", pants="#e8e8ee", shoes="#1b1a1f", hat="shako_tall", mustache="handlebar",
                           outfit="officer", build="stout", age="adult"),
        "friend": mk_look(skin="#f5c9a0", hair="bangs", hair_color="#8a6a4a", top="#c0392b", pants="#2a2f3a", shoes=None, outfit="hoodie", age="young"),
    }


def _scene_cartoon(cats, txt, idx, n, mood):
    bg, grade = "street_cobble_day", "day"
    acts, props, fx, ev = [], [], [], []
    cam = {"zoom": [1.0, 1.06], "cx": .5, "cy": .55}
    hero = "hero"
    if {"bridge", "soldier", "officer", "hammer", "break"} & cats and not ({"phone", "sleep", "brain"} & cats):
        bg = "bridge_day"
        if "morning" in cats or "sun" in cats or idx == n - 1:
            bg, grade = "bridge_golden", "golden"
        if "break" in cats:
            bg = "bridge_deck_close"
            props += [{"kind": "bolt", "x": .5, "y": .5, "size": 700, "opt": {"crack": 1}, "z": 3},
                      {"kind": "chain", "x": .5, "y": .3, "size": 900, "opt": {"sag": .3}, "z": 2}]
            fx.append({"kind": "rust_crumbs", "t": .3, "dur": 3, "x": .5, "y": .45, "amp": 1})
            cam["zoom"] = [1.0, 1.1]
            mood = "tense"
        elif "officer" in cats or "hammer" in cats:
            acts.append({"char": "officer", "x0": .5, "y0": .95, "x1": .5, "y1": .95, "size": 950, "act": "hammer" if "hammer" in cats else "stand",
                         "expr": [[0, "stern"], [max(1.0, 0.6 * _est_dur(txt)), "smile_closed"]], "prop": "hammer" if "hammer" in cats else None})
            if "hammer" in cats:
                props.append({"kind": "sign", "x": .5, "y": .66, "size": 420, "opt": {"nails": 3}, "z": 4})
        else:
            for k, x in enumerate((.3, .5, .72)):
                acts.append({"char": "soldier", "x0": x - .05, "y0": .93 + .01 * (k % 2), "x1": x + .05, "y1": .93 + .01 * (k % 2), "size": 780 - 40 * (k % 2), "act": "march",
                             "rate": 2.0, "expr": [[0, "neutral"], [0.6 * _est_dur(txt), "nervous" if mood == "tense" else "neutral"]]})
    elif {"phone", "sleep", "night", "morning", "brain", "eye", "melatonin", "clock"} & cats:
        morning = "morning" in cats
        bg = "bedroom_morning" if morning else ("bedroom_warm" if ("setting" in cats and "phone" in cats and False) else "bedroom_night")
        grade = "gray" if morning else "night"
        if "clock" in cats and "phone" not in cats and not morning:
            props.append({"kind": "wall_clock", "x": .5, "y": .3, "size": 560, "opt": {"time": "00:07"}, "z": 3})
        if morning:
            props.append({"kind": "alarm_clock", "x": .78, "y": .62, "size": 360, "opt": {"time": "08:00", "ringing": True}, "z": 3})
            acts.append({"char": hero, "x0": .45, "y0": .96, "x1": .45, "y1": .96, "size": 930, "act": "yawn_stretch",
                         "expr": [[0, "sleepy"], [1.2, "red_eyes"]]})
        else:
            acts.append({"char": hero, "x0": .5, "y0": .88, "x1": .5, "y1": .88, "size": 900, "act": "lie_phone" if "phone" in cats else "bed_sit",
                         "expr": [[0, "red_eyes"], [max(1.2, .6 * _est_dur(txt)), "sleepy" if mood != "tense" else "shock"]], "prop": "phone" if "phone" in cats else None})
            if "phone" in cats:
                props.append({"kind": "blue_waves", "x": .5, "y": .55, "size": 500, "opt": {}, "z": 6})
        if "brain" in cats or "melatonin" in cats:
            props.append({"kind": "brain" if "brain" in cats else "battery_flask", "x": .75, "y": .28, "size": 380, "opt": {"mood": "sleepy"} if "brain" in cats else {"pct": 100, "label": "Мелатонин"}, "z": 6})
        cam = {"zoom": [1.0, 1.07], "cx": .5, "cy": .55}
    elif {"clock", "question"} & cats:
        bg = "sky_clouds"
        props.append({"kind": "clock_face", "x": .5, "y": .42, "size": 640, "opt": {"question": "question" in cats}, "z": 4})
        acts.append({"char": hero, "x0": .5, "y0": .97, "x1": .5, "y1": .97, "size": 760, "act": "think", "expr": [[0, "neutral"]]})
    else:
        bg = ("park_golden" if (idx == n - 1 or "sun" in cats) else "street_cobble_day")
        grade = "golden" if bg == "park_golden" else "day"
        acts.append({"char": hero, "x0": .42, "y0": .96, "x1": .58, "y1": .96, "size": 900, "act": "walk" if idx % 2 == 0 else "stand", "rate": 1.6,
                     "expr": [[0, {"tense": "worried", "sad": "pained", "funny": "smirk", "bright": "grin"}.get(mood, "neutral")]]})
        if "send" in cats:
            acts[0]["act"] = "hold_phone"
            props.append({"kind": "send_plane", "x": .6, "y": .45, "size": 220, "opt": {}, "z": 6})
        if "question" in cats:
            props.append({"kind": "question_mark", "x": .75, "y": .25, "size": 260, "opt": {}, "z": 6})
    return bg, grade, acts, props, fx, ev, cam, mood


def _scene_info(cats, txt, idx, n, mood):
    bg, grade = "infographic_navy", "night"
    acts, props, fx, ev = [], [], [], []
    cam = {"zoom": [1.0, 1.05], "cx": .5, "cy": .5}
    kind, opt, size = None, {}, 640
    d = max(2.0, _est_dur(txt))
    if "melatonin" in cats or "percent" in cats:
        kind, opt = "battery_flask", {"pct": 100, "label": "Мелатонин"}
        pk = [[0.3, {"opt": {"pct": 100}}], [d * .85, {"opt": {"pct": 0}}]]
        props.append({"kind": kind, "x": .5, "y": .48, "size": 760, "opt": opt, "keys": pk, "z": 5})
        if "danger" in cats or "break" in cats:
            fx.append({"kind": "flash", "t": d * .85, "dur": .3, "x": .5, "y": .5, "amp": .7})
            ev.append({"t": d * .85, "sfx": "drain"})
            bg, grade = "infographic_dark_red", "red_alert"
    elif "brain" in cats:
        props.append({"kind": "brain", "x": .5, "y": .46, "size": 700, "opt": {"mood": "sleepy"}, "keys": [[d * .5, {"opt": {"mood": "awake"}}]], "z": 5})
        if "eye" in cats or "phone" in cats:
            props.append({"kind": "blue_waves", "x": .5, "y": .46, "size": 900, "opt": {}, "z": 3})
    elif "eye" in cats:
        props.append({"kind": "eye", "x": .5, "y": .44, "size": 560, "opt": {"red": "phone" in cats}, "z": 5})
        props.append({"kind": "blue_waves", "x": .5, "y": .44, "size": 900, "opt": {}, "z": 3})
    elif "phone" in cats or "setting" in cats:
        props.append({"kind": "phone", "x": .5, "y": .5, "size": 900, "opt": {"screen": "nightshift_off" if "setting" in cats else "feed", "glow": "#7fb8ff"},
                      "keys": ([[d * .6, {"opt": {"screen": "nightshift_on"}}]] if "setting" in cats else []), "z": 5})
        if "setting" in cats:
            bg, grade = "infographic_warm", "warm"
    elif "clock" in cats or "night" in cats or "sleep" in cats:
        props.append({"kind": "wall_clock", "x": .5, "y": .45, "size": 640, "opt": {"time": "00:07", "moon": "night" in cats or "sleep" in cats}, "z": 5})
    elif "morning" in cats or "sun" in cats:
        props.append({"kind": "sun_burst", "x": .5, "y": .42, "size": 720, "opt": {}, "z": 5})
        props.append({"kind": "alarm_clock", "x": .5, "y": .66, "size": 360, "opt": {"time": "08:00", "ringing": True}, "z": 6})
        bg, grade = "infographic_warm", "warm"
    elif "send" in cats:
        props.append({"kind": "send_plane", "x": .5, "y": .45, "size": 420, "opt": {}, "z": 6})
        props.append({"kind": "notification_card", "x": .5, "y": .7, "size": 300, "opt": {}, "z": 6})
    elif "question" in cats:
        props.append({"kind": "question_mark", "x": .5, "y": .45, "size": 620, "opt": {}, "z": 5})
    elif "danger" in cats or "break" in cats:
        props.append({"kind": "bolt", "x": .5, "y": .45, "size": 640, "opt": {"crack": 1}, "z": 5})
        bg, grade = "infographic_dark_red", "red_alert"
    else:
        sel = ["stars_row", "moon", "thought_bubble", "arrow", "tooltip_icon"][idx % 5]
        props.append({"kind": sel, "x": .5, "y": .46, "size": 560, "opt": {}, "z": 5})
    if idx == n - 1 and "question" not in cats:
        props.append({"kind": "stars_row", "x": .5, "y": .82, "size": 160, "opt": {}, "z": 6})
    return bg, grade, acts, props, fx, ev, cam, mood


def plan_offline(topic, text, segments=None, style="cartoon"):
    """план без ИИ: по абзацам/предложениям либо по готовым фразам озвучки segments=[[a,b],...]; всегда даёт рабочий ролик"""
    if style == "stick":
        sw = _mod("SW")
        base = plan_offline(topic, text, segments, "cartoon")
        return sw.stickify(base, topic) if sw else base
    style = style if style in STYLES else "cartoon"
    segs = None
    if segments:
        segs = []
        for p in segments:
            try:
                a, b = float(p[0]), float(p[1])
                if b > a >= 0:
                    segs.append((a, b))
            except Exception:
                pass
        segs = segs or None
    base_text = (text or "").strip() or (topic or "").strip() or "Ролик"
    if segs:
        phrases = _distribute(base_text, len(segs), segs)
    else:
        phrases = _split_sentences(base_text) or [base_text]
        # слишком длинные абзацы делим по предложениям, слишком мелкие склеиваем
        merged, buf = [], ""
        for p in phrases:
            buf = (buf + " " + p).strip() if buf else p
            if len(buf.split()) >= 3:
                merged.append(buf)
                buf = ""
        if buf:
            if merged and len(buf.split()) < 3:
                merged[-1] += " " + buf
            else:
                merged.append(buf)
        phrases = merged or phrases
        if len(phrases) > 24:
            phrases = _distribute(base_text, 24)
    n = len(phrases)
    chars = _std_chars()
    cfg = {"title": (topic or "Ролик")[:100], "style": style, "size": [720, 1280], "fps": 30, "voice_file": None, "chars": chars, "scenes": []}
    if segs:
        bs = _mid_bounds(segs)
    topic_cats = _cats(topic)
    sc = []
    used = set()
    for i, ph in enumerate(phrases):
        cats = _cats(ph)
        if not cats:
            cats = set(topic_cats)
        mood = "calm"
        if cats & {"danger", "break"}:
            mood = "tense"
        elif cats & {"joke"}:
            mood = "funny"
        elif cats & {"morning", "sun"}:
            mood = "bright"
        elif cats & {"send"}:
            mood = "warm"
        elif i == 0:
            mood = "bright"
        elif i == n - 1:
            mood = "warm"
        if segs:
            d = (bs[i + 1] - bs[i]) if i + 1 < n else max(segs[i][1] + .65 - bs[i], 2.0)
        else:
            d = _est_dur(ph)
        fn = _scene_cartoon if style == "cartoon" else _scene_info
        bg, gr, acts, props, fx, ev, cam, mood = fn(cats, ph, i, n, mood)
        # чтобы подряд не шли одинаковые кадры - разный наезд/сторона
        z0, z1 = (cam["zoom"] if "zoom" in cam else [1.0, 1.05])
        if i % 2 == 1:
            cam["zoom"] = [z1, z0]
        cam.setdefault("kicks", [])
        cam.setdefault("punch", [])
        if i == 0:
            cam["punch"] = [{"t": 0.35, "amp": .07}]
        # длинные сцены: добавим эффект/смену кадра
        s = {"id": i + 1, "dur": round(d, 2), "text": ph, "voice_a": segs[i][0] if segs else None, "voice_b": segs[i][1] if segs else None,
             "bg": bg, "bg_opt": {}, "grade": gr, "mood": mood, "actors": acts, "props": props, "fx": fx, "cam": cam, "events": ev,
             "transition": ("flash" if mood == "tense" and i else (STYLES[style]["transition"] if i else "cut")), "hold_last": 0}
        if i == n - 1:
            s["hold_last"] = 0.0 if segs else .6
        sc.append(s)
    cfg["scenes"] = sc
    cfg = validate(cfg)[0]
    cfg, _left = check_and_fix(cfg, 2)
    return cfg


def plan_with_claude(topic, text, segments=None, style="cartoon", claude=None, log=print):
    """ИИ-режиссёр: получает director_notes и допустимые значения, возвращает ТОЛЬКО JSON; ошибки -> повтор, затем оффлайн"""
    style = style if style in STYLES else "cartoon"
    if claude is None:
        return plan_offline(topic, text, segments, style)
    segs = [(float(a), float(b)) for a, b in (segments or [])] if segments else None
    n_target = len(segs) if segs else None
    lists = {
        "bg": bg_names(), "grade": grade_names(), "props": prop_kinds(), "fx": fx_kinds(), "expr": expressions(), "poses": poses(),
        "sfx": SFX_TAGS, "mood": MOODS, "transition": TRANSITIONS, "hand_props": ["phone", "hammer", "cane", "rifle", "null"],
        "look_options": char_options(),
    }
    system = (STYLES[style]["director_notes"] + "\n\nДОПУСТИМЫЕ ЗНАЧЕНИЯ (других не придумывай):\n" + json.dumps(lists, ensure_ascii=False)
              + "\nЛюбой другой текст кроме JSON запрещён.")
    phrases = _distribute(text, n_target, segs) if n_target else _split_sentences(text)
    lines = []
    if segs:
        for i, (a, b) in enumerate(segs):
            lines.append("%d. [%.2f-%.2f] %s" % (i + 1, a, b, phrases[i] if i < len(phrases) else ""))
    else:
        for i, p in enumerate(phrases):
            lines.append("%d. %s" % (i + 1, p))
    user = ("Тема: %s\nСтиль: %s\nСделай ролик: %s. Верни JSON {\"title\",\"style\",\"chars\",\"scenes\"}. Тексты сцен и тайминги не меняй, "
            "время событий внутри сцены отсчитывай от начала сцены.\nФразы озвучки:\n%s"
            % (topic, style, ("ровно %d сцен (по одной на фразу)" % n_target) if n_target else "по одной сцене на фразу, 3-14 сцен", "\n".join(lines)))
    data = None
    err = ""
    for attempt in range(2):
        try:
            raw = claude(system, user + (("\n\nПредыдущий ответ не разобрался (%s). Верни ТОЛЬКО корректный JSON." % err) if err else ""))
        except Exception as e:
            err = "ошибка вызова: %s" % str(e)[:80]
            log("режиссёр: " + err)
            continue
        data = _extract_json(raw)
        if data and isinstance(data.get("scenes"), list) and data["scenes"]:
            break
        err = "нет списка scenes"
        data = None
        log("режиссёр: ответ не разобран, повтор" if attempt == 0 else "режиссёр: ответ не разобран, использую правила")
    if not data:
        return plan_offline(topic, text, segments, style)
    off = plan_offline(topic, text, segments, style)
    data["style"] = style
    data.setdefault("title", topic)
    if not isinstance(data.get("chars"), dict) or not data["chars"]:
        data["chars"] = off["chars"]
    else:
        for k, v in off["chars"].items():
            data["chars"].setdefault(k, v)
    scs = [s for s in data["scenes"] if isinstance(s, dict)]
    if n_target:
        if len(scs) > n_target:
            scs = scs[:n_target]
        while len(scs) < n_target:
            scs.append(copy.deepcopy(off["scenes"][len(scs)]))
        bs = _mid_bounds(segs)
        for i, s in enumerate(scs):
            s["voice_a"], s["voice_b"] = segs[i]
            s["dur"] = round((bs[i + 1] - bs[i]) if i + 1 < n_target else max(2.0, segs[i][1] + .65 - bs[i]), 2)
            if not s.get("text"):
                s["text"] = phrases[i] if i < len(phrases) else ""
    data["scenes"] = scs
    cfg, vi = validate(data)
    for x in vi[:8]:
        log("режиссёр исправлен: " + x["msg"])
    cfg, _left = check_and_fix(cfg, 2)
    return cfg


# =====================================================================  ЗВУК
_SX2 = {}


def _env(n, dec):
    return np.exp(-np.arange(n) / SR * dec)


def sfx(tag):
    """звук по тегу из SFX_TAGS (float32 моно). step/whoosh/heart - flat2d.sfx_sample, ding/tick/crack/riser/thud - animal2d.sx, остальное синтезируется здесь"""
    if tag in _SX2:
        return _SX2[tag]
    r = np.random.default_rng(_seed("sfx", tag))
    a = None
    try:
        if tag in ("step", "whoosh"):
            a = F.sfx_sample(tag)
        elif tag in ("ding", "tick", "crack", "riser", "thud", "heart") and _AN is not None:
            a = _AN.sx(tag)
    except Exception:
        a = None
    if a is None:
        if tag == "click":
            n = int(.05 * SR)
            t = np.arange(n) / SR
            a = (r.standard_normal(n) * _env(n, 220) * .4 + np.sin(2 * np.pi * 2400 * t) * _env(n, 260) * .5)
        elif tag == "buzz":
            n = int(.45 * SR)
            t = np.arange(n) / SR
            a = (np.sign(np.sin(2 * np.pi * 110 * t)) * .25 + np.sin(2 * np.pi * 220 * t) * .2) * (.6 + .4 * np.sign(np.sin(2 * np.pi * 28 * t))) * np.minimum(1, (n / SR - t) * 12)
        elif tag == "ping":
            n = int(.6 * SR)
            t = np.arange(n) / SR
            a = (np.sin(2 * np.pi * 1760 * t) + .3 * np.sin(2 * np.pi * 3520 * t)) * _env(n, 9) * .45
        elif tag == "drain":
            n = int(1.1 * SR)
            t = np.arange(n) / SR
            f = 900 * np.exp(-t * 2.1) + 90
            a = np.sin(2 * np.pi * np.cumsum(f) / SR) * (.5 + .5 * np.sin(2 * np.pi * 14 * t)) * np.minimum(1, t * 30) * _env(n, 1.6) * .5
            a = a + np.convolve(r.standard_normal(n), np.ones(20) / 20, "same") * _env(n, 2.5) * .3
        elif tag == "yawn":
            n = int(1.3 * SR)
            t = np.arange(n) / SR
            f = 190 - 70 * t / 1.3 + 8 * np.sin(2 * np.pi * 5 * t)
            arch = np.sin(np.pi * np.clip(t / 1.3, 0, 1)) ** 1.4
            a = (np.sin(2 * np.pi * np.cumsum(f) / SR) + .5 * np.sin(2 * np.pi * np.cumsum(f * 2) / SR)) * arch * .22
            a = a + np.convolve(r.standard_normal(n), np.ones(8) / 8, "same") * arch * .08
        elif tag == "alarm":
            n = int(1.1 * SR)
            t = np.arange(n) / SR
            gate = ((t * 5) % 1.0) < .55
            a = np.sign(np.sin(2 * np.pi * 1450 * t)) * .18 * gate + np.sin(2 * np.pi * 2900 * t) * .08 * gate
        elif tag == "hammer":
            n = int(.45 * SR)
            t = np.arange(n) / SR
            a = (r.standard_normal(n) * _env(n, 70) * .5 + np.sin(2 * np.pi * 1150 * t) * _env(n, 24) * .35 + np.sin(2 * np.pi * 1870 * t) * _env(n, 30) * .2
                 + np.sin(2 * np.pi * (80 - 30 * t) * t) * _env(n, 22) * .6)
        elif tag == "sparkle":
            n = int(.9 * SR)
            a = np.zeros(n)
            for k, f in enumerate((2093, 2637, 3136, 4186, 3136, 5274)):
                i0 = int(k * .07 * SR)
                m = n - i0
                tt = np.arange(m) / SR
                a[i0:] += np.sin(2 * np.pi * f * tt) * _env(m, 9) * .22
        elif tag == "pop":
            n = int(.14 * SR)
            t = np.arange(n) / SR
            a = np.sin(2 * np.pi * np.cumsum(700 * np.exp(-t * 28) + 120) / SR) * _env(n, 30) * .7
        elif tag == "boing":
            n = int(.6 * SR)
            t = np.arange(n) / SR
            f = 260 + 140 * np.sin(2 * np.pi * 7 * t) * np.exp(-t * 3) + 220 * np.exp(-t * 6)
            a = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 5) * .5
        elif tag == "swipe":
            n = int(.32 * SR)
            t = np.arange(n) / SR
            a = np.convolve(r.standard_normal(n), np.ones(14) / 14, "same") * np.sin(np.pi * t / .32) ** 1.5 * .55
        else:
            a = np.zeros(int(.05 * SR))
    a = np.asarray(a, dtype=np.float32)
    pk = float(np.abs(a).max()) if len(a) else 0
    if pk > .9:
        a = a / pk * .9
    _SX2[tag] = a
    return a


def _duck_gain(wav, n, depth=.316):
    """огибающая приглушения музыки по голосу: depth на речи (-10 дБ)"""
    if wav is None or len(wav) == 0:
        return np.ones(n, dtype=np.float32)
    hop = int(.02 * SR)
    m = len(wav) // hop
    if m < 2:
        return np.ones(n, dtype=np.float32)
    e = np.sqrt(np.mean(wav[:m * hop].reshape(m, hop) ** 2, axis=1))
    thr = max(float(np.percentile(e, 90)) * .12, 1e-4)
    speech = (e > thr).astype(np.float32)
    k = np.ones(8) / 8
    speech = np.convolve(np.convolve(speech, np.ones(10) / 10, "same"), k, "same")
    speech = np.clip(speech * 1.6, 0, 1)
    g = 1.0 - (1.0 - depth) * speech
    out = np.interp(np.arange(n) / hop, np.arange(m), g, right=1.0).astype(np.float32)
    return out


def _bg_ambience(bg):
    low = bg or ""
    if "bedroom" in low or "room" in low or "infographic" in low:
        return "room", True if ("night" in low or "dark" in low or "navy" in low) else False
    return "street", False


def _build_audio(cfg, starts, durs, voice, scene_wavs, music, log):
    total = starts[-1] + durs[-1]
    n = int(total * SR) + SR
    bed = np.zeros(n, dtype=np.float32)
    ev = np.zeros(n, dtype=np.float32)
    # музыка: сплошной кусок на группу подряд идущих сцен одного настроения
    scs = cfg["scenes"]
    i = 0
    while i < len(scs):
        j = i
        while j + 1 < len(scs) and scs[j + 1].get("mood") == scs[i].get("mood"):
            j += 1
        a0 = int(starts[i] * SR)
        ln = int((starts[j] + durs[j]) * SR) - a0
        mood = {"calm": "calm", "tense": "tense", "bright": "calm", "sad": "sad", "funny": "calm", "warm": "calm"}.get(scs[i].get("mood"), "calm")
        if music and ln > 0:
            mp = F.music_pad(mood, ln)
            pk = float(np.abs(mp).max())
            if pk > 0:
                bed[a0:a0 + ln] += (mp / pk * .05)[:max(0, min(ln, n - a0))]
        i = j + 1
    for si, s in enumerate(scs):
        a0 = int(starts[si] * SR)
        ln = int(durs[si] * SR)
        amb, night = _bg_ambience(s.get("bg"))
        am = F.ambience(amb, night, ln).astype(np.float32)
        bed[a0:a0 + ln] += am[:max(0, min(ln, n - a0))] * 1.4
        # события
        for e in s.get("events") or []:
            sm = sfx(e["sfx"])
            p = a0 + int(e["t"] * SR)
            if p >= n:
                continue
            ev[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * .8 * e.get("g", 1.0)
        # шаги
        for a in s.get("actors") or []:
            if a.get("act") not in STEP_ACTS or a.get("mute"):
                continue
            rate = a.get("rate", 2.0)
            iv = 1.0 / max(.2, rate)
            t0 = a.get("step_t0", iv / 2)
            t1 = a.get("t1", durs[si])
            tt = t0
            big = a.get("act") == "march" or a.get("size", 800) > 700
            while tt < min(t1, durs[si]):
                sm = sfx("thud") if (big and False) else sfx("step")
                p = a0 + int(tt * SR)
                ev[p:p + len(sm)] += sm[:max(0, min(len(sm), n - p))] * (.28 if big else .22)
                tt += iv
        if si > 0 and s.get("transition") in ("flash", "swipe", "dissolve", "iris"):
            sm = sfx("swipe" if s["transition"] == "swipe" else "whoosh")
            ev[a0:a0 + len(sm)] += sm[:max(0, min(len(sm), n - a0))] * .5
    # голос
    vo = np.zeros(n, dtype=np.float32)
    if voice is not None:
        vo[:min(n, len(voice))] = voice[:n]
    for si, w in (scene_wavs or {}).items():
        p = int(starts[si] * SR) + int(.25 * SR)
        vo[p:p + len(w)] += w[:max(0, min(len(w), n - p))]
    bed = bed * _duck_gain(vo, n)
    mix = bed * 1.6 + ev + vo * 1.5
    body = mix[:int(total * SR)]
    rms = float(np.sqrt(np.mean(body ** 2))) + 1e-9
    mix = np.tanh(mix * (.13 / rms)) * .95
    pk = float(np.abs(mix[:int(total * SR)]).max())
    if pk > .85:
        mix = mix * (.85 / pk)       # пик <= -1 дБFS
    return mix[:int(total * SR)].astype(np.float32), vo


def _soft_limit(x, knee=.45, top=.76):
    a = np.abs(x)
    over = a > knee
    y = x.copy()
    w = top - knee
    y[over] = np.sign(x[over]) * (knee + w * np.tanh((a[over] - knee) / w))
    return y


def _lufs(path, ffmpeg):
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, timeout=300)
        m = re.findall(r"I:\s*(-?[\d.]+) LUFS", r.stderr or "")
        return float(m[-1]) if m else None
    except Exception:
        return None


def _finalize_loudness(mix, work, ffmpeg, target=-14.0):
    """громкость ~-14 LUFS (замер ffmpeg ebur128, до 3 итераций), мягкий лимитер, пик <= -1.4 дБFS"""
    mix = mix.astype(np.float32)
    for _ in range(3):
        p = os.path.join(work, "lm.wav")
        F.write_wav(p, np.clip(mix, -1, 1))
        li = _lufs(p, ffmpeg)
        if li is None or li < -60:
            break
        d = target - li
        if abs(d) < .6:
            break
        mix = _soft_limit(mix * (10 ** (d / 20.0)))
    return np.clip(mix, -.78, .78)


# =====================================================================  КАДР
_VENV = {}
_TTS_ENV = {}
_PL = {}


def _voice_env(cfg, fps):
    """огибающая рта 0..1 по кадрам для voice_file; (np.array | None)"""
    p = cfg.get("voice_file")
    if not p or not os.path.exists(p):
        return None
    try:
        key = (p, os.path.getmtime(p), fps)
    except Exception:
        return None
    if key in _VENV:
        return _VENV[key]
    try:
        w = F.read_wav(p)
        env = F.mouth_env(w, fps, len(w) / float(SR))
    except Exception:
        env = None
    if len(_VENV) > 4:
        _VENV.clear()
    _VENV[key] = env
    return env


def _talk_value(cfg, si, t, starts, s, fps):
    env = None
    tok = cfg.get("_tok")
    if tok and (tok, si) in _TTS_ENV:
        e = _TTS_ENV[(tok, si)]
        i = int((t - .25) * fps)
        return float(e[i]) if 0 <= i < len(e) else 0.0
    env = _voice_env(cfg, fps)
    if env is not None:
        i = int(round((starts[si] + t) * fps))
        if 0 <= i < len(env):
            return float(env[i])
        return 0.0
    # предпросмотр без голоса: условное движение рта внутри окна фразы
    va, vb = s.get("voice_a"), s.get("voice_b")
    if va is not None:
        ta = starts[si] + t
        if va <= ta <= vb:
            return float(.5 + .5 * math.sin(ta * 13.0) * math.sin(ta * 5.1)) * .8
        return 0.0
    return float(.5 + .5 * math.sin(t * 13.0) * math.sin(t * 5.1)) * .7 if t > .2 else 0.0


def _expr_at(exprs, t):
    cur = None
    for tt, nm in exprs:
        if tt <= t + 1e-9:
            cur = nm
    return cur or (exprs[0][1] if exprs else "neutral")


def _forced_blink(exprs, t, fps):
    """4 кадра 'полу/закрыт/закрыт/полу' вокруг смены выражения: смена на 2-м-3-м (закрытых) кадрах; смены чаще 0.6 с подряд не моргают"""
    fr = 1.0 / fps
    last = -9.0
    for tt, nm in exprs[1:] if len(exprs) > 1 else []:
        if tt - last < .6 and last > -8:
            last = tt
            continue
        last = tt
        u = (t - (tt - 2 * fr)) / fr
        if 0 <= u < 4:
            return (.5, 1.0, 1.0, .5)[int(u)]
    return 0.0


def _expr_for_render(exprs, t, fps):
    """выражение, с учётом того, что смена происходит при закрытых глазах (между 2 и 3 кадрами окна)"""
    return _expr_at(exprs, t)


def _draw_actor(img, cfg, si, a, ai, t, dur, starts, fps, W, H, scale):
    s = cfg["scenes"][si]
    look = cfg["chars"].get(a["char"]) or default_look()
    t0 = a.get("t0", 0.0)
    t1 = a.get("t1", dur)
    u = 0.0 if t1 <= t0 else max(0.0, min(1.0, (t - t0) / (t1 - t0)))
    x = _lerp(a["x0"], a["x1"], u)
    y = _lerp(a["y0"], a["y1"], u)
    size = a["size"] * scale
    exprs = a.get("expr") or []
    nm = _expr_at(exprs, t) if exprs else "neutral"
    seed = _seed(a["char"], s["id"], ai)
    bl = _blink(t, seed)
    if not a.get("blink_off"):
        bl = max(bl, _forced_blink(exprs, t, fps))
    act = a.get("act", "stand")
    moving = act in STEP_ACTS
    ph = a.get("phase")
    if ph is not None:
        phase = _f(_track(ph, t, dur, 0.0), 0.0)
    else:
        phase = (t * a.get("rate", 2.0) / 2.0) % 1.0 if (moving or act in ("hammer", "wave", "yawn_stretch")) else (t * .35) % 1.0
    pose = {"act": act, "phase": phase % 1.0 if ph is None else phase, "expr": nm, "blink": bl}
    for k in ("lean", "tilt", "brow", "arm_l", "arm_r", "look", "sweat"):
        if k in a:
            v = _track(a[k], t, dur, None)
            if v is not None:
                pose[k] = bool(v) if k == "sweat" else v
    if "look" not in pose:
        pose["look"] = 0
    if a.get("mouth") is not None:
        pose["mouth"] = _step_track(a["mouth"], t, "auto") if _is_keys(a["mouth"]) else a["mouth"]
    if a.get("prop"):
        pose["prop"] = a["prop"]
    if a.get("age") is not None:
        ag = a["age"]
        pose["age_t"] = _f(_track(ag, t, dur, 0.0), 0.0, 0, 1)
    pose["talk"] = _talk_value(cfg, si, t, starts, s, fps) if a.get("talk") else 0.0
    if "lean" not in pose and moving:
        pose["lean"] = 1.0 + 4.0 * min(1.0, t / max(1.0, dur))
    fc = a.get("facing")
    if fc is None:
        fc = -1 if a["x1"] < a["x0"] - .01 else 1
    bob = 0.0
    if moving:
        bob = abs(math.sin(2 * math.pi * phase)) * .035 * size * (a.get("bob", 1.0))
    elif a.get("bob"):
        bob = abs(math.sin(2 * math.pi * t * .8)) * a["bob"] * size * .02
    spr = _call_char(look, pose, max(8, int(size)), fc, s.get("light"))
    if spr is None:
        return
    px = int(x * W - spr.width / 2)
    py = int(y * H - spr.height + bob)
    # мягкая тень под ногами
    sh = Image.new("RGBA", (int(size * .5), int(size * .07)), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((0, 0, sh.width - 1, sh.height - 1), fill=(35, 19, 20, 70))
    sh = sh.filter(ImageFilter.GaussianBlur(max(1, size * .008)))
    img.paste(sh, (int(x * W - sh.width / 2), int(y * H - sh.height * .55)), sh)
    if spr.mode == "RGBA":
        img.paste(spr, (px, py), spr)
    else:
        img.paste(spr, (px, py))


def _draw_prop(img, cfg, si, p, t, dur, W, H, scale):
    t0, t1 = p.get("t0"), p.get("t1")
    if t0 is not None and t < t0:
        return
    if t1 is not None and t > t1:
        return
    st = _merge_state({"x": p["x"], "y": p["y"], "size": p["size"], "rot": p.get("rot", 0), "alpha": p.get("alpha", 1.0), "opt": p.get("opt") or {}}, p.get("keys"), t)
    size = max(8, int(_f(st.get("size"), 400) * scale))
    k = 1.0
    if t0 is not None and t - t0 < .16:
        u = (t - t0) / .16
        k = .7 + .3 * (1 + 2.2 * (u - 1) ** 3 + 1.2 * (u - 1) ** 2) if u < 1 else 1.0
        k = max(.5, k)
    if t1 is not None and t1 - t < .12:
        k *= max(0.0, (t1 - t) / .12)
    if k < .02:
        return
    size = max(8, int(size * k))
    im = _call_prop(p["kind"], st.get("opt") or {}, size, t)
    if im is None:
        return
    rot = _f(st.get("rot"), 0)
    if abs(rot) > .05:
        im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
    al = _f(st.get("alpha"), 1.0, 0, 1) * (min(1.0, k * 1.5))
    if al < .99:
        a_ = im.getchannel("A").point(lambda v: int(v * al))
        im = im.copy()
        im.putalpha(a_)
    img.paste(im, (int(st["x"] * W - im.width / 2), int(st["y"] * H - im.height / 2)), im)


def _compose(cfg, si, t, dur, starts, ov=None):
    """фон + актёры + реквизит + fx (до камеры) -> (RGB, post_fx_list)"""
    s = cfg["scenes"][si]
    W, H = cfg["size"]
    fps = cfg["fps"]
    scale = H / BASE_H
    bgname = (ov or {}).get("bg") or s["bg"]
    bgopt = dict(s.get("bg_opt") or {})
    if ov and ov.get("bg_opt"):
        bgopt.update(ov["bg_opt"])
    if s.get("bg_keys"):
        bgopt = _merge_state({"opt": bgopt}, [[k[0], {"opt": k[1]}] for k in s["bg_keys"]], t, True).get("opt", bgopt)
    bg = _call_bg(bgname, (W, H), bgopt or None, t)
    if bg.size != (W, H):
        bg = bg.resize((W, H), Image.BILINEAR)
    img = bg.convert("RGB") if bg.mode != "RGB" else bg.copy()
    br = s["cam"].get("blur_bg", 0)
    if br > .2:
        img = img.filter(ImageFilter.GaussianBlur(br * scale))
    props = s.get("props") or []
    for p in sorted(props, key=lambda p: p.get("z", 5)):
        if p.get("z", 5) < 5:
            _draw_prop(img, cfg, si, p, t, dur, W, H, scale)
    if s.get("stick"):
        sw = _mod("SW")
        if sw:
            sw.draw_scene(img, cfg, s, t, dur, _talk_value(cfg, si, t, starts, s, fps))
    acts = list(enumerate(s.get("actors") or []))
    acts.sort(key=lambda ia: _lerp(ia[1]["y0"], ia[1]["y1"], .5))
    for ai, a in acts:
        _draw_actor(img, cfg, si, a, ai, t, dur, starts, fps, W, H, scale)
    for p in sorted(props, key=lambda p: p.get("z", 5)):
        if p.get("z", 5) >= 5:
            _draw_prop(img, cfg, si, p, t, dur, W, H, scale)
    post = []
    for e in s.get("fx") or []:
        te = t - e["t"]
        if te < 0 or te > e["dur"]:
            continue
        if e["kind"] == "flash" or e.get("top"):
            post.append(e)
            continue
        params = {"x": e["x"], "y": e["y"], "dur": e["dur"], "seed": e.get("seed", _seed(e["kind"], e["t"])), "amp": e["amp"]}
        for k in ("color", "size", "n"):
            if k in e:
                params[k] = e[k]
        lay = _call_fx(e["kind"], te, params, (W, H))
        if lay is not None:
            img.paste(lay, (0, 0), lay)
    return img, post


def _cam_state(s, t, dur, fps, W, H):
    cam = s["cam"]
    ks = cam.get("keys") or []
    if ks:
        if t <= ks[0][0]:
            z, cx, cy = ks[0][1:4]
        elif t >= ks[-1][0]:
            z, cx, cy = ks[-1][1:4]
        else:
            z = cx = cy = 1
            for i in range(1, len(ks)):
                if t < ks[i][0]:
                    a, b = ks[i - 1], ks[i]
                    k = _ease((t - a[0]) / max(1e-6, b[0] - a[0]))
                    z, cx, cy = [_lerp(a[j], b[j], k) for j in (1, 2, 3)]
                    break
    else:
        u = _ease(t / max(1e-6, dur)) if False else max(0.0, min(1.0, t / max(1e-6, dur)))
        z = _lerp(cam["zoom"][0], cam["zoom"][1], u)
        cx = _track(cam.get("cx", .5), t, dur, .5)
        cy = _track(cam.get("cy", .5), t, dur, .5)
        cx, cy = _f(cx, .5), _f(cy, .5)
    fi = int(round(t * fps))
    kx = ky = 0.0
    for k in cam.get("kicks") or []:
        f0 = int(round(k["t"] * fps))
        d = fi - f0
        if 0 <= d < 7:
            sg = 1 if d % 2 == 0 else -1
            amp = k.get("amp", 1.0) * 3.0 * (1 - d / 7.0) * (W / 720.0)
            kx += sg * amp
            ky += -sg * amp * .6
    for pn in cam.get("punch") or []:
        d = (t - pn["t"]) * fps
        if 0 <= d < 14:
            env = (d / 3.0) if d < 3 else max(0.0, 1 - (d - 3) / 11.0)
            z *= 1 + pn.get("amp", .06) * _ease(env) if d < 3 else 1 + pn.get("amp", .06) * (env ** 1.5)
    th = math.radians(cam.get("dutch", 0))
    for k in cam.get("kicks") or []:
        d = fi - int(round(k["t"] * fps))
        if 0 <= d < 7:
            th += math.radians(.2 * (1 if d % 2 == 0 else -1) * k.get("amp", 1.0) * (1 - d / 7.0))
    return z, cx, cy, kx, ky, th


def _apply_cam(img, z, cx, cy, kx, ky, th, W, H):
    if abs(z - 1) < 1e-4 and abs(kx) < .01 and abs(ky) < .01 and abs(th) < 1e-5:
        return img
    margin = 1.0 + 2.0 * (abs(kx) / W + abs(ky) / H) + abs(math.sin(th)) * (H / float(W) + 1.0) * 1.05
    z = max(1.0, z) * margin
    hw, hh = W / (2.0 * z), H / (2.0 * z)
    sx = max(hw, min(W - hw, cx * W)) + kx
    sy = max(hh, min(H - hh, cy * H)) + ky
    c, s_ = math.cos(th) / z, math.sin(th) / z
    a, b, d, e = c, -s_, s_, c
    cc = sx - (a * W / 2.0 + b * H / 2.0)
    ff = sy - (d * W / 2.0 + e * H / 2.0)
    return img.transform((W, H), Image.AFFINE, (a, b, cc, d, e, ff), resample=Image.BICUBIC)


def _color_match(img, cm):
    """цвет и контраст как у образца: яркость и цветность кадра подтягиваются к средним и разбросу плана образца (в YCbCr), amt 0..1"""
    if not cm or cm.get("amt", 0) <= 0.01:
        return img
    a = np.asarray(img.convert("YCbCr"), np.float32)
    out = a.copy()
    amt = cm["amt"]
    for k, key in enumerate(("y", "cb", "cr")):
        m, sd = cm[key]
        ch = a[..., k]
        cur_m, cur_s = float(ch.mean()), float(ch.std()) + 1e-3
        gain = max(0.6, min(1.6, sd / cur_s))
        tgt = (ch - cur_m) * gain + m
        out[..., k] = ch + (tgt - ch) * amt
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "YCbCr").convert("RGB")


def _scene_frame(cfg, si, t, dur, starts):
    s = cfg["scenes"][si]
    W, H = cfg["size"]
    fps = cfg["fps"]
    sh = s.get("shift")
    z, cx, cy, kx, ky, th = _cam_state(s, t, dur, fps, W, H)

    def one(ov, gname):
        img, post = _compose(cfg, si, t, dur, starts, ov)
        img = _apply_cam(img, z, cx, cy, kx, ky, th, W, H)
        img = _call_grade(img, gname, s.get("grade_amount", 1.0), True)
        if s.get("color_match"):
            img = _color_match(img, s["color_match"])
        if cfg.get("captions") and s.get("text") and not s.get("no_caption"):
            sw = _mod("SW")
            if sw:
                va, vb = s.get("voice_a"), s.get("voice_b")
                ca, cb = ((va - starts[si], vb - starts[si]) if va is not None else (0.12, dur - 0.08))
                sw.caption_at(img, s["text"], ca, cb, t, cfg.get("caption_size", 0.075))
        return img, post
    if sh and t >= sh["t"] - 1e-9:
        u = (t - sh["t"]) / max(1e-6, sh["dur"])
        if u >= 1:
            img, post = one({"bg": sh["bg"], "bg_opt": sh.get("bg_opt")}, sh["grade"])
        else:
            a, post = one(None, s["grade"])
            b, _p = one({"bg": sh["bg"], "bg_opt": sh.get("bg_opt")}, sh["grade"])
            img = Image.blend(a, b, _ease(u))
    else:
        img, post = one(None, s["grade"])
    for e in post:
        te = t - e["t"]
        params = {"x": e["x"], "y": e["y"], "dur": e["dur"], "seed": e.get("seed", _seed(e["kind"], e["t"])), "amp": e["amp"]}
        for k in ("color", "size", "n"):
            if k in e:
                params[k] = e[k]
        lay = _call_fx(e["kind"], te, params, (W, H))
        if lay is None and e["kind"] == "flash":
            # запасной вариант: белая вспышка с затуханием 3 кадра
            k = max(0.0, 1 - te / e["dur"]) * min(1.0, e["amp"])
            img = Image.blend(img, Image.new("RGB", (W, H), (255, 255, 255)), k)
        elif lay is not None:
            img.paste(lay, (0, 0), lay)
    return img


def _transition(prev, cur, kind, u):
    """u 0..1 - прогресс перехода"""
    W, H = cur.size
    if kind == "flash":
        if u < .5:
            return Image.blend(prev, Image.new("RGB", (W, H), (255, 255, 255)), _ease(u * 2))
        return Image.blend(Image.new("RGB", (W, H), (255, 255, 255)), cur, _ease((u - .5) * 2))
    if kind == "dissolve":
        return Image.blend(prev, cur, _ease(u))
    if kind == "swipe":
        off = int(W * (1 - _ease(u)))
        out = prev.copy()
        out.paste(cur, (off, 0))
        return out
    if kind == "iris":
        r = int(math.hypot(W, H) / 2 * _ease(u))
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse((W // 2 - r, H // 2 - r, W // 2 + r, H // 2 + r), fill=255)
        out = prev.copy()
        out.paste(cur, (0, 0), m)
        return out
    return cur


def _scene_key(cfg, si):
    return json.dumps([cfg["scenes"][si], cfg["size"], cfg["chars"]], sort_keys=True, default=str)


def _prev_last(cfg, si, starts, durs):
    k = (hashlib.md5(_scene_key(cfg, si).encode("utf-8")).hexdigest(), si, durs[si])
    if k in _PL:
        return _PL[k]
    d = durs[si]
    im = _scene_frame(cfg, si, max(0.0, d - 1.0 / cfg["fps"]), d, starts)
    if len(_PL) > 4:
        _PL.clear()
    _PL[k] = im
    return im


def render_frame(cfg, si, t, dur=None):
    """один кадр: фон -> актёры (поза, шаги, моргание, выражения, talk) -> реквизит -> fx -> камера -> грейд -> переход; cfg после validate()"""
    starts, durs = scene_timing(cfg)
    if dur is None:
        dur = durs[si]
    im = _scene_frame(cfg, si, t, dur, starts)
    s = cfg["scenes"][si]
    trn = s.get("transition", "cut")
    win = _TRN_LEN.get(trn, 0)
    if si > 0 and win and t < win:
        prev = _prev_last(cfg, si - 1, starts, durs)
        im = _transition(prev, im, trn, t / win)
    return im


def preview(cfg, out_png, per=2, cols=6, size=(180, 320)):
    """контакт-лист: per кадров на сцену"""
    cfg, _ = validate(cfg)
    starts, durs = scene_timing(cfg)
    W, H = size
    cells = []
    for si, s in enumerate(cfg["scenes"]):
        for k in range(per):
            t = durs[si] * (k + .5) / per
            t = min(t, durs[si] - .02)
            im = render_frame(cfg, si, t, durs[si]).resize(size, Image.LANCZOS)
            d = ImageDraw.Draw(im, "RGBA")
            d.rectangle((0, 0, W, 16), fill=(0, 0, 0, 150))
            d.text((3, 2), "%d  %.1fs" % (si + 1, starts[si] + t), font=F.font(11), fill=(255, 255, 255))
            cells.append(im)
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (W + 4) + 4, rows * (H + 4) + 4), (20, 20, 24))
    for i, c in enumerate(cells):
        sheet.paste(c, (4 + (i % cols) * (W + 4), 4 + (i // cols) * (H + 4)))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    sheet.save(out_png)
    return out_png


# =====================================================================  РЕНДЕР
def render(cfg, out_mp4, W_out=720, H_out=1280, fps=30, ffmpeg="ffmpeg", voice_file=None, voice_fn=None, log=print, check=None, music=True, only=None):
    """voice_file - ГОТОВАЯ озвучка с 0.0 с (сцены режутся по voice_a/voice_b); иначе voice_fn(text, voice_id, wav_path) по сценам.
    -> {"out","dur","durs"}"""
    cfg, vi = validate(cfg)
    cfg["fps"] = int(fps) if fps else cfg["fps"]
    cfg, _left = check_and_fix(cfg, 2, log)
    vf = voice_file or cfg.get("voice_file")
    if vf and not os.path.exists(vf):
        log("файл озвучки не найден: %s" % vf)
        vf = None
    cfg["voice_file"] = vf
    cfg["_tok"] = hashlib.md5(os.urandom(8)).hexdigest()
    W, H = cfg["size"]
    work = tempfile.mkdtemp(prefix="cartoon2d_")
    voice = None
    scene_wavs = {}
    try:
        if vf:
            voice = F.read_wav(vf)
            if cfg["scenes"] and cfg["scenes"][-1].get("voice_b") is not None:
                last = cfg["scenes"][-1]
                spans = [(s["voice_a"], s["voice_b"]) for s in cfg["scenes"] if s.get("voice_a") is not None]
                if len(spans) == len(cfg["scenes"]):
                    st0 = _mid_bounds(spans)[-1]
                    last["_dur"] = round(max(last["dur"], len(voice) / float(SR) + .65 - st0), 3)
        elif voice_fn:
            vid = cfg.get("voice_id")
            for si, s in enumerate(cfg["scenes"]):
                if check:
                    check()
                txt = re.sub(r"\*", "", s.get("text") or "")
                if not txt:
                    continue
                p = os.path.join(work, "v%d.wav" % si)
                try:
                    voice_fn(txt, vid, p)
                    w = F.read_wav(p)
                except Exception as e:
                    log("голос не получился в сцене %d: %s" % (si + 1, str(e)[:100]))
                    continue
                scene_wavs[si] = w
                s["_dur"] = round(max(s["dur"] + s.get("hold_last", 0), .25 + len(w) / float(SR) + .5), 3)
                _TTS_ENV[(cfg["_tok"], si)] = F.mouth_env(w, cfg["fps"], len(w) / float(SR))
        starts, durs = scene_timing(cfg)
        idx = list(range(len(cfg["scenes"]))) if not only else [i for i in only if 0 <= i < len(cfg["scenes"])]
        total = starts[-1] + durs[-1]
        mix, _vo = _build_audio(cfg, starts, durs, voice, scene_wavs, music, log)
        mix = _finalize_loudness(mix, work, ffmpeg)
        # звук только выбранных сцен
        pieces = [mix[int(starts[i] * SR):int((starts[i] + durs[i]) * SR)] for i in idx]
        audio = np.concatenate(pieces) if pieces else mix
        apath = os.path.join(work, "a.wav")
        F.write_wav(apath, audio)
        tot_sel = sum(durs[i] for i in idx)
        log("сцен: %d, длина %.1f с" % (len(idx), tot_sel))
        os.makedirs(os.path.dirname(os.path.abspath(out_mp4)), exist_ok=True)
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(cfg["fps"]), "-i", "-", "-i", apath,
               "-vf", ("scale=%d:%d:flags=lanczos" % (W_out, H_out)) if (W_out, H_out) != (W, H) else "null", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
               "-pix_fmt", "yuv420p", "-ar", "44100", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", out_mp4]
        pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        cnt = 0
        totf = int(tot_sel * cfg["fps"])
        try:
            for si in idx:
                nf = int(round(durs[si] * cfg["fps"]))
                for fi in range(nf):
                    if check:
                        check()
                    tt = fi / float(cfg["fps"])
                    im = render_frame(cfg, si, tt, durs[si])
                    pr.stdin.write(im.tobytes())
                    cnt += 1
                    if cnt % (cfg["fps"] * 10) == 0:
                        log("рендер: %d%%" % (100 * cnt / max(1, totf)))
        finally:
            try:
                pr.stdin.close()
            except Exception:
                pass
            pr.wait()
        return {"out": out_mp4, "dur": tot_sel, "durs": [durs[i] for i in idx]}
    finally:
        shutil.rmtree(work, ignore_errors=True)
        for k in [k for k in _TTS_ENV if k[0] == cfg.get("_tok")]:
            _TTS_ENV.pop(k, None)


def post_check(video, ffmpeg, cfg, expect_voice=True):
    """проверка готового mp4: чёрные/замороженные кадры, длина, звук, громкость -> список проблем (пусто = ок)"""
    probs = []
    if not os.path.exists(video) or os.path.getsize(video) < 2000:
        return ["файл видео не создан или пустой"]
    try:
        r = subprocess.run([ffmpeg, "-hide_banner", "-i", video, "-vf", "blackdetect=d=0.25:pix_th=0.12,freezedetect=n=0.003:d=2.5", "-af", "volumedetect,ebur128=peak=true",
                            "-f", "null", "-"], capture_output=True, text=True, timeout=600)
        err = r.stderr or ""
    except Exception as e:
        return ["ffmpeg недоступен для проверки: %s" % str(e)[:80]]
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    dur = None
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    try:
        cfg2, _ = validate(cfg)
        st, du = scene_timing(cfg2)
        exp = st[-1] + du[-1]
        if dur is not None and abs(dur - exp) > 1.2 and not cfg.get("_partial"):
            probs.append("длина видео %.1f с, ожидалось %.1f с" % (dur, exp))
    except Exception:
        pass
    for mm in re.finditer(r"black_start:([\d.]+)\s+black_end:([\d.]+)", err):
        a, b = float(mm.group(1)), float(mm.group(2))
        probs.append("чёрный кадр/участок %.1f-%.1f с" % (a, b))
    fz = re.findall(r"freeze_start:\s*([\d.]+)", err)
    for a in fz[:4]:
        probs.append("кадр заморожен с %.1f с (>2.5 с без движения)" % float(a))
    has_a = "Audio:" in err.split("Output #0")[0] if "Output #0" in err else "Audio:" in err
    if not has_a:
        probs.append("нет звуковой дорожки")
    elif expect_voice:
        mv = re.search(r"mean_volume:\s*(-?[\d.]+) dB", err)
        mx = re.search(r"max_volume:\s*(-?[\d.]+) dB", err)
        if mv and float(mv.group(1)) < -32:
            probs.append("звук слишком тихий (среднее %s дБ)" % mv.group(1))
        if mx and float(mx.group(1)) > -0.3:
            probs.append("пики звука у 0 дБ (клиппинг)")
        li = re.findall(r"I:\s*(-?[\d.]+) LUFS", err)
        if li:
            v = float(li[-1])
            if v < -20 or v > -10:
                probs.append("громкость %.1f LUFS (цель около -14)" % v)
    return probs


# =====================================================================  ОБРАЗЦЫ-РОЛИКИ
_PH_SEGS = [[0, 2.08], [2.32, 4.4], [4.91, 5.98], [6.46, 8.6], [8.94, 10.87], [11.24, 15.28], [15.72, 21.82], [22.3, 26.72], [26.96, 29.54], [29.98, 31.29],
            [32.08, 34.13]]
_PH_TEXT = ["Қазір сағат түнгі 12-ден асты,", "ал сен әлі телефон шұқылап жатырсың ба?", "Онда мынаны тыңда!", "Қараңғыда телефонның көк жарығы миға",
            "\"қазір таң түс\" деген сигнал береді.", "Сенің ағзаңдағы ұйқы гормоны — мелатонин 100%-ға тоқтайды",
            "Нәтижесінде таңертең 8 сағат ұйықтасаң да, өзіңді 100 жастағы шал сияқты шаршаңқы сезінесің.",
            "Одан құтылу үшін телефон баптауынан \"Түнгі режимді\" (Night Shift) дәл қазір қосып қой.", "Бұл видеоны түнімен ұйықтамайтын досыңа жібер!",
            "Сен сағат нешеде ұйықтайсың?"]


def sample_bridge():
    """«Мост, который сломали шагом»: 4 сцены, 25 с (тайминги из vid/BRIEF2.md). Сцены - только cfg-JSON поверх модулей A/B/C"""
    chars = {
        "soldier": mk_look(skin="#e3b48a", hair="short", hair_color="#3a2a22", top="#2c4a8c", pants="#ecebf0", shoes="#1b1a1f", hat="shako_tall", outfit="soldier"),
        "soldier2": mk_look(skin="#d9a77a", hair="short", hair_color="#1d1a1a", top="#2c4a8c", pants="#ecebf0", shoes="#1b1a1f", hat="shako", mustache="plain", outfit="soldier"),
        "whistler": mk_look(skin="#e8b98f", hair="short", hair_color="#6a4a2a", top="#2c4a8c", pants="#ecebf0", shoes="#1b1a1f", hat="shako", mustache="walrus", outfit="soldier",
                            build="stout"),
        "officer": mk_look(skin="#e8b98f", hair="short", hair_color="#4a3a30", top="#8c1f2a", pants="#ecebf0", shoes="#1b1a1f", hat="shako_tall", mustache="handlebar",
                           outfit="officer", build="stout", age="adult"),
    }
    cam1 = {"zoom": [1.0, 1.06], "cx": .5, "cy": .55, "kicks": [], "punch": []}
    s1 = {"dur": 6.5, "text": "Колонна идёт по мосту строем.", "bg": "bridge_day", "bg_opt": {"pal": "day", "sway": 0}, "bg_keys": [[4.4, {"sway": 0}], [6.5, {"sway": 3}]],
          "grade": "day", "mood": "tense",
          "actors": [
              {"char": "soldier", "x0": .26, "y0": .94, "x1": .26, "y1": .94, "size": 700, "act": "march", "rate": 2.0, "step_t0": .25, "expr": [[0, "neutral"]], "facing": 1},
              {"char": "soldier2", "x0": .5, "y0": .93, "x1": .5, "y1": .93, "size": 760, "act": "march", "rate": 2.0, "step_t0": .25, "expr": [[0, "neutral"]], "facing": 1},
              {"char": "officer", "x0": .76, "y0": .965, "x1": .76, "y1": .965, "size": 860, "act": "march", "rate": 2.0, "step_t0": .25, "facing": 1,
               "expr": [[0, "stern"], [5.0, "nervous"]], "sweat": [[0, 0], [5.0, 1]]}],
          "props": [], "fx": [{"kind": "dust", "t": .25 + .5 * k, "dur": .5, "x": .5, "y": .95, "amp": .6, "seed": k} for k in range(0, 12)] + [{"kind": "sweat", "t": 5.0, "dur": 1.5, "x": .76, "y": .5, "amp": 1}],
          "cam": cam1, "events": [], "transition": "cut"}
    s2 = {"dur": 6.0, "text": "Солдат свистит.", "bg": "bridge_day", "bg_opt": {"pal": "day"}, "bg_keys": [[4.5, {"sway": 0}], [5.0, {"sway": 2}]], "grade": "day", "mood": "calm",
          "actors": [{"char": "whistler", "x0": .5, "y0": .96, "x1": .5, "y1": .96, "size": 1000, "act": "stand", "facing": 1,
                      "expr": [[0, "smirk"], [.8, "whistle"], [1.05, "smirk"], [1.1, "whistle"], [1.35, "smirk"], [1.4, "whistle"], [1.65, "smirk"], [1.7, "whistle"],
                               [2.2, "smirk"], [2.4, "whistle"], [2.65, "smirk"], [2.7, "whistle"], [2.95, "smirk"], [3.0, "whistle"], [3.25, "smirk"], [3.3, "whistle"],
                               [3.85, "smirk"], [4.5, "nervous"]],
                      "brow": [[0, 0], [.8, 0], [1.7, .4], [2.2, 0], [3.3, .6], [3.9, 0]], "look": [[0, 0], [3.9, 0], [4.2, -1]], "lean": [[0, 0], [.8, 1], [1.7, -1], [3.3, 1.2], [4.5, 0]]}],
          "props": [], "fx": [], "cam": {"zoom": [1.0, 1.08], "cx": .5, "cy": .45}, "events": [], "transition": "cut"}
    ev3 = [{"t": 0.0, "sfx": "riser", "g": .6}, {"t": 1.6, "sfx": "tick", "g": .7}, {"t": 2.6, "sfx": "tick", "g": .7}, {"t": 3.6, "sfx": "crack", "g": 1.4}, {"t": 3.7, "sfx": "whoosh"},
           {"t": 3.8, "sfx": "thud", "g": 1.2}, {"t": 4.3, "sfx": "thud", "g": .7}]
    s3 = {"dur": 6.0, "text": "Болт не выдержал.", "bg": "bridge_deck_close", "bg_opt": {"pal": "day"}, "grade": "gray", "mood": "tense",
          "bg_keys": [[0, {"sway": 0}], [3.3, {"sway": 2}], [3.6, {"sway": 0.5}], [3.7, {"sway": 5}], [6.0, {"sway": 1}]],
          "actors": [], "props": [
              {"kind": "planks", "x": .5, "y": .78, "size": 520, "opt": {}, "z": 2, "keys": [[3.7, {"y": .78, "rot": 0}], [3.8, {"y": .8, "rot": 2}], [4.3, {"y": 1.1, "rot": 8}]]},
              {"kind": "chain", "x": .5, "y": .32, "size": 1000, "opt": {"sag": 0.0, "snap": 0}, "z": 3, "keys": [[3.0, {"opt": {"sag": .3}}], [3.6, {"opt": {"sag": .35, "snap": 0}}], [3.7, {"opt": {"sag": 1.0, "snap": 1}}]]},
              {"kind": "bolt", "x": .5, "y": .5, "size": 560, "opt": {"crack": 0.0, "broken": False}, "z": 4,
               "keys": [[0, {"opt": {"crack": 0.0}}], [3.3, {"opt": {"crack": .9}}], [3.6, {"opt": {"crack": 1.0, "broken": True}}]]},
              {"kind": "boots", "x": .5, "y": .9, "size": 420, "opt": {}, "z": 5, "t0": 3.8, "keys": [[3.8, {"y": .86, "rot": 0}], [4.1, {"y": .9, "rot": 6}], [4.5, {"y": .88, "rot": -6}],
                                                                                                      [5.0, {"y": .9, "rot": 4}], [6.0, {"y": .9, "rot": 0}]]}],
          "fx": [{"kind": "rust_crumbs", "t": .2, "dur": 3.0, "x": .5, "y": .45, "amp": 1.0}, {"kind": "flash", "t": 3.6, "dur": .1, "x": .5, "y": .5, "amp": 1.0},
                 {"kind": "sparks", "t": 3.6, "dur": 1.0, "x": .5, "y": .5, "amp": 1.2}, {"kind": "dust", "t": 3.8, "dur": 1.2, "x": .5, "y": .8, "amp": 1.0}],
          "cam": {"zoom": [1.0, 1.0], "cx": .5, "cy": .5, "keys": [[0, 1.0, .5, .5], [3.55, 1.07, .5, .5], [3.6, 1.07, .5, .5], [4.2, 1.0, .5, .55], [6.0, 1.02, .5, .55]], "kicks": [{"t": 3.6, "amp": 1.0}],
                  "punch": []}, "events": ev3, "transition": "cut"}
    hits = [1.8, 2.7, 3.6]
    ph = [[0, 0.0]]
    for h in hits:
        ph += [[h - .034, 0.0], [h, .5], [h + .13, 0.0]]
    s4 = {"dur": 6.5, "text": "Офицер прибивает табличку.", "bg": "bridge_golden", "bg_opt": {"pal": "golden"}, "grade": "golden", "mood": "warm",
          "actors": [{"char": "officer", "x0": .34, "y0": .97, "x1": .34, "y1": .97, "size": 960, "act": "hammer", "prop": "hammer", "phase": ph, "facing": 1,
                      "expr": [[0, "stern"], [.6, "pained"], [.9, "stern"], [1.75, "grin"], [1.9, "stern"], [2.65, "grin"], [2.8, "stern"], [3.55, "grin"], [3.75, "stern"], [4.4, "smile_closed"]],
                      "mouth": [[0, "auto"], [.6, "o_small"], [.9, "auto"], [1.8, "o_small"], [1.95, "auto"], [2.7, "o_small"], [2.85, "auto"], [3.6, "o_small"], [3.75, "auto"]],
                      "tilt": [[0, 0], [1.8, 0], [1.85, 3], [1.95, 0], [2.7, 0], [2.75, 3], [2.85, 0], [3.6, 0], [3.65, 3], [3.75, 0], [4.4, 0], [4.8, -5]],
                      "look": [[0, 0], [4.4, 0], [4.7, 1]]}],
          "props": [{"kind": "sign", "x": .76, "y": .55, "size": 400, "opt": {"nails": 0, "text": "НЕ ШАГАТЬ"}, "z": 3,
                     "keys": [[1.8, {"opt": {"nails": 1}, "rot": 0}], [1.85, {"rot": 3}], [1.95, {"rot": 0}], [2.7, {"opt": {"nails": 2}}], [2.75, {"rot": -3}], [2.85, {"rot": 0}],
                              [3.6, {"opt": {"nails": 3}}], [3.65, {"rot": 3}], [3.75, {"rot": 0}]]}],
          "fx": [{"kind": "sparks", "t": h, "dur": .17, "x": .66, "y": .55, "amp": .8, "seed": int(h * 10)} for h in hits] + [{"kind": "stars", "t": 4.8, "dur": .6, "x": .34, "y": .1, "amp": .8}],
          "cam": {"zoom": [1.0, 1.05], "cx": .55, "cy": .55, "kicks": [{"t": h, "amp": .6} for h in hits], "punch": []},
          "events": [{"t": h, "sfx": "hammer"} for h in hits] + [{"t": 4.8, "sfx": "sparkle", "g": .6}], "transition": "cut"}
    cfg = {"title": "Мост, который сломали шагом", "style": "cartoon", "size": [720, 1280], "fps": 30, "voice_file": None, "chars": chars, "scenes": [s1, s2, s3, s4]}
    return validate(cfg)[0]


def sample_phone_sleep(voice_file=None):
    """«Телефон перед сном»: 5 сцен, 35 с. Голос - готовая озвучка (казахская), сцены режутся по фразам"""
    vf = voice_file
    spans = [(0, 5.98), (6.46, 15.28), (15.72, 21.82), (22.3, 29.54), (29.98, 34.13)]
    ST = _mid_bounds(spans)
    chars = {
        "hero": mk_look(skin="#d9a77a", hair="bangs", hair_color="#14121a", top="#c9ccd3", top_stripes=True, pants="#1d2a4a", shoes=None, outfit="pajama", age="young"),
        "friend": mk_look(skin="#f5c9a0", hair="bangs", hair_color="#a88860", top="#c0392b", pants="#2a2f3a", shoes=None, outfit="hoodie", age="young"),
    }

    def R(i, ta):
        return round(ta - ST[i], 3)
    # S1
    s1 = {"dur": ST[1], "text": " ".join(_PH_TEXT[0:3]), "voice_a": 0.0, "voice_b": 5.98, "bg": "bedroom_night", "grade": "night", "mood": "tense", "light": {"mul": "#8fb8ff", "amt": .35, "side": 0.0},
          "actors": [{"char": "hero", "x0": .6, "y0": .97, "x1": .6, "y1": .97, "size": 950, "act": "lie_phone", "prop": "phone", "facing": 1,
                      "expr": [[0, "red_eyes"], [2.9, "yawn"], [3.2, "red_eyes"], [R(0, 4.91) - .03, "shock"], [R(0, 4.91) + 0.9, "worried"]], "look": [[0, 0], [R(0, 4.91) - .05, 0], [R(0, 4.91), 1]]}],
          "props": [{"kind": "wall_clock", "x": .5, "y": .22, "size": 520, "opt": {"time": "00:07"}, "z": 2, "keys": [[1.5, {"opt": {"time": "00:07"}}], [1.6, {"opt": {"time": "00:08"}}]]},
                    {"kind": "phone", "x": .52, "y": .6, "size": 330, "opt": {"screen": "feed", "glow": "#7fb8ff"}, "z": 6, "t0": R(0, 2.2)}],
          "fx": [{"kind": "glow_pulse", "t": 1.2, "dur": .8, "x": .5, "y": .22, "amp": .8, "color": "#7fb8ff"}, {"kind": "zzz", "t": 2.9, "dur": .6, "x": .5, "y": .4, "amp": .5}],
          "cam": {"zoom": [1.0, 1.0], "keys": [[0, 2.0, .5, .22], [R(0, 2.32) - .1, 2.0, .5, .22], [R(0, 2.32) + .4, 1.05, .5, .55], [R(0, 4.91) - .05, 1.1, .5, .55], [R(0, 4.91) + .2, 1.2, .5, .55], [ST[1], 1.12, .5, .55]],
                  "punch": [{"t": R(0, 4.91), "amp": .08}], "kicks": []},
          "events": [{"t": 0.3, "sfx": "tick"}, {"t": 1.6, "sfx": "tick"}, {"t": 1.6, "sfx": "ping", "g": .6}, {"t": 2.9, "sfx": "yawn", "g": .7}, {"t": R(0, 4.91), "sfx": "whoosh"}],
          "transition": "cut"}
    # S2
    d2 = ST[2] - ST[1]
    s2 = {"dur": d2, "text": " ".join(_PH_TEXT[3:6]), "voice_a": 6.46, "voice_b": 15.28, "bg": "infographic_navy", "grade": "night", "mood": "tense",
          "actors": [], "props": [
              {"kind": "eye", "x": .5, "y": .2, "size": 360, "opt": {"red": True}, "z": 5, "t1": R(1, 8.94)},
              {"kind": "phone", "x": .5, "y": .82, "size": 420, "opt": {"screen": "display", "glow": "#7fb8ff"}, "z": 5, "t1": R(1, 8.94)},
              {"kind": "blue_waves", "x": .5, "y": .5, "size": 520, "opt": {}, "z": 4, "t0": R(1, 6.46), "t1": R(1, 8.94)},
              {"kind": "brain", "x": .5, "y": .5, "size": 620, "opt": {"mood": "sleepy"}, "z": 5, "t0": R(1, 6.9), "t1": R(1, 11.0),
               "keys": [[R(1, 8.94) - .05, {"opt": {"mood": "sleepy"}}], [R(1, 8.94) + .1, {"opt": {"mood": "awake"}}]]},
              {"kind": "sun_burst", "x": .5, "y": .36, "size": 420, "opt": {}, "z": 6, "t0": R(1, 8.94), "t1": R(1, 11.0)},
              {"kind": "alarm_clock", "x": .78, "y": .22, "size": 240, "opt": {"ringing": True}, "z": 6, "t0": R(1, 9.2), "t1": R(1, 11.0)},
              {"kind": "battery_flask", "x": .5, "y": .5, "size": 800, "opt": {"pct": 100, "label": "Мелатонин", "moon": True}, "z": 5, "t0": R(1, 11.24),
               "keys": [[R(1, 11.24) + .2, {"opt": {"pct": 100}}], [R(1, 15.28), {"opt": {"pct": 0}}]]}],
          "fx": [{"kind": "rings", "t": R(1, 6.46), "dur": 2.4, "x": .5, "y": .8, "amp": .8, "color": "#7fb8ff"}, {"kind": "rays", "t": R(1, 8.94), "dur": 1.2, "x": .5, "y": .36, "amp": 1},
                 {"kind": "flash", "t": R(1, 15.28), "dur": .35, "x": .5, "y": .5, "amp": .8, "color": "#ff3030"}],
          "cam": {"zoom": [1.0, 1.0], "keys": [[0, 1.5, .5, .2], [R(1, 6.46), 1.5, .5, .22], [R(1, 8.5), 1.08, .5, .5], [R(1, 8.94) + .3, 1.3, .5, .4], [R(1, 11.24) - .1, 1.0, .5, .5],
                                              [R(1, 15.2), 1.1, .5, .5], [d2, 1.0, .5, .5]], "kicks": [{"t": R(1, 15.28), "amp": 1.2}], "punch": [{"t": R(1, 8.94), "amp": .07}]},
          "events": [{"t": R(1, 6.46), "sfx": "whoosh"}, {"t": R(1, 8.94), "sfx": "sparkle"}, {"t": R(1, 9.2), "sfx": "alarm", "g": .6}, {"t": R(1, 11.24), "sfx": "ping"},
                     {"t": R(1, 12.0), "sfx": "drain"}, {"t": R(1, 15.28), "sfx": "buzz"}, {"t": R(1, 15.28), "sfx": "thud", "g": .9}],
          "transition": "flash"}
    # S3
    d3 = ST[3] - ST[2]
    ag0, ag1 = R(2, 18.6), R(2, 19.4)
    s3 = {"dur": d3, "text": _PH_TEXT[6], "voice_a": 15.72, "voice_b": 21.82, "bg": "bedroom_morning", "grade": "gray", "mood": "sad",
          "actors": [{"char": "hero", "x0": .42, "y0": .96, "x1": .46, "y1": .96, "size": 980, "act": "shuffle_old", "facing": 1, "rate": 1.3, "t0": R(2, 19.5), "t1": d3,
                      "expr": [[0, "sleepy"], [.8, "red_eyes"], [ag0 - .05, "dazed"], [R(2, 20.2), "yawn"], [R(2, 21.0), "pained"]],
                      "age": [[0, 0.0], [ag0, 0.0], [ag1, 1.0]], "prop": None, "lean": [[0, 3], [ag1, 6], [d3, 10]], "tilt": [[0, 0], [R(2, 21.0), 0], [d3, -6]]}],
          "props": [{"kind": "alarm_clock", "x": .8, "y": .62, "size": 320, "opt": {"time": "08:00", "ringing": True}, "z": 3},
                    {"kind": "sign", "x": .22, "y": .25, "size": 240, "opt": {"text": "8 сағ"}, "z": 6, "t0": R(2, 15.72), "t1": R(2, 17.2)},
                    {"kind": "icon_zzz", "x": .3, "y": .45, "size": 180, "opt": {}, "z": 6, "t0": R(2, 15.8), "t1": R(2, 17.2)}],
          "fx": [{"kind": "shake_lines", "t": 0, "dur": 1.6, "x": .8, "y": .62, "amp": .6}, {"kind": "stars", "t": R(2, 17.2), "dur": .5, "x": .22, "y": .25, "amp": .6},
                 {"kind": "sweat", "t": ag1, "dur": 1.0, "x": .45, "y": .4, "amp": .8}],
          "cam": {"zoom": [1.0, 1.08], "cx": .5, "cy": .55, "kicks": [], "punch": [{"t": ag0, "amp": .06}]},
          "events": [{"t": 0, "sfx": "alarm", "g": .8}, {"t": R(2, 17.2), "sfx": "pop"}, {"t": ag0, "sfx": "boing"}, {"t": R(2, 20.2), "sfx": "yawn", "g": .8}],
          "transition": "dissolve"}
    # S4
    d4 = ST[4] - ST[3]
    t_on = R(3, 26.96)
    scr = [[0, {"opt": {"screen": "settings"}}], [R(3, 24.3), {"opt": {"screen": "display"}}], [R(3, 25.8), {"opt": {"screen": "nightshift_off"}}], [t_on, {"opt": {"screen": "nightshift_on", "glow": "#ffb347"}}]]
    s4 = {"dur": d4, "text": _PH_TEXT[7], "voice_a": 22.3, "voice_b": 29.54, "bg": "bedroom_night", "grade": "night", "mood": "calm",
          "shift": {"t": t_on, "dur": .33, "bg": "bedroom_warm", "grade": "warm"},
          "actors": [{"char": "hero", "x0": .5, "y0": .99, "x1": .5, "y1": .99, "size": 950, "act": "bed_sit", "facing": 1, "t0": 0, "t1": d4, "expr": [[0, "sleepy"], [t_on - .05, "relief"], [t_on + .5, "smile_closed"]]}],
          "props": [{"kind": "phone", "x": .5, "y": .55, "size": 1000, "opt": {"screen": "settings", "glow": "#7fb8ff"}, "z": 6, "keys": scr + [[t_on + .3, {"x": .5, "y": .55, "size": 1000}], [t_on + 1.1, {"x": .8, "y": .66, "size": 420}], [R(3, 29.3), {"x": .84, "y": .86, "size": 330}]]},
                    {"kind": "toggle", "x": .5, "y": .8, "size": 160, "opt": {"on": False}, "z": 7, "t0": R(3, 26.0), "t1": R(3, 27.8), "keys": [[t_on, {"opt": {"on": True}}]]}],
          "fx": [{"kind": "glow_pulse", "t": t_on, "dur": 1.2, "x": .5, "y": .55, "amp": 1.2, "color": "#ffb347"}, {"kind": "sparkle" if False else "stars", "t": t_on + .1, "dur": .8, "x": .5, "y": .5, "amp": .7}],
          "cam": {"zoom": [1.0, 1.0], "keys": [[0, 1.0, .5, .55], [t_on - .3, 1.12, .5, .6], [t_on + .6, 1.0, .5, .55], [R(3, 29.0), 1.05, .5, .6], [d4, 1.0, .5, .7]], "kicks": [{"t": t_on, "amp": .5}],
                  "punch": []},
          "events": [{"t": 1.2, "sfx": "click", "g": .6}, {"t": R(3, 24.3), "sfx": "click", "g": .6}, {"t": R(3, 25.8), "sfx": "click", "g": .6}, {"t": t_on, "sfx": "click"},
                     {"t": t_on + .05, "sfx": "sparkle", "g": .8}, {"t": R(3, 29.3), "sfx": "swipe", "g": .6}],
          "transition": "swipe"}
    # S5
    d5 = max(2.0, 35.0 - ST[4]) if True else 5
    s5 = {"dur": d5, "text": " ".join(_PH_TEXT[8:10]), "voice_a": 29.98, "voice_b": 34.13, "bg": "room_dark", "grade": "night", "mood": "warm",
          "actors": [{"char": "hero", "x0": .25, "y0": .98, "x1": .25, "y1": .98, "size": 620, "act": "hold_phone", "prop": "phone", "facing": 1, "expr": [[0, "smile_closed"]]},
                     {"char": "friend", "x0": .75, "y0": .98, "x1": .75, "y1": .98, "size": 620, "act": "sit", "prop": "phone", "facing": -1,
                      "expr": [[0, "yawn"], [R(4, 30.6) - .1, "sleepy"], [R(4, 31.0), "surprised_ok"], [R(4, 31.3), "smirk"]]}],
          "props": [{"kind": "send_plane", "x": .3, "y": .6, "size": 180, "opt": {}, "z": 7, "t0": R(4, 29.98), "t1": R(4, 30.7),
                     "keys": [[R(4, 29.98), {"x": .3, "y": .62, "rot": 20}], [R(4, 30.3), {"x": .5, "y": .38, "rot": 0}], [R(4, 30.65), {"x": .72, "y": .55, "rot": -30}]]},
                    {"kind": "notification_card", "x": .75, "y": .62, "size": 200, "opt": {}, "z": 7, "t0": R(4, 30.7), "t1": R(4, 32.0)},
                    {"kind": "clock_face", "x": .5, "y": .45, "size": 40, "opt": {"question": True, "moon": True, "hand_ticks": True}, "z": 8, "t0": R(4, 32.0),
                     "keys": [[R(4, 32.0), {"size": 60}], [R(4, 32.4), {"size": 760}], [d5, {"size": 800}]]}],
          "fx": [{"kind": "flash", "t": R(4, 32.0), "dur": .25, "x": .5, "y": .5, "amp": .7}, {"kind": "stars", "t": R(4, 31.3), "dur": .6, "x": .75, "y": .35, "amp": .6}],
          "cam": {"zoom": [1.0, 1.08], "cx": .5, "cy": .5, "kicks": [], "punch": [{"t": R(4, 32.0), "amp": .06}]},
          "events": [{"t": R(4, 29.98), "sfx": "whoosh"}, {"t": R(4, 30.65), "sfx": "buzz"}, {"t": R(4, 30.7), "sfx": "ping"}, {"t": R(4, 32.0), "sfx": "pop"}, {"t": R(4, 32.6), "sfx": "tick"},
                     {"t": R(4, 33.2), "sfx": "tick"}], "transition": "cut"}
    cfg = {"title": "Ұйықтар алдында телефон", "style": "cartoon", "size": [720, 1280], "fps": 30, "voice_file": vf, "chars": chars, "scenes": [s1, s2, s3, s4, s5]}
    return validate(cfg)[0]


if __name__ == "__main__":
    out = os.path.join(HERE, "_tests")
    os.makedirs(out, exist_ok=True)
    print("модули:", modules_status())
    c = sample_bridge()
    print("анализ:", analyze(c))
    preview(c, os.path.join(out, "bridge_preview.png"), per=2, cols=4)
    print("ok")
