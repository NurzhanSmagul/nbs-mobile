"""Countries (EN/RU/KK names, regions), pre-rendered flags, team colours and fun names for participants."""
import os, json
import numpy as np

from .ff import asset

# code, English, Russian, Kazakh, region
_C = [
    ('KZ', 'Kazakhstan', 'Казахстан', 'Қазақстан', 'cis'), ('RU', 'Russia', 'Россия', 'Ресей', 'cis'),
    ('UZ', 'Uzbekistan', 'Узбекистан', 'Өзбекстан', 'cis'), ('KG', 'Kyrgyzstan', 'Кыргызстан', 'Қырғызстан', 'cis'),
    ('TJ', 'Tajikistan', 'Таджикистан', 'Тәжікстан', 'cis'), ('TM', 'Turkmenistan', 'Туркменистан', 'Түрікменстан', 'cis'),
    ('AZ', 'Azerbaijan', 'Азербайджан', 'Әзербайжан', 'cis'), ('GE', 'Georgia', 'Грузия', 'Грузия', 'cis'),
    ('AM', 'Armenia', 'Армения', 'Армения', 'cis'), ('BY', 'Belarus', 'Беларусь', 'Беларусь', 'cis'),
    ('UA', 'Ukraine', 'Украина', 'Украина', 'cis'), ('MD', 'Moldova', 'Молдова', 'Молдова', 'cis'),
    ('MN', 'Mongolia', 'Монголия', 'Моңғолия', 'asia'),
    ('US', 'USA', 'США', 'АҚШ', 'americas'), ('CA', 'Canada', 'Канада', 'Канада', 'americas'),
    ('MX', 'Mexico', 'Мексика', 'Мексика', 'americas'), ('BR', 'Brazil', 'Бразилия', 'Бразилия', 'americas'),
    ('AR', 'Argentina', 'Аргентина', 'Аргентина', 'americas'), ('CL', 'Chile', 'Чили', 'Чили', 'americas'),
    ('CO', 'Colombia', 'Колумбия', 'Колумбия', 'americas'), ('PE', 'Peru', 'Перу', 'Перу', 'americas'),
    ('VE', 'Venezuela', 'Венесуэла', 'Венесуэла', 'americas'), ('EC', 'Ecuador', 'Эквадор', 'Эквадор', 'americas'),
    ('BO', 'Bolivia', 'Боливия', 'Боливия', 'americas'), ('PY', 'Paraguay', 'Парагвай', 'Парагвай', 'americas'),
    ('UY', 'Uruguay', 'Уругвай', 'Уругвай', 'americas'), ('CU', 'Cuba', 'Куба', 'Куба', 'americas'),
    ('JM', 'Jamaica', 'Ямайка', 'Ямайка', 'americas'), ('DO', 'Dominican Rep.', 'Доминикана', 'Доминикан Республикасы', 'americas'),
    ('CR', 'Costa Rica', 'Коста-Рика', 'Коста-Рика', 'americas'), ('PA', 'Panama', 'Панама', 'Панама', 'americas'),
    ('GT', 'Guatemala', 'Гватемала', 'Гватемала', 'americas'), ('HN', 'Honduras', 'Гондурас', 'Гондурас', 'americas'),
    ('GB', 'United Kingdom', 'Великобритания', 'Ұлыбритания', 'europe'), ('DE', 'Germany', 'Германия', 'Германия', 'europe'),
    ('FR', 'France', 'Франция', 'Франция', 'europe'), ('ES', 'Spain', 'Испания', 'Испания', 'europe'),
    ('IT', 'Italy', 'Италия', 'Италия', 'europe'), ('PT', 'Portugal', 'Португалия', 'Португалия', 'europe'),
    ('NL', 'Netherlands', 'Нидерланды', 'Нидерланд', 'europe'), ('BE', 'Belgium', 'Бельгия', 'Бельгия', 'europe'),
    ('CH', 'Switzerland', 'Швейцария', 'Швейцария', 'europe'), ('AT', 'Austria', 'Австрия', 'Австрия', 'europe'),
    ('SE', 'Sweden', 'Швеция', 'Швеция', 'europe'), ('NO', 'Norway', 'Норвегия', 'Норвегия', 'europe'),
    ('DK', 'Denmark', 'Дания', 'Дания', 'europe'), ('FI', 'Finland', 'Финляндия', 'Финляндия', 'europe'),
    ('IS', 'Iceland', 'Исландия', 'Исландия', 'europe'), ('IE', 'Ireland', 'Ирландия', 'Ирландия', 'europe'),
    ('PL', 'Poland', 'Польша', 'Польша', 'europe'), ('CZ', 'Czechia', 'Чехия', 'Чехия', 'europe'),
    ('SK', 'Slovakia', 'Словакия', 'Словакия', 'europe'), ('HU', 'Hungary', 'Венгрия', 'Венгрия', 'europe'),
    ('RO', 'Romania', 'Румыния', 'Румыния', 'europe'), ('BG', 'Bulgaria', 'Болгария', 'Болгария', 'europe'),
    ('GR', 'Greece', 'Греция', 'Грекия', 'europe'), ('RS', 'Serbia', 'Сербия', 'Сербия', 'europe'),
    ('HR', 'Croatia', 'Хорватия', 'Хорватия', 'europe'), ('SI', 'Slovenia', 'Словения', 'Словения', 'europe'),
    ('BA', 'Bosnia', 'Босния и Герцеговина', 'Босния және Герцеговина', 'europe'), ('AL', 'Albania', 'Албания', 'Албания', 'europe'),
    ('MK', 'North Macedonia', 'Северная Македония', 'Солтүстік Македония', 'europe'), ('ME', 'Montenegro', 'Черногория', 'Черногория', 'europe'),
    ('LT', 'Lithuania', 'Литва', 'Литва', 'europe'), ('LV', 'Latvia', 'Латвия', 'Латвия', 'europe'),
    ('EE', 'Estonia', 'Эстония', 'Эстония', 'europe'), ('CY', 'Cyprus', 'Кипр', 'Кипр', 'europe'),
    ('MT', 'Malta', 'Мальта', 'Мальта', 'europe'), ('LU', 'Luxembourg', 'Люксембург', 'Люксембург', 'europe'),
    ('TR', 'Turkey', 'Турция', 'Түркия', 'asia'), ('CN', 'China', 'Китай', 'Қытай', 'asia'),
    ('JP', 'Japan', 'Япония', 'Жапония', 'asia'), ('KR', 'South Korea', 'Южная Корея', 'Оңтүстік Корея', 'asia'),
    ('KP', 'North Korea', 'Северная Корея', 'Солтүстік Корея', 'asia'), ('IN', 'India', 'Индия', 'Үндістан', 'asia'),
    ('PK', 'Pakistan', 'Пакистан', 'Пәкістан', 'asia'), ('BD', 'Bangladesh', 'Бангладеш', 'Бангладеш', 'asia'),
    ('ID', 'Indonesia', 'Индонезия', 'Индонезия', 'asia'), ('PH', 'Philippines', 'Филиппины', 'Филиппин', 'asia'),
    ('VN', 'Vietnam', 'Вьетнам', 'Вьетнам', 'asia'), ('TH', 'Thailand', 'Таиланд', 'Тайланд', 'asia'),
    ('MY', 'Malaysia', 'Малайзия', 'Малайзия', 'asia'), ('SG', 'Singapore', 'Сингапур', 'Сингапур', 'asia'),
    ('MM', 'Myanmar', 'Мьянма', 'Мьянма', 'asia'), ('KH', 'Cambodia', 'Камбоджа', 'Камбоджа', 'asia'),
    ('LA', 'Laos', 'Лаос', 'Лаос', 'asia'), ('NP', 'Nepal', 'Непал', 'Непал', 'asia'), ('LK', 'Sri Lanka', 'Шри-Ланка', 'Шри-Ланка', 'asia'),
    ('AF', 'Afghanistan', 'Афганистан', 'Ауғанстан', 'asia'), ('IR', 'Iran', 'Иран', 'Иран', 'asia'),
    ('IQ', 'Iraq', 'Ирак', 'Ирак', 'asia'), ('SA', 'Saudi Arabia', 'Саудовская Аравия', 'Сауд Арабиясы', 'asia'),
    ('AE', 'UAE', 'ОАЭ', 'БАӘ', 'asia'), ('QA', 'Qatar', 'Катар', 'Катар', 'asia'), ('KW', 'Kuwait', 'Кувейт', 'Кувейт', 'asia'),
    ('OM', 'Oman', 'Оман', 'Оман', 'asia'), ('JO', 'Jordan', 'Иордания', 'Иордания', 'asia'), ('IL', 'Israel', 'Израиль', 'Израиль', 'asia'),
    ('LB', 'Lebanon', 'Ливан', 'Ливан', 'asia'), ('SY', 'Syria', 'Сирия', 'Сирия', 'asia'), ('YE', 'Yemen', 'Йемен', 'Йемен', 'asia'),
    ('TW', 'Taiwan', 'Тайвань', 'Тайвань', 'asia'), ('HK', 'Hong Kong', 'Гонконг', 'Гонконг', 'asia'),
    ('AU', 'Australia', 'Австралия', 'Аустралия', 'oceania'), ('NZ', 'New Zealand', 'Новая Зеландия', 'Жаңа Зеландия', 'oceania'),
    ('EG', 'Egypt', 'Египет', 'Мысыр', 'africa'), ('MA', 'Morocco', 'Марокко', 'Марокко', 'africa'),
    ('DZ', 'Algeria', 'Алжир', 'Алжир', 'africa'), ('TN', 'Tunisia', 'Тунис', 'Тунис', 'africa'), ('LY', 'Libya', 'Ливия', 'Ливия', 'africa'),
    ('NG', 'Nigeria', 'Нигерия', 'Нигерия', 'africa'), ('GH', 'Ghana', 'Гана', 'Гана', 'africa'), ('SN', 'Senegal', 'Сенегал', 'Сенегал', 'africa'),
    ('CI', "Cote d'Ivoire", "Кот-д'Ивуар", "Кот-д'Ивуар", 'africa'), ('CM', 'Cameroon', 'Камерун', 'Камерун', 'africa'),
    ('ZA', 'South Africa', 'ЮАР', 'Оңтүстік Африка', 'africa'), ('KE', 'Kenya', 'Кения', 'Кения', 'africa'),
    ('ET', 'Ethiopia', 'Эфиопия', 'Эфиопия', 'africa'), ('TZ', 'Tanzania', 'Танзания', 'Танзания', 'africa'),
    ('UG', 'Uganda', 'Уганда', 'Уганда', 'africa'), ('SD', 'Sudan', 'Судан', 'Судан', 'africa'), ('AO', 'Angola', 'Ангола', 'Ангола', 'africa'),
    ('CD', 'DR Congo', 'ДР Конго', 'Конго ДР', 'africa'), ('ZW', 'Zimbabwe', 'Зимбабве', 'Зимбабве', 'africa'),
    ('ZM', 'Zambia', 'Замбия', 'Замбия', 'africa'), ('MZ', 'Mozambique', 'Мозамбик', 'Мозамбик', 'africa'),
    ('MG', 'Madagascar', 'Мадагаскар', 'Мадагаскар', 'africa'),
]
COUNTRIES = [{'code': c, 'en': en, 'ru': ru, 'kk': kk, 'region': rg, 'pop': i} for i, (c, en, ru, kk, rg) in enumerate(_C)]
_BY = {c['code']: c for c in COUNTRIES}

