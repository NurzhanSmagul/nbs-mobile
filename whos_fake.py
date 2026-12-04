"""SPOT THE FAKE 3D (whos_fake) - 'find the odd one out' puzzle Shorts.
Several levels of 3D scenes (crowds of people, flags, parked cars, forests / crates). In every scene ONE item is
different; a timer runs, then the fake is revealed with a red circle, a zoom and the explanation.
Viewers comment how many they found -> lots of comments. Every seed builds different scenes and differences."""
import math
import numpy as np

from nbs3d.math3d import normalize, rot_y, rot_x, ease_in_out
from nbs3d.mesh import Mesh, merge, box, box_bottom, cylinder, torus
from nbs3d.scene import Obj, Scene, Ground, Fog, Camera, Sprite, Light
from nbs3d.game import Game, sfx
from nbs3d.character import Character, anim
from nbs3d.vehicles import Car
from nbs3d import props3d

FPS = 30
HOOK = 2.6          # title card + fly-in
INTRO = 0.8         # "LEVEL k" banner
REVEAL = 1.9
END = 4.2
SEARCH = {1: 4.0, 2: 4.2, 3: 4.4, 4: 4.6, 5: 4.8}
SAFE = (330.0, 1240.0)      # screen band (1080x1920 px) the scene is framed into (HUD above, captions below)

LEVEL_NAMES = {1: ('EASY', 'ЛЕГКО', 'ОҢАЙ'), 2: ('EASY+', 'ЛЕГКО+', 'ОҢАЙ+'), 3: ('MEDIUM', 'СРЕДНЕ', 'ОРТАША'),
               4: ('HARD', 'СЛОЖНО', 'ҚИЫН'), 5: ('ONLY 1%', 'ТОЛЬКО 1%', 'ТЕК 1%')}
LEVEL_COLORS = {1: (90, 220, 120), 2: (170, 225, 70), 3: (255, 200, 61), 4: (255, 130, 60), 5: (235, 80, 210)}
LEVEL_ADJ = {1: ('An easy one!', 'Разминка!', 'Оңай бастаймыз!'), 2: ('Still easy?', 'Всё ещё легко?', 'Әлі оңай ма?'),
             3: ('Getting harder!', 'Становится сложнее!', 'Қиындай түсті!'), 4: ('This one is hard!', 'Это уже сложно!', 'Бұл қиын!'),
             5: ('Only 1% can find it!', 'Найдёт только 1%!', 'Тек 1% табады!')}
SEARCH_LINES = [('Can you spot it?', 'Сможешь найти?', 'Таба аласың ба?'),
                ('Look closely...', 'Смотри внимательно...', 'Мұқият қара...'),
                ('Where is it?', 'Где же он?', 'Ол қайда?')]

PEOPLE_DIFFS = {
    'shirt_far': (1, ('Different shirt!', 'Другая футболка!', 'Басқа футболка!')),
    'hat_add': (1, ('Wearing a hat!', 'В шапке!', 'Бас киім киген!')),
    'item_add': (1, ('Holding something!', 'Что-то в руке!', 'Қолында бірдеңе бар!')),
    'face_away': (2, ('Turned away!', 'Отвернулся!', 'Теріс қарап тұр!')),
    'wave': (2, ('Waving!', 'Машет рукой!', 'Қол бұлғап тұр!')),
    'expr': (3, None),
    'hat_color': (3, ('Different hat colour!', 'Другой цвет шапки!', 'Бас киімінің түсі басқа!')),
    'shirt_near': (4, ('Slightly different colour!', 'Чуть другой цвет!', 'Түсі сәл басқа!')),
    'turn': (4, ('Looking aside!', 'Смотрит в сторону!', 'Шетке қарап тұр!')),
    'tall': (5, ('A bit taller!', 'Чуть выше ростом!', 'Сәл ұзынырақ!')),
    'closed': (5, ('Eyes closed!', 'Глаза закрыты!', 'Көзі жұмулы!')),
}
EXPRS = {'sad': ('Sad face!', 'Грустное лицо!', 'Мұңды бет!'), 'angry': ('Angry face!', 'Злое лицо!', 'Ашулы бет!'),
         'shock': ('Shocked face!', 'Удивлённое лицо!', 'Таңғалған бет!')}
