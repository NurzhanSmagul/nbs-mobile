# -*- coding: utf-8 -*-
"""Совместимость с новыми моделями Claude (Sonnet 5.5 и новее).

У Claude Sonnet 5.5 «размышления» (adaptive thinking) включены по умолчанию и съедают max_tokens:
на длинной задаче (код ролика) весь лимит уходит на размышления, и ответ приходит пустым.
Выключить их параметром thinking={"type": "disabled"} у этой модели нельзя (ошибка 400) —
нужно thinking={"type": "between_tools"}.

install(anthropic) один раз оборачивает client.messages.create / .stream у всех клиентов программы:
  * для моделей *-5-5 без thinking или с "disabled" ставит "between_tools";
  * если API отвечает, что модель хочет "between_tools", — переспрашивает с ним;
  * если модель не принимает ни "disabled", ни "between_tools", — убирает thinking и просит низкие усилия
    (effort=low), чтобы размышления не съедали ответ.
"""

MODEL = {"name": ""}  # выбранная в настройках модель: подменяет модель по умолчанию во всех запросах
DEFAULT_MODEL = "claude-sonnet-5-5"
MODELS = {"Claude Sonnet 5.5 — быстрее и дешевле (рекомендуется)": "claude-sonnet-5-5",
          "Claude Opus 5.5 — умнее, примерно в 2–3 раза дороже": "claude-opus-5-5"}
PRICES = {"claude-sonnet-5-5": (2e-6, 10e-6), "claude-opus-5-5": (4e-6, 20e-6)}


def set_model(name):
    MODEL["name"] = name if name in PRICES else ""


def prices():
    return PRICES.get(MODEL["name"] or DEFAULT_MODEL, PRICES[DEFAULT_MODEL])


_BETWEEN = set()      # модели, которым нужен between_tools (узнаём из ошибок API)
_NO_THINK = set()     # модели, которые не принимают ни disabled, ни between_tools


def _model(kw):
    return str(kw.get("model", "") or "")


def _adjust(kw):
    kw = dict(kw)
    if MODEL["name"] and _model(kw) == DEFAULT_MODEL:
        kw["model"] = MODEL["name"]
    m = _model(kw)
    if "opus-5-5" in m:
        # у Opus 5.5 размышления включены всегда: убираем thinking и даём ответу место
        kw.pop("thinking", None)
        mt = int(kw.get("max_tokens") or 0)
        if mt < 16000:
            kw["max_tokens"] = 16000
            _low_effort(kw)
        return kw
    th = kw.get("thinking")
    t = th.get("type") if isinstance(th, dict) else None
    if th is None or t == "disabled":
        if m in _NO_THINK:
            kw.pop("thinking", None)
            _low_effort(kw)
        elif m in _BETWEEN or "sonnet-5-5" in m:
            kw["thinking"] = {"type": "between_tools"}
    return kw


def _low_effort(kw):
    eb = dict(kw.get("extra_body") or {})
    oc = dict(eb.get("output_config") or {})
    oc.setdefault("effort", "low")
    eb["output_config"] = oc
    kw["extra_body"] = eb


def _fix_after_error(kw, err):
    """-> новые параметры для повтора или None (ошибка не про thinking)."""
    s = str(err)
    low = s.lower()
    m = _model(kw)
    th = kw.get("thinking")
    t = th.get("type") if isinstance(th, dict) else None
    if "between_tools" in low and t != "between_tools":
        _BETWEEN.add(m)
        k2 = dict(kw)
        k2["thinking"] = {"type": "between_tools"}
        return k2
    if "thinking" in low and t in ("disabled", "between_tools"):
        _BETWEEN.discard(m)
        _NO_THINK.add(m)
        k2 = dict(kw)
        k2.pop("thinking", None)
        _low_effort(k2)
        return k2
    if ("output_config" in low or "effort" in low) and "extra_body" in kw:
        k2 = dict(kw)
        eb = dict(k2.get("extra_body") or {})
        eb.pop("output_config", None)
        if eb:
            k2["extra_body"] = eb
        else:
            k2.pop("extra_body", None)
        return k2
    return None


class _StreamCM:
    """Контекст-менеджер stream(): ошибка 400 приходит при входе — тогда пробуем с исправленными параметрами."""

    def __init__(self, real, kw):
        self._real, self._kw, self._mgr = real, kw, None

    def __enter__(self):
        kw = self._kw
        for _ in range(3):
            mgr = self._real.stream(**kw)
            try:
                res = mgr.__enter__()
                self._mgr = mgr
                return res
            except Exception as e:
                k2 = _fix_after_error(kw, e)
                if k2 is None:
                    raise
                kw = k2
        mgr = self._real.stream(**kw)
        res = mgr.__enter__()
        self._mgr = mgr
        return res

    def __exit__(self, *a):
        return self._mgr.__exit__(*a) if self._mgr is not None else False


class _MessagesProxy:
    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def create(self, *a, **kw):
        kw = _adjust(kw)
        for _ in range(3):
            try:
                return self._real.create(*a, **kw)
            except Exception as e:
                k2 = _fix_after_error(kw, e)
                if k2 is None:
                    raise
                kw = k2
        return self._real.create(*a, **kw)

    def stream(self, *a, **kw):
        if a:
            return self._real.stream(*a, **kw)
        return _StreamCM(self._real, _adjust(kw))


def _patch_class(mc):
    if getattr(mc, "_nbs_claude_fix", False):
        return
    oc, os_ = mc.create, mc.stream

    class _Raw:          # «настоящие» методы для прокси
        def __init__(self, inst):
            self.inst = inst

        def create(self, *a, **k):
            return oc(self.inst, *a, **k)

        def stream(self, *a, **k):
            return os_(self.inst, *a, **k)

    mc.create = lambda self, *a, **k: _MessagesProxy(_Raw(self)).create(*a, **k)
    mc.stream = lambda self, *a, **k: _MessagesProxy(_Raw(self)).stream(*a, **k)
    mc._nbs_claude_fix = True


def install(anthropic):
    try:
        cls = anthropic.Anthropic
        if getattr(cls, "_nbs_claude_fix", False):
            return
        orig = cls.__init__

        def __init__(self, *a, **k):
            orig(self, *a, **k)
            try:
                real = self.messages
                if not isinstance(real, _MessagesProxy):
                    self.__dict__["messages"] = _MessagesProxy(real)
                    if not isinstance(self.messages, _MessagesProxy):   # messages — свойство класса: правим сам класс
                        _patch_class(type(real))
            except Exception:
                pass

        cls.__init__ = __init__
        cls._nbs_claude_fix = True
    except Exception:
        pass