POPULAR = ['US', 'BR', 'IN', 'KZ', 'RU', 'TR', 'DE', 'FR', 'GB', 'JP', 'KR', 'MX', 'ES', 'IT', 'ID', 'PH', 'VN', 'EG', 'SA', 'UA',
           'PL', 'CA', 'AU', 'AR', 'NG', 'PK', 'BD', 'CN', 'UZ', 'KG', 'PT', 'NL', 'SE', 'MA', 'TH', 'AZ', 'GE', 'CO', 'IR', 'ZA']

_colors = None


def _flag_colors():
    global _colors
    if _colors is None:
        try:
            with open(asset('flags', 'colors.json'), 'r', encoding='utf-8') as f:
                _colors = {k: tuple(v) for k, v in json.load(f).items()}
        except Exception:
            _colors = {}
    return _colors


def has_country(code):
    return code in _BY


def country(code):
    c = dict(_BY.get(code, {'code': code, 'en': code, 'ru': code, 'kk': code, 'region': 'world', 'pop': 999}))
    c['color'] = _flag_colors().get(code, (190, 190, 200))
    return c


def country_name(code, lang='en'):
    c = _BY.get(code)
    if not c:
        return code
    return c.get(lang) or c['en']


def popular(n=20, region=None, seed=None):
    if region and region != 'world':
        pool = [c['code'] for c in COUNTRIES if c['region'] == region]
        rest = [c for c in POPULAR if c in pool]
        pool = rest + [c for c in pool if c not in rest]
    else:
        pool = list(POPULAR) + [c['code'] for c in COUNTRIES if c['code'] not in POPULAR]
    if seed is not None:
        rng = np.random.default_rng(int(seed))
        head = pool[:max(n + 8, 24)]
        rng.shuffle(head)
        pool = head + pool[len(head):]
    return pool[:n]


