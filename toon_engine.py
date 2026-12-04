# -*- coding: utf-8 -*-
"""NBS TOON ENGINE · «Мульт-истории»: любой текст -> мультфильм. Без ИИ и без API: авто-режиссёр по словарям,
картинка рисуется кодом в браузере (Edge/Chrome), звук синтезируется. Голос — по желанию (свой файл / системный / API).

    plan = direct(text, fmt='9x16', seed=0)            # раскадровка (dict)
    render(plan, 'out.mp4', voice={'mode': 'none'})    # ролик
Подсказки в тексте: [степь, ночь, дождь] — место/время/погода; [Айдар: батыр] — кто есть кто; «Имя: реплика» — диалог."""
import base64, json, math, os, re, subprocess, sys, tempfile, time, wave, hashlib
import numpy as np
import toon_words as TW

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 44100
NOWIN = 0x08000000 if sys.platform == 'win32' else 0
LEX = None
MOVES = ('walk', 'run', 'sneak', 'ride', 'fly', 'exit', 'flee')
WATERY = {'river', 'sea', 'beach', 'underwater', 'island', 'port', 'ship'}
ALLW = set('все всё вместе они бәрі барлығы all everyone together they everybody народ люди толпа халық'.split())
RIDEW = set('верхом сел села сели мінді мініп rode riding drove ехал поехал едет приехал уехал скакал прискакал поскакал летел полетел прилетел'.split())
MALE_A = set('никита илья лука фома кузьма саша миша дима вова петя ваня коля женя алёша алеша серёжа сережа абдулла мұса муса иса жора гоша паша лёша леша костя'.split())
ROLE_LOC = {'khan': 'steppe', 'batyr': 'steppe', 'shepherd': 'steppe', 'akyn': 'steppe', 'king': 'palace', 'queen': 'palace', 'prince': 'castle', 'princess': 'castle', 'knight': 'castle', 'doctor': 'hospital', 'nurse': 'hospital', 'teacher': 'classroom', 'student': 'classroom',
            'programmer': 'office', 'boss': 'office', 'business': 'office', 'pirate': 'ship', 'sailor': 'ship', 'astronaut': 'space', 'alien': 'space', 'farmer': 'farm', 'chef': 'kitchen', 'scientist': 'lab', 'judge': 'court', 'merchant': 'market', 'soldier': 'battlefield',
            'wizard': 'forest', 'witch': 'forest', 'hunter': 'forest', 'fisherman': 'river', 'monk': 'temple', 'elder': 'village', 'grandma': 'home', 'grandpa': 'village', 'mother': 'home', 'father': 'home', 'baby': 'home', 'police': 'city', 'thief': 'city', 'detective': 'city',
            'athlete': 'stadium', 'singer': 'stage', 'clown': 'stage', 'firefighter': 'city', 'pilot': 'airport', 'builder': 'city', 'robot': 'lab', 'ghost': 'cemetery', 'zombie': 'cemetery', 'cowboy': 'desert', 'beggar': 'market', 'rich': 'palace', 'servant': 'palace'}
ANIMAL_LOC = {'🐺': 'forest', '🦊': 'forest', '🐻': 'forest', '🐰': 'forest', '🦌': 'forest', '🦔': 'forest', '🐿️': 'forest', '🦉': 'forest', '🐟': 'underwater', '🐋': 'sea', '🦈': 'sea', '🐬': 'sea', '🐙': 'underwater', '🦀': 'beach', '🦁': 'desert', '🐘': 'jungle', '🐒': 'jungle',
              '🐅': 'jungle', '🦜': 'jungle', '🐊': 'river', '🐸': 'river', '🦆': 'river', '🐪': 'desert', '🐧': 'snow', '🐄': 'farm', '🐖': 'farm', '🐔': 'farm', '🐓': 'farm', '🐑': 'steppe', '🐎': 'steppe', '🦅': 'mountain', '🐐': 'mountain', '🐉': 'mountain', '🦖': 'jungle'}
INDOOR = {'home', 'kitchen', 'bedroom', 'classroom', 'office', 'hospital', 'shop', 'cafe', 'palace', 'prison', 'lab', 'library', 'court', 'temple', 'factory', 'gym', 'stage', 'bank', 'garage', 'train'}
AMB = {'steppe': 'wind', 'mountain': 'wind', 'desert': 'wind', 'snow': 'wind', 'road': 'wind', 'city': 'city', 'market': 'city', 'airport': 'city', 'sea': 'waves', 'beach': 'waves', 'port': 'waves', 'ship': 'waves', 'island': 'waves', 'river': 'waves', 'cave': 'night', 'cemetery': 'night', 'forest': 'night'}
OBJ_SIZE = {'🏠': 3.6, '🏰': 6.5, '🌉': 5, '⛺': 2.4, '🌳': 3.4, '🚢': 6, '✈️': 4.5, '🚀': 4.2, '🛸': 2.6, '🚂': 3, '🚌': 2.6, '🚚': 2.4, '🚜': 2, '🏥': 5, '🧱': 2.2, '🚗': 1.5, '🚲': 1.2, '🏍️': 1.4, '🚁': 2.6, '⛵': 2.6, '🛏️': 1.5, '🪑': 1.0, '🚪': 2.1, '🪟': 1.4, '🪜': 2.2,
            '🧳': 0.8, '📦': 0.8, '🪣': 0.6, '🧺': 0.6, '🪨': 0.8, '🕳️': 1.3, '🪵': 0.6, '🛒': 1.1, '📺': 0.9, '💻': 0.5, '🎁': 0.6, '🏆': 0.7, '🥁': 0.9, '🪞': 1.5, '🖼️': 1.0}


USER_SHAPES = None       # путь к файлу «мои предметы» (задаёт вкладка)
SHAPES = {}


def load_shapes():
    """Встроенные рецепты рисунков + выученные пользователем."""
    global SHAPES
    SHAPES = {}
    for p in (os.path.join(HERE, 'toonfilm', 'shapes.json'), USER_SHAPES):
        try:
            if p and os.path.exists(p):
                for k, v in json.load(open(p, encoding='utf-8')).items():
                    if _valid_shape(v.get('shape')):
                        SHAPES[k] = v
        except Exception:
            pass
    return SHAPES


def _valid_shape(sh):
    try:
        items = sh['items']
        if not isinstance(items, list) or not 1 <= len(items) <= 60:
            return False
        num = lambda v: isinstance(v, (int, float)) and -40 <= v <= 140
        col = lambda c: c is None or (isinstance(c, str) and re.match(r'^#[0-9a-fA-F]{6}$', c))
        for it in items:
            t = it.get('t')
            if t == 'e':
                ok = all(num(it.get(k)) for k in ('x', 'y', 'rx', 'ry'))
            elif t == 'r':
                ok = all(num(it.get(k)) for k in ('x', 'y', 'w', 'h'))
            elif t in ('p', 'l'):
                ok = isinstance(it.get('pts'), list) and 2 <= len(it['pts']) <= 40 and all(isinstance(q, list) and len(q) == 2 and num(q[0]) and num(q[1]) for q in it['pts'])
            else:
                ok = False
            if not ok or not col(it.get('f')) or not col(it.get('c')):
                return False
        return True
    except Exception:
        return False


def lex(reload=False):
    global LEX
    if LEX is None or reload:
        LEX = TW.Lex(load_shapes())
    return LEX


def unknown_words(text):
    """Слова, которых нет ни в одном словаре (кандидаты в новые предметы)."""
    L, seen = lex(), []
    for w in _tok(re.sub(r'\[[^\]]*\]', ' ', text)):
        lw = w.lower()
        if len(lw) >= 4 and not w[0].isupper() and not lw.isdigit() and lw not in TW.STOP and lw not in TW.PRONOUNS and lw not in TW.YOU and not L.find(w) and lw not in seen:
            seen.append(lw)
    return seen


