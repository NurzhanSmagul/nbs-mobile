# -*- coding: utf-8 -*-
"""NBS PREMIUM v4.8: правки сцен для редактора «Студии»: динамика (резки и камера), пресеты камеры, быстрый предпросмотр кадров.
Всё работает над cfg-JSON движка cartoon2d (ИИ-код не выполняется)."""
import copy

try:
    import ref_video as RV
except Exception:
    RV = None

CAM_PRESETS = ["Не менять", "Без движения", "Медленный наезд", "Отъезд", "Панорама влево", "Панорама вправо", "Крупный план героя",
               "Резкий наезд (удар)", "Тряска", "Динамика (резки)"]
LEVELS = {"Спокойно": "calm", "Средне": "mid", "Быстро": "fast"}
_LV = {"calm": {"every": 3.4, "drift": .05, "punch": .03, "whoosh": False},
       "mid": {"every": 2.3, "drift": .08, "punch": .045, "whoosh": True},
       "fast": {"every": 1.5, "drift": .11, "punch": .06, "whoosh": True}}
FPS_DEF = 30


def _c2():
    import cartoon2d
    return cartoon2d


def _timing(cfg):
    try:
        return _c2().scene_timing(cfg)
    except Exception:
        starts, durs, t = [], [], 0.0
        for s in cfg.get("scenes", []):
            starts.append(t)
            durs.append(float(s.get("dur", 3.0)))
            t += durs[-1]
        return starts, durs


def _dur(cfg, si):
    return _timing(cfg)[1][si]


def _lerp(a, b, k):
    return a + (b - a) * k


def _target(s, t, d):
    """куда смотреть камере: голова первого героя, иначе самый заметный реквизит, иначе центр"""
    k = max(0.0, min(1.0, t / max(1e-6, d)))
    acts = s.get("actors") or []
    if acts:
        a = acts[0]
        x = _lerp(a.get("x0", .5), a.get("x1", a.get("x0", .5)), k)
        y0 = _lerp(a.get("y0", .95), a.get("y1", a.get("y0", .95)), k)
        return x, max(.15, min(.8, y0 - .68 * float(a.get("size", 800)) / 1280.0))
    props = [p for p in (s.get("props") or []) if p.get("size", 0) >= 200]
    if props:
        p = sorted(props, key=lambda q: (q.get("z", 0), q.get("size", 0)))[-1]
        return p.get("x", .5), p.get("y", .5)
    return .5, .45


def _framings(tx, ty, n, shift):
    """чередование планов: общий, крупный, средний, сбоку"""
    base = [(1.0, .5, .5), (1.55, tx, ty), (1.22, tx, min(.7, ty + .08)), (1.35, min(.8, max(.2, tx + .16)), ty),
            (1.7, tx, ty), (1.12, .5, .5), (1.3, min(.8, max(.2, tx - .16)), ty)]
    return [base[(i + shift) % len(base)] for i in range(n)]