CAR_DIFFS = {
    'car_color': (1, ('Different colour!', 'Другой цвет!', 'Басқа түс!')),
    'police': (1, ('Police car!', 'Полицейская машина!', 'Полиция көлігі!')),
    'taxi': (1, ('A taxi!', 'Такси!', 'Такси!')),
    'backwards': (2, ('Parked backwards!', 'Стоит задом!', 'Кері тұр!')),
    'kind': (2, ('Different model!', 'Другая модель!', 'Басқа модель!')),
    'door': (3, ('Missing door!', 'Нет двери!', 'Есігі жоқ!')),
    'shade': (4, ('Slightly different colour!', 'Чуть другой цвет!', 'Түсі сәл басқа!')),
}
PROP_DIFFS = {
    'pine': (1, 'forest', ('Different tree!', 'Другое дерево!', 'Басқа ағаш!')),
    'tnt': (1, 'crates', ('A TNT box!', 'Ящик с динамитом!', 'Динамит жәшігі!')),
    'barrel': (1, 'crates', ('A barrel!', 'Бочка!', 'Бөшке!')),
    'leaf': (3, 'forest', ('Different leaves!', 'Другая листва!', 'Жапырағы басқа!')),
    'crate_rot': (3, 'crates', ('Turned crate!', 'Повёрнутый ящик!', 'Бұрылған жәшік!')),
    'small': (4, 'forest', ('A bit smaller!', 'Чуть меньше!', 'Сәл кішірек!')),
    'crate_small': (4, 'crates', ('A bit smaller!', 'Чуть меньше!', 'Сәл кішірек!')),
}
FLAG_PAIRS = [('JP', 'BD', 1), ('KR', 'JP', 1), ('TR', 'PK', 1), ('KZ', 'UA', 1), ('CA', 'GE', 1), ('BR', 'PT', 1),
              ('CN', 'VN', 2), ('US', 'MY', 2), ('IN', 'NG', 2), ('FR', 'NL', 2), ('DE', 'BE', 2), ('UA', 'SE', 2), ('SE', 'FI', 3), ('DK', 'CH', 3),
              ('PL', 'ID', 3), ('IT', 'MX', 3), ('AR', 'UY', 3), ('HU', 'BG', 4), ('IE', 'CI', 4), ('NO', 'IS', 4),
              ('RU', 'SI', 4), ('TR', 'TN', 4), ('LT', 'BO', 4), ('EG', 'SY', 5), ('RU', 'RS', 5), ('VE', 'EC', 5),
              ('NL', 'LU', 5), ('AT', 'LV', 5), ('CO', 'EC', 5), ('AU', 'NZ', 5)]
SHIRTS = [(60, 140, 240), (235, 70, 90), (40, 185, 140), (250, 175, 40), (150, 90, 230), (255, 120, 40), (40, 170, 210)]
CAR_COLORS = [(220, 40, 40), (40, 110, 220), (250, 200, 40), (40, 160, 90), (245, 120, 30), (150, 70, 200), (40, 180, 200)]


def _shift(col, amount, rng):
    """a colour that is close to col (amount ~ 25..40 = subtle)"""
    c = np.array(col, float)
    d = rng.normal(0, 1, 3)
    d = d / (np.linalg.norm(d) + 1e-9) * amount
    out = np.clip(c + d, 0, 255)
    if np.abs(out - c).sum() < amount * 0.8:
        out = np.clip(c - d, 0, 255)
    return tuple(int(x) for x in out)


def _flag_board(img, w=1.2, nx=24, ny=16, wave=0.05):
    """flag picture as a slightly waving coloured grid (faces +Z), left edge at x=0, top at y=0"""
    h = w * img.shape[0] / img.shape[1]
    V, F, C = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            u = i / nx
            V.append([w * u, -h * j / ny, wave * math.sin(u * math.pi * 1.6) * u])
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 1, a + nx + 2
            col = img[min(img.shape[0] - 1, int((j + 0.5) / ny * img.shape[0])), min(img.shape[1] - 1, int((i + 0.5) / nx * img.shape[1]))]
            F += [[a, c, d], [a, d, b]]
            C += [col, col]
    return Mesh(V, F, np.array(C, np.float32)), h


class _Proj:
    """tiny pinhole projection identical to the renderer's (for framing + HUD)"""
    def __init__(self, cam, W=1080, H=1920):
        self.r, self.u, self.f = cam.basis()
        self.c = cam.pos
        self.fy = (H / 2) / math.tan(math.radians(cam.fov) / 2)
        self.W, self.H = W, H

    def __call__(self, pts):
        d = np.asarray(pts, np.float64) - self.c
        z = np.maximum(d @ self.f, 1e-3)
        return np.stack([self.W / 2 + (d @ self.r) * self.fy / z, self.H / 2 - (d @ self.u) * self.fy / z], -1), z


def fit_camera(corners, pitch, yaw=0.0, fov=50.0, band=SAFE, margin_x=30.0):
    """Camera looking down at `pitch` that frames all `corners` inside the screen band (x in margin..1080-margin)."""
    corners = np.asarray(corners, np.float64)
    tgt = corners.mean(0)
    back = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)])
    d = float(np.linalg.norm(corners.max(0) - corners.min(0))) * 1.2 + 2.0
    for _ in range(12):
        cam = Camera(pos=tgt + back * d, target=tgt, fov=fov)
        pr = _Proj(cam)
        xy, z = pr(corners)
        x0, x1 = xy[:, 0].min(), xy[:, 0].max()
        y0, y1 = xy[:, 1].min(), xy[:, 1].max()
        sx = (x1 - x0) / (1080 - 2 * margin_x)
        sy = (y1 - y0) / (band[1] - band[0])
        s = max(sx, sy)
        d *= 1.0 + (s - 1.0) * 0.85
        # move the aim so the picture sits in the middle of the band
        dy = (y0 + y1) / 2 - (band[0] + band[1]) / 2
        dx = (x0 + x1) / 2 - 540
        tgt = tgt - pr.u * (dy * d / pr.fy) * 0.9 + pr.r * (dx * d / pr.fy) * 0.9
    cam = Camera(pos=tgt + back * d, target=tgt, fov=fov)
    return cam