# ---------------------------------------------------------------------- flags
_cache = {}


def _neutral(code, h=64):
    from PIL import Image, ImageDraw
    from .hud import font
    w = int(h * 1.5)
    im = Image.new('RGBA', (w, h), (150, 155, 165, 255))
    d = ImageDraw.Draw(im)
    d.text((w / 2, h / 2), code, font=font(int(h * 0.5), 800), fill=(255, 255, 255), anchor='mm')
    return im


def flag_rgba(code, height=None):
    """Wavy emoji-style flag (PIL RGBA) for HUD use."""
    from PIL import Image
    key = ('rgba', code, height)
    if key in _cache:
        return _cache[key]
    p = asset('flags', '%s.png' % code)
    im = Image.open(p).convert('RGBA') if os.path.exists(p) else _neutral(code)
    if height:
        im = im.resize((max(1, int(im.width * height / im.height)), int(height)), Image.LANCZOS)
    _cache[key] = im
    return im


def flag_rect(code):
    """Flat rectangular flag (numpy HxWx3 uint8) for painting on 3D objects."""
    key = ('rect', code)
    if key in _cache:
        return _cache[key]
    from PIL import Image
    p = asset('flags', '%s_rect.png' % code)
    if os.path.exists(p):
        arr = np.asarray(Image.open(p).convert('RGB'))
    else:
        arr = np.asarray(_neutral(code, 160).convert('RGB'))
    _cache[key] = arr
    return arr