def learn_objects(text, key, model=None, log=print):
    """ИИ (ключ Google AI Studio пользователя) пишет рецепты рисунков для незнакомых предметов из текста. Рецепт проверяется и
    сохраняется в «мои предметы» — дальше предмет рисуется кодом бесплатно. Возвращает список выученных слов."""
    words = unknown_words(text)[:60]
    if not words:
        return []
    if not USER_SHAPES:
        raise RuntimeError('не задан файл «мои предметы»')
    prompt = ('You design flat cartoon props for a 2D engine. From the word list pick ONLY concrete physical objects that can be drawn (max 6); skip verbs, adjectives, abstract words, people and animals. '
              'For each, return a drawing recipe on a 100x100 canvas (x right, y down, the object stands on the ground line y=100, centered at x=50, fills most of the canvas). '
              'Shapes: {"t":"e","x","y","rx","ry","f"} ellipse; {"t":"r","x","y","w","h","r","f"} rounded rect; {"t":"p","pts":[[x,y],...],"f"} polygon; {"t":"l","pts":[[x,y],...],"w","c"} line. '
              'Colors are "#rrggbb". Add "s":0 to a shape to draw it without outline (details, highlights). Draw back parts first. 6-25 shapes per object. '
              'Return JSON: {"objects":[{"name":"latin_id","stems":"word stems in the story language, 2-4 inflection-free prefixes, plus english word","size":height in meters,"shape":{"items":[...]}}]}.\n'
              'Story: %s\nWords: %s') % (text[:1500], ', '.join(words))
    url = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent' % (model or os.environ.get('NBS_TOON_AI_MODEL') or 'gemini-2.5-flash')
    body = {'contents': [{'parts': [{'text': prompt}]}], 'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.4}}
    res = json.loads(_post(url, body, {'Content-Type': 'application/json', 'x-goog-api-key': key}, 120).decode('utf-8'))
    data = json.loads(res['candidates'][0]['content']['parts'][0]['text'])
    try:
        mine = json.load(open(USER_SHAPES, encoding='utf-8')) if os.path.exists(USER_SHAPES) else {}
    except Exception:
        mine = {}
    done = []
    for o in (data.get('objects') or [])[:6]:
        name = re.sub(r'[^a-z0-9_]', '', str(o.get('name', '')).lower())[:24]
        stems = ' '.join(s for s in re.findall(r"[^\W\d_]{3,20}", str(o.get('stems', '')).lower())[:6])
        try:
            size = min(6.0, max(0.2, float(o.get('size', 0.7))))
        except Exception:
            size = 0.7
        if name and stems and _valid_shape(o.get('shape')):
            mine[name] = {'stems': stems, 'size': size, 'shape': {'items': o['shape']['items']}}
            done.append(stems.split()[0])
        else:
            log('рецепт отклонён проверкой: %s' % (name or '?'))
    if done:
        json.dump(mine, open(USER_SHAPES, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        lex(reload=True)
    return done


TOKRE = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*|\d+[%]?")
SEASON = ('snow', 'leaves', 'petals')
EATABLE = set('🐟🐔🐓🐁🦆🐑🐖🐰🥚🦀')


def _tok(s):
    return TOKRE.findall(s)


def _speech_mask(say, whole=False):
    """Индексы слов внутри прямой речи: там названия мест и погоды не меняют сцену."""
    spans = []
    if whole:
        spans.append((0, len(say)))
    m = re.match(r'^[—–-]\s', say)
    if m:
        nx = re.search(r'[,!?.…]\s[—–-]\s', say[2:])
        spans.append((0, (nx.start() + 3) if nx else len(say)))
    for q in re.finditer(r'[«"“]([^»"”]*)[»"”]', say):
        spans.append((q.start(), q.end()))
    return set(i for i, t in enumerate(TOKRE.finditer(say)) if any(a <= t.start() < b for a, b in spans))


def detect_lang(text):
    if re.search(r'[әғқңөұүһі]', text.lower()):
        return 'kk'
    return 'ru' if re.search(r'[а-яё]', text.lower()) else 'en'


def split_lines(text):
    """Текст -> [{'say': что звучит/в субтитрах, 'hint': подсказки из [скобок], 'speaker': имя до двоеточия}]"""
    out, pend = [], ''
    for para in text.replace('\r', '').split('\n'):
        para = para.strip()
        if not para:
            continue
        for seg in re.split(r'(?<=[.!?…])["»”)]*\s+(?=[^\s])', para):
            hints = ' '.join(re.findall(r'\[([^\]]*)\]', seg))
            say = re.sub(r'\[[^\]]*\]', ' ', seg)
            say = re.sub(r'\s+', ' ', say).strip()
            if not say or not re.search(r'\w', say):
                pend = (pend + ' ' + hints).strip()
                continue
            sp = None
            m = re.match(r'^([^\W\d_][\w -]{0,24}?):\s+(.+)$', say)
            if m and len(m.group(1).split()) <= 3 and m.group(1).split()[0].lower() not in (TW.YOU | TW.ME | TW.PRONOUNS) and all(w[0].isupper() or lex().find(w) for w in m.group(1).split()):
                sp, say = m.group(1).strip(), m.group(2).strip()
            dash = bool(re.match(r'^[—–-]\s', say))
            first = _tok(say)[:1]
            if out and dash and first and first[0][0].islower() and not out[-1].get('merged'):
                out[-1]['say'] += ' ' + say
                out[-1]['hint'] = (out[-1]['hint'] + ' ' + hints).strip()
                out[-1]['merged'] = 1
                continue
            words = say.split()
            parts = [say]
            if len(words) > 14:      # длинное предложение режем у запятой ближе к середине
                best, bi = None, None
                for i, w in enumerate(words[:-3]):
                    if i >= 4 and w[-1] in ',;:—–' and (best is None or abs(i - len(words) / 2) < best):
                        best, bi = abs(i - len(words) / 2), i
                if bi is not None:
                    parts = [' '.join(words[:bi + 1]), ' '.join(words[bi + 1:])]
            for j, p in enumerate(parts):
                out.append({'say': p, 'hint': ((pend + ' ' + hints).strip() if j == 0 else ''), 'speaker': sp, 'dash': dash or bool(sp) or bool(re.search(r'[«"“]', p)) and j == 0})
            pend = ''
    return out


def _names(text, L):
    """Имена собственные: слова с заглавной не в начале предложения (или повторяющиеся), которых нет в словаре."""
    cnt, mid = {}, set()
    for sent in re.split(r'(?<=[.!?…])\s+|\n', re.sub(r'\[[^\]]*\]', ' ', text)):
        tk = _tok(re.sub(r'^\s*[—–-]?\s*[^\W\d_][\w -]{0,24}?:\s+', '', sent))
        for i, w in enumerate(tk):
            if len(w) >= 3 and w[0].isupper() and w[1:].islower() and not L.find(w) and w.lower() not in TW.STOP and w.lower() not in TW.PRONOUNS and w.lower() not in TW.ME and w.lower() not in TW.YOU:
                cnt[w] = cnt.get(w, 0) + 1
                if i > 0 and not re.match(r'^[—–-]$', tk[i - 1]):
                    mid.add(w)
    cand = [w for w in cnt if w in mid or cnt[w] >= 2]
    canon = {}
    for w in sorted(cand, key=len):
        key = None
        for c in set(canon.values()):
            n = max(3, min(len(c), len(w)) - 2)
            if w[:n].lower() == c[:n].lower() and abs(len(w) - len(c)) <= 3:
                key = c
                break
        canon[w] = key or w
    return canon


def _split_at_place(lines, L, loc0):
    """Режет строку на слове с новым местом: фон меняется в тот момент, когда место названо."""
    out, cur = [], loc0
    for ln in lines:
        say = ln['say']
        mask = _speech_mask(say, bool(ln['speaker']))
        hp = [k for w in _tok(ln['hint']) for c, k, f in L.find(w) if c == 'place']
        if hp:
            cur = hp[0]
        if ln.get('nosplit'):      # начало главы кино-стиля: место действует с первого слова
            out.append(ln)
            continue
        ms, cut = list(TOKRE.finditer(say)), None
        for i, m in enumerate(ms):
            if i in mask:
                continue
            ks = [k for c, k, f in L.find(m.group()) if c == 'place']
            if ks:
                if ks[0] != cur and not hp:
                    j = i - 1 if i >= 1 and len(ms[i - 1].group()) <= 2 else i
                    if j >= 2 and not ln['dash']:
                        cut = ms[j].start()
                    cur = ks[0]
                break
        if cut:
            out.append(dict(ln, say=say[:cut].rstrip(' ,')))
            out.append(dict(ln, say=say[cut:], hint='', cont=1))
        else:
            out.append(ln)
    return out


HUD_CAN = {'день': 'ДЕНЬ', 'дня': 'ДЕНЬ', 'дней': 'ДЕНЬ', 'неделя': 'НЕДЕЛЯ', 'неделю': 'НЕДЕЛЯ', 'недели': 'НЕДЕЛЯ', 'месяц': 'МЕСЯЦ', 'год': 'ГОД', 'года': 'ГОД', 'уровень': 'УРОВЕНЬ', 'жизнь': 'ЖИЗНЬ', 'раунд': 'РАУНД', 'этап': 'ЭТАП',
           'day': 'DAY', 'week': 'WEEK', 'month': 'MONTH', 'year': 'YEAR', 'level': 'LEVEL', 'life': 'LIFE', 'round': 'ROUND', 'күн': 'КҮН', 'апта': 'АПТА', 'жыл': 'ЖЫЛ', 'деңгей': 'ДЕҢГЕЙ'}
_HW = '|'.join(sorted(HUD_CAN, key=len, reverse=True))
HUD_A = re.compile(r'(?i)(?<![\w])(%s)\s*(?:№|#)?\s*(\d{1,5})(?![\w])' % _HW)
HUD_B = re.compile(r'(?i)(?<![\w])(\d{1,5})(?:-?(?:й|ый|ой|ий|ші|шы|th|st|nd|rd))?[\s-]+(%s)(?![\w])' % _HW)
HUD_U = re.compile(r'(?i)(\d[\d  .,]*)\s*(км/ч|km/h|mph|секунд\w*|сек|минут\w*|seconds?|minutes?|см|cm|кг|kg|км|km|метр\w*|м|m|%|\$|₸|тг|млн|млрд)(?![\w])')
HUD_HINT = re.compile(r'(?i)(?:сч[её]тчик|hud|есеп|плашка)\s*[:=]\s*([^\]\n]+)')


def _marker_only(say):
    """Фраза только из отметки главы и цифр: «День 5. 50 секунд.»"""
    rest = HUD_U.sub(' ', HUD_B.sub(' ', HUD_A.sub(' ', say)))
    return bool(_hud_of(say) or HUD_U.search(say)) and not re.search(r'[^\W\d_]', rest)


# стили рисовки: (id, название, основа toon|cine, параметры обработки кадра)
LOOKS = [
    ('toon', 'Классика мульт', 'toon', {}),
    ('cine', 'Кино-силуэт «Что если»', 'cine', {}),
    ('comic', 'Комикс', 'toon', {'ink': 1.7, 'f': 'saturate(1.5) contrast(1.15)', 'half': 0.22}),
    ('manga', 'Манга ч/б', 'toon', {'ink': 1.6, 'f': 'grayscale(1) contrast(1.35)', 'half': 0.3}),
    ('noir', 'Нуар ч/б', 'toon', {'f': 'grayscale(1) contrast(1.5) brightness(0.9)', 'vig': 0.6, 'grain': 0.08}),
    ('sepia', 'Сепия', 'toon', {'f': 'sepia(0.9) contrast(1.05)', 'vig': 0.4}),
    ('oldfilm', 'Старое кино', 'toon', {'f': 'grayscale(1) sepia(0.45) contrast(1.2)', 'vig': 0.6, 'grain': 0.12, 'flick': 0.12, 'bars': 1}),
    ('pastel', 'Пастель', 'toon', {'f': 'saturate(0.6) brightness(1.1) contrast(0.9)', 'scr': '#18121c', 'inkc': '#7a6470', 'ink': 0.8}),
    ('candy', 'Конфеты', 'toon', {'f': 'saturate(1.7) brightness(1.06)', 'scr': '#2a0a22'}),
    ('popart', 'Поп-арт', 'toon', {'ink': 1.5, 'f': 'saturate(2.3) contrast(1.4)', 'half': 0.16}),
    ('poster', 'Плакат', 'toon', {'f': 'contrast(1.8) saturate(1.3)', 'ink': 1.4}),
    ('paper', 'Бумага и чернила', 'toon', {'f': 'saturate(0.55) contrast(1.1)', 'mul': '#f1e3c4', 'paper': 0.35, 'vig': 0.25}),
    ('kraft', 'Крафт-бумага', 'toon', {'f': 'saturate(0.4) contrast(1.15)', 'mul': '#d2a871', 'paper': 0.45, 'vig': 0.3}),
    ('notebook', 'Тетрадь в клетку', 'toon', {'f': 'saturate(0.5) brightness(1.12)', 'mul': '#eef2ff', 'grid': 0.35, 'ink': 1.2, 'inkc': '#1f3a8a'}),
    ('watercolor', 'Акварель', 'toon', {'f': 'saturate(0.8) blur(0.6px) brightness(1.06)', 'paper': 0.3, 'mul': '#fbf3e4', 'glow': 0.18, 'ink': 0.6, 'inkc': '#5b5560'}),
    ('ink', 'Тушь', 'toon', {'f': 'grayscale(1) contrast(2.4) brightness(1.1)', 'ink': 1.5, 'paper': 0.25, 'mul': '#f4efe2'}),
    ('chalk', 'Мел на доске', 'toon', {'f': 'grayscale(1) invert(1) contrast(1.25)', 'scr': '#12372b', 'ink': 1.3, 'vig': 0.35}),
    ('blueprint', 'Чертёж', 'toon', {'f': 'grayscale(1) invert(1) contrast(1.2)', 'scr': '#0b2b6b', 'grid': 0.25, 'ink': 1.2}),
    ('pixel', 'Пиксель-арт', 'toon', {'px': 9, 'f': 'saturate(1.25) contrast(1.1)'}),
    ('pixel8', '8-бит', 'toon', {'px': 14, 'f': 'saturate(1.5) contrast(1.25)'}),
    ('gameboy', 'Ретро-консоль', 'toon', {'px': 11, 'f': 'grayscale(1) contrast(1.5)', 'mul': '#9bbc0f', 'scr': '#0f380f'}),
    ('mosaic', 'Мозаика', 'toon', {'px': 22, 'f': 'saturate(1.3)'}),
    ('vhs', 'VHS-кассета', 'toon', {'f': 'saturate(1.35) contrast(1.1) blur(0.5px)', 'scan': 0.22, 'shift': 1, 'grain': 0.07, 'vig': 0.3}),
    ('tv80', 'Телевизор 80-х', 'toon', {'f': 'saturate(1.5) brightness(1.05)', 'scan': 0.3, 'vig': 0.5}),
    ('glitch', 'Глитч', 'toon', {'f': 'saturate(1.6) contrast(1.2) hue-rotate(-12deg)', 'shift': 2, 'scan': 0.12}),
    ('nightvision', 'Ночное видение', 'toon', {'f': 'grayscale(1) contrast(1.4) brightness(1.15)', 'mul': '#5dff72', 'scan': 0.25, 'vig': 0.6, 'grain': 0.1}),
    ('thermal', 'Тепловизор', 'toon', {'f': 'hue-rotate(200deg) saturate(2.6) contrast(1.25)'}),
    ('neon', 'Неон', 'toon', {'f': 'saturate(1.9) contrast(1.3) brightness(0.85)', 'mul': '#b9a6ff', 'glow': 0.4, 'vig': 0.45}),
    ('dream', 'Сон', 'toon', {'f': 'saturate(0.85) brightness(1.1)', 'glow': 0.45, 'scr': '#241433', 'vig': 0.25}),
    ('fog', 'Туман', 'toon', {'f': 'saturate(0.5) contrast(0.8) brightness(1.1)', 'scr': '#3a4048', 'glow': 0.2}),
    ('golden', 'Золотой час', 'toon', {'f': 'saturate(1.15) contrast(1.05)', 'mul': '#ffd9a3', 'glow': 0.18, 'vig': 0.3}),
    ('sunset', 'Закат', 'toon', {'f': 'saturate(1.2)', 'mul': '#ffb48a', 'scr': '#2a0f1e', 'vig': 0.35}),
    ('dawn', 'Красный рассвет', 'toon', {'f': 'saturate(1.1)', 'mul': '#ff9a9a', 'scr': '#1a1030'}),
    ('arctic', 'Арктика', 'toon', {'f': 'saturate(0.7) brightness(1.08)', 'mul': '#cfe6ff', 'scr': '#0a1a2e'}),
    ('desert', 'Пустыня', 'toon', {'f': 'saturate(0.9) contrast(1.08)', 'mul': '#f2cf94', 'vig': 0.3}),
    ('jungle', 'Изумруд', 'toon', {'f': 'saturate(1.15) hue-rotate(18deg)', 'mul': '#b6f0c0'}),
    ('violet', 'Фиолетовая мечта', 'toon', {'f': 'saturate(1.1) hue-rotate(-28deg)', 'mul': '#d6b8ff', 'scr': '#170a2a'}),
    ('rainy', 'Дождливый день', 'toon', {'f': 'saturate(0.55) contrast(0.95)', 'mul': '#b8c6d6', 'grain': 0.06, 'vig': 0.35}),
    ('horror', 'Хоррор', 'toon', {'f': 'saturate(0.45) contrast(1.35) brightness(0.7)', 'mul': '#9fc7a8', 'vig': 0.8, 'grain': 0.12, 'flick': 0.06}),
    ('darktale', 'Тёмная сказка', 'toon', {'f': 'saturate(0.8) contrast(1.2) brightness(0.78)', 'mul': '#b9a9d9', 'vig': 0.65}),
    ('lighttale', 'Светлая сказка', 'toon', {'f': 'saturate(1.2) brightness(1.1)', 'glow': 0.25, 'scr': '#1c1608'}),
    ('polaroid', 'Полароид', 'toon', {'f': 'saturate(0.85) contrast(0.92) brightness(1.08) sepia(0.2)', 'scr': '#1c1420', 'vig': 0.3}),
    ('oldphoto', 'Старое фото', 'toon', {'f': 'sepia(1) contrast(0.95) brightness(1.05)', 'vig': 0.7, 'grain': 0.1, 'paper': 0.2}),
    ('newspaper', 'Газета', 'toon', {'f': 'grayscale(1) contrast(1.3)', 'half': 0.4, 'mul': '#efe9da', 'paper': 0.25}),
    ('duo_blue', 'Дуотон синий', 'toon', {'f': 'grayscale(1) contrast(1.2)', 'mul': '#8fd0ff', 'scr': '#10205a'}),
    ('duo_red', 'Дуотон красный', 'toon', {'f': 'grayscale(1) contrast(1.2)', 'mul': '#ffb3a8', 'scr': '#5a0f1a'}),
    ('duo_gold', 'Дуотон золото', 'toon', {'f': 'grayscale(1) contrast(1.2)', 'mul': '#ffe08a', 'scr': '#3a2408'}),
    ('duo_teal', 'Дуотон бирюза', 'toon', {'f': 'grayscale(1) contrast(1.2)', 'mul': '#9ff0e0', 'scr': '#06333a'}),
    ('duo_pink', 'Дуотон розовый', 'toon', {'f': 'grayscale(1) contrast(1.2)', 'mul': '#ffc0e6', 'scr': '#3a0a4a'}),
    ('kids', 'Детский яркий', 'toon', {'f': 'saturate(1.45) brightness(1.08)', 'ink': 1.3}),
    ('softkids', 'Детский мягкий', 'toon', {'f': 'saturate(0.9) brightness(1.12)', 'ink': 0.7, 'inkc': '#8a6a5a', 'glow': 0.15}),
    ('boldink', 'Жирный контур', 'toon', {'ink': 2.0}),
    ('thinink', 'Тонкий контур', 'toon', {'ink': 0.5, 'inkc': '#4a4050'}),
    ('cinema', 'Кино-цвет с полосами', 'toon', {'f': 'saturate(0.85) contrast(1.12)', 'mul': '#e6d6c2', 'vig': 0.5, 'grain': 0.06, 'bars': 1}),
    ('cine_warm', 'Силуэт: тёплый вечер', 'cine', {'mul': '#ffcfa0'}),
    ('cine_cold', 'Силуэт: холодная ночь', 'cine', {'f': 'saturate(0.8)', 'mul': '#b9cdfc'}),
    ('cine_noir', 'Силуэт: нуар', 'cine', {'f': 'grayscale(1) contrast(1.3)'}),
    ('cine_neon', 'Силуэт: неон', 'cine', {'f': 'saturate(1.8) hue-rotate(-20deg)', 'glow': 0.3}),
    ('cine_horror', 'Силуэт: хоррор', 'cine', {'f': 'saturate(0.4) brightness(0.8) contrast(1.25)', 'mul': '#a6d1ae', 'flick': 0.05}),
    ('cine_sepia', 'Силуэт: сепия', 'cine', {'f': 'sepia(0.8)'}),
]
LOOK_BY = {l[0]: l for l in LOOKS}


# рисовки: конструкция героя x техника рисования (это не фильтры: меняются сами фигуры)
BODIES = [('classic', 'Классика', {}), ('chibi', 'Чиби', {'hk': 1.6, 'bk': 0.8, 'hy': -16, 'tw': 0.9, 'face': 'chibi'}), ('block', 'Кубики', {'block': 1, 'hk': 1.08, 'face': 'block'}),
          ('stick', 'Стикмен', {'stick': 1, 'lk': 0.5, 'tw': 0.8, 'face': 'dot'}), ('tall', 'Высокие', {'hk': 0.74, 'bk': 1.1, 'lk': 0.62, 'tw': 0.76, 'face': 'dot'}),
          ('round', 'Кругляши', {'hk': 1.2, 'bk': 0.9, 'lk': 1.25, 'tw': 1.32, 'hy': -4, 'face': 'chibi'})]
TECHS = [('ink', 'контур', {}, {}), ('flat', 'плоский вектор', {}, {}), ('cut', 'аппликация', {}, {'paper': 0.12}),
         ('sketch', 'карандаш', {'emo': 'grayscale(0.8)', 'nog': 1, 'notint': 1, 'gcol': 'rgba(59,59,70,0.5)'}, {'paper': 0.3}),
         ('crayon', 'цветные карандаши', {'nog': 1}, {'paper': 0.2}),
         ('aqua', 'акварель', {}, {'paper': 0.25}), ('clay', 'пластилин', {}, {}),
         ('neon', 'неоновые линии', {'emo': 'saturate(1.6) brightness(1.15)', 'notint': 1, 'gcol': 'rgba(127,212,255,0.45)'}, {'glow': 0.22}),
         ('duo', 'чёрно-белая графика', {'emo': 'grayscale(1) contrast(2.2)', 'nog': 1, 'notint': 1, 'gcol': '#17171d'}, {'f': 'grayscale(1) contrast(1.25)'}),
         ('line', 'раскраска', {'emo': 'grayscale(1) contrast(1.3) brightness(1.15)', 'nog': 1, 'notint': 1, 'gcol': '#15151b'}, {'f': 'grayscale(1)'}), ('sticker', 'стикеры', {}, {}),
         ('chalk', 'мел на доске', {'emo': 'grayscale(0.7) brightness(1.5)', 'nog': 1, 'notint': 1, 'gcol': 'rgba(240,240,230,0.55)'}, {}),
         ('blueprint', 'чертёж', {'emo': 'grayscale(1) brightness(1.7) contrast(1.2)', 'nog': 1, 'notint': 1, 'gcol': 'rgba(255,255,255,0.55)'}, {}),
         ('comic', 'комикс с точками', {'nog': 1}, {}),
         ('pixel', 'пиксель-арт', {'nog': 1}, {'px': 8, 'f': 'saturate(1.2) contrast(1.08)'}),
         ('engrave', 'гравюра', {'emo': 'grayscale(1) contrast(1.5)', 'nog': 1, 'notint': 1, 'gcol': '#1a1a1a'}, {'f': 'sepia(0.3)'}),
         ('marker', 'маркер', {'nog': 1, 'notint': 1, 'gcol': '#3a3a44'}, {})]
DRAWS = [('classic_ink', 'Классика · контур', 'toon', None, {}), ('sil', 'Силуэт (кино «Что если»)', 'cine', None, {})]
for _b, _bn, _bd in BODIES:
    for _t, _tn, _rm, _post in TECHS:
        if _b + '_' + _t != 'classic_ink':
            DRAWS.append((_b + '_' + _t, '%s · %s' % (_bn, _tn), 'toon', dict(_rm, m=_t, bd=_bd), _post))
# настоящий 3D (свой WebGL-движок gl3d): меняются материал, камера и свет
for _id, _nm, _p in (('3d_toon', '3D · мультфильм', {'mat': 'plain'}), ('3d_lowpoly', '3D · низкополигональный', {'mat': 'facet'}), ('3d_clay', '3D · пластилин', {'mat': 'noise'}),
                     ('3d_wood', '3D · деревянные игрушки', {'mat': 'wood'}), ('3d_iso', '3D · изометрия', {'mat': 'plain', 'iso': 1}), ('3d_mini', '3D · миниатюра сверху', {'mat': 'facet', 'mini': 1}),
                     ('3d_sunset', '3D · кино на закате', {'mat': 'plain', 'time': 'sunset', 'bars': 1}), ('3d_night', '3D · ночь', {'mat': 'plain', 'time': 'night'}),
                     ('3d_noir', '3D · чёрно-белое кино', {'mat': 'plain', 'css': 'grayscale(1) contrast(1.15)', 'bars': 1})):
    DRAWS.append((_id, _nm, '3d', _p, {}))
DRAW_BY = {d[0]: d for d in DRAWS}


def _hud_of(say):
    """Плашка-счётчик кино-стиля из фразы: «День 3 … 210 см» -> «ДЕНЬ 3 · 210 СМ»."""
    m = HUD_A.search(say)
    word, num, span = (m.group(1), m.group(2), m.span()) if m else (None, None, None)
    if not m:
        m = HUD_B.search(say)
        if m:
            word, num, span = m.group(2), m.group(1), m.span()
    if not m:
        return None
    s = '%s %s' % (HUD_CAN[word.lower()], num)
    u = HUD_U.search(say[span[1]:]) or HUD_U.search(say[:span[0]])
    if u:
        s += ' · %s %s' % (u.group(1).strip(' .,'), u.group(2).upper())
    return s


def direct(text, fmt='9x16', seed=0, title='', captions=True, wps=2.6, sync=True, style='toon', color=None):
    """Авто-режиссёр: текст -> план (шоты без времён голоса; времена пересчитывает retime). style — id стиля рисовки из LOOKS."""
    draw = DRAW_BY.get(style)
    if draw is None and style in LOOK_BY:      # старый id стиля = цветовой фильтр
        color = color or style
        draw = DRAW_BY['sil' if LOOK_BY[style][2] == 'cine' else 'classic_ink']
    look_p = dict(draw[4]) if draw else {}
    if color in LOOK_BY:
        look_p.update(LOOK_BY[color][3])
    rm = draw[3] if draw else None
    style = draw[2] if draw else style
    L = lex()
    lines = split_lines(text)
    if not lines:
        raise ValueError('Пустой сценарий')
    you_story = sum(1 for ln in lines if not ln['dash'] and any(w.lower() in TW.YOU for w in _tok(ln['say']))) >= 3      # история от второго лица
    if style == 'cine' or you_story:      # «День 5. 50 секунд.» не отдельные кадры, а начало следующей фразы
        merged = []
        for ln in lines:
            if merged and _marker_only(merged[-1]['say']) and not merged[-1]['speaker'] and not ln['speaker'] and not ln['dash']:
                ln = dict(ln, say=merged[-1]['say'] + ' ' + ln['say'], hint=(merged[-1]['hint'] + ' ' + ln['hint']).strip(), nosplit=1)
                merged.pop()
            merged.append(ln)
        lines = merged
    names = _names(text, L)
    actors, alias = {}, {}        # id -> описание; ключ (роль/эмодзи/имя) -> id
    order = []

    def actor(key, kind, val, name=None):
        if key in alias:
            return alias[key]
        aid = 'a%d' % len(actors)
        actors[aid] = {'kind': 'emoji', 'e': val} if kind == 'animal' else {'kind': 'human', 'role': val}
        if name:
            actors[aid]['name'] = name
        alias[key] = aid
        order.append(aid)
        return aid

    # стартовая локация: первая названная в тексте или по героям
    def scan(s):
        res = []
        for i, w in enumerate(_tok(s)):
            for c, k, f in L.find(w):
                res.append((i, w, c, k, f))
        return res

    first_loc, guess = None, None
    for ln in lines:
        for i, w, c, k, f in scan(ln['say'] + ' ' + ln['hint']):
            if c == 'place' and not first_loc:
                first_loc = k
            if not guess and c == 'role' and TW.ROLE_ALIAS.get(k, k) in ROLE_LOC:
                guess = ROLE_LOC[TW.ROLE_ALIAS.get(k, k)]
            if not guess and c == 'animal' and k in ANIMAL_LOC:
                guess = ANIMAL_LOC[k]
        if first_loc:
            break
    loc, tod, weather = (guess or first_loc or 'park'), 'day', None
    for ln in lines[:4]:
        for i, w, c, k, f in scan(ln['say'] + ' ' + ln['hint']):
            if c == 'weather' and k in SEASON and weather is None:
                weather = k
    season = weather
    if first_loc and lines and any(c == 'place' for _, _, c, _, _ in scan(lines[0]['say'] + ' ' + lines[0]['hint'])):
        loc = first_loc
    if sync:
        lines = _split_at_place(lines, L, loc)
    stage, last_subj, last_speaker, mounted, xpos, recent, last_mv = [], None, None, {}, {}, [], None
    shots, prev_loc, cam_hist, used_shapes = [], None, [], set()
    cine, cur_hud = style == 'cine', None
    for li, ln in enumerate(lines):
        say, hint = ln['say'], ln['hint']
        new_chapter = False
        hm = HUD_HINT.search(hint)
        if hm:
            cur_hud = hm.group(1).strip()
            hint = HUD_HINT.sub(' ', hint)
        elif (cine or you_story) and _hud_of(say):
            if _hud_of(say).split(' · ')[0] != (cur_hud or '').split(' · ')[0]:
                new_chapter = True
            cur_hud = _hud_of(say)
        toks = _tok(say)
        low = [w.lower().replace('ё', 'е') for w in toks]
        nwords = max(1, len(say.split()))
        dur = max(1.7, nwords / wps + 0.55)
        wt = lambda i: 0.15 + (dur - 0.6) * (i / max(1, len(toks)))       # примерное время слова в шоте
        ents = scan(say)
        hents = scan(hint)
        # [Имя: роль] в подсказке
        for m in re.finditer(r'([^\W\d_][\w-]+)\s*[:=]\s*([^\W\d_][\w-]+)', hint):
            nm, rw = m.group(1), m.group(2)
            for c, k, f in L.find(rw):
                if c in ('role', 'animal'):
                    key = 'n_' + names.get(nm, nm)
                    if key not in alias:
                        actor(key, c, TW.ROLE_ALIAS.get(k, k) if c == 'role' else k, nm)
                    else:
                        a = actors[alias[key]]
                        a.clear(); a.update({'kind': 'emoji', 'e': k} if c == 'animal' else {'kind': 'human', 'role': TW.ROLE_ALIAS.get(k, k)}); a['name'] = nm
        new_loc = None
        mask = _speech_mask(say, bool(ln['speaker']))
        hents = [(-1, w, c, k, f) for _, w, c, k, f in hents]
        ents = [e for e in ents if not (e[0] in mask and e[2] in ('place', 'time', 'weather'))]
        wx_now = False
        for i, w, c, k, f in hents + ents:
            if c == 'place' and new_loc is None and not (k == loc):
                new_loc = k
            elif c == 'time':
                tod = k
            elif c == 'weather':
                weather = k; wx_now = True
                if k in SEASON:
                    season = k
        if new_loc:
            loc, weather = new_loc, (weather if wx_now else season)
        if loc == 'snow' and not weather:
            weather = 'snow'
        # кто упомянут
        ment, acts, objs, fxs, animals_m, mpos = [], [], [], [], [], {}
        used = set()
        for i, w, c, k, f in ents + hents:
            if c == 'role':
                if i >= 0 and any(e2[0] == i + 1 and e2[2] == 'role' for e2 in ents):
                    continue      # «кедей шопан», «старый король»: первое слово — определение
                rk = TW.ROLE_ALIAS.get(k, k)
                key = 'r_' + rk
                # имя рядом с ролью: «хан Абылай»
                near = [toks[j] for j in (i - 1, i + 1, i - 2, i + 2) if 0 <= j < len(toks) and i >= 0 and toks[j] in names]
                if near:
                    nkey = 'n_' + names[near[0]]
                    if nkey in alias:
                        a = actors[alias[nkey]]
                        if a.get('auto'):
                            a.update({'kind': 'human', 'role': rk}); a.pop('auto', None)
                        alias.setdefault(key, alias[nkey])
                    else:
                        aid = actor(key, 'role', rk)
                        alias[nkey] = aid
                        actors[aid]['name'] = names[near[0]]
                aid = actor(key, 'role', rk)
                mpos.setdefault(aid, i)
                used.add(i)
            elif c == 'animal':
                animals_m.append((i, k))
            elif c == 'act':
                acts.append((i, k, f))
            elif c == 'obj':
                if k not in [o[1] for o in objs]:
                    objs.append((i, k))
            elif c == 'fx':
                fxs.append((i, k))
        for i, w in enumerate(toks):
            if w in names and i not in used:
                nkey = 'n_' + names[w]
                if nkey not in alias:
                    nm = names[w]
                    fem = nm.lower()[-1] in 'ая' and nm.lower() not in MALE_A or nm.lower().endswith(('гүл', 'гул', 'гуль'))
                    aid = actor(nkey, 'role', 'woman' if fem else 'man', nm)
                    actors[aid]['auto'] = 1
                mpos.setdefault(alias[nkey], i)
        # «я» — рассказчик от первого лица
        first_person = not ln['dash'] and (any(w in ('я', 'i') for w in low) or (low and low[0] == 'мен'))
        second = (cine or you_story) and not ln['dash'] and any(w in TW.YOU for w in low)
        if first_person or second or ('me' in alias and not ln['dash'] and any(w in TW.ME for w in low)):
            fem = any(w.endswith(TW.FEM_VERB) for w in low)
            aid = actor('me', 'role', 'woman' if fem and 'me' not in alias else 'man')
            mpos[aid] = -2
        if ln.get('cont') and last_mv and not any(a[1] in MOVES for a in acts):
            acts.insert(0, (0, {'flee': 'run', 'exit': 'walk'}.get(last_mv, last_mv), 'm'))
        move_m = next((a for a in acts if a[1] in MOVES), None)
        spec = next((a for a in acts if a[1] not in ('talk', 'look') and a[1] not in MOVES), None)
        act_main = move_m or spec or (acts[0] if acts else None)
        akey = act_main[1] if act_main else None
        aflags = act_main[2] if act_main else ''
        emo_expr = next((fl[2:] for _, k, f in acts for fl in f.split() if fl.startswith('e=')), None)
        has_think = any(k == 'think' for _, k, _ in acts)
        eat_like = any(k in ('eat', 'take', 'carry', 'fish', 'buy', 'cook', 'give') for _, k, _ in acts)
        # животные: ездовые под седока, остальные — актёры
        last_mv = akey if akey in MOVES else None
        ride_hint = akey in ('ride', 'fly') or any(w in RIDEW for w in low) or any(i > 0 and e in TW.MOUNTS and low[i - 1] in ('на', 'in', 'on', 'by') for i, e in animals_m + objs)
        mount = None
        food = None
        for i, e in animals_m:
            if e in TW.MOUNTS and ride_hint and (mpos or last_subj) and mount is None:
                mount = e
            elif e in EATABLE and eat_like and food is None and (mpos or last_subj or any(e2 != e for _, e2 in animals_m)) and ('e_' + e) not in alias:
                food = e
            else:
                aid = actor('e_' + e, 'animal', e)
                mpos.setdefault(aid, i)
        for i, e in list(objs):
            if e in TW.MOUNTS and ride_hint and mount is None and (mpos or last_subj):
                mount = e
                objs.remove((i, e))
        ment = sorted(mpos, key=mpos.get)
        pron = any(w in TW.PRONOUNS for w in low)
        allw0 = any(w in ALLW for w in low)
        if allw0 and not ment:
            ment = recent[:4]
        if not ment and last_subj and (pron or acts or ln['dash'] or ln.get('cont')):
            ment = [last_subj]
        subj = ment[0] if ment else None
        # диалог: кто говорит
        speaker = None
        if ln['speaker']:
            sk = ln['speaker']
            for c, k, f in L.find(sk.split()[0]):
                if c == 'role':
                    speaker = actor('r_' + TW.ROLE_ALIAS.get(k, k), 'role', TW.ROLE_ALIAS.get(k, k))
                elif c == 'animal':
                    speaker = actor('e_' + k, 'animal', k)
            if not speaker:
                nm = names.get(sk, sk)
                speaker = actor('n_' + nm, 'role', 'woman' if nm.lower()[-1] in 'ая' and nm.lower() not in MALE_A else 'man', nm)
            if speaker not in ment:
                ment.insert(0, speaker)
            subj = speaker
        elif ln['dash'] or akey in ('shout',) or any(k in ('talk', 'shout') for _, k, _ in acts):
            # автор реплики — тот, кто стоит у глагола речи; иначе чередуем собеседников
            sv = [i for i, k, f in acts if k in ('talk', 'shout')]
            if sv and ment:
                speaker = ment[-1] if ln['dash'] and len(ment) > 1 and re.match(r'^[—–-]', say) else ment[0]
            elif ln['dash'] and len(stage) >= 2 and last_speaker in stage:
                speaker = [a for a in stage if a != last_speaker][0]
            elif ln['dash'] and (subj or last_subj):
                speaker = subj or last_subj
            elif sv:
                speaker = subj or last_subj
            if speaker:
                if speaker in ment:
                    ment.remove(speaker)
                ment.insert(0, speaker)
                if ln['dash']:
                    subj = speaker
        for a in ment:
            if a in recent:
                recent.remove(a)
            recent.insert(0, a)
        # сцена
        loc_changed = loc != prev_loc
        if loc_changed or new_chapter:      # новая глава — сцена с чистого листа
            stage = []
        keep = [a for a in stage if a not in ment]
        stage = (ment + keep[:max(0, 3 - len(ment))])[:4] if ment else stage[:4]
        if ment:
            for a in ment:
                if a not in xpos or loc_changed:
                    xpos[a] = None
        n = len(stage)
        big_any = any(actors[a]['kind'] == 'emoji' and TW_SIZE(actors[a]['e']) > 1.4 for a in stage) or mount is not None or any(mounted.get(a) for a in stage)
        slots = {0: [], 1: [0.0], 2: [-0.8, 0.8], 3: [-1.3, 0.0, 1.3], 4: [-1.8, -0.6, 0.6, 1.8]}[n]
        slots = [x * (1.4 if big_any and n > 1 else 1) for x in slots]
        ordered = sorted(stage, key=lambda a: (stage.index(a) if xpos.get(a) is None else -99, xpos.get(a) if xpos.get(a) is not None else 0))
        ordered = sorted([a for a in stage if xpos.get(a) is not None], key=lambda a: xpos[a]) + [a for a in stage if xpos.get(a) is None]
        if subj in ordered and n >= 2 and xpos.get(subj) is None:      # новый главный — слева, лицом вправо
            ordered.remove(subj); ordered.insert(0, subj)
        cast, allw = [], any(w in ALLW for w in low)
        move_act = akey in MOVES
        for idx, a in enumerate(ordered):
            x = slots[idx]
            mean = sum(slots) / n if n else 0
            c = {'id': a, 'x': round(x, 2), 'z': round(0.12 * ((idx % 2) * 2 - 1) if n > 2 else 0, 2), 'dir': (1 if x <= mean else -1) if n > 1 else 1, 'act': 'listen' if n > 1 else 'idle'}
            was = xpos.get(a)
            is_subj = a == subj or (allw and akey)
            if a == speaker:
                c.update(act='talk', talk=True)
                if '?' in say:
                    c['emote'] = '❓'
                elif akey == 'shout' or say.rstrip().endswith('!'):
                    c['emote'] = '❗'; c['expr'] = 'surprised' if akey != 'shout' else 'angry'
            if is_subj and akey:
                for fl in aflags.split():
                    if fl.startswith('e='):
                        c['expr'] = fl[2:]
                    elif fl.startswith('x') and len(fl) > 1 and 'emote' not in c:
                        c['emote'] = fl[1:]; c['et'] = round(wt(act_main[0]), 2)
                if akey in MOVES:
                    mv = {'exit': 'walk', 'ride': 'walk', 'fly': 'walk', 'flee': 'run'}.get(akey, akey)
                    c['move'] = mv
                    if akey in ('exit', 'flee'):
                        c['exit'] = 7.5 if n == 1 or x > mean else -7.5
                    elif was is None or loc_changed:
                        far = 3.6 if ln.get('cont') and dur < 3.2 else 6.5      # короткий кадр после смены фона: герой входит сразу
                        c['from'] = [-far if x <= 0 else far, c['z']]
                    else:
                        c['from'] = [was - 2.2 * c['dir'], c['z']] if abs(was - x) < 0.3 else [was, c['z']]
                    if akey == 'fly' and actors[a]['kind'] == 'human' and not mount:
                        c['act'] = 'fly'
                elif a != speaker or akey not in ('talk', 'shout', 'look'):
                    c['act'] = TW.ACT_OF.get(akey, akey)
                if akey == 'think':
                    c['emote'] = None
            if is_subj and emo_expr and 'expr' not in c:
                c['expr'] = emo_expr
            if was is not None and not loc_changed and abs(was - x) > 0.4 and 'from' not in c and 'exit' not in c:
                c['from'] = [was, c['z']]; c['move'] = 'walk'; c['stay'] = 1
            if a == subj and mount:
                mounted[a] = mount
            if mounted.get(a):
                if a == subj and akey and akey not in MOVES and akey not in ('talk', 'shout', 'look'):
                    mounted.pop(a)
                else:
                    c['mount'] = mounted[a]
            if actors[a].get('name') and not actors[a].get('shown'):
                c['label'] = actors[a]['name']; actors[a]['shown'] = 1
            cast.append(c)
            xpos[a] = x if 'exit' not in c else None
        for c in cast:
            if c.get('emote') is None:
                c.pop('emote', None)
        sub = next((c for c in cast if c['id'] == subj), None)
        others = sorted([c for c in cast if c['id'] != subj], key=lambda c: c['id'] not in ment)
        if sub and others and akey in ('punch', 'kick', 'shoot', 'order', 'shout', 'angry'):
            others[0].update(expr='scared', act='hurt' if akey in ('punch', 'kick') else 'scared')
            if sub.get('act') == 'punch' and actors[subj].get('role') in ('batyr', 'knight', 'soldier', 'king', 'khan', 'pirate', 'hero', 'ninja'):
                sub.update(act='hit', hold='🗡️')
        if sub and others and akey in ('hug', 'love', 'give', 'help', 'dance', 'cheer', 'clap') and not allw:
            others[0]['act'] = TW.ACT_OF.get(akey, akey) if akey in ('hug', 'love', 'dance', 'cheer', 'clap') else others[0]['act']
            if akey in ('hug', 'love', 'cheer'):
                others[0]['expr'] = 'happy'
        # предметы
        props, fx, sfx = [], [], []
        hold_ok = [(i, e) for i, e in objs if e not in TW.BIG and e not in TW.MOUNTS and not e.startswith('shape:')]
        if sub and food:
            sub['hold'] = food
        if sub and has_think and objs:
            sub['think'] = objs[0][1]; sub['thinkT'] = round(max(0.15, wt(objs[0][0]) - 0.15), 2); sub.pop('emote', None); objs = objs[1:]; hold_ok = [o for o in hold_ok if o[1] != sub['think']]
        elif sub and has_think:
            sub['emote'] = '💭'
        if sub and 'hold' not in sub:
            weapon = [e for i, e in hold_ok if e in '🗡️🪓🔨⛏️🔪']
            if akey == 'punch' and weapon:
                sub.update(act='hit', hold=weapon[0]); objs = [o for o in objs if o[1] != weapon[0]]
            elif 'h' in aflags.split() and hold_ok:
                sub['hold'] = hold_ok[0][1]; sub['holdT'] = round(max(0, wt(hold_ok[0][0]) - 0.15), 2); objs = [o for o in objs if o[1] != hold_ok[0][1]]
            elif akey in TW.DEFAULT_HOLD and not sub.get('mount'):
                sub['hold'] = TW.DEFAULT_HOLD[akey]
            elif hold_ok and actors[subj]['kind'] == 'human' and akey != 'look' and OBJ_SIZE.get(hold_ok[0][1], 0.5) <= 0.6:
                sub['hold'] = hold_ok[0][1]; sub['holdT'] = round(max(0, wt(hold_ok[0][0]) - 0.15), 2)
            if sub.get('hold') == '🏹' and sub.get('act') == 'aim':
                sub['act'] = 'shoot'
        held = set(c.get('hold') for c in cast) | set(c.get('think') for c in cast)
        objs = [o for o in objs if o[1] not in held and not (o[1] == '💧' and loc in WATERY)]
        sx, sd = (sub['x'], sub['dir']) if sub else (0, 1)
        gi = 0
        xs_ = sorted(c['x'] for c in cast if 'x' in c)
        gaps = sorted([(a + b) / 2 for a, b in zip(xs_, xs_[1:]) if b - a >= 0.9], key=lambda g: abs(g - sx)) + (sorted([xs_[-1] + 0.8, xs_[0] - 0.8], key=lambda g: abs(g - sx)) if xs_ else [0])
        for i, e in objs:
            t0 = round(max(0, wt(i) - 0.15), 2) if i >= 0 else 0
            shp = e[6:] if e.startswith('shape:') else None
            if shp:
                used_shapes.add(shp)
            if e in TW.BIG or OBJ_SIZE.get(e, 0) >= 2.4:
                props.append({'e': e, 'x': round(-3.2 if (len(props) % 2 == 0) == (sx >= 0) else 3.2, 2), 'z': 5.5 + len(props), 'size': OBJ_SIZE.get(e, 3.5), 't': t0, 'anim': 'fall'})
            elif not cast and not any(p.get('mode') == 'insert' for p in props):
                props.append({'e': e, 'mode': 'insert', 't': t0, 'd': round(dur - t0 - 0.1, 2), 'shape': shp})
            else:
                gi += 1
                props.append({'e': e, 'shape': shp, 'x': round(sx + sd * (0.75 + 0.6 * (gi - 1)) if n <= 1 else (gaps[gi - 1] if gi <= len(gaps) else gaps[-1] + 0.5 * (gi - len(gaps))), 2), 'z': 0.45 + 0.1 * gi, 'size': SHAPES[shp]['size'] if shp else OBJ_SIZE.get(e, 0.55), 't': t0, 'glow': 1 if e in '💰💎👑🏆💍🔑' else 0})
        if not loc_changed and shots:      # предмет уже стоит с прошлого кадра — не появляется заново
            old = {q['e']: q for q in shots[-1]['props'] if q.get('mode') != 'insert' and 'x' in q}
            for pr in props:
                q = old.get(pr.get('e'))
                if q and pr.get('mode') != 'insert' and pr.get('anim') != 'fall' and 't' in pr:
                    pr['t'] = 0; pr['x'] = q['x']; pr['z'] = q['z']
        for pr in props:
            if pr.get('t', 0) > 0.2:
                sfx.append((pr['t'] + (0.45 if pr.get('anim') == 'fall' else 0), 'thud' if pr.get('anim') == 'fall' else 'pop'))
        for c in cast:
            if c.get('holdT', 0) > 0.2:
                sfx.append((c['holdT'], 'pop'))
        for i, k in fxs:
            t0 = round(max(0, wt(i) - 0.1), 2)
            if k == 'explosion':
                fx.append({'k': 'explosion', 'x': round(sx + sd * 2.2, 2), 'y': 1.0, 'z': 1.2, 't': t0}); sfx.append((t0, 'boom'))
                for c in cast:
                    c.setdefault('expr', 'scared')
            elif k == 'fire' and loc == 'cave':
                sfx.append((0, 'fire'))      # в пещере костёр уже есть в декорации
            elif k == 'fire':
                props.append({'k': 'fire', 'e': '🔥', 'x': round(sx + sd * 1.7 if cast else 0, 2), 'z': 0.9, 'size': 1.2}); sfx.append((0, 'fire'))
            elif k == 'magic':
                fx.append({'k': 'magic', 'x': round(sx + sd * 0.7, 2), 'y': 1.3, 'z': 0, 't': t0}); sfx.append((t0, 'chime'))
            elif k == 'sparkle':
                fx.append({'k': 'sparkle', 'x': round(sx + sd * 0.8, 2), 'y': 0.5, 'z': 0.4, 't': t0}); sfx.append((t0, 'chime'))
            elif k in ('hearts', 'money', 'smoke'):
                fx.append({'k': k, 'x': sx, 'y': 1.9 if k != 'smoke' else 0.3, 'z': 0.2 if k != 'smoke' else 2.5, 't': t0})
            elif k == 'confetti':
                fx.append({'k': 'confetti', 't': t0}); sfx.append((t0, 'ding'))
            elif k == 'shake':
                fx.append({'k': 'shake', 't': t0}); sfx.append((t0, 'boom'))
        if sub and akey in ('love', 'hug'):
            fx.append({'k': 'hearts', 'x': sx + (0.8 if others else 0), 'y': 1.9, 'z': 0.1, 't': 0.3})
        if akey == 'cheer':
            fx.append({'k': 'confetti', 't': 0.2})
        if akey == 'sing' or akey == 'play' or akey == 'dance':
            fx.append({'k': 'notes', 'x': sx, 'y': 1.9, 'z': 0.1, 't': 0.2})
        if akey == 'sleep' and sub:
            fx.append({'k': 'zzz', 'x': sx, 'y': 1.0, 'z': 0.1, 't': 0.3})
        # крупная цифра
        big = None
        for i, w in enumerate(toks):
            if not cine and (re.match(r'^\d{2,}%?$', w) or re.match(r'^\d%$', w)):
                big = {'s': w, 't': round(max(0.1, wt(i) - 0.1), 2)}
                break
        # камера
        ct, cm = 'full', {}
        if not cast:
            ct = 'insert' if any(p.get('mode') == 'insert' for p in props) else 'wide'
            cm = {'pan': 1.6 if ct == 'wide' else 0, 'push': 0.1, 'x': 0}
        elif loc_changed and n >= 2:
            ct = 'wide'; cm = {'push': 0.12}
        elif akey in MOVES or any('from' in c for c in cast):
            ct = 'full'
        elif speaker and n >= 2:
            ct = 'two' if (len(cam_hist) and cam_hist[-1] in ('medium', 'close')) or li % 3 == 0 else 'medium'
            if ct == 'medium':
                cm['tgt'] = [speaker]
            if say.rstrip().endswith('!') and li % 2:
                ct = 'close'; cm = {'tgt': [speaker], 'push': 0.1}
        elif akey in ('cry', 'think', 'scared', 'sad', 'surprised', 'angry', 'laugh', 'idea', 'love', 'happy', 'cough', 'stagger') and sub and not sub.get('mount'):
            ct = 'close' if n == 1 or li % 2 == 0 else 'medium'; cm = {'tgt': [subj], 'push': 0.09}
        elif akey in ('order', 'cheer') and sub and actors[subj].get('role') in ('king', 'khan', 'queen', 'batyr', 'hero', 'boss'):
            ct = 'low'
        elif akey in ('dead', 'fall', 'sleep'):
            ct = 'high' if li % 2 else 'full'
        elif n == 1:
            ct = ['full', 'medium', 'full', 'close'][len([1 for h in cam_hist if h]) % 4] if not (sub and sub.get('mount')) else 'full'
        elif n >= 3:
            ct = 'wide' if cam_hist[-1:] != ['wide'] else 'full'
        if len(cam_hist) >= 2 and cam_hist[-1] == cam_hist[-2] == ct and cast:
            ct = {'full': 'medium' if n == 1 else 'two', 'two': 'full', 'medium': 'full', 'close': 'medium', 'wide': 'full'}.get(ct, 'full')
            if ct == 'medium':
                cm['tgt'] = [speaker or subj or cast[0]['id']]
        if any(c.get('act') in ('fall', 'lie', 'sleep', 'dead', 'faint') for c in cast) and ct != 'insert':      # лежащий герой шире стоящего — берём общий план
            ct = 'wide'; cm = {}
        if ct in ('close', 'medium') and 'tgt' not in cm and cast:
            cm['tgt'] = [speaker or subj or cast[0]['id']]
        if sub and sub.get('from') and abs(sub['from'][0]) > 5 and n > 1 and ct in ('full', 'wide', 'two'):
            ct = 'full'; cm = {'tgt': [subj], 'follow': True, 'push': 0}
        if sub and others and akey in ('punch', 'kick', 'shoot', 'hug', 'love', 'give', 'help', 'take', 'buy', 'order') and ct in ('full', 'wide', 'two'):
            ct = 'two'; cm = {'tgt': [subj, others[0]['id']]}
        if ct in ('close', 'medium', 'low', 'high'):
            for c in cast:
                if c.get('stay'):
                    c.pop('from', None); c.pop('move', None); c.pop('stay', None)
        cm['type'] = ct
        cam_hist.append(ct)
        trans = 'fade' if loc_changed and shots else ('flash' if any(f['k'] == 'explosion' and f['t'] < 0.3 for f in fx) else ('move' if shots and ct in ('full', 'two', 'wide') and cam_hist[-2:-1] and cam_hist[-2] in ('full', 'two', 'wide') else 'cut'))
        sh = {'loc': loc, 'time': tod, 'weather': None if loc in INDOOR or loc in ('cave', 'underwater', 'space') else weather, 'seed': 0, 'cam': cm, 'cast': cast, 'props': props, 'fx': fx, 'trans': trans if shots else 'cut', 'text': say, 'dur': round(dur, 2), 'sfx': sfx, 'speaker': speaker, 'wx': weather}
        if cine:
            if sh['time'] == 'day':
                sh['time'] = 'sunset'
            if cur_hud:
                sh['hud'] = cur_hud
        if big:
            sh['big'] = big
        shots.append(sh)
        prev_loc = loc
        stage = [c['id'] for c in cast if 'exit' not in c]
        if subj:
            last_subj = subj
        if speaker:
            last_speaker = speaker
    for a in actors.values():
        a.pop('shown', None); a.pop('auto', None)
    plan = {'fmt': fmt, 'seed': int(seed), 'captions': bool(captions), 'actors': actors, 'shots': shots, 'lang': detect_lang(text), 'fadeEnd': True}
    plan['shapes'] = {k: SHAPES[k]['shape'] for k in used_shapes if k in SHAPES}
    if cine:
        plan.update(style='cine', fps=24, bar=False)
        if 'me' in alias:
            actors[alias['me']].setdefault('over', {})['tc'] = '#d8483c'      # герой узнаётся по одному цвету одежды
    if look_p:
        plan['look'] = look_p
    if draw and draw[2] == '3d':
        plan['engine'] = '3d'
        plan['s3'] = rm or {}
    elif rm:
        plan['rm'] = rm
    if title:
        plan['title'] = title
    retime(plan, [s['dur'] for s in shots])
    return plan


def TW_SIZE(e):
    return {'🐎': 1.9, '🐪': 2.2, '🐘': 3.0, '🐄': 1.6, '🐂': 1.7, '🐻': 1.7, '🦁': 1.4, '🐅': 1.4, '🐉': 3.2, '🦖': 4.0, '🦒': 3.6, '🐋': 4.0, '🦈': 1.5, '🫏': 1.5, '🦌': 1.8}.get(e, 1.0)


def retime(plan, durs, lead=0.0):
    """Расставляет времена шотов и слов субтитров по длительностям строк (с голосом — по реальным)."""
    t = 0.0
    for sh, d in zip(plan['shots'], durs):
        d = max(1.2, float(d))
        sh['t0'], sh['t1'] = round(t, 3), round(t + d, 3)
        ws = [w for w in re.sub(r'^[—–-]\s*', '', sh['text']).replace(' — ', ' ').replace(' – ', ' ').split() if re.search(r'\w', w)]
        span = max(0.4, d - 0.35 - lead)
        tot = sum(len(w) + 2 for w in ws) or 1
        tt, words = t + 0.08 + lead, []
        for w in ws:
            dw = span * (len(w) + 2) / tot
            words.append([w.strip('«»"“”'), round(tt, 3), round(tt + dw, 3)])
            tt += dw
        sh['words'] = words
        t += d
    plan['dur'] = round(t, 3)
    return plan


# ---------------------------------------------------------------- звук
def _ff(ffmpeg):
    return ffmpeg or 'ffmpeg'


def decode(path, ffmpeg='ffmpeg'):
    r = subprocess.run([_ff(ffmpeg), '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError('не удалось прочитать звук: %s' % os.path.basename(path))
    return np.frombuffer(r.stdout, np.float32).copy()


def _post(url, body, headers, timeout=90):
    import urllib.request
    req = urllib.request.Request(url, data=json.dumps(body).encode('utf-8'), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def tts_line(text, mode, lang, key='', voice='', ffmpeg='ffmpeg', tmp=None):
    """Одна строка голосом -> float32 моно SR. mode: google | eleven | system. Ключи не сохраняются."""
    if mode == 'google':
        style = {'ru': 'Прочитай выразительно, как рассказчик сказки: ', 'kk': 'Ертегі айтушы сияқты мәнерлеп оқы: ', 'en': 'Read expressively like a storyteller: '}.get(lang, '')
        url = 'https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent'
        body = {'contents': [{'parts': [{'text': style + text}]}], 'generationConfig': {'responseModalities': ['AUDIO'], 'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voice or 'Charon'}}}}}
        res = json.loads(_post(url, body, {'Content-Type': 'application/json', 'x-goog-api-key': key}).decode('utf-8'))
        part = res['candidates'][0]['content']['parts'][0]['inlineData']
        m = re.search(r'rate=(\d+)', part.get('mimeType', ''))
        rate = int(m.group(1)) if m else 24000
        pcm = np.frombuffer(base64.b64decode(part['data']), '<i2').astype(np.float32) / 32768
        n = int(len(pcm) * SR / rate)
        return np.interp(np.linspace(0, len(pcm) - 1, n), np.arange(len(pcm)), pcm).astype(np.float32)
    if mode == 'eleven':
        mp3 = _post('https://api.elevenlabs.io/v1/text-to-speech/%s?output_format=mp3_44100_128' % (voice or 'pNInz6obpgDQGcFmaJgB'), {'text': text, 'model_id': 'eleven_multilingual_v2'}, {'xi-api-key': key, 'Content-Type': 'application/json'})
        p = os.path.join(tmp, 'el.mp3'); open(p, 'wb').write(mp3)
        return decode(p, ffmpeg)
    if mode == 'system':
        p = os.path.join(tmp, 'sys.wav' if sys.platform == 'win32' else 'sys.aiff')
        if sys.platform == 'win32':
            tf = os.path.join(tmp, 'say.txt'); open(tf, 'w', encoding='utf-8').write(text)
            ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$c = '%s'; $v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like ($c + '*') } | Select-Object -First 1; if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
                  "$s.Rate = 1; $s.SetOutputToWaveFile('%s'); $s.Speak([IO.File]::ReadAllText('%s', [Text.Encoding]::UTF8)); $s.Dispose()") % ({'ru': 'ru', 'en': 'en', 'kk': 'kk'}.get(lang, 'en'), p.replace("'", "''"), tf.replace("'", "''"))
            r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
        elif sys.platform == 'darwin':
            r = subprocess.run(['say', '-o', p, text], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        else:
            raise RuntimeError('системный голос есть только на Windows и Mac')
        if r.returncode != 0 or not os.path.exists(p):
            raise RuntimeError('системный голос не сработал: %s' % r.stderr.decode('utf-8', 'ignore')[-200:])
        return decode(p, ffmpeg)
    raise ValueError(mode)


def _trim(x, thr=0.012):
    idx = np.where(np.abs(x) > thr)[0]
    return x[max(0, idx[0] - 800):idx[-1] + 2000] if len(idx) else x[:1]


def make_voice(plan, voice, ffmpeg='ffmpeg', log=print, tmp=None):
    """Возвращает (звук или None). Пересчитывает времена шотов под голос и кладёт plan['mouth'] (рот по громкости)."""
    mode = (voice or {}).get('mode', 'none')
    shots = plan['shots']
    if mode == 'none':
        return None
    gap = 0.22
    if mode == 'file':
        x = decode(voice['path'], ffmpeg)
        x = x / (np.abs(x).max() + 1e-9) * 0.9
        # строки по слогам, границы притягиваем к паузам
        hop = 441
        env = np.sqrt(np.convolve(x ** 2, np.ones(hop * 4) / (hop * 4), 'same'))[::hop]
        sp = env > max(0.02, np.percentile(env, 60) * 0.25)
        cum = np.cumsum(sp) / max(1, sp.sum())
        syl = [max(1, len(re.findall(r'[аеёиоуыэюяәіөұүaeiouy]', s['text'].lower()))) for s in shots]
        tot, acc, cuts = sum(syl), 0, []
        sil = np.where(~sp)[0]
        for k in syl[:-1]:
            acc += k
            i = int(np.searchsorted(cum, acc / tot))
            if len(sil):
                near = sil[np.argmin(np.abs(sil - i))]
                if abs(near - i) < 60:
                    i = int(near)
            cuts.append(i * hop / SR)
        b = [0.0] + cuts + [len(x) / SR + 0.3]
        durs = [max(1.0, b[i + 1] - b[i]) for i in range(len(shots))]
        out = x
    else:
        key = voice.get('key', '')
        segs = []
        for i, sh in enumerate(shots):
            log('голос: строка %d из %d' % (i + 1, len(shots)))
            try:
                s = _trim(tts_line(sh['text'], mode, plan.get('lang', 'ru'), key, voice.get('name', ''), ffmpeg, tmp))
            except Exception as e:
                raise RuntimeError('озвучка не получилась (строка %d): %s' % (i + 1, str(e)[:160]))
            s = s / (np.abs(s).max() + 1e-9) * 0.9
            segs.append(s)
        durs = [len(s) / SR + gap for s in segs]
        out = np.zeros(int(sum(durs) * SR) + SR // 2, np.float32)
        t = 0.0
        for s, d in zip(segs, durs):
            i = int((t + 0.05) * SR); out[i:i + len(s)] += s; t += d
    retime(plan, durs, lead=0.02)
    n = int(plan['dur'] * 30) + 2
    hop = SR // 30
    pad = np.zeros(n * hop + hop, np.float32); pad[:min(len(out), len(pad))] = out[:len(pad)]
    rms = np.sqrt((pad[:n * hop].reshape(n, hop) ** 2).mean(1))
    ref = np.percentile(rms[rms > 0.01], 85) if (rms > 0.01).any() else 1
    m = np.clip(rms / (ref + 1e-9), 0, 1) ** 0.7
    m = np.where(m < 0.12, 0, m)
    m[1:-1] = (m[:-2] + 2 * m[1:-1] + m[2:]) / 4
    mouth = [0.0] * n
    for sh in shots:                    # рот двигается только на репликах персонажа
        if sh.get('speaker'):
            for f in range(int(sh['t0'] * 30), min(n, int(sh['t1'] * 30))):
                mouth[f] = round(float(m[f]), 3)
    plan['mouth'] = mouth
    return out


def mood_of(plan):
    text = ' '.join(s['text'] for s in plan['shots']).lower()
    best, bs = 'calm', 0
    for k, stems in TW.MOODS.items():
        sc = sum(text.count(st) for st in stems.split())
        if sc > bs:
            best, bs = k, sc
    return best


def make_audio(plan, voice, out_wav, music='auto', ffmpeg='ffmpeg', log=print):
    """Сведение: голос + музыка (приглушается под голос) + атмосфера места + звуки событий. Всё своё: файлы NBS или синтез."""
    try:
        import balls3d_slib as S
    except Exception:
        S = None
    dur = plan['dur']; N = int((dur + 0.4) * SR)
    mix = np.zeros(N, np.float32)

    def add(t, x, g=1.0):
        i = int(max(0, t) * SR); j = min(N, i + len(x))
        if j > i:
            mix[i:j] += (x[:j - i] * g).astype(np.float32)

    def asset(kind, name):
        p = os.path.join(HERE, kind, name + '.mp3')
        return p if os.path.exists(p) else None

    loaded = {}

    def load(kind, name):
        k = kind + name
        if k not in loaded:
            p = asset(kind, name)
            try:
                loaded[k] = decode(p, ffmpeg) if p else None
            except Exception:
                loaded[k] = None
        return loaded[k]

    def loop(x, n):
        return np.tile(x, n // len(x) + 1)[:n] if x is not None and len(x) > SR // 2 else None
    # голос и его огибающая
    venv = np.zeros(N, np.float32)
    if voice is not None:
        v = voice[:N]; mix[:len(v)] += v
        e = np.abs(np.pad(v, (0, N - len(v))))
        k = SR // 8
        venv = np.minimum(1, np.convolve(e, np.ones(k) / k, 'same') * 6).astype(np.float32)
    # музыка
    mood = mood_of(plan) if music in ('auto', None) else music
    if mood and mood != 'none':
        m = loop(load('music', mood), N)
        if m is not None:
            m = m / (np.abs(m).max() + 1e-9)
            g = (0.26 if voice is not None else 0.5) * (1 - 0.55 * venv)
            fi = np.minimum(1, np.arange(N) / (SR * 0.6)) * np.minimum(1, (N - np.arange(N)) / (SR * 1.2))
            mix += (m * g * fi).astype(np.float32)
        else:
            log('музыка «%s» не найдена — ролик без музыки' % mood)
    # атмосфера по шотам
    for sh in plan['shots']:
        amb = 'rain' if sh.get('wx') in ('rain', 'storm') else ('night' if sh.get('time') == 'night' and sh['loc'] not in INDOOR else AMB.get(sh['loc']))
        if any(p.get('k') == 'fire' for p in sh.get('props', [])):
            amb = 'fire'
        a = load('sfx', amb) if amb else None
        if a is not None:
            i, j = int(sh['t0'] * SR), min(N, int(sh['t1'] * SR)); seg = loop(a, j - i)
            if seg is not None:
                f = int(0.15 * SR); w = np.ones(j - i, np.float32); w[:f] = np.linspace(0, 1, f)[:len(w[:f])]; w[-f:] = np.linspace(1, 0, f)[:len(w[-f:])]
                mix[i:j] += seg / (np.abs(a).max() + 1e-9) * 0.16 * w
        if sh.get('wx') == 'storm':
            th = load('sfx', 'thunder')
            if th is not None:
                add(sh['t0'] + 0.4, th[:SR * 3] / (np.abs(th).max() + 1e-9), 0.4)
    # события
    if S is not None:
        T = lambda d: np.arange(int(d * SR)) / SR

        def boom():
            t = T(1.2); return (np.sin(2 * np.pi * np.cumsum(55 + 90 * np.exp(-t / 0.05)) / SR) * np.exp(-t / 0.3) + S.lp(S.noise(len(t), 5), 900) * np.exp(-t / 0.25) * 0.8)

        def step(i):
            t = T(0.07); return S.lp(S.noise(len(t), 30 + i % 4), 700) * np.exp(-t / 0.018)

        def chime():
            t = T(1.3); return sum(np.sin(2 * np.pi * f * t) * np.exp(-t / 0.5) * a for f, a in ((1568, 0.5), (2093, 0.35), (2637, 0.25), (3136, 0.15)))
        for sh in plan['shots']:
            t0, d = sh['t0'], sh['t1'] - sh['t0']
            if sh.get('trans') in ('fade', 'move') and t0 > 0.1:
                add(t0 - 0.12, S.whoosh(0.5, True, 12), 0.22)
            if sh.get('trans') == 'flash':
                add(t0, S.crash(1.2), 0.2)
            for t, k in sh.get('sfx', []):
                if k == 'boom':
                    add(t0 + t, boom(), 0.7)
                elif k == 'chime':
                    add(t0 + t, chime(), 0.2)
                elif k == 'ding':
                    add(t0 + t, S.ding(), 0.25)
                elif k == 'pop':
                    tt = T(0.09); add(t0 + t, np.sin(2 * np.pi * np.cumsum(700 + 5000 * tt) / SR) * np.exp(-tt / 0.03), 0.3)
                elif k == 'thud':
                    add(t0 + t, S.rock_thud(2), 0.5)
            if sh.get('big'):
                add(t0 + sh['big']['t'], S.ding(1318.0, 1.0), 0.22)
            for c in sh.get('cast', []):
                if c.get('emote'):
                    add(t0 + c.get('et', 0.1), S.woodblock(1200.0), 0.22)
                mv = c.get('move')
                if (c.get('from') or c.get('exit')) and mv and not c.get('mount'):
                    per = 0.24 if mv == 'run' else 0.4
                    ts = np.arange(0.1, min(d * 0.9, 4.0), per) if c.get('from') else np.arange(max(0, d - 1.6), d, per)
                    for i, tt in enumerate(ts):
                        add(t0 + tt, step(i), 0.5)
                a = c.get('act')
                if a in ('punch', 'kick', 'hit'):
                    per = {'punch': 0.55, 'kick': 0.8, 'hit': 0.8}[a]
                    for i in range(min(4, int(d / per))):
                        add(t0 + per * (i + 0.45), S.rock_thud(i), 0.45)
                elif a in ('fall', 'faint'):
                    add(t0 + 0.42, S.rock_thud(1), 0.6)
                elif a == 'clap' or a == 'cheer':
                    for i in range(int(d / 0.22)):
                        add(t0 + 0.2 + i * 0.22, S.snap(), 0.12)
            if plan.get('mouth') is None and sh.get('speaker'):      # без голоса: мультяшное бормотание под рот
                rng = np.random.default_rng(int(t0 * 100) + 3); base = rng.uniform(170, 300)
                for w in sh.get('words', []):
                    tt = w[1]
                    while tt < w[2] - 0.05:
                        sd = rng.uniform(0.07, 0.12); t = T(sd); ph = 2 * np.pi * np.cumsum(base * rng.uniform(0.85, 1.25) * (1 + 0.15 * t / sd)) / SR
                        x = sum(np.sin(h * ph) / h for h in range(1, 8)); x = S.bp(x, float(rng.choice([500, 700, 900])), float(rng.choice([1800, 2400]))) * np.sin(np.pi * t / sd) ** 0.7
                        add(tt, x, 0.3); tt += sd + rng.uniform(0.01, 0.04)
    mix = np.tanh(mix * 1.15) / np.tanh(1.15)
    pk = np.abs(mix).max()
    if pk > 0:
        mix = mix / pk * 0.89
    end = int(dur * SR); f = int(0.35 * SR); mix[end - f:end] *= np.linspace(1, 0, f); mix[end:] = 0
    d = (np.clip(np.stack([mix, mix], 1), -1, 1) * 32767).astype('<i2')
    with wave.open(out_wav, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(d.tobytes())
    return mood


# ---------------------------------------------------------------- рендер
class Unavailable(RuntimeError):
    pass


def _launch(pw, gl=False):
    err = ''
    args = ['--allow-file-access-from-files', '--autoplay-policy=no-user-gesture-required']
    if gl:
        args += ['--ignore-gpu-blocklist', '--enable-gpu-rasterization', '--enable-unsafe-swiftshader', '--use-angle=default']
    for ch in (os.environ.get('NBS_GL_CHANNEL') or None, 'msedge', 'chrome', None):
        try:
            kw = {'headless': True, 'args': args}
            if ch:
                kw['channel'] = ch
            return pw.chromium.launch(**kw)
        except Exception as e:
            err = str(e).splitlines()[0][:200]
    raise Unavailable('не нашёл браузер Edge/Chrome (%s)' % err)


def _page(pw, plan, k=1.0):
    try:
        from playwright.sync_api import sync_playwright  # noqa
    except Exception as e:
        raise Unavailable('нужен пакет playwright: %s' % str(e)[:120])
    is3d = plan.get('engine') == '3d'
    browser = _launch(pw, is3d)
    w, h = {'9x16': (1080, 1920), '16x9': (1920, 1080), '1x1': (1080, 1080)}.get(plan.get('fmt', '9x16'), (1080, 1920))
    page = browser.new_page(viewport={'width': int(w * k), 'height': int(h * k)})
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    if is3d:      # настоящий 3D: страница движка gl3d + сцена мультфильма
        eng = os.path.join(HERE, 'gl3d', 'engine.html')
        if not os.path.exists(eng):
            browser.close()
            raise Unavailable('нет 3D-движка gl3d/engine.html')
        page.goto('file:///' + eng.replace('\\', '/').lstrip('/') + '?w=%d&h=%d' % (int(w * k) // 2 * 2, int(h * k) // 2 * 2))
        try:
            page.wait_for_function('window.ready === true', timeout=60000)
            src = open(os.path.join(HERE, 'toonfilm', 'puppet.js'), encoding='utf-8').read()
            i = src.index('const ROLE = {')
            page.add_script_tag(content=src[i:src.index('\n};', i) + 3])
            page.add_script_tag(content=open(os.path.join(HERE, 'toonfilm3d', 'stage3d.js'), encoding='utf-8').read())
            page.evaluate('p => initPlan(p)', plan)
        except Exception as e:
            browser.close()
            raise Unavailable('3D-движок не загрузился: %s' % ((errs[0] if errs else str(e))[:200]))
        return browser, page, errs
    url = 'file:///' + os.path.join(HERE, 'toonfilm', 'engine.html').replace('\\', '/').lstrip('/') + '?k=%s&fmt=%s' % (k, plan.get('fmt', '9x16'))
    page.goto(url)
    try:
        page.wait_for_function('window.ready === true', timeout=60000)
    except Exception:
        browser.close()
        raise Unavailable('движок не загрузился%s' % ((': ' + errs[0][:200]) if errs else ''))
    page.evaluate('p => initPlan(p)', plan)
    return browser, page, errs


def storyboard(plan, k=0.3, log=print, only=None):
    """По одному кадру на шот (середина) -> список JPEG-байтов. only — номера шотов (для быстрого предпросмотра)."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        browser, page, errs = _page(pw, plan, k)
        try:
            for i, sh in enumerate(plan['shots']):
                if only is not None and i not in only:
                    continue
                d = page.evaluate('t => frame(t)', sh['t0'] + (sh['t1'] - sh['t0']) * 0.62)
                out.append(base64.b64decode(d.split(',', 1)[1]))
        finally:
            browser.close()
    return out


def render(plan, out_mp4, voice=None, music='auto', fps=30, ffmpeg='ffmpeg', log=print, progress=None, stop=None):
    """Снимает ролик. voice: {'mode': none|file|system|google|eleven, 'path', 'key', 'name'}. Возвращает dict с отчётом проверки."""
    from playwright.sync_api import sync_playwright
    tmp = tempfile.mkdtemp(prefix='toon_')
    vid, wav = os.path.join(tmp, 'video.mp4'), os.path.join(tmp, 'audio.wav')
    plan = json.loads(json.dumps(plan))
    fps = plan.get('fps') or fps
    if progress:
        progress(0.01, 'голос')
    vx = make_voice(plan, voice, ffmpeg, log, tmp)
    with sync_playwright() as pw:
        browser, page, errs = _page(pw, plan, float(plan.get('k') or 1.0))      # k: 1 = 1080p, 4/3 = 1440p, 2 = 4K
        try:
            n = int(round(plan['dur'] * fps))
            log('Мульт-истории: %d сцен, %d персонажей, %.1f с, %d кадров' % (len(plan['shots']), len(plan['actors']), plan['dur'], n))
            ff = subprocess.Popen([_ff(ffmpeg), '-v', 'error', '-y', '-f', 'image2pipe', '-framerate', str(fps), '-c:v', 'mjpeg', '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23' if (plan.get('style') == 'cine' or plan.get('look')) else '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', vid],
                                  stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
            t0 = time.time()
            try:
                for i in range(n):
                    if stop and stop():
                        raise RuntimeError('остановлено')
                    d = page.evaluate('t => frame(t)', i / fps)
                    ff.stdin.write(base64.b64decode(d.split(',', 1)[1]))
                    if progress and (i % 15 == 0 or i == n - 1):
                        el = time.time() - t0
                        progress(0.05 + (i + 1) / n * 0.85, 'кадр %d / %d, осталось ~%d с' % (i + 1, n, el / (i + 1) * (n - i - 1)))
            finally:
                try:
                    ff.stdin.close()
                except Exception:
                    pass
                ff.wait()
            if ff.returncode != 0 or not os.path.exists(vid):
                raise RuntimeError('FFmpeg не собрал видео: %s' % ff.stderr.read().decode('utf-8', 'ignore')[-300:])
            if errs:
                log('замечание движка: %s' % errs[0][:200])
        finally:
            browser.close()
    if progress:
        progress(0.92, 'звук')
    mood = make_audio(plan, vx, wav, music, ffmpeg, log)
    r = subprocess.run([_ff(ffmpeg), '-v', 'error', '-y', '-i', vid, '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out_mp4)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    if r.returncode != 0:
        raise RuntimeError('FFmpeg не добавил звук: %s' % r.stderr.decode('utf-8', 'ignore')[-300:])
    if progress:
        progress(0.97, 'проверка кадров')
    rep = check_video(str(out_mp4), ffmpeg)
    for f in (vid, wav):
        try:
            os.remove(f)
        except Exception:
            pass
    if progress:
        progress(1.0, 'готово')
    rep.update(path=str(out_mp4), dur=plan['dur'], shots=len(plan['shots']), mood=mood)
    return rep


def check_video(path, ffmpeg='ffmpeg'):
    """Покадровая проверка: чёрные, белые и застывшие кадры. {'ok', 'frames', 'black', 'white', 'frozen'}"""
    W, H = 54, 96
    r = subprocess.run([_ff(ffmpeg), '-v', 'error', '-i', path, '-vf', 'scale=%d:%d' % (W, H), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN)
    F = np.frombuffer(r.stdout, np.uint8)
    n = len(F) // (W * H)
    if n < 2:
        return {'ok': False, 'frames': n, 'black': [], 'white': [], 'frozen': []}
    F = F[:n * W * H].reshape(n, -1).astype(np.int16)
    mean = F.mean(1)
    diff = np.abs(np.diff(F, axis=0)).mean(1)
    black = [int(i) for i in np.where(mean < 6)[0] if 9 < i < n - 14]
    white = [int(i) for i in np.where(mean > 248)[0]]
    frozen, st = [], None
    for i, d in enumerate(diff):
        if d < 0.02:
            st = i if st is None else st
        else:
            if st is not None and i - st >= 20:
                frozen.append((st, i))
            st = None
    if st is not None and len(diff) - st >= 20:
        frozen.append((st, len(diff)))
    return {'ok': not black and not white and not frozen, 'frames': n, 'black': black[:20], 'white': white[:20], 'frozen': frozen[:10]}
