"""Base class every mini-game derives from.

Life cycle (driven by nbs3d.video):
    g = GameClass(config)
    sim = g.simulate()          # once, deterministic from config['seed']; returns a picklable dict
    --- in every render worker ---
    g = GameClass(config); g.sim = sim; g.setup()
    scene, cam = g.frame(t)     # for every video frame
    g.hud(pil_image, t)         # 2D overlay (leaderboard, counters...) drawn on the rendered frame

sim must contain:
    'duration' : float seconds
    'events'   : list of dicts {'t', 'name' (audio.SFX_NAMES), 'gain_db', 'pan', 'pitch', 'params'} for sound effects
    'lines'    : list of (t, text, priority 0..3) commentator lines in the requested language (cfg['lang'])
and anything else the game needs to draw frames (numpy arrays of recorded positions etc.).
"""
import math
import numpy as np

from .math3d import Rng


class Game:
    ID = 'base'
    NAME = 'Base game'
    NAME_RU = 'Базовая игра'
    DESC_RU = ''
    ICON = '🎮'
    MUSIC = 'race'
    # format presets shown in the app: id -> {'name_ru','name_en','config':{...}}
    FORMATS = {}
    DEFAULTS = {'duration': 45.0, 'seed': 1, 'lang': 'en', 'participants': None, 'title': None, 'cta': None,
                'participant_mode': 'countries', 'count': 12}

    def __init__(self, config=None):
        config = dict(config or {})
        cfg = dict(Game.DEFAULTS)
        cfg.update(self.DEFAULTS)
        fmt = config.get('format') or (next(iter(self.FORMATS)) if self.FORMATS else None)
        if fmt in self.FORMATS:
            cfg.update(self.FORMATS[fmt].get('config', {}))
        cfg['format'] = fmt
        cfg.update({k: v for k, v in config.items() if v is not None})
        self.cfg = cfg
        self.rng = Rng(cfg.get('seed', 1))
        self.sim = None

    # ------------------------------------------------------------------ to implement
    def simulate(self):
        raise NotImplementedError

    def setup(self):
        pass

    def frame(self, t):
        raise NotImplementedError

    def hud(self, img, t):
        pass

    # ------------------------------------------------------------------ optional
    def title_text(self):
        """(top line, bottom line) of the hook shown during the first ~2 s, or None."""
        return self.cfg.get('title') and (self.cfg['title'], None)

    def cta_text(self):
        return self.cfg.get('cta')

    def music(self):
        return self.cfg.get('music') or self.MUSIC

    def music_intensity(self):
        """optional list of (t, 0..1) for the music arrangement"""
        return None

    def caption_highlights(self):
        """words shown in gold in the commentator captions (default: the participants' names)"""
        try:
            pl = (self.sim or {}).get('players') or []
            return [w for p in pl for w in str(p.get('name', '')).split()]
        except Exception:
            return None

    # ------------------------------------------------------------------ helpers
    def lang(self):
        return self.cfg.get('lang', 'en')

    def tr(self, en, ru=None, kk=None):
        l = self.lang()
        if l == 'ru' and ru:
            return ru
        if l == 'kk' and kk:
            return kk
        return en

    def participants(self, n=None):
        """Resolve participants: list of dicts {'name', 'flag' (code or None), 'color'}.
        cfg['participants'] can be a list of names, of country codes, or of dicts."""
        try:
            from . import assets
        except Exception:          # assets module not available (dev) -> simple fallback
            assets = _FallbackAssets()
        n = n or int(self.cfg.get('count', 12))
        p = self.cfg.get('participants')
        mode = self.cfg.get('participant_mode', 'countries')
        out = []
        if p:
            cols = assets.team_colors(len(p), seed=self.cfg.get('seed', 1))
            for i, it in enumerate(p):
                if isinstance(it, dict):
                    d = dict(it)
                    d.setdefault('color', cols[i])
                    d.setdefault('flag', None)
                    out.append(d)
                elif isinstance(it, str) and len(it) == 2 and it.upper() == it and _is_country(it):
                    c = assets.country(it)
                    out.append({'name': assets.country_name(it, self.lang()), 'flag': it, 'color': tuple(c.get('color', cols[i]))})
                else:
                    out.append({'name': str(it), 'flag': None, 'color': cols[i]})
            return out[:n] if n else out
        if mode == 'names':
            names = assets.random_names(n, self.lang(), seed=self.cfg.get('seed', 1))
            cols = assets.team_colors(n, seed=self.cfg.get('seed', 1))
            return [{'name': nm, 'flag': None, 'color': cols[i]} for i, nm in enumerate(names)]
        if mode == 'colors':        # names and RGB always match (COLOR_RGB is aligned with COLOR_NAMES)
            cn = COLOR_NAMES.get(self.lang(), COLOR_NAMES['en'])
            return [{'name': cn[i % len(cn)], 'flag': None, 'color': COLOR_RGB[i % len(COLOR_RGB)]} for i in range(n)]
        codes = assets.popular(n, region=self.cfg.get('region'), seed=self.cfg.get('seed', 1))
        return [{'name': assets.country_name(c, self.lang()), 'flag': c, 'color': tuple(assets.country(c).get('color', (200, 200, 200)))} for c in codes]