# ---------------------------------------------------------------------- the game
class WhosFake(Game):
    ID = 'whos_fake'
    NAME = 'Spot the Fake 3D'
    NAME_RU = 'Найди лишнего 3D'
    DESC_RU = 'Головоломка на внимательность: 5 уровней, в каждой 3D-сцене один лишний — люди, флаги, машины, деревья. ' \
              'Таймер, красный кружок и разгадка. Зрители пишут в комментариях, сколько нашли.'
    ICON = '🔎'
    MUSIC = 'suspense'
    FORMATS = {
        'mixed': {'name_ru': 'Найди лишнего (микс)', 'name_en': 'Spot the fake (mixed)', 'config': {'kinds': 'mixed', 'rounds': 5}},
        'people': {'name_ru': 'Найди лишнего человека', 'name_en': 'Spot the fake person', 'config': {'kinds': 'people', 'rounds': 5}},
        'flags': {'name_ru': 'Найди чужой флаг', 'name_en': 'Spot the wrong flag', 'config': {'kinds': 'flags', 'rounds': 5}},
        'hard': {'name_ru': 'Только для гениев', 'name_en': 'Only for geniuses', 'config': {'kinds': 'mixed', 'rounds': 5, 'hard': True}},
    }
    DEFAULTS = {'duration': 42.0}

    # ------------------------------------------------------------------ plan
    def simulate(self):
        cfg = self.cfg
        seed = int(cfg.get('seed', 1))
        rng = np.random.default_rng(seed * 7919 + 17)
        n_rounds = int(cfg.get('rounds', 5))
        D = float(cfg.get('duration', 42.0))
        if D < 30:
            n_rounds = min(n_rounds, 3)
        levels = [3, 4, 4, 5, 5] if cfg.get('hard') else [1, 2, 3, 4, 5]
        if n_rounds != 5:
            levels = list(np.round(np.linspace(levels[0], levels[-1], n_rounds)).astype(int))
        kinds_cfg = cfg.get('kinds', 'mixed')
        if kinds_cfg == 'mixed':
            pool = ['people', 'flags', 'cars', 'props']
            order = []
            while len(order) < n_rounds:
                rng.shuffle(pool)
                for k in pool:
                    if not order or order[-1] != k:
                        order.append(k)
            kinds = order[:n_rounds]
            if 'people' not in kinds:
                kinds[-1] = 'people'
        else:
            kinds = [kinds_cfg] * n_rounds
        rounds = []
        t = HOOK
        used = set()
        for k, (kind, lvl) in enumerate(zip(kinds, levels)):
            r = self._plan_round(kind, int(lvl), rng, used)
            r['level'] = int(lvl)
            r['no'] = k + 1
            r['t0'] = t
            r['t_search'] = t + INTRO
            r['t_reveal'] = r['t_search'] + SEARCH[int(lvl)]
            r['t1'] = r['t_reveal'] + REVEAL
            t = r['t1']
            rounds.append(r)
        duration = t + END
        events, lines = self._sound_and_lines(rounds, duration, rng)
        return {'duration': duration, 'rounds': rounds, 'events': events, 'lines': lines, 'n': n_rounds,
                'players': [], 'intensity': [(0, 0.4), (duration - END, 0.9), (duration, 0.7)]}

    def _pick_diff(self, table, lvl, rng, used, extra_filter=None):
        names = [k for k, v in table.items() if v[0] == lvl and k not in used and (extra_filter is None or extra_filter(k))]
        if not names:
            names = [k for k, v in table.items() if abs(v[0] - lvl) <= 1 and (extra_filter is None or extra_filter(k))]
        name = str(rng.choice(names))
        used.add(name)
        return name

    def _plan_round(self, kind, lvl, rng, used):
        r = {'kind': kind}
        if kind == 'people':
            diff = self._pick_diff(PEOPLE_DIFFS, lvl, rng, used)
            cols, rows = {1: (3, 5), 2: (4, 5), 3: (4, 6), 4: (4, 6), 5: (5, 6)}[lvl]
            base_col = SHIRTS[int(rng.integers(0, len(SHIRTS)))]
            style = 'stick' if rng.random() < 0.75 or diff in ('closed', 'expr', 'item_add', 'wave') else 'bean'
            spec = {'style': style, 'color': base_col, 'hat': None, 'item': None, 'shoes': None, 'height': 1.8,
                    'expr': 'happy', 'pose': 'idle', 'yaw': 0.0}
            fake = dict(spec)
            text = None
            if diff == 'shirt_far':
                fake['color'] = SHIRTS[(SHIRTS.index(base_col) + 1 + int(rng.integers(0, len(SHIRTS) - 1))) % len(SHIRTS)]
            elif diff == 'hat_add':
                fake['hat'] = (str(rng.choice(['cap', 'party', 'tophat'])), (235, 60, 60))
            elif diff == 'item_add':
                fake['item'] = 'flag' if lvl <= 1 else str(rng.choice(['torch', 'hammer']))
            elif diff == 'face_away':
                fake['yaw'] = math.pi
            elif diff == 'wave':
                fake['pose'] = 'wave'
            elif diff == 'expr':
                e = str(rng.choice(list(EXPRS)))
                fake['expr'] = e
                text = EXPRS[e]
            elif diff == 'hat_color':
                hk = str(rng.choice(['cap', 'party']))
                hc = SHIRTS[int(rng.integers(0, len(SHIRTS)))]
                spec['hat'] = (hk, hc)
                fake['hat'] = (hk, _shift(hc, 120, rng))
            elif diff == 'shirt_near':
                fake['color'] = _shift(base_col, 48, rng)
            elif diff == 'turn':
                fake['yaw'] = 0.75 * (1 if rng.random() < 0.5 else -1)
            elif diff == 'tall':
                fake['height'] = 1.8 * 1.12
            elif diff == 'closed':
                fake['expr'] = 'happy_closed'
            r.update(spec=spec, fake=fake, diff=diff, text=text or PEOPLE_DIFFS[diff][1])
            r['grid'] = (cols, rows, 1.22, 1.15, 0.2)
            r['pitch'] = math.radians(float(rng.uniform(13, 19)))
            r['bg'] = str(rng.choice(['grass', 'sand', 'stage']))
            r['item_h'] = 2.0
        elif kind == 'flags':
            cands = [p for p in FLAG_PAIRS if p[2] == lvl and (p[0], p[1]) not in used] or \
                    [p for p in FLAG_PAIRS if abs(p[2] - lvl) <= 1]
            a, b, _ = cands[int(rng.integers(0, len(cands)))]
            used.add((a, b))
            if rng.random() < 0.5:
                a, b = b, a
            cols, rows = {1: (3, 4), 2: (3, 4), 3: (3, 5), 4: (4, 5), 5: (4, 5)}[lvl]
            r.update(base_flag=a, fake_flag=b, diff='flag')
            r['grid'] = (cols, rows, 1.55, 1.35, 0.25)
            r['pitch'] = math.radians(float(rng.uniform(20, 26)))
            r['bg'] = 'stone'
            r['item_h'] = 2.0
        elif kind == 'cars':
            diff = self._pick_diff(CAR_DIFFS, lvl, rng, used)
            cols, rows = {1: (2, 4), 2: (2, 5), 3: (2, 5), 4: (2, 6), 5: (2, 6)}[lvl]
            col = CAR_COLORS[int(rng.integers(0, len(CAR_COLORS)))]
            spec = {'kind': str(rng.choice(['sedan', 'sedan', 'suv', 'van'])), 'color': col, 'police': False, 'taxi': False,
                    'yaw': math.pi / 2, 'door': False}
            fake = dict(spec)
            if diff == 'car_color':
                fake['color'] = CAR_COLORS[(CAR_COLORS.index(col) + 1 + int(rng.integers(0, len(CAR_COLORS) - 1))) % len(CAR_COLORS)]
            elif diff == 'police':
                spec['kind'] = fake['kind'] = 'sedan'
                fake['police'] = True
            elif diff == 'taxi':
                fake['taxi'] = True
            elif diff == 'backwards':
                fake['yaw'] = -math.pi / 2
            elif diff == 'kind':
                fake['kind'] = {'sedan': 'sports', 'suv': 'van', 'van': 'suv'}[spec['kind']]
            elif diff == 'door':
                spec['kind'] = fake['kind'] = str(rng.choice(['sedan', 'suv']))
                fake['door'] = True
            elif diff == 'shade':
                fake['color'] = _shift(col, 55, rng)
            r.update(spec=spec, fake=fake, diff=diff, text=CAR_DIFFS[diff][1])
            r['grid'] = (cols, rows, 5.6, 2.9, 0.15)
            r['pitch'] = math.radians(float(rng.uniform(55, 62)))
            r['bg'] = 'asphalt'
            r['item_h'] = 1.6
        else:
            diff = self._pick_diff({k: (v[0],) for k, v in PROP_DIFFS.items()}, lvl, rng, used)
            sub = PROP_DIFFS[diff][1]
            if sub == 'forest':
                cols, rows = {1: (4, 5), 2: (4, 5), 3: (5, 5), 4: (5, 6), 5: (5, 6)}[lvl]
                r['grid'] = (cols, rows, 2.3, 2.3, 0.35)
                r['pitch'] = math.radians(float(rng.uniform(52, 58)))
                r['bg'] = 'grass'
                r['item_h'] = 3.2
                leaf = (70 + int(rng.integers(-10, 20)), 160 + int(rng.integers(-20, 20)), 70)
                r['spec'] = {'leaf': leaf, 'h': 3.2}
                fake = dict(r['spec'])
                if diff == 'leaf':
                    fake['leaf'] = _shift(leaf, 70, rng)
                elif diff == 'small':
                    fake['h'] = 3.2 * 0.8
                r['fake'] = fake
            else:
                cols, rows = {1: (4, 5), 2: (4, 5), 3: (5, 5), 4: (5, 6), 5: (5, 6)}[lvl]
                r['grid'] = (cols, rows, 1.7, 1.7, 0.2)
                r['pitch'] = math.radians(float(rng.uniform(50, 56)))
                r['bg'] = 'wood'
                r['item_h'] = 1.0
                r['spec'] = {'s': 1.0, 'rot': 0.0}
                fake = dict(r['spec'])
                if diff == 'crate_rot':
                    fake['rot'] = 0.6
                elif diff == 'crate_small':
                    fake['s'] = 0.84
                r['fake'] = fake
            r.update(diff=diff, sub=sub, text=PROP_DIFFS[diff][2])
        cols, rows, sx, sz, jit = r['grid']
        pos = []
        for j in range(rows):
            for i in range(cols):
                x = (i - (cols - 1) / 2) * sx + (sx * 0.5 if (j % 2 and kind == 'people') else 0.0)
                z = -j * sz
                x += float(rng.uniform(-jit, jit)) * (0.5 if kind != 'cars' else 0.0)
                z += float(rng.uniform(-jit, jit)) * 0.5
                y = j * (0.55 if kind == 'flags' else 0.62) if kind in ('flags', 'people') else 0.0   # bleacher steps
                pos.append((x, y, z))
        n = len(pos)
        # the fake is never on the outer border (too easy / may touch the HUD) unless the grid is tiny
        inner = [k for k in range(n) if (cols < 3 or 0 < k % cols < cols - 1) and 0 < k // cols < rows - 1] or list(range(n))
        r['fake_i'] = int(inner[int(rng.integers(0, len(inner)))])
        r['pos'] = pos
        r['phase'] = [float(x) for x in rng.uniform(0, 6.28, n)]
        r['sky'] = 'night' if r['bg'] == 'stage' else str(rng.choice(['day', 'day', 'sunset'] + (['overcast'] if kind != 'cars' else [])))
        r['cam_drift'] = float(rng.uniform(-1, 1))
        return r

    def _sound_and_lines(self, rounds, duration, rng):
        ev, lines = [], []
        tr = self.tr
        ev.append(sfx(0.15, 'whoosh', gain_db=-6))
        lines.append((0.2, tr('Find the fake! %d levels.' % len(rounds), 'Найди лишнего! %d уровней.' % len(rounds),
                              'Артығын тап! %d деңгей.' % len(rounds)), 3))
        for k, r in enumerate(rounds):
            lvl = r['level']
            ev.append(sfx(r['t0'], 'swoosh', gain_db=-6))
            ev.append(sfx(r['t0'] + 0.1, 'ding', gain_db=-8, pitch=0.9 + 0.05 * lvl))
            no, adj = r['no'], LEVEL_ADJ[lvl]
            if no == 1 and lvl >= 3:
                line = tr("Level 1. Let's start hard!", 'Уровень 1. Начнём сразу со сложного!', '1-деңгей. Бірден қиыннан бастаймыз!')
            elif no == len(rounds) and len(rounds) > 1:
                line = tr('Final level! ' + adj[0], 'Финал! ' + adj[1], 'Соңғы деңгей! ' + adj[2])
            else:
                line = tr('Level %d. %s' % (no, adj[0]), 'Уровень %d. %s' % (no, adj[1]), '%d-деңгей. %s' % (no, adj[2]))
            lines.append((r['t0'] + 0.05, line, 3))
            sd = r['t_reveal'] - r['t_search']
            ev.append(sfx(r['t_search'], 'clock_ticking', gain_db=-10, duration=round(sd, 2)))
            for s in range(3):
                ev.append(sfx(r['t_reveal'] - 3 + s, 'countdown_beep', gain_db=-9, pitch=1.0 + 0.08 * s))
            if lvl >= 4:
                ev.append(sfx(r['t_reveal'] - 2.2, 'drumroll', gain_db=-12, duration=2.1))
            lines.append((r['t_search'] + 0.3, tr(*SEARCH_LINES[k % len(SEARCH_LINES)]), 1))
            ev.append(sfx(r['t_reveal'], 'buzzer', gain_db=-10))
            ev.append(sfx(r['t_reveal'] + 0.45, 'pop', gain_db=-5))
            ev.append(sfx(r['t_reveal'] + 0.5, 'ding', gain_db=-6, pitch=1.2))
            if lvl >= 4:
                ev.append(sfx(r['t_reveal'] + 0.6, 'crowd_aah', gain_db=-12))
            if r['kind'] == 'flags':
                from nbs3d import assets
                fa = assets.country_name(r['fake_flag'], self.lang())
                ba = assets.country_name(r['base_flag'], self.lang())
                text = tr("That's %s, not %s!" % (fa, ba), 'Это %s, а не %s!' % (fa, ba), 'Бұл — %s, %s емес!' % (fa, ba))
            else:
                text = tr(*r['text'])
            r['answer'] = text
            lines.append((r['t_reveal'] + 0.4, text, 3))
        te = duration - END
        ev.append(sfx(te + 0.1, 'fanfare', gain_db=-8))
        lines.append((te + 0.2, tr('How many did you find? Comment!', 'Сколько нашёл? Пиши в комментариях!',
                                   'Қаншасын таптың? Пікірге жаз!'), 3))
        return ev, lines

    def music_intensity(self):
        return self.sim.get('intensity') if self.sim else None

    def caption_highlights(self):
        from nbs3d import assets
        out = []
        for r in (self.sim or {}).get('rounds', []):
            if r['kind'] == 'flags':
                for c in (r['fake_flag'], r['base_flag']):
                    out += assets.country_name(c, self.lang()).split()
        return out

    def title_text(self):
        n = self.sim['n'] if self.sim else 5
        if self.cfg.get('kinds') == 'flags':
            return (self.tr('FIND THE WRONG FLAG!', 'НАЙДИ ЧУЖОЙ ФЛАГ!', 'БӨТЕН ТУДЫ ТАП!'),
                    self.tr('%d levels · only 1%% find all' % n, '%d уровней · все находит только 1%%' % n,
                            '%d деңгей · бәрін тек 1%% табады' % n))
        return (self.tr('FIND THE FAKE!', 'НАЙДИ ЛИШНЕГО!', 'АРТЫҒЫН ТАП!'),
                self.tr('%d levels · only 1%% find all' % n, '%d уровней · все находит только 1%%' % n,
                        '%d деңгей · бәрін тек 1%% табады' % n))

    def cta_text(self):
        return self.tr('How many did you find? Write in the comments!', 'Сколько нашёл? Пиши в комментариях!',
                       'Қаншасын таптың? Пікірге жаз!')

    # ------------------------------------------------------------------ setup (every render worker)
    def setup(self):
        from nbs3d import assets
        self.R = []
        for r in self.sim['rounds']:
            d = {'r': r}
            kind = r['kind']
            if kind == 'people':
                lod = 0 if r['level'] >= 3 else 1
                cols, rows, sx, sz, _ = r['grid']
                stc = {'grass': (200, 196, 186), 'sand': (230, 214, 180), 'stage': (120, 80, 60)}.get(r['bg'], (190, 190, 196))
                steps = [box_bottom(cols * sx + 1.6, 0.62 * j + 0.02, sz, stc if j % 2 else tuple(int(c * 0.9) for c in stc))
                         .moved(0.3, 0, -j * sz) for j in range(rows)]
                d['steps'] = Obj(merge(steps), outline=True, shadow=False)

                def mk(s):
                    return Character(s['style'], color=s['color'], lod=lod, hat=s['hat'], item=s['item'], height=s['height'],
                                     shoes=s['shoes'])
                d['base'], d['fakech'] = mk(r['spec']), mk(r['fake'])
            elif kind == 'flags':
                for key, code in (('base', r['base_flag']), ('fakem', r['fake_flag'])):
                    m, h = _flag_board(assets.flag_rect(code))
                    d[key] = m
                    d['fh'] = h
                d['pole'] = cylinder(0.035, 2.0, 6, (225, 225, 230), base_y=0.0)
                cols, rows, sx, sz, _ = r['grid']
                steps = []
                for j in range(rows):
                    steps.append(box_bottom(cols * sx + 1.2, 0.55 * j + 0.02, sz, (150, 152, 160) if j % 2 else (170, 172, 180))
                                 .moved(0, 0, -j * sz))
                d['steps'] = Obj(merge(steps), outline=True, shadow=False)
            elif kind == 'cars':
                def mkc(s):
                    c = Car(kind=s['kind'], color=s['color'], police=s['police'], taxi=s['taxi'], detail=1)
                    if s['door']:
                        c.detach('door_r')
                    return c
                d['base'], d['fakec'] = mkc(r['spec']), mkc(r['fake'])
                cols, rows, sx, sz, _ = r['grid']
                lines_m = []
                for j in range(rows + 1):
                    for i in range(cols):
                        x = (i - (cols - 1) / 2) * sx
                        lines_m.append(box(sx * 0.82, 0.02, 0.12, (240, 240, 240)).moved(x, 0.01, -j * sz + sz / 2))
                d['lines'] = Obj(merge(lines_m).decal(-0.05), outline=False, shadow=False)
            else:
                if r['sub'] == 'forest':
                    s, f = r['spec'], r['fake']
                    d['base'] = props3d.tree_round(s['h'], s['leaf'], seed=3)
                    if r['diff'] == 'pine':
                        d['fakem'] = props3d.tree_pine(s['h'] * 1.05, (50, 130, 75), seed=4)
                    else:
                        d['fakem'] = props3d.tree_round(f['h'], f['leaf'], seed=3)
                else:
                    d['base'] = props3d.crate(1.0)
                    if r['diff'] == 'tnt':
                        d['fakem'] = props3d.tnt(1.0)
                    elif r['diff'] == 'barrel':
                        d['fakem'] = props3d.barrel(1.0)
                    else:
                        d['fakem'] = props3d.crate(r['fake']['s'])
            # framing: bounding box of the whole arrangement (+ item height)
            P = np.array(r['pos'], np.float64)
            hh = r['item_h'] + (d.get('fh', 0) if kind == 'flags' else 0)
            ext = {'people': 0.5, 'flags': 0.7, 'cars': 2.4, 'props': 1.0}[kind]
            lo = P.min(0) - np.array([ext, 0, ext])
            hi = P.max(0) + np.array([ext, hh, ext])
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            d['cam'] = fit_camera(corners, r['pitch'], 0.0, 48.0)
            # the fake's own box (centre + half extents) -> red circle + zoom target
            pf = P[r['fake_i']]
            if kind == 'people':
                c, e = pf + np.array([0, 1.0, 0]), np.array([0.45, 1.0, 0.45])
            elif kind == 'flags':
                c, e = pf + np.array([0.05, 2.0 - d['fh'] / 2, 0]), np.array([0.62, d['fh'] / 2 + 0.05, 0.1])
            elif kind == 'cars':
                car = d['fakec']
                c, e = pf + np.array([0, car.Hh / 2, 0]), np.array([car.L / 2, car.Hh / 2, car.W / 2])
            elif r['sub'] == 'forest':
                c, e = pf + np.array([0, 1.6, 0]), np.array([1.0, 1.6, 1.0])
            else:
                c, e = pf + np.array([0, 0.5, 0]), np.array([0.55, 0.5, 0.55])
            d['fake_c'], d['fake_e'] = c, e
            back = normalize(d['cam'].pos - d['cam'].target)
            # zoom so the fake fills ~40% of the frame height / ~45% of the (narrow) width - never closer
            th, tw = math.tan(math.radians(24.0)), math.tan(math.radians(24.0)) * 1080 / 1920
            wfrac = 0.6 if kind == 'cars' else 0.45
            dz = max(4.5, e[1] / (0.4 * th), max(e[0], e[2]) / (wfrac * tw))
            dz = min(dz, 0.85 * float(np.linalg.norm(d['cam'].pos - d['cam'].target)))
            d['cam_z'] = Camera(pos=c + back * dz + np.array([0, 0.15, 0]), target=c, fov=48.0)
            self.R.append(d)
        self._phase = ('hook', 0, 0.0)

    # ------------------------------------------------------------------ frames
    def _where(self, t):
        rs = self.sim['rounds']
        if t < HOOK:
            return 'hook', 0, t
        for k, r in enumerate(rs):
            if t < r['t_search']:
                return 'intro', k, t - r['t0']
            if t < r['t_reveal']:
                return 'search', k, t - r['t_search']
            if t < r['t1']:
                return 'reveal', k, t - r['t_reveal']
        return 'end', len(rs) - 1, t - rs[-1]['t1']

    def _camera(self, ph, k, lt, t):
        d = self.R[k]
        cam = d['cam']
        r = d['r']
        if ph == 'hook':
            a = ease_in_out(min(1.0, lt / HOOK))
            back = normalize(cam.pos - cam.target)
            dist = float(np.linalg.norm(cam.pos - cam.target))
            pos = cam.target + rot_y(0.5 * (1 - a)) @ (back * dist * (1.35 - 0.35 * a))
            return Camera(pos=pos, target=cam.target, fov=48.0)
        if ph in ('intro', 'search'):
            s = (lt if ph == 'search' else 0.0) / SEARCH[r['level']]
            back = cam.pos - cam.target
            pos = cam.target + back * (1.0 - 0.035 * s) + np.array([0.25 * r['cam_drift'] * s, 0, 0])
            return Camera(pos=pos, target=cam.target + np.array([0.25 * r['cam_drift'] * s, 0, 0]), fov=48.0)
        if ph == 'reveal':
            a = ease_in_out(min(1.0, max(0.0, (lt - 0.35) / 0.55)))
            z = d['cam_z']
            return Camera(pos=cam.pos * (1 - a) + z.pos * a, target=cam.target * (1 - a) + z.target * a, fov=48.0)
        # end: keep the last close-up, slow orbit
        z = d['cam_z']
        off = z.pos - z.target
        return Camera(pos=z.target + rot_y(0.12 * lt) @ off, target=z.target, fov=48.0)

    def frame(self, t):
        ph, k, lt = self._where(t)
        self._phase = (ph, k, lt)
        d = self.R[k]
        r = d['r']
        bg = r['bg']
        if bg == 'stage':
            ground = Ground(kind='wood', tile=3)
            light = Light(ambient=0.55, strength=0.75)
        elif bg == 'stone':
            ground = Ground(kind='tiles', tile=2.5)
            light = None
        else:
            ground = Ground(kind=bg, tile=4)
            light = None
        sc = Scene(sky=r['sky'], ground=ground, light=light, fog=Fog(45, 190), outline_px=2.0)
        reveal = ph in ('reveal', 'end') and (ph == 'end' or lt >= 0.3)
        dim = (0.6, 0.6, 0.66) if reveal else None
        fi = r['fake_i']
        kind = r['kind']
        tt = t
        for i, p in enumerate(r['pos']):
            p = np.array(p, np.float64)
            is_f = i == fi
            ph_i = r['phase'][i]
            tint = None if is_f else dim
            if kind == 'people':
                s = r['fake'] if is_f else r['spec']
                ch = d['fakech'] if is_f else d['base']
                pose = anim('wave', tt + ph_i) if s['pose'] == 'wave' else anim('idle', tt * 0.8 + ph_i)
                sc.add(ch.obj(pos=p, yaw=s['yaw'], pose=pose, expression=s['expr'], tint=tint))
            elif kind == 'flags':
                m = d['fakem'] if is_f else d['base']
                wob = rot_y(0.06 * math.sin(tt * 1.7 + ph_i))
                top = p + np.array([-0.55, 2.0, 0.0])
                sc.add(Obj(d['pole'], pos=p + np.array([-0.55, 0, 0]), outline=True, shadow=False, tint=tint))
                sc.add(Obj(m, pos=top, rot=wob, outline=True, shadow=False, double=True, tint=tint))
            elif kind == 'cars':
                s = r['fake'] if is_f else r['spec']
                car = d['fakec'] if is_f else d['base']
                for o in car.objs(pos=p, R=rot_y(s['yaw']), t=tt):
                    if tint is not None:
                        o.tint = tint
                    sc.add(o)
            else:
                m = d['fakem'] if is_f else d['base']
                rot = r['fake']['rot'] if (is_f and r.get('sub') == 'crates') else 0.0
                sway = 0.025 * math.sin(tt * 1.3 + ph_i) if r.get('sub') == 'forest' else 0.0
                sc.add(Obj(m, pos=p, rot=rot_y(rot) @ rot_x(sway), outline=True, tint=tint))
        if kind in ('flags', 'people'):
            sc.add(d['steps'])
        if kind == 'cars':
            sc.add(d['lines'])
        if bg == 'stage':
            P = np.array(r['pos'])
            for sxx in (-1, 1):
                sc.add_sprite(Sprite((P[:, 0].mean() + sxx * 4.5, 6.0, P[:, 2].min() - 2.0), radius=2.2, color=(255, 240, 200),
                                     alpha=0.35, kind='glow'))
        if reveal and kind in ('people', 'props'):     # red ring on the floor around the fake (flags/cars: circle only)
            ring = torus(0.85, 0.07, 20, 6, (255, 40, 50)).emissive()
            sc.add(Obj(ring, pos=np.array(r['pos'][fi]) + np.array([0, 0.06, 0]), outline=False, shadow=False))
        cam = self._camera(ph, k, lt, t)
        self._cam = cam
        return sc, cam

    # ------------------------------------------------------------------ HUD
    def hud(self, img, t):
        from nbs3d import hud
        from PIL import ImageDraw
        ph, k, lt = self._phase
        if ph == 'hook':
            return
        u = img.width / 1080.0
        d = self.R[k]
        r = d['r']
        lvl = r['level']
        n = self.sim['n']
        col = LEVEL_COLORS[lvl]
        label = '%s %d/%d · %s' % (self.tr('LEVEL', 'УРОВЕНЬ', 'ДЕҢГЕЙ'), r['no'], n, self.tr(*LEVEL_NAMES[lvl]))
        if ph == 'intro':
            hud.banner(img, self.tr('LEVEL %d' % r['no'], 'УРОВЕНЬ %d' % r['no'], '%d-ДЕҢГЕЙ' % r['no']), y=860,
                       k=min(1.0, lt / 0.25), size=130, color=col, sub=self.tr(*LEVEL_NAMES[lvl]))
            return
        if ph == 'end':
            self._end_card(img, lt)
            return
        # level pill
        w = hud.text_size(label, 48 * u)[0] / u + 80
        hud.panel(img, ((540 - w / 2) * u, 160 * u, (540 + w / 2) * u, 238 * u), (12, 12, 22, 210), 34, border=col, border_w=4)
        hud.text(img, (540 * u, 199 * u), label, 48, col, anchor='mm', stroke=4, shadow=False)
        if ph == 'search':
            sd = SEARCH[lvl]
            rem = max(0.0, 1.0 - lt / sd)
            bc = (90, 220, 120) if rem > 0.5 else ((255, 200, 61) if rem > 0.25 else (255, 70, 70))
            hud.progress(img, (150, 262), 780, rem, color=bc, h=34)
            left = sd - lt
            if left < 3.0:
                kk = (3.0 - left) % 1.0
                hud.text(img, (980 * u, 279 * u), str(int(math.ceil(left))), 70, (255, 80, 80), anchor='mm', stroke=8,
                         scale=1.25 - 0.25 * min(1.0, kk * 4))
        else:   # reveal: red circle drawn around the fake
            a = min(1.0, max(0.0, (lt - 0.3) / 0.25))
            if a > 0:
                pr = _Proj(self._cam, img.width, img.height)
                c, e = d['fake_c'], d['fake_e']
                corners = np.array([c + e * np.array([sx, sy, sz]) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
                xy, z = pr(corners)
                cx, cy = xy[:, 0].mean(), xy[:, 1].mean()
                rx = (xy[:, 0].max() - xy[:, 0].min()) / 2 * 1.12 + 18 * u
                ry = (xy[:, 1].max() - xy[:, 1].min()) / 2 * 1.12 + 18 * u
                rad = max(60 * u, max(rx, ry))
                k = 1.0 + 0.6 * (1 - a)
                rx, ry = max(rx, rad * 0.75) * k, max(ry, rad * 0.75) * k
                dr = ImageDraw.Draw(img)
                for wdt, cc in ((int(16 * u), (20, 18, 24)), (int(9 * u), (255, 45, 55))):
                    dr.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=cc, width=max(2, wdt))
                hud.text(img, (540 * u, 300 * u), self.tr('FOUND IT?', 'НАШЁЛ?', 'ТАПТЫҢ БА?'), 64, (255, 255, 255), anchor='mm',
                         stroke=8, scale=0.6 + 0.4 * a)

    def _end_card(self, img, lt):
        from nbs3d import hud
        u = img.width / 1080.0
        n = self.sim['n']
        k = min(1.0, lt / 0.4)
        hud.panel(img, (90 * u, 560 * u, 990 * u, 980 * u), (12, 12, 22, 215), 40, border=(255, 200, 61))
        hud.text(img, (540 * u, 650 * u), self.tr('HOW MANY', 'СКОЛЬКО', 'ҚАНШАСЫН'), 84, (255, 200, 61), anchor='mm',
                 stroke=8, scale=0.7 + 0.3 * k)
        hud.text(img, (540 * u, 745 * u), self.tr('DID YOU FIND?', 'ТЫ НАШЁЛ?', 'ТАПТЫҢ?'), 84, (255, 255, 255), anchor='mm',
                 stroke=8, scale=0.7 + 0.3 * k)
        chips = ['%d/%d' % (i, n) for i in range(n + 1)]
        cw = 130
        x0 = 540 - (len(chips) * cw + (len(chips) - 1) * 12) / 2
        for i, c in enumerate(chips):
            x = x0 + i * (cw + 12)
            colr = (255, 200, 61) if i == n else ((90, 220, 120) if i >= n - 1 else (60, 62, 80))
            hud.panel(img, (x * u, 850 * u, (x + cw) * u, 930 * u), colr + (235,), 22)
            hud.text(img, ((x + cw / 2) * u, 890 * u), c, 42, (255, 255, 255) if i < n - 1 else (20, 18, 24), anchor='mm',
                     stroke=3 if i < n - 1 else 0, shadow=False)