# ---------------------------------------------------------------------- colours & names
_PAL = [(230, 57, 70), (29, 120, 230), (255, 196, 30), (46, 190, 100), (150, 80, 220), (255, 128, 30), (240, 90, 170),
        (30, 200, 220), (150, 215, 40), (245, 245, 245), (60, 60, 72), (160, 100, 60), (20, 60, 160), (20, 160, 140),
        (200, 30, 120), (120, 200, 255), (255, 230, 120), (100, 40, 160), (250, 160, 140), (90, 120, 40)]


def team_colors(n, seed=0):
    out = [_PAL[i % len(_PAL)] for i in range(n)]
    if n > len(_PAL):
        rng = np.random.default_rng(seed)
        for i in range(len(_PAL), n):
            h = rng.uniform(0, 1)
            import colorsys
            r, g, b = colorsys.hsv_to_rgb(h, 0.75, 0.95)
            out[i] = (int(r * 255), int(g * 255), int(b * 255))
    return out


NAMES_EN = ['Alex', 'Mia', 'Leo', 'Zara', 'Max', 'Nina', 'Omar', 'Lily', 'Sam', 'Eva', 'Tom', 'Aya', 'Ben', 'Ivy', 'Dan', 'Kim',
            'Noah', 'Emma', 'Liam', 'Olivia', 'Jack', 'Sofia', 'Lucas', 'Chloe', 'Ethan', 'Ava', 'Mason', 'Ella', 'Logan', 'Grace',
            'Ryan', 'Ruby', 'Adam', 'Luna', 'Kai', 'Nora', 'Finn', 'Maya', 'Jake', 'Isla', 'Theo', 'Zoe', 'Eli', 'Leah', 'Owen',
            'Aria', 'Luke', 'Hana', 'Jay', 'Sara', 'Milo', 'Amy', 'Rex', 'Ella', 'Ace', 'Bella', 'Nick', 'Cleo', 'Zack', 'Rose',
            'ProGamer', 'NoobMaster', 'SpeedyBoy', 'Shadow', 'Ninja', 'Blaze', 'Pixel', 'Turbo', 'Rocket', 'Ghost', 'Viper',
            'Storm', 'Frost', 'Comet', 'Bolt', 'Lucky', 'Champ', 'Boss', 'Tiger', 'Wolf', 'Falcon', 'Dragon', 'King', 'Queen']
NAMES_RU = ['Алихан', 'Айсулу', 'Ерлан', 'Аружан', 'Дамир', 'Амина', 'Нурлан', 'Дана', 'Тимур', 'Алина', 'Арман', 'Мадина',
            'Санжар', 'Жанель', 'Ислам', 'Камила', 'Максим', 'Анна', 'Артём', 'Мария', 'Иван', 'София', 'Дмитрий', 'Ева',
            'Никита', 'Полина', 'Егор', 'Дарья', 'Кирилл', 'Вика', 'Руслан', 'Лейла', 'Азамат', 'Асель', 'Мирас', 'Томирис',
            'Бекзат', 'Сабина', 'Ержан', 'Карина', 'Олжас', 'Диана', 'Асхат', 'Жасмин', 'Данияр', 'Милана', 'Альтаир', 'Айым',
            'Нуртас', 'Акбота', 'Марат', 'Гульнар', 'Саша', 'Лиза', 'Миша', 'Катя', 'Паша', 'Оля', 'Вова', 'Настя',
            'Нуб', 'Профи', 'Тигр', 'Волк', 'Ракета', 'Ниндзя', 'Тень', 'Шторм', 'Молния', 'Король', 'Чемпион', 'Босс']


def random_names(n, lang='en', seed=0):
    pool = list(NAMES_RU if lang in ('ru', 'kk') else NAMES_EN)
    rng = np.random.default_rng(seed)
    rng.shuffle(pool)
    out = pool[:n]
    while len(out) < n:
        out.append(pool[len(out) % len(pool)] + str(len(out)))
    return out