def _is_country(code):
    try:
        from . import assets
        return bool(assets.country(code))
    except Exception:
        return False


class _FallbackAssets:
    PAL = [(230, 57, 70), (29, 120, 230), (255, 200, 40), (60, 190, 100), (155, 80, 220), (255, 130, 40), (240, 90, 170),
           (40, 200, 220), (150, 210, 50), (245, 245, 245), (50, 50, 60), (150, 100, 60), (230, 180, 60), (30, 50, 120),
           (20, 150, 140), (180, 180, 190)]
    CODES = ['US', 'BR', 'IN', 'KZ', 'TR', 'DE', 'FR', 'GB', 'JP', 'KR', 'MX', 'ES', 'IT', 'ID', 'CA', 'AU', 'AR', 'EG', 'UA', 'PL']

    def team_colors(self, n, seed=0):
        return [self.PAL[i % len(self.PAL)] for i in range(n)]

    def random_names(self, n, lang='en', seed=0):
        base = ['Alex', 'Mia', 'Leo', 'Zara', 'Max', 'Nina', 'Omar', 'Lily', 'Sam', 'Eva', 'Tom', 'Aya', 'Ben', 'Ivy', 'Dan', 'Kim']
        return [base[i % len(base)] + ('' if i < len(base) else str(i)) for i in range(n)]

    def popular(self, n, region=None, seed=None):
        return self.CODES[:n]

    def country(self, code):
        return {'code': code, 'color': self.PAL[hash(code) % len(self.PAL)]}

    def country_name(self, code, lang='en'):
        return code


COLOR_RGB = [(230, 57, 70), (29, 120, 230), (46, 190, 100), (255, 210, 30), (150, 80, 220), (255, 128, 30), (240, 110, 180),
             (60, 210, 235), (160, 225, 40), (245, 245, 245), (45, 45, 52), (140, 90, 50), (225, 180, 40), (25, 45, 130),
             (20, 160, 140), (185, 190, 200)]
COLOR_NAMES = {
    'en': ['Red', 'Blue', 'Green', 'Yellow', 'Purple', 'Orange', 'Pink', 'Cyan', 'Lime', 'White', 'Black', 'Brown', 'Gold', 'Navy', 'Teal', 'Silver'],
    'ru': ['Красный', 'Синий', 'Зелёный', 'Жёлтый', 'Фиолетовый', 'Оранжевый', 'Розовый', 'Голубой', 'Лаймовый', 'Белый', 'Чёрный', 'Коричневый', 'Золотой', 'Тёмно-синий', 'Бирюзовый', 'Серебряный'],
    'kk': ['Қызыл', 'Көк', 'Жасыл', 'Сары', 'Күлгін', 'Қызғылт сары', 'Қызғылт', 'Көгілдір', 'Ашық жасыл', 'Ақ', 'Қара', 'Қоңыр', 'Алтын', 'Қою көк', 'Көкшіл жасыл', 'Күміс'],
}


def sfx(t, name, gain_db=0.0, pan=0.0, pitch=1.0, **params):
    """Convenience constructor for a sound event dict."""
    return {'t': float(t), 'name': name, 'gain_db': float(gain_db), 'pan': float(pan), 'pitch': float(pitch), 'params': params}


class Recorder:
    """Helper to record per-frame state during simulate(): rec.add('pos', array) each frame -> rec.arrays()"""
    def __init__(self):
        self.d = {}

    def add(self, key, value):
        self.d.setdefault(key, []).append(np.asarray(value))

    def arrays(self):
        return {k: np.stack(v) for k, v in self.d.items()}


def frame_index(t, fps=30, n=None):
    i = int(t * fps + 1e-6)
    if n is not None:
        i = max(0, min(n - 1, i))
    return i


def interp_frames(arr, t, fps=30):
    """Linear interpolation into a recorded per-frame array at time t (smooth slow-motion)."""
    x = t * fps
    i = int(math.floor(x))
    n = len(arr)
    if i >= n - 1:
        return arr[-1]
    if i < 0:
        return arr[0]
    k = x - i
    return arr[i] * (1 - k) + arr[i + 1] * k


def follow_camera(cam_state, target, offset, look_ahead=None, k=3.0, dt=1 / 30):
    """Smooth follow cam helper. cam_state: dict kept by the caller (or recorded in simulate)."""
    from .math3d import damp
    target = np.asarray(target, float)
    want = target + np.asarray(offset, float)
    look = target if look_ahead is None else target + np.asarray(look_ahead, float)
    if 'pos' not in cam_state:
        cam_state['pos'] = want.copy()
        cam_state['look'] = look.copy()
    cam_state['pos'] = damp(cam_state['pos'], want, k, dt)
    cam_state['look'] = damp(cam_state['look'], look, k * 1.5, dt)
    return cam_state['pos'].copy(), cam_state['look'].copy()