def _cut_times(d, level, ref, start):
    """моменты резок внутри сцены (сек от начала сцены)"""
    lv = _LV[level]
    cuts = []
    if ref and ref.get("shots") and ref.get("dur", 0) > 1:
        # ритм образца берём в реальном времени (без растяжения); если образец короче ролика, его ритм повторяется по кругу
        rd = float(ref["dur"])
        bounds = [sh["a"] for sh in ref["shots"][1:]]
        k = 0
        while k * rd < start + d + 1:
            for b0 in ([0.0] if k else []) + bounds:
                t = k * rd + b0 - start
                if 0.7 < t < d - 0.7:
                    cuts.append(t)
            k += 1
    else:
        every = lv["every"]
        n = int(d // every)
        if d >= every * 1.3 and n >= 1:
            for j in range(1, n + 1):
                t = d * j / float(n + 1)
                if 0.7 < t < d - 0.7:
                    cuts.append(round(t, 3))
    out = []
    for t in sorted(cuts):
        if not out or t - out[-1] >= 0.8:
            out.append(round(t, 3))
    return out


def dynamize(cfg, level="mid", ref=None, scenes=None, force=False, whoosh=None):
    """Делает кадры динамичнее: внутри сцены добавляет резки между планами (общий / крупный / средний), плавный дрейф камеры между
    резками, удар камеры на резке и звук «вжух». Если задан ref (анализ видео-образца), резки ставятся в том же ритме, что у образца.
    Сцены, где камера уже расписана вручную (6 и больше ключей), не трогаем, если не force. -> (cfg, число изменённых сцен)"""
    cfg = copy.deepcopy(cfg)
    lv = _LV.get(level, _LV["mid"])
    ws = lv["whoosh"] if whoosh is None else whoosh
    fps = int(cfg.get("fps") or FPS_DEF)
    one = 1.0 / fps
    scs = cfg.get("scenes") or []
    starts, durs = _timing(cfg)
    changed = 0
    for si, s in enumerate(scs):
        if scenes is not None and si not in scenes:
            continue
        cam = s.setdefault("cam", {})
        if not force and (len(cam.get("keys") or []) >= 6 or _jump_cuts(s)):
            continue
        d = durs[si]
        cuts = _cut_times(d, level, ref, starts[si])
        edges = [0.0] + cuts + [d]
        tx, ty = _target(s, d * .5, d)
        fr = _framings(tx, ty, len(edges) - 1, si)
        keys = []
        for i in range(len(edges) - 1):
            ta, tb = edges[i], edges[i + 1]
            z, cx, cy = fr[i]
            if i == 0 and not cuts:
                z, cx, cy = 1.0, .5, .5
            sign = 1 if (i + si) % 2 == 0 else -1
            keys.append([round(ta, 3), round(z, 3), round(cx, 3), round(cy, 3)])
            keys.append([round(max(ta + one, tb - one), 3), round(z + lv["drift"], 3), round(max(.15, min(.85, cx + sign * .03)), 3), round(cy, 3)])
        if keys[-1][0] < d:
            keys.append([round(d, 3), keys[-1][1], keys[-1][2], keys[-1][3]])
        fixed = []
        for k in keys:
            if fixed and k[0] <= fixed[-1][0]:
                k[0] = round(fixed[-1][0] + 0.001, 3)
            fixed.append(k)
        cam["keys"] = fixed
        pun = [p for p in (cam.get("punch") or []) if not p.get("_dyn")]
        evs = s.setdefault("events", [])
        for tc in cuts:
            pun.append({"t": round(tc, 3), "amp": lv["punch"], "_dyn": 1})
            if ws and not any(abs(e.get("t", -9) - tc) < 0.12 for e in evs):
                evs.append({"t": round(tc, 3), "sfx": "whoosh", "g": 0.5})
        cam["punch"] = pun
        changed += 1
    return cfg, changed


def apply_preset(cfg, si, name):
    """пресет камеры для одной сцены (на месте). «Динамика (резки)» делает dynamize(...), он возвращает новый cfg, поэтому вызывается из редактора"""
    s = cfg["scenes"][si]
    d = _dur(cfg, si)
    cam = s.setdefault("cam", {})
    cam["kicks"] = [k for k in (cam.get("kicks") or []) if not k.get("_ed")]
    tx, ty = _target(s, d * .5, d)
    if name == "Без движения":
        cam["keys"] = []
        cam["zoom"] = [1.0, 1.0]
        cam["cx"], cam["cy"] = .5, .5
        cam["punch"] = []
    elif name == "Медленный наезд":
        cam["keys"] = [[0, 1.0, .5, .5], [round(d, 3), 1.28, tx, ty]]
    elif name == "Отъезд":
        cam["keys"] = [[0, 1.45, tx, ty], [round(d, 3), 1.0, .5, .5]]
    elif name == "Панорама влево":
        cam["keys"] = [[0, 1.25, .62, .5], [round(d, 3), 1.25, .38, .5]]
    elif name == "Панорама вправо":
        cam["keys"] = [[0, 1.25, .38, .5], [round(d, 3), 1.25, .62, .5]]
    elif name == "Крупный план героя":
        cam["keys"] = [[0, 1.5, tx, ty], [round(d, 3), 1.65, tx, ty]]
    elif name == "Резкий наезд (удар)":
        cam["keys"] = [[0, 1.0, .5, .5], [round(max(.1, d * .5 - .03), 3), 1.0, .5, .5], [round(d * .5, 3), 1.4, tx, ty], [round(d, 3), 1.5, tx, ty]]
        cam["punch"] = [{"t": round(d * .5, 3), "amp": .07}]
    elif name == "Тряска":
        ks, t = [], .15
        while t < d - .1:
            ks.append({"t": round(t, 3), "amp": 1.0, "_ed": 1})
            t += .45
        cam["kicks"] = (cam.get("kicks") or []) + ks


def _jump_cuts(s):
    """число резких смен плана (два ключа камеры рядом по времени с разным планом)"""
    ks = (s.get("cam") or {}).get("keys") or []
    return sum(1 for i in range(1, len(ks)) if ks[i][0] - ks[i - 1][0] < 0.1 and (abs(ks[i][1] - ks[i - 1][1]) > 0.1 or abs(ks[i][2] - ks[i - 1][2]) > 0.1))


def scene_cam_label(s):
    ks = (s.get("cam") or {}).get("keys") or []
    n = len(ks)
    j = _jump_cuts(s)
    if j:
        return "резки (%d)" % j
    if n >= 2:
        z0, z1 = ks[0][1], ks[-1][1]
        return "наезд" if z1 > z0 + .05 else ("отъезд" if z1 < z0 - .05 else "панорама")
    return "статично"


# ---------------------------------------------------------------- предпросмотр

def small_cfg(cfg, width=270):
    """копия cfg для быстрого предпросмотра: тот же кадр, но маленький размер"""
    c = copy.deepcopy(cfg)
    W, H = (c.get("size") or [720, 1280])
    w = int(width) // 2 * 2
    c["size"] = [w, int(round(w * H / float(W))) // 2 * 2]
    c2, _ = _c2().validate(c)
    return c2


def frame(cfg, si, t, width=270):
    """один кадр сцены si в момент t (сек от начала сцены) -> PIL.Image"""
    c = small_cfg(cfg, width)
    d = _c2().scene_timing(c)[1][si]
    t = max(0.0, min(d - 1.0 / max(1, c.get("fps", 30)), float(t)))
    return _c2().render_frame(c, si, t, d)


def frames(cfg, si, fps=10, width=240, t0=0.0, t1=None, progress=None):
    """кадры для проигрывания сцены в окне предпросмотра -> (список PIL.Image, fps)"""
    c = small_cfg(cfg, width)
    d = _c2().scene_timing(c)[1][si]
    t1 = d if t1 is None else min(d, t1)
    n = max(1, int((t1 - t0) * fps))
    out = []
    for i in range(n):
        out.append(_c2().render_frame(c, si, min(d - 0.001, t0 + i / float(fps)), d).copy())
        if progress:
            progress(i + 1, n)
    return out, fps


def scene_rows(cfg):
    """строки таблицы редактора: (№, начало, длина, камера, фон, грейд)"""
    starts, durs = _timing(cfg)
    return [(i + 1, "%.1f" % starts[i], "%.1f" % durs[i], scene_cam_label(s), s.get("bg", ""), s.get("grade", ""))
            for i, s in enumerate(cfg.get("scenes", []))]


def set_fields(cfg, si, bg=None, grade=None, transition=None, expr=None):
    s = cfg["scenes"][si]
    if bg:
        s["bg"] = bg
    if grade:
        s["grade"] = grade
    if transition:
        s["transition"] = transition
    if expr and s.get("actors"):
        s["actors"][0]["expr"] = [[0, expr]]
    return cfg


# ---------------------------------------------------------------- по образцу

def segments_from_ref(ref, target=(2.5, 5.5)):
    """сцены по образцу: [[a, b], ...] в секундах образца"""
    return [[g[0], g[1]] for g in RV.groups(ref, target)]


def grade_from_ref(cfg, ref):
    """настроение (грейд) каждой сцены по яркости и цвету плана образца в тот же момент (ритм образца повторяется по кругу)"""
    cfg = copy.deepcopy(cfg)
    if not ref or not ref.get("shots"):
        return cfg
    starts, durs = _timing(cfg)
    for si, s in enumerate(cfg["scenes"]):
        tm = (starts[si] + durs[si] * .5) % float(ref["dur"])
        sh = [x for x in ref["shots"] if x["a"] <= tm < x["b"]] or [ref["shots"][-1]]
        s["grade"] = RV.grade_for(sh[0])
    return cfg


# ---------------------------------------------------------------- длительность и формат

_TKEYS = ("keys", "expr", "mouth", "age", "phase")


def _scale_node(o, k, top=False):
    """умножает на k все моменты времени внутри сцены (события, эффекты, ключи камеры/реквизита/героя)"""
    if isinstance(o, dict):
        for key in list(o.keys()):
            v = o[key]
            if key in ("t", "t0", "t1", "dur", "step_t0") and isinstance(v, (int, float)) and not isinstance(v, bool) and not (top and key == "dur"):
                o[key] = round(v * k, 4)
            elif key in _TKEYS and isinstance(v, list) and v and all(isinstance(x, (list, tuple)) and x and isinstance(x[0], (int, float)) for x in v):
                nv = []
                for x in v:
                    x = list(x)
                    x[0] = round(x[0] * k, 4)
                    nv.append([_scale_node(y, k) if isinstance(y, (dict, list)) else y for y in x])
                o[key] = nv
            elif isinstance(v, (dict, list)):
                o[key] = _scale_node(v, k)
    elif isinstance(o, list):
        return [_scale_node(x, k) if isinstance(x, (dict, list)) else x for x in o]
    return o


def fit_duration(cfg, total):
    """Подгоняет общую длину ролика под total секунд: растягивает или сжимает сцены (вместе с их событиями и ключами).
    Сцены, привязанные к озвучке (voice_a/voice_b), трогать нельзя: их длину задаёт файл голоса.
    -> (cfg, ok, сообщение)"""
    cfg = copy.deepcopy(cfg)
    scs = cfg.get("scenes") or []
    if not scs:
        return cfg, False, "Сценарий пуст."
    if any(s.get("voice_a") is not None or s.get("fixed") for s in scs):
        starts, durs = _timing(cfg)
        return cfg, False, "Длину задаёт озвучка (%.1f с): её нельзя растянуть. Возьмите другой файл голоса." % sum(durs)
    total = float(total)
    cur = sum(float(s.get("dur", 3)) for s in scs)
    if total < len(scs) * 1.2:
        return cfg, False, "Слишком коротко для %d сцен: нужно не меньше %.0f с." % (len(scs), len(scs) * 1.2)
    k = total / max(1e-6, cur)
    for s in scs:
        d0 = float(s.get("dur", 3))
        _scale_node(s, k, top=True)
        s["dur"] = round(d0 * k, 3)
    return cfg, True, "Длина ролика: %.1f с (было %.1f с)." % (total, cur)


def even_segments(total, per=4.0):
    """без озвучки и образца: равные сцены по ~per секунд на общую длину total"""
    n = max(1, int(round(float(total) / per)))
    return [[round(total * i / n, 3), round(total * (i + 1) / n, 3)] for i in range(n)]


def landscape(size):
    return size[0] > size[1]


def set_format(cfg, w, h):
    """внутренний размер композиции: горизонтальный 1280x720, вертикальный 720x1280 (меньше выходного размера не берём)"""
    cfg = copy.deepcopy(cfg)
    cfg["size"] = [1280, 720] if w > h else [720, 1280]
    return cfg


# ---------------------------------------------------------------- фоны

BG_WORDS = [
    (("мост", "bridge", "переправ"), "bridge_day"),
    (("болт", "доск", "цепь", "ремонт", "трещин", "крупн"), "bridge_deck_close"),
    (("закат", "золот", "вечер"), "bridge_golden"),
    (("будильник", "проснул", "утро", "утром", "рассвет", "таң", "таңертең", "морning"), "bedroom_morning"),
    (("спальн", "кроват", "постел", "подушк", "ночь", "ночью", "сон", "спать", "телефон", "ұйқ", "түн", "bed"), "bedroom_night"),
    (("комнат", "тёмн", "темн", "room"), "room_dark"),
    (("улиц", "площад", "город", "прохож", "street"), "street_cobble_day"),
    (("река", "рек", "вода", "озеро", "лодк", "river"), "river_day"),
    (("парк", "сад", "дерев", "лес", "прогулк", "park"), "park_golden"),
    (("сверху", "панорам", "дрон", "aerial"), "aerial_town_day"),
    (("небо", "облак", "полёт", "sky"), "sky_clouds"),
]
INFO_BG = {"тревог": "infographic_dark_red", "опасн": "infographic_dark_red", "красн": "infographic_dark_red", "вред": "infographic_dark_red",
           "тёпл": "infographic_warm", "тепл": "infographic_warm", "польз": "infographic_warm", "совет": "infographic_warm", "решение": "infographic_warm"}
_PAL_VARIANTS = ["day", "golden", "warm", "night"]


def bg_key(s):
    return s.get("bg", ""), (s.get("bg_opt") or {}).get("pal", "")


def bg_label(key):
    name, pal = key
    if name.startswith("file:"):
        import os
        return "своя картинка: " + os.path.basename(name[5:])
    return name + (" (%s)" % pal if pal else "")


def bg_plan(cfg):
    """какие фоны нужны ролику -> список (ключ, [номера сцен с 1]) в порядке появления"""
    order, mp = [], {}
    for i, s in enumerate(cfg.get("scenes", []), 1):
        k = bg_key(s)
        if k not in mp:
            mp[k] = []
            order.append(k)
        mp[k].append(i)
    return [(k, mp[k]) for k in order]


def bg_report(cfg):
    pl = bg_plan(cfg)
    n = len(cfg.get("scenes", []))
    return "Для %d сцен нужно разных фонов: %d." % (n, len(pl))


def _pick_for_scene(s, style):
    wh = str(s.get("note_where", "")).lower()
    if wh and style != "infographic":
        for words, b in BG_WORDS:
            if any(w in wh for w in words):
                return b
    txt = " ".join(str(x) for x in (s.get("text", ""), s.get("note_frame", ""), " ".join(p.get("kind", "") for p in (s.get("props") or [])))).lower()
    if style == "infographic":
        for w, b in INFO_BG.items():
            if w in txt:
                return b
        return None
    for words, b in BG_WORDS:
        if any(w in txt for w in words):
            return b
    return None


def suggest_backgrounds(cfg, style="cartoon", want=None):
    """Подбирает фон каждой сцены по тексту и предметам; если задано want, делает ровно столько разных фонов (по возможности):
    лишние фоны заменяются самыми близкими из оставшихся, недостающие получают другую палитру (день, закат, вечер, ночь) того же места.
    Свои картинки (file:) не трогает. -> (cfg, сообщение)"""
    cfg = copy.deepcopy(cfg)
    if style == "stick":
        return cfg, "Фоны «Стикмен-хроники» задаёт сценарий и режиссёры; их можно менять в редакторе."
    scs = cfg.get("scenes", [])
    for s in scs:
        cur = str(s.get("bg", ""))
        if cur.startswith("file:") or (cur and cur not in (("infographic_navy", "plain_gradient") if style == "infographic" else ("street_cobble_day", "plain_gradient"))):
            continue            # фон уже выбран осмысленно (генератором, агентом или вами): не перебиваем
        b = _pick_for_scene(s, style)
        if b:
            s["bg"] = b
    pl = bg_plan(cfg)
    msg = bg_report(cfg)
    if not want or want < 1:
        return cfg, "Фоны подобраны. " + msg
    want = int(want)
    if len(pl) > want:
        # оставляем самые частые, остальные переводим на ближайший по семейству (bedroom/bridge/infographic...) или на самый частый
        ranked = sorted(pl, key=lambda x: -len(x[1]))
        keep = [k for k, _ in ranked[:want]]
        for k, nums in pl:
            if k in keep:
                continue
            fam = k[0].split("_")[0]
            tgt = next((c for c in keep if c[0].split("_")[0] == fam), keep[0])
            for n in nums:
                scs[n - 1]["bg"], scs[n - 1]["bg_opt"] = tgt[0], dict(scs[n - 1].get("bg_opt") or {}, **({"pal": tgt[1]} if tgt[1] else {}))
    elif len(pl) < want:
        # размножаем самые частые фоны другими палитрами
        guard = 0
        while len(bg_plan(cfg)) < want and guard < 40:
            guard += 1
            cur = sorted(bg_plan(cfg), key=lambda x: -len(x[1]))
            k, nums = cur[0]
            if len(nums) < 2:
                break
            used = set(kk[1] for kk, _n in bg_plan(cfg) if kk[0] == k[0])
            var = next((p for p in _PAL_VARIANTS if p not in used), None)
            if not var or str(k[0]).startswith("file:"):
                break
            n = nums[len(nums) // 2]
            sc = scs[n - 1]
            sc["bg_opt"] = dict(sc.get("bg_opt") or {}, pal=var)
    final = bg_plan(cfg)
    note = "" if len(final) == want else " (ровно %d не получилось: сцен мало или места одинаковые, вышло %d)" % (want, len(final))
    return cfg, "Фоны подобраны. " + bg_report(cfg) + note


def replace_bg(cfg, old_key, new_bg):
    """заменяет один фон на другой во всех сценах, где он стоит"""
    cfg = copy.deepcopy(cfg)
    n = 0
    for s in cfg.get("scenes", []):
        if bg_key(s) == old_key:
            s["bg"] = new_bg
            o = dict(s.get("bg_opt") or {})
            o.pop("pal", None)
            s["bg_opt"] = o
            n += 1
    return cfg, n


def _shot_at(ref, tm):
    tm = tm % float(ref["dur"])
    sh = [x for x in ref["shots"] if x["a"] <= tm < x["b"]]
    return sh[0] if sh else ref["shots"][-1]


def bg_from_ref(cfg, ref):
    """Красит фоны по кадрам образца: палитра (день / закат / тепло / ночь) по цвету и яркости плана образца в тот же момент;
    у «простого градиента» берутся верхний и нижний цвета кадра; «инфографика» выбирает синий, красный или тёплый фон.
    Свои картинки не трогаются. Что нарисовано в кадре образца, программа не распознаёт: берутся только цвета.
    -> (cfg, сколько сцен перекрашено)"""
    cfg = copy.deepcopy(cfg)
    if cfg.get("style") == "stick":
        return cfg, 0
    if not ref or not ref.get("shots") or RV is None:
        return cfg, 0
    starts, durs = _timing(cfg)
    n = 0
    for si, s in enumerate(cfg.get("scenes", [])):
        bg = str(s.get("bg", ""))
        if bg.startswith("file:"):
            continue
        sh = _shot_at(ref, starts[si] + durs[si] * .5)
        o = dict(s.get("bg_opt") or {})
        if bg == "plain_gradient":
            o["c0"], o["c1"] = sh.get("top", "#1d2a5a"), sh.get("bot", "#0b1030")
        elif bg.startswith("infographic"):
            s["bg"] = RV.infographic_bg_for(sh)
        else:
            o["pal"] = RV.pal_for(sh)
        s["bg_opt"] = o
        n += 1
    return cfg, n


def bg_proposal_text(old_cfg, new_cfg):
    """что изменится: старый и новый список фонов, для окна подтверждения"""
    a = ["  %s: сцены %s" % (bg_label(k), ", ".join(map(str, n))) for k, n in bg_plan(old_cfg)]
    b = ["  %s: сцены %s" % (bg_label(k), ", ".join(map(str, n))) for k, n in bg_plan(new_cfg)]
    return "Сейчас:\n" + "\n".join(a) + "\n\nБудет (%s):\n" % bg_report(new_cfg).rstrip(".") + "\n".join(b)


def split_long(segs, mx=7.0):
    """сцены не длиннее mx секунд: длинные делятся поровну (иначе кадр стоит слишком долго)"""
    out = []
    for a, b in segs:
        n = max(1, int((b - a) // mx + (1 if (b - a) % mx > mx * 0.35 else 0)))
        for i in range(n):
            out.append([round(a + (b - a) * i / n, 3), round(a + (b - a) * (i + 1) / n, 3)])
    return out
